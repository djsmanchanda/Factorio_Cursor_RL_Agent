# Path: tests/test_forge_mall_ring.py | Purpose: The mall on its belt loop hangs together: belt, arms, poles, wires.
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_mall_ring_hangs_together():
    lua = shutil.which("luajit") or shutil.which("lua")
    if not lua:
        pytest.skip("requires Lua")
    run = subprocess.run([lua, str(ROOT / "tests/forge_mall_ring.lua")], cwd=ROOT / "forge/belt", text=True, capture_output=True)
    assert run.returncode == 0, run.stderr
