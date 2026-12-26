# Path: tests/test_science_feed_capacity.py | Purpose: Protect physical rate attribution and the funded supplement boundary.
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from orchestrator import science_feed_capacity as capacity, science_feed_selection as selection
from orchestrator.operation_session import receipt
from orchestrator.work_state import WorkStateSignal
from training.laya_clean_runner import ROOT, Settings
from training.laya_research import add_feed_supplements
from training.laya_variants import apply, load_variant

ITEM, PART = 'copper-cable', 'copper-plate'
PORT = [12.5, 3.5, 'east']


def row_and_source():
    def plan(entity, count, **other):
        return {'phases': [{'actions': [dict(entity=entity, **other) for _ in range(count)]}]}

    row = {'sources': {PART: PORT}, 'science_rates': {'electronic-circuit': 6, 'advanced-circuit': 1/3},
           'logistic_target': 40, 'packets': [dict(count=n, plan=plan('assembling-machine-1', n, recipe=ITEM),
                                                  ack='verified') for n in (1, 3)]}
    source = {'manifest': {'plan': plan('electric-furnace', 1), 'endpoint': PORT},
              'sha256': 'owned', 'dispatch_started': True}
    return row, source


def test_one_inherited_furnace_is_not_four_and_stock_target_is_not_a_rate():
    row, source = row_and_source()
    fact = capacity._deficit(ITEM, row, PART, source)
    assert fact['machines'] == 4 and fact['full_input_per_s'] == 4
    assert fact['source_ceiling_per_s'] == .625
    assert fact['required_input_per_s'] == pytest.approx(19/6)
    assert fact['supplement_per_s'] == pytest.approx(19/6 - .625)
    row['science_rates'] = {'other': 100}
    assert capacity._deficit(ITEM, row, PART, source)['supplement_per_s'] == 3  # Three expansion machines
    row['science_rates'] = {'other': 1.25}
    assert capacity._deficit(ITEM, row, PART, source) is None


def test_reject_unbound_unfunded_foreign_or_non_direct_feeds():
    row, source = row_and_source()
    for changes in ({'endpoint': [3.5, 4.5, 'east']}, {'foundation': True}, {'branch_of': 'another'}):
        assert not capacity._deficit(ITEM, row, PART, dict(source, manifest={**source['manifest'], **changes}))
    assert not capacity._deficit(ITEM, row, PART, dict(source, dispatch_started=False))
    row['packets'][-1]['ack'] = None
    assert not capacity._deficit(ITEM, row, PART, source)
    assert capacity.feed_deficits(NS(foundation_plate_trunks_enabled=False)) == []


def test_supplement_requires_same_installed_starved_consumer_and_resumes_only_until_verified(monkeypatch):
    row, source = row_and_source()
    fact = capacity._deficit(ITEM, row, PART, source)
    monkeypatch.setattr(capacity, 'feed_deficits', lambda _: [fact])
    name = 'assembling-machine-1'
    session = NS(acknowledged_science_machines=lambda: {(ITEM, name, (1.5, 2.5))})
    machine = dict(unit_number=1001, recipe=ITEM, name=name, position={'x': 1.5, 'y': 2.5},
                   status='item_ingredient_shortage', missing_solid_ingredients={PART: True})
    current = dict(tick=9000, surface='nauvis', force='player', machines=[machine])

    def offers(results=(), **changes):
        menu = {'options': [], 'needs': []}
        prior = dict(current, tick=8000, machines=[{**machine, **changes}])
        add_feed_supplements(menu, session, current, prior, results)
        return menu['options']

    assert not offers(unit_number=22) and not offers(position={'x': 8, 'y': 0})
    assert not offers(status='full_output') and not offers(status='no_power')
    assert not offers(missing_solid_ingredients={PART: True, 'other': True})
    [option] = offers()
    assert option['features']['starved_machines'] == 1 and option['features']['feed_capacity'] == fact
    assert set(option['params']) == {'item', 'ingredient', 'source_id'}
    fact.update(pending=True, acknowledged=True)
    assert offers(status='working')
    assert not offers([dict(ok=True, operation=option['family'], params=option['params'])])


def test_selection_rebinds_before_reserving_and_delegates_funding_to_existing_operation(monkeypatch):
    row, source = row_and_source()
    fact = capacity._deficit(ITEM, row, PART, source)
    monkeypatch.setattr(capacity, '_bindings', lambda _: [(row, fact)])
    session = NS(client=None, bridge=NS(operation_invocations=NS(require_clear=lambda: None)), emit=None)
    calls = []
    endpoint = (99.5, 7.5, 'south')

    def reserve(client, bridge, surface, force, plate, consumer, *, rate, emit):
        calls.append((surface, force, plate, consumer, rate))
        return endpoint

    monkeypatch.setattr(capacity.trunks, 'endpoint', reserve)
    params = dict(item=ITEM, ingredient=PART, source_id='owned')
    with pytest.raises(WorkStateSignal) as error:
        capacity.advance(session, **dict(params, source_id='changed'))
    assert error.value.code == 'science_feed_binding_changed' and not calls
    monkeypatch.setattr(selection, 'select_feed', lambda *_: None)
    with pytest.raises(WorkStateSignal) as error:
        capacity.advance(session, **params)
    assert error.value.code == 'science_feed_endpoint_wait'
    assert calls == [('nauvis', 'player', PART, ITEM, pytest.approx(19/6 - .625))]
    monkeypatch.setattr(selection, 'select_feed', lambda *args: {'source': args[-1]})
    monkeypatch.setattr(capacity.science, 'advance_science_input_feed', lambda _, source: {
        'ok': True, 'code': 'science_input_verified', 'details': {'source': source}})
    result = receipt('science_feed_capacity', params, capacity.advance(session, **params))
    assert result['details'] == {'source': endpoint, 'feed_capacity': fact}
    assert result['code'] == 'science_input_verified'


def test_variant_is_one_opt_in_on_the_paired_control():
    variants = ROOT / 'docs/rl/laya_variants'
    control, policy, runtime = apply(load_variant(variants / 'ops-dedicated-science-seq-shared-no-scoped-loan-recovery.json'))
    assert not Settings().ops_science_feed_capacity and not control.ops_science_feed_capacity
    assert apply(load_variant(variants / 'ops-science-feed-capacity.json')) == (
        replace(control, ops_science_feed_capacity=True), policy, runtime)
