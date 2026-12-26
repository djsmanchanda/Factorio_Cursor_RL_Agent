# Path: tests/test_conversion_growth_routes.py | Purpose: Preflight conversion feeds against future refinery footprints.
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, live_base
from planners.local_layout_planner import LocalLayoutPlanner
from planners.plan_validation import validate_no_collisions
from planners.transport_occupancy import RouteOccupancy

BRIDGE = SimpleNamespace(episode_id="ep-1")
RECIPE = "productivity-module"


def reserve(monkeypatch, tiles, **scope):
    states = [SimpleNamespace(reservations={"refinery_growth": tiles})]
    ledger = SimpleNamespace(episode_id=BRIDGE.episode_id, surface="nauvis", force="player", states=lambda: states)
    vars(ledger).update(scope)
    monkeypatch.setattr(ab, "_BOOTSTRAP_DISTRICT_LEDGER", ledger)


def world(monkeypatch, sources, extra=(), belt=None):
    providers = {p: {"name": "passive-provider-chest", "type": "logistic-container", "force": "player"}
                 for p in sources.values()}
    if belt:
        providers[belt] = {"name": "transport-belt", "type": "transport-belt", "force": "player"}
    occupied = {(int(x // 1), int(y // 1)) for x, y in providers}
    stock = {"transport-belt": 400, "underground-belt": 40, "fast-transport-belt": 200,
             "inserter": 50, "fast-inserter": 50}
    monkeypatch.setattr(live_base, "entity_at", lambda c, s, p: providers.get(p))
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *a, **kw: occupied | set(extra))
    monkeypatch.setattr(live_base, "available_items", lambda *a: stock.copy())
    monkeypatch.setattr(live_base, "transport_belt_direction_at", lambda c, s, p: "east" if p == belt else None)
    monkeypatch.setattr(live_base, "entity_signatures_at",
                        lambda c, s, f, points: {belt: {"name": "transport-belt", "direction": 4}} if belt else {})
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot",
                        lambda *a, **kw: SimpleNamespace(occupancy=RouteOccupancy(())))


def chest_row(origin=(0, 0)):
    plan = LocalLayoutPlanner().generate_line_layout(
        RECIPE, 1, *origin, belt_type="transport-belt", inserter_type="inserter",
        feed_style="chest", terminal_collector=True,
    )
    return plan, {a["infinity_filter"]: (a["position"]["x"], a["position"]["y"])
                  for a in ab.plan_actions(plan) if a.get("entity") == "infinity-chest"}


def preflight(plan, sources, *, force=True, client=None, recipe=RECIPE, **kwargs):
    return ab._conversion_feed_plan(
        client or SimpleNamespace(), BRIDGE, "nauvis", "player", recipe, plan, sources, 1,
        "transport-belt", "east", lambda _: None, allow_logistic_inputs=False,
        max_belt_route_tiles=None, force_belt_inputs=force, **kwargs,
    )[2]


def rect(x0, x1, y0, y1):
    return {(x, y) for x in range(x0, x1) for y in range(y0, y1)}


def tiles(actions):
    return ab.planned_footprint_tiles({"phases": [{"actions": actions}]})


def test_two_chest_feeds_detour_together_before_submission(monkeypatch):
    plan, feeds = chest_row()
    x, y = feeds["advanced-circuit"]
    left, top = int(x) - 8, int(y) - 14
    growth = rect(left, left + 16, top, top + 10)
    sources = {"advanced-circuit": (x - 2, top - 4.5),
               "electronic-circuit": (feeds["electronic-circuit"][0] + 2, top - 4.5)}
    world(monkeypatch, sources)
    # Without the reservation the existing route actually crosses the district.
    actions, _ = ab.preflight_ingredient_transport(
        object(), "nauvis", "player", RECIPE, "advanced-circuit", sources["advanced-circuit"], (x, y), 1,
        max_belt_route_tiles=None, mode="belt", additional_blocked=ab.planned_footprint_tiles(plan),
    )
    assert tiles(actions) & growth
    reserve(monkeypatch, growth)
    submitted = []
    monkeypatch.setattr(ab, "_submit", lambda c, b, s, p, *a, **kw: submitted.append(p))
    monkeypatch.setattr(ab, "_power_and_raise_stage", lambda *a, **kw: None)
    monkeypatch.setattr(ab, "_diagnose_machines", lambda *a, **kw: [])
    monkeypatch.setattr(ab, "ensure_ingredient_transport", lambda *a, **kw: pytest.fail("late reroute"))
    ab.build_conversion_stage(
        SimpleNamespace(), BRIDGE, "nauvis", "player", RECIPE, sources, (0, 0), lambda _: None,
        placement_origin=(0, 0), machine_count=1, belt_type="transport-belt", inserter_type="inserter",
        allow_logistic_inputs=False, force_belt_inputs=True,
    )
    combined, = submitted
    assert {p["name"] for p in combined["phases"] if p["name"].startswith("bridge_")} == {
        f"bridge_{item}_to_{RECIPE}" for item in sources}
    assert not ab.planned_footprint_tiles(combined) & growth
    validate_no_collisions([(RECIPE, combined)])


def test_standing_supply_belt_at_boundary_can_continue(monkeypatch):
    plan, feeds = chest_row((10, 0))
    x, y = feeds["advanced-circuit"]
    head = (x - 8, y)
    tx, ty = int(head[0] // 1), int(head[1] // 1)
    growth = rect(tx - 4, tx + 1, ty - 2, ty + 3)
    ex, ey = feeds["electronic-circuit"]
    sources = {"advanced-circuit": head, "electronic-circuit": (ex - 8, ey + 5)}
    world(monkeypatch, sources, belt=head)
    reserve(monkeypatch, growth)
    routes = preflight(plan, sources, client=SimpleNamespace(command=lambda _: "NONE"))
    assert set(routes) == set(feeds)
    assert not (ab.planned_footprint_tiles(plan) & growth) - {(tx, ty)}


def test_inserter_margin_remains_available_for_attachment(monkeypatch):
    plan, feeds = chest_row()
    x, y = feeds["advanced-circuit"]
    fx, fy = int(x // 1), int(y // 1)
    ex, ey = feeds["electronic-circuit"]
    growth = rect(fx - 10, fx + 10, fy - 8, fy)
    sources = {"advanced-circuit": (x - 8, y), "electronic-circuit": (ex - 8, ey + 4)}
    world(monkeypatch, sources, extra={(fx, fy + 1), (fx, fy + 2)})
    reserve(monkeypatch, growth)
    routes = preflight(plan, sources)
    assert tiles(routes["advanced-circuit"][0]) & ab._refinery_growth_keepout("nauvis", "player", BRIDGE.episode_id)
    assert not ab.planned_footprint_tiles(plan) & growth


def test_blocked_second_feed_leaves_no_partial_packet(monkeypatch):
    plan, feeds = chest_row()
    sources = {item: (x - 8, y) for item, (x, y) in feeds.items()}
    world(monkeypatch, sources)
    x, y = (int(v // 1) for v in feeds["electronic-circuit"])
    reserve(monkeypatch, rect(x - 1, x + 2, y - 1, y + 2) - ab.planned_footprint_tiles(plan))
    phases = list(plan["phases"])
    with pytest.raises(ab.StuckError):
        preflight(plan, sources)
    assert plan["phases"] == phases


@pytest.mark.parametrize("observed", [None, {"name": "transport-belt", "direction": 8},
                                      {"name": "fast-transport-belt", "direction": 4}])
def test_unverified_supply_endpoint_cannot_open_reserved_tile(monkeypatch, observed):
    def survey(c, s, force, positions):
        assert force == "player" and positions == [(1.5, 1.5)]
        return {positions[0]: observed} if observed else {}
    monkeypatch.setattr(live_base, "entity_signatures_at", survey)
    action = {"action_type": "place_ghost", "entity": "transport-belt", "direction": "east",
              "position": {"x": 1.5, "y": 1.5}}
    with pytest.raises(ab.StuckError) as exc:
        ab._assert_route_clears_refinery_growth(object(), "nauvis", "player", RECIPE, "advanced-circuit",
                                                [action], frozenset({(1, 1)}))
    assert exc.value.code == "refinery_growth_route_conflict"


@pytest.mark.parametrize("scope,forced", [({"episode_id": "other"}, True), ({"force": "enemy"}, True),
                                         ({"surface": "vulcanus"}, True), ({}, False)])
def test_unrelated_routes_keep_original_timing(monkeypatch, scope, forced):
    plan, feeds = chest_row()
    reserve(monkeypatch, {(1, 1)}, **scope)
    assert not preflight(plan, feeds, force=forced)


def test_direct_belt_feed_detours_around_growth(monkeypatch):
    origin = (10, 0)
    plan = LocalLayoutPlanner().generate_line_layout(
        "copper-cable", 1, *origin, belt_type="transport-belt", inserter_type="inserter",
        feed_style="sideload", direct_bus_ingredients=frozenset({"copper-plate"}),
        terminal_collector=True, terminal_collector_only=True,
    )
    parts = frozenset({"copper-plate"})
    direct = ab._direct_sideload_feeds(plan, "copper-cable", 1, *origin, "inserter", parts, parts, "east")
    inlet, _ = direct["copper-plate"]
    x, y = (int(v // 1) for v in inlet)
    growth = rect(x - 14, x - 4, y - 6, y + 6)
    sources = {"copper-plate": (inlet[0] - 18, inlet[1])}
    world(monkeypatch, sources)
    reserve(monkeypatch, growth)
    routes = preflight(plan, sources, recipe="copper-cable", direct_sideload_feeds=direct,
                       allow_chest_source_to_belt=True)
    route = tiles(routes["copper-plate"][0])
    assert route and not route & growth


def test_final_preflight_rejects_two_routes_claiming_the_same_endpoint(monkeypatch):
    plan, feeds = chest_row()
    phases = list(plan["phases"])
    reserve(monkeypatch, {(40, 40)})
    shared = {"action_type": "place_ghost", "entity": "transport-belt", "direction": "east",
              "position": {"x": 30.5, "y": 30.5}}
    monkeypatch.setattr(ab, "preflight_ingredient_transport", lambda *a, **kw: ([shared], "transport-belt"))
    with pytest.raises(ab.StuckError) as error:
        preflight(plan, feeds)
    assert error.value.code == "conversion_feed_collision"
    assert plan["phases"] == phases
