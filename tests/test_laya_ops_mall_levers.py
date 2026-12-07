# Path: tests/test_laya_ops_mall_levers.py | Purpose: Default-off deterministic levers wired from Laya settings -- the C6 slot-cap latch and the oil-ladder kit caps.
import dataclasses
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import mall_bootstrap as bootstrap
from orchestrator.construction_stock import MallReserve
from orchestrator.session_config import use_session_config
from training.laya_clean_runner import Settings
from training.laya_variants import VariantError, apply, load_variant

VARIANTS = Path("docs/rl/laya_variants")


@pytest.fixture
def pre_ac_dry_mall(monkeypatch):
    """A dry pre-advanced-circuit world: nothing started, no independent mall."""
    monkeypatch.setattr(ab, "_production_started", lambda *_a: False)
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a: False)
    monkeypatch.setattr(ab, "_dense_bootstrap_mall_enabled", lambda *_a: False)


def _ac_loan(target_count: int = 5) -> bootstrap.MallBootstrapLoan:
    return bootstrap.MallBootstrapLoan(
        original_recipe="copper-cable", target_item="advanced-circuit",
        target_count=target_count, side="right",
        requester_position=(39.5, 38.5), current_recipe="advanced-circuit",
    )


# --- Lever A: a completed AC bootstrap loan lifts the slot cap ---------------


def test_delivered_ac_seed_lifts_the_slot_cap_only_with_the_lever(
    monkeypatch, pre_ac_dry_mall,
):
    # Default (lever off): the G1 deadlock stands, cap stays at 8.
    assert ab._bootstrap_mall_slot_limit(object(), "nauvis", "player") == 8

    ab._AC_LOAN_UNLOCKS_MALL_SLOTS = True
    # Armed but not delivered yet: still capped.
    assert ab._bootstrap_mall_slot_limit(object(), "nauvis", "player") == 8

    ab._bootstrap_loan_step_decision(
        _ac_loan(), {"advanced-circuit": 5}, {"advanced-circuit": 5}, None,
    )
    assert ab._AC_BOOTSTRAP_SEED_DELIVERED is True
    # Delivered: the lever lifts the cap for the rest of the run.
    assert ab._bootstrap_mall_slot_limit(object(), "nauvis", "player") is None


def test_delivered_ac_seed_latch_stays_inert_without_the_lever(
    monkeypatch, pre_ac_dry_mall,
):
    ab._bootstrap_loan_step_decision(
        _ac_loan(), {"advanced-circuit": 5}, {"advanced-circuit": 5}, None,
    )
    assert ab._AC_BOOTSTRAP_SEED_DELIVERED is True
    # Default behaviour is unchanged: only the lever may consult the latch.
    assert ab._bootstrap_mall_slot_limit(object(), "nauvis", "player") == 8


def test_active_fulfilled_ac_loan_counts_before_its_release_pass(
    monkeypatch, pre_ac_dry_mall,
):
    ab._AC_LOAN_UNLOCKS_MALL_SLOTS = True
    client = SimpleNamespace(command=lambda *_a: "")
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *_a: (_ac_loan(5),))

    monkeypatch.setattr(
        ab, "_transferable_or_available_stock",
        lambda *_a: {"advanced-circuit": 5},
    )
    assert ab._bootstrap_mall_slot_limit(client, "nauvis", "player") is None

    # Four delivered of a five-AC bill is not a completed loan.
    monkeypatch.setattr(
        ab, "_transferable_or_available_stock",
        lambda *_a: {"advanced-circuit": 4},
    )
    assert ab._bootstrap_mall_slot_limit(client, "nauvis", "player") == 8


def test_ac_seed_delivery_announces_once_the_lever_is_armed(
    monkeypatch, pre_ac_dry_mall,
):
    ab._AC_LOAN_UNLOCKS_MALL_SLOTS = True
    client = SimpleNamespace(command=lambda *_a: "")
    monkeypatch.setattr(
        ab, "_bootstrap_loan_stock",
        lambda *_a: ({"advanced-circuit": 5}, {"advanced-circuit": 5}),
    )
    monkeypatch.setattr(
        ab.live_base, "transferable_items",
        lambda *_a: {"advanced-circuit": 5},
    )
    monkeypatch.setattr(ab, "_restore_bootstrap_loan", lambda *a, **_k: None)
    messages: list[str] = []

    result = ab._submit_bootstrap_loan(
        client, SimpleNamespace(), "nauvis", "player", _ac_loan(),
        messages.append,
    )

    assert any("AC BOOTSTRAP SEED DELIVERED" in m for m in messages)
    assert result is not None  # the loan executor completed its pass


# --- Lever B: bill-sized standing caps for the oil-ladder kit -----------------


@pytest.fixture
def post_starter_bootstrap_mall(monkeypatch):
    """Metal starters are gone but advanced circuits have not released the mall."""
    monkeypatch.setattr(ab, "_metal_starter_transition_complete", lambda *_a: True)
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a: False)


def test_oil_kit_caps_are_absent_by_default(monkeypatch, post_starter_bootstrap_mall):
    assert ab._OIL_KIT_MALL_CAPS_ENABLED is False
    for item in ("pipe", "medium-electric-pole", "oil-refinery", "pumpjack"):
        assert ab._startup_mall_item_cap(
            object(), "nauvis", "player", item,
        ) is None

    # The dry fallback stack size is 50, so a 167-pipe pipeline bill rounds to
    # four stacks (200): today's need-plus-margin reserve, unchanged.
    reserve = ab.mall_reserve_for(object(), "nauvis", "player", "pipe", 167)
    assert reserve == MallReserve(200, 200, 4)


def test_armed_oil_kit_caps_pin_bill_sized_standings(monkeypatch, post_starter_bootstrap_mall):
    ab._OIL_KIT_MALL_CAPS_ENABLED = True
    caps = ab._OIL_KIT_MALL_ITEM_CAPS

    assert ab._startup_mall_item_cap(object(), "nauvis", "player", "pipe") == caps["pipe"]
    assert ab._startup_mall_item_cap(
        object(), "nauvis", "player", "medium-electric-pole",
    ) == caps["medium-electric-pole"]

    # One loan pass covers the whole ladder: the standing reserve and the
    # batch spare ceiling both carry the full bill, not 167-plus-margin.
    reserve = ab.mall_reserve_for(object(), "nauvis", "player", "pipe", 167)
    assert reserve == MallReserve(caps["pipe"], caps["pipe"], None)
    assert ab._rationed_mall_spare_target(
        object(), "nauvis", "player", "pipe", 167,
    ) == caps["pipe"]
    assert ab._rationed_mall_spare_target(
        object(), "nauvis", "player", "medium-electric-pole", 12,
    ) == caps["medium-electric-pole"]

    # Machines keep their exact deployment bill as the ceiling.
    machine_reserve = ab.mall_reserve_for(
        object(), "nauvis", "player", "oil-refinery", 4,
    )
    assert machine_reserve == MallReserve(caps["oil-refinery"], caps["oil-refinery"], None)

    # Advanced circuits release the caps with the bootstrap mall.
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a: True)
    assert ab._startup_mall_item_cap(object(), "nauvis", "player", "pipe") is None


def test_oil_kit_refinery_cap_matches_the_planned_refinery_count():
    from orchestrator import stage_chemical
    assert ab._OIL_KIT_MALL_ITEM_CAPS["oil-refinery"] == (
        stage_chemical.OPENING_REFINERY_COUNT
    )


