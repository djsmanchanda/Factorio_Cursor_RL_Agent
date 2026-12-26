# Path: orchestrator/mall_builder.py
# Purpose: Allocate and service dense paired cells in one centralized parts mall.

from __future__ import annotations

import functools
import json
import math
import os
from collections import Counter
from collections.abc import Callable, Mapping
from pathlib import Path

from orchestrator import live_base, resource_patches
from orchestrator.configuration_preconditions import supports_configuration_preconditions, supports_guarded_configuration
from orchestrator.session_config import active_session_config
from orchestrator.construction_stock import FALLBACK_STACK_SIZE
from orchestrator.extraction_transport import planned_footprint_tiles
from orchestrator.game_bridge import GameBridge
from orchestrator.material_reservations import active_material_ledger, plan_material_bill
from orchestrator.stage_services import StuckError, _submit, extend_power
from planners.infrastructure_geometry import footprint_tile_indices
from planners.mall_layout import generate_paired_mall_layout, recipe_group_name, recipe_logistic_section
from planners.plan_validation import ENTITY_FOOTPRINTS
from planners.quad_mall_layout import (
    DENSE_MALL_MODULE_OFFSETS,
    QUAD_MALL_GROUP_MACHINES, QUAD_MALL_MACHINE_OFFSETS,
    QUAD_MALL_PROVIDER_OFFSETS,
    generate_quad_mall_layout,
)
from planners.infrastructure import POLE_SPECS
from planners.infrastructure_geometry import footprint_tile_indices
from planners.plan_validation import (
    ENTITY_FOOTPRINTS, actions, occupied_tile_indices, validate_no_collisions,
)
from planners.recipe_data import ITEM_STACK_SIZES, LINE_RECIPES
from planners.stock_gating import COMPARATORS, chest_gate, stock_gate
from tools.rcon_client import RconClient, RconError

Point = tuple[float, float]
_PACKED_QUAD_SIDES = {"north": ("top", "left"), "south": ("bottom", "right")}
_PACKED_QUAD_PRODUCT_STACKS = 10
_PACKED_QUAD_FREE_STACKS = _PACKED_QUAD_PRODUCT_STACKS + 2  # output already in flight
# Keep two tiles between adjacent machine footprints while removing the old
# five-tile horizontal and four-tile vertical dead space.  The 2x2 substation
# still clears the next row at six tiles; five would overlap the lower-row
# input inserter.
_CELL_PITCH = (11, 6)
_CELL_COLUMNS = 3
_CELL_ROWS = 10
# Lever ``expandable_mall_grid``: bounded overflow rows past the fixed grid's last row.
_OVERFLOW_ROWS = 10
DEMAND_MALL_SLOT_TARGET = 12
_DEMAND_CELL_COUNT = DEMAND_MALL_SLOT_TARGET // 2
# The first dense requester is the centre of the opening staggered pair bank.
# Its shared substation sits between the two seed cells and remains clear of
# the upper/lower expansion modules.
_QUAD_MALL_CENTER_OFFSET = (4.5, 1.5)
_PREFERRED_PAIRS = frozenset({
    frozenset({"electronic-circuit", "copper-cable"}),
    frozenset({"transport-belt", "copper-cable"}),
})
_INCOMPATIBLE_PAIRS = frozenset({
    frozenset({"electronic-circuit", "transport-belt"}),
    # Permanent gear and cable anchors occupy separate seed cells. Their
    # companion halves remain available for the two rotating startup slots.
    frozenset({"iron-gear-wheel", "copper-cable"}),
    # The gear seed's shared substation occupies the right-half service tile;
    # keep transport-belt out of that half and choose the next clear cell.
    frozenset({"iron-gear-wheel", "transport-belt"}),
    frozenset({"copper-cable"}),
})


def require_mall_gate_coverage(client, bridge, surface, force, recipe, positions, emit, *,
                               repair_reserved_tiles=None):
    """A stock gate reads at the assembler, even when both chests are served.

    Configuration-only callers can check coverage but cannot start infrastructure.
    After any repair, yield so the next attempt refreshes ownership and identities.
    """
    from orchestrator.autonomous_builder import ProductionPrerequisiteDeferred
    from orchestrator.construction_coverage import ensure_logistic_coverage

    try:
        networks = live_base.logistic_networks_covering(client, surface, force, positions)
    except (live_base.TelemetryError, RconError, OSError) as error:
        raise ProductionPrerequisiteDeferred(
            f"{recipe} mall assembler coverage could not be verified",
            code="mall_gate_coverage_unknown", state="coverage_wait",
            details={"item": recipe, "positions": positions},
        ) from error
    missing = [p for p, network in zip(positions, networks, strict=True) if network is None]
    if not missing:
        return
    if repair_reserved_tiles is not None:
        ensure_logistic_coverage(client, bridge, surface, force, missing, emit,
                                 reserved_tiles=repair_reserved_tiles)
    raise ProductionPrerequisiteDeferred(
        f"{recipe} stock control waits for logistic coverage at {missing}",
        code="mall_gate_coverage_wait", state="coverage_wait",
        details={"item": recipe, "positions": missing},
    )


def _configure_built_mall_recipes(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    recipe: str, machine_name: str, machine_positions: list[Point],
    stock_gate_target: int | None, emit: Callable[[str], None],
    *, preconditions: Mapping[Point, dict] | None = None,
    phase_name: str | None = None,
    repair_reserved_tiles: set[tuple[int, int]] | None = None,
) -> dict | None:
    """Assign recipes after bots have turned mall ghosts into machines."""
    if stock_gate_target is not None and machine_positions:
        require_mall_gate_coverage(client, bridge, surface, force, recipe, machine_positions, emit,
                                   repair_reserved_tiles=repair_reserved_tiles)
    actions = []
    for x, y in machine_positions:
        action = {
            "action_type": "configure_entity",
            "entity": machine_name,
            "position": {"x": x, "y": y},
            "recipe": recipe,
        }
        if stock_gate_target is not None:
            action["logistic_condition"] = stock_gate(recipe, stock_gate_target)
        if preconditions is not None:
            action["configuration_preconditions"] = preconditions[(x, y)]
        actions.append(action)
    if not actions:
        return
    plan = {
        "surface": surface,
        "force": force,
        "phases": [{
            "name": phase_name or f"mall_recipe_{recipe}",
            "actions": actions,
        }],
    }
    return _submit(client, bridge, surface, plan, f"mall_recipe_{recipe}", emit)


def _clear_stale_side_requests(
    client: RconClient, surface: str, requester_action: dict,
    recipe: str, side: str,
) -> None:
    """Remove old permanent groups for the half being (re)assigned.

    The opposite half shares this chest and is deliberately preserved. A
    prior recipe on the same side is not: leaving its labelled section behind
    is how a two-machine cell accumulated three or more recipe groups.
    """
    if not hasattr(client, "command"):
        return
    position = (
        float(requester_action["position"]["x"]),
        float(requester_action["position"]["y"]),
    )
    desired = recipe_group_name(recipe, side)
    suffix = f":{side}"
    stale = [
        group for group in live_base.requester_logistic_groups(
            client, surface, position,
        )
        if group.startswith("mall:")
        and group.endswith(suffix)
        and group != desired
    ]
    cleared = requester_action.setdefault("clear_logistic_groups", [])
    for group in stale:
        if group not in cleared:
            cleared.append(group)


def compact_mall_project_bill(
    recipe: str, *, stock_target: int = 1,
    stock_gate_target: int | None = None,
    fill_chest: bool = False,
    request_multiplier_override: int | None = None,
    side: str = "left",
    shared_provider: bool = False,
    machine_name: str | None = None,
    include_substation: bool = True,
) -> dict[str, int]:
    """Incremental cell-half bill plus one craft of bootstrap ingredients."""
    spec = LINE_RECIPES[recipe]
    preview = generate_paired_mall_layout(
        recipe, machine_name or spec["machine"], spec["ingredients"], spec["amounts"],
        (0, 0), side, stock_target=stock_target,
        product_amount=spec.get("product_amount", 1),
        craft_time=spec["craft_time"], set_recipe=spec.get("set_recipe", True),
        stock_gate_target=stock_gate_target, fill_chest=fill_chest,
        request_multiplier_override=request_multiplier_override,
        shared_provider=shared_provider,
        include_substation=include_substation,
    )
    bill: Counter[str] = Counter(plan_material_bill(preview))
    if side == "right":
        # The cell's centre requester and substation already belong to its
        # first half. Each half owns a provider, so the right half only reuses
        # the requester and substation.
        bill["requester-chest"] -= 1
        bill["substation"] -= 1
    bill.update(compact_mall_first_craft(recipe))
    return dict(sorted(
        (item, count) for item, count in bill.items() if count > 0
    ))


def compact_mall_first_craft(recipe: str) -> dict[str, int]:
    """The one craft of ingredients a compact cell's bill carries beside its hardware."""
    spec = LINE_RECIPES[recipe]
    first: Counter[str] = Counter()
    for ingredient, amount in zip(spec["ingredients"], spec["amounts"], strict=True):
        first[ingredient] += math.ceil(amount)
    return dict(sorted(first.items()))


def mall_slot_count(
    client: RconClient, surface: str, reference_point: Point,
) -> int:
    """Live or ghosted paired-mall assembler slots already committed."""
    states = _district_state(client, surface, _district_origins(reference_point, surface))
    paired = sum(
        recipe != "-"
        for left, right, _requester in states.values()
        for recipe in (left, right)
    )
    from orchestrator.autonomous_builder import _session_lever

    if not _session_lever("quad_mall_packing"):
        return paired + quad_mall_slot_count(client, surface, reference_point)
    # The first two modules' horizontal positions are already in the paired
    # survey. Count their individual vertical additions, and old standalone
    # quads, once each.
    if not callable(getattr(client, "command", None)):
        return paired
    extra = [
        compact_cell_machine_positions((center, side))[0]
        for center in dense_mall_module_centers(reference_point)[:2] for side in _PACKED_QUAD_SIDES
    ]
    standalone = dense_mall_module_centers(reference_point)[2]
    extra.extend((standalone[0] + dx, standalone[1] + dy) for dx, dy in QUAD_MALL_MACHINE_OFFSETS.values())
    xs, ys = zip(*extra)
    records = live_base.area_entity_records(
        client, surface, "player", (min(xs) - 1, min(ys) - 1), (max(xs) + 1, max(ys) + 1),
    )
    occupied = {tuple(entity["position"]) for entity in records
                if (entity.get("ghost_name") or entity["name"]) in live_base.ASSEMBLER_TIERS}
    return paired + len(occupied.intersection(extra))


def quad_mall_center(reference_point: Point) -> Point:
    """Stable center of the opening four-machine expansion bay."""
    start = (round(reference_point[0]) + 32, round(reference_point[1]) + 32)
    return (
        start[0] + _QUAD_MALL_CENTER_OFFSET[0] + DENSE_MALL_MODULE_OFFSETS[0][0],
        start[1] + _QUAD_MALL_CENTER_OFFSET[1] + DENSE_MALL_MODULE_OFFSETS[0][1],
    )


def quad_support_inserter_type(recipe: str) -> str:
    """Return the required dense vertical transfer tier.

    Every dense vertical transfer is long-handed.  The long-handed recipe is
    seeded through the ordinary paired horizontal cell until one is in stock;
    it is never admitted to the dense bay with a regular-inserter fallback.
    """
    return "long-handed-inserter"


def dense_mall_module_centers(reference_point: Point) -> tuple[Point, ...]:
    """Return the fixed 4, 8, and 12-slot module centres."""
    first = quad_mall_center(reference_point)
    return tuple(
        (first[0] + dx, first[1] + dy)
        for dx, dy in DENSE_MALL_MODULE_OFFSETS
    )


def _quad_mall_state(
    client: RconClient, surface: str, center: Point, *, include_unconfigured: bool = False,
) -> tuple[str, str, str]:
    """Read the two recipe groups and central requester for the quad module."""
    positions = {
        group: [
            (center[0] + QUAD_MALL_MACHINE_OFFSETS[side][0],
             center[1] + QUAD_MALL_MACHINE_OFFSETS[side][1])
            for side in sides
        ]
        for group, sides in QUAD_MALL_GROUP_MACHINES.items()
    }
    if not hasattr(client, "command"):
        return "-", "-", "-"
    literal = ",".join(
        "{" + str(x) + "," + str(y) + "}" for group in ("top", "bottom")
        for x, y in positions[group]
    )
    unconfigured = "(e and '?' or '-')" if include_unconfigured else "'-'"
    lua = (
        "local s=game.surfaces['" + surface + "'];local out={};"
        "for _,p in ipairs({" + literal + "}) do local e=s.find_entities_filtered{position=p,radius=0.4,limit=1}[1];"
        "local ok,r=pcall(function() return e and e.get_recipe() end);"
        "out[#out+1]=(ok and r and r.name or " + unconfigured + ") end;"
        "local c=s.find_entities_filtered{position={" + str(center[0]) + "," + str(center[1]) + "},radius=0.4,limit=1}[1];"
        "out[#out+1]=(c and c.name or '-');rcon.print(table.concat(out,','))"
    )
    raw = live_base.run_silent_command(client, lua).strip().split(",")
    values = (raw + ["-", "-", "-", "-", "-"])[:5]
    # The opening paired seed reuses the quad module's west/east positions.
    # Do not mistake those horizontal machines for a committed top/bottom
    # dense half; only the north/south positions prove quad expansion.
    top = values[0]
    bottom = values[3]
    return top, bottom, values[4]


