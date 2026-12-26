# Path: tests/test_mall_outlet_selection.py | Purpose: Keep mall donor eligibility, revalidation and WIP ownership separate from free output space.
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, live_base, mall_outlet, operation_facts
from orchestrator.mall_bootstrap import MallBootstrapLoan
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig, use_session_config
from training.laya_variants import apply, load_variant


LEFT, RIGHT = (33.5, 45.5), (39.5, 45.5)
REQUESTER, BELT = (36.5, 45.5), 'transport-belt'
OPEN = dict(state='open', reason='room_after_hand', machine_unit=3936, requester_unit=3491,
            provider_unit=3935, arm_unit=3931, empty_slots=48)
BLOCKED = dict(state='blocked', reason='held_stack_no_room', machine_unit=3486, requester_unit=3491,
               provider_unit=3489, arm_unit=3487, empty_slots=0, held={'name': BELT, 'count': 1})
ON = OperationSessionConfig(mall_outlet_clearance=True)


def test_only_clearance_setting_differs():
    path = Path(__file__).resolve().parents[1] / 'docs/rl/laya_variants'
    control, *base = apply(load_variant(path / 'ops-sustained-grid-deficit.json'))
    treatment, *others = apply(load_variant(path / 'ops-mall-outlet-clearance.json'))
    assert base == others and not control.ops_mall_outlet_clearance
    assert asdict(treatment) == dict(asdict(control), ops_mall_outlet_clearance=True)
    session = DeterministicSession.__new__(DeterministicSession)
    assert not session.config.mall_outlet_clearance
    session.mall_outlet_clearance_enabled = treatment.ops_mall_outlet_clearance
    assert session.config.mall_outlet_clearance


@pytest.fixture
def twins(monkeypatch):
    # d379 geometry; terminal obstruction is a counterfactual input, not a historical d379 reading.
    entities = {LEFT: 'assembling-machine-1', RIGHT: 'assembling-machine-1', REQUESTER: 'requester-chest',
                (36.5, 44.5): 'passive-provider-chest', (36.5, 46.5): 'passive-provider-chest'}
    client = SimpleNamespace(command=None)
    monkeypatch.setattr(live_base, 'entity_at', lambda c, s, p: {'name': entities[p]})
    monkeypatch.setattr(live_base, 'find_assembler_lines', lambda *_: {BELT: (RIGHT, LEFT)})
    monkeypatch.setattr(live_base, 'available_items', lambda *_: {BELT: 4600})
    monkeypatch.setattr(ab, 'active_bootstrap_loans', lambda *_: [])
    seen = []
    states = [BLOCKED, OPEN]

    def survey(c, s, f, requests):
        assert (c, s, f) == (client, 'nauvis', 'player')
        seen.append(requests)
        return states[:len(requests)]

    monkeypatch.setattr(mall_outlet, 'observe_outlets', survey)
    options = dict(allowed_original_recipes=ab._PIPE_PERMANENT_DONORS, allow_shared_provider=True,
                   require_stocked_original=True)
    def choose(excluded=(), **kw):
        return ab._borrow_free_mall_cell(client, 'nauvis', 'player', 'pipe', (0, 0),
                                         excluded_origins=set(excluded), **options, **kw)
    def start():
        return ab._start_bootstrap_loan(client, object(), 'nauvis', 'player', 'pipe', 100,
                                        (0, 0), lambda *_: None, **options)
    return SimpleNamespace(choose=choose, start=start, states=states, seen=seen, client=client)


def test_other_half_of_same_origin_wins_only_after_verified_block(twins):
    assert twins.choose()[1] == LEFT and twins.seen == []
    facts = []
    with use_session_config(ON), operation_facts.capture(facts.append):
        assert twins.choose(excluded=[(32, 44)]) is None and not twins.seen
        assert twins.choose()[1] == RIGHT
        assert len(twins.seen) == 1
        assert [r['provider'] for r in twins.seen[0]] == [[36.5, 44.5], [36.5, 46.5]]
        assert all(r['requester'] == list(REQUESTER) and r['recipe'] == BELT and r['product'] == 'pipe'
                   for r in twins.seen[0])
        assert [e['reading']['arm_unit'] for e in facts] == [3487, 3931]
        twins.states[0] = OPEN
        assert twins.choose()[1] == LEFT
    assert twins.choose()[1] == LEFT and len(twins.seen) == 2


@pytest.mark.parametrize('failed,code', [(BLOCKED, 'mall_outlet_blocked'),
                                         (dict(state='unknown', reason='read_failed'), 'mall_outlet_unverified')])
def test_no_unverified_fallback_or_yield(twins, monkeypatch, failed, code):
    twins.states[1] = failed
    for name in ('_vacant_mall_half', '_restore_bootstrap_loan', '_submit_bootstrap_loan'):
        monkeypatch.setattr(ab, name, lambda *_a, **_kw: pytest.fail('unexpected handoff'))
    with use_session_config(ON):
        assert twins.choose() is None
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as exc:
            twins.start()
    assert exc.value.code == code and exc.value.details['checked'] == 2


