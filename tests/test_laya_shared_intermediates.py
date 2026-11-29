# Path: tests/test_laya_shared_intermediates.py | Purpose: Verify shared intermediate demand, commissioning, and exact row retry.
import copy
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder
from orchestrator.intermediate_scaling import PROMOTED_LINE_MIN_MACHINES
from training.laya_ops_runner import add_service_kit_facts
from training.laya_variants import apply, load_variant

pytestmark = pytest.mark.deterministic


GEARS = "iron-gear-wheel"
CABLE = "copper-cable"


def intermediate_world(tick=0, *, crafts=0, missing=None):
    from planners.recipe_data import LINE_RECIPES

    recipes = {}
    for item in (GEARS, CABLE, "transport-belt", "inserter", "electronic-circuit"):
        spec = LINE_RECIPES[item]
        recipes[item] = {"enabled": True, "energy_ticks": int(spec["craft_time"] * 60),
                         "machine_speeds": {"assembling-machine-1": .5},
                         "products": [{"name": item, "type": "item", "amount": spec.get("product_amount", 1),
                                       "probability": 1}],
                         "ingredients": [{"name": ingredient, "type": "item", "amount": count}
                                         for ingredient, count in zip(spec["ingredients"], spec["amounts"])]}
    def machine(item, unit, count, **kw):
        return {"name": "assembling-machine-1", "recipe": item, "unit_number": unit,
                "products_finished": count, "status": "working", **kw}
    machines = [machine(GEARS, 1, 0), machine(CABLE, 2, 0), machine("transport-belt", 10, crafts),
                machine("electronic-circuit", 20, 0)]
    if missing is not None:
        machines[-1].update(status="item_ingredient_shortage", missing_solid_ingredients=missing)
    return {"surface": "nauvis", "force": "player", "tick": tick, "recipe_observations": recipes,
            "machines": machines}


def test_shared_demand_merges_one_consumer_and_keeps_finite_bills_out():
    from training.laya_chain_facts import record_demand_sample, shared_intermediate_candidates

    samples = []
    facts = intermediate_world(tick=1200, crafts=30)
    board = {"needs": [{"item": "transport-belt", "goal_required_per_s": 2.4},
                      {"item": "inserter", "goal_required_per_s": .5},
                      {"item": "electronic-circuit", "required_per_s": 600, "goal_required_per_s": 0}]}
    for index in range(3):
        record_demand_sample(samples, intermediate_world(index * 600, crafts=index * 15), [])
    demand = shared_intermediate_candidates(board, facts, None, samples, {}, [])
    assert CABLE not in demand
    assert demand[GEARS]["consumers"]["transport-belt"] == {
        "planned_required_per_s": 1.2, "observed_craft_draw_per_s": 1.5, "repeatedly_starved_machines": 0}
    assert demand[GEARS]["required_per_s"] == 2.0
    assert demand[GEARS]["standing_nominal_capacity_per_s"] == 1.0
    assert demand[GEARS]["minimum_machines"] >= 6
    assert shared_intermediate_candidates({"needs": []}, facts, None, samples[:2], {}, []) == {}
    record_demand_sample(samples, intermediate_world(tick=1201), [{"current_recipe": "transport-belt"}])
    assert shared_intermediate_candidates({"needs": []}, facts, None, samples, {}, []) == {}


def test_shared_starvation_requires_the_same_ingredient_and_consumer_on_distinct_ticks():
    from training.laya_chain_facts import shared_intermediate_candidates

    before = intermediate_world(missing={CABLE: True})
    after = intermediate_world(120, missing={CABLE: True})
    board = {"needs": []}
    result = shared_intermediate_candidates(board, after, before, [], {}, [])
    assert result[CABLE]["consumers"]["electronic-circuit"]["repeatedly_starved_machines"] == 1
    assert result[CABLE]["required_per_s"] is None
    assert shared_intermediate_candidates(board, after, after, [], {}, []) == {}
    assert shared_intermediate_candidates(board, after, before, [], {CABLE: 3}, []) == {}
    assert shared_intermediate_candidates(board, after, before, [], {}, [{"current_recipe": "electronic-circuit"}]) == {}
    for wrong in ({"unit_number": 21}, {"missing_solid_ingredients": {"iron-plate": True}},
                  {"missing_solid_ingredients": {CABLE: True, "iron-plate": True}}):
        changed = copy.deepcopy(after)
        changed["machines"][-1].update(wrong)
        assert shared_intermediate_candidates(board, changed, before, [], {}, []) == {}


