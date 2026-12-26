# Path: tests/test_forge_pipenet.py | Purpose: Which drawn pipes hang together, checked without the game.
import pytest

from tests.support.forge_ops import run_lua

pytestmark = pytest.mark.contracts


def test_pipenet():
    assert "ok" in run_lua("forge_pipenet.lua", timeout=30)
