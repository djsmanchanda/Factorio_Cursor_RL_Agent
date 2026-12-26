# Path: tests/test_fluid_routing.py
# Purpose: Verify the bounded, deterministic automatic fluid-chain router.

from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
from planners.fluid_routing import (
    MAX_TERRAIN_TUNNEL_TILES,
    generate_shortest_fluid_chain_link,
    plan_shortest_fluid_chain_link,
    shortest_fluid_chain_tiles,
)


def _tiles(plan: dict) -> set[tuple[int, int]]:
    return {
        (int(action["position"]["x"] - 0.5), int(action["position"]["y"] - 0.5))
        for action in plan["phases"][0]["actions"]
    }


def test_shortest_fluid_router_is_deterministic_and_shares_a_compact_tree():
    args = ((0, 0), [(8, 0), (8, 2)])
    first = shortest_fluid_chain_tiles(*args)
    assert first == shortest_fluid_chain_tiles(*args)
    assert {(x, 0) for x in range(9)} <= set(first)
    assert {(8, 1), (8, 2)} <= set(first)
    assert len(first) == 11


def test_pipe_spacing_preserves_narrow_aisles_and_avoids_long_machine_walls():
    for origin in [(-35, -24), (0, 0), (13, 8)]:
        x, y = origin
        bank = {(x + dx, y + dy) for dx in range(2, 18) for dy in range(1, 4)}
        args = (origin, [(x + 20, y)], "water")
        plain, _ = plan_shortest_fluid_chain_link(*args, hard_tiles=bank, clearance=0)
        spaced, _ = plan_shortest_fluid_chain_link(*args, hard_tiles=bank, clearance=0, prefer_spacing=True)
        adjacent = {(x + dx, y) for dx in range(2, 18)}
        assert adjacent <= _tiles(plain)
        assert not adjacent & _tiles(spaced)
        assert len(_tiles(spaced)) == len(_tiles(plain)) + 2
        aisle, _ = plan_shortest_fluid_chain_link(
            *args, hard_tiles=bank, clearance=0, prefer_spacing=True, search_margin=0,
        )
        assert _tiles(aisle) == _tiles(plain)


def test_shortest_fluid_router_preserves_fixed_clearance_from_hard_tiles():
    hard = {(4, 0)}
    tiles = set(shortest_fluid_chain_tiles((0, 0), [(8, 0)], hard_tiles=hard))
    assert (4, 0) not in tiles
    assert not any(max(abs(x - 4), abs(y)) <= 1 for x, y in tiles)
    assert len(tiles) == 13

def test_shortest_fluid_router_treats_tunnelable_tiles_conservatively():
    tiles = set(shortest_fluid_chain_tiles((0, 0), [(8, 0)], tunnelable_tiles={(4, 0)}))
    assert (4, 0) not in tiles
    assert any(max(abs(x - 4), abs(y)) == 1 for x, y in tiles)


def test_narrow_water_uses_paired_underground_pipes() -> None:
    water = {(x, 0) for x in range(4, 4 + MAX_TERRAIN_TUNNEL_TILES)}

    plan = generate_shortest_fluid_chain_link(
        (0, 0), [(16, 0)], "water", tunnelable_tiles=water,
        clearance=0, search_margin=0, allow_terrain_tunnels=True,
    )

    underground = [
        action for action in plan["phases"][0]["actions"]
        if action["entity"] == "pipe-to-ground"
    ]
    assert len(underground) == 2
    directions = {
        (int(action["position"]["x"] - 0.5), int(action["position"]["y"] - 0.5)): action["direction"]
        for action in underground
    }
    assert directions == {(3, 0): "west", (13, 0): "east"}


