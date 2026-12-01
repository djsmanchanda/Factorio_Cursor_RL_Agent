# Path: tests/test_laya_ops_decision_facts.py | Purpose: Verify mall capacity, starter blocker and no-progress facts reach Laya's ops decision.

import json
from types import SimpleNamespace

from orchestrator.bootstrap_district import BootstrapDistrictLedger, REQUIRED_RESERVATION_ROLES
from orchestrator.operation_session import DeterministicSession
from training.laya_guided_policy import GuidedPolicy
from training.laya_ops_runner import brief, compile_options, mall_capacity, no_progress, run, with_economics

# Shapes from laya-c5d-20261018 next-s77506 decision 5: one anchor gear cell, borrow refused.
GEAR_ANCHOR = {"recipe": "iron-gear-wheel", "anchor": True, "loaned": False, "standing": True}
DEFERRED = {"ok": False, "operation": "produce", "params": {"item": "electronic-circuit", "stock_target": 1},
            "code": "rationed_mall_borrow_deferred", "need_id": "stock:electronic-circuit",
            "details": {"active_loans": [], "item": "electronic-circuit", "target": 1,
                        "slot_claim": {"required": {"copper-cable": 3}, "available": {"copper-cable": 0}}}}
ECONOMICS = {"slots": {"capacity": 8, "occupied": 1, "free": 7, "unlimited": False}, "cells": [GEAR_ANCHOR],
             "loans": [], "projects": {}}


def drill(n):
    return {**DEFERRED, "params": {"item": "electric-mining-drill", "stock_target": 12},
            "need_id": "stock:electric-mining-drill",
            "details": {**DEFERRED["details"], "item": "electric-mining-drill", "target": 12}}


def test_capacity_names_lendable_cells_cover_and_borrow_refusal():
    capacity = mall_capacity(ECONOMICS, [DEFERRED])
    assert capacity["slots_free"] == 7 and capacity["lendable"] == 0 and capacity["anchors"] == 1
    assert capacity["covered_recipes"] == ["iron-gear-wheel"]
    assert capacity["borrow_blocked"] == ("no borrowable assembler for electronic-circuit (0 active loan(s));"
                                          " a new slot is short of copper-cable 3")
    text = brief([DEFERRED], None, None, {}, 0, economics={**ECONOMICS, "capacity": capacity})
    assert "CAPACITY: cells=1 anchors=1 loaned=0 lendable=0 covers iron-gear-wheel | last borrow refused" in text
    unknown = mall_capacity({"slots": {}, "cells": None, "loans": None}, [])
    assert unknown["lendable"] is None and unknown["borrow_blocked"] is None and unknown["active_loans"] is None


def test_produce_and_plate_options_carry_borrow_and_starter_facts():
    menu = {"needs": [], "options": [
        {"option_id": "op.produce.electronic-circuit", "family": "produce", "product": "electronic-circuit",
         "need_id": "stock:electronic-circuit", "params": {"item": "electronic-circuit"}, "features": {}},
        {"option_id": "op.foundation.copper-plate", "family": "foundation", "product": "copper-plate",
         "need_id": "item:copper-plate", "params": {"recipe": "copper-plate"}, "features": {}}]}
    starters = {"iron": {"blocker": "ready"}, "copper": {"blocker": "not_producing", "output_count": 0}}
    economics = {**ECONOMICS, "capacity": mall_capacity(ECONOMICS, [DEFERRED]), "starters": starters}
    produce, foundation = with_economics(menu, [DEFERRED], economics)["options"]
    assert produce["features"]["borrow_blocked"] is True and produce["features"]["lendable_cells"] == 0
    assert foundation["features"]["starter_blocker"] == "not_producing"
    assert "STARTERS [mission.ops-starters-before-foundations]: iron ready out=? | copper not_producing out=0" in brief(
        [], None, None, {}, 0, rules={"mission.ops-starters-before-foundations"}, economics=economics)


