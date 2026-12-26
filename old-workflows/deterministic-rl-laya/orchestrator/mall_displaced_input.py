# Path: orchestrator/mall_displaced_input.py | Purpose: Price the input lost by retargeting a standing mall supplier.
"""An acknowledged belt row is not a second logistic supplier. Never count a neighbour's WIP."""
from dataclasses import asdict
import math

from orchestrator import dedicated_science, live_base, mall_control, operation_facts
from orchestrator.mall_bootstrap import next_bootstrap_step
from orchestrator.material_reservations import active_material_ledger
from planners.mall_layout import recipe_group_name
from planners.recipe_data import LINE_RECIPES


def _standing_group(loan, machines, output, force, reference):
    cells = mall_control.identify_cells(machines, mall_control.placement_entries(output), force, reference, ())
    if len(cells) != 1:
        return None
    cell, = cells
    item = loan.original_recipe
    owner = 'paired_mall_' + item
    own = {recipe_group_name(item), recipe_group_name(item, loan.side)}
    groups = [g for g in cell['groups'] if g in own]
    if (cell['owner'] == owner and cell['reservation_owners'] == [owner]
            and cell['standing'] and not cell['loaned'] and len(groups) == 1
            and cell['entity'] == loan.machine_name and cell['side'] == loan.side
            and tuple(cell['position']) == loan.machine_position
            and tuple(cell['requester_position']) == loan.requester_position
            and (cell['unit_number'], cell['requester_unit_number']) == loan.proposed_outlet[:2]):
        return groups[0]
    return None


def first_step(client, bridge, surface, force, loan, direct, *, counter, reference, usable, transferable,
               ledger, stock_scopes):
    """Only change a new, direct batch to its own donor recipe, never an existing loan or its credits."""
    item = loan.original_recipe
    if (not loan.proposed or loan.releasing or loan.step_recipe or loan.completed_step_targets
            or item != loan.current_recipe or item == loan.target_item or direct.recipe != loan.target_item
            or direct.target_count != loan.target_count or not loan.proposed_outlet):
        return direct
    spec = LINE_RECIPES[direct.recipe]
    inputs = dict(zip(spec['ingredients'], spec['amounts'], strict=True))
    if item not in inputs:
        return direct
    gross = math.ceil(inputs[item] * direct.crafts)
    facts = dict(donor=item, units=list(loan.proposed_outlet), direct=asdict(direct), required=gross,
                 original_usable=usable.get(item, 0))

    def result(reason, step=direct):
        operation_facts.record('mall_displaced_input', **facts, reason=reason, proposed=asdict(step))
        return step

    journal = getattr(bridge, 'operation_invocations', None)
    if (not getattr(journal, 'capturing_submissions', False) or not reference or transferable is None
            or ledger is None or ledger is not active_material_ledger() or type(counter) is not int
            or (ledger.surface, ledger.force) != (surface, force) or (surface, force) != ('nauvis', 'player')
            or ledger.episode_id != journal.episode_id or ledger.episode_id != getattr(bridge, 'episode_id', None)
            or journal.directory.parent != getattr(bridge, 'script_output', None)
            or ledger.path.parents[2] != bridge.script_output.parent
            or len(loan.proposed_outlet) != 4 or len(set(loan.proposed_outlet)) != 4
            or any(type(v) is not int or v <= 0 for v in loan.proposed_outlet)):
        return result('scope_unverified')
    try:
        belts = dedicated_science.belt_only_machines(bridge, item)
        if not belts:
            return result('no_belt_only_row')
        machines = [m for m in live_base.mall_gate_survey(client, surface, force) if m['recipe'] == item]
        if any((m['surface'], m['force']) != (surface, force) for m in machines):
            return result('scope_unverified')
        possible = [m for m in machines if (m['entity'], tuple(m['position'])) not in belts]
        facts.update(belt_machines=len(machines) - len(possible), non_belt_candidates=len(possible))
        if not facts['belt_machines'] or len(possible) != 1:
            return result('not_isolated')
        group = _standing_group(loan, possible, bridge.script_output, force, reference)
        if not group:
            return result('owner_unverified')
        cell = live_base.LoanCellIdentity(loan.machine_position, loan.requester_position, loan.provider_position,
                                          loan.machine_name, item, group, *loan.proposed_outlet[:3])
        reading = live_base.observe_loan_cell(client, surface, force, cell, counter, [item])
        if (not reading or (reading['machine_unit'], reading['requester_unit']) != loan.proposed_outlet[:2]
                or any(g.startswith('mall-bootstrap:') for g in reading['groups'])):
            return result('cell_unverified')
        row = reading['items'][item]
        facts.update(tick=reading['tick'], counter=counter, group=group, stock=row)
        physical = row['transferable']
        if physical != transferable.get(item, 0):
            return result('stock_changed')
        # Project the full stock vector, not just this item: competing projects have multi-item bills.
        free, protected = stock_scopes(client, surface, force, loan.target_item, transferable)
        available = min(free.get(item, 0), usable.get(item, 0))
        facts.update(owner_available=available, protected=protected.get(item, 0), ledger_revision=ledger.revision)
        if available >= gross:
            return result('transfer_bill_covered')
        # Do not guess a stop condition across networks or double-charge scheduled pickups.
        # Shared requester contents and inbound stacks belong to existing sections, not this new loan.
        if (not reading.get('network_id') or row.get('reachable') != physical or row['source_free'] != physical
                or row.get('incoming') is None or row['assembler_output'] or row['output_hand']):
            return result('flow_unverified')
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, IndexError):
        return result('observation_unverified')

    # Keep every other ingredient on the original planner view. A changed input may reveal a
    # deeper dependency. That is not authority to switch the donor to a third recipe.
    step = next_bootstrap_step(loan.target_item, loan.target_count, {**usable, item: available}, transferable)
    if step is None or step.recipe != item or step.target_count != physical + gross - available:
        return result('different_prerequisite')
    return result('make_displaced_input', step)
