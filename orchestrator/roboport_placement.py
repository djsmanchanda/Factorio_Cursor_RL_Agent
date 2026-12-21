# Path: orchestrator/roboport_placement.py
# Purpose: Relocate coverage-chain roboports away from existing entities and stage ghosts.

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Sequence

from orchestrator import live_base
from planners.infrastructure_geometry import footprint_tile_indices
from tools.rcon_client import RconClient

Point = tuple[float, float]

# A factory corridor can be wider than one local 10-tile detour, especially
# after mine transport and power routes have been built.  Keep the cheap local
# search first, then widen the connected fallback far enough to route around a
# complete district without baking in map coordinates.
_ALTERNATE_SEARCH_RADII = (20, 32, 48, 64, 80)
_ALTERNATE_BEAM = 512


def _service_distance(source: Point, target: Point, square: bool) -> float:
    if square:
        return max(abs(source[0] - target[0]), abs(source[1] - target[1]))
    return math.dist(source, target)


def _local_chain_positions(
    client: RconClient,
    surface: str,
    source: Point,
    target: Point,
    ideals: list[Point],
    *,
    service_radius: float,
    service_square: bool,
    link_distance: float,
    link_square: bool = False,
    search_radius: int = 10,
    reserved_tiles: set[tuple[int, int]] | None = None,
    site_ok: Callable[[Point], bool] | None = None,
) -> list[Point]:
    """Move chain centres off live and already-planned infrastructure."""
    reserved = reserved_tiles or set()
    placed: list[Point] = []
    previous = source
    for index, ideal in enumerate(ideals):
        following = ideals[index + 1] if index + 1 < len(ideals) else None
        candidates = sorted(
            {
                (ideal[0] + dx, ideal[1] + dy)
                for dx in range(-search_radius, search_radius + 1)
                for dy in range(-search_radius, search_radius + 1)
            },
            key=lambda point: (math.dist(point, ideal), point[0], point[1]),
        )
        chosen = next((
            point for point in candidates
            if _service_distance(previous, point, link_square) <= link_distance
            and (following is None or _service_distance(point, following, link_square) <= link_distance)
            and (
                following is not None
                or _service_distance(point, target, service_square) <= service_radius
            )
            and not (footprint_tile_indices(point, 4) & reserved)
            and (site_ok is None or site_ok(point))
            and live_base.area_clear(
                client, surface,
                (point[0] - 2, point[1] - 2),
                (point[0] + 2, point[1] + 2),
                avoid_resources=True,
            )
        ), None)
        if chosen is None:
            raise ValueError(
                f"no clear 4x4 roboport site within {search_radius} tiles of {ideal}"
            )
        placed.append(chosen)
        previous = chosen
    return placed


