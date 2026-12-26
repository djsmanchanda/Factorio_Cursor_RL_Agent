# Path: tests/test_forge_fifo.py | Purpose: Verify durable order, frozen inputs and duplicate refusal without starting a game.
import json
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def test_frozen_fifo(tmp_path):
    mod = tmp_path / "mod"
    mod.mkdir()
    control = mod / "control.lua"
    control.write_text("original")
    save = tmp_path / "from.zip"
    save.write_bytes(b"seed")

    def add(name):
        return subprocess.run([sys.executable, str(ROOT / "forge/fifo.py"), "add", name, "100",
                               "--mod", str(mod), "--resume", str(save), "--owner", "test-agent"],
                              env={**os.environ, "FORGE_LAB": str(tmp_path)}, capture_output=True)

    add("z").check_returncode()
    control.write_text("changed")
    assert add("z").returncode != 0
    assert add("../outside").returncode != 0
    add("a").check_returncode()
    jobs = sorted((tmp_path / "fifo").glob("*.waiting"))
    assert [json.loads(j.read_text())["name"] for j in jobs] == ["z", "a"]
    assert (tmp_path / "runs/z/mods/factorio_forge/control.lua").read_text() == "original"
    assert (tmp_path / "runs/a/mods/factorio_forge/control.lua").read_text() == "changed"
