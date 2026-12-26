# Path: tests/test_wave5_frontier_fixes.py | Purpose: Focused regressions for Wave 5 frontier fixes (steel-seed drill exclusion, paired-sibling loan delivery, steel trunk port allocation).
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import foundation_plate_trunks as trunks
from orchestrator import live_base
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig, use_session_config
from training.laya_clean_runner import Settings

pytestmark = pytest.mark.deterministic

ROOT = Path(__file__).resolve().parents[1]


def _paired_row(*, owned_group="mall-bootstrap:v4:1:right:iron-gear-wheel", other_groups=("mall:iron-gear-wheel:left",),
                case="item_requested_by_other_active_section", exclusive=False):
    return {
        "exclusive_request": exclusive,
        "incoming": 0,
        "source_free": 100,
        "transferable": 100,
        "aggregate": 100,
        "request_ownership": {
            "case": case,
            "owned_section": {"index": 2, "group": owned_group},
            "other_sections": [{"index": i + 1, "group": g} for i, g in enumerate(other_groups)],
        },
    }


def test_steel_seed_drill_exclusion_default_off_and_opt_in(tmp_path, monkeypatch):
    ledger_path = tmp_path / "laya-ep1.json"
    seed_path = ledger_path.with_suffix(".steel-seed.json")
    seed_path.write_text(json.dumps({
        "surface": "nauvis",
        "force": "player",
        "phases": [{
            "name": "independent_steel_seed",
            "actions": [
                {"action_type": "place_ghost", "entity": "electric-mining-drill", "position": {"x": 19.5, "y": 4.5}},
                {"action_type": "place_ghost", "entity": "stone-furnace", "position": {"x": 22.5, "y": 4.5}},
                {"action_type": "place_ghost", "entity": "electric-mining-drill", "position": {"x": 17.5, "y": -3.5}},
            ],
        }],
    }))
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", SimpleNamespace(path=ledger_path))

    with use_session_config(OperationSessionConfig(exclude_steel_seed_drills=False)):
        assert ab._steel_seed_drill_positions() == set()

    with use_session_config(OperationSessionConfig(exclude_steel_seed_drills=True)):
        assert ab._steel_seed_drill_positions() == {(19.5, 4.5), (17.5, -3.5)}


def test_build_mining_stage_merges_steel_seed_drills_only_for_iron(tmp_path, monkeypatch):
    ledger_path = tmp_path / "laya-ep2.json"
    ledger_path.with_suffix(".steel-seed.json").write_text(json.dumps({
        "phases": [{
            "name": "seed",
            "actions": [{"entity": "electric-mining-drill", "position": {"x": 19.5, "y": 4.5}}],
        }],
    }))
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", SimpleNamespace(path=ledger_path))
    monkeypatch.setattr(ab, "_bootstrap_state", lambda _recipe: None)
    monkeypatch.setattr(ab, "_dedicated_science_drill_positions", lambda *_a, **_kw: set(), raising=False)
    monkeypatch.setattr(live_base, "available_items", lambda *_a, **_kw: {"transport-belt": 200})

    class _Captured(Exception):
        def __init__(self, excluded):
            self.excluded = excluded

    def _spy_plan_local_extraction(*_a, **kw):
        raise _Captured(kw.get("excluded_drill_positions"))

    monkeypatch.setattr(ab, "plan_local_extraction", _spy_plan_local_extraction)

    # Default off -> steel seed drill is NOT excluded.
    with use_session_config(OperationSessionConfig(exclude_steel_seed_drills=False)):
        with pytest.raises(_Captured) as exc_off:
            ab.build_mining_stage(
                client=object(), bridge=object(), surface="nauvis", force="player",
                recipe="iron-plate", reference_point=(0.0, 0.0), emit=lambda _m: None,
            )
    assert exc_off.value.excluded == ()

    # Opt-in ON for iron-plate -> steel seed drill IS excluded.
    with use_session_config(OperationSessionConfig(exclude_steel_seed_drills=True)):
        with pytest.raises(_Captured) as exc_iron:
            ab.build_mining_stage(
                client=object(), bridge=object(), surface="nauvis", force="player",
                recipe="iron-plate", reference_point=(0.0, 0.0), emit=lambda _m: None,
            )
    assert exc_iron.value.excluded == ((19.5, 4.5),)

    # Opt-in ON for copper-plate -> steel seed drill is NOT excluded.
    with use_session_config(OperationSessionConfig(exclude_steel_seed_drills=True)):
        with pytest.raises(_Captured) as exc_copper:
            ab.build_mining_stage(
                client=object(), bridge=object(), surface="nauvis", force="player",
                recipe="copper-plate", reference_point=(0.0, 0.0), emit=lambda _m: None,
            )
    assert exc_copper.value.excluded == ()


