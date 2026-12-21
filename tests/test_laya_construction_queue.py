# Path: tests/test_laya_construction_queue.py | Purpose: Keep unfinished district work and outstanding mall bills visible.
from dataclasses import replace

import pytest

from orchestrator.laya_knowledge import load_guideline_context
from training.laya_clean_runner import ROOT
from training.laya_guided_policy import GuidedPolicy, load_preferences
from training.laya_ops_runner import add_producing_retry_facts, compile_options, prioritize_orders
from training.laya_variants import load_variant


def test_current_installation_holds_only_new_growth_and_keeps_bound_cutover():
    row = {"source_tick": 600, "full_output_furnaces": 0, "capacity": {"smelter_only_target": 12},
           "installation": {"complete": False, "pending": {"splitter": 3}}}
    outputs = {"iron-plate": row, "copper-plate": {**row, "installation": {"complete": True}}}

    def ids():
        menu = compile_options({"needs": [{"item": item, "condition": "short"} for item in outputs]},
                               [], tick=600, refinery_outputs=outputs)
        return {o["option_id"] for o in menu["options"]}

    assert "op.extend.iron-plate" not in ids()
    assert "op.extend.copper-plate" in ids()
    row["refinery_growth_target"] = 12
    assert "op.extend.iron-plate" in ids()
    row["capacity"] = {"connected_ore_per_second": 3.25}
    menu = compile_options({"needs": []}, [], tick=600, refinery_outputs=outputs)
    facts = next(o["features"] for o in menu["options"] if o["option_id"] == "op.extend.iron-plate")
    assert facts["refinery_cutover_pending"] and facts["refinery_growth_target"] == 12
    assert "smelter_only" not in facts


def test_paid_ghosts_keep_gross_target_and_shared_precursors_count_reserved_stock_once():
    def recipe(yield_count=1, **parts):
        return {"product_amount": yield_count, "ingredients": [{"name": name, "amount": n} for name, n in parts.items()]}

    recipes = {"splitter": recipe(**{"transport-belt": 4, "electronic-circuit": 5}),
               "transport-belt": recipe(2, gear=1), "electronic-circuit": recipe(cable=3),
               "cable": recipe(2), "gear": recipe()}
    results = [{"ok": True, "operation": "mall_slot", "params": {"item": "gear"}}]
    network = {"reserved": {"splitter": 9, "transport-belt": 3}}
    menu = compile_options({"needs": []}, results, recipes=recipes,
                           stock={"splitter": 1, "transport-belt": 4, "electronic-circuit": 2},
                           construction_networks={"1": network, "2": network}, construction_queue=True)
    items = [o for o in menu["options"] if o["family"] == "produce"]
    assert len(items) == 5
    assert {o["product"]: o["params"]["stock_target"] for o in items} == {
        "splitter": 9, "transport-belt": 35, "electronic-circuit": 40, "gear": 16, "cable": 114}


def test_queue_rule_reduces_only_working_duplicates_and_offered_handoffs():
    variant = load_variant(ROOT / "docs/rl/laya_variants/ops-construction-queue.json")
    baseline = load_variant(ROOT / "docs/rl/laya_variants/ops-science-rate-frontier.json")
    assert variant["settings"] == {**baseline["settings"], "ops_construction_queue": True}
    state = load_guideline_context(ROOT, ["mission.construction_queue"], catalog=variant["catalog"], max_rules=32)
    policy = GuidedPolicy(3, preferences=load_preferences(ROOT / variant["catalog"]))

    def offer(item, **facts):
        return {"option_id": item, "family": "produce", "product": item, "need_id": "stock:" + item,
                "params": {"item": item, "stock_target": 9}, "features": facts}

    menu = {"options": [offer("splitter", construction_ghost_target=9),
                        offer("circuit", construction_input_for=["splitter"]),
                        offer("plastic", prerequisite_for=["produce:chest"]), offer("chest")]}
    loan = {"machine_status": "working", "current_recipe": "splitter", "step_recipe": "splitter",
            "making": "splitter", "production_target": 9, "step_target": 9}
    prioritize_orders(menu, {"loans": [loan]})
    rows = policy.distribution(state, menu)
    assert rows[1]["probability"] > rows[2]["probability"] > rows[0]["probability"] > rows[3]["probability"]
    assert all(r["probability"] > 0 for r in rows)
    for change in ({"machine_status": "item_ingredient_shortage"}, {"releasing": True},
                   {"production_target": 8, "step_target": 8}):
        prioritize_orders(menu, {"loans": [{**loan, **change}]})
        assert menu["options"][0]["features"]["queue_priority"] == "construction"


