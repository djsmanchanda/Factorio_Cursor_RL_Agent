# Path: tests/test_science_feedstocks.py | Purpose: Verify dedicated science source routing, durable construction and restart evidence.
import json
from types import SimpleNamespace

import pytest

from orchestrator import science_feedstocks as feed, stage_chemical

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
    monkeypatch.setattr(feed.live_base, 'occupied_tiles', lambda *a, **k: set())
    monkeypatch.setattr(feed, '_recipe_ready', lambda *a: None)
    monkeypatch.setattr(stage_chemical, '_ensure_plan_construction_coverage', lambda *a, **k: None)
    def targets(m):
        return {(a['entity'], feed._position(a)) for a in m['phases'][0]['actions']}
    def state(client, surface, force, placements):
        return {p: 'installed' if p in installed else 'pending' if p in pending else 'unplaced' for p in placements}
    def submit(client, bridge, surface, plan, name, emit, **kwargs):
        assert kwargs['require_funded'] and callable(kwargs['stage_coverage'])
        assert all(a['action_type'] == 'place_ghost' for a in plan['phases'][0]['actions'])
        kwargs['stage_coverage']()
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
    assert feed.verified_ore_drill_positions(None, bridge, 'nauvis', 'player', 'iron-ore') == ((0.5, 0.5),)
    assert feed.science_feedstock_endpoint(*args, source_key='inserter') is None
    monkeypatch.setattr(feed, '_observe', lambda client, m, parents:
                        'depleted ore' if m['item'] == 'iron-ore' else observe(client, m, parents))
    with pytest.raises(feed.StuckError) as err:
        feed.ensure_science_feedstock(*args, (999, 999), source_key='gears')
    assert err.value.code == 'science_source_depleted'
    assert err.value.state == 'supply_wait'
    assert err.value.details['drill'] == [0.5, 0.5]
    assert err.value.details['outlet'] == [2.5, 0.5, 'east']
    assert len(submitted) == 3
    monkeypatch.setattr(feed, '_observe', observe)
    installed -= old
    assert feed.science_feedstock_endpoint(*args, source_key='gears') is None
    assert not feed.verified_ore_drill_positions(None, bridge, 'nauvis', 'player', 'iron-ore')


def test_unfunded_draft_moves_when_another_plan_builds_its_drill(tmp_path, monkeypatch):
    bridge = SimpleNamespace(episode_id='test', script_output=tmp_path)
    old, new = (57.5, 26.5), (60.5, 24.5)
    occupied, released, submissions = set(), [], []
    args = (None, bridge, 'nauvis', 'player', 'copper-ore')
    key = feed._key('copper-ore', 'automation-science-pack/copper-plate')
    _, path = feed._identity(bridge, 'nauvis', 'player')

    def current():
        return feed._load(path, 'test')['sources'][key]

    def submit(_client, _bridge, _surface, plan, _name, _emit, *, stage_coverage, **kwargs):
        assert kwargs['require_funded']
        submissions.append(plan['phases'][0]['actions'])
        if len(submissions) == 1:
            raise feed.StuckError('missing transport belt', code='material_shortage')
        stage_coverage()

    monkeypatch.setattr(feed, '_solid_raw_site', lambda *_: (new if old in occupied else old, 'east'))
    monkeypatch.setattr(feed, '_placeable', lambda _, actions: all(feed._position(a) not in occupied for a in actions))
    monkeypatch.setattr(feed, '_observe', lambda *_: 'hardware')
    monkeypatch.setattr(feed, '_states', lambda _, actions: {
        (a['entity'], feed._position(a)): 'installed' if feed._position(a) in occupied else 'unplaced'
        for a in actions
    })
    monkeypatch.setattr(feed, '_recipe_ready', lambda *_: None)
    monkeypatch.setattr(feed, 'active_material_ledger', lambda: SimpleNamespace(fail=released.append))
    monkeypatch.setattr(feed, '_submit', submit)
    monkeypatch.setattr(stage_chemical, '_ensure_plan_construction_coverage', lambda *a, **k: None)

    def advance():
        return feed.ensure_science_feedstock(*args, (0, 0), source_key='automation-science-pack/copper-plate')

    with pytest.raises(feed.StuckError, match='missing transport belt'):
        advance()
    draft = current()
    assert tuple(draft['manifest']['centre']) == old

    occupied.add(old)
    assert feed.science_feedstock_endpoint(*args, source_key='automation-science-pack/copper-plate') is None
    with pytest.raises(feed.StuckError, match='awaits installed hardware'):
        advance()
    assert [feed._position(a) for a in submissions[-1]] == [new, (62.5, 24.5)]
    assert draft['dispatch_started'] is False
    assert current()['manifest']['centre'] == list(new)
    assert current()['dispatch_started'] is True
    assert released == [f"science_source_copper-ore_{draft['sha256'][:12]}"]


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
    pipes, taps = feed._pipe_routes(None, sulfur, parents)
    assert not taps
    feed._validate_links(sulfur, parents, pipes)
    assert pipes and {a['entity'] for a in pipes} == {'pipe'}
    assert {feed._tile(feed._position(a)) for a in pipes}.isdisjoint(forbidden)
    with pytest.raises(ValueError, match='Merged pipes'):
        feed._validate_links(sulfur, parents, pipes + [feed._ghost('pipe', (4.5, 2.5))])


