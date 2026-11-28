# Path: tests/test_mining_site_batch.py | Purpose: Compare native batch query logic with individual mining-site probes.

import random
from collections import Counter

import pytest

from orchestrator import live_base, stage_extraction
from planners.mining_geometry import paired_mining_drill_positions

pytestmark = pytest.mark.deterministic


@pytest.mark.lua
def test_batched_search_matches_scalar_on_generated_sites():
    lua = pytest.importorskip("lupa").LuaRuntime()
    lua.execute("""
        game={surfaces={fixture={
            find_entities_filtered=function(q)
                local low,high=q.area[1],q.area[2]
                local matches={}
                for _,e in ipairs(entities) do
                    if (not q.type or q.type==e.type) and (not q.name or q.name==e.name)
                        and e[1]<high[1] and e[3]>low[1]
                        and e[2]<high[2] and e[4]>low[2] then
                        matches[#matches+1]=e
                    end
                end
                return matches
            end,
            get_tile=function(x,y)
                local name=tiles[x..','..y] or 'grass-1'
                return {valid=name~='invalid',name=name}
            end,
        }}}
        rcon={print=function(value) reply=value end}
    """)

    class Client:
        def command(self, text):
            lua.execute(text.removeprefix("/sc "))
            return lua.globals().reply

    client = Client()
    rng = random.Random(98005)
    outcomes = Counter()
    for case in range(40):
        entities = [
            {1: x + 0.1, 2: y + 0.1, 3: x + 0.9, 4: y + 0.9,
             "type": "resource", "name": "iron-ore"}
            for x in range(-9, 13) for y in range(-8, 9)
            if rng.random() < 0.88
        ]
        for name, kind in (("copper-ore", "resource"), ("entity-ghost", "entity-ghost"),
                           ("tree-01", "tree"), ("steel-chest", "container")):
            for _ in range(rng.randrange(3)):
                x, y = rng.randrange(-11, 15), rng.randrange(-9, 10)
                entities.append({1: x + 0.1, 2: y + 0.1, 3: x + 0.9, 4: y + 0.9,
                                 "type": kind, "name": name})
        lua.globals().entities = lua.table_from(entities, recursive=True)
        lua.globals().tiles = lua.table_from({
            f"{rng.randrange(-12, 17)},{rng.randrange(-12, 13)}": rng.choice(("deepwater", "invalid"))
            for _ in range(rng.randrange(4))
        })
        reserved = frozenset((rng.randrange(-10, 16), rng.randrange(-11, 11))
                             for _ in range(rng.randrange(7)))
        count, cap = rng.randint(1, 4), rng.randint(0, 5)
        preferred = (rng.uniform(-8, 12), rng.uniform(-8, 8))
        budget = rng.choice((0, 1, 15, 33, 70))

        def excluded(lower, upper):
            return stage_extraction.box_touches_tiles(reserved, lower, upper)

        def area_clear(lower, upper):
            return not excluded(lower, upper) and live_base.area_clear(client, "fixture", lower, upper)

        def pure(centres):
            return live_base.drill_footprints_have_resource(client, "fixture", "iron-ore", centres)

        boxes = [stage_extraction._mining_row_box((0, 0), count + n) for n in range(cap + 1)]
        centres = paired_mining_drill_positions((0, 0), count + cap)

        def batch(candidates):
            return live_base.mining_site_reserves(client, "fixture", "iron-ore", candidates, boxes, centres, count)

        args = (preferred, (-9.5, -8.5), (12.5, 8.5), count, cap, area_clear, pure)
        kwargs = dict(excluded_box=excluded, max_candidates=budget)
        scalar = stage_extraction.choose_mining_origin_with_reserve(*args, **kwargs)
        batched = stage_extraction.choose_mining_origin_with_reserve(*args, **kwargs, survey_batch=batch)
        assert batched == scalar, case
        outcomes[None if scalar is None else scalar[1] == cap] += 1
    assert set(outcomes) == {None, False, True}


@pytest.mark.parametrize("reply", ["", "mining-sites|-1|end", "mining-sites|2,0|end",
                                  "mining-sites|1,0|end", "mining-sites|0,-1"])
def test_batch_rejects_missing_and_impossible_results(reply):
    class Client:
        def command(self, _text):
            return reply

    with pytest.raises(live_base.TelemetryError, match="mining site"):
        live_base.mining_site_reserves(Client(), "fixture", "iron-ore", [((0, 0), 1), ((1, 0), 0)],
                                       [((-6, -6), (7, 7)), ((-6, -6), (10, 7))],
                                       paired_mining_drill_positions((0, 0), 2), 1)


def test_future_reservation_limits_both_search_paths_before_native_obstruction():
    # A clear physical tile can still be reserved for another district.
    for columns in range(1, 6):
        for permitted in range(4):
            origin = (-15, 21)
            maximum = 4
            _, upper = stage_extraction._mining_row_box(origin, columns + permitted)
            reserved = frozenset({(int(upper[0]), origin[1])})
            def excluded(lo, hi):
                return stage_extraction.box_touches_tiles(reserved, lo, hi)

            for batch in (None, lambda sites: [limit for _, limit in sites]):
                assert stage_extraction.choose_mining_origin_with_reserve(
                    origin, (origin[0], origin[1] - 1), origin, columns, maximum,
                    lambda *_: True, lambda _: True, max_candidates=1,
                    excluded_box=excluded, survey_batch=batch,
                ) == (origin, permitted)


@pytest.mark.exhaustive
def test_mining_survey_bounds_are_monotone_for_all_integer_origins_and_widths():
    z3 = pytest.importorskip("z3", reason="install z3-solver to verify unbounded survey geometry")
    x, y, columns, extra, px, py = z3.Ints("x y columns extra px py")
    def inside(box):
        lo, hi = box
        return z3.And(lo[0] <= px, px < hi[0], lo[1] <= py, py < hi[1])

    # An arbitrary tile inside a smaller row cannot escape when columns are added.
    small = stage_extraction._mining_row_box((x, y), columns)
    large = stage_extraction._mining_row_box((x, y), columns + extra)
    solver = z3.Solver()
    solver.add(columns >= 1, extra >= 0, inside(small), z3.Not(inside(large)))
    assert solver.check() == z3.unsat

    # The two-by-two substation from 98005 lies in the surveyed northern band
    # for any integer translation, including either parity of a snapped centre.
    solver = z3.Solver()
    solver.add(columns >= 1, px >= x, px <= x + 2, py >= y - 6, py < y - 4,
               z3.Not(inside(small)))
    assert solver.check() == z3.unsat
