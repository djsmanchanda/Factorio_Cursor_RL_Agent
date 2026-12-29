# Path: tests/test_forge_benches.py | Purpose: Run the Lua checks of the robot-fed workshop chests.
from tests.support.forge_ops import run_lua


def test_benches():
    assert "ok" in run_lua("forge_benches.lua", required=True)


def test_workshop_pieces():
    run_lua("forge_workshop_plan.lua")


def test_a_machine_that_gave_up_is_passed_over():
    assert "ok" in run_lua("forge_shun.lua")
