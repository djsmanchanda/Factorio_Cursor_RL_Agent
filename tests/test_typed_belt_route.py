# Path: tests/test_typed_belt_route.py | Purpose: Replay bounded typed belt routing against captured occupancy.

import json
from pathlib import Path

import pytest

from orchestrator.belt_route_evidence import decode_occupancy
from orchestrator.stage_transport import _underground_conflicts, belt_discharges
from planners.belt_bridge import RouteFailure, RoutePlan, plan_belt_route
from planners.plan_validation import validate_build_plan
from planners.transport_occupancy import Occupant, OccupantIdentity, RouteOccupancy
from tests.support.belt_flow import tile_of, trace

pytestmark = pytest.mark.contracts


def test_wave31_lab_route_fits_its_captured_search_budget():
    fixture = Path(__file__).with_name("fixtures") / "wave31_lab_belt_search.json"
    fact = json.loads(fixture.read_text())["input"]
    occupancy = decode_occupancy(fact)
    assert all(occupant.identity is None for occupant in occupancy.occupants)
    source, destination = tuple(fact["source"]), tuple(fact["destination"])
    parameters = dict(fact["parameters"], fresh_route_bounds=tuple(fact["parameters"]["fresh_route_bounds"]))

    route = plan_belt_route(source, destination, occupancy=occupancy, **parameters)

    assert isinstance(route, RoutePlan), route
    assert not route.reused_tiles
    assert route.actions[0]["direction"] == parameters["source_heading"]
    west, north, east, south = parameters["fresh_route_bounds"]
    assert all(west < x < east and north < y < south for x, y in route.route_tiles)
    assert not _underground_conflicts(route.underground_spans, occupancy.occupants, route.underground_reach)
    validate_build_plan({"phases": [{"name": "lab_feed", "actions": list(route.actions)}]})

    start = tile_of(source)
    blocked = {tile for occupant in occupancy.occupants for tile in occupant.tiles}
    blocked.update(
        tile for tile, direction in belt_discharges(occupancy.occupants)
        if (tile, direction) != (start, parameters["source_heading"])
    )
    delivery = trace(
        route.actions, start, blocked=blocked, reserved=set(),
        reach={"underground-belt": route.underground_reach},
    )
    assert delivery.last_tile == tile_of(destination)
    assert delivery.last_direction == parameters["destination_heading"]
    assert delivery.route_tiles == len(route.route_tiles)


def test_tunnel_cost_does_not_count_toward_the_tile_or_action_cap():
    occupancy = RouteOccupancy((Occupant("terrain", frozenset({(2, 0)})),))

    route = plan_belt_route(
        (0.5, 0.5), (6.5, 0.5), occupancy=occupancy, belt_type="transport-belt",
        district_id="lab", source_heading="east", destination_heading="east",
        fresh_route_bounds=(-1, -1, 7, 1), max_route_tiles=7, max_actions=4,
    )

    assert isinstance(route, RoutePlan), route
    assert len(route.route_tiles) == 7
    assert len(route.actions) == 4
    assert route.underground_spans == (((1, 0), (5, 0)),)


@pytest.mark.parametrize(("category", "owner", "heading", "reusable"), [
    ("live_entity", "lab", "east", True),
    ("live_entity", "lab", "north", False),
    ("live_entity", "other", "east", False),
    ("district_reservation", "other", None, False),
])
def test_bounded_route_requires_owned_matching_belt_at_source(category, owner, heading, reusable):
    belt = "transport-belt"
    occupancy = RouteOccupancy((Occupant(
        category, frozenset({(0, 0)}), name=belt if heading else None,
        direction=heading, identity=OccupantIdentity(owner, "source"),
    ),))

    route = plan_belt_route(
        (0.5, 0.5), (4.5, 0.5), occupancy=occupancy, belt_type=belt,
        district_id="lab", source_heading="east", destination_heading="east",
        fresh_route_bounds=(-1, -1, 5, 1),
    )

    if reusable:
        assert isinstance(route, RoutePlan), route
        assert route.reused_tiles == {(0, 0)}
        assert len(route.actions) == 4
    else:
        assert isinstance(route, RouteFailure)
        assert route.reason == "blocked_source"
        assert not route.actions
