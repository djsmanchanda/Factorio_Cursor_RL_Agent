# Path: tests/test_forge_liner.py | Purpose: The freighter with the fixed schedule loads and leaves as it should (without the game).
from tests.support.forge_ops import run_lua


def test_liner():
    run_lua("forge_liner.lua")
