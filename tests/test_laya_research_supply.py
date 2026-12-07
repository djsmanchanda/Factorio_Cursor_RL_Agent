# Path: tests/test_laya_research_supply.py | Purpose: Replay the idle-lab supply gap and validate the treatment's observation boundaries.
from dataclasses import replace
import json
from pathlib import Path

import pytest

from training.laya_guided_policy import GuidedPolicy
from training.laya_ops_runner import compile_options

pytestmark = pytest.mark.training
PACK = "automation-science-pack"


@pytest.fixture
def research_supply_replay(monkeypatch):
    from planners import recipe_data
    from training.laya_research import ResearchObjective
    from training.laya_variants import apply, load_variant

    frozen = json.loads((Path(__file__).parent / "fixtures/laya_research/run04_tick763332.json").read_text())
    monkeypatch.setattr(recipe_data, "LINE_RECIPES",
                        {item: dict(spec) for item, spec in recipe_data.LINE_RECIPES.items()})
    recipe_data.install_catalog_line_recipes(frozen["catalog"])
    state = frozen["state"]
    digest = state["observation_digest"]
    research = digest["research"]
    world = digest["saved_world"]
    facts = {"surface": "nauvis", "force": "player", "tick": frozen["provenance"]["tick"],
             "mods": {"base": "2.1.25"}, "networks": world["source_networks"],
             "production": research["feature_sample"]["produced"],
             "recipe_observations": {row["name"]: row for row in frozen["catalog"]["recipes"]}}
    variants = Path(__file__).resolve().parents[1] / "docs/rl/laya_variants"
    control = apply(load_variant(variants / "ops-ladder-post-ac-finite-batch.json"))
    treatment = apply(load_variant(variants / "ops-postac-research-supply-deficit.json"))
    assert treatment == (replace(control[0], ops_research_supply_deficit=True), *control[1:])
    return frozen, facts, research["observation"], ResearchObjective(), treatment[0]


def _replay_research_supply(frozen, facts, research, objective, settings):
    from training.laya_ops_runner import with_economics
    from training.laya_research import add_research_options, link_research_supply_options, research_supply_deficits

    report, requests = research_supply_deficits(research, facts, objective, None) if (
        settings.ops_research_supply_deficit) else (None, None)
    board, history = frozen["board"], frozen["history"]
    digest = frozen["state"]["observation_digest"]
    economics = digest["mall_economics"]
    stock = digest["saved_world"]["provider_stock"]["network"]
    enabled = {item: True for item, row in facts["recipe_observations"].items() if row["enabled"]}
    recipes = {item: row for item, row in facts["recipe_observations"].items()
               if item in enabled and all(p["type"] == "item" for p in row["ingredients"])}
    menu = compile_options(board, history, facts["tick"], recipes, stock, enabled_recipes=enabled,
                           transactions=economics["transactions"], research_supply_requests=requests)
    menu = with_economics(menu, history, economics)
    menu = add_research_options(menu, board, research, facts, objective)
    return menu, None if report is None else link_research_supply_options(report, menu)


