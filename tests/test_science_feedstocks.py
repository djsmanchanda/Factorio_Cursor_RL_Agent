# Path: tests/test_science_feedstocks.py | Purpose: Verify dedicated science source routing, durable construction and restart evidence.
import json
from types import SimpleNamespace

import pytest

from orchestrator import extraction_state, science_feedstocks as feed, stage_chemical
from orchestrator import operation_session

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


@pytest.mark.parametrize("conflict", ["installed", "reserved"])
def test_unfunded_draft_moves_when_another_plan_claims_its_drill(tmp_path, monkeypatch, conflict):
    bridge = SimpleNamespace(episode_id='test', script_output=tmp_path)
    old, new = (57.5, 26.5), (60.5, 24.5)
    occupied, district_tiles, released, submissions = set(), set(), [], []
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

    monkeypatch.setattr(feed, '_district_reserved_tiles', lambda _: district_tiles)
    monkeypatch.setattr(feed, '_solid_raw_site', lambda _c, _i, _n, reserved, _s:
                        (new if old in occupied or (57, 26) in reserved else old, 'east'))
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

    if conflict == "installed":
        occupied.add(old)
    else:
        district_tiles.add((57, 26))
    assert feed.science_feedstock_endpoint(*args, source_key='automation-science-pack/copper-plate') is None
    with pytest.raises(feed.StuckError, match='awaits installed hardware'):
        advance()
    assert [feed._position(a) for a in submissions[-1]] == [new, (62.5, 24.5)]
    assert draft['dispatch_started'] is False
    assert current()['manifest']['centre'] == list(new)
    assert current()['dispatch_started'] is True
    assert released == [f"science_source_copper-ore_{draft['sha256'][:12]}"]


def test_shared_mine_dispatch_excludes_owned_drill_before_physical_readiness(tmp_path, monkeypatch):
    bridge = SimpleNamespace(episode_id="test", script_output=tmp_path)
    _, path = feed._identity(bridge, "nauvis", "player")
    record = feed._load(path, "test")
    drill = (60.5, 22.5)
    belt = (62.5, 22.5)
    consumer = "logistic-science-pack/copper-plate"
    _add(record, "copper-ore", consumer, drill)
    source = record["sources"][feed._key("copper-ore", consumer)]
    source["dispatch_started"] = True
    draft = (57.5, 26.5)
    _add(record, "copper-ore", "automation-science-pack/copper-plate", draft)
    record["sources"][feed._key("copper-ore", "automation-science-pack/copper-plate")]["dispatch_started"] = False
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(record))

    session = SimpleNamespace(ops_dedicated_science_lines=True, bridge=bridge, client=None,
                              reference_point=(0, 0), emit=lambda _: None)
    monkeypatch.setattr(feed, "_observe", lambda *_: "power 60.5 22.5")

    def discover(_client, _bridge, _surface, _force, _recipe, _near, _emit, *,
                 expand, earmark_unfunded, dedicated_drill_positions):
        assert earmark_unfunded
        assert dedicated_drill_positions == (drill,)
        entities = [
            extraction_state.ExtractionEntity("drill", drill, built=expand),
            extraction_state.ExtractionEntity("belt", belt, built=expand),
        ]
        assert extraction_state._classify_direct_mines(entities, (0, 0))[0].output == (64.5, 24.5)
        return extraction_state._classify_direct_mines(entities, (0, 0), dedicated_drill_positions)

    monkeypatch.setattr(operation_session.ab, "build_mining_stage", discover)
    assert operation_session.DeterministicSession._mine(session, "copper-plate", expand=False) == []
    assert operation_session.DeterministicSession._mine(session, "copper-plate", expand=True) == []
    assert feed.science_feedstock_endpoint(None, bridge, "nauvis", "player", "copper-ore",
                                          source_key=consumer) is None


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


def _replacement_record(item, centre, direction, route_actions, turn, arrival, *, dispatch_started=True):
    cell, _, _ = feed._cell(item, centre, direction)
    to_endpoint = route_actions[-1]['direction'] if not route_actions else None
    del to_endpoint
    plan = feed._plan([*cell, *route_actions])
    return {
        'centre': list(centre),
        'direction': direction,
        'turn': list(turn),
        'arrival': arrival,
        'plan': plan,
        'sha256': feed.plan_sha256(plan),
        'dispatch_started': dispatch_started,
    }


def test_v1_ore_record_without_replacements_or_dispatch_started_remains_valid_and_owned(tmp_path):
    bridge = SimpleNamespace(episode_id='v1-ep', script_output=tmp_path)
    _, path = feed._identity(bridge, 'nauvis', 'player')
    path.parent.mkdir(parents=True)
    data = feed._load(path, 'v1-ep')
    _add(data, 'iron-ore', 'electronic-circuit/iron-plate', (18.5, -6.5), 'east')
    _add(data, 'iron-plate', 'electronic-circuit', (24.5, -6.5), 'east')
    path.write_text(json.dumps(data))

    decoded = feed.decode_feedstock_record(path.read_bytes(), 'v1-ep')
    assert decoded == data
    assert 'dispatch_started' not in decoded['sources'][feed._key('iron-ore', 'electronic-circuit/iron-plate')]
    assert 'replacements' not in decoded['sources'][feed._key('iron-ore', 'electronic-circuit/iron-plate')]
    assert feed.owned_ore_drill_positions(bridge, 'nauvis', 'player', 'iron-ore') == ((18.5, -6.5),)
    assert feed.owned_ore_drill_positions(bridge, 'nauvis', 'player', 'copper-ore') == ()


