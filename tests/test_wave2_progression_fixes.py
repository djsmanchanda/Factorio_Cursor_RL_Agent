# Path: tests/test_wave2_progression_fixes.py | Purpose: Guard the four default-off Wave 2 progression levers (trunk science draw, bridge tail restock, PPC ladder slot, stocked ingredient loan).
from __future__ import annotations

from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import construction_coverage as cc
from orchestrator import dedicated_science, session_semantics
from orchestrator import foundation_plate_trunks as trunks
from orchestrator.material_reservations import MaterialReservationLedger
from orchestrator.parts_mall import MaterialShortage
from orchestrator.session_config import OperationSessionConfig, use_session_config
from orchestrator.work_state import WorkStateSignal
from planners.recipe_data import LINE_RECIPES

pytestmark = pytest.mark.deterministic

POLE = "medium-electric-pole"
CHEST = "passive-provider-chest"
SCOPE = ("nauvis", "player")
PLASTIC = ab._PLASTIC_OUTPUT_PACKET


def _ledger(tmp_path, episode="wave2"):
    return MaterialReservationLedger(tmp_path / "script-output", episode_id=episode, surface=SCOPE[0], force=SCOPE[1])


# --- trunk_science_draw -------------------------------------------------------------------------

GEAR_ROW = {"science_rates": {"automation-science-pack": 0.1, "engine-unit": 0.05},
            "ports": {"automation-science-pack": [0, 0, "west"], "engine-unit": [1, 1, "south"]}}


@pytest.fixture
def trunk(tmp_path, monkeypatch):
    """priority-206159 D1119: plate 3.9/s, ports gear 2.0 + stick 1.0, 24 requests (mall 0.4), EC asks 1.0."""
    w = SimpleNamespace(bridge=SimpleNamespace(script_output=tmp_path / "script-output", episode_id="laya-trunk"),
                        rows={"iron-gear-wheel": dict(GEAR_ROW)}, loads=[])
    w.row = {"belt_type": "transport-belt",
             "consumer_ports": {"iron-gear-wheel": {"port": [1, 2, "south"], "rate": 2.0},
                                "iron-stick": {"port": [4, 2, "south"], "rate": 1.0}}}
    monkeypatch.setattr(trunks, "capacity_observations", lambda *_: {"iron-plate": {"plate_per_second": 3.9}})
    monkeypatch.setattr(trunks.live_base, "logistic_request_total", lambda *_: 24)

    def load(session):
        w.loads.append((session.script_output, session.episode_id))
        return {"version": 2, "episode_id": session.episode_id, "rows": w.rows}

    monkeypatch.setattr(dedicated_science, "_load", load)
    return w


def _require(w, flag, *, consumer="electronic-circuit", rate=1.0):
    with use_session_config(OperationSessionConfig(trunk_science_draw=flag)):
        trunks._require_capacity(None, *SCOPE, None, w.row, "transport-belt", "iron-plate", consumer, rate,
                                 bridge=w.bridge)


def test_trunk_science_draw_counts_the_gear_row_at_its_science_draw(trunk):
    before = {k: dict(p) for k, p in trunk.row["consumer_ports"].items()}
    with pytest.raises(WorkStateSignal) as refused:
        _require(trunk, False)
    assert refused.value.code == "needs_extend"
    assert refused.value.details["shortfall_rate"] == pytest.approx(0.5)
    assert "counted_reserved_rate" not in refused.value.details and not trunk.loads
    _require(trunk, True)  # gear 0.15/s needs 0.3 iron/s; stick stays at its 1.0 booking
    assert trunk.loads == [(trunk.bridge.script_output, "laya-trunk")]
    assert trunk.row["consumer_ports"] == before  # bookings never change


@pytest.mark.parametrize("case", ["mall_tap", "red_demand", "no_rates", "foreign_row"])
def test_trunk_science_draw_keeps_real_or_unknown_demand_booked(trunk, case):
    gear = trunk.rows["iron-gear-wheel"]
    if case == "mall_tap":
        gear["logistic_target"] = 50  # (0.15 + 1.05 inserter tap) * 2 iron exceeds the 2.0 booking
    elif case == "red_demand":
        gear["science_rates"] = {"automation-science-pack": 1.0}
    elif case == "no_rates":
        del gear["science_rates"]
    else:
        trunk.rows = {"iron-stick": dict(GEAR_ROW)}  # only shared rows are counted, never the stick
    with pytest.raises(WorkStateSignal) as refused:
        _require(trunk, True)
    details = refused.value.details
    assert details["booked_reserved_rate"] == details["counted_reserved_rate"] == pytest.approx(3.0)
    assert details["shortfall_rate"] == pytest.approx(0.5)


