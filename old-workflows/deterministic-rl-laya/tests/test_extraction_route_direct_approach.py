# Path: tests/test_extraction_route_direct_approach.py | Purpose: Siting preflight rejects a feed whose inline direct-belt approach the final bridge would refuse.
from __future__ import annotations

from types import SimpleNamespace

import pytest

from orchestrator import extraction_route, live_base, stage_extraction
from planners.transport_occupancy import Occupant, RouteOccupancy

# Wave 13 s206152/s206153: eastbound refinery feed, mine head, and the
# substation whose 2x2 footprint covers the second tile west of the feed.
FEED = (44.5, 50.5)
MINE_HEAD = (51.5, 10.5)
SUBSTATION = frozenset({(41, 49), (42, 49), (41, 50), (42, 50)})
BUDGET = stage_extraction.LocalExtractionRouteBudget(max_route_tiles=120)


@pytest.fixture
def survey(monkeypatch):
    observed: list[Occupant] = []
    planned = []

    def fake_snapshot(_client, _surface, _low, _high, *, pending_claims=()):
        return SimpleNamespace(occupancy=RouteOccupancy((*observed, *pending_claims)))

    real_plan = extraction_route.plan_belt_route

    def spy_plan(*args, **kwargs):
        planned.append(args[:2])
        return real_plan(*args, **kwargs)

    monkeypatch.setattr(live_base, "transport_belt_direction_at", lambda *a, **k: None)
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", fake_snapshot)
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda *a, **k: 5)
    monkeypatch.setattr(extraction_route, "plan_belt_route", spy_plan)
    return SimpleNamespace(observed=observed, planned=planned)


def _check(reserved=frozenset()):
    preflight = extraction_route.live_route_preflight(
        SimpleNamespace(), "nauvis", "player", belt_type="transport-belt",
        reserved_tiles=frozenset(reserved),
    )
    return preflight(MINE_HEAD, FEED, BUDGET)


def test_substation_on_second_approach_tile_rejects_before_planning(survey):
    survey.observed.append(Occupant("live_entity", SUBSTATION, name="substation"))
    assessment = _check()
    assert not assessment.legal
    assert "direct belt approach" in assessment.reason and "(42, 50)" in assessment.reason
    assert survey.planned == []


def test_clear_approach_still_plans_a_legal_route(survey):
    # The same substation one row south leaves the inline approach free.
    survey.observed.append(Occupant(
        "live_entity", frozenset({(41, 51), (42, 51), (41, 52), (42, 52)}), name="substation",
    ))
    assessment = _check()
    assert assessment.legal, assessment.reason
    assert survey.planned


@pytest.mark.parametrize("tile", [(43, 50), (42, 50)])
def test_ghost_on_approach_rejects(survey, tile):
    survey.observed.append(Occupant("entity_ghost", frozenset({tile}), name="small-electric-pole"))
    assessment = _check()
    assert not assessment.legal and "direct belt approach" in assessment.reason


def test_pending_reservation_on_approach_rejects(survey):
    assessment = _check(reserved={(43, 50)})
    assert not assessment.legal and "direct belt approach" in assessment.reason
    assert survey.planned == []


@pytest.mark.parametrize("tile", [(41, 50), (45, 50), (43, 49), (43, 51)])
def test_occupancy_outside_the_two_inline_tiles_is_left_to_the_planner(survey, tile):
    survey.observed.append(Occupant("live_entity", frozenset({tile}), name="wooden-chest"))
    assessment = _check()
    assert "direct belt approach" not in (assessment.reason or "")
    assert survey.planned