def _replacement_survey(tmp_path, plate, ore):
    # Same six owned furnace sites as the retained 97102 and 204102 stone decisions.
    session = object.__new__(DeterministicSession)
    session.script_output, session.episode_id = tmp_path / "script-output", "refinery-test"
    ledger = BootstrapDistrictLedger(session.script_output, episode_id=session.episode_id,
                                     surface="nauvis", force="player", bootstrap_profile="reduced-v1")
    pioneer = {"action_type": "place_ghost", "entity": "electric-furnace", "position": {"x": 0.5, "y": 0.5}}
    ledger.record_pioneer(plate, ore, [pioneer])
    sites = [{"x": x, "y": y} for x in (81.5, 87.5) for y in (-90.5, -87.5, -84.5)]
    ledger.provision(plate, reservations={role: frozenset({(0, 0)}) for role in REQUIRED_RESERVATION_ROLES},
                     replacement_origin=(78.0, -95.0), replacement_provider=(93.5, -80.5),
                     replacement_furnaces=6, replacement_actions=[dict(pioneer, position=p) for p in sites])
    district = ledger.mark_replacement_submitted(plate)
    machines = [{"name": "electric-furnace", "position": p, "unit_number": i, "recipe": plate,
                 "status": "full_output"} for i, p in enumerate(sites, 1)]
    return session, district, machines


def test_extension_reports_its_furnace_output_sample_without_changing_choices(tmp_path):
    plate = "stone-brick"
    session, district, furnaces = _replacement_survey(tmp_path, plate, "stone")
    # A detached furnace with the same recipe must not count toward this outlet.
    other = dict(furnaces[0], position={"x": 100.5, "y": -90.5}, unit_number=7)
    facts = {"tick": 545628, "surface": "nauvis", "force": "player", "machines": [*furnaces, other]}
    results = [{"ok": True, "operation": "foundation", "params": {"recipe": plate}}]
    projects = {f"prepare_{plate}_refinery_growth": {"active": True, "state": "ready"}}
    # A ready bill still exposes the extension across a phase with no demand for its plate.
    board = {"needs": [{"item": "copper-plate", "condition": "short"}]}

    def menu_at(current_facts, tick=545628):
        menu = compile_options(board, results, tick, construction_projects=projects,
                               refinery_outputs=session.refinery_output_observations(current_facts))
        option = next(o for o in menu["options"] if o["option_id"] == "op.extend.stone-brick")
        assert option["features"]["reserved_growth_ready"] is True
        return menu, option

    full_menu, full = menu_at(facts)
    assert full["features"]["refinery_full_output_furnaces"] == 6
    assert full["refinery_output"] == {
        "source": "saved_world_machine_survey", "source_tick": 545628, "source_age_ticks": 0,
        "scope": {"episode_id": district.episode_id, "surface": "nauvis", "force": "player",
                  "district_id": district.district_id, "district_revision": district.revision,
                  "origin": [78.0, -95.0], "provider_position": [93.5, -80.5]},
        "expected_furnaces": 6, "known_statuses": 6, "status_counts": {"full_output": 6},
        "full_output_furnaces": 6,
    }
    healthy_menu, healthy = menu_at(dict(facts, machines=[dict(m, status="working") for m in furnaces] + [other]))
    assert healthy["features"]["refinery_full_output_furnaces"] == 0
    assert healthy["refinery_output"]["status_counts"] == {"working": 6}
    partial_menu, partial = menu_at(dict(facts, machines=[dict(furnaces[0], recipe="iron-plate"), *furnaces[1:]]))
    assert partial["features"]["refinery_full_output_furnaces"] is None
    assert partial["refinery_output"]["known_statuses"] == 5
    _, stale = menu_at(facts, tick=548065)
    assert stale["refinery_output"]["source_age_ticks"] == 2437
    assert stale["features"]["refinery_full_output_furnaces"] is None
    _, foreign = menu_at(dict(facts, force="other"))
    assert foreign["refinery_output"] is None
    assert foreign["features"]["refinery_full_output_furnaces"] is None

    state = {"observation_digest": {"factory_status": board}, "guidelines": []}
    policy = GuidedPolicy(19)
    def weights(menu):
        return [(row["option_id"], row["probability"]) for row in policy.distribution(state, menu)]
    assert weights(full_menu) == weights(healthy_menu) == weights(partial_menu)


