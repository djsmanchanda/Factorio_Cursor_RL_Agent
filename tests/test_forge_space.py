# Path: tests/test_forge_space.py | Purpose: The space platform must build itself from rocket cargo and land science packs.
"""A silo that never runs out of rocket parts gets the cargo Forge would make; everything after that is the game's own automation.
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
    seen = {r["event"]: r for r in run["rows"]}
    assert not run["error"], run["error"]
    assert "built" in seen, "the platform never finished"
    assert seen["end"]["landed"] >= 200, seen["end"]
    # the conditions on the inserters keep the hub from filling up with one product
    assert seen["end"]["hub"].get("iron-ore", 0) <= 260 and seen["end"]["hub"].get("carbon", 0) <= 160
