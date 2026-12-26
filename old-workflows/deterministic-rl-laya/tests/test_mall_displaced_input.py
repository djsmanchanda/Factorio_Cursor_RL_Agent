# Path: tests/test_mall_displaced_input.py | Purpose: Prove what a supplier can make before its only logistic outlet changes recipes.
from dataclasses import asdict, replace
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from orchestrator import autonomous_builder as ab, dedicated_science, live_base, mall_control, mall_outlet
from orchestrator import material_reservations, operation_facts
from orchestrator.mall_bootstrap import MallBootstrapLoan, parse_bootstrap_loan_group
from orchestrator.operation_invocations import Invocations
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners.plan_validation import validate_build_plan
from training.laya_variants import apply, load_variant

pytestmark = pytest.mark.deterministic
CABLE, AC, CIRCUIT = 'copper-cable', 'advanced-circuit', 'electronic-circuit'
ON = OperationSessionConfig(mall_displaced_input=True, mall_outlet_clearance=True)
UNITS = (3181, 3186, 3184, 3182)


def test_variant_keeps_outlet_controls_and_policy():
    variants = Path(__file__).resolve().parents[1] / 'docs/rl/laya_variants'
    control, *base = apply(load_variant(variants / 'ops-mall-outlet-clearance.json'))
    treatment, *other = apply(load_variant(variants / 'ops-mall-displaced-input.json'))
    assert base == other and control.ops_mall_outlet_clearance and not control.ops_mall_displaced_input
    assert asdict(treatment) == dict(asdict(control), ops_mall_displaced_input=True)
    session = DeterministicSession.__new__(DeterministicSession)
    assert not session.config.mall_displaced_input
    session.mall_displaced_input_enabled = True
    assert session.config.mall_displaced_input


