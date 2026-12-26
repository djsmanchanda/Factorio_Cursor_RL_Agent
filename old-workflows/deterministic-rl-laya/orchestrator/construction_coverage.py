# Path: orchestrator/construction_coverage.py
# Purpose: Own material-funded bot construction, power bridges, and run-local roboport coverage.

from __future__ import annotations

import copy
import heapq
import json
import math
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from contextlib import nullcontext
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Callable
from orchestrator.bootstrap_district import BootstrapDistrictLedger, BootstrapDistrictState, BootstrapLifecycleError
from orchestrator.configuration_preconditions import supports_guarded_configuration
from orchestrator.controller_budget import consume_plan_submission, consume_wait
from orchestrator import extraction_state, live_base, resource_patches
from orchestrator.game_bridge import GameBridge, load_json
from orchestrator.material_reservations import active_material_ledger, plan_recipe_products
from orchestrator.parts_mall import MaterialShortage
from orchestrator.placement_clutter import clear_plan_clutter
from orchestrator.pole_obstruction import PoleObstruction, relocate_obstructing_poles
from orchestrator.power_district import append_plan_reservation
from orchestrator.roboport_placement import (
    clear_chain_positions, coverage_group, improve_first_hop, logistics_overlap, overlap_area, shared_port_site,
)
from orchestrator.session_config import (
    active_session_config,
    scaled_poll_seconds,
    scaled_wait_seconds,
)
from orchestrator.work_state import WorkStateSignal
from planners.infrastructure import POLE_SPECS
from planners.infrastructure_geometry import distance, footprint_tile_indices, l_route, native_construction_position
from planners.plan_validation import ENTITY_FOOTPRINTS, actions as plan_actions, entity_footprint_tiles
from planners.recipe_data import LINE_RECIPES, MACHINE_SPEEDS
from planners.sandbox_infrastructure import build_layout_authorization
from tools.rcon_client import RconClient, RconError

Point = tuple[float, float]
POWER_LOW_REMAINING_ORE_THRESHOLD = 1_000_000


@dataclass(frozen=True)
class PowerExtensionResult:
    """Outcome detail for callers that must separate coverage from a bridge."""

    ready: bool
    changed: bool


def _power_extension_result(
    ready: bool, changed: bool, *, detailed: bool,
) -> bool | PowerExtensionResult:
    return PowerExtensionResult(ready, changed) if detailed else ready
# How long a bot-built entity gets to actually exist before it is called missing.
_GHOST_BUILD_SECONDS = 60.0
# Infrastructure that used to be executor-placed has synchronous callers: a
# submitted pole is immediately surveyed for grid membership and a submitted
# roboport becomes the source of the next coverage hop.  Keep that contract
# while making the entities honest construction jobs by allowing one normal
# five-minute construction window for the ghosts to be revived by bots.
_INFRASTRUCTURE_BUILD_SECONDS = 300.0
# A synchronous infrastructure wait blocks the controller that would create a
# missing construction item. Diagnose a flat tail early enough to return that
# shortage to the mall instead of spending the whole five-minute window.
_INFRASTRUCTURE_DIAGNOSIS_SECONDS = 10.0
# Keep the original circular link bound for control runs and for chain ideals.
_ROBOPORT_CONSTRUCTION_RADIUS = 55.0
_ROBOPORT_LINK_DISTANCE = 46.0
# Live-verified on 2.0.77 (prototypes.entity['roboport'].logistic_radius): a
# roboport serves LOGISTIC chests only within 25 tiles -- under half its
# construction reach. Coverage checked against construction radius alone
# therefore passes while the chests it just built sit in no network at all: a
# passive provider supplies nothing, a requester never fills, and the only
# symptom is a downstream stage stuck at item_ingredient_shortage.
_ROBOPORT_LOGISTIC_RADIUS = 25.0
# 2.1.26 joins touching squares even at (50, 50), but splits at (51, 0).
# Apply this only to actual integer centres, never to a pre-rounding estimate.
_ROBOPORT_LINK_SPAN = 2 * _ROBOPORT_LOGISTIC_RADIUS
# (radius, service area is a square) per coverage purpose. The logistic supply
# area is genuinely square -- live-probed with
# `roboport.logistic_cell.is_in_logistic_range`: for the roboport at (3,-1),
# (28,-1) is in range and (28.5,-1) is not, while the far corner (27.9,23.9)
# is still in. So Chebyshev distance is the exact test. Construction coverage
# keeps the Euclidean measure it was live-verified with; Euclidean >=
# Chebyshev, so it can only ever add a roboport that was not strictly needed,
# never skip one that was.
_ROBOPORT_SERVICE_AREAS = {
    "construction": (_ROBOPORT_CONSTRUCTION_RADIUS, False),
    "logistic": (_ROBOPORT_LOGISTIC_RADIUS, True),
}
_POWER_BRIDGE_SETTLE_SECONDS = 3.0
_POWER_BRIDGE_PREFIX_PHASE = "power_bridge_prefix"
_PENDING_POWER_BRIDGES: dict[tuple[str, str], float] = {}
# Run-scoped evidence that a bot-built coverage chain moved toward its target.
# Counting only the total ghost count misses this: one completed roboport is
# immediately replaced by the next hop's ghost, so the count can stay at one
# while the live frontier advances hundreds of tiles. The controller reads the
# monotonic revision; an unchanged or farther frontier earns no credit.


@dataclass
class _CoverageProgressState:
    """Run-local observations used by the controller's livelock guard."""

    revision: int = 0
    frontiers: dict[tuple[str, str, str, Point], float] = field(
        default_factory=dict,
    )


_COVERAGE_PROGRESS = _CoverageProgressState()
# Slack subtracted from a chain's final hop so tile rounding can never land it
# a fraction outside the service radius it was placed to satisfy.
_COVERAGE_MARGIN = 2.0
# Settle after a chain lands before verifying coverage: network membership
# and power join lag placement by moments, and a first-check flake would
# otherwise fail runs the chain actually served.
_COVERAGE_VERIFY_SETTLE_SECONDS = 5.0
# Coverage advances one bot-built port at a time.  The current network builds
# the next reachable port, its ordinary ghost-built pole bridge powers it, and
# only then may that port extend construction range to the following hop.
_ROBOPORT_WAVE = 1
_ROBOPORT_WAVE_GENERATION_KW = 100_000.0
# Charge is observed for diagnostics, but never truncates the required
# coverage geometry. Each bot-built port receives a ghost-built power bridge
# before the next production plan is judged on construction progress.
_ROBOPORT_CHARGE_TARGET_J = 95_000_000.0
# Every chest type that is inert unless it is inside a logistic supply area.
_LOGISTIC_CHEST_ENTITIES = frozenset({
    "active-provider-chest", "buffer-chest", "passive-provider-chest",
    "requester-chest", "storage-chest",
})


def reset_coverage_progress() -> None:
    """Start one controller call with no inherited coverage observations."""
    _COVERAGE_PROGRESS.revision = 0
    _COVERAGE_PROGRESS.frontiers.clear()


def coverage_progress_revision() -> int:
    """Monotonic count of observed closer live roboport frontiers this run."""
    return _COVERAGE_PROGRESS.revision


def _observe_coverage_frontier(
    surface: str, force: str, purpose: str,
    target_position: Point, nearest: Point,
) -> bool:
    """Record only measured movement of a built roboport toward one target."""
    key = (surface, force, purpose, target_position)
    gap = service_distance(
        nearest, target_position,
        square=_ROBOPORT_SERVICE_AREAS[purpose][1],
    )
    previous = _COVERAGE_PROGRESS.frontiers.get(key)
    if previous is None:
        _COVERAGE_PROGRESS.frontiers[key] = gap
        return False
    if gap >= previous - 1e-6:
        return False
    _COVERAGE_PROGRESS.frontiers[key] = gap
    _COVERAGE_PROGRESS.revision += 1
    return True


