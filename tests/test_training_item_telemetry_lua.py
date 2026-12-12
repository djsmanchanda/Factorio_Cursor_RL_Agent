# Path: tests/test_training_item_telemetry_lua.py | Purpose: Verify training observation, sampling windows, phase ownership and joint service in Lua.

from __future__ import annotations

import json

import pytest

from tests.support.lua_runtime import run_training_telemetry
from training.canonical import scenario_hash
from training.scenarios.mining_delivery import generate_mining_delivery_scenario


def _lua_literal(value):
    if value is None:
        return "nil"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "{" + ",".join(_lua_literal(item) for item in value) + "}"
    if isinstance(value, dict):
        return "{" + ",".join(f"[{_lua_literal(key)}]={_lua_literal(item)}" for key, item in value.items()) + "}"
    raise TypeError(type(value))


def test_item_telemetry_is_force_scoped_bounded_and_tracks_rates() -> None:
    run_training_telemetry(
        """
        local measurement = require('episode_measurement')
        measurement.sample_all(60)
        local first = episode_state.item_production_metrics
        assert(first.available == true)
        assert(first.items['iron-plate'].cumulative_items == 5)
        assert(first.items['iron-plate'].sample_items == 5)
        assert(first.items['iron-plate'].sample_ticks == 60)
        assert(math.abs(first.items['iron-plate'].sample_rate_per_tick - 5/60) < 1e-9)
        assert(math.abs(first.items['iron-plate'].window_rate_per_tick - 5/60) < 1e-9)
        assert(first.items['iron-plate'].window_ticks == 60)
        assert(first.items['iron-plate'].sustained_ticks == 60)
        assert(first.items['iron-ore'].cumulative_items == 0)
        local item_count = 0
        for _ in pairs(first.items) do item_count = item_count + 1 end
        assert(item_count == 2, 'item list must deduplicate objective and patch inputs')

        production['iron-plate'] = 11
        game.tick = 120
        measurement.sample_all(120)
        local second = episode_state.item_production_metrics.items['iron-plate']
        assert(second.cumulative_items == 11)
        assert(second.sample_items == 6)
        assert(math.abs(second.window_rate_per_tick - 11/120) < 1e-9)
        assert(second.window_ticks == 120)
        assert(second.sustained_ticks == 120)

        -- One empty sample inside the rolling window is not a stop: slow items
        -- often produce nothing in a 60-tick sample.
        game.tick = 180
        measurement.sample_all(180)
        assert(episode_state.item_production_metrics.items['iron-plate'].sustained_ticks == 180)

        -- A whole window without output is.
        game.tick = 900
        measurement.sample_all(900)
        assert(episode_state.item_production_metrics.items['iron-plate'].sustained_ticks == 0)
        """
    )


def test_unavailable_statistics_are_reported_as_unknown() -> None:
    run_training_telemetry(
        """
        training_force.get_item_production_statistics = function() error('unavailable') end
        require('episode_measurement').sample_all(60)
        local metrics = episode_state.item_production_metrics
        assert(metrics.available == false)
        assert(metrics.items['iron-plate'].available == false)
        assert(metrics.items['iron-ore'].available == false)
        training_force.get_item_production_statistics = function() return stats end
        production['iron-plate'] = 9
        game.tick = 120
        require('episode_measurement').sample_all(120)
        local resumed = episode_state.item_production_metrics.items['iron-plate']
        assert(resumed.sample_items == 0)
        assert(resumed.window_ticks == 0)
        production['iron-plate'] = 12
        game.tick = 180
        require('episode_measurement').sample_all(180)
        local fresh = episode_state.item_production_metrics.items['iron-plate']
        assert(fresh.sample_items == 3)
        assert(fresh.window_ticks == 60)
        """
    )


def test_extra_workflow_items_are_measured_without_skipping_patch_resource() -> None:
    run_training_telemetry(
        """
        episode_state.scenario.objective.input_item = nil
        episode_state.scenario.objective.workflow_items = {'iron-gear-wheel', 'transport-belt'}
        production['iron-gear-wheel'] = 3
        production['transport-belt'] = 1
        require('episode_measurement').sample_all(60)
        local items = episode_state.item_production_metrics.items
        assert(items['iron-ore'].available == true)
        assert(items['iron-gear-wheel'].cumulative_items == 3)
        assert(items['transport-belt'].cumulative_items == 1)
        """
    )