def test_shared_requester_loan_delivery_ownership_and_lua_guard(monkeypatch):
    right_loan_group = "mall-bootstrap:v4:1:right:boiler"
    left_loan_group = "mall-bootstrap:v4:1:left:steam-engine"
    row_right = _paired_row(owned_group=right_loan_group, other_groups=("mall:iron-gear-wheel:left",))
    row_left = _paired_row(owned_group=left_loan_group, other_groups=("mall:pipe:right",))
    row_same_side = _paired_row(owned_group=right_loan_group, other_groups=("mall:iron-gear-wheel:right",))
    row_foreign = _paired_row(owned_group=right_loan_group, other_groups=("science:red:left",))
    row_mixed = _paired_row(owned_group=right_loan_group, other_groups=("mall:iron-gear-wheel:left", "custom:left"))

    with use_session_config(OperationSessionConfig(shared_requester_loan_delivery=False)):
        assert ab._loan_request_ownership_ok(row_right, right_loan_group) is False
        assert ab._loan_request_ownership_ok(_paired_row(exclusive=True), right_loan_group) is True

    with use_session_config(OperationSessionConfig(shared_requester_loan_delivery=True)):
        assert ab._loan_request_ownership_ok(row_right, right_loan_group) is True
        assert ab._loan_request_ownership_ok(row_left, left_loan_group) is True
        assert ab._loan_request_ownership_ok(
            _paired_row(owned_group="mall:inserter:left", other_groups=("mall:pipe:right",)),
            "mall:inserter:left",
        ) is True
        assert ab._loan_request_ownership_ok(row_same_side, right_loan_group) is False
        assert ab._loan_request_ownership_ok(row_foreign, right_loan_group) is False
        assert ab._loan_request_ownership_ok(row_mixed, right_loan_group) is False
        assert ab._loan_request_ownership_ok(
            _paired_row(owned_group=right_loan_group, other_groups=()), right_loan_group,
        ) is False
        assert ab._loan_request_ownership_ok(
            _paired_row(owned_group=right_loan_group, case="missing_owned_section"), right_loan_group,
        ) is False

    # Verify Lua emitted by deliver_loan_input enforces exact paired sibling check only when allow_paired_sibling=True.
    sent_lua: list[str] = []
    monkeypatch.setattr(live_base, "run_silent_command", lambda _client, lua: (sent_lua.append(lua) or "4"))
    cell = live_base.LoanCellIdentity(
        (36.5, 35.5), (36.5, 33.5), (36.5, 31.5),
        "assembling-machine-1", "boiler", right_loan_group, 10, 11,
    )
    assert live_base.deliver_loan_input(
        object(), "nauvis", "player", cell, 0, "iron-plate", 4, 20, 0, allow_paired_sibling=False,
    ) == 4
    assert "if not own_items[item] or other_items[item] " in sent_lua[-1]

    assert live_base.deliver_loan_input(
        object(), "nauvis", "player", cell, 0, "iron-plate", 4, 20, 0, allow_paired_sibling=True,
    ) == 4
    assert "local sib=':left'" in sent_lua[-1] or 'local sib=":left"' in sent_lua[-1]
    assert "g:sub(1,5)=='mall:' and g:sub(-#sib)==sib" in sent_lua[-1]

    # Standing paired cell (:left suffix) allows only :right mall sibling.
    standing_cell = live_base.LoanCellIdentity(
        (36.5, 35.5), (36.5, 33.5), (36.5, 31.5),
        "assembling-machine-1", "inserter", "mall:inserter:left", 10, 11,
    )
    assert live_base.deliver_loan_input(
        object(), "nauvis", "player", standing_cell, None, "iron-plate", 1, 10, 0, allow_paired_sibling=True,
    ) == 4
    assert "local sib=':right'" in sent_lua[-1] or 'local sib=":right"' in sent_lua[-1]

    # Non-paired group falls back to strict exclusivity even if allow_paired_sibling=True.
    unpaired_cell = live_base.LoanCellIdentity(
        (36.5, 35.5), (36.5, 33.5), (36.5, 31.5),
        "assembling-machine-1", "boiler", "mall-bootstrap:v4:1:solo:boiler", 10, 11,
    )
    assert live_base.deliver_loan_input(
        object(), "nauvis", "player", unpaired_cell, 0, "iron-plate", 4, 20, 0, allow_paired_sibling=True,
    ) == 4
    assert "if not own_items[item] or other_items[item] " in sent_lua[-1]


