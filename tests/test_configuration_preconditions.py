# Path: tests/test_configuration_preconditions.py | Purpose: Verify atomic owned-configuration guards and the read-only protocol.
from __future__ import annotations

import copy
import json
from pathlib import Path
import shutil
import subprocess

import jsonschema
import pytest

from orchestrator.configuration_preconditions import (
    supports_configuration_preconditions, supports_unconfigured_recipe_preconditions)

ROOT = Path(__file__).resolve().parents[1]

GUARD = {
    'unit_number': 10, 'recipe': 'pipe',
    'logistic_condition': {'signal': 'pipe', 'comparator': '<', 'constant': 20},
    'circuit_enabled': False,
    'requester': {'entity': 'requester-chest', 'position': {'x': 4, 'y': 1},
                  'unit_number': 11, 'groups': ['mall:a', 'mall:pipe']},
}
ACTION = {'action_type': 'configure_entity', 'entity': 'assembling-machine-2',
          'position': {'x': 0, 'y': 0}, 'configuration_preconditions': GUARD}


@pytest.mark.parametrize('response, expected', [
    ('{"configuration_preconditions":1}', True),
    ('\n{"configuration_preconditions":1}\n', True),
    ('{"configuration_preconditions":0}', False),
    ('{"configuration_preconditions":2}', False),
    ('{"configuration_preconditions":true}', None),
    ('{"configuration_preconditions":1.0}', None),
    ('{"configuration_preconditions":"1"}', None),
    ('{"configuration_preconditions":-1}', None),
    ('Unknown command: layout_executor_capabilities', None),
    ('{}', None), ('[]', None), ('null', None), ('', None),
    ('prefix {"configuration_preconditions":1}', None),
    ('{"configuration_preconditions":1} trailing', None),
    ('{"configuration_preconditions":0,"configuration_preconditions":1}', None),
    ('{"configuration_preconditions":1,"extra":NaN}', None),
])
def test_capability_probe(response, expected):
    class Client:
        def command(self, command):
            assert command == '/layout_executor_capabilities'
            return response
    assert supports_configuration_preconditions(Client()) is expected


def test_capability_transport_failure_is_unknown():
    class Client:
        def command(self, command):
            raise OSError('disconnected')
    assert supports_configuration_preconditions(Client()) is None


def validate(action):
    schema = json.loads((ROOT / 'schemas/build_plan.schema.json').read_text())
    jsonschema.Draft7Validator(schema).validate({'phases': [{'name': 'gate', 'actions': [action]}]})


def test_guard_schema_and_legacy():
    validate(ACTION)
    legacy = copy.deepcopy(ACTION)
    del legacy['configuration_preconditions']
    validate(legacy)


@pytest.mark.parametrize('field', list(GUARD))
def test_schema_requires_every_guard_field(field):
    action = copy.deepcopy(ACTION)
    del action['configuration_preconditions'][field]
    with pytest.raises(jsonschema.ValidationError):
        validate(action)


@pytest.mark.parametrize('kind', ['place_entity', 'place_ghost', 'place_tile_ghost', 'remove_entity'])
def test_schema_rejects_guard_on_other_action_kinds(kind):
    action = copy.deepcopy(ACTION)
    action['action_type'] = kind
    if kind == 'place_tile_ghost':
        action.pop('entity')
        action['tile'] = 'landfill'
    with pytest.raises(jsonschema.ValidationError):
        validate(action)


@pytest.mark.parametrize('path,value', [
    (('unit_number',), 0), (('unit_number',), True), (('unit_number',), 1.5),
    (('requester', 'unit_number'), -1), (('requester', 'entity'), 'buffer-chest'),
    (('requester', 'position'), {'x': 1}), (('requester', 'groups'), ['']),
    (('circuit_enabled',), 0), (('logistic_condition', 'constant'), 1.5),
    (('logistic_condition', 'second_signal'), 'copper-plate'),
    (('unexpected',), 1),
])
def test_schema_rejects_invalid_guard(path, value):
    action = copy.deepcopy(ACTION)
    target = action['configuration_preconditions']
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(jsonschema.ValidationError):
        validate(action)


