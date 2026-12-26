# Path: tests/test_mall_donor_gate.py | Purpose: Prove temporary mall loans restore the exact borrowed machine's cap.
from dataclasses import asdict, replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, live_base, mall_construction, mall_control
from orchestrator.mall_bootstrap import (MallBootstrapLoan, MallBootstrapStep, parse_bootstrap_loan_group,
                                         parse_bootstrap_loan_record)
from orchestrator.mall_donor_gate import original_limit
from orchestrator.operation_invocations import Invocations, ReadbackRequired
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners.fluid_machine_settings import complete_fluid_mirroring_settings
from planners.mall_layout import recipe_group_name
from planners.plan_validation import validate_build_plan
from planners.stock_gating import stock_gate
from training.laya_variants import apply, load_variant

pytestmark = [pytest.mark.deterministic, pytest.mark.fast]
BELT = 'transport-belt'
ON = OperationSessionConfig(mall_donor_gate=True)
SCOPE = ('nauvis', 'player')


def test_only_donor_gate_setting_differs():
    path = Path(__file__).resolve().parents[1] / 'docs/rl/laya_variants'
    control, *base = apply(load_variant(path / 'ops-sustained-grid-deficit.json'))
    treatment, *others = apply(load_variant(path / 'ops-mall-donor-gate.json'))
    assert base == others and not control.ops_mall_donor_gate
    assert asdict(treatment) == dict(asdict(control), ops_mall_donor_gate=True)
    session = DeterministicSession.__new__(DeterministicSession)
    assert not session.config.mall_donor_gate
    session.mall_donor_gate_enabled = treatment.ops_mall_donor_gate
    assert session.config.mall_donor_gate


