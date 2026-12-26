# Path: tests/test_bridge_machine_pairs.py | Purpose: A previously selected arm and its assembler can share a dead pole, not merely a location.
from dataclasses import replace
import json
from pathlib import Path

import pytest

from orchestrator.foundation_capacity import production_survey
from training.laya_bridge_continuation import bridge_arm_targets, bridge_waits, stranded_bridges
from training.laya_ops_runner import run
from training.laya_variants import apply, load_variant

pytestmark = pytest.mark.deterministic
POLE, ARM = (152.5, -25.5), (153.5, -25.5)
ITEM, SCOPE = 'automation-science-pack', ('nauvis', 'player')
DOCS = Path(__file__).resolve().parents[1] / 'docs/rl/laya_variants'


def wait(**changes):
    details = dict(owner='power_bridge', surface='nauvis', force='player', submitted_plan_sha256='1'*64,
                   bridge_ack_tick=867054, remaining_bridge_bill={'medium-electric-pole': 3},
                   consumer_position=list(ARM), bridge_endpoint=list(POLE))
    return dict(operation='power_bridge', params=dict(zip('xy', ARM)), tick=866678, code='power_bridge_prefix_wait',
                ok=False, details={**details, **changes})


def sample():
    return dict(tick=891031, machines={}, grids={'27': dict(has_generation=False, satisfaction=0, generation_w=0,
                requested_load_w=209173, available_generation_w=0, storage_discharge_w=0, delivered_load_w=0)},
                bridge_anchors=[dict(position=list(POLE), unit=10, network_id=28)],
                bridge_pairs=[dict(arm=11, arm_position=list(ARM), arm_status='no_power', arm_grid='27', arm_network=28,
                    role='input', machine=12, machine_position=[153.5, -23.5], item=ITEM, status='no_power', grid='27',
                    network_id=28, crafts=0)])


def joins(observed, receipt=None):
    pending = bridge_waits([receipt or wait()], *SCOPE)
    return stranded_bridges(observed, pending, arm_targets=bridge_arm_targets(pending))


def test_pair_variant_only_and_same_tick_dead_network():
    control, policy, runtime = apply(load_variant(DOCS / 'ops-power-bridge-projection.json'))
    assert not control.ops_power_bridge_pairs
    assert apply(load_variant(DOCS / 'ops-power-bridge-pairs.json')) == (
        replace(control, ops_power_bridge_pairs=True), policy, runtime)
    s = sample()
    assert not stranded_bridges(s, bridge_waits([wait()], *SCOPE))
    assert joins(s)['27']['units'] == {12} and joins(s)['27']['point'] == POLE
    for details in ({'bridge_ack_tick': None}, {'bridge_ack_tick': 891032}, {'bridge_ack_tick': 866677},
                    {'consumer_position': list(POLE)}, {'consumer_position': [0, 0]}, {'bridge_endpoint': None}):
        assert not joins(s, wait(**details))
    for field in ('bridge_pairs', 'bridge_anchors'):
        assert not joins({**s, field: []}) and not joins({**s, field: s[field]*2})


@pytest.mark.parametrize('change', [dict(grid='28'), dict(arm_grid='28'), dict(arm_network=27), dict(network_id=27),
                                    dict(arm=12), dict(machine=10), dict(role='nearby'), dict(arm_status='working'),
                                    dict(status='low_power'), dict(machine_position=None)])
def test_no_cross_identity_or_live_load_join(change):
    s = sample()
    s['bridge_pairs'][0].update(change)
    assert not joins(s)


@pytest.mark.parametrize('change', [dict(has_generation=True), dict(generation_w=2), dict(storage_discharge_w=1),
                                    dict(requested_load_w=0), dict(available_generation_w=1), dict(satisfaction=1),
                                    dict(delivered_load_w=1), dict(satisfaction=None)])
def test_never_mistake_power_pressure_for_an_island(change):
    s = sample()
    s['grids']['27'].update(change)
    assert not joins(s)