HARNESS = r'''
registered = {}
commands = {add_command=function(name, _, callback) registered[name]=callback end}
helpers = {
  json_to_table=function() return payload end,
  table_to_json=function(value) report=value; return '{}' end,
  write_file=function() end,
}
game = {tick=1, print=function() error('unexpected game.print') end}
rcon = {print=function(value) printed=value end}
defines = {direction={north=0}, inventory={chest=1}}
local force = {name='player'}
local foreign = {name='other'}
behavior = {connect_to_logistic_network=true, circuit_enable_disable=false,
  logistic_condition={first_signal={type='item',name='pipe'},comparator='<',constant=20}}
sections = {sections={{valid=true, group='mall:pipe'}, {valid=true,group='mall:a'}}}
recipe = 'pipe'
mutations = 0
machine = {valid=true, name='assembling-machine-2',unit_number=10,force=force,position={x=0,y=0},
  type='assembling-machine',splitter_input_priority='none'}
function machine.get_recipe() return {name=recipe} end
function machine.get_control_behavior() return behavior end
function machine.get_or_create_control_behavior() mutations=mutations+1; return behavior end
function machine.set_recipe(value) mutations=mutations+1; recipe=value end
chest = {valid=true,name='requester-chest',unit_number=11,force=force,position={x=4,y=1}}
function chest.get_logistic_sections() return sections end
local entities = {machine,chest}
local surface = {}
function surface.create_entity() error('creation forbidden') end
function surface.find_entities_filtered() error('incidental wiring forbidden') end
package.preload['sandbox_shared'] = function() return {
  get_or_create_sandbox_surface=function() return surface end,
  get_or_create_planner_force=function() return force end,
  find_exact_entity=function(_, f, name, p)
    for _, e in ipairs(entities) do
      if e.valid and e.name==name and e.force==f and e.position.x==p.x and e.position.y==p.y then return e end
    end
  end,
} end
-- An electric-pole prototype deliberately detects unwanted tail recomputation.
prototypes = {entity={['assembling-machine-2']={type='electric-pole',get_max_wire_distance=function() return 10 end}}}
guard = {unit_number=10,recipe='pipe',logistic_condition={signal='pipe',comparator='<',constant=20},
  circuit_enabled=false,requester={entity='requester-chest',position={x=4,y=1},unit_number=11,groups={'mall:a','mall:pipe'}}}
action = {action_type='configure_entity',entity=machine.name,position={x=0,y=0},configuration_preconditions=guard,
  recipe='pipe',input_priority='left',clear_chest_gate=true,
  logistic_condition={signal='pipe',comparator='<',constant=50}}
payload = {authorization={approved_actions={'place_core_infrastructure','remove_entities','project_more_ghosts'}},
  build_plan={surface='nauvis',force='player',phases={{name='gate',actions={action}}}}}
function execute() registered.build_layout_plan({parameter='ignored'}) end
'''


