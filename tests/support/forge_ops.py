# Path: tests/support/forge_ops.py | Purpose: Isolate the Forge scripts and simulate host load without a live engine or systemd.
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "forge" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_lua(script, *args, preferred="lua5.2", timeout=None, required=False):
    # Some fixtures use table lengths that LuaJIT handles differently from Lua 5.2.
    lua = shutil.which(preferred) or shutil.which("lua")
    if not lua:
        if required:
            pytest.fail(f"{preferred} or lua required")
        pytest.skip("requires Lua")
    result = subprocess.run(
        [lua, ROOT / "tests" / script, *args], cwd=ROOT / "forge/belt",
        text=True, capture_output=True, timeout=timeout,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    return result.stdout


@pytest.fixture
def ops(tmp_path, monkeypatch):
    for name in ("forge", "balance"):
        monkeypatch.setitem(sys.modules, name, load(name))
    fifo = load("fifo")
    monkeypatch.setattr(fifo.balance.os, "sched_getaffinity", lambda pid: set(range(8)))
    runner = fifo.forge
    runner.LAB = tmp_path
    jobs = tmp_path / "fifo"
    jobs.mkdir()
    runner.available = lambda: 24
    runner.game_load = lambda budget: (0, 0, 0)
    fifo.balance.sample = lambda free: dict(available_gib=free, temperature=62, memory_psi=0, cpu_psi=0)
    clock = SimpleNamespace(now=0)
    fifo.time = SimpleNamespace(time=lambda: clock.now, monotonic=lambda: clock.now)
    worker = dict(limit=4, memory=8, gap=0, desktop=False, mode="many", unit=None)
    manager = fifo.Manager(jobs, worker, 1000, False, True)
    mod = tmp_path / "mod"
    mod.mkdir()
    (mod / "control.lua").write_text("original")
    save = tmp_path / "save.zip"
    save.write_bytes(b"map")
    origin = dict(owner="t3:test", commit="a"*40, branch="topic", mod_sha256=runner.mod_digest(mod))

    def add(name, **kwargs):
        return runner.submit(name, kwargs.pop("ticks", 100), mod, kwargs.pop("cfg", {}), save=save, origin=origin,
                             seconds=kwargs.pop("seconds", 90), **kwargs)

    calls = []

    class Child:
        returncode = None

        def __init__(self, d, args, *a, **kw):
            calls.append((d.name, args))
            self.pid = len(calls)

        def poll(self):
            return self.returncode

        def terminate(self):
            self.returncode = -15

        def wait(self, timeout=None):
            return self.returncode

    fifo.spawn = Child
    return SimpleNamespace(fifo=fifo, runner=runner, worker=worker, manager=manager, jobs=jobs, clock=clock,
                           calls=calls, add=add, lab=tmp_path)
