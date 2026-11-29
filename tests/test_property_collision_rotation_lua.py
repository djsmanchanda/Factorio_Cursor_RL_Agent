# Path: tests/test_property_collision_rotation_lua.py | Purpose: Prove the executor's oriented collision box is the rotated north box for every lattice box and direction.

"""Collision boxes rotate with their entity: a bounded proof over the executor.

``factorio_mod/layout_executor.lua``'s ``oriented_collision_area`` was fixed
three times (c37ff36e, 5b65dea0, db67bff8) for treating south like north and
west like east, and each fix stayed on a branch recorded only as history, so
the atomic preflight kept refusing legal south- and west-facing offshore pumps.

The property: for a prototype box ``[l, t, r, b]`` facing direction ``d``, the
area is the axis-aligned bound of the box corners turned ``d`` quarter turns
clockwise (east = one turn), inset by 0.001; a diagonal facing returns an area
containing every quarter-turn rotation (the executor's radius square makes no
claim about 45-degree corners, and no planner emits a diagonal facing).

Proof shape and assumptions:

* Exhaustive: every box with corners on the quarter-tile lattice in [-2, 2]
  (136 x 136 = 18496 boxes) x 4 cardinal and 4 diagonal facings, run through
  the production function itself, extracted from the loaded module.
* Generalisation to every real box: for ``l < r`` and ``t < b`` the oracle is a
  fixed signed permutation of ``(l, t, r, b)`` per facing, hence linear. The
  executor's cardinal branches are also straight-line signed permutations
  (assumption: no branch reads anything but the four coordinates, checked by
  reading the function). Two linear maps on R^4 agreeing on a spanning set are
  equal, and the lattice contains a basis, so agreement on the lattice proves
  agreement for all well-formed boxes.
"""

from __future__ import annotations

import itertools
import subprocess
from pathlib import Path
import shlex
import sys

import pytest

from tests.test_atomic_removal_preflight import EXECUTOR, _HARNESS

LATTICE = [step / 4 for step in range(-8, 9)]
CARDINAL = {"north": (0, 0), "east": (4, 1), "south": (8, 2), "west": (12, 3)}
DIAGONAL = {"northeast": 2, "southeast": 6, "southwest": 10, "northwest": 14}
INSET = 0.001
# Factorio 2.1.25 runtime prototype, after the engine's coordinate quantisation.
OFFSHORE_PUMP = ((-0.59765625, -1.046875), (0.59765625, 0.296875))

_EXTRACT = r"""
defines.direction.northeast, defines.direction.southeast = 2, 6
defines.direction.southwest, defines.direction.northwest = 10, 14
dofile("{executor}")

-- The function is module-local; find it through the registered commands' upvalues.
local function find_local(wanted)
  local queue, seen, head = {{}}, {{}}, 1
  for _, callback in pairs(registered) do queue[#queue + 1] = callback end
  while head <= #queue do
    local candidate = queue[head]
    head = head + 1
    if type(candidate) == "function" and not seen[candidate] then
      seen[candidate] = true
      local index = 1
      while true do
        local name, value = debug.getupvalue(candidate, index)
        if name == nil then break end
        if name == wanted and type(value) == "function" then return value end
        if type(value) == "function" then queue[#queue + 1] = value end
        index = index + 1
      end
    end
  end
  error("module-local function not found: " .. wanted)
end

local oriented = find_local("oriented_collision_area")
prototypes.entity.probe = {{ collision_mask = {{ layers = {{ object = true }} }} }}
local function area(left, top, right, bottom, direction)
  prototypes.entity.probe.collision_box = {{ left_top = {{ x = left, y = top }}, right_bottom = {{ x = right, y = bottom }} }}
  local box = oriented({{ entity = "probe", position = {{ x = 0, y = 0 }} }}, direction)
  return string.format("%.6f %.6f %.6f %.6f", box[1][1], box[1][2], box[2][1], box[2][2])
end
local lattice, directions = {{}}, {{ 0, 2, 4, 6, 8, 10, 12, 14 }}
for step = -8, 8 do lattice[#lattice + 1] = step / 4 end
for _, left in ipairs(lattice) do for _, right in ipairs(lattice) do if left < right then
  for _, top in ipairs(lattice) do for _, bottom in ipairs(lattice) do if top < bottom then
    for _, direction in ipairs(directions) do
      print(left, top, right, bottom, direction, area(left, top, right, bottom, direction))
    end
  end end end
end end end
"""


def _turn(point, turns):
    x, y = point
    for _ in range(turns):
        x, y = -y, x  # clockwise on screen axes (y grows south)
    return x, y


def rotated_bounds(left, top, right, bottom, turns):
    corners = [_turn(corner, turns) for corner in itertools.product((left, right), (top, bottom))]
    xs, ys = [x for x, _ in corners], [y for _, y in corners]
    return min(xs), min(ys), max(xs), max(ys)


def oracle(left, top, right, bottom, direction):
    """Expected area for a cardinal facing, or the bound every rotation must fit in."""
    for code, turns in CARDINAL.values():
        if direction == code:
            x1, y1, x2, y2 = rotated_bounds(left, top, right, bottom, turns)
            return "exact", (x1 + INSET, y1 + INSET, x2 - INSET, y2 - INSET)
    bounds = [rotated_bounds(left, top, right, bottom, turns) for turns in range(4)]
    return "contains", (
        min(b[0] for b in bounds) + INSET, min(b[1] for b in bounds) + INSET,
        max(b[2] for b in bounds) - INSET, max(b[3] for b in bounds) - INSET,
    )


