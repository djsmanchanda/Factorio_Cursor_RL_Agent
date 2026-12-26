# Path: tests/test_pole_self_borrow_fallback.py | Purpose: Focused regressions for typed MaterialShortage power_bridge pole self-borrow fallback and its funding/protection guards.
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import mall_construction
from orchestrator.material_reservations import CompactCellClaim, MaterialReservationLedger
from orchestrator.session_config import OperationSessionConfig, use_session_config

NO_EMIT = lambda _msg: None
REF = (0.0, 0.0)
POLE = "medium-electric-pole"
ARMED = OperationSessionConfig(pole_self_borrow_fallback=True)

RECIPES = {
    POLE: {
        "machine": "assembling-machine-2",
        "ingredients": ["iron-stick", "steel-plate", "copper-cable"],
        "amounts": [4, 2, 2],
        "product_amount": 1,
        "craft_time": 0.5,
        "set_recipe": True,
    },
    "iron-stick": {
        "machine": "assembling-machine-2",
        "ingredients": ["iron-plate"],
        "amounts": [1],
        "product_amount": 2,
        "craft_time": 0.5,
        "set_recipe": True,
    },
    "copper-cable": {
        "machine": "assembling-machine-1",
        "ingredients": ["copper-plate"],
        "amounts": [1],
        "product_amount": 2,
        "craft_time": 0.5,
        "set_recipe": True,
    },
    "inserter": {
        "machine": "assembling-machine-1",
        "ingredients": ["electronic-circuit", "iron-gear-wheel", "iron-plate"],
        "amounts": [1, 1, 1],
        "product_amount": 1,
        "craft_time": 0.5,
        "set_recipe": True,
    },
    "passive-provider-chest": {
        "machine": "assembling-machine-1",
        "ingredients": ["steel-chest", "electronic-circuit", "advanced-circuit"],
        "amounts": [1, 5, 5],
        "product_amount": 1,
        "craft_time": 0.5,
        "set_recipe": True,
    },
}

# Wave 4 C0-funding-s206152 d490/d497 shape: spendable steel/sticks/cable, zero poles, affordable kit.
BASE_STOCK = {
    "assembling-machine-2": 2,
    "copper-cable": 960,
    "inserter": 32,
    "iron-plate": 620,
    "iron-stick": 26,
    "passive-provider-chest": 3,
    "requester-chest": 4,
    "steel-plate": 132,
}


def _complete_half(origin, side, position, recipe, *, machine="assembling-machine-1"):
    """Build real mall entities (machine, requester, provider) for one owned mall half."""
    ox, oy = origin
    requester_pos = (ox + 4.5, oy + 1.5)
    provider_pos = (ox + 4.5, oy + 1.5 + (-1.0 if side == "left" else 1.0))
    return {
        "recipe": recipe,
        "origin": origin,
        "side": side,
        "position": position,
        "entities": {
            tuple(position): {"name": machine, "force": "player", "recipe": recipe},
            requester_pos: {"name": "requester-chest", "force": "player"},
            provider_pos: {"name": "passive-provider-chest", "force": "player"},
        },
    }


