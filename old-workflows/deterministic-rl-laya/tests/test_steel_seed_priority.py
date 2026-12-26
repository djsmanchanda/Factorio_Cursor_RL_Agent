# Path: tests/test_steel_seed_priority.py | Purpose: Recover a first steel outlet blocked by an undispatched duplicate mall cell.
from dataclasses import replace
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, construction_coverage, live_base
from orchestrator.material_reservations import CompactCellClaim, MaterialReservationLedger, plan_material_bill
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners.steel_bootstrap import steel_seed
from training.laya_clean_runner import ROOT
from training.laya_variants import apply, load_variant

pytestmark = pytest.mark.deterministic
CHEST = "passive-provider-chest"
POLE = "medium-electric-pole"
GEAR = "iron-gear-wheel"
MALL = "paired_mall_" + GEAR
STEEL = "conversion_steel-plate"
PLASTIC = ab._PLASTIC_OUTPUT_PACKET
SCOPE = ("nauvis", "player")


def test_steel_priority_is_one_session_setting():
    variants = ROOT / "docs/rl/laya_variants"
    control, policy, runtime = apply(load_variant(variants / "ops-science-order-queue.json"))
    assert apply(load_variant(variants / "ops-steel-seed-priority.json")) == (
        replace(control, ops_steel_seed_priority=True), policy, runtime)
    session = DeterministicSession.__new__(DeterministicSession)
    assert not session.config.steel_seed_priority and not control.ops_steel_seed_priority
    session.steel_seed_priority_enabled = True
    assert session.config.steel_seed_priority
    priority, _, _ = apply(load_variant(variants / "ops-steel-seed-priority.json"))
    assert not priority.ops_steel_seed_direct_mining and not session.config.steel_seed_direct_mining
    assert apply(load_variant(variants / "ops-steel-seed-direct-mining.json")) == (
        replace(priority, ops_steel_seed_direct_mining=True), policy, runtime)
    direct = replace(priority, ops_steel_seed_direct_mining=True)
    assert not direct.ops_dedicated_mall_batch and not session.config.dedicated_mall_batch
    assert apply(load_variant(variants / "ops-steel-seed-finite.json")) == (
        replace(direct, ops_dedicated_mall_batch=True), policy, runtime)


@pytest.fixture
def opening(tmp_path, monkeypatch):
    """C0-control-s99615 d166. The first gear half ran. Its proposed expansion had the older sequence."""
    def load():
        return MaterialReservationLedger(tmp_path / "script-output", episode_id="trial", surface="nauvis", force="player")

    ledger = load()
    plan = steel_seed((0.5, 0.5), "east", mined=True)
    bill = plan_material_bill(plan)
    stock = {**bill, CHEST: 2, "requester-chest": 1, "assembling-machine-1": 1,
             "inserter": 4, "iron-plate": 200, GEAR: 328}
    ledger.declare(PLASTIC, {CHEST: 1}, stock, target_item="plastic-bar", priority=100)
    ledger.declare(MALL, {CHEST: 1, "assembling-machine-1": 1, "requester-chest": 1, "iron-plate": 2, "inserter": 2},
                   stock, target_item=GEAR, priority=100, hold_until_producing=True, first_craft={"iron-plate": 2},
                   compact_cell=CompactCellClaim(((32, 62), "left")))
    ledger.declare(STEEL, {POLE: 2}, stock, target_item="steel-plate", priority=100)
    data = SimpleNamespace(stock=stock, pending={}, plan=plan, ledger=ledger, load=load, bill=bill,
                           line=live_base.LineState(GEAR, 1, 1, None, ((33.5, 33.5),)), loans=(), provider=(36.5, 32.5))
    monkeypatch.setattr(construction_coverage, "active_material_ledger", lambda: ledger)
    monkeypatch.setattr(live_base, "transferable_items", lambda *_: dict(stock))
    monkeypatch.setattr(live_base, "plan_construction_status", lambda *_: {"remaining": bill, "unplaced": bill})
    monkeypatch.setattr(live_base, "pending_construction_items", lambda *_, **kw: data.pending)
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *_: data.loans)
    monkeypatch.setattr(ab, "_paired_mall_provider", lambda *_: data.provider)

    def line(*_, include_ghosts, exclude_positions):
        assert not include_ghosts
        if data.line and not set(data.line.machine_positions) <= exclude_positions:
            return data.line

    monkeypatch.setattr(live_base, "find_line", line)
    client = SimpleNamespace(command=None)

    def preflight():
        construction_coverage.assert_affordable(client, *SCOPE, plan, "compact_steel_seed_preflight",
                                                lambda _: None, reservation_claimants=(STEEL,))

    with use_session_config(OperationSessionConfig(dependency_depth_reservations=True, steel_seed_priority=True)):
        with pytest.raises(ab.MaterialShortage) as error:
            preflight()
        assert error.value.details["material_allocation"][CHEST] == {
            "plan_required": 1, "allocatable": 0, "transferable": 2, "foreign_pending": 0,
            "foreign_reservations": {PLASTIC: 1, MALL: 1}}
        data.fund = lambda: ab._fund_steel_before_expansion(client, *SCOPE, ledger, plan, error.value, lambda _: None)
        data.preflight = preflight
        data.reserve = lambda released, reused=False: ab._reserve_compact_steel(
            client, *SCOPE, ledger, plan, lambda _: None, released=released, reused=reused)
        yield data


