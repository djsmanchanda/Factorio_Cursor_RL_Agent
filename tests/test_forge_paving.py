# Path: tests/test_forge_paving.py | Purpose: Runs the check of the ground under Aquilo's later machines.
from tests.support.forge_ops import run_lua


def test_waiting_plants_get_firm_ground():
    run_lua("forge_paving.lua")
