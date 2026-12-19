# Path: tests/test_dedicated_construction_funding.py | Purpose: Regressions for explicit finite logistics demand with dedicated belt-only machines when the permanent mall outlet/kit is unfundable under opted-in funding flags.
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import mall_construction
from orchestrator.material_reservations import CompactCellClaim, MaterialReservationLedger
from orchestrator.session_config import OperationSessionConfig, use_session_config

pytestmark = pytest.mark.deterministic

SCOPE = ("nauvis", "player")
REF = (3.0, -1.0)
DEDICATED_PIPE = frozenset({(-18.5, -65.5)})
DEDICATED_STICK = frozenset({(20.5, 21.5)})
CHEST = "passive-provider-chest"
ARMED = OperationSessionConfig(dedicated_mall_batch=True, science_construction_funding=True)

# Real owned mall slots for REF=(3.0, -1.0):
#   ((35, 31), 'left') -> assembler (36.5, 32.5), requester (39.5, 32.5), provider (39.5, 31.5)
#   ((41, 36), 'left') -> assembler (42.5, 37.5), requester (45.5, 37.5), provider (45.5, 36.5)
#   ((57, 31), 'left') -> assembler (58.5, 32.5), requester (61.5, 32.5), provider (61.5, 31.5)
LENDABLE_CELLS = (
    ("copper-cable", (35, 31), "left", (36.5, 32.5)),
    ("copper-cable", (41, 36), "left", (42.5, 37.5)),
    ("transport-belt", (57, 31), "left", (58.5, 32.5)),
)
PLANNED_ALLOC = ((57, 31), "right")
UNRELATED_ALLOC = ((63, 36), "left")

RECIPES = {
    "pipe": {
        "machine": "assembling-machine-1",
        "ingredients": ["iron-plate"],
        "amounts": [1],
        "product_amount": 1,
        "craft_time": 0.5,
    },
    "iron-stick": {
        "machine": "assembling-machine-1",
        "ingredients": ["iron-plate"],
        "amounts": [1],
        "product_amount": 2,
        "craft_time": 0.5,
    },
    "copper-cable": {
        "machine": "assembling-machine-1",
        "ingredients": ["copper-plate"],
        "amounts": [1],
        "product_amount": 2,
        "craft_time": 0.5,
    },
    "transport-belt": {
        "machine": "assembling-machine-1",
        "ingredients": ["iron-gear-wheel", "iron-plate"],
        "amounts": [1, 1],
        "product_amount": 2,
        "craft_time": 0.5,
    },
    "iron-plate": {
        "machine": "stone-furnace",
        "ingredients": ["iron-ore"],
        "amounts": [1],
        "product_amount": 1,
        "craft_time": 3.2,
    },
    "copper-plate": {
        "machine": "stone-furnace",
        "ingredients": ["copper-ore"],
        "amounts": [1],
        "product_amount": 1,
        "craft_time": 3.2,
    },
    "iron-gear-wheel": {
        "machine": "assembling-machine-1",
        "ingredients": ["iron-plate"],
        "amounts": [2],
        "product_amount": 1,
        "craft_time": 0.5,
    },
}

# W4 C0-funding-s206151 d862 stock facts: 288 pipe (reserved by the sulfur source),
# 4800 iron-plate, 0 passive-provider-chest, complete hardware kit otherwise.
D862_STOCK = {
    "pipe": 288,
    "iron-plate": 4800,
    "copper-cable": 2007,
    "transport-belt": 882,
    "iron-gear-wheel": 1032,
    "assembling-machine-1": 4,
    "inserter": 30,
    "requester-chest": 6,
    "substation": 41,
    "passive-provider-chest": 0,
    "iron-stick": 2,
}


def _make_plan(item: str, target: int, *, existing=None):
    return ab._LinePlan(
        existing=existing,
        spec=RECIPES[item],
        production_target=target,
        mall_storage_limit=target,
        fill_provider=False,
        mall_request_multiplier=None,
        demand=0,
        saturated=False,
        promoted_count=None,
        promote_to_line=False,
        at_size=existing is not None,
    )


