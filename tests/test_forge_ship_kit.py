# Path: tests/test_forge_ship_kit.py | Purpose: Run Lua unit tests for Fix B (early freighter hub and parallel colony kit loading).
from pathlib import Path
import shutil, subprocess

ROOT = Path(__file__).resolve().parents[1]


def test_ship_kit_parallel_loading():
    lua = shutil.which("lua5.2") or shutil.which("lua")
    assert lua, "lua5.2 or lua required"
    r = subprocess.run(
        [lua, str(ROOT / "tests" / "forge_ship_kit.lua")],
        cwd=ROOT / "forge" / "belt",
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr + r.stdout
    assert "ok" in r.stdout
