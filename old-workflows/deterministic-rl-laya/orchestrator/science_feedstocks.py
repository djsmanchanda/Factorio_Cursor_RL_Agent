# Path: orchestrator/science_feedstocks.py | Purpose: Build and reobserve physical MP4 science feedstocks.
"""Dedicated, episode-owned mining, smelting, and basic oil production on Nauvis."""
from __future__ import annotations

import fcntl
import json
import math
from itertools import chain
from pathlib import Path

from core.fluid_systems import MAX_PIPELINE_SPAN, validate_pipeline_span
from orchestrator import chemical_survey, live_base, operation_facts, science_smelter_bank
from orchestrator.construction_coverage import StuckError, _power_bridge_hops, _submit, extend_power, hookup_pole_sites
from orchestrator.foundation_capacity import PLATES as FOUNDATION_PLATES
from orchestrator.mission_state import _atomic_write
from orchestrator.material_reservations import active_material_ledger
from orchestrator.operation_invocations import _strict_json, acknowledged_layout, plan_sha256
from orchestrator.parts_mall import MaterialShortage
from orchestrator.roboport_placement import construction_site_cost
from orchestrator.session_config import active_session_config
from orchestrator.work_state import WorkStateSignal
from planners.belt_bridge import UNDERGROUND_REACH, opposite
from planners.fluid_layouts import FLUID_RECIPES, VERIFIED_PIPE_TILES
from planners.fluid_routing import ROUTE_SEARCH_MARGIN, plan_shortest_fluid_chain_link, reachable_pipe_tap
from planners.infrastructure import POLE_SPECS
from planners.infrastructure_geometry import footprint_tile_indices
from planners.plan_validation import ENTITY_FOOTPRINTS, entity_footprint_tiles, validate_build_plan
from planners.pumpjack_siting import pumpjack_site_nearest
from planners.resource_layouts import verified_offshore_pump_output_tile, verified_pumpjack_output_tile

Point = tuple[float, float]
Endpoint = Point | tuple[float, float, str]
ORES = frozenset({'coal', 'stone', 'iron-ore', 'copper-ore'})
FLUIDS = frozenset({'water', 'crude-oil', 'petroleum-gas'})
SMELTING = {'iron-plate': 'iron-ore', 'copper-plate': 'copper-ore',
            'steel-plate': 'iron-plate', 'stone-brick': 'stone'}
CHEMICAL = {'petroleum-gas': 'basic-oil-processing', 'plastic-bar': 'plastic-bar', 'sulfur': 'sulfur'}
FEEDSTOCKS = frozenset(ORES | FLUIDS | SMELTING.keys() | CHEMICAL.keys())
_VECTORS = {'east': (1, 0), 'west': (-1, 0), 'north': (0, -1), 'south': (0, 1)}


def _inputs(item):
    if item in SMELTING:
        return (SMELTING[item],)
    if item in CHEMICAL:
        recipe = FLUID_RECIPES[CHEMICAL[item]]
        return (*recipe['item_ingredients'], *recipe['fluid_ingredients'])
    return ()


def _key(item, consumer):
    # A common fluid header can branch freely. Each solid stream has one downstream belt continuation.
    if item not in FEEDSTOCKS or not isinstance(consumer, str) or len(consumer) > 512:
        raise ValueError(f'Invalid science feedstock or consumer {item!r}, {consumer!r}')
    return json.dumps([item, '' if item in FLUIDS else consumer], separators=(',', ':'))


def _dependency_key(item, consumer, ingredient):
    return _key(ingredient, consumer + '/' + item)


def _shift(p, direction, distance):
    dx, dy = _VECTORS[direction]
    return (p[0] + dx * distance, p[1] + dy * distance)


def _tile(p):
    return math.floor(p[0]), math.floor(p[1])


def _centre(tile):
    return tile[0] + 0.5, tile[1] + 0.5


def _ghost(entity, point, **settings):
    return dict(action_type='place_ghost', entity=entity,
                position={'x': point[0], 'y': point[1]}, **settings)


def _position(action):
    return action['position']['x'], action['position']['y']


def _outlet_apron(manifest):
    endpoint = manifest['endpoint']
    if len(endpoint) == 2:
        return ()
    return tuple(_shift(endpoint, endpoint[2], distance) for distance in (1, 2))


def _site_placements(manifest):
    apron = [_ghost('transport-belt', p, direction=manifest['endpoint'][2]) for p in _outlet_apron(manifest)]
    return manifest['plan']['phases'][0]['actions'] + apron


def _plan(actions):
    return {'surface': 'nauvis', 'force': 'player',
            'phases': [{'name': 'physical_science_feedstock', 'actions': actions}]}


def _tunnel_inlet(item):
    # Only single solid inlets with the standard three-tile intake geometry.
    return SMELTING.get(item) in SMELTING or (item in CHEMICAL and sum(
        ingredient not in FLUIDS for ingredient in _inputs(item)
    ) == 1)


def _cell(item, centre, direction, *, outlet_direction=None, inlet_span=None, inlet_flow=None):
    """A drill drops onto its terminal belt. A smelter or plant discharges onto its own belt."""
    centre = tuple(centre)
    ports = {}
    if item in ORES:
        producer = _ghost('electric-mining-drill', centre, direction=direction)
        belt = _shift(centre, direction, 2)
        output = (*belt, direction)
        actions = [producer, _ghost('transport-belt', belt, direction=direction)]
    elif item in {'water', 'crude-oil'}:
        water = item == 'water'
        producer = _ghost('offshore-pump' if water else 'pumpjack', centre, direction=direction)
        if not water:
            producer['mirroring'] = True
        connector = verified_offshore_pump_output_tile if water else verified_pumpjack_output_tile
        output = _centre(connector({'position': centre, 'direction': direction}))
        ports[item] = output
        actions = [producer, _ghost('pipe', output)]
    else:
        chemical = CHEMICAL.get(item)
        if chemical:
            producer = _ghost(FLUID_RECIPES[chemical]['machine'], centre,
                              direction='north', recipe=chemical, mirroring=False)
        else:
            # An electric furnace automatically selects the recipe from its actual input.
            producer = _ghost('electric-furnace', centre)
        actions = [producer]
        if chemical:
            for role in VERIFIED_PIPE_TILES[chemical].values():
                for fluid, (dx, dy) in role.items():
                    ports[fluid] = centre[0] + dx, centre[1] + dy
                    actions.append(_ghost('pipe', ports[fluid]))
        if any(ingredient not in FLUIDS for ingredient in _inputs(item)):
            # The first new belt continues the upstream terminal in its observed heading.
            actions.extend([
                _ghost('transport-belt', _shift(centre, direction, -3), direction=direction),
                _ghost('inserter', _shift(centre, direction, -2), direction=opposite(direction)),
            ])
        if item in FLUIDS:
            output = ports[item]
        else:
            output = (*_shift(centre, direction, 3), outlet_direction or direction)
            actions.extend([
                _ghost('inserter', _shift(centre, direction, 2), direction=opposite(direction)),
                _ghost('transport-belt', output, direction=output[2]),
            ])
    # A single-solid intake (chemical plant or processed-plate smelter) may turn: the tunnel
    # keeps the source heading and the intake belt beside its exit curves onto the cell heading.
    if inlet_flow is not None and (inlet_span is None or not _tunnel_inlet(item)
                                   or inlet_flow not in _perpendicular(direction)):
        raise ValueError('Invalid turned inlet tunnel')
    if inlet_span is not None:
        if (not _tunnel_inlet(item) or type(inlet_span) is not int
                or not 2 <= inlet_span <= UNDERGROUND_REACH['transport-belt']):
            raise ValueError('Invalid smelter inlet tunnel')
        tunnel = inlet_flow or direction
        intake = _shift(centre, direction, -3)
        for role, distance in (('input', -1 - inlet_span), ('output', -1)):
            actions.append(_ghost('underground-belt', _shift(intake, tunnel, distance),
                                  direction=tunnel, underground_type=role))
    return actions, output, ports


def _layout(item, centre, direction, *, outlet_direction=None, inlet_span=None, inlet_flow=None, bank=None):
    """The deterministic cell, or its validated parallel bank behind the same intake and endpoint.

    A bank (opt-in) is a processed-plate smelter with a straight inlet, adjacent or through the
    single cell's own straight tunnel, and an unturned outlet only.
    """
    if bank is None:
        return _cell(item, centre, direction, outlet_direction=outlet_direction, inlet_span=inlet_span,
                     inlet_flow=inlet_flow)
    if (SMELTING.get(item) not in SMELTING or inlet_flow is not None
            or outlet_direction not in (None, direction)):
        raise ValueError('Science smelter bank needs a straight, unturned processed-plate cell')
    shape = science_smelter_bank.validate_metadata(bank, direction, outlet_direction)
    if shape['count'] < 2:
        raise ValueError('A science smelter bank record holds at least two cells')
    actions, output, facts = science_smelter_bank.bank_layout(tuple(centre), direction, shape,
                                                              outlet_direction=outlet_direction,
                                                              inlet_heading=direction)
    if inlet_span is not None:
        # The tunnel pair is exactly the single cell's, appended last as _cell does; its exit
        # still feeds the original intake tile, which now turns onto the bank's input lane.
        cell, _, _ = _cell(item, centre, direction, inlet_span=inlet_span)
        tunnel = cell[-2:]
        if {t for a in tunnel for t in entity_footprint_tiles(a)} & (facts['tiles'] | facts['clearance']):
            raise ValueError('Science smelter bank tunnel overlaps its cells or lane ends')
        actions = actions + tunnel
        validate_build_plan(_plan(actions))
    return actions, output, {}


def _bank_lane_ends(manifest):
    """Lane-end tiles a bank keeps free of foreign belts; its outlet apron is reserved separately."""
    if 'bank' not in manifest or _is_branch(manifest):
        return frozenset()
    _, _, facts = science_smelter_bank.bank_layout(
        tuple(manifest['centre']), manifest['direction'], manifest['bank'],
        outlet_direction=manifest['endpoint'][2], inlet_heading=manifest['direction'])
    return facts['clearance'] - {_tile(p) for p in _outlet_apron(manifest)}


def _clearance_ghosts(manifest):
    return [_ghost('transport-belt', _centre(t), direction=manifest['direction'])
            for t in sorted(_bank_lane_ends(manifest))]


def _identity(bridge, surface, force):
    from orchestrator.checkpoint_restart_state import validate_episode_id
    if (surface, force) != ('nauvis', 'player'):
        raise ValueError('Science feedstocks require the dedicated Nauvis/player episode')
    episode = validate_episode_id(getattr(bridge, 'episode_id', None))
    path = Path(bridge.script_output) / 'science-feedstocks' / episode / 'nauvis-player.json'
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('Symlink in science feedstock record path')
    return episode, path


def _manifest(item, consumer, centre, direction, pipes, taps=None, *, outlet_direction=None, inlet_span=None,
              inlet_flow=None, bank=None):
    layout, output, ports = _layout(item, centre, direction, outlet_direction=outlet_direction,
                                    inlet_span=inlet_span, inlet_flow=inlet_flow, bank=bank)
    return {'item': item, 'consumer': consumer, 'centre': list(centre), 'direction': direction,
            'endpoint': list(output), 'ports': {i: list(p) for i, p in ports.items()},
            'dependencies': {i: _dependency_key(item, consumer, i) for i in _inputs(item)},
            **({'taps': taps} if taps else {}),
            **({'inlet_span': inlet_span} if inlet_span is not None else {}),
            **({'inlet_flow': inlet_flow} if inlet_flow is not None else {}),
            **({'bank': dict(bank)} if bank is not None else {}),
            'plan': _plan(layout + pipes)}


def _perpendicular(direction):
    return tuple(d for d in _VECTORS if d not in (direction, opposite(direction)))


def _branch_manifest(item, consumer, parent_key, source, side):
    """Tap an owned solid outlet sideways: an inserter lifts from it onto this consumer's own belt.

    The parent's straight apron stays with its first consumer. The tap never feeds or
    redirects the parent belt, so either consumer can back up without starving the other.
    """
    if item in FLUIDS or len(source) != 3 or side not in _perpendicular(source[2]):
        raise ValueError('Invalid shared science feedstock branch')
    belt = _shift(source, side, 2)
    actions = [_ghost('inserter', _shift(source, side, 1), direction=opposite(side)),
               _ghost('transport-belt', belt, direction=side)]
    return {'item': item, 'consumer': consumer, 'branch_of': parent_key, 'direction': side,
            'source': list(source), 'endpoint': [*belt, side], 'plan': _plan(actions)}


def _is_branch(manifest):
    return 'branch_of' in manifest


def _valid_half_point(point):
    return (isinstance(point, list) and len(point) == 2
            and all(type(n) in (float, int) and math.isfinite(n) and n == math.floor(n) + 0.5 for n in point))


def _validate_replacement_record(item, m, rep, occupied, apron):
    allowed = {'centre', 'direction', 'turn', 'arrival', 'plan', 'sha256', 'dispatch_started'}
    required = allowed - {'dispatch_started'}
    if (not isinstance(rep, dict) or not required <= set(rep) or (set(rep) - allowed)
            or type(rep.get('dispatch_started', True)) is not bool
            or rep['sha256'] != plan_sha256(rep['plan'])
            or rep['direction'] not in _VECTORS or rep['arrival'] not in _VECTORS
            or not _valid_half_point(rep['centre']) or not _valid_half_point(rep['turn'])):
        raise ValueError('Invalid science ore replacement identity')
    plan = rep['plan']
    if (not isinstance(plan, dict) or set(plan) != {'surface', 'force', 'phases'}
            or (plan['surface'], plan['force']) != ('nauvis', 'player')
            or not isinstance(plan['phases'], list) or len(plan['phases']) != 1
            or plan['phases'][0].get('name') != 'physical_science_feedstock'
            or set(plan['phases'][0]) != {'name', 'actions'}):
        raise ValueError('Invalid science ore replacement plan scope')
    actions = plan['phases'][0]['actions']
    if (not isinstance(actions, list) or len(actions) < 3
            or any(not isinstance(a, dict) or a.get('action_type') != 'place_ghost' for a in actions)):
        raise ValueError('Invalid science ore replacement actions')
    cells, _, _ = _cell(item, rep['centre'], rep['direction'])
    if actions[:len(cells)] != cells:
        raise ValueError('Unexpected science ore replacement drill cell')
    belt_keys = {'action_type', 'entity', 'position', 'direction', 'underground_type'}
    for action in actions[len(cells):]:
        entity = action.get('entity')
        direction = action.get('direction')
        if (entity not in {'transport-belt', 'underground-belt'} or direction not in _VECTORS
                or (set(action) - belt_keys)
                or _centre(_tile(_position(action))) != _position(action)):
            raise ValueError('Unexpected science ore replacement route hardware')
        if entity == 'underground-belt':
            if action.get('underground_type') not in {'input', 'output'}:
                raise ValueError('Invalid underground belt role in science ore replacement')
        elif 'underground_type' in action:
            raise ValueError('Unexpected underground role on surface belt in science ore replacement')
    endpoint_pos = tuple(m['endpoint'][:2])
    endpoint_flow = m['endpoint'][2]
    turn_pos = tuple(rep['turn'])
    to_endpoint = next(
        (d for d in _VECTORS if _shift(turn_pos, d, 1) == endpoint_pos and d != opposite(endpoint_flow)),
        None,
    )
    if to_endpoint is None or rep['arrival'] == opposite(to_endpoint):
        raise ValueError('Invalid science ore replacement entry side')
    if actions[-1] != _ghost('transport-belt', turn_pos, direction=to_endpoint):
        raise ValueError('Disconnected science ore replacement turn belt')
    prev_last = actions[-2]
    if (_position(prev_last) != _shift(turn_pos, rep['arrival'], -1)
            or prev_last['direction'] != rep['arrival']
            or prev_last.get('underground_type') == 'input'):
        raise ValueError('Disconnected science ore replacement arrival belt')
    rep_tiles = set()
    for action in actions:
        footprint = entity_footprint_tiles(action)
        if rep_tiles & footprint:
            raise ValueError('Overlapping science ore replacement hardware')
        rep_tiles.update(footprint)
    if (occupied & rep_tiles) or (apron & rep_tiles):
        raise ValueError('Overlapping science feedstock reservations')
    underground_reach = UNDERGROUND_REACH['transport-belt']
    underground_tiles = {
        (_tile(_position(a)), a['direction'])
        for a in actions[1:] if a['entity'] == 'underground-belt'
    }
    for idx in range(1, len(actions) - 1):
        cur, nxt = actions[idx], actions[idx + 1]
        if cur['entity'] == 'underground-belt' and cur.get('underground_type') == 'input':
            if (nxt['entity'] != 'underground-belt' or nxt.get('underground_type') != 'output'
                    or nxt['direction'] != cur['direction']):
                raise ValueError('Unpaired underground belt in science ore replacement')
            cur_tile, nxt_tile = _tile(_position(cur)), _tile(_position(nxt))
            dx, dy = _VECTORS[cur['direction']]
            dist = (nxt_tile[0] - cur_tile[0]) * dx + (nxt_tile[1] - cur_tile[1]) * dy
            if (nxt_tile != (cur_tile[0] + dx * dist, cur_tile[1] + dy * dist)
                    or not 1 <= dist <= underground_reach):
                raise ValueError('Invalid underground span in science ore replacement')
            if any(((cur_tile[0] + dx * step, cur_tile[1] + dy * step), cur['direction']) in underground_tiles
                   for step in range(1, dist)):
                raise ValueError('Interfering underground belt in science ore replacement')
        else:
            if (nxt.get('underground_type') == 'output'
                    or _position(nxt) != _shift(_position(cur), cur['direction'], 1)
                    or nxt['direction'] == opposite(cur['direction'])):
                raise ValueError('Disconnected belt chain in science ore replacement')
    occupied.update(rep_tiles)


