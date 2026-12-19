# Path: tests/test_science_delivery_recovery.py | Purpose: Verify the three independent delivery recoveries without live mutations.
from copy import deepcopy
import json
import os
import shutil
import subprocess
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
    monkeypatch.setattr(feed.live_base, 'occupied_tiles', lambda *_a, **_k: set())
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


def wave2_plastic_site(monkeypatch):
    """C0-research-s206151 purple decisions 513+: acknowledged placements around the coal outlet."""
    crossing = [feed._ghost('transport-belt', (33.5, y + .5), direction='south') for y in range(-61, -39)]
    live = feed._placement_tiles([
        *crossing, feed._ghost('big-electric-pole', (32, -46)),
        *(feed._ghost('electric-mining-drill', (x, y), direction='north') for x in (40.5, 43.5) for y in (-50.5, -54.5)),
        *(feed._ghost('transport-belt', (x + .5, -52.5), direction='east') for x in range(36, 46))])
    coal = feed._manifest('coal', 'advanced-circuit/plastic-bar', (29.5, -48.5), 'east', [])
    # A refinery east of the crossing. The engine fixture replaces it with a gas supply pipe.
    crude = feed._manifest('crude-oil', '', (46.5, -29.5), 'north', [])
    gas = feed._manifest('petroleum-gas', '', (44.5, -37.5), 'east',
                         [feed._ghost('pipe', (45.5, y)) for y in (-33.5, -32.5)])
    sources = {feed._key(m['item'], m['consumer']): m for m in (coal, crude, gas)}
    reserved = {tile: a['entity'] for m in sources.values()
                for a in m['plan']['phases'][0]['actions'] for tile in feed.entity_footprint_tiles(a)}
    built = live | reserved.keys()
    monkeypatch.setattr(feed, '_placeable', lambda _client, actions: not feed._placement_tiles(actions) & built)
    monkeypatch.setattr(feed.live_base, 'occupied_tiles', lambda *_a, **_k: set(built))
    monkeypatch.setattr(feed.live_base, 'nearest_powered_pole', lambda *_a, **_k: None)
    monkeypatch.setattr(feed, '_foreign_ports', lambda *_: set())
    parents = {'coal': coal, 'petroleum-gas': gas}

    def plan():
        return feed._choose_manifest(None, 'plastic-bar', 'advanced-circuit', (0, 0), parents, reserved)
    return SimpleNamespace(plan=plan, parents=parents, sources=sources, built=built, crossing=crossing)