def test_decode_feedstock_record_validates_ore_replacements_strictly(tmp_path):
    data = feed._load(tmp_path / 'missing', 'rep-ep')
    ore = _add(data, 'iron-ore', 'electronic-circuit/iron-plate', (18.5, -6.5), 'east')
    _add(data, 'iron-plate', 'electronic-circuit', (24.5, -6.5), 'east')
    ore_entry = data['sources'][feed._key('iron-ore', 'electronic-circuit/iron-plate')]
    plate_entry = data['sources'][feed._key('iron-plate', 'electronic-circuit')]

    # Valid routed replacement with an underground-belt jump entering south side of (20.5, -6.5).
    route = [
        feed._ghost('transport-belt', (26.5, -15.5), direction='south'),
        feed._ghost('underground-belt', (26.5, -14.5), direction='south', underground_type='input'),
        feed._ghost('underground-belt', (26.5, -9.5), direction='south', underground_type='output'),
        feed._ghost('transport-belt', (26.5, -8.5), direction='west'),
        feed._ghost('transport-belt', (25.5, -8.5), direction='west'),
        feed._ghost('transport-belt', (24.5, -8.5), direction='west'),
        feed._ghost('transport-belt', (23.5, -8.5), direction='west'),
        feed._ghost('transport-belt', (22.5, -8.5), direction='west'),
        feed._ghost('transport-belt', (21.5, -8.5), direction='south'),
        feed._ghost('underground-belt', (21.5, -7.5), direction='south', underground_type='input'),
        feed._ghost('underground-belt', (21.5, -5.5), direction='south', underground_type='output'),
        feed._ghost('transport-belt', (21.5, -4.5), direction='west'),
        feed._ghost('transport-belt', (20.5, -4.5), direction='north'),
        feed._ghost('transport-belt', (20.5, -5.5), direction='north'),
    ]
    valid_rep = _replacement_record('iron-ore', (26.5, -18.5), 'south', route, (20.5, -5.5), 'north')
    ore_entry['replacements'] = [valid_rep]
    encoded = json.dumps(data).encode()
    assert feed.decode_feedstock_record(encoded, 'rep-ep') == data
    assert ore['endpoint'] == [20.5, -6.5, 'east']

    def expect_invalid(mutator, match):
        bad = json.loads(json.dumps(data))
        mutator(bad)
        with pytest.raises(ValueError, match=match):
            feed.decode_feedstock_record(json.dumps(bad).encode(), 'rep-ep')

    # Non-ore entries cannot carry replacements.
    expect_invalid(
        lambda d: d['sources'][feed._key('iron-plate', 'electronic-circuit')].__setitem__('replacements', [valid_rep]),
        'Changed science feedstock manifest',
    )
    # Unsubmitted primary source cannot carry replacements.
    expect_invalid(
        lambda d: d['sources'][feed._key('iron-ore', 'electronic-circuit/iron-plate')].__setitem__('dispatch_started', False),
        'Unsubmitted',
    )
    # Downstream apron tile (21.5, -6.5) is forbidden as an entry side.
    expect_invalid(
        lambda d: d['sources'][feed._key('iron-ore', 'electronic-circuit/iron-plate')]['replacements'].__setitem__(
            0, _replacement_record('iron-ore', (25.5, -6.5), 'west', [
                feed._ghost('transport-belt', (22.5, -6.5), direction='west'),
                feed._ghost('transport-belt', (21.5, -6.5), direction='west'),
            ], (21.5, -6.5), 'west')
        ),
        'entry side',
    )
    # Disconnected underground belt or chest insertion is rejected.
    bad_chest_route = [*route[:-1], feed._ghost('steel-chest', (20.5, -5.5))]
    expect_invalid(
        lambda d: d['sources'][feed._key('iron-ore', 'electronic-circuit/iron-plate')]['replacements'].__setitem__(
            0, _replacement_record('iron-ore', (26.5, -18.5), 'south', bad_chest_route, (20.5, -5.5), 'west')
        ),
        'hardware',
    )
    bad_ug = list(route)
    bad_ug[2] = feed._ghost('underground-belt', (26.5, -8.5), direction='south', underground_type='output')
    del bad_ug[3]
    expect_invalid(
        lambda d: d['sources'][feed._key('iron-ore', 'electronic-circuit/iron-plate')]['replacements'].__setitem__(
            0, _replacement_record('iron-ore', (26.5, -18.5), 'south', bad_ug, (20.5, -5.5), 'north')
        ),
        'underground span',
    )
    del plate_entry


def test_ore_replacement_surveys_batch_in_single_rcon_call_and_routes_around_blocked_sides(monkeypatch):
    from orchestrator import stage_transport
    from orchestrator.live_base import TransportOccupancySnapshot
    from planners.transport_occupancy import Occupant, RouteOccupancy

    m = feed._manifest('iron-ore', 'electronic-circuit/iron-plate', (18.5, -6.5), 'east', [])
    # Synthetic geometry matching tick-2102490: west=(19,-7) old drill, north=(20,-8) sibling drill,
    # east=(21,-7) downstream intake, south=(20,-6) clear with ingress=(21,-6) arrival='west'.
    blocked_tiles = {
        (17, -8), (18, -8), (19, -8), (17, -7), (18, -7), (19, -7), (17, -6), (18, -6), (19, -6),
        (20, -10), (21, -10), (22, -10), (20, -9), (21, -9), (22, -9), (20, -8), (21, -8), (22, -8),
        (21, -7), (22, -7), (20, -5), (19, -6),
    }
    reserved = {tile: 'reserved' for tile in blocked_tiles}
    survey_calls = []

    def fake_query(_client, name, value, _lua):
        survey_calls.append((name, value))
        if name == 'placements':
            return json.dumps([
                (int(a['position']['x'] - 0.5), int(a['position']['y'] - 0.5)) not in blocked_tiles
                for a in value
            ])
        assert value['item'] == 'iron-ore' and value['near'] == [18.5, -6.5]
        return json.dumps({
            'has_grid': True,
            'candidates': [
                [36.5, -13.5, 'north', [{'kind': 'existing', 'name': 'substation', 'position': [40.0, -14.0]}]],
            ],
        })

    occupants = tuple(Occupant('live_entity', frozenset({tile}), name='electric-mining-drill')
                      for tile in blocked_tiles)
    monkeypatch.setattr(feed, '_query', fake_query)
    monkeypatch.setattr(feed.live_base, 'belt_underground_reach', lambda *_: 5)
    monkeypatch.setattr(
        stage_transport.live_base, 'transport_occupancy_snapshot',
        lambda *_a, **_k: TransportOccupancySnapshot(observations=(), occupancy=RouteOccupancy(occupants)),
    )

    rep, reason = feed._choose_ore_replacement(object(), 'iron-ore', m, reserved)
    assert reason is None and rep is not None
    # Exactly 1 batched entry-side query + 1 batched candidate/power survey query.
    assert len(survey_calls) == 2
    assert rep['centre'] == [36.5, -13.5]
    assert rep['direction'] == 'north'
    assert rep['turn'] == [20.5, -5.5]
    assert rep['arrival'] == 'west'
    assert rep['dispatch_started'] is False
    assert m['endpoint'] == [20.5, -6.5, 'east']
    actions = rep['plan']['phases'][0]['actions']
    assert actions[0]['entity'] == 'electric-mining-drill'
    assert actions[-1] == feed._ghost('transport-belt', (20.5, -5.5), direction='north')
    assert actions[-2] == feed._ghost('transport-belt', (21.5, -5.5), direction='west')


