# Path: tests/test_laya_feed_report.py | Purpose: Keep dedicated design, native sightings and attributable delivery separate.
import hashlib
import json

import pytest

from orchestrator import dedicated_science as science, science_feed_capacity as capacity, science_feed_readback as readback
from tests.test_science_feed_capacity import ITEM, PART, row_and_source
from tests.test_science_feed_readback import session
from tools import laya_feed_report as report

pytestmark = pytest.mark.deterministic


def test_rate_follows_its_consumer_and_not_a_nearby_branch_or_whole_mall():
    row, source = row_and_source()
    fact = capacity._deficit(ITEM, row, PART, source)
    entry = dict(port=[2.5, 9.5, 'south'], rate=25/24)
    ledger = {PART: {'consumer_ports': {'another': entry}}}

    def budget():
        return capacity.supplement_budget(row, fact, ledger)

    assert budget()['bound_per_s'] == 0 and budget()['design_gap_per_s'] == pytest.approx(61/24)
    ledger[PART]['consumer_ports'][ITEM] = entry
    assert budget()['state'] == 'allocated_only' and budget()['bound_per_s'] is None
    row['supplemental_input'] = dict(ingredient=PART, source=[*entry['port'], 123], ack=None)
    assert budget()['state'] == 'draft' and budget()['design_gap_per_s'] is None
    row['supplemental_input']['ack'] = 'acked'
    assert budget()['allocation_gap_per_s'] == pytest.approx(1.5)
    entry['rate'] = 3
    assert budget()['design_gap_per_s'] == 0
    fact.update(required_input_per_s=4, supplement_per_s=3)
    assert budget()['allocation_gap_per_s'] == 0 and budget()['design_gap_per_s'] == .375
    entry['port'][2] = 'north'
    assert budget()['state'] == 'unbound' and budget()['allocation_gap_per_s'] is None


def test_same_recipe_elsewhere_and_replaced_units_do_not_gain_lifetime_credit():
    a = dict(entity='assembling-machine-1', position={'x': 3.5, 'y': 0.5})
    m = dict(name=a['entity'], position=a['position'], recipe=ITEM, unit_number=84, status='full_output', products_finished=80)
    start = {'machines': [m]}
    mall = dict(m, position={'x': 4.5, 'y': 5.5}, unit_number=87, status='no_power')

    def census(*machines):
        return report._machine(a, start, {'machines': [mall, *machines]}, ITEM)

    assert census()['state'] == census(m, m)['state'] == 'missing_or_ambiguous'
    assert census(dict(m, recipe='other'))['state'] == 'identity_unknown'
    for change in (dict(unit_number=85), dict(products_finished=79)):
        assert census(dict(m, **change))['counter_delta_since_reload'] is None
    actual = census(dict(m, products_finished=99))
    assert actual['status'] == 'full_output' and actual['counter_delta_since_reload'] == 19


