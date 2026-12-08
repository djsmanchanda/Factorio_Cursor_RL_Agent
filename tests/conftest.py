# Path: tests/conftest.py
# Purpose: Share immutable fixtures and apply the repository's explicit test taxonomy.

import ast
import copy
import importlib
import inspect
import textwrap
from dataclasses import dataclass, fields, is_dataclass
from pathlib import Path

import pytest

from planners.electronics_block import build_electronics_block
from planners.electronics_world import load_electronics_world_spec

_FIXTURE = Path(__file__).parent / "fixtures" / "electronics_world_spec.json"

# Primary domains are mutually exclusive. Capability and cost markers below
# are orthogonal, so `-m "deterministic and not slow"` and `-m lua` remain
# meaningful without duplicating test files into artificial directories.
_TRAINING_FILES = {
    "test_laya_decision_pacing.py",
    "test_laya_ops_initialization.py",
    "test_training_batch_cli.py", "test_training_candidates.py",
    "test_training_compute.py", "test_training_episode.py",
    "test_training_evaluation.py", "test_training_factorio_bridge.py",
    "test_training_isolation.py", "test_training_lab_contracts.py",
    "test_training_lab_validation_lua.py", "test_training_observer.py",
    "test_training_policies.py", "test_training_population.py",
    "test_training_power.py", "test_training_research.py",
    "test_training_rewards.py", "test_training_scenarios.py",
    "test_training_scheduler.py", "test_training_store.py",
    "test_training_surrogate.py", "test_zoning.py",
    "test_zoning_allocation.py", "test_zoning_geometry.py",
    "test_zoning_scoring.py",
}
_OPS_HINTS = (
    "laya_batch", "laya_host_scheduler",
    "campaign", "controls", "dashboard", "journal", "log_retention",
    "observatory", "research_commands", "runner", "server", "worker",
)
_DETERMINISTIC_HINTS = (
    "alternating_scheduler", "autonomous", "baseline", "bootstrap",
    "construction_stock", "extraction", "ghost_diagnostics", "mall",
    "material_reservations", "mine_", "mining_coverage", "mission_state",
    "plate_", "power_and_belt", "power_district", "prep_", "priority",
    "recoverable_retirement", "refinery", "run_loop", "stage_chemical",
    "starter_", "stock_gating",
)

