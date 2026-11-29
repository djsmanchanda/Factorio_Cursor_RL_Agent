# Path: orchestrator/science_feedstocks.py | Purpose: Build and reobserve physical MP4 science feedstocks.
"""Dedicated, episode-owned mining, smelting, and basic oil production on Nauvis."""
from __future__ import annotations

import fcntl
import json
import math
from pathlib import Path

from core.fluid_systems import MAX_PIPELINE_SPAN, validate_pipeline_span
from orchestrator import chemical_survey, live_base
from orchestrator.construction_coverage import StuckError, _submit, extend_power, hookup_pole_sites
from orchestrator.mission_state import _atomic_write
from orchestrator.material_reservations import active_material_ledger
from orchestrator.operation_invocations import _strict_json, plan_sha256
from planners.belt_bridge import opposite
from planners.fluid_layouts import FLUID_RECIPES, VERIFIED_PIPE_TILES
from planners.fluid_routing import ROUTE_SEARCH_MARGIN, plan_shortest_fluid_chain_link
from planners.infrastructure import POLE_SPECS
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
    apron = [_ghost('transport-belt', p, direction=manifest['direction']) for p in _outlet_apron(manifest)]
    return manifest['plan']['phases'][0]['actions'] + apron


def _plan(actions):
    return {'surface': 'nauvis', 'force': 'player',
            'phases': [{'name': 'physical_science_feedstock', 'actions': actions}]}


def _cell(item, centre, direction):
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
            output = (*_shift(centre, direction, 3), direction)
            actions.extend([
                _ghost('inserter', _shift(centre, direction, 2), direction=opposite(direction)),
                _ghost('transport-belt', output, direction=direction),
            ])
    return actions, output, ports


def _identity(bridge, surface, force):
    from orchestrator.checkpoint_restart_state import validate_episode_id
    if (surface, force) != ('nauvis', 'player'):
        raise ValueError('Science feedstocks require the dedicated Nauvis/player episode')
    episode = validate_episode_id(getattr(bridge, 'episode_id', None))
    path = Path(bridge.script_output) / 'science-feedstocks' / episode / 'nauvis-player.json'
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('Symlink in science feedstock record path')
    return episode, path


def _manifest(item, consumer, centre, direction, pipes, taps=None):
    layout, output, ports = _cell(item, centre, direction)
    return {'item': item, 'consumer': consumer, 'centre': list(centre), 'direction': direction,
            'endpoint': list(output), 'ports': {i: list(p) for i, p in ports.items()},
            'dependencies': {i: _dependency_key(item, consumer, i) for i in _inputs(item)},
            **({'taps': taps} if taps else {}),
            'plan': _plan(layout + pipes)}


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
    try:
        for key, record in data['sources'].items():
            m = record['manifest']
            if (set(record) - {'manifest', 'sha256', 'dispatch_started'}
                    or type(record.get('dispatch_started', True)) is not bool
                    or record['sha256'] != plan_sha256(m)):
                raise ValueError('Changed science feedstock manifest')
            item, consumer, point, direction = m['item'], m['consumer'], m['centre'], m['direction']
            if (key != _key(item, consumer) or (item in FLUIDS and consumer) or direction not in _VECTORS or len(point) != 2
                    or any(type(n) not in (float, int) or not math.isfinite(n)
                           or n != math.floor(n) + 0.5 for n in point)):
                raise ValueError('Invalid science feedstock cell identity')
            cells, _, _ = _cell(item, point, direction)
            actions = m['plan']['phases'][0]['actions']
            pipes = actions[len(cells):]
            if any(a != _ghost('pipe', _position(a)) for a in pipes):
                raise ValueError('Unexpected science feedstock route hardware')
            tiles = set().union(*(entity_footprint_tiles(a) for a in actions))
            if occupied & tiles:
                raise ValueError('Overlapping science feedstock reservations')
            occupied.update(tiles)
            if m != _manifest(item, consumer, point, direction, pipes, m.get('taps')):
                raise ValueError('Unexpected science feedstock cell hardware')
            own_pipes = {_tile(_position(a)) for a in actions if a['entity'] == 'pipe'}
            pipe_tiles.update(own_pipes)
            layouts.append((m, pipes, own_pipes))
        for m, pipes, own_pipes in layouts:
            parents = {i: data['sources'][k]['manifest'] for i, k in m['dependencies'].items()}
            other_pipes = pipe_tiles - own_pipes if m.get('taps') else frozenset()
            _validate_links(m, parents, pipes, legacy_point_extent=True, owned_pipes=other_pipes)
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError('Malformed science feedstock certificate') from exc
    return data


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
            if (m['direction'] == opposite(source[2]) or
                    _shift(source, source[2], 1) != _shift(m['centre'], m['direction'], -3)):
                raise ValueError('Disconnected solid feedstock input')
    route = {_tile(_position(a)) for a in pipes}
    cells, _, _ = _cell(item, m['centre'], m['direction'])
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
for _,a in ipairs(placements) do
  if not can_place_fresh(s,a.entity,a.position,a.direction) then
    rcon.print('blocked') return
  end
