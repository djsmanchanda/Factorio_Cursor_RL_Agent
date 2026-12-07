# Path: tests/test_underground_pairing_native.py | Purpose: Check underground pairing and ghost placement on the portless Factorio 2.1.26 runtime.

from __future__ import annotations

import itertools
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from orchestrator import live_base
from planners.belt_bridge import UNDERGROUND_REACH
from planners.underground_pairing import UndergroundEndpoint, pairing_conflicts, resolve_pairs

_REACH = {name.replace("transport-belt", "underground-belt"): n for name, n in UNDERGROUND_REACH.items()}
_PROTOTYPES = tuple(_REACH)
_DIRECTIONS = ("north", "east", "south", "west")
_ROLES = ("input", "output")

# An endpoint state is (prototype index, facing clockwise from north, role).
_EAST_INPUT = (0, 1, 0)
_EAST_OUTPUT = (0, 1, 1)
_WEST_INPUT = (0, 3, 0)
_WEST_OUTPUT = (0, 3, 1)


def _cases():
    def case(states, positions, order, *, turns=0, direct=False, reinsert=()):
        dx, dy = ((1, 0), (0, 1), (-1, 0), (0, -1))[turns]
        return {
            "endpoints": [
                [dx * offset, dy * offset, prototype, (facing + turns) % 4, role]
                for offset, (prototype, facing, role) in zip(positions, states, strict=True)
            ],
            # Lua uses 1-based indices. A negative index deletes the endpoint.
            "order": [i + 1 for i in order],
            "reinsert": [i + 1 for i in reinsert],
            "direct": direct,
        }

    same_tier = (_EAST_INPUT, _EAST_OUTPUT, _WEST_INPUT, _WEST_OUTPUT)
    states3 = (*same_tier, (0, 0, 0), (0, 0, 1), (1, 1, 0), (1, 1, 1))
    for states in itertools.product(states3, repeat=3):
        for order in itertools.permutations(range(3)):
            yield case(states, (0, 2, 4), order, reinsert=(1,))
    for states in itertools.product(same_tier, repeat=4):
        for order in itertools.permutations(range(4)):
            yield case(states, (0, 1, 3, 5), order, reinsert=(1, 2))
    for turns, direct in itertools.product(range(4), (False, True)):
        yield case((_EAST_INPUT, _WEST_OUTPUT, _WEST_INPUT, _EAST_OUTPUT),
                   (0, 1, 3, 5), (1, 2, 0, 3), turns=turns, direct=direct, reinsert=(1, 2))
        yield case((_EAST_INPUT, _WEST_OUTPUT, _EAST_OUTPUT),
                   (0, 2, 4), (0, 1, 2), turns=turns, direct=direct, reinsert=(1,))
        for tier, reach in enumerate(_REACH.values()):
            for distance in (reach, reach + 1):
                yield case(((tier, 1, 0), (tier, 1, 1)), (0, distance), (1, 0), turns=turns, direct=direct)
    for order in ((2, 0, 1), (2, 1, 0)):
        yield case((_EAST_INPUT, _EAST_OUTPUT, _WEST_INPUT), (0, 4, 5), order)


