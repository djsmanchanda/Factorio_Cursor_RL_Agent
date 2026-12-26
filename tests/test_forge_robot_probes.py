# Path: tests/test_forge_robot_probes.py | Purpose: Distinguish missing robot telemetry from an observed coverage gap.
import json
import subprocess
import sys
from pathlib import Path


def test_coverage_needs_a_network_observation(tmp_path):
    piece = ["mine", "pole", 0, 0, [], 1]
    report = {"event": "report", "tick": 600, "fleet": [1], "late": [piece, piece + [[]]]}
    output = tmp_path / "script-output"
    output.mkdir()
    (output / "forge.jsonl").write_text(json.dumps(report, separators=(",", ":")) + "\n")
    script = Path(__file__).parents[1] / "forge/probes/robots/why.py"
    result = subprocess.check_output([sys.executable, script, f"sample={tmp_path}"], text=True)
    assert "coverage unknown 50%" in result
    assert "no network reaches 50%" in result
