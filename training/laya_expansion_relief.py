# Path: training/laya_expansion_relief.py | Purpose: Separate low aggregate delivery from a bottleneck in the district an extension would grow.
"""Keep the expansion and its measured demand visible; scope the existing relief preference."""
import math


def _positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def _district(output, episode_id, tick):
    if not output or type(tick) is not int or not episode_id:
        return None
    scope = output.get('scope') or {}
    count = output.get('expected_furnaces')
    statuses = output.get('status_counts') or {}
    full = output.get('full_output_furnaces')
    capacity = output.get('capacity') or {}
    if (output.get('source') != 'saved_world_machine_survey' or output.get('source_tick') != tick
            or output.get('source_age_ticks') != 0 or scope.get('episode_id') != episode_id
            or (scope.get('surface'), scope.get('force')) != ('nauvis', 'player')
            or not scope.get('district_id') or type(scope.get('district_revision')) is not int
            or type(count) is not int or count <= 0 or type(full) is not int
            or output.get('known_statuses') != count or capacity.get('installed_furnaces') != count
            or any(type(n) is not int or n < 0 for n in statuses.values())
            or sum(statuses.values()) != count or statuses.get('full_output', 0) != full):
        return None
    # This bounds *only* adding furnaces at the existing nominal ore rate. No assumption
    # about new drills, extra belts, sustained power, actual draw or a consumer connection.
    current = capacity.get('plate_per_second')
    ore = capacity.get('connected_ore_per_second')
    burn = capacity.get('furnace_ore_per_second')
    tier = capacity.get('next_furnace_tier')
    gain = None
    if type(tier) is int and tier > count and all(map(_positive, (ore, current, burn))):
        gain = current * max(0, min(ore / burn, tier / count) - 1)
    return {'scope': scope, 'tick': tick, 'count': count, 'full': full,
            'output_backed_up': full * 2 > count and not (statuses.keys() - {'full_output', 'working', 'normal'}),
            'smelting_only_gain_ceiling_per_s': gain}


def add_expansion_relief(menu, status, previous, *, episode_id, tick, projects):
    """Join two exact, consecutive district surveys. Unknown, interrupted and committed work retain all preferences."""
    current = {}
    needs = {n['item']: n for n in status['needs']}
    for option in menu['options']:
        if option['family'] != 'extend':
            continue
        item = option['product']
        output = option.get('refinery_output')
        now = _district(output, episode_id, tick)
        if not now or option['params'].get('recipe') != item:
            continue
        current[item] = now
        prior = previous.get(item)
        repeated = bool(now['output_backed_up'] and prior and prior['output_backed_up']
                        and now['scope'] == prior['scope'] and now['count'] == prior['count']
                        and 0 < tick - prior['tick'] <= 1800)
        need = needs.get(item, {})
        features = option['features']
        features['district_flow'] = {
            'repeated_backpressure': repeated,
            'prior_tick': prior['tick'] if repeated else None,
            'smelting_only_gain_ceiling_per_s': now['smelting_only_gain_ceiling_per_s'],
            'aggregate_delivery_short': need.get('delivery_condition') == 'short',
        }
        # Delivery to all outlets is not demand on this district. Do not spend the
        # bottleneck bonus on a new smelting tier merely because the item names match.
        target = features.get('refinery_growth_target')
        project = projects.get(f'prepare_{item}_refinery_growth')
        if (repeated and features.get('plate_condition') == 'satisfied'
                and need.get('condition') == 'delivery_short' and need.get('delivery_condition') == 'short'
                and features.get('smelter_only') is True and type(target) is int
                and target == output['capacity'].get('smelter_only_target') == output['capacity'].get('next_furnace_tier')
                and (project is None or project.get('active') is False)
                and now['smelting_only_gain_ceiling_per_s'] is not None
                and not (features.get('reserved_growth_ready') or 'needs_extend_for' in features
                         or features.get('waiting') or output.get('refinery_growth_target')
                         or option['params'].get('force_extend'))):
            features.update(in_bottleneck=False, deepest_bottleneck=False)
    return current
