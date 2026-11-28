# Path: tests/test_laya_construction_demand.py | Purpose: Preserve bounded mall supply choices for observed unfunded construction ghosts.
from dataclasses import replace
from pathlib import Path

import pytest

from training.laya_ops_runner import compile_options
from training.laya_variants import apply, load_variant

pytestmark = pytest.mark.training
ITEM = "underground-belt"
RECIPES = {
    ITEM: {"ingredients": [{"name": "iron-plate", "amount": 10}, {"name": "transport-belt", "amount": 5}]},
    "transport-belt": {"ingredients": [{"name": "iron-plate", "amount": 1}, {"name": "iron-gear-wheel", "amount": 1}]},
}
START = {"operation": "starter", "params": {"recipe": "iron-plate"}, "ok": True}
SLOT = {"operation": "mall_slot", "params": {"item": "iron-gear-wheel"}, "ok": True}


def offered(held, ghost_bills, *, history=(START, SLOT), enabled=True):
    # Tick 875212 of seed 98005. Vary the two unavailable underground-belt items
    # and the network overlaps while keeping the historical input suppliers.
    stock = {"iron-plate": 4798, "transport-belt": 407, "iron-gear-wheel": 984, ITEM: held}
    networks = None if ghost_bills is None else {
        str(i): {"reserved": {ITEM: amount}} for i, amount in enumerate(ghost_bills)
    }
    menu = compile_options({"needs": []}, list(history), 875212, RECIPES, stock,
                           enabled_recipes={ITEM: enabled}, construction_networks=networks)
    return [o for o in menu["options"] if o["option_id"] == "op.produce." + ITEM]


def test_s98005_missing_belt_becomes_a_finite_choice_only_with_eligible_supply():
    variants = Path(__file__).resolve().parents[1] / "docs/rl/laya_variants"
    baseline, policy, runtime = apply(load_variant(variants / "ops-ladder-post-ac-finite-batch.json"))
    assert apply(load_variant(variants / "ops-supply-construction-ghosts.json")) == (
        replace(baseline, ops_supply_construction_ghosts=True), policy, runtime)
    assert not offered(0, None)
    option, = offered(0, [2])
    assert option["params"] == {"item": ITEM, "stock_target": 2}
    assert option["features"]["construction_ghost_target"] == 2
    assert not offered(0, [2], history=[START])
    assert not offered(0, [2], history=[SLOT])
    assert not offered(0, [2], enabled=False)


def test_construction_target_does_not_drift_or_double_count_overlapping_networks():
    for bill in range(1, 9):
        for held in range(bill + 2):
            for networks in ([bill], [bill, bill], [bill - 1, bill], [bill, bill - 1]):
                choices = offered(held, networks)
                assert [o["params"]["stock_target"] for o in choices] == ([bill] if held < bill else [])
                assert [o["features"]["shortage"] for o in choices] == ([bill - held] if held < bill else [])
    assert not offered(0, [])


def test_observed_ghost_demand_preserves_a_larger_unpaid_construction_bill():
    receipt = {"operation": "extend", "params": {"recipe": "copper-plate"}, "ok": False,
               "code": "material_shortage", "stock_at": {ITEM: 5},
               "details": {"required": {ITEM: 12}, "available": {ITEM: 5}}}
    option, = offered(5, [7], history=[START, SLOT, receipt])
    assert option["params"]["stock_target"] == 12
