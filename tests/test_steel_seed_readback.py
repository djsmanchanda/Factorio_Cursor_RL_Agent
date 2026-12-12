# Path: tests/test_steel_seed_readback.py | Purpose: Protect steel seed attribution across exhaustion, stock buffering, sidecars and resets.
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from orchestrator import steel_seed_readback as diagnostic, live_base
from orchestrator.material_reservations import MaterialReservationLedger
from orchestrator.operation_invocations import Invocations
from planners.steel_bootstrap import steel_seed
from training.laya_variants import load_variant, apply


@pytest.fixture
def seed(tmp_path, monkeypatch):
    out = tmp_path / 'server' / 'script-output'
    ledger = MaterialReservationLedger(out, episode_id='carried', surface='nauvis', force='player')
    monkeypatch.setattr(diagnostic, 'active_material_ledger', lambda: ledger)
    journal = Invocations(out, 'carried')
    bridge = NS(episode_id='carried', operation_invocations=journal, script_output=out)
    session = NS(bridge=bridge, invocations=journal, episode_id='carried', script_output=out, client=None)
    path = ledger.path.with_suffix('.steel-seed.json')
    path.parent.mkdir(parents=True)
    plan = dict(steel_seed((17.5, -4.5), 'east', mined=True), surface='nauvis', force='player')
    path.write_text(json.dumps(plan))
    record = journal.begin('steel', {})
    ack = dict(ok=True, tick=100, failed_placements=0, recipe_failures=0)
    record.update(finished=True, submissions=[dict(authorization={}, plan=plan, report=ack, dispatch='returned', receipt='')])
    journal.save(record)
    rows = []
    for unit, action in enumerate(plan['phases'][0]['actions'], 1):
        name = action['entity']
        kind = {'electric-mining-drill': 'mining-drill', 'electric-furnace': 'furnace',
                'passive-provider-chest': 'logistic-container'}.get(name, name)
        fields = dict(deconstructing=False, energy=5000, active=True, electric_network_id=3)
        reads = dict(recipe='absent', lifetime_crafts='absent')
        status = 'normal'
        if kind == 'mining-drill':
            fields.update(mining_area=[[15, -7], [20, -2]], resources_in_mining_area={}, drop_position=[19.5, -4.5])
            reads['mining_target'] = 'absent'
            status = 'no_minable_resources'
        if kind == 'furnace':
            fields.update(lifetime_crafts=300, input={} if unit == 2 else [{'name': 'iron-plate', 'count': 4}], output={})
            status = 'no_ingredients'
        if kind == 'inserter':
            fields.update(hand={'count': 0}, drop_position=[1, 2], pickup_position=[2, 2])
        if kind == 'logistic-container':
            fields.update(contents=[dict(name='steel-plate', count=169)])
        reads.update(dict.fromkeys(fields, 'value'))
        target = dict(name=name, position=action['position'])
        rows.append(dict(expected=target, **target, found=True, type=kind, status=status, unit=unit,
                         errors={}, reads=reads, **fields))
    reply = dict(tick=110, surface='nauvis', force='player', surface_index=1, force_index=1, entities=rows)
    queries = []
    def query(_, lua):
        queries.append(lua)
        return json.dumps(reply)
    monkeypatch.setattr(live_base, '_sc', query)
    monitor = diagnostic.SteelSeedMonitor()
    return NS(sample=lambda: monitor.sample(session, 105), record=record, session=session, ledger=ledger,
              journal=journal, path=path, queries=queries, reply=reply, rows=rows, mine=rows[0], furnace=rows[4])


def test_exhaustion_is_local_not_a_claim_of_delivery_or_absent_hardware(seed):
    first = seed.sample()
    assert first['mine']['state'] == 'exhausted' and first['steel']['input'] == 4
    assert first['steel']['recipe'] is None and first['steel']['counter'] == 300
    assert first['identity']['operation_id'] == seed.record['operation_id']
    assert len(seed.queries) == 1 and 'area=area' in seed.queries[0]
    seed.reply['tick'] += 500
    seed.rows[6]['contents'][0]['count'] += 37
    later = seed.sample()
    assert later['interval'] == dict(from_tick=110, counter_deltas={'iron': 0, 'steel': 0}, provider_net=37,
                                     exhausted_both=True)
    assert later['delivery'] == 'unknown'
    assert len(seed.queries) == 2 and not seed.ledger.path.exists()