# This list is intentionally small and reviewable. The fast gate protects the
# highest-value safety/contracts across all domains; breadth remains in the
# scheduled/manual full suite instead of masquerading as fast validation.
# `tests/test_test_taxonomy.py` holds the reviewed fast-gate test budget.
_FAST_FILES = {
    "test_configuration_preconditions.py",
    "test_laya_replay_restart_sidecars.py", "test_laya_pm_replay_review_fixes.py",
    "test_laya_decision_pacing.py", "test_mall_reconciliation.py",
    "test_laya_ops_mall_levers.py", "test_laya_scaleup_perf.py", "test_ac_phase_gate_levers.py",
    "test_reservation_modernization_levers.py", "test_c7_c9_scaling_levers.py",
    "test_checkpoint_observer.py",
    "test_laya_ops_initialization.py", "test_mall_cell_release_lua.py",
    "test_laya_batch.py",
    "test_laya_cohort_metrics.py", "test_laya_run_retention.py", "test_laya_host_scheduler.py", "test_laya_research.py", "test_laya_ops_checkpoint.py",
    "test_laya_cohort_closeout.py",
    "test_laya_review_regressions.py", "test_laya_ops_data.py", "test_laya_blocker_unchanged.py",
    "test_action_catalog.py", "test_bootstrap_district.py",
    "test_campaign_runtime.py", "test_campaign_writable_root.py", "test_capacity_model.py",
    "test_factory_invariants.py", "test_fluid_routing.py",
    "test_fluid_systems.py", "test_infrastructure.py",
    "test_laya_ops_runner.py", "test_mall_bootstrap.py",
    "test_mall_growth.py",
    "test_mission_state.py", "test_reservation_stock_smoke.py",
    "test_module_integrity.py", "test_plan_self_collision.py",
    "test_preflight.py", "test_recipe_catalog_contract.py", "test_recipe_catalog_drift.py",
    "test_resource_district_state.py", "test_run_loop_bounds.py",
    "test_runner_log_retention.py", "test_runtime_mod_split.py", "test_sandbox_contracts.py",
    "test_science_recipe_graph.py", "test_standing_stock_cap.py",
    "test_training_isolation.py",
    "test_teardown_storage_room.py", "test_starter_provider_retention.py",
    "test_session_semantics.py", "test_session_config.py", "test_mall_slot_budget.py",
    "test_operation_boundary_modernization.py",
    "test_source_boundaries.py",
    "test_test_taxonomy.py", "test_laya_coordinator_health.py", "test_undefined_names.py",
    "test_milestone_version_docs.py", "test_status_freshness.py", "test_repo_case_hygiene.py",
    "test_training_power.py", "test_training_rewards.py",
    "test_transport_occupancy.py",
}
# Deterministic-showcase policy breadth: every case still runs in the complete
# suite and in `-m deterministic_policy` before a freeze. The fast gate keeps
# the reservation/stock invariants in `test_reservation_stock_smoke.py`.
_DETERMINISTIC_POLICY_FILES = {
    "test_construction_stock.py", "test_material_reservations.py",
}
# Repository-wide breadth that is not expensive, only wide: the fast gate keeps
# the core production packages and `test_undefined_names.py` covers tooling.
_SCHEDULED_BREADTH_NODE_FRAGMENTS = {
    "test_laya_cohort_closeout.py::test_closeout_rejects_mixed_plan_and_skips_unstarted_cohort",
    "test_module_integrity.py::test_module_calls_only_names_it_can_resolve[helper_agent/",
    "test_module_integrity.py::test_module_calls_only_names_it_can_resolve[tools/",
    "test_module_integrity.py::test_module_calls_only_names_it_can_resolve[orchestrator/foundation_capacity.py]",
    "test_module_integrity.py::test_module_calls_only_names_it_can_resolve[orchestrator/foundation_plate_trunks.py]",
}
# Markers that place a case outside the per-change fast gate by definition.
_NEVER_FAST_MARKERS = frozenset({"deterministic_policy", "policy_constant", "experimental"})
_SLOW_FILES = {
    "test_electronics_bundle_preflight.py", "test_electronics_cli.py",
    "test_resource_district_variants.py", "test_training_candidates.py",
    "test_world_generation.py",
}
_SLOW_NODE_FRAGMENTS = {
    "test_infrastructure.py::test_composed_processing_bundle",
    "test_infrastructure.py::test_composed_bundle_validator",
    "test_property_belt_bridges.py::test_chest_to_chest_bounded_obstacle_proof",
    "test_training_scenarios.py::test_curriculum_generates_one_hundred",
    "test_training_scenarios.py::test_staged_obstacles_are_seeded",
}
_EXHAUSTIVE_NODE_FRAGMENTS = {
    "test_resource_district_variants.py::test_identical_inputs_produce_byte_stable_metrics",
    "test_training_candidates.py::test_one_hundred_scenarios",
    "test_training_candidates.py::test_candidates_anchor_the_first_pole",
    "test_training_candidates.py::test_candidates_supply_the_delivery_inserter",
    "test_training_candidates.py::test_staged_drill_prefixes",
    "test_training_candidates.py::test_staged_routes_turn",
    *_SLOW_NODE_FRAGMENTS,
}
_LUA_FILES = {
    "test_production_startup_lua.py", "test_property_collision_rotation_lua.py",
    "test_atomic_removal_preflight.py", "test_logistic_sections_lua.py",
    "test_recipe_catalog_lua.py", "test_research_lua.py",
    "test_science_telemetry_lua.py", "test_training_lab_validation_lua.py",
}
_LUA_NODE_FRAGMENTS = {
    "test_teardown_storage_room.py::test_storage_probe_excludes_target_capacity",
    "test_checkpoint_observer.py::test_missing_watch_command",
    "test_checkpoint_observer.py::test_owned_empty_furnaces",
    "test_checkpoint_observer.py::test_missing_ghost_and_foreign_furnaces",
    "test_checkpoint_observer.py::test_uncrafted_and_deconstructing_furnaces",
    "test_checkpoint_observer.py::test_unavailable_entity_counter",
    "test_checkpoint_observer.py::test_neighboring_district",
    "test_checkpoint_observer.py::test_item_production_uses_surface_item_statistics",
    "test_bootstrap_supply.py::test_generated_seed_lua_is_syntactically_valid",
    "test_laya_land_grid.py::test_wide_survey_lua_runs_for_any_surface_name",
    "test_runtime_mod_split.py::test_both_runtime_mods_load_and_register_disjoint_commands",
    "test_runtime_mod_split.py::test_runtime_mods_route_output_and_remote_interfaces",
    "test_runtime_mod_split.py::test_activation_writes_runtime_setting_back_to_engine",
}
_LOOPBACK_NODE_FRAGMENTS = {
    "test_observatory_control.py::test_training_control_endpoints",
    "test_training_observer.py::test_http_dashboard",
}
_INTEGRATION_FILES = {
    "test_electronics_cli.py", "test_linux_deterministic_campaign.py",
}
_LIVE_REGRESSION_FILES = {
    "test_bootstrap_priorities.py", "test_cohesive_smelter_expansion.py",
    "test_extraction_separation.py", "test_plate_bootstrap_circle.py",
}
_SOURCE_TRIPWIRE_FILES = {
    "test_executor_settings_coverage.py",
    "test_research_lua.py",
}
_SOURCE_TRIPWIRE_NODE_FRAGMENTS = {
    "test_landfill_executor_contract.py::test_lua_executor",
    "test_power_district.py::test_power_plans_request_runtime_atomic_preflight",
    "test_recipe_catalog_lua.py::test_recipe_catalog_uses",
    "test_refinery_blueprints.py::test_lua_executor_applies",
    "test_science_telemetry_lua.py::test_science_status_module_is_registered_from_control",
    "test_stock_gating.py::test_the_executor_applies_the_gate",
    "test_stock_gating.py::test_the_gate_is_a_reapplied_setting_not_a_creation_time_field",
    "test_stock_gating.py::test_a_gate_that_does_not_land_is_reported_rather_than_swallowed",
    "test_stock_gating.py::test_the_gate_is_verified_after_it_is_written",
    "test_stock_gating.py::test_the_executor_clears_and_verifies_an_old_gate",
    "test_upgrades_lua.py::test_upgrade_module_uses_the_native_order_api",
}

