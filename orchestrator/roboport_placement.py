# Path: orchestrator/roboport_placement.py
# Purpose: Relocate coverage-chain roboports away from existing entities and stage ghosts.

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterable, Sequence

from orchestrator import live_base
from planners.infrastructure import ROBOPORT_CONSTRUCTION_RADIUS, ROBOPORT_LOGISTIC_RADIUS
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


def _shared_boxes(targets, anchors, radius, link):
    """Intersect the legal centres for every target with each anchor's link square."""
    west = math.ceil(max(x for x, _ in targets) - radius)
    east = math.floor(min(x for x, _ in targets) + radius)
    north = math.ceil(max(y for _, y in targets) - radius)
    south = math.floor(min(y for _, y in targets) + radius)
    for x, y in anchors:
        left, right = max(west, math.ceil(x - link)), min(east, math.floor(x + link))
        top, bottom = max(north, math.ceil(y - link)), min(south, math.floor(y + link))
        if left <= right and top <= bottom:
            yield (x, y), (left, right, top, bottom)


def construction_site_cost(positions: Iterable[Point], ports: Sequence[Point]) -> tuple[int, int]:
    """Geometric lower bound on new ports, then the number of uncovered actions."""
    radius = ROBOPORT_CONSTRUCTION_RADIUS
    missing = {p for p in positions if not any(_service_distance(p, q, True) <= radius for q in ports)}
    if not missing:
        return 0, 0
    single = any(_shared_boxes(missing, ports, radius, 2 * ROBOPORT_LOGISTIC_RADIUS))
    return (1 if single else 2), len(missing)


def logistics_overlap(point: Point, ports: Sequence[Point]) -> tuple[float, float]:
    """Shared supply area and additional copies where multiple ports already serve a tile."""
    side = 2 * ROBOPORT_LOGISTIC_RADIUS
    x, y = point
    shared = overlap_area(point, ports, ROBOPORT_LOGISTIC_RADIUS)
    copies = sum((side - abs(x - u)) * (side - abs(y - v)) for u, v in ports
                 if abs(x - u) < side and abs(y - v) < side)
    return shared, copies - shared


def _overlap_rank(point, ports, ghosts, radius):
    supply = logistics_overlap(point, ports)
    planned = logistics_overlap(point, [*ports, *ghosts]) if ghosts else supply
    return supply, planned, supply[0] if radius == ROBOPORT_LOGISTIC_RADIUS else overlap_area(point, ports, radius)


def coverage_group(targets: Iterable[Point], target: Point, radius: float) -> set[Point]:
    """Split a long packet on its widest axis until the target group fits one square."""
    group = {tuple(p) for p in targets} | {target}
    while True:
        bounds = [(min(values), max(values)) for values in zip(*group)]
        axis = max(range(2), key=lambda i: bounds[i][1] - bounds[i][0])
        low, high = bounds[axis]
        if high - low <= 2 * radius:
            return group
        mid = (low + high) / 2
        group = {p for p in group if (p[axis] <= mid) == (target[axis] <= mid)}