def test_runner_records_current_refinery_status_for_extension(tmp_path):
    session, district, furnaces = _replacement_survey(tmp_path, "iron-plate", "iron-ore")

    class World:
        root, tick = None, 1000

        def query(self):
            return {"tick": self.tick, "surface": "nauvis", "force": "player", "production": {},
                    "consumption": {}, "machines": furnaces, "networks": {}, "recipes": {}}

        def advance(self, ticks):
            self.tick += ticks

    def execute(operation, **params):
        return {"ok": True, "operation": operation, "params": params}

    adapter = SimpleNamespace(run=execute, close=lambda: None,
                              refinery_output_observations=session.refinery_output_observations)
    sequence = iter(("op.starter.iron-plate", "op.starter.copper-plate", "op.foundation.iron-plate", "op.extend.iron-plate"))

    class Policy(GuidedPolicy):
        def choose(self, state, menu):
            next_id = next(sequence)
            option = next(o for o in menu["options"] if o["option_id"] == next_id)
            return {"option_id": option["option_id"], "need_id": option["need_id"], "probability": 1.0,
                    "rules": [], "distribution": self.distribution(state, menu)}

    run(World(), Policy(1), session=adapter, decisions=4, measure_ticks=600, seed=1, run_id="refinery",
        journal=tmp_path / "journal.jsonl", emit=lambda s: None)
    row = json.loads((tmp_path / "decision-states.jsonl").read_text().splitlines()[3])
    option = next(o for o in row["options"] if o["option_id"] == row["choice"]["option_id"])
    assert option["refinery_output"]["source_tick"] == row["tick"]
    assert option["refinery_output"]["scope"]["district_id"] == district.district_id
    features = next(o["features"] for o in row["distribution"] if o["option_id"] == option["option_id"])
    assert features["refinery_full_output_furnaces"] == 6


