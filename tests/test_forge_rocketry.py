# Path: tests/test_forge_rocketry.py | Purpose: Check the rocket bench's drawing in all rotations and the moment it is asked for.
import pytest

from tests.support.forge_ops import load, run_lua

check_plan = load("check_plan")


@pytest.mark.parametrize("rotation", range(4))
def test_bench_drawing(rotation):
    entities = []
    for line in run_lua("forge_rocketry.lua", "plan", str(rotation)).splitlines():
        name, x, y, direction = line.split()
        entities.append(dict(n=name, x=float(x), y=float(y), d=int(direction), kind="rocketry"))
    assert sum(e["n"] == "assembling-machine-2" for e in entities) == 3
    assert not check_plan.doubled(entities)
    assert not check_plan.unpowered(entities)


def test_bench_is_due_after_the_last_inner_landing():
    run_lua("forge_rocketry.lua", "due")