def test_trunk_science_draw_counts_an_unreadable_record_at_its_booking(trunk, monkeypatch):
    monkeypatch.undo()  # the real loader over a corrupt record
    monkeypatch.setattr(trunks, "capacity_observations", lambda *_: {"iron-plate": {"plate_per_second": 3.9}})
    monkeypatch.setattr(trunks.live_base, "logistic_request_total", lambda *_: 24)
    path = dedicated_science._path(trunk.bridge)
    path.parent.mkdir(parents=True)
    path.write_text('{"version": 2, "episode_id": "elsewhere", "rows": {}}')
    with pytest.raises(WorkStateSignal) as refused:
        _require(trunk, True)
    assert refused.value.details["counted_reserved_rate"] == pytest.approx(3.0)


def test_trunk_science_draw_still_protects_the_requesters_own_growth(trunk):
    with pytest.raises(WorkStateSignal) as refused:  # mining-99615: the gear row itself asks for 6.0/s
        _require(trunk, True, consumer="iron-gear-wheel", rate=6.0)
    assert refused.value.details["counted_reserved_rate"] == pytest.approx(1.0)


# --- power_bridge_tail_restock ------------------------------------------------------------------

TAIL = [(POLE, (0.5, 8.5 + 8 * hop)) for hop in range(10)]


@pytest.fixture
def bridge_world(tmp_path, monkeypatch):
    """priority-206159 D722: four pole holders want 14 of 13 poles; the next hop is short one."""
    ledger = _ledger(tmp_path, "hop")
    stock = {POLE: 13}
    ledger.declare("copper-cable_0", {POLE: 4}, stock)
    ledger.declare("modular_stone-brick_refinery", {POLE: 4, "stone-brick": 1}, stock)
    ledger.declare("prepare_iron-plate_refinery_growth", {POLE: 3, "iron-gear-wheel": 1}, stock)
    ledger.declare("bootstrap-steam:hop", {POLE: 3, "boiler": 1}, stock)
    w = SimpleNamespace(ledger=ledger, stock=stock, pending={}, client=SimpleNamespace(command=None))
    monkeypatch.setattr(cc, "active_material_ledger", lambda: ledger)
    monkeypatch.setattr(cc.live_base, "transferable_items", lambda *_: dict(w.stock))
    monkeypatch.setattr(cc.live_base, "pending_construction_items", lambda *_a, exclude: dict(w.pending))
    w.shortage = MaterialShortage("power_bridge", {POLE: 14}, {POLE: 13})
    w.shortage.details.update(remaining_bridge_bill={POLE: 10}, powered_frontier=[0.5, 0.5], stock_at={POLE: 13})
    return w


def test_bridge_tail_restock_names_the_whole_tail_and_the_refilling_deficit(bridge_world):
    w = bridge_world
    before = (w.ledger.revision, dict(w.ledger.projects), w.ledger.path.read_bytes())
    raised = cc._restock_bridge_tail(w.client, *SCOPE, w.shortage, TAIL)
    assert before == (w.ledger.revision, dict(w.ledger.projects), w.ledger.path.read_bytes())
    assert raised.required == {POLE: 24} and raised.available == {POLE: 13}
    assert f"{POLE}: need 24, short 11" in str(raised)
    assert raised.details["next_hop_required"] == {POLE: 14}
    assert raised.details["tail_restock_bill"] == {POLE: 10}
    assert raised.details["partial_deficit"] == {POLE: 1}
    assert raised.details["remaining_bridge_bill"] == {POLE: 10} and raised.details["stock_at"] == {POLE: 13}

    from training.laya_ops_runner import shortage_levels

    record = {"operation": "scale_production", "params": {"item": "logistic-science-pack"}, "ok": False,
              "code": "material_shortage", "details": raised.details}
    assert shortage_levels([record]) == {POLE: 24}
    # Closure: once the mall restocks to that level, the next attempt funds the whole tail.
    w.stock = {POLE: 24}
    assert cc._funded_bridge_prefix(TAIL, cc._owner_construction_stock(w.client, *SCOPE, TAIL, "power_bridge")) == 10