def run_lua(tmp_path, body):
    lua = shutil.which('lua')
    if lua is None:
        pytest.skip('Lua interpreter required')
    script = tmp_path / 'configuration.lua'
    script.write_text(f'package.path = "{ROOT}/factorio_mod/?.lua;" .. package.path\n'
                      + HARNESS + f'\ndofile("{ROOT}/factorio_mod/layout_executor.lua")\n' + body)
    result = subprocess.run([lua, str(script)], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr or result.stdout


@pytest.mark.lua
@pytest.mark.parametrize('change,detail', [
    ('machine.unit_number=12', 'unit_number_mismatch'),
    ("recipe='copper-cable'", 'recipe_mismatch'),
    ('machine.valid=false', 'target_missing'),
    ('behavior.connect_to_logistic_network=false', 'logistic_disabled'),
    ('behavior.circuit_enable_disable=true', 'circuit_enabled_mismatch'),
    ('behavior.circuit_enable_disable=nil', 'circuit_enabled_mismatch'),
    ('behavior.logistic_condition.constant=21', 'logistic_condition_mismatch'),
    ("behavior.logistic_condition.first_signal.type='fluid'", 'logistic_condition_mismatch'),
    ("behavior.logistic_condition.first_signal.name='iron-plate'", 'logistic_condition_mismatch'),
    ("behavior.logistic_condition.comparator='>'", 'logistic_condition_mismatch'),
    ("behavior.logistic_condition.second_signal={type='item',name='iron-plate'}", 'logistic_condition_mismatch'),
    ("behavior.logistic_condition.first_signal.quality='legendary'", 'logistic_condition_mismatch'),
    ('chest.unit_number=12', 'requester_mismatch'),
    ('chest.position.x=4.01', 'requester_mismatch'),
    ("chest.force={name='other'}", 'requester_mismatch'),
    ("sections.sections[1].group='mall:other'", 'requester_groups_mismatch'),
    ('sections.sections[3]={valid=true,group="mall:extra"}', 'requester_groups_mismatch'),
    ('sections.sections[1].valid=false', 'requester_groups_unknown'),
    ('function chest.get_logistic_sections() error("read failure") end', 'read_failed'),
    ('function machine.get_control_behavior() error("read failure") end', 'read_failed'),
    ('function machine.get_recipe() error("read failure") end', 'read_failed'),
    ('guard.unit_number=0', 'invalid_shape'),
    ("guard.requester.groups={'mall:pipe','mall:a'}", 'invalid_groups'),
])
def test_stale_snapshot_fails_before_any_configuration(tmp_path, change, detail):
    run_lua(tmp_path, change + f'''
local original_recipe = recipe
local original_behavior = behavior
local original_gate = behavior.logistic_condition
execute()
assert(report.ok == false)
assert(report.error == 'configuration_precondition_failed')
assert(report.placement_failures[1].reason == 'configuration_precondition_failed:{detail}')
assert(mutations == 0)
assert(recipe == original_recipe)
assert(machine.splitter_input_priority == 'none')
assert(behavior == original_behavior and behavior.logistic_condition == original_gate)
''')


@pytest.mark.lua
def test_guard_success_and_nested_factorio_condition(tmp_path):
    run_lua(tmp_path, '''
behavior.logistic_condition={condition=behavior.logistic_condition}
execute()
assert(report.ok == true, report.error)
assert(behavior.logistic_condition.constant == 50)
assert(machine.splitter_input_priority == 'left')
assert(recipe == 'pipe')
assert(report.wires_connected == 0)
''')


@pytest.mark.lua
def test_guard_accepts_engine_item_signal_without_type(tmp_path):
    # Live Factorio 2.1.21 readback (2026-10-18 probe): first_signal={name="transport-belt"}, no type.
    run_lua(tmp_path, '''
behavior.logistic_condition.first_signal.type=nil
execute()
assert(report.ok == true, report.error)
assert(behavior.logistic_condition.constant == 50)
''')


@pytest.mark.lua
def test_changed_after_python_snapshot_and_before_lua_write(tmp_path):
    run_lua(tmp_path, '''
-- The captured guard is the earlier Python snapshot; the first Lua preflight
-- still matches. A later read simulates a change before the immediate check.
local reads=0
function machine.get_control_behavior()
  reads=reads+1
  if reads==2 then behavior.logistic_condition.constant=99 end
  return behavior
end
execute()
assert(report.ok == false)
assert(report.placement_failures[1].reason == 'configuration_precondition_failed:logistic_condition_mismatch')
assert(behavior.logistic_condition.constant == 99)
assert(machine.splitter_input_priority == 'none')
assert(mutations == 0)
''')


@pytest.mark.lua
@pytest.mark.parametrize("changed, reason", [
    ("machine.products_finished=41", "loan_state_changed"),
    ("machine.crafting_progress=.5", "loan_state_changed"),
    ("point.targeted_items_deliver={{name='steel-chest',count=1}}", "loan_supply_changed"),
    ("warehouse=1", "loan_supply_changed"),
    ("", None),
])
def test_loan_retarget_checks_counter_and_supply_before_returning_wip(tmp_path, changed, reason):
    run_lua(tmp_path, '''
guard.loan_retarget={products_finished=40,exhausted_item='steel-chest'}
defines.inventory.crafter_input=2
defines.entity_status={item_ingredient_shortage=4}
defines.logistic_member_index={logistic_container=1}
machine.products_finished=40
machine.crafting_progress=0
machine.status=4
machine.surface=surface
machine.bounding_box={left_top={x=-1,y=-1},right_bottom={x=1,y=1}}
local warehouse=0
local inventory={get_item_count=function() return warehouse end}
local point={logistic_network={get_item_count=function() return 0 end},targeted_items_deliver={}}
function machine.get_inventory() return inventory end
function chest.get_logistic_point() return point end
function chest.get_inventory() return inventory end
function surface.find_entities_filtered(q) return type(q.type)=='table' and {chest} or {} end
action.recipe='steel-chest'
''' + changed + '\nexecute()\n' + (f'''
assert(not report.ok and mutations==0 and recipe=='pipe')
assert(report.placement_failures[1].reason=='configuration_precondition_failed:{reason}')
''' if reason else '''
assert(report.ok, report.placement_failures[1] and report.placement_failures[1].reason)
assert(recipe=='steel-chest')
'''))


@pytest.mark.lua
def test_legacy_configure_keeps_semantics(tmp_path):
    run_lua(tmp_path, '''
action.configuration_preconditions=nil
prototypes.entity={}
execute()
assert(report.ok == true, report.error)
assert(behavior.logistic_condition.constant == 50)
assert(machine.splitter_input_priority == 'left')
''')


@pytest.mark.lua
@pytest.mark.parametrize('kind', ['place_entity', 'place_ghost', 'place_tile_ghost', 'remove_entity'])
def test_executor_rejects_guard_on_wrong_action_kind(tmp_path, kind):
    run_lua(tmp_path, f'''
action.action_type='{kind}'
execute()
assert(report.ok == false)
assert(report.placement_failures[1].reason == 'configuration_precondition_failed:wrong_action_kind')
assert(mutations == 0 and machine.valid)
''')


@pytest.mark.lua
def test_capability_command_is_read_only(tmp_path):
    run_lua(tmp_path, '''
registered.layout_executor_capabilities({})
assert(printed == '{"configuration_preconditions":1,"unconfigured_recipe_preconditions":1,"loan_input_recovery":1,"container_configuration_preconditions":1,"loan_craft_baseline":1,"roboport_transfer":1,"inserter_filter":1}')
assert(mutations == 0 and report == nil)
''')


@pytest.mark.lua
def test_stale_guard_prevents_earlier_plan_mutation(tmp_path):
    run_lua(tmp_path, '''
local earlier={action_type='configure_entity',entity=machine.name,position={x=0,y=0},input_priority='right'}
payload.build_plan.phases[1].actions={earlier,action}
guard.unit_number=123
execute()
assert(report.ok == false)
assert(report.error == 'configuration_precondition_failed')
assert(machine.splitter_input_priority == 'none' and mutations == 0)

local provider={valid=true,name='passive-provider-chest',unit_number=21,force=force,position={x=4,y=0}}
local vertical={valid=true,name=machine.name,unit_number=31,force=force,position={x=4,y=-4},
  get_recipe=function() end,get_control_behavior=function() end}
entities[3],entities[4]=provider,vertical
function provider.get_inventory() error('stale provider must not be configured') end
guard.unit_number=10
guard.provider={position=provider.position,unit_number=21}
local provider_action={action_type='configure_entity',entity=provider.name,position=provider.position,
  configuration_preconditions={unit_number=21},clear_inventory_limit=true}
local requester_action={action_type='configure_entity',entity=chest.name,position=chest.position,
  configuration_preconditions={unit_number=11},logistic_sections={{group='demo',requests={}}}}
local vertical_action={action_type='configure_entity',entity=vertical.name,position=vertical.position,
  configuration_preconditions={unit_number=31,recipe='',logistic_condition=false,circuit_enabled=false,
    requester=guard.requester,provider=guard.provider},recipe='copper-cable'}
payload.build_plan.phases[1].actions={action,provider_action,vertical_action,requester_action}
local stale = {'unit_number_mismatch','provider_mismatch','unit_number_mismatch','requester_mismatch'}
local failures = {1,3,1,3}
for index, replacement in ipairs({machine,provider,vertical,chest}) do
  local unit = replacement.unit_number
  replacement.unit_number = unit + 100
  execute()
  assert(not report.ok and report.error == 'configuration_precondition_failed')
  assert(report.failed_placements == failures[index])
  assert(report.placement_failures[1].reason == 'configuration_precondition_failed:'..stale[index])
  assert(mutations == 0 and machine.splitter_input_priority == 'none')
  replacement.unit_number = unit
end
''')


@pytest.mark.lua
def test_exact_group_identity_preserves_duplicates(tmp_path):
    run_lua(tmp_path, '''
sections.sections[3]={valid=true,group='mall:pipe'}
execute()
assert(report.ok == false)
assert(report.placement_failures[1].reason == 'configuration_precondition_failed:requester_groups_mismatch')
assert(mutations == 0)
''')


@pytest.mark.parametrize('response,expected', [
    ('{"configuration_preconditions":1,"unconfigured_recipe_preconditions":1}', True),
    ('{"configuration_preconditions":1}', False),
    ('{"configuration_preconditions":0,"unconfigured_recipe_preconditions":1}', False),
    ('{"configuration_preconditions":1,"unconfigured_recipe_preconditions":true}', False),
    ('{"configuration_preconditions":1,"unconfigured_recipe_preconditions":1.0}', False),
    ('{"configuration_preconditions":1,"unconfigured_recipe_preconditions":0,"unconfigured_recipe_preconditions":1}', False),
    ('[]', False), ('Unknown command', False),
])
def test_unconfigured_recipe_requires_new_capability(response, expected):
    assert supports_unconfigured_recipe_preconditions(
        type('Client', (), {'command': lambda self, _: response})()) is expected


def test_schema_empty_recipe_and_disabled_gate_are_exact():
    action = copy.deepcopy(ACTION)
    action['configuration_preconditions'].update(recipe='', logistic_condition=False)
    validate(action)
    action['configuration_preconditions']['logistic_condition'] = True
    with pytest.raises(jsonschema.ValidationError):
        validate(action)


@pytest.mark.lua
@pytest.mark.parametrize('disabled', [False, True])
def test_recipe_resume_from_unconfigured_machine(tmp_path, disabled):
    run_lua(tmp_path, ('guard.logistic_condition=false;behavior.connect_to_logistic_network=false\n'
                       if disabled else '') + '''
recipe=nil
function machine.get_recipe() if recipe then return {name=recipe} end end
machine.bounding_box={left_top={x=-1.5,y=-1.5},right_bottom={x=1.5,y=1.5}}
machine.surface={find_entities_filtered=function() return {} end}
guard.recipe=''
execute()
assert(report.ok == true, report.error)
assert(recipe == 'pipe' and behavior.logistic_condition.constant == 50)
''')


@pytest.mark.lua
@pytest.mark.parametrize('change,detail', [
    ("guard.recipe=''", 'recipe_mismatch'),
    ('guard.logistic_condition=false', 'logistic_condition_mismatch'),
])
def test_empty_recipe_and_disabled_gate_never_match_other_state(tmp_path, change, detail):
    run_lua(tmp_path, change + f'''
execute()
assert(report.ok == false)
assert(report.placement_failures[1].reason == 'configuration_precondition_failed:{detail}')
assert(mutations == 0 and recipe == 'pipe')
''')


@pytest.mark.lua
def test_recipe_resume_checks_again_before_mutation(tmp_path):
    run_lua(tmp_path, '''
recipe=nil;guard.recipe=''
local reads=0
function machine.get_recipe()
  reads=reads+1
  if reads==2 then recipe='copper-cable' end
  if recipe then return {name=recipe} end
end
execute()
assert(report.ok == false)
assert(report.placement_failures[1].reason == 'configuration_precondition_failed:recipe_mismatch')
assert(mutations == 0 and recipe == 'copper-cable')
''')


@pytest.mark.lua
@pytest.mark.parametrize('connection', ['nil', '0', '"false"'])
def test_disabled_gate_requires_explicit_false(tmp_path, connection):
    run_lua(tmp_path, f'''
recipe=nil;guard.recipe='';guard.logistic_condition=false
function machine.get_recipe() return nil end
behavior.connect_to_logistic_network={connection}
execute()
assert(report.ok == false)
assert(report.placement_failures[1].reason == 'configuration_precondition_failed:logistic_condition_mismatch')
assert(mutations == 0 and recipe == nil)
''')
