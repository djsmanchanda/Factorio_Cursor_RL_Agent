# Path: orchestrator/stage_chemical.py
# Purpose: Build the smallest real-Nauvis oil cell required by chemical science.

from __future__ import annotations

import json
import math
import tempfile
from collections import Counter
from collections.abc import Callable, Collection, Sequence
from pathlib import Path

from orchestrator import chemical_survey, extraction_state, live_base, resource_patches
from orchestrator import session_semantics
from orchestrator.operation_invocations import acknowledged_layout
from orchestrator.oil_transaction import OilTransactionStore
from orchestrator.construction_coverage import reservation_metadata
from orchestrator.game_bridge import GameBridge
from orchestrator.material_reservations import active_material_ledger
from orchestrator.parts_mall import MaterialShortage
from orchestrator.session_config import active_session_config
from orchestrator.work_state import WorkStateSignal
from orchestrator.extraction_transport import (
    planned_footprint_tiles, preflight_ingredient_transport,
)
from orchestrator.mine_retirement import retire_depleted_mines
from orchestrator.stage_extraction import (
    candidate_mining_origins, choose_mining_origin, direct_mine_plan,
    existing_mine_service_geometry, planned_mine_service_geometry,
)
from orchestrator.stage_services import (
    StuckError, _diagnose_machines,
    _ghost_materials, _logistic_chest_positions, _submit, assert_affordable,
    _wait_for_ghosts, construction_supply_chain_is_scheduled,
    ensure_logistic_coverage, extend_power,
    extend_roboport_coverage,
)
from orchestrator.stage_transport import (
    _direct_single_belt_feed, _publish_output_chest, _swap_infinity_chests,
    transport_grace_seconds,
)
from planners.belt_bridge import DIRECTION_VECTORS
from planners.fluid_layouts import (
    fluid_network_segments, generate_fluid_machine_row, header_attachment,
)
from planners.fluid_layout_search import (
    FluidLayoutCandidate,
    oriented_compact_paired_fluid_block,
    oriented_fluid_network_segments, oriented_fluid_row_candidates,
    oriented_header_attachment, recover_oriented_fluid_row,
    transform_direction,
)
from planners.fluid_routing import (
    plan_shortest_fluid_chain_link,
)
from planners.infrastructure import strip_local_power
from planners.infrastructure_geometry import footprint_tile_indices
from planners.plan_validation import (
    ENTITY_FOOTPRINTS, actions, occupied_tile_indices, validate_build_plan, validate_no_collisions,
)
from planners.resource_layouts import (
    generate_offshore_pump_source, generate_pumpjack_source,
    verified_offshore_pump_output_tile,
)
from planners.pumpjack_siting import (
    BASIC_PETROLEUM_PER_REFINERY, ESTIMATED_CRUDE_PER_PUMPJACK, OPENING_PLASTIC_COUNT,
    OPENING_REFINERY_COUNT, REFINERY_CRUDE_DRAW_PER_SECOND,
    extra_pumpjack_spots, pumpjack_sites_for_patch, scale_oil_added_refineries,
)
from tools.rcon_client import RconClient

Point = tuple[float, float]
ServiceStage = Callable[..., None]

_CHEMICAL_BELT_ROUTE_LIMIT = 400
_OIL_DISTRICT_SIZE = (64, 44)


def oil_processing_recipe(existing_refineries: int) -> str:
    """Only the first bootstrap refinery may use basic processing."""
    if existing_refineries < 0:
        raise ValueError("existing_refineries must be non-negative")
    return "basic-oil-processing" if existing_refineries == 0 else "advanced-oil-processing"


def pumpjack_crude_rate(yield_fraction: float, productivity_bonus: float) -> float:
    """Factorio pumpjack output in crude/s at speed 1."""
    if yield_fraction < 0 or productivity_bonus < 0:
        raise ValueError("oil yield and productivity must be non-negative")
    return 10.0 * yield_fraction * (1.0 + productivity_bonus)


def petroleum_rate(recipe: str, *, crack_all_outputs: bool = True) -> float:
    """Petroleum/s from one refinery, including complete cracking when asked."""
    if recipe == "basic-oil-processing":
        return 45.0 / 5.0
    if recipe != "advanced-oil-processing":
        raise ValueError(f"unknown oil processing recipe: {recipe}")
    if not crack_all_outputs:
        return 55.0 / 5.0
    # 25 heavy -> 18.75 light; 63.75 total light -> 42.5 petroleum.
    return (55.0 + (45.0 + 25.0 * 30.0 / 40.0) * 20.0 / 30.0) / 5.0


def _merge(*plans: dict) -> dict:
    merged = {"phases": [phase for plan in plans for phase in plan["phases"]]}
    reserved = {
        tuple(tile) for plan in plans for tile in plan.get("reserved_tiles", ())
    }
    if reserved:
        merged["reserved_tiles"] = [list(tile) for tile in sorted(reserved)]
    return merged


#: Crude/s the opening district must be able to deliver (four refineries).
OPENING_CRUDE_TARGET_PER_SECOND = (
    OPENING_REFINERY_COUNT * REFINERY_CRUDE_DRAW_PER_SECOND
)
#: Patches that refused a crude expansion (unroutable, unplaceable). World
#: coordinates, so fresh episodes start clean and entries stay bounded.
_CRUDE_EXPANSION_FAILED_CELLS: set[tuple[int, int]] = set()
#: Radius around the plastic chest inside which pumpjacks count as district
#: supply. Remote patches join through their own pipelines.
DISTRICT_JACK_RADIUS = 120.0
#: scale_oil: the opening row's reserved paired-growth corridor holds this many
#: refineries in all (the opening row plus as many again).
SCALE_OIL_MAX_REFINERIES = 2 * OPENING_REFINERY_COUNT
#: scale_oil widens pumpjack discovery to this radius when crude within
#: DISTRICT_JACK_RADIUS is short of the scaled refinery draw.
SCALE_OIL_JACK_RADIUS = 2 * DISTRICT_JACK_RADIUS
#: Outward steps (tiles) from the corridor centroid that scale_oil tries for its row.
SCALE_OIL_CORRIDOR_SHIFTS = (0, 2, 4, 6, 8, 10, 12)
#: Each attempt specifies its margin, whether it may dive under blockers, and whether it may cross water.
_OIL_FLUID_ROUTE_ATTEMPTS = (
    (48, False, False), (48, True, False),
    (96, True, False), (96, True, True),
)


def _crude_patch_tiles(
    client: RconClient, surface: str, center: Point, radius: float = 40.0,
) -> list[tuple[float, float]]:
    """Crude-oil tile centres near `center`, capping the survey."""
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local cx,cy=" + str(center[0]) + "," + str(center[1]) + ";"
        "local r=" + str(radius) + ";local out={};local n=0;"
        "for _,e in pairs(s.find_entities_filtered{name='crude-oil',"
        "area={{cx-r,cy-r},{cx+r,cy+r}}}) do "
        "n=n+1;if n>400 then break end;"
        "out[#out+1]=e.position.x..','..e.position.y end;"
        "rcon.print(table.concat(out,';'))"
    )
    raw = live_base.run_silent_command(client, lua).strip()
    tiles = []
    for record in raw.split(";"):
        if not record:
            continue
        try:
            x, y = record.split(",", 1)
            tiles.append((float(x), float(y)))
        except (ValueError, TypeError):
            continue
    return tiles


def _find_oil_cell_site(
    client: RconClient, surface: str, oil_position: Point,
) -> Point | None:
    """Reserve the chemical district around crude oil, not around the base."""
    return live_base.find_clear_area(
        client, surface, oil_position, *_OIL_DISTRICT_SIZE, max_radius=80.0,
        avoid_resources=True, resource_clearance=5,
    )


def _find_plastic_site(
    client: RconClient, surface: str, refinery_centre: Point, coal_output: Point,
) -> Point | None:
    """Put plastic between its two persistent sources when they are separated."""
    midpoint = (
        (refinery_centre[0] + coal_output[0]) / 2,
        (refinery_centre[1] + coal_output[1]) / 2,
    )
    return live_base.find_clear_area(
        client, surface, midpoint, 12, 12, max_radius=60.0,
        avoid_resources=True, resource_clearance=5,
    )


def _separate_landfill_ghosts(*plans: dict) -> tuple[dict | None, dict]:
    """Keep tile construction ahead of pipes that need the new land."""
    landfill = []
    fluid_phases = []
    for plan in plans:
        for phase in plan["phases"]:
            actions = phase["actions"]
            landfill.extend(
                action for action in actions
                if action.get("action_type") == "place_tile_ghost"
            )
            fluid_actions = [
                action for action in actions
                if action.get("action_type") != "place_tile_ghost"
            ]
            if fluid_actions:
                fluid_phases.append({"name": phase["name"], "actions": fluid_actions})
    foundation = None
    if landfill:
        foundation = {"phases": [{"name": "oil_landfill_foundation", "actions": landfill}]}
    return foundation, {"phases": fluid_phases}


def _ensure_plan_construction_coverage(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    plan: dict, emit: Callable[[str], None], *,
    reserved_tiles: set[tuple[int, int]] | None = None,
) -> bool:
    """Cover every action position the chemical plan places.

    Positions are covered directly rather than through their bounding-box
    corners: the oil cell's pipe routes span hundreds of tiles, so two box
    corners routinely land on empty map with no action near them and chained a
    roboport chain out to nothing."""
    if not hasattr(client, "command"):
        return False
    positions = sorted({
        (action["position"]["x"], action["position"]["y"])
        for phase in plan["phases"] for action in phase["actions"]
        if "position" in action
    })
    if not positions:
        return False
    reserved = reserved_tiles or planned_footprint_tiles(plan)
    from orchestrator.construction_coverage import stage_plan_logistics, uncovered_construction_positions

    added = stage_plan_logistics(client, bridge, surface, force, plan, emit, reserved)

    def uncovered(targets: list[Point]) -> list[Point]:
        ports = live_base.roboport_positions(client, surface, force)
        return uncovered_construction_positions(client, surface, force, ports, targets, emit)

    pending = uncovered(positions)
    for _ in range(64):
        if not pending:
            return added
        target = pending[0]
        acted = extend_roboport_coverage(
            client, bridge, surface, force, target, emit,
            pending_positions=pending, reserved_tiles=reserved,
        )
        added |= acted
        pending = uncovered(pending)
        if pending and pending[0] == target and not acted:
            raise StuckError(
                f"{target} needs construction coverage but the surface has no "
                "roboport to chain from"
            )
    raise StuckError(
        "chemical construction coverage did not converge after 64 chain "
        "attempts; investigate the coverage survey"
    )


_POWER_ENTITIES = frozenset({
    "small-electric-pole", "medium-electric-pole", "big-electric-pole",
    "substation",
})


def _split_plan_power(plan: dict) -> tuple[dict, dict]:
    """Partition power from construction while retaining plan/phase metadata."""
    power_phases, construction_phases = [], []
    for phase in plan["phases"]:
        power, construction = [], []
        for action in phase["actions"]:
            target = power if action.get("entity") in _POWER_ENTITIES else construction
            target.append(action)
        if power:
            power_phases.append({**phase, "actions": power})
        if construction:
            construction_phases.append({**phase, "actions": construction})
    return (
        {**plan, "phases": power_phases},
        {**plan, "phases": construction_phases},
    )


# Upstream chemical capability packets (oil/plastic/sulfur, 110) must outrank
# every downstream reservation: paired_mall_* and the steel starter
# (conversion_steel-plate) at 100, retrofit_shared_mall_* at 95, and the
# ledger default 50 (generic conversion_*, research_labs_*). Otherwise e.g.
# paired_mall_chemical-science-pack can hold the last passive-provider-chest
# while waiting on sulfur (live s95034 deadlock).
CHEMICAL_PACKET_RESERVATION_PRIORITY = 110
#: Sulfur packets extend the opening oil cell. Its other packets (coal belt, power backbone,
#: crude/water sources, refinery, plastic and their crude/petroleum pipelines) are the spine
#: that per_packet_oil_precheck admits only as a whole.
_OPENING_DOWNSTREAM_PACKET_PREFIX = "chemical_sulfur_"
_SULFUR_PACKETS = tuple(f"{_OPENING_DOWNSTREAM_PACKET_PREFIX}{suffix}" for suffix in (
    "power", "machines", "petroleum_pipeline", "water_pipeline",
))
_SULFUR_TAP_RADIUS = 24


class OilPacketBlocked(MaterialShortage):
    """per_packet_oil_precheck: ready packets were submitted; these short packets were skipped.

    Still a ``material_shortage`` for every consumer of the stage's demand; each skipped packet
    is a typed ``packet_blocked`` entry in ``details["packet_blocked"]`` naming its missing items.
    """

    def __init__(
        self, blocked: list[dict], required: dict[str, int], available: dict[str, int],
        submitted: list[str],
    ) -> None:
        super().__init__("chemical_oil_cell_packets", required, available)
        self.blocked = blocked
        self.details["packet_blocked"] = blocked
        self.details["submitted_packets"] = submitted


def _placement_key(action: dict) -> tuple | None:
    kind = action.get("action_type")
    if kind not in {"place_entity", "place_ghost", "place_tile_ghost"}:
        return None
    tile = kind == "place_tile_ghost"
    return tile, action["tile" if tile else "entity"], action["position"]["x"], action["position"]["y"]


def _packet_remaining(
    client: RconClient, surface: str, force: str, plan: dict, charged: set[tuple],
) -> dict[str, int]:
    """Items a packet still owes, each shared placement charged to the first packet holding it."""
    own = {**plan, "phases": [
        {**phase, "actions": [action for action in phase["actions"] if _placement_key(action) not in charged]}
        for phase in plan["phases"]
    ]}
    return (live_base.plan_construction_status(client, surface, force, own)["remaining"]
            if hasattr(client, "command") else _ghost_materials(own))


def _owned_ghosts(packets: list[tuple[str, dict]]) -> tuple[tuple[str, tuple[float, float]], ...]:
    """This transaction's exact ghost placements: a replay's own ghosts are never foreign commitments."""
    return tuple(
        (str(action["entity"]), (action["position"]["x"], action["position"]["y"]))
        for _name, plan in packets for phase in plan["phases"] for action in phase["actions"]
        if action.get("action_type") == "place_ghost"
    )


def _precheck_oil_packets(
    client: RconClient, surface: str, force: str, packets: list[tuple[str, dict]],
    spine: set[str],
) -> tuple[list[dict], dict[str, int], dict[str, int]]:
    """Spine guard, then each downstream packet against the stock its submission could claim.

    The spine keeps the all-or-nothing raw-stock check (a disconnected opening spine is never
    half-submitted).  A downstream packet is admitted as the submission path would fund it: stock
    less foreign ghost commitments (this transaction's exact ghosts keep their credit), less the
    spine and every packet admitted before it, then the real allocator on a never-saved ledger
    projection at the packets' reservation priority.  A short item that another reservation holds,
    or that has no scheduled producer, blocks the packet as a ``packet_blocked`` entry that
    charges nothing.
    """
    available = live_base.transferable_items(client, surface, force)
    scheduled: dict[str, bool] = {}

    def is_scheduled(item: str) -> bool:
        if item not in scheduled:
            scheduled[item] = construction_supply_chain_is_scheduled(client, surface, force, item)
        return scheduled[item]

    def keys(plans: list[dict]) -> set[tuple]:
        return {key for plan in plans for phase in plan["phases"]
                for key in map(_placement_key, phase["actions"]) if key is not None}

    charged: set[tuple] = set()
    spine_plans = [plan for name, plan in packets if name in spine]
    spine_bill = _packet_remaining(client, surface, force, _merge(*spine_plans), charged) if spine_plans else {}
    unscheduled = {item: count for item, count in spine_bill.items()
                   if available.get(item, 0) < count and not is_scheduled(item)}
    if unscheduled:
        # Never half-submit a disconnected opening spine.
        raise MaterialShortage("chemical_oil_cell_packets", unscheduled, available)
    charged |= keys(spine_plans)
    pending = (live_base.pending_construction_items(client, surface, force, exclude=_owned_ghosts(packets))
               if hasattr(client, "command") else {})
    spent = Counter(spine_bill)
    budget = {item: max(0, count - pending.get(item, 0) - spent.get(item, 0)) for item, count in available.items()}
    ledger = active_material_ledger()
    projection = ledger.projection() if ledger is not None else None
    for name in spine if projection is not None else ():
        projection.complete(name)  # charged to the budget: submitted packets hold nothing more
    blocked: list[dict] = []
    wanted: Counter[str] = Counter()
    held_elsewhere_counts: dict[str, int] = {}
    for name, plan in packets:
        if name in spine:
            continue
        bill = _packet_remaining(client, surface, force, plan, charged)
        before = projection.projects.get(name) if projection is not None else None
        if bill and projection is not None:
            reserved = projection.declare(
                name, bill, budget, priority=CHEMICAL_PACKET_RESERVATION_PRIORITY, **reservation_metadata(plan),
            ).reserved
            other_reserved: Counter[str] = Counter()
            for other in projection.projects.values():
                if other.project_id != name and projection.project_is_active(other.project_id):
                    other_reserved.update(other.reserved)
            held_elsewhere = {item for item, count in other_reserved.items() if count > 0}
        else:
            reserved = {item: min(count, budget.get(item, 0)) for item, count in bill.items()}
            other_reserved = Counter()
            held_elsewhere = set()
        unfunded = {item: count for item, count in bill.items()
                    if reserved.get(item, 0) < count and (item in held_elsewhere or not is_scheduled(item))}
        if unfunded:
            blocked.append({"code": "packet_blocked", "packet": name, "missing": {
                item: count - reserved.get(item, 0) for item, count in sorted(unfunded.items())}})
            wanted.update(unfunded)
            for item in unfunded:
                held_elsewhere_counts[item] = max(held_elsewhere_counts.get(item, 0), other_reserved.get(item, 0))
            if projection is not None:  # not submitted this pass: its ledger record stays as it was
                if before is None:
                    projection.projects.pop(name, None)
                else:
                    projection.projects[name] = before
            continue
        charged |= keys([plan])
        spent.update(bill)
        budget = {item: max(0, count - bill.get(item, 0)) for item, count in budget.items()}
        if projection is not None:
            projection.complete(name)
    required = {
        item: spent.get(item, 0) + pending.get(item, 0) + held_elsewhere_counts.get(item, 0) + count
        for item, count in sorted(wanted.items())
    }
    return blocked, required, available


