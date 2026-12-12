# Path: tests/test_laya_construction_queue.py | Purpose: Keep unfinished district work and outstanding mall bills visible.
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
