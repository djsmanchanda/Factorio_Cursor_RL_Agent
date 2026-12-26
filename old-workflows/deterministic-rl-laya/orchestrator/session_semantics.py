# Path: orchestrator/session_semantics.py | Purpose: Named, session-scoped switches choosing merged-main or integrate semantics for each main-only builder behaviour inside a Laya operation session.
"""Per-behaviour ``main``-versus-``integrate`` semantics inside an operation session.

The merged tree carries deterministic-runtime improvements the integration
branch never had.  The parity cohort ``laya-main-parity-40-20261118`` showed
them, as a set, costing the operation session all C4 progress (steel seed
never sited in 0/40 runs versus 30/40 on ``integrate``), with no single one
provably dominant from the frozen evidence.  So inside a Laya operation
session every behaviour in :data:`BEHAVIORS` follows ``integrate`` by default,
and the session's options, batches and construction match what the decision
layer was trained against.  The deterministic ``run()`` loop never enters an
operation session and keeps every merged-``main`` behaviour unchanged.

Each builder branch names the behaviour it gates (``integrate_behavior`` /
``uses_main_behavior``), so a matched cohort can re-enable them one group or
one behaviour at a time (``OperationSessionConfig.main_geometry_safety``,
``main_full_semantics``, ``main_behavior_overrides``) before this module is
retired.  The groups:

* ``geometry_safety`` (Group 2A): geometric legality and diagnostics only.
* ``layout_policy`` (Group 2B): layout, network-gate, retirement and
  reservation policy.
* ``protected``: the Nov 18 starter-retirement chest return (``211c33c5``,
  ``e07eadfc``).  It always follows ``integrate`` in a session; no group flag
  or override can flip it.  Only the legacy kill switch
  ``main_session_integrate_semantics=False`` (the parity arm) restores it.

Two kinds of state, deliberately separate:

* The process-level session marker (``enter_operation_session``) and the
  legacy kill switch stay module flags: the session constructor's maintenance
  and the deep planner/builder helpers run outside any scope, and the runner
  is one process per world.
* The per-behaviour selection is a ``ContextVar`` scope
  (:func:`use_integrate_semantics`) that ``DeterministicSession`` opens around
  each operation and observation; nesting and exceptions restore the outer
  selection.  With no scope open, every behaviour follows ``integrate``.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

BehaviorGroup = Literal["geometry_safety", "layout_policy", "protected"]


@dataclass(frozen=True)
class MainBehavior:
    """One merged-``main``-only builder behaviour and what ``main`` does that ``integrate`` does not."""

    name: str
    group: BehaviorGroup
    main_does: str


_REGISTRY = (
    # Group 2A: geometric legality and diagnostics.
    MainBehavior("mall_grid_reserved_tiles", "geometry_safety",
                 "coverage and power dodge every planned mall slot, dense-bank and shared-substation "
                 "tile, not only built entities (mall_builder.mall_grid_reserved_tiles)"),
    MainBehavior("mall_cell_footprint_legality", "geometry_safety",
                 "a chosen mall slot is surveyed and refused when foreign infrastructure occupies its "
                 "footprint (mall_builder.assert_mall_cell_footprint_free)"),
    MainBehavior("bridge_hop_lattice", "geometry_safety",
                 "pole-bridge search also tries shorter hops and prefers fewer poles on equal-length "
                 "paths (construction_coverage._searched_bridge_hops)"),
    MainBehavior("coal_component_diagnosis", "geometry_safety",
                 "a pending coal mine with no live component ghosts is reported as missing "
                 "postconditions, not as construction in flight (stage_chemical)"),
    # Group 2B: layout, gate, retirement and reservation policy.
    MainBehavior("demand_sited_refineries", "layout_policy",
                 "refineries are ranked by distance to the live demand point and the siting is "
                 "reported (stage_extraction.plan_local_extraction)"),
    MainBehavior("mirrored_collector_bands", "layout_policy",
                 "parallel mine growth surveys both collector bands of the owned district, not only "
                 "the nearest (stage_extraction)"),
    MainBehavior("mall_cell_substation_funding", "layout_policy",
                 "every paired mall cell funds its own reserved substation, not only the first seed "
                 "half (mall_builder.seed_cell_includes_substation)"),
    MainBehavior("reserved_substation_shortcut", "layout_policy",
                 "a powered reserved mall substation in wire range powers a target without a bridged "
                 "pole corridor (mall_builder.powered_reserved_substation_neighbor)"),
    MainBehavior("standing_network_gates", "layout_policy",
                 "standing non-anchor mall cells carry a demand-derived network stock gate "
                 "(autonomous_builder._standing_mall_stock_target, ensure_produced)"),
    MainBehavior("released_request_multipliers", "layout_policy",
                 "requesters release larger multiples once advanced circuits free the mall "
                 "(autonomous_builder._released_request_multiple)"),
    MainBehavior("storage_proven_teardown", "layout_policy",
                 "bot teardown waits for storage room before ordering removals "
                 "(recoverable_retirement, mine_retirement)"),
    MainBehavior("promoted_slot_retirement", "layout_policy",
                 "a mall cell promoted to a line has its old machines and provider retired "
                 "(autonomous_builder._build_assembled_stage)"),
    MainBehavior("plastic_output_dependency_claim", "layout_policy",
                 "the plastic output packet also claims a dependency budget, not only the project "
                 "bill (autonomous_builder._reserve_plastic_output_chest)"),
    # Protected Nov 18 invariant: never flipped by a group flag or an override.
    MainBehavior("starter_provider_retention", "protected",
                 "a retired direct starter keeps its passive-provider chest standing; nothing in a "
                 "session reclaims it (211c33c5) and it blocked the only steel-seed site in 9/33 "
                 "parity losses (e07eadfc) (autonomous_builder._retire_standing_bootstrap_cells)"),
)

BEHAVIORS: Mapping[str, MainBehavior] = MappingProxyType({b.name: b for b in _REGISTRY})
MAIN_GEOMETRY_SAFETY_BEHAVIORS = frozenset(b.name for b in _REGISTRY if b.group == "geometry_safety")
MAIN_LAYOUT_POLICY_BEHAVIORS = frozenset(b.name for b in _REGISTRY if b.group == "layout_policy")
PROTECTED_INTEGRATE_BEHAVIORS = frozenset(b.name for b in _REGISTRY if b.group == "protected")

# Process-level session marker and legacy kill switch (see module docstring).
_operation_session_active = False
_main_session_integrate_semantics = True
# Behaviours following ``main`` in the innermost scope; None outside any scope.
_SCOPED_MAIN_BEHAVIORS: ContextVar[frozenset[str] | None] = ContextVar(
    "session_main_behaviors", default=None,
)


def _registered(behavior: str) -> MainBehavior:
    try:
        return BEHAVIORS[behavior]
    except (KeyError, TypeError):
        raise ValueError(f"unknown main-only behaviour {behavior!r}; registered: {sorted(BEHAVIORS)}") from None


def validate_main_behavior_overrides(names: Iterable[str]) -> tuple[str, ...]:
    """Registered, non-protected behaviour names as a tuple; anything else raises."""
    if isinstance(names, str):
        raise TypeError("main behaviour overrides must be a sequence of names, not one string")
    selected = tuple(names)
    for name in selected:
        if _registered(name).group == "protected":
            raise ValueError(
                f"{name!r} is the protected Nov 18 starter-chest invariant and always follows integrate "
                "in an operation session; only main_session_integrate_semantics=False restores it"
            )
    return selected


def parse_main_behavior_overrides(text: str) -> tuple[str, ...]:
    """Comma-separated behaviour names (the runner's JSON-safe setting) as validated overrides."""
    if type(text) is not str:
        raise ValueError("main behaviour overrides must be one comma-separated string")
    return validate_main_behavior_overrides(name.strip() for name in text.split(",") if name.strip())


def selected_main_behaviors(*, geometry_safety: bool = False, full_semantics: bool = False,
                            overrides: Iterable[str] = ()) -> frozenset[str]:
    """The behaviours a session config re-enables: Group 2A, Group 2A+2B, plus named overrides."""
    selected = set(validate_main_behavior_overrides(overrides))
    if geometry_safety or full_semantics:
        selected |= MAIN_GEOMETRY_SAFETY_BEHAVIORS
    if full_semantics:
        selected |= MAIN_LAYOUT_POLICY_BEHAVIORS
    return frozenset(selected)


@contextmanager
def use_integrate_semantics(main_behaviors: Iterable[str] = ()) -> Iterator[frozenset[str]]:
    """Scope integrate semantics for the enclosed calls, except the named ``main`` behaviours.

    The outer selection returns when the block exits, including when it raises.
    """
    selected = frozenset(validate_main_behavior_overrides(main_behaviors))
    token = _SCOPED_MAIN_BEHAVIORS.set(selected)
    try:
        yield selected
    finally:
        _SCOPED_MAIN_BEHAVIORS.reset(token)


def enter_operation_session(main_session_integrate_semantics: bool = True) -> None:
    """Mark this process as running inside a Laya operation session."""
    global _operation_session_active, _main_session_integrate_semantics
    _operation_session_active = True
    _main_session_integrate_semantics = bool(main_session_integrate_semantics)


def leave_operation_session() -> None:
    """Restore deterministic-loop semantics (tests and offline harnesses)."""
    global _operation_session_active
    _operation_session_active = False


def set_main_session_integrate_semantics(value: bool) -> None:
    """Turn the legacy all-behaviour kill switch off/on without leaving the session."""
    global _main_session_integrate_semantics
    _main_session_integrate_semantics = bool(value)


def in_operation_session() -> bool:
    """Whether a Laya operation session is active in this process."""
    return _operation_session_active


def integrate_behavior(behavior: str) -> bool:
    """Whether the named ``main``-only behaviour follows ``integrate`` now.

    True inside an operation session with the kill switch on, unless the
    innermost scope re-enables the behaviour.  The deterministic loop and
    offline tools always see ``False``.  An unregistered name raises.
    """
    spec = _registered(behavior)
    if not (_operation_session_active and _main_session_integrate_semantics):
        return False
    selected = _SCOPED_MAIN_BEHAVIORS.get()
    return selected is None or spec.name not in selected


def uses_main_behavior(behavior: str) -> bool:
    """Whether the named behaviour runs with merged-``main`` semantics now."""
    return not integrate_behavior(behavior)


def integrate_semantics() -> bool:
    """Legacy all-behaviour check: every registered behaviour follows ``integrate`` now.

    Builder branches use :func:`integrate_behavior` so each names what it gates.
    """
    return (_operation_session_active and _main_session_integrate_semantics
            and not _SCOPED_MAIN_BEHAVIORS.get())
