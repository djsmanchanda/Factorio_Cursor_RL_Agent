# Path: tests/test_forge_liner.py | Purpose: Check liner construction, scheduling and cargo offline.
from tests.support.forge_ops import run_lua


def test_liner():
    run_lua("forge_liner.lua")


def test_silo_share():
    run_lua("forge_silo_share.lua")


def test_sites_outside():
    run_lua("forge_outside.lua")


def test_pack_belt():
    run_lua("forge_packbelt.lua")


def test_belt_mouths():
    run_lua("forge_mouths.lua")
