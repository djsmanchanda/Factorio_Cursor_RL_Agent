# Path: tests/test_forge_gleba_lua.py | Purpose: Exercise the Gleba orchard survey and colony bootstrap without Factorio.
import pytest

from tests.support.forge_ops import run_lua


@pytest.mark.parametrize("case", [
    "orchards", "routes", "harvest", "normal", "pair", "dry", "starved", "power", "one", "timeout",
])
def test_gleba(case):
    run_lua("forge_gleba.lua", case, required=True)