def _submit_oil_packet(
    client: RconClient, bridge: GameBridge, surface: str, force: str, name: str, packet: dict,
    emit: Callable[[str], None], reserved: set, *, require_funded: bool = False,
) -> bool:
    """Submit one packet (landfill first); False when it has no construction to place."""
    if (name in {*_SULFUR_PACKETS[2:], "chemical_plastic_petroleum_pipeline"}
            and hasattr(client, "command")):
        fluid = "water" if name == _SULFUR_PACKETS[3] else "petroleum-gas"
        packet = _omit_installed_pipeline_pipes(client, surface, force, fluid, packet)
    landfill, construction = _separate_landfill_ghosts(packet)
    funding = {"require_funded": True, "preserve_poles": True} if require_funded else {}

    def cover(plan: dict, owner: str) -> None:
        added = _ensure_plan_construction_coverage(client, bridge, surface, force, plan, emit, reserved_tiles=reserved)
        if require_funded and added:
            # A coverage extension can consume poles or other hardware from this packet's budget.
            assert_affordable(client, surface, force, plan, owner, emit, reserve_project=True,
                              reservation_priority=CHEMICAL_PACKET_RESERVATION_PRIORITY)

    if landfill is not None:
        landfill["surface"], landfill["force"] = surface, force
        foundation = f"{name}_foundation"
        report = _submit(
            client, bridge, surface, landfill, foundation, emit,
            reservation_priority=CHEMICAL_PACKET_RESERVATION_PRIORITY,
            stage_coverage=lambda: cover(landfill, foundation),
            **funding,
        )
        if require_funded:
            if not acknowledged_layout(report):
                raise StuckError(f"{name}: landfill submission was not acknowledged")
        remaining = _wait_for_ghosts(client, surface, force, _area(landfill), include_entity_ghosts=False)
        if remaining:
            raise StuckError(
                f"{name} landfill foundation has {remaining} ghost(s) "
                "remaining; refusing to place pipes on water"
            )
        if require_funded:
            status = live_base.plan_construction_status(client, surface, force, landfill)
            if status["remaining"]:
                raise StuckError(f"{name}: landfill installation is unverified", code="sulfur_landfill_unverified",
                                 details={"packet": name, "construction": status})
    if not construction["phases"]:
        return False
    construction["surface"], construction["force"] = surface, force
    ghost_count = sum(
        1 for phase in construction["phases"]
        for action in phase["actions"]
        if action.get("action_type") == "place_ghost"
    )
    emit(f"  OIL PACKET: releasing {name} ({ghost_count} ghost(s))")
    report = _submit(
        client, bridge, surface, construction, name, emit,
        reservation_priority=CHEMICAL_PACKET_RESERVATION_PRIORITY,
        stage_coverage=lambda: cover(construction, name),
        **funding,
        **({"defer_infrastructure_wait": True} if require_funded else {}),
    )
    if require_funded and not acknowledged_layout(report):
        raise StuckError(f"{name}: oil packet submission was not acknowledged")
    return True


def _omit_installed_pipeline_pipes(
    client: RconClient, surface: str, force: str, fluid: str, packet: dict,
) -> dict:
    """Keep unfinished pieces and their reservations, credit exact installed pipes."""
    def key(action):
        return action["entity"], (action["position"]["x"], action["position"]["y"])

    pipes = [action for action in actions(packet)
             if action.get("action_type") == "place_ghost" and action.get("entity") in {"pipe", "pipe-to-ground"}]
    if not pipes:
        return packet
    statuses = live_base.construction_entity_states(client, surface, force, [key(action) for action in pipes])
    installed = [action for action in pipes if statuses.get(key(action)) == "installed"]
    if not installed:
        return packet
    _verify_installed_pipeline_pipes(client, surface, force, fluid, installed)
    credited = {id(action) for action in installed}
    return {**packet, "phases": [
        {**phase, "actions": [action for action in phase["actions"] if id(action) not in credited]}
        for phase in packet["phases"]
    ]}


def _verify_installed_pipeline_pipes(
    client: RconClient, surface: str, force: str, fluid: str, installed: list[dict],
) -> None:
    if not installed:
        return
    conflict = chemical_survey.pipeline_pipe_conflict(client, surface, force, fluid, installed)
    if conflict is not None:
        raise StuckError(
            f"cannot credit an incompatible installed {fluid} pipeline pipe: {conflict}",
            code="installed_pipeline_pipe_conflict",
        )


def _submit_oil_cell_packets(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    packets: list[tuple[str, dict]], emit: Callable[[str], None], *,
    after_packet: Callable[[str], None] | None = None,
    spine: Collection[str] | None = None,
) -> None:
    """Ghost independent oil packets as soon as each material chain is ready.

    ``spine`` names the packets per_packet_oil_precheck admits only together; None (every
    caller but the opening cell) keeps all packets one all-or-nothing precheck.
    """
    from orchestrator.autonomous_builder import _session_lever

    future = _merge(*(plan for _name, plan in packets))
    reserved = planned_footprint_tiles(future) | {
        tuple(tile) for tile in future.get("reserved_tiles", ())
    }
    blocked: list[dict] = []
    downstream: set[str] = set()
    if _session_lever("per_packet_oil_precheck"):
        names = {name for name, _plan in packets}
        spine_names = names if spine is None else names & set(spine)
        downstream = names - spine_names
        blocked, blocked_required, available = _precheck_oil_packets(client, surface, force, packets, spine_names)
        for entry in blocked:
            emit(f"  OIL PACKET BLOCKED: {entry['packet']} short "
                 + ", ".join(f"{item}={count}" for item, count in entry["missing"].items())
                 + "; ready packets continue")
    else:
        required = (live_base.plan_construction_status(client, surface, force, future)["remaining"]
                    if hasattr(client, "command") else _ghost_materials(future))
        available = live_base.transferable_items(client, surface, force)
        unscheduled = {
            item: count for item, count in required.items()
            if available.get(item, 0) < count
            and not construction_supply_chain_is_scheduled(
                client, surface, force, item,
            )
        }
        if unscheduled:
            # Do not leave a remote district half-submitted. Once every missing
            # item has a complete production chain, individual packets may be
            # ghosted immediately and construction can overlap production.
            raise MaterialShortage(
                "chemical_oil_cell_packets", unscheduled, available,
            )
    skipped = {entry["packet"] for entry in blocked}
    submitted: list[str] = []
    for name, packet in packets:
        if name in skipped:
            continue
        try:
            built = _submit_oil_packet(client, bridge, surface, force, name, packet, emit, reserved)
        except MaterialShortage as shortage:
            if name not in downstream:
                raise
            # The submission path refused an admitted downstream packet: report it like a
            # precheck block and keep the remaining ready packets moving.
            missing = {item: count - shortage.available.get(item, 0) for item, count in shortage.required.items()
                       if count > shortage.available.get(item, 0)} or dict(shortage.required)
            blocked.append({"code": "packet_blocked", "packet": name, "missing": dict(sorted(missing.items()))})
            for item, count in shortage.required.items():
                blocked_required[item] = max(blocked_required.get(item, 0), count)
            emit(f"  OIL PACKET BLOCKED: {name} refused at submission ({shortage}); ready packets continue")
            continue
        submitted.append(name)
        if built and after_packet is not None:
            after_packet(name)
    if blocked:
        raise OilPacketBlocked(blocked, dict(sorted(blocked_required.items())), available, submitted)


def _link_corridor_tiles(links: list[tuple[str, dict]]) -> set[tuple[int, int]]:
    """Pipe tiles later packets still have to ghost.

    Power bridging runs mid-pass (right after the backbone packet) while
    pipelines submit last, so a chain planned against a fresh snapshot still
    marches through the corridor unless it is reserved explicitly.
    """
    tiles: set[tuple[int, int]] = set()
    for _name, link in links:
        for phase in link["phases"]:
            for action in phase["actions"]:
                if (
                    action.get("entity") in {"pipe", "pipe-to-ground"}
                    and "position" in action
                ):
                    tiles.add((
                        math.floor(action["position"]["x"]),
                        math.floor(action["position"]["y"]),
                    ))
    return tiles


def _oil_cell_power_reserve_tiles(
    plans: list[dict], links: list[tuple[str, dict]],
) -> set[tuple[int, int]]:
    """Tiles mid-pass power chains must avoid while a district is in flight.

    Power bridging runs right after the backbone packet while machine rows
    and pipelines submit last. Link corridors and growth reservations were
    already reserved, but the machine rows' own future footprint -- pipes
    included -- was not: a chain hop landed on a refinery-row pipe tile
    (live, 2026-09-06: the oil district died on a power-bridge pole at
    -310.5,-37.5) and the later packet failed terminal. Reserve the complete
    machine footprint so chains route around the district they connect.
    """
    return (
        _link_corridor_tiles(links)
        | planned_footprint_tiles(_merge(*plans))
        | {
            tuple(tile) for plan in plans
            for tile in plan.get("reserved_tiles", ())
        }
    )


def _connect_oil_cell_power(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    plans: list[dict], emit: Callable[[str], None], *,
    reserved_tiles: set[tuple[int, int]] | None = None,
) -> None:
    """Bring every local oil scaffold onto the generated grid immediately."""
    substations = sorted({
        position for plan in plans for position in _positions(plan, "substation")
    })
    for position in substations:
        extend_power(
            client, bridge, surface, force, position, emit,
            reserved_tiles=reserved_tiles,
        )


def _positions(plan: dict, entity: str) -> list[Point]:
    return [
        (action["position"]["x"], action["position"]["y"])
        for phase in plan["phases"] for action in phase["actions"]
        if action.get("entity") == entity
    ]


def _area(plan: dict, margin: float = 12) -> tuple[Point, Point]:
    points = [
        (action["position"]["x"], action["position"]["y"])
        for phase in plan["phases"] for action in phase["actions"]
        if "position" in action
    ]
    return (
        (min(x for x, _ in points) - margin, min(y for _, y in points) - margin),
        (max(x for x, _ in points) + margin, max(y for _, y in points) + margin),
    )


def _substation(plan: dict) -> Point:
    substations = _positions(plan, "substation")
    if substations:
        return substations[0]
    pumps = _positions(plan, "offshore-pump")
    if pumps:
        return pumps[0]
    raise StuckError("chemical stage has no power or source service anchor")


def _provider(plan: dict) -> Point:
    return _positions(plan, "passive-provider-chest")[0]


def _planned_hard_tiles(*plans: dict) -> set[tuple[int, int]]:
    hard: set[tuple[int, int]] = set()
    for plan in plans:
        for phase in plan["phases"]:
            for action in phase["actions"]:
                if action.get("entity") in {"pipe", "pipe-to-ground"}:
                    continue
                if "position" not in action:
                    continue
                hard |= footprint_tile_indices(
                    (action["position"]["x"], action["position"]["y"]),
                    ENTITY_FOOTPRINTS.get(action["entity"], 1),
                )
    return hard


def _drill_footprint_tiles(centre: Point) -> set[tuple[int, int]]:
    """Tile indices checked by the drill's positive 'do I have ore?' probe."""
    x, y = centre
    return {
        (tile_x, tile_y)
        for tile_x in range(math.floor(x - 1.5), math.ceil(x + 1.5) + 1)
        for tile_y in range(math.floor(y - 1.5), math.ceil(y + 1.5) + 1)
    }


def _coal_compatible_mining_origins(
    client: RconClient, surface: str, patch_min: Point, patch_max: Point,
    preferred: Point,
) -> list[Point]:
    """One bulk survey removes origins whose two drills cannot reach coal."""
    candidates = candidate_mining_origins(preferred, patch_min, patch_max, 2)
    coal_tiles = resource_patches.resource_tiles(
        client, surface,
        (patch_min[0] - 3, patch_min[1] - 3),
        (patch_max[0] + 4, patch_max[1] + 4),
    )
    return [
        origin for origin in candidates
        if all(
            _drill_footprint_tiles(centre) & coal_tiles
            for centre in (
                (origin[0] + 1.5, origin[1] - 1.5),
                (origin[0] + 1.5, origin[1] + 2.5),
            )
        )
    ]


def _mine_overlaps_patch(
    mine: extraction_state.ResourceMine,
    patch: resource_patches.ResourcePatch,
) -> bool:
    """Whether the mine's first drill row belongs to this resource patch."""
    probe_x = mine.first_column_x if mine.first_column_x is not None else mine.output[0]
    probe_y = mine.shared_belt_y
    margin = 3
    return (
        patch.minimum[0] - margin <= probe_x <= patch.maximum[0] + margin
        and patch.minimum[1] - margin <= probe_y <= patch.maximum[1] + margin
    )


def _coal_belt_terminal(
    client: RconClient, surface: str, mine: extraction_state.ResourceMine,
) -> tuple[Point, str | None]:
    """Use the same observed belt for the haul origin and its power reservation."""
    if hasattr(client, "command"):
        for point, heading in ((mine.haul_head, "east"), (mine.output, "west")):
            if point is not None and live_base.transport_belt_direction_at(client, surface, point) == heading:
                return point, heading
    # Chest-terminal legacy mines and incomplete telemetry retain their output contract.
    return mine.output, None


def _belt_discharge_tiles(terminal: Point, direction: str | None) -> set[tuple[int, int]]:
    """The first free tile a terminal belt empties onto; empty when its heading is unknown."""
    step = DIRECTION_VECTORS.get(direction or "")
    if step is None:
        return set()
    return footprint_tile_indices((terminal[0] + step[0], terminal[1] + step[1]), 1)


def _planned_discharge_tiles(plan: dict, terminal: Point) -> set[tuple[int, int]]:
    """Discharge tile of the planned belt at ``terminal`` (read, never mutated)."""
    for phase in plan["phases"]:
        for action in phase["actions"]:
            position = action.get("position")
            if (
                position is not None
                and str(action.get("entity", "")).endswith("transport-belt")
                and (position["x"], position["y"]) == tuple(terminal)
            ):
                return _belt_discharge_tiles(terminal, action.get("direction"))
    return set()


def _service_coal_mine(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    mine: extraction_state.ResourceMine, service_stage: ServiceStage,
    emit: Callable[[str], None], *, terminal: tuple[Point, str | None],
) -> None:
    origin, area, substation, drills = existing_mine_service_geometry(
        mine.output, mine.drill_count, mine.expansion_step,
        shared_belt_y=mine.shared_belt_y, first_column_x=mine.first_column_x,
    )
    # Keep the mandatory first turn clear while bridging power to the mine.
    discharge = _belt_discharge_tiles(*terminal)
    service_stage(
        client, bridge, surface, force, "mining stage for coal", origin,
        area, substation, drills, emit, logistic_chest_positions=[],
        **({"reserved_tiles": discharge} if discharge else {}),
    )


def _dedicated_coal_drill_positions(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
) -> tuple[Point, ...]:
    """Read dedicated science coal drill coordinates without masking real scope errors."""
    from orchestrator import science_feedstocks

    owned_reader = getattr(science_feedstocks, "owned_ore_drill_positions", None)
    try:
        if callable(owned_reader):
            return tuple(owned_reader(bridge, surface, force, "coal"))
        return tuple(science_feedstocks.verified_ore_drill_positions(
            client, bridge, surface, force, "coal",
        ))
    except (AttributeError, ValueError):
        if (
            not getattr(bridge, "episode_id", None)
            or not getattr(bridge, "script_output", None)
            or (surface, force) != ("nauvis", "player")
        ):
            return ()
        raise