def test_oil_kit_cap_announce_emits_once_and_only_when_active(
    monkeypatch, post_starter_bootstrap_mall,
):
    ab._OIL_KIT_MALL_CAPS_ENABLED = True
    messages: list[str] = []
    client = object()

    ab._emit_oil_kit_cap_if_armed(client, "nauvis", "player", "pipe", messages.append)
    ab._emit_oil_kit_cap_if_armed(client, "nauvis", "player", "pipe", messages.append)
    assert len(messages) == 1
    assert "OIL KIT MALL CAP (ops_oil_kit_caps)" in messages[0]
    assert "pipe" in messages[0] and "289" in messages[0]

    # A non-kit item never announces even with the lever armed.
    ab._emit_oil_kit_cap_if_armed(
        client, "nauvis", "player", "electronic-circuit", messages.append,
    )
    assert len(messages) == 1

    # Disarmed (the default) or released by the independent mall: silent.
    ab._OIL_KIT_MALL_CAPS_ENABLED = False
    ab._emit_oil_kit_cap_if_armed(
        SimpleNamespace(), "other", "force", "pipe", messages.append,
    )
    assert len(messages) == 1
    ab._OIL_KIT_MALL_CAPS_ENABLED = True
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a: True)
    ab._emit_oil_kit_cap_if_armed(
        SimpleNamespace(), "other", "force", "pipe", messages.append,
    )
    assert len(messages) == 1


# --- Settings, variants and runner wiring -------------------------------------


def test_levers_default_off_and_variants_isolate_one_factor_each():
    assert Settings().ops_ac_loan_unlocks_slots is False
    assert Settings().ops_oil_kit_caps is False
    assert Settings().ops_kit_loan_promotion is False
    assert Settings().ops_plate_capacity_gate is False

    ac = apply(load_variant(VARIANTS / "ops-ac-loan-unlocks-slots.json"))[0]
    assert ac.ops_ac_loan_unlocks_slots is True and ac.ops_oil_kit_caps is False

    kit = apply(load_variant(VARIANTS / "ops-oil-kit-caps.json"))[0]
    assert kit.ops_oil_kit_caps is True and kit.ops_ac_loan_unlocks_slots is False

    promo = apply(load_variant(VARIANTS / "ops-kit-loan-promotion.json"))[0]
    assert promo.ops_kit_loan_promotion is True
    assert promo.ops_ac_loan_unlocks_slots is False and promo.ops_oil_kit_caps is False

    plate = apply(load_variant(VARIANTS / "archive" / "ops-plate-capacity-gate.json"))[0]
    assert plate.ops_plate_capacity_gate is True
    assert plate.ops_ac_loan_unlocks_slots is False and plate.ops_oil_kit_caps is False
    assert plate.ops_kit_loan_promotion is False


def test_variant_files_must_keep_the_new_levers_boolean(tmp_path):
    for field in ("ops_ac_loan_unlocks_slots", "ops_oil_kit_caps",
                  "ops_kit_loan_promotion", "ops_plate_capacity_gate"):
        bad = tmp_path / "bad.json"
        bad.write_text(
            '{"version":"1.0.0","variant_id":"bad","settings":'
            f'{{"{field}":"false"}}}}'
        )
        with pytest.raises(VariantError, match="boolean"):
            load_variant(bad)


class _LeverWorld:
    root = None
    extra_recipes = ()

    def __init__(self, tick=1000):
        self.tick = tick

    def query(self):
        return {"tick": self.tick, "production": {}, "consumption": {},
                "machines": [], "networks": {}, "ports": [], "resources": [],
                "recipes": {}}

    def advance(self, ticks):
        self.tick += ticks


class _LeverSession:
    def run(self, operation, **params):
        return {"ok": True, "operation": operation, "params": params}

    def close(self):
        pass


def _run_with_settings(tmp_path, settings, emit, session):
    from training.laya_guided_policy import GuidedPolicy
    from training.laya_ops_runner import run

    return run(
        _LeverWorld(), GuidedPolicy(3), session=session,
        journal=tmp_path / "levers.jsonl", decisions=1, measure_ticks=600,
        seed=3, run_id="lever-wiring-run", settings=settings, emit=emit,
    )


