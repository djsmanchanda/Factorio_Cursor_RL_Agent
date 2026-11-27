# Path: tests/test_laya_scaleup_perf.py
# Purpose: Protect long-run performance optimizations, sulfur fallback siting, and scale-up levers.

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import stage_chemical
from orchestrator.game_bridge import GameBridge
from orchestrator.operation_invocations import Invocations
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import use_session_config
from training.laya_chain_facts import ConsumerObservation
from training.laya_clean_runner import LiveWorld, Settings
from training.laya_guided_policy import matches
from training.laya_ops_runner import compile_options, fit_rules, run
from training.laya_saved_world import SavedWorldAdapter, SavedWorldError
from training.laya_variants import apply as apply_variant, load_variant


def _minimal_facts(tick: int = 100, *, catalog_sig: str | None = None,
                   recipe_observations: dict | None = None,
                   recipe_observations_cached: bool = False) -> dict:
    payload = {
        "version": "saved-world-v1",
        "observation_scope": "deterministic_operations",
        "tick": tick,
        "surface": "nauvis",
        "force": "player",
        "mods": {"base": "2.1.24"},
        "networks": {},
        "ports": [],
        "poles": [],
        "machines": [],
        "player_stock": {},
        "production": {"iron-plate": 10},
        "consumption": {"iron-plate": 4},
        "researched": {},
        "pending_ghosts": 0,
        "recipes": {},
        "enabled_recipes": {"iron-plate": True},
    }
    if catalog_sig is not None:
        payload["catalog_sig"] = catalog_sig
    if recipe_observations is not None:
        payload["recipe_observations"] = recipe_observations
    if recipe_observations_cached:
        payload["recipe_observations_cached"] = True
    return payload


def _make_adapter(tmp_path: Path, responses: list[dict], monkeypatch) -> tuple[SavedWorldAdapter, list[dict]]:
    root = tmp_path / "world"
    server = root / "server"
    out_dir = server / "script-output"
    out_dir.mkdir(parents=True)
    manifest = {"rcon_port": 27015, "surface": "nauvis", "force": "player"}
    (root / "manifest.json").write_text(json.dumps(manifest))
    (server / "rcon-password").write_text("secret")
    monkeypatch.setattr("training.laya_saved_world.owned_root", lambda p: Path(p).resolve())
    monkeypatch.setattr("training.laya_saved_world.verify_instance", lambda p, **_k: manifest)
    monkeypatch.setattr("training.laya_saved_world.GameBridge", lambda *a, **k: SimpleNamespace(command=lambda _c: ""))
    adapter = SavedWorldAdapter(root)
    seen_args: list[dict] = []

    class FakeBridge:
        script_output = out_dir

        def command(self, text: str) -> str:
            import re
            req_match = re.search(r"helpers\.json_to_table\(\[(=+)\[(.*?)\]\1\]\)", text)
            assert req_match is not None
            args = json.loads(req_match.group(2))
            seen_args.append(args)
            out_match = re.search(r'helpers\.write_file\("([^"]+)"', text)
            assert out_match is not None
            report_path = out_dir / out_match.group(1)
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps({"ok": True, "value": responses[len(seen_args) - 1]}))
            return "saved-world-report"

    adapter.bridge = FakeBridge()
    return adapter, seen_args


