# Path: tests/test_forge_handoff.py | Purpose: When the engineer may leave a colony, and which rows are raised for utility science, without the game.
import pytest

from tests.support.forge_ops import run_lua


@pytest.mark.parametrize("script", ["forge_handoff.lua", "forge_pace.lua", "forge_multisilo.lua"])
def test_rule(script):
    run_lua(script, required=True)