def _setup_world(
    monkeypatch,
    tmp_path: Path,
    *,
    shortage: ab.MaterialShortage,
    transferable: dict[str, int] | None = None,
    available: dict[str, int] | None = None,
    pending: dict[str, int] | None = None,
    halves: list[dict] | None = None,
    with_standing_pole_project: bool = True,
    with_other_project: dict[str, int] | None = None,
    with_stick_claim: bool = True,
    promote_to_line: bool = False,
):
    for name, spec in RECIPES.items():
        monkeypatch.setitem(ab.LINE_RECIPES, name, spec)
    slots = ab.mall_slot_positions(REF)
    # Distinct origins: slots[0]=origin0/left, slots[2]=origin1/left, slots[4]=origin2/left, slots[6]=origin3/left.
    pole_origin, pole_side, _ = slots[0]
    core_origin, core_side, core_pos = slots[2]
    stick_origin, stick_side, stick_pos = slots[4]
    donor_origin, donor_side, donor_pos = slots[6]

    if halves is None:
        halves = [
            _complete_half(core_origin, core_side, core_pos, "passive-provider-chest"),
            _complete_half(donor_origin, donor_side, donor_pos, "inserter"),
        ]

    transfer_stock = dict(BASE_STOCK if transferable is None else transferable)
    avail_stock = dict(transfer_stock if available is None else available)
    pending_stock = dict(pending or {})

    ledger = MaterialReservationLedger(tmp_path / "out", episode_id="w4-pole", surface="nauvis", force="player")
    if with_other_project:
        ledger.declare("other_project", with_other_project, transfer_stock, hold_until_producing=True)
    pole_project = None
    if with_standing_pole_project:
        pole_project = ledger.declare(
            ab._material_project_id(POLE),
            {
                "assembling-machine-2": 1, "inserter": 2,
                "passive-provider-chest": 1, "requester-chest": 1,
                "iron-stick": 4, "steel-plate": 2, "copper-cable": 2,
            },
            transfer_stock,
            target_item=POLE,
            hold_until_producing=True,
            compact_cell=CompactCellClaim((pole_origin, pole_side), False),
        )
    if with_stick_claim:
        ledger.declare(
            ab._material_project_id("iron-stick"),
            {"assembling-machine-2": 1, "inserter": 2, "passive-provider-chest": 1, "requester-chest": 1, "iron-plate": 1},
            transfer_stock,
            target_item="iron-stick",
            hold_until_producing=True,
            compact_cell=CompactCellClaim((stick_origin, stick_side), False),
        )

    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(mall_construction, "resume_managed_paired_mall", lambda *a, **k: None)
    monkeypatch.setattr(mall_construction, "resume_for_item", lambda *a, **k: None)
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *a, **k: True)
    monkeypatch.setattr(ab, "_is_pre_core_temporary_mall_item", lambda *a, **k: False)
    monkeypatch.setattr(ab, "_is_post_ac_finite_batch_item", lambda *a, **k: False)
    monkeypatch.setattr(ab, "_StandingProducerCensus", lambda *a, **k: SimpleNamespace(count=lambda _item: 0))
    monkeypatch.setattr(ab, "_service_bootstrap_loan", lambda *a, **k: None)
    monkeypatch.setattr(ab, "_standing_mall_stock_target", lambda *a, **k: 5)
    monkeypatch.setattr(ab, "_effective_mall_stock_gate", lambda *a, **k: 5)
    monkeypatch.setattr(ab, "_refresh_mall_cell", lambda *a, **k: None)
    monkeypatch.setattr(ab, "_mineable", lambda _item: False)
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *a, **k: [])
    monkeypatch.setattr(ab, "_uncommissioned_paired_mall_origins", lambda: frozenset())
    monkeypatch.setattr(ab, "mall_slot_uses_shared_provider", lambda *a, **k: False)
    monkeypatch.setattr(
        ab, "_plan_line",
        lambda _c, _s, _f, item, *_a, **_k: SimpleNamespace(
            existing=None, desired_machines=1, machine_type=RECIPES[item]["machine"],
            recipe=item, promote_to_line=promote_to_line, at_size=False,
            spec=RECIPES[item], mall_storage_limit=5, mall_request_multiplier=None,
            fill_provider=False, shared_provider=False, demand_slot=False,
        ),
    )
    monkeypatch.setattr(
        ab, "_reserve_compact_mall_project",
        lambda _c, _s, _f, item, *_a, **_k: pole_project if item == POLE else None,
    )

    entities = {}
    lines_by_recipe: dict[str, list[tuple[float, float]]] = {}
    for half in halves:
        entities.update(half["entities"])
        lines_by_recipe.setdefault(half["recipe"], []).append(tuple(half["position"]))

    monkeypatch.setattr(ab.live_base, "transferable_items", lambda *a, **k: dict(transfer_stock))
    monkeypatch.setattr(ab.live_base, "available_items", lambda *a, **k: dict(avail_stock))
    monkeypatch.setattr(ab.live_base, "pending_construction_items", lambda *a, **k: dict(pending_stock))
    monkeypatch.setattr(ab.live_base, "entity_at", lambda _c, _s, pos: entities.get(tuple(pos)))

    def find_line(_c, _s, _f, recipe, tier, **_k):
        positions = tuple(
            pos for pos in lines_by_recipe.get(recipe, ())
            if entities[pos]["name"] == tier
        )
        if not positions:
            return None
        return SimpleNamespace(machine_count=len(positions), machine_positions=positions)

    monkeypatch.setattr(ab.live_base, "find_line", find_line)

    def fail_bridge(*_a, **_k):
        raise shortage

    monkeypatch.setattr(ab, "_build_assembled_stage", fail_bridge)

    submitted = []

    def submit_loan(_c, _b, _s, _f, loan, _emit, **_k):
        submitted.append(loan)
        return f"borrowed {loan.original_recipe} at {loan.machine_position} for {loan.target_item}={loan.target_count}"

    monkeypatch.setattr(ab, "_submit_bootstrap_loan", submit_loan)
    return SimpleNamespace(
        ledger=ledger,
        submitted=submitted,
        slots={"pole": (pole_origin, pole_side), "stick": (stick_origin, stick_side, stick_pos), "donor": (donor_origin, donor_side, donor_pos)},
    )


