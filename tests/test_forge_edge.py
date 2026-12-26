# Path: tests/test_forge_edge.py | Purpose: The edge ship holds together, its research follows Aquilo, and it survives the way to the solar system edge.
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from tests.test_forge_fulgora import capacity
from tests.test_forge_save_reload import ROOT, forge

engine = pytest.mark.skipif(not (forge.LAB / "runtime/bin/x64/factorio").exists(), reason="no private Factorio runtime")


def lua(script):
    exe = shutil.which("luajit") or shutil.which("lua")
    if not exe:
        pytest.skip("needs Lua")
    run = subprocess.run([exe, str(ROOT / "tests" / script)], cwd=ROOT / "forge/belt", text=True, capture_output=True)
    assert run.returncode == 0, run.stderr


def test_edge_deck():
    lua("forge_edge.lua")


def test_edge_research():
    lua("forge_edge_goals.lua")


def test_edge_journey():
    lua("forge_edge_journey.lua")


def fly(tmp_path, name, cfg):
    mod = tmp_path / "mod"
    shutil.copytree(ROOT / "forge/belt", mod)
    shutil.copy(ROOT / "tests/forge_edge_control.lua", mod / "control.lua")
    capacity()
    run = forge.run(f"test-edge-{os.getpid()}-{name}", cfg, mod_dir=mod, timeout=1200)
    assert run["code"] == 0, run["error"] or (Path(run["dir"]) / "stdout.txt").read_text()[-1200:]
    return {r["event"]: r for r in run["rows"]}, run["rows"]


@engine
@pytest.mark.slow
@pytest.mark.xfail(reason="the hold is too small for the magazines of the last leg, see The ship in forge/belt/EDGE.md", strict=True)
def test_journey_from_home_to_the_edge(tmp_path):
    last, rows = fly(tmp_path, "journey", {"journey": True, "full": True, "max_ticks": 420000, "known": [
        "physical-projectile-damage-7", "weapon-shooting-speed-6", "repair-pack", "stronger-explosives-5"]})
    steps = [r["step"] for r in rows if r["event"] == "edge" and "step" in r]
    order = [steps.index(s) for s in ("stock", "arm", "leaves", "fly", "reached", "done")]
    assert order == sorted(order)
    assert any(r["event"] == "milestone" and r["name"] == "edge" for r in rows)
    end = rows[-1]
    assert end["at"] == "solar-system-edge" and end["stands"] >= 0.97 * end["of"]
    assert end["hub"].get("railgun-ammo", 0) > 0 and end["hub"].get("firearm-magazine", 0) > 0
    assert "railgun-ammo" not in last["sent"]["items"], "shells are made on board"