def test_runner_links_a_retiring_provider_to_an_existing_paid_furnace_option(tmp_path):
    plate = "stone-brick"
    session, district, _ = _replacement_survey(tmp_path, plate, "stone")
    ledger = BootstrapDistrictLedger(session.script_output, episode_id=session.episode_id,
                                     surface="nauvis", force="player", bootstrap_profile="reduced-v1")
    ledger.mark_validating(plate, 1)
    ledger.mark_retiring(plate, starter_geometry={"drill_position": [54.5, -64.5],
                                                 "output_direction": "north", "pole_side": 1})

    class World:
        root, tick = None, 374586

        def query(self):
            return {"tick": self.tick, "surface": "nauvis", "force": "player", "production": {},
                    "consumption": {}, "machines": [],
                    "networks": {"12": {"items": {plate: 87, "steel-plate": 10, "advanced-circuit": 5}}},
                    "recipes": {"electric-furnace": {"ingredients": [
                        {"name": plate, "amount": 10}, {"name": "steel-plate", "amount": 10},
                        {"name": "advanced-circuit", "amount": 5}]}}}

        def advance(self, ticks):
            self.tick += ticks

    world = World()
    sample_tick = world.tick
    queried = []

    def command(text):
        queried.append(text)
        provider = {"observed": "passive-provider-chest", "ordered": False, "network_id": "12",
                    "stock": {plate: 87}, "logistic_robots": 50, "targeted_pickups": []}
        return json.dumps({"tick": sample_tick, "targets": {plate: [
            {"observed": "NONE"} for _ in range(4)] + [provider]}})

    session.client = SimpleNamespace(command=command)
    assert session.starter_retirement_observations(dict(world.query(), force="foreign")) == {}
    assert queried == []
    assert session.starter_retirement_observations(dict(world.query(), tick=sample_tick + 1)) == {}
    executions = []

    def execute(operation, **params):
        executions.append((operation, params))
        return {"ok": False, "operation": operation, "params": params, "code": "temporary_mall_batch"}

    adapter = SimpleNamespace(run=execute, close=lambda: None,
                              starter_retirement_observations=session.starter_retirement_observations)
    carried = [
        {"ok": True, "operation": "starter", "params": {"recipe": item}}
        for item in ("iron-plate", "copper-plate", plate)
    ] + [
        # The persisted retirement survives the missing foundation receipt.
        {"ok": True, "operation": "mall_slot", "params": {"item": "iron-gear-wheel"}, "code": "producing"},
        {"ok": False, "operation": "extend", "params": {"recipe": plate}, "code": "material_shortage",
         "details": {"required": {"electric-furnace": 1}, "available": {}}},
    ]

    class Policy(GuidedPolicy):
        def choose(self, state, menu):
            consumer = next(o for o in menu["options"] if o["option_id"] == "op.produce.electric-furnace")
            return {"option_id": consumer["option_id"], "need_id": consumer["need_id"], "probability": 1.0,
                    "rules": [], "distribution": self.distribution(state, menu)}

    run(world, Policy(1), session=adapter, carried=carried, decisions=1, measure_ticks=600, seed=1,
        run_id="starter-provider", journal=tmp_path / "journal.jsonl")
    row = json.loads((tmp_path / "decision-states.jsonl").read_text().splitlines()[0])
    fact = row["state"]["observation_digest"]["starter_retirement"][plate]
    assert fact["scope"]["district_id"] == district.district_id
    assert fact["source_tick"] == sample_tick
    assert fact["provider"]["stock"] == {plate: 87}
    options = {o["option_id"]: o for o in row["options"]}
    assert options[f"op.retire_starter.{plate}"]["features"]["starter_retirement_phase"] == "provider_stocked"
    assert f"op.foundation.{plate}" not in options
    assert options["op.produce.electric-furnace"]["features"]["retiring_starter_recipe_inputs"] == [plate]
    assert executions == [("produce", {"item": "electric-furnace", "stock_target": 1})]
    assert row["outcome"]["ok"] is False
    assert ledger.load(plate).lifecycle_state == "retiring"


def test_no_progress_counts_unchanged_blocked_outcomes_per_option_and_need():
    # next-s77510 decisions 291-293: circuit refused, then the drill refused twice with the same outcome.
    results = [DEFERRED, drill(1), {"ok": True, "operation": "wait", "params": {"ticks": 300}}, drill(2)]
    assert no_progress([r for r in results if r["operation"] == "produce"]) == 3
    assert no_progress([drill(1), {**drill(2), "code": "material_shortage"}]) == 1
    assert no_progress([drill(1), {"ok": True, "operation": "produce", "code": "producing"}]) == 0
    board = {"needs": [{"item": "electric-mining-drill", "condition": "short", "goal_required_per_s": 0}]}
    options = compile_options(board, results, 0)["options"]
    waits = [o for o in options if o["family"] == "wait"]
    assert waits and all("no_progress" not in o["features"] for o in waits)
    assert "BLOCKED [mission.ops-history-no-repeat]: produce electric-mining-drill rationed_mall_borrow_deferred x2" in brief(
        results, None, None, {}, 0, rules={"mission.ops-history-no-repeat"})


