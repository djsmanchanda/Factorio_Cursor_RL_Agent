# Path: tests/test_forge_polar_yard.py | Purpose: Verify background Polar platform build, arming, export draining, and promotion.
import pytest
from tests.support.forge_ops import run_lua


@pytest.mark.fast
def test_polar_yard():
    assert run_lua("forge_polar_yard.lua", preferred="luajit").strip() == "ok"
