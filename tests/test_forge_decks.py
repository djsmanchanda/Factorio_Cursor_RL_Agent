# Path: tests/test_forge_decks.py | Purpose: Both space platforms hang together: foundation, magazine belts, no poles.
from tests.support.forge_ops import run_lua


def test_decks_hang_together():
    run_lua("forge_decks.lua", preferred="luajit")


def test_platform_or_freighter_first():
    run_lua("forge_first.lua", preferred="luajit")
