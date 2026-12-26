# Path: tests/test_forge_ahead.py | Purpose: Runs the check of what is gathered ahead for the way to space.
from tests.support.forge_ops import run_lua


def test_gathers_only_what_nobody_else_wants():
    run_lua("forge_ahead.lua")
