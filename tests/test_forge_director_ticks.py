# Path: tests/test_forge_director_ticks.py | Purpose: Exercise belt research and test-game lifecycle without Factorio.
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("case", ["probe", "study", "harbour", "discovery", "reports", "milestones"])
def test_director_ticks(case):
    lua = shutil.which("lua5.2") or shutil.which("lua")
    if not lua:
        pytest.skip("requires Lua")
    result = subprocess.run(
        [lua, ROOT / "tests/forge_director_ticks.lua", case],
        cwd=ROOT / "forge/belt",
        text=True,
        capture_output=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr + result.stdout
