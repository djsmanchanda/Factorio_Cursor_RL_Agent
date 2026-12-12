# Path: orchestrator/science_provider_finish.py | Purpose: Expose installed but uncommissioned science provider pairs after a mall fallback.
"""A paid placement, an installed tap, a verified slot limit and a delivery are distinct facts."""
from __future__ import annotations

from orchestrator import dedicated_science as science, live_base
from orchestrator.dedicated_science import FORCE, LOGISTIC_CONSUMER, SURFACE, _ghost, _plan
from orchestrator.operation_invocations import ReadbackRequired, acknowledged_layout
from orchestrator.stage_transport import _CARDINAL_DIRECTION, terminal_provider_limit

_PREFIX = 'dedicated_science_provider_'


def _placements(session):
    """Only the exact two-ghost transaction is eligible. Never take over an existing chest."""
    journal = getattr(session, 'invocations', None)
    if (journal is None or getattr(session.bridge, 'operation_invocations', None) is not journal
            or session.episode_id != journal.episode_id
            or journal.directory.parent != session.script_output):
        return
    rows = science._load(session)['rows']
    pending = {item: row for item, row in rows.items() if item in science.SHARED_INTERMEDIATES
               and 'logistic_target' in row and 'logistic_delivery_unit' not in row
               and ('logistic_side' in row or LOGISTIC_CONSUMER in row['ports'])
               and all(p['ack'] for p in row['packets'])}
    if not pending:
        return
    entries = list(journal.returned_plans(phase_prefixes=(_PREFIX,)))
    for item, row in sorted(pending.items()):
        owner = _PREFIX + item
        # An earlier configuration, a partial rebuild or an ambiguous submission
        # takes this out of the first-commissioning operation's scope.
        matches = [e for e in entries if any(p['name'] == owner for p in e['plan']['phases'])]
        if len(matches) != 1 or not acknowledged_layout(matches[0]['report']):
            continue
        receipt, = matches
        pickup, arm, chest, direction = science._logistic_geometry(row, row.get('logistic_side'))
        hardware = [_ghost('inserter', arm, direction), _ghost('passive-provider-chest', chest)]
        if receipt['plan'] != _plan([{'name': owner, 'actions': hardware}]):
            continue
        port = next(p for p in row['ports'].values() if tuple(p[:2]) == pickup)
        probe = _plan([{'name': owner, 'actions': [_ghost('transport-belt', pickup, port[2]), *hardware]}])
        yield {'item': item, 'target': row['logistic_target'], 'receipt': receipt['operation_id'],
               'submission': receipt['submission'], 'ack_tick': receipt['report']['tick'], 'probe': probe}


def _same_product(stacks, item):
    return stacks == {} or (isinstance(stacks, list) and all(
        isinstance(s, dict) and s.get('name') == item and s.get('quality', 'normal') == 'normal'
        and type(s.get('count')) is int and s['count'] > 0 for s in stacks))


def _observe(session, claim):
    try:
        sample = live_base.plan_entity_health(session.client, SURFACE, FORCE, claim['probe'])
    except ReadbackRequired:
        raise
    except (OSError, RuntimeError, ValueError):
        return None  # Neither authorize a mutation nor acknowledge a bar without a fresh native read.
    belt, arm, chest = sample['entities']
    units = [e.get('unit') for e in sample['entities']]
    if (type(sample.get('tick')) is not int or sample['tick'] < claim['ack_tick']
            or any(type(u) is not int or u < 1 for u in units)
            or len(set(units)) != 3 or any(not e['found'] or e.get('deconstructing') is not False
                                         for e in sample['entities'])):
        return None
    belt_plan, arm_plan, chest_plan = claim['probe']['phases'][0]['actions']
    item = claim['item']
    target_bar = science._provider_bar(item, claim['target'], chest.get('inventory_slots'))
    hand = arm.get('hand')
    if (not target_bar or type(chest.get('inventory_bar')) is not int
            or _CARDINAL_DIRECTION.get(belt.get('direction')) != belt_plan['direction']
            or _CARDINAL_DIRECTION.get(arm.get('direction')) != arm_plan['direction']
            or not science._same_endpoint_tile(arm.get('pickup_position'), science._position(belt_plan))
            or not science._same_endpoint_tile(arm.get('drop_position'), science._position(chest_plan))
            or not _same_product(belt.get('belt_contents'), item) or not _same_product(chest.get('contents'), item)
            or (hand != {'count': 0} and not _same_product([hand], item))):
        return None
    return {'units': units, 'tick': sample['tick'], 'bar': chest['inventory_bar'], 'slots': chest['inventory_slots'],
            'target_bar': target_bar, 'arm_status': arm.get('status'), 'hand': hand,
            'chest_count': sum(stack['count'] for stack in chest['contents'])}


def _identity(claim, reading):
    return {**{k: v for k, v in claim.items() if k != 'probe'}, 'units': reading['units'],
            'target_bar': reading['target_bar'], 'open_bar': reading['slots'] + 1}


def _open(reading):
    return reading and reading['target_bar'] < reading['bar'] == reading['slots'] + 1


def options(session):
    """Observe first; a mall-stock success neither confirms nor cancels this transaction."""
    result = []
    try:
        for claim in _placements(session):
            reading = _observe(session, claim)
            if not _open(reading):
                continue
            item = claim['item']
            result.append({'option_id': f'op.finish_science_provider.{item}', 'product': item,
                           'family': 'finish_science_provider', 'need_id': f'science-provider:{item}',
                           'summary': f'apply the outstanding {item} provider limit', 'bill': {},
                           'params': _identity(claim, reading),
                           'features': {'funded_ready': True, 'goal_need': True, 'provider': reading}})
    except (OSError, RuntimeError, KeyError, TypeError, ValueError):
        return []  # Including the invocation uncertainty fence: no actionable observation.
    return result


def finish(session, **expected):
    """Rebind at selection; never place, power, rewire, debit inventory or infer a delivery."""
    item = expected.get('item')
    if not session.invocations.capturing_submissions:
        science._wait('science_provider_unverified', item, 'planned')
    claim = next((c for c in _placements(session) if c['item'] == item), None)
    before = _observe(session, claim) if claim else None
    if not _open(before) or _identity(claim, before) != expected:
        science._wait('science_provider_changed', item, 'planned', observed=before)
    chest = science._position(claim['probe']['phases'][0]['actions'][-1])
    provider = {'unit': before['units'][-1], 'inventory_bar': before['bar'], 'inventory_slots': before['slots']}
    science._configure_provider(session, item, claim['target'], terminal_provider_limit(item, claim['target']),
                                _PREFIX + item, chest, provider)
    after = _observe(session, claim)
    if (not after or _identity(claim, after) != expected or after['tick'] < before['tick']
            or after['bar'] != before['target_bar']):
        science._wait('science_provider_readback_required', item, 'constructing', before=before, after=after)
    return {'ok': True, 'code': 'science_provider_capped', 'state': 'verified',
            'details': {'item': item, 'chest': list(chest), 'before': before, 'after': after}}
