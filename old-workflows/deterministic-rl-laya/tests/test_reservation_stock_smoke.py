# Path: tests/test_reservation_stock_smoke.py | Purpose: Verify reservation liveness and real-stock funding at the construction boundary.

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder
from orchestrator import construction_coverage, stage_chemical
from orchestrator.construction_stock import MallReserve, mall_reserve
from orchestrator.mall_builder import compact_mall_project_bill
from orchestrator.material_reservations import (
    MaterialReservationLedger, active_material_ledger, set_active_material_ledger,
)
from orchestrator.parts_mall import MaterialShortage, add_demands


def _ledger(tmp_path: Path) -> MaterialReservationLedger:
    return MaterialReservationLedger(
        tmp_path / "script-output" / "factorio_cursor_rl",
        episode_id="smoke", surface="nauvis", force="player",
    )


def _reserved_total(ledger: MaterialReservationLedger, item: str) -> int:
    return sum(
        project.reserved.get(item, 0)
        for project in ledger.projects.values()
        if ledger.project_is_active(project.project_id)
    )


def test_material_shortage_is_a_typed_supply_wait_not_a_failure() -> None:
    shortage = MaterialShortage("cell", {"inserter": 4}, {"inserter": 1})

    assert (shortage.code, shortage.state, shortage.classification) == (
        "material_shortage", "supply_wait", "intended_difficulty",
    )
    targets = {"inserter": 10}
    add_demands(targets, shortage)
    add_demands(targets, MaterialShortage("other", {"pipe": 3}, {}))
    # Demand routing keeps the largest bill; it never lowers a queued target.
    assert targets == {"inserter": 10, "pipe": 3}


