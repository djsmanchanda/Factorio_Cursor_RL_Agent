# Path: orchestrator/mall_construction.py | Purpose: Observe and finish the recipe phase of an owned submitted mall cell.
"""Resume selected construction, never infer ownership from an empty assembler."""
from __future__ import annotations

from collections import Counter
import copy

from orchestrator import live_base, mall_control
from orchestrator.configuration_preconditions import (
    mall_configuration_guard, supports_configuration_preconditions, supports_guarded_configuration,
    supports_unconfigured_recipe_preconditions,
)
from orchestrator.material_reservations import active_material_ledger, plan_material_bill
from orchestrator.mall_bootstrap import parse_bootstrap_loan_group
from orchestrator.mall_builder import (
    cell_substation, compact_cell_machine_positions, compact_cell_reserved_tiles, locate_mall_cell,
    mall_grid_reserved_tiles, _configure_built_mall_recipes, require_mall_gate_coverage,
)
from orchestrator.operation_invocations import acknowledged_layout, plan_sha256
from planners.mall_layout import recipe_group_name
from planners.stock_gating import gate_matches


def _position(action):
    return tuple(action['position'][axis] for axis in ('x', 'y'))


def _acknowledged(entry):
    report = entry.get('report') or {}
    return (isinstance(report, dict) and report.get('ok') is True and type(report.get('tick')) is int
            and all(type(report.get(key)) is int and report[key] == 0
                    for key in ('failed_placements', 'recipe_failures')))


def _pipe_claim_history(invocations, project):
    """Latest acknowledged placement and recipe change at the original slot."""
    claim = project.compact_cell
    (position,) = compact_cell_machine_positions(claim.allocation)
    owner_phase = 'paired_mall_' + project.target_item
    placement = transfer = None
    for entry in invocations.returned_plans():
        for phase in entry['plan']['phases']:
            for action in phase['actions']:
                if 'position' not in action or _position(action) != position:
                    continue
                kind = action['action_type']
                places = kind in {'place_entity', 'place_ghost', 'remove_entity'}
                changes_recipe = kind == 'configure_entity' and ('recipe' in action or 'release_cell' in action)
                if not (places or changes_recipe):
                    continue
                report = entry.get('report')
                if not isinstance(report, dict) or type(report.get('tick')) is not int:
                    return None, None
                tick = report['tick']
                previous = placement if places else transfer
                if previous is not None and tick == previous[0]:
                    return None, None
                if previous is None or tick > previous[0]:
                    if places:
                        placement = tick, entry, phase, action
                    else:
                        transfer = tick, entry, phase, action
    if (placement is None or not _acknowledged(placement[1]) or placement[2]['name'] != owner_phase
            or placement[3]['action_type'] not in {'place_entity', 'place_ghost'}
            or placement[3]['entity'] not in live_base.ASSEMBLER_TIERS):
        return None, None
    return placement, transfer


def _pipe_claim_identity(invocations, surface, force, project, placement):
    tick, entry, _, _ = placement
    return {'episode_id': invocations.episode_id, 'scope': {'surface': surface, 'force': force},
            'project_id': project.project_id, 'project_sequence': project.sequence,
            'target_item': project.target_item, 'compact_cell': project.compact_cell.to_dict(),
            'placement': {'operation_id': entry['operation_id'], 'submission': entry['submission'], 'tick': tick}}


def survey_mall_cell(client, surface, force, machine, requester, **survey_options):
    position = _position(machine)
    cells = live_base.mall_gate_survey(client, surface, force, position=position, **survey_options)
    matches = [cell for cell in cells if tuple(cell['position']) == position
               and cell['entity'] == machine['entity'] and cell['surface'] == surface and cell['force'] == force
               and type(cell['unit_number']) is int and cell['unit_number'] > 0]
    if len(matches) != 1:
        return None
    cell, = matches
    chests = [{**chest, 'groups': [] if chest['groups'] == {} else chest['groups']}
              for chest in cell['requesters'] if tuple(chest['position']) == requester
              and chest['force'] == force and type(chest['unit_number']) is int and chest['unit_number'] > 0
              and (chest['groups'] == {} or isinstance(chest['groups'], list)
                   and all(isinstance(group, str) and group for group in chest['groups']))]
    if len(chests) != 1:
        return None
    return cell, chests[0]