def quad_mall_slot_count(
    client: RconClient, surface: str, reference_point: Point,
) -> int:
    """Committed assembler count across the reserved 4 -> 12-slot bank."""
    total = 0
    for center in dense_mall_module_centers(reference_point):
        top, bottom, requester = _quad_mall_state(client, surface, center)
        if requester in {"requester-chest", "entity-ghost"}:
            total += (2 if top != "-" else 0) + (2 if bottom != "-" else 0)
    return total


def _record_mall_rejection(rejections, allocation, reason, **details):
    if rejections is not None:
        rejections.append({"position": list(allocation[0]), "group": allocation[1],
                           "reason": reason, **details})


def _mall_allocation_claimed(candidate, claims, rejections):
    positions = set(compact_cell_machine_positions(candidate))
    for allocation, owner in claims:
        if positions.intersection(compact_cell_machine_positions(allocation)):
            _record_mall_rejection(rejections, candidate, "claimed", owner=owner)
            return True
    return False


def preview_quad_mall_allocation(
    client: RconClient, surface: str, recipe: str, reference_point: Point,
    *, required_allocation: tuple[Point, str] | None = None,
    include_unconfigured: bool = False, force: str = "player",
    machine_name: str | None = None,
    claims: tuple = (), rejections: list[dict] | None = None,
) -> tuple[Point, str] | None:
    """Return the next open half, filling the three dense modules in order."""
    for center in dense_mall_module_centers(reference_point):
        if required_allocation is not None and center != required_allocation[0]:
            continue
        top, bottom, requester = _quad_mall_state(
            client, surface, center,
            **({"include_unconfigured": True} if include_unconfigured else {}),
        )
        if requester not in {"requester-chest", "entity-ghost", "-"}:
            _record_mall_rejection(rejections, (center, "top"), "occupied",
                                   observed=[top, bottom, requester])
            continue
        if top == "-":
            group = "top"
        elif bottom == "-" and top != "?":
            group = "bottom"
        else:
            _record_mall_rejection(rejections, (center, "top"), "occupied",
                                   observed=[top, bottom, requester])
            continue
        candidate = (center, group)
        if required_allocation not in (None, candidate):
            continue
        if _mall_allocation_claimed(candidate, claims, rejections):
            continue
        plan = _quad_mall_plan(recipe, reference_point, candidate, machine_name=machine_name)
        _add_quad_support_repairs(client, surface, plan)
        if _mall_footprints_clear(client, surface, force, plan):
            return candidate
        _record_mall_rejection(rejections, candidate, "geometry")
    return None


def quad_mall_project_bill(
    recipe: str, group: str, *, stock_target: int = 1,
    machine_name: str | None = None, inserter_type: str | None = None,
    support_inserter_type: str | None = None,
    include_substation: bool = True,
) -> dict[str, int]:
    """Construction bill for one quad half, including only new shared parts."""
    spec = LINE_RECIPES[recipe]
    plan = generate_quad_mall_layout(
        recipe, machine_name or spec["machine"], spec["ingredients"], spec["amounts"],
        (0.0, 0.0), group, stock_target=stock_target,
        product_amount=spec.get("product_amount", 1), craft_time=spec["craft_time"],
        inserter_type=inserter_type,
        support_inserter_type=support_inserter_type,
        include_substation=include_substation,
    )
    return dict(sorted(
        (item, count) for item, count in Counter(plan_material_bill(plan)).items()
        if count > 0
    ))


def mall_demand_slot_count(
    client: RconClient, surface: str, reference_point: Point,
) -> int:
    """Live or ghosted slots in the post-plastic demand-capacity bank."""
    origins = _cell_origins(reference_point)[-_DEMAND_CELL_COUNT:]
    states = _district_state(client, surface, origins)
    return sum(
        recipe != "-"
        for left, right, _requester in states.values()
        for recipe in (left, right)
    )


def mall_entity_positions(
    client: RconClient, surface: str, force: str, reference_point: Point,
    entity_name: str,
) -> tuple[Point, ...]:
    """Exact, not-already-upgrading entities inside the compact mall district.

    The fixed district keeps its original bounding box; any owned overflow cells
    are queried only by their own exact cell footprints so claiming a distant
    overflow cell never widens the rectangle across unclaimed sites or gaps.
    """
    fixed_origins = _cell_origins(reference_point)
    dense_centers = dense_mall_module_centers(reference_point)
    min_x = min(origin[0] for origin in fixed_origins) - 2
    min_y = min(origin[1] for origin in fixed_origins)
    max_x = max(
        max(origin[0] for origin in fixed_origins) + 12,
        max(center[0] for center in dense_centers) + 8,
    )
    max_y = max(
        max(origin[1] for origin in fixed_origins) + 7,
        max(center[1] for center in dense_centers) + 8,
    )
    overflow = _owned_overflow_origins(reference_point, surface, force)
    if not overflow:
        lua = (
            "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
            "local out={};for _,e in pairs(s.find_entities_filtered{name='" + entity_name
            + "',force=f,area={{" + str(min_x) + "," + str(min_y) + "},{"
            + str(max_x) + "," + str(max_y) + "}}}) do "
            "if not e.to_be_upgraded() then out[#out+1]=e.position.x..':'..e.position.y end end;"
            "table.sort(out);rcon.print(table.concat(out,','))"
        )
    else:
        boxes = [((min_x, min_y), (max_x, max_y))]
        for origin in overflow:
            tiles = _cell_footprint_tiles(origin)
            boxes.append((
                (min(tx for tx, _ty in tiles), min(ty for _tx, ty in tiles)),
                (max(tx for tx, _ty in tiles) + 1, max(ty for _tx, ty in tiles) + 1),
            ))
        boxes_lua = ",".join(
            "{{" + str(low[0]) + "," + str(low[1]) + "},{" + str(high[0]) + "," + str(high[1]) + "}}"
            for low, high in boxes
        )
        lua = (
            "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
            "local boxes={" + boxes_lua + "};local seen={};local out={};"
            "for _,box in ipairs(boxes) do "
            "for _,e in pairs(s.find_entities_filtered{name='" + entity_name
            + "',force=f,area=box}) do "
            "if not e.to_be_upgraded() then "
            "local k=e.position.x..':'..e.position.y;"
            "if not seen[k] then seen[k]=true;out[#out+1]=k end end end end;"
            "table.sort(out);rcon.print(table.concat(out,','))"
        )
    raw = live_base.run_silent_command(client, lua).strip()
    return tuple(
        (float(pair.split(":", 1)[0]), float(pair.split(":", 1)[1]))
        for pair in raw.split(",") if pair
    )


def preview_mall_allocation(
    client: RconClient, surface: str, recipe: str, reference_point: Point, *,
    demand_slot: bool = False,
    required_allocation: tuple[Point, str] | None = None,
    force: str = "player",
    machine_name: str | None = None,
    allow_bank_fallback: bool = False,
    claims: tuple = (), rejections: list[dict] | None = None,
) -> tuple[tuple[int, int], str] | None:
    """Expose the allocator's next stable cell half for exact bill pricing."""
    return _choose_slot(
        client, surface, recipe, reference_point, demand_slot=demand_slot,
        required_allocation=required_allocation, force=force, machine_name=machine_name,
        allow_bank_fallback=allow_bank_fallback, claims=claims, rejections=rejections,
    )


def mall_allocation_completes_pair(
    client: RconClient, surface: str,
    allocation: tuple[tuple[int, int], str] | None,
) -> bool:
    """Whether an allocation fills the open half of an existing cell."""
    if allocation is None:
        return False
    origin, _side = allocation
    state = _district_state(client, surface, [origin]).get(origin)
    if state is None:
        return False
    left, right, requester = state
    return requester == "requester-chest" and (left == "-") != (right == "-")


def mall_slot_is_demand(
    machine_position: Point, reference_point: Point,
) -> bool:
    """Whether a machine occupies the reserved post-plastic demand bank."""
    located = locate_mall_cell(machine_position, reference_point)
    if located is None:
        return False
    origin, _side = located
    return origin in set(_cell_origins(reference_point)[-_DEMAND_CELL_COUNT:])


def mall_slot_uses_shared_provider(
    client: RconClient, surface: str, machine_position: Point,
    reference_point: Point,
) -> bool:
    """Whether this slot belongs to a cell whose two halves share output."""
    from orchestrator.autonomous_builder import _session_lever
    if _session_lever("quad_mall_packing") and packed_quad_partner(
        client, surface, machine_position, reference_point,
    ):
        return True
    located = locate_mall_cell(machine_position, reference_point)
    if located is None:
        return False
    origin, _side = located
    upper = live_base.entity_at(
        client, surface, (origin[0] + 4.5, origin[1] + 0.5),
    )
    lower = live_base.entity_at(
        client, surface, (origin[0] + 4.5, origin[1] + 2.5),
    )
    shared_output = live_base.entity_at(
        client, surface, (origin[0] + 5.5, origin[1] + 0.5),
    )
    return bool(
        upper and upper["name"] == "passive-provider-chest"
        and lower is None
        and shared_output
        and shared_output.get("name", "").endswith("inserter")
    )


def next_shared_provider_retrofit_plan(
    client: RconClient, surface: str, force: str, reference_point: Point,
) -> tuple[str, tuple[int, int], dict] | None:
    """Move one bootstrap right-half output onto its permanent own provider."""
    origins = _cell_origins(reference_point)
    states = _district_state(client, surface, origins)
    for origin in origins:
        _left, right, _requester = states[origin]
        if right not in LINE_RECIPES:
            continue
        machine = _slot_position(origin, "right")
        if not mall_slot_uses_shared_provider(
            client, surface, machine, reference_point,
        ):
            continue
        old_output_position = (origin[0] + 5.5, origin[1] + 0.5)
        old_output = live_base.entity_at(client, surface, old_output_position)
        if old_output is None:
            continue
        spec = LINE_RECIPES[right]
        permanent = generate_paired_mall_layout(
            right, spec["machine"], spec["ingredients"], spec["amounts"],
            origin, "right", stock_target=1,
            product_amount=spec.get("product_amount", 1),
            craft_time=spec["craft_time"],
            set_recipe=spec.get("set_recipe", True),
        )
        actions = permanent["phases"][0]["actions"]
        new_output = next(
            action for action in actions
            if action.get("entity", "").endswith("inserter")
            and action["position"] == {
                "x": origin[0] + 5.5, "y": origin[1] + 2.5,
            }
        )
        new_provider = next(
            action for action in actions
            if action.get("entity") == "passive-provider-chest"
        )
        plan = {
            "surface": surface,
            "force": force,
            "phases": [{
                "name": f"retrofit_shared_mall_{right}",
                "actions": [
                    {
                        "action_type": "remove_entity",
                        "entity": old_output["name"],
                        "position": {
                            "x": old_output_position[0],
                            "y": old_output_position[1],
                        },
                    },
                    new_output,
                    new_provider,
                ],
            }],
        }
        return right, origin, plan
    return None


def _cell_origins(reference_point: Point) -> list[tuple[int, int]]:
    """Stable district with the two staggered seed cells first."""
    start = (round(reference_point[0]) + 32, round(reference_point[1]) + 32)
    seed = [(start[0], start[1]), (start[0] + 6, start[1] + 5)]
    candidates = [
        (start[0] + column * _CELL_PITCH[0], start[1] + row * _CELL_PITCH[1])
        for row in range(_CELL_ROWS + 4) for column in range(_CELL_COLUMNS)
    ]
    def overlaps_seed(origin: tuple[int, int]) -> bool:
        left, top = origin
        right, bottom = left + 12, top + 7
        return any(
            left < sx + 12 and right > sx and top < sy + 7 and bottom > sy
            for sx, sy in seed
        )
    rest = [origin for origin in candidates if origin not in seed and not overlaps_seed(origin)]
    return seed + rest[: 30 - len(seed)]


def _expandable_mall_grid() -> bool:
    """Lever ``expandable_mall_grid`` (lazy: the builder owns the lever registry and imports this module)."""
    from orchestrator.autonomous_builder import _session_lever
    return _session_lever("expandable_mall_grid")


