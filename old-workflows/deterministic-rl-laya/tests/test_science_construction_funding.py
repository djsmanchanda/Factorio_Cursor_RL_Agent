# Path: tests/test_science_construction_funding.py | Purpose: Regressions for ops_science_construction_funding: an unfundable standing-cell kit seeds a finite batch, a scope-verified input-exhausted loan yields its half, and a held-input batch names its restock target.
from pathlib import Path

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator.mall_bootstrap import MallBootstrapLoan
from orchestrator.material_reservations import MaterialReservationLedger
from orchestrator.session_config import OperationSessionConfig, use_session_config

LHI = "long-handed-inserter"
ARMED = OperationSessionConfig(science_construction_funding=True)
RECIPES = {
    LHI: {"machine": "assembling-machine-1", "ingredients": ["inserter", "iron-gear-wheel", "iron-plate"],
          "amounts": [1, 1, 1], "product_amount": 1, "craft_time": 0.5},
    "steel-chest": {"machine": "assembling-machine-1", "ingredients": ["steel-plate"], "amounts": [8],
                    "product_amount": 1, "craft_time": 0.5},
    "medium-electric-pole": {"machine": "assembling-machine-1",
                             "ingredients": ["iron-stick", "steel-plate", "copper-plate"], "amounts": [4, 2, 2],
                             "product_amount": 1, "craft_time": 0.5},
    "transport-belt": {"machine": "assembling-machine-1", "ingredients": ["iron-gear-wheel", "iron-plate"],
                       "amounts": [1, 1], "product_amount": 2, "craft_time": 0.5},
    "inserter": {"machine": "assembling-machine-1",
                 "ingredients": ["electronic-circuit", "iron-gear-wheel", "iron-plate"], "amounts": [1, 1, 1],
                 "product_amount": 1, "craft_time": 0.5},
    "iron-plate": {"machine": "stone-furnace", "ingredients": ["iron-ore"], "amounts": [1],
                   "product_amount": 1, "craft_time": 3.2},
}
# Wave 2 C0-research-s206152 #705: inputs stocked, no steel, one passive-provider chest held elsewhere.
STOCK = {"inserter": 22, "iron-gear-wheel": 738, "iron-plate": 4838, "assembling-machine-1": 11,
         "requester-chest": 6, "substation": 39, "passive-provider-chest": 1, "steel-chest": 5}


# The native scoped row of the duplicate steel-chest loan at its retained baseline (wave3/funding-verified.log).
EMPTY = {"aggregate": 0, "transferable": 0, "source_free": 0, "requester": 0, "assembler_input": 0, "feeding": 0,
         "incoming": 0, "reachable": 0, "assembler_output": 0, "output_hand": 0, "provider": 0}


def loan(lender, target, step, baseline, *, proposed=False, unit=3190, x=36.5):
    return MallBootstrapLoan(original_recipe=lender, target_item=target, target_count=7, side="left",
                             requester_position=(x, 33.5), current_recipe=step, step_recipe=step,
                             step_baseline_finished=baseline, step_required_crafts=2, proposed=proposed,
                             machine_unit=unit, requester_unit=unit + 5 if unit else None)


@pytest.fixture
def world(monkeypatch, tmp_path: Path):
    for item, spec in RECIPES.items():
        monkeypatch.setitem(ab.LINE_RECIPES, item, spec)
    ledger = MaterialReservationLedger(tmp_path / "out", episode_id="w2", surface="nauvis", force="player")
    ledger.declare("ppc_ladder", {"passive-provider-chest": 1}, STOCK, hold_until_producing=True)
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(ab.live_base, "transferable_items", lambda *_a: dict(STOCK))
    monkeypatch.setattr(ab.live_base, "pending_construction_items", lambda *_a: {})
    state = {"loans": [], "finished": {}, "restored": [], "starts": [], "free": False, "cell": {}}
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *_a: list(state["loans"]))

    def observe(_c, _s, _f, cell, counter, items):
        held = next(held for held in state["loans"] if held.machine_position == cell.machine)
        live = {"unit": held.machine_unit, "status": "item_ingredient_shortage", "crafting": False, "rows": {},
                **state["cell"].get(held.target_item, {})}
        finished = state["finished"][held.target_item]
        if cell.machine_unit != live["unit"]:
            raise ab.live_base.LoanCellScopeRefused({"reason": "machine_identity_changed", "tick": 681252})
        if counter != finished:
            raise ab.live_base.LoanCellScopeRefused(
                {"reason": "craft_counter_changed", "tick": 681252, "products_finished": finished})
        return {"tick": 681252, "machine_unit": live["unit"], "requester_unit": cell.requester_unit,
                "provider_unit": 3193, "products_finished": counter, "groups": [cell.group],
                "status": live["status"], "crafting": live["crafting"],
                "items": {name: {**EMPTY, **live["rows"].get(name, {})} for name in items}}

    monkeypatch.setattr(ab.live_base, "observe_loan_cell", observe)

    def restore(*args, **kwargs):
        assert kwargs["require_identity_guard"] is True
        state["restored"].append(args[4].target_item)
        state["loans"].remove(args[4])
        state["free"] = True

    def start(*args, **kwargs):
        state["starts"].append((args[4], args[5], kwargs.get("seed_only")))
        return f"borrowed a half for {args[4]}" if state["free"] else None

    monkeypatch.setattr(ab, "_restore_bootstrap_loan", restore)
    monkeypatch.setattr(ab, "_start_bootstrap_loan", start)
    return state, ledger


