# Path: tests/test_forge_rocket.py | Purpose: A rocket for the freighter does not wait for what nobody ordered.
from tests.support.forge_ops import run_lua


def test_a_full_order_leaves():
    run_lua("forge_rocket.lua", preferred="luajit")


def test_the_next_load_is_gathered_while_the_ship_is_away():
    run_lua("forge_larder.lua", preferred="luajit")
