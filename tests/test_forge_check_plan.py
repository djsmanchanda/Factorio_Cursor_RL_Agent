# Path: tests/test_forge_check_plan.py | Purpose: The plan checker must catch the breaks that once stopped a belt factory.
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("check_plan", Path(__file__).parents[1] / "forge/check_plan.py")
cp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cp)
pytestmark = pytest.mark.fast


def ent(n, x, y, d=0, kind="k", recipe=False, io=False):
    return dict(n=n, x=x + 0.5, y=y + 0.5, d=d, kind=kind, uid=1, recipe=recipe, io=io)


def belts(*xs, y=0, d=4, kind="k"):
    return [ent("transport-belt", x, y, d, kind) for x in xs]


def test_belt_runs_through_an_underground_pair():
    ents = belts(0, 5) + [ent("underground-belt", 1, 0, 4, io="input"), ent("underground-belt", 4, 0, 4, io="output")]
    _, feeds, dead, bad, clash = cp.check(ents)
    assert not bad and not clash
    assert (5, 0) in cp.reach(feeds, [(0, 0)])


def test_two_belts_on_one_tile_are_a_clash():
    *_, clash = cp.check(belts(0, 1, kind="lane") + belts(1, kind="trunk"))
    assert clash == [((1, 0), "lane", "trunk")]


def test_entrance_that_pairs_with_another_entrance_is_bad():
    ents = [ent("underground-belt", 0, 0, 4, io="input"), ent("underground-belt", 2, 0, 4, io="input"), ent("underground-belt", 4, 0, 4, io="output")]
    _, _, _, bad, _ = cp.check(ents)
    assert bad[0][2] == "pairs with another entrance"


def test_water_and_crude_pipes_side_by_side_are_one_system():
    well = [ent("pumpjack", 0, 5, 0), ent("pipe", 1, 3), ent("pipe", 1, 2)]
    pump = [ent("offshore-pump", 4, 2, 0), ent("pipe", 3, 2)]
    apart, _ = cp.pipes(well + pump)
    joined, _ = cp.pipes(well + pump + [ent("pipe", 2, 2)])
    assert not any("WELL" in c and "PUMP" in c for _, c in apart)
    assert any("WELL" in c and "PUMP" in c for _, c in joined)
