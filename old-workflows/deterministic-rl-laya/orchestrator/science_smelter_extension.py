# Path: orchestrator/science_smelter_extension.py | Purpose: One opt-in parallel cell beside a verified shared processed-plate smelter.
"""Late growth for a straight, foundation-fed processed-plate smelter whose outlet also feeds a branch.

The new cell sits one furnace pitch to the side. A relay lifts plate off the installed intake onto a
short transverse lane; the new furnace's product returns by belt and side-loads the installed outlet.
No installed entity is rotated, removed or re-recorded: the source and branch keep their identities and
the extension is a separate record on the source, admitted, funded and read back on its own.
"""
from __future__ import annotations

import math

from orchestrator import science_feedstocks as feed
from orchestrator.construction_coverage import StuckError, _owner_construction_stock, _submit, extend_power
from orchestrator.material_reservations import active_material_ledger, plan_material_bill
from orchestrator.mission_state import _atomic_write
from orchestrator.operation_invocations import plan_sha256
from orchestrator.session_config import active_session_config
from orchestrator.work_state import WorkStateSignal
from planners.belt_bridge import opposite
from planners.plan_validation import entity_footprint_tiles, validate_build_plan
from planners.recipe_data import LINE_RECIPES, machine_ingredient_rates

PITCH = 3
_MANIFEST_FIELDS = frozenset({'extension_of', 'source_sha256', 'branch', 'side', 'plan'})
_EXCLUDED_SHAPES = frozenset({'bank', 'inlet_flow', 'taps', 'foundation', 'branch_of'})


def enabled(config=None) -> bool:
    return getattr(active_session_config() if config is None else config, 'science_smelter_extension', False) is True


def layout(centre, direction, side):
    """Nine ghosts and their exact native facts, in the projection's order."""
    if direction not in feed._VECTORS or side not in feed._perpendicular(direction):
        raise ValueError('Invalid science smelter extension side')
    centre = tuple(centre)
    intake, outlet = feed._shift(centre, direction, -3), feed._shift(centre, direction, 3)
    new, back = feed._shift(centre, side, PITCH), opposite(side)
    lane = [feed._shift(intake, side, k) for k in (2, 3)]
    ret = [feed._shift(outlet, side, k) for k in (1, 2, 3)]
    g = feed._ghost
    actions = [
        g('electric-furnace', new),
        g('fast-inserter', feed._shift(new, direction, -2), direction=opposite(direction)),
        g('fast-inserter', feed._shift(new, direction, 2), direction=opposite(direction)),
        g('fast-inserter', feed._shift(intake, side, 1), direction=back),
        g('transport-belt', ret[0], direction=back), g('transport-belt', lane[0], direction=side),
        g('transport-belt', ret[1], direction=back), g('transport-belt', lane[1], direction=side),
        g('transport-belt', ret[2], direction=back),
    ]
    facts = {
        # (arm index, pickup, drop) by entity name and exact position.
        'transfers': [(3, ('transport-belt', intake), ('transport-belt', lane[0])),
                      (1, ('transport-belt', lane[1]), ('electric-furnace', new)),
                      (2, ('electric-furnace', new), ('transport-belt', ret[2]))],
        # Every belt edge is exact; the return's only output is the installed outlet.
        'lanes': [(lane[0], (), (lane[1],), 'feed'), (lane[1], (lane[0],), (), 'feed'),
                  (ret[2], (), (ret[1],), 'product'), (ret[1], (ret[2],), (ret[0],), 'product'),
                  (ret[0], (ret[1],), (outlet,), 'product')],
        # A belt here would extend the feed lane or feed the return head.
        'clearance': [(feed._shift(intake, side, 4), side), (feed._shift(outlet, side, 4), back)],
        'furnace': new, 'return': (ret[0], back), 'outlet': outlet,
    }
    return actions, facts