def test_ore_replacement_verifies_power_after_routing_and_avoids_bootstrap_districts(tmp_path, monkeypatch):
    from orchestrator import autonomous_builder, stage_transport
    from orchestrator.bootstrap_district import BootstrapDistrictLedger, REQUIRED_RESERVATION_ROLES
    from orchestrator.live_base import TransportOccupancySnapshot
    from planners.transport_occupancy import RouteOccupancy

    ledger = BootstrapDistrictLedger(
        tmp_path / 'script-output', episode_id='dist-ep', surface='nauvis', force='player',
        bootstrap_profile='reduced-v1',
    )
    district_actions = [feed._ghost('transport-belt', (22.5, -5.5), direction='south')]
    ledger.record_pioneer('iron-plate', 'iron-ore', district_actions)
    ledger.provision(
        'iron-plate',
        reservations={role: frozenset({(200, 200)}) for role in REQUIRED_RESERVATION_ROLES},
        replacement_origin=(-50.0, -50.0), replacement_provider=(-47.5, -50.5),
        replacement_furnaces=1, replacement_actions=district_actions,
    )
    bridge = SimpleNamespace(episode_id='dist-ep', script_output=tmp_path / 'script-output')
    monkeypatch.setattr(autonomous_builder, '_BOOTSTRAP_DISTRICT_LEDGER', ledger)

    m = feed._manifest('iron-ore', 'electronic-circuit/iron-plate', (18.5, -6.5), 'east', [])
    data = feed._load(tmp_path / 'missing', 'dist-ep')
    data['sources'][feed._key('iron-ore', 'electronic-circuit/iron-plate')] = {
        'manifest': m, 'sha256': feed.plan_sha256(m),
    }
    reserved = feed._reserved_tiles(data, bridge=bridge)
    assert (22, -6) in reserved
    assert not feed._district_reserved_tiles(SimpleNamespace(episode_id='other-ep'))

    # Candidate A has only one new pole at (22.5, -13.5), which its route steps onto!
    # Candidate B has an unobstructed new pole at (31.5, -13.5).
    def fake_query(_client, name, value, lua):
        if name == 'placements':
            return json.dumps([True] * len(value)) if 'table_to_json' in lua else 'clear'
        return json.dumps({
            'has_grid': True,
            'candidates': [
                [24.5, -13.5, 'west', [{'kind': 'new', 'name': 'medium-electric-pole', 'position': [22.5, -13.5]}]],
                [29.5, -13.5, 'west', [{'kind': 'new', 'name': 'medium-electric-pole', 'position': [31.5, -13.5]}]],
            ],
        })

    monkeypatch.setattr(feed, '_query', fake_query)
    monkeypatch.setattr(feed.live_base, 'belt_underground_reach', lambda *_: 5)
    monkeypatch.setattr(
        stage_transport.live_base, 'transport_occupancy_snapshot',
        lambda *_a, **_k: TransportOccupancySnapshot(observations=(), occupancy=RouteOccupancy(())),
    )
    # Candidate A's post-route fallback finds no remaining ore-safe pole.
    monkeypatch.setattr(feed, '_has_ore_power_hookup', lambda *_a, **_k: None)

    rep, reason = feed._choose_ore_replacement(object(), 'iron-ore', m, reserved)
    assert reason is None and rep is not None
    assert rep['centre'] == [29.5, -13.5]
    # Route must avoid BootstrapDistrictLedger.planned_placement_tiles() at (22, -6).
    rep_tiles = {tile for a in rep['plan']['phases'][0]['actions'] for tile in feed.entity_footprint_tiles(a)}
    assert (22, -6) not in rep_tiles