_CONTROL = r"""
local case_json = require("cases")
local occupancy_query = require("occupancy_query")
script.on_nth_tick(1, function(event)
  if event.tick ~= 1 then return end
  local surface = game.surfaces[1]
  local names = {"underground-belt", "fast-underground-belt", "express-underground-belt", "turbo-underground-belt"}
  local directions = {defines.direction.north, defines.direction.east, defines.direction.south, defines.direction.west}
  local cases = helpers.json_to_table(case_json)
  local results = {}
  for _, case in ipairs(cases) do
    local entities = {}
    local snapshots = {}
    local function inspect()
      local state = {}
      for i = 1, #case.endpoints do
        local entity = entities[i]
        if entity then
          local other = entity.underground_belt_neighbour
          local peer = 0
          if other then
            for j, candidate in pairs(entities) do
              if other == candidate then peer = j end
            end
            assert(peer > 0, "neighbour leaked from a different case")
          end
          state[i] = {entity.direction, entity.belt_to_ground_type, peer}
        else
          state[i] = false
        end
      end
      snapshots[#snapshots + 1] = state
    end
    local function place(i)
      local endpoint = case.endpoints[i]
      local position = {endpoint[1] + 0.5, endpoint[2] + 0.5}
      surface.set_tiles({{name = "landfill", position = position}})
      local prototype = names[endpoint[3] + 1]
      entities[i] = assert(surface.create_entity{
        name = case.direct and prototype or "entity-ghost",
        inner_name = prototype,
        position = position,
        direction = directions[endpoint[4] + 1],
        type = endpoint[5] == 0 and "input" or "output",
        force = "player",
      })
      inspect()
    end
    for _, i in ipairs(case.order) do place(i) end
    if not case.direct then
      for j = #case.order, 1, -1 do
        local i = case.order[j]
        local _, entity = entities[i].revive()
        entities[i] = assert(entity)
        inspect()
      end
    end
    for _, i in ipairs(case.reinsert) do
      entities[i].destroy()
      entities[i] = nil
      inspect()
      place(i)
      if not case.direct then
        local _, entity = entities[i].revive()
        entities[i] = assert(entity)
        inspect()
      end
    end
    for _, entity in pairs(entities) do entity.destroy() end
    results[#results + 1] = snapshots
  end
  helpers.write_file("pairing.json", helpers.table_to_json(results), false)

  for _, endpoint in ipairs({{x = 12.5, role = "input"}, {x = 15.5, role = "output"}}) do
    local position = {endpoint.x, 12.5}
    surface.set_tiles({{name = "landfill", position = position}})
    assert(surface.create_entity{
      name = "entity-ghost", inner_name = names[1], position = position,
      direction = defines.direction.east, type = endpoint.role, force = "player",
    })
  end
  occupancy_query({print = function(value) helpers.write_file("occupancy.txt", value, false) end})
end)
"""


def _engine_run(root: Path, binary: str, data: Path, cases: list[dict], query: str) -> list:
    package = root / "mods" / "pairing_probe_1.0.0"
    package.mkdir(parents=True)
    write = root / "write"
    write.mkdir()
    config, save = root / "config.ini", root / "fixture.zip"
    config.write_text(f"[path]\nread-data={data}\nwrite-data={write}\n", encoding="utf-8")
    (package / "info.json").write_text(json.dumps({
        "name": "pairing_probe", "version": "1.0.0", "title": "Pairing probe", "author": "test",
        "factorio_version": "2.1", "dependencies": ["space-age"],
    }), encoding="utf-8")
    (package.parent / "mod-list.json").write_text(json.dumps({"mods": [
        {"name": name, "enabled": True} for name in ("base", "elevated-rails", "quality", "space-age", "pairing_probe")
    ]}), encoding="utf-8")
    (package / "cases.lua").write_text(f"return [=[{json.dumps(cases, separators=(',', ':'))}]=]", encoding="utf-8")
    (package / "occupancy_query.lua").write_text(f"return function(rcon)\n{query}\nend\n", encoding="utf-8")
    (package / "control.lua").write_text(_CONTROL, encoding="utf-8")
    common = [binary, "--config", str(config), "--mod-directory", str(package.parent)]
    assert subprocess.check_output([*common, "--version"], text=True, timeout=10).splitlines()[0].startswith(
        "Version: 2.1.26 (build 88119,"
    )
    for args in (["--create", str(save), "--map-gen-seed", "1"],
                 ["--benchmark", str(save), "--benchmark-ticks", "2"]):
        result = subprocess.run([*common, *args], text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=60)
        (root / f"{args[0][2:]}.log").write_text(result.stdout, encoding="utf-8")
        assert result.returncode == 0, result.stdout[-3500:]
    return json.loads((write / "script-output" / "pairing.json").read_text(encoding="utf-8"))