def test_ops_runner_arms_only_the_requested_levers(tmp_path):
    control = VARIANTS / "ops-ladder-post-ac-finite-batch.json"
    treatment = VARIANTS / "ops-ladder-post-ac-finite-batch-quad-mall-packing.json"
    for source, enabled in ((control, False), (treatment, True)):
        messages = []
        session = _LeverSession()
        _run_with_settings(tmp_path, apply(load_variant(source))[0], messages.append, session)
        assert session.quad_mall_packing_enabled is enabled
        assert any("ops_quad_mall_packing" in message for message in messages) is enabled
    session = _LeverSession()
    summary = _run_with_settings(
        tmp_path, Settings(max_game_ticks=540000, max_wall_seconds=6000),
        lambda _line: None, session,
    )
    assert summary["decisions"] == 1
    assert session.ac_loan_unlocks_slots_enabled is False
    assert session.oil_kit_caps_enabled is False
    assert session.kit_loan_promotion_enabled is False
    assert session.district_clearance_enabled is False
    assert session.loan_input_recovery_enabled is False
    assert session.no_hidden_extend_substitution_enabled is False
    assert session.expose_chemical_ladder_rungs_enabled is False
    assert (session.power_shortfall_unlocks_power_district_enabled, session.steel_demand_unlocks_promotion_enabled,
            session.expandable_mall_grid_enabled) == (False, False, False)
    assert (session.release_placed_mall_bill_enabled, session.dependency_depth_reservations_enabled,
            session.per_packet_oil_precheck_enabled) == (False, False, False)
    scaling_fields = ("scale_oil", "unbounded_post_plastic_extraction", "measured_belt_furnace_gates",
                      "hard_filter_terminal_extension_block")
    assert all(not getattr(session, f"{field}_enabled") for field in scaling_fields)
    assert (session.main_geometry_safety_enabled, session.main_full_semantics_enabled,
            session.main_behavior_overrides_enabled) == (False, False, ())

    armed = _LeverSession()
    messages: list[str] = []
    _run_with_settings(
        tmp_path,
        Settings(max_game_ticks=540000, max_wall_seconds=6000,
                 ops_ac_loan_unlocks_slots=True),
        messages.append, armed,
    )
    assert armed.ac_loan_unlocks_slots_enabled is True
    assert armed.oil_kit_caps_enabled is False  # lever B stays default-off
    assert armed.kit_loan_promotion_enabled is False  # lever C stays default-off
    assert any(
        "LEVER: deterministic runtime levers armed: ops_ac_loan_unlocks_slots"
        in line for line in messages
    )

    kit_promo = _LeverSession()
    kit_messages: list[str] = []
    _run_with_settings(
        tmp_path,
        Settings(max_game_ticks=540000, max_wall_seconds=6000,
                 ops_kit_loan_promotion=True),
        kit_messages.append, kit_promo,
    )
    assert kit_promo.kit_loan_promotion_enabled is True
    assert kit_promo.ac_loan_unlocks_slots_enabled is False
    assert any(
        "LEVER: deterministic runtime levers armed: ops_kit_loan_promotion"
        in line for line in kit_messages
    )

    plate_gate = _LeverSession()
    plate_messages: list[str] = []
    _run_with_settings(
        tmp_path,
        Settings(max_game_ticks=540000, max_wall_seconds=6000,
                 ops_plate_capacity_gate=True),
        plate_messages.append, plate_gate,
    )
    # The menu lever arms without touching the deterministic runtime levers.
    assert plate_gate.ac_loan_unlocks_slots_enabled is False
    assert plate_gate.oil_kit_caps_enabled is False
    assert plate_gate.kit_loan_promotion_enabled is False
    assert any(
        "LEVER: ops_plate_capacity_gate armed" in line for line in plate_messages
    )
    assert not any(
        "LEVER: deterministic runtime levers armed" in line for line in plate_messages
    )

    boundary = _LeverSession()
    boundary_messages: list[str] = []
    _run_with_settings(
        tmp_path,
        Settings(max_game_ticks=540000, max_wall_seconds=6000,
                 ops_no_hidden_extend_substitution=True, ops_expose_chemical_ladder_rungs=True,
                 ops_shared_science_feedstocks=True),
        boundary_messages.append, boundary,
    )
    assert plate_gate.shared_science_feedstocks_enabled is False
    assert boundary.shared_science_feedstocks_enabled is True
    assert boundary.no_hidden_extend_substitution_enabled is True
    assert boundary.expose_chemical_ladder_rungs_enabled is True
    assert boundary.ac_loan_unlocks_slots_enabled is False
    assert any(
        "levers armed: ops_shared_science_feedstocks, ops_no_hidden_extend_substitution, "
        "ops_expose_chemical_ladder_rungs" in line
        for line in boundary_messages
    )

    semantics = _LeverSession()
    semantics_messages: list[str] = []
    _run_with_settings(
        tmp_path,
        Settings(max_game_ticks=540000, max_wall_seconds=6000, ops_main_full_semantics=True,
                 main_behavior_overrides="bridge_hop_lattice"),
        semantics_messages.append, semantics,
    )
    assert (semantics.main_geometry_safety_enabled, semantics.main_full_semantics_enabled,
            semantics.main_behavior_overrides_enabled) == (False, True, ("bridge_hop_lattice",))
    assert any(
        "levers armed: ops_main_full_semantics, main_behavior_overrides=bridge_hop_lattice" in line
        for line in semantics_messages
    )

    gates = _LeverSession()
    gate_messages: list[str] = []
    _run_with_settings(
        tmp_path,
        Settings(max_game_ticks=540000, max_wall_seconds=6000, ops_power_shortfall_unlocks_power_district=True,
                 ops_steel_demand_unlocks_promotion=True, ops_expandable_mall_grid=True),
        gate_messages.append, gates,
    )
    assert (gates.power_shortfall_unlocks_power_district_enabled, gates.steel_demand_unlocks_promotion_enabled,
            gates.expandable_mall_grid_enabled, gates.no_hidden_extend_substitution_enabled) == (True, True, True, False)
    assert any(
        "levers armed: ops_power_shortfall_unlocks_power_district, ops_steel_demand_unlocks_promotion, "
        "ops_expandable_mall_grid" in line for line in gate_messages
    )

    reservations = _LeverSession()
    reservation_messages: list[str] = []
    _run_with_settings(
        tmp_path,
        Settings(max_game_ticks=540000, max_wall_seconds=6000, ops_release_placed_mall_bill=True,
                 ops_dependency_depth_reservations=True, ops_per_packet_oil_precheck=True),
        reservation_messages.append, reservations,
    )
    assert (reservations.release_placed_mall_bill_enabled, reservations.dependency_depth_reservations_enabled,
            reservations.per_packet_oil_precheck_enabled, reservations.expandable_mall_grid_enabled) == (
        True, True, True, False)
    assert any(
        "levers armed: ops_release_placed_mall_bill, ops_dependency_depth_reservations, "
        "ops_per_packet_oil_precheck" in line for line in reservation_messages
    )

    for field in scaling_fields:
        scaling = _LeverSession()
        messages = []
        _run_with_settings(
            tmp_path, Settings(max_game_ticks=540000, max_wall_seconds=6000, **{f"ops_{field}": True}),
            messages.append, scaling,
        )
        assert [name for name in scaling_fields if getattr(scaling, f"{name}_enabled")] == [field]
        assert any(line.endswith(f"levers armed: ops_{field}") for line in messages)


def test_session_scopes_armed_levers_into_the_deterministic_runtime():
    from orchestrator.operation_session import DeterministicSession

    # No live world needed: the session's frozen config is the builder's lever source in scope.
    session = DeterministicSession.__new__(DeterministicSession)
    session.ac_loan_unlocks_slots_enabled = True
    with use_session_config(session.config):
        assert ab._session_lever("ac_loan_unlocks_slots") is True
        assert ab._session_lever("oil_kit_caps") is False
        assert ab._session_lever("kit_loan_promotion") is False

    session.ac_loan_unlocks_slots_enabled = False
    session.oil_kit_caps_enabled = True
    with use_session_config(session.config):
        assert ab._session_lever("ac_loan_unlocks_slots") is False
        assert ab._session_lever("oil_kit_caps") is True

    session.oil_kit_caps_enabled = False
    session.kit_loan_promotion_enabled = True
    with use_session_config(session.config):
        assert ab._session_lever("oil_kit_caps") is False
        assert ab._session_lever("kit_loan_promotion") is True
    # The builder's module defaults are never written.
    assert ab._KIT_LOAN_PROMOTION_ENABLED is False and ab._OIL_KIT_MALL_CAPS_ENABLED is False


def test_economics_slots_report_the_lifted_cap_once_the_lever_delivers(monkeypatch):
    from orchestrator.operation_session import DeterministicSession

    session = DeterministicSession.__new__(DeterministicSession)
    session.client = object()
    session.reference_point = (0, 0)
    session.ac_loan_unlocks_slots_enabled = False
    session.oil_kit_caps_enabled = False
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", None)
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *a: False)
    monkeypatch.setattr(ab, "_production_started", lambda *a: False)
    monkeypatch.setattr(ab, "_dense_bootstrap_mall_enabled", lambda *a: False)
    monkeypatch.setattr(ab, "mall_slot_count", lambda *a: 8)
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *a: ())
    monkeypatch.setattr(ab.live_base, "machine_health", lambda *a: ({}, {}))

    slots = session.economics()["slots"]
    assert (slots["capacity"], slots["unlimited"]) == (8, False)  # default unchanged

    session.ac_loan_unlocks_slots_enabled = True
    slots = session.economics()["slots"]
    assert (slots["capacity"], slots["unlimited"]) == (8, False)  # armed, not delivered

    ab._AC_BOOTSTRAP_SEED_DELIVERED = True
    slots = session.economics()["slots"]
    # The observation mirrors the builder's admission: cap lifted, unlimited.
    assert slots["capacity"] is None and slots["unlimited"] is True
    assert slots["scope"] == "bootstrap"  # the independent mall itself is not released


# --- Lever C: a re-borrowed kit item keeps its fulfilled cell ------------------


def _kit_loan(target_count: int = 5) -> bootstrap.MallBootstrapLoan:
    return bootstrap.MallBootstrapLoan(
        original_recipe="inserter", target_item="assembling-machine-1",
        target_count=target_count, side="right",
        requester_position=(37.5, 46.5), current_recipe="assembling-machine-1",
    )


@pytest.fixture
def fulfilled_kit_loan(monkeypatch):
    """A fulfilled assembling-machine-1 loan on an inserter host with surplus."""
    ab.LINE_RECIPES["assembling-machine-1"] = {
        "machine": "assembling-machine-2",
        "ingredients": ["iron-gear-wheel", "iron-plate"],
        "amounts": [3, 3],
        "craft_time": 0.5,
        "product_amount": 1,
    }
    monkeypatch.setattr(
        ab, "_bootstrap_loan_stock",
        lambda *_a: ({"assembling-machine-1": 5}, {"assembling-machine-1": 5}),
    )
    monkeypatch.setattr(
        ab.live_base, "transferable_items",
        lambda *_a: {"assembling-machine-1": 5},
    )
    monkeypatch.setattr(ab, "_binding_loan_shields_preempt", lambda *_a, **_k: False)
    monkeypatch.setattr(
        ab.live_base, "find_line", lambda *_a: SimpleNamespace(machine_count=1),
    )
    monkeypatch.setattr(ab, "_restore_bootstrap_loan", lambda *a, **_k: None)
    submitted: list[tuple[str, dict]] = []
    monkeypatch.setattr(
        ab, "_submit",
        lambda *a, **_k: submitted.append((a[4], a[3])) or None,
    )
    return submitted


