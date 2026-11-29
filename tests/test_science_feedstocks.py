# Path: tests/test_science_feedstocks.py | Purpose: Verify dedicated science source routing, durable construction and restart evidence.
import json
from types import SimpleNamespace

import pytest

from orchestrator import science_feedstocks as feed

pytestmark = pytest.mark.deterministic


def _add(record, item, consumer, point, direction='east', pipes=()):
    manifest = feed._manifest(item, consumer, point, direction, [feed._ghost('pipe', p) for p in pipes])
    key = feed._key(item, consumer)
    record['sources'][key] = {'manifest': manifest, 'sha256': feed.plan_sha256(manifest)}
    return manifest


def test_source_resolution_advances_only_funded_missing_ghosts_and_rechecks_upstream(tmp_path, monkeypatch):
    bridge = SimpleNamespace(episode_id='test', script_output=tmp_path)
    installed, pending, submitted = set(), set(), []
    monkeypatch.setattr(feed, '_solid_raw_site', lambda *a: ((0.5, 0.5), 'east'))
    monkeypatch.setattr(feed, '_placeable', lambda *a: True)
    monkeypatch.setattr(feed, '_recipe_ready', lambda *a: None)
    def targets(m):
        return {(a['entity'], feed._position(a)) for a in m['phases'][0]['actions']}
    def state(client, surface, force, placements):
        return {p: 'installed' if p in installed else 'pending' if p in pending else 'unplaced' for p in placements}
    def submit(client, bridge, surface, plan, name, emit, **kwargs):
        assert kwargs['require_funded'] and callable(kwargs['stage_coverage'])
        assert all(a['action_type'] == 'place_ghost' for a in plan['phases'][0]['actions'])
        pending.update(targets(plan))
        submitted.append(plan)
    def observe(client, manifest, parents):
        return 'verified' if targets(manifest['plan']) <= installed else 'hardware'
    monkeypatch.setattr(feed, '_observe', observe)
    monkeypatch.setattr(feed.live_base, 'construction_entity_states', state)
    monkeypatch.setattr(feed, '_submit', submit)
    args = (None, bridge, 'nauvis', 'player', 'iron-plate')
    def advance_wait():
        with pytest.raises(feed.StuckError) as err:
            feed.ensure_science_feedstock(*args, (0, 0), source_key='gears')
        assert err.value.state == 'constructing'
    assert feed.science_feedstock_endpoint(*args, source_key='gears') is None
    assert not list(tmp_path.iterdir())
    advance_wait()
    assert len(submitted) == 1
    old = set(pending)
    lost = next(t for t in pending if t[0] == 'transport-belt')
    pending.remove(lost)
    advance_wait()
    assert targets(submitted[-1]) == {lost}
    # Merely pending jobs do not spend again. The same exact episode geometry survives a retry.
    advance_wait()
    assert len(submitted) == 2
    installed.update(pending)
    pending.clear()
    advance_wait()
    assert len(submitted) == 3
    installed.update(pending)
    actual = feed.ensure_science_feedstock(*args, (999, 999), source_key='gears')
    assert actual == (9.5, 0.5, 'east')
    assert feed.science_feedstock_endpoint(*args, source_key='gears') == actual
    assert feed.science_feedstock_endpoint(*args, source_key='inserter') is None
    installed -= old
    assert feed.science_feedstock_endpoint(*args, source_key='gears') is None


def test_rehashed_requester_disconnect_and_scope_laundering_are_rejected(tmp_path):
    data = feed._load(tmp_path/'missing', 'a')
    root = _add(data, 'crude-oil', '', (2.5, 8.5), 'north')
    child = _add(data, 'petroleum-gas', '', (0.5, 0.5), pipes=[(1.5, 4.5),(1.5, 5.5)])
    def encode():
        for rec in data['sources'].values():
            rec['sha256'] = feed.plan_sha256(rec['manifest'])
        return json.dumps(data).encode()
    assert feed.decode_feedstock_record(encode(), 'a') == data
    with pytest.raises(ValueError, match='scope'):
        feed.decode_feedstock_record(encode(), 'b')
    root['plan']['phases'][0]['actions'][1]['entity'] = 'requester-chest'
    with pytest.raises(ValueError, match='hardware'):
        feed.decode_feedstock_record(encode(), 'a')
    root['plan']['phases'][0]['actions'][1]['entity'] = 'pipe'
    child['plan']['phases'][0]['actions'].pop()
    with pytest.raises(ValueError, match='Disconnected'):
        feed.decode_feedstock_record(encode(), 'a')


def test_sulfur_route_uses_disjoint_water_and_gas_pipelines_around_live_foreign_ports(monkeypatch):
    sulfur = feed._manifest('sulfur', 'chemical-science-pack', (4.5, 4.5), 'east', [])
    parents = {i: {'item': i, 'endpoint': p} for i,p in
               [('water', (-2.5, -5.5)), ('petroleum-gas', (11.5,-5.5))]}
    forbidden = {(8,-2), (8,-3), (8,-4), (0,-1)}
    monkeypatch.setattr(feed.live_base, 'occupied_tiles', lambda *a, **k: {(5,-1),(5,-2)})
    monkeypatch.setattr(feed, '_foreign_ports', lambda *a: set(forbidden))
    pipes = feed._pipe_routes(None, sulfur, parents)
    feed._validate_links(sulfur, parents, pipes)
    assert pipes and {a['entity'] for a in pipes} == {'pipe'}
    assert {feed._tile(feed._position(a)) for a in pipes}.isdisjoint(forbidden)
    with pytest.raises(ValueError, match='Merged pipes'):
        feed._validate_links(sulfur, parents, pipes + [feed._ghost('pipe', (4.5, 2.5))])


