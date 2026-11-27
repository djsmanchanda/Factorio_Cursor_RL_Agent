# Path: orchestrator/session_config.py | Purpose: Immutable, context-scoped operation-session levers that the deterministic runtime reads instead of module globals.

"""Operation-session levers as one frozen value in a context variable.

``DeterministicSession`` builds an :class:`OperationSessionConfig` from its
``*_enabled`` settings (the ops runner copies them from ``Settings.ops_*``) and
runs every operation and observation inside :func:`use_session_config`.  The
builder reads each lever through ``autonomous_builder._session_lever``: the
active config when a session scope is open, otherwise the module attribute, so
the deterministic ``run()`` loop and direct unit tests keep their defaults and
monkeypatches.  Nothing here writes builder globals.

Every field defaults off: adoption needs a matched cohort
(``docs/rl/laya_variants/README.md``).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class OperationSessionConfig:
    """Default-off deterministic levers for one operation session (``Settings.ops_<field>``)."""

    ac_loan_unlocks_slots: bool = False
    oil_kit_caps: bool = False
    kit_loan_promotion: bool = False
    ac_consumer_batch: bool = False
    engine_batch: bool = False
    ladder_placed_rungs: bool = False
    ac_kit_promotion: bool = False
    fast_loan_poll: bool = False
    post_ac_finite_batch: bool = False
    loan_input_recovery: bool = False
    # Clean operation boundary: the steel-capacity, promotion and fast-belt gates refuse with a
    # typed ``needs_extend`` instead of building the extraction stage in place of the request.
    no_hidden_extend_substitution: bool = False
    # Clean operation boundary: a missing chemical-ladder rung is a typed ``chemical_rung_required``
    # deferral Laya can choose to produce, not a hidden predecessor loan or ``ensure_produced`` recursion.
    expose_chemical_ladder_rungs: bool = False
    # Read by the session itself (bridge district ledger), never by the builder.
    district_clearance: bool = False


_ACTIVE: ContextVar[OperationSessionConfig | None] = ContextVar("operation_session_config", default=None)


def active_session_config() -> OperationSessionConfig | None:
    """The config of the innermost open session scope, or None outside any session."""
    return _ACTIVE.get()


@contextmanager
def use_session_config(config: OperationSessionConfig) -> Iterator[OperationSessionConfig]:
    """Scope ``config`` for the enclosed calls; the previous scope returns even when they raise."""
    if not isinstance(config, OperationSessionConfig):
        raise TypeError(f"expected OperationSessionConfig, got {type(config).__name__}")
    token = _ACTIVE.set(config)
    try:
        yield config
    finally:
        _ACTIVE.reset(token)
