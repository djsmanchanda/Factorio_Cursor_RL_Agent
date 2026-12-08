# Path: tests/test_laya_supplier_receipts.py | Purpose: Replay Wave 3 supplier waits through Laya's operation menu.

from types import SimpleNamespace

import pytest

from orchestrator.mall_bootstrap import MallBootstrapLoan
from training.laya_ops_runner import add_service_kit_facts, blocker_items, compile_options

pytestmark = pytest.mark.training


def test_starved_cable_repair_reports_plate_supplier_instead_of_progress(monkeypatch, tmp_path):
    from orchestrator.operation_invocations import Invocations
    from training import laya_ops

    builder = laya_ops.ab
    machines = [(x + 0.5, -24.5) for x in (-18, -16, -12, -9, -6, -3, 0)]
    existing = SimpleNamespace(machine_positions=machines, machine_count=7, working_count=0,
                               output_position=(2.5, -24.5))
    monkeypatch.setattr(builder.live_base, "entity_statuses",
                        lambda *_: dict.fromkeys(machines, "item_ingredient_shortage"))
    monkeypatch.setattr(builder.live_base, "nearest_pole_on_other_network", lambda *_: None)
    monkeypatch.setattr(builder, "_existing_stage_chests", lambda *_: [])
    monkeypatch.setattr(builder, "bring_stage_up", lambda *a, **kw: None)
    monkeypatch.setattr(builder, "mall_cell_needs_rebuild", lambda *_: False)
    monkeypatch.setattr(builder, "repair_existing_ingredient_transport", lambda *_: False)
    monkeypatch.setattr(builder.live_base, "machine_input_shortages",
                        lambda c, s, f, recipe, pos: {"copper-plate": 1} if pos == machines else {})

    def repair(c, b, surface, force, item, ref, emit, **kwargs):
        return builder._repair_stalled_line(c, b, surface, force, item, ref, emit,
                                            SimpleNamespace(existing=existing),
                                            mall_provider=None, upgrade_bootstrap=True)

    monkeypatch.setattr(builder, "ensure_produced", repair)
    session = laya_ops.DeterministicSession.__new__(laya_ops.DeterministicSession)
    session.client, session.bridge = object(), SimpleNamespace(build_layout=None)
    session.reference_point, session.emit = (0, 0), lambda _: None
    session.invocations = Invocations(tmp_path, "c6-control-99602")
    session._maintain_mall = lambda: None
    result = session.run("production_service", item="copper-cable")
    assert (result["ok"], result["code"], result["state"]) == (False, "existing_line_repair_wait", "supply_wait")
    assert result["details"]["blocked_inputs"] == {"copper-plate": 1}
    assert result["details"]["supplier"]["output"] == existing.output_position
    assert len(result["details"]["machines"]) == 7
    menu = compile_options({"needs": []}, [result], foundations={"copper-plate": True})
    option = next(o for o in menu["options"] if o["product"] == "copper-plate" and o["family"] == "starter")
    assert option["features"]["needs_extend_for"] == ["copper-cable"]
    service = {"options": [{"family": "production_service", "params": result["params"], "features": {}}]}
    result["blocker_stock"] = {"copper-plate": 400}
    add_service_kit_facts(service, [result], {"copper-plate": 400})
    assert service["options"][0]["features"] == {"blocked_inputs": {"copper-plate": 1}, "waiting": True}
    add_service_kit_facts(service, [result], {"copper-plate": 401})
    assert service["options"][0]["features"]["waiting"] is False


@pytest.mark.parametrize("crafts,required", [(0, 8), (4, 6)])
def test_wave3_pole_loan_deficit_compiles_a_cable_option(monkeypatch, crafts, required):
    from orchestrator import autonomous_builder as builder

    item = "medium-electric-pole"
    loan = MallBootstrapLoan(
        original_recipe="transport-belt", target_item=item, current_recipe=item,
        step_recipe=item, target_count=required + 1, side="left",
        requester_position=(36.5, 33.5), step_baseline_finished=40, step_required_crafts=required,
    )
    monkeypatch.setitem(builder.LINE_RECIPES, item, {
        "ingredients": ("copper-cable", "steel-plate", "iron-stick"), "amounts": (2, 2, 4),
    })
    inputs = {"copper-cable": (0, 0, 0), "steel-plate": (20, 385, 0), "iron-stick": (40, 56, 0)}
    monkeypatch.setattr(builder, "_loan_machine_status", lambda *_: "item_ingredient_shortage")
    monkeypatch.setattr(builder.live_base, "loan_cell_input_supply", lambda *args: inputs[args[-2]])
    with pytest.raises(builder.ProductionPrerequisiteDeferred) as error:
        builder._report_starved_loan(SimpleNamespace(command=None), "nauvis", "player", loan,
                                    SimpleNamespace(recipe=item), loan.step_baseline_finished + crafts)
    signal = error.value
    assert signal.code == "mall_loan_input_unavailable"
    assert signal.details["crafts_done"] == crafts
    assert set(signal.details["blocked_inputs"]) == {"copper-cable"}
    result = {"ok": False, "operation": "produce", "params": {"item": item}, "code": signal.code,
              "state": signal.state, "details": signal.details}
    assert "copper-cable" in blocker_items(result)
    starter = {"ok": True, "operation": "starter", "params": {"recipe": "copper-plate"}, "code": "submitted"}
    recipes = {"copper-cable": {"ingredients": [{"name": "copper-plate"}]}}
    menu = compile_options({"needs": []}, [starter, result], recipes=recipes, stock={"copper-cable": 0})
    option = next(o for o in menu["options"] if o["option_id"] == "op.produce.copper-cable")
    assert option["features"]["prerequisite_for"] == [f"produce:{item}"]
    assert option["params"]["stock_target"] == signal.details["blocked_inputs"]["copper-cable"]
    assert any(n["need_id"] == "stock:copper-cable" and option["option_id"] in n["options"] for n in menu["needs"])
