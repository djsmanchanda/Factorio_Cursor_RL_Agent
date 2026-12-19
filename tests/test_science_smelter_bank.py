# Path: tests/test_science_smelter_bank.py | Purpose: Protect opt-in science smelter bank geometry and sizing.
import math
from types import SimpleNamespace

import pytest

from orchestrator import science_feedstocks as sf
from orchestrator import science_smelter_bank as bank
from planners.plan_validation import entity_footprint_tiles

pytestmark = pytest.mark.deterministic


def _by(actions, entity):
    return [a for a in actions if a['entity'] == entity]


def _pos(action):
    return action['position']['x'], action['position']['y']


def test_flag_defaults_off():
    assert not bank.enabled(None)
    assert not bank.enabled(SimpleNamespace())
    assert bank.enabled(SimpleNamespace(science_smelter_bank=True))


@pytest.mark.parametrize('direction,outlet', [
    (direction, outlet) for direction in ('east', 'west', 'north', 'south')
    for outlet in (None, 'east', 'north') if outlet != sf.opposite(direction)
])
def test_bank_of_one_is_the_legacy_cell(direction, outlet):
    legacy, endpoint, _ = sf._cell('steel-plate', (10.5, 20.5), direction, outlet_direction=outlet)
    actions, bank_endpoint, facts = bank.bank_cell((10.5, 20.5), direction, outlet_direction=outlet)
    assert actions == legacy
    assert bank_endpoint == endpoint
    assert facts['bank']['count'] == 1


def test_bank_lanes_turn_from_inlet_and_return_to_original_endpoint():
    centre, direction = (0.5, 0.5), 'east'
    _, legacy_endpoint, _ = sf._cell('steel-plate', centre, direction)
    actions, endpoint, facts = bank.bank_layout(centre, direction, {'count': 3, 'pitch': 3, 'side': 'south'},
                                              inlet_heading=direction)
    assert endpoint == legacy_endpoint
    assert [_pos(a) for a in _by(actions, 'electric-furnace')] == [(0.5, 0.5), (0.5, 3.5), (0.5, 6.5)]
    belts = {_pos(a): a['direction'] for a in _by(actions, 'transport-belt')}
    # Input lane: turns south at the original intake tile, continuous through the last cell.
    assert [belts[(-2.5, y + 0.5)] for y in range(7)] == ['south'] * 7
    # Output lane: flows north back into the unchanged endpoint, which keeps its heading.
    assert belts[(3.5, 0.5)] == 'east'
    assert [belts[(3.5, y + 0.5)] for y in range(1, 7)] == ['north'] * 6
    inserters = _by(actions, 'inserter')
    assert len(inserters) == 6 and {a['direction'] for a in inserters} == {'west'}
    # Nothing may feed the turned intake from behind or extend past the lane ends.
    assert facts['clearance'] >= {(-3, -1), (-3, 7), (3, 7)}
    assert len(facts['loads']) == 9


def test_pitch_four_has_continuous_lanes_and_pole_column():
    actions, _, facts = bank.bank_layout((0.5, 0.5), 'north', {'count': 2, 'pitch': 4, 'side': 'west'},
                                      inlet_heading='north')
    belts = {_pos(a) for a in _by(actions, 'transport-belt')}
    assert {(x + 0.5, 3.5) for x in range(-4, 1)} <= belts
    assert {(x + 0.5, -2.5) for x in range(-4, 1)} <= belts
    assert (-1.5, 0.5) in facts['pole_sites']
    assert not any(math.floor(x) == -2 and math.floor(y) == 0 for x, y in [_pos(a) for a in actions])


def test_footprints_never_overlap():
    for side in ('north', 'south'):
        for pitch in bank.PITCHES:
            actions, _, facts = bank.bank_layout((0.5, 0.5), 'east', {'count': 5, 'pitch': pitch, 'side': side},
                                                     inlet_heading='east')
            tiles = [t for a in actions for t in entity_footprint_tiles(a)]
            assert len(tiles) == len(set(tiles)) == len(facts['tiles'])


