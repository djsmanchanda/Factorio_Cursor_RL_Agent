# Path: tests/test_stalled_loan_recovery.py | Purpose: Verify safe opt-in prevention and recovery for disabled stalled temporary mall loans.
from __future__ import annotations

from dataclasses import replace
import json
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import live_base, mall_construction, stalled_loan_recovery as recovery
from orchestrator.loan_gate_retries import GateRetries, identity as gate_retry_identity
from orchestrator.mall_bootstrap import (
    MallBootstrapLoan,
    MallBootstrapStep,
    parse_bootstrap_loan_record,
)
from orchestrator.operation_invocations import Invocations
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners.fluid_machine_settings import complete_fluid_mirroring_settings
from planners.mall_layout import recipe_group_name
from planners.plan_validation import validate_build_plan
from planners.stock_gating import stock_gate

pytestmark = pytest.mark.deterministic
SCOPE = ("nauvis", "player")
ON = OperationSessionConfig(stalled_loan_recovery=True)
OFF = OperationSessionConfig()


def _s206153_loan(*, releasing: bool = False, donor_receipt: str | None = None) -> MallBootstrapLoan:
    """Exact C0-priority-s206153 borrowed transport-belt cell crafting electronic-circuit for drills."""
    loan = MallBootstrapLoan(
        original_recipe="transport-belt",
        target_item="electric-mining-drill",
        target_count=6,
        spare_target_count=8,
        side="right",
        requester_position=(42.5, 38.5),
        current_recipe="electronic-circuit",
        step_recipe="electronic-circuit",
        step_target_count=18,
        step_baseline_finished=15,
        step_required_crafts=18,
        step_minimum_crafts=18,
        machine_name="assembling-machine-1",
        releasing=releasing,
        machine_unit=3565,
        requester_unit=3566,
        donor_receipt=donor_receipt,
    )
    return replace(loan, observed_group=loan.group)


def _borrowed_survey_json(loan: MallBootstrapLoan, *, tick: int = 273518, **changes) -> str:
    state = "releasing" if loan.releasing else "active"
    left = "-"
    right = f"{loan.machine_name},{loan.current_recipe},{loan.machine_unit}"
    if loan.side == "left":
        left, right = right, "-"
    row = (
        f"{loan.live_group}|{loan.requester_position[0]}|{loan.requester_position[1]}"
        f"|{left}|{right}|{state}|{loan.requester_unit}"
    )
    payload = dict(
        surface="nauvis",
        force="player",
        surface_index=1,
        force_index=1,
        tick=tick,
        count=1,
        rows=row,
    )
    payload.update(changes)
    return json.dumps(payload)


def _control_snapshot(loan: MallBootstrapLoan, **overrides) -> dict:
    base = {
        "tick": 273550,
        "entity": loan.machine_name,
        "unit_number": loan.machine_unit,
        "recipe": loan.step_recipe,
        "status": "disabled_by_control_behavior",
        "products_finished": 21,
        "crafting_progress": 0.0,
        "requester_unit": loan.requester_unit,
        "provider_unit": 3567,
        "requester_groups": sorted([loan.live_group, "mall:iron-gear-wheel:left"]),
        "logistic_enabled": True,
        "logistic_condition": stock_gate("electronic-circuit", 5),
        "circuit_enabled": True,
        "circuit_condition": {"signal": "electronic-circuit", "comparator": "<", "constant": 1000},
        "green_wire_only_provider": True,
    }
    base.update(overrides)
    return base


@pytest.fixture(autouse=True)
def _clean_recovery_state():
    recovery.reset_tracker()
    yield
    recovery.reset_tracker()


def test_stalled_loan_recovery_defaults_off_and_respects_session_flag():
    assert not recovery.is_enabled()
    with use_session_config(OFF):
        assert not recovery.is_enabled()
    with use_session_config(ON):
        assert recovery.is_enabled()
    session = DeterministicSession.__new__(DeterministicSession)
    assert not session.config.stalled_loan_recovery
    assert not recovery.is_enabled(session)
    session.stalled_loan_recovery_enabled = True
    assert session.config.stalled_loan_recovery
    assert recovery.is_enabled(session)


@pytest.mark.parametrize("releasing", [False, True])
def test_feedstock_chest_caps_skip_ordinary_and_releasing_borrowed_cells_when_enabled(
    monkeypatch, releasing: bool,
):
    loan = _s206153_loan(releasing=releasing)
    standing = (33.5, 34.5)
    receipts: list[list[dict]] = []
    messages: list[str] = []
    monkeypatch.setitem(ab.ITEM_STACK_SIZES, "electronic-circuit", 200)
    monkeypatch.setattr(ab, "_MALL_REFRESH_SIGNATURES", set())
    monkeypatch.setattr(
        live_base, "find_assembler_lines",
        lambda *_: {"electronic-circuit": (standing, loan.machine_position)},
    )
    monkeypatch.setattr(
        live_base, "entity_names_at",
        lambda *args: {p: "assembling-machine-1" for p in args[-1]},
    )
    monkeypatch.setattr(
        ab, "_paired_mall_providers",
        lambda _c, _s, built: [(p, (p[0] - 3.0, p[1] + 1.0)) for p in built],
    )
    monkeypatch.setattr(ab, "_submit", lambda *args: receipts.append(args[3]["phases"][0]["actions"]))

    client = SimpleNamespace(command=lambda _cmd: _borrowed_survey_json(loan))

    # Default off: both standing and ordinary (non-~g) borrowed cell receive chest caps.
    with use_session_config(OFF):
        ab.refresh_feedstock_chest_caps(client, None, *SCOPE, messages.append, items=("electronic-circuit",))
    assert len(receipts) == 1 and len(receipts[0]) == 2

    # Opt-in on: only the standing cell gets capped; the borrowed cell is skipped.
    receipts.clear()
    ab._MALL_REFRESH_SIGNATURES.clear()
    with use_session_config(ON):
        ab.refresh_feedstock_chest_caps(client, None, *SCOPE, messages.append, items=("electronic-circuit",))
    assert len(receipts) == 1 and len(receipts[0]) == 1
    assert receipts[0][0]["position"] == {"x": standing[0], "y": standing[1]}


