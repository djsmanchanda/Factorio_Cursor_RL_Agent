# Path: orchestrator/autonomous_builder.py
# Purpose: Goal-driven autonomous factory expansion on a real base -- given a target item, recursively ensures every ingredient in its recipe chain has a real, working production stage, deciding placement, connections, and troubleshooting itself.

from __future__ import annotations

import json
import hashlib
import math
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from weakref import WeakKeyDictionary

from orchestrator import extraction_state, live_base, operation_facts, resource_patches, stage_extraction
from orchestrator import session_semantics
from orchestrator.build_decisions import (
    _heaviest_source,
    _mineable,
    _stage_inserter_type,
    diagnose_replenishment,
    expansion_target,
    may_consume_stocked_inputs,
)
from orchestrator.bootstrap_work import BootstrapWorkLedger
from orchestrator.loan_gate_retries import (
    GateRetries, identity as gate_retry_identity, LIMIT as _LOAN_GATE_REFRESH_LIMIT,
)
from orchestrator.build_diagnostics import _diagnose_blockage, _side_sample_plate_output
from orchestrator.bootstrap_district import (
    BootstrapDistrictLedger, BootstrapDistrictState, BootstrapLifecycleError,
    REQUIRED_RESERVATION_ROLES,
)
from orchestrator.bootstrap_profiles import bootstrap_profile
from orchestrator.bootstrap_supply import (
    BootstrapSupplyError, ensure_bootstrap_supply,
)
from orchestrator.bootstrap_steam_power import maybe_ensure_bootstrap_steam_power, recent_consumption_kw
from orchestrator.configuration_preconditions import mall_configuration_guard
from orchestrator.construction_stock import (
    BULK_CONSTRUCTION_ITEMS, FALLBACK_STACK_SIZE, MallReserve, mall_reserve,
)
from orchestrator.construction_coverage import extend_owned_refinery_power, funded_stage_delivery_provider
from orchestrator.baseline_production import (
    BASELINE_MACHINES, BASELINE_PLATES, BOOTSTRAP_FURNACE_CAPS,
    BOOTSTRAP_MALL_SLOT_TARGET,
    CHEMICAL_BOOTSTRAP_LADDER, CORE_MALL_PRODUCERS,
    PLATE_FOUNDATION_BUILD_ORDER, PLATE_FOUNDATION_FURNACES,
    RATIONED_MALL_BATCH_ITEMS,
    baseline_build_order, baseline_drill_phase, baseline_plate_draw,
    coherent_drill_cap, demand_adjusted_plate_draw, drill_phase_for_draw,
    smelter_count_for_draw, STEEL_BASELINE_FURNACES,
    STEEL_IRON_CAPACITY_FLOOR,
)
from orchestrator.game_bridge import GameBridge, load_json
from orchestrator.controller_budget import (
    BudgetExhausted, begin_run_budget, consume_diagnosis,
    consume_remediation, consume_wait, end_run_budget,
)
from orchestrator.mine_retirement import retire_depleted_mines
from orchestrator.mine_output_tap import legacy_output_tap_plan
from orchestrator.mall_builder import (
    build_packed_quad_stage,
    build_compact_mall_stage, compact_mall_first_craft, compact_mall_project_bill,
    DEMAND_MALL_SLOT_TARGET,
    locate_mall_cell,
    mall_slot_positions,
    mall_allocation_completes_pair,
    mall_cell_needs_rebuild,
    compact_cell_machine_positions,
    mall_demand_slot_count,
    mall_entity_positions,
    mall_grid_reserved_tiles,
    mall_slot_is_demand,
    mall_slot_count,
    mall_slot_uses_shared_provider,
    next_shared_provider_retrofit_plan,
    owned_packed_quad_allocation,
    packed_quad_chest_cap,
    packed_quad_partner,
    packed_quad_project_bill,
    packed_quad_provider,
    preview_packed_quad_allocation,
    quad_mall_center,
    quad_support_inserter_type,
    preview_quad_mall_allocation,
    quad_mall_project_bill,
    preview_mall_allocation,
    refresh_paired_mall_requests,
    paired_mall_cell_plan,
    rebuild_incomplete_mall_cell,
    reset_owned_overflow_cells,
    seed_cell_includes_substation,
    _clear_stale_side_requests,
)
from orchestrator import mall_growth
from orchestrator.mall_bootstrap import (
    MallBootstrapLoan, MallBootstrapStep,
    _LOAN_REQUEST_HEADROOM_FRACTION,
    active_bootstrap_loans,
    bootstrap_external_shortages,
    bootstrap_loan_facts,
    bootstrap_loan_plan,
    next_bootstrap_step,
    preserve_bootstrap_step,
    promote_bootstrap_loan_plan,
    release_bootstrap_loan_plan,
    restore_bootstrap_loan_plan,
)
from orchestrator.material_reservations import (
    CompactCellClaim, MaterialProject, MaterialReservationError, MaterialReservationLedger,
    plan_material_bill, set_active_material_ledger,
)
from orchestrator.logistic_chest_budget import plan_dependency_chest_budget
from orchestrator.parts_mall import (
    MaterialShortage, STARTER_MALL_TARGETS, add_demands, mission_mall_targets, standing_gate_target,
    wait_for_stock,
)
from orchestrator.intermediate_scaling import (
    backlog_seconds,
    is_promotable,
    live_intermediate_demand, promoted_companion_machine_count,
    PROMOTED_LINE_MIN_MACHINES,
    output_per_machine,
    promoted_line_belt_type, promoted_line_machine_count, supports_shared_intermediate,
)
from orchestrator.transport_energy import (
    TransportEnergy, observe_transport_energy, prefer_direct_transport,
)
from orchestrator.extraction_route import live_collector_link, live_route_preflight
from orchestrator.priority_list import PriorityList
from orchestrator.power_district import ensure_power_capacity, load_reserved_tiles, usable_metrics
from orchestrator.session_config import (
    active_session_config,
    is_fast_execution,
    scaled_poll_seconds,
    scaled_wait_seconds,
)
from orchestrator.recoverable_retirement import (
    RecoverableRetirementError, RecoverableRetirementPending,
    RecoverableRetirementStorageWait, retire_entities_via_bots,
)
from orchestrator.extraction_transport import (
    planned_entity_count, planned_footprint_tiles, preflight_ingredient_transport,
)
from orchestrator.refinery_state import (
    ManagedRefineryState, PolePreservingGrowth, _assert_live_actions, add_owned_power,
    assert_refinery_removals_owned,
    infer_refinery_state, live_refinery_placements,
    missing_refinery_placements, owned_extra_poles, recover_managed_refinery, refinery_provider_link,
    unbuilt_refinery_placements,
)
from orchestrator.stage_chemical import (
    ensure_battery_cell, ensure_coal_mine, ensure_oil_cell,
    ensure_sulfuric_acid_cell,
)
from orchestrator.stage_extraction import (
    LOCAL_MODE_MAX_LINK_TILES, existing_mine_service_geometry,
    candidate_mining_origins as _candidate_mining_origins,  # noqa: F401 - compatibility export
    choose_mining_origin as _choose_mining_origin,  # noqa: F401 - compatibility export
    mining_drill_positions as _mining_drill_positions,  # noqa: F401 - compatibility export
    mine_short_of_furnace_appetite,
    plan_local_extraction,
    planned_smelter_count_for_drills,
    smelter_count_for_drills,
)
from planners.resource_layouts import mine_substation_positions
from planners.assembler_tiers import (
    UPGRADE_RESERVE, BaseCapability, entity_upgrade_plan, mall_machine,
)
from orchestrator.stage_recovery import owned_starved_stage_rows, repair_existing_ingredient_transport
from orchestrator.stage_services import (
    StuckError,
    _BLOCKAGE_INTERVAL,
    _BLOCKAGE_ROUNDS,
    _DEFAULT_BELT,
    _DEFAULT_INSERTER,
    _LOGISTIC_CHEST_ENTITIES,
    _ROBOPORT_LINK_DISTANCE,
    _ROBOPORT_SERVICE_AREAS,
    _STAGE_CHEST_REACH,
    _diagnose_machines,
    _logistic_chest_positions,
    _submit,
    _wait_for_ghosts,
    assert_affordable,
    coverage_progress_revision,
    construction_supply_chain_is_scheduled,
    ensure_logistic_coverage,
    extend_power,
    extend_roboport_coverage,
    reset_coverage_progress,
    service_distance,
    validate_builder_target,
)
from orchestrator.stage_transport import (
    _BELT_TIERS_CHEAPEST_FIRST,
    _publish_output_chest,
    _direct_single_belt_feed,
    _swap_infinity_chests,
    _transport_mode,
    ensure_ingredient_transport,
    relocate_blocking_poles,
    transport_grace_seconds,
)
from orchestrator.work_state import WorkStateSignal
from planners.bootstrap_smelting import (
    direct_smelter_positions,
    generate_direct_smelter,
    logistic_smelter_origin,
    retire_direct_smelter_plan,
    retire_logistic_smelter_plan,
)
from planners.infrastructure import strip_local_power
from planners.infrastructure_geometry import footprint_tile_indices, native_construction_position
from planners.local_layout_planner import LocalLayoutPlanner
from planners.mall_layout import (
    generate_compact_mall_request_update, generate_mall_provider_limit_update,
    generate_mall_chest_gate_update, generate_mall_stock_gate_update,
    generate_promoted_mall_retirement_plan,
    recipe_group_name, recipe_group_requests,
    request_multiplier as standard_mall_request_multiplier,
)
from planners.stock_gating import chest_gate
from planners.plan_validation import ENTITY_FOOTPRINTS, actions as plan_actions
from planners.infrastructure import POLE_SPECS
from planners.recipe_data import (
    BELT_TIERS,
    LINE_RECIPES,
    MACHINE_SPEEDS,
    ITEM_STACK_SIZES,
    SIDELOAD_NORTH_COL,
    SIDELOAD_SOUTH_COL,
    install_catalog_line_recipes,
    install_catalog_machines,
    install_catalog_stack_sizes,
    machine_ingredient_rates,
)
from planners.smelter_block import (
    FURNACES_PER_MODULE, REFINERY_CAPACITY_SCHEDULES,
    generate_managed_refinery_extension_plan,
    generate_managed_refinery_plan, refinery_interfaces, scheduled_refinery_target,
    split_managed_refinery_extension_plan,
)
from tools.rcon_client import RconClient, RconError

Point = tuple[float, float]
_DEFAULT_MACHINE_COUNT = 2
_FAST_BELT_IRON_CAPACITY = 24
#: Plates that follow iron past the 96-drill phase under unbounded_post_plastic_extraction.
_UNBOUNDED_POST_PLASTIC_PLATES = frozenset({"copper-plate", "stone-brick"})
#: Production-statistics baselines and rates expire with their client's world connection.
_ITEM_RATE_SAMPLES: WeakKeyDictionary[RconClient, dict[tuple[str, str, str, bool],
                                                     tuple[int, float, float | None]]] = WeakKeyDictionary()
#: Two readings closer than this are too noisy for a rate; the last measured rate stands.
_ITEM_RATE_WINDOW_TICKS = 600


class ProductionPrerequisiteDeferred(WorkStateSignal):
    """A construction item must wait for a cheaper upstream capacity phase."""

    def __init__(
        self, message: str, *, code: str = "production_prerequisite_deferred",
        classification: str = "intended_difficulty", state: str = "planned",
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(
            message, code=code, classification=classification,
            state=state, details=details,
        )

# A livelock re-selects the same task and gets the same result forever.
# max_iterations never bounded it: `iteration` only advances on goal work,
# so every mall/prep `continue` skipped it and a stuck run spun for hours.
# This counts consecutive passes that chose the same task at the same
# completion -- real progress moves one of them.
_MAX_UNCHANGED_PASSES = 12
# Construction and charging continue in Factorio while the controller waits.
# Ten seconds preserves the 120-second unchanged-pass safety horizon while
# avoiding up to 30 seconds of dispatch latency at every cleared foundation
# condition.
_PENDING_FOUNDATION_POLL_SECONDS = 10.0
_BOOTSTRAP_LOAN_POLL_SECONDS = 5.0
_FAST_BOOTSTRAP_LOAN_POLL_SECONDS = 0.75
_FAST_LOAN_POLL_ENABLED = False
_QUAD_MALL_PACKING_ENABLED = False
_LOAN_INPUT_RECOVERY_ENABLED = False
_MALL_OUTLET_CLEARANCE_ENABLED = False
_MALL_DONOR_GATE_ENABLED = False
_MALL_CAP_OWNERSHIP_ENABLED = False
_MALL_DISPLACED_INPUT_ENABLED = False
# Clean-boundary levers (OperationSessionConfig docs); module fallbacks stay off for run().
_NO_HIDDEN_EXTEND_SUBSTITUTION_ENABLED = False
_EXPOSE_CHEMICAL_LADDER_RUNGS_ENABLED = False
# AC-phase gate levers (OperationSessionConfig docs); module fallbacks stay off for run().
_POWER_SHORTFALL_UNLOCKS_POWER_DISTRICT_ENABLED = False
_STEEL_DEMAND_UNLOCKS_PROMOTION_ENABLED = False
_EXPANDABLE_MALL_GRID_ENABLED = False
# Reservation lifecycle levers (OperationSessionConfig docs); module fallbacks stay off for run().
_RELEASE_PLACED_MALL_BILL_ENABLED = False
_DEPENDENCY_DEPTH_RESERVATIONS_ENABLED = False
_PER_PACKET_OIL_PRECHECK_ENABLED = False
# C7-C9 scaling levers (OperationSessionConfig docs); module fallbacks stay off for run().
_UNBOUNDED_POST_PLASTIC_EXTRACTION_ENABLED = False
_POLE_PRESERVING_IRON_GROWTH_ENABLED = False
_MEASURED_BELT_FURNACE_GATES_ENABLED = False
_GAME_TICKS_PER_SECOND = 60.0
#: Module fallback for each operation-session lever (``OperationSessionConfig``
#: field -> attribute).  Inside a ``DeterministicSession`` scope the session's
#: frozen config decides; outside one (the deterministic ``run()`` loop, direct
#: unit tests) the attribute does, so its default-off value and monkeypatches hold.
_SESSION_LEVER_GLOBALS = {
    "ac_loan_unlocks_slots": "_AC_LOAN_UNLOCKS_MALL_SLOTS",
    "oil_kit_caps": "_OIL_KIT_MALL_CAPS_ENABLED",
    "kit_loan_promotion": "_KIT_LOAN_PROMOTION_ENABLED",
    "ac_consumer_batch": "_AC_CONSUMER_BATCH_ENABLED",
    "engine_batch": "_ENGINE_BATCH_ENABLED",
    "ladder_placed_rungs": "_LADDER_PLACED_RUNGS_ENABLED",
    "ac_kit_promotion": "_AC_KIT_PROMOTION_ENABLED",
    "fast_loan_poll": "_FAST_LOAN_POLL_ENABLED",
    "post_ac_finite_batch": "_POST_AC_FINITE_BATCH_ENABLED",
    "quad_mall_packing": "_QUAD_MALL_PACKING_ENABLED",
    "reconcile_superseded_pipe_claim": "_RECONCILE_SUPERSEDED_PIPE_CLAIM_ENABLED",
    "loan_input_recovery": "_LOAN_INPUT_RECOVERY_ENABLED",
    "mall_outlet_clearance": "_MALL_OUTLET_CLEARANCE_ENABLED",
    "mall_donor_gate": "_MALL_DONOR_GATE_ENABLED",
    "mall_cap_ownership": "_MALL_CAP_OWNERSHIP_ENABLED",
    "mall_displaced_input": "_MALL_DISPLACED_INPUT_ENABLED",
    "no_hidden_extend_substitution": "_NO_HIDDEN_EXTEND_SUBSTITUTION_ENABLED",
    "expose_chemical_ladder_rungs": "_EXPOSE_CHEMICAL_LADDER_RUNGS_ENABLED",
    "power_shortfall_unlocks_power_district": "_POWER_SHORTFALL_UNLOCKS_POWER_DISTRICT_ENABLED",
    "steel_demand_unlocks_promotion": "_STEEL_DEMAND_UNLOCKS_PROMOTION_ENABLED",
    "expandable_mall_grid": "_EXPANDABLE_MALL_GRID_ENABLED",
    "release_placed_mall_bill": "_RELEASE_PLACED_MALL_BILL_ENABLED",
    "dependency_depth_reservations": "_DEPENDENCY_DEPTH_RESERVATIONS_ENABLED",
    "per_packet_oil_precheck": "_PER_PACKET_OIL_PRECHECK_ENABLED",
    "unbounded_post_plastic_extraction": "_UNBOUNDED_POST_PLASTIC_EXTRACTION_ENABLED",
    "pole_preserving_iron_growth": "_POLE_PRESERVING_IRON_GROWTH_ENABLED",
    "measured_belt_furnace_gates": "_MEASURED_BELT_FURNACE_GATES_ENABLED",
}


def _session_lever(name: str) -> bool:
    """One default-off lever: the open session's frozen config, else this module's attribute."""
    attribute = _SESSION_LEVER_GLOBALS[name]
    config = active_session_config()
    return globals()[attribute] if config is None else getattr(config, name)


def _disarm_lever_fallbacks() -> None:
    """Open a deterministic ``run()`` default-off by clearing every module lever fallback.

    Only the deterministic opener calls this.  Operation sessions scope their own
    frozen ``OperationSessionConfig`` and never write or reset these attributes,
    so constructing one leaves an out-of-session override in place.
    """
    for attribute in _SESSION_LEVER_GLOBALS.values():
        globals()[attribute] = False


def _bootstrap_loan_poll_seconds() -> float:
    """Wall-clock wait between loan progress polls (lever ``fast_loan_poll`` shortens it)."""
    base = (
        _FAST_BOOTSTRAP_LOAN_POLL_SECONDS
        if _session_lever("fast_loan_poll")
        else _BOOTSTRAP_LOAN_POLL_SECONDS
    )
    return scaled_wait_seconds(base, fast_seconds=0.0)


def _sleep_wait(seconds: float, *, fast_seconds: float | None = 0.0) -> None:
    """Sleep only for the scaled wall-clock delay; skip blocking sleeps under fast execution."""
    delay = scaled_wait_seconds(seconds, fast_seconds=fast_seconds)
    if delay > 0.0:
        time.sleep(delay)


# Extraction builds a capacity gate ran in place of the requested operation, for
# the one recorder an operation session opens (None elsewhere: run() records nothing).
_SUBSTITUTED_OPERATIONS: ContextVar[list[dict] | None] = ContextVar(
    "substituted_operations", default=None,
)


@contextmanager
def recording_substituted_operations() -> Iterator[list[dict]]:
    """Collect every hidden extraction build made inside the scope, in order."""
    recorded: list[dict] = []
    token = _SUBSTITUTED_OPERATIONS.set(recorded)
    try:
        yield recorded
    finally:
        _SUBSTITUTED_OPERATIONS.reset(token)


def _extraction_gate_substitution(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    reference_point: Point, emit: Callable[[str], None], *, gate: str,
    extraction: str, target_item: str, measured: object, required: object,
    expand: bool = True, require_choice: bool = False, **facts: object,
) -> None:
    """A capacity gate's extraction remedy: build it in place (default) or refuse typed.

    By default the gate still runs ``build_mining_stage`` for the requested
    item's operation, and the swap is recorded so receipts and credit
    assignment see it.  With ``no_hidden_extend_substitution`` nothing is
    placed: a ``needs_extend`` deferral names the gate and the extraction
    operation the caller may choose instead.
    """
    family = "extend" if expand else "foundation"
    if require_choice or _session_lever("no_hidden_extend_substitution"):
        emit(f"  NEEDS EXTEND ({gate}): {target_item} waits for {family} {extraction}; no hidden build")
        raise ProductionPrerequisiteDeferred(
            f"{target_item} needs {family} {extraction} first "
            f"({gate}: measured {measured}, required {required})",
            code="needs_extend", state="supply_wait",
            details={"gate": gate, "extraction": extraction, "target_item": target_item,
                     "measured": measured, "required": required, "family": family, **facts},
        )
    recorder = _SUBSTITUTED_OPERATIONS.get()
    if recorder is not None:
        recorder.append({"family": family, "target": extraction, "gate": gate, "target_item": target_item})
    build_mining_stage(
        client, bridge, surface, force, extraction, reference_point, emit, expand=expand,
    )


_MAX_PRIORITY_SLEEP_SECONDS = 30.0


# How long one logistic-coverage remedy may wait for a just-connected
# roboport to charge before the round is honestly reported as a no-op. A fresh
# port lands at ~50% of 100 MJ and draws megawatts while topping up; without a
# real wait every round re-diagnosed the same orphaned chest within seconds,
# burned all six rounds on nothing, and killed the run (live, 2026-08-22).
_LOGISTIC_CHARGE_WAIT_SECONDS = 90.0

# A construction-material provider may be needed while an earmarked stage's
# own logistic inventory is empty. Keep that temporary chest outside the full
# stage area so it cannot occupy a reserved mine or refinery expansion tile.
# The cache makes every remediation round reuse the same chest.
_STAGE_DELIVERY_PROVIDERS: dict[tuple[str, str, str, Point], Point] = {}
_REFINERY_SITE_RESERVATIONS: dict[
    tuple[str, str, str], tuple[Point, Point],
] = {}
_BOOTSTRAP_DISTRICT_LEDGER: BootstrapDistrictLedger | None = None
_MATERIAL_RESERVATION_LEDGER: MaterialReservationLedger | None = None
_BOOTSTRAP_WORK_LEDGER: BootstrapWorkLedger | None = None
# The first steel furnace is an upstream construction capability: once its
# finite, steel-cyclic pole stock is selected, other projects must carry any
# shared-stock shortfall instead of taking those anchors back.
_STEEL_STARTER_RESERVATION_PRIORITY = 100
# How many nearest legal direct-starter sites the compact steel seed tries
# before declaring the patch full. One is the old, fragile behaviour; a few
# keeps the same survey cost while the seed can route around a blocked site.
_STEEL_SEED_SITE_CANDIDATES = 4


def _reconcile_bootstrap_work(
    client: RconClient, surface: str, force: str,
) -> None:
    """Drop only dependencies whose child now has measured production."""
    ledger = _BOOTSTRAP_WORK_LEDGER
    if ledger is None:
        return
    candidates = {
        child for children in ledger.edges.values() for child in children
    }
    completed = []
    for item in candidates:
        try:
            if _has_producer(client, surface, force, item):
                completed.append(item)
        except Exception:
            # Observation loss never releases restart-persistent work.
            continue
    ledger.reconcile(completed)


def _bootstrap_lifecycle_stuck(
    recipe: str, error: BootstrapLifecycleError,
) -> StuckError:
    return StuckError(
        f"{recipe} bootstrap district lifecycle is contradictory: {error}",
        code="bootstrap_lifecycle_conflict",
        classification="bug",
        state="failed",
        details={"recipe": recipe, "reason": str(error)},
    )


def _placement_actions(plan: dict) -> tuple[dict, ...]:
    return tuple(
        action for action in plan_actions(plan)
        if action.get("action_type") in {"place_entity", "place_ghost"}
    )


def _area_tiles(area: tuple[Point, Point]) -> frozenset[tuple[int, int]]:
    minimum, maximum = area
    return frozenset(
        (x, y)
        for x in range(math.floor(minimum[0]), math.ceil(maximum[0]))
        for y in range(math.floor(minimum[1]), math.ceil(maximum[1]))
    )


def _bootstrap_state(recipe: str) -> BootstrapDistrictState | None:
    if _BOOTSTRAP_DISTRICT_LEDGER is None:
        return None
    try:
        return _BOOTSTRAP_DISTRICT_LEDGER.load(recipe)
    except BootstrapLifecycleError as error:
        raise _bootstrap_lifecycle_stuck(recipe, error) from error


def _all_plate_pioneers_released() -> bool:
    """Whether every temporary iron, copper, and stone starter is retired."""
    states = tuple(
        _bootstrap_state(recipe) for recipe in PLATE_FOUNDATION_BUILD_ORDER
    )
    return all(
        state is not None and state.lifecycle_state == "released"
        for state in states
    )


def _bootstrap_owned_actions(
    recipe: str, furnace_count: int,
) -> tuple[dict, ...]:
    state = _bootstrap_state(recipe)
    if state is None or state.replacement_furnaces != furnace_count:
        return ()
    return state.replacement_actions


def _bootstrap_owned_transport_tiles(
    recipe: str, replacement_origin: Point,
) -> set[tuple[int, int]]:
    """Exact route reservation available to a matching provisioning retry."""
    state = _bootstrap_state(recipe)
    if (
        state is None
        or state.lifecycle_state != "provisioning"
        or state.replacement_origin != replacement_origin
    ):
        return set()
    return set(state.reservations.get("transport_service", frozenset()))


def _bootstrap_owned_transport_route(
    recipe: str, replacement_origin: Point, source: Point,
) -> tuple[dict, ...] | None:
    """Return the first exact route on a provisioning retry, or fail closed."""
    state = _bootstrap_state(recipe)
    if (
        state is None
        or state.lifecycle_state != "provisioning"
        or state.replacement_origin != replacement_origin
    ):
        return None
    if state.transport_source is None or not state.transport_actions:
        error = BootstrapLifecycleError(
            f"{recipe} provisioning predates exact transport ownership; "
            "refusing to infer and duplicate its route"
        )
        raise _bootstrap_lifecycle_stuck(recipe, error) from error
    if state.transport_source != source:
        error = BootstrapLifecycleError(
            f"{recipe} transport source moved from {state.transport_source} to {source}"
        )
        raise _bootstrap_lifecycle_stuck(recipe, error) from error
    return tuple(json.loads(json.dumps(action)) for action in state.transport_actions)


def _measured_bootstrap_replacement_output(
    client: RconClient, surface: str, recipe: str,
    state: BootstrapDistrictState,
) -> int:
    machine = LINE_RECIPES[recipe]["machine"]
    positions = tuple(
        (float(action["position"]["x"]), float(action["position"]["y"]))
        for action in state.replacement_actions
        if action.get("entity") == machine
    )
    counters = live_base.progress_counters(client, surface, positions)
    return sum(int(value // 1000) for value in counters.values())


def _record_bootstrap_pioneer(recipe: str, ore: str, plan: dict) -> None:
    if _BOOTSTRAP_DISTRICT_LEDGER is None:
        return
    try:
        _BOOTSTRAP_DISTRICT_LEDGER.record_pioneer(
            recipe, ore, _placement_actions(plan),
        )
    except BootstrapLifecycleError as error:
        raise _bootstrap_lifecycle_stuck(recipe, error) from error


def _record_bootstrap_provisioning(
    recipe: str, extraction, replacement_plan: dict,
    system_plan: dict, route_actions: Sequence[dict], provider: Point,
) -> None:
    """Reserve the complete future district before construction can spend it."""
    if _BOOTSTRAP_DISTRICT_LEDGER is None:
        return
    state = _bootstrap_state(recipe)
    if state is None:
        # Mall-first opening (2026-09-04): no starter stack precedes the
        # first foundation, so the opening district itself is the pioneer.
        # Without a lifecycle the managed gates (science transition, pipe
        # promotion, pioneer release) could never observe this district.
        _record_bootstrap_pioneer(recipe, extraction.ore, replacement_plan)
        state = _bootstrap_state(recipe)
    if state is None or state.lifecycle_state == "released":
        return
    if state.lifecycle_state != "pioneer":
        expected = extraction.smelter_origin
        if state.replacement_origin != expected:
            error = BootstrapLifecycleError(
                f"{recipe} replacement moved from {state.replacement_origin} to {expected}"
            )
            raise _bootstrap_lifecycle_stuck(recipe, error) from error
        return
    build_plan = getattr(extraction, "build_plan", None)
    mine_growth = frozenset(
        tuple(tile) for tile in (build_plan or {}).get("reserved_tiles", ())
    )
    if not mine_growth and build_plan is not None:
        mine_growth = frozenset(planned_footprint_tiles(build_plan))
    if not mine_growth:
        mine_origin = getattr(extraction, "mine_origin", (0.0, 0.0))
        mine_growth = frozenset({(math.floor(mine_origin[0]), math.floor(mine_origin[1]))})
    refinery_area = getattr(extraction, "smelter_reserved_area", None)
    refinery_growth = (
        _area_tiles(refinery_area)
        if refinery_area is not None
        else frozenset(planned_footprint_tiles(replacement_plan))
    )
    route_plan = {"phases": [{"name": "route", "actions": list(route_actions)}]}
    transport_service = frozenset(planned_footprint_tiles(route_plan))
    if not transport_service:
        transport_service = frozenset(planned_footprint_tiles(system_plan))
    district_envelope = mine_growth | refinery_growth | transport_service
    reservations = {
        "mine_growth": mine_growth,
        "refinery_growth": refinery_growth,
        "transport_service": transport_service,
        # Power and roboport placement can move within the district as terrain
        # and network reach change. Reserve their service corridor, not one
        # guessed pole/port coordinate.
        "power_service": district_envelope,
        "roboport_service": district_envelope,
    }
    if set(reservations) != REQUIRED_RESERVATION_ROLES:
        raise AssertionError("bootstrap reservation roles drifted")
    target = max(FURNACES_PER_MODULE, extraction.furnace_count)
    try:
        _BOOTSTRAP_DISTRICT_LEDGER.provision(
            recipe,
            reservations=reservations,
            replacement_origin=extraction.smelter_origin,
            replacement_provider=provider,
            replacement_furnaces=target,
            replacement_actions=_placement_actions(replacement_plan),
            transport_source=extraction.ore_output,
            transport_actions=route_actions,
        )
    except BootstrapLifecycleError as error:
        raise _bootstrap_lifecycle_stuck(recipe, error) from error


def _record_bootstrap_replacement(
    recipe: str, plan: dict, provider: Point, furnace_count: int,
) -> None:
    if _BOOTSTRAP_DISTRICT_LEDGER is None:
        return
    try:
        _BOOTSTRAP_DISTRICT_LEDGER.update_replacement(
            recipe,
            replacement_provider=provider,
            replacement_furnaces=furnace_count,
            replacement_actions=_placement_actions(plan),
        )
    except BootstrapLifecycleError as error:
        raise _bootstrap_lifecycle_stuck(recipe, error) from error


def _mark_bootstrap_replacement_submitted(recipe: str) -> None:
    """Commit the point after which retries reconcile instead of resubmit."""
    if _BOOTSTRAP_DISTRICT_LEDGER is None:
        return
    try:
        _BOOTSTRAP_DISTRICT_LEDGER.mark_replacement_submitted(recipe)
    except BootstrapLifecycleError as error:
        raise _bootstrap_lifecycle_stuck(recipe, error) from error


def _submitted_bootstrap_plan(state: BootstrapDistrictState) -> dict:
    """Rebuild the exact owned system view used only for live diagnosis."""
    return {
        "surface": state.surface,
        "force": state.force,
        "phases": [
            {
                "name": f"owned_{state.recipe}_replacement",
                "actions": [json.loads(json.dumps(action))
                            for action in state.replacement_actions],
            },
            {
                "name": f"owned_{state.ore}_transport",
                "actions": [json.loads(json.dumps(action))
                            for action in state.transport_actions],
            },
        ],
    }


def _replacement_provider_reading(
    client: RconClient, surface: str, force: str, recipe: str, provider: Point,
) -> dict | None:
    """Read the actual passive provider at ``provider``: an installed (unmarked)
    chest of ``force`` and its own logistic network, or None when unreadable.

    Point coverage alone is not entity evidence: W4 s206152 kept a marked
    provider (2412 stone-brick) inside network 2 with no entity network.
    """
    try:
        row = refinery_provider_link(client, surface, force, recipe, provider, provider)
    except (live_base.TelemetryError, RconError):
        operation_facts.record("replacement_provider_membership", recipe=recipe,
                               provider=list(provider), readable=False)
        return None
    # previous_network is only the by-position anchor at the same point.
    reading = {key: value for key, value in row.items() if key != "previous_network"}
    operation_facts.record("replacement_provider_membership", recipe=recipe,
                           provider=list(provider), readable=True, **reading)
    return reading


def _require_replacement_provider_coverage(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    recipe: str, provider: Point, emit: Callable[[str], None], *,
    reserved_plan: dict | None = None,
) -> None:
    """Under ``require_provider_logistic_before_retire``, prove the owned
    replacement provider is a logistic-network member before its starter goes.

    Membership is read from the installed, unmarked chest itself. A missing,
    marked or unreadable chest is a typed wait with no infrastructure order;
    an installed but uncovered chest requests coverage once around the
    replacement's reserved footprint, re-reads, and otherwise stays a typed wait.
    """
    config = active_session_config()
    if (config is None or not getattr(config, "require_provider_logistic_before_retire", False)
            or not hasattr(client, "command")):
        return
    details = {"recipe": recipe, "provider": list(provider)}
    reading = _replacement_provider_reading(client, surface, force, recipe, provider)
    if reading is not None and reading["installed"] and reading.get("provider_network"):
        return
    if reading is not None and reading["installed"]:
        ensure_logistic_coverage(
            client, bridge, surface, force, [provider], emit,
            reserved_tiles=None if reserved_plan is None else planned_footprint_tiles(reserved_plan),
        )
        reading = _replacement_provider_reading(client, surface, force, recipe, provider)
        if reading is not None and reading["installed"] and reading.get("provider_network"):
            return
    if reading is None:
        reason = "has unreadable logistic membership"
    elif not reading["installed"]:
        reason = "is not an installed unmarked provider"
    else:
        reason = "awaits logistic coverage"
    raise ProductionPrerequisiteDeferred(
        f"{recipe} replacement provider at {provider} {reason} before starter retirement",
        code="refinery_provider_coverage_wait",
        state="coverage_wait",
        details=details,
    )


def _ensure_power_anchor_on_generated_network(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    position: Point, label: str, emit: Callable[[str], None], *,
    reserved_tiles: set[tuple[int, int]] | None = None,
    refinery: BootstrapDistrictState | None = None,
) -> None:
    """Require the exact planned pole to belong to a generating network.

    Entity status is not sufficient evidence: a pole on an isolated network
    can report an ordinary status while every machine it serves is unpowered.
    """
    network_id = live_base.pole_network_id(client, surface, position)
    generation = (
        live_base.network_generation_kw(client, surface, force, position)
        if network_id is not None else None
    )
    if generation is not None and generation > 0:
        return
    emit(
        f"  POWER ANCHOR REPAIR: {label} at {position} is not connected "
        "to a generating network"
    )
    ledger = _BOOTSTRAP_DISTRICT_LEDGER
    acted = None
    scope = (getattr(bridge, "episode_id", None), surface, force)
    if refinery is not None and ledger is not None and (ledger.episode_id, ledger.surface, ledger.force) == scope:
        acted = extend_owned_refinery_power(
            client, bridge, surface, force, position, network_id, refinery, ledger, emit,
            reserved_tiles=reserved_tiles,
        )
    if acted is None:
        acted = extend_power(client, bridge, surface, force, position, emit, reserved_tiles=reserved_tiles)
    verified_network = live_base.pole_network_id(client, surface, position)
    verified_generation = (
        live_base.network_generation_kw(client, surface, force, position)
        if verified_network is not None else None
    )
    if (
        not acted or verified_network is None
        or verified_generation is None or verified_generation <= 0
    ):
        raise StuckError(
            f"{label} power anchor at {position} remained outside a "
            "generating network after repair",
            code="stage_power_connection_failed", classification="bug",
            state="power_wait",
            details={
                "label": label,
                "position": [position[0], position[1]],
                "network_id": verified_network,
                "generation_kw": verified_generation,
            },
        )
    emit(
        f"  POWER ANCHOR VERIFIED: {label} joined generated network "
        f"{verified_network}"
    )


def _reconcile_submitted_bootstrap_replacement(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    state: BootstrapDistrictState, emit: Callable[[str], None], *,
    retirement_selected: bool = False,
) -> Point:
    """Finish and validate one submitted district without billing it again.

    ``retirement_selected`` is Laya's ``retire_starter`` choice; see
    ``_retire_standing_bootstrap_cells`` for who decides retirement.
    """
    if (
        state.replacement_origin is None
        or state.replacement_provider is None
        or state.transport_source is None
    ):
        raise _bootstrap_lifecycle_stuck(
            state.recipe,
            BootstrapLifecycleError(
                f"{state.recipe} submitted replacement lacks persisted geometry"
            ),
        )
    plan = _submitted_bootstrap_plan(state)
    normal_provider = refinery_interfaces(
        state.replacement_furnaces,
        origin_x=state.replacement_origin[0],
        origin_y=state.replacement_origin[1],
        variant="basic",
    ).provider
    mirrored_provider = refinery_interfaces(
        state.replacement_furnaces,
        origin_x=state.replacement_origin[0],
        origin_y=state.replacement_origin[1],
        variant="basic", vertical_mirror=True,
    ).provider
    if state.replacement_provider == normal_provider:
        vertical_mirror = False
    elif state.replacement_provider == mirrored_provider:
        vertical_mirror = True
    else:
        raise _bootstrap_lifecycle_stuck(
            state.recipe,
            BootstrapLifecycleError(
                f"{state.recipe} persisted provider {state.replacement_provider} "
                "matches neither approved refinery orientation"
            ),
        )
    belt_tiles = sum(
        1 for action in state.transport_actions
        if "transport-belt" in action.get("entity", "")
    )
    emit(
        f"BOOTSTRAP DISTRICT: reconciling submitted {state.recipe} replacement; "
        "checking construction, coverage, power, transport, and measured output"
    )
    if retirement_selected and state.lifecycle_state == "retiring":
        _retire_standing_bootstrap_cells(
            client, bridge, surface, force, state.recipe, state.ore,
            state.transport_source, emit, retirement_selected=True,
        )
        return state.replacement_provider
    if state.lifecycle_state in {"provisioning", "validating"}:
        if (
            _measured_bootstrap_replacement_output(client, surface, state.recipe, state) > 0
            and live_base.chest_contents(client, surface, state.replacement_provider).get(state.recipe, 0) > 0
        ):
            anchor = refinery_interfaces(
                state.replacement_furnaces, origin_x=state.replacement_origin[0],
                origin_y=state.replacement_origin[1], variant="basic",
                vertical_mirror=vertical_mirror,
            ).power_anchor
            _ensure_power_anchor_on_generated_network(
                client, bridge, surface, force, anchor, "first-output replacement", emit,
                refinery=state,
            )
            # Recover starter materials before waiting for the rest of this
            # blueprint. Retirement does not cancel its remaining ghosts/bill.
            _retire_standing_bootstrap_cells(
                client, bridge, surface, force, state.recipe, state.ore,
                state.transport_source, emit,
                retirement_selected=retirement_selected,
            )
            if retirement_selected:
                return state.replacement_provider
    _bring_modular_refinery_up(
        client, bridge, surface, force, state.recipe, plan,
        state.replacement_furnaces, state.replacement_origin, emit,
        feed_grace_seconds=transport_grace_seconds(_DEFAULT_BELT, belt_tiles),
        variant="basic", vertical_mirror=vertical_mirror,
        retirement_selected=retirement_selected,
    )
    if retirement_selected:
        current = _bootstrap_state(state.recipe)
        if current is not None and current.lifecycle_state in {"retiring", "released"}:
            return state.replacement_provider
    _retire_standing_bootstrap_cells(
        client, bridge, surface, force, state.recipe, state.ore,
        state.transport_source, emit, retirement_selected=retirement_selected,
    )
    return state.replacement_provider


def _restore_bootstrap_reservations() -> None:
    if _BOOTSTRAP_DISTRICT_LEDGER is None:
        return
    try:
        states = _BOOTSTRAP_DISTRICT_LEDGER.states()
    except (OSError, BootstrapLifecycleError) as error:
        wrapped = (
            error if isinstance(error, BootstrapLifecycleError)
            else BootstrapLifecycleError(str(error))
        )
        raise _bootstrap_lifecycle_stuck("persisted", wrapped) from error
    for state in states:
        tiles = state.reservations.get("refinery_growth", frozenset())
        if not tiles:
            continue
        minimum = (float(min(x for x, _ in tiles)), float(min(y for _, y in tiles)))
        maximum = (
            float(max(x for x, _ in tiles) + 1),
            float(max(y for _, y in tiles) + 1),
        )
        _REFINERY_SITE_RESERVATIONS[(state.surface, state.force, state.recipe)] = (
            minimum, maximum,
        )


def _stage_delivery_anchor(
    _name: str, origin: Point, area: tuple[Point, Point] | None,
) -> Point:
    if area is None:
        return origin
    minimum, _maximum = area
    return (minimum[0] - 3.0, minimum[1] - 3.0)


def _wait_for_logistic_service(
    client: RconClient, surface: str, force: str,
    chests: Sequence[Point], emit: Callable[[str], None],
) -> bool:
    """Poll until every chest joins a logistic network, bounded.

    Returns True once served (the wait was the remedy), False when the bound
    expired -- which the next diagnosis round will classify with evidence
    (a no_power roboport asks for roboport_power, not more waiting)."""
    effective_timeout = scaled_wait_seconds(_LOGISTIC_CHARGE_WAIT_SECONDS, fast_seconds=0.0)
    effective_poll = scaled_poll_seconds(3.0)
    deadline = time.monotonic() + effective_timeout
    while True:
        served = live_base.logistic_network_ids(client, surface, list(chests))
        if served and all(network is not None for network in served.values()):
            return True
        now = time.monotonic()
        if now >= deadline:
            break
        time.sleep(min(effective_poll, max(0.0, deadline - now)))
    emit(
        "    covering roboport still has not charged after "
        f"{_LOGISTIC_CHARGE_WAIT_SECONDS:.0f}s -- handing the fault back to "
        "diagnosis"
    )
    return False


def _wait_for_construction_network(
    client: RconClient, surface: str, force: str,
    area: tuple[Point, Point] | None, emit: Callable[[str], None],
) -> bool:
    """Wait once for a geometrically covering roboport to become usable."""
    if area is None:
        return False
    effective_timeout = scaled_wait_seconds(_LOGISTIC_CHARGE_WAIT_SECONDS, fast_seconds=0.0)
    if effective_timeout <= 0.0:
        emit(
            "    geometrically covering roboport has not finished ghosts yet "
            "-- returning immediately under fast execution"
        )
        return False
    initial = live_base.ghost_blockages(client, surface, force, area)
    initial_outside = sum(
        ghost.get("reason") == "out_of_construction_range" for ghost in initial
    )
    effective_poll = scaled_poll_seconds(3.0)
    deadline = time.monotonic() + effective_timeout
    while True:
        now = time.monotonic()
        if now >= deadline:
            break
        time.sleep(min(effective_poll, max(0.0, deadline - now)))
        current = live_base.ghost_blockages(client, surface, force, area)
        outside = sum(
            ghost.get("reason") == "out_of_construction_range" for ghost in current
        )
        if len(current) < len(initial) or outside < initial_outside:
            return True
    emit(
        "    geometrically covering roboport made no construction progress after "
        f"{_LOGISTIC_CHARGE_WAIT_SECONDS:.0f}s -- returning to diagnosis"
    )
    return False


#: Consecutive rounds one stage may wait on transferable stock before the
#: mall remakes the item. Force stock counts committed requester WIP that bots
#: may never release, so a ghost remedy that waits on transferable stock
#: forever starves behind a healthy-looking force total (copper refinery,
#: 2026-09-03: 12 belts in force, 0 transferable, 20 dead rounds). A few
#: rounds of patience cover bots mid-flight; then the wait becomes mall
#: demand through the same MaterialShortage path as a force-wide shortage.
_TRANSFERABLE_WAIT_ROUNDS = 3
_TRANSFERABLE_WAITS: dict[tuple[str, str, str, str], int] = {}

#: Consecutive stage-delivery attempts per stage item. A bare MATERIAL
#: DELIVERY line cannot tell "retried after restock" from "tried once while
#: empty and never again" (oil district, 2026-09-06: one moved-0 pumpjack
#: delivery, mall restocked to 1, no further attempt logged before the
#: 12-pass guard fired). Telemetry state only; reset per run.
_STAGE_DELIVERY_ATTEMPTS: dict[tuple[str, str, str, str], int] = {}

#: Mall items currently blocking placed-ghost construction. Only a submitted
#: replacement names what its waiting ghosts need -- bulk prep queues are
#: deliberately excluded, since marking a whole foundation bill binding flattens
#: every rating to 100 and the alphabetical tie-break then serves a stuck task
#: forever (2026-09-03: splitter starved everything behind it for 12 passes).
#: While named, the item outranks standing reserves at task selection and its
#: loan cell is shielded from preempt by non-blocking batches. Entries clear
#: once their demand leaves the queue; see _survey_pass.
_BLOCKING_MALL_ITEMS: set[str] = set()


def _mark_binding_demands(shortage: MaterialShortage) -> None:
    """Name foundation-blocked items so scheduling favors them."""
    _BLOCKING_MALL_ITEMS.update(shortage.required)


#: Per-item transferable history for drain-aware pops: when a loan keeps
#: advancing an item whose spendable stock never accumulates, a live consumer
#: is eating output as fast as it is made — holding the demand (and the cell)
#: forever is how the 12-pass guard tripped on 138/147 belts. Snapshotted in
#: _survey_pass; read by _drain_aware_pop_due.
_DRAIN_WATCH_LAST_TRANSFERABLE: dict[tuple[str, str, str], int] = {}
_DRAIN_WATCH_PREVIOUS_TRANSFERABLE: dict[tuple[str, str, str], int] = {}


def _emit_stage_delivery_telemetry(
    client: RconClient, surface: str, force: str, name: str, item: str,
    required: int, stock: Mapping[str, int], origin: Point,
    emit: Callable[[str], None],
) -> None:
    """One read-only diagnostic line per stage material-delivery attempt.

    Zero behavior change: every probe is guarded, nothing is submitted, and
    any failure emits a skip marker instead of raising. The attempt ordinal
    is the discriminator the 2026-09-06 oil terminal lacked: attempt 1 with
    net 0 followed by silence means the reconcile never re-ran, while a
    later attempt with net/transferable stocked and moved 0 means the
    transfer itself cannot complete. Net vs transferable vs ghost-network
    counts name where the stock sits, and the wait count shows the
    transferable-escalation state.
    """
    try:
        key = (surface, force, name, item)
        attempt = _STAGE_DELIVERY_ATTEMPTS.get(key, 0) + 1
        _STAGE_DELIVERY_ATTEMPTS[key] = attempt
    except Exception:
        attempt = -1
    try:
        net = int(stock.get(item, 0))
    except Exception:
        net = -1
    try:
        transferable = int(live_base.transferable_item_count(
            client, surface, force, item,
        ))
    except Exception:
        transferable = -1
    try:
        local = live_base.network_item_count(client, surface, force, origin, item)
        local_text = "none" if local is None else str(int(local))
    except Exception:
        local_text = "?"
    try:
        waits = int(_TRANSFERABLE_WAITS.get((surface, force, name, item), 0))
    except Exception:
        waits = -1
    try:
        emit(
            f"  STAGE DELIVERY TELEMETRY: {name} {item} attempt {attempt} "
            f"need {int(required)} "
            f"| net {net} transferable {transferable} local {local_text} "
            f"| waits {waits}"
        )
    except Exception as error:
        try:
            emit(f"  STAGE DELIVERY TELEMETRY skipped: {error}")
        except Exception:
            pass


def _apply_remedy(
    client: RconClient, bridge: GameBridge, surface: str, force: str, name: str,
    remedy: str, description: str, origin: Point, substation_position: Point,
    machine_positions: list[Point], logistic_chest_positions: Sequence[Point],
    area: tuple[Point, Point] | None, emit: Callable[[str], None],
    *, reserved_tiles: set[tuple[int, int]] | None = None,
) -> bool:
    """Apply the one remedy a diagnosis asked for; report whether it acted.

    A no-op is not a failure. A roboport that was only just connected still
    has to charge before it serves a logistic area, so the honest answer is
    'nothing to do yet' -- the caller waits it out rather than giving up.
    """
    def extend_power_for_stage(position: Point) -> bool:
        if reserved_tiles is None:
            return bool(extend_power(
                client, bridge, surface, force, position, emit,
            ))
        return bool(extend_power(
            client, bridge, surface, force, position, emit,
            reserved_tiles=reserved_tiles,
        ))

    if remedy == "coverage":
        # The stage origin is only an anchor. A long output belt can extend
        # beyond it while the anchor itself remains covered, which used to
        # make every coverage retry a no-op. Follow the exact stranded ghost
        # reported by the diagnosis when one is available.
        coverage_target = origin
        if area is not None:
            for ghost in live_base.ghost_blockages(client, surface, force, area):
                if ghost.get("reason") == "out_of_construction_range":
                    coverage_target = tuple(ghost["position"])
                    break
        acted = extend_roboport_coverage(
            client, bridge, surface, force, coverage_target, emit,
            reserved_tiles=reserved_tiles,
        )
    elif remedy == "coverage_charge_wait":
        emit(
            "    construction coverage is already present geometrically -- "
            "waiting for the covering roboport/network instead of placing another"
        )
        acted = _wait_for_construction_network(
            client, surface, force, area, emit,
        )
    elif remedy == "logistic_coverage":
        # Unlike a power gap, this one CAN clear without the remedy doing
        # anything: a roboport that was just connected still has to charge
        # its buffer before it serves a logistic area, and until it does the
        # chests inside its range read as belonging to no network. So a
        # no-op here is reported and waited out rather than treated as
        # fatal -- but it is no longer silent, and a run where every single
        # round was a no-op now says so instead of timing out anonymously.
        coverage_kwargs = (
            {"reserved_tiles": reserved_tiles}
            if reserved_tiles is not None else {}
        )
        acted = ensure_logistic_coverage(
            client, bridge, surface, force, logistic_chest_positions, emit,
            **coverage_kwargs,
        )
        if not acted:
            emit(
                "    coverage is already geometrically sufficient -- waiting for "
                "the covering roboport to finish powering up"
            )
            # Waiting IS the remedy here, but only if it is a real wait: the
            # charge takes tens of seconds, and rounds that re-check instantly
            # are six ways of doing nothing.
            acted = _wait_for_logistic_service(
                client, surface, force, list(logistic_chest_positions), emit,
            )
    elif remedy == "roboport_power" or remedy.startswith("roboport_power_at:"):
        if remedy.startswith("roboport_power_at:"):
            _, x, y = remedy.split(":", 2)
            nearest = (float(x), float(y))
        else:
            nearest = live_base.nearest_roboport(client, surface, force, origin)
        if nearest is not None and not extend_power_for_stage(nearest):
            raise StuckError(
                f"{name}: {description}, but no power bridge can be built from the "
                f"roboport at {nearest} -- either no pole stands there or the whole "
                "surface is already one network, so retrying cannot change anything"
            )
        acted = nearest is not None
    elif remedy == "stage_power":
        # A generated anchor is usable even when machines lie beyond its
        # supply area. Verify each consumer after connecting that anchor.
        acted = extend_power_for_stage(substation_position)
        # A scaffold can already be on the source network while one or
        # more machines sit outside its supply area (for example, the
        # second row of a two-row mine). In that shape the substation has
        # no *other* powered network to bridge from, but the stranded
        # machines still need individual hookup poles.
        statuses = live_base.entity_statuses(
            client, surface, machine_positions,
        )
        stranded = [
            position for position in machine_positions
            if statuses.get(tuple(position)) == "no_power"
        ]
        for position in stranded:
            acted |= extend_power_for_stage(position)
        if not acted:
            raise StuckError(
                f"{name}: {description}, but no power bridge can be built from "
                f"{substation_position} -- either no pole stands there (check the "
                "planned vs. built substation position) or the whole surface is "
                "already one network, so retrying cannot change anything"
            )
    elif remedy == "entity_power":
        stranded = live_base.unpowered_entities(client, surface, area)
        if not stranded:
            acted = False
        else:
            # Each stranded entity is wired individually: they are stranded
            # precisely because no single pole position covers them all.
            acted = False
            for position in stranded:
                acted |= extend_power_for_stage(position)
            if not acted:
                raise StuckError(
                    f"{name}: {description}, but none of {stranded} can be reached "
                    "by a pole chain from any generating network"
                )
    elif remedy.startswith("materials:"):
        _, item, required_text = remedy.split(":", 2)
        required = int(required_text)
        stock = live_base.available_items(client, surface, force)
        _emit_stage_delivery_telemetry(
            client, surface, force, name, item, required, stock,
            origin, emit,
        )
        if stock.get(item, 0) < required:
            raise MaterialShortage(name, {item: required}, stock)
        # Distinguish two zero-network situations. Reservations by other
        # ghosts clear on their own; a DISCONNECTED network never receives
        # anything no matter how long we wait -- logistic bots cannot cross a
        # network gap (live run 17 waited out 28 belts forever). Relocate the
        # stock into this stage's own provider chest.
        try:
            local_count = live_base.network_item_count(
                client, surface, force, origin, item,
            )
        except Exception:  # survey hiccup: reservations may still clear alone
            local_count = None
        if local_count is not None and local_count < required:
            transferable = live_base.transferable_item_count(
                client, surface, force, item,
            )
            if transferable < required:
                wait_key = (surface, force, name, item)
                waits = _TRANSFERABLE_WAITS.get(wait_key, 0) + 1
                _TRANSFERABLE_WAITS[wait_key] = waits
                if waits >= _TRANSFERABLE_WAIT_ROUNDS:
                    _TRANSFERABLE_WAITS.pop(wait_key, None)
                    raise MaterialShortage(name, {item: required}, stock)
                emit(
                    f"    {item} exists in force stock ({stock[item]}) but only "
                    f"{transferable} is in transferable provider/storage stock; "
                    "waiting instead of placing an empty stage chest"
                )
                return False
            _TRANSFERABLE_WAITS.pop((surface, force, name, item), None)
            key = (surface, force, name, origin)
            delivery_anchor = _stage_delivery_anchor(name, origin, area)
            config = active_session_config()
            if hasattr(client, "command") and getattr(bridge, "operation_invocations", None) is not None:
                delivery = funded_stage_delivery_provider(
                    client, bridge, surface, force, name, origin, delivery_anchor, emit,
                    yield_while_pending=bool(config and config.stage_delivery_yield),
                )
                if delivery is None:
                    return False
            else:
                delivery = _STAGE_DELIVERY_PROVIDERS.get(key)
                if delivery is None:
                    delivery = live_base.nearest_container(
                        client, surface, force, delivery_anchor,
                        names=("passive-provider-chest",), max_distance=8.0,
                    )
                if delivery is None:
                    spots = live_base.chained_clear_spots(
                        client, surface, [("passive-provider-chest", 1)], delivery_anchor,
                    )
                    if not spots:
                        return False
                    delivery = native_construction_position(*spots[0])
                    plan = {"surface": surface, "force": force, "phases": [{
                        "name": f"deliver_{item}", "actions": [
                            {"action_type": "place_entity", "entity": "passive-provider-chest",
                             "position": {"x": delivery[0], "y": delivery[1]}},
                        ],
                    }]}
                    _submit(client, bridge, surface, plan, f"deliver_{item}", emit)
                _STAGE_DELIVERY_PROVIDERS[key] = delivery
            # The provider must be in the stage's actual logistic network.
            # Construction coverage alone only lets bots place the chest; it
            # does not let them take items from it. Reusing this one provider
            # prevents each diagnostic pass from building another chest.
            ensure_logistic_coverage(
                client, bridge, surface, force, [delivery], emit,
            )
            if hasattr(client, "command"):
                networks = live_base.logistic_networks_covering(client, surface, force, [origin, delivery])
                if networks[0] is None or networks[0] != networks[1]:
                    emit(f"  MATERIAL DELIVERY WAIT: stage/provider networks {networks}; stock cannot feed this stage")
                    return False
            moved = live_base.transfer_stock(
                client, surface, item,
                max(required * 8, 16), delivery,
            )
            emit(
                f"  MATERIAL DELIVERY: moved {moved} {item} from base stock "
                f"into the existing stage provider at {delivery}"
            )
            return moved > 0
        # ``available_items`` sees the whole force, while the ghost probe sees
        # only the target logistic network. A zero network count with stock in
        # the base is often temporary: other construction ghosts have reserved
        # the items and the count returns as those jobs finish. Treating that
        # moment as a broken provider stopped the science stage even though the
        # belt reserve was healthy and the network was already connected.
        emit(
            f"    {item} exists in base stock ({stock[item]}) but is temporarily "
            "unavailable to this construction network; waiting for reservations "
            "or provider delivery to clear"
        )
        return True
    else:
        raise StuckError(f"{name}: {description} -- no automatic remedy")
    return bool(acted)


def _rebuild_stale_ghost(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    area: tuple[Point, Point], emit: Callable[[str], None],
) -> bool:
    """Remove and re-submit the one ghost diagnosis cannot explain.

    Rare but real (live run 13): a single pending ghost with a healthy
    network, robots, materials and clear ground sat unbuilt for 40+ minutes.
    Removing OUR OWN ghost and re-placing it through the executor re-runs
    placement and its explicit wiring pass -- cheaper than a stage timeout
    and it either builds or produces a fresh, diagnosable failure."""
    ghosts = live_base.ghost_blockages(client, surface, force, area)
    if not ghosts:
        return False
    actions: list[dict] = []
    removed = 0
    for ghost in ghosts:
        position = tuple(ghost["position"])  # type: ignore[arg-type]
        entity = str(ghost.get("entity", ""))
        removal = live_base.remove_ghost_at(
            client, surface, force, entity, position,
        )
        if not removal.cleared:
            raise StuckError(
                f"exact stale ghost removal did not clear {entity}@{position}",
                code="stale_ghost_removal_failed", classification="bug",
                state="failed",
                details={
                    "entity": entity,
                    "position": list(position),
                    "reason": str(ghost.get("reason", "unknown")),
                    "found": removal.found,
                    "cleared": removal.cleared,
                },
            )
        if not removal.found:
            continue
        removed += 1
        actions.append(
            {"action_type": "place_ghost", "entity": entity,
             "position": {"x": position[0], "y": position[1]}},
        )
    if not actions:
        emit(
            "  STALE GHOST: target resolved before exact removal; no "
            "replacement ghost required"
        )
        return True
    plan = {"phases": [{"name": "rebuild_stale_ghost", "actions": actions}]}
    plan["surface"], plan["force"] = surface, force
    report = _submit(
        client, bridge, surface, plan, "rebuild_stale_ghost", emit,
    )
    placed = int(report.get("succeeded_placements", 0))
    if placed != removed:
        remaining_ghosts = live_base.ghost_blockages(
            client, surface, force, area,
        )
        if not remaining_ghosts:
            emit(
                "  STALE GHOST: target resolved before its replacement was "
                "submitted; no rebuilt ghost claimed"
            )
            return True
        ghost_details = [
            {
                "entity": str(ghost.get("entity", "")),
                "position": list(ghost["position"]),
                "reason": str(ghost.get("reason", "unknown")),
            }
            for ghost in remaining_ghosts
        ]
        raise StuckError(
            f"stale ghost rebuild placed {placed}/{removed} replacement "
            f"ghost(s): {ghost_details}",
            code="stale_ghost_rebuild_failed", classification="bug",
            state="failed",
            details={
                "ghosts": ghost_details,
                "attempted_placements": int(
                    report.get("attempted_placements", 0)
                ),
                "succeeded_placements": placed,
                "already_present_placements": int(
                    report.get("already_present_placements", 0)
                ),
                "failed_placements": int(report.get("failed_placements", 0)),
                "placement_failures": report.get("placement_failures", []),
            },
        )
    emit(
        f"  STALE GHOST: rebuilt {removed} unbuilt ghost(s) despite healthy "
        "network evidence"
    )
    return True


def bring_stage_up(
    client: RconClient, bridge: GameBridge, surface: str, force: str, name: str,
    origin: Point, area: tuple[Point, Point], substation_position: Point,
    machine_positions: list[Point], emit: Callable[[str], None],
    *, rounds: int = _BLOCKAGE_ROUNDS, interval: float = _BLOCKAGE_INTERVAL,
    logistic_chest_positions: Sequence[Point] = (),
    on_observation: Callable[[], None] | None = None,
    reserved_tiles: set[tuple[int, int]] | None = None,
) -> None:
    """Work a stage until it is physically alive, like an open ticket.

    Each round: give the bots a bounded window, and if the build has not
    finished, diagnose WHY and apply the matching remedy, then re-check. The
    previous design waited out one long timeout, attempted a single fix and
    gave up -- so an issue needing two fixes (extend coverage, THEN power the
    roboport that extended it) could never resolve itself.
    """
    # Both coverages are knowable from geometry alone, so fix them before
    # waiting on bots -- and logistic coverage BEFORE the chests are even built,
    # so they join a network the moment they exist rather than after a stage has
    # visibly starved.
    extend_roboport_coverage(
        client, bridge, surface, force, origin, emit,
        reserved_tiles=reserved_tiles,
    )
    ensure_logistic_coverage(
        client, bridge, surface, force, logistic_chest_positions, emit,
        reserved_tiles=reserved_tiles,
    )
    description, remedy, acted_ever = "no blockage recorded", "none", False
    extensions = 0
    rebuilt_stale = False
    total_rounds = rounds
    attempt = 0
    local_baseline: int | None = None
    while True:
        if attempt >= total_rounds:
            # A blueprint the bots are VISIBLY filling does not deserve a
            # timeout: production falls while a stage is half-built, so
            # patience here is progress elsewhere too. Progress is judged on
            # THIS STAGE'S pending ghosts, not the whole surface: live run 30
            # (2026-08-22) built an oil pipeline whose pipes sat ~250 tiles
            # away, so every placement flew a cross-base round trip and the
            # area count fell 15 -> 10 across two extensions -- real, slow,
            # converging work that a single-extension limit killed anyway.
            # Extensions repeat while the local count keeps falling, capped so
            # a genuinely stalled stage still surfaces.
            if (
                local_baseline is not None and remaining is not None
                and remaining < local_baseline and extensions < 4
            ):
                extensions += 1
                emit(
                    f"  [{name}] bots are visibly winning ({local_baseline} -> "
                    f"{remaining} pending ghost(s)) -- extending remediation "
                    f"({extensions}/4)"
                )
                local_baseline = remaining
                total_rounds += rounds
                consume_remediation(f"{name}#extension{extensions}")
                continue
            # A LONE unresolved ghost with no named cause is the stale-ghost
            # signature: rebuild it once before giving up on the whole stage.
            if (
                not rebuilt_stale
                and remaining == 1
                and issue is None
            ):
                rebuilt_stale = True
                if _rebuild_stale_ghost(
                    client, bridge, surface, force, area, emit,
                ):
                    total_rounds += rounds
                    consume_remediation(f"{name}#stale_ghost")
                    continue
            break
        attempt += 1
        consume_remediation(f"{name}#round{attempt}")
        remaining = _wait_for_ghosts(
            client, surface, force, area, timeout_seconds=interval,
        )
        if on_observation is not None:
            on_observation()
        if local_baseline is None:
            local_baseline = remaining
        issue = _diagnose_blockage(
            client, surface, force, origin, substation_position, machine_positions,
            logistic_chest_positions, area,
        )
        consume_diagnosis(f"{name}#round{attempt}")
        if remaining == 0 and issue is None:
            if attempt > 1:
                emit(f"  [{name}] RESOLVED after {attempt} round(s)")
            return
        if issue is None:
            emit(f"  [{name} #{attempt}/{total_rounds}] {remaining} ghost(s) left, no blockage "
                 "found -- bots still working")
            continue
        description, remedy = issue
        emit(f"  [{name} #{attempt}/{total_rounds}] OPEN: {description} -> remedy: {remedy}")
        remedy_args = (
            client, bridge, surface, force, name, remedy, description, origin,
            substation_position, machine_positions, logistic_chest_positions,
            area, emit,
        )
        if reserved_tiles is None:
            acted = _apply_remedy(*remedy_args)
        else:
            acted = _apply_remedy(
                *remedy_args, reserved_tiles=reserved_tiles,
            )
        acted_ever |= bool(acted)
    if rebuilt_stale and remaining:
        pending = live_base.ghost_blockages(client, surface, force, area)
        if pending:
            ghost_details = []
            for ghost in pending:
                detail = {
                    "entity": str(ghost.get("entity", "")),
                    "position": list(ghost["position"]),
                    "reason": str(ghost.get("reason", "unknown")),
                }
                for key in (
                    "network_id", "construction_robots",
                    "available_construction_robots", "item", "required",
                    "network_item_count",
                ):
                    if key in ghost:
                        detail[key] = ghost[key]
                ghost_details.append(detail)
            raise StuckError(
                f"{name}: {remaining} ghost(s) remained after an exact "
                f"remove-and-resubmit cycle: {ghost_details}",
                code="stale_ghost_construction_failed", classification="bug",
                state="constructing",
                details={
                    "ghosts": ghost_details,
                    "remaining": remaining,
                    "rounds": total_rounds,
                    "seconds": total_rounds * interval,
                },
            )
    progress = (
        f", area ghosts {local_baseline} -> {remaining}"
        if local_baseline is not None else ""
    )
    if not acted_ever:
        raise StuckError(
            f"{name}: {description}{progress}, and no remediation round could act "
            f"across {total_rounds} rounds ({total_rounds * interval:.0f}s) -- "
            f"the remedy '{remedy}' cannot address this fault"
        )
    raise StuckError(
        f"{name} still blocked after {total_rounds} rounds "
        f"({total_rounds * interval:.0f}s of remediation attempts); "
        f"last issue: {description}{progress}"
    )


def _place_new_mine(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    extraction, emit: Callable[[str], None], *,
    allow_unfunded_ghosts: bool = False,
) -> None:
    """Submit a freshly planned mine and work it up to running."""
    if extraction.mine_origin is None:
        raise StuckError("new extraction plan has no mine origin")
    ox, oy = extraction.mine_origin
    plan = strip_local_power(extraction.build_plan, remove_substations=False)
    _publish_output_chest(plan)
    if hasattr(client, "command"):
        _relocate_roboports_blocking_mine_plan(
            client, bridge, surface, force, plan, emit,
        )
        belt_rows: dict[float, list[float]] = {}
        for phase in plan["phases"]:
            for action in phase["actions"]:
                if action.get("entity", "").endswith("transport-belt"):
                    position = action["position"]
                    belt_rows.setdefault(position["y"], []).append(position["x"])
        # Relocate along contiguous runs only: a second collector's link can
        # cross a row twice, and spanning the gap would move unrelated poles.
        for belt_y, belt_xs in sorted(belt_rows.items()):
            runs: list[list[float]] = []
            for x in sorted(belt_xs):
                if runs and x - runs[-1][-1] <= 1:
                    runs[-1].append(x)
                else:
                    runs.append([x])
            for run in runs:
                relocate_blocking_poles(
                    client, bridge, surface, force,
                    (run[0], belt_y), (run[-1], belt_y), emit,
                )
    machine_positions = [
        (action["position"]["x"], action["position"]["y"])
        for phase in plan["phases"] for action in phase["actions"]
        if action["entity"] == "electric-mining-drill"
    ]
    power_positions = [
        (action["position"]["x"], action["position"]["y"])
        for phase in plan["phases"] for action in phase["actions"]
        if action["entity"] in {"substation", "medium-electric-pole"}
    ]
    if not power_positions:
        raise StuckError(f"mining plan for {extraction.ore} has no power anchor")
    substation_position = power_positions[0]
    plan["surface"], plan["force"] = surface, force
    _submit(
        client, bridge, surface, plan, f"mining_{extraction.ore}", emit,
        stage_coverage=lambda: _ensure_plan_construction_coverage(
            client, bridge, surface, force, plan, emit,
        ),
        allow_unfunded_ghosts=allow_unfunded_ghosts,
    )
    if allow_unfunded_ghosts:
        # The substation is an ordinary funded ghost. Do not defer its
        # connection once bots revive it: otherwise the drills finish later on
        # an isolated grid and the first recovery pass has to rebuild their
        # construction supply around them.
        _ensure_power_anchor_on_generated_network(
            client, bridge, surface, force, substation_position,
            f"{extraction.ore} mine", emit,
            reserved_tiles=planned_footprint_tiles(plan),
        )
        emit(
            f"  BLUEPRINT EARMARK: {extraction.ore} mine is placed as ghosts; "
            "construction continues while the mall fills the bill"
        )
        return
    stage_xs = [x for x, _y in machine_positions] + [extraction.ore_output[0]]
    stage_ys = [y for _x, y in machine_positions] + [extraction.ore_output[1]]
    area = (
        (min(stage_xs) - 15, min(stage_ys) - 15),
        (max(stage_xs) + 15, max(stage_ys) + 15),
    )
    bring_stage_up(
        client, bridge, surface, force, f"mining stage for {extraction.ore}",
        (ox, oy), area, substation_position, machine_positions, emit,
        logistic_chest_positions=_logistic_chest_positions(plan),
    )
    _ensure_power_anchor_on_generated_network(
        client, bridge, surface, force, substation_position,
        f"{extraction.ore} mine", emit,
        reserved_tiles=planned_footprint_tiles(plan),
    )
    stuck = _diagnose_machines(
        client, surface, machine_positions, emit, bridge=bridge, force=force,
    )
    if stuck:
        raise StuckError(
            f"mining stage for {extraction.ore} built but not healthy: {stuck}"
        )


def _reuse_expansion_row(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    extraction, emit: Callable[[str], None],
) -> None:
    """Work up a reserved row whose drills are already on the ground."""
    machines = list(extraction.expansion_positions)
    first_x = min(x for x, _ in machines)
    row_y = machines[0][1]
    origin = (first_x - 1.5, row_y + 1.5)
    area = ((first_x - 15, row_y - 15), (extraction.ore_output[0] + 15, row_y + 15))
    substation_position = mine_substation_positions(
        sorted({x for x, _y in machines}), extraction.shared_belt_y,
    )[0]
    emit(f"reusing completed adjacent {extraction.ore} expansion row")
    bring_stage_up(
        client, bridge, surface, force, f"expanded mine for {extraction.ore}",
        origin, area, substation_position, machines, emit,
    )


def _service_legacy_mine(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    extraction, ore_output: Point, emit: Callable[[str], None], *,
    allow_unfunded_ghosts: bool = False,
) -> None:
    """Service a mine built before side taps, upgrading its terminal chest."""
    direct_belt = False
    if hasattr(client, "command"):
        existing_output = live_base.entity_at(
            client, surface, extraction.ore_output,
        )
        direct_belt = existing_output and (
            existing_output.get("type") == "transport-belt"
            or existing_output.get("ghost_name", "").endswith("transport-belt")
        )
    if extraction.shared_belt_y == extraction.ore_output[1] and not direct_belt:
        emit(
            f"upgrading legacy {extraction.ore} terminal chest at "
            f"{extraction.ore_output} to a side tap"
        )
        tap_plan, ore_output = legacy_output_tap_plan(
            extraction.ore_output, extraction.expansion_step,
            belt_type=_DEFAULT_BELT, inserter_type="inserter",
        )
        tap_plan["surface"], tap_plan["force"] = surface, force
        _submit(
            client, bridge, surface, tap_plan,
            f"mine_output_tap_{extraction.ore}", emit,
        )
    emit(f"reusing existing {extraction.ore} mine at {ore_output}")
    origin, area, substation_position, machines = existing_mine_service_geometry(
        extraction.ore_output, extraction.row_drill_count or extraction.drill_count,
        extraction.expansion_step, shared_belt_y=extraction.shared_belt_y,
        first_column_x=getattr(extraction, "first_column_x", None),
    )
    if allow_unfunded_ghosts and direct_belt:
        # An additive retry must reach the refinery submission even while
        # the existing collector's drills are still ghosts. Validation and
        # starter retirement remain gated on the complete district later.
        _ensure_power_anchor_on_generated_network(
            client, bridge, surface, force, substation_position,
            f"{extraction.ore} mine", emit,
        )
        emit(
            "  BLUEPRINT EARMARK: existing direct mine construction continues; "
            "releasing refinery"
        )
        return
    bring_stage_up(
        client, bridge, surface, force, f"existing mine for {extraction.ore}",
        origin, area, substation_position, machines, emit,
        # A direct belt is the mine's transport endpoint, not a logistic
        # chest. Passing its tile to the logistic-network probe makes the
        # belt's naturally absent `logistic_network` look like a stranded
        # chest and blocks the refinery behind a false coverage fault.
        logistic_chest_positions=[] if direct_belt else [ore_output],
    )


def _submit_mining_plan(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    extraction, ore_output: Point, emit: Callable[[str], None], *,
    allow_unfunded_ghosts: bool = False,
) -> None:
    """Place a freshly planned mine and work it up, or service an existing one."""
    submitted_new_capacity = bool(
        extraction.build_plan is not None or extraction.expansion_positions
    )
    if extraction.build_plan is not None:
        _place_new_mine(
            client, bridge, surface, force, extraction, emit,
            allow_unfunded_ghosts=allow_unfunded_ghosts,
        )
    elif extraction.expansion_positions:
        _reuse_expansion_row(client, bridge, surface, force, extraction, emit)
    else:
        _service_legacy_mine(
            client, bridge, surface, force, extraction, ore_output, emit,
            allow_unfunded_ghosts=allow_unfunded_ghosts,
        )
    if submitted_new_capacity:
        resource_patches.invalidate_patch_cache(
            client, surface, extraction.ore,
        )
        stage_extraction.invalidate_new_mine_cache(
            client, surface, extraction.ore,
        )


def _repair_unpowered_existing_mine(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    extraction, ore_output: Point, recipe: str,
    emit: Callable[[str], None],
) -> bool:
    """Repair a standing mine before treating low furnace feed as capacity demand."""
    if (
        getattr(extraction, "build_plan", None) is not None
        or getattr(extraction, "expansion_positions", ())
    ):
        return False
    _origin, _area, _power, machines = existing_mine_service_geometry(
        extraction.ore_output,
        getattr(extraction, "row_drill_count", 0) or extraction.drill_count,
        getattr(extraction, "expansion_step", -1),
        shared_belt_y=getattr(
            extraction, "shared_belt_y", extraction.ore_output[1],
        ),
        first_column_x=getattr(extraction, "first_column_x", None),
    )
    statuses = live_base.entity_statuses(client, surface, machines)
    unpowered = [
        position for position in machines
        if statuses.get(tuple(position)) == "no_power"
    ]
    if not unpowered:
        return False
    emit(
        f"  MINE POWER REPAIR: {len(unpowered)} {extraction.ore} drill(s) "
        f"are unpowered; repairing the existing mine before expanding {recipe}"
    )
    _submit_mining_plan(
        client, bridge, surface, force, extraction, ore_output, emit,
    )
    return True




def _tile_bounds(tiles: set[tuple[int, int]]) -> tuple[Point, Point]:
    """Return the smallest RCON survey box that contains the given tiles."""
    xs, ys = zip(*tiles)
    return (float(min(xs)), float(min(ys))), (float(max(xs) + 1), float(max(ys) + 1))


def _planned_entity_positions(*plans: dict) -> set[tuple[str, float, float]]:
    """(entity, centre) identity of every entity a plan places.

    Collision surveys report live bounding boxes, which can cover tiles the
    declared footprint constants never claim -- so ownership is decided by
    matching the occupant's exact planned centre, never by tile arithmetic."""
    return {
        (action["entity"], action["position"]["x"], action["position"]["y"])
        for plan in plans
        for phase in plan.get("phases", [])
        for action in phase.get("actions", [])
        if "entity" in action and "position" in action
    }


def _acknowledged_refinery_growth(bridge, surface, force, recipe, delta):
    from orchestrator.operation_invocations import acknowledged_layout
    from planners.plan_validation import actions

    journal = getattr(bridge, "operation_invocations", None)
    if journal is None:
        return ()
    phase_name = f"prepare_refinery_growth_{recipe}"
    placements = [a for a in actions(delta) if a["action_type"] == "place_ghost"]
    return sorted({
        (a["entity"], a["position"]["x"], a["position"]["y"])
        for entry in journal.returned_plans(phase_prefixes=(phase_name,))
        if (entry["plan"].get("surface"), entry["plan"].get("force")) == (surface, force)
        and acknowledged_layout(entry["report"])
        for phase in entry["plan"]["phases"] if phase["name"] == phase_name
        for a in phase["actions"] if a in placements
    })


def _plate_expansion_foundation(
    client: RconClient, surface: str, force: str, recipe: str,
    smelter_delta: dict,
    *, allowed_tiles: set[tuple[int, int]] | None = None,
    own_action_positions: set[tuple[str, float, float]] | None = None,
    bridge: GameBridge | None = None,
    emit: Callable[[str], None] = lambda _message: None,
) -> dict | None:
    """Survey a refinery extension before mining and stage needed landfill."""
    if not hasattr(client, "command"):
        return None
    footprint = planned_footprint_tiles(smelter_delta)
    if not footprint:
        return None
    minimum, maximum = _tile_bounds(footprint)
    ghosts = _acknowledged_refinery_growth(bridge, surface, force, recipe, smelter_delta)
    owners = live_base.occupied_tile_owner_records(
        client, surface, minimum, maximum,
        **({"acknowledged_ghosts": ghosts, "ghost_force": force} if ghosts else {}),
    )
    expected = set(own_action_positions or ())
    expected.update(
        (a["entity"], a["position"]["x"], a["position"]["y"])
        for phase in smelter_delta["phases"] for a in phase["actions"]
        if a.get("action_type") == "remove_entity"
    )
    interface = allowed_tiles or set()
    blockers: dict[tuple[str, float, float], tuple[int, int]] = {}
    relocate_roboports: set[Point] = set()
    collision = set()
    for tile, owner in sorted(owners):
        if tile not in footprint or owner in expected:
            continue
        name, x, y = owner
        if tile in interface and name in BELT_TIERS and (x, y) == (tile[0] + 0.5, tile[1] + 0.5):
            continue
        if name == "roboport":
            relocate_roboports.add((x, y))
        else:
            collision.add(tile)
            blockers.setdefault(owner, tile)
    if collision:
        collision_tiles = sorted(collision)[:3]
        # Name what is in the way: the tile list alone cannot say whether the
        # next blocker is a pole, a belt or another district's machine.
        named = [f"{name}@({x}, {y})" for name, x, y in list(blockers)[:3]]
        raise StuckError(
            f"{recipe} refinery extension intersects real infrastructure at "
            f"{collision_tiles} ({', '.join(named)}); refusing to expand its mine ahead of that conflict",
            code="managed_extension_infrastructure_conflict",
            details={"first_validator_refusal": "occupied_infrastructure",
                     "collision_tiles": [list(tile) for tile in collision_tiles],
                     "blockers": [{"entity": name, "position": [x, y], "tile": list(tile)}
                                  for (name, x, y), tile in blockers.items()]},
        )
    water = sorted(footprint & live_base.water_tiles(client, surface, minimum, maximum))
    if not water and not relocate_roboports:
        return None
    phases = [{
        "name": f"{recipe}_smelter_landfill_foundation",
        "actions": [
            {"action_type": "place_tile_ghost", "tile": "landfill",
             "position": {"x": x, "y": y}}
            for x, y in water
        ],
    }] if water else []
    return {
        "phases": phases,
        "relocate_roboports": sorted(relocate_roboports),
        "reserved_tiles": sorted(footprint),
    }


def _relocate_roboport_for_expansion(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    old: Point, reserved_tiles: set[tuple[int, int]], emit: Callable[[str], None],
) -> None:
    """Move one obstructing service port while preserving all of its links."""
    from orchestrator.research_operations import refinery_lab_reservation_tiles

    from orchestrator import roboport_transfer

    reserved_tiles = set(reserved_tiles) | refinery_lab_reservation_tiles(surface, force)
    config = active_session_config()
    source, phase, committed = None, "relocate_smelter_roboport", None
    if config and config.roboport_transfer:
        source, phase, committed = roboport_transfer.resume(client, bridge, surface, force, old)
    ports = [position for position in live_base.roboport_positions(
        client, surface, force,
    ) if position != old]
    neighbors = [
        position for position in ports
        if math.dist(position, old) <= _ROBOPORT_LINK_DISTANCE
    ]
    if not neighbors:
        raise StuckError(
            f"roboport at {old} blocks refinery growth but has no alternate "
            "network neighbor; refusing to strand its logistic network"
        )
    candidates = sorted(
        {
            (old[0] + dx, old[1] + dy)
            for dx in range(-20, 21) for dy in range(-20, 21)
            if dx or dy
        },
        key=lambda point: (math.dist(point, old), point),
    )
    replacement = committed or next((
        point for point in candidates
        if all(math.dist(point, neighbor) <= _ROBOPORT_LINK_DISTANCE
               for neighbor in neighbors)
        and not (footprint_tile_indices(point, 4) & reserved_tiles)
        and live_base.area_clear(
            client, surface,
            (point[0] - 2, point[1] - 2), (point[0] + 2, point[1] + 2),
        )
    ), None)
    if replacement is None:
        raise StuckError(
            f"roboport at {old} blocks refinery growth and no connected clear "
            "replacement site exists within 20 tiles"
        )
    emit(
        f"SMELTER SERVICE RELOCATION: moving roboport at {old} to {replacement} "
        "before expanding the furnace line"
    )
    place = {"surface": surface, "force": force, "phases": [{
        "name": phase,
        "actions": [{"action_type": "place_entity", "entity": "roboport",
                     "position": {"x": replacement[0], "y": replacement[1]}}],
    }]}
    if committed is None:
        _submit(client, bridge, surface, place, phase, emit)
    elif committed not in ports or footprint_tile_indices(committed, 4) & reserved_tiles:
        roboport_transfer.wait("unobstructed installed replacement")
    if not extend_power(client, bridge, surface, force, replacement, emit):
        status = live_base.entity_status_name(client, surface, replacement)
        if status in {"no_power", "low_power"}:
            raise StuckError(f"replacement roboport at {replacement} cannot be powered")
    if source is not None:
        return roboport_transfer.retire(client, bridge, old, source, replacement, emit)
    remove = {"surface": surface, "force": force, "phases": [{
        "name": "retire_obstructing_roboport",
        "actions": [{"action_type": "remove_entity", "entity": "roboport",
                     "position": {"x": old[0], "y": old[1]}}],
    }]}
    _submit(client, bridge, surface, remove, "retire_obstructing_roboport", emit)


def _relocate_roboports_blocking_mine_plan(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    plan: dict, emit: Callable[[str], None],
) -> None:
    """Move owned service ports out of the *current* mine expansion footprint.

    The future corridor remains reserved for later power placement, but a port
    moves only when the next six-drill module actually needs its tile.
    """
    active_tiles = planned_footprint_tiles(plan)
    if not active_tiles:
        return
    reserved = active_tiles | {
        tuple(tile) for tile in plan.get("reserved_tiles", [])
        if isinstance(tile, (list, tuple)) and len(tile) == 2
    }
    minimum, maximum = _tile_bounds(active_tiles)
    owners = live_base.occupied_tile_owners(client, surface, minimum, maximum)
    ports = sorted({
        (owner[1], owner[2]) for tile, owner in owners.items()
        if tile in active_tiles and owner[0] == "roboport"
    })
    for port in ports:
        _relocate_roboport_for_expansion(
            client, bridge, surface, force, port, reserved, emit,
        )


def _place_plate_expansion_foundation(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    recipe: str, foundation: dict, emit: Callable[[str], None],
) -> None:
    """Build solid ground before a plate-refinery ghost is submitted there."""
    reserved = {tuple(tile) for tile in foundation.get("reserved_tiles", [])}
    for position in foundation.get("relocate_roboports", []):
        _relocate_roboport_for_expansion(
            client, bridge, surface, force, tuple(position), reserved, emit,
        )
    if not foundation.get("phases"):
        return
    foundation["surface"], foundation["force"] = surface, force
    tiles = [
        action["position"] for phase in foundation["phases"]
        for action in phase["actions"]
    ]
    emit(f"SMELTER FOUNDATION: placing landfill on {len(tiles)} water tile(s) before {recipe}")
    _submit(
        client, bridge, surface, foundation, f"{recipe}_smelter_foundation", emit,
        stage_coverage=lambda: _ensure_plan_construction_coverage(
            client, bridge, surface, force, foundation, emit,
        ),
    )
    positions = {(int(tile["x"]), int(tile["y"])) for tile in tiles}
    remaining = _wait_for_ghosts(
        client, surface, force, _tile_bounds(positions),
        include_entity_ghosts=False,
    )
    if remaining:
        raise StuckError(
            f"{recipe} smelter landfill foundation has {remaining} tile ghost(s) remaining; "
            "refusing to place furnaces on water before the landfill is built"
        )


def _plan_area(plan: dict, padding: float = 15.0) -> tuple[Point, Point]:
    """Bounds containing every action position with remediation space around it."""
    positions = [
        (action["position"]["x"], action["position"]["y"])
        for phase in plan["phases"] for action in phase["actions"]
        if "position" in action
    ]
    xs, ys = zip(*positions)
    return (
        (min(xs) - padding, min(ys) - padding),
        (max(xs) + padding, max(ys) + padding),
    )


def _modular_machine_positions(plan: dict, recipe: str) -> list[Point]:
    machine = LINE_RECIPES[recipe]["machine"]
    return [
        (action["position"]["x"], action["position"]["y"])
        for phase in plan["phases"] for action in phase["actions"]
        if action.get("action_type") in {"place_entity", "place_ghost"}
        and action.get("entity") == machine
    ]


def _bring_modular_refinery_up(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    recipe: str, plan: dict, furnace_count: int, origin: Point,
    emit: Callable[[str], None], *, feed_grace_seconds: float = 0.0,
    variant: str = "standard", vertical_mirror: bool = False,
    retirement_selected: bool = False,
) -> None:
    """Power, cover, and diagnose the complete modular refinery footprint."""
    interface = refinery_interfaces(
        furnace_count, origin_x=origin[0], origin_y=origin[1], variant=variant,
        vertical_mirror=vertical_mirror,
    )
    machines = _modular_machine_positions(plan, recipe)
    reserved = planned_footprint_tiles(plan)
    owned = _bootstrap_state(recipe)
    refinery = (
        owned if isinstance(owned, BootstrapDistrictState) and owned.replacement_origin == origin
        and (owned.replacement_submitted or owned.lifecycle_state in {"validating", "retiring", "released"})
        else None
    )
    if refinery is not None:
        # Establish the owned grid before an unpowered inserter asks for a separate bridge.
        _ensure_power_anchor_on_generated_network(
            client, bridge, surface, force, interface.power_anchor,
            f"modular refinery for {recipe}", emit, reserved_tiles=reserved, refinery=refinery,
        )
    def _provider_has_logistic_coverage() -> bool:
        config = active_session_config()
        if config is None or not getattr(config, "require_provider_logistic_before_retire", False):
            return True
        if not hasattr(client, "command"):
            return True
        reading = _replacement_provider_reading(client, surface, force, recipe, interface.provider)
        if reading is None:
            return False
        if not reading["installed"] or not reading.get("provider_network"):
            emit(
                f"  RETIREMENT DEFERRED: {recipe} replacement provider at {interface.provider} "
                "awaits logistic coverage before retiring pioneer starter"
            )
            return False
        return True

    def retire_delivered_starter():
        state = _bootstrap_state(recipe)
        if (state is None or state.lifecycle_state not in {"provisioning", "validating"}
                or state.replacement_origin != origin
                or state.replacement_provider != interface.provider):
            return
        if (_measured_bootstrap_replacement_output(client, surface, recipe, state) <= 0
                or live_base.chest_contents(client, surface, interface.provider).get(recipe, 0) <= 0):
            return
        if not _provider_has_logistic_coverage():
            return
        _ensure_power_anchor_on_generated_network(client, bridge, surface, force,
            interface.power_anchor, "first-output replacement", emit, refinery=state)
        _retire_standing_bootstrap_cells(client, bridge, surface, force, recipe,
            state.ore, state.transport_source, emit,
            retirement_selected=retirement_selected)
    support_positions = {
        (action["position"]["x"], action["position"]["y"])
        for phase in plan["phases"] for action in phase["actions"]
        if action.get("entity", "").endswith("inserter")
    }
    for position in sorted(support_positions):
        if live_base.entity_status_name(client, surface, position) == "no_power":
            emit(f"  support inserter at {position} has no power -- connecting it")
            if not extend_power(
                client, bridge, surface, force, position, emit,
                reserved_tiles=reserved,
            ):
                raise StuckError(f"support inserter at {position} cannot reach generated power")
    bring_stage_up(
        client, bridge, surface, force, f"modular refinery for {recipe}",
        origin, _plan_area(plan), interface.power_anchor, machines, emit,
        logistic_chest_positions=[interface.provider],
        on_observation=retire_delivered_starter,
    )
    _ensure_power_anchor_on_generated_network(
        client, bridge, surface, force, interface.power_anchor,
        f"modular refinery for {recipe}", emit, reserved_tiles=reserved, refinery=refinery,
    )
    stuck = _diagnose_machines(
        client, surface, machines, emit, grace_seconds=feed_grace_seconds,
        bridge=bridge, force=force,
    )
    if stuck:
        raise StuckError(f"modular refinery for {recipe} built but not healthy: {stuck}")


def _committed_refinery_state(
    recipe: str, observed: ManagedRefineryState, target_machines: int,
) -> ManagedRefineryState:
    """Recover the pre-cutover owner while growth ghosts become real.

    Once all new furnaces are built, live recovery can see the target lattice
    even though the old output adapter is intentionally still serving plates.
    The district ledger is the durable commit marker for that in-between state.
    """
    lifecycle = _bootstrap_state(recipe)
    if (
        lifecycle is None
        or lifecycle.replacement_origin != observed.origin
        or lifecycle.replacement_furnaces <= 0
        or lifecycle.replacement_furnaces >= target_machines
        or not lifecycle.replacement_actions
    ):
        return observed
    machine = LINE_RECIPES[recipe]["machine"]
    positions = tuple(sorted(
        (float(action["position"]["x"]), float(action["position"]["y"]))
        for action in lifecycle.replacement_actions
        if action.get("entity") == machine
        and action.get("action_type") in {"place_entity", "place_ghost"}
    ))
    if len(positions) != lifecycle.replacement_furnaces:
        raise StuckError(
            f"{recipe} district ledger owns {lifecycle.replacement_furnaces} "
            f"furnaces but records {len(positions)} placements",
            code="refinery_ownership_ledger_mismatch",
            classification="bug", state="failed",
            details={
                "recipe": recipe,
                "replacement_furnaces": lifecycle.replacement_furnaces,
                "recorded_placements": len(positions),
            },
        )
    committed = infer_refinery_state(
        recipe, positions, variant=observed.variant,
        vertical_mirror=observed.vertical_mirror,
    )
    return replace(committed, owned_actions=lifecycle.replacement_actions)


def _cutover_retaining_poles(cutover, retained):
    return {**cutover, "phases": [
        {**phase, "actions": [a for a in phase["actions"] if a not in retained]}
        for phase in cutover["phases"]
    ]}


def _acknowledged_ordinary_cutover(bridge, cutover, recipe):
    from orchestrator.operation_invocations import acknowledged_layout

    journal = getattr(bridge, "operation_invocations", None)
    if journal is None:
        return None
    poles = [a for phase in cutover["phases"] for a in phase["actions"]
             if a["action_type"] == "remove_entity" and a["entity"] in POLE_SPECS]
    for entry in journal.returned_plans(phase_prefixes=(f"retire_refinery_cutover_{recipe}",)):
        if not acknowledged_layout(entry["report"]):
            continue
        submitted = entry["plan"]
        submitted_actions = [a for phase in submitted["phases"] for a in phase["actions"]]
        retained = [a for a in poles if a not in submitted_actions]
        if submitted == _cutover_retaining_poles(cutover, retained):
            return retained
    return None


def _carry_cutover_power(full, retained):
    try:
        return add_owned_power(full, [{**a, "action_type": "place_ghost"} for a in retained])
    except ValueError as error:
        raise StuckError("Refinery cutover needs replacement power before removing a service pole",
                         code="refinery_retained_power_conflict", state="power_wait",
                         details={"poles": [a["position"] for a in retained]}) from error


def _refinery_cutover_installed(client, surface, force, cutover, recipe, provider):
    additions = {"phases": [p for p in cutover["phases"] if p["name"] == f"finish_refinery_cutover_{recipe}"]}
    if missing_refinery_placements(client, surface, force, additions):
        return False
    targets = [("passive-provider-chest", provider)]
    targets.extend((name, (x, y)) for name, x, y in sorted(_planned_entity_positions(additions)))
    states = live_base.construction_entity_states(client, surface, force, targets)
    return all(states.get(target) == "installed" for target in targets)


def _provider_link_ready(reading, recipe, previous, replacement, details, emit) -> bool:
    """Whether an installed replacement provider may take over its previous outlet's network."""
    network = reading.get("provider_network")
    if network and network == reading.get("previous_network"):
        return True
    config = active_session_config()
    if network and "previous_network" not in reading and config and config.refinery_cutover_and_provider_guard:
        # ops_refinery_cutover_and_provider_guard: the old outlet sits outside every logistic cell,
        # so no network can lose it and the covered replacement is strictly better. Live W7
        # s206155: old provider (-45.5, -24.5) uncovered, new one on network 2, 8 waits, iron 0.
        emit(f"  REFINERY PROVIDER LINK (ops_refinery_cutover_and_provider_guard): previous {recipe} "
             f"outlet {previous} has no logistic network; cutting over to {replacement} on network {network}")
        operation_facts.record("refinery_provider_link_uncovered_previous", **details, **reading)
        return True
    return False


def _extend_plate_smelter(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    recipe: str, state: ManagedRefineryState, target_machines: int,
    ore_output: Point, emit: Callable[[str], None], *,
    allow_unfunded_ghosts: bool = False,
    bound_growth: PolePreservingGrowth | None = None,
) -> Point:
    """Build refinery growth completely before an atomic output cutover."""
    del ore_output
    observed_furnaces = state.furnace_count
    state = _committed_refinery_state(recipe, state, target_machines)
    origin = state.origin
    # Keep the cheaper bootstrap geometry while it grows. Migrating a basic
    # starter block to the standard two-row interface adds belts on its old
    # footprint and can collide with valid infrastructure before capacity grows.
    target_variant = state.variant
    full = generate_managed_refinery_plan(
        recipe, target_machines, origin_x=origin[0], origin_y=origin[1],
        variant=target_variant, vertical_mirror=state.vertical_mirror,
    )
    retained = owned_extra_poles(state)
    if bound_growth is not None:
        full = bound_growth.full
    elif retained:
        full = add_owned_power(full, retained)
    interface = refinery_interfaces(
        target_machines, origin_x=origin[0], origin_y=origin[1],
        variant=target_variant, vertical_mirror=state.vertical_mirror,
    )
    if target_machines <= state.furnace_count:
        emit(
            f"SMELTER COHESION: existing modular {recipe} block already has "
            f"{state.furnace_count}/{target_machines} furnace(s)"
        )
        _bring_modular_refinery_up(
            client, bridge, surface, force, recipe, full,
            target_machines, origin, emit, variant=target_variant,
            vertical_mirror=state.vertical_mirror,
        )
        return interface.provider
    delta = bound_growth.delta if bound_growth is not None else generate_managed_refinery_extension_plan(
        recipe, state.furnace_count, target_machines,
        origin_x=origin[0], origin_y=origin[1],
        current_variant=state.variant, target_variant=target_variant,
        vertical_mirror=state.vertical_mirror,
    )
    district = _bootstrap_state(recipe)
    ordinary = getattr(district, "refinery_growth_target", None) == target_machines
    if bound_growth is None:
        from orchestrator.foundation_plate_trunks import amend_refinery_delta

        state, delta = amend_refinery_delta(bridge, surface, force, state, target_machines, delta)
        if ordinary:
            from orchestrator.foundation_capacity import reconcile_upgraded_removals

            state, delta = reconcile_upgraded_removals(client, surface, force, state, delta)
    delta["surface"], delta["force"] = surface, force
    emit(
        f"SMELTER COHESION: expanding {recipe} at {origin} from "
        f"{state.furnace_count} to {target_machines}; build growth, then cut over End/provider"
    )
    growth, cutover = (
        (bound_growth.growth, bound_growth.cutover) if bound_growth is not None
        else split_managed_refinery_extension_plan(delta, recipe)
    )

    def require_provider_link():
        # The growth packet installs the new provider before the old End is
        # retired. A built chest can still be outside every logistic cell.
        previous, replacement = state.interfaces.provider, interface.provider
        details = {"recipe": recipe, "target_furnaces": target_machines,
                   "previous_provider": list(previous), "provider": list(replacement)}
        for attempt in range(2):
            try:
                reading = refinery_provider_link(client, surface, force, recipe, previous, replacement)
            except live_base.TelemetryError as error:
                raise ProductionPrerequisiteDeferred(
                    str(error), code="refinery_provider_coverage_wait", state="coverage_wait", details=details,
                ) from error
            operation_facts.record("refinery_provider_link", **details, **reading)
            if not reading["installed"]:
                raise ProductionPrerequisiteDeferred(
                    f"{recipe} growth awaits the installed provider at {replacement}",
                    code="refinery_growth_construction_wait", state="constructing", details=details,
                )
            if _provider_link_ready(reading, recipe, previous, replacement, details, emit):
                return
            network = reading.get("provider_network")
            if attempt or network:
                break
            ensure_logistic_coverage(
                client, bridge, surface, force, [replacement], emit,
                reserved_tiles=planned_footprint_tiles(full),
            )
        raise ProductionPrerequisiteDeferred(
            f"{recipe} provider at {replacement} has not joined the previous outlet network",
            code="refinery_provider_coverage_wait", state="coverage_wait", details={**details, **reading},
        )

    protected_units = None
    if bound_growth is not None:
        protected_units = bound_growth.check_power(client, surface, force, built=False)
        if district is None or district.pending_refinery_growth != bound_growth.binding(state, protected_units):
            raise StuckError("Refinery growth differs from its committed packet or retained pole identity",
                             code="refinery_growth_binding_mismatch")
        from orchestrator.operation_invocations import acknowledged_layout

        # Reopening an acknowledged cutover must reconcile ownership without
        # tearing up the two replacement belts a second time.
        old = ("passive-provider-chest", state.interfaces.provider)
        if live_base.construction_entity_states(client, surface, force, (old,))[old] == "unplaced":
            invocations = getattr(bridge, "operation_invocations", None)
            acknowledged = invocations is not None and any(
                entry["plan"] == cutover and acknowledged_layout(entry["report"])
                for entry in invocations.returned_plans(phase_prefixes=(f"retire_refinery_cutover_{recipe}",))
            )
            if not acknowledged or missing_refinery_placements(client, surface, force, {
                "phases": [*growth["phases"], *[p for p in cutover["phases"]
                                               if p["name"] == f"finish_refinery_cutover_{recipe}"]],
            }):
                raise StuckError("The old refinery provider is absent without exact cutover readback",
                                 code="refinery_growth_readback_required")
            bound_growth.check_retention_tile(client, surface)
            if bound_growth.check_power(client, surface, force, built=True) != protected_units:
                raise StuckError("The retained End pole identity changed after cutover acknowledgement",
                                 code="refinery_retained_power_unverified")
            require_provider_link()
            _record_bootstrap_replacement(recipe, full, interface.provider, target_machines)
            _bring_modular_refinery_up(
                client, bridge, surface, force, recipe, full, target_machines, origin,
                emit, variant=target_variant, vertical_mirror=state.vertical_mirror,
            )
            return interface.provider
    if ordinary:
        retained = _acknowledged_ordinary_cutover(bridge, cutover, recipe)
        old_provider = ("passive-provider-chest", state.interfaces.provider)
        removed = live_base.construction_entity_states(client, surface, force, (old_provider,))[old_provider] == "unplaced"
        if retained is not None or removed:
            if not removed or not _refinery_cutover_installed(client, surface, force, cutover, recipe, interface.provider):
                raise ProductionPrerequisiteDeferred(
                    f"{recipe} refinery cutover awaits the installed output",
                    code="refinery_growth_construction_wait", state="constructing",
                    details={"recipe": recipe, "target_furnaces": target_machines},
                )
            full = _carry_cutover_power(full, retained or ())
            require_provider_link()
            _record_bootstrap_replacement(recipe, full, interface.provider, target_machines)
            _bring_modular_refinery_up(client, bridge, surface, force, recipe, full, target_machines, origin,
                                       emit, variant=target_variant, vertical_mirror=state.vertical_mirror)
            return interface.provider
        foundation = _plate_expansion_foundation(
            client, surface, force, recipe, delta,
            own_action_positions=_planned_entity_positions(delta) | live_refinery_placements(
                client, surface, force, state),
            bridge=bridge,
        )
        if foundation is not None:
            _place_plate_expansion_foundation(client, bridge, surface, force, recipe, foundation, emit)
    try:
        assert_refinery_removals_owned(client, surface, force, state, delta)
    except ValueError as error:
        raise StuckError(
            str(error), code="refinery_ownership_mismatch",
            classification="bug", state="failed",
            details={
                "recipe": recipe,
                "current_furnaces": state.furnace_count,
                "target_furnaces": target_machines,
            },
        ) from error
    _prepare_replacement_services(
        client, bridge, surface, force, full, growth, emit,
    )
    if growth.get("phases"):
        missing = missing_refinery_placements(
            client, surface, force, growth,
        )
        if missing:
            _submit(
                client, bridge, surface, growth,
                f"prepare_{recipe}_refinery_growth", emit,
                allow_unfunded_ghosts=allow_unfunded_ghosts,
                **({"require_funded": True, "preserve_poles": True} if bound_growth is not None else {}),
            )
        remaining = _wait_for_ghosts(
            client, surface, force, _plan_area(growth, padding=0.0),
        )
        # The area count also sees sibling ghosts inside the growth bounds. Gate
        # on the exact owned placements, and bill the owned ghosts too: they are
        # the funded/unfunded work the wait actually depends on.
        unbuilt = unbuilt_refinery_placements(client, surface, force, growth) if remaining else ()
        if remaining and not unbuilt:
            emit(
                f"SMELTER CUTOVER: {recipe} growth is installed; {remaining} unrelated "
                "ghost(s) in its area are left untouched"
            )
        if unbuilt:
            ghost_bill = plan_material_bill(
                {"phases": [{"name": "unbuilt", "actions": [action for action, _ in unbuilt]}]}
            )
            short_items: dict[str, int] = {}
            available_items: dict[str, int] = {}
            if ghost_bill and hasattr(client, "command"):
                try:
                    transferable = live_base.transferable_items(client, surface, force)
                except Exception:
                    transferable = {}
                for item_name, need_count in ghost_bill.items():
                    have_count = int(transferable.get(item_name, 0))
                    available_items[item_name] = have_count
                    if need_count > have_count:
                        short_items[item_name] = need_count - have_count
            short_note = (
                " [short: " + ", ".join(f"{k}={v}" for k, v in sorted(short_items.items())) + "]"
                if short_items else ""
            )
            emit(
                f"SMELTER CUTOVER WAIT: {recipe} has {remaining} growth "
                f"ghost(s){short_note}; keeping the {state.furnace_count}-furnace provider live"
            )
            details = {
                "recipe": recipe,
                "committed_furnaces": state.furnace_count,
                "observed_furnaces": observed_furnaces,
                "target_furnaces": target_machines,
                "remaining_ghosts": remaining,
                "owned_pending_ghosts": sum(status == "pending" for _, status in unbuilt),
                "owned_unplaced": sum(status == "unplaced" for _, status in unbuilt),
            }
            if short_items:
                short_required = {k: ghost_bill[k] for k in short_items}
                short_available = {k: available_items[k] for k in short_items}
                details.update(
                    missing_items=short_items,
                    required=short_required,
                    available=short_available,
                    stock_at=short_available,
                )
            raise ProductionPrerequisiteDeferred(
                f"{recipe} refinery growth must finish before its provider moves",
                code="refinery_growth_construction_wait", state="constructing",
                details=details,
            )
        absent = missing_refinery_placements(
            client, surface, force, growth,
        )
        if absent:
            first = absent[0]
            raise StuckError(
                f"{recipe} refinery growth lost {len(absent)} placement(s) "
                f"before cutover; first is {first['entity']} at "
                f"{tuple(first['position'].values())}",
                code="refinery_growth_incomplete", classification="bug",
                state="failed",
                details={"recipe": recipe, "missing_placements": len(absent)},
            )
    require_provider_link()
    # This check is deliberately repeated immediately before cutover: growth
    # may take minutes, and no old adapter may be removed if ownership drifted.
    try:
        assert_refinery_removals_owned(client, surface, force, state, cutover)
    except ValueError as error:
        raise StuckError(
            str(error), code="refinery_ownership_mismatch",
            classification="bug", state="failed",
            details={
                "recipe": recipe,
                "current_furnaces": state.furnace_count,
                "target_furnaces": target_machines,
            },
        ) from error
    cutover_name = f"cutover_{recipe}_refinery_output"
    # A producer-backed promise is enough for harmless growth ghosts, but not
    # for the destructive output handoff. Warehouse the exact cutover bill.
    if bound_growth is not None:
        bound_growth.check_retention_tile(client, surface)
        if bound_growth.check_power(client, surface, force, built=True) != protected_units:
            raise StuckError("The committed End pole was replaced while refinery growth built",
                             code="refinery_retained_power_unverified")
        bound_growth.check_site(client, surface, force, interface.provider)
    elif hasattr(client, "command"):
        removals = [a for phase in cutover["phases"] for a in phase["actions"]
                    if a["action_type"] == "remove_entity"]
        poles = [a for a in removals if a["entity"] in POLE_SPECS]
        if poles:
            required = live_base.cutover_service_poles(client, surface, force, removals)
            retained = [a for a in poles if (a["position"]["x"], a["position"]["y"]) in required]
            if retained:
                full = _carry_cutover_power(full, retained)
                cutover = _cutover_retaining_poles(cutover, retained)
                emit(f"REFINERY CUTOVER: preserving {recipe} service power at {sorted(required)}")
    payment = {"after_removals": True} if bound_growth is not None else {}
    assert_affordable(
        client, surface, force, cutover, cutover_name, emit, True,
        **payment,
    )
    _submit(client, bridge, surface, cutover, cutover_name, emit,
            **({**payment, "require_funded": True, "preserve_poles": True,
                "max_retries": 0} if bound_growth is not None or ordinary else {}))
    if bound_growth is not None:
        _, current_units = bound_growth.check_retained(client, surface, force)
        if current_units != protected_units:
            raise StuckError("The retained End pole identity changed across cutover",
                             code="refinery_retained_power_unverified")
    if ordinary and not _refinery_cutover_installed(client, surface, force, cutover, recipe, interface.provider):
        raise ProductionPrerequisiteDeferred(
            f"{recipe} refinery cutover awaits the installed output",
            code="refinery_growth_construction_wait", state="constructing",
            details={"recipe": recipe, "target_furnaces": target_machines},
        )
    require_provider_link()
    # Keep the bound packet available for recovery until its acknowledgement
    # and retained power identity have both been verified.
    _record_bootstrap_replacement(
        recipe, full, interface.provider, target_machines,
    )
    emit(
        f"BOOTSTRAP OWNERSHIP COMMIT: {recipe} accepted expansion from "
        f"{state.furnace_count} to {target_machines} furnace(s)"
    )
    _bring_modular_refinery_up(
        client, bridge, surface, force, recipe, full,
        target_machines, origin, emit, variant=target_variant,
        vertical_mirror=state.vertical_mirror,
    )
    return interface.provider


def _assert_atomic_plate_expansion_affordable(
    client: RconClient, surface: str, force: str, recipe: str, extraction,
    state: ManagedRefineryState, target_machines: int, emit: Callable[[str], None], *,
    allow_unfunded_ghosts: bool = False, bridge: GameBridge | None = None,
) -> dict | None:
    """Preflight the mine and exact modular refinery delta before either grows."""
    if target_machines <= state.furnace_count:
        return None
    retained = owned_extra_poles(state)
    if retained:
        full = generate_managed_refinery_plan(
            recipe, target_machines, origin_x=state.origin[0], origin_y=state.origin[1],
            variant=state.variant, vertical_mirror=state.vertical_mirror,
        )
        try:
            add_owned_power(full, retained)
        except ValueError as error:
            raise StuckError(
                f"{recipe} expansion overlaps committed refinery power: {error}",
                code="refinery_retained_power_conflict",
            ) from error
    # Expansion must not implicitly migrate a basic starter refinery. The
    # basic Start/Repeat/End geometry is the low-budget growth path; migration
    # is a separate, explicitly planned operation.
    target_variant = state.variant
    smelter_delta = generate_managed_refinery_extension_plan(
        recipe, state.furnace_count, target_machines,
        origin_x=state.origin[0], origin_y=state.origin[1],
        current_variant=state.variant, target_variant=target_variant,
        vertical_mirror=state.vertical_mirror,
    )
    if bridge is not None:
        from orchestrator.foundation_capacity import reconcile_upgraded_removals
        from orchestrator.foundation_plate_trunks import amend_refinery_delta

        state, smelter_delta = amend_refinery_delta(bridge, surface, force, state, target_machines, smelter_delta)
        state, smelter_delta = reconcile_upgraded_removals(client, surface, force, state, smelter_delta)
    try:
        assert_refinery_removals_owned(
            client, surface, force, state, smelter_delta,
        )
    except ValueError as error:
        raise StuckError(
            str(error), code="refinery_ownership_mismatch",
            classification="bug", state="failed",
            details={
                "recipe": recipe,
                "current_furnaces": state.furnace_count,
                "target_furnaces": target_machines,
            },
        ) from error
    try:
        foundation = _plate_expansion_foundation(
            client, surface, force, recipe, smelter_delta,
            own_action_positions=_planned_entity_positions(
                smelter_delta,
                *( [extraction.build_plan] if extraction.build_plan is not None else [] ),
            ) | live_refinery_placements(client, surface, force, state),
            bridge=bridge,
        )
    except StuckError as error:
        if error.code == "managed_extension_infrastructure_conflict":
            error.details["search_coverage"] = {
                "scope": "standing_managed_refinery_delta",
                "origin": list(state.origin), "variant": state.variant,
                "vertical_mirror": state.vertical_mirror,
                "current_furnaces": state.furnace_count,
                "target_furnaces": target_machines, "candidates_tested": 1,
            }
        raise
    plans = [smelter_delta]
    if foundation is not None:
        plans.insert(0, foundation)
    if extraction.build_plan is not None:
        plans.insert(0, extraction.build_plan)
    # Preserve the selected transport prototypes: this delta includes existing
    # collector tiles and exact removal identities. Stock substitutions here
    # can collide with the live tier and invalidate the ownership preflight.
    # Later tier changes use the explicit native-upgrade path instead.
    combined = {
        "force": force,
        "phases": [phase for plan in plans for phase in plan["phases"]],
    }
    try:
        assert_affordable(
            client, surface, force, combined, f"expand_{recipe}_system", emit,
        )
    except MaterialShortage:
        if not allow_unfunded_ghosts:
            raise
        emit(
            f"  BLUEPRINT EARMARK: coherent {recipe} mine/refinery expansion "
            "passed ownership and layout preflight; material shortfalls are queued"
        )
    return foundation


def _standing_iron_drills(client, surface, force, district, excluded):
    """Count usable drills on the exact installed route from the owned collector."""
    route = list(district.transport_actions)
    _assert_live_actions(client, surface, force, route, "standing iron ore route")
    if live_base.plan_construction_status(client, surface, force, {
        "phases": [{"actions": route}],
    })["remaining"]:
        raise ValueError("The committed iron ore route has unbuilt placements")
    source = district.transport_source
    mine = next((mine for mine in extraction_state.find_resource_mines(
        client, surface, force, district.ore, source, excluded,
    ) if mine.haul_head == source and not mine.pending and mine.first_column_x is not None), None)
    if mine is None:
        raise ValueError("No installed iron collector has the committed haul head")
    _, _, _, positions = existing_mine_service_geometry(
        source, mine.drill_count, mine.expansion_step,
        shared_belt_y=mine.shared_belt_y, first_column_x=mine.first_column_x,
    )
    counted = 0
    for start in range(0, len(positions), 64):
        survey = live_base.plan_entity_health(client, surface, force, {"phases": [{"actions": [
            {"action_type": "place_ghost", "entity": "electric-mining-drill",
             "position": {"x": x, "y": y}} for x, y in positions[start:start + 64]
        ]}]})
        counted += sum(
            row["found"] and row.get("active") is True
            and row.get("status") in {"working", "waiting_for_space_in_destination"}
            and (row.get("mining_target") or {}).get("name") == district.ore
            for row in survey["entities"]
        )
    return counted


def _try_smaller_iron_refinery(
    client, bridge, surface, force, state, extraction, requested, excluded, original, emit,
):
    """Use already served ore capacity after the larger ordinary tier hits live poles."""
    tier = REFINERY_CAPACITY_SCHEDULES[0][1]
    if (not _session_lever("pole_preserving_iron_growth")
            or state.recipe != "iron-plate"
            or state.furnace_count != FURNACES_PER_MODULE or requested <= tier
            or original.code != "managed_extension_infrastructure_conflict"):
        return None
    blockers = original.details.get("blockers", ())
    district = _bootstrap_state(state.recipe)
    if (not blockers or any(blocker["entity"] not in POLE_SPECS for blocker in blockers)
            or district is None or (district.surface, district.force) != (surface, force)
            or district.replacement_origin != state.origin or not district.transport_actions
            or district.replacement_furnaces != state.furnace_count
            or district.replacement_actions != state.owned_actions):
        return None
    try:
        drills = _standing_iron_drills(client, surface, force, district, excluded)
    except (ValueError, live_base.TelemetryError) as error:
        original.details["smaller_tier_refusals"] = [{"reason": str(error)}]
        return None
    supported = planned_smelter_count_for_drills(
        state.recipe, drills, extraction.mining_productivity_bonus,
    )
    if tier > supported:
        original.details["smaller_tier_refusals"] = [
            {"tier": tier, "reason": "The standing collector cannot feed a complete smaller tier",
             "installed_drills": drills, "supported_furnaces": supported},
        ]
        return None
    try:
        packet = PolePreservingGrowth.at_tier(surface, force, state, tier)
        assert_refinery_removals_owned(client, surface, force, state, packet.ordinary_delta)
        foundation = _plate_expansion_foundation(
            client, surface, force, state.recipe, packet.delta,
            own_action_positions=_planned_entity_positions(packet.delta)
            | live_refinery_placements(client, surface, force, state),
            bridge=bridge,
        )
        if foundation is not None:
            raise ValueError("The smaller refinery needs a separate landfill or relocation packet")
        provider = refinery_interfaces(
            tier, origin_x=state.origin[0], origin_y=state.origin[1],
            variant=state.variant, vertical_mirror=state.vertical_mirror,
        ).provider
        packet.check_retention_tile(client, surface)
        units = packet.check_power(client, surface, force, built=False)
        packet.check_site(client, surface, force, provider)
        packet.check_funding(client, surface, force, state.recipe, emit)
    except (ValueError, StuckError, MaterialShortage, live_base.TelemetryError) as error:
        original.details["smaller_tier_refusals"] = [
            {"tier": tier, "reason": str(error), "details": getattr(error, "details", {})},
        ]
        return None
    emit(f"SMELTER TIER: {state.recipe} {state.furnace_count} to {tier} with {drills} installed drills "
         f"after the {requested}-furnace tier hit installed poles")
    assert_affordable(
        client, surface, force, packet.cutover, f"cutover_{state.recipe}_refinery_output",
        emit, True, after_removals=True,
    )
    try:
        _BOOTSTRAP_DISTRICT_LEDGER.bind_refinery_growth(state.recipe, packet.binding(state, units))
    except BootstrapLifecycleError as error:
        raise _bootstrap_lifecycle_stuck(state.recipe, error) from error
    return _extend_plate_smelter(
        client, bridge, surface, force, state.recipe, state, tier, district.transport_source, emit,
        bound_growth=packet,
    )


def _resume_bound_iron_refinery(client, bridge, surface, force, district, emit):
    binding = district.pending_refinery_growth
    positions = tuple(sorted(
        (action["position"]["x"], action["position"]["y"]) for action in district.replacement_actions
        if action["entity"] == "electric-furnace"
    ))
    state = replace(infer_refinery_state(
        district.recipe, positions, variant=binding["variant"], vertical_mirror=binding["vertical_mirror"],
    ), owned_actions=district.replacement_actions)
    packet = PolePreservingGrowth.at_tier(surface, force, state, binding["target_tier"])
    status = live_base.plan_construction_status(client, surface, force, packet.growth)
    if status["unplaced"]:
        provider = refinery_interfaces(
            packet.target, origin_x=state.origin[0], origin_y=state.origin[1],
            variant=state.variant, vertical_mirror=state.vertical_mirror,
        ).provider
        packet.check_site(client, surface, force, provider)
        packet.check_funding(client, surface, force, district.recipe, emit)
    return _extend_plate_smelter(
        client, bridge, surface, force, district.recipe, state, packet.target,
        district.transport_source, emit, bound_growth=packet,
    )


def _refinery_machine_positions(
    client: RconClient, surface: str, force: str, recipe: str,
    line, near: Point, emit: Callable[[str], None],
) -> tuple[Point, ...]:
    """Merge recipe-visible and starved furnaces before structural recovery."""
    visible = set(line.machine_positions) if line is not None else set()
    anchor = next(iter(visible), near)
    idle = live_base.find_idle_machine_row(
        client, surface, force, recipe, LINE_RECIPES[recipe]["machine"],
        anchor, radius=150.0,
    )
    idle_positions = set(idle.machine_positions) if idle is not None else set()
    # Recipe-less furnaces are ambiguous: every starved plate block looks the
    # same.  Merge only idle machines that complete a six-furnace template
    # containing at least one recipe-visible machine.  A structurally perfect
    # but wholly disconnected block may belong to another plate recipe (live
    # copper startup adopted the unfinished iron refinery from 41 tiles away).
    connected_idle: set[Point] = set()
    for candidate in _complete_six_furnace_candidates(
        tuple(sorted(visible | idle_positions)),
    ):
        if visible.intersection(candidate):
            connected_idle.update(set(candidate).intersection(idle_positions))
    positions = tuple(sorted(visible | connected_idle))
    if connected_idle - visible:
        emit(
            f"SMELTER RECOVERY: merged {len(connected_idle - visible)} starved "
            f"{recipe} furnace(s) into the managed block survey"
        )
    return positions


def _complete_six_furnace_candidates(
    positions: tuple[Point, ...],
) -> tuple[tuple[Point, ...], ...]:
    """Exact six-furnace template windows contained in an incomplete survey."""
    available = set(positions)
    candidates: list[tuple[Point, ...]] = []
    for x in sorted({position[0] for position in available}):
        for y in sorted({position[1] for position in available}):
            candidate = tuple(sorted({
                (x, y), (x + 6, y),
                (x, y + 3), (x + 6, y + 3),
                (x, y + 6), (x + 6, y + 6),
            }))
            if set(candidate) <= available:
                candidates.append(candidate)
    return tuple(dict.fromkeys(candidates))


def _post_plastic_extraction_growth(client: RconClient, surface: str, force: str, recipe: str) -> bool:
    scalable = recipe == "iron-plate" or (
        recipe in _UNBOUNDED_POST_PLASTIC_PLATES and _session_lever("unbounded_post_plastic_extraction")
    )
    return scalable and _independent_mall_ready(client, surface, force)


def _cohesive_smelter_target(
    client: RconClient, surface: str, force: str, recipe: str,
    extraction, expand: bool, emit: Callable[[str], None],
) -> tuple[ManagedRefineryState | None, int | None]:
    """Recover one modular refinery and round its rate target to whole modules."""
    if not expand:
        return None, None
    line = live_base.find_line(
        client, surface, force, recipe, LINE_RECIPES[recipe]["machine"],
    )
    positions = _refinery_machine_positions(
        client, surface, force, recipe, line, extraction.smelter_origin, emit,
    )
    if not positions:
        return None, None
    try:
        owned_actions = _bootstrap_owned_actions(recipe, len(positions))
        existing = recover_managed_refinery(
            client, surface, force, recipe, positions,
            **({"owned_actions": owned_actions} if owned_actions else {}),
        )
    except ValueError as error:
        # A direct line can have expansion furnaces already placed (or ghosts
        # still waiting for their recipe) beside it.  The old recovery path
        # merged every nearby recipe-less furnace first, so a valid six-furnace
        # block plus three or four in-progress machines became an invalid
        # 9/10-furnace "module" and expansion deferred forever.  Recover the
        # recipe-visible managed block on its own; the next extension plan can
        # claim the pending slots once the complete target is affordable.
        visible = tuple(sorted(set(line.machine_positions))) if line is not None else ()
        candidates = [visible] if visible and set(visible) != set(positions) else []
        candidates.extend(_complete_six_furnace_candidates(positions))
        existing = None
        for candidate in candidates:
            try:
                owned_actions = _bootstrap_owned_actions(recipe, len(candidate))
                existing = recover_managed_refinery(
                    client, surface, force, recipe, candidate,
                    **({"owned_actions": owned_actions} if owned_actions else {}),
                )
                break
            except ValueError:
                continue
        if existing is None:
            emit(
                f"SMELTER RECOVERY: {len(positions)} observed {recipe} furnace(s) "
                "are incomplete construction, not a managed refinery; waiting for "
                "the existing blueprint instead of expanding its mine"
            )
            raise ProductionPrerequisiteDeferred(
                f"{recipe} refinery has incomplete furnace modules",
                code="refinery_module_construction",
                state="constructing",
            ) from error
        ignored = len(set(positions) - set(existing.machine_positions))
        if ignored:
            emit(
                f"SMELTER RECOVERY: ignored {ignored} incomplete {recipe} furnace(s) "
                "outside the verified managed module"
            )
    total_drills = extraction.system_drill_count_before + extraction.drill_count
    rate_required = smelter_count_for_drills(
        recipe, total_drills, extraction.mining_productivity_bonus,
    )
    supported = planned_smelter_count_for_drills(
        recipe, total_drills, extraction.mining_productivity_bonus,
    )
    generation: int | None = 1
    if _post_plastic_extraction_growth(client, surface, force, recipe):
        generation = next(
            (
                index
                for index, schedule in enumerate(
                    REFINERY_CAPACITY_SCHEDULES, start=1,
                )
                if existing.furnace_count < schedule[-1]
            ),
            None,
        )
    target = (
        max(
            existing.furnace_count,
            FURNACES_PER_MODULE * math.ceil(supported / FURNACES_PER_MODULE),
        )
        if generation is None else
        scheduled_refinery_target(
            existing.furnace_count, supported, generation=generation,
        )
    )
    if target is None:
        raise StuckError(
            f"{recipe} refinery reached its generation-{generation} cap at "
            f"{existing.furnace_count} furnace(s); refusing to overbuild this "
            "footprint before a new refinery site is planned"
        )
    emit(
        f"SMELTER SYSTEM TARGET: {total_drills} total {extraction.ore} "
        f"drill(s) calculate {rate_required} furnace(s), but the current mine "
        f"supports {supported}; scheduled target is {target}"
    )
    return existing, target


def _prepare_initial_refinery(
    client: RconClient, surface: str, force: str, recipe: str,
    extraction, ore_output: Point, emit: Callable[[str], None], *,
    preflight_only: bool,
    allow_unfunded_ghosts: bool = False,
) -> tuple[dict, dict | None, tuple[float, float], str, int]:
    """Preflight the refinery, route, landfill, bill, and planned mine together."""
    origin = extraction.smelter_origin
    # A new site can be opened for a later drill phase. Keep the first site at
    # six furnaces, but size an unmanaged replacement for the phase that caused
    # the expansion request so it immediately relieves the bottleneck.
    target = max(FURNACES_PER_MODULE, extraction.furnace_count)
    variant = "basic"
    plan = generate_managed_refinery_plan(
        recipe, target, origin_x=origin[0], origin_y=origin[1], variant=variant,
        vertical_mirror=getattr(extraction, "smelter_vertical_mirror", False),
    )
    replacement_plan = json.loads(json.dumps(plan))
    interface = refinery_interfaces(
        target, origin_x=origin[0], origin_y=origin[1], variant=variant,
        vertical_mirror=getattr(extraction, "smelter_vertical_mirror", False),
    )
    emit(
        f"modular refinery for {recipe}: building basic Start + End at {origin} "
        f"with {target} furnace(s)"
    )
    from orchestrator.research_operations import refinery_lab_reservation_tiles

    lab_reserved = refinery_lab_reservation_tiles(surface, force)
    bootstrap = _bootstrap_state(recipe) if lab_reserved else None
    owned_existing = (
        bootstrap is not None
        and bootstrap.lifecycle_state != "pioneer"
        and bootstrap.replacement_origin == origin
    )
    planned_blocked = planned_footprint_tiles(plan)
    build_plan = getattr(extraction, "build_plan", None)
    reserved_transport_belts = planned_entity_count(plan, "transport-belt")
    if build_plan is not None:
        planned_blocked |= planned_footprint_tiles(build_plan)
        reserved_transport_belts += planned_entity_count(build_plan, "transport-belt")
        planned_blocked -= {
            (math.floor(ore_output[0]), math.floor(ore_output[1])),
            (math.floor(ore_output[0] + 1), math.floor(ore_output[1])),
        }
    owned_route = _bootstrap_owned_transport_route(recipe, origin, ore_output)
    if owned_route is not None:
        route_actions = list(owned_route)
        belt_type = _DEFAULT_BELT
        emit(
            f"BOOTSTRAP TRANSPORT: reusing {len(route_actions)} exact owned "
            f"action(s) from mine output {ore_output}"
        )
    else:
        owned_transport_tiles = _bootstrap_owned_transport_tiles(recipe, origin)
        if lab_reserved:
            planned_blocked |= (lab_reserved - owned_transport_tiles)
        route = preflight_ingredient_transport(
            client, surface, force, recipe, extraction.ore,
            ore_output, interface.ore_inputs[0], target,
            max_belt_route_tiles=int(LOCAL_MODE_MAX_LINK_TILES),
            additional_blocked=planned_blocked,
            mode="belt", destination_is_belt=True,
            reserved_transport_belts=reserved_transport_belts,
            # The mine is part of this same transaction on both the survey and
            # build pass; otherwise the build pass mistakes our fresh terminal for
            # an existing one and preserves an unusable exit direction.
            planned_belt_source=(
                (ore_output[0] + 1, ore_output[1])
                if build_plan is not None else None
            ),
            # Managed collectors flow east by design (direct_mine_plan
            # output_side="east"); the position heuristic cannot know that while
            # the row is still ghosts and reads the head as a west terminal.
            through_flow_direction="east",
            destination_belt_direction="east",
            # Opening metal foundations use the belt tier the cold-start mall can
            # actually produce. Route geometry is priced now; the combined bill
            # below decides when the whole mine/refinery blueprint is affordable.
            required_belt_type=_DEFAULT_BELT,
            defer_required_tier_affordability=True,
            owned_transport_tiles=owned_transport_tiles,
        )
        if route is None:
            raise StuckError(f"{recipe} direct ore route unexpectedly selected logistics")
        route_actions, belt_type = route
    plan["phases"].append({
        "name": f"bridge_{extraction.ore}_to_{recipe}",
        "actions": route_actions,
    })
    if lab_reserved and not owned_existing:
        vertical_mirror = getattr(extraction, "smelter_vertical_mirror", False)
        growth_claims = set(planned_footprint_tiles(plan))
        refinery_area = getattr(extraction, "smelter_reserved_area", None)
        if refinery_area is not None:
            growth_claims |= set(_area_tiles(refinery_area))
        envelope = generate_managed_refinery_plan(
            recipe, max(12, target), origin_x=origin[0], origin_y=origin[1],
            variant=variant, vertical_mirror=vertical_mirror,
        )
        growth_claims |= set(planned_footprint_tiles(envelope))
        overlap = sorted(growth_claims & lab_reserved)
        if overlap:
            raise StuckError(
                f"new {recipe} modular refinery overlaps owned lab reservation at {overlap[:3]}",
                code="refinery_lab_reservation_conflict",
                details={
                    "recipe": recipe,
                    "collision_tiles": [list(tile) for tile in overlap[:3]],
                    "overlap_count": len(overlap),
                },
            )
    _record_bootstrap_provisioning(
        recipe, extraction, replacement_plan, plan, route_actions,
        interface.provider,
    )
    ore_interface_tiles = {
        (math.floor(ore_output[0]), math.floor(ore_output[1])),
        (math.floor(ore_output[0] + 1), math.floor(ore_output[1])),
    }
    foundation = _plate_expansion_foundation(
        client, surface, force, recipe, plan, allowed_tiles=ore_interface_tiles,
        # The mine is submitted as part of THIS system seconds before the
        # refinery lands; its power scaffold occupies ground by live bounding
        # box and must read as construction in flight, not as a conflict.
        own_action_positions=_planned_entity_positions(
            plan,
            *( [build_plan] if build_plan is not None else [] ),
        ),
    )
    bill_route = route_actions
    build_plan = getattr(extraction, "build_plan", None)
    if preflight_only and build_plan is not None:
        existing = {
            json.dumps(action, sort_keys=True)
            for phase in build_plan["phases"] for action in phase["actions"]
        }
        bill_route = [
            action for action in route_actions
            if json.dumps(action, sort_keys=True) not in existing
        ]
    bill_plan = dict(plan)
    bill_plan["phases"] = [
        *plan["phases"][:-1],
        {**plan["phases"][-1], "actions": bill_route},
    ]
    combined_plans = (
        [build_plan] if preflight_only and build_plan is not None else []
    ) + ([foundation] if foundation is not None else []) + [bill_plan]
    combined = {
        "force": force,
        "phases": [phase for staged in combined_plans for phase in staged["phases"]],
    }
    try:
        assert_affordable(
            client, surface, force, combined, f"initial_{recipe}_system", emit,
            False, (
                f"mining_{extraction.ore}",
                f"modular_{recipe}_refinery",
            ),
        )
    except MaterialShortage as shortage:
        if not allow_unfunded_ghosts:
            raise
        emit(
            f"  BLUEPRINT EARMARK: coherent {recipe} mine/refinery foundation "
            "passed hard layout and ownership checks; placing its additive "
            "ghosts now so the exact missing bill drives mall work"
        )
    belt_tiles = sum(
        1 for action in route_actions
        if "transport-belt" in action.get("entity", "")
    )
    return plan, foundation, interface.provider, belt_type, belt_tiles


def _retire_unused_starter_power_branch(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    starter_poles: Sequence[tuple[str, Point]], recipe: str,
    emit: Callable[[str], None],
) -> int:
    """Peel only the now-empty leaf branch that powered a retired starter.

    Keep every consumer-supplying pole and every articulation point. Redundant
    loops may peel too, but only through an observed alternate copper path.
    Re-observe after each bot removal, never assume automatic rewiring.
    """
    if not hasattr(client, "command"):
        return 0
    removable_names = {"small-electric-pole", "medium-electric-pole"}
    pending = {
        position: name for name, position in starter_poles
        if name in removable_names
    }
    removed = 0
    while pending:
        progressed = False
        for position, expected_name in tuple(pending.items()):
            context = live_base.pole_context(client, surface, position)
            if context is None or context.get("name") != expected_name:
                pending.pop(position, None)
                continue
            neighbours = tuple(context.get("neighbours", ()))
            if context.get("supplied") or not live_base.pole_has_alternate_wire_path(
                client, surface, position, neighbours,
            ):
                continue
            plan = {
                "surface": surface,
                "force": force,
                "phases": [{
                    "name": f"retire_unused_{recipe}_starter_power",
                    "actions": [{
                        "action_type": "remove_entity",
                        "entity": expected_name,
                        "position": {"x": position[0], "y": position[1]},
                    }],
                }],
            }
            retire_entities_via_bots(
                client, bridge, surface, force, plan,
                f"unused_{recipe}_starter_power", emit,
            )
            pending.pop(position, None)
            removed += 1
            progressed = True
            for neighbour in neighbours:
                neighbour_context = live_base.pole_context(
                    client, surface, neighbour,
                )
                if (
                    neighbour_context is not None
                    and neighbour_context.get("name") in removable_names
                ):
                    pending.setdefault(
                        neighbour, str(neighbour_context["name"]),
                    )
        if not progressed:
            break
    if removed:
        emit(
            f"BOOTSTRAP POWER RETIRE: recovered {removed} unused pole(s) from "
            f"the dead {recipe} starter branch; preserved loads and grid connectivity"
        )
    return removed


def _recorded_direct_starter(lifecycle: BootstrapDistrictState) -> live_base.DirectPlateStarter | None:
    """Recover a pre-geometry retirement from its exact pioneer placements."""
    def target(action: dict) -> tuple[str, Point]:
        return action["entity"], (float(action["position"]["x"]), float(action["position"]["y"]))

    owned = {target(action) for action in lifecycle.pioneer_actions}
    for action in lifecycle.pioneer_actions:
        name, position = target(action)
        direction = action.get("direction")
        if name != "electric-mining-drill" or direction not in {"north", "south", "east", "west"}:
            continue
        for pole_side in (-1, 1):
            plan = generate_direct_smelter(
                lifecycle.recipe, lifecycle.ore, position, direction, pole_side=pole_side,
            )
            if {target(action) for action in _placement_actions(plan)} == owned:
                return live_base.DirectPlateStarter(position, direction, pole_side)
    return None


def _retire_standing_bootstrap_cells(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    recipe: str, ore: str, ore_output: Point, emit: Callable[[str], None], *,
    retirement_selected: bool = False,
) -> int:
    """Retire temporary producers after replacement craft and chest evidence.

    The caller invokes this only after the direct refinery is healthy. Keeping
    the temporary path until then preserves the only working plate source when
    construction or bring-up fails. Legacy requester cells are also recognized
    so an old save can migrate without opening another temporary path.

    Starting a retirement is a decision. The deterministic loop makes it here
    on first delivery. A Laya operation session (its bridge carries the
    selected operation's invocation journal) leaves it to ``retire_starter``,
    which passes ``retirement_selected``; other operations only resume a
    teardown that is already ``retiring``.
    """
    removed = 0
    held = (
        getattr(bridge, "operation_invocations", None) is not None
        and not retirement_selected
    )
    ledger = _BOOTSTRAP_DISTRICT_LEDGER
    lifecycle = _bootstrap_state(recipe)
    retiring = lifecycle is not None and lifecycle.lifecycle_state == "retiring"
    starter = None
    if retiring:
        if lifecycle.starter_geometry is None:
            starter = _recorded_direct_starter(lifecycle)
    else:
        try:
            starter = live_base.direct_plate_starter(
                client, surface, force, recipe, ore, ore_output,
            )
        except Exception:  # survey unavailable (dry harness): legacy path still runs
            pass

    def require_provider_coverage() -> None:
        # Every path that begins (or a selected op that resumes) a managed
        # retirement shares one membership proof for the owned provider.
        if lifecycle.replacement_provider is not None:
            _require_replacement_provider_coverage(
                client, bridge, surface, force, recipe, lifecycle.replacement_provider, emit,
                reserved_plan=_submitted_bootstrap_plan(lifecycle),
            )

    if lifecycle is not None:
        assert ledger is not None
        if retiring and retirement_selected:
            # Selected resume: hold the persisted teardown and its release
            # until the replacement can serve the network it supplies.
            require_provider_coverage()
        if lifecycle.lifecycle_state == "retiring" and lifecycle.starter_geometry is not None:
            # Resume the persisted teardown: a partly removed stack is no
            # longer recognizable by the live survey.
            starter = None
            removed += _finish_direct_starter_retirement(
                client, bridge, surface, force, lifecycle, emit,
            )
        elif starter is None and lifecycle.lifecycle_state == "retiring":
            emit(f"BOOTSTRAP RETIRE PENDING: {recipe} retirement lacks exact starter geometry")
            return 0
        elif starter is not None:
            if lifecycle.lifecycle_state == "released":
                error = BootstrapLifecycleError(
                    f"released {recipe} district still contains its pioneer"
                )
                raise _bootstrap_lifecycle_stuck(recipe, error) from error
            if lifecycle.lifecycle_state == "pioneer":
                error = BootstrapLifecycleError(
                    f"{recipe} pioneer cannot retire before replacement provisioning"
                )
                raise _bootstrap_lifecycle_stuck(recipe, error) from error
            if held and lifecycle.lifecycle_state != "retiring":
                emit(
                    f"BOOTSTRAP DISTRICT: keeping the {recipe} pioneer; retiring it "
                    "is Laya's retire_starter decision"
                )
                return 0
            if not retiring:
                measured = _measured_bootstrap_replacement_output(
                    client, surface, recipe, lifecycle,
                )
                delivered = (
                    measured > 0 and lifecycle.replacement_provider is not None
                    and live_base.chest_contents(client, surface, lifecycle.replacement_provider).get(recipe, 0) > 0
                )
                if not delivered:
                    emit(
                        f"BOOTSTRAP DISTRICT: {recipe} replacement has no measured "
                        "output in its provider; keeping its pioneer"
                    )
                    consume_wait(f"measured_{recipe}_replacement_output")
                    return 0
                require_provider_coverage()
            retained = retire_direct_smelter_plan(
                recipe, ore, starter.drill_position, starter.output_direction,
                pole_side=starter.pole_side,
                # Sessions recover the provider with the starter. The deterministic
                # loop has separate maintenance for retained providers.
                retain_provider=session_semantics.uses_main_behavior("starter_provider_retention"),
            )["retained"]
            try:
                if lifecycle.lifecycle_state == "provisioning":
                    lifecycle = ledger.mark_validating(
                        recipe, measured,
                    )
                # Persist the exact teardown before ordering it (a version-1
                # retiring state gains its geometry here).
                lifecycle = ledger.mark_retiring(
                    recipe,
                    starter_geometry={
                        "drill_position": list(starter.drill_position),
                        "output_direction": starter.output_direction,
                        "pole_side": starter.pole_side,
                    },
                    retained_providers=[
                        (float(item["position"]["x"]), float(item["position"]["y"]))
                        for item in retained
                    ],
                )
            except BootstrapLifecycleError as error:
                raise _bootstrap_lifecycle_stuck(recipe, error) from error
            starter = None
            removed += _finish_direct_starter_retirement(
                client, bridge, surface, force, lifecycle, emit,
            )
    if starter is not None and held:
        emit(
            f"BOOTSTRAP DISTRICT: keeping the unmanaged {recipe} starter; retiring "
            "it is Laya's retire_starter decision"
        )
        return removed
    if starter is not None:
        # Unmanaged compatibility path: no ledger would remember a retained
        # provider, so the whole stack is removed as before.
        starter_plan = generate_direct_smelter(
            recipe, ore, starter.drill_position, starter.output_direction,
            pole_side=starter.pole_side,
        )
        starter_poles = [
            (
                str(action["entity"]),
                (float(action["position"]["x"]), float(action["position"]["y"])),
            )
            for phase in starter_plan["phases"]
            for action in phase["actions"]
            if action.get("entity") == "medium-electric-pole"
        ]
        plan = retire_direct_smelter_plan(
            recipe, ore, starter.drill_position, starter.output_direction,
            pole_side=starter.pole_side, retain_provider=False,
        )
        plan["surface"], plan["force"] = surface, force
        try:
            retire_entities_via_bots(
                client, bridge, surface, force, plan,
                f"direct_{recipe}_starter", emit,
            )
        except RecoverableRetirementStorageWait:
            raise
        except RecoverableRetirementError as error:
            raise StuckError(
                str(error), code="starter_deconstruction_failed",
                classification="bug", state="retiring",
                details={"recipe": recipe, "starter_kind": "direct"},
            ) from error
        removed += 1
        _retire_unused_starter_power_branch(
            client, bridge, surface, force, starter_poles, recipe, emit,
        )
        emit(
            f"BOOTSTRAP SWAP: {recipe} replacement has delivered output; construction "
            f"bots recovered the direct starter at {starter.drill_position}"
        )
        if recipe in {"iron-plate", "copper-plate"}:
            _release_metal_starter_limits_if_complete(client, surface, force)
    try:
        standing = live_base.bootstrap_cell_origins(client, surface, force, ore)
    except Exception:  # survey unavailable (dry harness): no legacy cell to retire
        standing = []
    legacy_removed = 0
    for spot in standing:
        origin = (round(spot[0] - 1.5), round(spot[1] - 3.5))
        plan = retire_logistic_smelter_plan(recipe, ore, origin)
        plan["surface"], plan["force"] = surface, force
        try:
            retire_entities_via_bots(
                client, bridge, surface, force, plan,
                f"legacy_logistic_{recipe}_starter", emit,
            )
        except RecoverableRetirementStorageWait:
            raise
        except RecoverableRetirementError as error:
            raise StuckError(
                str(error), code="starter_deconstruction_failed",
                classification="bug", state="retiring",
                details={"recipe": recipe, "starter_kind": "legacy_logistic"},
            ) from error
        removed += 1
        legacy_removed += 1
    if legacy_removed:
        intake_actions: list[dict] = []
        try:
            surveyed = live_base.intake_candidate_tiles(
                client, surface, ore_output,
            )
            candidates = list(dict.fromkeys([
                ore_output, *(surveyed or ()),
            ]))
        except Exception:
            candidates = [ore_output]
        seen: set[Point] = set()
        directions = ((0.0, -1.0), (0.0, 1.0),
                      (-1.0, 0.0), (1.0, 0.0))
        for anchor in candidates:
            standing = live_base.entity_at(client, surface, anchor)
            if (
                standing is not None
                and standing.get("name") == "passive-provider-chest"
                and anchor not in seen
            ):
                intake_actions.append({
                    "action_type": "remove_entity",
                    "entity": "passive-provider-chest",
                    "position": {"x": anchor[0], "y": anchor[1]},
                })
                seen.add(anchor)
            for dx, dy in directions:
                inserter = (anchor[0] + dx, anchor[1] + dy)
                chest = (anchor[0] + 2 * dx, anchor[1] + 2 * dy)
                standing_inserter = live_base.entity_at(
                    client, surface, inserter,
                )
                standing_chest = live_base.entity_at(client, surface, chest)
                if not (
                    standing_inserter is not None
                    and standing_inserter.get("type") == "inserter"
                    and standing_chest is not None
                    and standing_chest.get("name") == "passive-provider-chest"
                ):
                    continue
                for position, entity in (
                    (inserter, standing_inserter["name"]),
                    (chest, "passive-provider-chest"),
                ):
                    if position in seen:
                        continue
                    intake_actions.append({
                        "action_type": "remove_entity",
                        "entity": entity,
                        "position": {"x": position[0], "y": position[1]},
                    })
                    seen.add(position)
        if intake_actions:
            intake_plan = {
                "surface": surface,
                "force": force,
                "phases": [{
                    "name": f"retire_{ore}_logistic_intake",
                    "actions": intake_actions,
                }],
            }
            try:
                retire_entities_via_bots(
                    client, bridge, surface, force, intake_plan,
                    f"legacy_{ore}_logistic_intake", emit,
                )
            except RecoverableRetirementStorageWait:
                raise
            except RecoverableRetirementError as error:
                raise StuckError(
                    str(error), code="starter_deconstruction_failed",
                    classification="bug", state="retiring",
                    details={
                        "recipe": recipe,
                        "starter_kind": "legacy_logistic_intake",
                    },
                ) from error
        emit(
            f"BOOTSTRAP SWAP COMPLETE: direct {recipe} refinery is healthy; "
            f"recovered {legacy_removed} legacy requester cell(s) and their recognized "
            "mine-side logistic intake"
        )
    return removed


def direct_starter_retirement_plan(lifecycle: BootstrapDistrictState) -> dict:
    """Regenerate the exact targets from the persisted retirement intent."""
    geometry = lifecycle.starter_geometry
    assert geometry is not None
    x, y = geometry["drill_position"]
    return retire_direct_smelter_plan(
        lifecycle.recipe, lifecycle.ore, (float(x), float(y)),
        str(geometry["output_direction"]), pole_side=int(geometry["pole_side"]),
        retain_provider=bool(lifecycle.retained_providers),
    )


def _finish_direct_starter_retirement(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    lifecycle: BootstrapDistrictState, emit: Callable[[str], None],
) -> int:
    """Resume the persisted exact teardown and release on native absence.

    Operation sessions order the owned starter as one storage-proven batch.
    A persisted retained provider is maintained separately.
    """
    assert _BOOTSTRAP_DISTRICT_LEDGER is not None and lifecycle.starter_geometry
    recipe, ore = lifecycle.recipe, lifecycle.ore
    geometry = lifecycle.starter_geometry
    drill = (float(geometry["drill_position"][0]), float(geometry["drill_position"][1]))
    direction, pole_side = str(geometry["output_direction"]), int(geometry["pole_side"])
    # Restart-safe: the persisted lifecycle says whether a provider was retained.
    plan = direct_starter_retirement_plan(lifecycle)
    plan["surface"], plan["force"] = surface, force
    operation_session = getattr(bridge, "operation_invocations", None) is not None
    try:
        retire_entities_via_bots(
            client, bridge, surface, force, plan, f"direct_{recipe}_starter", emit,
            await_completion=not operation_session,
            wait_for_provider_drain=not operation_session,
            require_storage_room=operation_session,
        )
    except RecoverableRetirementStorageWait as error:
        # Keep the measured storage shortfall typed for the selected operation;
        # the persisted geometry makes the later retry exact.
        emit(f"BOOTSTRAP RETIRE DEFERRED: {error}")
        raise
    except RecoverableRetirementPending as error:
        emit(
            f"BOOTSTRAP RETIRE PENDING: {error}; the persisted {recipe} teardown "
            "resumes next pass"
        )
        consume_wait(f"{recipe}_starter_retirement")
        return 0
    except RecoverableRetirementError as error:
        raise StuckError(
            str(error), code="starter_deconstruction_failed",
            classification="bug", state="retiring",
            details={"recipe": recipe, "starter_kind": "direct"},
        ) from error
    starter_poles = [
        (
            str(action["entity"]),
            (float(action["position"]["x"]), float(action["position"]["y"])),
        )
        for action in generate_direct_smelter(
            recipe, ore, drill, direction, pole_side=pole_side,
        )["phases"][0]["actions"]
        if action.get("entity") == "medium-electric-pole"
    ]
    _retire_unused_starter_power_branch(
        client, bridge, surface, force, starter_poles, recipe, emit,
    )
    kept = lifecycle.retained_providers
    emit(
        f"BOOTSTRAP SWAP: {recipe} replacement has delivered output; construction "
        f"bots recovered the direct starter's machinery at {drill}"
        + (f"; its provider at {', '.join(map(str, kept))} stays until drained" if kept else "")
    )
    try:
        _BOOTSTRAP_DISTRICT_LEDGER.mark_released(recipe)
    except BootstrapLifecycleError as error:
        raise _bootstrap_lifecycle_stuck(recipe, error) from error
    emit(f"BOOTSTRAP DISTRICT: {recipe} pioneer absence verified; lifecycle released")
    if recipe in {"iron-plate", "copper-plate"}:
        _release_metal_starter_limits_if_complete(client, surface, force)
    return 1


_STARTER_PROVIDER_CHEST = "passive-provider-chest"
# Run-local reclaim markers (cleared by initialize_operation_runtime); the
# ledger remains the durable source of retained providers.
# Retained providers whose reclaim was ordered; absence afterwards is the reclaim.
_STARTER_PROVIDER_RECLAIM_ORDERED: dict[Point, str] = {}
_STARTER_PROVIDER_LAST_NOTE: dict[Point, str] = {}


def _reclaim_retained_starter_providers(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    state: BootstrapDistrictState, emit: Callable[[str], None],
) -> int:
    """Reclaim a retired starter's provider once empty and storage has proven room.

    Nonempty providers stay on the network: early reclaim under chest pressure
    is a policy heuristic, not part of this deterministic safety port. Reclaim
    is ordered without waiting; a later pass records it when the chest is gone.
    """
    ledger = _BOOTSTRAP_DISTRICT_LEDGER
    assert ledger is not None
    reclaimed = 0

    def note(position: Point, message: str) -> None:
        if _STARTER_PROVIDER_LAST_NOTE.get(position) != message:
            _STARTER_PROVIDER_LAST_NOTE[position] = message
            emit(message)

    for position in state.retained_providers:
        observed = live_base.entity_signatures_at(
            client, surface, force, [position],
        ).get(position, {"name": "NONE"})["name"]
        if observed != _STARTER_PROVIDER_CHEST:
            reason = _STARTER_PROVIDER_RECLAIM_ORDERED.pop(position, None)
            ledger.reclaim_retained_provider(
                state.recipe, position,
                f"retained_provider_reclaimed_{reason}" if reason else "retained_provider_absent",
            )
            _STARTER_PROVIDER_LAST_NOTE.pop(position, None)
            emit(
                f"BOOTSTRAP PROVIDER: {state.recipe} starter provider at {position} "
                + (f"reclaimed ({reason})" if reason else f"is gone (now {observed}); no longer retained")
            )
            reclaimed += 1
            continue
        if position in _STARTER_PROVIDER_RECLAIM_ORDERED:
            continue
        held = sum(live_base.chest_contents(client, surface, position).values())
        if held:
            note(position, f"BOOTSTRAP PROVIDER: keeping {state.recipe} starter provider at "
                           f"{position} while it drains ({held} item(s) left)")
            continue
        room = live_base.teardown_storage_room(
            client, surface, force, [(_STARTER_PROVIDER_CHEST, position)],
        )
        if room is None or room[1] < room[0]:
            note(position, f"BOOTSTRAP PROVIDER: keeping {state.recipe} starter provider at "
                           f"{position} (drained); logistic storage has "
                           f"{'no proven covering network' if room is None else f'{room[1]} empty stack(s) for {room[0]}'}")
            continue
        plan = {"surface": surface, "force": force, "phases": [{
            "name": f"reclaim_{state.recipe}_starter_provider",
            "actions": [{"action_type": "remove_entity", "entity": _STARTER_PROVIDER_CHEST,
                         "position": {"x": position[0], "y": position[1]}}],
        }]}
        try:
            retire_entities_via_bots(
                client, bridge, surface, force, plan,
                f"{state.recipe}_starter_provider", emit, timeout=0.0,
            )
        except RecoverableRetirementStorageWait as error:
            note(position, f"BOOTSTRAP PROVIDER: keeping {state.recipe} starter provider "
                           f"at {position} (drained); {error}")
            continue
        except RecoverableRetirementPending:
            pass
        except RecoverableRetirementError as error:
            note(position, f"BOOTSTRAP PROVIDER: reclaim of {state.recipe} starter provider "
                           f"at {position} was rejected ({error}); retrying later")
            continue
        _STARTER_PROVIDER_RECLAIM_ORDERED[position] = "drained"
    return reclaimed


def _maintain_retained_starter_providers(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    emit: Callable[[str], None],
) -> int:
    """Maintenance for already-authorized retirements: reclaim empty providers only."""
    ledger = _BOOTSTRAP_DISTRICT_LEDGER
    if ledger is None or not callable(getattr(client, "command", None)):
        return 0
    try:
        states = ledger.states()
    except (OSError, BootstrapLifecycleError) as error:
        emit(f"BOOTSTRAP PROVIDER: retained provider survey skipped: {error}")
        return 0
    reclaimed = 0
    for state in states:
        if not state.retained_providers:
            continue
        try:
            reclaimed += _reclaim_retained_starter_providers(
                client, bridge, surface, force, state, emit,
            )
        except WorkStateSignal as signal:
            emit(f"BOOTSTRAP PROVIDER: {state.recipe} reclaim deferred: {signal}")
    return reclaimed


def _build_initial_plate_smelter(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    recipe: str, extraction, ore_output: Point, reference_point: Point,
    emit: Callable[[str], None], *, preflight_only: bool = False,
    allow_unfunded_ghosts: bool = False,
) -> Point | None:
    """Build the first modular refinery with one continuous mine-to-ore belt."""
    del reference_point
    plan, foundation, provider, belt_type, belt_tiles = _prepare_initial_refinery(
        client, surface, force, recipe, extraction, ore_output, emit,
        preflight_only=preflight_only,
        allow_unfunded_ghosts=allow_unfunded_ghosts,
    )
    if foundation is not None:
        _place_plate_expansion_foundation(
            client, bridge, surface, force, recipe, foundation, emit,
        )
    plan["surface"], plan["force"] = surface, force
    coverage_plan = {
        "surface": surface, "force": force,
        "phases": [
            action_phase for staged in (
                ([extraction.build_plan] if preflight_only and
                 getattr(extraction, "build_plan", None) is not None else [])
                + [plan]
            ) for action_phase in staged["phases"]
        ],
    }
    if preflight_only:
        # A dry run must not mutate the world: staging coverage ghosts for a
        # plan that is never submitted is exactly the wasted-chain failure this
        # ordering exists to prevent.
        return provider
    _submit(
        client, bridge, surface, plan, f"modular_{recipe}_refinery", emit,
        stage_coverage=lambda: _ensure_plan_construction_coverage(
            client, bridge, surface, force, coverage_plan, emit,
        ),
        allow_unfunded_ghosts=allow_unfunded_ghosts,
    )
    _mark_bootstrap_replacement_submitted(recipe)
    if allow_unfunded_ghosts:
        # The provider chest is a future logistic endpoint, so cover it before
        # the first bot has an item to deliver. A construction-only chain was
        # the reason the furnace block could be built but never supplied.
        ensure_logistic_coverage(
            client, bridge, surface, force, [provider], emit,
        )
        target = max(FURNACES_PER_MODULE, extraction.furnace_count)
        interface = refinery_interfaces(
            target,
            origin_x=extraction.smelter_origin[0],
            origin_y=extraction.smelter_origin[1], variant="basic",
            vertical_mirror=getattr(extraction, "smelter_vertical_mirror", False),
        )
        _ensure_power_anchor_on_generated_network(
            client, bridge, surface, force, interface.power_anchor,
            f"modular refinery for {recipe}", emit,
            reserved_tiles=planned_footprint_tiles(plan),
            refinery=_bootstrap_state(recipe),
        )
        emit(
            f"  BLUEPRINT EARMARK: {recipe} refinery is placed as ghosts; "
            "construction continues while the mall fills the bill"
        )
        return None
    _bring_modular_refinery_up(
        client, bridge, surface, force, recipe, plan,
        FURNACES_PER_MODULE,
        extraction.smelter_origin, emit,
        feed_grace_seconds=transport_grace_seconds(belt_type, belt_tiles),
        variant="basic",
        vertical_mirror=getattr(extraction, "smelter_vertical_mirror", False),
    )
    _require_replacement_provider_coverage(
        client, bridge, surface, force, recipe, provider, emit, reserved_plan=plan,
    )
    _retire_standing_bootstrap_cells(
        client, bridge, surface, force, recipe, extraction.ore,
        ore_output, emit,
    )
    return provider

def _log_mining_expansion(extraction, emit: Callable[[str], None]) -> None:
    """Describe the selected drill phase without inflating the orchestration gate."""
    if extraction.build_plan is None:
        return
    emit(
        f"MINING SYSTEM PHASE: {extraction.system_drill_count_before} -> "
        f"{extraction.system_drill_target} total {extraction.ore} drills; "
        f"building {extraction.drill_count} drill(s) in this batch"
    )
    phase_names = {phase["name"] for phase in extraction.build_plan["phases"]}
    if "shared_belt_batch" in phase_names:
        emit("MINING CAPACITY: filling the current reserved corridor in one batch")
    elif "direct_mine_output" in phase_names:
        emit("MINING CAPACITY: opening the next mine at the current system phase")


def build_mining_stage(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    recipe: str, reference_point: Point, emit: Callable[[str], None], *,
    expand: bool = False, earmark_unfunded: bool = False,
    require_direct: bool = False,
    excluded_drill_positions: tuple[Point, ...] = (),
    dedicated_drill_positions: tuple[Point, ...] = (),
) -> Point:
    """Build or expand one cohesive mine-to-smelter system.

    ``require_direct`` is used while replacing temporary startup production.
    A material shortage must then stay visible to the mall instead of selecting
    another starter.
    """
    ore = LINE_RECIPES[recipe]["ingredients"][0]
    # Retirement is deferred until the replacement mine and refinery are
    # built and healthy. Removing the only live source before prerequisite
    # machines are available can strand the entire supply chain.
    try:
        post_plastic_growth = _post_plastic_extraction_growth(client, surface, force, recipe)
        post_plastic_iron = recipe == "iron-plate" and post_plastic_growth
        belt_type = _essential_belt_type(client, surface, force)
        if (
            post_plastic_iron
            and _production_started(
                client, surface, force, "fast-transport-belt",
            )
        ):
            belt_type = "fast-transport-belt"
        refinery_reserve_furnaces = REFINERY_CAPACITY_SCHEDULES[0][-1]
        if post_plastic_growth:
            existing_line = live_base.find_line(
                client, surface, force, recipe,
                LINE_RECIPES[recipe]["machine"],
            )
            current_furnaces = (
                existing_line.machine_count if existing_line is not None else 0
            )
            next_generation_cap = next(
                (
                    schedule[-1]
                    for schedule in REFINERY_CAPACITY_SCHEDULES
                    if current_furnaces < schedule[-1]
                ),
                None,
            )
            refinery_reserve_furnaces = (
                next_generation_cap
                if next_generation_cap is not None else
                FURNACES_PER_MODULE * math.ceil(
                    max(
                        current_furnaces + FURNACES_PER_MODULE,
                        current_furnaces * 2,
                    ) / FURNACES_PER_MODULE
                )
            )
        bootstrap = _bootstrap_state(recipe)
        # Starter/pioneer drills on the same ore are not part of the district in expand mode either: counted,
        # 8 drills asked the 12-drill phase for 4, which the six-drill prefix cut to 0 (cohort 7: 3,029
        # iron/stone extends returned district_expansion_unbuildable; both successes counted exactly 6).
        if not excluded_drill_positions:
            starter_drills: set[Point] = set()
            pioneer_actions = (
                getattr(bootstrap, "pioneer_actions", ())
                if bootstrap is not None else ()
            )
            if pioneer_actions:
                for a in pioneer_actions:
                    if a.get("entity") == "electric-mining-drill":
                        pos = a.get("position")
                        if pos:
                            starter_drills.add((float(pos["x"]), float(pos["y"])))
            if hasattr(client, "command"):
                try:
                    starter = live_base.direct_plate_starter(
                        client, surface, force, recipe, ore, reference_point,
                    )
                    if starter is not None:
                        starter_drills.add(starter.drill_position)
                        starter_drills.update(starter.additional_drill_positions)
                except Exception:
                    pass
            if starter_drills:
                excluded_drill_positions = tuple(sorted(starter_drills))
        if dedicated_drill_positions:
            excluded_drill_positions = tuple(sorted(set(excluded_drill_positions) | set(dedicated_drill_positions)))
        if recipe == "iron-plate":
            steel_seed_drills = _steel_seed_drill_positions()
            if steel_seed_drills:
                excluded_drill_positions = tuple(sorted(set(excluded_drill_positions) | steel_seed_drills))
        if expand and recipe == "iron-plate" and getattr(bootstrap, "pending_refinery_growth", None):
            provider = _resume_bound_iron_refinery(client, bridge, surface, force, bootstrap, emit)
            UNBACKED_DRAWS.discard(recipe)
            return provider
        if expand and isinstance(bootstrap, BootstrapDistrictState):
            from orchestrator.foundation_capacity import capacity_observations, committed_refinery, foundation_installations

            from orchestrator.operation_invocations import ReadbackRequired

            if not bootstrap.replacement_submitted and bootstrap.lifecycle_state != "pioneer":
                raise ProductionPrerequisiteDeferred(
                    f"{recipe} foundation has not been submitted", code="foundation_installation_wait",
                    state="constructing", details={"recipe": recipe},
                )
            if bootstrap.replacement_submitted and not bootstrap.refinery_growth_target:
                try:
                    progress = foundation_installations(
                        client, [bootstrap], getattr(bridge, "operation_invocations", None),
                    )[recipe]
                except (live_base.TelemetryError, RconError, ReadbackRequired) as error:
                    raise ProductionPrerequisiteDeferred(
                        f"{recipe} installation could not be verified", code="foundation_installation_wait",
                        state="constructing", details={"recipe": recipe},
                    ) from error
                operation_facts.record("foundation_installation", recipe=recipe, **progress)
                if not progress["complete"]:
                    raise ProductionPrerequisiteDeferred(
                        f"{recipe} still needs its existing mine, haul or smelter completed",
                        code="foundation_installation_wait", state="constructing",
                        details={"recipe": recipe, **progress},
                    )
            state = committed_refinery(bootstrap)
            if state is not None:
                target = bootstrap.refinery_growth_target
                if target is None:
                    fact = capacity_observations(client, surface, force, {recipe: state}).get(recipe, {})
                    target = fact.get("smelter_only_target")
                    if fact.get("ore_exceeds_smelting") and target is None:
                        config = active_session_config()
                        if (
                            config is not None
                            and getattr(config, "belt_upgrade_on_saturation", False)
                            and post_plastic_iron
                            and fact.get("output_belt_saturated")
                        ):
                            upgraded = _upgrade_owned_plate_transport(
                                client, bridge, surface, force, recipe, emit,
                            )
                            if upgraded > 0:
                                raise ProductionPrerequisiteDeferred(
                                    f"{recipe} ordered {upgraded} owned transport belt upgrade(s) "
                                    "to lift output belt saturation; awaiting construction bots",
                                    code="refinery_growth_construction_wait",
                                    state="constructing",
                                    details={**fact, "upgraded_belts": upgraded},
                                )
                            fact = {**fact, "needs_fast_belt": True}
                        raise ProductionPrerequisiteDeferred(
                            f"{recipe} has more connected ore than its refinery tier can process",
                            code="refinery_capacity_limit", state="supply_wait", details=fact,
                        )
                if target is not None:
                    return _advance_ordinary_refinery_growth(
                        client, bridge, surface, force, state, target, emit, earmark_unfunded,
                    )
        if expand and post_plastic_iron:
            _upgrade_owned_plate_transport(client, bridge, surface, force, recipe, emit)
        owned_smelter_origin = (
            bootstrap.replacement_origin
            if bootstrap is not None
            and bootstrap.lifecycle_state != "pioneer"
            else None
        )
        owned_smelter_vertical_mirror = False
        if owned_smelter_origin is not None and bootstrap is not None:
            mirrored_provider = refinery_interfaces(
                getattr(bootstrap, "replacement_furnaces", 6),
                origin_x=owned_smelter_origin[0],
                origin_y=owned_smelter_origin[1], variant="basic",
                vertical_mirror=True,
            ).provider
            owned_smelter_vertical_mirror = (
                getattr(bootstrap, "replacement_provider", None)
                == mirrored_provider
            )
        from orchestrator.research_operations import refinery_lab_reservation_tiles

        lab_reserved = frozenset(refinery_lab_reservation_tiles(surface, force))
        power_reserved = (
            frozenset(load_reserved_tiles(bridge.script_output))
            if expand and getattr(bridge, "script_output", None) else frozenset()
        )
        science_belts = frozenset()
        session_config = active_session_config()
        if (expand and session_config and session_config.science_avoid_drill_drop_tiles
                and getattr(bridge, "script_output", None) and getattr(bridge, "episode_id", None)):
            # ops_science_avoid_drill_drop_tiles. Live W7 s206152: the +1315s iron mine batch adopted
            # the electronic-circuit row's iron feed belts on y=-13.5 as its collector and its six
            # drills dropped ore onto them (23 foreign_item_feed, then 8 foreign_belt refusals).
            from orchestrator.dedicated_science import owned_science_layout_tiles
            science_belts = frozenset(owned_science_layout_tiles(bridge))
        extraction = plan_local_extraction(
            client, surface, force, recipe, reference_point, 3,
            belt_type=belt_type, inserter_type=_DEFAULT_INSERTER,
            reuse_existing=not expand,
            belt_stock=live_base.available_items(
                client, surface, force,
            ).get(belt_type, 0),
            excluded_drill_positions=excluded_drill_positions,
            owned_smelter_origin=owned_smelter_origin,
            owned_smelter_vertical_mirror=owned_smelter_vertical_mirror,
            defer_pending_owned_refinery=expand,
            unbounded_growth=post_plastic_growth,
            refinery_reserve_furnaces=refinery_reserve_furnaces,
            route_preflight=(
                live_route_preflight(
                    client, surface, force, belt_type=belt_type,
                    reserved_tiles=lab_reserved,
                )
                if hasattr(client, "command") and owned_smelter_origin is None
                else None
            ),
            observe=emit,
            reserved_refinery_areas=tuple(
                area for (reserved_surface, reserved_force, reserved_recipe), area
                in _REFINERY_SITE_RESERVATIONS.items()
                if (reserved_surface, reserved_force) == (surface, force)
                and reserved_recipe != recipe
            ),
            reserved_tiles=power_reserved,
            siting_exclusions=lab_reserved,
            link_route=(
                live_collector_link(client, surface, force, belt_type=belt_type)
                if expand and hasattr(client, "command") else None
            ),
            **({"protected_tiles": science_belts} if science_belts else {}),
        )
    except (
        stage_extraction.PendingSystemDeferred,
        stage_extraction.DistrictExpansionUnbuildable,
    ) as error:
        # The system serving this demand is still being built -- bots need
        # minutes, not another system. Ending the run here is how the landfill
        # mission died: the second survey under-counted a half-built mine,
        # opened a duplicate system, and its preflight collided with the
        # first system's own ore bridge. An unbuildable district is terminal
        # for this checkpoint and keeps its own code, so it is not waited on.
        label = ("PLATE SYSTEM PENDING" if error.state == "constructing"
                 else "DISTRICT UNBUILDABLE")
        emit(f"{label}: {error}")
        raise ProductionPrerequisiteDeferred(
            str(error), code=error.code, classification=error.classification,
            state=error.state, details=error.details,
        ) from error
    except ValueError as error:
        raise StuckError(str(error)) from error
    reserved_area = getattr(extraction, "smelter_reserved_area", None)
    if reserved_area is not None:
        _REFINERY_SITE_RESERVATIONS[(surface, force, recipe)] = (
            reserved_area
        )
    if not expand:
        starved = False
        ore_short = False
        line = None
        try:
            line = live_base.find_line(
                client, surface, force, recipe,
                LINE_RECIPES[recipe]["machine"],
            )
            positions = set(_refinery_machine_positions(
                client, surface, force, recipe, line,
                extraction.smelter_origin, emit,
            ))
            if len(positions) >= FURNACES_PER_MODULE:
                statuses = live_base.entity_statuses(
                    client, surface, sorted(positions),
                )
                working = sum(
                    1 for state in statuses.values()
                    if state == "working"
                )
                starved = working <= len(positions) // 4
                # A half-fed multi-ore module never trips the starvation
                # heuristic above, yet its mine cannot feed it at any drill
                # phase the ladder reaches on machine parity (2026-09-03:
                # stone ran 3/6 fed indefinitely). Ore-rate math names it.
                ore_short = mine_short_of_furnace_appetite(
                    recipe, extraction.drill_count, len(positions),
                    extraction.mining_productivity_bonus,
                )
        except Exception:  # survey unavailable (dry harness): guard passes
            starved = False
            ore_short = False
        if starved or ore_short:
            if _repair_unpowered_existing_mine(
                client, bridge, surface, force, extraction,
                extraction.ore_output, recipe, emit,
            ):
                raise ProductionPrerequisiteDeferred(
                    f"{recipe} mine power was repaired; waiting for ore delivery",
                    code="mine_power_repair_wait",
                    classification="bug",
                    state="power_wait",
                    details={"recipe": recipe, "ore": extraction.ore},
                )
            resuming_provisioning = (
                bootstrap is not None
                and bootstrap.lifecycle_state == "provisioning"
            )
            if (
                line is None or getattr(line, "produced_count", 1) == 0
            ) and not resuming_provisioning:
                emit(
                    f"  REFINERY STARTUP PENDING: {recipe} has {working}/"
                    f"{len(positions)} furnace(s) fed but no completed plates; "
                    "holding this district for power/transport repair instead of "
                    "opening another mine phase"
                )
                raise ProductionPrerequisiteDeferred(
                    f"{recipe} direct refinery has not produced yet",
                    code="refinery_first_output_wait",
                    state="producing",
                    details={"recipe": recipe},
                )
            if resuming_provisioning:
                emit(
                    f"BOOTSTRAP DISTRICT: resuming {recipe} replacement at "
                    f"its reserved origin {bootstrap.replacement_origin}"
                )
            else:
                # Coherence before growth: drills the live refinery cannot
                # eat (at live productivity and the recipe's own ore ratio)
                # are idle steel in the ground. When the mine already covers
                # its furnaces plus one lookahead row, the unfed furnaces
                # want transport/power repair or more furnaces -- not more
                # drills -- so fall through to cohesion below instead of
                # extending the mine (2026-09-04: 12 iron drills behind 6
                # furnaces while the refinery waited on oil-gated furnaces).
                coherent_cap = coherent_drill_cap(
                    recipe, len(positions),
                    extraction.mining_productivity_bonus,
                )
                if extraction.drill_count >= coherent_cap:
                    emit(
                        f"  MINE COHERENCE: {recipe} mine holds "
                        f"{extraction.drill_count} drill(s) for "
                        f"{len(positions)} furnace(s) (cap {coherent_cap}); "
                        "growing the refinery instead of the mine"
                    )
                else:
                    # A standing refinery that is mostly UNFED is an ore-supply
                    # problem, not a capacity one (live run 15 built 24 stone
                    # furnaces fed for three). User standard: keep the proper module
                    # and grow ITS OWN mine instead -- one more drill row behind the
                    # existing line feeds what the furnaces already draw.
                    emit(
                        f"  ORE STARVATION: {recipe} refinery runs at "
                        f"{working}/{len(positions)} furnace(s) fed -- expanding its "
                        "own mine by one phase instead of adding capacity"
                    )
                    return build_mining_stage(
                        client, bridge, surface, force, recipe,
                        reference_point, emit, expand=True,
                        excluded_drill_positions=excluded_drill_positions,
                    )
    if (
        not expand
        and bootstrap is not None
        and bootstrap.lifecycle_state == "provisioning"
        and getattr(bootstrap, "replacement_submitted", False)
    ):
        return _reconcile_submitted_bootstrap_replacement(
            client, bridge, surface, force, bootstrap, emit,
        )
    existing_smelter, cohesive_target = _cohesive_smelter_target(
        client, surface, force, recipe, extraction, expand, emit,
    )
    if expand and existing_smelter is None:
        raise ProductionPrerequisiteDeferred(
            f"{recipe} expansion has no recoverable managed refinery; refusing to "
            "expand its mine ahead of the refinery"
        )
    if (recipe == "iron-plate" and cohesive_target is not None
            and _session_lever("pole_preserving_iron_growth")):
        existing_smelter = _committed_refinery_state(recipe, existing_smelter, cohesive_target)
    bootstrap_cap = BOOTSTRAP_FURNACE_CAPS.get(recipe)
    planned_furnaces = (
        cohesive_target
        if cohesive_target is not None
        else getattr(extraction, "furnace_count", 0)
    )
    if (
        bootstrap_cap is not None
        and planned_furnaces > bootstrap_cap
        and not _electric_furnace_producer_started(client, surface, force)
        and not (
            recipe == "iron-plate"
            and _independent_mall_ready(client, surface, force)
        )
    ):
        headroom = _bootstrap_furnace_headroom(
            client, surface, force, recipe, bootstrap_cap, planned_furnaces,
            existing_smelter.furnace_count if existing_smelter is not None else 0,
        )
        if planned_furnaces > headroom:
            emit(
                f"BOOTSTRAP FURNACE CAP: deferring {recipe} expansion at "
                f"{headroom} furnace(s) until electric-furnace production is working "
                f"(cohesive target {planned_furnaces})"
            )
            raise ProductionPrerequisiteDeferred(
                f"{recipe} expansion waits for electric-furnace production after "
                f"the {headroom}-furnace bootstrap cap",
                code="electric_furnace_supply_wait",
                state="supply_wait",
                details={
                    "recipe": recipe,
                    "bootstrap_cap": bootstrap_cap,
                    "planned_furnaces": planned_furnaces,
                },
            )
    foundation = None
    managed_growth = (cohesive_target is not None and isinstance(bootstrap, BootstrapDistrictState)
                      and bootstrap.replacement_submitted and cohesive_target > bootstrap.replacement_furnaces)
    if cohesive_target is not None:
        try:
            foundation = _assert_atomic_plate_expansion_affordable(
                client, surface, force, recipe, extraction, existing_smelter,
                cohesive_target, emit,
                allow_unfunded_ghosts=earmark_unfunded,
                **({"bridge": bridge} if managed_growth else {}),
            )
        except StuckError as error:
            if (error.code != "managed_extension_infrastructure_conflict"
                    and "refinery extension intersects real infrastructure" not in str(error)):
                raise
            smaller_provider = _try_smaller_iron_refinery(
                client, bridge, surface, force, existing_smelter, extraction, cohesive_target,
                excluded_drill_positions, error, emit,
            )
            if smaller_provider is not None:
                UNBACKED_DRAWS.discard(recipe)
                return smaller_provider
            if managed_growth:
                _BOOTSTRAP_DISTRICT_LEDGER.bind_ordinary_refinery_growth(recipe, cohesive_target)
            raise ProductionPrerequisiteDeferred(
                str(error), details={**error.details, "refusal_code": error.code},
            ) from error
    if managed_growth:
        # The mine is reconsidered against installed capacity after cutover.
        return _advance_ordinary_refinery_growth(
            client, bridge, surface, force, existing_smelter, cohesive_target, emit, earmark_unfunded,
        )
    if expand:
        _log_mining_expansion(extraction, emit)
    emit(
        f"{extraction.drill_count} drill(s) feed {extraction.furnace_count} "
        f"separate {recipe} furnace(s); mining productivity "
        f"is +{extraction.mining_productivity_bonus:.0%}"
    )
    ore_output = extraction.ore_output
    emit(
        f"{recipe} refinery flow is {extraction.smelter_flow_direction}bound"
        f"{' with a vertical mirror' if getattr(extraction, 'smelter_vertical_mirror', False) else ''}: "
        f"input faces mine output {ore_output}; output favors downstream "
        f"reference {reference_point}"
    )

    if foundation is not None:
        _place_plate_expansion_foundation(
            client, bridge, surface, force, recipe, foundation, emit,
        )
    if cohesive_target is None:
        try:
            _build_initial_plate_smelter(
                client, bridge, surface, force, recipe, extraction, ore_output,
                reference_point, emit, preflight_only=True,
                allow_unfunded_ghosts=earmark_unfunded,
            )
        except StuckError as error:
            # Genuinely foreign infrastructure at the surveyed site is not a
            # material shortage: queuing its bill as a mall demand livelocked
            # the whole run on transport-belt the base could never afford.
            # Defer instead -- prep retries when demand rises, and the stall
            # report names the exact tiles.
            if "intersects real infrastructure" not in str(error):
                raise
            raise ProductionPrerequisiteDeferred(str(error)) from error
        except MaterialShortage as error:
            # Before the direct starter exists, belts made from this same plate
            # are circular. The startup path normally prevents reaching this
            # fallback; it remains restart-safe for a cold interrupted pass.
            if not _cold_start_belt_shortage(client, surface, force, recipe, error):
                raise
            emit(
                f"  PLATE BOOTSTRAP PENDING: {error.required} short for the "
                "first system; the mine still builds and the one-drill "
                "direct starter follows this pass"
            )
    if cohesive_target is not None:
        # The mine and smelter deltas were preflighted together above. Submit
        # the harmless mine growth before waiting on refinery growth ghosts;
        # otherwise `_extend_plate_smelter` raises its construction wait and
        # the old provider stays live while the six new drills are never
        # placed.  Extra ore can safely queue on the old output adapter, while
        # the destructive End/provider cutover still remains behind growth.
        _submit_mining_plan(
            client, bridge, surface, force, extraction, ore_output, emit,
            allow_unfunded_ghosts=earmark_unfunded,
        )
        provider = _extend_plate_smelter(
            client, bridge, surface, force, recipe, existing_smelter,
            cohesive_target, ore_output, emit,
            allow_unfunded_ghosts=earmark_unfunded,
        )
    else:
        _submit_mining_plan(
            client, bridge, surface, force, extraction, ore_output, emit,
            allow_unfunded_ghosts=earmark_unfunded,
        )
        try:
            provider = _build_initial_plate_smelter(
                client, bridge, surface, force, recipe, extraction, ore_output,
                reference_point, emit,
                allow_unfunded_ghosts=earmark_unfunded,
            )
        except StuckError as error:
            if "intersects real infrastructure" not in str(error):
                raise
            raise ProductionPrerequisiteDeferred(str(error)) from error
        except MaterialShortage as error:
            if not _cold_start_belt_shortage(client, surface, force, recipe, error):
                raise
            if require_direct:
                raise
            provider = _bootstrap_direct_plate_line(
                client, bridge, surface, force, recipe, reference_point, emit,
            )
    try:
        retire_depleted_mines(
            client, bridge, surface, force, ore, reference_point, emit,
        )
    except WorkStateSignal:
        raise
    except RuntimeError as error:
        raise StuckError(str(error)) from error
    # The plate line now exists (or its bootstrap cell does): an earlier pass
    # may have recorded this recipe as an unbacked draw when nothing produced
    # it. A stale entry would keep telling every later stall report that
    # nothing makes it -- observed live on a saturated copper provider.
    UNBACKED_DRAWS.discard(recipe)
    return provider


def _advance_ordinary_refinery_growth(client, bridge, surface, force, state, target, emit, earmark):
    """Bind the ordinary target before funding or construction can yield."""
    _BOOTSTRAP_DISTRICT_LEDGER.bind_ordinary_refinery_growth(state.recipe, target)
    provider = _extend_plate_smelter(
        client, bridge, surface, force, state.recipe, state, target, state.interfaces.ore_inputs[0], emit,
        allow_unfunded_ghosts=earmark,
    )
    UNBACKED_DRAWS.discard(state.recipe)
    return provider


def _record_standing_direct_plate_starter(
    bridge: GameBridge, recipe: str, ore: str, plan: dict,
) -> None:
    """Recover the old coverage-wait gap only from this episode's exact acknowledgement."""
    ledger = _BOOTSTRAP_DISTRICT_LEDGER
    state = _bootstrap_state(recipe)
    invocations = getattr(bridge, "operation_invocations", None)
    if (
        ledger is not None and state is not None
        and state.has_unsubmitted_foundation_pioneer
        and getattr(invocations, "episode_id", None) == state.episode_id
        and (plan["surface"], plan["force"]) == (state.surface, state.force)
    ):
        from orchestrator.operation_invocations import acknowledged_layout

        for entry in invocations.returned_plans(
            include_operation=True, phase_prefixes=(f"direct_{recipe}_starter",),
        ):
            if (
                entry["operation"] == "starter"
                and entry["params"].get("recipe") == recipe
                and entry["plan"] == plan
                and acknowledged_layout(entry["report"])
            ):
                try:
                    ledger.recover_acknowledged_direct_pioneer(
                        recipe, ore, _placement_actions(plan),
                    )
                except BootstrapLifecycleError as error:
                    raise _bootstrap_lifecycle_stuck(recipe, error) from error
                return
    _record_bootstrap_pioneer(recipe, ore, plan)


def _serve_direct_plate_starter(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    recipe: str, ore: str, starter: live_base.DirectPlateStarter,
    emit: Callable[[str], None], reference_point: Point, *, submit: bool,
) -> Point:
    """Build or service the removable direct drill -> furnace starter."""
    drill_count = 2 if recipe in {"iron-plate", "stone-brick"} else 1
    furnace_count = 2 if recipe == "iron-plate" else 1
    positions = direct_smelter_positions(
        starter.drill_position, starter.output_direction,
        pole_side=starter.pole_side,
        drill_count=drill_count,
        furnace_count=furnace_count,
    )
    plan = generate_direct_smelter(
        recipe, ore, starter.drill_position, starter.output_direction,
        pole_side=starter.pole_side,
    )
    plan["surface"], plan["force"] = surface, force
    if not submit:
        _record_standing_direct_plate_starter(bridge, recipe, ore, plan)
    elif _bootstrap_state(recipe) is not None:
        # A new site may not overwrite an existing pioneer or recreate a released one.
        _record_bootstrap_pioneer(recipe, ore, plan)
    # The fixed mall grid reserves every planned slot, dense-bank module and
    # shared substation long before they exist. Covering and powering the first
    # starter must dodge that same shared reservation, or an initial roboport or
    # pole hop lands on a future mall slot (live 2026-10-10: a roboport ghost at
    # (40,26) intersected the north quad). Union the grid with the starter's own
    # footprint so every coverage/power callback sees one reservation.
    reserved_tiles = (
        mall_grid_reserved_tiles(reference_point) | planned_footprint_tiles(plan)
    )
    if submit:
        # Stage construction service and connect the local pole island while
        # the complete future footprint is still known and clear. The starter
        # blueprint follows only after those dependencies are usable.
        if hasattr(client, "command"):
            # Claim the starter's own poles before its extra bridge spends
            # construction stock; otherwise staging power first can consume
            # the exact two anchors the stone blueprint still needs.
            assert_affordable(
                client, surface, force, plan, f"direct_{recipe}_starter",
                emit, reserve_project=True,
            )
            # A remote starter's bridge is bot-built too. Give every future
            # chain hop construction coverage before extend_power waits for
            # those poles; deferring coverage to blueprint submission leaves
            # out-of-range terminal poles unable to dispatch forever.
            _ensure_plan_construction_coverage(
                client, bridge, surface, force, plan, emit,
                reserved_tiles=reserved_tiles,
            )
            if not extend_power(
                client, bridge, surface, force, positions["power"], emit,
                reserved_tiles=reserved_tiles,
                avoid_resources=False,
            ):
                raise StuckError(
                    f"direct {recipe} starter cannot stage generated power beside "
                    f"its planned anchor at {positions['power']}"
                )
        _submit(
            client, bridge, surface, plan, f"direct_{recipe}_starter", emit,
            stage_coverage=lambda: _ensure_plan_construction_coverage(
                client, bridge, surface, force, plan, emit,
                reserved_tiles=reserved_tiles,
            ),
        )
        # Acknowledged ghosts own this site even when bring-up has to wait.
        _record_bootstrap_pioneer(recipe, ore, plan)
    else:
        _ensure_power_anchor_on_generated_network(
            client, bridge, surface, force, positions["power"],
            f"direct {recipe} starter", emit,
            reserved_tiles=reserved_tiles,
        )
    area = _plan_area(plan, padding=10.0)
    machines = [
        positions[key] for key in (
            "drill", "secondary_drill", "furnace", "secondary_furnace",
        ) if key in positions
    ]
    bring_stage_up(
        client, bridge, surface, force, f"direct starter for {recipe}",
        starter.drill_position, area, positions["power"], machines, emit,
        logistic_chest_positions=[positions["provider"]],
    )
    # Pre-build supply coverage is not evidence that the built pole island
    # joined the grid. Check every actual anchor after construction, including
    # the second stone/iron pole, before accepting machine/output health.
    if hasattr(client, "command"):
        for phase in plan["phases"]:
            for action in phase["actions"]:
                if action.get("entity") != "medium-electric-pole":
                    continue
                point = action["position"]
                _ensure_power_anchor_on_generated_network(
                    client, bridge, surface, force, (point["x"], point["y"]),
                    f"direct {recipe} starter", emit,
                    reserved_tiles=reserved_tiles,
                )
    stuck = _diagnose_machines(
        client, surface, machines, emit, bridge=bridge, force=force,
        grace_seconds=60.0,
    )
    if stuck:
        raise StuckError(f"direct starter for {recipe} built but not healthy: {stuck}")
    UNBACKED_DRAWS.discard(recipe)
    return positions["provider"]


def _bootstrap_direct_plate_line(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    recipe: str, reference_point: Point, emit: Callable[[str], None],
) -> Point:
    """Ensure one local direct plate or brick starter without bots or belts."""
    global _STARTUP_METAL_STARTERS_OBSERVED
    ore = LINE_RECIPES[recipe]["ingredients"][0]
    standing = live_base.direct_plate_starter(
        client, surface, force, recipe, ore, reference_point,
    )
    if standing is not None:
        if recipe in {"iron-plate", "copper-plate"}:
            _STARTUP_METAL_STARTERS_OBSERVED = True
        emit(
            f"  PLATE STARTER: reusing the direct {recipe} stack at "
            f"{standing.drill_position}"
        )
        return _serve_direct_plate_starter(
            client, bridge, surface, force, recipe, ore, standing, emit,
            reference_point, submit=False,
        )
    site = live_base.direct_plate_starter_site(
        client, surface, force, ore, reference_point,
    )
    if site is None:
        raise StuckError(
            f"no legal direct {recipe} starter fits on a {ore} patch within "
            "the local search radius"
        )
    drill_count = 2 if recipe in {"iron-plate", "stone-brick"} else 1
    furnace_count = 2 if recipe == "iron-plate" else 1
    emit(
        f"PLATE STARTER: {recipe} begins with {drill_count} drill(s) feeding "
        f"{furnace_count} furnace(s) "
        f"directly at {site.drill_position}; no belts, requesters, or bot haul"
    )
    if recipe in {"iron-plate", "copper-plate"}:
        _STARTUP_METAL_STARTERS_OBSERVED = True
    return _serve_direct_plate_starter(
        client, bridge, surface, force, recipe, ore, site, emit,
        reference_point, submit=True,
    )


# A plate refinery's bill is belts AND the inserters that feed its furnaces --
# both are made FROM this very plate. Splitters ride the same belt network
# and join the circle on the first foundation (2026-09-04: mall-first opening
# died at +6s on 123 belts + 3 splitters with zero belt stock because the
# splitter shortfall was not recognized as circular). On a cold base any of
# these shortfalls is unaffordable forever even with perfect mall behaviour:
# the demand for the system's own inputs feeding back into itself.
_BOOTSTRAP_CIRCULAR_ENTITIES = frozenset({
    "transport-belt", "underground-belt",
    "fast-transport-belt", "fast-underground-belt",
    "express-transport-belt", "express-underground-belt",
    "splitter", "fast-splitter", "express-splitter",
    "inserter", "fast-inserter", "bulk-inserter", "stack-inserter",
})


def _cold_start_belt_shortage(
    client: RconClient, surface: str, force: str, recipe: str,
    error: Exception,
) -> bool:
    """Whether the FIRST plate system predates direct starter production.

    Only then may the one-drill direct starter absorb a circular belt/inserter
    shortage. Once one furnace exists, the complete system's bill must remain
    visible. A legacy requester cell counts as cold solely so an old save can
    migrate through the direct starter instead of creating another cell."""
    if recipe not in ("iron-plate", "copper-plate"):
        return False
    required = getattr(error, "required", None)
    if not required or not set(required).issubset(_BOOTSTRAP_CIRCULAR_ENTITIES):
        return False
    line = live_base.find_line(
        client, surface, force, recipe, LINE_RECIPES[recipe]["machine"],
    )
    if line is None:
        return True
    positions = getattr(line, "machine_positions", None)
    return positions is not None and (
        logistic_smelter_origin(positions) is not None
    )


def _essential_belt_type(
    client: RconClient, surface: str, force: str,
) -> str:
    """Belt tier for the FIRST mine/refinery systems.

    The cold-start mall produces regular belts. Selecting fast belts from a
    partial starter stock made the copper foundation demand 126 fast belts
    while the fast-belt producer was intentionally gated, even after regular
    belt production was healthy. Tier upgrades belong after both foundations.
    """
    del client, surface, force
    return _DEFAULT_BELT


def _upgrade_owned_plate_transport(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    recipe: str, emit: Callable[[str], None],
) -> int:
    """Upgrade exact controller-owned plate transport from held fast stock.

    Ownership comes from the bootstrap district ledger; no area scan is used,
    so neighboring user infrastructure cannot be captured by an upgrade order.
    The operation is opportunistic and may upgrade a subset while production
    replenishes the fast-tier construction reserve.
    """
    from orchestrator.foundation_capacity import REFINERY_BELT_UPGRADES

    state = _bootstrap_state(recipe)
    if state is None or not hasattr(client, "command"):
        return 0
    owned = (*state.transport_actions, *state.replacement_actions)
    stock = live_base.available_items(client, surface, force)
    upgraded = 0
    for source, target in REFINERY_BELT_UPGRADES.items():
        if not _production_started(client, surface, force, target):
            continue
        positions = []
        for action in owned:
            if action.get("entity") != source or "position" not in action:
                continue
            position = (
                float(action["position"]["x"]),
                float(action["position"]["y"]),
            )
            standing = live_base.entity_at(client, surface, position)
            if standing is not None and standing.get("name") == source:
                positions.append(position)
        available = max(0, int(stock.get(target, 0)) - UPGRADE_RESERVE)
        selected = positions[:available]
        if not selected:
            continue
        block = f"owned-{recipe}-{source}-to-{target}"
        plan = entity_upgrade_plan(selected, source=source, target=target)
        for action in plan["actions"]:
            action["block"] = block
        authorization = {
            "approved_actions": ["apply_upgrades"],
            "denied_actions": [],
            "scope_limits": {
                "max_count": len(selected),
                "block_filter": [block],
            },
            "authorization_timestamp": datetime.now(timezone.utc).isoformat(),
            "authorization_source": "policy",
        }
        report = load_json(bridge.execute_upgrade_plan(
            authorization, plan, surface=surface, force=force,
        ))
        failed = [
            action for action in report.get("actions", ())
            if action.get("status") not in {"success", "skipped"}
        ]
        if failed:
            raise StuckError(
                f"Owned {recipe} transport upgrade {source} -> {target} "
                f"rejected {len(failed)}/{len(selected)} exact order(s)",
                code="plate_transport_upgrade_rejected",
                classification="bug",
                details={"recipe": recipe, "failures": failed},
            )
        upgraded += len(selected)
        stock[target] = int(stock.get(target, 0)) - len(selected)
        emit(
            f"  IRON TRANSPORT UPGRADE: ordered {len(selected)} exact owned "
            f"{source} -> {target} replacement(s)"
        )
    return upgraded


_GENERATION_CHECK_INTERVAL_TICKS = 1800  # 30s of game time between grid checks

# Before advanced circuits, one gear anchor, one cable anchor, and two
# demand-driven rotating slots form the opening bank. The pool grows to eight
# slots as demand rises. Once all three plate mines have six drills and
# demand plus the seed reserve are funded, reserved dense modules expand
# that bank to twelve without moving the first mine's mall or
# consuming six new requesters. Advanced-circuit production still releases
# the independent mall completely.
_PRE_ADVANCED_CIRCUIT_MALL_SLOT_TARGET = 8
_DENSE_MALL_EXPANSION_TRIGGER_SLOTS = 4
_POST_STARTER_FULL_STACK_BATCH_ITEMS = frozenset({
    *BULK_CONSTRUCTION_ITEMS,
    "electronic-circuit",
})
# Lever A (``Settings.ops_ac_loan_unlocks_slots``, default off; the ops runner
# arms it from the ops-ac-loan-unlocks-slots variant).  A COMPLETED
# advanced-circuit bootstrap loan -- the finite borrowed seed crafted and
# delivered its bill -- counts as "AC production started" for the slot-cap
# decision ONLY.  Production-capability semantics elsewhere are unchanged: a
# finite seed still supplies a bill, not standing capability
# (``_production_started`` keeps returning finite borrowers only).  Cohort
# laya-integration-tip-c3-120-20261117 reached C6a in 35/108 and C6 in 0/108
# runs because every AC came from a loan, so the consumer cell that would
# reach C6 could never claim a slot under this cap.
_AC_LOAN_UNLOCKS_MALL_SLOTS = False
#: Durable record that this run's AC bootstrap seed delivered its bill.  The
#: loan tag itself is released on fulfillment, so the slot-cap decision needs
#: this latch to keep counting the completed loan after the cell is restored.
_AC_BOOTSTRAP_SEED_DELIVERED = False


def _completed_ac_bootstrap_loan(
    client: RconClient, surface: str, force: str,
) -> bool:
    """Whether a finite AC bootstrap seed has crafted and delivered its bill.

    Delivery follows the loan's own AC fulfillment rule: spendable stock at or
    above the loan's target count, so output still inside the borrowed machine
    or locked in requester WIP does not count.  The latch is set where loan
    execution observes that fulfillment (``_bootstrap_loan_step_decision``);
    the live-loan survey below also covers the window between delivery and the
    release pass.
    """
    if _AC_BOOTSTRAP_SEED_DELIVERED:
        return True
    if not hasattr(client, "command"):
        return False
    try:
        loans = active_bootstrap_loans(client, surface, force)
        stock = _transferable_or_available_stock(client, surface, force)
    except Exception:
        return False
    return any(
        loan.target_item == "advanced-circuit"
        and int(stock.get("advanced-circuit", 0)) >= loan.target_count
        for loan in loans
    )


@dataclass(frozen=True)
class MallSlotBudget:
    """One observation of the bootstrap mall's slot budget.

    ``independent``: advanced circuits released the per-item demand mall
    (None: the survey failed).  ``unlimited``: no bootstrap slot cap applies
    (None: unknown, only from an unknown-preserving read).  ``cap``: the slot
    cap, or None when slots are unlimited or unknown.
    """

    independent: bool | None
    unlimited: bool | None
    cap: int | None


def observe_mall_slot_budget(
    client: RconClient, surface: str, force: str, *, conservative: bool = True,
) -> MallSlotBudget:
    """The pre-advanced-circuit slot cap; post-transition slots are unlimited.

    Operation admission and the economics observation share this one decision
    order and differ only on failed telemetry.  ``conservative`` (admission)
    reads a failed transition survey as "not yet", so the pre-AC cap stays in
    force.  ``conservative=False`` (economics) stops at the first failed survey
    and reports the budget unknown rather than fabricating a cap.
    """
    try:
        independent = bool(_independent_mall_ready(client, surface, force))
    except Exception:
        if not conservative:
            return MallSlotBudget(independent=None, unlimited=None, cap=None)
        independent = None
    if independent:
        return MallSlotBudget(independent=True, unlimited=True, cap=None)
    unknown = MallSlotBudget(independent=independent, unlimited=None, cap=None)
    try:
        advanced_started = _production_started(
            client, surface, force, "advanced-circuit",
        )
    except Exception:
        if not conservative:
            return unknown
        advanced_started = False
    try:
        # Lever A: a delivered AC seed proves the bootstrap mall has passed
        # through advanced circuits, so the pre-AC slot budget no longer
        # applies.  This is the ONLY decision the completed loan may
        # influence; capability predicates are untouched.
        lifted = bool(advanced_started) or bool(
            _session_lever("ac_loan_unlocks_slots")
            and _completed_ac_bootstrap_loan(client, surface, force)
        )
        # The reserved dense modules may join the opening bank only once every
        # plate's initial six-drill mine is verified and measured demand asks
        # for the capacity: the reduced-seed path reaches twelve slots without
        # demanding the six requesters required by six ordinary pairs.
        dense = not lifted and _dense_bootstrap_mall_enabled(client, surface, force)
    except Exception:
        if conservative:
            raise
        return unknown
    if lifted:
        return MallSlotBudget(independent=independent, unlimited=True, cap=None)
    # Both live and dry callers may grow the rotating pool to eight slots;
    # demand, rather than baseline prep, decides when those extra slots exist.
    cap = DEMAND_MALL_SLOT_TARGET if dense else _PRE_ADVANCED_CIRCUIT_MALL_SLOT_TARGET
    return MallSlotBudget(independent=independent, unlimited=False, cap=cap)


def _bootstrap_mall_slot_limit(
    client: RconClient, surface: str, force: str,
) -> int | None:
    """Operation admission's slot cap (None: unlimited); failed telemetry keeps the cap."""
    return observe_mall_slot_budget(client, surface, force).cap


#: Plates (and their ore) whose initial six-drill mine guards mall growth.
_SIX_DRILL_PLATES = (
    ("iron-plate", "iron-ore"),
    ("copper-plate", "copper-ore"),
    ("stone-brick", "stone"),
)
#: Stable survey anchor for the direct starters that must be excluded.
_MALL_GROWTH_REFERENCE_POINT: Point = (3.0, -1.0)


def _managed_drill_counts(
    client: RconClient, surface: str, force: str,
) -> dict[str, int | None]:
    """Per-plate managed drill counts, excluding the removable direct starters.

    A plate the client cannot be probed for is reported ``None`` so unknown
    readiness never reads as ready.  The direct starter is bootstrap capacity,
    not a persistent mine, and is excluded from its own checkpoint.
    """
    counts: dict[str, int | None] = {}
    queryable = hasattr(client, "command")
    for plate, ore in _SIX_DRILL_PLATES:
        if not queryable:
            counts[plate] = None
            continue
        try:
            starter = live_base.direct_plate_starter(
                client, surface, force, plate, ore,
                _MALL_GROWTH_REFERENCE_POINT,
            )
            excluded: tuple[Point, ...] = ()
            if starter is not None:
                excluded = (
                    starter.drill_position, *starter.additional_drill_positions,
                )
            counts[plate] = extraction_state.resource_drill_count(
                client, surface, force, ore, excluded,
            )
        except Exception:
            counts[plate] = None
    return counts


def _mall_capacity_facts(client, surface, reference_point, slot_limit):
    """Committed slot capacity from the shared allocator's live survey."""
    try:
        committed = mall_slot_count(client, surface, reference_point)
    except Exception:
        committed = None
    return {"committed_slots": committed, "slot_limit": slot_limit,
            "free_slots": None if committed is None or slot_limit is None else max(0, slot_limit - committed),
            "unlimited": slot_limit is None}


def _mall_growth_facts(
    client: RconClient, surface: str, force: str,
) -> mall_growth.MallGrowthFacts:
    """Compose the shared demand-driven admission facts for the dense bank.

    The deterministic runtime has no honest plate production/consumption rate
    at this seam, so it reports those unknown and lets explicit blocking demand
    stand in.  A stock delta is not throughput and is never passed as a rate.
    """
    reference = _MALL_GROWTH_REFERENCE_POINT
    capacity = _mall_capacity_facts(client, surface, reference, DEMAND_MALL_SLOT_TARGET)
    committed = capacity["committed_slots"]
    stock: Mapping[str, int] | None = None
    try:
        stock = _transferable_or_available_stock(client, surface, force)
        if _MATERIAL_RESERVATION_LEDGER is not None:
            stock = _MATERIAL_RESERVATION_LEDGER.allocatable_stock(stock)
    except Exception:
        stock = None
    # An open material bill is explicit unmet demand. The deterministic survey
    # promotes it into _BLOCKING_MALL_ITEMS; an operation session never runs
    # that survey, so read the ledger directly for both runtimes.
    ledger = _MATERIAL_RESERVATION_LEDGER
    open_bill = ledger is not None and any(
        ledger.project_is_active(project_id)
        and any(
            int(count) > int(project.reserved.get(item, 0))
            for item, count in project.required.items()
        )
        for project_id, project in ledger.projects.items()
    )
    return mall_growth.mall_growth_facts(
        observed_drills=_managed_drill_counts(client, surface, force),
        committed_slots=committed,
        slot_limit=DEMAND_MALL_SLOT_TARGET,
        production_per_s={},
        mall_consumption_per_s={},
        unmet_demand=bool(
            _BLOCKING_MALL_ITEMS or _BOOTSTRAP_SHARED_PROVIDER_ITEMS or open_bill
        ),
        stock=stock,
    )


def _dense_bootstrap_mall_enabled(
    client: RconClient, surface: str, force: str,
) -> bool:
    """Whether the top/bottom dense expansion bay may grow.

    Growth is demand-driven and admitted only once every plate's initial
    six-drill mine is verified and the small AM1 seed is funded.
    The long-handed recipe must exist because the dense bay's vertical
    transfers are long-handed; a recipe present in the live catalog is the
    capability signal (waiting for an item made *by* the bay would be
    circular).  Unknown readiness does not pass.
    """
    if "long-handed-inserter" not in LINE_RECIPES:
        return False
    if _independent_mall_ready(client, surface, force):
        return False
    try:
        return _mall_growth_facts(client, surface, force).admit
    except Exception:
        return False


def _quad_bootstrap_mall_enabled(
    client: RconClient, surface: str, force: str,
    reference_point: Point | None = None, recipe: str | None = None,
) -> bool:
    """Use the dense bay only after the opening paired bank is full."""
    if _session_lever("quad_mall_packing") or not _dense_bootstrap_mall_enabled(client, surface, force):
        return False
    if not hasattr(client, "command"):
        return True
    # Seed the supports and their recipe prerequisites in paired cells. A
    # dense inserter cell needs long-handed supports, whose recipe in turn
    # needs inserters. Use the catalog dependency graph and the actual support
    # bill so a partial support stock cannot recreate that construction cycle.
    if recipe is not None:
        support = quad_support_inserter_type(recipe)
        if _recipe_depends_on(support, recipe):
            stock = _transferable_or_available_stock(client, surface, force)
            support_bill = quad_mall_project_bill(
                recipe, "top", support_inserter_type=support,
            )
            if stock.get(support, 0) < support_bill.get(support, 0):
                return False
    try:
        return mall_slot_count(client, surface, reference_point or (3.0, -1.0)) >= (
            _DENSE_MALL_EXPANSION_TRIGGER_SLOTS
        )
    except Exception:
        return False


def _funded_packed_quad_allocation(
    client: RconClient, surface: str, force: str, item: str, reference_point: Point,
    machine: str | None, target: int, *, required_allocation: tuple[Point, str] | None = None,
    claims: tuple = (), rejections: list[dict] | None = None,
) -> tuple[Point, str] | None:
    """Offer a packed slot only when its incremental hardware can already be funded."""
    if (not _session_lever("quad_mall_packing") or machine not in live_base.ASSEMBLER_TIERS
            or not callable(getattr(client, "command", None))
            or item == "long-handed-inserter" or target > packed_quad_chest_cap(item)):
        return None
    stock = _transferable_or_available_stock(client, surface, force)
    ledger = _MATERIAL_RESERVATION_LEDGER
    if ledger is not None:
        stock = ledger.preview_allocatable_stock(stock, claimant=_material_project_id(item))
    # The paired path can seed the long-handed supports. Never book an
    # unfunded vertical slot and force a self-funding construction cycle.
    if stock.get("long-handed-inserter", 0) < 2 or stock.get(machine, 0) < 1:
        return None
    return preview_packed_quad_allocation(
        client, surface, force, item, reference_point, machine,
        required_allocation=required_allocation, claims=claims, rejections=rejections,
    )


def _iron_starter_released(
    client: RconClient, surface: str, force: str,
) -> bool:
    """Whether the exact iron pioneer lifecycle has reached released."""
    state = _bootstrap_state("iron-plate")
    return bool(state is not None and state.lifecycle_state == "released")


def _mall_slot_cap_reached(committed: int, limit: int | None) -> bool:
    return limit is not None and committed >= limit


def _mall_pool_text(committed: int | None, limit: int | None) -> str:
    if committed is None:
        return "?"
    if limit is None:
        return "unlimited"
    return f"{max(0, limit - int(committed))}/{limit}"


def _power_shortfall_unlocks_district(
    client: RconClient, surface: str, force: str, near: Point,
    emit: Callable[[str], None],
) -> bool:
    """Lever ``power_shortfall_unlocks_power_district``: a measured shortfall admits pre-AC power.

    Oct 17 reset-chest shard-07: advanced circuits needed plastic and power
    while power construction waited for advanced circuits.  This gate keys the
    one decision to the grid itself, exactly: a positive measured one-minute
    load with ``1.25 * load > firm + 0.7 * solar`` (firm includes any steam
    bridge; the generation-only sizing ``ensure_power_capacity`` applies before
    accumulators), with no load floor or tolerance.  Zero load, equality,
    healthy headroom and missing or malformed telemetry keep the deferral, so
    an early base does not overbuild power.
    """
    if not _session_lever("power_shortfall_unlocks_power_district"):
        return False
    try:
        firm = live_base.network_firm_generation_kw(client, surface, force, near)
        total = live_base.network_generation_kw(client, surface, force, near)
        load = recent_consumption_kw(client, surface, force, near)
    except live_base.TelemetryError as error:
        emit(f"  POWER SHORTFALL GATE: invalid power telemetry ({error}); keeping the deferral")
        return False
    readings = (firm, total, load)
    if not all(isinstance(value, (int, float)) and not isinstance(value, bool)
               and math.isfinite(value) and value >= 0 for value in readings) or total < firm:
        emit(f"  POWER SHORTFALL GATE: missing or malformed telemetry {readings}; keeping the deferral")
        return False
    metrics = usable_metrics(firm, total - firm, 0.0, load)
    usable, target = metrics["usable_generation_kw"], metrics["generation_target_kw"]
    if not (load > 0 and target > usable):
        emit(
            f"  POWER SHORTFALL GATE: no shortfall (usable={usable:.0f}kW, "
            f"target={target:.0f}kW from measured load={load:.0f}kW); keeping the deferral"
        )
        return False
    emit(
        "POWER SHORTFALL GATE (ops_power_shortfall_unlocks_power_district): measured "
        f"load={load:.0f}kW needs {target:.0f}kW but usable generation is {usable:.0f}kW; "
        "building generation before advanced circuits"
    )
    return True


def _top_up_solar_generation(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    near: Point, emit: Callable[[str], None], *,
    ensure_main_connection: bool = True,
    mall_targets: dict[str, int] | None = None,
) -> bool:
    """Join the primary grid, then build one validated power unit if needed."""
    capacity_near = near
    if ensure_main_connection:
        outcome = extend_power(
            client, bridge, surface, force, near, emit, detailed=True,
        )
        # Compatibility with narrow harnesses that still stub the legacy bool.
        if getattr(outcome, "changed", bool(outcome)):
            emit("POWER DISTRICT: submitted a primary-grid bridge; waiting for it to connect")
            return True
        if getattr(outcome, "ready", bool(outcome)):
            emit("POWER DISTRICT: already covered by the selected primary grid; sizing capacity")
            primary = live_base.nearest_powered_pole(
                client, surface, force, near,
            )
            if primary is not None:
                capacity_near = primary[0]
    # The seed grid can carry the opening load.  Steam is only a measured
    # bridge when that ceases to be true, and this same call retires an owned
    # bridge once solar plus storage has independently proved adequate.
    try:
        if maybe_ensure_bootstrap_steam_power(
            client, bridge, surface, force, capacity_near, emit,
        ):
            return True
    except MaterialShortage as shortage:
        if mall_targets is None:
            raise
        add_demands(mall_targets, shortage)
        emit(f"BOOTSTRAP STEAM SUPPLY WAIT: {shortage}; queued for normal mall production")
        return False
    except ProductionPrerequisiteDeferred as deferred:
        emit(f"BOOTSTRAP STEAM CONSTRUCTION WAIT: {deferred}; yielding to production")
        return False
    if not _power_generation_capability_started(client, surface, force) and not (
        _power_shortfall_unlocks_district(client, surface, force, capacity_near, emit)
    ):
        emit(
            "POWER DISTRICT DEFERRED: generation construction waits until "
            "advanced-circuit production is proven"
        )
        return False
    script_output = getattr(bridge, "script_output", Path(""))
    include_storage = (
        True
        if not hasattr(client, "command")
        else _power_storage_capability_started(client, surface, force)
    )

    def queue_power_materials(targets: dict[str, int]) -> None:
        if mall_targets is None:
            return
        for item, target in targets.items():
            mall_targets[item] = max(int(mall_targets.get(item, 0)), target)
            _BLOCKING_MALL_ITEMS.add(item)
        emit(
            "  POWER DISTRICT DEMAND: queued complete unit materials -- "
            + ", ".join(
                f"{item}={target}" for item, target in sorted(targets.items())
            )
        )

    return ensure_power_capacity(
        client=client, bridge=bridge, surface=surface, force=force,
        near=capacity_near, script_output=script_output, emit=emit, submit=_submit,
        on_material_shortage=queue_power_materials,
        include_storage=include_storage,
    )


def _conversion_origin(
    client: RconClient, surface: str, force: str, recipe: str,
    planner: LocalLayoutPlanner, machine_count: int, reference_point: Point,
    placement_origin: Point | None, belt_type: str,
    inserter_type: str, flow_direction: str, emit: Callable[[str], None],
    *, layout_options: dict,
) -> tuple[float, float]:
    """Find clear ground for this line, or take the origin the caller fixed."""
    if placement_origin is None:
        # Reserve the footprint the layout ACTUALLY occupies, not a box starting
        # at its origin. A line puts its feed chests and input-belt extension at
        # negative offsets, so ~7 tiles of every stage sit WEST of the origin --
        # land that was never checked, because the clear-area search treated the
        # origin as the box's left edge. Observed live: a science stage placed at
        # (-37,44) reached to x=-44.5 and put a belt ghost in a lake, where bots
        # accept it and can never build it.
        probe = planner.generate_line_layout(
            recipe, machine_count, 0, 0,
            belt_type=belt_type, inserter_type=inserter_type,
            **layout_options,
            flow_direction=flow_direction,
        )
        spots = [
            (action["position"]["x"], action["position"]["y"])
            for phase in probe["phases"] for action in phase["actions"]
        ]
        west = math.ceil(-min(x for x, _ in spots)) + 1
        east = math.ceil(max(x for x, _ in spots)) + 1
        north = math.ceil(-min(y for _, y in spots)) + 1
        south = math.ceil(max(y for _, y in spots)) + 1
        area = live_base.find_clear_area(
            client, surface, reference_point, west + east, north + south,
            avoid_resources=True, resource_clearance=5,
        )
        if area is None:
            raise StuckError(
                f"No clear space found near {reference_point} for the {recipe} stage"
            )
        ox, oy = round(area[0]) + west, round(area[1]) + north
    else:
        ox, oy = round(placement_origin[0]), round(placement_origin[1])
    return ox, oy


def _conversion_feed_plan(
    client: RconClient, bridge: GameBridge, surface: str, force: str, recipe: str,
    plan: dict, ingredient_sources: dict[str, Point], machine_count: int,
    belt_type: str, flow_direction: str, emit: Callable[[str], None], *,
    allow_logistic_inputs: bool, max_belt_route_tiles: int | None,
    direct_sideload_feeds: Mapping[str, tuple[Point, str]] | None = None,
    force_belt_inputs: bool = False,
    allow_chest_source_to_belt: bool = False,
    required_route_belt_type: str | None = None,
) -> tuple[dict, dict, dict, bool]:
    """Decide how each ingredient reaches this line, and preflight the routes.

    Preflighting BEFORE the stage is submitted is the point: a route that
    cannot be built should stop the plan while nothing has been placed,
    rather than after a half-connected line is already on the ground.
    """
    # Belt or bots is a THROUGHPUT question, and _transport_mode already answers
    # it per ingredient. Hardcoding "belt" here overrode that: a science stage
    # drawing 0.30 copper-plate/s -- a tenth of what bots carry -- demanded a
    # 128-tile belt corridor, could not afford any belt tier, and killed the run.
    # allow_logistic_inputs still forces bots for callers that must avoid belts.
    # force_belt_inputs is the chest-free contract: a permanent cell may not
    # fall back to requester chests just because its throughput is small. C82's
    # PM consumer needed 6-12 requesters (unproducible before logistic science)
    # and never built.
    modes = {
        ingredient: (
            "belt" if force_belt_inputs or recipe == "steel-plate"
            else "logistic" if allow_logistic_inputs
            else _transport_mode(recipe, ingredient, machine_count)
        )
        for ingredient in LINE_RECIPES[recipe]["ingredients"]
    }
    direct_sideload_feeds = direct_sideload_feeds or {}
    for ingredient in direct_sideload_feeds:
        modes[ingredient] = "belt"
    direct_belt_input = (
        not direct_sideload_feeds
        and recipe in {"iron-plate", "copper-plate", "steel-plate"}
        and len(modes) == 1
        and next(iter(modes.values())) == "belt"
    )
    if direct_belt_input:
        ingredient = next(iter(modes))
        feed_positions = {
            ingredient: _direct_single_belt_feed(
                plan, ingredient, flow_direction,
            )
        }
    else:
        feed_positions = _swap_infinity_chests(plan, modes)
    feed_positions.update({
        ingredient: position
        for ingredient, (position, _direction) in direct_sideload_feeds.items()
    })
    unresolved = sorted(set(feed_positions) - set(ingredient_sources))
    if unresolved:
        raise StuckError(
            f"{recipe} feeds on {unresolved}, which have no producing stage to supply them"
        )
    preflighted: dict[str, tuple[list[dict], str]] = {}
    if max_belt_route_tiles is not None:
        planned_blocked = planned_footprint_tiles(plan)
        for ingredient, feed_position in sorted(feed_positions.items()):
            route = preflight_ingredient_transport(
                client, surface, force, recipe, ingredient,
                ingredient_sources[ingredient], feed_position, machine_count,
                max_belt_route_tiles=max_belt_route_tiles,
                additional_blocked=planned_blocked,
                mode=modes[ingredient],
                destination_is_belt=direct_belt_input or ingredient in direct_sideload_feeds,
                destination_belt_direction=direct_sideload_feeds.get(
                    ingredient, (None, flow_direction),
                )[1],
                allow_chest_source_to_belt=allow_chest_source_to_belt or recipe == "steel-plate",
                required_belt_type=required_route_belt_type,
                defer_required_tier_affordability=required_route_belt_type is not None,
            )
            if route is not None:
                preflighted[ingredient] = route
                plan["phases"].append({
                    "name": f"bridge_{ingredient}_to_{recipe}",
                    "actions": route[0],
                })
    return modes, feed_positions, preflighted, direct_belt_input


def _direct_sideload_feeds(
    plan: dict, recipe: str, machine_count: int, ox: float, oy: float,
    inserter_type: str, ingredients: frozenset[str],
    full_bus_ingredients: frozenset[str] = frozenset(),
    flow_direction: str = "east",
) -> dict[str, tuple[Point, str]]:
    """Expose selected sideload feeder ends as continuous belt inputs.

    ``LocalLayoutPlanner`` emits infinity chests for standalone layouts. A
    promoted intermediate block instead takes high-rate ingredients from real
    upstream belts. Remove only those chest/inserter loaders; the planner's
    feeder columns remain stable belt-to-belt endpoints for each lane.
    """
    if not ingredients:
        return {}
    recipe_ingredients = tuple(LINE_RECIPES[recipe]["ingredients"])
    unknown = ingredients.difference(recipe_ingredients)
    if unknown:
        raise ValueError(f"{recipe} has no direct sideload ingredient(s): {sorted(unknown)}")
    if len(recipe_ingredients) > 2:
        raise ValueError("direct sideload feeds support at most two ingredients")
    if not full_bus_ingredients.issubset(ingredients):
        raise ValueError("full-bus ingredients must be direct sideload ingredients")

    layout_planner = LocalLayoutPlanner()
    feeders_needed = layout_planner._feeders_needed(
        recipe, machine_count, inserter_type,
    )
    endpoints: dict[str, tuple[Point, str]] = {}
    loader_chests: set[tuple[float, float]] = set()
    for index, ingredient in enumerate(recipe_ingredients):
        if ingredient not in ingredients:
            continue
        if ingredient in full_bus_ingredients:
            belt_west = layout_planner._belt_west(
                recipe, machine_count, "sideload", inserter_type, False,
            )
            inlet_x = belt_west + 0.5
            if flow_direction == "west":
                inlet_x = machine_count * 3 - inlet_x
            endpoints[ingredient] = ((ox + inlet_x, oy + 0.5), flow_direction)
        elif index == 0:
            # The north feeder flows south; enter at its northern tail.
            endpoints[ingredient] = (
                (ox + SIDELOAD_NORTH_COL + 0.5, oy - feeders_needed[index] - 0.5),
                "south",
            )
        else:
            # The south feeder flows north; enter at its southern tail.
            endpoints[ingredient] = (
                (ox + SIDELOAD_SOUTH_COL + 0.5, oy + feeders_needed[index] + 1.5),
                "north",
            )
        loader_chests.update({
            (action["position"]["x"], action["position"]["y"])
            for phase in plan["phases"]
            for action in phase["actions"]
            if action.get("entity") == "infinity-chest"
            and action.get("infinity_filter") == ingredient
        })

    for phase in plan["phases"]:
        phase["actions"] = [
            action for action in phase["actions"]
            if not (
                (action.get("entity") == "infinity-chest"
                 and (action["position"]["x"], action["position"]["y"]) in loader_chests)
                or (
                    action.get("entity", "").endswith("inserter")
                    and (action["position"]["x"] - 1, action["position"]["y"])
                    in loader_chests
                )
            )
        ]
    return endpoints


def _ensure_plan_construction_coverage(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    plan: dict, emit: Callable[[str], None], *,
    reserved_tiles: set[tuple[int, int]] | None = None,
) -> None:
    """Extend construction coverage to every action position the plan places.

    Coverage is demanded for POSITIONS, not for the four corners of their
    bounding box: a pipe route spanning 350 tiles put two of its box corners
    on empty map with no action anywhere near them, and eleven roboports plus
    their power chains were strung out to serve nothing. Positions already
    inside an existing port's service area are skipped locally; only genuinely
    uncovered positions chain new ports."""
    if not hasattr(client, "command"):
        return
    # Keep chained 4x4 roboports off every footprint the plan is about to
    # reserve; a roboport centre can be clear while still covering a pending
    # pole or machine ghost, and the executor's centre-only check would accept
    # the overlap and leave an unbuildable ghost behind.
    if reserved_tiles is None:
        reserved_tiles = planned_footprint_tiles(plan)
    positions = sorted({
        (action["position"]["x"], action["position"]["y"])
        for phase in plan.get("phases", [])
        for action in phase.get("actions", [])
        if "position" in action
    })
    if not positions:
        return
    radius, square = _ROBOPORT_SERVICE_AREAS["construction"]
    ports = live_base.roboport_positions(client, surface, force)

    def uncovered(targets: list[Point]) -> list[Point]:
        return [
            target for target in targets
            if all(
                service_distance(port, target, square=square) > radius
                for port in ports
            )
        ]

    pending = uncovered(positions)
    for _ in range(64):
        if not pending:
            return
        target = pending[0]
        acted = extend_roboport_coverage(
            client, bridge, surface, force, target, emit,
            reserved_tiles=reserved_tiles,
        )
        ports = live_base.roboport_positions(client, surface, force)
        pending = uncovered(pending)
        if pending and pending[0] == target and not acted:
            raise StuckError(
                f"{target} needs construction coverage but the surface has no "
                "roboport to chain from"
            )
    raise StuckError(
        "construction coverage did not converge after 64 chain attempts; "
        "investigate the coverage survey"
    )


def _prepare_replacement_services(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    replacement: dict, delta: dict, emit: Callable[[str], None],
) -> None:
    """Make a replacement footprint safe before its owned removals run.

    Factorio's super-force placement is a player interaction, not an executor
    API. The planner therefore uses the safe equivalent: only a delta that has
    already passed its ownership check may replace infrastructure, and all
    coverage/power needed by the replacement is staged first. A roboport is a
    service dependency rather than a disposable obstruction; removing one
    without an alternate chain would strand construction bots, so that case is
    rejected until a caller supplies an explicit relocation plan.
    """
    if not hasattr(client, "command"):
        return
    removals = [
        action for phase in delta.get("phases", [])
        for action in phase.get("actions", [])
        if action.get("action_type") == "remove_entity"
    ]
    if not removals:
        _ensure_plan_construction_coverage(
            client, bridge, surface, force, replacement, emit,
        )
        return
    if any(action.get("entity") == "roboport" for action in removals):
        raise StuckError(
            "replacement would remove a roboport before an alternate coverage "
            "chain exists; route around it or stage the replacement chain first"
        )

    # Use the complete future footprint, not just the delta. This matters when
    # the old End is removed first: a chain derived from the partial delta can
    # leave the newly-added Repeat rows outside construction range.
    reserved = planned_footprint_tiles(replacement)
    _ensure_plan_construction_coverage(
        client, bridge, surface, force, replacement, emit,
        reserved_tiles=reserved,
    )
    power_targets = sorted({
        (action["position"]["x"], action["position"]["y"])
        for phase in replacement.get("phases", [])
        for action in phase.get("actions", [])
        if action.get("entity") in {
            "substation", "medium-electric-pole", "big-electric-pole",
        }
    })
    for target in power_targets:
        # False means the target is already on a generating network (or no
        # generator exists yet); it is not a reason to tear down the old path.
        extend_power(
            client, bridge, surface, force, target, emit,
            reserved_tiles=reserved,
        )


def _power_and_raise_stage(
    client: RconClient, bridge: GameBridge, surface: str, force: str, recipe: str,
    plan: dict, machine_positions: list, substation_position: Point,
    ingredient_sources: dict[str, Point], modes: dict, machine_count: int,
    ox: float, oy: float, emit: Callable[[str], None],
) -> None:
    """Work the stage up, then connect any residual stranded support."""
    length = machine_count * 3
    stage_area = ((ox - 15, oy - 15), (ox + length + 15, oy + 15))
    # Let the stage's own pole ghosts build before judging support power. A
    # direct support inserter exists immediately after submission, while its
    # adjacent planned pole may still be a ghost; repairing in that interval
    # creates a redundant bridge and can abandon an otherwise valid stage on
    # the bridge's material shortage.
    support_positions = {
        (action["position"]["x"], action["position"]["y"])
        for phase in plan["phases"] for action in phase["actions"]
        if action.get("entity", "").endswith("inserter")
    }
    # The UPSTREAM provider chest of every bot-served ingredient needs supply-area
    # coverage just as much as this stage's own requesters do: a provider outside
    # every network hands out nothing, and the only symptom downstream is
    # item_ingredient_shortage on a stage that looks correctly built. Live case:
    # the iron-gear-wheel output chest at (-9.5,30.5) had no network at all.
    logistic_chests = _logistic_chest_positions(plan) + [
        ingredient_sources[ingredient]
        for ingredient, mode in sorted(modes.items())
        if mode == "logistic" and ingredient in ingredient_sources
    ]
    bring_stage_up(client, bridge, surface, force, f"conversion stage for {recipe}",
                    (ox, oy), stage_area, substation_position, machine_positions, emit,
                    logistic_chest_positions=logistic_chests)
    # Buffer chests themselves are passive; the inserters that load/unload
    # them are not. Any inserter still unpowered after local construction has
    # settled needs a real external repair.
    for position in sorted(support_positions):
        if live_base.entity_status_name(client, surface, position) == "no_power":
            emit(f"  support inserter at {position} has no power -- connecting it")
            if not extend_power(client, bridge, surface, force, position, emit):
                raise StuckError(
                    f"support inserter at {position} is unpowered and cannot be "
                    "reached by a pole chain from any generating network"
                )


def _connect_stage_feeds(
    client: RconClient, bridge: GameBridge, surface: str, force: str, recipe: str,
    feed_positions: dict, ingredient_sources: dict[str, Point], modes: dict,
    preflighted: dict, machine_positions: list, machine_count: int,
    belt_type: str, inserter_type: str, emit: Callable[[str], None], *,
    max_belt_route_tiles: int | None, direct_belt_input: bool,
    destination_belt_direction: str,
    direct_sideload_feeds: Mapping[str, tuple[Point, str]] | None = None,
    allow_chest_source_to_belt: bool = False,
) -> None:
    """Run each ingredient in, then confirm the machines are actually fed."""
    feed_delay = 0.0
    direct_sideload_feeds = direct_sideload_feeds or {}
    for ingredient in sorted(feed_positions):
        feed_position = feed_positions[ingredient]
        source_position = ingredient_sources[ingredient]
        if ingredient in preflighted:
            route_actions, belt_type = preflighted[ingredient]
            belt_tiles = sum(
                1 for action in route_actions if "transport-belt" in action["entity"]
            )
            feed_delay = max(
                feed_delay, transport_grace_seconds(belt_type, belt_tiles)
            )
            continue
        feed_delay = max(
            feed_delay,
            ensure_ingredient_transport(
                client, bridge, surface, force, recipe, ingredient,
                source_position, feed_position, machine_count, emit,
                max_belt_route_tiles=max_belt_route_tiles,
                mode=modes[ingredient],
                # The preflight already approved a belt-to-belt join for this
                # feed. Not telling the BUILD meant it laid a chest-shaped
                # bridge instead, with an inserter in the middle of what should
                # be one continuous belt -- and a different bill of materials
                # from the one that was checked.
                destination_is_belt=direct_belt_input or ingredient in direct_sideload_feeds,
                destination_belt_direction=direct_sideload_feeds.get(
                    ingredient, (None, destination_belt_direction),
                )[1],
                allow_chest_source_to_belt=allow_chest_source_to_belt or recipe == "steel-plate",
            ),
        )
    # A stage cannot possibly run before its first ingredient physically
    # arrives. Judging it healthy-or-not sooner than that reports a false
    # failure on a bridge that is working -- observed live, where a ~60 tile
    # yellow belt needed ~32s and the check gave up at 20s.
    stuck = _diagnose_machines(
        client, surface, machine_positions, emit,
        grace_seconds=feed_delay, bridge=bridge, force=force,
    )
    if stuck:
        # Bridges are the most likely remaining culprit for "built but not
        # fed: direct refinery feeds are belts, not chests, so do not run the
        # chest inventory probe against them.
        for ingredient, feed_position in feed_positions.items():
            if direct_belt_input or ingredient in direct_sideload_feeds:
                emit(
                    f"  DIAGNOSIS: {feed_position} input belt for {ingredient} "
                    "received nothing -- the mine-to-refinery belt is disconnected"
                )
                continue
            contents = live_base.chest_contents(client, surface, feed_position)
            if contents.get(ingredient, 0) == 0:
                emit(f"  DIAGNOSIS: {feed_position} feed chest for {ingredient} is empty -- "
                     "the bridge from its source isn't delivering (check the bridge inserters/belt)")
        raise StuckError(f"conversion stage for {recipe} built but not healthy: {stuck}")


def _recover_partial_conversion_power(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    recipe: str, substation_position: Point, emit: Callable[[str], None],
) -> None:
    """Bridge a scaffold left behind when a later conversion action failed."""
    if live_base.pole_network_id(client, surface, substation_position) is None:
        return
    emit(
        f"CONVERSION RECOVERY: {recipe} submit failed after scaffolding; "
        f"connecting its substation at {substation_position}"
    )
    try:
        extend_power(client, bridge, surface, force, substation_position, emit)
    except StuckError as error:
        emit(f"  CONVERSION RECOVERY: power bridge unavailable: {error}")


def _adopt_legacy_steel_seed_reservation(
    ledger: MaterialReservationLedger,
    stock: Mapping[str, int],
    emit: Callable[[str], None],
) -> None:
    """Merge the pre-canonical steel seed reservation into its fence.

    Older episodes used ``compact_steel_seed`` when the opening fence had
    already declared ``conversion_steel-plate``.  Those names described one
    physical transaction, but the ledger quite correctly treated them as two
    projects. Adopt only that active alias, retaining the larger bill and
    highest priority before releasing its duplicate claim. Other reservations
    remain owned by their existing projects.
    """
    legacy_id = "compact_steel_seed"
    canonical_id = "conversion_steel-plate"
    legacy = ledger.projects.get(legacy_id)
    if legacy is None:
        return
    if not ledger.project_is_active(legacy_id):
        return
    canonical = ledger.projects.get(canonical_id)
    required = dict(legacy.required)
    if canonical is not None:
        required = {
            item: max(canonical.required.get(item, 0), required.get(item, 0))
            for item in set(canonical.required) | set(required)
        }
    # Declare through the ledger's normal rebalance/save path.  The canonical
    # priority wins the pole allocation while the alias is still active; then
    # completing the alias releases only its duplicate claim.
    ledger.declare(
        canonical_id, required, stock,
        target_item="steel-plate",
        priority=max(
            _STEEL_STARTER_RESERVATION_PRIORITY,
            legacy.priority,
            canonical.priority if canonical is not None else 0,
        ),
        hold_until_producing=(
            legacy.hold_until_producing
            or (canonical.hold_until_producing if canonical is not None else False)
        ),
    )
    if legacy.state == "constructing" or (
        canonical is not None and canonical.state == "constructing"
    ):
        ledger.mark_constructing(canonical_id, stock)
    ledger.complete(legacy_id)
    emit(
        "STEEL STARTER RESERVE: adopted legacy compact_steel_seed ownership "
        "under conversion_steel-plate"
    )


def _verified_iron_pioneer_output(
    client, surface: str, provider: Point | None,
) -> bool:
    """Whether a submitted iron replacement still has a usable pioneer feed."""
    if provider is None or not callable(getattr(client, "command", None)):
        return False
    try:
        contents = live_base.chest_contents(client, surface, provider)
    except Exception:
        return False
    return int(contents.get("iron-plate", 0)) > 0


def _record_steel_seed_health(client, surface, force, path, plan, phase, *, reused):
    if not operation_facts.enabled():
        return
    evidence = {"phase": phase, "project_id": "conversion_steel-plate", "reused": reused,
                "plan_path": str(path)}
    try:
        evidence["plan_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        evidence["observation"] = live_base.plan_entity_health(client, surface, force, plan)
    except Exception as error:  # A diagnostic read never selects a remedy or hides the operation's outcome.
        evidence["unknown"] = f"{type(error).__name__}: {error}"
    operation_facts.record("owned_steel_seed_health", **evidence)


def _recover_steel_seed_source(client, bridge, surface, force, path, plan, provider, state, emit):
    from orchestrator.steel_seed_recovery import (
        prepare_seed_refeed, save_seed, note_seed_refeed_submission, SteelSeedRecoveryWait,
    )
    from planners.steel_bootstrap import steel_seed_through_handoff
    reserved = {tile for tiles in getattr(state, "reservations", {}).values() for tile in tiles}
    try:
        record = prepare_seed_refeed(client, surface, force, plan, provider, reserved_tiles=reserved)
    except (SteelSeedRecoveryWait, ValueError) as error:
        raise ProductionPrerequisiteDeferred(str(error), code="steel_seed_source_wait", state="supply_wait") from error
    if record is None:
        return
    # Persist the selected complete route before affordability/coverage can
    # yield. The existing seed sidecar already travels with restart bundles.
    save_seed(path, plan)
    repair = record["plan"]
    emit(f"STEEL SEED SOURCE RECOVERY: reusing the owned furnace/provider with an additive {record.get('transport_mode', 'belt')} iron feed")
    try:
        _submit(client, bridge, surface, repair, "steel_seed_refeed", emit,
            stage_coverage=lambda: _ensure_plan_construction_coverage(
                client, bridge, surface, force, repair, emit,
                reserved_tiles=planned_footprint_tiles(plan) | planned_footprint_tiles(repair)),
            reservation_priority=_STEEL_STARTER_RESERVATION_PRIORITY, require_funded=True)
    except MaterialShortage as shortage:
        if record.get("transport_mode") == "logistic" and "requester-chest" in shortage.required:
            raise ProductionPrerequisiteDeferred(
                "steel seed source waits for its existing allocatable requester; chest manufacture is not a recovery prerequisite",
                code="steel_seed_source_stock_wait", state="supply_wait") from shortage
        raise
    try:
        note_seed_refeed_submission(client, surface, force, plan)
        save_seed(path, plan)
    except (SteelSeedRecoveryWait, ValueError) as error:
        raise ProductionPrerequisiteDeferred(str(error), code="steel_seed_source_wait", state="supply_wait") from error
    source = record["source"]
    through = steel_seed_through_handoff((source["position"]["x"], source["position"]["y"]), source["direction"])
    if record.get("transport_mode") == "logistic":
        requesters = [(a["position"]["x"], a["position"]["y"])
                      for phase in repair["phases"] for a in phase["actions"]
                      if a.get("entity") == "requester-chest"]
        ensure_logistic_coverage(client, bridge, surface, force, [provider, *requesters], emit,
            reserved_tiles=reserved | planned_footprint_tiles(plan) | planned_footprint_tiles(repair) | through)
    pickup = repair["phases"][0]["actions"][0]["position"]
    if not extend_power(client, bridge, surface, force, (pickup["x"], pickup["y"]), emit,
        reserved_tiles=planned_footprint_tiles(plan) | planned_footprint_tiles(repair) | through):
        raise ProductionPrerequisiteDeferred("steel seed side pickup waits for power",
            code="steel_seed_source_power_wait", state="power_wait")


def _mined_steel_seed_candidate(
    client, surface: str, force: str, reference_point: Point, *, fallback: dict | None = None,
    reserved_tiles: frozenset[tuple[int, int]] | set[tuple[int, int]] = frozenset(),
) -> dict | None:
    """The nearest direct-starter site whose mined steel seed actually fits.

    The first passing direct-starter site is not always a buildable steel
    seed: its candidate can collide with a retained starter provider chest or
    a neighbouring service entity (live 2026-11-18: 0/40 merged-main runs ever
    sited a seed because one blocked first candidate ended the search).
    Iterate the nearest legal sites the same survey already ranks instead of
    giving up after the first. Both runtimes share this recovery.
    """
    from planners.steel_bootstrap import steel_seed
    config = active_session_config()
    explore = config and config.steel_seed_direct_mining
    sites = live_base.direct_plate_starter_sites(
        client, surface, force, "iron-ore", reference_point,
        limit=32 if explore else _STEEL_SEED_SITE_CANDIDATES,
    )
    # The plate survey can return a site twice for opposite pole sides.
    # A steel line has a different pole offset. Price both footprints from
    # the same occupancy read, keeping the drill and both furnaces fixed.
    starts = [(site.drill_position, site.output_direction) for site in sites]
    for position, direction in (dict.fromkeys(starts) if explore else starts):
        candidates = [steel_seed(position, direction, mined=True, pole_side=side)
                      for side in ((1, -1) if explore else (1,))]
        area = _plan_area({"phases": [phase for plan in candidates for phase in plan["phases"]]}, padding=1)
        occupied = live_base.occupied_tiles(client, surface, *area)
        for candidate in candidates:
            overlap = planned_footprint_tiles(candidate) & (occupied | reserved_tiles)
            if not overlap:
                return candidate
            if fallback is not None and fallback["status"] == "no_plate_starter_site":
                fallback.update(
                    status="steel_footprint_occupied", origin=list(position),
                    direction=direction, occupied_tiles=sorted(overlap)[:4],
                )
    return None


def _fund_steel_before_expansion(client, surface, force, ledger, plan, shortage, emit):
    """Give a buildable steel starter the outlet of a queued duplicate, never a first producer."""
    from orchestrator.construction_coverage import reservation_metadata

    chest = "passive-provider-chest"
    owner = "conversion_steel-plate"
    if set(shortage.required) != {chest} or (surface, force) != (ledger.surface, ledger.force):
        return False
    # A preflight has a projected owner breakdown. After iron retirement the
    # seed goes straight to declaration, so use the actual rebalance instead.
    allocation = (shortage.details.get("material_allocation") or {}).get(chest)
    for key, project in ledger.projects.items():
        if not (key in allocation["foreign_reservations"] if allocation else project.reserved.get(chest)):
            continue
        cell = project.compact_cell
        if (not cell or cell.dispatch_started or cell.demand_slot or project.target_item not in LINE_RECIPES
                or project.state not in {"ready", "supply_wait"}):
            continue
        # A ghost or a temporary loan is not a standing alternative to the queued cell.
        excluded = frozenset(compact_cell_machine_positions(cell.allocation)) | frozenset(
            loan.machine_position for loan in active_bootstrap_loans(client, surface, force))
        recipe = project.target_item
        line = live_base.find_line(client, surface, force, recipe, LINE_RECIPES[recipe]["machine"],
                                   include_ghosts=False, exclude_positions=excluded)
        if not line or not (line.working_count or line.produced_count):
            continue
        if not _paired_mall_provider(client, surface, line.machine_positions):
            continue
        bill = plan_material_bill(plan)
        if live_base.plan_construction_status(client, surface, force, plan)["unplaced"] != bill:
            return False
        stock = live_base.transferable_items(client, surface, force)
        if stock.get(recipe, 0) <= 0:
            continue
        pending = live_base.pending_construction_items(client, surface, force)
        free = {part: max(0, n - pending.get(part, 0)) for part, n in stock.items()}
        if ledger.fund_before_expansion(owner, bill, free, expansion=project, item=chest,
                                        source_producers=dict.fromkeys(bill, "stock"), **reservation_metadata(plan)):
            emit(f"  STEEL SEED: funded before undispatched {key}, standing {recipe} verified")
            return True
    return False


def _independent_steel_seed_enabled() -> bool:
    """Whether an independently mined steel starter may precede iron replacement."""
    config = active_session_config()
    return bool(config is not None and getattr(config, "independent_steel_seed", False))


def _steel_starter_finite_chest_bill() -> dict[str, int]:
    """Derive the steel starter's finite logistic chest bill from the canonical layout."""
    from orchestrator.logistic_chest_budget import FINITE_LOGISTIC_CHESTS
    from planners.steel_bootstrap import steel_seed

    bill = plan_material_bill(steel_seed((0.5, 0.5), "east", mined=True))
    return {
        item: count for item, count in bill.items()
        if item in FINITE_LOGISTIC_CHESTS and count > 0
    }


def _hold_steel_starter_chest_budget(
    ledger: MaterialReservationLedger, *, stock: Mapping[str, int] | None = None,
) -> None:
    """Hold the steel starter's planner-derived finite chest in the dependency budget."""
    owner = "conversion_steel-plate"
    if not hasattr(ledger, "set_dependency_budget") or owner in ledger.dependency_claimants:
        return
    chest_bill = _steel_starter_finite_chest_bill()
    if not chest_bill:
        return
    targets = dict(ledger.dependency_budget)
    for item, count in chest_bill.items():
        targets[item] = targets.get(item, 0) + count
    ledger.set_dependency_budget(targets, claimants=(*ledger.dependency_claimants, owner), stock=stock)


def _release_steel_starter_chest_budget(
    ledger: MaterialReservationLedger, *, stock: Mapping[str, int] | None = None,
) -> None:
    """Release the steel starter's prospective chest hold once submitted or producing."""
    owner = "conversion_steel-plate"
    if not hasattr(ledger, "set_dependency_budget") or owner not in ledger.dependency_claimants:
        return
    chest_bill = _steel_starter_finite_chest_bill()
    targets = dict(ledger.dependency_budget)
    for item, count in chest_bill.items():
        remaining = targets.get(item, 0) - count
        if remaining > 0:
            targets[item] = remaining
        else:
            targets.pop(item, None)
    claimants = tuple(c for c in ledger.dependency_claimants if c != owner)
    if not targets or not any(c != _PPC_LADDER_SPENT for c in claimants):
        if _PPC_LADDER_SPENT in claimants:
            ledger.set_dependency_budget({}, claimants=(_PPC_LADDER_SPENT,), stock=stock)  # never re-arm the ladder
        else:
            ledger.clear_dependency_budget(stock=stock)
    else:
        ledger.set_dependency_budget(targets, claimants=claimants, stock=stock)


def _steel_iron_retirement_wait(
    lifecycle: str | None, submitted: bool, *, extra_details: Mapping[str, object] | None = None,
) -> ProductionPrerequisiteDeferred:
    condition = (
        "verified iron in the pioneer provider" if submitted
        else "submission of the owned iron replacement"
    )
    details: dict[str, object] = {
        "iron_replacement_owner": "modular_iron-plate_refinery",
        "iron_lifecycle": lifecycle,
        "replacement_submitted": submitted,
        "waiting_for": condition,
    }
    if extra_details:
        details.update(extra_details)
    return ProductionPrerequisiteDeferred(
        f"compact steel waits for {condition} or verified starter retirement",
        code="steel_iron_retirement_wait", state="retiring", details=details,
    )


def _steel_seed_reserved_tiles(science_aprons, state) -> set[tuple[int, int]]:
    reserved = set(science_aprons)
    if state is None:
        return reserved
    reserved.update(*(getattr(state, "reservations", {}) or {}).values())
    for attr in ("pioneer_actions", "replacement_actions", "transport_actions"):
        owned_actions = getattr(state, attr, ()) or ()
        if owned_actions:
            reserved.update(planned_footprint_tiles({"phases": [{"name": attr, "actions": owned_actions}]}))
    return reserved


def _is_independent_mined_steel_seed(plan: Mapping, surface: str, force: str) -> bool:
    """Whether a steel seed plan is a canonical self-mined seed independent of iron feeds."""
    from planners.steel_bootstrap import mined_seed_interfaces

    if not isinstance(plan, Mapping) or "source_recovery" in plan:
        return False
    plan_surface = plan.get("surface")
    plan_force = plan.get("force")
    if (plan_surface is not None and plan_surface != surface) or (plan_force is not None and plan_force != force):
        return False
    try:
        return mined_seed_interfaces(plan) is not None
    except (KeyError, TypeError, ValueError):
        return False


def _reserve_compact_steel(client, surface, force, ledger, plan, emit, *, released, reused):
    owner = "conversion_steel-plate"
    independent = _independent_steel_seed_enabled()
    try:
        if not released:
            # Even a saved packet must recheck stock while iron is retiring.
            if independent:
                assert_affordable(client, surface, force, plan, owner, emit,
                                  preview_submission=True,
                                  reservation_priority=_STEEL_STARTER_RESERVATION_PRIORITY)
            else:
                assert_affordable(client, surface, force, plan, "compact_steel_seed_preflight", emit,
                                  reservation_claimants=(owner,))
        if not reused:
            assert_affordable(client, surface, force, plan, owner, emit, reserve_project=True,
                              reservation_priority=_STEEL_STARTER_RESERVATION_PRIORITY)
    except MaterialShortage as shortage:
        config = active_session_config()
        if (reused or not config or not config.steel_seed_priority
                or not _fund_steel_before_expansion(client, surface, force, ledger, plan, shortage, emit)):
            raise
        # The projection cannot authorize a dispatch. Check the latest live
        # placements, ghosts and available inventory through the usual gate.
        assert_affordable(client, surface, force, plan, owner, emit, reserve_project=True,
                          reservation_priority=_STEEL_STARTER_RESERVATION_PRIORITY)


def _prefer_mined_steel(client, surface, force, ledger, reference_point, reserved, belt_plan, emit):
    """Avoid relying on transient plates seen on a passing belt when independent iron is affordable."""
    config = active_session_config()
    if not config or not config.steel_seed_direct_mining:
        return belt_plan
    candidate = _mined_steel_seed_candidate(client, surface, force, reference_point, reserved_tiles=reserved)
    if candidate is None:
        emit("  STEEL SEED: retained belt pickup, no free dedicated mining site")
        return belt_plan
    # Only price the parts whose quantities increase. Both sites need the
    # same inserters and outlet, and the full bill still goes through reserve.
    stock = live_base.transferable_items(client, surface, force)
    pending = live_base.pending_construction_items(client, surface, force)
    free = {part: max(0, n - pending.get(part, 0)) for part, n in stock.items()}
    available = ledger.preview_allocatable_stock(free, claimant="conversion_steel-plate")
    belt_bill = plan_material_bill(belt_plan)
    missing = {item: n - available.get(item, 0) for item, n in plan_material_bill(candidate).items()
               if n > belt_bill.get(item, 0) and available.get(item, 0) < n}
    if missing:
        emit(f"  STEEL SEED: retained belt pickup, dedicated mining short {missing}")
        return belt_plan
    emit("  STEEL SEED: selected dedicated mining with verified extra hardware")
    return candidate


def _build_compact_steel_seed(client, bridge, surface, force, provider, reference_point, emit):
    """Fund and remember a belt-side seed, falling back to direct mining."""
    from orchestrator.science_feedstocks import owned_outlet_apron_tiles
    from planners.plan_validation import validate_build_plan
    from planners.steel_bootstrap import steel_seed, VECTORS
    state = _bootstrap_state("iron-plate")
    released = state is not None and state.lifecycle_state == "released"
    lifecycle = state.lifecycle_state if state is not None else None
    submitted = lifecycle not in {None, "pioneer"} and getattr(state, "replacement_submitted", False)
    belt_allowed = released or (submitted and _verified_iron_pioneer_output(client, surface, provider))
    independent_only = False
    if not belt_allowed:
        # The iron replacement needs medium poles, while the steel seed makes
        # the steel that replenishes those poles. Pioneer belt pickup still
        # waits for replacement submission plus verified pioneer output, and
        # retirement still waits for its own first-output lifecycle proof.
        # Under independent_steel_seed, a truly independent self-mined seed
        # may still proceed without relying on the pioneer.
        if not _independent_steel_seed_enabled():
            raise _steel_iron_retirement_wait(lifecycle, submitted)
        independent_only = True
    elif not released:
        emit(
            "  STEEL STARTER CYCLE BREAK: using verified iron pioneer output "
            "before full starter retirement; the fenced pole reserve funds it"
        )
    ledger = _MATERIAL_RESERVATION_LEDGER
    if ledger is None:
        raise StuckError("compact steel requires an episode material ledger")
    # The opening fence is created before the steel packet is selected.  Keep
    # both operations under that same transaction identity: otherwise the
    # packet sees the fence's poles as a foreign reservation and tries to
    # manufacture poles from the steel it is meant to bootstrap.  The legacy
    # alias is adopted below for episodes that were started before this
    # identity was made canonical.
    steel_project = "conversion_steel-plate"
    _adopt_legacy_steel_seed_reservation(
        ledger, _transferable_or_available_stock(client, surface, force), emit,
    )
    path = ledger.path.with_suffix(".steel-seed.json")
    science_aprons = owned_outlet_apron_tiles(bridge, surface, force)
    reserved = (_steel_seed_reserved_tiles(science_aprons, state) if independent_only
                else set().union(science_aprons, *getattr(state, "reservations", {}).values()))
    reused = path.exists()
    if reused:
        plan = json.loads(path.read_text())
        if independent_only and not _is_independent_mined_steel_seed(plan, surface, force):
            raise _steel_iron_retirement_wait(lifecycle, submitted)
    elif independent_only:
        fallback = {"status": "no_plate_starter_site", "reference_point": list(reference_point)}
        plan = _mined_steel_seed_candidate(
            client, surface, force, reference_point, fallback=fallback, reserved_tiles=reserved,
        )
        if plan is None:
            raise _steel_iron_retirement_wait(
                lifecycle, submitted, extra_details={"independent_mined_fallback": fallback},
            )
        plan.update(surface=surface, force=force)
        if not _is_independent_mined_steel_seed(plan, surface, force):
            raise _steel_iron_retirement_wait(lifecycle, submitted)
        validate_build_plan(plan)
        emit(
            "  STEEL STARTER INDEPENDENT MINE: selected self-mined steel seed "
            "before iron replacement (no pioneer reliance)"
        )
    else:
        x, y = provider
        lua = (
            "local s=game.surfaces[" + json.dumps(surface) + "];local out={};"
            "for _,b in pairs(s.find_entities_filtered{type='transport-belt',force="
            + json.dumps(force) + ",area={{" + str(x-32) + "," + str(y-32)
            + "},{" + str(x+32) + "," + str(y+32) + "}}}) do local iron=false;"
            "for i=1,2 do for _,c in pairs(b.get_transport_line(i).get_contents()) do "
            "if c.name=='iron-plate' then iron=true end end end;"
            "if iron then out[#out+1]={b.position.x,b.position.y} end end;"
            "rcon.print(helpers.table_to_json(out))"
        )
        sources = [tuple(p) for p in json.loads(live_base.run_silent_command(client, lua).strip())]
        sources.sort(key=lambda p: math.dist(p, reference_point))
        occupied = live_base.occupied_tiles(client, surface, (x-45, y-45), (x+45, y+45))
        # Reserve the complete future refinery, not only today's live bodies.
        blocked = occupied | reserved
        checked = occupied_count = reserved_count = 0
        rejections = []
        plan = None
        for source in sources:
            for direction in VECTORS:
                for side in (-1, 1):
                    candidate = steel_seed(source, direction, pole_side=side)
                    overlap = planned_footprint_tiles(candidate) & blocked
                    checked += 1
                    if not overlap:
                        plan = candidate
                        break
                    live_overlap = overlap & occupied
                    reserved_overlap = overlap & reserved
                    occupied_count += bool(live_overlap)
                    reserved_count += bool(reserved_overlap)
                    if len(rejections) < 4:
                        rejections.append({
                            "source": list(source), "direction": direction, "pole_side": side,
                            "occupied_tile": min(live_overlap, default=None),
                            "reserved_tile": min(reserved_overlap, default=None),
                        })
                if plan is not None:
                    break
            if plan is not None:
                break
        if plan is not None:
            plan = _prefer_mined_steel(client, surface, force, ledger, reference_point, reserved, plan, emit)
        if plan is None:
            fallback = {"status": "no_plate_starter_site", "reference_point": list(reference_point)}
            plan = _mined_steel_seed_candidate(
                client, surface, force, reference_point, fallback=fallback, reserved_tiles=science_aprons,
            )
            if plan is None:
                raise ProductionPrerequisiteDeferred(
                    "no collision-free compact steel seed fits beside iron or on a free patch",
                    code="steel_seed_site_wait", state="planned",
                    details={"iron_provider": list(provider), "belt_feed_radius": 32, "belt_survey_radius": 45,
                             "iron_feed_belts": len(sources), "belt_candidates_checked": checked,
                             "belt_candidates_occupied": occupied_count, "belt_candidates_reserved": reserved_count,
                             "belt_rejections": rejections, "mined_fallback": fallback},
                )
        plan.update(surface=surface, force=force)
    _reserve_compact_steel(client, surface, force, ledger, plan, emit,
                           released=released, reused=reused)
    if not reused:
        path.write_text(json.dumps(plan, sort_keys=True))
    if reused and belt_allowed:
        _recover_steel_seed_source(client, bridge, surface, force, path, plan, provider, state, emit)
    _record_steel_seed_health(client, surface, force, path, plan, "before_submit", reused=reused)
    coverage_reserved = planned_footprint_tiles(plan) | (reserved if independent_only else science_aprons)
    _submit(client, bridge, surface, plan, steel_project, emit,
            stage_coverage=lambda: _ensure_plan_construction_coverage(
                client, bridge, surface, force, plan, emit,
                reserved_tiles=coverage_reserved),
            reservation_priority=_STEEL_STARTER_RESERVATION_PRIORITY)
    if _independent_steel_seed_enabled() and steel_project in ledger.dependency_claimants:
        live_stock = live_base.transferable_items(client, surface, force)
        pending = live_base.pending_construction_items(client, surface, force) if hasattr(client, "command") else {}
        uncommitted = {item: max(0, count - pending.get(item, 0)) for item, count in live_stock.items()}
        _release_steel_starter_chest_budget(ledger, stock=uncommitted)
    actions = plan["phases"][0]["actions"]
    positions = lambda name: [(a["position"]["x"], a["position"]["y"]) for a in actions if a["entity"] == name]
    furnaces = positions("electric-furnace")
    poles = positions("medium-electric-pole")
    output = positions("passive-provider-chest")[0]
    bring_stage_up(client, bridge, surface, force, "compact steel seed", furnaces[-1],
                   _plan_area(plan, padding=5), poles[-1], furnaces, emit,
                   logistic_chest_positions=[output])
    for pole in poles:
        _ensure_power_anchor_on_generated_network(client, bridge, surface, force, pole,
                                                  "compact steel seed", emit)
    stuck = _diagnose_machines(client, surface, furnaces, emit, bridge=bridge, force=force, grace_seconds=60)
    _record_steel_seed_health(client, surface, force, path, plan, "after_diagnosis", reused=reused)
    if "source_recovery" in plan:
        from orchestrator.steel_seed_recovery import save_seed, observe_seed_refeed, SteelSeedRecoveryWait
        try:
            observe_seed_refeed(client, surface, force, plan)
        except (SteelSeedRecoveryWait, ValueError) as error:
            raise ProductionPrerequisiteDeferred(str(error), code="steel_seed_source_wait", state="supply_wait") from error
        save_seed(path, plan)
    if stuck:
        raise ProductionPrerequisiteDeferred(str(stuck), code="steel_seed_output_wait", state="producing")
    return output


def _steel_district_collision(client, surface, force, plan, reserved, *, resume=False):
    """Reject live or reserved overlaps before spending a steel district bill."""
    from orchestrator.construction_coverage import infrastructure_collision_details
    from planners.plan_validation import entity_footprint_tiles

    placements = [(phase["name"], action) for phase in plan["phases"] for action in phase["actions"]
                  if action.get("action_type") in {"place_ghost", "place_entity"}]
    exact = {
        (a["entity"], native_construction_position(a["entity"], a["position"]["x"], a["position"]["y"])): force
        for _, a in placements
    } if resume else None
    # Only a resumed district has own placements to ignore; keep the default call shape otherwise.
    ignore = {"ignore_exact": exact} if exact else {}
    occupied = live_base.occupied_tiles(client, surface, *_plan_area(plan, padding=3), **ignore) | reserved
    blockers = []
    for phase, action in placements:
        overlap = sorted(entity_footprint_tiles(action) & occupied)
        if overlap:
            blockers.append({
                "phase": phase, "action_type": action["action_type"], "entity": action["entity"],
                "position": action["position"], "collision_tiles": [list(tile) for tile in overlap],
                "reason": "footprint_occupied_or_reserved",
            })
    if not blockers:
        return None
    details = infrastructure_collision_details("steel_district", surface, force, blockers)
    details["blocked_tiles"] = [tile for b in details["blockers"] for tile in b["collision_tiles"]]
    return StuckError("steel_district: footprint blocked before material reservation",
                      code="infrastructure_collision", details=details)


# A producer can reach steel promotion recursively through the chemical ladder.
_STEEL_SITE_SELECTION: ContextVar[dict | None] = ContextVar("steel_site_selection", default=None)


@contextmanager
def selecting_steel_site(steel_site: Mapping | None) -> Iterator[None]:
    token = _STEEL_SITE_SELECTION.set({"steel_site": steel_site})
    try:
        yield
    finally:
        _STEEL_SITE_SELECTION.reset(token)


def _steel_site_search_summary(search):
    radii = ", ".join(f"{anchor} {sorted(values)}" for anchor, values in search["radii"].items())
    rejected = ", ".join(f"{reason}={count}" for reason, count in sorted(search["rejected"].items()))
    return f"searched {search['candidate_count']} candidates (radii: {radii or 'none'}; rejected: {rejected or 'none'})"


def _steel_site_refusal(collision, alternate=None, *, search=None):
    if alternate is None:
        collision.details["cause"] = "no_alternate_site"
        message = f"{collision}. No alternate steel district site is available"
        if search is not None:
            collision.details["site_search"] = search
            message += f"; {_steel_site_search_summary(search)}"
    else:
        collision.details["alternate_steel_site"] = alternate["site"]
        message = f"{collision}. An alternate steel district site is available"
    return StuckError(message, code=collision.code, details=collision.details)


_STEEL_NEAR_RADII = (16, 32, 48)
_STEEL_OUTER_RADII = (64, 80, 96)
_STEEL_SOURCE_RADII = (16, 32, 48)
_STEEL_AXES = ((1, 0), (-1, 0), (0, 1), (0, -1))
_STEEL_RING = (*_STEEL_AXES, (1, 1), (1, -1), (-1, 1), (-1, -1))


def _steel_district_ring(label, anchor, radius, directions):
    return [(label, radius, (round(anchor[0] + dx * radius), round(anchor[1] + dy * radius)))
            for dx, dy in directions]


def _steel_seed_drill_positions() -> set[Point]:
    """Return drill coordinates owned by the independent steel seed when opt-in exclusion is armed."""
    config = active_session_config()
    if not (config and config.exclude_steel_seed_drills):
        return set()
    ledger = _MATERIAL_RESERVATION_LEDGER
    if ledger is None:
        return set()
    seed_path = ledger.path.with_suffix(".steel-seed.json")
    if not seed_path.exists():
        return set()
    try:
        plan = json.loads(seed_path.read_text())
    except (OSError, ValueError, TypeError):
        return set()
    drills: set[Point] = set()
    for phase in plan.get("phases") or ():
        for action in phase.get("actions") or ():
            if action.get("entity") == "electric-mining-drill":
                pos = action.get("position")
                if isinstance(pos, Mapping) and "x" in pos and "y" in pos:
                    drills.add((float(pos["x"]), float(pos["y"])))
    return drills


def _steel_iron_trunk_port(client, bridge, surface, force, emit) -> tuple[float, float, str] | None:
    """Allocate or verify a shared iron-plate trunk port for steel_district when a plate trunk already exists."""
    config = active_session_config()
    if not (config and config.steel_trunk_tail_feed):
        return None
    if bridge is None or not getattr(bridge, "episode_id", None) or not getattr(bridge, "script_output", None):
        return None
    from orchestrator import foundation_plate_trunks as trunks

    try:
        rows = trunks._load(trunks._path(bridge, surface, force), bridge.episode_id)
    except (OSError, ValueError):
        return None
    if "iron-plate" not in rows:
        return None
    spec = LINE_RECIPES["steel-plate"]
    furnace_rate = MACHINE_SPEEDS[spec["machine"]] / spec["craft_time"]
    iron_draw = (
        _STEEL_DISTRICT_FURNACES * furnace_rate
        * dict(zip(spec["ingredients"], spec["amounts"], strict=True))["iron-plate"]
    )
    try:
        return trunks.endpoint(
            client, bridge, surface, force, "iron-plate", "steel-plate", rate=iron_draw, emit=emit,
        )
    except WorkStateSignal as error:
        details = error.details or {}
        if not (config.steel_trunk_surplus_rate and error.code == "needs_extend"
                and details.get("reason") == "foundation_plate_capacity"):
            raise
        # The tail port is fed first, so a booking below the district's draw would starve the
        # science ports upstream. Keep the trunk for a district it can carry; otherwise feed
        # the district from the provider, as without ops_steel_trunk_tail_feed.
        surplus = details.get("standing_rate", 0.0) - details.get("reserved_rate", 0.0) - details.get("baseline_rate", 0.0)
        emit(f"  STEEL TRUNK PORT DEFERRED (ops_steel_trunk_surplus_rate): iron trunk surplus {surplus:.3f}/s "
             f"< steel district draw {iron_draw:.3f}/s; feeding the district from the iron provider")
        return None


def _steel_district_feeds(client, surface, force, provider, *, trunk_port=None):
    from planners.belt_bridge import DIRECTION_VECTORS
    from orchestrator.stage_transport import _through_belt_source

    source = _through_belt_source(client, surface, "iron-plate", provider)
    split_feeds, other_feeds = [], []
    anchor = provider
    if trunk_port is not None:
        px, py, heading = trunk_port
        if heading in DIRECTION_VECTORS:
            dx, dy = DIRECTION_VECTORS[heading]
            nxt = (px + dx, py + dy)
            anchor = (px, py)
            split_feeds.append(({"feed": "trunk_port", "trunk_port": [px, py]}, [], nxt, {
                "planned_belt_source": nxt, "through_flow_direction": heading,
            }))
    if source is not None:
        # Follow the existing output to its unused terminal. Keep the provider tap
        # and all live belts in place, whichever continuation fits.
        for _ in range(64):
            heading = live_base.transport_belt_direction_at(client, surface, source)
            if heading not in DIRECTION_VECTORS:
                break
            dx, dy = DIRECTION_VECTORS[heading]
            nxt = (source[0] + dx, source[1] + dy)
            entity = live_base.entity_at(client, surface, nxt)
            if entity is None:
                if trunk_port is None:
                    anchor = source
                for side in (-1, 1):
                    px, py = -dy * side, dx * side
                    split = {"name": "steel_iron_split", "actions": [{
                        "action_type": "place_ghost", "entity": "splitter", "direction": heading,
                        "position": {"x": nxt[0] + px / 2, "y": nxt[1] + py / 2},
                    }]}
                    branch = (nxt[0] + dx + px, nxt[1] + dy + py)
                    split_feeds.append(({"split_side": side}, [split], branch, {
                        "planned_belt_source": branch, "through_flow_direction": heading,
                    }))
                terminal = live_base.entity_at(client, surface, source) or {}
                if terminal.get("type") == "transport-belt" and terminal.get("force") == force:
                    other_feeds.append(({"feed": "terminal"}, [], nxt, {
                        "planned_belt_source": nxt, "through_flow_direction": heading,
                    }))
                break
            if entity.get("type") != "transport-belt":
                break
            source = nxt
    chest = live_base.entity_at(client, surface, provider) or {}
    if chest.get("type") in {"container", "logistic-container"} and chest.get("force") == force:
        other_feeds.append(({"feed": "provider"}, [], provider, {
            "allow_chest_source_to_belt": True, "use_chest_source": True,
        }))
    return anchor, split_feeds, other_feeds


def _plan_steel_district(client, surface, force, reference_point, reserved, steel_site, *,
                         exclude_site=None, search=None, trunk_port=None):
    """Find a complete clear district plan without reserving or building it."""
    from planners.smelter_block import generate_managed_refinery_plan, refinery_interfaces
    from planners.plan_validation import occupied_tile_indices, validate_no_collisions
    from orchestrator.stage_transport import _plan_belt_transport

    if search is None:
        search = {}
    search.update(candidate_count=0, radii={}, feeds=[], rejected={})

    def reject(reason):
        search["rejected"][reason] = search["rejected"].get(reason, 0) + 1

    iron = _bootstrap_state("iron-plate")
    if iron is None or iron.replacement_provider is None:
        reject("no_iron_source")
        raise ProductionPrerequisiteDeferred("steel district waits for its iron source")
    anchor, split_feeds, other_feeds = _steel_district_feeds(
        client, surface, force, iron.replacement_provider, trunk_port=trunk_port,
    )
    if not split_feeds and not other_feeds:
        reject("no_available_iron_feed")

    near = [site for radius in _STEEL_NEAR_RADII
            for site in _steel_district_ring("mall", reference_point, radius, _STEEL_AXES)]
    wider = [_steel_district_ring(label, centre, radius, _STEEL_RING)
             for label, centre, radii in (("iron_output", anchor, _STEEL_SOURCE_RADII),
                                           ("mall", reference_point, _STEEL_OUTER_RADII))
             for radius in radii]
    # Exhaust the old splitter shortlist first. Then try one ring at a time
    # to avoid surveying distant routes when a closer site already works.
    groups = ((split_feeds, near), *((split_feeds, ring) for ring in wider),
              *(([feed], ring) for feed in other_feeds for ring in (*wider, near)))
    first_collision = None
    initial_collision = None
    tried = set()
    feed_collisions = {}
    for feeds, origins in groups:
        plans = []
        for feed, phases, source, route_kwargs in feeds:
            feed_name = feed.get("feed", "splitter")
            # A trunk_port feed carries a JSON list; key on a hashable copy, keep `site` JSON-shaped.
            feed_key = tuple((k, tuple(v) if isinstance(v, list) else v) for k, v in feed.items())
            for label, radius, (ox, oy) in origins:
                site = {**feed, "origin": [ox, oy]}
                key = (feed_key, ox, oy)
                if key in tried or site == exclude_site or (steel_site is not None and site != steel_site):
                    continue
                tried.add(key)
                search["candidate_count"] += 1
                radii = search["radii"].setdefault(label, [])
                if radius not in radii:
                    radii.append(radius)
                if feed_name not in search["feeds"]:
                    search["feeds"].append(feed_name)
                if feed_key not in feed_collisions:
                    fixed = phases
                    if feed_name in {"terminal", "trunk_port"}:
                        # The router treats its starting tile as owned. Check this
                        # proposed handoff against real footprints and reservations first.
                        fixed = [{"name": "steel_iron_feed", "actions": [{
                            "action_type": "place_ghost", "entity": "transport-belt",
                            "position": {"x": source[0], "y": source[1]},
                        }]}]
                    feed_collisions[feed_key] = (
                        _steel_district_collision(client, surface, force, {"phases": fixed}, reserved) if fixed else None
                    )
                collision = feed_collisions[feed_key]
                if not collision:
                    plan = generate_managed_refinery_plan(
                        "steel-plate", _STEEL_DISTRICT_FURNACES, origin_x=ox, origin_y=oy, variant="basic")
                    collision = _steel_district_collision(client, surface, force, plan, reserved)
                if search["candidate_count"] == 1:
                    # A later hypothetical footprint can overlap even when the first site works.
                    initial_collision = collision
                if collision:
                    collision.details.setdefault("steel_site", site)
                    first_collision = first_collision or collision
                    reject("footprint_occupied_or_reserved")
                    continue
                interface = refinery_interfaces(_STEEL_DISTRICT_FURNACES, origin_x=ox, origin_y=oy, variant="basic")
                plan["phases"] = phases + plan["phases"]
                footprint = occupied_tile_indices([("steel_district", plan)])
                try:
                    route, _, _ = _plan_belt_transport(
                        client, surface, force, "iron-plate", source, interface.ore_inputs[0],
                        reuse_existing=False, additional_blocked=footprint | reserved,
                        max_belt_route_tiles=256, destination_is_belt=True,
                        required_belt_type="transport-belt", defer_required_tier_affordability=True,
                        **route_kwargs,
                    )
                except (StuckError, ProductionPrerequisiteDeferred, ValueError) as error:
                    code = getattr(error, "code", "belt_route_invalid")
                    reject("belt_route_unroutable" if code == "untyped_stuck" else code)
                    continue
                if feed_name in {"terminal", "trunk_port"} and (
                    not route or tuple(route[0]["position"][axis] for axis in ("x", "y")) != source
                    or (route[0].get("underground_type") == "input"
                        and route[0].get("direction") != route_kwargs["through_flow_direction"])
                ):
                    reject("terminal_handoff_unroutable")
                    continue
                plan["phases"].append({"name": "steel_iron_feed", "actions": route})
                plan.update(surface=surface, force=force)
                try:
                    validate_no_collisions([("steel_district", plan)])
                except ValueError:
                    reject("plan_collision")
                    continue
                plans.append((len(route), plan, interface, site))
        # Keep the existing shortlist and shortest-route choice where it works.
        for _, plan, interface, site in sorted(plans, key=lambda p: p[0]):
            collision = _steel_district_collision(client, surface, force, plan, reserved)
            if collision:
                collision.details["steel_site"] = site
                first_collision = first_collision or collision
                initial_collision = initial_collision or collision
                reject("footprint_occupied_or_reserved")
                continue
            return ({"plan": plan, "provider": interface.provider, "power": interface.power_anchor, "site": site},
                    initial_collision)
    return None, first_collision


# ops_steel_seed_starvation_refeed: one health read per window of wall time, not per recursion.
_STEEL_SEED_REFEED_CHECKED_AT = [float("-inf")]
_STEEL_SEED_REFEED_INTERVAL_SECONDS = 10.0


def _steel_seed_refeed_sidecar(ledger: MaterialReservationLedger):
    return ledger.path.with_suffix(".steel-seed-refeed.json")


def _refeed_starved_steel_seed(client, bridge, surface, force, emit) -> None:
    """ops_steel_seed_starvation_refeed: feed a dead compact seed's steel furnace from the network.

    The seed is the managed steel source for the rest of the run, so nothing re-checks it once
    built. Live Wave 6 (s206152, s206155, s99615): its one-drill source stopped after 630-984
    steel, poles and the six-furnace district starved on that same steel, and the network held
    4,800 iron plates. Called before any steel or steel-consumer production; failures only emit.
    """
    config = active_session_config()
    if not (config and config.steel_seed_starvation_refeed) or not hasattr(client, "command"):
        return
    ledger = _MATERIAL_RESERVATION_LEDGER
    if ledger is None:
        return
    seed_path = ledger.path.with_suffix(".steel-seed.json")
    district_path = ledger.path.with_suffix(".steel-district.json")
    if not seed_path.exists() or (
        district_path.exists() and json.loads(district_path.read_text()).get("seed_retired")
    ):
        return
    now = time.monotonic()
    if now - _STEEL_SEED_REFEED_CHECKED_AT[0] < _STEEL_SEED_REFEED_INTERVAL_SECONDS:
        return
    _STEEL_SEED_REFEED_CHECKED_AT[0] = now
    from orchestrator.steel_seed_recovery import (
        plan_starved_seed_refeed, save_seed, starvation_refeed_commission, SteelSeedRecoveryWait,
        SteelSeedRefeedCoverageWait,
    )
    sidecar = _steel_seed_refeed_sidecar(ledger)
    # ops_steel_seed_refeed_logistic_coverage: only a requester inside a logistic network is commissioned.
    coverage = {"require_coverage": True} if config.steel_seed_refeed_logistic_coverage else {}
    try:
        seed = json.loads(seed_path.read_text())
        submitted = sidecar.exists() and json.loads(sidecar.read_text()).get("submitted")
        # A submitted feed is not done until its built chest requests iron and the furnace crafts.
        step = starvation_refeed_commission(client, surface, force, seed, sidecar, **coverage) if submitted else None
        record = None if submitted else plan_starved_seed_refeed(client, surface, force, seed, sidecar, **coverage)
    except SteelSeedRefeedCoverageWait as wait:
        # The last free intake may be outside the network. Cover it first,
        # then recheck occupancy and stock before committing any feed hardware.
        _cover_starved_steel_seed_refeed(client, bridge, surface, force, seed,
                                        wait.positions[0], wait.candidate, emit)
        emit(f"  STEEL SEED STARVATION REFEED WAIT ({wait.code}, ops_steel_seed_refeed_logistic_coverage): "
             f"{wait}; no uncovered feed is commissioned")
        return
    except (SteelSeedRecoveryWait, ValueError, KeyError, TypeError, OSError, RuntimeError) as error:
        emit(f"  STEEL SEED STARVATION REFEED WAIT: {error}")
        return
    if step is not None and step["state"] == "uncovered":
        _cover_starved_steel_seed_refeed(client, bridge, surface, force, seed,
                                        step["uncovered"], step["plan"], emit)
        if step["changed"]:
            emit(f"  STEEL SEED STARVATION REFEED WAIT (steel_seed_refeed_coverage_wait): "
                 f"paid requester at {tuple(step['uncovered'])} outside logistic coverage, not configured")
        return
    if step is not None:
        _commission_starved_steel_seed_refeed(client, bridge, surface, force, step, emit)
        return
    if record is None:
        return
    repair = record["plan"]
    emit(f"  STEEL SEED STARVATION REFEED (ops_steel_seed_starvation_refeed): seed source {record['evidence']} "
         f"at {record['observed']['crafts']} steel crafts; feeding its steel furnace from a stocked requester")
    try:
        _submit(client, bridge, surface, repair, "steel_seed_starvation_refeed", emit,
                stage_coverage=lambda: _ensure_plan_construction_coverage(
                    client, bridge, surface, force, repair, emit,
                    reserved_tiles=planned_footprint_tiles(repair)),
                reservation_priority=_STEEL_STARTER_RESERVATION_PRIORITY, require_funded=True)
    except (MaterialShortage, ProductionPrerequisiteDeferred, StuckError) as error:
        emit(f"  STEEL SEED STARVATION REFEED WAIT: {error}")
        return
    state = json.loads(sidecar.read_text()) if sidecar.exists() else {}
    save_seed(sidecar, {**state, **record, "submitted": True})


def _commission_starved_steel_seed_refeed(client, bridge, surface, force, step, emit) -> None:
    """Restore the feed's owned ghosts or write its iron request; never raises into the caller."""
    name = step["state"]
    if name in {"unplaced", "configure"}:
        plan = step["plan"]
        owner = "steel_seed_starvation_refeed" + ("_configure" if name == "configure" else "")
        funded = {} if name == "configure" else {
            "stage_coverage": lambda: _ensure_plan_construction_coverage(
                client, bridge, surface, force, plan, emit, reserved_tiles=planned_footprint_tiles(plan)),
            "reservation_priority": _STEEL_STARTER_RESERVATION_PRIORITY, "require_funded": True}
        try:
            _submit(client, bridge, surface, plan, owner, emit, **funded)
        except (MaterialShortage, ProductionPrerequisiteDeferred, StuckError, WorkStateSignal) as error:
            emit(f"  STEEL SEED STARVATION REFEED WAIT: {error}")
            return
        if name == "configure":
            chest = plan["phases"][0]["actions"][0]
            request = chest["logistic_request"]
            emit(f"  STEEL SEED STARVATION REFEED CONFIGURED (ops_steel_seed_starvation_refeed): built requester at "
                 f"({chest['position']['x']}, {chest['position']['y']}) requested {step['requested']}; "
                 f"now requests {request['name']} x{request['count']}")
    elif name == "delivered":
        delivered = step["delivered"]
        emit(f"  STEEL SEED STARVATION REFEED DELIVERED (ops_steel_seed_starvation_refeed): steel furnace crafts "
             f"{delivered['baseline']} -> {delivered['crafts']} from the configured requester")
    elif step["changed"]:
        emit(f"  STEEL SEED STARVATION REFEED WAIT: starvation feed is {name}")


def _cover_starved_steel_seed_refeed(client, bridge, surface, force, seed, endpoint, repair, emit) -> None:
    """Keep both footprints clear while the existing roboport planner extends coverage."""
    position = tuple(endpoint)
    reserved = planned_footprint_tiles(seed) | planned_footprint_tiles(repair)
    try:
        acted = ensure_logistic_coverage(client, bridge, surface, force, [position], emit, reserved_tiles=reserved)
    except (MaterialShortage, ProductionPrerequisiteDeferred, StuckError, WorkStateSignal) as error:
        emit(f"  STEEL SEED STARVATION REFEED WAIT (steel_seed_refeed_coverage_wait): "
             f"requester at {position} awaits logistic coverage: {error}")
        return
    if acted:
        emit(f"  STEEL SEED STARVATION REFEED: logistic coverage extension submitted for {position}")


def _steel_seed_furnace_crafts(client, surface: str, force: str) -> int | None:
    """Lifetime crafts of the recorded compact seed's steel furnace (its last electric furnace)."""
    ledger = _MATERIAL_RESERVATION_LEDGER
    if ledger is None:
        return None
    seed_path = ledger.path.with_suffix(".steel-seed.json")
    try:
        seed = json.loads(seed_path.read_text()) if seed_path.exists() else None
        furnaces = [a for p in (seed or {}).get("phases", ()) for a in p["actions"]
                    if a.get("entity") == "electric-furnace"]
        if not furnaces:
            return None
        health = live_base.plan_entity_health(
            client, surface, force, {"phases": [{"name": "steel_seed_furnace", "actions": [furnaces[-1]]}]})
    except (OSError, RuntimeError, ValueError, KeyError, TypeError):
        return None
    row = health["entities"][0]
    crafts = row.get("lifetime_crafts")
    if not row["found"] or row.get("reads", {}).get("lifetime_crafts") != "value" or type(crafts) is not int:
        return None
    return crafts


def _repair_steel_seed_outlet(client, bridge, surface, force, emit) -> None:
    """ops_steel_seed_capability_credit: a credited seed whose outlet is gone is not producing.

    The cached seed outlet was returned as producing 24 times while that chest was gone and the
    full furnace held 100 steel (Wave 2 C0-research-s206152). Before that credit is reused,
    re-place only the seed's recorded chest as a funded ghost and report a typed construction
    wait until bots rebuild it. A recorded district owns the seed's retirement, so it is skipped.
    """
    config = active_session_config()
    ledger = _MATERIAL_RESERVATION_LEDGER
    cached = MANAGED_INTERMEDIATE_SOURCES.get("steel-plate")
    if not (config and config.steel_seed_capability_credit) or ledger is None or cached is None:
        return
    seed_path = ledger.path.with_suffix(".steel-seed.json")
    if not hasattr(client, "command") or not seed_path.exists() or ledger.path.with_suffix(".steel-district.json").exists():
        return
    from orchestrator.steel_seed_recovery import missing_seed_outlet, seed_outlet, SteelSeedRecoveryWait
    try:
        plan = json.loads(seed_path.read_text())
        outlet = seed_outlet(plan)["position"]
        if tuple(cached) != (outlet["x"], outlet["y"]):
            return  # The credited source is not this seed.
        missing = missing_seed_outlet(client, surface, force, plan)
    except (SteelSeedRecoveryWait, ValueError, KeyError, TypeError, OSError, RuntimeError) as error:
        emit(f"  STEEL SEED OUTLET CHECK UNKNOWN: {error}")
        return
    if missing is None:
        return
    position = tuple(missing["position"])
    repair = missing["plan"]
    if repair is not None:
        emit(f"  STEEL SEED OUTLET REPAIR (ops_steel_seed_capability_credit): owned outlet at {position} is gone; "
             "re-placing its recorded chest ghost")
        # A new owner would queue behind the very chest projects waiting for this steel.
        _submit(client, bridge, surface, repair, "steel_seed_outlet_repair", emit,
                reservation_owner="conversion_steel-plate",
                stage_coverage=lambda: _ensure_plan_construction_coverage(
                    client, bridge, surface, force, repair, emit, reserved_tiles=planned_footprint_tiles(plan)),
                reservation_priority=_STEEL_STARTER_RESERVATION_PRIORITY, require_funded=True)
    raise ProductionPrerequisiteDeferred(
        f"compact steel seed outlet at {position} waits for construction; the seed is not producing",
        code="steel_seed_outlet_wait", state="constructing",
        details={"item": "steel-plate", "outlet": list(position), "construction": missing["construction"],
                 "repair_submitted": repair is not None})


def _promote_compact_steel(client, bridge, surface, force, reference_point, emit, *, steel_site=None):
    """Build a complete replacement and observe delivery before recovering its seed."""
    from orchestrator.science_feedstocks import _district_reserved_tiles
    selection = _STEEL_SITE_SELECTION.get()
    if selection is not None and steel_site is None:
        steel_site = selection.get("steel_site")
    ledger = _MATERIAL_RESERVATION_LEDGER
    if ledger is None:
        return None
    seed_path = ledger.path.with_suffix(".steel-seed.json")
    if not seed_path.exists():
        return None
    path = ledger.path.with_suffix(".steel-district.json")
    record = json.loads(path.read_text()) if path.exists() else None
    if record and record.get("complete"):
        return tuple(record["provider"])
    native = hasattr(client, "command")
    reserved = _district_reserved_tiles(bridge) if native and (surface, force) == ("nauvis", "player") else set()
    config = active_session_config()
    if config and config.steel_trunk_tail_feed and native and (surface, force) == ("nauvis", "player"):
        from orchestrator.foundation_plate_trunks import reserved_branch_tiles
        reserved = reserved | reserved_branch_tiles(bridge, surface, force)
    first_collision = None
    if record and native:
        first_collision = _steel_district_collision(client, surface, force, record["plan"], reserved, resume=True)
        different_site = steel_site is not None and record.get("site") != steel_site
        if first_collision or different_site:
            installed = live_base.plan_construction_status(client, surface, force, record["plan"])
            if first_collision:
                first_collision.details["steel_site"] = record.get("site")
            if installed["installed"] or installed["pending"]:
                # A replacement with native construction evidence keeps its exact paid footprint.
                if first_collision:
                    raise _steel_site_refusal(first_collision, search={
                        "candidate_count": 0, "radii": {}, "feeds": [], "rejected": {"committed_site": 1},
                    })
                raise ProductionPrerequisiteDeferred(
                    "steel district has a committed site", code="steel_district_site_committed",
                    details={"steel_site": record.get("site")},
                )
            record = None
    if record is None:
        trunk_port = _steel_iron_trunk_port(client, bridge, surface, force, emit) if native else None
        if trunk_port is not None and (surface, force) == ("nauvis", "player"):
            from orchestrator.foundation_plate_trunks import reserved_branch_tiles
            reserved = reserved | reserved_branch_tiles(bridge, surface, force)
        search = {}
        try:
            record, collision = _plan_steel_district(
                client, surface, force, reference_point, reserved, steel_site, search=search,
                exclude_site=(first_collision.details.get("steel_site")
                              if selection is not None and first_collision and steel_site is None else None),
                trunk_port=trunk_port,
            )
        except ProductionPrerequisiteDeferred:
            if first_collision:
                raise _steel_site_refusal(first_collision, search=search) from None
            raise
        first_collision = first_collision or collision
        if selection is not None and first_collision and steel_site is not None and record is None:
            try:
                alternate, _ = _plan_steel_district(
                    client, surface, force, reference_point, reserved, None, exclude_site=steel_site, search=search,
                    trunk_port=trunk_port,
                )
            except ProductionPrerequisiteDeferred:
                raise _steel_site_refusal(first_collision, search=search) from None
            raise _steel_site_refusal(first_collision, alternate, search=search)
        if first_collision and (record is None or (selection is not None and steel_site is None)):
            raise _steel_site_refusal(first_collision, record, search=search)
        if record is None:
            raise ProductionPrerequisiteDeferred(
                f"no clear steel district site; {_steel_site_search_summary(search)}",
                code=("steel_district_site_unavailable" if steel_site is not None
                      else "production_prerequisite_deferred"),
                details={"cause": "no_alternate_site" if steel_site is None else "selected_site_unavailable",
                         "steel_site": steel_site, "site_search": search,
                         "item": "steel-plate", "prerequisite": "iron-plate"},
            )
        if first_collision or steel_site is not None:
            emit(f"STEEL DISTRICT ALTERNATE SITE: {record['site']}")
        assert_affordable(client, surface, force, record["plan"], "steel_district", emit, reserve_project=True)
        path.write_text(json.dumps(record, sort_keys=True))
    plan = record["plan"]
    _submit(client, bridge, surface, plan, "steel_district", emit,
            stage_coverage=lambda: _ensure_plan_construction_coverage(client, bridge, surface, force, plan, emit,
                reserved_tiles=planned_footprint_tiles(plan)))
    machines = [(a["position"]["x"], a["position"]["y"]) for p in plan["phases"] for a in p["actions"] if a["entity"]=="electric-furnace"]
    output = tuple(record["provider"])
    _, progress = live_base.machine_health(client, surface, machines)
    delivered = record.get("delivery_observed", False) or (
        any(progress.get(p, 0) >= 1000 for p in machines)
        and live_base.chest_contents(client, surface, output).get("steel-plate", 0) > 0)
    if not delivered and not record.get("seed_retired"):
        def first_steel_delivery():
            _, counters = live_base.machine_health(client, surface, machines)
            if (any(counters.get(p, 0) >= 1000 for p in machines)
                    and live_base.chest_contents(client, surface, output).get("steel-plate", 0) > 0):
                record["delivery_observed"] = True
                path.write_text(json.dumps(record, sort_keys=True))
                raise ProductionPrerequisiteDeferred(
                    "steel first delivery observed; retiring seed on next pass",
                    code="steel_seed_retirement_ready", state="retiring")
        bring_stage_up(client, bridge, surface, force, "steel district", machines[0], _plan_area(plan, padding=5),
                       tuple(record["power"]), machines, emit, logistic_chest_positions=[output],
                       on_observation=first_steel_delivery)
        raise ProductionPrerequisiteDeferred("steel replacement waits for first delivery to its provider", state="producing")
    _ensure_power_anchor_on_generated_network(client, bridge, surface, force,
        tuple(record["power"]), "steel first-output replacement", emit)
    seed = json.loads(seed_path.read_text())
    poles = []
    removal = []
    for phase in seed["phases"]:
        for action in phase["actions"]:
            if action["entity"] == "medium-electric-pole":
                poles.append((action["entity"], (action["position"]["x"], action["position"]["y"])))
            else:
                removal.append({"action_type":"remove_entity", "entity":action["entity"], "position":action["position"]})
    if not record.get("seed_retired"):
        from orchestrator.steel_seed_recovery import logistic_refeed_retirement_actions, SteelSeedRecoveryWait
        try:
            removal.extend(logistic_refeed_retirement_actions(seed))
        except SteelSeedRecoveryWait as error:
            raise ProductionPrerequisiteDeferred(str(error), code="steel_seed_source_wait", state="supply_wait") from error
        from orchestrator.steel_seed_recovery import starvation_refeed_retirement_actions
        removal.extend(starvation_refeed_retirement_actions(_steel_seed_refeed_sidecar(ledger)))
        retire_entities_via_bots(client, bridge, surface, force,
            {"surface":surface,"force":force,"phases":[{"name":"retire_steel_seed","actions":removal}]}, "retire_steel_seed", emit)
        _retire_unused_starter_power_branch(client, bridge, surface, force, poles, "steel-plate", emit)
        record["seed_retired"] = True
        path.write_text(json.dumps(record, sort_keys=True))
    bring_stage_up(client, bridge, surface, force, "steel district", machines[0], _plan_area(plan, padding=5),
                   tuple(record["power"]), machines, emit, logistic_chest_positions=[output])
    if _diagnose_machines(client, surface, machines, emit, bridge=bridge, force=force, grace_seconds=60):
        raise ProductionPrerequisiteDeferred("steel replacement waits for remaining capacity", state="producing")
    record["complete"] = True
    path.write_text(json.dumps(record, sort_keys=True))
    return output


_OIL_LADDER_STEEL_ITEMS = frozenset({
    "oil-refinery", "chemical-plant", "pumpjack", "offshore-pump",
})


def _oil_ladder_waits_on_steel_seed(client, surface, force) -> bool:
    """Whether the oil ladder is underway while steel is still seed-only.

    2026-09-11: an episode died after 100 non-progress passes with its
    oil-refinery loan building at 0/1 on steel-plate (22 in containers, 1
    transferable) while the 6-furnace steel promotion waited on
    advanced-circuit production -- which itself waits on plastic, oil, and
    steel. A live oil-ladder loan plus proven seed steel breaks that
    circular gate; the normal advanced-circuit gate still governs otherwise.
    """
    try:
        loans = active_bootstrap_loans(client, surface, force)
    except Exception:
        return False
    if not any(
        getattr(loan, "target_item", None) in _OIL_LADDER_STEEL_ITEMS
        for loan in loans or ()
    ):
        return False
    try:
        if not _production_started(client, surface, force, "steel-plate"):
            return False
    except Exception:
        return False
    try:
        if _power_generation_capability_started(client, surface, force):
            return False
    except Exception:
        pass
    return True


# Lever ``steel_demand_unlocks_promotion``: requested steel is weighed against
# five minutes of the compact seed (~37 plates from one furnace), and the
# promoted district's full iron draw against the built iron line.
_STEEL_SEED_DEMAND_HORIZON_SECONDS = 300.0
_STEEL_DISTRICT_FURNACES = 6  # _promote_compact_steel's managed refinery


def _steel_demand_unlocks_promotion(
    client: RconClient, surface: str, force: str, requested: int,
    emit: Callable[[str], None], *, refuse_typed: bool = False,
    seed_blocked: bool = False,
) -> bool:
    """Lever ``steel_demand_unlocks_promotion``: measured steel demand admits pre-AC promotion.

    2026-09-11 and Oct 17: the six-furnace promotion waited on advanced
    circuits, which wait on plastic and oil, which consume steel.  Unmet demand is
    the requested stock above live steel plus every active bill's unreserved
    steel.  It must exceed what the seed furnaces deliver over the horizon, and
    the built iron line must already cover the district's full iron draw.  A
    starved iron line keeps the seed.  A committed district record resumes.
    When ``seed_blocked`` is true (the compact seed is exhausted with no legal
    refeed intake), the seed's effective capacity is zero so promotion unlocks
    as soon as iron covers the district.

    ``refuse_typed`` (Laya's explicit promotion request) turns each refusal into
    a typed deferral instead of a silent fall-back to the seed's output: an
    iron line short of the district is ``needs_extend`` naming iron-plate.
    """
    if not _session_lever("steel_demand_unlocks_promotion"):
        return False

    def refuse(message: str, code: str, **details: object) -> bool:
        emit(f"  STEEL DEMAND GATE: {message}; keeping the seed")
        if refuse_typed:
            raise ProductionPrerequisiteDeferred(
                f"steel district promotion refused: {message}", code=code,
                state="supply_wait" if code == "needs_extend" else "planned", details=details)
        return False

    ledger = _MATERIAL_RESERVATION_LEDGER
    if ledger is None or not ledger.path.with_suffix(".steel-seed.json").exists():
        # Before the seed exists this is the seed's own build path: only an explicit request hears why.
        return refuse_typed and refuse("no compact steel seed is recorded", "steel_promotion_no_seed")
    if ledger.path.with_suffix(".steel-district.json").exists():
        return True  # A reserved, submitted promotion is finished, never abandoned.
    spec = LINE_RECIPES["steel-plate"]
    furnace_rate = MACHINE_SPEEDS[spec["machine"]] / spec["craft_time"]
    seed_capacity = (
        0.0 if seed_blocked else
        STEEL_BASELINE_FURNACES * furnace_rate * spec.get("product_amount", 1)
        * _STEEL_SEED_DEMAND_HORIZON_SECONDS
    )
    try:
        stock = int(_transferable_or_available_stock(client, surface, force).get("steel-plate", 0))
        open_bills = sum(
            max(0, int(project.required.get("steel-plate", 0)) - int(project.reserved.get("steel-plate", 0)))
            for project_id, project in ledger.projects.items()
            if ledger.project_is_active(project_id)
        )
        iron_furnaces, iron_drills = _iron_capacity_for_fast_belts(client, surface, force)
    except Exception as error:  # noqa: BLE001 -- unknown demand or capacity keeps the gate closed
        return refuse(f"survey failed ({type(error).__name__}: {error})", "steel_promotion_survey_unavailable")
    demand = max(0, int(requested) - stock) + open_bills
    if not seed_blocked and demand <= seed_capacity:
        return refuse(
            f"steel demand {demand} is within the seed's {seed_capacity:.0f} per "
            f"{_STEEL_SEED_DEMAND_HORIZON_SECONDS:.0f}s", "steel_promotion_within_seed",
            requested=int(requested), stock=stock, open_bills=open_bills, demand=demand,
            seed_capacity=seed_capacity)
    iron_draw = (
        _STEEL_DISTRICT_FURNACES * furnace_rate
        * dict(zip(spec["ingredients"], spec["amounts"], strict=True))["iron-plate"]
    )
    furnaces_needed = smelter_count_for_draw("iron-plate", iron_draw)
    drills_needed = math.ceil(iron_draw / stage_extraction.ELECTRIC_DRILL_ITEMS_PER_SECOND - 1e-9)
    if iron_furnaces < furnaces_needed or iron_drills < drills_needed:
        return refuse(
            f"steel demand {demand} exceeds the seed's {seed_capacity:.0f}, but iron has "
            f"{iron_furnaces}/{furnaces_needed} furnaces and {iron_drills}/{drills_needed} drills "
            f"for the district's {iron_draw:.2f}/s", "needs_extend",
            gate="steel_demand_promotion", extraction="iron-plate", target_item="steel-plate", family="extend",
            measured={"furnaces": iron_furnaces, "drills": iron_drills},
            required={"furnaces": furnaces_needed, "drills": drills_needed}, demand=demand)
    if seed_blocked:
        emit(
            "STEEL DEMAND GATE (ops_steel_demand_unlocks_promotion): compact steel seed "
            f"has no legal refeed intake and iron covers the district ({iron_furnaces} furnaces, "
            f"{iron_drills} drills); promoting before advanced circuits"
        )
    else:
        emit(
            "STEEL DEMAND GATE (ops_steel_demand_unlocks_promotion): steel demand "
            f"{demand} exceeds the seed's {seed_capacity:.0f} per {_STEEL_SEED_DEMAND_HORIZON_SECONDS:.0f}s "
            f"and iron covers the district ({iron_furnaces} furnaces, {iron_drills} drills); "
            "promoting before advanced circuits"
        )
    return True


def _prep_steel_district(client, bridge, surface, force, reference_point, mall_targets, emit, *, steel_site=None):
    ledger = _MATERIAL_RESERVATION_LEDGER
    if ledger is None or not ledger.path.with_suffix(".steel-seed.json").exists():
        return False
    path = ledger.path.with_suffix(".steel-district.json")
    if path.exists() and json.loads(path.read_text()).get("complete"):
        return False
    if not _power_generation_capability_started(client, surface, force):
        if _oil_ladder_waits_on_steel_seed(client, surface, force):
            emit(
                "STEEL DISTRICT LADDER: oil ladder underway on seed steel; "
                "promoting before advanced circuits"
            )
        elif not _steel_demand_unlocks_promotion(
            client, surface, force, int(mall_targets.get("steel-plate", 0)), emit,
        ):
            return False
    try:
        output = _promote_compact_steel(
            client, bridge, surface, force, reference_point, emit,
            **({"steel_site": steel_site} if steel_site is not None else {}),
        )
    except MaterialShortage as shortage:
        add_demands(mall_targets, shortage)
        _mark_binding_demands(shortage)
        emit(f"STEEL DISTRICT SUPPLY: {shortage.required}; keeping the compact seed")
        return False
    except StuckError:
        raise
    except WorkStateSignal as deferred:
        config = active_session_config()
        if not isinstance(deferred, ProductionPrerequisiteDeferred) and not (config and config.steel_trunk_tail_feed):
            raise
        emit(f"STEEL DISTRICT WAIT: {deferred}; keeping the compact seed")
        return False
    if output is not None:
        MANAGED_INTERMEDIATE_SOURCES["steel-plate"] = output
        return True
    return False


def _use_presteel_starter_power(
    plan: dict, stock: Mapping[str, int] | None = None,
) -> tuple[dict, str]:
    """Keep the first steel furnace's power bill outside its own dependency.

    The normal conversion scaffold uses a substation and medium poles.  Both
    require steel, so making them material-funded made the first steel furnace
    wait on the steel it was supposed to create. Already-stocked medium poles
    are not cyclic, however, and avoid the small-pole recipe's unproducible wood
    leaf. Retain them when stock funds every anchor, otherwise use the
    layout's stocked substation before resorting to small poles.
    """
    medium_actions = [
        action
        for phase in plan["phases"] for action in phase["actions"]
        if action.get("entity") == "medium-electric-pole"
    ]
    if not medium_actions:
        raise StuckError("steel starter layout has no local power anchors")
    if int((stock or {}).get("medium-electric-pole", 0)) >= len(medium_actions):
        return strip_local_power(plan, remove_substations=True), "medium-electric-pole"
    substations = [
        action for phase in plan["phases"] for action in phase["actions"]
        if action.get("entity") == "substation"
    ]
    if substations and int((stock or {}).get("substation", 0)) >= len(substations):
        # Keep the planner's collision-checked, full-row supply geometry.
        # Stocked substations do not depend on steel we have yet to make.
        for phase in plan["phases"]:
            phase["actions"] = [
                action for action in phase["actions"]
                if action.get("entity") != "medium-electric-pole"
            ]
        return plan, "substation"
    for phase in plan["phases"]:
        phase["actions"] = [
            action for action in phase["actions"]
            if action.get("entity") != "substation"
        ]
    for phase in plan["phases"]:
        for action in phase["actions"]:
            if action.get("entity") == "medium-electric-pole":
                action["entity"] = "small-electric-pole"
    return plan, "small-electric-pole"


def _steel_starter_power_seed_bill() -> dict[str, int]:
    """Derive the finite pole seed from the actual one-furnace layout."""
    plan = LocalLayoutPlanner().generate_line_layout(
        "steel-plate", STEEL_BASELINE_FURNACES, 0, 0,
        belt_type="transport-belt", inserter_type="inserter",
        feed_style="chest", terminal_collector=True,
    )
    plan = strip_local_power(plan, remove_substations=True)
    _side_sample_plate_output(
        plan, (0, 0), STEEL_BASELINE_FURNACES, "transport-belt",
        tap_inserter_type="inserter",
    )
    count = plan_material_bill(plan).get("medium-electric-pole", 0)
    if count <= 0:
        raise StuckError("steel starter layout has no reservable power anchors")
    return {"medium-electric-pole": count}


def build_conversion_stage(
    client: RconClient, bridge: GameBridge, surface: str, force: str, recipe: str,
    ingredient_sources: dict[str, Point], reference_point: Point, emit: Callable[[str], None],
    *, placement_origin: Point | None = None,
    machine_count: int = _DEFAULT_MACHINE_COUNT,
    zero_provider: bool = False,
    max_belt_route_tiles: int | None = None,
    belt_type: str = _DEFAULT_BELT,
    inserter_type: str | None = None,
    allow_logistic_inputs: bool = False,
    terminal_provider_only: bool = False,
    provider_stock_target: int | None = None,
    force_belt_inputs: bool = False,
    flow_direction: str = "east",
    side_tap_output: bool = False,
    direct_sideload_ingredients: frozenset[str] = frozenset(),
    full_bus_ingredients: frozenset[str] = frozenset(),
    required_route_belt_type: str | None = None,
) -> Point:
    """Build a conversion row and connect its declared upstream sources."""
    if inserter_type is None:
        inserter_type = _stage_inserter_type(
            client, surface, force, recipe, machine_count, belt_type,
            flow_direction, emit,
        )
    ingredients = frozenset(LINE_RECIPES[recipe]["ingredients"])
    # Plate conversions already own a direct inlet and their starter power geometry.
    allow_chest_export = (
        terminal_provider_only and len(ingredients) == 1
        and recipe not in {"iron-plate", "copper-plate", "steel-plate"}
    )
    if allow_chest_export:
        direct_sideload_ingredients = full_bus_ingredients = ingredients
    if direct_sideload_ingredients - full_bus_ingredients and flow_direction != "east":
        raise ValueError("direct sideload conversion stages currently require east flow")
    if not direct_sideload_ingredients:
        feed_style = "chest"
    else:
        unknown = direct_sideload_ingredients - ingredients
        if unknown:
            raise ValueError(f"{recipe} has no direct sideload ingredient(s): {sorted(unknown)}")
        feed_style = "sideload"
    if not full_bus_ingredients.issubset(direct_sideload_ingredients):
        raise ValueError("full-bus ingredients must be direct sideload ingredients")
    steel_starter = (
        recipe == "steel-plate"
        and machine_count == STEEL_BASELINE_FURNACES
    )
    layout_options = {
        "feed_style": feed_style,
        "direct_bus_ingredients": full_bus_ingredients,
        "terminal_collector": True,
        "terminal_collector_only": terminal_provider_only,
    }
    planner = LocalLayoutPlanner()
    ox, oy = _conversion_origin(
        client, surface, force, recipe, planner, machine_count,
        reference_point, placement_origin, belt_type, inserter_type,
        flow_direction, emit, layout_options=layout_options,
    )
    emit(f"conversion stage for {recipe}: building at ({ox},{oy})")
    plan = planner.generate_line_layout(
        recipe, machine_count, ox, oy,
        belt_type=belt_type, inserter_type=inserter_type,
        flow_direction=flow_direction,
        **layout_options,
    )
    direct_sideload_feeds = _direct_sideload_feeds(
        plan, recipe, machine_count, ox, oy, inserter_type,
        direct_sideload_ingredients, full_bus_ingredients, flow_direction,
    )
    plan = strip_local_power(plan, remove_substations=False)
    output_position = (
        _side_sample_plate_output(
            plan, (ox, oy), machine_count, belt_type, flow_direction,
            tap_inserter_type=inserter_type,
            priority_through=side_tap_output,
        )
        if recipe in {"iron-plate", "copper-plate"} or side_tap_output
        else next(
            (action["position"]["x"], action["position"]["y"])
            for phase in plan["phases"] for action in phase["actions"]
            if action.get("entity") == "steel-chest"
        )
    )
    power_anchor = "substation"
    if steel_starter:
        plan, power_anchor = _use_presteel_starter_power(
            plan, _transferable_or_available_stock(client, surface, force),
        )
        if power_anchor == "medium-electric-pole":
            emit(
                "  STEEL STARTER POWER: existing medium-pole stock funds all "
                "local anchors; no wood-dependent small-pole batch is needed"
            )
        elif power_anchor == "substation":
            emit("  STEEL STARTER POWER: using the stocked substation; no new pole recipe required")
    provider_limit = None
    if terminal_provider_only and not zero_provider:
        from orchestrator.stage_transport import terminal_provider_limit

        provider_limit = terminal_provider_limit(
            recipe, provider_stock_target if provider_stock_target is not None
            else math.ceil(60 * output_per_machine(recipe) * machine_count),
        )
    _publish_output_chest(
        plan,
        limit=0 if zero_provider else (1 if terminal_provider_only else None),
        inventory_limit=provider_limit,
    )
    modes, feed_positions, preflighted, direct_belt_input = _conversion_feed_plan(
        client, bridge, surface, force, recipe, plan, ingredient_sources,
        machine_count, belt_type, flow_direction, emit,
        allow_logistic_inputs=allow_logistic_inputs,
        max_belt_route_tiles=max_belt_route_tiles,
        force_belt_inputs=force_belt_inputs,
        allow_chest_source_to_belt=allow_chest_export,
        direct_sideload_feeds=direct_sideload_feeds,
        required_route_belt_type=required_route_belt_type,
    )
    machine = LINE_RECIPES[recipe]["machine"]
    machine_positions = [
        (action["position"]["x"], action["position"]["y"])
        for phase in plan["phases"] for action in phase["actions"]
        if action["entity"] == machine
    ]
    substation_position = next(
        (action["position"]["x"], action["position"]["y"])
        for phase in plan["phases"] for action in phase["actions"]
        if action["entity"] == power_anchor
    )
    plan["surface"], plan["force"] = surface, force
    try:
        _submit(
            client, bridge, surface, plan, f"conversion_{recipe}", emit,
            stage_coverage=lambda: _ensure_plan_construction_coverage(
                client, bridge, surface, force, plan, emit,
            ),
            reservation_priority=(
                _STEEL_STARTER_RESERVATION_PRIORITY if steel_starter else 50
            ),
            require_funded=side_tap_output,
        )
    except StuckError as error:
        if error.code != "construction_coverage_required":
            _recover_partial_conversion_power(
                client, bridge, surface, force, recipe, substation_position, emit,
            )
        raise
    _power_and_raise_stage(
        client, bridge, surface, force, recipe, plan, machine_positions,
        substation_position, ingredient_sources, modes, machine_count, ox, oy,
        emit,
    )
    _connect_stage_feeds(
        client, bridge, surface, force, recipe, feed_positions,
        ingredient_sources, modes, preflighted, machine_positions,
        machine_count, belt_type, inserter_type, emit,
        max_belt_route_tiles=max_belt_route_tiles,
        direct_belt_input=direct_belt_input,
        destination_belt_direction=flow_direction,
        direct_sideload_feeds=direct_sideload_feeds,
        allow_chest_source_to_belt=allow_chest_export,
    )
    return output_position


def _existing_stage_chests(
    client: RconClient, surface: str, force: str, last_machine: Point,
) -> list[Point]:
    """The logistic chest of an ALREADY-BUILT stage, when it has one nearby.

    A stage found by survey has no BuildPlan to read chest positions out of,
    and it is exactly the case where a stranded provider chest has been sitting
    unnoticed for a whole run. One nearest-container probe is enough: a stage's
    own collection chest sits at the end of its machine row.
    """
    chest = live_base.nearest_container(
        client, surface, force, last_machine, names=tuple(sorted(_LOGISTIC_CHEST_ENTITIES)),
    )
    if chest is None or math.dist(chest, last_machine) > _STAGE_CHEST_REACH:
        return []
    return [chest]


def _retire_promoted_mall_slot(
    client: RconClient, bridge: GameBridge, surface: str, force: str, item: str,
    position: Point, retirement: dict, emit: Callable[[str], None],
) -> bool:
    """Recover a promoted mall half's machine, inserters and provider through bots.

    The executor's remove_entity destroys an entity with its contents; bots
    keep the items. Nothing is ordered while storage cannot take the cargo.
    The requester section is cleared only once the teardown is ordered.
    """
    actions = retirement["phases"][0]["actions"]
    # Plans enumerate allowed inserter upgrades at the same position. Resolve
    # those alternatives, but fail before any order/settings on another owner.
    allowed: dict[Point, set[str]] = {}
    for action in actions:
        if action["action_type"] == "remove_entity":
            point = (float(action["position"]["x"]), float(action["position"]["y"]))
            allowed.setdefault(point, set()).add(action["entity"])
    standing = live_base.entity_signatures_at(client, surface, force, tuple(allowed))
    for point, names in allowed.items():
        observed = standing.get(point, {}).get("name", "NONE")
        if observed != "NONE" and observed not in names:
            raise RecoverableRetirementError(
                f"Retirement target at {point} is {observed}, expected planner-owned {sorted(names)}")
    removals = [a for a in actions if a["action_type"] == "remove_entity"
                and standing.get((float(a["position"]["x"]), float(a["position"]["y"])), {}).get("name") == a["entity"]]
    label = f"promoted_mall_{item}_{position[0]}_{position[1]}"
    if removals:
        try:
            retire_entities_via_bots(
                client, bridge, surface, force,
                {"surface": surface, "force": force,
                 "phases": [{"name": f"retire_{label}", "actions": removals}]},
                label, emit, timeout=0.0,
            )
        except RecoverableRetirementStorageWait as error:
            emit(f"  MALL RETIRE DEFERRED: {error}")
            return False
        except RecoverableRetirementPending:
            pass  # ordered; bots finish while the new line runs
    settings = [a for a in actions if a["action_type"] != "remove_entity"]
    if settings:
        _submit(client, bridge, surface,
                {"surface": surface, "force": force,
                 "phases": [{"name": f"clear_{label}", "actions": settings}]},
                f"clear_{label}", emit)
    return True


def _paired_mall_provider(
    client: RconClient, surface: str, machine_positions: Sequence[Point],
) -> Point | None:
    """Find the provider assigned to one machine in a paired mall cell."""
    return next((provider for _, provider in _paired_mall_providers(client, surface, machine_positions)), None)


def _paired_mall_providers(
    client: RconClient, surface: str, machine_positions: Sequence[Point],
) -> Iterator[tuple[Point, Point]]:
    """Survey one batch at a time and return each machine's first physical provider."""
    # Preserve layout precedence. Both halves and their possible shared
    # requester are observed in the same tick, without a read per chest.
    for start in range(0, len(machine_positions), 16):
        batch = machine_positions[start:start + 16]
        candidates = [[((x + dx, y), (x + dx, y + dy)) for dx, dy in ((3, -1), (-3, 1), (-3, -1))]
                      for x, y in batch]
        points = list(dict.fromkeys(p for pairs in candidates for pair in pairs for p in pair))
        names = live_base.entity_names_at(client, surface, points, ignore_flying_robots=True)
        if names.keys() != set(points):
            raise live_base.TelemetryError("Incomplete paired mall chest survey")
        for machine, pairs in zip(batch, candidates):
            for requester, provider in pairs:
                if names[requester] == "requester-chest" and names[provider] == "passive-provider-chest":
                    yield machine, provider
                    break


@dataclass(frozen=True)
class _LinePlan:
    """What one survey concluded about an item before anything is built."""

    existing: object | None
    spec: dict
    production_target: int
    mall_storage_limit: int
    fill_provider: bool
    mall_request_multiplier: int | None
    demand: float
    saturated: bool
    promoted_count: int | None
    promote_to_line: bool
    at_size: bool
    shared_provider: bool = False
    demand_slot: bool = False


def _plan_line(
    client: RconClient, surface: str, force: str, item: str,
    emit: Callable[[str], None], *, upgrade_bootstrap: bool, stock_target: int,
    minimum_machines: int, allow_promotion: bool,
    storage_limit: int | None = None, fill_provider: bool = False,
    shared_provider: bool = False, dedicated_positions: frozenset[Point] = frozenset(),
) -> _LinePlan:
    """Survey the item's current line and decide whether it should be promoted."""
    declared_spec = LINE_RECIPES[item]
    capability = BaseCapability(
        produces_tier2=_production_started(
            client, surface, force, "assembling-machine-2",
        ),
        produces_tier3=_production_started(
            client, surface, force, "assembling-machine-3",
        ),
        stock=live_base.available_items(client, surface, force),
    )
    spec = {**declared_spec, "machine": mall_machine(item, capability)}
    startup_cap = _startup_mall_item_cap(client, surface, force, item)
    mall_storage_limit = (
        startup_cap
        if not upgrade_bootstrap and startup_cap is not None
        else max(stock_target, storage_limit or stock_target)
    )
    if not upgrade_bootstrap and storage_limit is None and startup_cap is None:
        mall_storage_limit += live_base.logistic_request_total(
            client, surface, force, item,
        )
    existing = live_base.find_line(client, surface, force, item, spec["machine"],
                                   **({"exclude_positions": dedicated_positions} if dedicated_positions else {}))
    demand_slot = bool(
        _independent_mall_ready(client, surface, force)
        and existing is not None
        and existing.machine_count < minimum_machines
    )
    mall_request_multiplier = _mall_request_multiplier(
        client, surface, force, item, spec, mall_storage_limit,
        finite_batch=(
            not upgrade_bootstrap
            and _is_pre_core_temporary_mall_item(
                client, surface, force, item,
            )
        ),
    )
    demand = live_intermediate_demand(client, surface, force, item)
    if demand is None:
        raise ProductionPrerequisiteDeferred(
            f'{item} consumer demand needs effective crafting-speed observation',
            code='consumer_demand_unknown', state='supply_wait',
            details={'item': item, 'reason': 'working_consumer_speed_unknown'},
        )
    # Every machine busy means this cell cannot go faster, whatever measured
    # demand says -- and measured demand is unreliable here precisely because
    # the consumers this item starves are the ones that would report it.
    saturated = bool(
        existing
        and existing.machine_count > 0
        and existing.working_count >= existing.machine_count
    )
    # How long the cells already built need to finish what is still OUTSTANDING.
    # Saturation on its own is far too weak: a single cell runs flat out
    # whenever it has any work, so it fired while filling a one-off chest and
    # promoted transport-belt to six machines -- and six feed requesters -- for
    # a 200 target one cell covers in about a minute.
    outstanding = max(0, max(stock_target, mall_storage_limit) - live_base.available_items(
        client, surface, force,
    ).get(item, 0))
    backlog = backlog_seconds(
        item, outstanding, existing.machine_count if existing else 0,
        spec["machine"],
    )
    promoted_count = promoted_line_machine_count(
        item, demand, existing.machine_count if existing else 0, saturated=saturated,
        backlog=backlog, machine_name=spec["machine"],
    )
    if (
        allow_promotion
        and _independent_mall_ready(client, surface, force)
        and demand > 5.0
        and is_promotable(item)
        and (existing.machine_count if existing else 0) < PROMOTED_LINE_MIN_MACHINES
    ):
        promoted_count = PROMOTED_LINE_MIN_MACHINES
    # Above the bootstrap threshold a requester-fed mall is a legitimate
    # low-volume transport choice.  For an optional rate-triggered promotion,
    # compare its observed robot route with the conservative added-line draw.
    # Capacity shortfall remains mandatory and unknown telemetry preserves the
    # established backlog/rate decision.
    if (
        allow_promotion
        and _independent_mall_ready(client, surface, force)
        and existing is not None
        and getattr(existing, "output_position", None) is not None
        and promoted_count is not None
        and promoted_count >= existing.machine_count
        and is_promotable(item)
    ):
        existing_capacity = output_per_machine(item, spec["machine"]) * existing.machine_count
        ingredient_rates = {
            ingredient: demand * amount / max(1, spec.get("product_amount", 1))
            for ingredient, amount in zip(
                spec["ingredients"], spec["amounts"], strict=True,
            )
        }
        evidence = observe_transport_energy(
            client, surface, force, machine=spec["machine"],
            destination=existing.output_position, ingredient_rates=ingredient_rates,
            added_machines=max(0, promoted_count - existing.machine_count),
            proposed_machines=promoted_count,
        )
        direct = prefer_direct_transport(
            evidence, demand=demand, existing_capacity=existing_capacity,
        )
        if direct is False and demand <= existing_capacity:
            emit(
                f"  TRANSPORT ENERGY: retaining {item} requester flow; estimated "
                f"robots={evidence.robot_watts:.0f}W <= added line={evidence.added_line_watts:.0f}W"
            )
            promoted_count = None
        elif direct is True and evidence is not None:
            rationale = (
                "demand exceeds existing capacity"
                if demand > existing_capacity else "estimated robot electricity exceeds added line draw"
            )
            emit(
                f"  TRANSPORT ENERGY: {item} direct line is justified ({rationale}); estimated "
                f"robots={evidence.robot_watts:.0f}W, added line={evidence.added_line_watts:.0f}W"
            )
    # Production prep asks for a standing number of MALL cells and must be
    # allowed to finish. Promotion outranking it turned "copper-cable to 2
    # machines" into a 6-machine dedicated line on the second pass, which then
    # demanded 9.00/s of plate belted across the base. A dedicated line is for
    # when the planner later judges the mall cells saturated in real service.
    promote_to_line = allow_promotion and promoted_count is not None and (
        existing is None or existing.machine_count < promoted_count
    )
    if promote_to_line:
        why = (
            f"all {existing.machine_count} machine(s) flat out with "
            f"{outstanding} still to make ({backlog:.0f}s of backlog)"
            if saturated and existing else f"demand is {demand:.2f}/s"
        )
        emit(
            f"  INTERMEDIATE PROMOTION: {item} -- {why}; "
            f"capacity escalation candidate is a shared {promoted_count}-machine line"
        )
    return _LinePlan(
        existing=existing, spec=spec, production_target=stock_target,
        mall_storage_limit=mall_storage_limit, fill_provider=fill_provider,
        mall_request_multiplier=mall_request_multiplier,
        demand=demand, saturated=saturated, promoted_count=promoted_count,
        promote_to_line=promote_to_line,
        at_size=existing is None or existing.machine_count >= minimum_machines,
        shared_provider=shared_provider,
        demand_slot=demand_slot,
    )


def _submit_mall_refresh_once(
    signature: tuple[object, ...], action: Callable[[], object],
) -> bool:
    """Apply unchanged mall maintenance once per run and configuration."""
    if signature in _MALL_REFRESH_SIGNATURES:
        return False
    result = action()
    # A paired-request refresh returns False while its topology is incomplete;
    # leave that case retryable. Plan submission helpers return None on success.
    if result is not False:
        _MALL_REFRESH_SIGNATURES.add(signature)
    return True


def _dedicated_mall_exclusions(bridge, surface, force) -> frozenset[Point]:
    """A science row is neither a mall donor nor a replacement for a donated cell."""
    from orchestrator import dedicated_science

    if (
        (surface, force) != (dedicated_science.SURFACE, dedicated_science.FORCE)
        or not getattr(bridge, "script_output", None) or not getattr(bridge, "episode_id", None)
    ):
        return frozenset()
    try:
        return dedicated_science.dedicated_crafting_positions(bridge)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
        raise ProductionPrerequisiteDeferred(
            "Mall gate deferred: dedicated science ownership record unreadable",
            code="mall_gate_dedicated_ownership_unknown", state="planned",
        ) from error


def _mall_gate_positions(bridge, surface, force, positions) -> tuple[Point, ...]:
    """Exclude dedicated science machines from mall configuration for this episode."""
    positions = tuple(positions)
    dedicated = _dedicated_mall_exclusions(bridge, surface, force) if positions else ()
    return tuple(p for p in positions if tuple(p) not in dedicated)


def _confirmed_belt_only_row(bridge, item, dedicated_positions) -> bool:
    """True only when every dedicated ``item`` position is an acknowledged belt-only row placement.

    A mixed row, a pending provider outlet or an unreadable record is not confirmed.
    """
    from orchestrator import dedicated_science

    if not dedicated_positions or bridge is None:
        return False
    try:
        belts = dedicated_science.belt_only_machines(bridge, item)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
        return False
    return bool(belts) and {tuple(pos) for _, pos in belts} == {tuple(pos) for pos in dedicated_positions}


def _configure_owned_mall_gate(client, bridge, surface, force, item, existing, spec, stock_gate_target, emit):
    """Configure the existing producer through the same tier and executor checks.

    Return the gated positions. An entirely dedicated line leaves the mall registry unchanged.
    """
    owned = _mall_gate_positions(bridge, surface, force, existing.machine_positions)
    if not owned:
        return ()
    if len(owned) != len(existing.machine_positions):
        existing = replace(existing, machine_positions=owned)
    gate_key = (surface, force, item)
    prior_target = _MALL_STOCK_GATE_FLOORS.get(gate_key)
    stock_gate_target = max(stock_gate_target, _RAISED_STOCK_GATE_FLOORS.get(gate_key, 0))
    # Register the current cap for reconciliation, without making it a floor.
    _MALL_STOCK_GATE_FLOORS[gate_key] = stock_gate_target
    gate_plan = generate_mall_stock_gate_update(
        item, spec["machine"], list(existing.machine_positions),
        stock_gate_target,
    )
    if hasattr(client, "command"):
        # Recipe defaults describe new builds, not the tiers already
        # installed. One batch survey also handles mixed upgrade rows.
        names = live_base.entity_names_at(
            client, surface, existing.machine_positions,
        )
        for action in gate_plan["phases"][0]["actions"]:
            point = (action["position"]["x"], action["position"]["y"])
            actual = names.get(point)
            if actual not in live_base.ASSEMBLER_TIERS:
                raise ProductionPrerequisiteDeferred(
                    f"{item} stock gate waits for its existing assembler at {point}",
                    code="mall_stock_gate_target_pending", state="constructing",
                    details={"item": item, "position": list(point), "observed": actual},
                )
            action["entity"] = actual
    gate_plan["surface"], gate_plan["force"] = surface, force
    for old in tuple(_MALL_REFRESH_SIGNATURES):
        if prior_target != stock_gate_target and old[:4] == ("stock_gate", surface, force, item):
            _MALL_REFRESH_SIGNATURES.discard(old)
    _submit_mall_refresh_once(
        (
            "stock_gate", surface, force, item,
            tuple(existing.machine_positions), stock_gate_target,
            tuple(a["entity"] for a in gate_plan["phases"][0]["actions"]),
        ),
        lambda: _submit(
            client, bridge, surface, gate_plan,
            f"mall_stock_gate_{item}", emit,
        ),
    )
    return owned


def _refresh_mall_cell(
    client: RconClient, bridge: GameBridge, surface: str, force: str, item: str,
    plan: _LinePlan, emit: Callable[[str], None], *, upgrade_bootstrap: bool,
    reference_point: Point = (3.0, -1.0),
    stock_gate_target: int | None = None,
) -> Point | None:
    """Re-apply a live mall cell's request group and provider limit.

    Returns the paired provider position, which the caller needs both to serve
    the cell's output and to retire it once a shared line replaces it.
    """
    existing, spec = plan.existing, plan.spec
    mall_storage_limit = plan.mall_storage_limit
    mall_provider: Point | None = None
    if existing and not upgrade_bootstrap and hasattr(client, "command") and not _mineable(item):
        from orchestrator import stalled_loan_recovery

        if stalled_loan_recovery.is_enabled():
            try:
                _tick, borrowed = stalled_loan_recovery.all_borrowed_cells(client, surface, force)
            except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError, IndexError) as error:
                raise ProductionPrerequisiteDeferred(
                    f"Mall refresh deferred for {item}: borrowed-cell survey unavailable",
                    code="mall_loan_ownership_unknown", state="planned",
                ) from error
            if borrowed and any(point in borrowed for point in existing.machine_positions):
                owned = tuple(point for point in existing.machine_positions if point not in borrowed)
                if not owned:
                    return None
                existing = replace(existing, machine_positions=owned, machine_count=len(owned))
        from orchestrator.mall_builder import ensure_quad_requests

        ensure_quad_requests(client, bridge, surface, force, item, existing.machine_positions,
                             reference_point, emit, multiplier=getattr(plan, "mall_request_multiplier", None))
    if existing and not upgrade_bootstrap and len(existing.machine_positions) == 1:
        machine_position = existing.machine_positions[0]
        requester_position = (machine_position[0] - 3, machine_position[1])
        requester = live_base.entity_at(client, surface, requester_position)
        paired_companion = live_base.entity_at(
            client, surface, (machine_position[0] - 6, machine_position[1]),
        )
        if (
            requester and requester["name"] == "requester-chest"
            and paired_companion is None
        ):
            request_plan = generate_compact_mall_request_update(
                item, spec["ingredients"], spec["amounts"], machine_position,
                stock_target=plan.production_target,
                product_amount=spec.get("product_amount", 1),
            )
            request_plan["surface"], request_plan["force"] = surface, force
            _submit_mall_refresh_once(
                (
                    "compact_requests", surface, force, item,
                    machine_position, plan.production_target,
                ),
                lambda: _submit(
                    client, bridge, surface, request_plan,
                    f"compact_mall_requests_{item}", emit,
                ),
            )

    if existing and not _mineable(item):
        if getattr(plan, "mall_request_multiplier", None) is not None and not upgrade_bootstrap:
            refresh_multiplier = plan.mall_request_multiplier
            if not (
                item in _STARTUP_MALL_REQUESTER_ITEMS
                and not _metal_starter_transition_complete(
                    client, surface, force,
                )
            ):
                # A transient small batch must not permanently shrink a live
                # cell's input window below throughput size. The finite-batch
                # cap belongs on loan sections; the base section keeps the
                # standard window so the machine cannot starve between bot
                # deliveries (2026-09-04: a clamped circuit window of 6 drove
                # 700s of crumb-fed production for a 200 reserve).
                declared_spec = LINE_RECIPES.get(item, {})
                refresh_multiplier = max(
                    refresh_multiplier,
                    standard_mall_request_multiplier(
                        spec.get("machine", declared_spec.get("machine")),
                        spec.get("craft_time", declared_spec.get("craft_time")),
                    ),
                )
            machine_positions = tuple(existing.machine_positions)
            _submit_mall_refresh_once(
                (
                    "paired_requests", surface, force, item,
                    machine_positions, reference_point,
                    refresh_multiplier,
                ),
                lambda: refresh_paired_mall_requests(
                    client, bridge, surface, force, item,
                    list(machine_positions), reference_point, emit,
                    request_multiplier_override=refresh_multiplier,
                    machine_name=spec["machine"],
                ),
            )
        packed_allocations = (
            [allocation for position in existing.machine_positions
             if (allocation := owned_packed_quad_allocation(
                 client, surface, item, position, reference_point,
             )) is not None]
            if _session_lever("quad_mall_packing") and hasattr(client, "command") else []
        )
        mall_provider = _paired_mall_provider(
            client, surface, existing.machine_positions,
        )
        if mall_provider is None and packed_allocations:
            mall_provider = packed_quad_provider(packed_allocations[0])
        if mall_provider is not None and not upgrade_bootstrap:
            shared_output = bool(packed_allocations) or any(
                mall_slot_uses_shared_provider(
                    client, surface, position, reference_point,
                )
                for position in existing.machine_positions
            )
            shared_or_fill = (
                plan.fill_provider
                or shared_output
                or item in _MALL_RECIPE_ANCHORS
            )
            provider_key = (surface, force, item, mall_provider)
            if not shared_or_fill:
                mall_storage_limit = max(
                    mall_storage_limit,
                    _MALL_PROVIDER_CAPACITY_FLOORS.get(provider_key, 0),
                )
                _MALL_PROVIDER_CAPACITY_FLOORS[provider_key] = mall_storage_limit
                mall_storage_limit = _canonical_mall_provider_limit(
                    surface, force, item, mall_storage_limit,
                )
            # The provider chest has no physical bar. Production is bounded
            # by the assembler's logistic stock gate below, so mixed output
            # and temporary loans cannot strand the chest behind a stale cap.
            capacity = "unbounded"
            limit_plan = generate_mall_provider_limit_update(
                item, mall_provider, mall_storage_limit,
                fill_chest=shared_or_fill,
            )
            limit_plan["surface"], limit_plan["force"] = surface, force

            def refresh_provider_limit() -> None:
                emit(
                    f"  MALL RESERVE: {item} provider at {mall_provider} "
                    f"remains {capacity}; assembler stock gate owns the cap"
                )
                _submit(
                    client, bridge, surface, limit_plan,
                    f"mall_provider_limit_{item}", emit,
                )

            _submit_mall_refresh_once(
                (
                    "provider_limit", surface, force, item, mall_provider,
                    mall_storage_limit, shared_or_fill,
                ),
                refresh_provider_limit,
            )
        # The stock gate is demand-derived and lives outside the provider
        # check: a standing cell must cap at what it is actually needed for
        # even when its provider is not the expected paired topology (dense
        # banks and borrowed cells), and a historical maximum must never pin
        # it. Following the current target lets production stop once the
        # useful level is covered and resume when a new bill opens.
        raised_floor = _RAISED_STOCK_GATE_FLOORS.get((surface, force, item), 0)
        if stock_gate_target is None and packed_allocations:
            stock_gate_target = plan.mall_storage_limit
        if stock_gate_target is not None or raised_floor:
            stock_gate_target = max(stock_gate_target or 0, raised_floor)
            _configure_owned_mall_gate(client, bridge, surface, force, item, existing, spec, stock_gate_target, emit)
    return mall_provider


def _existing_line_provider(
    client: RconClient, surface: str, force: str, item: str,
    existing: live_base.LineState, mall_provider: Point | None,
) -> Point | None:
    """Resolve known output interfaces before guessing by machine proximity."""
    if mall_provider is not None:
        return mall_provider
    if item in PLATE_FOUNDATION_BUILD_ORDER:
        district = _bootstrap_state(item)
        if (
            district is not None and (district.surface, district.force) == (surface, force)
            and district.lifecycle_state in {"retiring", "released"}
        ):
            provider = district.replacement_provider
            entity = live_base.entity_at(client, surface, provider) if provider is not None else None
            if entity and entity.get("force") == force and entity.get("type") in {
                "container", "logistic-container",
            }:
                return provider
            raise _bootstrap_lifecycle_stuck(
                item, BootstrapLifecycleError(f"owned replacement provider missing at {provider}"),
            )
    return live_base.nearest_container(
        client, surface, force, existing.machine_positions[-1],
        names=("passive-provider-chest",),
    )


def _serve_healthy_line(
    client: RconClient, bridge: GameBridge, surface: str, force: str, item: str,
    reference_point: Point, emit: Callable[[str], None], plan: _LinePlan,
    mall_provider: Point | None, *, upgrade_bootstrap: bool,
) -> Point | None:
    """Hand back a working line's output chest, upgrading it off logistics first.

    Returns None when it did structural work instead, so the caller re-surveys.
    """
    existing = plan.existing
    origin = logistic_smelter_origin(existing.machine_positions)
    requester = (
        live_base.entity_at(client, surface, (origin[0] + 1.5, origin[1] + 3.5))
        if origin is not None else None
    )
    if (
        upgrade_bootstrap and item in {"iron-plate", "copper-plate"}
        and requester and requester["name"] == "requester-chest"
    ):
        emit(f"  BOOTSTRAP UPGRADE: replacing requester-fed {item} with belt transport")
        build_mining_stage(
            client, bridge, surface, force, item, reference_point, emit,
            require_direct=True,
        )
        return None
    chest = _existing_line_provider(client, surface, force, item, existing, mall_provider)
    if chest is not None:
        output_area = ((chest[0] - 3, chest[1] - 3), (chest[0] + 3, chest[1] + 3))
        for position in live_base.unpowered_entities(client, surface, output_area):
            emit(f"  existing {item} output entity at {position} is unpowered -- connecting it")
            if not extend_power(client, bridge, surface, force, position, emit):
                raise StuckError(
                    f"existing {item} output entity at {position} cannot be powered"
                )
    return chest or existing.output_position


def _repair_stalled_line(
    client: RconClient, bridge: GameBridge, surface: str, force: str, item: str,
    reference_point: Point, emit: Callable[[str], None], plan: _LinePlan, *,
    mall_provider: Point | None, upgrade_bootstrap: bool,
) -> Point | None:
    """Bring an idle line back up and report any remaining wait."""
    existing = plan.existing
    # A stage that exists but is not running is a REPAIR job, not a reason
    # to build a second one. Duplicating instead of repairing is what left
    # three half-built copper stages littering one ore patch across runs,
    emit(f"{item}: found {existing.machine_count} existing machine(s), "
         f"{existing.working_count} working -- repairing rather than duplicating")
    xs = [p[0] for p in existing.machine_positions]
    ys = [p[1] for p in existing.machine_positions]
    area = ((min(xs) - 15, min(ys) - 15), (max(xs) + 15, max(ys) + 15))
    pre_statuses = live_base.entity_statuses(
        client, surface, existing.machine_positions,
    )
    if len(pre_statuses) == len(existing.machine_positions) and all(
        status in {"working", "full_output", "disabled_by_control_behavior"}
        for status in pre_statuses.values()
    ):
        kinds = sorted(set(pre_statuses.values()))
        emit(
            f"  REPAIR CLASSIFICATION: {item} is not structurally broken "
            f"({', '.join(kinds)}); waiting for supply/output demand"
        )
        return (
            _existing_line_provider(client, surface, force, item, existing, mall_provider)
            or existing.output_position
        )
    substation = live_base.nearest_pole_on_other_network(
        client, surface, force, existing.machine_positions[0], -1,
    )
    bring_stage_up(
        client, bridge, surface, force, f"existing {item} stage",
        existing.machine_positions[0], area,
        substation[0] if substation else existing.machine_positions[0],
        list(existing.machine_positions), emit,
        logistic_chest_positions=_existing_stage_chests(
            client, surface, force, existing.machine_positions[-1],
        ),
    )
    statuses = live_base.entity_statuses(client, surface, existing.machine_positions)
    starved = {"item_ingredient_shortage", "no_ingredients"}
    def report_rebuild():
        raise ProductionPrerequisiteDeferred(
            f"submitted a rebuild of the existing {item} mall cell",
            code="existing_line_rebuild_wait", state="constructing",
            details={"item": item, "position": existing.machine_positions[0]},
        )

    if not _mineable(item):
        all_starved = bool(statuses) and all(status in starved for status in statuses.values())
        rows = owned_starved_stage_rows(bridge, item, statuses or {}) if any(
            status in starved for status in (statuses or {}).values()
        ) else []
        if all_starved and not rows and mall_cell_needs_rebuild(
            client, surface, item, existing.machine_positions[0], reference_point,
        ) and rebuild_incomplete_mall_cell(
            client, bridge, surface, force, item,
            existing.machine_positions[0], reference_point, emit,
        ):
            report_rebuild()
        # Compact requester cells do not have the belt geometry owned by the
        # transport repair. Keep their transport and report the supply block.
        legacy_repair = not rows and all_starved and mall_provider is None and upgrade_bootstrap
        if legacy_repair:
            rows = [existing.machine_positions]
        for row in rows:
            try:
                repair_existing_ingredient_transport(
                    client, bridge, surface, force, item, row,
                    lambda ingredient: ensure_produced(
                        client, bridge, surface, force, ingredient, reference_point, emit,
                        upgrade_bootstrap=upgrade_bootstrap,
                    ),
                    emit,
                )
            except StuckError:
                if legacy_repair and rebuild_incomplete_mall_cell(
                    client, bridge, surface, force, item,
                    existing.machine_positions[0], reference_point, emit,
                ):
                    report_rebuild()
                raise
        if rows:
            statuses = live_base.entity_statuses(client, surface, existing.machine_positions)
    if any(status == "working" for status in statuses.values()) or (
        len(statuses) == len(existing.machine_positions)
        and all(status in {"full_output", "disabled_by_control_behavior"} for status in statuses.values())
    ):
        return _serve_healthy_line(client, bridge, surface, force, item, reference_point,
                                   emit, plan, mall_provider, upgrade_bootstrap=upgrade_bootstrap)
    idle = {
        position: status
        for position, status in (statuses or {}).items()
        if status != "working"
    }
    if idle:
        # Live run 2026-08-22 22:02: two science assemblers sat at low_power
        # while this function returned silently, burning 116 passes in ~50s.
        # Name the residual cause so the next pass is a decision, not a mystery.
        sample = "; ".join(
            f"{status}@({position[0]:.0f},{position[1]:.0f})"
            for position, status in sorted(idle.items())[:3]
        )
        emit(
            f"  REPAIR DIAGNOSIS: {item} still has {len(idle)} non-working "
            f"machine(s) after remediation: {sample}"
        )
    try:
        missing = live_base.machine_input_shortages(
            client, surface, force, item, [p for p, status in idle.items() if status in starved],
        )
    except (OSError, RuntimeError, ValueError):
        missing = {}
    if missing and mall_provider is not None and hasattr(client, "command") and len(idle) == 1:
        position, = idle
        delivered = _deliver_standing_mall_input(client, surface, force, item, position, mall_provider, missing, emit)
        if delivered:
            raise ProductionPrerequisiteDeferred(
                f"restocked the {item} requester; waiting for the assembler to consume the delivery",
                code="existing_line_input_delivery_wait", state="supply_wait",
                details={"item": item, "position": position, "delivered_inputs": delivered},
            )
    powered = not any(status in {"no_power", "low_power", "not_connected_to_electric_network"}
                      for status in idle.values())
    raise ProductionPrerequisiteDeferred(
        f"existing {item} line awaits {'supply or output demand' if powered else 'power'}"
        + (f" (inputs: {', '.join(sorted(missing))})" if missing else ""),
        code="existing_line_repair_wait",
        state="supply_wait" if powered else "power_wait",
        details={"item": item, "supplier": {"output": mall_provider or existing.output_position,
                                          "surface": surface, "force": force},
                 "machines": [{"position": p, "status": statuses.get(p, "unknown")}
                              for p in existing.machine_positions],
                 "blocked_inputs": missing},
    )


# Ingredients a mall cell drew from stock while NOTHING was producing them.
# Stock is a buffer, not a supply: a draw with no line behind it is the player's
# starter chest being eaten, and the run stalls the moment it runs out. Recorded
# rather than refused -- refusing deadlocks, because the mall must be able to
# build the very assemblers the producing lines are made of.
UNBACKED_DRAWS: set[str] = set()


# These are intermediate goods, not one-off mall stock. When a construction
# recipe consumes the starter reserve for them, start a real producer first so
# the reserve is a bootstrap input rather than the only supply behind the mall.
# Steel is a small logistic-fed furnace line because an unset furnace recipe
# cannot be rediscovered by ``find_line`` later.
# Advanced circuits sit on the electric-furnace unlock chain (GATE WORK):
# drawing them from starter stock without a producer held that gate at 83% for
# twelve passes (live run 15). Steel chests are deliberately excluded: they
# are a low-volume mall capability seed, not a sustained intermediate line.
# Inserters are required by all mall cells; start a compact producer before
# starter reserves are exhausted.
PERSISTENT_INTERMEDIATES = frozenset({
    "iron-stick", "steel-plate", "advanced-circuit", "inserter",
})
MANAGED_INTERMEDIATE_SOURCES: dict[str, Point] = {}


def _transferable_or_available_stock(
    client: RconClient, surface: str, force: str,
) -> dict[str, int]:
    """Transferable construction stock, falling back to available stock if unmocked in test dummies."""
    try:
        return live_base.transferable_items(client, surface, force)
    except AttributeError:
        return live_base.available_items(client, surface, force)

# Logistic chests are capability endpoints, not bootstrap recipes.  Their
# live recipes consume both a steel chest and an advanced circuit; admitting a
# chest cell before those producers exist merely leaves a borrowed assembler
# requesting an impossible recipe.  Keep the order explicit: establish the
# dedicated steel-plate capability first, then the steel-chest source, then
# advance through the oil/plastic chemical ladder for advanced-circuit.  The
# recipe check in
# ``_core_mall_prerequisites`` keeps dry/catalog-less callers compatible.
_CORE_MALL_PREREQUISITE_ORDER = ("steel-chest", "advanced-circuit")
_CORE_MALL_RECIPE_ITEMS = frozenset({
    "passive-provider-chest", "requester-chest",
})
_CORE_MALL_TEMPORARY_PREREQUISITES = frozenset({"steel-chest", "advanced-circuit"})
# A goal conversion that has already requested a logistic chest owns the next
# mall pass. Optional core promotion (especially fast-inserter) must not consume
# the final pre-advanced-circuit slot while the chest's chemical ladder is
# waiting to start.
_GOAL_CRITICAL_MALL_ITEMS = frozenset(_CORE_MALL_RECIPE_ITEMS)

# The direct iron/copper stacks are deliberately temporary. Their tiny mall
# ceilings protect the first plates from being converted into construction
# components before the belt-fed metal systems take over.
_STARTUP_METAL_STARTERS_OBSERVED = False
_STARTUP_MALL_LIMITS_RELEASED = False
# One-shot resume probe: a mid-game save may load after both starters already
# retired, so this process never observes them and must survey once instead.
_STARTUP_MALL_LIMITS_RESUME_PROBE = False
# Why that probe could not decide ({surface, force, reason}); empty otherwise.
# A broken survey keeps the caps but must not read as "starters still running".
_STARTUP_MALL_LIMITS_RESUME_UNKNOWN: dict[str, str] = {}
_STARTUP_MALL_ITEM_CAPS = {
    "electronic-circuit": 5,
    "splitter": 2,
    "underground-belt": 5,
}
# Lever B (``Settings.ops_oil_kit_caps``, default off; the ops runner arms it
# from the ops-oil-kit-caps variant): bill-sized standing caps for the
# oil-ladder kit.  Each value is the largest kit bill observed before C4
# across the completed runs of cohort laya-integration-tip-c3-120-20261117
# (110 at the 2026-11-18 G2 scan): pipe 289 (crude pipeline; 312 batch
# events at 167), medium-electric-pole 37, oil-refinery 4 (= stage_chemical's
# OPENING_REFINERY_COUNT), pumpjack 3, pipe-to-ground 20, chemical-plant 2;
# offshore-pump 1 matches the ladder's single planned water source
# (_CHEMICAL_BATCH_TARGETS).  One loan pass then stocks every later bill of
# that item instead of re-serving each small bill (slow runs spent 28% of
# pre-C4 time in temporary_mall_batch).  1,821/1,840 of those kit batch
# events happen AFTER the direct metal starters retire but before advanced
# circuits release the independent mall, so these caps gate on the
# bootstrap-mall window, not on metal scarcity.
_OIL_KIT_MALL_CAPS_ENABLED = False
_OIL_KIT_MALL_ITEM_CAPS = {
    "pipe": 289,
    "medium-electric-pole": 37,
    "oil-refinery": 4,
    "pumpjack": 3,
    "pipe-to-ground": 20,
    "chemical-plant": 2,
    "offshore-pump": 1,
}
#: One announce per (surface, force, item) so the lever's action stays greppable
#: without repeating on every rationed-batch pass.
_OIL_KIT_CAP_ANNOUNCED: set[tuple[str, str, str]] = set()
_POST_METAL_STACK_RESERVES = ("electronic-circuit", "splitter")
_STARTUP_MALL_REQUESTER_ITEMS = frozenset({"splitter", "underground-belt"})


def _scarce_metal_startup(client: RconClient, surface: str, force: str) -> bool:
    """Whether starter-metal scarcity still justifies tight batch caps.

    User standard 2026-09-03: stock policy is X standing stacks that grow
    past the bill -- once the direct iron/copper replacements are healthy
    and released, pre-core construction keeps its grown reserve and builds
    past need instead of stopping at need-plus-margin. Only the scarce
    opening (starters still carrying the base) keeps the tight batch.
    Dry harnesses without RCON keep the tight behavior.
    """
    if not hasattr(client, "command"):
        return True
    try:
        return not _metal_starter_transition_complete(client, surface, force)
    except Exception:
        return True


# Requester multiples start at the bootstrap formula so a young factory is not
# overloaded. Observed advanced-circuit production releases the next rung: a
# 4-craft window (AM1 electric-mining-drill) becomes 15, enough demand to
# justify promoting that item to a line of at least six machines. Rungs not
# listed here (for example 1) never change.
_RELEASED_REQUEST_MULTIPLIERS = {4: 15}


def _released_request_multiple(
    client: RconClient, surface: str, force: str, bootstrap: int,
) -> int:
    if session_semantics.integrate_behavior("released_request_multipliers"):
        # Operation-session semantics: integrate requesters keep the standard
        # bootstrap multiple; released rungs are deterministic-loop only.
        return bootstrap
    if not _independent_mall_ready(client, surface, force):
        return bootstrap
    return _RELEASED_REQUEST_MULTIPLIERS.get(bootstrap, bootstrap)


def _mall_request_multiplier(
    client: RconClient, surface: str, force: str, item: str, spec: dict,
    output_target: int, *, finite_batch: bool = False,
) -> int | None:
    """Keep startup requesters from claiming more inputs than their batch.

    Permanent cells keep a throughput-sized ten-second input window. Before
    advanced circuits release the independent mall, every non-anchor output is finite; its requester may
    therefore ask for at most the crafts needed by that bounded batch. This
    prevents a one-item fast-inserter construction need from warehousing ten
    or more regular inserters needed by an already planned refinery.
    """
    bootstrap_standard = standard_mall_request_multiplier(
        spec["machine"], spec["craft_time"],
    )
    standard = _released_request_multiple(
        client, surface, force, bootstrap_standard,
    )
    if item == "transport-belt":
        multiplier = 30
    elif (
        item in _STARTUP_MALL_REQUESTER_ITEMS
        and not _metal_starter_transition_complete(client, surface, force)
    ):
        multiplier = 2
    else:
        multiplier = standard
    if finite_batch:
        product_amount = max(1, int(spec.get("product_amount", 1)))
        batch_crafts = max(1, math.ceil(output_target / product_amount))
        # Bounded headroom, not an exact cap: the requester keeps pulling a
        # margin past the batch so the machine never idles on a dry requester
        # while bots catch up (user standard 2026-09-03). The cap itself stays.
        return min(
            multiplier,
            max(batch_crafts, math.ceil(
                batch_crafts * (1 + _RATIONED_MALL_SPARE_FRACTION),
            )),
        )
    if item == "transport-belt" or item in _STARTUP_MALL_REQUESTER_ITEMS:
        return multiplier
    if standard != bootstrap_standard:
        return standard
    return None


def _startup_mall_item_cap(
    client: RconClient, surface: str, force: str, item: str,
) -> int | None:
    """The active provider ceiling for parts that would drain starter metal."""
    if item in _STARTUP_MALL_ITEM_CAPS:
        if _metal_starter_transition_complete(client, surface, force):
            return None
        return _STARTUP_MALL_ITEM_CAPS[item]
    if (
        _session_lever("oil_kit_caps")
        and item in _OIL_KIT_MALL_ITEM_CAPS
        and not _independent_mall_ready(client, surface, force)
    ):
        # Lever B: the oil-ladder kit batches after the metal starters retire
        # but while the bootstrap mall still rations slots, so the bill-sized
        # ceiling gates on the bootstrap-mall window instead of metal
        # scarcity.  The ceiling is a standing reserve, not a truncation:
        # batch targets grow past it through max(required, cap) paths.
        return _OIL_KIT_MALL_ITEM_CAPS[item]
    return None


def _emit_oil_kit_cap_if_armed(
    client: RconClient, surface: str, force: str, item: str,
    emit: Callable[[str], None],
) -> None:
    """Announce once when lever B actively caps this kit item (runner log)."""
    if item not in _OIL_KIT_MALL_ITEM_CAPS:
        return
    if (surface, force, item) in _OIL_KIT_CAP_ANNOUNCED:
        return
    if _startup_mall_item_cap(client, surface, force, item) != (
        _OIL_KIT_MALL_ITEM_CAPS[item]
    ):
        return
    _OIL_KIT_CAP_ANNOUNCED.add((surface, force, item))
    emit(
        f"  OIL KIT MALL CAP (ops_oil_kit_caps): {item} carries its full "
        f"ladder bill {_OIL_KIT_MALL_ITEM_CAPS[item]} as a standing cap "
        "while the bootstrap mall rations"
    )


def _standing_mall_stock_target(client, surface, force, item, requested=1):
    """Current open bills plus one normal recipe window and opening reserve."""
    if session_semantics.integrate_behavior("standing_network_gates"):
        # Operation-session semantics: integrate has no standing network gate
        # on non-anchor cells; their batches stop at the requested target.
        return None
    spec = LINE_RECIPES[item]
    ledger = _MATERIAL_RESERVATION_LEDGER
    demand = (ledger.stock_targets().get(item, 0) if ledger is not None else 0)
    multiple = _released_request_multiple(client, surface, force,
        standard_mall_request_multiplier(spec["machine"], spec["craft_time"]))
    reserve = max(dict(STARTER_MALL_TARGETS).get(item, 0),
                  multiple * max(1, int(spec.get("product_amount", 1))))
    return standing_gate_target(max(int(requested), demand), reserve)


def _refresh_owned_standing_gates(client, bridge, surface, force, emit, *, requested=None):
    """Reconcile only registered, currently built mall recipes; borrowed cells remain owned by their loan."""
    if session_semantics.integrate_behavior("standing_network_gates"):
        # Operation-session semantics: integrate configures no standing gate.
        return
    if not callable(getattr(client, "command", None)):
        return
    requested = requested or {}
    items = {item for s, f, item in _MALL_STOCK_GATE_FLOORS if (s, f) == (surface, force)}
    items |= set(requested)
    borrowed = {loan.machine_position for loan in active_bootstrap_loans(client, surface, force)}
    for item in sorted(items):
        spec = LINE_RECIPES.get(item, {})
        if not str(spec.get("machine", "")).startswith("assembling-machine"):
            continue
        if item in _MALL_RECIPE_ANCHORS:
            continue  # Gear/cable anchors are bounded by their own-chest cap, not a network gate.
        existing = live_base.find_line(client, surface, force, item, spec["machine"])
        if existing is None or not existing.machine_positions:
            continue
        # A borrowed cell's gate follows its loan step; a standing cap below
        # that step would disable the cell again on every decision.
        if borrowed.intersection(existing.machine_positions):
            owned = tuple(point for point in existing.machine_positions if point not in borrowed)
            if not owned:
                continue
            existing = replace(existing, machine_positions=owned)
        target = _standing_mall_stock_target(client, surface, force, item, requested.get(item, 1))
        target = _effective_mall_stock_gate(client, surface, force, item,
            upgrade_bootstrap=False, requested=target)
        _configure_owned_mall_gate(client, bridge, surface, force, item, existing, spec, target, emit)


def _effective_mall_stock_gate(
    client: RconClient, surface: str, force: str, item: str, *,
    upgrade_bootstrap: bool, requested: int | None,
) -> int | None:
    """Apply scarce-metal caps to the assembler, not only its output chest.

    A real construction target is reconciled with transferable stock here: the
    logistic stock gate only sees network content, which includes requester-held
    work-in-progress a bill cannot spend, so the gap is folded into the constant
    the one time both the build and the refresh paths read it.
    """
    if upgrade_bootstrap:
        return requested
    startup_cap = _startup_mall_item_cap(client, surface, force, item)
    if requested is not None:
        requested = standing_gate_target(
            requested,
            wip_gap=_rationed_mall_wip_gap(client, surface, force, item),
        )
    if startup_cap is None:
        return requested
    return startup_cap if requested is None else min(startup_cap, requested)

def _has_producer(
    client: RconClient, surface: str, force: str, ingredient: str,
) -> bool:
    """Whether a non-ghost line is live enough to replenish `ingredient`.

    A configured but stopped assembler may be the cell currently borrowed for
    another recipe. Counting its machine footprint as a producer lets a
    persistent intermediate consume its only reserve and then wait forever.
    Dry test doubles without live status fields retain the legacy machine-count
    interpretation.
    """
    if ingredient in MANAGED_INTERMEDIATE_SOURCES:
        return True
    if ingredient not in LINE_RECIPES:
        return True  # mined or externally supplied; not ours to produce
    line = live_base.find_line(
        client, surface, force, ingredient, LINE_RECIPES[ingredient]["machine"],
    )
    if line is None or line.machine_count <= 0:
        return False
    if not hasattr(line, "working_count") and not hasattr(line, "produced_count"):
        return True
    return bool(
        getattr(line, "working_count", 0) > 0
        or getattr(line, "produced_count", 0) > 0
    )


def _material_project_id(item: str) -> str:
    return f"paired_mall_{item}"


def _waiting_for_mall_outlet(ledger, item, surface, force):
    """A planned mall cell cannot borrow the output chest of another producer."""
    if ledger is None or (ledger.surface, ledger.force) != (surface, force):
        return False
    project = ledger.projects.get(_material_project_id(item))
    if not project or project.target_item != item or project.state != "supply_wait":
        return False
    cell = project.compact_cell
    return bool(cell and not cell.dispatch_started and not cell.demand_slot
                and not project.released_hardware
                and project.required.get("passive-provider-chest") == 1
                and not project.reserved.get("passive-provider-chest"))


def _material_sources_and_rates(
    client: RconClient, surface: str, force: str,
    bill: Mapping[str, int], stock: Mapping[str, int],
) -> tuple[dict[str, str | None], dict[str, float | None]]:
    """Describe how each reserved item can arrive, without creating work."""
    sources: dict[str, str | None] = {}
    rates: dict[str, float | None] = {}
    for item, required in bill.items():
        if stock.get(item, 0) >= required:
            sources[item], rates[item] = "stock", None
            continue
        spec = LINE_RECIPES.get(item)
        if spec is None:
            sources[item], rates[item] = None, None
            continue
        line = live_base.find_line(
            client, surface, force, item, str(spec["machine"]),
        )
        if line is None:
            sources[item], rates[item] = None, None
            continue
        speed = MACHINE_SPEEDS.get(str(spec["machine"]), 1.0)
        rate = (
            line.working_count * speed
            * float(spec.get("product_amount", 1))
            / max(float(spec["craft_time"]), 1e-9)
        )
        sources[item] = f"producer:{item}"
        rates[item] = rate if rate > 0 else None
    return sources, rates


_BOOTSTRAP_LOAN_PREFERRED = ("copper-cable", "iron-gear-wheel")
_RATIONED_MALL_EXTRA_SPARES = 2
#: Spares built on top of the exact bill so requester/buffer work-in-progress
#: and a concurrent ingredient draw cannot leave transferable stock short.
#: 2026-09-03: stone needed 148 transferable belts while 148 available
#: (requester-held belts counted) left the foundation 89% complete until 5
#: belts were added by hand. User standard: make at least 20% more than
#: needed, rounded up, so a few belts spent on splitters never stall the
#: blueprint they were made for.
_RATIONED_MALL_SPARE_FRACTION = 0.20
#: The three permanent mall anchors: one gear, one cable, and one electronic-circuit
#: assembler that no recipe loan may borrow or reconfigure. Second cells and
#: construction parts remain rotational -- covered by the same guard as duplicates,
#: never as last producers.
_MALL_RECIPE_ANCHORS = {
    "iron-gear-wheel": 1,
    "copper-cable": 1,
    "electronic-circuit": 1,
}
#: Gear and cable cells stop at 10 stacks and at most 1k items in their OWN
#: provider, read over a green wire (user 2026-10-15: "it shouldn't stock more
#: than 1k gear or copper wire in the chest, as the chest is shared"). The
#: logistic gate can only cap the whole network; uncapped, a gear cell filled
#: 3276 gears in 14 game minutes.
_FEEDSTOCK_CHEST_STACKS = 10
_FEEDSTOCK_CHEST_ITEMS = 1000


def _feedstock_chest_cap(item: str) -> int | None:
    if item not in _MALL_RECIPE_ANCHORS:
        return None
    stacks = _FEEDSTOCK_CHEST_STACKS * ITEM_STACK_SIZES.get(item, FALLBACK_STACK_SIZE)
    return min(stacks, _FEEDSTOCK_CHEST_ITEMS)


def refresh_feedstock_chest_caps(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    emit: Callable[[str], None], items: Sequence[str] = tuple(_MALL_RECIPE_ANCHORS),
) -> None:
    """Wire every built gear/cable assembler to its own provider and cap that chest.

    Only built machines are wired, so this runs after construction rather than at
    placement; unchanged cells cost one survey and no plan.
    """
    if not hasattr(client, "command"):
        return
    lines = live_base.find_assembler_lines(client, surface, force)
    protected = {}
    tick = None
    if any(lines.get(item) for item in items):
        from orchestrator import stalled_loan_recovery

        if stalled_loan_recovery.is_enabled():
            try:
                tick, protected = stalled_loan_recovery.all_borrowed_cells(client, surface, force)
            except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError, IndexError) as error:
                raise ProductionPrerequisiteDeferred(
                    "Chest caps deferred: borrowed-cell ownership survey unavailable",
                    code="mall_cap_ownership_unknown", state="planned",
                ) from error
        elif _session_lever("mall_cap_ownership"):
            from orchestrator.mall_donor_gate import guarded_borrowers

            try:
                tick, protected = guarded_borrowers(client, surface, force)
            except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError, IndexError) as error:
                raise ProductionPrerequisiteDeferred(
                    "Chest caps deferred: guarded borrower survey unavailable",
                    code="mall_cap_ownership_unknown", state="planned",
                ) from error
    for item in items:
        cap = _feedstock_chest_cap(item)
        positions = lines.get(item)
        if protected and positions:
            # Ownership is per assembler, never per recipe or paired requester.
            for position in positions:
                if loan := protected.get(position):
                    emit(f"  MALL CAP HELD: tick={tick} recipe={item} unit={loan.machine_unit} "
                         f"requester={loan.requester_unit} releasing={loan.releasing} receipt={loan.donor_receipt}")
            positions = tuple(p for p in positions if p not in protected)
        if cap is None or not positions:
            continue
        positions = _mall_gate_positions(bridge, surface, force, positions)
        if not positions:
            continue
        names = live_base.entity_names_at(client, surface, positions)
        built = [position for position in positions if names.get(position) in live_base.ASSEMBLER_TIERS]
        machines = tuple(
            (str(names[position]), position, chest)
            for position, chest in _paired_mall_providers(client, surface, built)
        )
        if not machines:
            continue
        plan = generate_mall_chest_gate_update(item, list(machines), cap)
        plan["surface"], plan["force"] = surface, force

        def apply(item: str = item, plan: dict = plan, cap: int = cap, count: int = len(machines)) -> None:
            emit(f"  MALL CHEST CAP: {count} {item} cell(s) stop at {cap} in their own provider (green wire)")
            _submit(client, bridge, surface, plan, f"mall_chest_gate_{item}", emit)

        _submit_mall_refresh_once(("chest_gate", surface, force, item, machines, cap), apply)


# Standing feedstock anchors, core self-sufficiency producers, and foundational
# mall intermediates (advanced-circuit, electronic-circuit, transport-belt)
# and the long-handed inserter seed that enables dense mall construction
# must never be tagged into a self-loan that vacates their cell on bill
# completion or transient ladder handoff (s94924 vacated AC; s95041 vacated
# transport-belt and cannibalized the sole EC cell).
_NON_VACATABLE_STANDING_CELLS = frozenset({
    *_MALL_RECIPE_ANCHORS,
    *CORE_MALL_PRODUCERS,
    "advanced-circuit",
    "electronic-circuit",
    "transport-belt",
    "long-handed-inserter",
})


def produce_to_demand(
    client: RconClient, bridge: GameBridge, surface: str, force: str, item: str,
    reference_point: Point, emit: Callable[[str], None], *, stock_target: int, finite: bool = True,
    dedicated_positions: frozenset[Point] = frozenset(),
    reuse_standing: bool = False,
) -> Point | None:
    """Make ``item`` up to an absolute network level and cap its cell there.

    A demand-driven caller names the level it needs; that level is the cell's
    stock gate, so a permanent cell stops when the need is met. Without it a
    persistent intermediate crafted until its chest was full (live 2026-10-15:
    an ungated inserter cell made 711 while drills starved for gears and
    circuits). Gear and cable keep their own-chest cap instead.
    """
    # A gate Laya raised against an owned bill stays the floor of a later finite demand (review 2026-10-18).
    target = max(1, int(stock_target), _RAISED_STOCK_GATE_FLOORS.get((surface, force, item), 0))
    if finite and item not in _MALL_RECIPE_ANCHORS:
        _MALL_STOCK_GATE_FLOORS[(surface, force, item)] = target
    output = ensure_produced(
        client, bridge, surface, force, item, reference_point, emit,
        upgrade_bootstrap=False, stock_target=target,
        stock_gate_target=None if item in _MALL_RECIPE_ANCHORS else target,
        **({"own_loan_only": True} if finite else {}),
        **({"dedicated_positions": dedicated_positions, "allow_promotion": False} if dedicated_positions else {}),
        **({"reuse_standing": True} if reuse_standing else {}),
    )
    if output is not None and finite and item not in _NON_VACATABLE_STANDING_CELLS and hasattr(client, "command"):
        _tag_finite_mall_cells(client, bridge, surface, force, item, target, reference_point, emit)
    return output


def _tag_finite_mall_cells(client, bridge, surface, force, item, target, reference_point, emit) -> None:
    """A standing finite cell is a loan to its own recipe: reuse the same durable completion/recovery path."""
    if item in _NON_VACATABLE_STANDING_CELLS:
        return
    spec = LINE_RECIPES.get(item)
    if not spec or spec["machine"] not in live_base.ASSEMBLER_TIERS:
        return
    line = live_base.find_line(client, surface, force, item, spec["machine"], include_ghosts=False)
    if line is None:
        return
    active = {loan.machine_position: loan for loan in active_bootstrap_loans(client, surface, force)}
    stock = live_base.transferable_items(client, surface, force)
    crafts = max(1, math.ceil(max(0, target - stock.get(item, 0)) / spec.get("product_amount", 1)))
    refused = None
    tagged = False
    for position in line.machine_positions:
        previous = active.get(tuple(position))
        if previous and (previous.original_recipe != item or previous.target_item != item
                         or previous.target_count == target or previous.releasing):
            continue
        located = locate_mall_cell(position, reference_point)
        if located is None:
            continue  # Geometry outside the owned mall is not a releaseable slot.
        origin, side = located
        requester = (origin[0] + 4.5, origin[1] + 1.5)
        if not previous and recipe_group_name(item, side) not in live_base.requester_logistic_groups(client, surface, requester):
            continue  # Do not seize an unlabelled or another consumer's cell.
        machine = live_base.entity_at(client, surface, position)
        if not machine or machine["name"] not in live_base.ASSEMBLER_TIERS:
            continue
        loan = MallBootstrapLoan(item, item, target, side, requester, item, machine_name=machine["name"])
        finished = _bootstrap_loan_products_finished(client, surface, loan)
        if finished is None:
            continue
        try:
            _require_loan_outlet(client, surface, force, previous or loan, item, "finite_tag")
        except ProductionPrerequisiteDeferred as blocked:
            refused = blocked
            continue
        plan = bootstrap_loan_plan(loan, MallBootstrapStep(item, target, crafts), baseline_finished=finished,
                                   previous_group=previous.group if previous else None)
        plan["surface"], plan["force"] = surface, force
        _prune_stale_loan_side_groups(client, surface, plan, loan.original_recipe, loan.side)
        _submit(client, bridge, surface, plan, f"finite_mall_cell_{item}", emit)
        _MALL_REFRESH_SIGNATURES.clear()
        tagged = True
    if refused and not tagged:
        raise refused


#: Feedstock every other mall cell draws on; a second cell keeps the own-chest
#: cap, so growth never leaves an uncapped producer behind.
GROWABLE_PRODUCERS = tuple(_MALL_RECIPE_ANCHORS)


def grow_producer(
    client: RconClient, bridge: GameBridge, surface: str, force: str, item: str,
    reference_point: Point, emit: Callable[[str], None], *, machines: int,
) -> Point | None:
    """Add one more gear/cable cell when every existing one runs flat out.

    The same minimum-machine build the deterministic runtime uses to restore
    an anchor pair (live 2026-10-15: one gear AM1 at ~0.97/s fed belts,
    inserters, fast inserters, drills and assemblers, and the network held 0).
    """
    if item not in GROWABLE_PRODUCERS:
        raise ValueError(f"{item} is not a growable feedstock producer")
    emit(f"  PRODUCER GROWTH: {item} has {machines} machine(s) all working; adding one")
    return ensure_produced(
        client, bridge, surface, force, item, reference_point, emit,
        upgrade_bootstrap=False, stock_target=1,
        minimum_machines=max(1, int(machines)) + 1, allow_promotion=False,
    )


def active_batch_crafts(
    client: RconClient, surface: str, force: str,
    *, bounded: bool = False,
) -> dict[tuple, int]:
    """Craft counters of active finite batches whose bill is not yet met.

    A rising counter is measured progress. Without it a pipe batch crafting
    240 -> 278 of 300 read as no progress and the run stopped as stalled
    (batch-20261017-day pipe-300-s76401). A met or unreadable batch is left out,
    so surplus output and busy codes alone keep nothing alive.
    """
    if not hasattr(client, "command"):
        return {}
    loans = active_bootstrap_loans(client, surface, force)
    available = live_base.transferable_items(client, surface, force) if loans else {}
    crafts = {}
    for loan in loans:
        finished = _bootstrap_loan_products_finished(client, surface, loan)
        facts = bootstrap_loan_facts(loan, products_finished=finished, available=available)
        if finished is None or facts.get("bill_met"):
            continue
        key = (loan.original_recipe, loan.target_item, facts["step_recipe"],
               round(loan.machine_position[0], 2), round(loan.machine_position[1], 2))
        if bounded:
            if loan.step_baseline_finished is None or loan.step_required_crafts is None:
                continue
            key += (loan.step_baseline_finished, loan.step_required_crafts)
            crafts[key] = max(0, min(loan.step_required_crafts, int(finished) - loan.step_baseline_finished))
        else:
            crafts[key] = int(finished)
    return crafts


def release_finished_bootstrap_loans(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    reference_point: Point, emit: Callable[[str], None],
) -> None:
    """Hand back every borrowed cell whose loan target is already stocked.

    A finished loan used to be serviced only when its item was asked for
    again, so it kept the slot and its requester kept pulling the loan's
    ingredients (live 2026-10-15: an inserter cell borrowed for drills idled
    at "drills < 35" while requesting drill inputs). User 2026-10-15: when no
    more of an item is required, remove its request and vacate the slot.
    """
    if not hasattr(client, "command"):
        return
    loans = active_bootstrap_loans(client, surface, force)
    if not loans:
        return
    stock = live_base.transferable_items(client, surface, force)
    for loan in loans:
        stocked = int(stock.get(loan.target_item, 0)) >= loan.target_count
        step_ready = False
        if (
            not stocked
            and not loan.releasing
            and loan.step_recipe is not None
            and loan.step_baseline_finished is not None
            and loan.step_required_crafts is not None
        ):
            finished = _bootstrap_loan_products_finished(client, surface, loan)
            if finished is not None:
                crafts_done = finished - loan.step_baseline_finished
                if loan.step_recipe != loan.target_item:
                    # Completed prerequisite (e.g. PPC/RC finished crafting AC
                    # prereq at 104/8 or 87/1 in s95034): advance immediately
                    # instead of staying pinned waiting on target stock.
                    step_ready = crafts_done >= loan.step_required_crafts
                else:
                    # Consumer-drained final step: release/promote once crafts
                    # physically prove output went to live consumers.
                    step_ready = crafts_done >= max(
                        loan.step_required_crafts * 2,
                        loan.step_required_crafts + 2,
                    )
        if not loan.releasing and not stocked and not step_ready:
            continue
        try:
            _submit_bootstrap_loan(
                client, bridge, surface, force, loan, emit,
                reference_point=reference_point, release_when_met=True,
            )
        except ProductionPrerequisiteDeferred as deferred:
            if not _session_lever("loan_input_recovery") or not deferred.code.startswith("mall_loan_"):
                raise
            emit(f"  MALL BOOTSTRAP LOAN RELEASE WAIT: {deferred}")


# Lever D (``Settings.ops_ac_consumer_batch``, default off; the ops runner arms
# it from the ops-ac-consumer-batch variant).  Cohort laya-lever-screen-90-20261118
# (arm ac_slots, 21 runs past the AC seed) chose an AC-consuming option in
# 215 decisions and built none: the consumer service stands a permanent paired
# cell, whose construction kit bill (passive-provider-chest, assembling-machine-1,
# long-handed-inserter, poles, plus the steel-district and AC/cable conversion
# stages it drags) competes with every other stacked mall reservation, and
# passive-provider-chest itself needs an advanced circuit the base lacks.
# The one consumer C6 needs is a finite batch: a borrowed mall assembler
# crafting a productivity module from the AC and circuits already in stock.
# With the lever, the module rides the existing rationed-batch loan (as
# assembling-machine-1 does) while the independent mall is not ready, instead
# of standing a cell.
_AC_CONSUMER_BATCH_ENABLED = False
_AC_CONSUMER_BATCH_ITEMS = frozenset({"productivity-module"})
_AC_CONSUMER_BATCH_ANNOUNCED: set[str] = set()
# Let a bounded engine bill use the pre-core mall loan allocator.
_ENGINE_BATCH_ENABLED = False
# Credit placed/stocked/loaned one-shot oil-kit rungs after the independent mall too (C7 200b: placed plants and
# refineries never opened the sulfur ladder once advanced circuits had run).
_LADDER_PLACED_RUNGS_ENABLED = False
# After advanced circuits unlock the independent mall, allow finite demand-owned
# rationed batches (e.g. chemical-plant=2, pipe-to-ground=8 for the sulfur cell)
# to borrow an idle mall half whenever a new dedicated cell cannot be funded
# without stealing reserved hardware or when no open slot remains, and protect
# the sole advanced-circuit producer from being borrowed away (C7 scaleup-200c &
# threads-pilot-12: CP_ok=0/20, PTG_ok=0 because paired_mall_* stacked 18-24
# chest/AM1 reservations behind earlier cells).
_POST_AC_FINITE_BATCH_ENABLED = False
_RECONCILE_SUPERSEDED_PIPE_CLAIM_ENABLED = False


_STEAM_KIT_BATCH_ITEMS = frozenset({"boiler", "steam-engine", "stone-furnace"})


def _steam_kit_finite_batch_enabled() -> bool:
    config = active_session_config()
    return bool(config is not None and getattr(config, "steam_kit_finite_batch", False))


def _quota_aware_loan_borrow_enabled() -> bool:
    config = active_session_config()
    return bool(config is not None and getattr(config, "quota_aware_loan_borrow", False))


def _exhausted_loan_restore_enabled() -> bool:
    config = active_session_config()
    return bool(config is not None and getattr(config, "exhausted_loan_restore", False))


def _science_construction_funding_enabled() -> bool:
    config = active_session_config()
    return bool(config is not None and getattr(config, "science_construction_funding", False))


def _post_ac_spendable_inputs_enabled() -> bool:
    config = active_session_config()
    return bool(config is not None and getattr(config, "post_ac_spendable_inputs", False))


def _post_ac_unfundable_single_step_inputs(
    client: RconClient, surface: str, force: str,
    item: str, target: int, stock: Mapping[str, int],
) -> tuple[int, dict[str, int], dict[str, int]] | None:
    """Return ``(crafts, missing, spendable_missing)`` for an unfundable POST-AC single-step start.

    ``next_bootstrap_step`` plans on ``available_items``, which includes locked
    requester/WIP stock. When a fresh POST-AC finite loan resolves directly to
    ``item`` (single-step retargeting), require transferable, unreserved,
    non-ghost-owed stock for the true remaining crafts before borrowing a mall
    half. Multi-step prerequisite loans (``planned_step.recipe != item``) are
    preserved untouched.
    """
    spec = LINE_RECIPES.get(item)
    if spec is None:
        return None
    available = live_base.available_items(client, surface, force)
    ledger = _MATERIAL_RESERVATION_LEDGER
    claimant = _material_project_id(item)
    use_ledger = (
        ledger is not None
        and getattr(ledger, "surface", surface) == surface
        and getattr(ledger, "force", force) == force
    )
    usable = (
        ledger.preview_allocatable_stock(available, claimant=claimant)
        if use_ledger else dict(available)
    )
    planned_step = next_bootstrap_step(
        item, target, usable, {**available, item: int(stock.get(item, 0))},
    )
    if planned_step is None or planned_step.recipe != item:
        return None
    pending = live_base.pending_construction_items(client, surface, force)
    net = {
        name: max(0, int(count) - int(pending.get(name, 0)))
        for name, count in stock.items()
    }
    spendable = (
        ledger.preview_allocatable_stock(net, claimant=claimant)
        if use_ledger else net
    )
    missing = {
        ingredient: needed
        for ingredient, amount in zip(spec["ingredients"], spec["amounts"], strict=True)
        if (needed := math.ceil(float(amount) * planned_step.crafts)) > int(spendable.get(ingredient, 0))
    }
    if not missing:
        return None
    return planned_step.crafts, missing, {name: int(spendable.get(name, 0)) for name in missing}


def _rationed_batch_item(item: str) -> bool:
    """Whether ``item`` may be made as a finite borrowed-cell batch."""
    return (
        item in RATIONED_MALL_BATCH_ITEMS
        or (_session_lever("ac_consumer_batch") and item in _AC_CONSUMER_BATCH_ITEMS)
        or (_session_lever("engine_batch") and item == "engine-unit")
        or (_steam_kit_finite_batch_enabled() and item in _STEAM_KIT_BATCH_ITEMS)
    )


_PIPE_PERMANENT_DONORS = frozenset(
    RATIONED_MALL_BATCH_ITEMS.difference(CORE_MALL_PRODUCERS, {"pipe"})
)
_DYNAMIC_BELT_BORROWERS = frozenset({"copper-cable"})
# Lever C (``Settings.ops_kit_loan_promotion``, default off; the ops runner
# arms it from the ops-kit-loan-promotion variant).  G1 (2026-11-18, cohort
# laya-integration-tip-c3-120-20261117) showed the post-C6a kit churn: runs
# re-borrow the same cells for assembling-machine-1 (6 loan starts in
# s85327) and electronic-circuit (12) while every fulfilled loan restores to
# protect its host's baseline quota, so the consumer cell that would reach
# C6 never gets a standing kit producer.  Once a kit item has been
# re-borrowed this many times, its NEXT fulfilled loan may convert the
# borrowed cell into that item's standing producer -- the same
# promote_bootstrap_loan_plan the core-mall path already uses, behind the
# same baseline-quota guard.  long-handed-inserter is deliberately absent:
# loans never target it, so its shortage is served by other paths.
_KIT_LOAN_PROMOTION_ENABLED = False
_KIT_PROMOTION_ITEMS = frozenset({"assembling-machine-1", "electronic-circuit"})
_KIT_PROMOTION_THRESHOLD = 3
# C7 200b: 29/50 runs held the sulfur ladder at the advanced-circuit rung, which needs a standing producer
# that has run; loan cells never count, and runs borrow for advanced circuits about once (median 1).
# When armed, the first fulfilled advanced-circuit loan may become that standing producer, behind the
# same host baseline-quota guard as the kit promotion above.
_AC_KIT_PROMOTION_ENABLED = False
_AC_KIT_PROMOTION_THRESHOLD = 1
#: Loan starts per kit item this run; the promotion decision reads it at
#: fulfillment, so the count records world facts (which bills returned), not
#: actions.
_KIT_LOAN_BORROWS: dict[str, int] = {}
_BOOTSTRAP_LOAN_PROGRESS_REVISION = 0
# Configuration changes require re-observation even when they do not prove output.
_BOOTSTRAP_LOAN_CONFIGURATION_REVISION = 0


def _loan_gate_retry_store(bridge, surface, force):
    """Reopen the episode-owned budget; process initialization cannot replenish it."""
    if not getattr(bridge, 'episode_id', None) or not getattr(bridge, 'script_output', None):
        return None  # Unscoped callers cannot establish a restart-safe repair budget.
    return GateRetries(bridge.script_output, bridge.episode_id, surface, force)


_BOOTSTRAP_SHARED_PROVIDER_ITEMS: set[str] = set()
_MALL_REFRESH_SIGNATURES: set[tuple[object, ...]] = set()
_MALL_PROVIDER_CAPACITY_FLOORS: dict[tuple[str, str, str, Point], int] = {}
_MALL_STOCK_GATE_FLOORS: dict[tuple[str, str, str], int] = {}
#: Gates raised by an explicit bill-backed raise (training/laya_ops raise_stock_gate). Finite produce caps
#: its cell at its own demand; it may not lower a raised gate. Deterministic runs never write this.
_RAISED_STOCK_GATE_FLOORS: dict[tuple[str, str, str], int] = {}
#: Canonical provider count per item: every live cell making the same item
#: carries the same limit (user standard 2026-09-04). Twins diverged whenever
#: each refreshed against its own transient demand -- or a loan restore reset
#: one twin to a count of 1 while its sibling held hundreds.
_MALL_ITEM_PROVIDER_LIMITS: dict[tuple[str, str, str], int] = {}


def _canonical_mall_provider_limit(
    surface: str, force: str, item: str, proposed: int,
) -> int:
    """Fold `proposed` into the item's canonical provider limit and return it.

    Monotonic like the capacity/stock-gate floors: a smaller incidental demand
    cannot shrink a reserve already being filled, and every twin converges on
    the same count the next time its cell refreshes.
    """
    key = (surface, force, item)
    canonical = max(int(proposed), _MALL_ITEM_PROVIDER_LIMITS.get(key, 0))
    _MALL_ITEM_PROVIDER_LIMITS[key] = canonical
    return canonical
_PARALLEL_BOOTSTRAP_RESERVE_ITEMS = frozenset({
    "electronic-circuit", "splitter", "transport-belt",
})
_PARALLEL_BOOTSTRAP_BACKLOG_SECONDS = 60.0


def _copper_cable_consumers_active(
    client: RconClient, surface: str, force: str,
) -> bool:
    """Whether any item requiring copper cable is currently being produced or prepped."""
    if not hasattr(client, "command"):
        return False
    for recipe, spec in LINE_RECIPES.items():
        if "copper-cable" not in spec.get("ingredients", ()):
            continue
        try:
            line = live_base.find_line(
                client, surface, force, recipe, str(spec["machine"]),
            )
            if line is not None and line.machine_count > 0:
                return True
        except Exception:
            pass
        try:
            from orchestrator.mall_bootstrap import active_bootstrap_loans
            for loan in active_bootstrap_loans(client, surface, force):
                if loan.target_item == recipe or loan.current_recipe == recipe:
                    return True
        except Exception:
            pass
    return False


def _is_pre_core_temporary_mall_item(
    client: RconClient, surface: str, force: str, item: str,
) -> bool:
    """Whether a compact mall output must remain a bounded batch for now.

    Gear and cable each keep one permanent anchor cell. Every other recipe in
    ``RATIONED_MALL_BATCH_ITEMS`` -- including the second gear/cable cells,
    circuits, belts, and iron-stick -- are rotational until advanced circuits
    release the independent mall; steel and advanced circuits retain their
    dedicated capability paths.
    """
    return bool(
        _rationed_batch_item(item)
        and item not in _MALL_RECIPE_ANCHORS
        and (item not in PERSISTENT_INTERMEDIATES or item == "iron-stick")
        and not _independent_mall_ready(client, surface, force)
    )


#: Fallback exclusions when the standing-producer census is unobservable (offline
#: clients): the foundational intermediates whose standing cells s95041 lost.
_POST_AC_FINITE_BATCH_EXCLUDED_ITEMS = frozenset({"pipe", "electronic-circuit", "transport-belt"})


class _StandingProducerCensus:
    """One attempt's standing-producer census (3c177de0), read lazily and reused per item.

    Loans and live assembler lines are each read once per attempt; a census
    must not outlive a loan restore or other reconfiguration.  Ghosts never
    count (live entities only), and a loan cell running a recipe -- for its own
    batch or a prerequisite step -- is temporary capacity, not a standing
    producer.  ``count`` is None when the census is unobservable (offline
    client or a failed read), for the rest of the attempt.
    """

    def __init__(self, client: RconClient, surface: str, force: str) -> None:
        self.client, self.surface, self.force = client, surface, force
        self._observable = hasattr(client, "command")
        self._loaned: set[Point] | None = None
        self._lines: Mapping[str, Sequence[Point]] | None = None
        self._counts: dict[str, int] = {}

    def count(self, item: str) -> int | None:
        if not self._observable:
            return None
        if item not in self._counts:
            try:
                self._counts[item] = self._read(item)
            except Exception:  # noqa: BLE001 -- an unreadable census keeps the static fallback
                self._observable = False
                return None
        return self._counts[item]

    def _read(self, item: str) -> int:
        if self._loaned is None:
            self._loaned = {
                (float(loan.machine_position[0]), float(loan.machine_position[1]))
                for loan in active_bootstrap_loans(self.client, self.surface, self.force)
            }
        unpositioned = 0
        if live_base.find_line is live_base._DEFAULT_FIND_LINE:
            if self._lines is None:
                self._lines = live_base.find_assembler_lines(self.client, self.surface, self.force)
            positions = tuple(self._lines.get(item, ()))
        else:
            positions = ()
            for tier in live_base.ASSEMBLER_TIERS:
                line = live_base.find_line(
                    self.client, self.surface, self.force, item, str(tier), include_ghosts=False,
                )
                if line is None:
                    continue
                line_positions = tuple(getattr(line, "machine_positions", ()) or ())
                positions += line_positions
                if not line_positions:
                    unpositioned += int(getattr(line, "machine_count", 0) or 0)
        return unpositioned + sum(
            1 for position in positions
            if (float(position[0]), float(position[1])) not in self._loaned
        )


def _standing_producer_count(
    client: RconClient, surface: str, force: str, item: str,
    census: _StandingProducerCensus | None = None,
) -> int | None:
    """Built, unborrowed assemblers running ``item``; None when unobservable."""
    return (census or _StandingProducerCensus(client, surface, force)).count(item)


def _is_post_ac_finite_batch_item(
    client: RconClient, surface: str, force: str, item: str,
    *, census: _StandingProducerCensus | None = None,
) -> bool:
    """Whether ``item`` may fall back to a borrowed mall batch after AC unlocks the mall.

    A standing producer already makes the item, so a finite loan would be
    redundant (and could borrow or vacate that sole cell): the live census
    decides for every item.  Without a census the static exclusions hold.
    """
    if not (
        _session_lever("post_ac_finite_batch")
        and _rationed_batch_item(item)
        and item not in _MALL_RECIPE_ANCHORS
        and item not in PERSISTENT_INTERMEDIATES
        and _independent_mall_ready(client, surface, force)
    ):
        return False
    standing = _standing_producer_count(client, surface, force, item, census)
    if standing is None:
        return item not in _POST_AC_FINITE_BATCH_EXCLUDED_ITEMS
    return standing == 0


def _pipe_is_temporary_batch(
    client: RconClient, surface: str, force: str,
) -> bool:
    """Keep pipe rotating only until advanced circuits release independent cells."""
    return not _independent_mall_ready(client, surface, force)


def _recipe_depends_on(item: str, prerequisite: str) -> bool:
    """Whether an item or its solid recipe inputs require a prerequisite."""
    pending = [item]
    visited: set[str] = set()
    while pending:
        current = pending.pop()
        if current == prerequisite:
            return True
        if current in visited:
            continue
        visited.add(current)
        spec = LINE_RECIPES.get(current)
        if spec is None or spec.get("fluid_ingredients"):
            continue
        pending.extend(str(ingredient) for ingredient in spec.get("ingredients", ()))
    return False


def _recipe_depends_on_fast_transport_belt(item: str) -> bool:
    """Whether a mall recipe would bypass the fast-belt capability gate."""
    return _recipe_depends_on(item, "fast-transport-belt")


def _fast_transport_belt_gate_open(
    client: RconClient, surface: str, force: str,
) -> bool:
    """Mirror the fast-belt gate before a recipe loan can configure a cell."""
    if not _electric_furnace_producer_started(client, surface, force):
        return False
    iron_furnaces, iron_drills = _iron_capacity_for_fast_belts(
        client, surface, force,
    )
    return _fast_belt_iron_capacity_met(client, surface, force, iron_furnaces, iron_drills)


def _measured_item_rate(
    client: RconClient, surface: str, force: str, item: str, *, consumed: bool = False,
) -> float | None:
    """Items/s the force produced (or ``consumed``), from two cumulative statistics readings.

    The readings must be at least ``_ITEM_RATE_WINDOW_TICKS`` apart; until then the last measured
    rate stands.  None means unmeasured (first reading, unreadable, or a counter reset), and every
    gate keeps its nominal rule on None.
    """
    if not hasattr(client, "command"):
        return None
    counter = "get_output_count" if consumed else "get_input_count"
    lua = (
        "local ok,r=pcall(function() local f=game.forces[" + json.dumps(force) + "];"
        "local s=game.surfaces[" + json.dumps(surface) + "];"
        "return game.tick..','..f.get_item_production_statistics(s)." + counter
        + "(" + json.dumps(item) + ") end);rcon.print(ok and r or 'NONE')"
    )
    try:
        tick_text, count_text = live_base.run_silent_command(client, lua).strip().split(",", 1)
        tick, count = int(tick_text), float(count_text)
        if tick < 0 or not math.isfinite(count) or count < 0:
            return None
    except (ValueError, AttributeError, OSError, RconError):
        return None
    samples = _ITEM_RATE_SAMPLES.setdefault(client, {})
    key = (surface, force, item, consumed)
    previous = samples.get(key)
    if previous is None or tick < previous[0] or count < previous[1]:
        samples[key] = (tick, count, None)
        return None
    if tick - previous[0] < _ITEM_RATE_WINDOW_TICKS:
        return previous[2]
    rate = (count - previous[1]) * _GAME_TICKS_PER_SECOND / (tick - previous[0])
    samples[key] = (tick, count, rate)
    return rate


def _fast_belt_iron_draw_margin() -> float:
    """Iron-plate/s the nominal 24-furnace gate stands for: 24 stone furnaces (speed 1), 7.5/s."""
    spec = LINE_RECIPES["iron-plate"]
    return _FAST_BELT_IRON_CAPACITY * spec.get("product_amount", 1) / spec["craft_time"]


def _fast_belt_iron_capacity_met(
    client: RconClient, surface: str, force: str, iron_furnaces: int, iron_drills: int,
) -> bool:
    """Nominal 24 iron furnaces and drills; or (measured_belt_furnace_gates) measured throughput.

    The lever accepts live iron-plate production at the draw margin a 24-furnace line delivers,
    even below the nominal machine counts.  Unmeasured throughput keeps the nominal rule.
    """
    if _session_lever("measured_belt_furnace_gates"):
        rate = _measured_item_rate(client, surface, force, "iron-plate")
        if rate is not None and math.isfinite(rate) and rate > 0:
            return rate >= _fast_belt_iron_draw_margin()
    return min(iron_furnaces, iron_drills) >= _FAST_BELT_IRON_CAPACITY


def _bootstrap_furnace_headroom(
    client: RconClient, surface: str, force: str, recipe: str,
    cap: int, wanted: int, existing: int,
) -> int:
    """Bootstrap headroom with the existing exception for unreserved furnace stock."""
    growth_target = wanted
    if _session_lever("measured_belt_furnace_gates"):
        draw = _measured_item_rate(client, surface, force, recipe, consumed=True)
        if draw is not None and math.isfinite(draw) and draw > 0:
            growth_target = min(wanted, smelter_count_for_draw(recipe, draw))
        elif recipe == "steel-plate":
            cap = FURNACES_PER_MODULE
        if growth_target <= cap:
            return cap
    if _stocked_furnaces_cover_growth(client, surface, force, recipe, growth_target, existing):
        return max(cap, growth_target)
    return cap


def _bootstrap_loan_stock(
    client: RconClient, surface: str, force: str, target_item: str,
) -> tuple[dict[str, int], dict[str, int]]:
    """Physical stock plus the share not reserved away from this producer."""
    actual = live_base.available_items(client, surface, force)
    ledger = _MATERIAL_RESERVATION_LEDGER
    usable = (
        ledger.allocatable_stock(actual, claimant=_material_project_id(target_item))
        if ledger is not None else dict(actual)
    )
    return actual, usable


@dataclass(frozen=True)
class LoanInputEvidence:
    """Independent observations; None means the API did not establish a fact."""

    global_stock: Mapping[str, int] | None
    allocatable_stock: Mapping[str, int] | None
    requester: Mapping[str, int] | None
    local_inputs: Mapping[str, int] | None
    incoming: Mapping[str, int] | None
    electrical_network_id: int | None
    logistic_network_id: int | None
    power: bool | None
    recipe: str | None
    gate: Mapping[str, object] | None
    crafts: int | None
    fed: bool | None
    observed_gate: Mapping[str, object] | None = None
    circuit_enabled: bool | None = None


def _loan_input_evidence(
    client, surface, force, loan, step, crafts=None,
) -> LoanInputEvidence:
    try:
        spec = LINE_RECIPES[step.recipe]
        needs = dict(zip(spec["ingredients"], spec["amounts"], strict=True))
        if not needs:
            needs = None
    except (KeyError, TypeError, ValueError):
        needs = None
    try:
        global_stock, allocatable = _bootstrap_loan_stock(client, surface, force, loan.target_item)
    except Exception:
        global_stock = allocatable = None
    try:
        requester = live_base.chest_contents(client, surface, loan.requester_position)
    except Exception:
        requester = None
    try:
        local = {item: live_base.loan_cell_item_count(
            client, surface, loan.requester_position, loan.machine_position, item,
        ) for item in needs} if needs else None
    except Exception:
        local = None
    try:
        electrical = live_base.pole_network_id(client, surface, loan.requester_position)
    except Exception:
        electrical = None
    try:
        rows = live_base.mall_gate_survey(client, surface, force)
        row = next(row for row in rows if tuple(row.get("position", ())) == tuple(loan.machine_position))
        recipe = row.get("recipe")
        observed_gate, circuit_enabled = row.get("gate"), row.get("circuit_enabled")
        gate = observed_gate if circuit_enabled is False else None
    except Exception:
        recipe = gate = observed_gate = circuit_enabled = None
    fed = (all(local.get(item, 0) >= amount for item, amount in needs.items())
           if local is not None and needs else None)
    return LoanInputEvidence(global_stock, allocatable, requester, local, None,
                             electrical, None, None, recipe, gate, crafts, fed, observed_gate, circuit_enabled)


def _loan_step_cell_fed(client, surface, force, loan, step) -> bool | None:
    """Whether one craft is physically in the cell, independently of source stock."""
    return _loan_input_evidence(client, surface, force, loan, step).fed


def _loan_machine_status(client, surface, position) -> str | None:
    """Keep failed or unsupported status reads distinct from a resumed cell."""
    try:
        status = live_base.entity_status_name(client, surface, position)
    except Exception:
        return None
    if not isinstance(status, str) or not status or status.startswith("unknown_status_"):
        return None
    return status


def _loan_step_requester_unreachable(
    client: RconClient, surface: str, force: str,
    loan: MallBootstrapLoan, step,
) -> bool:
    """Whether the loan cell's own requester is short and its network cannot feed it.

    C92/C4 replay: the requester held 0 plastic/cable/circuits while the base
    held 1,693 cable and 74 circuits, and ``network_item_count`` at the
    requester read none. Spendable stock elsewhere is not deliverable there;
    the gate-refresh loop then raised mall_loan_gate_mismatch. This predicate
    names that state so the caller can use the existing cell delivery instead
    of counting a configuration refresh that cannot help.
    """
    try:
        spec = LINE_RECIPES.get(step.recipe, {})
        needs = [
            (str(item), float(amount))
            for item, amount in zip(
                spec.get("ingredients", ()), spec.get("amounts", ()),
                strict=True,
            )
        ]
    except Exception:
        return False
    if not needs:
        return False
    try:
        held = live_base.chest_contents(client, surface, loan.requester_position)
    except Exception:
        return False
    short = [(item, amount) for item, amount in needs if float(held.get(item, 0)) < amount]
    if not short:
        return False
    for item, _amount in short:
        try:
            local = live_base.network_item_count(
                client, surface, force, loan.requester_position, item,
            )
        except Exception:
            return False
        if local is not None and local > 0:
            return False
    return True


def _bootstrap_loan_products_finished(
    client: RconClient, surface: str, loan: MallBootstrapLoan,
) -> int | None:
    """Read the borrowed assembler's monotonic craft count."""
    counter = live_base.progress_counters(
        client, surface, [loan.machine_position],
    ).get(loan.machine_position)
    return int(counter // 1000) if counter is not None else None


def _bootstrap_loan_minimum_crafts(
    loan: MallBootstrapLoan, step, actual: Mapping[str, int],
) -> int:
    """Crafts needed for the bill, excluding optional spare production."""
    if step.recipe != loan.target_item:
        return step.crafts
    missing = max(0, loan.target_count - int(actual.get(loan.target_item, 0)))
    product_amount = max(
        1, math.floor(float(LINE_RECIPES[step.recipe].get("product_amount", 1))),
    )
    return math.ceil(missing / product_amount)


def _bootstrap_loan_minimum_fulfilled(
    loan: MallBootstrapLoan, actual: Mapping[str, int],
    products_finished: int | None,
) -> bool:
    if int(actual.get(loan.target_item, 0)) >= loan.target_count:
        return True
    if loan.target_item == "advanced-circuit":
        # A seed must be transferable to its chest consumer. Lifetime crafts
        # alone can describe output still inside the borrowed machine.
        return False
    if (
        loan.production_target > loan.target_count
        and loan.step_minimum_crafts == 0
    ):
        # V3 spare-phase metadata persists that the blocking bill completed,
        # even while the borrowed cell is making a prerequisite for extras.
        return True
    return bool(
        loan.step_recipe == loan.target_item
        and loan.step_baseline_finished is not None
        and loan.step_minimum_crafts is not None
        and products_finished is not None
        and (
            products_finished - loan.step_baseline_finished
            >= loan.step_minimum_crafts
        )
    )


def _bootstrap_loan_credited_stock(
    loan: MallBootstrapLoan, actual: Mapping[str, int], usable: Mapping[str, int],
) -> tuple[dict[str, int], dict[str, int]]:
    """Apply durable prerequisite credits without inventing final products."""
    credited_actual = dict(actual)
    credited_usable = dict(usable)
    for recipe, target_count in loan.completed_step_targets:
        if recipe == loan.target_item:
            continue
        credited_actual[recipe] = max(
            int(credited_actual.get(recipe, 0)), target_count,
        )
        credited_usable[recipe] = max(
            int(credited_usable.get(recipe, 0)), target_count,
        )
    return credited_actual, credited_usable


def _bootstrap_loan_spend_credits(
    loan: MallBootstrapLoan, crafts: int,
) -> MallBootstrapLoan:
    """Charge final-recipe crafts against the prerequisite credits that funded them.

    A credit stands in for prerequisite stock in flight to this loan. Once the
    final recipe has crafted, that stock is consumed; left in place, the credit
    funded every renewed batch (C16: pole loans kept "32 iron-stick" credit
    after eight poles ate them, then starved on zero sticks for the rest of the run).
    """
    spec = LINE_RECIPES.get(loan.target_item, {})
    per_craft = dict(zip(spec.get("ingredients", ()), spec.get("amounts", ())))
    remaining = []
    for recipe, count in loan.completed_step_targets:
        if recipe in per_craft:
            count -= math.ceil(float(per_craft[recipe]) * max(0, crafts))
        if count > 0:
            remaining.append((recipe, count))
    # The requester still carries the old tag until the next plan replaces it.
    return replace(loan, completed_step_targets=tuple(remaining), observed_group=loan.live_group)


def _bootstrap_loan_persisted_step(
    loan: MallBootstrapLoan, actual: Mapping[str, int],
) -> MallBootstrapStep | None:
    """Keep an unfinished configured step stable across stock churn."""
    if (
        loan.step_recipe is None
        or loan.step_required_crafts is None
    ):
        return None
    product_amount = max(
        1, math.floor(float(
            LINE_RECIPES.get(loan.step_recipe, {}).get("product_amount", 1)
        )),
    )
    target_count = loan.step_target_count
    if target_count is None:
        target_count = (
            int(actual.get(loan.step_recipe, 0))
            + loan.step_required_crafts * product_amount
        )
    return MallBootstrapStep(
        loan.step_recipe, target_count, loan.step_required_crafts,
    )


def _captured_donor_gate(bridge, surface, force, loan):
    from orchestrator.mall_donor_gate import original_limit

    captured = original_limit(bridge, surface, force, loan)
    if captured is None:
        raise _loan_stock_blocker(loan, surface, force, "mall_donor_gate_unverified",
                                  "no acknowledged donor condition matches this loan")
    return captured


def _restore_bootstrap_loan(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    loan: MallBootstrapLoan, emit: Callable[[str], None], *, reason: str,
    reference_point: Point | None = None,
    require_identity_guard: bool = False,
    clear_chest_gate: bool = False,
) -> None:
    """Restore the borrowed cell before another dependency may claim it."""
    global _BOOTSTRAP_LOAN_CONFIGURATION_REVISION
    if loan.proposed:
        # The donor was selected but never borrowed: nothing changed on the map, so nothing is released.
        emit(f"  MALL BOOTSTRAP LOAN NOT STARTED: {loan.target_item} on {loan.original_recipe} at "
             f"{loan.machine_position} -- {reason}; the donor cell is unchanged")
        return
    key = (surface, force, loan.original_recipe)
    restore_gate = _MALL_STOCK_GATE_FLOORS.get(key)
    if loan.donor_receipt:
        captured = _captured_donor_gate(bridge, surface, force, loan)
        restore_gate = max(restore_gate if restore_gate is not None else captured,
                           _RAISED_STOCK_GATE_FLOORS.get(key, 0))
        emit(f"  MALL DONOR GATE: {loan.original_recipe} unit {loan.machine_unit} "
             f"original <{captured}, restoring <{restore_gate} from {loan.donor_receipt}")
    guard_identity = (
        bool(loan.donor_receipt)
        or ((require_identity_guard or _session_lever("loan_input_recovery")) and hasattr(client, "command"))
    )
    if guard_identity:
        _require_loan_executor(client, surface, force, loan)
        if not loan.machine_unit or not loan.requester_unit:
            raise _loan_stock_blocker(loan, surface, force, "mall_loan_scope_unverified",
                                      "donor restoration requires observed assembler and requester units")
    if hasattr(client, "command") and not (loan.releasing and loan.current_recipe == loan.original_recipe
                                           and loan.original_recipe != loan.target_item):
        release = release_bootstrap_loan_plan(loan, guard_identity=guard_identity)
        release["surface"], release["force"] = surface, force
        try:
            _submit(client, bridge, surface, release, f"release_bootstrap_loan_{loan.target_item}", emit)
        except StuckError as error:
            if "release_destination_full" not in str(error):
                raise
            raise ProductionPrerequisiteDeferred(
                f"{loan.target_item} cell recovery waits for provider space",
                code="mall_cell_release_wait", state="supply_wait",
                details={"item": loan.target_item, "requester": list(loan.requester_position),
                         "provider": list(loan.provider_position)},
            ) from error
    if loan.original_recipe == loan.target_item and loan.target_item not in _NON_VACATABLE_STANDING_CELLS:
        acknowledgement = release_bootstrap_loan_plan(loan, acknowledge=True, guard_identity=guard_identity)
        acknowledgement["surface"], acknowledgement["force"] = surface, force
        _submit(client, bridge, surface, acknowledgement, f"vacate_finite_cell_{loan.target_item}", emit)
        MANAGED_INTERMEDIATE_SOURCES.pop(loan.target_item, None)
        _MALL_REFRESH_SIGNATURES.clear()
        emit(f"  FINITE CELL RELEASED: {loan.target_item} at {loan.machine_position}; requests and owned WIP cleared")
        return
    try:
        shared_provider = mall_slot_uses_shared_provider(
            client, surface, loan.machine_position,
            reference_point or (3.0, -1.0),
        )
    except Exception:
        # Unknown geometry must not strand the cell behind a count bar:
        # an open shared chest never blocks, a wrong guess might.
        shared_provider = True
    packed = _session_lever("quad_mall_packing") and packed_quad_partner(
        client, surface, loan.machine_position, reference_point or (3.0, -1.0),
    )
    plan = restore_bootstrap_loan_plan(
        loan,
        provider_stock_target=_MALL_ITEM_PROVIDER_LIMITS.get(
            (surface, force, loan.original_recipe),
        ),
        provider_fill_chest=shared_provider,
        stock_gate_target=restore_gate,
        chest_gate_target=(packed_quad_chest_cap(loan.original_recipe) if packed
                           else _feedstock_chest_cap(loan.original_recipe)),
        retain_loan_tag=hasattr(client, "command"),
        clear_chest_gate=clear_chest_gate,
    )
    plan["surface"], plan["force"] = surface, force
    if guard_identity:
        from orchestrator.mall_construction import survey_mall_cell

        actions = plan["phases"][0]["actions"]
        requester, machine, provider = actions
        try:
            observation = survey_mall_cell(client, surface, force, machine, loan.requester_position,
                                           include_unconfigured=True)
        except (RuntimeError, OSError, ValueError):
            observation = None
        cell, chest = observation or ({}, {})
        if (cell.get("unit_number") != loan.machine_unit or chest.get("unit_number") != loan.requester_unit
                or loan.live_group not in chest.get("groups", ())
                or cell.get("recipe") not in {"", loan.original_recipe} or cell.get("gate") is None
                or type(cell.get("circuit_enabled")) is not bool):
            raise _loan_stock_blocker(loan, surface, force, "mall_loan_scope_unverified",
                                      "released cell changed before donor restoration")
        machine["configuration_preconditions"] = mall_configuration_guard(
            loan.machine_unit, cell["recipe"], cell["gate"], cell["circuit_enabled"],
            loan.requester_position, loan.requester_unit, sorted(chest["groups"]),
        )
        actions[:] = [machine, requester, provider]
    _submit(
        client, bridge, surface, plan,
        f"restore_bootstrap_loan_{loan.target_item}", emit,
    )
    if loan.donor_receipt:
        from orchestrator.mall_donor_gate import restored

        if not restored(client, surface, force, loan, machine, restore_gate):
            raise _loan_stock_blocker(loan, surface, force, "mall_donor_gate_unverified",
                                      "restored donor condition not confirmed; retaining loan marker")
        emit(f"  MALL DONOR GATE VERIFIED: {loan.original_recipe} unit {loan.machine_unit} <{restore_gate}")
    if hasattr(client, "command"):
        acknowledgement = release_bootstrap_loan_plan(
            loan, acknowledge=True, restore_recipe=loan.original_recipe, guard_identity=guard_identity,
        )
        acknowledgement["surface"], acknowledgement["force"] = surface, force
        _submit(client, bridge, surface, acknowledgement, f"acknowledge_loan_restore_{loan.target_item}", emit)
    _BOOTSTRAP_LOAN_CONFIGURATION_REVISION += 1
    _MALL_REFRESH_SIGNATURES.clear()
    emit(
        f"  MALL BOOTSTRAP LOAN RESTORED: {loan.original_recipe} at "
        f"{loan.machine_position}; {reason}"
    )


def _binding_loan_shields_preempt(
    client: RconClient, surface: str, force: str,
    loan: MallBootstrapLoan, preempt_for: str,
) -> bool:
    """Whether the active loan keeps its cell against this preemptor.

    A loan still short of its blocking bill on foundation-binding work is not
    time-sliced away for a non-binding batch (2026-09-03: drills at 2/8 with
    mine ghosts pending yielded to circuits-200 stockpiling). Bill-met loans
    and binding-vs-binding contention preempt as before. Dry harnesses
    default to preemptible.
    """
    if preempt_for in _BLOCKING_MALL_ITEMS:
        return False
    if loan.target_item not in _BLOCKING_MALL_ITEMS:
        return False
    if not hasattr(client, "command"):
        return False
    try:
        have = live_base.transferable_items(client, surface, force).get(
            loan.target_item, 0,
        )
    except Exception:
        return False
    return int(have) < loan.target_count


def _emit_loan_cell_telemetry(
    client: RconClient, surface: str, force: str,
    loan: MallBootstrapLoan, step, actual: Mapping[str, int],
    products_finished: int | None, emit: Callable[[str], None], *,
    reference_point: Point | None = None,
) -> None:
    """One read-only diagnostic line for a blocked loan cell. Zero behavior
    change: every probe is guarded, nothing is submitted, and any failure
    emits a skip marker instead of raising.

    A bare LOAN WAIT cannot distinguish the four stall shapes seen live
    (2026-09-06: which ingredient is missing at the stalled requester,
    whether the pool has a free slot, what the other active loans hold, and
    whether the bill or the spare ceiling drives restore). This names all
    four from explicit live facts on every wait pass.
    """
    try:
        spec = LINE_RECIPES.get(step.recipe, {})
        ingredients = [
            (str(item), float(amount))
            for item, amount in zip(
                spec.get("ingredients", ()), spec.get("amounts", ()),
                strict=True,
            )
        ]
    except Exception:
        ingredients = []
    try:
        contents = live_base.chest_contents(
            client, surface, loan.requester_position,
        )
    except Exception:
        contents = {}
    try:
        committed = (
            (
                mall_demand_slot_count(client, surface, reference_point)
                if _independent_mall_ready(client, surface, force)
                else mall_slot_count(client, surface, reference_point)
            )
            if reference_point is not None else None
        )
    except Exception:
        committed = None
    try:
        loans = active_bootstrap_loans(client, surface, force)
    except Exception:
        loans = ()
    try:
        missing = "-"
        scarcest = 0.0
        # C58-C77 (2026-11-06): the AC requester held plastic-bar 0 in 79% of
        # 1,978 lines while the base held 50+, and `missing` (base-wide) stayed
        # "-", so the reachability probe never ran. Name the ingredient the
        # requester itself lacks a craft of, independent of base-wide stock.
        starved = "-"
        driest = 1.0
        for item, amount in ingredients:
            held = float(contents.get(item, 0))
            short = float(amount) - held - float(actual.get(item, 0))
            if short > scarcest:
                scarcest = short
                missing = item
            if amount > 0 and held / float(amount) < driest:
                driest = held / float(amount)
                starved = item
        probe = missing if missing != "-" else starved
        baseline = loan.step_baseline_finished or 0
        crafts_done = (
            max(0, int(products_finished) - int(baseline))
            if products_finished is not None else None
        )
        need = loan.step_required_crafts
        requester = ",".join(
            f"{item}={contents.get(item, 0)}" for item, _ in ingredients
        ) or "-"
        net_stock = actual
        transferable = {}
        if hasattr(client, "command"):
            net_stock = live_base.available_items(client, surface, force)
            transferable = live_base.transferable_items(client, surface, force)
        net = ",".join(
            f"{item}={int(net_stock.get(item, 0))}" for item, _ in ingredients
        ) or "-"
        sources = ",".join(
            f"{item}={int(transferable.get(item, 0))}" for item, _ in ingredients
        ) if hasattr(client, "command") else "?"
        locked = ",".join(
            f"{item}={max(0, net_stock.get(item, 0) - transferable.get(item, 0))}"
            for item, _ in ingredients
        ) if hasattr(client, "command") else "?"
        slot_limit = _bootstrap_mall_slot_limit(client, surface, force)
        pool = _mall_pool_text(committed, slot_limit)
        table = ",".join(
            f"{holder.target_item}:{holder.step_recipe or holder.current_recipe}"
            f"@({holder.machine_position[0]:.1f},{holder.machine_position[1]:.1f})"
            for holder in loans
        ) or "-"
        # Reachable item counts and electrical identity are distinct facts;
        # neither identifies assigned cargo or proves requester receipt.
        far = "?"
        near_network = "?"
        if probe != "-":
            try:
                network_count = live_base.network_item_count(
                    client, surface, force, loan.requester_position, probe,
                )
            except Exception:  # noqa: BLE001 -- diagnostic only
                network_count = None
            far = f"{probe}=?" if network_count is None else f"{probe}={network_count}"
            try:
                network_id = live_base.pole_network_id(
                    client, surface, loan.requester_position,
                )
            except Exception:  # noqa: BLE001 -- diagnostic only
                network_id = None
            near_network = "unknown" if network_id is None else str(network_id)
        emit(
            f"  LOAN CELL TELEMETRY: {step.recipe} at {loan.machine_position} "
            f"bill {int(actual.get(loan.target_item, 0))}/{loan.target_count}"
            f"+{loan.production_target} "
            f"crafts {crafts_done if crafts_done is not None else '?'}"
            f"/{need if need is not None else '?'} "
            f"| requester {requester} net {net} missing {missing} "
            f"| pool {pool} free | loans {table}"
            f" | transferable {sources} | locked {locked}"
            + (f" | starved {starved}" if missing == "-" and starved != "-" else "")
            + (f" | reachable {far}" if far != "?" else "")
            + (f" | electrical_network {near_network}" if near_network != "?" else "")
        )
    except Exception as error:
        emit(f"  LOAN CELL TELEMETRY skipped: {error}")


def _bootstrap_loan_step_decision(loan, actual, usable, products_finished, *, spendable=None):
    """Pure proposed step before live preemption, admission and release guards.

    Execution and previews share the same stock/credit/persisted-step calculation.
    The result grants no allocation, configuration or release authority.
    """
    global _AC_BOOTSTRAP_SEED_DELIVERED
    minimum_fulfilled = _bootstrap_loan_minimum_fulfilled(
        loan, actual, products_finished,
    )
    if (
        loan.target_item == "advanced-circuit"
        and minimum_fulfilled
        and not _AC_BOOTSTRAP_SEED_DELIVERED
    ):
        # Lever A evidence latch: the finite AC seed crafted AND delivered its
        # bill.  Observational only -- a preview may set it too, because it
        # records a world fact, not an action.  The loan tag is released right
        # after fulfillment, so without this durable record the slot-cap
        # decision would stop counting the completed loan once the borrowed
        # cell is restored.
        _AC_BOOTSTRAP_SEED_DELIVERED = True
    # A prerequisite's stock target cannot be satisfied by another cell's WIP.
    completion_stock = actual if spendable is None else spendable
    completed_prerequisite = bool(
        loan.step_recipe is not None
        and loan.step_recipe != loan.target_item
        and (
            (
                loan.step_baseline_finished is not None
                and loan.step_required_crafts is not None
                and products_finished is not None
                and products_finished - loan.step_baseline_finished
                >= loan.step_required_crafts
            )
            or (
                loan.step_target_count is not None
                and int(completion_stock.get(loan.step_recipe, 0)) >= loan.step_target_count
            )
        )
    )
    if completed_prerequisite:
        persisted = _bootstrap_loan_persisted_step(loan, actual)
        assert persisted is not None
        loan = loan.credit_completed_step(
            persisted.recipe, persisted.target_count,
        )
    planning_actual, planning_usable = _bootstrap_loan_credited_stock(
        loan, actual, usable,
    )
    planning_target = (
        loan.production_target if minimum_fulfilled else loan.target_count
    )
    step = next_bootstrap_step(
        loan.target_item, planning_target, planning_usable, planning_actual,
    )
    persisted = _bootstrap_loan_persisted_step(loan, actual) if loan.step_recipe is not None else None
    step = preserve_bootstrap_step(step, persisted, completed=completed_prerequisite)
    return loan, minimum_fulfilled, completed_prerequisite, planning_target, step


def _require_loan_executor(client, surface, force, loan):
    from orchestrator.configuration_preconditions import supports_guarded_configuration

    if not supports_guarded_configuration(client, "loan_input_recovery"):
        raise _loan_stock_blocker(loan, surface, force, "mall_loan_scope_unverified",
                                  "executor could not confirm the loan recovery guards")


def _loan_stock_scopes(client, surface, force, loan, stock):
    try:
        return _cell_stock_scopes(client, surface, force, loan.target_item, stock)
    except (RuntimeError, OSError, ValueError) as error:
        raise _loan_stock_blocker(
            loan, surface, force, "mall_loan_scope_unverified", "outstanding stock obligations could not be verified",
        ) from error


def _cell_stock_scopes(client, surface, force, target, stock):
    pending = live_base.pending_construction_items(client, surface, force)
    remaining = {item: max(0, count - pending.get(item, 0)) for item, count in stock.items()}
    ledger = _MATERIAL_RESERVATION_LEDGER
    if ledger is None:
        return remaining, {}
    if (ledger.surface, ledger.force) != (surface, force):
        raise ValueError("material ledger belongs to another surface or force")
    # The transfer separately rechecks pending ghosts in its execution tick.
    return ledger.preview_stock_scopes(remaining, claimant=_material_project_id(target))


def _loan_request_ownership_ok(row: Mapping[str, Any], group: str = "") -> bool:
    """Allow delivery to a paired mall requester shared only with its opposite-side mall sibling when opt-in armed."""
    if row.get("exclusive_request"):
        return True
    config = active_session_config()
    if not (config and config.shared_requester_loan_delivery):
        return False
    ownership = row.get("request_ownership")
    if not isinstance(ownership, Mapping) or ownership.get("case") != "item_requested_by_other_active_section":
        return False
    owned = ownership.get("owned_section")
    others = ownership.get("other_sections")
    if not isinstance(owned, Mapping) or not isinstance(others, list) or not others:
        return False
    owned_group = str(group or owned.get("group") or "")
    if ":left:" in owned_group or owned_group.endswith(":left"):
        sibling_suffix = ":right"
    elif ":right:" in owned_group or owned_group.endswith(":right"):
        sibling_suffix = ":left"
    else:
        return False
    loan_tags = bool(config.prune_stale_same_side_loan_sections)
    return all(
        isinstance(sec, Mapping)
        and isinstance(sec.get("group"), str)
        and (
            (sec["group"].startswith("mall:") and sec["group"].endswith(sibling_suffix))
            # ops_prune_stale_same_side_loan_sections: the sibling machine's own live loan tag.
            or (loan_tags and _loan_tag_side(sec["group"]) == sibling_suffix[1:])
        )
        for sec in others
    )


def _loan_tag_side(group: str) -> str | None:
    """The side field of a v4 bootstrap loan tag (``mall-bootstrap:v4:orig:target:n:n:<side>:...``)."""
    parts = group.split(":")
    return parts[6] if len(parts) > 6 and parts[:2] == ["mall-bootstrap", "v4"] else None


def _sibling_delivery_kwargs(row: Mapping[str, Any]) -> dict[str, bool]:
    """Native delivery guards matching ``_loan_request_ownership_ok`` for a shared requester."""
    if row.get("exclusive_request"):
        return {}
    config = active_session_config()
    return {"allow_paired_sibling": True,
            **({"allow_sibling_loan_tag": True}
               if config and config.prune_stale_same_side_loan_sections else {})}


def _prune_stale_loan_side_groups(client, surface: str, plan: dict, recipe: str, side: str) -> None:
    """ops_prune_stale_same_side_loan_sections: drop other ``mall:*:<side>`` groups on this half's requester.

    Each side of a paired cell is one machine. A permanent conversion entered from a
    never-configured loan (live s206151: inserter and transport-belt cells promoted to pipe)
    kept the old recipe's same-side group, so the next borrower shared iron-plate with a dead
    request and every delivery stopped at request_ownership_unverified. The opposite half's
    groups are untouched.
    """
    config = active_session_config()
    if not (config and config.prune_stale_same_side_loan_sections) or not hasattr(client, "command"):
        return
    for phase in plan.get("phases", ()):
        for action in phase.get("actions", ()):
            if action.get("entity") == "requester-chest":
                try:
                    _clear_stale_side_requests(client, surface, action, recipe, side)
                except (OSError, RuntimeError, ValueError):
                    pass  # An unread chest keeps the planned clear list.


def _deliver_blocked_mall_input(client, surface, force, cell, counter, target, missing, emit, *, fill_request=False):
    """Move transferable stock into the verified requester for blocked ingredients."""
    delivered = {}
    try:
        stock = live_base.transferable_items(client, surface, force)
        usable, protected = _cell_stock_scopes(client, surface, force, target, stock)
        amounts = dict(zip(LINE_RECIPES[cell.recipe]["ingredients"],
                           LINE_RECIPES[cell.recipe]["amounts"], strict=True))
        for ingredient, amount in amounts.items():
            if ingredient not in missing:
                continue
            available, floor = usable.get(ingredient, 0), protected.get(ingredient, 0)
            row = missing[ingredient]
            if isinstance(row, dict):
                row.setdefault("transferable", stock.get(ingredient, 0))
                row["protected"] = floor
                if "source_free" in row:
                    pending = stock.get(ingredient, 0) - available - floor
                    available = max(0, min(available, row["source_free"] - floor - pending))
                    if not _loan_request_ownership_ok(row, cell.group) or row.get("incoming") is None:
                        available = 0
                row["sourceable"] = available
            if available <= 0:
                continue
            moved = live_base.deliver_loan_input(
                client, surface, force, cell, counter, ingredient, math.ceil(amount),
                available, floor, across_networks=True,
                **({"fill_request": True} if fill_request else {}),
                **(_sibling_delivery_kwargs(row)
                   if isinstance(row, dict) and "exclusive_request" in row else {}),
            )
            if moved:
                delivered[ingredient] = moved
                emit(f"  CELL INPUT DELIVERED: {moved} {ingredient} to {target} requester at {cell.requester}")
            elif isinstance(row, dict):
                row["reason"] = "transfer_receipt_unverified" if moved is None else "transfer_unfulfilled"
    except (OSError, RuntimeError, ValueError) as error:
        emit(f"  CELL INPUT DELIVERY WAIT: {error}")
    return delivered


def _deliver_standing_mall_input(client, surface, force, item, position, provider, missing, emit):
    try:
        rows = live_base.mall_gate_survey(client, surface, force, position=position)
    except (OSError, RuntimeError, ValueError):
        return
    groups = {recipe_group_name(item, side) for side in (None, "left", "right")}
    for row in rows:
        if row["recipe"] != item:
            continue
        for requester in row["requesters"]:
            for group in sorted(groups.intersection(requester["groups"])):
                cell = live_base.LoanCellIdentity(
                    position, tuple(requester["position"]), provider, row["entity"], item,
                    group, row["unit_number"], requester["unit_number"],
                )
                delivered = _deliver_blocked_mall_input(
                    client, surface, force, cell, None, item, missing, emit, fill_request=True,
                )
                if delivered:
                    return delivered


def _loan_cell_identity(loan):
    return live_base.LoanCellIdentity(
        loan.machine_position, loan.requester_position, loan.provider_position,
        loan.machine_name, loan.current_recipe, loan.live_group, loan.machine_unit, loan.requester_unit,
    )


def _loan_stock_blocker(loan, surface, force, code, problem, **facts):
    return ProductionPrerequisiteDeferred(
        f"{loan.target_item} loan at {loan.machine_position}: {problem}",
        code=code, state="supply_wait",
        details={
            "target": loan.target_item, "recipe": loan.step_recipe, "group": loan.live_group,
            "owner": _material_project_id(loan.target_item), "surface": surface, "force": force,
            "machine_position": list(loan.machine_position), "requester": list(loan.requester_position),
            **facts,
        },
    )


def _scoped_loan_inventory(client, surface, force, loan, counter, items, *, recheck_on_progress=None):
    cell = _loan_cell_identity(loan)
    expected_counter = counter
    first_refusal = None
    for attempt in range(2):
        try:
            snapshot = live_base.observe_loan_cell(client, surface, force, cell, expected_counter, items)
        except live_base.LoanCellScopeRefused as error:
            refusal = error.receipt
            observed_counter = refusal.get("products_finished")
            if (
                recheck_on_progress is not None and attempt == 0
                and refusal["reason"] == "craft_counter_changed"
                and observed_counter is not None and observed_counter > counter
                and cell.machine_unit is not None and cell.requester_unit is not None
                and refusal.get("machine_unit") == cell.machine_unit
                and refusal.get("requester_unit") == cell.requester_unit
                and refusal.get("provider_unit") is not None
                and refusal.get("recipe") == cell.recipe
            ):
                # Recheck every guard with the new counter, including the same provider.
                first_refusal = refusal
                expected_counter = observed_counter
                cell = replace(cell, provider_unit=refusal["provider_unit"])
                continue
        except live_base.MalformedLoanCellReadback as error:
            refusal = error.receipt
        except (OSError, RuntimeError, ValueError) as error:
            refusal = {
                "reason": "invalid_readback" if isinstance(error, (live_base.TelemetryError, ValueError))
                else "readback_unavailable",
                "error_type": type(error).__name__,
            }
        else:
            if first_refusal is None:
                return snapshot
            if snapshot["tick"] >= first_refusal["tick"]:
                recheck_on_progress(
                    f"  LOAN SCOPE RECHECK: {cell.recipe} at {cell.machine} "
                    f"counter {counter} -> {expected_counter}, ticks {first_refusal['tick']} -> {snapshot['tick']}, "
                    f"units {cell.machine_unit}/{cell.requester_unit}/{cell.provider_unit}, group {cell.group}"
                )
                return snapshot
            refusal = {"reason": "scope_tick_regressed", "tick": snapshot["tick"]}
        break
    raise _loan_stock_blocker(
        loan, surface, force, "mall_loan_scope_unverified",
        f"scoped inventory could not be verified ({refusal['reason']})",
        counter=counter, items=list(items), provider=list(cell.provider),
        expected_machine_unit=cell.machine_unit, expected_requester_unit=cell.requester_unit,
        scope_refusal=first_refusal or refusal,
        **({"scope_recheck": refusal} if first_refusal is not None else {}),
    )


def _starved_loan_inputs(client, surface, force, loan, recipe, counter):
    if counter is None or not hasattr(client, "command"):
        return {}
    if _loan_machine_status(client, surface, loan.machine_position) != "item_ingredient_shortage":
        return {}
    spec = LINE_RECIPES.get(recipe)
    if spec is None:
        return {}
    inputs = {}
    for item, amount in zip(spec["ingredients"], spec["amounts"], strict=True):
        try:
            supply = live_base.loan_cell_input_supply(
                client, surface, force, loan.requester_position, loan.machine_position,
                recipe, item, counter,
            )
        except (OSError, RuntimeError, ValueError):
            continue
        if supply is None:
            continue
        local, reachable, incoming = supply
        per_craft = math.ceil(amount)
        deficit = per_craft - local - incoming
        if deficit > 0:
            inputs[item] = {"local": local, "reachable": reachable, "incoming": incoming,
                            "next_craft_quantity": per_craft, "missing_next_craft": deficit}
    return inputs


def _loan_input_wait_text(item, row):
    text = f"{item}: {row.get('reason') or 'source_unverified'} (needs {row['missing_next_craft']} more"
    ownership = row.get("request_ownership")
    if ownership and not row["exclusive_request"]:
        owned = ownership["owned_section"]
        others = ", ".join(f"#{section['index']} {section['group']!r}"
                           for section in ownership["other_sections"]) or "none"
        text += (f" of {row['next_craft_quantity']} per craft, {ownership['case']}, "
                 f"owned section #{owned['index']} {owned['group']!r}, other active sections {others}")
    return text + ")"


def _report_starved_loan(client, surface, force, loan, step, counter, *, emit=None):
    """Recover a legacy loan's next craft or report its observed deficit."""
    inputs = _starved_loan_inputs(client, surface, force, loan, step.recipe, counter)
    if inputs:
        cell = _loan_cell_identity(loan)
        try:
            snapshot = live_base.observe_loan_cell(client, surface, force, cell, counter, list(inputs),
                                                   across_networks=True)
        except (OSError, RuntimeError, ValueError, TypeError):
            snapshot = None
        if snapshot is not None:
            if snapshot["status"] != "item_ingredient_shortage" or snapshot["crafting"]:
                return
            cell = replace(cell, machine_unit=snapshot["machine_unit"], requester_unit=snapshot["requester_unit"])
            for item, row in inputs.items():
                observed = snapshot["items"][item]
                local = observed["requester"] + observed["assembler_input"] + observed["feeding"]
                remaining = row["next_craft_quantity"] - local
                incoming = observed.get("incoming")
                row.update(observed, local=local, incoming=incoming, net=observed["aggregate"],
                           locked=observed["aggregate"] - observed["transferable"],
                           missing_next_craft=remaining - (incoming or 0))
            inputs = {item: row for item, row in inputs.items() if row["missing_next_craft"] > 0}
            if not inputs:
                return
        if emit is not None and _deliver_blocked_mall_input(
            client, surface, force, cell, counter, loan.target_item, inputs, emit,
        ):
            return
        for item, row in inputs.items():
            if emit is not None and snapshot is not None and _reclaim_blocked_loan_input(
                client, surface, force, cell, counter, loan.target_item, item, row, emit,
            ):
                return
            row.setdefault("reason", (
                "request_ownership_unverified" if snapshot is not None and not _loan_request_ownership_ok(row, cell.group)
                else "incoming_unknown" if row.get("incoming") is None
                else "source_unreachable_committed_or_unknown" if row.get("transferable") or row.get("reachable")
                else "stock_outside_owner_scope" if row.get("locked", 0) > 0
                else "verified_exhaustion" if snapshot is not None else None
            ))
        baseline = loan.step_baseline_finished
        status = ", ".join(_loan_input_wait_text(item, row) for item, row in sorted(inputs.items()))
        raise _loan_stock_blocker(
            loan, surface, force, "mall_loan_input_unavailable",
            f"requester cannot satisfy the next craft ({status})", inputs=inputs, counter=counter,
            crafts_done=None if baseline is None else counter - baseline,
            blocked_inputs={item: row["missing_next_craft"] for item, row in inputs.items()},
            **({"tick": snapshot["tick"], "machine_unit": cell.machine_unit, "requester_unit": cell.requester_unit}
               if snapshot is not None else {}),
        )


def _reclaim_blocked_loan_input(client, surface, force, cell, counter, target, item, row, emit):
    """Feed the next craft from another demonstrably starved loan's surplus WIP."""
    if not _loan_request_ownership_ok(row, cell.group) or row.get("incoming") is None:
        return False
    row["reclaimable"] = 0
    row["general_sourceable"] = row.get("sourceable", 0)
    row["donor_sourceable"] = 0
    spec = LINE_RECIPES[cell.recipe]
    per_craft = math.ceil(spec["amounts"][spec["ingredients"].index(item)])
    try:
        for loan in active_bootstrap_loans(client, surface, force):
            recipe = loan.current_recipe
            spec = LINE_RECIPES.get(recipe)
            if (loan.proposed or loan.releasing or not loan.machine_unit or not loan.requester_unit
                    or loan.machine_position == cell.machine or loan.requester_position == cell.requester
                    or (loan.step_recipe and loan.step_recipe != recipe) or spec is None
                    or item not in spec["ingredients"]):
                continue
            amounts = dict(zip(spec["ingredients"], spec["amounts"], strict=True))
            donor_counter = _bootstrap_loan_products_finished(client, surface, loan)
            inputs = _starved_loan_inputs(client, surface, force, loan, recipe, donor_counter)
            blocked = next((name for name, supply in inputs.items()
                            if name != item and supply["reachable"] == supply["incoming"] == 0), None)
            if blocked is None:
                row.setdefault("donor_screening", []).append({
                    "target": loan.target_item, "machine_unit": loan.machine_unit,
                    "requester_unit": loan.requester_unit, "group": loan.live_group, "counter": donor_counter,
                    "reason": "no_distinct_unsupplied_blocked_ingredient", "blocked_inputs": inputs,
                })
                continue
            donor = live_base.LoanInputDonor(_loan_cell_identity(loan), donor_counter, blocked,
                                            math.ceil(amounts[blocked]), math.ceil(amounts[item]))
            probe = live_base.loan_donor_input_count(client, surface, force, donor, item)
            probe["donor_target"] = loan.target_item
            row.setdefault("donor_probes", []).append(probe)
            emit(f"  LOAN DONOR PROBE for {target} requester at {cell.requester}: {json.dumps(probe, sort_keys=True)}")
            count = probe["donor_stock"]
            if not count:
                continue
            row["reclaimable"] += count
            stock = live_base.transferable_items(client, surface, force)
            stock[item] = row["transferable"] + count
            usable, protected = _cell_stock_scopes(client, surface, force, target, stock)
            available, floor = usable.get(item, 0), protected.get(item, 0)
            pending = stock[item] - available - floor
            floor = max(floor, row.get("protected", 0))
            sourceable = max(0, min(count, available, row["source_free"] + count - floor - pending))
            row["donor_sourceable"] = max(row["donor_sourceable"], sourceable)
            row["sourceable"] = max(row.get("sourceable", 0), sourceable)
            if sourceable <= 0:
                continue
            moved = live_base.deliver_loan_input(
                client, surface, force, cell, counter, item, per_craft, sourceable, floor,
                across_networks=True, donor=donor,
                **_sibling_delivery_kwargs(row),
            )
            if moved:
                emit(f"  LOAN INPUT RECLAIMED: {moved} {item} for {target} from {loan.target_item} "
                     f"at {loan.requester_position} (blocked on {blocked}; {sourceable} sourceable)")
                return True
            row["reason"] = "transfer_receipt_unverified" if moved is None else "transfer_unfulfilled"
    except (OSError, RuntimeError, ValueError, TypeError) as error:
        emit(f"  CELL INPUT RECLAIM WAIT: {error}")
    return False


def _reclaim_starved_standing_cell(client, bridge, surface, force, item, target, reference_point, emit,
                                  dedicated_positions):
    """Recover a loaned native producer when the bounded fallback needs its stock."""
    if (not hasattr(client, "command")
            or _transferable_or_available_stock(client, surface, force).get(item, 0) >= target):
        return
    for loan in active_bootstrap_loans(client, surface, force):
        if (loan.original_recipe != item or loan.target_item == item or loan.proposed
                or loan.machine_position in dedicated_positions):
            continue
        if not loan.releasing:
            if not loan.step_recipe or loan.current_recipe in {item, ""} or loan.step_recipe != loan.current_recipe:
                continue
            counter = _bootstrap_loan_products_finished(client, surface, loan)
            inputs = _starved_loan_inputs(client, surface, force, loan, loan.current_recipe, counter)
            if not any(row["reachable"] == row["incoming"] == 0 for row in inputs.values()):
                continue
        _restore_bootstrap_loan(
            client, bridge, surface, force, loan, emit, reference_point=reference_point,
            reason=f"standing stock request for {item} needs its loaned cell",
        )
        raise ProductionPrerequisiteDeferred(
            f"restored standing {item} from a starved {loan.target_item} loan",
            code="prerequisite_advanced", state="supply_wait",
            details={"item": item, "target": target, "loan_target": loan.target_item},
        )


def _reconcile_starved_loan(
    client, surface, force, loan, step, counter, transferable, emit,
) -> tuple[MallBootstrapLoan, MallBootstrapStep, dict] | None:
    """Feed the verified cell or reopen one exhausted prerequisite of an unstarted final step."""
    spec = LINE_RECIPES[step.recipe]
    amounts = dict(zip(spec["ingredients"], spec["amounts"], strict=True))
    snapshot = _scoped_loan_inventory(
        client, surface, force, loan, counter, [*amounts, loan.target_item], recheck_on_progress=emit,
    )
    if snapshot["status"] != "item_ingredient_shortage" or snapshot["crafting"]:
        return None
    counter = snapshot["products_finished"]
    crafts_done = counter - loan.step_baseline_finished
    remaining = loan.step_required_crafts - crafts_done
    if remaining <= 0:
        return None
    items = snapshot["items"]
    stock = {**transferable, **{item: row["transferable"] for item, row in items.items()}}
    allocatable, protected = _loan_stock_scopes(client, surface, force, loan, stock)
    cell = replace(_loan_cell_identity(loan), machine_unit=snapshot["machine_unit"],
                   requester_unit=snapshot["requester_unit"], provider_unit=snapshot.get("provider_unit"))
    short = {}
    moved_total = 0
    for item, amount in amounts.items():
        row = items[item]
        local = row["requester"] + row["assembler_input"] + row["feeding"]
        per_craft = math.ceil(amount)
        if local >= per_craft:
            continue
        incoming, reachable = row.get("incoming"), row.get("reachable")
        owned = allocatable.get(item, 0)
        floor = protected.get(item, 0)
        pending = stock[item] - owned - floor
        sourceable = max(0, min(owned, row["source_free"] - floor - pending))
        ownership_ok = _loan_request_ownership_ok(row, cell.group)
        if not ownership_ok:
            reason = "request_ownership_unverified"
        elif incoming is None:
            reason = "incoming_unknown"
        elif local + incoming >= per_craft:
            continue  # Allow an assigned delivery to reach the same recipe.
        elif sourceable > 0:
            try:
                moved = live_base.deliver_loan_input(
                    client, surface, force, cell, counter, item, per_craft, sourceable, floor,
                    **_sibling_delivery_kwargs(row),
                )
            except (OSError, RuntimeError, ValueError):
                moved = None
            if moved:
                moved_total += moved
                emit(f"  LOAN INPUT DELIVERED: {moved} {item} to {loan.target_item} requester "
                     f"at {loan.requester_position} ({crafts_done}/{loan.step_required_crafts} crafts)")
                continue
            reason = "transfer_receipt_unverified" if moved is None else "transfer_unfulfilled"
        elif owned > 0:
            reason = "source_unreachable_committed_or_unknown"
        elif row["transferable"] > 0:
            reason = "foreign_reserved"
        elif incoming or local:
            reason = "partial_cell_wip"
        elif row["aggregate"] or reachable:
            reason = "stock_outside_owner_scope"
        elif reachable == 0:
            reason = "verified_exhaustion"
        else:
            reason = "reachability_unknown"
        short[item] = {**row, "local": local, "allocatable": owned, "protected": protected.get(item, 0),
                       "net": row["aggregate"], "locked": row["aggregate"] - row["transferable"],
                       "sourceable": sourceable if ownership_ok and incoming is not None else 0,
                       "next_craft_quantity": per_craft,
                       "missing_next_craft": per_craft - local - (incoming or 0), "reason": reason}
        if _reclaim_blocked_loan_input(
            client, surface, force, cell, counter, loan.target_item, item, short[item], emit,
        ):
            moved_total += 1
            del short[item]

    if moved_total or not short:
        return None
    exhausted = [item for item, row in short.items() if row["reason"] == "verified_exhaustion"]
    credits = dict(loan.completed_step_targets)
    gate = snapshot.get("gate")
    can_retarget = (
        crafts_done == 0 and step.recipe == loan.target_item and gate is not None
        and snapshot.get("circuit_enabled") is False
    )
    if can_retarget:
        for item in exhausted:
            if item not in credits:
                continue
            needed = math.ceil(amounts[item] * remaining)
            # Price the feeder on real transferable inputs. A completed-step credit is
            # an obligation of the current loan, so it cannot fund this new recipe.
            feeder = next_bootstrap_step(item, needed, allocatable, stock)
            if (
                feeder is None or bootstrap_external_shortages(item, needed, allocatable, stock)
                or any(other.machine_position != loan.machine_position
                       and {other.target_item, other.step_recipe} & {item, feeder.recipe}
                       for other in active_bootstrap_loans(client, surface, force))
            ):
                continue
            updated = replace(
                loan, observed_group=loan.live_group,
                completed_step_targets=tuple((name, count) for name, count in loan.completed_step_targets
                                             if name != item),
            )
            guard = mall_configuration_guard(
                cell.machine_unit, cell.recipe, gate, False, cell.requester, cell.requester_unit, snapshot["groups"],
            )
            guard["loan_retarget"] = {"products_finished": counter, "exhausted_item": item}
            emit(f"  MALL BOOTSTRAP LOAN REPLENISH: verified exhaustion of {item} for {loan.target_item}; "
                 f"reopening {feeder.recipe} through stock {feeder.target_count}")
            return updated, feeder, guard

    facts = {
        "tick": snapshot["tick"], "machine_unit": cell.machine_unit, "requester_unit": cell.requester_unit,
        "network_id": snapshot.get("network_id"), "crafts_done": crafts_done, "remaining_crafts": remaining,
        "inputs": short,
        "blocked_inputs": {item: row["missing_next_craft"] for item, row in short.items()},
    }
    if exhausted:
        item = exhausted[0]
        raise _loan_stock_blocker(
            loan, surface, force, "rotating_mall_prerequisite_wait",
            f"verified exhaustion of {item}; current batch needs a feeder",
            prerequisite=item, required=math.ceil(amounts[item] * remaining), **facts,
        )
    raise _loan_stock_blocker(
        loan, surface, force, "mall_loan_input_unavailable",
        "requester cannot satisfy the next craft (" +
        ", ".join(_loan_input_wait_text(item, row) for item, row in short.items()) + ")", **facts,
    )


def _reconcile_finished_loan(client, surface, force, loan, counter, transferable, emit):
    """Verify owned output or a release-only handoff for a shared construction batch."""
    snapshot = _scoped_loan_inventory(
        client, surface, force, loan, counter, [loan.target_item], recheck_on_progress=emit,
    )
    counter = snapshot["products_finished"]
    item = loan.target_item
    output = snapshot["items"][item]
    stock = {**transferable, item: output["transferable"]}
    allocatable, protected = _loan_stock_scopes(client, surface, force, loan, stock)
    entitled = allocatable.get(item, 0)
    if entitled >= loan.target_count:
        return entitled, counter, None
    floor = protected.get(item, 0)
    output = {**output, "allocatable": entitled, "protected": floor}
    facts = {
        "tick": snapshot["tick"], "machine_unit": snapshot["machine_unit"],
        "requester_unit": snapshot["requester_unit"], "crafts_done": counter - loan.step_baseline_finished,
        "required": loan.target_count, "output": output,
    }
    ledger = _MATERIAL_RESERVATION_LEDGER
    if (
        ledger is not None and floor > 0 and item in BULK_CONSTRUCTION_ITEMS
        and loan.original_recipe != item and not ledger.dependency_budget.get(item)
        and snapshot["status"] == "disabled_by_control_behavior" and not snapshot["crafting"]
        and output["assembler_output"] == output["output_hand"] == 0
    ):
        # The tag has no recipient IDs. Confirm the full named obligations for
        # this item fit in physical stock before freeing its producer. The
        # existing stock partition already took the ghost bill out once.
        owner = _material_project_id(item)
        obligations = {
            project_id: project.required[item]
            for project_id, project in ledger.projects.items()
            if item in project.required and ledger.project_is_active(project_id)
        }
        ghost_commitment = output["transferable"] - entitled - floor
        scoped_stock = max(0, min(output["transferable"], output["source_free"],
                                  output.get("reachable", 0)) - ghost_commitment)
        if (
            floor == sum(count for project_id, count in obligations.items() if project_id != owner)
            and scoped_stock >= max(loan.target_count, sum(obligations.values()))
        ):
            return entitled, counter, {
                **facts,
                "scoped_stock": scoped_stock,
                "protected_projects": {key: count for key, count in obligations.items() if key != owner},
            }
    pending = output["assembler_output"] + output["output_hand"] + output["provider"]
    raise _loan_stock_blocker(
        loan, surface, force,
        "mall_loan_output_wait" if pending else "mall_loan_output_unreconciled",
        "completed output is still in the cell or its provider" if pending else
        "completed output lacks an owned stock, transit, consumption or placement receipt",
        **facts,
    )


def _loan_yield_verified(client, surface, force, loan, waiter):
    """Yield a live cell only when an unstarted step is proven unable to use its input."""
    if not _session_lever("loan_input_recovery") or not hasattr(client, "command"):
        return True
    if (
        loan.releasing or loan.completed_step_targets or loan.step_recipe != loan.current_recipe
        or loan.step_baseline_finished is None
    ):
        return False
    ingredients = LINE_RECIPES.get(loan.current_recipe, {}).get("ingredients", ())
    try:
        snapshot = _scoped_loan_inventory(
            client, surface, force, loan, loan.step_baseline_finished, ingredients,
        )
        if snapshot["status"] != "item_ingredient_shortage" or snapshot["crafting"]:
            return False
        for item, row in snapshot["items"].items():
            if not row["exclusive_request"] or any(row.get(key) != 0 for key in (
                "aggregate", "reachable", "incoming", "requester", "assembler_input", "feeding",
            )):
                continue
            if item == waiter or _missing_chemical_ladder_predecessor(client, surface, force, item) == waiter:
                return True
    except (ProductionPrerequisiteDeferred, OSError, RuntimeError, ValueError):
        return False
    return False


def _mall_promotion_host_surplus(
    client: RconClient, surface: str, force: str, loan,
    *, bridge: GameBridge | None = None,
) -> tuple[int, int]:
    """The host recipe's live machine count and its protected baseline quota.

    Shared by every loan-promotion decision (core producers and, lever-gated,
    the re-borrowed kit items): a promotion converts the borrowed cell, so the
    host recipe must keep its BASELINE_MACHINES quota afterwards. The scoped
    recovery arm requires an observed donor count for this comparison.
    """
    return _host_recipe_surplus(client, surface, force, loan.original_recipe, bridge=bridge)


def _host_recipe_surplus(
    client: RconClient, surface: str, force: str, original_recipe: str,
    *, bridge: GameBridge | None = None,
) -> tuple[int, int]:
    """``_mall_promotion_host_surplus`` for a host recipe before any loan is proposed."""
    dedicated = _dedicated_mall_exclusions(bridge, surface, force)
    scoped = _session_lever("loan_input_recovery")
    # A failed survey cannot establish a spare producer beside a science row.
    unknown_count = 0 if scoped or dedicated else 99
    host_count = unknown_count
    if hasattr(client, "command"):
        try:
            host_line = live_base.find_line(
                client, surface, force, original_recipe,
                LINE_RECIPES.get(original_recipe, {}).get("machine", "assembling-machine-1"),
                **({"include_ghosts": False} if scoped or dedicated else {}),
            )
            if host_line is None:
                host_count = 0
            elif scoped or dedicated:
                excluded = set(dedicated)
                if scoped:
                    excluded.update(tuple(other.machine_position) for other in active_bootstrap_loans(client, surface, force))
                host_count = sum(tuple(p) not in excluded for p in host_line.machine_positions)
            else:
                host_count = host_line.machine_count
        except Exception:
            host_count = unknown_count
    baseline_needed = BASELINE_MACHINES.get(original_recipe, 0)
    if (
        original_recipe == "copper-cable"
        and _copper_cable_consumers_active(client, surface, force)
    ):
        baseline_needed = max(baseline_needed, 2)
    return host_count, baseline_needed


def _pipe_donor_protected_minimum(original_recipe: str, baseline_needed: int) -> int:
    """Standing machines a permanent-pipe donor keeps: its baseline quota, or one non-vacatable cell."""
    return max(baseline_needed, 1 if original_recipe in _NON_VACATABLE_STANDING_CELLS else 0)


def _pipe_conversion_donors(
    client: RconClient, surface: str, force: str,
    *, bridge: GameBridge | None = None,
) -> frozenset[str]:
    """Donor recipes the permanent-pipe conversion may borrow.

    Lever ``quota_aware_loan_borrow`` keeps borrow selection in parity with the
    fulfilled-loan quota guard in ``_advance_bootstrap_loan``: a donor at or
    below its protected standing minimum is restored the moment it is chosen,
    so the same read-only borrow repeated every pass (w3-24 s206152: 38
    decisions chose and restored the sole transport-belt cell while the pipe
    rung never got a producer; w3-24 full_scale s206152). Lever off: every permanent donor, unchanged.
    """
    if not _quota_aware_loan_borrow_enabled():
        return _PIPE_PERMANENT_DONORS
    convertible = set()
    for recipe in sorted(_PIPE_PERMANENT_DONORS):
        if _pipe_donor_protected_minimum(recipe, BASELINE_MACHINES.get(recipe, 0)) == 0 and recipe != "copper-cable":
            convertible.add(recipe)  # The guard never restores it; no survey needed.
            continue
        host_count, baseline_needed = _host_recipe_surplus(
            client, surface, force, recipe, bridge=bridge,
        )
        protected_min = _pipe_donor_protected_minimum(recipe, baseline_needed)
        if protected_min == 0 or host_count > protected_min:  # The guard's exact complement.
            convertible.add(recipe)
    return frozenset(convertible)


def _raw_inputs_exhausting_loan(loan: MallBootstrapLoan, error: ProductionPrerequisiteDeferred) -> list[str]:
    """Raw inputs that leave a borrowed cell's unstarted step with nothing to craft.

    Lever ``exhausted_loan_restore``. A raw resource has no catalog recipe, so
    no mall cell or feeder can make it; when the readback verifies it is absent
    (nothing reachable or incoming) and the step has made nothing, holding the
    donor cell only blocks other loans (w3-24 c6_green_labs s206152: a boiler
    loan held a cable cell for 105 decisions on ``stone: verified_exhaustion``).
    """
    if not _exhausted_loan_restore_enabled() or loan.proposed:
        return []
    details = error.details or {}
    inputs = details.get("inputs") or {}
    if (error.code not in {"mall_loan_input_unavailable", "rotating_mall_prerequisite_wait"}
            or details.get("crafts_done") != 0 or details.get("group") != loan.live_group or not inputs):
        return []
    if any(item in LINE_RECIPES or row.get("reason") != "verified_exhaustion"
           or row.get("reachable") or row.get("incoming") for item, row in inputs.items()):
        return []
    return sorted(inputs)


def _absent_raw_loan_inputs(
    client: RconClient, surface: str, force: str, target_item: str, target_count: int,
) -> dict[str, int]:
    """Raw inputs a fresh borrow for ``target_item`` would need that the network holds none of.

    The external-shortage switch treats an uncatalogued raw item as produced
    (``_production_started`` has no line to check), so a cell was borrowed for
    stone-furnace while no stone ever reached the network.
    """
    actual, usable = _bootstrap_loan_stock(client, surface, force, target_item)
    return {
        shortage.item: shortage.count
        for shortage in bootstrap_external_shortages(target_item, target_count, usable, actual)
        if shortage.item not in LINE_RECIPES and int(actual.get(shortage.item, 0)) <= 0
    }


def _submit_bootstrap_loan(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    loan: MallBootstrapLoan, emit: Callable[[str], None], *,
    preempt_for: str | None = None, reference_point: Point | None = None,
    release_when_met: bool = False,
) -> str:
    try:
        return _advance_bootstrap_loan(
            client, bridge, surface, force, loan, emit, preempt_for=preempt_for,
            reference_point=reference_point, release_when_met=release_when_met,
        )
    except ProductionPrerequisiteDeferred as error:
        exhausted_raw = _raw_inputs_exhausting_loan(loan, error)
        if exhausted_raw:
            _restore_bootstrap_loan(
                client, bridge, surface, force, loan, emit, reference_point=reference_point,
                reason=(f"{loan.target_item} step {loan.current_recipe} has made nothing and needs raw "
                        f"{', '.join(exhausted_raw)} the network verifiably lacks"),
            )
            error.details["donor_restored"] = True
            error.details["raw_inputs_exhausted"] = exhausted_raw
            raise
        native = (error.details.get("inputs") or {}).get(loan.original_recipe, {})
        legacy_locked = (not _session_lever("loan_input_recovery") and native.get("sourceable") == 0
                         and native.get("reason") == "stock_outside_owner_scope")
        if (error.code not in {"mall_loan_input_unavailable", "rotating_mall_prerequisite_wait"}
                or loan.proposed or loan.current_recipe in {"", loan.original_recipe}
                or error.details.get("group") != loan.live_group
                or not native or native.get("reachable") != 0 or native.get("incoming") != 0
                or (not legacy_locked and native.get("reason") not in {None, "verified_exhaustion"})):
            raise
        _restore_bootstrap_loan(
            client, bridge, surface, force, loan, emit, reference_point=reference_point,
            reason=f"{loan.target_item} is blocked on its donor's {loan.original_recipe}",
        )
        error.details["donor_restored"] = True
        raise


def _advance_bootstrap_loan(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    loan: MallBootstrapLoan, emit: Callable[[str], None], *,
    preempt_for: str | None, reference_point: Point | None, release_when_met: bool,
) -> str:
    """Advance, finish, promote or restore one loan.

    ``release_when_met`` hands the cell back as soon as the loan's required
    count is stocked, skipping spare production: nothing else asks for more.
    """
    global _BOOTSTRAP_LOAN_PROGRESS_REVISION, _BOOTSTRAP_LOAN_CONFIGURATION_REVISION
    gate_retries = _loan_gate_retry_store(bridge, surface, force)
    if loan.releasing:
        _restore_bootstrap_loan(client, bridge, surface, force, loan, emit,
                                reason="finish pending WIP recovery", reference_point=reference_point)
        return f"released {loan.target_item} cell after WIP recovery"
    if loan.donor_receipt:
        # A tag alone cannot carry the borrowed machine's condition onto a replacement.
        _captured_donor_gate(bridge, surface, force, loan)
    # A managed persistent source points at a provider chest, not at an
    # immutable machine. Once that cell is borrowed for another recipe the
    # pointer is stale; leaving it cached makes later pole/assembler loans
    # believe iron-stick (or inserter) production still exists.
    if loan.original_recipe != loan.target_item:
        MANAGED_INTERMEDIATE_SOURCES.pop(loan.original_recipe, None)
    live_loan_group = loan.live_group
    scoped_recovery = _session_lever("loan_input_recovery") and hasattr(client, "command")
    scoped_step = scoped_recovery and not loan.proposed and loan.step_recipe is not None and (
        loan.step_baseline_finished is not None and loan.step_required_crafts is not None
    )
    if scoped_step and loan.current_recipe != loan.step_recipe:
        raise _loan_stock_blocker(
            loan, surface, force, "mall_loan_scope_unverified", "the loan tag and assembler recipe disagree",
            current_recipe=loan.current_recipe,
        )
    actual, usable = ({}, {}) if scoped_step else _bootstrap_loan_stock(
        client, surface, force, loan.target_item,
    )
    # Finished goods locked in requester/buffer WIP are already consumed, not
    # stock. Complete the loan's own target against spendable transferable
    # units so a drained batch keeps producing spares on its cell instead of
    # restoring and re-borrowing every pass (2026-09-03 belt churn: 150
    # available hit the 147 spare ceiling while transferable sat at 138, and
    # the 12-pass guard tripped on the reconfigure cycle). Prerequisite
    # ingredients retain their existing planning stock and use craft or
    # transferable evidence to complete a persisted step.
    # Dry harnesses without RCON keep legacy behavior.
    spendable: dict[str, int] | None = None
    if hasattr(client, "command"):
        try:
            spendable = live_base.transferable_items(client, surface, force)
        except Exception:
            spendable = None
    try:
        products_finished = (
            _bootstrap_loan_products_finished(client, surface, loan)
            if loan.step_recipe is not None else None
        )
    except (OSError, RuntimeError, ValueError):
        if not scoped_step:
            raise
        products_finished = None
    if scoped_step:
        if spendable is None or products_finished is None or products_finished < loan.step_baseline_finished:
            raise _loan_stock_blocker(
                loan, surface, force, "mall_loan_scope_unverified", "transferable stock or craft baseline could not be verified",
                counter=products_finished, baseline=loan.step_baseline_finished,
            )
        actual = dict(spendable)
        usable, _ = _loan_stock_scopes(client, surface, force, loan, spendable)
        if (
            loan.step_recipe == loan.target_item
            and products_finished - loan.step_baseline_finished >= loan.step_required_crafts
        ):
            entitled, products_finished, handoff = _reconcile_finished_loan(
                client, surface, force, loan, products_finished, spendable, emit,
            )
            if handoff is not None:
                reason = "reachable stock covers the completed batch and its protected construction quantities"
                _restore_bootstrap_loan(client, bridge, surface, force, loan, emit,
                                        reason=reason, reference_point=reference_point)
                if release_when_met:
                    return f"released {loan.target_item} loan with stock held for construction"
                raise _loan_stock_blocker(
                    loan, surface, force, "mall_loan_yielded_to_reserved_stock",
                    f"donor restored with {handoff['scoped_stock']} reachable items covering construction",
                    donor_restored=True, **handoff,
                )
            usable[loan.target_item] = entitled
    if spendable is not None:
        # A missing key means zero spendable units: transferable reports omit
        # empty entries, while the available-based count may hold WIP.
        actual = {
            **actual,
            loan.target_item: int((usable if scoped_step else spendable).get(loan.target_item, 0)),
        }
    target_spendable: int | None = (
        int(actual.get(loan.target_item, 0))
        if spendable is not None else None
    )
    if (release_when_met and loan.original_recipe == loan.target_item
            and target_spendable is not None and target_spendable >= loan.target_count):
        _restore_bootstrap_loan(client, bridge, surface, force, loan, emit,
                                reason="finite bill stocked", reference_point=reference_point)
        return f"released finite {loan.target_item} cell"
    loan, minimum_fulfilled, completed_prerequisite, planning_target, step = _bootstrap_loan_step_decision(
        loan, actual, usable, products_finished,
        spendable=(usable if scoped_step else spendable or {}) if hasattr(client, "command") else None,
    )
    if (
        loan.target_item == "advanced-circuit"
        and minimum_fulfilled
        and _session_lever("ac_loan_unlocks_slots")
    ):
        # Lever A action line (runner log: grep "AC BOOTSTRAP SEED DELIVERED").
        emit(
            "  AC BOOTSTRAP SEED DELIVERED: the finite advanced-circuit loan "
            "crafted and delivered its bill; the bootstrap mall slot cap is "
            "lifted for the rest of the run (ops_ac_loan_unlocks_slots)"
        )
    if completed_prerequisite:
        persisted = _bootstrap_loan_persisted_step(loan, actual)
        assert persisted is not None
        crafts_done = (
            products_finished - loan.step_baseline_finished
            if products_finished is not None and loan.step_baseline_finished is not None
            else 0
        )
        emit(
            f"  MALL BOOTSTRAP PREREQUISITE FULFILLED: {persisted.recipe} "
            f"target {persisted.target_count} reached ({crafts_done} crafted); "
            "advancing the durable loan"
        )
    if step is not None and products_finished is None:
        products_finished = _bootstrap_loan_products_finished(
            client, surface, loan,
        )
    if preempt_for is None and minimum_fulfilled:
        # Construction pressure is itself a handoff event; do not wait for
        # a competing batch to reach the allocator before releasing extras.
        preempt_for = next(
            iter(sorted(_BLOCKING_MALL_ITEMS - {loan.target_item})), None,
        )
    binding_bill_met = bool(
        loan.target_item in _BLOCKING_MALL_ITEMS
        and int(actual.get(loan.target_item, 0)) >= loan.target_count
    )
    preempted = binding_bill_met or (release_when_met and minimum_fulfilled) or bool(
        preempt_for is not None
        and preempt_for != loan.target_item
        and minimum_fulfilled
        and not _binding_loan_shields_preempt(
            client, surface, force, loan, preempt_for,
        )
    )
    if preempted:
        emit(
            f"  MALL BOOTSTRAP LOAN PREEMPT: {loan.target_item} fulfilled its "
            f"required {loan.target_count}; releasing spare production through "
            f"{loan.production_target} for {preempt_for or ('no further demand' if release_when_met else 'construction handoff')}"
        )
        step = None
    starting_spare_phase = bool(
        step is not None
        and minimum_fulfilled
        and loan.production_target > loan.target_count
        and loan.step_recipe == step.recipe
        and loan.step_required_crafts == loan.step_minimum_crafts
    )
    crafts_done = (
        products_finished - loan.step_baseline_finished
        if products_finished is not None and loan.step_baseline_finished is not None
        else 0
    )
    # Releasing at 1x crafts while a live consumer slightly dips stock caused
    # restore/re-borrow churn (2026-09-03). Conversely, never releasing while a
    # live standing consumer drains 100% of output pinned an AC loan at 148/12
    # crafts with 0/12 spendable stock for 962s until STALLED (s94924). Reaching
    # >= 2x required crafts (and at least +2 beyond required) physically proves
    # output left the machine into active network consumers.
    consumer_drained = bool(
        loan.step_required_crafts is not None
        and crafts_done >= max(loan.step_required_crafts * 2, loan.step_required_crafts + 2)
    )
    if (
        step is not None
        and not starting_spare_phase
        and step.recipe == loan.target_item
        and loan.step_recipe == step.recipe
        and loan.step_baseline_finished is not None
        and loan.step_required_crafts is not None
        and products_finished is not None
        and crafts_done >= loan.step_required_crafts
        and (
            target_spendable is None
            or target_spendable >= loan.target_count
            or consumer_drained
        )
    ):
        # Construction bots or live downstream consumers may draw the finite
        # batch as quickly as it is made. The monotonic craft count is durable
        # fulfillment evidence even when idle stock cannot accumulate.
        drain_note = (
            "live consumer drained the batch"
            if consumer_drained and target_spendable is not None and target_spendable < loan.target_count
            else "construction may already have consumed them"
        )
        emit(
            f"  MALL BOOTSTRAP LOAN FULFILLED: {loan.target_item} produced "
            f"{crafts_done} craft(s); {drain_note}"
        )
        step = None
    if (
        step is not None
        and step.recipe == loan.target_item == loan.step_recipe
        and loan.completed_step_targets
        and loan.step_baseline_finished is not None
        and loan.step_required_crafts is not None
        and products_finished is not None
        and products_finished - loan.step_baseline_finished
        >= loan.step_required_crafts
    ):
        # Renewing a finished final batch: its crafts spent the credit, so
        # plan the next batch on the stock that is actually left.
        spent = _bootstrap_loan_spend_credits(
            loan, products_finished - loan.step_baseline_finished,
        )
        if spent.completed_step_targets != loan.completed_step_targets:
            spent_actual, spent_usable = _bootstrap_loan_credited_stock(
                spent, actual, usable,
            )
            loan, step = spent, next_bootstrap_step(
                loan.target_item, planning_target, spent_usable, spent_actual,
            )
    retarget_guard = None
    if step is not None:
        if scoped_step and step.recipe == loan.step_recipe and not starting_spare_phase:
            status = _loan_machine_status(client, surface, loan.machine_position)
            if status is None:
                raise _loan_stock_blocker(
                    loan, surface, force, "mall_loan_scope_unverified", "assembler status could not be verified",
                    counter=products_finished,
                )
            if status == "item_ingredient_shortage":
                replenishment = _reconcile_starved_loan(
                    client, surface, force, loan, step, products_finished, spendable, emit,
                )
                if replenishment is not None:
                    loan, step, retarget_guard = replenishment
        predecessor = _missing_chemical_ladder_predecessor(
            client, surface, force, step.recipe,
        )
        if (
            predecessor is None
            and loan.proposed
            and step.recipe != loan.target_item
            and _funded_direct_ladder_batch_enabled()
        ):
            predecessor = _strict_unfunded_ladder_ingredient(
                client, surface, force, loan.target_item, planning_target,
            )
        if scoped_step and predecessor is not None:
            if step.recipe == loan.current_recipe:
                # Its already-admitted request can still make useful output.
                predecessor = None
            else:
                raise _loan_stock_blocker(
                    loan, surface, force, "chemical_capability_handoff",
                    f"changing to {step.recipe} requires the {predecessor} rung", rung=predecessor,
                )
        if predecessor is not None:
            _restore_bootstrap_loan(
                client, bridge, surface, force, loan, emit,
                reference_point=reference_point,
                reason=(
                    f"chemical handoff from {step.recipe} to missing "
                    f"{predecessor}"
                ),
            )
            # Cycle 11 refused a stocked refinery cell while its nearest
            # telemetry was passes stale: name the refusal-time missing
            # ingredient, requester contents, free pool capacity, and
            # active loan state adjacently so the next identical verdict
            # needs no archaeology. Emit-only; planning is unchanged.
            _emit_loan_cell_telemetry(
                client, surface, force, loan, step, actual,
                products_finished, emit, reference_point=reference_point,
            )
            emit(
                f"  CHEMICAL LADDER HANDOFF: restored {loan.original_recipe} "
                f"before establishing {predecessor}; {step.recipe} is not "
                "admitted on zero upstream production"
            )
            # Restoring the borrowed assembler is a live configuration
            # transition. Re-survey it on the next controller pass before
            # borrowing the same cell for the predecessor; otherwise the
            # still-observable old loan recursively services itself.
            raise ProductionPrerequisiteDeferred(
                f"chemical ladder handoff restored {step.recipe} before "
                f"establishing {predecessor}; retrying after re-observation",
                code="chemical_capability_handoff",
                state="supply_wait",
                details={"target": step.recipe, "rung": predecessor},
            )
    if step is None:
        packing = (
            {"chest_gate_target": packed_quad_chest_cap(loan.target_item)}
            if _session_lever("quad_mall_packing") and packed_quad_partner(
                client, surface, loan.machine_position, reference_point or (3.0, -1.0),
            ) else {}
        )
        if loan.target_item in CORE_MALL_PRODUCERS:
            # A core producer is allowed to reclaim a completed temporary
            # batch, BUT ONLY IF the host recipe has surplus capacity above
            # its BASELINE_MACHINES quota (e.g. 2 for copper-cable, 2 for
            # iron-gear-wheel). Sacrificing a baseline machine permanently
            # starves downstream lines.
            host_count, baseline_needed = _mall_promotion_host_surplus(
                client, surface, force, loan, bridge=bridge,
            )
            promotion_target = max(
                1,
                loan.production_target,
                int(actual.get(loan.target_item, 0)) + 1,
            )
            ladder_blocks_promotion = (
                host_count > baseline_needed
                and _funded_direct_ladder_blocks_promotion(
                    client, surface, force, loan.target_item, promotion_target,
                )
            )
            if host_count > baseline_needed and not ladder_blocks_promotion:
                _require_loan_outlet(client, surface, force, loan, loan.target_item, "promotion")
                plan = promote_bootstrap_loan_plan(
                    loan,
                    stock_target=_canonical_mall_provider_limit(
                        surface, force, loan.target_item, promotion_target,
                    ),
                    clear_original_groups=True,
                    **packing,
                )
                plan["surface"], plan["force"] = surface, force
                _prune_stale_loan_side_groups(client, surface, plan, loan.target_item, loan.side)
                _submit(
                    client, bridge, surface, plan,
                    f"promote_bootstrap_loan_{loan.target_item}", emit,
                )
                _BOOTSTRAP_LOAN_CONFIGURATION_REVISION += 1
                _MALL_REFRESH_SIGNATURES.clear()
                _BOOTSTRAP_SHARED_PROVIDER_ITEMS.discard(loan.target_item)
                emit(
                    f"  CORE MALL PERMANENT: converted the borrowed "
                    f"{loan.original_recipe} demand slot at {loan.machine_position} "
                    f"into {loan.target_item}; reused its existing assembler "
                    "without funding another compact cell"
                )
                return (
                    f"converted borrowed {loan.original_recipe} producer into the "
                    f"permanent {loan.target_item} mall"
                )
            _restore_bootstrap_loan(
                client, bridge, surface, force, loan, emit,
                reference_point=reference_point,
                reason=(
                    f"{loan.target_item} fulfilled its finite {loan.target_count}; "
                    f"restoring {loan.original_recipe} while chemical ladder capability is unstarted"
                    if ladder_blocks_promotion else
                    f"{loan.target_item} fulfilled its required {loan.target_count}; "
                    f"preserving {loan.original_recipe} baseline machine quota "
                    f"({host_count}/{baseline_needed})"
                ),
            )
            return (
                f"restored borrowed {loan.original_recipe} producer after finite completion"
                if ladder_blocks_promotion else
                f"restored borrowed {loan.original_recipe} producer to protect its "
                f"baseline quota"
            )
        if (
            loan.target_item == "pipe"
            and loan.original_recipe in _PIPE_PERMANENT_DONORS
            and not _pipe_is_temporary_batch(client, surface, force)
        ):
            host_count, baseline_needed = _mall_promotion_host_surplus(
                client, surface, force, loan, bridge=bridge,
            )
            protected_min = _pipe_donor_protected_minimum(loan.original_recipe, baseline_needed)
            if protected_min > 0 and host_count <= protected_min:
                _restore_bootstrap_loan(
                    client, bridge, surface, force, loan, emit,
                    reference_point=reference_point,
                    reason=(
                        f"pipe fulfilled its required {loan.target_count}; "
                        f"preserving {loan.original_recipe} standing producer "
                        f"({host_count}/{protected_min})"
                    ),
                )
                if scoped_recovery:
                    raise _loan_stock_blocker(
                        loan, surface, force, "pipe_durable_supply_unavailable",
                        f"pipe stock meets the finite bill but its donor must remain a standing {loan.original_recipe} producer",
                        stock=target_spendable, required=loan.target_count,
                        donor=loan.original_recipe, donor_count=host_count, protected_minimum=protected_min,
                    )
                return (
                    f"restored borrowed {loan.original_recipe} producer to protect "
                    "its standing quota"
                )
            _require_loan_outlet(client, surface, force, loan, loan.target_item, "promotion")
            plan = promote_bootstrap_loan_plan(
                loan,
                stock_target=_canonical_mall_provider_limit(
                    surface, force, loan.target_item,
                    loan.production_target,
                ),
                **packing,
            )
            plan["surface"], plan["force"] = surface, force
            _prune_stale_loan_side_groups(client, surface, plan, loan.target_item, loan.side)
            capture = nullcontext()
            if _session_lever("reconcile_superseded_pipe_claim"):
                from orchestrator.mall_construction import guard_pipe_promotion
                ledger = _MATERIAL_RESERVATION_LEDGER
                invocations = getattr(bridge, "operation_invocations", None)
                if ledger is not None and invocations is not None and ledger.episode_id == invocations.episode_id:
                    allocation = (_loan_cell_origin(loan), loan.side)
                    donors = [
                        project for project in ledger.projects.values()
                        if project.target_item == loan.original_recipe and ledger.project_is_active(project.project_id)
                        and project.compact_cell is not None and project.compact_cell.dispatch_started
                        and project.compact_cell.allocation == allocation
                    ]
                    if len(donors) == 1:
                        identity = guard_pipe_promotion(client, invocations, surface, force, donors[0], loan, plan)
                        if identity is not None:
                            capture = invocations.capture_pipe_transfer(bridge, plan, identity)
            with capture:
                _submit(
                    client, bridge, surface, plan,
                    "promote_bootstrap_loan_pipe", emit,
                )
            _BOOTSTRAP_LOAN_CONFIGURATION_REVISION += 1
            _MALL_REFRESH_SIGNATURES.clear()
            _BOOTSTRAP_SHARED_PROVIDER_ITEMS.add("pipe")
            emit(
                "  PIPE MALL PERMANENT: plastic output released independent "
                "per-item cells; "
                f"converted the stocked {loan.original_recipe} demand slot at "
                f"{loan.machine_position} without funding another cell"
            )
            return (
                f"converted borrowed {loan.original_recipe} producer into the "
                "permanent pipe mall"
            )
        kit_borrows = _KIT_LOAN_BORROWS.get(loan.target_item, 0)
        kit_promotable = (
            _session_lever("kit_loan_promotion")
            and loan.target_item in _KIT_PROMOTION_ITEMS
            and kit_borrows >= _KIT_PROMOTION_THRESHOLD
        ) or (
            _session_lever("ac_kit_promotion")
            and loan.target_item == "advanced-circuit"
            and kit_borrows >= _AC_KIT_PROMOTION_THRESHOLD
        )
        if (
            kit_promotable
            # The live catalog installs every recipe a loan can produce; a
            # missing spec cannot build a promotion plan, so restore instead.
            and LINE_RECIPES.get(loan.target_item)
        ):
            # Lever C: the kit item proved recurring demand by returning for
            # its third loan; keeping the fulfilled cell as its standing
            # producer stops the borrow/restore churn while the host keeps
            # its baseline quota.  The guard is the same one the core-mall
            # promotion uses; failure means the ordinary restore below.
            host_count, baseline_needed = _mall_promotion_host_surplus(
                client, surface, force, loan, bridge=bridge,
            )
            promotion_target = max(
                1,
                loan.production_target,
                int(actual.get(loan.target_item, 0)) + 1,
            )
            if host_count > baseline_needed and not _funded_direct_ladder_blocks_promotion(
                client, surface, force, loan.target_item, promotion_target,
            ):
                _require_loan_outlet(client, surface, force, loan, loan.target_item, "promotion")
                plan = promote_bootstrap_loan_plan(
                    loan,
                    stock_target=_canonical_mall_provider_limit(
                        surface, force, loan.target_item, promotion_target,
                    ),
                    clear_original_groups=True,
                    **packing,
                )
                plan["surface"], plan["force"] = surface, force
                _prune_stale_loan_side_groups(client, surface, plan, loan.target_item, loan.side)
                _submit(
                    client, bridge, surface, plan,
                    f"promote_bootstrap_loan_{loan.target_item}", emit,
                )
                _BOOTSTRAP_LOAN_CONFIGURATION_REVISION += 1
                _MALL_REFRESH_SIGNATURES.clear()
                _BOOTSTRAP_SHARED_PROVIDER_ITEMS.discard(loan.target_item)
                lever, threshold = (
                    ("ops_ac_kit_promotion", _AC_KIT_PROMOTION_THRESHOLD)
                    if loan.target_item == "advanced-circuit" and _session_lever("ac_kit_promotion")
                    else ("ops_kit_loan_promotion", _KIT_PROMOTION_THRESHOLD)
                )
                emit(
                    f"  KIT LOAN PROMOTION ({lever}): "
                    f"{loan.target_item} returned for loan {kit_borrows} of "
                    f"{threshold}+; converted the borrowed "
                    f"{loan.original_recipe} demand slot at "
                    f"{loan.machine_position} into its standing producer; "
                    f"kept {loan.original_recipe} at {host_count}/"
                    f"{baseline_needed}"
                )
                return (
                    f"converted borrowed {loan.original_recipe} producer into "
                    f"the standing {loan.target_item} mall after "
                    f"{kit_borrows} loans"
                )
        _restore_bootstrap_loan(
            client, bridge, surface, force, loan, emit,
            reference_point=reference_point,
            reason=(
                f"{loan.target_item} required {loan.target_count}, "
                f"spare ceiling {loan.production_target}"
            ),
        )
        return (
            f"restored borrowed {loan.original_recipe} producer after "
            + ("spare production was preempted" if preempted else "seed completion")
        )

    if (loan.proposed and _session_lever("mall_displaced_input")
            and _session_lever("mall_outlet_clearance") and not _chemical_ladder_predecessors(loan.original_recipe)):
        from orchestrator.mall_displaced_input import first_step

        step = first_step(client, bridge, surface, force, loan, step, counter=products_finished,
                          reference=reference_point, usable=usable, transferable=spendable,
                          ledger=_MATERIAL_RESERVATION_LEDGER, stock_scopes=_cell_stock_scopes)
    # A prerequisite may produce a different item from the eventual borrowed batch.
    _require_loan_outlet(client, surface, force, loan, step.recipe, "step")
    # The machine gate freezes at whatever step target was live at configure
    # time, while the loan's ambition advances to the spare ceiling without
    # reconfiguring (2026-09-03 drill stall: gate stayed at the bill of 6
    # while the step grew to 8, so the machine disabled at 6 and the loan
    # died on gate_mismatch). A changed target alone does not prove drift;
    # below, observe a disabled, fed cell's gate before spending a refresh.
    if (
        loan.current_recipe != step.recipe
        or loan.step_recipe != step.recipe
        or loan.step_baseline_finished is None
        or loan.step_required_crafts is None
        or starting_spare_phase
        or completed_prerequisite
    ):
        if products_finished is None:
            raise StuckError(
                f"bootstrap loan target at {loan.machine_position} has no "
                "craft-progress counter",
                code="mall_loan_machine_missing", classification="bug",
                state="failed",
                details={
                    "target_item": loan.target_item,
                    "machine_position": list(loan.machine_position),
                },
            )
        donor_guard = None
        if (loan.proposed and _session_lever("mall_donor_gate") and loan.original_recipe != loan.target_item
                and loan.original_recipe not in _MALL_RECIPE_ANCHORS
                and (surface, force, loan.original_recipe) not in _MALL_STOCK_GATE_FLOORS):
            from orchestrator.mall_donor_gate import bind_donor

            try:
                loan, donor_guard = bind_donor(client, bridge, surface, force, loan, reference_point,
                                               _MALL_RECIPE_ANCHORS)
            except (OSError, ValueError, RuntimeError) as error:
                raise _loan_stock_blocker(loan, surface, force, "mall_donor_gate_unverified", str(error)) from error
        plan = bootstrap_loan_plan(
            loan, step, baseline_finished=products_finished,
            minimum_crafts=(
                0 if minimum_fulfilled
                else _bootstrap_loan_minimum_crafts(loan, step, actual)
            ),
            previous_group=(
                live_loan_group if live_loan_group != loan.group else None
            ),
        )
        plan["surface"], plan["force"] = surface, force
        _prune_stale_loan_side_groups(client, surface, plan, loan.original_recipe, loan.side)
        if donor_guard is not None:
            _require_loan_executor(client, surface, force, loan)
            actions = plan["phases"][0]["actions"]
            if actions[0]["entity"] == "requester-chest":
                actions[0], actions[1] = actions[1], actions[0]
            actions[0]["configuration_preconditions"] = donor_guard
        if retarget_guard is not None:
            _require_loan_executor(client, surface, force, loan)
            machine = plan["phases"][0]["actions"][0]
            machine["configuration_preconditions"] = retarget_guard
        if gate_retries is not None:
            gate_retries.start(gate_retry_identity(loan, step), products_finished, proposed=loan.proposed)
        try:
            _submit(client, bridge, surface, plan, f"bootstrap_loan_{loan.target_item}", emit)
        except StuckError as error:
            if (retarget_guard is None and donor_guard is None) or "configuration_precondition_failed" not in str(error):
                raise
            raise _loan_stock_blocker(
                loan, surface, force, "mall_loan_scope_unverified", "recipe or requester changed before feeder dispatch",
                counter=products_finished,
            ) from error
        loan = replace(loan, proposed=False)  # Configured: its tag now exists and restoration must release it.
        _BOOTSTRAP_LOAN_CONFIGURATION_REVISION += 1
        _MALL_REFRESH_SIGNATURES.clear()
        _BOOTSTRAP_LOAN_PROGRESS_REVISION += 1
        emit(
            f"  MALL BOOTSTRAP LOAN: borrowed {loan.original_recipe} at "
            f"{loan.machine_position} to make {step.recipe} through stock "
            f"{step.target_count}; requester now asks for "
            f"{max(1, math.ceil(step.crafts * (1 + _LOAN_REQUEST_HEADROOM_FRACTION)))} "
            f"craft(s) of ingredients "
            f"(step {step.crafts} + headroom); bill minimum is "
            f"{loan.target_count} {loan.target_item}"
        )
    else:
        emit(
            f"  MALL BOOTSTRAP LOAN WAIT: {step.recipe} at {loan.machine_position} "
            f"is making temporary stock through {step.target_count}"
        )
        _emit_loan_cell_telemetry(
            client, surface, force, loan, step, actual, products_finished,
            emit, reference_point=reference_point,
        )
        # Verified starvation uses the bounded requester transfer after the poll.
        # Provider staging cannot recover cargo owned by a different requester.
        if not scoped_step and not (
            products_finished is not None and hasattr(client, "command")
            and _loan_machine_status(client, surface, loan.machine_position) == "item_ingredient_shortage"
        ):
            _deliver_cell_ingredients(
                client, bridge, surface, force, step.recipe,
                loan.machine_position, emit,
                loan.requester_position,
            )
        try:
            before_tick = live_base.game_tick(client)
        except Exception:
            before_tick = None
        consume_wait(f"bootstrap_loan_{loan.target_item}")
        poll_seconds = _bootstrap_loan_poll_seconds()
        if poll_seconds > 0.0:
            time.sleep(poll_seconds)
        after = _bootstrap_loan_products_finished(client, surface, loan)
        try:
            after_tick = live_base.game_tick(client)
        except Exception:
            after_tick = None
        if not scoped_step and after == products_finished:
            _report_starved_loan(client, surface, force, loan, step, after, emit=emit)
        from orchestrator import stalled_loan_recovery

        fast_poll = poll_seconds <= 0.0 and is_fast_execution()
        if fast_poll and stalled_loan_recovery.is_enabled():
            # A no-wait call may begin and end on the same game tick. Only a
            # previous observation of the identical loan can establish elapsed time.
            before_tick = stalled_loan_recovery.tracker().previous_poll(
                stalled_loan_recovery.scope_key(client, surface, force), loan, step,
                products_finished, after, before_tick, after_tick,
            )
        if fast_poll and (not stalled_loan_recovery.is_enabled() or after != products_finished):
            if after is not None and products_finished is not None and after > products_finished:
                if stalled_loan_recovery.is_enabled():
                    stalled_loan_recovery.tracker().clear_loan(
                        stalled_loan_recovery.scope_key(client, surface, force), loan,
                    )
                _BOOTSTRAP_LOAN_PROGRESS_REVISION += 1
                emit(
                    f"  MALL BOOTSTRAP LOAN PROGRESS: {step.recipe} craft count "
                    f"advanced {products_finished} -> {after}"
                )
            return (
                f"borrowed {loan.original_recipe} cell is producing temporary "
                f"{step.recipe} for the {loan.target_item} seed"
            )
        refresh_key = gate_retry_identity(loan, step)
        retry_observation = gate_retries is not None and gate_retries.observe(
            refresh_key, products_finished, after, before_tick, after_tick,
            baseline=loan.step_baseline_finished)
        if after is not None and products_finished is not None and after > products_finished:
            if gate_retries is not None and not retry_observation:
                emit(f"  MALL BOOTSTRAP LOAN OBSERVATION WAIT: {step.recipe} "
                     "craft or clock evidence regressed behind the durable observation")
                return f"borrowed {loan.original_recipe} cell waits for {step.recipe} observation"
            if stalled_loan_recovery.is_enabled():
                stalled_loan_recovery.tracker().clear_loan(
                    stalled_loan_recovery.scope_key(client, surface, force), loan,
                )
            _BOOTSTRAP_LOAN_PROGRESS_REVISION += 1
            emit(
                f"  MALL BOOTSTRAP LOAN PROGRESS: {step.recipe} craft count "
                f"advanced {products_finished} -> {after}"
            )
        elif (status := _loan_machine_status(
            client, surface, loan.machine_position,
        )) is None:
            emit(f"  MALL BOOTSTRAP LOAN OBSERVATION WAIT: {step.recipe} status unknown")
            return f"borrowed {loan.original_recipe} cell waits for {step.recipe} observation"
        elif status == "disabled_by_control_behavior":
            # Re-read after the bounded poll. The machine may have reached its
            # gate during the sleep, and prerequisite steps gate their own
            # recipe rather than the loan's final target item.
            refreshed_actual, _ = _bootstrap_loan_stock(
                client, surface, force, loan.target_item,
            )
            available = refreshed_actual.get(step.recipe, 0)
            if available < step.target_count:
                # Status and stock are sampled seconds apart while bots drain
                # the batch, so a stale disabled reading must not end the run
                # on its own: re-read once, and only fail a still-disabled
                # machine that is still short.
                confirmed_status = _loan_machine_status(client, surface, loan.machine_position)
                if confirmed_status is None:
                    emit(f"  MALL BOOTSTRAP LOAN OBSERVATION WAIT: {step.recipe} status unknown")
                    return f"borrowed {loan.original_recipe} cell waits for {step.recipe} observation"
                if confirmed_status != "disabled_by_control_behavior":
                    emit(
                        f"  MALL BOOTSTRAP LOAN STATUS CHANGED: {step.recipe} at "
                        f"{loan.machine_position} is {confirmed_status}; "
                        f"waiting for crafts toward {step.target_count}"
                    )
                    return (
                        f"borrowed {loan.original_recipe} cell waits for "
                        f"{step.recipe} production for the {loan.target_item} seed"
                    )
                # A bill-frozen gate is configuration drift, not a bug: the
                # step target advanced but the machine still carries the old
                # threshold, so it sits disabled below what it should make.
                # Refresh the gate to the current step and continue; only a
                # step that ignores repeated refreshes is genuinely stuck
                # (2026-09-04: a drill loan's circuit step sat disabled at
                # 11/18 and ended the run).
                #
                # A disabled cell with no deliverable ingredients is starved,
                # not mis-gated: re-applying the same gate cannot help while
                # transfer_stock keeps moving 0 (2026-09-11: an AM2 loan's
                # e-circuit step burned all 3 refreshes with cable net 4,
                # requester 0, crafts 0/2). Wait for supply without consuming
                # refresh budget; only a fed cell that ignores refreshes is
                # genuinely stuck.
                evidence = _loan_input_evidence(client, surface, force, loan, step, after)
                # A source transfer is only a possible route, not delivery. A
                # delayed or unobservable cell must retain its obligation.
                if evidence.fed is not True:
                    emit(f"  MALL BOOTSTRAP LOAN SUPPLY WAIT: {step.recipe} "
                         f"local inputs {'short' if evidence.fed is False else 'unknown'}")
                    return (f"borrowed {loan.original_recipe} cell waits for "
                            f"{step.recipe} ingredients for the {loan.target_item} seed")
                if stalled_loan_recovery.is_enabled():
                    return _recover_disabled_stalled_loan(
                        client, bridge, surface, force, loan, step, emit,
                        actual=actual, available=available, after=after,
                        products_finished=products_finished, after_tick=after_tick,
                        minimum_fulfilled=minimum_fulfilled, live_loan_group=live_loan_group,
                        gate_retries=gate_retries, refresh_key=refresh_key,
                        retry_observation=retry_observation, reference_point=reference_point,
                    )
                gate = evidence.gate
                constant = gate.get("constant") if isinstance(gate, Mapping) else None
                mismatch = (evidence.recipe == step.recipe and isinstance(gate, Mapping)
                            and gate.get("signal") == step.recipe
                            and gate.get("comparator") == "<"
                            and type(constant) in (int, float)
                            and -(2 ** 31) <= constant < 2 ** 31
                            and constant == int(constant)
                            and constant != step.target_count)
                if not retry_observation or not mismatch:
                    readback = evidence.observed_gate or gate
                    emit(f"  MALL BOOTSTRAP LOAN OBSERVATION WAIT: {step.recipe} "
                         f"target={step.target_count} recipe={evidence.recipe} gate={readback} "
                         f"circuit_enabled={evidence.circuit_enabled} mismatch={mismatch} "
                         f"retry_observation={retry_observation} budget={gate_retries is not None} "
                         f"ticks={before_tick}->{after_tick} crafts={products_finished}->{after}")
                    return f"borrowed {loan.original_recipe} cell waits for {step.recipe} observation"
                attempts = gate_retries.charge(refresh_key, after_tick)
                if attempts is None:
                    return f"borrowed {loan.original_recipe} cell waits for {step.recipe} observation"
                if attempts == 0:
                    raise StuckError(
                        f"bootstrap loan step {step.recipe} is disabled below "
                        f"its stock target {step.target_count} after "
                        f"{_LOAN_GATE_REFRESH_LIMIT} gate refreshes",
                        code="mall_loan_gate_mismatch", classification="bug",
                        state="supply_wait",
                        details={
                            "target_item": loan.target_item,
                            "step_target_count": step.target_count,
                            "available_stock": available,
                            "machine_position": list(loan.machine_position),
                            "step_recipe": step.recipe,
                        },
                    )
                plan = bootstrap_loan_plan(
                    loan, step,
                    baseline_finished=(
                        after if after is not None
                        else (products_finished or 0)
                    ),
                    minimum_crafts=(
                        0 if minimum_fulfilled
                        else _bootstrap_loan_minimum_crafts(loan, step, actual)
                    ),
                    previous_group=(
                        live_loan_group
                        if live_loan_group != loan.group else None
                    ),
                )
                plan["surface"], plan["force"] = surface, force
                _prune_stale_loan_side_groups(client, surface, plan, loan.original_recipe, loan.side)
                _submit(
                    client, bridge, surface, plan,
                    f"bootstrap_loan_{loan.target_item}", emit,
                )
                _BOOTSTRAP_LOAN_CONFIGURATION_REVISION += 1
                _MALL_REFRESH_SIGNATURES.clear()
                _BOOTSTRAP_LOAN_PROGRESS_REVISION += 1
                emit(
                    f"  MALL BOOTSTRAP LOAN GATE REFRESH: {step.recipe} at "
                    f"{loan.machine_position} was disabled below "
                    f"{step.target_count} (attempt {attempts}); re-applied "
                    "the gate and continuing"
                )
                return (
                    f"borrowed {loan.original_recipe} cell is producing "
                    f"temporary {step.recipe} for the {loan.target_item} seed"
                )
    return (
        f"borrowed {loan.original_recipe} cell is producing temporary "
        f"{step.recipe} for the {loan.target_item} seed"
    )


def _recover_disabled_stalled_loan(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    loan: MallBootstrapLoan, step, emit: Callable[[str], None], *,
    actual: Mapping[str, int], available: int, after: int | None,
    products_finished: int | None, after_tick: int | None,
    minimum_fulfilled: bool, live_loan_group: str,
    gate_retries, refresh_key: str, retry_observation: bool,
    reference_point: Point | None,
) -> str:
    """Opt-in safe recovery for a fed, non-progressing, control-disabled borrowed cell."""
    global _BOOTSTRAP_LOAN_PROGRESS_REVISION, _BOOTSTRAP_LOAN_CONFIGURATION_REVISION
    from orchestrator import stalled_loan_recovery

    if not retry_observation or after is None or after_tick is None or gate_retries is None:
        emit(f"  MALL BOOTSTRAP LOAN OBSERVATION WAIT: {step.recipe} "
             f"target={step.target_count} retry_observation={retry_observation} "
             f"budget={gate_retries is not None} tick={after_tick} crafts={products_finished}->{after}")
        return f"borrowed {loan.original_recipe} cell waits for {step.recipe} observation"
    if (
        loan.step_baseline_finished is not None
        and loan.step_required_crafts is not None
        and after - loan.step_baseline_finished >= loan.step_required_crafts
    ):
        # Completed step belongs to the advancement/release path, never stall abort.
        return f"borrowed {loan.original_recipe} cell waits for {step.recipe} advancement"

    control = stalled_loan_recovery.observe_disabled_loan_control(client, surface, force, loan)
    # The control probe runs after the craft poll. Work may have resumed
    # between reads, invalidating both a gate rewrite and a forced restore.
    if (not control or control["tick"] < after_tick or control.get("products_finished") != after
            or after != products_finished):
        stalled_loan_recovery.tracker().clear_loan(stalled_loan_recovery.scope_key(client, surface, force), loan)
        return f"borrowed {loan.original_recipe} cell waits for {step.recipe} observation"
    owned_caps: dict[str, tuple[int, ...]] = {}
    for recipe_name in {step.recipe, loan.original_recipe}:
        caps = tuple(
            cap for cap in (_feedstock_chest_cap(recipe_name), packed_quad_chest_cap(recipe_name))
            if cap is not None
        )
        if caps:
            owned_caps[recipe_name] = caps
    classification = stalled_loan_recovery.classify_disabled_loan(
        loan, step, control, owned_chest_caps=owned_caps,
    )
    scope = stalled_loan_recovery.scope_key(client, surface, force)
    stall_tracker = stalled_loan_recovery.tracker()

    if classification == "not_disabled":
        stall_tracker.clear_loan(scope, loan)
        emit(
            f"  MALL BOOTSTRAP LOAN STATUS CHANGED: {step.recipe} at "
            f"{loan.machine_position} is {control['status']}; "
            f"waiting for crafts toward {step.target_count}"
        )
        return (
            f"borrowed {loan.original_recipe} cell waits for "
            f"{step.recipe} production for the {loan.target_item} seed"
        )
    if classification == "unverified":
        emit(f"  MALL BOOTSTRAP LOAN OBSERVATION WAIT: {step.recipe} "
             "disabled control identity or readback could not be verified")
        return f"borrowed {loan.original_recipe} cell waits for {step.recipe} observation"
    if classification in {"unsupported_circuit_control", "unsupported_control"}:
        emit(
            f"  MALL BOOTSTRAP LOAN UNSUPPORTED CONTROL: {step.recipe} at "
            f"{loan.machine_position} is disabled by unsupported control behavior "
            f"({classification}); refusing to override control or release lock"
        )
        raise ProductionPrerequisiteDeferred(
            f"{loan.target_item} loan at {loan.machine_position} is disabled by unsupported control behavior",
            code="mall_loan_unsupported_control",
            state="supply_wait",
            details={
                "target_item": loan.target_item,
                "original_recipe": loan.original_recipe,
                "step_recipe": step.recipe,
                "step_target_count": step.target_count,
                "available_stock": available,
                "machine_position": list(loan.machine_position),
                "machine_unit": loan.machine_unit,
                "requester_unit": loan.requester_unit,
                "classification": classification,
                "circuit_enabled": control.get("circuit_enabled"),
                "logistic_condition": control.get("logistic_condition"),
                "circuit_condition": control.get("circuit_condition"),
                "green_wire_only_provider": control.get("green_wire_only_provider"),
                "donor_restored": False,
            },
        )

    recovery_reason: str | None = None
    clear_owned_cap = False
    if classification in {"refresh_logistic_gate", "refresh_owned_cap_and_gate"}:
        attempts = gate_retries.charge(refresh_key, after_tick)
        if attempts is None:
            return f"borrowed {loan.original_recipe} cell waits for {step.recipe} observation"
        if attempts > 0:
            _require_loan_executor(client, surface, force, loan)
            plan = bootstrap_loan_plan(
                loan, step,
                baseline_finished=after,
                minimum_crafts=(
                    0 if minimum_fulfilled
                    else _bootstrap_loan_minimum_crafts(loan, step, actual)
                ),
                previous_group=(
                    live_loan_group if live_loan_group != loan.group else None
                ),
            )
            plan["surface"], plan["force"] = surface, force
            _prune_stale_loan_side_groups(client, surface, plan, loan.original_recipe, loan.side)
            actions = plan["phases"][0]["actions"]
            if actions[0]["entity"] == "requester-chest":
                actions[0], actions[1] = actions[1], actions[0]
            actions[0]["configuration_preconditions"] = mall_configuration_guard(
                control["unit_number"], control["recipe"], control["logistic_condition"],
                control["circuit_enabled"], loan.requester_position,
                control["requester_unit"], control["requester_groups"],
            )
            try:
                _submit(client, bridge, surface, plan, f"bootstrap_loan_{loan.target_item}", emit)
            except StuckError as error:
                if "configuration_precondition_failed" not in str(error):
                    raise
                raise _loan_stock_blocker(
                    loan, surface, force, "mall_loan_scope_unverified",
                    "disabled loan control state changed before guarded refresh",
                    counter=after,
                ) from error
            _BOOTSTRAP_LOAN_CONFIGURATION_REVISION += 1
            _MALL_REFRESH_SIGNATURES.clear()
            _BOOTSTRAP_LOAN_PROGRESS_REVISION += 1
            stall_tracker.clear_loan(scope, loan)
            emit(
                f"  MALL BOOTSTRAP LOAN GATE REFRESH: {step.recipe} at "
                f"{loan.machine_position} was disabled below {step.target_count} "
                f"({classification}, attempt {attempts}); re-applied guarded loan gate and continuing"
            )
            return (
                f"borrowed {loan.original_recipe} cell is producing "
                f"temporary {step.recipe} for the {loan.target_item} seed"
            )
        recovery_reason = "gate_refresh_exhausted"
        clear_owned_cap = classification == "refresh_owned_cap_and_gate"
    elif classification == "stalled_matching_gate":
        stall_count = stall_tracker.record_stall(
            scope, loan, step.recipe, classification, after, after_tick,
        )
        if stall_count < stalled_loan_recovery.PERSISTENT_STALL_POLLS:
            emit(
                f"  MALL BOOTSTRAP LOAN STALL OBSERVED: {step.recipe} at "
                f"{loan.machine_position} disabled below {step.target_count} with matching gate "
                f"({stall_count}/{stalled_loan_recovery.PERSISTENT_STALL_POLLS}); re-observing before restore"
            )
            return f"borrowed {loan.original_recipe} cell waits for {step.recipe} observation"
        recovery_reason = "stalled_matching_gate"

    assert recovery_reason is not None
    if loan.original_recipe == loan.target_item and loan.target_item in _NON_VACATABLE_STANDING_CELLS:
        raise ProductionPrerequisiteDeferred(
            f"{loan.target_item} standing cell at {loan.machine_position} is persistently disabled below {step.target_count}",
            code="mall_loan_stalled_unrecoverable",
            state="supply_wait",
            details={
                "target_item": loan.target_item,
                "step_recipe": step.recipe,
                "step_target_count": step.target_count,
                "available_stock": available,
                "machine_position": list(loan.machine_position),
                "reason": recovery_reason,
                "donor_restored": False,
            },
        )
    _restore_bootstrap_loan(
        client, bridge, surface, force, loan, emit,
        reference_point=reference_point,
        reason=f"stalled disabled loan recovery ({recovery_reason}) on {step.recipe}",
        require_identity_guard=True,
        clear_chest_gate=clear_owned_cap,
    )
    stall_tracker.clear_loan(scope, loan)
    until_tick = stall_tracker.record_cooldown(
        scope, loan.machine_position, tick=after_tick,
        target_item=loan.target_item, step_recipe=step.recipe, reason=recovery_reason,
    )
    emit(
        f"  MALL BOOTSTRAP LOAN STALLED RECOVERY: restored {loan.original_recipe} at "
        f"{loan.machine_position} ({recovery_reason}); cooldown until tick {until_tick}"
    )
    raise ProductionPrerequisiteDeferred(
        f"restored stalled {loan.target_item} loan at {loan.machine_position} ({recovery_reason}); retrying after re-observation",
        code="mall_loan_stalled_restored",
        state="supply_wait",
        details={
            "target_item": loan.target_item,
            "original_recipe": loan.original_recipe,
            "step_recipe": step.recipe,
            "step_target_count": step.target_count,
            "available_stock": available,
            "machine_position": list(loan.machine_position),
            "machine_unit": loan.machine_unit,
            "requester_unit": loan.requester_unit,
            "reason": recovery_reason,
            "donor_restored": True,
            "cooldown_until_tick": until_tick,
        },
    )


def _release_completed_construction_loans(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    reference_point: Point, emit: Callable[[str], None],
) -> None:
    """Service completed batches even after their stock demand leaves the queue."""
    loans = active_bootstrap_loans(client, surface, force)
    if not loans:
        return
    stock = _transferable_or_available_stock(client, surface, force)
    for loan in loans:
        optional_spares = loan.production_target > loan.target_count
        ceiling_met = int(stock.get(loan.target_item, 0)) >= loan.production_target
        if optional_spares and not ceiling_met and not _BLOCKING_MALL_ITEMS:
            continue
        if not _bootstrap_loan_minimum_fulfilled(
            loan, stock, _bootstrap_loan_products_finished(client, surface, loan),
        ):
            continue
        if (
            optional_spares
            and not (_BLOCKING_MALL_ITEMS - {loan.target_item})
            and int(stock.get(loan.target_item, 0)) < loan.target_count
        ):
            continue
        try:
            _submit_bootstrap_loan(
                client, bridge, surface, force, loan, emit,
                reference_point=reference_point,
            )
        except ProductionPrerequisiteDeferred as deferred:
            # A chemical-ladder handoff may restore the borrowed cell before
            # its predecessor can be admitted.  That is a normal cross-loan
            # observation boundary, not a controller failure: the next pass
            # must re-survey the restored cell and resume the predecessor.
            emit(
                f"  MALL BOOTSTRAP LOAN WAIT: {loan.target_item} -- "
                f"{deferred}; retrying after re-observation"
            )
        except StuckError as error:
            if "configure_target_missing" not in str(error):
                raise
            # A native upgrade or bot replacement can change the exact entity
            # identity between the loan survey and its configuration plan.
            # Re-read the active loan before treating the cell as lost; the
            # periodic release pass is allowed to yield this race safely.
            emit(
                f"  MALL BOOTSTRAP LOAN WAIT: {loan.target_item} -- "
                f"{error}; retrying after cell re-observation"
            )


def _service_bootstrap_loan(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    target_item: str, reference_point: Point,
    emit: Callable[[str], None], *, own_only: bool = False,
) -> str | None:
    loans = active_bootstrap_loans(client, surface, force)
    if not loans:
        return None
    for loan in loans:
        if loan.target_item == target_item:
            return _submit_bootstrap_loan(
                client, bridge, surface, force, loan, emit,
                reference_point=reference_point,
            )
    if own_only or session_semantics.in_operation_session() or _session_lever("loan_input_recovery"):
        # Unrelated standing work can use its own project. Operations that
        # actually need a borrowed slot still go through the loan allocator.
        return None
    if len(loans) == 1:
        return _submit_bootstrap_loan(
            client, bridge, surface, force, loans[0], emit,
            preempt_for=target_item, reference_point=reference_point,
        )
    # Several batches run on their own cells; each advances on its own pass.
    return None


def _loan_cell_origin(loan: MallBootstrapLoan) -> tuple[float, float]:
    """Cell origin hosting a loan, inverse of the requester offset."""
    return (
        loan.requester_position[0] - 4.5,
        loan.requester_position[1] - 1.5,
    )


_OUTLET_UNITS = ("machine_unit", "requester_unit", "provider_unit", "arm_unit")


def _mall_outlet_request(loan, product):
    # A released half has no recipe yet, even though its synthetic lender is the target.
    vacant = loan.proposed and loan.original_recipe == loan.target_item
    units = dict(zip(_OUTLET_UNITS, loan.proposed_outlet or ()))
    if loan.machine_unit is not None:
        units["machine_unit"] = loan.machine_unit
    if loan.requester_unit is not None:
        units["requester_unit"] = loan.requester_unit
    amount = LINE_RECIPES.get(product, {}).get("product_amount", 1)
    if type(amount) is float and amount.is_integer():
        amount = int(amount)
    return dict(machine=list(loan.machine_position), requester=list(loan.requester_position),
                provider=list(loan.provider_position), recipe="-" if vacant else loan.current_recipe,
                product=product, amount=amount, **units)


def _outlet_deferral(product, phase, readings):
    verified = all(r["state"] == "blocked" for r in readings)
    return ProductionPrerequisiteDeferred(
        f"{product}: no verified clear mall outlet during {phase}", state="supply_wait",
        code="mall_outlet_blocked" if verified else "mall_outlet_unverified",
        details={"product": product, "phase": phase, "checked": len(readings), "outlets": readings[:4]},
    )


def _require_loan_outlet(client, surface, force, loan, product, phase):
    """Do not retask a blocked cell or abandon its WIP to make the wait disappear."""
    if not _session_lever("mall_outlet_clearance"):
        return
    from orchestrator.mall_outlet import observe_outlets

    request = _mall_outlet_request(loan, product)
    reading, = observe_outlets(client, surface, force, [request])
    operation_facts.record("mall_outlet_clearance", phase=phase, request=request, reading=reading)
    if reading["state"] != "open":
        raise _outlet_deferral(product, phase, [reading])


def _clear_mall_lender(client, surface, force, target, candidates, selected_outlet, note):
    """Apply the existing rank order to individually usable halves, not whole origins."""
    from orchestrator.mall_outlet import observe_outlets

    ranked = sorted(candidates)
    refused = []
    for i in range(0, len(ranked), 4):
        batch = ranked[i:i + 4]
        requests = []
        for _, _, _, recipe, _, (x, y), side in batch:
            loan = MallBootstrapLoan(recipe, target, 1, side, (x + 4.5, y + 1.5), recipe, proposed=True)
            requests.append(_mall_outlet_request(loan, target))
        readings = observe_outlets(client, surface, force, requests)
        for candidate, request, reading in zip(batch, requests, readings, strict=True):
            operation_facts.record("mall_outlet_clearance", phase="selection", request=request, reading=reading)
            if reading["state"] == "open":
                if selected_outlet is not None:
                    selected_outlet.update({k: reading[k] for k in _OUTLET_UNITS})
                return candidate
            note(candidate[3], reading["reason"], candidate[4])
            refused.append(reading)
    # A real loan start must not confuse saturation with an empty pool and preempt an owner.
    if selected_outlet is not None:
        raise _outlet_deferral(target, "selection", refused)
    return None


def _borrow_free_mall_cell(
    client: RconClient, surface: str, force: str, target_item: str,
    reference_point: Point, *, allowed_original_recipes: frozenset[str] | None,
    allow_shared_provider: bool, require_stocked_original: bool,
    excluded_origins: set[tuple[float, float]],
    observations: list[dict] | None = None,
    protected_lender_stock: int | None = None,
    selected_outlet: dict | None = None,
    bridge: GameBridge | None = None,
) -> tuple[str, Point, tuple[int, int], str, str] | None:
    """Find one borrowable cell outside every active loan's own cell.

    ``protected_lender_stock`` lets the seed gate lend a protected feedstock
    or ingredient cell whose own product already sits in the network at that
    level: its stock, not its machine, carries the batch (see the seed gate in
    ``_reserve_compact_mall_project``).

    Keep one loan per origin: paired halves share a requester, and some
    layouts also share a provider. Check each half's actual output separately.
    """
    dedicated = _dedicated_mall_exclusions(bridge, surface, force)
    stock = live_base.available_items(client, surface, force)
    active_loan_positions: set[tuple[float, float]] = set()
    try:
        active_loan_positions = {
            (float(loan.machine_position[0]), float(loan.machine_position[1]))
            for loan in active_bootstrap_loans(client, surface, force)
        }
    except Exception:
        active_loan_positions = set()
    batched_assemblers: dict[str, tuple[Point, ...]] | None = None
    if (
        hasattr(client, "command")
        and live_base.find_line is live_base._DEFAULT_FIND_LINE
    ):
        try:
            batched_assemblers = live_base.find_assembler_lines(client, surface, force)
        except Exception:
            batched_assemblers = None
    recipes = [
        recipe for recipe, spec in LINE_RECIPES.items()
        if recipe != target_item
        and (
            allowed_original_recipes is None
            or recipe in allowed_original_recipes
        )
        and spec.get("set_recipe", True)
        and spec.get("machine") in live_base.ASSEMBLER_TIERS
        and not spec.get("fluid_ingredients")
    ]
    recipes.sort(key=lambda recipe: (
        recipe not in _BOOTSTRAP_LOAN_PREFERRED,
        -int(stock.get(recipe, 0)),
        recipe,
    ))
    from orchestrator import stalled_loan_recovery

    recovery_enabled = stalled_loan_recovery.is_enabled()
    cooldown_scope = stalled_loan_recovery.scope_key(client, surface, force) if recovery_enabled else None
    cooldown_tick: int | None = None
    if recovery_enabled and hasattr(client, "command"):
        try:
            cooldown_tick = live_base.game_tick(client)
        except Exception:
            cooldown_tick = None
    candidates: list[tuple[int, int, int, str, Point, tuple[int, int], str]] = []
    def note(recipe, reason, position=None):
        if observations is not None:
            observations.append({'recipe': recipe, 'reason': reason,
                                 'position': list(position) if position is not None else None})
    for original_recipe in recipes:
        if original_recipe in CORE_MALL_PRODUCERS:
            # Once a core-mall recipe owns a cell, that cell is reserved for
            # self-sufficiency.  Borrowing it can convert the only permanent
            # assembler-2/fast-inserter/etc. producer back into an unrelated
            # temporary recipe and recreate the bootstrap deadlock.
            note(original_recipe, 'protected_core_producer')
            continue
        spec = LINE_RECIPES.get(original_recipe)
        if spec is None:
            continue
        if batched_assemblers is not None:
            raw_positions = batched_assemblers.get(original_recipe)
            if not raw_positions:
                continue
            machine_positions = raw_positions
        else:
            # A mall cell may be placed on a capability-aware tier that differs
            # from the catalog's preferred tier (for example electronic-circuit
            # can be built on AM1 before AM2 production exists).  Borrowing must
            # discover the real line across every live assembler tier or it will
            # report an empty pool even though a complete cell is available.
            line = None
            for machine_tier in live_base.ASSEMBLER_TIERS:
                line = live_base.find_line(
                    client, surface, force, original_recipe, str(machine_tier),
                    # Anchor protection counts real producers only: an unbuilt
                    # ghost is not capacity that remains after borrowing the cell.
                    include_ghosts=False,
                )
                if line is not None:
                    break
            if line is None:
                continue
            machine_positions = line.machine_positions
        if dedicated:
            machine_positions = tuple(p for p in machine_positions if tuple(p) not in dedicated)
            if not machine_positions:
                note(original_recipe, 'dedicated_science_producer')
                continue
        if require_stocked_original and stock.get(original_recipe, 0) < 1:
            note(original_recipe, 'original_stock_missing')
            continue
        stocked_lender = (
            protected_lender_stock is not None
            and stock.get(original_recipe, 0) >= protected_lender_stock
        )
        anchor_minimum = _MALL_RECIPE_ANCHORS.get(original_recipe, 0)
        if (
            original_recipe in _recipe_ingredient_closure(target_item)
            or original_recipe in {"advanced-circuit", "electronic-circuit"}
        ):
            # A loan cannot consume the only producer of its own inputs, nor
            # the sole advanced-circuit or electronic-circuit standing cell
            # that holds C6 and feeds every downstream mall cell (live s95034).
            anchor_minimum = max(1, anchor_minimum)
        # Borrowed cells temporarily running a prerequisite step (e.g. a
        # copper-cable cell crafting AC for PPC) are NOT standing producers:
        # counting them inflated AC count from 1 to 2 and let requester-chest
        # borrow away the sole permanent AC cell (live s95034 d346).
        standing_positions = tuple(
            pos for pos in machine_positions
            if (float(pos[0]), float(pos[1])) not in active_loan_positions
        )
        standing_count = len(standing_positions)
        if standing_count <= anchor_minimum and not stocked_lender:
            # Gear and cable are the bootstrap mall's feedstock anchors. A
            # recipe loan may use a duplicate, never the last producer.
            # Counts are real unloaned machines only: borrowing the sole working
            # cell while a ghost or borrowed prerequisite poses as its duplicate
            # strands the recipe.
            note(original_recipe, 'protected_anchor_or_ingredient_producer')
            continue
        if not standing_positions:
            note(original_recipe, 'active_loan_position')
            continue
        for machine_position in reversed(standing_positions):
            located = locate_mall_cell(machine_position, reference_point)
            if located is None:
                note(original_recipe, 'outside_owned_mall', machine_position)
                continue
            origin, side = located
            if origin in excluded_origins:
                # This cell already hosts a concurrent loan on its shared
                # provider; borrowing its other half would mix products.
                note(original_recipe, 'active_loan_origin', machine_position)
                continue
            if (
                recovery_enabled
                and cooldown_scope is not None
                and stalled_loan_recovery.tracker().active_cooldown(
                    cooldown_scope, machine_position, cooldown_tick,
                ) is not None
            ):
                note(original_recipe, 'stalled_loan_cooldown', machine_position)
                continue
            if not allow_shared_provider and mall_slot_uses_shared_provider(
                client, surface, machine_position, reference_point,
            ):
                # The companion recipe still owns this provider. Borrowing
                # either half mixes a third product into the same chest, so
                # dedicated cells rank first -- but a shared cell still beats
                # no cell at all. The loan tag scopes restoration to its own
                # section, and stock surveys (not chest purity) decide when
                # the batch is complete, so rotation through the paired pool
                # stays possible (2026-09-04: every paired half shares, and
                # skipping all of them stalled a run with 7 live cells).
                shared_rank = 1
            else:
                shared_rank = 0
            requester_position = (origin[0] + 4.5, origin[1] + 1.5)
            machine = live_base.entity_at(client, surface, machine_position)
            requester = live_base.entity_at(client, surface, requester_position)
            if (
                not machine or machine["name"] not in live_base.ASSEMBLER_TIERS
                or not requester or requester["name"] != "requester-chest"
            ):
                note(original_recipe, 'machine_or_requester_missing', machine_position)
                continue
            provider_position = (
                origin[0] + 4.5,
                origin[1] + 1.5 + (-1.0 if side == "left" else 1.0),
            )
            provider = live_base.entity_at(client, surface, provider_position)
            if not provider or provider["name"] != "passive-provider-chest":
                # The loan configures its provider chest in place. A half
                # whose provider slot is empty (e.g. the right half of a
                # shared-provider cell) would die later at submit time with
                # configure_target_missing (2026-09-04: ended a run), so
                # only complete halves are borrowable.
                note(original_recipe, 'provider_missing', machine_position)
                continue
            # Prefer an actually spare duplicate. Non-anchor recipes may still
            # lend a stocked sole producer; anchor recipes were filtered above.
            spare_rank = 0 if standing_count >= 2 else 1
            stock_rank = 0 if stock.get(original_recipe, 0) > 0 else 1
            candidates.append((
                shared_rank, spare_rank, stock_rank, original_recipe,
                machine_position, origin, side,
            ))
            note(original_recipe, 'eligible_lender', machine_position)
    if not candidates:
        if allowed_original_recipes is not None or not hasattr(client, "command"):
            # A caller naming its lender recipes wants that cell; offline fixtures have no vacancy survey.
            return None
        # Shared-provider halves stay eligible, as they do for configured lenders (ranked, not excluded).
        return _vacant_mall_half(client, surface, force, target_item, reference_point,
                                 excluded_origins=excluded_origins, observations=observations)
    chosen = min(candidates)
    if _session_lever("mall_outlet_clearance"):
        chosen = _clear_mall_lender(client, surface, force, target_item, candidates, selected_outlet, note)
        if chosen is None:
            return None
    _shared, _spare, _stocked, original_recipe, machine_position, origin, side = chosen
    machine_entity = live_base.entity_at(client, surface, machine_position)
    machine_name = (
        str(machine_entity["name"])
        if machine_entity and machine_entity.get("name") in live_base.ASSEMBLER_TIERS
        else "assembling-machine-1"
    )
    return (original_recipe, machine_position, origin, side, machine_name)


def _vacant_mall_half(
    client: RconClient, surface: str, force: str, target_item: str, reference_point: Point, *,
    excluded_origins: set[tuple[float, float]],
    observations: list[dict] | None = None,
) -> tuple[str, Point, tuple[int, int], str, str] | None:
    """A complete owned mall half whose finite batch was released (recipe cleared, its requests gone).

    Releasing a finite cell leaves the real assembler and both chests in place with no recipe. Recipe-based
    lender search cannot see it and slot allocation treats it as occupied, so a run that later needs one more
    assembler to make assemblers deadlocked with hardware standing idle (C12/C13/C14 B-class stalls). The
    vacancy is borrowed as a finite cell of the target -- the existing release path vacates it again -- so no
    new restore semantics and no producer protection are relaxed.
    """
    from orchestrator import stalled_loan_recovery

    recovery_enabled = stalled_loan_recovery.is_enabled()
    cooldown_scope = stalled_loan_recovery.scope_key(client, surface, force) if recovery_enabled else None
    cooldown_tick: int | None = None
    if recovery_enabled and hasattr(client, "command"):
        try:
            cooldown_tick = live_base.game_tick(client)
        except Exception:
            cooldown_tick = None
    halves = [(origin, side, position) for origin, side, position in mall_slot_positions(reference_point)
              if origin not in excluded_origins]
    unset = live_base.unset_assemblers_at(client, surface, force, [position for _, _, position in halves])
    for origin, side, position in halves:
        name = unset.get(tuple(position))
        if name is None:
            continue
        fact = {'recipe': None, 'position': list(position), 'reason': 'support_missing'}
        if observations is not None:
            observations.append(fact)
        if (
            recovery_enabled
            and cooldown_scope is not None
            and stalled_loan_recovery.tracker().active_cooldown(
                cooldown_scope, tuple(position), cooldown_tick,
            ) is not None
        ):
            fact['reason'] = 'stalled_loan_cooldown'
            continue
        requester_position = (origin[0] + 4.5, origin[1] + 1.5)
        provider_position = (origin[0] + 4.5, origin[1] + 1.5 + (-1.0 if side == "left" else 1.0))
        requester = live_base.entity_at(client, surface, requester_position)
        provider = live_base.entity_at(client, surface, provider_position)
        if (not requester or requester["name"] != "requester-chest" or requester.get("force") != force
                or not provider or provider["name"] != "passive-provider-chest" or provider.get("force") != force):
            continue  # Only a complete half can be configured in place.
        other = "right" if side == "left" else "left"
        groups = live_base.requester_logistic_groups(client, surface, requester_position)
        if any(f":{other}" not in group or f":{side}" in group for group in groups):
            fact['reason'] = 'requester_owned'
            continue  # A request section still names this half (or no half): another owner, not a vacancy.
        fact['reason'] = 'eligible_released_half'
        return (target_item, tuple(position), origin, side, name)
    return None


def _loan_blocked_inputs(
    client: RconClient, surface: str, force: str, loan: MallBootstrapLoan,
) -> list[str]:
    """Step inputs the loan cannot receive: no live producer and no
    spendable stock. Mirrors the starved-ingredient scan for one loan."""
    recipe = loan.step_recipe or loan.current_recipe or loan.target_item
    spec = LINE_RECIPES.get(recipe)
    if spec is None:
        return []
    try:
        stock = _transferable_or_available_stock(client, surface, force)
    except Exception:
        return []
    try:
        remaining = max(0, loan.target_count - int(stock.get(loan.target_item, 0)))
        product_amount = max(1, math.floor(float(
            LINE_RECIPES.get(loan.target_item, {}).get("product_amount", 1),
        )))
        crafts = max(1, math.ceil(remaining / product_amount))
    except Exception:
        return []
    blocked = []
    for ingredient, amount in zip(
        spec.get("ingredients", ()), spec.get("amounts", ()), strict=True,
    ):
        ingredient = str(ingredient)
        if ingredient == loan.target_item:
            continue
        try:
            have = int(stock.get(ingredient, 0))
        except Exception:
            continue
        if have >= math.ceil(float(amount) * crafts):
            continue
        if LINE_RECIPES.get(ingredient) is None:
            continue
        try:
            if _production_started(client, surface, force, ingredient):
                continue
        except Exception:
            continue
        blocked.append(ingredient)
    return blocked


def _recipe_inputs_flowing(
    client: RconClient, surface: str, force: str, item: str,
) -> bool:
    """Whether every ingredient of `item` has a live producer or spendable
    stock -- a batch for it could run right now."""
    spec = LINE_RECIPES.get(item)
    if spec is None:
        return False
    try:
        stock = _transferable_or_available_stock(client, surface, force)
    except Exception:
        return False
    for ingredient in spec.get("ingredients", ()):
        ingredient = str(ingredient)
        try:
            if int(stock.get(ingredient, 0)) > 0:
                continue
        except Exception:
            pass
        if LINE_RECIPES.get(ingredient) is None:
            return False
        try:
            if _production_started(client, surface, force, ingredient):
                continue
        except Exception:
            return False
        return False
    return True


def _recipe_ingredient_closure(item: str) -> frozenset[str]:
    """Transitive solid ingredients of `item` (not including itself)."""
    closure: set[str] = set()
    visited: set[str] = {item}
    pending = [item]
    while pending:
        current = pending.pop()
        spec = LINE_RECIPES.get(current)
        if spec is None:
            continue
        for ingredient in spec.get("ingredients", ()):
            ingredient = str(ingredient)
            if ingredient == item:
                continue
            closure.add(ingredient)
            if ingredient not in visited:
                visited.add(ingredient)
                pending.append(ingredient)
    closure.discard(item)
    return frozenset(closure)


def _blocked_loan_to_yield(
    client: RconClient, surface: str, force: str,
    loans: Sequence[MallBootstrapLoan], waiter: str,
) -> MallBootstrapLoan | None:
    """An active loan that should surrender its cell to `waiter`.

    A loan with zero progress on its current step, blocked on inputs with no
    producer and no stock, holds its cell forever while the waiter -- whose
    own inputs flow -- could unblock it. Servicing the blocked loan first
    deadlocked a run for 470s (a pipe rung waited on an AM2 batch whose steel
    had no producer, while steel admission waited on pipe output). Only
    current-step progress shields a loan: completed prerequisite steps are
    stale credit, not present capacity (2026-09-05: splitter/fast-inserter
    loans with credited circuit prerequisites sat at zero current progress
    with no circuit producer anywhere, and the credit blocked every yield
    until the run died). Loans with advancing current steps, binding
    shields, or dry harnesses keep their cells; each yield produces real
    output, so the waiter cannot ping-pong back.

    Partial progress does not shield when it can never become completion:
    a holder blocked on an input whose missing ladder predecessor IS the
    waiter (2026-09-07 cycle 7: an AM2 loan sat at 1/2 crafts on missing
    steel while steel admission waited on the pipe rung, and the pipe loan
    needed the AM2 loan's own cell) yields despite progress or binding
    status. Yielding sequences the dependency instead of time-slicing -- the
    waiter banks rung output, then the holder resumes -- like the feeder
    path, which is already deaf to the binding shield for the mirrored
    shape.
    """
    try:
        waiter_flowing = _recipe_inputs_flowing(client, surface, force, waiter)
    except Exception:
        return None
    if not waiter_flowing:
        return None
    for loan in loans:
        try:
            blocked = _loan_blocked_inputs(client, surface, force, loan)
            if not blocked:
                continue
            if loan.step_recipe is None:
                continue
            needs_waiter = False
            for missing in blocked:
                try:
                    if _missing_chemical_ladder_predecessor(
                        client, surface, force, missing,
                    ) == waiter:
                        needs_waiter = True
                        break
                except Exception:
                    continue
            if not needs_waiter:
                if _binding_loan_shields_preempt(
                    client, surface, force, loan, waiter,
                ):
                    continue
                finished = _bootstrap_loan_products_finished(
                    client, surface, loan,
                )
                baseline = loan.step_baseline_finished or 0
                if finished is None or finished > baseline:
                    continue
            return loan
        except Exception:
            continue
    return None


def _exhausted_step_loan_to_yield(
    client: RconClient, surface: str, force: str,
    loans: Sequence[MallBootstrapLoan], waiter: str, stock: Mapping[str, int],
) -> tuple[MallBootstrapLoan, list[str]] | None:
    """A lent half that cannot craft its current step from the network (science_construction_funding).

    `_blocked_loan_to_yield` keeps any loan whose missing input has a started
    producer. A steel seed with a full, unlinked output still counts as
    started, so two steel-chest loans and a pole loan held three of six halves
    at zero crafts while a long-handed-inserter batch with every input stocked
    had none (Wave 2 C0-research-s206152 #705). Only a submitted loan whose
    identity-scoped readback sits at its exact step baseline, starved and not
    crafting, with an ingredient absent from the network, its requester, the
    feeding inserters, the assembler and every incoming delivery qualifies; a
    refused or changed scope keeps the half. The waiter's own seed check proves
    its batch can craft now, so the cell cannot ping-pong back. Two loans
    waiting on the same step hold the same absent input twice, so a duplicate
    yields first. Returns the loan and its verified-empty ingredients.
    """
    steps = {}
    for loan in loans:
        steps[loan.current_recipe] = steps.get(loan.current_recipe, 0) + 1
    candidates = []
    for loan in loans:
        recipe = loan.current_recipe
        ingredients = tuple(str(name) for name in (LINE_RECIPES.get(recipe) or {}).get("ingredients", ()))
        if (loan.proposed or loan.releasing or loan.target_item == waiter
                or loan.step_recipe not in (None, recipe) or loan.step_baseline_finished is None
                or not loan.machine_unit or not loan.requester_unit
                or not ingredients or waiter in ingredients
                or all(int(stock.get(name, 0)) > 0 for name in ingredients)):
            continue
        try:
            snapshot = _scoped_loan_inventory(client, surface, force, loan, loan.step_baseline_finished, ingredients)
        except ProductionPrerequisiteDeferred:
            continue  # Progress, a changed unit/recipe/section or an unreadable scope keeps the half.
        if snapshot["status"] != "item_ingredient_shortage" or snapshot["crafting"]:
            continue
        empty = sorted(name for name, row in snapshot["items"].items()
                       if row.get("incoming") == 0 and not any(
                           row.get(scope) for scope in
                           ("transferable", "reachable", "requester", "feeding", "assembler_input")))
        if empty:
            candidates.append((steps[recipe] < 2, loan, empty))
    candidates.sort(key=lambda candidate: candidate[0])
    return (candidates[0][1], candidates[0][2]) if candidates else None


def _emit_loan_yield_decision(
    client: RconClient, surface: str, force: str,
    loans: Sequence[MallBootstrapLoan], waiter: str,
    emit: Callable[[str], None],
) -> None:
    """One read-only diagnostic line for a serial-handoff decision. Zero
    behavior change: every probe is guarded, nothing is submitted, and any
    failure emits a skip marker instead of raising.

    A HANDOFF line alone cannot distinguish why neither the yield path nor
    the feeder path fired (2026-09-07 cycle 7: an AM2 holder at 1/2 crafts
    on missing steel while steel admission waited on the pipe rung needed
    the holder's own cell). Waiter flow, each holder's blocked inputs and
    ladder predecessor, the binding shield, and current-step progress decide
    it, so this names all six from explicit live facts on every handoff.
    The sixth is producer coverage for each blocked input: whether a live
    producer exists and which active loans borrow that input's anchor cells
    (2026-09-10 cycle 9: a shielded splitter holder starved on copper-cable
    while both cable anchors were borrowed by progressing pipe/drill loans,
    which neither the yield nor the feeder rule covers).
    """
    try:
        try:
            flowing = _recipe_inputs_flowing(client, surface, force, waiter)
        except Exception:
            flowing = None
        holders = []
        for loan in loans:
            try:
                blocked = _loan_blocked_inputs(client, surface, force, loan)
            except Exception:
                blocked = []
            ladder: dict[str, str | None] = {}
            producers: dict[str, str] = {}
            for missing in blocked:
                try:
                    ladder[missing] = _missing_chemical_ladder_predecessor(
                        client, surface, force, missing,
                    )
                except Exception:
                    continue
                try:
                    started = _production_started(client, surface, force, missing)
                    borrowers = sorted({
                        other.target_item
                        for other in loans
                        if other is not loan and other.original_recipe == missing
                    })
                    producers[missing] = (
                        f"{'started' if started else 'stopped'}"
                        f"|borrowers={','.join(borrowers) if borrowers else '-'}"
                    )
                except Exception:
                    continue
            try:
                shield = _binding_loan_shields_preempt(
                    client, surface, force, loan, waiter,
                )
            except Exception:
                shield = None
            try:
                finished = _bootstrap_loan_products_finished(
                    client, surface, loan,
                )
            except Exception:
                finished = None
            baseline = loan.step_baseline_finished or 0
            holders.append(
                f"{loan.target_item}:{loan.step_recipe or loan.current_recipe}"
                f"@({loan.machine_position[0]:.1f},{loan.machine_position[1]:.1f})"
                f" blocked=[{','.join(blocked)}]"
                f" ladder={{{','.join(f'{item}:{ladder[item]}' for item in ladder)}}}"
                f" producers={{{','.join(f'{item}:{producers[item]}' for item in producers)}}}"
                f" binding_shield={shield}"
                f" progress={finished if finished is not None else '?'}/{baseline}"
            )
        emit(
            f"  LOAN YIELD DECISION: waiter={waiter} flowing={flowing} "
            f"| holders {' ; '.join(holders) or '-'} "
            f"| decision=handoff (yield=None feeder=None)"
        )
    except Exception as error:
        emit(f"  LOAN YIELD DECISION skipped: {error}")


def _feeder_waiter_preempts(
    client: RconClient, surface: str, force: str,
    loans: Sequence[MallBootstrapLoan], waiter: str,
) -> MallBootstrapLoan | None:
    """An active loan that should surrender its cell to the batch feeding it.

    The mirror of yield-to-unblocker: the holder keeps making progress while
    consuming the waiter's item, but the waiter -- with no producer and no
    spendable stock -- can never start, so the holder asymptotically stalls on
    crumbs (2026-09-04: a splitter loan ate every circuit while the circuit
    batch waited 300s for a cell, then both stalled). Restoring the holder
    and running the feeder first terminates: each cycle banks real output of
    both. Skipped when the holder's bill is already fulfilled (the normal
    spare-preempt path owns that), when the waiter flows elsewhere, or under
    dry harnesses.

    Deliberately deaf to the binding shield: feeding serves the binding bill
    itself, so shielding the holder from its own feeder deadlocks (2026-09-04:
    the splitter loan was foundation-binding yet starved the circuits it
    needed). Completed prerequisite steps likewise do not shield: only an
    unfulfilled bill (below) or live stock keeps the cell, since stale
    prerequisite credit otherwise protects a holder with zero current
    progress (2026-09-05: credited circuit prerequisites hid three paralyzed
    loans until the run died). The shield still guards the yield path, where
    the waiter need not feed the holder -- and the drills case the shield was
    built for cannot recur here anyway, because a stockpiling waiter
    (spendable stock above zero) never qualifies as starved.
    """
    try:
        stock = _transferable_or_available_stock(client, surface, force)
    except Exception:
        return None
    try:
        waiter_started = _production_started(client, surface, force, waiter)
    except Exception:
        return None
    if waiter_started:
        return None
    try:
        if int(stock.get(waiter, 0)) > 0:
            return None
    except Exception:
        pass
    for loan in loans:
        try:
            recipe = (
                loan.step_recipe or loan.current_recipe or loan.target_item
            )
            if waiter not in _recipe_ingredient_closure(recipe):
                continue
            actual, _usable = _bootstrap_loan_stock(
                client, surface, force, loan.target_item,
            )
            try:
                products = _bootstrap_loan_products_finished(
                    client, surface, loan,
                )
            except Exception:
                continue
            if _bootstrap_loan_minimum_fulfilled(loan, actual, products):
                continue
            return loan
        except Exception:
            continue
    return None


def _uncommissioned_paired_mall_origins() -> frozenset[Point]:
    """Cell origins whose paired mall half is placed/constructing and awaiting commissioning."""
    config = active_session_config()
    if config is None or not getattr(config, "protect_uncommissioned_mall", False):
        return frozenset()
    ledger = _MATERIAL_RESERVATION_LEDGER
    if ledger is None:
        return frozenset()
    origins: set[Point] = set()
    for owner, project in ledger.projects.items():
        if (
            ledger.project_is_active(owner)
            and project.compact_cell is not None
            and project.compact_cell.dispatch_started
        ):
            origin, _side = project.compact_cell.allocation
            origins.add((float(origin[0]), float(origin[1])))
    return frozenset(origins)


def _start_bootstrap_loan(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    target_item: str, target_count: int, reference_point: Point,
    emit: Callable[[str], None], *, spare_target_count: int | None = None,
    allowed_original_recipes: frozenset[str] | None = None,
    allow_shared_provider: bool = False,
    require_stocked_original: bool = False,
    protected_lender_stock: int | None = None,
    excluded_origins: frozenset[Point] = frozenset(),
    seed_only: bool = False,
) -> str | None:
    existing = active_bootstrap_loans(client, surface, force)
    for loan in existing:
        if loan.target_item == target_item:
            # A durable loan already makes this batch; service it. Loans for
            # other batches keep their own cells and progress on their passes.
            return _submit_bootstrap_loan(
                client, bridge, surface, force, loan, emit,
                reference_point=reference_point,
            )
    if _exhausted_loan_restore_enabled() and hasattr(client, "command"):
        absent = _absent_raw_loan_inputs(client, surface, force, target_item, target_count)
        if absent:
            emit(f"  LOAN RAW INPUT GATE (ops_exhausted_loan_restore): {target_item} needs raw "
                 + ", ".join(f"{name}={count}" for name, count in sorted(absent.items()))
                 + " that the logistics network does not hold; no mall cell is borrowed")
            raise ProductionPrerequisiteDeferred(
                f"{target_item} needs raw {', '.join(sorted(absent))} that the logistics network does not hold",
                code="loan_raw_input_unavailable", state="supply_wait",
                details={"target": target_item, "required": target_count, "raw_inputs": dict(sorted(absent.items()))},
            )
    selected_outlet = {}
    borrowed = _borrow_free_mall_cell(
        client, surface, force, target_item, reference_point,
        allowed_original_recipes=allowed_original_recipes,
        allow_shared_provider=allow_shared_provider,
        require_stocked_original=require_stocked_original,
        protected_lender_stock=protected_lender_stock,
        excluded_origins=(
            excluded_origins
            | {_loan_cell_origin(loan) for loan in existing}
            | _uncommissioned_paired_mall_origins()
        ),
        selected_outlet=selected_outlet,
        bridge=bridge,
    )
    if borrowed is None:
        if not existing or seed_only:
            return None
        try:
            stalled = _blocked_loan_to_yield(
                client, surface, force, existing, target_item,
            )
        except Exception:
            stalled = None
        if stalled is not None and _loan_yield_verified(client, surface, force, stalled, target_item):
            try:
                blocked_inputs = _loan_blocked_inputs(
                    client, surface, force, stalled,
                )
            except Exception:
                blocked_inputs = []
            _restore_bootstrap_loan(
                client, bridge, surface, force, stalled, emit,
                reference_point=reference_point,
                reason=(
                    f"yielding its cell to {target_item}, which unblocks "
                    + (", ".join(blocked_inputs) or "its stalled inputs")
                ),
            )
            return _start_bootstrap_loan(
                client, bridge, surface, force, target_item, target_count,
                reference_point, emit, spare_target_count=spare_target_count,
                allowed_original_recipes=allowed_original_recipes,
                allow_shared_provider=allow_shared_provider,
                require_stocked_original=require_stocked_original,
                protected_lender_stock=protected_lender_stock,
            )
        try:
            feeder = _feeder_waiter_preempts(
                client, surface, force, existing, target_item,
            )
        except Exception:
            feeder = None
        if feeder is not None and _loan_yield_verified(client, surface, force, feeder, target_item):
            _restore_bootstrap_loan(
                client, bridge, surface, force, feeder, emit,
                reference_point=reference_point,
                reason=(
                    f"yielding its cell to {target_item}, which feeds its "
                    f"{feeder.step_recipe or feeder.current_recipe} step"
                ),
            )
            return _start_bootstrap_loan(
                client, bridge, surface, force, target_item, target_count,
                reference_point, emit, spare_target_count=spare_target_count,
                allowed_original_recipes=allowed_original_recipes,
                allow_shared_provider=allow_shared_provider,
                require_stocked_original=require_stocked_original,
                protected_lender_stock=protected_lender_stock,
            )
        # No free cell: serial handoff. Service the durable loan first; once
        # its finite stock exists this call restores the original recipe and
        # the next pass may borrow the cell for ``target_item``.
        loan = existing[0]
        _emit_loan_yield_decision(
            client, surface, force, existing, target_item, emit,
        )
        emit(
            f"  MALL BOOTSTRAP LOAN HANDOFF: {target_item} waits while "
            f"the active {loan.target_item} batch at {loan.machine_position} "
            "is completed and restored"
        )
        return _submit_bootstrap_loan(
            client, bridge, surface, force, loan, emit,
            preempt_for=target_item,
            reference_point=reference_point,
        )
    original_recipe, machine_position, origin, side, machine_name = borrowed
    if target_item in _KIT_PROMOTION_ITEMS or target_item == "advanced-circuit":
        # Lever C's re-borrow fact: this pass actually borrowed a cell for the
        # kit item (servicing an existing loan above does not count).  Counted
        # with the lever off too, so a cohort's promotion decisions read the
        # same world history either way.
        _KIT_LOAN_BORROWS[target_item] = _KIT_LOAN_BORROWS.get(target_item, 0) + 1
    if existing:
        emit(
            f"  MALL BOOTSTRAP LOAN PARALLEL: {target_item} starts on a free "
            f"{original_recipe} cell at {machine_position} while "
            + ", ".join(
                f"{loan.target_item} at {loan.machine_position}"
                for loan in existing
            )
            + " continue"
        )
    requester_position = (origin[0] + 4.5, origin[1] + 1.5)
    loan = MallBootstrapLoan(
        original_recipe=original_recipe,
        target_item=target_item,
        target_count=target_count,
        spare_target_count=max(target_count, spare_target_count or target_count),
        side=side,
        requester_position=requester_position,
        current_recipe=original_recipe,
        machine_name=machine_name,
        proposed=True,
        proposed_outlet=tuple(selected_outlet[k] for k in _OUTLET_UNITS) if selected_outlet else None,
    )
    return _submit_bootstrap_loan(
        client, bridge, surface, force, loan, emit,
        reference_point=reference_point,
    )


def _allocate_dynamic_belt_capacity(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    item: str, reference_point: Point, emit: Callable[[str], None],
    plan: _LinePlan, required_target: int,
) -> bool:
    """Borrow one duplicate cable cell before building a six-machine belt line.

    The loan planner recursively makes missing gears first, so the same spare
    machine temporarily reinforces gears and then switches to belts. The two
    baseline gear machines stay in place, and borrowing one of the two cable
    machines leaves the required permanent cable anchor.
    """
    if (
        item != "transport-belt"
        or not plan.promote_to_line
        or plan.existing is None
    ):
        return False
    loans = active_bootstrap_loans(client, surface, force)
    if loans:
        return any(
            loan.target_item == item
            and loan.original_recipe in _DYNAMIC_BELT_BORROWERS
            for loan in loans
        )
    anchor_counts: dict[str, int] = {}
    for recipe in ("iron-gear-wheel", "copper-cable"):
        spec = LINE_RECIPES[recipe]
        line = live_base.find_line(
            client, surface, force, recipe, str(spec["machine"]),
        )
        anchor_counts[recipe] = line.machine_count if line is not None else 0
    def _target_anchor_count(recipe: str) -> int:
        if recipe == "copper-cable" and _copper_cable_consumers_active(client, surface, force):
            return 2
        return BASELINE_MACHINES[recipe]

    missing_anchor = next(
        (
            recipe for recipe, count in anchor_counts.items()
            if count < _target_anchor_count(recipe)
        ),
        None,
    )
    if missing_anchor is not None:
        emit(
            f"  DYNAMIC MALL WAIT: belt backlog needs the baseline "
            f"{missing_anchor} pair before a cell can be borrowed"
        )
        ensure_produced(
            client, bridge, surface, force, missing_anchor, reference_point,
            emit, upgrade_bootstrap=False,
            stock_target=max(1, plan.production_target),
            minimum_machines=_target_anchor_count(missing_anchor),
            allow_promotion=False,
        )
        raise ProductionPrerequisiteDeferred(
            f"dynamic belt allocation is preserving the {missing_anchor} anchor",
            code="dynamic_mall_anchor_wait", state="constructing",
            details={"item": item, "anchor": missing_anchor},
        )
    spare_target = max(plan.production_target, plan.mall_storage_limit)
    remedy = _start_bootstrap_loan(
        client, bridge, surface, force, item, required_target,
        reference_point, emit, spare_target_count=spare_target,
        allowed_original_recipes=_DYNAMIC_BELT_BORROWERS,
    )
    if remedy is None:
        raise StuckError(
            "large transport-belt backlog has two cable producers but no "
            "borrowable paired mall cell",
            code="dynamic_mall_no_borrower", classification="bug",
            state="supply_wait",
            details={"item": item, "anchors": anchor_counts},
        )
    emit(
        "  DYNAMIC MALL ALLOCATION: borrowed one duplicate copper-cable cell "
        f"for belts through {spare_target}; missing gears are produced first, "
        "while two gear assemblers and one cable assembler remain assigned"
    )
    return True


#: A compact mall cell may start building once half its bill is stocked, as
#: long as every missing bill item already has live production behind it.
#: Waiting for the complete bill serialized the whole bootstrap behind its
#: slowest ingredient (live runs waited over a minute for two iron plates
#: while gears, circuits, and inserters sat idle). The ledger reservation
#: stays held, so bots deliver the remainder while ghosts construct.
_MATERIAL_PROJECT_PIPELINE_FRACTION = 0.5

#: A seedless producer may borrow a protected feedstock cell only when that
#: cell's product is stocked at this multiple of the batch being made.
_SEED_LENDER_STOCK_MULTIPLE = 4


def _material_bill_pipeline_ready(
    bill: Mapping[str, int], stock: Mapping[str, int], *,
    is_scheduled: Callable[[str], bool],
) -> bool:
    """Whether a partially stocked bill may build now and catch up later."""
    total = sum(bill.values())
    if total <= 0:
        return False
    covered = sum(
        min(stock.get(name, 0), required)
        for name, required in bill.items()
    )
    if covered / total < _MATERIAL_PROJECT_PIPELINE_FRACTION:
        return False
    return all(
        is_scheduled(name)
        for name, required in bill.items()
        if stock.get(name, 0) < required
    )


def _ghost_owed_shortage_targets(
    client: RconClient, surface: str, force: str,
    stock: Mapping[str, int], shortage: dict[str, int],
) -> dict[str, int]:
    """Fold the placed-ghost bill into a mall cell's shortage targets.

    A coherent foundation submitted as additive ghosts keeps its promise that
    "its exact bill drives mall priority" only through the deterministic
    survey pass, which reads ``pending_construction_items`` into the mall
    targets. An operation session never runs that pass, so once the ledger
    project turns ``constructing`` it stops contributing to
    ``stock_targets`` and every batch sizes itself to one ghost remedy at a
    time (main smoke3 2026-11-18: a 2-inserter loan against a refinery owing
    28). The ghost bill is a world fact, not a rule: any bill item the ghosts
    still owe beyond transferable stock raises that item's target, the same
    maximum the survey applies.
    """
    if not shortage or not hasattr(client, "command"):
        return shortage
    try:
        ghost_bill = live_base.pending_construction_items(
            client, surface, force,
        )
    except Exception:
        return shortage
    if not ghost_bill:
        return shortage
    raised = dict(shortage)
    for name, count in ghost_bill.items():
        owed = int(count)
        if name in raised and owed > int(stock.get(name, 0)):
            raised[name] = max(raised[name], owed)
    return raised


def _compact_dispatch_readback(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    item: str, stock_gate_target: int | None,
    claim, emit: Callable[[str], None], reference_point: Point,
) -> dict:
    """Verify a pending compact-mall dispatch against its own hardware.

    A coverage wait can abort ``build_compact_mall_stage`` before its recipe
    pass runs; bots then revive every ghost while no later pass can reach the
    configuration, because every retry raises at reserve time. Live 93530
    (2026-11-23): 36 dispatch waits over a fully built cell whose machine had
    recipe NONE at terminal, the claim holding all six reserved entities.
    Read back each machine position before waiting: configure an
    installed-but-unconfigured machine with the existing idempotent recipe
    pass, and name the verified state and next eligible action otherwise.
    The hold itself is preserved; only own-hardware evidence is recorded.
    """
    if not hasattr(client, "command"):
        return {"readback": "unavailable_without_live_client"}
    from orchestrator.mall_builder import _configure_built_mall_recipes
    positions = compact_cell_machine_positions(claim.allocation)
    installed_unset = live_base.unset_assemblers_at(client, surface, force, positions)
    states = {}
    targets = {}
    for position in positions:
        entity = live_base.entity_at(client, surface, position)
        installed_name = installed_unset.get(position)
        if entity is None:
            states[str(position)] = "absent"
        elif entity.get("type") == "entity-ghost":
            states[str(position)] = "ghost"
        elif installed_name is not None:
            if entity.get("name") != installed_name or entity.get("force") != force:
                states[str(position)] = "changed_during_readback"
            else:
                states[str(position)] = "installed_unconfigured"
                targets.setdefault(installed_name, []).append(position)
        else:
            states[str(position)] = "installed"
    # A dispatched cell can predate the next available assembler tier.
    for installed_name, machine_positions in targets.items():
        _configure_built_mall_recipes(
            client, bridge, surface, force, item, installed_name, machine_positions,
            stock_gate_target, emit, repair_reserved_tiles=mall_grid_reserved_tiles(reference_point),
        )
        emit(
            f"  COMPACT DISPATCH RESUME: {item} cell {claim.allocation} was "
            f"installed without a recipe; re-applied the configuration pass to "
            f"{machine_positions}"
        )
    if targets:
        return {"readback": states, "resume": "recipe_reapplied"}
    if any(state == "ghost" for state in states.values()):
        return {"readback": states, "next_action": "complete_coverage_and_wait_for_bot_revival"}
    if all(state == "installed" for state in states.values()) and states:
        return {"readback": states, "next_action": "re_survey; machine is installed and configured"}
    return {"readback": states, "next_action": "wait_for_readback"}


def _active_compact_claims(ledger):
    return [(project.compact_cell, project.project_id, project.target_item)
            for project in ledger.projects.values()
            if project.compact_cell is not None and ledger.project_is_active(project.project_id)]


def _fresh_compact_allocation(client, surface, force, item, reference_point, machine, storage_limit,
                              demand_slot, quad_mall, options, *, claims, rejections=None):
    allocation = None
    if not quad_mall and not demand_slot:
        allocation = _funded_packed_quad_allocation(
            client, surface, force, item, reference_point, machine, storage_limit,
            claims=claims, rejections=rejections,
        )
        if allocation is not None:
            return allocation, True
    preview = preview_quad_mall_allocation if quad_mall else preview_mall_allocation
    return preview(client, surface, item, reference_point, force=force, machine_name=machine,
                   claims=claims, rejections=rejections, **options), False


def _compact_allocation_options(client, surface, force, demand_slot, quad_mall):
    if quad_mall:
        return {"include_unconfigured": True}
    return {**({"demand_slot": True} if demand_slot else {}),
            **({"allow_bank_fallback": True} if _independent_mall_ready(client, surface, force) else {})}


def _finite_batch_input_targets(client, surface, force, item, target, stock) -> dict[str, int]:
    """Absolute stock that makes a blocked finite batch's inputs spendable (science_construction_funding).

    `_compact_seed_loan` spends only unheld stock. Wave 2 #705 had 22 inserters
    and none spendable for a 4-unit long-handed-inserter seed: other projects,
    including the unfunded permanent cell, held them. Waiting claims take any new
    unit first, so each target covers every hold at full funding, pending ghosts
    and the batch. Nothing is reserved. Only inputs a mall assembler makes
    without the batch item count; any other short input exposes nothing.
    """
    spec = LINE_RECIPES[item]
    ledger = _MATERIAL_RESERVATION_LEDGER
    remaining = target - int(stock.get(item, 0))
    if ledger is None or remaining <= 0:
        return {}
    try:
        pending = live_base.pending_construction_items(client, surface, force)
    except (OSError, RuntimeError, ValueError):
        return {}
    net = {name: max(0, int(count) - pending.get(name, 0)) for name, count in stock.items()}
    claimant = _material_project_id(item)
    spendable = ledger.preview_allocatable_stock(net, claimant=claimant)
    crafts = math.ceil(remaining / spec.get("product_amount", 1))
    need = {name: math.ceil(amount * crafts)
            for name, amount in zip(spec["ingredients"], spec["amounts"], strict=True)
            if spendable.get(name, 0) < math.ceil(amount * crafts)}
    for name in need:
        source = LINE_RECIPES.get(name)
        if (name == item or source is None or source["machine"] not in live_base.ASSEMBLER_TIERS
                or source.get("fluid_ingredients") or not source.get("set_recipe", True)
                or item in source["ingredients"]):
            return {}
    # Fully cover competing projects and the unclaimed dependency budget in the preview.
    claims = ledger.stock_targets()
    probe = {name: claims.get(name, 0) + ledger.dependency_budget.get(name, 0) + count
             for name, count in need.items()}
    funded = ledger.preview_allocatable_stock({**net, **probe}, claimant=claimant)
    targets = {name: pending.get(name, 0) + probe[name] - funded[name] + count for name, count in need.items()}
    return {name: count for name, count in targets.items() if count > int(stock.get(name, 0))}


def _power_bridge_pole_self_shortage_target(
    item: str, error: MaterialShortage,
) -> int | None:
    """Return the required pole stock when ``error`` is a genuine power-bridge self-shortage."""
    if item != "medium-electric-pole" or error.stage != "power_bridge":
        return None
    required = error.required.get(item)
    if required is None:
        return None
    required_count = int(required)
    available_count = int(error.available.get(item, 0))
    if required_count <= 0 or required_count <= available_count:
        return None
    return required_count


def _compact_seed_loan(client, bridge, surface, force, item, target, reference_point, emit,
                       *, stock=None, observe=False, claimant=None):
    """Seed a finite bill with spendable inputs and a complete existing half."""
    spec = LINE_RECIPES[item]
    if (spec["machine"] not in live_base.ASSEMBLER_TIERS or spec.get("fluid_ingredients")
            or not spec.get("set_recipe", True)):
        return None
    try:
        if stock is None:
            stock = live_base.transferable_items(client, surface, force)
        remaining = target - stock.get(item, 0)
        if remaining <= 0:
            return None
        pending = live_base.pending_construction_items(client, surface, force)
    except (OSError, RuntimeError, ValueError):
        return None  # An unreadable bill cannot fund a fallback loan.
    ledger = _MATERIAL_RESERVATION_LEDGER
    net = {name: max(0, int(count) - int(pending.get(name, 0))) for name, count in stock.items()}
    if ledger is not None and (
        getattr(ledger, "surface", surface) != surface or getattr(ledger, "force", force) != force
    ):
        return None  # A foreign ledger cannot establish which inputs or lenders are free.
    spendable = (
        ledger.preview_allocatable_stock(net, claimant=claimant or _material_project_id(item))
        if ledger is not None else net
    )
    crafts = math.ceil(remaining / spec.get("product_amount", 1))
    if any(spendable.get(name, 0) < math.ceil(amount * crafts)
           for name, amount in zip(spec["ingredients"], spec["amounts"], strict=True)):
        return None

    # A half shares its requester and sometimes its provider. Fence the
    # entire requester of each outstanding project, including packed hosts.
    excluded = (
        frozenset(
            (claim.allocation[0][0] - 4.5, claim.allocation[0][1] - 1.5)
            if claim.quad or claim.packed_quad else claim.allocation[0]
            for claim, _, _ in _active_compact_claims(ledger)
        )
        if ledger is not None else frozenset()
    )
    lender_stock = _SEED_LENDER_STOCK_MULTIPLE * target
    if observe:
        loans = active_bootstrap_loans(client, surface, force)
        return any(loan.target_item == item for loan in loans) or _borrow_free_mall_cell(
            client, surface, force, item, reference_point, allowed_original_recipes=None,
            allow_shared_provider=False, require_stocked_original=False,
            excluded_origins=excluded | {_loan_cell_origin(loan) for loan in loans},
            protected_lender_stock=lender_stock,
            bridge=bridge,
        )
    remedy = _start_bootstrap_loan(
        client, bridge, surface, force, item, target, reference_point, emit,
        excluded_origins=excluded, seed_only=True, protected_lender_stock=lender_stock,
    )
    if remedy is not None or not _science_construction_funding_enabled():
        return remedy
    stalled = _exhausted_step_loan_to_yield(
        client, surface, force, active_bootstrap_loans(client, surface, force), item, stock,
    )
    if stalled is None:
        return None
    stalled, absent = stalled
    _restore_bootstrap_loan(
        client, bridge, surface, force, stalled, emit, reference_point=reference_point,
        reason=(f"yielding its cell to a stocked {item} batch; its {stalled.current_recipe} step is at "
                f"baseline {stalled.step_baseline_finished} and no {', '.join(absent)} is in the network, "
                "the cell or in transit"),
        require_identity_guard=True,
    )
    return _start_bootstrap_loan(
        client, bridge, surface, force, item, target, reference_point, emit,
        excluded_origins=excluded, seed_only=True, protected_lender_stock=lender_stock,
    )


def compact_mall_retry_available(client, surface, force, reference_point, facts, *, bridge=None) -> bool:
    """Re-survey a recorded no-site search without declaring a bill or a loan."""
    item, demand_slot = facts["item"], facts["demand_slot"]
    ledger = _MATERIAL_RESERVATION_LEDGER
    if ledger is None:
        return False
    active = _active_compact_claims(ledger)
    if any(owner_item == item and claim.dispatch_started for claim, _, owner_item in active):
        return True  # The operation now has an owned dispatch to reconcile.
    capability = BaseCapability(
        produces_tier2=_production_started(client, surface, force, "assembling-machine-2"),
        produces_tier3=_production_started(client, surface, force, "assembling-machine-3"),
        stock=live_base.available_items(client, surface, force),
    )
    machine = mall_machine(item, capability)
    quad = _quad_bootstrap_mall_enabled(client, surface, force, reference_point, item)
    allocation, _ = _fresh_compact_allocation(
        client, surface, force, item, reference_point, machine, facts["storage_limit"],
        demand_slot, quad, _compact_allocation_options(client, surface, force, demand_slot, quad),
        claims=tuple((claim.allocation, owner) for claim, owner, owner_item in active if owner_item != item or claim.demand_slot != demand_slot),
    )
    if allocation is not None:
        return True
    line = live_base.find_line(client, surface, force, item, machine)
    previous_positions = {tuple(position) for position in facts["existing_positions"]}
    if line is not None and set(_mall_gate_positions(bridge, surface, force, line.machine_positions)) - previous_positions:
        return True
    target = facts.get("finite_stock_target")
    return bool(target and _compact_seed_loan(
        client, bridge, surface, force, item, target, reference_point, None, observe=True,
    ))


def _reserve_compact_mall_project(
    client: RconClient, surface: str, force: str, item: str,
    plan: _LinePlan, stock_gate_target: int | None,
    emit: Callable[[str], None], *, bridge: GameBridge | None = None,
    reference_point: Point | None = None, finite_stock_target: int | None = None,
    seed_own_hardware: bool = False,
) -> MaterialProject | None:
    """Protect the complete cell and its first craft before recursion starts.

    ``seed_own_hardware`` is set only when ``item``'s sole producers are a
    confirmed belt-only dedicated row: a spendable shortfall of the cell's own
    ``item`` hardware then seeds the finite order instead of waiting on it.
    """
    ledger = _MATERIAL_RESERVATION_LEDGER
    if ledger is None:
        return
    demand_slot = getattr(plan, "demand_slot", False)
    project_spec = getattr(plan, "spec", None) or LINE_RECIPES.get(item, {})
    placement = {"force": force, "machine_name": project_spec.get("machine")}
    quad_mall = bool(
        reference_point is not None
        and _quad_bootstrap_mall_enabled(
            client, surface, force, reference_point, item,
        )
    )
    allocation = None
    packed = False
    pending_dispatch = None
    if reference_point is not None:
        active_projects = [
            project for project in ledger.projects.values()
            if project.target_item == item and ledger.project_is_active(project.project_id)
            and project.compact_cell is not None and project.compact_cell.demand_slot == demand_slot
        ]
        existing_positions = set(getattr(getattr(plan, "existing", None), "machine_positions", ()))
        preview = preview_quad_mall_allocation if quad_mall else preview_mall_allocation
        options = _compact_allocation_options(client, surface, force, demand_slot, quad_mall)
        claims = tuple((claim.allocation, owner) for claim, owner, owner_item in _active_compact_claims(ledger)
                       if owner_item != item or claim.demand_slot != demand_slot)
        while True:
            pending = next((
                project for project in active_projects if project.compact_cell.dispatch_started
                and not set(compact_cell_machine_positions(project.compact_cell.allocation)) <= existing_positions
            ), None)
            pending_dispatch = pending.compact_cell if pending is not None else None
            previous = pending_dispatch or next((
                project.compact_cell for project in active_projects
                if project.compact_cell.quad == quad_mall and not project.compact_cell.dispatch_started
            ), None)
            if pending_dispatch is not None and pending_dispatch.packed_quad:
                position, = compact_cell_machine_positions(pending_dispatch.allocation)
                observed = live_base.unset_assemblers_at(client, surface, force, (position,))
                tier = next((name for name in pending.required if name in live_base.ASSEMBLER_TIERS),
                            project_spec["machine"])
                build_packed_quad_stage(
                    client, bridge, surface, force, item, {}, reference_point, bring_stage_up, emit,
                    allocation=pending_dispatch.allocation, machine=observed.get(position, tier),
                    stock_gate_target=stock_gate_target or plan.mall_storage_limit,
                    request_multiplier_override=plan.mall_request_multiplier,
                    reservation_owner=pending.project_id, resuming=True,
                )
                raise ProductionPrerequisiteDeferred(
                    f"{item} quad mall recipe configured after resuming the owned dispatch",
                    code="compact_mall_dispatch_wait", state="constructing",
                    details={"item": item, "allocation": pending_dispatch.allocation, "readback": "recipe_reapplied"},
                )
            if previous is not None and previous.packed_quad:
                allocation = _funded_packed_quad_allocation(
                    client, surface, force, item, reference_point, project_spec.get("machine"),
                    plan.mall_storage_limit, required_allocation=previous.allocation, claims=claims,
                )
                packed = allocation is not None
            elif previous is not None and previous.quad == quad_mall:
                retry_options = {} if quad_mall and pending_dispatch is not None else options
                allocation = preview(client, surface, item, reference_point,
                                     required_allocation=previous.allocation, claims=claims, **placement, **retry_options)
            if allocation is not None or pending is None:
                break
            if _session_lever("reconcile_superseded_pipe_claim") and item in _PIPE_PERMANENT_DONORS:
                from orchestrator.mall_construction import pipe_transfer_readback
                invocations = getattr(bridge, "operation_invocations", None)
                proof = (pipe_transfer_readback(client, invocations, surface, force, pending)
                         if invocations is not None and ledger.episode_id == invocations.episode_id else None)
                if proof is not None and invocations.record_pipe_claim_retirement(proof):
                    ledger.fail(pending.project_id)
                    active_projects.remove(pending)
                    emit(f"  COMPACT PIPE TRANSFER VERIFIED: superseded reservation "
                         f"{pending.project_id} {json.dumps(proof, sort_keys=True)}")
                    continue
            resume = _compact_dispatch_readback(
                client, bridge, surface, force, item, stock_gate_target,
                pending_dispatch, emit, reference_point,
            )
            raise ProductionPrerequisiteDeferred(
                f"{item} compact mall has an outstanding dispatch requiring readback",
                code="compact_mall_dispatch_wait", state="constructing",
                details={"item": item, "allocation": pending_dispatch.allocation, **resume},
            )
        if allocation is None:
            rejections = []
            storage_limit = getattr(plan, "mall_storage_limit", 1)
            allocation, packed = _fresh_compact_allocation(
                client, surface, force, item, reference_point, project_spec.get("machine"), storage_limit,
                demand_slot, quad_mall, options, claims=claims, rejections=rejections,
            )
        if allocation is None and hasattr(client, "command"):
            facts = {"item": item, "demand_slot": demand_slot, "quad": quad_mall,
                     "bank_fallback": options.get("allow_bank_fallback", False),
                     "machine": project_spec.get("machine"), "storage_limit": storage_limit,
                     "existing_positions": sorted(existing_positions), "rejections": rejections}
            if finite_stock_target is not None and bridge is not None:
                facts["finite_stock_target"] = finite_stock_target
                remedy = _compact_seed_loan(
                    client, bridge, surface, force, item, finite_stock_target, reference_point, emit,
                )
                if remedy is not None:
                    raise ProductionPrerequisiteDeferred(
                        remedy, code="temporary_mall_batch", state="supply_wait",
                        details={"item": item, "target": finite_stock_target, "allocator": facts},
                    )
            raise ProductionPrerequisiteDeferred(
                f"No compact mall allocation is available for {item}",
                code="compact_mall_no_site", state="planned", details={"item": item, "allocator": facts},
            )
    claim = CompactCellClaim(allocation, demand_slot) if allocation is not None else None
    if packed:
        project_id = _material_project_id(item)
        bill = packed_quad_project_bill(item, allocation, project_spec["machine"])
    elif quad_mall and allocation is not None:
        project_id = f"quad_mall_{item}_{allocation[1]}"
        bill = quad_mall_project_bill(
            item, allocation[1], stock_target=plan.mall_storage_limit,
            machine_name=project_spec.get("machine"),
            inserter_type="inserter",
            support_inserter_type=quad_support_inserter_type(item),
            include_substation=not (
                allocation[0] == quad_mall_center(reference_point)
                and allocation[1] == "top"
            ),
        )
    else:
        project_id = _material_project_id(item)
        bill = compact_mall_project_bill(
            item, stock_target=plan.mall_storage_limit,
            stock_gate_target=stock_gate_target,
            fill_chest=plan.fill_provider,
            request_multiplier_override=plan.mall_request_multiplier,
            side=allocation[1] if allocation is not None else "left",
            shared_provider=getattr(plan, "shared_provider", False),
            machine_name=project_spec.get("machine"),
            include_substation=(
                seed_cell_includes_substation(
                    reference_point, allocation[0], allocation[1],
                )
                if allocation is not None and reference_point is not None
                else True
            ),
        )
    if claim is not None:
        prior = next((
            project for project in ledger.projects.values()
            if project.target_item == item and ledger.project_is_active(project.project_id)
            and project.compact_cell is not None
            and project.compact_cell.allocation == claim.allocation
            and project.compact_cell.demand_slot == claim.demand_slot
        ), None)
        current = ledger.projects.get(project_id)
        if prior is not None:
            project_id = prior.project_id
        elif current is not None and ledger.project_is_active(project_id):
            old = current.compact_cell
            if current.state == "constructing" or (
                old is not None and (old.dispatch_started or old.demand_slot != claim.demand_slot)
            ):
                (x, y), group = claim.allocation
                project_id = f"{project_id}:{x:g},{y:g}:{group}"
    stock = live_base.transferable_items(client, surface, force)
    unfunded_batch = None  # A finite batch the unfundable kit fell back to and could not seed.
    if (finite_stock_target is not None and bridge is not None and reference_point is not None
            and pending_dispatch is None):
        allocatable = ledger.preview_allocatable_stock(stock, claimant=project_id)
        blocking_loans = [
            loan for loan in active_bootstrap_loans(client, surface, force)
            if not loan.releasing and bill.get(loan.target_item, 0) > allocatable.get(loan.target_item, 0)
            and item in _loan_blocked_inputs(client, surface, force, loan)
        ]
        # science_construction_funding: placing a half whose hardware kit is unfundable ends in
        # material_shortage (a long-handed-inserter cell waited 9x on a steel-gated
        # passive-provider-chest with its own inputs stocked). Seed the finite demand first;
        # this project keeps its holds and is retried when the kit is fundable.
        unfunded_kit = {} if (blocking_loans or item in _MALL_RECIPE_ANCHORS
                              or not _science_construction_funding_enabled()) else {
            name: count for name, count in sorted(bill.items())
            if name != item and allocatable.get(name, 0) < count
        }
        # The kit excludes ``item`` because a standing producer normally backs it.
        # A belt-only dedicated row does not, so its own hardware shortfall is real.
        own_shortage = {item: bill[item]} if (
            seed_own_hardware and not blocking_loans and not unfunded_kit
            and item not in _MALL_RECIPE_ANCHORS and _science_construction_funding_enabled()
            and bill.get(item, 0) > allocatable.get(item, 0)
        ) else {}
        if blocking_loans or unfunded_kit or own_shortage:
            remedy = _compact_seed_loan(
                client, bridge, surface, force, item, finite_stock_target, reference_point, emit, stock=stock,
            )
            if remedy is not None:
                if unfunded_kit:
                    emit(f"  CONSTRUCTION FUNDING (ops_science_construction_funding): {project_id} kit "
                         + ", ".join(f"{name}={count}" for name, count in unfunded_kit.items())
                         + f" is unfundable; seeding {finite_stock_target} {item} from stocked inputs")
                elif own_shortage:
                    emit(f"  CONSTRUCTION FUNDING (ops_science_construction_funding): {project_id} needs "
                         f"{bill[item]} {item} of its own ({allocatable.get(item, 0)} spendable) and only a "
                         f"belt-only dedicated row makes it; seeding {finite_stock_target} {item} from stocked inputs")
                raise ProductionPrerequisiteDeferred(
                    remedy, code="temporary_mall_batch", state="supply_wait",
                    details={"item": item, "target": finite_stock_target,
                             **({"bootstrap_cycle": sorted({loan.target_item for loan in blocking_loans})}
                                if blocking_loans else {"unfunded_cell": unfunded_kit or own_shortage}),
                             **({"reason": "belt_only_self_shortage"} if own_shortage else {})},
                )
            if unfunded_kit:
                unfunded_batch = finite_stock_target
    sources, rates = _material_sources_and_rates(
        client, surface, force, bill, stock,
    )
    if _ppc_ladder_enabled():
        _maintain_ppc_ladder(client, surface, force, emit, stock=stock)
        if _claim_ppc_ladder(ledger, project_id, item, bill, stock):
            emit(f"  PPC LADDER RESERVE: {project_id} claims the held passive-provider chest for {item}")
    try:
        project = ledger.declare(
            project_id, bill, stock, target_item=item,
            source_producers=sources, expected_rates=rates,
            priority=100, hold_until_producing=True, compact_cell=claim,
            # release_placed_mall_bill: name the first-craft reserve a placed paired half keeps.
            **({"first_craft": compact_mall_first_craft(item)}
               if not (quad_mall or packed) and _session_lever("release_placed_mall_bill") else {}),
        )
    except MaterialReservationError as error:
        raise ProductionPrerequisiteDeferred(
            str(error), code="compact_mall_allocation_changed", state="planned",
            details={"item": item, "project_id": project_id},
        ) from error
    ledger_shortage = ledger.shortage_targets(project_id, stock)
    # The ghost bill is loan demand: it sizes the one batch that satisfies the
    # submitted ghosts and this cell together. It is not the cell's own seed
    # budget, which the no-loan seed gate below reports (smoke4 2026-11-18:
    # a 2-inserter cell reported needing 14/24 because the ghosts owed them).
    shortage = _ghost_owed_shortage_targets(
        client, surface, force, stock, ledger_shortage,
    )
    emit(
        f"  MATERIAL PROJECT: {project_id} state={project.state} "
        f"bill=" + ",".join(f"{name}:{count}" for name, count in bill.items())
    )
    emit(
        "  MATERIAL RESERVATION: owner=" + project_id + "; "
        + ", ".join(
            f"{name} available={stock.get(name, 0)} "
            f"reserved={getattr(project, 'reserved', {}).get(name, 0)} "
            f"remaining={max(0, count - getattr(project, 'reserved', {}).get(name, 0))}"
            for name, count in sorted(bill.items())
        )
    )
    if not shortage:
        emit(f"  MATERIAL PROJECT READY: {project_id} has its complete startup bill")
        return project if claim is not None else None
    if _material_bill_pipeline_ready(
        bill, stock,
        is_scheduled=lambda name: construction_supply_chain_is_scheduled(
            client, surface, force, name,
        ),
    ):
        emit(
            f"  MATERIAL PROJECT PIPELINE READY: {project_id} has half its "
            "bill; missing items are backed by live producers; placing now"
        )
        return project if claim is not None else None
    emit(
        f"  MATERIAL PROJECT WAIT: {project_id} needs total stock "
        + ", ".join(f"{name}={count}" for name, count in shortage.items())
    )
    if item in shortage and bridge is not None and reference_point is not None:
        remedy = _start_bootstrap_loan(
            client, bridge, surface, force, item, shortage[item],
            reference_point, emit,
        )
        if remedy is None and not _has_producer(client, surface, force, item):
            # No producer and no lendable cell: the seed was spent (placed
            # ghosts drained it) and every feedstock/ingredient cell is the
            # last of its kind, so the cell could never be funded. A lender
            # whose own product is stocked well past this batch can carry it:
            # its stock, not its machine, feeds the borrowed cell meanwhile.
            remedy = _start_bootstrap_loan(
                client, bridge, surface, force, item, shortage[item],
                reference_point, emit,
                protected_lender_stock=(
                    _SEED_LENDER_STOCK_MULTIPLE * int(shortage[item])
                ),
            )
        if remedy is not None:
            raise ProductionPrerequisiteDeferred(remedy)
    if item in shortage and not _has_producer(client, surface, force, item):
        # The ghost-raised shortage sizes the loan above; the seed gate asks
        # only for this cell's own remaining seed, because that is all it
        # takes to construct the producer that then serves the ghosts.
        seed_required = int(bill.get(item, 0)) - int(
            getattr(project, "reserved", {}).get(item, 0)
        )
        if seed_required <= 0:
            # Not a self-seeding bill (the cell builds without its own
            # product): keep the demand that motivated the cell.
            seed_required = int(shortage[item])
        raise StuckError(
            f"{project_id} needs {seed_required} {item} seed item(s) before "
            "its own producer can be constructed",
            code="producer_bootstrap_seed_shortage",
            classification="bug",
            state="supply_wait",
            details={
                "project_id": project_id,
                "item": item,
                "required_stock": seed_required,
                "available_stock": stock.get(item, 0),
                "bill": bill,
                "ghost_owed_stock": int(shortage[item]),
            },
        )
    if unfunded_batch is not None:
        # The kit wait stays; add what the finite batch needs to become spendable.
        batch = _finite_batch_input_targets(client, surface, force, item, unfunded_batch, stock)
        if batch:
            emit(f"  CONSTRUCTION FUNDING (ops_science_construction_funding): {unfunded_batch} {item} batch "
                 "needs total stock " + ", ".join(f"{name}={count}" for name, count in batch.items())
                 + " before its inputs are spendable")
            shortage = {**shortage, **{name: max(count, int(shortage.get(name, 0))) for name, count in batch.items()}}
    raise MaterialShortage(project_id, shortage, stock)


def _compact_claim_producing(client, surface, claim, line):
    positions = compact_cell_machine_positions(claim.allocation)
    if not claim.dispatch_started or not set(positions) <= set(getattr(line, "machine_positions", ())):
        return False
    return any(value > 0 for value in live_base.progress_counters(client, surface, positions).values())


def _complete_material_producer(item: str, *, client=None, surface=None, line=None) -> None:
    ledger = _MATERIAL_RESERVATION_LEDGER
    if ledger is None:
        return
    for project in list(ledger.projects.values()):
        if project.compact_cell is None:
            if project.project_id == _material_project_id(item):
                ledger.complete(project.project_id)
        elif project.target_item == item and project.state == "constructing" and line is not None:
            if _compact_claim_producing(client, surface, project.compact_cell, line):
                ledger.complete(project.project_id)


def _release_placed_mall_hardware(
    client: RconClient, surface: str, force: str, ledger: MaterialReservationLedger,
    project: MaterialProject, reference_point: Point | None, emit: Callable[[str], None], *, invocations=None,
) -> None:
    """release_placed_mall_bill: hand a placed paired half's installed hardware back to the pool.

    The held cell keeps only its first-craft reserve and any still-ghosted or unplaced hardware
    until its producer runs. Both are read back from the cell's own placements; unreadable
    telemetry releases nothing (M6.3: placed cells held their passive-provider chest for hours).
    """
    claim = project.compact_cell
    item = project.target_item
    if (reference_point is None or claim is None or claim.quad or claim.packed_quad or not claim.dispatch_started
            or not project.first_craft or item not in LINE_RECIPES or not hasattr(client, "command")
            # Already trimmed to the first-craft reserve: nothing left to read back.
            or all(count <= project.first_craft.get(name, 0) for name, count in project.required.items())):
        return
    plan = paired_mall_cell_plan(item, reference_point, claim.allocation)
    if invocations is not None:
        from orchestrator.mall_construction import paid_hardware_plan

        plan = paid_hardware_plan(invocations, ledger, project, surface, force, plan)
        if plan is None:
            return
    try:
        status = live_base.plan_construction_status(client, surface, force, plan)
    except live_base.TelemetryError:
        return
    stock = live_base.transferable_items(client, surface, force)
    if invocations is not None and ledger.projects.get(project.project_id) is not project:
        return  # Never apply a readback to a newer allocation or a revised bill.
    released = ledger.release_placed_hardware(project.project_id, status["installed"], status["remaining"], stock)
    if released:
        emit(
            f"  MATERIAL PROJECT HARDWARE RELEASED: {project.project_id} placed "
            + ",".join(f"{name}:{count}" for name, count in sorted(released.items()))
            + "; first-craft reserve held: "
            + ",".join(f"{name}:{count}" for name, count in sorted(project.first_craft.items()))
        )


def complete_producing_material_projects(
    client: RconClient, surface: str, force: str, emit: Callable[[str], None],
    *, reference_point: Point | None = None, invocations=None,
) -> None:
    """Close submitted mall-cell projects whose producer has since run.

    ``ensure_produced`` closes a project only when it is called again for the
    same item and finds the line working. A cell served once while still idle
    (the repair path) and never re-served kept its whole bill reserved:
    2026-10-24, C25 never-C2 runs held passive-provider chests for producing
    electronic-circuit and belt cells while the iron foundation waited on one.
    With ``release_placed_mall_bill`` a placed cell that has not run yet
    releases its installed hardware and holds only its first-craft reserve.
    """
    ledger = _MATERIAL_RESERVATION_LEDGER
    if ledger is None:
        return
    for project in list(ledger.projects.values()):
        item = project.target_item
        if (
            project.state != "constructing" or not project.hold_until_producing
            or item is None
            or (project.compact_cell is None and project.project_id != _material_project_id(item))
            or item not in LINE_RECIPES
        ):
            continue
        line = live_base.find_line(
            client, surface, force, item, LINE_RECIPES[item]["machine"],
            include_ghosts=False,
        )
        producing = (_compact_claim_producing(client, surface, project.compact_cell, line)
                     if project.compact_cell is not None else line is not None and (
                         line.working_count > 0 or getattr(line, "produced_count", 0) > 0))
        if producing:
            ledger.complete(project.project_id)
            emit(f"  MATERIAL PROJECT CLOSED: {project.project_id} producer has run")
        elif _session_lever("release_placed_mall_bill"):
            _release_placed_mall_hardware(client, surface, force, ledger, project, reference_point, emit,
                                         invocations=invocations)


def _ingredient_sources(
    client: RconClient, bridge: GameBridge, surface: str, force: str, item: str,
    reference_point: Point, emit: Callable[[str], None], plan: _LinePlan, *,
    upgrade_bootstrap: bool, funded_seed: dict | None = None,
) -> dict[str, Point] | None:
    """Find a real source for every input this stage needs.

    Returns None when it built something upstream instead, so the caller stops
    and re-surveys. A bootstrap MALL CELL may draw an input from stock rather
    than from a position; a promoted line may not, because it is belt-fed.
    """
    spec, promote_to_line = plan.spec, plan.promote_to_line
    sources: dict[str, Point] = {}
    stocked = (
        _transferable_or_available_stock(client, surface, force)
        if may_consume_stocked_inputs(
            upgrade_bootstrap=upgrade_bootstrap, promote_to_line=promote_to_line,
        ) else {}
    )
    crafts_needed = math.ceil(
        plan.production_target / max(1, spec.get("product_amount", 1)),
    )
    # A compact mall cell is a producer, not a request to consume the entire
    # future stock target up front. Requiring all target inputs before placing
    # its first machine deadlocks bootstrap items: transport-belt wanted 58
    # plates before the iron line could exist. One craft seeds the requester;
    # the running producer then draws the remainder through the network. A
    # promoted line still needs its full declared production bill.
    setup_crafts = crafts_needed if promote_to_line else 1
    for ingredient, amount in zip(spec["ingredients"], spec["amounts"], strict=True):
        required = math.ceil(amount * setup_crafts)
        belt_fed = (
            len(spec["ingredients"]) == 1 or item == "electronic-circuit"
            or _transport_mode(item, ingredient, plan.promoted_count) == "belt"
        ) if promote_to_line else upgrade_bootstrap
        if belt_fed and supports_shared_intermediate(ingredient):
            from orchestrator.stage_recovery import ensure_shared_consumer_outlet
            port = ensure_shared_consumer_outlet(client, bridge, surface, force, ingredient, item, emit)
            if port is not None:
                sources[ingredient] = port
                continue
        managed_source = MANAGED_INTERMEDIATE_SOURCES.get(ingredient)
        if managed_source is not None:
            sources[ingredient] = managed_source
            continue
        if not upgrade_bootstrap and stocked.get(ingredient, 0) >= required:
            backed = _has_producer(client, surface, force, ingredient)
            emit(
                f"  MALL BOOTSTRAP: using stocked {ingredient} "
                f"({stocked[ingredient]}/{required}) for {item}"
                + ("" if backed else " -- NOTHING IS PRODUCING IT")
            )
            # A dense-bay producer of the ingredient needs this item as its own
            # support inserter, so the seed draws stock now and the permanent
            # producer follows once the item exists (live 2026-10-08 and
            # 2026-10-09: the long-handed-inserter seed waited for an inserter
            # cell that needed long-handed inserters, until no_progress).
            seeds_ingredient_producer = item == quad_support_inserter_type(ingredient)
            if (
                not backed
                and not seeds_ingredient_producer
                and (
                    (
                        ingredient in PERSISTENT_INTERMEDIATES
                        and _power_generation_capability_started(
                            client, surface, force,
                        )
                    )
                    # After the metal starter swaps retire, permanent-cell
                    # admission is already allowed everywhere else; an
                    # unbacked stocked draw may then arm it too. The
                    # advanced-circuit gate alone never armed during the
                    # plastic-bar contract: live 2026-09-18 the base drew
                    # iron-gear-wheel and iron-stick from stock with no
                    # producing line anywhere for 2100s and the 12-pass
                    # verdict named exactly those unbacked draws at +5726s.
                    or _metal_starter_transition_complete(
                        client, surface, force,
                    )
                )
            ):
                if funded_seed is not None and ingredient in funded_seed["bill"]["required"]:
                    # Stock can pay this transaction only. Never register a producer or
                    # hide the separate need to replenish this ingredient.
                    funded_seed["unbacked"].append(ingredient)
                    UNBACKED_DRAWS.add(ingredient)
                    continue
                emit(
                    f"  MALL BOOTSTRAP: scheduling a persistent {ingredient} "
                    "producer before consuming the reserve"
                )
                position = ensure_produced(
                    client, bridge, surface, force, ingredient, reference_point,
                    emit, upgrade_bootstrap=False, stock_target=max(1, required),
                )
                if position is None:
                    return None
                MANAGED_INTERMEDIATE_SOURCES[ingredient] = position
                sources[ingredient] = position
                continue
            if item == "steel-plate" and ingredient == "iron-plate":
                # Steel is a persistent line: never point it at the nearest
                # starter/storage chest. Re-survey or repair the real iron
                # producer and use its recorded provider output instead.
                source = ensure_produced(
                    client, bridge, surface, force, ingredient, reference_point,
                    emit, upgrade_bootstrap=True,
                )
                if source is None:
                    return None
                sources[ingredient] = source
                continue
            if not backed:
                # Standing reserves have their own re-queue policy in
                # ``_survey_pass``.  A just-in-time AM1 draw is therefore
                # recoverable even while its rotating loan is between batches;
                # do not turn that expected gap into a terminal unbacked-draw
                # verdict before the reserve floor is crossed.
                if ingredient not in _EVERGREEN_STOCK:
                    UNBACKED_DRAWS.add(ingredient)
            elif ingredient in UNBACKED_DRAWS:
                UNBACKED_DRAWS.discard(ingredient)
            continue
        if ingredient not in LINE_RECIPES:
            raise StuckError(f"{item} needs {ingredient!r}, which has no recipe and isn't mineable")
        position = ensure_produced(
            client, bridge, surface, force, ingredient, reference_point, emit,
            upgrade_bootstrap=upgrade_bootstrap,
        )
        if position is None:
            return None  # built something upstream this round; re-survey next loop
        sources[ingredient] = position
    return sources


def _promotion_upstream_shortfall(
    client: RconClient, surface: str, force: str, item: str, machine_count: int,
) -> tuple[str, float, float] | None:
    """Return the raw stage that cannot feed a proposed promoted line.

    A backlog only says the existing mall cell is busy.  It does not prove the
    base has material for a larger line.  In particular, a six-machine pipe
    line consumes 9/s iron plate while six working electric furnaces produce
    far less; building it merely turns an iron shortage into six more waiting
    assemblers and a route from a sealed provider chest.

    Working machines and powered, input-ready machines held by full output
    both contribute to the capacity estimate. Output backpressure alone is
    not an extraction deficit. Finite stock and pending machines do not add
    rate, and the downstream build must still validate its actual feed route.
    """
    stock = live_base.available_items(client, surface, force)
    for ingredient, required_rate in zip(
        LINE_RECIPES[item]["ingredients"],
        machine_ingredient_rates(item, machine_count),
        strict=True,
    ):
        extraction = expansion_target(ingredient, stock)
        if extraction is None or not _mineable(extraction):
            continue
        source = live_base.find_line(
            client, surface, force, extraction,
            LINE_RECIPES[extraction]["machine"],
        )
        produced_per_machine = (
            LINE_RECIPES[extraction].get("product_amount", 1)
            * MACHINE_SPEEDS[LINE_RECIPES[extraction]["machine"]]
            / LINE_RECIPES[extraction]["craft_time"]
        )
        available_rate = (
            (source.working_count + source.output_blocked_ready_count)
            * produced_per_machine if source is not None else 0.0
        )
        if available_rate + 1e-9 < required_rate:
            return extraction, available_rate, required_rate
    return None


def _build_assembled_stage(
    client: RconClient, bridge: GameBridge, surface: str, force: str, item: str,
    reference_point: Point, emit: Callable[[str], None], plan: _LinePlan,
    mall_provider: Point | None, *, upgrade_bootstrap: bool,
    stock_gate_target: int | None = None,
    machine_count: int = _DEFAULT_MACHINE_COUNT,
    zero_provider: bool = False,
    compact_project: MaterialProject | None = None,
    require_shared_line: bool = False,
    finite_target: int | None = None,
) -> None:
    """Build one stage for an assembled item, once its inputs have sources."""
    # The pre-advanced-circuit budget is global. Previously only optional demand cells
    # consulted it, while core-mall promotion kept allocating permanent cells
    # outside the budget; the latest run therefore reached thirteen mall
    # assemblers before the first logistic chest existed.  A running line is
    # never blocked here -- only a genuinely new compact slot, including an
    # extra half for an under-sized existing line, waits.
    independent_mall = _independent_mall_ready(client, surface, force)
    if (
        not upgrade_bootstrap
        and plan.spec.get("machine") in live_base.ASSEMBLER_TIERS
        and not plan.promote_to_line
        and (plan.existing is None or not plan.at_size)
        and (not independent_mall or getattr(plan, "demand_slot", False))
    ):
        committed = (
            mall_demand_slot_count(client, surface, reference_point)
            if independent_mall else
            mall_slot_count(client, surface, reference_point)
        )
        slot_limit = _bootstrap_mall_slot_limit(client, surface, force)
        pair_completion = False
        if plan.existing is not None and not plan.at_size:
            try:
                allocation = preview_mall_allocation(
                    client, surface, item, reference_point,
                    demand_slot=getattr(plan, "demand_slot", False),
                    force=force, machine_name=plan.spec.get("machine"),
                )
                pair_completion = mall_allocation_completes_pair(
                    client, surface, allocation,
                )
            except Exception:
                pair_completion = False
        if _mall_slot_cap_reached(committed, slot_limit) and not pair_completion:
            emit(
                f"  BOOTSTRAP MALL CAP: {committed}/"
                f"{slot_limit} assemblers are committed; "
                f"deferring new {item} cell until a completed demand frees a slot"
            )
            raise ProductionPrerequisiteDeferred(
                f"bootstrap mall is capped at {slot_limit} assemblers",
                code="bootstrap_mall_slot_cap",
                state="supply_wait",
                details={
                    "item": item,
                    "committed_slots": committed,
                    "slot_cap": slot_limit,
                },
            )
    seed = None
    if (finite_target is not None and stock_gate_target == finite_target and compact_project is not None
            and not upgrade_bootstrap and not require_shared_line and not plan.promote_to_line
            and plan.existing is None and not plan.shared_provider and not plan.demand_slot):
        from orchestrator import mall_seed
        terms = (client, bridge, surface, force, item, compact_project, finite_target,
                 plan.spec, plan.mall_request_multiplier, _RATIONED_MALL_SPARE_FRACTION)
        if bill := mall_seed.preview(*terms):
            seed = {"bill": bill, "unbacked": []}
    sources = _ingredient_sources(
        client, bridge, surface, force, item, reference_point, emit, plan,
        upgrade_bootstrap=upgrade_bootstrap, **({"funded_seed": seed} if seed else {}),
    )
    if sources is None:
        return
    seed_guard = None
    if seed and seed["unbacked"]:
        operation_facts.record("funded_compact_seed", phase="planning", unbacked=seed["unbacked"], **bill)
        plan = replace(plan, mall_request_multiplier=bill["multiplier"])
        seed_guard = mall_seed.dispatch_check(terms, bill, seed["unbacked"])
    existing, spec = plan.existing, plan.spec
    promote_to_line, promoted_count = plan.promote_to_line, plan.promoted_count
    mall_storage_limit = plan.mall_storage_limit
    if item == "steel-plate":
        iron_furnaces, iron_drills = _iron_capacity_for_fast_belts(
            client, surface, force,
        )
        if min(iron_furnaces, iron_drills) < STEEL_IRON_CAPACITY_FLOOR:
            emit(
                "  STEEL CAPACITY GATE: the steel starter needs the shared "
                f"iron line at {STEEL_IRON_CAPACITY_FLOOR} furnaces and drills "
                f"(have {iron_furnaces}/{iron_drills}); expanding iron first"
            )
            _extraction_gate_substitution(
                client, bridge, surface, force, reference_point, emit,
                gate="steel_capacity", extraction="iron-plate", target_item=item,
                measured=min(iron_furnaces, iron_drills), required=STEEL_IRON_CAPACITY_FLOOR,
                expand=iron_furnaces > 0, furnaces=iron_furnaces, drills=iron_drills,
            )
            raise ProductionPrerequisiteDeferred(
                f"steel-plate waits for the {STEEL_IRON_CAPACITY_FLOOR}-furnace/"
                f"{STEEL_IRON_CAPACITY_FLOOR}-drill iron starter checkpoint"
            )
        existing_count = existing.machine_count if existing is not None else 0
        missing = max(0, STEEL_BASELINE_FURNACES - existing_count)
        if missing == 0:
            return
        line_reference = sources["iron-plate"]
        try:
            output = _build_compact_steel_seed(
                client, bridge, surface, force, line_reference, reference_point, emit,
            )
        except ProductionPrerequisiteDeferred as deferred:
            if (
                deferred.code == "steel_seed_source_wait"
                and hasattr(client, "command")
                and _steel_demand_unlocks_promotion(
                    client, surface, force, 0, emit, seed_blocked=True,
                )
            ):
                promoted = _promote_compact_steel(
                    client, bridge, surface, force, reference_point, emit,
                )
                if promoted is not None:
                    MANAGED_INTERMEDIATE_SOURCES[item] = promoted
                    return
            raise
        MANAGED_INTERMEDIATE_SOURCES[item] = output
        emit(
            f"  PERSISTENT INTERMEDIATE: steel-plate now has its "
            f"{STEEL_BASELINE_FURNACES}-furnace starter beside the iron provider"
        )
        return
    if promote_to_line:
        # Circuit promotion is a complete local production block, not a third
        # requester-fed cell.  First bring copper cable to the recipe-derived
        # companion size; its own raw-copper check expands the refinery before
        # construction.  The following circuit pass can then route the cable
        # line directly and retire both compact circuit cells.
        if item == "electronic-circuit":
            other_demand = live_intermediate_demand(
                client, surface, force, "copper-cable", exclude_consumers=frozenset({item}),
            )
            if other_demand is None:
                raise ProductionPrerequisiteDeferred(
                    "Copper-cable companion sizing needs effective crafting-speed observations",
                    code="consumer_demand_unknown", state="supply_wait",
                    details={"item": "copper-cable", "consumer": item},
                )
            companion_count = promoted_companion_machine_count(item, promoted_count, other_demand=other_demand)
            cable_spec = LINE_RECIPES["copper-cable"]
            cable_existing = live_base.find_line(
                client, surface, force, "copper-cable", cable_spec["machine"],
            )
            if cable_existing is None or cable_existing.machine_count < companion_count:
                cable_plan = _LinePlan(
                    existing=cable_existing,
                    spec=cable_spec,
                    production_target=companion_count,
                    mall_storage_limit=companion_count,
                    fill_provider=False,
                    mall_request_multiplier=None,
                    demand=0.0,
                    saturated=False,
                    promoted_count=companion_count,
                    promote_to_line=True,
                    at_size=False,
                )
                cable_provider = (
                    _paired_mall_provider(
                        client, surface, cable_existing.machine_positions,
                    ) if cable_existing is not None else None
                )
                emit(
                    f"  CIRCUIT BLOCK: {promoted_count} circuit machines need "
                    f"{companion_count} direct copper-cable machines "
                    f"including {other_demand:.2f}/s for other consumers; "
                    "expanding cable before circuits"
                )
                _build_assembled_stage(
                    client, bridge, surface, force, "copper-cable",
                    reference_point, emit, cable_plan, cable_provider,
                    upgrade_bootstrap=False,
                )
                return
        upstream = _promotion_upstream_shortfall(
            client, surface, force, item, promoted_count,
        )
        if upstream is not None:
            extraction, available_rate, required_rate = upstream
            emit(
                f"  PROMOTION DEFERRED: {item} would draw {required_rate:.2f}/s "
                f"of {extraction}, but its ready production capacity is only "
                f"{available_rate:.2f}/s; expanding {extraction} before adding "
                "downstream machines"
            )
            try:
                _extraction_gate_substitution(
                    client, bridge, surface, force, reference_point, emit,
                    gate="promotion_upstream", extraction=extraction, target_item=item,
                    measured=round(available_rate, 3), required=round(required_rate, 3),
                    unit="items_per_second", machines=promoted_count,
                    require_choice=require_shared_line,
                )
            except (
                stage_extraction.PendingSystemDeferred,
                stage_extraction.DistrictExpansionUnbuildable,
            ) as error:
                if isinstance(error, stage_extraction.DistrictExpansionUnbuildable):
                    raise ProductionPrerequisiteDeferred(
                        str(error), code=error.code,
                        classification=error.classification,
                        state=error.state, details=error.details,
                    ) from error
                raise ProductionPrerequisiteDeferred(str(error)) from error
            return
        # Site the line beside the input it eats most of, not beside the
        # mall. A 6-machine copper-cable line placed at the mall needed
        # 9.00/s of plate belted ~90 tiles from the mine and died on
        # "Belt route needs a 25-tile tunnel". Building next to the source
        # keeps that run short instead of routing it across the base.
        line_reference = (
            _heaviest_source(item, sources, promoted_count) or reference_point
        )
        if line_reference != reference_point:
            emit(
                f"  LINE SITING: placing the {item} line near its heaviest "
                f"input at {line_reference} rather than the mall"
            )
        single_input = len(spec["ingredients"]) == 1
        direct_inputs = frozenset(spec["ingredients"]) if single_input or item == "electronic-circuit" else frozenset()
        full_lane = direct_inputs if single_input else direct_inputs & {"copper-cable"}
        belt_type = promoted_line_belt_type(
            item, promoted_count, live_base.available_items(client, surface, force),
            full_lane_input=bool(full_lane),
        )
        route = {}
        if require_shared_line:
            input_rate, = machine_ingredient_rates(item, promoted_count)
            if BELT_TIERS[belt_type] < max(input_rate, 2 * output_per_machine(item) * promoted_count):
                raise ProductionPrerequisiteDeferred(
                    f"{item} shared row exceeds the supported single output lane",
                    code="intermediate_line_capacity_wait", state="supply_wait",
                    details={"item": item, "machines": promoted_count, "belt_type": belt_type},
                )
            route = {"max_belt_route_tiles": int(LOCAL_MODE_MAX_LINK_TILES),
                     "required_route_belt_type": next(tier for tier, capacity in BELT_TIERS.items()
                                                     if capacity >= input_rate)}
        output = build_conversion_stage(
            client, bridge, surface, force, item, sources, line_reference, emit,
            machine_count=promoted_count,
            belt_type=belt_type,
            inserter_type="fast-inserter",
            allow_logistic_inputs=False,
            side_tap_output=True,
            direct_sideload_ingredients=direct_inputs,
            full_bus_ingredients=full_lane,
            **route,
        )
        if require_shared_line:
            return
        MANAGED_INTERMEDIATE_SOURCES[item] = output
        # Retire the old cell only now the line that replaces it exists.
        # Retiring first meant a pass that did not finish the line left the
        # recipe with no machine at all, so the next survey rebuilt the very
        # cell just removed -- seen twice in fifteen seconds at cell (35,31).
        if existing and session_semantics.uses_main_behavior("promoted_slot_retirement"):
            # Operation-session semantics: integrate leaves the promoted cell's
            # machines and provider standing; slot retirement is
            # deterministic-loop behaviour.
            retired = 0
            for position in existing.machine_positions:
                if _session_lever("quad_mall_packing") and (
                    owned_packed_quad_allocation(client, surface, item, position, reference_point)
                    or packed_quad_partner(client, surface, position, reference_point)
                ):
                    continue
                provider = _paired_mall_provider(client, surface, [position])
                if provider is None:
                    continue
                preserve_provider = mall_slot_uses_shared_provider(
                    client, surface, position, reference_point,
                )
                retirement = generate_promoted_mall_retirement_plan(
                    item, spec["machine"], position, provider,
                    preserve_provider=preserve_provider,
                )
                if _retire_promoted_mall_slot(
                    client, bridge, surface, force, item, position, retirement, emit,
                ):
                    retired += 1
            if retired:
                emit(
                    f"  MALL RETIRE: the {item} line is up; released {retired} "
                    "compact mall slot(s) and cleared their request groups"
                )
    elif not upgrade_bootstrap:
        compact_claim = compact_project.compact_cell if compact_project is not None else None
        if compact_claim is not None and compact_claim.packed_quad:
            output = build_packed_quad_stage(
                client, bridge, surface, force, item, sources, reference_point, bring_stage_up, emit,
                allocation=compact_claim.allocation, machine=spec["machine"],
                stock_gate_target=stock_gate_target or mall_storage_limit,
                request_multiplier_override=plan.mall_request_multiplier, reservation_owner=compact_project.project_id,
            )
            if item in PERSISTENT_INTERMEDIATES:
                MANAGED_INTERMEDIATE_SOURCES[item] = output
            return None
        quad_enabled = _quad_bootstrap_mall_enabled(
            client, surface, force, reference_point, item,
        )
        if compact_claim is not None and compact_claim.quad and not quad_enabled:
            raise ProductionPrerequisiteDeferred(
                f"Reserved quad mall cell for {item} lost eligibility while preparing inputs",
                code="compact_mall_allocation_changed", state="planned", details={"item": item},
            )
        output = build_compact_mall_stage(
            client, bridge, surface, force, item, sources, reference_point,
            bring_stage_up, emit, stock_target=mall_storage_limit,
            stock_gate_target=stock_gate_target,
            fill_chest=plan.fill_provider,
            request_multiplier_override=plan.mall_request_multiplier,
            shared_provider=getattr(plan, "shared_provider", False),
            machine_name=spec["machine"],
            demand_slot=getattr(plan, "demand_slot", False),
            quad_mall=compact_claim.quad if compact_claim is not None else quad_enabled,
            **({"seed_guard": seed_guard} if seed_guard else {}),
            **({"allow_bank_fallback": True}
               if not (compact_claim.quad if compact_claim is not None else quad_enabled)
               and _independent_mall_ready(client, surface, force)
               else {}),
            **({
                "required_allocation": compact_claim.allocation,
                "reservation_owner": compact_project.project_id,
                "resuming_dispatch": compact_claim.dispatch_started,
            } if compact_claim is not None else {}),
        )
        if item in PERSISTENT_INTERMEDIATES:
            MANAGED_INTERMEDIATE_SOURCES[item] = output
    else:
        build_conversion_stage(
            client, bridge, surface, force, item, sources, reference_point, emit,
            allow_logistic_inputs=not upgrade_bootstrap,
            terminal_provider_only=upgrade_bootstrap,
            provider_stock_target=stock_gate_target,
            force_belt_inputs=upgrade_bootstrap,
            # The service sized this cell (minimum_machines); the conversion
            # default of 2 silently doubled it. C86c's PM consumer billed 4
            # AM2 and 14 poles for a 1-machine request and never built.
            machine_count=max(1, int(machine_count)),
            zero_provider=zero_provider,
        )
    return None


def _iron_capacity_for_fast_belts(
    client: RconClient, surface: str, force: str,
) -> tuple[int, int]:
    """Return built iron furnaces and drills used by the fast-belt gate."""
    line = live_base.find_line(
        client, surface, force, "iron-plate", LINE_RECIPES["iron-plate"]["machine"],
    )
    furnaces = line.machine_count if line is not None else 0
    drills = extraction_state.resource_drill_count(
        client, surface, force, "iron-ore",
    )
    return furnaces, drills


#: Rung-establishment waits minutes upstream: defer/park them through the
#: chemical-wait retry horizon instead of per-pass reselection.
_CHEMICAL_RUNG_PARK_CODES = frozenset({
    "chemical_capability_handoff",
    "chemical_capability_wait",
    "steel_iron_retirement_wait",
    "steel_power_cycle_break",
})

_CHEMICAL_BATCH_TARGETS = {
    "pipe": ITEM_STACK_SIZES.get("pipe", 100),
    "chemical-plant": 2,
    "oil-refinery": 1,
    "offshore-pump": 1,
    "pumpjack": 1,
}


def _chemical_uses_rotating_batch(
    client: RconClient, surface: str, force: str, item: str,
) -> bool:
    if item == "pipe":
        return _pipe_is_temporary_batch(client, surface, force)
    return item in _CHEMICAL_BATCH_TARGETS and not _independent_mall_ready(
        client, surface, force,
    )


def _chemical_rung_credit_mode(
    client: RconClient, surface: str, force: str, item: str,
) -> str | None:
    """How a ladder rung's capability is credited: by what the world holds, or by a producer that ran.

    "rotating": a borrowed-cell batch rung, credited by stock, placed and loaned
    units.  "held": a one-shot kit rung (plants, refinery, pumps) is built once;
    after the independent mall a crafted mall producer is one way to hold it, not
    the only one (lever ``ladder_placed_rungs``).  None: a producer must have run
    (pipe is consumed continuously and keeps its producer rule).
    """
    if item not in _CHEMICAL_BATCH_TARGETS:
        return None
    if _chemical_uses_rotating_batch(client, surface, force, item):
        return "rotating"
    if _session_lever("ladder_placed_rungs") and item != "pipe":
        return "held"
    return None


def _excluded_science_chemical_positions(
    bridge: object | None, surface: str, force: str, recipe: str,
) -> frozenset[Point]:
    """Return science-feedstock chemical-plant positions to ignore in mall/ladder capability checks."""
    from orchestrator.session_config import active_session_bridge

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


def _chemical_capability_started(
    client: RconClient, surface: str, force: str, item: str, *, bridge: object | None = None,
) -> bool:
    if item == "sulfuric-acid":
        excluded = _excluded_science_chemical_positions(bridge, surface, force, item)
        line = live_base.find_line(
            client, surface, force, item, "chemical-plant",
            **({"exclude_positions": excluded} if excluded else {}),
        )
        result = line is not None and (
            line.working_count > 0 or line.produced_count > 0
        )
        operation_facts.record("chemical_capability", item=item, result=result,
                               basis="sulfuric_acid_line", surface=surface, force=force)
        return result
    mode = _chemical_rung_credit_mode(client, surface, force, item)
    rotating, held = mode == "rotating", mode == "held"
    if rotating or held:
        # The rung exists to supply the oil cell, which reserves its stock and
        # then places it. Count what the world holds -- physical stock with
        # reservations included, plus placed entities. Unreserved stock alone
        # reopened the rung as soon as the cell claimed it (~780 pipe loans in
        # one batch); an "ever stocked" latch would prove nothing about the
        # cell's remaining bill (audit 2026-10-17).
        stock = live_base.transferable_items(client, surface, force)
        parts = {
            "stock": stock.get(item, 0),
            "placed": live_base.placed_entity_count(client, surface, force, item),
            "loan": _ladder_loan_draw(client, surface, force, item),
            "embodied": _ladder_embodied(client, surface, force, item, stock),
        }
        _LADDER_CREDIT[item] = parts
        result = sum(parts.values()) >= _CHEMICAL_BATCH_TARGETS[item]
        operation_facts.record("chemical_capability", item=item, result=result,
                               basis="rotating_batch_credit" if rotating else "held_rung_credit", parts=parts,
                               required=_CHEMICAL_BATCH_TARGETS[item], surface=surface, force=force)
        if result or rotating:
            return result
    with operation_facts.collect("production_capability") as capability:
        result = _production_started(
            client, surface, force, item,
            **({"bridge": bridge} if bridge is not None else {}),
        )
    if (
        not result
        and item == "steel-plate"
        and hasattr(client, "command")
        and _MATERIAL_RESERVATION_LEDGER is not None
        and (
            _MATERIAL_RESERVATION_LEDGER.path.with_suffix(".steel-seed.json").exists()
            or _MATERIAL_RESERVATION_LEDGER.path.with_suffix(".steel-district.json").exists()
        )
    ):
        try:
            steel_stock = int(live_base.transferable_items(client, surface, force).get("steel-plate", 0))
        except Exception:
            steel_stock = 0
        if steel_stock >= 5:
            operation_facts.record("chemical_capability", item=item, result=True,
                                   basis="steel_seed_stocked", stock=steel_stock,
                                   surface=surface, force=force)
            return True
        config = active_session_config()
        if config and config.steel_seed_capability_credit:
            # ops_steel_seed_capability_credit: an idle seed furnace has no recipe, so find_line
            # misses it; its craft counter still proves the rung (live s99615: oil-refinery parked
            # 7x behind steel-plate with a seed that had made 630 plates). Supply is a separate,
            # typed material question.
            crafts = _steel_seed_furnace_crafts(client, surface, force)
            if crafts:
                operation_facts.record("chemical_capability", item=item, result=True,
                                       basis="steel_seed_crafted", crafts=crafts,
                                       surface=surface, force=force)
                return True
    operation_facts.record("chemical_capability", item=item, result=result,
                           basis="production_started", surface=surface, force=force,
                           query_evidence=capability[0]["query_evidence"] if len(capability) == 1 else {
                               "query_id": None, "correlation": {"state": "unknown", "reason": "predicate query not retained"}})
    return result


# Last rung credit per ladder item, shown when the rung reopens so a reopen is explainable.
_LADDER_CREDIT: dict[str, dict[str, int]] = {}
_LADDER_CREDIT_ERRORS: dict[str, str] = {}


def _ladder_embodied(
    client: RconClient, surface: str, force: str, item: str,
    stock: Mapping[str, int],
) -> int:
    """`item` already crafted into later ladder rungs the world holds or has placed.

    The rung exists to feed the later rungs. Their crafts consume it, so a
    plain world count fell below target after each later craft and reopened
    the rung mid-ladder: reset-chest rung arm, 14 runs ending at C4, 124
    regressions all back to pipe, 428/679 plastic-bar choices blocked
    (rung-s76714 runner log 2384-2402: pumpjack loan cut off by pipe).
    """
    if item not in CHEMICAL_BOOTSTRAP_LADDER:
        return 0
    embodied = 0
    for rung in CHEMICAL_BOOTSTRAP_LADDER[CHEMICAL_BOOTSTRAP_LADDER.index(item) + 1:]:
        spec = LINE_RECIPES.get(rung) or {}
        per_craft = dict(zip(spec.get("ingredients", ()), spec.get("amounts", ()))).get(item, 0)
        if not per_craft:
            continue
        units = stock.get(rung, 0) + live_base.placed_entity_count(client, surface, force, rung)
        embodied += per_craft * math.ceil(units / max(1, spec.get("product_amount") or 1))
    return embodied


def _ladder_loan_draw(
    client: RconClient, surface: str, force: str, item: str,
) -> int:
    """`item` that active ladder-rung loans have requested for their own crafts.

    A later rung's loan draws its predecessor's stock into its requester and
    machine before crafting. That stock is still the ladder's. Without this
    credit, the drawn rung reopened and its handoff restored the later loan;
    recovery then returned the draw, which satisfied the rung again. The cycle
    repeated with no progress (reset cohort network-s76601: oil-refinery drew
    pipe 101 -> 81, six restores, stalled).

    The cell holds more than its request: the inserter loads the assembler and
    the requester refills. Credit what the cell physically holds when that is
    larger (opus-10h cohort 2 ladder arm: 24/25 pipe reopenings came during a
    later rung's first craft, network pipe 15-44 below target, s77209 100 -> 74).
    """
    drawn = 0
    for loan in active_bootstrap_loans(client, surface, force):
        recipe = loan.step_recipe
        if recipe not in CHEMICAL_BOOTSTRAP_LADDER or not loan.step_required_crafts:
            continue
        spec = LINE_RECIPES.get(recipe) or {}
        per_craft = dict(zip(
            spec.get("ingredients", ()), spec.get("amounts", ()),
        )).get(item, 0)
        if not per_craft:
            continue
        if _session_lever("loan_input_recovery"):
            try:
                counter = _bootstrap_loan_products_finished(client, surface, loan)
                if counter is None or recipe != loan.current_recipe:
                    continue
                row = _scoped_loan_inventory(client, surface, force, loan, counter, [item])["items"][item]
            except (ProductionPrerequisiteDeferred, OSError, RuntimeError, ValueError) as error:
                _LADDER_CREDIT_ERRORS[item] = f"{type(error).__name__}: {error}"[:120]
                continue
            # Assigned bot pickups can still be counted in stock. Only units
            # already at this owner contribute an additional ladder receipt.
            drawn += row["assembler_input"] + row["feeding"] + (
                row["requester"] if row["exclusive_request"] else 0
            )
            continue
        requested = per_craft * max(1, math.ceil(
            loan.step_required_crafts * (1 + _LOAN_REQUEST_HEADROOM_FRACTION),
        ))
        try:
            held = live_base.loan_cell_item_count(
                client, surface, loan.requester_position, loan.machine_position, item,
            )
        except Exception as error:  # noqa: BLE001 -- an unreadable cell keeps the planned credit
            _LADDER_CREDIT_ERRORS[item] = f"{type(error).__name__}: {error}"[:120]
            held = 0
        # The cell's input buffer and inserter hand hold at most a few crafts beyond the request;
        # anything more is stock left from the cell's original recipe, not drawn from the ladder.
        drawn += max(requested, min(held, requested + 3 * per_craft))
    return drawn


def _chemical_ladder_predecessors(item: str) -> tuple[str, ...]:
    if item == "steel-plate":
        # The beltless seed needs iron, not the oil district's pipe bootstrap.
        return ()
    if item in CHEMICAL_BOOTSTRAP_LADDER:
        stop = CHEMICAL_BOOTSTRAP_LADDER.index(item)
    elif item in {"battery", "processing-unit"}:
        stop = len(CHEMICAL_BOOTSTRAP_LADDER)
    else:
        return ()
    return CHEMICAL_BOOTSTRAP_LADDER[:stop]


def _funded_direct_ladder_batch_enabled() -> bool:
    config = active_session_config()
    return bool(config is not None and getattr(config, "funded_direct_ladder_batch", False))


def _funded_direct_ladder_bill(
    client: RconClient, surface: str, force: str, item: str, target: int,
) -> tuple[int, dict[str, int]] | None:
    """Return ``(crafts, direct_bill)`` when a finite mall batch's complete direct bill is spendable.

    A missing transitive chemical rung (e.g. ``plastic-bar`` behind stocked ``advanced-circuit``)
    is irrelevant when every direct ingredient for all remaining crafts toward ``target`` is
    provably spendable from transferable stock after pending ghosts, foreign reservations, and
    unclaimed dependency budget. Fails closed on fluid/non-assembler recipes, non-positive target
    or crafts, foreign ledger scope, or uncertain telemetry.
    """
    if item in CHEMICAL_BOOTSTRAP_LADDER or isinstance(target, bool) or not isinstance(target, int) or target < 1:
        return None
    spec = LINE_RECIPES.get(item)
    if (
        not spec
        or spec.get("machine") not in live_base.ASSEMBLER_TIERS
        or spec.get("fluid_ingredients")
        or not spec.get("set_recipe", True)
    ):
        return None
    ingredients = tuple(spec.get("ingredients", ()))
    amounts = tuple(spec.get("amounts", ()))
    if not ingredients or len(ingredients) != len(amounts):
        return None
    try:
        parsed_amounts = tuple(float(amount) for amount in amounts)
        product_amount = max(1, math.floor(float(spec.get("product_amount", 1))))
    except (TypeError, ValueError):
        return None
    if any(not math.isfinite(amount) or amount <= 0 for amount in parsed_amounts):
        return None
    try:
        transferable = live_base.transferable_items(client, surface, force)
        pending = live_base.pending_construction_items(client, surface, force)
    except (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError):
        return None
    if not isinstance(transferable, Mapping) or not isinstance(pending, Mapping):
        return None
    try:
        if any(isinstance(value, bool) or int(value) < 0 for value in pending.values()):
            return None
        raw_have = transferable.get(item, 0)
        if isinstance(raw_have, bool):
            return None
        have = int(raw_have)
        if have < 0:
            return None
        net: dict[str, int] = {}
        for name, count in transferable.items():
            if isinstance(count, bool):
                return None
            count_int = int(count)
            if count_int < 0:
                return None
            net[str(name)] = max(0, count_int - int(pending.get(name, 0)))
    except (TypeError, ValueError):
        return None
    remaining = target - have
    if remaining <= 0:
        return None
    ledger = _MATERIAL_RESERVATION_LEDGER
    if ledger is not None:
        if getattr(ledger, "surface", surface) != surface or getattr(ledger, "force", force) != force:
            return None
        try:
            spendable = ledger.preview_allocatable_stock(net, claimant=_material_project_id(item))
        except Exception:  # noqa: BLE001 -- uncertain reservation scope fails closed
            return None
    else:
        spendable = net
    crafts = math.ceil(remaining / product_amount)
    bill = {
        str(ingredient): math.ceil(amount * crafts)
        for ingredient, amount in zip(ingredients, parsed_amounts, strict=True)
    }
    try:
        for name, needed in bill.items():
            raw_available = spendable.get(name, 0)
            if isinstance(raw_available, bool) or int(raw_available) < needed:
                return None
    except (TypeError, ValueError):
        return None
    return crafts, bill


def _inspect_unfunded_ladder_ingredient(
    client: RconClient, surface: str, force: str, item: str, target: int = 1,
    *, allow_funded_direct: bool = True,
) -> tuple[str | None, tuple[str, int, dict[str, int]] | None]:
    """Return ``(blocking_rung, bypassed_direct_batch)`` in one capability pass."""
    if item in CHEMICAL_BOOTSTRAP_LADDER:
        return None, None
    oil_half = CHEMICAL_BOOTSTRAP_LADDER[
        CHEMICAL_BOOTSTRAP_LADDER.index("plastic-bar"):
    ]
    closure = _recipe_ingredient_closure(item)
    # Finite consumers can spend delivered seed intermediates without
    # asserting that the seed is a standing producer. Only the complete
    # direct ingredient bill authorizes this path; one arbitrary unit cannot.
    spec = LINE_RECIPES.get(item, {})
    amounts = dict(zip(spec.get("ingredients", ()), spec.get("amounts", ()), strict=True))
    stocked = None
    direct_bill_checked = False
    direct_bill: tuple[int, dict[str, int]] | None = None
    bypassed: tuple[str, int, dict[str, int]] | None = None
    for rung in oil_half:
        if rung not in closure:
            continue
        if rung in amounts:
            if stocked is None:
                stocked = _transferable_or_available_stock(client, surface, force)
            crafts = math.ceil(max(0, target - stocked.get(item, 0)) / max(1, spec.get("product_amount", 1)))
            if stocked.get(rung, 0) >= math.ceil(crafts * amounts[rung]):
                continue
        try:
            started = _chemical_capability_started(client, surface, force, rung)
        except Exception as error:
            raise ProductionPrerequisiteDeferred(
                f"{item} waits for a valid production observation of {rung}",
                code="capability_observation_wait", state="supply_wait",
                details={"item": item, "prerequisite": rung},
            ) from error
        if not started:
            if (
                allow_funded_direct
                and rung not in amounts
                and _funded_direct_ladder_batch_enabled()
            ):
                if not direct_bill_checked:
                    direct_bill = _funded_direct_ladder_bill(
                        client, surface, force, item, target,
                    )
                    direct_bill_checked = True
                if direct_bill is not None:
                    if bypassed is None:
                        bypassed = (rung, direct_bill[0], direct_bill[1])
                    continue
            return rung, None
    return None, bypassed


def _unfunded_ladder_ingredient(
    client: RconClient, surface: str, force: str, item: str, target: int = 1,
) -> str | None:
    """First unstarted chemical rung in `item`'s recipe closure.

    Mall batches for items whose advanced chemical ingredients cannot exist
    yet (no producer, no stock, upstream cell unbuilt) spin borrow/restore
    cycles forever: every pass serves them, nothing can be made (2026-09-05:
    bulk-inserter waited 500s on advanced circuits while plastic-bar was not
    even sited). Only the oil-gated half of the ladder gates: early rungs
    (pipe through pumpjack) have dedicated establishment flows that the
    batch path actively drives, so parking on them would just idle. Ladder
    rungs establish themselves and are never gated; everything else parks
    until its rung flows. A few held advanced ingredients do not establish
    their production capability. Unknown telemetry defers admission rather
    than authorizing a downstream batch blindly.
    """
    rung, _ = _inspect_unfunded_ladder_ingredient(
        client, surface, force, item, target, allow_funded_direct=True,
    )
    return rung


def _strict_unfunded_ladder_ingredient(
    client: RconClient, surface: str, force: str, item: str, target: int = 1,
) -> str | None:
    rung, _ = _inspect_unfunded_ladder_ingredient(
        client, surface, force, item, target, allow_funded_direct=False,
    )
    return rung


def _funded_direct_ladder_blocks_promotion(
    client: RconClient, surface: str, force: str, item: str, target: int,
) -> bool:
    """Keep a borrowed cell finite instead of promoting while a chemical rung is unstarted."""
    if not _funded_direct_ladder_batch_enabled():
        return False
    try:
        return _strict_unfunded_ladder_ingredient(client, surface, force, item, target) is not None
    except Exception:  # noqa: BLE001 -- uncertain capability never promotes a borrowed cell
        return True


def _missing_chemical_ladder_predecessor(
    client: RconClient, surface: str, force: str, item: str, *, bridge: object | None = None,
) -> str | None:
    predecessors = _chemical_ladder_predecessors(item)
    for predecessor in predecessors:
        if not _chemical_capability_started(
            client, surface, force, predecessor,
            **({"bridge": bridge} if bridge is not None else {}),
        ):
            operation_facts.record("chemical_ladder_selection", item=item, selected=predecessor,
                                   predecessors=predecessors, surface=surface, force=force)
            return predecessor
    operation_facts.record("chemical_ladder_selection", item=item, selected=None,
                           predecessors=predecessors, surface=surface, force=force)
    return None


def _ladder_stock_covered_target(
    client: RconClient, surface: str, force: str, item: str, target: int,
) -> int | None:
    """ops_partial_stocked_ladder_batch: the finite target that stocked unstarted rungs fully cover.

    ``_unfunded_ladder_ingredient`` admits a batch only when stock covers every craft. Live
    s206159 held 5 advanced circuits against a 6-chest passive-provider-chest target, so the
    whole batch parked on the AC rung while the AC cell's own bill waited for one of those chests.
    Returns a target above current stock that every unstarted direct rung covers, or None.
    """
    config = active_session_config()
    if not (config and config.partial_stocked_ladder_batch) or item in CHEMICAL_BOOTSTRAP_LADDER:
        return None
    spec = LINE_RECIPES.get(item, {})
    amounts = dict(zip(spec.get("ingredients", ()), spec.get("amounts", ()), strict=True))
    per = max(1, spec.get("product_amount", 1))
    stocked = _transferable_or_available_stock(client, surface, force)
    have = int(stocked.get(item, 0))
    crafts = math.ceil(max(0, target - have) / per)
    oil_half = CHEMICAL_BOOTSTRAP_LADDER[CHEMICAL_BOOTSTRAP_LADDER.index("plastic-bar"):]
    for rung in oil_half:
        if rung not in amounts or amounts[rung] <= 0:
            continue
        covered = int(stocked.get(rung, 0) // amounts[rung])
        if covered >= crafts:
            continue
        try:
            if _chemical_capability_started(client, surface, force, rung):
                continue
        except Exception:  # noqa: BLE001 -- unknown capability keeps the refusal
            return None
        crafts = covered
    clamped = have + crafts * per
    if crafts < 1 or clamped >= target:
        return None
    # A rung outside the direct bill still parks the batch.
    if _strict_unfunded_ladder_ingredient(client, surface, force, item, clamped) is not None:
        return None
    return clamped


def _pending_startup_dependencies(
    client: RconClient, surface: str, force: str,
) -> tuple[str, ...]:
    """Required startup cells that still need a finite kit logistic chest.

    The long-handed dense support and the core logistic-chest producers come
    straight from the recipe catalog and the live producer state, never a
    coordinate.  Chemical rungs count only when they will build a dedicated
    cell: before the independent mall they borrow an existing cell and consume
    no new chest.
    """
    pending: list[str] = []
    if (
        "long-handed-inserter" in LINE_RECIPES
        and not _production_started(
            client, surface, force, "long-handed-inserter",
        )
    ):
        pending.append("long-handed-inserter")
    for item in sorted(_CORE_MALL_RECIPE_ITEMS):
        if (
            item in LINE_RECIPES
            and not _production_started(client, surface, force, item)
        ):
            pending.append(item)
    for rung in CHEMICAL_BOOTSTRAP_LADDER:
        if rung not in LINE_RECIPES:
            continue
        if _chemical_capability_started(client, surface, force, rung):
            continue
        if _chemical_uses_rotating_batch(client, surface, force, rung):
            continue
        pending.append(rung)
    return tuple(pending)


def _refresh_logistic_chest_budget(
    client: RconClient, surface: str, force: str,
    ledger: MaterialReservationLedger | None,
    emit: Callable[[str], None] | None = None,
    *, prospective: bool = True,
) -> None:
    """Hold finite kit chests for required startup dependencies this pass.

    The hold is derived prospectively from each dependency's own recipe bill
    and released as soon as the dependency is established, so it never blocks
    production indefinitely and never steals an existing reservation.

    ``prospective=False`` keeps only explicit fences (the plastic output
    packet). The prospective hold assumes the fixed stage order builds those
    dependencies next; a chooser that does not can deadlock behind it (C39
    smoke 2026-10-26: all 7 kit chests held from +3 s, so foundations and early
    mall cells refused for 18,000 ticks).
    """
    if ledger is None or not hasattr(client, "command"):
        return
    try:
        pending = (
            _pending_startup_dependencies(client, surface, force)
            if prospective else ()
        )
        plan = plan_dependency_chest_budget(
            pending,
            bill_for=lambda item: compact_mall_project_bill(item),
            project_id_for=_material_project_id,
        )
    except Exception as error:  # advisory hold must never crash a control pass
        if emit is not None:
            emit(f"  LOGISTIC CHEST BUDGET: skipped this pass ({error})")
        return
    before = (dict(ledger.dependency_budget), ledger.dependency_claimants)
    targets, claimants = dict(plan.targets), plan.claimants
    # The existing plastic packet fence is an explicit dependency intent too.
    # Its chest must survive whole-bill-first allocation as the packet expands.
    if ledger.project_is_active(_PLASTIC_OUTPUT_PACKET) and _PLASTIC_OUTPUT_PACKET not in claimants:
        for item, count in _PLASTIC_OUTPUT_RESERVE.items():
            targets[item] = targets.get(item, 0) + count
        claimants = (*claimants, _PLASTIC_OUTPUT_PACKET)
    ledger.set_dependency_budget(targets, claimants=claimants)
    if emit is not None and (
        dict(ledger.dependency_budget), ledger.dependency_claimants
    ) != before:
        if ledger.dependency_budget:
            emit(
                "  LOGISTIC CHEST BUDGET: holding "
                + ", ".join(
                    f"{item}={count}"
                    for item, count in sorted(ledger.dependency_budget.items())
                )
                + " for " + ", ".join(ledger.dependency_claimants)
            )
        else:
            emit(
                "  LOGISTIC CHEST BUDGET: released; startup dependencies "
                "are established"
            )


def _defer_steel_blocked_loan(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    reference_point: Point, emit: Callable[[str], None],
) -> bool:
    """Release a loan that cannot advance until the steel starter exists.

    `pipe` is first in the chemical capability ladder, but it is not an input
    to the dedicated steel furnace.  Letting that capability ordering hold an
    AM2 loan which is itself missing steel creates a circular cell handoff.
    Restoring the blocked loan is safe: it has no path to its target until the
    independent, material-funded steel conversion starts.
    """
    for loan in active_bootstrap_loans(client, surface, force):
        if loan.target_item == "steel-plate":
            continue
        try:
            if "steel-plate" not in _loan_blocked_inputs(
                client, surface, force, loan,
            ):
                continue
            if not _loan_yield_verified(client, surface, force, loan, "steel-plate"):
                continue
        except Exception:
            continue
        _restore_bootstrap_loan(
            client, bridge, surface, force, loan, emit,
            reference_point=reference_point,
            reason=(
                "yielding to the independent steel starter required by its "
                "current recipe"
            ),
        )
        emit(
            f"  STEEL STARTER PRIORITY: deferred {loan.target_item} at "
            f"{loan.machine_position}; pipe does not gate its steel prerequisite"
        )
        return True
    return False


def _chemical_rung_facts(
    client: RconClient, surface: str, force: str, item: str, rung: str,
    predecessors: Sequence[str], *, credit: Mapping[str, int] | None = None,
) -> dict:
    """Read-only prerequisite facts for the missing rung that blocks ``item``.

    ``completion`` says what closes the rung: "stock" when held or batch units
    count (the batch target is then a stock cutoff), "capability" when only a
    producer that has run counts, so stock at the target does not close it.
    """
    mode = _chemical_rung_credit_mode(client, surface, force, rung)
    return {
        "target_item": item, "rung": rung,
        "ladder_index": CHEMICAL_BOOTSTRAP_LADDER.index(rung),
        "rungs_required": len(predecessors),
        "ladder_length": len(CHEMICAL_BOOTSTRAP_LADDER),
        "batch_target": _CHEMICAL_BATCH_TARGETS.get(rung),
        "rotating_batch": mode == "rotating",
        "completion": "capability" if mode is None else "stock",
        "credit": dict(credit) if credit else None,
    }


def preview_chemical_ladder_next(
    client: RconClient, surface: str, force: str, target_item: str,
) -> dict:
    """The next missing chemical-ladder rung before ``target_item``, with its prerequisite facts.

    Pure: it reads the world only -- no placement, loan, reservation or
    recursion -- and leaves the rung-credit caches as it found them, so the
    deterministic ladder step that may follow reports its own credit.
    ``rung`` is None when nothing on the ladder blocks the item.
    """
    credit_before, errors_before = dict(_LADDER_CREDIT), dict(_LADDER_CREDIT_ERRORS)
    try:
        predecessors = () if target_item == "steel-plate" else _chemical_ladder_predecessors(target_item)
        rung = (
            _missing_chemical_ladder_predecessor(client, surface, force, target_item)
            if predecessors else None
        )
        facts: dict = {"target_item": target_item, "rung": rung, "predecessors": list(predecessors)}
        if rung is not None:
            facts.update(_chemical_rung_facts(
                client, surface, force, target_item, rung, predecessors,
                credit=_LADDER_CREDIT.get(rung),
            ))
        return facts
    finally:
        _LADDER_CREDIT.clear()
        _LADDER_CREDIT.update(credit_before)
        _LADDER_CREDIT_ERRORS.clear()
        _LADDER_CREDIT_ERRORS.update(errors_before)


def _ensure_chemical_ladder_predecessor(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    item: str, reference_point: Point, emit: Callable[[str], None],
) -> None:
    """Advance at most one missing rung before constructing `item`.

    With ``expose_chemical_ladder_rungs`` the rung is not advanced here: a
    typed ``chemical_rung_required`` deferral names it, so the caller chooses
    whether to produce it instead of this step starting a loan or recursing.
    """
    if item == "steel-plate":
        _defer_steel_blocked_loan(client, bridge, surface, force, reference_point, emit)
        return
    predecessors = _chemical_ladder_predecessors(item)
    if not predecessors:
        return
    predecessor = _missing_chemical_ladder_predecessor(
        client, surface, force, item, bridge=bridge,
    )
    if predecessor is None:
        return
    stop = len(predecessors)
    if predecessor is not None:
        target = _CHEMICAL_BATCH_TARGETS.get(predecessor)
        credit = _LADDER_CREDIT.pop(predecessor, None)
        error = _LADDER_CREDIT_ERRORS.pop(predecessor, None)
        emit(
            f"  CHEMICAL LADDER: {item} waits at {predecessor} "
            f"({stop}/{len(CHEMICAL_BOOTSTRAP_LADDER)} rungs required)"
            + (f"; held {sum(credit.values())}/{target} = "
               + " + ".join(f"{k} {v}" for k, v in credit.items()) if credit and target else "")
            + (f"; loan cell unreadable: {error}" if error else "")
        )
        if _session_lever("expose_chemical_ladder_rungs"):
            emit(
                f"  CHEMICAL RUNG REQUIRED: {item} needs {predecessor} established "
                "first; no hidden rung loan or recursion"
            )
            raise ProductionPrerequisiteDeferred(
                f"chemical ladder rung {predecessor} is required before {item}",
                code="chemical_rung_required",
                state="supply_wait",
                details={
                    "target": item,
                    **_chemical_rung_facts(
                        client, surface, force, item, predecessor, predecessors,
                        credit=credit,
                    ),
                    "required": target,
                },
            )
        if target is not None and _chemical_uses_rotating_batch(
            client, surface, force, predecessor,
        ):
            remedy = _start_bootstrap_loan(
                client, bridge, surface, force, predecessor, target,
                reference_point, emit,
            )
            if remedy is None:
                # An empty borrower pool is a supply_wait, not a terminal bug:
                # the same contract FIX-0001 established for the rationed mall
                # (run 4, 2026-09-17: 4/4 cap committed and the pipe rung killed
                # the run instead of parking). Park and retry through the
                # queued-demand paths while the mall reclaims a cell.
                emit(
                    f"  CHEMICAL LADDER BORROW RETRY: no borrowable "
                    f"assembler is free for {predecessor}; parking the rung "
                    "and retrying after re-observation"
                )
                raise ProductionPrerequisiteDeferred(
                    f"chemical ladder cannot borrow a mall cell for "
                    f"{predecessor}; retrying after re-observation",
                    code="chemical_ladder_borrow_deferred",
                    state="supply_wait",
                    details={"item": item, "predecessor": predecessor},
                )
            raise ProductionPrerequisiteDeferred(
                remedy,
                code="chemical_capability_batch",
                state="supply_wait",
                details={
                    "target": item, "rung": predecessor,
                    "required_stock": target,
                },
            )
        ensure_produced(
            client, bridge, surface, force, predecessor, reference_point, emit,
            upgrade_bootstrap=False, stock_target=max(1, target or 1),
            allow_promotion=False,
        )
        raise ProductionPrerequisiteDeferred(
            f"chemical ladder is establishing {predecessor} before {item}",
            code="chemical_capability_wait",
            state="producing",
            details={"target": item, "rung": predecessor},
        )


#: Ceiling on one advanced-circuit seed: a bounded loan, not standing production.
ADVANCED_CIRCUIT_SEED_MAX = 12


def _advanced_circuit_seed_target(stock: Mapping[str, int], requested: int) -> int:
    """Seed level that funds the open bills blocked on advanced circuits.

    The circuit cell's own bill (and its long-handed-inserter cell's) needs
    passive-provider chests, whose recipe needs advanced circuits. A one-circuit
    seed paid for one chest, so the chest batch parked on its unfunded rung
    (cohort 11: 18 runs, up to 225 handoffs each). The level is the circuits
    in active owned bills plus the circuits for every circuit-made item those
    bills are short of, from the real recipes, bounded.
    """
    ledger = _MATERIAL_RESERVATION_LEDGER
    if ledger is None:
        return requested
    needed = ledger.required_stock("advanced-circuit")
    for item, spec in LINE_RECIPES.items():
        amounts = dict(zip(spec.get("ingredients", ()), spec.get("amounts", ()), strict=True))
        if "advanced-circuit" not in amounts or item == "advanced-circuit":
            continue
        short = ledger.required_stock(item) - int(stock.get(item, 0))
        if short > 0:
            crafts = math.ceil(short / max(1, spec.get("product_amount", 1)))
            needed += crafts * int(amounts["advanced-circuit"])
    return max(requested, min(ADVANCED_CIRCUIT_SEED_MAX, needed))


def _bootstrap_advanced_circuit_batch(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    target: int, reference_point: Point, emit: Callable[[str], None],
) -> None:
    """Seed a bill in an existing cell, without buying chests with circuits.

    The chemical ladder is checked by ensure_produced before this operation.
    Existing loan tags, bounded craft gates and restoration own the lifecycle;
    this operation adds no geometry, items or standing reserve.
    """
    if not hasattr(client, "command"):
        return
    own = next((loan for loan in active_bootstrap_loans(client, surface, force)
                if loan.target_item == "advanced-circuit"), None)
    if own is None and _production_started(client, surface, force, "advanced-circuit"):
        return
    stock = _transferable_or_available_stock(client, surface, force)
    target = _advanced_circuit_seed_target(stock, target)
    if own is not None and _session_lever("loan_input_recovery"):
        usable, _ = _loan_stock_scopes(client, surface, force, own, stock)
        remedy = _submit_bootstrap_loan(
            client, bridge, surface, force, own, emit, reference_point=reference_point,
        )
        if usable.get("advanced-circuit", 0) >= target:
            return
        raise ProductionPrerequisiteDeferred(
            remedy, code="temporary_mall_batch", state="supply_wait",
            details={"item": "advanced-circuit", "target": target,
                     "available_stock": usable.get("advanced-circuit", 0)},
        )
    if stock.get("advanced-circuit", 0) >= target:
        if own is not None:
            _restore_bootstrap_loan(client, bridge, surface, force, own, emit,
                                    reference_point=reference_point,
                                    reason="advanced-circuit bill delivered")
        return
    remedy = _start_bootstrap_loan(
        client, bridge, surface, force, "advanced-circuit", target,
        reference_point, emit, spare_target_count=target,
    )
    raise ProductionPrerequisiteDeferred(
        remedy or "advanced-circuit seed waits for an eligible existing mall cell",
        code="temporary_mall_batch" if remedy else "rationed_mall_borrow_deferred",
        state="supply_wait", details={"item": "advanced-circuit", "target": target,
                                     "available_stock": stock.get("advanced-circuit", 0)},
    )


def _request_shared_intermediate(client, bridge, surface, force, item, reference_point, emit, minimum_machines):
    from orchestrator.stage_recovery import shared_intermediate_submission, reconcile_shared_intermediate

    if not supports_shared_intermediate(item):
        raise ProductionPrerequisiteDeferred(
            f"{item} has no supported single-input shared row", code="intermediate_line_topology_wait",
            state="supply_wait", details={"item": item},
        )
    count = max(1, minimum_machines)
    submission = shared_intermediate_submission(bridge, surface, force, item)
    if submission is None:
        plan = _LinePlan(existing=None, spec=LINE_RECIPES[item], production_target=1,
                         mall_storage_limit=1, fill_provider=False, mall_request_multiplier=None,
                         demand=0.0, saturated=False, promoted_count=count, promote_to_line=True, at_size=False)
        try:
            _build_assembled_stage(client, bridge, surface, force, item, reference_point, emit, plan, None,
                                   upgrade_bootstrap=True, require_shared_line=True)
        except WorkStateSignal as error:
            submission = shared_intermediate_submission(bridge, surface, force, item)
            if submission is not None:
                error.details["layout_sha256"] = submission[0]
            if error.code in {"untyped_stuck", "belt_bridge_unroutable"}:
                raise ProductionPrerequisiteDeferred(
                    str(error), code="intermediate_line_planning_wait" if submission is None else
                    "intermediate_line_supply_wait", state="supply_wait",
                    details={**error.details, "item": item, "cause": error.code},
                ) from error
            raise
        submission = shared_intermediate_submission(bridge, surface, force, item)
    if submission is None:
        raise ProductionPrerequisiteDeferred(
            f"{item} shared row waits for its upstream source", code="intermediate_line_source_wait",
            state="supply_wait", details={"item": item, "ingredient": LINE_RECIPES[item]["ingredients"][0]},
        )
    return reconcile_shared_intermediate(client, surface, force, item, count, submission, bridge=bridge, emit=emit)


def _open_gated_managed_producer(client, bridge, surface, force, item, emit) -> None:
    """Opt-in (ops_verify_managed_ac_live): a cached producer held at zero crafts by its own gate is not live.

    A new cell's stock gate can close at the current network count, while the chemical ladder waits
    for that cell's first craft before it opens the bills that would raise the gate. Open the gate
    one unit above the count the gate reads; the raised floor holds until the craft proves the rung.
    """
    if _production_started(client, surface, force, item, bridge=bridge):
        return
    spec = LINE_RECIPES[item]
    line = live_base.find_line(client, surface, force, item, spec["machine"])
    positions = _unborrowed_recipe_positions(client, surface, force, line) if line is not None else ()
    statuses = live_base.entity_statuses(client, surface, positions) if positions else {}
    gated = tuple(p for p in positions if statuses.get(tuple(p)) == "disabled_by_control_behavior")
    # A dedicated science machine's gate is not this producer's to open.
    gated = _mall_gate_positions(bridge, surface, force, gated)
    if not gated:
        return  # Starved or missing producers keep the legacy cached answer.
    stock = live_base.network_item_count(client, surface, force, gated[0], item)
    if stock is None:
        return
    target = stock + 1
    key = (surface, force, item)
    _RAISED_STOCK_GATE_FLOORS[key] = max(_RAISED_STOCK_GATE_FLOORS.get(key, 0), target)
    _configure_owned_mall_gate(client, bridge, surface, force, item,
                               replace(line, machine_positions=gated), spec, target, emit)
    emit(f"  MANAGED PRODUCER GATED (ops_verify_managed_ac_live): {item} at {gated[0]} has 0 crafts and is "
         f"disabled by its stock gate at network stock {stock}; opening the gate through {target}")
    raise ProductionPrerequisiteDeferred(
        f"cached {item} producer at {gated[0]} has not crafted; its stock gate now opens through {target}",
        code="managed_producer_first_craft", state="producing",
        details={"item": item, "machines": [list(p) for p in gated], "network_stock": stock,
                 "gate_target": target, "cached_output": list(MANAGED_INTERMEDIATE_SOURCES.get(item) or ())},
    )


def ensure_produced(
    client: RconClient, bridge: GameBridge, surface: str, force: str, item: str,
    reference_point: Point, emit: Callable[[str], None], *,
    upgrade_bootstrap: bool = True, stock_target: int = 1,
    minimum_machines: int = 1, allow_promotion: bool = True,
    stock_gate_target: int | None = None, storage_limit: int | None = None,
    fill_provider: bool = False, blocking_stock_target: int | None = None,
    temporary_mall: bool = False, zero_provider: bool = False,
    machine_cap: int | None = None, promote_steel: bool = False,
    shared_line: bool = False, dedicated_positions: frozenset[Point] = frozenset(),
    own_loan_only: bool = False,
    reuse_standing: bool = False,
) -> Point | None:
    """Returns the item's real output chest position if it's already producing;
    otherwise builds exactly ONE missing stage (the deepest unmet ingredient
    first) and returns None so the caller re-surveys and calls again."""
    if shared_line:
        return _request_shared_intermediate(client, bridge, surface, force, item, reference_point, emit,
                                            minimum_machines)
    if item == "steel-plate" or "steel-plate" in LINE_RECIPES.get(item, {}).get("ingredients", ()):
        _refeed_starved_steel_seed(client, bridge, surface, force, emit)
    if item == "steel-plate":
        _repair_steel_seed_outlet(client, bridge, surface, force, emit)  # Before any seed credit below.
    from orchestrator.mall_construction import resume_for_item, resume_managed_paired_mall
    if resume_managed_paired_mall(client, bridge, surface, force, item, reference_point, bring_stage_up, emit) is not None:
        return None
    resume_for_item(client, bridge, surface, force, item, reference_point, emit)
    # Laya's explicit promotion request (steel_demand_unlocks_promotion only) never falls back silently.
    promote_typed = promote_steel and item == "steel-plate" and _session_lever("steel_demand_unlocks_promotion")
    if item == "steel-plate" and (allow_promotion or promote_steel) and hasattr(client, "command") and (
        _power_generation_capability_started(client, surface, force)
        or _steel_demand_unlocks_promotion(client, surface, force, stock_target, emit, refuse_typed=promote_typed)
    ):
        promoted = _promote_compact_steel(client, bridge, surface, force, reference_point, emit)
        if promoted is not None:
            MANAGED_INTERMEDIATE_SOURCES[item] = promoted
        elif promote_typed:
            raise ProductionPrerequisiteDeferred(
                "steel district promotion has no compact seed record to promote",
                code="steel_promotion_no_seed", state="planned")
    if item in MANAGED_INTERMEDIATE_SOURCES:
        config = active_session_config()
        if (config and config.verify_managed_ac_live and item == "advanced-circuit"
                and hasattr(client, "command")):
            _open_gated_managed_producer(client, bridge, surface, force, item, emit)
        if not upgrade_bootstrap:
            _refresh_owned_standing_gates(client, bridge, surface, force, emit, requested={item: stock_target})
        _complete_material_producer(item)
        return MANAGED_INTERMEDIATE_SOURCES[item]
    active_ac_seed = (
        item == "advanced-circuit" and _session_lever("loan_input_recovery") and hasattr(client, "command")
        and any(loan.target_item == item for loan in active_bootstrap_loans(client, surface, force))
    )
    if not active_ac_seed:
        _ensure_chemical_ladder_predecessor(
            client, bridge, surface, force, item, reference_point, emit,
        )
    if item == "advanced-circuit":
        _bootstrap_advanced_circuit_batch(
            client, bridge, surface, force, max(1, stock_target), reference_point, emit,
        )
    if item == "steel-plate":
        minimum_machines = max(minimum_machines, STEEL_BASELINE_FURNACES)
    if item == "copper-cable" and not reuse_standing:
        if _copper_cable_consumers_active(client, surface, force):
            minimum_machines = max(minimum_machines, 2)
    if item == "fast-transport-belt":
        if not _electric_furnace_producer_started(client, surface, force):
            emit(
                "  FAST BELT GATE: postponing fast belts until the "
                "electric-furnace producer is working; use regular belts or "
                "remaining fast-belt stock for bootstrap routes"
            )
            raise ProductionPrerequisiteDeferred(
                "fast-transport-belt waits for electric-furnace production"
            )
        iron_furnaces, iron_drills = _iron_capacity_for_fast_belts(
            client, surface, force,
        )
        if not _fast_belt_iron_capacity_met(client, surface, force, iron_furnaces, iron_drills):
            emit(
                f"  FAST BELT GATE: waiting for iron capacity {iron_furnaces}/"
                f"{_FAST_BELT_IRON_CAPACITY} furnaces and {iron_drills}/"
                f"{_FAST_BELT_IRON_CAPACITY} drills before producing fast belts"
            )
            _extraction_gate_substitution(
                client, bridge, surface, force, reference_point, emit,
                gate="fast_belt_capacity", extraction="iron-plate", target_item=item,
                measured=min(iron_furnaces, iron_drills), required=_FAST_BELT_IRON_CAPACITY,
                furnaces=iron_furnaces, drills=iron_drills,
            )
            raise ProductionPrerequisiteDeferred(
                "fast-transport-belt is gated until iron reaches 24 furnaces and drills"
            )
    if item == "coal":
        return ensure_coal_mine(
            client, bridge, surface, force, reference_point, bring_stage_up, emit,
        )
    if item in {"plastic-bar", "sulfur"}:
        outputs = ensure_oil_cell(
            client, bridge, surface, force, reference_point,
            bring_stage_up, emit, target_output=item,
        )
        return outputs[item] if outputs else None
    if item == "sulfuric-acid":
        return ensure_sulfuric_acid_cell(
            client, bridge, surface, force, reference_point,
            bring_stage_up, emit,
        )
    if item == "battery":
        return ensure_battery_cell(
            client, bridge, surface, force, reference_point,
            bring_stage_up, emit,
        )
    if item not in LINE_RECIPES:
        raise StuckError(f"No recipe knowledge for {item!r} -- add it to planners/recipe_data.py "
                          "before asking the builder to produce it")
    if item == "steel-chest" and upgrade_bootstrap:
        # Steel chests only seed the logistic-chest capability before the core
        # mall exists. A generic conversion line defaults to two assemblers
        # and rate-sizes five requester feeders for this recipe, which is
        # wasteful for a one-chest seed and can never be a mall expansion
        # decision. Route early requests through the compact/loan path; once
        # plastic is live it may allocate a normal permanent cell.
        upgrade_bootstrap = False
        temporary_mall = True
    if (
        _session_lever("ac_consumer_batch")
        and upgrade_bootstrap
        and item in _AC_CONSUMER_BATCH_ITEMS
        and not _independent_mall_ready(client, surface, force)
        and _transferable_or_available_stock(client, surface, force).get(item, 0)
        < max(1, stock_target)
    ):
        # Lever D: the consumer is a finite borrowed-cell batch, not a standing cell.
        if item not in _AC_CONSUMER_BATCH_ANNOUNCED:
            _AC_CONSUMER_BATCH_ANNOUNCED.add(item)
            emit(
                f"  AC CONSUMER BATCH (ops_ac_consumer_batch): {item} is made as a "
                "finite borrowed-cell batch instead of a standing consumer cell"
            )
        upgrade_bootstrap = False
    temporary_precore = False
    # An acknowledged dedicated row serves a belt consumer. The explicit mall
    # stock request can build its own compact cell without servicing that consumer's loan.
    if not upgrade_bootstrap and not dedicated_positions and not reuse_standing:
        temporary_precore = _is_pre_core_temporary_mall_item(
            client, surface, force, item,
        )
        census = _StandingProducerCensus(client, surface, force)
        post_ac_finite = (
            not temporary_precore
            and _is_post_ac_finite_batch_item(client, surface, force, item, census=census)
        )
        if temporary_mall or temporary_precore or post_ac_finite:
            rejected_slot: dict[str, object] = {}
            if _rationed_mall_batch(
                client, bridge, surface, force, item, max(1, stock_target),
                reference_point, emit, force_temporary=temporary_mall, rejected_slot=rejected_slot,
                **({"post_ac_fallback": True, "census": census} if post_ac_finite else {}),
            ):
                raise ProductionPrerequisiteDeferred(
                    f"{item} is being made as a temporary bootstrap mall batch",
                    code="temporary_mall_batch",
                    state="supply_wait",
                    details={"item": item, "target": max(1, stock_target),
                             **({"standing_slot_claim": rejected_slot} if rejected_slot else {})},
                )
        if temporary_precore:
            temporary_target = _rationed_mall_spare_target(
                client, surface, force, item, max(1, stock_target),
            )
            stock_target = max(stock_target, temporary_target)
            storage_limit = min(
                storage_limit if storage_limit is not None else temporary_target,
                temporary_target,
            )
            stock_gate_target = max(
                stock_gate_target or 0, temporary_target,
            )
            fill_provider = False
    if not upgrade_bootstrap and _MATERIAL_RESERVATION_LEDGER is not None:
        loan_wait = _service_bootstrap_loan(
            client, bridge, surface, force, item, reference_point, emit,
            **({"own_only": True} if own_loan_only else {}),
        )
        if loan_wait is not None:
            raise ProductionPrerequisiteDeferred(loan_wait)
    if (
        item == "pipe"
        and not upgrade_bootstrap
        and not dedicated_positions
        and not _pipe_is_temporary_batch(client, surface, force)
        and live_base.find_line(
            client, surface, force, item, LINE_RECIPES[item]["machine"],
        ) is None
    ):
        target = max(stock_target, _CHEMICAL_BATCH_TARGETS["pipe"])
        pipe_donors = _pipe_conversion_donors(client, surface, force, bridge=bridge)
        remedy = _start_bootstrap_loan(
            client, bridge, surface, force, item, target,
            reference_point, emit,
            spare_target_count=target,
            allowed_original_recipes=pipe_donors,
            allow_shared_provider=True,
            require_stocked_original=True,
        ) if pipe_donors else None
        if remedy is not None:
            raise ProductionPrerequisiteDeferred(
                remedy,
                code="pipe_permanent_slot_conversion",
                state="constructing",
                details={"target_stock": target},
            )
        if not _quota_aware_loan_borrow_enabled():
            stock = live_base.available_items(client, surface, force)
            raise StuckError(
                "permanent pipe mall needs one stocked demand slot to convert, "
                "but no eligible slot is currently releasable",
                code="pipe_permanent_slot_unavailable",
                classification="intended_difficulty",
                state="supply_wait",
                details={
                    "eligible_recipes": sorted(pipe_donors),
                    "stocked_eligible_recipes": sorted(
                        recipe for recipe in pipe_donors
                        if stock.get(recipe, 0) > 0
                    ),
                },
            )
        # No donor the quota guard would convert: the pipe rung needs a real
        # producer, so open the standing pipe cell every other item gets once
        # advanced circuits release independent cells.
        emit("  PIPE DONOR PARITY (ops_quota_aware_loan_borrow): no borrowable pipe donor is above its "
             "protected standing quota; opening a standing pipe cell instead of converting one")
    if (
        item == "automation-science-pack"
        and not _metal_starter_transition_complete(client, surface, force)
        and live_base.find_line(
            client, surface, force, item, LINE_RECIPES[item]["machine"],
        ) is None
    ):
        _ensure_automation_science_transition(
            client, bridge, surface, force, reference_point, emit,
        )
    # A standing cell with no named gate gets the demand-derived default -- except the
    # gear/cable anchors, whose None means "own-chest cap only" (produce_to_demand and
    # production prep pass None on purpose). A network gate at the bare reserve stopped
    # both anchors at ~24/~92 and C1's per-second goals never registered (merge smoke 2026-11-17).
    if (stock_gate_target is None and not upgrade_bootstrap and item not in _MALL_RECIPE_ANCHORS
            and str(LINE_RECIPES[item]["machine"]).startswith("assembling-machine")
            and session_semantics.uses_main_behavior("standing_network_gates")):
        stock_gate_target = _standing_mall_stock_target(client, surface, force, item, stock_target)
    stock_gate_target = _effective_mall_stock_gate(
        client, surface, force, item,
        upgrade_bootstrap=upgrade_bootstrap,
        requested=stock_gate_target,
    )
    if stock_gate_target is not None and not upgrade_bootstrap:
        _MALL_STOCK_GATE_FLOORS.setdefault((surface, force, item), stock_gate_target)
    plan = _plan_line(
        client, surface, force, item, emit,
        upgrade_bootstrap=upgrade_bootstrap, stock_target=stock_target,
        minimum_machines=minimum_machines, allow_promotion=allow_promotion and not reuse_standing,
        storage_limit=storage_limit, fill_provider=fill_provider,
        shared_provider=False,
        **({"dedicated_positions": dedicated_positions} if dedicated_positions else {}),
    )
    # A named stock request can recover its old producer before opening a new cell.
    if (reuse_standing or own_loan_only) and plan.existing is None:
        _reclaim_starved_standing_cell(client, bridge, surface, force, item, stock_target, reference_point, emit,
                                       dedicated_positions)
    # A science assembler feeds its belt, not the logistics network. Its
    # presence must not prevent a finite order using a separate mall loan.
    config = active_session_config()
    if (config and config.dedicated_mall_batch and dedicated_positions and own_loan_only
            and not reuse_standing and plan.existing is None
            and _waiting_for_mall_outlet(_MATERIAL_RESERVATION_LEDGER, item, surface, force)
            and _is_pre_core_temporary_mall_item(client, surface, force, item)):
        emit(f"  FINITE MALL: {item} outlet unfunded, checking existing cells for {stock_target}")
        if _rationed_mall_batch(client, bridge, surface, force, item, stock_target,
                                reference_point, emit, reuse_only=True):
            raise ProductionPrerequisiteDeferred(
                f"{item} is replenishing from a finite mall loan",
                code="temporary_mall_batch", state="supply_wait",
                details={"item": item, "target": stock_target, "reason": "unfunded_mall_outlet"},
            )
    if reuse_standing and plan.existing is None:
        if _rationed_mall_batch(
            client, bridge, surface, force, item, stock_target, reference_point, emit, reuse_only=True,
        ):
            raise ProductionPrerequisiteDeferred(
                f"{item} is replenishing from a finite mall loan",
                code="temporary_mall_batch", state="supply_wait",
            )
        raise ProductionPrerequisiteDeferred(
            f"{item} has no standing mall provider or eligible loan",
            code="standing_mall_provider_unavailable", state="supply_wait",
        )
    if (not upgrade_bootstrap and hasattr(client, "command") and not _mineable(item)
            and (existing := plan.existing) and existing.machine_positions):
        from orchestrator import stalled_loan_recovery

        if stalled_loan_recovery.is_enabled():
            try:
                _tick, borrowed = stalled_loan_recovery.all_borrowed_cells(client, surface, force)
            except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError, IndexError) as error:
                raise ProductionPrerequisiteDeferred(
                    f"Mall refresh deferred for {item}: borrowed-cell survey unavailable",
                    code="mall_loan_ownership_unknown", state="planned",
                ) from error
            if existing.machine_positions and all(point in borrowed for point in existing.machine_positions):
                loan = borrowed[existing.machine_positions[0]]
                if loan.current_recipe == item and loan.target_item != item:
                    # A borrowed cell running this recipe as a prerequisite is owned by its
                    # active loan; service it instead of overwriting its gate with a standing cap.
                    remedy = _submit_bootstrap_loan(
                        client, bridge, surface, force, loan, emit, reference_point=reference_point,
                    )
                    raise ProductionPrerequisiteDeferred(
                        remedy, code="temporary_mall_batch", state="supply_wait",
                        details={"item": item, "target": stock_target, "loan_target": loan.target_item},
                    )
        elif len(existing.machine_positions) == 1:
            for loan in active_bootstrap_loans(client, surface, force):
                if (loan.machine_position == existing.machine_positions[0]
                        and loan.original_recipe == loan.current_recipe == item
                        and loan.target_item != item):
                    # A loan can run its donor's recipe as a prerequisite. It still
                    # owns the requester and craft gate until the loan releases it.
                    remedy = _submit_bootstrap_loan(
                        client, bridge, surface, force, loan, emit, reference_point=reference_point,
                    )
                    raise ProductionPrerequisiteDeferred(
                        remedy, code="temporary_mall_batch", state="supply_wait",
                        details={"item": item, "target": stock_target, "loan_target": loan.target_item},
                    )
    mall_provider = _refresh_mall_cell(
        client, bridge, surface, force, item, plan, emit,
        upgrade_bootstrap=upgrade_bootstrap,
        stock_gate_target=stock_gate_target,
        reference_point=reference_point,
    )
    existing = plan.existing
    if existing and (
        existing.working_count > 0 or getattr(existing, "produced_count", 0) > 0
    ):
        _complete_material_producer(item, client=client, surface=surface, line=existing)
    if (
        existing
        and plan.at_size
        and not upgrade_bootstrap
        and _allocate_dynamic_belt_capacity(
            client, bridge, surface, force, item, reference_point, emit, plan,
            max(1, blocking_stock_target or plan.production_target),
        )
    ):
        return _serve_healthy_line(
            client, bridge, surface, force, item, reference_point, emit,
            plan, mall_provider, upgrade_bootstrap=upgrade_bootstrap,
        )
    # An UNDER-SIZED line falls through to the build path: production prep asks
    # for a standing number of machines, and a line that exists with fewer than
    # that is not finished being built.
    if existing and plan.at_size and not plan.promote_to_line:
        if existing.working_count > 0:
            return _serve_healthy_line(
                client, bridge, surface, force, item, reference_point, emit,
                plan, mall_provider, upgrade_bootstrap=upgrade_bootstrap,
            )
        return _repair_stalled_line(
            client, bridge, surface, force, item, reference_point, emit, plan,
            mall_provider=mall_provider, upgrade_bootstrap=upgrade_bootstrap,
        )
    if not _mineable(item):
        compact_project = None
        if (
            not upgrade_bootstrap
            and not getattr(plan, "promote_to_line", False)
            and getattr(plan, "spec", LINE_RECIPES[item]).get("set_recipe", True)
        ):
            config = active_session_config()
            dedicated_funding = (
                bool(dedicated_positions)
                and not reuse_standing
                and config is not None
                and config.dedicated_mall_batch
                and config.science_construction_funding
            )
            finite_order = own_loan_only and existing is None and (not dedicated_positions or dedicated_funding)
            compact_project = _reserve_compact_mall_project(
                client, surface, force, item, plan, stock_gate_target, emit,
                bridge=bridge, reference_point=reference_point,
                **({"finite_stock_target": stock_target} if finite_order else {}),
                # A belt-only row's output never reaches the network: it cannot back this cell's own hardware.
                **({"seed_own_hardware": True}
                   if finite_order and dedicated_funding and mall_provider is None
                   and _confirmed_belt_only_row(bridge, item, dedicated_positions) else {}),
            )
        if machine_cap is not None:
            # A consumer service names its own size. A reserve target elsewhere
            # in this function can raise minimum_machines; a 1-machine PM cell
            # was being built as a 7-machine district.
            minimum_machines = min(minimum_machines, max(1, int(machine_cap)))
        try:
            _build_assembled_stage(
                client, bridge, surface, force, item, reference_point, emit, plan,
                mall_provider, upgrade_bootstrap=upgrade_bootstrap,
                stock_gate_target=stock_gate_target,
                machine_count=max(1, int(minimum_machines)),
                zero_provider=zero_provider,
                **({"compact_project": compact_project} if compact_project is not None else {}),
                **({"finite_target": stock_target} if own_loan_only and not dedicated_positions
                   and compact_project is not None and (config := active_session_config())
                   and config.funded_compact_seed else {}),
            )
        except MaterialShortage as error:
            config = active_session_config()
            # A standing pole cell can deadlock recursively when an unbacked
            # ingredient (e.g. iron-stick) needs a power_bridge that is itself
            # short medium-electric-pole. Seed only that bridge shortage from
            # spendable inputs on a protected existing half; keep standing holds.
            bridge_target = (
                _power_bridge_pole_self_shortage_target(item, error)
                if (
                    config is not None
                    and getattr(config, "pole_self_borrow_fallback", False)
                    and bridge is not None
                    and not upgrade_bootstrap
                    and not dedicated_positions
                    and not getattr(plan, "promote_to_line", False)
                )
                else None
            )
            if bridge_target is not None:
                remedy = _compact_seed_loan(
                    client, bridge, surface, force, item, bridge_target,
                    reference_point, emit,
                    claimant=compact_project.project_id if compact_project is not None else None,
                )
                if remedy is not None:
                    emit(
                        f"  POLE SELF-BORROW FALLBACK (ops_pole_self_borrow_fallback): "
                        f"borrowed an already-powered mall cell to craft {bridge_target} {item} ({remedy})"
                    )
                    raise ProductionPrerequisiteDeferred(
                        f"{item} is being made via borrowed mall cell to break pole self-shortage ({remedy})",
                        code="temporary_mall_batch",
                        state="supply_wait",
                        details={
                            "item": item,
                            "target": bridge_target,
                            "reason": "pole_self_shortage",
                            "shortage_stage": error.stage,
                        },
                    ) from error
            raise
        except StuckError as error:
            config = active_session_config()
            if (
                config is not None
                and getattr(config, "pole_self_borrow_fallback", False)
                and item == "medium-electric-pole"
                and not upgrade_bootstrap
                and not dedicated_positions
                and error.code == "material_shortage"
                and "medium-electric-pole" in str(error)
                and _rationed_mall_batch(
                    client, bridge, surface, force, item, max(1, stock_target),
                    reference_point, emit, force_temporary=True, reuse_only=True,
                )
            ):
                emit(
                    f"  POLE SELF-BORROW FALLBACK (ops_pole_self_borrow_fallback): "
                    f"borrowed an already-powered mall cell to craft {max(1, stock_target)} {item}"
                )
                raise ProductionPrerequisiteDeferred(
                    f"{item} is being made via borrowed mall cell to break pole self-shortage",
                    code="temporary_mall_batch",
                    state="supply_wait",
                    details={"item": item, "target": max(1, stock_target), "reason": "pole_self_shortage"},
                ) from error
            raise
        return None
    build_mining_stage(client, bridge, surface, force, item, reference_point, emit)
    return None


def _core_mall_ready(
    client: RconClient, surface: str, force: str,
) -> bool:
    """Whether the mall can now afford permanent one-recipe cell ownership."""
    return all(
        _core_mall_producer_ready(client, surface, force, item)
        for item in CORE_MALL_PRODUCERS
    )


#: Announced once per run when the post-starter program begins.
_POST_STARTER_TRANSITION_ANNOUNCED = False


def _post_starter_phase(client: RconClient, surface: str, force: str) -> bool:
    """Whether advanced circuits are in production.

    The user's trigger to leave the starter phase: first the mall expands,
    then mines and furnaces, then serial steel and serial science for the
    mining-productivity goal. This is the leading edge; full core-mall
    readiness (all five producers) follows through the existing gates.
    """
    try:
        return _production_started(client, surface, force, "advanced-circuit")
    except Exception:
        return False


def _maybe_announce_post_starter(
    client: RconClient, surface: str, force: str,
    emit: Callable[[str], None],
) -> bool:
    """Emit the post-starter transition line once per run when earned."""
    global _POST_STARTER_TRANSITION_ANNOUNCED
    if _POST_STARTER_TRANSITION_ANNOUNCED:
        return False
    if not _post_starter_phase(client, surface, force):
        return False
    _POST_STARTER_TRANSITION_ANNOUNCED = True
    emit(
        "POST-STARTER TRANSITION: advanced circuits are producing -- "
        "starter phase over; expanding the mall, then mines and furnaces, "
        "then serial steel and serial science"
    )
    return True


def _retrofit_bootstrap_mall_outputs(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    mall_targets: dict[str, int], reference_point: Point,
    emit: Callable[[str], None],
) -> bool:
    """Give one shared-output right half its permanent provider each pass."""
    candidate = next_shared_provider_retrofit_plan(
        client, surface, force, reference_point,
    )
    if candidate is None:
        return False
    recipe, origin, plan = candidate
    stock = live_base.available_items(client, surface, force)
    project_id = (
        f"retrofit_shared_mall_{recipe}_{origin[0]}_{origin[1]}"
    )
    bill = plan_material_bill(plan)
    if _MATERIAL_RESERVATION_LEDGER is not None:
        sources, rates = _material_sources_and_rates(
            client, surface, force, bill, stock,
        )
        _MATERIAL_RESERVATION_LEDGER.declare(
            project_id, bill, stock, target_item=recipe,
            source_producers=sources, expected_rates=rates,
            priority=95, hold_until_producing=True,
        )
        shortage = _MATERIAL_RESERVATION_LEDGER.shortage_targets(
            project_id, stock,
        )
    else:
        shortage = {
            item: required for item, required in bill.items()
            if stock.get(item, 0) < required
        }
    if shortage:
        for item, target in shortage.items():
            mall_targets[item] = max(mall_targets.get(item, 0), target)
        emit(
            f"  MALL RETROFIT WAIT: {recipe} at {origin} reserves "
            + ", ".join(
                f"{item}={target}" for item, target in sorted(shortage.items())
            )
            + " before separating its shared output"
        )
        return False
    _submit(
        client, bridge, surface, plan,
        project_id, emit,
    )
    if _MATERIAL_RESERVATION_LEDGER is not None:
        _MATERIAL_RESERVATION_LEDGER.complete(project_id)
    emit(
        f"  MALL RETROFIT: {recipe} at {origin} now has its own provider; "
        "the bootstrap-shared chest remains with the other half"
    )
    return True


def _rationed_mall_wip_gap(
    client: RconClient, surface: str, force: str, item: str,
) -> int:
    """Items counted in force stock but locked in requester/buffer WIP.

    ``available_items`` includes requester-held ingredients while
    ``transferable_items`` (what a foundation can actually spend) does not.
    That difference is the margin a zero-spare batch is missing: producing
    exactly ``required`` available items can still leave transferable stock
    short by this gap.
    """
    if not hasattr(client, "command"):
        return 0
    try:
        available = live_base.available_items(client, surface, force).get(item, 0)
        transferable = live_base.transferable_items(
            client, surface, force,
        ).get(item, 0)
    except Exception:
        return 0
    return max(0, int(available) - int(transferable))


def _rationed_mall_spare_target(
    client: RconClient, surface: str, force: str, item: str, required: int,
) -> int:
    """Bound optional rotating-slot output without delaying its current bill."""
    reserve = mall_reserve_for(client, surface, force, item, required)
    if _metal_starter_transition_complete(client, surface, force):
        # Once starter metal is gone, size rotating construction batches to the
        # active demand plus bounded 20% headroom instead of rounding small bills
        # up to a full stack (50 splitters for a need of 3). Expensive machines
        # keep their exact deployment bill.
        if item in BULK_CONSTRUCTION_ITEMS:
            extra = 10 if item == "transport-belt" else _RATIONED_MALL_EXTRA_SPARES
            spare = max(
                extra,
                math.ceil(required * _RATIONED_MALL_SPARE_FRACTION),
                _rationed_mall_wip_gap(client, surface, force, item),
            )
            stack_size = ITEM_STACK_SIZES.get(item, FALLBACK_STACK_SIZE)
            ceiling = max(required, reserve.storage_count, stack_size)
            return min(ceiling, required + spare)
        return required
    if item == "splitter":
        iron_available = (
            live_base.available_items(client, surface, force).get("iron-plate", 0)
            if hasattr(client, "command") else 0
        )
        if iron_available >= 50:
            return max(required, 15)
    if reserve.storage_count <= required:
        return required
    spare = max(
        _RATIONED_MALL_EXTRA_SPARES,
        math.ceil(required * _RATIONED_MALL_SPARE_FRACTION),
        _rationed_mall_wip_gap(client, surface, force, item),
    )
    return min(reserve.storage_count, required + spare)


def _rationed_mall_completion_target(
    client: RconClient, surface: str, force: str, item: str, required: int,
) -> int:
    """Transferable stock that retires a batch; binding bills exclude spares.

    A non-binding batch includes its spare margin in spendable
    provider/storage stock. Binding work needs only its exact bill.
    Checking the exact bill
    against force-wide stock (requester WIP included) is how 148 available
    belts read as done while the stone foundation sat at 89% transferable.
    """
    if item in _BLOCKING_MALL_ITEMS:
        return required
    try:
        if not _is_pre_core_temporary_mall_item(client, surface, force, item):
            return required
    except Exception:
        return required
    try:
        return _rationed_mall_spare_target(client, surface, force, item, required)
    except Exception:
        return required


def _drain_aware_pop_due(
    client: RconClient, surface: str, force: str, item: str, target: int,
    transferable_have: int, *, loan_advanced_this_pass: bool,
) -> bool:
    """Whether a bill-met demand should retire while spares are still short.

    User direction 2026-09-03: retire at the exact bill once drain is proven
    -- the loan advanced this pass yet spendable stock did not grow since the
    last survey, so a live consumer is eating output as fast as it is made.
    The borrowed cell keeps producing spares in the background and preempt
    frees it on contention; holding the demand would pin the cell until the
    livelock guard fires. Climbing stock, idle loans, and missing history all
    keep the demand queued for the full spare target.
    """
    try:
        done_at = _rationed_mall_completion_target(
            client, surface, force, item, target,
        )
    except Exception:
        return False
    if transferable_have < target or transferable_have >= done_at:
        return False
    if not loan_advanced_this_pass:
        return False
    previous = _DRAIN_WATCH_PREVIOUS_TRANSFERABLE.get((surface, force, item))
    if previous is None or transferable_have > previous:
        return False
    try:
        loans = active_bootstrap_loans(client, surface, force)
    except Exception:
        return False
    return any(loan.target_item == item for loan in loans)


def _upstream_mall_preview(ledger, item, bill, stock, pending):
    """Can a new cell be funded solely from free stock and its waiting consumers?

    The ordinary allocator orders a producer before consumers once declared.
    Preview that same order before refusing its first cell. Never change the
    real reservations or count parts already owed to construction ghosts.
    """
    owner = _material_project_id(item)
    if ledger.project_is_active(owner):
        return False
    free = {part: max(0, count - pending.get(part, 0)) for part, count in stock.items()}
    before = ledger.projection()
    before.allocatable_stock(free, claimant=owner)
    trial = before.projection()
    producer = trial.declare(owner, bill, free, target_item=item, priority=100, hold_until_producing=True)
    if producer.state != "ready":
        return False
    unlocked = False
    for name, project in before.projects.items():
        if name == owner:
            continue
        remaining = trial.projects[name].reserved
        if any(remaining.get(part, 0) < count for part, count in project.reserved.items()):
            if (project.state != "supply_wait" or project.required.get(item, 0) <= project.reserved.get(item, 0)
                    or name in before.dependency_claimants
                    or (project.compact_cell and project.compact_cell.dispatch_started)):
                return False
            unlocked = True
    return unlocked


def _bootstrap_demand_cell_affordable(
    client: RconClient, surface: str, force: str, item: str, target: int,
    reference_point: Point, *, strict_unreserved: bool = False, rejected_slot: dict[str, object] | None = None,
) -> tuple[bool, dict[str, int]]:
    """Whether one more shared-output cell can be funded without stealing."""
    independent_mall = _independent_mall_ready(client, surface, force)
    committed = (
        mall_demand_slot_count(client, surface, reference_point)
        if independent_mall else
        mall_slot_count(client, surface, reference_point)
    )
    if _mall_slot_cap_reached(
        committed, _bootstrap_mall_slot_limit(client, surface, force),
    ):
        return False, {}
    quad_mall = _quad_bootstrap_mall_enabled(
        client, surface, force, reference_point, item,
    )
    # The reserved machine must match the machine the plan will place: the
    # capability-aware mall tier, not a hardcoded tier-1 name (a quad cell
    # places tier-2 machines once the base can make them). Items without a
    # recipe spec and clients that cannot answer a survey keep the historical
    # tier-1 default.
    try:
        capability = BaseCapability(
            produces_tier2=_production_started(
                client, surface, force, "assembling-machine-2",
            ),
            produces_tier3=_production_started(
                client, surface, force, "assembling-machine-3",
            ),
            stock=live_base.available_items(client, surface, force),
        )
        cell_machine = mall_machine(item, capability)
    except (KeyError, AttributeError):
        cell_machine = "assembling-machine-1"
    packed = None if quad_mall or (independent_mall and not strict_unreserved) else (
        _funded_packed_quad_allocation(client, surface, force, item, reference_point, cell_machine, target)
    )
    allocation = packed or (
        preview_quad_mall_allocation(
            client, surface, item, reference_point, force=force, machine_name=cell_machine,
        )
        if quad_mall else
        preview_mall_allocation(
            client, surface, item, reference_point,
            demand_slot=False if strict_unreserved else independent_mall,
            force=force, machine_name=cell_machine,
            **({"allow_bank_fallback": True} if independent_mall else {}),
        )
    )
    if allocation is None:
        return False, {}
    _origin, side = allocation
    if packed is not None:
        bill = packed_quad_project_bill(item, packed, cell_machine)
    elif quad_mall:
        bill = quad_mall_project_bill(
            item, side, stock_target=max(1, target),
            machine_name=cell_machine,
            inserter_type="inserter",
            support_inserter_type=quad_support_inserter_type(item),
            include_substation=not (
                allocation[0] == quad_mall_center(reference_point)
                and side == "top"
            ),
        )
    else:
        bill = compact_mall_project_bill(
            item, stock_target=max(1, target), side=side, shared_provider=False,
            machine_name=cell_machine,
            include_substation=True,
        )
    stock = _transferable_or_available_stock(client, surface, force)
    ledger = _MATERIAL_RESERVATION_LEDGER
    owner = _material_project_id(item)
    if ledger is not None:
        available = (
            ledger.preview_allocatable_stock(stock, claimant=owner)
            if strict_unreserved else
            ledger.allocatable_stock(stock, claimant=owner)
        )
    else:
        available = stock
    shortage = {
        ingredient: required
        for ingredient, required in bill.items()
        if available.get(ingredient, 0) < required
    }
    if shortage and not strict_unreserved and hasattr(client, "command"):
        config = active_session_config()
        if (config and config.upstream_mall_preview and ledger is not None
                and not (quad_mall or packed or independent_mall)
                and all(stock.get(part, 0) >= required for part, required in bill.items())
                and _upstream_mall_preview(ledger, item, bill, stock,
                                           live_base.pending_construction_items(client, surface, force))):
            return True, {}
        # A reserved-but-flowing input is not stolen by one more cell: when
        # its producer chain runs to raw extraction and spendable stock is
        # present, the cell bill draws from surplus flow that refills behind
        # it (2026-09-03: 5 mall assemblers idle with free pool slots while
        # reserved iron-plate sat in the provider and belts serialized on one
        # AM1). A stagnant stockpile with no scheduled producer still blocks.
        flowed = set()
        for ingredient in shortage:
            try:
                scheduled = construction_supply_chain_is_scheduled(
                    client, surface, force, ingredient,
                )
            except Exception:
                scheduled = False
            if scheduled and int(stock.get(ingredient, 0)) > 0:
                flowed.add(ingredient)
        for ingredient in flowed:
            del shortage[ingredient]
    if shortage and rejected_slot is not None:
        rejected_slot.update(
            owner=owner,
            required=shortage,
            available={name: int(available.get(name, 0)) for name in shortage},
            stock_at={name: int(stock.get(name, 0)) for name in shortage},
            reserved_by={
                project.project_id: {name: project.reserved[name] for name in shortage
                                     if project.reserved.get(name, 0) > 0}
                for project in (ledger.projects.values() if ledger else ())
                if ledger._active(project) and project.project_id != owner
                and any(project.reserved.get(name, 0) > 0 for name in shortage)
            },
        )
    return not shortage, shortage


def _bootstrap_reserve_machine_target(
    client: RconClient, surface: str, force: str, item: str, target: int,
    reference_point: Point, emit: Callable[[str], None], *, background: bool,
) -> int:
    """Fund temporary capacity when a transition reserve is slow.

    The phase-bounded bootstrap pool is capacity, not just recipe coverage.
    Once a producer exists, a blocking one-stack circuit or splitter reserve
    may use one additional shared-output slot when its remaining backlog
    exceeds a minute. Gear and cable may likewise grow by bounded temporary
    cells when a large construction reserve needs them; their protected anchor
    remains. Exact cell materials and the active pool limit remain hard gates.
    """
    if background:
        return 1
    capability = BaseCapability(
        produces_tier2=_production_started(
            client, surface, force, "assembling-machine-2",
        ),
        produces_tier3=_production_started(
            client, surface, force, "assembling-machine-3",
        ),
        stock=live_base.available_items(client, surface, force),
    )
    active_machine = mall_machine(item, capability)
    is_tier1 = active_machine == "assembling-machine-1"
    metal_complete = _metal_starter_transition_complete(client, surface, force)
    if not metal_complete and not is_tier1:
        return 1
    backlog_threshold = 30.0 if is_tier1 else _PARALLEL_BOOTSTRAP_BACKLOG_SECONDS
    stack_size = ITEM_STACK_SIZES.get(item, FALLBACK_STACK_SIZE)

    if item in _MALL_RECIPE_ANCHORS:
        if not is_tier1 and target < stack_size:
            return 1
        spec = LINE_RECIPES[item]
        existing = live_base.find_line(
            client, surface, force, item, str(spec["machine"]),
        )
        existing_count = existing.machine_count if existing is not None else 0
        if existing_count <= 0:
            return 1
        stock = live_base.available_items(client, surface, force)
        outstanding = max(0, target - int(stock.get(item, 0)))
        backlog = backlog_seconds(
            item, outstanding, existing_count, active_machine,
        )
        if backlog <= backlog_threshold:
            return existing_count
        affordable, shortage = _bootstrap_demand_cell_affordable(
            client, surface, force, item, target, reference_point,
        )
        if not affordable:
            if shortage:
                emit(
                    f"  DYNAMIC ANCHOR CAPACITY WAIT: another {item} "
                    "producer would consume reserved "
                    + ", ".join(sorted(shortage))
                )
            return existing_count
        wanted = existing_count + 1
        _BOOTSTRAP_SHARED_PROVIDER_ITEMS.add(item)
        slot_limit = _bootstrap_mall_slot_limit(client, surface, force)
        emit(
            f"  DYNAMIC ANCHOR CAPACITY: {item} has {backlog:.0f}s of "
            f"blocking backlog; funding {wanted} temporary producers "
            f"within the {'unlimited' if slot_limit is None else f'{slot_limit}-assembler'} pool"
        )
        return wanted
    if item not in _PARALLEL_BOOTSTRAP_RESERVE_ITEMS:
        return 1
    if not is_tier1 and target < stack_size:
        return 1
    spec = LINE_RECIPES[item]
    existing = live_base.find_line(
        client, surface, force, item, str(spec["machine"]),
    )
    existing_count = existing.machine_count if existing is not None else 0
    if existing_count != 1:
        return max(1, existing_count)
    stock = live_base.available_items(client, surface, force)
    outstanding = max(0, target - int(stock.get(item, 0)))
    backlog = backlog_seconds(
        item, outstanding, existing_count, active_machine,
    )
    if backlog <= backlog_threshold:
        return existing_count
    affordable, shortage = _bootstrap_demand_cell_affordable(
        client, surface, force, item, target, reference_point,
    )
    if not affordable:
        if shortage:
            emit(
                f"  DYNAMIC MALL CAPACITY WAIT: a second {item} producer "
                "would consume reserved " + ", ".join(sorted(shortage))
            )
        return existing_count
    _BOOTSTRAP_SHARED_PROVIDER_ITEMS.add(item)
    slot_limit = _bootstrap_mall_slot_limit(client, surface, force)
    emit(
        f"  DYNAMIC MALL CAPACITY: {item} has {backlog:.0f}s of blocking "
        f"backlog; funding 2 producers within the "
        f"{'unlimited' if slot_limit is None else f'{slot_limit}-assembler'} pool"
    )
    return 2


def _missing_rotating_input(
    client: RconClient, surface: str, force: str, item: str,
    target: int, *, loan: MallBootstrapLoan | None = None,
    stock: tuple[dict[str, int], dict[str, int]] | None = None,
) -> tuple[str, int] | None:
    """Find a missing direct ingredient that another rotating batch can make."""
    spec = LINE_RECIPES.get(item)
    if spec is None:
        return None
    actual, usable = stock if stock is not None else _bootstrap_loan_stock(client, surface, force, item)
    if loan is not None:
        actual, usable = _bootstrap_loan_credited_stock(loan, actual, usable)
    missing = max(0, target - int(actual.get(item, 0)))
    if missing <= 0:
        return None
    crafts = math.ceil(
        missing / max(1, math.floor(float(spec.get("product_amount", 1))))
    )
    for ingredient, amount in zip(
        spec.get("ingredients", ()), spec.get("amounts", ()), strict=True,
    ):
        required = math.ceil(float(amount) * crafts)
        if int(usable.get(ingredient, 0)) >= required:
            continue
        if ingredient not in RATIONED_MALL_BATCH_ITEMS:
            continue
        if _production_started(client, surface, force, ingredient):
            continue
        return str(ingredient), required
    return None


def _stocked_ingredient_loan_enabled() -> bool:
    config = active_session_config()
    return bool(config is not None and getattr(config, "stocked_ingredient_loan", False))


def _transitive_stocked_loan_enabled() -> bool:
    config = active_session_config()
    return bool(config is not None and getattr(config, "transitive_stocked_loan", False))


def _stocked_ingredient_loan(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    item: str, target: int, reference_point: Point, emit: Callable[[str], None],
    stock: Mapping[str, int],
) -> str | None:
    """Lend a gear or cable anchor whose stock, not its machine, carries this batch (stocked_ingredient_loan).

    Only a direct ingredient of ``item`` qualifies, only when its network stock covers the batch's
    need of it, and only for the exact bill; the normal loan lifecycle restores the anchor. Lending
    it also stops it drawing the shared plate the batch needs.
    When ``ops_transitive_stocked_loan`` is enabled, also allow borrowing:
      1. A transitive gear/cable anchor when every direct ingredient of ``item`` that depends on it
         is already stocked for the entire batch (and the anchor item has positive stock), or
      2. A non-circuit, non-core direct assembler ingredient (e.g. ``transport-belt`` for ``splitter``)
         whose network stock covers the entire batch need.
    """
    spec = LINE_RECIPES[item]
    crafts = math.ceil(max(0, target - stock.get(item, 0)) / spec.get("product_amount", 1))
    if crafts <= 0:
        return None
    direct_needs = [
        (lender, math.ceil(amount * crafts))
        for lender, amount in zip(spec["ingredients"], spec["amounts"], strict=True)
    ]
    if _stocked_ingredient_loan_enabled():
        for lender, need in direct_needs:
            if lender not in _BOOTSTRAP_LOAN_PREFERRED or need <= 0 or stock.get(lender, 0) < need:
                continue
            remedy = _start_bootstrap_loan(
                client, bridge, surface, force, item, target, reference_point, emit,
                spare_target_count=target, allowed_original_recipes=frozenset({lender}),
                protected_lender_stock=need,
            )
            if remedy is not None:
                emit(f"  STOCKED INGREDIENT LOAN: {lender} stock {stock[lender]} covers {need} "
                     f"for {item} through {target}")
                return remedy
    if not _transitive_stocked_loan_enabled():
        return None
    direct_set = {ing for ing, _ in direct_needs}
    closure = _recipe_ingredient_closure(item)
    transitive_anchors = sorted(
        (lender for lender in _BOOTSTRAP_LOAN_PREFERRED if lender not in direct_set and lender in closure),
        key=lambda lender: (-int(stock.get(lender, 0)), lender),
    )
    for lender in transitive_anchors:
        if stock.get(lender, 0) < 1:
            continue
        deps = [
            (ing, dep_need)
            for ing, dep_need in direct_needs
            if dep_need > 0 and (ing == lender or lender in _recipe_ingredient_closure(ing))
        ]
        if not deps or any(stock.get(ing, 0) < dep_need for ing, dep_need in deps):
            continue
        remedy = _start_bootstrap_loan(
            client, bridge, surface, force, item, target, reference_point, emit,
            spare_target_count=target, allowed_original_recipes=frozenset({lender}),
            protected_lender_stock=1,
        )
        if remedy is not None:
            dep_summary = ", ".join(f"{ing}={stock.get(ing, 0)}/{dep_need}" for ing, dep_need in deps)
            emit(
                f"  TRANSITIVE STOCKED LOAN (ops_transitive_stocked_loan): {lender} stock "
                f"{stock[lender]} lent for {item} through {target} ({dep_summary} stocked)"
            )
            return remedy
    for lender, need in direct_needs:
        if (
            lender in _BOOTSTRAP_LOAN_PREFERRED
            or lender in CORE_MALL_PRODUCERS
            or lender in {"electronic-circuit", "advanced-circuit"}
            or need <= 0
            or stock.get(lender, 0) < need
            or LINE_RECIPES.get(lender, {}).get("machine") not in live_base.ASSEMBLER_TIERS
        ):
            continue
        remedy = _start_bootstrap_loan(
            client, bridge, surface, force, item, target, reference_point, emit,
            spare_target_count=target, allowed_original_recipes=frozenset({lender}),
            protected_lender_stock=need,
        )
        if remedy is not None:
            emit(
                f"  DIRECT STOCKED LOAN (ops_transitive_stocked_loan): {lender} stock "
                f"{stock[lender]} covers {need} for {item} through {target}"
            )
            return remedy
    return None


def _rationed_mall_batch(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    item: str, target: int, reference_point: Point,
    emit: Callable[[str], None], *, force_temporary: bool = False, reuse_only: bool = False,
    post_ac_fallback: bool = False, census: _StandingProducerCensus | None = None,
    rejected_slot: dict[str, object] | None = None,
) -> bool:
    """Make a finite construction batch in a borrowed cell when necessary.

    Returns True while the caller should keep the demand queued. The provider
    may temporarily contain products from more than one recipe; stock surveys,
    not chest identity, decide when the batch is complete. ``force_temporary``
    is used by the belt-prep checkpoint: a producer is required even when the
    opening starter already has enough belts for its first craft.
    ``reuse_only`` exposes the same loan/vacancy machinery as an explicit
    finite operation; it never chooses new demand-owned cell admission.
    ``rejected_slot`` retains the hardware bill when a funded loan can proceed
    but a permanent cell cannot.
    """
    pipe_batch = item == "pipe" and _pipe_is_temporary_batch(
        client, surface, force,
    )
    if not _rationed_batch_item(item) and not pipe_batch:
        return False
    if not pipe_batch and not post_ac_fallback and _independent_mall_ready(client, surface, force):
        return False
    if (
        _recipe_depends_on_fast_transport_belt(item)
        and not _fast_transport_belt_gate_open(client, surface, force)
    ):
        # A recipe loan configures the borrowed assembler directly and would
        # otherwise skip ensure_produced's fast-belt gate for a nested fast
        # belt/underground/splitter shortage.
        return False
    _emit_oil_kit_cap_if_armed(client, surface, force, item, emit)
    stock = _transferable_or_available_stock(client, surface, force)
    done_at = _rationed_mall_completion_target(
        client, surface, force, item, target,
    )
    active: Sequence[MallBootstrapLoan] | None = None
    if _session_lever("loan_input_recovery") and hasattr(client, "command"):
        active = active_bootstrap_loans(client, surface, force)
        own = next((loan for loan in active if loan.target_item == item), None)
        if own is not None:
            _submit_bootstrap_loan(
                client, bridge, surface, force, own, emit, reference_point=reference_point,
            )
            return True
    if stock.get(item, 0) >= done_at and not force_temporary:
        return False
    funded_direct_bypass: tuple[str, int, dict[str, int]] | None = None
    if _funded_direct_ladder_batch_enabled():
        ladder_block, funded_direct_bypass = _inspect_unfunded_ladder_ingredient(
            client, surface, force, item, target,
        )
    else:
        ladder_block = _unfunded_ladder_ingredient(client, surface, force, item, target)
    funded_direct_ladder = funded_direct_bypass is not None
    if funded_direct_bypass is not None:
        bypassed_rung, direct_crafts, direct_bill = funded_direct_bypass
        emit(
            f"  FUNDED DIRECT LADDER BATCH (ops_funded_direct_ladder_batch): {item} "
            f"({direct_crafts} craft(s) toward {target}) bypasses transitive rung {bypassed_rung}; "
            "complete direct bill is spendable ("
            + ", ".join(f"{name}={count}" for name, count in sorted(direct_bill.items()))
            + ")"
        )
    if ladder_block is not None:
        # An existing loan already crafting its own prerequisite (e.g. PPC/RC
        # finishing an AC prerequisite step) must still advance instead of
        # freezing behind chemical_capability_handoff (live s95034).
        if hasattr(client, "command"):
            active = active_bootstrap_loans(client, surface, force)
            mid_prereq_loan = next(
                (
                    loan for loan in active
                    if loan.target_item == item
                    and loan.step_recipe is not None
                    and loan.step_recipe != item
                ),
                None,
            )
            owned_direct_loan = (
                next((loan for loan in active if loan.target_item == item), None)
                if mid_prereq_loan is None and _funded_direct_ladder_batch_enabled()
                else None
            )
        else:
            mid_prereq_loan = None
            owned_direct_loan = None
        if owned_direct_loan is not None:
            funded_direct_ladder = True
        covered = (None if mid_prereq_loan is not None or owned_direct_loan is not None
                   else _ladder_stock_covered_target(client, surface, force, item, target))
        if mid_prereq_loan is None and owned_direct_loan is None and covered is None:
            # The bill's advanced ingredients cannot exist yet; borrowing a cell
            # for it just churns against whoever holds one. Park on the rung
            # like a chemical handoff so the pass stays cheap while oil builds.
            raise ProductionPrerequisiteDeferred(
                f"chemical ladder is establishing {ladder_block} before {item}",
                code="chemical_capability_handoff",
                state="supply_wait",
                details={"target": item, "rung": ladder_block},
            )
        if covered is not None:
            emit(f"  PARTIAL STOCKED LADDER BATCH (ops_partial_stocked_ladder_batch): {item} target "
                 f"{target} -> {covered}; stocked {ladder_block} covers those crafts before its rung starts")
            target = covered
    if active is None:
        active = active_bootstrap_loans(client, surface, force)
    own_loan = next((loan for loan in active if loan.target_item == item), None)
    if (
        own_loan is None
        and not force_temporary
        and session_semantics.in_operation_session()
        and stock.get(item, 0) >= target
    ):
        # DeterministicSession sweeps release_finished_bootstrap_loans after every
        # operation, immediately preempting any loan whose target_count is already
        # stocked. Borrowing solely for spare headroom (target <= stock < done_at)
        # starts and restores in the same second with zero crafts (s94924: pipe
        # thrashed 10x in prior_code and 25x in fast_loan_poll).
        return False
    # The loan executor owns persisted prerequisite steps and their completion
    # credits. Reconsider the parent's inputs only once its own recipe is live;
    # restoring here would discard an unfinished step before it can be serviced.
    if own_loan is not None and (own_loan.step_recipe or own_loan.current_recipe) == item:
        input_stock = _bootstrap_loan_stock(client, surface, force, item) if reuse_only else None
        missing_input = _missing_rotating_input(
            client, surface, force, item, target, loan=own_loan, stock=input_stock,
        )
        if missing_input is not None:
            prerequisite, required = missing_input
            if reuse_only:
                _, credited_usable = _bootstrap_loan_credited_stock(own_loan, *input_stock)
                raise MaterialShortage(
                    f'finite_batch_{item}', {prerequisite: required}, credited_usable,
                )
            # Post-AC, the prerequisite gets its own finite batch only when it is
            # eligible itself (judged before any restore, on this attempt's census).
            prerequisite_post_ac = False
            if post_ac_fallback:
                census = census or _StandingProducerCensus(client, surface, force)
                prerequisite_post_ac = _is_post_ac_finite_batch_item(
                    client, surface, force, prerequisite, census=census,
                )
                standing = None if prerequisite_post_ac else census.count(prerequisite)
                if standing:
                    # Its standing producer supplies the input: keep the loan's cell
                    # instead of restoring it for a batch that would be redundant.
                    raise ProductionPrerequisiteDeferred(
                        f"{item} loan waits for {prerequisite}={required} from its "
                        f"{standing} standing producer(s)",
                        code="rotating_mall_prerequisite_wait",
                        state="supply_wait",
                        details={
                            "target": item, "prerequisite": prerequisite,
                            "required": required, "standing_producers": standing,
                        },
                    )
            _restore_bootstrap_loan(
                client, bridge, surface, force, own_loan, emit,
                reference_point=reference_point,
                reason=(
                    f"{item} is missing rotating prerequisite "
                    f"{prerequisite}={required}"
                ),
            )
            _rationed_mall_batch(
                client, bridge, surface, force, prerequisite, required,
                reference_point, emit, post_ac_fallback=prerequisite_post_ac,
            )
            raise ProductionPrerequisiteDeferred(
                f"rotating mall restored {item} before producing "
                f"{prerequisite}; retrying after re-observation",
                code="rotating_mall_prerequisite_handoff",
                state="supply_wait",
                details={
                    "target": item,
                    "prerequisite": prerequisite,
                    "required": required,
                },
            )
    if not active or any(loan.target_item == item for loan in active):
        actual, usable = _bootstrap_loan_stock(
            client, surface, force, item,
        )
        if reuse_only and own_loan is not None:
            actual, usable = _bootstrap_loan_credited_stock(own_loan, actual, usable)
        external = next((
            shortage
            for shortage in bootstrap_external_shortages(
                item, target, usable, actual,
            )
            if not _production_started(
                client, surface, force, shortage.item,
            )
        ), None)
        if external is not None:
            if reuse_only:
                # Return the bill to the caller; this operation may configure
                # existing halves, but cannot establish another producer.
                # External counts are deficits after allocatable stock, not
                # absolute requirements. Keep both sides in that same scope;
                # the caller adds the deficit to failure-time network stock.
                raise MaterialShortage(
                    f'finite_batch_{item}',
                    {external.item: int(usable.get(external.item, 0)) + external.count},
                    usable,
                )
            own = next(
                (loan for loan in active if loan.target_item == item), None,
            )
            if own is not None:
                _restore_bootstrap_loan(
                    client, bridge, surface, force, own, emit,
                    reference_point=reference_point,
                    reason=(
                        f"{item} needs unproduced external input "
                        f"{external.item}={external.count}"
                    ),
                )
            else:
                emit(
                    f"  ROTATING MALL SWITCH: {item} needs {external.item}="
                    f"{external.count}, with no stock or live producer; "
                    "establishing that prerequisite before borrowing a slot"
                )
                # Cycle 13 repeated this "no stock" claim while the net held
                # 2 steel-plate: the predicate reads usable (allocatable)
                # stock, so flowing-but-locked units look absent. Emit-only;
                # planning is unchanged.
                _emit_rotating_switch_stock(
                    client, surface, force, item, external.item,
                    external.count, actual, usable, active, reference_point,
                    emit,
                )
            # Establishing the prerequisite is not optional: restoring the
            # loan and merely deferring re-borrows it every pass while the
            # prerequisite is never built (2026-09-04: an AM2 loan borrowed
            # and restored in the same breath for 300s with steel nowhere).
            # Shortages and waits propagate to the caller, which queues and
            # retries them through the normal paths.
            ensure_produced(
                client, bridge, surface, force, external.item,
                reference_point, emit, upgrade_bootstrap=True,
                stock_target=max(1, external.count), minimum_machines=1,
                allow_promotion=False,
            )
            if own is not None:
                raise ProductionPrerequisiteDeferred(
                    f"rotating mall restored {item} before establishing "
                    f"{external.item}; retrying after re-observation",
                    code="rotating_mall_prerequisite_handoff",
                    state="supply_wait",
                    details={
                        "target": item,
                        "prerequisite": external.item,
                        "required": external.count,
                    },
                )
            return True
    slot_claim = rejected_slot if rejected_slot is not None else {}
    own_loan = any(loan.target_item == item for loan in active)
    if post_ac_fallback and not own_loan:
        for tier in live_base.ASSEMBLER_TIERS:
            existing_live = live_base.find_line(
                client, surface, force, item, str(tier), include_ghosts=False,
            )
            if existing_live is not None and existing_live.machine_count > 0:
                return False
        if not funded_direct_ladder:
            affordable, shortage = _bootstrap_demand_cell_affordable(
                client, surface, force, item, target, reference_point,
                strict_unreserved=True, rejected_slot=slot_claim,
            )
            if affordable:
                return False
        else:
            shortage = {}
        if _post_ac_spendable_inputs_enabled():
            unfundable = _post_ac_unfundable_single_step_inputs(
                client, surface, force, item, target, stock,
            )
            if unfundable is not None:
                crafts, missing_inputs, spendable_inputs = unfundable
                emit(
                    f"  POST-AC SPENDABLE INPUTS (ops_post_ac_spendable_inputs): {item} finite batch "
                    f"({crafts} craft(s) toward {target}) needs spendable "
                    + ", ".join(
                        f"{name}={spendable_inputs[name]}/{count}"
                        for name, count in sorted(missing_inputs.items())
                    )
                    + "; no mall half borrowed"
                )
                shortage_error = MaterialShortage(
                    f"finite_batch_{item}", missing_inputs, spendable_inputs,
                )
                if slot_claim:
                    shortage_error.details["standing_slot_claim"] = dict(slot_claim)
                raise shortage_error
        emit(
            f"  POST-AC FINITE BATCH (ops_post_ac_finite_batch): {item} permanent cell "
            f"unavailable ({', '.join(sorted(shortage)) if shortage else 'funded_direct_ladder' if funded_direct_ladder else 'no_free_slot'}); "
            f"borrowing a mall half for finite stock {target}"
        )
    elif not reuse_only and not funded_direct_ladder and (not active or (
        not own_loan
        and _metal_starter_transition_complete(client, surface, force)
    )):
        spec = LINE_RECIPES[item]
        existing = live_base.find_line(
            client, surface, force, item, str(spec["machine"]),
        )
        if existing is not None and existing.machine_count > 0:
            return False
        affordable, shortage = _bootstrap_demand_cell_affordable(
            client, surface, force, item, target, reference_point,
            rejected_slot=slot_claim,
        )
        if affordable:
            _BOOTSTRAP_SHARED_PROVIDER_ITEMS.add(item)
            slot_limit = _bootstrap_mall_slot_limit(client, surface, force)
            emit(
                f"  BOOTSTRAP MALL CAPACITY: assigning a demand-owned {item} "
                f"slot within the {'unlimited' if slot_limit is None else f'{slot_limit}-assembler'} pool; "
                "each slot receives its own dedicated passive provider"
            )
            return False
        if shortage:
            emit(
                f"  BOOTSTRAP MALL CAPACITY WAIT: {item} cannot claim another "
                "slot without consuming reserved "
                + ", ".join(sorted(shortage))
            )
    spare_target = (
        target if post_ac_fallback or funded_direct_ladder
        else _rationed_mall_spare_target(client, surface, force, item, target)
    )
    remedy = _start_bootstrap_loan(
        client, bridge, surface, force, item, target, reference_point, emit,
        spare_target_count=spare_target,
    )
    if (
        remedy is None
        and (_stocked_ingredient_loan_enabled() or _transitive_stocked_loan_enabled())
        and not active_bootstrap_loans(client, surface, force)
    ):
        remedy = _stocked_ingredient_loan(client, bridge, surface, force, item, target, reference_point, emit, stock)
        spare_target = target if remedy is not None else spare_target
    if remedy is None:
        active = active_bootstrap_loans(client, surface, force)
        # Borrower availability across the restore->borrow seam is state/
        # timing-dependent (2026-09-17 belt-128: loans emptied at +404s and
        # the +407s pass killed the run; the prior run survived the same
        # seam). Park and retry through the queued-demand paths instead of
        # classifying an unrecoverable bug onto empty-pool timing.
        emit(
            f"  RATIONED MALL BORROW RETRY: no borrowable assembler is free "
            f"for {item} through stock {target} ({len(active)} active "
            "loan(s)); parking the batch and retrying after re-observation"
        )
        raise ProductionPrerequisiteDeferred(
            f"rationed mall has no borrowable assembler to batch {item} "
            f"through stock {target}; retrying after re-observation",
            code="rationed_mall_borrow_deferred",
            state="supply_wait",
            details={
                "item": item,
                "target": target,
                "available_stock": stock.get(item, 0),
                **({"slot_claim": slot_claim} if slot_claim else {}),
                "active_loans": [
                    {
                        "original_recipe": loan.original_recipe,
                        "target_item": loan.target_item,
                        "target_count": loan.target_count,
                        "current_recipe": loan.current_recipe,
                        "machine_position": list(loan.machine_position),
                    }
                    for loan in active
                ],
            },
        )
    emit(
        f"  RATIONED MALL: {item} is a finite batch until core cell producers "
        f"are live; required={target}, spare ceiling={spare_target}, mixed "
        f"provider contents are expected ({remedy})"
    )
    return True


def _start_unproduced_rationed_shortage(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    shortage: MaterialShortage, reference_point: Point, emit: Callable[[str], None],
) -> bool:
    """Open one finite producer for a conversion bill before yielding its parent.

    Conversion stages discover their material bill during submission, after
    core-mall preparation may already have queued the same target.  In that
    shape a later priority pass cannot tell the target belongs to the blocked
    conversion, so start its first unproduced rationed prerequisite now.  The
    normal loan allocator still owns capacity, material checks, and restoration.
    """
    stock = _transferable_or_available_stock(client, surface, force)
    for item, target in sorted(shortage.required.items()):
        if item not in RATIONED_MALL_BATCH_ITEMS:
            continue
        if int(stock.get(item, 0)) >= target:
            continue
        if _production_started(client, surface, force, item):
            continue
        if _rationed_mall_batch(
            client, bridge, surface, force, item, target, reference_point, emit,
        ):
            emit(
                f"  CONVERSION MATERIAL BATCH: {shortage.stage} started "
                f"{item}={target} before retrying its parent"
            )
            return True
    return False


def _ensure_mall_item(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    item: str, target: int, mall_targets: dict[str, int],
    reference_point: Point, emit: Callable[[str], None], *, background: bool,
    force_temporary: bool = False, allow_promotion: bool = True,
) -> tuple[bool, Point | None]:
    """Start or repair one mall producer, optionally without a stock wait."""
    if item not in LINE_RECIPES:
        raise StuckError(
            f"Parts mall needs {target} {item}, but no executable recipe "
            "knowledge exists for that construction item"
        )
    if item == "medium-electric-pole" and not _production_started(
        client, surface, force, "steel-plate",
    ):
        # Pole expansion is the first consumer that exposes the steel/power
        # cycle: steel needs poles for its own district while the copper mine
        # needs those poles before it can feed the steel path. Establish the
        # fenced compact steel seed immediately instead of leaving steel as a
        # sibling priority that can be deferred forever.
        steel_target = max(1, math.ceil(float(target) * 2.0))
        _ensure_mall_item(
            client, bridge, surface, force, "steel-plate", steel_target,
            mall_targets, reference_point, emit, background=False,
            allow_promotion=False,
        )
        raise ProductionPrerequisiteDeferred(
            "medium-electric-pole waits for the compact steel seed to establish",
            code="steel_power_cycle_break",
            state="producing",
            details={
                "target": item,
                "steel_target": steel_target,
                "rung": "steel-plate",
            },
        )
    mode = "background reserve" if background else "stock target"
    if item == "steel-plate":
        emit(
            f"--- steel starter: ensuring dedicated one-furnace production "
            f"for {mode} {target} ---"
        )
        try:
            output = ensure_produced(
                client, bridge, surface, force, item, reference_point, emit,
                upgrade_bootstrap=True, stock_target=max(1, target),
                minimum_machines=STEEL_BASELINE_FURNACES,
                allow_promotion=False,
            )
        except ProductionPrerequisiteDeferred as deferred:
            emit(f"  STEEL STARTER DEFERRED: {deferred}")
            return False, None
        except MaterialShortage as shortage:
            add_demands(mall_targets, shortage)
            try:
                _start_unproduced_rationed_shortage(
                    client, bridge, surface, force, shortage, reference_point, emit,
                )
            except MaterialShortage as nested:
                # Recovery can discover another bill (including the parent's
                # own prerequisite). Queue it once; never recurse from here.
                add_demands(mall_targets, nested)
                emit(
                    f"  CONVERSION RECOVERY WAIT: {nested.stage} needs "
                    + ", ".join(f"{name}={count}" for name, count in sorted(nested.required.items()))
                    + " -- queued for the scheduler"
                )
            except ProductionPrerequisiteDeferred as deferred:
                if deferred.code == "chemical_capability_handoff":
                    raise
                emit(f"  CONVERSION RECOVERY WAIT: {shortage.stage} -- {deferred}")
            emit(
                f"  STEEL STARTER DEMAND: {shortage.stage} needs "
                + ", ".join(
                    f"{name}={count}"
                    for name, count in sorted(shortage.required.items())
                )
                + " -- queued"
            )
            return False, None
        return True, output
    emit(f"--- parts mall: ensuring {item} production for {mode} {target} ---")
    try:
        if item == "long-handed-inserter" and _transferable_or_available_stock(
            client, surface, force,
        ).get(item, 0) <= 0:
            # Dense admission is already gated on existing long-handed stock.
            # Seed the recipe in the ordinary paired cell, restoring any gear
            # loan first so the compact producer has its real ingredient.
            for loan in active_bootstrap_loans(client, surface, force):
                if loan.original_recipe != "iron-gear-wheel":
                    continue
                if not _loan_yield_verified(client, surface, force, loan, "long-handed-inserter"):
                    continue
                _restore_bootstrap_loan(
                    client, bridge, surface, force, loan, emit,
                    reference_point=reference_point,
                    reason="yielding the gear anchor to seed long-handed-inserter",
                )
                raise ProductionPrerequisiteDeferred(
                    "long-handed-inserter waits for its restored gear anchor",
                    code="long_handed_gear_anchor_restore",
                    state="supply_wait",
                )
            rationed = False
        else:
            rationed = _rationed_mall_batch(
                client, bridge, surface, force, item, target, reference_point,
                emit, force_temporary=force_temporary,
            )
    except ProductionPrerequisiteDeferred as deferred:
        # The batch's prerequisite chain (e.g. a plate whose own foundation
        # bill is not yet affordable) is someone else's pass. Defer like the
        # steel path above; a shortage escaping here killed a run outright.
        # Chemical-ladder handoffs are NOT swallowed: the rung takes minutes
        # to establish, so per-pass retry would hot-spin borrow/restore
        # forever (2026-09-04 bulk-inserter loop). They propagate to the
        # caller, which parks them on a real retry horizon.
        if getattr(deferred, "code", "") == "chemical_capability_handoff":
            raise
        emit(f"  MALL BATCH DEFERRED: {item} -- {deferred}")
        return False, None
    except MaterialShortage as shortage:
        add_demands(mall_targets, shortage)
        emit(
            f"  MALL BATCH DEMAND: {shortage.stage} needs "
            + ", ".join(
                f"{name}={count}"
                for name, count in sorted(shortage.required.items())
            )
            + " -- queued"
        )
        return False, None
    if rationed:
        return False, None
    pipe_batch = item == "pipe" and _pipe_is_temporary_batch(
        client, surface, force,
    )
    temporary_precore = _is_pre_core_temporary_mall_item(
        client, surface, force, item,
    )
    if (
        (pipe_batch or temporary_precore)
        and not force_temporary
        and _transferable_or_available_stock(
            client, surface, force,
        ).get(item, 0) >= _rationed_mall_completion_target(
            client, surface, force, item, target,
        )
    ):
        emit(
            f"  RATIONED MALL READY: {item} batch has reached {target} "
            f"plus spares ({_rationed_mall_completion_target(client, surface, force, item, target)} "
            "transferable); no permanent cell consumed"
        )
        return True, None
    try:
        reserve = mall_reserve_for(client, surface, force, item, target)
        if temporary_precore:
            # A pre-advanced-circuit rotating batch is demand-sized (bill plus
            # bounded headroom), never inflated to a whole standing stack.
            temporary_target = _rationed_mall_spare_target(
                client, surface, force, item, target,
            )
            stack_size = ITEM_STACK_SIZES.get(item, FALLBACK_STACK_SIZE)
            reserve = MallReserve(
                temporary_target,
                temporary_target,
                max(1, math.ceil(temporary_target / stack_size)),
                False,
            )
            emit(
                f"  MALL TEMPORARY RESERVE: {item} is limited to "
                f"need {target} + margin {temporary_target - target} "
                "until advanced circuits release the independent mall"
            )
        production_target = (
            reserve.storage_count
            if temporary_precore and not reserve.fill_chest
            else (
                target if reserve.fill_chest or reserve.storage_count >= target
                else reserve.storage_count
            )
        )
        if not background and target > production_target:
            emit(
                f"  SCHEDULED BILL OVERRIDE: {item} idle cap "
                f"{production_target} -> blocking project demand {target}"
            )
            production_target = target
            reserve = MallReserve(
                max(reserve.gate_target or 0, target),
                max(reserve.storage_count, target),
                reserve.storage_stacks,
                reserve.fill_chest,
            )
        ledger_target = (
            _MATERIAL_RESERVATION_LEDGER.required_stock(item)
            if _MATERIAL_RESERVATION_LEDGER is not None else 0
        )
        if ledger_target > production_target:
            emit(
                f"  MATERIAL RESERVATION OVERRIDE: {item} idle cap "
                f"{production_target} -> scheduled bill {ledger_target}"
            )
            production_target = ledger_target
            reserve = MallReserve(
                max(reserve.gate_target or 0, ledger_target),
                max(reserve.storage_count, ledger_target),
                reserve.storage_stacks,
                reserve.fill_chest,
            )
        minimum_machines = _bootstrap_reserve_machine_target(
            client, surface, force, item, production_target, reference_point,
            emit, background=background,
        )
        if reserve.fill_chest or item in _MALL_RECIPE_ANCHORS:
            if reserve.gate_target is None:
                emit(
                    f"  MALL RESERVE: {item} is self-sufficient; removing its "
                    "provider bar and stock gate so it can fill the chest"
                )
            else:
                emit(
                    f"  MALL RESERVE: {item} will maintain {reserve.storage_count}; "
                    "provider chest has no stack limit"
                )
        else:
            emit(
                f"  MALL RESERVE: {item} will maintain {reserve.storage_count} "
                f"({reserve.storage_stacks} stack(s)); this job needs {target}"
            )
            if production_target < target:
                emit(
                    f"  MALL STARTER CAP: limiting {item} to "
                    f"{production_target} until direct iron/copper starters retire"
                )
        output = ensure_produced(
            client, bridge, surface, force, item, reference_point, emit,
            upgrade_bootstrap=False, stock_target=production_target,
            stock_gate_target=reserve.gate_target,
            storage_limit=reserve.storage_count,
            fill_provider=reserve.fill_chest or item in _MALL_RECIPE_ANCHORS, blocking_stock_target=target,
            minimum_machines=minimum_machines,
            allow_promotion=allow_promotion,
        )
    except ProductionPrerequisiteDeferred as deferred:
        if (
            getattr(deferred, "code", "") == "bootstrap_mall_slot_cap"
            and _reclaim_spent_demand_slot_for_prep(
                client, bridge, surface, force, item, reference_point, emit,
                mall_targets, minimum_machines=1, stock_target=target,
            )
        ):
            emit(
                f"  MALL DEMAND RECLAIM: {item} reused a completed demand "
                "cell instead of waiting on the compact-mall cap"
            )
            return False, None
        # A rung-establishment wait (iron starter retirement, chemical
        # predecessor) takes minutes: the caller that owns the priorities
        # must park it on a real retry horizon instead of reselecting the
        # target every pass (run 6, 2026-09-17: plastic-bar re-waited at
        # steel-plate 12 times and the livelock guard killed the run while
        # iron's swap was still in flight).
        if getattr(deferred, "code", "") in _CHEMICAL_RUNG_PARK_CODES:
            raise
        emit(f"  MALL DEFERRED: {deferred}")
        return False, None
    except MaterialShortage as shortage:
        add_demands(mall_targets, shortage)
        emit(
            f"  MALL DEMAND: {shortage.stage} needs "
            + ", ".join(
                f"{name}={count}" for name, count in sorted(shortage.required.items())
            )
            + " -- queued; this stage resumes once the mall has them"
        )
        return False, None
    return True, output


def _serve_background_mall_task(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    background_targets: dict[str, int], mall_targets: dict[str, int],
    reference_point: Point, emit: Callable[[str], None],
) -> bool:
    """Bring up one reserve producer without waiting for its chest to fill."""
    if not background_targets:
        return False
    item = next(iter(background_targets))
    target = background_targets[item]
    try:
        ready, _ = _ensure_mall_item(
            client, bridge, surface, force, item, target, mall_targets,
            reference_point, emit, background=True,
        )
    except ProductionPrerequisiteDeferred as deferred:
        emit(f"  MALL BACKGROUND DEFERRED: {item} -- {deferred}")
        return True
    if ready:
        background_targets.pop(item)
        emit(
            f"  MALL BACKGROUND: {item} producer is available; reserve continues "
            "filling without blocking the mission"
        )
    return True

# Cells whose recipes CONSUME belts wait behind the blueprint reserve once the
# belt line is producing. A stalled starter is different: holding its only
# belts hostage prevents the splitter/other first consumer that unlocks the
# iron blueprint from ever being made. In that case one craft may draw from
# stock; the normal reserve resumes with live belt output.
_BELT_RESERVE_FLOORS = {
    "transport-belt": 50,
    "fast-transport-belt": 50,
}

# A stock-capped assembler can finish its requested batch after its input
# inserter has already loaded two more crafts. Those ingredients are not
# transferable again until the rotating cell changes recipe. The 14:47 run
# made three splitters (12 belts) and retained two more splitter crafts (8
# belts), so the iron foundation's upstream belt bill must reserve all 20.
_CAPPED_ASSEMBLER_WIP_CRAFTS = 2


def _queued_downstream_input_commitment(
    client: RconClient, surface: str, force: str, ingredient: str,
    mall_targets: dict[str, int], *, exclude_consumers: frozenset[str] = frozenset(),
) -> tuple[int, tuple[tuple[str, int], ...]]:
    """Recipe-derived ingredient draw from queued capped mall batches."""
    try:
        stock = _transferable_or_available_stock(client, surface, force)
    except Exception:
        stock = {}
    commitments: list[tuple[str, int]] = []
    for consumer, target in mall_targets.items():
        if consumer == ingredient or consumer in exclude_consumers or target < 1:
            continue
        spec = LINE_RECIPES.get(consumer)
        if spec is None or not spec.get("set_recipe", True):
            continue
        try:
            ingredient_index = list(spec["ingredients"]).index(ingredient)
            amount = float(spec["amounts"][ingredient_index])
            product_amount = max(1.0, float(spec.get("product_amount", 1)))
            missing = max(0, int(target) - int(stock.get(consumer, 0)))
            crafts = math.ceil(missing / product_amount)
        except (KeyError, TypeError, ValueError, IndexError):
            continue
        if crafts <= 0 or amount <= 0:
            continue
        committed = math.ceil(
            amount * (crafts + _CAPPED_ASSEMBLER_WIP_CRAFTS)
        )
        commitments.append((str(consumer), committed))
    return sum(count for _consumer, count in commitments), tuple(commitments)


def _ledger_belt_commitment(
    ingredient: str, *, excluding_consumer: str,
) -> tuple[int, frozenset[str]] | None:
    """Return exact active belt bills, excluding the consumer being admitted."""
    ledger = _MATERIAL_RESERVATION_LEDGER
    if ledger is None:
        return None
    total = 0
    submitted_targets: set[str] = set()
    found = False
    for project in ledger.projects.values():
        if not ledger.project_is_active(project.project_id):
            continue
        required = int(project.required.get(ingredient, 0))
        if required <= 0:
            continue
        found = True
        if project.target_item == excluding_consumer:
            continue
        total += required
        if project.target_item:
            submitted_targets.add(project.target_item)
    return (total, frozenset(submitted_targets)) if found else None


def _belt_starved_consumer(
    client: RconClient, surface: str, force: str, item: str,
    mall_targets: dict[str, int] | None = None,
) -> str | None:
    """Why this mall item must wait for the blueprint belt reserve, or None."""
    shortfall = _belt_reserve_shortfall(client, surface, force, item, mall_targets)
    if shortfall is None:
        return None
    ingredient, floor, held, _amount = shortfall
    return (
        f"its recipe consumes {ingredient} and only {held} remain -- "
        f"active blueprints hold the reserve until stock recovers "
        f"past {floor}"
    )


def _belt_reserve_shortfall(
    client: RconClient, surface: str, force: str, item: str,
    mall_targets: dict[str, int] | None = None,
) -> tuple[str, int, int, float] | None:
    """The (ingredient, required bill, held, per-craft amount) belt-wait quad."""
    spec = LINE_RECIPES.get(item)
    if spec is None:
        return None
    stock = live_base.available_items(client, surface, force)
    for ingredient, amount in zip(
        spec["ingredients"], spec["amounts"], strict=True,
    ):
        fallback = _BELT_RESERVE_FLOORS.get(ingredient)
        if fallback is None:
            continue
        exact = _ledger_belt_commitment(
            str(ingredient), excluding_consumer=item,
        )
        if exact is None:
            floor = fallback
        else:
            submitted, submitted_targets = exact
            unsubmitted, _consumers = _queued_downstream_input_commitment(
                client, surface, force, str(ingredient), mall_targets or {},
                exclude_consumers=submitted_targets | frozenset({item}),
            )
            floor = submitted + unsubmitted
            if floor <= 0:
                continue
        held = stock.get(ingredient, 0)
        ingredient_recipe = LINE_RECIPES.get(ingredient)
        belt_line = None
        if ingredient_recipe is not None:
            try:
                belt_line = live_base.find_line(
                    client, surface, force, ingredient,
                    str(ingredient_recipe["machine"]),
                )
            except Exception:  # dry harnesses may not provide line telemetry
                belt_line = None
        if (
            ingredient == "transport-belt"
            and belt_line is not None
            and belt_line.working_count <= 0
        ):
            continue
        if held < floor + amount:
            return (str(ingredient), floor, int(held), float(amount))
    return None


def _emit_cell_delivery_stock(
    client: RconClient, surface: str, force: str, item: str, ingredient: str,
    chest: Point, local: int | None, emit: Callable[[str], None],
) -> None:
    """One read-only diagnostic for an empty cell delivery. Zero behavior
    change: every probe is guarded, nothing is submitted, and any failure
    emits a skip marker instead of raising.

    A bare `moved 0` cannot distinguish a routing stall (stock exists but
    never lands beside the requester) from consumed stock (nothing exists
    anywhere at delivery time). This names the delivery-time requester,
    local-network, and force-wide stock scopes from explicit live facts, so the
    next identical verdict needs no cross-pass pairing.
    """
    try:
        contents = live_base.chest_contents(client, surface, chest)
    except Exception:
        contents = {}
    try:
        stock = live_base.available_items(client, surface, force)
    except Exception:
        stock = {}
    try:
        transferable = live_base.transferable_items(client, surface, force).get(ingredient, 0)
    except Exception:
        transferable = "?"
    try:
        emit(
            f"  CELL DELIVERY STOCK: {ingredient} for the {item} cell "
            f"at {chest} requester={int(contents.get(ingredient, 0))} "
            f"local={int(local) if local is not None else '?'} "
            f"net={int(stock.get(ingredient, 0))} transferable={transferable}"
        )
    except Exception as error:
        emit(f"  CELL DELIVERY STOCK skipped: {error}")


def _emit_rotating_switch_stock(
    client: RconClient, surface: str, force: str, item: str,
    external_item: str, external_count: int,
    actual: Mapping[str, int], usable: Mapping[str, int],
    loans, reference_point: Point | None,
    emit: Callable[[str], None],
) -> None:
    """One read-only diagnostic for a rotating-mall prerequisite wait. Zero
    behavior change: every probe is guarded, nothing is submitted, and any
    failure emits a skip marker instead of raising.

    Cycle 13 died repeating `needs steel-plate=2, with no stock` while the
    net held 2: the shortage predicate reads ledger-allocatable (`usable`)
    stock, so flowing-but-locked units look absent on the SWITCH line. Naming
    the usable/available pair beside the prerequisite cell's requester
    contents, free pool capacity, and the active loan table lets the next
    identical verdict separate establishment latency (flowing but unspendable)
    from a true stall (nothing anywhere) without cross-pass pairing.
    """
    try:
        prerequisite = next(
            (
                loan for loan in (loans or ())
                if loan.target_item == external_item
                or getattr(loan, "step_recipe", None) == external_item
            ),
            None,
        )
    except Exception:
        prerequisite = None
    try:
        requester = (
            getattr(prerequisite, "requester_position", None)
            if prerequisite is not None else None
        )
        contents = (
            live_base.chest_contents(client, surface, requester)
            if requester is not None else None
        )
    except Exception:
        contents = None
    try:
        committed = (
            (
                mall_demand_slot_count(client, surface, reference_point)
                if _independent_mall_ready(client, surface, force)
                else mall_slot_count(client, surface, reference_point)
            )
            if reference_point is not None else None
        )
    except Exception:
        committed = None
    try:
        slot_limit = _bootstrap_mall_slot_limit(client, surface, force)
    except Exception:
        slot_limit = None
    try:
        if prerequisite is None:
            prereq_requester = "none"
        elif contents is None:
            prereq_requester = "?"
        else:
            prereq_requester = str(int(contents.get(external_item, 0)))
        table = ",".join(
            f"{holder.target_item}:{holder.step_recipe or holder.current_recipe}"
            f"@({holder.machine_position[0]:.1f},{holder.machine_position[1]:.1f})"
            for holder in (loans or ())
        ) or "-"
        emit(
            f"  ROTATING MALL STOCK: {item} waits on {external_item}="
            f"{external_count} usable={int(usable.get(external_item, 0))} "
            f"available={int(actual.get(external_item, 0))} | prereq "
            f"requester={prereq_requester} | pool "
            f"{_mall_pool_text(committed, slot_limit)}"
            f" free | loans {table}"
        )
    except Exception as error:
        emit(f"  ROTATING MALL STOCK skipped: {error}")


def _emit_no_progress_verdict_stock(
    client: RconClient, surface: str, force: str, signature: tuple,
    goal_item: str, unchanged_passes: int, ghosts_now, items_now,
    reference_point: Point | None,
    emit: Callable[[str], None],
) -> None:
    """Snapshot blocked work without changing planner decisions.

    Container stock includes other cells' reserved inputs; transferable stock
    excludes requester/buffer inventories. Neither proves delivery to this
    cell. Missing ingredients compare requester stock with one recipe craft;
    machine status is separate evidence, and failed probes remain unknown.
    """
    try:
        item = signature[0] if signature else None
        progress = signature[1] if len(signature) > 1 else None
        mall_keys = ",".join(signature[2]) if len(signature) > 2 else ""
        background_keys = (
            ",".join(signature[3]) if len(signature) > 3 else ""
        )
        plate_keys = ",".join(
            plate for plate, _ in (signature[5] if len(signature) > 5 else ())
        )
    except Exception:
        item, progress = None, None
        mall_keys, background_keys, plate_keys = "", "", ""
    try:
        actual = live_base.available_items(client, surface, force)
    except Exception:
        actual = None
    try:
        transferable = live_base.transferable_items(client, surface, force)
    except Exception:
        transferable = None
    try:
        loans = active_bootstrap_loans(client, surface, force)
    except Exception:
        loans = ()
    try:
        committed = (
            (
                mall_demand_slot_count(client, surface, reference_point)
                if _independent_mall_ready(client, surface, force)
                else mall_slot_count(client, surface, reference_point)
            )
            if reference_point is not None else None
        )
    except Exception:
        committed = None
    try:
        slot_limit = _bootstrap_mall_slot_limit(client, surface, force)
    except Exception:
        slot_limit = None
    try:
        have = (
            (str(int(actual.get(item, 0))) if actual is not None else "?") if item is not None
            else "-"
        )
        table_parts: list[str] = []
        cell_parts: list[str] = []
        for holder in (loans or ()):
            try:
                target = holder.target_item
                step = holder.step_recipe or holder.current_recipe
                held = int(actual.get(target, 0)) if actual is not None else "?"
                need = int(holder.target_count or 0)
                spare = getattr(holder, "spare_target_count", None)
                ceiling = int(spare) if spare is not None else need
                machine = holder.machine_position
                state = ("fulfilled" if held >= need else "building") if actual is not None else "?"
            except Exception:
                continue
            try:
                requester = holder.requester_position
                contents = live_base.chest_contents(
                    client, surface, requester,
                )
            except Exception:
                contents = None
            try:
                inner = ",".join(
                    f"{key}={int(value)}"
                    for key, value in sorted((contents or {}).items())
                ) or ("-" if contents is not None else "?")
                cell_parts.append(
                    f"{target}@({requester[0]:.1f},{requester[1]:.1f})"
                    f"{{{inner}}}"
                )
            except Exception:
                cell_parts.append(f"{getattr(holder, 'target_item', '?')}@?=?")
                contents = None
            if contents is None:
                missing = "?"
            else:
                try:
                    spec = LINE_RECIPES.get(step)
                    missing = "-" if spec else "?"
                    for ingredient, amount in zip(
                        (spec or {}).get("ingredients", ()),
                        (spec or {}).get("amounts", ()), strict=True,
                    ):
                        if int(contents.get(ingredient, 0)) < math.ceil(float(amount)):
                            stock = actual.get(ingredient, 0) if actual is not None else "?"
                            free = transferable.get(ingredient, 0) if transferable is not None else "?"
                            missing = f"{ingredient}(containers={stock},transferable={free})"
                            break
                except Exception:
                    missing = "?"
            try:
                asm_status = live_base.entity_status_name(
                    client, surface, machine,
                )
                asm = asm_status if asm_status is not None else "none"
            except Exception:
                asm = "?"
            table_parts.append(
                f"{target}:{step}@({machine[0]:.1f},{machine[1]:.1f}) "
                f"{held}/{need}+{ceiling} st={state} miss={missing} "
                f"asm={asm}"
            )
        try:
            pool_free: str = _mall_pool_text(committed, slot_limit)
        except Exception:
            pool_free = "?"
        emit(
            f"  NO PROGRESS VERDICT: task={item or goal_item} "
            f"progress={progress}% passes={unchanged_passes} | work "
            f"mall=[{mall_keys}] bg=[{background_keys}] "
            f"plates=[{plate_keys}] | have={have} ghosts={ghosts_now} "
            f"stock={items_now} | pool {pool_free} free | loans "
            f"{','.join(table_parts) or '-'} | cells "
            f"{';'.join(cell_parts) or '-'}"
        )
    except Exception as error:
        emit(f"  NO PROGRESS VERDICT skipped: {error}")
    _emit_no_progress_verdict_reserve(
        client, surface, force, item, emit,
    )


def _emit_no_progress_verdict_reserve(
    client: RconClient, surface: str, force: str, item: str | None,
    emit: Callable[[str], None],
) -> None:
    """One read-only diagnostic beside the non-progress verdict.

    Cycle 19 died on `splitter 0%` with the belt gate and the ledger both
    silent at the verdict: the gate held belts against a blueprint bill
    (floor 115+) while the blueprint's own sub-bill (splitter=3) was this
    very queue entry, and only 117 belts sat behind it. Name the gate's
    decomposition (held vs floor) and every active ledger reservation so
    the next identical verdict separates a legitimately short economy from
    a circular reserve the queue itself feeds.
    """
    try:
        sections: list[str] = []
        if item is not None:
            try:
                shortfall = _belt_reserve_shortfall(
                    client, surface, force, item,
                )
            except Exception:
                shortfall = None
            if shortfall is not None:
                ingredient, floor, held, amount = shortfall
                sections.append(
                    f"reserve {ingredient} held={held} floor={floor} "
                    f"bill={math.ceil(float(amount))}"
                )
        ledger = _MATERIAL_RESERVATION_LEDGER
        if ledger is not None:
            entries: list[str] = []
            for project_id, project in sorted(
                ledger.projects.items(),
                key=lambda pair: pair[1].sequence,
            ):
                try:
                    if not ledger.project_is_active(project_id):
                        continue
                    required = ",".join(
                        f"{name}={count}"
                        for name, count in sorted(
                            project.required.items()
                        )
                    ) or "-"
                    entries.append(
                        f"{project_id}:{project.target_item}@{project.state}"
                        f"[{required}]"
                    )
                except Exception:
                    continue
            if entries:
                sections.append(
                    "ledger " + " ".join(entries[:8])
                )
        if sections:
            emit(
                "  NO PROGRESS VERDICT RESERVE: task=" + str(item)
                + " | " + " | ".join(sections)
            )
    except Exception as error:
        emit(f"  NO PROGRESS VERDICT RESERVE skipped: {error}")


def _emit_iteration_limit_verdict(
    client: RconClient, surface: str, force: str, signature: tuple,
    goal_item: str, passes: int, ghosts_now, items_now,
    reference_point: Point | None,
    emit: Callable[[str], None],
) -> None:
    """One read-only diagnostic on the fatal outer-budget pass. Zero behavior
    change: delegates to the frozen-guard snapshot, which only reads live
    state and emits a skip marker instead of raising.

    Cycle 15 died on the outer 100-pass budget with the inner 12-pass guard
    silent all run (loan/pipe micro-progress kept resetting it): the fatal
    `controller_iteration_limit` verdict carries only goal/max/credits, so
    the frozen work keys, loan distances, cell contents, and pool capacity
    are emitted adjacently here instead. `passes` is the exhausted budget
    count, which identifies the outer fire next to the STUCK line.
    """
    _emit_no_progress_verdict_stock(
        client, surface, force, signature or (), goal_item,
        passes, ghosts_now, items_now, reference_point, emit,
    )


def _deliver_cell_ingredients(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    item: str, near: Point, emit: Callable[[str], None],
    requester_position: Point | None = None,
) -> bool:
    """Ship a stalled mall cell's ingredients from base stock to its network.

    A cell whose requester holds gears but no plates crafts nothing while
    plates sit in a distant provider across a logistic-network gap (live run
    18: inserters frozen 9/12 with 16 idle gears). For each ingredient the
    cell requests, place a small local provider and relocate stock into it --
    conservation-honest movement of OUR inventory, no new items."""
    spec = LINE_RECIPES.get(item)
    if spec is None:
        return False
    moved_total = 0
    try:
        for ingredient, amount in zip(
            spec["ingredients"], spec["amounts"], strict=True,
        ):
            chest = requester_position or live_base.requester_requesting(
                client, surface, ingredient, near,
            )
            if chest is None:
                continue
            local = live_base.network_item_count(
                client, surface, force, chest, ingredient,
            )
            # Network-wide stock is not requester stock. The 2026-11-14 replay
            # had the AC requester at 0 with 8 plastic in a provider ~370 tiles
            # away in the same network: the old skip saw 8 >= 2*2, moved
            # nothing, and the gate-refresh loop raised mall_loan_gate_mismatch.
            # Skip only when this chest already holds enough.
            try:
                held = live_base.chest_contents(client, surface, chest)
            except Exception:  # noqa: BLE001 -- delivery is opportunistic
                held = {}
            if float(held.get(ingredient, 0)) >= amount * 2:
                continue
            provider = live_base.nearest_container(
                client, surface, force, chest,
                names=("passive-provider-chest",),
            )
            if provider is not None and math.dist(provider, chest) <= 10.0:
                destination = provider
            else:
                # The borrowed cell can sit inside a dense belt cluster where a
                # six-tile search finds nothing. Widen the search before giving
                # up, and use the clear pole spot instead of a fixed offset. A
                # silent skip here was the 2026-11-14 replay's first hard
                # failure: the requester was fed and outside any network, the
                # delivery moved nothing, and the gate-refresh loop then raised
                # mall_loan_gate_mismatch as if the gate were wrong.
                spots = []
                for radius in (6.0, 10.0, 14.0):
                    spots = live_base.chained_clear_spots(
                        client, surface,
                        [("passive-provider-chest", 1), ("medium-electric-pole", 1)],
                        chest, step_radius=radius,
                    )
                    if len(spots) >= 2:
                        break
                spot = next(
                    (s for s in spots if s[0] == "passive-provider-chest"), None,
                )
                if spot is None:
                    emit(
                        f"  CELL DELIVERY BLOCKED: no clear provider/pole spot "
                        f"within 14 tiles of the {item} requester at {chest}; "
                        "cannot feed an unreachable cell"
                    )
                    continue
                destination = native_construction_position(*spot)
                pole = next(
                    (s for s in spots if s[0] == "medium-electric-pole"), None,
                )
                pole_position = (
                    (pole[1], pole[2]) if pole is not None
                    else (destination[0] + 2.0, destination[1])
                )
                plan = {"phases": [{
                    "name": f"deliver_{ingredient}",
                    "actions": [
                        {"action_type": "place_entity",
                         "entity": "passive-provider-chest",
                         "position": {"x": destination[0], "y": destination[1]}},
                        {"action_type": "place_entity",
                         "entity": "medium-electric-pole",
                         "position": {"x": pole_position[0], "y": pole_position[1]}},
                    ],
                }]}
                plan["surface"], plan["force"] = surface, force
                _submit(client, bridge, surface, plan,
                        f"deliver_{ingredient}", emit)
            if hasattr(client, "command"):
                ensure_logistic_coverage(client, bridge, surface, force, [chest, destination], emit)
                networks = live_base.logistic_networks_covering(client, surface, force, [chest, destination])
                if networks[0] is None or networks[0] != networks[1]:
                    emit(f"  CELL DELIVERY WAIT: requester/provider networks {networks}; no reachable delivery")
                    continue
            moved = live_base.transfer_stock(
                client, surface, ingredient,
                max(amount * 4, 20), destination,
            )
            moved_total += moved
            emit(
                f"  CELL DELIVERY: moved {moved} {ingredient} beside the "
                f"{item} cell's requester at {chest}"
            )
            if moved == 0:
                # Cycle 12 died with `moved 0 steel-plate` beside a requester
                # reading 0 while the net held 2-5. A landed delivery is
                # self-explanatory; only the empty one needs its stock triple
                # adjacently. Emit-only; planning is unchanged.
                _emit_cell_delivery_stock(
                    client, surface, force, item, ingredient, chest, local,
                    emit,
                )
    except Exception as error:  # delivery is opportunistic
        emit(f"  CELL DELIVERY skipped: {error}")
    return moved_total > 0


def _queue_starved_loan_ingredients(
    client: RconClient, surface: str, force: str, item: str, target: int,
    mall_targets: dict[str, int], priorities: PriorityList,
    emit: Callable[[str], None],
) -> None:
    """Demand assembler-made ingredients a waiting loan can never receive.

    A rotating loan waits on ingredients no cell produces, and ingredient
    production needs a demand nobody queued (2026-09-04: 170 circuits locked
    in requester WIP with zero circuit producers while inserter/fast-inserter
    loans stalled 20+ min beside 4 free pool slots). Mined/external inputs
    keep their existing paths; only assembler-made orphans with no producer,
    no covering loan, and no queued demand are added -- the queue itself
    dedupes repeats. One queued ingredient per pass: the first orphan found
    wins, whether it starves the served loan or another active holder.
    """
    try:
        loans = active_bootstrap_loans(client, surface, force)
    except Exception:
        return
    own = next((loan for loan in loans if loan.target_item == item), None)
    if own is not None:
        holders = [(own, item, target)]
    elif loans:
        # A handoff waiter holds no loan of its own, so none of the holders
        # it waits on ever get their starving ingredients demanded through
        # it (2026-09-05: inserter waited on handoff while its holders'
        # circuits had no producer and no demand, freezing rotation until
        # the guard fired). Scan every active holder instead; only served
        # loans queue their own, so without this the ingredient stays
        # unqueued forever.
        holders = [
            (holder, holder.target_item, holder.target_count)
            for holder in loans
        ]
    else:
        return
    for own, item, target in holders:
        step_recipe = (
            getattr(own, "step_recipe", None)
            or getattr(own, "current_recipe", None)
            or item
        )
        spec = LINE_RECIPES.get(step_recipe)
        if spec is None:
            continue
        try:
            stock = _transferable_or_available_stock(client, surface, force)
        except Exception:
            continue
        try:
            remaining = max(0, target - int(stock.get(item, 0)))
            product_amount = max(
                1, math.floor(float(
                    LINE_RECIPES.get(item, {}).get("product_amount", 1),
                )),
            )
            crafts = max(1, math.ceil(remaining / product_amount))
        except Exception:
            continue
        for ingredient, amount in zip(
            spec.get("ingredients", ()), spec.get("amounts", ()), strict=True,
        ):
            ingredient = str(ingredient)
            if ingredient == item:
                continue
            try:
                have = int(stock.get(ingredient, 0))
            except Exception:
                continue
            if have > 0:
                continue
            if LINE_RECIPES.get(ingredient) is None:
                continue
            try:
                if _production_started(client, surface, force, ingredient):
                    continue
            except Exception:
                continue
            if any(
                getattr(loan, "target_item", None) == ingredient
                or getattr(loan, "current_recipe", None) == ingredient
                for loan in loans
            ):
                continue
            if ingredient in mall_targets:
                continue
            need = max(1, math.ceil(float(amount) * crafts))
            mall_targets[ingredient] = max(int(mall_targets.get(ingredient, 0)), need)
            try:
                tick_now = live_base.game_tick(client)
                priorities.promote(ingredient, mall_targets[ingredient], tick_now)
            except Exception:
                pass
            emit(
                f"  MALL INGREDIENT DEMAND: {item} loan waits on {ingredient} "
                f"with no producer and none spendable -- queued {ingredient}={need}"
            )
            return


def _advance_parked_chemical_rung(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    target: str, rung: str, mall_targets: dict[str, int],
    reference_point: Point, emit: Callable[[str], None],
) -> bool:
    """Give a parked mall target one real chemical-capability action.

    Parking prevents hot borrow/restore churn, but it cannot be the only
    action: otherwise no controller path creates the oil stage the target is
    waiting for. Advance the existing chemical ladder once, and expose any
    resulting construction bill to the normal mall scheduler.
    """
    try:
        output = ensure_produced(
            client, bridge, surface, force, rung, reference_point, emit,
            upgrade_bootstrap=False, stock_target=1, allow_promotion=False,
        )
    except MaterialShortage as shortage:
        add_demands(mall_targets, shortage)
        emit(
            f"  CHEMICAL HANDOFF DEMAND: {target} advanced {rung}; "
            + ", ".join(
                f"{item}={count}"
                for item, count in sorted(shortage.required.items())
            )
            + " -- queued"
        )
        return False
    except ProductionPrerequisiteDeferred as deferred:
        emit(f"  CHEMICAL HANDOFF ACTIVE: {target} advanced {rung}; {deferred}")
        return False
    return output is not None


def _serve_mall_task(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    task, tick: int, mall_targets: dict[str, int], priorities: PriorityList,
    reference_point: Point, emit: Callable[[str], None],
) -> None:
    """Work the highest-rated construction task for one pass.

    Always spends the pass: the caller re-surveys afterwards either way.
    A shortage becomes a mall target rather than an error, which is how one
    bottleneck is pushed back a step onto the thing that actually limits it.
    """
    item, target = task.item, task.target
    ledger_target = (
        _MATERIAL_RESERVATION_LEDGER.required_stock(item)
        if _MATERIAL_RESERVATION_LEDGER is not None
        and hasattr(_MATERIAL_RESERVATION_LEDGER, "required_stock") else 0
    )
    if ledger_target > target:
        emit(
            f"  BINDING MATERIAL BILL: {item} target {target} -> "
            f"{ledger_target} from active ghost/project reservations"
        )
        target = ledger_target
    if item in _BELT_RESERVE_FLOORS:
        downstream, consumers = _queued_downstream_input_commitment(
            client, surface, force, item, mall_targets,
        )
        # A complete, active project bill has precedence over optional batch
        # spares.  Only use queued batch WIP to size a belt reserve when no
        # binding ghost bill already names the belt demand.
        if downstream > 0 and ledger_target <= 0:
            base_target = target
            target += downstream
            emit(
                f"  DOWNSTREAM RESERVE: {item} bill {base_target} + "
                + ", ".join(
                    f"{consumer}={count}" for consumer, count in consumers
                )
                + f" capped-consumer draw => {target} before spare/WIP margin"
            )
    starved_on = _belt_starved_consumer(
        client, surface, force, item, mall_targets,
    )
    if starved_on is not None:
        tick_now = live_base.game_tick(client)
        priorities.defer(item, tick_now, starved_on)
        emit(f"  PRIORITY DEFERRED: {item}; {starved_on}")
        # A wait without a waiter starves: task belt recovery so the reserve
        # rebuilds instead of stalling the run (2026-09-04: splitter waited
        # 243s on belts at 26 while nothing was tasked with making belts).
        try:
            shortfall = _belt_reserve_shortfall(
                client, surface, force, item, mall_targets,
            )
        except Exception:
            shortfall = None
        if shortfall is not None:
            ingredient, floor, _held, amount = shortfall
            # The release condition is held >= floor + the consumer's own
            # bill. Recovery must queue past that condition, not the floor
            # alone: held landing exactly at floor starves the very sub-bill
            # the ledger holds the reserve for and held can never legally
            # exceed floor (run 3, 2026-09-17: held=115 floor=115 with the
            # refinery's own splitter=3 queued behind the same gate).
            release = floor + math.ceil(float(amount))
            if mall_targets.get(ingredient, 0) < release:
                mall_targets[ingredient] = release
                try:
                    priorities.promote(ingredient, release, tick_now)
                except Exception:
                    pass
                emit(
                    f"  BELT RECOVERY: {item} waits on {ingredient}; queued "
                    f"{ingredient}={release} so the reserve rebuilds past "
                    f"the {item} craft"
                )
        return
    emit(priorities.describe(task, tick))
    loan_revision_before = _BOOTSTRAP_LOAN_PROGRESS_REVISION
    queued_before = dict(mall_targets)
    try:
        ready, output = _ensure_mall_item(
            client, bridge, surface, force, item, target, mall_targets,
            reference_point, emit, background=False,
        )
    except ProductionPrerequisiteDeferred as deferred:
        code = getattr(deferred, "code", "")
        if code not in _CHEMICAL_RUNG_PARK_CODES:
            raise
        # A chemical rung takes minutes to establish: park the target on a
        # real retry horizon instead of re-borrowing every pass (2026-09-04:
        # bulk-inserters borrowed and restored the same cell all the way to
        # a livelock trip). A rung that already produces means stale news --
        # fall through and serve normally.
        rung = (getattr(deferred, "details", {}) or {}).get("rung")
        if code == "steel_iron_retirement_wait" and not rung:
            # The iron starter's retirement is steel's upstream capability.
            rung = "iron-plate"
        elif code == "steel_power_cycle_break" and not rung:
            rung = "steel-plate"
        try:
            rung_flowing = bool(
                rung and _production_started(client, surface, force, rung)
            )
        except Exception:
            rung_flowing = False
        if rung_flowing:
            emit(
                f"  CHEMICAL HANDOFF STALE: {item} rung {rung} already "
                "produces; serving normally"
            )
            ready, output = False, None
        elif code == "steel_power_cycle_break":
            _advance_parked_chemical_rung(
                client, bridge, surface, force, item, str(rung), mall_targets,
                reference_point, emit,
            )
            priorities.defer(item, tick, str(deferred), retry_ticks=3600)
            emit(
                f"  CHEMICAL WAIT: {item} parked until {rung} establishes "
                "(retry in 60s)"
            )
            return
        else:
            rung_ready = bool(rung) and _advance_parked_chemical_rung(
                client, bridge, surface, force, item, str(rung), mall_targets,
                reference_point, emit,
            )
            if rung_ready:
                emit(
                    f"  CHEMICAL HANDOFF READY: {item} rung {rung} now has "
                    "a live output; retrying the target on the next pass"
                )
                return
            priorities.defer(item, tick, str(deferred), retry_ticks=3600)
            emit(
                f"  CHEMICAL WAIT: {item} parked until {rung} establishes "
                "(retry in 60s)"
            )
            return
    if not ready:
        stock = _transferable_or_available_stock(client, surface, force)
        if _drain_aware_pop_due(
            client, surface, force, item, target,
            int(stock.get(item, 0)),
            loan_advanced_this_pass=(
                _BOOTSTRAP_LOAN_PROGRESS_REVISION > loan_revision_before
            ),
        ):
            priorities.complete(item, live_base.game_tick(client))
            mall_targets.pop(item, None)
            emit(
                f"  DRAIN-AWARE POP: {item} met its bill of {target} "
                f"transferable while its loan keeps advancing -- a live consumer "
                f"is eating output as fast as it is made, so the demand retires "
                f"and the cell finishes spares in the background"
            )
            return
        _queue_starved_loan_ingredients(
            client, surface, force, item, target, mall_targets,
            priorities, emit,
        )
        try:
            done_at = _rationed_mall_completion_target(
                client, surface, force, item, target,
            )
            have = int(stock.get(item, 0))
            if have < done_at and hasattr(client, "command"):
                try:
                    available = int(
                        live_base.available_items(
                            client, surface, force,
                        ).get(item, 0)
                    )
                except Exception:
                    available = have
                wip = max(0, available - have)
                ghosts = 0
                try:
                    ghosts = int(
                        live_base.pending_ghost_count(client, surface, force) or 0
                    )
                except Exception:
                    ghosts = 0
                emit(
                    f"  LAGGING BUILD: {item} holds {have}/{done_at} transferable "
                    f"(bill {target} + spares); {wip} locked in requester/buffer "
                    f"WIP, {ghosts} pending ghost(s) -- "
                    "missing items keep this demand queued while the mall tops up"
                )
        except Exception:
            pass
        actual_prerequisites = _queued_mall_prerequisites(item)
        # A producer build can discover construction material outside its
        # recipe closure (the pre-steel starter's local small poles, for
        # example).  Those targets were not known when this task was picked,
        # but are just as binding as a declared cell bill: retrying the parent
        # first would otherwise keep its new shortage at priority zero.
        actual_prerequisites.update(
            other for other, queued_target in mall_targets.items()
            if other != item and queued_target > queued_before.get(other, 0)
        )
        other_pending = {
            other for other, target in mall_targets.items()
            if (
                other != item
                and other in actual_prerequisites
                and stock.get(other, 0) < target
            )
        }
        if other_pending:
            # This item depends on prerequisites still queued beside it.
            # Serving it again first would re-queue the same numbers every
            # pass while they starve behind it in the ranking (live runs
            # 11/16: landfill outranked the belts and chests it demanded).
            # Yield the rank until they are satisfied.
            tick_now = live_base.game_tick(client)
            for prerequisite in sorted(other_pending):
                priorities.promote(
                    prerequisite, mall_targets[prerequisite], tick_now,
                )
            priorities.defer(
                item, tick_now,
                "waiting on its own queued prerequisite",
            )
            emit(
                f"  PRIORITY DEFERRED: {item} behind reserved prerequisite(s) "
                + ", ".join(sorted(other_pending))
            )
            return
        if _deliver_cell_ingredients(
            client, bridge, surface, force, item, reference_point, emit,
        ):
            return
        return
    if output is None:
        if ready:
            priorities.complete(item, live_base.game_tick(client))
            mall_targets.pop(item, None)
        return
    if output is not None:
        if construction_supply_chain_is_scheduled(
            client, surface, force, item,
        ):
            line = live_base.find_line(
                client, surface, force, item,
                str(LINE_RECIPES[item]["machine"]),
            )
            if line is not None and (
                line.working_count > 0 or line.produced_count > 0
            ):
                emit(
                    f"  MALL PRODUCING: {item} and every prerequisite have "
                    "live production; construction can draw while stock builds"
                )
                priorities.complete(item, live_base.game_tick(client))
                mall_targets.pop(item, None)
                return
            if _deliver_cell_ingredients(
                client, bridge, surface, force, item, reference_point, emit,
            ):
                return
            reason = "producer exists but has not produced yet"
            priorities.defer(item, live_base.game_tick(client), reason)
            emit(f"  MALL WAIT: {item} {reason}; retaining its demand")
            return

        def expand_upstream() -> bool:
            stock = live_base.available_items(client, surface, force)
            diagnosis = diagnose_replenishment(
                item, stock,
                producer_is_live=lambda candidate: _has_producer(
                    client, surface, force, candidate,
                ),
            )
            if diagnosis.kind == "missing_producer" and diagnosis.target is not None:
                upstream = diagnosis.target
                cycle = (
                    _BOOTSTRAP_WORK_LEDGER.depend(
                        item, upstream, reason="stock_wait_missing_producer",
                    )
                    if _BOOTSTRAP_WORK_LEDGER is not None else None
                )
                if cycle is not None:
                    reason = (
                        "bootstrap recovery dependency graph reached its "
                        "bounded evidence limit"
                        if cycle.reason == "dependency_graph_limit" else
                        "bootstrap recovery dependency cycle: "
                        + " -> ".join(cycle.members)
                    )
                    priorities.defer(item, live_base.game_tick(client), reason)
                    emit(f"  PRIORITY DEFERRED: {item}; {reason}")
                    return False
                emit(
                    f"  MALL DIAGNOSIS: {item} is short because {upstream} "
                    "has no measured live producer; restoring that capability "
                    "before expanding extraction"
                )
                try:
                    ensure_produced(
                        client, bridge, surface, force, upstream,
                        reference_point, emit, upgrade_bootstrap=False,
                        stock_target=1, allow_promotion=False,
                    )
                except MaterialShortage as shortage:
                    add_demands(mall_targets, shortage)
                    emit(
                        f"  MALL REPLENISHMENT DEMAND: {upstream} needs "
                        + ", ".join(
                            f"{name}={count}"
                            for name, count in sorted(shortage.required.items())
                        )
                    )
                except ProductionPrerequisiteDeferred as deferred:
                    priorities.defer(item, live_base.game_tick(client), str(deferred))
                    emit(f"  MALL REPLENISHMENT WAIT: {upstream}; {deferred}")
                return True
            upstream = diagnosis.target
            if upstream is None:
                path = " -> ".join(diagnosis.path) or item
                reason = f"{item} has no supported replenishment route ({path})"
                priorities.defer(item, live_base.game_tick(client), reason)
                emit(f"  PRIORITY DEFERRED: {reason}")
                return False
            if upstream != item:
                emit(f"  MALL BOTTLENECK: {item} traces down to {upstream}")
            emit(f"  MALL EXPAND: considering another {upstream} extraction phase")
            try:
                build_mining_stage(
                    client, bridge, surface, force, upstream,
                    reference_point, emit, expand=True,
                )
            except StuckError as error:
                current_tick = live_base.game_tick(client)
                priorities.defer(item, current_tick, str(error))
                emit(
                    f"  PRIORITY DEFERRED: {item}; {error}; "
                    "reserved corridor remains bookmarked, nothing was submitted"
                )
                return False
            except ProductionPrerequisiteDeferred as deferred:
                current_tick = live_base.game_tick(client)
                priorities.defer(item, current_tick, str(deferred))
                emit(f"  PRIORITY DEFERRED: {item}; {deferred}")
                # The bootstrap caps name their unlock condition; queue it as
                # concrete mall work instead of letting the gate idle the
                # whole expansion ladder (live run of 2026-08-22 03:01 crashed
                # here because this deferral escaped the StuckError handler).
                if "electric-furnace" in str(deferred):
                    _queue_electric_furnace_unlock(
                        client, surface, force,
                        mall_targets, str(deferred), emit,
                    )
                    priorities.promote(
                        "electric-furnace",
                        mall_targets["electric-furnace"],
                        current_tick,
                    )
                else:
                    _queue_electric_furnace_unlock(
                        client, surface, force,
                        mall_targets, str(deferred), emit,
                    )
                return False
            return True

        def queue_expansion_shortage(shortage: MaterialShortage) -> None:
            """Return a remediation bill to normal reserved mall scheduling."""
            add_demands(mall_targets, shortage)
            emit(
                f"  MALL EXPANSION DEMAND: {shortage.stage} needs "
                + ", ".join(
                    f"{name}={count}"
                    for name, count in sorted(shortage.required.items())
                )
                + " -- queued; expansion resumes once the mall has them"
            )

        ready_reader = (
            (lambda: live_base.transferable_items(client, surface, force))
            if item in PERSISTENT_INTERMEDIATES else
            (lambda: live_base.available_items(client, surface, force))
        )
        if _BOOTSTRAP_WORK_LEDGER is not None:
            have = int(ready_reader().get(item, 0))
            observation = _BOOTSTRAP_WORK_LEDGER.observe_stock(item, target, have)
            if observation == "ready":
                ready = True
            elif observation == "stalled":
                emit(
                    f"  MALL STOCK STALLED: {item} remains {have}/{target}; "
                    "one replenishment action is eligible"
                )
                try:
                    expand_upstream()
                except MaterialShortage as shortage:
                    queue_expansion_shortage(shortage)
                return
            else:
                try:
                    current_tick = live_base.game_tick(client)
                except Exception:
                    current_tick = tick
                try:
                    priorities.defer(
                        item, current_tick,
                        f"stock {observation}: {have}/{target}", retry_ticks=600,
                    )
                except (AttributeError, KeyError, TypeError):
                    pass
                emit(
                    f"  MALL YIELD: {item} stock is {have}/{target} "
                    f"({observation}); preserving its work for the next survey"
                )
                return
        else:
            # Direct/unit callers without an episode ledger retain the legacy
            # blocking helper.  Managed runs always use the durable poll above.
            try:
                ready = wait_for_stock(
                    client, surface, force, item, target, emit,
                    on_stalled=expand_upstream, stock_reader=ready_reader,
                )
                # MALL EXPANSION DEMAND is queued if the callback discovers a bill.
            except MaterialShortage as shortage:
                queue_expansion_shortage(shortage)
                return
        if not ready:
            return
        priorities.complete(item, live_base.game_tick(client))
        mall_targets.pop(item, None)
    return


def _queued_mall_prerequisites(item: str) -> set[str]:
    """Recipe and declared cell-bill prerequisites that may outrank ``item``.

    Unrelated construction batches are peers, not prerequisites. Treating every
    queued item as a dependency made drills wait for splitters while splitters
    simultaneously waited for the active drill loan.
    """
    pending = list(LINE_RECIPES.get(item, {}).get("ingredients", ()))
    prerequisites: set[str] = set()
    while pending:
        ingredient = str(pending.pop())
        if ingredient in prerequisites or ingredient == item:
            continue
        prerequisites.add(ingredient)
        pending.extend(LINE_RECIPES.get(ingredient, {}).get("ingredients", ()))
    ledger = _MATERIAL_RESERVATION_LEDGER
    if ledger is not None:
        project = ledger.projects.get(_material_project_id(item))
        if project is not None:
            prerequisites.update(project.required)
    return prerequisites


def _electric_furnace_producer_started(
    client: RconClient, surface: str, force: str,
) -> bool:
    """Whether the mall producer for electric furnaces has demonstrably run.

    Smelting furnaces are not this producer: the item itself must be made by
    an assembling-machine line. Demand is intermittent, so requiring the
    machine to be working at the exact survey tick made a proven producer look
    unstarted; monotonic ``products_finished`` is the durable evidence.

    An assembler-tier request to ``find_line`` (without ``exact_machine``)
    surveys every native tier in one call, so an AM1 or AM3 producer counts
    exactly like AM2.
    """
    line = live_base.find_line(
        client, surface, force, "electric-furnace", "assembling-machine-2",
    )
    return bool(
        line is not None
        and (line.working_count > 0 or line.produced_count > 0)
    )


def _stocked_furnaces_cover_growth(
    client: RconClient, surface: str, force: str, recipe: str,
    planned: int, existing: int,
) -> bool:
    """Whether unreserved furnaces already in the network fund this growth.

    The bootstrap cap stops plate growth from draining furnaces nothing can
    replace. Furnaces in stock and not reserved by another owner are supply,
    not a promise of production (cohort 11: 29-35 kit electric furnaces sat
    unused while copper waited 541 times for a producer). Stock short of the
    growth keeps the cap: neither stocked nor producible still means wait.
    """
    if not hasattr(client, "command"):
        return False
    growth = planned - existing
    if growth <= 0:
        return True
    stock = _transferable_or_available_stock(client, surface, force)
    if _MATERIAL_RESERVATION_LEDGER is not None:
        stock = _MATERIAL_RESERVATION_LEDGER.allocatable_stock(
            stock, claimant=f"expand_{recipe}_system",
        )
    return stock.get(LINE_RECIPES[recipe]["machine"], 0) >= growth


def _prep_plate_extraction(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    short_plate: str, prepped: set[str], deferred_targets: dict[str, int],
    mall_targets: dict[str, int],
    reference_point: Point, emit: Callable[[str], None],
    demand_targets: Mapping[str, int] | None = None,
    pending_materials: dict[str, dict[str, int]] | None = None,
    furnace_target: int | None = None,
    excluded_drill_positions: tuple[Point, ...] = (),
) -> bool:
    """Grow one plate line to the furnace count its own prep draw implies.

    Returns whether it spent the pass. A material shortage hands the pass back
    so the mall can build the drills it is short of -- prep runs before the mall
    now, so holding on would re-hit the identical shortage forever.
    """
    available = live_base.available_items(client, surface, force)
    pending = (pending_materials or {}).get(short_plate)
    missing_pending = {
        item: count for item, count in (pending or {}).items()
        if available.get(item, 0) < count
    }
    pipeline_ready = False
    if missing_pending:
        supply_ready = all(
            construction_supply_chain_is_scheduled(
                client, surface, force, item,
            )
            for item in missing_pending
        )
        pipeline_ready = True
        if supply_ready:
            emit(
                f"  PLATE FOUNDATION PIPELINE READY: {short_plate} construction "
                "items are being produced; releasing its coherent blueprint"
            )
        else:
            emit(
                f"  PLATE FOUNDATION BLUEPRINT PRESSURE: {short_plate} still "
                "has unproduced construction items; releasing its legal additive "
                "ghosts so their exact bill stays binding"
            )
    if pending_materials is not None:
        pending_materials.pop(short_plate, None)
    plate_line = live_base.find_line(
        client, surface, force, short_plate,
        LINE_RECIPES[short_plate]["machine"],
    )
    bootstrap_line = bool(
        plate_line is not None
        and logistic_smelter_origin(tuple(
            getattr(plate_line, "machine_positions", ()) or (),
        )) is not None
    )
    targets = dict(demand_targets or {})
    for item, target in mall_targets.items():
        targets[item] = max(targets.get(item, 0), target)
    adjusted_draw = demand_adjusted_plate_draw(targets, available)
    declared_draw = adjusted_draw.get(short_plate)
    if declared_draw is None:
        if furnace_target is None:
            raise ValueError(
                f"{short_plate} has no demand-adjusted extraction rate"
            )
        spec = LINE_RECIPES[short_plate]
        declared_draw = (
            furnace_target
            * MACHINE_SPEEDS[spec["machine"]]
            * spec.get("product_amount", 1)
            / spec["craft_time"]
        )
    wanted_furnaces = (
        furnace_target if furnace_target is not None
        else smelter_count_for_draw(short_plate, declared_draw)
    )
    if (
        short_plate in BOOTSTRAP_FURNACE_CAPS
        and not _electric_furnace_producer_started(client, surface, force)
        and not (
            short_plate == "iron-plate"
            and _independent_mall_ready(client, surface, force)
        )
    ):
        cap = BOOTSTRAP_FURNACE_CAPS[short_plate]
        headroom = _bootstrap_furnace_headroom(
            client, surface, force, short_plate, cap, wanted_furnaces,
            plate_line.machine_count if plate_line is not None else 0,
        )
        if wanted_furnaces > headroom:
            emit(
                f"  BOOTSTRAP FURNACE CAP: holding {short_plate} at {headroom} "
                f"furnaces until electric-furnace production is working "
                f"(demand calculated {wanted_furnaces})"
            )
            wanted_furnaces = headroom
    deferred_target = deferred_targets.get(short_plate)
    if deferred_target is not None and wanted_furnaces <= deferred_target:
        return False
    deferred_targets.pop(short_plate, None)
    lifecycle = _bootstrap_state(short_plate)
    owned_live = (
        len(_live_bootstrap_replacement_furnaces(
            client, surface, short_plate, lifecycle,
        ))
        if lifecycle is not None and lifecycle.lifecycle_state != "pioneer"
        else 0
    )
    have = max(plate_line.machine_count if plate_line else 0, owned_live)
    if have >= wanted_furnaces:
        newly_prepped = short_plate not in prepped
        prepped.add(short_plate)
        if newly_prepped:
            emit(
                f"  PREP READY: {short_plate} has {have}/{wanted_furnaces} furnace(s)"
            )
        return newly_prepped
    emit(
        f"--- production prep: {short_plate} extraction to "
        f"{wanted_furnaces} furnace(s) for "
        f"{declared_draw:.2f}/s "
        f"(have {have}, drill phase {drill_phase_for_draw(declared_draw)}) ---"
    )
    try:
        output_source = build_mining_stage(
            client, bridge, surface, force, short_plate,
            reference_point, emit,
            # Temporary starter production is not the first managed refinery.
            # A fixed foundation request establishes or repairs its opening
            # six-furnace district; recipe-visible startup furnaces must never
            # turn foundation work into the 6 -> 12 growth policy.
            expand=(
                furnace_target is None
                and plate_line is not None
                and not bootstrap_line
            ),
            earmark_unfunded=pipeline_ready,
            excluded_drill_positions=excluded_drill_positions,
        )
        if output_source is not None:
            MANAGED_INTERMEDIATE_SOURCES[short_plate] = output_source
            emit(
                f"  PLATE SOURCE: recorded {short_plate} provider at "
                f"{output_source} for downstream logistic consumers"
            )
    except ProductionPrerequisiteDeferred as deferred:
        if deferred.state in {
            "constructing", "coverage_wait", "power_wait", "producing",
        }:
            if any(target > 0 for target in mall_targets.values()):
                # Ghost waits must not suppress their own suppliers. Keep
                # this district selected so the caller serves the mall, not
                # another expansion, without weakening the duplicate guard.
                if pending_materials is not None:
                    pending_materials[short_plate] = dict(pending or {})
                emit(
                    f"  PREP {deferred.state.upper()}: {short_plate} -- "
                    f"{deferred}; yielding to queued mall production"
                )
                return False
            emit(
                f"  PREP {deferred.state.upper()}: {short_plate} foundation -- "
                f"{deferred}; holding startup instead of advancing the goal"
            )
            consume_wait(f"{deferred.state}_{short_plate}_foundation")
            _sleep_wait(_PENDING_FOUNDATION_POLL_SECONDS)
            return True
        deferred_targets[short_plate] = wanted_furnaces
        emit(f"  PREP DEFERRED: {short_plate} extraction -- {deferred}")
        _queue_electric_furnace_unlock(
            client, surface, force, mall_targets, str(deferred), emit,
        )
        return False
    except MaterialShortage as shortage:
        # Raising a drill phase needs drills, and drills come from
        # the mall. Push the shortfall back as a mall target instead
        # of dying on it: prep is the first thing that ever asks for
        # 14 drills at once, so it is also the first thing to find
        # the base holding 8. Every other path in this loop already
        # does this -- omitting it here ended a run outright.
        add_demands(mall_targets, shortage)
        if pending_materials is not None:
            pending_materials[short_plate] = dict(shortage.required)
        emit(
            f"  PREP DEMAND: {short_plate} extraction needs "
            + ", ".join(
                f"{item}={target}"
                for item, target in sorted(shortage.required.items())
            )
            + " -- queued for the mall"
        )
        try:
            output_source = build_mining_stage(
                client, bridge, surface, force, short_plate,
                reference_point, emit,
                expand=(
                    furnace_target is None
                    and plate_line is not None
                    and not bootstrap_line
                ),
                earmark_unfunded=True,
                excluded_drill_positions=excluded_drill_positions,
            )
            if output_source is not None:
                MANAGED_INTERMEDIATE_SOURCES[short_plate] = output_source
            _mark_binding_demands(shortage)
            if pending_materials is not None:
                pending_materials.pop(short_plate, None)
            emit(
                f"  BLUEPRINT EARMARK: {short_plate} mine/refinery is staged; "
                "its exact missing construction bill now has binding priority"
            )
            return True
        except (ProductionPrerequisiteDeferred, MaterialShortage, StuckError) as error:
            # Coverage/service prerequisites may still prevent submission.
            # Keep the exact bill queued and retry without discarding the
            # collision-checked plan or allowing a later plate to spend it.
            if isinstance(error, ProductionPrerequisiteDeferred) and error.state == "constructing":
                _mark_binding_demands(shortage)
            emit(f"  BLUEPRINT EARMARK pending: {error}")
        return False
    except (StuckError, ValueError) as error:
        deferred_targets[short_plate] = wanted_furnaces
        prepped.add(short_plate)
        emit(
            f"  PREP DEFERRED: {short_plate} extraction stays at {have} "
            f"furnace(s) -- {error}"
        )
    return True


def _live_bootstrap_replacement_furnaces(
    client: RconClient, surface: str, recipe: str,
    lifecycle: BootstrapDistrictState | None = None,
) -> tuple[Point, ...]:
    """Return only real furnaces at the district's exact owned positions."""
    lifecycle = lifecycle or _bootstrap_state(recipe)
    if lifecycle is None:
        return ()
    machine = LINE_RECIPES[recipe]["machine"]
    owned = tuple(
        (float(action["position"]["x"]), float(action["position"]["y"]))
        for action in lifecycle.replacement_actions
        if action.get("entity") == machine
    )
    live_positions = live_base.live_entity_positions(
        client, surface, lifecycle.force, machine, owned,
    )
    return tuple(position for position in owned if position in live_positions)


def _direct_plate_foundation_ready(
    client: RconClient, surface: str, force: str, recipe: str,
) -> bool:
    """Whether one real, belt-fed opening module exists for `recipe`.

    Furnaces infer their recipe from inserted material. During startup a real
    six-furnace refinery can therefore appear as four recipe-visible machines
    plus two unset machines. Count an exact planner-shaped module after
    excluding requester bootstrap geometry; a recipe-only count retriggered
    iron growth before copper existed in the 2026-08-25 19:12 run.
    """
    lifecycle = _bootstrap_state(recipe)
    if lifecycle is not None:
        # A district owns exact replacement positions. Never merge nearby idle
        # furnaces: that let the stone pioneer adopt copper's six-furnace block
        # and enter retirement before stone provisioning had even begun.
        if lifecycle.lifecycle_state == "pioneer":
            return False
        positions = _live_bootstrap_replacement_furnaces(
            client, surface, recipe, lifecycle,
        )
        required = PLATE_FOUNDATION_FURNACES[recipe]
        if len(positions) < required:
            return False
        return bool(_complete_six_furnace_candidates(tuple(sorted(positions))))

    line = live_base.find_line(
        client, surface, force, recipe, LINE_RECIPES[recipe]["machine"],
    )
    if line is None:
        return False
    visible = tuple(getattr(line, "machine_positions", ()) or ())
    if logistic_smelter_origin(visible) is not None:
        return False
    positions = set(visible)
    anchor = getattr(line, "output_position", None) or (
        visible[0] if visible else None
    )
    if anchor is not None:
        idle = live_base.find_idle_machine_row(
            client, surface, force, recipe, LINE_RECIPES[recipe]["machine"],
            anchor, radius=40.0,
        )
        if idle is not None:
            positions.update(idle.machine_positions)
    required = PLATE_FOUNDATION_FURNACES[recipe]
    if len(positions) < required:
        return False
    return bool(_complete_six_furnace_candidates(tuple(sorted(positions))))


def _prep_plate_foundation(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    prepped: set[str], deferred_targets: dict[str, int],
    mall_targets: dict[str, int], reference_point: Point,
    emit: Callable[[str], None],
    background_targets: Mapping[str, int],
    pending_materials: dict[str, dict[str, int]],
) -> bool:
    """Start both metals and brick cheaply, then build opening direct modules.

    The direct starter breaks the belt construction circle without a
    requester network. Once iron, copper, and stone-brick flow, the ordinary
    six-furnace systems are attempted in the same order and their complete
    material bills remain visible to the mall.
    """
    standing_starters: dict[str, live_base.DirectPlateStarter] = {}
    for plate in PLATE_FOUNDATION_BUILD_ORDER:
        ore = LINE_RECIPES[plate]["ingredients"][0]
        starter = live_base.direct_plate_starter(
            client, surface, force, plate, ore, reference_point,
        )
        lifecycle = _bootstrap_state(plate)
        if (
            lifecycle is not None
            and (
                lifecycle.lifecycle_state in {"provisioning", "validating", "retiring"}
                or (
                    lifecycle.lifecycle_state == "released"
                    and not _direct_plate_foundation_ready(client, surface, force, plate)
                )
            )
            and lifecycle.replacement_submitted
        ):
            # Real furnace bodies may finish before their ore route and output
            # support.  Structural readiness must not bypass the persisted
            # construction reconciliation and spin on a zero output counter.
            try:
                _reconcile_submitted_bootstrap_replacement(
                    client, bridge, surface, force, lifecycle, emit,
                )
            except ProductionPrerequisiteDeferred as deferred:
                # Reconciliation deliberately advances ghost-built coverage
                # one powered roboport wave at a time. That typed deferral is
                # construction in progress, not an episode failure; retain the
                # persisted district and retry it after the normal bounded poll.
                emit(
                    f"  PLATE FOUNDATION CONSTRUCTING: {plate} submitted "
                    f"replacement waits: {deferred}; holding startup"
                )
                consume_wait(f"submitted_{plate}_foundation")
                _sleep_wait(_PENDING_FOUNDATION_POLL_SECONDS)
                return True
            except MaterialShortage as shortage:
                # A submitted district owns its exact ghosts, but it does not
                # own construction stock that another project may have
                # consumed while bots were working.  Keep the persisted
                # replacement authoritative and hand the missing item back to
                # the mall instead of aborting the whole controller pass.
                add_demands(mall_targets, shortage)
                _mark_binding_demands(shortage)
                emit(
                    f"  PLATE FOUNDATION DEMAND: {plate} submitted replacement "
                    "needs "
                    + ", ".join(
                        f"{item}={target}"
                        for item, target in sorted(shortage.required.items())
                    )
                    + " -- queued for the mall"
                )
                return False
            return True
        if _direct_plate_foundation_ready(client, surface, force, plate):
            if starter is None:
                continue
            line = live_base.find_line(
                client, surface, force, plate, LINE_RECIPES[plate]["machine"],
            )
            healthy = bool(
                line is not None
                and line.produced_count > 0
            )
            if not healthy:
                emit(
                    f"  PLATE FOUNDATION CONSTRUCTING: {plate} is structurally "
                    "complete but has not produced yet; keeping its starter"
                )
                consume_wait(f"healthy_{plate}_foundation")
                _sleep_wait(_PENDING_FOUNDATION_POLL_SECONDS)
                return True
            _retire_standing_bootstrap_cells(
                client, bridge, surface, force, plate, ore,
                reference_point, emit,
            )
            return True
        if starter is not None:
            standing_starters[plate] = starter
            continue
        # Fresh plates start with the beltless direct seed: with zero belt
        # stock the full foundation bill is unaffordable before first plates,
        # so the seed breaks the belt/plate circle (2026-09-04: skipping it
        # stalled the mall-first opening at +73s with nothing producing
        # anything). The mall cells are already placed by the earlier prep
        # step, and the seed self-retires once its foundation validates.
        if lifecycle is not None and lifecycle.lifecycle_state == "released":
            error = BootstrapLifecycleError(
                f"released {plate} replacement is no longer a complete real "
                "foundation; refusing to recreate its pioneer"
            )
            raise _bootstrap_lifecycle_stuck(plate, error) from error
        if lifecycle is not None and lifecycle.lifecycle_state != "pioneer":
            # Provisioning/validation owns recovery of the persisted district.
            # Opening another temporary producer would violate that ownership.
            continue
        try:
            _bootstrap_direct_plate_line(
                client, bridge, surface, force, plate, reference_point, emit,
            )
        except ProductionPrerequisiteDeferred as deferred:
            if deferred.code != "roboport_coverage_construction_wait":
                raise
            emit(
                f"  PLATE STARTER COVERAGE WAIT: {plate} -- {deferred}; "
                "re-observing the bot-built roboport wave before retrying"
            )
            consume_wait(f"coverage_{plate}_starter")
            _sleep_wait(_PENDING_FOUNDATION_POLL_SECONDS)
        except MaterialShortage as error:
            add_demands(mall_targets, error)
            emit(
                f"  PLATE STARTER PENDING: {plate} needs {error.required}; "
                "queued its construction items"
            )
        return True
    for plate in PLATE_FOUNDATION_BUILD_ORDER:
        if _direct_plate_foundation_ready(client, surface, force, plate):
            continue
        emit(
            f"PLATE FOUNDATION: establishing {plate} "
            f"({PLATE_FOUNDATION_FURNACES[plate]} furnaces) before expansion"
        )
        starter = standing_starters.get(plate)
        excluded_positions = (
            (
                starter.drill_position,
                *starter.additional_drill_positions,
            )
            if starter is not None else ()
        )
        return _prep_plate_extraction(
            client, bridge, surface, force, plate, prepped,
            deferred_targets, mall_targets, reference_point, emit,
            background_targets, pending_materials,
            furnace_target=PLATE_FOUNDATION_FURNACES[plate],
            excluded_drill_positions=excluded_positions,
        )
    return False


def _queue_electric_furnace_unlock(
    client: RconClient, surface: str, force: str,
    mall_targets: dict[str, int], deferred_text: str,
    emit: Callable[[str], None],
) -> None:
    """Turn the bootstrap cap's named unlock into concrete mall work.

    The cap holds plate growth until an electric-furnace PRODUCER works; a
    deferral that only waits never builds one, so the whole expansion ladder
    idled at 12 furnaces while every downstream cell starved on plates (live
    run of 2026-08-22 03:54). Queueing the producer lets the normal mall
    recursion chain its prerequisites (steel, stone-brick, circuits) into real
    passes.

    The demand is one MORE furnace than the force already owns: a flat target
    of 1 was retired by the survey the moment it saw idle starter stock, so
    the gate requeued and was re-retired every pass while the producer line
    never ran (live run of 2026-08-24 02:38 livelocked to STUCK this way).
    Requiring new production is what actually lifts the cap.
    """
    if "electric-furnace" not in deferred_text:
        return
    owned = int(
        live_base.available_items(client, surface, force)
        .get("electric-furnace", 0)
    )
    add_demands(mall_targets, MaterialShortage(
        "unlock_plate_expansion", {"electric-furnace": owned + 1}, {},
    ))
    emit(
        "  GATE WORK: queued an electric-furnace producer -- "
        "the cap lifts once it is working"
    )


def _prep_the_belt_cell(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    prepped: set[str], mall_targets: dict[str, int],
    reference_point: Point, emit: Callable[[str], None],
) -> bool:
    """Stand up the transport-belt producer BEFORE any mine spends stock.

    The user standard, 2026-08-22: the mall's belt assembler belongs in place
    first -- mines then draw from a replenishing producer instead of draining
    a finite starter reserve they can never refill while plates are still
    bootstrapping. The compact cell itself costs no belts (requester-fed), so
    this cannot recurse into the shortage it prevents.

    Returns whether the pass was spent; once prepped it never runs again."""
    if _BELT_CELL_PREP_KEY in prepped:
        return False
    emit(
        "--- production prep: transport-belt cell before any mine spends "
        "the belt reserve ---"
    )
    try:
        ensure_produced(
            client, bridge, surface, force, "transport-belt", reference_point,
            emit, upgrade_bootstrap=False, stock_target=1,
            minimum_machines=1, allow_promotion=False, temporary_mall=True,
        )
    except MaterialShortage as shortage:
        add_demands(mall_targets, shortage)
        emit(
            "  PREP BLOCKED: transport-belt cell needs "
            + ", ".join(
                f"{item}={count}"
                for item, count in sorted(shortage.required.items())
            )
            + " -- handing the pass to the mall"
        )
        return False
    except ProductionPrerequisiteDeferred as deferred:
        emit(f"  BELT CELL DEFERRED: {deferred}")
        return False
    prepped.add(_BELT_CELL_PREP_KEY)
    emit("  PREP READY: transport-belt cell is producing")
    return True


_BELT_CELL_PREP_KEY = "_belt_cell"


def _unborrowed_recipe_positions(
    client: RconClient, surface: str, force: str, line,
) -> tuple[Point, ...]:
    """Recipe-line machines that are NOT active loan borrowers.

    Offline harness clients (no RCON) read no loans, so every machine counts
    as an ordinary line and the caller keeps the old produced-before proof.
    """
    if not hasattr(client, "command"):
        return tuple(line.machine_positions)
    try:
        loaned = {
            tuple(map(float, loan.machine_position))
            for loan in active_bootstrap_loans(client, surface, force)
        }
    except Exception:  # noqa: BLE001 -- offline client fakes cannot answer RCON
        return tuple(line.machine_positions)
    return tuple(
        position for position in line.machine_positions
        if tuple(map(float, position)) not in loaned
    )


def _production_started(
    client: RconClient, surface: str, force: str, item: str, *, bridge: object | None = None,
) -> bool:
    """Whether an upstream line is working now or has produced before.

    For assembler-tier items the lifetime counter cannot prove *this* recipe
    produced anything: `products_finished` survives a recipe swap, and the
    rotating loan machinery re-purposes recipe assemblers on exactly those
    recipes (live 2026-09-18: a loaned gear cell carrying recipe
    assembling-machine-2 with zero AM2 output read produced, so tier
    capability claimed the base makes tier 2; every fresh quad top cell then
    ordered two tier-2 machines the base could never make and the run died at
    the AM2 bootstrap seam). A tier item whose recipe machines are all active
    loan borrowers proves nothing; a real line does, even years idled.
    """
    def observed(result, basis, line=None):
        operation_facts.record("production_capability", item=item, result=result, basis=basis,
                               surface=surface, force=force, machine=None if spec is None else spec["machine"],
                               query_evidence={"query_id": queries[0]["query_id"],
                                               "correlation": queries[0]["correlation"]} if len(queries) == 1 else {
                                   "query_id": None, "correlation": {"state": "unknown", "reason": "line query not retained"}},
                               line=None if line is None else {
                                   key: getattr(line, key, None) for key in (
                                       "recipe", "machine_count", "working_count", "produced_count",
                                       "machine_positions", "live_machine_count", "output_blocked_ready_count",
                                   )})
        return result
    queries = []
    spec = LINE_RECIPES.get(item)
    if spec is None:
        return observed(True, "no_catalog_spec")
    with operation_facts.collect("line_query") as queries:
        excluded = (
            _excluded_science_chemical_positions(bridge, surface, force, item)
            if spec["machine"] == "chemical-plant" else frozenset()
        )
        line = live_base.find_line(
            client, surface, force, item, spec["machine"],
            **({"exclude_positions": excluded} if excluded else {}),
        )
    if line is None:
        return observed(False, "no_matching_line")
    if item == "advanced-circuit" and not _unborrowed_recipe_positions(client, surface, force, line):
        # A finite seed supplies a bill, not standing production capability.
        return observed(False, "finite_advanced_circuit_borrowers_only", line)
    if getattr(line, "working_count", 0) > 0:
        return observed(True, "working_machine", line)
    produced = getattr(line, "produced_count", 0) > 0
    if not produced:
        return observed(False, "no_working_or_historical_crafts", line)
    if item not in live_base.ASSEMBLER_TIERS:
        return observed(True, "historical_non_tier_crafts", line)
    return observed(bool(_unborrowed_recipe_positions(client, surface, force, line)),
                    "unborrowed_tier_positions", line)


def _core_mall_producer_ready(client, surface, force, item):
    """Installed, stocked mall capacity is ready even before its first craft.

    This is not chemical-capability proof. Temporary recipe loans also remain
    excluded from the stock-capped permanent-cell exception.
    """
    if _production_started(client, surface, force, item):
        return True
    if not hasattr(client, "command"):
        return False
    capped = live_base.stock_capped_mall_positions(client, surface, force, item)
    if not capped:
        return False
    borrowed = {loan.machine_position for loan in active_bootstrap_loans(client, surface, force)}
    return any(position not in borrowed for position in capped)


def _power_storage_capability_started(
    client: RconClient, surface: str, force: str,
) -> bool:
    """Whether accumulator demand can advance without opening oil early."""
    if "accumulator" in LINE_RECIPES and _production_started(
        client, surface, force, "accumulator",
    ):
        return True
    return _independent_mall_ready(client, surface, force)


def _power_generation_capability_started(
    client: RconClient, surface: str, force: str,
) -> bool:
    """Whether advanced circuits have released power-unit construction."""
    if not hasattr(client, "command"):
        return True
    return "advanced-circuit" in LINE_RECIPES and _production_started(
        client, surface, force, "advanced-circuit",
    )


def _independent_mall_ready(
    client: RconClient, surface: str, force: str,
) -> bool:
    """Whether advanced circuits have released permanent per-item mall cells."""
    if not hasattr(client, "command"):
        return False
    return "advanced-circuit" in LINE_RECIPES and _production_started(
        client, surface, force, "advanced-circuit",
    )


def _core_mall_prerequisites(
    client: RconClient, surface: str, force: str, item: str, target_count: int = 1,
) -> tuple[str, ...]:
    """Return the unstarted inputs that must precede a logistic chest cell.

    The recipe catalog is installed at run start, so the gate follows the
    live recipe rather than assuming every modded chest has the same bill.
    ``steel-chest`` and ``advanced-circuit`` are ordered deliberately because
    the latter must not be admitted until ``ensure_produced`` has walked the
    oil/plastic chemical ladder.
    """
    if item not in _CORE_MALL_RECIPE_ITEMS:
        return ()
    spec = LINE_RECIPES.get(item)
    if spec is None:
        return ()
    ingredient_amounts = {
        str(ingredient): int(amount)
        for ingredient, amount in zip(
            spec.get("ingredients", ()), spec.get("amounts", ()), strict=True,
        )
    }
    stock: dict[str, int] | None = None
    prerequisites: list[str] = []
    for prerequisite in _CORE_MALL_PREREQUISITE_ORDER:
        if prerequisite not in ingredient_amounts:
            continue
        if _production_started(client, surface, force, prerequisite):
            continue
        if prerequisite in _CORE_MALL_TEMPORARY_PREREQUISITES:
            # Delivered seeds may fund a bill after their loan has restored;
            # requester WIP does not count as transferable consumer funding.
            if stock is None:
                stock = _transferable_or_available_stock(client, surface, force)
            required = ingredient_amounts[prerequisite]
            if prerequisite == "advanced-circuit":
                required *= math.ceil(max(1, target_count) / max(1, spec.get("product_amount", 1)))
            if stock.get(prerequisite, 0) >= required:
                continue
        if (
            prerequisite == "steel-chest"
            and not _production_started(client, surface, force, "steel-plate")
        ):
            # A steel-chest batch is deliberately temporary, but its steel
            # input is not.  Establish the dedicated furnace capability
            # before borrowing a mall cell, otherwise that loan can only
            # request zero steel and block the chemical ladder from opening
            # the source that would satisfy it.
            prerequisites.append("steel-plate")
        prerequisites.append(prerequisite)
    return tuple(prerequisites)


def _core_mall_wait_spent_pass(
    configuration_before: int, deferred: ProductionPrerequisiteDeferred | None = None,
    *, wait_key: str = "core_mall",
) -> bool:
    """Yield supply waits to ready peers; re-observe changed cells and coverage."""
    if deferred is not None and deferred.code == "roboport_coverage_construction_wait":
        consume_wait(wait_key)
        _sleep_wait(_PENDING_FOUNDATION_POLL_SECONDS)
        return True
    return _BOOTSTRAP_LOAN_CONFIGURATION_REVISION != configuration_before



def _core_mall_seed_target(item: str, prerequisite: str, mall_targets: Mapping[str, int]) -> int:
    """Ingredient bill for the current chest demand, with no reserve multiplier."""
    spec = LINE_RECIPES[item]
    crafts = math.ceil(max(1, mall_targets.get(item, 1)) / max(1, spec.get("product_amount", 1)))
    amount = dict(zip(spec.get("ingredients", ()), spec.get("amounts", ()), strict=True))[prerequisite]
    return max(1, math.ceil(crafts * amount))


def _prepare_core_mall_prerequisite(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    item: str, mall_targets: dict[str, int], reference_point: Point,
    emit: Callable[[str], None],
) -> bool | None:
    """Start one missing chest prerequisite and spend the current pass.

    ``True`` means a stage, changed cell, or coverage wait consumed this pass;
    ``False`` hands a supply wait or shortage to the mall in the same pass;
    ``None`` means the core recipe is admitted. Steel chests are a finite
    borrowed-mall batch; advanced circuits seed their current bill in the mall.
    """
    prerequisites = _core_mall_prerequisites(
        client, surface, force, item, max(1, mall_targets.get(item, 1)),
    )
    if not prerequisites:
        return None
    prerequisite = prerequisites[0]
    emit(
        f"  CORE MALL WAIT: {item} is gated on {prerequisite}; "
        "establishing the prerequisite before admitting its recipe"
    )
    configuration_before = _BOOTSTRAP_LOAN_CONFIGURATION_REVISION
    try:
        # Steel chests must stay inside the temporary mall until it is
        # self-sustaining. In particular, never upgrade this one-chest seed
        # into the generic conversion layout: that layout rate-sizes several
        # requester feeders for two assemblers. Advanced circuits pass their
        # oil/plastic ladder before borrowing an existing cell for the bill.
        ensure_produced(
            client, bridge, surface, force, prerequisite, reference_point,
            emit,
            upgrade_bootstrap=prerequisite != "steel-chest",
            temporary_mall=prerequisite == "steel-chest",
            stock_target=(
                _core_mall_seed_target(item, prerequisite, mall_targets)
                if prerequisite == "advanced-circuit" else 1
            ),
            minimum_machines=1, allow_promotion=False,
        )
    except MaterialShortage as shortage:
        add_demands(mall_targets, shortage)
        emit(
            f"  CORE MALL WAIT: {item} cannot fund {prerequisite}; "
            + ", ".join(
                f"{name}={count}"
                for name, count in sorted(shortage.required.items())
            )
            + " -- handing the pass to the mall"
        )
        return False
    except ProductionPrerequisiteDeferred as deferred:
        emit(
            f"  CORE MALL WAIT: {item} prerequisite {prerequisite} -- "
            f"{deferred}"
        )
        return _core_mall_wait_spent_pass(
            configuration_before, deferred, wait_key=f"coverage_{item}_prerequisite",
        )
    return True


def _baseline_recipe_ready(
    client: RconClient, surface: str, force: str, recipe: str,
) -> bool:
    """Whether baseline prep can build `recipe` without recursive bootstrap."""
    return all(
        _production_started(client, surface, force, ingredient)
        for ingredient in LINE_RECIPES[recipe]["ingredients"]
    )


def _reclaim_spent_demand_slot_for_prep(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    recipe: str, reference_point: Point, emit: Callable[[str], None],
    mall_targets: dict[str, int], *, minimum_machines: int,
    stock_target: int | None = None,
) -> bool:
    """Convert one spent demand-owned cell in place to a slot-capped recipe.

    A phase-bounded pool can fill with demand-owned cells whose demands
    complete (drills, assemblers), and then another recipe cannot claim a
    slot: the cap deferral spins forever because no line promotion frees one
    (2026-09-04: circuit prep blocked at 8/8 while the drill/AM1 cells sat
    idle with their demands met). A cell is convertible only when it makes a
    rationed batch item outside the standing/anchor/core sets, hosts no loan,
    has no queued demand, and sits idle with stock on hand. Conversion
    reconfigures the existing assembler, requester section, provider, and
    stock gate in place -- no ghosts, no churn -- and leaves a paired
    companion half untouched. Returns whether a conversion was submitted.
    """
    independent_mall = _independent_mall_ready(client, surface, force)
    committed = (
        mall_demand_slot_count(client, surface, reference_point)
        if independent_mall else
        mall_slot_count(client, surface, reference_point)
    )
    if not _mall_slot_cap_reached(
        committed, _bootstrap_mall_slot_limit(client, surface, force),
    ):
        return False
    try:
        stock = _transferable_or_available_stock(client, surface, force)
    except Exception:
        return False
    try:
        busy_origins = {
            _loan_cell_origin(loan)
            for loan in active_bootstrap_loans(client, surface, force)
        }
    except Exception:
        busy_origins = set()
    for donor in sorted(RATIONED_MALL_BATCH_ITEMS):
        if donor in BASELINE_MACHINES or donor in _MALL_RECIPE_ANCHORS:
            continue
        if donor in CORE_MALL_PRODUCERS or donor in PERSISTENT_INTERMEDIATES:
            continue
        if donor in mall_targets:
            continue
        try:
            if int(stock.get(donor, 0)) < 1:
                continue
        except Exception:
            continue
        spec = LINE_RECIPES.get(donor)
        if spec is None:
            continue
        try:
            line = live_base.find_line(
                client, surface, force, donor, str(spec["machine"]),
                include_ghosts=False,
            )
        except Exception:
            continue
        if line is None or line.machine_count < 1:
            continue
        if getattr(line, "working_count", 1) > 0:
            continue
        for machine_position in line.machine_positions:
            try:
                located = locate_mall_cell(machine_position, reference_point)
            except Exception:
                continue
            if located is None:
                continue
            origin, side = located
            if independent_mall and not mall_slot_is_demand(
                machine_position, reference_point,
            ):
                continue
            if origin in busy_origins:
                continue
            return _convert_mall_cell_to_recipe(
                client, bridge, surface, force, donor, machine_position,
                origin, side, recipe, reference_point, emit,
                minimum_machines=minimum_machines,
                stock_target=stock_target,
            )
    return False


def _convert_mall_cell_to_recipe(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    donor: str, machine_position: Point, origin: tuple[int, int], side: str,
    recipe: str, reference_point: Point, emit: Callable[[str], None], *,
    minimum_machines: int, stock_target: int | None = None,
) -> bool:
    """Reconfigure one demand-owned half in place to a standing recipe."""
    if not _mall_gate_positions(bridge, surface, force, (machine_position,)):
        return False  # A dedicated science machine is not a mall half.
    requester_position = (origin[0] + 4.5, origin[1] + 1.5)
    try:
        machine = live_base.entity_at(client, surface, machine_position)
        requester = live_base.entity_at(client, surface, requester_position)
    except Exception:
        return False
    if (
        not machine or machine["name"] not in live_base.ASSEMBLER_TIERS
        or not requester or requester["name"] != "requester-chest"
    ):
        return False
    machine_name = str(machine["name"])
    spec = LINE_RECIPES.get(recipe)
    if spec is None:
        return False
    requests = recipe_group_requests(spec["ingredients"], spec["amounts"])
    requester_action = {
        "action_type": "configure_entity",
        "entity": "requester-chest",
        "position": {"x": requester_position[0], "y": requester_position[1]},
        "clear_logistic_groups": [
            recipe_group_name(donor),
            recipe_group_name(donor, side),
        ],
        "logistic_sections": [{
            "group": recipe_group_name(recipe, side),
            "requests": requests,
            "multiplier": _released_request_multiple(
                client, surface, force,
                standard_mall_request_multiplier(
                    machine_name, spec["craft_time"],
                ),
            ),
        }],
    }
    target = max(1, stock_target or minimum_machines)
    gate_action = generate_mall_stock_gate_update(
        recipe, machine_name, [machine_position], target,
    )["phases"][0]["actions"]
    actions: list[dict] = [requester_action]
    actions.extend(
        {**action, "action_type": "configure_entity"} for action in gate_action
    )
    try:
        provider_position = _paired_mall_provider(
            client, surface, [machine_position],
        )
    except Exception:
        provider_position = None
    if provider_position is not None:
        if _session_lever("quad_mall_packing") and packed_quad_partner(
            client, surface, machine_position, reference_point,
        ):
            for action in actions[1:]:
                action["chest_gate"] = chest_gate(recipe, provider_position, packed_quad_chest_cap(recipe))
        try:
            shared = mall_slot_uses_shared_provider(
                client, surface, machine_position, reference_point,
            )
        except Exception:
            shared = True
        if shared:
            # One chest serves both halves: a count limit names one item, so
            # shared providers stay open and the canonical limit is untouched.
            provider_action = generate_mall_provider_limit_update(
                recipe, provider_position, 0, fill_chest=True,
            )["phases"][0]["actions"][0]
        else:
            provider_action = generate_mall_provider_limit_update(
                recipe, provider_position,
                _canonical_mall_provider_limit(
                    surface, force, recipe, target,
                ),
            )["phases"][0]["actions"][0]
        actions.append({**provider_action, "action_type": "configure_entity"})
    plan = {"phases": [{
        "name": f"reclaim_mall_{donor}_to_{recipe}",
        "actions": actions,
    }]}
    plan["surface"], plan["force"] = surface, force
    _submit(
        client, bridge, surface, plan, f"reclaim_mall_{donor}_to_{recipe}",
        emit,
    )
    _MALL_REFRESH_SIGNATURES.clear()
    emit(
        f"  MALL SLOT RECLAIM: converted the spent {donor} demand cell at "
        f"{machine_position} in place to standing {recipe}; no new slot spent"
    )
    return True


def _prep_reclaims_capped_slot(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    recipe: str, reference_point: Point, emit: Callable[[str], None],
    mall_targets: dict[str, int], deferred: ProductionPrerequisiteDeferred,
    *, minimum_machines: int,
) -> bool | None:
    """Try slot reclaim when a standing prep cell hits the pool cap.

    Returns True when a conversion was submitted (pass spent, re-survey next
    pass), False when the mall should take the pass (unreclaimable cap still
    allows loan rotation inside the pool), and None when this deferral is
    not a cap block at all.
    """
    if getattr(deferred, "code", "") != "bootstrap_mall_slot_cap":
        return None
    if _reclaim_spent_demand_slot_for_prep(
        client, bridge, surface, force, recipe, reference_point, emit,
        mall_targets, minimum_machines=minimum_machines,
    ):
        return True
    emit(
        f"  PREP CAPPED: {recipe} needs a slot and no spent demand cell is "
        "reclaimable -- handing the pass to the mall"
    )
    return False


def _prep_intermediate(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    prepped: set[str], mall_targets: dict[str, int], reference_point: Point,
    emit: Callable[[str], None],
) -> bool:
    """Fill the next standing mall cell in the prep set, deepest feeder first.

    The opening six build mall-first: every pending baseline recipe is
    attempted immediately, with no wait for its ingredients to produce. Plate
    and construction shortages route to the mall and the plate foundations
    through the usual shortage/deferral handoffs below.

    Returns whether it spent the pass; False yields to construction or the
    goal, including when the prep set is complete.
    """
    if _BLOCKING_MALL_ITEMS:
        # Required feeders are established by the selected batch's dependency
        # path. Standing topology must not intercept an already binding bill.
        # Keep this handoff even if the survey just retired the last item:
        # the foundation must observe completion before prep consumes the pass.
        return False
    pending = [r for r in baseline_build_order() if r not in prepped]
    if pending:
        recipe = pending[0]
        # Keep custom/test prep orders and demand-driven feeder admission
        # compatible with the reduced four-slot baseline: recipes removed
        # from the standing set (circuits/belts) default to one requested
        # machine when explicitly queued.
        wanted = BASELINE_MACHINES.get(recipe, 1)
        line = live_base.find_line(
            client, surface, force, recipe, LINE_RECIPES[recipe]["machine"],
        )
        if line is not None and line.machine_count >= wanted:
            try:
                ensure_produced(
                    client, bridge, surface, force, recipe, reference_point, emit,
                    upgrade_bootstrap=False, stock_target=wanted,
                    minimum_machines=wanted, allow_promotion=False,
                )
            except MaterialShortage as shortage:
                add_demands(mall_targets, shortage)
                emit(
                    f"  PREP BLOCKED: {recipe} needs "
                    + ", ".join(
                        f"{item}={target}"
                        for item, target in sorted(shortage.required.items())
                    )
                    + " -- handing the pass to the mall"
                )
                return False
            except ProductionPrerequisiteDeferred as deferred:
                # ensure_produced may have reconfigured this existing cell as
                # a rotating bootstrap loan. That is successful work for this
                # pass; re-observe it on the next pass instead of treating its
                # supply-wait signal as an unhandled controller failure.
                reclaimed = _prep_reclaims_capped_slot(
                    client, bridge, surface, force, recipe, reference_point,
                    emit, mall_targets, deferred, minimum_machines=wanted,
                )
                if reclaimed is None:
                    emit(f"  PREP WAIT: {recipe} -- {deferred}")
                    return True
                return bool(reclaimed)
            prepped.add(recipe)
            emit(f"  PREP READY: {recipe} has {line.machine_count}/{wanted} machine(s)")
            return True
        have = line.machine_count if line else 0
        emit(
            f"--- production prep: {recipe} to {wanted} machine(s) "
            f"(have {have}) ---"
        )
        try:
            ensure_produced(
                client, bridge, surface, force, recipe, reference_point, emit,
                upgrade_bootstrap=False, stock_target=wanted,
                minimum_machines=wanted, allow_promotion=False,
            )
        except MaterialShortage as shortage:
            # Yield the pass to the mall rather than keeping it. Prep runs
            # FIRST, so holding on here would re-hit the identical shortage
            # every pass and never reach the mall block that builds the missing
            # part -- a spin the livelock guard would eventually abort.
            add_demands(mall_targets, shortage)
            emit(
                f"  PREP BLOCKED: {recipe} needs "
                + ", ".join(
                    f"{item}={target}"
                    for item, target in sorted(shortage.required.items())
                )
                + " -- handing the pass to the mall"
            )
            return False
        except ProductionPrerequisiteDeferred as deferred:
            # An ingredient recursion can hit a bootstrap gate (e.g. fast-belt
            # or furnace caps); like a shortage it is the mall's turn until
            # the named prerequisite exists -- not a reason to crash the run.
            # A pool-cap block instead tries slot reclaim before yielding.
            reclaimed = _prep_reclaims_capped_slot(
                client, bridge, surface, force, recipe, reference_point,
                emit, mall_targets, deferred, minimum_machines=wanted,
            )
            if reclaimed is None:
                emit(f"  PREP BLOCKED: {recipe} -- {deferred}")
            return bool(reclaimed)
        return True  # built one stage (or all of it); re-survey and carry on
    return False


def _prep_core_mall(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    prepped: set[str], mall_targets: dict[str, int], reference_point: Point,
    emit: Callable[[str], None],
) -> bool:
    """Promote the rationed mall into five self-sustaining core cells."""
    if _BLOCKING_MALL_ITEMS or any(
        item in _GOAL_CRITICAL_MALL_ITEMS and int(target) > 0
        for item, target in mall_targets.items()
    ):
        # Required feeders still run through the selected batch's dependency
        # path; optional permanent-cell promotion cannot outrank construction
        # or a goal-critical logistic-chest demand. This keeps all eight
        # pre-advanced-circuit slots available to the actual goal closure.
        return False
    for item in CORE_MALL_PRODUCERS:
        key = f"_core_mall:{item}"
        if key in prepped:
            continue
        if _core_mall_producer_ready(client, surface, force, item):
            prepped.add(key)
            emit(f"  CORE MALL READY: {item} has independent production or a satisfied stock cap")
            return True
        emit(f"--- core mall promotion: permanent {item} producer ---")
        prerequisite_pass = _prepare_core_mall_prerequisite(
            client, bridge, surface, force, item, mall_targets,
            reference_point, emit,
        )
        if prerequisite_pass is not None:
            return prerequisite_pass
        configuration_before = _BOOTSTRAP_LOAN_CONFIGURATION_REVISION
        # Core promotion is the one pre-logistics demand that must be able to
        # reclaim capacity from the active phase-bounded pool. A stocked seed item
        # would otherwise make _rationed_mall_batch return early, after which
        # _build_assembled_stage sees 10/10 and defers forever.  Force the
        # rotating-batch path so it can borrow an existing non-anchor cell;
        # completion promotes that same cell in _submit_bootstrap_loan.
        if (
            not _independent_mall_ready(client, surface, force)
            and _mall_slot_cap_reached(
                mall_slot_count(client, surface, reference_point),
                _bootstrap_mall_slot_limit(client, surface, force),
            )
        ):
            try:
                if _rationed_mall_batch(
                    client, bridge, surface, force, item, 1,
                    reference_point, emit, force_temporary=True,
                ):
                    return _core_mall_wait_spent_pass(configuration_before)
            except MaterialShortage as shortage:
                add_demands(mall_targets, shortage)
                emit(
                    f"  CORE MALL WAIT: {item} reserves its complete cell; "
                    + ", ".join(
                        f"{name}={count}"
                        for name, count in sorted(shortage.required.items())
                    )
                    + " -- handing the pass to the mall"
                )
                return False
            except ProductionPrerequisiteDeferred as deferred:
                # Recipe-loan handoffs are expected live transitions.  The
                # forced path used to let this signal escape and terminate the
                # controller before it could re-observe the restored cell.
                emit(f"  CORE MALL BATCH: {item} waits while {deferred}")
                return _core_mall_wait_spent_pass(configuration_before, deferred)
        try:
            ensure_produced(
                client, bridge, surface, force, item, reference_point, emit,
                upgrade_bootstrap=False, stock_target=1,
                minimum_machines=1, allow_promotion=False,
            )
        except MaterialShortage as shortage:
            add_demands(mall_targets, shortage)
            emit(
                f"  CORE MALL WAIT: {item} reserves its complete cell; "
                "rationed batches will make "
                + ", ".join(
                    f"{name}={count}"
                    for name, count in sorted(shortage.required.items())
                )
            )
            return False
        except ProductionPrerequisiteDeferred as deferred:
            emit(f"  CORE MALL BATCH: {item} waits while {deferred}")
            return _core_mall_wait_spent_pass(configuration_before, deferred)
        return True
    return False


def _promote_mall_after_iron(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    mall_targets: dict[str, int], reference_point: Point,
    emit: Callable[[str], None],
) -> bool:
    """Start AM2 replacement after the owned iron foundation proves output."""
    iron = _bootstrap_state("iron-plate")
    if iron is None or iron.measured_output_count <= 0:
        return False
    if not _direct_plate_foundation_ready(client, surface, force, "iron-plate"):
        return False
    # Keep AM1 replacement stock available for the reserved dense bank first.
    # Upgrading the opening cells before the top/bottom expansion can reserve
    # the exact AM1s needed to move from the three visible cells to twelve
    # slots, leaving the mall stuck behind its own upgrade demand.
    if _dense_bootstrap_mall_enabled(client, surface, force):
        try:
            committed = mall_slot_count(client, surface, reference_point)
        except Exception:
            committed = 0
        if committed < DEMAND_MALL_SLOT_TARGET:
            emit(
                f"  MALL UPGRADE DEFERRED: dense expansion is at "
                f"{committed}/{DEMAND_MALL_SLOT_TARGET} slots; reserving "
                "AM1 stock for the top/bottom mall bank first"
            )
            return False
    return _upgrade_bootstrap_mall(
        client, bridge, surface, force, mall_targets, reference_point, emit,
        assemblers_only=True,
    )


def _upgrade_bootstrap_mall(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    mall_targets: dict[str, int], reference_point: Point,
    emit: Callable[[str], None], *, assemblers_only: bool = False,
) -> bool:
    """Self-fund and order in-place tier upgrades for the compact mall.

    The controller starts exclusively from assembler-1s and regular inserters.
    Once the upgrade producer has demonstrably run, it holds a
    small construction reserve and consumes only the surplus in exact native
    bot upgrade orders. Pending orders are excluded from the next survey.
    """
    stock = live_base.transferable_items(client, surface, force)
    if _MATERIAL_RESERVATION_LEDGER is not None:
        stock = _MATERIAL_RESERVATION_LEDGER.allocatable_stock(stock)
    upgrades = (
        ("assembling-machine-1", "assembling-machine-2"),
        ("inserter", "fast-inserter"),
    )
    try:
        busy_upgrade_positions = {
            tuple(loan.machine_position)
            for loan in active_bootstrap_loans(client, surface, force)
        }
    except Exception:
        busy_upgrade_positions = set()
    for source, target in upgrades:
        if assemblers_only and source != "assembling-machine-1":
            continue
        positions = [
            position for position in mall_entity_positions(
                client, surface, force, reference_point, source,
            )
            if tuple(position) not in busy_upgrade_positions
        ]
        if not positions:
            continue
        wanted = len(positions) + UPGRADE_RESERVE
        held = int(stock.get(target, 0))
        if held <= UPGRADE_RESERVE or not _production_started(client, surface, force, target):
            if mall_targets.get(target, 0) < wanted:
                mall_targets[target] = wanted
                emit(
                    f"  MALL UPGRADE STOCK: {len(positions)} {source} await "
                    f"native replacement; stocking {target} to {wanted}"
                )
            return False
        selected = list(positions[:1])
        if not selected:
            return False
        block = f"bootstrap-mall-{source}-to-{target}"
        plan = entity_upgrade_plan(selected, source=source, target=target)
        for action in plan["actions"]:
            action["block"] = block
        authorization = {
            "approved_actions": ["apply_upgrades"],
            "denied_actions": [],
            "scope_limits": {
                "max_count": len(selected),
                "block_filter": [block],
            },
            "authorization_timestamp": datetime.now(timezone.utc).isoformat(),
            "authorization_source": "policy",
        }
        report = load_json(bridge.execute_upgrade_plan(
            authorization, plan, surface=surface, force=force,
        ))
        failed = [
            action for action in report.get("actions", ())
            if action.get("status") not in {"success", "skipped"}
        ]
        if failed:
            raise StuckError(
                f"Native mall upgrade {source} -> {target} rejected "
                f"{len(failed)}/{len(selected)} exact order(s)",
                code="mall_upgrade_rejected",
                classification="bug",
                details={"source": source, "target": target, "failures": failed},
            )
        emit(
            f"  MALL NATIVE UPGRADE: ordered {len(selected)} exact "
            f"{source} -> {target} replacement(s); recipes and wiring stay in place"
        )
        return True
    return False


def _prep_post_metal_stack_reserves(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    prepped: set[str], mall_targets: dict[str, int],
    reference_point: Point, emit: Callable[[str], None],
) -> None:
    """Keep circuits and splitters filling while stone opens concurrently.

    The opening iron/copper projects consume their small finite splitter batch.
    Start one reserve producer per pass so replenishment overlaps stone
    planning and construction.  Actual stone bills remain normal blocking
    mall targets and can preempt these non-binding batches.
    """
    if not _metal_starter_transition_complete(client, surface, force):
        return
    if mall_targets:
        # Critical construction work owns the controller pass.  A previously
        # started reserve loan keeps crafting in Factorio and can be preempted
        # normally; it does not need another controller poll first.
        return
    stock = live_base.available_items(client, surface, force)
    for item in _POST_METAL_STACK_RESERVES:
        key = f"_post_metal_stack:{item}"
        if key in prepped:
            continue
        target = ITEM_STACK_SIZES.get(item, FALLBACK_STACK_SIZE)
        if int(stock.get(item, 0)) >= target:
            prepped.add(key)
            emit(
                f"  POST-METAL RESERVE READY: {item} reached reserve "
                f"({target})"
            )
            continue
        emit(
            f"  POST-METAL RESERVE: iron/copper transition is complete; "
            f"stocking {item} to reserve ({target}) alongside stone"
        )
        _ensure_mall_item(
            client, bridge, surface, force, item, target, mall_targets,
            reference_point, emit, background=True,
        )
        return


# `None` already means "built one stage, re-survey", so a shortage needs its own
# answer -- it must NOT advance the iteration count, since nothing was tried.
_SHORTAGE = object()


def _advance_the_goal(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    goal_item: str, mall_targets: dict[str, int], reference_point: Point,
    emit: Callable[[str], None], priorities: PriorityList | None = None,
    tick: int | None = None,
) -> Point | None | object:
    """One attempt at the goal item; a shortage becomes mall demand instead."""
    try:
        return ensure_produced(
            client, bridge, surface, force, goal_item, reference_point, emit,
        )
    except ProductionPrerequisiteDeferred as deferred:
        deferred_code = getattr(deferred, "code", "")
        if deferred_code in _CHEMICAL_RUNG_PARK_CODES and priorities is not None:
            # A rung-establishment wait (iron starter retirement, chemical
            # predecessor) takes minutes: park the goal on a real retry
            # horizon instead of reselecting it every pass (runs 6-7,
            # 2026-09-17: 12 identical passes killed the run while iron's
            # swap was still in flight). Background work keeps running and
            # its ground progress resets the livelock counter.
            deferred_details = getattr(deferred, "details", {}) or {}
            rung = deferred_details.get("rung") or (
                "iron-plate"
                if deferred_code == "steel_iron_retirement_wait"
                else (
                    "steel-plate"
                    if deferred_code == "steel_power_cycle_break"
                    else None
                )
            )
            priorities.defer(
                goal_item, tick or live_base.game_tick(client),
                str(deferred), retry_ticks=3600,
            )
            emit(
                f"  CHEMICAL WAIT: {goal_item} parked until {rung} "
                "establishes (retry in 60s)"
            )
            return _SHORTAGE
        emit(f"  MALL DEFERRED: {deferred}")
        return _SHORTAGE
    except MaterialShortage as shortage:
        add_demands(mall_targets, shortage)
        emit(
            f"  MALL DEMAND: {shortage.stage} requested "
            + ", ".join(
                f"{item}={target}"
                for item, target in sorted(shortage.required.items())
            )
        )
        return _SHORTAGE


def _metal_science_transition_status(
    client: RconClient, surface: str, force: str,
) -> tuple[bool, dict[str, object]]:
    """Whether science can safely overlap final metal-starter retirement.

    Measured output from the exact lifecycle-owned replacement is stronger
    evidence than an unspent material reservation: it proves the complete
    mine/refinery bill was funded, built, powered, and supplied. Full spatial
    reservations and the exact six-furnace shape must still agree, so output
    from an unrelated line cannot release the gate.
    """
    if _metal_starter_transition_complete(client, surface, force):
        return True, {"mode": "starters_retired", "districts": {}}
    districts: dict[str, dict[str, object]] = {}
    for recipe in ("iron-plate", "copper-plate"):
        state = _bootstrap_state(recipe)
        foundation_ready = _direct_plate_foundation_ready(
            client, surface, force, recipe,
        )
        measured_output = state.measured_output_count if state is not None else 0
        if state is not None and state.replacement_actions:
            try:
                measured_output = max(
                    _measured_bootstrap_replacement_output(
                        client, surface, recipe, state,
                    ),
                    state.measured_output_count,
                )
            except Exception:
                # Dry harnesses and an interrupted live survey may lack
                # progress counters. Persisted monotonic output remains
                # valid evidence, but absence is never guessed healthy.
                measured_output = max(
                    measured_output, state.measured_output_count,
                )
        elif state is None:
            # Only unmanaged compatibility calls may use recipe-wide output.
            # Managed episodes must prove output at the persisted replacement.
            line = live_base.find_line(
                client, surface, force, recipe,
                LINE_RECIPES[recipe]["machine"],
            )
            measured_output = int(getattr(line, "produced_count", 0) or 0)
        lifecycle_owned = bool(
            state is not None
            and state.lifecycle_state != "pioneer"
            and set(state.reservations) == REQUIRED_RESERVATION_ROLES
            and all(state.reservations.values())
        )
        # Direct calls without an episode ledger cannot persist ownership.
        # Preserve that legacy path only after the physical replacement has
        # produced; managed episodes require complete lifecycle reservations.
        reservation_sufficient = lifecycle_owned or (
            _BOOTSTRAP_DISTRICT_LEDGER is None and state is None
        )
        healthy = bool(
            foundation_ready
            and measured_output > 0
            and reservation_sufficient
        )
        if not reservation_sufficient:
            remedy = "reserve_district"
        elif not foundation_ready:
            remedy = "construct_replacement"
        elif measured_output <= 0:
            remedy = "repair_power_or_transport"
        else:
            remedy = "retire_pioneer"
        districts[recipe] = {
            "healthy": healthy,
            "lifecycle_state": (
                state.lifecycle_state if state is not None else "untracked"
            ),
            "reservation_sufficient": reservation_sufficient,
            "foundation_ready": foundation_ready,
            "measured_output_count": measured_output,
            "remedy": remedy,
        }
    return all(
        bool(district["healthy"]) for district in districts.values()
    ), {"mode": "transition_health", "districts": districts}


def _ensure_automation_science_transition(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    reference_point: Point, emit: Callable[[str], None],
) -> None:
    """Release science on healthy replacement output or act on one blocker."""
    healthy, status = _metal_science_transition_status(
        client, surface, force,
    )
    if healthy:
        emit(
            "  AUTOMATION SCIENCE TRANSITION: "
            + json.dumps(status, sort_keys=True, separators=(",", ":"))
        )
        return
    districts = status.get("districts", {})
    blocked_recipe, blocked = next(
        (recipe, detail)
        for recipe, detail in districts.items()
        if not detail["healthy"]
    )
    emit(
        "  AUTOMATION SCIENCE TRANSITION BLOCKED: "
        + json.dumps(
            {"recipe": blocked_recipe, **blocked},
            sort_keys=True, separators=(",", ":"),
        )
    )
    try:
        build_mining_stage(
            client, bridge, surface, force, blocked_recipe,
            reference_point, emit, require_direct=True,
        )
    except ProductionPrerequisiteDeferred as deferred:
        raise ProductionPrerequisiteDeferred(
            f"automation-science-pack is remedying {blocked_recipe} "
            f"transition ({blocked['remedy']}): {deferred}",
            code=deferred.code,
            classification=deferred.classification,
            state=deferred.state,
            details={
                "recipe": blocked_recipe, "remedy": blocked["remedy"],
                **deferred.details,
            },
        ) from deferred
    raise ProductionPrerequisiteDeferred(
        f"automation-science-pack applied {blocked['remedy']} for "
        f"{blocked_recipe}; resurveying transition health",
        code="bootstrap_transition_resurvey",
        state="constructing",
        details={"recipe": blocked_recipe, "remedy": blocked["remedy"]},
    )


def _metal_starter_transition_complete(
    client: RconClient, surface: str, force: str,
) -> bool:
    """Whether direct iron/copper stacks have yielded to full refineries."""
    global _STARTUP_MALL_LIMITS_RELEASED, _STARTUP_MALL_LIMITS_RESUME_PROBE
    if _STARTUP_MALL_LIMITS_RELEASED:
        return True
    if _STARTUP_METAL_STARTERS_OBSERVED:
        return False
    if _STARTUP_MALL_LIMITS_RESUME_PROBE:
        return False
    _STARTUP_MALL_LIMITS_RESUME_PROBE = True
    try:
        completed = all(
            _direct_plate_foundation_ready(client, surface, force, recipe)
            and live_base.direct_plate_starter(
                client, surface, force, recipe,
                LINE_RECIPES[recipe]["ingredients"][0], (3.0, -1.0),
            ) is None
            for recipe in ("iron-plate", "copper-plate")
        )
    except Exception as error:
        _STARTUP_MALL_LIMITS_RESUME_UNKNOWN.clear()
        _STARTUP_MALL_LIMITS_RESUME_UNKNOWN.update(
            surface=surface, force=force,
            reason=f"{type(error).__name__}: {error}",
        )
        return False
    _STARTUP_MALL_LIMITS_RELEASED = completed
    return completed


def _release_metal_starter_limits_if_complete(
    client: RconClient, surface: str, force: str,
) -> None:
    """Lift startup caps immediately after the second direct stack retires."""
    global _STARTUP_MALL_LIMITS_RELEASED
    if not _STARTUP_METAL_STARTERS_OBSERVED or _STARTUP_MALL_LIMITS_RELEASED:
        return
    try:
        if all(
            live_base.direct_plate_starter(
                client, surface, force, recipe,
                LINE_RECIPES[recipe]["ingredients"][0], (3.0, -1.0),
            ) is None
            for recipe in ("iron-plate", "copper-plate")
        ):
            _STARTUP_MALL_LIMITS_RELEASED = True
    except Exception:
        return


def mall_reserve_for(
    client: RconClient, surface: str, force: str, item: str, target: int,
) -> MallReserve:
    """Reserve ahead while scarce; fill the chest once AM3 is self-produced."""
    transitioned = _metal_starter_transition_complete(client, surface, force)
    startup_cap = _startup_mall_item_cap(client, surface, force, item)
    if startup_cap is not None:
        return MallReserve(startup_cap, startup_cap, None)
    mature = _has_producer(
        client, surface, force, "assembling-machine-3",
    )
    if transitioned:
        if mature:
            return MallReserve(None, max(1, target), None, fill_chest=True)
        stack_size = ITEM_STACK_SIZES.get(item, FALLBACK_STACK_SIZE)
        bounded_target = max(1, target)
        stack_count = max(1, math.ceil(bounded_target / stack_size))
        stack_ceiling = stack_count * stack_size
        if item in _MALL_RECIPE_ANCHORS:
            return MallReserve(stack_ceiling, stack_ceiling, stack_count, fill_chest=True)
        if item in BULK_CONSTRUCTION_ITEMS:
            floor = min(stack_size, 100 if item == "transport-belt" else 25)
            extra = 10 if item == "transport-belt" else _RATIONED_MALL_EXTRA_SPARES
            reserve_count = min(
                stack_ceiling,
                max(bounded_target + max(extra, math.ceil(bounded_target * _RATIONED_MALL_SPARE_FRACTION)), floor),
            )
        else:
            reserve_count = min(
                stack_ceiling,
                bounded_target + max(1, math.ceil(bounded_target * _RATIONED_MALL_SPARE_FRACTION)),
            )
        return MallReserve(
            reserve_count, reserve_count, max(1, math.ceil(reserve_count / stack_size)),
        )
    return mall_reserve(
        item,
        target,
        stack_sizes=ITEM_STACK_SIZES,
        mature=mature,
    )


#: Construction consumables that must never run dry without a producer.
#: When transferable stock hits the floor with no live line and no active
#: loan, the mall re-queues the standing target on its own instead of waiting
#: for a new bill (2026-09-03: science drew belts to zero after the last loan
#: restored; nothing re-queued and the run died with a full mall).
_EVERGREEN_STOCK = {
    # item: (standing target, restock floor)
    "transport-belt": (200, 25),
    # AM1 is the seed for every pre-advanced-circuit mall upgrade.  Its
    # rotating loan can make it, but the demand used to retire as soon as the
    # core cell bill reached three.  Native AM1 -> AM2 upgrades then consumed
    # that stock without creating a new target, leaving the mall with no
    # producer and no eligible free slot.  Keep a small just-in-time buffer;
    # the item remains a rotating batch and does not reserve another cell.
    "assembling-machine-1": (6, 3),
    # The two-pair seed consumes both of these while fast-inserter, drill, and
    # AM1 batches bootstrap.  Their cells may be correctly gate-disabled once
    # the opening reserve is full, but a later construction draw must reopen
    # the demand before the prerequisites reach zero.
    "electronic-circuit": (18, 6),
    "inserter": (20, 5),
}
_SEED_RESERVE_SEEN_KEYS = {
    item: f"_seed_reserve_seen:{item}"
    for item in ("assembling-machine-1", "electronic-circuit", "inserter")
}


def _evergreen_producer_live(
    client: RconClient, surface: str, force: str, item: str,
) -> bool:
    """Whether anything is currently making `item`: a live line of any
    assembler tier, or an active bootstrap loan targeting or making it."""
    try:
        spec = LINE_RECIPES.get(item)
        if spec is not None:
            line = live_base.find_line(
                client, surface, force, item, str(spec["machine"]),
            )
            if line is not None and line.machine_count > 0:
                return True
    except Exception:
        pass
    try:
        for loan in active_bootstrap_loans(client, surface, force):
            if (
                getattr(loan, "target_item", None) == item
                or getattr(loan, "current_recipe", None) == item
            ):
                return True
    except Exception:
        pass
    return False


def _loan_craft_proof_complete(
    client: RconClient, surface: str, force: str, item: str,
    stock: dict[str, int], loans: list | None = None,
) -> bool:
    """Whether loan craft evidence proves `item`'s bill was made.

    Transferable stock can sit below the bill forever while bots drain output
    as fast as it is made or requester WIP siphons it (2026-09-03: circuit
    batch held at 195/200 with 20 WIP-locked while crafts advanced past 400).
    A loan whose monotonic counters prove the blocking bill is complete work
    done; the demand retires and re-queues naturally if new need arises.
    Pass pre-fetched loans to avoid one RCON scan per queued item.
    """
    if loans is None:
        try:
            loans = active_bootstrap_loans(client, surface, force)
        except Exception:
            return False
    actual = {item: int(stock.get(item, 0))}
    for loan in loans:
        if getattr(loan, "target_item", None) != item:
            continue
        if int(stock.get(item, 0)) >= loan.target_count:
            return True
        if (
            loan.production_target > loan.target_count
            and (loan.step_minimum_crafts or -1) == 0
        ):
            return True
        try:
            products = _bootstrap_loan_products_finished(client, surface, loan)
        except Exception:
            continue
        try:
            if _bootstrap_loan_minimum_fulfilled(loan, actual, products):
                return True
        except Exception:
            continue
    return False


#: Monotonic crafts already consumed as bill proof, per item. A lingering
#: spare-phase loan must not re-prove a freshly re-queued demand with the
#: same counters (2026-09-04: post-metal circuit reserve re-queued every
#: pass and was instantly popped by the still-active loan, hiding the very
#: task that would service it, until the run starved with no producer).
_CRAFT_PROOF_CONSUMED: dict[str, int] = {}


def _loan_craft_proof_crafts(
    client: RconClient, surface: str, force: str, item: str,
    stock: dict[str, int], loans: list | None = None,
) -> int:
    """Monotonic production backing a craft-proof pop, or 0 when unproven."""
    if not _loan_craft_proof_complete(
        client, surface, force, item, stock, loans=loans,
    ):
        return 0
    proved = int(stock.get(item, 0))
    if loans is None:
        try:
            loans = active_bootstrap_loans(client, surface, force)
        except Exception:
            loans = []
    for loan in loans or ():
        if getattr(loan, "target_item", None) != item:
            continue
        try:
            products = _bootstrap_loan_products_finished(client, surface, loan)
        except Exception:
            continue
        if products is not None:
            proved = max(proved, int(products))
    return proved


def _survey_pass(
    client: RconClient, surface: str, force: str, mall_targets: dict[str, int],
    priorities: PriorityList, prepped: set[str] | frozenset[str] = frozenset(),
) -> tuple[int, object | None]:
    """Read the base, retire targets stock already covers, pick the next task.

    Targets are dropped as soon as stock meets them so the priority list does
    not keep re-selecting work the base already finished while a later pass was
    running.
    """
    stock = _transferable_or_available_stock(client, surface, force)
    # Remember that this run actually received an AM1 starter reserve.  A
    # missing/zero key in a dry harness means “no AM1 capability supplied”,
    # while a live run may legitimately omit zero-count items after upgrades
    # drain the reserve; the marker lets that later stockout re-queue safely.
    observed_seed_reserves = {
        item for item in _SEED_RESERVE_SEEN_KEYS
        if int(stock.get(item, 0)) > 0
    }
    try:
        for item, marker in _SEED_RESERVE_SEEN_KEYS.items():
            if int(stock.get(item, 0)) > 0:
                prepped.add(marker)
    except AttributeError:
        pass
    tick = live_base.game_tick(client)
    ghost_bill = (
        live_base.pending_construction_items(client, surface, force)
        if hasattr(client, "command") else {}
    )
    for item, count in ghost_bill.items():
        if count > stock.get(item, 0):
            mall_targets[item] = max(mall_targets.get(item, 0), count)
            _BLOCKING_MALL_ITEMS.add(item)
    _promote_material_bill_prerequisites(
        stock, mall_targets, priorities, tick,
    )
    priorities.sync(mall_targets, stock, tick)
    # Binding demands outrank standing reserves while they block placed
    # ghosts; entries retire with their demand so a past bottleneck cannot
    # pin scheduling forever.
    _BLOCKING_MALL_ITEMS.intersection_update(mall_targets)
    promote = getattr(priorities, "promote", None)
    if promote is not None:
        for binding in sorted(_BLOCKING_MALL_ITEMS):
            promote(binding, mall_targets[binding], tick)
    _DRAIN_WATCH_PREVIOUS_TRANSFERABLE.clear()
    _DRAIN_WATCH_PREVIOUS_TRANSFERABLE.update(_DRAIN_WATCH_LAST_TRANSFERABLE)
    _DRAIN_WATCH_LAST_TRANSFERABLE.clear()
    for stocked_item in mall_targets:
        _DRAIN_WATCH_LAST_TRANSFERABLE[(surface, force, stocked_item)] = int(
            stock.get(stocked_item, 0)
        )
    _survey_loans: list | None = None
    for stocked_item, stocked_target in list(mall_targets.items()):
        done_at = _rationed_mall_completion_target(
            client, surface, force, stocked_item, stocked_target,
        )
        if stock.get(stocked_item, 0) >= done_at:
            priorities.complete(stocked_item, tick)
            mall_targets.pop(stocked_item)
            continue
        if _survey_loans is None:
            try:
                _survey_loans = active_bootstrap_loans(client, surface, force)
            except Exception:
                _survey_loans = []
        if _loan_craft_proof_complete(
            client, surface, force, stocked_item, stock,
            loans=_survey_loans,
        ):
            if ghost_bill.get(stocked_item, 0) > stock.get(stocked_item, 0):
                # Crafts spent elsewhere cannot pay for still-visible ghosts.
                continue
            proved = _loan_craft_proof_crafts(
                client, surface, force, stocked_item, stock,
                loans=_survey_loans,
            )
            if proved <= _CRAFT_PROOF_CONSUMED.get(stocked_item, 0):
                # Stale proof for a re-queued demand: the same counters
                # already retired this bill. Leave it queued so the task --
                # and the proving loan -- get serviced instead of hidden.
                continue
            _CRAFT_PROOF_CONSUMED[stocked_item] = proved
            priorities.complete(
                stocked_item, tick,
                reason="loan crafts prove the bill; stock dispersed",
            )
            mall_targets.pop(stocked_item)
    for evergreen, (standing_target, restock_floor) in _EVERGREEN_STOCK.items():
        # Before the standing cell exists, an exact project bill owns the
        # bootstrap target.  Starting the watchdog at tick zero inflated the
        # first 128-belt foundation bill to the 200-belt standing reserve and
        # delayed every downstream stage.  Once prep has established the
        # recipe, the original stockout recovery behavior resumes.
        # The belt watchdog waits until its cell is prepared so the opening
        # foundation bill does not inflate to the full reserve. AM1 becomes
        # eligible after its starter reserve has actually been observed; its
        # rotating batch is then the capability that creates more mall cells.
        if evergreen not in prepped and not (
            evergreen in _SEED_RESERVE_SEEN_KEYS
            and (
                evergreen in observed_seed_reserves
                or _SEED_RESERVE_SEEN_KEYS[evergreen] in prepped
            )
        ):
            continue
        if evergreen in mall_targets:
            continue
        if int(stock.get(evergreen, 0)) > restock_floor:
            continue
        if _evergreen_producer_live(client, surface, force, evergreen):
            continue
        mall_targets[evergreen] = max(
            int(mall_targets.get(evergreen, 0)), standing_target,
        )
        priorities.sync(mall_targets, stock, tick)
        try:
            priorities.items[evergreen].reason = (
                "restocked after stockout with no producer"
            )
        except (AttributeError, KeyError):
            pass
    return tick, priorities.next(mall_targets, tick)


def _pass_signature(
    task, mall_targets: dict[str, int], prepped: set[str],
    background_targets: dict[str, int] | None = None,
    deferred_plate_targets: Mapping[str, int] | None = None,
    pending_plate_materials: Mapping[str, Mapping[str, int]] | None = None,
) -> tuple:
    """What this pass chose to work on, and what work is still outstanding.

    Two identical signatures in a row mean the pass changed nothing, which is
    the only reliable livelock signal here: `iteration` advances on goal work
    alone, so every mall or prep `continue` skipped it and max_iterations never
    bounded anything.
    """
    return (
        task.item if task else None,
        task.progress_percent if task else None,
        tuple(sorted(mall_targets)),
        tuple(sorted(background_targets or {})),
        tuple(sorted((deferred_plate_targets or {}).items())),
        tuple(sorted(
            (plate, tuple(sorted(required.items())))
            for plate, required in (pending_plate_materials or {}).items()
        )),
        tuple(sorted(prepped)),
    )


def _promote_material_bill_prerequisites(
    stock: Mapping[str, int], mall_targets: dict[str, int],
    priorities: PriorityList, tick: int,
) -> None:
    """Promote every missing item owned by an active mall build bill.

    The visible ghost bill is only the last step.  A mall expansion can still
    be waiting on an assembler tier, inserters, chests, poles, or an input
    ingredient that has not become a visible ghost yet.  Those items must win
    over standing reserves and unrelated mission work or the mall starves
    while the controller keeps restocking background producers.
    """
    ledger = _MATERIAL_RESERVATION_LEDGER
    if ledger is None:
        return
    missing: dict[str, int] = {}
    for project_id, project in ledger.projects.items():
        if not ledger.project_is_active(project_id):
            continue
        try:
            ledger.shortage_targets(project_id, stock)
        except Exception:
            continue
        current = ledger.projects.get(project_id)
        if current is None:
            continue
        for item, required in current.required.items():
            outstanding = max(
                0, int(required) - int(current.reserved.get(item, 0)),
            )
            if outstanding:
                missing[item] = missing.get(item, 0) + outstanding
    if not missing:
        return
    promote = getattr(priorities, "promote", None)
    for item, target in sorted(missing.items()):
        mall_targets[item] = max(int(mall_targets.get(item, 0)), target)
        _BLOCKING_MALL_ITEMS.add(item)
        if promote is not None:
            promote(item, mall_targets[item], tick)


def _outstanding_work_signature(signature: tuple) -> tuple:
    """Decision-independent work identity used by the livelock guard.

    Alternating between two blocked tasks is still one unchanged work state.
    Keeping task/progress in `_pass_signature` preserves useful terminal
    diagnostics while this projection prevents the selection order from
    resetting the no-progress counter.
    """
    return signature[2:]


def _livelock_step(
    signature_changed: bool, construction_progressed: bool,
    unchanged_passes: int,
) -> int:
    """Next no-progress pass count for the livelock guard.

    A falling pending-ghost count means bots built something since the last
    pass -- that is patience, not a livelock. Only a repeated decision
    signature with NO ground progress may accumulate toward the bound; the
    research-queue run of 2026-08-21 died while copper was mid-construction
    because only the decision layer was ever consulted."""
    if construction_progressed:
        return 0
    return 0 if signature_changed else unchanged_passes + 1


def _controller_ground_progressed(
    last_ghost_count: int | None, ghost_count: int,
    stock_grew: bool, loan_progressed: bool,
    last_coverage_revision: int, coverage_revision: int,
) -> bool:
    """Whether the observed world moved toward any declared controller work."""
    return bool(
        (last_ghost_count is not None and ghost_count < last_ghost_count)
        or stock_grew
        or loan_progressed
        or coverage_revision > last_coverage_revision
    )


def _refuse_to_spin(
    unchanged_passes: int, signature: tuple, goal_item: str, *,
    deferred_reason: str | None = None,
) -> None:
    """Stop once repeating has stopped telling us anything new.

    The selected task's deferred reason travels in the record so the next
    identical verdict discriminates a capability-gate wait (cycle 10 died on
    fast-transport-belt behind the electric-furnace gate with belts stocked)
    from a starved prerequisite (cycle 9 died on splitter with cable
    drained) without log archaeology.
    """
    if unchanged_passes < _MAX_UNCHANGED_PASSES:
        return
    unbacked = (
        " Nothing is producing " + ", ".join(sorted(UNBACKED_DRAWS))
        + ", which the mall has been drawing from stock -- those lines have to "
        "exist before the buffer runs out." if UNBACKED_DRAWS else ""
    )
    raise StuckError(
        f"No progress in {unchanged_passes} passes: "
        f"{signature[0] or goal_item} has been at "
        f"{signature[1]}% with the same outstanding work each time. "
        "Something it needs cannot be built, and retrying is not "
        f"finding it -- see the repeated reason above.{unbacked}",
        code="no_progress",
        classification="bug",
        state="failed",
        details={
            "unchanged_passes": unchanged_passes,
            "goal_item": goal_item,
            "selected_task": signature[0],
            "progress_percent": signature[1],
            "unbacked_draws": sorted(UNBACKED_DRAWS),
            "deferred_reason": deferred_reason,
        },
    )


# The plastic stage's own output chest (stage_transport._publish_output_chest): the one passive-provider
# chest the oil cell places. Passive-provider chests need advanced circuits, which need plastic, so a mall
# that spends the start kit's chests first deadlocks the cell (cohort 7: 7/48 runs). Only this chest is
# fenced (user, 2026-10-20); the first advanced circuits come from the mall as usual.
_PLASTIC_OUTPUT_PACKET = "chemical_refinery_and_plastic_machines"
_PLASTIC_OUTPUT_RESERVE = {"passive-provider-chest": 1}


def _reserve_plastic_output_chest(
    client: RconClient, surface: str, force: str,
    construction_targets: Mapping[str, int], emit: Callable[[str], None],
) -> None:
    """Hold one passive-provider chest for the plastic stage under the packet's own ledger name, so the
    packet's later reservation inherits it and no other project can spend it."""
    _fence_plastic_output_chest(client, surface, force, construction_targets, emit)
    if _ppc_ladder_enabled():
        _maintain_ppc_ladder(client, surface, force, emit, arm=True)


def _fence_plastic_output_chest(
    client: RconClient, surface: str, force: str,
    construction_targets: Mapping[str, int], emit: Callable[[str], None],
) -> None:
    ledger = _MATERIAL_RESERVATION_LEDGER
    needs_plastic = any(
        item == "plastic-bar" or "plastic-bar" in _recipe_ingredient_closure(item)
        for item in construction_targets
    )
    if ledger is None or not needs_plastic:
        return
    if ledger.project_is_active(_PLASTIC_OUTPUT_PACKET):
        return  # the fence, or the packet's own full bill, already owns the chest
    if _production_started(client, surface, force, "plastic-bar"):
        return
    stock = _transferable_or_available_stock(client, surface, force)
    if (
        session_semantics.uses_main_behavior("plastic_output_dependency_claim")
        # Operation-session semantics: integrate fences the chest through the
        # project bill only, without a dependency-budget claimant.
        and _PLASTIC_OUTPUT_PACKET not in ledger.dependency_claimants
    ):
        budget = dict(ledger.dependency_budget)
        for item, count in _PLASTIC_OUTPUT_RESERVE.items():
            budget[item] = budget.get(item, 0) + count
        ledger.set_dependency_budget(budget, claimants=(*ledger.dependency_claimants, _PLASTIC_OUTPUT_PACKET))
    project = ledger.declare(
        _PLASTIC_OUTPUT_PACKET, _PLASTIC_OUTPUT_RESERVE, stock, target_item="plastic-bar",
        priority=_STEEL_STARTER_RESERVATION_PRIORITY,
    )
    emit(
        "PLASTIC OUTPUT RESERVE: held "
        f"{project.reserved.get('passive-provider-chest', 0)}/1 passive-provider chest for the plastic stage"
    )


# ppc_ladder_reserve (opt-in, Wave 2): beside the steel seed and plastic output chests, hold one
# more passive-provider chest for the first mall cell that makes hardware a path project (steel
# seed, plastic packet, bootstrap steam) still misses. 3 of the kit's 14 are held, so the C39
# all-chests deadlock cannot recur. Markers in the persisted dependency claimants carry the slot:
# the sentinel while armed, ``>project`` once claimed, ``!spent`` so it never re-arms.
_PPC_LADDER_OWNER = "ppc_path_ladder"
_PPC_LADDER_RESERVE = {"passive-provider-chest": 1}
_PPC_LADDER_CLAIMED = _PPC_LADDER_OWNER + ">"
_PPC_LADDER_SPENT = _PPC_LADDER_OWNER + "!spent"


def _ppc_ladder_enabled() -> bool:
    config = active_session_config()
    return bool(config is not None and getattr(config, "ppc_ladder_reserve", False))


def _ppc_ladder_markers(ledger: MaterialReservationLedger) -> tuple[str, ...]:
    return tuple(c for c in ledger.dependency_claimants if c.startswith(_PPC_LADDER_OWNER))


def _ppc_ladder_claimant(ledger: MaterialReservationLedger) -> str | None:
    return next((m[len(_PPC_LADDER_CLAIMED):] for m in _ppc_ladder_markers(ledger)
                 if m.startswith(_PPC_LADDER_CLAIMED)), None)


def _ppc_path_projects(ledger: MaterialReservationLedger) -> list[MaterialProject]:
    """Active projects on the path to the first PPC craft: steel seed, plastic packet, bootstrap steam."""
    return [
        project for key, project in ledger.projects.items()
        if (key in {"conversion_steel-plate", _PLASTIC_OUTPUT_PACKET} or key.startswith("bootstrap-steam:"))
        and ledger.project_is_active(key)
    ]


def _hold_ppc_ladder_budget(
    ledger: MaterialReservationLedger, *, stock: Mapping[str, int] | None = None,
) -> bool:
    """Arm the ladder slot once per episode; any earlier marker means it was armed before."""
    if not hasattr(ledger, "set_dependency_budget") or _ppc_ladder_markers(ledger):
        return False
    targets = dict(ledger.dependency_budget)
    for item, count in _PPC_LADDER_RESERVE.items():
        targets[item] = targets.get(item, 0) + count
    ledger.set_dependency_budget(
        targets, claimants=(*ledger.dependency_claimants, _PPC_LADDER_OWNER), stock=stock)
    return True


def _release_ppc_ladder_budget(
    ledger: MaterialReservationLedger, *, stock: Mapping[str, int] | None = None,
) -> bool:
    """Drop the held chest and its claimant; keep only the spent marker so the slot never re-arms."""
    markers = _ppc_ladder_markers(ledger)
    if _PPC_LADDER_OWNER not in markers:
        return False
    dropped = {*markers, _ppc_ladder_claimant(ledger)}
    targets = dict(ledger.dependency_budget)
    for item, count in _PPC_LADDER_RESERVE.items():
        remaining = targets.get(item, 0) - count
        if remaining > 0:
            targets[item] = remaining
        else:
            targets.pop(item, None)
    claimants = (*(c for c in ledger.dependency_claimants if c not in dropped), _PPC_LADDER_SPENT)
    ledger.set_dependency_budget(targets, claimants=claimants, stock=stock)
    return True


def _claim_ppc_ladder(
    ledger: MaterialReservationLedger, project_id: str, item: str,
    bill: Mapping[str, int], stock: Mapping[str, int],
) -> bool:
    """Name the first PPC-consuming mall cell that makes a missing path part as the slot's claimant.

    The slot is the last resort: a qualifying cell the free pool still funds leaves it armed, so an
    early generic cell (gear for a missing steam engine) cannot spend the chest a later boiler needs.
    """
    markers = _ppc_ladder_markers(ledger)
    chests = {chest: bill.get(chest, 0) for chest in _PPC_LADDER_RESERVE if bill.get(chest, 0) > 0}
    if _PPC_LADDER_OWNER not in markers or _ppc_ladder_claimant(ledger) is not None or not chests:
        return False
    missing = {part for project in _ppc_path_projects(ledger)
               for part, count in project.required.items() if project.reserved.get(part, 0) < count}
    if not any(item == part or item in _recipe_ingredient_closure(part) for part in missing):
        return False
    free = ledger.preview_allocatable_stock(stock, claimant=project_id)
    if (all(free.get(chest, 0) >= count for chest, count in chests.items())
            or any(free.get(chest, 0) + _PPC_LADDER_RESERVE[chest] < count for chest, count in chests.items())):
        return False  # the free pool funds it, or the one held chest cannot complete it
    ledger.set_dependency_budget(
        dict(ledger.dependency_budget),
        claimants=(*ledger.dependency_claimants, project_id, _PPC_LADDER_CLAIMED + project_id), stock=stock)
    return True


def _maintain_ppc_ladder(
    client: RconClient, surface: str, force: str, emit: Callable[[str], None], *,
    arm: bool = False, stock: Mapping[str, int] | None = None,
) -> None:
    """Arm, unclaim or release the ladder slot from current ledger and production facts."""
    ledger = _MATERIAL_RESERVATION_LEDGER
    if ledger is None or not hasattr(ledger, "set_dependency_budget"):
        return
    markers = _ppc_ladder_markers(ledger)
    if markers and _PPC_LADDER_OWNER not in markers:
        return  # spent or released: never re-arm
    if not markers and not arm:
        return
    if stock is None:
        stock = _transferable_or_available_stock(client, surface, force)
    claimant = _ppc_ladder_claimant(ledger)
    project = ledger.projects.get(claimant) if claimant else None
    reason = None
    if project is not None and project.state in {"constructing", "completed"}:
        reason = f"claimant {claimant} {project.state}"
    elif not _ppc_path_projects(ledger):
        reason = "no active path project"
    else:
        reason = next((f"{item} production started" for item in ("plastic-bar", "passive-provider-chest")
                       if _production_started(client, surface, force, item)), None)
    if reason is not None:
        if _release_ppc_ladder_budget(ledger, stock=stock):
            emit(f"PPC LADDER RESERVE: released ({reason})")
        return
    if claimant is not None and (project is None or not ledger.project_is_active(claimant)):
        # The claim never reached construction: the chest is unspent, so the slot is open again.
        ledger.set_dependency_budget(
            dict(ledger.dependency_budget),
            claimants=tuple(c for c in ledger.dependency_claimants
                            if c not in {claimant, _PPC_LADDER_CLAIMED + claimant}),
            stock=stock)
        emit(f"PPC LADDER RESERVE: {claimant} left without building; slot open again")
    elif not markers and _hold_ppc_ladder_budget(ledger, stock=stock):
        emit("PPC LADDER RESERVE: holding 1 passive-provider chest for a missing steel/plastic/steam hardware cell")


def _reserve_steel_starter_power_seed(
    client: RconClient, surface: str, force: str,
    construction_targets: Mapping[str, int], emit: Callable[[str], None],
) -> None:
    """Fence the steel starter's cyclic pole seed before foundations spend it.

    The mission's construction targets are known at run open, long before the
    steel stage is selected. Use their recipe closure as the intent signal and
    declare the eventual conversion project with only its planner-derived pole
    bill. The normal submission later expands this same project to the complete
    stage bill without losing its critical reservation priority.
    """
    ledger = _MATERIAL_RESERVATION_LEDGER
    needs_steel = any(
        item == "steel-plate"
        or "steel-plate" in _recipe_ingredient_closure(item)
        for item in construction_targets
    )
    if ledger is None or not needs_steel:
        return
    project_id = "conversion_steel-plate"
    if _production_started(client, surface, force, "steel-plate"):
        if _independent_steel_seed_enabled() and project_id in ledger.dependency_claimants:
            _release_steel_starter_chest_budget(
                ledger, stock=_transferable_or_available_stock(client, surface, force),
            )
        return
    bill = _steel_starter_power_seed_bill()
    stock = _transferable_or_available_stock(client, surface, force)
    existing = ledger.projects.get(project_id)
    if _independent_steel_seed_enabled() and not (
        existing is not None and existing.state == "constructing"
    ):
        _hold_steel_starter_chest_budget(ledger, stock=stock)
    # Runner restarts call this startup fence again.  Once the compact packet
    # has expanded the same project to its full persisted bill, never shrink
    # it back to the two-pole opening estimate and accidentally expose its
    # furnace/inserter/chest stock to another project.
    preserves_expanded_bill = (
        existing is not None
        and (ledger.project_is_active(project_id) or existing.state == "constructing")
        and all(existing.required.get(item, 0) >= count for item, count in bill.items())
    )
    if preserves_expanded_bill:
        project = existing
    else:
        sources, rates = _material_sources_and_rates(
            client, surface, force, bill, stock,
        )
        project = ledger.declare(
            project_id, bill, stock, target_item="steel-plate",
            source_producers=sources, expected_rates=rates,
            priority=_STEEL_STARTER_RESERVATION_PRIORITY,
        )
    emit(
        "STEEL STARTER RESERVE: held "
        f"{project.reserved.get('medium-electric-pole', 0)}/"
        f"{bill['medium-electric-pole']} medium poles before foundation spending"
    )


def initialize_operation_runtime(
    bridge: GameBridge, surface: str, force: str, goal_item: str,
    emit: Callable[[str], None],
) -> None:
    """Clear run-local caches and learn live prototypes without choosing work.

    Both callers need the same mechanics state. Mission reserves, seed supply
    and priority scheduling belong to the deterministic run opener, not to
    initializing a session whose next operation is selected externally.
    Validate the target after loading recipes the live force may know.
    """
    global _STARTUP_METAL_STARTERS_OBSERVED, _STARTUP_MALL_LIMITS_RELEASED
    global _STARTUP_MALL_LIMITS_RESUME_PROBE
    global _BOOTSTRAP_LOAN_PROGRESS_REVISION
    global _POST_STARTER_TRANSITION_ANNOUNCED
    global _AC_BOOTSTRAP_SEED_DELIVERED
    UNBACKED_DRAWS.clear()   # module state must not leak between runs
    resource_patches.clear_patch_cache()
    stage_extraction.clear_new_mine_cache()
    MANAGED_INTERMEDIATE_SOURCES.clear()
    _BOOTSTRAP_SHARED_PROVIDER_ITEMS.clear()
    _MALL_REFRESH_SIGNATURES.clear()
    _MALL_PROVIDER_CAPACITY_FLOORS.clear()
    _MALL_STOCK_GATE_FLOORS.clear()
    _RAISED_STOCK_GATE_FLOORS.clear()
    _MALL_ITEM_PROVIDER_LIMITS.clear()
    _REFINERY_SITE_RESERVATIONS.clear()
    reset_owned_overflow_cells()  # each run re-reads its own durable overflow record
    _STARTER_PROVIDER_RECLAIM_ORDERED.clear()
    _STARTER_PROVIDER_LAST_NOTE.clear()
    _STARTUP_METAL_STARTERS_OBSERVED = False
    _STARTUP_MALL_LIMITS_RELEASED = False
    _STARTUP_MALL_LIMITS_RESUME_PROBE = False
    _STARTUP_MALL_LIMITS_RESUME_UNKNOWN.clear()
    _BOOTSTRAP_LOAN_PROGRESS_REVISION = 0
    _CRAFT_PROOF_CONSUMED.clear()
    _POST_STARTER_TRANSITION_ANNOUNCED = False
    # Per-run lever evidence starts empty: the AC seed undelivered, no
    # announcements, no kit borrows.  The lever switches themselves are not
    # touched here: sessions read their scoped config, and only the
    # deterministic opener disarms the module fallbacks (_disarm_lever_fallbacks).
    _AC_BOOTSTRAP_SEED_DELIVERED = False
    _OIL_KIT_CAP_ANNOUNCED.clear()
    _AC_CONSUMER_BATCH_ANNOUNCED.clear()
    _KIT_LOAN_BORROWS.clear()
    catalog = load_json(bridge.export_recipe_catalog(force=force))
    learned = install_catalog_line_recipes(catalog)
    machines = install_catalog_machines(catalog)
    install_catalog_stack_sizes(catalog)
    emit(
        f"RECIPE CATALOG: loaded {len(catalog.get('recipes', []))} force recipes; "
        f"{len(learned)} additional solid recipes are executable"
    )
    emit(
        f"MACHINE CATALOG: {len(machines)} crafting machine(s) with live ingredient "
        "slot counts" if machines else
        "MACHINE CATALOG: none exported -- assembler tiers stay as declared "
        "(redeploy the mod to enable tier selection)"
    )
    validate_builder_target(goal_item, surface, LINE_RECIPES)


def _open_the_run(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    goal_item: str, mission_items: tuple[str, ...], script_output: Path | str,
    emit: Callable[[str], None], *, bootstrap_profile_name: str,
    reference_point: Point,
) -> tuple[dict[str, int], dict[str, int], PriorityList]:
    """Initialize mechanics, then apply the deterministic mission's policy."""
    _disarm_lever_fallbacks()  # the deterministic run is default-off, as before sessions were scoped
    initialize_operation_runtime(bridge, surface, force, goal_item, emit)
    profile = bootstrap_profile(bootstrap_profile_name)
    ledger = _MATERIAL_RESERVATION_LEDGER
    if profile.seed_stock:
        if ledger is not None and ledger.bootstrap_supply_applied(profile.name):
            emit(
                f"BOOTSTRAP SUPPLY: profile={profile.name} v{profile.version} "
                "finite seed was already applied for this episode"
            )
        else:
            try:
                supply = ensure_bootstrap_supply(
                    client, surface, force, profile.seed_stock, reference_point,
                )
            except BootstrapSupplyError as error:
                raise StuckError(
                    str(error),
                    code="bootstrap_profile_seed_failed",
                    classification="bug",
                    state="supply_wait",
                    details={
                        "bootstrap_profile": profile.name,
                        "seed_stock": dict(profile.seed_stock),
                    },
                ) from error
            if ledger is not None:
                ledger.record_bootstrap_supply(
                    profile.name, supply.targets, supply.inserted,
                )
            emit(
                f"BOOTSTRAP SUPPLY: profile={profile.name} v{profile.version} "
                + ", ".join(
                    f"{item} target={target} before={supply.before.get(item, 0)} "
                    f"inserted={supply.inserted.get(item, 0)}"
                    for item, target in sorted(supply.targets.items())
                )
            )
    background_targets = mission_mall_targets(
        mission_items or (goal_item,), LINE_RECIPES,
    )
    _reserve_steel_starter_power_seed(
        client, surface, force, background_targets, emit,
    )
    _reserve_plastic_output_chest(
        client, surface, force, background_targets, emit,
    )
    mall_targets: dict[str, int] = {}
    emit(
        "MALL BACKGROUND RESERVES: producers start without blocking the mission -- "
        + ", ".join(
            f"{item}={target}" for item, target in background_targets.items()
        )
    )
    emit(
        "PRODUCTION PREP: standing lines -- "
        + ", ".join(
            f"{recipe}x{BASELINE_MACHINES[recipe]}"
            for recipe in baseline_build_order()
        )
        + "; bootstrap furnace caps "
        + ", ".join(
            f"{recipe}={cap}"
            for recipe, cap in sorted(BOOTSTRAP_FURNACE_CAPS.items())
        )
        + "; plate draw "
        + ", ".join(
            f"{plate} {rate:.2f}/s (drill phase {baseline_drill_phase(plate)})"
            for plate, rate in sorted(baseline_plate_draw().items())
        )
    )
    priority_path = Path(script_output).parent / "logs" / "autonomous-priorities.json"
    priorities = PriorityList(priority_path, live_base.game_tick(client))
    return mall_targets, background_targets, priorities




#: Ready mall tasks served per pass once the surveyed task is done. One task
#: per pass serialized the bootstrap behind full re-surveys and sleeps; a
#: small bound keeps passes predictable while independent work advances
#: together. Plan-budget accounting is unchanged: the same submissions are
#: merely packed into fewer passes.
_MAX_MALL_TASKS_PER_PASS = 3


def _emit_deferred_control_telemetry(
    client: RconClient, surface: str, force: str, task, tick: int,
    mall_targets: Mapping[str, int], background_targets: Mapping[str, int],
    priorities: PriorityList, goal_item: str, mission_items: Sequence[str],
    emit: Callable[[str], None],
) -> None:
    """Name the exact work state behind a deferred mall control pass.

    This is deliberately observational: it reads the already-persisted
    priority and material ledger, then writes one human log line.  The fast
    belt stall of 2026-09-06 could otherwise show the deferred *producer*
    forever while hiding the expansion bill that requested its output.
    """
    entry = getattr(priorities, "items", {}).get(task.item)
    if entry is None or getattr(entry, "status", "") != "deferred":
        return
    repeat_key = (task.item, str(getattr(entry, "reason", "")))
    repeats = getattr(priorities, "_deferred_control_repeats", {})
    repeat = int(repeats.get(repeat_key, 0)) + 1
    repeats[repeat_key] = repeat
    setattr(priorities, "_deferred_control_repeats", repeats)
    try:
        stock = live_base.available_items(client, surface, force)
    except Exception:
        stock = {}
    ledger = _MATERIAL_RESERVATION_LEDGER
    origins: list[object] = []
    if ledger is not None:
        for project in sorted(ledger.projects.values(), key=lambda value: value.sequence):
            required = project.required
            if int(required.get(task.item, 0)) <= 0:
                continue
            origins.append(project)
    if origins:
        states: dict[str, int] = {}
        for project in origins:
            states[project.state] = states.get(project.state, 0) + 1
        state_text = ",".join(
            f"{state}={count}" for state, count in sorted(states.items())
        )
        active = [project for project in origins if project.state != "completed"]
        examples = active[:4]
        example_text = ",".join(
            f"{project.project_id}:{project.state}x"
            f"{int(project.required.get(task.item, 0))}"
            for project in examples
        )
        if len(active) > len(examples):
            example_text += f",+{len(active) - len(examples)} more"
        origin_text = (
            f"{len(origins)}[{state_text}; active={example_text or 'none'}; "
            f"ledger=r{ledger.revision}]"
        )
    else:
        origin_text = "none"
    if task.item == "fast-transport-belt":
        fast = int(stock.get("fast-transport-belt", 0))
        regular = int(stock.get("transport-belt", 0))
        fallback = (
            "not-applied" if origins and fast <= 0 and regular > 0
            else "not-applicable"
        )
        belt_text = (
            f"fast={fast}, regular={regular}, decision={fallback}"
        )
    else:
        belt_text = "not-applicable"
    relevant_items = set(mission_items or (goal_item,))
    relevant_items.update(mall_targets)
    relevant_items.update(background_targets)
    current_stock = {
        item: int(stock.get(item, 0)) for item in sorted(relevant_items)
    }
    snapshots = getattr(priorities, "_deferred_control_stock_snapshots", {})
    previous_stock = snapshots.get(repeat_key)
    snapshots[repeat_key] = current_stock
    setattr(priorities, "_deferred_control_stock_snapshots", snapshots)
    if previous_stock is None:
        nonzero = sum(count > 0 for count in current_stock.values())
        stock_text = (
            f"tracked={len(current_stock)},nonzero={nonzero},"
            f"task={current_stock.get(task.item, 0)},"
            f"goal={current_stock.get(goal_item, 0)}"
        )
    else:
        changes = [
            (item, current_stock[item] - int(previous_stock.get(item, 0)))
            for item in current_stock
            if current_stock[item] != int(previous_stock.get(item, 0))
        ]
        changes.sort(key=lambda change: (-abs(change[1]), change[0]))
        shown = changes[:6]
        stock_text = ",".join(
            f"{item}={delta:+d}" for item, delta in shown
        ) or "unchanged"
        if len(changes) > len(shown):
            stock_text += f",+{len(changes) - len(shown)} more"
    retry_ticks = max(0, int(getattr(entry, "retry_tick", tick)) - tick)
    parts = [
        "  DEFERRED CONTROL: "
        f"task={task.item} target={getattr(task, 'target', mall_targets.get(task.item, 0))}; "
        f"reason={getattr(entry, 'reason', '')}; "
        f"repeat={repeat}; retry={retry_ticks}t/{math.ceil(retry_ticks / 60)}s; "
        f"origins={origin_text}",
    ]
    if task.item == "fast-transport-belt":
        parts.append(f"belt-fallback={belt_text}")
    parts.append(
        ("stock=" if previous_stock is None else "stock-delta=") + stock_text
    )
    emit("; ".join(parts))


def _serve_ready_pass(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    task, tick: int, mall_targets: dict[str, int],
    background_targets: dict[str, int], priorities: PriorityList,
    reference_point: Point, goal_item: str, emit: Callable[[str], None], *,
    mission_items: Sequence[str] = (),
) -> Point | object | None:
    """Serve blocking work, advance the goal, then start one reserve producer.

    Background mall requesters are deliberately not allowed to get first claim
    on scarce intermediate stock. A bootstrap run can have a provider chest
    with a few starter gears while several reserve cells are simultaneously
    requesting gears; starting all those cells before the mission makes a
    science requester wait forever even though the source chest is non-empty.
    Trying the goal first preserves the mission's critical path. If it needs a
    construction item, ``_advance_the_goal`` queues the normal mall shortage and
    the blocking task is served on the next pass.
    """
    _maybe_announce_post_starter(client, surface, force, emit)
    if task is None and mall_targets:
        # The survey's answer predates prep and reserves, which re-queue
        # demands after it ran. Serve a freshly ready task instead of
        # sleeping on a stale None (2026-09-04: the post-metal reserve
        # re-queued every pass while serve slept on the survey's None).
        task = priorities.next(mall_targets, tick)
    if task is not None:
        # Serve a few ready tasks per pass instead of exactly one: completed
        # tasks pop out of mall_targets, so peers advance in the same pass
        # while independent cells and loans build concurrently. A deferred
        # task does not block ready peers; no item is served twice per pass.
        served: set[str] = set()
        for _ in range(_MAX_MALL_TASKS_PER_PASS):
            if task.item in served:
                break
            served.add(task.item)
            _serve_mall_task(
                client, bridge, surface, force, task, tick, mall_targets,
                priorities, reference_point, emit,
            )
            if task.item in mall_targets:
                entry = priorities.items.get(task.item)
                if entry is None or entry.status == "deferred":
                    _emit_deferred_control_telemetry(
                        client, surface, force, task, tick, mall_targets,
                        background_targets, priorities, goal_item,
                        mission_items, emit,
                    )
            task = priorities.next(
                {
                    item: count for item, count in mall_targets.items()
                    if item not in served
                },
                tick,
            )
            if task is None:
                break
        return _SHORTAGE
    if mall_targets:
        wait_ticks = priorities.wait_ticks(mall_targets, tick)
        wait_seconds = min(
            _MAX_PRIORITY_SLEEP_SECONDS,
            max(1.0, (wait_ticks or 60) / _GAME_TICKS_PER_SECOND),
        )
        emit(
            "PRIORITY WAIT: all unfinished construction tasks are deferred; "
            f"next review in {wait_ticks or 60} ticks "
            f"({wait_seconds:.0f}s bounded sleep)"
        )
        consume_wait("priority_defer")
        _sleep_wait(wait_seconds)
        return _SHORTAGE
    emit(f"--- checking {goal_item} before background reserves ---")
    goal_result = _advance_the_goal(
        client, bridge, surface, force, goal_item, mall_targets,
        reference_point, emit,
        priorities=priorities, tick=tick,
    )
    if goal_result is not None:
        return goal_result
    if _serve_background_mall_task(
        client, bridge, surface, force, background_targets, mall_targets,
        reference_point, emit,
    ):
        return _SHORTAGE
    return None


def _raise_typed_budget_stop(
    goal_item: str, budget, exhausted: BudgetExhausted,
    emit: Callable[[str], None],
) -> None:
    """Convert a budget exhaustion into a typed intended-difficulty stop.

    The plan/pass/diagnosis budget is resource accounting, not a
    construction fault: a productive run may exhaust its bound while every
    loan and cell advances (run 8, 2026-09-17: 4393s of productive
    rotation ended as `unhandled_exception` because the exhaustion raised
    straight out of the retry submit). Name the resource truthfully.
    """
    emit(f"BUDGET EXHAUSTED: {exhausted}")
    raise StuckError(
        str(exhausted),
        code="budget_exhausted",
        classification="intended_difficulty",
        state="constructing",
        details={
            "goal_item": goal_item,
            "progress_credits": getattr(budget, "progress_credits", 0),
            "passes": getattr(budget, "passes", 0),
            "plans": getattr(budget, "plans", 0),
            "max_plans": getattr(budget, "max_plans", 0),
        },
    ) from exhausted


def run(
    goal_item: str, *, surface: str = "nauvis", force: str = "player",
    rcon_host: str = "127.0.0.1", rcon_port: int = 27017, rcon_password: str = "",
    script_output: Path | str = "", reference_point: Point = (0.0, 0.0),
    max_iterations: int = 20, emit: Callable[[str], None] = print,
    mission_items: tuple[str, ...] = (),
    episode_id: str | None = None,
    bootstrap_profile: str = "reduced-v1",
    checkpoint_boundary: Callable[[RconClient, GameBridge], None] | None = None,
) -> dict:
    """Loop: survey -> decide the single deepest missing stage -> build it ->
    repeat, until `goal_item` has a real, working line or the builder is
    genuinely stuck (raises StuckError rather than guessing). A ready pass
    serves up to `_MAX_MALL_TASKS_PER_PASS` mall tasks while they keep
    completing, so independent work advances in parallel."""
    global _BOOTSTRAP_DISTRICT_LEDGER, _MATERIAL_RESERVATION_LEDGER, _BOOTSTRAP_WORK_LEDGER
    validate_builder_target(goal_item, surface, LINE_RECIPES)
    _BOOTSTRAP_DISTRICT_LEDGER = (
        BootstrapDistrictLedger(
            script_output, episode_id=episode_id, surface=surface, force=force,
            bootstrap_profile=bootstrap_profile,
        )
        if episode_id else None
    )
    _MATERIAL_RESERVATION_LEDGER = (
        MaterialReservationLedger(
            script_output, episode_id=episode_id, surface=surface, force=force,
        )
        if episode_id else None
    )
    _BOOTSTRAP_WORK_LEDGER = (
        BootstrapWorkLedger(script_output, episode_id=episode_id)
        if episode_id else None
    )
    set_active_material_ledger(_MATERIAL_RESERVATION_LEDGER)
    client = RconClient(rcon_host, rcon_port, rcon_password)
    bridge = GameBridge(
        script_output=Path(script_output), host=rcon_host, port=rcon_port,
        password=rcon_password, command_timeout=30.0, episode_id=episode_id,
    )
    budget = begin_run_budget(max_iterations)
    reset_coverage_progress()
    _TRANSFERABLE_WAITS.clear()
    _STAGE_DELIVERY_ATTEMPTS.clear()
    try:
        mall_targets, background_targets, priorities = _open_the_run(
            client, bridge, surface, force, goal_item, mission_items,
            script_output, emit, bootstrap_profile_name=bootstrap_profile,
            reference_point=reference_point,
        )
        _restore_bootstrap_reservations()
        _reconcile_bootstrap_work(client, surface, force)
        prepped: set[str] = set()
        deferred_plate_targets: dict[str, int] = {}
        pending_plate_materials: dict[str, dict[str, int]] = {}
        last_signature: tuple | None = None
        last_ghost_count: int | None = None
        last_items_total: int | None = None
        last_loan_progress_revision = _BOOTSTRAP_LOAN_PROGRESS_REVISION
        last_coverage_progress_revision = coverage_progress_revision()
        last_generation_check_tick = -_GENERATION_CHECK_INTERVAL_TICKS
        unchanged_passes = 0
        iteration = 0
        while budget.passes < max_iterations:
            # Checkpoint observation is invoked only at this controller pass
            # boundary, after the previous pass has returned control to the
            # orchestrator.  The callback is injectable and owns no live
            # process lifecycle; fleet runners use it for structured evidence.
            if checkpoint_boundary is not None:
                checkpoint_boundary(client, bridge)
            budget.begin_pass()
            _reconcile_bootstrap_work(client, surface, force)
            _refresh_logistic_chest_budget(
                client, surface, force, _MATERIAL_RESERVATION_LEDGER, emit,
            )
            _refresh_owned_standing_gates(client, bridge, surface, force, emit)
            tick, task = _survey_pass(
                client, surface, force, mall_targets, priorities, prepped,
            )
            signature = _pass_signature(
                task, mall_targets, prepped, background_targets,
                deferred_plate_targets, pending_plate_materials,
            )
            ghosts_now = live_base.pending_ghost_count(client, surface, force)
            target_stock_now = live_base.available_items(client, surface, force)
            relevant_mission_items = set(mission_items or (goal_item,))
            relevant_mission_items.update(mall_targets)
            relevant_mission_items.update(background_targets)
            for active_loan in active_bootstrap_loans(client, surface, force):
                relevant_mission_items.add(active_loan.target_item)
                if active_loan.step_recipe:
                    relevant_mission_items.add(active_loan.step_recipe)
            items_now = sum(
                int(target_stock_now.get(item, 0))
                for item in relevant_mission_items
            )
            # Count only stock tied to declared outstanding work. This includes
            # mall/core bootstrap batches: their growth is real progress, while
            # unrelated inventory accumulation still cannot mask a deadlock.
            stock_grew = (
                last_items_total is not None and items_now > last_items_total
            )
            loan_progressed = (
                _BOOTSTRAP_LOAN_PROGRESS_REVISION
                > last_loan_progress_revision
            )
            signature_changed = (
                last_signature is None
                or _outstanding_work_signature(signature)
                != _outstanding_work_signature(last_signature)
            )
            coverage_revision = coverage_progress_revision()
            construction_progressed = _controller_ground_progressed(
                last_ghost_count, ghosts_now, stock_grew, loan_progressed,
                last_coverage_progress_revision, coverage_revision,
            )
            # max_iterations bounds unproductive controller decisions. A
            # healthy one-second wait must not kill a run while its reserved
            # stack is visibly growing or bots are consuming ghosts.
            if (
                construction_progressed
                or (last_signature is not None and signature_changed)
            ):
                budget.credit_progress_pass()
            unchanged_passes = _livelock_step(
                signature_changed,
                construction_progressed,
                unchanged_passes,
            )
            last_signature = signature
            last_ghost_count = ghosts_now
            last_items_total = items_now
            last_loan_progress_revision = _BOOTSTRAP_LOAN_PROGRESS_REVISION
            last_coverage_progress_revision = coverage_revision
            deferred_reason = None
            if task is not None:
                deferred_entry = getattr(priorities, "items", {}).get(task.item)
                if deferred_entry is not None and getattr(
                    deferred_entry, "status", ""
                ) == "deferred":
                    deferred_reason = (
                        str(getattr(deferred_entry, "reason", "") or "") or None
                    )
            if unchanged_passes >= _MAX_UNCHANGED_PASSES:
                _emit_no_progress_verdict_stock(
                    client, surface, force, signature, goal_item,
                    unchanged_passes, ghosts_now, items_now,
                    reference_point, emit,
                )
            _refuse_to_spin(
                unchanged_passes, signature, goal_item,
                deferred_reason=deferred_reason,
            )
            # Generation is mission infrastructure, not a side effect of
            # bridges: live run 36 (2026-08-23) burned its whole iteration
            # budget waiting through brownouts while every top-up trigger was
            # a bridge event that never came. Re-check the grid periodically;
            # _top_up_solar_generation self-gates on threshold and stock.
            if tick - last_generation_check_tick >= _GENERATION_CHECK_INTERVAL_TICKS:
                last_generation_check_tick = tick
                if (
                    _top_up_solar_generation(
                        client, bridge, surface, force, reference_point, emit,
                        mall_targets=mall_targets,
                    )
                ):
                    continue
            _release_completed_construction_loans(
                client, bridge, surface, force, reference_point, emit,
            )
            # Mall-first opening: prep attempts the six standing cells at once,
            # ungated. Plate and construction shortages route to the mall and
            # the foundations below; prep cannot recursively decide which raw
            # foundation to open: iron and copper remain explicit below.
            if _prep_intermediate(
                client, bridge, surface, force, prepped, mall_targets,
                reference_point, emit,
            ):
                continue
            if _promote_mall_after_iron(
                client, bridge, surface, force, mall_targets, reference_point, emit,
            ):
                continue
            _prep_post_metal_stack_reserves(
                client, bridge, surface, force, prepped, mall_targets,
                reference_point, emit,
            )
            # Establish iron, then copper, then stone-brick: beltless seeds
            # first (zero belt stock cannot fund a full foundation before
            # first plates), then direct foundations. The mall cells are
            # already placed by the prep step above, ungated.
            if not all(
                _direct_plate_foundation_ready(client, surface, force, plate)
                for plate in PLATE_FOUNDATION_BUILD_ORDER
            ):
                if _prep_plate_foundation(
                    client, bridge, surface, force, prepped,
                    deferred_plate_targets, mall_targets, reference_point, emit,
                    background_targets, pending_plate_materials,
                ):
                    continue
                position = _serve_ready_pass(
                    client, bridge, surface, force, task, tick, mall_targets,
                    background_targets, priorities, reference_point, goal_item, emit,
                    mission_items=mission_items,
                )
                if position is _SHORTAGE:
                    continue
                iteration += 1
                if position is not None:
                    emit(f"GOAL MET: {goal_item} is producing at {position}")
                    return {"ok": True, "iterations": iteration, "output_position": position}
                continue
            # Once both metal foundations exist, stand up the belt producer
            # before demand-driven extraction spends the remaining reserve.
            if _prep_the_belt_cell(
                client, bridge, surface, force, prepped, mall_targets,
                reference_point, emit,
            ):
                continue
            if _prep_steel_district(
                client, bridge, surface, force, reference_point, mall_targets, emit,
            ):
                continue
            # Reduced stock cannot afford one permanent cell for every
            # construction item. Borrow existing assemblers for finite batches
            # until the five entities needed to build more mall slots each
            # have an independent producer.
            if not _core_mall_ready(client, surface, force):
                if _prep_core_mall(
                    client, bridge, surface, force, prepped, mall_targets,
                    reference_point, emit,
                ):
                    continue
            elif _upgrade_bootstrap_mall(
                client, bridge, surface, force, mall_targets,
                reference_point, emit,
            ):
                continue
            elif _retrofit_bootstrap_mall_outputs(
                client, bridge, surface, force, mall_targets,
                reference_point, emit,
            ):
                continue
            # Extraction second: it is the expensive half -- 14 drills against
            # the prep set's two assemblers -- and an intermediate built over a
            # starved plate line just starves too.
            # Recheck every plate after mall targets change. A later shortage
            # such as a chemical cell's pipe bill can legitimately outgrow the
            # opening iron baseline; a completed baseline must not freeze that
            # capacity. Deferred plate targets are retried only when demand
            # rises, so a failed corridor does not spin every pass.
            # The loop deliberately preserves any(...)'s short-circuit behavior:
            # the first plate that spends the pass wins, while every plate gets
            # reconsidered on the next pass.
            plate_spent = False
            for plate in BASELINE_PLATES:
                spent = _prep_plate_extraction(
                    client, bridge, surface, force, plate, prepped,
                    deferred_plate_targets, mall_targets, reference_point, emit,
                    background_targets, pending_plate_materials,
                )
                if spent:
                    plate_spent = True
                    break
                # A material-shortage pass belongs to the mall. Stop here so
                # another plate cannot consume the finite starter belt reserve;
                # then fall through to _serve_ready_pass to build the queued
                # mall item in this same pass.
                if plate in pending_plate_materials:
                    break
            if plate_spent:
                continue
            # No gate preemption here: a ready surveyed task is useful work,
            # and the promoted gate outranks only DEFERRED tasks (the ranking
            # already excludes those). Preempting ready work spun forever --
            # the gate re-promoted itself each pass while a higher-rated
            # inserter task starved, and the spin guard killed the run
            # (live runs of 2026-08-24 07:25 and 07:47).
            position = _serve_ready_pass(
                client, bridge, surface, force, task, tick, mall_targets,
                background_targets, priorities, reference_point, goal_item, emit,
                mission_items=mission_items,
            )
            if position is _SHORTAGE:
                continue
            iteration += 1
            if position is not None:
                emit(f"GOAL MET: {goal_item} is producing at {position}")
                return {"ok": True, "iterations": iteration, "output_position": position}
        _emit_iteration_limit_verdict(
            client, surface, force, last_signature or (), goal_item,
            budget.passes, last_ghost_count, last_items_total,
            reference_point, emit,
        )
        raise StuckError(
            f"Did not reach a working {goal_item} line within "
            f"{max_iterations} non-progress control passes",
            code="controller_iteration_limit",
            classification="bug",
            state="failed",
            details={
                "goal_item": goal_item,
                "max_non_progress_passes": max_iterations,
                "progress_credits": budget.progress_credits,
            },
        )
    except BudgetExhausted as exhausted:
        # The plan/pass/diagnosis budget is resource accounting, not a
        # construction fault: a productive run may exhaust its bound while
        # every loan and cell advances (run 8, 2026-09-17: 4393s of
        # productive rotation ended as `unhandled_exception` because the
        # exhaustion raised straight out of the retry submit). Name the
        # resource truthfully as intended difficulty.
        _raise_typed_budget_stop(goal_item, budget, exhausted, emit)
    finally:
        _BOOTSTRAP_DISTRICT_LEDGER = None
        _MATERIAL_RESERVATION_LEDGER = None
        _BOOTSTRAP_WORK_LEDGER = None
        set_active_material_ledger(None)
        end_run_budget()
        client.close()
        bridge.close()
