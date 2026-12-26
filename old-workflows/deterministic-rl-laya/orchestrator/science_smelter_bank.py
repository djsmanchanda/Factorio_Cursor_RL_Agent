# Path: orchestrator/science_smelter_bank.py | Purpose: Opt-in demand-sized parallel smelter bank geometry.
"""A straight line of processed-plate smelter cells behind one owned inlet and one owned outlet.

Cell 0 is the existing single science smelter cell (same furnace, inserters, intake tile and
endpoint). Further cells sit beside it at a fixed pitch along one perpendicular side. A
transverse input lane turns from the original intake tile and runs past every cell; a
transverse output lane flows back into the original outlet tile, so the recorded endpoint
and its consumer apron never move. A bank of one is exactly the legacy cell.

This module is pure geometry and sizing. Callers book the reported ingredient draw at the
foundation before dispatch, preflight the returned tiles and clearance against reservations,
and read back every entity natively; nothing here talks to the game.
"""
from __future__ import annotations

import math

from orchestrator.foundation_capacity import BELT_RATES
from planners.belt_bridge import opposite
from planners.plan_validation import entity_footprint_tiles, validate_build_plan
from planners.recipe_data import LINE_RECIPES, machine_ingredient_rates

PITCHES = (3, 4)
MAX_CELLS = 24
BANK_KEYS = frozenset({'count', 'pitch', 'side'})
_VECTORS = {'east': (1, 0), 'west': (-1, 0), 'north': (0, -1), 'south': (0, 1)}
# Admission is booked in floating point; never round a booked fraction up into an extra cell.
_EPSILON = 1e-9


def enabled(config) -> bool:
    return bool(getattr(config, 'science_smelter_bank', False))


def _shift(p, direction, distance):
    dx, dy = _VECTORS[direction]
    return (p[0] + dx * distance, p[1] + dy * distance)


def _ghost(entity, point, **settings):
    return dict(action_type='place_ghost', entity=entity,
                position={'x': point[0], 'y': point[1]}, **settings)


def _sides(direction):
    return tuple(d for d in _VECTORS if d not in (direction, opposite(direction)))


def cell_rates(item) -> tuple[float, float]:
    """(ingredient draw, product output) per smelter cell, from the shared recipe facts."""
    spec = LINE_RECIPES[item]
    if len(spec['amounts']) != 1:
        raise ValueError(f'Smelter bank needs a single-ingredient recipe, not {item!r}')
    draw = machine_ingredient_rates(item)[0]
    return draw, draw * spec.get('product_amount', 1) / spec['amounts'][0]


def bank_draw(item, count) -> float:
    """Ingredient items/s a bank of `count` cells can pull; the caller books this before dispatch."""
    if type(count) is not int or not 1 <= count <= MAX_CELLS:
        raise ValueError('Invalid smelter bank size')
    return machine_ingredient_rates(item, count)[0]


def demand_count(item, demand_rate, admitted_rate, *, belt='transport-belt') -> int:
    """Cells needed for `demand_rate` product/s, bounded by admitted ingredient/s and the lane belt.

    Returns at least 1 (the legacy cell). A count above 1 never draws more than was admitted.
    """
    draw, output = cell_rates(item)
    if not (isinstance(demand_rate, (int, float)) and isinstance(admitted_rate, (int, float))
            and math.isfinite(demand_rate) and math.isfinite(admitted_rate)):
        raise ValueError('Invalid smelter bank rates')
    wanted = math.ceil(max(demand_rate, 0) / output - _EPSILON)
    admitted = math.floor(max(admitted_rate, 0) / draw + _EPSILON)
    lane = math.floor(BELT_RATES[belt] / max(draw, output) + _EPSILON)
    return max(1, min(wanted, admitted, lane, MAX_CELLS))


def bank_cell(centre, direction, *, outlet_direction=None):
    """The legacy single processed-plate smelter cell, action for action."""
    return bank_layout(centre, direction, {'count': 1, 'pitch': PITCHES[0], 'side': _sides(direction)[0]},
                       outlet_direction=outlet_direction)


def validate_metadata(bank, direction, outlet_direction=None):
    """Reject anything but a compact, legal shape. Records without `bank` stay legacy cells."""
    if (not isinstance(bank, dict) or set(bank) != BANK_KEYS
            or type(bank['count']) is not int or not 1 <= bank['count'] <= MAX_CELLS
            or type(bank['pitch']) is not int or bank['pitch'] not in PITCHES
            or bank['side'] not in _sides(direction)):
        raise ValueError('Invalid science smelter bank metadata')
    # The output lane flows back against `side`; an endpoint heading along `side` would meet it head on.
    if bank['count'] > 1 and (outlet_direction or direction) not in (direction, opposite(bank['side'])):
        raise ValueError('Smelter bank output lane conflicts with the outlet heading')
    return dict(bank)


