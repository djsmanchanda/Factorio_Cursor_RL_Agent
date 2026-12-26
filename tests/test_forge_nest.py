# Path: tests/test_forge_nest.py | Purpose: The engineer robs a nest only where turrets can stand (without the game).
from tests.support.forge_ops import run_lua


def test_nest():
    run_lua("forge_nest.lua")
