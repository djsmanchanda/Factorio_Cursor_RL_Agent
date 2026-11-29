# Path: tests/support/belt_flow.py | Purpose: Independent item-flow oracle for emitted belt plans: occupancy, tunnel pairing and delivery.

"""Follow an item through planned belts the way the engine moves it.

The oracle deliberately shares no code with ``planners.belt_bridge``. Its model:

* a surface belt or underground output moves items to the next tile it faces;
  a planned underground span needs mutually nearest axial endpoints of the
  same tier, with matching flow direction and complementary roles;
* a surface corner carries both lanes. The hood of a side-fed underground
  entrance accepts only the inner lane and moves it to the near lane.
  A source inserter loads one lane, while a belt source may load both.
  These transfers were checked in both lanes on Factorio 2.1.25;
* a surface entity may not stand on a blocked or reserved tile; tunnels pass
  under blocked tiles;
* every planned belt must lie on the single path from the start tile.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

VECTORS = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}
OPPOSITE = {"north": "south", "south": "north", "east": "west", "west": "east"}
RIGHT_TURN = {"north": "east", "east": "south", "south": "west", "west": "north"}
Tile = tuple[int, int]


def tile_of(point: Sequence[float]) -> Tile:
    return math.floor(point[0]), math.floor(point[1])


def step(tile: Tile, direction: str, distance: int = 1) -> Tile:
    dx, dy = VECTORS[direction]
    return tile[0] + dx * distance, tile[1] + dy * distance


@dataclass(frozen=True)
class Delivery:
    last_tile: Tile
    last_direction: str
    route_tiles: int


def _is_belt(action: Mapping) -> bool:
    return "belt" in str(action.get("entity", ""))


def trace(
    actions: Iterable[Mapping],
    start: Tile,
    *,
    blocked: set[Tile],
    reserved: set[Tile],
    reach: Mapping[str, int],
    inserter_feed: str | None = None,
) -> Delivery:
    """Follow every loaded lane from `start`, checking the emitted route."""
    belts: dict[Tile, Mapping] = {}
    for action in actions:
        if not _is_belt(action):
            continue
        tile = tile_of((action["position"]["x"], action["position"]["y"]))
        assert tile not in belts, f"two belts on tile {tile}"
        assert tile not in blocked, f"belt on blocked tile {tile}"
        assert tile not in reserved, f"belt on reserved endpoint tile {tile}"
        belts[tile] = action
    assert start in belts, f"no belt on the start tile {start}"
    if inserter_feed is None:
        lanes = {"left", "right"}
    else:
        # An inserter approaching from the belt's right drops on the left.
        lanes = {"left" if RIGHT_TURN[inserter_feed] == belts[start]["direction"] else "right"}

    def tunnel_endpoint(tile, name, direction, backwards=False):
        axial = {direction, OPPOSITE[direction]}
        heading = OPPOSITE[direction] if backwards else direction
        for distance in range(1, reach[name] + 1):
            candidate = step(tile, heading, distance)
            other = belts.get(candidate)
            if other and other["entity"] == name and other["direction"] in axial:
                return candidate, distance
        return None, 0

    current, seen = start, set()
    buried_tiles = 0
    while True:
        assert current not in seen, f"flow loops at {current}"
        seen.add(current)
        action = belts[current]
        facing = action["direction"]
        if action.get("underground_type") == "input":
            name = action["entity"]
            exit_tile, distance = tunnel_endpoint(current, name, facing)
            exit_ = belts.get(exit_tile, {})
            assert exit_.get("underground_type") == "output" and exit_["direction"] == facing, (
                f"tunnel entrance at {current} has no facing exit within {reach[name]} tiles"
            )
            entry_tile, _ = tunnel_endpoint(exit_tile, name, facing, backwards=True)
            assert entry_tile == current, f"tunnel exit at {exit_tile} pairs toward {entry_tile}, not {current}"
            assert exit_tile not in seen, f"flow loops at {exit_tile}"
            seen.add(exit_tile)
            buried_tiles += distance - 1
            current = exit_tile
        following = step(current, facing)
        nxt = belts.get(following)
        if nxt is None:
            break
        assert nxt["direction"] != OPPOSITE[facing], f"belts meet head-on at {following}"
        assert nxt.get("underground_type") != "output", f"surface flow runs into the back of a tunnel exit at {following}"
        if nxt.get("underground_type") == "input" and nxt["direction"] != facing:
            inner, near = ("left", "right") if RIGHT_TURN[facing] == nxt["direction"] else ("right", "left")
            assert lanes == {inner}, f"side input at {following} blocks a loaded lane"
            lanes = {near}
        current = following
    stray = set(belts) - seen
    assert not stray, f"belts off the flow path: {sorted(stray)[:4]}"
    return Delivery(current, belts[current]["direction"], len(belts) + buried_tiles)


def inserter_transfer(action: Mapping) -> tuple[Tile, Tile]:
    """(pickup, drop) tiles of an inserter: pickup on its facing side, drop opposite."""
    tile = tile_of((action["position"]["x"], action["position"]["y"]))
    facing = action["direction"]
    return step(tile, facing), step(tile, OPPOSITE[facing])