def test_plastic_intake_turns_beside_its_tunnel_when_the_coal_mine_blocks_every_span(monkeypatch):
    site = wave2_plastic_site(monkeypatch)
    coal = site.parents['coal']

    def blocked(m):
        return feed._placement_tiles(feed._site_placements(m)) & site.built

    # Every adjacent cell meets the crossing or the pole. Every straight tunnel lands the plant
    # on a drill; span 2 is the Wave 2 plant at (38.5, -48.5) on drill tile (39, -50).
    source = coal['endpoint']
    adjacent = [feed._manifest('plastic-bar', '', c, d, []) for c, d in feed._solid_cell_candidates(source)]
    straight = [feed._manifest('plastic-bar', '', feed._shift(source, 'east', span + 5), 'east', [], inlet_span=span)
                for span in range(2, 6)]
    assert all(blocked(m) for m in adjacent + straight)
    assert straight[0]['centre'] == [38.5, -48.5] and (39, -50) in blocked(straight[0])
    with pytest.raises(feed.StuckError, match='all candidate cells occupied'):
        site.plan()
    with use_session_config(OperationSessionConfig(smelter_belt_extension=True)):
        m = site.plan()
    # Turning north meets the mine belt. Span 2 south boxes the gas port in; span 3 routes.
    assert (m['centre'], m['direction'], m['inlet_span'], m['inlet_flow']) == ([36.5, -45.5], 'south', 3, 'east')
    actions = m['plan']['phases'][0]['actions']
    belts = {feed._position(a): (a['entity'], a['direction'], a.get('underground_type'))
             for a in actions if a['entity'].endswith('belt')}
    assert belts == {(32.5, -48.5): ('underground-belt', 'east', 'input'),
                     (35.5, -48.5): ('underground-belt', 'east', 'output'),
                     (36.5, -48.5): ('transport-belt', 'south', None),
                     (36.5, -42.5): ('transport-belt', 'south', None)}
    validate_build_plan(m['plan'])
    assert not blocked(m) and m['endpoint'] == [36.5, -42.5, 'south']

    key = feed._key('plastic-bar', 'advanced-circuit')
    cell_size = len(feed._cell('plastic-bar', m['centre'], 'south', inlet_span=3, inlet_flow='east')[0])
    pipes = actions[cell_size:]

    def decode(manifest):
        sources = {**site.sources, key: manifest}
        data = dict(version=1, episode_id='episode', surface='nauvis', force='player',
                    sources={k: dict(manifest=v, sha256=feed.plan_sha256(v)) for k, v in sources.items()})
        return feed.decode_feedstock_record(json.dumps(data).encode(), 'episode')['sources'][key]['manifest']
    assert decode(m) == m
    reversed_tunnel = feed._manifest('plastic-bar', 'advanced-circuit', m['centre'], 'south', pipes,
                                     inlet_span=3, inlet_flow='west')
    with pytest.raises(ValueError, match='Misaligned'):
        decode(reversed_tunnel)
    with pytest.raises(ValueError, match='turned'):
        decode(dict(m, inlet_flow='south'))
    with pytest.raises(ValueError, match='cell hardware'):
        decode({k: v for k, v in m.items() if k != 'inlet_flow'})
    with pytest.raises(ValueError, match='turned'):
        # An ore-fed primary smelter has no standard single processed feed to tunnel.
        feed._cell('iron-plate', (0.5, 0.5), 'south', inlet_span=2, inlet_flow='east')

    queries = []
    monkeypatch.setattr(feed, '_query', lambda _client, _name, q, _lua: queries.append(q) or 'verified')
    installed = {(a['entity'], feed._position(a)): 'installed' for a in pipes}
    assert feed._observe(None, m, site.parents, construction_states=installed) == 'verified'
    q, = queries
    assert (q['solid_source'], q['tunnel_exit'], q['intake']) == ([31.5, -48.5], (35.5, -48.5), (36.5, -48.5))
    assert q['transfers'][1] == {'arm': (36.5, -47.5), 'pick': ['transport-belt', (36.5, -48.5)],
                                 'drop': ['chemical-plant', (36.5, -45.5)]}