def test_run04_replays_frozen_c2_menu_and_exposes_idle_lab_supply(research_supply_replay):
    from training.laya_guided_policy import load_preferences
    from training.laya_clean_runner import ROOT

    frozen, facts, research, objective, settings = research_supply_replay
    control, absent = _replay_research_supply(frozen, facts, research, objective,
                                              replace(settings, ops_research_supply_deficit=False))
    assert absent is None
    assert control["needs"] == frozen["control_needs"]
    assert {o["option_id"]: o["features"] for o in control["options"]} == frozen["control_option_features"]
    policy = GuidedPolicy(frozen["provenance"]["seed"], preferences=load_preferences(ROOT / settings.catalog))
    state = frozen["state"]
    rows = policy.distribution(state, control)
    assert [{k: row[k] for k in frozen["control_distribution"][0]} for row in rows] == frozen["control_distribution"]

    new, report = _replay_research_supply(frozen, facts, research, objective, settings)
    assert state["observation_digest"]["mission_phase"] == "C2"
    assert report["lab_capacity"] == {"state": "usable_capacity_unknown", "nominal_units_per_s_at_normal_lab_speed": 1.225,
                                      "target_units_per_s": .25, "observed_unavailable_labs": 0,
                                      "total": 21, "working": 0}
    assert report["lab_report_tick"] == 763329 and report["lab_accessible_provider_stock"] is None
    packs = report["packs"]
    assert set(packs) == set(research["technology"]["science_packs"])
    assert all(p["deficit"] == "absent_production" and p["lab_input_total"] == 0 for p in packs.values())
    assert packs["automation-science-pack"]["options"] == ["op.produce.automation-science-pack"]
    assert packs["logistic-science-pack"]["options"] == ["op.produce.logistic-science-pack"]
    assert packs["chemical-science-pack"]["options"] == ["op.produce.engine-unit"]
    blue = {p["item"]: p for p in packs["chemical-science-pack"]["missing_inputs"]}
    assert set(blue) == {"engine-unit", "sulfur"}
    sulfur = blue["sulfur"]["supplier_missing_inputs"]
    assert {part["item"] for part in sulfur} == {"petroleum-gas", "water"}
    assert all(part["observed_provider_stock"] is None for part in sulfur)
    assert packs["production-science-pack"]["options"] == ["op.produce.productivity-module"]
    purple = {p["item"]: p for p in packs["production-science-pack"]["missing_inputs"]}
    assert set(purple) == {"productivity-module", "rail"}
    assert [p["item"] for p in purple["rail"]["supplier_missing_inputs"]] == ["stone"]
    original = {o["option_id"]: o for o in control["options"]}
    updated = {o["option_id"]: o for o in new["options"]}
    assert all(updated[k] == v for k, v in original.items())
    assert len(updated) == len(new["options"])
    assert all(row["probability"] > 0 for row in policy.distribution(state, new))
    # Guided sampling used one draw for each preceding native decision.
    for _ in range(frozen["provenance"]["decision"]):
        policy.rng.random()
    rng = policy.rng.getstate()
    assert policy.choose(state, control)["option_id"] == "wait.1800"
    policy.rng.setstate(rng)
    assert policy.choose(state, new)["option_id"] == "wait.1800"


def test_research_supply_preserves_existing_owned_demand_and_checks_starter_lifecycle(research_supply_replay):
    frozen, facts, research, objective, settings = research_supply_replay
    pack = "automation-science-pack"
    frozen["state"]["observation_digest"]["mall_economics"]["transactions"]["test_pack_bill"] = {
        "target_item": "test", "missing": {pack: 12}, "stock_levels": {pack: 12}
    }
    menu, report = _replay_research_supply(frozen, facts, research, objective, settings)
    options = [o for o in menu["options"] if o["option_id"] == f"op.produce.{pack}"]
    assert len(options) == 1 and options[0]["params"]["stock_target"] == 12
    assert report["packs"][pack]["options"] == [f"op.produce.{pack}"]

    frozen["history"] = [r for r in frozen["history"] if r["params"].get("recipe") != "copper-plate"]
    menu, report = _replay_research_supply(frozen, facts, research, objective, settings)
    assert not any(o.get("product") == pack for o in menu["options"])
    assert report["packs"][pack]["operation_prerequisites"][pack] == {
        "state": "missing_plate_starters", "items": ["copper-plate"]}


def test_reserved_supplier_stock_explains_why_the_finite_operation_is_absent(research_supply_replay):
    frozen, facts, research, objective, settings = research_supply_replay
    item = "engine-unit"
    facts["networks"]["test-provider"] = {"items": {item: 8}, "reserved": {item: 8}}
    frozen["state"]["observation_digest"]["saved_world"]["provider_stock"]["network"][item] = 8
    menu, report = _replay_research_supply(frozen, facts, research, objective, settings)
    pack = report["packs"]["chemical-science-pack"]
    assert f"op.produce.{item}" not in {option["option_id"] for option in menu["options"]}
    assert pack["operation_prerequisites"][item] == {
        "state": "network_stock_gate_satisfied", "network_stock": 8, "stock_target": 2}