def test_half_installed_order_and_remaining_inputs_outrank_other_mall_work_until_covered():
    catalog = "docs/rl/laya_ops_guidelines.json"
    state = load_guideline_context(ROOT, ["mission.decide", "mission.construction_queue"],
                                   catalog=catalog, max_rules=32)
    policy = GuidedPolicy(7, preferences=load_preferences(ROOT / catalog))
    recipes = {"splitter": {"product_amount": 1, "ingredients": [{"name": "belt", "amount": 4}]},
               "belt": {"product_amount": 2, "ingredients": [{"name": "gear", "amount": 1}]},
               "gear": {"product_amount": 1}}
    results = [{"ok": True, "operation": "mall_slot", "params": {"item": "gear"}},
               {"ok": True, "operation": "produce", "code": "producing", "tick": 299,
                "params": {"item": "splitter", "stock_target": 5}}]

    def survey(ghosts, stock, transaction=None):
        menu = compile_options({"needs": []}, results, tick=300, recipes=recipes, stock=stock,
                               construction_networks={"1": {"reserved": {"splitter": ghosts}}},
                               transactions=transaction, construction_queue=True)
        add_producing_retry_facts(menu, results, 300)
        menu["options"].append({"option_id": "ordinary", "family": "produce", "product": "lamp",
                                "need_id": "stock:lamp", "params": {"item": "lamp", "stock_target": 100},
                                "features": {"funded_ready": True, "goal_need": True}})
        prioritize_orders(menu, {}, recipes)
        rows = policy.distribution(state, menu)
        ordinary = next(r for r in rows if r["option_id"] == "ordinary")
        ranked = {row["features"]["product"]: row for row in rows
                  if row["features"].get("queue_priority") == "construction"}
        assert all(row["probability"] > ordinary["probability"] > 0 for row in ranked.values())
        return {item: row["features"]["construction_shortfall"] for item, row in ranked.items()}

    assert survey(10, {}) == {"splitter": 10, "belt": 40, "gear": 20}
    # Five installed, two more in stock. Twelve belts needed, three already available.
    assert survey(5, {"splitter": 2, "belt": 3}) == {"splitter": 3, "belt": 9, "gear": 5}
    assert survey(1, {}) == {"splitter": 1, "belt": 4, "gear": 2}
    assert survey(1, {"splitter": 1}) == survey(0, {}) == {}
    selected = {"build": {"missing": {"splitter": 5}, "stock_levels": {"splitter": 5}}}
    assert survey(0, {}, selected) == survey(5, {}, selected) == {"splitter": 5, "belt": 20, "gear": 10}
    selected["build"]["complete"] = True
    assert survey(0, {}, selected) == {}


def test_working_order_only_covers_output_still_left_in_the_batch():
    offer = {"option_id": "op.produce.belt", "product": "belt", "family": "produce",
             "params": {"stock_target": 20}, "features": {
                 "construction_target": 10, "construction_shortfall": 6, "recent_producing": True}}
    loan = {"machine_status": "working", "making": "belt", "current_recipe": "belt",
            "step_recipe": "belt", "production_target": 10, "step_target": 10,
            "step_required_crafts": 5, "step_completed_crafts": 2}
    for done, priority in [(2, "in_progress"), (3, "construction"), (5, "construction")]:
        prioritize_orders({"options": [offer]}, {"loans": [{**loan, "step_completed_crafts": done}]},
                          {"belt": {"product_amount": 2}})
        assert offer["features"]["queue_priority"] == priority