def test_lua_validator_accepts_bounded_workflow_item_request() -> None:
    scenario = generate_mining_delivery_scenario(7)
    scenario["objective"]["workflow_items"] = ["iron-plate", "iron-gear-wheel", "transport-belt"]
    scenario["scenario_hash"] = scenario_hash(scenario)
    run_training_telemetry(
        "local scenario = " + _lua_literal(scenario) + "\n"
        "assert(require('scenario_validation').validate_scenario(scenario))\n"
        "scenario.objective.workflow_items[4] = 'iron-gear-wheel'\n"
        "local ok = pcall(function() require('scenario_validation').validate_scenario(scenario) end)\n"
        "assert(not ok)\n"
    )


def test_phase_stock_health_and_samples_exclude_foreign_and_destroyed_entities():
    run_training_telemetry('''
      defines.inventory.furnace_source, defines.inventory.furnace_result = 2, 3
      defines.entity_status.working, defines.entity_status.no_ingredients = 1, 2
      local machine = {valid=true, type='furnace', name='electric-furnace',
        force=training_force, surface=training_surface, status=1, energy=100, electric_network_id=1,
        get_inventory=function(id) return {get_item_count=function(item)
          if id == 2 and item == 'iron-ore' then return 10 end
          if id == 3 and item == 'iron-plate' then return 3 end
          return 0
        end} end}
      local foreign = {valid=true, type='furnace', force={}, surface=training_surface}
      local dead = {valid=false}
      episode_state.phase_entities = {iron={machine,foreign,dead}}
      local health = require('workflow_health')
      local role = function() return 'consumer' end
      health.sample(episode_state, training_surface, training_force, 60)
      machine.status = 2
      health.sample(episode_state, training_surface, training_force, 120)
      local result = health.snapshot(episode_state, training_surface, training_force, 120,
        {'iron-ore','iron-plate'}, role, {}, 100)
      assert(result.phases.iron.entities == 1 and result.phases.iron.machines == 1)
      assert(result.phases.iron.statuses.starved == 1)
      assert(result.phases.iron.stock.input.items['iron-ore'] == 10)
      assert(result.phases.iron.stock.output.items['iron-plate'] == 3)
      assert(result.phases.iron.machine_sample_ticks == 120)
      assert(result.phases.iron.working_sample_ticks == 60)
      assert(result.phases.iron.power.disconnected == 0)
      machine.get_inventory = function() error('inventory unavailable') end
      machine.electric_network_id = 0
      result = health.snapshot(episode_state, training_surface, training_force, 120,
        {'iron-ore','iron-plate'}, role, {}, 100)
      assert(not result.phases.iron.stock.input.available)
      assert(result.phases.iron.power.disconnected == 1)
      assert(result.phases.iron.machine_sample_ticks == 120, 'observing must not add samples')
    ''')


def test_consumption_is_separate_from_production_and_counter_reset_breaks_window():
    run_training_telemetry('''
      local consumed = 2
      stats.get_output_count = function(item) if item == 'iron-plate' then return consumed end; return 0 end
      local measurement = require('episode_measurement')
      measurement.sample_all(60)
      assert(episode_state.item_production_metrics.items['iron-plate'].sample_items == 5)
      assert(episode_state.item_consumption_metrics.items['iron-plate'].sample_items == 2)
      consumed, game.tick = 7, 120
      measurement.sample_all(120)
      assert(episode_state.item_consumption_metrics.items['iron-plate'].sample_items == 5)
      assert(episode_state.item_consumption_metrics.items['iron-plate'].window_end_tick == 120)
      consumed, game.tick = 1, 180
      measurement.sample_all(180)
      assert(not episode_state.item_consumption_metrics.items['iron-plate'].available)
      consumed, game.tick = 4, 240
      measurement.sample_all(240)
      assert(episode_state.item_consumption_metrics.items['iron-plate'].window_ticks == 0)
      consumed, game.tick = 6, 300
      measurement.sample_all(300)
      assert(episode_state.item_consumption_metrics.items['iron-plate'].sample_items == 2)
    ''')


def test_window_covers_600_episode_ticks_for_every_start_phase():
    run_training_telemetry('''
      local measurement = require('episode_measurement')
      for phase=0,59 do
        episode_state.started_tick = phase
        episode_state.last_sample_tick = phase
        episode_state.status = 'ready'
        episode_state.item_production_samples = nil
        episode_state.item_production_last_tick = nil
        episode_state.item_production_metrics = nil
        episode_state.rate_samples = {}
        episode_state.sink_rate_samples = {}
        episode_state.sustained_ticks = 0
        production['iron-plate'] = 0
        for elapsed=1,600 do
          game.tick = phase + elapsed
          production['iron-plate'] = math.floor(elapsed / 100)
          measurement.sample_all(game.tick)
          if elapsed < 60 then assert(episode_state.item_production_metrics == nil) end
        end
        local item = episode_state.item_production_metrics.items['iron-plate']
        assert(item.window_ticks == 600, 'incomplete window at start phase ' .. phase)
        assert(item.window_end_tick == phase + 600)
        assert(math.abs(item.window_rate_per_tick - 6/600) < 1e-9)
        local samples = #episode_state.item_production_samples['iron-plate'].samples
        measurement.sample_all(game.tick)
        assert(#episode_state.item_production_samples['iron-plate'].samples == samples)
      end
    ''')