def _smelter_reservation(manifest, preflight):
    item = next((product for product, ore in SMELTING.items() if ore == manifest['item']), None)
    consumer, _, suffix = manifest['consumer'].rpartition('/')
    if item is None or item != suffix:
        raise ValueError('Invalid mine-side smelter ownership')
    smelter = _manifest(item, consumer, preflight['smelter'], preflight['direction'], [])
    if (tuple(smelter['centre']), smelter['direction']) not in _solid_cell_candidates(manifest['endpoint']):
        raise ValueError('Invalid mine-side smelter geometry')
    return _key(item, consumer), smelter


def _source_sha(manifest, preflight):
    return plan_sha256({'manifest': manifest, 'power_preflight': preflight} if preflight else manifest)


def _validate_power_preflight(sources, manifest, preflight, occupied, future):
    if set(preflight) != {'smelter', 'direction', 'poles'} or not isinstance(preflight['poles'], list):
        raise ValueError('Invalid science power reservation')
    key, smelter = _smelter_reservation(manifest, preflight)
    planned = sources.get(key)
    if planned and planned['manifest'] != smelter:
        raise ValueError('Changed reserved mine-side smelter')
    layout = _placement_tiles(_site_placements(smelter))
    poles = preflight['poles']
    for pole in poles:
        name = pole['entity']
        point = _position(pole)
        offset = 0.5 if name == 'medium-electric-pole' else 0
        if (name not in {'medium-electric-pole', 'substation'} or pole != _ghost(name, point)
                or any(type(v) not in (int, float) or v % 1 != offset for v in point)):
            raise ValueError('Invalid science power pole')
        tiles = entity_footprint_tiles(pole)
        if tiles & (occupied | layout | future):
            raise ValueError('Overlapping science power reservation')
        occupied.update(tiles)
    if not planned:
        if layout & (occupied | future):
            raise ValueError('Overlapping mine-side smelter reservation')
        future.update(layout)


def decode_feedstock_record(raw: bytes, episode_id: str) -> dict:
    """Validate checkpoint identity, exact deterministic cells, routes and precursor bindings."""
    if len(raw) > 4 * 1024 * 1024:
        raise ValueError('Oversize science feedstock record')
    data = _strict_json(raw)
    if (not isinstance(data, dict) or set(data) != {'version', 'episode_id', 'surface', 'force', 'sources'}
            or type(data['version']) is not int or data['version'] != 1
            or (data['episode_id'], data['surface'], data['force']) != (episode_id, 'nauvis', 'player')
            or not isinstance(data['sources'], dict) or len(data['sources']) > 512):
        raise ValueError('Invalid science feedstock scope or version')
    occupied, pipe_tiles, layouts = set(), set(), []
    pending_replacements, power_reservations = [], []
    try:
        branches, extensions = [], []
        for key, record in data['sources'].items():
            m = record['manifest']
            if m.get('foundation') is True:
                item, consumer, outlet = m['item'], m['consumer'], m['endpoint']
                if (item not in FOUNDATION_PLATES or key != _key(item, consumer)
                        or set(record) != {'manifest', 'sha256'} or record['sha256'] != plan_sha256(m)
                        or set(m) != {'foundation', 'item', 'consumer', 'endpoint', 'plan'}
                        or m['plan'] != _plan([]) or len(outlet) != 3
                        or not _valid_half_point(outlet[:2]) or outlet[2] not in _VECTORS):
                    raise ValueError('Invalid foundation feedstock binding')
                continue
            if _is_branch(m):
                branches.append((key, record))
                continue
            item, consumer, point, direction = m['item'], m['consumer'], m['centre'], m['direction']
            allowed_keys = {'manifest', 'sha256', 'dispatch_started', *({'replacements', 'power_preflight'} if item in ORES else ()),
                            *({'extension'} if SMELTING.get(item) in SMELTING else ())}
            if (set(record) - allowed_keys
                    or type(record.get('dispatch_started', True)) is not bool
                    or record['sha256'] != _source_sha(m, record.get('power_preflight'))):
                raise ValueError('Changed science feedstock manifest')
            if (key != _key(item, consumer) or (item in FLUIDS and consumer) or direction not in _VECTORS
                    or not _valid_half_point(point)):
                raise ValueError('Invalid science feedstock cell identity')
            outlet_direction = m['endpoint'][2] if len(m['endpoint']) == 3 else None
            if outlet_direction not in (None, direction) and (
                SMELTING.get(item) not in SMELTING or outlet_direction not in _perpendicular(direction)
            ):
                raise ValueError('Invalid science smelter outlet heading')
            cells, _, _ = _layout(item, point, direction, outlet_direction=outlet_direction,
                                  inlet_span=m.get('inlet_span'), inlet_flow=m.get('inlet_flow'), bank=m.get('bank'))
            actions = m['plan']['phases'][0]['actions']
            pipes = actions[len(cells):]
            if any(a != _ghost('pipe', _position(a)) for a in pipes):
                raise ValueError('Unexpected science feedstock route hardware')
            tiles = set().union(*(entity_footprint_tiles(a) for a in actions))
            if occupied & tiles:
                raise ValueError('Overlapping science feedstock reservations')
            occupied.update(tiles)
            if m != _manifest(item, consumer, point, direction, pipes, m.get('taps'),
                              outlet_direction=outlet_direction, inlet_span=m.get('inlet_span'),
                              inlet_flow=m.get('inlet_flow'), bank=m.get('bank')):
                raise ValueError('Unexpected science feedstock cell hardware')
            own_pipes = {_tile(_position(a)) for a in actions if a['entity'] == 'pipe'}
            pipe_tiles.update(own_pipes)
            layouts.append((m, pipes, own_pipes))
            if 'power_preflight' in record:
                power_reservations.append((m, record['power_preflight']))
            if 'extension' in record:
                extensions.append((key, record))
            if 'replacements' in record:
                if record.get('dispatch_started') is False:
                    raise ValueError('Unsubmitted science feedstock cannot hold replacements')
                reps = record['replacements']
                if not isinstance(reps, list) or not (1 <= len(reps) <= 64):
                    raise ValueError('Invalid science ore replacements list')
                pending_replacements.append((item, m, reps))
        for key, record in branches:
            _validate_branch_record(data['sources'], key, record, occupied)
        for key, record in extensions:
            from orchestrator.science_smelter_extension import validate_record
            validate_record(data['sources'], key, record, occupied)
        for item, m, reps in pending_replacements:
            apron = {_tile(p) for p in _outlet_apron(m)}
            for rep in reps:
                _validate_replacement_record(item, m, rep, occupied, apron)
        future = set()
        for m, preflight in power_reservations:
            _validate_power_preflight(data['sources'], m, preflight, occupied, future)
        for m, _, _ in layouts:
            if _bank_lane_ends(m) & occupied:
                raise ValueError('Science smelter bank lane end is occupied')
        for m, pipes, own_pipes in layouts:
            parents = {i: data['sources'][k]['manifest'] for i, k in m['dependencies'].items()}
            other_pipes = pipe_tiles - own_pipes if m.get('taps') else frozenset()
            _validate_links(m, parents, pipes, legacy_point_extent=True, owned_pipes=other_pipes)
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError('Malformed science feedstock certificate') from exc
    return data


def _validate_branch_record(sources, key, record, occupied):
    m = record['manifest']
    if (set(record) - {'manifest', 'sha256', 'dispatch_started'}
            or type(record.get('dispatch_started', True)) is not bool
            or record['sha256'] != plan_sha256(m)):
        raise ValueError('Changed science feedstock branch manifest')
    item, consumer, parent_key = m['item'], m['consumer'], m['branch_of']
    if key != _key(item, consumer) or item in FLUIDS or parent_key == key:
        raise ValueError('Invalid science feedstock branch identity')
    seen, cursor = {key}, parent_key
    while True:
        parent = sources[cursor]['manifest']
        if parent['item'] != item:
            raise ValueError('Wrong science feedstock branch parent')
        if not _is_branch(parent):
            break
        cursor = parent['branch_of']
        if cursor in seen:
            raise ValueError('Cyclic science feedstock branch')
        seen.add(cursor)
    source = sources[parent_key]['manifest']['endpoint']
    if m != _branch_manifest(item, consumer, parent_key, source, m['direction']):
        raise ValueError('Unexpected science feedstock branch hardware')
    tiles = set().union(*(entity_footprint_tiles(a) for a in m['plan']['phases'][0]['actions']))
    if occupied & tiles:
        raise ValueError('Overlapping science feedstock reservations')
    occupied.update(tiles)


def _connected_pipes(start, tiles):
    seen = {start}
    todo = [start]
    while todo:
        current = todo.pop()
        for direction in _VECTORS:
            neighbor = _shift(current, direction, 1)
            if neighbor in tiles and neighbor not in seen:
                seen.add(neighbor)
                todo.append(neighbor)
    return seen


def _validate_links(m, parents, pipes, *, legacy_point_extent=False, owned_pipes=frozenset()):
    item = m['item']
    for ingredient in _inputs(item):
        parent = parents[ingredient]
        if parent['item'] != ingredient:
            raise ValueError('Wrong science feedstock parent')
        if ingredient not in FLUIDS:
            source = parent['endpoint']
            span = m.get('inlet_span')
            tunnel = m.get('inlet_flow') or m['direction']
            if span is not None and source[2] != tunnel:
                raise ValueError('Misaligned smelter inlet tunnel')
            inlet = _shift(m['centre'], m['direction'], -3)
            if span is not None:
                inlet = _shift(inlet, tunnel, -1 - span)
            if m['direction'] == opposite(source[2]) or _shift(source, source[2], 1) != inlet:
                raise ValueError('Disconnected solid feedstock input')
            if 'bank' in m and (parent.get('foundation') is not True or source[2] != m['direction']):
                raise ValueError('Science smelter bank needs a straight foundation plate inlet')
    route = {_tile(_position(a)) for a in pipes}
    cells, _, _ = _layout(item, m['centre'], m['direction'], inlet_span=m.get('inlet_span'),
                          inlet_flow=m.get('inlet_flow'), bank=m.get('bank'))
    occupied = set().union(*(entity_footprint_tiles(a) for a in cells))
    occupied.update(_tile(parent['endpoint']) for parent in parents.values())
    if route & occupied:
        raise ValueError('Science route overlaps an endpoint or machine')
    if len(route) != len(pipes) or any(_centre(_tile(_position(a))) != _position(a) for a in pipes):
        raise ValueError('Invalid pipe tile')
    networks = {}
    taps = m.get('taps', {})
    if not isinstance(taps, dict) or not taps.keys() <= (parents.keys() & {'petroleum-gas'}):
        raise ValueError('Invalid science feedstock taps')
    for fluid, port in m['ports'].items():
        network = {_tile(port)}
        if fluid in parents:
            point = taps.get(fluid, parents[fluid]['endpoint'])
            if fluid in taps and (not isinstance(point, list) or len(point) != 2
                    or any(type(n) not in (float, int) or not math.isfinite(n) or n % 1 != .5 for n in point)):
                raise ValueError('Invalid science feedstock tap position')
            network.add(_tile(point))
        networks[fluid] = network
    for fluid, ends in networks.items():
        seen = _connected_pipes(_tile(m['ports'][fluid]), route | ends)
        if not ends <= seen:
            raise ValueError(f'Disconnected pipe for {fluid}')
        for other, other_ends in networks.items():
            if other != fluid and any(_shift(p, d, 1) in other_ends or p in other_ends
                                      for p in seen for d in _VECTORS):
                raise ValueError(f'Merged pipes for {fluid} and {other}')
        if fluid in taps:
            existing = _connected_pipes(_tile(parents[fluid]['endpoint']), owned_pipes)
            if _tile(taps[fluid]) not in (existing & owned_pipes):
                raise ValueError('Science feedstock tap is outside the owned source segment')
            validate_pipeline_span(list(seen | existing))
        else:
            validate_pipeline_span(list(seen), legacy_point_extent=legacy_point_extent)
        route -= seen
    if route:
        raise ValueError('Unbound science feedstock pipes')


def _load(path, episode):
    if path.exists():
        return decode_feedstock_record(path.read_bytes(), episode)
    return {'version': 1, 'episode_id': episode, 'surface': 'nauvis', 'force': 'player', 'sources': {}}


def _bounds(points, margin):
    return ((min(x for x, _ in points) - margin, min(y for _, y in points) - margin),
            (max(x for x, _ in points) + margin, max(y for _, y in points) + margin))


# Manual placement may allow replacement. Fresh sources must own their hardware.
_FRESH_PLACEMENT = """
local function can_place_fresh(surface, name, position, direction)
  if not surface.can_place_entity{name=name,position=position,force='player',
      direction=defines.direction[direction or 'north'],build_check_type=defines.build_check_type.manual} then
    return false
  end
  local x,y=position.x or position[1],position.y or position[2]
  for _,e in pairs(surface.find_entities_filtered{position=position,radius=0.05,force='player'}) do
    if e.position.x==x and e.position.y==y and (e.name==name or e.type=='entity-ghost') then
      return false
    end
  end
  return true
end
"""


def _placeable(client, actions):
    lua = _FRESH_PLACEMENT + """
local s=game.surfaces.nauvis
local source_cell=false
for _,a in ipairs(placements) do
  if a.entity=='electric-furnace' or a.entity=='chemical-plant' then source_cell=true break end
end
for _,a in ipairs(placements) do
  if not can_place_fresh(s,a.entity,a.position,a.direction) then
    rcon.print('blocked') return
  end
  if source_cell and a.entity=='underground-belt' then
    for _,e in pairs(s.find_entities_filtered{position=a.position,radius=prototypes.entity[a.entity].max_underground_distance}) do
      if (e.name==a.entity or (e.type=='entity-ghost' and e.ghost_name==a.entity))
        and e.direction==defines.direction[a.direction] then
        local vertical=a.direction=='north' or a.direction=='south'
        if (vertical and e.position.x==a.position.x) or (not vertical and e.position.y==a.position.y) then
          rcon.print('blocked') return
        end
      end
    end
  end
end
rcon.print('clear')
"""
    return _query(client, 'placements', actions, lua) == 'clear'


_REAL_PLACEABLE = _placeable


def _query(client, name, value, lua):
    payload = json.dumps(value, separators=(',', ':'), allow_nan=False)
    return live_base.run_silent_command(
        client, 'local ' + name + '=helpers.json_to_table(' + live_base.lua_string(payload) + ');' + ' '.join(lua.splitlines())).strip()


_REAL_QUERY = _query


_RAW_SITE_HELPERS_LUA = _FRESH_PLACEMENT + """
local s=game.surfaces.nauvis
local function cost(e) return (e.position.x-q.near[1])^2+(e.position.y-q.near[2])^2 end
local function free(p, layout)
  for _,a in ipairs(layout) do
    local tile={p.x+a.position.x-0.5,p.y+a.position.y-0.5}
    local radius=(a.entity=='electric-mining-drill' or a.entity=='electric-furnace') and 1 or 0
    for x=math.floor(tile[1])-radius,math.floor(tile[1])+radius do
      for y=math.floor(tile[2])-radius,math.floor(tile[2])+radius do
        if q.blocked[x..','..y] then return false end
      end
    end
    if not can_place_fresh(s,a.entity,tile,a.direction) then return false end
  end
  return true
end
local function anchor_sites(p, positions, name, size, limit)
  local found={}
  for _,offset in ipairs(positions) do
    local point={p.x+offset[1]-0.5,p.y+offset[2]-0.5}
    local x,y=math.floor(point[1]),math.floor(point[2])
    local lowx,lowy=x-size+1,y-size+1
    local ok=true
    for a=lowx,x do for b=lowy,y do if q.blocked[a..','..b] then ok=false end end end
    if ok and s.count_entities_filtered{type='resource',area={{lowx,lowy},{x+1,y+1}}}==0
      and can_place_fresh(s,name,point) then
      found[#found+1]={kind='new',name=name,position=point}
      if #found>=limit then return found end
    end
  end
  return found
end
"""


def _solid_raw_site(client, item, near, reserved, smelting=None):
    # Try all cardinal drill orientations on the nearest pure resource sites.
    offsets = {d: _site_placements(_manifest(item, '', (0.5, 0.5), d, [])) for d in _VECTORS}
    blocked = {f'{x},{y}': True for x, y in reserved if abs(x-near[0]) < 406 and abs(y-near[1]) < 406}
    previews = _smelting_previews(item, smelting) if smelting else None
    raw = _query(client, 'q', {'item': item, 'near': near, 'layouts': offsets,
                              'blocked': blocked, 'smelters': previews}, _RAW_SITE_HELPERS_LUA + """
local rs=s.find_entities_filtered{type='resource',name=q.item,position=q.near,radius=400}
local function supports_smelter(p,d)
  if not q.smelters then return true end
  for _,layout in ipairs(q.smelters[d]) do
    if free(p, layout) then return true end
  end
  return false
end
local out={}
table.sort(rs,function(a,b) return cost(a)<cost(b) end)
for _,r in ipairs(rs) do
  local p=r.position
  local pure=true
  for _,v in pairs(s.find_entities_filtered{type='resource',area={{p.x-2.49,p.y-2.49},{p.x+2.49,p.y+2.49}}}) do
    if v.name~=q.item then pure=false break end
  end
  if pure then for _,d in ipairs({'east','west','north','south'}) do
    if free(p,q.layouts[d]) and supports_smelter(p,d) then
      if not q.smelters then rcon.print(helpers.table_to_json({p.x,p.y,d})) return end
      out[#out+1]={p.x,p.y,d}
      if #out>=128 then rcon.print(helpers.table_to_json(out)) return end
    end
  end end
end
if q.smelters and #out>0 then rcon.print(helpers.table_to_json(out)) else rcon.print('null') end
""")
    result = json.loads(raw)
    if smelting and result is not None:
        for x, y, direction in result:
            centre = x, y
            mine = _manifest(item, '', centre, direction, [])
            preflight = _mine_smelter_power(client, mine, smelting, reserved)
            if preflight is not None:
                return centre, direction, preflight
        result = None
    if result is None:
        suffix = ' with a powerable drill and smelter' if smelting else ''
        raise StuckError(f'No legal pure {item} mining site{suffix}', code='science_source_site_wait',
                         state='planned', classification='intended_difficulty')
    return tuple(result[:2]), result[2]


