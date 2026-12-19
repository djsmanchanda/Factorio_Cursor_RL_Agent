# Path: tests/test_science_smelter_tunnel_bank.py | Purpose: Protect the science smelter bank behind a straight inlet tunnel.
import json
from types import SimpleNamespace

import pytest

from orchestrator import foundation_plate_trunks
from orchestrator import science_feedstocks as sf
from orchestrator import science_smelter_bank as bank
from orchestrator.construction_coverage import StuckError
from orchestrator.work_state import WorkStateSignal

pytestmark = pytest.mark.deterministic

PORT_CONSUMER = 'rail/steel-plate'
SPAN = 5


def _source(heading):
    return [0.5, 0.5, heading]


def _centre(heading, span=SPAN):
    # Source belt, tunnel entrance one tile on, exit `span + 1` further, intake, then the furnace.
    return sf._shift(tuple(_source(heading)[:2]), heading, 5 + span)


def _parent(heading='east'):
    return {'foundation': True, 'item': 'iron-plate', 'consumer': PORT_CONSUMER,
            'endpoint': _source(heading), 'plan': sf._plan([])}


def _single(heading='east', **kw):
    return sf._manifest('steel-plate', 'rail', _centre(heading), heading, [], inlet_span=SPAN, **kw)


def _tunnel_bank(heading='east', count=3, pitch=3, side=None):
    side = side or sf._perpendicular(heading)[0]
    return sf._manifest('steel-plate', 'rail', _centre(heading), heading, [], inlet_span=SPAN,
                        bank={'count': count, 'pitch': pitch, 'side': side})


def _data(heading, *sources):
    parent = _parent(heading)
    records = {sf._key('iron-plate', PORT_CONSUMER): {'manifest': parent, 'sha256': sf.plan_sha256(parent)}}
    for m in sources:
        records[sf._key(m['item'], m['consumer'])] = {'manifest': m, 'sha256': sf._source_sha(m, None),
                                                      'dispatch_started': False}
    return {'version': 1, 'episode_id': 'ep', 'surface': 'nauvis', 'force': 'player', 'sources': records}


def _decode(data):
    return sf.decode_feedstock_record(json.dumps(data).encode(), 'ep')


def _tunnel(m):
    return [a for a in m['plan']['phases'][0]['actions'] if a['entity'] == 'underground-belt']


@pytest.fixture
def world(monkeypatch):
    calls = []
    state = {'limit': float('inf'), 'outlet': tuple(_source('east')), 'config': True}

    def endpoint(client, bridge, surface, force, item, consumer, *, rate=None, emit=print):
        calls.append((item, consumer, rate))
        if rate is not None and rate > state['limit'] + 1e-9:
            raise WorkStateSignal('needs capacity', code='needs_extend', state='supply_wait',
                                  classification='intended_difficulty',
                                  details={'reason': 'foundation_plate_capacity', 'required_rate': rate})
        return state['outlet']

    monkeypatch.setattr(foundation_plate_trunks, 'endpoint', endpoint)
    monkeypatch.setattr(sf, 'active_session_config', lambda: SimpleNamespace(
        science_smelter_bank=state['config'], science_steel_power_fallback=False,
        science_smelter_draw=True, science_fluid_trunk=False))
    monkeypatch.setattr(sf, '_placeable', lambda client, actions: True)
    monkeypatch.setattr(sf, '_has_source_power_site', lambda client, footprint, reserved, allow_ore=False: True)
    return SimpleNamespace(calls=calls, state=state)


def _select(m, heading='east', reserved=None, demand=0.5):
    return sf._bank_manifest(None, None, 'steel-plate', 'rail', m, {'iron-plate': _parent(heading)},
                             reserved or {}, demand, lambda _line: None)


@pytest.mark.parametrize('heading', ['east', 'north'])
def test_tunnel_fed_cell_widens_and_keeps_its_entrance_exit_and_endpoint(world, heading):
    world.state['outlet'] = tuple(_source(heading))
    single = _single(heading)
    m = _select(single, heading)
    wanted = bank.demand_count('steel-plate', 0.5, 0.5 * bank.cell_rates('steel-plate')[0]
                               / bank.cell_rates('steel-plate')[1])
    assert m['bank']['count'] == wanted >= 2 and m['inlet_span'] == SPAN
    assert m['endpoint'] == single['endpoint'] and _tunnel(m) == _tunnel(single)
    actions = m['plan']['phases'][0]['actions']
    assert actions[-2:] == _tunnel(single)
    assert sum(a['entity'] == 'electric-furnace' for a in actions) == wanted
    assert world.calls == [('iron-plate', PORT_CONSUMER, bank.bank_draw('steel-plate', wanted))]
    decoded = _decode(_data(heading, m))['sources'][sf._key('steel-plate', 'rail')]['manifest']
    assert decoded == m