@pytest.mark.parametrize(("stock_target", "bridge_need"), [(1, 1), (3, 3), (5, 3), (1, 4)])
def test_typed_power_bridge_self_shortage_borrows_eligible_cell(monkeypatch, tmp_path, stock_target, bridge_need):
    shortage = ab.MaterialShortage("power_bridge", {POLE: bridge_need}, BASE_STOCK)
    world = _setup_world(
        monkeypatch, tmp_path, shortage=shortage,
        with_other_project={"steel-plate": 30},
    )
    pole_id = ab._material_project_id(POLE)
    stick_id = ab._material_project_id("iron-stick")
    before_pole_reserved = dict(world.ledger.projects[pole_id].reserved)
    before_other_reserved = dict(world.ledger.projects["other_project"].reserved)

    with use_session_config(ARMED):
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as deferred:
            ab.ensure_produced(
                SimpleNamespace(), SimpleNamespace(), "nauvis", "player", POLE,
                REF, NO_EMIT, upgrade_bootstrap=False, stock_target=stock_target,
            )

    assert deferred.value.code == "temporary_mall_batch"
    assert deferred.value.state == "supply_wait"
    assert deferred.value.details == {
        "item": POLE,
        "target": bridge_need,
        "reason": "pole_self_shortage",
        "shortage_stage": "power_bridge",
    }
    assert len(world.submitted) == 1
    loan = world.submitted[0]
    assert loan.original_recipe == "inserter"
    assert loan.target_item == POLE
    assert loan.target_count == bridge_need
    assert loan.spare_target_count == bridge_need
    assert loan.machine_position == world.slots["donor"][2]
    # Standing projects and all foreign reservations are preserved untouched.
    assert world.ledger.project_is_active(pole_id)
    assert world.ledger.projects[pole_id].reserved == before_pole_reserved
    assert world.ledger.project_is_active(stick_id)
    assert world.ledger.projects["other_project"].reserved == before_other_reserved


def test_pole_self_borrow_fallback_fences_compact_claims_and_core_producers(monkeypatch, tmp_path):
    slots = ab.mall_slot_positions(REF)
    core_origin, core_side, core_pos = slots[2]
    stick_origin, stick_side, stick_pos = slots[4]
    # Only a CORE_MALL_PRODUCERS cell and a cell on iron-stick's active compact claim origin exist.
    halves = [
        _complete_half(core_origin, core_side, core_pos, "passive-provider-chest"),
        _complete_half(stick_origin, stick_side, stick_pos, "inserter"),
    ]
    shortage = ab.MaterialShortage("power_bridge", {POLE: 1}, BASE_STOCK)
    world = _setup_world(monkeypatch, tmp_path, shortage=shortage, halves=halves)

    with use_session_config(ARMED):
        with pytest.raises(ab.MaterialShortage) as raised:
            ab.ensure_produced(
                SimpleNamespace(), SimpleNamespace(), "nauvis", "player", POLE,
                REF, NO_EMIT, upgrade_bootstrap=False, stock_target=1,
            )

    assert raised.value is shortage
    assert world.submitted == []
    assert world.ledger.project_is_active(ab._material_project_id(POLE))