def test_depleted_ore_walk_repairs_through_funding_construction_power_and_observation(tmp_path, monkeypatch):
    from orchestrator import stage_transport
    from orchestrator.bootstrap_district import BootstrapDistrictLedger, REQUIRED_RESERVATION_ROLES
    from orchestrator.live_base import TransportOccupancySnapshot
    from planners.transport_occupancy import RouteOccupancy

    script_output = tmp_path / 'script-output'
    ledger = BootstrapDistrictLedger(
        script_output, episode_id='repair-ep', surface='nauvis', force='player',
        bootstrap_profile='reduced-v1',
    )
    district_belt = feed._ghost('transport-belt', (22.5, -5.5), direction='south')
    ledger.record_pioneer('iron-plate', 'iron-ore', [district_belt])
    ledger.provision(
        'iron-plate',
        reservations={role: frozenset({(200, 200)}) for role in REQUIRED_RESERVATION_ROLES},
        replacement_origin=(-50.0, -50.0), replacement_provider=(-47.5, -50.5),
        replacement_furnaces=1, replacement_actions=[district_belt],
    )
    bridge = SimpleNamespace(episode_id='repair-ep', script_output=script_output, bootstrap_districts=ledger)
    session = SimpleNamespace(client=object(), bridge=bridge)

    _, path = feed._identity(bridge, 'nauvis', 'player')
    path.parent.mkdir(parents=True)
    record = feed._load(path, 'repair-ep')
    ore_m = _add(record, 'iron-ore', 'electronic-circuit/iron-plate', (18.5, -6.5), 'east')
    path.write_text(json.dumps(record))

    installed, powered, funded = set(), False, False
    coverage_reserved, power_calls, completed_owners = [], [], []
    observed_queries = []

    for a in ore_m['plan']['phases'][0]['actions']:
        installed.add((a['entity'], feed._position(a)))

    def fake_query(_client, name, value, lua):
        if name == 'placements':
            return json.dumps([True] * len(value)) if 'table_to_json' in lua else 'clear'
        if isinstance(value, dict) and 'power_offsets' in value:
            return json.dumps({
                'has_grid': True,
                'candidates': [
                    [36.5, -13.5, 'north', [{'kind': 'new', 'name': 'medium-electric-pole', 'position': [34.5, -13.5]}]],
                ],
            })
        if isinstance(value, dict) and 'cell' in value:
            observed_queries.append(value)
            if not value.get('replacements'):
                return 'depleted ore'
            rep_actions = value['replacements'][-1]['actions']
            if not all((a['entity'], feed._position(a)) in installed for a in rep_actions):
                return 'hardware'
            if not powered:
                return 'power 36.5 -13.5'
            return 'verified'
        raise AssertionError(f'Unexpected query: {name}')

    def fake_states(_client, _surface, _force, placements):
        return {p: 'installed' if p in installed else 'unplaced' for p in placements}

    def fake_coverage(_client, _bridge, _surface, _force, _plan, _emit, *, reserved_tiles):
        coverage_reserved.append(set(reserved_tiles))

    def fake_submit(_client, _bridge, _surface, plan, _name, _emit, *, require_funded, stage_coverage):
        assert require_funded
        if not funded:
            raise feed.StuckError('short underground belts', code='material_shortage', state='supply_wait')
        stage_coverage()
        for a in plan['phases'][0]['actions']:
            installed.add((a['entity'], feed._position(a)))

    def fake_extend_power(_client, _bridge, _surface, _force, pos, _emit, *, reserved_tiles, substation_loads):
        nonlocal powered
        power_calls.append((pos, set(reserved_tiles), substation_loads))
        powered = True
        return True

    active_owners = set()
    fake_ledger = SimpleNamespace(
        project_is_active=lambda owner: owner in active_owners,
        complete=lambda owner: (active_owners.discard(owner), completed_owners.append(owner)),
        fail=lambda owner: active_owners.discard(owner),
    )

    monkeypatch.setattr(feed, '_query', fake_query)
    monkeypatch.setattr(feed.live_base, 'construction_entity_states', fake_states)
    monkeypatch.setattr(feed.live_base, 'belt_underground_reach', lambda *_: 5)
    monkeypatch.setattr(
        stage_transport.live_base, 'transport_occupancy_snapshot',
        lambda *_a, **_k: TransportOccupancySnapshot(observations=(), occupancy=RouteOccupancy(())),
    )
    monkeypatch.setattr(stage_chemical, '_ensure_plan_construction_coverage', fake_coverage)
    monkeypatch.setattr(feed, '_submit', fake_submit)
    monkeypatch.setattr(feed, 'extend_power', fake_extend_power)
    monkeypatch.setattr(feed, 'active_material_ledger', lambda: fake_ledger)

    # 1. Depletion triggers replacement siting; shortage leaves dispatch_started=False.
    with pytest.raises(feed.StuckError) as err:
        feed.ensure_science_feedstock(session.client, bridge, 'nauvis', 'player', 'iron-ore', (0, 0),
                                      source_key='electronic-circuit/iron-plate')
    assert err.value.code == 'material_shortage'
    assert feed.owned_ore_drill_positions(bridge, 'nauvis', 'player', 'iron-ore') == ((18.5, -6.5),)
    assert feed.installed_feedstock_counts(session, {('science_feedstock', feed._key('iron-ore', 'electronic-circuit/iron-plate'), record['sources'][feed._key('iron-ore', 'electronic-circuit/iron-plate')]['sha256']): 2}) == {}

    # 2. Funded retry dispatches replacement ghosts, marks dispatch_started=True, and awaits build.
    funded = True
    with pytest.raises(feed.StuckError) as err:
        feed.ensure_science_feedstock(session.client, bridge, 'nauvis', 'player', 'iron-ore', (0, 0),
                                      source_key='electronic-circuit/iron-plate')
    assert err.value.code == 'science_source_construction'
    stored = feed.decode_feedstock_record(path.read_bytes(), 'repair-ep')
    rep = stored['sources'][feed._key('iron-ore', 'electronic-circuit/iron-plate')]['replacements'][0]
    assert rep['dispatch_started'] is True
    assert (22, -6) in coverage_reserved[-1]
    assert feed.owned_ore_drill_positions(bridge, 'nauvis', 'player', 'iron-ore') == ((18.5, -6.5), (36.5, -13.5))
    counts = feed.installed_feedstock_counts(session, {})
    assert counts[('science_feedstock', feed._key('iron-ore', 'electronic-circuit/iron-plate'), rep['sha256'])] == len(rep['plan']['phases'][0]['actions'])

    # 3. Installed replacement awaits power hookup with reserved district + belt tiles.
    active_owners.add(f'science_source_iron-ore_{rep["sha256"][:12]}')
    with pytest.raises(feed.StuckError) as err:
        feed.ensure_science_feedstock(session.client, bridge, 'nauvis', 'player', 'iron-ore', (0, 0),
                                      source_key='electronic-circuit/iron-plate')
    assert err.value.code == 'science_source_power'
    assert power_calls[0][0] == (36.5, -13.5)
    assert (22, -6) in power_calls[0][1]
    assert power_calls[0][2] == (((36.5, -13.5), 3),)

    # 4. Powered replacement verifies through the preserved outlet and updates drill sets.
    endpoint = feed.ensure_science_feedstock(session.client, bridge, 'nauvis', 'player', 'iron-ore', (0, 0),
                                             source_key='electronic-circuit/iron-plate')
    assert endpoint == (20.5, -6.5, 'east')
    assert observed_queries[-1]['replacements'][0]['centre'] == [36.5, -13.5]
    assert completed_owners == [f'science_source_iron-ore_{rep["sha256"][:12]}']
    assert feed.verified_ore_drill_positions(session.client, bridge, 'nauvis', 'player', 'iron-ore') == (
        (18.5, -6.5), (36.5, -13.5)
    )
    assert feed.owned_ore_drill_positions(bridge, 'nauvis', 'player', 'iron-ore') == (
        (18.5, -6.5), (36.5, -13.5)
    )


