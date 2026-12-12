# Path: tests/test_funded_compact_seed.py | Purpose: Separate finite, paid requester startup from an unverified perpetual source.
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from orchestrator import autonomous_builder as ab, live_base, mall_builder, mall_seed, operation_facts
from orchestrator.material_reservations import CompactCellClaim, MaterialReservationLedger
from orchestrator.operation_invocations import Invocations
from orchestrator.operation_session import DeterministicSession
from training.laya_variants import load_variant, apply


POLE, STEEL = 'medium-electric-pole', 'steel-plate'
MACHINE, OWNER = 'assembling-machine-1', 'paired_mall_' + POLE
CABLE, STICKS = 'copper-cable', 'iron-stick'
SCOPE = 'nauvis', 'player'
FIRST = {CABLE: 2, STICKS: 4, STEEL: 2}
HARDWARE = {MACHINE: 1, 'inserter': 2, 'passive-provider-chest': 1}
SPEC = dict(machine=MACHINE, ingredients=list(FIRST), amounts=list(FIRST.values()), craft_time=.5)


@pytest.fixture
def seed(tmp_path, monkeypatch):
    # OWNER 99605 d287. The neighbouring left half owns the shared requester.
    output = tmp_path / 'server' / 'script-output'
    ledger = MaterialReservationLedger(output, episode_id='one', surface='nauvis', force='player')
    journal = Invocations(output, 'one')
    bridge = NS(script_output=output, episode_id='one', operation_invocations=journal, build_layout=None)
    client = NS(command=None)
    stock = {**HARDWARE, CABLE: 267, STICKS: 55, STEEL: 340, POLE: 10}
    pending = {}
    ledger.declare('engine', {STEEL: 1}, stock)
    project = ledger.declare(OWNER, {**FIRST, **HARDWARE}, stock, target_item=POLE, priority=100,
                             hold_until_producing=True, compact_cell=CompactCellClaim(((54, 68), 'right')),
                             first_craft=FIRST)
    monkeypatch.setattr(mall_seed, 'active_material_ledger', lambda: ledger)
    monkeypatch.setattr(live_base, 'transferable_items', lambda *_: stock)
    monkeypatch.setattr(live_base, 'pending_construction_items', lambda *_: pending)
    monkeypatch.setitem(ab.LINE_RECIPES, POLE, SPEC)
    args = (client, bridge, *SCOPE, POLE, project, 11, SPEC, 15, .2)
    with journal.capture_submissions(journal.begin('produce', {'item': POLE, 'stock_target': 11}), bridge):
        yield NS(ledger=ledger, bridge=bridge, stock=stock, pending=pending, args=args, project=project)


def test_draw_includes_hardware_and_refill_no_double_debit_or_global_hold(seed):
    before = seed.ledger.path.read_bytes()
    seed.stock.update({STICKS: 12, STEEL: 7, CABLE: 6})
    bill = mall_seed.preview(*seed.args)
    assert bill['crafts'] == 1 and bill['multiplier'] == 2
    assert bill['required'] == {**HARDWARE, CABLE: 6, STICKS: 12, STEEL: 6}
    assert seed.ledger.path.read_bytes() == before
    seed.stock[STEEL] -= 1  # six on hand but one belongs to the engine
    assert mall_seed.preview(*seed.args) is None
    seed.stock[STEEL] += 1
    seed.pending[STICKS] = 1
    assert mall_seed.preview(*seed.args) is None


@pytest.mark.parametrize('case', ['replaced', 'paid', 'scope', 'satisfied', 'debt', 'hardware', 'ingredients', 'changed'])
def test_changed_commitments_fail_before_dispatch(seed, case):
    guard = mall_seed.dispatch_check(seed.args, mall_seed.preview(*seed.args), [STEEL])
    guard()
    if case == 'replaced':
        seed.ledger.projects[OWNER] = replace(seed.project, revision=seed.project.revision + 1)
    elif case == 'paid':
        seed.ledger.begin_compact_dispatch(OWNER)
    elif case == 'scope':
        seed.bridge.episode_id = 'other'
    elif case == 'satisfied':
        seed.stock[POLE] = 11
    elif case == 'debt':
        seed.pending[POLE] = 1
    elif case == 'hardware':
        seed.pending[MACHINE] = 1
    elif case == 'ingredients':
        seed.pending[STEEL] = 335
    else:
        seed.stock[POLE] = 9
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as exc:
        guard()
    assert exc.value.details['reason'] == 'finite_input_bill_changed'


