# Path: tests/test_wave7_frontier_fixes.py | Purpose: Focused regressions for the Wave 7 levers (stale same-side loan sections, starved steel seed refeed, steel seed rung credit, partial stocked ladder batch).
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import live_base, mall_construction
from orchestrator import steel_seed_recovery as recovery
from orchestrator.mall_bootstrap import MallBootstrapLoan, promote_bootstrap_loan_plan
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners.steel_bootstrap import steel_seed
from training.laya_clean_runner import Settings

pytestmark = pytest.mark.deterministic

ROOT = Path(__file__).resolve().parents[1]
LEVERS = ("prune_stale_same_side_loan_sections", "steel_seed_starvation_refeed",
          "steel_seed_capability_credit", "partial_stocked_ladder_batch")
LIVE = SimpleNamespace(command=lambda *_a: pytest.fail("unexpected raw RCON"))


# --- Fix 1: stale same-side mall section on a shared requester (C0-w6_frontier-s206151) ---------------

DRILL_LOAN = "mall-bootstrap:v4:pipe:electric-mining-drill:3:3:left:electric-mining-drill:3:115:3:3:-"
SIBLING_TAG = "mall-bootstrap:v4:inserter:inserter:30:30:right:inserter:30:0:5:5:-"


def _row(*others):
    return {"exclusive_request": False, "request_ownership": {
        "case": "item_requested_by_other_active_section",
        "owned_section": {"group": DRILL_LOAN, "index": 1},
        "other_sections": [{"group": group, "index": n} for n, group in enumerate(others, 2)]}}


def test_opposite_side_loan_tag_is_a_sibling_only_with_the_lever():
    shared = OperationSessionConfig(shared_requester_loan_delivery=True)
    both = OperationSessionConfig(shared_requester_loan_delivery=True, prune_stale_same_side_loan_sections=True)
    with use_session_config(shared):
        assert ab._loan_request_ownership_ok(_row("mall:iron-gear-wheel:right"), DRILL_LOAN)
        assert not ab._loan_request_ownership_ok(_row(SIBLING_TAG), DRILL_LOAN)
        assert ab._sibling_delivery_kwargs(_row(SIBLING_TAG)) == {"allow_paired_sibling": True}
    with use_session_config(both):
        assert ab._loan_request_ownership_ok(_row(SIBLING_TAG), DRILL_LOAN)
        assert ab._sibling_delivery_kwargs(_row(SIBLING_TAG)) == {
            "allow_paired_sibling": True, "allow_sibling_loan_tag": True}
        # A same-side stale group is never a sibling; the plans prune it instead.
        assert not ab._loan_request_ownership_ok(_row("mall:inserter:left"), DRILL_LOAN)
        assert not ab._loan_request_ownership_ok(_row(SIBLING_TAG.replace(":right:", ":left:")), DRILL_LOAN)
        assert ab._sibling_delivery_kwargs({"exclusive_request": True}) == {}


def _delivery_lua(monkeypatch, **kwargs):
    sent = []
    monkeypatch.setattr(live_base, "_sc", lambda _client, lua: sent.append(lua) or "UNKNOWN")
    cell = live_base.LoanCellIdentity((33.5, 63.5), (36.5, 63.5), (36.5, 62.5), "assembling-machine-2",
                                      "electric-mining-drill", DRILL_LOAN, 4500, 4506)
    assert live_base.deliver_loan_input(object(), "nauvis", "player", cell, 115, "iron-plate", 10, 6, 0,
                                        allow_paired_sibling=True, **kwargs) is None
    return sent[0]


def test_native_delivery_accepts_the_sibling_loan_tag_only_when_asked(monkeypatch):
    pattern = "g:match('^mall%-bootstrap:v4:[^:]*:[^:]*:[^:]*:[^:]*:([^:]*)')~=sib:sub(2)"
    assert pattern not in _delivery_lua(monkeypatch)
    assert pattern in _delivery_lua(monkeypatch, allow_sibling_loan_tag=True)


