# Path: tests/test_forge_rocket.py | Purpose: A rocket for the freighter does not wait for what nobody ordered.
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_a_full_order_leaves():
    lua = shutil.which("luajit") or shutil.which("lua")
    if not lua:
        pytest.skip("requires Lua")
    run = subprocess.run([lua, str(ROOT / "tests/forge_rocket.lua")], cwd=ROOT / "forge/belt", text=True, capture_output=True)
    assert run.returncode == 0, run.stderr


def test_the_next_load_is_gathered_while_the_ship_is_away():
    lua = shutil.which("luajit") or shutil.which("lua")
    if not lua:
        pytest.skip("requires Lua")
    run = subprocess.run([lua, str(ROOT / "tests/forge_larder.lua")], cwd=ROOT / "forge/belt", text=True, capture_output=True)
    assert run.returncode == 0, run.stderr
