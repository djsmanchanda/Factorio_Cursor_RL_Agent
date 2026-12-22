# Path: orchestrator/operation_session.py
# Purpose: Run the deterministic runtime's operations (starters, mine+refinery, extension, coverage, ...) as single Laya actions on a disposable world.

"""Deterministic operations as Laya actions.

The deterministic runtime's *tooling* -- siting, layout, reservations,
validation and bot-built submission -- is reused unchanged.  Its fixed stage
order in ``run()`` is not: Laya chooses which operation to run and when
(docs/rl/Laya_Clean_Runner.md).  Its other *decisions* are only partly
separated (migration debt): an operation still runs through the builder's
gates, deferrals and rationing, and some gates do other work in place of the
request -- a capacity gate may build an extraction stage, a ladder step may
start a predecessor loan or recurse into ``ensure_produced``.  The receipt
records each hidden extraction build (``substituted_operation``) and names a
blocking ladder rung (``blocking_rung``).  Two default-off
``OperationSessionConfig`` levers make those boundaries clean: with
``no_hidden_extend_substitution`` the gates refuse with a typed
``needs_extend``, and with ``expose_chemical_ladder_rungs`` the ladder step
refuses with ``chemical_rung_required``; Laya then chooses the named
operation itself.

A session initializes ledgers, the recipe catalog and cleared caches on a Laya
world without the deterministic opener's reserves or priority scheduling, then
runs one operation per call. Failures the tooling signals (``WorkStateSignal``:
material shortage, deferral, stuck) come back as typed results, so they can
become observations instead of crashing the run.  The world must be live
(unpaused): operations wait on bots and power in wall-clock time.
"""

from __future__ import annotations

import copy
import functools
import hashlib
from contextlib import nullcontext
from dataclasses import asdict, fields
import json
import math
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from jsonschema import Draft7Validator, ValidationError

from orchestrator import autonomous_builder as ab
from orchestrator import belt_route_evidence, construction_coverage, mall_control, operation_facts
from orchestrator.bootstrap_district import BootstrapDistrictLedger, BootstrapLifecycleError
from orchestrator.bootstrap_steam_power import advance_bootstrap_steam_power
from orchestrator.bootstrap_work import BootstrapWorkLedger
from orchestrator.game_bridge import GameBridge, load_json
from planners.sandbox_infrastructure import build_layout_authorization
from planners.plan_validation import validate_build_plan
from orchestrator.material_reservations import MaterialReservationLedger, set_active_material_ledger
from orchestrator.parts_mall import MaterialShortage
from orchestrator.work_state import WorkStateSignal
from orchestrator.operation_invocations import Invocations, ReadbackRequired
from orchestrator import session_semantics
from orchestrator.session_config import (
    OperationSessionConfig,
    clamp_game_speed,
    scaled_wait_seconds,
    use_session_bridge,
    use_session_config,
)
from tools.rcon_client import RconClient, RconError

SURFACE, FORCE = "nauvis", "player"
PROFILE = "reduced-v1"  # no seed stock: every construction item is produced in the world

_REPO_ROOT = Path(__file__).resolve().parents[1]
_OIL_TX_SCHEMA_PATH = _REPO_ROOT / "schemas" / "oil_transaction.schema.json"
_SCHEMA_VALIDATOR_CACHE: dict[Path, tuple[int, dict, Draft7Validator]] = {}
_OIL_TX_CACHE: dict[Path, tuple[tuple[int, int, int, tuple[tuple[str, str], ...]], dict]] = {}


def load_cached_schema_validator(schema_path: Path) -> tuple[int, dict, Draft7Validator]:
    """Load and compile one JSON schema once per ``(resolved_path, mtime_ns)``."""
    resolved = Path(schema_path).resolve()
    mtime_ns = resolved.stat().st_mtime_ns
    cached = _SCHEMA_VALIDATOR_CACHE.get(resolved)
    if cached is not None and cached[0] == mtime_ns:
        return cached
    schema = json.loads(resolved.read_text(encoding="utf-8"))
    validator = Draft7Validator(schema)
    entry = (mtime_ns, schema, validator)
    _SCHEMA_VALIDATOR_CACHE[resolved] = entry
    return entry


def _load_oil_transaction_cached(store) -> dict | None:
    """Load and validate an oil transaction using the cached schema validator."""
    from orchestrator.oil_transaction import OilTransactionError, OilTransactionStore, _encoded

    if type(store).load is not OilTransactionStore.load:
        return store.load()
    path = getattr(store, "path", None)
    if not isinstance(path, Path):
        return store.load()
    if not path.exists():
        return None
    try:
        tx_stat = path.stat()
        schema_mtime_ns, _schema, validator = load_cached_schema_validator(_OIL_TX_SCHEMA_PATH)
        identity = dict(store.identity)
        cache_key = path.resolve()
        sig = (tx_stat.st_mtime_ns, tx_stat.st_size, schema_mtime_ns, tuple(sorted(identity.items())))
        cached = _OIL_TX_CACHE.get(cache_key)
        if cached is not None and cached[0] == sig:
            return copy.deepcopy(cached[1])
        data = json.loads(path.read_text(encoding="utf-8"))
        validator.validate(data)
        if data["identity"] != identity:
            raise OilTransactionError("Oil transaction identity mismatch")
        digest = hashlib.sha256(_encoded(data["intent"]).encode()).hexdigest()
        if digest != data["intent_sha256"]:
            raise OilTransactionError("Oil transaction intent checksum mismatch")
        _OIL_TX_CACHE[cache_key] = (sig, copy.deepcopy(data))
        return data
    except OilTransactionError:
        raise
    except (OSError, ValueError, TypeError, ValidationError) as error:
        raise OilTransactionError(f"Invalid oil transaction {path}: {error}") from error


def _build_layout_report(bridge, authorization: dict, plan: dict) -> dict:
    """Dispatch via inline layout when available, falling back cleanly for mock bridges."""
    dispatch = getattr(bridge, "build_layout_inline", None)
    report_or_path = dispatch(authorization, plan) if callable(dispatch) else bridge.build_layout(authorization, plan)
    return load_json(report_or_path)


def _pending_construction_items_from_ghosts(
    ghosts: Sequence[Sequence[object]], exclude: Sequence[tuple[str, tuple[float, float]]] = (),
) -> dict[str, int]:
    from planners.infrastructure_geometry import native_construction_position

    excluded = {
        (name, f"{pos[0]:.6f}:{pos[1]:.6f}")
        for name, raw_pos in exclude
        for pos in (native_construction_position(name, *raw_pos),)
    }
    counts: dict[str, int] = {}
    for ghost_name, gx, gy, item_name, count in ghosts:
        if excluded and (str(ghost_name), f"{float(gx):.6f}:{float(gy):.6f}") in excluded:
            continue
        item_key = str(item_name)
        counts[item_key] = counts.get(item_key, 0) + int(count)
    return counts


def _oil_placement_plan(transaction: Mapping) -> tuple[list[dict], list[tuple[bool, str, float, float]], list[tuple[str, list[tuple[bool, str, float, float]]]]]:
    from planners.infrastructure_geometry import native_construction_position

    placements: dict[tuple[bool, str, float, float], dict] = {}
    packet_keys: list[tuple[str, list[tuple[bool, str, float, float]]]] = []
    for packet_name, packet in transaction["intent"]["packets"]:
        keys: list[tuple[bool, str, float, float]] = []
        for phase in packet.get("phases", ()):
            for action in phase.get("actions", ()):
                kind = action.get("action_type")
                if kind not in {"place_entity", "place_ghost", "place_tile_ghost"}:
                    continue
                tile = kind == "place_tile_ghost"
                name = action["tile" if tile else "entity"]
                x, y = action["position"]["x"], action["position"]["y"]
                if not tile:
                    x, y = native_construction_position(name, x, y)
                key = (tile, name, float(x), float(y))
                placements[key] = {"tile": tile, "name": name, "x": x, "y": y}
                keys.append(key)
        packet_keys.append((packet_name, keys))
    return list(placements.values()), list(placements.keys()), packet_keys


def _status_counts_from_keys(
    keys: Sequence[tuple[bool, str, float, float]], state_map: Mapping[tuple[bool, str, float, float], str],
) -> dict[str, dict[str, int]]:
    result = {key: {} for key in ("required", "installed", "pending", "unplaced", "remaining")}
    for key in keys:
        name = key[1]
        state = state_map[key]
        for bucket in ("required", state) + (() if state == "installed" else ("remaining",)):
            result[bucket][name] = result[bucket].get(name, 0) + 1
    return result


class _BundleReadClient:
    """Serve already-fetched surveys from one batched Lua snapshot without extra RCON calls."""

    def __init__(self, client, bundle: Mapping, loans_raw: str) -> None:
        self._client = client
        self._bundle = bundle
        self._loans_raw = loans_raw

    def command(self, text: str) -> str:
        if "row.requesters={};for _,dx in ipairs({-3,3})" in text and "if r or false then" in text:
            return json.dumps(self._bundle["mall_gates"])
        if "mode==nil or mode=='passive-provider' or mode=='storage'" in text:
            return ",".join(f"{k}={v}" for k, v in self._bundle["transferable"].items())
        if "local prefix='mall-bootstrap:'" in text:
            return self._loans_raw
        return self._client.command(text)


# What each operation promises when it returns normally (training/laya_ops_runner reads ``code``):
# produce/mall_slot/steel promise a producing output; ensure_produced returns None after building only ONE
# missing stage, which is progress but not the requested postcondition.
PRODUCING_OPERATIONS = {"produce", "mall_slot", "steel", "grow", "scale_production", "production_service",
                        "resume_conversion_inputs"}
SUBMITTING_OPERATIONS = {"starter", "foundation", "extend"}  # their layout is submitted (bots build it)


def _journal_scalar(value: object) -> bool:
    """Journal scalar evidence and flat scalar maps (status histograms, starter blockers), not nested blobs."""
    if isinstance(value, dict):
        return all(isinstance(v, (bool, int, float, str)) or v is None for v in value.values())
    return isinstance(value, (bool, int, float, str))


def receipt(operation: str, params: dict, result: object) -> dict:
    """A normal return as a typed receipt: ``ok`` only when the operation's own postcondition holds."""
    if operation == "scale_production" and isinstance(result, dict) and "ok" in result and "code" in result:
        return {"operation": operation, "params": params, **result}
    if operation in {"raise_stock_gate", "reserve_steel_seed", "research_select", "research_labs",
                     "reconcile_mall_loan", "resume_mall_cell", "produce_finite", "scale_oil",
                     "rocket_feed", "platform_starter_launch", "platform_collector", "science_input_feed", "science_feed_capacity",
                     "finish_science_provider", "reprice_science_feed",
                     "power_bridge", "bootstrap_steam"}:
        return {"operation": operation, "params": params, **result}
    if operation == "retire_starter":
        submitted = isinstance(result, dict) and result.get("submitted") is True
        lifecycle = result.get("lifecycle") if submitted else None
        done = lifecycle == "released"
        return {"ok": done, "operation": operation, "params": params,
                "code": "done" if done else "retirement_pending", "result": _receipt_result(result),
                **({"state": "waiting"} if lifecycle in ("provisioning", "validating", "retiring") else {})}
    if operation in PRODUCING_OPERATIONS:
        code = "producing" if result is not None and result is not False else "prerequisite_advanced"
    elif operation in SUBMITTING_OPERATIONS:
        code = "submitted"
    else:
        code = "done"
    return {"ok": code != "prerequisite_advanced", "operation": operation, "params": params, "code": code,
            "result": _receipt_result(result)}


