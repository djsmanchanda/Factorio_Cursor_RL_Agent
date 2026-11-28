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
(``docs/rl/laya_variants/README.md``).  The ``main_*`` fields re-enable
merged-``main`` builder behaviours inside the session
(``orchestrator/session_semantics.py``); the session scopes that selection
alongside this config.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from orchestrator import session_semantics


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
    quad_mall_packing: bool = False
    reconcile_superseded_pipe_claim: bool = False
    loan_input_recovery: bool = False
    conversion_input_resume: bool = False
    stage_delivery_yield: bool = False
    # Clean operation boundary: the steel-capacity, promotion and fast-belt gates refuse with a
    # typed ``needs_extend`` instead of building the extraction stage in place of the request.
    no_hidden_extend_substitution: bool = False
    # Clean operation boundary: a missing chemical-ladder rung is a typed ``chemical_rung_required``
    # deferral Laya can choose to produce, not a hidden predecessor loan or ``ensure_produced`` recursion.
    expose_chemical_ladder_rungs: bool = False
    # AC-phase gate levers: each keys one gate that waits for advanced-circuit production to a
    # measured fact.  A measured generation shortfall admits power construction before AC.
    power_shortfall_unlocks_power_district: bool = False
    # Requested steel above the compact seed's capacity admits district promotion before AC. The
    # iron line must still have capacity for the district's draw.
    steel_demand_unlocks_promotion: bool = False
    # A full fixed 3x10 paired-mall grid grows bounded overflow rows at the same pitch (post-AC).
    expandable_mall_grid: bool = False
    # Reservation lifecycle levers.  A placed paired-mall half releases its verified-installed
    # hardware and holds only its first-craft ingredient reserve until its producer runs.
    release_placed_mall_bill: bool = False
    # Waiting reservations fund upstream producers before projects consuming their output (recipe
    # closure plus explicit produces/depends_on); any cycle keeps the scalar priority order.
    dependency_depth_reservations: bool = False
    # Oil packets pass the material precheck one by one behind an all-or-nothing opening spine;
    # a short downstream packet is skipped as a typed packet_blocked diagnostic.
    per_packet_oil_precheck: bool = False
    # C7-C9 scaling levers.  Copper and stone extraction follows iron past the fixed 96-drill phase
    # once the post-plastic factory is independent; an exhausted bounded second-collector search
    # says so (search_exhausted with its row and site-probe limits).
    unbounded_post_plastic_extraction: bool = False
    # Fast belts open on measured iron-plate throughput once electric furnaces produce, and the
    # bootstrap furnace cap grows to the plate's measured draw when stock funds that growth.
    measured_belt_furnace_gates: bool = False
    # Read by the session itself, never by the builder: registers the additive scale_oil operation
    # (more basic refineries in the opening row's reserved growth corridor, crude to match).
    scale_oil: bool = False
    # Read by the ops runner's menu, never by the builder: an extend option refused terminally with
    # its blocker unchanged is withheld unless that would leave the menu wait-only.
    hard_filter_terminal_extension_block: bool = False
    # Read by the session itself (bridge district ledger), never by the builder.
    district_clearance: bool = False
    # Merged-main builder behaviours (session_semantics.BEHAVIORS), each following integrate by
    # default: Group 2A geometry safety, Group 2A+2B full semantics, or named behaviours for
    # bisection.  The protected Nov 18 starter-chest return never flips.
    main_geometry_safety: bool = False
    main_full_semantics: bool = False
    main_behavior_overrides: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "main_behavior_overrides",
                           session_semantics.validate_main_behavior_overrides(self.main_behavior_overrides))

    def main_behaviors(self) -> frozenset[str]:
        """The merged-main behaviours this session re-enables (empty by default)."""
        return session_semantics.selected_main_behaviors(
            geometry_safety=self.main_geometry_safety, full_semantics=self.main_full_semantics,
            overrides=self.main_behavior_overrides)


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
