# Path: tests/test_laya_research.py | Purpose: Protect level-aware research completion, useful throughput ramp and funded operation boundaries.
import copy
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from training.laya_research import ResearchObjective
from orchestrator.research_operations import research_observation, select_research
from planners.research_labs import logistic_lab_row
from planners.plan_validation import validate_no_collisions
from orchestrator.work_state import WorkStateSignal

PACK = "automation-science-pack"


def reports(tick=100, *, level=4, complete=False):
    tech = {"name": "mining-productivity-3", "canonical_name": "mining-productivity-3",
            "requested_name": "mining-productivity-4", "requested_level": 4, "current_level": level,
            "target_completed": complete, "state": "completed" if complete else "current",
            "researched": complete and level == 4, "enabled": True, "science_packs": {PACK: 1},
            "research_unit_count": 1000}
    science = json.loads((Path(__file__).parent / "fixtures/science_status/science_progressing_start.json").read_text())
    science["tick"] = tick
    science["research"].update(current="mining-productivity-3", progress=0, queue=["mining-productivity-3"])
    return {"research": {"ok": True, "force": "player", "tick": tick, "technology": tech,
                         "current_research": "mining-productivity-3", "research_progress": 0,
                         "research_queue": ["mining-productivity-3"]}, "science": science}


def pair(tick, *, made=0, consumed=0, progress=0, complete=False, inventory=10, level=4):
    raw = reports(tick, complete=complete, level=level)
    raw["research"]["research_progress"] = progress
    raw["science"]["labs"]["input_inventory"][PACK] = inventory
    observed = research_observation(raw, tick=tick, surface="nauvis", force="player", requested="mining-productivity-4")
    facts = {"tick": tick, "surface": "nauvis", "force": "player", "mods": {"base": "2.1.23"},
             "production": {PACK: made}, "consumption": {PACK: consumed}, "networks": {},
             "infrastructure_counts": {"lab": 1},
             "recipe_observations": {PACK: {"enabled": True, "ingredients": [{"name": "iron-plate"}], "machine_speeds": {}}}}
    return observed, facts


@pytest.mark.integration
def test_runner_checks_research_after_an_operation_spans_the_stall_window(tmp_path, monkeypatch):
    from orchestrator import research_operations
    from training.laya_clean_runner import Settings
    from training.laya_guided_policy import GuidedPolicy
    from training.laya_ops_runner import run

    class WaitPolicy(GuidedPolicy):
        def choose(self, state, menu):
            waits = [option for option in menu["options"] if option["option_id"] == "wait.300"]
            return super().choose(state, {**menu, "options": waits})

    for outcome, expected in (("unchanged", "stalled"), ("progress", "decision_budget"),
                              ("complete", "research_complete")):
        world = SimpleNamespace(root=None, tick=100, advances=0)

        def advance(ticks):
            world.advances += 1
            world.tick += ticks if world.advances == 1 else 24_000

        def query():
            packs = 12 if world.advances == 2 and outcome != "unchanged" else 0
            _, facts = pair(world.tick, made=packs, consumed=packs)
            return {**facts, "machines": [], "ports": [], "resources": [], "recipes": {}}

        def read_reports(*_args, **_kwargs):
            complete = world.advances == 2 and outcome == "complete"
            raw = reports(world.tick, complete=complete, level=5 if complete else 4)
            if world.advances == 2 and outcome == "progress":
                raw["research"]["research_progress"] = 0.012
            return raw

        monkeypatch.setattr(research_operations, "collect_research_reports", read_reports)
        world.query, world.advance = query, advance
        summary = run(world, WaitPolicy(7), journal=tmp_path / outcome / "clean-decisions.jsonl",
                      decisions=2, measure_ticks=600, seed=7, run_id=outcome,
                      session=SimpleNamespace(bridge=object(), close=lambda: None),
                      settings=Settings(research_target="mining-productivity-4"),
                      objective_mode="research_completion")
        assert summary["stop"] == expected
        assert summary["research_acceptance"]["research_units"] == {
            "unchanged": 0, "progress": 12, "complete": 1000,
        }[outcome]
        assert summary["research_acceptance"]["earned"] is (outcome == "complete")
        if outcome != "unchanged":
            assert summary["progress_guard"]["last_reset"]["reasons"] == ["research_units"]
            assert summary["progress_guard"]["last_reset"]["tick"] == world.tick


