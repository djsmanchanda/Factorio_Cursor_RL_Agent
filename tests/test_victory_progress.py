# Path: tests/test_victory_progress.py | Purpose: Replay real 2.1.25 engine survey replies through the native victory ladder and its report path.
import json
from dataclasses import replace
from pathlib import Path

import pytest

from orchestrator.checkpoint_evidence import new_evidence_state, project_evidence, state_projection, evidence_failure
from orchestrator.checkpoint_milestones import FactorySnapshot, MILESTONE_IDS, evaluate_milestone
from orchestrator.checkpoint_observer import LiveCheckpointObservationAdapter
from orchestrator.checkpoint_restart_state import _decode_typed, _snapshot_record
from orchestrator.victory_progress import LADDER_TECHNOLOGIES, normalize_sample, survey_lua, victory_report
from training import laya_milestone_report as report

# Captured by tools/victory_engine_probe.py on fresh scratch worlds of the private 2.1.25 runtime.
ENGINE = json.loads((Path(__file__).parent / "fixtures" / "victory_survey_2125.json").read_text())


def _steps(scenario):
    return {step["step"]: FactorySnapshot(tick=step["reply"]["tick"], victory=normalize_sample(step["reply"]))
            for step in ENGINE["scenarios"][scenario]}


def _rungs(block):
    return {row["id"]: row for row in block["rungs"]}


def test_fixture_is_the_engine_and_survey_this_code_reads():
    assert ENGINE["engine"].startswith("2.1.25 (build 88022")
    reply = ENGINE["scenarios"]["space-age"][0]["reply"]
    assert set(reply["technologies"]) == set(LADDER_TECHNOLOGIES)  # every ladder technology exists in 2.1.25
    assert "storage.space_finish_script" in survey_lua("player") and "rcon.print" in survey_lua("player")


def test_space_age_rocket_launch_is_a_rung_and_only_the_edge_is_victory():
    s = _steps("space-age")
    order = ["fresh_world", "rocket_silo_researched", "platform_created", "rocket_launched"]
    launched = victory_report(s["fresh_world"], [s[name] for name in order])
    assert launched["ruleset"] == "space-age" and launched["native_script"] == "core/lualib/space-finish-script.lua"
    assert launched["earned"] == ["V1", "V2", "V3"] and launched["inherited"] == []
    assert launched["victory"]["status"] == "failed"  # a launched rocket is not the Space Age win
    won = victory_report(s["fresh_world"], [s[name] for name in order + ["platform_at_solar_system_edge"]])
    victory = won["victory"]
    assert victory["status"] == "passed" and victory["earned"] is True and victory["inherited"] is False
    assert victory["scenario_recorded"] is True and victory["victory_location"] == "solar-system-edge"
    assert victory["window"] == {"after_tick": s["rocket_launched"].tick,
                                 "by_tick": s["platform_at_solar_system_edge"].tick}
    assert won["earned"] == ["V1", "V2", "V3", "VICTORY"]
    assert _rungs(won)["V4"]["now"] is False and _rungs(won)["V10"]["earned"] is False


def test_reloaded_victory_save_is_inherited_preexisting_progress_not_a_run_win():
    reloaded = _steps("space-age-reloaded")["reloaded_victory_save"]
    block = victory_report(reloaded, [reloaded])
    assert block["victory"]["status"] == "passed"
    assert block["victory"]["inherited"] is True and block["victory"]["earned"] is False
    assert block["earned"] == [] and block["inherited"] == ["V1", "V2", "V3", "VICTORY"]


def test_no_victory_scenario_reaching_the_edge_claims_no_win():
    s = _steps("space-age-no-victory")
    block = victory_report(s["fresh_world"], list(s.values()))
    victory = block["victory"]
    assert victory["condition_met"] is True and victory["no_victory"] is True and victory["scenario_recorded"] is False
    assert victory["status"] == "failed" and victory["earned"] is False


def test_scenario_without_a_victory_script_reports_only_the_observed_condition():
    s = _steps("space-age")
    def scriptless(snapshot):
        return replace(snapshot, victory={**snapshot.victory, "space_finish": {"present": False}})
    block = victory_report(scriptless(s["fresh_world"]),
                           [scriptless(s["fresh_world"]), scriptless(s["platform_at_solar_system_edge"])])
    assert block["victory"]["status"] == "unknown" and block["victory"]["earned"] is None
    assert block["victory"]["scenario_script_present"] is False
    assert block["victory"]["scenario_recorded"] is None and block["victory"]["condition_met"] is True


def test_base_game_first_rocket_launch_is_the_silo_script_victory():
    s = _steps("base")
    block = victory_report(s["fresh_world"], list(s.values()))
    assert block["ruleset"] == "base" and [row["id"] for row in block["rungs"]] == ["V1", "V2", "VICTORY"]
    assert block["victory"]["status"] == "passed" and block["victory"]["scenario_recorded"] is True
    assert block["earned"] == ["V1", "V2", "VICTORY"]