@pytest.mark.parametrize("unfunded_case", [
    "insufficient_steel",
    "insufficient_sticks",
    "insufficient_cable",
    "reserved_by_other_project",
    "reserved_by_dependency_budget",
    "owed_to_pending_ghosts",
    "locked_in_requester_wip",
    "unreadable_stock",
])
def test_pole_self_borrow_fallback_no_loan_when_inputs_not_spendable(monkeypatch, tmp_path, unfunded_case):
    transferable = dict(BASE_STOCK)
    available = dict(BASE_STOCK)
    pending: dict[str, int] = {}
    other_project = None
    if unfunded_case == "insufficient_steel":
        transferable["steel-plate"] = 5  # 3 poles need 6 steel.
    elif unfunded_case == "insufficient_sticks":
        transferable["iron-stick"] = 11  # 3 poles need 12 sticks.
    elif unfunded_case == "insufficient_cable":
        transferable["copper-cable"] = 5  # 3 poles need 6 cable.
    elif unfunded_case == "reserved_by_other_project":
        other_project = {"steel-plate": 128}  # Leaves 4 steel < 6 needed.
    elif unfunded_case == "owed_to_pending_ghosts":
        pending = {"steel-plate": 128}  # Net 4 steel < 6 needed.
    elif unfunded_case == "locked_in_requester_wip":
        transferable["steel-plate"] = 0  # Available holds 132 in requesters, transferable is 0.

    shortage = ab.MaterialShortage("power_bridge", {POLE: 3}, available)
    world = _setup_world(
        monkeypatch, tmp_path, shortage=shortage,
        transferable=transferable, available=available, pending=pending,
        with_other_project=other_project,
    )
    if unfunded_case == "reserved_by_dependency_budget":
        world.ledger.set_dependency_budget({"steel-plate": 128}, claimants=("unrelated_budget_owner",))
    if unfunded_case == "unreadable_stock":
        def fail_telemetry(*_a, **_k):
            raise ab.live_base.TelemetryError("rcon timeout")

        monkeypatch.setattr(ab.live_base, "transferable_items", fail_telemetry)

    with use_session_config(ARMED):
        with pytest.raises(ab.MaterialShortage) as raised:
            ab.ensure_produced(
                SimpleNamespace(), SimpleNamespace(), "nauvis", "player", POLE,
                REF, NO_EMIT, upgrade_bootstrap=False, stock_target=3,
            )

    assert raised.value is shortage
    assert world.submitted == []
    assert world.ledger.project_is_active(ab._material_project_id(POLE))
    if other_project:
        assert world.ledger.projects["other_project"].reserved == other_project


def test_pole_self_borrow_fallback_disabled_by_default(monkeypatch, tmp_path):
    shortage = ab.MaterialShortage("power_bridge", {POLE: 3}, BASE_STOCK)
    world = _setup_world(monkeypatch, tmp_path, shortage=shortage)

    with use_session_config(OperationSessionConfig(pole_self_borrow_fallback=False)):
        with pytest.raises(ab.MaterialShortage) as raised:
            ab.ensure_produced(
                SimpleNamespace(), SimpleNamespace(), "nauvis", "player", POLE,
                REF, NO_EMIT, upgrade_bootstrap=False, stock_target=3,
            )

    assert raised.value is shortage
    assert world.submitted == []


@pytest.mark.parametrize("case", [
    "wrong_stage",
    "other_item_short",
    "not_actually_short",
    "other_target_item",
    "upgrade_bootstrap",
    "dedicated_positions",
    "promote_to_line",
])
def test_pole_self_borrow_fallback_ignores_unrelated_cases(monkeypatch, tmp_path, case):
    item = POLE
    upgrade_bootstrap = False
    dedicated_positions = None
    promote_to_line = False
    if case == "wrong_stage":
        shortage = ab.MaterialShortage("paired_mall_iron-stick", {POLE: 1}, BASE_STOCK)
    elif case == "other_item_short":
        shortage = ab.MaterialShortage("power_bridge", {"substation": 2}, BASE_STOCK)
    elif case == "not_actually_short":
        # String representation mentions medium-electric-pole, yet available >= required.
        shortage = ab.MaterialShortage("power_bridge", {POLE: 2}, {**BASE_STOCK, POLE: 2})
    elif case == "other_target_item":
        item = "iron-stick"
        shortage = ab.MaterialShortage("power_bridge", {POLE: 1}, BASE_STOCK)
    elif case == "upgrade_bootstrap":
        upgrade_bootstrap = True
        shortage = ab.MaterialShortage("power_bridge", {POLE: 1}, BASE_STOCK)
    elif case == "dedicated_positions":
        dedicated_positions = ((10.0, 10.0),)
        shortage = ab.MaterialShortage("power_bridge", {POLE: 1}, BASE_STOCK)
    elif case == "promote_to_line":
        promote_to_line = True
        shortage = ab.MaterialShortage("power_bridge", {POLE: 1}, BASE_STOCK)
    else:
        raise AssertionError(case)

    world = _setup_world(monkeypatch, tmp_path, shortage=shortage, promote_to_line=promote_to_line)

    with use_session_config(ARMED):
        with pytest.raises(ab.MaterialShortage) as raised:
            ab.ensure_produced(
                SimpleNamespace(), SimpleNamespace(), "nauvis", "player", item,
                REF, NO_EMIT, upgrade_bootstrap=upgrade_bootstrap,
                dedicated_positions=dedicated_positions, stock_target=1,
            )

    assert raised.value is shortage
    assert world.submitted == []