def _alternate_chain_positions(
    client: RconClient,
    surface: str,
    source: Point,
    target: Point,
    ideals: list[Point],
    *,
    service_radius: float,
    service_square: bool,
    link_distance: float,
    link_square: bool = False,
    reserved_tiles: set[tuple[int, int]],
    site_ok: Callable[[Point], bool] | None = None,
) -> list[Point]:
    """Search a bounded connected corridor after a local ideal is blocked.

    The local placer is intentionally cheap, but a single large factory or
    coastline can make ten tiles around an ideal unusable. Surveying the
    complete bounded corridor once lets this fallback bend several consecutive
    hops together without treating existing infrastructure as removable.
    """
    max_radius = max(_ALTERNATE_SEARCH_RADII)
    min_x = min([source[0], target[0], *[point[0] for point in ideals]]) - max_radius - 3
    max_x = max([source[0], target[0], *[point[0] for point in ideals]]) + max_radius + 3
    min_y = min([source[1], target[1], *[point[1] for point in ideals]]) - max_radius - 3
    max_y = max([source[1], target[1], *[point[1] for point in ideals]]) + max_radius + 3
    blocked = live_base.occupied_tiles(
        client, surface, (min_x, min_y), (max_x, max_y),
        include_clutter=True, include_resources=True,
    )

    def candidates(ideal: Point, radius: int) -> list[Point]:
        points = {
            (float(round(ideal[0] + dx)), float(round(ideal[1] + dy)))
            for dx in range(-radius, radius + 1)
            for dy in range(-radius, radius + 1)
        }
        points = {
            point for point in points
            if point != target
            and not (footprint_tile_indices(point, 4) & blocked)
            and not (footprint_tile_indices(point, 4) & reserved_tiles)
            and (site_ok is None or site_ok(point))
        }
        return sorted(points, key=lambda point: (math.dist(point, ideal), point))

    for radius in _ALTERNATE_SEARCH_RADII:
        states: list[tuple[float, Point, list[Point]]] = [(0.0, source, [])]
        for index, ideal in enumerate(ideals):
            next_states: dict[Point, tuple[float, Point, list[Point]]] = {}
            for candidate in candidates(ideal, radius):
                for score, previous, path in states:
                    if _service_distance(previous, candidate, link_square) > link_distance:
                        continue
                    if index == len(ideals) - 1 and (
                        _service_distance(candidate, target, service_square)
                        > service_radius
                    ):
                        continue
                    candidate_score = score + math.dist(candidate, ideal)
                    existing = next_states.get(candidate)
                    if existing is None or candidate_score < existing[0]:
                        next_states[candidate] = (
                            candidate_score, candidate, [*path, candidate],
                        )
            if not next_states:
                states = []
                break
            states = sorted(
                next_states.values(), key=lambda item: (item[0], item[1]),
            )[:_ALTERNATE_BEAM]
        if states:
            return min(states, key=lambda item: (item[0], item[1]))[2]
    raise ValueError(
        "no connected roboport corridor within "
        f"{max_radius} tiles of the planned route"
    )


def clear_chain_positions(
    client: RconClient,
    surface: str,
    source: Point,
    target: Point,
    ideals: list[Point],
    *,
    service_radius: float,
    service_square: bool,
    link_distance: float,
    link_square: bool = False,
    search_radius: int = 10,
    reserved_tiles: set[tuple[int, int]] | None = None,
    site_ok: Callable[[Point], bool] | None = None,
) -> list[Point]:
    """Place a chain locally, then search alternate connected corridors.

    A blocked local ideal is recoverable when another corridor can connect the
    source to the target. Only after the bounded fallback is exhausted does the
    caller receive ``ValueError`` and decide whether the stage should defer.
    ``site_ok`` is an optional pure-geometry predicate every chosen centre
    must also satisfy (the caller's hookup check; kept as a callable so this
    module stays free of construction_coverage imports).
    """
    reserved = reserved_tiles or set()
    extra = {} if site_ok is None else {"site_ok": site_ok}
    try:
        return _local_chain_positions(
            client, surface, source, target, ideals,
            service_radius=service_radius, service_square=service_square,
            link_distance=link_distance, link_square=link_square, search_radius=search_radius,
            reserved_tiles=reserved, **extra,
        )
    except ValueError as local_error:
        try:
            return _alternate_chain_positions(
                client, surface, source, target, ideals,
                service_radius=service_radius, service_square=service_square,
                link_distance=link_distance, link_square=link_square, reserved_tiles=reserved, **extra,
            )
        except ValueError as alternate_error:
            raise ValueError(
                f"{local_error}; alternate corridor failed: {alternate_error}"
            ) from alternate_error