def _ore_candidate_layout(centre, direction):
    cell, output, _ = _cell('iron-ore', centre, direction)
    return [*cell, _ghost('transport-belt', _shift(output[:2], direction, 1), direction=direction)]


def _ore_replacement_candidates(client, item, near, reserved, *, limit=40):
    """Survey pure ore sites and ore-safe power terminals in one RCON call."""
    if _query is _REAL_QUERY and not hasattr(client, 'command'):
        return True, []
    layouts = {d: _ore_candidate_layout((0.5, 0.5), d) for d in _VECTORS}
    power_offsets = {}
    for d, layout in layouts.items():
        layout_tiles = {tile for a in layout for tile in entity_footprint_tiles(a)}
        power_offsets[d] = {
            pole: [list(pt) for pt in sorted(
                hookup_pole_sites((0.5, 0.5), 3, layout_tiles, pole),
                key=lambda pt: (math.dist((0.5, 0.5), pt), pt),
            )]
            for pole in ('medium-electric-pole', 'substation')
        }
    blocked = {f'{x},{y}': True for x, y in reserved if abs(x - near[0]) < 406 and abs(y - near[1]) < 406}
    pole_supply = {name: spec['supply'] for name, spec in POLE_SPECS.items()}
    raw = _query(client, 'q', {
        'item': item, 'near': list(near), 'layouts': layouts, 'blocked': blocked,
        'power_offsets': power_offsets, 'pole_supply': pole_supply, 'limit': limit,
    }, _RAW_SITE_HELPERS_LUA + """
local generation={}
for _,e in pairs(s.find_entities_filtered{force='player',
    type={'electric-energy-interface','generator','solar-panel','burner-generator','fusion-generator'}}) do
  local ok,id=pcall(function() return e.electric_network_id end)
  if ok and id then
    local kw=0
    if e.type=='electric-energy-interface' then
      local okw,w=pcall(function() return e.power_production end)
      if okw and type(w)=='number' and w==w and w~=math.huge and w~=-math.huge then kw=w*60/1000 end
    end
    if kw==0 then
      local okp,p=pcall(function() return e.prototype.get_max_energy_production() end)
      if okp and type(p)=='number' and p==p and p~=math.huge and p~=-math.huge then kw=p*60/1000 end
    end
    generation[id]=(generation[id] or 0)+kw
  end
end
local selected,best_kw=nil,-1
for id,kw in pairs(generation) do
  if kw>best_kw or (kw==best_kw and (selected==nil or id<selected)) then selected=id;best_kw=kw end
end
local powered_poles={}
local has_clear_grid=false
if selected~=nil and best_kw>0 then
  for _,e in pairs(s.find_entities_filtered{type='electric-pole',force='player'}) do
    local ok,id=pcall(function() return e.electric_network_id end)
    local supply=q.pole_supply[e.name]
    if ok and id==selected and supply then
      local clear=s.count_entities_filtered{type='resource',area=e.bounding_box}==0
      if clear then has_clear_grid=true end
      powered_poles[#powered_poles+1]={x=e.position.x,y=e.position.y,name=e.name,supply=supply,clear=clear}
    end
  end
end
local function existing_anchor(p)
  for _,pole in ipairs(powered_poles) do
    if math.max(math.abs(p.x-pole.x),math.abs(p.y-pole.y))<pole.supply+1.5 then
      return {kind='existing',name=pole.name,position={pole.x,pole.y}}
    end
  end
  return nil
end
local rs=s.find_entities_filtered{type='resource',name=q.item,position=q.near,radius=400}
table.sort(rs,function(a,b) return cost(a)<cost(b) end)
local seen,out={},{}
for _,r in ipairs(rs) do
  local p=r.position
  local k=p.x..','..p.y
  if not seen[k] and r.amount>0 then
    seen[k]=true
    local pure=true
    for _,v in pairs(s.find_entities_filtered{type='resource',area={{p.x-2.49,p.y-2.49},{p.x+2.49,p.y+2.49}}}) do
      if v.name~=q.item then pure=false break end
    end
    if pure then
      local existing=existing_anchor(p)
      for _,d in ipairs({'east','west','north','south'}) do
        if free(p,q.layouts[d]) then
          local anchors={}
          if existing then anchors[1]=existing end
          if existing or has_clear_grid or #powered_poles==0 then
            for _,a in ipairs(anchor_sites(p,q.power_offsets[d]['medium-electric-pole'],'medium-electric-pole',1,4)) do
              anchors[#anchors+1]=a
            end
            for _,a in ipairs(anchor_sites(p,q.power_offsets[d]['substation'],'substation',2,2)) do
              anchors[#anchors+1]=a
            end
          end
          if #anchors>0 then
            out[#out+1]={p.x,p.y,d,anchors}
            if #out>=q.limit then
              rcon.print(helpers.table_to_json({has_grid=(selected~=nil and best_kw>0),candidates=out}))
              return
            end
          end
        end
      end
    end
  end
end
rcon.print(helpers.table_to_json({has_grid=(selected~=nil and best_kw>0),candidates=out}))
""")
    decoded = json.loads(raw)
    if isinstance(decoded, list):
        return True, [(tuple(entry[:2]), entry[2], entry[3]) for entry in decoded]
    has_grid = bool(decoded.get('has_grid', True))
    candidates = [(tuple(entry[:2]), entry[2], entry[3]) for entry in decoded.get('candidates', ())]
    return has_grid, candidates


def _raw_site(client, item, near, reserved, smelting=None):
    if item in ORES:
        return _solid_raw_site(client, item, near, reserved, smelting)
    if item == 'water':
        site = chemical_survey.nearest_offshore_pump_site(client, 'nauvis', near)
    else:
        from orchestrator.stage_chemical import _crude_patch_tiles
        well = live_base.nearest_resource(client, 'nauvis', item, near)
        site = None
        if well is not None:
            candidates = set(_crude_patch_tiles(client, 'nauvis', well[0])) | {well[0]}
            occupied = live_base.occupied_tiles(client, 'nauvis', *_bounds(candidates, 4), include_clutter=True)
            for p in sorted(candidates, key=lambda p: (math.dist(near, p), p)):
                site = pumpjack_site_nearest(p, near, blocked_tiles=occupied | set(reserved))
                if site:
                    break
    if site is None:
        raise StuckError(f'No legal {item} pump site')
    return tuple(site['position']), site['direction']


def _foreign_ports(client, low, high, source):
    # Reserve every tile at which any other fluid box could physically connect.
    raw = _query(client, 'q', {'area': [low, high], 'source': source}, """
local s=game.surfaces.nauvis
local seen,out={},{}
local function add(p)
  local x,y=math.floor(p.x),math.floor(p.y)
  local k=x..','..y
  if not seen[k] then out[#out+1]={x,y} seen[k]=true end
end
for _,e in pairs(s.find_entities_filtered{area=q.area}) do
  if not (e.name=='pipe' and e.force.name=='player' and e.position.x==q.source[1] and e.position.y==q.source[2]) then
    if e.type=='entity-ghost' then
      if e.ghost_type=='pipe' or e.ghost_type=='pipe-to-ground' or e.ghost_prototype.fluidbox_prototypes[1] then
        local b=e.bounding_box
        for x=math.floor(b.left_top.x)-1,math.ceil(b.right_bottom.x) do
          for y=math.floor(b.left_top.y)-1,math.ceil(b.right_bottom.y) do add({x=x,y=y}) end
        end
      end
    else
      for i=1,e.fluids_count do
        for _,c in pairs(e.get_fluid_box_pipe_connections(i) or {}) do add(c.target_position) end
      end
    end
  end
end
rcon.print(helpers.table_to_json(out))
""")
    result = json.loads(raw)
    return {tuple(p) for p in result}


def _petroleum_segment(client, parent):
    source = _tile(parent['endpoint'])
    low, high = _bounds([source], MAX_PIPELINE_SPAN)
    config = active_session_config()
    taps, segment, _ = chemical_survey.petroleum_pipes(
        client, 'nauvis', 'player', [parent['centre']], [source], low, high,
        **({'unmarked_taps': True} if config and config.science_fluid_trunk else {}),
    )
    return taps, segment


def _science_gas_trunk(client, parents, reserved):
    """Intersect the owned surface route with the refinery's current native segment."""
    config = active_session_config()
    if not config or not config.science_fluid_trunk or 'petroleum-gas' not in parents:
        return None
    parent = parents['petroleum-gas']
    source = _tile(parent['endpoint'])
    owned = _connected_pipes(source, {p for p, name in reserved.items() if name == 'pipe'})
    if len(owned) == 1:
        return set(), owned
    taps, segment = _petroleum_segment(client, parent)
    return (taps & owned) - {source}, owned | segment


def _outside_construction(low, high, ports):
    """Estimate construction coverage at pipe centres before native verification."""
    from orchestrator.construction_coverage import _ROBOPORT_SERVICE_AREAS

    radius, square = _ROBOPORT_SERVICE_AREAS['construction']
    config = active_session_config()
    square = square or bool(config and config.roboport_area_planning)
    outside = set()
    for y in range(low[1], high[1] + 1):
        spans = []
        for px, py in ports:
            dy = abs(y + .5 - py)
            if dy <= radius:
                dx = radius if square else math.sqrt(radius ** 2 - dy ** 2)
                spans.append((math.ceil(px - dx - .5), math.floor(px + dx - .5)))
        x = low[0]
        for left, right in sorted(spans):
            outside.update((u, y) for u in range(x, min(left, high[0] + 1)))
            x = max(x, right + 1)
        outside.update((u, y) for u in range(x, high[0] + 1))
    return outside


def _covered_gas_route(client, start, target, low, high, connect, blocked, direct):
    """Avoid another powered roboport chain when a covered path fits the search allowance."""
    ports = live_base.roboport_positions(client, 'nauvis', 'player')
    outside = _outside_construction(low, high, ports)
    missing = outside.intersection(direct[1][0]['tiles']) - {start}
    if target in outside or not missing:
        return direct
    try:
        covered = connect(blocked | outside)
    except ValueError:
        return direct
    # Limit the extra bill to one search margin. The selected plan still
    # requires full funding and an independent coverage check before dispatch.
    extra = len(covered[1][0]['tiles']) - len(direct[1][0]['tiles'])
    if extra > ROUTE_SEARCH_MARGIN:
        return direct
    operation_facts.record('science_gas_corridor', start=list(start), target=list(target),
                           avoided_uncovered_tiles=len(missing), extra_pipes=extra)
    return covered


def _pipe_routes(client, m, parents, reserved=None, *, trunk=None):
    reserved = reserved or {}
    base = m['plan']['phases'][0]['actions']
    bodies = set().union(*(entity_footprint_tiles(a) for a in base))
    # The funded cell must leave a straight continuation for its consumer.
    bodies.update(map(_tile, _outlet_apron(m)))
    owned_pipes = {tile for tile, name in reserved.items() if name == 'pipe'}
    pipes, taps = [], {}
    installed = set()
    for fluid, port in m['ports'].items():
        if fluid not in parents:
            p = _tile(port)
            if p in _foreign_ports(client, *_bounds([p], 5), port) or any(
                reserved.get(_shift(p, d, 1)) == 'pipe' for d in _VECTORS
            ):
                raise ValueError(f'{fluid} output would join an existing pipeline')
            continue
        a, b = _tile(parents[fluid]['endpoint']), _tile(port)
        attached = _connected_pipes(a, owned_pipes)

        def route(start, segment):
            low, high = _bounds([start, b], ROUTE_SEARCH_MARGIN + 4)
            # Pipe ghosts survive clutter, but source-site validation rejects
            # it; route around rocks/trees so the funded cell stays placeable.
            obstacles = (live_base.occupied_tiles(client, 'nauvis', low, high, include_clutter=True)
                         | bodies | reserved.keys())
            blocked_ports = _foreign_ports(client, low, high, _centre(start))
            other_ports = {_tile(point) for other, point in m['ports'].items() if other != fluid}
            blocked_ports.update(installed | other_ports)
            blocked_ports.update(_shift(p, d, 1) for p in (owned_pipes | installed | other_ports) - {start}
                                 for d in _VECTORS)
            if b in blocked_ports:
                raise ValueError(f'{fluid} port would connect to another pipeline')

            def connect(hard):
                return plan_shortest_fluid_chain_link(
                    start, [b], fluid, hard_tiles=hard - {start, b},
                    existing_tiles=[start, b], clearance=0, foreign=[{'fluid': fluid, 'tiles': sorted(segment)}],
                    prefer_spacing=True, respect_pipeline_span=True)

            blocked = obstacles | blocked_ports
            direct = connect(blocked)
            if trunk is None or fluid != 'petroleum-gas':
                return direct
            return _covered_gas_route(client, start, b, low, high, connect, blocked, direct)

        def branch(candidates, segment):
            for tap in sorted(candidates, key=lambda p: (math.dist(p, b), p))[:12]:
                try:
                    result = route(tap, segment)
                except ValueError:
                    continue
                taps[fluid] = list(_centre(tap))
                return result
            return None

        shared = trunk if fluid == 'petroleum-gas' else None
        result = None
        if shared and shared[0]:
            # Ports close to the consumer may be on the wrong side of a lake,
            # factory or continuous belt. Search from all open trunk sides at once.
            low, high = _bounds([*shared[0], b], ROUTE_SEARCH_MARGIN + 4)
            occupied = (live_base.occupied_tiles(client, 'nauvis', low, high, include_clutter=True)
                        | bodies | reserved.keys() | installed) - {b}
            keepout = _foreign_ports(client, low, high, _centre(a))
            keepout.update(_shift(p, d, 1) for p in owned_pipes | installed for d in _VECTORS)
            tap = reachable_pipe_tap(shared[0], b, occupied, keepout, low, high)
            if tap is not None:
                result = branch({tap}, shared[1])
        if result is None:
            try:
                result = route(a, shared[1] if shared else attached)
            except ValueError:
                if fluid != 'petroleum-gas' or len(attached) == 1:
                    raise
                if shared:
                    result = branch(shared[0], shared[1])
                else:
                    live_taps, live_segment = _petroleum_segment(client, parents[fluid])
                    result = branch((live_taps & attached) - {a}, attached | live_segment)
                if result is None:
                    raise
        link, segments = result
        pipes.extend(link['phases'][0]['actions'])
        installed.update(segments[0]['tiles'])
    return pipes, taps


def _fluid_cell_candidates(client, parents):
    points = [parent['endpoint'] for parent in parents.values()]
    midpoint = tuple(sum(p[axis] for p in points) / len(points) for axis in range(2))
    # A shoreline or occupied district can cut off all midpoint approaches.
    # Retry on the source sides while keeping the same route and purity checks.
    centers = [(midpoint, 12)]
    centers.extend((tuple((mid + 4 * p) / 5 for mid, p in zip(midpoint, point, strict=True)), 16) for point in points)
    seen = set()
    config = active_session_config()
    ports = (live_base.roboport_positions(client, 'nauvis', 'player')
             if config and config.roboport_area_planning else ())

    def site_cost(site):
        # Check the surveyed 9x9 cell. Pipe candidates still pass their normal routing gates.
        x, y = site
        return construction_site_cost(((x + dx, y + dy) for dx in (.5, 8.5) for dy in (.5, 8.5)), ports)

    for center, offset in centers:
        x, y = map(math.floor, center)
        anchors = [(x, y), (x - offset, y), (x, y - offset), (x + offset, y), (x, y + offset)]
        areas = live_base.find_clear_areas(client, 'nauvis', anchors, 9, 9, avoid_resources=True)
        sites = [site for site in areas.values() if site]
        if ports:
            sites.sort(key=site_cost)
        for site in sites:
            if site not in seen:
                seen.add(site)
                yield (site[0] + 4.5, site[1] + 4.5), 'east'


def _source_power_loads(actions):
    return tuple((_position(a), ENTITY_FOOTPRINTS.get(a['entity'], 1)) for a in actions
                 if a['entity'] in {'electric-furnace', 'chemical-plant', 'oil-refinery', 'inserter'})


def _chemical_power_enabled(item):
    config = active_session_config()
    return item in CHEMICAL and config is not None and config.chemical_source_power


def _source_substation_loads(item, manifest, actions):
    if item in SMELTING or manifest.get('inlet_span') or _chemical_power_enabled(item):
        return _source_power_loads(actions)
    return ()


def _solid_cell_candidates(source):
    entry = _shift(source, source[2], 1)
    return [(_shift(entry, d, 3), d) for d in dict.fromkeys((source[2], *_VECTORS)) if d != opposite(source[2])]


def outlet_smelter(port, side):
    """ops_steel_outlet_room: the straight steel cell at a plate outlet, and one pole spot that powers all of it."""
    centre, heading = _solid_cell_candidates(tuple(port))[0]
    pole = _shift(centre, 'east' if side > 0 else 'west', 2)
    return _site_placements(_manifest('steel-plate', '', centre, heading, [])), pole


def _smelting_previews(ore, smelting):
    previews = {}
    for direction in _VECTORS:
        mine = _manifest(ore, '', (0.5, 0.5), direction, [])
        mine_tiles = _placement_tiles(mine['plan']['phases'][0]['actions'])
        layouts = []
        for centre, heading in _solid_cell_candidates(mine['endpoint']):
            layout = _site_placements(_manifest(smelting, '', centre, heading, []))
            if not mine_tiles & _placement_tiles(layout):
                layouts.append(layout)
        previews[direction] = layouts
    return previews


def _placement_tiles(actions):
    return set().union(*(entity_footprint_tiles(a) for a in actions))


