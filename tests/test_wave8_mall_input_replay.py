# Path: tests/test_wave8_mall_input_replay.py | Purpose: Replay Wave 8 requester and loan-dispatch failures.

from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder


SURFACE, FORCE = "nauvis", "player"
CABLE = "copper-cable"


def _pole_loan(original, requester, counter):
    return builder.MallBootstrapLoan(
        original_recipe=original, target_item="medium-electric-pole",
        current_recipe="medium-electric-pole", step_recipe="medium-electric-pole",
        target_count=10, side="left", requester_position=requester,
        step_baseline_finished=counter, step_required_crafts=1,
    )


def _mock_transfer(monkeypatch, stock):
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", None)
    monkeypatch.setattr(builder.live_base, "transferable_items", lambda *_: {CABLE: stock})
    monkeypatch.setattr(builder.live_base, "pending_construction_items", lambda *_: {})
    transfers = []

    def deliver(client, surface, force, cell, counter, item, per_craft, limit, floor, *,
                across_networks, fill_request=False):
        transfers.append((cell, counter, item, per_craft, limit, floor))
        assert across_networks
        assert fill_request == (counter is None)
        return per_craft

    monkeypatch.setattr(builder.live_base, "deliver_loan_input", deliver)
    return transfers


def test_s99602_zero_reachable_and_incoming_recovers_one_pole_craft(monkeypatch):
    loan = _pole_loan("transport-belt", (36.5, 45.5), 3024)
    monkeypatch.setitem(builder.LINE_RECIPES, loan.step_recipe, {
        "ingredients": (CABLE, "iron-stick", "steel-plate"), "amounts": (2, 4, 2),
    })
    monkeypatch.setattr(builder, "_loan_machine_status", lambda *_: "item_ingredient_shortage")
    monkeypatch.setattr(builder.live_base, "loan_cell_input_supply",
                        lambda *args: (0, 0, 0) if args[-2] == CABLE else (8, 100, 0))
    # Replay a transferable source among the 16,033 units observed on the surface.
    transfers = _mock_transfer(monkeypatch, stock=16033)
    builder._report_starved_loan(
        SimpleNamespace(command=None), SURFACE, FORCE, loan, SimpleNamespace(recipe=loan.step_recipe),
        3024, emit=lambda _: None,
    )
    cell, counter, item, per_craft, limit, floor = transfers.pop()
    assert (cell.machine, cell.requester, cell.group) == ((33.5, 45.5), (36.5, 45.5), loan.live_group)
    assert (counter, item, per_craft, limit, floor) == (3024, CABLE, 2, 16033, 0)


@pytest.mark.parametrize("stock", [5362, 25030, 10206], ids=["wave8", "wave9-sequential", "wave9-shared"])
def test_standing_circuit_repair_targets_its_own_requester(monkeypatch, stock):
    client = SimpleNamespace(command=None)
    position, provider = (39.5, 33.5), (36.5, 34.5)
    recipe = "electronic-circuit"
    transfers = _mock_transfer(monkeypatch, stock=stock)
    existing = SimpleNamespace(machine_count=1, working_count=0, machine_positions=[position],
                               output_position=provider)
    monkeypatch.setattr(builder.live_base, "entity_statuses",
                        lambda *_: {position: "item_ingredient_shortage"})
    monkeypatch.setattr(builder.live_base, "nearest_pole_on_other_network", lambda *_: None)
    monkeypatch.setattr(builder, "_existing_stage_chests", lambda *_: [])
    monkeypatch.setattr(builder, "bring_stage_up", lambda *a, **kw: None)
    monkeypatch.setattr(builder, "owned_starved_stage_rows", lambda *_: [])
    monkeypatch.setattr(builder, "mall_cell_needs_rebuild", lambda *_: False)
    monkeypatch.setattr(builder.live_base, "machine_input_shortages", lambda *_: {CABLE: 3})
    monkeypatch.setattr(builder.live_base, "mall_gate_survey", lambda *a, **kw: [
        {"recipe": recipe, "entity": "assembling-machine-1", "unit_number": 7, "requesters": [
            {"position": (42.5, 33.5), "unit_number": 18, "groups": ["mall:iron-stick:left"]},
            {"position": (36.5, 33.5), "unit_number": 19, "groups": ["mall:electronic-circuit:right"]},
        ]},
    ])

    with pytest.raises(builder.ProductionPrerequisiteDeferred) as error:
        builder._repair_stalled_line(
            client, object(), SURFACE, FORCE, recipe, (0, 0), lambda _: None,
            SimpleNamespace(existing=existing), mall_provider=provider, upgrade_bootstrap=False,
        )
    assert error.value.code == "existing_line_input_delivery_wait"
    assert error.value.details["delivered_inputs"] == {CABLE: 3}
    cell, counter, item, per_craft, limit, floor = transfers.pop()
    assert (cell.machine, cell.requester, cell.requester_unit) == (position, (36.5, 33.5), 19)
    assert (counter, item, per_craft, limit, floor) == (None, CABLE, 3, stock, 0)


def test_s99605_pole_loan_does_not_intercept_explicit_supplier_or_unrelated_production(monkeypatch):
    loan = _pole_loan(CABLE, (36.5, 33.5), 2052)
    monkeypatch.setattr(builder, "active_bootstrap_loans", lambda *_: [loan])
    monkeypatch.setattr(builder.session_semantics, "in_operation_session", lambda: True)
    submitted = []

    def service(*args, **kwargs):
        submitted.append(args[4].target_item)
        return "serviced pole loan"

    monkeypatch.setattr(builder, "_submit_bootstrap_loan", service)
    for item in (CABLE, "inserter", "rail"):
        assert builder._service_bootstrap_loan(object(), object(), SURFACE, FORCE, item, (0, 0), print) is None
    assert submitted == []
    assert builder._service_bootstrap_loan(
        object(), object(), SURFACE, FORCE, loan.target_item, (0, 0), print,
    ) == "serviced pole loan"
    assert submitted == ["medium-electric-pole"]
