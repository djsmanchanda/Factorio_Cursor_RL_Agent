# Path: tests/test_existing_chest_belt_recovery.py | Purpose: Exercise journal-based chest route recovery against native-style Lua readback.
import json
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, live_base, stage_recovery as recovery
from orchestrator.operation_invocations import Invocations
from planners.local_layout_planner import LocalLayoutPlanner
from tests.test_owned_stage_feed_recovery import MACHINES, RECIPE, SOURCE, select

pytestmark = pytest.mark.deterministic


def _bridge_actions(source, dest, *, entry_direction='north', belt_type='transport-belt', underground=False):
    """Build a valid straight chest-to-chest route entering dest from north or south."""
    sx, sy = source
    dx, dy = dest
    assert sx == dx
    if entry_direction == 'north':
        assert sy < dy - 4
        # Source is north of dest; belt runs south.
        src_ins = {'action_type': 'place_ghost', 'entity': 'fast-inserter',
                   'position': {'x': sx, 'y': sy + 1}, 'direction': 'north'}
        dst_ins = {'action_type': 'place_ghost', 'entity': 'fast-inserter',
                   'position': {'x': dx, 'y': dy - 1}, 'direction': 'north'}
        ys = [sy + 2 + step for step in range(int(round(dy - 2 - (sy + 2))) + 1)]
        belt_dir = 'south'
    else:
        assert entry_direction == 'south' and sy > dy + 4
        # Source is south of dest; belt runs north.
        src_ins = {'action_type': 'place_ghost', 'entity': 'fast-inserter',
                   'position': {'x': sx, 'y': sy - 1}, 'direction': 'south'}
        dst_ins = {'action_type': 'place_ghost', 'entity': 'fast-inserter',
                   'position': {'x': dx, 'y': dy + 1}, 'direction': 'south'}
        ys = [sy - 2 - step for step in range(int(round((sy - 2) - (dy + 2))) + 1)]
        belt_dir = 'north'
    belts = []
    for idx, y in enumerate(ys):
        pos = {'x': sx, 'y': y}
        if underground and idx == 1 and len(ys) >= 4:
            belts.append({'action_type': 'place_ghost', 'entity': 'underground-belt',
                          'position': pos, 'direction': belt_dir, 'underground_type': 'input'})
        elif underground and idx == 2 and len(ys) >= 4:
            continue
        elif underground and idx == 3 and len(ys) >= 4:
            belts.append({'action_type': 'place_ghost', 'entity': 'underground-belt',
                          'position': pos, 'direction': belt_dir, 'underground_type': 'output'})
        else:
            belts.append({'action_type': 'place_ghost', 'entity': belt_type,
                          'position': pos, 'direction': belt_dir})
    return [src_ins, *belts, dst_ins]


