# Path: tests/test_forge_ship_kit.py | Purpose: Run Lua unit tests for Fix B (early freighter hub and parallel colony kit loading).
from tests.support.forge_ops import run_lua


def test_ship_kit_parallel_loading():
    assert "ok" in run_lua("forge_ship_kit.lua", required=True)
