# Path: tests/test_forge_critical.py | Purpose: Check parallel prerequisites, event boundaries and missing samples in Forge profiles.
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def write_run(run, log):
    src = run / "script-output"
    src.mkdir(parents=True)
    samples = [dict(tick=t, q=1, a=1, doing="fetch", progress=0) for t in (9, 69, 129)]
    for name, records in (("forge", log), ("trace", samples)):
        (src / (name + ".jsonl")).write_text("".join(json.dumps(r) + "\n" for r in records))
    return samples


def test_last_gate_splits_an_interval_once(tmp_path):
    run = tmp_path / "fake"
    log = [{"event": "researched", "tick": 18, "name": "rocket-silo"},
           {"event": "milestone", "tick": 35, "name": "structure"},
           {"event": "milestone", "tick": 54, "name": "processing"},
           {"event": "orbit", "tick": 87, "step": "ordered"}]
    samples = write_run(run, log)
    cmd = [sys.executable, ROOT / "forge/critical.py", tmp_path, run]
    subprocess.run(cmd, check=True)
    data = json.loads((tmp_path / "summary.json").read_text())["fake"]
    m = data["targets"]["orbit ordered"]
    assert m["path"] == [[0, 54, "processing"], [54, 87, "orbit ordered"]]
    assert sum(row[-1] for row in m["stacks"]) == 87
    assert data["units"]["engineer"] == {"unobserved": 9, "fetch": 120}
    with (run / "script-output/trace.jsonl").open("a") as f:
        f.write(json.dumps(dict(samples[-1], tick=249)) + "\n")
    assert subprocess.run(cmd, capture_output=True).returncode != 0


def test_duplicate_run_names_rejected_before_writing(tmp_path):
    runs = [tmp_path / parent / "demo" for parent in ("a", "b")]
    for run in runs:
        write_run(run, [])
    out = tmp_path / "out"
    out.mkdir()
    csv = out / "demo.csv"
    csv.write_text("previous intervals")
    result = subprocess.run([sys.executable, ROOT / "forge/critical.py", out, *runs],
                            capture_output=True, text=True)
    assert result.returncode != 0
    assert "demo" in result.stderr and "duplicate" in result.stderr.lower()
    assert list(out.iterdir()) == [csv]
    assert csv.read_text() == "previous intervals"


@pytest.mark.skipif(not shutil.which("node"), reason="requires Node.js")
def test_profile_without_milestones_keeps_unit_states_and_allows_switching(tmp_path):
    short, full = tmp_path / "short", tmp_path / "full"
    write_run(short, [])
    write_run(full, [dict(event="milestone", name="research", tick=42)])
    subprocess.run([sys.executable, ROOT / "forge/critical.py", tmp_path, short, full], check=True)
    script = (tmp_path / "index.html").read_text().split("<script>")[1].split("</script>")[0]
    # Exercise the generated page's handlers with just the DOM operations used by the chart.
    dom = """
const assert = require("node:assert/strict");
class Element {
  children=[]; style={}; value="";
  append(node){this.children.push(node)}
  add(option){if(!this.children.length)this.value=option.value;this.append(option)}
  replaceChildren(){this.children=[];this.value=""}
  setAttribute(){}
}
class Option {constructor(label,value){this.value=value}}
const nodes = {};
const document = {getElementById:id=>nodes[id]??=new Element(), createElement:()=>new Element()};
"""
    checks = """
function checkShort(){
  assert.equal(goal.disabled,true);
  assert.equal(el("prerequisites").hidden,true);
  assert.match(el("total").textContent,/no milestones/i);
  for(const id of ["chart","steps"])assert.equal(el(id).children.length,0);
  assert.ok(el("units").children.length);
  assert.equal(el("download").href,"short.csv");
}
checkShort();
run.value="full";run.onchange();
assert.equal(goal.disabled,false);
assert.equal(el("prerequisites").hidden,false);
assert.equal(el("total").textContent,"42 ticks");
assert.equal(el("steps").children.length,1);
run.value="short";run.onchange();
checkShort();
"""
    result = subprocess.run(["node", "-"], input=dom + script + checks, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
