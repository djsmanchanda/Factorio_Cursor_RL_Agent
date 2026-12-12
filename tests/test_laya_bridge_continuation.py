# Path: tests/test_laya_bridge_continuation.py | Purpose: Guard same-grid re-entry after a partially funded mine power bridge.
import json
from pathlib import Path

import pytest

from orchestrator.foundation_capacity import production_survey
from training.laya_bridge_continuation import bridge_waits, stranded_bridges
from training.laya_ops_runner import add_power_options, run
from training.laya_variants import load_variant, apply


POLE = (114, -50)
PREFIX = '9f8877d6c91c12dfb10581b1d32348ebf689158f02b8e04ab6fe9d6b5b9fe878'


def wait(**details):
    return {'operation': 'extend', 'params': {'recipe': 'copper-plate'}, 'tick': 733924,
            'code': 'infrastructure_construction_wait', 'ok': False,
            'details': dict({'owner': 'power_bridge', 'submitted_plan_sha256': PREFIX,
                             'surface': 'nauvis', 'force': 'player', 'consumer_position': list(POLE),
                             'remaining_bridge_bill': {'medium-electric-pole': 2}}, **details)}


def surveyed(**changes):
    return {'tick': 736568, 'machines': {}, 'grids': {'26': dict({
        'has_generation': False, 'requested_load_w': 576000, 'delivered_load_w': 0,
        'available_generation_w': 0, 'satisfaction': 0}, **changes)},
        'bridge_loads': [dict(unit=u, grid='26', pole=13048, anchor=list(POLE), item='copper-ore',
                              status='no_power') for u in (13011, 13011, 13015)]}


def waits(*results):
    return bridge_waits(results, 'nauvis', 'player')


def test_prefix_survives_unrelated_wait_and_same_hash_poll_but_not_final_ack_or_success():
    later = {'operation': 'extend', 'params': {'recipe': 'copper-plate'}, 'tick': 740941,
             'code': 'district_expansion_unbuildable', 'ok': False}
    pending = waits(wait(), later, wait(remaining_bridge_bill=None))
    sample = surveyed()
    bridges = stranded_bridges(sample, pending)
    menu = {'options': [], 'needs': []}
    add_power_options(menu, {'needs': []}, dict(sample, stranded_bridges=bridges), [wait(), later], {}, 741000)
    option, = menu['options']
    assert (option['family'], option['params']) == ('power_bridge', {'x': 114, 'y': -50})
    features = option['features']
    assert features['tried'] and features['last_code'] == 'wait_expired'
    assert features['remaining_bridge_bill'] == {'medium-electric-pole': 2}
    assert features['disconnected_units'] == [13011, 13015] and features['bridge_prefix'] == PREFIX
    assert 'bill' not in option and not features['bill_known']  # not a funding receipt
    assert not waits(wait(), wait(submitted_plan_sha256='b'*64, remaining_bridge_bill=None))
    assert not waits(wait(), {'operation': 'power_bridge', 'ok': True, 'details': {'powered_pole': list(POLE)}})
    assert not waits(wait(owner='coverage'), wait(force='other'), wait(surface='lab'), wait(submitted_plan_sha256=None))


@pytest.mark.parametrize('grid', [{'delivered_load_w': 1}, {'requested_load_w': 0}, {'has_generation': True},
                                 {'available_generation_w': 10e6}, {'available_generation_w': None}])
def test_never_use_an_island_repair_for_spikes_generation_or_ambiguous_flow(grid):
    assert not stranded_bridges(surveyed(**grid), waits(wait()))