def test_observation_finishes_paused_endpoint_sample_once():
    run_training_telemetry('''
      local measurement = require('episode_measurement')
      episode_state.started_tick = 37
      episode_state.last_sample_tick = 37
      episode_state.scenario.resource_patch.bounds = {x1=20,y1=20,x2=21,y2=21}
      storage.training_lab.report_sequence = 0
      local written, callback
      commands = {add_command=function(name, help, fn) callback=fn end}
      helpers = {
        json_to_table=function() return {version='1.1.0',request_id='test',episode_id='ep-1'} end,
        table_to_json=function(report) return report end,
        write_file=function(path, report) written=report end,
      }
      measurement.register_commands()
      game.tick = 37
      production['iron-plate'] = 0
      callback({parameter='mock'})
      assert(written.ok)
      for elapsed=1,599 do
        game.tick = 37 + elapsed
        production['iron-plate'] = math.floor(elapsed / 100)
        measurement.sample_all(game.tick)
      end
      game.tick = 637
      production['iron-plate'] = 6
      assert(episode_state.item_production_metrics.items['iron-plate'].window_ticks == 540)
      callback({parameter='mock'})
      assert(written.ok)
      assert(written.metrics.item_production.items['iron-plate'].window_ticks == 600)
      assert(written.metrics.item_production.items['iron-plate'].window_end_tick == 637)
      assert(episode_state.last_sample_tick == 637)
      callback({parameter='mock'})
      measurement.sample_all(637)
      assert(#episode_state.item_production_samples['iron-plate'].samples == 10)
    ''')


def test_separate_historical_output_successes_do_not_complete_joint_service():
    run_training_telemetry("""
        local primary_items, secondary_items = 0, 0
        sink_inventory.get_item_count = function() return primary_items end
        sink_inventory.remove = function() primary_items = 0 end
        local secondary_inventory = {
          get_item_count=function() return secondary_items end,
          remove=function() secondary_items = 0 end,
        }
        local secondary_entity = {valid=true, name='infinity-chest', type='container',
          unit_number=2, position={x=3,y=0}, surface=training_surface,
          get_inventory=function() return secondary_inventory end}
        training_surface.find_entities_filtered = function(filter)
          if filter.area and filter.area[1][1] > 1 then return {secondary_entity} end
          return {sink_entity}
        end
        episode_state.fixtures.secondary = {kind='item_sink', name='infinity-chest',
          unit_number=2, position={x=3,y=0}}
        local objective = episode_state.scenario.objective
        objective.target_rate_per_tick = 2/60
        objective.sustain_ticks = 1200
        objective.requirements = {{id='secondary', item='copper-plate',
          destination_fixture_id='secondary', target_rate_per_tick=2/60, sustain_ticks=1200}}
        production['copper-plate'] = 0
        local measurement = require('episode_measurement')
        for step=1,30 do
          primary_items = 2
          measurement.sample_all(step*60)
        end
        assert(episode_state.requirement_state.primary.closed)
        assert(episode_state.status == 'running')
        for step=31,60 do
          secondary_items = 2
          measurement.sample_all(step*60)
        end
        assert(not episode_state.requirement_state.primary.closed)
        assert(episode_state.requirement_state.secondary.closed)
        assert(episode_state.status == 'running', 'past success cannot mask lost service')
        assert(episode_state.joint_sustained_ticks == 0)
        for step=61,90 do
          primary_items, secondary_items = 2, 2
          measurement.sample_all(step*60)
        end
        assert(episode_state.status == 'completed')
        assert(episode_state.joint_sustained_ticks >= 1200)
        assert(episode_state.sustained_ticks == episode_state.joint_sustained_ticks)
    """)


