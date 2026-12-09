# Path: tests/test_wave20_retry_and_delivery.py | Purpose: Replay the Wave 19 steel collision and low copper delivery.

from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder, construction_coverage as coverage, stage_transport
from orchestrator.laya_knowledge import load_guideline_context
from planners import smelter_block
from training import laya_variants
from training.laya_factory_status import bottleneck_chain, compact_status, compile_status, physical_supply
from training.laya_guided_policy import GuidedPolicy, load_preferences
from training.laya_ops_runner import OPS_CATALOG, apply_site_retry_facts, site_retry_observation


ROOT = Path(__file__).resolve().parents[1]
PUMP = {"item": "pumpjack", "stock_target": 1}
SPLIT = {"x": 149.5, "y": 20}


@pytest.fixture
def collision(monkeypatch):
    blocker = {"phase": "steel_iron_split", "action_type": "place_ghost", "entity": "splitter",
               "position": SPLIT, "reason": "create_entity_returned_nil"}
    plan = {"surface": "nauvis", "force": "player", "phases": [
        {"name": blocker["phase"], "actions": [{k: blocker[k] for k in ("action_type", "entity", "position")}]}]}
    bridge = SimpleNamespace(build_layout=lambda *_: {
        "ok": False, "attempted_placements": 1, "placement_failures": [blocker],
    })
    monkeypatch.setattr(coverage, "load_json", lambda report: report)
    monkeypatch.setattr(coverage, "assert_affordable", lambda *_: None)
    monkeypatch.setattr(coverage, "clear_plan_clutter", lambda *_: None)
    monkeypatch.setattr(coverage, "relocate_obstructing_poles", lambda *_: None)
    monkeypatch.setattr(coverage, "build_layout_authorization", lambda *_: object())
    with pytest.raises(coverage.StuckError) as refused:
        coverage._submit(object(), bridge, "nauvis", plan, "steel_district", lambda _: None)
    return refused.value


def test_collision_facts_reach_produce_and_the_existing_guideline(collision):
    details = collision.details
    assert collision.code == "infrastructure_collision"
    assert (details["plan"], details["phase"], details["blocker_positions"]) == (
        "steel_district", "steel_iron_split", [SPLIT],
    )
    assert details["site_bounds"] == [[148, 19], [152, 22]]
    stock = {"pumpjack": 0, "splitter": 1}
    projects = {"steel_district": {"state": "ready", "required": {"splitter": 1}, "reserved": {"splitter": 1}}}
    failure = {"operation": "produce", "params": PUMP, "code": collision.code, "ok": False, "details": details,
               "state": collision.state, "classification": collision.classification, "tick": 996541}
    def site(bounds):
        assert bounds == details["site_bounds"]
        return "same splitter tiles"

    failure["site_retry_observation"] = site_retry_observation(failure, stock, projects, site)
    history = [failure, {**failure, "tick": 1021402}]
    original = {"options": [{"family": "produce", "option_id": "op.produce.pumpjack", "product": "pumpjack",
                             "need_id": "stock:pumpjack", "params": PUMP, "features": {"funded_ready": True}},
                            {"family": "wait", "option_id": "wait.300", "need_id": "wait", "features": {}}]}

    def assess(stock_now=stock, projects_now=projects, site_now=site):
        menu = deepcopy(original)
        apply_site_retry_facts(menu, history, 1021403, stock_now, projects_now, site_now)
        assert [o["option_id"] for o in menu["options"]] == ["op.produce.pumpjack", "wait.300"]
        return menu

    menu = assess()
    features = menu["options"][0]["features"]
    assert features["site_blocker"] == "infrastructure_collision"
    assert features["site_blocker_details"]["blocker_positions"] == [SPLIT]
    assert features["unchanged_failure"] and features["site_blocker_unchanged"]
    assert not features.get("funded_ready")
    policy = GuidedPolicy(seed=1, epsilon=0, preferences=load_preferences(ROOT / OPS_CATALOG))
    state = {"guidelines": [{"rule_id": "mission.ops-no-blind-retry"}]}
    row, _ = policy.distribution(state, menu)
    assert row["rules"] == ["mission.ops-no-blind-retry"]
    assert row["weight"] == 0.05
    for changed in (
        assess(stock_now={**stock, "pumpjack": 1}),
        assess(projects_now={"steel_district": {**projects["steel_district"], "reserved": {}}}),
        assess(site_now=lambda _: "splitter moved"),
    ):
        assert not changed["options"][0]["features"]["unchanged_failure"]