@pytest.mark.lua
def test_same_tick_lua_rejects_an_alien_drill_and_deconstructing_pole():
    lua = pytest.importorskip('lupa').LuaRuntime()
    lua.globals().parse = lambda text: lua.table_from(json.loads(text), recursive=True)
    lua.execute('''
      helpers={json_to_table=parse}; defines={entity_status={no_power=2}}
      local function removal() return false end
      local pole={type='electric-pole',position={x=114,y=-50},unit_number=13048,electric_network_id=27,
                  to_be_deconstructed=function() return retiring end}
      local flow=setmetatable({primary_demand=9600},{__index=function() return 0 end})
      local function drill(id,net)
        return {type='mining-drill',status=2,position={x=110.5,y=-46.5},unit_number=id,
                mining_target={name='copper-ore'}, to_be_deconstructed=removal,electric_network_id=net,
                electric_network={id=26,parent_network={flow_last_tick=flow}},
                is_connected_to_electric_network=removal}
      end
      local function find(q)
        if q.type=='electric-pole' and q.position[1]==114 then return {pole} end
        if q.type[1]=='mining-drill' then return {drill(13011,27),drill(111,26)} end
        return {}
      end
      game={surfaces={nauvis={find_entities_filtered=find}},forces={player={}},tick=736568}
    ''')

    def observe():
        return production_survey(lambda body: {'ok': True, 'value': lua.execute(body)},
                                 'nauvis', 'player', (), bridge_targets=[POLE])

    sample = observe()
    assert sample.grids['26'].requested_load_w == 576000 and not sample.remote_consumers
    assert len(sample.bridge_loads) == 1 and sample.bridge_loads[1].unit == 13011
    assert sample.bridge_loads[1].pole == 13048 and sample.bridge_loads[1].grid == '26'
    assert sample.bridge_anchors[1].network_id == sample.bridge_loads[1].network_id == 27
    lua.globals().retiring = True
    assert not observe().bridge_loads


def test_runner_dispatches_only_the_armed_anchored_repair(tmp_path):
    from tests.test_laya_ops_runner import FakeWorld, FakeSession, GuidedPolicy

    class World(FakeWorld):
        runtime = 'disposable_saved_world'

        def query(self):
            return dict(super().query(), surface='nauvis', force='player')

        def _read_observation(self, body):
            self.calls += 1
            return {'ok': True, 'value': surveyed()}

    class Pick(GuidedPolicy):
        def choose(self, state, menu):
            choices = [o for o in menu['options'] if o['family'] == 'power_bridge']
            assert len(choices) == int(settings.ops_power_bridge_continuation)
            chosen = choices[0] if choices else next(o for o in menu['options'] if o['option_id'] == 'wait.300')
            return {'option_id': chosen['option_id'], 'need_id': chosen['need_id'], 'probability': 1, 'rules': []}

    for name in ('ops-sustained-grid-deficit', 'ops-power-bridge-continuation', 'ops-power-bridge-receipts',
                 'ops-power-bridge-projection', 'ops-power-bridge-pairs', 'ops-power-bridge-finish'):
        settings = apply(load_variant(Path('docs/rl/laya_variants')/(name+'.json')))[0]
        session, world = FakeSession(), World()
        world.calls, world.tick = 0, 736568
        run(world, Pick(1), journal=tmp_path/name/'record.jsonl', decisions=1, measure_ticks=300,
            seed=1, run_id='bridge', session=session, settings=settings, carried=[wait()])
        assert world.calls == 1
        journal = json.loads((tmp_path / name / 'decision-states.jsonl').read_text())
        assert session.power_bridge_receipts_enabled == settings.ops_power_bridge_receipts
        assert session.power_bridge_projection_enabled == settings.ops_power_bridge_projection
        assert session.power_bridge_finish_enabled == settings.ops_power_bridge_finish
        if settings.ops_power_bridge_continuation:
            survey = journal['bridge_survey']
            assert survey['eligible_grids'] == ['26'] and survey['tick'] == 736568
            assert survey['targets'] == [{'anchor': list(POLE), 'ack_tick': None, 'prefix': PREFIX}]
            assert survey['loads'] == surveyed()['bridge_loads']
        else:
            assert 'bridge_survey' not in journal
        assert session.calls == ([('power_bridge', {'x': 114, 'y': -50})] if settings.ops_power_bridge_continuation else [])