@pytest.fixture
def rig(tmp_path, monkeypatch):
    output = tmp_path / 'server' / 'script-output'
    journal = Invocations(output, 'episode')
    ledger = material_reservations.MaterialReservationLedger(output, episode_id='episode', surface='nauvis', force='player')
    bridge = NS(episode_id='episode', script_output=output, operation_invocations=journal, build_layout=None)
    loan = MallBootstrapLoan(CABLE, AC, 12, 'left', (36.5, 33.5), CABLE, proposed=True, proposed_outlet=UNITS)
    groups = ['mall:copper-cable:left', 'mall:electronic-circuit:right']
    donor = dict(recipe=CABLE, entity=loan.machine_name, position=list(loan.machine_position), force='player',
                 surface='nauvis', unit_number=3181, requesters=[dict(position=[36.5, 33.5], groups=groups,
                                                                   force='player', unit_number=3186)])
    belt = dict(donor, position=[84.5, 28.5], unit_number=7043, requesters=[])
    packet = dict(count=1, ack='ok', plan={'phases': [{'actions': [dict(entity=loan.machine_name, recipe=CABLE,
                                                               position={'x': 84.5, 'y': 28.5})]}]})
    row = dict(packets=[packet], ports={CIRCUIT: [73.5, 31.5, 'west']})
    reservations = mall_control.reservations_path(output)
    reservations.parent.mkdir(parents=True, exist_ok=True)
    reservations.write_text(json.dumps([dict(name='paired_mall_' + CABLE, tiles=[
        [x, y] for x in range(32, 35) for y in range(32, 35)])]))
    counts = dict(aggregate=100, transferable=0, source_free=0, reachable=0, provider=0, assembler_input=0,
                  assembler_output=0, output_hand=0, requester=100, feeding=0, incoming=3, exclusive_request=False,
                  request_ownership=dict(case='item_absent_from_owned_section', owned_section={'index': 1},
                                         other_sections=[{'index': 2, 'group': groups[1]}]))
    reading = dict(tick=702300, machine_unit=3181, requester_unit=3186, network_id=2, groups=groups, crafting=False,
                   items={CABLE: counts}, status='working', provider_unit=3184, products_finished=1883)
    state = NS(loan=loan, machines=[donor, belt], row=row, counts=counts, reading=reading, ledger=ledger,
               bridge=bridge, reservations=reservations, pending={}, transfer={AC: 11},
               broad={AC: 11, CABLE: 100, CIRCUIT: 40, 'plastic-bar': 50, 'copper-plate': 90},
               seen=[], requests=[], plans=[], facts=[], blocked=False)
    monkeypatch.setattr(ab, '_MATERIAL_RESERVATION_LEDGER', ledger)
    monkeypatch.setattr(material_reservations, '_ACTIVE_LEDGER', ledger)
    monkeypatch.setattr(ab, '_MALL_REFRESH_SIGNATURES', set())
    monkeypatch.setattr(ab, 'MANAGED_INTERMEDIATE_SOURCES', {})
    monkeypatch.setattr(ab, '_BOOTSTRAP_LOAN_PROGRESS_REVISION', 0)
    monkeypatch.setattr(ab, '_BOOTSTRAP_LOAN_CONFIGURATION_REVISION', 0)
    monkeypatch.setattr(ab, '_bootstrap_loan_products_finished', lambda *_: 1883)
    monkeypatch.setattr(ab, '_chemical_capability_started', lambda *_: True)
    monkeypatch.setattr(ab, '_bootstrap_loan_stock', lambda *_: (dict(state.broad), dict(state.broad)))
    monkeypatch.setattr(ab, '_submit', lambda c, b, s, plan, *_: state.plans.append(plan))
    monkeypatch.setattr(live_base, 'transferable_items', lambda *_: state.transfer)
    monkeypatch.setattr(live_base, 'pending_construction_items', lambda *_: state.pending)
    monkeypatch.setattr(live_base, 'mall_gate_survey', lambda *_: state.machines)
    monkeypatch.setattr(dedicated_science, '_ownership', lambda _: {CABLE: dedicated_science._summarize_row(CABLE, row)})

    def command(lua):
        state.seen.append(lua)
        assert 'm.unit_number~=3181' in lua and 'c.unit_number~=3186' in lua
        assert 'p.unit_number~=3184' in lua and 'products_finished~=1883' in lua
        assert 'mall:copper-cable:left' in lua
        if not state.reading:
            return 'UNKNOWN'
        body = json.dumps(state.reading)
        return f'loan-json:{len(body.encode())}:{body}'

    def recheck(_client, _surface, _force, requests):
        request, = requests
        assert tuple(request[k] for k in ab._OUTLET_UNITS) == UNITS
        state.requests.append(request)
        return [dict(state='blocked' if state.blocked else 'open')]

    monkeypatch.setattr(mall_outlet, 'observe_outlets', recheck)

    def submit(config=ON):
        with use_session_config(config), operation_facts.capture(state.facts.append):
            ab._submit_bootstrap_loan(NS(command=command), bridge, 'nauvis', 'player', state.loan,
                                      lambda _: None, reference_point=(0, 0))
        plan = state.plans[-1]
        validate_build_plan(plan)
        section, = next(a for a in plan['phases'][0]['actions'] if a['entity'] == 'requester-chest')['logistic_sections']
        tag = parse_bootstrap_loan_group(section['group'])
        assert tag[:3] == (CABLE, AC, state.loan.target_count) and tag[7] == 1883
        return tag[5:7] + (tag[8],)

    state.submit = submit
    with journal.capture_submissions(journal.begin('produce', {'item': AC}), bridge):
        yield state