@pytest.mark.lua
def test_native_join_requires_real_target_not_proximity():
    lua = pytest.importorskip('lupa').LuaRuntime()
    lua.globals().parse = lambda text: lua.table_from(json.loads(text), recursive=True)
    lua.execute('''
    helpers={json_to_table=parse};defines={entity_status={no_power=2}}
    local function off() return false end
    local f={}; local flow=setmetatable({primary_demand=1000},{__index=function() return 0 end})
    local grid={id=27,parent_network={flow_last_tick=flow}}
    local pole={unit_number=10,position={x=152.5,y=-25.5},electric_network_id=28,to_be_deconstructed=off}
    local m={type='assembling-machine',force=f,unit_number=12,position={x=153.5,y=-23.5},status=2,
        electric_network_id=28,electric_network=grid,get_recipe=function() return {name='automation-science-pack'} end,
        is_connected_to_electric_network=off,get_output_inventory=function() end,to_be_deconstructed=off,products_finished=0}
    arm={type='inserter',unit_number=11,position={x=153.5,y=-25.5},force=f,status=2,drop_target=m,
        electric_network_id=28,electric_network=grid,held_stack={valid_for_read=false},is_connected_to_electric_network=off,
        to_be_deconstructed=function() return retiring end}
    local function find(q)
      if q.type=='electric-pole' then return {pole} end
      if q.type=='inserter' then return {arm} end
      if q.type[1]=='assembling-machine' then return {m} end
      return {}
    end
    game={tick=891031,surfaces={nauvis={find_entities_filtered=find}},forces={player=f}}
    ''')
    def survey(arms):
        return production_survey(lambda body: {'ok': True, 'value': lua.execute(body)}, *SCOPE, [ITEM],
                                 bridge_targets=[POLE], bridge_arms=arms)
    assert survey([]).bridge_pairs is None and not len(survey([POLE]).bridge_pairs)
    s = survey([ARM])
    pair = s.bridge_pairs[1]
    assert (pair.arm, pair.machine, pair.arm_grid, pair.grid, pair.network_id) == (11, 12, '27', '27', 28)
    assert pair.role == 'input' and s.bridge_anchors[1].unit == 10
    lua.execute('retiring=true')
    assert not len(survey([ARM]).bridge_pairs)
    lua.execute('retiring=false; arm.pickup_target=arm.drop_target; arm.drop_target=nil')
    assert survey([ARM]).bridge_pairs[1].role == 'output'
    lua.execute('arm.pickup_target=nil')
    assert not len(survey([ARM]).bridge_pairs)


def test_runner_persists_both_namespaces_and_reuses_only_original_pole(tmp_path):
    from tests.test_laya_ops_runner import FakeWorld, FakeSession, GuidedPolicy

    class World(FakeWorld):
        runtime = 'disposable_saved_world'

        def query(self):
            return dict(super().query(), surface='nauvis', force='player')

        def _read_observation(self, body):
            return {'ok': True, 'value': sample()}

    class Pick(GuidedPolicy):
        def choose(self, state, menu):
            o, = [o for o in menu['options'] if o['family'] == 'power_bridge']
            assert o['features']['bridge_pole'] == 10 and o['features']['bridge_machine_pair']['arm'] == 11
            assert o['features']['disconnected_units'] == [12] and not o['features']['bill_known']
            return {'option_id': o['option_id'], 'need_id': o['need_id'], 'probability': 1, 'rules': []}

    session, world = FakeSession(), World()
    world.tick = 891031
    settings = apply(load_variant(DOCS / 'ops-power-bridge-pairs.json'))[0]
    run(world, Pick(1), journal=tmp_path/'record.jsonl', decisions=1, measure_ticks=300,
        seed=1, run_id='pairs', session=session, settings=settings, carried=[wait()])
    survey = json.loads((tmp_path/'decision-states.jsonl').read_text())['bridge_survey']
    assert session.calls == [('power_bridge', dict(zip('xy', POLE)))]
    assert survey['arm_targets'] == [{'anchor': list(POLE), 'arm': list(ARM)}]
    assert survey['machine_pairs'] == sample()['bridge_pairs'] and survey['eligible_grids'] == ['27']
