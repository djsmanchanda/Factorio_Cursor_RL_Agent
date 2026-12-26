# Path: tests/test_science_smelter_extension.py | Purpose: Protect the opt-in side-fed second cell beside a verified shared science smelter.
import copy
import json
from types import SimpleNamespace

import pytest

from orchestrator import foundation_plate_trunks, stage_chemical
from orchestrator import science_feedstocks as sf
from orchestrator import science_smelter_extension as ext
from orchestrator.construction_coverage import StuckError
from orchestrator.parts_mall import MaterialShortage
from orchestrator.work_state import WorkStateSignal

pytestmark = pytest.mark.deterministic

# W7 projection (wave11/replay/steel-site.py): steel cell at (27.5,-11.5) heading south, branch on the east.
CENTRE, HEADING = (27.5, -11.5), 'south'
PORT_CONSUMER = 'rail/steel-plate'
KEY, BRANCH_KEY = sf._key('steel-plate', 'rail'), sf._key('steel-plate', 'chemical-science-pack')


def _g(entity, x, y, direction):
    return {'action_type': 'place_ghost', 'entity': entity, 'position': {'x': x, 'y': y}, 'direction': direction}


# sustained/extend-steel-1.json: the nine bot-built ghosts behind 330 extra steel.
PROJECTION = [
    {'action_type': 'place_ghost', 'entity': 'electric-furnace', 'position': {'x': 24.5, 'y': -11.5}},
    _g('fast-inserter', 24.5, -13.5, 'north'), _g('fast-inserter', 24.5, -9.5, 'north'),
    _g('fast-inserter', 26.5, -14.5, 'east'), _g('transport-belt', 26.5, -8.5, 'east'),
    _g('transport-belt', 25.5, -14.5, 'west'), _g('transport-belt', 25.5, -8.5, 'east'),
    _g('transport-belt', 24.5, -14.5, 'west'), _g('transport-belt', 24.5, -8.5, 'east'),
]


def _data(*, inlet_span=None, inlet_flow=None, branch_side='east', branch_dispatched=True):
    source = sf._manifest('steel-plate', 'rail', CENTRE, HEADING, [], inlet_span=inlet_span, inlet_flow=inlet_flow)
    tunnel = inlet_flow or HEADING
    inlet = sf._shift(sf._shift(CENTRE, HEADING, -3), tunnel, -1 - inlet_span) if inlet_span else sf._shift(CENTRE, HEADING, -3)
    outlet = sf._shift(inlet, tunnel, -1)
    parent = {'foundation': True, 'item': 'iron-plate', 'consumer': PORT_CONSUMER,
              'endpoint': [*outlet, tunnel], 'plan': sf._plan([])}
    branch = sf._branch_manifest('steel-plate', 'chemical-science-pack', KEY, source['endpoint'], branch_side)
    sources = {
        sf._key('iron-plate', PORT_CONSUMER): {'manifest': parent, 'sha256': sf.plan_sha256(parent)},
        KEY: {'manifest': source, 'sha256': sf._source_sha(source, None), 'dispatch_started': True},
        BRANCH_KEY: {'manifest': branch, 'sha256': sf.plan_sha256(branch), 'dispatch_started': branch_dispatched},
    }
    return {'version': 1, 'episode_id': 'ep', 'surface': 'nauvis', 'force': 'player', 'sources': sources}


def _with_extension(data, side='west', dispatched=True):
    record = data['sources'][KEY]
    m = ext.build_manifest(KEY, record, BRANCH_KEY, side)
    record['extension'] = {'manifest': m, 'sha256': sf.plan_sha256(m), 'dispatch_started': dispatched}
    return data


def _decode(data):
    return sf.decode_feedstock_record(json.dumps(data).encode(), 'ep')


