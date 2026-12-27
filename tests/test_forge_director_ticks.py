# Path: tests/test_forge_director_ticks.py | Purpose: Exercise belt research and test-game lifecycle without Factorio.
import pytest

from tests.support.forge_ops import run_lua


@pytest.mark.parametrize("case", ["lanes", "probe", "study", "purple", "utility", "harbour", "discovery", "reports", "milestones", "speed_study"])
def test_director_ticks(case):
    run_lua("forge_director_ticks.lua", case, timeout=15)
