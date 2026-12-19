# Path: tests/test_science_smelter_bank_integration.py | Purpose: Protect selection, admission and record checks of the opt-in science smelter bank.
import json
from types import SimpleNamespace

import pytest

from orchestrator import foundation_plate_trunks
from orchestrator import science_feedstocks as sf
from orchestrator import science_smelter_bank as bank
from orchestrator.construction_coverage import StuckError
from orchestrator.work_state import WorkStateSignal

pytestmark = pytest.mark.deterministic

SOURCE = [0.5, 0.5, 'east']
CENTRE = (4.5, 0.5)
PORT_CONSUMER = 'rail/steel-plate'


def _parent(endpoint=SOURCE):
    return {'foundation': True, 'item': 'iron-plate', 'consumer': PORT_CONSUMER,
            'endpoint': list(endpoint), 'plan': sf._plan([])}


def _record(m, **extra):
    return {'manifest': m, 'sha256': sf._source_sha(m, None), 'dispatch_started': False, **extra}


def _data(*sources):
    parent = _parent()
    records = {sf._key('iron-plate', PORT_CONSUMER): {'manifest': parent, 'sha256': sf.plan_sha256(parent)}}
    for m in sources:
        records[sf._key(m['item'], m['consumer'])] = _record(m)
    return {'version': 1, 'episode_id': 'ep', 'surface': 'nauvis', 'force': 'player', 'sources': records}


def _decode(data):
    return sf.decode_feedstock_record(json.dumps(data).encode(), 'ep')


def _bank_m(count=3, pitch=3, side='south', consumer='rail'):
    return sf._manifest('steel-plate', consumer, CENTRE, 'east', [],
                        bank={'count': count, 'pitch': pitch, 'side': side})


def test_bank_record_round_trips_and_keeps_the_single_cell_endpoint():
    single = sf._manifest('steel-plate', 'rail', CENTRE, 'east', [])
    m = _bank_m()
    assert m['endpoint'] == single['endpoint'] and m['bank'] == {'count': 3, 'pitch': 3, 'side': 'south'}
    assert _decode(_data(m))['sources'][sf._key('steel-plate', 'rail')]['manifest'] == m
    assert sf._bank_lane_ends(single) == frozenset()
    lane_ends = sf._bank_lane_ends(m)
    assert lane_ends == {(1, -1), (1, 7), (7, 7)}
    dispatch = sf._source_dispatch_placements(_record(m))
    assert {sf._tile(sf._position(a)) for a in dispatch} >= lane_ends


@pytest.mark.parametrize('change', ['count_one', 'plan_mismatch', 'turned_outlet', 'tunnel', 'extra_key'])
def test_decoder_rejects_tampered_bank_records(change):
    m = _bank_m()
    if change == 'count_one':
        m['bank']['count'] = 1
    elif change == 'plan_mismatch':
        m['bank']['count'] = 4
    elif change == 'turned_outlet':
        m['endpoint'][2] = 'north'
    elif change == 'tunnel':
        m['inlet_span'] = 2
    else:
        m['bank']['extra'] = 1
    with pytest.raises(ValueError):
        _decode(_data(m))


def test_decoder_requires_a_straight_foundation_inlet():
    data = _data(_bank_m())
    parent = sf._key('iron-plate', PORT_CONSUMER)
    plain = {k: v for k, v in data['sources'][parent]['manifest'].items() if k != 'foundation'}
    data['sources'][parent] = {'manifest': {**plain, 'foundation': False},
                               'sha256': sf.plan_sha256({**plain, 'foundation': False})}
    with pytest.raises(ValueError):
        _decode(data)


def test_decoder_rejects_another_record_on_a_bank_lane_end():
    m = _bank_m()
    # A legacy ore drill whose belt sits on the far end of the bank's input lane.
    drill = sf._manifest('stone', '', (1.5, 9.5), 'north', [])
    assert (1, 7) in sf._placement_tiles(drill['plan']['phases'][0]['actions'])
    with pytest.raises(ValueError):
        _decode(_data(m, drill))