def test_generic_typed_fault_is_bound_to_the_exact_attempt():
    failure = {"operation": "grow", "params": {"item": "gear", "machines": 1},
               "code": "new_typed_fault", "state": "failed", "ok": False, "product_delta": 0}
    failure["site_retry_observation"] = site_retry_observation(failure, {}, {}, None)
    opts = [{"family": "grow", "option_id": f"grow.gear.{size}", "params": {"item": "gear", "machines": size},
             "features": {}} for size in (1, 2)]
    apply_site_retry_facts({"options": opts}, [failure], 1, {}, {})
    assert opts[0]["features"]["unchanged_failure"] and opts[0]["features"]["repeat_without_output"]
    assert not opts[1]["features"]
    apply_site_retry_facts({"options": opts}, [failure, {"operation": "foundation", "ok": True}], 2, {}, {})
    assert not opts[0]["features"]["unchanged_failure"]


@pytest.mark.parametrize("other_side_clear", [False, True])
def test_steel_preflights_live_splitters_before_any_reservation(monkeypatch, tmp_path, other_side_clear):
    ledger = SimpleNamespace(path=tmp_path / "materials.json", surface="nauvis", force="player")
    ledger.path.with_suffix(".steel-seed.json").write_text("{}")
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(builder, "_power_generation_capability_started", lambda *_: True)
    monkeypatch.setattr(builder, "_bootstrap_state", lambda _: SimpleNamespace(replacement_provider=(148.5, 20.5)))
    monkeypatch.setattr(stage_transport, "_through_belt_source", lambda *_: (148.5, 20.5))
    monkeypatch.setattr(stage_transport, "_plan_belt_transport", lambda *a, **k: ([], "transport-belt", False))
    monkeypatch.setattr(builder.live_base, "transport_belt_direction_at", lambda *_: "east")
    monkeypatch.setattr(builder.live_base, "entity_at", lambda *_: None)
    occupied = {(148, 19), (149, 19)}
    if not other_side_clear:
        occupied.update({(148, 21), (149, 21)})
    events = []

    def footprint(*_args, **_kwargs):
        events.append("survey")
        return occupied

    def selected(item, count, *, origin_x, origin_y, variant):
        return {"phases": [{"name": "steel_row", "actions": [
            {"action_type": "place_ghost", "entity": "electric-furnace",
             "position": {"x": origin_x + 0.5, "y": origin_y + 0.5}},
        ]}]}

    def affordable(*args, **kwargs):
        events.append("reservation ok")
        assert args[3]["phases"][0]["actions"][0]["position"] == {"x": 149.5, "y": 21}

    def stop_after_selection(*_args, **_kwargs):
        raise builder.ProductionPrerequisiteDeferred("stop after selection")

    monkeypatch.setattr(builder.live_base, "occupied_tiles", footprint)
    monkeypatch.setattr(smelter_block, "generate_managed_refinery_plan", selected)
    monkeypatch.setattr(smelter_block, "refinery_interfaces",
                        lambda *a, **k: SimpleNamespace(provider=(164.5, 0.5), power_anchor=(165, 1),
                                                        ore_inputs=[(160.5, 0.5)]))
    monkeypatch.setattr(builder, "assert_affordable", affordable)
    monkeypatch.setattr(builder, "_submit", stop_after_selection)
    args = (SimpleNamespace(command=lambda *_: ""), object(), "nauvis", "player", (128, 0), {}, lambda _: None)
    if not other_side_clear:
        with pytest.raises(coverage.StuckError, match="before material reservation") as refused:
            builder._prep_steel_district(*args)
        assert refused.value.details["blocked_tiles"] == [[149, 19]]
        assert "reservation ok" not in events
        return
    assert builder._prep_steel_district(*args) is False
    assert events[0] == "survey" and events[-1] == "reservation ok"
    record = json.loads(ledger.path.with_suffix(".steel-district.json").read_text())
    assert record["site"] == {"split_side": 1, "origin": [144, 0]}


