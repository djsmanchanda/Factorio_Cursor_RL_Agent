# Path: tests/test_forge_edge.py | Purpose: The edge ship holds together, its research follows Aquilo, and it survives the way to the solar system edge.
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from tests.test_forge_fulgora import capacity
from tests.test_forge_save_reload import ROOT, forge

engine = pytest.mark.skipif(not (forge.LAB / "runtime/bin/x64/factorio").exists(), reason="no private Factorio runtime")


def lua(script):
    exe = shutil.which("luajit") or shutil.which("lua")
    if not exe:
        pytest.skip("needs Lua")
    run = subprocess.run([exe, str(ROOT / "tests" / script)], cwd=ROOT / "forge/belt", text=True, capture_output=True)
    assert run.returncode == 0, run.stderr


def test_edge_deck():
    lua("forge_edge.lua")


def test_edge_research():
    lua("forge_edge_goals.lua")


def test_edge_journey():
    lua("forge_edge_journey.lua")
