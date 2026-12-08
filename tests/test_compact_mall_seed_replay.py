# Path: tests/test_compact_mall_seed_replay.py | Purpose: Replay the allocator and finite loan decisions behind two Wave 6 stalls.

from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder, mall_builder
from orchestrator.mall_bootstrap import MallBootstrapLoan
from orchestrator.material_reservations import CompactCellClaim, MaterialReservationLedger
from training.laya_ops_runner import compile_options


ITEM = "electronic-circuit"
CHEST = "passive-provider-chest"
MACHINE = "assembling-machine-1"
SCOPE = ("nauvis", "player")
REF = (0, 0)


@pytest.fixture
def mall(monkeypatch, tmp_path):
    client = SimpleNamespace(command=lambda *_: pytest.fail("unexpected native command"))
    ledger = MaterialReservationLedger(tmp_path, episode_id="wave6-replay",
                                       surface=SCOPE[0], force=SCOPE[1])
    origins = mall_builder._cell_origins(REF)
    states = dict.fromkeys(origins, ("iron-gear-wheel", "inserter", "requester-chest"))
    claim_site, blocked, occupied = origins[:3]
    states[claim_site] = states[blocked] = ("-", "-", "-")
    stock = {"copper-cable": 94, "iron-plate": 20}
    loans = []
    submitted = []
    vacant = {}
    entities = {}
    plan = SimpleNamespace(spec={**builder.LINE_RECIPES[ITEM], "machine": MACHINE},
                           mall_storage_limit=3, fill_provider=False, mall_request_multiplier=None)
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(builder, "_independent_mall_ready", lambda *_: False)
    monkeypatch.setattr(builder, "_quad_bootstrap_mall_enabled", lambda *_: False)
    monkeypatch.setattr(builder, "_production_started", lambda *_: False)
    monkeypatch.setattr(builder, "active_bootstrap_loans", lambda *_: list(loans))
    monkeypatch.setattr(builder, "_submit_bootstrap_loan",
                        lambda _c, _b, _s, _f, loan, *_a, **_k: submitted.append(loan) or "batch started")
    monkeypatch.setattr(builder.live_base, "find_line", lambda *_a, **_k: None)
    monkeypatch.setattr(builder.live_base, "transferable_items", lambda *_: dict(stock))
    monkeypatch.setattr(builder.live_base, "available_items", lambda *_: dict(stock))
    monkeypatch.setattr(builder.live_base, "pending_construction_items", lambda *_: {})
    monkeypatch.setattr(builder.live_base, "unset_assemblers_at",
                        lambda _c, _s, _f, positions: {p: vacant[p] for p in positions if p in vacant})
    monkeypatch.setattr(builder.live_base, "entity_at", lambda _c, _s, pos: entities.get(pos))
    monkeypatch.setattr(builder.live_base, "requester_logistic_groups", lambda *_: ())
    monkeypatch.setattr(mall_builder, "_district_state",
                        lambda _c, _s, sites: {site: states[site] for site in sites})
    monkeypatch.setattr(builder.live_base, "area_clear",
                        lambda _c, _s, low, _high: (low[0] + 2, low[1]) != blocked)
    monkeypatch.setattr(mall_builder.resource_patches, "box_has_reserved_patch", lambda *_: False)
    monkeypatch.setattr(mall_builder, "_mall_footprints_clear", lambda *_: True)
    ledger.declare("other-cell", {CHEST: 1}, stock, target_item="inserter", hold_until_producing=True,
                   compact_cell=CompactCellClaim((claim_site, "left"), False))
    ledger.begin_compact_dispatch("other-cell")

    def reserve():
        with pytest.raises(builder.ProductionPrerequisiteDeferred) as result:
            builder._reserve_compact_mall_project(
                client, *SCOPE, ITEM, plan, 3, lambda _: None,
                bridge=object(), reference_point=REF, finite_stock_target=3,
            )
        return result.value

    def add_donor(origin):
        position = mall_builder.compact_cell_machine_positions((origin, "left"))[0]
        vacant[position] = MACHINE
        entities[(origin[0] + 4.5, origin[1] + 1.5)] = {"name": "requester-chest", "force": SCOPE[1]}
        entities[(origin[0] + 4.5, origin[1] + 0.5)] = {"name": CHEST, "force": SCOPE[1]}
        return position

    return SimpleNamespace(client=client, ledger=ledger, states=states, stock=stock, loans=loans,
                           submitted=submitted, reserve=reserve, add_donor=add_donor,
                           claimed=claim_site, occupied=occupied)