def test_only_the_working_mall_unit_with_enough_headroom_counts_as_supply():
    offer = {"family": "produce", "product": "belt", "params": {"stock_target": 100},
             "features": {"construction_shortfall": 5, "construction_target": 8}}
    cell = {"standing": True, "recipe": "belt", "unit_number": 21,
            "gate": {"signal": "belt", "comparator": "<", "constant": 8}}
    working = {"unit_number": 21, "recipe": "belt", "status": "working"}
    for unit, limit, priority in [(21, 8, "in_progress"), (21, 7, "construction"), (23, 100, "construction")]:
        cell["gate"]["constant"] = limit
        prioritize_orders({"options": [offer]}, {"cells": [cell]}, machines=[{**working, "unit_number": unit}])
        assert offer["features"]["queue_priority"] == priority


def test_typed_prerequisites_inherit_construction_priority_only_while_parent_is_pending():
    def request(item, parents=()):
        return {"family": "produce", "product": item, "params": {"stock_target": 1},
                "features": {"prerequisite_for": parents}}

    chest, plastic, oil = request("chest"), request("plastic", ["produce:chest"]), request("oil", ["produce:plastic"])
    menu = {"options": [oil, plastic, chest]}
    chest["features"]["construction_shortfall"] = 1
    prioritize_orders(menu, {})
    assert oil["features"]["queue_priority"] == "construction"
    assert plastic["features"]["queue_priority"] == chest["features"]["queue_priority"] == "awaiting_input"
    del chest["features"]["construction_shortfall"]
    prioritize_orders(menu, {})
    assert oil["features"]["queue_priority"] == "needed"


def test_refused_order_points_to_present_supplier_only_while_its_actual_gap_persists():
    from training.laya_ops_runner import WAIT_EXPIRY, construction_packets, link_blocked_orders

    part = "passive-provider-chest"
    product = "advanced-circuit"
    refusal = dict(operation="produce", option_id="op.produce." + product, need_id="stock:" + product,
                   params={"item": product, "stock_target": 8}, code="material_shortage", ok=False,
                   details={"stage": "paired", "required": {part: 5, "inserter": 1},
                            "available": {part: 3, "inserter": 4}},
                   stock_at={part: 3, "inserter": 4}, tick=100, product_delta=0)

    def check(history, *, stock=3, tick=200, project=None, blocked=False):
        order = dict(family="produce", product=product, params=refusal["params"], features={},
                     option_id=refusal["option_id"], need_id=refusal["need_id"])
        supply = dict(family="produce", product=part, option_id="op.produce." + part,
                      params={"item": part, "stock_target": 5}, need_id="stock:" + part,
                      features={"unchanged_failure": blocked})
        menu = {"options": [order, supply]}
        packets = construction_packets(menu, history, {"projects": {"paired": project}})
        link_blocked_orders(menu, history, packets, {part: stock, "inserter": 10}, tick)
        prioritize_orders(menu, {})
        return order["features"], supply["features"]

    order, supply = check([refusal])
    assert order["unchanged_failure"] and order["awaiting_supply_options"] == ["op.produce." + part]
    assert supply["queue_priority"] == "construction" and supply["construction_shortfall"] == 2
    assert supply["missing_for_orders"] == {refusal["option_id"]: 2}
    assert order["queue_priority"] == "awaiting_input"
    for changed in (dict(stock=4), dict(tick=100 + WAIT_EXPIRY), dict(blocked=True),
                    dict(project={"active": True, "missing": {}})):
        assert not check([refusal], **changed)[0]
    for later in (dict(refusal, product_delta=1), dict(refusal, params={"item": product, "stock_target": 9}),
                  dict(refusal, code="producing", ok=True)):
        assert not check([refusal, later])[0]


@pytest.mark.parametrize("reverse", [True, False])
def test_only_independent_suppliers_can_break_a_construction_cycle(reverse):
    from training.laya_ops_runner import link_blocked_orders

    circuit, chest, arm = "advanced-circuit", "passive-provider-chest", "long-handed-inserter"
    options = [dict(family="produce", product=item, option_id="op.produce." + item,
                    need_id="stock:" + item, params={"item": item, "stock_target": 1}, features={})
               for item in (circuit, chest, arm)]
    parent, provider, spare = options
    parent["features"]["prerequisite_for"] = ["produce:" + chest]
    # The provider needs this very circuit. The long-handed inserter can proceed.
    refusal = dict(parent, operation="produce", code="material_shortage", tick=100, product_delta=0,
                   ok=False, stock_at={chest: 0, arm: 0})
    packets = {parent["option_id"]: {"unreserved_bill": {chest: 1, arm: 2}}}
    menu = {"options": options[::-1] if reverse else options}
    link_blocked_orders(menu, [refusal], packets, {}, 200)
    prioritize_orders(menu, {})
    assert parent["features"]["awaiting_supply_options"] == [spare["option_id"]]
    assert "missing_for_orders" not in provider["features"]
    assert [o["features"]["queue_priority"] for o in options] == ["awaiting_input", "awaiting_input", "construction"]


