# Path: tests/test_forge_fiber_lua.py | Purpose: Validate Gleba's fiber cell in the real river and exercise its supply controls.
import pytest

from tests.support.forge_ops import load, run_lua

check_plan = load("check_plan")


@pytest.mark.parametrize("rotation", range(4))
def test_fiber_placement(rotation):
    drawing = run_lua("forge_fiber.lua", "plan", str(rotation))
    entities = []
    for line in drawing.splitlines():
        name, x, y, direction = line.split()
        entities.append(dict(n=name, x=float(x), y=float(y), d=int(direction), kind="river"))
    assert not check_plan.doubled(entities)
    assert not check_plan.unpowered(entities)


@pytest.mark.parametrize("case", ["saves", "late", "production"])
def test_fiber_control(case):
    run_lua("forge_fiber.lua", case)