def test_dropped_items_are_not_infrastructure_but_illegal_entities_still_fail():
    run_training_telemetry("""
        local dropped = {name='item-on-ground', type='item-entity', force={name='neutral'},
          position={x=100,y=100}}
        training_surface.find_entities = function() return {dropped} end
        local measurement = require('episode_measurement')
        local counts, forbidden, outside, overruns, efficiency = measurement.audit_entities(
          training_surface, training_force, episode_state, 60)
        assert(next(counts) == nil)
        assert(forbidden == 0 and outside == 0 and overruns == 0)
        assert(efficiency.ground_item_entities == 1)
        assert(efficiency.occupied_footprint_tiles == 0)
        local illegal = {name='unapproved', type='container', force=training_force,
          unit_number=9, position={x=0,y=0}}
        prototypes = {entity={}}
        training_surface.find_entities = function() return {dropped, illegal} end
        counts, forbidden, outside, overruns = measurement.audit_entities(
          training_surface, training_force, episode_state, 60)
        assert(counts.unapproved == 1 and forbidden == 1 and overruns == 1)
    """)


def test_phase_ownership_is_idempotent_and_does_not_transfer_on_retries():
    run_training_telemetry("""
        local built, next_unit = {}, 100
        package.loaded.training_geometry = {fits=function() return true end}
        training_surface.find_entities_filtered = function(filter)
          local found = {}
          for _, entity in pairs(built) do
            if not filter.name or entity.name == filter.name then found[#found+1] = entity end
          end
          return found
        end
        training_surface.create_entity = function(details)
          next_unit = next_unit + 1
          local entity = {valid=true, name=details.name, type='furnace',
            force=training_force, surface=training_surface, unit_number=next_unit,
            position=details.position}
          built[#built+1] = entity
          return entity
        end
        episode_state.scenario.constraints.allowed_entities = {'electric-furnace'}
        episode_state.scenario.construction_budget = {['electric-furnace']=2}
        local current_package
        helpers = {json_to_table=function() return current_package end}
        local execution = require('plan_execution')
        local function execute(phase, x)
          current_package = {authorization={approved_actions={'place_core_infrastructure'}},
            build_plan={surface=episode_state.surface_name, force=episode_state.force_name,
              phases={{name=phase, actions={{action_type='place_entity',entity='electric-furnace',
                position={x=x,y=0}}}}}}}
          execution.upload({episode_id='ep-1',upload_id='upload',chunk_index=1,chunk_count=1,chunk='mock'})
          return execution.execute_plan({episode_id='ep-1',request_id='test',upload_id='upload',
            confirmation_token='EXECUTE_TRAINING_PLAN'})
        end
        assert(execute('connected_workflow.iron',0).ok)
        local retry = execute('connected_workflow.iron2',0)
        assert(retry.execution.already_present_placements == 1)
        assert(next(episode_state.phase_entities['connected_workflow.iron2']) == nil)
        assert(execute('connected_workflow.iron2',6).ok)
        assert(episode_state.phase_entities['connected_workflow.iron'][101] == built[1])
        assert(episode_state.phase_entities['connected_workflow.iron2'][102] == built[2])
        local oversized = {phases={}}
        for i=1,17 do
          oversized.phases[i] = {name='phase'..i, actions={{action_type='place_entity',
            entity='electric-furnace', position={x=0,y=0}}}}
        end
        assert(not pcall(function()
          execution.plan_actions(oversized, episode_state, training_surface, training_force)
        end))
        assert(#built == 2, 'an oversized ownership ledger must fail before execution')
    """)


def test_phase_report_counts_only_surviving_entities_in_the_episode_scope():
    run_training_telemetry("""
        storage.training_lab.report_sequence = 0
        episode_state.scenario.resource_patch.bounds = {x1=20,y1=20,x2=21,y2=21}
        local owned = {valid=true, name='electric-furnace', type='furnace',
          surface=training_surface, force=training_force}
        local foreign = {valid=true, name='electric-furnace', type='furnace',
          surface={}, force=training_force}
        local ghost = {valid=true, name='entity-ghost', type='entity-ghost',
          surface=training_surface, force=training_force}
        episode_state.phase_entities = {['connected_workflow.iron2']={owned,foreign,ghost}}
        local written, callback
        commands = {add_command=function(name, help, fn) callback=fn end}
        helpers = {
          json_to_table=function() return {version='1.1.0',request_id='test',episode_id='ep-1'} end,
          table_to_json=function(report) return report end,
          write_file=function(path, report) written=report end,
        }
        require('episode_measurement').register_commands()
        callback({parameter='mock'})
        assert(written.ok)
        assert(written.metrics.live_entities_by_phase['connected_workflow.iron2']['electric-furnace'] == 1)
        owned.valid = false
        callback({parameter='mock'})
        assert(next(written.metrics.live_entities_by_phase['connected_workflow.iron2']) == nil)
    """)
