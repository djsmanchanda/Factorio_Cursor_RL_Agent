# Path: tests/test_plate_prep_fairness.py
# Purpose: Prove every unprepped plate gets a turn, so one that keeps yielding on materials cannot starve the others out of a whole run.

from __future__ import annotations

from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder
from orchestrator.baseline_production import BASELINE_PLATES
from orchestrator.parts_mall import MaterialShortage
from tests.support.run_loop import run_passes


def test_every_plate_is_rechecked_after_mall_targets_change(monkeypatch) -> None:
    """A completed baseline must still grow when later work raises demand.

    Iterating the full pair lets iron and copper each react to a changed mall
    bill (taking only the head is what starved copper on 2026-08-03).
    """
    offered: list[tuple[str, dict[str, int]]] = []

    def no_plate_work(*args):
        offered.append((args[4], dict(args[7])))
        return False

    def mall_raises_a_pipe_bill(*args, **_kwargs):
        args[6]["pipe"] = 685
        return None

    run_passes(
        monkeypatch, passes=2,
        _prep_plate_extraction=no_plate_work, _serve_ready_pass=mall_raises_a_pipe_bill,
    )

    assert offered == [
        *((plate, {}) for plate in BASELINE_PLATES),
        *((plate, {"pipe": 685}) for plate in BASELINE_PLATES),
    ]


@pytest.mark.parametrize("spender", BASELINE_PLATES)
def test_the_pass_is_spent_by_whichever_plate_did_work(monkeypatch, spender: str) -> None:
    record = run_passes(
        monkeypatch, passes=2, _prep_plate_extraction=lambda *args: args[4] == spender,
    )

    offered = list(BASELINE_PLATES[:BASELINE_PLATES.index(spender) + 1])
    for pass_number in (1, 2):
        assert record.plates(pass_number) == offered
        assert "_serve_ready_pass" not in record.steps(pass_number)


def test_both_plates_are_still_in_the_prep_set() -> None:
    assert set(BASELINE_PLATES) == {"iron-plate", "copper-plate"}


def test_a_yielding_plate_does_not_mark_itself_prepped(monkeypatch) -> None:
    """Otherwise it would be skipped for the rest of the run rather than
    retried once the mall has built its drills."""
    line = SimpleNamespace(machine_count=1, machine_positions=())
    monkeypatch.setattr(builder.live_base, "available_items", lambda *_a: {})
    monkeypatch.setattr(builder.live_base, "find_line", lambda *_a: line)
    monkeypatch.setattr(builder, "demand_adjusted_plate_draw", lambda *_a: {"iron-plate": 7.5})
    monkeypatch.setattr(builder, "_electric_furnace_producer_started", lambda *_a: True)
    monkeypatch.setattr(builder, "_bootstrap_state", lambda *_a: None)
    monkeypatch.setattr(builder, "construction_supply_chain_is_scheduled", lambda *_a: True)
    bill = {"electric-mining-drill": 14}

    def short_of_drills(*_args, **_kwargs):
        raise MaterialShortage("iron-plate mine", bill, {"electric-mining-drill": 8})

    monkeypatch.setattr(builder, "build_mining_stage", short_of_drills)
    prepped: set[str] = set()
    mall_targets: dict[str, int] = {}
    pending: dict[str, dict[str, int]] = {}
    args = (
        object(), object(), "nauvis", "player", "iron-plate", prepped, {},
        mall_targets, (0.0, 0.0), lambda _message: None,
    )

    assert builder._prep_plate_extraction(*args, pending_materials=pending) is False
    assert "iron-plate" not in prepped
    assert mall_targets == bill
    assert pending == {"iron-plate": bill}

    # Once the mall delivers, the same plate is offered again and builds.
    builds: list[str] = []
    monkeypatch.setattr(
        builder, "build_mining_stage", lambda *a, **_k: builds.append(a[4]),
    )
    assert builder._prep_plate_extraction(*args, pending_materials=pending) is True
    assert builds == ["iron-plate"]
    assert pending == {}