def test_competing_bills_never_double_book_scarce_stock(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    stock = {"passive-provider-chest": 3}
    first = ledger.declare("first", {"passive-provider-chest": 2}, stock)
    ledger.declare("second", {"passive-provider-chest": 2}, stock)

    assert _reserved_total(ledger, "passive-provider-chest") <= 3
    assert ledger.projects[first.project_id].state == "ready"
    assert ledger.projects["second"].state == "supply_wait"
    assert ledger.shortage_targets("second", stock) == {"passive-provider-chest": 4}


def test_higher_priority_bill_wins_regardless_of_declaration_order(
    tmp_path: Path,
) -> None:
    ledger = _ledger(tmp_path)
    stock = {"passive-provider-chest": 1}
    ledger.declare("low", {"passive-provider-chest": 1}, stock, priority=10)
    ledger.declare("high", {"passive-provider-chest": 1}, stock, priority=100)

    assert ledger.projects["high"].state == "ready"
    assert ledger.projects["low"].state == "supply_wait"
    assert _reserved_total(ledger, "passive-provider-chest") == 1


def test_held_construction_keeps_its_bill_ahead_of_new_priority(
    tmp_path: Path,
) -> None:
    ledger = _ledger(tmp_path)
    stock = {"pipe": 5}
    ledger.declare("building", {"pipe": 5}, stock, priority=10, hold_until_producing=True)
    ledger.mark_constructing("building", stock)
    ledger.declare("urgent", {"pipe": 5}, stock, priority=1000)

    assert ledger.projects["building"].reserved == {"pipe": 5}
    assert ledger.projects["urgent"].state == "supply_wait"


def test_unheld_construction_bill_is_released_once_submitted(tmp_path: Path) -> None:
    """Bots consume an ordinary ghost bill; holding it would double-book."""
    ledger = _ledger(tmp_path)
    stock = {"pipe": 5}
    ledger.declare("ghosts", {"pipe": 5}, stock)
    ledger.mark_constructing("ghosts", stock)

    assert not ledger.project_is_active("ghosts")
    assert ledger.allocatable_stock(stock, claimant="next") == {"pipe": 5}


@pytest.mark.parametrize("release", ["complete", "fail"])
def test_finished_project_releases_its_reservation_to_the_next_bill(
    tmp_path: Path, release: str,
) -> None:
    ledger = _ledger(tmp_path)
    stock = {"inserter": 2}
    ledger.declare("holder", {"inserter": 2}, stock, hold_until_producing=True)
    ledger.declare("waiting", {"inserter": 2}, stock)
    assert ledger.projects["waiting"].state == "supply_wait"

    getattr(ledger, release)("holder")

    assert ledger.shortage_targets("waiting", stock) == {}
    assert ledger.projects["waiting"].state == "ready"
    assert ledger.projects["holder"].reserved == {}
    assert ledger.stock_targets() == {"inserter": 2}


def test_reservations_survive_a_controller_restart(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    stock = {"pipe": 4}
    ledger.declare(
        "packet", {"pipe": 4}, stock, priority=70, target_item="pipe",
        hold_until_producing=True,
    )
    ledger.mark_constructing("packet", stock)

    reloaded = _ledger(tmp_path)

    assert reloaded.projects["packet"].state == "constructing"
    assert reloaded.projects["packet"].reserved == {"pipe": 4}
    assert reloaded.projects["packet"].priority == 70
    assert reloaded.revision == ledger.revision


def test_a_transaction_spends_its_own_reservation_but_not_anothers(
    tmp_path: Path,
) -> None:
    ledger = _ledger(tmp_path)
    stock = {"medium-electric-pole": 6}
    ledger.declare("mine", {"medium-electric-pole": 4}, stock)
    ledger.declare("refinery", {"medium-electric-pole": 2}, stock)

    assert ledger.allocatable_stock(stock, claimant="mine") == {"medium-electric-pole": 4}
    assert ledger.allocatable_stock(
        stock, claimants=("mine", "refinery"),
    ) == {"medium-electric-pole": 6}
    assert ledger.allocatable_stock(stock, claimant="unrelated") == {"medium-electric-pole": 0}


def test_affordability_defers_on_stock_reserved_by_another_project(
    tmp_path: Path, monkeypatch,
) -> None:
    ledger = _ledger(tmp_path)
    stock = {"passive-provider-chest": 2}
    ledger.declare("producer", {"passive-provider-chest": 2}, stock, hold_until_producing=True)
    monkeypatch.setattr(construction_coverage.live_base, "available_items", lambda *_a: stock)
    monkeypatch.setattr(construction_coverage.live_base, "transferable_items", lambda *_a: stock)
    plan = {"phases": [{"actions": [
        {"action_type": "place_ghost", "entity": "passive-provider-chest"},
    ]}]}
    previous = active_material_ledger()
    set_active_material_ledger(ledger)
    try:
        with pytest.raises(MaterialShortage) as raised:
            construction_coverage.assert_affordable(
                object(), "nauvis", "player", plan, "newcomer", lambda _m: None,
            )
    finally:
        set_active_material_ledger(previous)

    # The deferral asks the mall for the newcomer's bill on top of the hold.
    assert raised.value.required == {"passive-provider-chest": 3}
    assert ledger.projects["producer"].reserved == {"passive-provider-chest": 2}


def _reserve_paired_mall_cell(
    monkeypatch, ledger: MaterialReservationLedger, item: str, stock: dict[str, int],
) -> str:
    """Declare one paired mall cell through the production reservation path."""
    spec = builder.LINE_RECIPES[item]
    plan = builder._LinePlan(
        existing=None, spec=spec, production_target=5, mall_storage_limit=5,
        fill_provider=False, mall_request_multiplier=None, demand=0,
        saturated=False, promoted_count=None, promote_to_line=False, at_size=False,
    )
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(builder.live_base, "transferable_items", lambda *_a: dict(stock))
    builder._reserve_compact_mall_project(
        object(), "nauvis", "player", item, plan, 5, lambda _m: None,
    )
    return builder._material_project_id(item)


def test_chemical_packets_outrank_paired_mall_cells_for_the_last_chest(
    tmp_path: Path, monkeypatch,
) -> None:
    """Live s95034: sulfur machines queued behind the chemical-science mall
    cell and deadlocked on one passive-provider chest."""
    item = "electronic-circuit"
    stock = compact_mall_project_bill(
        item, stock_target=5, stock_gate_target=5, fill_chest=False,
        request_multiplier_override=None, side="left", shared_provider=False,
        machine_name=builder.LINE_RECIPES[item]["machine"], include_substation=True,
    )
    assert stock["passive-provider-chest"] == 1
    ledger = _ledger(tmp_path)
    mall = _reserve_paired_mall_cell(monkeypatch, ledger, item, stock)
    assert ledger.projects[mall].state == "ready"

    submitted: list[int] = []
    monkeypatch.setattr(
        stage_chemical.live_base, "transferable_items",
        lambda *_a: {"passive-provider-chest": 1},
    )
    monkeypatch.setattr(
        stage_chemical, "construction_supply_chain_is_scheduled", lambda *_a: True,
    )
    monkeypatch.setattr(
        stage_chemical, "_submit",
        lambda *_a, reservation_priority=50, **_k: submitted.append(reservation_priority),
    )
    packet = {"phases": [{"name": "m", "actions": [{
        "action_type": "place_ghost", "entity": "passive-provider-chest",
        "position": {"x": 0.5, "y": 0.5},
    }]}]}
    stage_chemical._submit_oil_cell_packets(
        object(), object(), "nauvis", "player",
        [("chemical_sulfur_machines", packet)], lambda _m: None,
    )
    assert len(submitted) == 1
    ledger.declare(
        "chemical_sulfur_machines", {"passive-provider-chest": 1}, stock,
        priority=submitted[0],
    )

    assert ledger.projects["chemical_sulfur_machines"].state == "ready"
    assert ledger.projects[mall].state == "supply_wait"
    assert ledger.projects[mall].reserved.get("passive-provider-chest", 0) == 0


def test_producing_mall_cell_releases_its_bill_but_an_idle_one_holds(
    tmp_path: Path, monkeypatch,
) -> None:
    ledger = _ledger(tmp_path)
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", ledger)
    stock = {"passive-provider-chest": 2}
    for item in ("copper-cable", "iron-gear-wheel"):
        ledger.declare(
            f"paired_mall_{item}", {"passive-provider-chest": 1}, stock,
            target_item=item, hold_until_producing=True,
        )
        ledger.mark_constructing(f"paired_mall_{item}", stock)
    working = {"copper-cable": 1, "iron-gear-wheel": 0}
    monkeypatch.setattr(
        builder.live_base, "find_line",
        lambda _c, _s, _f, recipe, _m, **_k: builder.live_base.LineState(
            recipe=recipe, machine_count=1, working_count=working[recipe],
            output_position=None,
        ),
    )

    builder.complete_producing_material_projects(object(), "nauvis", "player", lambda _m: None)

    assert ledger.projects["paired_mall_copper-cable"].state == "completed"
    assert ledger.projects["paired_mall_iron-gear-wheel"].state == "constructing"
    assert ledger.allocatable_stock(stock, claimant="next") == {"passive-provider-chest": 1}


def test_bootstrap_reserve_is_gated_until_the_base_matures() -> None:
    stacks = {"transport-belt": 200}
    scarce = mall_reserve("transport-belt", 250, stack_sizes=stacks)
    mature = mall_reserve("transport-belt", 250, stack_sizes=stacks, mature=True)

    assert scarce.gate_target is not None
    assert scarce.gate_target >= 250 and scarce.storage_count >= scarce.gate_target
    assert not scarce.fill_chest
    assert mature == MallReserve(None, 250, None, fill_chest=True)


def test_live_reserve_lifts_its_stock_gate_after_an_assembler_three_producer(
    monkeypatch,
) -> None:
    monkeypatch.setattr(builder, "_metal_starter_transition_complete", lambda *_a: False)
    monkeypatch.setattr(builder, "_startup_mall_item_cap", lambda *_a: None)
    producers: dict[str, bool] = {"assembling-machine-3": False}
    monkeypatch.setattr(
        builder, "_has_producer", lambda _c, _s, _f, item: producers.get(item, False),
    )

    gated = builder.mall_reserve_for(object(), "nauvis", "player", "transport-belt", 250)
    producers["assembling-machine-3"] = True
    lifted = builder.mall_reserve_for(object(), "nauvis", "player", "transport-belt", 250)

    assert gated.gate_target is not None and not gated.fill_chest
    assert lifted.gate_target is None and lifted.fill_chest


def test_additive_ghosts_cannot_bypass_another_projects_reserve(
    tmp_path: Path, monkeypatch,
) -> None:
    ledger = _ledger(tmp_path)
    stock = {"medium-electric-pole": 2}
    ledger.declare("steel-seed", stock, stock, priority=100)
    monkeypatch.setattr(construction_coverage, "active_material_ledger", lambda: ledger)
    monkeypatch.setattr(construction_coverage.live_base, "transferable_items", lambda *_a: stock)
    monkeypatch.setattr(construction_coverage, "_reservation_supply_estimates", lambda *_a: ({}, {}))
    monkeypatch.setattr(construction_coverage, "clear_plan_clutter", lambda *_a: None)
    bridge = SimpleNamespace(build_layout=lambda *_a: pytest.fail("reserved poles were exposed to bots"))
    plan = {"phases": [{"actions": [{
        "action_type": "place_ghost", "entity": "medium-electric-pole",
        "position": {"x": 10.5, "y": 0.5},
    }]}]}

    with pytest.raises(MaterialShortage):
        construction_coverage._submit(
            object(), bridge, "nauvis", plan, "foundation", lambda _m: None,
            allow_unfunded_ghosts=True,
        )