def _steps(case):
    yield from (("add", i) for i in case["order"])
    if not case["direct"]:
        yield from (("revive", i) for i in reversed(case["order"]))
    for i in case["reinsert"]:
        yield "delete", i
        yield "add", i
        if not case["direct"]:
            yield "revive", i


@pytest.mark.integration
@pytest.mark.lua
def test_factorio_2125_underground_pairing(tmp_path: Path, monkeypatch) -> None:
    runtime = Path.home() / ".local/share/factorio-rl/runtime/factorio-2.1.26"
    binary = os.getenv("FACTORIO_PAIRING_BINARY", str(runtime / "bin/x64/factorio"))
    data = Path(os.getenv("FACTORIO_PAIRING_READ_DATA", str(runtime / "data")))
    if not shutil.which(binary) or not (data / "space-age" / "info.json").is_file():
        pytest.skip("requires the private Factorio 2.1.26 runtime or matching FACTORIO_PAIRING_BINARY and read-data")
    cases = list(_cases())
    query = []
    monkeypatch.setattr(live_base, "_sc", lambda _client, lua: query.append(lua) or "")
    live_base.transport_occupancy_snapshot(object(), "nauvis", (12, 12), (16, 13))
    observations = _engine_run(tmp_path, binary, data, cases, query[0])
    occupancy_reply = (tmp_path / "write" / "script-output" / "occupancy.txt").read_text(encoding="utf-8")
    monkeypatch.setattr(live_base, "_sc", lambda *_: occupancy_reply)
    snapshot = live_base.transport_occupancy_snapshot(object(), "nauvis", (12, 12), (16, 13))
    assert {(o.tiles, o.direction, o.underground_type) for o in snapshot.occupancy.occupants
            if o.category == "entity_ghost"} == {
        (frozenset({(12, 12)}), "east", "input"),
        (frozenset({(15, 12)}), "east", "output"),
    }
    checks = {"cases": len(cases), "snapshots": 0, "ghost_placements": 0, "ghost_reversals": 0,
              "direct_placements": 0, "direct_reversals": 0, "revivals": 0, "deletions": 0}
    for case, snapshots in zip(cases, observations, strict=True):
        expected = {
            i: UndergroundEndpoint((x, y), _PROTOTYPES[tier], _DIRECTIONS[facing], _ROLES[role])
            for i, (x, y, tier, facing, role) in enumerate(case["endpoints"], start=1)
        }
        previous = {}
        for (action, i), snapshot in zip(_steps(case), snapshots, strict=True):
            context = (case, action, i, previous, snapshot)
            current = {}
            engine_pairs = {}
            for slot, row in enumerate(snapshot, start=1):
                if row is False:
                    continue
                facing, role, peer = row
                endpoint = expected[slot]
                current[slot] = UndergroundEndpoint(endpoint.tile, endpoint.name, _DIRECTIONS[facing // 4], role)
                if peer:
                    assert snapshot[peer - 1][2] == slot, context
                    if role == "input":
                        engine_pairs[endpoint.tile] = expected[peer].tile
            assert resolve_pairs(current.values(), _REACH) == engine_pairs, context
            checks["snapshots"] += 1
            if action == "add":
                declared = {**previous, i: expected[i]}
                reversed_ = current != declared
                if case["direct"]:
                    checks["direct_placements"] += 1
                    checks["direct_reversals"] += reversed_
                else:
                    checked = pairing_conflicts(tuple(previous.values()), (expected[i],), {}, _REACH)
                    assert any("can reverse opposite-flow" in conflict for conflict in checked) == reversed_, context
                    checks["ghost_placements"] += 1
                    checks["ghost_reversals"] += reversed_
            else:
                checks["revivals" if action == "revive" else "deletions"] += 1
                if action == "revive":
                    assert current == previous, context
            previous = current
    assert checks["ghost_reversals"] and checks["direct_reversals"]
    (tmp_path / "qualification.json").write_text(json.dumps(checks, indent=2) + "\n", encoding="utf-8")
