# Path: tests/test_science_delivery_recovery.py | Purpose: Verify the three independent delivery recoveries without live mutations.
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from orchestrator import mall_builder as mall, science_feedstocks as feed
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners.plan_validation import validate_build_plan


@pytest.mark.parametrize('group,offset', [('top', -5), ('bottom', 5)])
def test_quad_consumer_keeps_an_independent_request(monkeypatch, group, offset):
    center = mall.quad_mall_center((0, 0))
    pos = (center[0], center[1] + offset)
    groups = ['mall:requester-chest:left', 'mall:iron-gear-wheel:left', 'mall-bootstrap:loan']
    plans = []
    client = SimpleNamespace(command=lambda _: '{"configuration_preconditions":1}')
    def survey(*args):
        return json.dumps(dict(machine='assembling-machine-1', unit=3195, groups=groups))
    monkeypatch.setattr(mall.live_base, 'run_silent_command', survey)
    monkeypatch.setattr(mall, '_submit', lambda *args: plans.append(args[3]))
    def repair():
        mall.ensure_quad_requests(client, None, 'nauvis', 'player', 'advanced-circuit', [pos], (0, 0), print)
    repair()
    assert not plans
    with use_session_config(OperationSessionConfig(quad_request_continuity=True)):
        repair()
        validate_build_plan(plans[0])
        action, = plans[0]['phases'][0]['actions']
        assert action['configuration_preconditions'] == {'unit_number': 3195}
        assert 'clear_logistic_groups' not in action
        section, = action['logistic_sections']
        assert section['group'] == 'mall:advanced-circuit:' + group
        assert {r['name']: r['count'] for r in section['requests']} == {
            'copper-cable': 4, 'plastic-bar': 2, 'electronic-circuit': 2}
        groups.append(section['group'])
        repair()
        groups[-1] = 'mall:foreign:' + group
        repair()
        monkeypatch.setattr(mall.live_base, 'run_silent_command', lambda *_: '{}')
        repair()
        assert len(plans) == 1


def steel_manifest(monkeypatch, *, occupied=True):
    source = (12.5, -21.5, 'south')
    key = feed._dependency_key('steel-plate', 'engine-unit', 'iron-plate')
    parent = dict(foundation=True, item='iron-plate', consumer='engine-unit/steel-plate',
                  endpoint=list(source), plan=feed._plan([]))
    monkeypatch.setattr(feed, '_placeable', lambda *_: True)
    monkeypatch.setattr(feed, '_has_source_power_site', lambda *_: True)
    # A perpendicular transport belt occupies the entire row two tiles ahead of the outlet.
    reserved = {(x, -20): 'transport-belt' for x in range(1, 24)} if occupied else {}
    m = feed._choose_manifest(None, 'steel-plate', 'engine-unit', (0, 0), {'iron-plate': parent}, reserved)
    return m, {key: parent, feed._key('steel-plate', 'engine-unit'): m}


def test_tunnel_only_when_adjacent_sites_blocked(monkeypatch):
    with pytest.raises(feed.StuckError) as fail:
        steel_manifest(monkeypatch)
    assert fail.value.code == 'science_source_site_wait'
    with use_session_config(OperationSessionConfig(smelter_belt_extension=True)):
        assert 'inlet_span' not in steel_manifest(monkeypatch, occupied=False)[0]
        m, manifests = steel_manifest(monkeypatch)
    assert m['inlet_span'] == 2
    validate_build_plan(m['plan'])
    pair = m['plan']['phases'][0]['actions'][-2:]
    assert [(a['underground_type'], feed._position(a)) for a in pair] == [
        ('input', (12.5, -20.5)), ('output', (12.5, -18.5))]
    def decode():
        data = dict(version=1, episode_id='episode', surface='nauvis', force='player',
                    sources={k: dict(manifest=v, sha256=feed.plan_sha256(v)) for k, v in manifests.items()})
        return feed.decode_feedstock_record(json.dumps(data).encode(), 'episode')
    assert decode()['sources'][feed._key('steel-plate', 'engine-unit')]['manifest'] == m
    pair[-1]['underground_type'] = 'input'
    with pytest.raises(ValueError):
        decode()
    pair[-1]['underground_type'] = 'output'
    next(iter(manifests.values()))['endpoint'][2] = 'east'
    with pytest.raises(ValueError, match='Misaligned'):
        decode()


