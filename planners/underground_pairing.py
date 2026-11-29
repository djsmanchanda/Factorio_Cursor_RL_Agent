# Path: planners/underground_pairing.py
# Purpose: Model underground-belt pairing on one axis line and report plans that change it.
"""Underground pairing over an observed same-force entity and ghost snapshot.

The first same-prototype endpoint on the line stops the scan, including an
opposite-flow endpoint. Inputs scan downstream and outputs upstream within
reach. A settled pair has mutual candidates, matching flow, and opposite roles.

When a ghost is projected, Factorio can reverse an opposite-flow endpoint
facing it and change its role. Check that risk in action order, then require
``pairs(W + P) == pairs(W) | intended(P)`` for the complete route.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Literal, Mapping, Sequence

Tile = tuple[int, int]
Kind = Literal["input", "output"]

_VECTORS = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}


@dataclass(frozen=True, slots=True)
class UndergroundEndpoint:
    tile: Tile
    name: str
    direction: str
    kind: Kind

    def __post_init__(self) -> None:
        if self.direction not in _VECTORS:
            raise ValueError(f"unknown underground direction: {self.direction!r}")
        if self.kind not in ("input", "output"):
            raise ValueError(f"unknown underground kind: {self.kind!r}")


def _axis(direction: str) -> str:
    return "x" if direction in ("east", "west") else "y"


def _line_key(endpoint: UndergroundEndpoint) -> tuple[str, str, int]:
    axis = _axis(endpoint.direction)
    fixed = endpoint.tile[1] if axis == "x" else endpoint.tile[0]
    return endpoint.name, axis, fixed


def _coordinate(endpoint: UndergroundEndpoint) -> int:
    return endpoint.tile[0] if _axis(endpoint.direction) == "x" else endpoint.tile[1]


def _sign(direction: str) -> int:
    dx, dy = _VECTORS[direction]
    return dx + dy


def _candidate(
    endpoint: UndergroundEndpoint,
    world: Mapping[Tile, UndergroundEndpoint],
    reach: Mapping[str, int],
) -> UndergroundEndpoint | None:
    x, y = endpoint.tile
    dx, dy = _VECTORS[endpoint.direction]
    if endpoint.kind == "output":
        dx, dy = -dx, -dy
    axis = _axis(endpoint.direction)
    for distance in range(1, reach.get(endpoint.name, 0) + 1):
        other = world.get((x + dx * distance, y + dy * distance))
        if other is not None and other.name == endpoint.name and _axis(other.direction) == axis:
            return other
    return None


def _by_tile(endpoints: Iterable[UndergroundEndpoint]) -> dict[Tile, UndergroundEndpoint]:
    world: dict[Tile, UndergroundEndpoint] = {}
    for endpoint in endpoints:
        if world.setdefault(endpoint.tile, endpoint) != endpoint:
            raise ValueError(f"two underground endpoints share tile {endpoint.tile}")
    return world


def resolve_pairs(endpoints: Iterable[UndergroundEndpoint], reach: Mapping[str, int]) -> dict[Tile, Tile]:
    """Return ``{input_tile: output_tile}`` over settled endpoint directions and roles."""
    world = _by_tile(endpoints)

    pairs: dict[Tile, Tile] = {}
    for endpoint in world.values():
        if endpoint.kind != "input":
            continue
        partner = _candidate(endpoint, world, reach)
        if (
            partner is not None
            and partner.kind == "output"
            and partner.direction == endpoint.direction
            and _candidate(partner, world, reach) == endpoint
        ):
            pairs[endpoint.tile] = partner.tile
    return pairs


def pairing_conflicts(
    existing: Sequence[UndergroundEndpoint],
    added: Sequence[UndergroundEndpoint],
    intended: Mapping[Tile, Tile],
    reach: Mapping[str, int],
) -> tuple[str, ...]:
    """Check ordered ghost projection and settled pairing for the complete plan.

    ``existing`` endpoints that coincide exactly with an added endpoint are an
    idempotent re-submission and count once.  An added endpoint on a tile held
    by a different existing endpoint is reported as a conflict.
    """
    try:
        existing_by_tile = _by_tile(existing)
    except ValueError as exc:
        return (str(exc),)
    conflicts: list[str] = []
    merged = dict(existing_by_tile)
    for endpoint in added:
        held = merged.get(endpoint.tile)
        if held is not None:
            if held != endpoint:
                conflicts.append(f"endpoint {endpoint.tile} replaces existing {held.name} {held.kind}")
            continue
        merged[endpoint.tile] = endpoint
        partner = _candidate(endpoint, merged, reach)
        if (
            partner is not None
            and partner.direction != endpoint.direction
            and _candidate(partner, merged, reach) == endpoint
        ):
            conflicts.append(f"endpoint {endpoint.tile} can reverse opposite-flow endpoint {partner.tile}")
    before = resolve_pairs(existing_by_tile.values(), reach)
    after = resolve_pairs(merged.values(), reach)
    for entry, exit_ in sorted(before.items()):
        if after.get(entry) != exit_:
            conflicts.append(
                f"existing pair {entry}->{exit_} becomes {entry}->{after.get(entry)}"
            )
    for entry, exit_ in sorted(intended.items()):
        if after.get(entry) != exit_:
            conflicts.append(
                f"planned pair {entry}->{exit_} resolves to {entry}->{after.get(entry)}"
            )
    expected = {**before, **intended}
    for entry, exit_ in sorted(after.items()):
        if expected.get(entry) != exit_:
            conflicts.append(f"unplanned pair {entry}->{exit_}")
    return tuple(dict.fromkeys(conflicts))


def endpoints_from_actions(actions: Iterable[Mapping]) -> tuple[
    tuple[UndergroundEndpoint, ...], dict[Tile, Tile],
]:
    """Read underground endpoints from plan actions and the planner's intent.

    Planners emit each tunnel as an input action immediately followed by its
    output, so intent is the next same-name output on the input's line in
    action order.  An input with no such output is intent for no pair, which
    the invariant then reports.
    """
    endpoints: list[UndergroundEndpoint] = []
    for action in actions:
        kind = action.get("underground_type")
        name = str(action.get("entity") or "")
        if kind not in ("input", "output") or not name.endswith("underground-belt"):
            continue
        position = action["position"]
        tile = (math.floor(position["x"]), math.floor(position["y"]))
        endpoints.append(UndergroundEndpoint(tile, name, action["direction"], kind))
    intended: dict[Tile, Tile] = {}
    for index, endpoint in enumerate(endpoints):
        if endpoint.kind != "input":
            continue
        for later in endpoints[index + 1:]:
            if (
                later.kind == "output"
                and _line_key(later) == _line_key(endpoint)
                and later.direction == endpoint.direction
                and (_coordinate(later) - _coordinate(endpoint)) * _sign(endpoint.direction) > 0
                and later.tile not in intended.values()
            ):
                intended[endpoint.tile] = later.tile
                break
    return tuple(endpoints), intended
