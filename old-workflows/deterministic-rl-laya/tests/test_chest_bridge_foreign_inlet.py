# Path: tests/test_chest_bridge_foreign_inlet.py | Purpose: Chest-to-chest bridges never lay belt on a tile a standing or ghost belt already discharges onto.
"""W14 control 153 (invocation 4c486d14f15d4cafae2d93ca120c93be, tick 625905)
ran a westbound chest bridge over (21,-21),(24,-21), where two standing
southbound iron endpoints at (21,-22),(24,-22) discharged, and filled the
advanced-circuit destination with iron. The world below is that crossing in
miniature: real planners and route geometry, mocked live reads only."""
from __future__ import annotations

import math
from types import SimpleNamespace

import pytest

from orchestrator import live_base
from orchestrator import stage_transport as st
from planners.transport_occupancy import Occupant, RouteOccupancy

pytestmark = pytest.mark.deterministic

SOURCE, FEED = (0.5, 0.5), (-12.5, 0.5)  # Surveyed exit west, entry east: one westbound row at y=0.
ROW = {(x, 0) for x in range(-11, -1)}
INLETS = {(-4, 0), (-7, 0)}
STOCK = {"transport-belt": 400, "underground-belt": 40, "inserter": 20, "fast-inserter": 20}
CHEST = {"name": "steel-chest", "type": "container", "force": "player"}


def _belt(x, y, direction, *, category="live_entity", name="transport-belt", kind=None):
    return Occupant(category, frozenset({(x, y)}), name=name, direction=direction, underground_type=kind)


def _southbound_ends(category="live_entity"):
    return (_belt(-4, -1, "south", category=category), _belt(-7, -1, "south", category=category))


class _Client:
    """A live client whose every unmocked read fails the test."""

    def command(self, lua):
        raise AssertionError(f"unmocked live read: {lua[:80]}")


def _world(monkeypatch, occupants=(), walls=()):
    calls = {"occupied": [], "snapshot": []}
    occupied = set(walls) | {tile for o in occupants for tile in o.tiles}

    def occupied_tiles(_client, _surface, low, high, **kwargs):
        calls["occupied"].append((low, high, kwargs.get("include_clutter", False)))
        return set(occupied)

    def snapshot(_client, _surface, low, high, **_kwargs):
        calls["snapshot"].append((low, high))
        return SimpleNamespace(occupancy=RouteOccupancy(tuple(occupants)))

    monkeypatch.setattr(live_base, "occupied_tiles", occupied_tiles)
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", snapshot)
    monkeypatch.setattr(live_base, "available_items", lambda *_a: dict(STOCK))
    monkeypatch.setattr(live_base, "entity_at", lambda _c, _s, point: CHEST if point in (SOURCE, FEED) else None)
    return calls


def _plan(**kwargs):
    return st._plan_belt_transport(
        _Client(), "nauvis", "player", "iron-plate", SOURCE, FEED,
        reuse_existing=False, max_belt_route_tiles=None, use_chest_source=True, **kwargs,
    )


def _tile(action):
    return (math.floor(action["position"]["x"]), math.floor(action["position"]["y"]))


def _inserters(actions):
    return {_tile(a) for a in actions if a["entity"].endswith("inserter")}


def _route(actions):
    return [a for a in actions if not a["entity"].endswith("inserter")]


@pytest.mark.parametrize("category", ["live_entity", "entity_ghost"])
def test_bridge_tunnels_past_standing_and_ghost_belt_inlets(monkeypatch, category):
    calls = _world(monkeypatch, _southbound_ends(category))
    actions, tier, continuous = _plan()
    assert (tier, continuous) == ("transport-belt", False)
    assert _inserters(actions) == {(-1, 0), (-12, 0)}  # Surveyed sides are kept.
    route = _route(actions)
    assert {_tile(a) for a in route} == ROW - INLETS  # Same row; both inlets stay empty.
    tunnels = [a for a in route if "underground_type" in a]
    assert [(a["underground_type"], a["direction"]) for a in tunnels] == [
        ("input", "west"), ("output", "west")] * 2
    # One snapshot, one tile wider than the blocked survey, shared by every tier.
    (low, high, _), = calls["occupied"]
    assert calls["snapshot"] == [((low[0] - 1, low[1] - 1), (high[0] + 1, high[1] + 1))]