def _is_orphan_ghostless_coal_drill(
    mine: object, ghost_records: list | None, raw_component_ghost_count: int | None,
) -> bool:
    """Detect a lone uncollectored 1-drill mine with zero nearby ghosts."""
    if not getattr(mine, "pending", False):
        return False
    if getattr(mine, "drill_count", 0) != 1:
        return False
    if getattr(mine, "expansion_step", 0) != -1 or getattr(mine, "belt_y", None) is not None:
        return False
    if getattr(mine, "missing_components", ()) or getattr(mine, "ghost_components", ()):
        return False
    if (getattr(mine, "active_ghost_count", 0) or 0) > 0:
        return False
    if (raw_component_ghost_count or 0) > 0:
        return False
    return ghost_records is not None and len(ghost_records) == 0


def _service_reserved_coal_mine(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    source: Point, service_stage: ServiceStage, emit: Callable[[str], None],
) -> None:
    """Resume the owned supply without replacing a transaction's belt source."""
    excluded_coal = _dedicated_coal_drill_positions(client, bridge, surface, force)
    mine = (
        extraction_state.find_resource_mine(client, surface, force, "coal", source, excluded_coal)
        if excluded_coal
        else extraction_state.find_resource_mine(client, surface, force, "coal", source)
    )
    terminal = _coal_belt_terminal(client, surface, mine) if mine is not None else None
    if terminal is None or terminal[0] != source:
        raise StuckError(f"reserved coal source {source} has no matching owned mine")
    if mine.pending:
        from orchestrator.autonomous_builder import ProductionPrerequisiteDeferred

        raise ProductionPrerequisiteDeferred(
            f"reserved coal mine at {source} is still constructing",
            code="pending_system_construction",
        )
    _service_coal_mine(client, bridge, surface, force, mine, service_stage, emit, terminal=terminal)


def ensure_coal_mine(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    reference: Point, service_stage: ServiceStage, emit: Callable[[str], None],
    *, prefer_nearest_patch: bool = False,
) -> Point | None:
    excluded_coal = _dedicated_coal_drill_positions(client, bridge, surface, force)
    try:
        if excluded_coal:
            retire_depleted_mines(
                client, bridge, surface, force, "coal", reference, emit,
                excluded_drill_positions=excluded_coal,
            )
        else:
            retire_depleted_mines(client, bridge, surface, force, "coal", reference, emit)
    except WorkStateSignal:
        raise
    except RuntimeError as error:
        raise StuckError(str(error)) from error
    existing = (
        extraction_state.find_resource_mine(client, surface, force, "coal", reference, excluded_coal)
        if excluded_coal
        else extraction_state.find_resource_mine(client, surface, force, "coal", reference)
    )
    found = None
    orphan_exclusions: list[Point] = []
    for _ in range(4):
        if existing is None or not existing.pending:
            break
        # Construction in flight is a typed wait, not a bug: ending the run
        # here (the old StuckError) killed a mine that bots were finishing.
        from orchestrator.autonomous_builder import ProductionPrerequisiteDeferred

        # Why its ghosts are not reviving (coverage, bots, material,
        # collision), so a long wait names its cause in the log.
        x, y = existing.output
        ghost_records = None
        try:
            ghost_records = live_base.ghost_blockages(
                client, surface, force, ((x - 24, y - 24), (x + 24, y + 24)),
            )
            reasons = Counter(
                str(ghost.get("reason", "pending"))
                for ghost in ghost_records
            )
            ghosts = ", ".join(f"{r}={n}" for r, n in reasons.most_common(4)) or "none"
        except Exception as error:  # Diagnostic only; never blocks the wait.
            ghosts = f"unknown ({type(error).__name__})"
        component_ghost_count = getattr(existing, "active_ghost_count", None)
        if component_ghost_count is None:
            # Compatibility for callers and tests that supply older
            # ResourceMine records: preserve the wait if the probe failed.
            component_ghost_count = (
                len(ghost_records) if ghost_records is not None else 1
            )
        if _is_orphan_ghostless_coal_drill(existing, ghost_records, component_ghost_count):
            orphan_drill = (existing.output[0] - 4, existing.output[1] - 2)
            if orphan_drill in orphan_exclusions:
                existing = None
                break
            orphan_exclusions.append(orphan_drill)
            emit(
                f"  COAL DISTRICT: ignoring orphan ghostless 1-drill coal mine near "
                f"{existing.output}; finding or building a complete coal mine"
            )
            combined = tuple(dict.fromkeys((*excluded_coal, *orphan_exclusions)))
            next_existing = extraction_state.find_resource_mine(
                client, surface, force, "coal", reference, combined,
            )
            if next_existing is not None and next_existing.output == existing.output:
                existing = None
                break
            existing = next_existing
            continue
        if session_semantics.integrate_behavior("coal_component_diagnosis"):
            # Operation-session semantics: integrate types every pending
            # coal mine as construction in flight; component diagnosis is
            # deterministic-loop behaviour.
            component_ghost_count = 1
        observed_nearby_count = (
            len(ghost_records) if ghost_records is not None else None
        )
        missing_components = list(
            getattr(existing, "missing_components", ())
        )
        component_ghosts = list(getattr(existing, "ghost_components", ()))
        if component_ghost_count == 0:
            detail = ", ".join(missing_components) or "component details unavailable"
            emit(
                f"  COAL DISTRICT: existing mine at {existing.output} has missing "
                f"postconditions ({detail}) but no active component ghosts; "
                "coverage and material status unknown, not an in-flight build"
            )
            raise ProductionPrerequisiteDeferred(
                f"existing coal mine at {existing.output} has missing components "
                "without active construction ghosts; refusing to duplicate it",
                code="incomplete_system_missing_ghosts",
                classification="bug",
                state="failed",
                details={
                    "output": list(existing.output),
                    "missing_components": missing_components,
                    "component_ghosts": component_ghosts,
                    "nearby_ghost_count": observed_nearby_count,
                    "coverage_status": "unknown",
                    "material_status": "unknown",
                },
            )
        emit(
            f"  COAL DISTRICT: existing coal mine at {existing.output} is still "
            f"constructing (drills={existing.drill_count}, "
            f"expansion_step={existing.expansion_step}; ghosts nearby: {ghosts}); "
            "waiting, not duplicating"
        )
        raise ProductionPrerequisiteDeferred(
            f"existing coal mine at {existing.output} is incomplete; "
            "refusing to duplicate it",
            code="pending_system_construction",
            classification="intended_difficulty",
            state="constructing",
            details={
                "output": list(existing.output),
                "missing_components": missing_components,
                "component_ghosts": component_ghosts,
                "nearby_ghost_count": observed_nearby_count,
            },
        )
    else:
        if existing is not None and existing.pending:
            existing = None
    if existing is not None:
        terminal = _coal_belt_terminal(client, surface, existing)
        source = terminal[0]
        if prefer_nearest_patch:
            found = resource_patches.nearest_viable_patch(
                client, surface, "coal", reference,
            )
        existing_distance = math.dist(source, reference)
        patch_distance = (
            math.dist(found.nearest, reference) if found is not None else math.inf
        )
        same_patch = found is not None and _mine_overlaps_patch(existing, found)
        if found is None or same_patch or existing_distance <= patch_distance:
            if same_patch:
                emit(
                    f"  COAL DISTRICT: reusing owned belt mine at {source}; "
                    "the nearest viable coal belongs to its existing patch"
                )
            _service_coal_mine(
                client, bridge, surface, force, existing, service_stage, emit, terminal=terminal,
            )
            return source
        emit(
            f"  COAL DISTRICT: local patch at {found.nearest} is "
            f"{patch_distance:.0f} tiles from chemical processing versus "
            f"{existing_distance:.0f} for the existing mine at {source}"
        )
    if found is None:
        found = resource_patches.nearest_viable_patch(client, surface, "coal", reference)
    if found is None:
        raise StuckError("No coal patch found within the local 400-tile search")
    _nearest, patch_min, patch_max = found.nearest, found.minimum, found.maximum
    ore_compatible = _coal_compatible_mining_origins(
        client, surface, patch_min, patch_max, reference,
    )
    chosen = choose_mining_origin(
        reference, patch_min, patch_max, 2,
        lambda lo, hi: live_base.area_clear(client, surface, lo, hi),
        lambda drills: live_base.drill_footprints_have_resource(
            client, surface, "coal", drills,
        ),
        allowed_origins=set(ore_compatible),
    )
    if chosen is None:
        raise StuckError(
            "No clear two-drill coal extraction site found: "
            f"amount={found.amount}, patch=({patch_min[0]},{patch_min[1]}).."
            f"({patch_max[0]},{patch_max[1]}), "
            f"ore_compatible_candidates={len(ore_compatible)}"
        )
    origin, count = chosen
    output_side = "east" if reference[0] >= origin[0] else "west"
    plan, output = direct_mine_plan(
        origin, count, belt_type="transport-belt", inserter_type="fast-inserter",
        output_side=output_side, continuation_tiles=0,
    )
    plan = strip_local_power(plan, remove_substations=False)
    _publish_output_chest(plan)
    plan["surface"], plan["force"] = surface, force
    # Reserve the planned end belt's discharge tile beside the packet; the
    # packet itself is not changed, so its saved identity stays stable.
    discharge = _planned_discharge_tiles(plan, output)
    coverage_reserve = (
        {"reserved_tiles": planned_footprint_tiles(plan) | discharge}
        if discharge else {}
    )
    _submit(
        client, bridge, surface, plan, "mining_coal", emit,
        stage_coverage=lambda: _ensure_plan_construction_coverage(
            client, bridge, surface, force, plan, emit, **coverage_reserve,
        ),
    )
    config = active_session_config()
    if config and getattr(config, "science_commissioning", False):
        service_origin, area, substation, drills = planned_mine_service_geometry(plan, output)
    else:
        service_origin, area, substation, drills = existing_mine_service_geometry(
            output, count, shared_belt_y=output[1] + 2,
        )
    # `direct_mine_plan` emits a continuous belt endpoint, not a chest. Passing
    # that belt tile to the logistic probe makes its nil logistic network look
    # like an orphaned chest and spends every remediation round waiting on a
    # coverage fault that cannot exist. The belt is serviced by power only.
    service_stage(
        client, bridge, surface, force, "mining stage for coal", service_origin,
        area, substation, drills, emit,
        logistic_chest_positions=[],
        **({"reserved_tiles": discharge} if discharge else {}),
    )
    return None


def _excluded_science_chemical_positions(
    bridge: object | None, surface: str, force: str, recipe: str,
) -> frozenset[Point]:
    """Return dedicated science-feedstock chemical-plant positions when opt-in exclusion is armed."""
    from orchestrator.session_config import active_session_bridge, active_session_config

    config = active_session_config()
    if not (config and config.exclude_science_feedstock_chemical):
        return frozenset()
    effective_bridge = bridge if bridge is not None else active_session_bridge()
    if (
        effective_bridge is None
        or not getattr(effective_bridge, "episode_id", None)
        or not getattr(effective_bridge, "script_output", None)
        or (surface, force) != ("nauvis", "player")
    ):
        return frozenset()
    from orchestrator import science_feedstocks

    reader = getattr(science_feedstocks, "owned_chemical_machine_positions", None)
    if not callable(reader):
        return frozenset()
    try:
        return frozenset(reader(effective_bridge, surface, force, recipe))
    except (OSError, ValueError):
        return frozenset()


def _existing_outputs(
    client: RconClient, surface: str, force: str,
    resumable: Collection[str] = (),
    *, bridge: object | None = None,
) -> dict[str, Point]:
    """Healthy oil outputs; defer on a half-built stage nobody owns a resume for.

    ``resumable`` names stages whose own persisted packets the caller is about
    to retry: those are omitted (not healthy yet) instead of deferring.
    """
    result: dict[str, Point] = {}
    incomplete: list[str] = []
    for recipe in ("plastic-bar", "sulfur"):
        excluded = _excluded_science_chemical_positions(bridge, surface, force, recipe)
        line = live_base.find_line(
            client, surface, force, recipe, "chemical-plant",
            **({"exclude_positions": excluded} if excluded else {}),
        )
        if line is not None:
            chest = live_base.nearest_container(
                client, surface, force, line.machine_positions[-1],
                names=("passive-provider-chest",),
            )
            healthy = line.working_count > 0 or getattr(line, "produced_count", 0) > 0
            if chest and healthy:
                result[recipe] = chest
            elif recipe not in resumable:
                incomplete.append(recipe)
    if incomplete:
        # Repair-before-duplicate: a half-built cell is construction in
        # flight, and killing the run (the old StuckError) guaranteed it
        # never finished. A healthy plastic-only district is NOT incomplete;
        # sulfur is deliberately added after advanced circuits.
        from orchestrator.autonomous_builder import ProductionPrerequisiteDeferred

        raise ProductionPrerequisiteDeferred(
            "oil district has incomplete stage(s) "
            + ", ".join(sorted(incomplete))
            + "; waiting for construction/service before adding another"
        )
    return result


def _infer_fluid_row_origin(recipe: str, machine_position: Point) -> tuple[int, int]:
    """Recover the integer origin used by `generate_fluid_machine_row`."""
    width = 5 if recipe in {"basic-oil-processing", "advanced-oil-processing"} else 3
    return (
        round(machine_position[0] - width / 2),
        round(machine_position[1] - 2 - width / 2),
    )


def _recover_fluid_row_layout(
    client: RconClient, surface: str, recipe: str,
    machine_positions: list[Point] | tuple[Point, ...],
) -> tuple[Point, str, str | None]:
    """Recover rotation/mirror from live machines and their verified pipes."""
    if not machine_positions:
        raise StuckError(f"Cannot recover empty {recipe} fluid row")
    margin = 24
    lo = (
        min(x for x, _ in machine_positions) - margin,
        min(y for _, y in machine_positions) - margin,
    )
    hi = (
        max(x for x, _ in machine_positions) + margin,
        max(y for _, y in machine_positions) + margin,
    )
    try:
        pipes = live_base.entity_tile_indices(
            client, surface, ("pipe", "pipe-to-ground"), lo, hi,
        )
        return recover_oriented_fluid_row(recipe, machine_positions, pipes)
    except Exception:
        # Legacy rows predate orientation search and are north/unmirrored.
        return (
            tuple(map(float, _infer_fluid_row_origin(recipe, machine_positions[0]))),
            "north", None,
        )


def _scale_oil_record_path(bridge: GameBridge, surface: str, force: str) -> Path | None:
    """scale_oil's row record beside the opening oil transaction; None without an episode identity."""
    if (not isinstance(getattr(bridge, "episode_id", None), str)
            or not isinstance(getattr(bridge, "script_output", None), (str, Path))):
        return None
    store = OilTransactionStore.for_bridge(bridge, surface, force)
    return None if store is None else store.scale_path


def _load_scale_oil_record(path: Path | None) -> dict:
    """The rows scale_oil planned (``{"version": 1, "rows": [...]}``); empty when none was."""
    if path is None or not path.exists():
        return {"version": 1, "rows": []}
    try:
        return decode_scale_oil_record(path.read_bytes())
    except (OSError, ValueError) as error:
        # Never guess which refineries are the opening row's.
        raise StuckError(f"Unreadable scale_oil record {path}: {error}") from error


