# Path: tests/conftest.py | Purpose: Isolate runtime state and apply explicit test markers.

import copy
import importlib
from dataclasses import dataclass, fields, is_dataclass

import pytest


_OPS_HINTS = (
    "laya_batch", "laya_host_scheduler", "campaign", "runner", "server",
)
_DETERMINISTIC_HINTS = (
    "bootstrap", "mall", "plate_", "power_district", "run_loop", "starter_",
)

# The fast gate protects the highest-value safety and contract checks.
_FAST_FILES = {
    "test_action_catalog.py",
    "test_bootstrap_district.py",
    "test_bootstrap_steam_construction_demand.py",
    "test_bootstrap_steam_fuel_approach.py",
    "test_bootstrap_steam_nested_bill.py",
    "test_campaign_ownership.py",
    "test_campaign_runtime.py",
    "test_capacity_model.py",
    "test_checkpoint_observer.py",
    "test_configuration_preconditions.py",
    "test_factory_invariants.py",
    "test_fluid_routing.py",
    "test_laya_batch.py",
    "test_laya_cohort_closeout.py",
    "test_laya_host_scheduler.py",
    "test_laya_knowledge.py",
    "test_laya_ops_checkpoint.py",
    "test_laya_ops_runner.py",
    "test_laya_research.py",
    "test_laya_variants.py",
    "test_mall_reconciliation.py",
    "test_milestone_version_docs.py",
    "test_laya_operation_outcome.py",
    "test_plan_self_collision.py",
    "test_preflight.py",
    "test_rcon_inline_bridge.py",
    "test_recipe_catalog_contract.py",
    "test_recipe_catalog_drift.py",
    "test_repo_case_hygiene.py",
    "test_reservation_stock_smoke.py",
    "test_run_context.py",
    "test_run_history.py",
    "test_run_loop_bounds.py",
    "test_runtime_mod_split.py",
    "test_training_isolation.py",
    "test_sandbox_contracts.py",
    "test_science_recipe_graph.py",
    "test_service_failure_receipts.py",
    "test_starter_provider_retention.py",
    "test_teardown_storage_room.py",
    "test_test_taxonomy.py",
    "test_training_rewards.py",
    "test_transport_occupancy_contract.py",
}

# Cost and capability markers on individual tests live with their tests. This
# map classifies mixed modules and retains a few pre-existing tier boundaries.
_SCHEDULED_BREADTH_NODE_FRAGMENTS = {
    "test_laya_cohort_closeout.py::test_missing_owner_pending_then_pinned_registration_without_refreeze",
    "test_laya_cohort_closeout.py::test_provider_requires_verified_t3_inbox",
    "test_laya_cohort_closeout.py::test_retired_owner_blocked_and_no_ambient_sender_fallback",
    "test_laya_cohort_closeout.py::test_unavailable_owner_retries_but_ambiguous_send_needs_exact_reconciliation",
    "test_laya_cohort_closeout.py::test_registration_does_not_transfer_to_replaced_freeze",
    "test_laya_cohort_closeout.py::test_multiple_cohorts_notify_only_their_initiating_threads",
    "test_laya_cohort_closeout.py::test_closeout_rejects_mixed_plan_and_skips_unstarted_cohort",
}
_LUA_NODE_FRAGMENTS = {
    "test_checkpoint_observer.py::test_item_production_uses_surface_item_statistics",
    "test_checkpoint_observer.py::test_missing_ghost_and_foreign_furnaces",
    "test_checkpoint_observer.py::test_neighboring_district",
    "test_checkpoint_observer.py::test_owned_empty_furnaces",
    "test_checkpoint_observer.py::test_unavailable_entity_counter",
    "test_checkpoint_observer.py::test_uncrafted_and_deconstructing_furnaces",
    "test_runtime_mod_split.py::test_activation_writes_runtime_setting_back_to_engine",
    "test_runtime_mod_split.py::test_both_runtime_mods_load_and_register_disjoint_commands",
    "test_runtime_mod_split.py::test_runtime_mods_route_output_and_remote_interfaces",
    "test_teardown_storage_room.py::test_storage_probe_excludes_target_capacity",
}