def _source_shape(sources, key):
    """(manifest, plate parent) of a dispatched straight foundation-fed processed-plate cell, else None."""
    record = sources.get(key)
    if not isinstance(record, dict) or record.get('dispatch_started') is False:
        return None
    m = record['manifest']
    item, direction = m.get('item'), m.get('direction')
    solid = feed.SMELTING.get(item)
    if (solid not in feed.SMELTING or _EXCLUDED_SHAPES & m.keys() or {'replacements', 'power_preflight'} & record.keys()
            or len(m.get('endpoint', ())) != 3 or m['endpoint'][2] != direction
            or m['endpoint'][:2] != list(feed._shift(m['centre'], direction, 3))):
        return None
    parent = sources.get(m['dependencies'].get(solid), {}).get('manifest', {})
    source = parent.get('endpoint') or ()
    if parent.get('foundation') is not True or len(source) != 3 or source[2] != direction:
        return None
    return m, parent


def _branch_ok(sources, key, branch_key):
    branch = sources.get(branch_key)
    return (isinstance(branch, dict) and branch.get('dispatch_started') is not False
            and branch['manifest'].get('branch_of') == key)


def build_manifest(key, record, branch_key, side):
    m = record['manifest']
    actions, _ = layout(m['centre'], m['direction'], side)
    return {'extension_of': key, 'source_sha256': record['sha256'], 'branch': branch_key, 'side': side,
            'plan': {'surface': 'nauvis', 'force': 'player',
                     'phases': [{'name': 'science_smelter_extension', 'actions': actions}]}}


def _actions(ext):
    return ext['manifest']['plan']['phases'][0]['actions']


def _facts(record):
    m = record['manifest']
    return layout(m['centre'], m['direction'], record['extension']['manifest']['side'])[1]


def _clearance_ghosts(record):
    return [feed._ghost('transport-belt', p, direction=d) for p, d in _facts(record)['clearance']]


def tiles(record) -> set:
    """Owned footprint plus lane-end clearance of a recorded extension (empty without one)."""
    ext = record.get('extension')
    if not ext:
        return set()
    owned = set().union(*(entity_footprint_tiles(a) for a in _actions(ext)))
    return owned | {feed._tile(p) for p, _ in _facts(record)['clearance']}


def validate_record(sources, key, record, occupied):
    """Decoder: the extension is exactly rebuilt from its unchanged source, branch and side."""
    ext = record['extension']
    if (not isinstance(ext, dict) or not {'manifest', 'sha256'} <= ext.keys()
            or ext.keys() - {'manifest', 'sha256', 'dispatch_started'}
            or type(ext.get('dispatch_started', True)) is not bool):
        raise ValueError('Invalid science smelter extension record')
    m = ext['manifest']
    if (not isinstance(m, dict) or set(m) != _MANIFEST_FIELDS or m['extension_of'] != key
            or m['source_sha256'] != record['sha256'] or ext['sha256'] != plan_sha256(m)
            or _source_shape(sources, key) is None or not _branch_ok(sources, key, m['branch'])
            or m != build_manifest(key, record, m['branch'], m['side'])):
        raise ValueError('Changed science smelter extension')
    own = tiles(record)
    if own & occupied:
        raise ValueError('Overlapping science smelter extension')
    occupied.update(own)


def owned_return(record):
    """Lua fact for the source readback: the one owned belt allowed to feed its outlet, once dispatched."""
    ext = record.get('extension') if record else None
    if not ext or ext.get('dispatch_started') is not True:
        return None
    facts = _facts(record)
    pos, heading = facts['return']
    return {'pos': list(pos), 'direction': heading, 'outlet': list(facts['outlet'])}