def test_shared_choice_keeps_mall_expansion_and_projects_only_its_own_bill():
    from training.laya_clean_runner import Settings
    from training.laya_ops_runner import add_shared_intermediate_options, shortages
    from training.laya_chain_facts import shared_intermediate_candidates

    assert Settings().ops_shared_intermediate_lines is False
    settings, _, _ = apply(load_variant(Path("docs/rl/laya_variants/ops-shared-intermediate-lines.json")))
    assert settings.ops_shared_intermediate_lines is True
    mall = {"option_id": "op.mall_slot.iron-gear-wheel", "family": "mall_slot", "params": {"item": GEARS}}
    ordinary = {"option_id": f"op.production_service.{GEARS}", "family": "production_service",
                "product": GEARS, "params": {"item": GEARS}, "features": {}}
    board = {"needs": [{"item": "transport-belt", "goal_required_per_s": 10}]}
    demand = shared_intermediate_candidates(board, intermediate_world(), None, [], {}, [])
    menu = {"options": [mall, ordinary], "needs": []}
    add_shared_intermediate_options(menu, demand, [])
    assert menu["options"][:2] == [mall, ordinary]
    option = menu["options"][-1]
    assert option["params"]["shared_line"] is True
    result = {"operation": "production_service", "params": option["params"], "ok": False,
              "code": "material_shortage", "details": {"stage": f"conversion_{GEARS}",
              "required": {"fast-splitter": 1}, "available": {}}, "stock_at": {"fast-splitter": 0}}
    history = [result, {"operation": "production_service", "params": ordinary["params"], "ok": True}]
    add_service_kit_facts(menu, history, {})
    assert shortages(history) == {"fast-splitter": 1}
    assert option["features"]["last_construction_shortfall"] == {"fast-splitter": 1}
    assert "last_construction_shortfall" not in ordinary["features"]
    pending = {**result, "code": "intermediate_line_construction_wait", "details": {"layout_sha256": "owned"}}
    resumed = {"options": [], "needs": []}
    add_shared_intermediate_options(resumed, {}, [pending])
    assert resumed["options"][0]["params"] == option["params"]