@pytest.mark.integration
def test_decision_encoder_matches_the_journal_and_native_report(tmp_path, monkeypatch):
    import math
    import numpy as np
    from training.laya_clean_runner import Settings
    from training.laya_guided_policy import GuidedPolicy
    from training.laya_offline_policy import FEATURE_DIMS, extract_menu_features
    from training.laya_ops_runner import run

    _, facts = pair(100, made=18, consumed=0)
    facts.update(machines=[], ports=[], resources=[], recipes={})
    facts["infrastructure_counts"]["lab"] = 9
    monkeypatch.setattr("orchestrator.research_operations.collect_research_reports", lambda *_a, **_kw: reports())
    world = SimpleNamespace(root=None, query=lambda: facts, advance=lambda ticks: None)
    session = SimpleNamespace(bridge=object(), close=lambda: None)

    class CapturingPolicy(GuidedPolicy):
        def choose(self, state, menu):
            self.matrix, self.rows = extract_menu_features(state, menu)
            distribution = self.distribution(state, menu)
            return {**next(row for row in distribution if row["option_id"].startswith("wait.")),
                    "distribution": distribution}

    policy = CapturingPolicy(7, encoder_version="science-v3")
    journal = tmp_path / "journal.jsonl"
    run(world, policy, journal=journal, decisions=1, measure_ticks=600, seed=7, run_id="research",
        session=session, settings=Settings(research_target="mining-productivity-4"), objective_mode="research_completion")
    record = json.loads(journal.with_name("decision-states.jsonl").read_text())
    state = record["state"]
    menu = {key: record[key] for key in ("needs", "options", "goal_reserve")}
    matrix, rows = extract_menu_features(state, menu)
    assert matrix.shape == (len(record["options"]), FEATURE_DIMS["science-v3"])
    np.testing.assert_array_equal(matrix, policy.matrix)
    assert rows == policy.rows
    assert [r["option_id"] for r in rows] == [o["option_id"] for o in record["options"]]
    assert any(r["features"]["condition"] == "available" for r in rows)
    # Native counters are sparse samples. Native lab inventory is a complete sparse census.
    np.testing.assert_allclose(matrix[0, -31:-3], [
        math.log1p(18) / 5, 1, 0, 0, 0, 0, 0, 0,  # produced
        0, 1, 0, 0, 0, 0, 0, 0,                   # consumed
        math.log1p(10) / 5, 1, 0, 1, 0, 1, 0, 1,  # lab inventory
        math.log1p(1) / 3, 1, math.log1p(1) / 3, 1,  # native total and working labs
    ])
    research = state["observation_digest"]["research"]
    assert "previous" not in research["objective"]
    assert "supply_deficit" not in research
    del research["feature_sample"]
    historical, _ = extract_menu_features(state, menu)
    np.testing.assert_array_equal(historical[0, -31:-15], np.zeros(16))
    np.testing.assert_array_equal(historical[0, -15:-3], matrix[0, -15:-3])


@pytest.mark.integration
def test_ops_journals_idle_lab_supply_from_its_existing_observations(tmp_path, monkeypatch):
    from training.laya_clean_runner import Settings
    from training.laya_guided_policy import GuidedPolicy
    from training.laya_ops_runner import run

    raw = reports()
    raw["science"]["labs"].update(working=0, status_counts={"missing_science_packs": 1}, input_inventory={})
    _, facts = pair(100, made=4, consumed=0)
    facts.update(machines=[], ports=[], resources=[], recipes={}, networks={"1": {"items": {PACK: 4}}})
    reads = []

    def collect(*_args, **_kwargs):
        reads.append("research")
        return raw

    def query():
        reads.append("world")
        return facts

    class WaitPolicy(GuidedPolicy):
        def choose(self, state, menu):
            return {"option_id": "wait.300", "need_id": "wait", "probability": 1.0, "rules": []}

    monkeypatch.setattr("orchestrator.research_operations.collect_research_reports", collect)
    journal = tmp_path / "journal.jsonl"
    run(SimpleNamespace(root=None, query=query, advance=lambda ticks: None), WaitPolicy(7), journal=journal,
        decisions=1, measure_ticks=600, seed=7, run_id="research", objective_mode="research_completion",
        settings=Settings(research_target="mining-productivity-4", ops_research_supply_deficit=True),
        session=SimpleNamespace(bridge=object(), close=lambda: None))
    assert reads.count("research") == 1 and reads.count("world") == 2
    record = json.loads(journal.with_name("decision-states.jsonl").read_text())
    assert record["phase"] == "C0"
    supply = record["state"]["observation_digest"]["research"]["supply_deficit"]["packs"][PACK]
    assert supply["deficit"] == "delivery_gap" and supply["options"] == ["op.research_labs.reconcile"]


def test_decision_research_sample_does_not_attribute_alternate_consumption_or_stale_counters():
    from training.laya_research import decision_research_sample, research_decision_features

    observed, facts = pair(100, made=12, consumed=23)
    objective = ResearchObjective()
    objective.observe(observed, facts)
    sample = decision_research_sample(observed, facts, objective)
    later, facts = pair(200, made=15, consumed=24)
    facts["infrastructure_counts"]["recycler"] = 1
    objective.observe(later, facts)
    later_sample = decision_research_sample(later, facts, objective)
    counters = research_decision_features({"observation": later, "feature_sample": later_sample})
    assert counters["produced"][PACK] == 15
    assert counters["consumed"][PACK] is None
    stale = research_decision_features({"observation": later, "feature_sample": sample})
    assert stale["produced"][PACK] is stale["consumed"][PACK] is None
    assert stale["lab_inventory"][PACK] == 10
    invalid = research_decision_features({"observation": {**later, "available": False}})
    assert invalid["labs"] is invalid["lab_inventory"][PACK] is None