def test_fulfilled_kit_loan_restores_by_default_even_when_re_borrowed(
    monkeypatch, fulfilled_kit_loan,
):
    ab._KIT_LOAN_BORROWS["assembling-machine-1"] = 6
    restored: list[str] = []
    monkeypatch.setattr(
        ab, "_restore_bootstrap_loan",
        lambda *a, **_k: restored.append(a[4].target_item) or None,
    )
    messages: list[str] = []

    result = ab._submit_bootstrap_loan(
        SimpleNamespace(command=lambda *_a: ""), SimpleNamespace(),
        "nauvis", "player", _kit_loan(), messages.append,
    )
    # Default off: six re-borrows change nothing; the cell restores.
    assert fulfilled_kit_loan == []  # no promotion plan was submitted
    assert restored == ["assembling-machine-1"]
    assert "restored" in result and "standing" not in result


def test_kit_loan_promotion_converts_the_third_fulfilled_loan(
    monkeypatch, fulfilled_kit_loan,
):
    ab._KIT_LOAN_PROMOTION_ENABLED = True
    ab._KIT_LOAN_BORROWS["assembling-machine-1"] = 3
    messages: list[str] = []

    result = ab._submit_bootstrap_loan(
        SimpleNamespace(command=lambda *_a: ""), SimpleNamespace(),
        "nauvis", "player", _kit_loan(), messages.append,
    )
    assert any("KIT LOAN PROMOTION (ops_kit_loan_promotion)" in m for m in messages)
    assert any("assembling-machine-1 returned for loan 3 of 3" in m for m in messages)
    assert len(fulfilled_kit_loan) == 1
    plan_name, plan = fulfilled_kit_loan[0]
    assert plan_name == "promote_bootstrap_loan_assembling-machine-1"
    machine = next(
        action for action in plan["phases"][0]["actions"]
        if action["entity"] == "assembling-machine-1"
    )
    assert machine["recipe"] == "assembling-machine-1"
    assert "standing" in result


def test_kit_loan_promotion_waits_for_the_re_borrow_threshold(
    monkeypatch, fulfilled_kit_loan,
):
    ab._KIT_LOAN_PROMOTION_ENABLED = True
    ab._KIT_LOAN_BORROWS["assembling-machine-1"] = 2
    messages: list[str] = []

    result = ab._submit_bootstrap_loan(
        SimpleNamespace(command=lambda *_a: ""), SimpleNamespace(),
        "nauvis", "player", _kit_loan(), messages.append,
    )
    assert fulfilled_kit_loan == []
    assert "restored" in result


def test_kit_loan_promotion_preserves_the_host_baseline_quota(
    monkeypatch, fulfilled_kit_loan,
):
    ab._KIT_LOAN_PROMOTION_ENABLED = True
    ab._KIT_LOAN_BORROWS["assembling-machine-1"] = 4
    # The loan borrowed the mall's only electronic-circuit machine (baseline 1).
    loan = bootstrap.MallBootstrapLoan(
        original_recipe="electronic-circuit",
        target_item="assembling-machine-1", target_count=5, side="right",
        requester_position=(41.5, 39.5), current_recipe="assembling-machine-1",
    )
    monkeypatch.setattr(
        ab.live_base, "find_line", lambda *_a: SimpleNamespace(machine_count=1),
    )
    restored: list[str] = []
    monkeypatch.setattr(
        ab, "_restore_bootstrap_loan",
        lambda *a, **_k: restored.append(a[4].target_item) or None,
    )
    messages: list[str] = []

    result = ab._submit_bootstrap_loan(
        SimpleNamespace(command=lambda *_a: ""), SimpleNamespace(),
        "nauvis", "player", loan, messages.append,
    )
    assert fulfilled_kit_loan == []
    assert restored == ["assembling-machine-1"]
    assert "restored" in result


def test_kit_loan_start_counts_only_actual_borrows(monkeypatch):
    counter_seen: list[str] = []
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *_a: ())
    monkeypatch.setattr(
        ab, "_borrow_free_mall_cell",
        lambda *a, **_k: ("inserter", (33.5, 45.5), (29.0, 44.0), "right",
                          "assembling-machine-1"),
    )
    monkeypatch.setattr(
        ab, "_submit_bootstrap_loan", lambda *a, **_k: counter_seen.append("submitted") or "ok",
    )

    ab._start_bootstrap_loan(
        object(), object(), "nauvis", "player", "assembling-machine-1", 5,
        (0.0, 0.0), lambda _line: None,
    )
    ab._start_bootstrap_loan(
        object(), object(), "nauvis", "player", "assembling-machine-1", 5,
        (0.0, 0.0), lambda _line: None,
    )
    ab._start_bootstrap_loan(
        object(), object(), "nauvis", "player", "pipe", 100,
        (0.0, 0.0), lambda _line: None,
    )
    # Two real borrows for the kit item; pipe is not a kit item.
    assert ab._KIT_LOAN_BORROWS == {"assembling-machine-1": 2}

    # Servicing an existing loan never counts as a re-borrow.
    monkeypatch.setattr(
        ab, "active_bootstrap_loans", lambda *_a: (_kit_loan(),),
    )
    monkeypatch.setattr(
        ab, "_submit_bootstrap_loan",
        lambda *a, **_k: counter_seen.append("serviced") or "ok",
    )
    ab._start_bootstrap_loan(
        object(), object(), "nauvis", "player", "assembling-machine-1", 5,
        (0.0, 0.0), lambda _line: None,
    )
    assert ab._KIT_LOAN_BORROWS == {"assembling-machine-1": 2}
    assert counter_seen[-1] == "serviced"


def test_core_promotion_uses_the_shared_host_surplus_guard(
    monkeypatch, fulfilled_kit_loan,
):
    # The helper extraction must keep the core-mall promotion's guard: a
    # passive-provider-chest loan on a host with surplus promotes, on the
    # last baseline machine it restores with the quota reason.
    loan = bootstrap.MallBootstrapLoan(
        original_recipe="copper-cable", target_item="passive-provider-chest",
        target_count=5, side="right", requester_position=(39.5, 38.5),
        current_recipe="passive-provider-chest",
    )
    ab.LINE_RECIPES["passive-provider-chest"] = {
        "machine": "assembling-machine-2",
        "ingredients": ["steel-chest", "electronic-circuit"],
        "amounts": [1, 5],
        "craft_time": 0.5,
        "product_amount": 1,
    }
    monkeypatch.setattr(
        ab, "_bootstrap_loan_stock",
        lambda *_a: ({"passive-provider-chest": 5}, {"passive-provider-chest": 5}),
    )
    monkeypatch.setattr(
        ab.live_base, "transferable_items",
        lambda *_a: {"passive-provider-chest": 5},
    )
    host = {"count": 1}
    monkeypatch.setattr(
        ab.live_base, "find_line",
        lambda *_a: SimpleNamespace(machine_count=host["count"]),
    )
    monkeypatch.setattr(ab, "_copper_cable_consumers_active", lambda *_a: False)
    client = SimpleNamespace(command=lambda *_a: "")
    messages: list[str] = []
    restored: list[str] = []
    monkeypatch.setattr(
        ab, "_restore_bootstrap_loan",
        lambda *a, **_k: restored.append(_k.get("reason")) or None,
    )

    host["count"] = 1  # baseline quota 1: the last cable machine is protected
    result = ab._submit_bootstrap_loan(
        client, SimpleNamespace(), "nauvis", "player", loan, messages.append,
    )
    assert restored == [
        "passive-provider-chest fulfilled its required 5; preserving "
        "copper-cable baseline machine quota (1/1)"
    ]
    assert "restored" in result

    host["count"] = 2  # one spare cable machine: the core promotion fires
    messages.clear()
    result = ab._submit_bootstrap_loan(
        client, SimpleNamespace(), "nauvis", "player", loan, messages.append,
    )
    assert any("CORE MALL PERMANENT" in m for m in messages)
    assert "converted borrowed copper-cable producer" in result