def test_inlet_band_too_wide_to_tunnel_is_detoured(monkeypatch):
    band = {(x, 0) for x in range(-9, -2)}  # Seven inlets, beyond yellow underground reach.
    _world(monkeypatch, tuple(_belt(x, -1, "south") for x, _y in band))
    actions, _tier, _ = _plan()
    assert _inserters(actions) == {(-1, 0), (-12, 0)}
    tiles = [_tile(a) for a in _route(actions)]
    assert tiles[0] == (-2, 0) and tiles[-1] == (-11, 0)
    assert not set(tiles) & band and any(y != 0 for _x, y in tiles)


def test_inlet_on_the_preferred_exit_moves_the_attach_side(monkeypatch):
    # A southbound end above the west exit's first belt tile.
    _world(monkeypatch, (_belt(-2, -1, "south"),))
    actions, _tier, _ = _plan()
    assert (-1, 0) not in _inserters(actions)
    assert (-2, 0) not in {_tile(a) for a in actions}


def test_alternate_sides_keep_the_reservation_without_resurveying(monkeypatch):
    # Inlets on the straight rows of both the north and south alternates.
    inlets = {(-4, -2), (-4, 2)}
    calls = _world(monkeypatch, (_belt(-4, -3, "south"), _belt(-4, 3, "north")))
    real, refused = st._route_belt_actions, []

    def route(*args):
        if (args[9], args[8]) == ("west", "east"):
            refused.append(args[10])
            raise ValueError("Underground entrance blocks a loaded belt lane")
        return real(*args)

    monkeypatch.setattr(st, "_route_belt_actions", route)
    actions, _tier, _ = _plan()
    assert len(refused) == len(st._route_belt_tiers(False))  # Every tier refused the surveyed pair.
    assert _inserters(actions) != {(-1, 0), (-12, 0)}
    assert not {_tile(a) for a in actions} & inlets
    assert len(calls["snapshot"]) == 1
    assert [clutter for *_box, clutter in calls["occupied"]] == [False, True]


@pytest.mark.parametrize("occupants", [
    (),
    (_belt(-4, -1, "north"), _belt(-7, -1, "north")),  # Discharging away from the row.
    (_belt(-4, -1, "south", name="underground-belt", kind="input"),),  # Diving, not discharging.
], ids=["empty", "pointing-away", "underground-input"])
def test_route_without_inlets_is_the_unchanged_straight_row(monkeypatch, occupants):
    calls = _world(monkeypatch, occupants)
    actions, _tier, _ = _plan()
    route = _route(actions)
    assert [_tile(a) for a in route] == sorted(ROW, reverse=True)
    assert {a["direction"] for a in route} == {"west"} and all("underground_type" not in a for a in route)
    assert len(calls["snapshot"]) == 1


@pytest.mark.parametrize("survey", [
    {"planned_belt_source": (-1.5, 0.5)},  # Belt continuation into a chest.
    {"use_chest_source": True, "destination_is_belt": True, "allow_chest_source_to_belt": True,
     "destination_belt_direction": "west"},  # Chest into a destination belt.
], ids=["belt-source", "destination-belt"])
def test_belt_endpoint_routes_are_not_restricted(monkeypatch, survey):
    calls = _world(monkeypatch, _southbound_ends())
    monkeypatch.setattr(st, "_through_belt_source", lambda *_a, **_k: None)
    defaults = dict(reuse_existing=False, additional_blocked=None, upstream_shift=1,
                    destination_is_belt=False, destination_belt_direction="east", planned_belt_source=None)
    _source, _route_source, blocked, _entry, _exit = st._survey_belt_route(
        _Client(), "nauvis", "player", "iron-plate", SOURCE, FEED, **{**defaults, **survey},
    )
    assert not blocked & INLETS
    assert calls["snapshot"] == []