def _save_scale_oil_record(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write((json.dumps(record, sort_keys=True, allow_nan=False) + "\n").encode())
            handle.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def decode_scale_oil_record(raw: bytes) -> dict:
    """Validate episode-owned oil additions before replay or transfer."""
    record = json.loads(raw)
    if not isinstance(record, dict) or record.get("version") != 1 or not isinstance(record.get("rows"), list):
        raise ValueError("Invalid scale_oil record")
    claimed: set[Point] = set()
    rows = record["rows"]
    for generation, row in enumerate(rows, start=1):
        if (not isinstance(row, dict) or row.get("generation") != generation
                or row.get("recipe") != "basic-oil-processing"
                or type(row.get("complete")) is not bool
                or (generation < len(rows) and not row["complete"])):
            raise ValueError("Invalid scale_oil generation")
        prefix = f"chemical_scale_oil_{generation}"
        names = [f"{prefix}_{suffix}" for suffix in ("power", "machines", "crude_pipeline", "petroleum_pipeline")]
        packets = row.get("packets")
        if (not isinstance(packets, list) or len(packets) != len(names)
                or any(not isinstance(packet, list) or len(packet) != 2 or packet[0] != name
                       or not isinstance(packet[1], dict) for name, packet in zip(names, packets))):
            raise ValueError("Invalid scale_oil packets")
        for name, packet in packets:
            validate_build_plan(packet)
            if any(action["action_type"] not in {"place_entity", "place_ghost", "place_tile_ghost"}
                   for action in actions(packet)):
                raise ValueError(f"Invalid scale_oil placement in {name}")
        positions = _positions(packets[1][1], "oil-refinery")
        if not positions or row.get("refineries") != [list(point) for point in positions] or claimed.intersection(positions):
            raise ValueError("Invalid scale_oil refinery positions")
        claimed.update(positions)
    if len(claimed) > SCALE_OIL_MAX_REFINERIES - OPENING_REFINERY_COUNT:
        raise ValueError("Too many owned scale_oil refineries")
    if "deferred_sulfur" in record:
        sulfur = record["deferred_sulfur"]
        if not isinstance(sulfur, dict) or type(sulfur.get("complete")) is not bool:
            raise ValueError("Invalid deferred sulfur record")
        packets = sulfur.get("packets")
        if (not isinstance(packets, list) or len(packets) != len(_SULFUR_PACKETS)
                or any(not isinstance(packet, list) or len(packet) != 2 or packet[0] != name
                       for name, packet in zip(_SULFUR_PACKETS, packets, strict=True))):
            raise ValueError("Invalid deferred sulfur packets")
        for name, packet in packets:
            validate_build_plan(packet)
            if any(action["action_type"] not in {"place_entity", "place_ghost", "place_tile_ghost"}
                   for action in actions(packet)):
                raise ValueError(f"Invalid deferred sulfur placement in {name}")
        if len(_positions(packets[1][1], "chemical-plant")) != 2:
            raise ValueError("Invalid deferred sulfur machine positions")
        feed = sulfur.get("feed")
        if feed is not None:
            if (not isinstance(feed, dict) or set(feed) != {"refineries", "headers", "source", "reused"}
                    or type(feed["reused"]) is not bool):
                raise ValueError("Invalid deferred sulfur petroleum feed")
            for points in (feed["refineries"], feed["headers"], [feed["source"]]):
                if (not isinstance(points, list) or not 1 <= len(points) <= 128
                        or any(not isinstance(point, list) or len(point) != 2
                               or any(type(value) not in {int, float} or not abs(value) <= 1_000_000 for value in point)
                               for point in points)):
                    raise ValueError("Invalid deferred sulfur petroleum feed coordinates")
    return record


def _tile_key(point: Point) -> tuple[float, float]:
    return round(float(point[0]), 1), round(float(point[1]), 1)


def _opening_refinery_positions(
    line, bridge: GameBridge, surface: str, force: str,
) -> tuple[Point, ...]:
    """Resolve the standing opening row from its transaction, or use legacy discovery."""
    if line is None or not line.machine_positions:
        return ()
    positions = tuple(line.machine_positions)
    store = OilTransactionStore.for_bridge(bridge, surface, force)
    if store is None:
        return positions
    transaction = store.load()
    if transaction is not None:
        _crude, _water, refinery, _plastic, _sulfur = transaction["intent"]["plans"]
        opening = tuple(_positions(refinery, "oil-refinery"))
        # A partial row cannot reconstruct the opening headers. Other refineries
        # on the same force may belong to independent science feedstocks.
        return opening if set(opening).issubset(positions) else ()
    rows = _load_scale_oil_record(store.scale_path)["rows"]
    scaled = {_tile_key(point) for row in rows for point in row["refineries"]}
    return tuple(point for point in positions if _tile_key(point) not in scaled) if scaled else positions


def _opening_refinery_line(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    *, fallback_if_empty: bool = True,
) -> tuple[str, tuple[Point, ...]]:
    """The opening refinery row's recipe and machines, basic first; scale_oil rows never belong to it."""
    for recipe in ("basic-oil-processing", "advanced-oil-processing"):
        line = live_base.find_line(client, surface, force, recipe, "oil-refinery")
        positions = _opening_refinery_positions(line, bridge, surface, force)
        if positions or (line is not None and not fallback_if_empty):
            return recipe, positions
    return "basic-oil-processing", ()


def _plan_deferred_sulfur(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    emit: Callable[[str], None],
) -> dict:
    """Plan a branch of the already-producing plastic oil district."""
    refinery_recipe, opening_positions = _opening_refinery_line(
        client, bridge, surface, force, fallback_if_empty=False,
    )
    if not opening_positions:
        raise StuckError(
            "plastic is producing but its planner-owned oil refinery cannot be recovered"
        )
    (ox, oy), refinery_direction, refinery_mirror = _recover_fluid_row_layout(
        client, surface, refinery_recipe, opening_positions,
    )
    water = live_base.nearest_entity_site(
        client, surface, force, "offshore-pump", (ox + 21.0, oy + 17.0),
    )
    if water is None:
        raise StuckError(
            "plastic district has no recoverable offshore pump for the sulfur stage"
        )
    water["resource"] = "water"
    water["output"] = verified_offshore_pump_output_tile(water)
    if water["output"] is None:
        raise StuckError("existing offshore pump has an unsupported direction")

    petroleum_header = oriented_header_attachment(
        refinery_recipe, "petroleum-gas",
        max(1, len(opening_positions)), (ox, oy),
        direction=refinery_direction, mirror=refinery_mirror,
    )
    petroleum_from = petroleum_header["attach"]
    refinery_foreign = [
        {"fluid": "water", "separated_by_pump": False, "tiles": [water["output"]]},
        # The keepout must cover the WHOLE built row: a 1-machine phantom
        # leaves the eastern headers unreserved and later links route gas
        # straight through crude (2026-09-05: petroleum-gas merged into the
        # crude header it could not see).
        *oriented_fluid_network_segments(
            refinery_recipe, max(1, len(opening_positions)),
            (ox, oy), direction=refinery_direction, mirror=refinery_mirror,
        ),
    ]
    petroleum_headers = [petroleum_header["west"]]
    for segment in refinery_foreign:
        if segment["fluid"] == "petroleum-gas":
            underground = {tile for pair in segment.get("tunnel_endpoints", ()) for tile in pair}
            petroleum_headers.extend(sorted(set(segment["tiles"]) - underground - set(petroleum_headers)))
    default_origin = (ox + 18, oy + 16)
    offsets = sorted(
        ((dx, dy) for dx in (-16, -8, 0, 8, 16, 24) for dy in (-16, -8, 0, 8, 16, 24)),
        key=lambda d: (abs(d[0]) + abs(d[1]), abs(d[1]), abs(d[0]), d[0], d[1]),
    )
    survey_bounds: tuple[Point, Point] | None = None
    base_occupied: set[tuple[int, int]] = set()
    base_water: set[tuple[int, int]] = set()
    taps: set[tuple[int, int]] = set()
    trunk: set[tuple[int, int]] = set()
    live_gas: set[tuple[int, int]] = set()
    selected = None
    last_error: str = "no clear site near the oil refinery"

    for idx, (dx, dy) in enumerate(offsets):
        cand_x, cand_y = default_origin[0] + dx, default_origin[1] + dy
        cand_sulfur = strip_local_power(
            generate_fluid_machine_row("sulfur", 2, cand_x, cand_y),
            remove_substations=False,
        )
        _publish_output_chest(cand_sulfur)
        sulfur_gas = header_attachment(
            "sulfur", "petroleum-gas", 2, cand_x, cand_y,
        )["attach"]
        sulfur_water = header_attachment(
            "sulfur", "water", 2, cand_x, cand_y,
        )["attach"]
        endpoints = [petroleum_from, sulfur_gas, water["output"], sulfur_water]
        cand_hard = _planned_hard_tiles(cand_sulfur)
        # Cover the furthest legal branch and its water detour, including
        # the gas adjacency ring at the outermost possible route tile.
        margin = max(attempt[0] for attempt in _OIL_FLUID_ROUTE_ATTEMPTS) + _SULFUR_TAP_RADIUS + 2
        need_lo = (
            min(*(x for x, _ in endpoints), *(t[0] for t in cand_hard)) - margin,
            min(*(y for _, y in endpoints), *(t[1] for t in cand_hard)) - margin,
        )
        need_hi = (
            max(*(x for x, _ in endpoints), *(t[0] for t in cand_hard)) + margin,
            max(*(y for _, y in endpoints), *(t[1] for t in cand_hard)) + margin,
        )
        if (
            survey_bounds is None
            or need_lo[0] < survey_bounds[0][0] or need_lo[1] < survey_bounds[0][1]
            or need_hi[0] > survey_bounds[1][0] or need_hi[1] > survey_bounds[1][1]
        ):
            # Survey once for the default offset; if a fallback search is needed,
            # expand once to cover the full bounded candidate ring.
            pad = 0 if idx == 0 else 28
            survey_bounds = (
                (need_lo[0] - pad, need_lo[1] - pad),
                (need_hi[0] + pad, need_hi[1] + pad),
            )
            base_occupied = live_base.occupied_tiles(
                client, surface, survey_bounds[0], survey_bounds[1], include_water=False,
            )
            base_water = live_base.water_tiles(
                client, surface, survey_bounds[0], survey_bounds[1],
            )
            if hasattr(client, "command"):
                taps, trunk, live_gas = chemical_survey.petroleum_pipes(
                    client, surface, force, opening_positions, petroleum_headers, *survey_bounds,
                )
                if not taps:
                    raise StuckError(
                        "sulfur requires a standing petroleum header joined to the scoped refinery",
                        code="sulfur_petroleum_header_unverified",
                    )
        if cand_hard & (base_occupied | base_water):
            # A retry finds this site's own earlier placements and ghosts: those keep the
            # site (idempotent replay, as before the fallback), only foreign entities move it.
            own = {
                (a["entity"], (a["position"]["x"], a["position"]["y"])): force
                for phase in cand_sulfur["phases"] for a in phase["actions"]
                if a.get("action_type") in {"place_entity", "place_ghost"} and "position" in a
            }
            xs, ys = zip(*cand_hard)
            foreign_tiles = live_base.occupied_tiles(
                client, surface, (min(xs), min(ys)), (max(xs) + 1, max(ys) + 1),
                include_water=False, ignore_exact=own,
            )
            if cand_hard & (foreign_tiles | base_water):
                last_error = f"sulfur footprint at ({cand_x}, {cand_y}) intersects occupied/water tiles"
                continue
        hard = base_occupied | cand_hard
        endpoint_tiles = {(math.floor(x), math.floor(y)) for x, y in endpoints}
        terrain_water = base_water - (hard | endpoint_tiles)
        hard = hard - endpoint_tiles
        foreign = [
            *refinery_foreign,
            *fluid_network_segments("sulfur", 2, cand_x, cand_y),
        ]
        cand_links: list[tuple[str, dict]] = []
        cand_dives: list[tuple[str, int]] = []
        try:
            source, routes = _route_sulfur_links(
                petroleum_from, sulfur_gas, water["output"], sulfur_water,
                taps={tile for tile in taps if math.dist(tile, sulfur_gas) <= _SULFUR_TAP_RADIUS}
                | ({petroleum_from} & taps),
                trunk=trunk, other_gas=live_gas - trunk,
                foreign=foreign, hard=hard, terrain_water=terrain_water,
                header_allowed=(
                    petroleum_from in taps
                    or ((not hasattr(client, "command") or petroleum_header["west"] in taps)
                        and petroleum_from not in (base_occupied | base_water))
                ),
            )
        except ValueError as error:
            last_error = f"fluids cannot be routed to the deferred sulfur stage: {error}"
            continue
        for name, link, segments, _crossed_water in routes:
            cand_links.append((name, link))
            dives = _link_dive_tiles(segments, hard)
            if dives:
                cand_dives.append((segments[0]["fluid"], len(dives)))
        selected = (cand_x, cand_y, cand_sulfur, cand_links, cand_dives, source)
        break

    if selected is None:
        raise StuckError(last_error)
    sulfur_x, sulfur_y, sulfur, links, dive_notes, source = selected
    if (sulfur_x, sulfur_y) != default_origin:
        emit(
            f"  SULFUR SITE: relocated deferred sulfur stage from "
            f"{default_origin} to ({sulfur_x}, {sulfur_y})"
        )
    for fluid, dive_count in dive_notes:
        emit(
            f"  FLUID ROUTE: {fluid} dives under "
            f"{dive_count} blocked tile(s) with pipe-to-ground "
            "instead of detouring"
        )

    power, machines = _split_plan_power(sulfur)
    return {
        "complete": False,
        "packets": [(_SULFUR_PACKETS[0], power), (_SULFUR_PACKETS[1], machines), *links],
        "feed": {"refineries": opening_positions, "headers": petroleum_headers,
                 "source": source, "reused": source in taps} if hasattr(client, "command") else None,
    }


def _extend_sulfur_stage(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    service_stage: ServiceStage, emit: Callable[[str], None],
    existing: dict[str, Point],
) -> dict[str, Point] | None:
    """Attach sulfur, retrying the same reserved packets after a partial build."""
    path = _scale_oil_record_path(bridge, surface, force)
    record = _load_scale_oil_record(path)
    branch = record.get("deferred_sulfur")
    if branch is None:
        branch = record["deferred_sulfur"] = _plan_deferred_sulfur(
            client, bridge, surface, force, emit,
        )
        if path is not None:
            _save_scale_oil_record(path, record)
    elif branch.get("feed") and hasattr(client, "command"):
        _verify_deferred_sulfur_feed(client, surface, force, branch["feed"])
    packets = branch["packets"]
    sulfur = _merge(packets[0][1], packets[1][1])
    links = packets[2:]
    cooperative = path is not None and hasattr(client, "command") and active_session_config() is not None

    def after_packet(name: str) -> None:
        if name == _SULFUR_PACKETS[0]:
            _connect_oil_cell_power(
                client, bridge, surface, force, [sulfur], emit,
                reserved_tiles=_oil_cell_power_reserve_tiles([sulfur], links),
            )

    if cooperative:
        _resume_funded_sulfur_packets(client, bridge, surface, force, packets, emit, after_packet)
    else:
        _submit_oil_cell_packets(client, bridge, surface, force, packets, emit, after_packet=after_packet)
    positions = _positions(sulfur, "chemical-plant")
    chests = _logistic_chest_positions(sulfur)
    service_stage(
        client, bridge, surface, force, "sulfur stage", positions[0],
        _area(sulfur), _substation(sulfur), positions, emit,
        logistic_chest_positions=chests,
    )
    if cooperative:
        excluded_sulfur = _excluded_science_chemical_positions(bridge, surface, force, "sulfur")
        line = live_base.find_line(
            client, surface, force, "sulfur", "chemical-plant", include_ghosts=False,
            **({"exclude_positions": excluded_sulfur} if excluded_sulfur else {}),
        )
        if line is None or not set(positions).issubset(line.machine_positions):
            raise StuckError("installed sulfur machines have unverified recipes", code="sulfur_recipe_unverified")
        served = live_base.logistic_network_ids(client, surface, chests)
        if any(served.get(chest) is None for chest in chests):
            raise WorkStateSignal(
                "installed sulfur chests need an active logistic network",
                code="sulfur_provider_coverage_wait", classification="intended_difficulty", state="coverage_wait",
            )
    stuck = _diagnose_machines(
        client, surface, positions, emit, grace_seconds=180.0,
        bridge=bridge, force=force,
    )
    if stuck:
        raise StuckError(f"sulfur stage built but not healthy: {stuck}")
    if path is not None:
        branch["complete"] = True
        _save_scale_oil_record(path, record)
    return {**existing, "sulfur": _provider(sulfur)}


def _resume_funded_sulfur_packets(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    packets: list[tuple[str, dict]], emit: Callable[[str], None], after_packet: Callable[[str], None],
) -> None:
    """Release only absent placements on the persisted branch's exact footprint."""
    invocations = getattr(bridge, "operation_invocations", None)
    if invocations is not None:
        invocations.require_clear()
    selected = _merge(*(packet for _, packet in packets))
    reserved = planned_footprint_tiles(selected) | {tuple(tile) for tile in selected.get("reserved_tiles", ())}

    def construction_status() -> dict:
        return live_base.plan_construction_status(client, surface, force, selected)

    def wait(construction: dict, packet: str | None = None) -> WorkStateSignal:
        return WorkStateSignal(
            "owned sulfur placements are awaiting bot construction",
            code="sulfur_construction_wait", classification="intended_difficulty", state="constructing",
            details={"recipe": "sulfur", "construction": construction, "packet": packet},
        )

    pipeline_fluids = dict(zip(_SULFUR_PACKETS[2:], ("petroleum-gas", "water"), strict=True))
    ledger = active_material_ledger()
    for name, packet in packets:
        placements = list(actions(packet))
        keys = tuple(dict.fromkeys(map(_placement_key, placements)))
        states = live_base.construction_placement_states(client, surface, force, keys)
        if name in pipeline_fluids:
            _verify_installed_pipeline_pipes(client, surface, force, pipeline_fluids[name], [
                action for action in placements if action.get("entity") in {"pipe", "pipe-to-ground"}
                and states[_placement_key(action)] == "installed"
            ])
        if any(key[0] and state == "pending" for key, state in states.items()):
            raise wait(construction_status(), name)
        phases = []
        for phase in packet["phases"]:
            missing = [action for action in phase["actions"] if states[_placement_key(action)] == "unplaced"]
            if missing:
                phases.append({**phase, "actions": missing})
        if phases:
            try:
                _submit_oil_packet(client, bridge, surface, force, name, {**packet, "phases": phases}, emit,
                                   reserved, require_funded=True)
            except MaterialShortage as shortage:
                shortage.details["packet"] = name
                try:
                    shortage.details["construction"] = construction_status()
                except (RuntimeError, OSError, ValueError):
                    shortage.details["construction"] = None
                raise
        elif ledger is not None and ledger.project_is_active(name):
            # The native placement can survive an interruption before the transient hold was released.
            if "pending" in states.values():
                ledger.mark_constructing(name, live_base.available_items(client, surface, force))
            else:
                ledger.complete(name)
        if name == _SULFUR_PACKETS[0]:
            anchors = [("substation", pos) for pos in _positions(packet, "substation")]
            anchor_states = live_base.construction_entity_states(client, surface, force, anchors)
            if "unplaced" in anchor_states.values():
                raise StuckError(f"{name}: substation was not placed", code="sulfur_construction_unplaced",
                                 details={"packet": name, "construction": construction_status()})
            if "pending" in anchor_states.values():
                raise wait(construction_status(), name)
        after_packet(name)

    construction = construction_status()
    if construction["unplaced"]:
        raise StuckError(
            "sulfur branch has missing exact placements after dispatch",
            code="sulfur_construction_unplaced", details={"recipe": "sulfur", "construction": construction},
        )
    if construction["pending"]:
        raise wait(construction)
    # Pipes installed between the initial scan and final readback are checked here too.
    for (_, packet), fluid in zip(packets[2:], ("petroleum-gas", "water"), strict=True):
        _omit_installed_pipeline_pipes(client, surface, force, fluid, packet)


def _verify_deferred_sulfur_feed(client: RconClient, surface: str, force: str, feed: dict) -> None:
    source = tuple(feed["source"])
    xs, ys = zip(source, *feed["headers"], strict=True)
    taps, _, _ = chemical_survey.petroleum_pipes(
        client, surface, force, feed["refineries"], feed["headers"],
        (min(xs), min(ys)), (max(xs) + 1, max(ys) + 1),
    )
    if source in taps:
        return
    if tuple(feed["headers"][0]) in taps and not feed["reused"]:
        # An originally empty attachment remains legal while its own ghost is pending.
        key = ("pipe", (source[0] + 0.5, source[1] + 0.5))
        state = live_base.construction_entity_states(client, surface, force, [key]).get(key)
        occupied = live_base.occupied_tiles(
            client, surface, source, (source[0] + 1, source[1] + 1),
            ignore_exact={key: force} if state == "pending" else None,
        )
        if source not in occupied:
            return
    raise StuckError(
        f"deferred sulfur petroleum attachment at {source} is no longer on its verified segment",
        code="sulfur_petroleum_tap_unverified",
    )


def _nearest_crude_tile(foreign: list[dict], source: Point) -> tuple[int, int]:
    """Nearest already-routed crude tile for an extra pumpjack tap.

    Extra jacks join the trunk (or the refinery crude header) where it is
    closest instead of each running a full-length pipeline to the refinery.
    """
    crude = {
        tuple(tile) for segment in foreign
        if segment.get("fluid") == "crude-oil"
        for tile in segment.get("tiles", ())
    }
    if not crude:
        raise StuckError(
            f"extra pumpjack at {source} has no routed crude network to tap"
        )
    sx, sy = source
    return min(
        crude,
        key=lambda tile: (abs(tile[0] - sx) + abs(tile[1] - sy), tile),
    )


def _link_dive_tiles(
    segments: list[dict], hard: set[tuple[int, int]],
) -> set[tuple[int, int]]:
    """Blocked tiles a routed link's tunnels pass under (not water)."""
    buried: set[tuple[int, int]] = set()
    for segment in segments:
        for (ax, ay), (bx, by) in segment.get("tunnel_endpoints", ()):
            if ax == bx:
                step = 1 if by > ay else -1
                buried.update((ax, y) for y in range(ay + step, by, step))
            elif ay == by:
                step = 1 if bx > ax else -1
                buried.update((x, ay) for x in range(ax + step, bx, step))
    return buried & set(hard)


def _route_oil_fluid_link(
    source: Point, targets: list[Point], fluid: str, *,
    foreign: list[dict], hard: set[tuple[int, int]],
    terrain_water: set[tuple[int, int]], existing_tiles: list[Point],
) -> tuple[dict, list[dict], bool]:
    """Prefer a land route; dive under blockers before crossing water.

    Underground attempts bridge blocked hard tiles (poles, machines, planned footprints)
    with landfill-free pipe-to-ground spans -- a single-tile blocker costs
    one pair instead of a detour or a dead run (2026-09-05: the crude
    pipeline ended two runs on a mid-pass power pole). Water crossings stay
    last: landfill is more expensive than a dive.
    """
    failures = []
    # Expand the search only after the inexpensive land/dive attempts fail.
    # Water remains last; no placement occurs until a complete route validates.
    for margin, allow_dives, allow_water_crossing in _OIL_FLUID_ROUTE_ATTEMPTS:
        try:
            link, segments = plan_shortest_fluid_chain_link(
                source, targets, fluid, foreign=foreign, hard_tiles=hard,
                tunnelable_tiles=terrain_water, clearance=0, search_margin=margin,
                existing_tiles=existing_tiles, mixing_margin=True,
                prefer_spacing=True,
                allow_terrain_tunnels=allow_water_crossing,
                allow_dives=allow_dives,
            )
            return link, segments, allow_water_crossing
        except ValueError as error:
            failures.append(f"margin={margin} dives={allow_dives} water={allow_water_crossing}: {error}")
    raise ValueError("No bounded fluid route found; " + "; ".join(failures))


def _route_sulfur_links(
    petroleum_from: Point, sulfur_gas: Point, water_from: Point, sulfur_water: Point, *,
    taps: set[tuple[int, int]], trunk: set[tuple[int, int]],
    other_gas: set[tuple[int, int]], foreign: list[dict],
    hard: set[tuple[int, int]], terrain_water: set[tuple[int, int]],
    header_allowed: bool = True,
) -> tuple[Point, list[tuple[str, dict, list[dict], bool]]]:
    """Try nearby exposed taps, keeping the original header as a paired-route fallback."""
    def gas_segment(tiles):
        return {"fluid": "petroleum-gas", "separated_by_pump": False, "tiles": sorted(tiles)}

    sources = sorted(taps - {petroleum_from}, key=lambda tile: (math.dist(tile, sulfur_gas), tile))
    other_keepout = other_gas | {
        (x + dx, y + dy) for x, y in other_gas for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))
    }
    # Bound repeated searches when a nearby trunk is separated from sulfur by obstacles.
    last_error = "no legal plain petroleum tap or clear refinery attachment"
    for source in [*sources[:8], *([petroleum_from] if header_allowed else [])]:
        gas_hard = (hard | trunk | other_keepout) - {source, sulfur_gas}
        try:
            gas, gas_segments, gas_water = _route_oil_fluid_link(
                source, [sulfur_gas], "petroleum-gas", foreign=[*foreign, gas_segment(trunk)],
                hard=gas_hard, terrain_water=terrain_water,
                existing_tiles=[source] if source in taps else [],
            )
            water, water_segments, water_crossing = _route_oil_fluid_link(
                water_from, [sulfur_water], "water",
                foreign=[*foreign, *gas_segments, gas_segment(trunk | other_gas)],
                hard=hard, terrain_water=terrain_water, existing_tiles=[water_from],
            )
        except ValueError as error:
            last_error = str(error)
            continue
        return source, [
            (_SULFUR_PACKETS[2], gas, gas_segments, gas_water),
            (_SULFUR_PACKETS[3], water, water_segments, water_crossing),
        ]
    raise ValueError(last_error)