_OBSERVE = """
local s=game.surfaces.nauvis
local function at(p,name)
  for _,e in pairs(s.find_entities_filtered{position=p,radius=0.05,name=name,force='player'}) do
    if e.position.x==p[1] and e.position.y==p[2] and not e.to_be_deconstructed() then return e end
  end
end
local ents,owned={},{}
for i,a in ipairs(q.actions) do
  local e=at({a.position.x,a.position.y},a.entity)
  if not e or (a.direction and e.direction~=defines.direction[a.direction]) then rcon.print('hardware') return end
  if e.type~='transport-belt' and (e.status==defines.entity_status.no_power
      or e.status==defines.entity_status.not_plugged_in_electric_network) then
    rcon.print('power '..e.position.x..' '..e.position.y) return
  end
  ents[i]=e owned[e.unit_number]=true
end
for _,t in ipairs(q.transfers) do
  local arm,pick,drop=ents[t[1]+1],at(t[2][2],t[2][1]),at(t[3][2],t[3][1])
  if not pick or not drop or arm.pickup_target~=pick or arm.drop_target~=drop then rcon.print('disconnected inserter') return end
end
local function same(got,want)
  if #got~=#want then return false end
  for k,p in ipairs(want) do if got[k]~=at(p,'transport-belt') then return false end end
  return true
end
for _,l in ipairs(q.lanes) do
  local e=at(l[1],'transport-belt')
  local n=e.belt_neighbours
  if #n.inputs>#l[2] then rcon.print('foreign belt feed') return end
  if not same(n.inputs,l[2]) then rcon.print('disconnected extension lane') return end
  if not same(n.outputs,l[3]) then rcon.print('extension lane leak') return end
  local want=l[4]=='feed' and q.belt_item or q.item
  for lane=1,2 do for _,v in pairs(e.get_transport_line(lane).get_contents()) do
    if v.name~=want then rcon.print('mixed belt') return end
  end end
end
for _,e in pairs(s.find_entities_filtered{area=q.area,type={'inserter','mining-drill','loader','loader-1x1'}}) do
  local target=e.drop_target
  if (e.type=='loader' or e.type=='loader-1x1') and e.loader_type=='input' then target=e.loader_container end
  if not owned[e.unit_number] then
    if target and owned[target.unit_number] then rcon.print('foreign item feed') return end
    if e.type=='inserter' and e.pickup_target and owned[e.pickup_target.unit_number] then
      rcon.print('foreign item pickup') return
    end
  end
end
local f=ents[1]
for _,v in pairs(f.get_inventory(defines.inventory.crafter_input).get_contents()) do
  if v.name~=q.belt_item then rcon.print('contaminated furnace') return end
end
for _,v in pairs(f.get_output_inventory().get_contents()) do
  if v.name~=q.item then rcon.print('contaminated furnace') return end
end
local recipe=f.get_recipe() or f.previous_recipe
local name=recipe and recipe.name
if name and type(name)~='string' then name=name.name end
if name~=q.item or f.products_finished<1 then rcon.print('await craft') return end
rcon.print('verified')
"""

_REACH = """
local s=game.surfaces.nauvis
for _,p in ipairs(q) do
  if #s.find_logistic_networks_by_construction_area(p,'player')==0 then rcon.print('outside') return end
end
rcon.print('inside')
"""


def observe(client, source_m, ext):
    """Scoped native readback: exact hardware, headings, power, transfers, belt edges and contents."""
    m = ext['manifest']
    actions, facts = layout(source_m['centre'], source_m['direction'], m['side'])
    if actions != _actions(ext):
        return 'changed extension'
    points = [feed._position(a) for a in actions]
    return feed._query(client, 'q', {
        'actions': actions, 'item': source_m['item'], 'belt_item': feed.SMELTING[source_m['item']],
        'transfers': [[i, [pn, list(pp)], [dn, list(dp)]] for i, (pn, pp), (dn, dp) in facts['transfers']],
        'lanes': [[list(p), [list(x) for x in ins], [list(x) for x in outs], role]
                  for p, ins, outs, role in facts['lanes']],
        'area': feed._bounds(points, 3),
    }, _OBSERVE)


def _within_reach(client, actions):
    return feed._query(client, 'q', [list(feed._position(a)) for a in actions], _REACH) == 'inside'


def _power_view(actions):
    # The feedstock power survey counts plain inserters; a fast inserter has the same 1x1 load.
    return [dict(a, entity='inserter') if a['entity'] == 'fast-inserter' else a for a in actions]


def _owner(item, ext):
    return f'science_source_{item}_{ext["sha256"][:12]}'