@pytest.mark.parametrize("released", [False, True])
def test_steel_priority_survives_iron_retirement(opening, released):
    d = opening
    with use_session_config(OperationSessionConfig(dependency_depth_reservations=True)):
        with pytest.raises(ab.MaterialShortage) as control:
            d.reserve(released)
    assert control.value.stage == (STEEL if released else "compact_steel_seed_preflight")
    d.reserve(released)
    assert d.ledger.projects[STEEL].reserved == d.bill
    assert d.ledger.projects[PLASTIC].reserved == {CHEST: 1}
    assert d.ledger.projects[MALL].state == "supply_wait"


def test_previously_saved_seed_cannot_preempt_another_order(opening):
    before = opening.ledger.path.read_bytes()
    with pytest.raises(ab.MaterialShortage):
        opening.reserve(False, reused=True)
    assert opening.ledger.path.read_bytes() == before


def test_ready_seed_can_build_and_the_deferred_cell_resumes_after_replenishment(opening):
    d = opening
    mall = d.ledger.projects[MALL]
    assert d.fund()
    d.preflight()
    loaded = d.load()
    assert loaded.projects == d.ledger.projects
    assert loaded.projects[STEEL].reserved == d.bill
    assert loaded.projects[PLASTIC].reserved == {CHEST: 1}
    deferred = loaded.projects[MALL]
    assert deferred.state == "supply_wait" and deferred.compact_cell == mall.compact_cell
    assert deferred.first_craft == mall.first_craft and deferred.full_bill == mall.full_bill
    assert deferred.reserved == {k: v for k, v in mall.reserved.items() if k != CHEST}
    assert not d.fund()
    loaded.mark_constructing(STEEL, d.stock)
    d.stock[CHEST] -= 1
    assert loaded.shortage_targets(MALL, d.stock) == {CHEST: 2}
    d.stock[CHEST] += 1
    assert not loaded.shortage_targets(MALL, d.stock) and loaded.projects[MALL].state == "ready"


@pytest.mark.parametrize("case", ["loan", "no_machine", "no_stock", "no_outlet", "unproven", "pending",
                                  "missing_furnace", "committed", "dispatched", "demand_slot", "installed",
                                  "other_owner", "new_chest", "other_shortage"])