def _make_lua_runner(entities):
    """Execute _feed_readback's actual Lua script against an in-memory Factorio-like world."""
    lua_mod = pytest.importorskip('lupa')
    rt = lua_mod.LuaRuntime(unpack_returned_tuples=True)
    printed = []
    forces = {}

    def get_force(name):
        if name not in forces:
            forces[name] = rt.table(name=name)
        return forces[name]

    def to_lua(obj):
        if isinstance(obj, dict):
            return rt.table_from({k: to_lua(v) for k, v in obj.items()})
        if isinstance(obj, list):
            return rt.table_from([to_lua(v) for v in obj])
        return obj

    def from_lua(val):
        if lua_mod.lua_type(val) == 'table':
            keys = list(val.keys())
            if not keys:
                return {}
            if all(isinstance(k, int) for k in keys) and sorted(keys) == list(range(1, len(keys) + 1)):
                return [from_lua(val[k]) for k in range(1, len(keys) + 1)]
            return {str(k): from_lua(val[k]) for k in keys}
        return val

    lua_entities = []
    by_id = {}
    for spec in entities:
        pos = spec['position']
        item_counts = dict(spec.get('items', {}))
        line_counts = dict(spec.get('line_items', {}))
        deconstructing = bool(spec.get('deconstructing', False))
        ent = rt.table(
            name=spec['name'],
            type=spec['type'],
            force=get_force(spec.get('force', 'player')),
            position=rt.table(x=float(pos[0]), y=float(pos[1])),
            direction=int(spec.get('direction', 0)),
            unit_number=int(spec['unit_number']),
            status=int(spec.get('status', 1)),
            active=spec.get('active', True),
            belt_to_ground_type=spec.get('underground_type'),
            to_be_deconstructed=lambda d=deconstructing: d,
            get_inventory=lambda _idx, c=item_counts: rt.table(
                get_item_count=lambda item, counts=c: int(counts.get(item, 0))
            ),
            get_transport_line=lambda idx, c=line_counts: rt.table(
                get_item_count=lambda item, counts=c, lane=idx: int(counts.get(item, 0) if lane == 1 else 0)
            ),
            belt_neighbours=rt.table(inputs=rt.table()),
        )
        if 'pickup_position' in spec:
            px, py = spec['pickup_position']
            ent.pickup_position = rt.table(x=float(px), y=float(py))
        if 'drop_position' in spec:
            dx, dy = spec['drop_position']
            ent.drop_position = rt.table(x=float(dx), y=float(dy))
        lua_entities.append((spec, ent))
        by_id[spec['unit_number']] = ent

    for spec, ent in lua_entities:
        if 'pickup_target' in spec and spec['pickup_target'] is not None:
            ent.pickup_target = by_id[spec['pickup_target']]
        if 'drop_target' in spec and spec['drop_target'] is not None:
            ent.drop_target = by_id[spec['drop_target']]
        if 'inputs' in spec:
            ent.belt_neighbours = rt.table(inputs=rt.table_from([by_id[u] for u in spec['inputs']]))
        if 'underground_neighbour' in spec and spec['underground_neighbour'] is not None:
            ent.underground_belt_neighbour = by_id[spec['underground_neighbour']]

    def find_entities(query):
        q = from_lua(query)
        pos = q.get('position')
        qx, qy = (pos[0], pos[1]) if isinstance(pos, list) else (float(pos['x']), float(pos['y']))
        radius = float(q.get('radius', 0.01))
        name = q.get('name')
        qtype = q.get('type')
        types = set(qtype) if isinstance(qtype, list) else ({qtype} if isinstance(qtype, str) else None)
        force_val = query['force']
        limit = q.get('limit')
        found = []
        for spec, ent in lua_entities:
            if name and spec['name'] != name:
                continue
            if types and spec['type'] not in types:
                continue
            if force_val is not None and ent.force['name'] != force_val['name']:
                continue
            ex, ey = spec['position']
            if abs(ex - qx) <= radius + 1e-6 and abs(ey - qy) <= radius + 1e-6:
                found.append(ent)
                if limit and len(found) >= limit:
                    break
        return rt.table_from(found)

    rt.globals().helpers = rt.table(
        json_to_table=lambda text: to_lua(json.loads(text)),
        table_to_json=lambda tbl: json.dumps(from_lua(tbl)),
    )
    rt.globals().defines = rt.table(
        inventory=rt.table(chest=1),
        entity_status=rt.table(
            working=1, no_power=2, not_plugged_in_electric_network=3,
            disabled_by_control_behavior=4, no_fuel=5,
        ),
    )
    rt.globals().rcon = rt.table(print=lambda text: printed.append(str(text)))
    rt.globals().game = rt.table(
        surfaces=rt.table(nauvis=rt.table(find_entities_filtered=find_entities)),
        forces=rt.table(player=get_force('player'), enemy=get_force('enemy')),
    )

    def run(_client, script):
        printed.clear()
        rt.execute(script)
        return printed[-1] if printed else ''

    return run


