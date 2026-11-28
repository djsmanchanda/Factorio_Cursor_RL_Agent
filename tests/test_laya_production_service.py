# Path: tests/test_laya_production_service.py | Purpose: Protect the PM line recipe, the C6/S1 service option and its sizing.

import pytest

from planners.recipe_data import LINE_RECIPES
from orchestrator.operation_session import PRODUCING_OPERATIONS
from training.laya_clean_runner import Settings
from training.laya_ops_runner import add_c6_consumer_options

FACTS = {"recipe_observations": {"productivity-module": {"enabled": True, "products": [{"name": "productivity-module"}]}}}


def test_productivity_module_has_a_line_recipe():
    spec = LINE_RECIPES["productivity-module"]
    assert spec["machine"] == "assembling-machine-2"
    assert spec["ingredients"] == ["advanced-circuit", "electronic-circuit"]
    assert spec["amounts"] == [5, 5] and spec["craft_time"] == 15.0


def test_the_service_is_enabled_on_this_branch_and_a_producing_operation():
    assert Settings().production_service is True
    assert "production_service" in PRODUCING_OPERATIONS


@pytest.mark.parametrize("phase_id", ["C6", "S1"])
def test_c6_and_s1_offer_the_sized_consumer_service_once(phase_id):
    phase = {"phase_id": phase_id}
    menu = add_c6_consumer_options({"needs": [], "options": []}, phase, FACTS)
    option, = menu["options"]
    assert option["option_id"] == "op.production_service.productivity-module"
    assert option["params"] == {"item": "productivity-module", "stock_target": 1,
                                "minimum_machines": 1, "machine_cap": 1, "upgrade_bootstrap": True,
                                "zero_provider": True, "allow_promotion": False}
    assert add_c6_consumer_options(menu, phase, FACTS)["options"] == [option]


def test_no_service_before_c6():
    assert add_c6_consumer_options({"needs": [], "options": []}, {"phase_id": "C5"}, FACTS)["options"] == []