@functools.lru_cache(maxsize=8)
def _overflow_cell_origins(reference_point: Point) -> tuple[tuple[int, int], ...]:
    """Bounded overflow sites past the fixed district: same pitch and columns, row-major.

    Rows run from the fixed grid's last row (its unused columns) through
    ``_OVERFLOW_ROWS`` more.  A site is dropped when its cell body or its own
    substation touches a fixed cell, a fixed or shared substation site, the
    dense bank or an earlier overflow site.
    """
    start = (round(reference_point[0]) + 32, round(reference_point[1]) + 32)
    fixed = _cell_origins(reference_point)
    blocked = set(seed_expansion_reserved_tiles(reference_point))
    blocked |= footprint_tile_indices(seed_shared_substation(reference_point), 2)
    for origin in fixed:
        blocked |= _cell_footprint_tiles(origin) | _cell_substation_tiles(reference_point, origin)
    for site, _cells in shared_substation_sites(reference_point):
        blocked |= footprint_tile_indices(site, 2)
    last_row = max((y - start[1]) // _CELL_PITCH[1] for _x, y in fixed)
    sites: list[tuple[int, int]] = []
    for row in range(last_row, last_row + _OVERFLOW_ROWS + 1):
        for column in range(_CELL_COLUMNS):
            origin = (start[0] + column * _CELL_PITCH[0], start[1] + row * _CELL_PITCH[1])
            tiles = _cell_footprint_tiles(origin) | footprint_tile_indices(cell_substation(reference_point, origin), 2)
            if origin in fixed or tiles & blocked:
                continue
            sites.append(origin)
            blocked |= tiles
    return tuple(sites)


# Overflow cells this run actually placed: one durable record beside the run's material
# ledger, scoped to its episode, surface and force.  Only these owned cells join counts,
# lookup, borrowing, upgrade areas and substation discovery; unclaimed overflow geometry
# stays inside the slot allocator.  Cached per record path; a runtime reset clears it.
_OWNED_OVERFLOW_CACHE: dict[Path, tuple[tuple[int, int], ...]] = {}


def reset_owned_overflow_cells() -> None:
    """Forget cached ownership records; each run re-reads its own from disk."""
    _OWNED_OVERFLOW_CACHE.clear()


def _owned_overflow_ledger(surface: str | None, force: str | None):
    """The active material ledger when it is this scope's, else None."""
    ledger = active_material_ledger()
    if ledger is None or surface not in (None, ledger.surface) or force not in (None, ledger.force):
        return None
    return ledger


def owned_overflow_cells(
    surface: str | None = None, force: str | None = None,
) -> tuple[tuple[int, int], ...]:
    """Overflow cell origins this run placed, in placement order (none without the run's ledger)."""
    ledger = _owned_overflow_ledger(surface, force)
    if ledger is None:
        return ()
    path = ledger.path.with_suffix(".mall-overflow.json")
    if path in _OWNED_OVERFLOW_CACHE:
        return _OWNED_OVERFLOW_CACHE[path]
    if not path.exists():
        return ()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        scope = (payload["version"], payload["episode_id"], payload["surface"], payload["force"])
        cells = tuple((int(x), int(y)) for x, y in payload["cells"])
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise RuntimeError(f"mall overflow record {path} is unreadable; refusing to guess ownership") from error
    if scope != (1, ledger.episode_id, ledger.surface, ledger.force):
        raise RuntimeError(f"mall overflow record {path} belongs to another run scope")
    _OWNED_OVERFLOW_CACHE[path] = cells
    return cells


def _record_owned_overflow_cell(surface: str, force: str, origin: tuple[int, int]) -> None:
    """Persist ownership before an overflow cell places anything; without the run's ledger, refuse."""
    ledger = _owned_overflow_ledger(surface, force)
    if ledger is None:
        raise StuckError(
            f"overflow mall cell {origin} needs this run's material ledger to record ownership",
            code="mall_overflow_ownership_unrecorded", state="planned",
        )
    cells = owned_overflow_cells(surface, force)
    if origin in cells:
        return
    cells = (*cells, (int(origin[0]), int(origin[1])))
    path = ledger.path.with_suffix(".mall-overflow.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps({
        "version": 1, "episode_id": ledger.episode_id, "surface": ledger.surface, "force": ledger.force,
        "cells": [list(cell) for cell in cells],
    }, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)
    _OWNED_OVERFLOW_CACHE[path] = cells


def _owned_overflow_origins(
    reference_point: Point, surface: str | None = None, force: str | None = None,
) -> list[tuple[int, int]]:
    """Overflow sites this run placed, while ``expandable_mall_grid`` is armed (otherwise none)."""
    if not _expandable_mall_grid():
        return []
    candidates = set(_overflow_cell_origins(reference_point))
    return [origin for origin in owned_overflow_cells(surface, force) if origin in candidates]


def _district_origins(
    reference_point: Point, surface: str | None = None, force: str | None = None,
) -> list[tuple[int, int]]:
    """The fixed district, then the overflow cells this run owns."""
    return [*_cell_origins(reference_point), *_owned_overflow_origins(reference_point, surface, force)]


def _reserved_district_tiles(surface: str, force: str, *, include_labs: bool = True) -> set[tuple[int, int]]:
    """Committed bootstrap-district placements and refinery sites the builder holds for this run."""
    from orchestrator import autonomous_builder as ab
    from orchestrator.research_operations import owned_lab_reservation_tiles

    tiles = owned_lab_reservation_tiles(surface, force) if include_labs else set()
    ledger = ab._BOOTSTRAP_DISTRICT_LEDGER
    if ledger is not None and (ledger.surface, ledger.force) == (surface, force):
        for claim in ledger.planned_placement_tiles().values():
            tiles |= set(claim)
    for (reserved_surface, reserved_force, _recipe), (low, high) in ab._REFINERY_SITE_RESERVATIONS.items():
        if (reserved_surface, reserved_force) == (surface, force):
            tiles.update(
                (x, y)
                for x in range(math.floor(low[0]), math.ceil(high[0]))
                for y in range(math.floor(low[1]), math.ceil(high[1]))
            )
    return tiles


def _legal_overflow_origins(
    surface: str, force: str, reference_point: Point,
) -> list[tuple[int, int]]:
    """Overflow sites clear of every reserved district; without this run's ledger (ownership) or a
    readable district reservation, none."""
    if _owned_overflow_ledger(surface, force) is None:
        return []
    try:
        reserved = _reserved_district_tiles(surface, force)
    except Exception:  # noqa: BLE001 -- unknown reservations fail closed
        return []
    return [
        origin for origin in _overflow_cell_origins(reference_point)
        if not (_cell_footprint_tiles(origin)
                | footprint_tile_indices(cell_substation(reference_point, origin), 2)) & reserved
    ]


def seed_shared_substation(reference_point: Point) -> Point:
    """Power anchor shared by the two opening paired cells."""
    start = (round(reference_point[0]) + 32, round(reference_point[1]) + 32)
    return (start[0] + 8.0, start[1] + 4.0)


def _existing_network_generation(
    client, surface: str, force: str, position: Point,
) -> float | None:
    """Generation on the network at `position`; None when unwired or unquerable.

    An unqueryable client (offline harness) degrades to None so the caller
    falls through to the normal `extend_power` survey instead of assuming
    either powered or unpowered.
    """
    try:
        if live_base.pole_network_id(client, surface, position) is None:
            return None
    except Exception:  # noqa: BLE001 -- offline client fakes cannot answer RCON
        return None
    try:
        return live_base.network_generation_kw(client, surface, force, position)
    except Exception:  # noqa: BLE001 -- same harness fallback
        return None


def seed_cell_uses_shared_substation(
    reference_point: Point, origin: tuple[int, int],
) -> bool:
    start = (round(reference_point[0]) + 32, round(reference_point[1]) + 32)
    return origin in {
        (start[0], start[1]), (start[0] + 6, start[1] + 5),
    }


def seed_cell_includes_substation(
    reference_point: Point, origin: tuple[int, int], side: str,
) -> bool:
    """Fund one reserved substation per paired cell, sharing the two seed cells."""
    from orchestrator import session_semantics
    if session_semantics.integrate_behavior("mall_cell_substation_funding"):
        # Operation-session semantics: integrate funds the shared seed
        # substation from the first half only.
        start = (round(reference_point[0]) + 32, round(reference_point[1]) + 32)
        return origin == (start[0], start[1]) and side == "left"
    origins = _cell_origins(reference_point)
    return side == "left" and origin != origins[1]


_SUBSTATION_WIRE_DISTANCE = 18.0


def _reserved_mall_substation_positions(
    reference_point: Point, surface: str | None = None, force: str | None = None,
) -> set[Point]:
    positions = {seed_shared_substation(reference_point)}
    positions.update(
        reserved_substation_position(reference_point, origin)
        for origin in _cell_origins(reference_point)
    )
    positions.update(
        cell_substation(reference_point, origin)
        for origin in _owned_overflow_origins(reference_point, surface, force)
    )
    positions.update(
        (center[0] + 3.5, center[1] + 2.5)
        for center in dense_mall_module_centers(reference_point)
    )
    return positions


def powered_reserved_substation_neighbor(
    client: RconClient, surface: str, force: str,
    reference_point: Point, target: Point,
) -> Point | None:
    """Find a real powered mall substation close enough to auto-wire `target`.

    Mall substations occupy reserved service tiles. Once a neighboring cell is
    powered, Factorio's substation wire range joins the next reserved anchor
    directly; a second pole corridor through the mall is unnecessary. Unknown
    telemetry falls back to the normal power-extension path.
    """
    if not callable(getattr(client, "command", None)):
        return None
    from orchestrator import session_semantics
    if session_semantics.integrate_behavior("reserved_substation_shortcut"):
        # Operation-session semantics: integrate has no reserved-substation
        # shortcut; its coverage path always bridges the substation.
        return None
    candidates = sorted(
        (
            position for position in _reserved_mall_substation_positions(reference_point, surface, force)
            if position != target and _chebyshev(position, target) <= _SUBSTATION_WIRE_DISTANCE
        ),
        key=lambda position: _chebyshev(position, target),
    )
    if not candidates:
        return None
    margin = _SUBSTATION_WIRE_DISTANCE + 2
    records = live_base.area_entity_records(
        client, surface, force,
        (target[0] - margin, target[1] - margin),
        (target[0] + margin, target[1] + margin),
    )
    substations = {
        tuple(record["position"])
        for record in records
        if record.get("name") == "substation"
        and not record.get("is_ghost")
        and record.get("force") == force
    }
    for position in candidates:
        if position not in substations:
            continue
        network = live_base.pole_network_id(client, surface, position)
        if network is None:
            continue
        generation = live_base.network_generation_kw(
            client, surface, force, position,
        )
        if generation is not None and generation > 0:
            return position
    return None


def _stage_mall_substation_power(
    client, bridge, surface, force, reference_point, substation, existing_generation, reserved_tiles, emit,
) -> bool:
    if existing_generation is None or existing_generation <= 0:
        adjacent_power = powered_reserved_substation_neighbor(client, surface, force, reference_point, substation)
        if adjacent_power is None:
            return extend_power(client, bridge, surface, force, substation, emit, reserved_tiles=reserved_tiles)
        emit(
            f"  MALL SUBSTATION LINK: reserved substation at {substation} "
            f"will auto-connect to powered mall anchor {adjacent_power}"
        )
    return True


def seed_expansion_reserved_tiles(reference_point: Point) -> set[tuple[int, int]]:
    """Reserve the whole dense bank before routing power or coverage.

    Reserving only the submitted half let a bridge pole or roboport land in a
    future top/bottom half.  Every module is cheap to describe from the same
    relative geometry, so reserve all three modules up front; this remains
    relative to the mall reference and works on other map seeds.
    """
    spec = LINE_RECIPES["iron-gear-wheel"]
    reserved: set[tuple[int, int]] = set()
    for center in dense_mall_module_centers(reference_point):
        for group in ("top", "bottom"):
            plan = generate_quad_mall_layout(
                "iron-gear-wheel", "assembling-machine-1",
                spec["ingredients"], spec["amounts"], center, group,
                inserter_type="inserter", support_inserter_type="long-handed-inserter",
                include_substation=True, craft_time=spec["craft_time"],
            )
            reserved.update(planned_footprint_tiles(plan))
    return reserved


PLANNED_CELL_SITES = 8  # future paired-cell sites kept clear of power and coverage routing


def _cell_body_plans(origin: tuple[int, int]) -> list[dict]:
    spec = LINE_RECIPES["iron-gear-wheel"]
    return [generate_paired_mall_layout(
        "iron-gear-wheel", spec["machine"], spec["ingredients"], spec["amounts"], origin, side,
        craft_time=spec["craft_time"], set_recipe=False, include_substation=False, shared_provider=False,
    ) for side in ("left", "right")]