def test_unchanged_science_reports_keep_fresh_research_evidence(tmp_path, monkeypatch):
    from orchestrator.game_bridge import GameBridge, load_json

    monkeypatch.setattr("orchestrator.game_bridge.RconClient", lambda *a, **kw: object())
    bridge = GameBridge(tmp_path, retain_reports=2)
    directory = tmp_path / "factorio_mod/science_reports"
    directory.mkdir(parents=True)
    objective = ResearchObjective()
    for tick in (100, 1000, 2000):
        raw = reports(tick)
        path = directory / f"science_status_{tick}.json"

        def command(text):
            assert text.startswith("/science_status ")
            path.write_text(json.dumps(raw["science"]))
            return ""

        monkeypatch.setattr(bridge, "command", command)
        raw["science"] = load_json(bridge.science_status("nauvis", "player"))
        observation = research_observation(raw, tick=tick, surface="nauvis", force="player",
                                           requested="mining-productivity-4")
        _, facts = pair(tick)
        evidence = objective.observe(observation, facts)
        assert evidence["available"], evidence["reason"]
        assert evidence["previous"]["tick"] == tick
        assert not evidence["earned"]
        assert len(list(directory.glob("*.json"))) <= 2


@pytest.mark.parametrize("mutation", ["stale", "force", "level", "identity"])
def test_research_report_fails_closed(mutation):
    raw = reports()
    if mutation == "stale": raw["research"]["tick"] = 0
    if mutation == "force": raw["research"]["force"] = "other"
    if mutation == "level": raw["research"]["technology"]["requested_level"] = 3
    if mutation == "identity": raw["research"]["technology"]["canonical_name"] = "unrelated"
    result = research_observation(raw, tick=500 if mutation == "stale" else 100,
                                  surface="nauvis", force="player", requested="mining-productivity-4")
    assert result["available"] is False


def test_science_production_alone_and_precompleted_start_cannot_earn_research():
    objective = ResearchObjective()
    objective.observe(*pair(0), service_ok=True)
    result = objective.observe(*pair(18000, made=10000, consumed=0), service_ok=True)
    assert not result["earned"] and result["target"] == 0.25
    precompleted = ResearchObjective()
    precompleted.observe(*pair(0, complete=True, level=5, progress=.1), service_ok=True)
    result = precompleted.observe(*pair(18000, made=100, consumed=100, complete=True, level=5, progress=.2),
                                  service_ok=True)
    assert not result["earned"] and result["ineligible_start"]
    assert not result["progressed"] and result["research_units"] == 0


def test_progressive_target_requires_useful_consumed_window_and_restores_exactly():
    objective = ResearchObjective(sustain_ticks=600)
    objective.observe(*pair(0), service_ok=True)
    restored = ResearchObjective(sustain_ticks=600, state=json.loads(json.dumps(objective.snapshot())))
    data = pair(600, made=3, consumed=3, progress=.003)
    result = objective.observe(*data, service_ok=True)
    assert result == restored.observe(*data, service_ok=True)
    assert result["target"] == .5 and result["achieved"] == .25 and result["advanced"]
    assert not result["earned"] and result["research_units"] == 3
    # Changing demand neither manufactures science nor increments useful research.
    repeat = objective.observe(*data, service_ok=True)
    assert repeat["research_units"] == 3
    assert repeat["rungs"] == [{"rate": 0.25, "start_tick": 0, "tick": 600}]


@pytest.mark.parametrize("condition", ["inventory_depleted", "service_lost", "fault", "not_consumed", "alternate_consumer"])
def test_ramp_does_not_advance_from_depletion_faults_or_unconsumed_stock(condition):
    objective = ResearchObjective(sustain_ticks=600)
    objective.observe(*pair(0), service_ok=True)
    obs, facts = pair(600, made=3, consumed=3, progress=.003)
    if condition == "inventory_depleted": obs["labs"]["input_inventory"][PACK] = 0
    if condition == "not_consumed": facts["consumption"][PACK] = 0
    if condition == "alternate_consumer": facts["infrastructure_counts"]["recycler"] = 1
    result = objective.observe(obs, facts, service_ok=condition != "service_lost", clean=condition != "fault")
    assert result["target"] == .25 and result["achieved"] == 0