def _cover_power_loads(client, loads, blocked, anchor, poles=()):
    """Build a dry-run corridor to every load using the shared bridge geometry."""
    poles = list(poles)
    occupied = set(blocked) | _placement_tiles(poles)
    grid = [anchor, *((_position(a), a['entity']) for a in poles)]
    for point, size in loads:
        if any(max(abs(x - y) for x, y in zip(point, pos, strict=True))
               < POLE_SPECS[name]['supply'] + size / 2 for pos, name in grid):
            continue
        start, start_name = min(grid, key=lambda pole: math.dist(point, pole[0]))
        for route in _power_terminal_routes(point, size, loads, start, start_name, occupied):
            if _placeable(client, route):
                poles.extend(route)
                occupied.update(_placement_tiles(route))
                grid.extend((_position(a), a['entity']) for a in route)
                break
        else:
            return None
    return poles


def _power_terminal_routes(point, size, loads, start, start_name, blocked):
    for name in ('medium-electric-pole', 'substation'):
        sites = hookup_pole_sites(point, size, blocked, name,
                                  also_supply=loads if name == 'substation' else ())
        spacing = min(POLE_SPECS[pole]['wire'] for pole in (name, start_name, 'medium-electric-pole'))
        for terminal in sorted(sites, key=lambda p: (math.dist(start, p), p)):
            footprint = footprint_tile_indices(terminal, int(POLE_SPECS[name]['size']))
            try:
                hops = _power_bridge_hops(start, terminal, spacing, blocked | footprint, orthogonal=True)
            except ValueError:
                continue
            yield [*(_ghost('medium-electric-pole', hop) for hop in hops), _ghost(name, terminal)]


def _mine_smelter_power(client, mine, smelting, reserved):
    centre = tuple(mine['centre'])
    anchor = live_base.nearest_powered_pole(client, 'nauvis', 'player', centre)
    if anchor is None:
        return None
    low, high = _bounds([centre, anchor[0]], 140)
    blocked = live_base.occupied_tiles(client, 'nauvis', low, high, include_resources=True) | reserved.keys()
    mine_tiles = _placement_tiles(_site_placements(mine))
    if _cover_power_loads(client, [(centre, 3)], blocked | mine_tiles, anchor) is None:
        return None
    for point, heading in _solid_cell_candidates(mine['endpoint']):
        smelter = _manifest(smelting, '', point, heading, [])
        layout = _site_placements(smelter)
        if _placement_tiles(layout) & (reserved.keys() | _placement_tiles(mine['plan']['phases'][0]['actions'])):
            continue
        if not _placeable(client, layout):
            continue
        obstacles = blocked | mine_tiles | _placement_tiles(layout)
        drill_poles = _cover_power_loads(client, [(centre, 3)], obstacles, anchor)
        if drill_poles is None:
            continue
        poles = _cover_power_loads(client, _source_power_loads(layout), obstacles, anchor, drill_poles)
        if poles is not None:
            return {'smelter': list(point), 'direction': heading, 'poles': poles}
    return None


def _has_source_power_site(client, footprint, reserved, *, allow_ore=False):
    """Test terminal footprints only. Wire routing and funding remain live service checks.

    ``allow_ore`` treats resource tiles as free pole sites; entities and reservations stay blocked.
    """
    loads = _source_power_loads(footprint)
    low, high = _bounds([point for point, _ in loads], POLE_SPECS['substation']['supply'] + 3)
    blocked = live_base.occupied_tiles(client, 'nauvis', low, high, include_resources=not allow_ore) | set(reserved)
    blocked.update(_placement_tiles(footprint))
    producer, size = loads[0]
    if hookup_pole_sites(producer, size, blocked, 'substation', also_supply=loads):
        return True
    for point, size in loads:
        if hookup_pole_sites(point, size, blocked, 'medium-electric-pole'):
            continue
        existing = live_base.nearest_powered_pole(client, 'nauvis', 'player', point)
        if existing is None:
            return False
        pole, name = existing
        reach = POLE_SPECS.get(name, {}).get('supply', 0) + size / 2
        if max(abs(x - y) for x, y in zip(point, pole, strict=True)) >= reach:
            return False
    return True


def _ore_power_fallback(item):
    """Opt-in: a processed-plate smelter (steel) may hook up on ore when no ore-safe site exists."""
    config = active_session_config()
    return bool(config and config.science_steel_power_fallback and SMELTING.get(item) in SMELTING)


def _straight_attempts(item, source):
    """Tunnel along the tap heading and keep the cell on the tunnel line."""
    flow = source[2]
    return [
        (_shift(source, flow, span + 5), flow, out, [], span, None)
        for span in range(2, UNDERGROUND_REACH['transport-belt'] + 1)
        for out in ((flow, *_perpendicular(flow)) if item in SMELTING else (flow,))
    ]


def _turned_attempts(item, source):
    """Tunnel along the tap heading, then turn the intake belt to either side."""
    flow = source[2]
    return [
        (_shift(_shift(source, flow, span + 2), turn, 3), turn, out, [], span, flow)
        for span in range(2, UNDERGROUND_REACH['transport-belt'] + 1)
        for turn in _perpendicular(flow)
        # A smelter inserter may also discharge sideways; a chemical plant keeps its heading.
        for out in ((turn, *_perpendicular(turn)) if item in SMELTING else (turn,))
    ]


def _tap_attempts(item, source):
    """Every bounded layout a waiting tap could still choose: adjacent, straight tunnel, turned."""
    adjacent = [(c, d, out, None, None) for c, d in _solid_cell_candidates(source)
                for out in ((d, *_perpendicular(d)) if item in SMELTING and SMELTING[item] in SMELTING else (d,))]
    tunnels = (*_straight_attempts(item, source), *_turned_attempts(item, source))
    return adjacent + [(c, d, out, span, f) for c, d, out, _, span, f in tunnels]


def _tunnels(actions):
    """Underground pairs as (heading, fixed axis, low, high) along their line."""
    tunnels = []
    belts = [a for a in actions if a['entity'] == 'underground-belt']
    for entry, exit_ in zip(belts[::2], belts[1::2]):
        (ax, ay), (bx, by) = _tile(_position(entry)), _tile(_position(exit_))
        vertical = entry['direction'] in ('north', 'south')
        line, a, b = (ax, ay, by) if vertical else (ay, ax, bx)
        tunnels.append((entry['direction'], line, min(a, b), max(a, b)))
    return tunnels


_SIBLING_TAPS = 4


def _sibling_keeper(client, item, source, sibling_taps, reserved):
    """Whether a turned layout leaves each nearby waiting tap at least one legal cell.

    Bounded: the nearest few taps, each with its fixed attempt list and cached native checks.
    Limits: sibling power and pipe routes are not reserved here; they are checked at their own turn.
    """
    if not sibling_taps or source is None or len(source) != 3:
        return lambda _footprint: True
    reach = 2 * (UNDERGROUND_REACH['transport-belt'] + 6)
    taps = sorted(
        (tuple(t) for t in sibling_taps
         if len(t) == 3 and t[2] in _VECTORS and tuple(t[:2]) != tuple(source[:2])
         and max(abs(t[0] - source[0]), abs(t[1] - source[1])) <= reach),
        key=lambda t: (abs(t[0] - source[0]) + abs(t[1] - source[1]), t))[:_SIBLING_TAPS]
    own_apron = {_tile(_shift(source, source[2], d)) for d in (1, 2)}
    native = {}

    def options(tap):
        apron = {_tile(_shift(tap, tap[2], d)) for d in (1, 2)}
        blocked = {t for t, name in reserved.items() if not (t in apron and name == 'outlet_apron')} | own_apron
        for centre, direction, out, span, flow in _tap_attempts(item, tap):
            try:
                footprint = _site_placements(_manifest(item, '', centre, direction, [], outlet_direction=out,
                                                       inlet_span=span, inlet_flow=flow))
            except ValueError:
                continue
            tiles = _placement_tiles(footprint)
            if tiles & blocked:
                continue
            key = (tap, centre, direction, out, span, flow)
            if key not in native:
                native[key] = _placeable(client, footprint)
            if native[key]:
                yield tiles, _tunnels(footprint)

    def crossed(ours, theirs):
        return any(h == g and line == other and lo <= other_hi and other_lo <= hi
                   for h, line, lo, hi in ours for g, other, other_lo, other_hi in theirs)

    def keeps(footprint):
        tiles, tunnels = _placement_tiles(footprint), _tunnels(footprint)
        return all(any(not (tiles & theirs) and not crossed(tunnels, their_tunnels)
                       for theirs, their_tunnels in options(tap)) for tap in taps)
    return keeps


def _open_sibling_taps(data, item, consumer, parents):
    """Endpoints of other taps of this cell's solid feed still waiting for their own cell of this product."""
    solid = next((i for i in _inputs(item) if i not in FLUIDS), None)
    if solid is None or solid not in parents or not _tunnel_inlet(item):
        return ()
    fed = {d for src in data['sources'].values() for d in src['manifest'].get('dependencies', {}).values()}
    own = _dependency_key(item, consumer, solid)
    return tuple(
        tuple(src['manifest']['endpoint']) for k, src in data['sources'].items()
        if k not in fed and k != own and not _is_branch(src['manifest'])
        and src['manifest'].get('item') == solid and len(src['manifest'].get('endpoint', ())) == 3
        and str(src['manifest'].get('consumer', '')).endswith('/' + item)
    )


def _choose_manifest(client, item, consumer, near, parents, reserved, smelting=None, *,
                     power_preflight=None, selected_smelter=None, sibling_taps=()):
    solid = next((i for i in _inputs(item) if i not in FLUIDS), None)
    trunk = _science_gas_trunk(client, parents, reserved)
    if not parents:
        candidates = [_raw_site(client, item, near, reserved, smelting)]
    elif selected_smelter:
        candidates = [(tuple(selected_smelter['smelter']), selected_smelter['direction'])]
    elif solid:
        candidates = _solid_cell_candidates(parents[solid]['endpoint'])
    else:
        candidates = _fluid_cell_candidates(client, parents)
        if trunk and trunk[0] and len(parents) > 1:
            # Site against the nearest installed takeoff to the other inlets.
            # Keep the original parent for validation, native readback and recovery.
            other = [p['endpoint'] for name, p in parents.items() if name != 'petroleum-gas']
            tap = min(trunk[0], key=lambda t: (sum(math.dist(p, _centre(t)) for p in other), t))
            local = {**parents, 'petroleum-gas': {'endpoint': _centre(tap)}}
            candidates = chain(_fluid_cell_candidates(client, local), candidates)
    layouts = ((centre, direction, direction, preflight) for centre, direction, *preflight in candidates)
    if item in SMELTING and solid in SMELTING:
        # An inserter can discharge onto a sideways belt without moving the furnace.
        layouts = chain(layouts, (
            (centre, direction, outlet_direction, [])
            for centre, direction in candidates
            for outlet_direction in _perpendicular(direction)
        ))
    reason = 'all candidate cells occupied'
    attempts = ((c, d, out, pre, None, None) for c, d, out, pre in layouts)
    turned = []
    config = active_session_config()
    if config and config.smelter_belt_extension and _tunnel_inlet(item) and not selected_smelter:
        # Keep the original tap. Tunnel under a crossing only after every adjacent layout fails.
        source = parents[solid]['endpoint']
        attempts = chain(attempts, _straight_attempts(item, source))
        # Machines beyond the crossing can block every straight span. Turn the intake
        # belt beside the tunnel exit; the cell then sits to one side of the tunnel line.
        turned = _turned_attempts(item, source)

    def routed(centre, direction, outlet_direction, span, inlet_flow):
        m = _manifest(item, consumer, centre, direction, [], outlet_direction=outlet_direction, inlet_span=span,
                      inlet_flow=inlet_flow)
        pipes, taps = _pipe_routes(client, m, parents, reserved, **({'trunk': trunk} if trunk else {}))
        m = _manifest(item, consumer, centre, direction, pipes, taps,
                      outlet_direction=outlet_direction, inlet_span=span, inlet_flow=inlet_flow)
        validate_build_plan(m['plan'])
        _validate_links(m, parents, pipes, owned_pipes={p for p, name in reserved.items() if name == 'pipe'})
        return m

    def legal(candidates, power_only):
        """Yield routed ore-safe cells; collect layouts that lack only an ore-safe pole site."""
        nonlocal reason
        for centre, direction, outlet_direction, preflight, span, inlet_flow in candidates:
            m = _manifest(item, consumer, centre, direction, [], outlet_direction=outlet_direction,
                          inlet_span=span, inlet_flow=inlet_flow)
            footprint = _site_placements(m)
            if (any(entity_footprint_tiles(a) & reserved.keys() for a in footprint)
                    or not _placeable(client, footprint)):
                continue
            # A selected smelter already has reserved poles. Other smelters
            # must have the same hookup choices here and at dispatch.
            needs_power_check = item in SMELTING and not selected_smelter
            if needs_power_check and not _has_source_power_site(client, footprint, reserved):
                reason = 'no ore-safe power hookup for the smelter and inserters'
                power_only.append((centre, direction, outlet_direction, span, inlet_flow, footprint))
                continue
            try:
                m = routed(centre, direction, outlet_direction, span, inlet_flow)
            except ValueError as error:
                reason = str(error)
                continue
            # The pipe route or discharge apron can occupy the last legal pole site.
            if item in CHEMICAL and (span or _chemical_power_enabled(item)) and not _has_source_power_site(
                    client, _site_placements(m), reserved):
                reason = 'no ore-safe power hookup for the chemical source and inserters'
                continue
            yield m, preflight

    def ore_powered(power_only):
        # A steel cell beside an on-ore trunk port has no ore-free pole site in reach. Its own
        # footprint already stands on ore; only after every ore-safe layout failed may the
        # terminal pole join it. Entity collisions and reservations remain blocked.
        nonlocal reason
        if not _ore_power_fallback(item):
            return
        for centre, direction, outlet_direction, span, inlet_flow, footprint in power_only:
            if not _has_source_power_site(client, footprint, reserved, allow_ore=True):
                continue
            try:
                yield routed(centre, direction, outlet_direction, span, inlet_flow)
            except ValueError as error:
                reason = str(error)

    # An adjacent or straight cell can box in a second waiting tap just as
    # easily as a turned intake. Prefer a layout preserving both during preflight.
    keeps = _sibling_keeper(client, item, (parents.get(solid) or {}).get('endpoint'), sibling_taps, reserved)
    protect = bool(config and config.roboport_area_planning and config.science_packet_forecast
                   and sibling_taps and item in SMELTING)
    fallback = None
    power_only = []
    for m, preflight in legal(attempts, power_only):
        if protect and not keeps(_site_placements(m)):
            fallback = fallback or m
            continue
        if preflight and power_preflight is not None:
            power_preflight.update(preflight[0])
        return m
    for m in ore_powered(power_only):
        if protect and not keeps(_site_placements(m)):
            fallback = fallback or m
            continue
        return m
    # Turned intakes come last. Prefer one that leaves each nearby waiting tap of the same
    # feed at least one legal cell of its own, so first-come order does not starve a sibling.
    power_only, spare = [], fallback
    for m, _ in legal(turned, power_only):
        if keeps(_site_placements(m)):
            return m
        spare = spare or m
    kept = [entry for entry in power_only if keeps(entry[5])]
    for m in ore_powered(kept):
        return m
    # Limit: no legal turned cell keeps every waiting sibling placeable. This source still
    # builds; the starved sibling later refuses with its own site wait.
    if spare is not None:
        return spare
    for m in ore_powered([entry for entry in power_only if entry not in kept]):
        return m
    raise StuckError(f'No physical {item} source could be placed and routed: {reason}',
                     code='science_source_site_wait', state='planned', classification='intended_difficulty')


def _district_reserved_tiles(bridge):
    from orchestrator import autonomous_builder
    from orchestrator.bootstrap_district import BootstrapDistrictLedger, BootstrapLifecycleError
    from orchestrator.research_operations import owned_lab_reservation_tiles

    lab_tiles = owned_lab_reservation_tiles('nauvis', 'player')
    districts = getattr(bridge, 'bootstrap_districts', None)
    if districts is None:
        # Dedicated sources share the saved district's land even if global routing clearance is off.
        districts = autonomous_builder._BOOTSTRAP_DISTRICT_LEDGER
    if not isinstance(districts, BootstrapDistrictLedger):
        return lab_tiles
    if (districts.episode_id, districts.surface, districts.force) != (
        getattr(bridge, 'episode_id', None), 'nauvis', 'player'
    ):
        return lab_tiles
    try:
        claims = districts.planned_placement_tiles()
    except (OSError, BootstrapLifecycleError) as error:
        raise StuckError(
            f'cannot read district placements for science feedstock routing: {error}',
            code='science_source_district_reservations_unreadable',
        ) from error
    return lab_tiles.union(*claims.values())


def _oil_plan_tiles(bridge):
    """ops_pack_input_progress: the saved plastic oil site, and one tile around it so no pipe joins another fluid.

    Parallel inputs start sulfur while the oil site still waits for parts. In 206215 sulfur's pipe took a
    planned pumpjack tile 130,000 ticks after the oil plan was saved, and plastic never recovered.
    """
    config = active_session_config()
    if not (config and getattr(config, 'pack_input_progress', False)):
        return set()
    from orchestrator.construction_coverage import _oil_reservation_tiles

    tiles = _oil_reservation_tiles(bridge, 'nauvis', 'player')
    return tiles | {(x + dx, y + dy) for x, y in tiles for dx, dy in _VECTORS.values()}


def _fresh_source_site(client, bridge, actions, *, power_reserved=None):
    """Unfunded drafts can lose their site to a district reservation before dispatch."""
    district_tiles = _district_reserved_tiles(bridge) | _oil_plan_tiles(bridge)
    return (
        all(entity_footprint_tiles(action).isdisjoint(district_tiles) for action in actions)
        and _placeable(client, actions)
        and (power_reserved is None or _has_source_power_site(client, actions, district_tiles | set(power_reserved)))
    )