def _managed_paired_project(bridge, surface, force, item):
    invocations = getattr(bridge, 'operation_invocations', None)
    ledger = active_material_ledger()
    if (not getattr(invocations, 'capturing_submissions', False)
            or (surface, force) != ('nauvis', 'player') or ledger is None
            or ledger.episode_id != invocations.episode_id):
        return None
    owner = 'paired_mall_' + item
    project = ledger.projects.get(owner)
    if (project is None or project.target_item != item or not ledger.project_is_active(owner)
            or project.compact_cell is None or project.compact_cell.quad or project.compact_cell.packed_quad):
        return None
    return project


def managed_paired_claim(client, bridge, surface, force, item, owner, allocation):
    project = _managed_paired_project(bridge, surface, force, item)
    if (project is None or project.project_id != owner or project.compact_cell.allocation != allocation
            or not supports_unconfigured_recipe_preconditions(client)
            or not supports_guarded_configuration(client, 'container_configuration_preconditions')):
        return None
    return {'owner': owner, 'sequence': project.sequence}


def paid_hardware_plan(invocations, ledger, project, surface, force, catalog_plan):
    """Use the actual lowered submission if the paired cell bought a different assembler tier."""
    owner, claim = project.project_id, project.compact_cell
    if (ledger.projects.get(owner) is not project or project.state != 'constructing'
            or not project.hold_until_producing or not ledger.project_is_active(owner)
            or not claim or not claim.dispatch_started or claim.quad or claim.packed_quad
            or (ledger.surface, ledger.force) != (surface, force) or ledger.episode_id != invocations.episode_id
            or ledger.path.parents[2] != invocations.directory.parents[1]):
        return None
    # An assembler can itself be a recipe ingredient. Only the hardware counts.
    hardware = Counter(project.full_bill)
    hardware.subtract(project.first_craft)
    tiers = [name for name in live_base.ASSEMBLER_TIERS if hardware[name]]
    if (any(n < 0 for n in hardware.values()) or len(tiers) != 1 or hardware[tiers[0]] != 1):
        return None
    tier, = tiers
    if plan_material_bill(catalog_plan).get(tier) == 1:
        return catalog_plan
    # An owner name alone can be reused. Don't guess between submissions or
    # credit a different side, an old bill, or a placement with no ACK.
    if owner != 'paired_mall_' + project.target_item:
        return None
    matches = [e for e in invocations.returned_plans(phase_prefixes=(owner,))
               if e.get('paired_mall', {}).get('owner') == owner
               and e['paired_mall']['sequence'] == project.sequence]
    if len(matches) != 1 or not acknowledged_layout(matches[0]['report']):
        return None
    plan = matches[0]['plan']
    if ((plan['surface'], plan['force']) != (surface, force) or len(plan['phases']) != 1
            or plan['phases'][0]['name'] != owner or plan_material_bill(plan) != dict(+hardware)):
        return None
    machines = [a for a in plan['phases'][0]['actions'] if a.get('entity') in live_base.ASSEMBLER_TIERS]
    if (len(machines) != 1 or machines[0]['action_type'] != 'place_ghost' or machines[0]['entity'] != tier
            or (_position(machines[0]),) != compact_cell_machine_positions(claim.allocation)):
        return None
    return plan


def _paired_mall_wait(owner, reason):
    from orchestrator.construction_coverage import StuckError

    return StuckError(f'{owner}: owned paired mall commissioning needs readback ({reason})',
                      code='owned_mall_resume_wait', classification='intended_difficulty',
                      state='constructing', details={'owner': owner, 'reason': reason})


def _commissioning_guard(client, surface, force, machine, requester, side, gate):
    observation = survey_mall_cell(client, surface, force, machine, _position(requester),
                                   include_unconfigured=True)
    if observation is None:
        return None
    cell, chest = observation
    if (cell['recipe'] != '' or cell.get('gate') != gate or cell.get('circuit_enabled') is not False
            or any(g.startswith('mall-bootstrap:') for g in chest['groups'])
            or any(g.startswith('mall:') and g.endswith(':' + side)
                   and g != requester['logistic_sections'][0]['group'] for g in chest['groups'])):
        return None
    return mall_configuration_guard(cell['unit_number'], cell['recipe'], cell.get('gate', False),
                                    cell['circuit_enabled'], chest['position'], chest['unit_number'],
                                    sorted(chest['groups']))


def _commissioning_groups(groups, side):
    """The opposite half can add or retire its standing section on the same chest."""
    sibling = 'right' if side == 'left' else 'left'
    return [group for group in groups if not (group.startswith('mall:') and group.endswith(':' + sibling))]


