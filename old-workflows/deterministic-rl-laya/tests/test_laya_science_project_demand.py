# Path: tests/test_laya_science_project_demand.py | Purpose: Check goal ancestry without changing supply or funding.
from copy import deepcopy
from dataclasses import replace

import pytest

from training.laya_clean_runner import ROOT, Settings
from training.laya_ops_runner import compile_options, construction_packets
from training.laya_research import ResearchObjective, add_research_options, dedicated_science_options
from training.laya_variants import apply, load_variant


PACK, BELT, POLE = "automation-science-pack", "underground-belt", "medium-electric-pole"
OWNER = "belt_research_labs_0"
PARAMS = {"count": 1, "packs": {PACK: 1}}
# C6-sustained-s204110, decision 241: the first lab owes one pole, not the network target of 11.
REFUSAL = {"operation": "research_labs", "params": PARAMS, "need_id": "research:labs", "ok": False,
           "code": "material_shortage", "stock_at": {POLE: 10, BELT: 0, "lab": 0},
           "details": {"stage": OWNER, "required": {"lab": 1, POLE: 11, BELT: 2}, "available": {POLE: 10}}}
PROJECT = {"active": True, "state": "supply_wait", "target_item": None, "reserved": {},
           "required": {"lab": 1, POLE: 1, BELT: 2}, "missing": {"lab": 1, POLE: 1, BELT: 2}}


def test_only_science_project_demand_is_opted_in():
    variants = ROOT / "docs/rl/laya_variants"
    baseline = "ops-dedicated-science-seq-shared-no-scoped-loan-recovery.json"
    control, policy, runtime = apply(load_variant(variants / baseline))
    assert not Settings().ops_science_project_demand and not control.ops_science_project_demand
    assert apply(load_variant(variants / "ops-science-project-demand.json")) == (
        replace(control, ops_science_project_demand=True), policy, runtime)


def test_exact_lab_packet_passes_goal_after_unrelated_wait_but_only_for_current_gaps():
    history = [{"operation": "mall_slot", "params": {"item": "iron-gear-wheel"}, "ok": True}, REFUSAL,
               {"operation": "scale_production", "params": {"item": "logistic-science-pack"},
                "ok": False, "code": "dedicated_science_construction"}, {"operation": "wait"}]
    observed = {"available": True, "technology": {"science_packs": PARAMS["packs"]},
                "labs": {"total": 0, "working": 0}, "owned_labs": {"state": "pending", "target_count": 1}}
    board = {"targets": {PACK: 0.25}, "needs": []}
    menu = add_research_options(compile_options(board, history, stock={POLE: 10}), board, observed, {},
                                ResearchObjective(), dedicated=True, lab_receipt=REFUSAL)
    original = deepcopy(menu)
    economics = {"projects": {OWNER: PROJECT, "other": {"reserved": {POLE: 10}}}}
    baseline = construction_packets(menu, history, economics)
    offers = {o["product"]: o for o in menu["options"] if o["family"] == "produce"}
    assert menu == original and all(not o["features"]["goal_need"] for o in offers.values())
    assert {p: o["params"]["stock_target"] for p, o in offers.items()} == {"lab": 1, POLE: 11, BELT: 2}
    assert construction_packets(menu, history, economics, science_project_demand=True) == baseline
    expected = deepcopy(original)
    for option in expected["options"]:
        if option["family"] == "produce":
            option["features"]["goal_need"] = True
    assert menu == expected

    # At decision 243 the same packet had its pole reserved; the produce offer was still present.
    updated = dict(PROJECT, reserved={POLE: 1}, missing={"lab": 1, BELT: 2})
    construction_packets(original, history, {"projects": {OWNER: updated}}, science_project_demand=True)
    assert {o["product"] for o in original["options"] if o["family"] == "produce" and o["features"]["goal_need"]} == {
        "lab", BELT}


def test_dedicated_goal_binds_the_exact_request_not_just_a_science_named_project():
    owner = "dedicated_science_iron-gear-wheel_0"
    params = {"item": PACK, "machines": 1, "stock_target": 1}
    receipt = dict(REFUSAL, operation="scale_production", need_id=f"science-line:{PACK}", params=params,
                   details={"stage": owner, "required": {BELT: 6}, "available": {BELT: 4}})
    offer = {"option_id": f"op.produce.{BELT}", "need_id": f"stock:{BELT}", "family": "produce", "product": BELT,
             "params": {"item": BELT, "stock_target": 6}, "features": {"goal_need": False}}
    menu = dedicated_science_options({"options": [offer]}, {"targets": {PACK: 1}}, {"enabled_recipes": {PACK: True}},
                                     [receipt], None, measurement_only=False)
    original = deepcopy(menu)
    for history in ([dict(receipt, need_id="another")], [dict(receipt, need_id=None)],
                    [receipt, dict(receipt, params={**params, "machines": 2})],
                    [receipt, dict(receipt, code="producing", ok=True)],
                    [receipt, dict(receipt, details={**receipt["details"], "stage": "other"})]):
        construction_packets(menu, history, {"projects": {owner: PROJECT}}, science_project_demand=True)
        assert menu == original
    construction_packets(menu, [receipt], {"projects": {owner: PROJECT}}, science_project_demand=True)
    assert offer["features"]["goal_need"] is True and len(menu["options"]) == 2  # No lab or pole added.


@pytest.mark.parametrize("change", [None, {"active": False}, {"active": 1}, {"state": "completed"},
                                    {"state": "constructing"}, {"state": "ready"}, {"state": "unknown"},
                                    {"reserved": None}, {"missing": {}}, {"missing": {BELT: True}},
                                    {"required": {BELT: 3}}, {"reserved": {BELT: 1}}])