# --- Lever D: gate new cells on measured plate capacity (G1 C4 proposal 1) ---


def _plate_board(*rows):
    """A needs board whose rows carry the measured/required/stock facts the gate reads."""
    return {"needs": [
        {"item": item, "required_per_s": required, "measured_per_s": measured, "stock": stock}
        for item, required, measured, stock in rows
    ]}


def _gate_menu():
    return {
        "options": [
            {"option_id": "op.mall_slot.copper-cable", "family": "mall_slot", "product": "copper-cable"},
            {"option_id": "op.mall_slot.transport-belt", "family": "mall_slot", "product": "transport-belt"},
            {"option_id": "op.steel", "family": "steel", "product": "steel-plate"},
            {"option_id": "op.produce.inserter", "family": "produce", "product": "inserter"},
            {"option_id": "op.extend.copper-plate", "family": "extend", "product": "copper-plate"},
            {"option_id": "wait.1800", "family": "wait", "need_id": "wait"},
        ],
        "needs": [
            {"need_id": "stock:copper-cable", "condition": "short", "options": ["op.mall_slot.copper-cable"]},
            {"need_id": "stock:transport-belt", "condition": "short", "options": ["op.mall_slot.transport-belt"]},
            {"need_id": "stock:steel-plate", "condition": "short", "options": ["op.steel"]},
            {"need_id": "item:copper-plate", "condition": "short", "options": ["op.extend.copper-plate"]},
            {"need_id": "wait", "condition": "available", "options": ["wait.1800"]},
        ],
    }


_GATE_RECIPES = {
    "copper-cable": {"ingredients": [{"name": "copper-plate"}]},
    "transport-belt": {"ingredients": [{"name": "iron-plate"}, {"name": "iron-gear-wheel"}]},
    "steel-plate": {"ingredients": [{"name": "iron-plate"}]},
}


def test_gated_plates_need_a_starving_measurement_and_bare_stock():
    from training.laya_ops_runner import gated_plates

    starving = _plate_board(("copper-plate", 3.0, 0.62, 1))
    assert gated_plates(starving) == {
        "copper-plate": {"measured_per_s": 0.62, "required_per_s": 3.0, "stock": 1}}

    # Measured above the gate share, unmeasured, stocked, or not a plate: never gated.
    assert gated_plates(_plate_board(("copper-plate", 3.0, 2.9, 1))) == {}
    assert gated_plates(_plate_board(("copper-plate", 3.0, None, 1))) == {}
    assert gated_plates(_plate_board(("copper-plate", 3.0, 0.0, 1800))) == {}
    assert gated_plates(_plate_board(("copper-plate", 0.0, 0.0, 0))) == {}
    assert gated_plates(_plate_board(("copper-ore", 3.0, 0.0, 0))) == {}
    assert gated_plates(None) == {}


def test_plate_gate_withholds_only_new_cells_that_draw_the_starved_plate():
    from training.laya_ops_runner import apply_plate_capacity_gate

    menu = _gate_menu()
    messages: list[str] = []
    out = apply_plate_capacity_gate(
        menu, _plate_board(("copper-plate", 3.0, 0.62, 1)), _GATE_RECIPES,
        enabled=True, emit=messages.append,
    )
    # Copper starves: its cable slot is withheld; the belt slot (iron), steel seed
    # (iron), the batch, the plate's own extend and waits all stay.
    assert [o["option_id"] for o in out["options"]] == [
        "op.mall_slot.transport-belt", "op.steel", "op.produce.inserter",
        "op.extend.copper-plate", "wait.1800"]
    assert out["needs"] == [
        {"need_id": "stock:transport-belt", "condition": "short", "options": ["op.mall_slot.transport-belt"]},
        {"need_id": "stock:steel-plate", "condition": "short", "options": ["op.steel"]},
        {"need_id": "item:copper-plate", "condition": "short", "options": ["op.extend.copper-plate"]},
        {"need_id": "wait", "condition": "available", "options": ["wait.1800"]},
    ]
    assert out["plate_capacity_gate"]["withheld"] == [
        {"option_id": "op.mall_slot.copper-cable", "plates": ["copper-plate"]}]
    assert len(messages) == 1
    assert "PLATE CAPACITY GATE (ops_plate_capacity_gate)" in messages[0]
    assert "copper-plate 0.62/3/s" in messages[0]
    assert "op.mall_slot.copper-cable" in messages[0]


def test_plate_gate_withholds_the_steel_seed_only_when_iron_gates():
    from training.laya_ops_runner import apply_plate_capacity_gate

    starved_iron = _plate_board(("iron-plate", 3.0, 0.1, 2))
    messages: list[str] = []
    out = apply_plate_capacity_gate(
        _gate_menu(), starved_iron, _GATE_RECIPES, enabled=True, emit=messages.append)
    # Iron starves: the belt slot and the steel seed are withheld together.
    assert {w["option_id"] for w in out["plate_capacity_gate"]["withheld"]} == {
        "op.mall_slot.transport-belt", "op.steel"}

    # Copper-only starvation leaves both available.
    out = apply_plate_capacity_gate(
        _gate_menu(), _plate_board(("copper-plate", 3.0, 0.62, 1)), _GATE_RECIPES,
        enabled=True, emit=messages.append)
    assert {w["option_id"] for w in out["plate_capacity_gate"]["withheld"]} == {
        "op.mall_slot.copper-cable"}


def test_plate_gate_gates_production_service_cells_by_their_own_chain():
    from training.laya_ops_runner import apply_plate_capacity_gate

    menu = _gate_menu()
    menu["options"].append({"option_id": "op.production_service.copper-cable", "family": "production_service",
                            "product": "copper-cable", "params": {"item": "copper-cable"}})
    menu["needs"].append({"need_id": "service:copper-cable", "condition": "available",
                          "options": ["op.production_service.copper-cable"]})
    out = apply_plate_capacity_gate(
        menu, _plate_board(("copper-plate", 3.0, 0.62, 1)), _GATE_RECIPES,
        enabled=True, emit=lambda _line: None)
    assert "op.production_service.copper-cable" not in {o["option_id"] for o in out["options"]}
    assert all("service:copper-cable" != n["need_id"] or not n["options"] for n in out["needs"])


def test_plate_gate_never_leaves_a_wait_only_menu():
    from training.laya_ops_runner import apply_plate_capacity_gate

    menu = {
        "options": [
            {"option_id": "op.mall_slot.copper-cable", "family": "mall_slot", "product": "copper-cable"},
            {"option_id": "wait.1800", "family": "wait", "need_id": "wait"},
        ],
        "needs": [{"need_id": "wait", "condition": "available", "options": ["wait.1800"]}],
    }
    messages: list[str] = []
    out = apply_plate_capacity_gate(
        menu, _plate_board(("copper-plate", 3.0, 0.62, 1)), _GATE_RECIPES,
        enabled=True, emit=messages.append)
    # Every non-wait option draws the starved plate: the gate holds, the menu is untouched.
    assert [o["option_id"] for o in out["options"]] == ["op.mall_slot.copper-cable", "wait.1800"]
    assert out["plate_capacity_gate"]["held"] is True
    assert out["plate_capacity_gate"]["withheld"] == []
    assert any("HELD" in m for m in messages)