def _run_lua(tmp_path: Path, body: str) -> str:
    script = tmp_path / "rotation.lua"
    script.write_text(_HARNESS + body, encoding="utf-8")
    result = subprocess.run(["lua", str(script)], text=True, capture_output=True, check=False)
    assert result.returncode == 0, result.stderr or result.stdout
    return result.stdout


def test_oriented_collision_area_exhausts_the_quarter_tile_lattice(tmp_path: Path) -> None:
    output = _run_lua(tmp_path, _EXTRACT.format(executor=EXECUTOR.as_posix()))
    checked, mismatches = 0, []
    for line in output.splitlines():
        left, top, right, bottom, direction, *area = (float(part) for part in line.split())
        mode, expected = oracle(left, top, right, bottom, int(direction))
        if mode == "exact":
            ok = all(abs(a - e) < 1e-6 for a, e in zip(area, expected))
        else:
            ok = all(a <= e + 1e-6 for a, e in zip(area[:2], expected[:2])) and all(
                a >= e - 1e-6 for a, e in zip(area[2:], expected[2:]))
        checked += 1
        if not ok:
            mismatches.append((left, top, right, bottom, int(direction), tuple(area), mode, expected))
    boxes = sum(1 for a, b in itertools.combinations(LATTICE, 2)) ** 2
    assert checked == boxes * 8 == 147968, checked
    replay = shlex.join([sys.executable, "-m", "pytest", str(Path(__file__).relative_to(Path(__file__).parents[1]))])
    assert not mismatches, (
        f"{len(mismatches)}/{checked} oriented areas differ from the rotated box; first: {mismatches[0]}\n"
        f"  replay: {replay}"
    )


@pytest.mark.parametrize("direction,pipe", [
    ("north", (0, 1)), ("east", (-1, 0)), ("south", (0, -1)), ("west", (1, 0)),
])
@pytest.mark.parametrize("off_grid", [False, True], ids=["aligned", "snapped"])
def test_offshore_pump_leaves_its_output_pipe_clear_in_every_facing(
    tmp_path: Path, direction: str, pipe: tuple[int, int], off_grid: bool,
) -> None:
    """The live 2026-11-07 refusal: an atomic plan with a pump and its connector pipe."""
    (left, top), (right, bottom) = OFFSHORE_PUMP
    # Move both requests toward each other without leaving their native tiles.
    offset = 0.375 if off_grid else 0.0
    pump_x, pump_y = (0.5 + offset * axis for axis in pipe)
    pipe_x, pipe_y = (0.5 + (1 - offset) * axis for axis in pipe)
    _run_lua(tmp_path, f"""
      prototypes.entity["offshore-pump"] = {{type = "offshore-pump", tile_width = 1, tile_height = 1,
        collision_box = {{{{{left}, {top}}}, {{{right}, {bottom}}}}}, collision_mask = {{layers = {{object = true}}}}}}
      prototypes.entity.pipe = {{type = "pipe", tile_width = 1, tile_height = 1,
        collision_box = {{{{-0.4, -0.4}}, {{0.4, 0.4}}}},
        collision_mask = {{layers = {{object = true}}}}}}
      dofile("{EXECUTOR.as_posix()}")
      payload = {{authorization = {{approved_actions = {{"place_core_infrastructure"}}}},
        build_plan = {{surface = "planner-sandbox", force = "planner", atomic = true, phases = {{{{
          name = "water", actions = {{
            {{action_type = "place_entity", entity = "offshore-pump", position = {{x = {pump_x}, y = {pump_y}}}, direction = "{direction}"}},
            {{action_type = "place_entity", entity = "pipe", position = {{x = {pipe_x}, y = {pipe_y}}}}}}}
        }}}}}}}}
      registered.build_layout_plan({{parameter = "ignored"}})
      assert(captured_report.ok == true, tostring(captured_report.error))
    """)


def test_atomic_placement_reuses_snapped_identity_and_explicit_actions_keep_exact_positions(
    tmp_path: Path,
) -> None:
    _run_lua(tmp_path, f"""
      prototypes.entity["transport-belt"].tile_width = 1
      prototypes.entity["transport-belt"].tile_height = 1
      dofile("{EXECUTOR.as_posix()}")
      local held = add_entity("transport-belt", -1.5, 0.5)
      local action = {{action_type = "place_entity", entity = "transport-belt",
        position = {{x = -1.125, y = 0.125}}}}
      payload = {{authorization = {{approved_actions = {{"place_core_infrastructure", "remove_entities"}}}},
        build_plan = {{surface = "planner-sandbox", force = "planner", atomic = true,
          phases = {{{{name = "identity", actions = {{action}}}}}}}}}}
      registered.build_layout_plan({{parameter = "ignored"}})
      assert(captured_report.ok and captured_report.already_present_entities == 1)
      assert(captured_report.placed_entities == 0 and held.valid)

      action.action_type = "configure_entity"
      registered.build_layout_plan({{parameter = "ignored"}})
      assert(captured_report.ok == false and captured_report.failed_entities == 1)

      action.action_type = "remove_entity"
      registered.build_layout_plan({{parameter = "ignored"}})
      assert(captured_report.ok and held.valid)
      action.position = {{x = -1.5, y = 0.5}}
      registered.build_layout_plan({{parameter = "ignored"}})
      assert(captured_report.ok and not held.valid)
    """)
