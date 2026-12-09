# Path: tests/test_training_item_telemetry_lua.py
# Purpose: Verify bounded read-only per-item production measurements in disposable episodes.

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