def _shared_world(tmp_path, monkeypatch, *, blocked=lambda action: False):
    """Funded ghosts install on the next call; every installed source reads back verified."""
    bridge = SimpleNamespace(episode_id='test', script_output=tmp_path)
    installed, submitted = set(), []
    sites = [(x + 0.5, 0.5) for x in range(0, 1000, 100)]

    def targets(plan):
        return {(a['entity'], feed._position(a)) for a in plan['phases'][0]['actions']}

    def submit(_client, _bridge, _surface, plan, _name, _emit, *, stage_coverage, **kwargs):
        stage_coverage()
        submitted.append(plan)
        installed.update(targets(plan))

    monkeypatch.setattr(feed, '_solid_raw_site', lambda _c, _i, _n, reserved, _s=None: next(
        (site, 'east') for site in sites if feed._tile(site) not in reserved))
    monkeypatch.setattr(feed, '_placeable', lambda _c, actions: not any(map(blocked, actions)))
    monkeypatch.setattr(feed, '_district_reserved_tiles', lambda _b: set())
    monkeypatch.setattr(feed, '_has_smelter_power_site', lambda *a: True)
    monkeypatch.setattr(feed, '_recipe_ready', lambda *a: None)
    monkeypatch.setattr(feed, '_states', lambda _c, actions: {
        (a['entity'], feed._position(a)): 'installed' if (a['entity'], feed._position(a)) in installed
        else 'unplaced' for a in actions})
    monkeypatch.setattr(feed, '_observe', lambda _c, m, _p, **_k:
                        'verified' if targets(m['plan']) <= installed else 'hardware')
    monkeypatch.setattr(feed, '_observe_branch', lambda _c, m:
                        'verified' if targets(m['plan']) <= installed else 'hardware')
    monkeypatch.setattr(feed, '_submit', submit)
    monkeypatch.setattr(stage_chemical, '_ensure_plan_construction_coverage', lambda *a, **k: None)

    def ensure(item, consumer, shared=True):
        for _ in range(12):
            try:
                return feed.ensure_science_feedstock(None, bridge, 'nauvis', 'player', item, (0, 0),
                                                     source_key=consumer, shared=shared)
            except feed.StuckError as error:
                assert error.state == 'constructing', error
        raise AssertionError('source never verified')

    _, path = feed._identity(bridge, 'nauvis', 'player')

    def sources():
        return feed.decode_feedstock_record(path.read_bytes(), 'test')['sources']
    return bridge, ensure, sources, submitted


def test_shared_steel_taps_one_owned_chain_with_distinct_verified_outlets(tmp_path, monkeypatch):
    bridge, ensure, sources, submitted = _shared_world(tmp_path, monkeypatch)
    furnace = ensure('steel-plate', 'electric-furnace')
    roots = dict(sources())
    rail = ensure('steel-plate', 'rail')
    record = sources()
    branch = record[feed._key('steel-plate', 'rail')]
    assert {k: v for k, v in record.items() if k != feed._key('steel-plate', 'rail')} == roots
    assert branch['manifest']['branch_of'] == feed._key('steel-plate', 'electric-furnace')
    side = branch['manifest']['direction']
    assert side in {'north', 'south'} and furnace[2] == 'east'
    # The tap sits beside the outlet and lifts onto the consumer's own belt two tiles out.
    arm, belt = submitted[-1]['phases'][0]['actions']
    assert feed._position(arm) == feed._shift(furnace, side, 1) and arm['direction'] == feed.opposite(side)
    assert rail == (*feed._shift(furnace, side, 2), side) and rail[:2] != furnace[:2]
    aprons = [{feed._tile(p) for p in feed._outlet_apron({'endpoint': list(e)})} for e in (furnace, rail)]
    assert not aprons[0] & aprons[1]
    for consumer, outlet in (('electric-furnace', furnace), ('rail', rail)):
        assert feed.science_feedstock_endpoint(None, bridge, 'nauvis', 'player', 'steel-plate',
                                               source_key=consumer) == outlet
    assert len(feed.verified_ore_drill_positions(None, bridge, 'nauvis', 'player', 'iron-ore')) == 1
    assert feed.owned_ore_drill_positions(bridge, 'nauvis', 'player', 'iron-ore') == ((0.5, 0.5),)
    # Restart reads the same branch from the record without rebuilding.
    count = len(submitted)
    assert ensure('steel-plate', 'rail') == rail and len(submitted) == count