def _live_entities_for_bridge(source, dest, route, *, source_force='player', source_type='logistic-container',
                              source_name='passive-provider-chest', source_pos=None,
                              dest_items=None, moving_items=None,
                              source_status=1, loader_status=1, source_active=True,
                              source_deconstructing=False, dest_deconstructing=False,
                              belt_deconstructing=False, disconnect_middle=False,
                              rotate_belt=False, break_underground=False,
                              foreign_belt_force=None, foreign_underground=False,
                              foreign_loader_force=None, foreign_belt_inserter=False,
                              omit_source_chest=False, unit_base=100):
    """Build live Lua entity specs matching a chest-to-chest route plus optional fault."""
    dir_num = {'north': 0, 'east': 4, 'south': 8, 'west': 12}
    vec = {'north': (0, -1), 'east': (1, 0), 'south': (0, 1), 'west': (-1, 0)}
    uid = unit_base
    entities = []
    dest_uid = uid
    uid += 1
    entities.append({
        'unit_number': dest_uid, 'name': 'steel-chest', 'type': 'container',
        'force': 'player', 'position': dest, 'items': dest_items or {},
        'deconstructing': dest_deconstructing,
    })
    src_chest_uid = None
    if not omit_source_chest:
        src_chest_uid = uid
        uid += 1
        entities.append({
            'unit_number': src_chest_uid, 'name': source_name, 'type': source_type,
            'force': source_force, 'position': source_pos or source,
            'deconstructing': source_deconstructing,
        })
    belts = []
    for action in route:
        if action['entity'].endswith(('transport-belt', 'underground-belt')):
            pos = (action['position']['x'], action['position']['y'])
            etype = 'underground-belt' if action['entity'].endswith('underground-belt') else 'transport-belt'
            belts.append({
                'unit_number': uid, 'name': action['entity'], 'type': etype,
                'force': 'player', 'position': pos,
                'direction': dir_num[action['direction']],
                'underground_type': action.get('underground_type'),
                'inputs': [], 'line_items': {}, 'deconstructing': False,
            })
            uid += 1
    if belts and moving_items:
        belts[0]['line_items'] = dict(moving_items)
    if belt_deconstructing and belts:
        belts[0]['deconstructing'] = True
    if rotate_belt and belts:
        belts[0]['direction'] = (belts[0]['direction'] + 4) % 16
    for prev_b, next_b in zip(belts, belts[1:]):
        if prev_b['type'] == 'underground-belt' and prev_b['underground_type'] == 'input':
            if not break_underground:
                next_b['underground_neighbour'] = prev_b['unit_number']
        else:
            next_b['inputs'].append(prev_b['unit_number'])
    if disconnect_middle and len(belts) >= 2:
        belts[-1]['inputs'] = []
    if foreign_belt_force and belts:
        fb_uid = uid
        uid += 1
        bx, by = belts[0]['position']
        entities.append({
            'unit_number': fb_uid, 'name': 'transport-belt', 'type': 'transport-belt',
            'force': foreign_belt_force, 'position': (bx + 1, by), 'direction': 12, 'inputs': [],
        })
        belts[0]['inputs'].append(fb_uid)
    if foreign_underground:
        out_b = next(b for b in belts if b.get('underground_type') == 'output')
        fu_uid = uid
        uid += 1
        entities.append({
            'unit_number': fu_uid, 'name': 'underground-belt', 'type': 'underground-belt',
            'force': 'player', 'position': (out_b['position'][0] + 10, out_b['position'][1]),
            'direction': 0, 'underground_type': 'input', 'inputs': [],
        })
        out_b['underground_neighbour'] = fu_uid
    entities.extend(belts)
    for action in route:
        if not action['entity'].endswith('inserter'):
            continue
        pos = (action['position']['x'], action['position']['y'])
        dx, dy = vec[action['direction']]
        pickup = (pos[0] + dx, pos[1] + dy)
        drop = (pos[0] - dx, pos[1] - dy)
        is_loader = drop == dest
        entities.append({
            'unit_number': uid, 'name': action['entity'], 'type': 'inserter',
            'force': 'player', 'position': pos, 'direction': dir_num[action['direction']],
            'pickup_position': pickup, 'drop_position': drop,
            'pickup_target': None if is_loader else src_chest_uid,
            'drop_target': dest_uid if is_loader else None,
            'status': loader_status if is_loader else source_status,
            'active': True if is_loader else source_active,
        })
        uid += 1
    if foreign_loader_force:
        entities.append({
            'unit_number': uid, 'name': 'fast-inserter', 'type': 'inserter',
            'force': foreign_loader_force, 'position': (dest[0] + 1, dest[1]), 'direction': 4,
            'pickup_position': (dest[0] + 2, dest[1]), 'drop_position': dest,
            'drop_target': dest_uid, 'status': 1, 'active': True,
        })
        uid += 1
    if foreign_belt_inserter and belts:
        bx, by = belts[0]['position']
        entities.append({
            'unit_number': uid, 'name': 'fast-inserter', 'type': 'inserter',
            'force': 'player', 'position': (bx + 1, by), 'direction': 4,
            'pickup_position': (bx + 2, by), 'drop_position': (bx + 0.1, by),
            'drop_target': None, 'status': 1, 'active': True,
        })
        uid += 1
    return entities