def test_s204110_rechecks_no_site_and_uses_an_existing_half(mall):
    # Wave 6 decision 586. Blue science still owed two splitters, and its
    # loan needed a circuit seed. The same circuit placement had failed 11 times.
    mall.loans.append(MallBootstrapLoan("inserter", "splitter", 2, "left", (200, 200), "splitter"))
    original = mall.ledger.projects["other-cell"]
    refusal = mall.reserve()
    assert refusal.code == "compact_mall_no_site"
    allocator = refusal.details["allocator"]
    reasons = {r["reason"] for r in allocator["rejections"]}
    assert {"occupied", "claimed", "geometry"} <= reasons
    assert any(r.get("owner") == "other-cell" for r in allocator["rejections"])
    assert not mall.submitted

    receipts = [{"ok": True, "operation": "starter", "params": {"recipe": plate}}
                for plate in ("iron-plate", "copper-plate")]
    receipts += [{"ok": False, "operation": "produce", "params": {"item": "splitter"},
                  "code": "mall_loan_input_unavailable", "details": {"blocked_inputs": {ITEM: 3}}}]
    repeated = {"ok": False, "operation": "produce", "params": {"item": ITEM, "stock_target": 3},
                "code": refusal.code, "details": refusal.details, "blocker_stock": {ITEM: 0}}
    recipes = {ITEM: {"ingredients": [{"name": "iron-plate"}, {"name": "copper-cable"}]}}
    board = {"needs": []}
    option = f"op.produce.{ITEM}"

    def menu(history):
        return {o["option_id"] for o in compile_options(
            board, history, recipes=recipes, stock=mall.stock,
            compact_mall_retry_available=lambda facts: builder.compact_mall_retry_available(
                mall.client, *SCOPE, REF, facts),
        )["options"]}

    assert option in menu(receipts)
    assert option not in menu(receipts + [repeated] * 11)
    mall.add_donor(mall.claimed)
    assert option not in menu(receipts + [repeated] * 11)

    # Releasing a competing claim reopens selection even with identical stock.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(mall.ledger, "project_is_active", lambda owner: False)
        assert option in menu(receipts + [repeated] * 11)
    donor = mall.add_donor(mall.occupied)
    assert option in menu(receipts + [repeated] * 11)
    result = mall.reserve()
    assert result.code == "temporary_mall_batch"
    loan, = mall.submitted
    assert (loan.target_item, loan.target_count, loan.machine_position) == (ITEM, 3, donor)
    assert mall.ledger.projects == {"other-cell": original}


def test_s99605_seeds_three_circuits_without_buying_four_provider_chests(monkeypatch, mall):
    # Runtime catalogs load recipes from Factorio. Recreate the relevant
    # provider recipe and the recorded four-provider build price here.
    monkeypatch.setitem(builder.LINE_RECIPES, CHEST, {
        "machine": MACHINE, "ingredients": [ITEM], "amounts": [3], "product_amount": 1,
    })
    mall.loans.append(MallBootstrapLoan("inserter", CHEST, 1, "left", (200, 200), CHEST))
    mall.states[mall.occupied] = ("-", "-", "-")
    donor = mall.add_donor(mall_builder._cell_origins(REF)[3])
    monkeypatch.setattr(builder, "compact_mall_project_bill", lambda *_a, **_k: {CHEST: 4})
    monkeypatch.setattr(builder, "_material_sources_and_rates",
                        lambda *_: pytest.fail("finite seed should precede construction funding"))

    assert builder._loan_blocked_inputs(mall.client, *SCOPE, mall.loans[0]) == [ITEM]
    assert mall.stock["copper-cable"] == 94 and mall.stock.get(CHEST, 0) == 0
    before = mall.ledger.path.read_bytes()
    result = mall.reserve()
    assert result.code == "temporary_mall_batch"
    assert result.details["bootstrap_cycle"] == [CHEST]
    loan, = mall.submitted
    assert (loan.target_item, loan.target_count, loan.machine_position) == (ITEM, 3, donor)
    assert mall.ledger.path.read_bytes() == before