def test_no_reordering_without_proof_and_exact_funding(opening, monkeypatch, case):
    d = opening
    ledger = d.ledger
    mall = ledger.projects[MALL]
    if case == "loan":
        d.loans = [SimpleNamespace(machine_position=(33.5, 33.5))]
    elif case == "no_machine":
        d.line = None
    elif case == "no_stock":
        d.stock[GEAR] = 0
    elif case == "no_outlet":
        d.provider = None
    elif case == "unproven":
        d.line = replace(d.line, working_count=0)
    elif case == "pending":
        d.pending[CHEST] = 1
    elif case == "missing_furnace":
        d.stock["electric-furnace"] -= 1
    elif case == "committed":
        ledger.mark_constructing(MALL, d.stock)
    elif case in {"dispatched", "demand_slot"}:
        claim = replace(mall.compact_cell, dispatch_started=case == "dispatched", demand_slot=case == "demand_slot")
        ledger.projects[MALL] = replace(mall, compact_cell=claim)
    elif case == "installed":
        monkeypatch.setattr(live_base, "plan_construction_status", lambda *_: {"unplaced": {}})
    elif case == "other_owner":
        ledger.declare("other", {"electric-furnace": 1}, d.stock, priority=50)
    elif case == "new_chest":
        d.stock[CHEST] += 1
    elif case == "other_shortage":
        d.stock["inserter"] -= 1
    snapshot = ledger.path.read_bytes(), ledger.revision, dict(ledger.projects)
    assert not d.fund()
    assert snapshot == (ledger.path.read_bytes(), ledger.revision, ledger.projects)


def test_failed_save_cannot_partially_yield_a_reservation(opening, monkeypatch):
    d = opening
    before = d.ledger.path.read_bytes(), d.ledger.revision, dict(d.ledger.projects)
    def fail():
        raise OSError("no space")
    monkeypatch.setattr(d.ledger, "_save", fail)
    with pytest.raises(OSError, match="no space"):
        d.fund()
    assert before == (d.ledger.path.read_bytes(), d.ledger.revision, d.ledger.projects)


def test_extra_drill_and_furnace_must_be_free_before_preferring_a_separate_source(opening, monkeypatch):
    d = opening
    belt = steel_seed((12.5, 8.5), "east")
    earlier = d.ledger.path.read_bytes()
    reserved = {(9, 4)}
    sites = []
    def candidate(*args, reserved_tiles):
        sites.append(reserved_tiles)
        return d.plan

    monkeypatch.setattr(ab, "_mined_steel_seed_candidate", candidate)
    def select():
        return ab._prefer_mined_steel(object(), *SCOPE, d.ledger, (0, 0), reserved, belt, lambda _: None)

    assert select() is belt and not sites
    with use_session_config(OperationSessionConfig(steel_seed_direct_mining=True, steel_seed_priority=True)):
        assert select() is d.plan and sites == [reserved]
        # A transient gap common to both plans must not force the belt site.
        d.pending["inserter"] = 2
        assert select() is d.plan
        with pytest.raises(ab.MaterialShortage):
            d.reserve(False)
        d.pending.clear()
        d.pending["electric-mining-drill"] = 1
        assert select() is belt
        d.pending.clear()
        d.stock["electric-furnace"] -= 1
        assert select() is belt
        d.stock["electric-furnace"] += 1
        assert d.ledger.path.read_bytes() == earlier
        d.ledger.declare("mine", {"electric-mining-drill": 1}, d.stock)
        assert select() is belt
        d.ledger.complete("mine")
        monkeypatch.setattr(ab, "_mined_steel_seed_candidate", lambda *a, **kw: None)
        assert select() is belt


def test_duplicate_survey_sites_share_one_read_covering_both_pole_sides(monkeypatch):
    origin = (20.5, -2.5)
    sites = [live_base.DirectPlateStarter(origin, "east", side) for side in (1, -1)]
    monkeypatch.setattr(live_base, "direct_plate_starter_sites", lambda *a, **kw: sites)
    reads = []

    def occupied(client, surface, start, end):
        reads.append((start, end))
        return {(21, -1)}

    monkeypatch.setattr(live_base, "occupied_tiles", occupied)
    with use_session_config(OperationSessionConfig(steel_seed_direct_mining=True)):
        chosen = ab._mined_steel_seed_candidate(None, *SCOPE, origin)
        assert chosen == steel_seed(origin, "east", mined=True, pole_side=-1)
        assert reads == [((19.5, -5.5), (31.5, 0.5))]
        reads.clear()
        assert ab._mined_steel_seed_candidate(None, *SCOPE, origin, reserved_tiles={(27, -5)}) is None
        assert len(reads) == 1


