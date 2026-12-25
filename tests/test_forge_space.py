# Path: tests/test_forge_space.py | Purpose: The space platform must build itself from rocket cargo and land science packs.
"""A silo that never runs out of rocket parts gets the cargo Forge would make; everything after that is the game's own automation. Then the platform grows once.
Needs the engine under FORGE_LAB and is skipped where that is missing. Takes a few seconds."""
import importlib.util
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("forge_runner", ROOT / "forge/forge.py")
forge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(forge)

pytestmark = [pytest.mark.slow, pytest.mark.skipif(not (forge.LAB / "runtime/bin/x64/factorio").exists(), reason="no private Factorio runtime")]


def test_platform_builds_itself_and_lands_science(tmp_path):
    mod = tmp_path / "mod"
    shutil.copytree(ROOT / "forge/belt", mod)
    shutil.copy(ROOT / "tests/forge_space_control.lua", mod / "control.lua")
    run = forge.run("test-space", {"max_ticks": 95000}, mod_dir=mod, timeout=120)
    assert not run["error"], run["error"]
    built = {r["size"]: r for r in run["rows"] if r["event"] == "built"}
    rate = {r["size"]: r["rate"] for r in run["rows"] if r["event"] == "rate"}
    end = run["rows"][-1]
    assert 1 in built, "the platform never finished"
    assert 2 in built, "the platform never grew"
    # what the second size takes of machines and panels came along in the first rockets: only tiles, a crusher and a collector are flown up for it
    assert built[2]["flights"] - built[1]["flights"] <= 3, built
    assert rate[1] >= 0.25 and rate[2] >= 0.9, rate
    assert end["event"] == "end" and end["landed"] >= 200, end
    # the conditions on the inserters keep the hub from filling up with one product
    assert end["hub"].get("iron-ore", 0) <= 320 and end["hub"].get("carbon", 0) <= 220
