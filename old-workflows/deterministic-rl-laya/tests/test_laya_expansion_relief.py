# Path: tests/test_laya_expansion_relief.py | Purpose: Limit the district attribution change to confirmed backed-up new tiers.
from dataclasses import replace

import pytest

from training.laya_clean_runner import ROOT, Settings
from training.laya_expansion_relief import add_expansion_relief
from training.laya_guided_policy import GuidedPolicy, load_preferences
from training.laya_variants import apply, load_variant

pytestmark = pytest.mark.training
PLATE = 'copper-plate'
GROWTH = 'prepare_copper-plate_refinery_growth'


def snapshot(tick, full=5, item=PLATE):
    # GUI d1–2. No dedicated-cable connectivity is inferred from northern plate inventory.
    output = dict(source='saved_world_machine_survey', source_age_ticks=0, source_tick=tick,
                  expected_furnaces=6, known_statuses=6, full_output_furnaces=full,
                  status_counts={'full_output': full, 'working': 6-full},
                  scope=dict(episode_id='one', district_id='north', district_revision=6,
                             surface='nauvis', force='player'),
                  capacity=dict(installed_furnaces=6, connected_ore_per_second=3.9, furnace_ore_per_second=3.75,
                                plate_per_second=3.75, next_furnace_tier=12, smelter_only_target=12))
    extension = dict(family='extend', product=item, need_id='item:'+item, option_id='grow', params={'recipe': item},
                     refinery_output=output, features=dict(plate_condition='satisfied', smelter_only=True,
                                                         refinery_growth_target=12, goal_need=True))
    return {'options': [extension, dict(option_id='wait', family='wait', need_id='wait')]}, {
        'needs': [dict(item=item, required=7.29, condition='delivery_short', delivery_condition='short')],
        'bottleneck': ['pack:unbuilt <- '+item+':delivery_short (0.864/7.292/s delivered)']}


def measure(pair, previous=None, tick=674109, projects=None):
    return add_expansion_relief(*pair, previous or {}, tick=tick, episode_id='one', projects=projects or {})


def test_real_guidance_only_removes_the_false_bottleneck_bonus_while_retaining_choice():
    one = snapshot(674109)
    previous = measure(one)
    assert 'in_bottleneck' not in one[0]['options'][0]['features']
    menu, status = snapshot(675230, 6)
    state = dict(observation_digest={'factory_status': status}, guidelines=[{'rule_id': 'mission.serve-bottleneck'}])
    policy = GuidedPolicy(7, preferences=load_preferences(ROOT / 'docs/rl/laya_ops_guidelines.json'))
    old = policy.distribution(state, menu)
    measure((menu, status), previous, 675230)
    new = policy.distribution(state, menu)
    assert [x['option_id'] for x in new] == [x['option_id'] for x in old] == ['grow', 'wait']
    assert (old[0]['weight'], new[0]['weight']) == (4, 1)
    assert 0 < new[0]['probability'] < old[0]['probability']
    flow = new[0]['features']['district_flow']
    assert flow['repeated_backpressure'] and flow['prior_tick'] == 674109
    assert flow['smelting_only_gain_ceiling_per_s'] == pytest.approx(.15)
    assert status['needs'][0]['delivery_condition'] == 'short'


@pytest.mark.parametrize('case', ['absent', 'stale', 'duplicate', 'revision', 'prior_working', 'mixed_power',
                                  'incomplete', 'different_episode', 'different_force', 'changed_product',
                                  'committed', 'reserved', 'ready', 'waiting', 'requirement', 'forced',
                                  'no_delivery', 'not_satisfied', 'missing_rate', 'no_target', 'omitted'])
def test_uncertain_or_desired_growth_keeps_legacy_scoring(case):
    prior = measure(snapshot(674109, 2 if case == 'prior_working' else 5))
    tick = {'stale':675910, 'duplicate':674109}.get(case, 675230)
    m, status = snapshot(tick)
    op = m['options'][0]
    info = op['refinery_output']
    projects = {}
    if case == 'absent':
        prior = measure(({'options': []}, status), prior, 674200)
    elif case == 'revision':
        info['scope']['district_revision'] += 1
    elif case == 'mixed_power':
        info['status_counts'] = {'full_output': 5, 'no_power': 1}
    elif case == 'incomplete':
        info['known_statuses'] = 5
    elif case == 'different_episode':
        info['scope']['episode_id'] = 'two'
    elif case == 'different_force':
        info['scope']['force'] = 'foreign'
    elif case == 'changed_product':
        op['params']['recipe'] = 'iron-plate'
    elif case == 'committed':
        info['refinery_growth_target'] = 12
    elif case == 'reserved':
        projects[GROWTH] = {'active': True, 'state': 'supply_wait'}
    elif case == 'ready':
        op['features']['reserved_growth_ready'] = True
    elif case == 'waiting':
        op['features']['waiting'] = True
    elif case == 'requirement':
        op['features']['needs_extend_for'] = ['gear']
    elif case == 'forced':
        op['params']['force_extend'] = True
    elif case == 'no_delivery':
        status['needs'][0]['delivery_condition'] = 'unmeasured'
    elif case == 'not_satisfied':
        op['features']['plate_condition'] = 'under_capacity'
    elif case == 'missing_rate':
        info['capacity']['connected_ore_per_second'] = None
    elif case == 'no_target':
        del info['capacity']['smelter_only_target']
    elif case == 'omitted':
        status['needs'] = []
    measure((m, status), prior, tick, projects)
    assert 'in_bottleneck' not in op['features'] and 'deepest_bottleneck' not in op['features']


def test_other_ore_bound_and_smelt_bound_tiers_are_not_unlimited_or_actual_supply():
    for rate, gain in ((3, 0), (17, 3.75), (None, None)):
        pair = snapshot(674109, item='iron-plate')
        pair[0]['options'][0]['refinery_output']['capacity']['connected_ore_per_second'] = rate
        assert measure(pair)['iron-plate']['smelting_only_gain_ceiling_per_s'] == gain


def test_only_one_feature_switch_no_new_policy_weights():
    variants = ROOT / 'docs/rl/laya_variants'
    control, policy, runtime = apply(load_variant(variants / 'ops-science-feed-capacity.json'))
    assert not Settings().ops_district_relief and not control.ops_district_relief
    assert apply(load_variant(variants / 'ops-district-relief.json')) == (
        replace(control, ops_district_relief=True), policy, runtime)
