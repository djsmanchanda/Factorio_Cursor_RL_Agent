# Path: tests/test_laya_terminal_provider.py | Purpose: Protect terminal-only provider publishing for permanent cells.

import math
from types import SimpleNamespace

from orchestrator import autonomous_builder as builder, construction_coverage, live_base, stage_recovery, stage_transport
from orchestrator.material_reservations import plan_material_bill
from orchestrator.stage_transport import _publish_output_chest
from planners.belt_bridge import UNDERGROUND_REACH
from planners.local_layout_planner import LocalLayoutPlanner
from planners.plan_validation import actions, validate_build_plan, validate_no_collisions
from planners.recipe_data import LINE_RECIPES
from tests.support.belt_flow import inserter_transfer, step, tile_of, trace


def _plan():
    return LocalLayoutPlanner().generate_line_layout(
        "copper-cable", 2, 0, 0, belt_type="transport-belt",
        inserter_type="inserter", feed_style="chest", terminal_collector=True,
    )


def test_six_machine_permanent_cable_reaches_a_single_capped_logistic_provider(monkeypatch):
    source = (-18.5, 0.5)
    client = SimpleNamespace(command=lambda _: "")
    submitted = {}
    provider_events = []
    bars = {}

    def submit(_c, _b, _s, plan, owner, _emit, **_kw):
        validate_build_plan(plan)
        submitted[owner] = plan

    def occupied(*_):
        return {tile_of(source)}.union(*(builder.planned_footprint_tiles(plan) for plan in submitted.values()))

    def build_layout(authorization, plan):
        phase = plan["phases"][0]["name"]
        owner = "conversion_copper-cable" if phase != "configure_bot_built" else phase
        submit(None, None, None, plan, owner, None)
        placements = sum(a["action_type"] == "place_ghost" for a in actions(plan))
        for action in actions(plan):
            if action["entity"] != "passive-provider-chest":
                continue
            point = stage_recovery._point(action)
            if action["action_type"] == "place_ghost":
                assert "inventory_limit" not in action
                provider_events.append(("ghost", point))
            else:
                assert action["action_type"] == "configure_entity"
                assert provider_events[-1] == ("installed", point)
                limit = action["inventory_limit"]
                assert limit["name"] == "copper-cable"
                bars[point] = math.ceil(limit["count"] / 200) + 1
                provider_events.append(("configured", point))
        return {"ok": True, "attempted_placements": placements,
                "succeeded_placements": placements, "placed_ghosts": placements, "placed_entities": 0}

    def construct_provider(_client, _surface, _force, targets, _emit, **_kwargs):
        point, = (point for name, point in targets if name == "passive-provider-chest")
        assert provider_events == [("ghost", point)]
        assert not bars
        provider_events.append(("installed", point))

    for name in ("_power_and_raise_stage", "_diagnose_machines"):
        monkeypatch.setattr(builder, name, lambda *a, **k: None)
    monkeypatch.setattr(stage_transport, "_submit", submit)
    for name in ("assert_affordable", "clear_plan_clutter", "relocate_obstructing_poles"):
        monkeypatch.setattr(construction_coverage, name, lambda *a, **k: None)
    monkeypatch.setattr(builder, "_ensure_plan_construction_coverage", lambda *_: None)
    monkeypatch.setattr(construction_coverage, "_await_bot_built_infrastructure", construct_provider)
    monkeypatch.setattr(stage_transport, "_wait_for_ghosts", lambda *a, **kw: 0)
    monkeypatch.setattr(live_base, "construction_entity_states", lambda _c, _s, _f, keys: dict.fromkeys(keys, "unplaced"))
    monkeypatch.setattr(live_base, "entity_at", lambda _c, _s, point: (
        {"name": "transport-belt", "type": "transport-belt"} if point == source else None
    ))
    monkeypatch.setattr(live_base, "transport_belt_direction_at", lambda *_: "east")
    monkeypatch.setattr(live_base, "occupied_tiles", occupied)
    monkeypatch.setattr(live_base, "available_items", lambda *_: {"transport-belt": 100})
    monkeypatch.setattr(live_base, "unpowered_entities", lambda *_: [])

    result = builder.build_conversion_stage(
        client, SimpleNamespace(build_layout=build_layout), "nauvis", "player", "copper-cable", {"copper-plate": source},
        source, lambda _: None, placement_origin=(0, 0), machine_count=6,
        inserter_type="fast-inserter", terminal_provider_only=True, provider_stock_target=600,
    )
    row = submitted["conversion_copper-cable"]
    route = submitted["bridge_copper-plate_to_copper-cable"]
    validate_no_collisions(list(submitted.items()))
    bill = plan_material_bill(row)
    assert bill.get("passive-provider-chest") == 1
    assert not {"steel-chest", "infinity-chest", "requester-chest"} & bill.keys()
    provider, = (a for a in actions(row) if a["entity"] == "passive-provider-chest")
    assert "inventory_limit" not in provider
    config, = actions(submitted["configure_bot_built"])
    assert config["inventory_limit"] == {
        "name": "copper-cable", "count": 600,
        "minimum_stacks_by_group": {"production": 1, "logistics": 1, "intermediate-products": 1},
    }
    assert provider_events == [(stage, result) for stage in ("ghost", "installed", "configured")]
    assert bars == {result: 4}
    assert tile_of(result) == tile_of(stage_recovery._point(provider))
    assert all(a["entity"].endswith("belt") for a in actions(route))
    incoming = [*actions(route), *(a for a in actions(row)
                                  if a["entity"] == "transport-belt" and a["position"]["y"] == 0.5)]
    output = [a for a in actions(row) if a["entity"] == "transport-belt" and a["position"]["y"] == 6.5]
    row_actions = {tile_of(stage_recovery._point(a)): a for a in actions(row)}
    machines = [a for a in actions(row) if a.get("recipe") == "copper-cable"]
    assert len(machines) == 6
    plates = trace(incoming, tile_of(source), blocked=set(), reserved=set(), reach=UNDERGROUND_REACH)
    assert plates.last_tile == (17, 0)
    inserters = {inserter_transfer(a)[0]: inserter_transfer(a)[1]
                 for a in actions(row) if a["entity"].endswith("inserter")}
    # Trace one craft from each real inlet to the logistic provider's only insertion endpoint.
    for machine in machines:
        x, _ = tile_of(stage_recovery._point(machine))
        assert row_actions[x, 0] in incoming and inserters[x, 0] == (x, 2)
        assert inserters[x, 4] == (x, 6)
    cables = trace(output, (0, 6), blocked=set(), reserved=set(), reach=UNDERGROUND_REACH)
    assert inserters[cables.last_tile] == tile_of(result)
    assert LINE_RECIPES["copper-cable"]["ingredients"] == ["copper-plate"]
    assert provider["entity"] == "passive-provider-chest"

    report = {"ok": True, "tick": 1, "failed_placements": 0, "recipe_failures": 0}
    entries = [{"plan": plan, "report": report} for plan in submitted.values()]
    bridge = SimpleNamespace(operation_invocations=SimpleNamespace(returned_plans=lambda: entries))
    feeds, modes, prototypes = stage_recovery._owned_stage_feed_contract(
        bridge, "nauvis", "player", "copper-cable", [stage_recovery._point(a) for a in machines],
    )
    assert feeds == {"copper-plate": (-1.5, 0.5)}
    assert modes == {"copper-plate": "belt"}
    assert prototypes == {"copper-plate": "transport-belt"}
    assert list(actions(route)) == stage_recovery._selected_routes(
        entries, "copper-cable", "copper-plate", feeds["copper-plate"], heading="east",
    )


def test_the_default_still_publishes_every_collector():
    plan = _plan()
    _publish_output_chest(plan)
    bill = plan_material_bill(plan)
    assert bill.get("passive-provider-chest") == 8
    assert bill.get("steel-chest") is None