def seed(target=3):
    return ab._compact_seed_loan(object(), object(), "nauvis", "player", LHI, target, (0, 0), lambda _m: None)


def test_exhausted_duplicate_step_loan_yields_its_half_to_a_stocked_batch(world):
    state, _ledger = world
    ppc = loan("iron-gear-wheel", "passive-provider-chest", "steel-chest", 3415)
    chest = loan("copper-cable", "steel-chest", "steel-chest", 1218, unit=3623, x=48.5)
    pole = loan("electronic-circuit", "medium-electric-pole", "medium-electric-pole", 644, unit=3314, x=60.5)
    belts = loan("iron-gear-wheel", "transport-belt", "transport-belt", 90, unit=3400, x=72.5)
    state["loans"] = [pole, belts, ppc, chest]
    state["finished"] = {"passive-provider-chest": 3415, "steel-chest": 1218, "medium-electric-pole": 644,
                         "transport-belt": 90}

    assert seed() is None  # Default off: no free half, nothing yields.
    assert state["restored"] == [] and len(state["starts"]) == 1

    with use_session_config(ARMED):
        assert seed() == f"borrowed a half for {LHI}"
    # The duplicate steel-chest step yields before the lone steel-starved pole; belts have stock.
    assert state["restored"] == ["passive-provider-chest"]
    assert state["starts"][-1] == (LHI, 3, True)
    assert state["loans"] == [pole, belts, chest]


CELL_CHANGES = {
    "crafting": {"crafting": True},
    "working": {"status": "working"},
    "unit_changed": {"unit": 9999},
    "delivered": {"rows": {"steel-plate": {"requester": 8}}},
    "feeding": {"rows": {"steel-plate": {"feeding": 1}}},
    "in_assembler": {"rows": {"steel-plate": {"assembler_input": 8}}},
    "incoming": {"rows": {"steel-plate": {"incoming": 8}}},
    "incoming_unknown": {"rows": {"steel-plate": {"incoming": None}}},
    "reachable": {"rows": {"steel-plate": {"reachable": 4}}},
}


@pytest.mark.parametrize("change", ["progress", "proposed", "stocked", "unfunded_waiter", "no_units",
                                    *CELL_CHANGES])
def test_live_or_unproven_loans_keep_their_half(world, monkeypatch, change):
    state, _ledger = world
    chest = loan("copper-cable", "steel-chest", "steel-chest", 1218, proposed=change == "proposed",
                 unit=None if change == "no_units" else 3623)
    state["loans"] = [chest]
    state["finished"] = {"steel-chest": 1219 if change == "progress" else 1218}
    state["cell"] = {"steel-chest": CELL_CHANGES.get(change, {})}
    stock = {**STOCK, **({"steel-plate": 3} if change == "stocked" else {}),
             **({"inserter": 0} if change == "unfunded_waiter" else {})}
    monkeypatch.setattr(ab.live_base, "transferable_items", lambda *_a: dict(stock))
    with use_session_config(ARMED):
        assert seed() is None
    assert state["restored"] == []


def reserve(monkeypatch, *, seeded, target=3, placing=True):
    plan = ab._LinePlan(
        existing=None, spec=RECIPES[LHI], production_target=5, mall_storage_limit=5,
        fill_provider=False, mall_request_multiplier=None, demand=0,
        saturated=False, promoted_count=None, promote_to_line=False, at_size=False,
    )
    calls = []
    monkeypatch.setattr(ab, "_quad_bootstrap_mall_enabled", lambda *_a, **_k: False)
    monkeypatch.setattr(ab, "_compact_allocation_options", lambda *_a: {})
    monkeypatch.setattr(ab, "_fresh_compact_allocation", lambda *_a, **_k: (((32.0, 62.0), "left"), False))
    if seeded is not None:
        monkeypatch.setattr(ab, "_compact_seed_loan",
                            lambda *a, **k: calls.append((a[4], a[5])) or ("seeded" if seeded else None))

    class Placed(Exception):
        pass

    def place(*_a, **_k):
        raise Placed

    if placing:
        monkeypatch.setattr(ab, "_material_sources_and_rates", place)
    try:
        ab._reserve_compact_mall_project(object(), "nauvis", "player", LHI, plan, 5, lambda _m: None,
                                         bridge=object(), reference_point=(0.0, 0.0), finite_stock_target=target)
    except Placed:
        return calls, "placed"
    except (ab.ProductionPrerequisiteDeferred, ab.MaterialShortage) as deferred:
        return calls, deferred
    raise AssertionError("expected a placement or a deferral")