def test_completed_requested_level_needs_fresh_factory_earned_supply():
    objective = ResearchObjective()
    objective.observe(*pair(0), service_ok=True)
    result = objective.observe(*pair(600, made=10, consumed=10, complete=True), service_ok=True)
    assert result["earned"] and result["reason"] == "requested_level_completed_with_earned_supply"
    assert result["requested"] == "mining-productivity-4"


def test_funded_lab_geometry_has_no_scaffolding_or_item_grants():
    plan = logistic_lab_row(6, {PACK: 1, "chemical-science-pack": 1})
    validate_no_collisions([("labs", plan)])
    actions = plan["phases"][0]["actions"]
    assert all(a["action_type"] == "place_ghost" for a in actions)
    assert sum(a["entity"] == "lab" for a in actions) == 6
    assert not any(a["entity"] in {"electric-energy-interface", "substation"} for a in actions)
    assert all(a["logistic_sections"][0]["requests"] for a in actions if a["entity"] == "requester-chest")


def test_lab_reconcile_exposes_the_last_bridge_bill_for_the_same_request():
    from training.laya_research import add_research_options

    # Wave 23 control 99605, decision 278. Eleven poles is the restock
    # target after competing commitments, while four are for this bridge.
    observed, facts = pair(907434)
    observed["owned_labs"] = {"state": "pending", "target_count": 1}
    params = {"count": 1, "packs": {PACK: 1}}
    receipt = {"ok": False, "code": "material_shortage", "tick": 906353, "params": params,
               "details": {"stage": "power_bridge", "required": {"medium-electric-pole": 11},
                           "remaining_bridge_bill": {"medium-electric-pole": 4}}}

    def option(last_receipt):
        board = {"targets": {PACK: 0.25}, "needs": []}
        menu = add_research_options({"options": []}, board, observed, facts, ResearchObjective(),
                                    dedicated=True, lab_receipt=last_receipt)
        return next(o for o in menu["options"] if o["option_id"] == "op.research_labs.reconcile")

    reconcile = option(receipt)
    assert reconcile["params"] == params
    assert reconcile["features"]["remaining_bridge_bill"] == {"medium-electric-pole": 4}
    assert reconcile["features"]["last_attempt_tick"] == 906353
    assert "bill" not in reconcile and "row_bill" not in reconcile
    assert "remaining_bridge_bill" not in option({**receipt, "params": {**params, "count": 2}})["features"]


def test_research_selection_is_guarded_idempotent_and_checks_readback(monkeypatch):
    import orchestrator.research_operations as module
    monkeypatch.setattr(module, "load_json", lambda value: value)
    before = reports()["research"]
    before.update(current_research=None, research_queue=[])
    before["technology"]["state"] = "available"
    calls = []
    def select(technology, **kwargs):
        calls.append(technology)
        before.update(current_research="mining-productivity-3", research_queue=["mining-productivity-3"])
        return {"ok": True, "force": "player", "technology": technology, "canonical_name": "mining-productivity-3", "tick": 100}
    bridge = SimpleNamespace(research_status=lambda **_: copy.deepcopy(before), set_research=select)
    outcome = select_research(bridge, force="player", technology="mining-productivity-4", expected_current=None, expected_queue=[])
    assert outcome["verified"] and outcome["submitted"]
    result = select_research(bridge, force="player", technology="mining-productivity-4",
                             expected_current="mining-productivity-3", expected_queue=["mining-productivity-3"])
    assert result["idempotent"] and calls == ["mining-productivity-4"]
    with pytest.raises(WorkStateSignal) as error:
        select_research(bridge, force="player", technology="mining-productivity-4", expected_current=None, expected_queue=[])
    assert error.value.code == "research_queue_changed"


def test_repeatable_level_transition_counts_real_progress_across_reset():
    objective = ResearchObjective(sustain_ticks=600)
    observed, facts = pair(0, made=100, consumed=100, progress=.9)
    observed["technology"].update(requested_level=4, current_level=3, state="future")
    objective.observe(observed, facts, service_ok=True)
    after, facts = pair(600, progress=.01, made=100, consumed=100)
    after["technology"]["research_unit_count"] = 2000
    result = objective.observe(after, facts, service_ok=True)
    assert result["progressed"] and result["research_units"] == pytest.approx(120)
    assert not result["earned"]
    # Complete level 4 with inherited supply. Work on level 5 cannot add level 4 progress.
    completion = objective.observe(*pair(1200, made=100, consumed=100, progress=.1, complete=True, level=5))
    assert not completion["earned"] and completion["progressed"]
    assert completion["research_units"] == pytest.approx(2100)
    for tick, progress in ((1800, .1), (2400, .3)):
        after = objective.observe(*pair(tick, made=100, consumed=100, progress=progress, complete=True, level=5))
        assert not after["progressed"] and after["research_units"] == pytest.approx(2100)


