# Path: tests/test_forge_terrain.py | Purpose: Run the terrain census without a Factorio installation.
from tests.support.forge_ops import run_lua


def test_survey_rectangles():
    run_lua("forge_terrain.lua", preferred="lua", timeout=10)
