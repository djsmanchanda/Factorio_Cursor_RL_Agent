# Path: orchestrator/mall_seed.py | Purpose: Price a finite, stock-fed compact startup without claiming a standing input source.
"""A requester window is another potential draw, not a substitute for the crafts owed."""
from __future__ import annotations

import math
from collections import Counter

from orchestrator import live_base, operation_facts
from orchestrator.material_reservations import active_material_ledger
from planners.mall_layout import recipe_group_requests, request_multiplier


def _priced(client, bridge, surface, force, item, project, target, spec, limit, headroom):
    ledger = active_material_ledger()
    journal = getattr(bridge, 'operation_invocations', None)
    claim = project.compact_cell
    if (ledger is None or not getattr(journal, 'capturing_submissions', False)
            or (surface, force) != ('nauvis', 'player') or (ledger.surface, ledger.force) != (surface, force)
            or ledger.episode_id != journal.episode_id or ledger.episode_id != getattr(bridge, 'episode_id', None)
            or journal.directory.parent != getattr(bridge, 'script_output', None)
            or project.project_id != 'paired_mall_' + item or project.target_item != item
            or ledger.projects.get(project.project_id) != project or not project.hold_until_producing
            or project.state != 'ready' or project.required != project.reserved or project.released_hardware
            or not claim or claim.dispatch_started or claim.demand_slot or claim.quad or claim.packed_quad
            or type(target) is not int or target <= 0 or item in project.required
            or (limit is not None and (type(limit) is not int or limit < 1))
            or spec.get('fluid_ingredients') or not spec.get('set_recipe', True)
            or spec['machine'] not in live_base.ASSEMBLER_TIERS):
        return None
    inputs = {r['name']: r['count'] for r in recipe_group_requests(spec['ingredients'], spec['amounts'])}
    if (len(inputs) != len(spec['ingredients']) or inputs != project.first_craft
            or any(project.required.get(k, 0) < v for k, v in inputs.items())):
        return None
    stock = live_base.transferable_items(client, surface, force)
    pending = live_base.pending_construction_items(client, surface, force)
    if any(type(n) is not int or n < 0 for counts in (stock, pending) for n in counts.values()):
        return None
    deficit = target - stock.get(item, 0)
    if deficit <= 0 or pending.get(item):
        return None
    amount = spec.get('product_amount', 1)
    if not amount or amount < 1 or not math.isfinite(amount):
        return None
    crafts = math.ceil(deficit / amount)
    window = min(limit or request_multiplier(spec['machine'], spec['craft_time']), math.ceil(crafts * (1 + headroom)))
    # Hardware and one craft are already in the claim. Price every remaining
    # craft plus a full refill of the bounded section, even at the output cap.
    required = Counter(project.required)
    required.update({k: v * (crafts - 1 + window) for k, v in inputs.items()})
    free = ledger.preview_allocatable_stock(
        {k: max(0, n - pending.get(k, 0)) for k, n in stock.items()}, claimant=project.project_id)
    if any(free.get(k, 0) < v for k, v in required.items()):
        return None
    return dict(item=item, owner=project.project_id, sequence=project.sequence, revision=project.revision,
                claim=claim.to_dict(), target=target, crafts=crafts, multiplier=window, required=dict(required))


def preview(client, bridge, surface, force, item, project, target, spec, limit, headroom):
    try:
        return _priced(client, bridge, surface, force, item, project, target, spec, limit, headroom)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, ArithmeticError):
        return None  # Never relax normal replenishment on an uncertain read.


def dispatch_check(args, expected, unbacked):
    """Re-price after coverage, ghost and hardware checks; do not authorize a changed half."""
    from orchestrator.autonomous_builder import ProductionPrerequisiteDeferred

    def check():
        current = preview(*args)
        operation_facts.record('funded_compact_seed', phase='dispatch', verified=current == expected,
                               unbacked=unbacked, **expected)
        if current != expected:
            raise ProductionPrerequisiteDeferred(
                'Finite compact startup bill changed before dispatch', code='compact_mall_allocation_changed',
                state='planned', details={'item': expected['item'], 'owner': expected['owner'],
                                          'reason': 'finite_input_bill_changed'})
    return check