def _district_pumpjacks(
    client: RconClient, surface: str, anchor: Point, radius: float | None = None, *,
    force: str | None = None,
) -> tuple[list[Point], int]:
    """Live pumpjack positions near `anchor`, plus unbuilt pumpjack ghosts.

    One survey answers both capacity (real jacks within ``radius``, default
    DISTRICT_JACK_RADIUS) and in-flight work (ghosts mean a previous expansion
    is still constructing: wait, don't duplicate it).
    """
    radius = DISTRICT_JACK_RADIUS if radius is None else radius
    force_filter = "" if force is None else ",force=" + json.dumps(force)
    ghost_radius = 400.0 if force is None else radius
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local ax,ay=" + str(anchor[0]) + "," + str(anchor[1]) + ";"
        "local real={};local ghosts=0;"
        "for _,e in pairs(s.find_entities_filtered{name='pumpjack'" + force_filter + "}) do "
        "local dx,dy=e.position.x-ax,e.position.y-ay;"
        "if dx*dx+dy*dy<=" + str(radius ** 2) + " then "
        "real[#real+1]=e.position.x..','..e.position.y end end;"
        "for _,e in pairs(s.find_entities_filtered{type='entity-ghost'" + force_filter + "}) do "
        "if e.ghost_name=='pumpjack' then "
        "local dx,dy=e.position.x-ax,e.position.y-ay;"
        "if dx*dx+dy*dy<=" + str(ghost_radius ** 2) + " then ghosts=ghosts+1 end end end;"
        "rcon.print(table.concat(real,';')..'|'..ghosts)"
    )
    raw = live_base.run_silent_command(client, lua).strip()
    positions: list[Point] = []
    ghost_count = 0
    head, _, tail = raw.partition("|")
    for record in head.split(";"):
        if not record:
            continue
        try:
            x, y = record.split(",", 1)
            positions.append((float(x), float(y)))
        except (ValueError, TypeError):
            continue
    try:
        ghost_count = int(tail or 0)
    except ValueError:
        ghost_count = 0
    return positions, ghost_count


def _crude_patch_grid(
    client: RconClient, surface: str, center: Point, radius: float = 400.0,
) -> dict[tuple[int, int], int]:
    """Crude tile counts per 50-tile cell around `center` (one survey)."""
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local cx,cy=" + str(center[0]) + "," + str(center[1]) + ";"
        "local r=" + str(radius) + ";local counts={};"
        "for _,e in pairs(s.find_entities_filtered{name='crude-oil',"
        "area={{cx-r,cy-r},{cx+r,cy+r}}}) do "
        "local k=math.floor(e.position.x/50)..','..math.floor(e.position.y/50);"
        "counts[k]=(counts[k] or 0)+1 end;"
        "local out={};for k,v in pairs(counts) do out[#out+1]=k..':'..v end;"
        "rcon.print(table.concat(out,'|'))"
    )
    grid: dict[tuple[int, int], int] = {}
    for record in live_base.run_silent_command(client, lua).strip().split("|"):
        if not record or ":" not in record:
            continue
        try:
            key, raw_count = record.split(":", 1)
            x, y = key.split(",", 1)
            grid[(int(x), int(y))] = int(raw_count)
        except (ValueError, TypeError):
            continue
    return grid


def _pick_remote_crude_cell(
    grid: dict[tuple[int, int], int], near: Point,
    used: set[tuple[int, int]],
) -> tuple[int, int] | None:
    """Biggest unused crude patch cell, nearest wins ties.

    Pure function over the grid survey: biggest patch first (fewer pipelines
    for the same crude), skipping cells already serving jacks and cells that
    previously refused expansion. Lone tiles qualify; the spot search bounds
    what actually builds.
    """
    options = [
        (count, cell) for cell, count in grid.items()
        if cell not in used and cell not in _CRUDE_EXPANSION_FAILED_CELLS
    ]
    if not options:
        return None
    options.sort(
        key=lambda entry: (
            -entry[0],
            (entry[1][0] * 50 - near[0]) ** 2
            + (entry[1][1] * 50 - near[1]) ** 2,
        ),
    )
    return options[0][1]


def _expand_remote_crude_if_starved(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    service_stage: ServiceStage, emit: Callable[[str], None],
    plastic_chest: Point, *, crude_target: float | None = None,
    district_jacks: tuple[list[Point], int] | None = None, jack_radius: float | None = None,
    crude_to: Point | None = None, foreign_networks: Sequence[dict] = (),
) -> bool:
    """Add one remote patch of pumpjacks when plastic idles for lack of crude.

    Best-effort and never fatal: surveys are gated behind idle plants, one
    patch builds at a time (ghosts in flight defer), failures are remembered
    per cell, and material shortages ride the normal queue. Each expansion
    that lands raises district capacity toward the refinery draw.  True only
    when an expansion was submitted.

    scale_oil passes its own ``crude_target`` (20 crude/s per standing
    refinery), its opening-row ``crude_to``, and its own pumpjack survey.
    """
    target = OPENING_CRUDE_TARGET_PER_SECOND if crude_target is None else float(crude_target)
    try:
        if district_jacks is None:
            plastic_line = live_base.find_line(
                client, surface, force, "plastic-bar", "chemical-plant",
            )
            if plastic_line is None or plastic_line.working_count > 0:
                return False
            jacks, ghosts = _district_pumpjacks(client, surface, plastic_chest)
        else:
            jacks, ghosts = district_jacks
        if ghosts > 0:
            emit("  OIL EXPANSION WAIT: pumpjack ghosts still constructing")
            return False
        capacity = len(jacks) * ESTIMATED_CRUDE_PER_PUMPJACK
        if capacity >= target:
            return False
        if crude_to is None:
            refinery_recipe, refinery_positions = _opening_refinery_line(client, bridge, surface, force)
            if not refinery_positions:
                return False
            origin, refinery_direction, refinery_mirror = _recover_fluid_row_layout(
                client, surface, refinery_recipe, refinery_positions,
            )
            crude_to = oriented_header_attachment(
                refinery_recipe, "crude-oil", len(refinery_positions), origin,
                direction=refinery_direction, mirror=refinery_mirror,
            )["attach"]
        grid = (_crude_patch_grid(client, surface, plastic_chest) if jack_radius is None
                else _crude_patch_grid(client, surface, plastic_chest, radius=jack_radius))
        used = {
            (math.floor(x / 50), math.floor(y / 50)) for x, y in jacks
        }
        cell = _pick_remote_crude_cell(grid, plastic_chest, used)
        if cell is None:
            emit("  OIL EXPANSION WAIT: no unused crude patch in survey range")
            return False
        cell_centre = (cell[0] * 50.0 + 25.0, cell[1] * 50.0 + 25.0)
        tiles = _crude_patch_tiles(client, surface, cell_centre, radius=60.0)
        if jack_radius is not None:
            tiles = [tile for tile in tiles if math.dist(tile, plastic_chest) <= jack_radius]
        try:
            placement_blocked = live_base.occupied_tiles(
                client, surface,
                (min(x for x, _ in tiles) - 4, min(y for _, y in tiles) - 4),
                (max(x for x, _ in tiles) + 5, max(y for _, y in tiles) + 5),
                include_resources=False, include_clutter=True,
            ) if tiles else set()
        except Exception:
            placement_blocked = set()
        spots = extra_pumpjack_spots(
            tiles, None, crude_to,
            draw_per_second=max(1.0, target - capacity),
            max_jacks=6,
            blocked_tiles=placement_blocked,
        )
        if not spots:
            _CRUDE_EXPANSION_FAILED_CELLS.add(cell)
            emit(
                f"  OIL EXPANSION WAIT: patch {cell} holds no pumpjack spot"
            )
            return False
        outputs = [site["output"] for site in spots]
        source = strip_local_power(
            generate_pumpjack_source(spots, outputs), remove_substations=False,
        )
        links: list[tuple[str, dict]] = []
        foreign = list(foreign_networks)
        endpoints = [crude_to, *outputs]
        margin = 24
        upper_padding = margin
        if district_jacks is not None:
            margin = max(attempt[0] for attempt in _OIL_FLUID_ROUTE_ATTEMPTS)
            # The router includes its outermost grid tile. The survey needs its far edge.
            upper_padding = margin + 1
        lo = (min(x for x, _ in endpoints) - margin, min(y for _, y in endpoints) - margin)
        hi = (max(x for x, _ in endpoints) + upper_padding, max(y for _, y in endpoints) + upper_padding)
        try:
            hard = live_base.occupied_tiles(
                client, surface, lo, hi, include_water=False,
            )
            terrain_water = live_base.water_tiles(client, surface, lo, hi)
        except Exception:
            if district_jacks is not None:
                raise
            hard, terrain_water = set(), set()
        if district_jacks is not None:
            hard |= _planned_hard_tiles(source)
            hard -= {(math.floor(x), math.floor(y)) for x, y in endpoints}
        try:
            for index, output in enumerate(outputs):
                link, segments, _crossed = _route_oil_fluid_link(
                    output, [crude_to], "crude-oil", foreign=foreign,
                    hard=set(hard), terrain_water=set(terrain_water),
                    existing_tiles=[output],
                )
                links.append((f"chemical_crude_expansion_{index}", link))
                foreign.extend(segments)
        except ValueError as error:
            _CRUDE_EXPANSION_FAILED_CELLS.add(cell)
            emit(f"  OIL EXPANSION WAIT: crude unroutable from {cell}: {error}")
            return False
        _submit_oil_cell_packets(
            client, bridge, surface, force,
            [(name, link) for name, link in links]
            + [(f"chemical_crude_expansion_machines", source)],
            emit,
        )
        machines = _positions(source, "pumpjack")
        area = _area(source)
        try:
            substation_position = _substation(source)
        except Exception:
            substation_position = None
        if substation_position is None:
            try:
                substation_position = live_base.nearest_powered_pole(
                    client, surface, force, machines[0],
                )
            except Exception:
                substation_position = None
        service_stage(
            client, bridge, surface, force,
            f"remote crude {cell}", machines[0], area,
            substation_position if substation_position is not None else machines[0],
            machines, emit,
        )
        emit(
            f"  OIL EXPANSION: {len(spots)} pumpjack(s) on patch {cell} "
            f"toward {target:.0f}/s crude"
        )
        return True
    except Exception as error:
        if district_jacks is not None:
            raise
        emit(f"  OIL EXPANSION WAIT: {type(error).__name__}: {error}")
        return False