def test_plate_gate_off_or_healthy_leaves_the_menu_unchanged():
    from training.laya_ops_runner import apply_plate_capacity_gate

    menu = _gate_menu()
    messages: list[str] = []
    # Default off: a starving board never touches the menu.
    out = apply_plate_capacity_gate(
        menu, _plate_board(("copper-plate", 3.0, 0.62, 1)), _GATE_RECIPES,
        enabled=False, emit=messages.append)
    assert out is menu and "plate_capacity_gate" not in out and not messages

    # Armed but nothing starves: unchanged, no evidence key, and the gate stays silent.
    healthy = apply_plate_capacity_gate(
        _gate_menu(), _plate_board(("copper-plate", 3.0, 2.9, 0)), _GATE_RECIPES,
        enabled=True, emit=messages.append)
    assert healthy["options"] == _gate_menu()["options"] and not messages
    assert "plate_capacity_gate" not in healthy


# --- Lever D: the AC consumer is a finite borrowed-cell batch ----------------


@pytest.fixture
def consumer_world(monkeypatch):
    """A pre-independent-mall world where productivity-module is unstocked and batching is recorded."""
    calls: list[tuple] = []
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a: False)
    monkeypatch.setattr(ab, "_metal_starter_transition_complete", lambda *_a: True)
    monkeypatch.setattr("orchestrator.mall_construction.resume_for_item", lambda *_a, **_k: None)
    monkeypatch.setattr(ab, "_ensure_chemical_ladder_predecessor", lambda *_a, **_k: None)
    monkeypatch.setattr(ab, "_transferable_or_available_stock", lambda *_a: {})
    monkeypatch.setattr(ab, "_rationed_mall_spare_target", lambda *_a: 1)

    def batch(_c, _b, _s, _f, item, target, *_a, **_k):
        calls.append((item, target))
        return True

    monkeypatch.setattr(ab, "_rationed_mall_batch", batch)

    class Stop(Exception):
        pass

    def stop(*_a, **_k):  # The permanent-cell path begins here; reaching it means no batch was made.
        raise Stop()

    monkeypatch.setattr(ab, "_effective_mall_stock_gate", stop)
    monkeypatch.setattr(ab, "_plan_line", stop)
    return SimpleNamespace(calls=calls, Stop=Stop)


def _ensure_consumer(item="productivity-module", **kwargs):
    return ab.ensure_produced(
        SimpleNamespace(command=lambda *_a: ""), object(), "nauvis", "player", item,
        (0.0, 0.0), lambda _m: None, **kwargs,
    )


def test_ac_consumer_batch_is_default_off_and_the_service_stands_a_cell(consumer_world):
    assert Settings().ops_ac_consumer_batch is False
    assert ab._AC_CONSUMER_BATCH_ENABLED is False
    assert not ab._is_pre_core_temporary_mall_item(object(), "nauvis", "player", "productivity-module")
    with pytest.raises(consumer_world.Stop):
        _ensure_consumer(upgrade_bootstrap=True, stock_target=1, minimum_machines=1,
                         allow_promotion=False, zero_provider=True, machine_cap=1)
    assert consumer_world.calls == []


def test_armed_service_makes_the_module_as_a_finite_borrowed_batch(consumer_world):
    ab._AC_CONSUMER_BATCH_ENABLED = True
    messages: list[str] = []
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as caught:
        ab.ensure_produced(
            SimpleNamespace(command=lambda *_a: ""), object(), "nauvis", "player",
            "productivity-module", (0.0, 0.0), messages.append,
            upgrade_bootstrap=True, stock_target=1, minimum_machines=1,
            allow_promotion=False, zero_provider=True, machine_cap=1,
        )
    assert caught.value.code == "temporary_mall_batch"
    assert consumer_world.calls == [("productivity-module", 1)]
    assert sum("AC CONSUMER BATCH (ops_ac_consumer_batch)" in m for m in messages) == 1


def test_armed_batch_is_announced_once_and_other_items_are_untouched(consumer_world, monkeypatch):
    ab._AC_CONSUMER_BATCH_ENABLED = True
    assert ab._is_pre_core_temporary_mall_item(object(), "nauvis", "player", "productivity-module")
    assert not ab._is_pre_core_temporary_mall_item(object(), "nauvis", "player", "speed-module")
    # A non-consumer item keeps its own path: the service is not diverted to a batch.
    with pytest.raises(consumer_world.Stop):
        _ensure_consumer("copper-cable", upgrade_bootstrap=True, stock_target=1)
    assert consumer_world.calls == []


def test_armed_batch_steps_aside_once_a_module_is_stocked_or_the_mall_is_independent(
    consumer_world, monkeypatch,
):
    ab._AC_CONSUMER_BATCH_ENABLED = True
    monkeypatch.setattr(ab, "_transferable_or_available_stock", lambda *_a: {"productivity-module": 1})
    with pytest.raises(consumer_world.Stop):
        _ensure_consumer(upgrade_bootstrap=True, stock_target=1)
    assert consumer_world.calls == []

    monkeypatch.setattr(ab, "_transferable_or_available_stock", lambda *_a: {})
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a: True)
    with pytest.raises(consumer_world.Stop):
        _ensure_consumer(upgrade_bootstrap=True, stock_target=1)
    assert consumer_world.calls == []


def test_finite_batch_observation_supports_the_module_only_when_armed(monkeypatch):
    from orchestrator import finite_mall

    session = SimpleNamespace()
    assert finite_mall.observe(session, "productivity-module", 1)["supported"] is False
    ab._AC_CONSUMER_BATCH_ENABLED = True
    monkeypatch.setattr(ab, "_rationed_batch_item", lambda item: item == "productivity-module")
    # Armed: the module passes the support gate and proceeds to live observation (which this stub
    # session cannot do), so the reason is no longer 'unsupported_item'.
    assert finite_mall.observe(session, "productivity-module", 1)["reason"] != "unsupported_item"


def test_ac_consumer_variants_isolate_the_lever_and_the_combo_adds_only_the_cap_lift():
    batch = apply(load_variant(VARIANTS / "ops-ac-consumer-batch.json"))[0]
    assert batch.ops_ac_consumer_batch is True
    assert batch.ops_ac_loan_unlocks_slots is False and batch.ops_kit_loan_promotion is False
    combo = apply(load_variant(VARIANTS / "ops-ac-consumer-batch-slots.json"))[0]
    assert combo.ops_ac_consumer_batch is True and combo.ops_ac_loan_unlocks_slots is True
    assert combo.ops_oil_kit_caps is False and combo.ops_plate_capacity_gate is False


def test_plate_gate_ac_consumer_combo_sets_exactly_its_three_levers():
    combo = apply(load_variant(VARIANTS / "archive" / "ops-plate-gate-ac-consumer-slots.json"))[0]
    assert combo.ops_plate_capacity_gate and combo.ops_ac_loan_unlocks_slots and combo.ops_ac_consumer_batch
    assert combo.ops_oil_kit_caps is False and combo.ops_kit_loan_promotion is False