@pytest.mark.parametrize(
    "raw",
    ["", "{}", '{"surface":"nauvis","force":"player","tick":1,"count":1,"rows":""}'],
)
def test_feedstock_chest_caps_fail_closed_on_unsafe_borrowed_survey(monkeypatch, raw: str):
    loan = _s206153_loan()
    submitted: list = []
    monkeypatch.setitem(ab.ITEM_STACK_SIZES, "electronic-circuit", 200)
    monkeypatch.setattr(ab, "_MALL_REFRESH_SIGNATURES", set())
    monkeypatch.setattr(
        live_base, "find_assembler_lines",
        lambda *_: {"electronic-circuit": (loan.machine_position,)},
    )
    monkeypatch.setattr(ab, "_submit", lambda *args: submitted.append(args))
    client = SimpleNamespace(command=lambda _cmd: raw)
    with use_session_config(ON), pytest.raises(ab.ProductionPrerequisiteDeferred) as err:
        ab.refresh_feedstock_chest_caps(client, None, *SCOPE, lambda _m: None, items=("electronic-circuit",))
    assert err.value.code == "mall_cap_ownership_unknown"
    assert not submitted and not ab._MALL_REFRESH_SIGNATURES


def test_decision25_produce_electronic_circuit_does_not_clobber_borrowed_cell(monkeypatch):
    """Exact C0-priority-s206153 decision 25 replay: produce electronic-circuit must not overwrite the loan gate to <5."""
    loan = _s206153_loan()
    existing = SimpleNamespace(
        machine_count=1,
        working_count=0,
        machine_positions=(loan.machine_position,),
        output_position=loan.provider_position,
    )
    plan = SimpleNamespace(
        existing=existing,
        spec=ab.LINE_RECIPES["electronic-circuit"],
        production_target=27,
        mall_storage_limit=27,
        fill_provider=False,
        at_size=True,
        promote_to_line=False,
    )
    monkeypatch.setitem(ab.ITEM_STACK_SIZES, "electronic-circuit", 200)
    monkeypatch.setattr(ab, "_MALL_REFRESH_SIGNATURES", set())
    monkeypatch.setattr(ab, "_MALL_STOCK_GATE_FLOORS", {})
    monkeypatch.setattr(ab, "_RAISED_STOCK_GATE_FLOORS", {})
    monkeypatch.setattr(ab, "MANAGED_INTERMEDIATE_SOURCES", {})
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", None)
    monkeypatch.setattr(ab, "_ensure_chemical_ladder_predecessor", lambda *a, **k: None)
    monkeypatch.setattr(ab, "_effective_mall_stock_gate", lambda *a, **k: 5)
    monkeypatch.setattr(ab, "_plan_line", lambda *a, **k: plan)
    monkeypatch.setattr(ab, "_is_pre_core_temporary_mall_item", lambda *a, **k: False)
    monkeypatch.setattr(ab, "_is_post_ac_finite_batch_item", lambda *a, **k: False)
    monkeypatch.setattr("orchestrator.mall_construction.resume_managed_paired_mall", lambda *a, **k: None)
    monkeypatch.setattr("orchestrator.mall_construction.resume_for_item", lambda *a, **k: None)

    submitted: list[str] = []
    serviced: list[MallBootstrapLoan] = []
    monkeypatch.setattr(ab, "_submit", lambda *args: submitted.append(args[4]))
    monkeypatch.setattr(
        ab, "_submit_bootstrap_loan",
        lambda _c, _b, _s, _f, active_loan, _e, **_k: serviced.append(active_loan) or "serviced borrowed EC loan",
    )
    client = SimpleNamespace(command=lambda _cmd: _borrowed_survey_json(loan))

    with use_session_config(ON), pytest.raises(ab.ProductionPrerequisiteDeferred) as err:
        ab.ensure_produced(
            client, object(), *SCOPE, "electronic-circuit", (3.0, -1.0), lambda _m: None,
            upgrade_bootstrap=False, stock_target=27, stock_gate_target=None, own_loan_only=True,
        )

    assert err.value.code == "temporary_mall_batch"
    assert err.value.details["loan_target"] == "electric-mining-drill"
    assert serviced == [loan]
    assert not submitted  # Never submitted mall_stock_gate_electronic-circuit (<5) to the borrowed cell.