def test_fixed_target_keeps_rate_while_recording_sustained_consumption():
    objective = ResearchObjective(progressive=False, sustain_ticks=600)
    objective.observe(*pair(0), service_ok=True)
    result = objective.observe(*pair(600, progress=.003, made=3, consumed=3), service_ok=True)
    assert result["target"] == .25 and result["achieved"] == .25 and not result["advanced"]


def test_science_readiness_is_separate_from_research_phase():
    from training.laya_mission import PHASES, research_phase
    reached = [p["phase_id"] for p in PHASES]
    assert research_phase(reached, {PACK: .25})["phase_id"] == "R1"
    assert research_phase(reached[:-1], {PACK: .25})["targets"] == {PACK: .25}


def test_lab_packet_retries_use_same_owned_plan_and_real_bill(tmp_path, monkeypatch):
    import orchestrator.research_operations as operation
    from orchestrator import autonomous_builder as ab
    from orchestrator.material_reservations import MaterialReservationLedger, plan_material_bill
    ledger=MaterialReservationLedger(tmp_path/'script-output',episode_id='labs',surface='nauvis',force='player')
    monkeypatch.setattr(ab,'_MATERIAL_RESERVATION_LEDGER',ledger)
    monkeypatch.setattr(ab.live_base,'find_clear_area',lambda *a,**kw:(20,20))
    submitted=[]
    monkeypatch.setattr(ab,'_submit',lambda c,b,s,p,name,emit,**kw:submitted.append((name,copy.deepcopy(p))))
    monkeypatch.setattr('orchestrator.construction_coverage._await_bot_built_infrastructure',lambda *a,**kw:None)
    monkeypatch.setattr(ab,'extend_power',lambda *a,**kw:None)
    monkeypatch.setattr(ab,'ensure_logistic_coverage',lambda *a,**kw:None)
    session=SimpleNamespace(client=object(),bridge=object(),reference_point=(0,0),emit=lambda _:None)
    first=operation.build_labs(session,count=1,packs={PACK:1})
    second=operation.build_labs(session,count=1,packs={PACK:1})
    assert first==second and len(submitted)==4
    assert submitted[:2]==submitted[2:]
    assert all(a["action_type"]=="configure_entity" for a in submitted[1][1]["phases"][0]["actions"])
    assert plan_material_bill(submitted[0][1])=={'lab':1,'requester-chest':1,'inserter':1,'medium-electric-pole':1}


def test_background_production_cannot_repeatedly_credit_one_finite_obligation():
    from training.laya_research import finite_material_progress
    memory={}
    result={'operation':'foundation','params':{'recipe':'iron-plate'},'ok':False,'code':'material_shortage',
            'details':{'stage':'owned','required':{'inserter':4},'available':{}}}
    assert finite_material_progress(memory,[result],{}, {'inserter':100})==[]
    credited=finite_material_progress(memory,[result],{}, {'inserter':103})
    assert credited[0]['credited']==3
    assert finite_material_progress(memory,[result],{}, {'inserter':10000})[0]['credited']==4
    assert finite_material_progress(memory,[result],{}, {'inserter':20000})==[]
    assert finite_material_progress(memory,[],{}, {'inserter':30000})==[]


def test_research_option_facts_follow_current_goal_and_unknown_capacity(monkeypatch):
    from training.laya_research import add_research_options
    observed,facts=pair(100)
    menu=add_research_options({'options':[]},{'targets':{'iron-plate':.5},'needs':[]},observed,facts,ResearchObjective())
    assert all(not o['features']['goal_need'] for o in menu['options'])
    # Existing working labs with unknown capacity cannot justify unlimited growth.
    assert not any(o['family']=='research_labs' and o['option_id']!='op.research_labs.reconcile' for o in menu['options'])
    _check_wave4a_blue_lab_repair(monkeypatch)


