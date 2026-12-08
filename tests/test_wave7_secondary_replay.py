# Path: tests/test_wave7_secondary_replay.py | Purpose: Replay Wave 7's borrowed circuit cell and dry transport-belt row.
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder
from orchestrator import dedicated_science as science
from orchestrator import science_feedstocks
from orchestrator.mall_bootstrap import parse_bootstrap_loan_record
from orchestrator.work_state import WorkStateSignal


def test_produce_services_the_loan_that_owns_its_only_circuit_cell(monkeypatch):
    # s99605 decision 286, and the previously acknowledged lab loan's requester tag.
    item = "electronic-circuit"
    position = (33.5, 63.5)
    loan = parse_bootstrap_loan_record(
        "mall-bootstrap:v4:electronic-circuit:lab:1:1:left:electronic-circuit:16:12:6:6:-"
        "|36.5|63.5|electronic-circuit|-|active"
    )
    assert loan.machine_position == position
    plan = SimpleNamespace(existing=SimpleNamespace(
        machine_positions=(position,), working_count=0, output_position=(36.5, 62.5),
    ))
    monkeypatch.setattr(builder, "MANAGED_INTERMEDIATE_SOURCES", {})
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", None)
    monkeypatch.setattr(builder, "_ensure_chemical_ladder_predecessor", lambda *_: None)
    monkeypatch.setattr(builder, "_is_pre_core_temporary_mall_item", lambda *_: False)
    monkeypatch.setattr(builder, "_is_post_ac_finite_batch_item", lambda *_, **__: False)
    monkeypatch.setattr(builder, "_effective_mall_stock_gate", lambda *_, **__: 18)
    monkeypatch.setattr(builder, "_MALL_STOCK_GATE_FLOORS", {})
    monkeypatch.setattr(builder, "_RAISED_STOCK_GATE_FLOORS", {})
    monkeypatch.setattr(builder, "_plan_line", lambda *_, **__: plan)
    monkeypatch.setattr(builder, "active_bootstrap_loans", lambda *_: (loan,))
    client = SimpleNamespace(command=lambda *_: pytest.fail("unexpected live command"))
    bridge = object()
    reference = (3.0, -1.0)
    monkeypatch.setattr(
        builder, "_refresh_mall_cell", lambda *_, **__: pytest.fail("standing gate would overwrite the loan gate"),
    )

    def service(received_client, received_bridge, surface, force, owner, emit, *, reference_point):
        assert (received_client, received_bridge, surface, force) == (client, bridge, "nauvis", "player")
        assert (owner, owner.requester_position, reference_point) == (loan, (36.5, 63.5), reference)
        return "lab loan advanced"

    monkeypatch.setattr(builder, "_submit_bootstrap_loan", service)
    with pytest.raises(builder.ProductionPrerequisiteDeferred) as error:
        builder.produce_to_demand(
            client, bridge, "nauvis", "player", item, reference, lambda _: None,
            stock_target=6,
        )
    assert error.value.code == "temporary_mall_batch"
    assert error.value.details == {"item": item, "target": 6, "loan_target": "lab"}


def test_green_science_reports_the_dry_plate_inlet_of_its_belt_prerequisite(tmp_path, monkeypatch):
    # seq_shared-s204110 decision 236 at tick 832725. Only relative packet
    # capacity and the transport belt row's native flow are needed to replay.
    def row(sources, ports):
        return {"sources": sources, "ports": ports, "packets": [{"count": 1}]}

    gear_source = [27.5, 3.5, "south"]
    gear_outlet = [-8.5, 53.5, "west"]
    plate_source = [29.5, 5.5, "south"]
    belt_outlet = [-24.5, 79.5, "west"]
    rows = {
        "copper-cable": row({"copper-plate": [69.5, 22.5, "east"]}, {"electronic-circuit": [73.5, 31.5, "west"]}),
        "electronic-circuit": row(
            {"copper-cable": [73.5, 31.5, "west"], "iron-plate": [27.5, 1.5, "east"]},
            {"inserter": [75.5, 46.5, "south"]},
        ),
        "iron-gear-wheel": row(
            {"iron-plate": gear_source}, {"transport-belt": gear_outlet, "inserter": [-6.5, 54.5, "south"]},
        ),
        "inserter": row(
            {"electronic-circuit": [75.5, 46.5, "south"], "iron-gear-wheel": [-6.5, 54.5, "south"],
             "iron-plate": [29.5, 3.5, "east"]},
            {"logistic-science-pack": [68.5, 74.5, "west"]},
        ),
        "transport-belt": row(
            {"iron-gear-wheel": gear_outlet, "iron-plate": plate_source}, {"logistic-science-pack": belt_outlet},
        ),
    }

    def endpoint(x, y, *, items=0, free=2):
        return {"position": [x, y], "status": "working", "items": items, "free_belt_entries": free}

    def inlet(input_items, belt_items):
        return {
            "input": input_items, "required": 1, "missing": int(input_items == 0),
            "belt": endpoint(-22.5, 73.5, items=belt_items, free=1),
            "inserter": {"position": [-22.5, 74.5], "status": "waiting_for_source_items"},
        }

    flow = {
        "machines": [{
            "position": [-22.5, 76.5], "status": "item_ingredient_shortage",
            "crafts": 0, "crafting_progress": 0, "output_insertable": 100, "output_items": 0,
            "inlets": {"iron-gear-wheel": inlet(4, 4), "iron-plate": inlet(0, 0)},
        }],
        "sources": {"iron-gear-wheel": endpoint(*gear_outlet[:2]), "iron-plate": endpoint(*plate_source[:2])},
        "outlets": {"logistic-science-pack": endpoint(*belt_outlet[:2])},
    }
    catalog = Path(__file__).parent / "fixtures/player_recipe_catalog.json"
    messages = []
    session = SimpleNamespace(
        client=object(), bridge=SimpleNamespace(export_recipe_catalog=lambda **_: catalog),
        script_output=tmp_path, episode_id="replay", reference_point=(3, -1),
        emit=messages.append, shared_science_feedstocks_enabled=True,
    )
    monkeypatch.setattr(science, "install_catalog_line_recipes", lambda *_: None)
    monkeypatch.setattr(science, "install_catalog_machines", lambda *_: None)
    monkeypatch.setattr(science, "_load", lambda *_: {"rows": rows})
    monkeypatch.setattr(science, "_reconcile", lambda *_: None)
    monkeypatch.setattr(science, "_build_packet", lambda *_: pytest.fail("unexpected packet construction"))

    def ensure_feedstock(*args, source_key, shared):
        assert shared
        return tuple(rows[source_key]["sources"][args[4]])

    monkeypatch.setattr(science_feedstocks, "ensure_science_feedstock", ensure_feedstock)

    def observe(_session, _row, item):
        if item in rows and item != "transport-belt":
            return {"reason": "verified", "crafts": 4}
        assert item == "transport-belt"
        return {"reason": "first_craft", "crafts": 0, "flow": flow}

    monkeypatch.setattr(science, "_observe", observe)
    with pytest.raises(WorkStateSignal) as error:
        science.advance_science_line(session, item="logistic-science-pack")
    assert error.value.code == "dedicated_science_first_craft"
    assert error.value.state == "supply_wait"
    assert error.value.details == {"item": "transport-belt", "position": None, "flow": flow}
    assert "dry_inlets=['iron-plate']" in messages[-1]