def _pipe_promotion(monkeypatch, config):
    loan = MallBootstrapLoan(original_recipe="inserter", target_item="pipe", target_count=10, side="left",
                             requester_position=(36.5, 63.5), current_recipe="inserter",
                             machine_name="assembling-machine-2", proposed=True)
    live = ("mall:inserter:left", "mall:iron-gear-wheel:right", "mall:pipe:left", loan.live_group)
    monkeypatch.setattr(live_base, "requester_logistic_groups", lambda *_a: live)
    plan = promote_bootstrap_loan_plan(loan, stock_target=10)
    with use_session_config(config):
        ab._prune_stale_loan_side_groups(LIVE, "nauvis", plan, loan.target_item, loan.side)
    return next(a for a in plan["phases"][0]["actions"] if a["entity"] == "requester-chest"), loan


def test_pipe_promotion_of_a_never_configured_loan_clears_the_stale_same_side_group(monkeypatch):
    requester, loan = _pipe_promotion(monkeypatch, OperationSessionConfig())
    assert requester["clear_logistic_groups"] == [loan.live_group]  # the s206151 stranding
    requester, loan = _pipe_promotion(monkeypatch, OperationSessionConfig(prune_stale_same_side_loan_sections=True))
    assert requester["clear_logistic_groups"] == [loan.live_group, "mall:inserter:left"]
    assert requester["logistic_sections"][0]["group"] == "mall:pipe:left"


# --- Fix 2a: starved compact steel seed (s206152, s206155, s99615) --------------------------------------

def _seed():
    return {**steel_seed((18.5, 4.5), "east", mined=True, pole_side=1), "surface": "nauvis", "force": "player"}


def _health(plan, tick, *, crafts, drill="working", furnace="working", resources=({"name": "iron-ore"},)):
    rows = []
    for action in (a for p in plan["phases"] for a in p["actions"]):
        row = {"expected": {"name": action["entity"], "position": action["position"]}, "found": True,
               "status": "working", "reads": {"lifetime_crafts": "value"}, "lifetime_crafts": 0}
        if action["entity"] == "electric-mining-drill":
            row.update(status=drill, resources_in_mining_area=list(resources),
                       reads={"mining_target": "absent" if not resources else "value"})
        rows.append(row)
    steel = [r for r in rows if r["expected"]["name"] == "electric-furnace"][-1]
    steel.update(status=furnace, lifetime_crafts=crafts)
    return {"tick": tick, "entities": rows}


@pytest.fixture
def seed_world(monkeypatch):
    world = {"health": None, "stocked": True}
    monkeypatch.setattr(live_base, "plan_entity_health", lambda *_a: world["health"])
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_a, **_k: {
        tile for a in (a for p in _seed()["phases"] for a in p["actions"])
        for tile in recovery.entity_footprint_tiles(a)})
    monkeypatch.setattr(recovery, "_stocked_requester", lambda *_a: world["stocked"])
    monkeypatch.setattr(recovery.operation_facts, "record", lambda *_a, **_k: None)
    return world


def _feed_entities(record):
    return sorted(a["entity"] for p in record["plan"]["phases"] for a in p["actions"])


def test_exhausted_seed_drill_gets_a_requester_feed_into_its_steel_furnace(seed_world, tmp_path):
    plan, sidecar = _seed(), tmp_path / "x.steel-seed-refeed.json"
    seed_world["health"] = _health(plan, 700_000, crafts=984, drill="no_minable_resources",
                                   furnace="no_ingredients", resources=())
    record = recovery.plan_starved_seed_refeed(LIVE, "nauvis", "player", plan, sidecar)
    assert record["evidence"] == "exhausted" and _feed_entities(record) == ["inserter", "requester-chest"]
    chest = next(a for p in record["plan"]["phases"] for a in p["actions"] if a["entity"] == "requester-chest")
    assert chest["logistic_request"]["name"] == "iron-plate"
    # The intake borders the steel furnace (25.5, 4.5), never the seed's own footprint.
    inserter = next(a for p in record["plan"]["phases"] for a in p["actions"] if a["entity"] == "inserter")
    offset = sorted((abs(inserter["position"]["x"] - 25.5), abs(inserter["position"]["y"] - 4.5)))
    assert offset[1] == 2 and offset[0] <= 1
    seed_world["stocked"] = False
    with pytest.raises(recovery.SteelSeedRecoveryWait, match="stocked requester"):
        recovery.plan_starved_seed_refeed(LIVE, "nauvis", "player", plan, sidecar)