def _submit_plan(tmp_path, inv, plan, *, tick=100, report=None, operation='production_service'):
    record = inv.begin(operation, {'item': 'productivity-module'})
    ack = tmp_path / f'ack-{tick}-{len(list(inv.directory.glob("*.json")))}.json'
    payload = {'ok': True, 'tick': tick, 'failed_placements': 0, 'recipe_failures': 0} if report is None else report
    if payload is not False:
        ack.write_text(json.dumps(payload))
    inv.submit(record, lambda *_: ack, {}, plan)
    if payload is False:
        record['submissions'][-1]['report'] = None
    record.update(finished=True, outcome={'code': 'existing_line_repair_wait'})
    inv.save(record)
    return record


def test_connected_multi_ingredient_retry_skips_replanning_and_preserves_starved_wait(tmp_path, monkeypatch):
    """Model the Wave 4 retry with both routes clean. Moving stock alone cannot prove production."""
    recipe = 'productivity-module'
    origin = (-12, -17)
    machines = [(-10.5, -13.5)]
    inv = Invocations(tmp_path, 'wave4-retry')
    plan = LocalLayoutPlanner().generate_line_layout(recipe, 1, *origin, feed_style='chest', terminal_collector=True)
    feeds_map = {}
    for phase in plan['phases']:
        for action in phase['actions']:
            if action.get('entity') == 'infinity-chest':
                feeds_map[action['infinity_filter']] = (action['position']['x'], action['position']['y'])
    sources = {
        'advanced-circuit': (feeds_map['advanced-circuit'][0], feeds_map['advanced-circuit'][1] - 8),
        'electronic-circuit': (feeds_map['electronic-circuit'][0], feeds_map['electronic-circuit'][1] + 8),
    }
    ab._conversion_feed_plan(object(), object(), 'nauvis', 'player', recipe, plan, sources, 1,
                             'transport-belt', 'east', lambda _: None,
                             allow_logistic_inputs=False, max_belt_route_tiles=None, force_belt_inputs=True)
    routes = {
        'advanced-circuit': _bridge_actions(
            sources['advanced-circuit'], feeds_map['advanced-circuit'], entry_direction='north', underground=True,
        ),
        'electronic-circuit': _bridge_actions(
            sources['electronic-circuit'], feeds_map['electronic-circuit'], entry_direction='south',
        ),
    }
    for ingredient, actions in routes.items():
        plan['phases'].append({'name': f'bridge_{ingredient}_to_{recipe}', 'actions': actions})
    plan.update(surface='nauvis', force='player')
    _submit_plan(tmp_path, inv, plan, tick=500)

    entities = (
        _live_entities_for_bridge(
            sources['advanced-circuit'], feeds_map['advanced-circuit'], routes['advanced-circuit'],
            dest_items={'advanced-circuit': 0}, moving_items={'advanced-circuit': 0}, unit_base=100,
        )
        + _live_entities_for_bridge(
            sources['electronic-circuit'], feeds_map['electronic-circuit'], routes['electronic-circuit'],
            dest_items={'electronic-circuit': 90}, moving_items={'electronic-circuit': 47}, unit_base=200,
        )
    )
    monkeypatch.setattr(live_base, 'run_silent_command', _make_lua_runner(entities))
    monkeypatch.setattr(live_base, 'entity_at', lambda _c, _s, p: {'name': 'steel-chest'} if p in feeds_map.values() else None)
    monkeypatch.setattr(live_base, 'construction_entity_states',
                        lambda _c, _s, _f, targets: {t: 'installed' for t in targets})
    monkeypatch.setattr(live_base, 'machine_input_shortages',
                        lambda _c, _s, _f, _r, _m: {'advanced-circuit': 5})
    monkeypatch.setattr(recovery, 'ensure_shared_consumer_outlet', lambda *a, **kw: None)
    monkeypatch.setattr(recovery, 'ensure_ingredient_transport',
                        lambda *a, **kw: pytest.fail('must not replan an already proved connected chest-to-chest route'))

    diagnosed = []
    monkeypatch.setattr(recovery, '_diagnose_machines',
                        lambda _c, _s, pos, _e, **kw: diagnosed.append((pos, kw['grace_seconds'])) or [(pos[0], 'item_ingredient_shortage')])

    bridge = SimpleNamespace(operation_invocations=Invocations(tmp_path, 'wave4-retry'))
    with pytest.raises(recovery.WorkStateSignal) as error:
        recovery.repair_existing_ingredient_transport(
            object(), bridge, 'nauvis', 'player', recipe, machines,
            lambda ing: sources[ing], lambda _: None,
        )
    assert error.value.code == 'existing_line_repair_wait'
    assert error.value.state == 'supply_wait'
    assert error.value.classification == 'intended_difficulty'
    assert error.value.details['blocked_inputs'] == {'advanced-circuit': 5}
    assert error.value.details['suppliers'] == sources
    assert error.value.details['feeds'] == feeds_map
    assert diagnosed == [(machines, 0.0)]

    # Once machine diagnosis reports healthy, the same retry succeeds without replanning.
    monkeypatch.setattr(recovery, '_diagnose_machines', lambda *a, **kw: [])
    assert recovery.repair_existing_ingredient_transport(
        object(), bridge, 'nauvis', 'player', recipe, machines,
        lambda ing: sources[ing], lambda _: None,
    ) is True

    # Non-starved machine diagnosis faults still raise StuckError.
    monkeypatch.setattr(recovery, '_diagnose_machines', lambda _c, _s, pos, _e, **kw: [(pos[0], 'no_power')])
    monkeypatch.setattr(live_base, 'chest_contents', lambda *a, **kw: {})
    with pytest.raises(recovery.StuckError, match='did not restore production'):
        recovery.repair_existing_ingredient_transport(
            object(), bridge, 'nauvis', 'player', recipe, machines,
            lambda ing: sources[ing], lambda _: None,
        )

    # Without source=, _feed_readback preserves the existing conversion-input contract.
    legacy_read = recovery._feed_readback(
        object(), 'nauvis', 'player', 'advanced-circuit',
        feeds_map['advanced-circuit'], 'steel-chest', routes['advanced-circuit'],
    )
    assert legacy_read['connected'] is True and 'source_match' not in legacy_read