def _power_reservation_tiles(data, *, exclude_key=None):
    reserved = set()
    for src in data['sources'].values():
        preflight = src.get('power_preflight')
        if not preflight:
            continue
        reserved.update(_placement_tiles(preflight['poles']))
        smelter_key, smelter = _smelter_reservation(src['manifest'], preflight)
        if smelter_key != exclude_key and smelter_key not in data['sources']:
            reserved.update(_placement_tiles(_site_placements(smelter)))
    return reserved


def owned_feedstock_power_tiles(bridge, surface, force):
    if ((surface, force) != ('nauvis', 'player')
            or getattr(bridge, 'episode_id', None) is None
            or getattr(bridge, 'script_output', None) is None):
        return set()
    episode, path = _identity(bridge, surface, force)
    return _power_reservation_tiles(_load(path, episode))


def _unsubmitted_pipe_route_tiles(data):
    return {
        tile
        for src in data['sources'].values()
        if src.get('dispatch_started') is False
        for phase in src['manifest']['plan']['phases']
        for a in phase['actions']
        if a['entity'] == 'pipe'
        for tile in entity_footprint_tiles(a)
    }


def owned_unsubmitted_feedstock_pipe_tiles(bridge, surface, force):
    """Return pipe tiles committed by unsubmitted science feedstock drafts."""
    if ((surface, force) != ('nauvis', 'player')
            or getattr(bridge, 'episode_id', None) is None
            or getattr(bridge, 'script_output', None) is None):
        return set()
    episode, path = _identity(bridge, surface, force)
    return _unsubmitted_pipe_route_tiles(_load(path, episode))


def _unsubmitted_source_tiles(data):
    # A funded draft owns every planned tile (plant, inserters, tunnel ends, pipes) and its outlet apron.
    tiles = set()
    for src in data['sources'].values():
        if src.get('dispatch_started') is not False:
            continue
        for phase in src['manifest']['plan']['phases']:
            tiles.update(_placement_tiles(phase['actions']))
        tiles.update(_tile(p) for p in _outlet_apron(src['manifest']))
    return tiles


def owned_unsubmitted_feedstock_source_tiles(bridge, surface, force):
    """Return all tiles committed by unsubmitted science feedstock drafts, not only their pipes."""
    if ((surface, force) != ('nauvis', 'player')
            or getattr(bridge, 'episode_id', None) is None
            or getattr(bridge, 'script_output', None) is None):
        return set()
    episode, path = _identity(bridge, surface, force)
    return _unsubmitted_source_tiles(_load(path, episode))


def _reserved_tiles(data, *, bridge=None, exclude_key=None, parent_keys=(), include_aprons=True):
    reserved = {
        tile: a['entity']
        for source_key, src in data['sources'].items()
        if source_key != exclude_key
        for a in src['manifest']['plan']['phases'][0]['actions']
        for tile in entity_footprint_tiles(a)
    }
    for source_key, src in data['sources'].items():
        if include_aprons and source_key != exclude_key and source_key not in parent_keys:
            for p in _outlet_apron(src['manifest']):
                reserved.setdefault(_tile(p), 'outlet_apron')
        for rep in src.get('replacements', ()):
            for a in rep['plan']['phases'][0]['actions']:
                for tile in entity_footprint_tiles(a):
                    reserved[tile] = a['entity']
        if source_key != exclude_key and 'extension' in src:
            from orchestrator.science_smelter_extension import tiles as extension_tiles
            for tile in extension_tiles(src):
                reserved.setdefault(tile, 'smelter_extension')
        if source_key != exclude_key:
            for tile in _bank_lane_ends(src['manifest']):
                reserved.setdefault(tile, 'bank_clearance')
    for tile in _power_reservation_tiles(data, exclude_key=exclude_key):
        reserved.setdefault(tile, 'source_power_preflight')
    for tile in _district_reserved_tiles(bridge):
        reserved.setdefault(tile, 'bootstrap_district')
    for tile in _oil_plan_tiles(bridge):
        reserved.setdefault(tile, 'oil_plan')
    return reserved


def _foundation_branch_reservations(bridge, parents):
    """Keep new cells clear of existing branch hardware and the next splitter and outlet."""
    if not any(p.get('foundation') is True for p in parents.values()):
        return {}
    from orchestrator.foundation_plate_trunks import reserved_branch_tiles

    # The intake starts after the parent's outlet. Claims there can belong to a different branch.
    # The land kept at this source's own outlet is what it is about to build on.
    own = {p.get('consumer') for p in parents.values() if p.get('foundation') is True}
    return dict.fromkeys(reserved_branch_tiles(bridge, 'nauvis', 'player', own=own), 'foundation_branch')


def _clear_ore_entry_sides(client, endpoint, reserved):
    ox, oy, flow = endpoint
    sides = [d for d in dict.fromkeys((opposite(flow), *_VECTORS)) if d != flow]
    candidates = []
    for side in sides:
        to_endpoint = opposite(side)
        turn_pos = _shift((ox, oy), side, 1)
        if _tile(turn_pos) in reserved:
            continue
        arrivals = [a for a in dict.fromkeys((to_endpoint, *_VECTORS)) if a != opposite(to_endpoint)]
        for arrival in arrivals:
            ingress_pos = _shift(turn_pos, arrival, -1)
            if _tile(ingress_pos) in reserved:
                continue
            candidates.append((turn_pos, to_endpoint, arrival, ingress_pos))
    if not candidates:
        return []
    if _placeable is _REAL_PLACEABLE:
        if _query is _REAL_QUERY and not hasattr(client, 'command'):
            return []
        unique = list({
            (pos, direction): _ghost('transport-belt', pos, direction=direction)
            for turn_pos, to_endpoint, arrival, ingress_pos in candidates
            for pos, direction in ((turn_pos, to_endpoint), (ingress_pos, arrival))
        }.values())
        raw = _query(client, 'placements', unique, _FRESH_PLACEMENT + """
local s=game.surfaces.nauvis
local clear={}
for _,a in ipairs(placements) do
  local ok=can_place_fresh(s,a.entity,a.position,a.direction)
  clear[#clear+1]=ok
end
rcon.print(helpers.table_to_json(clear))
""")
        flags = json.loads(raw)
        ok_keys = {
            ((a['position']['x'], a['position']['y']), a['direction'])
            for a, flag in zip(unique, flags, strict=True) if flag
        }
        return [
            entry for entry in candidates
            if (entry[0], entry[1]) in ok_keys and (entry[3], entry[2]) in ok_keys
        ]
    return [
        entry for entry in candidates
        if _placeable(client, [
            _ghost('transport-belt', entry[0], direction=entry[1]),
            _ghost('transport-belt', entry[3], direction=entry[2]),
        ])
    ]


def _has_ore_power_hookup(client, centre, blocked):
    radius = POLE_SPECS['substation']['supply'] + 5
    occupied = live_base.occupied_tiles(
        client, 'nauvis', (centre[0] - radius, centre[1] - radius),
        (centre[0] + radius, centre[1] + radius), include_resources=True,
    )
    all_blocked = occupied | set(blocked)
    existing = live_base.nearest_powered_pole(client, 'nauvis', 'player', centre, avoid_resources=True)
    if existing is not None:
        pole, name = existing
        reach = POLE_SPECS.get(name, {}).get('supply', 0) + 1.5
        if (max(abs(a - b) for a, b in zip(centre, pole, strict=True)) < reach
                and footprint_tile_indices(pole, int(POLE_SPECS[name]['size'])).isdisjoint(blocked)):
            return {'kind': 'existing', 'name': name, 'position': list(pole)}
    for name in ('medium-electric-pole', 'substation'):
        sites = hookup_pole_sites(centre, 3, all_blocked, name)
        if existing is not None:
            sites = sorted(sites, key=lambda p: (math.dist(p, existing[0]), p))
        for position in sites:
            if _placeable(client, [_ghost(name, position)]):
                return {'kind': 'new', 'name': name, 'position': list(position)}
    return None


def _surviving_ore_power_anchor(client, centre, anchors, route_tiles, reserved):
    occupied = route_tiles | reserved.keys()
    for anchor in anchors:
        pos = tuple(anchor['position'])
        size = int(POLE_SPECS[anchor['name']]['size'])
        if footprint_tile_indices(pos, size).isdisjoint(occupied):
            return anchor
    if hasattr(client, 'command') or _placeable is not _REAL_PLACEABLE:
        return _has_ore_power_hookup(client, centre, occupied)
    return None


def _ore_replacement_plan(client, item, site, entry, reserved, *, surface_budget=None):
    from orchestrator.stage_transport import plan_new_belt_link

    centre, heading, anchors = site
    turn_pos, to_endpoint, arrival, ingress_pos = entry
    cell, output, _ = _cell(item, centre, heading)
    source_pos = _shift(output[:2], heading, 1)
    turn = _ghost('transport-belt', turn_pos, direction=to_endpoint)
    route = []
    if output[:2] == ingress_pos:
        if heading != arrival:
            return None, None
    else:
        if source_pos == turn_pos:
            return None, None
        if surface_budget is not None:
            distance = sum(abs(a - b) for a, b in zip(source_pos, ingress_pos))
            if distance + 1 > surface_budget:
                return None, 'surface route exceeds available belts'
        min_x = min(source_pos[0], ingress_pos[0]) - 22
        max_x = max(source_pos[0], ingress_pos[0]) + 22
        min_y = min(source_pos[1], ingress_pos[1]) - 22
        max_y = max(source_pos[1], ingress_pos[1]) + 22
        nearby_reserved = [
            _ghost('stone-wall', _centre(tile))
            for tile in reserved
            if min_x <= tile[0] <= max_x and min_y <= tile[1] <= max_y
        ]
        try:
            route = plan_new_belt_link(
                client, 'nauvis', source=source_pos, source_heading=heading,
                destination=ingress_pos, heading=arrival, owner=f'science_source_{item}_repair',
                reserved_plan=_plan([*cell, turn, *nearby_reserved]),
                # Six optional sites share at most one normal search worth of expansions.
                max_search_nodes=12000 if surface_budget is None else 2000,
                **({'surface_budget': surface_budget} if surface_budget is not None else {}),
            )
        except StuckError as error:
            return None, str(error)
    actions = [*cell, *route, turn]
    plan = _plan(actions)
    try:
        validate_build_plan(plan)
    except ValueError as error:
        return None, str(error)
    tiles = {tile for action in actions for tile in entity_footprint_tiles(action)}
    if tiles & reserved.keys():
        return None, 'intersects owned feedstock reserve'
    if not _surviving_ore_power_anchor(client, centre, anchors, tiles, reserved):
        return None, 'route obstructs all ore-safe power terminals'
    return {
        'centre': list(centre), 'direction': heading, 'turn': list(turn_pos), 'arrival': arrival,
        'plan': plan, 'sha256': plan_sha256(plan), 'dispatch_started': False,
    }, None


def _funded_ore_replacement(client, item, preferred, site, entry, candidates, reserved):
    """Compare fresh alternatives only. The chosen hash stays fixed through dispatch and retry."""
    from orchestrator import operation_facts
    from orchestrator.construction_coverage import _owner_construction_stock
    from orchestrator.material_reservations import plan_material_bill

    def available(rep):
        owner = f'science_source_{item}_{rep["sha256"][:12]}'
        return _owner_construction_stock(client, 'nauvis', 'player', (), owner)

    bill = plan_material_bill(preferred['plan'])
    if not bill.get('underground-belt'):
        return preferred
    stock = available(preferred)
    if not stock or stock.get('underground-belt', 0) >= bill['underground-belt']:
        return preferred
    # Only the new drill, its output and the final turn are fixed purchases.
    # Never charge the standing outlet or the synthetic walls in reserved_plan.
    actions = preferred['plan']['phases'][0]['actions']
    fixed = plan_material_bill(_plan([*actions[:2], actions[-1]]))
    if any(stock.get(k, 0) < count for k, count in fixed.items()):
        return preferred
    budget = stock.get('transport-belt', 0) - fixed['transport-belt']
    # A closed corridor can isolate the whole patch. Try the original drill,
    # then at most five other surveyed centres, one orientation per centre.
    sites = {site[0]: site}
    for candidate in candidates:
        sites.setdefault(candidate[0], candidate)
        if len(sites) == 6:
            break
    choice = preferred
    for attempts, other in enumerate(sites.values(), 1):
        alt, _ = _ore_replacement_plan(client, item, other, entry, reserved, surface_budget=budget)
        if not alt:
            continue
        # An alternative hash has a different claimant. Recheck every item
        # against ghosts and other owners; normal funded submission is final.
        required = plan_material_bill(alt['plan'])
        free = available(alt)
        if not required.get('underground-belt') and free and all(free.get(k, 0) >= n for k, n in required.items()):
            choice = alt
            break
    operation_facts.record('science_repair_budget', item=item, preferred=bill, attempts=attempts,
                           selected=choice is not preferred, chosen=plan_material_bill(choice['plan']),
                           original_sha256=preferred['sha256'], chosen_sha256=choice['sha256'])
    return choice


def _choose_ore_replacement(client, item, m, reserved):
    entries = _clear_ore_entry_sides(client, m['endpoint'], reserved)
    if not entries:
        return None, 'no clear entry side at existing ore outlet'
    has_grid, candidates = _ore_replacement_candidates(client, item, m['centre'], reserved)
    if not has_grid:
        return None, 'no generating electric network available'
    if not candidates:
        return None, 'no legal pure ore replacement site with ore-safe power'
    reason = 'no unobstructed route to existing ore outlet'
    for site in candidates:
        for entry in entries:
            rep, error = _ore_replacement_plan(client, item, site, entry, reserved)
            if error:
                reason = error
            if rep:
                config = active_session_config()
                if config and config.science_repair_budget:
                    rep = _funded_ore_replacement(client, item, rep, site, entry, candidates, reserved)
                return rep, None
    return None, reason


_RECIPE_CHECK = """local function check_recipe(q)
local r=game.forces.player.recipes[q.recipe]
if not r or not r.enabled then return 'locked' end
local count=0
for _,i in pairs(r.ingredients) do
  if q.inputs[i.name]~=i.type then return 'unexpected input' end
  count=count+1
end
for _ in pairs(q.inputs) do count=count-1 end
local p=r.products
if count==0 and #p==1 and p[1].name==q.product then return 'ready' else return 'unsupported' end
end """


def _recipe_facts(item):
    return {'recipe': CHEMICAL.get(item, item), 'product': item,
            'inputs': {i: 'fluid' if i in FLUIDS else 'item' for i in _inputs(item)}}


def _recipe_ready(client, item):
    if not _inputs(item):
        return
    facts = _recipe_facts(item)
    result = _query(client, 'q', facts,
                    _RECIPE_CHECK + " rcon.print(check_recipe(q))")
    if result != 'ready':
        raise StuckError(f'Dedicated science recipe {facts["recipe"]}: {result}',
                         code='science_source_recipe_unavailable', state='supply_wait')