@pytest.mark.parametrize("lever", [
    "lab_site_recovery", "independent_steel_seed", "stalled_loan_recovery", "upstream_mall_preview",
    "quad_request_continuity", "pipe_tail_recovery", "smelter_belt_extension", "refinery_growth_corridor",
    "lab_outlet_recovery", "blocked_order_recovery", "mall_capacity_retry", "science_source_retry", "provider_pressure",
])
def test_steel_recovery_variants_are_independent(tmp_path, lever):
    from orchestrator.operation_session import DeterministicSession
    from tests.test_laya_ops_runner import FakeSession, FakeWorld, run
    from training.laya_variants import apply

    variants = ROOT / "docs/rl/laya_variants"
    base, policy, runtime = apply(load_variant(variants / "ops-steel-seed-finite.json"))
    flag = "ops_" + lever
    assert getattr(base, flag) is False
    settings = replace(base, **{flag: True})
    variant = variants / f"ops-steel-{lever.replace('_', '-')}.json"
    assert apply(load_variant(variant)) == (settings, policy, runtime)

    session, messages = FakeSession(), []
    run(FakeWorld(), GuidedPolicy(3), journal=tmp_path / "journal.jsonl", decisions=1, measure_ticks=600,
        seed=3, run_id="steel", session=session, settings=settings, emit=messages.append)
    assert any(flag in line for line in messages)
    for field in (
        "lab_site_recovery", "independent_steel_seed", "stalled_loan_recovery", "upstream_mall_preview",
        "quad_request_continuity", "pipe_tail_recovery", "smelter_belt_extension", "refinery_growth_corridor",
    ):
        runtime_session = DeterministicSession.__new__(DeterministicSession)
        assert getattr(runtime_session.config, field) is False
        setattr(runtime_session, field + "_enabled", getattr(session, field + "_enabled"))
        assert getattr(runtime_session.config, field) is (field == lever)


def test_provider_pressure_preserves_loan_and_paid_work_and_leaves_exploration(monkeypatch):
    from copy import deepcopy
    from orchestrator import mall_builder
    from training.laya_ops_runner import add_provider_pressure

    chest = "passive-provider-chest"
    monkeypatch.setattr(mall_builder, "compact_mall_project_bill", lambda _: {chest: 1})
    def offer(item, family="produce", **features):
        return dict(option_id=item, product=item, family=family, features=features)
    def project(item, missing=1):
        return dict(active=True, target_item=item, required={chest: 1}, missing={chest: missing})
    projects = {item: project(item) for item in ("advanced-circuit", "inserter", "splitter")}
    projects["splitter"] = project("splitter", 0)
    economics = dict(slots=dict(scope="bootstrap"), stock=dict(unreserved={chest: 5}),
                     cells=[dict(recipe=i, standing=True) for i in ("inserter", "splitter")],
                     loans=[], projects=projects)
    original = deepcopy(economics)
    packets = {item: dict(owner=item) for item in projects}
    menu = {"options": [offer(i) for i in projects]}
    add_provider_pressure(menu, economics, packets, {})
    first, duplicate, paid = [o["features"] for o in menu["options"]]
    assert first["provider_margin"] == 0 and not first["provider_competition"]
    assert duplicate["provider_margin"] == -1 and duplicate["provider_competition"]
    assert paid["provider_cost"] == 0 and not paid["provider_competition"]
    assert economics == original
    catalog = "docs/rl/laya_ops_guidelines.json"
    policy = GuidedPolicy(7, preferences=load_preferences(ROOT / catalog))
    def probabilities(scopes):
        state = load_guideline_context(ROOT, scopes, catalog=catalog, max_rules=32)
        return [r["probability"] for r in policy.distribution(state, menu)]
    assert len(set(probabilities(["mission.construction_queue"]))) == 1
    a, b, c = probabilities(["mission.provider_pressure"])
    assert 0 < b < a == c
    for changes in (dict(loans=[dict(making="inserter")]), dict(cells=None),
                    dict(slots=dict(scope="demand")), dict(loans=None), dict(stock={})):
        fresh = {"options": [offer("inserter")]}
        add_provider_pressure(fresh, {**economics, **changes}, packets, {})
        assert fresh["options"][0]["features"] == {}