def wave3_steel_site(monkeypatch, *extra):
    """C0-control-s206151 tick 491542: built belts, poles and tunnels around the rail and engine taps."""
    def belts(xs, y):
        return [(x + .5, y) for x in xs]
    tiles = [
        *belts(range(168, 191), 20.5), *belts(range(173, 191, 3), 20), *belts(range(173, 191, 3), 21),
        *belts((174, 177, 180, 183, 186, 189), 21.5),
        (174.5, 22.5), (177.5, 22.5), (180.5, 22.5), (189.5, 22.5), *belts(range(174, 196), 23.5),
        (175.5, 24.5), (184.5, 24.5), (193.5, 24.5), (195.5, 24.5), (180.5, 25.5), *belts(range(193, 199), 25.5),
        *belts(range(168, 181), 26.5), (196.5, 26.5), (197.5, 26.5), (177.5, 27.5), (189.5, 27.5),
        *belts(range(174, 178), 28.5), (189.5, 28.5), *belts(range(189, 196), 29.5),
        *belts(range(177, 199), 31.5), *extra]
    built = {feed._tile(p) for p in tiles}
    monkeypatch.setattr(feed, '_placeable', lambda _client, actions: not feed._placement_tiles(actions) & built)
    monkeypatch.setattr(feed, '_has_source_power_site', lambda *_: True)
    # Sibling taps whose own continuations already tunnel south keep their reserved aprons.
    reserved = {(x, y): 'outlet_apron' for x in (180, 189) for y in (22, 23)}
    taps = {'rail': [183.5, 21.5, 'south'], 'engine-unit': [186.5, 21.5, 'south']}
    parents = {c: dict(foundation=True, item='iron-plate', consumer=f'{c}/steel-plate', endpoint=t, plan=feed._plan([]))
               for c, t in taps.items()}

    def plan(consumer, reserved=reserved, siblings=True):
        other = [t for c, t in taps.items() if c != consumer]
        # As in the record, a waiting sibling's own outlet apron stays reserved for it.
        aprons = {feed._tile(feed._shift(t, 'south', d)): 'outlet_apron' for t in other for d in (1, 2)}
        return feed._choose_manifest(None, 'steel-plate', consumer, (0, 0), {'iron-plate': parents[consumer]},
                                     {**aprons, **reserved}, sibling_taps=other if siblings else ())

    def taken(m):
        return {**reserved, **{t: 'steel' for t in feed._placement_tiles(feed._site_placements(m))}}
    return SimpleNamespace(plan=plan, parents=parents, taken=taken)


def turned(m):
    return m['centre'], m['direction'], m['endpoint'][2], m['inlet_span'], m['inlet_flow']


RAIL = ([186.5, 25.5], 'east', 'east', 2, 'south')
ENGINE = ([183.5, 28.5], 'west', 'west', 5, 'south')


@pytest.mark.parametrize('first', ['rail', 'engine-unit'])
def test_wave3_steel_turns_beside_its_tunnel_and_leaves_the_sibling_tap_a_cell(monkeypatch, first):
    site = wave3_steel_site(monkeypatch)
    with pytest.raises(feed.StuckError, match='all candidate cells occupied'):
        site.plan('rail')
    with use_session_config(OperationSessionConfig(smelter_belt_extension=True)):
        # Alone, the engine takes the nearest turn east and boxes in the rail tap's only side.
        assert turned(site.plan('engine-unit', siblings=False)) == ([189.5, 25.5], 'east', 'south', 2, 'south')
        one = site.plan(first)
        second = 'engine-unit' if first == 'rail' else 'rail'
        two = site.plan(second, reserved=site.taken(one), siblings=False)
    by = {first: one, second: two}
    assert (turned(by['rail']), turned(by['engine-unit'])) == (RAIL, ENGINE)
    for m in by.values():
        validate_build_plan(m['plan'])
    assert not feed._placement_tiles(feed._site_placements(one)) & feed._placement_tiles(feed._site_placements(two))
    belts = {feed._position(a): (a['entity'], a['direction'], a.get('underground_type'))
             for a in by['engine-unit']['plan']['phases'][0]['actions'] if a['entity'].endswith('belt')}
    assert belts == {(186.5, 22.5): ('underground-belt', 'south', 'input'),
                     (186.5, 27.5): ('underground-belt', 'south', 'output'),
                     (186.5, 28.5): ('transport-belt', 'west', None),
                     (180.5, 28.5): ('transport-belt', 'west', None)}


def test_wave3_steel_states_the_limit_when_no_turn_keeps_the_sibling(monkeypatch):
    # A belt on the engine's span-5 outlet leaves only turns that box in the rail tap.
    site = wave3_steel_site(monkeypatch, (180.5, 28.5))
    with use_session_config(OperationSessionConfig(smelter_belt_extension=True)):
        engine = site.plan('engine-unit')
        assert turned(engine) == ([189.5, 25.5], 'east', 'south', 2, 'south')
        with pytest.raises(feed.StuckError, match='occupied'):
            site.plan('rail', reserved=site.taken(engine), siblings=False)