def test_mixed_standing_and_borrowed_refresh_only_gates_standing_cell(monkeypatch):
    """Exact C0-mining-s206157 / C0-control-s99615 replay: only the standing EC cell gets mall_stock_gate."""
    loan = _s206153_loan()
    standing = (33.5, 34.5)
    existing = live_base.LineState("electronic-circuit", 2, 0, None, (standing, loan.machine_position))
    plan = SimpleNamespace(
        existing=existing,
        spec={"machine": "assembling-machine-1"},
        production_target=27,
        mall_storage_limit=27,
        fill_provider=False,
    )
    monkeypatch.setitem(ab.ITEM_STACK_SIZES, "electronic-circuit", 200)
    monkeypatch.setattr(ab, "_MALL_REFRESH_SIGNATURES", set())
    monkeypatch.setattr(ab, "_MALL_STOCK_GATE_FLOORS", {})
    monkeypatch.setattr(ab, "_RAISED_STOCK_GATE_FLOORS", {})
    monkeypatch.setattr(ab, "_paired_mall_provider", lambda _c, _s, positions: (36.5, 35.5) if positions == (standing,) else None)
    monkeypatch.setattr(ab, "mall_slot_uses_shared_provider", lambda *a: False)
    monkeypatch.setattr(live_base, "entity_names_at", lambda _c, _s, pos: {p: "assembling-machine-1" for p in pos})
    gate_plans: list[dict] = []

    def capture(_c, _b, _s, p, name, _e):
        if name.startswith("mall_stock_gate_"):
            gate_plans.append(p)

    monkeypatch.setattr(ab, "_submit", capture)
    client = SimpleNamespace(command=lambda _cmd: _borrowed_survey_json(loan))

    with use_session_config(ON):
        ab._refresh_mall_cell(
            client, object(), *SCOPE, "electronic-circuit", plan, lambda _m: None,
            upgrade_bootstrap=False, stock_gate_target=5,
        )

    assert len(gate_plans) == 1
    actions = gate_plans[0]["phases"][0]["actions"]
    assert [a["position"] for a in actions] == [{"x": standing[0], "y": standing[1]}]


@pytest.fixture
def disabled_loan_rig(monkeypatch, tmp_path):
    """Harness for _advance_bootstrap_loan on the exact C0-priority-s206153 disabled loan."""
    loan = _s206153_loan()
    step = MallBootstrapStep("electronic-circuit", 18, 18)
    state = SimpleNamespace(
        loan=loan,
        step=step,
        available=6,
        products_before=21,
        products_after=21,
        ticks=[273518, 273550],
        statuses=["disabled_by_control_behavior", "disabled_by_control_behavior"],
        fed=True,
        control=_control_snapshot(loan),
        submissions=[],
        messages=[],
        restored=[],
        executor_ok=True,
        precondition_fail=False,
    )
    retries = GateRetries(tmp_path, "ep-s206153", *SCOPE)
    key = gate_retry_identity(loan, step)
    retries.start(key, 15, proposed=True)
    retries.observe(key, 15, 21, 255000, 255100, baseline=15)

    bridge = SimpleNamespace(episode_id="ep-s206153", script_output=tmp_path)
    client = SimpleNamespace(
        command=lambda _cmd: '{"loan_input_recovery":1,"configuration_preconditions":1}' if state.executor_ok else "{}"
    )

    monkeypatch.setitem(ab.ITEM_STACK_SIZES, "electronic-circuit", 200)
    monkeypatch.setattr(ab, "_MALL_REFRESH_SIGNATURES", set())
    monkeypatch.setattr(ab, "_MALL_STOCK_GATE_FLOORS", {})
    monkeypatch.setattr(ab, "_RAISED_STOCK_GATE_FLOORS", {})
    monkeypatch.setattr(ab, "_MALL_ITEM_PROVIDER_LIMITS", {})
    monkeypatch.setattr(ab, "_BOOTSTRAP_LOAN_CONFIGURATION_REVISION", 0)
    monkeypatch.setattr(ab, "_BOOTSTRAP_LOAN_PROGRESS_REVISION", 0)
    monkeypatch.setattr(ab, "_bootstrap_loan_poll_seconds", lambda: 0.0)
    monkeypatch.setattr(ab, "is_fast_execution", lambda: False)
    monkeypatch.setattr(ab, "consume_wait", lambda *_a, **_k: None)
    monkeypatch.setattr(ab, "_emit_loan_cell_telemetry", lambda *_a, **_k: None)
    monkeypatch.setattr(ab, "_deliver_cell_ingredients", lambda *_a, **_k: None)
    monkeypatch.setattr(ab, "_report_starved_loan", lambda *_a, **_k: None)
    monkeypatch.setattr(ab, "_missing_chemical_ladder_predecessor", lambda *_a: None)
    monkeypatch.setattr(ab, "_bootstrap_loan_stock", lambda *_a: ({"electronic-circuit": state.available}, {"electronic-circuit": state.available}))
    monkeypatch.setattr(live_base, "transferable_items", lambda *_a: {"electronic-circuit": state.available, "electric-mining-drill": 0})
    monkeypatch.setattr(ab, "_bootstrap_loan_step_decision", lambda l, _a, _u, _p, **_k: (l, False, False, 8, state.step))

    finished_calls = [0]

    def products_finished(*_a):
        finished_calls[0] += 1
        return state.products_before if finished_calls[0] == 1 else state.products_after

    tick_idx = [0]

    def game_tick(*_a):
        val = state.ticks[min(tick_idx[0], len(state.ticks) - 1)]
        tick_idx[0] += 1
        return val

    status_idx = [0]

    def loan_status(*_a):
        val = state.statuses[min(status_idx[0], len(state.statuses) - 1)]
        status_idx[0] += 1
        return val

    monkeypatch.setattr(ab, "_bootstrap_loan_products_finished", products_finished)
    monkeypatch.setattr(live_base, "game_tick", game_tick)
    monkeypatch.setattr(ab, "_loan_machine_status", loan_status)
    monkeypatch.setattr(
        ab, "_loan_input_evidence",
        lambda *_a: ab.LoanInputEvidence(
            {"copper-cable": 594, "iron-plate": 24}, {"copper-cable": 528, "iron-plate": 3},
            {"copper-cable": 66, "iron-plate": 22}, {"copper-cable": 66, "iron-plate": 22},
            None, 1, None, None, "electronic-circuit",
            None if (state.control and state.control.get("circuit_enabled")) else (state.control.get("logistic_condition") if state.control else None),
            state.products_after, state.fed,
        ),
    )
    monkeypatch.setattr(recovery, "observe_disabled_loan_control", lambda *_a: state.control)

    def fake_submit(_c, _b, _s, plan, name, _e):
        plan = complete_fluid_mirroring_settings(plan)
        validate_build_plan(plan)
        if state.precondition_fail:
            raise ab.StuckError("configuration_precondition_failed: circuit_enabled_mismatch")
        state.submissions.append((name, plan))

    monkeypatch.setattr(ab, "_submit", fake_submit)

    def run(config=ON, *, loan_override: MallBootstrapLoan | None = None):
        finished_calls[0] = 0
        tick_idx[0] = 0
        status_idx[0] = 0
        with use_session_config(config):
            return ab._submit_bootstrap_loan(
                client, bridge, *SCOPE, loan_override or state.loan, state.messages.append,
                reference_point=(3.0, -1.0),
            )

    state.run = run
    state.client = client
    state.bridge = bridge
    state.retries_key = key
    state.tmp_path = tmp_path
    return state