def test_promotion_rechecks_all_four_unit_ids_before_mutation(twins, monkeypatch):
    monkeypatch.setattr(ab, '_bootstrap_loan_stock', lambda *_: ({'pipe': 307}, {'pipe': 307}))
    monkeypatch.setattr(live_base, 'transferable_items', lambda *_: {'pipe': 307})
    monkeypatch.setattr(ab, '_pipe_is_temporary_batch', lambda *_: False)
    monkeypatch.setattr(ab, '_mall_promotion_host_surplus', lambda *_, **kw: (2, 1))
    monkeypatch.setattr(ab, '_submit', lambda *_: pytest.fail('unverified promotion'))
    original = mall_outlet.observe_outlets
    def changed(c, s, f, requests):
        if len(requests) == 2:
            return original(c, s, f, requests)
        q, = requests
        assert q['recipe'] == BELT and q['machine'] == list(RIGHT)
        assert [q[k] for k in ab._OUTLET_UNITS] == [3936, 3491, 3935, 3931]
        return [dict(state='unknown', reason='identity_changed')]
    monkeypatch.setattr(mall_outlet, 'observe_outlets', changed)
    with use_session_config(ON), pytest.raises(ab.ProductionPrerequisiteDeferred) as exc:
        twins.start()
    assert exc.value.code == 'mall_outlet_unverified' and exc.value.details['phase'] == 'promotion'


def test_active_prerequisite_uses_actual_output_and_keeps_loan(twins, monkeypatch):
    monkeypatch.setitem(ab.LINE_RECIPES, "medium-electric-pole", {
        "machine": "assembling-machine-1", "ingredients": ["iron-stick"], "amounts": [2], "product_amount": 1,
    })
    loan = MallBootstrapLoan(BELT, 'medium-electric-pole', 5, 'left', REQUESTER, 'iron-stick',
                             machine_unit=3486, requester_unit=3491).starting_step('iron-stick', 10, 3497, 5, 5)
    monkeypatch.setattr(ab, '_bootstrap_loan_stock', lambda *_: ({}, {}))
    monkeypatch.setattr(live_base, 'transferable_items', lambda *_: {})
    monkeypatch.setattr(ab, '_bootstrap_loan_products_finished', lambda *_: 3497)
    monkeypatch.setattr(ab, '_missing_chemical_ladder_predecessor', lambda *_: None)
    monkeypatch.setattr(ab, '_submit', lambda *_: pytest.fail('WIP modified'))
    monkeypatch.setattr(ab, '_restore_bootstrap_loan', lambda *_a, **_kw: pytest.fail('WIP abandoned'))
    with use_session_config(ON), pytest.raises(ab.ProductionPrerequisiteDeferred) as exc:
        ab._submit_bootstrap_loan(twins.client, object(), 'nauvis', 'player', loan, lambda *_: None)
    assert exc.value.code == 'mall_outlet_blocked' and exc.value.details['phase'] == 'step'
    q, = twins.seen[0]
    assert q['product'] == q['recipe'] == 'iron-stick' and q['amount'] == 2
    assert q['machine_unit'] == 3486 and q['requester_unit'] == 3491


def test_finite_cell_not_retagged_behind_foreign_hand(twins, monkeypatch):
    monkeypatch.setattr(live_base, 'find_line', lambda *a, **kw: SimpleNamespace(machine_positions=[LEFT]))
    monkeypatch.setattr(live_base, 'transferable_items', lambda *_: {'pipe': 359})
    monkeypatch.setattr(live_base, 'requester_logistic_groups', lambda *_: ['mall:pipe:left'])
    monkeypatch.setattr(ab, '_bootstrap_loan_products_finished', lambda *_: 3497)
    monkeypatch.setattr(ab, '_submit', lambda *_: pytest.fail('blocked output tagged as usable'))
    with use_session_config(ON), pytest.raises(ab.ProductionPrerequisiteDeferred) as exc:
        ab._tag_finite_mall_cells(twins.client, object(), 'nauvis', 'player', 'pipe', 366, (0, 0), lambda *_: None)
    assert exc.value.details['phase'] == 'finite_tag'


def test_released_half_precedes_retagging_only_for_an_unrestricted_order(twins, monkeypatch):
    vacant = (0.5, 0.5)
    origin = (0, -1)
    requester, provider = (4.5, .5), (4.5, -.5)
    monkeypatch.setattr(ab, "mall_slot_positions", lambda _: [(origin, "left", vacant)])
    monkeypatch.setattr(live_base, "unset_assemblers_at",
                        lambda *a: {vacant: "assembling-machine-1"} if vacant in a[-1] else {})
    existing = live_base.entity_at
    def read(client, surface, point):
        if point in (requester, provider):
            return {"name": "requester-chest" if point == requester else "passive-provider-chest", "force": "player"}
        return existing(client, surface, point)
    monkeypatch.setattr(live_base, "entity_at", read)
    groups = ["order:right"]
    monkeypatch.setattr(live_base, "requester_logistic_groups", lambda *_: groups)
    def choose(excluded=()):
        return ab._borrow_free_mall_cell(twins.client, "nauvis", "player", "pipe", (0, 0),
                                         allowed_original_recipes=None, allow_shared_provider=True,
                                         require_stocked_original=False, excluded_origins=set(excluded))
    assert choose()[1] == LEFT
    with use_session_config(OperationSessionConfig(released_mall_first=True)):
        assert choose()[1] == vacant
        assert choose([origin])[1] == LEFT
        assert twins.choose()[1] == LEFT
        groups.append("unfinished:left")
        assert choose()[1] == LEFT