_OBSERVE = _RECIPE_CHECK + """
local s=game.surfaces.nauvis
local function at(p,name)
  for _,e in pairs(s.find_entities_filtered{position=p,radius=0.05,name=name,force='player'}) do
    local x,y=p.x or p[1],p.y or p[2]
    if e.position.x==x and e.position.y==y and not e.to_be_deconstructed() then return e end
  end
end
local function point(x,y) return x..','..y end
local function pid(p) return point(p.x or p[1],p.y or p[2]) end
local function drops_onto(drill,belt)
  if drill.drop_target then return drill.drop_target==belt end
  --[[A new drill binds drop_target only at its first output. Until then its drop tile names the belt.]]
  local d=drill.drop_position
  return d~=nil and math.floor(d.x)==math.floor(belt.position.x) and math.floor(d.y)==math.floor(belt.position.y)
end
local has_reps=q.ore and q.replacements and #q.replacements>0
local expected_turns={}
if has_reps then
  for _,rep in ipairs(q.replacements) do expected_turns[pid(rep.turn)]=true end
end
local owned,bypos,protected={},{},{}
--[[A parallel smelter bank reads back every lane edge exactly; nil for a single cell.]]
local lanes={}
if q.bank then for _,l in ipairs(q.bank.lanes) do lanes[pid(l.pos)]=l end end
local bank_outlet=q.bank and at(q.bank.outlet,'transport-belt')
local function lane_edge(p)
  local e=at(p,'transport-belt')
  if not e then rcon.print('hardware') end
  return e
end
local machine
for i,a in ipairs(q.cell) do
  local e=at(a.position,a.entity)
  if not e or (a.direction and e.direction~=defines.direction[a.direction])
    or (a.mirroring~=nil and e.mirroring~=a.mirroring) then rcon.print('hardware') return end
  if (not has_reps or i>1) and (e.status==defines.entity_status.no_power or e.status==defines.entity_status.not_plugged_in_electric_network) then
    rcon.print('power '..e.position.x..' '..e.position.y) return
  end
  if e.type=='pipe' and e.status==defines.entity_status.pipeline_overextended then rcon.print('pipeline overextended') return end
  if i==1 then machine=e end
  bypos[pid(e.position)]=e
  owned[e.unit_number]=true
  if e.type~='pipe' then protected[e.unit_number]=true end
  if e.type=='transport-belt' or e.type=='underground-belt' then
    local input=e.belt_neighbours.inputs
    local is_intake=q.intake and pid(a.position)==pid(q.intake)
    local lane=lanes[pid(a.position)]
    if a.underground_type then
      local src=at(q.solid_source,'transport-belt')
      if e.belt_to_ground_type~=a.underground_type then rcon.print('wrong tunnel role') return end
      if a.underground_type=='input' then
        if not src or #input~=1 or input[1]~=src or e.underground_belt_neighbour~=at(q.tunnel_exit,'underground-belt')
          then rcon.print('disconnected smelter tunnel') return end
      end
    elseif is_intake then
      local src=at(q.solid_source,'transport-belt')
      if q.tunnel_exit then src=at(q.tunnel_exit,'underground-belt') end
      if not src or #input~=1 or input[1]~=src then rcon.print('disconnected upstream belt') return end
    elseif has_reps and pid(a.position)==pid(q.raw_belt) then
      for _,inp in pairs(input) do
        if not expected_turns[pid(inp.position)] or inp.to_be_deconstructed() then
          rcon.print('foreign belt feed') return
        end
      end
    elseif lane and lane.input then
      if #input>1 then rcon.print('foreign belt feed') return end
      local want=lane_edge(lane.input)
      if not want then return end
      if #input~=1 or input[1]~=want then rcon.print('disconnected bank lane') return end
    elseif q.owned_return and pid(a.position)==pid(q.owned_return.outlet) then
      --[[Only the recorded extension's own return belt, at its exact tile and heading, may side-load the outlet.]]
      local ret=at(q.owned_return.pos,'transport-belt')
      if #input>1 or (#input==1 and (not ret or input[1]~=ret
          or ret.direction~=defines.direction[q.owned_return.direction])) then
        rcon.print('foreign belt feed') return
      end
    elseif #input>0 then rcon.print('foreign belt feed') return end
    if lane and lane.check_output then
      local outs=e.belt_neighbours.outputs
      if lane.output then
        local want=lane_edge(lane.output)
        if not want then return end
        if #outs~=1 or outs[1]~=want then rcon.print('bank lane leak') return end
      elseif #outs>0 then rcon.print('bank lane leak') return end
    end
    local item=(is_intake or a.underground_type or (lane and lane.feed)) and q.belt_item or q.item
    for lane=1,2 do for _,v in pairs(e.get_transport_line(lane).get_contents()) do
      if v.name~=item then rcon.print('mixed belt') return end
    end end
  end
end
local active_drill=machine
if has_reps then
  for r_idx,rep in ipairs(q.replacements) do
    if r_idx < #q.replacements then
      for _,a in ipairs(rep.actions) do
        local e=at(a.position,a.entity)
        if e then owned[e.unit_number]=true end
      end
    end
  end
  local rep=q.replacements[#q.replacements]
  local rep_entities={}
  for j,a in ipairs(rep.actions) do
    local e=at(a.position,a.entity)
    if not e or (a.direction and e.direction~=defines.direction[a.direction])
      or (a.underground_type and e.belt_to_ground_type~=a.underground_type) then
      rcon.print('hardware') return
    end
    if j==1 then
      if e.status==defines.entity_status.no_power or e.status==defines.entity_status.not_plugged_in_electric_network then
        rcon.print('power '..e.position.x..' '..e.position.y) return
      end
      active_drill=e
    else
      for lane=1,2 do for _,v in pairs(e.get_transport_line(lane).get_contents()) do
        if v.name~=q.item then rcon.print('mixed belt') return end
      end end
    end
    owned[e.unit_number]=true
    protected[e.unit_number]=true
    rep_entities[j]=e
  end
  if not drops_onto(active_drill,rep_entities[2]) then rcon.print('disconnected drill') return end
  if #rep_entities[2].belt_neighbours.inputs>0 then rcon.print('foreign belt feed') return end
  for j=3,#rep_entities do
    local prev,cur=rep_entities[j-1],rep_entities[j]
    if prev.type=='underground-belt' and prev.belt_to_ground_type=='input' then
      if prev.underground_belt_neighbour~=cur then rcon.print('disconnected replacement belt') return end
    else
      local inputs=cur.belt_neighbours.inputs
      if #inputs>1 then rcon.print('foreign belt feed') return end
      if #inputs~=1 or inputs[1]~=prev then rcon.print('disconnected replacement belt') return end
    end
  end
  local raw_belt=bypos[pid(q.raw_belt)]
  local turn_belt=rep_entities[#rep_entities]
  local linked=false
  for _,inp in pairs(raw_belt.belt_neighbours.inputs) do
    if inp==turn_belt then linked=true break end
  end
  if not linked then rcon.print('disconnected replacement belt') return end
end
local crude_extracting=false
for _,a in ipairs(q.transfers) do
  local arm=bypos[pid(a.arm)]
  local pick=at(a.pick[2],a.pick[1])
  local drop=at(a.drop[2],a.drop[1])
  if not pick or not drop or not arm or arm.pickup_target~=pick or arm.drop_target~=drop then
    rcon.print('disconnected inserter') return
  end
end
for _,area in ipairs(q.areas or {q.area}) do
  for _,e in pairs(s.find_entities_filtered{area=area,type={'inserter','mining-drill','assembling-machine','loader','loader-1x1'}}) do
    local target=e.drop_target
    if (e.type=='loader' or e.type=='loader-1x1') and e.loader_type=='input' then target=e.loader_container end
    if not owned[e.unit_number] and target and protected[target.unit_number] then
      rcon.print('foreign item feed') return
    end
    if q.bank and not owned[e.unit_number] then
      --[[Only the recorded endpoint may be drawn from (consumer taps); nothing else leaves the bank.]]
      local source
      if e.type=='inserter' then source=e.pickup_target
      elseif (e.type=='loader' or e.type=='loader-1x1') and e.loader_type=='output' then source=e.loader_container end
      if source and protected[source.unit_number] and source~=bank_outlet then
        rcon.print('foreign item leak') return
      end
    end
  end
end
if q.ore then
  if not active_drill.mining_area then rcon.print('no mining area') return end
  local rs=s.find_entities_filtered{type='resource',area=active_drill.mining_area}
  local found=false
  for _,r in pairs(rs) do
    if r.name~=q.item then rcon.print('mixed mining area') return end
    if r.amount>0 then found=true end
  end
  if not found then rcon.print('depleted ore') return end
  if not has_reps and not drops_onto(machine,bypos[pid(q.raw_belt)]) then rcon.print('disconnected drill') return end
elseif q.item=='water' then
  if machine.get_fluid_source_fluid()~='water' then rcon.print('no water') return end
elseif q.item=='crude-oil' then
  local oil=s.find_entities_filtered{type='resource',name='crude-oil',position=machine.position}[1]
  if not oil then
    rcon.print('no crude oil') return
  end
  --[[A working pumpjack outputs in pulses that consumers drain between cycles. An empty pipe is still
  extraction only when the engine shows this pump mining its own, already tapped deposit mid-cycle.]]
  local target=machine.type=='mining-drill' and machine.mining_target
  crude_extracting=machine.status==defines.entity_status.working and target and target.valid
    and target.type=='resource' and target==oil and oil.initial_amount~=nil
    and oil.amount>0 and oil.amount<oil.initial_amount and machine.mining_progress>0
else
  if check_recipe(q.recipe_facts)~='ready' then rcon.print('unsupported recipe') return end
  local recipe=machine.get_recipe()
  if not recipe and machine.type=='furnace' and machine.previous_recipe then recipe=machine.previous_recipe.name end
  if not recipe or recipe.name~=q.recipe or machine.products_finished<1 then rcon.print('await craft') return end
end
if q.bank then
  for _,p in ipairs(q.bank.machines) do
    local f=at(p,'electric-furnace')
    if not f then rcon.print('hardware') return end
    local recipe=f.get_recipe()
    if not recipe and f.previous_recipe then recipe=f.previous_recipe.name end
    if not recipe or recipe.name~=q.recipe or f.products_finished<1 then rcon.print('await craft') return end
    for _,v in pairs(f.get_inventory(defines.inventory.crafter_input).get_contents()) do
      if v.name~=q.belt_item then rcon.print('contaminated furnace') return end
    end
    for _,v in pairs(f.get_output_inventory().get_contents()) do
      if v.name~=q.item then rcon.print('contaminated furnace') return end
    end
  end
end
for fluid,p in pairs(q.ports) do
  local port=at(p,'pipe')
  local current=port.get_fluid_segment_fluid(1)
  local segment=port.get_fluid_segment_id(1)
  local filter=port.get_fluid_segment_filter(1)
  if (current and current.name~=fluid) or (filter and filter.name~=fluid) or segment==0 then
    rcon.print('mixed or disconnected pipe') return
  end
  if not current and (q.item=='water' or (q.item=='crude-oil' and not crude_extracting)) then
    rcon.print('await extraction') return
  end
  local attached=false
  for _,n in pairs(port.get_fluid_box_neighbours(1) or {}) do if n.entity==machine then attached=true end end
  if not attached then rcon.print('disconnected machine fluid port') return end
  if q.inputs[fluid] then
    local source=at(q.inputs[fluid],'pipe')
    if not source or source.get_fluid_segment_id(1)~=segment then rcon.print('disconnected upstream pipe') return end
  end
  if q.output_fluid==fluid then
    local seen={[port.unit_number]=true}
    local todo={port}
    for i=1,4096 do
      local pipe=todo[i]
      if not pipe then break end
      for _,n in pairs(pipe.get_fluid_box_neighbours(1) or {}) do
        local e=n.entity
        --[[Factorio also reports planned ghost connections in this neighbour list.]]
        if e.valid and e.type~='entity-ghost' and e~=machine and not seen[e.unit_number] then
          if e.force~=machine.force or e.surface~=s then rcon.print('foreign fluid network') return end
          if e.type=='pipe' or e.type=='pipe-to-ground' then
            seen[e.unit_number]=true todo[#todo+1]=e
          else
            local input=false
            for _,c in pairs(e.get_fluid_box_pipe_connections(n.index) or {}) do
              if c.target==pipe and c.flow_direction=='input' then input=true end
            end
            if not input then rcon.print('foreign fluid supplier') return end
          end
        end
      end
    end
    if #todo>4096 then rcon.print('fluid network exceeds survey') return end
  end
end
rcon.print('verified')
"""


def _states(client, actions):
    # A long pair of water/gas pipelines can exceed a single RCON response packet.
    observed = {}
    for first in range(0, len(actions), 128):
        batch = [(a['entity'], _position(a)) for a in actions[first:first + 128]]
        observed.update(live_base.construction_entity_states(client, 'nauvis', 'player', batch))
    return observed


def installed_feedstock_counts(session, high_water):
    """Observe installed positions for incomplete immutable plans in this episode."""
    client, bridge = getattr(session, 'client', None), getattr(session, 'bridge', None)
    if client is None or getattr(bridge, 'script_output', None) is None:
        return {}
    try:
        episode, path = _identity(bridge, 'nauvis', 'player')
        sources = _load(path, episode)['sources']
    except (OSError, ValueError, TypeError):
        return {}
    plans = []
    for source, record in sources.items():
        if record.get('dispatch_started') is not False:
            plans.append((('science_feedstock', source, record['sha256']),
                          [*record['manifest']['plan']['phases'][0]['actions'],
                           *record.get('power_preflight', {}).get('poles', ())]))
        for rep in record.get('replacements', ()):
            if rep.get('dispatch_started') is not False:
                plans.append((('science_feedstock', source, rep['sha256']),
                              rep['plan']['phases'][0]['actions']))
        extension = record.get('extension')
        if extension and extension.get('dispatch_started') is True:
            plans.append((('science_feedstock', source, extension['sha256']),
                          extension['manifest']['plan']['phases'][0]['actions']))
    counts = {}
    for key, actions in plans:
        if high_water.get(key, -1) >= len(actions):
            continue
        try:
            states = _states(client, actions)
        except Exception:  # An unavailable survey cannot establish progress.
            continue
        targets = {(a['entity'], _position(a)) for a in actions}
        if set(states) == targets and set(states.values()) <= {'installed', 'pending', 'unplaced'}:
            counts[key] = sum(state == 'installed' for state in states.values())
    return counts


def _bank_readback(m):
    """(cell actions, cell centres, Lua facts) for a recorded parallel smelter bank, or a refusal.

    Returns None for a record without a bank of two or more cells, so it reads back as the legacy
    cell. A bank is only a processed plate behind a straight inlet (adjacent or a straight tunnel)
    with its outlet on the cell heading.
    """
    from orchestrator.science_smelter_bank import validate_metadata
    if 'bank' not in m:
        return None
    item, direction, centre, endpoint = m['item'], m['direction'], tuple(m['centre']), m['endpoint']
    try:
        bank = validate_metadata(m['bank'], direction, endpoint[2] if len(endpoint) == 3 else None)
    except (ValueError, TypeError, KeyError):
        return 'invalid smelter bank'
    if bank['count'] < 2:
        return None
    if (SMELTING.get(item) not in SMELTING or 'inlet_flow' in m
            or len(endpoint) != 3 or endpoint[2] != direction):
        return 'invalid smelter bank'
    try:
        # The rebuilt cell ends with any straight tunnel pair, so the native tunnel checks run unchanged.
        cell, output, _ = _layout(item, centre, direction, outlet_direction=direction,
                                  inlet_span=m.get('inlet_span'), bank=bank)
    except (ValueError, TypeError):
        return 'invalid smelter bank'
    if list(output) != list(endpoint) or m['plan']['phases'][0]['actions'][:len(cell)] != cell:
        return 'invalid smelter bank'
    side, span = bank['side'], bank['pitch'] * (bank['count'] - 1)
    centres = [_shift(centre, side, bank['pitch'] * k) for k in range(bank['count'])]
    feed = [_shift(_shift(centre, direction, -3), side, k) for k in range(span + 1)]
    out = [_shift(_shift(centre, direction, 3), side, k) for k in range(span + 1)]
    # Every lane edge is exact: one owned input (or none at a lane head) and one owned output (or none
    # at the feed lane end). The intake keeps its upstream check; the endpoint keeps its consumer apron.
    lanes = []
    for k, p in enumerate(feed):
        lanes.append({'pos': p, 'feed': True, 'check_output': True,
                      **({'input': feed[k - 1]} if k else {}), **({'output': feed[k + 1]} if k < span else {})})
    for k, p in enumerate(out):
        lanes.append({'pos': p, 'feed': False, 'check_output': k > 0,
                      **({'input': out[k + 1]} if k < span else {}), **({'output': out[k - 1]} if k else {})})
    return cell, centres, {'lanes': lanes, 'machines': centres, 'outlet': out[0]}


def _observe(client, m, parents, *, replacements=(), construction_states=None, owned_return=None):
    item, direction, centre = m['item'], m['direction'], m['centre']
    endpoint = m['endpoint']
    bank = _bank_readback(m)
    if isinstance(bank, str):
        return bank
    if bank:
        cell, centres, bank_facts = bank
    else:
        cell, _, _ = _cell(item, centre, direction, outlet_direction=endpoint[2] if len(endpoint) == 3 else None,
                           inlet_span=m.get('inlet_span'), inlet_flow=m.get('inlet_flow'))
        centres, bank_facts = [centre], None
    # Long routes use the engine's native segment identity for continuity. Every selected
    # individual pipe is also installed before this source may be handed on.
    count = len(cell)
    route = m['plan']['phases'][0]['actions'][count:]
    if route:
        states = _states(client, route) if construction_states is None else construction_states
        if any(states.get((a['entity'], _position(a))) != 'installed' for a in route):
            return 'incomplete pipe route'
    solid = next((i for i in _inputs(item) if i not in FLUIDS), None)
    offsets = []
    if item not in FLUIDS and item not in ORES:
        offsets = [(2, cell[0]['entity'], 0, 'transport-belt', 3)]
        if solid:
            offsets.append((-2, 'transport-belt', -3, cell[0]['entity'], 0))
    def pos(d):
        return _shift(centre, direction, d)
    # A bank pairs every cell's inserters exactly like the single cell; `centres` is just [centre] otherwise.
    transfers = [{'arm': _shift(c, direction, arm), 'pick': [p_name, _shift(c, direction, p)],
                  'drop': [d_name, _shift(c, direction, d)]}
                 for c in centres for arm, p_name, p, d_name, d in offsets]
    area = _bounds([_position(a) for a in cell], 5)
    areas = [area]
    reps_payload = [
        {'centre': r['centre'], 'turn': r['turn'], 'actions': r['plan']['phases'][0]['actions']}
        for r in replacements
    ]
    if reps_payload:
        areas.append(_bounds([_position(a) for a in reps_payload[-1]['actions']], 3))
    q = {'cell': cell, 'item': item, 'ports': m['ports'], 'ore': item in ORES,
         'recipe': CHEMICAL.get(item, item),
         'recipe_facts': _recipe_facts(item),
         'raw_belt': pos(2), 'belt_item': solid or item,
         'solid_source': parents[solid]['endpoint'][:2] if solid else None,
         'intake': pos(-3) if solid else None,
         'tunnel_exit': _shift(pos(-3), m.get('inlet_flow') or direction, -1) if m.get('inlet_span') else None,
         'output_fluid': item if item in FLUIDS else None,
         'transfers': transfers, 'inputs': {i: p['endpoint'] for i, p in parents.items()},
         'area': area, 'areas': areas,
         **({'replacements': reps_payload} if reps_payload else {}),
         **({'owned_return': owned_return} if owned_return else {}),
         **({'bank': bank_facts} if bank_facts else {})}
    return _query(client, 'q', q, _OBSERVE)


_OBSERVE_BRANCH = """
local s=game.surfaces.nauvis
local function at(p,name)
  for _,e in pairs(s.find_entities_filtered{position=p,radius=0.05,name=name,force='player'}) do
    if e.position.x==p[1] and e.position.y==p[2] and not e.to_be_deconstructed() then return e end
  end
end
local source=at(q.source,'transport-belt')
local arm=at(q.arm,'inserter')
local belt=at(q.belt,'transport-belt')
if not source or not arm or not belt or arm.direction~=defines.direction[q.arm_direction]
  or belt.direction~=defines.direction[q.direction] then rcon.print('hardware') return end
if arm.status==defines.entity_status.no_power or arm.status==defines.entity_status.not_plugged_in_electric_network then
  rcon.print('power '..arm.position.x..' '..arm.position.y) return
end
local pickup=arm.pickup_target==source
local drop=arm.drop_target==belt
if not pickup and not drop then rcon.print('disconnected inserter') return end
if not pickup then rcon.print('disconnected inserter pickup') return end
if not drop then rcon.print('disconnected inserter drop') return end
if #belt.belt_neighbours.inputs>0 then rcon.print('foreign belt feed') return end
for lane=1,2 do for _,v in pairs(belt.get_transport_line(lane).get_contents()) do
  if v.name~=q.item then rcon.print('mixed belt') return end
end end
for _,e in pairs(s.find_entities_filtered{area=q.area,type={'inserter','mining-drill','loader','loader-1x1'}}) do
  local target=e.drop_target
  if (e.type=='loader' or e.type=='loader-1x1') and e.loader_type=='input' then target=e.loader_container end
  if e~=arm and target==belt then rcon.print('foreign item feed') return end
end
rcon.print('verified')
"""