def test_finite_order_for_a_belt_product_can_borrow_without_spending_the_last_outlet(tmp_path, monkeypatch):
    """guided8 d242. A pole order needs 40 sticks. The dedicated machine feeds rail."""
    from orchestrator import mall_construction

    ledger = MaterialReservationLedger(tmp_path / "script-output", episode_id="trial", surface="nauvis", force="player")
    stock = {CHEST: 1, "iron-plate": 140}
    ledger.declare(PLASTIC, {CHEST: 1}, stock, target_item="plastic-bar", priority=100)
    item = "iron-stick"
    cell = ledger.declare("paired_mall_iron-stick", {CHEST: 1, "iron-plate": 1}, stock,
                          priority=100, target_item=item, first_craft={"iron-plate": 1},
                          compact_cell=CompactCellClaim(((43, 62), "left")))
    assert cell.state == "supply_wait" and ledger.projects[PLASTIC].reserved == {CHEST: 1}
    before = ledger.path.read_bytes()
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(ab, "_MALL_STOCK_GATE_FLOORS", {})
    monkeypatch.setattr(ab, "MANAGED_INTERMEDIATE_SOURCES", {})
    monkeypatch.setattr(mall_construction, "resume_for_item", lambda *a: None)
    monkeypatch.setattr(mall_construction, "resume_managed_paired_mall", lambda *a: None)
    monkeypatch.setattr(ab, "_ensure_chemical_ladder_predecessor", lambda *a: None)
    monkeypatch.setattr(ab, "_service_bootstrap_loan", lambda *a, **kw: None)
    monkeypatch.setattr(ab, "_effective_mall_stock_gate", lambda *a, **kw: 40)
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *a: False)
    monkeypatch.setattr(ab, "_reclaim_starved_standing_cell", lambda *a: None)
    monkeypatch.setattr(ab, "_plan_line", lambda *a, **kw: SimpleNamespace(existing=None))
    attempts = []

    def batch(*args, reuse_only):
        attempts.append((args[4], args[5], reuse_only))
        return True

    def original(*args, **kwargs):
        raise ab.MaterialShortage(cell.project_id, {CHEST: 2}, stock)

    monkeypatch.setattr(ab, "_rationed_mall_batch", batch)
    monkeypatch.setattr(ab, "_refresh_mall_cell", original)

    def order(enabled=True, finite=True):
        with use_session_config(OperationSessionConfig(dedicated_mall_batch=enabled)):
            ab.ensure_produced(object(), object(), *SCOPE, item, (0, 0), lambda _: None,
                               stock_target=40, stock_gate_target=40, upgrade_bootstrap=False,
                               own_loan_only=finite, dedicated_positions=frozenset({(20.5, 21.5)}))

    with pytest.raises(ab.MaterialShortage):
        order(enabled=False)
    with pytest.raises(ab.MaterialShortage):
        order(finite=False)
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as wait:
        order()
    assert wait.value.code == "temporary_mall_batch"
    assert attempts == [(item, 40, True)]
    assert ledger.path.read_bytes() == before
    assert not ab._waiting_for_mall_outlet(ledger, item, "other", "player")
    for change in ({"dispatch_started": True}, {"demand_slot": True}):
        ledger.projects[cell.project_id] = replace(cell, compact_cell=replace(cell.compact_cell, **change))
        assert not ab._waiting_for_mall_outlet(ledger, item, *SCOPE)
    ledger.projects[cell.project_id] = cell
    assert not ledger.shortage_targets(cell.project_id, {**stock, CHEST: 2})
    with pytest.raises(ab.MaterialShortage):
        order()
    assert len(attempts) == 1
