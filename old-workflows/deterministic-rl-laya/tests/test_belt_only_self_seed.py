# Path: tests/test_belt_only_self_seed.py | Purpose: A finite order whose only producer is a confirmed belt-only dedicated row seeds the cell's own missing hardware (W7 s206152 d1237-1280).
from __future__ import annotations

from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import dedicated_science
from orchestrator.session_config import OperationSessionConfig
from tests.test_dedicated_construction_funding import ARMED, CHEST, RECIPES, _order, world  # noqa: F401

pytestmark = pytest.mark.deterministic

ITEM = "inserter"
ROW = (("assembling-machine-2", (30.5, -40.5)), ("assembling-machine-2", (33.5, -40.5)))
DEDICATED = frozenset(pos for _, pos in ROW)
TARGET = 8


@pytest.fixture
def w7(world, monkeypatch):
    """W7 control s206152: 6 inserters all committed elsewhere, no standing mall producer, belt-only row.

    Live, the scheduled-supply check counted the belt-only row as backing, so the
    unchanged path reported PIPELINE READY and placed the unfunded cell.
    """
    state, ledger = world
    monkeypatch.setattr(ab, "_material_bill_pipeline_ready", lambda *_a, **_k: True)
    monkeypatch.setitem(ab.LINE_RECIPES, ITEM, {
        "machine": "assembling-machine-1", "ingredients": ["electronic-circuit", "iron-gear-wheel", "iron-plate"],
        "amounts": [1, 1, 1], "product_amount": 1, "craft_time": 0.5,
    })
    monkeypatch.setitem(RECIPES, ITEM, ab.LINE_RECIPES[ITEM])
    state["stock"].update({ITEM: 6, "electronic-circuit": 50, CHEST: 4})
    state["dedicated"][ITEM] = list(DEDICATED)
    belts = {"value": frozenset(ROW)}
    monkeypatch.setattr(dedicated_science, "belt_only_machines",
                        lambda _session, item: belts["value"] if item == ITEM else frozenset())
    ledger.declare("other_commitments", {ITEM: 6}, state["stock"], priority=100, hold_until_producing=True)
    return state, ledger, belts


def _assert_unchanged_path(state, ledger):
    """No loan; the cell is declared and placed as before, and the earlier holds stay whole."""
    assert state["submitted"] == []
    assert state["built"] is True
    assert ledger.projects["other_commitments"].reserved == {ITEM: 6}
    assert not ledger.projects[f"paired_mall_{ITEM}"].reserved.get(ITEM)


def _w7_order(state, **kwargs):
    return _order(state, ITEM, stock_target=TARGET, dedicated_positions=DEDICATED, **kwargs)


def test_belt_only_self_shortage_seeds_finite_order_and_keeps_holds(w7):
    state, ledger, _ = w7
    before = ledger.path.read_bytes()

    with pytest.raises(ab.ProductionPrerequisiteDeferred) as deferred:
        _w7_order(state)

    assert deferred.value.code == "temporary_mall_batch"
    assert deferred.value.details == {"item": ITEM, "target": TARGET, "unfunded_cell": {ITEM: 2},
                                      "reason": "belt_only_self_shortage"}
    loan, = state["submitted"]
    assert (loan.target_item, loan.target_count) == (ITEM, TARGET)
    assert loan.machine_position not in DEDICATED and loan.original_recipe != ITEM
    assert ledger.path.read_bytes() == before
    assert set(ledger.projects) == {"other_commitments"}
    assert ledger.projects["other_commitments"].reserved == {ITEM: 6}
    assert not state["built"]


@pytest.mark.parametrize("row", [
    frozenset(),  # a mixed or provider row is not belt-only
    frozenset(ROW[:1]),  # one dedicated position is not confirmed belt-only
])
def test_unconfirmed_belt_only_row_keeps_original_path(w7, row):
    state, ledger, belts = w7
    belts["value"] = row

    _w7_order(state)

    _assert_unchanged_path(state, ledger)


def test_standing_mall_provider_keeps_original_path(w7, monkeypatch):
    state, ledger, _ = w7
    monkeypatch.setattr(ab, "_refresh_mall_cell", lambda *_a, **_k: (60.5, 10.5))

    _w7_order(state)

    _assert_unchanged_path(state, ledger)


def test_requires_construction_funding_flag(w7):
    state, ledger, _ = w7

    _w7_order(state, config=OperationSessionConfig(dedicated_mall_batch=True))

    _assert_unchanged_path(state, ledger)


def test_spendable_own_hardware_builds_cell_without_loan(w7):
    state, ledger, _ = w7
    state["stock"][ITEM] = 8

    _w7_order(state)

    assert state["submitted"] == []
    assert state["built"] is True
    assert ledger.projects[f"paired_mall_{ITEM}"].reserved[ITEM] == 2


def test_dedicated_row_is_never_borrowed_without_a_lendable_mall_cell(w7):
    state, ledger, _ = w7
    state["lendable"] = []

    _w7_order(state)

    _assert_unchanged_path(state, ledger)


def test_helper_rejects_unreadable_ownership_record(monkeypatch):
    def unreadable(*_a):
        raise ValueError("bad record")

    monkeypatch.setattr(dedicated_science, "belt_only_machines", unreadable)
    assert not ab._confirmed_belt_only_row(SimpleNamespace(), ITEM, DEDICATED)
    assert not ab._confirmed_belt_only_row(None, ITEM, DEDICATED)
