# Path: tests/test_forge_decks.py | Purpose: Both space platforms hang together: foundation, magazine belts, no poles.
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_decks_hang_together():
    lua = shutil.which("luajit") or shutil.which("lua")
    if not lua:
        pytest.skip("requires Lua")
    run = subprocess.run([lua, str(ROOT / "tests/forge_decks.lua")], cwd=ROOT / "forge/belt", text=True, capture_output=True)
    assert run.returncode == 0, run.stderr


def test_platform_or_freighter_first():
    lua = shutil.which("luajit") or shutil.which("lua")
    if not lua:
        pytest.skip("requires Lua")
    run = subprocess.run([lua, str(ROOT / "tests/forge_first.lua")], cwd=ROOT / "forge/belt", text=True, capture_output=True)
    assert run.returncode == 0, run.stderr
