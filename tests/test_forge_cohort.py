# Path: tests/test_forge_cohort.py | Purpose: Exercise cohort collection with complete, interrupted and missing game logs.
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "forge" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cohort = load_script("cohort")
runner = load_script("forge")


def test_stream_complete_records_only(tmp_path):
    assert runner.rows(tmp_path) == []
    assert cohort.summary(iter(())) == {"milestones": {}, "end": None, "built": 0, "queue": None}
    path = tmp_path / "script-output/forge.jsonl"
    path.parent.mkdir()
    records = [{"event": "report", "tick": 1}, {"event": "milestone", "name": "blue", "tick": 2},
               {"event": "report", "tick": 3, "built": {"a": 2, "b": 3}, "queue": 7},
               {"event": "milestone", "name": "blue", "tick": 4}]
    path.write_bytes(b"".join(json.dumps(r).encode() + b"\n" for r in records) + b'{"event":"\xc3')
    assert runner.rows(tmp_path) == records
    assert cohort.summary(runner.iter_rows(tmp_path)) == {"milestones": {"blue": 4}, "end": 3, "built": 5, "queue": 7}
    path.write_bytes(b"bad\n")
    with pytest.raises(json.JSONDecodeError):
        list(runner.iter_rows(tmp_path))


def test_frozen_worker_auto_sizes_and_keeps_failed_arms(tmp_path):
    source = ROOT / "forge"
    code = tmp_path / "forge"
    (code / "belt").mkdir(parents=True)
    for name in ("cohort.py", "forge.py"):
        shutil.copy(source / name, code)
    (tmp_path / "saves").mkdir()
    (tmp_path / "saves/mod_playground.zip").touch()
    (tmp_path / "arms.json").write_text('{"good": {}, "bad": {"fail": true}}')
    engine = tmp_path / "runtime/bin/x64/factorio"
    engine.parent.mkdir(parents=True)
    engine.write_text("""#!/bin/sh
case "$PWD" in *-bad) exit 3;; esac
mkdir script-output
echo '{"event":"report","tick":9,"queue":2,"built":{"belt":7}}' > script-output/forge.jsonl
""")
    engine.chmod(0o755)
    subprocess.run([sys.executable, code / "cohort.py", "trial", "-", "--work", "--mode", "single"],
                   env={**os.environ, "FORGE_LAB": str(tmp_path)}, check=True, timeout=15)
    output = json.loads((tmp_path / "cohorts/trial.json").read_text())
    assert output["trial-good"]["end"] == 9 and output["trial-good"]["built"] == 7
    assert output["trial-bad"]["code"] == 3 and output["trial-bad"]["end"] is None