# Outcomes of the deterministic chemical-ladder step; each names its blocking rung in ``details``.
LADDER_BLOCK_CODES = frozenset({
    "chemical_capability_wait", "chemical_capability_handoff", "chemical_capability_batch",
    "chemical_ladder_borrow_deferred", "chemical_rung_required",
})


def boundary_facts(outcome: Mapping, substitutions: Sequence[Mapping]) -> dict:
    """Structured facts about the operation boundary that logs would otherwise parse from prose.

    ``substituted_operation``: the first hidden extraction build a gate ran in place of the request
    (all of them in ``substituted_operations`` when there were several).  ``blocking_rung`` and
    ``blocked_item``: the ladder rung a chemical outcome waits on.  ``required_operation``: the
    operation a typed ``needs_extend`` refusal names.
    """
    facts: dict = {}
    if substitutions:
        facts["substituted_operation"] = dict(substitutions[0])
        if len(substitutions) > 1:
            facts["substituted_operations"] = [dict(entry) for entry in substitutions]
    details = outcome.get("details")
    details = details if isinstance(details, Mapping) else {}
    code = outcome.get("code")
    if code in LADDER_BLOCK_CODES:
        rung = details.get("rung") or details.get("predecessor")
        if isinstance(rung, str) and rung:
            facts["blocking_rung"] = rung
            blocked = details.get("target_item") or details.get("target") or details.get("item")
            if isinstance(blocked, str) and blocked:
                facts["blocked_item"] = blocked
    elif code == "needs_extend" and isinstance(details.get("extraction"), str):
        facts["required_operation"] = {"family": details.get("family") or "extend",
                                       "params": {"recipe": details["extraction"]}}
    return facts


def _receipt_result(result: object) -> object:
    """Small JSON dicts stay readable (the runner reads ``lifecycle``); anything else is a short string."""
    if isinstance(result, dict):
        try:
            if len(json.dumps(result)) <= 200:
                return result
        except (TypeError, ValueError):
            pass
    return None if result is None else str(result)[:200]


def _scoped(method):
    """Run a session method with the session's frozen levers and main-behaviour selection in scope.

    Builder globals stay untouched; both scopes restore when the method returns or raises.
    """
    @functools.wraps(method)
    def scoped(self, *args, **kwargs):
        config = self.config
        with (
            use_session_config(config),
            use_session_bridge(getattr(self, "bridge", None)),
            session_semantics.use_integrate_semantics(config.main_behaviors()),
        ):
            return method(self, *args, **kwargs)
    return scoped