def test_unfundable_cell_kit_seeds_a_finite_batch_and_keeps_ledger_holds(world, monkeypatch):
    _state, ledger = world
    calls, outcome = reserve(monkeypatch, seeded=True)
    assert (calls, outcome) == ([], "placed")  # Default off: the half is placed and later fails.

    with use_session_config(ARMED):
        calls, outcome = reserve(monkeypatch, seeded=True)
    assert calls == [(LHI, 3)]
    assert outcome.code == "temporary_mall_batch"
    assert outcome.details == {"item": LHI, "target": 3, "unfunded_cell": {"passive-provider-chest": 1}}
    assert ledger.projects["ppc_ladder"].reserved == {"passive-provider-chest": 1}
    assert ab._material_project_id(LHI) not in ledger.projects

    with use_session_config(ARMED):  # No legal half or yield: placement proceeds as before.
        calls, outcome = reserve(monkeypatch, seeded=False)
    assert calls == [(LHI, 3)] and outcome == "placed"


def test_fundable_cell_kit_is_placed_without_a_loan(world, monkeypatch):
    _state, ledger = world
    ledger.fail("ppc_ladder")
    with use_session_config(ARMED):
        calls, outcome = reserve(monkeypatch, seeded=True)
    assert (calls, outcome) == ([], "placed")


def kit_wait(monkeypatch):
    """Let placement declare the permanent cell and report its kit wait: no free passive-provider chest."""
    stock = {**STOCK, "passive-provider-chest": 0}
    monkeypatch.setattr(ab.live_base, "transferable_items", lambda *_a: dict(stock))
    monkeypatch.setattr(ab, "preview_mall_allocation", lambda *_a, **_k: ((32.0, 62.0), "left"))  # A retry.
    monkeypatch.setattr(ab, "_material_sources_and_rates", lambda *_a, **_k: ({}, {}))
    monkeypatch.setattr(ab, "_ghost_owed_shortage_targets", lambda _c, _s, _f, _stock, shortage: shortage)
    monkeypatch.setattr(ab, "_material_bill_pipeline_ready", lambda *_a, **_k: False)


def test_held_inputs_name_a_restock_target_beside_the_unfunded_kit(world, monkeypatch):
    """Wave 2 #705: 22 inserters, none spendable for the seed; the mall must make more before retry."""
    _state, ledger = world
    ledger.declare("unfunded_quad", {"inserter": 30}, STOCK, hold_until_producing=True)
    kit_wait(monkeypatch)
    with use_session_config(ARMED):
        _calls, shortage = reserve(monkeypatch, seeded=None, target=6, placing=False)
    assert isinstance(shortage, ab.MaterialShortage)
    held = ledger.stock_targets()["inserter"]  # Both cells at full funding, before this batch.
    own = ledger.projects[shortage.stage].required["inserter"]
    # Every other hold in full plus six for the batch; the kit wait keeps its passive-provider chest.
    assert shortage.required["inserter"] == held - own + 6 > held
    assert shortage.required["passive-provider-chest"] == 2
    assert ledger.projects["unfunded_quad"].required == {"inserter": 30}
    assert set(ledger.projects) == {"ppc_ladder", "unfunded_quad", shortage.stage}  # No batch hold.

    with use_session_config(OperationSessionConfig()):  # Default off: the kit wait alone names no inserters.
        _calls, plain = reserve(monkeypatch, seeded=None, target=6, placing=False)
    assert plain.required == {"passive-provider-chest": 2}


def test_a_noncraftable_short_input_names_no_restock_target(world, monkeypatch):
    _state, ledger = world
    ledger.declare("plates", {"iron-plate": STOCK["iron-plate"]}, STOCK, hold_until_producing=True)
    kit_wait(monkeypatch)
    with use_session_config(ARMED):
        _calls, shortage = reserve(monkeypatch, seeded=None, target=6, placing=False)
    # Only the kit's own first-craft plate wait; plates are no mall restock for the batch.
    assert shortage.required == {"passive-provider-chest": 2, "iron-plate": ledger.stock_targets()["iron-plate"]}