def test_runner_exposes_capacity_and_starters_to_policy(tmp_path):
    class World:
        root, tick = None, 0

        def query(self):
            return {"tick": self.tick, "production": {}, "consumption": {}, "machines": [],
                    "networks": {"n": {"items": {}}}, "recipes": {}}

        def advance(self, ticks):
            self.tick += ticks

    class Session:
        starter_facts = {"stone": {"blocker": "absent", "tick": 0}}

        def economics(self):
            return dict(ECONOMICS)

        def run(self, operation, **params):
            return {**DEFERRED, "operation": operation, "params": params}

        def close(self):
            pass

    seen = []

    class Policy(GuidedPolicy):
        def choose(self, state, menu):
            seen.append((state, menu))
            option = next((o for o in menu["options"] if o["family"] != "wait"), menu["options"][0])
            return {"option_id": option["option_id"], "need_id": option["need_id"], "probability": 1.0,
                    "rules": [], "distribution": {}}

    run(World(), Policy(1), session=Session(), decisions=3, measure_ticks=600, seed=1, run_id="facts",
        journal=tmp_path / "journal.jsonl", emit=lambda s: None)
    state, _ = seen[0]
    digest = state["observation_digest"]["mall_economics"]
    assert digest["capacity"]["lendable"] == 0 and digest["starters"]["stone"]["blocker"] == "absent"
    assert "stone absent out=?" in state["brief"]
    row = json.loads((tmp_path / "decision-states.jsonl").read_text().splitlines()[0])
    assert row["state"]["observation_digest"]["mall_economics"]["capacity"]["covered_recipes"] == ["iron-gear-wheel"]
    # The same blocked option, chosen twice, reports its streak per option and per need on the third menu.
    first = next(o for o in seen[0][1]["options"] if o["family"] != "wait")
    again = next(o for o in seen[2][1]["options"] if o["option_id"] == first["option_id"])
    assert again["features"]["no_progress"] == 2 and again["features"]["need_no_progress"] == 2


def test_acceptance_records_per_starter_facts(monkeypatch):
    import orchestrator.checkpoint_observer as observer
    from orchestrator.checkpoint_milestones import FactorySnapshot
    from training.laya_ops import DeterministicSession

    snapshot = FactorySnapshot.from_mapping({"tick": 9, "base_valid": True, "starters": {
        "iron": {"present": True, "healthy": True, "producing": True, "output_count": 7},
        "copper": {"present": True, "healthy": False, "producing": False}}})

    class Adapter:
        def __init__(self, *args, **kwargs):
            pass

        def observe(self):
            return SimpleNamespace(snapshot=snapshot)

    monkeypatch.setattr(observer, "LiveCheckpointObservationAdapter", Adapter)
    session = object.__new__(DeterministicSession)
    session.client = session.bridge = session.reference_point = None
    session.acceptance()
    assert session.starter_facts["iron"] == {"present": True, "healthy": True, "producing": True,
                                             "output_count": 7, "blocker": "ready", "tick": 9}
    assert session.starter_facts["copper"]["blocker"] == "unhealthy"
    assert session.starter_facts["stone"] == {"blocker": "unobserved", "tick": 9}


def test_need_no_progress_variant_loads_with_verified_quotes():
    from training.laya_guided_policy import matches
    from training.laya_variants import load_variant

    variant = load_variant("docs/rl/laya_variants/ops-need-no-progress.json")
    prefer = variant["catalog_patch"]["mission.ops-history-no-repeat"]["prefer"]
    assert [p["weight"] for p in prefer if matches(p["when"], {"need_no_progress": 3})] == [0.2]
    assert not any(matches(p["when"], {"need_no_progress": 1}) for p in prefer)