def test_wide_water_uses_landfill_between_underground_spans() -> None:
    water = {(x, 0) for x in range(4, 46)}

    plan = generate_shortest_fluid_chain_link(
        (0, 0), [(50, 0)], "water", tunnelable_tiles=water,
        clearance=0, search_margin=0, allow_terrain_tunnels=True,
    )

    landfills = {
        (action["position"]["x"], action["position"]["y"])
        for action in plan["phases"][0]["actions"]
        if action["action_type"] == "place_tile_ghost"
    }
    underground = {
        (int(action["position"]["x"] - 0.5), int(action["position"]["y"] - 0.5))
        for action in plan["phases"][0]["actions"]
        if action.get("entity") == "pipe-to-ground"
    }
    surface_pipes = {
        (int(action["position"]["x"] - 0.5), int(action["position"]["y"] - 0.5))
        for action in plan["phases"][0]["actions"]
        if action.get("entity") == "pipe"
    }

    assert landfills == {(13, 0), (14, 0), (24, 0), (25, 0), (35, 0), (36, 0)}
    assert landfills <= underground
    assert not (surface_pipes & water)
    assert len(underground) == 8
    directions = {
        (int(action["position"]["x"] - 0.5), int(action["position"]["y"] - 0.5)): action["direction"]
        for action in plan["phases"][0]["actions"]
        if action.get("entity") == "pipe-to-ground"
    }
    assert directions == {
        (3, 0): "west", (13, 0): "east", (14, 0): "west", (24, 0): "east",
        (25, 0): "west", (35, 0): "east", (36, 0): "west", (46, 0): "east",
    }


def test_water_runs_with_only_one_land_tile_between_are_refused() -> None:
    water = {(x, 0) for x in range(4, 9)} | {(x, 0) for x in range(10, 15)}

    with pytest.raises(ValueError, match="two clear surface tiles"):
        generate_shortest_fluid_chain_link(
            (0, 0), [(18, 0)], "water", tunnelable_tiles=water,
            clearance=0, search_margin=0, allow_terrain_tunnels=True,
        )


def test_shortest_fluid_router_has_a_deterministic_search_bound():
    barrier = {(1, y) for y in range(-1, 2)}
    with pytest.raises(ValueError, match="bounded search area"):
        shortest_fluid_chain_tiles((0, 0), [(2, 0)], hard_tiles=barrier,
                                  clearance=0, search_margin=1)


def test_automatic_fluid_chain_plan_avoids_foreign_fluid_without_tunnelling():
    foreign = [{"fluid": "petroleum-gas", "separated_by_pump": False,
                "tiles": [(4, 0)]}]
    plan = generate_shortest_fluid_chain_link((0, 0), [(8, 0)], "water", foreign)
    assert {action["entity"] for action in plan["phases"][0]["actions"]} == {"pipe"}
    assert (4, 0) not in _tiles(plan)


def _corridor_walls(x_lo: int, x_hi: int) -> set[tuple[int, int]]:
    """Full-height walls (in a margin-2 bound) sealing every detour."""
    return {(x, y) for x in range(x_lo, x_hi + 1) for y in (-2, -1, 1, 2)}


def _ptg(plan: dict) -> dict[tuple[int, int], str]:
    return {
        (int(action["position"]["x"] - 0.5), int(action["position"]["y"] - 0.5)): action["direction"]
        for action in plan["phases"][0]["actions"]
        if action.get("entity") == "pipe-to-ground"
    }


def test_dive_hops_a_single_blocker_tile() -> None:
    """2026-09-05: the crude pipeline died on a mid-pass power pole at
    (-297.5,-57.5). With dives, one pipe-to-ground pair hops the tile
    (outward facings, exactly the live-verified interleaving technique)."""
    hard = {(4, 0)} | _corridor_walls(0, 8)

    with pytest.raises(ValueError, match="bounded search area"):
        generate_shortest_fluid_chain_link(
            (0, 0), [(8, 0)], "crude-oil", hard_tiles=hard,
            clearance=0, search_margin=2,
        )

    plan = generate_shortest_fluid_chain_link(
        (0, 0), [(8, 0)], "crude-oil", hard_tiles=hard,
        clearance=0, search_margin=2, allow_dives=True,
    )

    assert _ptg(plan) == {(3, 0): "west", (5, 0): "east"}
    assert (4, 0) not in _tiles(plan)


