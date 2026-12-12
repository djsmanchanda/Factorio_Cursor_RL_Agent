# Path: tests/test_laya_science_rates.py | Purpose: Protect observed pack and complete-set rates independent of mission credit.
import json

import pytest

from tests.test_laya_research import PACK, pair
from tools.laya_checkpoint_regression import report
from training.laya_research import ResearchObjective
from training.laya_science_rates import run_sps, science_interval

pytestmark = pytest.mark.training
PURPLE = "production-science-pack"


def test_native_sps_subtracts_inherited_counters_and_normalizes_recipe_sets():
    start = dict(tick=123, produced={PACK: 500, PURPLE: 11}, consumed={PACK: 80, PURPLE: 7})
    end = dict(tick=723, produced={PACK: 505, PURPLE: 19}, consumed={PACK: 83, PURPLE: 13})
    rates = science_interval(start, end, {PACK: 1, PURPLE: 2})
    assert rates["game_seconds"] == 10
    assert rates["produced"] == {PACK: .5, PURPLE: .8}
    assert rates["consumed"] == {PACK: .3, PURPLE: .6}
    assert rates["produced_sets_per_s"] == .4
    assert rates["consumed_sets_per_s"] == .3
    assert rates["limiting_packs"] == [PURPLE]


def test_window_is_game_time_not_wall_time_and_does_not_require_research_service():
    objective = ResearchObjective()
    for tick, made in [(0, 50), (7200, 80), (14400, 140), (17999, 146), (18000, 146)]:
        obs, facts = pair(tick, made=made)
        obs["labs"].update(total=0, working=0, input_inventory={})
        state = objective.observe(obs, facts)
        if tick < 18000:
            assert state["science_sps"]["long"] is None
    assert objective.brief()["science_sps"]["recent"]["produced"][PACK] == pytest.approx(.1)
    assert state["science_sps"]["long"]["produced"][PACK] == pytest.approx(.32)
    assert state["science_sps"]["run"]["consumed_sets_per_s"] == 0
    assert "sps_samples" not in objective.brief()
    assert not state["earned"] and state["rungs"] == []
    clone = ResearchObjective(state=json.loads(json.dumps(objective.snapshot())))
    assert clone.observe(*pair(23100, made=146)) == objective.observe(*pair(23100, made=146))
    assert clone.brief()["science_sps"]["recent"]["produced"][PACK] == 0
    assert clone.brief()["science_sps"]["recent"]["game_seconds"] == pytest.approx((23100 - 17999) / 60)


def test_unknown_telemetry_breaks_rolling_window_not_a_synthetic_zero():
    objective = ResearchObjective()
    objective.observe(*pair(0))
    assert objective.observe(*pair(3650, made=5))["science_sps"]["recent"]
    obs, facts = pair(4000, made=8)
    facts["infrastructure_counts"]["recycler"] = 1
    assert objective.observe(obs, facts)["science_sps"] is None
    fresh = objective.observe(*pair(7300, made=10))
    assert fresh["science_sps"]["recent"] is None
    assert fresh["science_sps"]["run"]["produced"][PACK] == pytest.approx(600/7300)


@pytest.mark.parametrize("bad", [dict(tick=1), dict(consumed={}), dict(produced={PACK: 9}),
                                  dict(produced={PACK: True}), dict(produced={PACK: float("nan")}),
                                  dict(canonical="another"), dict(mods={})])
def test_never_infer_a_rate_from_incomparable_samples(bad):
    start = dict(tick=1, packs={PACK: 1}, canonical="tech", mods={"base": "2"},
                 produced={PACK: 10}, consumed={PACK: 0})
    evidence = dict(available=True, initial=start, previous={**start, "tick": 601, **bad})
    assert run_sps(evidence) is None


def test_regression_sps_replays_legacy_jobs_without_losing_the_denominator(tmp_path):
    obj = ResearchObjective()
    obj.observe(*pair(120, made=66))
    state = obj.observe(*pair(720, made=71))
    state.pop("science_sps")
    jobs = [dict(arm="test", id=str(n), seed=n, checkpoint="C6") for n in range(3)]
    (tmp_path/"planned-jobs.json").write_text(json.dumps({"jobs": jobs}))
    (tmp_path/"regression.json").write_text(json.dumps({"name": "sps"}))
    observed = [{**j, "loaded_tick": load, "research_acceptance": state, "status": "completed",
                 "runner_stop": "stalled"} for j, load in zip(jobs, [100, 500])]
    (tmp_path/"job-status.json").write_text(json.dumps({"name": "sps", "jobs": observed}))
    ok, crossed, missing = report(tmp_path)["science_sps"]["jobs"]
    assert ok["sps"]["produced"][PACK] == .5 and ok["stop"] == "stalled"
    assert crossed["sps"] is None and missing["sps"] is None and missing["status"] == "unknown"


def test_human_sps_report_uses_only_matching_research_target(tmp_path, capsys):
    from tools.laya_checkpoint_regression import main

    obj = ResearchObjective()
    obj.observe(*pair(100))
    state = obj.observe(*pair(700, made=5, consumed=2))
    job = dict(id="seed", arm="control", seed=1, checkpoint="C6")
    (tmp_path/"planned-jobs.json").write_text(json.dumps({"jobs": [job]}))
    (tmp_path/"job-status.json").write_text(json.dumps({"name": "sps", "jobs": [
        dict(job, research_acceptance=state, status="timeout", loaded_tick=100)]}))
    args = ["sps", "--registry", str(tmp_path.parent), "--root", str(tmp_path)]
    for target in (state["requested"], "other"):
        (tmp_path/"regression.json").write_text(json.dumps({"name": "sps", "research_target": target}))
        main(args)
        output = capsys.readouterr().out
        assert "seed timeout" in output
        assert ("red=0.5/0.2 sets/s=0.5/0.2" if target == state["requested"] else "SPS unavailable") in output