def test_only_complete_new_paired_claims_can_use_stock(seed):
    for changes in [dict(state='constructing'), dict(first_craft={}), dict(reserved=HARDWARE),
                    dict(compact_cell=CompactCellClaim(((54, 68), 'bottom'))),
                    dict(compact_cell=CompactCellClaim(((54, 68), 'north'))),
                    dict(compact_cell=CompactCellClaim(((54, 68), 'right'), demand_slot=True))]:
        p = replace(seed.project, **changes)
        seed.ledger.projects[OWNER] = p
        assert mall_seed.preview(*seed.args[:5], p, *seed.args[6:]) is None


@pytest.mark.parametrize('case', ['finite', 'standing', 'short', 'backed', 'raised', 'no_contract'])
def test_only_a_funded_selected_startup_defers_standing_steel(seed, monkeypatch, case):
    plan = ab._LinePlan(None, SPEC, 11, 11, False, 15, 0, False, None, False, False)
    if case == 'short':
        seed.stock[STICKS] = 11
    if case == 'no_contract':
        seed.bridge.episode_id = 'different'
    calls, boundaries, facts = [], [], []
    monkeypatch.setattr(ab, '_independent_mall_ready', lambda *_: True)
    monkeypatch.setattr(ab, '_quad_bootstrap_mall_enabled', lambda *_: False)
    monkeypatch.setattr(ab, '_transferable_or_available_stock', lambda *_: seed.stock)
    monkeypatch.setattr(ab, '_has_producer', lambda *args: case == 'backed' or args[-1] != STEEL)
    monkeypatch.setattr(ab, '_metal_starter_transition_complete', lambda *_: True)
    monkeypatch.setattr(ab, '_power_generation_capability_started', lambda *_: True)
    monkeypatch.setattr(ab, 'ensure_produced', lambda *args, **kw: calls.append((args[4], kw['stock_target'])))
    monkeypatch.setattr(ab, 'MANAGED_INTERMEDIATE_SOURCES', {})
    monkeypatch.setattr(ab, 'UNBACKED_DRAWS', set())

    def build(*args, **kw):
        assert args[5] == {} and kw['required_allocation'] == ((54, 68), 'right')
        assert kw['reservation_owner'] == OWNER and kw['stock_gate_target'] == 11
        if case == 'finite':
            kw['seed_guard']()
        else:
            assert 'seed_guard' not in kw
        boundaries.append(kw['request_multiplier_override'])

    monkeypatch.setattr(ab, 'build_compact_mall_stage', build)
    with operation_facts.capture(facts.append):
        ab._build_assembled_stage(*seed.args[:5], (0, 0), lambda _: None, plan, None, upgrade_bootstrap=False,
                                  stock_gate_target=12 if case == 'raised' else 11, compact_project=seed.project,
                                  finite_target=None if case == 'standing' else 11)
    if case == 'finite':
        assert not calls and boundaries == [2] and ab.UNBACKED_DRAWS == {STEEL}
        assert [e['phase'] for e in facts] == ['planning', 'dispatch'] and facts[1]['verified']
        assert all(e['unbacked'] == [STEEL] for e in facts)
    elif case == 'backed':
        assert not facts and not calls and boundaries == [15]
    else:
        assert not boundaries and not facts and calls == [(STEEL, 2)]
    assert STEEL not in ab.MANAGED_INTERMEDIATE_SOURCES