# These caches and ledgers are process-global in production because one runner
# owns one episode. Tests exercise many episodes in one interpreter, so restore
# their pre-test contents explicitly instead of depending on collection order.
_ISOLATED_MUTABLE_STATE = {
    "planners.recipe_data": ("LINE_RECIPES",),
    "orchestrator.autonomous_builder": (
        "_BOOTSTRAP_DISTRICT_LEDGER",
        "_MATERIAL_RESERVATION_LEDGER",
        "_BOOTSTRAP_WORK_LEDGER",
        "_STAGE_DELIVERY_PROVIDERS",
        "_REFINERY_SITE_RESERVATIONS",
        "_TRANSFERABLE_WAITS",
        "_BLOCKING_MALL_ITEMS",
        "_DRAIN_WATCH_LAST_TRANSFERABLE",
        "_DRAIN_WATCH_PREVIOUS_TRANSFERABLE",
        "UNBACKED_DRAWS",
        "MANAGED_INTERMEDIATE_SOURCES",
        "_BOOTSTRAP_SHARED_PROVIDER_ITEMS",
        "_MALL_REFRESH_SIGNATURES",
        "_MALL_PROVIDER_CAPACITY_FLOORS",
        "_MALL_STOCK_GATE_FLOORS",
        "_MALL_ITEM_PROVIDER_LIMITS",
        "_CRAFT_PROOF_CONSUMED",
        "_STARTER_PROVIDER_RECLAIM_ORDERED", "_STARTER_PROVIDER_LAST_NOTE",
        "_AC_LOAN_UNLOCKS_MALL_SLOTS",
        "_AC_BOOTSTRAP_SEED_DELIVERED",
        "_OIL_KIT_MALL_CAPS_ENABLED",
        "_OIL_KIT_CAP_ANNOUNCED",
        "_KIT_LOAN_PROMOTION_ENABLED",
        "_KIT_LOAN_BORROWS",
        "_AC_CONSUMER_BATCH_ENABLED",
        "_AC_CONSUMER_BATCH_ANNOUNCED",
        "_ENGINE_BATCH_ENABLED",
        "_LADDER_PLACED_RUNGS_ENABLED",
        "_POST_AC_FINITE_BATCH_ENABLED",
        "_AC_KIT_PROMOTION_ENABLED",
        "_FAST_LOAN_POLL_ENABLED",
        "_LOAN_INPUT_RECOVERY_ENABLED",
        "_NO_HIDDEN_EXTEND_SUBSTITUTION_ENABLED",
        "_EXPOSE_CHEMICAL_LADDER_RUNGS_ENABLED",
        "_POWER_SHORTFALL_UNLOCKS_POWER_DISTRICT_ENABLED",
        "_STEEL_DEMAND_UNLOCKS_PROMOTION_ENABLED",
        "_EXPANDABLE_MALL_GRID_ENABLED",
        "_RELEASE_PLACED_MALL_BILL_ENABLED",
        "_DEPENDENCY_DEPTH_RESERVATIONS_ENABLED",
        "_PER_PACKET_OIL_PRECHECK_ENABLED",
    ),
    "orchestrator.resource_patches": ("_PATCH_CACHE",),
    "orchestrator.mall_builder": ("_OWNED_OVERFLOW_CACHE",),
    "orchestrator.material_reservations": ("_ACTIVE_LEDGER",),
    "orchestrator.session_semantics": ("_operation_session_active", "_main_session_integrate_semantics"),
    "orchestrator.stage_extraction": ("_NEW_DIRECT_MINE_CACHE", "_SECOND_COLLECTOR_ROW_FAILURES"),
    "orchestrator.construction_coverage": (
        "_PENDING_POWER_BRIDGES", "_COVERAGE_PROGRESS",
    ),
    "orchestrator.stage_chemical": ("_CRUDE_EXPANSION_FAILED_CELLS",),
    "orchestrator.live_base": ("_MALFORMED_STOCK_CHUNKS",),
}


