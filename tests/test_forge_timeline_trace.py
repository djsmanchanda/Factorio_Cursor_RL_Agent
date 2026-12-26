# Path: tests/test_forge_timeline_trace.py | Purpose: Check offline timeline sampling and change-only tick traces.
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

FORGE = Path(__file__).resolve().parents[1] / "forge"


def timeline(tmp_path, count, step):
    src = tmp_path / "runs/demo/script-output"
    src.mkdir(parents=True)
    products = ("iron-plate copper-plate steel-plate plastic-bar electronic-circuit advanced-circuit "
                "automation-science-pack logistic-science-pack chemical-science-pack production-science-pack")
    rows = [dict(event="milestone", name="red", tick=1)]
    rows.extend(dict(event="report", tick=i * 60, made=dict.fromkeys(products.split(), i), queue=0,
                     research=["automation", 0]) for i in range(1, count + 1))
    (src / "forge.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    result = subprocess.run([sys.executable, FORGE / "tl.py", "demo", str(step)],
                            env=dict(os.environ, FORGE_LAB=str(tmp_path)), capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout


@pytest.mark.parametrize("count,step,ticks", [(1, 10, [60]), (2, 1, [60, 120]),
                                              (3, 2, [60, 180]), (4, 2, [60, 180, 240])])
def test_timeline_includes_last_report_once(tmp_path, count, step, ticks):
    lines = [line for line in timeline(tmp_path, count, step).splitlines() if "rate/s" in line]
    assert [int(line.split()[0]) for line in lines] == ticks
    if count > 1:
        assert "fe:1.00" in lines[-1]


def test_timeline_without_reports_preserves_milestones(tmp_path):
    output = timeline(tmp_path, 0, 1)
    assert "red" in output and "no reports" in output.lower()


@pytest.mark.lua
def test_trace_only_forces_terminal_rows_in_tests():
    lua = shutil.which("lua5.2") or shutil.which("lua")
    if not lua:
        pytest.skip("requires Lua")
    code = r"""
game = {forces={player={research_progress=0}}}
storage = {}
helpers = {write_file=function(_, row) print(row:match("^%d+")) end}
for _, test in ipairs({false, true}) do
  script = {test_arg=test and "{}" or nil}
  for _, limit in ipairs({"time", "milestone"}) do
    local trace = dofile("tick_trace.lua")
    local st = {queue={}, active={}, miles={},
                cfg={plan_every=1000, max_ticks=limit=="time" and 597 or 999, stop_at="red"}}
    for tick=596, test and 597 or 601 do
      if limit=="milestone" and tick==597 then st.miles.red=tick end
      if tick==599 then st.held=true end
      trace.tick(st, tick, function() end)
    end
  end
end
"""
    result = subprocess.run([lua, "-"], cwd=FORGE / "belt", input=code, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert list(map(int, result.stdout.split())) == [596, 599, 600] * 2 + [596, 597] * 2
