# Path: tests/support/lua_runtime.py | Purpose: Share native Lua harnesses for training telemetry and sandbox execution.

from pathlib import Path
import shutil
import subprocess

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]

EXECUTOR = REPO_ROOT / "factorio_mod" / "layout_executor.lua"

_HARNESS = f'package.path = "{(REPO_ROOT / "factorio_mod").as_posix()}/?.lua;" .. package.path\n' + r"""
mutation_log = {}
captured_report = nil
registered = {}
payload = nil

defines = {
  build_check_type = { manual = 1, ghost_revive = 2 },
  direction = { north = 0, east = 4, south = 8, west = 12 },
  inventory = { chest = 1 },
  wire_connector_id = { pole_copper = 1 },
  wire_origin = { script = 1 },
}

prototypes = { entity = {}, item = {} }
local function prototype(name)
  prototypes.entity[name] = {
    type = "transport-belt",
    collision_box = {
      left_top = { x = -0.4, y = -0.4 },
      right_bottom = { x = 0.4, y = 0.4 },
    },
    collision_mask = { layers = { object = true } },
    get_max_wire_distance = function() return 0 end,
  }
end
prototype("transport-belt")
prototype("fast-transport-belt")
prototype("stone-furnace")
prototype("rectangular-machine")
prototypes.entity["rectangular-machine"].collision_box = {
  left_top = { x = -1.4, y = -0.4 },
  right_bottom = { x = 1.4, y = 0.4 },
}

local force = { name = "planner" }
local entities = {}

local function in_area(entity, area)
  local left_top, right_bottom = area[1], area[2]
  return entity.position.x >= left_top[1]
    and entity.position.x <= right_bottom[1]
    and entity.position.y >= left_top[2]
    and entity.position.y <= right_bottom[2]
end

local function matches_name(entity, name)
  if name == nil then return true end
  if type(name) == "table" then
    for _, candidate in ipairs(name) do
      if entity.name == candidate then return true end
    end
    return false
  end
  return entity.name == name
end

local surface = {}
function surface.find_entities_filtered(filter)
  local found = {}
  for _, entity in ipairs(entities) do
    if entity.valid and matches_name(entity, filter.name)
      and (filter.force == nil or entity.force == filter.force)
      and (filter.area == nil or in_area(entity, filter.area)) then
      found[#found + 1] = entity
    end
  end
  return found
end
function surface.can_place_entity(spec)
  mutation_log[#mutation_log + 1] = "preflight:" .. spec.name
  for _, entity in ipairs(entities) do
    if entity.valid
      and math.abs(entity.position.x - spec.position[1]) < 0.5
      and math.abs(entity.position.y - spec.position[2]) < 0.5 then
      return false
    end
  end
  return true
end
function surface.create_entity(spec)
  mutation_log[#mutation_log + 1] = "create:" .. spec.name
  local entity = {
    name = spec.name,
    type = "transport-belt",
    position = { x = spec.position[1], y = spec.position[2] },
    force = spec.force,
    valid = true,
    direction = spec.direction or 0,
  }
  function entity.destroy()
    mutation_log[#mutation_log + 1] = "destroy:" .. entity.name
    entity.valid = false
  end
  entities[#entities + 1] = entity
  return entity
end
function surface.get_tile(_x, _y)
  return {
    valid = true,
    collides_with = function(_layer) return false end,
  }
end

function add_entity(name, x, y, entity_force)
  local entity = {
    name = name,
    type = "transport-belt",
    position = { x = x, y = y },
    force = entity_force or force,
    valid = true,
    direction = 0,
  }
  function entity.destroy()
    mutation_log[#mutation_log + 1] = "destroy:" .. entity.name
    entity.valid = false
  end
  entities[#entities + 1] = entity
  return entity
end

function count_valid(name)
  local count = 0
  for _, entity in ipairs(entities) do
    if entity.valid and entity.name == name then count = count + 1 end
  end
  return count
end

package.preload["sandbox_shared"] = function()
  return {
    get_or_create_sandbox_surface = function(_name) return surface end,
    get_or_create_planner_force = function(_name) return force end,
    find_exact_entity = function(s, wanted_force, name, position)
      for _, entity in ipairs(s.find_entities_filtered({ name = name, force = wanted_force })) do
        if entity.position.x == position.x and entity.position.y == position.y then
          return entity
        end
      end
      return nil
    end,
  }
end

package.preload["logistic_sections"] = function()
  return {
    find_section_by_group = function() return nil end,
    claim_section_for_group = function() return nil end,
    verify_section_slots = function() end,
    write_section_slots = function() end,
    clear_logistic_groups = function() end,
    has_settings = function() return false end,
    needs_reconfiguration = function() return false end,
  }
end

package.preload["trash_requesters"] = function()
  return {
    creation_params = function() return {} end,
  }
end

commands = {
  add_command = function(name, _description, callback) registered[name] = callback end,
}
helpers = {
  json_to_table = function(_text) return payload end,
  table_to_json = function(report) captured_report = report return "{}" end,
  write_file = function() end,
}
game = { tick = 101, print = function() end }
"""


LAB = REPO_ROOT / "factorio_training_lab"

LUA_FIXTURES = """
        storage = {training_lab={episodes={}}}
        defines = {inventory={chest=1}, entity_status={}}
        production = {['iron-plate']=5, ['iron-ore']=0}
        stats = {get_input_count=function(item) return production[item] end,
          get_output_count=function() error('consumption counter is not production') end}
        training_force = {name='training-telemetry-00000001',
          get_item_production_statistics=function(surface)
            assert(surface.name == 'training/telemetry-00000001')
            return stats
          end}
        sink_inventory = {get_item_count=function() return 0 end,
          remove=function() return 0 end}
        sink_entity = {valid=true, name='infinity-chest', type='container', unit_number=1,
          position={x=0, y=0}, surface={name='training/telemetry-00000001'},
          get_inventory=function() return sink_inventory end}
        training_surface = {name='training/telemetry-00000001',
          find_entities=function() return {} end,
          find_entities_filtered=function() return {sink_entity} end}
        game = {tick=60,
          surfaces={['training/telemetry-00000001']=training_surface},
          forces={['training-telemetry-00000001']=training_force}}
        episode_state = {owner='factorio_training_lab', episode_id='ep-1',
          surface_name='training/telemetry-00000001', force_name='training-telemetry-00000001',
          started_tick=0, last_sample_tick=0, status='ready',
          sink_fixture_id='sink', sink_fixture_ids={'sink'},
          fixtures={sink={kind='item_sink', name='infinity-chest', unit_number=1,
            position={x=0, y=0}},}, obstacle_units={},
          scenario={objective={item='iron-plate', input_item='iron-ore',
            destination_fixture_id='sink', target_rate_per_tick=1/60, sustain_ticks=180},
            resource_patch={resource='iron-ore'},
            constraints={allowed_entities={}, allowed_build_area={x_min=-10,x_max_exclusive=10,
              y_min=-10,y_max_exclusive=10}, max_episode_ticks=10000}, construction_budget={}}}
        storage.training_lab.episodes['ep-1'] = episode_state
        """

def run_training_telemetry(body: str) -> None:
    run_lua(f'package.path = "{LAB.as_posix()}/?.lua;" .. package.path\n{LUA_FIXTURES}\n{body}\n')


def run_lua(body: str) -> None:
    lua = shutil.which("lua")
    if lua is None:
        pytest.skip("Lua interpreter is required for behavioral executor tests")
    result = subprocess.run([lua, "-"], input=body, text=True, capture_output=True, check=False)
    assert result.returncode == 0, result.stderr or result.stdout