def test_provider_pressure_prices_only_uncommitted_optional_growth():
    from training.laya_ops_runner import add_provider_pressure

    item = "iron-plate"
    chest = "passive-provider-chest"
    economics = dict(slots=dict(scope="bootstrap"), stock=dict(unreserved={}), cells=[], loans=[],
                     projects={"ac": dict(target_item="advanced-circuit", active=True,
                                          required={chest: 1}, missing={chest: 1})})
    def growth(bound=None, **changes):
        facts = dict(smelter_only=True, refinery_growth_target=12, goal_need=True, plate_condition="satisfied")
        facts.update(changes)
        menu = {"options": [dict(option_id=item, family="extend", product=item, features=facts)]}
        add_provider_pressure(menu, economics, {}, {item: {"refinery_growth_target": bound,
                                                          "capacity": {"smelter_only_target": 12}}})
        return facts.get("provider_competition")
    assert growth()
    assert not growth(bound=12)
    assert not growth(plate_condition="short")
    assert not growth(needs_extend_for=["electronic-circuit"])
    assert not growth(reserved_growth_ready=True)
    assert not growth(refinery_growth_target=18)


def test_open_bills_survive_other_choices_and_release_inputs_when_funded():
    recipes = {"splitter": {"product_amount": 1, "ingredients": [{"name": "gear", "amount": 2}]},
               "gear": {"product_amount": 1, "ingredients": []}}
    history = [{"ok": True, "operation": "mall_slot", "params": {"item": "gear"}}, {"operation": "wait"}]
    bill = dict(active=True, state="supply_wait", required={"splitter": 3},
                reserved={"splitter": 1}, missing={"splitter": 2})
    projects = {"growth": bill, "held": dict(active=True, state="ready", reserved={"splitter": 2})}

    def targets(stock, **kwargs):
        menu = compile_options({"needs": []}, history, recipes=recipes, stock=stock,
                               construction_projects=projects, construction_queue=True, **kwargs)
        return {o["product"]: o["params"]["stock_target"] for o in menu["options"] if o["family"] == "produce"}

    stock = {"splitter": 3, "gear": 1}
    assert targets(stock) == {}
    assert targets(stock, project_inputs=True) == {"splitter": 5, "gear": 4}
    assert targets(stock, project_inputs=True, construction_networks={"a": {"reserved": {"splitter": 4}}}) == {
        "splitter": 5, "gear": 4}
    assert not targets({"splitter": 5}, project_inputs=True)
    bill["missing"]["splitter"] = 99
    assert not targets(stock, project_inputs=True)
    bill.update(missing={"splitter": 2}, active=False)
    assert not targets(stock, project_inputs=True)


