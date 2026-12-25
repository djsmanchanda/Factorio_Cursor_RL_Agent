# Path: tests/test_forge_benches.py | Purpose: Run the Lua checks of the robot-fed workshop chests.
from pathlib import Path
import shutil, subprocess

ROOT = Path(__file__).resolve().parents[1]


def test_benches():
    lua = shutil.which("lua5.2") or shutil.which("lua")
    assert lua, "lua5.2 or lua required"
    r = subprocess.run(
        [lua, str(ROOT / "tests" / "forge_benches.lua")],
        cwd=ROOT / "forge" / "belt",
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr + r.stdout
    assert "ok" in r.stdout
