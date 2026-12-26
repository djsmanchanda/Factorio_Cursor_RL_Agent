# Path: tests/test_forge_terrain.py | Purpose: Run the terrain census without a Factorio installation.
from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.skipif(not shutil.which("lua"), reason="needs Lua")
def test_survey_rectangles():
    root = Path(__file__).resolve().parents[1]
    subprocess.run(["lua", root / "tests/forge_terrain.lua"], cwd=root / "forge/belt", check=True, timeout=10)