def _funded(client, item, ext, *, remaining=None):
    actions = _actions(ext) if remaining is None else remaining
    placements = [(a['entity'], feed._position(a)) for a in actions]
    stock = _owner_construction_stock(client, 'nauvis', 'player', placements, _owner(item, ext))
    if stock is None:
        return False
    return all(stock.get(name, 0) >= count for name, count in plan_material_bill(feed._plan(actions)).items())


def _booked_rate(bridge, plate, consumer):
    from orchestrator import foundation_plate_trunks as trunks
    try:
        rows = trunks._load(trunks._path(bridge, 'nauvis', 'player'), bridge.episode_id)
        rate = rows[plate]['consumer_ports'][consumer]['rate']
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        return None
    return rate if type(rate) in (int, float) and math.isfinite(rate) and rate > 0 else None


def _target_rate(bridge, item, parent, demand_rate):
    """Plate draw for both cells, or None when demand does not exceed one cell or is unclear."""
    if type(demand_rate) not in (int, float) or not math.isfinite(demand_rate) or demand_rate <= 0:
        return None
    booked = _booked_rate(bridge, parent['item'], parent['consumer'])
    if booked is None:
        return None
    spec = LINE_RECIPES[item]
    plates_per_product = spec['amounts'][0] / spec.get('product_amount', 1)
    cell = machine_ingredient_rates(item)[0]
    wanted = booked + demand_rate * plates_per_product
    if wanted <= cell + 1e-9:
        return None
    # The booking only grows; a port already booked above two cells keeps its rate.
    return max(booked, min(2 * cell, wanted))


def _admit(client, bridge, item, parent, rate, emit):
    """Book the extra draw on the same foundation port; False only on its own capacity refusal."""
    from orchestrator.foundation_plate_trunks import endpoint
    try:
        outlet = endpoint(client, bridge, 'nauvis', 'player', parent['item'], parent['consumer'], rate=rate, emit=emit)
    except WorkStateSignal as error:
        details = getattr(error, 'details', {}) or {}
        if (getattr(error, 'code', None) == 'needs_extend' and details.get('reason') == 'foundation_plate_capacity'
                and details.get('required_rate') == rate):
            return False
        raise
    if outlet is None or list(outlet) != list(parent['endpoint']):
        raise StuckError(f'Foundation {parent["item"]} port moved while admitting a {item} smelter extension',
                         code='science_smelter_extension_outlet_changed', state='planned',
                         details={'item': item, 'expected': list(parent['endpoint']),
                                  'observed': None if outlet is None else list(outlet)})
    return True


def _other_reservations(data, bridge, key):
    # Omit only this extension. A later reservation can cover some of the same tiles.
    from orchestrator.foundation_plate_trunks import reserved_branch_tiles

    sources = data['sources']
    if 'extension' in sources[key]:
        source = {k: v for k, v in sources[key].items() if k != 'extension'}
        data = {**data, 'sources': {**sources, key: source}}
    return set(feed._reserved_tiles(data, bridge=bridge)) | set(reserved_branch_tiles(bridge, 'nauvis', 'player'))


def _site_clear(client, bridge, data, key, ext):
    """Exact clear footprint and lane ends outside every reservation, in construction reach, powerable."""
    probe_record = {**data['sources'][key], 'extension': ext}
    own = tiles(probe_record)
    blocked = _other_reservations(data, bridge, key)
    actions = _actions(ext)
    clear = (not own & blocked
             and feed._fresh_source_site(client, bridge, actions + _clearance_ghosts(probe_record))
             and _within_reach(client, actions)
             and feed._has_source_power_site(client, _power_view(actions), blocked))
    return clear, blocked


