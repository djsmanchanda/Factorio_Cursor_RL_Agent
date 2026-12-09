# Path: tests/test_bootstrap_steam_fuel_approach.py
# Purpose: Bootstrap steam must route its coal belt inline without blocking itself or overrunning foreign infrastructure.

from __future__ import annotations

import math
from types import SimpleNamespace

import pytest

from orchestrator import bootstrap_steam_power as steam
from orchestrator import chemical_survey, live_base, stage_chemical, stage_transport
from orchestrator.stage_transport import _defer_direct_belt_approach, _direct_belt_approach_tiles
from orchestrator.work_state import WorkStateSignal
from planners.plan_validation import entity_footprint_tiles, validate_build_plan

pytestmark = pytest.mark.deterministic

# East-shore pump whose unit puts the fuel belt at (-23.5, 27.5), the endpoint
# that waited 12 times in Wave 24 control s99607 (self-blocked south heading).
SHORE = {"position": [-20.5, 25.5], "direction": "east"}
COAL_BELT = (-60.5, 40.5)


def _tile(point):
    return math.floor(point[0]), math.floor(point[1])


@pytest.fixture
def steam_world(monkeypatch, tmp_path):
    world = SimpleNamespace(foreign=set(), submitted=[])

    def entity_at(_client, _surface, position):
        if _tile(position) == _tile(COAL_BELT):
            return {"name": "transport-belt", "type": "transport-belt"}
        return None

    monkeypatch.setattr(live_base, "network_firm_generation_kw", lambda *_a: 0.0)
    monkeypatch.setattr(live_base, "entity_at", entity_at)
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_a: set(world.foreign))
    monkeypatch.setattr(live_base, "available_items", lambda *_a: {"transport-belt": 1000})
    monkeypatch.setattr(steam, "recent_consumption_kw", lambda *_a: 2000.0)
    monkeypatch.setattr(steam, "_retire_if_solar_is_ready", lambda *_a: False)
    monkeypatch.setattr(stage_chemical, "ensure_coal_mine", lambda *_a: COAL_BELT)
    monkeypatch.setattr(
        chemical_survey, "nearest_offshore_pump_site", lambda *_a, **_k: dict(SHORE),
    )
    monkeypatch.setattr(
        steam, "_submit_steam_state",
        lambda state, *_a: world.submitted.append(state["plan"]),
    )
    world.bridge = SimpleNamespace(script_output=tmp_path, episode_id="replay")
    return world


def _advance(world):
    return steam._advance_steam_unit(object(), world.bridge, "nauvis", "player", (0.0, 0.0), print)


def _fuel_belt(plan):
    return next(
        action for phase in plan["phases"] if phase["name"] == "bootstrap_steam_direct_coal_feed"
        for action in phase["actions"] if action["entity"] == "transport-belt"
    )


def test_unit_never_offers_a_heading_its_own_inserter_blocks() -> None:
    plan, fuel_belt = steam.build_bootstrap_steam_unit(SHORE)
    assert fuel_belt == (-23.5, 27.5)
    # The old fixed south heading is fed only through the unit's own inserter.
    own = steam._own_footprint_tiles(plan)
    assert _direct_belt_approach_tiles(fuel_belt, "south") & own
    headings = steam.fuel_belt_headings(plan, fuel_belt, COAL_BELT)
    assert "south" not in headings and set(headings) == {"north", "east", "west"}
    assert headings[0] == "east"  # nearest approach to a western coal source


def test_replay_submits_an_inline_coal_feed_clear_of_the_unit(steam_world) -> None:
    result = _advance(steam_world)

    assert result["code"] == "submitted"
    (plan,) = steam_world.submitted
    validate_build_plan(plan)
    belt = _fuel_belt(plan)
    assert belt["direction"] == "east"
    unit = {
        tile for phase in plan["phases"] if phase["name"] != "bridge_coal_to_bootstrap_steam"
        for action in phase["actions"] for tile in entity_footprint_tiles(action)
    }
    route = next(p for p in plan["phases"] if p["name"] == "bridge_coal_to_bootstrap_steam")["actions"]
    assert not {tile for action in route for tile in entity_footprint_tiles(action)} & unit
    upstream = (-24.5, 27.5)
    assert any(
        (action["position"]["x"], action["position"]["y"]) == upstream
        and action.get("direction") == "east"
        for action in route
    ), "the last route belt must enter the fuel belt inline (both lanes)"


def test_foreign_approach_is_preserved_and_the_next_heading_is_used(steam_world) -> None:
    occupied = (-26, 27)  # one tile of the east heading's inline approach
    steam_world.foreign.add(occupied)

    assert _advance(steam_world)["code"] == "submitted"

    (plan,) = steam_world.submitted
    assert _fuel_belt(plan)["direction"] == "north"
    assert not any(
        occupied in entity_footprint_tiles(action)
        for phase in plan["phases"] for action in phase["actions"]
    )


def test_unroutable_clear_approach_tries_the_next_heading(steam_world, monkeypatch) -> None:
    route = stage_transport._route_belt_actions

    def blocked_east_route(*args):
        if args[-1] == "east":
            raise ValueError("the clear eastern approach has no route")
        return route(*args)

    monkeypatch.setattr(stage_transport, "_route_belt_actions", blocked_east_route)

    assert _advance(steam_world)["code"] == "submitted"

    (plan,) = steam_world.submitted
    assert _fuel_belt(plan)["direction"] == "north"


def test_every_free_heading_occupied_keeps_the_typed_wait(steam_world) -> None:
    plan, fuel_belt = steam.build_bootstrap_steam_unit(SHORE)
    for heading in ("north", "east", "west"):
        steam_world.foreign |= _direct_belt_approach_tiles(fuel_belt, heading)

    with pytest.raises(WorkStateSignal) as raised:
        _advance(steam_world)

    assert raised.value.code == "direct_belt_approach_wait"
    assert raised.value.details["attempted_fuel_belt_headings"] == ["east", "north", "west"]
    assert steam_world.submitted == []


def test_wait_names_plan_reserved_approach_tiles() -> None:
    with pytest.raises(WorkStateSignal) as raised:
        _defer_direct_belt_approach(
            object(), "nauvis", (-23.5, 27.5), {(-24, 26)}, "south", reserved={(-24, 26), (5, 5)},
        )
    assert raised.value.details["reserved_approach_tiles"] == [[-24, 26]]