def test_session_scopes_the_consumer_batch_flag_into_the_builder():
    from orchestrator.operation_session import DeterministicSession

    session = DeterministicSession.__new__(DeterministicSession)
    session.ac_consumer_batch_enabled = True
    with use_session_config(session.config):
        assert ab._rationed_batch_item("productivity-module")
    session.ac_consumer_batch_enabled = False
    with use_session_config(session.config):
        assert not ab._rationed_batch_item("productivity-module")
    assert ab._AC_CONSUMER_BATCH_ENABLED is False


def test_engine_batch_variant_routes_capability_request_through_rationed_mall(consumer_world, monkeypatch):
    # Both s94127 arms opened with a one-engine capability request at 8/8 slots.
    assert not ab._is_pre_core_temporary_mall_item(object(), "nauvis", "player", "engine-unit")
    with pytest.raises(consumer_world.Stop):
        _ensure_consumer("engine-unit", upgrade_bootstrap=False, stock_target=1)
    assert not consumer_world.calls

    from orchestrator.operation_session import DeterministicSession

    old = apply(load_variant(VARIANTS / "ops-ac-consumer-batch-slots.json"))[0]
    new = apply(load_variant(VARIANTS / "ops-engine-batch.json"))[0]
    assert not old.ops_engine_batch
    assert new == dataclasses.replace(old, ops_engine_batch=True)
    session = DeterministicSession.__new__(DeterministicSession)
    session.engine_batch_enabled = new.ops_engine_batch
    with use_session_config(session.config):
        assert not ab._rationed_batch_item("speed-module")
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as result:
            _ensure_consumer("engine-unit", upgrade_bootstrap=False, stock_target=1)
        assert result.value.code == "temporary_mall_batch"
        assert result.value.details == {"item": "engine-unit", "target": 1}
        assert consumer_world.calls == [("engine-unit", 1)]

        monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_: True)
        with pytest.raises(consumer_world.Stop):
            _ensure_consumer("engine-unit", upgrade_bootstrap=False, stock_target=1)
        assert consumer_world.calls == [("engine-unit", 1)]


def test_ladder_placed_rungs_variant_is_one_setting_and_reaches_the_runtime():
    from orchestrator.operation_session import DeterministicSession

    old = apply(load_variant(VARIANTS / "ops-ac-consumer-batch-slots.json"))[0]
    new = apply(load_variant(VARIANTS / "ops-ladder-placed-rungs.json"))[0]
    assert not old.ops_ladder_placed_rungs
    assert new == dataclasses.replace(old, ops_ladder_placed_rungs=True)
    session = DeterministicSession.__new__(DeterministicSession)
    session.ladder_placed_rungs_enabled = new.ops_ladder_placed_rungs
    assert session.config.ladder_placed_rungs is True
    with use_session_config(session.config):
        assert ab._session_lever("ladder_placed_rungs") is True


def test_ladder_engine_variant_adds_only_engine_batch_to_the_ladder_variant():
    ladder = apply(load_variant(VARIANTS / "ops-ladder-placed-rungs.json"))[0]
    both = apply(load_variant(VARIANTS / "ops-ladder-placed-rungs-engine-batch.json"))[0]
    assert both == dataclasses.replace(ladder, ops_engine_batch=True)


def test_district_clearance_variant_adds_only_reserved_district_routing():
    control = apply(load_variant(VARIANTS / "ops-ac-consumer-batch-slots.json"))[0]
    treatment = apply(load_variant(VARIANTS / "ops-ac-consumer-batch-slots-district-clearance.json"))[0]
    assert treatment == dataclasses.replace(control, ops_district_clearance=True)


@pytest.fixture
def fulfilled_ac_loan(monkeypatch, fulfilled_kit_loan):
    ab.LINE_RECIPES["advanced-circuit"] = {
        "machine": "assembling-machine-2",
        "ingredients": ["electronic-circuit", "plastic-bar", "copper-cable"],
        "amounts": [2, 2, 4], "craft_time": 6, "product_amount": 1,
    }
    monkeypatch.setattr(ab, "_bootstrap_loan_stock",
                        lambda *_a: ({"advanced-circuit": 5}, {"advanced-circuit": 5}))
    monkeypatch.setattr(ab.live_base, "transferable_items", lambda *_a: {"advanced-circuit": 5})
    loan = bootstrap.MallBootstrapLoan(
        original_recipe="inserter", target_item="advanced-circuit", target_count=5, side="right",
        requester_position=(37.5, 46.5), current_recipe="advanced-circuit")
    return loan, fulfilled_kit_loan


@pytest.mark.parametrize("armed", [False, True])
def test_first_fulfilled_advanced_circuit_loan_becomes_its_standing_producer(fulfilled_ac_loan, armed):
    # C7 200b: 29/50 runs held the sulfur ladder at the advanced-circuit rung; runs borrow for it about once.
    loan, submitted = fulfilled_ac_loan
    ab._AC_KIT_PROMOTION_ENABLED = armed
    ab._KIT_LOAN_BORROWS["advanced-circuit"] = 1
    messages: list[str] = []
    result = ab._submit_bootstrap_loan(SimpleNamespace(command=lambda *_a: ""), SimpleNamespace(),
                                       "nauvis", "player", loan, messages.append)
    if not armed:
        assert submitted == [] and "restored" in result
        return
    assert [name for name, _ in submitted] == ["promote_bootstrap_loan_advanced-circuit"]
    assert any("KIT LOAN PROMOTION (ops_ac_kit_promotion)" in m and "loan 1 of 1+" in m for m in messages)
    assert "standing" in result


def test_ac_kit_promotion_leaves_the_generic_kit_lever_and_its_threshold_alone(fulfilled_kit_loan):
    ab._AC_KIT_PROMOTION_ENABLED = True
    ab._KIT_LOAN_BORROWS["assembling-machine-1"] = 1
    result = ab._submit_bootstrap_loan(SimpleNamespace(command=lambda *_a: ""), SimpleNamespace(),
                                       "nauvis", "player", _kit_loan(), lambda *_a: None)
    assert fulfilled_kit_loan == [] and "restored" in result


def test_ladder_ac_kit_promotion_variant_adds_only_that_setting():
    ladder = apply(load_variant(VARIANTS / "ops-ladder-placed-rungs.json"))[0]
    both = apply(load_variant(VARIANTS / "ops-ladder-ac-kit-promotion.json"))[0]
    assert both == dataclasses.replace(ladder, ops_ac_kit_promotion=True)