def test_unverified_or_closed_allocation_never_marks_a_supply_offer(change):
    projects = None if change is None else {OWNER: {**PROJECT, **change}}
    lab = {"option_id": "op.research_labs.1", "family": "research_labs", "params": PARAMS,
           "need_id": "research:labs", "features": {"goal_need": True}, "row_bill": {BELT: 2}}
    supply = {"option_id": f"op.produce.{BELT}", "family": "produce", "product": BELT, "need_id": f"stock:{BELT}",
              "params": {"item": BELT, "stock_target": 2}, "features": {"goal_need": False}}
    menu = {"options": [lab, supply]}
    original = deepcopy(menu)
    construction_packets(menu, [REFUSAL], {"projects": projects}, science_project_demand=True)
    assert menu == original


def test_unplaced_science_order_competes_with_a_blocked_mall_handoff():
    """C0-control-s99615, receipt at 354871 and selection at 362521, outlets-6."""
    from orchestrator.laya_knowledge import load_guideline_context
    from training.laya_guided_policy import GuidedPolicy, load_preferences
    from training.laya_ops_runner import prioritize_orders

    variants = ROOT / "docs/rl/laya_variants"
    control, kwargs, runtime = apply(load_variant(variants / "ops-construction-queue.json"))
    assert apply(load_variant(variants / "ops-science-order-queue.json")) == (
        replace(control, ops_science_order_queue=True), kwargs, runtime)
    assert not Settings().ops_science_order_queue
    owner = "dedicated_science_iron-gear-wheel_0"
    parts = {"assembling-machine-1": 1, "fast-inserter": 2, POLE: 2, "transport-belt": 100}
    project = dict(active=True, state="supply_wait", required={**parts, BELT: 2},
                   reserved=parts, missing={BELT: 2})
    params = dict(item=PACK, machines=1, stock_target=1)
    receipt = dict(operation="scale_production", params=params, ok=False, code="material_shortage",
                   need_id=f"science-line:{PACK}", tick=354871,
                   details=dict(stage=owner, available={"transport-belt": 235}, required={BELT: 2}))
    state = load_guideline_context(ROOT, ["mission.decide", "mission.construction_queue"],
                                   catalog=control.catalog, max_rules=32)
    policy = GuidedPolicy(7, preferences=load_preferences(ROOT / control.catalog))

    def project_menu(enabled, order=project, refusal=receipt, loans=()):
        def offer(item, target, **features):
            return dict(option_id=f"op.produce.{item}", family="produce", product=item, need_id=f"stock:{item}",
                        params=dict(item=item, stock_target=target), features=features)

        belt = offer(BELT, 2, shortage=2, goal_need=False)
        plastic = offer("plastic-bar", 1, blocker_unchanged=True, repeat_without_output=True, goal_need=True,
                        prerequisite_for=["produce:passive-provider-chest"])
        chest = offer("passive-provider-chest", 3, goal_need=True, shortage=1)
        menu = dedicated_science_options(
            {"options": [belt, plastic, chest]}, {"targets": {PACK: 1}}, {"enabled_recipes": {PACK: True}},
            [refusal], None, measurement_only=False)
        economics = dict(projects={owner: order}, loans=loans)
        construction_packets(menu, [refusal], economics, science_order_queue=enabled)
        prioritize_orders(menu, economics)
        assert belt["params"] == {"item": BELT, "stock_target": 2}
        probabilities = {r["option_id"]: r["probability"] for r in policy.distribution(state, menu)}
        return belt["features"], probabilities[belt["option_id"]], probabilities[plastic["option_id"]]

    features, before, competing = project_menu(False)
    assert "queue_priority" not in features and before < competing
    features, after, competing = project_menu(True)
    assert features["science_order_gaps"] == {owner: 2}
    assert features["queue_priority"] == "construction" and after > competing > 0
    for order in [dict(project, missing={}), dict(project, active=False), dict(project, reserved={BELT: 1})]:
        assert "queue_priority" not in project_menu(True, order)[0]
    assert "queue_priority" not in project_menu(True, refusal=dict(receipt, details=dict(stage=owner)))[0]
    loan = dict(making=BELT, step_recipe=BELT, current_recipe=BELT, machine_status="working",
                production_target=2, step_target=2, step_required_crafts=2, step_completed_crafts=0)
    assert project_menu(True, loans=[loan])[0]["queue_priority"] == "in_progress"


def test_empty_unpowered_lab_keeps_its_research_goal_during_plastic_phase():
    import json

    science = json.loads((ROOT / "tests/fixtures/science_status/science_progressing_start.json").read_text())
    science["labs"].update(working=0, status_counts={"no_power": 1}, input_inventory={})
    science["labs"]["entries"][0].update(status="no_power", input_inventory={})
    from orchestrator.science_diagnosis import diagnose_science_status
    assert diagnose_science_status(science)["diagnosis"] == "lab_power_limited"
    obs = {"available": True, "technology": {"science_packs": PARAMS["packs"]},
           "labs": science["labs"], "owned_labs": {"state": "pending", "target_count": 1}}
    board = {"needs": [], "targets": {"plastic-bar": 0.5}}
    for committed in (False, True):
        menu = add_research_options({"options": []}, board, obs, {}, ResearchObjective(),
                                    dedicated=True, research_committed=committed)
        (offer,) = menu["options"]
        assert offer["option_id"] == "op.research_labs.reconcile"
        assert offer["features"]["goal_need"] is committed
        assert offer["features"]["lab_power_missing"]