def test_final_acceptance_is_fresh_while_reached_stays_latched(monkeypatch):
    # Review 2026-10-20: CheckpointEvaluator returns "passed" forever once reached, so a latched final
    # could not show a regression. Fresh statuses use the stateless predicates on the same sample.
    import orchestrator.checkpoint_observer as observer
    from orchestrator import checkpoint_milestones as cm
    from orchestrator.checkpoint_evidence import new_evidence_state
    from training.laya_ops import DeterministicSession

    outcomes = iter([cm.PredicateStatus.PASSED, cm.PredicateStatus.FAILED, cm.PredicateStatus.UNKNOWN])

    class Definition:
        checkpoint_id, predicate_version = "C9", "test-v1"

        def evaluate(self, current, prior, samples):
            return cm._result(self.checkpoint_id, self.predicate_version, next(outcomes), {})

    class Adapter:
        def __init__(self, *args, **kwargs):
            pass

        def observe(self):
            return SimpleNamespace(snapshot=cm.FactorySnapshot.from_mapping({"tick": 9, "base_valid": True}))

    monkeypatch.setattr(observer, "LiveCheckpointObservationAdapter", Adapter)
    session = object.__new__(DeterministicSession)
    session.client = session.bridge = session.reference_point = None
    session._evaluator, session._baseline, session._history = cm.CheckpointEvaluator((Definition(),)), None, []
    session._evidence_state = new_evidence_state()
    seen = [(session.acceptance()["C9"], session.acceptance_fresh["C9"]) for _ in range(3)]
    assert seen == [("passed", "passed"), ("passed", "failed"), ("passed", "unknown")]


def test_prereq_balance_facts_and_sharp_eval_variants_break_science_tie(tmp_path):
    import json
    from pathlib import Path
    import pytest
    from training.laya_guided_policy import GuidedPolicy, load_preferences, option_features
    from training.laya_offline_policy import (
        FEATURE_DIMS, LEGACY_ENCODER_VERSION, MODEL_FORMAT_VERSION, LearnedOptionPolicy, extract_menu_features,
    )
    from training.laya_variants import apply, load_variant

    state = {
        "guidelines": [
            {"rule_id": "mission.phase-goals-first"},
            {"rule_id": "mission.serve-bottleneck"},
            {"rule_id": "mission.ops-shortage"},
        ],
        "observation_digest": {
            "factory_status": {
                "needs": [
                    {"item": "chemical-science-pack", "goal": 0.25, "measured": 0.0},
                    {"item": "production-science-pack", "goal": 0.25, "measured": 0.0},
                ],
                "bottleneck": [],
            },
            "research": {"objective": {"previous": {"produced": {
                "automation-science-pack": 10, "logistic-science-pack": 10,
                "chemical-science-pack": 5, "production-science-pack": 0,
            }}}},
        },
    }
    menu = {
        "needs": [],
        "options": [
            {"option_id": "op.produce.chemical-science-pack", "family": "produce",
             "product": "chemical-science-pack", "need_id": "stock:chemical-science-pack"},
            {"option_id": "op.produce.production-science-pack", "family": "produce",
             "product": "production-science-pack", "need_id": "stock:production-science-pack"},
            {"option_id": "op.produce.sulfur", "family": "produce",
             "product": "sulfur", "need_id": "stock:sulfur"},
            {"option_id": "op.produce.electric-furnace", "family": "produce",
             "product": "electric-furnace", "need_id": "stock:electric-furnace"},
            {"option_id": "op.produce.rail", "family": "produce",
             "product": "rail", "need_id": "stock:rail"},
        ],
    }
    feats = option_features(state, menu)
    assert feats["op.produce.sulfur"]["unmet_prerequisite_of_goal"] is True
    assert feats["op.produce.sulfur"]["missing_science_pack"] is False  # blue already produced (>0)
    assert feats["op.produce.electric-furnace"]["unmet_prerequisite_of_goal"] is True
    assert feats["op.produce.electric-furnace"]["missing_science_pack"] is True  # purple still 0
    assert feats["op.produce.chemical-science-pack"]["goal_has_unmet_prereq"] is True
    assert feats["op.produce.production-science-pack"]["goal_has_unmet_prereq"] is True

    for path in (
        "docs/rl/laya_variants/ops-postac-prereq-balance.json",
        "docs/rl/laya_variants/ops-postac-sharp-eval.json",
        "docs/rl/laya_variants/ops-postac-prereq-sharp.json",
    ):
        settings, policy_opts, _ = apply(load_variant(path))
        policy = GuidedPolicy(0, preferences=load_preferences(Path(settings.catalog)), **policy_opts)
        dist = {r["option_id"]: r["probability"] for r in policy.distribution(state, menu)}
        assert abs(sum(dist.values()) - 1.0) < 1e-9
        if "prereq-sharp" in path:
            # Missing purple prerequisites dominate blocked top-level packs cleanly.
            assert dist["op.produce.electric-furnace"] > dist["op.produce.sulfur"] > dist["op.produce.chemical-science-pack"]
            assert dist["op.produce.electric-furnace"] > 5 * dist["op.produce.production-science-pack"]

    matrix, rows = extract_menu_features(state, menu, encoder_version=LEGACY_ENCODER_VERSION)
    feature_dim = FEATURE_DIMS[LEGACY_ENCODER_VERSION]
    assert matrix.shape == (5, feature_dim) and len(rows) == 5
    assert matrix[0, -8:].tolist() == pytest.approx([1, 1, 1, 0, 0.3583519, 0, 0, 1])
    hid = 4
    model_file = tmp_path / "tiny_awr.json"
    model_file.write_text(json.dumps({
        "format_version": MODEL_FORMAT_VERSION,
        "model_id": "test-tiny-awr",
        "model_hash": "sha256:" + "a" * 64,
        "feature_dim": feature_dim,
        "feature_mean": [0.0] * feature_dim,
        "feature_std": [1.0] * feature_dim,
        "weights": {
            "fc1.weight": [[0.0] * feature_dim for _ in range(hid)], "fc1.bias": [0.0] * hid,
            "ln1.weight": [1.0] * hid, "ln1.bias": [0.0] * hid,
            "fc2.weight": [[0.0] * hid for _ in range(hid)], "fc2.bias": [0.0] * hid,
            "ln2.weight": [1.0] * hid, "ln2.bias": [0.0] * hid,
            "head.weight": [[0.0] * hid], "head.bias": [0.0],
        },
    }))
    learned = LearnedOptionPolicy(model_file, seed=7, epsilon=0.05, beta=1.5)
    assert learned.encoder_version == LEGACY_ENCODER_VERSION
    pick = learned.choose(state, menu)
    assert pick["option_id"] == "op.produce.production-science-pack"
    assert abs(sum(r["probability"] for r in pick["distribution"]) - 1.0) < 1e-6


