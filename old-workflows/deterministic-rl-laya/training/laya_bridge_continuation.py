# Path: training/laya_bridge_continuation.py | Purpose: Rebind incomplete funded pole prefixes to their actual stranded loads.
"""An expansion can yield after building only the first part of a power bridge.

Keep the original endpoint, not the latest result of the parent operation. The
remaining bill is historical evidence, never a reservation or permission to build.
"""
from __future__ import annotations

import math
from collections.abc import Mapping


def _point(value):
    if (isinstance(value, (list, tuple)) and len(value) == 2
            and all(type(v) in (int, float) and math.isfinite(v) for v in value)):
        return tuple(value)
    return None


def bridge_waits(results, surface, force):
    """Index acknowledged incomplete bridges, including those inside other operations."""
    pending = {}
    for result in results:
        details = result.get('details') or {}
        if result.get('ok'):
            if result['operation'] == 'power_bridge':
                pending.pop(_point(details.get('powered_pole')), None)
            continue
        if (type(result.get('tick')) is not int or details.get('owner') != 'power_bridge'
                or not details.get('submitted_plan_sha256')
                or (details.get('surface'), details.get('force')) != (surface, force)):
            continue
        anchor = _point(details.get('bridge_endpoint') or details.get('consumer_position'))
        if anchor is None:
            continue
        # A newer acknowledged final segment supersedes the earlier short bill.
        bill = details.get('remaining_bridge_bill')
        if (isinstance(bill, Mapping) and bill and all(type(q) is int and q > 0 for q in bill.values())):
            pending[anchor] = result
        elif (anchor in pending and pending[anchor]['details']['submitted_plan_sha256']
              != details['submitted_plan_sha256']):
            del pending[anchor]
    return pending


def bridge_arm_targets(pending):
    """Only an acknowledged consumer → distinct pole attempt can identify an arm."""
    targets = {}
    for point, receipt in pending.items():
        details = receipt['details']
        arm, ack = _point(details.get('consumer_position')), details.get('bridge_ack_tick')
        if (arm and arm != point and _point(details.get('bridge_endpoint')) == point
                and type(ack) is int and ack >= receipt['tick']):
            targets[point] = arm
    return targets


def _paired_loads(sample, pending, targets):
    """Rebind one exact physical arm and machine to the dead anchor, at this survey tick."""
    anchors, pairs = sample.get('bridge_anchors') or (), sample.get('bridge_pairs') or ()
    tick = sample.get('tick')
    for point, arm in targets.items():
        if type(tick) is not int or tick < pending[point]['details']['bridge_ack_tick']:
            continue
        poles = [r for r in anchors if _point(r.get('position')) == point]
        matches = [r for r in pairs if _point(r.get('arm_position')) == arm]
        if len(poles) != 1 or len(matches) != 1:
            continue  # Including an arm transferring between two different machines.
        pole, pair = poles[0], matches[0]
        units = pole.get('unit'), pair.get('machine'), pair.get('arm')
        network = pole.get('network_id')
        grid = pair.get('grid')
        if (any(type(u) is not int or u < 1 for u in units) or len(set(units)) != 3
                or type(network) is not int or network < 1 or not isinstance(grid, str) or not grid
                or any(type(pair.get(key)) is not int or pair[key] != network for key in ('network_id', 'arm_network'))
                or pair.get('arm_grid') != grid or pair.get('role') not in ('input', 'output')
                or not _point(pair.get('machine_position')) or not pair.get('item')
                or pair.get('arm_status') != 'no_power' or pair.get('status') != 'no_power'):
            continue
        flow = (sample.get('grids') or {}).get(grid, {})
        if any(flow.get(k) != 0 for k in ('satisfaction', 'generation_w', 'storage_discharge_w')):
            continue
        yield dict(unit=units[1], pole=units[0], anchor=point, grid=grid, item=pair['item'],
                   status='no_power', machine_pair=pair)


def stranded_bridges(sample, pending, *, arm_targets=None):
    """One endpoint per verified dead grid. Never turn low satisfaction into a hookup."""
    by_grid = {}
    loads = list(sample.get('bridge_loads') or ())
    if arm_targets:
        loads.extend(_paired_loads(sample, pending, arm_targets))
    for row in loads:
        point = _point(row.get('anchor'))
        unit, pole = row.get('unit'), row.get('pole')
        grid_id = row.get('grid')
        grid = (sample.get('grids') or {}).get(grid_id, {})
        if (point not in pending or type(unit) is not int or type(pole) is not int
                or not grid_id or not row.get('item') or row.get('status') != 'no_power'
                or grid.get('has_generation') is not False or grid.get('available_generation_w') != 0
                or grid.get('delivered_load_w') != 0 or not (grid.get('requested_load_w') or 0) > 0):
            continue
        waiting = pending[point]
        bridge = by_grid.setdefault(grid_id, {'point': point, 'item': row['item'], 'pole': pole,
                                              'receipt': waiting, 'units': set()})
        if (bridge['point'], bridge['pole']) == (point, pole):
            bridge['units'].add(unit)
            if 'machine_pair' in row:
                bridge['machine_pair'] = row['machine_pair']
    return by_grid
