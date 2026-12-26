# Path: tests/test_forge_gear.py | Purpose: The engineer's exoskeleton fits, survives a flight and is made again when lost (without the game).
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_gear():
    lua = shutil.which("lua5.2") or shutil.which("lua")
    if not lua:
        pytest.skip("requires Lua")
    run = subprocess.run([lua, str(ROOT / "tests/forge_gear.lua")], cwd=ROOT / "forge/belt", text=True, capture_output=True)
    assert run.returncode == 0, run.stderr