def resume_managed_paired_mall(client, bridge, surface, force, item, reference_point, bring_stage_up, emit):
    """Finish this reserved half from the lowered plan and its deferred settings."""
    project = _managed_paired_project(bridge, surface, force, item)
    if project is None or not project.compact_cell.dispatch_started:
        return None
    from orchestrator.construction_coverage import _await_bot_built_infrastructure, _submit

    owner = project.project_id
    origin, side = project.compact_cell.allocation
    (position,) = compact_cell_machine_positions(project.compact_cell.allocation)
    invocations = bridge.operation_invocations
    matches = []
    steps = {}
    for entry in invocations.returned_plans(phase_prefixes=(owner, 'paired_mall_supports_', 'paired_mall_recipe_')):
        for phase in entry['plan']['phases']:
            if phase['name'].startswith(('paired_mall_supports_', 'paired_mall_recipe_')):
                steps.setdefault(phase['name'], []).append(entry)
            mall = entry.get('paired_mall')
            if (mall and mall['owner'] == owner and mall['sequence'] == project.sequence
                    and phase['name'] == owner and any(a['entity'] in live_base.ASSEMBLER_TIERS
                                                       and _position(a) == position for a in phase['actions'])):
                matches.append((entry, phase, mall))
    if not matches:
        return None
    acknowledged = [match for match in matches if _acknowledged(match[0])]
    if not acknowledged:
        raise _paired_mall_wait(owner, 'placement_unacknowledged')
    entry, phase, mall = max(acknowledged, key=lambda match: match[0]['report']['tick'])
    tag = f"{entry['operation_id']}_{entry['submission']}"
    supports_name, recipe_name = ('paired_mall_supports_' + tag, 'paired_mall_recipe_' + tag)
    recipe_steps = steps.get(recipe_name, [])
    if recipe_steps:
        if len(recipe_steps) == 1 and _acknowledged(recipe_steps[0]):
            return None
        raise _paired_mall_wait(owner, 'recipe_configuration_unverified')
    support_steps = steps.get(supports_name, [])
    if support_steps and (len(support_steps) != 1 or not _acknowledged(support_steps[0])):
        raise _paired_mall_wait(owner, 'support_configuration_unverified')

    plan = entry['plan']
    (machine,) = [a for a in phase['actions'] if a['entity'] in live_base.ASSEMBLER_TIERS]
    requester, provider = copy.deepcopy(mall['settings'])
    gate = machine.get('logistic_condition', False)
    placements = tuple((a['entity'], _position(a)) for a in phase['actions'])
    if any((a['entity'], _position(a)) not in placements for a in (requester, provider)):
        raise _paired_mall_wait(owner, 'settings_targets_changed')
    states = live_base.construction_entity_states(client, surface, force, placements)
    if 'unplaced' in states.values():
        raise _paired_mall_wait(owner, 'hardware_missing')
    if 'pending' in states.values():
        submitted_hash = plan_sha256(plan)
        _await_bot_built_infrastructure(client, surface, force, placements, emit, owner=owner,
                                       plan_hash=mall['selected_plan_sha256'], submitted_hash=submitted_hash,
                                       yield_while_pending=True)
    if (not supports_unconfigured_recipe_preconditions(client)
            or not supports_guarded_configuration(client, 'container_configuration_preconditions')):
        raise _paired_mall_wait(owner, 'configuration_guards_unavailable')

    group = requester['logistic_sections'][0]['group']
    guard = _commissioning_guard(client, surface, force, machine, requester, side, gate)
    if guard is None:
        raise _paired_mall_wait(owner, 'assembler_or_requester_changed')
    provider_health = live_base.plan_entity_health(client, surface, force, {
        'phases': [{'actions': [provider]}],
    })['entities'][0]
    provider_unit = provider_health.get('unit')
    if not provider_health.get('found') or type(provider_unit) is not int or provider_unit <= 0:
        raise _paired_mall_wait(owner, 'provider_changed')
    units = [guard['requester']['unit_number'], provider_unit]
    groups = guard['requester']['groups']
    if support_steps:
        support_entry = support_steps[0]
        configured = support_entry['plan']['phases'][0]['actions']
        commissioning = support_entry.get('paired_mall_commissioning') or {}
        if ([a['configuration_preconditions']['unit_number'] for a in configured] != units or group not in groups
                or commissioning.get('machine_unit') != guard['unit_number']
                or _commissioning_groups(commissioning['groups'], side) != _commissioning_groups(groups, side)):
            raise _paired_mall_wait(owner, 'configured_supports_changed')
        # Use the full current group set for the native guard at recipe dispatch.
        expected_groups = groups
    else:
        if group in groups:
            raise _paired_mall_wait(owner, 'requester_group_already_owned')
        for action, unit in zip((requester, provider), units, strict=True):
            action['configuration_preconditions'] = {'unit_number': unit}
        settings_plan = {'surface': surface, 'force': force, 'phases': [
            {'name': supports_name, 'actions': [requester, provider]},
        ]}
        expected_groups = sorted([g for g in groups if g not in requester.get('clear_logistic_groups', [])] + [group])
        with invocations.capture_paired_mall(settings_plan, paired_mall_commissioning={
                'machine_unit': guard['unit_number'], 'groups': expected_groups}):
            report = _submit(client, bridge, surface, settings_plan, owner + '_configure', emit)
        if not acknowledged_layout(report):
            raise _paired_mall_wait(owner, 'support_configuration_unverified')
    expected = copy.deepcopy(guard)
    expected['requester']['groups'] = expected_groups
    stage_area = ((origin[0] - 2, origin[1]), (origin[0] + 12, origin[1] + 7))
    substation = next((_position(a) for a in phase['actions'] if a['entity'] == 'substation'),
                      cell_substation(reference_point, origin))
    reserved_tiles = compact_cell_reserved_tiles(plan, reference_point, origin) | mall_grid_reserved_tiles(reference_point)
    bring_stage_up(client, bridge, surface, force, f'compact mall for {item}', origin, stage_area,
                   substation, [position], emit,
                   logistic_chest_positions=[*(tuple(p) for p in mall['prerequisites']),
                                            _position(requester), _position(provider)],
                   reserved_tiles=reserved_tiles)
    if _commissioning_guard(client, surface, force, machine, requester, side, gate) != expected:
        raise _paired_mall_wait(owner, 'commissioning_guard_changed')
    expected['provider'] = {'position': provider['position'], 'unit_number': provider_unit}
    report = _configure_built_mall_recipes(client, bridge, surface, force, item, machine['entity'], [position],
                                           gate['constant'] if gate else None, emit,
                                           preconditions={position: expected}, phase_name=recipe_name,
                                           repair_reserved_tiles=reserved_tiles)
    if not acknowledged_layout(report):
        raise _paired_mall_wait(owner, 'recipe_configuration_unverified')
    return _position(provider)