def test_layout_is_the_bot_built_projection_and_a_valid_plan():
    actions, facts = ext.layout(CENTRE, HEADING, 'west')
    assert actions == PROJECTION
    sf.validate_build_plan(sf._plan(actions))
    # The return side-loads the installed outlet; the relay lifts off the installed intake.
    assert facts['return'] == ((26.5, -8.5), 'east') and facts['outlet'] == (27.5, -8.5)
    assert facts['transfers'][0] == (3, ('transport-belt', (27.5, -14.5)), ('transport-belt', (25.5, -14.5)))
    original = {sf._tile(sf._position(a)) for a in sf._cell('steel-plate', CENTRE, HEADING)[0]}
    assert not original & set().union(*map(sf.entity_footprint_tiles, actions))
    mirrored, _ = ext.layout(CENTRE, HEADING, 'east')
    assert sf._position(mirrored[0]) == (30.5, -11.5) and mirrored[3]['direction'] == 'west'
    with pytest.raises(ValueError):
        ext.layout(CENTRE, HEADING, 'north')


@pytest.mark.parametrize('inlet_span', [None, 3])
def test_extension_record_round_trips_with_adjacent_or_straight_tunnel_inlet(inlet_span):
    data = _with_extension(_data(inlet_span=inlet_span))
    decoded = _decode(data)
    assert decoded['sources'][KEY]['extension'] == data['sources'][KEY]['extension']
    # The source and branch identities are untouched by the extension.
    assert decoded['sources'][KEY]['sha256'] == sf._source_sha(data['sources'][KEY]['manifest'], None)
    reserved = sf._reserved_tiles(data)
    assert {(24, -12), (25, -15), (26, -9), (23, -15), (23, -9)} <= reserved.keys()


@pytest.mark.parametrize('change', [
    lambda r: r['extension']['manifest'].update(side='east'),
    lambda r: r['extension']['manifest']['plan']['phases'][0]['actions'][3].update(direction='west'),
    lambda r: r['extension']['manifest'].update(source_sha256='0' * 64),
    lambda r: r['extension']['manifest'].update(branch=sf._key('steel-plate', 'other')),
    lambda r: r['extension'].update(sha256='0' * 64),
    lambda r: r['extension'].update(owner='x'),
    lambda r: r['extension'].update(dispatch_started='yes'),
])
def test_decoder_rejects_tampered_extensions(change):
    data = _with_extension(_data())
    change(data['sources'][KEY])
    with pytest.raises(ValueError):
        _decode(data)


def test_decoder_rejects_turned_inlets_branch_overlap_and_unsubmitted_branches():
    # Each base record decodes on its own; only the extension is refused.
    for base in (_data(inlet_span=2, inlet_flow='east'), _data(branch_side='west'), _data(branch_dispatched=False)):
        _decode(base)
    with pytest.raises(ValueError, match='Changed science smelter extension'):
        _decode(_with_extension(_data(inlet_span=2, inlet_flow='east')))
    with pytest.raises(ValueError, match='Overlapping science smelter extension'):
        _decode(_with_extension(_data(branch_side='west')))
    with pytest.raises(ValueError, match='Changed science smelter extension'):
        _decode(_with_extension(_data(branch_dispatched=False)))


def test_source_readback_admits_only_the_dispatched_owned_return(monkeypatch):
    seen = []
    monkeypatch.setattr(sf, '_query', lambda client, name, q, lua: seen.append((q, lua)) or 'verified')
    data = _with_extension(_data(), dispatched=False)
    record = data['sources'][KEY]
    parents = {'iron-plate': data['sources'][sf._key('iron-plate', PORT_CONSUMER)]['manifest']}
    assert sf._owned_return(record) == {} and sf._owned_return(data['sources'][BRANCH_KEY]) == {}
    sf._observe(None, record['manifest'], parents, **sf._owned_return(record))
    record['extension']['dispatch_started'] = True
    sf._observe(None, record['manifest'], parents, **sf._owned_return(record))
    assert 'owned_return' not in seen[0][0]
    assert seen[1][0]['owned_return'] == {'pos': [26.5, -8.5], 'direction': 'east', 'outlet': [27.5, -8.5]}
    assert "pid(a.position)==pid(q.owned_return.outlet)" in seen[1][1]


