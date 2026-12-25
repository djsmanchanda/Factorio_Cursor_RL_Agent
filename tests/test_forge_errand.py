# Path: tests/test_forge_errand.py | Purpose: The engineer does not stand for ever where there is nothing to do (without the game).
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_errand():
    lua = shutil.which("lua5.2") or shutil.which("lua")
    if not lua:
        pytest.skip("requires Lua")
    run = subprocess.run([lua, str(ROOT / "tests/forge_errand.lua")], cwd=ROOT / "forge/belt", text=True, capture_output=True)
    assert run.returncode == 0, run.stderr