def test_starvation_needs_an_unchanged_counter_over_the_window(seed_world, tmp_path):
    plan, sidecar = _seed(), tmp_path / "x.steel-seed-refeed.json"
    window = recovery.STARVATION_WINDOW_TICKS
    observe = lambda tick, crafts, furnace="no_ingredients": (  # noqa: E731
        seed_world.update(health=_health(plan, tick, crafts=crafts, furnace=furnace))
        or recovery.plan_starved_seed_refeed(LIVE, "nauvis", "player", plan, sidecar))
    t0 = 600_000
    assert observe(t0, 718) is None                            # first sample
    assert observe(t0 + window - 1, 718) is None               # inside the window
    t1 = t0 + window + 10
    assert observe(t1, 719) is None                            # it crafted: sample resets
    t2 = t1 + window - 5
    assert observe(t2, 719, "working") is None                 # busy: sample resets
    assert observe(t2 + window - 1, 719) is None               # waiting, inside the window
    record = observe(t2 + window + 1, 719)
    assert record["evidence"] == "starved" and record["sample"] == {"tick": t2, "crafts": 719}
    sidecar.write_text(json.dumps({**record, "submitted": True}))
    assert observe(t2 + 3 * window, 719) is None               # submitted once
    assert [a["action_type"] for a in recovery.starvation_refeed_retirement_actions(sidecar)] == [
        "remove_entity", "remove_entity"]


@pytest.fixture
def ledger(monkeypatch, tmp_path):
    book = SimpleNamespace(path=tmp_path / "laya-run.json")
    book.path.with_suffix(".steel-seed.json").write_text(json.dumps(_seed()))
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", book)
    monkeypatch.setattr(ab, "_STEEL_SEED_REFEED_CHECKED_AT", [float("-inf")])
    return book


def test_refeed_submits_once_then_commissions_and_never_blocks_the_operation(monkeypatch, ledger):
    repair = {"surface": "nauvis", "force": "player", "phases": [{"name": "steel_seed_iron_refeed", "actions": []}]}
    record = {"evidence": "exhausted", "plan": repair, "plan_sha256": "x", "observed": {"crafts": 630}}
    planned, commissioned = [], []
    monkeypatch.setattr(recovery, "plan_starved_seed_refeed", lambda *_a: planned.append(1) or dict(record))
    monkeypatch.setattr(recovery, "starvation_refeed_commission", lambda *_a: commissioned.append(1))
    submitted, lines = [], []
    monkeypatch.setattr(ab, "_submit", lambda _c, _b, _s, plan, name, _e, **kw: submitted.append(
        (name, kw["require_funded"])))
    ab._refeed_starved_steel_seed(LIVE, None, "nauvis", "player", lines.append)
    assert submitted == [] and planned == []  # lever off
    sidecar = ab._steel_seed_refeed_sidecar(ledger)
    with use_session_config(OperationSessionConfig(steel_seed_starvation_refeed=True)):
        ab._refeed_starved_steel_seed(LIVE, None, "nauvis", "player", lines.append)
        assert submitted == [("steel_seed_starvation_refeed", True)]
        assert json.loads(sidecar.read_text())["submitted"] is True
        assert "STEEL SEED STARVATION REFEED (ops_steel_seed_starvation_refeed)" in lines[-1]
        # Wave 8 repair: a submitted feed is commissioned (tests/test_wave8_frontier_fixes.py), never re-planned.
        ab._STEEL_SEED_REFEED_CHECKED_AT[0] = float("-inf")
        ab._refeed_starved_steel_seed(LIVE, None, "nauvis", "player", lines.append)
        assert planned == [1] and commissioned == [1] and len(submitted) == 1
        sidecar.unlink()
        ab._STEEL_SEED_REFEED_CHECKED_AT[0] = float("-inf")

        def short(*_a, **_k):
            raise ab.MaterialShortage("steel_seed_starvation_refeed", {"requester-chest": 1}, {})
        monkeypatch.setattr(ab, "_submit", short)
        ab._refeed_starved_steel_seed(LIVE, None, "nauvis", "player", lines.append)
        assert "STEEL SEED STARVATION REFEED WAIT" in lines[-1]
        assert not sidecar.exists()  # A refused submission leaves the feed unsubmitted.