@pytest.fixture
def world(monkeypatch):
    w = SimpleNamespace(rates=[], submits=[], writes=0, booked=0.625, refusal=None, stock={'electric-furnace': 9,
                        'fast-inserter': 9, 'transport-belt': 90}, states=None, readback='verified',
                        completed=[], failed=[], power=[], flag=True, limit=float('inf'), queries=[])

    def endpoint(client, bridge, surface, force, item, consumer, *, rate=None, emit=print):
        w.rates.append((item, consumer, rate))
        if w.refusal is not None:
            raise w.refusal
        if rate is not None and rate > w.limit:
            raise WorkStateSignal('capacity', code='needs_extend', state='supply_wait',
                                  classification='intended_difficulty', details={'reason': 'foundation_plate_capacity', 'required_rate': rate})
        return tuple(w.data['sources'][sf._key('iron-plate', PORT_CONSUMER)]['manifest']['endpoint'])

    def submit(client, bridge, surface, plan, owner, emit, *, require_funded, stage_coverage):
        assert require_funded is True
        stage_coverage()
        w.submits.append((owner, plan['phases'][0]['actions']))

    class Ledger:
        def project_is_active(self, owner):
            return True

        def complete(self, owner):
            w.completed.append(owner)

        def fail(self, owner):
            w.failed.append(owner)

    def query(client, name, q, lua):
        w.queries.append(q)
        return w.readback

    def write(path, data):
        w.writes += 1

    monkeypatch.setattr(foundation_plate_trunks, 'endpoint', endpoint)
    monkeypatch.setattr(foundation_plate_trunks, 'reserved_branch_tiles', lambda *a: set())
    monkeypatch.setattr(stage_chemical, '_ensure_plan_construction_coverage', lambda *a, **k: None)
    monkeypatch.setattr(ext, 'active_session_config', lambda: SimpleNamespace(science_smelter_extension=w.flag))
    monkeypatch.setattr(ext, '_booked_rate', lambda bridge, plate, consumer: w.booked)
    monkeypatch.setattr(ext, '_owner_construction_stock', lambda *a: w.stock)
    monkeypatch.setattr(ext, '_within_reach', lambda client, actions: True)
    monkeypatch.setattr(ext, '_submit', submit)
    monkeypatch.setattr(ext, '_atomic_write', write)
    monkeypatch.setattr(ext, 'active_material_ledger', lambda: Ledger())
    monkeypatch.setattr(ext, 'extend_power', lambda client, bridge, s, f, p, emit, **k: w.power.append(p))
    monkeypatch.setattr(sf, '_district_reserved_tiles', lambda bridge: set())
    monkeypatch.setattr(sf, '_placeable', lambda client, actions: True)
    monkeypatch.setattr(sf, '_has_source_power_site', lambda client, footprint, reserved, allow_ore=False: True)
    monkeypatch.setattr(sf, '_states', lambda client, actions: w.states or {
        (a['entity'], sf._position(a)): 'installed' for a in actions})
    monkeypatch.setattr(sf, '_query', query)
    w.data = _data()
    return w


def _advance(world, demand=0.1, data=None):
    data = data or world.data
    return ext.advance(None, None, data, 'record.json', KEY, BRANCH_KEY, demand, lambda _line: None)


def test_justified_demand_admits_both_cells_on_the_same_port_then_dispatches_nine_ghosts(world):
    assert _advance(world) == 'constructing'
    # 0.625 booked + 0.1 steel/s * 5 plates = 1.125/s, under two cells' 1.25/s.
    assert world.rates == [('iron-plate', PORT_CONSUMER, pytest.approx(1.125))]
    record = world.data['sources'][KEY]
    assert record['extension']['manifest']['side'] == 'west' and record['extension']['dispatch_started'] is True
    owner, actions = world.submits[0]
    assert owner == f'science_source_steel-plate_{record["extension"]["sha256"][:12]}' and actions == PROJECTION
    _decode(world.data)


def test_straight_tunnel_inlet_also_extends(world):
    world.data = _data(inlet_span=4)
    assert _advance(world) == 'constructing'
    assert world.submits[0][1] == PROJECTION
    _decode(world.data)