def test_shared_stone_feeds_a_smelter_and_leaves_an_ore_side_for_repair(tmp_path, monkeypatch):
    bridge, ensure, sources, _ = _shared_world(tmp_path, monkeypatch)
    stone = ensure('stone', 'rail')
    ensure('stone-brick', 'electric-furnace')
    tap = sources()[feed._key('stone', 'electric-furnace/stone-brick')]['manifest']
    assert tap['branch_of'] == feed._key('stone', 'rail') and tap['source'] == list(stone)
    # The ore root has one side left, so the next consumer taps the branch belt instead.
    ensure('stone', 'assembler')
    third = sources()[feed._key('stone', 'assembler')]['manifest']
    assert third['branch_of'] == feed._key('stone', 'electric-furnace/stone-brick')
    assert len([s for s in sources().values() if 'branch_of' not in s['manifest']]) == 2
    assert feed.owned_ore_drill_positions(bridge, 'nauvis', 'player', 'stone') == ((0.5, 0.5),)


def test_blocked_tap_falls_back_to_a_fresh_source_and_legacy_keeps_per_consumer_chains(tmp_path, monkeypatch):
    _, ensure, sources, _ = _shared_world(tmp_path / 'blocked', monkeypatch,
                                          blocked=lambda a: a.get('direction') in {'north', 'south'})
    first = ensure('iron-plate', 'gear')
    second = ensure('iron-plate', 'pipe', shared=True)
    assert first != second and not any('branch_of' in s['manifest'] for s in sources().values())
    blocked_keys = set(sources())

    _, ensure, sources, _ = _shared_world(tmp_path / 'legacy', monkeypatch)
    ensure('iron-plate', 'gear', shared=False)
    ensure('iron-plate', 'pipe', shared=False)
    assert set(sources()) == blocked_keys
    assert all(set(s) <= {'manifest', 'sha256', 'dispatch_started'} and 'branch_of' not in s['manifest']
               for s in sources().values())


def test_decode_rejects_branches_that_overlap_redirect_or_cycle(tmp_path):
    data = feed._load(tmp_path / 'missing', 'a')
    root = _add(data, 'stone', 'rail', (0.5, 0.5))
    parent = feed._key('stone', 'rail')

    def branch(consumer, side, of=parent, source=None):
        m = feed._branch_manifest('stone', consumer, of, source or root['endpoint'], side)
        data['sources'][feed._key('stone', consumer)] = {'manifest': m, 'sha256': feed.plan_sha256(m)}
        return m

    def decode():
        return feed.decode_feedstock_record(json.dumps(data).encode(), 'a')
    branch('furnace', 'north')
    assert decode() == data
    with pytest.raises(ValueError, match='branch'):
        feed._branch_manifest('stone', 'x', parent, root['endpoint'], 'east')
    with pytest.raises(ValueError, match='branch'):
        feed._branch_manifest('water', 'x', parent, root['endpoint'], 'north')
    clash = branch('assembler', 'north')
    clash['consumer'] = 'assembler'
    with pytest.raises(ValueError, match='Overlapping'):
        decode()
    del data['sources'][feed._key('stone', 'assembler')]
    moved = branch('assembler', 'south')
    moved['plan']['phases'][0]['actions'][1]['direction'] = 'north'
    data['sources'][feed._key('stone', 'assembler')]['sha256'] = feed.plan_sha256(moved)
    with pytest.raises(ValueError, match='branch hardware'):
        decode()
    del data['sources'][feed._key('stone', 'assembler')]
    a, b = feed._key('stone', 'a'), feed._key('stone', 'b')
    branch('a', 'south', of=b, source=[50.5, 50.5, 'east'])
    branch('b', 'south', of=a, source=[60.5, 60.5, 'east'])
    with pytest.raises(ValueError, match='Cyclic'):
        decode()


@pytest.mark.parametrize(('smelting', 'ingredient'), [('steel-plate', 'iron-plate'), ('stone-brick', 'stone')])
def test_shared_smelter_rejects_taps_without_room_and_builds_fresh(tmp_path, monkeypatch, smelting, ingredient):
    bridge, ensure, sources, _ = _shared_world(tmp_path, monkeypatch)
    outlet = ensure(ingredient, 'other')
    real_placeable = feed._placeable
    blocked_furnaces = {
        centre
        for side in feed._perpendicular(outlet[2])
        for centre, _ in feed._solid_cell_candidates((*feed._shift(outlet, side, 2), side))
    }
    monkeypatch.setattr(feed, '_placeable', lambda client, actions: real_placeable(client, actions) and not any(
        a['entity'] == 'electric-furnace' and feed._position(a) in blocked_furnaces for a in actions
    ))
    ensure(smelting, 'consumer')
    dependency = sources()[feed._dependency_key(smelting, 'consumer', ingredient)]['manifest']
    assert 'branch_of' not in dependency
    assert tuple(dependency['endpoint']) != outlet


@pytest.mark.lua
def test_branch_readback_reports_each_disconnected_target():
    import shutil
    import subprocess

    lua = shutil.which('lua')
    if lua is None:
        pytest.skip('requires Lua')
    harness = """
local source={position={x=0.5,y=0.5}}
local arm={position={x=1.5,y=0.5},direction=1,status=0}
local belt={position={x=2.5,y=0.5},direction=2,belt_neighbours={inputs={}}}
function belt.get_transport_line() return {get_contents=function() return {} end} end
for _,e in ipairs({source,arm,belt}) do e.to_be_deconstructed=function() return false end end
local q={source={0.5,0.5},arm={1.5,0.5},belt={2.5,0.5},arm_direction='west',direction='east'}
local game={surfaces={nauvis={find_entities_filtered=function(filter)
    if not filter.position then return {} end
    return {({source,arm,belt})[math.floor(filter.position[1])+1]}
end}}}
local defines={direction={west=1,east=2},entity_status={no_power=1,not_plugged_in_electric_network=2}}
local rcon={print=print}
local function observe()
""" + feed._OBSERVE_BRANCH + """
end
observe()
arm.pickup_target=source
observe()
arm.pickup_target=nil
arm.drop_target=belt
observe()
arm.pickup_target=source
observe()
"""
    result = subprocess.run([lua, '-'], input=harness, capture_output=True, text=True, check=True)
    assert result.stdout.splitlines() == [
        'disconnected inserter', 'disconnected inserter drop', 'disconnected inserter pickup', 'verified',
    ]