def test_saved_world_catalog_sig_caches_and_unlinks_temp_reports(tmp_path: Path, monkeypatch) -> None:
    catalog_v1 = {
        "advanced-circuit": {
            "enabled": True, "category": "crafting", "categories": ["crafting"],
            "machine_speeds": {"assembling-machine-2": 0.75}, "energy_ticks": 360.0,
            "productivity_bonus": 0.0,
            "ingredients": [{"name": "plastic-bar", "type": "item", "amount": 2}],
            "products": [{"name": "advanced-circuit", "type": "item", "amount": 1}],
        },
    }
    catalog_v2 = {
        **catalog_v1,
        "chemical-science-pack": {
            "enabled": True, "category": "crafting", "categories": ["crafting"],
            "machine_speeds": {"assembling-machine-2": 0.75}, "energy_ticks": 1440.0,
            "productivity_bonus": 0.0,
            "ingredients": [{"name": "advanced-circuit", "type": "item", "amount": 3}],
            "products": [{"name": "chemical-science-pack", "type": "item", "amount": 2}],
        },
    }
    adapter, seen = _make_adapter(tmp_path, [
        _minimal_facts(100, catalog_sig="sig-v1", recipe_observations=catalog_v1),
        _minimal_facts(200, catalog_sig="sig-v1", recipe_observations_cached=True),
        _minimal_facts(300, catalog_sig="sig-v2", recipe_observations=catalog_v2),
    ], monkeypatch)

    first = adapter.query_operations()
    assert first["recipe_observations"] == catalog_v1
    assert seen[0]["include_catalog_sig"] is True
    assert "cached_catalog_sig" not in seen[0]
    assert not list((tmp_path / "world/server/script-output/laya_saved_world").glob("*.json"))

    second = adapter.query_operations()
    assert second["recipe_observations"] == catalog_v1
    assert "recipe_observations_cached" not in second
    assert seen[1]["cached_catalog_sig"] == "sig-v1"
    assert seen[1]["cached_product_items"] == ["advanced-circuit"]
    assert not list((tmp_path / "world/server/script-output/laya_saved_world").glob("*.json"))

    third = adapter.query_operations()
    assert third["recipe_observations"] == catalog_v2
    assert seen[2]["cached_catalog_sig"] == "sig-v1"
    assert not list((tmp_path / "world/server/script-output/laya_saved_world").glob("*.json"))


def test_saved_world_unlinks_temp_report_even_on_validation_error(tmp_path: Path, monkeypatch) -> None:
    adapter, _seen = _make_adapter(tmp_path, [{"tick": "not-an-int"}], monkeypatch)
    with pytest.raises(SavedWorldError):
        adapter.query()
    assert not list((tmp_path / "world/server/script-output/laya_saved_world").glob("*.json"))