@pytest.mark.parametrize('setup', [
    lambda w: setattr(w, 'flag', False),
    lambda w: setattr(w, 'booked', None),
    lambda w: setattr(w, 'data', _data(inlet_span=2, inlet_flow='east')),
    lambda w: setattr(w, 'data', _data(branch_dispatched=False)),
])
def test_flag_off_unclear_demand_or_ineligible_shapes_change_nothing(world, setup):
    setup(world)
    before = copy.deepcopy(world.data)
    assert _advance(world) is None
    assert world.data == before and not world.rates and not world.submits


@pytest.mark.parametrize('demand', [None, 0.0, float('nan')])
def test_demand_within_one_cell_skips(world, demand):
    world.booked = 0.5
    assert _advance(world, demand=demand) is None
    assert _advance(world, demand=0.02) is None  # 0.5 + 0.1 plates/s fits the single cell
    assert not world.rates and 'extension' not in world.data['sources'][KEY]


def test_unfunded_or_unclear_stock_skips_before_booking(world):
    world.stock = {'electric-furnace': 1, 'fast-inserter': 2, 'transport-belt': 90}
    assert _advance(world) is None
    world.stock = None
    assert _advance(world) is None
    assert not world.rates and not world.submits and 'extension' not in world.data['sources'][KEY]


def test_blocked_sides_skip(world, monkeypatch):
    monkeypatch.setattr(sf, '_placeable', lambda client, actions: False)
    assert _advance(world) is None
    world.data = _data(branch_side='west')
    monkeypatch.setattr(sf, '_placeable', lambda client, actions: True)
    # West overlaps the branch; east is the only legal side.
    assert _advance(world) == 'constructing'
    assert world.data['sources'][KEY]['extension']['manifest']['side'] == 'east'


def test_capacity_refusal_keeps_the_single_cell_and_other_refusals_propagate(world):
    world.limit = 1.0
    assert _advance(world) is None
    assert 'extension' not in world.data['sources'][KEY] and not world.submits
    world.refusal = WorkStateSignal('unverified', code='needs_extend', state='supply_wait',
                                    classification='intended_difficulty', details={'reason': 'foundation_unverified'})
    with pytest.raises(WorkStateSignal):
        _advance(world)


def test_moved_foundation_port_is_a_hard_stop(world, monkeypatch):
    monkeypatch.setattr(foundation_plate_trunks, 'endpoint', lambda *a, **k: (0.5, 0.5, 'south'))
    with pytest.raises(StuckError) as fail:
        _advance(world)
    assert fail.value.code == 'science_smelter_extension_outlet_changed'


def test_material_shortage_at_dispatch_propagates_and_keeps_the_draft(world, monkeypatch):
    def short(*a, **k):
        raise MaterialShortage('owner', {'fast-inserter': 3}, {'fast-inserter': 0})
    monkeypatch.setattr(ext, '_submit', short)
    with pytest.raises(MaterialShortage):
        _advance(world)
    # The fake submit raises before staging, so the funded draft stays unsubmitted for resume.
    assert world.data['sources'][KEY]['extension']['dispatch_started'] is False


def test_resumed_draft_redispatches_once_without_rebooking(world, monkeypatch):
    _with_extension(world.data, dispatched=False)
    sha = world.data['sources'][KEY]['extension']['sha256']
    assert _advance(world) == 'constructing'
    assert not world.rates and len(world.submits) == 1
    assert world.data['sources'][KEY]['extension']['sha256'] == sha


def test_resumed_draft_on_a_changed_site_is_dropped(world, monkeypatch):
    _with_extension(world.data, dispatched=False)
    sha = world.data['sources'][KEY]['extension']['sha256']
    monkeypatch.setattr(sf, '_placeable', lambda client, actions: False)
    assert _advance(world) is None
    assert 'extension' not in world.data['sources'][KEY]
    assert world.failed == [f'science_source_steel-plate_{sha[:12]}'] and not world.submits


def test_dispatched_extension_never_duplicates_pending_or_installed_ghosts(world):
    _with_extension(world.data)
    actions = world.data['sources'][KEY]['extension']['manifest']['plan']['phases'][0]['actions']
    world.states = {(a['entity'], sf._position(a)): 'pending' for a in actions}
    assert _advance(world) == 'constructing' and not world.submits
    world.states[actions[4]['entity'], sf._position(actions[4])] = 'unplaced'
    world.stock = {'transport-belt': 1}  # Only the vanished belt needs funding.
    assert _advance(world) == 'constructing'
    assert world.submits == [(world.submits[0][0], [actions[4]])]


