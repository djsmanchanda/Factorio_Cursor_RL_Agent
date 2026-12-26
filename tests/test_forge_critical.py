# Path: tests/test_forge_critical.py | Purpose: Check parallel prerequisites, event boundaries and missing samples in Forge profiles.
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_last_gate_splits_an_interval_once(tmp_path):
    run = tmp_path / "fake"
    src = run / "script-output"
    src.mkdir(parents=True)
    log = [{"event": "researched", "tick": 18, "name": "rocket-silo"},
           {"event": "milestone", "tick": 35, "name": "structure"},
           {"event": "milestone", "tick": 54, "name": "processing"},
           {"event": "orbit", "tick": 87, "step": "ordered"}]
    samples = [dict(tick=t, q=1, a=1, doing="fetch", progress=0) for t in (9, 69, 129)]
    for name, records in (("forge", log), ("trace", samples)):
        (src / (name + ".jsonl")).write_text("".join(json.dumps(r) + "\n" for r in records))
    cmd = [sys.executable, ROOT / "forge/critical.py", tmp_path, run]
    subprocess.run(cmd, check=True)
    data = json.loads((tmp_path / "summary.json").read_text())["fake"]
    m = data["targets"]["orbit ordered"]
    assert m["path"] == [[0, 54, "processing"], [54, 87, "orbit ordered"]]
    assert sum(row[-1] for row in m["stacks"]) == 87
    assert data["units"]["engineer"] == {"unobserved": 9, "fetch": 120}
    with (src / "trace.jsonl").open("a") as f:
        f.write(json.dumps(dict(samples[-1], tick=249)) + "\n")
    assert subprocess.run(cmd, capture_output=True).returncode != 0