def _check_wave4a_blue_lab_repair(monkeypatch):
    from orchestrator import dedicated_science, research_operations, science_feedstocks
    from training.laya_research import SCIENCE_PACKS, dedicated_science_options

    red, green, blue, purple = SCIENCE_PACKS
    outlet = [-58.5, -23.5, "west"]
    upstream = [-50.5, -20.5, "east"]
    producer = "advanced-circuit"
    rows = {
        blue: {"sources": {producer: upstream}, "ports": {blue: outlet}, "packets": [{"ack": "blue"}]},
        producer: {"sources": {"plastic-bar": upstream}, "ports": {blue: upstream},
                   "packets": [{"ack": "circuit"}]},
    }
    monkeypatch.setattr(dedicated_science, "_load", lambda _: {"rows": rows})
    monkeypatch.setattr(dedicated_science, "_observe", lambda *_: {"reason": "verified", "crafts": 24})
    plastic = science_feedstocks._key("plastic-bar", producer)
    monkeypatch.setattr(science_feedstocks, "_load", lambda *_: {"sources": {plastic: {
        "manifest": {"item": "plastic-bar", "consumer": producer, "endpoint": upstream},
    }}})
    # An unavailable precursor makes the entire acknowledged outlet unusable.
    session = SimpleNamespace(client=None, bridge=SimpleNamespace(episode_id="wave4a", script_output=Path(".")))
    with pytest.raises(WorkStateSignal) as caught:
        research_operations._physical_pack_sources(session, {blue}, {})
    receipt = caught.value
    assert receipt.code == "research_lab_source_wait"
    assert receipt.details == {"item": blue, "expected_source": outlet, "source_failure": {
        "product": "coal", "consumer": "advanced-circuit/plastic-bar", "reason": "missing_source", "recorded_outlet": outlet,
    }}
    history = [{"operation": "scale_production", "params": {"item": pack}, "need_id": f"science-line:{pack}",
                "ok": True, "code": "producing", "details": {"machines": 1, "crafts": 24}}
               for pack in (red, green, blue)]
    history.append({"operation": "research_labs", "code": receipt.code, "details": receipt.details})
    history.append({"operation": "scale_production", "params": {"item": purple},
                    "need_id": f"science-line:{purple}", "ok": False, "code": "constructing"})
    result = dedicated_science_options({"options": [], "needs": []},
                                       {"targets": dict.fromkeys(SCIENCE_PACKS, 1)},
                                       {"enabled_recipes": dict.fromkeys(SCIENCE_PACKS, True)}, history, None,
                                       measurement_only=False, incremental_lab_feeds=True, sequential_packs=True)
    assert {o["product"] for o in result["options"]} == {blue, purple}


# --- C96d: research observation must stay fresh when the science report does not change ---
# Recorded shape: data/laya-experiments/laya-c96d-c0-science3-2x-20261112/.../C0-science-s84200/
# server/script-output/factorio_mod/science_reports/science_status_238724.json (0 labs, no research).
C96D_SCIENCE = {"schema_version": "1.0.0", "ok": True, "surface": "nauvis", "force": "player",
                "research": {"current": None, "progress": 0, "queue": [], "current_science_packs": {},
                             "current_research_unit_count": 0},
                "labs": {"total": 0, "working": 0, "status_counts": {}, "input_inventory": {}, "entries": []}}
NIGHT_VISION = {"name": "night-vision-equipment", "canonical_name": "night-vision-equipment",
                "requested_name": "night-vision-equipment", "researched": False, "enabled": True,
                "target_completed": False, "state": "available", "current_level": 1, "prototype_level": 1,
                "max_level": 1, "research_unit_count": 50,
                "science_packs": {"automation-science-pack": 1, "logistic-science-pack": 1}}


class _FakeMod:
    """Answers bridge commands the way the mod does: one tick-stamped file per command."""

    def __init__(self, root, tick):
        self.root, self.tick = root, tick

    def __call__(self, text):
        name, _, body = text.partition(" ")
        payload = json.loads(body) if body.startswith("{") else {}
        reports = self.root / "factorio_mod"
        if name == "/research_status":
            target = dict(NIGHT_VISION, requested_name=payload["technology"])
            report = {"ok": True, "tick": self.tick, "force": payload["force"], "research_progress": 0,
                      "research_queue": [], "science_packs": {}, "technology": target,
                      "request_id": payload["request_id"]}
            path = reports / "research_reports" / f"research_status_{payload['request_id']}.json"
        elif name == "/science_status":
            report, path = dict(C96D_SCIENCE, tick=self.tick), reports / "science_reports" / f"science_status_{self.tick}.json"
        elif name == "/research_options":
            option = {"technology": "night-vision-equipment", "canonical_name": "night-vision-equipment",
                      "state": "available", "current_level": 1, "max_level": 1,
                      "science_packs": NIGHT_VISION["science_packs"]}
            report = {"ok": True, "tick": self.tick, "force": "player", "research_queue": [], "options": [option]}
            path = reports / "research_reports" / f"research_options_{self.tick}.json"
        elif name == "/research_bundle":
            return 'Unknown command "research_bundle"'
        elif name == "/sc":
            return json.dumps({"tick": self.tick, "force": "player", "canonical": "night-vision-equipment",
                               "unit_energy": 900, "lab_speed": 1, "speed_bonus": 2.5})
        else:
            raise AssertionError(text)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report))
        return ""