def test_sulfur_pipes_leave_a_straight_belt_exit(monkeypatch):
    sulfur = feed._manifest('sulfur', 'chemical-science-pack', (4.5, 4.5), 'east', [])
    parents = {'water': {'item': 'water', 'endpoint': (0.5, -5.5)},
               'petroleum-gas': {'item': 'petroleum-gas', 'endpoint': (8.5, 8.5)}}
    # Like the Starship sulfur plant, the gas port can only be reached around
    # the output side of the plant from this part of the trunk.
    wall = {(x, 1) for x in range(5, 11)} | {(7, y) for y in range(5, 10)}
    monkeypatch.setattr(feed.live_base, 'occupied_tiles', lambda *_: wall)
    monkeypatch.setattr(feed, '_foreign_ports', lambda *_: set())

    pipes, taps = feed._pipe_routes(None, sulfur, parents)

    assert not taps
    feed._validate_links(sulfur, parents, pipes)
    tiles = {feed._tile(feed._position(a)) for a in pipes}
    assert tiles.isdisjoint({(8, 4), (9, 4)})


def test_drill_survey_skips_sites_with_a_blocked_second_outlet_tile(monkeypatch):
    occupied = (4, 0)

    def query(_client, name, geometry, _lua):
        if name == 'placements':
            return 'blocked' if any(feed._tile(feed._position(a)) == occupied for a in geometry) else 'clear'
        if any(feed._tile(feed._position(a)) == occupied for a in geometry['layouts']['east']):
            return '[10.5, 0.5, "east"]'
        return '[0.5, 0.5, "east"]'

    monkeypatch.setattr(feed, '_query', query)

    drill = feed._choose_manifest(None, 'iron-ore', 'rail/steel-plate/iron-plate', (0, 0), {}, {})

    assert drill['centre'] == [10.5, 0.5]


def test_ore_smelter_siting_requires_power_space_before_funding(monkeypatch):
    ore = feed._manifest('iron-ore', 'iron-stick/iron-plate', (0.5, 0.5), 'east', [])
    deposit = {(x, y) for x in range(-30, 31) for y in range(-8, 31)}

    def occupied(_client, _surface, _low, _high, *, include_resources):
        assert include_resources
        return deposit.copy()

    monkeypatch.setattr(feed.live_base, 'occupied_tiles', occupied)
    monkeypatch.setattr(feed.live_base, 'nearest_powered_pole', lambda *_: None)
    monkeypatch.setattr(feed, '_placeable', lambda *_: True)

    def site():
        return feed._choose_manifest(None, 'iron-plate', 'iron-stick', (0, 0), {'iron-ore': ore}, {})

    assert site()['direction'] == 'north'
    deposit.update((x, y) for x in range(-30, 31) for y in range(-30, -8))
    with pytest.raises(feed.StuckError, match='no ore-safe power hookup'):
        site()