@pytest.fixture
def rig(monkeypatch, tmp_path):
    monkeypatch.setitem(ab.LINE_RECIPES, 'splitter', dict(machine='assembling-machine-1', craft_time=1,
                        ingredients=['electronic-circuit', 'iron-plate', BELT], amounts=[5, 5, 4]))
    for key in ('_MALL_STOCK_GATE_FLOORS', '_RAISED_STOCK_GATE_FLOORS', '_MALL_ITEM_PROVIDER_LIMITS',
                'MANAGED_INTERMEDIATE_SOURCES'):
        monkeypatch.setattr(ab, key, {})
    monkeypatch.setattr(ab, '_MALL_REFRESH_SIGNATURES', set())
    monkeypatch.setattr(ab, '_BOOTSTRAP_LOAN_CONFIGURATION_REVISION', 0)
    monkeypatch.setattr(ab, '_BOOTSTRAP_LOAN_PROGRESS_REVISION', 0)
    monkeypatch.setattr(ab, '_bootstrap_loan_stock', lambda *_: ({}, {}))
    monkeypatch.setattr(live_base, 'transferable_items', lambda *_: {})
    monkeypatch.setattr(ab, '_bootstrap_loan_products_finished', lambda *_: 381)
    monkeypatch.setattr(ab, '_missing_chemical_ladder_predecessor', lambda *_: None)
    monkeypatch.setattr(ab, 'mall_slot_uses_shared_provider', lambda *_: True)
    client = SimpleNamespace(command=lambda _: '{"loan_input_recovery":1,"configuration_preconditions":1}')
    state = SimpleNamespace(steps=[], readings=[], emit=lambda _: None, client=client,
                            ack=dict(ok=True, tick=678512, failed_placements=0, recipe_failures=0))
    journal = Invocations(tmp_path, 'episode')
    bridge = state.bridge = SimpleNamespace(operation_invocations=journal, episode_id='episode', script_output=tmp_path,
                                            build_layout=lambda auth, plan: state.ack)
    record = state.record = journal.begin('produce', {})

    def submit(_, b, surface, plan, name, emit):
        plan = complete_fluid_mirroring_settings(plan)
        validate_build_plan(plan)
        state.steps.append(plan['phases'][0]['actions'])
        return b.build_layout({}, plan)

    monkeypatch.setattr(ab, '_submit', submit)
    monkeypatch.setattr(mall_construction, 'survey_mall_cell', lambda *a, **kw: state.readings.pop(0))

    def borrow(*, engine=False, same=False, changes=None, enabled=True):
        if engine:
            original, unit, requester, position, side, target, cap = 'engine-unit', 10871, 10393, (58.5, 45.5), 'right', 'advanced-circuit', 1
        else:
            original, unit, requester, position, side, target, cap = BELT, 3486, 3491, (36.5, 45.5), 'left', 'splitter', 206
        loan = MallBootstrapLoan(original, target, 4, side, position, original, proposed=True)
        owner = 'paired_mall_' + original
        cell = dict(unit_number=unit, requester_unit_number=requester, position=loan.machine_position,
                    requester_position=position, surface='nauvis', force='player', entity=loan.machine_name,
                    recipe=original, side=side, circuit_enabled=False, gate=stock_gate(original, cap),
                    groups=[recipe_group_name(original, side), 'mall:pipe:left' if engine else 'mall:transport-belt:right'],
                    standing=True, owner=owner, reservation_owners=[owner], loaned=False, anchor=False)
        cell.update(changes or {})
        monkeypatch.setattr(mall_control, 'observe_cells', lambda *_: [cell])
        step = MallBootstrapStep(original if same else target, 274 if same else 4, 4)
        monkeypatch.setattr(ab, '_bootstrap_loan_step_decision', lambda *a, **kw: (loan, False, False, 4, step))
        with use_session_config(ON if enabled else OperationSessionConfig()), journal.capture_submissions(record, bridge):
            ab._submit_bootstrap_loan(client, bridge, *SCOPE, loan, state.emit, reference_point=(0, 0))
        actions = state.steps[-1]
        chest = next(a for a in actions if a['entity'] == 'requester-chest')
        tag = chest['logistic_sections'][0]['group']
        if chest.get('stamp_loan_baseline'):  # One additional native craft before configuration.
            tag = tag.replace(':381:', ':382:')
        halves = ['-', '-']
        halves[int(side == 'right')] = f'{loan.machine_name},{step.recipe},{unit}'
        return parse_bootstrap_loan_record('|'.join([tag, *map(str, position), *halves, 'active', str(requester)]))

    def restore(loan, expect):
        chest = dict(unit_number=loan.requester_unit, groups=[loan.live_group])
        state.readings.extend([({'unit_number': loan.machine_unit, 'gate': False, 'recipe': '', 'circuit_enabled': False}, chest),
                               (dict(unit_number=loan.machine_unit, recipe=loan.original_recipe, circuit_enabled=False,
                                     gate=stock_gate(loan.original_recipe, expect)),
                                dict(chest, groups=[loan.live_group, recipe_group_name(loan.original_recipe, loan.side)]))])
        ab._restore_bootstrap_loan(client, bridge, *SCOPE, loan, state.emit, reason='bill met')

    state.borrow, state.restore = borrow, restore
    return state


@pytest.mark.parametrize('engine,floor,raised,expected', [(False, None, 0, 206), (True, None, 0, 1),
                                                        (False, 368, 0, 368), (False, 100, 0, 100),
                                                        (False, None, 429, 429)])
def test_exact_donor_after_reopen_never_seeds_item_floor(rig, engine, floor, raised, expected):
    loan = rig.borrow(engine=engine)
    assert loan.donor_receipt == rig.record['operation_id'] + '.0'
    assert loan.step_baseline_finished == 382 and not loan.completed_step_targets
    assert rig.steps[0][0]['configuration_preconditions']['unit_number'] == loan.machine_unit
    key = (*SCOPE, loan.original_recipe)
    if floor:
        ab._MALL_STOCK_GATE_FLOORS[key] = floor
    ab._RAISED_STOCK_GATE_FLOORS[key] = raised
    rig.bridge.operation_invocations = Invocations(rig.bridge.script_output, 'episode')
    rig.restore(loan, expected)
    borrow, release, restore, ack = rig.steps
    assert release[0]['release_cell']['machine_unit'] == loan.machine_unit
    assert restore[0]['configuration_preconditions']['requester']['unit_number'] == loan.requester_unit
    assert restore[0]['logistic_condition'] == stock_gate(loan.original_recipe, expected)
    assert ack[0]['release_cell']['acknowledge'] and not rig.readings
    assert ab._MALL_STOCK_GATE_FLOORS.get(key) == floor