@pytest.mark.parametrize("case, expected", [
    ("stocked_elsewhere", "delivery_gap"), ("all_labs_unpowered", "lab_capacity"),
    ("counter_missing", "telemetry_unknown"), ("stock_survey_missing", "absent_production"),
    ("historical_production_slow", "production_shortfall"),
])
def test_idle_lab_deficit_distinguishes_observation_scopes(research_supply_replay, case, expected):
    from training.laya_research import add_research_options, link_research_supply_options, research_supply_deficits

    _, facts, obs, objective, _ = research_supply_replay
    obs["technology"]["science_packs"] = {PACK: 1}
    facts["production"] = {PACK: 0}
    obs["labs"].update(total=2, working=0, status_counts={"missing_science_packs": 2})
    facts["networks"] = {"remote": {"items": {PACK: 4}, "reserved": {PACK: 4}}}
    measurement = None
    if case in {"stocked_elsewhere", "all_labs_unpowered"}:
        facts["networks"]["remote"]["reserved"] = {}
    if case == "all_labs_unpowered":
        obs["labs"]["status_counts"] = {"no_power": 2}
    if case == "counter_missing":
        facts["production"] = {}
    if case == "stock_survey_missing":
        del facts["networks"]
    if case == "historical_production_slow":
        facts["production"][PACK] = 15
        measurement = {"production": {PACK: {"per_second": .1}}}
    report, requests = research_supply_deficits(obs, facts, objective, measurement)
    menu = add_research_options({"options": []}, {"needs": [], "targets": {}}, obs, facts, objective)
    row = link_research_supply_options(report, menu)["packs"][PACK]
    assert row["deficit"] == expected
    assert report["lab_accessible_provider_stock"] is None and not requests
    if case == "stocked_elsewhere":
        assert row["provider_stock_after_ghost_reservations"] == 4
        assert row["options"] == ["op.research_labs.reconcile"]
    if case == "counter_missing":
        assert row["configured_producers"] is None and row["production_count"] is None
        assert row["provider_stock_after_ghost_reservations"] == 0 and row["options"] == []
    if case == "stock_survey_missing":
        assert row["provider_stock_after_ghost_reservations"] is None
        assert row["first_prerequisite"] == "provider_stock_unknown"


@pytest.mark.parametrize("case, expected", [("stale", "telemetry_unknown"), ("wrong_force", "telemetry_unknown"),
                                            ("working", "labs_working"), ("other_target", "target_not_running"),
                                            ("no_labs", "no_occupied_labs")])
def test_research_supply_inactive_outside_idle_scoped_target(research_supply_replay, case, expected):
    from training.laya_research import research_supply_deficits

    _, facts, obs, objective, _ = research_supply_replay
    if case == "stale":
        facts["tick"] += 1
    if case == "wrong_force":
        obs["force"] = "enemy"
    if case == "other_target":
        obs["current"] = "automation"
    if case == "working":
        obs["labs"]["working"] = 1
    if case == "no_labs":
        obs["labs"].update(total=0, working=0)
    report, requests = research_supply_deficits(obs, facts, objective, None)
    assert report["state"] == expected and not report["packs"] and not requests


