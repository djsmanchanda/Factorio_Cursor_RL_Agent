# Path: tests/test_forge_armory.py | Purpose: Check Aquilo's assembly lines, inserters and real 2.1.28 fluid ports.
import json
from math import floor

import pytest

from tests.support.forge_ops import load, run_lua
from tests.test_forge_aquilo import engine, game, stage


def test_armory(tmp_path):
    check = load("check_plan")
    plans = [[] for _ in range(4)]
    for line in run_lua("forge_armory.lua", preferred="luajit").splitlines():
        turn, name, x, y, d, recipe, io, item = line.split()
        plans[int(turn)].append([name, float(x), float(y), int(d), "works", 1, recipe, io, item])
    for turn, rows in enumerate(plans):
        # Terminate the cell's three external ports and supply power in this
        # isolated plan. Terrain selection, wells and grid routing need a game.
        def put(name, x, y, d=0):
            x, y = check.turn(x, y, 4 * turn)
            rows.append([name, x, y, (d + 4 * turn) % 16, "fixture", 2])

        for x, y in ((3, -9), (20, -9), (4, 8), (21, 7)):
            put("substation", x, y)
        put("pipe", .5, 1.5)
        put("pipe", -.5, 1.5)
        put("pumpjack", -2.5, .5, 4)
        for y in range(-5, 0):
            put("pipe", 10.5, y + .5)
        put("pumpjack", 11.5, -6.5, 8)
        put("pipe", 4.5, -7.5)
        put("offshore-pump", 4.5, -8.5)
        path = tmp_path / "plan.json"
        path.write_text(json.dumps({"ents": rows}))
        assert check.main(path) == 0
        systems, _ = check.pipes(check.load(path))
        cold = next(c for _, c in systems if "fluoroketone-cooling:cold" in c)
        hot = next(c for _, c in systems if "fluoroketone-cooling:hot" in c)
        assert {"quantum-processor:cold", "railgun-turret:cold", "cryogenic-science-pack:cold"} <= cold.keys()
        assert {"quantum-processor:hot", "cryogenic-science-pack:hot"} <= hot.keys()
        tiles = {}
        for row in rows:
            n, x, y = row[:3]
            width, height = check.SIZE.get(n, (1, 1))
            for i in range(width):
                for j in range(height):
                    tiles[floor(x - width / 2) + i, floor(y - height / 2) + j] = row[6] if n in ("electromagnetic-plant", "cryogenic-plant") else n
        arms = set()
        for row in rows:
            if row[0] == "fast-inserter":
                x, y = floor(row[1]), floor(row[2])
                dx, dy = check.D[row[3]]
                arms.add((tiles[x + dx, y + dy], tiles[x - dx, y - dy], row[8]))
        for item in ("quantum-processor", "railgun-turret"):
            assert ("requester-chest", item, "-") in arms
            assert (item, "passive-provider-chest", item) in arms


@engine
@pytest.mark.slow
def test_armory_pickup(tmp_path):
    cfg = {"world": "aquilo", "aquilo_armory": True, "max_ticks": 900000, "dump": True}
    run = game("armory", cfg, stage(tmp_path, "armory"))
    last = [row for row in run["rows"] if row["event"] == "pickup"][-1]
    assert last["aboard"] == last["guns"] == 4 and last["processors"] >= 400
    assert last["plants"] == 4 and last["packs"] > 0
    assert last["sent"]["superconductor"] == 60
    assert not {"quantum-processor", "railgun-turret", "cryogenic-plant", "lithium-plate", "electromagnetic-plant",
                "tungsten-carbide", "tungsten-plate", "carbon-fiber"} & last["sent"].keys()