def test_reserved_side_takes_the_other_side_at_pitch_three(world):
    # One furnace beside the tunnel-fed cell, on whichever side is free (W7: west of a north cell).
    world.state['outlet'] = tuple(_source('north'))
    east = _tunnel_bank('north', count=2, pitch=3, side='east')
    west = _tunnel_bank('north', count=2, pitch=3, side='west')
    west_tiles = sf._placement_tiles(sf._site_placements(west)) | sf._bank_lane_ends(west)
    # Only the far ends of the east lanes; the tile behind the intake is the west input lane.
    blocked = {t: 'belt' for t in sf._bank_lane_ends(east) - west_tiles}
    assert blocked
    m = _select(_single('north'), 'north', reserved=blocked, demand=bank.cell_rates('steel-plate')[1] * 2)
    assert m['bank'] == {'count': 2, 'pitch': 3, 'side': 'west'} and m['inlet_span'] == SPAN


def test_readback_rebuilds_the_tunnel_bank_and_runs_native_tunnel_and_lane_checks(world, monkeypatch):
    m = _tunnel_bank()
    cell, centres, facts = sf._bank_readback(m)
    assert cell == m['plan']['phases'][0]['actions'] and len(centres) == 3
    seen = {}
    monkeypatch.setattr(sf, '_query', lambda client, name, q, lua: seen.update(q) or 'ok')
    assert sf._observe(None, m, {'iron-plate': _parent()}) == 'ok'
    intake = sf._shift(tuple(m['centre']), 'east', -3)
    assert seen['cell'] == cell and seen['intake'] == intake
    assert seen['tunnel_exit'] == sf._shift(intake, 'east', -1)
    assert seen['bank'] == facts and seen['solid_source'] == _source('east')[:2]
    assert len(seen['transfers']) == 2 * len(centres)


@pytest.mark.parametrize('change', ['span', 'no_tunnel', 'flow', 'span_type', 'span_range'])
def test_malformed_tunnel_banks_are_rejected(change):
    m = _tunnel_bank()
    if change == 'span':
        m['inlet_span'] = SPAN - 1
    elif change == 'no_tunnel':
        m['plan']['phases'][0]['actions'] = m['plan']['phases'][0]['actions'][:-2]
    elif change == 'flow':
        m['inlet_flow'] = 'north'
    elif change == 'span_type':
        m['inlet_span'] = str(SPAN)
    else:
        m['inlet_span'] = 99
    with pytest.raises(ValueError):
        _decode(_data('east', m))
    if change in ('flow', 'span_type', 'span_range'):
        assert sf._bank_readback(m) == 'invalid smelter bank'


def test_layout_refuses_a_turned_or_out_of_reach_tunnel_bank():
    shape = {'count': 2, 'pitch': 3, 'side': 'south'}
    with pytest.raises(ValueError):
        sf._layout('steel-plate', _centre('east'), 'east', inlet_span=SPAN, inlet_flow='north', bank=shape)
    with pytest.raises(ValueError):
        sf._layout('steel-plate', _centre('east'), 'east', inlet_span=1, bank=shape)


def test_turned_flag_off_and_refused_tunnel_cells_stay_single(world):
    single = _single()
    world.state['config'] = False
    assert _select(single) is single
    world.state['config'] = True
    turned = {**single, 'inlet_flow': 'north'}
    assert _select(turned) is turned
    assert world.calls == []
    world.state['limit'] = bank.bank_draw('steel-plate', 1)
    assert _select(single) is single
    assert world.calls and all(rate > world.state['limit'] for *_, rate in world.calls)


def test_walk_dispatches_the_tunnel_bank_after_booking_its_draw(world, monkeypatch, tmp_path):
    submitted = []
    monkeypatch.setattr(sf, '_atomic_write', lambda path, data: None)
    monkeypatch.setattr(sf, '_recipe_ready', lambda client, item: None)
    monkeypatch.setattr(sf, '_reserved_tiles', lambda *a, **k: {})
    monkeypatch.setattr(sf, '_district_reserved_tiles', lambda bridge: set())
    monkeypatch.setattr(sf, '_foundation_branch_reservations', lambda bridge, parents: {})
    monkeypatch.setattr(sf, '_fresh_source_site', lambda *a, **k: True)
    monkeypatch.setattr(sf, 'active_material_ledger', lambda: None)
    monkeypatch.setattr(sf, '_choose_manifest', lambda *a, **k: _single())
    monkeypatch.setattr(sf, '_submit_plan_step', lambda client, bridge, data, path, item, consumer, record, plan, sha,
                        unsubmitted, reserved, emit, **k: submitted.append((record, set(reserved))))
    data = _data('east')
    with pytest.raises(StuckError, match='failed physical readback'):
        sf._walk(None, None, data, sf._key('steel-plate', 'rail'), None, lambda _line: None, build=True,
                 path=tmp_path / 'record.json', checked={}, demand_rate=0.5)
    record, reserved = submitted[-1]
    m = record['manifest']
    assert m['inlet_span'] == SPAN and m['bank']['count'] >= 2 and _tunnel(m) == _tunnel(_single())
    assert [rate for *_, rate in world.calls] == [bank.bank_draw('steel-plate', 1),
                                                  bank.bank_draw('steel-plate', m['bank']['count'])]
    assert reserved >= sf._bank_lane_ends(m)
    _decode(data)