def test_incremental_lab_feeds_require_verified_outlets_and_keep_new_lanes_available(research_supply_replay):
    from orchestrator.material_reservations import plan_material_bill
    from planners.research_labs import belt_lab_row
    from training.laya_research import add_research_options, dedicated_science_options
    from training.laya_variants import apply, load_variant

    frozen, facts, observation, objective, _ = research_supply_replay
    directory = Path(__file__).resolve().parents[1] / "docs/rl/laya_variants"
    control, policy, runtime = apply(load_variant(directory / "ops-dedicated-science-lines.json"))
    assert apply(load_variant(directory / "ops-dedicated-science-incremental-lab-feeds.json")) == (
        replace(control, ops_incremental_lab_feeds=True), policy, runtime)

    green = "logistic-science-pack"
    red = {"operation": "scale_production", "params": {"item": PACK}, "ok": True,
           "need_id": "science-line:" + PACK, "code": "producing",
           "details": {"crafts": 16, "physical_outputs": {PACK: [8.5, 35.5, "west"]}}}
    ready_green = {**red, "params": {"item": green}, "need_id": "science-line:" + green,
                   "details": {"crafts": 15, "physical_outputs": {green: [-58.5, -48.5, "west"]}}}
    unverified_green = {**ready_green, "details": {"crafts": 15, "physical_outputs": {green: [0, 0, "west"]}}}

    def lab_choices(history, *, enabled=True):
        menu = add_research_options({"options": [], "needs": []}, frozen["board"], observation, facts,
                                    objective, dedicated=True, incremental_lab_history=history if enabled else None)
        filtered = dedicated_science_options(menu, frozen["board"], facts, history, observation,
                                             measurement_only=False, incremental_lab_feeds=enabled)
        return [option for option in filtered["options"] if option["family"] == "research_labs"]

    assert lab_choices([], enabled=True) == []
    assert lab_choices([red], enabled=False) == []
    lab, = lab_choices([red, unverified_green])
    packs = {PACK: observation["technology"]["science_packs"][PACK]}
    assert lab["params"]["packs"] == packs
    assert lab["row_bill"] == plan_material_bill(belt_lab_row(lab["row_bill"]["lab"], packs))

    observation["owned_labs"] = {"state": "repair", "reason": "missing_lane", "target_count": 7}
    installed = {"operation": "research_labs", "ok": True, "params": {"packs": packs, "count": 7}}
    assert lab_choices([red, installed]) == []
    reconcile, = lab_choices([red, installed, ready_green])
    assert reconcile["option_id"] == "op.research_labs.reconcile"
    assert reconcile["params"]["packs"] == {**packs, green: observation["technology"]["science_packs"][green]}


def test_incremental_lab_arm_commissions_pack_outlet_before_expansion():
    from training.laya_research import dedicated_science_options

    board = {"targets": {PACK: 1}}
    facts = {"enabled_recipes": {PACK: True}}
    option = {
        "option_id": "scale-red",
        "family": "scale_production",
        "need_id": "red-capacity",
        "product": PACK,
        "params": {"item": PACK, "machines": 2, "stock_target": 75},
    }
    menu = {"options": [option], "needs": []}
    pending = {"operation": "scale_production", "params": {"item": PACK, "machines": 1},
               "need_id": f"science-line:{PACK}", "ok": False, "code": "dedicated_science_power"}
    producing = {**pending, "ok": True, "code": "producing",
                 "details": {"machines": 1, "crafts": 7, "physical_outputs": {PACK: [8.5, 35.5, "west"]}}}

    def offered(history, *, incremental):
        configured = dedicated_science_options(menu, board, facts, history, None,
                                                measurement_only=False, incremental_lab_feeds=incremental)
        choice, = configured["options"]
        return choice["params"]

    # A2 s101810 D189 asked for two machines while the original red outlet had
    # made packs without a producing receipt. The one-machine attempt must finish first.
    assert offered([pending], incremental=False) == option["params"]
    assert offered([pending], incremental=True) == {**option["params"], "machines": 1}
    assert offered([pending, producing], incremental=True) == option["params"]
    assert offered([pending, producing, {**pending, "code": "material_shortage"}],
                   incremental=True) == option["params"]