def test_partial_skip_replans_only_missing_ingredient_bridge(tmp_path, monkeypatch):
    recipe = 'productivity-module'
    origin = (-12, -17)
    machines = [(-10.5, -13.5)]
    inv = Invocations(tmp_path, 'partial-skip')
    plan = LocalLayoutPlanner().generate_line_layout(recipe, 1, *origin, feed_style='chest', terminal_collector=True)
    feeds_map = {
        a['infinity_filter']: (a['position']['x'], a['position']['y'])
        for phase in plan['phases'] for a in phase['actions'] if a.get('entity') == 'infinity-chest'
    }
    sources = {
        'advanced-circuit': (feeds_map['advanced-circuit'][0], feeds_map['advanced-circuit'][1] - 8),
        'electronic-circuit': (feeds_map['electronic-circuit'][0], feeds_map['electronic-circuit'][1] + 8),
    }
    ab._conversion_feed_plan(object(), object(), 'nauvis', 'player', recipe, plan, sources, 1,
                             'transport-belt', 'east', lambda _: None,
                             allow_logistic_inputs=False, max_belt_route_tiles=None, force_belt_inputs=True)
    adv_route = _bridge_actions(sources['advanced-circuit'], feeds_map['advanced-circuit'], entry_direction='north')
    plan['phases'].append({'name': f'bridge_advanced-circuit_to_{recipe}', 'actions': adv_route})
    plan.update(surface='nauvis', force='player')
    _submit_plan(tmp_path, inv, plan, tick=500)

    entities = _live_entities_for_bridge(sources['advanced-circuit'], feeds_map['advanced-circuit'], adv_route)
    monkeypatch.setattr(live_base, 'run_silent_command', _make_lua_runner(entities))
    monkeypatch.setattr(live_base, 'entity_at', lambda _c, _s, p: {'name': 'steel-chest'} if p in feeds_map.values() else None)
    monkeypatch.setattr(live_base, 'construction_entity_states',
                        lambda _c, _s, _f, targets: {t: 'installed' for t in targets})
    monkeypatch.setattr(recovery, 'ensure_shared_consumer_outlet', lambda *a, **kw: None)
    monkeypatch.setattr(recovery, '_diagnose_machines', lambda *a, **kw: [])
    planned = []
    monkeypatch.setattr(recovery, 'ensure_ingredient_transport', lambda *a, **kw: planned.append(a[5]) or 10.0)

    assert recovery.repair_existing_ingredient_transport(
        object(), SimpleNamespace(operation_invocations=inv), 'nauvis', 'player',
        recipe, machines, lambda ing: sources[ing], lambda _: None,
    ) is True
    assert planned == ['electronic-circuit']


