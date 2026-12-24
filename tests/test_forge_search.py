# Path: tests/test_forge_search.py | Purpose: Protect the Forge policy search: genome decoding, cost ordering and niching.
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "forge"))
import evolve  # noqa: E402

pytestmark = pytest.mark.contracts


def result(points, miles=(), code=0, advanced=0):
    rows = [{"event": "milestone", "name": n, "tick": t} for n, t in miles]
    rows += [{"event": "report", "tick": t, "research": [4, p], "made": {"advanced-circuit": advanced}} for t, p in points]
    return {"code": code, "rows": rows}


def ramp(end, rate, start=100_000, step=6_000):
    return [(t, max(0.0, (t - start) * rate)) for t in range(0, end + 1, step)]


def test_order_increments_become_cumulative_targets_and_band_is_dropped_when_off():
    g = evolve.fresh(random.Random(1))
    g.update(order=[["iron", 3], ["band", 1], ["iron", 2]], band_halves=0)
    assert evolve.decode(g, 1000)["order"] == [["iron", 3], ["iron", 5]]


def test_cost_orders_finished_then_progressing_then_stalled_then_failed():
    finished = evolve.cost(result(ramp(300_000, 1e-6), [("mp4", 700_000)]), 0)
    progressing = evolve.cost(result(ramp(402_000, 1.6e-6)), 0)
    stalled = evolve.cost(result([(t, 0.0) for t in range(0, 400_000, 6_000)], [("steel", 1), ("plastic", 2)], advanced=3000), 0)
    failed = evolve.cost(result([], code=1), 0)
    assert finished == 700_000 < progressing < stalled < failed


def test_projection_uses_the_slower_window_so_a_final_burst_cannot_win():
    steady = ramp(402_000, 1.2e-6)
    burst = [(t, p if t < 330_000 else p + (t - 330_000) * 3e-6) for t, p in steady]
    last_t, last_p = burst[-1]
    fast_only = last_t + (1 - last_p) / ((last_p - dict(burst)[last_t - 90_000]) / 90_000)
    assert evolve.cost(result(burst), 0) > fast_only


def test_survivors_keep_other_sites_alive_and_drop_duplicates():
    def genome(px, cost, n):
        return {"cost": cost, "g": {"px": px, "py": 0, "band_halves": 0, "order": [["iron", n]]}}
    pop = [genome(1, 100 + i, i) for i in range(10)] + [genome(1, 100, 0), genome(2, 500, 1)]
    kept = evolve.survivors(pop, size=8, niche=3)
    assert [x["cost"] for x in kept] == [100, 101, 102, 500]


def test_mutation_stays_inside_declared_bounds():
    rng = random.Random(3)
    g = evolve.fresh(rng)
    for _ in range(300):
        g = evolve.mutate(g, rng)
    for name, (low, high, _) in evolve.SCALARS.items():
        if name in g:
            assert low <= g[name] <= high, name
    assert {"oil", "coal", "plastic"} <= {k for k, _ in g["order"]}