@pytest.fixture
def world(monkeypatch):
    calls = []
    state = {'limit': float('inf'), 'outlet': tuple(SOURCE), 'config': True, 'refusal': None}

    def endpoint(client, bridge, surface, force, item, consumer, *, rate=None, emit=print):
        calls.append((item, consumer, rate))
        if state['refusal'] is not None:
            raise state['refusal']
        if rate > state['limit'] + 1e-9:
            raise WorkStateSignal('needs capacity', code='needs_extend', state='supply_wait',
                                  classification='intended_difficulty',
                                  details={'reason': 'foundation_plate_capacity', 'required_rate': rate})
        return state['outlet']

    monkeypatch.setattr(foundation_plate_trunks, 'endpoint', endpoint)
    monkeypatch.setattr(sf, 'active_session_config', lambda: SimpleNamespace(
        science_smelter_bank=state['config'], science_steel_power_fallback=False))
    monkeypatch.setattr(sf, '_placeable', lambda client, actions: True)
    monkeypatch.setattr(sf, '_has_source_power_site', lambda client, footprint, reserved, allow_ore=False: True)
    return SimpleNamespace(calls=calls, state=state)


def _select(m=None, parents=None, reserved=None, demand=0.5):
    m = m or sf._manifest('steel-plate', 'rail', CENTRE, 'east', [])
    return sf._bank_manifest(None, None, 'steel-plate', 'rail', m, parents or {'iron-plate': _parent()},
                             reserved or {}, demand, lambda _line: None)


def test_bank_sizes_by_demand_and_books_its_full_draw_on_the_same_port(world):
    draw, output = bank.cell_rates('steel-plate')
    wanted = bank.demand_count('steel-plate', 0.5, 0.5 * draw / output)
    assert wanted >= 3
    m = _select()
    assert m['bank']['count'] == wanted
    assert world.calls == [('iron-plate', PORT_CONSUMER, bank.bank_draw('steel-plate', wanted))]
    assert m['endpoint'] == sf._manifest('steel-plate', 'rail', CENTRE, 'east', [])['endpoint']
    _decode(_data(m))


def test_flag_off_or_ineligible_cells_stay_single_without_booking(world):
    single = sf._manifest('steel-plate', 'rail', CENTRE, 'east', [])
    world.state['config'] = False
    assert _select(single) is single
    world.state['config'] = True
    turned = sf._manifest('steel-plate', 'rail', CENTRE, 'east', [], outlet_direction='north')
    assert _select(turned) is turned
    bent = _parent([0.5, 0.5, 'north'])
    assert _select(single, {'iron-plate': bent}) is single
    assert _select(single, {'iron-plate': {**_parent(), 'foundation': False}}) is single
    assert _select(single, demand=bank.cell_rates('steel-plate')[1]) is single
    assert world.calls == []


def test_capacity_refusal_shrinks_then_keeps_the_single_cell(world):
    world.state['limit'] = bank.bank_draw('steel-plate', 2)
    m = _select()
    assert m['bank']['count'] == 2
    assert [rate for *_, rate in world.calls][-1] == bank.bank_draw('steel-plate', 2)
    assert all(rate > world.state['limit'] for *_, rate in world.calls[:-1])
    world.calls.clear()
    world.state['limit'] = bank.bank_draw('steel-plate', 1)
    single = sf._manifest('steel-plate', 'rail', CENTRE, 'east', [])
    assert _select(single) is single
    assert world.calls and all(rate > world.state['limit'] for *_, rate in world.calls)


@pytest.mark.parametrize('details', [
    {'reason': 'refinery_growth_owns_spine'},
    {'reason': 'foundation_plate_capacity', 'required_rate': 0.1},
])
def test_other_foundation_refusals_propagate(world, details):
    world.state['refusal'] = WorkStateSignal('no', code='needs_extend', state='supply_wait',
                                             classification='intended_difficulty', details=details)
    with pytest.raises(WorkStateSignal):
        _select()


def test_moved_foundation_outlet_is_a_hard_stop(world):
    world.state['outlet'] = (9.5, 9.5, 'east')
    with pytest.raises(StuckError) as error:
        _select()
    assert error.value.code == 'science_smelter_bank_outlet_changed'


