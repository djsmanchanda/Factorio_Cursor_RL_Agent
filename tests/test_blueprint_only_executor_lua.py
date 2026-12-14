# Path: tests/test_blueprint_only_executor_lua.py
# Purpose: Execute the Lua command boundary and prove direct production construction fails before mutation.
from pathlib import Path

import pytest
import shutil
import subprocess

LUA = shutil.which("lua")
pytestmark = pytest.mark.skipif(LUA is None, reason="Lua interpreter unavailable")
ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('atomic', [False, True])
@pytest.mark.parametrize('entity', ['inserter', 'passive-provider-chest', 'substation', 'assembling-machine-2'])
def test_player_direct_placement_rejected_before_other_actions(atomic, entity):
    scripts = [f'package.path = "{ROOT}/factorio_mod/?.lua;" .. package.path']
    scripts.append('''
        created = 0
        surface = {name = 'nauvis', find_entities_filtered = function() return {} end,
            create_entity = function() created = created + 1; error('unexpected creation') end}
        game = {tick = 1, surfaces = {nauvis = surface}, forces = {player = {name = 'player'}}}
        commands = {add_command = function(name, help, fn) execute = fn end}
        helpers = {json_to_table = function() return payload end,
            table_to_json = function(report) result = report; return '{}' end,
            write_file = function() end}
        defines = {direction = {north = 0, east = 4, south = 8, west = 12}}
        prototypes = {entity = {}}
        for name, width in pairs({inserter=1, ['passive-provider-chest']=1,
                substation=2, ['assembling-machine-2']=3, ['transport-belt']=1}) do
            prototypes.entity[name] = {tile_width=width, tile_height=width}
        end
    ''')
    scripts.append((ROOT / 'factorio_mod/layout_executor.lua').read_text())
    scripts.append(f"atomic = {str(atomic).lower()}; entity_name = '{entity}'")
    scripts.append('''
        payload = {authorization = {approved_actions = {'project_more_ghosts', 'place_core_infrastructure'}},
            build_plan = {surface = 'nauvis', force = 'player', atomic = atomic, phases = {{name = 'test', actions = {
                {action_type = 'place_ghost', entity = 'transport-belt', position = {x = 2.5, y = 2.5}},
                {action_type = 'place_entity', entity = entity_name, position = {x = 10.5, y = 10.5}}
            }}}}}
        execute({parameter = '{}'})
    ''')
    scripts.append("""
        assert(result.ok == false)
        assert(result.error == 'direct_construction_forbidden')
        assert(result.placement_failures[1].reason == 'direct_construction_forbidden')
        assert(result.failed_entities == 1)
        assert(created == 0)
        local trash = require('trash_requesters')
        assert(trash.managed_force('player'))
        assert(not trash.managed_force('training-01'))
    """)
    result = subprocess.run([LUA, '-'], input='\n'.join(scripts), text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize('kind',['configure_entity','place_ghost'])
def test_physical_mirroring_reconfigures_an_existing_machine_without_replacement(kind):
    script=f'package.path = "{ROOT}/factorio_mod/?.lua;" .. package.path\n'
    script+='''
local actor={valid=true,name='oil-refinery',type='assembling-machine',direction=0,
 position={x=10.5,y=20.5},force={name='player'},mirroring=false}
prototypes={entity={['oil-refinery']={type='assembling-machine'}}}
local created=0
surface={name='nauvis',find_entities_filtered=function(opts)
 if opts.type=='entity-ghost' then return {} end
 if opts.force==actor.force and (opts.name==nil or opts.name==actor.name) then return {actor} end;return {} end,
 create_entity=function() created=created+1;error('unexpected replacement') end}
game={tick=1,surfaces={nauvis=surface},forces={player=actor.force}}
commands={add_command=function(name,help,fn) execute=fn end}
helpers={json_to_table=function() return payload end,
 table_to_json=function(report) result=report;return '{}' end,write_file=function() end}
defines={direction={north=0}}
'''
    script+=(ROOT/'factorio_mod/layout_executor.lua').read_text()
    script+=f"\nlocal kind='{kind}'\n"
    script+='''
payload={authorization={approved_actions={'project_more_ghosts','place_core_infrastructure'}},
 build_plan={surface='nauvis',force='player',atomic=false,phases={{name='settings',actions={
 {action_type=kind,entity='oil-refinery',position={x=10.5,y=20.5},mirroring=true}
 }}}}}
execute({parameter='{}'})
assert(result.ok, result.error or (result.placement_failures[1] and result.placement_failures[1].reason))
assert(actor.mirroring==true and created==0)
assert(actor.position.x==10.5 and actor.position.y==20.5)
'''
    result=subprocess.run([LUA,'-'],input=script,text=True,capture_output=True)
    assert result.returncode==0,result.stderr


def test_atomic_spatial_hash_and_inline_report_contract():
    script = f'package.path = "{ROOT}/factorio_mod/?.lua;" .. package.path\n' + '''
local writes, reads = 0, 0
local rcon_out = {}
rcon = { print = function(msg) rcon_out[#rcon_out + 1] = msg end }
prototypes = { entity = {
  ["transport-belt"] = {
    tile_width = 1, tile_height = 1,
    collision_box = { left_top = { x = -0.4, y = -0.4 }, right_bottom = { x = 0.4, y = 0.4 } },
    collision_mask = { layers = { object = true } },
  },
} }
local surface = {
  name = "planner-sandbox",
  find_entities_filtered = function() reads = reads + 1; return {} end,
  get_tile = function() return { valid = true, collides_with = function() return false end } end,
  can_place_entity = function() return true end,
  create_entity = function(spec) return { valid = true, name = spec.name, position = spec.position } end,
}
local force = { name = "planner" }
game = { tick = 42, surfaces = { ["planner-sandbox"] = surface }, forces = { planner = force }, print = function() end }
commands = { add_command = function(name, _, fn) if name == "build_layout_plan" then execute = fn end end }
helpers = {
  json_to_table = function() return payload end,
  table_to_json = function(r) last_report = r; return '{"ok":' .. tostring(r.ok) .. '}' end,
  write_file = function() writes = writes + 1 end,
}
defines = {
  direction = { north = 0, east = 4, south = 8, west = 12 },
  build_check_type = { manual = 1, ghost_revive = 2 },
  wire_connector_id = { pole_copper = 1 },
  wire_origin = { script = 1 },
}
''' + (ROOT / 'factorio_mod/layout_executor.lua').read_text() + '''
-- 120 non-overlapping belts spanning many 4x4 cells in an atomic inline plan.
local actions = {}
for i = 1, 120 do
  actions[i] = { action_type = "place_entity", entity = "transport-belt", position = { x = i + 0.5, y = 0.5 } }
end
payload = {
  inline = true,
  authorization = { approved_actions = { "place_core_infrastructure" } },
  build_plan = { surface = "planner-sandbox", force = "planner", atomic = true, phases = {{ name = "row", actions = actions }} },
}
execute({ parameter = "{}" })
assert(last_report.ok == true and last_report.placed_entities == 120)
-- At most one lookup per center in preflight and one after preceding edits.
assert(reads <= 2 * #actions)
assert(writes == 0 and #rcon_out == 1 and rcon_out[1] == '__RCON_JSON__:{"ok":true}')

-- Overlapping action across a 4x4 cell boundary (x=3.5 vs x=3.6) must still block.
payload.build_plan.phases[1].actions = {
  { action_type = "place_entity", entity = "transport-belt", position = { x = 3.5, y = 3.5 } },
  { action_type = "place_entity", entity = "transport-belt", position = { x = 3.6, y = 3.6 } },
}
execute({ parameter = "{}" })
assert(last_report.ok == false and last_report.error == "atomic_footprint_blocked")
'''
    result = subprocess.run([LUA, "-"], input=script, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


def test_loan_retarget_precondition_scans_containers_once_across_passes():
    script = f'package.path = "{ROOT}/factorio_mod/?.lua;" .. package.path\n' + '''
local container_scans = 0
local force = { name = "player" }
local behavior = {
  connect_to_logistic_network = true, circuit_enable_disable = false,
  logistic_condition = { first_signal = { type = "item", name = "pipe" }, comparator = "<", constant = 20 },
}
local sections = { sections = { { valid = true, group = "mall:pipe" } } }
local recipe = "pipe"
local inv = { get_item_count = function() return 0 end }
local machine = {
  valid = true, name = "assembling-machine-2", unit_number = 10, force = force,
  position = { x = 0, y = 0 }, type = "assembling-machine",
  products_finished = 5, crafting_progress = 0, status = 4,
  bounding_box = { left_top = { x = -1, y = -1 }, right_bottom = { x = 1, y = 1 } },
  get_recipe = function() return { name = recipe } end,
  get_control_behavior = function() return behavior end,
  get_inventory = function() return inv end,
  set_recipe = function(v) recipe = v end,
}
local point = { logistic_network = { get_item_count = function() return 0 end }, targeted_items_deliver = {} }
local chest = {
  valid = true, name = "requester-chest", unit_number = 11, force = force,
  position = { x = 4, y = 1 },
  get_logistic_sections = function() return sections end,
  get_logistic_point = function() return point end,
  get_inventory = function() return inv end,
}
local surface = {
  name = "nauvis",
  find_entities_filtered = function(q)
    if type(q.type) == "table" then
      container_scans = container_scans + 1
      return { chest }
    end
    return {}
  end,
}
machine.surface = surface
package.preload["sandbox_shared"] = function()
  return {
    get_or_create_sandbox_surface = function() return surface end,
    get_or_create_planner_force = function() return force end,
    find_exact_entity = function(_, _, name, p)
      if p.x == 0 and p.y == 0 and name == machine.name then return machine end
      if p.x == 4 and p.y == 1 and name == chest.name then return chest end
    end,
  }
end
prototypes = { entity = {} }
defines = {
  direction = { north = 0 },
  inventory = { chest = 1, crafter_input = 2 },
  entity_status = { item_ingredient_shortage = 4 },
  logistic_member_index = { logistic_container = 1 },
}
commands = { add_command = function(name, _, fn) if name == "build_layout_plan" then execute = fn end end }
helpers = {
  json_to_table = function() return payload end,
  table_to_json = function(r) last_report = r; return "{}" end,
  write_file = function() end,
}
game = { tick = 10, surfaces = { nauvis = surface }, forces = { player = force }, print = function() end }
''' + (ROOT / 'factorio_mod/layout_executor.lua').read_text() + '''
payload = {
  authorization = { approved_actions = { "place_core_infrastructure" } },
  build_plan = {
    surface = "nauvis", force = "player",
    phases = {{
      name = "loan",
      actions = {{
        action_type = "configure_entity",
        entity = "assembling-machine-2",
        position = { x = 0, y = 0 },
        recipe = "steel-chest",
        configuration_preconditions = {
          unit_number = 10, recipe = "pipe",
          logistic_condition = { signal = "pipe", comparator = "<", constant = 20 },
          circuit_enabled = false,
          requester = { entity = "requester-chest", position = { x = 4, y = 1 }, unit_number = 11, groups = { "mall:pipe" } },
          loan_retarget = { products_finished = 5, exhausted_item = "steel-chest" },
        },
      }},
    }},
  },
}
execute({ parameter = "{}" })
assert(last_report.ok == true, last_report.error)
assert(container_scans == 1, "expected single container scan, got " .. tostring(container_scans))
assert(recipe == "steel-chest")
'''
    result = subprocess.run([LUA, "-"], input=script, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