def test_explicit_shared_row_funds_the_feed_and_replays_the_owned_layout(monkeypatch, tmp_path):
    import json
    from orchestrator import stage_recovery
    from orchestrator.operation_invocations import Invocations
    from orchestrator.work_state import WorkStateSignal
    from planners.sandbox_infrastructure import build_layout_authorization

    calls, layouts = [], []
    provider = (100.5, 100.5)
    report = tmp_path / "layout.json"
    report.write_text(json.dumps({"ok": True, "tick": 10, "failed_placements": 0, "recipe_failures": 0}))
    bridge = SimpleNamespace(operation_invocations=Invocations(tmp_path, "shared-test"),
                             build_layout=lambda authorization, plan: report)
    monkeypatch.setattr(builder, "MANAGED_INTERMEDIATE_SOURCES", {GEARS: provider})
    monkeypatch.setattr(builder, "_independent_mall_ready", lambda *_: True)
    monkeypatch.setattr(builder, "_ingredient_sources", lambda *a, **kw: {"iron-plate": (9.5, 9.5)})
    monkeypatch.setattr(builder, "_promotion_upstream_shortfall", lambda *_: None)
    monkeypatch.setattr(builder, "_conversion_origin", lambda *_: (0, 0))
    monkeypatch.setattr(builder.live_base, "available_items", lambda *_: {})
    monkeypatch.setattr(builder, "_power_and_raise_stage", lambda *_: None)
    monkeypatch.setattr(builder, "_connect_stage_feeds", lambda *a, **kw: None)
    monkeypatch.setattr(builder, "_retire_promoted_mall_slot", lambda *a, **kw: pytest.fail("retired the anchor"))

    def preflight(*args, **kwargs):
        calls.append(kwargs)
        return ([{"action_type": "place_ghost", "entity": "fast-transport-belt", "direction": "east",
                  "position": {"x": -20.5, "y": -5.5}}], "fast-transport-belt")

    def submit(_client, target, _surface, plan, name, _emit, **kwargs):
        assert kwargs["require_funded"] is True
        layouts.append(plan)
        return target.build_layout(build_layout_authorization([(name, plan)]), plan)

    monkeypatch.setattr(builder, "preflight_ingredient_transport", preflight)
    monkeypatch.setattr(builder, "_submit", submit)
    installed = False
    monkeypatch.setattr(builder.live_base, "construction_entity_states",
                        lambda _c, _s, _f, targets: dict.fromkeys(targets, "installed" if installed else "pending"))

    def request():
        return builder.ensure_produced(object(), bridge, "nauvis", "player", GEARS, (0, 0), lambda _: None,
                                       minimum_machines=PROMOTED_LINE_MIN_MACHINES, shared_line=True)

    invocations = bridge.operation_invocations
    record = invocations.begin("production_service", {"item": GEARS, "shared_line": True})
    with invocations.capture_submissions(record, bridge), pytest.raises(WorkStateSignal) as first:
        request()
    assert first.value.code == "intermediate_line_construction_wait"
    assert calls[0]["destination_is_belt"] is True
    assert calls[0]["required_belt_type"] == "fast-transport-belt"
    assert [phase["name"] for phase in layouts[0]["phases"]].count(f"bridge_iron-plate_to_{GEARS}") == 1
    placements = [a for phase in layouts[0]["phases"] for a in phase["actions"]]
    machines = {(a["position"]["x"], a["position"]["y"]) for a in placements if a.get("recipe") == GEARS}
    assert len(machines) == PROMOTED_LINE_MIN_MACHINES
    assert sum(a.get("output_priority") == "left" for a in placements) == 1

    bridge.operation_invocations = Invocations(tmp_path, "shared-test")
    with pytest.raises(WorkStateSignal) as resumed:
        request()
    assert resumed.value.details["layout_sha256"] == first.value.details["layout_sha256"]
    assert len(layouts) == 1

    installed = True
    from orchestrator.stage_transport import _CARDINAL_DIRECTION
    directions = {heading: direction for direction, heading in _CARDINAL_DIRECTION.items()}
    signatures = {(a["position"]["x"], a["position"]["y"]):
                  {"direction": directions[a["direction"]], "output_priority": a.get("output_priority")}
                  for a in placements if a.get("direction") in directions}
    monkeypatch.setattr(builder.live_base, "entity_signatures_at",
                        lambda _c, _s, _f, points: {p: signatures[p] for p in points})
    monkeypatch.setattr(stage_recovery, "_through_belt_source", lambda *_: (7.5, 7.5))
    monkeypatch.setattr(builder.live_base, "find_line", lambda *a, **kw: SimpleNamespace(machine_positions=machines))
    monkeypatch.setattr(builder.live_base, "machine_health",
                        lambda _c, _s, points: (dict.fromkeys(points, "working"), dict.fromkeys(points, 0)))
    with pytest.raises(WorkStateSignal, match="first_craft_pending"):
        request()
    monkeypatch.setattr(builder.live_base, "machine_health",
                        lambda _c, _s, points: (dict.fromkeys(points, "working"), dict.fromkeys(points, 1000)))
    assert request() != provider
    assert len(layouts) == 1
    assert builder.MANAGED_INTERMEDIATE_SOURCES[GEARS] == provider
