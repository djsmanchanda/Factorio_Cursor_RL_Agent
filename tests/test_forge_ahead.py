# Path: tests/test_forge_ahead.py | Purpose: Runs the check of what is gathered ahead for the way to space.
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_gathers_only_what_nobody_else_wants():
    lua = shutil.which("lua5.2") or shutil.which("lua")   # (LuaJIT asks no table for its length)
    if not lua:
        pytest.skip("requires Lua")
    run = subprocess.run([lua, str(ROOT / "tests/forge_ahead.lua")], cwd=ROOT / "forge/belt", text=True, capture_output=True)
    assert run.returncode == 0, run.stderr