@functools.lru_cache(maxsize=8)
def planned_mall_chests(reference_point: Point) -> frozenset[Point]:
    """Potential service points of both halves, independent of recipe choice."""
    offsets = {(a["position"]["x"], a["position"]["y"])
               for plan in _cell_body_plans((0, 0)) for a in actions(plan)
               if a["entity"] in {"requester-chest", "passive-provider-chest"}}
    return frozenset((x + dx, y + dy) for x, y in _cell_origins(reference_point) for dx, dy in offsets)


def _cell_footprint_tiles(origin: tuple[int, int]) -> set[tuple[int, int]]:
    """A paired cell's real footprint: both halves (machines, inserters, chests).

    Generated like the cell itself, so the gaps between cells stay free for the
    poles that power them. Its power comes from a shared substation site.
    """
    tiles: set[tuple[int, int]] = set()
    for plan in _cell_body_plans(origin):
        tiles |= planned_footprint_tiles(plan)
    return tiles


def _cell_powered_boxes(origin: tuple[int, int]) -> list[tuple[float, float, float, float]]:
    """Assemblers and inserters of both halves: what a cell's substation must reach."""
    boxes = []
    for plan in _cell_body_plans(origin):
        for action in plan["phases"][0]["actions"]:
            entity = action["entity"]
            if entity.startswith("assembling-machine") or entity.endswith("inserter"):
                half = ENTITY_FOOTPRINTS.get(entity, 1) / 2
                x, y = action["position"]["x"], action["position"]["y"]
                boxes.append((x - half, y - half, x + half, y + half))
    return boxes


def _substation_reaches(site: Point, boxes: list[tuple[float, float, float, float]]) -> bool:
    reach = POLE_SPECS["substation"]["supply"]
    return all(left < site[0] + reach and right > site[0] - reach
               and top < site[1] + reach and bottom > site[1] - reach
               for left, top, right, bottom in boxes)


@functools.lru_cache(maxsize=8)
def shared_substation_sites(reference_point: Point) -> tuple[tuple[Point, tuple[tuple[int, int], ...]], ...]:
    """Mall power spine: substation sites that each power several cells.

    One substation per cell (user 2026-10-15) wasted its 18x18 supply area. In
    build order, each still-unpowered cell gets the site that also covers the
    most later cells, off every cell body, the seed bank and earlier sites, so
    a site placed now already powers the cells that come after it.
    """
    origins = [o for o in _cell_origins(reference_point)
               if not seed_cell_uses_shared_substation(reference_point, o)]
    blocked = set(seed_expansion_reserved_tiles(reference_point))
    for origin in _cell_origins(reference_point):
        blocked |= _cell_footprint_tiles(origin)
    boxes = {origin: _cell_powered_boxes(origin) for origin in origins}
    covered: set[tuple[int, int]] = set()
    sites = []
    for origin in origins:
        if origin in covered:
            continue
        centre = (origin[0] + 4.5, origin[1] + 1.5)
        best = None
        for dx in range(-10, 20):
            for dy in range(-10, 14):
                site = (float(origin[0] + dx), float(origin[1] + dy))
                if footprint_tile_indices(site, 2) & blocked or not _substation_reaches(site, boxes[origin]):
                    continue
                gain = tuple(o for o in origins if o not in covered and _substation_reaches(site, boxes[o]))
                key = (-len(gain), math.dist(site, centre), site)
                if best is None or key < best[0]:
                    best = (key, site, gain)
        if best is None:
            continue  # No clear site: the cell keeps its own anchor (cell_substation fallback).
        _key, site, gain = best
        sites.append((site, gain))
        covered.update(gain)
        blocked |= footprint_tile_indices(site, 2)
    return tuple(sites)


def cell_substation(reference_point: Point, origin: tuple[int, int]) -> Point:
    """Where the substation powering this cell stands."""
    if seed_cell_uses_shared_substation(reference_point, origin):
        return seed_shared_substation(reference_point)
    for site, cells in shared_substation_sites(reference_point):
        if origin in cells:
            return site
    return (origin[0] + 4.0, origin[1] + 5.0)


def _cell_substation_tiles(reference_point: Point, origin: tuple[int, int]) -> set[tuple[int, int]]:
    if seed_cell_uses_shared_substation(reference_point, origin):
        return set()  # The seed anchor belongs to the seed bank's reservation.
    return footprint_tile_indices(cell_substation(reference_point, origin), 2)


def planned_cell_reserved_tiles(
    reference_point: Point, current: tuple[int, int] | None = None, count: int = PLANNED_CELL_SITES,
) -> set[tuple[int, int]]:
    """Reserve the next ``count`` paired-cell sites after ``current`` before routing power.

    Reserving only the cell being built let its pole chain cross the sites of
    the cells that follow it, so later cells found poles on their land (and a
    failed cell left its bridge there). The district geometry is fixed and
    relative to the mall reference, so the coming sites are cheap to describe.
    """
    origins = _cell_origins(reference_point)
    start = origins.index(current) + 1 if current in origins else 0
    reserved: set[tuple[int, int]] = set()
    for origin in origins[start:start + count]:
        reserved |= _cell_footprint_tiles(origin) | _cell_substation_tiles(reference_point, origin)
    return reserved


def compact_cell_reserved_tiles(
    plan: dict, reference_point: Point, origin: tuple[int, int],
) -> set[tuple[int, int]]:
    """Land kept clear while routing power for one compact-mall half.

    Covers the whole current cell, not only the half being placed: reserving
    just the submitted half let a bridge pole land on the other half's chest
    column (live 2026-10-15: big pole at (58, 35) blocked the provider ghost
    at (58.5, 34.5)). Also covers the next cell sites and, for seed cells, the
    dense expansion bank.
    """
    reserved = (
        planned_footprint_tiles(plan)
        | _cell_footprint_tiles(origin)
        | _cell_substation_tiles(reference_point, origin)
        | planned_cell_reserved_tiles(reference_point, origin)
    )
    if seed_cell_uses_shared_substation(reference_point, origin):
        reserved |= seed_expansion_reserved_tiles(reference_point)
    return reserved


def mall_grid_reserved_tiles(reference_point: Point) -> set[tuple[int, int]]:
    """Every tile the fixed mall grid reserves, built or not.

    Coverage and power must dodge ALL planned slot, dense-bank and shared
    substation footprints -- not just the entities that happen to exist -- so a
    roboport or pole chain cannot land on a slot the mall will fill later. The
    district geometry is fixed and relative to the mall reference, so the whole
    reservation is cheap to describe on any map seed.
    """
    from orchestrator import session_semantics
    if session_semantics.integrate_behavior("mall_grid_reserved_tiles"):
        from orchestrator.autonomous_builder import _session_lever
        if _session_lever("quad_mall_packing"):
            return set().union(*(
                planned_footprint_tiles(_packed_quad_hardware("iron-gear-wheel", (center, side),
                                                             "assembling-machine-1"))
                for center in dense_mall_module_centers(reference_point)[:2] for side in _PACKED_QUAD_SIDES
            ))
        return set()
    reserved = set(seed_expansion_reserved_tiles(reference_point))
    reserved |= footprint_tile_indices(seed_shared_substation(reference_point), 2)
    for origin in _cell_origins(reference_point):
        reserved |= _cell_footprint_tiles(origin)
    return reserved


def reserved_substation_position(
    reference_point: Point, origin: tuple[int, int],
) -> Point:
    """The cell's reserved local bank service point, outside every planned slot.

    The substation sits in the inter-row service gap, below the slot's band of
    machines, inserters and chests, so it is a fixed local anchor the cell's
    machines sit inside rather than a tile a later slot or pole chain crosses.
    The two opening seed cells share the one between them.
    """
    if seed_cell_uses_shared_substation(reference_point, origin):
        return seed_shared_substation(reference_point)
    return (origin[0] + 4.0, origin[1] + 5.0)


_MALL_SLOT_SERVICE_RANGE = 9.0  # substation supply area radius


def mall_cell_footprint_conflicts(
    client: RconClient, surface: str, plan: dict,
) -> tuple[tuple[int, int], ...]:
    """Planned tiles a live foreign entity already occupies.

    The executor only rejects an entity whose CENTRE matches, so a 1x1 pole
    sitting under a 2x2 substation, or a stray chest on an inserter tile, slips
    through and the cell silently fails to build (live 2026-10-09: a ghost chest
    over a pole cost ~301 s). Only exact planned entities at their exact planned
    positions are allowed; another chest or inserter elsewhere in the footprint
    remains a real collision. Unknown surveys fail closed as a typed wait.
    """
    from orchestrator.autonomous_builder import ProductionPrerequisiteDeferred

    def unavailable(reason: str) -> ProductionPrerequisiteDeferred:
        return ProductionPrerequisiteDeferred(
            f"mall footprint survey unavailable for {surface}: {reason}; "
            "parking this slot until it can be checked",
            code="mall_slot_survey_unavailable",
            classification="intended_difficulty",
            state="planned",
            details={"surface": surface, "reason": reason},
        )

    if client is None or not callable(getattr(client, "command", None)):
        raise unavailable("RCON client is unavailable")
    planned = planned_footprint_tiles(plan)
    if not planned:
        return ()
    planned_entities = {
        (action["entity"], float(action["position"]["x"]), float(action["position"]["y"]))
        for phase in plan["phases"] for action in phase["actions"]
        if action.get("action_type") in {"place_entity", "place_ghost", "remove_entity"}
        and action.get("entity") and action.get("position")
    }
    xs = [x for x, _ in planned]
    ys = [y for _, y in planned]
    minimum = (float(min(xs)), float(min(ys)))
    maximum = (float(max(xs) + 1), float(max(ys) + 1))
    try:
        owners = live_base.occupied_tile_owner_records(
            client, surface, minimum, maximum,
        )
        records = live_base.area_entity_records(
            client, surface, plan.get("force", "player"), minimum, maximum,
        )
        water = live_base.water_tiles(client, surface, minimum, maximum)
    except Exception as error:
        # A failed or malformed observation is not evidence that the slot is
        # clear. Keep the retry typed so the controller can revisit it later.
        raise unavailable(f"{type(error).__name__}: {error}") from error

    allowed_owner_centres: set[tuple[str, float, float]] = set()
    foreign_entity_tiles: set[tuple[int, int]] = set()
    for record in records:
        position = record["position"]
        actual_name = (
            record["ghost_name"] if record.get("is_ghost") else record["name"]
        )
        identity = (str(actual_name), float(position[0]), float(position[1]))
        if record.get("force") == plan.get("force", "player") and identity in planned_entities:
            allowed_owner_centres.add((
                str(record["name"]), float(position[0]), float(position[1]),
            ))
            if record.get("is_ghost"):
                allowed_owner_centres.add((
                    "entity-ghost", float(position[0]), float(position[1]),
                ))
            continue
        if (
            record.get("force") == "neutral"
            and record.get("type") in {"tree", "simple-entity"}
        ):
            continue
        footprint_name = str(actual_name)
        size = ENTITY_FOOTPRINTS.get(footprint_name, 1)
        foreign_entity_tiles.update(
            footprint_tile_indices(
                (float(position[0]), float(position[1])), size,
            )
        )

    foreign_owner_tiles = {tile for tile, owner in owners if owner not in allowed_owner_centres}
    conflicts = (foreign_owner_tiles | foreign_entity_tiles | set(water)) & planned
    return tuple(sorted(conflicts))


def assert_mall_cell_footprint_free(
    client: RconClient, surface: str, plan: dict, recipe: str,
    origin: tuple[int, int], side: str,
) -> None:
    """Fail clearly when a chosen slot is genuinely occupied."""
    from orchestrator import session_semantics
    if session_semantics.integrate_behavior("mall_cell_footprint_legality"):
        # Operation-session semantics: integrate places the cell and lets the
        # executor's exact-position identity decide; no footprint survey.
        return
    conflicts = mall_cell_footprint_conflicts(client, surface, plan)
    if conflicts:
        raise StuckError(
            f"compact mall cell for {recipe} at {origin} ({side}) is already "
            f"occupied by foreign infrastructure: {list(conflicts[:4])}",
            code="mall_slot_occupied",
            state="failed",
            details={
                "recipe": recipe,
                "origin": [origin[0], origin[1]],
                "side": side,
                "tiles": [list(tile) for tile in conflicts[:16]],
            },
        )


def _bank_anchor(reference_point: Point) -> Point:
    """The opening mall bank's fixed centre: the adjacency reference for slots."""
    return quad_mall_center(reference_point)


def _chebyshev(left: Point, right: Point) -> float:
    return max(abs(left[0] - right[0]), abs(left[1] - right[1]))