def test_unchanged_science_report_keeps_research_observation_fresh(tmp_path, monkeypatch):
    """C96d: 0 labs and no research make every science report identical except its tick. The bridge
    used to delete the new report and return the decision-1 file, so every later observation was
    'stale or from future' (1,738 of 1,745 decisions). The caller must get its own report."""
    from orchestrator.game_bridge import GameBridge
    from orchestrator.research_operations import collect_research_reports
    monkeypatch.setattr("orchestrator.game_bridge.RconClient", lambda *_a, **_kw: object())
    bridge = GameBridge(script_output=tmp_path, poll_interval=0.01)
    mod = _FakeMod(tmp_path, 238724)
    monkeypatch.setattr(bridge, "command", mod)
    target = "night-vision-equipment"
    for tick in (238724, 239470, 240216):  # recorded first report tick, then the median 746-tick decision spacing
        mod.tick = tick
        reports = collect_research_reports(bridge, surface="nauvis", force="player", requested=target)
        observed = research_observation(reports, tick=tick + 5, surface="nauvis", force="player", requested=target)
        assert observed["available"] is True, observed.get("reason")
        assert observed["report_ticks"] == {"research": tick, "science": tick}
    # The disk saving is kept: identical science reports collapse to one file, the newest.
    assert [p.name for p in (tmp_path / "factorio_mod/science_reports").glob("*.json")] == ["science_status_240216.json"]


def test_valid_unresearched_target_with_labs_offers_select_and_labs(tmp_path, monkeypatch):
    """Fake reports for a valid, unresearched target and one idle lab: the runner's own menu
    contains research_select (from the live options report) and research_labs."""
    from orchestrator.game_bridge import GameBridge
    from orchestrator.research_operations import collect_research_reports
    from training.laya_research import add_research_options
    monkeypatch.setattr("orchestrator.game_bridge.RconClient", lambda *_a, **_kw: object())
    bridge = GameBridge(script_output=tmp_path, poll_interval=0.01)
    monkeypatch.setattr(bridge, "command", _FakeMod(tmp_path, 5000))
    labs = {"total": 1, "working": 0, "status_counts": {"no_research_in_progress": 1}, "input_inventory": {},
            "entries": [{"unit_number": 7, "position": {"x": 0.5, "y": 0.5}, "status": "no_research_in_progress",
                         "input_inventory": {}}]}
    monkeypatch.setitem(C96D_SCIENCE, "labs", labs)
    target = "night-vision-equipment"
    reports = collect_research_reports(bridge, surface="nauvis", force="player", requested=target)
    observed = research_observation(reports, tick=5003, surface="nauvis", force="player", requested=target)
    assert observed["available"] is True and observed["selection_candidates"]
    facts = {"tick": 5003, "surface": "nauvis", "force": "player", "mods": {"base": "2.1.24"}}
    objective = ResearchObjective(target, progressive=False)
    menu = add_research_options({"options": []}, {"targets": objective.targets(observed), "needs": []},
                                observed, facts, objective)
    ids = {o["option_id"] for o in menu["options"]}
    assert "op.research_select.night-vision-equipment" in ids
    assert any(i.startswith("op.research_labs.") and i != "op.research_labs.reconcile" for i in ids)
    assert {o["family"] for o in menu["options"]} >= {"research_select", "research_labs"}


def test_two_pack_frontier_overlaps_only_verified_final_row_waits():
    from training.laya_research import SCIENCE_PACKS, dedicated_science_options
    red, green, blue, purple = SCIENCE_PACKS

    def event(item, code, blocked=None):
        return {'operation': 'scale_production', 'need_id': f'science-line:{item}', 'params': {'item': item},
                'code': code, 'ok': code == 'producing', 'details': {'item': blocked or item}}

    def products(history, enabled=True, measure=False):
        menu = dedicated_science_options({'options': [], 'needs': []}, {'targets': dict.fromkeys(SCIENCE_PACKS, 1)},
                                         {'enabled_recipes': dict.fromkeys(SCIENCE_PACKS, True)}, history, None,
                                         measurement_only=measure, incremental_lab_feeds=True,
                                         sequential_packs=True, workfront=enabled)
        assert {o['option_id'] for o in menu['options']} == {i for n in menu['needs'] for i in n['options']}
        return [o['product'] for o in menu['options']]

    done = event(red, 'producing')
    waiting = event(green, 'dedicated_science_first_craft')
    building = event(blue, 'dedicated_science_construction')
    assert products([done, waiting], enabled=False) == [green]
    assert products([done, waiting]) == [green, blue]
    assert products([done, waiting, building]) == [green, blue]
    assert products([done, waiting, building, event(green, 'producing')]) == [blue, purple]
    assert products([done, event(green, 'dedicated_science_first_craft', 'inserter')]) == [green]
    assert products([done, event(green, 'material_shortage')]) == [green]
    assert not products([done, waiting], measure=True)


