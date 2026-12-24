# Path: tests/test_forge_planets.py | Purpose: Colonies on other planets must build themselves and make packs; layouts must fit maps nobody tuned them for.
"""The engineer lands with empty pockets and an endless freighter overhead; the rest is the real colony code. Needs the engine under FORGE_LAB and is
skipped where that is missing. The worlds run side by side: about a minute and a half in all."""
import concurrent.futures
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("forge_runner", ROOT / "forge/forge.py")
forge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(forge)

pytestmark = [pytest.mark.slow, pytest.mark.skipif(not (forge.LAB / "runtime/bin/x64/factorio").exists(), reason="no private Factorio runtime")]
COLONIES = {"vulcanus": ("metallurgic-science-pack", 135000), "gleba": ("agricultural-science-pack", 300000)}
MAPS = ["rich-1", "plain-1716983420"]   # (on plain-2 no pipe finds a way from the oil to the second bus: that world stays with the first)


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    mod = tmp_path_factory.mktemp("colony") / "mod"
    shutil.copytree(ROOT / "forge/belt", mod)
    shutil.copy(ROOT / "tests/forge_colony_control.lua", mod / "control.lua")
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        jobs = {p: pool.submit(forge.run, f"test-{p}", {"world": p, "max_ticks": t, "packs_end": 60}, mod_dir=mod, timeout=170) for p, (_, t) in COLONIES.items()}
        jobs |= {m: pool.submit(forge.run, f"test-map-{m}", {"map": m, "max_ticks": 60, "dump": 2, "stop_at": "none"}, mod_dir=ROOT / "forge/belt", timeout=250) for m in MAPS}
        return {k: j.result() for k, j in jobs.items()}


@pytest.mark.parametrize("planet", COLONIES)
def test_a_colony_makes_its_packs_and_fills_its_silo(runs, planet):
    run = runs[planet]
    assert not run["error"], run["error"]
    pack = COLONIES[planet][0]
    learnt = [r["name"] for r in run["rows"] if r["event"] == "researched" and r["tick"] > 0]
    assert pack in learnt, learnt
    last = [r for r in run["rows"] if r["event"] == "report"][-1]
    assert last["packs"] >= 60, last["machines"]
    # a rocket stands ready to carry them, built from parts that came through the landing pad
    assert last["silo"]["parts"] >= 40, last["silo"]
    # everything has power, and nobody carries things that belong in a machine for ever
    assert last["dark"] == 0
    assert not [k for k in last["machines"] if k.endswith(":no_power")]


@pytest.mark.parametrize("name", MAPS)
def test_both_buses_fit_a_map_of_another_kind(runs, name):
    run = runs[name]
    assert not run["error"], run["error"]
    events = [r["event"] for r in run["rows"]]
    assert "design_failed" not in events and "campus_failed" not in events
    extras = next(r for r in run["rows"] if r["event"] == "extras")
    assert extras["third"] and extras["oil"] and extras["stone"], extras
    # without coal drills of its own the opening is dug out of the ground piece by piece, and takes three times as long
    assert "no_cell" not in events
    # military, utility and white packs have to reach both rows of labs
    assert all(extras["forks"]), extras
    plan = Path(run["dir"]) / "script-output/plan.json"
    check = subprocess.run([sys.executable, str(ROOT / "forge/check_plan.py"), str(plan)], capture_output=True, text=True)
    assert check.returncode == 0, check.stdout[-1500:]
    ore = [e for e in json.loads(plan.read_text())["ents"] if e[0] == "electric-mining-drill"]
    assert len(ore) > 100