@pytest.mark.parametrize('mode', ['disabled', 'busy', 'foreign', 'unacknowledged', 'drift', 'repeat', 'success'])
def test_pipe_requeue_requires_ownership_and_fresh_assignment(monkeypatch, mode):
    pos = (-53.5, -82.5)
    m = feed._manifest('plastic-bar', 'advanced-circuit', (35.5, -48.5), 'east', [feed._ghost('pipe', pos)])
    plan, sha = m['plan'], feed.plan_sha256(m)
    states = {(a['entity'], feed._position(a)): 'installed' for a in plan['phases'][0]['actions']}
    states['pipe', pos] = 'pending'
    proof = dict(ghost=19523, head=15149, bot=15150, index=3, free=49)
    ack = dict(ok=True, tick=848761, failed_placements=0, recipe_failures=0)
    submitted, probes = [], []
    def query(client, name, payload, lua):
        probes.append(payload)
        if 'confirm' in payload:
            assert payload['confirm'] == proof
            return 'wait' if mode == 'drift' else 'cleared'
        return 'wait' if mode == 'busy' else json.dumps(proof)
    def history(**kwargs):
        yield dict(plan=plan, report={**ack, 'ok': mode != 'unacknowledged'})
        if mode == 'repeat':
            prior = deepcopy(plan)
            prior['phases'][0]['name'] = 'science_pipe_requeue_' + sha
            yield dict(plan=prior, report=ack)
    def submit(client, bridge, surface, requested, owner, emit, **options):
        assert options['require_funded'] and options['preserve_poles'] and options['max_retries'] == 0
        options['pre_dispatch']()
        submitted.append(requested)
    monkeypatch.setattr(feed, '_query', query)
    monkeypatch.setattr(feed, '_submit', submit)
    inv = SimpleNamespace(episode_id='other' if mode == 'foreign' else 'episode', returned_plans=history)
    bridge = SimpleNamespace(episode_id='episode', operation_invocations=inv)
    with use_session_config(OperationSessionConfig(pipe_tail_recovery=mode != 'disabled')):
        with pytest.raises(feed.StuckError) as wait:
            feed._submit_plan_step(None, bridge, {}, None, 'plastic-bar', 'advanced-circuit',
                                   {'manifest': m, 'dispatch_started': True}, plan, sha, False, set(), print,
                                   construction_states=states)
    assert wait.value.code == 'science_source_construction'
    assert len(probes) == (0 if mode in ('disabled', 'foreign') else 2 if mode in ('drift', 'success') else 1)
    if mode == 'success':
        assert wait.value.details['requeued_from'] == proof
        assert submitted[0]['phases'][0]['actions'] == [feed._ghost('pipe', pos)]
        validate_build_plan(submitted[0])
    else:
        assert not submitted
    assert feed.plan_sha256(m) == sha


@pytest.mark.lua
def test_pipe_requeue_never_cancels_a_carried_item_or_a_moving_robot():
    lua = pytest.importorskip("lupa.lua52").LuaRuntime()
    lua.execute("""
        defines={inventory={robot_cargo=1},build_check_type={ghost_revive=1}}
        local f,s={},{}
        game={surfaces={nauvis=s},forces={player=f}}
        rcon={print=function(x) result=x end}
        helpers={table_to_json=function(x) return x end}
        cleared=false
        g={unit_number=19523,position={x=-53.5,y=-82.5},ghost_name='pipe',
           destroy=function() cleared=true return true end}
        head={valid=true,unit_number=15149,surface=s,force=f,type='entity-ghost',
              ghost_name='roboport',position={x=118,y=54}}
        cargo=0
        bot={unit_number=15150,position={x=118,y=54},
             robot_order_queue={{target=head,item_to_place={name='roboport'}},{},{target=g}},
             get_inventory=function() return {get_item_count=function(name)
                return name=='pipe' and cargo or 1 end} end}
        net={available_construction_robots=49,get_item_count=function() return 1 end,construction_robots={bot}}
        s.find_entities_filtered=function() return {g} end
        s.find_logistic_networks_by_construction_area=function() return {net} end
        s.can_place_entity=function(a) return a.name=='pipe' end
        q={pos={-53.5,-82.5}}
    """)
    lua.execute(feed._PIPE_QUEUE)
    lua.execute('assert(result.index==3 and not cleared) q.confirm=result')
    for change in ('cargo=1', 'cargo=0 bot.position.x=114', 'bot.position.x=118 net.available_construction_robots=0',
                   'net.available_construction_robots=49 head.unit_number=1'):
        lua.execute(change)
        lua.execute(feed._PIPE_QUEUE)
        lua.execute("assert(result=='wait' and not cleared)")
    lua.execute('head.unit_number=15149')
    lua.execute(feed._PIPE_QUEUE)
    lua.execute("assert(result=='cleared' and cleared)")


def test_robot_availability_is_optional_for_old_snapshots():
    from jsonschema import Draft7Validator
    from training.laya_saved_world import FACTS_VALIDATOR
    schema = FACTS_VALIDATOR.schema
    validator = Draft7Validator({'definitions': schema['definitions'], '$ref': '#/definitions/network'})
    network = dict(items={}, reserved={}, construction_robots=50, available_construction_robots=49, logistic_robots=50)
    assert validator.is_valid(network)
    assert validator.is_valid(dict(network, available_logistic_robots=0))
    assert not validator.is_valid(dict(network, available_logistic_robots=-1))


