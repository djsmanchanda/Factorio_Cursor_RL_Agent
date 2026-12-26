# Path: orchestrator/steel_seed_readback.py | Purpose: Observe the actual mining-fed steel seed independently of district production.
"""Decision-local evidence, not a producer, construction or recovery authorization."""
from __future__ import annotations

import json

from orchestrator import live_base
from orchestrator.material_reservations import active_material_ledger
from orchestrator.operation_invocations import acknowledged_layout, plan_sha256
from orchestrator.steel_seed_recovery import _count, _units
from planners.steel_bootstrap import mined_seed_interfaces


_SCOPE = 'nauvis', 'player'


def _owned(session):
    ledger = active_material_ledger()
    journal = session.invocations
    episode = session.episode_id
    if (not ledger or not episode or ledger.episode_id != episode or journal.episode_id != episode
            or session.bridge.operation_invocations is not journal or session.bridge.episode_id != episode
            or journal.directory.parent != session.script_output or session.bridge.script_output != session.script_output
            or ledger.path != session.script_output.parent / 'logs' / 'deterministic-material-reservations' / f'{episode}.json'
            or (ledger.surface, ledger.force) != _SCOPE):
        raise ValueError('unbound steel seed')
    path = ledger.path.with_suffix('.steel-seed.json')
    if not path.is_file():
        return None
    plan = json.loads(path.read_bytes())
    recovery = plan.pop('source_recovery', None)
    if (plan['surface'], plan['force']) != _SCOPE:
        raise ValueError('steel seed scope mismatch')
    if mined_seed_interfaces(plan) is None:
        return None
    # Ownership is the exact executed plan, not a stale construction ledger state.
    matches = [r for r in journal.returned_plans(phase_prefixes=('compact_steel_seed',)) if r['plan'] == plan]
    if len(matches) != 1 or not acknowledged_layout(matches[0]['report']):
        raise ValueError('ambiguous steel seed receipt')
    entry, = matches
    return plan, {'episode_id': episode, 'plan_sha256': plan_sha256(plan),
                  'operation_id': entry['operation_id'], 'submission': entry['submission'],
                  'ack_tick': entry['report']['tick'], 'refeed_recorded': recovery is not None,
                  'district_recorded': ledger.path.with_suffix('.steel-district.json').exists()}


def _mine(drill):
    reads = drill['reads']
    rows = drill.get('resources_in_mining_area')
    if (reads.get('mining_area') != 'value' or not drill.get('mining_area')
            or reads.get('resources_in_mining_area') != 'value'
            or (rows != {} and not isinstance(rows, list))):
        return {'state': 'unknown'}
    if not rows and reads.get('mining_target') == 'absent' and drill['status'] == 'no_minable_resources':
        return {'state': 'exhausted', 'iron_ore': 0}
    if rows and all(r.get('name') == 'iron-ore' and type(r.get('amount')) is int and r['amount'] > 0 for r in rows):
        return {'state': 'ore_present', 'iron_ore': sum(r['amount'] for r in rows)}
    return {'state': 'unknown'}


def _furnace(row, ingredient, product):
    crafts = row.get('lifetime_crafts')
    if (type(crafts) is not int or crafts < 0 or row['reads'].get('lifetime_crafts') != 'value'
            or row['reads'].get('recipe') not in ('value', 'absent') or row.get('recipe') not in (None, product)):
        raise ValueError('unverified furnace')
    return {'unit': row['unit'], 'status': row['status'], 'recipe': row.get('recipe'), 'counter': crafts,
            'input': _count(row, 'input', ingredient), 'output': _count(row, 'output', product),
            'energy': row.get('energy'), 'grid': row.get('electric_network_id')}


def _observe(session, decision_tick):
    owned = _owned(session)
    if owned is None:
        return None
    plan, identity = owned
    health = live_base.plan_entity_health(session.client, *_SCOPE, plan)
    rows = health['entities']
    if (health['tick'] < max(identity['ack_tick'], decision_tick)
            or not all(row['found'] and row.get('deconstructing') is False for row in rows)):
        raise ValueError('unverified installed seed')
    # Constructor order is checked by mined_seed_interfaces; do not substitute nearby machines.
    drill, iron, _, feed, steel, output, chest, _ = rows
    mine = _mine(drill)
    return {'state': 'observed', 'surface': health['surface'], 'force': health['force'],
            'identity': {**identity, 'units': _units(health)}, 'tick': health['tick'],
            'mine': {**mine, 'unit': drill['unit'], 'status': drill['status'], 'energy': drill.get('energy'),
                     'grid': drill.get('electric_network_id'), 'target': drill.get('mining_target')},
            'iron': _furnace(iron, 'iron-ore', 'iron-plate'), 'steel': _furnace(steel, 'iron-plate', 'steel-plate'),
            'arms': [{k: a.get(k) for k in ('unit', 'status', 'pickup_position', 'drop_position', 'hand', 'energy')}
                     for a in (feed, output)],
            'provider': {'unit': chest['unit'], 'steel': _count(chest, 'contents', 'steel-plate')},
            'delivery': 'unknown'}


class SteelSeedMonitor:
    """One per run. Compare only adjacent complete samples of the same physical hardware."""
    def __init__(self):
        self.previous = None

    def sample(self, session, decision_tick):
        before, self.previous = self.previous, None
        try:
            now = _observe(session, decision_tick)
        except Exception as error:  # An optional failed read never changes or retries a selected action.
            return {'state': 'unknown', 'reason': type(error).__name__}
        if not now or now['mine']['state'] == 'unknown':
            return now
        self.previous = now
        if before and now['identity'] == before['identity'] and now['tick'] > before['tick']:
            changes = {k: now[k]['counter'] - before[k]['counter'] for k in ('iron', 'steel')}
            if min(changes.values()) >= 0:
                now['interval'] = {'from_tick': before['tick'], 'counter_deltas': changes,
                                   'provider_net': now['provider']['steel'] - before['provider']['steel'],
                                   'exhausted_both': now['mine']['state'] == before['mine']['state'] == 'exhausted'}
        return now
