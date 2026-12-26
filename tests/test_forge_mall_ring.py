# Path: tests/test_forge_mall_ring.py | Purpose: The mall on its belt loop hangs together: belt, arms, poles, wires.
from tests.support.forge_ops import run_lua


def test_mall_ring_hangs_together():
    run_lua("forge_mall_ring.lua", preferred="luajit")