class _Reached(Exception):
    pass


def test_steel_consumers_check_the_seed_before_production(monkeypatch):
    # Live runs install the pole recipe from the catalog.
    monkeypatch.setitem(ab.LINE_RECIPES, "medium-electric-pole", {
        "machine": "assembling-machine-2", "ingredients": ["copper-cable", "iron-stick", "steel-plate"],
        "amounts": [2, 4, 2], "product_amount": 1, "craft_time": 0.5})

    def reached(*_a, **_k):
        raise _Reached
    monkeypatch.setattr(ab, "_refeed_starved_steel_seed", reached)
    monkeypatch.setattr(mall_construction, "resume_managed_paired_mall", lambda *_a: "stop")
    for item in ("medium-electric-pole", "steel-plate"):
        with pytest.raises(_Reached):
            ab.ensure_produced(LIVE, None, "nauvis", "player", item, (0, 0), lambda _l: None)
    assert ab.ensure_produced(LIVE, None, "nauvis", "player", "iron-gear-wheel", (0, 0), lambda _l: None) is None


# --- Fix 2b: idle seed furnace credits the steel rung (s99615) -------------------------------------------

def test_seed_craft_counter_credits_the_steel_rung(monkeypatch, ledger):
    monkeypatch.setattr(ab, "_production_started", lambda *_a, **_k: False)
    monkeypatch.setattr(ab.live_base, "transferable_items", lambda *_a: {"steel-plate": 0})
    crafts = {"n": 630}
    monkeypatch.setattr(live_base, "plan_entity_health", lambda _c, _s, _f, plan: {"tick": 1, "entities": [{
        "expected": {"name": "electric-furnace", "position": plan["phases"][0]["actions"][0]["position"]},
        "found": True, "reads": {"lifetime_crafts": "value"}, "lifetime_crafts": crafts["n"]}]})
    assert ab._chemical_capability_started(LIVE, "nauvis", "player", "steel-plate") is False
    with use_session_config(OperationSessionConfig(steel_seed_capability_credit=True)):
        assert ab._steel_seed_furnace_crafts(LIVE, "nauvis", "player") == 630
        assert ab._chemical_capability_started(LIVE, "nauvis", "player", "steel-plate") is True
        crafts["n"] = 0  # a seed that never crafted proves nothing
        assert ab._chemical_capability_started(LIVE, "nauvis", "player", "steel-plate") is False


# --- Fix 3: AC <-> passive-provider-chest Catch-22 (C0-w6_frontier-s206159) ------------------------------

PPC = {"machine": "assembling-machine-2", "ingredients": ["steel-chest", "electronic-circuit", "advanced-circuit"],
       "amounts": [1, 3, 1], "product_amount": 1, "craft_time": 0.5}


