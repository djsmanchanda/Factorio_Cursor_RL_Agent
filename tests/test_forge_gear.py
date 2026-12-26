# Path: tests/test_forge_gear.py | Purpose: The engineer's exoskeleton fits, survives a flight and is made again when lost (without the game).
from tests.support.forge_ops import run_lua


def test_gear():
    run_lua("forge_gear.lua")