def test_dedicated_supply_replays_pack_selection_and_finishes_one_chain_at_a_time(research_supply_replay):
    from training.laya_research import (SCIENCE_PACKS, add_research_options, dedicated_pack_commissioned,
                                        dedicated_science_options)
    from training.laya_variants import apply, load_variant

    frozen, facts, observation, objective, _ = research_supply_replay
    variants = Path(__file__).resolve().parents[1] / "docs/rl/laya_variants"
    control, policy, runtime = apply(load_variant(variants / "ops-ladder-post-ac-finite-batch.json"))
    assert apply(load_variant(variants / "ops-dedicated-science-lines.json")) == (
        replace(control, ops_dedicated_science_lines=True), policy, runtime)
    menu = add_research_options({"options": [], "needs": []}, frozen["board"], observation, facts, objective,
                                dedicated=True)
    lab_count = observation["labs"]["total"] + 1
    assert [o["option_id"] for o in menu["options"] if o["family"] == "research_labs"] == [
        f"op.research_labs.{lab_count}"]
    inherited = add_research_options({"options": []}, frozen["board"], observation, facts, objective,
                                     dedicated=True, lab_receipt={"code": "research_lab_unowned"})
    lab = next(o for o in inherited["options"] if "row_bill" in o)
    assert lab["row_bill"]["lab"] == 1 and lab["row_bill"]["transport-belt"] > 0
    assert "requester-chest" not in lab["row_bill"] and "bill" not in lab
    menu["options"].append({"family": "produce", "option_id": "mall-red", "need_id": "red",
                            "product": PACK, "params": {"item": PACK}})
    menu["needs"].append({"need_id": "red", "options": ["mall-red"]})

    def offered(history, *, measurement_only=False):
        result = dedicated_science_options(menu, frozen["board"], facts, history, observation,
                                           measurement_only=measurement_only)
        assert all("mall-red" not in row["options"] for row in result["needs"])
        assert not any(o["option_id"] == "mall-red" for o in result["options"])
        return [o["product"] for o in result["options"] if o["family"] == "scale_production"]

    assert not any(o["family"] == "research_labs" for o in dedicated_science_options(
        inherited, frozen["board"], facts, [], observation, measurement_only=False)["options"])
    assert set(offered([])) == set(SCIENCE_PACKS)
    attempt = {"operation": "scale_production", "params": {"item": PACK},
               "ok": False, "need_id": "science-line:" + PACK, "code": "material_shortage"}
    assert offered([attempt]) == [PACK]
    assert set(offered([attempt, {**attempt, "ok": True, "code": "producing"}])) == set(SCIENCE_PACKS) - {PACK}
    verified = {**attempt, "ok": True, "code": "producing", "details": {"crafts": 1}}
    installed = {**attempt, "code": "dedicated_science_construction", "details": {"item": PACK}}
    assert not dedicated_pack_commissioned(verified, [attempt])
    assert dedicated_pack_commissioned(verified, [attempt, installed])
    assert not dedicated_pack_commissioned(verified, [attempt, installed, verified])
    assert not offered([], measurement_only=True)
    completed = [{**attempt, "params": {"item": pack}, "need_id": "science-line:" + pack, "ok": True}
                 for pack in SCIENCE_PACKS]
    assert not offered(completed)
    blocked = {"operation": "research_labs", "code": "research_lab_source_wait", "details": {"item": PACK}}
    assert offered([*completed, blocked]) == [PACK]
    assert not offered([*completed, blocked, verified])
    menu["options"].append({"family": "scale_production", "option_id": "scale-red", "product": PACK,
                            "params": {"machines": 2}})
    assert offered(completed) == [PACK]
    def lab_choices(board_menu):
        board_menu = dedicated_science_options(board_menu, frozen["board"], facts, completed, observation,
                                              measurement_only=False)
        return [o for o in board_menu["options"] if o["family"] == "research_labs"]

    assert [o["option_id"] for o in lab_choices(menu)] == [f"op.research_labs.{lab_count}"]
    pending = add_research_options({"options": []}, frozen["board"], observation, facts, objective,
                                    dedicated=True, lab_receipt={"code": "material_shortage",
                                                                 "params": {"count": lab_count}})
    assert [o["params"]["count"] for o in lab_choices(pending)] == [lab_count]
    observation["labs"].update(total=1, working=1)
    growing = add_research_options({"options": []}, frozen["board"], observation, facts, objective, dedicated=True)
    assert any(o["params"]["count"] > 1 for o in lab_choices(growing))

    observation["labs"].update(total=10, working=1)
    observation["owned_labs"] = {"state": "ready", "target_count": 10, "committed": 1, "working": 1}
    def owned_choices():
        return lab_choices(add_research_options({"options": []}, frozen["board"], observation, facts,
                                                objective, dedicated=True))

    # Tick-2102490 regression: 9 baseline + 1 working owned lab (wanted=5) must scale owned labs to 14.
    grown, = owned_choices()
    assert grown["option_id"] == "op.research_labs.14" and grown["row_bill"]["lab"] == 4
    observation["owned_labs"]["working"] = 0
    assert owned_choices() == []
    observation["owned_labs"].update(target_count=14, committed=5, working=5)
    assert owned_choices() == []
    # Packet cap raised from 6 to 12: wanted=15 with committed=1 offers +12 labs (target=22).
    observation["owned_labs"].update(target_count=10, committed=1, working=1)
    observation["capacity"]["unit_energy"] = 10800
    capped, = owned_choices()
    assert capped["option_id"] == "op.research_labs.22" and capped["row_bill"]["lab"] == 12
    observation["capacity"]["unit_energy"] = 3600
    observation["owned_labs"].update(state="repair", reason="research_lab_belt_readback_wait")
    observation["labs"].update(total=9, working=0)
    repair, = owned_choices()
    assert repair["option_id"] == "op.research_labs.reconcile" and repair["params"]["count"] == 10
    observation["owned_labs"].update(state="pending", target_count=11)
    additional, = owned_choices()
    assert additional["option_id"] == "op.research_labs.11"

    purple = "production-science-pack"
    phase = {"targets": {"copper-plate": .5}, "needs": []}
    need = {"need_id": f"item:{purple}", "item": purple, "condition": "under_capacity",
            "machines": {"assembling-machine-2": 1}, "machines_needed": {"assembling-machine-2": 3},
            "required_per_s": .25, "capacity_per_s": .107}
    research_board = {"targets": {purple: .25}, "needs": [need, {**need, "item": "iron-plate"}]}

    def science_growth(state):
        observation["owned_labs"]["state"] = state
        capacity_menu = add_research_options({"options": []}, phase, observation, facts, objective,
                                             dedicated=True, research_board=research_board)
        result = dedicated_science_options(capacity_menu, phase, facts, completed, observation,
                                           measurement_only=False)
        return [o["option_id"] for o in result["options"] if o["family"] == "scale_production"]

    assert science_growth("pending") == []
    assert science_growth("ready") == ["op.scale_production.dedicated.production-science-pack.3"]


