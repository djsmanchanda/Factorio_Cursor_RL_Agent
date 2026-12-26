# Path: tests/test_science_provider_finish.py | Purpose: Exercise funded tap continuation after a standing mall result.
import copy
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from orchestrator import dedicated_science as science, live_base, science_provider_finish as tap
from orchestrator.operation_invocations import Invocations, ReadbackRequired
from orchestrator.operation_session import receipt
from orchestrator.work_state import WorkStateSignal
from planners.plan_validation import validate_build_plan
from training.laya_clean_runner import ROOT, Settings
from training.laya_variants import apply, load_variant

pytestmark = pytest.mark.deterministic
ITEM = 'electronic-circuit'
OWNER = 'dedicated_science_provider_' + ITEM


@pytest.fixture
def installed(tmp_path, monkeypatch):
    monkeypatch.setitem(science.ITEM_STACK_SIZES, ITEM, 200)
    row = dict(ports={'inserter': [75.5, 46.5, 'south']}, logistic_target=3, logistic_side='west',
               packets=[{'ack': 'owned'}])
    monkeypatch.setattr(science, '_load', lambda _: {'rows': {ITEM: row}})
    journal = Invocations(tmp_path, 'episode')
    state = NS(row=row, submitted=[], readbacks=[], fail_bar=False)
    session = state.session = NS(invocations=journal, episode_id='episode', script_output=tmp_path,
                                 client=object(), emit=lambda _: None)
    report = {'ok': True, 'tick': 932274, 'failed_placements': 0, 'recipe_failures': 0}
    session.bridge = NS(operation_invocations=journal, build_layout=lambda *_: report)
    # 99605: a successful mall outcome hides a still-unconfigured science tap.
    record = state.record = journal.begin('produce', {'item': ITEM, 'stock_target': 3})
    plan = science._plan([{'name': OWNER, 'actions': [science._ghost('inserter', (74.5, 46.5), 'east'),
                   science._ghost('passive-provider-chest', (73.5, 46.5))]}])
    journal.submit(record, session.bridge.build_layout, {}, plan)
    record.update(finished=True, outcome={'ok': True, 'code': 'producing', 'result': '(47.5, 64.5)'})
    journal.save(record)
    state.belt = dict(found=True, unit=8101, deconstructing=False, direction=8, belt_contents={})
    state.arm = dict(found=True, unit=17026, deconstructing=False, direction=4, status='no_power', hand={'count': 0},
                     pickup_position={'x': 75.5, 'y': 46.5}, drop_position={'x': 73.3, 'y': 46.5})
    state.chest = dict(found=True, unit=17027, deconstructing=False, inventory_slots=48, inventory_bar=49,
                       contents=[{'name': ITEM, 'count': 635, 'quality': 'normal'}])

    def observe(client, surface, force, probe):
        assert (surface, force) == ('nauvis', 'player')
        assert [science._position(a) for a in probe['phases'][0]['actions']] == [
            (75.5, 46.5), (74.5, 46.5), (73.5, 46.5)]
        state.readbacks.append(probe)
        return {'tick': 932275 + len(state.readbacks), 'entities': copy.deepcopy([state.belt, state.arm, state.chest])}

    def configure(client, bridge, surface, plan, owner, emit, **kw):
        assert kw == {'require_funded': True, 'max_retries': 0} and owner == OWNER
        validate_build_plan(plan)
        action, = plan['phases'][0]['actions']
        assert action['action_type'] == 'configure_entity' and action['entity'] == 'passive-provider-chest'
        assert action['configuration_preconditions'] == {'unit_number': 17027}
        assert action['inventory_limit']['count'] == 3 and action['inventory_limit']['name'] == ITEM
        state.submitted.append(plan)
        if not state.fail_bar:
            state.chest.update(inventory_bar=2)
        return bridge.build_layout({}, plan)

    monkeypatch.setattr(live_base, 'plan_entity_health', observe)
    monkeypatch.setattr(science, '_submit', configure)

    def finish(option):
        params = option['params']
        rec = journal.begin('finish_science_provider', params)
        with journal.capture_submissions(rec, session.bridge):
            return receipt('finish_science_provider', params, tap.finish(session, **params))
    state.finish = finish
    return state