def ensure_oil_cell(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    reference: Point, service_stage: ServiceStage,
    emit: Callable[[str], None], *, target_output: str = "sulfur",
) -> dict[str, Point] | None:
    if target_output not in {"plastic-bar", "sulfur"}:
        raise ValueError(f"unsupported oil-cell output {target_output!r}")
    store = OilTransactionStore.for_bridge(bridge, surface, force)
    transaction = store.load() if store is not None else None
    # A producing chest does not prove remaining packets/services completed.
    if transaction is not None and not transaction["complete"]:
        return _resume_opening_oil_cell(
            client, bridge, surface, force, service_stage, emit,
            transaction, store, target_output,
        )
    # A recorded, incomplete sulfur branch is this district's own construction
    # in flight (e.g. its water pipeline refused for pipe). Resume its packets
    # even while its half-built machines are idle: deferring on them would
    # never reach the retry that names the actual gap.
    sulfur_pending = target_output == "sulfur" and _load_scale_oil_record(
        _scale_oil_record_path(bridge, surface, force),
    ).get("deferred_sulfur", {}).get("complete") is False
    from orchestrator.session_config import active_session_config

    cfg = active_session_config()
    existing = _existing_outputs(
        client, surface, force, ("sulfur",) if sulfur_pending else (),
        **({"bridge": bridge} if cfg and cfg.exclude_science_feedstock_chemical else {}),
    ) or {}
    if sulfur_pending:
        if "sulfur" not in existing:
            emit("  SULFUR STAGE RESUME: retrying the owned deferred sulfur packets")
        return _extend_sulfur_stage(
            client, bridge, surface, force, service_stage, emit, existing,
        )
    if target_output in existing:
        # A built output chest outside every logistic network supplies
        # nothing no matter how healthy its machines are (2026-09-04: the
        # plastic provider sat 28 tiles from its port). Re-check on every
        # visit; already-covered chests cost one survey and no action.
        ensure_logistic_coverage(
            client, bridge, surface, force, list(existing.values()), emit,
        )
        _expand_remote_crude_if_starved(
            client, bridge, surface, force, service_stage, emit,
            existing["plastic-bar"] if "plastic-bar" in existing
            else next(iter(existing.values())),
        )
        return existing
    if target_output == "sulfur" and "plastic-bar" in existing:
        emit(
            "  CHEMICAL LADDER: plastic is healthy; attaching the deferred "
            "sulfur and water branch"
        )
        return _extend_sulfur_stage(
            client, bridge, surface, force, service_stage, emit, existing,
        )
    if transaction is None:
        intent = _plan_opening_oil_cell(
            client, bridge, surface, force, reference, service_stage, emit,
            target_output=target_output,
        )
        if intent is None:
            return None
        transaction = {"intent": intent, "complete": False}
        if store is not None:
            store.save(intent, complete=False)
            emit("  OIL TRANSACTION: persisted opening district before packet release")
    return _resume_opening_oil_cell(
        client, bridge, surface, force, service_stage, emit,
        transaction, store, target_output,
    )


def _inset_refinery_candidates(
    client: RconClient, surface: str, recipe: str, district_origin: tuple[int, int],
    row_tiles: set[tuple[int, int]], row_center: Point,
    terminals: dict[str, list[Point]], survey_points: Sequence[Point],
    prior_blocked: set[tuple[int, int]],
) -> tuple[list[FluidLayoutCandidate], set[tuple[int, int]]]:
    """Bounded fallback for a corner-anchored row whose eight transforms all collide.

    The opening row is generated at the district's corner, so a rotation about
    its own centre can spill outside the surveyed clear box.  Clamp that centre
    (then try the district centre) so the row's largest extent fits inside,
    survey the whole district, and keep only transforms wholly inside it.
    """
    ox, oy = district_origin
    width, height = _OIL_DISTRICT_SIZE
    extent = max(
        max(x for x, _ in row_tiles) - min(x for x, _ in row_tiles) + 1,
        max(y for _, y in row_tiles) - min(y for _, y in row_tiles) + 1,
    )
    half = extent / 2 + 1

    def clamp(value: float, low: float, span: int) -> float:
        lo, hi = low + half, low + span - half
        return low + span / 2 if lo > hi else min(max(value, lo), hi)

    centres = [(clamp(row_center[0], ox, width), clamp(row_center[1], oy, height)),
               (ox + width / 2, oy + height / 2)]
    try:
        points = [*survey_points, (ox, oy), (ox + width, oy + height)]
        live = set(live_base.occupied_tiles(
            client, surface,
            (min(x for x, _ in points) - 24, min(y for _, y in points) - 24),
            (max(x for x, _ in points) + 24, max(y for _, y in points) + 24),
            include_water=False,
        ))
    except Exception:
        return [], set()  # An unsurveyed district is never treated as clear.
    blocked = live | prior_blocked
    for centre in dict.fromkeys(centres):
        inside = [
            candidate for candidate in oriented_fluid_row_candidates(
                recipe, OPENING_REFINERY_COUNT, centre, terminals,
                blocked_tiles=blocked,
            )
            if all(ox <= x < ox + width and oy <= y < oy + height
                   for x, y in occupied_tile_indices([("inset-refinery", candidate.plan)]))
        ]
        if inside:
            return inside, live
    return [], live


def _plan_opening_oil_cell(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    reference: Point, service_stage: ServiceStage,
    emit: Callable[[str], None], *, target_output: str,
) -> dict | None:
    """Freeze all construction geometry before releasing any oil packet."""
    include_sulfur = target_output == "sulfur"
    oil = live_base.nearest_resource(client, surface, "crude-oil", reference)
    if oil is None:
        raise StuckError("No crude-oil patch found within the local 400-tile search")
    oil_pos = oil[0]
    cell = _find_oil_cell_site(client, surface, oil_pos)
    if cell is None:
        raise StuckError("No ore-free 64x44 area found near the crude-oil source")
    ox, oy = round(cell[0]), round(cell[1])
    width, height = _OIL_DISTRICT_SIZE
    cell_centre = (ox + width / 2, oy + height / 2)
    coal = ensure_coal_mine(
        client, bridge, surface, force, cell_centre, service_stage, emit,
        prefer_nearest_patch=True,
    )
    if coal is None:
        return None
    plastic_site = _find_plastic_site(client, surface, cell_centre, coal)
    if plastic_site is None:
        raise StuckError(
            "No ore-free 12x12 plastic site found between the local coal mine "
            "and oil refinery"
        )
    px, py = round(plastic_site[0]), round(plastic_site[1])
    water = chemical_survey.nearest_offshore_pump_site(
        client, surface, cell_centre,
    )
    if water is None:
        raise StuckError("No buildable straight shoreline found near the oil cell")
    try:
        patch_tiles = _crude_patch_tiles(client, surface, oil_pos)
    except Exception:
        patch_tiles = []
    # A crude tile is only the required resource overlap.  Survey the complete
    # 3x3 body before choosing a well, so a nearby pole, pipe, water tile, or
    # clutter cannot poison the all-or-nothing source packet.
    patch_points = [oil_pos, *patch_tiles]
    try:
        pumpjack_blocked = live_base.occupied_tiles(
            client, surface,
            (min(x for x, _ in patch_points) - 4, min(y for _, y in patch_points) - 4),
            (max(x for x, _ in patch_points) + 5, max(y for _, y in patch_points) + 5),
            include_resources=False, include_clutter=True,
        )
    except Exception:
        pumpjack_blocked = set()
    pumpjack_sites = pumpjack_sites_for_patch(
        patch_tiles, oil_pos, cell_centre, blocked_tiles=pumpjack_blocked,
    )
    if not pumpjack_sites:
        raise StuckError("No legal pumpjack footprint on the selected crude-oil patch")
    oil_site, *extra_sites = pumpjack_sites
    if extra_sites:
        emit(
            f"  OIL DISTRICT: {len(pumpjack_sites)} pumpjacks to saturate the "
            f"{REFINERY_CRUDE_DRAW_PER_SECOND:.0f}/s refinery draw "
            f"({len(patch_tiles)} crude tiles surveyed)"
        )
    emit(
        f"  OIL DISTRICT: plastic at {(px, py)} between refinery "
        f"{cell_centre} and local coal belt {coal}"
    )
    refinery_recipe = oil_processing_recipe(0)
    plastic = generate_fluid_machine_row("plastic-bar", OPENING_PLASTIC_COUNT, px, py)
    plastic_gas = header_attachment(
        "plastic-bar", "petroleum-gas", 2, px, py,
    )["attach"]
    normal_refinery = generate_fluid_machine_row(
        refinery_recipe, OPENING_REFINERY_COUNT, ox, oy,
    )
    normal_tiles = occupied_tile_indices([("normal-refinery", normal_refinery)])
    refinery_center = (
        (min(x for x, _ in normal_tiles) + max(x for x, _ in normal_tiles) + 1) / 2,
        (min(y for _, y in normal_tiles) + max(y for _, y in normal_tiles) + 1) / 2,
    )
    layout_points = [oil_site["output"], plastic_gas, *normal_tiles]
    try:
        live_layout_blocked = live_base.occupied_tiles(
            client, surface,
            (
                min(x for x, _ in layout_points) - 24,
                min(y for _, y in layout_points) - 24,
            ),
            (
                max(x for x, _ in layout_points) + 24,
                max(y for _, y in layout_points) + 24,
            ),
            include_water=False,
        )
        layout_surveyed = True
    except Exception:
        live_layout_blocked = set()
        layout_surveyed = False
    planned_blocked = _planned_hard_tiles(plastic)
    for site in pumpjack_sites:
        planned_blocked |= footprint_tile_indices(
            tuple(site["position"]), ENTITY_FOOTPRINTS["pumpjack"],
        )
    layout_blocked = set(live_layout_blocked) | planned_blocked
    refinery_terminals = {
        "crude-oil": [oil_site["output"]],
        "petroleum-gas": [plastic_gas],
    }
    refinery_candidates = oriented_fluid_row_candidates(
        refinery_recipe, OPENING_REFINERY_COUNT, refinery_center,
        refinery_terminals, blocked_tiles=layout_blocked,
    )
    if not refinery_candidates and layout_surveyed:
        refinery_candidates, inset_blocked = _inset_refinery_candidates(
            client, surface, refinery_recipe, (ox, oy), normal_tiles,
            refinery_center, refinery_terminals, layout_points, layout_blocked,
        )
        if refinery_candidates:
            live_layout_blocked = set(live_layout_blocked) | inset_blocked
            emit(
                f"  OIL LAYOUT: corner row {refinery_center} collides in all "
                f"orientations; re-centred inside the clear district at "
                f"{refinery_candidates[0].origin}"
            )
    if not refinery_candidates:
        raise StuckError("No legal rotated or mirrored oil-refinery layout")
    refinery_choice = refinery_candidates[0]
    refinery = refinery_choice.plan
    (refinery_ox, refinery_oy) = refinery_choice.origin
    refinery_direction = refinery_choice.direction
    refinery_mirror = refinery_choice.mirror
    crude_to = refinery_choice.attachments["crude-oil"]
    petroleum_from = refinery_choice.attachments["petroleum-gas"]
    try:
        paired_growth = oriented_compact_paired_fluid_block(
            refinery_recipe, 2 * OPENING_REFINERY_COUNT,
            refinery_choice.origin, direction=refinery_choice.direction,
            mirror=refinery_choice.mirror,
        )
        opening_tiles = occupied_tile_indices([("opening-refinery", refinery)])
        growth_tiles = occupied_tile_indices([("paired-growth", paired_growth.plan)])
        refinery["reserved_tiles"] = [
            list(tile) for tile in sorted(growth_tiles - opening_tiles)
        ]
    except ValueError:
        refinery["reserved_tiles"] = []
    emit(
        f"  OIL LAYOUT: {refinery_choice.shape} {refinery_direction}"
        f"{'/' + refinery_mirror if refinery_mirror else ''} refinery row selected; "
        f"estimated pipe bill={refinery_choice.pipe_tiles}, "
        f"poles={refinery_choice.pole_count}, land={refinery_choice.occupied_tiles}, "
        f"expansion seam={refinery_choice.expansion_seam_tiles}"
    )
    emit(
        f"  OIL DISTRICT: chemical processing at "
        f"{(refinery_ox, refinery_oy)} near crude source {oil_pos}; "
        f"pumpjack faces {oil_site['direction']} toward its local pipe"
    )
    plastic_tiles = occupied_tile_indices([("normal-plastic", plastic)])
    plastic_center = (
        (min(x for x, _ in plastic_tiles) + max(x for x, _ in plastic_tiles) + 1) / 2,
        (min(y for _, y in plastic_tiles) + max(y for _, y in plastic_tiles) + 1) / 2,
    )
    plastic_blocked = set(live_layout_blocked) | _planned_hard_tiles(refinery)
    for site in pumpjack_sites:
        plastic_blocked |= footprint_tile_indices(
            tuple(site["position"]), ENTITY_FOOTPRINTS["pumpjack"],
        )
    plastic_candidates = oriented_fluid_row_candidates(
        "plastic-bar", OPENING_PLASTIC_COUNT, plastic_center,
        {"petroleum-gas": [petroleum_from]},
        blocked_tiles=plastic_blocked,
    )
    if not plastic_candidates:
        raise StuckError("No legal rotated or mirrored plastic-bar layout")
    plastic_choice = plastic_candidates[0]
    plastic = plastic_choice.plan
    plastic_gas = plastic_choice.attachments["petroleum-gas"]
    plastic_flow_direction = transform_direction(
        "east", direction=plastic_choice.direction, mirror=plastic_choice.mirror,
    )
    emit(
        f"  OIL LAYOUT: {plastic_choice.shape} {plastic_choice.direction}"
        f"{'/' + plastic_choice.mirror if plastic_choice.mirror else ''} plastic row selected; "
        f"estimated pipe bill={plastic_choice.pipe_tiles}, "
        f"poles={plastic_choice.pole_count}, land={plastic_choice.occupied_tiles}"
    )
    refinery_east = max(
        action["position"]["x"]
        for phase in refinery["phases"] for action in phase["actions"]
    )
    refinery_south = max(
        action["position"]["y"]
        for phase in refinery["phases"] for action in phase["actions"]
    )
    sulfur_ox, sulfur_oy = round(refinery_east) + 10, round(refinery_south) + 6
    sulfur = generate_fluid_machine_row("sulfur", 2, sulfur_ox, sulfur_oy)
    crude_source = generate_pumpjack_source(
        pumpjack_sites, [site["output"] for site in pumpjack_sites],
    )
    water_source = generate_offshore_pump_source([water], [water["output"]])
    plans = [
        strip_local_power(plan, remove_substations=False)
        for plan in (crude_source, water_source, refinery, plastic, sulfur)
    ]
    crude_source, water_source, refinery, plastic, sulfur = plans
    active_plans = plans if include_sulfur else plans[:-1]
    plastic_feed = _direct_single_belt_feed(
        plastic, "coal", plastic_flow_direction,
    )
    _publish_output_chest(plastic)
    _publish_output_chest(sulfur)

    sulfur_gas = header_attachment("sulfur", "petroleum-gas", 2, sulfur_ox, sulfur_oy)["attach"]
    sulfur_water = header_attachment("sulfur", "water", 2, sulfur_ox, sulfur_oy)["attach"]
    endpoints = [oil_site["output"], water["output"], crude_to, petroleum_from,
                 plastic_gas]
    if include_sulfur:
        endpoints.extend((sulfur_gas, sulfur_water))
    margin = 24
    hard = live_base.occupied_tiles(
        client, surface,
        (min(x for x, _ in endpoints) - margin, min(y for _, y in endpoints) - margin),
        (max(x for x, _ in endpoints) + margin, max(y for _, y in endpoints) + margin),
        include_water=False,
    )
    hard |= _planned_hard_tiles(*active_plans)
    terrain_water = live_base.water_tiles(
        client, surface,
        (min(x for x, _ in endpoints) - margin, min(y for _, y in endpoints) - margin),
        (max(x for x, _ in endpoints) + margin, max(y for _, y in endpoints) + margin),
    )
    terrain_water -= hard
    endpoint_tiles = {(math.floor(x), math.floor(y)) for x, y in endpoints}
    terrain_water -= endpoint_tiles
    hard -= endpoint_tiles
    # Water is hard for surface pipes, but a narrow contiguous patch may be
    # crossed by a paired pipe-to-ground span. Wider water remains a route
    # obstacle and must be detoured around.
    foreign = (
        [
            {
                "fluid": "crude-oil",
                "separated_by_pump": False,
                "tiles": [oil_site["output"]],
            },
            {
                "fluid": "water",
                "separated_by_pump": False,
                "tiles": [water["output"]],
            },
        ]
        + oriented_fluid_network_segments(
            refinery_recipe, OPENING_REFINERY_COUNT,
            (refinery_ox, refinery_oy),
            direction=refinery_direction, mirror=refinery_mirror,
        )
        + oriented_fluid_network_segments(
            "plastic-bar", OPENING_PLASTIC_COUNT, plastic_choice.origin,
            direction=plastic_choice.direction, mirror=plastic_choice.mirror,
        )
        + (
            fluid_network_segments("sulfur", 2, sulfur_ox, sulfur_oy)
            if include_sulfur else []
        )
    )
    links: list[tuple[str, dict]] = []
    # The first jack owns the trunk to the refinery; every extra jack taps
    # the nearest crude tile (trunk or header) with targets=None resolved
    # after the trunk exists. Separate full-length pipelines per jack wasted
    # pipe, crossed each other oddly, and left jacks unconnected when their
    # packet died (2026-09-05: two of three jacks sat on lone stub pipes).
    requested_links = [
        (
            "chemical_crude_pipeline", oil_site["output"], [crude_to],
            "crude-oil", [oil_site["output"]],
        ),
        *(
            (
                f"chemical_crude_pipeline_{index}", site["output"], None,
                "crude-oil", [site["output"]],
            )
            for index, site in enumerate(extra_sites, start=2)
        ),
        (
            "chemical_plastic_petroleum_pipeline", petroleum_from,
            [plastic_gas], "petroleum-gas", [],
        ),
    ]
    for link_name, source, targets, fluid, existing_tiles in requested_links:
        if targets is None:
            targets = [_nearest_crude_tile(foreign, source)]
            emit(
                f"  FLUID ROUTE: {link_name} taps the crude trunk at "
                f"{targets[0]} instead of running to the refinery"
            )
        try:
            link, segments, crossed_water = _route_oil_fluid_link(
                source, targets, fluid, foreign=foreign, hard=hard,
                terrain_water=terrain_water, existing_tiles=existing_tiles,
            )
            links.append((link_name, link))
            foreign.extend(segments)
            dives = _link_dive_tiles(segments, hard)
            if dives:
                emit(
                    f"  FLUID ROUTE: {fluid} dives under "
                    f"{len(dives)} blocked tile(s) with pipe-to-ground "
                    "instead of detouring"
                )
            if crossed_water:
                emit(
                    f"  FLUID ROUTE: {fluid} has no bounded land detour; "
                    "using a water crossing with landfill endpoints"
                )
        except ValueError as error:
            raise StuckError(
                f"{fluid} cannot be routed from {source} to {targets}: {error}"
            ) from error
    if include_sulfur:
        # The preceding plastic packet is one connected route. Only the
        # plain pipes it actually places expose a new branch connection.
        plastic_link = links[-1][1]
        taps = {(math.floor(x), math.floor(y)) for x, y in _positions(plastic_link, "pipe")}
        trunk = _link_corridor_tiles([links[-1]])
        try:
            _, sulfur_routes = _route_sulfur_links(
                petroleum_from, sulfur_gas, water["output"], sulfur_water,
                taps=taps, trunk=trunk, other_gas=set(), foreign=foreign,
                hard=hard, terrain_water=terrain_water,
            )
        except ValueError as error:
            raise StuckError(f"fluids cannot be routed to the opening sulfur stage: {error}") from error
        for name, link, segments, crossed_water in sulfur_routes:
            links.append((name, link))
            dives = _link_dive_tiles(segments, hard)
            if dives:
                emit(f"  FLUID ROUTE: {segments[0]['fluid']} dives under {len(dives)} blocked tile(s) with pipe-to-ground instead of detouring")
            if crossed_water:
                emit(f"  FLUID ROUTE: {segments[0]['fluid']} has no bounded land detour; using a water crossing with landfill endpoints")
    route = preflight_ingredient_transport(
        client, surface, force, "plastic-bar", "coal", coal, plastic_feed, 2,
        max_belt_route_tiles=_CHEMICAL_BELT_ROUTE_LIMIT,
        additional_blocked=planned_footprint_tiles(
            _merge(*active_plans, *(link for _name, link in links))
        ),
        mode="belt", destination_is_belt=True,
        destination_belt_direction=plastic_flow_direction,
    )
    if route is None:
        raise StuckError("plastic coal route unexpectedly selected logistics")
    coal_actions, coal_belt_type = route
    coal_plan = {"phases": [{
        "name": "bridge_coal_to_plastic-bar", "actions": coal_actions,
    }]}
    split_plans = [_split_plan_power(plan) for plan in plans]
    power_plan = _merge(*(
        power for power, _construction in
        (split_plans if include_sulfur else split_plans[:-1])
    ))
    unpowered = [construction for _power, construction in split_plans]
    crude_source_stage, water_source_stage, refinery_stage, plastic_stage, sulfur_stage = (
        unpowered
    )
    link_packets = dict(links)
    packets = [
        ("chemical_coal_belt", coal_plan),
        ("chemical_power_backbone", power_plan),
        (
            "chemical_refinery_and_plastic_machines",
            _merge(water_source_stage, crude_source_stage, refinery_stage, plastic_stage),
        ),
        ("chemical_crude_pipeline", link_packets["chemical_crude_pipeline"]),
        *(
            (link_name, link_packets[link_name])
            for link_name in sorted(link_packets)
            if link_name.startswith("chemical_crude_pipeline_")
        ),
        (
            "chemical_plastic_petroleum_pipeline",
            link_packets["chemical_plastic_petroleum_pipeline"],
        ),
    ]
    if include_sulfur:
        packets.extend((
            (
            "chemical_sulfur_machines",
            sulfur_stage,
            ),
            (
            "chemical_sulfur_petroleum_pipeline",
            link_packets["chemical_sulfur_petroleum_pipeline"],
            ),
            (
            "chemical_sulfur_water_pipeline",
            link_packets["chemical_sulfur_water_pipeline"],
            ),
        ))
    return {
        "target_output": target_output, "plans": plans, "links": links,
        "packets": packets, "coal": coal, "coal_belt_type": coal_belt_type,
        "coal_actions": coal_actions,
    }


