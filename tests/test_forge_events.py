# Path: tests/test_forge_events.py | Purpose: The event log reader shows fields and few, short rows, also of a log still being written.
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "forge"))
import events

pytestmark = pytest.mark.fast


@pytest.fixture
def log(tmp_path):
    data = [{"event": "report", "tick": t, "made": {"iron-plate": t}, "text": "x" * 900} for t in range(0, 6000, 600)]
    data.append({"event": "step", "tick": 700, "name": "mall"})
    data.append({"event": "step", "tick": 900, "name": "steel", "late": True})
    path = tmp_path / "forge.jsonl"
    path.write_text("\n".join(map(json.dumps, data)) + '\n{"event": "repo')
    return path


def test_summary_names_fields_and_marks_the_optional_ones(log):
    assert list(events.summary(log)) == ["report x10 0..5400: made{} text", "step x2 700..900: name late?"]


def test_rows_are_limited_cut_and_reach_into_nested_fields(log):
    out = list(events.select(log, ["report"], last=3, width=80))
    assert len(out) == 4 and all(len(x) <= 81 for x in out) and out[-1] == "(3 of 10 rows)"
    out = list(events.select(log, ["report"], start=600, end=1200, keys=["made.iron-plate", "gone.x"]))
    assert out[0] == '600 report {"made.iron-plate":600,"gone.x":null}' and out[-1] == "(2 of 2 rows)"