def test_dive_spans_nine_blocked_tiles_but_not_twelve() -> None:
    """Max underground span is 10: nine blocks between heads dives, twelve
    refuses cleanly instead of emitting a broken link."""
    plan = generate_shortest_fluid_chain_link(
        (0, 0), [(16, 0)], "crude-oil",
        hard_tiles={(x, 0) for x in range(4, 13)} | _corridor_walls(0, 16),
        clearance=0, search_margin=2, allow_dives=True,
    )
    assert _ptg(plan) == {(3, 0): "west", (13, 0): "east"}

    with pytest.raises(ValueError, match="no placeable pipe-to-ground span"):
        generate_shortest_fluid_chain_link(
            (0, 0), [(19, 0)], "crude-oil",
            hard_tiles={(x, 0) for x in range(4, 16)} | _corridor_walls(0, 19),
            clearance=0, search_margin=2, allow_dives=True,
        )


def test_dive_endpoints_avoid_same_fluid_tiles() -> None:
    """A pair landing on an existing same-fluid pipe would collide in the
    executor: the dive refuses instead of emitting a broken link."""
    foreign = [{"fluid": "crude-oil", "separated_by_pump": False,
                "tiles": [(3, 0)]}]
    with pytest.raises(ValueError, match="placeable pipe-to-ground endpoints"):
        generate_shortest_fluid_chain_link(
            (0, 0), [(8, 0)], "crude-oil", foreign,
            hard_tiles={(4, 0)} | _corridor_walls(0, 8),
            clearance=0, search_margin=2, allow_dives=True,
        )


def test_dive_keeps_foreign_fluids_impassable() -> None:
    """Only physical obstacles are diveable: a full-height foreign pipe run
    seals the bound, and even dives refuse to tunnel under it."""
    foreign = [{"fluid": "petroleum-gas", "separated_by_pump": False,
                "tiles": [(4, y) for y in range(-2, 3)]}]
    with pytest.raises(ValueError):
        generate_shortest_fluid_chain_link(
            (0, 0), [(8, 0)], "water", foreign,
            clearance=0, search_margin=2, allow_dives=True,
        )


def test_combined_link_reuses_one_route_search(monkeypatch):
    from planners import fluid_routing as routing
    original = routing._chain_network
    searches = []
    def counted(*args, **kwargs):
        searches.append(1)
        return original(*args, **kwargs)
    monkeypatch.setattr(routing, '_chain_network', counted)
    plan, segments = routing.plan_shortest_fluid_chain_link((0, 0), [(8, 0)], 'water')
    assert len(searches) == 1
    assert segments[0]['fluid'] == 'water'
    assert plan == routing.generate_shortest_fluid_chain_link((0, 0), [(8, 0)], 'water')


def test_pipeline_windows_cover_every_feasible_interval(monkeypatch):
    from itertools import combinations_with_replacement, product

    from planners import fluid_routing as routing

    for low, high in [(-6, 4), (13, 19)]:
        points = range(low, high + 1)
        intervals = list(combinations_with_replacement(points, 2))
        for limit in range(1, len(points) + 2):
            monkeypatch.setattr(routing, "MAX_PIPELINE_SPAN", limit)
            for a, b in product(points, repeat=2):
                windows = routing._pipeline_windows(low, high, a, b)
                feasible = {(lo, hi) for lo, hi in intervals
                            if hi - lo + 1 <= limit and lo <= min(a, b) <= max(a, b) <= hi}
                assert set(windows) <= feasible
                assert all(any(x <= lo and hi <= y for x, y in windows) for lo, hi in feasible)


@pytest.mark.exhaustive
def test_pipeline_window_formula_contains_any_legal_integer_path_projection():
    z3 = pytest.importorskip("z3")
    low, high, a, b, left, right, limit = z3.Ints("low high a b left right limit")
    # In the short-bounds case the sole window is [low, high]. Otherwise take
    # the leftmost legal start that also reaches the path's rightmost tile.
    distance = limit - 1
    start = z3.If(right - distance > low, right - distance, low)
    solver = z3.Solver()
    solver.add(limit > 0, high - low > distance, low <= left, right <= high,
               left <= a, a <= right, left <= b, b <= right, right - left <= distance)
    # These are exactly the enumerator's four start bounds plus path containment.
    solver.add(z3.Or(start < low, start < a - distance, start < b - distance,
                     start > high - distance, start > a, start > b,
                     start > left, start + distance < right))
    assert solver.check() == z3.unsat