def test_reservations_choose_another_shape_before_shrinking(world):
    south = _bank_m(count=4, pitch=3, side='south')
    # Only the far ends of the south lanes; the tile behind the intake is shared by both sides.
    blocked = {(1, 10): 'belt', (7, 10): 'belt'}
    assert set(blocked) < sf._bank_lane_ends(south)
    m = _select(reserved=blocked)
    assert m['bank'] == {'count': 4, 'pitch': 3, 'side': 'north'}
    assert not (sf._placement_tiles(sf._site_placements(m)) | sf._bank_lane_ends(m)) & blocked.keys()


def test_resumed_bank_draft_readmits_before_dispatch(world):
    m = _bank_m(count=3)
    assert sf._book_bank(None, None, 'steel-plate', m, {'iron-plate': _parent()}, print)
    assert world.calls[-1][2] == bank.bank_draw('steel-plate', 3)
    world.state['limit'] = bank.bank_draw('steel-plate', 2)
    assert not sf._book_bank(None, None, 'steel-plate', m, {'iron-plate': _parent()}, print)


@pytest.fixture
def walk(world, monkeypatch, tmp_path):
    submitted = []
    monkeypatch.setattr(sf, 'active_session_config', lambda: SimpleNamespace(
        science_smelter_bank=world.state['config'], science_steel_power_fallback=False,
        science_smelter_draw=True, science_fluid_trunk=False))
    monkeypatch.setattr(sf, '_atomic_write', lambda path, data: None)
    monkeypatch.setattr(sf, '_recipe_ready', lambda client, item: None)
    monkeypatch.setattr(sf, '_reserved_tiles', lambda *a, **k: {})
    monkeypatch.setattr(sf, '_district_reserved_tiles', lambda bridge: set())
    monkeypatch.setattr(sf, '_foundation_branch_reservations', lambda bridge, parents: {})
    monkeypatch.setattr(sf, '_fresh_source_site', lambda *a, **k: True)
    monkeypatch.setattr(sf, 'active_material_ledger', lambda: None)
    monkeypatch.setattr(sf, '_choose_manifest', lambda *a, **k: sf._manifest('steel-plate', 'rail', CENTRE, 'east', []))
    monkeypatch.setattr(sf, '_submit_plan_step', lambda client, bridge, data, path, item, consumer, record, plan, sha,
                        unsubmitted, reserved, emit, **k: submitted.append((record, set(reserved))))

    def run(data):
        with pytest.raises(StuckError, match='failed physical readback'):
            sf._walk(None, None, data, sf._key('steel-plate', 'rail'), None, lambda _line: None, build=True,
                     path=tmp_path / 'record.json', checked={}, demand_rate=0.5)
        return submitted[-1]
    return run


def test_walk_books_the_single_intake_first_then_dispatches_the_bank(world, walk):
    data = _data()
    record, reserved = walk(data)
    assert record['manifest']['bank']['count'] == 4
    assert [rate for *_, rate in world.calls] == [bank.bank_draw('steel-plate', 1), bank.bank_draw('steel-plate', 4)]
    assert reserved >= sf._bank_lane_ends(record['manifest'])
    _decode(data)


def test_walk_resumed_bank_draft_shrinks_when_capacity_fell(world, walk):
    data = _data(_bank_m(count=4))
    world.state['limit'] = bank.bank_draw('steel-plate', 2)
    record, _ = walk(data)
    assert record['manifest']['bank']['count'] == 2
    rates = [rate for *_, rate in world.calls]
    assert rates[:2] == [bank.bank_draw('steel-plate', 1), bank.bank_draw('steel-plate', 4)]
    assert rates[-1] == bank.bank_draw('steel-plate', 2)


def test_walk_with_flag_off_keeps_the_legacy_single_cell(world, walk):
    world.state['config'] = False
    record, _ = walk(_data())
    assert 'bank' not in record['manifest']
    assert [rate for *_, rate in world.calls] == [bank.bank_draw('steel-plate', 1)]
