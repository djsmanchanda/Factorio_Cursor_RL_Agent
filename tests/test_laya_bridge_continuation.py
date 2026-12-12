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

    for name in ('ops-sustained-grid-deficit', 'ops-power-bridge-continuation'):
        settings = apply(load_variant(Path('docs/rl/laya_variants')/(name+'.json')))[0]
        session, world = FakeSession(), World()
        world.calls, world.tick = 0, 736568
        run(world, Pick(1), journal=tmp_path/name/'record.jsonl', decisions=1, measure_ticks=300,
            seed=1, run_id='bridge', session=session, settings=settings, carried=[wait()])
        assert world.calls == 1
        assert session.calls == ([('power_bridge', {'x': 114, 'y': -50})] if settings.ops_power_bridge_continuation else [])