def guard_pipe_promotion(client, invocations, surface, force, project, loan, plan):
    """Bind the existing promotion action to queried units before native dispatch."""
    try:
        if (surface, force) != ('nauvis', 'player') or not supports_configuration_preconditions(client):
            return None
        placement, _ = _pipe_claim_history(invocations, project)
        if placement is None:
            return None
        phase, = plan['phases']
        requester, machine, provider = phase['actions']
        if (machine['entity'] != placement[3]['entity'] or _position(machine) != loan.machine_position
                or _position(requester) != loan.requester_position):
            return None
        observation = survey_mall_cell(client, surface, force, machine, loan.requester_position)
        if observation is None:
            return None
        cell, chest = observation
        if (cell['recipe'] != loan.current_recipe or cell.get('gate') is None
                or type(cell['circuit_enabled']) is not bool):
            return None
        groups = chest['groups']
        if loan.proposed:
            original_groups = {recipe_group_name(loan.original_recipe), recipe_group_name(loan.original_recipe, loan.side)}
            if (not original_groups.intersection(groups)
                    or any(group.startswith('mall-bootstrap:') for group in groups)):
                return None
        elif loan.live_group not in groups:
            return None
        identity = _pipe_claim_identity(invocations, surface, force, project, placement)
        guard = mall_configuration_guard(cell['unit_number'], cell['recipe'], cell['gate'],
                                         cell['circuit_enabled'], chest['position'], chest['unit_number'],
                                         sorted(groups))
    except (KeyError, TypeError, ValueError, RuntimeError, OSError):
        return None
    # The native executor rechecks each action immediately before applying it.
    # Check the old requester groups before the following action changes them.
    phase['actions'] = [{**machine, 'configuration_preconditions': guard}, requester, provider]
    return identity


