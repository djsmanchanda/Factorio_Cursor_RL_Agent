# Path: tests/test_feed_endpoints.py
# Purpose: Verify feed endpoint funding and report shortages on unfinished stages.

from __future__ import annotations

import inspect

import pytest

from orchestrator import autonomous_builder as builder
from orchestrator.material_reservations import plan_material_bill
from orchestrator.stage_transport import _swap_infinity_chests
from planners.local_layout_planner import LocalLayoutPlanner
from planners.plan_validation import actions


@pytest.mark.parametrize(("gear_mode", "plate_mode"), [
    ("belt", "belt"), ("logistic", "logistic"), ("belt", "logistic"), ("logistic", "belt"),
])
def test_feed_endpoints_match_the_selected_transport(gear_mode: str, plate_mode: str) -> None:
    modes = {"iron-gear-wheel": gear_mode, "iron-plate": plate_mode}
    plan = LocalLayoutPlanner().generate_line_layout(
        "transport-belt", 6, 0, 0, belt_type="transport-belt",
        inserter_type="fast-inserter", feed_style="chest",
        terminal_collector=True, flow_direction="east",
    )
    feeds = [
        (action["infinity_filter"], action) for action in actions(plan)
        if action.get("entity") == "infinity-chest"
    ]
    assert {ingredient for ingredient, _ in feeds} == modes.keys()

    request_count = 37
    positions = _swap_infinity_chests(plan, modes, request_count=request_count)
    assert positions.keys() == modes.keys()
    for ingredient, position in positions.items():
        assert any(item == ingredient and (chest["position"]["x"], chest["position"]["y"]) == position
                   for item, chest in feeds)
    for ingredient, chest in feeds:
        assert "infinity_filter" not in chest
        if modes[ingredient] == "belt":
            assert chest["entity"] == "steel-chest"
            assert "logistic_request" not in chest
        else:
            assert chest["entity"] == "requester-chest"
            assert chest["logistic_request"] == {"name": ingredient, "count": request_count}

    bill = plan_material_bill(plan)
    assert "infinity-chest" not in bill
    assert bill.get("requester-chest", 0) == sum(modes[ingredient] == "logistic" for ingredient, _ in feeds)


def test_a_half_built_stage_says_why_it_stopped() -> None:
    """It was silent, so a stage that failed part-way looked identical in the
    log to one nobody had started -- the iron-plate belt simply never appeared,
    with no line explaining it."""
    ensured = inspect.getsource(builder._ensure_mall_item)
    clause = ensured[ensured.index("except MaterialShortage"):]

    assert "emit(" in clause[:clause.index("return")]
    assert "MALL DEMAND" in clause


def test_the_shortage_names_what_is_missing() -> None:
    ensured = inspect.getsource(builder._ensure_mall_item)

    assert "shortage.required.items()" in ensured
    assert "add_demands(mall_targets, shortage)" in ensured