def _rank_empty_origins(
    candidates: list[tuple[int, int]], committed: list[tuple[int, int]],
    reference_point: Point,
) -> list[tuple[int, int]]:
    """Order empty cell sites nearest the existing bank first.

    A committed bank makes the next available site the one adjacent to it, so a
    new cell lands beside the mall instead of at a distant reserved site that
    then needs its own coverage and a long pole corridor (live 2026-10-10: the
    long-handed-inserter cell was assigned to the far (46,49) site). With
    nothing committed yet the fixed origin order is kept, so the seed cells stay
    first.
    """
    if not committed:
        return list(candidates)
    anchor = _bank_anchor(reference_point)

    def key(origin: tuple[int, int]) -> tuple[float, float, int, int]:
        return (
            min(_chebyshev(origin, other) for other in committed),
            _chebyshev(origin, anchor),
            origin[0],
            origin[1],
        )

    return sorted(candidates, key=key)


def _slot_position(origin: tuple[int, int], side: str) -> Point:
    return (origin[0] + (1.5 if side == "left" else 7.5), origin[1] + 1.5)


def compact_cell_machine_positions(allocation: tuple[Point, str]) -> tuple[Point, ...]:
    position, group = allocation
    if group in _PACKED_QUAD_SIDES:
        dx, dy = QUAD_MALL_MACHINE_OFFSETS[group]
        return ((position[0] + dx, position[1] + dy),)
    if group in QUAD_MALL_GROUP_MACHINES:
        x, y = position
        return tuple((x + dx, y + dy) for dx, dy in (
            QUAD_MALL_MACHINE_OFFSETS[side] for side in QUAD_MALL_GROUP_MACHINES[group]
        ))
    return (_slot_position(position, group),)


def packed_quad_chest_cap(recipe: str) -> int:
    """Give each product its own ten-stack budget in the 48-slot provider."""
    return min(1000, _PACKED_QUAD_PRODUCT_STACKS * ITEM_STACK_SIZES.get(recipe, FALLBACK_STACK_SIZE))


def packed_quad_provider(allocation: tuple[Point, str]) -> Point:
    center, side = allocation
    dx, dy = QUAD_MALL_PROVIDER_OFFSETS[_PACKED_QUAD_SIDES[side][0]]
    return (center[0] + dx, center[1] + dy)


def packed_quad_allocation(machine_position: Point, reference_point: Point) -> tuple[Point, str] | None:
    for center in dense_mall_module_centers(reference_point)[:2]:
        for side in _PACKED_QUAD_SIDES:
            allocation = (center, side)
            if compact_cell_machine_positions(allocation) == (machine_position,):
                return allocation
    return None


def owned_packed_quad_allocation(client, surface, recipe, machine_position, reference_point):
    allocation = packed_quad_allocation(machine_position, reference_point)
    if allocation is None:
        return None
    center, side = allocation
    if recipe_group_name(recipe, side) in live_base.requester_logistic_groups(client, surface, center):
        return allocation
    return None


def packed_quad_partner(
    client: RconClient, surface: str, machine_position: Point, reference_point: Point,
) -> bool:
    """Protect a seed horizontal provider when a vertical transfer uses it."""
    for origin in _cell_origins(reference_point)[:2]:
        for vertical, (_group, horizontal) in _PACKED_QUAD_SIDES.items():
            if _slot_position(origin, horizontal) == machine_position:
                point = (origin[0] + 4.5, origin[1] + 1.5 + (-3 if vertical == "north" else 3))
                entity = live_base.entity_at(client, surface, point)
                return bool(entity and (entity.get("ghost_name") or entity["name"]) == "long-handed-inserter")
    return False


def _packed_quad_hardware(recipe: str, allocation: tuple[Point, str], machine: str) -> dict:
    center, side = allocation
    spec = LINE_RECIPES[recipe]
    plan = generate_quad_mall_layout(
        recipe, machine, spec["ingredients"], spec["amounts"], center,
        _PACKED_QUAD_SIDES[side][0], craft_time=spec["craft_time"],
        product_amount=spec.get("product_amount", 1), set_recipe=False, vertical_only=True,
    )
    phase = plan["phases"][0]
    phase["name"] = f"packed_quad_mall_{recipe}_{side}"
    for action in phase["actions"]:
        action["action_type"] = "place_ghost"
    return plan


def packed_quad_project_bill(recipe: str, allocation: tuple[Point, str], machine: str) -> dict[str, int]:
    bill = Counter(plan_material_bill(_packed_quad_hardware(recipe, allocation, machine)))
    bill.update(compact_mall_first_craft(recipe))
    return dict(sorted(bill.items()))


def _packed_quad_host(client, surface, force, allocation, *, installed_machine=None) -> dict | None:
    """Read the built horizontal transfer, request ownership and physical provider stock."""
    center, side = allocation
    _, horizontal = _PACKED_QUAD_SIDES[side]
    x, y = center
    dx = -1 if horizontal == "left" else 1
    p = packed_quad_provider(allocation)
    sign = -1 if side == "north" else 1
    targets = json.dumps([center, p, (x + dx * 3, y), (x + dx, y), (x + dx, p[1]),
                          (x, y + 5 * sign), (x, y + 2 * sign), (x, y + 3 * sign)])
    vertical = (
        "local v,vi,vo=at(6),at(7),at(8);"
        f"if not (v and v.name=={json.dumps(installed_machine)} and not v.get_recipe() "
        "and vi and vi.name=='long-handed-inserter' and vi.pickup_target==c and vi.drop_target==v "
        "and vo and vo.name=='long-handed-inserter' and vo.pickup_target==v and vo.drop_target==p) "
        "then rcon.print('{}');return end;"
        if installed_machine is not None else ""
    )
    guard_snapshot = (
        "local function snapshot(e) "
        "local b=e.get_control_behavior();local circuit=false;local gate=false;"
        "if b then circuit=b.circuit_enable_disable;"
        "if b.connect_to_logistic_network==true then "
        "local c=b.logistic_condition;c=c and (c.condition or c);local sig=c and c.first_signal;"
        "if not sig or (sig.type and sig.type~='item') or (sig.quality and sig.quality~='normal') "
        "or c.second_signal then return nil end;"
        "gate={signal=sig.name,comparator=c.comparator,constant=c.constant};"
        "elseif b.connect_to_logistic_network~=false then return nil end end;"
        "return {unit_number=e.unit_number,circuit_enabled=circuit,logistic_condition=gate} end;"
        "out.standing=snapshot(m);out.vertical=snapshot(v);"
        "out.requester_unit=c.unit_number;out.provider_unit=p.unit_number;"
        if installed_machine is not None else ""
    )
    lua = (
        f"local s=game.surfaces[{json.dumps(surface)}];local f=game.forces[{json.dumps(force)}];"
        f"local points=helpers.json_to_table([=[{targets}]=]);"
        "local function at(i) for _,e in pairs(s.find_entities_filtered{"
        "position=points[i],radius=0.01,force=f}) do "
        "if e.type~='entity-ghost' and e.type~='logistic-robot' and e.type~='construction-robot' "
        "and not e.to_be_deconstructed() then return e end end end;"
        "local c,p,m,i,o=at(1),at(2),at(3),at(4),at(5);local out={};"
        "if c and c.name=='requester-chest' and p and p.name=='passive-provider-chest' "
        "and m and m.type=='assembling-machine' and i and i.type=='inserter' "
        "and o and o.type=='inserter' and i.pickup_target==c and i.drop_target==m "
        "and o.pickup_target==m and o.drop_target==p then "
        + vertical +
        "local r=m.get_recipe();if r then "
        "local inv=p.get_inventory(defines.inventory.chest);"
        "out={recipe=r.name,machine=m.name,position={m.position.x,m.position.y},"
        "groups={},contents={},free=inv.count_empty_stacks()};local sections=c.get_logistic_sections();"
        "if sections then for _,section in pairs(sections.sections) do "
        "if section.valid and section.group and section.group~='' then "
        "out.groups[#out.groups+1]=section.group end end end;"
        "for _,item in pairs(inv.get_contents()) do "
        "out.contents[item.name]=(out.contents[item.name] or 0)+item.count end;"
        + guard_snapshot +
        "end end;"
        "rcon.print(helpers.table_to_json(out))"
    )
    try:
        host = json.loads(live_base.run_silent_command(client, lua))
    except (ValueError, RconError):
        return None
    if not isinstance(host, dict):
        return None
    groups = host.get("groups")
    contents = host.get("contents") or {}
    if (isinstance(host.get("recipe"), str) and host["recipe"] in LINE_RECIPES
            and host.get("machine") in live_base.ASSEMBLER_TIERS
            and isinstance(groups, list) and all(isinstance(group, str) for group in groups)
            and isinstance(contents, dict) and all(type(n) is int and n > 0 for n in contents.values())
            and type(host.get("free")) is int and host["free"] >= _PACKED_QUAD_FREE_STACKS
            and host.get("position") == [x + dx * 3, y]
            and recipe_group_name(host["recipe"], horizontal) in groups
            and not any(group.startswith("mall-bootstrap:") for group in groups)):
        return {**host, "contents": contents}
    return None


def preview_packed_quad_allocation(
    client: RconClient, surface: str, force: str, recipe: str, reference_point: Point,
    machine: str, *, required_allocation: tuple[Point, str] | None = None,
    claims: tuple = (), rejections: list[dict] | None = None,
) -> tuple[Point, str] | None:
    """Prefer additive, legal expansions of the two seed requesters."""
    if not supports_guarded_configuration(client, "container_configuration_preconditions"):
        return None
    ledger = active_material_ledger()
    for center in dense_mall_module_centers(reference_point)[:2]:
        for side in _PACKED_QUAD_SIDES:
            candidate = (center, side)
            if required_allocation not in (None, candidate):
                continue
            if _mall_allocation_claimed(candidate, claims, rejections):
                continue
            if ledger is not None and any(
                ledger.project_is_active(project.project_id) and project.target_item != recipe
                and project.compact_cell is not None and project.compact_cell.allocation == candidate
                for project in ledger.projects.values()
            ):
                _record_mall_rejection(rejections, candidate, "claimed")
                continue
            plan = _packed_quad_hardware(recipe, candidate, machine)
            if any(live_base.entity_at(
                client, surface, (action["position"]["x"], action["position"]["y"]),
            ) is not None for action in actions(plan)):
                _record_mall_rejection(rejections, candidate, "occupied")
                continue
            if not _mall_footprints_clear(client, surface, force, plan):
                _record_mall_rejection(rejections, candidate, "geometry")
                continue
            tiles = planned_footprint_tiles(plan)
            xs, ys = zip(*tiles)
            if resource_patches.box_has_reserved_patch(
                client, surface, (min(xs), min(ys)), (max(xs) + 1, max(ys) + 1),
            ):
                _record_mall_rejection(rejections, candidate, "geometry")
                continue
            host = _packed_quad_host(client, surface, force, candidate)
            if (host is not None and host["recipe"] != recipe
                    and set(host["contents"]) <= {host["recipe"]}
                    and host["contents"].get(host["recipe"], 0) <= packed_quad_chest_cap(host["recipe"])
                    and not any(group.endswith(f":{side}") for group in host["groups"])):
                return candidate
            _record_mall_rejection(rejections, candidate, "ineligible_host")
    return None