def test_decision66_disabled_owned_cap_and_gate_refreshes_with_preconditions_only_when_enabled(disabled_loan_rig):
    rig = disabled_loan_rig

    # Default OFF reproduces C0-priority-s206153 decision 66: stuck in OBSERVATION WAIT with zero submissions.
    result_off = rig.run(OFF)
    assert "waits for electronic-circuit observation" in result_off
    assert any("MALL BOOTSTRAP LOAN OBSERVATION WAIT" in m for m in rig.messages)
    assert not rig.submissions

    # Opt-in ON: detects owned green-wire feedstock chest cap + clobbered <5 logistic gate,
    # charges gate_retries, and submits a precondition-guarded bootstrap_loan_plan clearing chest cap & setting <18.
    rig.messages.clear()
    result_on = rig.run(ON)
    assert "producing temporary electronic-circuit" in result_on
    assert len(rig.submissions) == 1
    name, plan = rig.submissions[0]
    assert name == "bootstrap_loan_electric-mining-drill"
    actions = plan["phases"][0]["actions"]
    machine = actions[0]
    assert machine["entity"] == "assembling-machine-1"
    assert machine["logistic_condition"] == stock_gate("electronic-circuit", 18)
    assert machine["clear_chest_gate"] is True
    guard = machine["configuration_preconditions"]
    assert guard["unit_number"] == rig.loan.machine_unit
    assert guard["recipe"] == "electronic-circuit"
    assert guard["circuit_enabled"] is True
    assert guard["logistic_condition"] == stock_gate("electronic-circuit", 5)
    assert guard["requester"]["unit_number"] == rig.loan.requester_unit
    assert rig.loan.live_group in guard["requester"]["groups"]
    reopened = GateRetries(rig.tmp_path, "ep-s206153", *SCOPE)
    assert reopened.state["records"][rig.retries_key]["attempts"] == 1


def test_precondition_failure_during_guarded_refresh_fails_closed(disabled_loan_rig):
    rig = disabled_loan_rig
    rig.precondition_fail = True
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as err:
        rig.run(ON)
    assert err.value.code == "mall_loan_scope_unverified"
    assert not rig.submissions


@pytest.mark.parametrize(
    "control_patch,expected_class",
    [
        # Red wire / foreign green wire target -> unsupported circuit control, never override.
        ({"green_wire_only_provider": False}, "unsupported_circuit_control"),
        # Unrecognized circuit signal/constant -> unsupported circuit control, never override.
        ({"circuit_condition": {"signal": "iron-plate", "comparator": "<", "constant": 50}}, "unsupported_circuit_control"),
        # Compound/quality circuit condition (None) -> unsupported circuit control, never override.
        ({"circuit_condition": None}, "unsupported_circuit_control"),
        # Compound/quality logistic condition with circuit_enabled=False -> unsupported control, never override.
        ({"circuit_enabled": False, "logistic_condition": None}, "unsupported_control"),
        # Foreign logistic signal -> unsupported control, never override.
        ({"circuit_enabled": False, "logistic_condition": stock_gate("iron-plate", 5)}, "unsupported_control"),
    ],
)
def test_unsupported_controls_are_never_overridden_and_locks_stay_intact(
    disabled_loan_rig, control_patch: dict, expected_class: str,
):
    rig = disabled_loan_rig
    rig.control.update(control_patch)
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as err:
        rig.run(ON)
    assert err.value.code == "mall_loan_unsupported_control"
    assert err.value.state == "supply_wait"
    assert err.value.details["classification"] == expected_class
    assert err.value.details["donor_restored"] is False
    assert not rig.submissions


@pytest.mark.parametrize(
    "control_patch",
    [
        {"unit_number": 9999},
        {"requester_unit": 9999},
        {"recipe": "transport-belt"},
        {"requester_groups": ["mall:iron-gear-wheel:left"]},
        {"tick": 273549},
        {"products_finished": 22},
        {"products_finished": None},
    ],
)
def test_identity_or_group_drift_fails_closed_without_mutation(disabled_loan_rig, control_patch: dict):
    rig = disabled_loan_rig
    rig.control.update(control_patch)
    result = rig.run(ON)
    assert "waits for electronic-circuit observation" in result
    assert not rig.submissions


