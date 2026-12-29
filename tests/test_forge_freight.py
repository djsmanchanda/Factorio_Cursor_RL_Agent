# Path: tests/test_forge_freight.py | Purpose: Landing plans and manual freight without the game.
import pytest

from tests.support.forge_ops import run_lua


@pytest.mark.parametrize("case", ["hop", "assembly", "reservations", "retry", "partial", "stall", "handoff", "unloading", "first-return", "pickup", "twin", "delivery", "hold", "bulk"])
def test_freight(case):
    run_lua("forge_freight.lua", case, required=True)