def test_only_new_supply_to_an_owned_verified_frontier_credits_stall_once():
    from training.laya_research import first_lab_arrivals

    objective = ResearchObjective()
    objective.observe(*pair(100, made=3, inventory=0))
    seen = {}
    observation, facts = pair(200, made=4, inventory=1)
    frontier = {'tick': 205, 'unit': 17679, 'inventory': {PACK: 1}}
    owned = {'grid': {'columns': 5}, 'state': 'repair', 'reason': 'missing_lane', 'packs': [PACK],
             'transport': {'arrived_at_frontier': [PACK], 'frontier': frontier}}
    observation['owned_labs'] = owned
    assert not first_lab_arrivals(observation, objective, seen)  # wrong objective sample
    objective.observe(observation, facts)
    for change in ({'state': 'pending'}, {'reason': 'equipment_or_power'}, {'packs': []}, {'grid': None},
                   {'transport': {'frontier': frontier}}, {'transport': {**owned['transport'], 'frontier': {
                       **frontier, 'tick': 199}}}):
        assert not first_lab_arrivals({**observation, 'owned_labs': {**owned, **change}}, objective, seen)
    for invalid in ({'unit': 0}, {'unit': True}, {'inventory': [PACK]}):
        transport = {**owned['transport'], 'frontier': {**frontier, **invalid}}
        assert not first_lab_arrivals({**observation, 'owned_labs': {**owned, 'transport': transport}}, objective, seen)
    for invalid in (0, -1, True, None):
        frontier['inventory'][PACK] = invalid
        assert not first_lab_arrivals(observation, objective, seen)
    frontier['inventory'][PACK] = 1
    for initial in (pair(100, made=4, inventory=0), pair(100, made=3, inventory=1)):
        inherited = ResearchObjective()
        inherited.observe(*initial)
        inherited.observe(observation, facts)
        assert not first_lab_arrivals(observation, inherited, seen)
    assert not seen
    assert first_lab_arrivals(observation, objective, seen) == {PACK: {'tick': 205, 'unit': 17679}}
    restored = ResearchObjective(state=objective.snapshot())
    observation, facts = pair(300, made=10, inventory=4)
    frontier.update(tick=305, unit=17680)
    observation['owned_labs'] = {**owned, 'state': 'ready'}
    restored.observe(observation, facts)
    assert not first_lab_arrivals(observation, restored, json.loads(json.dumps(seen)))
    assert not restored.state['earned'] and restored.state['research_units'] == 0


@pytest.mark.integration
def test_stall_recheck_counts_first_owned_delivery_but_not_ongoing_output(tmp_path, monkeypatch):
    from training.laya_clean_runner import Settings
    from training.laya_guided_policy import GuidedPolicy
    from training.laya_ops_runner import run

    class WaitPolicy(GuidedPolicy):
        def choose(self, state, menu):
            waits = [option for option in menu['options'] if option['option_id'] == 'wait.300']
            return super().choose(state, {**menu, 'options': waits})

    for enabled, arrival, stop in ((False, 2, 2), (True, 2, 3), (True, 1, 2)):
        run_id = f"{enabled}-{arrival}"
        world = SimpleNamespace(root=None, tick=100, advances=0)

        def advance(_ticks):
            world.advances += 1
            world.tick += 24000

        def query():
            _, facts = pair(world.tick, made=world.advances)
            return {**facts, 'machines': [], 'ports': [], 'resources': [], 'recipes': {}}

        def read_reports(*args, **kwargs):
            raw = reports(world.tick)
            raw['science']['labs']['input_inventory'][PACK] = max(0, world.advances - arrival + 1)
            return raw

        def owned(_packs):
            if world.advances < arrival:
                return {'state': 'unowned'}
            return {'state': 'repair', 'reason': 'missing_lane', 'grid': {'columns': 5}, 'packs': [PACK],
                    'committed': 1, 'target_count': 1, 'transport': {'arrived_at_frontier': [PACK],
                    'frontier': {'tick': world.tick, 'unit': 100, 'inventory': {PACK: world.advances - arrival + 1}}}}

        monkeypatch.setattr('orchestrator.research_operations.collect_research_reports', read_reports)
        world.query, world.advance = query, advance
        session = SimpleNamespace(bridge=object(), close=lambda: None, owned_lab_observation=owned)
        summary = run(world, WaitPolicy(7), journal=tmp_path / run_id / 'clean-decisions.jsonl',
                      decisions=4, measure_ticks=600, seed=7, run_id=run_id, session=session,
                      settings=Settings(research_target='mining-productivity-4', ops_dedicated_science_lines=True,
                                        ops_incremental_lab_feeds=True, ops_first_lab_arrival=enabled),
                      objective_mode='research_completion')
        assert summary['stop'] == 'stalled' and world.advances == stop
        diagnosis = summary['progress_guard']['diagnosis']
        assert diagnosis['science_flow'] == 'production_without_consumption'
        assert diagnosis['ticks_since_reset'] == 24000
        assert diagnosis['unsuccessful_choices'] == []
        assert summary['research_acceptance']['research_units'] == 0 and not summary['research_acceptance']['earned']
        if enabled:
            assert summary['progress_guard']['lab_arrivals'] == {PACK: {'tick': 100 + 24000 * arrival, 'unit': 100}}
            assert summary['progress_guard']['last_reset']['reasons'] == ['first_lab_arrival']