def _observe_branch(client, m):
    """Read back the tap, its own belt and power. The parent outlet is verified by its own walk."""
    arm, belt = m['plan']['phases'][0]['actions']
    return _query(client, 'q', {
        'item': m['item'], 'source': m['source'][:2], 'arm': list(_position(arm)),
        'arm_direction': arm['direction'], 'belt': list(_position(belt)), 'direction': belt['direction'],
        'area': _bounds([_position(belt)], 3),
    }, _OBSERVE_BRANCH)


def _branch_candidates(data, item, key):
    """Owned outlets of the same item, oldest first. Ore roots keep one side for depletion repair."""
    taken = {}
    for source_key, record in data['sources'].items():
        m = record['manifest']
        if _is_branch(m):
            taken.setdefault(m['branch_of'], set()).add(m['direction'])
    for source_key, record in data['sources'].items():
        m = record['manifest']
        if (source_key == key or m['item'] != item or record.get('dispatch_started') is False
                or m.get('foundation') is True):
            continue
        sides = [d for d in _perpendicular(m['endpoint'][2]) if d not in taken.get(source_key, ())]
        if item in ORES and not _is_branch(m) and len(sides) < 2:
            continue
        for side in sides:
            yield source_key, m, side


def _branch_has_smelter_site(client, bridge, branch, reserved, smelting):
    # The smelter owns the continuation of the new tap. Its inlet can use
    # the tap apron, while the inserter and outlet belt remain occupied.
    blocked = reserved | {
        tile: action['entity'] for action in branch['plan']['phases'][0]['actions']
        for tile in entity_footprint_tiles(action)
    }
    for centre, heading in _solid_cell_candidates(branch['endpoint']):
        footprint = _site_placements(_manifest(smelting, '', centre, heading, []))
        if (all(entity_footprint_tiles(action).isdisjoint(blocked) for action in footprint)
                and _fresh_source_site(client, bridge, footprint)
                and _has_source_power_site(client, footprint, blocked)):
            return True
    return False


def _plan_branch(client, bridge, data, key, item, consumer, smelting=None):
    """Return a fresh branch draft at a legal, unreserved tap site, or None for a fresh source."""
    reserved = _reserved_tiles(data, bridge=bridge)
    for parent_key, parent, side in _branch_candidates(data, item, key):
        if _walk(client, bridge, data, parent_key, None, None, build=False, path=None, checked={}) is None:
            continue
        m = _branch_manifest(item, consumer, parent_key, parent['endpoint'], side)
        placements = _site_placements(m)
        if any(entity_footprint_tiles(a) & reserved.keys() for a in placements):
            continue
        try:
            validate_build_plan(m['plan'])
        except ValueError:
            continue
        # Empty side neighbours mean no existing belt can side-load the new outlet.
        belt = m['endpoint'][:2]
        guard = [_ghost('transport-belt', _shift(belt, d, 1), direction=side) for d in _perpendicular(side)]
        if not _fresh_source_site(client, bridge, placements) or not _placeable(client, guard):
            continue
        if smelting and not _branch_has_smelter_site(client, bridge, m, reserved, smelting):
            continue
        return {'sha256': plan_sha256(m), 'manifest': m, 'dispatch_started': False}
    return None


def _walk_branch(client, bridge, data, key, record, near, emit, *, build, path, checked, shared, failure,
                 demand_rate=None):
    m = record['manifest']
    item, consumer = m['item'], m['consumer']
    parent = _walk(client, bridge, data, m['branch_of'], near, emit, build=build, path=path,
                   checked=checked, shared=shared, failure=failure)
    if parent is None or list(parent['endpoint']) != m['source']:
        return _readback_failure(failure, item, consumer, 'branch_source_changed')
    unsubmitted = record.get('dispatch_started') is False
    result = 'hardware' if unsubmitted else _observe_branch(client, m)
    if result != 'verified' and build:
        reserved = set().union(*(entity_footprint_tiles(a) for a in m['plan']['phases'][0]['actions']))
        reserved.update(map(_tile, _outlet_apron(m)))
        reserved.update(_district_reserved_tiles(bridge))
        reserved.update(_power_reservation_tiles(data))
        _submit_plan_step(
            client, bridge, data, path, item, consumer, record, m['plan'], record['sha256'],
            unsubmitted, reserved, emit, placeable_actions=_site_placements(m),
            substation_loads=((_position(m['plan']['phases'][0]['actions'][0]), 1),),
            observe_result=result, label='branch',
        )
        raise StuckError(f'Dedicated {item} branch failed physical readback: {result}',
                         code='science_source_unverified')
    if result != 'verified':
        return _readback_failure(failure, item, consumer, result, outlet=m['endpoint'])
    if build:
        ledger = active_material_ledger()
        owner = f'science_source_{item}_{record["sha256"][:12]}'
        if ledger is not None and ledger.project_is_active(owner):
            ledger.complete(owner)
        config = active_session_config()
        if getattr(config, 'science_smelter_extension', False) is True:
            # Opt-in late growth: both the source and this branch verified on earlier dispatches.
            from orchestrator.science_smelter_extension import advance
            advance(client, bridge, data, path, m['branch_of'], key, demand_rate, emit)
    checked[key] = m
    return m


def _owned_return(record):
    # Readback kwargs: empty unless a dispatched smelter extension returns product into this outlet.
    if record is None or 'extension' not in record:
        return {}
    from orchestrator.science_smelter_extension import owned_return
    fact = owned_return(record)
    return {'owned_return': fact} if fact else {}


def _check_petroleum_tap(client, manifest, parents, actions):
    fluid = 'petroleum-gas'
    tap = _tile(manifest['taps'][fluid])
    taps, segment = _petroleum_segment(client, parents[fluid])
    new_pipes = {_tile(_position(a)) for a in actions if a['entity'] == 'pipe'}
    branch = _connected_pipes(_tile(manifest['ports'][fluid]), new_pipes)
    try:
        if tap not in taps:
            raise ValueError('planned tap is no longer connected to the verified source')
        validate_pipeline_span(list(segment | branch))
    except ValueError as error:
        raise StuckError(f'Petroleum branch waits on its owned tap: {error}', code='science_source_tap_wait',
                         state='supply_wait', classification='intended_difficulty') from error


_PIPE_QUEUE = """
local s,f=game.surfaces.nauvis,game.forces.player
local ghosts=s.find_entities_filtered{type='entity-ghost',ghost_name='pipe',force=f,position=q.pos,radius=0.01}
local function revive(g)
  return s.can_place_entity{name=g.ghost_name,position=g.position,direction=g.direction,force=f,
    build_check_type=defines.build_check_type.ghost_revive}
end
local g=ghosts[1]
if #ghosts~=1 or not g.unit_number or g.position.x~=q.pos[1] or g.position.y~=q.pos[2]
  or not revive(g) then rcon.print('wait') return end
local networks=s.find_logistic_networks_by_construction_area(g.position,f)
if #networks~=1 then rcon.print('wait') return end
local n=networks[1]
if n.available_construction_robots<1 or n.get_item_count('pipe')<1 or #n.construction_robots>256 then
  rcon.print('wait') return
end
local proof
for _,bot in pairs(n.construction_robots) do
  local orders=bot.robot_order_queue
  for i,order in ipairs(orders) do
    if order.target==g then
      local head=orders[1].target
      local cargo=bot.get_inventory(defines.inventory.robot_cargo)
      if proof or i==1 or not head or not head.valid or head.type~='entity-ghost' or head.force~=f
        or head.surface~=s or head.ghost_name=='pipe' or not head.unit_number or revive(head)
        or math.abs(bot.position.x-head.position.x)>0.5 or math.abs(bot.position.y-head.position.y)>0.5
        or not cargo or cargo.get_item_count('pipe')>0 or not orders[1].item_to_place
        or cargo.get_item_count(orders[1].item_to_place.name)==0 then rcon.print('wait') return end
      proof={ghost=g.unit_number,bot=bot.unit_number,head=head.unit_number,blocker=head.ghost_name,
        position=head.position,index=i,free=n.available_construction_robots}
    end
  end
end
if not proof then rcon.print('wait') return end
if not q.confirm then rcon.print(helpers.table_to_json(proof)) return end
if proof.ghost~=q.confirm.ghost or proof.bot~=q.confirm.bot or proof.head~=q.confirm.head
  or proof.index~=q.confirm.index then rcon.print('wait') return end
rcon.print(g.destroy() and 'cleared' or 'wait')
"""


def _requeue_pipe(client, bridge, plan, sha, pending, emit):
    """Release one queued, uncarried pipe behind an unbuildable job, once per owned plan."""
    invocations = getattr(bridge, 'operation_invocations', None)
    if not invocations or not invocations.episode_id or invocations.episode_id != getattr(bridge, 'episode_id', None):
        return None
    if _ghost('pipe', pending) not in plan['phases'][0]['actions']:
        return None
    result = _query(client, 'q', {'pos': pending}, _PIPE_QUEUE)
    if result == 'wait':
        return None
    proof = json.loads(result)
    phase = 'science_pipe_requeue_' + sha
    owned = False
    for entry in invocations.returned_plans(phase_prefixes=('physical_science_feedstock', phase)):
        if not acknowledged_layout(entry['report']):
            continue
        if any(p['name'] == phase for p in entry['plan']['phases']):
            return None
        if entry['plan'] == plan:
            owned = True
    if not owned:
        return None

    def release():
        if _query(client, 'q', {'pos': pending, 'confirm': proof}, _PIPE_QUEUE) != 'cleared':
            raise StuckError('Pipe assignment changed before requeue', code='science_source_construction',
                             state='constructing', classification='intended_difficulty')

    # Fund before cancelling. If dispatch fails, the unchanged manifest still
    # owns the missing tile and the normal unplaced path will resume it.
    repair = _plan([_ghost('pipe', pending)])
    repair['phases'][0]['name'] = phase
    _submit(client, bridge, 'nauvis', repair, phase, emit, require_funded=True,
            max_retries=0, pre_dispatch=release, preserve_poles=True)
    return proof


def _submit_plan_step(client, bridge, data, path, item, consumer, record_entry, plan, sha, unsubmitted,
                      reserved, emit, *, parents=None, taps=False, placeable_actions=None,
                      substation_loads=(), observe_result='hardware', label='source', preflight_poles=(),
                      construction_states=None, ore_power=False):
    actions = plan['phases'][0]['actions']
    states = construction_states
    if states is None:
        states = {} if unsubmitted else _states(client, actions)
    unplaced = actions if unsubmitted else [
        a for a in actions if states[a['entity'], _position(a)] == 'unplaced'
    ]
    if unplaced:
        if taps and parents is not None:
            _check_petroleum_tap(client, record_entry['manifest'], parents, actions)
        from orchestrator.stage_chemical import _ensure_plan_construction_coverage

        def prepare_dispatch():
            _ensure_plan_construction_coverage(client, bridge, 'nauvis', 'player', plan,
                                               emit, reserved_tiles=reserved)
            if unsubmitted:
                check_power = label == 'source' and _chemical_power_enabled(item)
                if placeable_actions is not None and not _fresh_source_site(
                    client, bridge, placeable_actions, power_reserved=reserved if check_power else None,
                ):
                    raise StuckError(f'Dedicated {item} {label} site changed while awaiting construction',
                                     code='science_source_site_wait', state='planned', classification='intended_difficulty')
                # Once dispatch is possible, preserve this identity across uncertain calls and recovery.
                record_entry['dispatch_started'] = True
                _atomic_write(path, data)

        owner = f'science_source_{item}_{sha[:12]}'

        def submit(actions):
            _submit(client, bridge, 'nauvis', _plan(actions), owner,
                    emit, require_funded=True, stage_coverage=prepare_dispatch)

        try:
            submit(unplaced)
        except MaterialShortage as error:
            # Keep the surveyed corridor and smelter reservation. If their
            # combined bill cannot be funded, place the drill first, then
            # advance the exact pole route as stock becomes available.
            if not preflight_poles or error.stage != owner:
                raise
            hardware = [action for action in unplaced if action not in preflight_poles]
            step = hardware or unplaced[:1]
            if step == unplaced:
                raise
            submit(step)
    if unplaced or 'pending' in states.values():
        details = {}
        config = active_session_config()
        if (config and config.pipe_tail_recovery and item in CHEMICAL and label == 'source'
                and not unplaced and record_entry.get('dispatch_started') is True):
            pending = [pos for (name, pos), status in states.items() if name == 'pipe' and status == 'pending']
            details = {'pending_pipes': len(pending), 'pipe_positions': pending[:8]}
            if len(pending) == 1 and list(states.values()).count('pending') == 1:
                proof = _requeue_pipe(client, bridge, plan, sha, pending[0], emit)
                if proof:
                    details['requeued_from'] = proof
        raise StuckError(f'Dedicated {item} {label} awaits installed hardware',
                         code='science_source_construction', state='constructing',
                         classification='intended_difficulty', details=details)
    if observe_result.startswith('power '):
        _, x, y = observe_result.split()
        p = float(x), float(y)
        # ops_science_steel_power_fallback: wire on ore only when the sited cell has no ore-safe hookup.
        on_ore = ore_power and not _has_source_power_site(client, _site_placements(record_entry['manifest']), reserved)
        if on_ore:
            emit(f'  SCIENCE SOURCE ORE POWER (ops_science_steel_power_fallback): {item} {label} at {p} '
                 'has no ore-safe hookup; wiring its terminal pole on ore')
        extend_power(client, bridge, 'nauvis', 'player', p, emit,
                     reserved_tiles=reserved, substation_loads=substation_loads, avoid_resources=not on_ore)
        raise StuckError(f'Dedicated {item} {label} awaits power at {p}',
                         code='science_source_power', state='power_wait', classification='intended_difficulty')


def _capacity_refusal(error, rate):
    """Only the foundation's own pre-mutation shortfall for exactly this request."""
    details = getattr(error, 'details', {})
    return (error.code == 'needs_extend' and details.get('reason') == 'foundation_plate_capacity'
            and details.get('required_rate') == rate)


def _book_bank(client, bridge, item, m, parents, emit):
    """Admit the bank's full draw on its parent's same foundation port before dispatch.

    Returns False only on a confirmed capacity refusal, which happens before the foundation
    record changes. Any other refusal propagates; a moved outlet is a hard stop.
    """
    from orchestrator.foundation_plate_trunks import endpoint

    parent = parents[SMELTING[item]]
    rate = science_smelter_bank.bank_draw(item, m['bank']['count'])
    try:
        outlet = endpoint(client, bridge, 'nauvis', 'player', parent['item'], parent['consumer'], rate=rate, emit=emit)
    except WorkStateSignal as error:
        if not _capacity_refusal(error, rate):
            raise
        return False
    if outlet is None or list(outlet) != list(parent['endpoint']):
        raise StuckError(f'Foundation {parent["item"]} port moved while admitting a {item} smelter bank',
                         code='science_smelter_bank_outlet_changed', state='planned',
                         details={'item': item, 'expected': list(parent['endpoint']),
                                  'observed': None if outlet is None else list(outlet)})
    return True


def _bank_manifest(client, bridge, item, consumer, m, parents, reserved, demand_rate, emit):
    """Widen a newly selected straight processed-plate cell into the largest admitted legal bank.

    The single cell stays the fallback. Each larger shape passes the decoder's rebuild, the
    same reservation, placement and power checks as the cell, then books its full draw.
    """
    solid = SMELTING.get(item)
    parent = parents.get(solid) or {}
    source = parent.get('endpoint') or ()
    if not (science_smelter_bank.enabled(active_session_config()) and solid in SMELTING
            and parent.get('foundation') is True and len(source) == 3 and source[2] == m['direction']
            and not {'inlet_flow', 'taps', 'bank'} & m.keys()
            and len(m['endpoint']) == 3 and m['endpoint'][2] == m['direction']):
        return m
    draw, output = science_smelter_bank.cell_rates(item)
    wanted = science_smelter_bank.demand_count(item, demand_rate, demand_rate * draw / output)
    centre, direction = tuple(m['centre']), m['direction']
    owned_pipes = {p for p, name in reserved.items() if name == 'pipe'}
    for count in range(wanted, 1, -1):
        for pitch in science_smelter_bank.PITCHES:
            for side in _perpendicular(direction):
                try:
                    bank_m = _manifest(item, consumer, centre, direction, [], inlet_span=m.get('inlet_span'),
                                       bank={'count': count, 'pitch': pitch, 'side': side})
                    validate_build_plan(bank_m['plan'])
                    _validate_links(bank_m, parents, [], owned_pipes=owned_pipes)
                except ValueError:
                    continue
                footprint = _site_placements(bank_m)
                if ((_placement_tiles(footprint) | _bank_lane_ends(bank_m)) & reserved.keys()
                        or not _placeable(client, footprint + _clearance_ghosts(bank_m))):
                    continue
                if not (_has_source_power_site(client, footprint, reserved) or (
                        _ore_power_fallback(item) and _has_source_power_site(client, footprint, reserved,
                                                                             allow_ore=True))):
                    continue
                if not _book_bank(client, bridge, item, bank_m, parents, emit):
                    emit(f'  SCIENCE SMELTER BANK: {consumer}/{item} {count} cells refused by foundation capacity')
                    break
                emit(f'  SCIENCE SMELTER BANK: {consumer}/{item} cells={count} pitch={pitch} side={side} '
                     f'draw={science_smelter_bank.bank_draw(item, count):g}/s wanted={wanted}')
                return bank_m
            else:
                continue
            break
    return m