def test_sulfur_retries_sites_on_the_source_side_of_terrain(monkeypatch):
    parents = {fluid: {'item': fluid, 'endpoint': point} for fluid, point in (
        ('water', (0.5, 0.5)), ('petroleum-gas', (100.5, 0.5)))}
    surveys = []

    def clear_areas(_client, _surface, anchors, *_shape, **_options):
        surveys.append(anchors)
        return {anchors[0]: (50, -65) if len(surveys) == 1 else (10, 6)}

    monkeypatch.setattr(feed.live_base, 'find_clear_areas', clear_areas)
    monkeypatch.setattr(feed.live_base, 'occupied_tiles', lambda *_: {(x, -45) for x in range(-80, 150)})
    monkeypatch.setattr(feed, '_foreign_ports', lambda *_: set())
    monkeypatch.setattr(feed, '_placeable', lambda *_: True)

    plant = feed._choose_manifest(None, 'sulfur', 'chemical-science-pack', (0, 0), parents, {})
    assert len(surveys) == 2 and surveys[0][0] == (50, 0) and surveys[1][0] == (10, 0)
    assert plant['centre'] == [14.5, 10.5]


def test_branch_uses_the_connected_trunks_remaining_span():
    from core.fluid_systems import MAX_PIPELINE_SPAN, validate_pipeline_span

    trunk = {(x, 0) for x in range(MAX_PIPELINE_SPAN)}
    wall = {(x, 3) for x in range(8)}
    link, segments = feed.plan_shortest_fluid_chain_link(
        (0, 0), [(2, 5)], 'petroleum-gas', foreign=[{'fluid': 'petroleum-gas', 'tiles': sorted(trunk)}],
        hard_tiles=(trunk - {(0, 0)}) | wall, clearance=0, respect_pipeline_span=True,
    )
    added = {feed._tile(feed._position(action)) for action in link['phases'][0]['actions']}
    assert added.isdisjoint(trunk | wall)
    assert (8, 3) in added
    validate_pipeline_span([*trunk, *segments[0]['tiles']])


def test_petroleum_branch_requires_the_owned_tap_and_rechecks_it_before_dispatch(monkeypatch):
    item = 'sulfur'
    tap = (5, -5)
    parents = {'water': {'item': 'water', 'endpoint': [0.5, 2.5]},
               'petroleum-gas': {'item': 'petroleum-gas', 'endpoint': [20.5, -4.5]}}
    trunk = {(x, -5) for x in range(5, 21)}
    branch = {(5, y) for y in range(-4, 2)} | {(1, 2), (2, 2)}
    pipes = [feed._ghost('pipe', feed._centre(p)) for p in sorted(branch)]
    plant = feed._manifest(item, 'chemical-science-pack', (4.5, 4.5), 'east', pipes,
                           {'petroleum-gas': list(feed._centre(tap))})
    feed._validate_links(plant, parents, pipes, owned_pipes=trunk)
    with pytest.raises(ValueError, match='outside the owned source segment'):
        feed._validate_links(plant, parents, pipes, owned_pipes=trunk - {(10, -5)})

    actions = plant['plan']['phases'][0]['actions']
    monkeypatch.setattr(feed, '_petroleum_segment', lambda *_: ({tap}, trunk))
    feed._check_petroleum_tap(None, plant, parents, actions)
    monkeypatch.setattr(feed, '_petroleum_segment', lambda *_: (set(), trunk))
    with pytest.raises(feed.StuckError, match='no longer connected'):
        feed._check_petroleum_tap(None, plant, parents, actions)
    monkeypatch.setattr(feed, '_petroleum_segment', lambda *_: ({tap}, trunk | {(5, -319)}))
    with pytest.raises(feed.StuckError, match='bounding box'):
        feed._check_petroleum_tap(None, plant, parents, actions)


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

    pipes, taps = feed._pipe_routes(None, plastic, parents)
    assert not taps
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