def test_matching_gate_requires_persistent_stall_then_restores_with_guard_and_cooldown(
    disabled_loan_rig, monkeypatch,
):
    rig = disabled_loan_rig
    rig.control.update(circuit_enabled=False, logistic_condition=stock_gate("electronic-circuit", 18))

    # First poll: records stall observation and waits (distinguishes transient state from persistent stall).
    rig.ticks = [273518, 273550]
    first = rig.run(ON)
    assert "waits for electronic-circuit observation" in first
    assert any("MALL BOOTSTRAP LOAN STALL OBSERVED" in m for m in rig.messages)
    assert not rig.submissions

    # Non-advancing tick on repeat does NOT falsely increment stall count.
    rig.ticks = [273540, 273550]
    still_waiting = rig.run(ON)
    assert "waits for electronic-circuit observation" in still_waiting
    assert not rig.submissions

    # Second advancing-tick poll with zero crafts: executes guarded release -> restore -> ack and sets cooldown.
    monkeypatch.setattr(ab, "mall_slot_uses_shared_provider", lambda *_: True)
    chest = {"unit_number": rig.loan.requester_unit, "groups": [rig.loan.live_group]}
    monkeypatch.setattr(
        mall_construction, "survey_mall_cell",
        lambda *_a, **_k: ({"unit_number": rig.loan.machine_unit, "recipe": "", "gate": False, "circuit_enabled": False}, chest),
    )
    rig.ticks = [273560, 273600]
    rig.control["tick"] = 273600
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as err:
        rig.run(ON)
    assert err.value.code == "mall_loan_stalled_restored"
    assert err.value.details["reason"] == "stalled_matching_gate"
    assert err.value.details["donor_restored"] is True
    assert err.value.details["cooldown_until_tick"] == 273600 + recovery.STALLED_LOAN_COOLDOWN_TICKS

    # Verify exact 3-step guarded restoration sequence: release -> guarded restore -> acknowledge.
    assert [name for name, _ in rig.submissions] == [
        "release_bootstrap_loan_electric-mining-drill",
        "restore_bootstrap_loan_electric-mining-drill",
        "acknowledge_loan_restore_electric-mining-drill",
    ]
    release_action = rig.submissions[0][1]["phases"][0]["actions"][0]
    assert release_action["release_cell"]["machine_unit"] == rig.loan.machine_unit
    assert release_action["release_cell"]["requester_unit"] == rig.loan.requester_unit
    restore_machine = rig.submissions[1][1]["phases"][0]["actions"][0]
    assert restore_machine["recipe"] == "transport-belt"
    assert restore_machine["configuration_preconditions"]["unit_number"] == rig.loan.machine_unit
    assert restore_machine["configuration_preconditions"]["requester"]["unit_number"] == rig.loan.requester_unit
    ack_action = rig.submissions[2][1]["phases"][0]["actions"][0]
    assert ack_action["release_cell"]["acknowledge"] is True
    assert ack_action["release_cell"]["restore_recipe"] == "transport-belt"

    # Cooldown prevents immediate reborrowing of the restored cell, allows another cell, and expires after window.
    scope = recovery.scope_key(rig.client, *SCOPE)
    assert recovery.tracker().active_cooldown(scope, rig.loan.machine_position, 273700) is not None
    assert recovery.tracker().active_cooldown(scope, rig.loan.machine_position, None) is not None
    assert recovery.tracker().active_cooldown(scope, rig.loan.machine_position, 273600 + recovery.STALLED_LOAN_COOLDOWN_TICKS) is None


