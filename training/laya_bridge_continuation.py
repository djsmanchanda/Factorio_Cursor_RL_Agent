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


def stranded_bridges(sample, pending):
    """One endpoint per verified dead grid. Never turn low satisfaction into a hookup."""
    by_grid = {}
    for row in sample.get('bridge_loads') or ():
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
    return by_grid
