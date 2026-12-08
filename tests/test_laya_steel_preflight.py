# Path: tests/test_laya_steel_preflight.py | Purpose: Replay compact steel preflight allocation failures.

import pytest

from training.laya_ops_runner import compile_options

BOARD = {"needs": [{"item": "iron-plate", "condition": "unbuilt", "goal_required_per_s": 0.5},
                   {"item": "copper-plate", "condition": "unbuilt", "goal_required_per_s": 0.5}]}

@pytest.mark.parametrize("available,required,allocation,projects,ready", [
    # s99605, decision 64: the extra drill went to the copper mine.
    ({"electric-mining-drill": 5}, {"electric-mining-drill": 6},
     {"electric-mining-drill": {"plan_required": 1, "allocatable": 0, "transferable": 5,
                               "foreign_pending": 0, "foreign_reservations": {"mining_copper-ore": 5}}},
     {"mining_copper-ore": {"reserved": {"electric-mining-drill": 5}}}, {"electric-mining-drill": 6}),
    # s99607, decision 41: one drill is owed to a foreign ghost and two inserters are missing.
    ({}, {"electric-mining-drill": 2, "inserter": 2},
     {"electric-mining-drill": {"plan_required": 1, "allocatable": 0, "transferable": 0,
                               "foreign_pending": 1, "foreign_reservations": {}},
      "inserter": {"plan_required": 2, "allocatable": 0, "transferable": 0,
                   "foreign_pending": 0, "foreign_reservations": {}}},
     {}, {"electric-mining-drill": 2, "inserter": 2}),
])
def test_steel_preflight_yields_to_claimant_restock(available, required, allocation, projects, ready):
    results = [
        {"ok": True, "operation": "foundation", "params": {"recipe": "iron-plate"}},
        {"ok": True, "operation": "mall_slot", "params": {"item": "iron-gear-wheel"}},
    ]
    failed = {"ok": False, "operation": "steel", "params": {}, "code": "material_shortage",
              "stock_at": {item: 0 for item in required},
              "details": {"stage": "compact_steel_seed_preflight", "available": available, "required": required,
                          "reservation_claimants": ["conversion_steel-plate"], "material_allocation": allocation}}

    def menu(stock, current_projects=projects):
        return {o["option_id"]: o for o in compile_options(
            BOARD, results + [failed], stock=stock, construction_projects=current_projects,
        )["options"]}

    blocked = menu(available)
    assert "op.steel" not in blocked
    for item, target in required.items():
        assert blocked[f"op.produce.{item}"]["params"]["stock_target"] == target
    assert "op.steel" in menu(ready)
    if projects:
        assert "op.steel" in menu(available, {})
    else:
        assert "op.steel" not in menu({"electric-mining-drill": 2, "inserter": 1})