def pipe_transfer_readback(client, invocations, surface, force, project):
    """Prove a dispatched paired cell was permanently transferred to pipe."""
    claim = project.compact_cell
    if (invocations is None or (surface, force) != ('nauvis', 'player')
            or claim is None or claim.quad or claim.packed_quad or not claim.dispatch_started or not project.target_item):
        return None
    (position,) = compact_cell_machine_positions(claim.allocation)
    (x, y), side = claim.allocation
    requester = (x + 4.5, y + 1.5)
    group = recipe_group_name('pipe', side)
    try:
        placement, transfer = _pipe_claim_history(invocations, project)
        if not placement or not transfer or placement[0] >= transfer[0] or not _acknowledged(transfer[1]):
            return None
        _, _, original_phase, original_machine = placement
        tick, entry, phase, machine = transfer
        if (phase['name'] != 'promote_bootstrap_loan_pipe' or machine.get('recipe') != 'pipe'
                or machine['entity'] != original_machine['entity']):
            return None
        identity = _pipe_claim_identity(invocations, surface, force, project, placement)
        if entry.get('pipe_transfer') != {'claim': identity, 'plan_sha256': plan_sha256(entry['plan'])}:
            return None
        guard = machine['configuration_preconditions']
        if (_position(guard['requester']) != requester
                or type(guard['unit_number']) is not int or guard['unit_number'] <= 0
                or type(guard['requester']['unit_number']) is not int or guard['requester']['unit_number'] <= 0):
            return None
        if not any(a.get('entity') == 'requester-chest' and _position(a) == requester
                   and any(s.get('group') == group for s in a.get('logistic_sections', []))
                   and any((tag := parse_bootstrap_loan_group(g)) is not None
                           and (tag[0], tag[1], tag[4]) == (project.target_item, 'pipe', side)
                           for g in a.get('clear_logistic_groups', []))
                   for a in phase['actions']):
            return None
        construction = live_base.plan_construction_status(client, surface, force, {'phases': [original_phase]})
        if (not construction['required'] or construction['required'] != construction['installed']
                or construction['pending'] or construction['unplaced']):
            return None
        observation = survey_mall_cell(client, surface, force, machine, requester)
        if observation is None:
            return None
        cell, chest = observation
        loans = [parse_bootstrap_loan_group(g) for g in chest['groups'] if g.startswith('mall-bootstrap:')]
        if (cell['recipe'] == 'pipe' and cell['unit_number'] == guard['unit_number']
                and chest['unit_number'] == guard['requester']['unit_number']
                and group in chest['groups'] and all(tag is not None and tag[4] != side for tag in loans)):
            return {'claim': identity, 'operation_id': entry['operation_id'], 'submission': entry['submission'],
                    'promotion_tick': tick, 'promotion_plan_sha256': entry['pipe_transfer']['plan_sha256'],
                    'machine_position': list(position), 'requester_position': list(requester),
                    'unit_number': cell['unit_number'], 'requester_unit_number': chest['unit_number']}
    except (KeyError, TypeError, ValueError, RuntimeError, OSError):
        return None
    return None