def _resume_opening_oil_cell(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    service_stage: ServiceStage, emit: Callable[[str], None],
    transaction: dict, store: OilTransactionStore | None, target_output: str,
) -> dict[str, Point] | None:
    intent = transaction["intent"]
    emit("  OIL TRANSACTION: replaying reserved opening packets through live validation")
    outputs = _execute_opening_oil_cell(
        client, bridge, surface, force, service_stage, emit, intent,
    )
    if store is not None:
        store.save(intent, complete=True)
    if target_output == "sulfur" and "sulfur" not in outputs:
        return _extend_sulfur_stage(
            client, bridge, surface, force, service_stage, emit, outputs,
        )
    return outputs


def _execute_opening_oil_cell(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    service_stage: ServiceStage, emit: Callable[[str], None], intent: dict,
) -> dict[str, Point]:
    """Retry exact plans; never skip legality, materials, coverage or health."""
    plans, links, packets = intent["plans"], intent["links"], intent["packets"]
    crude_source, water_source, refinery, plastic, sulfur = plans
    coal, coal_actions = tuple(intent["coal"]), intent["coal_actions"]
    coal_belt_type = intent["coal_belt_type"]
    include_sulfur = intent["target_output"] == "sulfur"
    active_plans = plans if include_sulfur else plans[:-1]
    _submit_oil_cell_packets(
        client, bridge, surface, force, packets, emit,
        after_packet=lambda name: (
            _connect_oil_cell_power(
                client, bridge, surface, force, active_plans, emit,
                reserved_tiles=_oil_cell_power_reserve_tiles(active_plans, links),
            )
            if name == "chemical_power_backbone" else None
        ),
        spine=[name for name, _plan in packets if not name.startswith(_OPENING_DOWNSTREAM_PACKET_PREFIX)],
    )

    service_plans = [
        ("crude-oil source", crude_source, "pumpjack"),
        ("water source", water_source, "offshore-pump"),
        ("oil refinery", refinery, "oil-refinery"),
        ("plastic-bar stage", plastic, "chemical-plant"),
    ]
    if include_sulfur:
        service_plans.append(("sulfur stage", sulfur, "chemical-plant"))
    for name, plan, machine in service_plans:
        machines = _positions(plan, machine)
        service_stage(
            client, bridge, surface, force, name, machines[0], _area(plan),
            _substation(plan), machines, emit,
            logistic_chest_positions=_logistic_chest_positions(plan),
        )
    _service_reserved_coal_mine(
        client, bridge, surface, force, coal, service_stage, emit,
    )
    coal_belt_tiles = sum(
        1 for action in coal_actions
        if "transport-belt" in action.get("entity", "")
    )
    coal_grace = transport_grace_seconds(coal_belt_type, coal_belt_tiles)
    emit(
        f"  plastic-bar: coal arrives by local {coal_belt_type} "
        f"({coal_belt_tiles} belt tiles from {coal})"
    )
    # Providers must sit inside a live logistic network, not merely inside
    # construction reach (see the early-return recheck above) -- and before
    # health is measured, so an unreachable chest cannot masquerade as an
    # unhealthy machine. Verify while power and ports are fresh.
    output_plans = {"plastic-bar": plastic}
    if include_sulfur:
        output_plans["sulfur"] = sulfur
    outputs = {recipe: _provider(plan) for recipe, plan in output_plans.items()}
    ensure_logistic_coverage(client, bridge, surface, force, list(outputs.values()), emit)

    def backed_up_delivery(recipe, provider, positions):
        line = live_base.find_line(
            client, surface, force, recipe, "chemical-plant", include_ghosts=False,
        )
        delivered = (
            line is not None and all(position in line.machine_positions for position in positions)
            and live_base.passive_provider_retirement_state(client, surface, force, provider) == "stocked"
            and live_base.logistic_network_ids(client, surface, [provider]).get(provider) is not None
            and live_base.chest_contents(client, surface, provider).get(recipe, 0) > 0
        )
        if delivered:
            emit(f"  OIL DELIVERY: backed-up {recipe} has stock at its served provider {provider}")
        return delivered

    for recipe, plan in output_plans.items():
        positions = _positions(plan, "chemical-plant")
        provider = outputs[recipe]
        stuck = _diagnose_machines(
            client, surface, positions, emit,
            grace_seconds=coal_grace, bridge=bridge, force=force,
            confirm_initial_full_output=lambda full: backed_up_delivery(recipe, provider, full),
        )
        if not stuck:
            continue
        full = [position for position, status in stuck if status == "full_output"]
        if full:
            if backed_up_delivery(recipe, provider, full):
                continue
            raise WorkStateSignal(
                f"Oil cell cannot verify delivery of backed-up {recipe} at {provider}",
                code="opening_oil_delivery_blocked", classification="intended_difficulty",
                state="supply_wait", details={"item": recipe, "provider": provider, "machines": stuck},
            )
        raise StuckError(f"oil cell built but {recipe} is not healthy: {stuck}")
    return outputs


def ensure_sulfuric_acid_cell(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    reference: Point, service_stage: ServiceStage,
    emit: Callable[[str], None],
) -> Point | None:
    """Build sulfuric acid as its own final chemical-bootstrap rung."""
    existing = live_base.find_line(
        client, surface, force, "sulfuric-acid", "chemical-plant",
    )
    if existing is not None and (
        existing.working_count > 0 or existing.produced_count > 0
    ):
        return existing.machine_positions[0]
    if existing is not None:
        from orchestrator.autonomous_builder import ProductionPrerequisiteDeferred

        raise ProductionPrerequisiteDeferred(
            "sulfuric-acid stage exists but has not produced; service its "
            "water, sulfur, iron, or power before opening another"
        )

    oil_outputs = ensure_oil_cell(
        client, bridge, surface, force, reference, service_stage, emit,
        target_output="sulfur",
    )
    if oil_outputs is None:
        return None
    sulfur_provider = oil_outputs["sulfur"]
    site = live_base.find_clear_area(
        client, surface, sulfur_provider, 18, 18, max_radius=80.0,
        avoid_resources=True, resource_clearance=5,
    )
    if site is None:
        raise StuckError("No ore-free 18x18 area found for sulfuric acid")
    ox, oy = round(site[0]), round(site[1])
    water = chemical_survey.nearest_offshore_pump_site(
        client, surface, (ox + 9.0, oy + 9.0),
    )
    if water is None:
        raise StuckError("No buildable straight shoreline found for acid water")

    acid = generate_fluid_machine_row("sulfuric-acid", 1, ox, oy)
    water_source = generate_offshore_pump_source([water], [water["output"]])
    _swap_infinity_chests(acid, {})
    plans = [
        strip_local_power(plan, remove_substations=False)
        for plan in (water_source, acid)
    ]
    water_source, acid = plans
    water_to = header_attachment(
        "sulfuric-acid", "water", 1, ox, oy,
    )["attach"]
    endpoints = [water["output"], water_to]
    margin = 24
    hard = live_base.occupied_tiles(
        client, surface,
        (min(x for x, _ in endpoints) - margin, min(y for _, y in endpoints) - margin),
        (max(x for x, _ in endpoints) + margin, max(y for _, y in endpoints) + margin),
        include_water=False,
    )
    hard |= _planned_hard_tiles(*plans)
    terrain_water = live_base.water_tiles(
        client, surface,
        (min(x for x, _ in endpoints) - margin, min(y for _, y in endpoints) - margin),
        (max(x for x, _ in endpoints) + margin, max(y for _, y in endpoints) + margin),
    )
    endpoint_tiles = {(math.floor(x), math.floor(y)) for x, y in endpoints}
    terrain_water -= hard | endpoint_tiles
    hard -= endpoint_tiles
    foreign = [
        {"fluid": "water", "separated_by_pump": False, "tiles": [water["output"]]},
        *fluid_network_segments("sulfuric-acid", 1, ox, oy),
    ]
    try:
        water_link, _segments, _crossed = _route_oil_fluid_link(
            water["output"], [water_to], "water", foreign=foreign, hard=hard,
            terrain_water=terrain_water, existing_tiles=[water["output"]],
        )
    except ValueError as error:
        raise StuckError(f"water cannot be routed to sulfuric acid: {error}") from error

    split_plans = [_split_plan_power(plan) for plan in plans]
    power = _merge(*(power for power, _construction in split_plans))
    water_stage, acid_stage = [construction for _power, construction in split_plans]
    packets = [
        ("acid_power_backbone", power),
        ("acid_water_source_and_machine", _merge(water_stage, acid_stage)),
        ("acid_water_pipeline", water_link),
    ]
    _submit_oil_cell_packets(
        client, bridge, surface, force, packets, emit,
        after_packet=lambda name: (
            _connect_oil_cell_power(client, bridge, surface, force, plans, emit)
            if name == "acid_power_backbone" else None
        ),
    )
    for name, plan, machine in (
        ("acid water source", water_source, "offshore-pump"),
        ("sulfuric-acid stage", acid, "chemical-plant"),
    ):
        positions = _positions(plan, machine)
        service_stage(
            client, bridge, surface, force, name, positions[0], _area(plan),
            _substation(plan), positions, emit,
            logistic_chest_positions=_logistic_chest_positions(plan),
        )
    return _positions(acid, "chemical-plant")[0]


def _attach_battery_to_acid(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    acid_position: Point, service_stage: ServiceStage,
    emit: Callable[[str], None],
) -> Point | None:
    """Add the battery consumer to a separately validated acid producer."""
    acid_x, acid_y = _infer_fluid_row_origin("sulfuric-acid", acid_position)
    battery_x, battery_y = acid_x + 14, acid_y + 12
    acid = strip_local_power(
        generate_fluid_machine_row("sulfuric-acid", 1, acid_x, acid_y),
        remove_substations=False,
    )
    battery = strip_local_power(
        generate_fluid_machine_row("battery", 1, battery_x, battery_y),
        remove_substations=False,
    )
    _swap_infinity_chests(battery, {})
    _publish_output_chest(battery)
    acid_from = header_attachment(
        "sulfuric-acid", "sulfuric-acid", 1, acid_x, acid_y,
    )["attach"]
    acid_to = header_attachment(
        "battery", "sulfuric-acid", 1, battery_x, battery_y,
    )["attach"]
    endpoints = [acid_from, acid_to]
    margin = 18
    hard = live_base.occupied_tiles(
        client, surface,
        (min(x for x, _ in endpoints) - margin, min(y for _, y in endpoints) - margin),
        (max(x for x, _ in endpoints) + margin, max(y for _, y in endpoints) + margin),
        include_water=False,
    )
    hard |= _planned_hard_tiles(battery)
    endpoint_tiles = {(math.floor(x), math.floor(y)) for x, y in endpoints}
    hard -= endpoint_tiles
    foreign = [
        *fluid_network_segments("sulfuric-acid", 1, acid_x, acid_y),
        *fluid_network_segments("battery", 1, battery_x, battery_y),
    ]
    try:
        link, _segments, _crossed = _route_oil_fluid_link(
            acid_from, [acid_to], "sulfuric-acid", foreign=foreign, hard=hard,
            terrain_water=set(), existing_tiles=[],
        )
    except ValueError as error:
        raise StuckError(f"acid cannot be routed to battery: {error}") from error
    power, machine = _split_plan_power(battery)
    _submit_oil_cell_packets(
        client, bridge, surface, force,
        [
            ("battery_power", power),
            ("battery_machine", machine),
            ("battery_acid_pipeline", link),
        ],
        emit,
        after_packet=lambda name: (
            _connect_oil_cell_power(client, bridge, surface, force, [battery], emit)
            if name == "battery_power" else None
        ),
    )
    positions = _positions(battery, "chemical-plant")
    service_stage(
        client, bridge, surface, force, "battery stage", positions[0],
        _area(battery), _substation(battery), positions, emit,
        logistic_chest_positions=_logistic_chest_positions(battery),
    )
    return _provider(battery)


