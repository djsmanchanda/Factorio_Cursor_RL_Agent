# Path: tests/test_forge_crowd.py | Purpose: Runs the check of how the robot fleet grows while power is short.
from tests.support.forge_ops import run_lua


def test_builders_grow_while_power_is_short():
    run_lua("forge_crowd.lua")