def shared_port_site(
    client: RconClient, surface: str, force: str, source: Point, targets: set[Point], *,
    ports: Sequence[Point], port_ghosts: Sequence[Point], service_radius: float, link_distance: float,
    reserved_tiles: set[tuple[int, int]], site_ok: Callable[[Point], bool],
    construction_targets: Sequence[Point] = (),
    future_chests: Iterable[Point] = (),
) -> tuple[Point, Point] | None:
    """Find one connected port for every target in the group before routing a chain."""
    supply = service_radius == ROBOPORT_LOGISTIC_RADIUS
    if not targets or (not supply and len(targets) < 2):
        return None
    boxes = dict(_shared_boxes(targets, ports, service_radius, link_distance))
    if any(anchor != source for anchor in boxes):
        # A different nearby network cannot supply this order. Query once per batch.
        network, *ids = live_base.logistic_networks_covering(client, surface, force, [source, *boxes])
        boxes = {a: boxes[a] for a, n in zip(boxes, ids, strict=True) if network and n == network}
    if not boxes:
        return None
    # All boxes lie within one service radius of every target, bounding the survey.
    left, right, top, bottom = zip(*boxes.values())
    blocked = live_base.occupied_tiles(
        client, surface, (min(left) - 3, min(top) - 3), (max(right) + 3, max(bottom) + 3),
        include_clutter=True, include_resources=True,
    ) | reserved_tiles
    choices = {}
    for anchor, (x0, x1, y0, y1) in boxes.items():
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                point = (x, y)
                if point in targets or not footprint_tile_indices(point, 4).isdisjoint(blocked):
                    continue
                key = math.dist(point, anchor), anchor
                if point not in choices or key < choices[point]:
                    choices[point] = key

    # Chest reach is mandatory. Prefer a single port that also builds the rest
    # of the packet, then extend the supply area away from the existing grid.
    uncovered = [p for p in construction_targets
                 if not any(_service_distance(p, q, True) <= ROBOPORT_CONSTRUCTION_RADIUS for q in ports)]
    bounds = [(max(axis) - ROBOPORT_CONSTRUCTION_RADIUS, min(axis) + ROBOPORT_CONSTRUCTION_RADIUS)
              for axis in zip(*uncovered)]
    centre = tuple((min(axis) + max(axis)) / 2 for axis in zip(*targets))

    # Optional future cells only break ties. Keep the port off their chests
    # and prefer a margin along the bank so later rows can use either side.
    future = [p for p in future_chests if not any(_service_distance(p, q, True) <= service_radius for q in ports)]

    def rank(point):
        needs_more = any(not low <= point[i] <= high for i, (low, high) in enumerate(bounds))
        advance = 0
        if supply:
            anchor = choices[point][1]
            # Align the outward edge with the direction of demand. Two squares
            # can have equal overlap even when one ends well short of that edge.
            gap = _service_distance(centre, anchor, True)
            advance = sum(math.copysign(1, centre[i] - anchor[i]) * (point[i] - anchor[i])
                          for i in range(2) if abs(centre[i] - anchor[i]) == gap)
        count = 0
        margin = 0
        if future:
            footprint = footprint_tile_indices(point, 4)
            for x, y in future:
                dx, dy = abs(x - point[0]), abs(y - point[1])
                if max(dx, dy) <= service_radius and (math.floor(x), math.floor(y)) not in footprint:
                    count += 1
                    margin += 2 * service_radius - dx - dy
        return (needs_more, _overlap_rank(point, ports, port_ghosts, service_radius),
                -count, -advance, -margin, choices[point], point)

    probes = 0
    for point in sorted(choices, key=rank):
        if not site_ok(point):
            continue
        x, y = point
        if live_base.area_clear(client, surface, (x - 2, y - 2), (x + 2, y + 2), avoid_resources=True):
            return point, choices[point][1]
        probes += 1
        if probes >= 8:
            break
    return None


def improve_first_hop(
    client: RconClient, surface: str, source: Point, target: Point, chain: list[Point], *,
    ports: Sequence[Point], pending: Sequence[Point], service_radius: float, service_square: bool,
    link_distance: float, reserved_tiles: set[tuple[int, int]],
    site_ok: Callable[[Point], bool] | None = None, port_ghosts: Sequence[Point] = (),
    link_square: bool = False,
) -> list[Point]:
    """Keep a connected first hop, minimizing logistics overlap before construction overlap."""
    first = chain[0]
    targets = {tuple(p) for p in pending} | {target}
    limit = int(link_distance)
    nearby = [q for q in ports if _service_distance(q, source, True) < 2 * service_radius + link_distance]
    planned = [q for q in port_ghosts if _service_distance(q, source, True) < 2 * service_radius + link_distance]

    def rank(p, served):
        # Pending ports only break ties. They cannot prove service or anchor a link.
        overlap = _overlap_rank(p, nearby, planned, service_radius)
        needs_tail = _service_distance(p, target, service_square) > service_radius
        return (needs_tail, overlap, -served, math.dist(p, target), math.dist(p, first), p)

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
            # Never trade more duplicate logistics area for less construction overlap.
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
