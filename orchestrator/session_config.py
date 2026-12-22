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

import math
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, fields

from orchestrator import session_semantics

MIN_GAME_SPEED = 0.25
MAX_GAME_SPEED = 64.0


def clamp_game_speed(speed: float) -> float:
    """Validate and clamp a Factorio game-speed multiplier to [0.25, 64.0]."""
    if isinstance(speed, bool) or not isinstance(speed, (int, float)):
        raise TypeError(f"expected numeric game_speed, got {type(speed).__name__}")
    value = float(speed)
    if not math.isfinite(value):
        raise ValueError(f"game_speed must be finite, got {speed!r}")
    return max(MIN_GAME_SPEED, min(MAX_GAME_SPEED, value))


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
    power_bridge_receipts: bool = False
    power_bridge_projection: bool = False
    power_bridge_finish: bool = False
    batch_intermediate_demand: bool = False
    chemical_source_power: bool = False
    science_fluid_trunk: bool = False
    science_route_focus: bool = False
    science_repair_budget: bool = False
    science_belt_budget: bool = False
    mall_outlet_clearance: bool = False
    mall_donor_gate: bool = False
    mall_cap_ownership: bool = False
    mall_displaced_input: bool = False
    funded_compact_seed: bool = False
    steel_seed_priority: bool = False
    steel_seed_direct_mining: bool = False
    dedicated_mall_batch: bool = False
    lab_site_recovery: bool = False
    independent_steel_seed: bool = False
    upstream_mall_preview: bool = False
    # Wave 2 progression levers (2026-12-17): shared trunk rows count at their science draw; a
    # power-bridge shortage names the whole tail; one ladder PPC slot for a steel/plastic/boiler
    # hardware cell; a stocked direct-ingredient cell may be lent.
    trunk_science_draw: bool = False
    power_bridge_tail_restock: bool = False
    ppc_ladder_reserve: bool = False
    stocked_ingredient_loan: bool = False
    steam_kit_finite_batch: bool = False
    prestaged_roboport_footprint: bool = False
    belt_upgrade_on_saturation: bool = False
    protect_uncommissioned_mall: bool = False
    require_provider_logistic_before_retire: bool = False
    lab_relocate_only: bool = False
    # Wave 4 levers (2026-12-17): roboport siting keeps a hookup ring outside district claims; pipe
    # conversion borrows only donors its quota guard converts; a loan step on an exhausted raw input
    # returns its donor, and a fresh borrow refuses while a raw input is absent from the network.
    roboport_hookup_siting: bool = False
    roboport_area_planning: bool = False
    science_packet_forecast: bool = False
    quota_aware_loan_borrow: bool = False
    exhausted_loan_restore: bool = False
    pole_self_borrow_fallback: bool = False
    propagated_science_demand: bool = False
    exclude_steel_seed_drills: bool = False
    shared_requester_loan_delivery: bool = False
    steel_trunk_tail_feed: bool = False
    transitive_stocked_loan: bool = False
    trunk_head_underground_bypass: bool = False
    exclude_science_feedstock_chemical: bool = False
    # An owned plate-trunk outlet whose approach tile carries a foreign entity tunnels under it;
    # the consumer route starts after the tunnel exit (Wave 6).
    trunk_outlet_source_interface: bool = False
    # Wave 6 package 2. A steel-plate science smelter whose every site lies on ore may take its
    # terminal pole on ore after every ore-safe layout fails. A cached AC producer held at zero
    # crafts by its own stock gate opens that gate one unit above network stock. A second
    # collector link may cross the owned mine's own unbuilt growth band. A steel trunk port is
    # booked only when the trunk surplus covers the district draw. A pending ghost whose owner
    # stock sits outside its construction network publishes that stock or returns the bill.
    science_steel_power_fallback: bool = False
    verify_managed_ac_live: bool = False
    second_collector_own_corridor: bool = False
    steel_trunk_surplus_rate: bool = False
    # Other iron trunk admissions skip the steel port's draw while no steel district is recorded;
    # steel reuse then re-admits its full booking first.
    steel_port_uncommitted_release: bool = False
    science_smelter_draw: bool = False
    science_smelter_extension: bool = False
    # Science smelter bank lever; its behavior lands separately. Default off.
    science_smelter_bank: bool = False
    # Limit storage at the owned plate provider once an installed trunk can feed consumers.
    foundation_provider_buffer: bool = False
    network_aware_construction_funding: bool = False
    # An active standing-cell project whose hardware kit is unfundable seeds a bounded finite batch
    # from spendable inputs on an existing half; with every half lent, one zero-progress loan whose
    # step input is absent from the network yields (duplicate steps first).
    science_construction_funding: bool = False
    # A new POST-AC finite loan that resolves directly to a single-step retarget requires spendable
    # (transferable, unreserved, non-ghost-owed) inputs for its remaining crafts before borrowing a
    # mall half, surfacing missing inputs via MaterialShortage instead of stalling at zero crafts.
    post_ac_spendable_inputs: bool = False
    # Wave 7. Loan borrow/promotion plans clear stale same-side ``mall:*:<side>`` request sections
    # left on a shared requester, and delivery treats an opposite-side bootstrap loan tag as the
    # paired sibling. A compact steel seed whose drill is exhausted or whose steel furnace made no
    # craft over a starvation window gets a stocked requester feed into that furnace. A steel seed
    # furnace that has crafted credits the steel-plate ladder rung. A finite rationed batch blocked
    # by an unstarted chemical rung runs at the target its stocked rung ingredients cover.
    prune_stale_same_side_loan_sections: bool = False
    steel_seed_starvation_refeed: bool = False
    # Starvation refeed only commissions a requester inside a logistic network; a paid uncovered feed
    # is kept and gets logistic coverage, and delivery must exceed the furnace's buffered iron.
    steel_seed_refeed_logistic_coverage: bool = False
    steel_seed_capability_credit: bool = False
    partial_stocked_ladder_batch: bool = False
    # A bounded finite mall batch whose missing chemical rung is strictly transitive may proceed
    # when the complete direct bill for all remaining crafts is provably spendable.
    funded_direct_ladder_batch: bool = False
    # Wave 8. Power bridges route around every saved plate-trunk spine and branch apron, and a trunk
    # placement occupied only by own electric poles relocates them through the shared pole-obstruction
    # path. Dedicated-science routes avoid live drill and foreign inserter drop tiles, and mine
    # collectors never adopt or drop onto science-owned belt tiles. Refinery growth may cut over to a
    # covered provider when its previous outlet sits outside every logistic network.
    trunk_head_pole_clear_or_reserve: bool = False
    science_avoid_drill_drop_tiles: bool = False
    refinery_cutover_and_provider_guard: bool = False
    # A power-bridge detour above twice the straight pole count runs a bounded free-tile
    # search and adopts a legal chain only when it uses fewer poles.
    costly_bridge_route_search: bool = False
    stalled_loan_recovery: bool = False
    quad_request_continuity: bool = False
    pipe_tail_recovery: bool = False
    smelter_belt_extension: bool = False
    central_storage: bool = False
    roboport_transfer: bool = False
    refinery_growth_corridor: bool = False
    released_mall_first: bool = False
    steel_refeed_buffer: bool = False
    balanced_plate_outlet: bool = False
    compact_science_rows: bool = False
    science_mall_overflow: bool = False
    # One treatment over the compact layout: every machine that gets built should join a chain that
    # reaches a lab. Square coverage checks, blocked bridge hops, lab siting and steady generation.
    # The 2026-12-22 science reviews hold the evidence.
    science_commissioning: bool = False
    # A pack works on its other inputs while one of them only waits, and an installed feed outlet
    # may cross land another row has reserved for growth but not built on.
    pack_input_progress: bool = False
    # A craft refused for raw stone sends robots to mine nearby map rocks.
    raw_stone_from_rocks: bool = False
    # An iron outlet for steel goes where a furnace fits, and keeps that land until the furnace is placed.
    steel_outlet_room: bool = False
    science_flow_trace: bool = False
    provider_cap_before_power: bool = False
    # Requested steel above the compact seed's capacity admits district promotion before AC. The
    # iron line must still have capacity for the district's draw.
    steel_demand_unlocks_promotion: bool = False
    # A full fixed 3x10 paired-mall grid grows bounded overflow rows at the same pitch (post-AC).
    expandable_mall_grid: bool = False
    # Reservation lifecycle levers.  A placed paired-mall half releases its verified-installed
    # hardware and holds only its first-craft ingredient reserve until its producer runs.
    release_placed_mall_bill: bool = False
    paid_mall_hardware: bool = False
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
    pole_preserving_iron_growth: bool = False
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
    fast_execution: bool = field(default=False, kw_only=True)
    game_speed: float = field(default=1.0, kw_only=True)

    def __post_init__(self) -> None:
        if not isinstance(self.fast_execution, bool):
            raise TypeError("fast_execution must be a bool")
        object.__setattr__(self, "game_speed", clamp_game_speed(self.game_speed))
        object.__setattr__(self, "main_behavior_overrides",
                           session_semantics.validate_main_behavior_overrides(self.main_behavior_overrides))

    def main_behaviors(self) -> frozenset[str]:
        """The merged-main behaviours this session re-enables (empty by default)."""
        return session_semantics.selected_main_behaviors(
            geometry_safety=self.main_geometry_safety, full_semantics=self.main_full_semantics,
            overrides=self.main_behavior_overrides)