def test_pole_self_borrow_fallback_protects_sole_anchor_unless_heavily_stocked(monkeypatch, tmp_path):
    slots = ab.mall_slot_positions(REF)
    cable_origin, cable_side, cable_pos = slots[6]
    halves = [_complete_half(cable_origin, cable_side, cable_pos, "copper-cable")]

    # 3 poles need 6 cable (funded), but protected_lender_stock = 4 * 3 = 12 protects the sole cable anchor.
    low_cable = {**BASE_STOCK, "copper-cable": 6}
    low_shortage = ab.MaterialShortage("power_bridge", {POLE: 3}, low_cable)
    low_world = _setup_world(
        monkeypatch, tmp_path / "low", shortage=low_shortage,
        transferable=low_cable, available=low_cable, halves=halves,
    )
    with use_session_config(ARMED):
        with pytest.raises(ab.MaterialShortage) as raised:
            ab.ensure_produced(
                SimpleNamespace(), SimpleNamespace(), "nauvis", "player", POLE,
                REF, NO_EMIT, upgrade_bootstrap=False, stock_target=3,
            )
    assert raised.value is low_shortage
    assert low_world.submitted == []

    # With 960 cable (>= 12), the sole cable anchor is stocked enough to carry the 3-pole batch.
    high_shortage = ab.MaterialShortage("power_bridge", {POLE: 3}, BASE_STOCK)
    high_world = _setup_world(
        monkeypatch, tmp_path / "high", shortage=high_shortage, halves=halves,
    )
    with use_session_config(ARMED):
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as deferred:
            ab.ensure_produced(
                SimpleNamespace(), SimpleNamespace(), "nauvis", "player", POLE,
                REF, NO_EMIT, upgrade_bootstrap=False, stock_target=3,
            )
    assert deferred.value.code == "temporary_mall_batch"
    assert len(high_world.submitted) == 1
    assert high_world.submitted[0].original_recipe == "copper-cable"
    assert high_world.submitted[0].target_count == 3


def test_pole_self_borrow_fallback_works_without_active_ledger(monkeypatch, tmp_path):
    shortage = ab.MaterialShortage("power_bridge", {POLE: 1}, BASE_STOCK)
    world = _setup_world(
        monkeypatch, tmp_path, shortage=shortage,
        with_standing_pole_project=False, with_stick_claim=False,
    )
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", None)

    with use_session_config(ARMED):
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as deferred:
            ab.ensure_produced(
                SimpleNamespace(), SimpleNamespace(), "nauvis", "player", POLE,
                REF, NO_EMIT, upgrade_bootstrap=False, stock_target=1,
            )

    assert deferred.value.code == "temporary_mall_batch"
    assert deferred.value.details["target"] == 1
    assert len(world.submitted) == 1
    assert world.submitted[0].original_recipe == "inserter"


@pytest.mark.parametrize("field", ["surface", "force"])
def test_loan_refuses_mismatched_ledger_scope(monkeypatch, tmp_path, field):
    shortage = ab.MaterialShortage("power_bridge", {POLE: 1}, BASE_STOCK)
    world = _setup_world(monkeypatch, tmp_path, shortage=shortage)
    monkeypatch.setattr(world.ledger, field, "different")
    with use_session_config(ARMED), pytest.raises(ab.MaterialShortage) as refused:
        ab.ensure_produced(
            SimpleNamespace(), SimpleNamespace(), "nauvis", "player", POLE,
            REF, NO_EMIT, upgrade_bootstrap=False, stock_target=1,
        )
    assert refused.value is shortage
    assert not world.submitted