def _cell_entities(cells):
    entities = {}
    for _recipe, origin, side, machine_pos in cells:
        req = (origin[0] + 4.5, origin[1] + 1.5)
        prov = (origin[0] + 4.5, origin[1] + 1.5 + (-1.0 if side == "left" else 1.0))
        entities[machine_pos] = {"name": "assembling-machine-1"}
        entities[req] = {"name": "requester-chest"}
        entities[prov] = {"name": CHEST}
    return entities


@pytest.fixture
def world(monkeypatch, tmp_path: Path):
    for name, spec in RECIPES.items():
        monkeypatch.setitem(ab.LINE_RECIPES, name, spec)
    ledger = MaterialReservationLedger(tmp_path / "out", episode_id="w4-d862", surface="nauvis", force="player")
    state = {
        "stock": dict(D862_STOCK),
        "pending": {},
        "loans": [],
        "lendable": list(LENDABLE_CELLS),
        "dedicated": {"pipe": [(-18.5, -65.5)], "iron-stick": [(20.5, 21.5)]},
        "alloc": UNRELATED_ALLOC,
        "submitted": [],
        "placed": [],
        "emitted": [],
        "plan_existing": None,
        "built": False,
    }
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(ab, "_MALL_STOCK_GATE_FLOORS", {})
    monkeypatch.setattr(ab, "_RAISED_STOCK_GATE_FLOORS", {})
    monkeypatch.setattr(ab, "MANAGED_INTERMEDIATE_SOURCES", {})
    monkeypatch.setattr(mall_construction, "resume_for_item", lambda *_a: None)
    monkeypatch.setattr(mall_construction, "resume_managed_paired_mall", lambda *_a: None)
    monkeypatch.setattr(ab, "_ensure_chemical_ladder_predecessor", lambda *_a: None)
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a: True)
    monkeypatch.setattr(ab, "_quad_bootstrap_mall_enabled", lambda *_a, **_k: False)
    monkeypatch.setattr(ab, "_compact_allocation_options", lambda *_a: {})
    monkeypatch.setattr(ab, "_effective_mall_stock_gate", lambda *_a, requested=None, **_k: requested)
    monkeypatch.setattr(ab, "_reclaim_starved_standing_cell", lambda *_a: None)
    monkeypatch.setattr(ab, "_material_sources_and_rates", lambda *_a, **_k: ({}, {}))
    monkeypatch.setattr(ab, "_ghost_owed_shortage_targets", lambda _c, _s, _f, _stock, shortage: shortage)
    monkeypatch.setattr(ab, "_material_bill_pipeline_ready", lambda *_a, **_k: False)
    monkeypatch.setattr(ab, "_has_producer", lambda *_a, **_k: False)
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *_a: list(state["loans"]))
    monkeypatch.setattr(ab, "mall_slot_uses_shared_provider", lambda *_a, **_k: False)
    monkeypatch.setattr(ab, "_uncommissioned_paired_mall_origins", lambda: frozenset())
    monkeypatch.setattr(ab.live_base, "transferable_items", lambda *_a: dict(state["stock"]))
    monkeypatch.setattr(ab.live_base, "available_items", lambda *_a: dict(state["stock"]))
    monkeypatch.setattr(ab.live_base, "pending_construction_items", lambda *_a: dict(state["pending"]))
    monkeypatch.setattr(ab, "_fresh_compact_allocation", lambda *_a, **_k: (state["alloc"], False))
    monkeypatch.setattr(ab, "preview_mall_allocation",
                        lambda *_a, required_allocation=None, **_k: required_allocation or state["alloc"])

    def find_line(_c, _s, _f, recipe, _machine, *, include_ghosts=True, exclude_positions=frozenset()):
        positions = [pos for r, _o, _side, pos in state["lendable"] if r == recipe]
        positions.extend(state["dedicated"].get(recipe, ()))
        positions = [pos for pos in positions if pos not in exclude_positions]
        if not positions:
            return None
        return SimpleNamespace(machine_positions=tuple(positions), machine_count=len(positions),
                               working_count=len(positions), produced_count=1)

    monkeypatch.setattr(ab.live_base, "find_line", find_line)
    monkeypatch.setattr(ab.live_base, "entity_at", lambda _c, _s, pos: _cell_entities(state["lendable"]).get(pos))

    def plan_line(_c, _s, _f, item, _emit, *, stock_target=1, dedicated_positions=frozenset(), **_k):
        existing = state["plan_existing"]
        if existing is None:
            line = find_line(_c, _s, _f, item, RECIPES[item]["machine"], exclude_positions=dedicated_positions)
            existing = line
        return _make_plan(item, stock_target, existing=existing)

    monkeypatch.setattr(ab, "_plan_line", plan_line)

    def submit_loan(_c, _b, _s, _f, loan, _emit, **_k):
        state["submitted"].append(loan)
        return f"borrowed {loan.original_recipe} at {loan.machine_position} for {loan.target_item} -> {loan.target_count}"

    monkeypatch.setattr(ab, "_submit_bootstrap_loan", submit_loan)

    def build_stage(*_a, **_k):
        state["built"] = True

    monkeypatch.setattr(ab, "_build_assembled_stage", build_stage)
    return state, ledger


