# Path: tests/test_chest_bridge_alternate_sides.py | Purpose: Protect the last-choice side search for chest-to-chest belt bridges.
"""Wave 5 d749: the surveyed east/south chest sides hit a loaded lane in every
tier while the free west arrival routed around a native rock. These tests pin
the bounded fallback to real chest endpoints, real occupancy and real funding."""
from __future__ import annotations

import math

import pytest

from orchestrator import live_base
from orchestrator import stage_transport as st
from orchestrator.parts_mall import MaterialShortage
from orchestrator.stage_services import StuckError

pytestmark = pytest.mark.deterministic

SOURCE = (0.5, 0.5)
FEED = (12.5, 6.5)
SURVEYED = ("east", "west")  # _toward(SOURCE, FEED) is east; the feed faces back west.
STOCKED = {"transport-belt": 400, "underground-belt": 40, "fast-inserter": 20}


def _tile(point):
    return (math.floor(point[0]), math.floor(point[1]))


def _world(monkeypatch, *, blocked=(), clutter=(), stock=STOCKED, entities=None, refuse=SURVEYED):
    """Patch live reads; refuse `refuse` like the d749 loaded-lane planner error."""
    calls = {"clutter": 0, "routes": []}
    chest = {"name": "steel-chest", "type": "container", "force": "player"}
    entities = {SOURCE: chest, FEED: chest} if entities is None else entities

    def occupied(*_a, include_clutter=False, **_k):
        calls["clutter"] += include_clutter
        return set(blocked) | (set(clutter) if include_clutter else set())

    monkeypatch.setattr(live_base, "occupied_tiles", occupied)
    monkeypatch.setattr(live_base, "available_items", lambda *_a: dict(stock))
    monkeypatch.setattr(live_base, "entity_at", lambda _c, _s, point: entities.get(point))
    real = st._route_belt_actions

    def route(*args):
        exit_side, entry_side = args[9], args[8]
        calls["routes"].append((exit_side, entry_side))
        if (exit_side, entry_side) == refuse:
            raise ValueError("Underground entrance at (6.5, 0.5) blocks a loaded belt lane")
        return real(*args)

    monkeypatch.setattr(st, "_route_belt_actions", route)
    return calls


def _plan(**kwargs):
    return st._plan_belt_transport(
        object(), "nauvis", "player", "electronic-circuit", SOURCE, FEED,
        reuse_existing=False, max_belt_route_tiles=None, use_chest_source=True, **kwargs,
    )


def _tiles(actions):
    return {_tile((a["position"]["x"], a["position"]["y"])) for a in actions}


def _inserters(actions):
    return {_tile((a["position"]["x"], a["position"]["y"]))
            for a in actions if a["entity"].endswith("inserter")}


def test_surveyed_route_keeps_priority_and_never_widens_the_search(monkeypatch):
    calls = _world(monkeypatch, refuse=None)
    actions, tier, continuous = _plan()
    assert (tier, continuous) == ("transport-belt", False)
    assert _inserters(actions) == {(1, 0), (11, 6)}  # surveyed east exit, west entry
    assert calls["clutter"] == 0 and set(calls["routes"]) == {SURVEYED}


def test_clear_alternate_side_routes_when_every_surveyed_tier_refuses(monkeypatch):
    calls = _world(monkeypatch)
    actions, tier, continuous = _plan()
    assert (tier, continuous) == ("transport-belt", False)
    assert calls["clutter"] == 1
    assert calls["routes"][0] == SURVEYED and calls["routes"][-1] != SURVEYED
    assert _inserters(actions) != {(1, 0), (11, 6)}
    assert not _tiles(actions) & {_tile(SOURCE), _tile(FEED)}


def test_alternate_counts_native_rock_footprint_as_occupied(monkeypatch):
    rock = {(1, 0), (2, 0), (1, 1), (2, 1), (11, 5), (12, 5), (11, 4), (12, 4)}
    _world(monkeypatch, clutter=rock)
    actions, _tier, _ = _plan()
    assert not _tiles(actions) & rock
    assert (1, 0) not in _inserters(actions) and (12, 5) not in _inserters(actions)