def test_same_recipe_step_credits_spare_phase_and_same_turn_return(rig):
    loan = rig.borrow(same=True)
    machine, chest, _ = rig.steps[0]
    assert machine['recipe'] == BELT and 'stamp_loan_baseline' not in chest
    assert machine['configuration_preconditions']['logistic_condition'] == stock_gate(BELT, 206)
    assert machine['logistic_condition'] == stock_gate(BELT, 274)
    second = loan.credit_completed_step(BELT, 274).starting_step('splitter', 4, 399, 2, 0)
    active = parse_bootstrap_loan_record(second.group + '|36.5|45.5|assembling-machine-1,splitter,3486|-|active|3491')
    assert active.donor_receipt == loan.donor_receipt and active.completed_step_targets == ((BELT, 274),)
    with rig.bridge.operation_invocations.capture_submissions(rig.record, rig.bridge):
        rig.restore(active, 206)
    assert len(rig.record['submissions']) == 4


@pytest.mark.parametrize('changes', [dict(owner=None), dict(standing=False), dict(circuit_enabled=True),
                                     dict(groups=['mall:transport-belt:right']), dict(anchor=True), dict(gate=None),
                                     dict(gate={'signal': BELT, 'comparator': '<', 'constant': True}),
                                     dict(gate=stock_gate('pipe', 206))])
def test_unverified_donor_never_reconfigured(rig, changes):
    with pytest.raises(ab.ProductionPrerequisiteDeferred, match='verified standing donor'):
        rig.borrow(changes=changes)
    assert not rig.steps


def test_no_implicit_gate_on_untagged_or_ungated_donor(rig):
    for loan in [rig.borrow(enabled=False), rig.borrow(changes={'gate': False})]:
        assert not loan.donor_receipt and '~g' not in loan.group
    assert all('configuration_preconditions' not in actions[0] for actions in rig.steps)


def test_mixed_or_regressed_marker_and_stale_unit_do_not_authorize_release(rig):
    loan = rig.borrow()
    for drift in [dict(machine_unit=3936), dict(requester_unit=1), dict(current_recipe='pipe'),
                  dict(observed_group=loan.group.replace(':382:', ':380:')), dict(target_count=5)]:
        with pytest.raises(ab.ProductionPrerequisiteDeferred):
            rig.restore(replace(loan, **drift), 206)
    assert len(rig.steps) == 1
    broken = loan.live_group + 'x'
    assert parse_bootstrap_loan_group(broken) is None
    with pytest.raises(ValueError, match='Malformed mall donor'):
        parse_bootstrap_loan_record(broken + '|36.5|45.5|assembling-machine-1,splitter,3486|-|active|3491')


def test_uncertain_or_missing_receipt_does_not_transfer_ownership(rig):
    rig.ack['ok'] = False
    loan = rig.borrow()
    journal = rig.bridge.operation_invocations
    assert original_limit(rig.bridge, *SCOPE, loan) is None
    assert journal.acknowledged_submission(rig.record['operation_id'] + '.1') is None
    assert journal.acknowledged_submission('../other.0') is None
    rig.record['submissions'][0]['dispatch'] = 'uncertain'
    journal.save(rig.record)
    with pytest.raises(ReadbackRequired):
        rig.restore(loan, 206)
    assert len(rig.steps) == 1


def test_incorrect_native_readback_keeps_marker_until_confirmed(rig):
    loan = rig.borrow()
    with pytest.raises(ab.ProductionPrerequisiteDeferred, match='retaining loan marker'):
        rig.restore(loan, 248)  # The other half's real cap does not prove this half's return.
    assert len(rig.steps) == 3
    rig.restore(replace(loan, releasing=True, current_recipe=BELT), 206)
    assert len(rig.steps) == 5 and rig.steps[-1][0]['release_cell']['acknowledge']
