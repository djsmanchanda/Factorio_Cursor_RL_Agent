# Path: tests/test_forge_search.py | Purpose: Protect Forge policy and starting-kit searches with offline worlds.
import json
import random
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "forge"))
import evolve  # noqa: E402
import minkit  # noqa: E402

pytestmark = pytest.mark.contracts


@pytest.fixture(autouse=True)
def search_owner(monkeypatch):
    monkeypatch.setenv("FORGE_OWNER", "search-test")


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


@pytest.mark.parametrize("minutes,workers", [(0, 1), (1, 1), (0, 2)])
def test_worker_exception_is_archived_and_search_fails_after_draining(tmp_path, monkeypatch, minutes, workers):
    def run(name, cfg, **kwargs):
        if name == "ev-demo-1":
            raise FileNotFoundError("missing engine")
        if name != "ev-demo-2" or workers != 2:
            pytest.fail("unexpected replacement worker")
        return {**result(ramp(300_000, 1e-6)), "wall": 1, "dir": tmp_path / "world", "error": ""}

    monkeypatch.setattr(evolve.forge, "LAB", tmp_path)
    monkeypatch.setattr(evolve.forge, "run", run)
    monkeypatch.setattr(sys, "argv", ["evolve.py", "demo", "--workers", str(workers), "--minutes", str(minutes)])
    with pytest.raises(SystemExit, match=f"1 of {workers} evaluations failed"):
        evolve.main()
    root = tmp_path / "evolve/demo"
    rows = [json.loads(line) for line in (root / "archive.jsonl").read_text().splitlines()]
    assert len(rows) == workers
    failed, = [x for x in rows if x["err"]]
    assert failed["name"] == "ev-demo-1" and "missing engine" in failed["err"]
    assert failed["g"] == evolve.fresh(random.Random(1))
    assert failed["cost"] == evolve.cost(result([], code=1), 0)
    if workers == 1:
        assert not (root / "best.json").exists()
    else:
        assert json.loads((root / "best.json").read_text())["cost"] < failed["cost"]


def test_unsuccessful_engine_exits_are_counted_and_cannot_win_search(tmp_path, monkeypatch):
    monkeypatch.setattr(evolve.forge, "LAB", tmp_path)
    monkeypatch.setattr(evolve.forge, "run", lambda *a, **kw: {
        **result([], code=1), "wall": 0, "dir": tmp_path / "world", "error": "startup failed"})
    monkeypatch.setattr(sys, "argv", ["evolve.py", "demo", "--workers", "2", "--minutes", "0"])
    with pytest.raises(SystemExit, match="2 of 2 evaluations failed"):
        evolve.main()
    root = tmp_path / "evolve/demo"
    assert [json.loads(line)["code"] for line in (root / "archive.jsonl").read_text().splitlines()] == [1, 1]
    assert not (root / "best.json").exists()


def test_resume_skips_archived_errors_and_keeps_legacy_genomes(tmp_path, monkeypatch):
    archive = tmp_path / "prior.jsonl"
    rng = random.Random(8)
    good, bad = evolve.fresh(rng), evolve.fresh(rng)
    archive.write_text(json.dumps({"cost": 500000, "g": good}) + "\n" +
                       json.dumps({"cost": evolve.ERROR_COST, "g": bad, "err": "startup failed"}) + "\n")
    monkeypatch.setattr(evolve.forge, "LAB", tmp_path)
    monkeypatch.setattr(evolve.forge, "run", lambda *a, **kw: {
        **result(ramp(300_000, 1e-6)), "wall": 1, "dir": tmp_path / "world", "error": ""})
    monkeypatch.setattr(sys, "argv", ["evolve.py", "demo", "--workers", "2", "--minutes", "0", "--resume", str(archive)])
    evolve.main()
    genomes = [json.loads(line)["g"] for line in (tmp_path / "evolve/demo/archive.jsonl").read_text().splitlines()]
    assert len(genomes) == 2 and good in genomes and bad not in genomes


@pytest.mark.parametrize("fails", [False, True])
def test_kit_round_removes_only_its_temporary_input(tmp_path, monkeypatch, fails):
    monkeypatch.setattr(minkit, "LAB", tmp_path)
    monkeypatch.setattr(minkit.tempfile, "tempdir", str(tmp_path))
    out = tmp_path / "cohorts"
    out.mkdir()
    inputs = []

    def cohort(cmd, **kwargs):
        path = Path(cmd[3])
        inputs.append(path)
        assert json.loads(path.read_text())["w00"]["kit"] == minkit.FULL
        if fails:
            raise subprocess.CalledProcessError(1, cmd)
        (out / "demo-01.json").write_text(json.dumps({"demo-01-w00": {"milestones": {"rolling": 50}}}))

    monkeypatch.setattr(minkit.subprocess, "run", cohort)
    search = minkit.Search(SimpleNamespace(name="demo", workers=1, goal="rolling", host="", cfg={}))
    worlds = [(minkit.FULL, minkit.LAYOUTS[0])]
    if fails:
        with pytest.raises(subprocess.CalledProcessError):
            search.run(worlds)
    else:
        assert search.run(worlds) == [50]
        assert search.run(worlds) == [50]
        assert (out / "demo-01.json").exists()
    assert len(inputs) == 1 and not inputs[0].exists()


def test_failed_zero_start_stops_after_recording_one_attempt(tmp_path, monkeypatch):
    monkeypatch.setattr(minkit, "LAB", tmp_path)
    start = tmp_path / "kit.json"
    kit = dict.fromkeys(minkit.FULL, 0)
    start.write_text(json.dumps(kit))

    def run(self, worlds):
        if len(self.trail) >= 2:
            pytest.fail("retried unchanged failing start")
        return [50 if k == minkit.FULL else None for k, _ in worlds]

    monkeypatch.setattr(minkit.Search, "run", run)
    with pytest.raises(SystemExit, match="cannot grow"):
        minkit.search(SimpleNamespace(name="demo", goal="rolling", late=1.5, start=start))
    trail = json.loads((tmp_path / "cohorts/demo.trail.json").read_text())["trail"]
    assert [entry["what"] for entry in trail] == ["full kit", "start"]
    assert trail[-1]["kit"] == kit and trail[-1]["times"] == [None] * len(minkit.LAYOUTS)