@pytest.mark.parametrize('available,stock,target,expected', [
    (0, 11, 12, (CABLE, 4, 2)), (9, 5, 14, (CABLE, 36, 14)), (225, 2, 12, (AC, 12, 10)),
])
def test_only_displaced_ingredient_changes_not_all_wip(rig, available, stock, target, expected):
    rig.transfer.update({CABLE: available, AC: stock})  # No transferable circuits; unrelated stock keeps its old view.
    rig.counts.update(transferable=available, source_free=available, reachable=available, aggregate=100 + available)
    rig.broad.update({CABLE: 100 + available, AC: stock})
    rig.loan = replace(rig.loan, target_count=target)
    assert rig.submit(replace(ON, mall_displaced_input=False)) == (AC, target, target - stock)
    assert not rig.seen and [f['kind'] for f in rig.facts] == ['chemical_ladder_selection', 'mall_outlet_clearance']
    assert rig.submit() == expected
    fact = rig.facts[-2]
    assert fact['kind'] == 'mall_displaced_input' and fact['required'] == 4 * (target - stock)
    assert fact['stock']['requester'] == 100 and fact['owner_available'] == available
    assert fact['tick'] == 702300 and fact['belt_machines'] == 1 and fact['proposed']['recipe'] == expected[0]
    assert rig.requests[-1]['product'] == expected[0] and len(rig.seen) == 1


def test_projects_and_pending_are_charged_once_without_taking_a_hold(rig):
    rig.transfer[CABLE] = 8
    rig.counts.update(transferable=8, source_free=8, reachable=8)
    rig.ledger.declare('foreign', {CABLE: 4}, rig.transfer)
    rig.ledger.declare('paired_mall_' + AC, {CABLE: 2}, rig.transfer)
    rig.pending[CABLE] = 2
    before = rig.ledger.path.read_bytes()
    assert rig.submit() == (CABLE, 10, 1)
    assert rig.facts[-2]['protected'] == 4 and rig.facts[-2]['owner_available'] == 2
    assert rig.ledger.path.read_bytes() == before


@pytest.mark.parametrize('case', ['provider', 'draft', 'unacknowledged', 'alternative', 'foreign', 'no_owner',
                                  'changed', 'changed_provider', 'changed_counter', 'unknown', 'inflight', 'other_network', 'pickup', 'lost_group'])
def test_inconclusive_or_competing_supply_never_invents_a_prerequisite(rig, case):
    if case == 'provider':
        rig.row['ports']['logistic-provider'] = [73.5, 32.5, 'west']
    elif case == 'draft':
        rig.row['logistic_side'] = 'north'
    elif case == 'unacknowledged':
        rig.row['packets'][0]['ack'] = None
    elif case == 'alternative':
        rig.machines.append(dict(rig.machines[0], position=[55.5, 68.5], unit_number=13225))
    elif case == 'foreign':
        rig.bridge.episode_id = 'other'
    elif case == 'no_owner':
        rig.reservations.write_text('[]')
    elif case == 'changed':
        rig.reading['machine_unit'] += 1
    elif case == 'changed_provider':
        rig.reading['provider_unit'] += 1
    elif case == 'changed_counter':
        rig.reading['products_finished'] += 1
    elif case == 'unknown':
        rig.reading = None
    elif case == 'inflight':
        rig.counts['output_hand'] = 1
    elif case == 'other_network':
        rig.reading.pop('network_id')
    elif case == 'pickup':
        rig.counts.update(transferable=2, reachable=2)
        rig.transfer[CABLE] = 2
    elif case == 'lost_group':
        rig.reading['groups'].append('mall-bootstrap:other')
    assert rig.submit() == (AC, 12, 1) and rig.facts[-2]['reason'] != 'make_displaced_input'


def test_actual_prerequisite_outlet_is_still_required(rig):
    rig.blocked = True
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as exc:
        rig.submit()
    assert exc.value.code == 'mall_outlet_blocked' and not rig.plans
    assert rig.requests[0]['product'] == CABLE and rig.requests[0]['amount'] == 2


def test_existing_cable_step_not_repriced(rig):
    rig.broad[CABLE] = 0
    assert rig.submit() == (CABLE, 4, 2) and not rig.seen
    assert [f['kind'] for f in rig.facts] == ['chemical_ladder_selection', 'mall_outlet_clearance']