def _configure_packed_quad(
    client, bridge, surface, force, recipe, allocation, machine, stock_gate_target,
    request_multiplier_override, emit,
) -> bool:
    """Configure only built transfers and both producers on the same provider."""
    host = _packed_quad_host(client, surface, force, allocation, installed_machine=machine)
    if host is None or host["recipe"] == recipe or set(host["contents"]) - {host["recipe"]}:
        return False
    if not all(type(host.get(name)) is int and host[name] > 0 for name in ("requester_unit", "provider_unit")):
        return False
    for name in ("standing", "vertical"):
        observed = host.get(name)
        if (not isinstance(observed, dict) or type(observed.get("unit_number")) is not int
                or observed["unit_number"] < 1 or type(observed.get("circuit_enabled")) is not bool):
            return False
        gate = observed.get("logistic_condition")
        if gate is not False and (not isinstance(gate, dict) or not gate.get("signal")
                                  or gate.get("comparator") not in COMPARATORS
                                  or type(gate.get("constant")) is not int):
            return False
    center, side = allocation
    provider = packed_quad_provider(allocation)
    (position,) = compact_cell_machine_positions(allocation)
    point = lambda xy: dict(zip(("x", "y"), xy))
    spec = LINE_RECIPES[recipe]
    section = recipe_logistic_section(
        recipe, spec["ingredients"], spec["amounts"], machine=machine,
        craft_time=spec["craft_time"], consumer=side, multiplier_override=request_multiplier_override,
    )
    if any(group.endswith(f":{side}") and group != section["group"] for group in host["groups"]):
        return False
    requester_guard = {"entity": "requester-chest", "position": point(center),
                       "unit_number": host["requester_unit"], "groups": sorted(host["groups"])}
    provider_guard = {"position": point(provider), "unit_number": host["provider_unit"]}
    vertical_action = {
        "action_type": "configure_entity", "entity": machine, "position": point(position),
        "recipe": recipe, "chest_gate": chest_gate(recipe, provider, packed_quad_chest_cap(recipe)),
        "configuration_preconditions": {**host["vertical"], "recipe": "",
                                        "requester": requester_guard, "provider": provider_guard},
    }
    if stock_gate_target is not None:
        vertical_action["logistic_condition"] = stock_gate(recipe, stock_gate_target)
    phase = f"packed_quad_mall_configure_{recipe}_{side}"
    plan = {"surface": surface, "force": force, "phases": [{"name": phase, "actions": [
        {"action_type": "configure_entity", "entity": host["machine"], "position": point(host["position"]),
         "chest_gate": chest_gate(host["recipe"], provider, packed_quad_chest_cap(host["recipe"])),
         "configuration_preconditions": {**host["standing"], "recipe": host["recipe"],
                                         "requester": requester_guard, "provider": provider_guard}},
        {"action_type": "configure_entity", "entity": "passive-provider-chest", "position": point(provider),
         "clear_inventory_limit": True, "configuration_preconditions": {"unit_number": host["provider_unit"]}},
        vertical_action,
        # Both assembler guards describe the pre-write requester sections.
        {"action_type": "configure_entity", "entity": "requester-chest", "position": point(center),
         "logistic_sections": [section], "configuration_preconditions": {"unit_number": host["requester_unit"]}},
    ]}]}
    try:
        _submit(client, bridge, surface, plan, phase, emit)
    except StuckError as error:
        blockers = (error.details or {}).get("blockers", ())
        if blockers and all(str(blocker.get("reason", "")).startswith(
            "configuration_precondition_failed:"
        ) for blocker in blockers):
            return False
        raise
    emit(f"  QUAD MALL PACKED (ops_quad_mall_packing): {recipe} at {position} "
         f"shares requester {center} and provider {provider} with {host['recipe']}")
    return True


def build_packed_quad_stage(
    client, bridge, surface, force, recipe, ingredient_sources, reference_point, bring_stage_up, emit,
    *, allocation, machine, stock_gate_target, request_multiplier_override, reservation_owner,
    resuming=False,
) -> Point:
    """Place the three funded ghosts, then configure the live shared cell."""
    center, _side = allocation
    plan = _packed_quad_hardware(recipe, allocation, machine)
    plan["surface"], plan["force"] = surface, force
    if resuming:
        if (not supports_guarded_configuration(client, "container_configuration_preconditions")
                or _packed_quad_host(client, surface, force, allocation) is None
                or not _mall_footprints_clear(client, surface, force, plan)):
            _defer_compact_allocation(recipe, allocation)
        status = live_base.plan_construction_status(client, surface, force, plan)
        if status["unplaced"]:
            _submit(client, bridge, surface, plan, plan["phases"][0]["name"], emit,
                    reservation_owner=reservation_owner, require_funded=True)
    else:
        if preview_packed_quad_allocation(client, surface, force, recipe, reference_point, machine,
                                         required_allocation=allocation) is None:
            _defer_compact_allocation(recipe, allocation)
        _submit(client, bridge, surface, plan, plan["phases"][0]["name"], emit,
                reservation_owner=reservation_owner, require_funded=True)
    (position,) = compact_cell_machine_positions(allocation)
    provider = packed_quad_provider(allocation)
    area = ((position[0] - 2, min(position[1], provider[1]) - 2),
            (position[0] + 2, max(position[1], provider[1]) + 2))
    bring_stage_up(client, bridge, surface, force, plan["phases"][0]["name"],
                   center, area, seed_shared_substation(reference_point), [position], emit,
                   logistic_chest_positions=[*ingredient_sources.values(), center, provider],
                   reserved_tiles=mall_grid_reserved_tiles(reference_point))
    if stock_gate_target is not None:
        require_mall_gate_coverage(client, bridge, surface, force, recipe, [position], emit,
                                   repair_reserved_tiles=mall_grid_reserved_tiles(reference_point))
    if not _configure_packed_quad(client, bridge, surface, force, recipe, allocation, machine,
                                  stock_gate_target, request_multiplier_override, emit):
        _defer_compact_allocation(recipe, allocation)
    return provider


def _related(existing_recipe: str | None, recipe: str) -> bool:
    if not existing_recipe or existing_recipe not in LINE_RECIPES:
        return False
    return (
        existing_recipe in LINE_RECIPES[recipe]["ingredients"]
        or recipe in LINE_RECIPES[existing_recipe]["ingredients"]
    )


def _preferred_pair(existing_recipe: str | None, recipe: str) -> bool:
    return frozenset({existing_recipe, recipe}) in _PREFERRED_PAIRS


def _incompatible_pair(existing_recipe: str | None, recipe: str) -> bool:
    return frozenset({existing_recipe, recipe}) in _INCOMPATIBLE_PAIRS

def _district_state(
    client: RconClient, surface: str, origins: list[tuple[int, int]],
) -> dict[tuple[int, int], tuple[str, str, str]]:
    """Read every mall slot and central requester in one deterministic query."""
    literal = ",".join("{" + str(x) + "," + str(y) + "}" for x, y in origins)
    lua = (
        "local s=game.surfaces['" + surface + "'];local out={};"
        "local function at(x,y) return s.find_entities_filtered{position={x,y},radius=0.4,limit=1}[1] end;"
        "local function state(e) if not e then return '-' end;local ok,r=pcall(function() return e.get_recipe() end);"
        "return ok and r and r.name or '?' end;local function name(e) if not e then return '-' end;"
        "return e.type=='entity-ghost' and e.ghost_name or e.name end;"
        "for i,o in ipairs({" + literal + "}) do local x,y=o[1],o[2];"
        "out[#out+1]=i..','..state(at(x+1.5,y+1.5))..','..state(at(x+7.5,y+1.5))"
        "..','..name(at(x+4.5,y+1.5)) end;rcon.print(table.concat(out,';'))"
    )
    raw = live_base.run_silent_command(client, lua).strip()
    state = {}
    for record in raw.split(";"):
        if record:
            index, left, right, requester = record.split(",", 3)
            state[origins[int(index) - 1]] = (left, right, requester)
    return state


def _side_clear(
    client: RconClient, surface: str, origin: tuple[int, int], side: str,
) -> bool:
    ox, oy = origin
    if side == "left":
        machine_min, machine_max = (ox, oy), (ox + 3, oy + 3)
        points = [(ox + 3.5, oy + 1.5), (ox + 3.5, oy + 0.5), (ox + 4.5, oy + 0.5)]
        land_min, land_max = (ox, oy), (ox + 4, oy + 3)
    else:
        machine_min, machine_max = (ox + 6, oy), (ox + 9, oy + 3)
        points = [(ox + 5.5, oy + 1.5), (ox + 5.5, oy + 2.5), (ox + 4.5, oy + 2.5)]
        land_min, land_max = (ox + 5, oy), (ox + 9, oy + 3)
    return (
        live_base.area_clear(client, surface, machine_min, machine_max)
        and all(live_base.entity_at(client, surface, point) is None for point in points)
        and not resource_patches.box_has_reserved_patch(client, surface, land_min, land_max)
    )


def _choose_slot(
    client: RconClient, surface: str, recipe: str, reference_point: Point, *,
    demand_slot: bool = False,
    required_allocation: tuple[Point, str] | None = None,
    force: str = "player",
    machine_name: str | None = None,
    allow_bank_fallback: bool = False,
    claims: tuple = (), rejections: list[dict] | None = None,
) -> tuple[tuple[int, int], str] | None:
    """Pick a cell half for `recipe`.

    Nothing is read back off the shared requester: each half declares only its
    own labelled request group and the executor upserts it, so what the other
    half already asked for neither has to be known here nor merged in.

    Once the independent mall is open (``allow_bank_fallback=True``), a full
    primary bank falls back to open cells in the companion bank instead of
    stranding new science-chain recipes behind the 12-slot demand-bank split
    (live s95034: 2,400 sulfur + engine-unit built, chemical-science-pack
    rejected 37x while 10+ demand-bank slots remained free).
    """
    all_origins = _cell_origins(reference_point)
    primary = (
        all_origins[-_DEMAND_CELL_COUNT:]
        if demand_slot
        else all_origins[:-_DEMAND_CELL_COUNT]
    )
    banks = (
        [primary, all_origins[:-_DEMAND_CELL_COUNT] if demand_slot else all_origins[-_DEMAND_CELL_COUNT:]]
        if allow_bank_fallback
        else [primary]
    )
    unowned: set[tuple[int, int]] = set()
    if allow_bank_fallback and _expandable_mall_grid():
        # Lever ``expandable_mall_grid``: only once both fixed banks have no
        # legal half do bounded overflow rows take a cell.  An unowned site is
        # only ever new, empty land: hardware there is never paired with.
        overflow = _legal_overflow_origins(surface, force, reference_point)
        if overflow:
            banks.append(overflow)
            unowned = set(overflow) - set(owned_overflow_cells(surface, force))

    def geometry_clear(candidate):
        if _mall_allocation_claimed(candidate, claims, rejections):
            return False
        plan = _paired_mall_plan(recipe, reference_point, candidate, machine_name=machine_name)
        if _mall_footprints_clear(client, surface, force, plan):
            return True
        _record_mall_rejection(rejections, candidate, "geometry")
        return False

    for bank_origins in banks:
        origins = bank_origins
        if required_allocation is not None:
            origins = [origin for origin in origins if origin == required_allocation[0]]
            if not origins:
                continue
        states = _district_state(client, surface, origins)
        preferred_open: list[tuple[tuple[int, int], str]] = []
        related_open: list[tuple[tuple[int, int], str]] = []
        other_open: list[tuple[tuple[int, int], str]] = []
        empty_origins: list[tuple[int, int]] = []
        for origin in origins:
            left, right, requester_name = states[origin]
            observed = [left, right, requester_name]
            if origin in unowned and (left, right, requester_name) != ("-", "-", "-"):
                _record_mall_rejection(rejections, (origin, "left"), "occupied", observed=observed)
                continue
            left_present, right_present = left != "-", right != "-"
            if left_present != right_present and requester_name == "requester-chest":
                side = "right" if left_present else "left"
                if required_allocation is not None and side != required_allocation[1]:
                    continue
                candidate = (origin, side)
                if not _side_clear(client, surface, origin, side):
                    _record_mall_rejection(rejections, candidate, "geometry")
                    continue
                occupied_recipe = left if left_present else right
                if _incompatible_pair(occupied_recipe, recipe):
                    _record_mall_rejection(rejections, candidate, "incompatible_pair", observed=observed)
                    continue
                if _preferred_pair(occupied_recipe, recipe):
                    preferred_open.append(candidate)
                elif _related(occupied_recipe, recipe):
                    related_open.append(candidate)
                else:
                    other_open.append(candidate)
            elif not left_present and not right_present and requester_name == "requester-chest":
                candidate = (origin, "left")
                if required_allocation in (None, candidate):
                    if not _side_clear(client, surface, origin, "left"):
                        _record_mall_rejection(rejections, candidate, "geometry")
                    elif geometry_clear(candidate):
                        return candidate
            elif not left_present and not right_present and requester_name == "-":
                if required_allocation in (None, (origin, "left")):
                    empty_origins.append(origin)
            else:
                _record_mall_rejection(rejections, (origin, "left"), "occupied", observed=observed)
        for candidate in (*preferred_open, *related_open, *other_open):
            if geometry_clear(candidate):
                return candidate
        empty_origins = _rank_empty_origins(
            empty_origins,
            [origin for origin in origins if states[origin][2] != "-" and origin not in unowned],
            reference_point,
        )
        for origin in empty_origins:
            footprint_min = (origin[0] - 2, origin[1])
            footprint_max = (origin[0] + 12, origin[1] + 7)
            candidate = (origin, "left")
            if (not live_base.area_clear(client, surface, footprint_min, footprint_max)
                    or resource_patches.box_has_reserved_patch(client, surface, footprint_min, footprint_max)):
                _record_mall_rejection(rejections, candidate, "geometry")
            elif geometry_clear(candidate):
                return candidate
    return None

def mall_slot_positions(reference_point: Point) -> list[tuple[tuple[int, int], str, Point]]:
    """Every declared cell half as (origin, side, machine position), in allocation order."""
    return [(origin, side, _slot_position(origin, side))
            for origin in _district_origins(reference_point) for side in ("left", "right")]