def test_wave4a_raw_site_dispatch_reserves_power_for_drill_and_smelter(tmp_path, monkeypatch):
    # Decision 1165 selected this drill despite all 81 medium-pole sites being blocked.
    bad, good = (33.5, 6.5), (64.5, 6.5)
    ore = {(x, y) for x in range(19, 48) for y in range(-8, 22)}
    installed, submitted = set(), []
    bridge = SimpleNamespace(episode_id='wave4a-power', script_output=tmp_path)
    monkeypatch.setattr(feed, '_query', lambda *_: json.dumps([(*bad, 'east'), (*good, 'east')]))
    monkeypatch.setattr(feed, '_recipe_ready', lambda *_: None)
    monkeypatch.setattr(feed.live_base, 'nearest_powered_pole', lambda *_: ((53.5, 6.5), 'medium-electric-pole'))
    monkeypatch.setattr(feed.live_base, 'occupied_tiles', lambda *_, **__: ore)
    monkeypatch.setattr(feed, '_placeable', lambda *_: True)
    monkeypatch.setattr(stage_chemical, '_ensure_plan_construction_coverage', lambda *_, **__: None)
    monkeypatch.setattr(feed, '_observe', lambda *_: 'verified')
    monkeypatch.setattr(feed.live_base, 'construction_entity_states',
                        lambda _c, _s, _f, keys: {k: 'installed' if k in installed else 'unplaced' for k in keys})

    def submit(_client, _bridge, _surface, plan, _owner, _emit, *, require_funded, stage_coverage):
        assert require_funded
        stage_coverage()
        submitted.append(plan)
        installed.update((a['entity'], feed._position(a)) for a in plan['phases'][0]['actions'])

    monkeypatch.setattr(feed, '_submit', submit)
    args = (None, bridge, 'nauvis', 'player', 'iron-plate', bad)
    for _ in range(2):
        with pytest.raises(feed.StuckError, match='awaits installed hardware'):
            feed.ensure_science_feedstock(*args, emit=lambda _: None, source_key='rail/iron-stick')
    episode, path = feed._identity(bridge, 'nauvis', 'player')
    data = feed.decode_feedstock_record(path.read_bytes(), episode)
    mine = data['sources'][feed._key('iron-ore', 'rail/iron-stick/iron-plate')]
    assert tuple(mine['manifest']['centre']) == good
    preflight = mine['power_preflight']
    smelter_key, smelter = feed._smelter_reservation(mine['manifest'], preflight)
    poles = preflight['poles']
    assert poles and feed._placement_tiles(poles).isdisjoint(ore)
    assert submitted[0]['phases'][0]['actions'] == mine['manifest']['plan']['phases'][0]['actions'] + poles
    assert data['sources'][smelter_key]['manifest'] == smelter
    assert feed._placement_tiles(poles) <= feed._reserved_tiles(data).keys()
    assert tuple(feed.ensure_science_feedstock(
        *args, emit=lambda _: None, source_key='rail/iron-stick')) == tuple(smelter['endpoint'])
    loads = [(good, 3), *feed._smelter_loads(feed._site_placements(smelter))]
    assert all(any(max(abs(a - b) for a, b in zip(point, feed._position(pole)))
                   < feed.POLE_SPECS[pole['entity']]['supply'] + size / 2 for pole in poles)
               for point, size in loads)


