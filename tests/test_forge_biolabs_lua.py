# Path: tests/test_forge_biolabs_lua.py | Purpose: Check the biolab row, the capture errand and the plan offline, and run the plan checker on power and placement.
import json

from tests.support.forge_ops import load, run_lua


def test_biolabs(tmp_path):
    check = load("check_plan")
    check.SIZE["biolab"], check.SIZE["beacon"] = (5, 5), (3, 3)
    drawings = run_lua("forge_biolabs.lua", required=True).split("end\n")
    assert len(drawings) == 25   # one, two and three rows of labs in every orientation
    for drawing in drawings[:-1]:
        entities = []
        for line in drawing.splitlines():
            name, x, y, direction = line.split()
            entities.append([name, float(x), float(y), int(direction), "labs", 1])
        plan = tmp_path / "plan.json"
        plan.write_text(json.dumps({"ents": entities}))
        assert check.main(plan) == 0