def test_plastic_route_takes_a_longer_detour_when_the_shortest_exceeds_pipeline_span(monkeypatch):
    from core.fluid_systems import MAX_PIPELINE_SPAN

    plastic = feed._manifest('plastic-bar', 'advanced-circuit', (MAX_PIPELINE_SPAN + 0.5, 2.5), 'east', [])
    parents = {
        'coal': {'item': 'coal', 'endpoint': [MAX_PIPELINE_SPAN - 3.5, 2.5, 'east']},
        'petroleum-gas': {'item': 'petroleum-gas', 'endpoint': [0.5, 0.5]},
    }
    blocked = {(1, y) for y in range(-10, 2)} | {(0, 1)}
    monkeypatch.setattr(feed.live_base, 'occupied_tiles', lambda *_: set(blocked))
    monkeypatch.setattr(feed, '_foreign_ports', lambda *_: set())

    pipes = feed._pipe_routes(None, plastic, parents)
    feed._validate_links(plastic, parents, pipes)
    tiles = {feed._tile(feed._position(pipe)) for pipe in pipes}
    assert all(0 <= x < MAX_PIPELINE_SPAN for x, _ in tiles)
    assert (1, -11) in tiles
    assert tiles.isdisjoint(blocked)


def test_no_unsupported_or_foreign_source_even_if_inventory_contains_the_product(tmp_path):
    bridge = SimpleNamespace(script_output=tmp_path, episode_id='a')
    with pytest.raises(ValueError, match='feedstock'):
        feed.ensure_science_feedstock(None, bridge, 'nauvis', 'player', 'lubricant', (0,0))
    with pytest.raises(ValueError, match='Nauvis'):
        feed.science_feedstock_endpoint(None, bridge, 'other', 'player', 'plastic-bar')
    assert not list(tmp_path.iterdir())


def test_furnace_bends_the_parent_belt_only_after_its_exit(tmp_path):
    data = feed._load(tmp_path/'missing', 'turn')
    _add(data, 'iron-ore', 'gears/iron-plate', (0.5,0.5))
    # Ore flows east to (2.5,0.5). The next tile bends south toward the furnace.
    plate = _add(data, 'iron-plate', 'gears', (3.5,3.5), 'south')
    assert feed.decode_feedstock_record(json.dumps(data).encode(), 'turn') == data
    assert plate['endpoint'] == [3.5, 6.5, 'south']
    assert all('chest' not in a['entity'] for rec in data['sources'].values()
               for a in rec['manifest']['plan']['phases'][0]['actions'])
    # A different consumer cannot claim the same raw drill before bots finish.
    _add(data, 'iron-ore', 'inserters/iron-plate', (0.5,0.5))
    with pytest.raises(ValueError, match='Overlapping'):
        feed.decode_feedstock_record(json.dumps(data).encode(), 'turn')


def test_mine_smelter_uses_one_funded_ore_clear_substation_for_all_loads(monkeypatch):
    from orchestrator import autonomous_builder, construction_coverage as power
    from planners.infrastructure_geometry import footprint_tile_indices

    furnace = (24.5, -6.5)
    origin = (14.5, -8.5)
    loads = [(furnace, 3), ((22.5, -6.5), 1), ((26.5, -6.5), 1)]
    ore = {(x, y) for x in range(20, 29) for y in range(-11, -2)}
    occupied = ore | footprint_tile_indices(origin, 1) | {(18, -7), (19, -7)}
    supplied = []
    monkeypatch.setattr(power, '_PENDING_POWER_BRIDGES', {})
    monkeypatch.setattr(power.live_base, 'pole_network_id', lambda *_: None)
    monkeypatch.setattr(power.live_base, 'nearest_powered_pole', lambda *_, **__: (origin, 'medium-electric-pole'))
    monkeypatch.setattr(power.live_base, 'entity_at', lambda *_: {'name': 'electric-furnace'})
    monkeypatch.setattr(power.live_base, 'occupied_tiles', lambda *_, **__: set(occupied))
    monkeypatch.setattr(power.live_base, 'network_generation_kw', lambda *_: 500)
    monkeypatch.setattr(autonomous_builder, '_top_up_solar_generation', lambda *_, **__: False)

    def submit(_client, _bridge, _surface, plan, _name, _emit, *, require_funded):
        assert require_funded
        supplied.extend(plan['phases'][0]['actions'])

    monkeypatch.setattr(power, '_submit', submit)
    assert power.extend_power(None, None, 'nauvis', 'player', furnace, print, substation_loads=loads)
    [terminal] = supplied
    anchor = feed._position(terminal)
    assert terminal['entity'] == 'substation' and terminal['action_type'] == 'place_ghost'
    assert footprint_tile_indices(anchor, 2).isdisjoint(occupied)
    assert all(max(abs(anchor[0] - x), abs(anchor[1] - y)) < 9 + size / 2 for (x, y), size in loads)