@pytest.mark.parametrize("incremental", [False, True])
def test_sequential_packs_open_one_unfinished_chain_in_pack_order(incremental):
    from training.laya_research import SCIENCE_PACKS, dedicated_science_options
    from training.laya_variants import apply, load_variant

    directory = Path(__file__).resolve().parents[1] / "docs/rl/laya_variants"
    control = apply(load_variant(directory / "ops-dedicated-science-incremental-lab-feeds.json"))
    assert apply(load_variant(directory / "ops-dedicated-science-sequential-packs.json")) == (
        replace(control[0], ops_dedicated_science_sequential_packs=True), *control[1:])

    board = {"targets": dict.fromkeys(SCIENCE_PACKS, 1)}
    facts = {"enabled_recipes": dict.fromkeys(SCIENCE_PACKS, True)}
    menu = {"options": [{"option_id": "lab", "family": "research_labs", "need_id": "labs", "params": {}}],
            "needs": []}

    def receipt(pack, ok):
        return {"operation": "scale_production", "params": {"item": pack}, "need_id": f"science-line:{pack}",
                "ok": ok, "code": "producing" if ok else "science_source_site_wait",
                "details": {"machines": 1, "crafts": 3, "physical_outputs": {pack: [0.5, 0.5, "east"]}}}

    def offered(history, sequential=True):
        options = dedicated_science_options(menu, board, facts, history, None, measurement_only=False,
                                            incremental_lab_feeds=incremental, sequential_packs=sequential)
        return [o["product"] for o in options["options"] if o["family"] == "scale_production"]

    assert offered([], sequential=False) == list(SCIENCE_PACKS)
    history = []
    for index, pack in enumerate(SCIENCE_PACKS):
        assert offered(history) == [pack]
        history.append(receipt(pack, False))
        assert offered(history) == [pack]
        history.append(receipt(pack, True))
        assert offered(history, sequential=False) == list(SCIENCE_PACKS[index + 1:])
    # All packs commissioned: only scaling or lost-source re-offers remain, as before.
    assert offered(history) == offered(history, sequential=False) == []
    labs = [o for o in dedicated_science_options(menu, board, facts, history[:2], None, measurement_only=False,
                                                 incremental_lab_feeds=incremental, sequential_packs=True)["options"]
            if o["family"] == "research_labs"]
    assert bool(labs) is incremental