def locate_mall_cell(
    machine_position: Point, reference_point: Point,
) -> tuple[tuple[int, int], str] | None:
    """Inverse of slot allocation: which declared cell half holds this machine.

    The district is deterministic from `reference_point` (row-major, fixed
    pitch), so a machine either sits on exactly one declared slot or outside
    the mall entirely."""
    target = (float(machine_position[0]), float(machine_position[1]))
    for origin in _district_origins(reference_point):
        for side in ("left", "right"):
            if _slot_position(origin, side) == target:
                return origin, side
    return None


def mall_cell_needs_rebuild(
    client: RconClient, surface: str, recipe: str, machine_position: Point,
    reference_point: Point,
) -> bool:
    """Whether a declared cell half is degraded enough to regenerate.

    Degraded means the declared feed chest is missing. An existing but empty
    chest is normally upstream starvation, not structural damage; rebuilding
    it cannot create supply and only produces zero-action churn.
    Pure presence checks only; False outside the mall district."""
    located = locate_mall_cell(machine_position, reference_point)
    if located is None:
        return False
    origin, side = located
    spec = LINE_RECIPES[recipe]
    plan = generate_paired_mall_layout(
        recipe, spec["machine"], spec["ingredients"], spec["amounts"], origin,
        side, product_amount=spec.get("product_amount", 1),
        # Blueprints carry the machine footprint only.  The recipe is applied
        # by the post-construction stock-gate configuration pass.
        craft_time=spec["craft_time"], set_recipe=False,
    )
    for phase in plan["phases"]:
        for action in phase["actions"]:
            if action.get("entity") == "requester-chest":
                position = action["position"]
                held = live_base.chest_stored_items(
                    client, surface, (position["x"], position["y"]),
                )
                if held < 0:
                    return True
    return False


def rebuild_incomplete_mall_cell(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    recipe: str, machine_position: Point, reference_point: Point,
    emit: Callable[[str], None], *, stock_target: int = 1,
) -> bool:
    """Regenerate a half-built paired cell's declared plan IN PLACE.

    Live run 32 (2026-08-22): an advanced-circuit cell came up with its
    assembler but none of its feed infrastructure; the strict line repair
    refused that geometry and killed the run. The paired-cell plan is
    deterministic from (origin, side) and the executor is idempotent, so
    resubmitting it at the cell's own origin places only what is missing
    instead of duplicating the cell on a fresh slot. Bind repair to the actual
    recipe machine, since an existing cell can outlive a tier preference change.
    """
    located = locate_mall_cell(machine_position, reference_point)
    if located is None:
        return False
    origin, side = located
    position = {"x": machine_position[0], "y": machine_position[1]}
    targets = {"phases": [{"actions": [
        {"action_type": "place_ghost", "entity": tier, "position": position}
        for tier in live_base.ASSEMBLER_TIERS
    ]}]}
    try:
        health = live_base.plan_entity_health(client, surface, force, targets)
    except (RconError, ValueError):
        return False
    installed = [row for row in health["entities"] if row["found"]]
    if len(installed) != 1 or installed[0].get("recipe") != recipe:
        return False
    spec = LINE_RECIPES[recipe]
    plan = generate_paired_mall_layout(
        recipe, installed[0]["name"], spec["ingredients"], spec["amounts"], origin,
        side, stock_target=stock_target,
        product_amount=spec.get("product_amount", 1),
        # Blueprints carry the machine footprint only.  The recipe is applied
        # by the post-construction stock-gate configuration pass.
        craft_time=spec["craft_time"], set_recipe=False,
        include_substation=(
            seed_cell_includes_substation(reference_point, origin, side)
            or not seed_cell_uses_shared_substation(reference_point, origin)
        ),
        substation_position=cell_substation(reference_point, origin),
    )
    plan["surface"], plan["force"] = surface, force
    emit(
        f"rebuilding incomplete mall cell for {recipe} at {origin} ({side})"
    )
    _submit(client, bridge, surface, plan, f"repaired_mall_{recipe}", emit)
    return True


def ensure_quad_requests(client, bridge, surface, force, recipe, positions, reference_point, emit, *,
                         multiplier=None):
    """Keep the vertical consumer independent of loans on the horizontal slot."""
    config = active_session_config()
    if not config or not config.quad_request_continuity:
        return
    for center in dense_mall_module_centers(reference_point):
        for side, (group, _) in _PACKED_QUAD_SIDES.items():
            x, y = center
            vertical, = compact_cell_machine_positions((center, side))
            if vertical not in positions:
                continue
            dy = QUAD_MALL_PROVIDER_OFFSETS[group][1]
            # The horizontal cell can already have changed recipe. Verify the actual
            # vertical pickup instead of inferring ownership from a nearby machine.
            lua = f"""
local s=game.surfaces[{json.dumps(surface)}]
local f=game.forces[{json.dumps(force)}]
local function at(name,y)
  local e=s.find_entity(name, {{{x},y}})
  if e and e.force==f and e.position.x=={x} and e.position.y==y and not e.to_be_deconstructed() then return e end
end
local c=at('requester-chest',{y})
local arm=at('long-handed-inserter',{y + 2 * dy})
local m=arm and arm.drop_target
if not c or not m or arm.pickup_target~=c or m.force~=f or m.type~='assembling-machine'
  or m.position.x~={x} or m.position.y~={vertical[1]} or m.to_be_deconstructed()
  or not m.get_recipe() or m.get_recipe().name~={json.dumps(recipe)} then rcon.print('{{}}') return end
local groups={{}}
for _,section in pairs(c.get_logistic_sections().sections) do
  if section.valid and section.group and section.group~='' then groups[#groups+1]=section.group end
end
rcon.print(helpers.table_to_json({{unit=c.unit_number,groups=groups,machine=m.name}}))
"""
            snapshot = json.loads(live_base.run_silent_command(client, " ".join(lua.splitlines())))
            if not snapshot:
                continue
            groups = snapshot["groups"]
            if any(g.startswith("mall:") and g.endswith((":" + group, ":" + side)) for g in groups):
                continue
            if supports_configuration_preconditions(client) is not True:
                raise StuckError("Cannot guard a shared mall requester update",
                                 code="mall_requester_unverified", state="supply_wait")
            spec = LINE_RECIPES[recipe]
            section = recipe_logistic_section(
                recipe, spec["ingredients"], spec["amounts"], machine=snapshot["machine"],
                craft_time=spec["craft_time"], consumer=group, multiplier_override=multiplier,
            )
            action = {
                "action_type": "configure_entity", "entity": "requester-chest",
                "position": {"x": x, "y": y}, "logistic_sections": [section],
                "configuration_preconditions": {"unit_number": snapshot["unit"]},
            }
            name = f"quad_mall_requests_{recipe}_{group}"
            plan = {"surface": surface, "force": force, "phases": [{"name": name, "actions": [action]}]}
            _submit(client, bridge, surface, plan, name, emit)


def refresh_paired_mall_requests(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    recipe: str, machine_positions: list[Point], reference_point: Point,
    emit: Callable[[str], None], *, request_multiplier_override: int | None = None,
    machine_name: str | None = None,
) -> bool:
    """Migrate complete paired cells to one request section per machine."""
    from orchestrator.autonomous_builder import _session_lever

    spec = LINE_RECIPES[recipe]
    requesters: dict[Point, dict] = {}
    for machine_position in machine_positions:
        packed = (_session_lever("quad_mall_packing") and owned_packed_quad_allocation(
            client, surface, recipe, machine_position, reference_point,
        ))
        if packed:
            position, side = packed
            action = {
                "action_type": "configure_entity", "entity": "requester-chest",
                "position": {"x": position[0], "y": position[1]},
                "logistic_sections": [recipe_logistic_section(
                    recipe, spec["ingredients"], spec["amounts"],
                    machine=machine_name or spec["machine"], craft_time=spec["craft_time"],
                    consumer=side, multiplier_override=request_multiplier_override,
                )],
            }
            requesters.setdefault(position, {**action, "logistic_sections": []})[
                "logistic_sections"
            ].extend(action["logistic_sections"])
            continue
        located = locate_mall_cell(machine_position, reference_point)
        if located is None:
            continue
        origin, side = located
        plan = generate_paired_mall_layout(
            recipe, machine_name or spec["machine"], spec["ingredients"], spec["amounts"],
            origin, side, product_amount=spec.get("product_amount", 1),
            craft_time=spec["craft_time"],
            set_recipe=spec.get("set_recipe", True),
            request_multiplier_override=request_multiplier_override,
        )
        action = next(
            action for phase in plan["phases"] for action in phase["actions"]
            if action.get("entity") == "requester-chest"
        )
        _clear_stale_side_requests(
            client, surface, action, recipe, side,
        )
        position = (action["position"]["x"], action["position"]["y"])
        merged = requesters.setdefault(position, {
            **action, "logistic_sections": [],
        })
        cleared = merged.setdefault("clear_logistic_groups", [])
        for group in action.get("clear_logistic_groups", []):
            if group not in cleared:
                cleared.append(group)
        merged["logistic_sections"].extend(action["logistic_sections"])
    if not requesters:
        return False
    plan = {"surface": surface, "force": force, "phases": [{
        "name": f"paired_mall_requests_{recipe}",
        "actions": list(requesters.values()),
    }]}
    _submit(client, bridge, surface, plan, f"paired_mall_requests_{recipe}", emit)
    return True


def _paired_mall_plan(
    recipe: str, reference_point: Point, allocation: tuple[Point, str], *,
    machine_name: str | None = None, fill_chest: bool = False, **layout_options,
) -> dict:
    origin, side = allocation
    spec = LINE_RECIPES[recipe]
    return generate_paired_mall_layout(
        recipe, machine_name or spec["machine"], spec["ingredients"], spec["amounts"], origin, side,
        product_amount=spec.get("product_amount", 1),
        # Blueprints carry the machine footprint only.  The recipe is applied
        # by the post-construction stock-gate configuration pass.
        craft_time=spec["craft_time"], set_recipe=False,
        include_substation=(
            seed_cell_includes_substation(reference_point, origin, side)
            or not seed_cell_uses_shared_substation(reference_point, origin)
        ),
        substation_position=cell_substation(reference_point, origin),
        fill_chest=fill_chest or recipe in {"iron-gear-wheel", "copper-cable"},
        shared_provider=False, **layout_options,
    )


def paired_mall_cell_plan(recipe: str, reference_point: Point, allocation: tuple[Point, str]) -> dict:
    """The placement geometry of one claimed paired half, for readback of what is installed."""
    return _paired_mall_plan(recipe, reference_point, allocation)


def _quad_mall_plan(
    recipe: str, reference_point: Point, allocation: tuple[Point, str], *,
    machine_name: str | None = None, **layout_options,
) -> dict:
    center, group = allocation
    spec = LINE_RECIPES[recipe]
    # The opening four slots are the regular-inserter seed bank.  The dense
    # expansion adds vertical north/south machines around that bank; their
    # requester and provider transfers use long-handed inserters in the
    # declared order. Horizontal west/east positions keep regular inserters.
    seed_inserter = "inserter"
    support_inserter = quad_support_inserter_type(recipe)
    return generate_quad_mall_layout(
        recipe, machine_name or spec["machine"], spec["ingredients"], spec["amounts"], center,
        group,
        product_amount=spec.get("product_amount", 1), craft_time=spec["craft_time"],
        # Assemblers are blueprinted first; configure the recipe only after
        # construction has produced a real machine.
        set_recipe=False,
        inserter_type=seed_inserter,
        support_inserter_type=support_inserter,
        include_substation=not (
            center == quad_mall_center(reference_point) and group == "top"
        ),
        **layout_options,
    )


def _add_quad_support_repairs(client: RconClient, surface: str, plan: dict) -> int:
    """Keep the existing exact wrong-tier support repair on older quad cells."""
    if not callable(getattr(client, "command", None)):
        return 0
    phase = plan["phases"][0]
    repairs = []
    for action in phase["actions"]:
        if action["entity"] != "long-handed-inserter":
            continue
        position = action["position"]
        existing = live_base.entity_at(client, surface, (position["x"], position["y"]))
        if not existing:
            continue
        actual = existing.get("ghost_name") if existing["type"] == "entity-ghost" else existing["name"]
        if actual in {"inserter", "fast-inserter", "bulk-inserter"}:
            repairs.append({
                "action_type": "remove_entity", "entity": actual, "position": position,
            })
    phase["actions"] = repairs + phase["actions"]
    return len(repairs)


