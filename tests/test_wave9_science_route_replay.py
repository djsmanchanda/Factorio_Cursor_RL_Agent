# Path: tests/test_wave9_science_route_replay.py | Purpose: Exercise Wave 9's capped science belt searches offline.

import math
from types import SimpleNamespace

import pytest

from orchestrator import live_base, stage_transport
from orchestrator.work_state import WorkStateSignal
from planners.belt_bridge import RouteFailure, plan_belt_route
from planners.transport_occupancy import Occupant, RouteOccupancy


@pytest.mark.deterministic
@pytest.mark.parametrize(
    ("owner", "source", "destination", "gap"),
    [
        ("dedicated_science_chemical-science-pack_0", (-19.5, 107.5), (102.5, 1.5), 124),
        ("dedicated_science_production-science-pack_0", (-13.5, -35.5), (110.5, 41.5), -52),
    ],
    ids=["wave9-blue", "wave9-purple"],
)
def test_science_search_limit_with_sealed_and_open_corridors(monkeypatch, owner, source, destination, gap):
    # Source exits come from the two jobs' row ledgers. Their rejected site
    # coordinates and occupancy were omitted, so use a controlled crowded map.
    west = math.floor(min(source[0], destination[0])) - 18
    east = math.ceil(max(source[0], destination[0])) + 18
    north = math.floor(min(source[1], destination[1])) - 18
    south = math.ceil(max(source[1], destination[1])) + 18
    perimeter = {(x, y) for x in range(west, east + 1) for y in (north, south)}
    perimeter.update((x, y) for x in (west, east) for y in range(north, south + 1))
    wall = {(x, y) for x in range(75, 82) for y in range(north, south + 1)}
    live = lambda tiles: Occupant("terrain", frozenset(tiles))
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", lambda *_: SimpleNamespace(
        occupancy=RouteOccupancy((live(wall),)),
    ))
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda *_: 5)
    for opened in (False, True):
        if opened:
            wall.difference_update({(x, gap) for x in range(75, 82)})
        baseline = plan_belt_route(
            source, destination, belt_type="transport-belt", district_id=owner,
            source_heading="west", destination_heading="south", max_search_nodes=12000,
            occupancy=RouteOccupancy((live(wall | perimeter),)),
        )
        assert isinstance(baseline, RouteFailure) and baseline.reason == "search_limit"
        kwargs = dict(source=source, source_heading="west", destination=destination,
                      heading="south", owner=owner, reserved_plan={"phases": []})
        if not opened:
            with pytest.raises(WorkStateSignal, match="no surface or underground corridor"):
                stage_transport.plan_new_belt_link(None, "nauvis", **kwargs)
        else:
            route = stage_transport.plan_new_belt_link(None, "nauvis", **kwargs)
            assert route[0]["direction"] == "west"
            assert route[-1]["position"] == dict(zip(("x", "y"), destination, strict=True))
            assert route[-1]["direction"] == "south"
            assert any(a["position"] == {"x": 78.5, "y": gap + 0.5} for a in route)