def test_live_world_anchors_still_match_saved_world_lua(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "live"
    server = root / "server"
    (server / "script-output").mkdir(parents=True)
    manifest = {"rcon_port": 27015, "surface": "nauvis", "force": "player"}
    (root / "manifest.json").write_text(json.dumps(manifest))
    (server / "rcon-password").write_text("secret")
    monkeypatch.setattr("training.laya_saved_world.owned_root", lambda p: Path(p).resolve())
    monkeypatch.setattr("training.laya_saved_world.verify_instance", lambda p, **_k: manifest)
    monkeypatch.setattr("training.laya_saved_world.GameBridge", lambda *a, **k: SimpleNamespace(command=lambda _c: ""))
    live = LiveWorld(root, speed=2.0)
    assert "cached_catalog_sig" in live.lua_source
    assert "catalog_sig" in live.lua_source


def test_consumer_observation_handles_factorio_empty_dict_ingredients() -> None:
    obs = ConsumerObservation("advanced-circuit")
    base = {
        "tick": 1200,
        "surface": "nauvis",
        "force": "player",
        "mods": {"base": "2.1.24"},
        "recipe_observations": {
            "biter-egg": {
                "enabled": False, "category": "captive-spawner-process", "energy": 10.0,
                "ingredients": {},  # Factorio Lua empty array serializes as {}
                "products": [{"name": "biter-egg", "type": "item", "amount": 5}],
            },
            "productivity-module": {
                "enabled": True, "category": "crafting", "energy": 15.0,
                "ingredients": [{"name": "advanced-circuit", "type": "item", "amount": 5}],
                "products": [{"name": "productivity-module", "type": "item", "amount": 1}],
            },
        },
        "machines": [{"unit_number": 42, "recipe": "productivity-module", "status": "working", "products_finished": 2}],
    }
    first = obs.observe(base)
    assert first["reason"] == "baseline_required"
    assert first["consumer_recipes"] == ["productivity-module"]

    later = copy.deepcopy(base)
    later["tick"] = 1800
    later["machines"][0]["products_finished"] = 5
    second = obs.observe(later)
    assert second["status"] == "observed"
    assert second["reason"] == "counter_progress"

    # Non-empty dict ingredients remain rejected as malformed catalog data.
    bad = copy.deepcopy(later)
    bad["recipe_observations"]["biter-egg"]["ingredients"] = {"bad": 1}
    assert obs.observe(bad)["reason"] == "invalid_catalog"


def test_game_bridge_adaptive_polling_avoids_flat_half_second_sleep(tmp_path: Path, monkeypatch) -> None:
    subdir = tmp_path / "reports"
    subdir.mkdir()
    target = subdir / "report.json"
    sleeps: list[float] = []

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 1:
            target.write_text('{"ok": true}')

    monkeypatch.setattr("orchestrator.game_bridge.time.sleep", fake_sleep)
    bridge = GameBridge.__new__(GameBridge)
    bridge.script_output = tmp_path
    bridge._poll_interval = 0.5
    found = bridge._wait_for_new_file(Path("reports"), known={}, timeout=5.0, expected_name="report.json")
    assert found == target
    assert sleeps == [0.01]


def test_invocations_caches_parsed_records_and_skips_completed_rcon_surveys(tmp_path: Path, monkeypatch) -> None:
    inv = Invocations(tmp_path, "perf-ep")
    plan = {
        "surface": "nauvis",
        "force": "player",
        "phases": [{
            "name": "p",
            "actions": [{"action_type": "place_ghost", "entity": "transport-belt", "position": {"x": 0.5, "y": 0.5}}],
        }],
    }
    rec = inv.begin("foundation", {"recipe": "iron-plate"})
    inv.submit(rec, lambda *_a, **_k: tmp_path / "unused.json", {"authorized": True}, plan)
    rec["finished"] = True
    rec["outcome"] = {"ok": True, "code": "submitted"}
    inv.save(rec)

    read_calls = 0
    orig_read = Path.read_bytes

    def counting_read(self: Path) -> bytes:
        nonlocal read_calls
        if self.parent == inv.directory:
            read_calls += 1
        return orig_read(self)

    monkeypatch.setattr(Path, "read_bytes", counting_read)
    inv.require_clear()
    first_reads = read_calls
    inv.require_clear()
    list(inv.returned_plans())
    assert read_calls == first_reads  # cached by stat key

    status_calls = 0

    def fake_status(*_a, **_k) -> dict:
        nonlocal status_calls
        status_calls += 1
        return {
            "required": {"transport-belt": 1},
            "installed": {"transport-belt": 1},
            "pending": {},
            "unplaced": {},
        }

    monkeypatch.setattr("orchestrator.operation_invocations.live_base.plan_construction_status", fake_status)
    first_obs = list(inv.observe(object()))
    assert len(first_obs) == 1
    assert first_obs[0][0] == rec["operation_id"]
    assert first_obs[0][1]["status"] == "observed"
    assert first_obs[0][1]["construction"]["pending"] == 0
    assert first_obs[0][1]["construction"]["unplaced"] == 0
    assert status_calls == 1
    assert list(inv.observe(object())) == []
    assert status_calls == 1  # already delivered; no repeat RCON survey


def test_completed_opening_oil_transaction_never_hides_sulfur_shortages() -> None:
    # C7 regression (laya-c7-ladder-198-20261125 s94715): completed plastic opening_oil
    # carried replaces_shortage_stages=["chemical_oil_cell_packets", ...], which erased
    # sulfur's chemical_oil_cell_packets shortage so chemical-plant and pipe-to-ground
    # were never offered in the menu.
    board = {"needs": [{"item": "chemical-science-pack", "condition": "unbuilt", "goal_required_per_s": 0.25}]}
    results = [
        {"ok": True, "operation": "foundation", "params": {"recipe": "iron-plate"}, "code": "submitted"},
        {"ok": True, "operation": "foundation", "params": {"recipe": "copper-plate"}, "code": "submitted"},
        {"ok": True, "operation": "mall_slot", "params": {"item": "iron-gear-wheel"}, "code": "producing"},
        {
            "ok": False, "operation": "produce", "params": {"item": "sulfur", "stock_target": 1},
            "code": "material_shortage",
            "details": {
                "stage": "chemical_oil_cell_packets",
                "required": {"chemical-plant": 2, "pipe-to-ground": 8, "fast-inserter": 3},
                "available": {"fast-inserter": 1},
            },
        },
    ]
    completed_plastic_tx = {
        "opening_oil": {
            "complete": True,
            "target_item": "plastic-bar",
            "remaining": {},
            "missing": {},
            "stock_levels": {},
            "replaces_shortage_stages": ["chemical_oil_cell_packets", "chemical_refinery_and_plastic_machines"],
        },
    }
    menu = compile_options(board, results, transactions=completed_plastic_tx)
    option_ids = {o["option_id"] for o in menu["options"]}
    assert "op.produce.chemical-plant" in option_ids
    assert "op.produce.pipe-to-ground" in option_ids
    assert "op.produce.fast-inserter" in option_ids
    # Even an INCOMPLETE plastic transaction must not hide sulfur's shortage.
    active_plastic_tx = {"opening_oil": {**completed_plastic_tx["opening_oil"], "complete": False}}
    menu_active = compile_options(board, results, transactions=active_plastic_tx)
    assert "op.produce.chemical-plant" in {o["option_id"] for o in menu_active["options"]}
    # The finished transaction still retires plastic's own paid packet bill.
    plastic_short = {**results[-1], "params": {"item": "plastic-bar"}}
    own = compile_options(board, [*results[:-1], plastic_short], transactions=completed_plastic_tx)
    assert "op.produce.chemical-plant" not in {o["option_id"] for o in own["options"]}


def test_session_caches_static_executor_capabilities(monkeypatch) -> None:
    from orchestrator import configuration_preconditions, mall_bootstrap

    session = DeterministicSession.__new__(DeterministicSession)
    session.client = object()
    session.bridge = object()
    session.script_output = Path("/nonexistent")
    session.reference_point = (0, 0)
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", None)
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *a: False)
    monkeypatch.setattr(ab, "_production_started", lambda *a: False)
    monkeypatch.setattr(ab, "_dense_bootstrap_mall_enabled", lambda *a: False)
    monkeypatch.setattr(ab, "mall_slot_count", lambda *a: 0)
    monkeypatch.setattr(mall_bootstrap, "active_bootstrap_loans", lambda *a: ())
    probes = 0

    def probe(_client) -> bool:
        nonlocal probes
        probes += 1
        return True

    monkeypatch.setattr(configuration_preconditions, "supports_configuration_preconditions", probe)
    assert session.economics()["guarded_configuration"] is True
    assert session.economics()["guarded_configuration"] is True
    assert probes == 1
    session.client = object()  # new client invalidates cache
    assert session.economics()["guarded_configuration"] is True
    assert probes == 2