def test_exhausted_gate_refreshes_restore_stalled_loan_preserving_donor_gate_check(
    disabled_loan_rig, monkeypatch,
):
    rig = disabled_loan_rig
    # Exhaust all 3 durable gate retries beforehand.
    retries = GateRetries(rig.tmp_path, "ep-s206153", *SCOPE)
    for t in (270100, 270200, 270300):
        retries.charge(rig.retries_key, t)
    assert retries.state["records"][rig.retries_key]["attempts"] == 3

    # Build a donor-receipt-backed loan so donor restoration checks are exercised end-to-end.
    journal = Invocations(rig.tmp_path, "ep-s206153")
    rig.bridge.operation_invocations = journal
    rec = journal.begin("produce", {"item": "electric-mining-drill"})
    ref = f"{rec['operation_id']}.0"
    donor_loan = _s206153_loan(donor_receipt=ref)
    rig.loan = donor_loan
    rig.control = _control_snapshot(donor_loan, circuit_enabled=True)
    # Record acknowledged borrow receipt matching donor_loan.
    borrow_plan = {
        "surface": "nauvis",
        "force": "player",
        "phases": [{
            "name": "bootstrap_loan_electronic-circuit",
            "actions": [
                {
                    "action_type": "configure_entity",
                    "entity": donor_loan.machine_name,
                    "position": {"x": donor_loan.machine_position[0], "y": donor_loan.machine_position[1]},
                    "recipe": "electronic-circuit",
                    "configuration_preconditions": {
                        "unit_number": donor_loan.machine_unit,
                        "recipe": "transport-belt",
                        "logistic_condition": stock_gate("transport-belt", 120),
                        "circuit_enabled": False,
                        "requester": {
                            "entity": "requester-chest",
                            "position": {"x": donor_loan.requester_position[0], "y": donor_loan.requester_position[1]},
                            "unit_number": donor_loan.requester_unit,
                            "groups": [recipe_group_name("transport-belt", "right")],
                        },
                    },
                },
                {
                    "action_type": "configure_entity",
                    "entity": "requester-chest",
                    "position": {"x": donor_loan.requester_position[0], "y": donor_loan.requester_position[1]},
                    "logistic_sections": [{
                        "group": donor_loan.live_group,
                        "requests": [{"name": "copper-cable", "count": 3}, {"name": "iron-plate", "count": 1}],
                        "multiplier": 22,
                    }],
                },
                {
                    "action_type": "configure_entity",
                    "entity": "passive-provider-chest",
                    "position": {"x": donor_loan.provider_position[0], "y": donor_loan.provider_position[1]},
                },
            ],
        }],
    }
    # Record acknowledged borrow receipt matching donor_loan through the real Invocations journal.
    rig.bridge.build_layout = lambda _auth, _plan: {
        "ok": True, "tick": 254621, "failed_placements": 0, "recipe_failures": 0,
    }
    with journal.capture_submissions(rec, rig.bridge):
        rig.bridge.build_layout({}, borrow_plan)
    monkeypatch.setattr(ab, "mall_slot_uses_shared_provider", lambda *_: True)

    chest_released = {"unit_number": donor_loan.requester_unit, "groups": [donor_loan.live_group]}
    chest_restored = {
        "unit_number": donor_loan.requester_unit,
        "groups": [donor_loan.live_group, recipe_group_name("transport-belt", "right")],
    }
    readings = [
        ({"unit_number": donor_loan.machine_unit, "recipe": "", "gate": False, "circuit_enabled": True}, chest_released),
        (
            {"unit_number": donor_loan.machine_unit, "recipe": "transport-belt", "gate": stock_gate("transport-belt", 120), "circuit_enabled": False},
            chest_restored,
        ),
    ]
    monkeypatch.setattr(mall_construction, "survey_mall_cell", lambda *_a, **_k: readings.pop(0))

    with pytest.raises(ab.ProductionPrerequisiteDeferred) as err:
        rig.run(ON, loan_override=donor_loan)
    assert err.value.code == "mall_loan_stalled_restored"
    assert err.value.details["reason"] == "gate_refresh_exhausted"
    restore_machine = rig.submissions[1][1]["phases"][0]["actions"][0]
    assert restore_machine["logistic_condition"] == stock_gate("transport-belt", 120)
    assert restore_machine["clear_chest_gate"] is True
    assert not readings


def test_active_production_and_ordinary_waiting_are_protected(disabled_loan_rig):
    rig = disabled_loan_rig

    # 1. Advancing crafts clear stall tracking and never trigger recovery.
    scope = recovery.scope_key(rig.client, *SCOPE)
    recovery.tracker().record_stall(scope, rig.loan, "electronic-circuit", "stalled_matching_gate", 21, 273500)
    rig.products_before, rig.products_after = 21, 22
    result = rig.run(ON)
    assert "producing temporary electronic-circuit" in result
    assert not rig.submissions
    # Stall tracker was cleared on craft progress: next matching-gate poll starts back at count 1.
    assert recovery.tracker().record_stall(scope, rig.loan, "electronic-circuit", "stalled_matching_gate", 22, 273600) == 1

    # 2. Unfed cell stays in ordinary supply wait (no refresh, no restore).
    rig.products_before = rig.products_after = 22
    rig.fed = False
    res_unfed = rig.run(ON)
    assert "waits for electronic-circuit ingredients" in res_unfed
    assert not rig.submissions

    # 3. Transient status toggle (disabled -> working on confirmation read) stays in ordinary wait.
    rig.fed = True
    rig.statuses = ["disabled_by_control_behavior", "disabled_by_control_behavior", "working"]
    res_toggle = rig.run(ON)
    assert "waits for electronic-circuit production" in res_toggle
    assert not rig.submissions

    # 4. Target already met (available >= step.target_count) does not trigger recovery.
    rig.statuses = ["disabled_by_control_behavior", "disabled_by_control_behavior"]
    rig.available = 18
    res_met = rig.run(ON)
    assert "producing temporary electronic-circuit" in res_met
    assert not rig.submissions