def test_bridge_tail_restock_enlarges_each_tier_by_its_own_count(bridge_world):
    big = "big-electric-pole"
    shortage = MaterialShortage("power_bridge", {big: 3}, {big: 2, POLE: 13})
    raised = cc._restock_bridge_tail(bridge_world.client, *SCOPE, shortage, [(big, (0, 0)), (big, (0, 30)), TAIL[0]])
    # big: 3 + (2 - 1); medium: +1 for its hop plus the one-pole partial deficit. No holder wants a big pole.
    assert raised.required == {big: 4, POLE: 2}
    assert raised.details["partial_deficit"] == {POLE: 1}


@pytest.mark.parametrize("case", ["last_hop", "telemetry"])
def test_bridge_tail_restock_keeps_the_next_hop_shortage(bridge_world, monkeypatch, case):
    w = bridge_world
    tail = TAIL[:1] if case == "last_hop" else TAIL
    if case == "telemetry":
        def missing(*_):
            raise cc.live_base.TelemetryError("no stock survey")
        monkeypatch.setattr(cc.live_base, "transferable_items", missing)
    assert cc._restock_bridge_tail(w.client, *SCOPE, w.shortage, tail) is None
    assert "need 14, short 1" in str(w.shortage)


# --- ppc_ladder_reserve -------------------------------------------------------------------------

BOILER = {"machine": "assembling-machine-1", "ingredients": ["stone-furnace", "pipe"], "amounts": [1, 5],
          "product_amount": 1, "craft_time": 0.5}
STEAM_ENGINE = {"machine": "assembling-machine-1", "ingredients": ["iron-gear-wheel", "pipe", "iron-plate"],
                "amounts": [8, 5, 10], "product_amount": 1, "craft_time": 0.5}


@pytest.fixture
def ladder(tmp_path, monkeypatch):
    """control-206153: a 14-chest kit, the plastic output fence, and bootstrap steam missing a boiler."""
    w = SimpleNamespace(ledger=_ledger(tmp_path, "ladder"), stock={CHEST: 14}, started=set(), messages=[])
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", w.ledger)
    monkeypatch.setattr(ab, "_production_started", lambda _c, _s, _f, item: item in w.started)
    monkeypatch.setattr(ab, "_transferable_or_available_stock", lambda *_: dict(w.stock))
    monkeypatch.setattr(session_semantics, "_operation_session_active", True)  # ops: the fence is a bill only
    monkeypatch.setattr(session_semantics, "_main_session_integrate_semantics", True)
    monkeypatch.setitem(LINE_RECIPES, "boiler", BOILER)  # the live catalog installs both at run open
    monkeypatch.setitem(LINE_RECIPES, "steam-engine", STEAM_ENGINE)
    return w


def _open(w, flag=True):
    with use_session_config(OperationSessionConfig(ppc_ladder_reserve=flag)):
        ab._reserve_plastic_output_chest(None, *SCOPE, {"plastic-bar": 1}, w.messages.append)


def _cell(w, project_id, item, *, flag=True):
    """The claimant hook and declaration of ``_reserve_compact_mall_project``."""
    bill = {CHEST: 1, "assembling-machine-1": 1}
    with use_session_config(OperationSessionConfig(ppc_ladder_reserve=flag)):
        if flag:
            ab._maintain_ppc_ladder(None, *SCOPE, w.messages.append, stock=w.stock)
            ab._claim_ppc_ladder(w.ledger, project_id, item, bill, w.stock)
        return w.ledger.declare(project_id, bill, w.stock, target_item=item, priority=100,
                                hold_until_producing=True)


def _exhaust(w):
    """Non-path cells spend every chest the free pool still shows."""
    for index in range(ab._MATERIAL_RESERVATION_LEDGER.allocatable_stock(w.stock, claimant="filler")[CHEST]):
        w.ledger.declare(f"paired_mall_filler_{index}", {CHEST: 1}, w.stock, target_item="iron-gear-wheel",
                         priority=100, hold_until_producing=True)