@pytest.fixture
def ac_world(monkeypatch):
    stock = {"advanced-circuit": 5, "passive-provider-chest": 0, "steel-chest": 9, "electronic-circuit": 42}
    monkeypatch.setitem(ab.LINE_RECIPES, "passive-provider-chest", PPC)
    monkeypatch.setattr(ab, "_transferable_or_available_stock", lambda *_a: stock)
    monkeypatch.setattr(ab, "_chemical_capability_started", lambda _c, _s, _f, rung, **_k: rung != "advanced-circuit")
    return stock


def test_stocked_rung_covers_a_reduced_finite_target(ac_world):
    assert ab._unfunded_ladder_ingredient(LIVE, "nauvis", "player", "passive-provider-chest", 6) == "advanced-circuit"
    assert ab._ladder_stock_covered_target(LIVE, "nauvis", "player", "passive-provider-chest", 6) is None
    with use_session_config(OperationSessionConfig(partial_stocked_ladder_batch=True)):
        assert ab._ladder_stock_covered_target(LIVE, "nauvis", "player", "passive-provider-chest", 6) == 5
        ac_world["passive-provider-chest"] = 2
        assert ab._ladder_stock_covered_target(LIVE, "nauvis", "player", "passive-provider-chest", 9) == 7
        ac_world["advanced-circuit"] = 0
        assert ab._ladder_stock_covered_target(LIVE, "nauvis", "player", "passive-provider-chest", 9) is None


def test_rationed_batch_runs_at_the_covered_target_instead_of_parking(monkeypatch, ac_world):
    for name, value in (("_rationed_batch_item", True), ("_independent_mall_ready", False),
                        ("_recipe_depends_on_fast_transport_belt", False)):
        monkeypatch.setattr(ab, name, lambda *_a, _v=value, **_k: _v)
    monkeypatch.setattr(ab, "_emit_oil_kit_cap_if_armed", lambda *_a: None)
    monkeypatch.setattr(ab, "_rationed_mall_completion_target", lambda *_a: 6)

    def reached(*_a):
        raise _Reached
    monkeypatch.setattr(ab, "active_bootstrap_loans", reached)
    offline = SimpleNamespace()  # no RCON: no mid-prerequisite loan lookup
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as parked:
        ab._rationed_mall_batch(offline, None, "nauvis", "player", "passive-provider-chest", 6, (0, 0), print)
    assert parked.value.code == "chemical_capability_handoff"
    lines = []
    with use_session_config(OperationSessionConfig(partial_stocked_ladder_batch=True)), pytest.raises(_Reached):
        ab._rationed_mall_batch(offline, None, "nauvis", "player", "passive-provider-chest", 6, (0, 0), lines.append)
    assert "passive-provider-chest target 6 -> 5" in lines[-1]


# --- Wiring ------------------------------------------------------------------------------------------

def test_wave7_levers_default_off_and_variants():
    for name in LEVERS:
        assert getattr(Settings(), f"ops_{name}") is False
        assert getattr(OperationSessionConfig(), name) is False
        assert getattr(DeterministicSession, f"{name}_enabled") is False
    runner = (ROOT / "training/laya_ops_runner.py").read_text()
    variants = ROOT / "docs/rl/laya_variants"
    base = json.loads((variants / "ops-steel-seed-finite.json").read_text())
    w6 = json.loads((variants / "ops-steel-w6-frontier.json").read_text())
    w7 = json.loads((variants / "ops-steel-w7-frontier.json").read_text())
    flags = {}
    for name in LEVERS:
        assert f"session.{name}_enabled = settings.ops_{name}" in runner
        assert f'("ops_{name}", settings.ops_{name})' in runner
        fname = "ops-steel-" + name.replace("_", "-").replace("steel-seed-", "seed-") + ".json"
        data = json.loads((variants / fname).read_text())
        assert data["variant_id"] == fname.removesuffix(".json") and data["catalog"] == base["catalog"]
        assert data["settings"] == {**base["settings"], f"ops_{name}": True}
        flags[f"ops_{name}"] = True
    assert w7["variant_id"] == "ops-steel-w7-frontier" and w7["settings"] == {**w6["settings"], **flags}