def _mall_footprints_clear(client: RconClient, surface: str, force: str, plan: dict) -> bool:
    """Check every placement, including shared anchors outside the machine box."""
    from orchestrator.research_operations import owned_lab_reservation_tiles

    named_plan = [("mall", plan)]
    validate_no_collisions(named_plan)
    tiles = occupied_tile_indices(named_plan)
    if tiles & owned_lab_reservation_tiles(surface, force):
        return False
    if not callable(getattr(client, "command", None)):
        return True
    ignore_exact = {
        (action["entity"], (action["position"]["x"], action["position"]["y"])): force
        for action in actions(plan)
        if action["action_type"] in {"place_entity", "place_ghost", "remove_entity"}
    }
    # Keep shared hardware and idempotent retries eligible. Only an exact
    # placement or an explicit same-force repair may be ignored.
    xs, ys = zip(*tiles)
    occupied = live_base.occupied_tiles(
        client, surface, (min(xs), min(ys)), (max(xs) + 1, max(ys) + 1),
        ignore_exact=ignore_exact,
        ignore_types=("logistic-robot", "construction-robot", "combat-robot", "tile-ghost", "item-entity"),
    )
    return not tiles.intersection(occupied)


def _defer_compact_allocation(recipe: str, allocation: tuple[Point, str]) -> None:
    from orchestrator.autonomous_builder import ProductionPrerequisiteDeferred

    position, group = allocation
    raise ProductionPrerequisiteDeferred(
        f"Reserved {recipe} mall cell {group} at {position} is no longer assignable",
        code="compact_mall_allocation_changed", state="planned",
        details={"item": recipe, "position": list(position), "group": group},
    )


def build_compact_mall_stage(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    recipe: str, ingredient_sources: Mapping[str, Point], reference_point: Point,
    bring_stage_up: Callable, emit: Callable[[str], None], *, stock_target: int = 1,
    stock_gate_target: int | None = None,
    fill_chest: bool = False,
    request_multiplier_override: int | None = None,
    shared_provider: bool = False,
    machine_name: str | None = None,
    demand_slot: bool = False,
    quad_mall: bool = False,
    required_allocation: tuple[Point, str] | None = None,
    reservation_owner: str | None = None,
    resuming_dispatch: bool = False,
    allow_bank_fallback: bool = False,
    seed_guard: Callable[[], None] | None = None,
) -> Point:
    """Fill one slot in the centralized dense mall, leaving its pair assignable."""
    if quad_mall:
        return build_quad_mall_stage(
            client, bridge, surface, force, recipe, ingredient_sources,
            reference_point, bring_stage_up, emit, stock_target=stock_target,
            stock_gate_target=stock_gate_target, fill_chest=fill_chest,
            request_multiplier_override=request_multiplier_override,
            machine_name=machine_name,
            **({"required_allocation": required_allocation} if required_allocation is not None else {}),
            **({"reservation_owner": reservation_owner, "resuming_dispatch": resuming_dispatch}
               if reservation_owner is not None else {}),
        )
    spec = LINE_RECIPES[recipe]
    if not spec.get("set_recipe", True):
        # find_line counts machines by the recipe they have SET. A furnace takes
        # its recipe from whatever is inserted, so an idle one has none and can
        # never be counted -- the caller sees zero however many were built, and
        # builds another every pass. Twelve steel-plate furnaces went up across
        # six mall cells that way before the livelock guard stopped it.
        raise StuckError(
            f"{recipe} is smelted, not assembled: its machines take a recipe from "
            "what is inserted, so a mall cell for it could never be counted again "
            "and would be rebuilt every pass. It needs a smelting stage."
        )
    allocation = _choose_slot(
        client, surface, recipe, reference_point, demand_slot=demand_slot,
        required_allocation=required_allocation, force=force, machine_name=machine_name,
        allow_bank_fallback=allow_bank_fallback,
    )
    if allocation is None:
        if required_allocation is not None:
            _defer_compact_allocation(recipe, required_allocation)
        raise StuckError(f"No assignable slot remains in the compact parts mall for {recipe}")
    origin, side = allocation
    plan = _paired_mall_plan(
        recipe, reference_point, allocation, machine_name=machine_name,
        stock_target=stock_target, stock_gate_target=stock_gate_target,
        fill_chest=fill_chest, request_multiplier_override=request_multiplier_override,
    )
    plan["surface"], plan["force"] = surface, force
    machine = _slot_position(origin, side)
    provider = (
        origin[0] + 4.5,
        origin[1] + (0.5 if side == "left" else 2.5),
    )
    substation = cell_substation(reference_point, origin)
    requester_action = next(
        action for phase in plan["phases"] for action in phase["actions"]
        if action.get("entity") == "requester-chest"
    )
    _clear_stale_side_requests(
        client, surface, requester_action, recipe, side,
    )
    emit(f"compact parts mall for {recipe}: assigning {side} half of cell {origin}")
    assert_mall_cell_footprint_free(
        client, surface, plan, recipe, origin, side,
    )
    reserved_tiles = compact_cell_reserved_tiles(plan, reference_point, origin) | mall_grid_reserved_tiles(reference_point)
    if callable(getattr(client, "command", None)):
        existing_network = live_base.pole_network_id(
            client, surface, substation,
        )
        existing_generation = (
            live_base.network_generation_kw(
                client, surface, force, substation,
            )
            if existing_network is not None else None
        )
        if not _stage_mall_substation_power(
            client, bridge, surface, force, reference_point, substation, existing_generation, reserved_tiles, emit,
        ):
            raise StuckError(
                f"compact mall for {recipe} cannot stage generated power beside "
                f"its planned substation at {substation}"
            )
    if not _mall_footprints_clear(client, surface, force, plan):
        _defer_compact_allocation(recipe, allocation)
    if origin not in _cell_origins(reference_point):
        _record_owned_overflow_cell(surface, force, origin)  # expandable_mall_grid ownership
    from orchestrator.mall_construction import managed_paired_claim, resume_managed_paired_mall

    managed = managed_paired_claim(client, bridge, surface, force, recipe, reservation_owner, allocation)
    if seed_guard is not None and managed is None:
        _defer_compact_allocation(recipe, allocation)
    _submit(client, bridge, surface, plan, f"paired_mall_{recipe}", emit,
            coverage_reserved_tiles=reserved_tiles,
            **({"pre_dispatch": seed_guard} if seed_guard is not None else {}),
            **({"reservation_owner": reservation_owner} if reservation_owner is not None else {}),
            **({"paired_mall": {**managed, "prerequisites": [list(p) for p in ingredient_sources.values()]},
                "require_funded": True} if managed is not None else {}))
    if managed is not None:
        resumed = resume_managed_paired_mall(client, bridge, surface, force, recipe, reference_point,
                                             bring_stage_up, emit)
        if resumed is not None:
            return resumed
    chests = [
        (action["position"]["x"], action["position"]["y"])
        for phase in plan["phases"] for action in phase["actions"]
        if action["entity"] in {"requester-chest", "passive-provider-chest"}
    ]
    stage_area = ((origin[0] - 2, origin[1]), (origin[0] + 12, origin[1] + 7))
    bring_stage_up(
        client, bridge, surface, force, f"compact mall for {recipe}",
        origin, stage_area, substation, [machine], emit,
        logistic_chest_positions=[*ingredient_sources.values(), *chests],
        reserved_tiles=reserved_tiles,
    )
    _configure_built_mall_recipes(
        client, bridge, surface, force, recipe,
        machine_name or spec["machine"], [machine], stock_gate_target, emit,
        repair_reserved_tiles=reserved_tiles,
    )
    return provider


def build_quad_mall_stage(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    recipe: str, ingredient_sources: Mapping[str, Point], reference_point: Point,
    bring_stage_up: Callable, emit: Callable[[str], None], *, stock_target: int = 1,
    stock_gate_target: int | None = None, fill_chest: bool = False,
    request_multiplier_override: int | None = None,
    machine_name: str | None = None,
    required_allocation: tuple[Point, str] | None = None,
    reservation_owner: str | None = None,
    resuming_dispatch: bool = False,
) -> Point:
    """Fill one half of the four-machine bootstrap module."""
    spec = LINE_RECIPES[recipe]
    if recipe == "long-handed-inserter" and callable(
        getattr(client, "command", None),
    ):
        stock = live_base.transferable_items(client, surface, force)
        if stock.get("long-handed-inserter", 0) <= 0:
            from orchestrator.autonomous_builder import (
                ProductionPrerequisiteDeferred,
            )
            raise ProductionPrerequisiteDeferred(
                "dense long-handed-inserter mall waits for existing "
                "long-handed support stock; seed it in a paired cell first",
                code="dense_long_handed_support_wait",
                state="supply_wait",
                details={"item": recipe},
            )
    allocation = preview_quad_mall_allocation(
        client, surface, recipe, reference_point,
        force=force, machine_name=machine_name,
        **({"required_allocation": required_allocation, "include_unconfigured": not resuming_dispatch}
           if required_allocation is not None else {}),
    )
    if allocation is None:
        if required_allocation is not None:
            _defer_compact_allocation(recipe, required_allocation)
        raise StuckError("No assignable half remains in the quad bootstrap mall")
    center, group = allocation
    plan = _quad_mall_plan(
        recipe, reference_point, allocation, machine_name=machine_name,
        stock_target=stock_target, stock_gate_target=stock_gate_target,
        fill_chest=fill_chest, request_multiplier_override=request_multiplier_override,
    )
    repairs = _add_quad_support_repairs(client, surface, plan)
    if repairs:
        emit(f"  QUAD MALL REPAIR: replacing {repairs} vertical inserter(s) with long-handed transfers")
    plan["surface"], plan["force"] = surface, force
    emit(f"quad bootstrap mall for {recipe}: assigning {group} half at {center}")
    seed_module = center == quad_mall_center(reference_point) and group == "top"
    assert_mall_cell_footprint_free(
        client, surface, plan, recipe,
        (int(center[0]), int(center[1])), group,
    )
    reserved_tiles = (
        planned_footprint_tiles(plan)
        | mall_grid_reserved_tiles(reference_point)
    )
    substation = (
        seed_shared_substation(reference_point)
        if seed_module else (center[0] + 3.5, center[1] + 2.5)
    )
    if group == "top" and hasattr(client, "command"):
        # The shared opening anchor may already generate before the first quad half.
        existing_generation = _existing_network_generation(client, surface, force, substation)
        if not _stage_mall_substation_power(
            client, bridge, surface, force, reference_point, substation, existing_generation, reserved_tiles, emit,
        ):
            # Staging wait on real infrastructure is a supply_wait, not a
            # terminal bug (run 5, 2026-09-17: the first quad-top admission
            # killed the run at the shared seed gap). Park the admission;
            # the queued-demand paths retry while power lands. The lazy
            # import keeps autonomous_builder -> mall_builder one-way.
            from orchestrator.autonomous_builder import (
                ProductionPrerequisiteDeferred,
            )
            emit(
                f"  QUAD MALL POWER STAGING RETRY: {recipe} top half waits "
                f"for generated power at {substation}; parking the "
                "admission and retrying after re-observation"
            )
            raise ProductionPrerequisiteDeferred(
                f"quad mall for {recipe} cannot stage generated power at "
                f"{substation}; retrying after re-observation",
                code="quad_power_staging_deferred",
                state="power_wait",
                details={
                    "recipe": recipe,
                    "substation": [substation[0], substation[1]],
                },
            )
    if not _mall_footprints_clear(client, surface, force, plan):
        _defer_compact_allocation(recipe, allocation)
    _submit(client, bridge, surface, plan, f"quad_mall_{recipe}_{group}", emit,
            coverage_reserved_tiles=reserved_tiles,
            **({"reservation_owner": reservation_owner} if reservation_owner is not None else {}))
    machines = [
        (center[0] + QUAD_MALL_MACHINE_OFFSETS[side][0],
         center[1] + QUAD_MALL_MACHINE_OFFSETS[side][1])
        for side in QUAD_MALL_GROUP_MACHINES[group]
    ]
    chests = [
        (action["position"]["x"], action["position"]["y"])
        for phase in plan["phases"] for action in phase["actions"]
        if action.get("entity") in {"requester-chest", "passive-provider-chest"}
    ]
    stage_area = ((center[0] - 7, center[1] - 7), (center[0] + 7, center[1] + 7))
    bring_stage_up(
        client, bridge, surface, force, f"quad bootstrap mall for {recipe}",
        center, stage_area, substation, machines, emit,
        logistic_chest_positions=[*ingredient_sources.values(), *chests],
        reserved_tiles=reserved_tiles,
    )
    _configure_built_mall_recipes(
        client, bridge, surface, force, recipe,
        machine_name or spec["machine"], machines, stock_gate_target, emit,
        repair_reserved_tiles=reserved_tiles,
    )
    ensure_quad_requests(client, bridge, surface, force, recipe, machines, reference_point, emit,
                         multiplier=request_multiplier_override)
    provider_offset = (0.0, -1.0) if group == "top" else (0.0, 1.0)
    return (center[0] + provider_offset[0], center[1] + provider_offset[1])
