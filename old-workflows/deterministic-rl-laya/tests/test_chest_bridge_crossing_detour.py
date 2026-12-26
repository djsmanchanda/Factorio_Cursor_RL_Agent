# Path: tests/test_chest_bridge_crossing_detour.py | Purpose: Chest bridges fall back to a bounded typed crossover only after both surface routes fail.

import pytest

from planners import belt_bridge as bb

SOURCE, DEST = (0.5, 0.5), (12.5, 0.5)


def _wall(gap_row_thin: bool = True) -> set[tuple[int, int]]:
    """A six-tile wall too thick for yellow reach, with one row only one tile thick."""
    wall = {(x, y) for x in range(4, 10) for y in range(-70, 71)}
    if gap_row_thin:
        wall -= {(x, 5) for x in range(4, 10) if x != 6}
    return wall


def _bridge(blocked, **kwargs):
    return bb.bridge_chest_to_chest(
        SOURCE, DEST, exit_direction="east", entry_direction="west",
        belt_type="transport-belt", inserter_type="inserter", blocked_tiles=blocked, **kwargs,
    )


def test_blocked_l_and_surface_routes_use_legal_crossover():
    blocked = _wall()
    actions = _bridge(blocked)
    inserters, belts = actions[:2], actions[2:]
    assert [(a["position"]["x"], a["direction"]) for a in inserters] == [(1.5, "west"), (11.5, "west")]
    tiles = [bb._tile((a["position"]["x"], a["position"]["y"])) for a in belts]
    assert len(set(tiles)) == len(tiles)
    assert not set(tiles) & (blocked | {(0, 0), (1, 0), (11, 0), (12, 0)})
    assert tiles[0] == (2, 0) and tiles[-1] == (10, 0)
    tunnels = [a for a in belts if "underground_type" in a]
    assert tunnels and len(tunnels) % 2 == 0
    for entry, exit_ in zip(tunnels[::2], tunnels[1::2]):
        assert (entry["underground_type"], exit_["underground_type"]) == ("input", "output")
        assert entry["direction"] == exit_["direction"]
        span = abs(exit_["position"]["x"] - entry["position"]["x"]) + abs(exit_["position"]["y"] - entry["position"]["y"])
        assert span <= bb.UNDERGROUND_REACH["transport-belt"]
    assert bb._fed_lane_problem(belts, "east") is None


def test_clear_bridge_is_unchanged_surface_belt():
    actions = _bridge(set())
    assert all("underground_type" not in a for a in actions)
    assert len(actions) == 2 + 9


@pytest.mark.parametrize("blocked, kwargs, reason", [
    (_wall(gap_row_thin=False), {}, "typed detour"),
    (_wall(), {"max_route_tiles": 12}, "typed detour: route_limit"),
])
def test_unroutable_or_over_limit_bridge_still_refuses(blocked, kwargs, reason):
    with pytest.raises(ValueError, match=reason):
        _bridge(blocked, **kwargs)


def test_lane_rule_refuses_side_fed_tunnel_on_loaded_lane():
    belt = lambda x, y, d, kind=None: {
        "position": {"x": x, "y": y}, "direction": d,
        **({"underground_type": kind} if kind else {}),
    }
    # Fed east onto a south belt (left lane), then turning east into a tunnel.
    route = [belt(2.5, 0.5, "south"), belt(2.5, 1.5, "east", "input"), belt(4.5, 1.5, "east", "output")]
    assert bb._fed_lane_problem(route, "east")
    assert bb._fed_lane_problem([belt(2.5, 0.5, "east", "input")], "east")


def _stage_route(blocked):
    from orchestrator import stage_transport as st
    return st._route_belt_actions(
        None, "nauvis", "iron-plate", SOURCE, DEST, None, SOURCE, set(blocked),
        "west", "east", "transport-belt", None, False, "east",
    )


def _snapshot(occupants=(), calls=None):
    from types import SimpleNamespace
    from planners.transport_occupancy import RouteOccupancy

    def snapshot(client, surface, low, high):
        if calls is not None:
            calls.append((low, high))
        return SimpleNamespace(occupancy=RouteOccupancy(tuple(occupants)))
    return snapshot


def test_detour_check_runs_only_for_crossover():
    seen = []
    assert _bridge(set(), detour_check=seen.append) == _bridge(set())
    assert not seen
    with pytest.raises(ValueError, match="typed detour: detour_check: hidden pair"):
        _bridge(_wall(), detour_check=lambda plan: "hidden pair")


def test_stage_surface_success_makes_no_live_survey(monkeypatch):
    from orchestrator import live_base
    calls = []
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", _snapshot(calls=calls))
    assert _stage_route(set())[2:] == _bridge(set())[2:]
    assert not calls


def test_stage_crossover_surveys_and_accepts_clear_pairing(monkeypatch):
    from orchestrator import live_base
    calls = []
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", _snapshot(calls=calls))
    assert _stage_route(_wall())[2:] == _bridge(_wall())[2:]
    assert len(calls) == 1


def test_stage_crossover_refuses_hidden_existing_pair(monkeypatch):
    from orchestrator import live_base
    from planners.transport_occupancy import Occupant
    entry = next(a for a in _bridge(_wall()) if a.get("underground_type") == "input")
    tile = (int(entry["position"]["x"]) + 1, int(entry["position"]["y"]))
    # An existing same-tier exit inside the planned span, hidden under the wall.
    hidden = Occupant("live_entity", frozenset({tile}), name="underground-belt",
                      direction=entry["direction"], underground_type="output")
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", _snapshot([hidden]))
    with pytest.raises(ValueError, match="typed detour: detour_check"):
        _stage_route(_wall())


def test_stage_crossover_refuses_actions_outside_survey(monkeypatch):
    from orchestrator import live_base, stage_transport as st
    calls = []
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", _snapshot(calls=calls))
    monkeypatch.setattr(st, "_BRIDGE_SURVEY_MARGIN", 2)
    with pytest.raises(ValueError, match="outside surveyed area"):
        _stage_route(_wall())
    assert not calls