def test_borrow_free_mall_cell_skips_cell_in_stalled_loan_cooldown_preventing_reborrow_loop(monkeypatch):
    origin_a, origin_b = (38, 37), (38, 43)
    pos_a = (origin_a[0] + 7.5, origin_a[1] + 1.5)  # (45.5, 38.5)
    pos_b = (origin_b[0] + 7.5, origin_b[1] + 1.5)  # (45.5, 44.5)
    client = SimpleNamespace(command=lambda _c: "")
    current_tick = [273700]

    monkeypatch.setattr(live_base, "available_items", lambda *_: {"transport-belt": 20})
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *_: ())
    monkeypatch.setattr(live_base, "find_assembler_lines", lambda *_: {"transport-belt": (pos_a, pos_b)})
    monkeypatch.setattr(live_base, "game_tick", lambda *_: current_tick[0])
    monkeypatch.setattr(
        ab, "locate_mall_cell",
        lambda pos, _ref: (origin_a, "right") if pos == pos_a else (origin_b, "right") if pos == pos_b else None,
    )
    monkeypatch.setattr(ab, "mall_slot_uses_shared_provider", lambda *_: False)
    monkeypatch.setattr(
        live_base, "entity_at",
        lambda _c, _s, pos: (
            {"name": "assembling-machine-1"} if pos in {pos_a, pos_b}
            else {"name": "requester-chest"} if pos[0] == 42.5 and pos[1] in {38.5, 44.5}
            else {"name": "passive-provider-chest"}
        ),
    )

    scope = recovery.scope_key(client, *SCOPE)
    recovery.tracker().record_cooldown(
        scope, pos_a, tick=273600, target_item="electric-mining-drill",
        step_recipe="electronic-circuit", reason="stalled_matching_gate",
    )

    notes: list[dict] = []
    with use_session_config(ON):
        picked = ab._borrow_free_mall_cell(
            client, *SCOPE, "electric-mining-drill", (3.0, -1.0),
            allowed_original_recipes=frozenset({"transport-belt"}),
            allow_shared_provider=True, require_stocked_original=False,
            excluded_origins=set(), observations=notes,
        )
    assert picked is not None and picked[1] == pos_b
    assert any(n["reason"] == "stalled_loan_cooldown" and n["position"] == list(pos_a) for n in notes)

    # When pos_a is the ONLY candidate during cooldown, returns None instead of reborrowing immediately.
    monkeypatch.setattr(live_base, "find_assembler_lines", lambda *_: {"transport-belt": (pos_a,)})
    with use_session_config(ON):
        blocked = ab._borrow_free_mall_cell(
            client, *SCOPE, "electric-mining-drill", (3.0, -1.0),
            allowed_original_recipes=frozenset({"transport-belt"}),
            allow_shared_provider=True, require_stocked_original=False,
            excluded_origins=set(),
        )
    assert blocked is None

    # After cooldown elapses, pos_a becomes eligible again.
    current_tick[0] = 273600 + recovery.STALLED_LOAN_COOLDOWN_TICKS
    with use_session_config(ON):
        resumed = ab._borrow_free_mall_cell(
            client, *SCOPE, "electric-mining-drill", (3.0, -1.0),
            allowed_original_recipes=frozenset({"transport-belt"}),
            allow_shared_provider=True, require_stocked_original=False,
            excluded_origins=set(),
        )
    assert resumed is not None and resumed[1] == pos_a


@pytest.mark.lua
def test_lua_disabled_loan_control_probe_reads_wires_and_conditions():
    lua = pytest.importorskip("lupa.lua52").LuaRuntime()
    loan = _s206153_loan()
    lua.execute(f'''
        defines = {{
            entity_status = {{ working = 1, disabled_by_control_behavior = 2 }},
            wire_connector_id = {{ circuit_red = 1, circuit_green = 2 }},
        }}
        rcon = {{ print = function(v) answer = v end }}
        helpers = {{ table_to_json = function(t) return encode(t) end }}
        local provider = {{ valid = true, name = "passive-provider-chest", unit_number = 3567, position = {{ x = 42.5, y = 39.5 }} }}
        local requester = {{
            valid = true, name = "requester-chest", unit_number = 3566, position = {{ x = 42.5, y = 38.5 }},
            get_logistic_sections = function()
                return {{ sections = {{ {{ valid = true, group = "{loan.live_group}" }} }} }}
            end,
        }}
        local behavior = {{
            connect_to_logistic_network = true,
            logistic_condition = {{ first_signal = {{ type = "item", name = "electronic-circuit" }}, comparator = "<", constant = 5 }},
            circuit_enable_disable = true,
            circuit_condition = {{ first_signal = {{ type = "item", name = "electronic-circuit" }}, comparator = "<", constant = 1000 }},
        }}
        local machine = {{
            valid = true, name = "assembling-machine-1", unit_number = 3565, position = {{ x = 45.5, y = 38.5 }},
            status = 2, products_finished = 21, crafting_progress = 0,
            get_recipe = function() return {{ name = "electronic-circuit" }} end,
            get_control_behavior = function() return behavior end,
            get_wire_connector = function(id, _)
                if id == 1 then return {{ connections = {{}} }} end
                return {{ connections = {{ {{ target = {{ owner = provider }} }} }} }}
            end,
        }}
        local entities = {{ machine, requester, provider }}
        game = {{
            tick = 273518,
            forces = {{ player = {{ name = "player", index = 1 }} }},
            surfaces = {{ nauvis = {{
                name = "nauvis", index = 1,
                find_entities_filtered = function(spec)
                    local out = {{}}
                    for _, e in ipairs(entities) do
                        if e.name == spec.name then out[#out + 1] = e end
                    end
                    return out
                end,
            }} }},
        }}
    ''')

    def _to_py(obj):
        if hasattr(obj, "items"):
            items = list(obj.items())
            if items and all(isinstance(k, int) for k, _ in items):
                return [_to_py(v) for _, v in sorted(items)]
            return {str(k): _to_py(v) for k, v in items}
        return obj

    lua.globals().encode = lambda t: json.dumps(_to_py(t))

    def command(text: str) -> str:
        lua.execute(text.removeprefix("/sc "))
        return lua.globals().answer

    client = SimpleNamespace(command=command)
    observed = recovery.observe_disabled_loan_control(client, *SCOPE, loan)
    assert observed is not None
    assert observed["unit_number"] == 3565
    assert observed["requester_unit"] == 3566
    assert observed["circuit_enabled"] is True
    assert observed["green_wire_only_provider"] is True
    assert observed["logistic_condition"] == stock_gate("electronic-circuit", 5)
    assert observed["circuit_condition"] == {"signal": "electronic-circuit", "comparator": "<", "constant": 1000}
    assert recovery.classify_disabled_loan(
        loan, MallBootstrapStep("electronic-circuit", 18, 18), observed,
        owned_chest_caps={"electronic-circuit": (1000,)},
    ) == "refresh_owned_cap_and_gate"

    # Adding a red wire makes green_wire_only_provider=False -> unsupported_circuit_control (never overridden).
    lua.execute('''
        local other = { valid = true, name = "arithmetic-combinator", unit_number = 9999 }
        local old_m = game.surfaces.nauvis.find_entities_filtered({ name = "assembling-machine-1" })[1]
        old_m.get_wire_connector = function(id, _)
            if id == 1 then return { connections = { { target = { owner = other } } } } end
            return { connections = {} }
        end
    ''')
    observed_red = recovery.observe_disabled_loan_control(client, *SCOPE, loan)
    assert observed_red is not None and observed_red["green_wire_only_provider"] is False
    assert recovery.classify_disabled_loan(
        loan, MallBootstrapStep("electronic-circuit", 18, 18), observed_red,
        owned_chest_caps={"electronic-circuit": (1000,)},
    ) == "unsupported_circuit_control"