_LUA_FILES = {"test_recipe_return_balance.py", "test_atomic_removal_preflight.py"}
_NEVER_FAST_MARKERS = frozenset({"deterministic_policy", "policy_constant", "experimental"})
_FAST_EXCLUSIONS = _NEVER_FAST_MARKERS | {"slow", "exhaustive", "integration", "lua", "loopback"}


# These caches and ledgers are process-global in production because one runner
# owns one episode. Tests exercise many episodes in one interpreter, so restore
# their pre-test contents explicitly instead of depending on collection order.
_ISOLATED_MUTABLE_STATE = {
    "planners.recipe_data": ("LINE_RECIPES",),
    "orchestrator.autonomous_builder": (
        "_BOOTSTRAP_DISTRICT_LEDGER",
        "_BOOTSTRAP_LOAN_PROGRESS_REVISION",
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
    "orchestrator.stage_transport": ("_IN_MEMORY_SHARED_INTERMEDIATES",),
    "orchestrator.laya_knowledge": ("_GUIDELINE_CACHE",),
    "tools.laya_regression_scheduler": ("_OCCUPANCY_CACHE",),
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
        and not marker_names & _FAST_EXCLUSIONS
        and not any(fragment in nodeid for fragment in _SCHEDULED_BREADTH_NODE_FRAGMENTS)
    )


def _primary_domain(filename: str) -> str:
    if filename.startswith("test_training_"):
        return "training"
    if any(hint in filename for hint in _OPS_HINTS):
        return "ops"
    if any(hint in filename for hint in _DETERMINISTIC_HINTS):
        return "deterministic"
    return "contracts"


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
def isolate_mutable_runtime_state(request):
    """Keep deterministic runner caches from leaking between test cases."""
    if request.node.path.name.startswith("test_forge_"):
        # Forge runs inside Factorio and has no deterministic runner state.
        yield
        return

    snapshots = []
    for module_name, names in _ISOLATED_MUTABLE_STATE.items():
        module = importlib.import_module(module_name)
        for name in names:
            snapshots.append((module, name, copy.deepcopy(getattr(module, name))))

    yield

    for module, name, snapshot in snapshots:
        _restore_mutable_value(module, name, snapshot)


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Apply the domain and environment rules before pytest filters by marker."""
    fast_items = []
    for item in items:
        filename = item.path.name
        nodeid = item.nodeid
        marker_names = {marker.name for marker in item.iter_markers()}
        primary = marker_names & {"contracts", "deterministic", "training", "ops"}
        if len(primary) > 1:
            raise pytest.UsageError(f"multiple primary domains for {nodeid}: {sorted(primary)}")
        if not primary:
            item.add_marker(getattr(pytest.mark, _primary_domain(filename)))

        if filename.endswith("_lua.py") or filename in _LUA_FILES or any(
            fragment in nodeid for fragment in _LUA_NODE_FRAGMENTS
        ):
            if "lua" not in marker_names:
                item.add_marker(pytest.mark.lua)
                marker_names.add("lua")
        if marker_names & {"lua", "loopback"} and "integration" not in marker_names:
            item.add_marker(pytest.mark.integration)
            marker_names.add("integration")

        conflicting = marker_names & _FAST_EXCLUSIONS
        if "fast" in marker_names and conflicting:
            raise pytest.UsageError(f"{nodeid} is explicitly fast but also {sorted(conflicting)}")
        if "fast" in marker_names or _fast_eligible(filename, nodeid, marker_names):
            if "fast" not in marker_names:
                item.add_marker(pytest.mark.fast)
            fast_items.append(item)

    config.stash[FAST_GATE_SUMMARY] = FastGateSummary(
        fast_count=len(fast_items),
        fast_files=frozenset(item.path.name for item in fast_items),
        collected_files=frozenset(item.path.name for item in items),
    )