@dataclass(frozen=True)
class FastGateSummary:
    """Fast-gate size measured over one session's collection."""

    fast_count: int
    fast_files: frozenset[str]
    collected_files: frozenset[str]


FAST_GATE_SUMMARY = pytest.StashKey[FastGateSummary]()


def _fast_eligible(filename: str, nodeid: str, marker_names: set[str]) -> bool:
    """Whether a curated fast file's case belongs in the per-change gate."""
    return (
        filename in _FAST_FILES
        and not marker_names & ({"slow", "exhaustive", "integration"} | _NEVER_FAST_MARKERS)
        and not any(fragment in nodeid for fragment in _SCHEDULED_BREADTH_NODE_FRAGMENTS)
    )


def _primary_domain(filename: str) -> str:
    if filename in _TRAINING_FILES or filename.startswith("test_training_"):
        return "training"
    if any(hint in filename for hint in _OPS_HINTS):
        return "ops"
    if any(hint in filename for hint in _DETERMINISTIC_HINTS):
        return "deterministic"
    return "contracts"


def _module_source_names(path: Path) -> frozenset[str]:
    """Find module constants populated from inspect.getsource calls."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, SyntaxError):
        return frozenset()

    names = set()
    for statement in tree.body:
        value = getattr(statement, "value", None)
        if value is None or not any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "inspect"
            and node.func.attr == "getsource"
            for node in ast.walk(value)
        ):
            continue
        targets = statement.targets if isinstance(statement, ast.Assign) else (
            [statement.target] if isinstance(statement, ast.AnnAssign) else []
        )
        names.update(target.id for target in targets if isinstance(target, ast.Name))
    return frozenset(names)


def _source_tripwire_matches(
    filename: str,
    nodeid: str,
    item_source: str,
    module_source_names: frozenset[str] = frozenset(),
) -> bool:
    """Return whether one collected case asserts directly against source text."""
    if (
        filename in _SOURCE_TRIPWIRE_FILES
        or any(fragment in nodeid for fragment in _SOURCE_TRIPWIRE_NODE_FRAGMENTS)
        or "inspect.getsource(" in item_source
    ):
        return True
    if not module_source_names:
        return False
    try:
        item_tree = ast.parse(textwrap.dedent(item_source))
    except SyntaxError:
        return False
    referenced_names = {
        node.id
        for node in ast.walk(item_tree)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
    }
    return bool(referenced_names & module_source_names)


def _collected_item_source(item: pytest.Item) -> str:
    try:
        return inspect.getsource(item.obj)
    except (OSError, TypeError):
        return ""


def _restore_mutable_value(module, name: str, snapshot) -> None:
    current = getattr(module, name)
    if isinstance(snapshot, dict) and isinstance(current, dict):
        current.clear()
        current.update(copy.deepcopy(snapshot))
    elif isinstance(snapshot, set) and isinstance(current, set):
        current.clear()
        current.update(copy.deepcopy(snapshot))
    elif isinstance(snapshot, list) and isinstance(current, list):
        current.clear()
        current.extend(copy.deepcopy(snapshot))
    elif is_dataclass(snapshot) and type(current) is type(snapshot):
        for field in fields(snapshot):
            _restore_mutable_value(current, field.name, getattr(snapshot, field.name))
    else:
        setattr(module, name, copy.deepcopy(snapshot))


@pytest.fixture(autouse=True)
def isolate_mutable_runtime_state():
    """Keep deterministic runner caches from leaking between test cases."""
    snapshots = []
    for module_name, names in _ISOLATED_MUTABLE_STATE.items():
        module = importlib.import_module(module_name)
        for name in names:
            snapshots.append((module, name, copy.deepcopy(getattr(module, name))))

    yield

    for module, name, snapshot in snapshots:
        _restore_mutable_value(module, name, snapshot)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Attach domain, cost, and environment markers from one audited map."""
    module_source_names: dict[Path, frozenset[str]] = {}
    fast_items: list[pytest.Item] = []
    for item in items:
        path = Path(str(item.path))
        filename = path.name
        nodeid = item.nodeid
        primary = {m.name for m in item.iter_markers() if m.name in {"contracts", "deterministic", "training", "ops"}}
        if len(primary) > 1:
            raise pytest.UsageError(f"multiple primary domains for {nodeid}: {sorted(primary)}")
        if not primary:
            item.add_marker(getattr(pytest.mark, _primary_domain(filename)))

        slow = filename in _SLOW_FILES or any(
            fragment in nodeid for fragment in _SLOW_NODE_FRAGMENTS
        )
        exhaustive = any(
            fragment in nodeid for fragment in _EXHAUSTIVE_NODE_FRAGMENTS
        )
        lua = filename in _LUA_FILES or any(
            fragment in nodeid for fragment in _LUA_NODE_FRAGMENTS
        )
        loopback = any(
            fragment in nodeid for fragment in _LOOPBACK_NODE_FRAGMENTS
        )
        integration = (
            filename in _INTEGRATION_FILES or lua or loopback
        )
        if slow:
            item.add_marker(pytest.mark.slow)
        if exhaustive:
            item.add_marker(pytest.mark.exhaustive)
        if lua:
            item.add_marker(pytest.mark.lua)
        if loopback:
            item.add_marker(pytest.mark.loopback)
        if integration:
            item.add_marker(pytest.mark.integration)
        if filename in _LIVE_REGRESSION_FILES:
            item.add_marker(pytest.mark.live_regression)
        if filename in _DETERMINISTIC_POLICY_FILES:
            item.add_marker(pytest.mark.deterministic_policy)

        if path not in module_source_names:
            module_source_names[path] = _module_source_names(path)
        if _source_tripwire_matches(
            filename,
            nodeid,
            _collected_item_source(item),
            module_source_names[path],
        ):
            item.add_marker(pytest.mark.source_tripwire)

        marker_names = {marker.name for marker in item.iter_markers()}
        if "fast" in marker_names and marker_names & _NEVER_FAST_MARKERS:
            raise pytest.UsageError(
                f"{nodeid} is explicitly fast but also "
                f"{sorted(marker_names & _NEVER_FAST_MARKERS)}"
            )
        if _fast_eligible(filename, nodeid, marker_names):
            item.add_marker(pytest.mark.fast)
            marker_names.add("fast")
        if "fast" in marker_names:
            fast_items.append(item)

    # Recorded before `-m` deselection, so a full-suite session (including
    # `-m fast`) can check the gate budget without a second collection.
    config.stash[FAST_GATE_SUMMARY] = FastGateSummary(
        fast_count=len(fast_items),
        fast_files=frozenset(Path(str(item.path)).name for item in fast_items),
        collected_files=frozenset(Path(str(item.path)).name for item in items),
    )


@pytest.fixture(scope="session")
def electronics_world():
    return load_electronics_world_spec(_FIXTURE)


@pytest.fixture(scope="session")
def processing_bundle(electronics_world):
    return build_electronics_block(include_processing=True, world=electronics_world)
