# Path: orchestrator/stage_extraction.py
# Purpose: Deterministic local extraction geometry that keeps mining egress on ore and smelting off the ore reservation.

from __future__ import annotations

import math
import time
from collections import OrderedDict
from copy import deepcopy
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from itertools import islice
from typing import Mapping

from orchestrator import demand_siting, extraction_capacity, extraction_state, live_base, resource_patches
from orchestrator import session_semantics
from orchestrator.session_config import active_session_config
from orchestrator.work_state import WorkStateSignal
from planners.mining_geometry import mining_drill_positions, paired_mining_drill_positions
from planners.plan_validation import ENTITY_FOOTPRINTS, actions, entity_footprint_tiles
from planners.smelter_block import (
    FURNACES_PER_MODULE, REFINERY_GENERATION_1_CAPACITIES,
    generate_managed_refinery_plan, refinery_interfaces,
)
from planners.resource_layouts import (
    DIRECT_EAST_CONTINUATION_TILES,
    generate_direct_mine_row_expansion,
    generate_parallel_mining_row_expansion,
    generate_shared_belt_batch_expansion,
    generate_shared_belt_column_expansion,
    generate_direct_mining_to_chest,
    mine_substation_positions,
    shared_belt_column_positions,
)
from planners.recipe_data import LINE_RECIPES, MACHINE_SPEEDS
from planners.zoning_geometry import MINING_APRON_TILES, Rect
from tools.rcon_client import RconClient

Point = tuple[float, float]
ELECTRIC_DRILL_ITEMS_PER_SECOND = 0.5