@pytest.mark.parametrize('ore_fallback', [False, True])
def test_turned_steel_follows_every_existing_choice_including_the_ore_pole(monkeypatch, ore_fallback):
    source = (12.5, -21.5, 'south')
    parent = dict(foundation=True, item='iron-plate', consumer='engine-unit/steel-plate',
                  endpoint=list(source), plan=feed._plan([]))
    monkeypatch.setattr(feed, '_placeable', lambda *_: True)

    def powered(_client, footprint, _reserved, *, allow_ore=False):
        # Only cells beside the tunnel line have an ore-free pole site.
        furnace, = (a for a in footprint if a['entity'] == 'electric-furnace')
        return allow_ore or feed._position(furnace)[0] != source[0]
    monkeypatch.setattr(feed, '_has_source_power_site', powered)
    reserved = {(x, -20): 'transport-belt' for x in range(1, 24)}
    config = OperationSessionConfig(smelter_belt_extension=True, science_steel_power_fallback=ore_fallback)
    with use_session_config(config):
        m = feed._choose_manifest(None, 'steel-plate', 'engine-unit', (0, 0), {'iron-plate': parent}, reserved)
    assert (m['inlet_span'], m.get('inlet_flow')) == ((2, None) if ore_fallback else (2, 'south'))


def test_turned_steel_record_round_trips_and_rejects_malformed_turns(monkeypatch):
    site = wave3_steel_site(monkeypatch)
    with use_session_config(OperationSessionConfig(smelter_belt_extension=True)):
        m = site.plan('engine-unit')
    parent = site.parents['engine-unit']
    key = feed._key('steel-plate', 'engine-unit')

    def decode(manifest):
        sources = {feed._dependency_key('steel-plate', 'engine-unit', 'iron-plate'): parent, key: manifest}
        data = dict(version=1, episode_id='episode', surface='nauvis', force='player',
                    sources={k: dict(manifest=v, sha256=feed.plan_sha256(v)) for k, v in sources.items()})
        return feed.decode_feedstock_record(json.dumps(data).encode(), 'episode')['sources'][key]['manifest']
    assert decode(m) == m
    reversed_tunnel = feed._manifest('steel-plate', 'engine-unit', m['centre'], 'west', [],
                                     outlet_direction='west', inlet_span=5, inlet_flow='north')
    with pytest.raises(ValueError, match='Misaligned'):
        decode(reversed_tunnel)
    with pytest.raises(ValueError, match='turned'):
        decode(dict(m, inlet_flow='west'))
    with pytest.raises(ValueError, match='cell hardware'):
        decode({k: v for k, v in m.items() if k != 'inlet_flow'})
    with pytest.raises(ValueError, match='turned'):
        feed._cell('steel-plate', m['centre'], 'west', inlet_flow='south')
    data = {'sources': {
        feed._dependency_key('steel-plate', c, 'iron-plate'): {'manifest': p} for c, p in site.parents.items()}}
    assert feed._open_sibling_taps(data, 'steel-plate', 'rail', {'iron-plate': site.parents['rail']}) == (
        (186.5, 21.5, 'south'),)
    data['sources'][key] = {'manifest': m}
    assert feed._open_sibling_taps(data, 'steel-plate', 'rail', {'iron-plate': site.parents['rail']}) == ()


