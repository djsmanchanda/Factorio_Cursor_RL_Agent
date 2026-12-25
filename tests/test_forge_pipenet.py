# Path: tests/test_forge_pipenet.py | Purpose: Which drawn pipes hang together, checked without the game.
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LUA = shutil.which("lua5.2") or shutil.which("lua")
pytestmark = pytest.mark.contracts


@pytest.mark.skipif(not LUA, reason="no lua")
def test_pipenet():
    r = subprocess.run([LUA, str(ROOT / "tests/forge_pipenet.lua")], cwd=ROOT / "forge/belt", capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "ok" in r.stdout, r.stdout + r.stderr