def test_provider_capacity_variant_checks_real_mine_probe_before_ordering():
    from dataclasses import replace
    from unittest.mock import patch

    from orchestrator import live_base, mine_retirement, recoverable_retirement as retirement, session_semantics
    from orchestrator.extraction_state import ResourceMine
    from tests.test_teardown_storage_room import Client, _bridge, _plan
    from training.laya_clean_runner import ROOT
    from training.laya_variants import apply, load_variant

    variants = ROOT / "docs/rl/laya_variants"
    settings, policy, runtime = apply(load_variant(variants / "ops-steel-storage-proven-teardown.json"))
    assert (replace(settings, main_behavior_overrides=""), policy, runtime) == apply(
        load_variant(variants / "ops-steel-seed-finite.json"))
    selected = session_semantics.parse_main_behavior_overrides(settings.main_behavior_overrides)
    assert selected == ("storage_proven_teardown",)
    mine = ResourceMine(output=(10.5, 20.5), drill_count=6, expansion_step=1, row_capacity=3)
    client = Client("49 15")
    entities = [{"name": "passive-provider-chest", "position": {"x": -298.5, "y": -0.5}, "marked": False}]
    orders, messages = [], []
    with (patch.object(mine_retirement, "find_resource_mines", return_value=[mine]),
          patch.object(mine_retirement, "nearest_patch", return_value=None),
          patch.object(mine_retirement, "_managed_entities", return_value=entities),
          patch.object(session_semantics, "_operation_session_active", True),
          session_semantics.use_integrate_semantics(selected)):
        assert mine_retirement.retire_depleted_mines(
            client, _bridge(orders), "nauvis", "player", "iron-ore", (0.0, 0.0), messages.append,
        ) == 0
        assert len(client.commands) == 1 and "{'passive-provider-chest',-298.5,-0.5}" in client.commands[0]
        assert "49 stack(s) to recover, 15 empty" in messages[-1]
        with patch.object(live_base, "entity_signatures_at",
                          return_value={(-298.5, -0.5): {"name": "passive-provider-chest"}}):
            with pytest.raises(retirement.RecoverableRetirementStorageWait):
                retirement.retire_entities_via_bots(
                    client, _bridge(orders), "nauvis", "player",
                    _plan(("passive-provider-chest", -298.5, -0.5)), "test", messages.append)
    assert not orders


def test_straight_steel_checks_and_dispatches_the_same_substation_loads(monkeypatch):
    cell = feed._manifest('steel-plate', 'engine-unit', (0.5, 0.5), 'south', [])
    footprint = feed._site_placements(cell)
    tiles = feed._placement_tiles(footprint)
    reserved = {(x, y) for x in range(-3, 4) for y in range(-5, 2)} - tiles
    monkeypatch.setattr(feed.live_base, 'occupied_tiles', lambda *_a, **_kw: set())
    assert not feed.hookup_pole_sites((0.5, -1.5), 1, reserved | tiles, 'medium-electric-pole')
    assert feed._has_source_power_site(None, footprint, reserved)
    loads = feed._source_substation_loads('steel-plate', cell, footprint)
    assert loads == feed._source_power_loads(footprint)
    assert feed.hookup_pole_sites(*loads[0], reserved | tiles, 'substation', also_supply=loads)


def test_chemical_inlet_tunnels_under_occupied_crossing_after_adjacent_sites_fail(monkeypatch):
    parents = {'coal': {'item': 'coal', 'endpoint': [14.5, -1.5, 'west']},
               'petroleum-gas': {'item': 'petroleum-gas', 'endpoint': [1.5, -3.5]}}
    reserved = {(12, y): 'transport-belt' for y in range(-12, 9)}
    monkeypatch.setattr(feed, '_placeable', lambda *_: True)
    monkeypatch.setattr(feed, '_has_source_power_site', lambda *_: True)
    monkeypatch.setattr(feed.live_base, 'occupied_tiles', lambda *_: set())
    monkeypatch.setattr(feed, '_foreign_ports', lambda *_: set())

    def plan():
        return feed._choose_manifest(None, 'plastic-bar', 'advanced-circuit', (0, 0), parents, reserved)

    with pytest.raises(feed.StuckError, match='occupied'):
        plan()
    with use_session_config(OperationSessionConfig(smelter_belt_extension=True, chemical_source_power=True)):
        plant = plan()
    assert plant['inlet_span'] == 2
    validate_build_plan(plant['plan'])
    assert not (feed._placement_tiles(feed._site_placements(plant)) & reserved.keys())
