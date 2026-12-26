# Path: tests/test_forge_maps.py | Purpose: Ensure simultaneous cold map requests share only a complete successful save.
from concurrent.futures import ThreadPoolExecutor
import importlib.util
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace

import pytest


def test_cold_map_is_built_once_and_can_retry_after_failure(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("runner", Path(__file__).parents[1] / "forge/forge.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    monkeypatch.setattr(runner, "LAB", tmp_path)
    monkeypatch.setattr(runner, "capacity", lambda: (0, 10))
    attempts = []

    def create(cmd, **kwargs):
        save = Path(cmd[cmd.index("--create") + 1])
        attempts.append(save)
        save.write_bytes(b"bad" if len(attempts) == 1 else b"complete")
        return SimpleNamespace(returncode=int(len(attempts) == 1), stdout="map failed")

    monkeypatch.setattr(runner.subprocess, "run", create)
    with pytest.raises(RuntimeError, match="map failed"):
        runner.world("rich-1")
    assert not (tmp_path / "maps/rich-1.zip").exists()
    assert not attempts[0].parent.exists()
    assert (tmp_path / "maps/rich-1.lock").exists()

    ready = Barrier(8)

    def read_seed(_):
        ready.wait(timeout=5)
        return runner.world("rich-1").read_bytes()

    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(read_seed, range(8))) == [b"complete"] * 8
    assert len(attempts) == 2
    assert attempts[0] != attempts[1]
    assert runner.world("rich-1").read_bytes() == b"complete"
    assert len(attempts) == 2