def _source_dispatch_placements(record):
    manifest = record['manifest']
    placements = _site_placements(manifest) + _clearance_ghosts(manifest)
    preflight = record.get('power_preflight')
    if preflight:
        _, smelter = _smelter_reservation(manifest, preflight)
        placements += preflight['poles'] + _site_placements(smelter)
    return placements


def _readback_failure(failure, product, consumer, reason, **details):
    if failure is not None and not failure:
        failure.update(product=product, consumer=consumer, reason=reason, **details)


def _walk(client, bridge, data, key, near, emit, *, build, path, checked, smelting=None, shared=False,
          failure=None, demand_rate=None):
    if key in checked:
        return checked[key]
    item, consumer = json.loads(key)
    record = data['sources'].get(key)
    allocated = record is not None and record['manifest'].get('foundation') is True
    if allocated or (build and demand_rate is not None and item in FOUNDATION_PLATES
                     and (record is None or record.get('dispatch_started') is False)):
        from orchestrator.foundation_plate_trunks import endpoint

        outlet = endpoint(client, bridge, 'nauvis', 'player', item, consumer,
                          rate=demand_rate if build else None, emit=emit)
        if outlet is None or (allocated and list(outlet) != record['manifest']['endpoint']):
            return _readback_failure(failure, item, consumer, 'foundation_outlet_unverified')
        if not allocated:
            m = {'foundation': True, 'item': item, 'consumer': consumer, 'endpoint': list(outlet), 'plan': _plan([])}
            data['sources'][key] = record = {'manifest': m, 'sha256': plan_sha256(m)}
            _atomic_write(path, data)
        checked[key] = record['manifest']
        return checked[key]
    smelter_ore = SMELTING.get(item)
    powered_mine = (_dependency_key(item, consumer, smelter_ore) if smelter_ore in ORES else None)
    if not build and (record is None or record.get('dispatch_started') is False):
        return _readback_failure(failure, item, consumer, 'missing_source' if record is None else 'unsubmitted_source')
    if record is not None and _is_branch(record['manifest']) and record.get('dispatch_started') is False:
        branch = record['manifest']
        site_clear = _fresh_source_site(client, bridge, _site_placements(branch))
        if site_clear and smelting:
            reserved = _reserved_tiles(data, bridge=bridge, exclude_key=key)
            site_clear = _branch_has_smelter_site(client, bridge, branch, reserved, smelting)
        if not site_clear:
            ledger = active_material_ledger()
            if ledger is not None:
                ledger.fail(f'science_source_{item}_{record["sha256"][:12]}')
            del data['sources'][key]
            _atomic_write(path, data)
            record = None
    selected_smelter = data['sources'].get(powered_mine, {}).get('power_preflight')
    if record is None and build and shared and item not in FLUIDS and not selected_smelter:
        record = _plan_branch(client, bridge, data, key, item, consumer, smelting)
        if record is not None:
            data['sources'][key] = record
            _atomic_write(path, data)
    if record is not None and _is_branch(record['manifest']):
        return _walk_branch(client, bridge, data, key, record, near, emit, build=build, path=path,
                            checked=checked, shared=shared, failure=failure, demand_rate=demand_rate)
    parents = {}
    for ingredient in _inputs(item):
        k = _dependency_key(item, consumer, ingredient)
        next_smelter = item if SMELTING.get(item) == ingredient else None
        parent_rate = demand_rate
        if demand_rate is not None and next_smelter:
            from planners.recipe_data import LINE_RECIPES, machine_ingredient_rates

            spec = LINE_RECIPES[item]
            parent_rate = demand_rate * spec['amounts'][0] / spec.get('product_amount', 1)
            config = active_session_config()
            if config and config.science_smelter_draw:
                # _cell builds one furnace. Reserve its actual intake ceiling even when
                # a fast downstream assembler requests several furnaces' worth of output.
                capacity = machine_ingredient_rates(item)[0]
                if build and parent_rate > capacity:
                    emit(f'  SCIENCE SMELTER DRAW: {consumer}/{item} {ingredient} requested={parent_rate:g}/s '
                         f'bounded={capacity:g}/s before trunk admission')
                parent_rate = min(parent_rate, capacity)
        parent = _walk(client, bridge, data, k, near, emit, build=build, path=path, checked=checked,
                       smelting=next_smelter, shared=shared, failure=failure, demand_rate=parent_rate)
        if parent is None:
            return None
        parents[ingredient] = parent
    chemical_power = build and _chemical_power_enabled(item)
    if (record is not None and record.get('dispatch_started') is False
            and ((smelting and not record.get('power_preflight'))
                 or not _fresh_source_site(
                     client, bridge, _source_dispatch_placements(record),
                     power_reserved=_reserved_tiles(data, bridge=bridge, exclude_key=key) if chemical_power else None,
                 ))):
        ledger = active_material_ledger()
        if ledger is not None:
            ledger.fail(f'science_source_{item}_{record["sha256"][:12]}')
        record = None
    if (build and record is not None and record.get('dispatch_started') is False and 'bank' in record['manifest']
            and not _book_bank(client, bridge, item, record['manifest'], parents, emit)):
        # Capacity fell since the draft; reselect so the bank shrinks or stays a single cell.
        ledger = active_material_ledger()
        if ledger is not None:
            ledger.fail(f'science_source_{item}_{record["sha256"][:12]}')
        record = None
    if record is None:
        _recipe_ready(client, item)
        parent_keys = set(parents.keys())
        dep_keys = set(
            _dependency_key(item, consumer, ingredient) for ingredient in parent_keys
        )
        reserved = _reserved_tiles(
            data, bridge=bridge, exclude_key=key, parent_keys=dep_keys,
            include_aprons=smelter_ore in SMELTING or chemical_power,
        )
        for tile, name in _foundation_branch_reservations(bridge, parents).items():
            reserved.setdefault(tile, name)
        config = active_session_config()
        if config and getattr(config, 'steel_outlet_room', False):
            from orchestrator.foundation_plate_trunks import kept_smelter_tiles
            own = {p.get('consumer') for p in parents.values() if p.get('foundation') is True}
            for tile in kept_smelter_tiles(bridge, 'nauvis', 'player', own=own):
                reserved.setdefault(tile, 'steel_outlet')
        if config and (getattr(config, 'compact_science_rows', False)
                       or (getattr(config, 'roboport_area_planning', False) and config.science_packet_forecast)):
            from orchestrator.dedicated_science import owned_science_layout_tiles
            for tile in owned_science_layout_tiles(bridge):
                reserved.setdefault(tile, 'science_row')
        power_preflight = {}
        selected = data['sources'].get(powered_mine, {}).get('power_preflight')
        m = _choose_manifest(client, item, consumer, near, parents, reserved, smelting,
                             power_preflight=power_preflight, selected_smelter=selected,
                             sibling_taps=_open_sibling_taps(data, item, consumer, parents))
        if demand_rate is not None and not power_preflight:
            m = _bank_manifest(client, bridge, item, consumer, m, parents, reserved, demand_rate, emit)
        if 'petroleum-gas' in parents and (config := active_session_config()) and config.science_fluid_trunk:
            count = sum(a['entity'] == 'pipe' for a in m['plan']['phases'][0]['actions'])
            emit(f"  SCIENCE FLUID TRUNK: {item} centre={m['centre']} pipes={count} taps={m.get('taps', {})}")
        record = {'sha256': _source_sha(m, power_preflight), 'manifest': m, 'dispatch_started': False}
        if power_preflight:
            record['power_preflight'] = power_preflight
        data['sources'][key] = record
        _atomic_write(path, data)
    m = record['manifest']
    unsubmitted = record.get('dispatch_started') is False
    preflight = record.get('power_preflight')
    poles = preflight['poles'] if preflight else []
    reps = record.get('replacements') or []
    if build and reps and reps[-1].get('dispatch_started') is False:
        draft_rep = reps[-1]
        rep_actions = draft_rep['plan']['phases'][0]['actions']
        if not _fresh_source_site(client, bridge, rep_actions):
            ledger = active_material_ledger()
            if ledger is not None:
                ledger.fail(f'science_source_{item}_{draft_rep["sha256"][:12]}')
            reps.pop()
            if not reps:
                record.pop('replacements', None)
            _atomic_write(path, data)
    reps = record.get('replacements') or []
    dispatched_reps = [r for r in reps if r.get('dispatch_started') is not False]
    unsubmitted_rep = bool(reps and reps[-1].get('dispatch_started') is False)
    active_rep = reps[-1] if reps else None
    if unsubmitted_rep:
        result = 'hardware'
    elif dispatched_reps:
        result = _observe(client, m, parents, replacements=dispatched_reps)
    else:
        result = 'hardware' if unsubmitted else _observe(client, m, parents, **_owned_return(record))
    construction_states = None
    if build and result == 'incomplete pipe route':
        # Bots can finish the route between observation and reconciliation.
        # Use the same fresh survey to verify it and to decide what still needs work.
        construction_states = _states(client, m['plan']['phases'][0]['actions'])
        result = _observe(client, m, parents, construction_states=construction_states, **_owned_return(record))
    if result == 'verified' and poles and not reps:
        if any(state != 'installed' for state in _states(client, poles).values()):
            result = 'hardware'
    if result != 'verified' and build:
        if result == 'depleted ore' and item in ORES and not unsubmitted:
            active_drill = active_rep['centre'] if active_rep is not None else m['centre']
            reserved = _reserved_tiles(data, bridge=bridge)
            new_rep, reason = _choose_ore_replacement(client, item, m, reserved)
            if new_rep is None:
                raise StuckError(
                    f'Dedicated {item} drill at {tuple(active_drill)} exhausted its mining area',
                    code='science_source_depleted', state='supply_wait',
                    classification='intended_difficulty',
                    details={'item': item, 'consumer': consumer, 'drill': active_drill,
                             'outlet': m['endpoint'], 'manifest_sha256': record['sha256'],
                             **({'reason': reason} if reason else {})},
                )
            record.setdefault('replacements', []).append(new_rep)
            _atomic_write(path, data)
            active_rep = new_rep
            unsubmitted_rep = True
            result = 'hardware'
        if active_rep is not None:
            rep_plan = active_rep['plan']
            rep_actions = rep_plan['phases'][0]['actions']
            rep_reserved = _reserved_tiles(data, bridge=bridge)
            rep_reserved.update({tile: a['entity'] for a in rep_actions for tile in entity_footprint_tiles(a)})
            for p in _outlet_apron(m):
                rep_reserved.setdefault(_tile(p), 'outlet_apron')
            _submit_plan_step(
                client, bridge, data, path, item, consumer, active_rep, rep_plan, active_rep['sha256'],
                unsubmitted_rep, set(rep_reserved), emit, placeable_actions=rep_actions,
                substation_loads=((tuple(active_rep['centre']), 3),),
                observe_result=result, label='replacement',
            )
            raise StuckError(f'Dedicated {item} replacement failed physical readback: {result}',
                             code='science_source_unverified')
        plan = _plan([*m['plan']['phases'][0]['actions'], *poles]) if poles else m['plan']
        actions = plan['phases'][0]['actions']
        reserved = _placement_tiles(actions)
        if preflight:
            _, smelter = _smelter_reservation(m, preflight)
            reserved.update(_placement_tiles(_site_placements(smelter)))
        reserved.update(map(_tile, _outlet_apron(m)))
        reserved.update(_bank_lane_ends(m))
        if chemical_power:
            reserved.update(_reserved_tiles(data, bridge=bridge, exclude_key=key))
        else:
            reserved.update(_district_reserved_tiles(bridge))
            reserved.update(_power_reservation_tiles(data, exclude_key=key))
        _submit_plan_step(
            client, bridge, data, path, item, consumer, record, plan, record['sha256'],
            unsubmitted, reserved, emit, parents=parents, taps=bool(m.get('taps')),
            placeable_actions=_source_dispatch_placements(record),
            substation_loads=_source_substation_loads(item, m, actions),
            observe_result=result, label='source', preflight_poles=poles,
            construction_states=construction_states, ore_power=_ore_power_fallback(item),
        )
        # Every built target was checked above. A mismatched recipe, source or direction
        # stays unverified and cannot authorize new siting or logistics fallback.
        if result in {'await craft', 'await extraction'}:
            raise StuckError(f'Dedicated {item} source awaits physical production: {result}',
                             code='science_source_first_output', state='producing',
                             classification='intended_difficulty')
        if result == 'depleted ore':
            raise StuckError(f'Dedicated {item} drill at {tuple(m["centre"])} exhausted its mining area',
                             code='science_source_depleted', state='supply_wait',
                             classification='intended_difficulty',
                             details={'item': item, 'consumer': consumer, 'drill': m['centre'],
                                      'outlet': m['endpoint'], 'manifest_sha256': record['sha256']})
        raise StuckError(f'Dedicated {item} source failed physical readback: {result}',
                         code='science_source_unverified')
    if result != 'verified':
        return _readback_failure(failure, item, consumer, result, outlet=m['endpoint'])
    if build:
        ledger = active_material_ledger()
        if ledger is not None:
            for sha in [record['sha256'], *([active_rep['sha256']] if active_rep is not None else [])]:
                owner = f'science_source_{item}_{sha[:12]}'
                if ledger.project_is_active(owner):
                    ledger.complete(owner)
    checked[key] = m
    return m


def verified_ore_drill_positions(client, bridge, surface, force, ore):
    """Identify the dedicated drills that must stay outside the shared mine census."""
    episode, path = _identity(bridge, surface, force)
    data = _load(path, episode)
    checked = {}
    positions = set()
    for key, entry in data['sources'].items():
        if entry['manifest']['item'] != ore or _is_branch(entry['manifest']):
            continue
        if _walk(client, bridge, data, key, None, None, build=False, path=path, checked=checked):
            positions.add((float(entry['manifest']['centre'][0]), float(entry['manifest']['centre'][1])))
            for rep in entry.get('replacements', ()):
                if rep.get('dispatch_started') is not False:
                    positions.add((float(rep['centre'][0]), float(rep['centre'][1])))
    return tuple(sorted(positions))


def owned_outlet_apron_tiles(bridge, surface, force):
    """Return the continuation tiles reserved by the episode's dedicated sources."""
    if ((surface, force) != ('nauvis', 'player')
            or getattr(bridge, 'episode_id', None) is None
            or getattr(bridge, 'script_output', None) is None):
        return set()
    episode, path = _identity(bridge, surface, force)
    sources = _load(path, episode)['sources'].values()
    return {
        _tile(point) for record in sources
        for point in _outlet_apron(record['manifest'])
    }.union(*(_bank_lane_ends(record['manifest']) for record in sources))


def owned_ore_drill_positions(bridge, surface, force, ore) -> tuple[Point, ...]:
    """Return (x, y) tuples for all dispatched initial + replacement drills owned for ``ore``."""
    episode, path = _identity(bridge, surface, force)
    data = _load(path, episode)
    positions = set()
    for entry in data['sources'].values():
        if (entry['manifest']['item'] != ore or entry.get('dispatch_started') is False
                or _is_branch(entry['manifest'])):
            continue
        positions.add((float(entry['manifest']['centre'][0]), float(entry['manifest']['centre'][1])))
        for rep in entry.get('replacements', ()):
            if rep.get('dispatch_started') is not False:
                positions.add((float(rep['centre'][0]), float(rep['centre'][1])))
    return tuple(sorted(positions))


def owned_chemical_machine_positions(bridge, surface, force, recipe) -> tuple[Point, ...]:
    """Return (x, y) tuples for all dispatched science-feedstock chemical plants crafting ``recipe``."""
    episode, path = _identity(bridge, surface, force)
    data = _load(path, episode)
    positions: set[Point] = set()
    for entry in data['sources'].values():
        if entry.get('dispatch_started') is False:
            continue
        manifests = [
            entry['manifest'],
            *(rep for rep in entry.get('replacements', ()) if rep.get('dispatch_started') is not False),
        ]
        for manifest in manifests:
            plan = manifest.get('plan') or {}
            for phase in plan.get('phases') or ():
                for action in phase.get('actions') or ():
                    if (
                        action.get('entity') == 'chemical-plant'
                        and action.get('recipe') == recipe
                        and isinstance(action.get('position'), dict)
                        and 'x' in action['position']
                        and 'y' in action['position']
                    ):
                        pos = action['position']
                        positions.add((float(pos['x']), float(pos['y'])))
    return tuple(sorted(positions))


def ensure_science_feedstock(client, bridge, surface, force, item, reference_point, emit=print, *, source_key=None,
                             shared=False, demand_rate=None) -> Endpoint:
    """Advance funded construction and hand out only a recursively verified physical source.

    ``shared`` lets a new solid key tap an owned outlet of the same item before siting a fresh chain.
    """
    episode, path = _identity(bridge, surface, force)
    key = _key(item, '' if source_key is None else source_key)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = _load(path, episode)
        m = _walk(client, bridge, data, key, reference_point, emit, build=True, path=path, checked={},
                  shared=shared, demand_rate=demand_rate)
    if m is None:
        raise StuckError(f'Dedicated {item} has no verified source', code='science_source_unverified',
                         state='supply_wait', details={'item': item})
    return tuple(m['endpoint'])


def science_feedstock_endpoint(client, bridge, surface, force, item, *, source_key=None, failure=None,
                               _survey=None) -> Endpoint | None:
    """Return a certified outlet. Only one simultaneous lab survey shares verified dependencies."""
    episode, path = _identity(bridge, surface, force)
    if _survey is None:
        _survey = {}
    if path not in _survey:
        _survey[path] = _load(path, episode), {}
    data, checked = _survey[path]
    key = _key(item, '' if source_key is None else source_key)
    m = _walk(client, bridge, data, key, None, None, build=False, path=path, checked=checked, failure=failure)
    return tuple(m['endpoint']) if m else None