def test_deliver_blocked_mall_input_threads_paired_sibling_lever(monkeypatch):
    group = "mall-bootstrap:v4:1:right:boiler"
    cell = live_base.LoanCellIdentity(
        (36.5, 35.5), (36.5, 33.5), (36.5, 31.5),
        "assembling-machine-1", "boiler", group, 10, 11,
    )
    monkeypatch.setattr(live_base, "transferable_items", lambda *a, **kw: {"iron-plate": 50})
    monkeypatch.setattr(ab, "_cell_stock_scopes", lambda *a, **kw: ({"iron-plate": 50}, {"iron-plate": 0}))
    monkeypatch.setitem(ab.LINE_RECIPES, "boiler", {"ingredients": ("stone-furnace", "pipe"), "amounts": (1, 4)})
    cell_iron = live_base.LoanCellIdentity(
        (36.5, 35.5), (36.5, 33.5), (36.5, 31.5),
        "assembling-machine-1", "pipe", group, 10, 11,
    )
    monkeypatch.setitem(ab.LINE_RECIPES, "pipe", {"ingredients": ("iron-plate",), "amounts": (1,)})

    deliver_calls = []
    monkeypatch.setattr(
        live_base, "deliver_loan_input",
        lambda *a, **kw: (deliver_calls.append(kw) or 1),
    )

    with use_session_config(OperationSessionConfig(shared_requester_loan_delivery=False)):
        missing_off = {"iron-plate": _paired_row(owned_group=group)}
        assert ab._deliver_blocked_mall_input(object(), "nauvis", "player", cell_iron, 0, "boiler", missing_off, lambda _m: None) == {}
        assert missing_off["iron-plate"]["sourceable"] == 0
        assert deliver_calls == []

    with use_session_config(OperationSessionConfig(shared_requester_loan_delivery=True)):
        missing_on = {"iron-plate": _paired_row(owned_group=group)}
        assert ab._deliver_blocked_mall_input(object(), "nauvis", "player", cell_iron, 0, "boiler", missing_on, lambda _m: None) == {"iron-plate": 1}
        assert len(deliver_calls) == 1
        assert deliver_calls[0]["allow_paired_sibling"] is True