@pytest.mark.lua
def test_native_windows_require_verified_baseline_and_bound_request(session):
    query = readback._request(science._load(session)['rows'][ITEM], ITEM)
    a = readback.observe_feed(session, ITEM, run_id='run')
    a.update(event='acknowledged', trigger_tick=999)
    session.client.run('game.tick=1200; machines[1].products_finished=53; machines[1].status=1; machines[1].input=4')
    b = readback.observe_feed(session, ITEM, run_id='run')
    b.update(event='followup', verified_trigger_tick=999, trigger_tick=1199)

    def sample(value, previous=None):
        return report._sample(value, query, 'case', 'run', 1200, previous)

    assert sample(a)[1] is None
    assert sample(b)[0]['window'] is None
    a['event'] = 'verified'
    baseline = sample(a)[1]
    window = sample(b, baseline)[0]['window']
    assert window['crafts'] == 3 and window['ticks'] == 200
    first, full, dark = window['machines']
    assert first == dict(unit=100, arm_unit=200, position=[14.5, 13.5],
                         from_status='item_ingredient_shortage', status='working', crafts=3, crafts_per_s=.9,
                         from_input=0, input=4, from_output=0, output=0)
    assert (full['unit'], full['status'], full['crafts']) == (101, 'full_output', 0)
    assert (dark['unit'], dark['status'], dark['crafts_per_s']) == (102, 'no_power', 0)
    assert sum(m['crafts'] for m in window['machines']) == window['crafts']
    # Never report a partial set of rates across an arm change or counter rollback.
    for changed in (dict(arm_unit=909), dict(crafts=0)):
        replacement = dict(b['machines'][-1], **changed)
        assert sample(dict(b, machines=[*b['machines'][:-1], replacement]), baseline)[0]['window'] is None
    assert sample(dict(b, state='partial'), baseline)[1] is None
    for change in (dict(binding='elsewhere'), dict(run_id='sibling'), dict(tick=1201)):
        with pytest.raises(ValueError):
            sample(dict(b, **change), baseline)
    b['machines'][0]['unit'] = 999
    assert sample(b, baseline)[0]['window'] is None


@pytest.mark.lua
def test_full_endpoints_do_not_prove_continuous_backpressure(session):
    query = readback._request(science._load(session)['rows'][ITEM], ITEM)

    def read(event, prior=None):
        sample = readback.observe_feed(session, ITEM, run_id='run')
        sample.update(event=event, trigger_tick=sample['tick'])
        return report._sample(sample, query, 'case', 'run', 1600, prior)

    _, baseline = read('verified')
    session.client.run('game.tick=1600; machines[2].products_finished=57; machines[2].output=12')
    record, _ = read('followup', baseline)
    m = record['window']['machines'][1]
    assert m['status'] == m['from_status'] == 'full_output'
    assert (m['from_output'], m['output'], m['crafts'], m['crafts_per_s']) == (16, 12, 6, .6)


def test_reload_scope_is_bound_to_prefix_not_just_shared_episode(tmp_path):
    ev = tmp_path / 'evidence'
    ev.mkdir()
    manifest = dict(runtime='disposable_saved_world', production_authority=False,
                    checkpoint_lineage=dict(parent_generation='a', source_sha256='same'))
    raw = json.dumps(dict(generation='a', world_sha256='same', status='passed', ownership_reconstructed=True,
                          loaded_tick=10, origin_episode='case')).encode()
    facts = dict(surface='nauvis', force='player', tick=20)
    prefix = dict(facts=facts, job=tmp_path.name, tick=20, reload_sha256=hashlib.sha256(raw).hexdigest(),
                  ancestor_source_sha256='same')
    (tmp_path / 'initial-state.json').write_text(json.dumps(dict(facts, tick=10)))
    (ev / 'reload-receipt.json').write_bytes(raw)
    (tmp_path / 'manifest.json').write_text(json.dumps(manifest))
    for change in (dict(job='other'), dict(reload_sha256='other'), dict(tick=9), dict(facts=dict(facts, force='enemy'))):
        (ev / 'terminal-prefix.json').write_text(json.dumps(dict(prefix, **change)))
        with pytest.raises(ValueError):
            report._scope(tmp_path)
    (ev / 'terminal-prefix.json').write_text(json.dumps(prefix))
    assert report._scope(tmp_path)[0] == 'case'
    (tmp_path / 'manifest.json').write_text(json.dumps(dict(manifest, production_authority=True)))
    with pytest.raises(ValueError):
        report._scope(tmp_path)


def test_mixed_or_missing_decisions_are_not_an_empty_survey():
    d = dict(index=0, tick=10, run_id='run', outcome={}, state=dict(observation_digest={}))
    for rows in ([], [dict(d, index=1)], [d, dict(d, index=1, run_id='other')], [dict(d, tick=30)]):
        with pytest.raises(ValueError):
            report._journal(rows, {}, {}, 'case', 'run', 10, 20)