end
rcon.print('clear')
"""
    return _query(client, 'placements', actions, lua) == 'clear'


def _query(client, name, value, lua):
    payload = json.dumps(value, separators=(',', ':'), allow_nan=False)
    return live_base.run_silent_command(
        client, 'local ' + name + '=helpers.json_to_table(' + live_base.lua_string(payload) + ');' + ' '.join(lua.splitlines())).strip()


def _solid_raw_site(client, item, near, reserved, smelting=None):
    # Try all cardinal drill orientations on the nearest pure resource sites.
    offsets = {d: _site_placements(_manifest(item, '', (0.5, 0.5), d, [])) for d in _VECTORS}
    blocked = {f'{x},{y}': True for x, y in reserved if abs(x-near[0]) < 406 and abs(y-near[1]) < 406}
    previews = _smelting_previews(item, smelting) if smelting else None
    raw = _query(client, 'q', {'item': item, 'near': near, 'layouts': offsets,
                              'blocked': blocked, 'smelters': previews}, _FRESH_PLACEMENT + """
local s=game.surfaces.nauvis
local rs=s.find_entities_filtered{type='resource',name=q.item,position=q.near,radius=400}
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
local function anchor(p, positions, name, size)
  for _,offset in ipairs(positions) do
    local point={p.x+offset[1]-0.5,p.y+offset[2]-0.5}
    local x,y=math.floor(point[1]),math.floor(point[2])
    local lowx,lowy=x-size+1,y-size+1
    local ok=true
    for a=lowx,x do for b=lowy,y do if q.blocked[a..','..b] then ok=false end end end
    if ok and s.count_entities_filtered{type='resource',area={{lowx,lowy},{x+1,y+1}}}==0
      and can_place_fresh(s,name,point) then return true end
  end
  return false
end
local function supports_smelter(p,d)
  if not q.smelters then return true end
  for _,plan in ipairs(q.smelters[d]) do
    if free(p, plan.layout) then
      if anchor(p,plan.substation,'substation',2) then return true end
      local fed=true
      for _,positions in ipairs(plan.medium) do
        if not anchor(p,positions,'medium-electric-pole',1) then fed=false break end
      end
      if fed then return true end
    end
  end
  return false
end
table.sort(rs,function(a,b) return cost(a)<cost(b) end)
for _,r in ipairs(rs) do
  local p=r.position
  local pure=true
  for _,v in pairs(s.find_entities_filtered{type='resource',area={{p.x-2.49,p.y-2.49},{p.x+2.49,p.y+2.49}}}) do
    if v.name~=q.item then pure=false break end
  end
  if pure then for _,d in ipairs({'east','west','north','south'}) do
    if free(p,q.layouts[d]) and supports_smelter(p,d) then
      rcon.print(helpers.table_to_json({p.x,p.y,d})) return
    end
  end end