def test_steel_trunk_tail_feed_default_off_and_trunk_port_allocation(tmp_path, monkeypatch):
    bridge = SimpleNamespace(episode_id="ep-steel", script_output=tmp_path)

    # Default off -> never touches foundation_plate_trunks.
    with use_session_config(OperationSessionConfig(steel_trunk_tail_feed=False)):
        assert ab._steel_iron_trunk_port(object(), bridge, "nauvis", "player", lambda _m: None) is None

    # Opt-in but no iron-plate trunk row -> returns None (no premature trunk allocation).
    monkeypatch.setattr(trunks, "_load", lambda _p, _ep: {})
    with use_session_config(OperationSessionConfig(steel_trunk_tail_feed=True)):
        assert ab._steel_iron_trunk_port(object(), bridge, "nauvis", "player", lambda _m: None) is None

    # Opt-in with existing iron-plate trunk row -> allocates "steel-plate" port at 6-furnace iron draw (1.875/s).
    monkeypatch.setattr(trunks, "_load", lambda _p, _ep: {"iron-plate": {"consumer_ports": {"iron-gear-wheel": {}}}})
    monkeypatch.setitem(ab.LINE_RECIPES, "steel-plate", {
        "machine": "stone-furnace", "craft_time": 16.0, "ingredients": ("iron-plate",), "amounts": (5,), "product_amount": 1,
    })
    monkeypatch.setitem(ab.MACHINE_SPEEDS, "stone-furnace", 1.0)
    calls = []
    monkeypatch.setattr(
        trunks, "endpoint",
        lambda client, br, surf, force, item, consumer, *, rate=None, emit=print: (
            calls.append((item, consumer, rate)) or (21.5, -21.5, "south")
        ),
    )
    with use_session_config(OperationSessionConfig(steel_trunk_tail_feed=True)):
        port = ab._steel_iron_trunk_port(object(), bridge, "nauvis", "player", lambda _m: None)
    assert port == (21.5, -21.5, "south")
    assert len(calls) == 1
    assert calls[0][0] == "iron-plate"
    assert calls[0][1] == "steel-plate"
    assert calls[0][2] == pytest.approx(1.875)

    # _steel_district_feeds with blocked science splitter emits clean trunk_port feed when trunk_port is provided.
    with patch("orchestrator.stage_transport._through_belt_source", return_value=(16.5, -22.5)):
        monkeypatch.setattr(live_base, "transport_belt_direction_at", lambda _c, _s, _p: "east")
        monkeypatch.setattr(
            live_base, "entity_at",
            lambda _c, _s, pos: (
                {"type": "splitter", "force": "player"} if pos == (17.5, -22.5)
                else {"type": "logistic-container", "force": "player"} if pos == (14.5, -21.5)
                else None
            ),
        )
        anchor_off, split_off, other_off = ab._steel_district_feeds(object(), "nauvis", "player", (14.5, -21.5))
        assert split_off == []
        assert anchor_off == (14.5, -21.5)
        assert [f[0]["feed"] for f in other_off] == ["provider"]

        anchor_on, split_on, _ = ab._steel_district_feeds(
            object(), "nauvis", "player", (14.5, -21.5), trunk_port=(21.5, -21.5, "south"),
        )
        assert anchor_on == (21.5, -21.5)
        assert len(split_on) == 1
        feed_meta, phases, source, route_kwargs = split_on[0]
        assert feed_meta == {"feed": "trunk_port", "trunk_port": [21.5, -21.5]}
        assert phases == []
        assert source == (21.5, -20.5)
        assert route_kwargs == {"planned_belt_source": (21.5, -20.5), "through_flow_direction": "south"}