def test_post_ac_finite_batch_borrows_when_permanent_cell_unaffordable_and_steps_aside_when_affordable(
    monkeypatch,
):
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a: True)
    monkeypatch.setattr(ab, "_recipe_depends_on_fast_transport_belt", lambda *_a: False)
    monkeypatch.setattr(ab, "_transferable_or_available_stock", lambda *_a: {})
    monkeypatch.setattr(ab, "_unfunded_ladder_ingredient", lambda *_a: None)
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *_a: ())
    monkeypatch.setattr(ab, "_bootstrap_loan_stock", lambda *_a: ({}, {}))
    monkeypatch.setattr(ab, "bootstrap_external_shortages", lambda *_a: ())
    monkeypatch.setattr(ab.live_base, "find_line", lambda *_a, **_k: None)

    starts: list[tuple[str, int, int | None]] = []

    def fake_start(_c, _b, _s, _f, item, target, _ref, _emit, *, spare_target_count=None, **_k):
        starts.append((item, target, spare_target_count))
        return f"borrowed inserter cell for {item}"

    monkeypatch.setattr(ab, "_start_bootstrap_loan", fake_start)

    # Default off: post-AC chemical-plant never borrows.
    assert not ab._is_post_ac_finite_batch_item(object(), "nauvis", "player", "chemical-plant")
    assert not ab._rationed_mall_batch(
        object(), object(), "nauvis", "player", "chemical-plant", 2, (0.0, 0.0), lambda _m: None,
    )
    assert starts == []

    # Armed + unaffordable permanent cell -> borrows for exact finite target (no stack inflation).
    ab._POST_AC_FINITE_BATCH_ENABLED = True
    assert ab._is_post_ac_finite_batch_item(object(), "nauvis", "player", "chemical-plant")
    assert ab._is_post_ac_finite_batch_item(object(), "nauvis", "player", "pipe-to-ground")
    assert not ab._is_post_ac_finite_batch_item(object(), "nauvis", "player", "pipe")
    assert not ab._is_post_ac_finite_batch_item(object(), "nauvis", "player", "advanced-circuit")

    monkeypatch.setattr(
        ab, "_bootstrap_demand_cell_affordable",
        lambda *_a, **_k: (False, {"passive-provider-chest": 1, "assembling-machine-1": 1}),
    )
    notes: list[str] = []
    assert ab._rationed_mall_batch(
        object(), object(), "nauvis", "player", "chemical-plant", 2, (0.0, 0.0), notes.append,
        post_ac_fallback=True,
    )
    assert starts == [("chemical-plant", 2, 2)]
    assert any("POST-AC FINITE BATCH (ops_post_ac_finite_batch)" in m for m in notes)

    # Strictly affordable permanent cell -> steps aside so ensure_produced builds the cell.
    monkeypatch.setattr(ab, "_bootstrap_demand_cell_affordable", lambda *_a, **_k: (True, {}))
    assert not ab._rationed_mall_batch(
        object(), object(), "nauvis", "player", "chemical-plant", 2, (0.0, 0.0), lambda _m: None,
        post_ac_fallback=True,
    )
    assert starts == [("chemical-plant", 2, 2)]

    # Existing live standing producer -> steps aside even if a new cell would be unaffordable.
    monkeypatch.setattr(
        ab, "_bootstrap_demand_cell_affordable",
        lambda *_a, **_k: (False, {"passive-provider-chest": 1}),
    )
    monkeypatch.setattr(
        ab.live_base, "find_line",
        lambda *_a, **_k: SimpleNamespace(machine_count=1, machine_positions=((10.5, 10.5),)),
    )
    assert not ab._rationed_mall_batch(
        object(), object(), "nauvis", "player", "chemical-plant", 2, (0.0, 0.0), lambda _m: None,
        post_ac_fallback=True,
    )
    assert starts == [("chemical-plant", 2, 2)]


def test_post_ac_finite_batch_protects_sole_advanced_circuit_cell_from_borrowing(monkeypatch):
    monkeypatch.setitem(ab.LINE_RECIPES, "advanced-circuit", {
        "machine": "assembling-machine-2",
        "ingredients": ["electronic-circuit", "plastic-bar", "copper-cable"],
        "amounts": [2, 2, 4], "craft_time": 6, "product_amount": 1,
    })
    monkeypatch.setitem(ab.LINE_RECIPES, "pipe-to-ground", {
        "machine": "assembling-machine-1",
        "ingredients": ["pipe", "iron-plate"],
        "amounts": [10, 5], "craft_time": 0.5, "product_amount": 2,
    })
    monkeypatch.setattr(ab.live_base, "available_items", lambda *_a: {"advanced-circuit": 50})
    monkeypatch.setattr(
        ab.live_base, "find_line",
        lambda _c, _s, _f, recipe, tier, **_k: (
            SimpleNamespace(machine_count=1, machine_positions=((34.5, 46.5),))
            if recipe == "advanced-circuit" and tier == "assembling-machine-2" else None
        ),
    )
    ab._POST_AC_FINITE_BATCH_ENABLED = True
    observations: list[dict] = []
    chosen = ab._borrow_free_mall_cell(
        object(), "nauvis", "player", "pipe-to-ground", (0.0, 0.0),
        allowed_original_recipes=frozenset({"advanced-circuit"}),
        allow_shared_provider=True, require_stocked_original=False,
        excluded_origins=set(), observations=observations,
    )
    assert chosen is None
    assert any(
        o["recipe"] == "advanced-circuit" and o["reason"] == "protected_anchor_or_ingredient_producer"
        for o in observations
    )


def test_ladder_post_ac_finite_batch_variant_adds_only_that_setting_and_reaches_runtime():
    from orchestrator.operation_session import DeterministicSession

    ladder = apply(load_variant(VARIANTS / "ops-ladder-placed-rungs.json"))[0]
    both = apply(load_variant(VARIANTS / "ops-ladder-post-ac-finite-batch.json"))[0]
    assert not ladder.ops_post_ac_finite_batch
    assert both == dataclasses.replace(ladder, ops_post_ac_finite_batch=True)
    session = DeterministicSession.__new__(DeterministicSession)
    session.post_ac_finite_batch_enabled = both.ops_post_ac_finite_batch
    with use_session_config(session.config):
        assert ab._session_lever("post_ac_finite_batch") is True
    session.post_ac_finite_batch_enabled = False
    with use_session_config(session.config):
        assert ab._session_lever("post_ac_finite_batch") is False

    stacked = apply(load_variant(VARIANTS / "ops-ladder-post-ac-finite-batch-fast-loan.json"))[0]
    assert stacked == dataclasses.replace(both, ops_fast_loan_poll=True)


def test_produce_to_demand_routes_post_ac_chemical_plant_through_finite_batch_before_service_loan(
    consumer_world, monkeypatch,
):
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a: True)
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", object())
    service_calls: list[str] = []
    monkeypatch.setattr(
        ab, "_service_bootstrap_loan",
        lambda _c, _b, _s, _f, item, *_a, **_k: (service_calls.append(item), None)[1],
    )
    monkeypatch.setitem(ab.LINE_RECIPES, "chemical-plant", {
        "machine": "assembling-machine-1",
        "ingredients": ["steel-plate", "iron-gear-wheel", "electronic-circuit", "pipe"],
        "amounts": [5, 5, 5, 5], "craft_time": 5, "product_amount": 1,
    })

    # Default off: bypasses _rationed_mall_batch and falls through into _service_bootstrap_loan / permanent cell path.
    with pytest.raises(consumer_world.Stop):
        ab.produce_to_demand(
            object(), object(), "nauvis", "player", "chemical-plant", (0.0, 0.0),
            lambda _m: None, stock_target=2, finite=True,
        )
    assert consumer_world.calls == []
    assert service_calls == ["chemical-plant"]

    # Armed: routes through _rationed_mall_batch with post_ac_fallback=True BEFORE _service_bootstrap_loan.
    ab._POST_AC_FINITE_BATCH_ENABLED = True
    monkeypatch.setattr(
        ab, "_service_bootstrap_loan",
        lambda *_a, **_k: pytest.fail("post-AC finite fallback must run before single-loan handoff"),
    )
    seen_kwargs: list[dict] = []

    def fake_batch(_c, _b, _s, _f, item, target, _ref, _emit, **kwargs):
        seen_kwargs.append({"item": item, "target": target, **kwargs})
        return True

    monkeypatch.setattr(ab, "_rationed_mall_batch", fake_batch)
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as exc:
        ab.produce_to_demand(
            object(), object(), "nauvis", "player", "chemical-plant", (0.0, 0.0),
            lambda _m: None, stock_target=2, finite=True,
        )
    assert exc.value.code == "temporary_mall_batch"
    # The attempt's standing-producer census rides along so a recursive prerequisite reuses its reads.
    assert [isinstance(kwargs.pop("census"), ab._StandingProducerCensus) for kwargs in seen_kwargs] == [True]
    assert seen_kwargs == [{"item": "chemical-plant", "target": 2, "force_temporary": False, "post_ac_fallback": True}]