@pytest.mark.parametrize('outcome', ['short', 'funded', 'unpowered', 'rejected', 'control', 'projected', 'committed'])
def test_deferred_next_hop_is_not_a_refusal_of_the_paid_lab_prefix(tmp_path, monkeypatch, outcome):
    # BRIDGE 99607 d224. Five funded ghosts, two remaining; 12 is a stock target, not a route cost.
    from types import SimpleNamespace
    from orchestrator import construction_coverage as cc
    from orchestrator.operation_invocations import Invocations
    from orchestrator.operation_session import DeterministicSession

    pole = 'medium-electric-pole'
    lab = (-29.5, -29.5)
    paid = [(-41.5, -7.5), (-49.5, -7.5), (-49.5, -14.5), (-49.5, -22.5), (-49.5, -29.5)]
    tail = [(-41.5, -29.5), (-35.5, -29.5)]
    report = dict(ok=True, failed_placements=int(outcome == 'rejected'), recipe_failures=0, tick=907971)
    session = DeterministicSession.__new__(DeterministicSession)
    session.invocations = Invocations(tmp_path, 'one')
    session.bridge = SimpleNamespace(operation_invocations=session.invocations, build_layout=lambda *_: report)
    session._maintain_mall = lambda: None
    session.power_bridge_receipts_enabled = outcome != 'control'
    session.power_bridge_projection_enabled = outcome in {'projected', 'committed'}
    client = SimpleNamespace(command=None)
    monkeypatch.setattr(cc, '_PENDING_POWER_BRIDGES', {})
    monkeypatch.setattr(cc.live_base, 'pole_network_id', lambda *_: 27)
    monkeypatch.setattr(cc.live_base, 'nearest_powered_pole', lambda *_a, **_k: ((-33.5, -7.5), pole))
    monkeypatch.setattr(cc.live_base, 'entity_at', lambda *_: {'name': pole})
    monkeypatch.setattr(cc.live_base, 'occupied_tiles', lambda *_a, **_k: set())
    monkeypatch.setattr(cc.resource_patches, 'box_has_reserved_patch', lambda *_a, **_k: True)
    monkeypatch.setattr(cc.live_base, 'transferable_items', lambda *_: {})
    monkeypatch.setattr(cc.live_base, 'network_generation_kw', lambda *_: 0 if outcome == 'unpowered' else 10000)
    monkeypatch.setattr(cc, '_power_bridge_hops', lambda *_a, **_k: paid + tail)
    monkeypatch.setattr(cc, '_owner_construction_stock', lambda *_: {pole: 5})
    monkeypatch.setattr(cc, '_await_bot_built_infrastructure', lambda *_a, **_k: None)

    def submit(_client, bridge, _surface, plan, owner, _emit, *, require_funded):
        assert owner == 'power_bridge' and require_funded
        assert plan == cc._power_bridge_plan('nauvis', 'player', [(pole, p) for p in paid], prefix=True)
        return bridge.build_layout({}, plan)

    def afford(_client, _surface, _force, plan, owner, _emit, *, preview_submission=False):
        assert preview_submission == session.power_bridge_projection_enabled
        assert owner == 'power_bridge' and plan == cc._power_bridge_plan('nauvis', 'player', [(pole, tail[0])])
        if outcome not in {'funded', 'projected'}:
            raise cc.MaterialShortage(owner, {pole: 12}, {pole: 11})

    monkeypatch.setattr(cc, '_submit', submit)
    monkeypatch.setattr(cc, 'assert_affordable', afford)
    session._operations = lambda: {'research_labs': lambda: cc.extend_power(
        client, session.bridge, 'nauvis', 'player', lab, lambda _: None)}
    result = session.run('research_labs')
    record = json.loads(next(session.invocations.directory.glob('*.json')).read_text())
    assert record['finished'] and len(record['submissions']) == 1 and not result['ok']
    assert record['outcome']['details'] == result['details']
    details = result['details']
    expected = {'funded': 'power_bridge_prefix_wait', 'projected': 'power_bridge_prefix_wait',
                'unpowered': 'power_bridge_anchor_wait'}
    assert result['code'] == expected.get(outcome, 'material_shortage')
    if session.power_bridge_projection_enabled:
        assert details['next_hop_preview'] == {'position': list(tail[0]), 'entity': pole,
                                               'affordable': outcome == 'projected', 'reservation_acquired': False}
    else:
        assert 'next_hop_preview' not in details
    if result['code'] == 'material_shortage':
        assert details['required'] == {pole: 12} and details['available'] == {pole: 11}
    assert details['remaining_bridge_bill'] == {pole: 2}
    pending = waits(dict(result, tick=902075))
    if outcome in ('rejected', 'control'):
        assert not pending and 'bridge_ack_tick' not in details
        return
    assert list(pending) == [lab]
    assert details['bridge_ack_tick'] == 907971
    assert details['submitted_plan_sha256'] == 'dd3c931345ee38ff154c029d61a0bdae3904e1875c78ca087baf610c277cd502'
    assert record['power_bridge_waits'] == [{'target': list(lab), 'plan_sha256': details['submitted_plan_sha256']}]
    assert ('powered_frontier' in details) == (outcome != 'unpowered')
    sample = surveyed()
    assert not stranded_bridges(sample, pending)  # same dead grid reading but unrelated anchor
    sample['bridge_loads'] = [dict(unit=14, grid='26', anchor=list(lab), pole=29, item='lab', status='no_power')]
    assert stranded_bridges(sample, pending)['26']['units'] == {14}
    sample['grids']['26']['delivered_load_w'] = 1
    assert not stranded_bridges(sample, pending)