def test_wave5_frontier_settings_and_variant_jsons():
    defaults = Settings()
    assert defaults.ops_exclude_steel_seed_drills is False
    assert defaults.ops_shared_requester_loan_delivery is False
    assert defaults.ops_steel_trunk_tail_feed is False
    assert defaults.ops_transitive_stocked_loan is False
    assert defaults.ops_trunk_head_underground_bypass is False
    assert defaults.ops_exclude_science_feedstock_chemical is False

    cfg = OperationSessionConfig()
    assert cfg.exclude_steel_seed_drills is False
    assert cfg.shared_requester_loan_delivery is False
    assert cfg.steel_trunk_tail_feed is False
    assert cfg.transitive_stocked_loan is False
    assert cfg.trunk_head_underground_bypass is False
    assert cfg.exclude_science_feedstock_chemical is False

    assert DeterministicSession.exclude_steel_seed_drills_enabled is False
    assert DeterministicSession.shared_requester_loan_delivery_enabled is False
    assert DeterministicSession.steel_trunk_tail_feed_enabled is False
    assert DeterministicSession.transitive_stocked_loan_enabled is False
    assert DeterministicSession.trunk_head_underground_bypass_enabled is False
    assert DeterministicSession.exclude_science_feedstock_chemical_enabled is False

    base = json.loads((ROOT / "docs/rl/laya_variants/ops-steel-seed-finite.json").read_text())
    for fname, flag in [
        ("ops-steel-exclude-steel-seed-drills.json", "ops_exclude_steel_seed_drills"),
        ("ops-steel-shared-requester-loan-delivery.json", "ops_shared_requester_loan_delivery"),
        ("ops-steel-steel-trunk-tail-feed.json", "ops_steel_trunk_tail_feed"),
        ("ops-steel-transitive-stocked-loan.json", "ops_transitive_stocked_loan"),
        ("ops-steel-trunk-head-underground-bypass.json", "ops_trunk_head_underground_bypass"),
        ("ops-steel-exclude-science-feedstock-chemical.json", "ops_exclude_science_feedstock_chemical"),
    ]:
        data = json.loads((ROOT / "docs/rl/laya_variants" / fname).read_text())
        assert data["variant_id"] == fname.removesuffix(".json")
        assert data["catalog"] == base["catalog"]
        assert flag not in base["settings"]
        assert data["settings"] == {**base["settings"], flag: True}

    w5_bp = json.loads((ROOT / "docs/rl/laya_variants/ops-steel-w5-blue-purple.json").read_text())
    w5_frontier = json.loads((ROOT / "docs/rl/laya_variants/ops-steel-w5-frontier.json").read_text())
    assert w5_frontier["catalog"] == w5_bp["catalog"]
    assert w5_frontier["settings"] == {
        **w5_bp["settings"],
        "ops_exclude_steel_seed_drills": True,
        "ops_shared_requester_loan_delivery": True,
        "ops_steel_trunk_tail_feed": True,
        "ops_transitive_stocked_loan": True,
        "ops_trunk_head_underground_bypass": True,
        "ops_exclude_science_feedstock_chemical": True,
    }