def bank_layout(centre, direction, bank, *, outlet_direction=None, inlet_heading=None):
    """Return (actions, endpoint, facts) for a validated bank shape.

    A bank of more than one cell only attaches to a straight inlet: the upstream terminal must
    head along `direction` into the intake tile, which then curves onto the transverse lane.

    facts: tiles (every footprint tile), clearance (tiles that must hold no foreign belt so the
    lanes only turn and end where intended), pole_sites (free tiles inside the bank), loads.
    """
    bank = validate_metadata(bank, direction, outlet_direction)
    count, pitch, side = bank['count'], bank['pitch'], bank['side']
    if count > 1 and inlet_heading != direction:
        raise ValueError('Science smelter bank needs a straight inlet')
    out_heading = outlet_direction or direction
    back = opposite(side)
    centres = [_shift(tuple(centre), side, pitch * k) for k in range(count)]
    intake0, out0 = _shift(centres[0], direction, -3), _shift(centres[0], direction, 3)
    span = pitch * (count - 1)
    # Legacy order for cell 0 so a bank of one is byte-identical to the original cell.
    actions = [_ghost('electric-furnace', centres[0]),
               _ghost('transport-belt', intake0, direction=side if count > 1 else direction),
               _ghost('inserter', _shift(centres[0], direction, -2), direction=opposite(direction)),
               _ghost('inserter', _shift(centres[0], direction, 2), direction=opposite(direction)),
               _ghost('transport-belt', out0, direction=out_heading)]
    for k, c in enumerate(centres[1:], 1):
        actions += [_ghost('electric-furnace', c),
                    _ghost('inserter', _shift(c, direction, -2), direction=opposite(direction)),
                    _ghost('inserter', _shift(c, direction, 2), direction=opposite(direction))]
    for step in range(1, span + 1):
        actions += [_ghost('transport-belt', _shift(intake0, side, step), direction=side),
                    _ghost('transport-belt', _shift(out0, side, step), direction=back)]
    tiles = [t for a in actions for t in entity_footprint_tiles(a)]
    if len(tiles) != len(set(tiles)):
        raise ValueError('Overlapping science smelter bank geometry')
    tiles = frozenset(tiles)
    clearance = set()
    if count > 1:
        # Nothing may feed the turned intake from behind, extend past either lane end, or
        # side-load the returning output lane at its far end.
        clearance |= {_shift(intake0, back, 1), _shift(intake0, side, span + 1), _shift(out0, side, span + 1)}
    apron = {_shift(out0, out_heading, d) for d in (1, 2)}
    clearance = frozenset(_tile(p) for p in clearance | apron)
    if clearance & tiles:
        raise ValueError('Science smelter bank blocks its own outlet apron or lane ends')
    pole_sites = []
    for c in centres:
        offsets = ((2, 0),) if pitch == 4 else ((1, 2), (1, -2))
        for along, across in offsets:
            p = _shift(_shift(c, side, along), direction, across)
            if _tile(p) not in tiles and _tile(p) not in clearance:
                pole_sites.append(p)
    validate_build_plan({'surface': 'nauvis', 'force': 'player',
                         'phases': [{'name': 'physical_science_feedstock', 'actions': actions}]})
    endpoint = (*out0, out_heading)
    loads = [a for a in actions if a['entity'] in ('electric-furnace', 'inserter')]
    return actions, endpoint, {'tiles': tiles, 'clearance': clearance, 'pole_sites': pole_sites,
                               'loads': loads, 'bank': bank}


def _tile(p):
    return math.floor(p[0]), math.floor(p[1])


def choose_bank(centre, direction, count, blocked, *, outlet_direction=None, inlet_heading=None):
    """Largest legal bank of at most `count` cells whose tiles and clearance avoid `blocked`.

    Falls back through smaller counts to the legacy single cell; returns None only when even
    that collides. Pitch 3 is preferred (compact), pitch 4 leaves a pole column per cell.
    """
    blocked = frozenset(blocked)
    for n in range(min(count, MAX_CELLS), 0, -1):
        for pitch in (PITCHES if n > 1 else PITCHES[:1]):
            for side in (_sides(direction) if n > 1 else _sides(direction)[:1]):
                bank = {'count': n, 'pitch': pitch, 'side': side}
                try:
                    layout = bank_layout(centre, direction, bank, outlet_direction=outlet_direction,
                                         inlet_heading=inlet_heading)
                except ValueError:
                    continue
                if not (layout[2]['tiles'] | layout[2]['clearance']) & blocked:
                    return layout
    return None