def test_wave7_green_mine_advances_under_preflight_pole_shortage(tmp_path, monkeypatch):
    from collections import Counter

    from orchestrator.construction_coverage import assert_affordable

    # C6-sequential_packs-s204110, decision 121 at tick 749307.
    # Four surveyed poles raised the first dispatch's network target to 20.
    centre = (19.5, -7.5)
    poles = [feed._ghost('medium-electric-pole', point) for point in
             ((15.5, -2.5), (15.5, -3.5), (18.5, -9.5), (19.5, -9.5))]
    preflight = {'smelter': [22.5, -10.5], 'direction': 'north', 'poles': poles}
    mine = feed._manifest('iron-ore', 'inserter/iron-plate', centre, 'east', [])
    # Use the recorded heading and verify the persisted intent on every retry.
    assert feed._source_sha(mine, preflight).startswith('08553f6efd75')
    bridge = SimpleNamespace(episode_id='wave7-green-power', script_output=tmp_path)
    client = SimpleNamespace(command=lambda _: None)
    installed, batches, shortfalls = set(), [], []
    stock = {'medium-electric-pole': 2, 'electric-mining-drill': 23, 'transport-belt': 1337,
             'electric-furnace': 26, 'inserter': 43}

    monkeypatch.setattr(feed, '_solid_raw_site', lambda *_: (centre, 'east', preflight))
    monkeypatch.setattr(feed, '_recipe_ready', lambda *_: None)
    monkeypatch.setattr(feed, '_placeable', lambda *_: True)
    monkeypatch.setattr(feed, '_observe', lambda *_: 'verified')
    monkeypatch.setattr(stage_chemical, '_ensure_plan_construction_coverage', lambda *_, **__: None)
    monkeypatch.setattr(feed.live_base, 'construction_entity_states',
                        lambda _c, _s, _f, keys: {k: 'installed' if k in installed else 'unplaced' for k in keys})
    monkeypatch.setattr(feed.live_base, 'transferable_items', lambda *_: stock)
    monkeypatch.setattr(feed.live_base, 'pending_construction_items',
                        lambda *_, **__: {'medium-electric-pole': 16})
    monkeypatch.setattr(feed.live_base, 'plan_construction_status',
                        lambda _c, _s, _f, plan: {
                            'remaining': Counter(a['entity'] for a in plan['phases'][0]['actions']),
                        })

    def submit(client, _bridge, surface, plan, owner, emit, *, require_funded, stage_coverage):
        assert require_funded
        try:
            assert_affordable(client, surface, 'player', plan, owner, emit)
        except feed.MaterialShortage as error:
            shortfalls.append(error.required)
            raise
        stage_coverage()
        actions = plan['phases'][0]['actions']
        batches.append(actions)
        installed.update((a['entity'], feed._position(a)) for a in actions)

    monkeypatch.setattr(feed, '_submit', submit)
    args = (client, bridge, 'nauvis', 'player', 'iron-plate')
    advance = dict(reference_point=centre, emit=lambda _: None, source_key='inserter')
    with pytest.raises(feed.StuckError, match='awaits installed hardware'):
        feed.ensure_science_feedstock(*args, **advance)
    assert shortfalls == [{'medium-electric-pole': 20}]
    assert batches == [mine['plan']['phases'][0]['actions']]
    assert feed.science_feedstock_endpoint(*args[:4], 'iron-ore', source_key='inserter/iron-plate') is None

    for installed_poles in range(1, 5):
        # Once one pole beyond the foreign commitments becomes available,
        # that pole is built and appears in the runner's progress census.
        stock['medium-electric-pole'] = 17
        with pytest.raises(feed.StuckError, match='awaits installed hardware'):
            feed.ensure_science_feedstock(*args, **advance)
        assert batches[-1] == [poles[installed_poles - 1]]
        assert list(feed.installed_feedstock_counts(
            SimpleNamespace(client=client, bridge=bridge), {}
        ).values()) == [len(batches[0]) + installed_poles]

    with pytest.raises(feed.StuckError, match='awaits installed hardware'):
        feed.ensure_science_feedstock(*args, **advance)
    assert feed.ensure_science_feedstock(*args, **advance) is not None


def test_wave8_rail_steel_turns_its_outlet_clear_of_the_red_science_belt(tmp_path, monkeypatch):
    # Wave 8 s204110, decision index 1183. The source ledger records the mine,
    # iron furnace, and substation. Acknowledged row plans record these belts.
    occupied = {
        (33, 30),  # automation science, westbound
        (36, 21), (36, 22), (36, 23), (37, 23),  # iron-stick feed
        (31, 21), (31, 22), (31, 23), (28, 22),  # inserter and pipe feeds
    }
    west_pole = feed._ghost('substation', (27, 22))
    occupied.update(feed.entity_footprint_tiles(west_pole))
    native_observe = feed._observe
    native_power_site = feed._has_smelter_power_site
    bridge, ensure, sources, submitted = _shared_world(
        tmp_path, monkeypatch, blocked=lambda action: bool(feed.entity_footprint_tiles(action) & occupied),
    )
    _, path = feed._identity(bridge, 'nauvis', 'player')
    data = feed._load(path, 'test')
    mine = _add(data, 'iron-ore', 'rail/steel-plate/iron-plate', (33.5, 12.5), 'south')
    iron = _add(data, 'iron-plate', 'rail/steel-plate', (33.5, 18.5), 'south')
    reservation = {'smelter': iron['centre'], 'direction': 'south', 'poles': [west_pole]}
    mine_record = data['sources'][feed._key('iron-ore', mine['consumer'])]
    mine_record.update(power_preflight=reservation, sha256=feed._source_sha(mine, reservation))
    feed._atomic_write(path, data)

    monkeypatch.setattr(feed, '_observe', lambda _c, manifest, *_a, **_kw:
                        'hardware' if manifest['item'] == 'steel-plate' and not submitted else 'verified')
    monkeypatch.setattr(feed, '_states', lambda _c, actions: {
        (a['entity'], feed._position(a)): 'installed' if a == west_pole else 'unplaced' for a in actions
    })

    def advance():
        return feed.ensure_science_feedstock(None, bridge, 'nauvis', 'player', 'steel-plate', (0, 0),
                                             source_key='rail')

    with monkeypatch.context() as patch:
        patch.setattr(feed, '_perpendicular', lambda _: ())
        with pytest.raises(feed.StuckError, match='all candidate cells occupied') as wait:
            advance()
        assert wait.value.code == 'science_source_site_wait'

    with monkeypatch.context() as patch:
        patch.setattr(feed, '_has_smelter_power_site', lambda *a: False)
        with pytest.raises(feed.StuckError, match='no ore-safe power hookup'):
            advance()

    monkeypatch.setattr(feed, '_has_smelter_power_site', native_power_site)
    monkeypatch.setattr(feed.live_base, 'occupied_tiles', lambda *a, **kw: set(occupied))
    assert ensure('steel-plate', 'rail', shared=False) == (33.5, 28.5, 'east')
    steel = sources()[feed._key('steel-plate', 'rail')]['manifest']
    assert (steel['centre'], steel['direction']) == ([33.5, 25.5], 'south')
    assert feed._outlet_apron(steel) == ((34.5, 28.5), (35.5, 28.5))
    assert submitted == [steel['plan']]

    queries = []
    monkeypatch.setattr(feed, '_query', lambda _c, _n, query, _lua: queries.append(query) or 'verified')
    assert native_observe(None, steel, {'iron-plate': iron}) == 'verified'
    assert queries[0]['cell'][-1] == feed._ghost('transport-belt', (33.5, 28.5), direction='east')
    assert queries[0]['transfers'][0]['drop'] == ['transport-belt', (33.5, 28.5)]
    assert queries[0]['solid_source'] == iron['endpoint'][:2]