def test_transitive_stocked_loan_unblocks_splitter_from_stocked_anchors(monkeypatch):
    monkeypatch.setitem(ab.LINE_RECIPES, "splitter", {
        "machine": "assembling-machine-1", "ingredients": ("electronic-circuit", "iron-plate", "transport-belt"),
        "amounts": (5, 5, 4), "product_amount": 1,
    })
    monkeypatch.setitem(ab.LINE_RECIPES, "transport-belt", {
        "machine": "assembling-machine-1", "ingredients": ("iron-gear-wheel", "iron-plate"),
        "amounts": (1, 1), "product_amount": 2,
    })
    monkeypatch.setitem(ab.LINE_RECIPES, "electronic-circuit", {
        "machine": "assembling-machine-1", "ingredients": ("copper-cable", "iron-plate"),
        "amounts": (3, 1), "product_amount": 1,
    })
    monkeypatch.setitem(ab.LINE_RECIPES, "iron-gear-wheel", {
        "machine": "assembling-machine-1", "ingredients": ("iron-plate",), "amounts": (2,), "product_amount": 1,
    })
    monkeypatch.setitem(ab.LINE_RECIPES, "copper-cable", {
        "machine": "assembling-machine-1", "ingredients": ("copper-plate",), "amounts": (1,), "product_amount": 2,
    })

    # Exact s206151 stock: all direct ingredients of 7 splitters are stocked, plus 1032 gears & 1021 cables.
    stock = {
        "splitter": 0, "electronic-circuit": 57, "iron-plate": 1323,
        "transport-belt": 164, "iron-gear-wheel": 1032, "copper-cable": 1021,
    }
    borrowed: list[tuple[frozenset[str] | None, int | None]] = []

    def _fake_start(_c, _b, _s, _f, _item, _target, _ref, _emit, *, allowed_original_recipes=None, protected_lender_stock=None, **_kw):
        borrowed.append((allowed_original_recipes, protected_lender_stock))
        return f"loan:{sorted(allowed_original_recipes)}"

    monkeypatch.setattr(ab, "_start_bootstrap_loan", _fake_start)

    # Default off (even with stocked_ingredient_loan=True): direct ingredients are not gear/cable -> None.
    with use_session_config(OperationSessionConfig(stocked_ingredient_loan=True, transitive_stocked_loan=False)):
        assert ab._stocked_ingredient_loan(object(), object(), "nauvis", "player", "splitter", 7, (0, 0), lambda _m: None, stock) is None
        assert borrowed == []

    # Opt-in ON: borrows fullest transitive anchor (iron-gear-wheel=1032) because transport-belt (164 >= 28) is stocked.
    with use_session_config(OperationSessionConfig(stocked_ingredient_loan=True, transitive_stocked_loan=True)):
        res = ab._stocked_ingredient_loan(object(), object(), "nauvis", "player", "splitter", 7, (0, 0), lambda _m: None, stock)
        assert res == "loan:['iron-gear-wheel']"
        assert borrowed == [(frozenset({"iron-gear-wheel"}), 1)]

    # If transport-belt is short (10 < 28), iron-gear-wheel is NOT lent; copper-cable IS lent because electronic-circuit (57 >= 35) is stocked.
    borrowed.clear()
    short_belt = {**stock, "transport-belt": 10}
    with use_session_config(OperationSessionConfig(stocked_ingredient_loan=True, transitive_stocked_loan=True)):
        res = ab._stocked_ingredient_loan(object(), object(), "nauvis", "player", "splitter", 7, (0, 0), lambda _m: None, short_belt)
        assert res == "loan:['copper-cable']"
        assert borrowed == [(frozenset({"copper-cable"}), 1)]

    # If neither gear nor cable cell can be borrowed, falls back to direct stocked transport-belt (never electronic-circuit!).
    borrowed.clear()

    def _only_belt(_c, _b, _s, _f, _item, _target, _ref, _emit, *, allowed_original_recipes=None, protected_lender_stock=None, **_kw):
        borrowed.append((allowed_original_recipes, protected_lender_stock))
        if allowed_original_recipes == frozenset({"transport-belt"}):
            return "loan:['transport-belt']"
        return None

    monkeypatch.setattr(ab, "_start_bootstrap_loan", _only_belt)
    with use_session_config(OperationSessionConfig(stocked_ingredient_loan=False, transitive_stocked_loan=True)):
        res = ab._stocked_ingredient_loan(object(), object(), "nauvis", "player", "splitter", 7, (0, 0), lambda _m: None, stock)
        assert res == "loan:['transport-belt']"
        assert all(r != frozenset({"electronic-circuit"}) for r, _ in borrowed)
        assert borrowed[-1] == (frozenset({"transport-belt"}), 28)