@pytest.mark.parametrize('fault', [
    'wrong_source_pos', 'wrong_source_force', 'source_not_container', 'source_missing',
    'source_deconstructing', 'dest_deconstructing', 'belt_deconstructing',
    'foreign_belt_player', 'foreign_belt_enemy', 'foreign_underground',
    'foreign_loader_player', 'foreign_loader_enemy', 'foreign_belt_inserter',
    'disconnected_belt', 'rotated_belt', 'broken_underground',
    'unpowered_source', 'unpowered_loader', 'disabled_source_active', 'disabled_source_control',
    'unplaced_hardware', 'journal_wrong_source', 'journal_belt_to_chest', 'journal_wrong_recipe',
])
def test_unproved_or_foreign_chest_belt_route_never_skips_replanning(tmp_path, monkeypatch, fault):
    inv, _, feed, _ = select(tmp_path, belt=True)
    source = (feed[0], feed[1] - 8)
    route_source = (source[0], source[1] - 4) if fault == 'journal_wrong_source' else source
    route = _bridge_actions(route_source, feed, entry_direction='north',
                            underground=fault in {'foreign_underground', 'broken_underground'})
    if fault == 'journal_belt_to_chest':
        route = route[1:]  # Drop source inserter so it is belt-to-chest, not chest-to-chest.
    phase_name = f'bridge_copper-plate_to_iron-gear-wheel' if fault == 'journal_wrong_recipe' else f'bridge_copper-plate_to_{RECIPE}'
    bridge_plan = {'surface': 'nauvis', 'force': 'player', 'phases': [{'name': phase_name, 'actions': route}]}
    _submit_plan(tmp_path, inv, bridge_plan, tick=110)

    kwargs = {}
    if fault == 'wrong_source_pos':
        kwargs['source_pos'] = (source[0] + 1, source[1])
    elif fault == 'wrong_source_force':
        kwargs['source_force'] = 'enemy'
    elif fault == 'source_not_container':
        kwargs.update(source_type='assembling-machine', source_name='assembling-machine-2')
    elif fault == 'source_missing':
        kwargs['omit_source_chest'] = True
    elif fault == 'source_deconstructing':
        kwargs['source_deconstructing'] = True
    elif fault == 'dest_deconstructing':
        kwargs['dest_deconstructing'] = True
    elif fault == 'belt_deconstructing':
        kwargs['belt_deconstructing'] = True
    elif fault == 'foreign_belt_player':
        kwargs['foreign_belt_force'] = 'player'
    elif fault == 'foreign_belt_enemy':
        kwargs['foreign_belt_force'] = 'enemy'
    elif fault == 'foreign_underground':
        kwargs['foreign_underground'] = True
    elif fault == 'foreign_loader_player':
        kwargs['foreign_loader_force'] = 'player'
    elif fault == 'foreign_loader_enemy':
        kwargs['foreign_loader_force'] = 'enemy'
    elif fault == 'foreign_belt_inserter':
        kwargs['foreign_belt_inserter'] = True
    elif fault == 'disconnected_belt':
        kwargs['disconnect_middle'] = True
    elif fault == 'rotated_belt':
        kwargs['rotate_belt'] = True
    elif fault == 'broken_underground':
        kwargs['break_underground'] = True
    elif fault == 'unpowered_source':
        kwargs['source_status'] = 2
    elif fault == 'unpowered_loader':
        kwargs['loader_status'] = 3
    elif fault == 'disabled_source_active':
        kwargs['source_active'] = False
    elif fault == 'disabled_source_control':
        kwargs['source_status'] = 4

    entities = _live_entities_for_bridge(route_source, feed, route, **kwargs)
    monkeypatch.setattr(live_base, 'run_silent_command', _make_lua_runner(entities))
    monkeypatch.setattr(live_base, 'entity_at', lambda _c, _s, p: {'name': 'steel-chest'} if p == feed else None)

    def states(_c, _s, _f, targets):
        out = {t: 'installed' for t in targets}
        if fault == 'unplaced_hardware':
            out[targets[0]] = 'unplaced'
        return out

    monkeypatch.setattr(live_base, 'construction_entity_states', states)
    monkeypatch.setattr(recovery, 'ensure_shared_consumer_outlet', lambda *a, **kw: None)
    monkeypatch.setattr(recovery, '_diagnose_machines', lambda *a, **kw: [])
    planned = []
    monkeypatch.setattr(recovery, 'ensure_ingredient_transport', lambda *a, **kw: planned.append((a, kw)) or 0.0)

    assert recovery.repair_existing_ingredient_transport(
        object(), SimpleNamespace(operation_invocations=inv), 'nauvis', 'player',
        RECIPE, MACHINES, lambda _: source, lambda _: None,
    ) is True
    assert len(planned) == 1
    assert planned[0][0][4:8] == (RECIPE, 'copper-plate', source, feed)