def test_collided_paid_steel_record_is_not_reserved_again_or_abandoned(monkeypatch, tmp_path):
    ledger = SimpleNamespace(path=tmp_path / "materials.json", surface="nauvis", force="player")
    ledger.path.with_suffix(".steel-seed.json").write_text("{}")
    district = ledger.path.with_suffix(".steel-district.json")
    record = {"plan": {"phases": [{"name": "steel_iron_split", "actions": [
        {"action_type": "place_ghost", "entity": "splitter", "direction": "east", "position": SPLIT},
    ]}]}}
    district.write_text(json.dumps(record))
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(builder.live_base, "occupied_tiles", lambda *a, **k: {(149, 19)})
    monkeypatch.setattr(builder.live_base, "plan_construction_status",
                        lambda *a: {"installed": {}, "pending": {"electric-furnace": 6}})
    monkeypatch.setattr(builder, "assert_affordable", lambda *a, **k: pytest.fail("reservation before clearance"))
    monkeypatch.setattr(builder, "_submit", lambda *a, **k: pytest.fail("submission before clearance"))
    with pytest.raises(coverage.StuckError, match="before material reservation"):
        builder._promote_compact_steel(SimpleNamespace(command=lambda *_: ""), object(), "nauvis", "player",
                                       (128, 0), lambda _: None)
    assert json.loads(district.read_text()) == record


@pytest.mark.parametrize("window, rate_text", [(860, "0.767"), (1056, "0.625")])
def test_copper_delivery_shortfall_stays_visible_with_stock_and_spare_capacity(window, rate_text):
    items = {"copper-plate": 4809}
    machines = [{"recipe": "copper-plate", "name": "electric-furnace",
                 "status": "full_output" if i < 11 else "working"} for i in range(13)]
    facts = {"machines": machines, "networks": {"1": {"items": items}}, "recipes": {"copper-plate": {
        "ingredients": [{"name": "copper-ore", "amount": 1}], "product_amount": 1, "energy_ticks": 192}}}
    flows = {"production": {"copper-plate": {"per_second": 0.719}}}
    local = {"window_ticks": window, "machines": {"copper-plate": [
        {"delivery_delta": count} for count in [0] * 11 + [9, 2]]}}
    board = compile_status(facts, {"copper-plate": 7.292}, flows, local=local)
    copper = board["needs"][0]
    assert copper["capacity_per_s"] == 8.125 and copper["measured_per_s"] == 0.719
    assert copper["delivery_per_s"] == pytest.approx(11 * 60 / window) and copper["condition"] == "delivery_short"
    assert f"{rate_text}/7.292/s delivered" in bottleneck_chain(board)[0]
    physical = physical_supply(board, local, None, include_machines=False)
    assert "machines" not in physical
    assert physical["rates"]["copper-plate"]["status_counts"] == {"full_output": 11, "working": 2}
    assert compact_status(board)["needs"][0]["delivered"] == float(rate_text)


def test_repeat_preference_only_changes_the_quoted_variant(tmp_path, monkeypatch):
    # load_guideline_context restricts catalogs and quoted sources to docs/rl.
    rl = tmp_path / "docs/rl"
    variants = rl / "laya_variants"
    variants.mkdir(parents=True)
    for name in ("Laya_Strategy_Guidelines.md", "laya_ops_guidelines.json",
                 "laya_variants/ops-repeat-without-output.md"):
        (rl / name).write_bytes((ROOT / "docs/rl" / name).read_bytes())
    (rl.parent / "system_invariants.md").write_bytes((ROOT / "docs/system_invariants.md").read_bytes())
    monkeypatch.setattr(laya_variants, "ROOT", tmp_path)
    monkeypatch.setattr(laya_variants, "GENERATED", variants / "generated")
    variant = laya_variants.load_variant(ROOT / "docs/rl/laya_variants/ops-repeat-without-output.json")
    settings, _, _ = laya_variants.apply(variant)
    scopes = ("mission.decide",)
    base = load_guideline_context(tmp_path, scopes, catalog=OPS_CATALOG, max_rules=32)
    patched = load_guideline_context(tmp_path, scopes, catalog=settings.catalog, max_rules=32)
    rule_id = "mission.ops-no-blind-retry"
    base_prefs = load_preferences(tmp_path / OPS_CATALOG)
    assert {"when": {"repeat_without_output": True}, "weight": 0.05} not in base_prefs[rule_id]
    patched_prefs = load_preferences(tmp_path / settings.catalog)
    assert patched_prefs.pop(rule_id) == base_prefs.pop(rule_id) + [
        {"when": {"repeat_without_output": True}, "weight": 0.05},
    ]
    assert patched_prefs == base_prefs
    assert [r["rule_id"] for r in patched["guidelines"]] == [r["rule_id"] for r in base["guidelines"]]