def test_an_observed_ready_starter_after_a_wait_outcome_lets_its_plate_fund_a_transaction_item():
    # Wave 3 C0-control-s206151: the stone-brick starter returned
    # roboport_coverage_construction_wait and bots finished it (2228 bricks). The plastic opening stayed short of
    # 4 oil refineries, which need stone-brick, yet the menu never offered one: stone-brick was still "none".
    from training.laya_ops_runner import observed_starters
    board = {"needs": [{"item": p, "condition": "satisfied", "goal_required_per_s": 0.5}
                       for p in ("iron-plate", "copper-plate", "stone-brick")]}
    results = [{"ok": True, "operation": "starter", "params": {"recipe": p}} for p in ("iron-plate", "copper-plate")]
    results += [{"ok": True, "operation": "mall_slot", "params": {"item": "iron-gear-wheel"}, "code": "ok"},
                {"ok": False, "operation": "starter", "params": {"recipe": "stone-brick"},
                 "code": "roboport_coverage_construction_wait"}]

    def ingredients(*names):
        return {"ingredients": [{"name": n, "amount": 1} for n in names], "product_amount": 1}

    recipes = {"oil-refinery": ingredients("steel-plate", "iron-gear-wheel", "electronic-circuit", "pipe", "stone-brick"),
               "steel-plate": ingredients("iron-plate"), "iron-gear-wheel": ingredients("iron-plate"),
               "pipe": ingredients("iron-plate"), "electronic-circuit": ingredients("iron-plate", "copper-plate"),
               "stone-brick": ingredients("stone")}
    stock = {"steel-plate": 213, "iron-gear-wheel": 1068, "electronic-circuit": 20, "pipe": 388, "stone-brick": 2234}
    tx = {"target_item": "plastic-bar", "missing": {"oil-refinery": 4}, "stock_levels": {"oil-refinery": 4}}
    facts = {"iron": {"blocker": "ready"}, "copper": {"blocker": "ready"}, "stone": {"blocker": "ready"}}

    def refinery(starters, history=results):
        menu = compile_options(board, history, 1, recipes, stock, enabled_recipes={"oil-refinery": True},
                               transactions={"opening_oil": tx}, starters=starters)
        return next((o for o in menu["options"] if o["option_id"] == "op.produce.oil-refinery"), None)

    assert refinery(None) is None
    option = refinery(observed_starters(facts))
    assert option["params"]["stock_target"] == 4 and option["features"]["transactions"] == ["opening_oil"]
    # Not observed ready, or never attempted by this run: the stage stays unproven.
    assert refinery(observed_starters({**facts, "stone": {"blocker": "not_producing"}})) is None
    assert refinery(observed_starters(facts), history=results[:-1]) is None


def test_current_construction_batch_covers_held_stock_before_old_refusal_and_forecast():
    # s206170 had two held chests, one missing and only one spare advanced circuit.
    item = "passive-provider-chest"
    projects = {str(n): {"active": True, "state": "supply_wait", "required": {item: 1},
                         "reserved": {item: 1} if n < 2 else {}, "missing": {} if n < 2 else {item: 1}}
                for n in range(3)}
    results = [{"ok": True, "operation": "mall_slot", "params": {"item": "gear"}},
               {"ok": False, "operation": "extend", "params": {"recipe": "stone-brick"},
                "code": "material_shortage", "stock_at": {item: 4}, "details": {"required": {item: 1}}}]

    def offer(enabled, forecast=0):
        menu = compile_options({"needs": []}, results, recipes={item: {"product_amount": 1}},
                               stock={item: 2}, construction_projects=projects, project_inputs=True,
                               construction_queue=True, current_construction_batch=enabled,
                               mall_forecast={item: forecast})
        return next(o for o in menu["options"] if o["option_id"] == f"op.produce.{item}")

    assert offer(False)["params"]["stock_target"] == 5
    for forecast in (0, 3):
        option = offer(True, forecast)
        assert option["params"]["stock_target"] == 3
        assert option["features"]["construction_shortfall"] == 1
        assert "forecast_buffer" not in option["features"]
    projects["2"]["active"] = False
    assert offer(True)["params"]["stock_target"] == 5


def test_project_and_ghost_claims_stay_separate_across_networks():
    from orchestrator.operation_observation import economics_observation

    sample = economics_observation({"projects": {"build": {"reserved": {"belt": 803, "pipe": 252}}}},
                                  {"main": {"items": {"belt": 803, "pipe": 273}, "reserved": {"pipe": 252}},
                                   "remote": {"items": {}, "reserved": {"pipe": 2}}})
    stock = sample["stock"]
    assert stock["unreserved"] == {"belt": 0, "pipe": 21}
    assert stock["ghost_reserved"] == {"pipe": 254}
    assert stock["free_after_ghosts"] == {"belt": 803, "pipe": 21}
    assert stock["ghost_shortfall"] == {"pipe": 2}
    assert "ghost_reserved" not in economics_observation({}, {"main": {"items": {}}})["stock"]