def test_fast_loan_poll_lever_and_no_dead_retries_variant(tmp_path: Path) -> None:
    fast = load_variant("docs/rl/laya_variants/ops-fast-loan-poll.json")
    settings, _policy, _runtime = apply_variant(fast)
    assert Settings().ops_fast_loan_poll is False
    assert settings.ops_fast_loan_poll is True

    session = DeterministicSession.__new__(DeterministicSession)
    session.fast_loan_poll_enabled = True
    with use_session_config(session.config):
        assert ab._bootstrap_loan_poll_seconds() == ab._FAST_BOOTSTRAP_LOAN_POLL_SECONDS
    assert ab._FAST_LOAN_POLL_ENABLED is False  # the session never writes the builder default

    no_dead = load_variant("docs/rl/laya_variants/ops-no-dead-retries.json")
    prefer = no_dead["catalog_patch"]["mission.ops-history-no-repeat"]["prefer"]
    assert [p["weight"] for p in prefer if matches(p["when"], {"terminal_extension_block": True})] == [0.02]
    assert [p["weight"] for p in prefer if matches(p["when"], {"blocker_unchanged": True})] == [0.1]

    board = {"needs": [{"item": "iron-plate", "condition": "under_capacity", "goal_required_per_s": 1.0}]}
    started = [{"operation": "foundation", "params": {"recipe": plate}, "ok": True, "code": "submitted", "tick": 1}
               for plate in ("iron-plate", "copper-plate")]
    conflict = {
        "operation": "extend", "params": {"recipe": "iron-plate"}, "ok": False,
        "code": "production_prerequisite_deferred", "tick": 10,
        "details": {"refusal_code": "managed_extension_infrastructure_conflict"},
    }
    menu = compile_options(board, started + [conflict], tick=11)
    ext = next(o for o in menu["options"] if o["option_id"] == "op.extend.iron-plate")
    assert ext["features"]["extension_conflict"] is True
    assert ext["features"]["terminal_extension_block"] is True

    cleared = compile_options(board, started + [conflict, {"operation": "extend", "params": {"recipe": "iron-plate"},
                                                           "ok": True, "code": "submitted", "tick": 12}], tick=13)
    ext_after = next(o for o in cleared["options"] if o["option_id"] == "op.extend.iron-plate")
    assert "extension_conflict" not in ext_after["features"]
    assert "terminal_extension_block" not in ext_after["features"]


