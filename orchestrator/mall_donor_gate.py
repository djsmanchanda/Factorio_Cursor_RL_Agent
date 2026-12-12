# Path: orchestrator/mall_donor_gate.py | Purpose: Bind an inherited stop condition to the loan that temporarily replaces it.
"""A loan tag locates a receipt. Only the guarded, acknowledged machine action proves the limit."""
from dataclasses import replace

import math

from orchestrator import live_base, mall_control
from orchestrator.configuration_preconditions import mall_configuration_guard
from orchestrator.mall_bootstrap import bootstrap_loan_rows_lua, parse_bootstrap_loan_group, parse_bootstrap_loan_record
from planners.mall_layout import recipe_group_name


def _limit(gate, item):
    if not isinstance(gate, dict):
        return None
    n = gate.get('constant')
    if type(n) is int and 0 < n < 2**31 and gate == {'signal': item, 'constant': n, 'comparator': '<'}:
        return n
    return None


def _journal(bridge, surface, force):
    journal = getattr(bridge, 'operation_invocations', None)
    if ((surface, force) == ('nauvis', 'player') and journal is not None
            and journal.episode_id == getattr(bridge, 'episode_id', None)
            and journal.directory.parent == getattr(bridge, 'script_output', None)):
        return journal
    return None


def _owned_groups(loan, groups):
    own = {recipe_group_name(loan.original_recipe), recipe_group_name(loan.original_recipe, loan.side)}
    return (isinstance(groups, list) and all(isinstance(g, str) and g for g in groups)
            and len(set(groups)) == len(groups) and len(own.intersection(groups)) == 1
            and not any(g.startswith('mall-bootstrap:') for g in groups))


def bind_donor(client, bridge, surface, force, loan, reference_point, anchors):
    """Stamp only the first handoff. No gate is inferred from stock, coordinates, or a twin."""
    journal = _journal(bridge, surface, force)
    if not journal or not reference_point or not loan.proposed or loan.current_recipe != loan.original_recipe:
        raise ValueError('no scoped donor proposal')
    cells = mall_control.observe_cells(client, bridge.script_output, surface, force, reference_point, anchors)
    matches = [c for c in cells if tuple(c['position']) == loan.machine_position]
    if len(matches) != 1:
        raise ValueError('ambiguous donor')
    cell, = matches
    gate = cell.get('gate')
    unit, requester = cell.get('unit_number'), cell.get('requester_unit_number')
    owner = 'paired_mall_' + loan.original_recipe
    if (cell.get('surface') != surface or cell.get('force') != force or cell.get('side') != loan.side
            or cell.get('entity') != loan.machine_name or cell.get('recipe') != loan.original_recipe
            or tuple(cell['requester_position']) != loan.requester_position or cell.get('owner') != owner
            or cell.get('reservation_owners') != [owner] or cell.get('standing') is not True
            or cell.get('anchor') is not False or cell.get('loaned') is not False
            or cell.get('circuit_enabled') is not False or not _owned_groups(loan, cell.get('groups'))
            or any(type(n) is not int or n <= 0 for n in (unit, requester)) or unit == requester
            or (loan.proposed_outlet and loan.proposed_outlet[:2] != (unit, requester))
            or (gate is not False and _limit(gate, loan.original_recipe) is None)):
        raise ValueError('no verified standing donor condition')
    if gate is False:
        return loan, None  # Genuinely ungated: retain the existing restoration policy.
    ref = journal.next_submission_ref()
    if not ref:
        raise ValueError('donor borrow requires a selected invocation')
    guard = mall_configuration_guard(unit, loan.original_recipe, gate, False, loan.requester_position,
                                     requester, sorted(cell['groups']))
    return replace(loan, donor_receipt=ref), guard