@pytest.mark.parametrize("flag", [False, True])
def test_ppc_ladder_holds_one_chest_at_session_open(ladder, flag):
    _open(ladder, flag)
    assert ladder.ledger.projects[PLASTIC].reserved == {CHEST: 1}
    visible = ladder.ledger.allocatable_stock(ladder.stock, claimant="modular_stone-brick_refinery")
    if flag:
        assert ladder.ledger.dependency_budget == {CHEST: 1}
        assert ladder.ledger.dependency_claimants == (ab._PPC_LADDER_OWNER,)
        assert visible[CHEST] == 12
    else:
        assert (ladder.ledger.dependency_budget, ladder.ledger.dependency_claimants) == ({}, ())
        assert visible[CHEST] == 13


@pytest.mark.parametrize("flag", [False, True])
def test_ppc_ladder_keeps_a_chest_for_the_missing_boiler_cell(ladder, flag):
    w = ladder
    _open(w, flag)
    w.ledger.declare("bootstrap-steam:ladder", {"boiler": 1, "steam-engine": 2}, w.stock)
    for index in range(12):  # gear, stone-brick refinery, iron growth ... spend the free chests
        assert _cell(w, f"paired_mall_filler_{index}", "iron-gear-wheel", flag=flag).reserved == {CHEST: 1}
    inserter = _cell(w, "paired_mall_inserter", "inserter", flag=flag)  # not on the path
    boiler = _cell(w, "paired_mall_boiler", "boiler", flag=flag)
    if flag:
        assert inserter.reserved == {} and w.ledger.projects["paired_mall_boiler"].reserved == {CHEST: 1}
        assert "paired_mall_inserter" not in w.ledger.dependency_claimants
        assert ab._ppc_ladder_claimant(w.ledger) == "paired_mall_boiler"
    else:
        assert w.ledger.projects["paired_mall_inserter"].reserved == {CHEST: 1} and boiler.reserved == {}


def test_ppc_ladder_is_the_last_resort_for_an_ingredient_cell(ladder):
    w = ladder
    _open(w)
    w.ledger.declare("bootstrap-steam:ladder", {"boiler": 1, "steam-engine": 2}, w.stock)
    # The first gear cell feeds the missing steam engine, but free chests fund it: the slot stays armed.
    assert _cell(w, "paired_mall_iron-gear-wheel", "iron-gear-wheel").reserved == {CHEST: 1}
    assert ab._ppc_ladder_claimant(w.ledger) is None
    _exhaust(w)
    # One held chest cannot complete a two-chest bill, so it is not spent on one.
    assert not ab._claim_ppc_ladder(w.ledger, "quad_mall_pipe_top", "pipe", {CHEST: 2}, w.stock)
    assert _cell(w, "paired_mall_pipe", "pipe").reserved == {CHEST: 1}
    assert ab._ppc_ladder_claimant(w.ledger) == "paired_mall_pipe"


@pytest.mark.parametrize("release", ["constructing", "plastic", "chest", "no_path"])
def test_ppc_ladder_releases_once_and_never_rearms(ladder, release):
    w = ladder
    _open(w)
    w.ledger.declare("bootstrap-steam:ladder", {"boiler": 1}, w.stock)
    _exhaust(w)
    _cell(w, "paired_mall_boiler", "boiler")
    assert ab._ppc_ladder_claimant(w.ledger) == "paired_mall_boiler"
    if release == "constructing":
        w.ledger.mark_constructing("paired_mall_boiler", w.stock)
    elif release == "plastic":
        w.started.add("plastic-bar")
    elif release == "chest":
        w.started.add(CHEST)
    else:
        w.ledger.complete(PLASTIC)
        w.ledger.complete("bootstrap-steam:ladder")
    with use_session_config(OperationSessionConfig(ppc_ladder_reserve=True)):
        ab._maintain_ppc_ladder(None, *SCOPE, w.messages.append)
        assert w.ledger.dependency_budget == {}
        assert w.ledger.dependency_claimants == (ab._PPC_LADDER_SPENT,)
        w.started.clear()
        _open(w)  # a restarted runner does not hold a second ladder chest
        assert w.ledger.dependency_claimants == (ab._PPC_LADDER_SPENT,)
        assert not ab._claim_ppc_ladder(w.ledger, "paired_mall_pipe", "pipe", {CHEST: 1}, w.stock)
        # The steel seed releasing its own chest keeps the spent marker.
        ab._hold_steel_starter_chest_budget(w.ledger, stock=w.stock)
        ab._release_steel_starter_chest_budget(w.ledger, stock=w.stock)
        assert (w.ledger.dependency_budget, w.ledger.dependency_claimants) == ({}, (ab._PPC_LADDER_SPENT,))
    assert any("PPC LADDER RESERVE: released" in line for line in w.messages)


