# Path: tests/test_lab_link_resurvey.py | Purpose: Lab feed links re-survey once, wider, after no legal route.
from types import SimpleNamespace

import pytest

from orchestrator import live_base, operation_facts
from orchestrator.construction_coverage import StuckError
from orchestrator.stage_transport import plan_new_belt_link
from planners import belt_bridge
from planners.plan_validation import entity_footprint_tiles, validate_build_plan
from planners.research_labs import BELT_LAB_PHASE, LAB_GRID_PHASE
from planners.transport_occupancy import Occupant, RouteOccupancy

pytestmark = pytest.mark.deterministic

# A wall too thick to tunnel and taller than the default 18-tile survey.
WALL = {(x, y) for x in range(2, 9) for y in range(-25, 26)}


def survey(monkeypatch, blocked, reach=5):
    bounds = []
    occupancy = RouteOccupancy((Occupant("terrain", frozenset(blocked)),))

    def snapshot(_client, _surface, low, high):
        bounds.append((low, high))
        return SimpleNamespace(occupancy=occupancy)

    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", snapshot)
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda *_: reach)
    return bounds


def link(phase, **kwargs):
    plan = {"surface": "nauvis", "force": "player", "phases": [
        {"name": phase, "actions": [belt_bridge._surface_action((0, 60), "transport-belt", "east")]},
    ]}
    return plan_new_belt_link(None, "nauvis", source=(0.5, 0.5), source_heading="east",
                              destination=(10.5, 0.5), heading="east", owner="lab-owner", reserved_plan=plan,
                              max_search_nodes=48000, **kwargs)


@pytest.mark.parametrize("phase", [BELT_LAB_PHASE, LAB_GRID_PHASE])
def test_lab_link_resurveys_once_with_a_wider_margin(monkeypatch, phase):
    bounds = survey(monkeypatch, WALL | {(0, 61)})
    events = []
    with operation_facts.capture(events.append):
        route = link(phase, reserved_tiles={(1, 2)})
    # Fresh occupancy over the doubled margin, recorded once.
    assert bounds == [((-18, -18), (30, 20)), ((-36, -36), (48, 38))]
    assert [e for e in events if e.get("margin") == 36]
    tiles = set().union(*(entity_footprint_tiles(a) for a in route))
    assert not tiles & (WALL | {(1, 2), (0, 60)})
    assert any(abs(y) > 17 for _, y in tiles)  # Needs the extra margin.
    assert all(-36 < x < 47 and -36 < y < 37 for x, y in tiles)
    assert route[0]["direction"] == route[-1]["direction"] == "east"
    validate_build_plan({"phases": [{"name": "feed", "actions": route}]})


def test_non_lab_link_keeps_default_survey(monkeypatch):
    bounds = survey(monkeypatch, WALL)
    with pytest.raises(StuckError, match="lab-owner"):
        link("row")
    assert len(bounds) == 1


def test_persistent_block_fails_after_one_resurvey(monkeypatch):
    bounds = survey(monkeypatch, {(x, y) for x in range(2, 9) for y in range(-80, 81)})
    with pytest.raises(StuckError) as error:
        link(LAB_GRID_PHASE)
    assert error.value.code == "dedicated_belt_route_wait"
    assert len(bounds) == 2


def test_search_limit_is_not_widened(monkeypatch):
    bounds = survey(monkeypatch, WALL)
    monkeypatch.setattr(belt_bridge, "plan_belt_route",
                        lambda *_a, **_k: belt_bridge.RouteFailure("search_limit", "limit"))
    with pytest.raises(StuckError, match="limit"):
        link(BELT_LAB_PHASE)
    assert len(bounds) == 1


def test_lab_link_that_fits_default_survey_is_unchanged(monkeypatch):
    bounds = survey(monkeypatch, {(4, 0)})
    route = link(BELT_LAB_PHASE)
    assert len(bounds) == 1
    assert not {(4, 0)} & set().union(*(entity_footprint_tiles(a) for a in route))


def test_source_turn_followed_by_pair_conflicts_keeps_one_survey(monkeypatch):
    bounds = survey(monkeypatch, {(4, 1)})

    def route(*args, allow_source_turn, **kwargs):
        if not allow_source_turn:
            return belt_bridge.RouteFailure("no_legal_route", "no initial route")
        return SimpleNamespace(route_tiles=[(1, 0)], underground_spans=[])

    monkeypatch.setattr(belt_bridge, "plan_belt_route", route)
    monkeypatch.setattr("orchestrator.stage_transport._underground_conflicts", lambda *_: {(3, 0)})
    with pytest.raises(StuckError, match="lab-owner"):
        link(LAB_GRID_PHASE, allow_source_turn=True)
    assert len(bounds) == 1


def test_lab_resurvey_survives_budgeted_invocation(tmp_path, monkeypatch):
    import json
    from tests.test_laya_async_invocations import session

    s, submissions = session(tmp_path)
    s.science_belt_budget_enabled = True
    survey(monkeypatch, {(x, y) for x in range(2, 9) for y in range(-80, 81)})
    s._operations = lambda: {"research_labs": lambda: link(LAB_GRID_PHASE)}
    result = s.run("research_labs")
    assert result["code"] == "dedicated_belt_route_wait" and not submissions
    record = json.loads((s.invocations.directory / (result["operation_id"] + ".json")).read_text())
    fact, = record["facts"]
    assert fact["kind"] == "lab_link_resurvey" and fact["margin"] == 36
