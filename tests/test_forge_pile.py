# Path: tests/test_forge_pile.py | Purpose: Check the drawing of the reactor plant for home.
import pytest
from tests.support.forge_ops import run_lua


@pytest.mark.fast
def test_pile():
    assert run_lua("forge_pile.lua", preferred="luajit").strip() == "pile: ok"