def test_finite_draw_is_opt_in_and_facts_escape_the_operation(tmp_path):
    variants = Path('docs/rl/laya_variants')
    ctrl, policy, runtime = apply(load_variant(variants / 'ops-science-project-demand.json'))
    assert not ctrl.ops_funded_compact_seed
    assert apply(load_variant(variants / 'ops-funded-compact-seed.json')) == (
        replace(ctrl, ops_funded_compact_seed=True), policy, runtime)
    session = DeterministicSession.__new__(DeterministicSession)
    session.invocations = Invocations(tmp_path, 'ep')
    session.bridge = NS(build_layout=None)
    session._maintain_mall = lambda: None
    session._operations = lambda: {'produce': lambda **_: operation_facts.record('funded_compact_seed', target=11)}
    for enabled in (False, True):
        session.funded_compact_seed_enabled = enabled
        assert session.config.funded_compact_seed is enabled
        result = session.run('produce', item=POLE, stock_target=11)
        record = json.loads((session.invocations.directory / (result['operation_id']+'.json')).read_text())
        assert record.get('facts', []) == ([dict(kind='funded_compact_seed', target=11)] if enabled else [])
        assert result['code'] == 'prerequisite_advanced' and not result['ok']


def test_changed_seed_cost_cannot_cross_the_real_submission_fence(seed, monkeypatch):
    from orchestrator import construction_coverage as cc
    proof = mall_seed.preview(*seed.args)
    guard = mall_seed.dispatch_check(seed.args, proof, [STEEL])
    monkeypatch.setattr(cc, 'active_material_ledger', lambda: seed.ledger)
    monkeypatch.setattr(cc, 'clear_plan_clutter', lambda *_: None)
    monkeypatch.setattr(cc, 'relocate_obstructing_poles', lambda *_a, **_k: None)
    monkeypatch.setattr(cc.live_base, 'pending_construction_items', lambda *_a, **_k: seed.pending)
    monkeypatch.setattr(cc.live_base, 'plan_construction_status', lambda *_: {'remaining': HARDWARE})
    monkeypatch.setattr(seed.bridge, 'build_layout', lambda *_: pytest.fail('stale seed submitted'))
    plan = {'surface': 'nauvis', 'force': 'player', 'phases': [{'name': OWNER, 'actions': [
        {'entity': MACHINE, 'action_type': 'place_ghost', 'position': {'x': 61.5, 'y': 69.5}}]}]}
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as exc:
        cc._submit(seed.args[0], seed.bridge, 'nauvis', plan, OWNER, lambda _: None,
                   reservation_owner=OWNER, require_funded=True, pre_dispatch=guard,
                   stage_coverage=lambda: seed.pending.update({STICKS: 50}))
    assert exc.value.details['reason'] == 'finite_input_bill_changed'
    assert not seed.ledger.projects[OWNER].compact_cell.dispatch_started


def test_output_gate_and_other_requester_section_survive_window_change(seed, monkeypatch):
    from planners import mall_layout
    monkeypatch.setitem(mall_layout.MACHINE_SPEEDS, MACHINE, .5)
    monkeypatch.setitem(mall_builder.ITEM_STACK_SIZES, POLE, 50)
    proof = mall_seed.preview(*seed.args)
    assert proof is not None
    plan = mall_builder._paired_mall_plan(POLE, (0, 0), seed.project.compact_cell.allocation,
            machine_name=MACHINE, stock_target=11, stock_gate_target=11, request_multiplier_override=proof['multiplier'])
    actions = {a['entity']: a for a in plan['phases'][0]['actions']}
    assert actions[MACHINE]['logistic_condition'] == {'signal': POLE, 'constant': 11, 'comparator': '<'}
    chest = actions['requester-chest']
    assert 'mall:underground-belt:left' not in chest['clear_logistic_groups']
    section, = chest['logistic_sections']
    assert section['group'] == 'mall:medium-electric-pole:right'
    assert {r['name']: section['multiplier'] * r['count'] for r in section['requests']} == {
        STICKS: 8, CABLE: 4, STEEL: 4}