@pytest.mark.parametrize('dispatched', [False, True])
def test_later_power_reservation_prevents_dispatch_or_repair(world, monkeypatch, dispatched):
    _with_extension(world.data, dispatched=dispatched)
    belt = PROJECTION[4]
    world.states = {(belt['entity'], sf._position(belt)): 'unplaced'}
    monkeypatch.setattr(sf, '_power_reservation_tiles', lambda *a, **kw: {sf._tile(sf._position(belt))})
    assert _advance(world) == ('hardware' if dispatched else None)
    assert not world.submits
    assert ('extension' in world.data['sources'][KEY]) is dispatched


def test_installed_extension_reads_back_exact_native_facts(world):
    _with_extension(world.data)
    assert _advance(world) == 'verified'
    q = world.queries[-1]
    assert q['actions'] == PROJECTION and q['item'] == 'steel-plate' and q['belt_item'] == 'iron-plate'
    assert q['transfers'][0] == [3, ['transport-belt', [27.5, -14.5]], ['transport-belt', [25.5, -14.5]]]
    assert [26.5, -8.5] == q['lanes'][-1][0] and q['lanes'][-1][2] == [[27.5, -8.5]]
    assert world.completed == [f'science_source_steel-plate_{world.data["sources"][KEY]["extension"]["sha256"][:12]}']


@pytest.mark.parametrize('result', ['foreign belt feed', 'disconnected inserter', 'mixed belt', 'await craft'])
def test_extension_readback_failures_leave_the_original_alone(world, result):
    _with_extension(world.data)
    before = copy.deepcopy(world.data)
    world.readback = result
    assert _advance(world) == result
    assert world.data == before and not world.submits and not world.completed


def test_unpowered_extension_extends_power_without_raising(world):
    _with_extension(world.data)
    world.readback = 'power 24.5 -13.5'
    assert _advance(world) == 'power 24.5 -13.5'
    assert world.power == [(24.5, -13.5)]


def test_verified_branch_walk_advances_its_source_extension(world, monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(sf, 'active_session_config', lambda: SimpleNamespace(
        science_smelter_extension=True, science_smelter_draw=True, science_steel_power_fallback=False))
    monkeypatch.setattr(sf, 'active_material_ledger', lambda: None)
    observed = []
    monkeypatch.setattr(sf, '_observe', lambda client, m, parents, **k: observed.append(k) or 'verified')
    monkeypatch.setattr(sf, '_observe_branch', lambda client, m: 'verified')
    monkeypatch.setattr(ext, 'advance', lambda *a: calls.append(a[4:7]))
    _with_extension(world.data)
    endpoint = sf._walk(None, None, world.data, BRANCH_KEY, None, lambda _line: None, build=True,
                        path=tmp_path / 'r.json', checked={}, demand_rate=0.1)
    assert endpoint['endpoint'] == [29.5, -8.5, 'east']
    assert calls == [(KEY, BRANCH_KEY, 0.1)]
    assert observed[0]['owned_return']['pos'] == [26.5, -8.5]
    # Read-only walks never advance growth.
    sf._walk(None, None, world.data, BRANCH_KEY, None, None, build=False, path=None, checked={})
    assert len(calls) == 1


def test_dispatched_extension_counts_as_construction_progress(world, monkeypatch):
    _with_extension(world.data)
    extension = world.data['sources'][KEY]['extension']
    monkeypatch.setattr(sf, '_identity', lambda bridge, surface, force: ('ep', None))
    monkeypatch.setattr(sf, '_load', lambda path, episode: world.data)
    session = SimpleNamespace(client=object(), bridge=SimpleNamespace(script_output='out'))
    counts = sf.installed_feedstock_counts(session, {})
    assert counts[('science_feedstock', KEY, extension['sha256'])] == 9
    extension['dispatch_started'] = False
    assert ('science_feedstock', KEY, extension['sha256']) not in sf.installed_feedstock_counts(session, {})