def test_mining_productivity_4_passing_c9_is_not_victory():
    packs = ("automation-science-pack", "logistic-science-pack", "chemical-science-pack", "production-science-pack")
    def science(level, made):
        return {"packs": {p: {"produced": made, "consumed": made} for p in packs}, "labs": 4, "recyclers": 0,
                "mining_productivity_completed_level": level}
    fresh = _steps("space-age")["fresh_world"]
    before = replace(fresh, science=science(0, 0))
    after = replace(fresh, tick=fresh.tick + 60, science=science(4, 9),
                    victory={**fresh.victory, "tick": fresh.tick + 60})
    assert evaluate_milestone("C9", after, baseline=before).passed
    assert victory_report(before, [before, after])["victory"]["status"] == "failed"
    assert not any(cid.startswith("V") for cid in MILESTONE_IDS)  # the ladder never enters C0-C9


def test_unmeasured_baseline_and_failed_read_stay_unknown():
    s = _steps("space-age")
    old_bundle_baseline = FactorySnapshot(tick=1)  # restart bundle from before the victory survey
    block = victory_report(old_bundle_baseline, [s["platform_at_solar_system_edge"]])
    assert block["victory"]["status"] == "passed"
    assert block["victory"]["inherited"] is None and block["victory"]["earned"] is None and block["earned"] == []
    failed = FactorySnapshot(tick=3000, victory=normalize_sample("Cannot execute command"))
    block = victory_report(s["fresh_world"], [s["fresh_world"], failed])
    assert block["victory"]["status"] == "unknown" and block["current_available"] is False
    assert victory_report(FactorySnapshot(tick=0), [FactorySnapshot(tick=5)]) is None  # never surveyed: unmeasured


def test_live_read_restart_bundle_and_summary_report_carry_the_ladder():
    replies = iter(json.dumps(step["reply"]) for step in ENGINE["scenarios"]["space-age"])

    class Client:
        def command(self, text):
            assert "space_finish_script" in text
            return next(replies)

    adapter = LiveCheckpointObservationAdapter(Client())
    samples = [FactorySnapshot.from_mapping({"tick": tick, "victory": adapter._victory(adapter.client)})
               for tick in range(5)]
    # Restart bundles keep the run's baseline survey, so a resumed run still tells earned from inherited.
    restored = [_decode_typed(json.loads(json.dumps(_snapshot_record(item))), FactorySnapshot) for item in samples]
    assert restored == samples
    assert "victory" not in _snapshot_record(FactorySnapshot(tick=1))  # older bundle shape unchanged
    contract = project_evidence(restored[0], restored)
    assert contract["victory"]["victory"]["status"] == "passed"
    state = new_evidence_state()
    state["current_available"] = True
    evidence_failure(state)
    assert state_projection(restored[0], restored, state)["victory"]["victory"]["status"] == "unknown"
    block = report.from_contract(contract)
    assert block["victory"]["earned"] == ["V1", "V2", "V3", "VICTORY"]
    assert report.text(block).endswith("victory=passed:earned ladder_now=V1,V2,V3,VICTORY "
                                       "ladder_earned=V1,V2,V3,VICTORY")
    assert "victory" not in report.from_contract({"observed_events": []})  # pre-ladder journals unchanged


@pytest.mark.parametrize("reply", [
    {}, {"tick": 1, "force": "player", "mods": {"base": "2.1.25"}, "technologies": {"rocket-silo": "yes"},
         "rockets_launched": 0, "space_finish": {"present": False}, "silo": {"present": False},
         "game": {"finished": False, "finished_but_continuing": False}},
])
def test_malformed_replies_are_unavailable_not_negative(reply):
    assert normalize_sample(reply) == {"unavailable_reason": "victory_read_malformed"}

def test_foreign_force_or_ruleset_cannot_earn_victory_for_the_current_force():
    steps = _steps("space-age")
    start, win = steps["fresh_world"], steps["platform_at_solar_system_edge"]
    for key, other in [("force", "other"), ("space_age", False), ("engine", "different")]:
        foreign = replace(win, victory={**win.victory, key: other})
        report = victory_report(start, [start, foreign, start])
        assert report["earned"] == []
        assert report["victory"]["earned"] is None
        assert report["victory"]["status"] == "failed"


def test_restored_segment_attributes_only_a_transition_after_load():
    steps = _steps("space-age")
    evidence = victory_report(steps["fresh_world"], list(steps.values()))
    window = evidence["victory"]["window"]
    start, end = window["after_tick"], window["by_tick"]
    assert end - start > 1
    for tick, earned, inherited in [(start, True, False), (start + 1, None, None),
                                    (end, False, True), (end + 1, False, True)]:
        segment = report.from_contract({"observed_events": [], "victory": evidence}, loaded_tick=tick)["victory"]
        assert segment["victory"]["earned"] is earned and segment["victory"]["inherited"] is inherited
        assert ("VICTORY" in segment["earned"]) == (earned is True)
    assert evidence["victory"]["earned"] is True
