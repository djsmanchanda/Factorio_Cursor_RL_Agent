# Path: orchestrator/session_semantics.py | Purpose: One session-scoped switch for merged-main builder behaviours inside a Laya operation session.
"""``main_session_integrate_semantics``: inside an operation session, the
merged-``main``-only builder behaviours follow ``integrate``'s semantics.

The merged tree carries deterministic-runtime improvements the integration
branch never had (demand-sited refineries, collector bands, mall footprint
legality, future mall-grid reservations, standing network gates, released
request multipliers, storage-proven teardown, coal-district component
diagnosis, promoted-slot retirement, the plastic output packet, and a wider
bridge-hop lattice).  The parity cohort ``laya-main-parity-40-20261118``
showed them, as a set, costing the operation session all C4 progress
(steel seed never sited in 0/40 runs versus 30/40 on ``integrate``), with no
single one provably dominant from the frozen evidence.  This module is the one
seam that restores ``integrate``'s semantics for every one of those behaviours
while a Laya operation session is active, so the session's options, batches
and construction match the behaviour the decision layer was trained against.

The deterministic ``run()`` loop never enters an operation session and keeps
the merged-``main`` behaviours unchanged.  The setting is deliberately a
module-level session flag: the deep planner and builder helpers it guides
(``plan_local_extraction``, mall builders, coverage search) do not carry a
bridge, and the runner is one process per world.
"""

from __future__ import annotations

_operation_session_active = False
_main_session_integrate_semantics = True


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
    """Turn the in-session integrate semantics off/on without leaving the session."""
    global _main_session_integrate_semantics
    _main_session_integrate_semantics = bool(value)


def in_operation_session() -> bool:
    """Whether a Laya operation session is active in this process."""
    return _operation_session_active


def integrate_semantics() -> bool:
    """Whether a merged-``main``-only behaviour should follow ``integrate`` now.

    True only inside an operation session with the setting on (the default).
    The deterministic loop and offline tools always see ``False``.
    """
    return _operation_session_active and _main_session_integrate_semantics
