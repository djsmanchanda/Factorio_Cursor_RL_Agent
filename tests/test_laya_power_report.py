# Path: tests/test_laya_power_report.py | Purpose: Prevent global grid health from masking remote outages in archived decisions.
import pytest

from tools.laya_power_report import report


def decision(index, tick, share=0.8):
    flow = dict(has_generation=True, requested_load_w=100, satisfaction=share, delivered_load_w=100 * share)
    physical = dict(tick=tick, grids={"0": flow})
    return dict(run_id="c6", index=index, tick=tick-10,
                state=dict(observation_digest=dict(factory_status=dict(physical_supply=physical))))


def test_healthy_grid_unserved_network_and_unpowered_drills_remain_distinct():
    d = decision(0, 100, 1)
    digest = d["state"]["observation_digest"]
    physical = digest["factory_status"]["physical_supply"]
    physical["grids"]["26"] = dict(has_generation=False, requested_load_w=100, available_generation_w=0,
                                    delivered_load_w=0, satisfaction=0)
    physical["ore_outlets"] = {"copper-ore": dict(ore="copper-ore", tick=94, outlets={
        str(i): dict(unit=i, drills=2, position={"x": i, "y": 1}, drill_statuses={"no_power": 2})
        for i in (3, 4, 5)})}
    digest["research"] = dict(observation=dict(available=True, report_ticks=dict(science=92),
                                             labs=dict(total=2, working=0, status_counts={"no_power": 1, "low_power": 1})))
    data = report([d])
    assert data["grids"]["0"]["below_95"] == 0
    assert data["grids"]["26"]["unserved_without_generation"]["observations"] == 1
    assert not data["grids"]["26"]["sustained"]
    copper = data["linked_drills"]["copper-ore"]
    assert copper["latest"] == {"drills": 6, "unpowered": 6, "tick": 94}
    assert copper["affected_outlets"]["4"]["position"] == {"x": 4, "y": 1}
    assert data["labs"]["unpowered"]["peak_count"] == 1
    clipped = report([d], through_tick=93)
    assert not clipped["grids"] and not clipped["linked_drills"] and clipped["labs"] == data["labs"]


def test_reports_whole_qualified_streak_once_excluding_spikes_gaps_and_repeated_ticks():
    ticks = [100, 1900, 1900, 3700, 3800, 4100, 4200, 4300, 6500]
    rows = [decision(i, t, 0.95 if i == 6 else 0.8) for i, t in enumerate(ticks)]
    rows[1]["state"]["observation_digest"]["factory_status"]["physical_supply"]["grids"]["0"].update(
        satisfaction=0.5, delivered_load_w=50)
    assert not report(rows, through_tick=3700)["grids"]["0"]["sustained"]
    grid = report(rows)["grids"]["0"]
    assert grid["streaks"] == 3 and grid["below_95"] == 8
    assert grid["sustained"] == [dict(start=100, tick=4100, span_ticks=4000, samples=5, sustained=True,
                                      minimum=dict(tick=1900, share=0.5, requested_w=100, delivered_w=50))]


def test_missing_survey_or_missing_decision_breaks_continuity():
    rows = [decision(i, 100+i*900) for i in range(6)]
    assert len(report(rows)["grids"]["0"]["sustained"]) == 1
    rows[2]["state"]["observation_digest"] = {}
    assert not report(rows)["grids"]["0"]["sustained"]
    del rows[2]
    assert not report(rows)["grids"]["0"]["sustained"]


def test_sparse_status_census_or_storage_output_does_not_prove_an_outage():
    d = decision(0, 300)
    digest = d["state"]["observation_digest"]
    physical = digest["factory_status"]["physical_supply"]
    physical["grids"]["0"].update(has_generation=False, available_generation_w=0)
    physical["ore_outlets"] = {"stone": dict(ore="stone", tick=298, outlets={
        "1": dict(unit=1, drills=2, drill_statuses={"no_power": 1})})}
    digest["research"] = dict(observation=dict(available=True, report_ticks=dict(science=299),
                                             labs=dict(total=1, status_counts={})))
    data = report([d])
    assert not data["grids"]["0"]["unserved_without_generation"]
    assert not data["linked_drills"] and not data["labs"]["surveys"]


def test_different_runs_and_repeated_indices_cannot_be_pooled():
    row = decision(0, 100)
    for other in (row, dict(decision(1, 200), run_id="another")):
        with pytest.raises(ValueError):
            report([row, other])