def test_next_science_prerequisites_use_only_the_observed_bill_and_its_owner():
    from training.laya_guided_policy import option_features

    purple = "production-science-pack"
    projects = {
        "purple": {"active": True, "target_item": purple, "state": "supply_wait",
                   "required": {"electric-furnace": 1, "rail": 30},
                   "reserved": {"electric-furnace": 1}, "missing": {"rail": 30}},
        "another-build": {"active": True, "target_item": "assembling-machine-1", "state": "ready",
                          "required": {"rail": 40}, "reserved": {"rail": 40}, "missing": {}},
    }
    stock = {"scope": "logistic_networks", "network": {"electric-furnace": 17, "rail": 40, "advanced-circuit": 12},
             "reserved": {"electric-furnace": 1, "rail": 40}}
    state = {"observation_digest": {
        "factory_status": {"needs": [{"item": purple, "goal": .25}]},
        "mall_economics": {"projects": projects, "stock": stock},
    }}
    menu = {"needs": [], "options": [
        {"option_id": item, "family": "produce", "product": item, "need_id": f"stock:{item}"}
        for item in (purple, "electric-furnace", "rail", "advanced-circuit")
    ]}
    flag = "unmet_prerequisite_of_goal"
    assert option_features(state, menu)["electric-furnace"][flag] is True
    corrected = option_features(state, menu, encoder_version="science-v3")
    assert corrected["electric-furnace"][flag] is False
    assert corrected["rail"][flag] is True
    assert corrected["advanced-circuit"][flag] is None
    assert corrected[purple]["goal_has_unmet_prereq"] is True
    # Unclaimed stock can be sufficient in aggregate without funding this owner.
    stock["network"]["rail"] += 30
    assert option_features(state, menu, encoder_version="science-v3")["rail"][flag] is None
    # Multiple outstanding owners require an option to identify whose bill applies.
    projects["other-purple"] = dict(projects["purple"])
    assert option_features(state, menu, encoder_version="science-v3")["electric-furnace"][flag] is None
    menu["options"][0]["operation_preview"] = {"reservation_owner": "purple"}
    assert option_features(state, menu, encoder_version="science-v3")["electric-furnace"][flag] is False