def test_ppc_ladder_reopens_when_its_claimant_fails_before_building(ladder):
    w = ladder
    _open(w)
    w.ledger.declare("bootstrap-steam:ladder", {"boiler": 1}, w.stock)
    _exhaust(w)
    _cell(w, "paired_mall_boiler", "boiler")
    w.ledger.fail("paired_mall_boiler")
    _cell(w, "paired_mall_pipe", "pipe")
    assert w.ledger.dependency_budget == {CHEST: 1}
    assert ab._ppc_ladder_claimant(w.ledger) == "paired_mall_pipe"
    assert "paired_mall_boiler" not in w.ledger.dependency_claimants


# --- stocked_ingredient_loan --------------------------------------------------------------------

@pytest.fixture
def rationed(monkeypatch):
    """priority-206155 D40: gear, cable and EC are sole anchors; the ordinary borrow finds no cell."""
    w = SimpleNamespace(stock={"iron-gear-wheel": 247, "iron-plate": 2}, loans=[], calls=[], messages=[])

    def start(*args, **kwargs):
        w.calls.append(kwargs)
        return f"borrowed {sorted(kwargs['allowed_original_recipes'])[0]}" if kwargs.get(
            "allowed_original_recipes") else None

    for name, value in {
        "_rationed_batch_item": lambda *_: True, "_independent_mall_ready": lambda *_: False,
        "_recipe_depends_on_fast_transport_belt": lambda *_: False, "_emit_oil_kit_cap_if_armed": lambda *_: None,
        "_transferable_or_available_stock": lambda *_: dict(w.stock),
        "_rationed_mall_completion_target": lambda *a: a[-1], "_unfunded_ladder_ingredient": lambda *_: None,
        "active_bootstrap_loans": lambda *_: list(w.loans), "_bootstrap_loan_stock": lambda *_: (w.stock, w.stock),
        "bootstrap_external_shortages": lambda *_: [], "_rationed_mall_spare_target": lambda *a: a[-1],
        "_start_bootstrap_loan": start,
    }.items():
        monkeypatch.setattr(ab, name, value)
    return w


def _batch(w, item, target, flag):
    with use_session_config(OperationSessionConfig(stocked_ingredient_loan=flag)):
        return ab._rationed_mall_batch(SimpleNamespace(), None, *SCOPE, item, target, (0.0, 0.0),
                                       w.messages.append, reuse_only=True)


def test_stocked_ingredient_loan_lends_the_gear_anchor_for_belts(rationed):
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as deferred:
        _batch(rationed, "transport-belt", 414, False)
    assert deferred.value.code == "rationed_mall_borrow_deferred" and len(rationed.calls) == 1
    assert _batch(rationed, "transport-belt", 414, True) is True
    assert rationed.calls[-1] == {"spare_target_count": 414, "allowed_original_recipes": frozenset({"iron-gear-wheel"}),
                                  "protected_lender_stock": 207}
    assert any("STOCKED INGREDIENT LOAN: iron-gear-wheel stock 247 covers 207" in m for m in rationed.messages)


@pytest.mark.parametrize("case", ["short_stock", "active_loan", "not_an_ingredient", "not_preferred"])
def test_stocked_ingredient_loan_keeps_the_deferral(rationed, case):
    item, target = "transport-belt", 414
    if case == "short_stock":
        target = 295  # D19: 148 gears needed, 144 stocked
        rationed.stock["iron-gear-wheel"] = 144
    elif case == "active_loan":
        rationed.loans = [SimpleNamespace(original_recipe="pipe", target_item="splitter", target_count=4,
                                          current_recipe="splitter", machine_position=(1.5, 2.5), releasing=False)]
    elif case == "not_an_ingredient":
        rationed.stock = {"copper-cable": 5000}  # cable is no belt ingredient
    else:
        item, target = "inserter", 18  # EC covers the bill but is never lent by this rule; gear does not
        rationed.stock = {"electronic-circuit": 500, "iron-gear-wheel": 10}
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as deferred:
        _batch(rationed, item, target, True)
    assert deferred.value.code == "rationed_mall_borrow_deferred"
    assert [call.get("allowed_original_recipes") for call in rationed.calls] == [None]