def selected_cells(invocations, reference_point):
    """Read mixed selected plans even when their enclosing operation returned a shortage.

    An acknowledged later recipe/loan configuration closes this construction
    phase permanently. A finite release cannot resurrect an old empty-cell claim.
    """
    entries = [e for e in invocations.returned_plans() if _acknowledged(e)]
    configured = {}
    for entry in entries:
        for phase in entry['plan']['phases']:
            for action in phase['actions']:
                if action.get('action_type') == 'configure_entity' and (
                        'recipe' in action or 'release_cell' in action):
                    pos = _position(action)
                    configured[pos] = max(configured.get(pos, -1), entry['report']['tick'])
    result = {}
    for entry in entries:
        for phase in entry['plan']['phases']:
            if not phase['name'].startswith('paired_mall_'):
                continue
            item = phase['name'][len('paired_mall_'):]
            machines = [a for a in phase['actions'] if a.get('entity') in live_base.ASSEMBLER_TIERS
                        and a.get('action_type') in {'place_ghost', 'place_entity'} and 'recipe' not in a]
            if len(machines) != 1:
                continue
            machine, = machines
            pos = _position(machine)
            located = locate_mall_cell(pos, reference_point)
            if located is None or configured.get(pos, -1) >= entry['report']['tick']:
                continue
            origin, side = located
            requester = (origin[0] + 4.5, origin[1] + 1.5)
            provider = (requester[0], requester[1] + (-1 if side == 'left' else 1))
            group = f'mall:{item}:{side}'
            if not any(a.get('entity') == 'requester-chest' and _position(a) == requester
                       and any(s.get('group') == group for s in a.get('logistic_sections', []))
                       for a in phase['actions']):
                continue
            if not any(a.get('entity') == 'passive-provider-chest' and _position(a) == provider
                       for a in phase['actions']):
                continue
            gate = machine.get('logistic_condition', False)
            if gate is not False and (not isinstance(gate, dict)
                                     or not gate_matches(gate, item, gate.get('constant'))):
                continue
            hardware = {'surface': 'nauvis', 'force': 'player', 'phases': [{'name': phase['name'], 'actions': [
                {'action_type': 'place_ghost', 'entity': a['entity'], 'position': copy.deepcopy(a['position'])}
                for a in phase['actions'] if 'entity' in a]}]}
            candidate = {'claim': f"{entry['operation_id']}:{entry['submission']}",
                         'item': item, 'position': list(pos), 'machine': machine['entity'],
                         'requester_position': list(requester), 'provider_position': list(provider),
                         'group': group, 'side': side, 'gate': gate, 'hardware': hardware,
                         'submitted_tick': entry['report']['tick']}
            if pos not in result or candidate['submitted_tick'] > result[pos]['submitted_tick']:
                result[pos] = candidate
    return list(result.values())


def observe(client, invocations, reference_point, *, item=None):
    """Selected intent plus current ownership, construction and loan facts; unknown stays explicit."""
    selected = selected_cells(invocations, reference_point)
    if item is not None:
        selected = [c for c in selected if c['item'] == item]
    if not selected:
        return []
    from orchestrator.mall_bootstrap import active_bootstrap_loans
    try:
        cells = mall_control.observe_cells(client, invocations.directory.parent, 'nauvis', 'player',
                                           reference_point, (), intents={tuple(c['position']): c['item']
                                                                        for c in selected})
        loans = active_bootstrap_loans(client, 'nauvis', 'player')
    except Exception:
        cells, loans = None, None
    facts = []
    for intent in selected:
        fact = {k: copy.deepcopy(v) for k, v in intent.items() if k != 'hardware'}
        fact.update(reason='observation_unknown', construction=None, guard=None)
        cell = next((c for c in cells or [] if c['position'] == intent['position']), None)
        if cells is not None and loans is not None:
            if cell is None or cell['entity'] != intent['machine']:
                fact['reason'] = 'machine_missing_or_changed'
            elif cell['recipe']:
                continue
            elif (cell.get('owner') != f"paired_mall_{intent['item']}" or not cell.get('standing')
                  or intent['group'] not in cell['groups'] or cell.get('loaned')
                  or any(g.endswith(':' + intent['side']) and g != intent['group'] for g in cell['groups'])
                  or any(list(l.requester_position) == intent['requester_position'] for l in loans)):
                fact['reason'] = 'ownership_or_loan_changed'
            elif cell.get('circuit_enabled') is not False or cell.get('gate') != intent['gate']:
                fact['reason'] = 'configuration_changed'
            else:
                try:
                    survey = live_base.plan_construction_status(client, 'nauvis', 'player', intent['hardware'])
                    for key in ('required', 'installed', 'pending', 'unplaced'):
                        if not isinstance(survey[key], dict) or any(
                                type(n) is not int or n < 0 for n in survey[key].values()):
                            raise ValueError('invalid construction survey')
                    names = set().union(*(survey[k] for k in ('required', 'installed', 'pending', 'unplaced')))
                    if any(survey['required'].get(name, 0) != sum(survey[k].get(name, 0)
                            for k in ('installed', 'pending', 'unplaced')) for name in names):
                        raise ValueError('inconsistent construction survey')
                    required, installed, pending, missing = (sum(survey[k].values())
                        for k in ('required', 'installed', 'pending', 'unplaced'))
                    if not required or required != installed + pending + missing:
                        raise ValueError('incomplete construction survey')
                    guard = mall_configuration_guard(
                        cell['unit_number'], cell['recipe'], cell.get('gate', False), cell['circuit_enabled'],
                        cell['requester_position'], cell['requester_unit_number'], cell['groups'],
                    )
                    fact.update(construction=survey, guard=guard)
                    fact['reason'] = ('support_missing' if missing else 'construction_pending' if pending else 'ready')
                    if fact['reason'] == 'ready' and intent['gate']:
                        networks = live_base.logistic_networks_covering(
                            client, 'nauvis', 'player', [tuple(intent['position'])])
                        if networks == (None,):
                            fact['reason'] = 'gate_coverage_missing'
                except Exception:
                    fact['reason'] = 'construction_unknown'
        facts.append(fact)
    return facts