def _new_area(point: Point, ports: Sequence[Point], radius: float) -> float:
    """Area of the new service square outside the union of the built squares."""
    x, y = point
    clipped = [
        (max(x, px) - radius, min(x, px) + radius, max(y, py) - radius, min(y, py) + radius)
        for px, py in ports if abs(px - x) < 2 * radius and abs(py - y) < 2 * radius
    ]
    edges = sorted({edge for rect in clipped for edge in rect[:2]})
    area = (2 * radius) ** 2
    for left, right in zip(edges, edges[1:]):
        bottom = y - radius
        for low, high in sorted((lo, hi) for a, b, lo, hi in clipped if a <= left < b):
            area -= (right - left) * max(0, high - max(bottom, low))
            bottom = max(bottom, high)
    return area


def overlap_area(point: Point, ports: Sequence[Point], radius: float) -> float:
    """Count each part of the service square already covered by other ports once."""
    return (2 * radius) ** 2 - _new_area(point, ports, radius)


def improve_first_hop(
    client: RconClient, surface: str, source: Point, target: Point, chain: list[Point], *,
    ports: Sequence[Point], pending: Sequence[Point], service_radius: float, service_square: bool,
    link_distance: float, reserved_tiles: set[tuple[int, int]],
    site_ok: Callable[[Point], bool] | None = None, port_ghosts: Sequence[Point] = (),
    link_square: bool = False,
) -> list[Point]:
    """Minimize overlap with the built network among connected first-hop sites."""
    first = chain[0]
    targets = set(pending) | {target}
    limit = int(link_distance)
    nearby = [q for q in ports if _service_distance(q, source, True) < 2 * service_radius + link_distance]
    planned = [q for q in port_ghosts if _service_distance(q, source, True) < 2 * service_radius + link_distance]

    projected_ports = nearby + planned

    def rank(p, served):
        # Pending ports only break ties. They cannot prove service or anchor a link.
        overlap = overlap_area(p, nearby, service_radius)
        projected = overlap_area(p, projected_ports, service_radius) if planned else overlap
        needs_tail = _service_distance(p, target, service_square) > service_radius
        return (needs_tail, overlap, projected, -served, math.dist(p, target), math.dist(p, first), p)

    baseline = rank(first, sum(_service_distance(first, q, True) <= service_radius for q in targets))
    reserved = reserved_tiles.union(*(footprint_tile_indices(q, 4) for q in chain[1:]))
    choices = []
    for dx in range(-limit, limit + 1):
        # Count pending sites inside each candidate square by column, avoiding
        # a full rescan of a long pipe or belt plan for every possible centre.
        x = source[0] + dx
        ys = sorted(y for px, y in targets if abs(px - x) <= service_radius)
        height = limit if link_square else math.floor(math.sqrt(link_distance ** 2 - dx ** 2))
        for dy in range(-height, height + 1):
            y = source[1] + dy
            p = (x, y)
            if p == first or p == target:
                continue
            if _service_distance(p, target, service_square) > service_radius and (
                len(chain) == 1 or _service_distance(p, chain[1], link_square) > link_distance
                or math.dist(p, target) > math.dist(first, target)
            ):
                continue
            served = bisect_right(ys, y + service_radius) - bisect_left(ys, y - service_radius)
            if not footprint_tile_indices(p, 4).isdisjoint(reserved):
                continue
            score = rank(p, served)
            # A shortcut saves a port, but it must not increase this hop's overlap.
            if score[1] <= baseline[1] and score < baseline:
                choices.append(score)
    if not choices:
        return chain
    # One terrain survey, then recheck the exact box before replacing the known legal site.
    x, y = source
    extent = limit + 3
    blocked = live_base.occupied_tiles(client, surface, (x - extent, y - extent), (x + extent, y + extent),
                                       include_clutter=True, include_resources=True)
    probes = 0
    for score in sorted(choices):
        point = score[-1]
        if footprint_tile_indices(point, 4) & blocked or (site_ok and not site_ok(point)):
            continue
        x, y = point
        if live_base.area_clear(client, surface, (x - 2, y - 2), (x + 2, y + 2), avoid_resources=True):
            return [point, *chain[1:]] if score[0] else [point]
        probes += 1
        if probes >= 8:
            break
    return chain