def ensure_battery_cell(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    reference: Point, service_stage: ServiceStage,
    emit: Callable[[str], None],
) -> Point | None:
    """Build the explicit water -> acid -> battery chain.

    Fluid-bearing item recipes must never fall through the generic mall-line
    planner. It has no pipe actions, which is why accumulator production ended
    with "battery has no recipe" in the 2026-08-26 20:57 run even though the
    live recipe catalog contained the recipe.
    """
    existing = live_base.find_line(
        client, surface, force, "battery", "chemical-plant",
    )
    if existing is not None:
        positions = list(existing.machine_positions)
        provider = live_base.nearest_container(
            client, surface, force,
            positions[-1],
            names=("passive-provider-chest",),
        )
        if provider is not None and existing.working_count > 0:
            return provider
        xs = [position[0] for position in positions]
        ys = [position[1] for position in positions]
        service_stage(
            client, bridge, surface, force, "battery chemical cell",
            positions[0],
            ((min(xs) - 15, min(ys) - 15), (max(xs) + 15, max(ys) + 15)),
            positions[0], positions, emit,
            logistic_chest_positions=[provider] if provider is not None else [],
        )
        refreshed = live_base.find_line(
            client, surface, force, "battery", "chemical-plant",
        )
        if provider is not None and refreshed is not None and refreshed.working_count > 0:
            return provider
        from orchestrator.autonomous_builder import ProductionPrerequisiteDeferred

        raise ProductionPrerequisiteDeferred(
            "battery chemical cell exists but is not healthy; service its "
            "water, acid, item supply, or power before opening another"
        )

    acid_position = ensure_sulfuric_acid_cell(
        client, bridge, surface, force, reference, service_stage, emit,
    )
    if acid_position is None:
        return None
    return _attach_battery_to_acid(
        client, bridge, surface, force, acid_position, service_stage, emit,
    )


# scale_oil (OperationSessionConfig.scale_oil): additive refinery growth for C7-C9.  The opening
# row (OPENING_REFINERY_COUNT basic refineries feeding two plastic plants) is never replanned; its
# planner reserved a paired-growth corridor for as many refineries again, and scale_oil spends it.


def scale_oil_corridor_centres(
    recipe: str, opening_positions: Sequence[Point], origin: Point, *,
    direction: str, mirror: str | None,
) -> list[Point]:
    """Row centres to try in the opening row's reserved growth corridor, nearest first.

    The corridor holds the machines the compact paired block of twice the opening row adds beside
    it.  That block shares one seam with the opening row; a standalone added row carries its own
    inward header, so the centres step outward from the corridor's centroid, away from the opening
    row.  A recipe without a compact paired block has no corridor (empty list).
    """
    try:
        growth = oriented_compact_paired_fluid_block(
            recipe, 2 * len(opening_positions), origin, direction=direction, mirror=mirror,
        )
    except ValueError:
        return []
    opening = {_tile_key(point) for point in opening_positions}
    corridor = [point for point in _positions(growth.plan, "oil-refinery") if _tile_key(point) not in opening]
    if not corridor:
        return []
    cx, cy = sum(x for x, _ in corridor) / len(corridor), sum(y for _, y in corridor) / len(corridor)
    ox = sum(x for x, _ in opening_positions) / len(opening_positions)
    oy = sum(y for _, y in opening_positions) / len(opening_positions)
    step = ((1 if cx > ox else -1), 0) if abs(cx - ox) > abs(cy - oy) else (0, (1 if cy > oy else -1))
    return [(cx + step[0] * shift, cy + step[1] * shift) for shift in SCALE_OIL_CORRIDOR_SHIFTS]


def _oil_pipeline_networks(packets: Sequence[Sequence]) -> list[dict]:
    """Keep the recorded pipes of earlier chemical packets visible to the routing validator."""
    segments = []
    for name, plan in packets:
        fluid = next((fluid for token, fluid in (("crude", "crude-oil"), ("petroleum", "petroleum-gas"),
                                                ("water", "water")) if f"{token}_pipeline" in name), None)
        if fluid:
            tiles = [tuple(map(math.floor, point)) for entity in ("pipe", "pipe-to-ground")
                     for point in _positions(plan, entity)]
            if tiles:
                segments.append({"fluid": fluid, "tiles": tiles, "separated_by_pump": False})
    return segments


def plan_scale_oil_row(
    recipe: str, added: int, opening_positions: Sequence[Point], origin: Point, *,
    direction: str, mirror: str | None,
    occupied: set[tuple[int, int]], terrain_water: set[tuple[int, int]],
    foreign_networks: Sequence[dict] = (),
) -> tuple[dict, list[tuple[str, dict]]]:
    """One legal row of ``added`` refineries in the reserved corridor, with its crude and petroleum links.

    Pure over the caller's survey (``occupied`` live hard tiles, ``terrain_water``).  Each corridor
    centre runs the validated D4 row search; a candidate wins only when crude routes from the
    opening row's crude header and petroleum back to its petroleum header under the fluid-purity
    validator, with both rows' fluid segments as foreign networks.  StuckError when none does.
    """
    opening_count = len(opening_positions)
    if added < 1 or opening_count < 1:
        raise ValueError("scale_oil plans at least one refinery beside a standing opening row")
    header = {
        fluid: oriented_header_attachment(
            recipe, fluid, opening_count, origin, direction=direction, mirror=mirror,
        )["attach"]
        for fluid in ("crude-oil", "petroleum-gas")
    }
    centres = scale_oil_corridor_centres(recipe, opening_positions, origin, direction=direction, mirror=mirror)
    if not centres:
        raise StuckError(f"the {recipe} opening row has no reserved paired-growth corridor")
    terminals = {(math.floor(x), math.floor(y)) for x, y in header.values()}
    blocked = (set(occupied) | set(terrain_water)) - terminals
    opening_segments = [
        *foreign_networks,
        *oriented_fluid_network_segments(recipe, opening_count, origin, direction=direction, mirror=mirror),
    ]
    last_error = "no legal rotated or mirrored refinery row fits the corridor"
    for centre in centres:
        for candidate in oriented_fluid_row_candidates(
            recipe, added, centre, {fluid: [tile] for fluid, tile in header.items()},
            blocked_tiles=blocked,
        ):
            row = strip_local_power(candidate.plan, remove_substations=False)
            ends = terminals | {(math.floor(x), math.floor(y)) for x, y in candidate.attachments.values()}
            hard = (set(occupied) | _planned_hard_tiles(row)) - ends
            water = set(terrain_water) - hard - ends
            foreign = [*opening_segments, *oriented_fluid_network_segments(
                recipe, added, candidate.origin, direction=candidate.direction, mirror=candidate.mirror,
            )]
            links: list[tuple[str, dict]] = []
            try:
                for name, fluid in (("crude_pipeline", "crude-oil"), ("petroleum_pipeline", "petroleum-gas")):
                    link, segments, _crossed = _route_oil_fluid_link(
                        header[fluid], [candidate.attachments[fluid]], fluid, foreign=foreign,
                        hard=hard, terrain_water=water, existing_tiles=[],
                    )
                    links.append((name, link))
                    foreign.extend(segments)
                validate_no_collisions([("scale_oil_refineries", row), *links])
            except ValueError as error:
                last_error = f"row at {candidate.origin} {candidate.direction}: {error}"
                continue
            return row, links
    raise StuckError(f"no legal {added}-refinery row in the reserved growth corridor: {last_error}")


def _plan_scale_oil_generation(
    client: RconClient, surface: str, recipe: str, added: int,
    opening: Sequence[Point], layout: tuple[Point, str, str | None],
    record: dict, path: Path, emit: Callable[[str], None], foreign_networks: Sequence[dict],
) -> dict:
    """Survey, plan and persist one scale_oil row before any of its ghosts exist."""
    origin, direction, mirror = layout
    points = [*opening, *scale_oil_corridor_centres(recipe, opening, origin, direction=direction, mirror=mirror)]
    margin = 112
    lo = (min(x for x, _ in points) - margin, min(y for _, y in points) - margin)
    hi = (max(x for x, _ in points) + margin, max(y for _, y in points) + margin)
    row, links = plan_scale_oil_row(
        recipe, added, opening, origin, direction=direction, mirror=mirror,
        occupied=live_base.occupied_tiles(client, surface, lo, hi, include_water=False),
        terrain_water=live_base.water_tiles(client, surface, lo, hi),
        foreign_networks=foreign_networks,
    )
    generation = len(record["rows"]) + 1
    prefix = f"chemical_scale_oil_{generation}"
    power, machines = _split_plan_power(row)
    entry = {
        "generation": generation, "recipe": recipe, "complete": False,
        "refineries": [list(point) for point in _positions(row, "oil-refinery")],
        "packets": [[f"{prefix}_power", power], [f"{prefix}_machines", machines],
                    *([f"{prefix}_{name}", link] for name, link in links)],
    }
    # Persist first: find_line counts ghosts, so the opening row must never absorb these refineries.
    record["rows"].append(entry)
    _save_scale_oil_record(path, record)
    emit(f"  SCALE OIL: generation {generation} plans {added} {recipe} refinery(ies) along the reserved growth corridor")
    return entry


def _submit_scale_oil_row(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    service_stage: ServiceStage, emit: Callable[[str], None], entry: dict,
) -> None:
    """Release a recorded row's exact packets through the oil precheck, power, then service."""
    packets = [(name, plan) for name, plan in entry["packets"]]
    power_name = packets[0][0]
    row = _merge(*(plan for name, plan in packets if not name.endswith("_pipeline")))
    links = [(name, plan) for name, plan in packets if name.endswith("_pipeline")]
    _submit_oil_cell_packets(
        client, bridge, surface, force, packets, emit,
        after_packet=lambda name: (
            _connect_oil_cell_power(
                client, bridge, surface, force, [row], emit,
                reserved_tiles=_oil_cell_power_reserve_tiles([row], links),
            )
            if name == power_name else None
        ),
    )
    positions = _positions(row, "oil-refinery")
    service_stage(
        client, bridge, surface, force, f"scale oil refineries (generation {entry['generation']})",
        positions[0], _area(row), _substation(row), positions, emit,
    )


def scale_oil(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    service_stage: ServiceStage, emit: Callable[[str], None], *,
    required_petroleum_per_second: float, jack_radius: float | None = None,
) -> dict:
    """Grow the standing opening oil district toward ``required_petroleum_per_second``.

    Adds ``ceil(required / 9) - standing`` basic refineries, at most SCALE_OIL_MAX_REFINERIES in
    all, as one recorded row in the reserved corridor (a recorded row that has not finished
    replays exactly), then one remote crude patch toward 20 crude/s per standing refinery, with
    pumpjack discovery widened to ``jack_radius`` (default SCALE_OIL_JACK_RADIUS) only when local
    crude is short.  Typed refusals: ``scale_oil_capacity_sufficient``, ``scale_oil_corridor_full``.
    """
    from orchestrator.autonomous_builder import ProductionPrerequisiteDeferred

    required = float(required_petroleum_per_second)
    radius = SCALE_OIL_JACK_RADIUS if jack_radius is None else float(jack_radius)
    if not math.isfinite(required) or required <= 0 or not math.isfinite(radius) or radius < DISTRICT_JACK_RADIUS:
        raise ValueError("scale_oil needs positive finite petroleum demand and a finite jack radius of at least 120")
    path = _scale_oil_record_path(bridge, surface, force)
    if path is None:
        raise WorkStateSignal(
            "scale_oil records its rows beside the episode's oil transaction; this bridge has no "
            "episode identity", code="scale_oil_unrecorded", classification="bug", state="failed",
        )
    excluded_plastic = _excluded_science_chemical_positions(bridge, surface, force, "plastic-bar")
    plastic = live_base.find_line(
        client, surface, force, "plastic-bar", "chemical-plant", include_ghosts=False,
        **({"exclude_positions": excluded_plastic} if excluded_plastic else {}),
    )
    plastic_chest = None
    if (plastic is not None and len(plastic.machine_positions) >= OPENING_PLASTIC_COUNT
            and (plastic.working_count > 0 or plastic.produced_count > 0)):
        plastic_chest = live_base.nearest_container(
            client, surface, force, plastic.machine_positions[-1], names=("passive-provider-chest",),
        )
    if plastic_chest is None:
        raise ProductionPrerequisiteDeferred(
            "scale_oil grows a standing opening oil district; plastic is not producing yet",
            code="scale_oil_needs_opening_district",
        )
    record = _load_scale_oil_record(path)
    recipe = "basic-oil-processing"
    line = live_base.find_line(client, surface, force, recipe, "oil-refinery", include_ghosts=False)
    opening = _opening_refinery_positions(line, bridge, surface, force)
    if len(opening) != OPENING_REFINERY_COUNT:
        raise ProductionPrerequisiteDeferred(
            "scale_oil needs the standing four-refinery basic oil opening",
            code="scale_oil_needs_opening_district",
        )
    layout = _recover_fluid_row_layout(client, surface, recipe, opening)
    origin, direction, mirror = layout
    crude_to = oriented_header_attachment(
        recipe, "crude-oil", len(opening), origin, direction=direction, mirror=mirror,
    )["attach"]
    store = OilTransactionStore.for_bridge(bridge, surface, force)
    transaction = store.load()
    foreign = _oil_pipeline_networks(transaction["intent"]["links"]) if transaction else []
    for row in record["rows"]:
        foreign.extend(_oil_pipeline_networks(row["packets"]))
    standing = len(opening) + sum(len(row["refineries"]) for row in record["rows"])
    entry = next((row for row in record["rows"] if not row.get("complete")), None)
    if entry is None:
        added = scale_oil_added_refineries(required, standing, SCALE_OIL_MAX_REFINERIES)
        if added:
            entry = _plan_scale_oil_generation(
                client, surface, recipe, added, opening, layout, record, path, emit, foreign,
            )
            standing += added
            foreign.extend(_oil_pipeline_networks(entry["packets"]))
    if entry is not None:
        _submit_scale_oil_row(client, bridge, surface, force, service_stage, emit, entry)
        entry["complete"] = True
        _save_scale_oil_record(path, record)
    crude_target = standing * REFINERY_CRUDE_DRAW_PER_SECOND
    survey = _district_pumpjacks(client, surface, plastic_chest, force=force)
    if len(survey[0]) * ESTIMATED_CRUDE_PER_PUMPJACK < crude_target and radius > DISTRICT_JACK_RADIUS:
        survey = _district_pumpjacks(client, surface, plastic_chest, radius, force=force)
    crude_capacity = len(survey[0]) * ESTIMATED_CRUDE_PER_PUMPJACK
    foreign.extend(oriented_fluid_network_segments(recipe, len(opening), origin, direction=direction, mirror=mirror))
    expanded = _expand_remote_crude_if_starved(
        client, bridge, surface, force, service_stage, emit, plastic_chest,
        crude_target=crude_target, jack_radius=radius, district_jacks=survey,
        crude_to=crude_to, foreign_networks=foreign,
    )
    capacity = standing * BASIC_PETROLEUM_PER_REFINERY
    facts = {
        "refineries": standing, "added_refineries": 0 if entry is None else len(entry["refineries"]),
        "required_petroleum_per_s": round(required, 3), "petroleum_capacity_per_s": capacity,
        "crude_target_per_s": crude_target, "estimated_crude_capacity_per_s": crude_capacity,
        "crude_expansion": expanded,
    }
    if entry is None and not expanded:
        if crude_capacity < crude_target:
            raise ProductionPrerequisiteDeferred(
                f"scale_oil waits for crude capacity ({crude_capacity:g}/{crude_target:g}/s estimated)",
                code="scale_oil_crude_wait", state="supply_wait", details=facts,
            )
        full = standing >= SCALE_OIL_MAX_REFINERIES and required > capacity
        raise WorkStateSignal(
            f"scale_oil: {standing} refineries make {capacity:g}/s petroleum of {required:g}/s required; "
            + ("the reserved growth corridor is full" if full else "nothing to add and crude covers them"),
            code="scale_oil_corridor_full" if full else "scale_oil_capacity_sufficient",
            classification="intended_difficulty", state="failed" if full else "producing", details=facts,
        )
    return {"ok": True, "code": "submitted", **facts}
