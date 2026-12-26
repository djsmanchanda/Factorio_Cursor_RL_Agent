# Path: tests/test_forge_errand.py | Purpose: The engineer does not stand for ever where there is nothing to do (without the game).
from tests.support.forge_ops import run_lua


def test_errand():
    run_lua("forge_errand.lua")