def test_fit_rules_matches_exact_json_length_budget() -> None:
    guidelines = [
        {"rule_id": "hard.1", "kind": "hard", "quote": "must keep"},
        {"rule_id": "soft.1", "kind": "soft", "quote": "alpha"},
        {"rule_id": "soft.2", "kind": "soft", "quote": "beta-longer-rule"},
    ]
    exact_two = len(json.dumps(guidelines[:2]))
    assert [r["rule_id"] for r in fit_rules(guidelines, "", limit=exact_two)] == ["hard.1", "soft.1"]
    assert [r["rule_id"] for r in fit_rules(guidelines, "", limit=exact_two - 1)] == ["hard.1"]
    exact_all = len(json.dumps(guidelines))
    assert [r["rule_id"] for r in fit_rules(guidelines, "", limit=exact_all)] == ["hard.1", "soft.1", "soft.2"]


def test_sulfur_extension_relocates_when_default_offset_is_occupied(monkeypatch) -> None:
    refinery_line = SimpleNamespace(machine_positions=[(10.5, 20.5)])
    monkeypatch.setattr(stage_chemical.live_base, "find_line", lambda *_a, **_k: refinery_line)
    monkeypatch.setattr(stage_chemical, "_recover_fluid_row_layout", lambda *_a: ((0.0, 0.0), "north", None))
    monkeypatch.setattr(
        stage_chemical.live_base, "nearest_entity_site",
        lambda *_a: {"name": "offshore-pump", "position": (40.5, 40.5), "direction": "west"},
    )
    monkeypatch.setattr(stage_chemical, "verified_offshore_pump_output_tile", lambda _w: (41, 40))

    # Block the default sulfur site (18, 16) with existing infrastructure.
    default_plan = stage_chemical.strip_local_power(
        stage_chemical.generate_fluid_machine_row("sulfur", 2, 18.0, 16.0),
        remove_substations=False,
    )
    blocked_tiles = set(stage_chemical._planned_hard_tiles(default_plan))
    monkeypatch.setattr(stage_chemical.live_base, "occupied_tiles", lambda *_a, **_k: set(blocked_tiles))
    monkeypatch.setattr(stage_chemical.live_base, "water_tiles", lambda *_a, **_k: set())
    monkeypatch.setattr(
        stage_chemical, "_route_oil_fluid_link",
        lambda source, targets, fluid, **_k: ({"phases": []}, [{"fluid": fluid, "tiles": [source, *targets]}], False),
    )
    submitted: list[str] = []
    monkeypatch.setattr(
        stage_chemical, "_submit_oil_cell_packets",
        lambda _c, _b, _s, _f, packets, _e, **_k: submitted.extend(name for name, _p in packets),
    )
    monkeypatch.setattr(stage_chemical, "_diagnose_machines", lambda *_a, **_k: [])

    emitted: list[str] = []
    outputs = stage_chemical._extend_sulfur_stage(
        object(), object(), "nauvis", "player",
        lambda *_a, **_k: None, emitted.append, {"plastic-bar": (-10.0, -10.0)},
    )
    assert "sulfur" in outputs
    assert any("SULFUR SITE: relocated deferred sulfur stage" in line for line in emitted)
    assert "chemical_sulfur_machines" in submitted