def options(economics):
    if (economics or {}).get('owned_mall_resume_guarded') is not True:
        return []
    return [{'option_id': 'op.resume_mall_cell.' + f['claim'], 'family': 'resume_mall_cell',
             'product': f['item'], 'need_id': 'stock:' + f['item'],
             'summary': 'finish owned ' + f['item'] + ' cell configuration',
             'params': {'item': f['item'], 'claim': f['claim'], 'expected': f['guard']},
             'features': {'owned_configuration_pending': True}, 'bill': {}}
            for f in (economics or {}).get('pending_mall_cells') or [] if f['reason'] == 'ready']


def resume(client, bridge, invocations, reference_point, emit, *, item, claim, expected):
    """Reobserve the selected claim, then let the executor guard exact identities atomically."""
    evidence = {'configured': False, 'claim': claim}
    fact = next((f for f in observe(client, invocations, reference_point, item=item)
                 if f['item'] == item and f['claim'] == claim), None)
    if fact is None or fact['reason'] != 'ready' or fact['guard'] != expected:
        return {'ok': False, 'code': 'owned_mall_resume_changed', 'state': 'planned', **evidence}
    if not supports_unconfigured_recipe_preconditions(client):
        return {'ok': False, 'code': 'owned_mall_resume_guard_unavailable', 'state': 'planned', **evidence}
    from orchestrator.construction_coverage import StuckError
    try:
        _configure_built_mall_recipes(client, bridge, 'nauvis', 'player', item, fact['machine'],
                                    [tuple(fact['position'])],
                                    fact['gate']['constant'] if fact['gate'] else None, emit,
                                    preconditions={tuple(fact['position']): expected})
    except StuckError as error:
        blockers = (error.details or {}).get('blockers', [])
        if not blockers or not all(str(b.get('reason', '')).startswith(
                'configuration_precondition_failed:') for b in blockers):
            raise
        return {'ok': False, 'code': 'owned_mall_resume_changed', 'state': 'planned', **evidence}
    evidence['configured'] = True
    try:
        cells = mall_control.observe_cells(client, invocations.directory.parent, 'nauvis', 'player',
                                           reference_point, ())
        after = next((c for c in cells if c['unit_number'] == expected['unit_number']), None)
        verified = (after is not None and after['recipe'] == item
                    and after['owner'] == f'paired_mall_{item}'
                    and after['requester_unit_number'] == expected['requester']['unit_number']
                    and after['groups'] == expected['requester']['groups']
                    and after.get('gate') == (fact['gate'] or expected['logistic_condition']))
    except Exception:
        verified = False
    return {'ok': verified, 'code': 'owned_mall_resumed' if verified else 'owned_mall_resume_unverified',
            'state': 'producing' if verified else 'planned', **evidence}


def resume_for_item(client, bridge, surface, force, item, reference_point, emit):
    """A repeated ensure finishes its own pending phase before requesting another slot."""
    invocations = getattr(bridge, 'operation_invocations', None)
    if invocations is None or (surface, force) != ('nauvis', 'player'):
        return
    from orchestrator.autonomous_builder import ProductionPrerequisiteDeferred
    facts = observe(client, invocations, reference_point, item=item)
    if not facts:
        return
    fact = facts[0]
    if fact['reason'] == 'gate_coverage_missing':
        require_mall_gate_coverage(client, bridge, surface, force, item, [tuple(fact['position'])], emit,
                                   repair_reserved_tiles=mall_grid_reserved_tiles(reference_point))
    if fact['reason'] != 'ready':
        raise ProductionPrerequisiteDeferred('owned mall construction requires reconciliation',
            code='owned_mall_resume_wait', state='constructing', details=fact)
    result = resume(client, bridge, invocations, reference_point, emit,
                    item=item, claim=fact['claim'], expected=fact['guard'])
    if not result['ok']:
        raise ProductionPrerequisiteDeferred('owned mall recipe configuration is not verified',
            code=result['code'], state='constructing', details=result)