@pytest.mark.lua
@pytest.mark.parametrize('foreign,expected', [(None, 'clear'), ('east', 'blocked'), ('south', 'clear')])
def test_chemical_tunnel_refuses_a_same_heading_underground_in_its_row(monkeypatch, foreign, expected):
    lupa = pytest.importorskip('lupa.lua52')
    m = feed._manifest('plastic-bar', 'advanced-circuit', (36.5, -45.5), 'south', [], inlet_span=3, inlet_flow='east')
    captured = {}
    monkeypatch.setattr(feed, '_query', lambda _c, _n, value, lua: captured.update(value=value, lua=lua) or 'clear')
    feed._placeable(None, feed._site_placements(m))
    lua = lupa.LuaRuntime()
    lua.execute("""
        defines={direction={north=0,east=4,south=8,west=12},build_check_type={manual=1}}
        prototypes={entity={['underground-belt']={max_underground_distance=5}}}
        rcon={print=function(x) result=x end}
        s={can_place_entity=function() return true end}
        game={surfaces={nauvis=s}}
        s.find_entities_filtered=function(f) if f.radius==0.05 or not heading then return {} end
          return {{name='underground-belt',type='underground-belt',direction=defines.direction[heading],
                   position={x=38.5,y=-48.5}}} end
    """)
    lua.globals().heading = foreign
    lua.globals().placements = lua.table_from(captured['value'], recursive=True)
    lua.execute(captured['lua'])
    assert lua.globals().result == expected


