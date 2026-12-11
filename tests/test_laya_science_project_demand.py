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