SULFUR = "science_source_sulfur_889e6d244f3a"
REFINERY = "chemical_refinery_and_plastic_machines"


def _declare_d862_projects(ledger: MaterialReservationLedger, stock: dict[str, int], *, alloc=UNRELATED_ALLOC):
    """Model the sulfur pipe hold and two of the four outstanding chest orders at d862."""
    ledger.declare(SULFUR, {"pipe": 386}, stock, target_item="sulfur", priority=100, hold_until_producing=True)
    ledger.declare(
        REFINERY,
        {CHEST: 1},
        stock,
        target_item="plastic-bar",
        priority=100,
        hold_until_producing=True,
    )
    cell = ledger.declare(
        "paired_mall_pipe",
        {"assembling-machine-1": 1, "inserter": 2, "iron-plate": 1, CHEST: 1, "requester-chest": 1},
        stock,
        target_item="pipe",
        priority=100,
        hold_until_producing=True,
        compact_cell=CompactCellClaim(alloc),
    )
    assert cell.state == "supply_wait"
    assert not cell.reserved.get(CHEST)
    return cell


def _order(
    state: dict,
    item: str = "pipe",
    *,
    stock_target: int = 576,
    finite: bool = True,
    dedicated_positions: frozenset = DEDICATED_PIPE,
    reuse_standing: bool = False,
    config: OperationSessionConfig = ARMED,
):
    with use_session_config(config):
        return ab.produce_to_demand(
            object(), object(), *SCOPE, item, REF, state["emitted"].append,
            stock_target=stock_target, finite=finite,
            dedicated_positions=dedicated_positions,
            reuse_standing=reuse_standing,
        )


def test_repeated_pipe_case_seeds_from_lendable_mall_cell_without_touching_dedicated_or_ledger(world):
    """W4 C0-funding-s206151 d862: dedicated belt-only pipe exists, paired_mall_pipe waits on PPC, 4800 iron free."""
    state, ledger = world
    # Put paired_mall_pipe's planned claim on the right half of (57, 31) so we also verify
    # _compact_seed_loan excludes the claimed origin (57, 31) and never borrows its companion half!
    state["alloc"] = PLANNED_ALLOC
    _declare_d862_projects(ledger, state["stock"], alloc=PLANNED_ALLOC)
    before = ledger.path.read_bytes()

    with pytest.raises(ab.ProductionPrerequisiteDeferred) as deferred:
        _order(state)

    assert deferred.value.code == "temporary_mall_batch"
    assert deferred.value.state == "supply_wait"
    assert deferred.value.details == {
        "item": "pipe",
        "target": 576,
        "unfunded_cell": {CHEST: 1},
    }
    assert len(state["submitted"]) == 1
    loan = state["submitted"][0]
    assert loan.target_item == "pipe"
    assert loan.target_count == 576
    assert loan.machine_position not in DEDICATED_PIPE
    # The claimed origin (57, 31) is fenced by _active_compact_claims, so transport-belt at (58.5, 32.5) is skipped.
    assert loan.machine_position in {(36.5, 32.5), (42.5, 37.5)}
    assert loan.original_recipe == "copper-cable"
    # Existing ledger holds and projects are completely untouched; no duplicate claim leaked.
    assert ledger.path.read_bytes() == before
    assert set(ledger.projects) == {SULFUR, REFINERY, "paired_mall_pipe"}
    assert ledger.projects[SULFUR].reserved == {"pipe": 288}
    assert not state["built"]