@pytest.mark.integration
@pytest.mark.lua
@pytest.mark.live_regression
@pytest.mark.skipif(shutil.which('factorio') is None, reason='requires a local Factorio 2.1 executable')
def test_engine_reads_back_the_turned_plastic_intake(tmp_path, monkeypatch):
    site = wave2_plastic_site(monkeypatch)
    with use_session_config(OperationSessionConfig(smelter_belt_extension=True)):
        m = site.plan()
    coal, gas = site.parents['coal'], site.parents['petroleum-gas']
    cell_size = len(feed._cell('plastic-bar', m['centre'], m['direction'], inlet_span=m['inlet_span'],
                               inlet_flow=m['inlet_flow'])[0])
    route = m['plan']['phases'][0]['actions'][cell_size:]
    rear = feed._shift(feed._shift(m['centre'], m['direction'], -3), m['direction'], -1)
    supply = (gas['endpoint'][0], gas['endpoint'][1] + 1)
    assert rear in {feed._position(a) for a in route} and supply not in {feed._position(a) for a in route}
    captured = []
    client = SimpleNamespace(command=lambda lua: captured.append(lua.removeprefix(feed.live_base.SILENT_COMMAND_PREFIX))
                             or 'verified')
    feed._observe(client, m, site.parents,
                  construction_states={(a['entity'], feed._position(a)): 'installed' for a in route})
    rows = [*coal['plan']['phases'][0]['actions'], *m['plan']['phases'][0]['actions'], *site.crossing,
            feed._ghost('pipe', gas['endpoint'])]
    literal = lambda value: feed.live_base.lua_string(json.dumps(value))
    control = f"""local actions=helpers.json_to_table({literal(rows)})
local result local rcon={{print=function(v) result=v end}}
local function inspect() {captured[0]} end
local function intake() return game.surfaces.nauvis.find_entity('transport-belt',{{{m['centre'][0]},{m['centre'][1] - 3}}}) end
script.on_init(function()
  local s=game.surfaces.nauvis
  s.request_to_generate_chunks({{36,-48}},2) s.force_generate_chunk_requests()
  for _,e in pairs(s.find_entities_filtered{{area={{{{20,-65}},{{60,-30}}}}}}) do if e.type~='character' then e.destroy() end end
  local tiles={{}} for x=20,60 do for y=-65,-30 do tiles[#tiles+1]={{name='landfill',position={{x,y}}}} end end
  s.set_tiles(tiles)
  game.forces.player.research_all_technologies()
  for dx=-2,2 do for dy=-2,2 do s.create_entity{{name='coal',position={{29.5+dx,-48.5+dy}},amount=1000000}} end end
  for _,a in pairs(actions) do
    local e=assert(s.create_entity{{name=a.entity,position=a.position,direction=defines.direction[a.direction or 'north'],
                                   force='player',recipe=a.recipe,type=a.underground_type}})
    if a.mirroring~=nil then e.mirroring=a.mirroring end
    if a.recipe then e.set_recipe(a.recipe) end
  end
  local gas=assert(s.create_entity{{name='infinity-pipe',position={{{supply[0]},{supply[1]}}},force='player'}})
  gas.set_infinity_pipe_filter{{name='petroleum-gas',percentage=1,mode='at-least'}}
  local power=s.create_entity{{name='electric-energy-interface',position={{56,-34}},force='player'}}
  power.power_production=1000000
  s.create_entity{{name='substation',position={{56,-37}},force='player'}}
end)
script.on_nth_tick(1200,function(e) if e.tick~=1200 then return end
  inspect() log('TURN built '..tostring(result))
  local belt=intake() for lane=1,2 do belt.get_transport_line(lane).clear() end
  belt.get_transport_line(1).insert_at_back{{name='iron-plate',count=1}}
  inspect() log('TURN mixed '..tostring(result))
  for lane=1,2 do belt.get_transport_line(lane).clear() end
  local s=game.surfaces.nauvis
  assert(s.find_entity('pipe',{{{rear[0]},{rear[1]}}}).destroy())
  assert(s.create_entity{{name='transport-belt',position={{{rear[0]},{rear[1]}}},direction=defines.direction.{m['direction']},force='player'}})
end)
script.on_nth_tick(1201,function(e) if e.tick==1201 then inspect() log('TURN rear_feed '..tostring(result)) end end)
"""
    write = tmp_path / 'write'
    write.mkdir()
    package = tmp_path / 'mods' / 'turned-intake_1.0.0'
    package.mkdir(parents=True)
    data = os.environ.get('FACTORIO_READ_DATA', '__PATH__system-read-data__')
    (tmp_path / 'config.ini').write_text(f'[path]\nread-data={data}\nwrite-data={write}\n')
    (package / 'info.json').write_text(json.dumps({'name': 'turned-intake', 'version': '1.0.0', 'title': 'Turned intake',
                                                   'author': 'test', 'factorio_version': '2.1', 'dependencies': ['base']}))
    (package / 'data.lua').write_text("data.raw['electric-pole'].substation.supply_area_distance=64\n")
    (package / 'control.lua').write_text(control)
    base = ['factorio', '--config', str(tmp_path / 'config.ini'), '--mod-directory', str(package.parent)]
    for args in (['--create', str(tmp_path / 'fixture.zip'), '--map-gen-seed', '1'],
                 ['--benchmark', str(tmp_path / 'fixture.zip'), '--benchmark-ticks', '1202']):
        run = subprocess.run(base + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=90)
        assert run.returncode == 0, run.stdout[-4000:]
    rows = sorted(line.split('TURN ', 1)[1] for line in run.stdout.splitlines() if 'TURN ' in line)
    # The curved intake's only native input is the tunnel exit. A rear feed or foreign item fails.
    assert rows == ['built verified', 'mixed mixed belt', 'rear_feed disconnected upstream belt'], run.stdout[-4000:]


def test_feedstock_pipe_route_detours_around_clutter_the_source_site_rejects(monkeypatch):
    # Wave 2 seed 206151: the intake routed through rocks, then site validation stalled it.

    m = feed._manifest('plastic-bar', 'advanced-circuit', (0.5, 0.5), 'east', [])
    parents = {'petroleum-gas': {'item': 'petroleum-gas', 'endpoint': [-0.5, -9.5]}}
    rocks = {(-1, -6), (-1, -5)}  # on the straight route an empty survey would take
    monkeypatch.setattr(feed, '_foreign_ports', lambda *_: set())
    monkeypatch.setattr(feed.live_base, 'occupied_tiles',
                        lambda *_a, include_clutter=False, **_k: rocks if include_clutter else set())

    pipes, _ = feed._pipe_routes(None, m, parents)
    tiles = {feed._tile((a['position']['x'], a['position']['y'])) for a in pipes}
    assert tiles and not tiles & rocks
