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


def test_one_set_per_second_uses_technology_coefficients_and_preserves_resume_contract():
    observed, _ = pair(100)
    observed["technology"]["science_packs"] = {PACK: 1, "logistic-science-pack": 1,
                                               "chemical-science-pack": 1, "production-science-pack": 2}
    objective = ResearchObjective(one_per_second=True)
    assert objective.targets(observed) == observed["technology"]["science_packs"]
    assert ResearchObjective().targets(observed)[PACK] == .25
    state = objective.observe(*pair(100, made=30))
    with pytest.raises(ValueError, match="incompatible"):
        ResearchObjective(state=state)
    resumed = ResearchObjective(one_per_second=True, state=state)
    assert resumed.observe(*pair(36099, made=629))["science_sps"]["ten_minutes"] is None
    end = resumed.observe(*pair(36100, made=630))
    assert end["science_sps"]["ten_minutes"]["produced_sets_per_s"] == 1
    assert end["science_sps"]["ten_minutes"]["consumed_sets_per_s"] == 0
    assert not end["earned"] and end["achieved"] == 0


def test_parallel_lane_requirements_use_combined_demand_and_exclude_fluids():
    from training.laya_clean_runner import ROOT
    from training.laya_factory_status import compile_status
    from training.laya_science_frontier import science_capacity_plan

    catalog = json.loads((ROOT / "tests/fixtures/player_recipe_catalog.json").read_text())
    recipes = {r["name"]: dict(r, product_amount=r["products"][0]["amount"])
               for r in catalog["recipes"] if r["supported"] and len(r["products"]) == 1
               and r["name"] == r["products"][0]["name"]}
    targets = {p + "-science-pack": 1 for p in ("automation", "logistic", "chemical")}
    items = science_capacity_plan(compile_status({"recipes": recipes}, targets))["items"]
    assert items["iron-plate"]["per_s"] == 19.5
    assert items["iron-plate"]["machines_by_tier"]["electric-furnace"] == 32
    assert items["steel-plate"]["machines_by_tier"]["electric-furnace"] == 8
    assert items["iron-gear-wheel"]["machines_by_tier"]["assembling-machine-1"] == 4
    assert items["iron-plate"]["yellow_lanes"] == items["copper-cable"]["yellow_lanes"] == 3
    assert "yellow_lanes" not in items["petroleum-gas"]
    purple = science_capacity_plan(compile_status({"recipes": recipes}, {**targets, PURPLE: 1}))["items"]
    assert purple["iron-plate"]["per_s"] == pytest.approx(72)
    assert purple["rail"]["yellow_lanes"] == 2


def test_stall_diagnosis_scopes_attempts_to_last_reset_and_rates_to_terminal_tick():
    from training.laya_ops_runner import stall_diagnosis

    item = "underground-belt"
    guard = dict(last_reset={"tick": 1040661}, observed_tick=1060616, remaining_shortages={item: 4})
    results = [dict(tick=t, option_id="op.produce.module", operation="produce", code="material_shortage",
                    blocker_stock={item: n}) for t, n in [(1040660, 1), (1040661, 3), (1059000, 5)]]
    interval = dict(end_tick=1060616, produced={"chemical-science-pack": .046}, consumed={"chemical-science-pack": 0})
    state = dict(available=True, science_sps={"long": interval})
    info = stall_diagnosis(guard, results, state)
    assert info["ticks_since_reset"] == 19955 and info["decisions_since_reset"] == 2
    assert info["unsuccessful_choices"] == [dict(option_id="op.produce.module", code="material_shortage", count=2)]
    assert info["shortage_stock_samples"][item] == dict(first_tick=1040661, last_tick=1059000, first=3, last=5)
    assert info["science_flow"] == "production_without_consumption"
    interval["consumed"]["chemical-science-pack"] = .01
    assert stall_diagnosis(guard, results, state)["science_flow"] == "consumption_observed"
    interval["end_tick"] -= 1
    stale = stall_diagnosis(guard, results, state)
    assert stale["science_flow"] == "unmeasured" and stale["science_window"] is None