def test_bridge_receipt_variant_changes_one_factor():
    from dataclasses import replace
    variants = Path('docs/rl/laya_variants')
    control, policy, runtime = apply(load_variant(variants / 'ops-power-bridge-continuation.json'))
    assert not control.ops_power_bridge_receipts
    assert apply(load_variant(variants / 'ops-power-bridge-receipts.json')) == (
        replace(control, ops_power_bridge_receipts=True), policy, runtime)


def test_projection_variant_changes_only_the_next_hop_allocator():
    from dataclasses import replace
    variants = Path('docs/rl/laya_variants')
    control, policy, runtime = apply(load_variant(variants / 'ops-power-bridge-receipts.json'))
    assert not control.ops_power_bridge_projection
    assert apply(load_variant(variants / 'ops-power-bridge-projection.json')) == (
        replace(control, ops_power_bridge_projection=True), policy, runtime)


@pytest.mark.parametrize('case', ['partial', 'pending', 'committed', 'empty', 'installed', 'budget'])
def test_one_hop_projection_matches_dispatch_without_touching_live_claims(tmp_path, monkeypatch, case):
    from types import SimpleNamespace
    from orchestrator import construction_coverage as cc
    from orchestrator.material_reservations import MaterialReservationLedger

    pole, owner = 'medium-electric-pole', 'power_bridge'
    network = {pole: 0 if case == 'empty' else 1}
    client, scope = SimpleNamespace(command=None), ('nauvis', 'player')
    ledger = MaterialReservationLedger(tmp_path / 'output', episode_id='hop', surface=scope[0], force=scope[1])
    ledger.declare(owner, {pole: 1}, network)
    ledger.mark_constructing(owner, network)  # previous paid hop, no longer holding
    ledger.declare('conversion', {pole: 8, 'steel-chest': 8}, network, hold_until_producing=case == 'committed')
    if case == 'committed':
        ledger.mark_constructing('conversion', network)
    if case == 'budget':
        ledger.set_dependency_budget({pole: 1}, claimants=['upstream'])
    before = (ledger.revision, dict(ledger.projects), ledger.path.read_bytes())
    monkeypatch.setattr(cc, 'active_material_ledger', lambda: ledger)
    monkeypatch.setattr(cc, '_reservation_supply_estimates', lambda *_: ({}, {}))
    monkeypatch.setattr(cc.live_base, 'transferable_items', lambda *_: network)
    monkeypatch.setattr(cc.live_base, 'plan_construction_status', lambda *_: {
        'remaining': {} if case == 'installed' else {pole: 1}})
    point = (41.5, 76.5)

    def pending(*args, exclude):
        assert exclude == ((pole, point),)
        return {pole: 1} if case == 'pending' else {}

    monkeypatch.setattr(cc.live_base, 'pending_construction_items', pending)
    plan = cc._power_bridge_plan(*scope, [(pole, point)])

    def predict(**kwargs):
        try:
            cc.assert_affordable(client, *scope, plan, owner, lambda _: None, **kwargs)
        except cc.MaterialShortage as e:
            return e.required[pole]
        return None

    projected = predict(preview_submission=True)
    assert before == (ledger.revision, ledger.projects, ledger.path.read_bytes())
    if case == 'partial':  # OWNER 99607: waiting conversion holds the last pole only until actual declaration
        assert predict() == 2 and projected is None and ledger.projects['conversion'].reserved == {pole: 1}
    if case in ('pending', 'empty'):
        assert projected == (10 if case == 'pending' else 9)
    if case in ('committed', 'budget'):
        assert projected is not None
    assert predict(reserve_project=True) == projected