def _draft(client, bridge, data, path, key, branch_key, demand_rate, emit):
    record = data['sources'][key]
    m, parent = _source_shape(data['sources'], key)
    item, consumer = m['item'], m['consumer']
    rate = _target_rate(bridge, item, parent, demand_rate)
    if rate is None:
        return None
    for side in feed._perpendicular(m['direction']):
        ext_m = build_manifest(key, record, branch_key, side)
        try:
            validate_build_plan(ext_m['plan'])
        except ValueError:
            continue
        ext = {'manifest': ext_m, 'sha256': plan_sha256(ext_m), 'dispatch_started': False}
        clear, _ = _site_clear(client, bridge, data, key, ext)
        if not clear:
            continue
        if not _funded(client, item, ext):
            emit(f'  SCIENCE SMELTER EXTENSION: {consumer}/{item} side={side} unfunded; single cell kept')
            return None
        if not _admit(client, bridge, item, parent, rate, emit):
            emit(f'  SCIENCE SMELTER EXTENSION: {consumer}/{item} refused by foundation capacity at {rate:g}/s')
            return None
        record['extension'] = ext
        _atomic_write(path, data)
        emit(f'  SCIENCE SMELTER EXTENSION: {consumer}/{item} side={side} draw={rate:g}/s branch={branch_key}')
        return ext
    return None


def _dispatch(client, bridge, data, path, item, ext, actions, blocked, emit):
    from orchestrator.stage_chemical import _ensure_plan_construction_coverage

    plan = feed._plan(actions)

    def prepare_dispatch():
        _ensure_plan_construction_coverage(client, bridge, 'nauvis', 'player', plan, emit, reserved_tiles=blocked)
        # From here an uncertain call may have submitted ghosts; keep this identity on resume.
        ext['dispatch_started'] = True
        _atomic_write(path, data)

    _submit(client, bridge, 'nauvis', plan, _owner(item, ext), emit, require_funded=True,
            stage_coverage=prepare_dispatch)


def advance(client, bridge, data, path, key, branch_key, demand_rate, emit):
    """After the source and its branch verified: draft, dispatch or read back one extension.

    Returns the readback result, or None when no extension applies. Construction waits return;
    the original cell and branch were already verified and keep serving their consumers.
    """
    if not enabled():
        return None
    shape = _source_shape(data['sources'], key)
    if shape is None or not _branch_ok(data['sources'], key, branch_key):
        return None
    m, _ = shape
    item, record = m['item'], data['sources'][key]
    ext = record.get('extension')
    if ext is None:
        ext = _draft(client, bridge, data, path, key, branch_key, demand_rate, emit)
        if ext is None:
            return None
    actions = _actions(ext)
    if ext.get('dispatch_started') is False:
        clear, blocked = _site_clear(client, bridge, data, key, ext)
        if not clear:
            ledger = active_material_ledger()
            if ledger is not None:
                ledger.fail(_owner(item, ext))
            del record['extension']
            _atomic_write(path, data)
            emit(f'  SCIENCE SMELTER EXTENSION: {m["consumer"]}/{item} site changed before dispatch; draft dropped')
            return None
        if not _funded(client, item, ext):
            return 'unfunded'
        _dispatch(client, bridge, data, path, item, ext, actions, blocked, emit)
        return 'constructing'
    states = feed._states(client, actions)
    unplaced = [a for a in actions if states.get((a['entity'], feed._position(a))) == 'unplaced']
    if unplaced:
        # Only ghosts that vanished are resubmitted; installed or pending hardware is never duplicated.
        blocked = _other_reservations(data, bridge, key)
        if (any(entity_footprint_tiles(a) & blocked for a in unplaced)
                or not feed._placeable(client, unplaced) or not _funded(client, item, ext, remaining=unplaced)):
            return 'hardware'
        _dispatch(client, bridge, data, path, item, ext, unplaced, blocked, emit)
        return 'constructing'
    if any(state != 'installed' for state in states.values()):
        return 'constructing'
    result = observe(client, m, ext)
    if result == 'verified':
        ledger = active_material_ledger()
        if ledger is not None and ledger.project_is_active(_owner(item, ext)):
            ledger.complete(_owner(item, ext))
    elif result.startswith('power '):
        _, x, y = result.split()
        blocked = _other_reservations(data, bridge, key) | tiles(record)
        extend_power(client, bridge, 'nauvis', 'player', (float(x), float(y)), emit, reserved_tiles=blocked,
                     substation_loads=feed._source_power_loads(_power_view(actions)))
    else:
        emit(f'  SCIENCE SMELTER EXTENSION: {m["consumer"]}/{item} readback {result}; original cell unaffected')
    return result