def test_working_with_same_four_plates_is_not_a_dry_seed(seed):
    seed.mine.update(status='working', resources_in_mining_area=[{'name': 'iron-ore', 'amount': 2142}])
    seed.furnace.update(status='working', recipe='steel-plate')
    seed.furnace['reads']['recipe'] = 'value'
    result = seed.sample()
    assert result['mine']['state'] == 'ore_present' and result['steel']['input'] == 4
    assert result['steel']['status'] == 'working' and result['mine']['iron_ore'] == 2142


@pytest.mark.parametrize('field', ['mining_area', 'mining_target', 'resources_in_mining_area'])
def test_failed_census_never_qualifies_or_bridges_two_intervals(seed, field):
    seed.sample()
    mine = seed.mine
    original = json.dumps(mine)
    mine['reads'][field] = 'error'
    mine['errors'][field] = 'unsupported'
    mine.pop(field, None)
    seed.reply['tick'] += 1
    partial = seed.sample()
    assert partial['mine']['state'] == 'unknown' and 'interval' not in partial
    seed.rows[0] = json.loads(original)
    seed.reply['tick'] += 500
    assert 'interval' not in seed.sample()


@pytest.mark.parametrize('case', ['no_power', 'foreign_ore', 'mixed', 'invalid_count', 'target'])
def test_empty_or_mixed_drill_is_not_a_complete_exhaustion_read(seed, case):
    if case == 'no_power':
        seed.mine['status'] = 'no_power'
    elif case == 'target':
        seed.mine['mining_target'] = dict(name='iron-ore', amount=1)
        seed.mine['reads']['mining_target'] = 'value'
    else:
        seed.mine['resources_in_mining_area'] = ([dict(name='iron-ore', amount=4)] if case == 'mixed' else []) + [
            dict(name='iron-ore', amount=True) if case == 'invalid_count' else dict(name='copper-ore', amount=3)]
    assert seed.sample()['mine']['state'] == 'unknown'


@pytest.mark.parametrize('case', ['unbound', 'wrong_scope', 'duplicate', 'failed_ack', 'edited', 'uncertain'])
def test_no_query_without_owned_episode_and_exact_constructor_ack(seed, case):
    submission, = seed.record['submissions']
    if case == 'unbound':
        seed.session.episode_id = 'elsewhere'
    elif case == 'wrong_scope':
        seed.ledger.force = 'ally'
    elif case == 'duplicate':
        seed.record['submissions'].append(submission.copy())
    elif case == 'failed_ack':
        submission['report']['failed_placements'] = 2
    elif case == 'edited':
        seed.path.write_text(json.dumps(dict(steel_seed((16.5, -4.5), 'east', mined=True), surface='nauvis', force='player')))
    else:
        submission['dispatch'] = 'uncertain'
    seed.journal.save(seed.record)
    assert seed.sample()['state'] == 'unknown' and not seed.queries


@pytest.mark.parametrize('case', ['stale', 'clock', 'duplicate', 'new_unit', 'reset', 'retiring', 'missing', 'wrong_recipe'])
def test_no_stale_or_cross_unit_progress(seed, case):
    seed.sample()
    seed.reply['tick'] += 100
    if case in ('stale', 'clock'):
        seed.reply['tick'] = 104 if case == 'stale' else 110
    elif case in ('duplicate', 'new_unit'):
        seed.furnace['unit'] = 2 if case == 'duplicate' else 15
    elif case == 'reset':
        seed.furnace['lifetime_crafts'] = 0
    elif case == 'retiring':
        seed.furnace['deconstructing'] = True
    elif case == 'missing':
        seed.furnace['found'] = False
    else:
        seed.furnace['recipe'] = 'iron-plate'
        seed.furnace['reads']['recipe'] = 'value'
    assert 'interval' not in seed.sample()


def test_variant_only_adds_diagnostics():
    path = Path('docs/rl/laya_variants')
    baseline, policy, runtime = apply(load_variant(path / 'ops-science-project-demand.json'))
    assert not baseline.ops_steel_seed_readback
    assert (replace(baseline, ops_steel_seed_readback=True), policy, runtime) == apply(load_variant(path / 'ops-steel-seed-readback.json'))