@dataclass(frozen=True)
class LocalExtractionRouteBudget:
    """Finite budget for a mine-to-refinery route preflight.

    Distance is only a pruning budget.  A route is accepted only after the
    caller's live route planner reports that it is legal for the surveyed
    occupancy and interfaces.  Keeping action and material limits here stops a
    long but technically legal route from consuming an unbounded construction
    transaction.
    """

    max_route_tiles: int = 640
    max_actions: int = 2_048
    max_material_items: int = 4_096
    max_search_nodes: int = 250_000

    def __post_init__(self) -> None:
        for name in (
            "max_route_tiles", "max_actions", "max_material_items",
            "max_search_nodes",
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{name} must be a positive integer")


DEFAULT_LOCAL_EXTRACTION_ROUTE_BUDGET = LocalExtractionRouteBudget()
# Compatibility export for callers that still use the old name.  New callers
# should pass a LocalExtractionRouteBudget so route/action/material limits are
# kept together.  The old 300-tile policy is deliberately gone.
LOCAL_MODE_MAX_LINK_TILES = DEFAULT_LOCAL_EXTRACTION_ROUTE_BUDGET.max_route_tiles


@dataclass(frozen=True)
class LocalExtractionRouteAssessment:
    """Result returned by the actual route planner for one candidate site."""

    legal: bool
    route_tiles: int = 0
    action_count: int = 0
    search_nodes: int = 0
    material_bill: Mapping[str, int] = field(default_factory=dict)
    reason: str = ""

    @property
    def material_items(self) -> int:
        return sum(max(0, int(count)) for count in self.material_bill.values())


RoutePreflight = Callable[
    [Point, Point, LocalExtractionRouteBudget], LocalExtractionRouteAssessment
]
# (collector head, destination tile, tiles to avoid) -> route actions, or a
# rejection reason.  The destination is entered heading east.
CollectorLink = Callable[
    [Point, Point, frozenset[tuple[int, int]]], "tuple[dict, ...] | str"
]


def route_assessment_from_actions(
    actions: list[dict] | tuple[dict, ...],
    *,
    route_tiles: int,
    search_nodes: int = 0,
    legal: bool = True,
    reason: str = "",
) -> LocalExtractionRouteAssessment:
    """Build a route assessment from executable actions.

    This helper is intentionally small so the belt preflight can report the
    material cost of its exact route without duplicating bill logic in the
    extraction planner.
    """
    bill: dict[str, int] = {}
    for action in actions:
        action_type = action.get("action_type")
        if action_type in {"place_entity", "place_ghost"}:
            item = str(action["entity"])
        elif action_type == "place_tile_ghost":
            item = str(action["tile"])
        else:
            continue
        bill[item] = bill.get(item, 0) + 1
    return LocalExtractionRouteAssessment(
        legal=legal,
        route_tiles=int(route_tiles),
        action_count=len(actions),
        search_nodes=int(search_nodes),
        material_bill=bill,
        reason=reason,
    )


def route_budget_failure(
    assessment: LocalExtractionRouteAssessment,
    budget: LocalExtractionRouteBudget,
) -> str | None:
    """Return a stable rejection reason, or ``None`` when a route is usable."""
    if not assessment.legal:
        return assessment.reason or "route planner rejected the candidate"
    if assessment.route_tiles > budget.max_route_tiles:
        return (
            f"route needs {assessment.route_tiles} tiles, beyond the "
            f"{budget.max_route_tiles}-tile route budget"
        )
    if assessment.action_count > budget.max_actions:
        return (
            f"route needs {assessment.action_count} actions, beyond the "
            f"{budget.max_actions}-action route budget"
        )
    if assessment.search_nodes > budget.max_search_nodes:
        return (
            f"route search used {assessment.search_nodes} nodes, beyond the "
            f"{budget.max_search_nodes}-node search budget"
        )
    if assessment.material_items > budget.max_material_items:
        return (
            f"route needs {assessment.material_items} material items, beyond "
            f"the {budget.max_material_items}-item route budget"
        )
    return None
NEW_MINE_MAX_CANDIDATES = 300
_MINING_SITE_BATCH_SIZE = 32
SECOND_COLLECTOR_MAX_ROWS = 8
_SECOND_COLLECTOR_RECHECK_SECONDS = 60
_SECOND_COLLECTOR_FAILURE_LIMIT = 16
RESERVED_ADDITIONAL_DRILLS = 20
RESERVED_PAIR_COLUMNS = extraction_state.RESERVED_PAIR_COLUMNS
REFINERY_SITE_CLEARANCE_TILES = 10.0
_NEW_DIRECT_MINE_CACHE: dict[tuple[object, ...], tuple[Point, int, dict, Point]] = {}


@dataclass(frozen=True)
class _CollectorRowFailure:
    inputs: tuple[object, ...]
    geometry: str
    reason: str
    checked_at: float


_SECOND_COLLECTOR_ROW_FAILURES: OrderedDict[tuple[int, str, str], _CollectorRowFailure] = OrderedDict()


def clear_new_mine_cache() -> None:
    """Forget read-only site surveys at the start of an episode controller."""
    _NEW_DIRECT_MINE_CACHE.clear()
    _SECOND_COLLECTOR_ROW_FAILURES.clear()
    extraction_state.clear_growth_limits()


def invalidate_new_mine_cache(
    client: RconClient, surface: str, ore: str | None = None,
) -> None:
    """Invalidate site choices after construction changes extraction occupancy."""
    client_id = id(client)
    for cache in (_NEW_DIRECT_MINE_CACHE, _SECOND_COLLECTOR_ROW_FAILURES):
        for key in list(cache):
            if key[:2] == (client_id, surface) and (ore is None or key[2] == ore):
                cache.pop(key)


class PendingSystemDeferred(WorkStateSignal):
    """A plate system for this ore is still constructing; demand must wait.

    The typed state lets callers wait for construction without matching prose."""

    def __init__(self, message: str) -> None:
        super().__init__(
            message,
            code="pending_system_construction",
            classification="intended_difficulty",
            state="constructing",
        )


class DistrictExpansionUnbuildable(WorkStateSignal):
    """An owned resource district has no batch the planner can build next.

    Nothing is under construction, so waiting cannot change the outcome; the
    state is terminal for this checkpoint and must not be treated as in progress."""

    def __init__(
        self, message: str, *, cause: str | None = None,
        details: Mapping[str, object] | None = None,
    ) -> None:
        if cause is not None and cause not in EXPANSION_CAUSES:
            raise ValueError(f"Unknown district expansion cause {cause!r}")
        super().__init__(
            message,
            code="district_expansion_unbuildable",
            classification="intended_difficulty",
            state="failed",
            details={**(details or {}), **({"cause": cause} if cause else {})},
        )


# Typed reasons a district cannot add its next module.  ``arith_prefix``: a
# buildable prefix shorter than one six-drill module; ``off_patch``: the next
# column leaves the ore (or reaches a foreign ore); ``corridor_blocked``:
# standing infrastructure; ``merge_reach``: the belt tier cannot tunnel into a
# parallel band's splitter; ``no_second_site``: no clear second collector on
# the patch; ``link_unroutable``: a second site exists but its ore cannot reach
# the owned collector.
EXPANSION_CAUSES = frozenset({
    "arith_prefix", "off_patch", "corridor_blocked", "merge_reach",
    "no_second_site", "link_unroutable",
})


@dataclass(frozen=True)
class LocalExtractionPlan:
    ore: str
    mine_origin: Point | None
    drill_count: int
    furnace_count: int
    mining_productivity_bonus: float
    smelter_origin: Point
    ore_output: Point
    build_plan: dict | None
    expansion_positions: tuple[Point, ...] = ()
    row_drill_count: int = 0
    expansion_step: int = -1
    system_drill_count_before: int = 0
    system_drill_target: int = 0
    shared_belt_y: float | None = None
    smelter_flow_direction: str = "east"
    smelter_vertical_mirror: bool = False
    first_column_x: float | None = None
    smelter_reserved_area: tuple[Point, Point] | None = None


def existing_mine_service_geometry(
    output: Point, drill_count: int, expansion_step: int = -1, *,
    shared_belt_y: float | None = None,
    first_column_x: float | None = None,
) -> tuple[Point, tuple[Point, Point], Point, list[Point]]:
    """Reconstruct immutable direct-mine power/service geometry on retry."""
    belt_y = output[1] if shared_belt_y is None else shared_belt_y
    if first_column_x is not None:
        upper = [(first_column_x + 3 * index, belt_y - 2)
                 for index in range(drill_count)]
    else:
        upper = [(output[0] + expansion_step * (4 + 3 * index), belt_y - 2)
                 for index in range(drill_count)]
    drills = upper + [(x, belt_y + 2) for x, _ in upper]
    first_x = min(position[0] for position in upper)
    last_x = max(position[0] for position in upper)
    origin = (first_x - 1.5, belt_y - 0.5)
    area = ((min(first_x, output[0]) - 15, belt_y - 15),
            (max(last_x, output[0]) + 15, belt_y + 15))
    substation = mine_substation_positions(
        sorted({x for x, _y in drills}), belt_y,
    )[0]
    return origin, area, substation, drills

def planned_mine_service_geometry(
    plan: dict, output: Point,
) -> tuple[Point, tuple[Point, Point], Point, list[Point]]:
    """Read a new paired mine's service geometry from the plan that builds it.

    ``existing_mine_service_geometry`` rebuilds positions from a west-side legacy outlet. For a new
    belt-ended mine that named no real drill, so its power was never checked (supply 206162).
    """
    placed: dict[str, list[Point]] = {}
    for phase in plan["phases"]:
        for action in phase["actions"]:
            position = action["position"]
            placed.setdefault(action["entity"], []).append((position["x"], position["y"]))
    drills = sorted(placed["electric-mining-drill"])
    xs, ys = zip(*drills)
    belt_y = (min(ys) + max(ys)) / 2
    left, right = min(*xs, output[0]), max(*xs, output[0])
    return ((min(xs) - 1.5, belt_y - 0.5), ((left - 15, belt_y - 15), (right + 15, belt_y + 15)),
            min(placed["substation"]), drills)


def adjacent_mining_positions(
    output: Point, drill_count: int, expansion_step: int = -1,
    *, first_column_x: float | None = None,
) -> list[Point]:
    """Mirror the primary south-facing row below its shared output belt."""
    return sorted([
        ((first_column_x + 3 * index) if first_column_x is not None
         else output[0] + expansion_step * (4 + 3 * index), output[1] + 2)
        for index in range(drill_count)
    ])


def adjacent_mine_row_state(
    client: RconClient, surface: str, output: Point, drill_count: int,
    expansion_step: int = -1, *, first_column_x: float | None = None,
) -> str:
    """Return missing, complete, or partial for the deterministic second row."""
    entities = [
        live_base.entity_at(client, surface, position)
        for position in adjacent_mining_positions(
            output, drill_count, expansion_step, first_column_x=first_column_x,
        )
    ]
    drills = [entity is not None and entity["name"] == "electric-mining-drill"
              for entity in entities]
    if all(drills):
        return "complete"
    if any(entity is not None for entity in entities):
        return "partial"
    return "missing"


def _mining_origin_bounds(
    patch_min: Point, patch_max: Point, machine_count: int,
) -> tuple[tuple[int, int], tuple[int, int]]:
    return (
        (math.floor(patch_min[0]) - 3 * machine_count + 1, math.floor(patch_min[1]) + 1),
        (math.floor(patch_max[0]), math.floor(patch_max[1]) + 3),
    )


def _mining_row_box(origin: Point, columns: int) -> tuple[Point, Point]:
    x, y = origin
    # The substation is centred five tiles north of the row origin and spans
    # two tiles. Survey its northern tile before admitting this collector.
    return (x - 6, y - 6), (x + columns * 3 + 4, y + 7)


def candidate_mining_origins(
    preferred: Point, patch_min: Point, patch_max: Point, machine_count: int,
) -> list[Point]:
    """Integer row origins whose drill footprints can overlap the patch box."""
    (min_x, min_y), (max_x, max_y) = _mining_origin_bounds(
        patch_min, patch_max, machine_count,
    )
    origins = [
        (float(x), float(y))
        for x in range(min_x, max_x + 1)
        for y in range(min_y, max_y + 1)
    ]
    return sorted(
        origins, key=lambda point: (math.dist(point, preferred), point[1], point[0])
    )


def choose_mining_origin(
    preferred: Point,
    patch_min: Point,
    patch_max: Point,
    machine_count: int,
    area_is_clear: Callable[[Point, Point], bool],
    footprint_has_resource: Callable[[list[Point]], bool],
    reserved_pair_columns: int = 0,
    allowed_origins: set[Point] | None = None,
    max_area_probes: int = 300,
) -> tuple[Point, int] | None:
    """Choose a complete paired row; never shrink below requested capacity.

    Probing is bounded: candidate origins span the whole patch box, and each
    costs two live RCON surveys. Live run 28 (2026-08-22) spent ~4 minutes
    silently probing 2226 candidates on a patch already saturated by our own
    drill rows before failing -- exhaustion must surface in seconds.
    """
    probes = 0
    for origin in candidate_mining_origins(
        preferred, patch_min, patch_max, machine_count
    ):
        if allowed_origins is not None and origin not in allowed_origins:
            continue
        total_columns = machine_count + reserved_pair_columns
        probes += 1
        if probes > max_area_probes:
            return None
        if not area_is_clear(*_mining_row_box(origin, total_columns)):
            continue
        if footprint_has_resource(
            paired_mining_drill_positions(origin, total_columns)
        ):
            return origin, machine_count
    return None

def _supported_pair_reserve(
    origin: Point,
    row_drill_count: int,
    maximum: int,
    area_is_clear: Callable[[Point, Point], bool],
    footprint_has_resource: Callable[[list[Point]], bool],
) -> int:
    """Largest contiguous future corridor supported by this exact patch slice."""
    low, high, best = 0, maximum, 0
    while low <= high:
        candidate = (low + high) // 2
        total_columns = row_drill_count + candidate
        fits = area_is_clear(*_mining_row_box(origin, total_columns)) and footprint_has_resource(
            paired_mining_drill_positions(origin, total_columns)
        )
        if fits:
            best, low = candidate, candidate + 1
        else:
            high = candidate - 1
    return best


def choose_mining_origin_with_reserve(
    preferred: Point,
    patch_min: Point,
    patch_max: Point,
    machine_count: int,
    maximum_reserve: int,
    area_is_clear: Callable[[Point, Point], bool],
    footprint_has_resource: Callable[[list[Point]], bool],
    *,
    max_candidates: int = NEW_MINE_MAX_CANDIDATES,
    excluded_box: Callable[[Point, Point], bool] | None = None,
    survey_batch: Callable[[list[tuple[Point, int]]], list[int | None]] | None = None,
) -> tuple[Point, int] | None:
    """Choose the nearest row with the largest supported future reserve.

    ``excluded_box`` rejects known-owned land without a live probe and
    without spending the candidate budget, so a second site is not starved
    by the 300 candidates nearest an owned district.

    Each candidate origin is visited once. The previous descending reserve
    loop restarted the same 300-candidate live survey for every reserve size;
    the reduced-v1 copper patch therefore spent about 162 seconds repeating
    identical RCON probes before reaching the same six-drill row.
    """
    origins = islice((
        origin for origin in candidate_mining_origins(
            preferred, patch_min, patch_max, machine_count,
        )
        if excluded_box is None or not excluded_box(*_mining_row_box(origin, machine_count))
    ), max(0, max_candidates))

    def unreserved_width(origin: Point) -> int:
        # The boxes grow east from the same corner. A reservation that blocks
        # one width also blocks all larger widths.
        cap = maximum_reserve
        if excluded_box is not None:
            while cap and excluded_box(*_mining_row_box(origin, machine_count + cap)):
                cap -= 1
        return cap

    def survey_one(origin: Point) -> list[int | None]:
        if not area_is_clear(*_mining_row_box(origin, machine_count)):
            return [None]
        if not footprint_has_resource(paired_mining_drill_positions(origin, machine_count)):
            return [None]
        return [_supported_pair_reserve(
            origin, machine_count, unreserved_width(origin), area_is_clear, footprint_has_resource,
        )]

    best: tuple[Point, int] | None = None
    batch_size = _MINING_SITE_BATCH_SIZE if survey_batch is not None else 1
    while batch := list(islice(origins, batch_size)):
        if survey_batch is None:
            reserves = survey_one(batch[0])
        else:
            reserves = survey_batch([(origin, unreserved_width(origin)) for origin in batch])
        # A native survey can end at the first row with the full reserve.
        for origin, reserve in zip(batch, reserves):
            if reserve is not None and (best is None or reserve > best[1]):
                best = (origin, reserve)
            if reserve == maximum_reserve:
                return best
    return best

def direct_mine_plan(
    origin: Point,
    machine_count: int,
    *,
    belt_type: str,
    inserter_type: str,
    reserved_pair_columns: int = RESERVED_PAIR_COLUMNS,
    prebuilt_pair_columns: int = 0,
    output_side: str = "west",
    continuation_tiles: int | None = None,
) -> tuple[dict, Point]:
    """Return a paired mine start with its measured future corridor reserved.

    ``output_side`` picks which end of the shared collector belt is the haul
    head. Managed refineries are east-flow and their feed must be approached
    travelling east, so east of the row is the only side that connects without
    a detour around the whole patch (live run of 2026-08-24 04:00 hauled from
    a west-flowing head, misconnected diagonally, and starved the refinery).
    """
    ox, oy = origin
    upper = mining_drill_positions(origin, machine_count)
    belt_y = oy + 0.5
    if output_side not in {"east", "west"}:
        raise ValueError(f"Unknown mine output side: {output_side}")
    if output_side == "east":
        last_x = upper[-1][0]
        # Keep the collector straight east for a bounded reserve before the
        # refinery haul turns. This leaves a reusable line for later columns
        # instead of forcing every expansion through the first corner.
        if continuation_tiles is None:
            continuation_tiles = DIRECT_EAST_CONTINUATION_TILES
        collector_end = last_x + 2 + continuation_tiles
        belt_anchor = (collector_end, belt_y)
        # The generator extends from the actual drill head. Passing the
        # already-extended anchor as its chest would count the reserve twice.
        output_chest = (last_x + 2, belt_y)
    else:
        if continuation_tiles not in (None, 0):
            raise ValueError("continuation_tiles only applies to east-flow mines")
        belt_anchor = (ox - 2.5, belt_y)
        # Dedicated refinery feeds are belt-only: belt_anchor is the west turn tile.
        # Side taps remain available to generic multi-input layouts, but never sit
        # in the raw ore path.
        output_chest = (belt_anchor[0] + 2, belt_anchor[1])
    inserter_type = "inserter"
    plan = generate_direct_mining_to_chest(
        upper, output_chest, belt_type=belt_type, inserter_type=inserter_type,
        output_side=output_side, reserved_pair_columns=reserved_pair_columns,
        prebuilt_pair_columns=prebuilt_pair_columns,
        continuation_tiles=continuation_tiles or 0,
        include_side_tap=False,
    )
    plan["phases"][0]["actions"] = [
        {"action_type": "place_entity", "entity": "substation",
         "position": {"x": x, "y": y}}
        for x, y in mine_substation_positions(
            [x for x, _y in upper], belt_anchor[1],
        )
    ]
    lower = [(x, belt_anchor[1] + 2) for x, _ in upper]
    mirrored = generate_direct_mine_row_expansion(
        lower, belt_anchor[1], include_power=False,
    )
    plan["phases"].extend(mirrored["phases"])
    return plan, belt_anchor


def _new_direct_mine(
    client: RconClient, surface: str, ore: str, nearest_tile: Point,
    patch_min: Point, patch_max: Point, machine_count: int,
    belt_type: str, inserter_type: str, belt_stock: int,
    blocked_tiles: frozenset[tuple[int, int]] = frozenset(),
    preferred: Point | None = None,
) -> tuple[Point, int, dict, Point]:
    """Choose the next clear independent row on the same resource patch.

    ``blocked_tiles`` are owned or reserved tiles that a live clear-area probe
    cannot see (an unbuilt growth corridor, a pending plan); ``preferred``
    replaces the live staging-box search when the caller already knows where
    the remaining ore lies.
    """
    patch_columns = max(0, math.floor((patch_max[0] - patch_min[0]) / 3) + 1)
    row_drill_count = min(machine_count, patch_columns)
    if row_drill_count < 1:
        raise ValueError(f"The {ore} patch cannot fit a mining-drill pair")
    maximum_reserve = min(
        RESERVED_PAIR_COLUMNS, patch_columns - row_drill_count,
    )
    if preferred is None:
        preferred_box = live_base.find_clear_area(
            client, surface, (nearest_tile[0] - 5, nearest_tile[1] - 5),
            row_drill_count * 3 + 10, 12,
        )
        if preferred_box is None:
            # Geography, not a bug: standing infrastructure owns every staging
            # strip. Defer (PendingSystemDeferred) so background gates such as the
            # fast-belt capacity ladder pause instead of killing the run.
            raise PendingSystemDeferred(
                f"No clear staging area found near the {ore} patch at {nearest_tile}"
            )
        preferred = (round(preferred_box[0]), round(preferred_box[1] + 5))
    excluded_box = (
        (lambda lower, upper: box_touches_tiles(blocked_tiles, lower, upper))
        if blocked_tiles else None
    )
    area_is_clear = lambda lower, upper: (
        (excluded_box is None or not excluded_box(lower, upper))
        and live_base.area_clear(client, surface, lower, upper)
    )
    footprint_has_resource = lambda centres: live_base.drill_footprints_have_resource(
        client, surface, ore, centres
    )
    row_boxes = [
        _mining_row_box((0, 0), columns)
        for columns in range(row_drill_count, row_drill_count + maximum_reserve + 1)
    ]
    drill_centres = paired_mining_drill_positions((0, 0), row_drill_count + maximum_reserve)

    def survey_batch(candidates: list[tuple[Point, int]]) -> list[int | None]:
        return live_base.mining_site_reserves(
            client, surface, ore, candidates, row_boxes, drill_centres, row_drill_count,
        )

    # Reserve the corridor *west* of the initial row.  The east end is the
    # permanent haul head, so reserving east made phase 2 place drills on the
    # first outbound belt tile (live iron mine: x=25.5).
    selected = choose_mining_origin_with_reserve(
        preferred, patch_min, patch_max, row_drill_count, maximum_reserve,
        area_is_clear, footprint_has_resource, excluded_box=excluded_box,
        survey_batch=survey_batch if callable(getattr(client, "command", None)) else None,
    )
    if selected is None:
        raise PendingSystemDeferred(
            f"No clear position near the {ore} patch at {nearest_tile} "
            "puts every drill on ore -- the patch is saturated by standing "
            "infrastructure; expansion defers instead of bulldozing it"
        )
    selected_origin, reserved_columns = selected
    # `selected_origin` is the west edge of a fully verified strip.  Start at
    # its east edge so every future column extends west, away from the head.
    origin = (
        int(selected_origin[0] + 3 * reserved_columns),
        int(selected_origin[1]),
    )
    plan, output = direct_mine_plan(
        origin, row_drill_count, belt_type=belt_type, inserter_type=inserter_type,
        reserved_pair_columns=reserved_columns,
        output_side="east",
    )
    plan["verified_reserve_columns"] = reserved_columns
    # A character or vehicle may enter the row while the rest of the
    # district is planned. Check placement again in the executor's tick.
    plan["atomic"] = True
    return origin, row_drill_count * 2, plan, output


def _cached_new_direct_mine(
    client: RconClient, surface: str, ore: str, nearest_tile: Point,
    patch_min: Point, patch_max: Point, machine_count: int,
    belt_type: str, inserter_type: str, belt_stock: int,
    blocked_tiles: frozenset[tuple[int, int]] = frozenset(),
    preferred: Point | None = None,
) -> tuple[Point, int, dict, Point]:
    """Reuse an unchanged read-only site survey until a mine is submitted.

    Callers mutate plans while attaching surface and force metadata, so every
    cache read returns a deep copy rather than sharing the cached blueprint.
    """
    key = (
        id(client), surface, ore, nearest_tile, patch_min, patch_max,
        machine_count, belt_type, inserter_type, blocked_tiles, preferred,
    )
    cached = _NEW_DIRECT_MINE_CACHE.get(key)
    if cached is None:
        cached = _new_direct_mine(
            client, surface, ore, nearest_tile, patch_min, patch_max,
            machine_count, belt_type, inserter_type, belt_stock,
            blocked_tiles=blocked_tiles, preferred=preferred,
        )
        _NEW_DIRECT_MINE_CACHE[key] = deepcopy(cached)
    return deepcopy(cached)


def owned_collector_tiles(mine: extraction_state.ResourceMine) -> frozenset[tuple[int, int]]:
    """Drill rows, belt, remaining verified corridor and head of one collector."""
    spare = max(0, mine.row_capacity - mine.drill_count)
    first_x = mine.first_column_x if mine.first_column_x is not None else mine.output[0]
    head_x = mine.haul_head[0] if mine.haul_head is not None else mine.output[0]
    west = min(mine.output[0], first_x - 1.5 - 3 * spare)
    belt_y = mine.shared_belt_y
    return frozenset(
        (x, y)
        for x in range(math.floor(west), math.floor(head_x) + 1)
        for y in range(math.floor(belt_y - 4.5), math.floor(belt_y + 4.5))
    )


def _second_collector(
    client: RconClient, surface: str, ore: str,
    owned: extraction_state.ResourceMine,
    patch: resource_patches.ResourcePatch, requested: int, *,
    belt_type: str, inserter_type: str, belt_stock: int,
    reserved_tiles: frozenset[tuple[int, int]],
    link_route: CollectorLink | None, causes: dict[str, str],
    protected_tiles: frozenset[tuple[int, int]] = frozenset(),
) -> tuple[Point, int, dict, Point, float]:
    """Open a second collector on the owned patch that feeds the owned tail.

    The fresh-site planner chooses the row (its live clear-area probe already
    rejects standing drills, belts and ghosts; the owned corridor and recorded
    reservations are excluded explicitly because they are not entities). The
    link enters the owned collector's west tail heading east, so the new ore
    rides the owned collector and haul into the owned refinery, which grows
    on the ordinary cohesive refinery path.
    """
    def unbuildable(cause: str, reason: str, **extra: object) -> DistrictExpansionUnbuildable:
        return DistrictExpansionUnbuildable(
            f"The owned {ore} resource district at {owned.output} has no "
            "buildable straight, parallel or second collector in the attempted search "
            f"for {requested} additional drills: {reason}",
            cause=cause,
            details={"causes": {**causes, "second": cause}, **extra},
        )

    if owned.first_column_x is None or owned.haul_head is None:
        raise unbuildable(
            "no_second_site", "only an east-flow collector can take a tail link",
        )
    if link_route is None:
        raise unbuildable("no_second_site", "no live link planner was supplied")
    owned_tiles = owned_collector_tiles(owned)
    blocked = frozenset(reserved_tiles) | owned_tiles
    config = active_session_config()
    # ops_second_collector_own_corridor: a verified growth limit shrinks the owned corridor, but the
    # mine's recorded default growth band still claims the tail. That band is the mine's own, not a
    # foreign claim, so the link may cross it to reach the owned tail. Row siting stays unchanged.
    own_band = (
        owned_collector_tiles(replace(owned, row_capacity=owned.drill_count + RESERVED_PAIR_COLUMNS)) - owned_tiles
        if config and config.second_collector_own_corridor else frozenset()
    )
    row_pairs = min(
        max(1, requested // 2),
        math.floor((patch.maximum[0] - patch.minimum[0]) / 3) + 1,
    )
    origin_min, origin_max = _mining_origin_bounds(patch.minimum, patch.maximum, row_pairs)
    site_min = _mining_row_box(origin_min, row_pairs)[0]
    site_max = _mining_row_box(origin_max, row_pairs)[1]
    lower = (math.floor(site_min[0]), math.floor(site_min[1]))
    upper = (math.ceil(site_max[0]), math.ceil(site_max[1]))
    site_inputs = (
        owned.output, patch.nearest, patch.minimum, patch.maximum, requested,
        frozenset((x, y) for x, y in blocked if (
            lower[0] <= x <= upper[0] and lower[1] <= y <= upper[1]
        )),
    )
    key = (id(client), surface, ore)
    geometry = live_base.mining_site_geometry(
        client, surface, lower, upper,
    ) if row_pairs > 0 and hasattr(client, "command") else None
    previous = _SECOND_COLLECTOR_ROW_FAILURES.get(key)
    reuse_failure = (
        previous is not None and previous.inputs == site_inputs
        and previous.geometry == geometry
        and time.monotonic() - previous.checked_at < _SECOND_COLLECTOR_RECHECK_SECONDS
    )
    if not reuse_failure:
        _SECOND_COLLECTOR_ROW_FAILURES.pop(key, None)
    # Start where the patch is deepest, not beside the exhausted owned edge.
    centre = (
        round((patch.minimum[0] + patch.maximum[0]) / 2),
        round((patch.minimum[1] + patch.maximum[1]) / 2),
    )
    tail = (owned.output[0] - 1, owned.shared_belt_y)
    # Other owners' belts stay off-limits even where own_band discounts
    # reservations; a tail on one would inject ore into that hardware.
    if (math.floor(tail[0]), math.floor(tail[1])) in protected_tiles:
        raise unbuildable(
            "link_unroutable", f"the owned tail {tail} is a protected belt",
            owned_tail=tail,
        )
    refusals: list[dict[str, object]] = []
    search_blocked = blocked
    if reuse_failure:
        refusals.append({"stage": "row", "reason": previous.reason})
    for index in range(0 if reuse_failure else SECOND_COLLECTOR_MAX_ROWS):
        try:
            origin, drill_count, plan, head = _new_direct_mine(
                client, surface, ore, patch.nearest, patch.minimum, patch.maximum,
                max(1, requested // 2), belt_type, inserter_type, belt_stock,
                blocked_tiles=search_blocked, preferred=centre,
            )
        except (PendingSystemDeferred, ValueError) as error:
            refusals.append({"stage": "row", "reason": str(error)})
            # Only cache "no first row". A failed link depends on geometry
            # outside this envelope and must stay eligible for a fresh check.
            if index == 0 and isinstance(error, PendingSystemDeferred) and geometry is not None:
                confirmed = live_base.mining_site_geometry(client, surface, lower, upper)
                if confirmed == geometry:
                    _SECOND_COLLECTOR_ROW_FAILURES[key] = _CollectorRowFailure(
                        site_inputs, geometry, str(error), time.monotonic(),
                    )
                    if len(_SECOND_COLLECTOR_ROW_FAILURES) > _SECOND_COLLECTOR_FAILURE_LIMIT:
                        _SECOND_COLLECTOR_ROW_FAILURES.popitem(last=False)
            break
        if drill_count < requested:
            refusals.append({"stage": "row", "site": origin, "reason":
                             f"row holds {drill_count} of {requested} drills"})
            break
        # Exclude this row's footprint from subsequent site surveys. This also
        # excludes overlapping rows; the limit is a bounded search, not proof
        # that every possible layout has been considered.
        search_blocked = search_blocked | frozenset(_plan_tiles(plan))
        avoid = (
            (frozenset(reserved_tiles) - owned_tiles - own_band)
            | protected_tiles
            | frozenset(tuple(tile) for tile in plan.get("reserved_tiles", ()))
            | frozenset(_plan_tiles(plan))
        )
        route = link_route(head, tail, avoid)
        if isinstance(route, str):
            refusals.append({"stage": "link", "site": origin, "link_from": head,
                             "link_to": tail, "reason": route})
            continue
        if protected_tiles and any(
                protected_tiles.intersection(entity_footprint_tiles(a)) for a in route):
            refusals.append({"stage": "link", "site": origin, "link_from": head,
                             "link_to": tail, "reason": "link crosses a protected belt"})
            continue
        plan = deepcopy(plan)
        plan["phases"].append({"name": "second_collector_link", "actions": list(route)})
        plan["second_collector"] = {
            "owned_tail": tail, "collector_head": head, "owned_head": owned.haul_head,
        }
        return origin, drill_count, plan, owned.haul_head, origin[1] + 0.5
    cause = "link_unroutable" if any(r["stage"] == "link" for r in refusals) else "no_second_site"
    from orchestrator.autonomous_builder import _session_lever

    raise unbuildable(
        cause, f"bounded second-collector search exhausted (row limit {SECOND_COLLECTOR_MAX_ROWS}); "
        "overlapping rows and layouts beyond the site survey limit may remain unexplored",
        row_limit=SECOND_COLLECTOR_MAX_ROWS, site_probe_limit=NEW_MINE_MAX_CANDIDATES,
        site_bounds=(lower, upper), requested_drills=requested,
        rows_surveyed=0 if reuse_failure else len(refusals),
        attempts=refusals, last_rejection=refusals[-1],
        **({"recent_survey_reused": True} if reuse_failure else {}),
        # unbounded_post_plastic_extraction: say outright that the bounded search, not the patch, ended.
        **({"search_exhausted": True} if _session_lever("unbounded_post_plastic_extraction") else {}),
    )


def _plan_tiles(plan: dict) -> set[tuple[int, int]]:
    tiles: set[tuple[int, int]] = set()
    for action in actions(plan):
        x, y = action["position"]["x"], action["position"]["y"]
        size = ENTITY_FOOTPRINTS.get(action.get("entity", ""), 1)
        half = size / 2
        tiles.update(
            (tx, ty)
            for tx in range(math.floor(x - half), math.ceil(x + half))
            for ty in range(math.floor(y - half), math.ceil(y + half))
        )
    return tiles


def buildable_batch_prefix(
    client: RconClient, surface: str, ore: str, positions: tuple[Point, ...],
) -> tuple[Point, ...]:
    """Compatibility view of ``buildable_batch_prefix_with_cause``."""
    return buildable_batch_prefix_with_cause(client, surface, ore, positions)[0]


def box_touches_tiles(
    tiles: frozenset[tuple[int, int]], lower: Point, upper: Point,
) -> bool:
    """Whether any integer tile lies inside the half-open box."""
    for x in range(math.floor(lower[0]), math.ceil(upper[0])):
        for y in range(math.floor(lower[1]), math.ceil(upper[1])):
            if (x, y) in tiles:
                return True
    return False


def buildable_batch_prefix_with_cause(
    client: RconClient, surface: str, ore: str, positions: tuple[Point, ...],
) -> tuple[tuple[Point, ...], str | None]:
    """The leading run of reserved columns that can actually be built today.

    A reserved corridor is checked outward from the mine, and the answer stops
    at the first column that is blocked or would put a drill's mining area over
    a foreign ore. The prefix is what matters rather than the clean subset: the
    shared belt is paved three tiles per column and columns sit three apart, so
    a skipped column is a severed belt, and every drill past it feeds nothing.

    Returning a short prefix -- possibly empty -- instead of raising is what
    lets a corridor that has grown into a tree line or a neighbouring patch stop
    being retried identically forever. An empty answer tells the caller this
    corridor is finished and the phase needs a new row somewhere else.
    """
    columns: list[tuple[Point, Point]] = [
        (positions[index], positions[index + 1])
        for index in range(0, len(positions) - 1, 2)
    ]
    if not columns:
        return (), None
    conflicted = {
        centre for centre, _reason in live_base.drill_siting_conflicts(
            client, surface, ore, list(positions),
        )
    }
    buildable: list[Point] = []
    for pair in columns:
        if any(site in conflicted for site in pair):
            return tuple(buildable), "off_patch"
        if any(
            not live_base.area_clear(
                client, surface,
                (site[0] - 1.5, site[1] - 1.5), (site[0] + 1.5, site[1] + 1.5),
            )
            for site in pair
        ):
            return tuple(buildable), "corridor_blocked"
        buildable.extend(pair)
    return tuple(buildable), None


def _buildable_straight_batch_prefix(
    client: RconClient, surface: str, force: str, ore: str,
    positions: tuple[Point, ...], *, belt_y: float, belt_type: str, belt_direction: str,
    protected_tiles: frozenset[tuple[int, int]] = frozenset(),
) -> tuple[tuple[Point, ...], str | None]:
    """Trim the drill prefix at the first incompatible collector footprint.

    A same-tier, same-heading belt reads as reusable collector. ``protected_tiles`` are another
    owner's belts (ops_science_avoid_drill_drop_tiles): a column whose collector, and so its
    drills' drop tiles, lies on one is blocked rather than adopted.
    """
    prefix, stop = buildable_batch_prefix_with_cause(client, surface, ore, positions)
    columns = [shared_belt_column_positions(x, belt_y) for x, _ in prefix[::2]]
    blocked = live_base.blocked_collector_belt_tiles(
        client, surface, force, [tile for column in columns for tile in column],
        belt_type=belt_type, direction=belt_direction,
    )
    for index, column in enumerate(columns):
        if not blocked.isdisjoint(column) or any(
                (math.floor(x), math.floor(y)) in protected_tiles for x, y in column):
            return prefix[:2 * index], "corridor_blocked"
    return prefix, stop


def complete_six_drill_prefix(positions: tuple[Point, ...]) -> tuple[Point, ...]:
    """Keep only complete six-drill modules from a buildable corridor.

    A two- or four-drill tail cannot advance a 6 -> 12 -> 24 capacity phase.
    Building it anyway created the observed 24 -> 26 mine while the refinery
    remained at six furnaces.  The remainder stays reserved for a later full
    module or the planner tries a parallel band.
    """
    complete = len(positions) - (len(positions) % 6)
    return positions[:complete]


def mine_short_of_furnace_appetite(
    recipe: str, drill_count: int, furnace_count: int,
    mining_productivity_bonus: float,
) -> bool:
    """Whether the mine's ore rate cannot feed its furnace module.

    Rate math, not machine parity: multi-ore recipes (ore per product above
    one) can leave a full furnace row half-fed while every machine looks
    healthy (2026-09-03: six stone drills fed three of six furnaces; the
    rest sat recipe-less and no starvation rule fired at 50% fed). 1:1
    recipes keep legacy behavior exactly. Supports only growth decisions --
    it never shrinks a plan.
    """
    if drill_count <= 0 or furnace_count <= 0:
        return False
    spec = LINE_RECIPES[recipe]
    ore_per_plate = spec["amounts"][0] / max(1, spec.get("product_amount", 1))
    if ore_per_plate <= 1:
        return False
    furnace_ore_rate = (
        MACHINE_SPEEDS[spec["machine"]] * spec["amounts"][0] / spec["craft_time"]
    )
    supportable = math.floor(
        drill_count
        * ELECTRIC_DRILL_ITEMS_PER_SECOND
        * (1.0 + max(0.0, mining_productivity_bonus))
        / furnace_ore_rate
    )
    return supportable < furnace_count


def smelter_count_for_drills(
    recipe: str, drill_count: int, mining_productivity_bonus: float,
) -> int:
    """Size furnaces from drill and force rates instead of pairing machines."""
    if drill_count <= 0:
        raise ValueError("drill_count must be positive")
    if not math.isfinite(mining_productivity_bonus) or mining_productivity_bonus < 0:
        raise ValueError("mining_productivity_bonus must be finite and non-negative")
    spec = LINE_RECIPES[recipe]
    # Size on the actual first-input draw, not merely output units. Stone
    # brick consumes two stone per craft, so treating its product rate as the
    # ore rate overbuilds a row (7 furnaces fed by 6 drills at roughly 45%).
    input_amount = spec.get("amounts", [1])[0]
    furnace_input_rate = (
        MACHINE_SPEEDS[spec["machine"]] * input_amount / spec["craft_time"]
    )
    ore_rate = (
        drill_count
        * ELECTRIC_DRILL_ITEMS_PER_SECOND
        * (1.0 + mining_productivity_bonus)
    )
    # Physical ceiling: every current smelt consumes at least as fast as a
    # drill produces, so a D-drill mine can never legitimately feed more than
    # D furnaces. Catalog-learned recipes (e.g. 'landfill') sometimes arrive
    # with optimistic numbers -- without this cap their rounding built 24
    # stone furnaces on a six-drill patch (live run 15).
    # Ceiling tolerates force-productivity gains (~1.5x) while still blocking
    # catalog-spec inflation (the 24-furnace run was a 4x on six drills).
    return max(1, min(math.ceil(ore_rate / furnace_input_rate), drill_count * 2))


def planned_smelter_count_for_drills(
    recipe: str, drill_count: int, mining_productivity_bonus: float,
) -> int:
    """Keep the initial furnace lattice proportional to its mine capacity.

    Rate sizing may ask for one more furnace than a six-furnace module can
    represent.  Rounding seven required furnaces to twelve doubles the
    opening plant before the mine can feed it, so cap the planned count at the
    available drill count and let the blueprint use whole modules.
    """
    required = smelter_count_for_drills(
        recipe, drill_count, mining_productivity_bonus,
    )
    # Metal plate districts grow mine and smelter capacity on the same
    # six-machine phase boundary. Mining-productivity headroom may calculate
    # one extra furnace, but it must not turn a 12-drill phase into an 18- or
    # 24-furnace build. Other recipes keep their measured input-rate sizing.
    supported = (
        max(FURNACES_PER_MODULE, drill_count)
        if recipe in {"iron-plate", "copper-plate"}
        else required
    )
    return max(
        FURNACES_PER_MODULE,
        supported // FURNACES_PER_MODULE * FURNACES_PER_MODULE,
    )


def ore_reservation(
    patch_min: Point,
    patch_max: Point,
    *,
    apron: float = MINING_APRON_TILES,
) -> tuple[Point, Point]:
    """Approximate patch bounds used only to seed external search anchors."""
    reserved = Rect(
        patch_min[0] - 0.5,
        patch_min[1] - 0.5,
        patch_max[0] + 0.5,
        patch_max[1] + 0.5,
    ).expanded(apron)
    return (reserved.min_x, reserved.min_y), (reserved.max_x, reserved.max_y)


def smelter_search_anchors(
    patch_min: Point,
    patch_max: Point,
    footprint: tuple[float, float],
    reference_point: Point,
    ore_output: Point | None = None,
) -> list[Point]:
    """Generate cardinal candidates, surveying the ore interfaces first.

    Starting near the actual collector output avoids wasting the first clear
    area probes at an unrelated edge of a long patch. This ordering does not
    choose the winning refinery site: `plan_local_extraction` evaluates every
    clear candidate by legal flow, total belt cost, and demand proximity.
    Live resource clearance remains authoritative over all of them.
    """
    (min_x, min_y), (max_x, max_y) = ore_reservation(patch_min, patch_max)
    width, height = footprint
    centre_x = (min_x + max_x) / 2
    centre_y = (min_y + max_y) / 2
    anchors = [
        (min_x - width, centre_y - height / 2),
        (max_x, centre_y - height / 2),
        (centre_x - width / 2, min_y - height),
        (centre_x - width / 2, max_y),
    ]
    if ore_output is not None:
        # The four cardinal anchors are edges of the whole PATCH. None of
        # them is where the ore actually leaves, so on a long patch the
        # search began tens of tiles from the belt it was meant to meet.
        # These two put the footprint immediately beyond the reservation,
        # level with the output, on whichever side it sits.
        beside_x = min_x - width if ore_output[0] < centre_x else max_x
        beside_y = min_y - height if ore_output[1] < centre_y else max_y
        anchors.append((beside_x, ore_output[1] - height / 2))
        anchors.append((ore_output[0] - width / 2, beside_y))
    near = ore_output if ore_output is not None else reference_point

    def belt_tiles(point: Point, to: Point) -> float:
        # MANHATTAN, because that is what a belt costs and what the candidate
        # scoring downstream measures. Ranking anchors by straight-line
        # distance disagreed with the thing being minimised, and put a site
        # 16.5 belt-tiles from the ore behind one at 18.0.
        centre = (point[0] + width / 2, point[1] + height / 2)
        return abs(centre[0] - to[0]) + abs(centre[1] - to[1])

    return sorted(
        anchors,
        key=lambda point: (
            belt_tiles(point, near),
            belt_tiles(point, reference_point),
            point[1],
            point[0],
        ),
    )


def _refinery_site_score(
    ore_output: Point,
    demand_point: Point,
    feed: Point,
    output: Point,
    route_tiles: int | None = None,
) -> tuple[float, bool, bool, float, float]:
    """Rank legal refinery interfaces by total belt cost, then demand access.

    ``demand_point`` is where the item is consumed on the live base (see
    ``demand_siting.demand_point``), or the reference point when nothing asks.
    """
    input_tiles = abs(feed[0] - ore_output[0]) + abs(feed[1] - ore_output[1])
    output_tiles = (
        abs(output[0] - demand_point[0])
        + abs(output[1] - demand_point[1])
    )
    mine_to_output = (
        abs(output[0] - ore_output[0])
        + abs(output[1] - ore_output[1])
    )
    target_to_feed = (
        abs(feed[0] - demand_point[0])
        + abs(feed[1] - demand_point[1])
    )
    return (
        (route_tiles or input_tiles) + output_tiles,
        input_tiles > mine_to_output,
        output_tiles > target_to_feed,
        output_tiles,
        input_tiles,
    )


def _smelter_layout_geometry(
    recipe: str, machine_count: int, belt_type: str, inserter_type: str,
    flow_direction: str = "east", vertical_mirror: bool = False,
) -> tuple[Rect, Point, Point]:
    """Reserve the standard envelope, using the installed basic blueprint's ports."""
    del belt_type, inserter_type
    if flow_direction != "east":
        raise ValueError("The approved modular refinery blueprint is eastbound")
    plan = generate_managed_refinery_plan(
        recipe, machine_count, vertical_mirror=vertical_mirror,
    )
    retained = list(actions(plan))
    extents = []
    for action in retained:
        size = ENTITY_FOOTPRINTS.get(action["entity"], 1)
        x, y = action["position"]["x"], action["position"]["y"]
        extents.append((x - size / 2, y - size / 2, x + size / 2, y + size / 2))
    interface = refinery_interfaces(
        machine_count, variant="basic", vertical_mirror=vertical_mirror,
    )
    return (
        Rect(
            min(box[0] for box in extents), min(box[1] for box in extents),
            max(box[2] for box in extents), max(box[3] for box in extents),
        ),
        interface.ore_inputs[0],
        interface.provider,
    )


def _smelter_geometry(
    recipe: str, machine_count: int, belt_type: str, inserter_type: str,
    flow_direction: str = "east",
) -> tuple[Rect, Point]:
    """Compatibility view used by existing footprint callers and tests."""
    bounds, feed, _output = _smelter_layout_geometry(
        recipe, machine_count, belt_type, inserter_type, flow_direction,
    )
    return bounds, feed

def _align_area_anchor(anchor: Point, bounds: Rect) -> Point:
    """Align a bounds corner so translating it yields an integer line origin."""
    return (
        math.floor(anchor[0] - bounds.min_x) + bounds.min_x,
        math.floor(anchor[1] - bounds.min_y) + bounds.min_y,
    )


def _keeps_refinery_clearance(
    minimum: Point, maximum: Point,
    reserved_areas: tuple[tuple[Point, Point], ...],
) -> bool:
    """Keep the next refinery's full growth block out of another's corridor."""
    for reserved_min, reserved_max in reserved_areas:
        horizontally_clear = (
            maximum[0] + REFINERY_SITE_CLEARANCE_TILES <= reserved_min[0]
            or minimum[0] >= reserved_max[0] + REFINERY_SITE_CLEARANCE_TILES
        )
        vertically_clear = (
            maximum[1] + REFINERY_SITE_CLEARANCE_TILES <= reserved_min[1]
            or minimum[1] >= reserved_max[1] + REFINERY_SITE_CLEARANCE_TILES
        )
        if not horizontally_clear and not vertically_clear:
            return False
    return True


def plan_local_extraction(
    client: RconClient,
    surface: str,
    force: str,
    recipe: str,
    reference_point: Point,
    machine_count: int,
    *,
    belt_type: str,
    inserter_type: str,
    reuse_existing: bool = True,
    belt_stock: int = 0,
    excluded_drill_positions: tuple[Point, ...] = (),
    reserved_refinery_areas: tuple[tuple[Point, Point], ...] = (),
    owned_smelter_origin: Point | None = None,
    owned_smelter_vertical_mirror: bool = False,
    defer_pending_owned_refinery: bool = False,
    unbounded_growth: bool = False,
    refinery_reserve_furnaces: int = REFINERY_GENERATION_1_CAPACITIES[-1],
    route_budget: LocalExtractionRouteBudget = DEFAULT_LOCAL_EXTRACTION_ROUTE_BUDGET,
    route_preflight: RoutePreflight | None = None,
    observe: Callable[[str], None] | None = None,
    reserved_tiles: frozenset[tuple[int, int]] = frozenset(),
    siting_exclusions: frozenset[tuple[int, int]] = frozenset(),
    link_route: CollectorLink | None = None,
    protected_tiles: frozenset[tuple[int, int]] = frozenset(),
) -> LocalExtractionPlan:
    """Reconcile mining, then reserve an exact, bounded, off-ore smelter.

    ``route_preflight`` is the live occupancy-aware route planner owned by the
    caller.  When present, every candidate is checked with that planner before
    it can win siting.  Without it, siting deliberately does not pretend that a
    Manhattan distance is a legal belt route; the build-stage preflight remains
    responsible for rejecting the plan before submission.

    When an owned district can neither grow straight nor add a parallel band,
    ``link_route`` lets a second collector on the same patch feed the owned
    collector's tail; ``reserved_tiles`` are recorded plan reservations that
    the second site and its link must avoid. ``siting_exclusions`` protect
    other districts from new mines and the whole refinery growth envelope.
    ``protected_tiles`` are other owners' belts no collector growth may adopt or drop onto.
    """
    if not isinstance(route_budget, LocalExtractionRouteBudget):
        raise TypeError("route_budget must be a LocalExtractionRouteBudget")

    last_route_failure: str | None = None

    def route_cost(source: Point, destination: Point) -> tuple[str | None, int | None]:
        nonlocal last_route_failure
        if route_preflight is None:
            return None, None
        assessment = route_preflight(source, destination, route_budget)
        if not isinstance(assessment, LocalExtractionRouteAssessment):
            raise TypeError(
                "route_preflight must return a LocalExtractionRouteAssessment"
            )
        last_route_failure = route_budget_failure(assessment, route_budget)
        return last_route_failure, assessment.route_tiles

    def surveyed(label: str, operation):
        started = time.monotonic()
        if observe is not None:
            observe(f"SURVEY START: {recipe} {label}")
        result = operation()
        if observe is not None:
            observe(
                f"SURVEY END: {recipe} {label} "
                f"elapsed={time.monotonic() - started:.2f}s"
            )
        return result

    ore = LINE_RECIPES[recipe]["ingredients"][0]
    mines = surveyed(
        "existing_mines",
        lambda: extraction_state.find_resource_mines(
            client, surface, force, ore, reference_point,
            excluded_drill_positions,
            # Foreign protected belts on the collector row are not its tail.
            **({"protected_tiles": protected_tiles} if protected_tiles else {}),
        ),
    )
    # Each collector claims only the corridor this run verified, not ten
    # assumed spare columns; an exhausted one is not re-surveyed.
    mines = extraction_state.apply_growth_limits(client, surface, ore, mines)
    observed = mines[0] if mines else None
    if (
        observed is not None
        and (owned_smelter_origin is None or defer_pending_owned_refinery)
        and extraction_state.pending_plate_smelter(
            client, surface, force, ore, observed.output
        )
    ):
        raise PendingSystemDeferred(
            f"A pending off-ore smelter already exists near {observed.output}; "
            "refusing to submit a duplicate line"
        )
    system_before = surveyed(
        "drill_capacity",
        lambda: extraction_state.resource_drill_count(
            client, surface, force, ore, excluded_drill_positions,
        ),
    )
    phase_target = extraction_capacity.next_drill_phase(
        system_before, unbounded=unbounded_growth,
    )
    if not reuse_existing and phase_target is None:
        raise ValueError(
            f"{ore} extraction is already at the final "
            f"{extraction_capacity.EXTRACTION_DRILL_PHASES[-1]}-drill phase"
        )
    existing = observed if reuse_existing else None
    active = extraction_capacity.expandable_mine(mines) if not reuse_existing else None
    if not reuse_existing:
        pending = next((mine for mine in mines if mine.pending), None)
        if pending is not None:
            raise PendingSystemDeferred(
                f"The {ore} mine at {pending.output} is still constructing; "
                "refusing to submit a duplicate expansion batch"
            )
    survey_mine = active or observed
    survey_near = survey_mine.output if survey_mine is not None else reference_point
    found = surveyed(
        "resource_patch",
        lambda: resource_patches.patch_for_extraction(
            client, surface, ore, survey_near,
            active=survey_mine is not None,
        ),
    )
    if found is None:
        raise ValueError(
            f"No {ore} found within survey radius of {survey_near} -- "
            "cannot mine what isn't on the map"
        )
    nearest_tile, patch_min, patch_max = found.nearest, found.minimum, found.maximum
    productivity = extraction_state.mining_productivity_bonus(client, force)
    mine_origin: Point | None = None
    build_plan: dict | None = None
    expansion_positions: tuple[Point, ...] = ()
    row_drill_count = 0
    expansion_step = -1
    first_column_x: float | None = None
    second_belt_y: float | None = None
    if existing is not None:
        expansion_step = existing.growth_direction if existing.first_column_x is not None else existing.expansion_step
        first_column_x = existing.first_column_x
        row_drill_count = existing.drill_count
        row_state_kwargs = (
            {"first_column_x": existing.first_column_x}
            if existing.first_column_x is not None else {}
        )
        row_state = adjacent_mine_row_state(
            client, surface, (existing.output[0], existing.shared_belt_y),
            row_drill_count, expansion_step, **row_state_kwargs,
        )
        # A partially built row is recoverable: ghosts and powered/service
        # gaps must reach the normal remediation path instead of aborting the
        # run before coverage and power can finish the row. Count only the
        # observed row here; the next expansion pass will re-survey capacity.
        drill_count = row_drill_count * (
            2 if existing.pending or row_state == "complete" else 1
        )
        ore_output = existing.haul_head or existing.output
        if existing.first_column_x is None and expansion_step > 0:
            # East-flow collector: the haul head is the row's east end, not
            # the surveyed west anchor (which only books expansion columns).
            ore_output = (
                existing.output[0] + 4 + 3 * (row_drill_count - 1) + 2,
                existing.shared_belt_y,
            )
    elif mines:
        requested = phase_target - system_before
        requested += requested % 2
        causes: dict[str, str] = {}
        positions: tuple[Point, ...] = ()
        # Grow the first collector whose verified corridor still builds a
        # whole module; an exhausted one records its limit and cause.
        for candidate in [mine for mine in mines if mine.row_capacity > mine.drill_count]:
            belt_direction = (
                "east" if candidate.first_column_x is not None or candidate.expansion_step > 0
                else "west"
            )
            prefix, stop = _buildable_straight_batch_prefix(
                client, surface, force, ore,
                extraction_capacity.phase_batch_positions(candidate, requested),
                belt_y=candidate.shared_belt_y, belt_type=belt_type, belt_direction=belt_direction,
                **({"protected_tiles": protected_tiles} if protected_tiles else {}),
            )
            positions = complete_six_drill_prefix(prefix)
            if positions:
                active = candidate
                break
            causes.setdefault("straight", "arith_prefix" if prefix else (stop or "off_patch"))
            if candidate.first_column_x is not None and candidate.haul_head is not None:
                extraction_state.record_growth_limit(
                    client, surface, ore, candidate.shared_belt_y,
                    candidate.haul_head,
                    min(x for x, _y in prefix) if prefix else candidate.first_column_x,
                    causes["straight"],
                )
        if not positions:
            for mine in mines:
                recorded = extraction_state.growth_limit_cause(client, surface, ore, mine)
                if recorded is not None:
                    causes.setdefault("straight", recorded)
            causes.setdefault("straight", "off_patch")
        if positions:
            drill_xs = sorted({x for x, _y in positions})
            mine_origin = (drill_xs[0] - 1.5, active.shared_belt_y + 3.5)
            build_plan = generate_shared_belt_batch_expansion(
                drill_xs, active.shared_belt_y, belt_type=belt_type,
                belt_direction=belt_direction,
            )
            drill_count = len(positions)
            ore_output = active.haul_head or active.output
            if active.first_column_x is None and active.expansion_step > 0:
                ore_output = (
                    active.output[0] + 4 + 3 * (active.drill_count + len(drill_xs) - 1) + 2,
                    active.shared_belt_y,
                )
            row_drill_count = len(drill_xs)
            expansion_step = active.growth_direction if active.first_column_x is not None else active.expansion_step
            first_column_x = min(drill_xs) if active.first_column_x is not None else None
            expansion_positions = positions
        else:
            # The owned district remains the source of truth when its first
            # collector is full or physically blocked. Survey both bands in
            # the declared district envelope before refusing growth; each
            # still has to pass live ore and occupancy checks.
            parallel_source = extraction_state.apply_growth_limits(
                client, surface, ore, [active or observed],
            )[0]
            selected_parallel: tuple[tuple[Point, ...], dict, float] | None = None
            merge_failures: list[str] = []
            band_orders = extraction_capacity.owned_parallel_band_orders(
                parallel_source, requested, (patch_min[0], patch_min[1]),
                (patch_max[0], patch_max[1]),
            ) if extraction_capacity.parallel_band_merge_reachable(belt_type) else ()
            if session_semantics.integrate_behavior("mirrored_collector_bands"):
                # Operation-session semantics: integrate tries only the single
                # historical nearest band; the mirrored band is a
                # deterministic-loop behaviour.
                band_orders = band_orders[:1]
            for band_order in band_orders:
                candidate_positions = extraction_capacity.parallel_phase_batch_positions(
                    parallel_source, requested, band_order=band_order,
                )
                prefix, stop = buildable_batch_prefix_with_cause(
                    client, surface, ore, candidate_positions,
                )
                candidate_positions = complete_six_drill_prefix(prefix)
                if not candidate_positions:
                    causes["parallel"] = "arith_prefix" if prefix else (stop or "off_patch")
                    continue
                drill_xs = sorted({x for x, _y in candidate_positions})
                parallel_belt_y = parallel_source.shared_belt_y + (
                    band_order * extraction_capacity.PARALLEL_BAND_PITCH
                )
                try:
                    candidate_plan = generate_parallel_mining_row_expansion(
                        drill_xs, parallel_source.shared_belt_y,
                        belt_type=belt_type, parallel_belt_y=parallel_belt_y,
                    )
                except ValueError as error:
                    merge_failures.append(f"band {band_order}: {error}")
                    causes["parallel"] = "merge_reach"
                    continue
                if protected_tiles and any(
                        protected_tiles.intersection(entity_footprint_tiles(a)) for a in actions(candidate_plan)):
                    causes["parallel"] = "corridor_blocked"
                    continue
                selected_parallel = (
                    candidate_positions, candidate_plan, parallel_belt_y,
                )
                break
            if selected_parallel is not None:
                parallel_positions, build_plan, parallel_belt_y = selected_parallel
                drill_xs = sorted({x for x, _y in parallel_positions})
                mine_origin = (drill_xs[0] - 1.5, parallel_belt_y + 3.5)
                drill_count = len(parallel_positions)
                ore_output = parallel_source.haul_head or parallel_source.output
                row_drill_count = len(drill_xs)
                expansion_step = parallel_source.growth_direction
                first_column_x = min(drill_xs)
                expansion_positions = parallel_positions
            else:
                if not extraction_capacity.parallel_band_merge_reachable(belt_type):
                    causes["parallel"] = "merge_reach"
                causes.setdefault("parallel", "off_patch")
                second = surveyed(
                    "second_collector_site",
                    lambda: _second_collector(
                        client, surface, ore, parallel_source, found, requested,
                        belt_type=belt_type, inserter_type=inserter_type,
                        belt_stock=belt_stock, reserved_tiles=reserved_tiles | siting_exclusions | protected_tiles,
                        link_route=link_route, causes=causes, protected_tiles=protected_tiles,
                    ),
                )
                (mine_origin, drill_count, build_plan, ore_output,
                 second_belt_y) = second
                row_drill_count = drill_count // 2
                expansion_step = -1
                first_column_x = mine_origin[0] + 1.5
    else:
        mine_origin, drill_count, build_plan, ore_output = surveyed(
            "new_mine_site",
            lambda: _cached_new_direct_mine(
                client, surface, ore, nearest_tile, patch_min, patch_max,
                machine_count, belt_type, inserter_type, belt_stock,
                blocked_tiles=siting_exclusions,
            ),
        )
        row_drill_count = drill_count // 2
        expansion_step = -1
        first_column_x = mine_origin[0] + 1.5
    if build_plan is not None and "verified_reserve_columns" in build_plan:
        # A fresh row claims exactly the corridor its site survey verified.
        new_belt_y = mine_origin[1] + 0.5
        extraction_state.record_growth_limit(
            client, surface, ore, new_belt_y,
            (first_column_x + 3 * (row_drill_count - 1) + 2, new_belt_y),
            first_column_x - 3 * build_plan["verified_reserve_columns"],
            "off_patch",
        )
    furnace_count = planned_smelter_count_for_drills(
        recipe, drill_count, productivity,
    )
    geometries = {}
    exclusion_bounds = {}
    bootstrap_envelope_furnaces = max(12, furnace_count)
    for vertical_mirror in (False, True):
        current_bounds, feed_offset, output_offset = _smelter_layout_geometry(
            recipe, furnace_count, belt_type, inserter_type, "east",
            vertical_mirror,
        )
        maximum_bounds, _maximum_feed, _maximum_output = _smelter_layout_geometry(
            recipe, refinery_reserve_furnaces, belt_type,
            inserter_type, "east", vertical_mirror,
        )
        rects = [current_bounds, maximum_bounds]
        if siting_exclusions and refinery_reserve_furnaces < bootstrap_envelope_furnaces:
            bootstrap_bounds, _, _ = _smelter_layout_geometry(
                recipe, bootstrap_envelope_furnaces, belt_type,
                inserter_type, "east", vertical_mirror,
            )
            rects.append(bootstrap_bounds)
        geometries[vertical_mirror] = (
            maximum_bounds, feed_offset, output_offset,
        )
        exclusion_bounds[vertical_mirror] = Rect(
            min(rect.min_x for rect in rects),
            min(rect.min_y for rect in rects),
            max(rect.max_x for rect in rects),
            max(rect.max_y for rect in rects),
        )
    default_bounds = geometries[False][0]
    footprint = (
        default_bounds.max_x - default_bounds.min_x,
        default_bounds.max_y - default_bounds.min_y,
    )
    if session_semantics.integrate_behavior("demand_sited_refineries"):
        # Operation-session semantics: integrate sits refineries by the
        # transport bill around the reference point; no live demand read.
        demand = reference_point
    else:
        demand = demand_siting.demand_point(
            client, surface, force, recipe, reference_point,
        )
    smelter_origin = owned_smelter_origin
    smelter_flow_direction = "east"
    smelter_vertical_mirror = owned_smelter_vertical_mirror
    candidates: list[
        tuple[float, bool, bool, float, float, str, bool, Point]
    ] = []
    if smelter_origin is not None:
        owned_bounds, owned_feed_offset, _owned_output = geometries[
            smelter_vertical_mirror
        ]
        owned_min = (
            smelter_origin[0] + owned_bounds.min_x,
            smelter_origin[1] + owned_bounds.min_y,
        )
        owned_max = (
            smelter_origin[0] + owned_bounds.max_x,
            smelter_origin[1] + owned_bounds.max_y,
        )
        if not _keeps_refinery_clearance(
            owned_min, owned_max, reserved_refinery_areas,
        ):
            raise ValueError(
                f"Owned {recipe} refinery at {smelter_origin} conflicts with "
                "another reserved refinery district"
            )
        owned_feed = (
            smelter_origin[0] + owned_feed_offset[0],
            smelter_origin[1] + owned_feed_offset[1],
        )
        owned_route_failure, _ = route_cost(ore_output, owned_feed)
        if owned_route_failure is not None:
            raise ValueError(
                f"Owned {recipe} refinery at {smelter_origin} has no usable "
                f"mine link: {owned_route_failure}"
            )
    anchors = (
        [] if smelter_origin is not None else smelter_search_anchors(
            patch_min, patch_max, footprint, reference_point, ore_output,
        )
    )
    aligned_anchors = {
        (anchor, vertical_mirror): _align_area_anchor(
            anchor, geometries[vertical_mirror][0],
        )
        for anchor in anchors for vertical_mirror in geometries
    }
    clear_areas = surveyed(
        "clear_refinery_sites",
        lambda: live_base.find_clear_areas(
            client, surface, list(dict.fromkeys(aligned_anchors.values())),
            footprint[0], footprint[1], max_radius=60.0,
            avoid_resources=True, resource_clearance=MINING_APRON_TILES,
            **({"reserved_tiles": siting_exclusions} if siting_exclusions else {}),
        ),
    ) if anchors else {}
    for anchor in anchors:
        for vertical_mirror, (bounds, feed_offset, output_offset) in geometries.items():
            oriented_anchor = aligned_anchors[(anchor, vertical_mirror)]
            area_min = clear_areas.get(oriented_anchor)
            if area_min is None:
                continue
            candidate = (
                area_min[0] - bounds.min_x, area_min[1] - bounds.min_y,
            )
            candidate_min = (
                candidate[0] + bounds.min_x,
                candidate[1] + bounds.min_y,
            )
            candidate_max = (
                candidate[0] + bounds.max_x,
                candidate[1] + bounds.max_y,
            )
            if not _keeps_refinery_clearance(
                candidate_min, candidate_max, reserved_refinery_areas,
            ):
                continue
            growth_box = exclusion_bounds[vertical_mirror]
            if siting_exclusions and box_touches_tiles(
                siting_exclusions,
                (candidate[0] + growth_box.min_x, candidate[1] + growth_box.min_y),
                (candidate[0] + growth_box.max_x, candidate[1] + growth_box.max_y),
            ):
                continue
            feed = (
                candidate[0] + feed_offset[0], candidate[1] + feed_offset[1],
            )
            output = (
                candidate[0] + output_offset[0],
                candidate[1] + output_offset[1],
            )
            candidate_route_failure, route_tiles = route_cost(ore_output, feed)
            if candidate_route_failure is not None:
                if observe is not None:
                    observe(
                        f"ROUTE REJECT: {recipe} refinery at {candidate} "
                        f"{candidate_route_failure}"
                    )
                continue
            candidates.append((
                *_refinery_site_score(ore_output, demand, feed, output, route_tiles),
                "east",
                vertical_mirror,
                candidate,
            ))
    if candidates:
        (
            _total, _input_wrong_way, _output_wrong_way, _output, _input,
            smelter_flow_direction, smelter_vertical_mirror, smelter_origin,
        ) = min(candidates)
    if smelter_origin is None:
        route_description = (
            "within the supplied route/action/material budget and legal "
            "occupancy survey"
            if route_preflight is not None else
            "with the later live route preflight"
        )
        raise ValueError(
            f"No off-ore {recipe} site is available {route_description}; "
            f"last route rejection: {last_route_failure or 'no candidate was surveyed'}"
        )
    if observe is not None and session_semantics.uses_main_behavior("demand_sited_refineries"):
        sited_output = (
            smelter_origin[0] + geometries[smelter_vertical_mirror][2][0],
            smelter_origin[1] + geometries[smelter_vertical_mirror][2][1],
        )
        observe(
            f"DEMAND: {recipe} refinery output {sited_output} is "
            f"{demand_siting.consumer_distance(sited_output, demand):.1f} "
            f"tiles from demand {demand}"
            + (f" (demand read failed, used reference point: {demand_siting.last_error})"
               if demand_siting.last_error else "")
        )
    return LocalExtractionPlan(
        ore=ore,
        mine_origin=mine_origin,
        drill_count=drill_count,
        furnace_count=furnace_count,
        mining_productivity_bonus=productivity,
        smelter_origin=smelter_origin,
        ore_output=ore_output,
        build_plan=build_plan,
        expansion_positions=expansion_positions,
        row_drill_count=row_drill_count,
        expansion_step=expansion_step,
        system_drill_count_before=system_before,
        smelter_flow_direction=smelter_flow_direction,
        smelter_vertical_mirror=smelter_vertical_mirror,
        first_column_x=first_column_x,
        shared_belt_y=(
            second_belt_y if second_belt_y is not None
            else (existing or active).shared_belt_y if (existing or active) is not None
            else ore_output[1]
        ),
        system_drill_target=(
            phase_target if not reuse_existing or not mines else system_before
        ),
        smelter_reserved_area=(
            (
                smelter_origin[0] + geometries[smelter_vertical_mirror][0].min_x,
                smelter_origin[1] + geometries[smelter_vertical_mirror][0].min_y,
            ),
            (
                smelter_origin[0] + geometries[smelter_vertical_mirror][0].max_x,
                smelter_origin[1] + geometries[smelter_vertical_mirror][0].max_y,
            ),
        ),
    )
