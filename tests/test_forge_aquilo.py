# Path: tests/test_forge_aquilo.py | Purpose: Verify a cold-start kit, power recovery, reload and the hardened Aquilo round trip.
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from tests.test_forge_fulgora import capacity
from tests.test_forge_save_reload import ROOT, forge, reports, serve

engine = pytest.mark.skipif(not (forge.LAB / "runtime/bin/x64/factorio").exists(), reason="no private Factorio runtime")


def test_polar_layout():
    lua = shutil.which("lua")
    if not lua:
        pytest.skip("needs Lua")
    subprocess.run([lua, ROOT / "tests/forge_aquilo.lua"], cwd=ROOT / "forge/belt", check=True)


def stage(tmp_path, planet):
    mod = tmp_path / "mod"
    shutil.copytree(ROOT / "forge/belt", mod)
    shutil.copy(ROOT / "tests/forge_colony_control.lua", mod / "colony_test.lua")
    shutil.copy(ROOT / f"tests/forge_{planet}_control.lua", mod / "control.lua")
    return mod


def game(name, cfg, mod, **kw):
    capacity()
    run = forge.run(f"test-aq-{os.getpid()}-{name}", cfg, mod_dir=mod, timeout=360, **kw)
    assert run["code"] == 0, run["error"] or (Path(run["dir"]) / "stdout.txt").read_text()[-1200:]
    return run


@engine
@pytest.mark.slow
def test_nauvis_mines_and_launches_its_kit(tmp_path):
    run = game("ore", {"max_ticks": 520000}, stage(tmp_path, "nuclear"))
    last = run["rows"][-1]
    assert last["done"] and last["made"]["uranium-ore"] > 0 and last["made"]["sulfuric-acid-barrel"] > 0
    assert last["made"]["uranium-235"] >= 14 and last["made"]["uranium-238"] >= 266
    delivered = {i["name"]: i["count"] for i in last["delivered"]}
    for item, n in {"uranium-fuel-cell": 140, "nuclear-reactor": 3, "heat-exchanger": 3, "steam-turbine": 6}.items():
        assert last["made"][item] >= n and delivered[item] >= n


@engine
@pytest.mark.slow
def test_orbital_cold_start_and_starvation(tmp_path):
    run = game("restart", {"max_ticks": 180000}, stage(tmp_path, "polar"))
    r = {x["event"]: x for x in run["rows"]}
    assert r["cold"]["temp"] < 30 and not any(r["cold"][k] for k in ("steam", "water", "fuel", "power"))
    assert r["online"]["boiler"] >= 500 and r["online"]["steam"] > 0
    assert r["starved"]["spent"] and r["starved"]["fuel"] == 0 and r["starved"]["water"] < 1 and r["starved"]["steam"] < 1
    assert all(r["restarted"][k] > 0 for k in ("water", "steam", "fuel", "power", "next_cell"))


@engine
@pytest.mark.slow
@pytest.mark.parametrize("solar", [False, True])
def test_aquilo_return(tmp_path, solar):
    mod = stage(tmp_path, "aquilo")
    name = "solar" if solar else "fission"
    cfg = {"world": "aquilo", "max_ticks": 600000, "dump": True, "solar_test": solar}
    if solar:
        run = game(name, cfg, mod)
        rows = run["rows"]
        d = Path(run["dir"])
    else:
        at, end = 46800, 59400
        capacity()
        d = serve(f"test-aq-{os.getpid()}-cold", cfg, at, end, mod_dir=mod, command="forge-aquilo")
        straight = reports(d)
        assert end in straight, (d / "stdout.txt").read_text()[-1200:]
        run = game(name, cfg, mod, save=d / "saves/forge-mid.zip")
        resumed = reports(run["dir"])
        for t in range(at + 1800, end + 1, 1800):
            for k in ("made", "built", "frozen", "queue", "active"):
                assert resumed[t][k] == straight[t][k], (t, k)
        rows = [r for r in forge.rows(d) if r["tick"] <= at] + run["rows"]
    subprocess.run([sys.executable, ROOT / "forge/check_plan.py", d / "script-output/plan.json"], check=True)
    events = {r["event"]: r for r in rows}
    assert not {"died", "respawn", "hit"} & events.keys()
    for tech in ("lithium-processing", "cryogenic-plant", "cryogenic-science-pack"):
        assert any(r["event"] == "researched" and r["name"] == tech and r["tick"] > 0 for r in rows)
    assert events["export"]["packs"] >= events["home"]["count"] >= 200 and not events["home"]["open"]
    if not solar:
        assert events["commission"]["steam"] > 0 and events["commission"]["spare"] > 0
        assert events["home"]["spent"] > 0
        assert events["home"]["peak"] > 0
    flow = [r for r in rows if r["event"] == "report"]
    last = flow[-1]
    assert not any(last[k] for k in ("dark", "frozen", "active", "queue"))
    assert last["made"]["cryogenic-plant"] == 3 and last["made"]["rocket-part"] >= 50
    assert not {"cryogenic-plant", "cryogenic-science-pack", "lithium", "lithium-plate", "ice", "ice-platform"} & last["sent"].keys()
    assert last["packs"] - flow[-61]["packs"] >= 150
    print(name, {k: events[k]["tick"] for k in ("steam", "first", "commission", "export", "home")}, events["home"])