_ACTIVE: ContextVar[OperationSessionConfig | None] = ContextVar("operation_session_config", default=None)


_ACTIVE_BRIDGE: ContextVar[object | None] = ContextVar(
    "orchestrator.session_config._ACTIVE_BRIDGE", default=None,
)


def active_session_config() -> OperationSessionConfig | None:
    """The config of the innermost open session scope, or None outside any session."""
    return _ACTIVE.get()


def active_session_bridge() -> object | None:
    """The bridge of the innermost open session scope, or None outside any session."""
    return _ACTIVE_BRIDGE.get()


def is_fast_execution() -> bool:
    """Whether the active session scope enables non-blocking fast execution."""
    config = _ACTIVE.get()
    return bool(config is not None and config.fast_execution)


def effective_game_speed() -> float:
    """Clamped Factorio game speed from the active session scope, defaulting to 1.0."""
    config = _ACTIVE.get()
    return config.game_speed if config is not None else 1.0


def scaled_wait_seconds(
    base_seconds: float,
    *,
    fast_seconds: float | None = None,
    min_seconds: float = 0.0,
) -> float:
    """Scale a wall-clock timeout or settle window by active fast/speed controls."""
    config = _ACTIVE.get()
    if config is None:
        return base_seconds
    if config.fast_execution and fast_seconds is not None:
        return max(min_seconds, fast_seconds)
    if config.game_speed > 1.0:
        return max(min_seconds, base_seconds / config.game_speed)
    return base_seconds


def scaled_poll_seconds(
    base_seconds: float,
    *,
    min_seconds: float = 0.01,
    fast_max_seconds: float = 0.05,
) -> float:
    """Scale a polling interval by active fast/speed controls without busy-spinning."""
    config = _ACTIVE.get()
    if config is None:
        return base_seconds
    if config.fast_execution:
        return max(min_seconds, min(fast_max_seconds, base_seconds / max(config.game_speed, 16.0)))
    if config.game_speed > 1.0:
        return max(min_seconds, base_seconds / config.game_speed)
    return base_seconds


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


@contextmanager
def use_session_bridge(bridge: object | None) -> Iterator[object | None]:
    """Scope ``bridge`` for the enclosed calls; the previous bridge returns even when they raise."""
    token = _ACTIVE_BRIDGE.set(bridge)
    try:
        yield bridge
    finally:
        _ACTIVE_BRIDGE.reset(token)