@pytest.mark.parametrize('kind,expected_state,expected_reason', [
    ('unacknowledged_failed', 'supply_wait', 'route_ownership_unknown'),
    ('unacknowledged_missing_report', 'supply_wait', 'route_ownership_unknown'),
    ('conflicting_routes', 'supply_wait', 'route_ownership_unknown'),
    ('constructing_ghosts', 'constructing', 'constructing'),
    ('incomplete_construction', 'supply_wait', 'route_readback_unverified'),
    ('telemetry_error', 'supply_wait', 'route_readback_unverified'),
])
def test_uncertain_or_constructing_existing_route_raises_typed_safe_wait(
    tmp_path, monkeypatch, kind, expected_state, expected_reason,
):
    inv, _, feed, _ = select(tmp_path, belt=True)
    source = (feed[0], feed[1] - 8)
    route = _bridge_actions(source, feed, entry_direction='north')
    plan = {'surface': 'nauvis', 'force': 'player',
            'phases': [{'name': f'bridge_copper-plate_to_{RECIPE}', 'actions': route}]}
    if kind == 'unacknowledged_failed':
        _submit_plan(tmp_path, inv, plan, tick=110,
                     report={'ok': True, 'tick': 110, 'failed_placements': 1, 'recipe_failures': 0})
    elif kind == 'unacknowledged_missing_report':
        _submit_plan(tmp_path, inv, plan, tick=110, report=False)
    else:
        _submit_plan(tmp_path, inv, plan, tick=110)
    if kind == 'conflicting_routes':
        alt = _bridge_actions(source, feed, entry_direction='north', belt_type='fast-transport-belt')
        alt_plan = {'surface': 'nauvis', 'force': 'player',
                    'phases': [{'name': f'bridge_copper-plate_to_{RECIPE}', 'actions': alt}]}
        _submit_plan(tmp_path, inv, alt_plan, tick=120)

    entities = _live_entities_for_bridge(source, feed, route)
    if kind == 'telemetry_error':
        monkeypatch.setattr(live_base, 'run_silent_command', lambda *a, **kw: 'not-json')
    else:
        monkeypatch.setattr(live_base, 'run_silent_command', _make_lua_runner(entities))
    monkeypatch.setattr(live_base, 'entity_at', lambda _c, _s, p: {'name': 'steel-chest'} if p == feed else None)

    def states(_c, _s, _f, targets):
        out = {t: 'installed' for t in targets}
        if kind == 'constructing_ghosts':
            out[targets[1]] = 'pending'
        elif kind == 'incomplete_construction':
            out.pop(targets[0])
        return out

    monkeypatch.setattr(live_base, 'construction_entity_states', states)
    monkeypatch.setattr(recovery, 'ensure_shared_consumer_outlet', lambda *a, **kw: None)
    monkeypatch.setattr(recovery, 'ensure_ingredient_transport',
                        lambda *a, **kw: pytest.fail('must wait safely on uncertain/constructing route'))

    with pytest.raises(recovery.WorkStateSignal) as error:
        recovery.repair_existing_ingredient_transport(
            object(), SimpleNamespace(operation_invocations=inv), 'nauvis', 'player',
            RECIPE, MACHINES, lambda _: source, lambda _: None,
        )
    assert error.value.code == 'existing_line_repair_wait'
    assert error.value.state == expected_state
    assert error.value.classification == 'intended_difficulty'
    assert error.value.details['reason'] == expected_reason


