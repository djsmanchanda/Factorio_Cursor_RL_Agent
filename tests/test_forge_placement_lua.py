# Path: tests/test_forge_placement_lua.py | Purpose: Exercise Forge placement retries and heat routing offline.
import pytest

from tests.support.forge_ops import run_lua


@pytest.mark.parametrize("case", ["geyser", "relay", "sealed", "wide", "foreign", "hangar", "alternate", "heat"])
def test_placement(case):
    run_lua("forge_placement.lua", case)


def test_steam_approach():
    run_lua("forge_steam.lua")


def test_compact_rows():
    run_lua("forge_compact.lua")


def test_wooden_pole_detour():
    run_lua("forge_wire.lua", timeout=10)
