# Path: tests/test_forge_exports.py | Purpose: Verify off-world stock gating before polar commissioning.
from tests.support.forge_ops import run_lua


def test_industrial_pickups():
    assert "ok" in run_lua("forge_exports.lua", required=True)