def test_first_call_with_dedicated_machine_seeds_without_leaking_own_claim(world):
    """Before paired_mall_<item> exists, an unfundable kit seeds a finite batch and declares no new ledger claim."""
    state, ledger = world
    ledger.declare(SULFUR, {"pipe": 386}, state["stock"], target_item="sulfur",
                   hold_until_producing=True)
    before = ledger.path.read_bytes()

    with pytest.raises(ab.ProductionPrerequisiteDeferred) as deferred:
        _order(state)

    assert deferred.value.code == "temporary_mall_batch"
    assert deferred.value.details == {"item": "pipe", "target": 576, "unfunded_cell": {CHEST: 1}}
    assert "paired_mall_pipe" not in ledger.projects
    assert ledger.path.read_bytes() == before
    assert len(state["submitted"]) == 1
    assert state["submitted"][0].machine_position not in DEDICATED_PIPE


def test_common_fix_applies_to_any_finite_dedicated_item_post_ac(world):
    """Not item-specific: post-AC iron-stick with a dedicated rail-feeding machine uses the same funding path."""
    state, ledger = world
    ledger.declare("opening_oil", {CHEST: 1}, state["stock"], target_item="plastic-bar", hold_until_producing=True)
    before = ledger.path.read_bytes()

    with pytest.raises(ab.ProductionPrerequisiteDeferred) as deferred:
        _order(state, item="iron-stick", stock_target=40, dedicated_positions=DEDICATED_STICK)

    assert deferred.value.code == "temporary_mall_batch"
    assert deferred.value.details == {"item": "iron-stick", "target": 40, "unfunded_cell": {CHEST: 1}}
    assert "paired_mall_iron-stick" not in ledger.projects
    assert ledger.path.read_bytes() == before
    assert len(state["submitted"]) == 1
    assert state["submitted"][0].target_item == "iron-stick"
    assert state["submitted"][0].machine_position not in DEDICATED_STICK


@pytest.mark.parametrize("config", [
    OperationSessionConfig(),
    OperationSessionConfig(dedicated_mall_batch=True, science_construction_funding=False),
    OperationSessionConfig(dedicated_mall_batch=False, science_construction_funding=True),
])
def test_requires_both_opted_in_funding_flags(world, config):
    state, ledger = world
    _declare_d862_projects(ledger, state["stock"])

    with pytest.raises(ab.MaterialShortage) as shortage:
        _order(state, config=config)

    assert shortage.value.stage == "paired_mall_pipe"
    assert CHEST in shortage.value.required
    assert state["submitted"] == []


@pytest.mark.parametrize("block_kind", ["foreign_hold", "pending_ghosts", "dependency_budget"])
def test_spendable_guard_prevents_stealing_from_holds_ghosts_or_budget(world, block_kind):
    """Remaining 288 pipe needs 288 spendable iron-plate; leaving only 287 must refuse the loan."""
    state, ledger = world
    _declare_d862_projects(ledger, state["stock"])
    if block_kind == "foreign_hold":
        ledger.declare("foreign_science", {"iron-plate": 4513}, state["stock"], hold_until_producing=True)
    elif block_kind == "pending_ghosts":
        state["pending"] = {"iron-plate": 4513}
    elif block_kind == "dependency_budget":
        ledger.set_dependency_budget({"iron-plate": 4513}, claimants=("other_owner",))

    with pytest.raises(ab.MaterialShortage) as shortage:
        _order(state)

    assert shortage.value.stage == "paired_mall_pipe"
    assert state["submitted"] == []
    if block_kind == "foreign_hold":
        assert ledger.projects["foreign_science"].reserved == {"iron-plate": 4513}


