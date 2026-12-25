# Path: tests/test_forge_fulgora.py | Purpose: A Fulgora colony survives a reload, drains overflow and sends a real rocket home.
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from tests.test_forge_save_reload import ROOT, forge, reports, serve


def test_scrap_line_rotations():
    lua = shutil.which("lua")
    if not lua:
        pytest.skip("needs Lua")
    subprocess.run([lua, ROOT / "tests/forge_fulgora.lua"], cwd=ROOT / "forge/belt", check=True)


def capacity():
    # These two launches are sequential. Never interfere with other experiments.
    if shutil.which("pgrep"):
        processes = subprocess.run(["pgrep", "-af", "factorio"], capture_output=True, text=True)
        if shutil.which("systemctl"):
            subprocess.run(["systemctl", "--user", "list-units", "forge-*", "laya-*"], capture_output=True)
        active = [s for s in processes.stdout.splitlines() if Path(s.split()[1]).name == "factorio"]
        if len(active) >= 4 and os.uname().nodename != "miniship":
            pytest.skip("four Factorio processes already running")
    if Path("/proc/meminfo").is_file():
        available = int(Path("/proc/meminfo").read_text().split("MemAvailable:")[1].split()[0])
        if available < (5_500_000 if os.uname().nodename == "miniship" else 3_000_000):
            pytest.skip("not enough memory for a disposable game")


@pytest.mark.slow
@pytest.mark.skipif(not (forge.LAB / "runtime/bin/x64/factorio").exists(), reason="no private Factorio runtime")
def test_fulgora_return(tmp_path):
    mod = tmp_path / "mod"
    shutil.copytree(ROOT / "forge/belt", mod)
    shutil.copy(ROOT / "tests/forge_colony_control.lua", mod / "colony_test.lua")
    shutil.copy(ROOT / "tests/forge_fulgora_control.lua", mod / "control.lua")
    at, end, limit = 46_800, 59_400, 800_000
    cfg = {"world": "fulgora", "dump": True, "max_ticks": limit}
    capacity()
    name = f"test-fulgora-{os.getpid()}"
    d = serve(name, cfg, at, end, mod_dir=mod, command="forge-fulgora")
    straight = reports(d)
    assert end in straight, (d / "stdout.txt").read_text()[-1000:]
    subprocess.run([sys.executable, ROOT / "forge/check_plan.py", d / "script-output/plan.json"], check=True)
    capacity()
    run = forge.run(name + "-reload", cfg, mod_dir=mod, save=d / "saves/forge-mid.zip", timeout=300)
    assert run["code"] == 0, run["error"] or (Path(run["dir"]) / "stdout.txt").read_text()[-1000:]
    resumed = reports(run["dir"])
    for t in range(at + 1800, end + 1, 1800):
        for key in ("made", "built", "active", "queue", "used"):
            assert straight[t][key] == resumed[t][key], (t, key)

    rows = [r for r in forge.rows(d) if r["tick"] <= at] + run["rows"]
    event = {r["event"]: r for r in rows}
    assert not {"damage", "died", "respawn"} & event.keys()
    for tech in ("recycling", "holmium-processing", "electromagnetic-plant", "electromagnetic-science-pack"):
        assert any(r["event"] == "researched" and r["name"] == tech and r["tick"] > 0 for r in rows)
    assert event["export"]["packs"] >= event["home"]["delivered"] >= 200
    assert event["overflow"]["consumed"] > 1000
    last = event["report"]
    assert last["made"]["rocket-part"] >= 50 and last["made"]["electromagnetic-plant"] == 4
    assert not (last["dark"] or last["active"] or last["queue"])
    assert not {"rocket-fuel", "low-density-structure", "rocket-silo", "scrap", "holmium-ore", "holmium-plate",
                "electromagnetic-plant", "electromagnetic-science-pack"} & last["sent"].keys()
    # All buffers may be full. A whole day without recycling once production starts is a stall.
    flow = [r for r in rows if r["event"] == "report" and event["first"]["tick"] <= r["tick"] <= event["home"]["tick"]]
    reports_after_start = [r for r in rows if r["event"] == "report" and r["tick"] >= event["loop"]["tick"]]
    assert all(b["used"] > a["used"] for a, b in zip(reports_after_start, reports_after_start[6:]))
    assert flow[-1]["packs"] > flow[-61]["packs"]
    print(name, {k: event[k]["tick"] for k in ("power", "loop", "first", "export", "home")},
          "last 108000 ticks", flow[-1]["packs"] - flow[-61]["packs"], "packs", event["home"], event["overflow"])
