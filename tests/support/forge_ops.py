# Path: tests/support/forge_ops.py | Purpose: Isolate the Forge scripts and simulate host load without a live engine or systemd.
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parents[2] / "forge" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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