def test_mall_producing_does_not_cancel_owed_cap_or_imply_dedicated_delivery(installed):
    session = installed.session
    option, = tap.options(session)
    assert option['params']['receipt'] == installed.record['operation_id']
    assert option['features']['provider']['chest_count'] == 635 and not installed.submitted
    result = installed.finish(option)
    assert result['ok'] and result['code'] == 'science_provider_capped'
    assert result['details']['before']['bar'] == 49 and result['details']['after']['bar'] == 2
    assert result['details']['after']['chest_count'] == 635
    assert 'logistic_delivery_unit' not in installed.row and installed.arm['status'] == 'no_power'
    assert len(installed.submitted) == 1 and len(installed.readbacks) == 3
    assert not tap.options(session)
    with pytest.raises(WorkStateSignal, match='science_provider_changed'):
        installed.finish(option)
    assert len(installed.submitted) == 1


@pytest.mark.parametrize('part,delta', [
    ('belt', {'direction': 4}), ('belt', {'belt_contents': [{'name': 'iron-plate', 'count': 1}]}),
    ('arm', {'direction': 8}), ('arm', {'unit': None}), ('arm', {'drop_position': {'x': 73.5, 'y': 47.5}}),
    ('arm', {'hand': {'name': 'iron-plate', 'count': 1}}), ('chest', {'found': False}),
    ('chest', {'deconstructing': True}), ('chest', {'inventory_bar': 3}), ('chest', {'inventory_bar': None}),
    ('chest', {'contents': [{'name': ITEM, 'count': 2, 'quality': 'rare'}]}), ('row', {'logistic_delivery_unit': 12}),
])
def test_foreign_ambiguous_and_already_managed_not_offered(installed, part, delta):
    getattr(installed, part).update(delta)
    assert not tap.options(installed.session) and not installed.submitted


@pytest.mark.parametrize('part,delta', [('chest', {'unit': 222}), ('arm', {'unit': 223}),
                                        ('belt', {'unit': 224}), ('row', {'logistic_target': 140})])
def test_changed_units_or_updated_target_at_dispatch_are_not_authorized(installed, part, delta):
    option, = tap.options(installed.session)
    getattr(installed, part).update(delta)
    with pytest.raises(WorkStateSignal, match='science_provider_changed'):
        installed.finish(option)
    assert not installed.submitted


@pytest.mark.parametrize('failure', ['missing', 'uncertain', 'failed', 'partial', 'duplicate', 'foreign'])
def test_exact_joint_placement_required_before_probe(installed, failure):
    record = installed.record
    entry, = record['submissions']
    if failure == 'missing':
        record['submissions'].clear()
    elif failure == 'uncertain':
        entry['dispatch'] = 'uncertain'
    elif failure == 'failed':
        entry['report']['ok'] = False
    elif failure == 'partial':
        entry['plan']['phases'][0]['actions'].pop()
    elif failure == 'duplicate':
        record['submissions'].append(entry)
    else:
        installed.session.episode_id = 'unrelated'
    installed.session.invocations.save(record)
    assert not tap.options(installed.session) and not installed.readbacks and not installed.submitted
    if failure == 'uncertain':
        with pytest.raises(ReadbackRequired):
            installed.session.invocations.require_clear()


def test_ack_without_native_bar_is_not_success(installed):
    installed.fail_bar = True
    option, = tap.options(installed.session)
    with pytest.raises(WorkStateSignal, match='science_provider_readback_required'):
        installed.finish(option)
    assert len(installed.submitted) == 1 and 'logistic_delivery_unit' not in installed.row


def test_one_factor_against_previous_circuit_treatment():
    path = ROOT / 'docs/rl/laya_variants'
    control, policy, runtime = apply(load_variant(path / 'ops-provider-cap-before-power.json'))
    assert not Settings().ops_finish_science_provider and not control.ops_finish_science_provider
    assert apply(load_variant(path / 'ops-finish-science-provider.json')) == (
        replace(control, ops_finish_science_provider=True), policy, runtime)


@pytest.mark.parametrize('when', ['before', 'after'])
def test_unavailable_native_read_cannot_authorize_or_prove_cap(installed, when, monkeypatch):
    option, = tap.options(installed.session)
    original = live_base.plan_entity_health

    def unavailable(*args):
        if when == 'before' or installed.submitted:
            raise TimeoutError('missing sample')
        return original(*args)

    monkeypatch.setattr(live_base, 'plan_entity_health', unavailable)
    code = 'science_provider_changed' if when == 'before' else 'science_provider_readback_required'
    with pytest.raises(WorkStateSignal, match=code):
        installed.finish(option)
    assert len(installed.submitted) == int(when == 'after')
    assert 'logistic_delivery_unit' not in installed.row