class StuckError(WorkStateSignal):
    """A fail-closed controller stop with machine-readable blocker context."""

    def __init__(
        self, message: str, *, code: str = "untyped_stuck",
        classification: str = "bug", state: str = "failed",
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(
            message, code=code, classification=classification,
            state=state, details=details,
        )


def infrastructure_collision_details(plan, surface, force, blockers):
    """Keep the failed placement and any separately observed obstruction distinct."""
    positions = [b.get("blocker_position") or b.get("position") for b in blockers[:3]]
    positions = [p for p in positions if p and "x" in p and "y" in p]
    return {
        "plan": plan, "surface": surface, "force": force,
        "phase": blockers[0].get("phase"),
        "blocking_count": len(blockers), "blockers": blockers[:3],
        "blocker_positions": positions,
        **({"site_bounds": [
            [math.floor(min(p[axis] for p in positions)) - 1 for axis in ("x", "y")],
            [math.ceil(max(p[axis] for p in positions)) + 2 for axis in ("x", "y")],
        ]} if positions else {}),
    }


def _ghost_materials(plan: dict) -> dict[str, int]:
    """Items construction bots must consume to revive this plan's ghosts.
    Call after normalizing legacy direct placements; configuration and
    removal operations consume no new construction item."""
    required: dict[str, int] = {}
    for phase in plan["phases"]:
        for action in phase["actions"]:
            if action.get("action_type") == "place_ghost":
                required[action["entity"]] = required.get(action["entity"], 0) + 1
            elif action.get("action_type") == "place_tile_ghost":
                required[action["tile"]] = required.get(action["tile"], 0) + 1
    return required


def _ghostify_direct_infrastructure(plan: dict) -> tuple[tuple[str, Point], ...]:
    """Normalize every legacy direct placement to a material-funded ghost.

    The name is retained for callers; this boundary covers all construction,
    not a whitelist of poles. Existing matching entities are reconciled by the
    executor without creation. Original ghosts remain asynchronous.
    """
    converted: list[tuple[str, Point]] = []
    for phase in plan.get("phases", []):
        for action in phase.get("actions", []):
            if (
                action.get("action_type") == "place_entity"
            ):
                action["action_type"] = "place_ghost"
                position = action["position"]
                converted.append((
                    str(action["entity"]),
                    (float(position["x"]), float(position["y"])),
                ))
    return tuple(converted)


def _construction_ghost_diagnostics(
    client: RconClient, surface: str, force: str,
    pending: Sequence[tuple[str, Point]],
) -> list[dict[str, object]]:
    if not pending:
        return []
    requested = {(name, native_construction_position(name, *pos)): pos for name, pos in pending}
    xs, ys = zip(*(pos for _, pos in requested), strict=True)
    area = ((min(xs) - 1.0, min(ys) - 1.0), (max(xs) + 1.0, max(ys) + 1.0))
    diagnostics = []
    for record in live_base.ghost_blockages(client, surface, force, area, include_assignments=True):
        key = record.get("entity"), tuple(record.get("position", ()))
        if key in requested:
            diagnostics.append({**record, "position": list(requested[key])})
    return diagnostics


def _uncommitted_construction_stock(
    client: RconClient, surface: str, force: str, placements: Sequence[tuple[str, Point]],
) -> dict[str, int]:
    """Transferable stock less the ghosts other work already committed (``placements`` excluded)."""
    stock = live_base.transferable_items(client, surface, force)
    foreign = live_base.pending_construction_items(client, surface, force, exclude=placements)
    return {item: max(0, count - foreign.get(item, 0)) for item, count in stock.items()}


def _owner_construction_stock(
    client: RconClient, surface: str, force: str,
    placements: Sequence[tuple[str, Point]], owner: str,
) -> dict[str, int] | None:
    try:
        uncommitted = _uncommitted_construction_stock(client, surface, force, placements)
        ledger = active_material_ledger()
        return ledger.preview_allocatable_stock(uncommitted, claimant=owner) if ledger else uncommitted
    except (RuntimeError, OSError, ValueError):
        return None


def _await_bot_built_infrastructure(
    client: RconClient, surface: str, force: str,
    placements: Sequence[tuple[str, Point]], emit: Callable[[str], None],
    *, owner: str, plan_hash: str | None = None, reservation_owner: str | None = None,
    submitted_hash: str | None = None, yield_while_pending: bool = False,
) -> None:
    """Wait for exact force-owned placements while construction can advance."""
    if not placements or not hasattr(client, "command"):
        return
    from orchestrator.operation_invocations import plan_sha256

    targets = tuple(dict.fromkeys(placements))
    if plan_hash is None:
        plan_hash = plan_sha256({"surface": surface, "force": force, "placements": targets})
    material_owner = reservation_owner or owner
    config = active_session_config()
    conversion_resume = bool(config and config.conversion_input_resume
                             and owner.startswith("conversion_") and submitted_hash)
    network_aware = bool(config and config.network_aware_construction_funding)
    published: dict[str, int] = {}
    started = time.monotonic()
    diagnosis_seconds = scaled_wait_seconds(
        _INFRASTRUCTURE_DIAGNOSIS_SECONDS, fast_seconds=0.0,
    )
    build_seconds = scaled_wait_seconds(_INFRASTRUCTURE_BUILD_SECONDS)
    poll_seconds = scaled_poll_seconds(2.0)
    deadline = started + build_seconds
    last_progress = started
    next_diagnosis = started + diagnosis_seconds
    installed: set[tuple[str, Point]] = set()
    diagnostics: list[dict[str, object]] = []
    allocatable: dict[str, int] | None = None
    consume_wait("bot_built_infrastructure")
    while True:
        states = live_base.construction_entity_states(client, surface, force, targets)
        built = {target for target, state in states.items() if state == "installed"}
        outstanding = [target for target in targets if target not in built]
        if not outstanding:
            return
        now = time.monotonic()
        if built - installed:
            last_progress = now
            next_diagnosis = now + diagnosis_seconds
        if built != installed:
            diagnostics, allocatable = [], None
            installed = built
        pending = [target for target in outstanding if states[target] == "pending"]
        uncovered: set[tuple[str, Point]] = set()
        shortages: dict[str, int] = {}
        available: dict[str, int] = {}
        if now >= next_diagnosis or now >= deadline:
            # Observe the owner budget before the confirming survey so a known
            # coverage dependency can yield without another network round trip.
            allocatable = _owner_construction_stock(client, surface, force, targets, material_owner)
            try:
                diagnostics = _construction_ghost_diagnostics(client, surface, force, pending)
            except (RuntimeError, OSError, ValueError):
                diagnostics = []
            now = time.monotonic()
            next_diagnosis = now + _INFRASTRUCTURE_DIAGNOSIS_SECONDS
            uncovered = {
                (record["entity"], tuple(record["position"])) for record in diagnostics
                if record.get("construction_covered") is False
                and record.get("reason") == "out_of_construction_range"
                and not record.get("assigned_bots")
            }
            # Yield a verified coverage dependency only after the whole tail
            # is blocked. Covered and unresolved targets may still be building.
            coverage_blocked = uncovered == set(outstanding)
            if not coverage_blocked:
                for record in diagnostics:
                    if not str(record.get("reason", "")).startswith("missing_material:"):
                        continue
                    item = record.get("item")
                    count = record.get("network_item_count", record.get("available"))
                    robots = record.get("construction_robots")
                    # A shortage while bots are busy could be carried stock.
                    if (
                        not item or count is None or robots is None
                        or robots != record.get("available_construction_robots")
                        or record.get("assigned_bots") or record.get("items_in_transit")
                    ):
                        continue
                    if allocatable is not None and allocatable.get(item, 0) >= record.get("required", 1):
                        if not network_aware:
                            continue
                        # ops_network_aware_construction_funding: the owner's funded stock is outside the
                        # ghost's network, where no bot can fetch it. Publish it there once, else return the bill.
                        if item not in published:
                            published[item] = live_base.publish_to_construction_network(
                                client, surface, force, item,
                                int(record.get("required", 1)) - int(count), tuple(record["position"]),
                            )
                            emit(f"  CONSTRUCTION STOCK PUBLISH (ops_network_aware_construction_funding): {owner} "
                                 f"{item} network {count}/{record.get('required', 1)}, owner allocatable "
                                 f"{allocatable.get(item, 0)}; moved {published[item]} into the ghost's network")
                        if published[item] > 0:
                            continue
                    try:
                        supply_scheduled = construction_supply_chain_is_scheduled(
                            client, surface, force, item,
                        )
                    except (RuntimeError, OSError, ValueError):
                        supply_scheduled = True
                    if not supply_scheduled:
                        shortages[item] = shortages.get(item, 0) + int(record.get("required", 1))
                        available[item] = max(available.get(item, 0), int(count))
        else:
            coverage_blocked = False
        # A returned conversion layout has an independent feed continuation.
        # An exact, flat unplaced tail has no ghost left for construction bots
        # to advance, so return that readback to the director at diagnosis.
        unplaced_tail = (conversion_resume and not pending and built
                         and now - last_progress >= diagnosis_seconds)
        background = (yield_while_pending and submitted_hash is not None and pending == outstanding
                      and now - started >= diagnosis_seconds)
        if coverage_blocked or shortages or unplaced_tail or background or now >= deadline:
            by_target = {(record["entity"], tuple(record["position"])): record for record in diagnostics}
            entities = []
            for entity, position in outstanding:
                record = by_target.get((entity, position), {})
                item = record.get("item")
                entities.append({
                    "entity": entity, "position": list(position), "state": states[entity, position],
                    "construction_covered": record.get("construction_covered"),
                    "item": item, "required": record.get("required"),
                    "network_item_count": record.get("network_item_count"),
                    "owner_allocatable": allocatable.get(item, 0) if allocatable is not None and item else None,
                    "construction_robots": record.get("construction_robots"),
                    "available_construction_robots": record.get("available_construction_robots"),
                    "assigned_bots": record.get("assigned_bots"),
                    "items_in_transit": record.get("items_in_transit"),
                })
            details = {
                "owner": owner, "reservation_owner": material_owner, "plan_sha256": plan_hash,
                "surface": surface, "force": force,
                "pending": [{"entity": name, "position": list(pos)} for name, pos in outstanding],
                "entities": entities, "diagnostics": diagnostics,
                "progress": {
                    "required": len(targets), "installed": len(built), "pending": len(pending),
                    "unplaced": len(outstanding) - len(pending),
                    "wait_seconds": now - started, "seconds_since_install": now - last_progress,
                },
            }
            if submitted_hash is not None:
                details["submitted_plan_sha256"] = submitted_hash
            if coverage_blocked:
                target = min(position for _, position in uncovered)
                raise StuckError(
                    f"{owner}: pending construction at {target} needs a covering roboport network",
                    code="construction_coverage_required", classification="intended_difficulty",
                    state="coverage_wait",
                    details={**details, "purpose": "construction", "target": list(target)},
                )
            if shortages:
                emit(
                    f"  INFRASTRUCTURE SUPPLY WAIT: {owner} has "
                    + ", ".join(
                        f"{count} pending {item} ghost(s) with no live supply"
                        for item, count in sorted(shortages.items())
                    )
                    + "; returning the bill to the mall"
                )
                shortage = MaterialShortage(material_owner, shortages, available)
                shortage.details.update(details)
                raise shortage
            if unplaced_tail:
                message = "acknowledged conversion has missing exact construction targets"
            elif background:
                details["background_construction"] = True
                message = "acknowledged funded infrastructure is still pending; yielding to other work"
            else:
                message = "bot-built infrastructure did not finish inside the construction window"
            raise StuckError(
                f"{message}: " + ", ".join(f"{entity}@{position}" for entity, position in outstanding[:8]),
                code="infrastructure_construction_wait", classification="intended_difficulty",
                state="constructing", details=details,
            )
        time.sleep(poll_seconds)


def funded_stage_delivery_provider(
    client: RconClient, bridge: GameBridge, surface: str, force: str, stage: str,
    origin: Point, anchor: Point, emit: Callable[[str], None],
    *, yield_while_pending: bool,
) -> Point | None:
    """Finish or yield one stage's owned delivery chest before moving stock."""
    from orchestrator.operation_invocations import acknowledged_layout, plan_sha256

    entity = "passive-provider-chest"
    # A repair can relabel the same physical stage after the first submission.
    owner = "stage_delivery_" + plan_sha256([surface, force, list(map(float, origin))])[:24]
    owned = {}
    for entry in bridge.operation_invocations.returned_plans():
        plan = entry["plan"]
        phases = plan["phases"]
        if (plan["surface"] != surface or plan["force"] != force or len(phases) != 1
                or phases[0]["name"] != owner or len(phases[0]["actions"]) != 1
                or not acknowledged_layout(entry["report"])):
            continue
        action = phases[0]["actions"][0]
        if action["action_type"] == "place_ghost" and action["entity"] == entity:
            position = action["position"]
            owned[(position["x"], position["y"])] = plan_sha256(plan)
    if len(owned) > 1:
        raise StuckError(f"{stage}: conflicting delivery provider placements", code="readback_required",
                         state="unknown", details={"owner": owner})
    if owned:
        position, submitted_hash = next(iter(owned.items()))
    else:
        existing = live_base.nearest_container(client, surface, force, anchor, names=(entity,), max_distance=8.0)
        if existing is not None:
            return existing
        spots = live_base.chained_clear_spots(client, surface, [(entity, 1)], anchor)
        if not spots:
            return None
        position = native_construction_position(*spots[0])

    placement = (entity, position)
    state = live_base.construction_entity_states(client, surface, force, [placement])[placement]
    if state == "pending" and not owned:
        return None  # A live ghost alone does not establish ownership of a funded submission.
    selected = {"surface": surface, "force": force, "phases": [{"name": owner, "actions": [
        {"action_type": "place_entity", "entity": entity, "position": {"x": position[0], "y": position[1]}},
    ]}]}
    if state == "pending":
        _await_bot_built_infrastructure(
            client, surface, force, [placement], emit, owner=owner, plan_hash=plan_sha256(selected),
            submitted_hash=submitted_hash, yield_while_pending=yield_while_pending,
        )
    elif state == "unplaced":
        _submit(client, bridge, surface, selected, owner, emit, require_funded=True,
                yield_while_pending=yield_while_pending)
    ledger = active_material_ledger()
    if ledger is not None:
        ledger.complete(owner)
    return position


def _reservation_supply_estimates(
    client: RconClient, surface: str, force: str,
    required: Mapping[str, int], stock: Mapping[str, int],
) -> tuple[dict[str, str | None], dict[str, float | None]]:
    """Observe sources and rates for a project without scheduling new work."""
    sources: dict[str, str | None] = {}
    rates: dict[str, float | None] = {}
    for item, count in required.items():
        if stock.get(item, 0) >= count:
            sources[item], rates[item] = "stock", None
            continue
        spec = LINE_RECIPES.get(item)
        line = (
            live_base.find_line(
                client, surface, force, item, str(spec["machine"]),
            )
            if spec is not None else None
        )
        if line is None:
            sources[item], rates[item] = None, None
            continue
        rate = (
            line.working_count
            * MACHINE_SPEEDS.get(str(spec["machine"]), 1.0)
            * float(spec.get("product_amount", 1))
            / max(float(spec["craft_time"]), 1e-9)
        )
        sources[item] = f"producer:{item}"
        rates[item] = rate if rate > 0 else None
    return sources, rates


def reservation_metadata(plan: Mapping) -> dict:
    """Opt-in project metadata a submission records with its bill (default: none).

    dependency_depth_reservations: the products of the recipes this plan's machines run are the
    producer target that orders it ahead of projects consuming that output.
    """
    from orchestrator.autonomous_builder import _session_lever

    return {"produces": plan_recipe_products(plan)} if _session_lever("dependency_depth_reservations") else {}


def assert_affordable(
    client: RconClient, surface: str, force: str, plan: dict, name: str,
    emit: Callable[[str], None], reserve_project: bool = False,
    reservation_claimants: Sequence[str] = (),
    reservation_priority: int = 50,
    *, after_removals: bool = False, preview_submission: bool = False,
    guarded_episode: str | None = None,
) -> None:
    """Refuse to place ghosts the base cannot pay for.

    Without this the plan places fine and then stalls invisibly: the ghosts
    exist, the bots have nothing to build them with, and the only symptom is a
    stage that never comes up. Naming the exact shortfall turns that into an
    actionable message -- and, once the builder can produce its own belts, into
    a decision about what to make next.

    ``reservation_priority`` lets an upstream construction capability retain
    finite stock ahead of downstream or concurrent projects. ``preview_submission``
    tests the same declaration on a private ledger, including the installed case.
    ``guarded_episode`` admits a new, exact bill only if normal allocation
    would preserve other active owners' holds on the items being spent.
    Repeat the guard on actual submission: stock can change since preview.
    """
    if guarded_episode is not None and not (preview_submission or reserve_project):
        raise ValueError("hold protection requires an exact project declaration")
    if preview_submission and reserve_project:
        raise ValueError("a projected submission cannot acquire a reservation")
    ledger = active_material_ledger()
    # Replaying an owned plan owes only placements that do not yet exist. Charging its original
    # full bill again after bots consumed it can manufacture a second copy of every installed part.
    required = (live_base.plan_construction_status(
        client, surface, force, plan, **({"after_removals": True} if after_removals else {}),
    )["remaining"]
                if hasattr(client, "command") else _ghost_materials(plan))
    if guarded_episode is not None and (
        not guarded_episode or ledger is None or ledger.project_is_active(name)
        or (ledger.episode_id, ledger.surface, ledger.force) != (guarded_episode, surface, force)
        or not required or required != _ghost_materials(plan)
    ):
        raise WorkStateSignal(
            f"{name}: projected bill or owner changed", code="material_projection_changed",
            classification="intended_difficulty", state="supply_wait", details={"owner": name},
        )
    original = ledger
    if ledger is not None and (preview_submission or guarded_episode is not None):
        ledger = ledger.projection()
    if not required:
        if ledger is not None:
            project = ledger.projects.get(name)
            if project is None or project.compact_cell is None:
                ledger.complete(name)
        return
    # Requester/buffer contents are already committed work-in-progress. They
    # cannot revive construction ghosts or be moved into a stage provider, so
    # accepting them here creates a false-ready plan that no bot can finish.
    stock = live_base.transferable_items(client, surface, force)
    # Submission releases a transient ledger reservation before bots collect
    # its items. Those still-visible ghosts remain a physical commitment.
    # Exact ghosts in this plan belong to its retry, not a second bill.
    pending = {}
    if hasattr(client, "command"):
        owned = tuple(
            (str(action["entity"]), (action["position"]["x"], action["position"]["y"]))
            for phase in plan.get("phases", [])
            for action in phase.get("actions", [])
            if action.get("action_type") == "place_ghost"
        )
        pending = live_base.pending_construction_items(
            client, surface, force, exclude=owned,
        )
    uncommitted = {
        item: max(0, count - pending.get(item, 0))
        for item, count in stock.items()
    }
    if ledger is not None:
        if reservation_claimants and not reserve_project and not preview_submission:
            # A combined preview can exclude several packets' exact ghosts.
            # Keep its temporary view of their commitments out of the ledger.
            ledger = ledger.projection()
        project = ledger.projects.get(name)
        if project is not None and not ledger.project_is_active(name):
            project = None
        # release_placed_mall_bill: a cell carrying a first-craft reserve owes this survey's
        # hardware plus that reserve. The reserve stays held but never gates placing hardware.
        craft = dict(project.first_craft) if project is not None else {}
        held = dict(sorted((Counter(required) + Counter(craft)).items())) if craft else required
        if (reserve_project or preview_submission) and (
            guarded_episode is not None or project is None or dict(project.required) != held
        ):
            sources, rates = _reservation_supply_estimates(
                client, surface, force, required, stock,
            )
            declaration = dict(source_producers=sources, expected_rates=rates, priority=reservation_priority,
                               **reservation_metadata(plan), **({"owed_hardware": True} if craft else {}))
            project = ledger.declare(name, required, uncommitted, **declaration)
        claimant_names = set(reservation_claimants)
        if project is not None:
            claimant_names.add(name)
        available = ledger.allocatable_stock(uncommitted, claimants=claimant_names)
        if project is not None:
            short_targets = ledger.shortage_targets(name, uncommitted)
            if craft:
                reserved = ledger.projects[name].reserved
                short_targets = {item: target for item, target in short_targets.items()
                                 if reserved.get(item, 0) < required.get(item, 0)}
        else:
            short_targets = {
                item: uncommitted.get(item, 0) + count - available.get(item, 0)
                for item, count in required.items()
                if available.get(item, 0) < count
            }
        if short_targets:
            shortage = MaterialShortage(
                name, {item: count + pending.get(item, 0)
                       for item, count in short_targets.items()}, stock,
            )
            if reservation_claimants and project is None:
                # Combined preflights report a network restock target to the
                # mall. Keep the actual plan bill and owner allocations too.
                shortage.details["material_allocation"] = {
                    item: {
                        "plan_required": required[item],
                        "allocatable": available.get(item, 0),
                        "transferable": stock.get(item, 0),
                        "foreign_pending": pending.get(item, 0),
                        "foreign_reservations": {
                            other.project_id: other.reserved[item]
                            for other in ledger.projects.values()
                            if other.project_id not in claimant_names
                            and ledger.project_is_active(other.project_id)
                            and other.reserved.get(item, 0) > 0
                        },
                    }
                    for item in short_targets
                }
                shortage.details["reservation_claimants"] = sorted(claimant_names)
            raise shortage
        if guarded_episode is not None:
            # Ignore changes in unrelated inventory: those holds can shrink
            # on any declaration even when this project spends none of it.
            for key, other in original.projects.items():
                if original.project_is_active(key) and any(
                    ledger.projects[key].reserved.get(item, 0) < other.reserved.get(item, 0) for item in required
                ):
                    raise WorkStateSignal(
                        f"{name}: projected bill would reduce {key} material holds",
                        code="material_projection_changed", classification="intended_difficulty",
                        state="supply_wait", details={"owner": name, "protected_owner": key},
                    )
            if reserve_project:
                # Same declaration, same stock snapshot; no failed probe writes a reservation.
                original.declare(name, required, uncommitted, **declaration)
        if preview_submission:
            emit(f"  {name}: projected submission affordable ({sum(required.values())} items, no hold)")
        else:
            emit(
                f"  {name}: material reservation ok "
                f"({sum(required.values())} ghost items allocated)"
            )
        return
    short = {
        item: count - uncommitted.get(item, 0)
        for item, count in required.items()
        if uncommitted.get(item, 0) < count
    }
    if short:
        raise MaterialShortage(
            name,
            {item: required[item] + pending.get(item, 0) for item in short},
            stock,
        )
    emit(f"  {name}: material check ok ({sum(required.values())} ghost items in stock)")


_DIRECT_MINED_INPUTS = frozenset({"coal", "copper-ore", "iron-ore", "stone"})


def _item_supply_chain_is_scheduled(
    client: RconClient, surface: str, force: str, item: str,
    visiting: frozenset[str] = frozenset(),
) -> bool:
    """Whether `item` and every solid prerequisite have live production."""
    if item in visiting:
        return False
    if item in _DIRECT_MINED_INPUTS:
        return extraction_state.resource_drill_count(
            client, surface, force, item,
        ) > 0
    recipe = LINE_RECIPES.get(item)
    if recipe is None or recipe.get("fluid_ingredients"):
        # Fluid provenance needs the chemical system's connected-flow survey;
        # absent that proof, an unfunded blueprint remains blocked.
        return False
    has_producer = live_base.find_line(
        client, surface, force, item, str(recipe["machine"]),
    ) is not None
    if not has_producer:
        try:
            from orchestrator.mall_bootstrap import active_bootstrap_loans
            has_producer = any(
                loan.target_item == item
                for loan in active_bootstrap_loans(client, surface, force)
            )
        except Exception:
            has_producer = False
    if not has_producer:
        return False
    parents = visiting | {item}
    return all(
        _item_supply_chain_is_scheduled(
            client, surface, force, str(ingredient), parents,
        )
        for ingredient in recipe.get("ingredients", ())
    )


def _shortage_has_complete_supply_chains(
    client: RconClient, surface: str, force: str, shortage: MaterialShortage,
) -> bool:
    """Whether all missing construction items are backed to raw extraction."""
    try:
        return all(
            _item_supply_chain_is_scheduled(
                client, surface, force, str(item),
            )
            for item in shortage.required
        )
    except (ValueError, live_base.TelemetryError):
        return False


def construction_supply_chain_is_scheduled(
    client: RconClient, surface: str, force: str, item: str,
) -> bool:
    """Whether a construction item can keep arriving after ghosts are placed."""
    try:
        return _item_supply_chain_is_scheduled(
            client, surface, force, item,
        )
    except (ValueError, live_base.TelemetryError):
        return False


def _submit(
    client: RconClient, bridge: GameBridge, surface: str, plan: dict, name: str,
    emit: Callable[[str], None], *, max_retries: int = 2,
    stage_coverage: Callable[[], None] | None = None,
    coverage_reserved_tiles: set[tuple[int, int]] | None = None,
    pre_dispatch: Callable[[], None] | None = None,
    allow_unfunded_ghosts: bool = False,
    reservation_priority: int = 50,
    require_funded: bool = False,
    reservation_owner: str | None = None,
    defer_infrastructure_wait: bool = False,
    yield_while_pending: bool = False,
    paired_mall: dict | None = None,
    after_removals: bool = False,
    preserve_poles: bool = False,
    guarded_episode: str | None = None,
) -> dict:
    """Submit a plan; if a tile is blocked, clear it ONLY when it's obviously
    safe map clutter (a tree, a rock -- never anything a force built) and
    retry. A collision with anything else means this exact placement is
    genuinely occupied -- raise so the caller picks a different spot instead
    of bulldozing real infrastructure.

    `stage_coverage` runs after the material check and before any ghost is
    submitted. An explicitly additive ``allow_unfunded_ghosts`` plan may place
    its legal, ownership-checked ghosts before missing construction items have
    producers; its persisted bill then drives those items through the mall.
    A booked plan may use a separate material reservation owner while retaining
    its placement name for ownership readback.
    Synchronous service infrastructure and destructive cutovers retain their
    funded boundaries. ``reservation_priority`` is forwarded to that persisted
    bill.
    ``guarded_episode`` is for extending a partial build: preserve every
    existing pole and recheck held materials before reserving more.
    ``require_funded`` is for infrastructure that the caller must observe
    synchronously: waiting inside that call would otherwise prevent the outer
    controller from producing a known shortage.
    ``yield_while_pending`` lets a caller that can resume its exact funded
    submission return to the director while its ghosts are still pending.
    An owned ``paired_mall`` with two new chests journals their deferred
    settings for the caller to commission after installation.
    """
    material_owner = reservation_owner or name
    if not any(phase.get("actions") for phase in plan.get("phases", [])):
        raise StuckError(f"{name}: proposed zero actions")
    # Keep caller-owned/persisted plan identities stable. A failed coverage or
    # material attempt may retry the same object later and must be converted
    # again so its synchronous infrastructure contract is not silently lost.
    from planners.fluid_machine_settings import complete_fluid_mirroring_settings
    selected_plan = plan
    plan = complete_fluid_mirroring_settings(plan)
    forbidden = {"infinity-chest", "infinity-pipe", "electric-energy-interface"}
    for phase in plan.get("phases", []):
        for action in phase.get("actions", []):
            if action.get("stamp_loan_baseline") and not supports_guarded_configuration(client, "loan_craft_baseline"):
                raise StuckError(
                    f"{name}: executor must support native loan craft baselines",
                    code="mall_loan_baseline_unsupported",
                    details={"plan": name, "surface": surface},
                )
            if action.get("inserter_filter") and not supports_guarded_configuration(client, "inserter_filter"):
                raise StuckError(
                    f"{name}: executor must support inserter filters",
                    code="inserter_filter_unsupported",
                    details={"plan": name, "surface": surface, "entity": action.get("entity")},
                )
            if action.get("entity") in forbidden and action.get("action_type") in {"place_entity", "place_ghost"}:
                raise StuckError(
                    f"{name}: sandbox supply entity cannot be constructed in the deterministic runtime",
                    code="direct_construction_forbidden", details={"entity": action["entity"]},
                )
    direct_actions = [a for phase in plan.get("phases", []) for a in phase.get("actions", [])
                      if a.get("action_type") == "place_entity"]
    from orchestrator.operation_invocations import acknowledged_layout, plan_sha256
    selected_hash = plan_sha256(selected_plan) if direct_actions else None
    if direct_actions and hasattr(client, "command"):
        force = plan.get("force", "player")
        targets = tuple((a["entity"], (a["position"]["x"], a["position"]["y"])) for a in direct_actions)
        existing = live_base.construction_entity_states(client, surface, force, targets)
        pending = tuple(target for target, state in existing.items() if state == "pending")
        invocations = getattr(bridge, "operation_invocations", None)
        if pending and invocations is not None and invocations.has_acknowledged_construction_wait(
            name, selected_hash, surface, force, reservation_owner=material_owner,
        ):
            # Already-funded ghosts can have their items in flight. Observe
            # the same construction before the material gate can rebill it.
            try:
                _await_bot_built_infrastructure(
                    client, surface, force, pending, emit, owner=name,
                    plan_hash=selected_hash, reservation_owner=material_owner,
                )
            except StuckError as error:
                if error.code == "construction_coverage_required" and stage_coverage is not None:
                    stage_coverage()
                raise
            existing = live_base.construction_entity_states(client, surface, force, targets)
        for action, target in zip(direct_actions, targets, strict=True):
            if existing[target] == "installed":
                action["action_type"] = "configure_entity"
                pos = action["position"]
                pos["x"], pos["y"] = native_construction_position(target[0], *target[1])
    # Chest inventories/request sections may not exist on ghosts. Apply those
    # settings only after bots build the actual entity; never revive it here.
    pending_configuration = []
    setting_fields = {
        "logistic_request", "logistic_requests", "logistic_sections",
        "clear_logistic_groups", "inventory_limit", "clear_inventory_limit",
        "logistic_condition",
        "clear_logistic_condition", "input_priority", "output_priority", "recipe", "mirroring", "release_cell",
    }
    for action in direct_actions:
        if action["action_type"] == "place_entity" and setting_fields.intersection(action):
            configured = copy.deepcopy(action)
            configured["action_type"] = "configure_entity"
            pending_configuration.append(configured)
            for field in setting_fields:
                action.pop(field, None)
    converted_infrastructure = _ghostify_direct_infrastructure(plan)
    # An owned paired half with two new chests can finish from its recorded
    # settings. Shared/already configured chests keep the synchronous path.
    managed_mall = (paired_mall is not None and paired_mall["owner"] == material_owner and require_funded and
                    [a["entity"] for a in pending_configuration] == ["requester-chest", "passive-provider-chest"])
    consume_plan_submission(name)
    clear_plan_clutter(client, surface, plan, emit)
    try:
        relocate_obstructing_poles(
            client, bridge, surface, plan.get("force", "player"), plan, name, emit, _submit,
            **({"preserve": True} if preserve_poles or guarded_episode is not None else {}),
        )
    except PoleObstruction as obstruction:
        raise StuckError(
            str(obstruction), code="power_pole_obstruction", details=obstruction.details,
        ) from obstruction
    try:
        assert_affordable(
            client, surface, plan.get("force", "player"), plan, material_owner, emit,
            True, (), reservation_priority,
            **({"after_removals": True} if after_removals else {}),
            **({"guarded_episode": guarded_episode} if guarded_episode is not None else {}),
        )
    except MaterialShortage as shortage:
        converted_items = {
            entity for entity, _position in converted_infrastructure
        }
        if require_funded or guarded_episode is not None or (
            converted_infrastructure
            and (
                not allow_unfunded_ghosts
                or bool(converted_items.intersection(shortage.required))
            )
        ):
            raise
        ledger = active_material_ledger()
        project = ledger.projects.get(material_owner) if ledger is not None else None
        if project is not None and project.hold_until_producing:
            raise
        # Bots cannot distinguish this blueprint's items from another
        # project's reserved stock. Additive submission may wait for new
        # supply, but must not expose a foreign reservation to construction.
        if ledger is not None and any(
            other.project_id != material_owner
            and ledger.project_is_active(other.project_id)
            and any(other.reserved.get(item, 0) > 0 for item in shortage.required)
            for other in ledger.projects.values()
        ):
            raise
        if not allow_unfunded_ghosts:
            producer_backed = _shortage_has_complete_supply_chains(
                client, surface, plan.get("force", "player"), shortage,
            )
            if not producer_backed:
                raise
        emit(
            f"  CONSTRUCTION BACKLOG: {name} is short "
            + ", ".join(
                f"{item}={count - shortage.available.get(item, 0)}"
                for item, count in sorted(shortage.required.items())
            )
            + (
                "; placing the additive blueprint now so its exact bill "
                "drives mall priority"
                if allow_unfunded_ghosts else
                "; placing coherent ghosts while scheduled producers catch up"
            )
        )
    # A stage callback owns the whole district's reservations. Let it site
    # supply before construction, then independently check the dispatch.
    config = active_session_config()
    chests = ()
    if config and config.roboport_area_planning and hasattr(client, "command"):
        chests = _new_logistic_chests(plan)
        if chests and stage_coverage is None:
            added = _stage_chest_coverage(client, bridge, surface, plan, emit, chests, coverage_reserved_tiles)
            if added and require_funded:
                assert_affordable(
                    client, surface, plan.get("force", "player"), plan, material_owner, emit,
                    True, (), reservation_priority, after_removals=after_removals, guarded_episode=guarded_episode,
                )
    if stage_coverage is not None:
        stage_coverage()
    authorization = build_layout_authorization([(name, plan)])
    # Removal-only replacement plans place nothing by design;
    # the executor counts only place actions, so demanding attempted
    # placements here killed every retirement with "silent churn" after the
    # removals had already run (live run of 2026-08-24 15:16).
    expected_placements = sum(
        1
        for phase in plan.get("phases", [])
        for action in phase.get("actions", [])
        if action.get("action_type") in {
            "place_entity", "place_ghost", "place_tile_ghost",
        }
    )
    for attempt in range(max_retries + 1):
        consume_plan_submission(f"{name}#retry{attempt}")
        if chests and (attempt or stage_coverage is not None):
            _verify_logistic_service(client, surface, plan.get("force", "player"), chests)
        if pre_dispatch is not None:
            pre_dispatch()  # Recheck the selected transaction after staging, before fencing its owner.
        ledger = active_material_ledger()
        if ledger is not None and reservation_owner is not None and expected_placements:
            ledger.begin_compact_dispatch(material_owner)
        capture = (bridge.operation_invocations.capture_paired_mall(
                       plan, paired_mall={**paired_mall, "settings": pending_configuration,
                                          "selected_plan_sha256": selected_hash})
                   if managed_mall else nullcontext())
        with capture:
            report = load_json(bridge.build_layout(authorization, plan))
        if expected_placements and report.get("attempted_placements") == 0:
            raise StuckError(
                f"{name}: execution attempted zero placements; refusing silent churn"
            )
        if report.get("ok"):
            if expected_placements:
                emit(
                    f"{name}: placed {report['succeeded_placements']} actions "
                    f"({report['placed_ghosts']} ghosts, "
                    f"{report['placed_entities']} entities)"
                )
            else:
                configured = sum(
                    action.get("action_type") == "configure_entity"
                    for phase in plan.get("phases", [])
                    for action in phase.get("actions", [])
                )
                emit(
                    f"{name}: applied {configured} configuration action(s); "
                    "no placements required"
                )
            script_output = getattr(bridge, "script_output", None)
            if script_output:
                append_plan_reservation(script_output, name, plan)
            ledger = active_material_ledger()
            if ledger is not None:
                ledger.mark_constructing(
                    material_owner, live_base.available_items(
                        client, surface, plan.get("force", "player"),
                    ),
                )
            if converted_infrastructure and (not defer_infrastructure_wait or pending_configuration):
                _await_bot_built_infrastructure(
                    client, surface, plan.get("force", "player"),
                    converted_infrastructure, emit, owner=name,
                    plan_hash=selected_hash, reservation_owner=material_owner,
                    submitted_hash=plan_sha256(plan),
                    yield_while_pending=(yield_while_pending or managed_mall) and require_funded
                    and acknowledged_layout(report),
                )
            if pending_configuration and not managed_mall:
                configuration_plan = {
                    "surface": surface, "force": plan.get("force", "player"),
                    "phases": [{"name": "configure_bot_built", "actions": pending_configuration}],
                }
                _submit(client, bridge, surface, configuration_plan, name + "_configure", emit)
            return report
        cleared_any = False
        blocking = []
        for failure in report.get("placement_failures", []):
            if failure.get("reason") == "configure_target_missing":
                pos = failure.get("position")
                occupant = (
                    live_base.entity_at(client, surface, (pos["x"], pos["y"]))
                    if pos and hasattr(client, "command") else None
                )
                blocking.append({**failure, **({"occupant": occupant} if occupant is not None else {})})
                continue
            if failure.get("reason") != "exact_position_occupied_by_different_entity":
                blocking.append(failure)
                continue
            position = (failure["position"]["x"], failure["position"]["y"])
            occupant = live_base.entity_at(client, surface, position)
            if occupant and live_base.is_safe_to_clear(occupant):
                emit(f"  clearing {occupant['name']} at {position} (map clutter) to make room")
                live_base.remove_entity_at(client, surface, position)
                cleared_any = True
            else:
                blocking.append({**failure, "occupant": occupant})
        if blocking and all(str(b.get("reason", "")).startswith("release_") for b in blocking):
            # A mall cell's loan release was refused (ownership/recipe/recovery state), not a placement collision.
            raise StuckError(
                f"{name}: mall cell release refused -- {blocking[:3]}",
                code="mall_cell_lifecycle_conflict",
                details={"plan": name, "surface": surface, "force": plan.get("force", "player"),
                         "reasons": sorted({b.get("reason") for b in blocking}), "blockers": blocking[:3]},
            )
        if blocking and all(
            str(b.get("reason", "")) == "configure_target_missing"
            and (b.get("occupant") or {}).get("type") == "entity-ghost"
            for b in blocking
        ):
            # Configuration raced bot construction: the target is still an
            # unbuilt ghost at the expected tile, not a real collision.
            raise WorkStateSignal(
                f"{name}: configuration target is still an unbuilt ghost -- {blocking[:3]}",
                code="infrastructure_construction_wait",
                classification="intended_difficulty",
                state="constructing",
                details={"plan": name, "surface": surface, "force": plan.get("force", "player"),
                         "blocking_count": len(blocking), "blockers": blocking[:3]},
            )
        if blocking:
            raise StuckError(
                f"{name}: blocked by real infrastructure, not map clutter -- needs a "
                f"different placement (go around, not through): {blocking[:3]}",
                code="infrastructure_collision",
                details=infrastructure_collision_details(name, surface, plan.get("force", "player"), blocking),
            )
        if not cleared_any:
            raise StuckError(f"{name}: {report['failed_placements']} placement(s) failed: "
                              f"{report['placement_failures']}")
        emit(f"  retrying {name} after clearing obstruction(s) ({attempt + 1}/{max_retries})")
    raise StuckError(f"{name}: still blocked after {max_retries} clutter-clearing retries")


def _await_built_status(
    client: RconClient, surface: str, position: Point,
    *, timeout_seconds: float = _GHOST_BUILD_SECONDS, poll_seconds: float = 2.0,
) -> str | None:
    """The entity's status once it exists, or None if it never got built.

    A ghost has no status, so polling has to distinguish "not there yet" from
    "not going to be there". Fast sessions re-observe pending ghosts on the
    next operation instead of waiting inside the current call.
    """
    deadline = time.monotonic() + scaled_wait_seconds(timeout_seconds, fast_seconds=0.0)
    effective_poll = scaled_poll_seconds(poll_seconds)
    while True:
        status = live_base.entity_status_name(client, surface, position)
        if status is not None or time.monotonic() >= deadline:
            return status
        consume_wait(f"ghost_build@{position}")
        time.sleep(effective_poll)


def _power_bridge_hops(
    start: Point, end: Point, spacing: float, blocked: set[tuple[int, int]],
    *, orthogonal: bool = False,
) -> list[Point]:
    """Shortest deterministic pole chain whose real centres avoid blockers.

    Medium poles snap to half-tile centres. Generic rounded route points can
    therefore move another half tile on each axis when Factorio places them.
    Generate the actual half-tile centres here so route scoring and wire
    geometry agree with the entities that will exist.  `spacing` is wire reach
    (nine tiles for a medium pole), not its seven-tile supply-area width.
    """

    def pole_centre(point: Point) -> Point:
        return (math.floor(point[0]) + 0.5, math.floor(point[1]) + 0.5)

    def leg_hops(
        leg_start: Point, leg_end: Point, *, include_end: bool,
    ) -> list[Point] | None:
        """Return a legal straight-line leg at any angle.

        Fractional samples are snapped before their edges are checked.  This
        lets a clear diagonal use the full wire reach, while increasing the
        segment count when snapping would make an apparent nine-tile edge too
        long.
        """
        actual_end = pole_centre(leg_end) if include_end else leg_end
        span = distance(leg_start, actual_end)
        if span == 0:
            return []
        minimum_segments = max(1, math.ceil(span / spacing))
        if orthogonal and leg_start[0] != actual_end[0] and leg_start[1] != actual_end[1]:
            return None
        for segments in range(minimum_segments, minimum_segments + 9):
            points = [
                pole_centre((
                    leg_start[0] + (actual_end[0] - leg_start[0]) * step / segments,
                    leg_start[1] + (actual_end[1] - leg_start[1]) * step / segments,
                ))
                for step in range(1, segments)
            ]
            points = list(dict.fromkeys(points))
            if include_end:
                points.append(actual_end)
            chain = [leg_start, *points, actual_end]
            if all(
                distance(left, right) <= spacing
                for left, right in zip(chain, chain[1:])
            ):
                return points
        return None

    horizontal = l_route(start, end)
    vertical = [start, (start[0], end[1]), end]
    # Resource-protected corridors stay orthogonal so a mine edge is treated as
    # a real boundary rather than something a diagonal can cut through.
    routes = [horizontal, vertical] if orthogonal else [[start, end], horizontal, vertical]
    for offset in (-128, -64, -32, -16, 16, 32, 64, 128):
        routes.extend((
            [start, (start[0], start[1] + offset),
             (end[0], start[1] + offset), end],
            [start, (start[0] + offset, start[1]),
             (start[0] + offset, end[1]), end],
        ))

    candidates = []
    for route in routes:
        route = [point for index, point in enumerate(route)
                 if index == 0 or point != route[index - 1]]
        hops: list[Point] = []
        cursor = route[0]
        route_legal = True
        legs = list(zip(route, route[1:]))
        for index, (_leg_start, leg_end) in enumerate(legs):
            # Intermediate route corners are poles and must use their actual
            # snapped centre as the start of the next leg.
            include_end = index < len(legs) - 1
            leg = leg_hops(cursor, leg_end, include_end=include_end)
            if leg is None:
                route_legal = False
                break
            hops.extend(leg)
            cursor = pole_centre(leg_end) if include_end else leg_end
        if not route_legal:
            continue
        # A detour can double back through a previous pole. Removing duplicate
        # hops would splice two legal legs into an out-of-reach wire.
        chain = [start, *hops, end]
        if len(chain) != len(set(chain)) or any(
            distance(left, right) > spacing for left, right in zip(chain, chain[1:])
        ):
            continue
        collisions = sum((math.floor(x), math.floor(y)) in blocked for x, y in hops)
        length = sum(distance(a, b) for a, b in zip(route, route[1:]))
        candidates.append((collisions, length, tuple(route), hops))
    if candidates:
        collisions, _length, _route, hops = min(
            candidates,
            key=lambda item: (item[0], len(item[3]), item[1], item[2]),
        )
    if not candidates or collisions:
        # A winding coast or occupied corridor can block every fixed route.
        hops = _searched_bridge_hops(start, end, spacing, blocked, orthogonal=orthogonal)
    config = active_session_config()
    if config and config.costly_bridge_route_search:
        return _cheaper_bridge_hops(start, end, spacing, blocked, hops, orthogonal=orthogonal)
    return hops


def _costly_bridge_hop_limit(start: Point, end: Point, spacing: float) -> int:
    """Most bridge poles a clean fixed detour may use before a search is worth running.

    A straight chain needs ``ceil(gap / spacing) - 1`` poles; twice that plus two
    leaves ordinary L-routes and short dodges alone.
    """
    return 2 * max(0, math.ceil(distance(start, end) / spacing) - 1) + 2


def _cheaper_bridge_hops(
    start: Point, end: Point, spacing: float, blocked: set[tuple[int, int]],
    hops: list[Point], *, orthogonal: bool = False,
) -> list[Point]:
    """ops_costly_bridge_route_search: replace a needlessly long clean detour.

    Both the fixed routes and the coarse search can miss a clear short
    crossing. Bound the retry by the cost of the current chain, and keep
    the original unless every pole and wire of a cheaper route checks out.
    """
    if len(hops) <= _costly_bridge_hop_limit(start, end, spacing):
        return hops
    try:
        searched = _searched_bridge_hops(
            start, end, spacing, blocked, orthogonal=orthogonal,
            max_length=len(hops) * (spacing + 0.01), aligned_goal=orthogonal,
        )
    except ValueError:
        return hops
    chain = [start, *searched, end]
    legal = (
        len(searched) < len(hops)
        and not any((math.floor(x), math.floor(y)) in blocked for x, y in searched)
        and all(distance(left, right) <= spacing for left, right in zip(chain, chain[1:]))
        and (not orthogonal or all(
            min(abs(left[0] - right[0]), abs(left[1] - right[1])) <= 0.5
            for left, right in zip(chain, chain[1:])
        ))
    )
    return searched if legal else hops


def _searched_bridge_hops(
    start: Point, end: Point, spacing: float, blocked: set[tuple[int, int]],
    *, orthogonal: bool = False, max_length: float | None = None, aligned_goal: bool = False,
) -> list[Point]:
    """A* over free tiles for a pole chain from `start` to within reach of `end`.

    Hop lengths are capped at `spacing` in every direction -- diagonals use a
    shorter offset so their true distance stays inside wire reach rather than
    overshooting it by root two, which would produce a chain that looks
    connected and is not.  ``max_length`` prunes any partial chain whose
    length plus the straight remaining gap exceeds it; ``aligned_goal`` makes
    the last wire to ``end`` axis-aligned too.  Both default off.
    """
    cardinal = max(2, int(spacing) - 1)
    diagonal = max(1, int((spacing - 1) / 1.415))
    from orchestrator import session_semantics
    coarse_lattice = session_semantics.integrate_behavior("bridge_hop_lattice")
    if coarse_lattice:
        # Start with the trial's coarse hop lattice for operation sessions.
        steps = [(cardinal, 0), (-cardinal, 0), (0, cardinal), (0, -cardinal)]
    else:
        # Shorter hops let a legal route escape a blocked coarse hop lattice.
        steps = [(dx, dy) for hop in range(cardinal, 0, -1)
                 for dx, dy in ((hop, 0), (-hop, 0), (0, hop), (0, -hop))]
    if not orthogonal:
        if coarse_lattice:
            steps.extend([
                (diagonal, diagonal), (diagonal, -diagonal),
                (-diagonal, diagonal), (-diagonal, -diagonal),
            ])
        else:
            steps.extend((dx, dy) for hop in range(diagonal, 0, -1)
                         for dx, dy in ((hop, hop), (hop, -hop), (-hop, hop), (-hop, -hop)))
    margin = 96
    min_x, max_x = min(start[0], end[0]) - margin, max(start[0], end[0]) + margin
    min_y, max_y = min(start[1], end[1]) - margin, max(start[1], end[1]) + margin

    origin = (math.floor(start[0]), math.floor(start[1]))

    def position(tile: tuple[int, int]) -> Point:
        return start if tile == origin else (tile[0] + 0.5, tile[1] + 0.5)

    # The deterministic route prefers fewer poles on equal-length paths.
    hop_penalty = 0.0 if coarse_lattice else 0.01

    def search(offsets, first_offsets):
        frontier = [(distance(start, end), origin)]
        came: dict[tuple[int, int], tuple[int, int] | None] = {origin: None}
        spent = {origin: 0.0}
        while frontier:
            priority, node = heapq.heappop(frontier)
            point = position(node)
            remaining = distance(point, end)
            if priority > spent[node] + remaining:
                continue
            if remaining <= spacing and (not aligned_goal or min(
                abs(point[0] - end[0]), abs(point[1] - end[1]),
            ) <= 0.5):
                chain: list[Point] = []
                cursor: tuple[int, int] | None = node
                while cursor is not None:
                    chain.append(position(cursor))
                    cursor = came[cursor]
                chain.reverse()
                return [hop for hop in chain[1:] if hop != end]
            for dx, dy in first_offsets if node == origin else offsets:
                nxt = (node[0] + dx, node[1] + dy)
                if nxt in blocked or not (min_x <= nxt[0] <= max_x and min_y <= nxt[1] <= max_y):
                    continue
                next_point = position(nxt)
                edge = distance(point, next_point)
                if edge > spacing:
                    continue
                moved = spent[node] + edge + hop_penalty
                if max_length is not None and moved + distance(next_point, end) > max_length:
                    continue
                if moved < spent.get(nxt, math.inf):
                    spent[nxt] = moved
                    came[nxt] = node
                    heapq.heappush(frontier, (moved + distance(next_point, end), nxt))
        return None

    hops = search(steps, steps)
    if hops is not None and (max_length is None or len(hops) <= _costly_bridge_hop_limit(start, end, spacing)):
        return hops

    # Equal-length hops sample a lattice and can miss a shorter legal move
    # through a crowded exit. Search all real wire lengths before refusing.
    radius = math.ceil(spacing)
    candidates = [(dx, dy) for dx in range(-radius, radius + 1) for dy in range(-radius, radius + 1)
                  if (dx or dy) and (not orthogonal or dx == 0 or dy == 0)]
    offsets = [(dx, dy) for dx, dy in candidates if math.hypot(dx, dy) <= spacing]
    first_offsets = [(dx, dy) for dx, dy in candidates
                     if distance(start, position((origin[0] + dx, origin[1] + dy))) <= spacing]
    refined = search(offsets, first_offsets)
    if refined is not None and (hops is None or len(refined) < len(hops)):
        return refined
    if hops is not None:
        return hops
    raise ValueError("no unobstructed power route is available")


def _long_reach_bridge_hops(
    start: Point, end: Point, start_name: str, end_name: str,
    pole_name: str, blocked: set[tuple[int, int]], *, orthogonal: bool = False,
) -> list[Point] | None:
    """Fewest stocked 2x2 poles along a legal corridor, with honest end reach."""
    try:
        corridor = _power_bridge_hops(
            start, end, 4.0, blocked, orthogonal=orthogonal,
        )
    except ValueError:
        return None
    candidates = list(dict.fromkeys(
        (float(round(x)), float(round(y))) for x, y in corridor
    ))
    candidates = [
        point for point in candidates
        if not (footprint_tile_indices(point, 2) & blocked)
        and point not in {start, end}
    ]
    points = [start, *candidates, end]
    names = [start_name, *([pole_name] * len(candidates)), end_name]
    paths: dict[int, list[Point]] = {0: []}
    for right in range(1, len(points)):
        options = [
            paths[left] + ([] if right == len(points) - 1 else [points[right]])
            for left in range(right) if left in paths
            if distance(points[left], points[right]) <= min(
                POLE_SPECS[names[left]]["wire"], POLE_SPECS[names[right]]["wire"],
            )
            # Wire reach permits overlap; entity footprints do not.
            and not (
                footprint_tile_indices(points[left], int(POLE_SPECS[names[left]]["size"]))
                & footprint_tile_indices(points[right], int(POLE_SPECS[names[right]]["size"]))
            )
        ]
        if options:
            paths[right] = min(options, key=lambda path: (len(path), path))
    return paths.get(len(points) - 1)


def _hookup_pole_position(
    client: RconClient, surface: str, consumer: Point,
    blocked: set[tuple[int, int]], toward: Point, pole_name: str,
    *, consumer_footprint: int | None = None,
) -> Point | None:
    """Where to park the pole that will actually SUPPLY an unwired consumer.

    A pole chain that merely arrives near a consumer does not power it: the
    consumer has to sit inside a pole's supply area. Chain hops land up to a
    full spacing apart, so the last one can stop well outside that area -- which
    is how a bridged roboport ends up built, connected and still dead.
    """
    candidates = _hookup_pole_candidates(
        client, surface, consumer, blocked, toward, pole_name,
        consumer_footprint=consumer_footprint,
    )
    if not candidates:
        return None
    return min(candidates, key=lambda spot: distance(spot, toward))


def _hookup_pole_candidates(
    client: RconClient, surface: str, consumer: Point,
    blocked: set[tuple[int, int]], toward: Point, pole_name: str,
    *, also_supply: Sequence[tuple[Point, int]] = (),
    consumer_footprint: int | None = None,
) -> list[Point]:
    """Return legal terminal-pole positions covering ``consumer``.

    Keep this separate from the chooser so a fully occupied supply area can
    report how many geometric candidates existed versus how many survived the
    live occupancy survey.  The distinction is useful when a stage's own
    ghosts filled the area before its power anchor was reserved.
    """
    entity = live_base.entity_at(client, surface, consumer)
    footprint = (
        ENTITY_FOOTPRINTS.get(entity["name"], 1)
        if entity else (consumer_footprint or 1)
    )
    return hookup_pole_sites(consumer, footprint, blocked, pole_name, also_supply=also_supply)


def hookup_pole_sites(
    consumer: Point, footprint: int, blocked: set[tuple[int, int]], pole_name: str,
    *, also_supply: Sequence[tuple[Point, int]] = (),
) -> list[Point]:
    """Find terminal pole footprints for either live or planned electric loads."""
    supply = POLE_SPECS[pole_name]["supply"]
    reach = supply + footprint / 2
    span = math.ceil(reach)
    pole_size = int(POLE_SPECS[pole_name]["size"])
    candidates = [
        spot
        for tile_x in range(math.floor(consumer[0] - span), math.ceil(consumer[0] + span))
        for tile_y in range(math.floor(consumer[1] - span), math.ceil(consumer[1] + span))
        for spot in [
            (tile_x + 0.5, tile_y + 0.5)
            if pole_size == 1 else (float(tile_x), float(tile_y))
        ]
        if max(abs(spot[0] - consumer[0]), abs(spot[1] - consumer[1])) < reach
        and footprint_tile_indices(spot, pole_size).isdisjoint(blocked)
        and all(max(abs(spot[0] - point[0]), abs(spot[1] - point[1])) < supply + size / 2
                for point, size in also_supply)
    ]
    return candidates


def _defer_power_hookup(
    near_position: Point, target_position: Point, pole_name: str,
    *, geometric_candidates: int, blocked_candidates: int,
    owners: Sequence[Mapping[str, object]] | None = None,
) -> None:
    """Yield a retryable power wait instead of aborting on a packed area."""
    # Import lazily: autonomous_builder imports this module's services during
    # startup, while the signal class lives in the higher-level controller.
    from orchestrator.autonomous_builder import ProductionPrerequisiteDeferred

    details: dict[str, object] = {
        "near_position": [near_position[0], near_position[1]],
        "target_position": [target_position[0], target_position[1]],
        "pole_name": pole_name,
        "geometric_candidates": geometric_candidates,
        "blocked_candidates": blocked_candidates,
        "prerequisite": "a free power hookup site",
    }
    if owners:
        details["occupying_entities"] = list(owners)
    raise ProductionPrerequisiteDeferred(
        f"power hookup at {near_position} has no free {pole_name} anchor; "
        "waiting for a retryable placement opportunity",
        code="power_bridge_anchor_wait", state="power_wait", details=details,
    )


def _corridor_preference(placements: list[tuple[str, Point]]) -> tuple:
    """Fewest poles, then least land; names only break exact ties.

    Comparing placements alone ranked "big-electric-pole" before
    "medium-electric-pole" alphabetically, so equal-length routes ended in a
    2x2 pole where a 1x1 one served (live 2026-10-15, (58, 35)).
    """
    land = sum(int(POLE_SPECS[name]["size"]) ** 2 for name, _point in placements)
    return len(placements), land, placements


def _release_cliff_blocked_hops(client, surface, force, pending, emit) -> bool:
    """ops_science_commissioning: withdraw our own bridge ghosts that sit on a cliff.

    Bots can never revive them, yet the bridge waited on one such pole until four supply runs
    ended. Only act once nothing else in the plan is still building, both native checks agree,
    and the next survey will route around the tile. Anything less keeps the ordinary wait.
    """
    config = active_session_config()
    if not (config and getattr(config, "science_commissioning", False)):
        return False
    try:
        blocked = [
            (record["entity"], tuple(record["position"]))
            for record in _construction_ghost_diagnostics(client, surface, force, pending)
            if record.get("reason") == "placement_blocked" and record.get("can_revive") is False
            and any("cliff" in str(name).partition("@")[0] for name in record.get("overlap_entities") or ())
        ]
        if not blocked or set(blocked) != set(pending):
            return False
        xs, ys = zip(*(position for _, position in blocked), strict=True)
        cliffs = live_base.cliff_tiles(
            client, surface, (min(xs) - 4, min(ys) - 4), (max(xs) + 4, max(ys) + 4))
        if not all(footprint_tile_indices(position, int(POLE_SPECS[name]["size"])) & cliffs
                   for name, position in blocked):
            return False
        cleared = [live_base.remove_ghost_at(client, surface, force, name, position).cleared
                   for name, position in blocked]
    except (RuntimeError, OSError, ValueError, KeyError):
        return False
    if not all(cleared):
        return False
    emit("  POWER BRIDGE REROUTE (ops_science_commissioning): cliff blocks "
         + ", ".join(f"{name}@{position}" for name, position in blocked) + "; planning another route")
    return True


_COVERING_BRIDGE_GAP: ContextVar[bool] = ContextVar("covering_bridge_gap", default=False)


def _cover_bridge_gap(client, bridge, surface, force, error, emit, reserved_tiles) -> None:
    """ops_science_commissioning: reach a bridge pole that stands between two ports' service.

    No bot can build it, so the same bridge was refused 27 times (sizing 206167). Ask the normal
    coverage planner for a port. Its own power hookup must not start another gap.
    """
    config = active_session_config()
    target = error.details.get("target")
    if (not (config and getattr(config, "science_commissioning", False)) or error.code != "construction_coverage_required"
            or not target or _COVERING_BRIDGE_GAP.get()):
        return
    token = _COVERING_BRIDGE_GAP.set(True)
    try:
        emit(f"  POWER BRIDGE GAP (ops_science_commissioning): extending construction service to {tuple(target)}")
        extend_roboport_coverage(client, bridge, surface, force, tuple(target), emit, reserved_tiles=reserved_tiles)
    finally:
        _COVERING_BRIDGE_GAP.reset(token)


def _resume_power_bridge(client, invocations, surface, force, target, emit):
    """Read the previous bridge before its own ghosts can affect a new route."""
    plan = invocations.acknowledged_power_bridge_wait(surface, force, target)
    if plan is None:
        return False, None
    from orchestrator.operation_invocations import plan_sha256

    placements = tuple(
        (action['entity'], (action['position']['x'], action['position']['y']))
        for phase in plan['phases'] for action in phase['actions']
    )
    states = live_base.construction_entity_states(client, surface, force, placements)
    pending = [placement for placement, state in states.items() if state == 'pending']
    if pending:
        if _release_cliff_blocked_hops(client, surface, force, pending, emit):
            return False, None
        _await_bot_built_infrastructure(
            client, surface, force, pending, emit, owner='power_bridge',
            submitted_hash=plan_sha256(plan), yield_while_pending=True,
        )
    if 'unplaced' in states.values():
        return False, None  # The remaining footprint needs a fresh route.
    if plan["phases"][0]["name"] == _POWER_BRIDGE_PREFIX_PHASE:
        # The last installed hop can now anchor a new route. Its generation
        # alone cannot certify that the original consumer is powered.
        name, frontier = placements[-1]
        if (live_base.network_generation_kw(client, surface, force, frontier) or 0) > 0:
            return False, (frontier, name)
        return False, None
    # A nearer pole can report generation even while the bridge is disconnected.
    exact_pole = target if live_base.pole_network_id(client, surface, target) is not None else placements[-1][1]
    generation = live_base.network_generation_kw(client, surface, force, exact_pole)
    return generation is not None and generation > 0, None


def _funded_bridge_prefix(placements, stock):
    remaining = dict(stock)
    for index, (name, _position) in enumerate(placements):
        if remaining.get(name, 0) <= 0:
            return index
        remaining[name] -= 1
    return len(placements)


def _tail_restock_shortage(shortage, tail, ledger, uncommitted):
    """Name the stock that lets the next attempt fund the whole remaining bridge tail.

    The next-hop refusal names one pole. Waiting partial holders absorb that pole before the
    bridge preview sees it, so restock the tail plus their deficit. Only the reported number
    changes: funding and legality still run on the next attempt.
    """
    tail_bill = Counter(name for name, _ in tail)
    next_bill = Counter(name for name, _ in tail[:1])
    deficit: Counter[str] = Counter()
    if ledger is not None:
        projected = ledger.projection()
        projected.allocatable_stock(uncommitted, claimant="power_bridge")  # rebalance a copy; never saved
        for project in projected.projects.values():
            if project.project_id != "power_bridge" and projected.project_is_active(project.project_id):
                for item in tail_bill:
                    deficit[item] += max(0, project.required.get(item, 0) - project.reserved.get(item, 0))
    required = dict(shortage.required)
    for item, count in tail_bill.items():
        required[item] = required.get(item, 0) + count - next_bill[item] + deficit[item]
    raised = MaterialShortage(shortage.stage, required, shortage.available)
    raised.details.update({k: v for k, v in shortage.details.items() if k not in {"required", "available", "stage"}})
    raised.details.update(next_hop_required=dict(shortage.required), tail_restock_bill=dict(tail_bill),
                          partial_deficit=dict(+deficit))
    return raised


def _restock_bridge_tail(client, surface, force, shortage, tail):
    """The whole-tail shortage, or None to keep the next-hop refusal (last hop, or unreadable stock)."""
    if len(tail) < 2:
        return None
    try:
        return _tail_restock_shortage(shortage, tail, active_material_ledger(),
                                      _uncommitted_construction_stock(client, surface, force, tail))
    except (RuntimeError, OSError, ValueError):
        return None


def _power_bridge_plan(surface, force, placements, *, prefix=False):
    phase = _POWER_BRIDGE_PREFIX_PHASE if prefix else "power_bridge"
    actions = [
        {"action_type": "place_ghost", "entity": entity, "position": {"x": x, "y": y}}
        for entity, (x, y) in placements
    ]
    return {"phases": [{"name": phase, "actions": actions}], "surface": surface, "force": force}


def _can_finish_bridge(client, bridge, surface, force, placements, emit):
    """Quote the complete route without acquiring a hold or shrinking other pole holds."""
    episode = getattr(bridge, "episode_id", None)
    if not episode:
        return False
    plan = _power_bridge_plan(surface, force, placements)
    try:
        assert_affordable(client, surface, force, plan, "power_bridge", emit,
                          preview_submission=True, guarded_episode=episode)
    except (MaterialShortage, live_base.TelemetryError):
        return False
    except WorkStateSignal as wait:
        if wait.code != "material_projection_changed":
            raise
        emit(f"  POWER BRIDGE: keeping prefix; {wait}")
        return False
    return True


def power_grid_anchor(
    client: RconClient, surface: str, force: str, position: Point,
) -> tuple[Point, str] | None:
    """Find a pole on the exact consumer's electric network."""
    x, y = position
    if not all(math.isfinite(value) for value in (x, y)):
        raise ValueError("power operation needs a finite position")
    query = (
        f"local s=game.surfaces[{json.dumps(surface)}];"
        f"local f=game.forces[{json.dumps(force)}];local x,y={x},{y};"
        "local grid=nil;"
        "for _,e in pairs(s.find_entities_filtered{force=f,position={x,y},radius=0.01}) do "
        "local ok,id=pcall(function() return e.electric_network_id end);"
        "if ok and id then grid=id;break end end;"
        "if not grid then rcon.print('NONE');return end;"
        "local best,bd=nil,math.huge;"
        "for _,p in pairs(s.find_entities_filtered{force=f,type='electric-pole'}) do "
        "if p.electric_network_id==grid then "
        "local d=(p.position.x-x)^2+(p.position.y-y)^2;"
        "if d<bd then best,bd=p,d end end end;"
        "rcon.print(best and (best.position.x..' '..best.position.y..' '..best.name) or 'NONE')"
    )
    raw = live_base.run_silent_command(client, query).strip()
    if raw == "NONE":
        return None
    try:
        x, y, name = raw.split()
        anchor = (float(x), float(y))
        if not all(math.isfinite(value) for value in anchor):
            raise ValueError("invalid electric pole")
        return anchor, name
    except ValueError as error:
        raise live_base.TelemetryError(f"malformed power anchor survey: {raw!r}") from error


def advance_power_bridge(client, bridge, surface, force, position, emit) -> dict:
    """Recover an unwired consumer or bridge its existing dead network."""
    endpoint = position
    try:
        anchor = power_grid_anchor(client, surface, force, position)
        if anchor is not None:
            endpoint = anchor[0]
        generation = live_base.network_generation_kw(client, surface, force, endpoint) if anchor else None
        if generation is None or generation <= 0:
            extend_power(client, bridge, surface, force, endpoint, emit, top_up_generation=False)
            anchor = power_grid_anchor(client, surface, force, position)
            generation = live_base.network_generation_kw(client, surface, force, anchor[0]) if anchor else None
    except WorkStateSignal as error:
        error.details.update(consumer_position=list(position), bridge_endpoint=list(endpoint))
        raise
    except live_base.TelemetryError as error:
        raise WorkStateSignal(
            f"Power bridge at {position} awaits valid grid telemetry",
            code="power_bridge_anchor_wait", classification="intended_difficulty", state="power_wait",
            details={"consumer_position": list(position), "bridge_endpoint": list(endpoint),
                     "prerequisite": "verified grid generation", "telemetry_error": str(error)},
        ) from error
    if anchor is not None and generation is not None and generation > 0:
        return {"ok": True, "code": "done", "details": {
            "consumer_position": list(position), "powered_pole": list(anchor[0]),
        }}
    raise WorkStateSignal(
        f"Power bridge at {position} awaits a generating anchor and a wired consumer",
        code="power_bridge_anchor_wait", classification="intended_difficulty", state="power_wait",
        details={"consumer_position": list(position), "bridge_endpoint": list(endpoint),
                 "prerequisite": "generating_connection"},
    )


def _district_claims(bridge: GameBridge, surface: str, force: str) -> dict[str, set[tuple[int, int]]]:
    """Every planned district placement claim in this episode's scope, by recipe.

    New bridge poles still require their complete footprints to clear these
    claims; an unreadable ledger is a hard power-routing failure, not empty.
    """
    districts = getattr(bridge, "bootstrap_districts", None)
    if not isinstance(districts, BootstrapDistrictLedger) or (
        districts.episode_id, districts.surface, districts.force
    ) != (bridge.episode_id, surface, force):
        return {}
    try:
        return districts.planned_placement_tiles()
    except (OSError, BootstrapLifecycleError) as error:
        raise StuckError(
            f"cannot read district placements for power routing: {error}",
            code="power_district_reservations_unreadable",
        ) from error


def _district_claim_tiles(bridge: GameBridge, surface: str, force: str) -> set[tuple[int, int]]:
    return set().union(*_district_claims(bridge, surface, force).values())


def _oil_reservation_tiles(bridge: GameBridge, surface: str, force: str) -> set[tuple[int, int]]:
    """Committed, incomplete oil transaction footprints in this runtime scope.

    Later coverage and power planning must respect oil packets persisted before
    their ghosts are submitted; an unreadable or tampered transaction fails loud.
    """
    from orchestrator.oil_transaction import OilTransactionError, committed_oil_footprint_tiles

    try:
        return committed_oil_footprint_tiles(bridge, surface, force)
    except OilTransactionError as error:
        raise StuckError(
            f"cannot read oil transaction reservations: {error}",
            code="oil_transaction_reservations_unreadable",
        ) from error


def _roboport_hookup_site_ok(blocked: set[tuple[int, int]]) -> Callable[[Point], bool]:
    """Pure-geometry siting check (lever ``roboport_hookup_siting``).

    A planned 4x4 port must keep at least one terminal-pole site outside
    ``blocked`` and its own footprint, or ``extend_power`` can never hook it up
    (steel-40: 219 ``power_bridge_anchor_wait`` on ports sited inside district
    claims). Live occupancy stays ``extend_power``'s check.
    """
    pole = "medium-electric-pole"
    pole_size = int(POLE_SPECS[pole]["size"])
    port_size = ENTITY_FOOTPRINTS["roboport"]
    seen: dict[Point, bool] = {}

    def site_ok(position: Point) -> bool:
        if position not in seen:
            port = footprint_tile_indices(position, port_size)
            seen[position] = any(
                footprint_tile_indices(spot, pole_size).isdisjoint(port)
                for spot in hookup_pole_sites(position, port_size, blocked, pole)
            )
        return seen[position]

    return site_ok


def _outside_construction_reach_tiles(
    reach: tuple[Point, float, bool], box_min: Point, box_max: Point, *, other_ports: Sequence[Point] = (),
) -> set[tuple[int, int]]:
    """Exclude new poles outside every built port's conservative construction reach.

    Bound the footprint by a one-tile margin. Merge covered intervals by scanline
    so a long chain of overlapping ports does not require a distance test per
    tile per port. An unknown radius grants no reach.
    """
    port, radius, square = reach
    x0, y0 = map(math.floor, box_min)
    x1, y1 = map(math.floor, box_max)
    intervals = [[] for _ in range(y1 - y0 + 1)]
    if isinstance(radius, (int, float)) and math.isfinite(radius) and radius > 1:
        r = radius - 1
        for rx, ry in (port, *other_ports):
            if rx + r < x0 + 0.5 or rx - r > x1 + 0.5:
                continue
            for y in range(max(y0, math.ceil(ry - r - 0.5)), min(y1, math.floor(ry + r - 0.5)) + 1):
                dx = r if square else math.sqrt(max(0, r * r - (y + 0.5 - ry) ** 2))
                intervals[y - y0].append((math.ceil(rx - dx - 0.5), math.floor(rx + dx - 0.5)))
    outside = set()
    for y, spans in enumerate(intervals, y0):
        start = x0
        for left, right in sorted(spans):
            outside.update((x, y) for x in range(start, min(left, x1 + 1)))
            start = max(start, right + 1)
        outside.update((x, y) for x in range(start, x1 + 1))
    return outside


def extend_power(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    near_position: Point, emit: Callable[[str], None], *,
    reserved_tiles: set[tuple[int, int]] | None = None,
    construction_reach: tuple[Point, float, bool] | None = None,
    detailed: bool = False,
    avoid_resources: bool = True,
    substation_loads: Sequence[tuple[Point, int]] = (),
    powered_anchor: tuple[Point, str] | None = None,
    top_up_generation: bool = True,
    consumer_footprint: int | None = None,
    _retried: bool = False,
    _powered_anchor: tuple[Point, str] | None = None,
) -> bool | PowerExtensionResult:
    """Connect `near_position` to a network that actually generates power.

    Handles both shapes of power fault. If a pole stands at `near_position` its
    network is bridged to a powered one; if NO pole stands there -- a roboport
    or machine that was never wired at all -- a chain is run out and terminated
    on a pole whose supply area covers it. The default boolean says whether the
    position is usable or a bridge was submitted. Callers that need to size a
    grid can request ``detailed`` and distinguish physical coverage from an
    actual network change.

    A hop can lose its tile between the collision survey and the bots' arrival:
    a concurrent build's own substation ghost lands exactly there (live,
    2026-08-22 02:46). That is infrastructure-in-flight, not a wall -- replan
    once on fresh ground instead of ending the run. `reserved_tiles` are a
    sibling plan's future footprint: an emergency pole must route around that
    footprint just as it would around built infrastructure.

    ``avoid_resources=False`` is reserved for temporary direct-starter
    hookup: its planned poles intentionally stand on the same disposable ore
    patch and are leaf-pruned when the starter retires. Persistent power
    corridors continue to preserve mineable resource tiles.

    A caller supplying cell loads may use one perimeter substation
    when no ore-safe medium-pole hookup exists. Relays keep their usual tier.

    Steam commissioning can pin the generating grid to its measured anchor.
    """
    from orchestrator.dedicated_science import reserved_science_growth
    from orchestrator.research_operations import owned_lab_reservation_tiles

    invocations = getattr(bridge, "operation_invocations", None)
    resumable = getattr(invocations, "capturing_submissions", False)
    frontier = None
    selected_network = (
        live_base.pole_network_id(client, surface, powered_anchor[0]) if powered_anchor else None
    )
    if powered_anchor is not None and selected_network is None:
        return _power_extension_result(False, False, detailed=detailed)
    if resumable and _powered_anchor is None and not _retried:
        try:
            ready, frontier = _resume_power_bridge(client, invocations, surface, force, near_position, emit)
        except StuckError as error:
            _cover_bridge_gap(client, bridge, surface, force, error, emit, reserved_tiles)
            raise
        if selected_network is not None:
            ready = ready and live_base.pole_network_id(client, surface, near_position) == selected_network
            if frontier is not None and live_base.pole_network_id(client, surface, frontier[0]) != selected_network:
                frontier = None
        if ready:
            emit(f"  POWER BRIDGE VERIFIED: the acknowledged route now powers {near_position}")
            return _power_extension_result(True, False, detailed=detailed)
    bridge_key = (surface, force)
    pending_since = _PENDING_POWER_BRIDGES.pop(bridge_key, None)
    waited_for_pending = pending_since is not None
    if pending_since is not None:
        settle_seconds = scaled_wait_seconds(_POWER_BRIDGE_SETTLE_SECONDS, fast_seconds=0.0)
        remaining = settle_seconds - (time.monotonic() - pending_since)
        if remaining > 0:
            consume_wait(f"power_bridge_settle@{near_position}")
            time.sleep(remaining)
    own_network = live_base.pole_network_id(client, surface, near_position)
    if selected_network is not None and own_network == selected_network:
        return _power_extension_result(True, False, detailed=detailed)
    if (frontier is not None and own_network is not None
            and own_network == live_base.pole_network_id(client, surface, frontier[0])):
        return _power_extension_result(True, False, detailed=detailed)
    target = _powered_anchor or frontier or powered_anchor or live_base.nearest_powered_pole(
        client, surface, force, near_position, exclude_network_id=own_network,
        avoid_resources=avoid_resources,
    )
    if target is None:
        # No other powered network exists to bridge to. If the position's own
        # network already carries generation it is powered: that is success on
        # any attempt, first one included. A submitted bridge that merged here
        # before the retry surveys reaches the same semantic outcome.
        generation = (
            live_base.network_generation_kw(
                client, surface, force, near_position,
            )
            if own_network is not None else None
        )
        if generation is not None and generation > 0:
            emit(f"  {near_position} already sits on generating network {own_network}; "
                 "nothing to bridge")
            return _power_extension_result(
                True, waited_for_pending or _retried, detailed=detailed,
            )
        return _power_extension_result(False, False, detailed=detailed)
    target_position, target_name = target
    target_supply = POLE_SPECS.get(
        target_name, POLE_SPECS["medium-electric-pole"],
    )["supply"]
    consumer = live_base.entity_at(client, surface, near_position)
    bridge_pole = (
        "small-electric-pole"
        if consumer is not None and consumer.get("name") == "small-electric-pole"
        else "medium-electric-pole"
    )
    consumer_size = ENTITY_FOOTPRINTS.get(consumer["name"], 1) if consumer else 1
    if (
        own_network is None
        and max(
            abs(target_position[0] - near_position[0]),
            abs(target_position[1] - near_position[1]),
        # A consumer exactly touching the edge of a pole's nominal supply
        # square can still report `no_power` (notably a 4x4 roboport). Treat
        # the boundary as needing a real hookup instead of accepting a bridge
        # that will never charge.
        ) < target_supply + consumer_size / 2
    ):
        emit(f"  {near_position} is already inside the supply area of the powered "
             f"{target_name} at {target_position}; waiting for it to charge")
        return _power_extension_result(True, False, detailed=detailed)
    if own_network is None:
        emit(f"  power gap found: {near_position} is not wired to any pole -- running a "
             f"chain from {target_name} at {target_position} and terminating it in supply range")
    else:
        emit(f"  power gap found: network {own_network} at {near_position} carries no "
             f"generation -- bridging to {target_name} at {target_position}")
    # A stranded low-tier pole must stay low-tier while it is being bridged:
    # the first steel starter cannot require the medium poles that need its
    # own output. Other consumers retain the normal medium-pole bridge.
    target_wire = POLE_SPECS.get(
        target_name, POLE_SPECS["medium-electric-pole"],
    )["wire"]
    endpoint_pole = bridge_pole
    endpoint_wire = POLE_SPECS[endpoint_pole]["wire"]
    if own_network is not None and consumer is not None:
        endpoint_wire = POLE_SPECS.get(
            consumer["name"], POLE_SPECS["medium-electric-pole"],
        )["wire"]
    spacing = min(
        POLE_SPECS[bridge_pole]["wire"],
        target_wire,
        endpoint_wire,
    )
    margin = 132.0
    blocked = live_base.occupied_tiles(
        client, surface,
        (min(target_position[0], near_position[0]) - margin,
         min(target_position[1], near_position[1]) - margin),
        (max(target_position[0], near_position[0]) + margin,
         max(target_position[1], near_position[1]) + margin),
        include_resources=avoid_resources,
    )
    if avoid_resources and not substation_loads and hasattr(client, "command"):
        corridor_min = (
            min(target_position[0], near_position[0]) - margin,
            min(target_position[1], near_position[1]) - margin,
        )
        corridor_max = (
            max(target_position[0], near_position[0]) + margin,
            max(target_position[1], near_position[1]) + margin,
        )
        # Preserve mineable deposits, but let emergency power bridges cross
        # depleted patches. A route containing any healthy >=1M patch remains
        # protected and follows the old strict behavior.
        if not resource_patches.box_has_reserved_patch(
            client, surface, corridor_min, corridor_max,
            minimum_amount=POWER_LOW_REMAINING_ORE_THRESHOLD,
        ):
            blocked -= resource_patches.resource_tiles(
                client, surface, corridor_min, corridor_max,
            )
    blocked |= (
        set(reserved_tiles or ())
        | reserved_science_growth(bridge, surface, force)
        | owned_lab_reservation_tiles(surface, force)
        | _oil_reservation_tiles(bridge, surface, force)
    )
    config = active_session_config()
    if config and config.trunk_head_pole_clear_or_reserve:
        # A saved plate-trunk row owns its whole spine before any trunk ghost exists.
        from orchestrator.foundation_plate_trunks import reserved_trunk_tiles
        try:
            blocked |= reserved_trunk_tiles(bridge, surface, force)
        except ValueError as error:
            emit(f"  TRUNK RESERVATION UNREADABLE (ops_trunk_head_pole_clear_or_reserve): {error}")
    if config and getattr(config, "science_commissioning", False) and hasattr(client, "command"):
        # Occupancy uses bounding boxes, which miss part of a turned cliff.
        blocked |= live_base.cliff_tiles(
            client, surface,
            (min(target_position[0], near_position[0]) - margin,
             min(target_position[1], near_position[1]) - margin),
            (max(target_position[0], near_position[0]) + margin,
             max(target_position[1], near_position[1]) + margin),
        )
    if construction_reach is not None:
        # Bots must be able to build this bridge before the new port can help.
        # W7 s206152 needed an unrelated port to reach its first relay.
        blocked |= _outside_construction_reach_tiles(
            construction_reach,
            (min(target_position[0], near_position[0]) - margin,
             min(target_position[1], near_position[1]) - margin),
            (max(target_position[0], near_position[0]) + margin,
             max(target_position[1], near_position[1]) + margin),
            other_ports=live_base.roboport_positions(client, surface, force),
        )
    district_claims = _district_claims(bridge, surface, force)
    district_tiles = set().union(*district_claims.values())
    hookup_blocked = blocked | district_tiles
    blocked -= {(math.floor(target_position[0]), math.floor(target_position[1]))}
    if own_network is None:
        # The consumer's own body is an obstacle, not an endpoint: the chain has
        # to stop on a free tile whose supply area covers it.
        geometric_candidates = _hookup_pole_candidates(
            client, surface, near_position, set(), target_position, bridge_pole,
            consumer_footprint=consumer_footprint,
        )
        endpoint = _hookup_pole_position(
            client, surface, near_position, hookup_blocked, target_position,
            bridge_pole, consumer_footprint=consumer_footprint,
        )
        if endpoint is None and substation_loads and avoid_resources and bridge_pole == "medium-electric-pole":
            name = "substation"
            sites = _hookup_pole_candidates(
                client, surface, near_position, hookup_blocked, target_position, name,
                also_supply=substation_loads, consumer_footprint=consumer_footprint,
            )
            if sites:
                endpoint = min(sites, key=lambda point: distance(point, target_position))
                endpoint_pole = name
                blocked.update(footprint_tile_indices(endpoint, int(POLE_SPECS[name]["size"])))
                emit(f"  POWER HOOKUP: perimeter substation at {endpoint} covers the requested loads")
        if endpoint is None:
            blocked_candidates = len(geometric_candidates)
            owner_sample: list[dict[str, object]] = []
            if hasattr(client, "command") and geometric_candidates:
                try:
                    candidate_tiles = set().union(*(
                        footprint_tile_indices(
                            point, int(POLE_SPECS[bridge_pole]["size"]),
                        )
                        for point in geometric_candidates
                    ))
                    owners = live_base.occupied_tile_owners(
                        client, surface,
                        (min(x for x, _ in candidate_tiles), min(y for _, y in candidate_tiles)),
                        (max(x for x, _ in candidate_tiles) + 1, max(y for _, y in candidate_tiles) + 1),
                        include_resources=avoid_resources,
                    )
                    seen_owners: set[tuple[str, float, float]] = set()
                    for tile, (name, x, y) in sorted(owners.items()):
                        if tile not in candidate_tiles:
                            continue
                        record = (name, x, y)
                        if record in seen_owners:
                            continue
                        seen_owners.add(record)
                        owner_sample.append({
                            "tile": [tile[0], tile[1]],
                            "entity": name,
                            "position": [x, y],
                        })
                        if len(owner_sample) >= 32:
                            break
                except (RuntimeError, TypeError, ValueError):
                    # Diagnostics must never turn a retryable placement wait
                    # back into a terminal telemetry failure.
                    owner_sample = []
            _defer_power_hookup(
                near_position, target_position, bridge_pole,
                geometric_candidates=len(geometric_candidates),
                blocked_candidates=blocked_candidates,
                owners=owner_sample,
            )
    else:
        endpoint = near_position
        blocked -= {(math.floor(near_position[0]), math.floor(near_position[1]))}
    # Existing anchors can connect across reserved ground. New bridge poles
    # still require their complete footprints to clear the district claims.
    blocked.update(district_tiles)
    try:
        if endpoint_pole == "substation" and distance(target_position, endpoint) <= min(
            target_wire, POLE_SPECS[endpoint_pole]["wire"],
        ):
            hops = []
        else:
            hops = _power_bridge_hops(
                target_position, endpoint, spacing, blocked,
                orthogonal=avoid_resources,
            )
    except ValueError as error:
        source_tile = tuple(map(math.floor, target_position))
        if powered_anchor is None and _powered_anchor is None and (source_tile in district_tiles or frontier is not None):
            alternate = live_base.nearest_powered_pole(
                client, surface, force, near_position, exclude_network_id=own_network,
                avoid_resources=avoid_resources, exclude_tiles=district_tiles,
            )
            if alternate is not None and alternate != target:
                emit(f"  POWER ROUTE: retrying from {alternate[0]} outside district claims")
                return extend_power(
                    client, bridge, surface, force, near_position, emit,
                    reserved_tiles=reserved_tiles, detailed=detailed, avoid_resources=avoid_resources,
                    substation_loads=substation_loads, top_up_generation=top_up_generation,
                    consumer_footprint=consumer_footprint, construction_reach=construction_reach,
                    _retried=_retried, _powered_anchor=alternate,
                )
        district_details = {"district_reserved_tiles": {
            recipe: len(tiles) for recipe, tiles in district_claims.items()
        }} if district_claims else {}
        raise StuckError(
            f"power gap cannot be routed safely: {error}",
            code="power_route_unavailable",
            details={"surface": surface, "force": force,
                     "consumer_position": list(near_position),
                     "source_position": list(target_position),
                     "endpoint": list(endpoint), "bridge_pole": bridge_pole,
                     "blocked_tiles": len(blocked), "reason": str(error), **district_details},
        ) from error
    action_names = [bridge_pole] * len(hops)
    if own_network is None:
        hops = [*hops, endpoint]
        action_names.append(endpoint_pole)
    if bridge_pole == "medium-electric-pole" and endpoint_pole != "substation" and hasattr(client, "command"):
        stock = live_base.transferable_items(client, surface, force)
        alternatives = []
        # Transmission uses big poles; substations belong to local machine
        # layouts, even when bootstrap stock makes them appear "free".
        trunk = "big-electric-pole"
        terminal_names = (
            ("medium-electric-pole", "big-electric-pole")
            if own_network is None
            else (consumer["name"] if consumer else endpoint_pole,)
        )
        for terminal_name in terminal_names:
            if stock.get(trunk, 0) <= 0:
                continue
            terminal = endpoint
            terminal_actions = []
            if own_network is None:
                terminal = _hookup_pole_position(
                    client, surface, near_position, hookup_blocked,
                    target_position, terminal_name,
                )
                if terminal is None:
                    continue
                terminal_actions = [(terminal_name, terminal)]
            route = _long_reach_bridge_hops(
                target_position, terminal, target_name, terminal_name, trunk,
                blocked | footprint_tile_indices(terminal, int(POLE_SPECS[terminal_name]["size"])),
                orthogonal=avoid_resources,
            )
            if route is None:
                continue
            placements = [(trunk, point) for point in route] + terminal_actions
            bill = {name: sum(n == name for n, _p in placements) for name, _p in placements}
            if placements and all(stock.get(name, 0) >= count for name, count in bill.items()):
                alternatives.append(placements)
        if alternatives:
            selected = min(alternatives, key=_corridor_preference)
            baseline_funded = all(stock.get(name, 0) >= action_names.count(name) for name in action_names)
            if len(selected) < len(hops) or not baseline_funded:
                action_names = [name for name, _point in selected]
                hops = [point for _name, point in selected]
                bill_text = ", ".join(
                    f"{name}={action_names.count(name)}" for name in sorted(set(action_names))
                )
                emit(f"  POWER ROUTE: stocked corridor ({bill_text}) instead of a medium-pole chain")
    if not hops:
        raise StuckError(f"power gap between {near_position} and {target_position} but no room "
                         "for a bridging pole -- they may already be in reach; investigate directly",
                         code="power_route_unavailable",
                         details={"consumer_position": list(near_position), "source_position": list(target_position),
                                  "endpoint": list(endpoint), "bridge_pole": bridge_pole,
                                  "blocked_tiles": len(blocked)})
    chain_positions = [target_position, *hops]
    chain_names = [target_name, *action_names]
    if own_network is not None:
        chain_positions.append(endpoint)
        chain_names.append(
            consumer["name"] if consumer is not None else "medium-electric-pole"
        )
    for left, right, left_name, right_name in zip(
        chain_positions, chain_positions[1:], chain_names, chain_names[1:],
    ):
        wire_reach = min(
            POLE_SPECS.get(left_name, POLE_SPECS["medium-electric-pole"])["wire"],
            POLE_SPECS.get(right_name, POLE_SPECS["medium-electric-pole"])["wire"],
        )
        if distance(left, right) > wire_reach:
            raise StuckError(
                f"planned power bridge edge {left}->{right} is "
                f"{distance(left, right):.2f} tiles, beyond {wire_reach:.2f} "
                "tile wire reach"
            )
    placements = list(zip(action_names, hops, strict=True))
    tail = []
    remaining_bill = {}
    guarded_episode = None
    if resumable and hasattr(client, "command"):
        stock = _owner_construction_stock(client, surface, force, placements, "power_bridge")
        if stock is not None:
            # Every selected hop remains connected to the powered end. The
            # normal submission gate rechecks its exact bill before dispatch.
            funded = _funded_bridge_prefix(placements, stock)
            config = active_session_config()
            if (frontier is not None and config and config.power_bridge_finish
                    and max(1, funded) < len(placements)
                    and _can_finish_bridge(client, bridge, surface, force, placements, emit)):
                emit(f"  POWER BRIDGE: full tail projected from {frontier[0]}; "
                     f"{max(1, funded)} -> {len(placements)} hops, no hold")
                funded = len(placements)
                guarded_episode = bridge.episode_id
            if funded < len(placements):
                # With no usable stock, submit the first hop to the ordinary
                # funding gate so the next request can unblock just that hop.
                placements, tail = placements[:max(1, funded)], placements[max(1, funded):]
                remaining_bill = dict(Counter(name for name, _ in tail))
                if funded:
                    emit(f"  POWER BRIDGE: funding {funded} connected hops; remaining bill {remaining_bill}")
    plan = _power_bridge_plan(surface, force, placements, prefix=bool(tail))
    from orchestrator.operation_invocations import acknowledged_layout, plan_sha256

    submitted_hash = None
    try:
        report = _submit(
            client, bridge, surface, plan, "power_bridge", emit,
            require_funded=True,
            **({"guarded_episode": guarded_episode} if guarded_episode is not None else {}),
        )
        if resumable and acknowledged_layout(report):
            submitted_hash = plan_sha256(plan)
            if remaining_bill:
                invocations.record_power_bridge_wait(near_position, submitted_hash)
        _await_bot_built_infrastructure(
            client, surface, force, placements, emit,
            owner="power_bridge", submitted_hash=submitted_hash,
            yield_while_pending=submitted_hash is not None,
        )
    except (StuckError, MaterialShortage) as error:
        if remaining_bill:
            error.details["remaining_bridge_bill"] = (
                dict(Counter(name for name, _ in [*placements, *tail]))
                if submitted_hash is None else remaining_bill
            )
        if submitted_hash is not None and error.code in {
            "infrastructure_construction_wait", "construction_coverage_required", "material_shortage",
        }:
            if not remaining_bill:
                invocations.record_power_bridge_wait(near_position, submitted_hash)
            error.details["consumer_position"] = list(near_position)
        if (
            _retried
            or "occupied_by_different_entity" not in str(error)
        ):
            raise
        emit(
            "  power_bridge raced a concurrent build for a hop tile -- "
            "resurveying and retrying once"
        )
        return extend_power(
            client, bridge, surface, force, near_position, emit,
            reserved_tiles=reserved_tiles,
            detailed=detailed,
            avoid_resources=avoid_resources,
            substation_loads=substation_loads,
            powered_anchor=powered_anchor,
            top_up_generation=top_up_generation,
            consumer_footprint=consumer_footprint,
            construction_reach=construction_reach,
            _retried=True,
        )
    if remaining_bill:
        frontier = placements[-1][1]
        details = {"consumer_position": list(near_position), "remaining_bridge_bill": remaining_bill}
        config = active_session_config()
        if submitted_hash and config and config.power_bridge_receipts:
            # The next-hop refusal is not a refusal of the prefix we already paid for.
            # Preserve its identity without changing the next hop's stock requirement.
            details.update(owner="power_bridge", surface=surface, force=force,
                           submitted_plan_sha256=submitted_hash, bridge_ack_tick=report["tick"])
        if (live_base.network_generation_kw(client, surface, force, frontier) or 0) <= 0:
            raise StuckError(
                f"Power bridge prefix at {frontier} awaits connection to its generating anchor",
                code="power_bridge_anchor_wait", classification="intended_difficulty", state="power_wait",
                details=details,
            )
        details["powered_frontier"] = list(frontier)
        next_hop = _power_bridge_plan(surface, force, tail[:1])
        # The transient owner stopped holding stock when the prefix was submitted.
        # Test only the next real bill, not the full route or the unclaimed pool.
        project_next = bool(submitted_hash and config and config.power_bridge_projection)
        if project_next:
            details["next_hop_preview"] = {"entity": tail[0][0], "position": list(tail[0][1]),
                                           "affordable": False, "reservation_acquired": False}
        try:
            assert_affordable(client, surface, force, next_hop, "power_bridge", emit,
                              **({"preview_submission": True} if project_next else {}))
        except MaterialShortage as shortage:
            shortage.details.update(details, stock_at=shortage.available)
            enlarged = (_restock_bridge_tail(client, surface, force, shortage, tail)
                        if config and config.power_bridge_tail_restock else None)
            if enlarged is not None:
                raise enlarged from shortage
            raise
        if project_next:
            details["next_hop_preview"]["affordable"] = True
        raise WorkStateSignal(
            (f"Power bridge advanced to {frontier}; next hop projects as affordable, no hold" if project_next
             else f"Power bridge advanced to {frontier}; the next hop is funded"),
            code="power_bridge_prefix_wait", classification="intended_difficulty",
            state="constructing", details=details,
        )
    generation = live_base.network_generation_kw(
        client, surface, force, near_position,
    )
    if (generation is None or generation <= 0 or
            (selected_network is not None
             and live_base.pole_network_id(client, surface, near_position)
             != live_base.pole_network_id(client, surface, powered_anchor[0]))):
        if not _retried:
            emit(
                "  power bridge placement remained electrically disconnected "
                "-- resurveying and retrying once"
            )
            return extend_power(
                client, bridge, surface, force, near_position, emit,
                reserved_tiles=reserved_tiles,
                detailed=detailed,
                avoid_resources=avoid_resources,
                substation_loads=substation_loads,
                powered_anchor=powered_anchor,
                top_up_generation=top_up_generation,
                construction_reach=construction_reach,
                _retried=True,
            )
        raise StuckError(
            f"power bridge at {near_position} remained disconnected after "
            "placement and one fresh retry",
            code="power_route_unavailable",
            details={"consumer_position": list(near_position), "source_position": list(target_position),
                     "prerequisite": "a copper-wire connection to the generating grid"},
        )
    _PENDING_POWER_BRIDGES[bridge_key] = time.monotonic()
    if not top_up_generation:
        return _power_extension_result(True, True, detailed=detailed)
    # Connectivity is not capacity: every run has browned out as stages
    # stacked onto the starter array. Top the network's generation up from
    # stocked solar while we are already holding its powered anchor.
    from orchestrator.autonomous_builder import _top_up_solar_generation

    try:
        _top_up_solar_generation(
            client, bridge, surface, force, target_position, emit,
            ensure_main_connection=False,
        )
    except Exception as error:  # generation top-up is opportunistic
        emit(f"  SOLAR TOP-UP skipped: {error}")
    return _power_extension_result(True, True, detailed=detailed)


def extend_owned_refinery_power(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    position: Point, network_id: int | None, state: BootstrapDistrictState,
    ledger: BootstrapDistrictLedger, emit: Callable[[str], None], *,
    reserved_tiles: set[tuple[int, int]] | None = None,
) -> bool | None:
    """Bring power through an installed pole on the refinery anchor's own network."""
    poles = [
        (action["entity"], (action["position"]["x"], action["position"]["y"]))
        for action in state.replacement_actions if action["entity"] in POLE_SPECS
    ]
    anchor = next((pole for pole in poles if pole[1] == position), None)
    if anchor is None:
        return None  # This caller is powering a different layout.
    try:
        claims = ledger.planned_placement_tiles()
    except (OSError, BootstrapLifecycleError) as error:
        raise StuckError(
            f"cannot read district placements for power routing: {error}",
            code="power_district_reservations_unreadable",
        ) from error
    blocked = set().union(reserved_tiles or (), *claims.values())
    placements = live_base.construction_entity_states(client, surface, force, poles)
    pending = [pole for pole in poles if placements[pole] == "pending"]

    def wait_for_poles() -> None:
        from orchestrator.autonomous_builder import ProductionPrerequisiteDeferred

        raise ProductionPrerequisiteDeferred(
            f"waiting for owned {state.recipe} refinery power poles to be installed",
            code="refinery_power_anchor_pending", state="constructing",
            details={"recipe": state.recipe, "position": list(position), "pending_poles": pending},
        )

    if anchor in pending:
        wait_for_poles()
    if placements[anchor] != "installed" or network_id is None:
        raise StuckError(
            f"cannot verify the owned {state.recipe} refinery power pole at {position}",
            code="refinery_power_anchor_unverified", state="power_wait",
            details={"recipe": state.recipe, "position": list(position), "placement": placements[anchor]},
        )
    envelope = state.reservations["refinery_growth"]
    left, right = min(x for x, _ in envelope), max(x for x, _ in envelope) + 1
    top, bottom = min(y for _, y in envelope), max(y for _, y in envelope) + 1

    def edge_distance(point: Point) -> float:
        x, y = point
        return min(x - left, right - x, y - top, bottom - y)

    route_error = None
    for name, point in sorted(poles, key=lambda pole: (edge_distance(pole[1]), pole[1])):
        if placements[(name, point)] != "installed":
            continue
        if point != position and live_base.pole_network_id(client, surface, point) != network_id:
            continue
        try:
            if extend_power(client, bridge, surface, force, point, emit, reserved_tiles=blocked):
                emit(f"  REFINERY POWER: connected {state.recipe} through owned pole at {point}")
                return True
        except StuckError as error:
            if error.code != "power_route_unavailable":
                raise
            route_error = error
    if pending:
        wait_for_poles()
    if route_error is not None:
        raise route_error
    return False


def service_distance(roboport: Point, target: Point, *, square: bool) -> float:
    """Distance measured in the metric that matches the service area's SHAPE.

    A roboport's areas are squares centred on it, so Chebyshev is the exact
    test; Euclidean is a strictly conservative approximation of it. See
    _ROBOPORT_SERVICE_AREAS for which purpose uses which and why.
    """
    if square:
        return max(abs(roboport[0] - target[0]), abs(roboport[1] - target[1]))
    return math.dist(roboport, target)


def roboport_chain(source: Point, target: Point, radius: float) -> list[Point]:
    """Roboport positions from `source` (an existing roboport) that end with
    `target` inside `radius`, each hop within link distance of the previous.

    Every port is pushed as far along the route toward `target` as its link to
    the previous port allows, and only the LAST hop is shortened -- to just
    past the point where `target` enters coverage. Capping every hop that way
    instead put each new port a few tiles from its predecessor whenever the
    gap barely exceeded the radius, stacking full supply areas on top of each
    other for no reach (observed live: ports at (45,-1), (47,-5), (49,-9)).
    Distances along the chain are Euclidean, which is >= the Chebyshev
    distance the square service area actually uses -- so remaining Euclidean
    distance <= radius guarantees square coverage too. A port never stands ON
    the target: a logistic chest IS the target.
    """
    total = math.dist(source, target)
    if total == 0 or total <= radius:
        return []
    # How far along the route the last port must sit for `target` to be inside
    # its service area.
    reach = total - radius + _COVERAGE_MARGIN
    step = _ROBOPORT_LINK_DISTANCE - 4  # slack so a rounded tile never lands on the link cliff edge
    cap = total - _COVERAGE_MARGIN  # never stand on the chest itself
    hops = max(1, math.ceil(reach / step))
    unit = ((target[0] - source[0]) / total, (target[1] - source[1]) / total)
    travels = [min(step * hop, cap) for hop in range(1, hops)]
    travels.append(max(reach, min(step * hops, cap)))
    return [
        (float(round(source[0] + unit[0] * travel)), float(round(source[1] + unit[1] * travel)))
        for travel in travels
    ]


def _repair_existing_roboport_power(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    emit: Callable[[str], None], *, reserved_tiles: set[tuple[int, int]] | None = None,
) -> tuple[Point, ...]:
    """Repair powerless ports left by an earlier interrupted runner."""
    pending: list[Point] = []
    for position, status in live_base.roboports_needing_power(
        client, surface, force
    ):
        emit(f"  existing roboport at {position} is {status} -- connecting it")
        if not extend_power(client, bridge, surface, force, position, emit, reserved_tiles=reserved_tiles):
            raise StuckError(
                f"existing roboport at {position} cannot be powered"
            )
        pending.append(position)
    return tuple(pending)


def _defer_roboport_coverage_wave(
    target_position: Point, purpose: str, wave: Sequence[Point], *,
    state: str, remaining: int = 0,
) -> None:
    """Yield until the current bot-built coverage wave can be re-observed.

    Import lazily because the builder imports these shared services.  A
    coverage ghost or its just-submitted pole bridge is normal construction
    work, not a terminal coverage gap: the next controller pass must survey
    the port before using it as the source for another hop.
    """
    from orchestrator.autonomous_builder import ProductionPrerequisiteDeferred

    raise ProductionPrerequisiteDeferred(
        f"{purpose} coverage waits for bot-built roboport wave "
        + ", ".join(str(position) for position in wave),
        code="roboport_coverage_construction_wait",
        state=state,
        details={
            "purpose": purpose,
            "target": [target_position[0], target_position[1]],
            "wave": [[position[0], position[1]] for position in wave],
            **({"remaining_bridge_bill": {"roboport": remaining}} if remaining else {}),
        },
    )


def _complete_bridge_is_building(error: WorkStateSignal, position: Point) -> bool:
    """True when the bridge to `position` is fully funded and only awaits bots.

    A funded prefix carries ``remaining_bridge_bill`` and a resumed wait has no
    ``consumer_position``; both keep the port ghost behind its power route.
    """
    details = error.details
    return (
        error.code == "infrastructure_construction_wait"
        and details.get("owner") == "power_bridge"
        and details.get("submitted_plan_sha256")
        and details.get("background_construction") is True
        and details.get("consumer_position") == [position[0], position[1]]
        and "remaining_bridge_bill" not in details
    )


def _await_roboport_charge(
    client: RconClient, surface: str, force: str,
    near: Point, positions: Sequence[Point], emit: Callable[[str], None],
) -> None:
    """Report a charging wave without turning it into control flow.

    Each fresh port draws up to ~2.1 MW while charging from ~50%. Coverage now
    advances as one bot-built hop, so charging is visible natural backpressure:
    later geometry remains planned, but cannot build until this port becomes a
    powered member of the network."""
    generation = live_base.network_generation_kw(client, surface, force, near)
    if generation is not None and generation >= _ROBOPORT_WAVE_GENERATION_KW:
        return
    energies = [
        live_base.roboport_energy(client, surface, force, position)
        for position in positions
    ]
    if all(
        energy is not None and energy >= _ROBOPORT_CHARGE_TARGET_J
        for energy in energies
    ):
        return

    emit(
        "  ROBOport POWER PENDING: this coverage wave is still charging; "
        "the next bot-built coverage hop waits on this network member"
    )


def uncovered_construction_positions(client, surface, force, ports, targets, emit):
    """Keep the conservative circle unless Factorio confirms service near a square corner."""
    radius, square = _ROBOPORT_SERVICE_AREAS["construction"]
    pending = [p for p in targets if all(service_distance(q, p, square=square) > radius for q in ports)]
    config = active_session_config()
    if not (config and config.roboport_area_planning):
        return pending
    corners = [p for p in pending if any(service_distance(q, p, square=True) <= radius for q in ports)]
    if not corners:
        return pending
    confirmed = live_base.confirmed_construction_positions(client, surface, force, corners)
    if confirmed:
        emit(f"  ROBOPORT AREA: native construction coverage confirmed for {len(confirmed)}/{len(corners)} corners")
    return [p for p in pending if p not in confirmed]


def extend_roboport_coverage(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    target_position: Point, emit: Callable[[str], None], *,
    purpose: str = "construction",
    pending_positions: Sequence[Point] = (),
    construction_targets: Sequence[Point] = (),
    reserved_tiles: set[tuple[int, int]] | None = None,
) -> bool:
    """If `target_position` is beyond every existing roboport's service area
    for `purpose` ("construction" for ghosts, "logistic" for chests), chain new
    roboports out to it (each within link distance of the previous one). Returns
    True if roboports were added (caller should re-check ghost completion),
    False if coverage was already fine."""
    from orchestrator.dedicated_science import reserved_science_growth
    from orchestrator.research_operations import owned_lab_reservation_tiles

    lab_reservation = owned_lab_reservation_tiles(surface, force)
    oil_reservation = _oil_reservation_tiles(bridge, surface, force)
    growth = reserved_science_growth(bridge, surface, force)
    if lab_reservation or oil_reservation or growth:
        reserved_tiles = set(reserved_tiles or ()) | lab_reservation | oil_reservation | growth
    if client is not None:
        repaired = _repair_existing_roboport_power(
            client, bridge, surface, force, emit, reserved_tiles=reserved_tiles,
        )
        if repaired:
            _await_roboport_charge(
                client, surface, force, repaired[0], repaired, emit,
            )
            _defer_roboport_coverage_wave(
                target_position, purpose, repaired, state="constructing",
            )
    radius, square = _ROBOPORT_SERVICE_AREAS[purpose]
    nearest = live_base.nearest_roboport(client, surface, force, target_position)
    if nearest is None:
        return False
    _observe_coverage_frontier(
        surface, force, purpose, target_position, nearest,
    )
    config = active_session_config()
    optimize = bool(config and config.roboport_area_planning and hasattr(client, "command"))
    link_limit = _ROBOPORT_LINK_SPAN if optimize else _ROBOPORT_LINK_DISTANCE
    port_ghosts = []
    if client is not None and hasattr(client, "command"):
        # A ghost is not service yet, but it is already the active coverage
        # transaction. Credit a reachable in-flight hop and let the next pass
        # reobserve it instead of planning from the older built port. This is
        # what prevents one logistic request at (39.5,31.5) and a concurrent
        # construction request at (55.5,24.5) from producing ports at
        # (34,27) and (40,26), only six tiles apart.
        port_ghosts = live_base.roboport_ghost_positions(client, surface, force)
        pending = [
            position for position in port_ghosts
            if service_distance(position, nearest, square=optimize) <= link_limit
            and (math.dist(position, target_position) < math.dist(nearest, target_position)
                 or (optimize and service_distance(position, target_position, square=True) <= radius))
        ]
        if pending:
            wave = [min(pending, key=lambda p: math.dist(p, target_position))]
            _defer_roboport_coverage_wave(
                target_position, purpose, wave, state="constructing",
            )
    if (
        client is not None
        and live_base.entity_status_name(client, surface, nearest) == "low_power"
    ):
        _await_roboport_charge(
            client, surface, force, nearest, [nearest], emit,
        )
    gap = service_distance(nearest, target_position, square=square)
    if gap <= radius:
        return False
    if optimize:
        ports = live_base.roboport_positions(client, surface, force)
        # The Euclidean nearest port need not be the one serving a square corner.
        if purpose == "logistic" and any(service_distance(p, target_position, square=True) <= radius for p in ports):
            if live_base.logistic_networks_covering(client, surface, force, [target_position])[0] is not None:
                return False
        if purpose == "construction" and not pending_positions and not uncovered_construction_positions(
                client, surface, force, ports, [target_position], emit):
            return False
    emit(f"  roboport {purpose} coverage gap: nearest roboport {nearest} is "
         f"{gap:.0f} tiles from {target_position} "
         f"({purpose} radius is {radius:.0f}) -- chaining roboports out")
    # The full square is a planning boundary. Confirm native service after construction.
    geometry = dict(service_radius=radius, service_square=square or optimize,
                    link_distance=link_limit, link_square=optimize)
    ideals = roboport_chain(nearest, target_position, radius)
    hookup_siting = bool(config and getattr(config, "roboport_hookup_siting", False))
    placed = None
    shared = None
    if optimize:
        blocked = set(reserved_tiles or ()) | _district_claim_tiles(bridge, surface, force)
        work = pending_positions
        if purpose == "logistic":
            work = [p for p in work if all(service_distance(q, p, square=True) > radius for q in ports)]
        targets = coverage_group(work, target_position, radius)
        future_chests = ()
        reference = getattr(bridge, "storage_reference", None)
        if purpose == "logistic" and reference is not None:
            from orchestrator.mall_builder import planned_mall_chests

            preview = planned_mall_chests(tuple(reference))
            if targets.intersection(preview):
                future_chests = preview
        shared = shared_port_site(
            client, surface, force, nearest, targets, ports=ports, port_ghosts=port_ghosts,
            service_radius=radius, link_distance=link_limit, reserved_tiles=blocked,
            site_ok=_roboport_hookup_site_ok(blocked), construction_targets=construction_targets,
            future_chests=future_chests,
        )
        if shared:
            # A pending port may be linked to this alternate anchor rather than the nearest one.
            point, nearest = shared
            for ghost in port_ghosts:
                if (service_distance(ghost, nearest, square=True) <= link_limit
                        and service_distance(ghost, target_position, square=True) <= radius):
                    _defer_roboport_coverage_wave(target_position, purpose, [ghost], state="constructing")
            placed = [point]
            emit(f"  ROBOPORT AREA: one proposed {purpose} port at {point} covers {len(targets)} pending sites"
                 f", overlap {overlap_area(point, ports, radius):g} of {(2 * radius) ** 2:g} square tiles")
    if placed is None and hookup_siting:
        # Site ports where extend_power can hook them up: outside district
        # claims and with a free terminal-pole ring. One fallback below keeps
        # today's placement reachable when no such corridor exists.
        siting = set(reserved_tiles or ()) | _district_claim_tiles(bridge, surface, force)
        try:
            placed = clear_chain_positions(
                client, surface, nearest, target_position, ideals,
                **geometry,
                reserved_tiles=siting, site_ok=_roboport_hookup_site_ok(siting),
            )
        except ValueError as error:
            emit(f"  ROBOPORT HOOKUP SITING (ops_roboport_hookup_siting): no claim-free site keeps "
                 f"a hookup ring ({error}); siting on unreserved tiles only")
    if placed is None:
        try:
            placed = clear_chain_positions(
                client, surface, nearest, target_position, ideals,
                **geometry,
                reserved_tiles=reserved_tiles,
            )
        except ValueError as error:
            raise StuckError(
                f"roboport chain cannot avoid existing infrastructure: {error}"
            ) from error
    if not placed:
        raise StuckError(
            f"{target_position} is outside {purpose} coverage of the roboport at "
            f"{nearest} but no chain position could be derived; investigate directly"
        )
    if optimize and not shared:
        better = improve_first_hop(
            client, surface, nearest, target_position, placed, ports=ports, pending=work, port_ghosts=port_ghosts,
            **geometry,
            reserved_tiles=blocked, site_ok=_roboport_hookup_site_ok(blocked),
        )
        if better != placed:
            before = overlap_area(placed[0], ports, radius)
            after = overlap_area(better[0], ports, radius)
            emit(f"  ROBOPORT AREA: {purpose} first hop {placed[0]} -> {better[0]} for {len(work)} pending sites"
                 f", overlap {before:g} -> {after:g} of {(2 * radius) ** 2:g} square tiles")
            placed = better
    if optimize:
        shared_area, extra = logistics_overlap(placed[0], ports)
        emit(f"  ROBOPORT LOGISTICS: proposed {placed[0]} shares {shared_area:g} square tiles"
             f" with existing ports, {extra:g} additional copies")
    wave_starts = (
        range(0, len(placed), _ROBOPORT_WAVE)
        if client is None else range(0, _ROBOPORT_WAVE, _ROBOPORT_WAVE)
    )
    for wave_start in wave_starts:
        wave = placed[wave_start:wave_start + _ROBOPORT_WAVE]
        remaining = len(placed) - wave_start - len(wave)
        actions = [
            {"action_type": "place_ghost", "entity": "roboport", "position": {"x": x, "y": y}}
            for x, y in wave
        ]
        plan = {"phases": [{"name": "roboport_bridge", "actions": actions}], "surface": surface, "force": force}
        invocations = getattr(bridge, "operation_invocations", None)
        funded_wave = getattr(invocations, "capturing_submissions", False)
        if funded_wave:
            try:
                assert_affordable(client, surface, force, plan, "roboport_bridge", emit)
            except MaterialShortage as error:
                error.details["remaining_bridge_bill"] = {"roboport": remaining + len(wave)}
                raise
        if client is not None and hasattr(client, "command"):
            # Stage the electrical branch while the future port is still
            # inside the current port's construction reach. The port then
            # lands beside a generated pole in the same controller pass,
            # rather than spending a later pass discovering `no_power` and
            # building the very same branch after the fact.
            for position in wave:
                power_reserved = set(reserved_tiles or ())
                power_reserved.update(footprint_tile_indices(position, 4))
                try:
                    config = active_session_config()
                    port_footprint = (
                        ENTITY_FOOTPRINTS["roboport"]
                        if config and (optimize or getattr(config, "prestaged_roboport_footprint", False)
                                       or getattr(config, "roboport_hookup_siting", False))
                        else None
                    )
                    powered = extend_power(
                        client, bridge, surface, force, position, emit,
                        reserved_tiles=power_reserved,
                        consumer_footprint=port_footprint,
                        construction_reach=(
                            nearest, _ROBOPORT_CONSTRUCTION_RADIUS, optimize,
                        ),
                    )
                except StuckError as error:
                    if not funded_wave or position != wave[-1] or not _complete_bridge_is_building(error, position):
                        raise
                    # The whole funded bridge is acknowledged and its poles
                    # avoid this port's footprint, which is inside the current
                    # port's reach. Dispatch the paid port ghost with it so bots
                    # build both at once instead of a second controller pass
                    # submitting the port after the poles finish (W27 s204110:
                    # every hop of a five-port pipeline chain took two passes).
                    _submit(client, bridge, surface, plan, "roboport_bridge", emit, require_funded=True)
                    error.details["coverage_wave"] = [[x, y] for x, y in wave]
                    raise
                if not powered:
                    raise StuckError(
                        f"roboport at {position} cannot be connected to generated "
                        "power before its coverage ghost is submitted"
                    )
        _submit(client, bridge, surface, plan, "roboport_bridge", emit,
                **({"require_funded": True} if funded_wave else {}))
        if client is None:
            # Offline geometry callers have no live entity state to reobserve.
            # They retain the complete deterministic chain calculation while
            # real runs stop after one submitted, bot-built wave below.
            continue
        # A roboport with no power provides NO coverage of either kind, so chaining
        # one out without connecting it just moves the stall. Observed live: a
        # bridged roboport sat at no_power and its ghosts never built.
        #
        # The status has to be read AFTER the roboport actually exists. Checking
        # straight after submitting the plan read the status of a ghost, which is
        # None rather than "no_power", so the guard passed vacuously and left an
        # unpowered roboport serving nothing.
        for position in wave:
            status = _await_built_status(
                client, surface, position,
                timeout_seconds=_INFRASTRUCTURE_BUILD_SECONDS,
            )
            if status is None:
                _defer_roboport_coverage_wave(
                    target_position, purpose, wave, state="constructing", remaining=remaining,
                )
            generation = (
                live_base.network_generation_kw(
                    client, surface, force, position,
                )
                if status == "low_power" and hasattr(client, "command") else None
            )
            if status == "no_power" or (
                status == "low_power"
                and (generation is None or generation <= 0)
            ):
                emit(f"  bridged roboport at {position} is {status} -- connecting it")
                # The roboport dodged reserved tiles, but its power chain has
                # to dodge them too: a hop through a sibling plan's future
                # footprint becomes a pole on a pipe ghost (2026-09-05: the
                # crude pipeline died on a roboport-chain pole at -297.5,-57.5).
                if not extend_power(
                    client, bridge, surface, force, position, emit,
                    reserved_tiles=reserved_tiles,
                ):
                    raise StuckError(
                        f"roboport at {position} cannot be powered; it would provide no "
                        f"{purpose} coverage"
                    )
                _defer_roboport_coverage_wave(
                    target_position, purpose, wave, state="power_wait", remaining=remaining,
                )
        if client is not None or wave_start + _ROBOPORT_WAVE < len(placed):
            _await_roboport_charge(client, surface, force, nearest, wave, emit)
        if client is not None:
            if optimize and purpose == "construction":
                served = target_position in live_base.confirmed_construction_positions(
                    client, surface, force, [target_position],
                )
            elif optimize:
                served = live_base.logistic_networks_covering(client, surface, force, [target_position])[0] is not None
            else:
                verified = live_base.nearest_roboport(client, surface, force, target_position)
                served = verified is not None and service_distance(verified, target_position, square=square) <= radius
            if served:
                return True
            _defer_roboport_coverage_wave(
                target_position, purpose, wave, state="constructing", remaining=remaining,
            )
    # Verify the target actually entered coverage instead of assuming the
    # chain did: dropped final hops (blocked tiles) used to return success
    # with the gap intact, and a built chest would then sit in no network
    # forever (2026-09-04: a plastic provider 28 tiles from its port while
    # construction coverage reported fine).
    verified = live_base.nearest_roboport(client, surface, force, target_position)
    if verified is not None and service_distance(
        verified, target_position, square=square,
    ) <= radius:
        return True
    settle_seconds = scaled_wait_seconds(_COVERAGE_VERIFY_SETTLE_SECONDS, fast_seconds=0.0)
    if settle_seconds > 0:
        time.sleep(settle_seconds)
        verified = live_base.nearest_roboport(client, surface, force, target_position)
        if verified is not None and service_distance(
            verified, target_position, square=square,
        ) <= radius:
            return True
    raise StuckError(
        f"{target_position} is still outside {purpose} coverage "
        f"(radius {radius:.0f}) after chaining; nearest roboport is "
        f"{verified} -- investigate directly",
        code="coverage_gap",
        details={
            "purpose": purpose,
            "target": [target_position[0], target_position[1]],
            "nearest": (
                [verified[0], verified[1]] if verified is not None else None
            ),
            "gap": (
                service_distance(verified, target_position, square=square)
                if verified is not None else None
            ),
            "radius": radius,
            "waves_placed": len(placed),
        },
    )


def _logistic_chest_positions(plan: dict) -> list[Point]:
    """Every coloured logistic chest a plan places -- its requester feed chests
    and its passive-provider output chest.

    These are known at plan time, so their coverage can be guaranteed before
    the stage is ever expected to work rather than diagnosed after it silently
    fails to.
    """
    return [
        (action["position"]["x"], action["position"]["y"])
        for phase in plan["phases"] for action in phase["actions"]
        if action.get("entity") in _LOGISTIC_CHEST_ENTITIES
    ]


def _missing_logistic_service(client, surface, force, positions):
    try:
        networks = live_base.logistic_networks_covering(client, surface, force, positions)
    except (live_base.TelemetryError, RconError, OSError) as error:
        raise StuckError(
            "Cannot verify logistics coverage before placement",
            code="logistic_coverage_unknown", state="coverage_wait", classification="intended_difficulty",
            details={"positions": positions},
        ) from error
    return [p for p, network in zip(positions, networks, strict=True) if network is None]


def _verify_logistic_service(client, surface, force, positions):
    missing = _missing_logistic_service(client, surface, force, positions)
    if missing:
        raise StuckError(
            f"Waiting for native logistics coverage at {missing[0]}",
            code="logistic_coverage_wait", state="coverage_wait", classification="intended_difficulty",
            details={"positions": missing},
        )


def _new_logistic_chests(plan: dict) -> list[Point]:
    """Snap only new chest placements. Configuration and retirement cannot stage ports."""
    return sorted({
        (math.floor(a["position"]["x"]) + 0.5, math.floor(a["position"]["y"]) + 0.5)
        for a in plan_actions(plan)
        if a.get("action_type") in {"place_entity", "place_ghost"} and a.get("entity") in _LOGISTIC_CHEST_ENTITIES
    })


def stage_plan_logistics(client, bridge, surface, force, plan, emit, reserved_tiles) -> bool:
    """Use the same sibling reservations for supply and construction staging."""
    config = active_session_config()
    if not (config and config.roboport_area_planning):
        return False
    chests = _new_logistic_chests(plan)
    if not chests:
        return False
    return _stage_chest_coverage(client, bridge, surface, plan, emit, chests, reserved_tiles, force=force)


def _stage_chest_coverage(client, bridge, surface, plan, emit, chests, reserved_tiles=None, *, force=None) -> bool:
    reserved = set(reserved_tiles or ())
    reserved.update((math.floor(x), math.floor(y)) for x, y in chests)
    construction = []
    for action in plan_actions(plan):
        if action.get("action_type") not in {"place_entity", "place_ghost"}:
            continue
        if action["entity"] not in _LOGISTIC_CHEST_ENTITIES:
            reserved.update(entity_footprint_tiles(action))
            construction.append((action["position"]["x"], action["position"]["y"]))
    return ensure_logistic_coverage(
        client, bridge, surface, force or plan.get("force", "player"), chests, emit,
        reserved_tiles=reserved, construction_targets=construction,
    )


def ensure_logistic_coverage(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    chest_positions: Sequence[Point], emit: Callable[[str], None], *,
    reserved_tiles: set[tuple[int, int]] | None = None,
    construction_targets: Sequence[Point] = (),
) -> bool:
    """Put every one of `chest_positions` inside a roboport's LOGISTIC supply
    area, chaining roboports out where it isn't. Returns True if anything was
    added.

    Construction coverage is not enough and never was: it reaches 55 tiles
    while the supply area reaches 25, so a chest can be built perfectly and
    still belong to no network. Area planning uses a native batch check and
    stages at most one extension before checking the whole set again. The
    baseline re-queries the nearest port for each chest in turn.
    """
    positions = sorted({tuple(p) for p in chest_positions})
    config = active_session_config()
    if positions and config and config.roboport_area_planning and hasattr(client, "command"):
        missing = _missing_logistic_service(client, surface, force, positions)
        if not missing:
            return False
        # Stage one paid hop, then reobserve all chests. A charging port,
        # an absent anchor or geometric reach alone cannot clear this gate.
        acted = extend_roboport_coverage(
            client, bridge, surface, force, missing[0], emit, purpose="logistic",
            reserved_tiles=reserved_tiles, pending_positions=missing, construction_targets=construction_targets,
        )
        _verify_logistic_service(client, surface, force, positions)
        return acted
    added = False
    for position in positions:
        added |= extend_roboport_coverage(
            client, bridge, surface, force, position, emit, purpose="logistic",
            reserved_tiles=reserved_tiles, pending_positions=chest_positions,
        )
    return added
