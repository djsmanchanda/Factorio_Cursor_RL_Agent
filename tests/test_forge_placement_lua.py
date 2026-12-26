# Path: tests/test_forge_placement_lua.py | Purpose: Exercise Forge placement retries and heat routing offline.
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize("case", ["geyser", "relay", "sealed", "wide", "foreign", "hangar", "alternate", "heat"])
def test_placement(case):
    lua = shutil.which("lua5.2") or shutil.which("lua")
    if not lua:
        pytest.skip("requires Lua")
    root = Path(__file__).parents[1]
    subprocess.run([lua, root / "tests/forge_placement.lua", case], cwd=root / "forge/belt", check=True)
