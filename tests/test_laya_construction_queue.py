# Path: tests/test_laya_construction_queue.py | Purpose: Keep unfinished district work and outstanding mall bills visible.
from orchestrator.laya_knowledge import load_guideline_context
from training.laya_clean_runner import ROOT
from training.laya_guided_policy import GuidedPolicy, load_preferences
from training.laya_ops_runner import compile_options, prioritize_orders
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
    assert [r["weight"] for r in rows] == [0.15, 4, 4, 0.1]
    assert all(r["probability"] > 0 for r in rows)
    for change in ({"machine_status": "item_ingredient_shortage"}, {"releasing": True},
                   {"production_target": 8, "step_target": 8}):
        prioritize_orders(menu, {"loans": [{**loan, **change}]})
        assert menu["options"][0]["features"]["queue_priority"] == "needed"
