# Path: tests/test_atomic_removal_preflight.py
# Purpose: Exercise sandbox atomic remove-then-place behavior; player construction is tested separately as ghosts only.

from __future__ import annotations

from pathlib import Path
import subprocess

import pytest

from tests.support.lua_runtime import EXECUTOR, _HARNESS


def _run(
    tmp_path: Path,
    *,
    remove_name: str,
    remove_x: float = 0,
    foreign: bool = False,
    assertions: str,
) -> None:
    scenario = f"""
        dofile("{EXECUTOR.as_posix()}")
        add_entity("transport-belt", 0, 0)
        {f'add_entity("stone-furnace", 0.25, 0)' if foreign else ''}
        payload = {{
          authorization = {{ approved_actions = {{ "remove_entities", "place_core_infrastructure" }} }},
          build_plan = {{ surface = "planner-sandbox", force = "planner", atomic = true, phases = {{
            {{ name = "replace", actions = {{
              {{ action_type = "remove_entity", entity = "{remove_name}", position = {{ x = {remove_x}, y = 0 }} }},
              {{ action_type = "place_entity", entity = "fast-transport-belt", position = {{ x = 0, y = 0 }}, direction = "north" }},
            }} }},
          }} }},
        }}
        registered["build_layout_plan"]({{ parameter = "ignored" }})
        {assertions}
    """
    script = tmp_path / "atomic_removal_preflight.lua"
    script.write_text(_HARNESS + scenario, encoding="utf-8")
    result = subprocess.run(
        ["lua", str(script)], text=True, capture_output=True, check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_atomic_exact_remove_then_place_preflights_before_mutation(tmp_path: Path) -> None:
    _run(
        tmp_path,
        remove_name="transport-belt",
        assertions="""
          assert(captured_report.ok == true)
          assert(captured_report.removed_entities == 1)
          assert(captured_report.placed_entities == 1)
          assert(mutation_log[1] == "preflight:fast-transport-belt")
          assert(mutation_log[2] == "destroy:transport-belt")
          assert(mutation_log[3] == "create:fast-transport-belt")
          assert(#mutation_log == 3)
        """,
    )


def test_atomic_replacement_keeps_unrelated_overlap_blocking(tmp_path: Path) -> None:
    _run(
        tmp_path,
        remove_name="transport-belt",
        foreign=True,
        assertions="""
          assert(captured_report.ok == false)
          assert(captured_report.error == "atomic_footprint_blocked")
          assert(#mutation_log == 1)
          assert(mutation_log[1] == "preflight:fast-transport-belt")
        """,
    )


def test_execution_removes_only_the_exact_matched_entity(tmp_path: Path) -> None:
    assertions = """
      assert(captured_report.ok == true)
      assert(captured_report.removed_entities == 1)
      assert(count_valid("transport-belt") == 1)
    """
    scenario = f"""
      dofile("{EXECUTOR.as_posix()}")
      add_entity("transport-belt", 0, 0)
      add_entity("transport-belt", 0.55, 0)
      payload = {{
        authorization = {{ approved_actions = {{ "remove_entities", "place_core_infrastructure" }} }},
        build_plan = {{ surface = "planner-sandbox", force = "planner", atomic = true, phases = {{
          {{ name = "replace", actions = {{
            {{ action_type = "remove_entity", entity = "transport-belt", position = {{ x = 0, y = 0 }} }},
            {{ action_type = "place_entity", entity = "fast-transport-belt", position = {{ x = 0, y = 0 }}, direction = "north" }},
          }} }},
        }} }},
      }}
      registered["build_layout_plan"]({{ parameter = "ignored" }})
      {assertions}
    """
    script = tmp_path / "exact_removal.lua"
    script.write_text(_HARNESS + scenario, encoding="utf-8")
    result = subprocess.run(["lua", str(script)], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr or result.stdout


def test_malformed_atomic_removal_fails_before_any_mutation(tmp_path: Path) -> None:
    scenario = f"""
      dofile("{EXECUTOR.as_posix()}")
      add_entity("transport-belt", 0, 0)
      payload = {{
        authorization = {{ approved_actions = {{ "remove_entities", "place_core_infrastructure" }} }},
        build_plan = {{ surface = "planner-sandbox", force = "planner", atomic = true, phases = {{
          {{ name = "replace", actions = {{
            {{ action_type = "remove_entity", entity = "transport-belt", position = {{ y = 0 }} }},
            {{ action_type = "place_entity", entity = "fast-transport-belt", position = {{ x = 0, y = 0 }}, direction = "north" }},
          }} }},
        }} }},
      }}
      registered["build_layout_plan"]({{ parameter = "ignored" }})
      assert(captured_report.ok == false)
      assert(#mutation_log == 0)
      assert(count_valid("transport-belt") == 1)
    """
    script = tmp_path / "malformed_removal.lua"
    script.write_text(_HARNESS + scenario, encoding="utf-8")
    result = subprocess.run(["lua", str(script)], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr or result.stdout


def test_overlapping_atomic_placements_fail_before_partial_execution(tmp_path: Path) -> None:
    scenario = f"""
      dofile("{EXECUTOR.as_posix()}")
      payload = {{
        authorization = {{ approved_actions = {{ "place_core_infrastructure" }} }},
        build_plan = {{ surface = "planner-sandbox", force = "planner", atomic = true, phases = {{
          {{ name = "overlap", actions = {{
            {{ action_type = "place_entity", entity = "transport-belt", position = {{ x = 0, y = 0 }}, direction = "north" }},
            {{ action_type = "place_entity", entity = "fast-transport-belt", position = {{ x = 0, y = 0 }}, direction = "north" }},
          }} }},
        }} }},
      }}
      registered["build_layout_plan"]({{ parameter = "ignored" }})
      assert(captured_report.ok == false)
      assert(captured_report.failed_placements == 1)
      assert(count_valid("transport-belt") == 0)
      assert(count_valid("fast-transport-belt") == 0)
      assert(#mutation_log == 2)
      assert(mutation_log[1] == "preflight:transport-belt")
      assert(mutation_log[2] == "preflight:fast-transport-belt")
    """
    script = tmp_path / "overlapping_placements.lua"
    script.write_text(_HARNESS + scenario, encoding="utf-8")
    result = subprocess.run(["lua", str(script)], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr or result.stdout


def test_factorio_2_east_rotates_rectangular_atomic_footprints(tmp_path: Path) -> None:
    scenario = f"""
      dofile("{EXECUTOR.as_posix()}")
      payload = {{
        authorization = {{ approved_actions = {{ "place_core_infrastructure" }} }},
        build_plan = {{ surface = "planner-sandbox", force = "planner", atomic = true, phases = {{
          {{ name = "overlap", actions = {{
            {{ action_type = "place_entity", entity = "rectangular-machine", position = {{ x = 0, y = 0 }}, direction = "east" }},
            {{ action_type = "place_entity", entity = "rectangular-machine", position = {{ x = 0, y = 2 }}, direction = "east" }},
          }} }},
        }} }},
      }}
      registered["build_layout_plan"]({{ parameter = "ignored" }})
      assert(captured_report.ok == false)
      assert(captured_report.failed_placements == 1)
      assert(count_valid("rectangular-machine") == 0)
      assert(#mutation_log == 2)
      assert(mutation_log[1] == "preflight:rectangular-machine")
      assert(mutation_log[2] == "preflight:rectangular-machine")
    """
    script = tmp_path / "factorio_2_cardinal_footprint.lua"
    script.write_text(_HARNESS + scenario, encoding="utf-8")
    result = subprocess.run(["lua", str(script)], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr or result.stdout


@pytest.mark.parametrize(
    ("remove_name", "remove_x"),
    [("stone-furnace", 0), ("transport-belt", 0.25)],
)
def test_unmatched_removal_never_creates_a_preflight_hole(
    tmp_path: Path, remove_name: str, remove_x: float,
) -> None:
    _run(
        tmp_path,
        remove_name=remove_name,
        remove_x=remove_x,
        assertions="""
          assert(captured_report.ok == false)
          assert(#mutation_log == 1)
          assert(mutation_log[1] == "preflight:fast-transport-belt")
        """,
    )


def test_flying_robot_does_not_block_ghost_placement(tmp_path: Path) -> None:
    """A logistic robot crossing the target tile has an empty collision mask
    and must not read as real infrastructure (live run of 2026-08-24 18:47
    killed a promoted pipe line on exactly this false occupant)."""
    scenario = f"""
        dofile("{EXECUTOR.as_posix()}")
        add_entity("transport-belt", 4, 0)
        local robot = {{
          name = "logistic-robot", type = "logistic-robot",
          position = {{ x = 8, y = 0 }}, force = force, valid = true,
          prototype = {{ collision_mask = {{ layers = {{}} }} }},
        }}
        entities[#entities + 1] = robot
        payload = {{
          authorization = {{ approved_actions = {{ "place_core_infrastructure" }} }},
          build_plan = {{ surface = "planner-sandbox", force = "planner", phases = {{
            {{ name = "p", actions = {{
              {{ action_type = "place_entity", entity = "transport-belt",
                 position = {{ x = 8, y = 0 }}, direction = "north" }},
            }} }},
          }} }},
        }}
        registered["build_layout_plan"]({{ parameter = "ignored" }})
        assert(captured_report.ok == true, captured_report.error)
        assert(captured_report.placed_entities == 1)
    """
    script = tmp_path / "flying_robot.lua"
    script.write_text(_HARNESS + scenario, encoding="utf-8")
    result = subprocess.run(["lua", str(script)], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr or result.stdout


@pytest.mark.parametrize("existing_ghost", [False, True])
@pytest.mark.parametrize("direction", ["north", "west"])
def test_atomic_belt_reuse_checks_existing_direction_before_any_placement(
    tmp_path: Path, existing_ghost: bool, direction: str,
) -> None:
    # Wave 41 d260: the red lab belt and the saved steam route needed
    # different directions at (4.5, -27.5). The earlier steam ghosts must wait.
    scenario = f"""
      dofile("{EXECUTOR.as_posix()}")
      local occupied_name = {"'entity-ghost'" if existing_ghost else "'transport-belt'"}
      add_entity(occupied_name, 4.5, -27.5)
      local existing = entities[1]
      existing.ghost_name = {"'transport-belt'" if existing_ghost else "nil"}
      payload = {{
        authorization = {{ approved_actions = {{ "project_more_ghosts" }} }},
        build_plan = {{ surface = "planner-sandbox", force = "planner", atomic = true, phases = {{
          {{ name = "steam-unit", actions = {{
            {{ action_type = "place_ghost", entity = "transport-belt",
               position = {{ x = 3.5, y = -27.5 }}, direction = "west" }},
            {{ action_type = "place_ghost", entity = "transport-belt",
               position = {{ x = 4.5, y = -27.5 }}, direction = "{direction}" }},
          }} }},
        }} }},
      }}
      registered["build_layout_plan"]({{ parameter = "ignored" }})
      assert(existing.valid and existing.direction == defines.direction.north)
      if "{direction}" == "west" then
        assert(captured_report.ok == false)
        assert(captured_report.error == "atomic_footprint_blocked")
        assert(captured_report.placement_failures[1].reason == "direction_mismatch")
        assert(captured_report.placement_failures[1].position.x == 4.5)
        assert(captured_report.placed_ghosts == 0)
        assert(#mutation_log == 1 and mutation_log[1] == "preflight:transport-belt")
      else
        assert(captured_report.ok == true)
        assert(captured_report.placed_ghosts == 1 and captured_report.already_present_ghosts == 1)
      end
    """
    script = tmp_path / "atomic_belt_direction.lua"
    script.write_text(_HARNESS + scenario, encoding="utf-8")
    result = subprocess.run(["lua", str(script)], text=True, capture_output=True, check=False)
    assert result.returncode == 0, result.stderr or result.stdout


@pytest.mark.parametrize("existing_ghost", [False, True])
@pytest.mark.parametrize("existing_role", ["input", "output"])
def test_atomic_underground_reuse_checks_endpoint_role(tmp_path: Path, existing_ghost: bool, existing_role: str) -> None:
    # The recorded Wave 41 advanced-circuit packet needs this south-facing
    # input. Model both a compatible endpoint and a prior route's output.
    scenario = f"""
      dofile("{EXECUTOR.as_posix()}")
      prototype("underground-belt")
      prototypes.entity["underground-belt"].type = "underground-belt"
      add_entity({"'entity-ghost'" if existing_ghost else "'underground-belt'"}, 40.5, -46.5)
      local existing = entities[1]
      existing.ghost_name = {"'underground-belt'" if existing_ghost else "nil"}
      existing.direction = defines.direction.south
      existing.belt_to_ground_type = "{existing_role}"
      payload = {{
        authorization = {{ approved_actions = {{ "project_more_ghosts" }} }},
        build_plan = {{ surface = "planner-sandbox", force = "planner", atomic = true, phases = {{
          {{ name = "circuit-plastic-feed", actions = {{
            {{ action_type = "place_ghost", entity = "transport-belt",
               position = {{ x = 40.5, y = -47.5 }}, direction = "south" }},
            {{ action_type = "place_ghost", entity = "underground-belt",
               position = {{ x = 40.5, y = -46.5 }}, direction = "south", underground_type = "input" }},
          }} }},
        }} }},
      }}
      registered["build_layout_plan"]({{ parameter = "ignored" }})
      assert(existing.valid and existing.belt_to_ground_type == "{existing_role}")
      if "{existing_role}" == "output" then
        assert(captured_report.ok == false)
        assert(captured_report.error == "atomic_footprint_blocked")
        assert(captured_report.placement_failures[1].reason == "underground_type_mismatch:expected=input,actual=output")
        assert(captured_report.placed_ghosts == 0)
        assert(#mutation_log == 1 and mutation_log[1] == "preflight:transport-belt")
      else
        assert(captured_report.ok == true)
        assert(captured_report.placed_ghosts == 1 and captured_report.already_present_ghosts == 1)
      end
    """
    script = tmp_path / "atomic_underground_endpoint.lua"
    script.write_text(_HARNESS + scenario, encoding="utf-8")
    result = subprocess.run(["lua", str(script)], text=True, capture_output=True, check=False)
    assert result.returncode == 0, result.stderr or result.stdout