def guarded_borrowers(client, surface, force):
    """Read both active and releasing sides. This only withholds writes; it cannot authorize one."""
    if (surface, force) != ('nauvis', 'player'):
        raise ValueError('Wrong mall scope')
    # The ordinary loan reader accepts an empty response. For maintenance,
    # lost replies and failed requester scans must not mean "no borrowers".
    lua = (
        "local s,f=game.surfaces.nauvis,game.forces.player;"
        + bootstrap_loan_rows_lua(require_sections=True)
        + "rcon.print(helpers.table_to_json{surface=s.name,surface_index=s.index,force=f.name,"
          "force_index=f.index,tick=game.tick,count=#loans,rows=table.concat(loans,';')})"
    )
    data = live_base._diagnostic_json(live_base.run_silent_command(client, lua))
    live_base._validate_query_scope(data, surface, force)
    rows = data['rows'].split(';') if data['rows'] != '' else []
    if type(data['count']) is not int or len(rows) != data['count']:
        raise ValueError('Incomplete requester census')
    guarded = {}
    for row in rows:
        if row.count('|') != 6 or not row.startswith('mall-bootstrap:'):
            raise ValueError('Malformed requester row')
        if '~g' not in row:
            continue
        loan = parse_bootstrap_loan_record(row)
        if (loan is None or not loan.donor_receipt or loan.machine_position in guarded
                or any(not math.isfinite(x) for x in loan.machine_position)
                or not loan.machine_unit or not loan.requester_unit):
            raise ValueError('Ambiguous guarded borrower')
        guarded[loan.machine_position] = loan
    return data['tick'], guarded


def original_limit(bridge, surface, force, loan):
    """Reopen the original receipt after any number of steps, even after a controller restart."""
    journal = _journal(bridge, surface, force)
    if (not journal or not loan.donor_receipt or not loan.live_group.endswith('~g' + loan.donor_receipt)
            or loan.proposed or loan.original_recipe == loan.target_item or not loan.step_recipe
            or any(type(n) is not int or n <= 0 for n in (loan.machine_unit, loan.requester_unit))
            or loan.current_recipe not in ({'-', loan.original_recipe, loan.step_recipe} if loan.releasing
                                           else {loan.step_recipe})):
        return None
    identity = (loan.original_recipe, loan.target_item, loan.target_count, loan.production_target, loan.side)
    active = parse_bootstrap_loan_group(loan.live_group)
    if not active or active[:6] != (*identity, loan.step_recipe):
        return None
    plan = journal.acknowledged_submission(loan.donor_receipt)
    if not plan or plan['surface'] != surface or plan['force'] != force or len(plan['phases']) != 1:
        return None
    phase, = plan['phases']
    if len(phase['actions']) != 3:
        return None
    machine, chest, provider = phase['actions']
    for action, name, point in ((machine, loan.machine_name, loan.machine_position),
                                (chest, 'requester-chest', loan.requester_position),
                                (provider, 'passive-provider-chest', loan.provider_position)):
        if (action.get('action_type') != 'configure_entity' or action.get('entity') != name
                or action.get('position') != dict(zip(('x', 'y'), point))):
            return None
    sections = chest.get('logistic_sections') or []
    if not isinstance(sections, list) or len(sections) != 1 or not isinstance(sections[0], dict):
        return None
    tag = sections[0].get('group', '')
    parsed = parse_bootstrap_loan_group(tag) if isinstance(tag, str) else None
    guard = machine.get('configuration_preconditions') or {}
    requester = guard.get('requester') if isinstance(guard, dict) else None
    if (not parsed or not parsed[5] or not tag.endswith('~g' + loan.donor_receipt)
            or parsed[:5] != identity or not isinstance(requester, dict) or requester.get('entity') != 'requester-chest'
            or active[7] < parsed[7]
            or parsed[5] != machine.get('recipe') or phase['name'] != 'bootstrap_loan_' + parsed[5]
            or guard.get('unit_number') != loan.machine_unit or guard.get('recipe') != loan.original_recipe
            or guard.get('circuit_enabled') is not False or requester.get('unit_number') != loan.requester_unit
            or requester.get('position') != chest['position'] or not _owned_groups(loan, requester.get('groups'))):
        return None
    return _limit(guard.get('logistic_condition'), loan.original_recipe)


def restored(client, surface, force, loan, machine, target):
    """Do not discard the durable loan marker until the exact restored gate is visible."""
    from orchestrator.mall_construction import survey_mall_cell

    try:
        result = survey_mall_cell(client, surface, force, machine, loan.requester_position)
    except (OSError, ValueError, RuntimeError):
        return False
    cell, chest = result or ({}, {})
    groups = chest.get('groups', ())
    return (cell.get('unit_number') == loan.machine_unit and chest.get('unit_number') == loan.requester_unit
            and loan.live_group in groups and recipe_group_name(loan.original_recipe, loan.side) in groups
            and cell.get('recipe') == loan.original_recipe and cell.get('circuit_enabled') is False
            and _limit(cell.get('gate'), loan.original_recipe) == target)