def test_full_provider_during_stalled_restore_keeps_lock_and_defers_wip_recovery(
    disabled_loan_rig, monkeypatch,
):
    rig = disabled_loan_rig
    rig.control.update(circuit_enabled=False, logistic_condition=stock_gate("electronic-circuit", 18))
    rig.ticks = [273518, 273550]
    rig.run(ON)  # Poll 1: observe

    def full_release(_c, _b, _s, plan, name, _e):
        rig.submissions.append((name, plan))
        raise ab.StuckError("release_destination_full")

    monkeypatch.setattr(ab, "_submit", full_release)
    rig.ticks = [273560, 273600]
    rig.control["tick"] = 273600
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as err:
        rig.run(ON)
    assert err.value.code == "mall_cell_release_wait"
    assert [name for name, _ in rig.submissions] == ["release_bootstrap_loan_electric-mining-drill"]
    scope = recovery.scope_key(rig.client, *SCOPE)
    assert recovery.tracker().active_cooldown(scope, rig.loan.machine_position, 273650) is None


def test_unknown_retry_budget_or_non_advancing_clock_never_mutates(disabled_loan_rig):
    rig = disabled_loan_rig
    # Non-advancing clock makes retry_observation False.
    rig.ticks = [273550, 273550]
    res = rig.run(ON)
    assert "waits for electronic-circuit observation" in res
    assert not rig.submissions

    # Unknown durable budget provenance also fails closed with zero mutations.
    rig.ticks = [273560, 273600]
    rig.control["tick"] = 273600
    rig.bridge.episode_id = "ep-unknown-prov"
    retries = GateRetries(rig.tmp_path, "ep-unknown-prov", *SCOPE)
    retries.state["provenance"] = "unknown"
    retries._save(retries.state)
    res2 = rig.run(ON)
    assert "waits for electronic-circuit observation" in res2
    assert not rig.submissions


@pytest.mark.lua
def test_lua_all_borrowed_cells_rejects_unavailable_requester_sections():
    lua = pytest.importorskip("lupa.lua52").LuaRuntime()
    lua.execute('''
        game = { tick = 111, surfaces = { nauvis = { name = "nauvis", index = 1 } }, forces = { player = { name = "player", index = 1 } } }
        rcon = { print = function(v) answer = v end }
        helpers = { table_to_json = function(t) return encode(t) end }
        local chest = { get_logistic_sections = function() error("unavailable") end }
        game.surfaces.nauvis.find_entities_filtered = function() return { chest } end
    ''')
    lua.globals().encode = lambda t: json.dumps(dict(t.items()))

    def command(text: str) -> str:
        lua.execute(text.removeprefix("/sc "))
        return lua.globals().answer

    with pytest.raises(ValueError):
        recovery.all_borrowed_cells(SimpleNamespace(command=command), *SCOPE)


def test_fast_disabled_loan_rechecks_on_next_tick_without_sleep(disabled_loan_rig, monkeypatch):
    rig = disabled_loan_rig
    monkeypatch.setattr(ab, "is_fast_execution", lambda: True)
    rig.ticks = [273518, 273518]
    assert "producing temporary" in rig.run(OFF)
    assert "observation" in rig.run(ON)
    assert "observation" in rig.run(ON)
    assert not rig.submissions
    rig.ticks = [273550, 273550]
    assert "producing temporary" in rig.run(ON)
    assert len(rig.submissions) == 1
    assert rig.submissions[0][1]["phases"][0]["actions"][0]["logistic_condition"]["constant"] == 18


def test_fast_observations_do_not_bridge_different_units_or_craft_progress():
    loan = _s206153_loan()
    step = MallBootstrapStep("electronic-circuit", 18, 18)
    def sample(tick, unit, crafts):
        return recovery.tracker().previous_poll(
            SCOPE, replace(loan, machine_unit=unit), step, crafts, crafts, tick, tick)
    assert sample(5, 1, 20) == 5
    assert sample(8, 2, 20) == 8
    assert sample(10, 2, 21) == 10
    assert sample(9, 2, 21) == 9
    assert sample(15, 2, 21) == 9


def test_gate_wait_log_identifies_foreign_signal_without_refresh(disabled_loan_rig):
    rig = disabled_loan_rig
    rig.control.update(circuit_enabled=False, logistic_condition=stock_gate("steel-plate", 18))
    assert "observation" in rig.run(OFF)
    assert not rig.submissions
    assert any("target=18" in m and "steel-plate" in m and "mismatch=False" in m
               and "retry_observation=True" in m for m in rig.messages)