@pytest.mark.parametrize('meta', [
    {'count': 2, 'pitch': 3},
    {'count': 2, 'pitch': 3, 'side': 'east', },
    {'count': True, 'pitch': 3, 'side': 'south'},
    {'count': 0, 'pitch': 3, 'side': 'south'},
    {'count': bank.MAX_CELLS + 1, 'pitch': 3, 'side': 'south'},
    {'count': 2, 'pitch': 2, 'side': 'south'},
    {'count': 2, 'pitch': 3.0, 'side': 'south'},
    {'count': 2, 'pitch': 3, 'side': 'south', 'extra': 1},
    [2, 3, 'south'],
])
def test_metadata_rejects_illegal_shapes(meta):
    with pytest.raises(ValueError):
        bank.validate_metadata(meta, 'east')


def test_output_heading_must_not_meet_return_lane():
    with pytest.raises(ValueError):
        bank.bank_layout((0.5, 0.5), 'east', {'count': 2, 'pitch': 3, 'side': 'south'}, outlet_direction='south',
                         inlet_heading='east')
    _, endpoint, _ = bank.bank_layout((0.5, 0.5), 'east', {'count': 2, 'pitch': 3, 'side': 'south'},
                                      outlet_direction='north', inlet_heading='east')
    assert endpoint == (3.5, 0.5, 'north')


def test_choose_bank_shrinks_to_space_and_falls_back_to_legacy():
    centre, direction = (0.5, 0.5), 'east'
    full = bank.choose_bank(centre, direction, 4, (), inlet_heading=direction)
    assert full[2]['bank'] == {'count': 4, 'pitch': 3, 'side': 'north'}
    # A turned inlet (upstream heading north into the intake) keeps the legacy cell.
    turned = bank.choose_bank(centre, direction, 4, (), inlet_heading='north')
    assert turned[0] == sf._cell('steel-plate', centre, direction)[0]
    # Block both sides beyond two cells: the largest legal bank is two cells.
    blocked = {(0, -7), (0, 7)}
    two = bank.choose_bank(centre, direction, 4, blocked, inlet_heading=direction)
    assert two[2]['bank']['count'] == 2
    assert not (two[2]['tiles'] | two[2]['clearance']) & blocked
    # Block the first lane tile on both sides of the intake: only the legacy cell remains.
    legacy = bank.choose_bank(centre, direction, 4, {(-3, -1), (-3, 1)}, inlet_heading=direction)
    assert legacy[0] == sf._cell('steel-plate', centre, direction)[0]
    assert bank.choose_bank(centre, direction, 4, {(0, 0)}, inlet_heading=direction) is None


def test_demand_count_never_exceeds_admitted_draw():
    draw, output = bank.cell_rates('steel-plate')
    assert math.isclose(draw * 5 ** -1 * bank.LINE_RECIPES['steel-plate'].get('product_amount', 1), output)
    # Production science at 0.25/s needs 25/3 steel per science.
    demand = 0.25 * 25 / 3
    wanted = math.ceil(demand / output)
    assert bank.demand_count('steel-plate', demand, wanted * draw) == wanted
    assert bank.demand_count('steel-plate', demand, 3 * draw - 1e-6) == 2
    assert bank.demand_count('steel-plate', demand, 0) == 1
    assert bank.demand_count('steel-plate', output, 100) == 1
    for admitted in (0.5, 1.25, 2.0, 7.0):
        n = bank.demand_count('steel-plate', demand, admitted)
        assert n == 1 or bank.bank_draw('steel-plate', n) <= admitted + 1e-9
    with pytest.raises(ValueError):
        bank.demand_count('steel-plate', math.nan, 1)
    with pytest.raises(ValueError):
        bank.bank_draw('steel-plate', 0)


def test_multi_cell_bank_requires_straight_inlet():
    for heading in (None, 'north', 'west'):
        with pytest.raises(ValueError):
            bank.bank_layout((0.5, 0.5), 'east', {'count': 2, 'pitch': 3, 'side': 'south'}, inlet_heading=heading)