def test_alternate_reroutes_around_only_the_clutter_it_crosses(monkeypatch):
    _world(monkeypatch)
    first, _tier, _ = _plan()
    belts = sorted(_tiles(a for a in first if a["entity"] == "transport-belt"))
    rock = {belts[len(belts) // 2]}
    calls = _world(monkeypatch, clutter=rock)
    actions, _tier, _ = _plan()
    assert not _tiles(actions) & rock
    assert calls["routes"].count(calls["routes"][-1]) == 2  # one crossing, one re-route
    assert len(actions) <= len(first) + 6


def test_alternate_leaving_the_surveyed_box_is_refused(monkeypatch):
    calls = _world(monkeypatch)
    real = st._route_belt_actions

    def far(*args):
        actions = real(*args)
        if (args[9], args[8]) != SURVEYED:
            actions = [*actions, {**actions[-1], "position": {"x": -63.5, "y": 0.5}}]
        return actions

    monkeypatch.setattr(st, "_route_belt_actions", far)
    with pytest.raises(StuckError) as stuck:
        _plan()
    assert stuck.value.code == "belt_bridge_unroutable"
    assert stuck.value.details["alternate_sides_attempted"]
    assert calls["clutter"] == 1


def test_legal_but_unfunded_alternate_surfaces_its_material_shortage(monkeypatch):
    _world(monkeypatch, stock={"transport-belt": 3, "fast-inserter": 20})
    with pytest.raises(MaterialShortage) as shortage:
        _plan()
    assert shortage.value.code == "material_shortage"
    assert shortage.value.required["transport-belt"] > 3


def test_no_free_alternate_keeps_the_original_unroutable_diagnostic(monkeypatch):
    walls = {(0, -1), (0, 1), (-1, 0), (12, 5), (12, 7), (13, 6)}
    calls = _world(monkeypatch, blocked=walls)
    with pytest.raises(StuckError) as stuck:
        _plan()
    assert stuck.value.code == "belt_bridge_unroutable"
    assert "alternate_sides_attempted" not in stuck.value.details
    assert set(calls["routes"]) == {SURVEYED}


def test_refused_alternates_are_reported_with_the_original_diagnostic(monkeypatch):
    calls = _world(monkeypatch, blocked={(-1, 0), (12, 5), (12, 7), (13, 6)})
    real = st._route_belt_actions
    monkeypatch.setattr(st, "_route_belt_actions", lambda *a: (_ for _ in ()).throw(
        ValueError("blocked corner")) if (a[9], a[8]) != SURVEYED else real(*a))
    with pytest.raises(StuckError) as stuck:
        _plan()
    assert stuck.value.code == "belt_bridge_unroutable"
    assert "loaded belt lane" in stuck.value.details["planner_error"]
    assert sorted(map(tuple, stuck.value.details["alternate_sides_attempted"])) == [
        ("north", "west"), ("south", "west")]
    assert calls["clutter"] == 1


def test_non_chest_endpoint_is_not_rerouted(monkeypatch):
    belt = {"name": "transport-belt", "type": "transport-belt", "force": "player"}
    chest = {"name": "steel-chest", "type": "container", "force": "player"}
    calls = _world(monkeypatch, entities={SOURCE: chest, FEED: belt})
    with pytest.raises(StuckError) as stuck:
        _plan()
    assert stuck.value.code == "belt_bridge_unroutable"
    assert calls["clutter"] == 0 and set(calls["routes"]) == {SURVEYED}


def test_through_belt_source_stays_immutable(monkeypatch):
    head = (1.5, 0.5)
    belt = {"name": "transport-belt", "type": "transport-belt", "force": "player"}
    chest = {"name": "steel-chest", "type": "container", "force": "player"}
    calls = _world(monkeypatch, entities={SOURCE: belt, head: belt, FEED: chest})
    monkeypatch.setattr(st, "_through_belt_source", lambda *_a, **_k: head)
    monkeypatch.setattr(st, "_route_belt_actions", lambda *a: (
        calls["routes"].append((a[9], a[8])), (_ for _ in ()).throw(ValueError("loaded lane")))[1])
    with pytest.raises(StuckError) as stuck:
        st._plan_belt_transport(
            object(), "nauvis", "player", "electronic-circuit", SOURCE, FEED,
            reuse_existing=False, max_belt_route_tiles=None,
        )
    assert stuck.value.code == "belt_bridge_unroutable"
    assert stuck.value.details["belt_source"] == list(head)
    assert calls["clutter"] == 0 and len(set(calls["routes"])) == 1