def test_sulfur_retry_keeps_its_site_when_only_its_own_placements_stand_there(monkeypatch) -> None:
    refinery_line = SimpleNamespace(machine_positions=[(10.5, 20.5)])
    monkeypatch.setattr(stage_chemical.live_base, "find_line", lambda *_a, **_k: refinery_line)
    monkeypatch.setattr(stage_chemical, "_recover_fluid_row_layout", lambda *_a: ((0.0, 0.0), "north", None))
    monkeypatch.setattr(
        stage_chemical.live_base, "nearest_entity_site",
        lambda *_a: {"name": "offshore-pump", "position": (40.5, 40.5), "direction": "west"},
    )
    monkeypatch.setattr(stage_chemical, "verified_offshore_pump_output_tile", lambda _w: (41, 40))
    default_plan = stage_chemical.strip_local_power(
        stage_chemical.generate_fluid_machine_row("sulfur", 2, 18.0, 16.0),
        remove_substations=False,
    )
    own_tiles = set(stage_chemical._planned_hard_tiles(default_plan))
    # The earlier attempt's ghosts occupy the site; an exact-placement survey ignores them.
    monkeypatch.setattr(stage_chemical.live_base, "occupied_tiles",
                        lambda *_a, ignore_exact=None, **_k: set() if ignore_exact else set(own_tiles))
    monkeypatch.setattr(stage_chemical.live_base, "water_tiles", lambda *_a, **_k: set())
    monkeypatch.setattr(
        stage_chemical, "_route_oil_fluid_link",
        lambda source, targets, fluid, **_k: ({"phases": []}, [{"fluid": fluid, "tiles": [source, *targets]}], False),
    )
    monkeypatch.setattr(stage_chemical, "_submit_oil_cell_packets", lambda *_a, **_k: None)
    monkeypatch.setattr(stage_chemical, "_diagnose_machines", lambda *_a, **_k: [])
    emitted: list[str] = []
    stage_chemical._extend_sulfur_stage(
        object(), object(), "nauvis", "player",
        lambda *_a, **_k: None, emitted.append, {"plastic-bar": (-10.0, -10.0)},
    )
    assert not any("SULFUR SITE" in line for line in emitted)


@pytest.mark.parametrize("base_variant, variant, lever", [
    ("ops-ac-consumer-batch-slots", "ops-fast-loan-poll-ac-slots", "ops_fast_loan_poll"),
    ("ops-ac-consumer-batch-slots", "ops-no-dead-retries-ac-slots", None),
    ("ops-ladder-placed-rungs", "ops-ladder-fast-loan-poll", "ops_fast_loan_poll"),
    ("ops-ladder-placed-rungs", "ops-ladder-no-dead-retries", None)])
def test_scaleup_arm_variants_add_one_factor_to_their_base(base_variant, variant, lever) -> None:
    base = load_variant(f"docs/rl/laya_variants/{base_variant}.json")
    arm = load_variant(f"docs/rl/laya_variants/{variant}.json")
    added = {k: v for k, v in arm["settings"].items() if base["settings"].get(k) != v}
    assert added == ({lever: True} if lever else {})
    assert set(base["settings"]) <= set(arm["settings"])
    assert (arm.get("catalog_patch") is None) == (lever is not None)
    if lever is None:
        assert arm["catalog_patch"] == load_variant("docs/rl/laya_variants/ops-no-dead-retries.json")["catalog_patch"]