def test_trunk_head_underground_bypass_jumps_adjacent_belt(monkeypatch):
    from planners.transport_occupancy import Occupant, RouteOccupancy
    from orchestrator import science_feedstocks
    from orchestrator.stage_transport import next_shared_consumer_port, shared_consumer_placements

    # Exact s206155 geometry: trunk_head at (25.5, -22.5), perpendicular feed_iron-plate at (26.5, -22.5) facing north.
    state = SimpleNamespace(recipe="iron-plate", origin=[-61.0, -10.0], variant="basic", vertical_mirror=True, furnace_count=6)
    row = trunks._new_row(state, "transport-belt")
    for consumer in ("iron-gear-wheel", "iron-stick", "pipe"):
        row["consumer_ports"][consumer] = {**next_shared_consumer_port(row), "rate": 1.0}
    head_port = row["consumer_ports"]["pipe"]
    head = (head_port["trunk_continuation"][0], head_port["trunk_continuation"][1])
    hx, hy = int(head[0] // 1), int(head[1] // 1)
    row["consumer_ports"]["electronic-circuit"] = {**next_shared_consumer_port(row), "rate": 1.0}

    # Build occupancy: standing eastbound belts at (hx-1, hy), (hx, hy) and perpendicular northbound belt at (hx+1, hy).
    occupants = (
        Occupant("live_entity", frozenset({(hx - 1, hy)}), name="transport-belt", direction="east"),
        Occupant("live_entity", frozenset({(hx, hy)}), name="transport-belt", direction="east"),
        Occupant("live_entity", frozenset({(hx + 1, hy)}), name="transport-belt", direction="north"),
    )
    occ = RouteOccupancy(occupants)

    monkeypatch.setattr(live_base, "entity_signatures_at", lambda _c, _s, _f, positions: {
        p: ({"name": "transport-belt", "direction": 4} if p == head else {"name": "NONE"})  # native east
        for p in positions
    })
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda _c, _b: 5)
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", lambda *_a, **_kw: SimpleNamespace(occupancy=occ))
    monkeypatch.setattr(science_feedstocks, "_district_reserved_tiles", lambda _b: set())
    monkeypatch.setattr(science_feedstocks, "owned_feedstock_power_tiles", lambda *_a, **_kw: set())
    monkeypatch.setattr(science_feedstocks, "_placeable", lambda _c, acts: all(
        (int(a["position"]["x"] // 1), int(a["position"]["y"] // 1)) != (hx + 1, hy) for a in acts
    ))

    # Default off -> cannot jump adjacent obstruction at hx+1 because entrance is also at hx+1.
    with use_session_config(OperationSessionConfig(trunk_head_underground_bypass=False)):
        assert trunks._bypass_unbuilt_branch(object(), SimpleNamespace(), "nauvis", "player", row, "electronic-circuit", head, "foundation_branch_iron-plate_3") is None

    # Opt-in ON -> converts owned head (hx, hy) to underground input and jumps cleanly to (hx+2, hy).
    with use_session_config(OperationSessionConfig(trunk_head_underground_bypass=True)):
        bypass = trunks._bypass_unbuilt_branch(object(), SimpleNamespace(), "nauvis", "player", row, "electronic-circuit", head, "foundation_branch_iron-plate_3")
    assert bypass is not None
    assert bypass["trunk_gap"] == 2
    assert bypass["head_underground"] is True
    placements = shared_consumer_placements(row, bypass)
    entrance, exit_ = placements[-2], placements[-1]
    assert entrance["underground_type"] == "input"
    assert (entrance["position"]["x"], entrance["position"]["y"]) == head
    assert exit_["underground_type"] == "output"
    assert (exit_["position"]["x"], exit_["position"]["y"]) == (head[0] + 2.0, head[1])

    # _verify_row accepts the saved head_underground=True port and rejects head_underground=True with trunk_gap=0.
    row["consumer_ports"]["electronic-circuit"] = bypass
    trunks._verify_row(state, row)
    bad_row = {**row, "consumer_ports": {**row["consumer_ports"], "electronic-circuit": {**bypass, "trunk_gap": 0}}}
    with pytest.raises(ValueError):
        trunks._verify_row(state, bad_row)

    # _retire_head_belt_if_present submits remove_entity while belt stands, then is a no-op once cleared.
    submitted = []
    monkeypatch.setattr(trunks, "_submit", lambda _c, _b, _s, plan, name, _emit, **_kw: submitted.append((name, plan)))
    with pytest.raises(trunks.WorkStateSignal) as sig:
        trunks._retire_head_belt_if_present(object(), SimpleNamespace(), "nauvis", "player", row, bypass, placements, "foundation_branch_iron-plate_3", lambda _m: None)
    assert sig.value.code == "science_source_construction"
    assert len(submitted) == 1
    assert submitted[0][0] == "foundation_branch_iron-plate_3_retire_head"
    assert submitted[0][1]["phases"][0]["actions"][0]["action_type"] == "remove_entity"

    monkeypatch.setattr(live_base, "entity_signatures_at", lambda _c, _s, _f, positions: {p: {"name": "NONE"} for p in positions})
    trunks._retire_head_belt_if_present(object(), SimpleNamespace(), "nauvis", "player", row, bypass, placements, "foundation_branch_iron-plate_3", lambda _m: None)


def test_crude_expansion_strips_electric_energy_interface():
    from planners.infrastructure import strip_local_power
    from planners.resource_layouts import generate_pumpjack_source

    spots = [{"position": (10.5, 10.5), "direction": "south", "output": (11, 12)}]
    raw = generate_pumpjack_source(spots, [(11, 12)])
    raw_entities = {a["entity"] for ph in raw["phases"] for a in ph["actions"]}
    assert "electric-energy-interface" in raw_entities

    cleaned = strip_local_power(raw, remove_substations=False)
    cleaned_entities = {a["entity"] for ph in cleaned["phases"] for a in ph["actions"]}
    assert "electric-energy-interface" not in cleaned_entities
    assert "pumpjack" in cleaned_entities
    assert "substation" in cleaned_entities


def test_exclude_science_feedstock_chemical_isolates_oil_cell_and_ladder(tmp_path, monkeypatch):
    from orchestrator import science_feedstocks, stage_chemical
    from orchestrator.session_config import use_session_bridge

    bridge = SimpleNamespace(episode_id="ep-chem", script_output=tmp_path)
    sf_dir = tmp_path / "science-feedstocks" / "ep-chem"
    sf_dir.mkdir(parents=True)
    # Exact s99615 dedicated science plastic-bar plant at (24.5, -53.5).
    (sf_dir / "nauvis-player.json").write_text(json.dumps({
        "version": 1,
        "episode_id": "ep-chem",
        "surface": "nauvis",
        "force": "player",
        "sources": {
            '["plastic-bar","advanced-circuit"]': {
                "dispatch_started": True,
                "manifest": {
                    "item": "plastic-bar",
                    "consumer": "advanced-circuit",
                    "centre": [24.5, -53.5],
                    "direction": "north",
                    "endpoint": [24.5, -56.5, "north"],
                    "dependencies": {},
                    "plan": {
                        "surface": "nauvis",
                        "force": "player",
                        "phases": [{
                            "name": "plastic_science",
                            "actions": [{
                                "action_type": "place_ghost",
                                "entity": "chemical-plant",
                                "recipe": "plastic-bar",
                                "direction": "north",
                                "position": {"x": 24.5, "y": -53.5},
                            }],
                        }],
                    },
                },
            },
        },
    }))
    monkeypatch.setattr(science_feedstocks, "_load", lambda path, _ep: json.loads(path.read_text()))

    assert science_feedstocks.owned_chemical_machine_positions(bridge, "nauvis", "player", "plastic-bar") == ((24.5, -53.5),)
    assert science_feedstocks.owned_chemical_machine_positions(bridge, "nauvis", "player", "sulfur") == ()

    # Fake find_line that returns the science plastic plant unless excluded.
    def _fake_find_line(_c, _s, _f, recipe, machine, *, exclude_positions=frozenset(), **_kw):
        if recipe != "plastic-bar" or machine != "chemical-plant":
            return None
        if (24.5, -53.5) in exclude_positions:
            return None
        return SimpleNamespace(
            recipe="plastic-bar", machine_positions=((24.5, -53.5),),
            machine_count=1, working_count=1, produced_count=8,
        )

    monkeypatch.setattr(live_base, "find_line", _fake_find_line)
    monkeypatch.setattr(live_base, "nearest_container", lambda *_a, **_kw: (10.5, 10.5))
    monkeypatch.setitem(ab.LINE_RECIPES, "plastic-bar", {
        "machine": "chemical-plant", "ingredients": ("coal", "petroleum-gas"), "amounts": (1, 20), "product_amount": 2,
    })

    # Default off -> science plant hijacks BOTH _existing_outputs and _production_started.
    with use_session_config(OperationSessionConfig(exclude_science_feedstock_chemical=False)), use_session_bridge(bridge):
        assert stage_chemical._existing_outputs(object(), "nauvis", "player", bridge=bridge) == {"plastic-bar": (10.5, 10.5)}
        assert ab._production_started(object(), "nauvis", "player", "plastic-bar") is True

    # Opt-in ON -> science plant is excluded from BOTH _existing_outputs and _production_started (via active bridge).
    with use_session_config(OperationSessionConfig(exclude_science_feedstock_chemical=True)), use_session_bridge(bridge):
        assert stage_chemical._existing_outputs(object(), "nauvis", "player", bridge=bridge) == {}
        assert ab._production_started(object(), "nauvis", "player", "plastic-bar") is False