class DeterministicSession:
    """One Laya world with the deterministic runtime's per-run state."""

    growable = ab.GROWABLE_PRODUCERS  # producers the "grow" operation may add a cell to
    # Independent experiment factors (c10a75c3); the runner sets them from Settings.ops_*.
    ops_dedicated_science_lines = False
    ops_science_feed_capacity = False
    ops_science_feed_reprice = False
    ops_finish_science_provider = False
    foundation_plate_trunks_enabled = True
    shared_science_feedstocks_enabled = False
    rocket_feed_enabled = False
    platform_starter_launch_enabled = False
    platform_collector_enabled = False
    consumer_choices_enabled = False
    filter_fluid_shortages_enabled = False
    chain_economics_enabled = False
    modular_science_enabled = False
    science_draft_demand_enabled = False
    capture_capability_facts = False  # Optional diagnostic I/O; never an operation eligibility fact.
    # Default-off deterministic levers (2026-11-18); the runner sets each from
    # Settings.ops_<name> (the training layer may not import the builder).  ``config``
    # freezes them into an OperationSessionConfig that every operation and observation
    # scopes (``_scoped``); the builder reads it there and never sees module writes.
    ac_loan_unlocks_slots_enabled = False
    oil_kit_caps_enabled = False
    kit_loan_promotion_enabled = False
    ac_consumer_batch_enabled = False
    engine_batch_enabled = False
    ladder_placed_rungs_enabled = False
    ac_kit_promotion_enabled = False
    fast_loan_poll_enabled = False
    post_ac_finite_batch_enabled = False
    quad_mall_packing_enabled = False
    reconcile_superseded_pipe_claim_enabled = False
    district_clearance_enabled = False
    loan_input_recovery_enabled = False
    conversion_input_resume_enabled = False
    stage_delivery_yield_enabled = False
    no_hidden_extend_substitution_enabled = False
    expose_chemical_ladder_rungs_enabled = False
    power_shortfall_unlocks_power_district_enabled = False
    power_bridge_receipts_enabled = False
    power_bridge_projection_enabled = False
    power_bridge_finish_enabled = False
    batch_intermediate_demand_enabled = False
    chemical_source_power_enabled = False
    science_fluid_trunk_enabled = False
    science_route_focus_enabled = False
    science_repair_budget_enabled = False
    science_belt_budget_enabled = False
    mall_outlet_clearance_enabled = False
    mall_donor_gate_enabled = False
    mall_cap_ownership_enabled = False
    mall_displaced_input_enabled = False
    funded_compact_seed_enabled = False
    steel_seed_priority_enabled = False
    steel_seed_direct_mining_enabled = False
    dedicated_mall_batch_enabled = False
    lab_site_recovery_enabled = False
    independent_steel_seed_enabled = False
    upstream_mall_preview_enabled = False
    trunk_science_draw_enabled = False
    power_bridge_tail_restock_enabled = False
    ppc_ladder_reserve_enabled = False
    stocked_ingredient_loan_enabled = False
    steam_kit_finite_batch_enabled = False
    prestaged_roboport_footprint_enabled = False
    belt_upgrade_on_saturation_enabled = False
    protect_uncommissioned_mall_enabled = False
    require_provider_logistic_before_retire_enabled = False
    lab_relocate_only_enabled = False
    roboport_hookup_siting_enabled = False
    roboport_area_planning_enabled = False
    science_packet_forecast_enabled = False
    quota_aware_loan_borrow_enabled = False
    exhausted_loan_restore_enabled = False
    pole_self_borrow_fallback_enabled = False
    propagated_science_demand_enabled = False
    exclude_steel_seed_drills_enabled = False
    shared_requester_loan_delivery_enabled = False
    steel_trunk_tail_feed_enabled = False
    transitive_stocked_loan_enabled = False
    trunk_head_underground_bypass_enabled = False
    exclude_science_feedstock_chemical_enabled = False
    trunk_outlet_source_interface_enabled = False
    science_steel_power_fallback_enabled = False
    verify_managed_ac_live_enabled = False
    second_collector_own_corridor_enabled = False
    steel_trunk_surplus_rate_enabled = False
    steel_port_uncommitted_release_enabled = False
    science_smelter_draw_enabled = False
    science_smelter_extension_enabled = False
    science_smelter_bank_enabled = False
    foundation_provider_buffer_enabled = False
    network_aware_construction_funding_enabled = False
    science_construction_funding_enabled = False
    post_ac_spendable_inputs_enabled = False
    prune_stale_same_side_loan_sections_enabled = False
    steel_seed_starvation_refeed_enabled = False
    steel_seed_refeed_logistic_coverage_enabled = False
    steel_seed_capability_credit_enabled = False
    partial_stocked_ladder_batch_enabled = False
    funded_direct_ladder_batch_enabled = False
    trunk_head_pole_clear_or_reserve_enabled = False
    science_avoid_drill_drop_tiles_enabled = False
    refinery_cutover_and_provider_guard_enabled = False
    costly_bridge_route_search_enabled = False
    stalled_loan_recovery_enabled = False
    quad_request_continuity_enabled = False
    pipe_tail_recovery_enabled = False
    smelter_belt_extension_enabled = False
    central_storage_enabled = False
    roboport_transfer_enabled = False
    refinery_growth_corridor_enabled = False
    released_mall_first_enabled = False
    steel_refeed_buffer_enabled = False
    balanced_plate_outlet_enabled = False
    compact_science_rows_enabled = False
    science_mall_overflow_enabled = False
    science_commissioning_enabled = False
    pack_input_progress_enabled = False
    science_flow_trace_enabled = False
    provider_cap_before_power_enabled = False
    steel_demand_unlocks_promotion_enabled = False
    expandable_mall_grid_enabled = False
    release_placed_mall_bill_enabled = False
    paid_mall_hardware_enabled = False
    dependency_depth_reservations_enabled = False
    per_packet_oil_precheck_enabled = False
    unbounded_post_plastic_extraction_enabled = False
    pole_preserving_iron_growth_enabled = False
    measured_belt_furnace_gates_enabled = False
    # Session-read levers: scale_oil registers its operation here; the hard extension filter is
    # the ops runner's menu (both Settings.ops_<name>).
    scale_oil_enabled = False
    hard_filter_terminal_extension_block_enabled = False
    # Merged-main builder behaviours re-enabled inside this session (session_semantics); all
    # follow integrate by default.  Set from Settings.ops_main_* (constructor and runner).
    main_geometry_safety_enabled = False
    main_full_semantics_enabled = False
    main_behavior_overrides_enabled: tuple[str, ...] = ()
    # Fast-execution & game-speed controls (session_config); default off / 1.0x.
    fast_execution_enabled = False
    game_speed = 1.0

    def __init__(self, root: Path, *, goal_item: str = "automation-science-pack",
                 reference_point: tuple[float, float] = (0.0, 0.0), emit: Callable[[str], None] = print,
                 logical_episode_id: str | None = None, origin_episode_id: str | None = None,
                 capture_capability_facts: bool = False,
                 main_session_integrate_semantics: bool = True,
                 main_geometry_safety: bool = False, main_full_semantics: bool = False,
                 main_behavior_overrides: Sequence[str] = (),
                 fast_execution: bool = False, game_speed: float = 1.0) -> None:
        import json
        if not isinstance(fast_execution, bool):
            raise TypeError(f"expected bool fast_execution, got {type(fast_execution).__name__}")
        clamped_speed = clamp_game_speed(game_speed)
        if origin_episode_id is not None:  # reject an unsafe restored identity before any session I/O
            from orchestrator.checkpoint_restart_state import validate_episode_id
            validate_episode_id(origin_episode_id)
        # Fail closed on an unknown or protected main-behaviour name before any session I/O.
        main_behavior_overrides = session_semantics.validate_main_behavior_overrides(main_behavior_overrides)
        manifest = json.loads((root / "manifest.json").read_text())
        server = root / "server"
        password = (server / "rcon-password").read_text().strip()
        self.script_output = server / "script-output"
        self.episode_id = origin_episode_id or logical_episode_id or f"laya-{root.name}"
        self.invocations = Invocations(self.script_output, self.episode_id)
        self._installed_districts = {}
        self.reference_point = reference_point
        self.emit = emit
        self.capture_capability_facts = capture_capability_facts
        self.main_geometry_safety_enabled = bool(main_geometry_safety)
        self.main_full_semantics_enabled = bool(main_full_semantics)
        self.main_behavior_overrides_enabled = main_behavior_overrides
        self.fast_execution_enabled = fast_execution
        self.game_speed = clamped_speed
        self.stock_networks = lambda: None
        ab._BOOTSTRAP_DISTRICT_LEDGER = BootstrapDistrictLedger(
            self.script_output, episode_id=self.episode_id, surface=SURFACE, force=FORCE, bootstrap_profile=PROFILE)
        ab._MATERIAL_RESERVATION_LEDGER = MaterialReservationLedger(
            self.script_output, episode_id=self.episode_id, surface=SURFACE, force=FORCE)
        ab._BOOTSTRAP_WORK_LEDGER = BootstrapWorkLedger(self.script_output, episode_id=self.episode_id)
        set_active_material_ledger(ab._MATERIAL_RESERVATION_LEDGER)
        self.client = RconClient("127.0.0.1", manifest["rcon_port"], password)
        self.bridge = GameBridge(script_output=self.script_output, host="127.0.0.1", port=manifest["rcon_port"],
                                 password=password, command_timeout=30.0, episode_id=self.episode_id)
        construction_coverage.reset_coverage_progress()
        ab._TRANSFERABLE_WAITS.clear()
        ab._STAGE_DELIVERY_ATTEMPTS.clear()
        try:
            self.invocations.require_clear()
        except ReadbackRequired:
            return  # Keep read-only observation available; no constructor maintenance.
        self.bridge.operation_invocations = self.invocations
        self.bridge.storage_reference = self.reference_point
        if clamped_speed != 1.0 and hasattr(self.bridge, "set_game_speed"):
            self.bridge.set_game_speed(clamped_speed)
        # One seam for the merged-main-only builder behaviours: inside this
        # operation session they follow integrate's semantics (default on, so
        # the decision layer sees the options, batches and construction it was
        # trained against), except those the session's main_* settings re-enable.
        # The deterministic run() loop never enters here.
        session_semantics.enter_operation_session(
            main_session_integrate_semantics=main_session_integrate_semantics,
        )
        with session_semantics.use_integrate_semantics(self.config.main_behaviors()):
            ab.initialize_operation_runtime(self.bridge, SURFACE, FORCE, goal_item, emit)
            ab._restore_bootstrap_reservations()
            ab._reconcile_bootstrap_work(self.client, SURFACE, FORCE)
            # The mission's C4-C6 need plastic: fence its one output chest before mall cells spend the kit's.
            ab._reserve_plastic_output_chest(self.client, SURFACE, FORCE, {"plastic-bar": 1}, emit)

    def _produce(self, item, stock_target=1, finite=True):
        dedicated_positions = frozenset()
        if self.ops_dedicated_science_lines:
            from orchestrator.dedicated_science import dedicated_machine_positions, owns_shared_intermediate

            if owns_shared_intermediate(self, item):
                return self._shared_intermediate_stock(item, stock_target)["details"]["provider"]
            if finite:
                dedicated_positions = dedicated_machine_positions(self, item)
        return ab.produce_to_demand(
            self.client, self.bridge, SURFACE, FORCE, item, self.reference_point, self.emit,
            stock_target=stock_target, finite=finite,
            **({"dedicated_positions": dedicated_positions} if dedicated_positions else {}),
        )

    def _shared_intermediate_stock(self, item, stock_target, machines=1):
        from orchestrator.dedicated_science import advance_science_line, dedicated_machine_positions

        try:
            return advance_science_line(
                self, item=item, machines=machines, stock_target=stock_target,
                logistic_target=stock_target, shared_stock=True,
            )
        except WorkStateSignal as error:
            if error.classification != "intended_difficulty" or error.state not in {
                "planned", "constructing", "coverage_wait", "power_wait", "supply_wait",
            }:
                raise
            # An uncertain submission still fences any further operation.
            self.invocations.require_clear()
            self.emit(f"  SHARED PROVIDER WAIT: {error.code}; servicing bounded mall stock for {item}")
            try:
                provider = ab.produce_to_demand(
                    self.client, self.bridge, SURFACE, FORCE, item, self.reference_point, self.emit,
                    stock_target=stock_target, dedicated_positions=dedicated_machine_positions(self, item),
                    reuse_standing=True,
                )
            except WorkStateSignal as mall_wait:
                if mall_wait.code != "standing_mall_provider_unavailable":
                    raise
                raise error from mall_wait
            if provider is None:
                raise
            return {"ok": True, "code": "producing", "details": {
                "item": item, "provider": provider, "provider_source": "standing_mall",
                "stock_target": stock_target, "dedicated_wait": error.code,
            }}

    def _grow(self, item, machines):
        if self.ops_dedicated_science_lines:
            from orchestrator.dedicated_science import advance_science_line, owns_shared_intermediate

            if owns_shared_intermediate(self, item):
                return advance_science_line(self, item=item, machines=machines + 1)
        return ab.grow_producer(self.client, self.bridge, SURFACE, FORCE, item, self.reference_point,
                                self.emit, machines=machines)

    def _production_service(self, item, stock_target=10, minimum_machines=2,
                            upgrade_bootstrap=True, allow_promotion=True, zero_provider=False,
                            machine_cap=None, shared_line=False):
        if self.ops_dedicated_science_lines:
            from orchestrator.dedicated_science import advance_science_line, owns_shared_intermediate

            if owns_shared_intermediate(self, item):
                target = max(1, int(stock_target))
                if not zero_provider:
                    result = self._shared_intermediate_stock(item, target, max(1, int(minimum_machines)))
                    return result["details"]["provider"]
                result = advance_science_line(
                    self, item=item, machines=max(1, int(minimum_machines)), stock_target=target,
                )
                return result["details"].get("provider") or next(iter(result["details"]["physical_outputs"].values()))
        return ab.ensure_produced(
            self.client, self.bridge, SURFACE, FORCE, item, self.reference_point, self.emit,
            upgrade_bootstrap=bool(upgrade_bootstrap), stock_target=max(1, int(stock_target)),
            minimum_machines=max(1, int(minimum_machines)), allow_promotion=bool(allow_promotion),
            zero_provider=bool(zero_provider), machine_cap=None if machine_cap is None else max(1, int(machine_cap)),
            **({"shared_line": True} if shared_line is True else {}),
        )

    def _mine(self, recipe, *, expand):
        options = {}
        if self.ops_dedicated_science_lines:
            from orchestrator.science_feedstocks import ORES, SMELTING, owned_ore_drill_positions

            ore = SMELTING.get(recipe)
            if ore in ORES:
                # The shared mine census also sees pending and unpowered drills.
                options["dedicated_drill_positions"] = owned_ore_drill_positions(
                    self.bridge, SURFACE, FORCE, ore)
        return ab.build_mining_stage(self.client, self.bridge, SURFACE, FORCE, recipe, self.reference_point,
                                     self.emit, expand=expand, earmark_unfunded=True, **options)

    def _operations(self) -> dict[str, Callable[..., object]]:
        from orchestrator.research_operations import build_labs, select_research, scale_production
        from orchestrator.mall_reconciliation import reconcile
        from orchestrator.mall_construction import resume
        from orchestrator.finite_mall import execute as finite_batch
        from orchestrator.stage_chemical import scale_oil
        if self.ops_dedicated_science_lines:
            from orchestrator.dedicated_science import advance_science_input_feed
            from orchestrator.dedicated_science import advance_science_line as scale_production
            dedicated = {"science_input_feed": lambda **params: advance_science_input_feed(self, **params)}
            if self.ops_finish_science_provider:
                from orchestrator.science_provider_finish import finish
                dedicated["finish_science_provider"] = lambda **params: finish(self, **params)
            if self.ops_science_feed_capacity:
                from orchestrator.science_feed_capacity import advance, reprice
                dedicated["science_feed_capacity"] = lambda **params: advance(self, **params)
                if self.ops_science_feed_reprice:
                    dedicated["reprice_science_feed"] = lambda **params: reprice(self, **params)
        else:
            dedicated = {}
        c, b, ref, emit = self.client, self.bridge, self.reference_point, self.emit
        return {
            "research_select": lambda **params: select_research(b, force=FORCE, **params),
            "research_labs": lambda **params: build_labs(self, **params),
            **({"rocket_feed": self._advance_rocket_feed} if self.rocket_feed_enabled else {}),
            **({"platform_starter_launch": self._launch_platform_starter}
               if self.platform_starter_launch_enabled else {}),
            **({"platform_collector": self._advance_platform_collector} if self.platform_collector_enabled else {}),
            "scale_production": lambda **params: scale_production(self, **params),
            **dedicated,
            "reconcile_mall_loan": lambda **params: reconcile(self, **params),
            "resume_mall_cell": lambda **params: resume(c, b, self.invocations, ref, emit, **params),
            "produce_finite": lambda **params: finite_batch(self, **params),
            # Direct starter: drills feeding a furnace, no belts or bots (iron, copper, stone).
            "starter": lambda recipe: ab._bootstrap_direct_plate_line(c, b, SURFACE, FORCE, recipe, ref, emit),
            # Opening mine + six-furnace refinery + haul belt, sited by the full transport bill.
            # earmark_unfunded: place the ghosts even while items are missing; the persisted bill reserves
            # them and steers the mall, and the submitted refinery is what lets the steel seed break the
            # pole cycle (poles need steel, steel waits for the iron refinery).
            "foundation": lambda recipe: self._mine(recipe, expand=False),
            # One more six-furnace module with its mine growth, in place.
            "extend": lambda recipe, force_extend=False: self._mine(recipe, expand=True),
            # Build one missing stage toward stocking ``item`` (deepest unmet ingredient first). Before the
            # independent mall, pre-core items are rotational mall batches (upgrade_bootstrap=False), not lines.
            # stock_target is the network level wanted; the cell is capped there, so it stops when the need is met.
            "produce": self._produce,
            # A permanent production service: the deterministic line builder, with the cell sized for a
            # real consumer line rather than a one-off batch. upgrade_bootstrap=True keeps it outside the
            # bootstrap mall cap.
            "production_service": self._production_service,
            # One more gear/cable cell when every existing one runs flat out and other cells starve for it.
            "grow": self._grow,
            # A standing slot in the bootstrap mall pool (the deterministic runner's "production prep").
            "mall_slot": lambda item: ab.ensure_produced(c, b, SURFACE, FORCE, item, ref, emit, upgrade_bootstrap=False,
                                                         stock_target=1, minimum_machines=1, allow_promotion=False),
            # Fence the steel starter's poles in the material ledger before other work spends them
            # (poles need steel: without the fence the foundation/steel cycle cannot start).
            "reserve_steel_seed": self._reserve_steel_seed,
            # The compact steel seed beside the iron line (gated by the tooling on the iron foundation).
            # promote=True (steel_demand_unlocks_promotion): Laya asks the seed to become the six-furnace
            # district for this unmet steel target; a refusal is typed (needs_extend on short iron).
            "steel": lambda stock_target=10, promote=False: ab.ensure_produced(
                c, b, SURFACE, FORCE, "steel-plate", ref, emit, stock_target=max(1, int(stock_target)),
                promote_steel=bool(promote)),
            # Finish a submitted refinery and retire its plate's starter once the refinery delivers.
            "retire_starter": self._retire_starter,
            "raise_stock_gate": self._raise_stock_gate,
            **({"resume_conversion_inputs": self._resume_conversion_inputs}
               if self.conversion_input_resume_enabled else {}),
            # Roboport chain toward a position (construction or logistic reach).
            "coverage": lambda x, y, purpose="construction": construction_coverage.extend_roboport_coverage(
                c, b, SURFACE, FORCE, (x, y), emit, purpose=purpose),
            "power_bridge": lambda x, y: construction_coverage.advance_power_bridge(
                c, b, SURFACE, FORCE, (x, y), emit),
            "bootstrap_steam": lambda x, y: advance_bootstrap_steam_power(
                c, b, SURFACE, FORCE, (x, y), emit),
            # scale_oil lever: more basic refineries in the standing opening row's reserved growth
            # corridor, sized from petroleum demand, with crude to match (absent unless armed).
            **({"scale_oil": lambda required_petroleum_per_s, jack_radius=None: scale_oil(
                c, b, SURFACE, FORCE, ab.bring_stage_up, emit,
                required_petroleum_per_second=float(required_petroleum_per_s),
                jack_radius=None if jack_radius is None else float(jack_radius))}
               if self.scale_oil_enabled else {}),
        }

    def rocket_feed_observation(self) -> dict:
        from orchestrator.rocket_feed import observe
        return observe(self.client)

    def _advance_rocket_feed(self, **params) -> dict:
        from orchestrator.rocket_feed import advance
        return advance(self, **params)

    def platform_starter_launch_observation(self) -> dict:
        from orchestrator.platform_starter_launch import observe
        return observe(self.client)

    def _launch_platform_starter(self, **params) -> dict:
        from orchestrator.platform_starter_launch import launch
        return launch(self, **params)

    def platform_collector_observation(self) -> dict:
        from orchestrator.platform_collector import observe
        return observe(self.client)

    def _advance_platform_collector(self, **params) -> dict:
        from orchestrator.platform_collector import advance
        return advance(self, **params)

    def _reserve_steel_seed(self) -> dict:
        """Verify this selected seed fence against current, allocated stock."""
        ledger = ab._MATERIAL_RESERVATION_LEDGER
        project_id = "conversion_steel-plate"
        if ab._production_started(self.client, SURFACE, FORCE, "steel-plate"):
            # A restored runner can observe first output before confirming
            # dispatch. The prospective chest hold is then obsolete.
            if ab._independent_steel_seed_enabled() and ledger and project_id in ledger.dependency_claimants:
                ab._release_steel_starter_chest_budget(
                    ledger, stock=ab._transferable_or_available_stock(self.client, SURFACE, FORCE))
            # Not a build receipt: nothing was placed by this call.
            return {"ok": True, "code": "seed_producing", "state": "producing"}
        # A planned or submitted seed already owns its plan bill (the belt-side seed bills one pole);
        # re-running the two-pole fence would re-declare and drop that bill.
        project = None if ledger is None else ledger.projects.get(project_id)
        if ledger is not None and (ledger.path.with_suffix(".steel-seed.json").exists()
                                   or (project is not None and project.state == "constructing")):
            return {"ok": True, "code": "seed_committed", "state": getattr(project, "state", None),
                    "project_id": project_id}
        ab._reserve_steel_starter_power_seed(
            self.client, SURFACE, FORCE, {"steel-plate": 1}, self.emit)
        project = None if ledger is None else ledger.projects.get(project_id)
        if project is None:
            raise WorkStateSignal("Steel seed reservation was not recorded", code="reservation_unverified",
                                  classification="bug", state="failed", details={"project_id": project_id})
        stock = ab._transferable_or_available_stock(self.client, SURFACE, FORCE)
        # Refresh allocations without shrinking an expanded construction bill.
        ledger.shortage_targets(project_id, stock)
        project = ledger.projects[project_id]
        bill = ab._steel_starter_power_seed_bill()
        if any(project.reserved.get(item, 0) < count for item, count in bill.items()):
            raise MaterialShortage(project_id, bill, project.reserved)
        return {"ok": True, "code": "reserved", "state": project.state, "project_id": project_id,
                "required": bill, "reserved": dict(project.reserved)}

    def _retire_starter(self, recipe: str) -> dict:
        """The tooling retires the starter only after the refinery's measured output and chest evidence."""
        state = ab._bootstrap_state(recipe)
        if state is None or state.replacement_origin is None:
            return {"lifecycle": getattr(state, "lifecycle_state", None), "submitted": False}
        # The one operation that may start a retirement in a session (other operations only resume one).
        ab._reconcile_submitted_bootstrap_replacement(self.client, self.bridge, SURFACE, FORCE, state, self.emit,
                                                      retirement_selected=True)
        return {"lifecycle": ab._bootstrap_state(recipe).lifecycle_state, "submitted": True}

    @property
    def config(self) -> OperationSessionConfig:
        """The ``<field>_enabled`` settings as one frozen value, re-read at each scoped call."""
        return OperationSessionConfig(
            fast_execution=bool(getattr(self, "fast_execution_enabled", False) or getattr(self, "fast_execution", False)),
            game_speed=clamp_game_speed(getattr(self, "game_speed", 1.0)),
            **{
                field.name: (tuple if isinstance(field.default, tuple) else bool)(getattr(self, f"{field.name}_enabled"))
                for field in fields(OperationSessionConfig)
                if field.name not in {"fast_execution", "game_speed"}
            },
        )

    @_scoped
    def run(self, operation: str, **params) -> dict:
        """Run one operation; the tooling's own signals become a typed result."""
        self.last_operation_id = None
        try:
            self.invocations.require_clear()
        except ReadbackRequired as error:
            return {"ok": False, "operation": operation, "params": params, "code": "readback_required",
                    "state": "unknown", "message": str(error)}
        # Power bridges must preserve committed footprints even when asked to
        # service a different district, a mine or an unpowered roboport.
        self.bridge.bootstrap_districts = ab._BOOTSTRAP_DISTRICT_LEDGER
        record = self.invocations.begin(operation, params)
        if operation in {"extend", "foundation"}:
            getattr(self, "_installed_districts", {}).pop(params.get("recipe"), None)
        self.last_operation_id = record["operation_id"]
        # The collector's native journal fences the exact orbital destination.
        # The existing layout invocation recorder has a fixed Nauvis scope.
        layout_capture = (nullcontext() if operation == "platform_collector"
                          else self.invocations.capture_submissions(record, self.bridge))
        capture_facts = self.capture_capability_facts or (
            self.pole_preserving_iron_growth_enabled and operation == "extend" and params.get("recipe") == "iron-plate"
        )
        def append_route_fact(fact):
            # A refused search needs no additional journal write before the next attempt.
            record.setdefault("facts", []).append(fact)
        focus_recorded = False
        def retain_fact(fact):
            nonlocal focus_recorded
            # A row may try many links. Keep one actual switch independently of the first search limit.
            if fact["kind"] == "science_route_focus":
                if focus_recorded:
                    return
                focus_recorded = True
            if capture_facts:
                record.setdefault("facts", []).append(copy.deepcopy(fact))
                self.invocations.save(record)
            elif fact["kind"] in {"science_route_focus", "science_repair_budget", "science_belt_budget",
                                  "mall_outlet_clearance", "mall_displaced_input",
                                "funded_compact_seed", "foundation_installation", "lab_link_resurvey"}:
                append_route_fact(fact)  # Save with the invocation outcome.
        route_evidence = (
            operation_facts.capture_first(belt_route_evidence.SEARCH_LIMIT_FACT, append_route_fact)
            if operation in {"research_labs", "scale_production"} else nullcontext()
        )
        with layout_capture:
            try:
                with (ab.recording_substituted_operations() as substitutions,
                      ab.selecting_steel_site(params.get("steel_site")),
                      route_evidence,
                      operation_facts.capture(retain_fact)
                      if capture_facts or self.science_route_focus_enabled
                      or self.science_belt_budget_enabled or self.science_repair_budget_enabled
                      or self.mall_outlet_clearance_enabled
                      or self.funded_compact_seed_enabled or operation == "extend" else
                      nullcontext()):
                    result = self._operations()[operation](
                        **{key: value for key, value in params.items() if key != "steel_site"},
                    )
            except WorkStateSignal as signal:
                outcome = {"ok": False, "operation": operation, "params": params, "code": getattr(signal, "code", None),
                           "classification": getattr(signal, "classification", None),
                           "state": getattr(signal, "state", None), "details": getattr(signal, "details", None),
                           "message": str(signal)[:500]}
            else:
                outcome = receipt(operation, params, result)
            outcome.update(boundary_facts(outcome, substitutions))
            record["finished"] = True
            record["outcome"] = outcome
            self.invocations.save(record)
        outcome["operation_id"] = record["operation_id"]
        if operation not in {"raise_stock_gate", "reconcile_mall_loan", "finish_science_provider", "reprice_science_feed",
                             "platform_starter_launch", "platform_collector"}:
            self._last_run_read_only = not outcome.get("ok") and not record.get("submissions")
            try:
                self._maintain_mall()
            finally:
                self._last_run_read_only = False
        return outcome

    @_scoped
    def observe_invocations(self):
        """Reopen recorded selected plans without issuing any build."""
        return self.invocations.observe(self.client)

    @_scoped
    def conversion_inputs(self, machines):
        """Observe incomplete, episode-owned conversion rows for the decision menu."""
        from orchestrator.stage_recovery import observe_conversion_inputs
        return observe_conversion_inputs(self.client, self.bridge, SURFACE, FORCE, machines)

    @_scoped
    def reserve_belt_lab_grid(self, *, dimensions=None):
        from orchestrator.research_operations import reserve_belt_lab_grid

        return reserve_belt_lab_grid(self, dimensions=dimensions)

    @_scoped
    def owned_lab_observation(self, packs):
        from orchestrator.research_operations import observe_owned_belt_labs

        return observe_owned_belt_labs(self, packs)

    def science_row_census(self):
        from orchestrator.dedicated_science import science_row_census

        return science_row_census(self)

    def science_plate_supplies(self, outputs, tick, requester_draws):
        from orchestrator.foundation_plate_trunks import science_plate_supplies

        return science_plate_supplies(self.bridge, outputs, tick, requester_draws)

    def acknowledged_science_machines(self):
        from orchestrator.dedicated_science import acknowledged_science_machines

        return acknowledged_science_machines(self)

    def _resume_conversion_inputs(self, item: str, layout_sha256: str):
        from orchestrator.stage_recovery import resume_conversion_inputs
        return resume_conversion_inputs(
            self.client, self.bridge, SURFACE, FORCE, item, layout_sha256, self.emit,
            ensure_source=lambda ingredient: ab.ensure_produced(
                self.client, self.bridge, SURFACE, FORCE, ingredient, self.reference_point, self.emit,
            ),
        )

    @_scoped
    def chemical_ladder_preview(self, target_item: str) -> dict:
        """The next missing chemical-ladder rung before ``target_item``; reads only, never builds or loans."""
        return ab.preview_chemical_ladder_next(self.client, SURFACE, FORCE, target_item)

    @_scoped
    def compact_mall_retry_available(self, facts):
        """Read the same allocator used by the operation, without reserving a site."""
        try:
            return ab.compact_mall_retry_available(
                self.client, SURFACE, FORCE, self.reference_point, facts, bridge=self.bridge,
            )
        except (OSError, RuntimeError, ValueError, WorkStateSignal) as error:
            self.emit(f"  COMPACT MALL RETRY SURVEY: {error}")
            return False

    @_scoped
    def finite_batch_facts(self, item, stock_target):
        """Read existing finite-loan feasibility; unknown never means a free slot."""
        from orchestrator.finite_mall import observe
        return observe(self, item, stock_target)

    def _should_refresh_feedstock_caps(self, *, read_only: bool) -> bool:
        """Skip repeated anchor-chest RCON scans on read-only refusals once all anchors are wired."""
        if not read_only:
            return True
        last = getattr(self, "_last_chest_cap_refresh", None)
        interval = scaled_wait_seconds(10.0)
        if last is None or time.monotonic() - last >= interval:
            return True
        wired = {key[3] for key in ab._MALL_REFRESH_SIGNATURES if len(key) >= 4 and key[0] == "chest_gate"}
        return not (set(ab._MALL_RECIPE_ANCHORS) <= wired)

    def _maintain_mall(self) -> None:
        """After every operation: cap standing gear/cable cells, hand back cells whose loan is already stocked,
        and release the reservations of mall cells that are already producing."""
        read_only = bool(getattr(self, "_last_run_read_only", False))
        self.invocations.require_clear()
        upkeeps: list[tuple[str, Callable[[], None]]] = [
            ("MATERIAL PROJECT CLOSE", lambda: ab.complete_producing_material_projects(
                self.client, SURFACE, FORCE, self.emit, reference_point=self.reference_point,
                invocations=self.invocations if self.paid_mall_hardware_enabled else None)),
        ]
        if self._should_refresh_feedstock_caps(read_only=read_only):
            def _refresh_caps() -> None:
                ab.refresh_feedstock_chest_caps(self.client, self.bridge, SURFACE, FORCE, self.emit)
                self._last_chest_cap_refresh = time.monotonic()
            upkeeps.append(("MALL CHEST CAP", _refresh_caps))
        upkeeps.append(
            ("LOAN RELEASE", lambda: ab.release_finished_bootstrap_loans(self.client, self.bridge, SURFACE, FORCE,
                                                                         self.reference_point, self.emit)),
        )
        for name, upkeep in upkeeps:
            try:
                upkeep()
            except WorkStateSignal as signal:  # Not this operation's outcome; retried after the next one.
                self.emit(f"  {name} FAILED: {signal}")

    @_scoped
    def active_batch_crafts(self, *, bounded: bool = False) -> dict[tuple, int]:
        """Craft counters of the tooling's active finite batches that still owe their bill (a rising one is progress)."""
        try:
            return ab.active_batch_crafts(self.client, SURFACE, FORCE, bounded=bounded)
        except Exception:  # noqa: BLE001 -- an unreadable survey is no evidence of progress
            return {}

    @_scoped
    def built_network(self) -> int | None:
        """Built poles and roboports surface-wide (a rising count is construction progress), or None."""
        from orchestrator.live_base import built_network_count
        try:
            return built_network_count(self.client, SURFACE, FORCE)
        except Exception:  # noqa: BLE001 -- an unreadable survey is no evidence of progress
            return None

    def preview_options(self, menu: dict, economics: dict | None) -> dict:
        """Attach projections from already observed facts; never query or reserve."""
        from orchestrator.operation_preview import preview_operation
        for option in menu["options"]:
            preview = preview_operation(option["family"], option.get("params", {}), economics)
            if preview is not None:
                option["operation_preview"] = preview
        return menu

    @_scoped
    def funded_lab_packet(self, **params) -> dict | None:
        from orchestrator.research_operations import funded_belt_lab_packet

        return funded_belt_lab_packet(self, **params)

    def blocked_site_revision(self, bounds) -> str | None:
        """Fingerprint a failed search's local occupancy and reserved footprints."""
        from orchestrator import live_base
        from orchestrator.science_feedstocks import _district_reserved_tiles, owned_feedstock_power_tiles
        from tools.rcon_client import RconError

        try:
            low, high = (tuple(point) for point in bounds)
            geometry = live_base.mining_site_geometry(self.client, SURFACE, low, high)
            if geometry is None:
                return None
            claims = _district_reserved_tiles(self.bridge)
            if self.ops_dedicated_science_lines:
                from orchestrator.dedicated_science import _claimed_actions, _expansion_apron_actions, _load
                from planners.plan_validation import entity_footprint_tiles

                record = _load(self)
                claims |= owned_feedstock_power_tiles(self.bridge, SURFACE, FORCE)
                claims.update(tile for action in (*_claimed_actions(record), *_expansion_apron_actions(record))
                              for tile in entity_footprint_tiles(action))
            local_claims = sorted((x, y) for x, y in claims if low[0] <= x < high[0] and low[1] <= y < high[1])
            return hashlib.sha256(json.dumps([geometry, local_claims]).encode()).hexdigest()
        except (WorkStateSignal, OSError, ValueError, KeyError, TypeError, RconError, live_base.TelemetryError):
            return None

    def refinery_output_observations(self, facts: Mapping) -> dict:
        """Use persisted ownership and the decision's existing native machine census."""
        from orchestrator.foundation_capacity import capacity_observations, committed_refinery, foundation_installations
        from orchestrator.operation_observation import refinery_output_observations

        if (facts.get("surface"), facts.get("force")) != (SURFACE, FORCE):
            return {}
        ledger = BootstrapDistrictLedger(self.script_output, episode_id=self.episode_id,
                                         surface=SURFACE, force=FORCE, bootstrap_profile=PROFILE)
        try:
            districts = ledger.states()
        except (OSError, BootstrapLifecycleError):
            return {}
        outputs = refinery_output_observations(facts, districts)
        states = {d.recipe: state for d in districts if d.recipe in outputs
                  and outputs[d.recipe]["known_statuses"] == d.replacement_furnaces
                  and (state := committed_refinery(d)) is not None}
        # Stop polling finished construction until the next district revision
        # or mining operation. Dispatch always resamples before binding a tier.
        pending = [d for d in districts if d.recipe in outputs
                   and self._installed_districts.get(d.recipe) != d.revision]
        try:
            installation = foundation_installations(self.client, pending, self.invocations)
        except (ab.live_base.TelemetryError, ReadbackRequired, RconError):
            installation = {}
        for item, progress in installation.items():
            outputs[item]["installation"] = progress
            if progress["complete"]:
                self._installed_districts[item] = outputs[item]["scope"]["district_revision"]
        targets = {item: outputs[item].get("refinery_growth_target") for item in states}
        for item, fact in capacity_observations(self.client, SURFACE, FORCE, states, growth_targets=targets).items():
            outputs[item]["capacity"] = fact
        return outputs

    def registered_shared_inputs(self) -> frozenset[str]:
        """Expose episode-owned rows that previously passed first-craft readback."""
        from orchestrator.stage_transport import load_shared_intermediates_record

        if not self.episode_id:
            return frozenset()
        try:
            record = load_shared_intermediates_record(self.script_output, self.episode_id, surface=SURFACE, force=FORCE)
        except (OSError, ValueError):
            return frozenset()
        return frozenset(record["rows"])

    def starter_retirement_observations(self, facts: Mapping) -> dict:
        """Read only the exact targets of retirements already selected in this episode."""
        from orchestrator.recoverable_retirement import observe_retirement_targets

        if ((facts.get("surface"), facts.get("force")) != (SURFACE, FORCE)
                or type(facts.get("tick")) is not int):
            return {}
        ledger = BootstrapDistrictLedger(self.script_output, episode_id=self.episode_id,
                                         surface=SURFACE, force=FORCE, bootstrap_profile=PROFILE)
        try:
            districts = {state.recipe: state for state in ledger.states()
                         if state.lifecycle_state == "retiring" and state.starter_geometry is not None}
        except (OSError, BootstrapLifecycleError):
            return {}
        observed = observe_retirement_targets(self.client, SURFACE, FORCE, {
            recipe: ab.direct_starter_retirement_plan(state) for recipe, state in districts.items()
        })
        return {
            recipe: {**row, "scope": {"episode_id": state.episode_id, "surface": state.surface,
                                    "force": state.force, "district_id": state.district_id,
                                    "district_revision": state.revision}}
            for recipe, state in districts.items()
            if (row := observed.get(recipe)) is not None and row["source_tick"] >= facts["tick"]
        }

    @property
    def _observe_plate_draws(self):
        return self.modular_science_enabled or (self.roboport_area_planning_enabled
                                                and self.science_packet_forecast_enabled)

    def _query_live_bundle(
        self, *, oil_placements: Sequence[dict] = (), draw_items: Sequence[str] = (),
    ) -> dict | None:
        """Collect all per-decision read-only RCON surveys in a single Lua ``/sc`` call."""
        if not callable(getattr(self.client, "command", None)):
            return None
        from orchestrator.live_base import lua_string, mall_gate_rows_lua, run_silent_command
        from orchestrator.mall_bootstrap import bootstrap_loan_rows_lua

        placements_json = json.dumps(list(oil_placements), separators=(",", ":"), allow_nan=False)
        if self._observe_plate_draws:
            from orchestrator.foundation_capacity import PLATES
            draw_items = sorted(PLATES.union(draw_items))
        draws_json = json.dumps(list(draw_items), separators=(",", ":"), allow_nan=False)
        lua = (
            f"local s=game.surfaces[{lua_string(SURFACE)}];local f=game.forces[{lua_string(FORCE)}];"
            "if not s or not f then rcon.print('') return end;"
            "local out={tick=game.tick,"
            "built_network=s.count_entities_filtered{force=f,type={'electric-pole','roboport'}}};"
            "local tr,av={},{};"
            "for _,c in pairs(s.find_entities_filtered{type={'container','logistic-container'},force=f}) do "
            "local mode=nil;pcall(function() mode=c.prototype.logistic_mode end);"
            "local is_tr=(mode==nil or mode=='passive-provider' or mode=='storage');"
            "local inv=c.get_inventory(defines.inventory.chest);"
            "if inv then for _,it in pairs(inv.get_contents()) do "
            "av[it.name]=(av[it.name] or 0)+it.count;"
            "if is_tr then tr[it.name]=(tr[it.name] or 0)+it.count end end end end;"
            "out.transferable=tr;out.available=av;"
            "local ghosts={};"
            "for _,g in pairs(s.find_entities_filtered{type='entity-ghost',force=f}) do "
            "local items=g.ghost_prototype.items_to_place_this;local item=items and items[1];"
            "if item then ghosts[#ghosts+1]={g.ghost_name,g.position.x,g.position.y,item.name,item.count or 1} end end;"
            "out.ghosts=ghosts;"
            + mall_gate_rows_lua("f", bundled=True)
            + "out.mall_gates=gates;"
            + bootstrap_loan_rows_lua(include_health=True)
            + "out.loans=loans;"
            f"local oil_req=helpers.json_to_table({lua_string(placements_json)});"
            "if oil_req and #oil_req>0 then local oil_states={};"
            "for _,a in ipairs(oil_req) do local p={x=a.x,y=a.y};local state='unplaced';"
            "if a.tile then if s.get_tile(p).name==a.name then state='installed' "
            "elseif #s.find_entities_filtered{type='tile-ghost',ghost_name=a.name,position=p,force=f}>0 "
            "then state='pending' end else "
            "for _,e in pairs(s.find_entities_filtered{name=a.name,position=p,radius=0.05,force=f}) do "
            "if e.type~='entity-ghost' and math.abs(e.position.x-a.x)<0.01 and math.abs(e.position.y-a.y)<0.01 "
            "then state='installed';break end end;"
            "if state~='installed' then for _,g in pairs(s.find_entities_filtered{"
            "type='entity-ghost',ghost_name=a.name,position=p,radius=0.05,force=f}) do "
            "if math.abs(g.position.x-a.x)<0.01 and math.abs(g.position.y-a.y)<0.01 "
            "then state='pending';break end end end end;"
            "oil_states[#oil_states+1]=state end;out.oil_states=oil_states end;"
            f"local draw_req=helpers.json_to_table({lua_string(draws_json)});"
            "if draw_req and #draw_req>0 then local want={};for _,n in ipairs(draw_req) do want[n]=0 end;"
            "for _,e in pairs(s.find_entities_filtered{name={'requester-chest','buffer-chest'},force=f}) do "
            "local ok,sections=pcall(function() return e.get_logistic_sections() end);"
            "if ok and sections then for _,section in pairs(sections.sections) do "
            "for i=1,section.filters_count do local slot=section.get_slot(i);"
            "if slot and slot.value then local name=slot.value.name or slot.value;"
            "if want[name]~=nil then want[name]=want[name]+(tonumber(slot.min) or 0) end end end end end end;"
            "for k,v in pairs(want) do want[k]=math.ceil(v) end;out.requester_draws=want end;"
            "rcon.print(helpers.table_to_json(out))"
        )
        try:
            raw = run_silent_command(self.client, lua).strip()
            if not raw.startswith("{"):
                return None
            parsed = json.loads(raw)
            if not isinstance(parsed, dict) or type(parsed.get("tick")) is not int:
                return None
        except Exception:
            return None
        for array_key in ("ghosts", "mall_gates", "loans", "oil_states"):
            if parsed.get(array_key) == {}:
                parsed[array_key] = []
        for map_key in ("transferable", "available", "requester_draws"):
            if isinstance(parsed.get(map_key), list):
                parsed[map_key] = {}
            elif isinstance(parsed.get(map_key), dict):
                parsed[map_key] = {str(k): int(v) for k, v in parsed[map_key].items()}
        return parsed

    def _loans_and_health_from_bundle(self, bundle: Mapping) -> tuple[tuple, dict, dict, str]:
        from orchestrator.mall_bootstrap import MallBootstrapLoan, parse_bootstrap_loan_record

        loans: list[MallBootstrapLoan] = []
        statuses: dict[tuple[float, float], str] = {}
        counters: dict[tuple[float, float], float] = {}
        raw_entries: list[str] = []
        for row in bundle.get("loans") or ():
            record = row["raw"]
            raw_entries.append(record)
            loan = parse_bootstrap_loan_record(record)
            if loan is None:
                continue
            loans.append(loan)
            pos = loan.machine_position
            statuses[pos] = row["ls"] if loan.side == "left" else row["rs"]
            prog = row["lp"] if loan.side == "left" else row["rp"]
            if prog is not None:
                counters[pos] = float(prog)
        return tuple(loans), statuses, counters, ";".join(raw_entries)

    def _observe_loans_from_bundle(self, bundle: Mapping, loans: tuple, statuses: Mapping, counters: Mapping) -> list[dict]:
        from orchestrator.mall_reconciliation import identity, ready_reason
        from planners.recipe_data import LINE_RECIPES

        ledger = ab._MATERIAL_RESERVATION_LEDGER
        revision = None if ledger is None else ledger.revision
        tick = bundle["tick"]
        actual_base = bundle["available"]
        spendable = bundle["transferable"]
        observed = []
        for loan in loans:
            counter = counters.get(loan.machine_position)
            finished = int(counter // 1000) if counter is not None else None
            crafts = (
                finished - loan.step_baseline_finished
                if finished is not None and loan.step_baseline_finished is not None
                and loan.current_recipe == loan.step_recipe else None
            )
            fact = {
                "lender": loan.original_recipe, "making": loan.target_item, "target": loan.target_count,
                "owner": ab._material_project_id(loan.target_item),
                "requester_position": list(loan.requester_position), "side": loan.side,
                "current_recipe": loan.current_recipe, "production_target": loan.production_target,
                "step_recipe": loan.step_recipe, "step_target": loan.step_target_count,
                "step_required_crafts": loan.step_required_crafts,
                "step_completed_crafts": crafts if crafts is not None and crafts >= 0 else None,
                "machine_status": statuses.get(loan.machine_position),
                "completed_step_targets": dict(loan.completed_step_targets),
                "identity": identity(loan), "releasing": loan.releasing,
            }
            fact["ready_reason"] = ready_reason(fact)
            try:
                usable = (
                    ledger.preview_allocatable_stock(actual_base, claimant=ab._material_project_id(loan.target_item))
                    if ledger is not None else dict(actual_base)
                )
                if loan.step_recipe is not None and (
                    type(finished) is not int or loan.step_baseline_finished is None
                    or finished < loan.step_baseline_finished
                ):
                    raise ValueError("loan progress observation unavailable")
                actual = {**actual_base, loan.target_item: spendable.get(loan.target_item, 0)}
                _, minimum, completed, _, step = ab._bootstrap_loan_step_decision(
                    loan, actual, usable, finished, spendable=spendable,
                )
                if loan.releasing or step is None:
                    fact["step_proposal"] = None
                else:
                    spec = LINE_RECIPES[step.recipe]
                    bill = {
                        item: math.ceil(float(amount) * step.crafts)
                        for item, amount in zip(spec["ingredients"], spec["amounts"], strict=True)
                    }
                    fact["step_proposal"] = {
                        "identity": {
                            "group": loan.live_group, "requester_position": list(loan.requester_position),
                            "side": loan.side, "recipe": loan.current_recipe, "item": loan.target_item,
                        },
                        "observation_window": {"start_tick": tick, "end_tick": tick, "ledger_revision": revision},
                        "step": {"recipe": step.recipe, "target_count": step.target_count, "crafts": step.crafts},
                        "ingredient_bill": {
                            "kind": "gross_step_recipe_inputs", "items": bill,
                            "includes_request_headroom": False, "allocates_material": False,
                        },
                        "minimum_fulfilled": minimum, "completed_prerequisite": completed,
                    }
            except Exception:
                fact["step_proposal"] = None
            observed.append(fact)
        return observed

    def _active_batch_crafts_from_bundle(
        self, bundle: Mapping, loans: tuple, counters: Mapping, *, bounded: bool = False,
    ) -> dict[tuple, int]:
        from orchestrator.mall_bootstrap import bootstrap_loan_facts

        available = bundle["transferable"] if loans else {}
        crafts: dict[tuple, int] = {}
        for loan in loans:
            counter = counters.get(loan.machine_position)
            finished = int(counter // 1000) if counter is not None else None
            facts = bootstrap_loan_facts(loan, products_finished=finished, available=available)
            if finished is None or facts.get("bill_met"):
                continue
            key = (
                loan.original_recipe, loan.target_item, facts["step_recipe"],
                round(loan.machine_position[0], 2), round(loan.machine_position[1], 2),
            )
            if bounded:
                if loan.step_baseline_finished is None or loan.step_required_crafts is None:
                    continue
                key += (loan.step_baseline_finished, loan.step_required_crafts)
                crafts[key] = max(0, min(loan.step_required_crafts, int(finished) - loan.step_baseline_finished))
            else:
                crafts[key] = int(finished)
        return crafts

    def _oil_plan_context(self) -> tuple[object | None, dict | None, list[dict], list[tuple[bool, str, float, float]], list[tuple[str, list[tuple[bool, str, float, float]]]]]:
        from orchestrator.oil_transaction import OilTransactionStore

        store = OilTransactionStore.for_bridge(self.bridge, SURFACE, FORCE)
        if store is None:
            return None, None, [], [], []
        transaction = _load_oil_transaction_cached(store)
        if transaction is None or transaction["complete"]:
            return store, transaction, [], [], []
        placements, keys, packet_keys = _oil_placement_plan(transaction)
        return store, transaction, placements, keys, packet_keys

    def _material_transactions_from_bundle(
        self, store, transaction: dict | None, keys: Sequence[tuple[bool, str, float, float]],
        packet_keys: Sequence[tuple[str, list[tuple[bool, str, float, float]]]], bundle: Mapping | None,
    ) -> dict:
        if store is None:
            return {}
        try:
            if transaction is None:
                return {}
            packet_ids = [name for name, _packet in transaction["intent"]["packets"]]
            base = {
                "identity": dict(store.identity), "intent_sha256": transaction["intent_sha256"],
                "target_item": transaction["intent"]["target_output"], "complete": transaction["complete"],
                "packet_ids": packet_ids,
                "replaces_shortage_stages": ["chemical_oil_cell_packets", *packet_ids,
                                             *(f"{name}_foundation" for name in packet_ids)],
            }
            if transaction["complete"]:
                return {"opening_oil": {**base, "remaining": {}, "missing": {}, "stock_levels": {},
                                        "packets_pending": []}}
            if bundle is None or "oil_states" not in bundle or len(bundle["oil_states"]) != len(keys):
                return self._material_transactions_uncached(store)
            state_map = dict(zip(keys, bundle["oil_states"], strict=True))
            all_keys = [k for _name, p_keys in packet_keys for k in p_keys]
            # Deduplicate across packets identically to plan_construction_status.
            dedup_keys = list(dict.fromkeys(all_keys))
            observed = _status_counts_from_keys(dedup_keys, state_map)
            stock = dict(bundle["transferable"])
            owned = tuple(
                (action["entity"], (action["position"]["x"], action["position"]["y"]))
                for _name, packet in transaction["intent"]["packets"]
                for phase in packet.get("phases", ())
                for action in phase.get("actions", ())
                if action.get("action_type") in {"place_entity", "place_ghost"}
            )
            pending = _pending_construction_items_from_ghosts(bundle["ghosts"], exclude=owned)
            uncommitted = {item: max(0, count - pending.get(item, 0)) for item, count in stock.items()}
            claimants = {name for name, _packet in transaction["intent"]["packets"]} | {
                f"{name}_foundation" for name, _packet in transaction["intent"]["packets"]
            }
            ledger = ab._MATERIAL_RESERVATION_LEDGER
            ledger_copy = None if ledger is None else copy.deepcopy(ledger)
            available = ledger_copy.allocatable_stock(uncommitted, claimants=claimants) if ledger_copy else uncommitted
            missing = {
                item: count - available.get(item, 0)
                for item, count in observed["remaining"].items()
                if count > available.get(item, 0)
            }
            packets_pending = [
                name for name, p_keys in packet_keys
                if _status_counts_from_keys(list(dict.fromkeys(p_keys)), state_map)["unplaced"]
            ]
            return {"opening_oil": {
                **base, **observed,
                "transferable_stock": stock, "available_to_owner": available,
                "foreign_pending": pending, "missing": missing,
                "stock_levels": {item: stock.get(item, 0) + count for item, count in missing.items()},
                "packets_pending": packets_pending,
            }}
        except Exception as error:
            return {"opening_oil": {"error": f"{type(error).__name__}: {error}"[:200]}}

    def _bootstrap_steam_transaction(self, bundle: Mapping) -> dict:
        """Project a prepared, unfunded steam unit's bill as a selected transaction, read-only.

        A nested power top-up can leave the unit prepared and waiting on the ledger while its
        outer operation succeeds, so no shortage receipt carries the bill. Offer it only while the
        saved plan, its ledger project and this bundle's tick still agree; otherwise stay silent
        (absent, funded or submitted) or report unknown, never a stale or foreign bill.
        """
        from orchestrator import bootstrap_steam_power as steam
        from orchestrator.material_reservations import plan_material_bill

        script_output = getattr(self.bridge, "script_output", None)
        ledger = ab._MATERIAL_RESERVATION_LEDGER
        if script_output is None or ledger is None:
            return {}
        try:
            episode = getattr(self.bridge, "episode_id", None)
            state = steam._load_state(script_output, SURFACE, FORCE, episode_id=episode)
            if state is None or state["lifecycle"] != "prepared":
                return {}
            if (not episode or (ledger.episode_id, ledger.surface, ledger.force) != (episode, SURFACE, FORCE)
                    or state["project_id"] != f"bootstrap-steam:{episode}"):
                raise ValueError("prepared steam project scope differs from this session")
            project = ledger.projects.get(state["project_id"])
            if project is None or not ledger.project_is_active(project.project_id) or project.state == "constructing":
                return {}
            plan_bill = plan_material_bill(state["plan"])
            if any(plan_bill.get(item, 0) < count for item, count in project.required.items()):
                raise ValueError("ledger bill is not this prepared plan's bill")
            owned = tuple(
                (str(action["entity"]), (float(action["position"]["x"]), float(action["position"]["y"])))
                for phase in state["plan"]["phases"] for action in phase["actions"]
                if action.get("action_type") in {"place_entity", "place_ghost"}
            )
            pending = _pending_construction_items_from_ghosts(bundle["ghosts"])
            if pending != _pending_construction_items_from_ghosts(bundle["ghosts"], exclude=owned):
                raise ValueError("prepared steam unit already has ghosts; submission is uncertain")
            stock = dict(bundle["transferable"])
            uncommitted = {item: max(0, count - pending.get(item, 0)) for item, count in stock.items()}
            # The execution allocator on an isolated projection: holds are previewed, never taken.
            available = ledger.preview_allocatable_stock(uncommitted, claimant=project.project_id)
            missing = {item: count - available.get(item, 0) for item, count in project.required.items()
                       if count > available.get(item, 0)}
            return {"bootstrap_steam": {
                "identity": {"episode_id": state["episode_id"], "surface": SURFACE, "force": FORCE},
                "project_id": project.project_id, "intent_sha256": state["plan_sha256"],
                "source_tick": bundle["tick"], "target_item": None, "complete": False,
                "replaces_shortage_stages": [project.project_id],
                "remaining": dict(project.required), "transferable_stock": stock,
                "available_to_owner": {item: available.get(item, 0) for item in project.required},
                "foreign_pending": pending, "missing": missing,
                "stock_levels": {item: stock.get(item, 0) + count for item, count in missing.items()},
            }}
        except Exception as error:
            return {"bootstrap_steam": {"error": f"{type(error).__name__}: {error}"[:200]}}

    def _material_transactions_uncached(self, store) -> dict:
        transactions = {}
        try:
            ledger = ab._MATERIAL_RESERVATION_LEDGER
            oil = store.material_facts(self.client, None if ledger is None else copy.deepcopy(ledger))
            if oil is not None:
                oil["packets_pending"] = self._packets_pending(store)
                transactions["opening_oil"] = oil
        except Exception as error:
            transactions["opening_oil"] = {"error": f"{type(error).__name__}: {error}"[:200]}
        return transactions

    def queue_duplicate_cells(
        self, cells: Sequence[Mapping] | None, loans: Sequence[Mapping] | None, chests_made: int | None,
    ) -> None:
        """ops_duplicate_cells_last: tell the ledger which items have a mall cell, and whether chests are made yet.

        A cell keeps its item while it is lent out for a batch. That is when a second one gets ordered.
        ``chests_made`` is the lifetime count, which includes the starter kit, so the first reading is the
        baseline. A failed survey proves nothing and leaves the ordinary order.
        """
        ledger = ab._MATERIAL_RESERVATION_LEDGER
        if ledger is None:
            return
        ledger.standing_items = frozenset() if cells is None else frozenset(
            [cell["recipe"] for cell in cells if cell.get("standing")] + [loan["lender"] for loan in loans or ()])
        if chests_made is not None:
            self._kit_chests = getattr(self, "_kit_chests", chests_made)
            ledger.kit_chests_only = chests_made <= self._kit_chests
        queued = tuple(sorted(p.project_id for p in ledger.projects.values() if ledger.is_duplicate_cell(p)))
        if (queued, ledger.kit_chests_only) != getattr(self, "_queued_duplicates", ((), False)):
            self.emit("  DUPLICATE CELLS LAST (ops_duplicate_cells_last): " + (", ".join(queued) or "none")
                      + ("; no chests until the base makes one" if ledger.kit_chests_only else "; behind all other work"))
            self._queued_duplicates = queued, ledger.kit_chests_only

    def waiting_second_cells(self) -> frozenset[str]:
        """Items whose next mall cell would be a second one, while the kit has no chest for it."""
        ledger = ab._MATERIAL_RESERVATION_LEDGER
        if ledger is None or not ledger.kit_chests_only:
            return frozenset()
        # A cell already being built keeps its choice so the base can finish it.
        building = {p.target_item for p in ledger.projects.values()
                    if p.compact_cell is not None and p.compact_cell.dispatch_started and ledger.project_is_active(p.project_id)}
        return ledger.standing_items - building

    def _active_projects(self) -> dict | None:
        ledger = ab._MATERIAL_RESERVATION_LEDGER
        if ledger is None:
            return None
        projects = {}
        for project in ledger.projects.values():
            if ledger._active(project):
                missing = {
                    i: n - project.reserved.get(i, 0) for i, n in project.required.items()
                    if project.reserved.get(i, 0) < n
                }
                projects[project.project_id] = {
                    "state": project.state, "reserved": dict(project.reserved),
                    "missing": missing, "target_item": project.target_item,
                    "required": dict(project.required), "active": True,
                }
        return projects

    def _build_economics(self, *, bundle: Mapping | None = None, transactions_override: dict | None = None,
                         loans_raw: str = "", loans_parsed: tuple | None = None,
                         statuses: Mapping | None = None, counters: Mapping | None = None) -> dict:
        projects = self._active_projects()
        read_client = _BundleReadClient(self.client, bundle, loans_raw) if bundle is not None else self.client
        budget = ab.observe_mall_slot_budget(read_client, SURFACE, FORCE, conservative=False)
        independent = budget.independent
        slots = {
            "capacity": budget.cap, "unlimited": budget.unlimited, "occupied": None, "free": None,
            "scope": None if independent is None else "demand" if independent else "bootstrap",
            "includes_ghosts": True,
        }
        try:
            if independent is not None:
                survey = ab.mall_demand_slot_count if independent else ab.mall_slot_count
                slots["occupied"] = survey(read_client, SURFACE, self.reference_point)
                if slots["capacity"] is not None:
                    slots["free"] = max(0, slots["capacity"] - slots["occupied"])
        except Exception:
            pass
        try:
            if bundle is not None and loans_parsed is not None and statuses is not None and counters is not None:
                loans = self._observe_loans_from_bundle(bundle, loans_parsed, statuses, counters)
            else:
                from orchestrator.mall_reconciliation import observe_loans
                loans = observe_loans(self.client, SURFACE, FORCE, include_planning=True)
        except Exception:
            loans = None
        try:
            cells = mall_control.observe_cells(
                read_client, self.script_output, SURFACE, FORCE,
                self.reference_point, ab._MALL_RECIPE_ANCHORS,
            )
        except Exception:
            cells = None
        try:
            cache = getattr(self, "_guarded_configuration_cache", None)
            if cache is not None and cache[0] is self.client:
                guarded_configuration = cache[1]
            else:
                from orchestrator.configuration_preconditions import supports_configuration_preconditions
                guarded_configuration = supports_configuration_preconditions(self.client)
                if guarded_configuration is not None:
                    self._guarded_configuration_cache = (self.client, guarded_configuration)
        except Exception:
            guarded_configuration = None
        if transactions_override is not None:
            transactions = transactions_override
        else:
            try:
                transactions = self.material_transactions()
            except Exception:
                transactions = None
        requester_draws = None
        owned_mall_resume_guarded = False
        try:
            from orchestrator.mall_construction import observe
            from orchestrator.configuration_preconditions import supports_unconfigured_recipe_preconditions
            pending_mall_cells = observe(read_client, self.invocations, self.reference_point)
            if pending_mall_cells:
                resume_cache = getattr(self, "_unconfigured_recipe_cache", None)
                if resume_cache is not None and resume_cache[0] is self.client:
                    owned_mall_resume_guarded = resume_cache[1]
                else:
                    owned_mall_resume_guarded = supports_unconfigured_recipe_preconditions(self.client)
                    if owned_mall_resume_guarded:
                        self._unconfigured_recipe_cache = (self.client, True)
        except Exception:
            pending_mall_cells = None
        if self.chain_economics_enabled and projects is not None:
            items = sorted({item for project in projects.values() for item in project["required"]})
            if len(items) <= 128:
                if bundle is not None and "requester_draws" in bundle:
                    requester_draws = dict(bundle["requester_draws"])
                else:
                    try:
                        requester_draws = {
                            item: ab.live_base.logistic_request_total(self.client, SURFACE, FORCE, item)
                            for item in items
                        }
                    except Exception:
                        pass
        return {
            "version": 1, "projects": projects, "loans": loans, "slots": slots, "cells": cells,
            "guarded_configuration": guarded_configuration, "transactions": transactions,
            "requester_draws": requester_draws, "pending_mall_cells": pending_mall_cells,
            **({"plate_draws": (bundle or {}).get("requester_draws")} if self._observe_plate_draws else {}),
            "owned_mall_resume_guarded": owned_mall_resume_guarded,
        }

    @_scoped
    def economics(self) -> dict:
        """Read-only mall facts; failed components stay null, independently of other surveys."""
        try:
            store, transaction, placements, keys, packet_keys = self._oil_plan_context()
        except Exception as error:
            store, transaction, placements, keys, packet_keys = None, None, [], [], []
            tx_override = {"opening_oil": {"error": f"{type(error).__name__}: {error}"[:200]}}
        else:
            tx_override = None
        draw_items: list[str] = []
        if self.chain_economics_enabled:
            projects = self._active_projects()
            if projects is not None:
                items = sorted({item for project in projects.values() for item in project["required"]})
                if len(items) <= 128:
                    draw_items = items
        tx_overridden = (
            type(self).material_transactions is not DeterministicSession.material_transactions
            or "material_transactions" in self.__dict__
        )
        bundle = self._query_live_bundle(oil_placements=placements, draw_items=draw_items)
        if bundle is None:
            return self._build_economics(transactions_override=tx_override)
        loans_parsed, statuses, counters, loans_raw = self._loans_and_health_from_bundle(bundle)
        if not tx_overridden:
            if tx_override is None:
                tx_override = self._material_transactions_from_bundle(store, transaction, keys, packet_keys, bundle)
            tx_override = {**tx_override, **self._bootstrap_steam_transaction(bundle)}
        return self._build_economics(
            bundle=bundle, transactions_override=tx_override,
            loans_raw=loans_raw, loans_parsed=loans_parsed, statuses=statuses, counters=counters,
        )

    @_scoped
    def post_decision_bundle(self, *, bounded: bool = False) -> dict:
        """Collect post-op transactions, batch crafts, built network, and next-decision economics in one /sc call."""
        tx_overridden = (
            type(self).material_transactions is not DeterministicSession.material_transactions
            or "material_transactions" in self.__dict__
        )
        crafts_overridden = (
            type(self).active_batch_crafts is not DeterministicSession.active_batch_crafts
            or "active_batch_crafts" in self.__dict__
        )
        net_overridden = (
            type(self).built_network is not DeterministicSession.built_network
            or "built_network" in self.__dict__
        )
        econ_overridden = (
            type(self).economics is not DeterministicSession.economics
            or "economics" in self.__dict__
        )
        try:
            store, transaction, placements, keys, packet_keys = self._oil_plan_context()
            oil_error = None
        except Exception as error:
            store, transaction, placements, keys, packet_keys = None, None, [], [], []
            oil_error = {"opening_oil": {"error": f"{type(error).__name__}: {error}"[:200]}}
        draw_items: list[str] = []
        if self.chain_economics_enabled:
            projects = self._active_projects()
            if projects is not None:
                items = sorted({item for project in projects.values() for item in project["required"]})
                if len(items) <= 128:
                    draw_items = items
        bundle = self._query_live_bundle(oil_placements=placements, draw_items=draw_items)
        if bundle is None:
            return {
                "material_transactions": self.material_transactions(),
                "active_batch_crafts": self.active_batch_crafts(bounded=bounded),
                "built_network": self.built_network(),
                "economics": None,
            }
        loans_parsed, statuses, counters, loans_raw = self._loans_and_health_from_bundle(bundle)
        if tx_overridden:
            transactions = self.material_transactions()
        else:
            oil = (oil_error if oil_error is not None
                   else self._material_transactions_from_bundle(store, transaction, keys, packet_keys, bundle))
            transactions = {**oil, **self._bootstrap_steam_transaction(bundle)}
        batches = (
            self.active_batch_crafts(bounded=bounded)
            if crafts_overridden
            else self._active_batch_crafts_from_bundle(bundle, loans_parsed, counters, bounded=bounded)
        )
        network = self.built_network() if net_overridden else int(bundle["built_network"])
        economics = (
            None if econ_overridden
            else self._build_economics(
                bundle=bundle, transactions_override=transactions,
                loans_raw=loans_raw, loans_parsed=loans_parsed, statuses=statuses, counters=counters,
            )
        )
        return {
            "material_transactions": transactions,
            "active_batch_crafts": batches,
            "built_network": network,
            "economics": economics,
        }

    def _raise_stock_gate(self, item: str, preview: dict) -> dict:
        result = mall_control.execute_raise(item, preview, observe=self._stock_control_observation,
                                            submit=self._submit_stock_gate, floors=ab._MALL_STOCK_GATE_FLOORS)
        if result.get("submitted"):
            # Record the raise separately so a later finite produce cannot lower it.
            key = (SURFACE, FORCE, item)
            ab._RAISED_STOCK_GATE_FLOORS[key] = max(ab._RAISED_STOCK_GATE_FLOORS.get(key, 0),
                                                    ab._MALL_STOCK_GATE_FLOORS.get(key, 0))
        return result

    def _submit_stock_gate(self, plan: dict, name: str) -> dict:
        # Use the shared validator/authorization/bridge submission without the
        # construction wrapper's clutter, pole relocation or ledger side effects.
        self.invocations.require_clear()
        validate_build_plan(plan)
        authorization = build_layout_authorization([(name, plan)])
        report = _build_layout_report(self.bridge, authorization, plan)
        if not report.get("ok"):
            raise ValueError(str(report)[:200])
        return report

    def _stock_control_observation(self) -> dict:
        from orchestrator.operation_observation import economics_observation
        return economics_observation(self.economics(), self.stock_networks())

    @_scoped
    def material_transactions(self) -> dict:
        """Current material delivery facts for selected immutable transactions; unknown stays explicit."""
        try:
            store, transaction, placements, keys, packet_keys = self._oil_plan_context()
        except Exception as error:
            return {"opening_oil": {"error": f"{type(error).__name__}: {error}"[:200]}}
        if store is None or transaction is None:
            return {}
        if transaction["complete"]:
            return self._material_transactions_from_bundle(store, transaction, keys, packet_keys, None)
        bundle = self._query_live_bundle(oil_placements=placements)
        if bundle is not None:
            return self._material_transactions_from_bundle(store, transaction, keys, packet_keys, bundle)
        return self._material_transactions_uncached(store)

    def _packets_pending(self, store) -> list[str] | None:
        """Selected oil packets not yet released (a placement neither ghosted nor built), or None if unreadable."""
        from orchestrator import live_base
        try:
            transaction = _load_oil_transaction_cached(store)
            if transaction["complete"]:
                return []
            return [name for name, packet in transaction["intent"]["packets"]
                    if live_base.plan_construction_status(self.client, SURFACE, FORCE, packet)["unplaced"]]
        except Exception:  # noqa: BLE001 -- an unreadable survey is no evidence
            return None

    @_scoped
    def acceptance(self) -> dict:
        """The deterministic runtime's own milestone predicates (orchestrator/checkpoint_milestones.py) on the
        live world: passed / failed / unknown per C0..C6, monotonic once passed. The runner's C phases are rate
        proxies; these are the acceptance checks results are compared on. The first call is the baseline."""
        from orchestrator.checkpoint_milestones import (CheckpointEvaluator, _foundation_ready, evaluate_milestone,
                                                         starter_blocker, track_item_production)
        from orchestrator.checkpoint_observer import LiveCheckpointObservationAdapter, ObservationUnsupported
        from orchestrator.checkpoint_evidence import bounded_history, new_evidence_state, evidence_failure, evidence_success
        if not hasattr(self, "_evaluator"):
            self._evaluator, self._baseline, self._history = CheckpointEvaluator(), None, []
            self._evidence_state = new_evidence_state()
        self.acceptance_checks = None  # never journal an earlier sample's checks beside a new error
        self.acceptance_fresh = None
        self.foundation_observations = None
        try:
            snapshot = LiveCheckpointObservationAdapter(self.client, self.bridge, surface=SURFACE, force=FORCE,
                                                        reference_point=self.reference_point,
                                                        bootstrap_profile=PROFILE).observe().snapshot
        except ObservationUnsupported as error:  # Telemetry failure: unknown, never a failed milestone.
            evidence_failure(self._evidence_state)
            return {"error": str(error)[:200]}
        except Exception:
            evidence_failure(self._evidence_state)
            raise
        snapshot = track_item_production(snapshot, self._history[-1] if self._history else None)
        # Persist the exact normalized inputs to readiness, including missing fields.
        self.foundation_observations = {name: {"tick": snapshot.tick,
            "observation": asdict(snapshot.foundations[name]) if name in snapshot.foundations else None,
            "ready": _foundation_ready(snapshot, name)} for name in ("iron", "copper", "stone")}
        self._baseline = self._baseline or snapshot
        # Per-starter facts for the ops brief, from this acceptance sample (refreshed with each check).
        self.starter_facts = {name: {"present": snapshot.starters[name].present,
                                     "healthy": snapshot.starters[name].healthy,
                                     "producing": snapshot.starters[name].producing,
                                     "output_count": snapshot.starters[name].output_count,
                                     "blocker": starter_blocker(snapshot, name), "tick": snapshot.tick}
                              if name in snapshot.starters else {"blocker": "unobserved", "tick": snapshot.tick}
                              for name in ("iron", "copper", "stone")}
        # Observed foundation readiness per plate: bots may finish a foundation after its operation returned a
        # wait, which the operation history alone never records (C12: 24 runs never offered the starter retirement).
        self.foundation_facts = {plate: _foundation_ready(snapshot, name)
                                 for plate, name in (("iron-plate", "iron"), ("copper-plate", "copper"),
                                                     ("stone-brick", "stone"))}
        if not self._history or snapshot != self._history[-1]:
            self._history = bounded_history(self._history + [snapshot])
        snapshot = self._history[-1]  # canonical representative for identity-sensitive predicates
        evidence_success(self._evidence_state, self._baseline, self._history)
        # Fresh: the stateless predicates on this sample. The evaluator's latch answers "passed" forever once
        # reached, so a latched final could not show a regression (review 2026-10-20).
        fresh = {m.checkpoint_id: evaluate_milestone(m.checkpoint_id, snapshot, baseline=self._baseline,
                                                     history=self._history, milestones=self._evaluator.milestones)
                 for m in self._evaluator.milestones}
        self._evaluator.reached.update(cid for cid, r in fresh.items() if r.passed)
        self.acceptance_fresh = {cid: r.status.value for cid, r in fresh.items()}
        # Which check blocks each milestone not passing now: a bare "failed" cannot tell a missing fact from a gap.
        self.acceptance_checks = {
            cid: {"failed": sorted(k for k, v in (r.evidence.get("checks") or {}).items() if v is False),
                  "unknown": sorted(r.missing),
                  **{k: v for k, v in r.evidence.items() if _journal_scalar(v)}}
            for cid, r in fresh.items() if not r.passed}
        # Historical (monotonic) statuses: reached once, passed for the rest of the run.
        return {cid: "passed" if cid in self._evaluator.reached else r.status.value for cid, r in fresh.items()}

    def export_restart_state(self, *, mod_scope: str) -> dict:
        from orchestrator.checkpoint_restart_state import export_restart_state
        if not hasattr(self, "_evaluator") or self._baseline is None:
            raise ValueError("Strict acceptance baseline has not been observed")
        return export_restart_state(self.script_output, self.episode_id, mod_scope,
                                    self._baseline, self._history, self._evaluator, self._evidence_state)

    def restore_restart_acceptance(self, state) -> None:
        from orchestrator.checkpoint_restart_state import RestartState
        if (not isinstance(state, RestartState) or state.episode_id != self.episode_id
                or state.script_output != self.script_output.resolve()):
            raise ValueError("Restart state does not match session identity")
        if hasattr(self, "_evaluator"):
            raise ValueError("Cannot replace initialized strict acceptance state")
        self._baseline, self._history, self._evaluator = state.baseline, list(state.history), state.evaluator
        self._evidence_state = state.evidence_state

    def close(self) -> None:
        set_active_material_ledger(None)
