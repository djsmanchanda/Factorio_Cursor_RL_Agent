# Path: tests/test_forge_colony_repair.py | Purpose: Check colony replacement orders without launching Factorio.
import shutil
import subprocess
from pathlib import Path

import pytest


def test_started_jobs_replace_only_missing_craftable_parts():
    lua = shutil.which("lua5.2") or shutil.which("lua")
    if not lua:
        pytest.skip("requires Lua")
    root = Path(__file__).parents[1]
    subprocess.run([lua, root / "tests/forge_colony_repair.lua"], cwd=root / "forge/belt", check=True)
