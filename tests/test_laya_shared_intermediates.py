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


def intermediate_world(tick=0, *, crafts=0, missing=None, copper_furnaces=None):
    from planners.recipe_data import LINE_RECIPES

    recipes = {}
    items = [GEARS, CABLE, "transport-belt", "inserter", "electronic-circuit", "advanced-circuit"]
    if copper_furnaces is not None:
        items.append("copper-plate")
    for item in items:
        spec = LINE_RECIPES[item]
        recipes[item] = {"enabled": True, "energy_ticks": int(spec["craft_time"] * 60),
                         "machine_speeds": {"assembling-machine-1": .5, "electric-furnace": 2.0},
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
    for index in range(copper_furnaces or 0):
        machines.append({"recipe": "copper-plate", "name": "electric-furnace", "status": "full_output",
                         "unit_number": 30 + index, "products_finished": 10})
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
    assert demand[GEARS]["minimum_machines"] == 2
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
    assert result[CABLE]["minimum_machines"] == 1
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


@pytest.mark.parametrize(("item", "furnaces", "count"), [(CABLE, 6, 2), (CABLE, 3, 1),
    (GEARS, 30, PROMOTED_LINE_MIN_MACHINES)])
def test_shared_choice_submits_one_funded_belt_layout_and_recovers_it(monkeypatch, tmp_path, item, furnaces, count):
    import json
    from orchestrator import construction_coverage, stage_recovery, stage_transport
    from orchestrator.extraction_transport import planned_footprint_tiles
    from orchestrator.operation_invocations import Invocations
    from orchestrator.operation_session import DeterministicSession
    from orchestrator.work_state import WorkStateSignal
    from planners.plan_validation import validate_no_collisions
    from training.laya_chain_facts import shared_intermediate_candidates
    from training.laya_ops_runner import add_shared_intermediate_options

    layouts = []
    provider = (100.5, 100.5)
    source = (-18.5, .5)
    raw = "copper-plate" if item == CABLE else "iron-plate"
    route_tier = "transport-belt" if item == CABLE else "fast-transport-belt"
    report = tmp_path / "layout.json"
    session = DeterministicSession.__new__(DeterministicSession)
    session.invocations = Invocations(tmp_path, "shared-test")
    bridge = SimpleNamespace(operation_invocations=session.invocations)
    session.client, session.bridge, session.reference_point, session.emit = object(), bridge, (0, 0), lambda _: None
    session._maintain_mall = lambda: None
    monkeypatch.setattr(builder, "MANAGED_INTERMEDIATE_SOURCES", {item: provider, raw: source})
    monkeypatch.setattr(builder, "_independent_mall_ready", lambda *_: True)
    monkeypatch.setattr(builder, "_conversion_origin", lambda *_a, **_kw: (0, 0))
    monkeypatch.setattr(builder.live_base, "available_items", lambda *_: {})
    monkeypatch.setattr(builder.live_base, "entity_at", lambda _c, _s, point: (
        {"name": route_tier, "type": "transport-belt", "direction": "east"} if point == source else None
    ))
    monkeypatch.setattr(builder.live_base, "occupied_tiles", lambda *a, **kw: {(-19, 0)})
    monkeypatch.setattr(builder.live_base, "transport_belt_direction_at", lambda *_: "east")
    interrupted_power = item == CABLE and count == 2

    def raise_stage(*_):
        if interrupted_power:
            raise WorkStateSignal("proposed roboport has no pole site", code="power_bridge_anchor_wait",
                                  classification="intended_difficulty", state="power_wait")

    monkeypatch.setattr(builder, "_power_and_raise_stage", raise_stage)
    monkeypatch.setattr(builder, "_connect_stage_feeds", lambda *a, **kw: None)
    monkeypatch.setattr(builder, "_ensure_plan_construction_coverage", lambda *a, **kw: None)
    monkeypatch.setattr(builder, "_retire_promoted_mall_slot", lambda *a, **kw: pytest.fail("retired the anchor"))
    monkeypatch.setattr(builder, "build_mining_stage", lambda *a, **kw: pytest.fail("chose extraction expansion"))

    ready_furnaces = 1
    monkeypatch.setattr(builder.live_base, "find_line", lambda *a, **kw: SimpleNamespace(
        working_count=0, output_blocked_ready_count=ready_furnaces,
    ))

    funded = False

    def check_funding(_client, _surface, _force, plan, name, *_):
        if not funded:
            raise construction_coverage.MaterialShortage(name, {"assembling-machine-2": count}, {})
        assert any(phase["name"] == f"bridge_{raw}_to_{item}" for phase in plan["phases"])

    def dispatch(_authorization, plan):
        validate_no_collisions([("shared_row", plan)])
        layouts.append(plan)
        count = sum(len(phase["actions"]) for phase in plan["phases"])
        report.write_text(json.dumps({"ok": True, "tick": 10, "failed_placements": 0, "recipe_failures": 0,
                                    "succeeded_placements": count, "placed_ghosts": count, "placed_entities": 0}))
        return report

    bridge.build_layout = dispatch
    monkeypatch.setattr(construction_coverage, "assert_affordable", check_funding)
    monkeypatch.setattr(construction_coverage, "clear_plan_clutter", lambda *a, **kw: None)
    monkeypatch.setattr(construction_coverage, "relocate_obstructing_poles", lambda *a, **kw: None)
    monkeypatch.setattr(construction_coverage, "_await_bot_built_infrastructure", lambda *a, **kw: None)
    installed = False
    monkeypatch.setattr(builder.live_base, "construction_entity_states",
                        lambda _c, _s, _f, targets: dict.fromkeys(targets, "installed" if installed else "pending"))

    params = {"item": item, "minimum_machines": count, "shared_line": True}
    if item == CABLE:
        board = {"needs": [{"item": "electronic-circuit", "goal_required_per_s": .5},
                          {"item": "advanced-circuit", "goal_required_per_s": .25}]}
        candidates = shared_intermediate_candidates(board, intermediate_world(copper_furnaces=furnaces),
                                                    None, [], {}, [])
        assert candidates[item]["required_per_s"] == 2.5
        assert candidates[item]["demand_target_machines"] == 2
        assert candidates[item]["required_upstream_per_s"] == 1.5 * count
        menu = {"options": [], "needs": []}
        add_shared_intermediate_options(menu, candidates, [])
        assert menu["options"][0]["params"] == params
        params = menu["options"][0]["params"]

    refused = session.run("production_service", **params)
    assert refused["code"] == "needs_extend"
    assert refused["details"]["machines"] == count
    assert refused["details"]["extraction"] == raw
    assert not layouts
    ready_furnaces = furnaces
    assert session.run("production_service", **params)["code"] == "material_shortage"
    assert not layouts
    funded = True
    first = session.run("production_service", **params)
    assert first["code"] == ("power_bridge_anchor_wait" if interrupted_power else
                             "intermediate_line_construction_wait"), first
    feed, = [phase["actions"] for phase in layouts[0]["phases"] if phase["name"] == f"bridge_{raw}_to_{item}"]
    assert feed and all(action["entity"] in {route_tier, route_tier.replace("transport-belt", "underground-belt")}
                        for action in feed)
    placements = [a for phase in layouts[0]["phases"] for a in phase["actions"]]
    machines = {(a["position"]["x"], a["position"]["y"]) for a in placements if a.get("recipe") == item}
    assert len(machines) == count
    assert sum(a.get("output_priority") == "left" for a in placements) == 1
    assert all(a["action_type"] == "place_ghost" for a in placements)

    session.invocations = bridge.operation_invocations = Invocations(tmp_path, "shared-test")
    retry_menu = {"options": [], "needs": []}
    add_shared_intermediate_options(retry_menu, {}, [first])
    assert retry_menu["options"][0]["params"] == params
    resumed = session.run("production_service", **retry_menu["options"][0]["params"])
    assert resumed["details"]["layout_sha256"] == first["details"]["layout_sha256"]
    assert len(layouts) == 1

    installed = True
    directions = {heading: direction for direction, heading in stage_transport._CARDINAL_DIRECTION.items()}
    signatures = {(a["position"]["x"], a["position"]["y"]):
                  {"direction": directions[a["direction"]], "output_priority": a.get("output_priority")}
                  for a in placements if a.get("direction") in directions}
    monkeypatch.setattr(builder.live_base, "entity_signatures_at",
                        lambda _c, _s, _f, points: {p: signatures[p] for p in points})
    monkeypatch.setattr(stage_recovery, "_through_belt_source", lambda *_: (7.5, 7.5))
    monkeypatch.setattr(builder.live_base, "find_line", lambda *a, **kw: SimpleNamespace(machine_positions=machines))
    powered = not interrupted_power
    repair_targets = []
    anchor, = [(a["position"]["x"], a["position"]["y"]) for a in placements if a["entity"] == "substation"]
    monkeypatch.setattr(builder.live_base, "machine_health", lambda _c, _s, points:
                        (dict.fromkeys(points, "working" if powered else "no_power"), dict.fromkeys(points, 0)))
    monkeypatch.setattr(builder.live_base, "entity_statuses", lambda _c, _s, points: dict.fromkeys(points, "working"))
    monkeypatch.setattr(builder.live_base, "pole_network_id", lambda _c, _s, point: 5 if point == anchor else None)
    monkeypatch.setattr(builder.live_base, "network_generation_kw", lambda _c, _s, _f, point:
                        100 if point == anchor and powered else 0)
    monkeypatch.setattr(stage_recovery, "ensure_logistic_coverage", lambda *a, **kw: None)

    def repair(_c, _b, _s, _f, target, _emit, *, reserved_tiles):
        assert target == anchor
        assert reserved_tiles == planned_footprint_tiles(layouts[0])
        repair_targets.append(target)
        return True  # An acknowledgement can still leave the owned row dark.

    monkeypatch.setattr(stage_recovery, "extend_power", repair)
    if interrupted_power:
        waiting = session.run("production_service", **params)
        assert waiting["code"] == "intermediate_line_power_wait"
        assert waiting["details"]["layout_sha256"] == first["details"]["layout_sha256"]
        assert repair_targets == [anchor]
        assert len(layouts) == 1
        powered = True
    first_craft = session.run("production_service", **params)
    assert first_craft["details"]["status"] == "first_craft_pending"
    assert repair_targets == ([anchor] if interrupted_power else [])
    monkeypatch.setattr(builder.live_base, "machine_health",
                        lambda _c, _s, points: (dict.fromkeys(points, "working"), dict.fromkeys(points, 1000)))
    assert session.run("production_service", **params)["ok"]
    assert len(layouts) == 1
    assert builder.MANAGED_INTERMEDIATE_SOURCES[item] == provider