def test_science_prerequisites_discover_copper_and_stone_from_owner_bills():
    from training.laya_guided_policy import option_features

    red, purple = "automation-science-pack", "production-science-pack"
    projects = {
        owner: {"target_item": owner, "active": True, "state": "supply_wait",
                "required": items, "reserved": {}, "missing": items}
        for owner, items in [(red, {"copper-plate": 5}), (purple, {"rail": 30}), ("rail", {"stone": 10})]
    }
    stock = {"scope": "logistic_networks", "network": {"copper-plate": 2, "stone": 4}, "reserved": {}}
    state = {"observation_digest": {
        "factory_status": {"needs": [{"item": item, "goal": 0.25} for item in (red, purple)]},
        "mall_economics": {"projects": projects, "stock": stock},
    }}
    menu = {"needs": [], "options": [
        {"option_id": item, "family": family, "product": item, "need_id": f"stock:{item}"}
        for item, family in [(red, "produce"), (purple, "produce"), ("rail", "produce"),
                             ("stone", "produce"), ("copper-plate", "extend")]
    ]}
    flag = "unmet_prerequisite_of_goal"
    legacy = option_features(state, menu)
    corrected = option_features(state, menu, encoder_version="science-v3")
    assert legacy["stone"][flag] is legacy["copper-plate"][flag] is False
    assert corrected["stone"][flag] is corrected["copper-plate"][flag] is True
    stock["network"]["rail"] = 30  # Ample network stock, with neither coverage nor shortage proven for this owner.
    assert option_features(state, menu, encoder_version="science-v3")["stone"][flag] is None

    projects["unknown-entry"] = None
    unreadable = option_features(state, menu, encoder_version="science-v3")
    assert unreadable["rail"][flag] is None


def test_ready_mine_bill_keeps_its_plate_extension_available():
    # Seed 204101 D75 needed ore-mine hardware. At D77 the project was ready
    # while the iron goal and its extension had already left the menu.
    item = "iron-plate"
    owner = "mining_iron-ore"
    phase = {"needs": [{"item": "stone-brick", "condition": "short"}]}
    foundation = {"ok": True, "operation": "foundation", "params": {"recipe": item}}
    attempt = {"ok": False, "operation": "extend", "params": {"recipe": item}, "code": "material_shortage",
               "details": {"stage": owner, "required": {"electric-mining-drill": 7}}}
    bill = {"electric-mining-drill": 6, "substation": 1, "transport-belt": 5}
    ready = {"active": True, "state": "ready", "required": bill, "reserved": dict(bill), "missing": {}}

    def extension(results, project):
        menu = compile_options(phase, results, construction_projects={owner: project})
        return [o for o in menu["options"] if o["option_id"] == "op.extend.iron-plate"]

    option, = extension([foundation, attempt], ready)
    assert option["params"] == {"recipe": item}
    assert option["features"]["reserved_growth_ready"]
    assert not option["features"]["goal_need"]
    assert extension([foundation, attempt], {**ready, "state": "supply_wait"}) == []
    assert extension([foundation, attempt], {**ready, "active": False}) == []
    assert extension([foundation, {**attempt, "details": {"stage": "another_project"}}], ready) == []
    assert extension([foundation, {"ok": True, "operation": "extend", "params": {"recipe": item}}], ready) == []
    assert extension([attempt], ready) == []