def test_dedicated_machine_is_never_borrowed_when_no_mall_cell_is_lendable(world):
    state, ledger = world
    state["lendable"] = []
    _declare_d862_projects(ledger, state["stock"])

    with pytest.raises(ab.MaterialShortage) as shortage:
        _order(state)

    assert shortage.value.stage == "paired_mall_pipe"
    assert state["submitted"] == []


def test_fundable_cell_kit_builds_permanent_cell_without_borrowing(world):
    """Once a free passive-provider chest exists above the refinery's hold, build the cell without a loan."""
    state, ledger = world
    state["stock"][CHEST] = 2
    _declare_d862_projects(ledger, {**state["stock"], CHEST: 0})

    _order(state)

    assert state["submitted"] == []
    assert state["built"] is True
    assert ledger.projects["paired_mall_pipe"].reserved[CHEST] == 1


def test_nonfinite_request_keeps_original_path_unchanged(world):
    state, ledger = world
    _declare_d862_projects(ledger, state["stock"])

    with pytest.raises(ab.MaterialShortage) as shortage:
        _order(state, finite=False)

    assert shortage.value.stage == "paired_mall_pipe"
    assert state["submitted"] == []


def test_standing_reuse_path_keeps_standing_behavior_unchanged(world):
    state, ledger = world
    _declare_d862_projects(ledger, state["stock"])

    with pytest.raises(ab.ProductionPrerequisiteDeferred) as deferred:
        _order(state, reuse_standing=True)

    assert deferred.value.code == "standing_mall_provider_unavailable"
    assert state["submitted"] == []


def test_dispatched_compact_cell_does_not_seed_loan(world, monkeypatch):
    """Once paired_mall_pipe has dispatch_started=True, stay on the dispatched path (never seed a loan)."""
    state, ledger = world
    cell = _declare_d862_projects(ledger, state["stock"])
    ledger.projects[cell.project_id] = replace(
        cell,
        compact_cell=replace(cell.compact_cell, dispatch_started=True),
    )
    seed_calls = []
    monkeypatch.setattr(ab, "_compact_seed_loan", lambda *a, **k: seed_calls.append(a) or "unexpected")

    with pytest.raises(ab.MaterialShortage) as shortage:
        _order(state)

    assert shortage.value.stage == "paired_mall_pipe"
    assert seed_calls == []
    assert state["submitted"] == []


def test_already_satisfied_finite_stock_does_not_borrow(world):
    """When transferable stock already meets stock_target, _compact_seed_loan does not borrow."""
    state, ledger = world
    state["stock"]["pipe"] = 576
    _declare_d862_projects(ledger, state["stock"])

    with pytest.raises(ab.MaterialShortage) as shortage:
        _order(state, stock_target=576)

    assert shortage.value.stage == "paired_mall_pipe"
    assert state["submitted"] == []


def test_existing_undersized_mall_line_keeps_existing_path(world, monkeypatch):
    """If a non-dedicated mall producer already exists (under-sized), finite_stock_target is not passed."""
    state, ledger = world
    _declare_d862_projects(ledger, state["stock"])
    state["plan_existing"] = SimpleNamespace(
        machine_positions=((42.5, 32.5),), machine_count=1, working_count=1, produced_count=1,
    )
    orig_plan = ab._plan_line

    def undersized_plan(*a, **k):
        return replace(orig_plan(*a, **k), at_size=False)

    monkeypatch.setattr(ab, "_plan_line", undersized_plan)
    monkeypatch.setattr(ab, "_refresh_mall_cell", lambda *_a, **_k: None)
    seen = []
    orig_reserve = ab._reserve_compact_mall_project

    def spy_reserve(*a, **k):
        seen.append(k.get("finite_stock_target"))
        return orig_reserve(*a, **k)

    monkeypatch.setattr(ab, "_reserve_compact_mall_project", spy_reserve)

    with pytest.raises(ab.MaterialShortage):
        _order(state)

    assert seen == [None]
    assert state["submitted"] == []