end
rcon.print('null')
""")
    result = json.loads(raw)
    if result is None:
        suffix = ' with a powerable smelter' if smelting else ''
        raise StuckError(f'No legal pure {item} mining site{suffix}', code='science_source_site_wait',
                         state='planned', classification='intended_difficulty')
    return tuple(result[:2]), result[2]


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
    taps, segment, _ = chemical_survey.petroleum_pipes(
        client, 'nauvis', 'player', [parent['centre']], [source], low, high,
    )
    return taps, segment


def _pipe_routes(client, m, parents, reserved=None):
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
            obstacles = live_base.occupied_tiles(client, 'nauvis', low, high) | bodies | reserved.keys()
            blocked_ports = _foreign_ports(client, low, high, _centre(start))
            other_ports = {_tile(point) for other, point in m['ports'].items() if other != fluid}
            blocked_ports.update(installed | other_ports)
            blocked_ports.update(_shift(p, d, 1) for p in (owned_pipes | installed | other_ports) - {start}
                                 for d in _VECTORS)
            if b in blocked_ports:
                raise ValueError(f'{fluid} port would connect to another pipeline')
            return plan_shortest_fluid_chain_link(
                start, [b], fluid, hard_tiles=(obstacles | blocked_ports) - {start, b},
                existing_tiles=[start, b], clearance=0, foreign=[{'fluid': fluid, 'tiles': sorted(segment)}],
                prefer_spacing=True, respect_pipeline_span=True)

        try:
            link, segments = route(a, attached)
        except ValueError:
            if fluid != 'petroleum-gas' or len(attached) == 1:
                raise
            live_taps, live_segment = _petroleum_segment(client, parents[fluid])
            candidate_taps = (live_taps & attached) - {a}
            for tap in sorted(candidate_taps, key=lambda p: (math.dist(p, b), p))[:12]:
                try:
                    link, segments = route(tap, attached | live_segment)
                except ValueError:
                    continue
                taps[fluid] = list(_centre(tap))
                break
            else:
                raise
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
    for center, offset in centers:
        x, y = map(math.floor, center)
        anchors = [(x, y), (x - offset, y), (x, y - offset), (x + offset, y), (x, y + offset)]
        areas = live_base.find_clear_areas(client, 'nauvis', anchors, 9, 9, avoid_resources=True)
        for site in areas.values():
            if site and site not in seen:
                seen.add(site)
                yield (site[0] + 4.5, site[1] + 4.5), 'east'


def _smelter_loads(actions):
    return tuple((_position(a), ENTITY_FOOTPRINTS.get(a['entity'], 1)) for a in actions
                 if a['entity'] in {'electric-furnace', 'inserter'})


def _solid_cell_candidates(source):
    entry = _shift(source, source[2], 1)
    return [(_shift(entry, d, 3), d) for d in dict.fromkeys((source[2], *_VECTORS)) if d != opposite(source[2])]


def _smelting_previews(ore, smelting):
    previews = {}
    for d in _VECTORS:
        mine = _manifest(ore, '', (0.5, 0.5), d, [])
        mine_tiles = {tile for a in mine['plan']['phases'][0]['actions'] for tile in entity_footprint_tiles(a)}
        previews[d] = []
        for centre, heading in _solid_cell_candidates(mine['endpoint']):
            layout = _site_placements(_manifest(smelting, '', centre, heading, []))
            tiles = {tile for a in layout for tile in entity_footprint_tiles(a)}
            if tiles & mine_tiles:
                continue
            loads = _smelter_loads(layout)
            furnace, size = loads[0]
            blocked = mine_tiles | tiles
            previews[d].append({'layout': layout,
                'substation': hookup_pole_sites(furnace, size, blocked, 'substation', also_supply=loads),
                'medium': [hookup_pole_sites(p, size, blocked, 'medium-electric-pole') for p, size in loads]})
    return previews


def _has_smelter_power_site(client, footprint, reserved):
    loads = _smelter_loads(footprint)
    low, high = _bounds([point for point, _ in loads], POLE_SPECS['substation']['supply'] + 3)
    blocked = live_base.occupied_tiles(client, 'nauvis', low, high, include_resources=True) | reserved.keys()
    blocked.update(tile for a in footprint for tile in entity_footprint_tiles(a))
    furnace, size = loads[0]
    if hookup_pole_sites(furnace, size, blocked, 'substation', also_supply=loads):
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


def _choose_manifest(client, item, consumer, near, parents, reserved, smelting=None):
    solid = next((i for i in _inputs(item) if i not in FLUIDS), None)
    if not parents:
        candidates = [_raw_site(client, item, near, reserved, smelting)]
    elif solid:
        candidates = _solid_cell_candidates(parents[solid]['endpoint'])
    else:
        candidates = _fluid_cell_candidates(client, parents)
    reason = 'all candidate cells occupied'
    for centre, direction in candidates:
        m = _manifest(item, consumer, centre, direction, [])
        footprint = _site_placements(m)
        if any(entity_footprint_tiles(a) & reserved.keys() for a in footprint) or not _placeable(client, footprint):
            continue
        if SMELTING.get(item) in ORES and not _has_smelter_power_site(client, footprint, reserved):
            reason = 'no ore-safe power hookup for the smelter and inserters'
            continue
        try:
            pipes, taps = _pipe_routes(client, m, parents, reserved)
            m = _manifest(item, consumer, centre, direction, pipes, taps)
            validate_build_plan(m['plan'])
            _validate_links(m, parents, pipes, owned_pipes={p for p, name in reserved.items() if name == 'pipe'})
        except ValueError as error:
            reason = str(error)
            continue
        return m
    raise StuckError(f'No physical {item} source could be placed and routed: {reason}',
                     code='science_source_site_wait', state='planned', classification='intended_difficulty')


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
local owned,bypos,protected={},{},{}
local machine
for i,a in ipairs(q.cell) do
  local e=at(a.position,a.entity)
  if not e or (a.direction and e.direction~=defines.direction[a.direction])
    or (a.mirroring~=nil and e.mirroring~=a.mirroring) then rcon.print('hardware') return end
  if e.status==defines.entity_status.no_power or e.status==defines.entity_status.not_plugged_in_electric_network then
    rcon.print('power '..e.position.x..' '..e.position.y) return
  end
  if e.type=='pipe' and e.status==defines.entity_status.pipeline_overextended then rcon.print('pipeline overextended') return end
  if i==1 then machine=e end
  bypos[pid(e.position)]=e
  owned[e.unit_number]=true
  if e.type~='pipe' then protected[e.unit_number]=true end
  if e.type=='transport-belt' then
    local input=e.belt_neighbours.inputs
    local is_intake=q.intake and pid(a.position)==pid(q.intake)
    if is_intake then
      local src=at(q.solid_source,'transport-belt')
      if not src or #input~=1 or input[1]~=src then rcon.print('disconnected upstream belt') return end
    elseif #input>0 then rcon.print('foreign belt feed') return end
    local item=is_intake and q.belt_item or q.item
    for lane=1,2 do for _,v in pairs(e.get_transport_line(lane).get_contents()) do
      if v.name~=item then rcon.print('mixed belt') return end
    end end
  end
end
for _,a in ipairs(q.transfers) do
  local arm=bypos[pid(a.arm)]
  local pick=at(a.pick[2],a.pick[1])
  local drop=at(a.drop[2],a.drop[1])
  if not pick or not drop or not arm or arm.pickup_target~=pick or arm.drop_target~=drop then
    rcon.print('disconnected inserter') return
  end
end
for _,e in pairs(s.find_entities_filtered{area=q.area,type={'inserter','mining-drill','assembling-machine','loader','loader-1x1'}}) do
  local target=e.drop_target
  if (e.type=='loader' or e.type=='loader-1x1') and e.loader_type=='input' then target=e.loader_container end
  if not owned[e.unit_number] and target and protected[target.unit_number] then
    rcon.print('foreign item feed') return
  end
end
if q.ore then
  if not machine.mining_area then rcon.print('no mining area') return end
  local rs=s.find_entities_filtered{type='resource',area=machine.mining_area}
  local found=false
  for _,r in pairs(rs) do
    if r.name~=q.item then rcon.print('mixed mining area') return end
    if r.amount>0 then found=true end
  end
  if not found then rcon.print('depleted ore') return end
  if machine.drop_target~=bypos[pid(q.raw_belt)] then rcon.print('disconnected drill') return end
elseif q.item=='water' then
  if machine.get_fluid_source_fluid()~='water' then rcon.print('no water') return end
elseif q.item=='crude-oil' then
  if not s.find_entities_filtered{type='resource',name='crude-oil',position=machine.position}[1] then
    rcon.print('no crude oil') return
  end
else
  if check_recipe(q.recipe_facts)~='ready' then rcon.print('unsupported recipe') return end
  local recipe=machine.get_recipe()
  if not recipe and machine.type=='furnace' and machine.previous_recipe then recipe=machine.previous_recipe.name end
  if not recipe or recipe.name~=q.recipe or machine.products_finished<1 then rcon.print('await craft') return end
end
for fluid,p in pairs(q.ports) do
  local port=at(p,'pipe')
  local current=port.get_fluid_segment_fluid(1)
  local segment=port.get_fluid_segment_id(1)
  local filter=port.get_fluid_segment_filter(1)
  if (current and current.name~=fluid) or (filter and filter.name~=fluid) or segment==0 then
    rcon.print('mixed or disconnected pipe') return
  end
  if not current and (q.item=='water' or q.item=='crude-oil') then rcon.print('await extraction') return end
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
    counts = {}
    for source, record in sources.items():
        if record.get('dispatch_started') is False:
            continue
        key = ('science_feedstock', source, record['sha256'])
        actions = record['manifest']['plan']['phases'][0]['actions']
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


def _observe(client, m, parents):
    item, direction, centre = m['item'], m['direction'], m['centre']
    cell, _, _ = _cell(item, centre, direction)
    # Long routes use the engine's native segment identity for continuity. Every selected
    # individual pipe is also installed before this source may be handed on.
    count = len(cell)
    route = m['plan']['phases'][0]['actions'][count:]
    if route and any(state != 'installed' for state in _states(client, route).values()):
        return 'incomplete pipe route'
    solid = next((i for i in _inputs(item) if i not in FLUIDS), None)
    offsets = []
    if item not in FLUIDS and item not in ORES:
        offsets = [(2, cell[0]['entity'], 0, 'transport-belt', 3)]
        if solid:
            offsets.append((-2, 'transport-belt', -3, cell[0]['entity'], 0))
    def pos(d):
        return _shift(centre, direction, d)
    transfers = [{'arm': pos(arm), 'pick': [p_name, pos(p)], 'drop': [d_name, pos(d)]}
                 for arm, p_name, p, d_name, d in offsets]
    q = {'cell': cell, 'item': item, 'ports': m['ports'], 'ore': item in ORES,
         'recipe': CHEMICAL.get(item, item),
         'recipe_facts': _recipe_facts(item),
         'raw_belt': pos(2), 'belt_item': solid or item,
         'solid_source': parents[solid]['endpoint'][:2] if solid else None,
         'intake': pos(-3) if solid else None,
         'output_fluid': item if item in FLUIDS else None,
         'transfers': transfers, 'inputs': {i: p['endpoint'] for i, p in parents.items()},
         'area': _bounds([_position(a) for a in cell], 5)}
    return _query(client, 'q', q, _OBSERVE)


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


def _walk(client, bridge, data, key, near, emit, *, build, path, checked, smelting=None):
    if key in checked:
        return checked[key]
    item, consumer = json.loads(key)
    record = data['sources'].get(key)
    if not build and (record is None or record.get('dispatch_started') is False):
        return None
    parents = {}
    for ingredient in _inputs(item):
        k = _dependency_key(item, consumer, ingredient)
        next_smelter = item if ingredient in ORES and SMELTING.get(item) == ingredient else None
        parent = _walk(client, bridge, data, k, near, emit, build=build, path=path, checked=checked,
                       smelting=next_smelter)
        if parent is None:
            return None
        parents[ingredient] = parent
    if (record is not None and record.get('dispatch_started') is False
            and not _placeable(client, _site_placements(record['manifest']))):
        ledger = active_material_ledger()
        if ledger is not None:
            ledger.fail(f'science_source_{item}_{record["sha256"][:12]}')
        record = None
    if record is None:
        _recipe_ready(client, item)
        reserved = {tile: a['entity'] for source_key, src in data['sources'].items() if source_key != key
                    for a in src['manifest']['plan']['phases'][0]['actions']
                    for tile in entity_footprint_tiles(a)}
        m = _choose_manifest(client, item, consumer, near, parents, reserved, smelting)
        record = {'sha256': plan_sha256(m), 'manifest': m, 'dispatch_started': False}
        data['sources'][key] = record
        _atomic_write(path, data)
    m = record['manifest']
    unsubmitted = record.get('dispatch_started') is False
    result = 'hardware' if unsubmitted else _observe(client, m, parents)
    if result != 'verified' and build:
        actions = m['plan']['phases'][0]['actions']
        states = {} if unsubmitted else _states(client, actions)
        unplaced = actions if unsubmitted else [
            a for a in actions if states[a['entity'], _position(a)] == 'unplaced'
        ]
        reserved = set().union(*(entity_footprint_tiles(a) for a in actions))
        reserved.update(map(_tile, _outlet_apron(m)))
        if unplaced:
            if m.get('taps'):
                _check_petroleum_tap(client, m, parents, actions)
            from orchestrator.stage_chemical import _ensure_plan_construction_coverage

            def prepare_dispatch():
                _ensure_plan_construction_coverage(client, bridge, 'nauvis', 'player', m['plan'],
                                                   emit, reserved_tiles=reserved)
                if unsubmitted:
                    if not _placeable(client, _site_placements(m)):
                        raise StuckError(f'Dedicated {item} source site changed while awaiting construction',
                                         code='science_source_site_wait', state='planned', classification='intended_difficulty')
                    # Once dispatch is possible, preserve this identity across uncertain calls and recovery.
                    record['dispatch_started'] = True
                    _atomic_write(path, data)

            remaining = _plan(unplaced)
            _submit(client, bridge, 'nauvis', remaining, f'science_source_{item}_{record["sha256"][:12]}',
                    emit, require_funded=True, stage_coverage=prepare_dispatch)
        if unplaced or 'pending' in states.values():
            raise StuckError(f'Dedicated {item} source awaits installed hardware',
                             code='science_source_construction', state='constructing', classification='intended_difficulty')
        if result.startswith('power '):
            _, x, y = result.split()
            p = float(x), float(y)
            loads = _smelter_loads(actions) if SMELTING.get(item) in ORES else ()
            extend_power(client, bridge, 'nauvis', 'player', p, emit,
                         reserved_tiles=reserved, substation_loads=loads)
            raise StuckError(f'Dedicated {item} source awaits power at {p}',
                             code='science_source_power', state='power_wait', classification='intended_difficulty')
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
        return None
    if build:
        ledger = active_material_ledger()
        owner = f'science_source_{item}_{record["sha256"][:12]}'
        if ledger is not None and ledger.project_is_active(owner):
            ledger.complete(owner)
    checked[key] = m
    return m


def verified_ore_drill_positions(client, bridge, surface, force, ore):
    """Identify the dedicated drills that must stay outside the shared mine census."""
    episode, path = _identity(bridge, surface, force)
    data = _load(path, episode)
    checked = {}
    return tuple(sorted(tuple(entry['manifest']['centre']) for key, entry in data['sources'].items()
                        if entry['manifest']['item'] == ore and
                        _walk(client, bridge, data, key, None, None, build=False, path=path, checked=checked)))


def ensure_science_feedstock(client, bridge, surface, force, item, reference_point, emit=print, *, source_key=None) -> Endpoint:
    """Advance funded construction and hand out only a recursively verified physical source."""
    episode, path = _identity(bridge, surface, force)
    key = _key(item, '' if source_key is None else source_key)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = _load(path, episode)
        m = _walk(client, bridge, data, key, reference_point, emit, build=True, path=path, checked={})
    return tuple(m['endpoint'])


def science_feedstock_endpoint(client, bridge, surface, force, item, *, source_key=None) -> Endpoint | None:
    """Return a certified (x, y, heading) solid belt or (x, y) fluid pipe, without mutation."""
    episode, path = _identity(bridge, surface, force)
    data = _load(path, episode)
    key = _key(item, '' if source_key is None else source_key)
    m = _walk(client, bridge, data, key, None, None, build=False, path=path, checked={})
    return tuple(m['endpoint']) if m else None
