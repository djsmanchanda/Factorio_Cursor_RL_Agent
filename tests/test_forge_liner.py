# Path: tests/test_forge_liner.py | Purpose: Check liner construction, scheduling and cargo offline.
from tests.support.forge_ops import run_lua


def test_liner():
    run_lua("forge_liner.lua")


def test_silo_share():
    run_lua("forge_silo_share.lua")