def test_preserves_no_journal_direct_bus_and_upstream_return_false(tmp_path, monkeypatch):
    # No journal: preserves legacy repair without calling Lua readback.
    feeds, modes, prototypes = recovery._existing_stage_feed_contract(RECIPE, MACHINES)
    feed = feeds['copper-plate']
    monkeypatch.setattr(live_base, 'entity_at', lambda _c, _s, p: {'name': prototypes['copper-plate']} if p == feed else None)
    monkeypatch.setattr(live_base, 'run_silent_command', lambda *a, **kw: pytest.fail('no journal readback'))
    monkeypatch.setattr(recovery, '_diagnose_machines', lambda *a, **kw: [])
    planned = []
    monkeypatch.setattr(recovery, 'ensure_ingredient_transport', lambda *a, **kw: planned.append((a, kw)) or 0.0)
    assert recovery.repair_existing_ingredient_transport(
        object(), SimpleNamespace(operation_invocations=None), 'nauvis', 'player',
        RECIPE, MACHINES, lambda _: SOURCE, lambda _: None,
    ) is True
    assert len(planned) == 1

    # Upstream ensure_source returning None still returns False before transport.
    inv, _, belt_feed, _ = select(tmp_path, belt=True)
    monkeypatch.setattr(live_base, 'entity_at', lambda _c, _s, p: {'name': 'steel-chest'} if p == belt_feed else None)
    monkeypatch.setattr(recovery, 'ensure_shared_consumer_outlet', lambda *a, **kw: None)
    assert recovery.repair_existing_ingredient_transport(
        object(), SimpleNamespace(operation_invocations=inv), 'nauvis', 'player',
        RECIPE, MACHINES, lambda _: None, lambda _: None,
    ) is False

    # Direct-bus (belt endpoint, not steel-chest) preserves belt_options and does not run chest-to-chest skip.
    monkeypatch.setattr(recovery, '_owned_stage_feed_contract',
                        lambda *_: ({'copper-plate': belt_feed}, {'copper-plate': 'belt'},
                                    {'copper-plate': 'transport-belt'}))
    monkeypatch.setattr(live_base, 'entity_at', lambda _c, _s, p: {'name': 'transport-belt'} if p == belt_feed else None)
    monkeypatch.setattr(live_base, 'transport_belt_direction_at', lambda *_: 'east')
    planned.clear()
    assert recovery.repair_existing_ingredient_transport(
        object(), SimpleNamespace(operation_invocations=inv), 'nauvis', 'player',
        RECIPE, MACHINES, lambda _: SOURCE, lambda _: None,
    ) is True
    assert len(planned) == 1 and planned[0][1]['destination_is_belt'] is True
