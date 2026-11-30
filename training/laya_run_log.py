# Path: training/laya_run_log.py
# Purpose: Runner log, heartbeat and opt-in Python process tracing.

"""Runner log in the deterministic format (see tools/run_log_format.py).

``RUN START: ts=<iso> key=value...`` once, then ``+<seconds>s message`` lines,
then ``RUN END``.  A heartbeat sidecar is overwritten every few seconds so the
console can tell a live runner from a hung one; liveness never enters the log.
"""

from __future__ import annotations

import cProfile
import json
import os
import sys
import threading
import time
from pathlib import Path
from types import CodeType
from typing import Any
from core.local_time import local_stamp


class RunLog:
    def __init__(self, path: Path, heartbeat: Path, heartbeat_seconds: float = 10.0) -> None:
        self.path = path
        self.heartbeat = heartbeat
        self.interval = heartbeat_seconds
        self.started = time.monotonic()
        self.fields: dict[str, Any] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        path.parent.mkdir(parents=True, exist_ok=True)

    def _write(self, line: str) -> None:
        with self._lock, self.path.open("a", encoding="utf-8") as out:
            out.write(line + "\n")

    def start(self, **fields: Any) -> None:
        self.started = time.monotonic()
        stamp = local_stamp()
        self._write("RUN START: ts=" + stamp + "".join(f" {k}={v}" for k, v in fields.items()))
        self._thread = threading.Thread(target=self._beat, daemon=True)
        self._thread.start()

    def __call__(self, message: str) -> None:
        elapsed = int(time.monotonic() - self.started)
        for line in str(message).splitlines() or [""]:
            self._write(f"+{elapsed}s {line}")

    def elapsed(self, start_tick: int | None, end_tick: int | None) -> str:
        """Run-level elapsed report: wall seconds, and game seconds from the tick delta (60 ticks = 1 s)."""
        wall = int(time.monotonic() - self.started)
        game = "unknown" if start_tick is None or end_tick is None else f"{(end_tick - start_tick) / 60:.1f}"
        return f"ELAPSED: wall_seconds={wall} game_seconds={game}"

    def update(self, **fields: Any) -> None:
        """Fields shown in the heartbeat (decision index, phase, tick)."""
        self.fields.update(fields)

    def _beat(self) -> None:
        while not self._stop.is_set():
            payload = {"pid": os.getpid(), "ts": local_stamp(),
                       "elapsed_s": int(time.monotonic() - self.started), **self.fields}
            tmp = self.heartbeat.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload) + "\n", encoding="utf-8")
            tmp.replace(self.heartbeat)
            self._stop.wait(self.interval)

    def end(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        self("RUN END")


class ProcessTrace:
    """Write completed spans immediately so an observer can inspect a live run."""

    def __init__(self, path: Path, root: Path, run_id: str, *, emit):
        self.path = path
        self.prefix = str(root.resolve()) + os.sep
        self.run_id = run_id
        self.emit = emit
        self.failed = False
        self.names = {}

    def _write(self, **row):
        if self.failed:
            return
        try:
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({"run_id": self.run_id, "pid": os.getpid(), **row},
                                        separators=(",", ":")) + "\n")
        except OSError as error:
            self.failed = True
            self.emit(f"PYTHON TRACE FAILED: {error}")

    def _location(self, code):
        if not isinstance(code, CodeType):
            return None
        if code not in self.names:
            path = code.co_filename.removeprefix(self.prefix)
            self.names[code] = (f"{path}:{code.co_firstlineno}:{code.co_qualname}"
                                if path != code.co_filename else None)
        return self.names[code]

    def __enter__(self):
        self._write(event="start", version=1, python=sys.version.split()[0],
                    profiler="cProfile", timer="wall_seconds", scope="runner_thread",
                    edge_fields=["caller", "callee", "calls", "inclusive_seconds", "self_seconds"],
                    edge_limit=128)
        return self

    def __exit__(self, error_type, _error, _traceback):
        self._write(event="end", error=error_type.__name__ if error_type else None)

    def call(self, index, tick, stage, option, function, /, *args, **kwargs):
        if self.failed:
            return function(*args, **kwargs)
        profiler = cProfile.Profile()
        result = None
        error_kind = None
        wall_start, cpu_start = time.monotonic(), time.thread_time()
        try:
            result = profiler.runcall(function, *args, **kwargs)
            return result
        except BaseException as error:
            error_kind = type(error).__name__
            raise
        finally:
            wall, cpu = time.monotonic() - wall_start, time.thread_time() - cpu_start
            edges = []
            for parent in profiler.getstats():
                caller = self._location(parent.code)
                if not caller:
                    continue
                for child in parent.calls or ():
                    callee = self._location(child.code)
                    if callee:
                        edges.append([caller, callee, child.callcount,
                                      round(child.totaltime, 6), round(child.inlinetime, 6)])
            edges.sort(key=lambda edge: (-edge[3], edge[0], edge[1]))
            operation = result if stage == "operation" and isinstance(result, dict) else {}
            chosen = result if stage == "policy" and isinstance(result, dict) else {}
            self._write(event="span", index=index, tick=tick, stage=stage,
                        option=option or chosen.get("option_id"),
                        operation_id=operation.get("operation_id"), outcome=operation.get("code"),
                        routed_operation=operation.get("operation"),
                        substituted_operation=operation.get("substituted_operation"),
                        wall_seconds=round(wall, 6), thread_cpu_seconds=round(cpu, 6),
                        error=error_kind, edge_count=len(edges), edges=edges[:128])
