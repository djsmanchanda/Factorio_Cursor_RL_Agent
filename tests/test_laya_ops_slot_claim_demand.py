# Path: tests/test_laya_ops_slot_claim_demand.py | Purpose: Keep rejected mall-slot bills visible as owned Laya produce demand.

import itertools

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator.material_reservations import MaterialReservationLedger
from tests.support import properties
from training.laya_mall_slots import obtainable
from training.laya_ops import DeterministicSession
from training.laya_ops_runner import (
    compile_options,
    material_results,
    observed_imported_mall,
    plates_in,
    shortage_levels,
    shortages,
    unchanged_failures,
    with_economics,
)

pytestmark = [pytest.mark.training, pytest.mark.fast]
BOARD = {"needs": []}
SLOT = {"ok": True, "operation": "mall_slot", "params": {"item": "iron-gear-wheel"}}


def rejected_claim(monkeypatch, tmp_path, blocker, *, capacity=True, funded=False):
    stock = {blocker: 3}
    ledger = MaterialReservationLedger(tmp_path / "script-output", episode_id="test", surface="nauvis", force="player")
    ledger.declare("foundation", {blocker: 2}, stock)
    ledger.declare(ab._material_project_id("transport-belt"), {blocker: 1}, stock)
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(ab, "_BOOTSTRAP_SHARED_PROVIDER_ITEMS", set())
    fixed = {
        "_independent_mall_ready": False, "_recipe_depends_on_fast_transport_belt": False,
        "_rationed_mall_completion_target": 10, "_unfunded_ladder_ingredient": None,
        "active_bootstrap_loans": [], "bootstrap_external_shortages": [],
        "_quad_bootstrap_mall_enabled": False, "mall_slot_count": 4,
        "_bootstrap_mall_slot_limit": 8 if capacity else 4,
        "preview_mall_allocation": ((0, 0), "top"), "_production_started": False,
        "compact_mall_project_bill": {blocker: 1 if funded else 2},
        "_rationed_mall_spare_target": 10, "_start_bootstrap_loan": None,
        "_transferable_or_available_stock": stock, "_bootstrap_loan_stock": (stock, stock),
    }
    for name, value in fixed.items():
        monkeypatch.setattr(ab, name, lambda *args, _value=value, **kwargs: _value)
    monkeypatch.setattr(ab.live_base, "available_items", lambda *args: stock)
    monkeypatch.setattr(ab.live_base, "find_line", lambda *args: None)
    session = DeterministicSession.__new__(DeterministicSession)
    from orchestrator.operation_invocations import Invocations
    from types import SimpleNamespace
    session.invocations = Invocations(tmp_path, 'test')
    session.bridge = SimpleNamespace(build_layout=lambda *args: pytest.fail('unexpected build'))
    monkeypatch.setattr(session, "_maintain_mall", lambda: None)
    monkeypatch.setattr(session, "_operations", lambda: {
        "produce": lambda **kwargs: ab._rationed_mall_batch(
            object(), object(), "nauvis", "player", "transport-belt", 10, (0, 0), lambda text: None),
    })
    return session.run("produce", item="transport-belt", stock_target=10)


@pytest.mark.parametrize("blocker", ["assembling-machine-1", "long-handed-inserter", "inserter", "passive-provider-chest"])
def test_reserved_claim_reaches_produce_menu_with_fixed_network_target(monkeypatch, tmp_path, blocker):
    result = rejected_claim(monkeypatch, tmp_path, blocker)
    assert result["code"] == "rationed_mall_borrow_deferred"
    assert result["details"]["slot_claim"] == {
        "owner": "paired_mall_transport-belt", "required": {blocker: 2},
        "available": {blocker: 1}, "stock_at": {blocker: 3},
        "reserved_by": {"foundation": {blocker: 2}},
    }
    results = [SLOT, result]
    sources = {}
    assert shortages(results, sources) == {blocker: 1}
    assert sources == {blocker: {"transport-belt"}}
    assert shortage_levels(results) == {blocker: 4}
    menu = with_economics(compile_options(BOARD, results, stock={blocker: 3}), results, None)
    options = {o["option_id"]: o for o in menu["options"]}
    assert options[f"op.produce.{blocker}"]["params"] == {"item": blocker, "stock_target": 4}
    # The bill is also available to the existing economics projection for the blocked option.
    blocked = {"family": "produce", "params": {"item": "transport-belt"}, "product": "transport-belt", "features": {}}
    assert with_economics({"options": [blocked]}, results, None)["options"][0]["bill"] == {blocker: 2}
    assert f"op.produce.{blocker}" not in {
        o["option_id"] for o in compile_options(BOARD, results, stock={blocker: 4})["options"]}


@pytest.mark.parametrize("capacity,funded", [(False, False), (True, True)])
def test_capacity_or_funded_claim_does_not_invent_material_demand(monkeypatch, tmp_path, capacity, funded):
    result = rejected_claim(monkeypatch, tmp_path, "assembling-machine-1", capacity=capacity, funded=funded)
    assert "slot_claim" not in (result.get("details") or {})
    assert shortages([result]) == {}


def test_latest_receipt_replaces_claim_and_preserves_independent_demand():
    def receipt(item, required):
        return {"ok": False, "operation": "produce", "params": {"item": item},
                "code": "rationed_mall_borrow_deferred", "details": {"slot_claim": {
                    "owner": f"paired_mall_{item}", "required": required, "available": {}, "stock_at": {}}}}
    old = receipt("transport-belt", {"assembling-machine-1": 2})
    independent = receipt("splitter", {"inserter": 2})
    latest = receipt("transport-belt", {"long-handed-inserter": 1})
    assert shortages([old, independent, latest]) == {"inserter": 2, "long-handed-inserter": 1}
    cleared = dict(latest, ok=True, code="producing", details={})
    assert shortages([old, independent, latest, cleared]) == {"inserter": 2}
    assert shortage_levels([old, independent, latest, cleared]) == {"inserter": 2}


def test_slot_claim_demand_keeps_existing_production_legality_guards():
    result = {"ok": False, "operation": "produce", "params": {"item": "transport-belt"},
              "code": "rationed_mall_borrow_deferred", "details": {"slot_claim": {
                  "owner": "paired_mall_transport-belt", "required": {"inserter": 2},
                  "available": {}, "stock_at": {}}}}
    recipes = {"inserter": {"ingredients": [{"name": "iron-plate", "amount": 1}]},
               "iron-plate": {"ingredients": [{"name": "iron-ore", "amount": 1}]}}
    started = {"ok": True, "operation": "starter", "params": {"recipe": "iron-plate"}}
    def offered(results):
        return {o["option_id"] for o in compile_options(BOARD, results, recipes=recipes)["options"]}
    assert "op.produce.inserter" not in offered([SLOT, result])
    assert "op.produce.inserter" not in offered([started, result])
    assert "op.produce.inserter" in offered([started, SLOT, result])


def test_unchanged_claim_deferral_uses_its_blocker_snapshot(monkeypatch, tmp_path):
    result = rejected_claim(monkeypatch, tmp_path, "assembling-machine-1")
    key = ("produce", "transport-belt")
    assert unchanged_failures([result], {"assembling-machine-1": 3}) == {key}
    assert unchanged_failures([result], {"assembling-machine-1": 4}) == set()
    belt_bill = {"operation": "foundation", "params": {"recipe": "iron-plate"},
                 "ok": False, "code": "material_shortage", "stock_at": {"transport-belt": 0},
                 "details": {"required": {"transport-belt": 10}, "available": {}}}
    options = compile_options(BOARD, [SLOT, belt_bill, result], stock={"assembling-machine-1": 3})["options"]
    blocked = next(o for o in options if o["option_id"] == "op.produce.transport-belt")
    assert blocked["features"]["unchanged_failure"] is True
    # A handoff with no observed material bill cannot establish an unchanged blocker.
    handoff = dict(result, code="rotating_mall_prerequisite_handoff", details={"required": 2})
    assert unchanged_failures([handoff], {}) == set()
    assert unchanged_failures([result, dict(result, ok=True)], {}) == set()


@pytest.mark.parametrize("shortfall", [1, 2])
def test_small_slot_construction_bill_survives_larger_shortages(shortfall):
    from training.laya_guided_policy import GuidedPolicy

    larger = {"transport-belt": 100, "inserter": 30, "electric-mining-drill": 8,
              "medium-electric-pole": 6}
    claim = {"ok": False, "operation": "produce", "params": {"item": "transport-belt"},
             "code": "rationed_mall_borrow_deferred", "details": {"slot_claim": {
                 "owner": "paired_mall_transport-belt", "required": {"assembling-machine-2": 2},
                 "available": {"assembling-machine-2": 2 - shortfall},
                 "stock_at": {"assembling-machine-2": 10}}}}
    blocked = {"ok": False, "operation": "foundation", "params": {"recipe": "iron-plate"},
               "code": "material_shortage", "details": {"required": larger, "available": {}},
               "stock_at": {}}
    started = {"ok": True, "operation": "starter", "params": {"recipe": "iron-plate"}}
    recipes = {item: {"ingredients": [{"name": "iron-plate", "amount": 1}]}
               for item in (*larger, "assembling-machine-2")}
    recipes["iron-plate"] = {"ingredients": [{"name": "iron-ore", "amount": 1}]}
    results = [started, SLOT, blocked, claim]
    menu = compile_options(BOARD, results, recipes=recipes, stock={"assembling-machine-2": 10})
    produce = {o["product"]: o for o in menu["options"] if o["family"] == "produce"}
    assert set(produce) == set(larger) | {"assembling-machine-2"}
    assert produce["assembling-machine-2"]["params"]["stock_target"] == 10 + shortfall
    probabilities = {r["option_id"]: r["probability"] for r in GuidedPolicy(1).distribution({}, menu)}
    assert all(probabilities[o["option_id"]] > 0 for o in produce.values())
    # More choices do not bypass missing plate supply or an unmakeable recipe.
    no_starter = compile_options(BOARD, results[1:], recipes=recipes)
    assert not any(o["family"] == "produce" for o in no_starter["options"])
    del recipes["assembling-machine-2"]
    unknown = compile_options(BOARD, results, recipes=recipes)
    assert "op.produce.assembling-machine-2" not in {o["option_id"] for o in unknown["options"]}
    # A fixed target is retired once stock arrives; no new moving demand is invented.
    funded = compile_options(BOARD, results, recipes={**recipes, "assembling-machine-2": {
        "ingredients": [{"name": "iron-plate", "amount": 1}]}},
        stock={"assembling-machine-2": 10 + shortfall})
    assert "op.produce.assembling-machine-2" not in {o["option_id"] for o in funded["options"]}


# ---------------------------------------------------------------------------
# Independent model/property checks for construction-stock shortfall demand
# and imported standing-mall produce exposure (pumpjack, underground-belt,
# assembling-machine-1/2, passive-provider-chest).
# ---------------------------------------------------------------------------

SHORTFALL_TEST_PATH = "tests/test_laya_ops_slot_claim_demand.py"
SHORTFALL_CASES = 120
_MODEL_RECIPES = {
    "iron-plate": {"ingredients": [{"name": "iron-ore", "amount": 1}]},
    "copper-plate": {"ingredients": [{"name": "copper-ore", "amount": 1}]},
    "iron-gear-wheel": {"ingredients": [{"name": "iron-plate", "amount": 2}]},
    "transport-belt": {"ingredients": [{"name": "iron-plate", "amount": 1}, {"name": "iron-gear-wheel", "amount": 1}]},
    "underground-belt": {"ingredients": [{"name": "iron-plate", "amount": 10}, {"name": "transport-belt", "amount": 5}]},
    "inserter": {"ingredients": [{"name": "iron-plate", "amount": 1}, {"name": "iron-gear-wheel", "amount": 1}, {"name": "copper-plate", "amount": 1}]},
    "medium-electric-pole": {"ingredients": [{"name": "iron-plate", "amount": 2}, {"name": "copper-plate", "amount": 2}]},
    "assembling-machine-1": {"ingredients": [{"name": "iron-plate", "amount": 9}, {"name": "iron-gear-wheel", "amount": 5}, {"name": "copper-plate", "amount": 3}]},
    "assembling-machine-2": {"ingredients": [{"name": "assembling-machine-1", "amount": 1}, {"name": "iron-gear-wheel", "amount": 5}]},
    "pumpjack": {"ingredients": [{"name": "iron-plate", "amount": 5}, {"name": "iron-gear-wheel", "amount": 10}, {"name": "copper-plate", "amount": 5}]},
    "requester-chest": {"ingredients": [{"name": "iron-plate", "amount": 1}, {"name": "advanced-circuit", "amount": 1}]},
}
_SHORTFALL_ITEMS = (
    "pumpjack", "underground-belt", "assembling-machine-1", "assembling-machine-2",
    "transport-belt", "inserter", "medium-electric-pole", "requester-chest",
)


def _generated_shortfall_case(rng):
    started_copper = rng.choice((True, False))
    stock = {item: rng.randint(0, 6) for item in _SHORTFALL_ITEMS if item != "requester-chest"}
    stock["requester-chest"] = 0
    if rng.random() < 0.25:
        stock["advanced-circuit"] = 1
    setup = [
        {"ok": True, "operation": "starter", "params": {"recipe": "iron-plate"}},
        SLOT,
    ]
    if started_copper:
        setup.append({"ok": True, "operation": "starter", "params": {"recipe": "copper-plate"}})

    # Mall-side shortages keyed by distinct params["item"], plus slot_claim bills,
    # small (1-2) blockers beside 5+ larger bills, and shared-stage transactions.
    entries = [
        ("produce", "dedicated-red", "material_shortage", None,
         {"transport-belt": 80, "inserter": 25, "medium-electric-pole": 12,
          "assembling-machine-1": 6, "underground-belt": rng.randint(1, 2),
          "pumpjack": rng.randint(1, 2)},
         rng.choice((True, False))),
    ]
    for _ in range(rng.randint(2, 5)):
        op = rng.choice(("mall_slot", "produce"))
        param = rng.choice(("sulfur", "plastic-bar", "pumpjack", "underground-belt", "assembling-machine-1"))
        kind = rng.choice(("material_shortage", "slot_claim", "ok"))
        stage = "chemical_oil_cell_packets" if param in ("sulfur", "plastic-bar") and kind == "material_shortage" else None
        items = rng.sample(_SHORTFALL_ITEMS, k=rng.randint(1, 3))
        req = {it: rng.randint(1, 5) for it in items}
        entries.append((op, param, kind, stage, req, rng.choice((True, False))))

    events = [{"ok": False, "operation": "foundation", "params": {"recipe": "iron-plate"},
               "code": "material_shortage", "details": {"stage": "chemical_oil_cell_packets",
                                                        "required": {"underground-belt": 1}, "available": {}}}]
    for op, param, kind, stage, req, grew in entries:
        if kind == "ok":
            events.append({"ok": True, "operation": op, "params": {"item": param}, "code": "producing"})
            continue
        stock_at = {it: max(0, stock[it] - (1 if grew else 0)) for it in req}
        avail = {it: rng.randint(0, max(0, count - 1)) for it, count in req.items()}
        if kind == "material_shortage":
            details = {"required": req, "available": avail}
            if stage:
                details["stage"] = stage
            events.append({"ok": False, "operation": op, "params": {"item": param},
                           "code": "material_shortage", "stock_at": stock_at, "details": details})
        else:
            events.append({"ok": False, "operation": op, "params": {"item": param},
                           "code": "rationed_mall_borrow_deferred",
                           "details": {"slot_claim": {
                               "owner": f"paired_mall_{param}", "required": req,
                               "available": avail, "stock_at": stock_at,
                           }}})

    transactions = {
        "opening_oil": {
            "target_item": "plastic-bar",
            "replaces_shortage_stages": ["chemical_oil_cell_packets"],
            "complete": True,
        }
    } if rng.choice((True, False)) else {}
    ghost_nets = {
        "net-a": {"reserved": {"underground-belt": rng.randint(0, 5), "assembling-machine-2": rng.randint(0, 4)}},
        "net-b": {"reserved": {"underground-belt": rng.randint(0, 5)}},
    }
    return {
        "started": frozenset({"iron-plate", *({"copper-plate"} if started_copper else ())}),
        "setup": tuple(setup),
        "events": tuple(events),
        "stock": stock,
        "transactions": transactions,
        "ghost_nets": ghost_nets,
    }


def _shrink_shortfall_events(args, fails):
    events = args["events"]

    def keep(indices):
        return {**args, "events": tuple(events[i] for i in sorted(indices))}

    indices = properties.shrink_set(frozenset(range(len(events))), lambda sub: fails(keep(sub)))
    return keep(indices)


def _check_shortfall_case(args):
    results = [*args["setup"], *args["events"]]
    stock = args["stock"]
    transactions = args["transactions"]
    started = args["started"]
    ghost_nets = args["ghost_nets"]

    replaced_pairs = {
        (stage, tx.get("target_item"))
        for tx in transactions.values() if not tx.get("error")
        for stage in tx.get("replaces_shortage_stages", ())
    }
    kept = [
        r for r in results
        if not (
            r.get("code") == "material_shortage"
            and any(
                (r.get("details") or {}).get("stage") == stage
                and (target is None or (r.get("params") or {}).get("item") == target)
                for stage, target in replaced_pairs
            )
        )
    ]
    assert material_results(results, transactions) == kept

    latest = {}
    for r in kept:
        p = r.get("params") or {}
        latest[(r["operation"], p.get("recipe") or p.get("item"))] = r

    exp_short, exp_levels, exp_stuck = {}, {}, set()
    for key, r in latest.items():
        if r.get("ok"):
            continue
        details = r.get("details") or {}
        bills = []
        if r.get("code") == "material_shortage":
            bills.append((details, r.get("stock_at")))
        claim = details.get("slot_claim")
        if isinstance(claim, dict) and isinstance(claim.get("required"), dict):
            bills.append((claim, claim.get("stock_at", r.get("stock_at"))))
        for bill, stock_at in bills:
            req = bill.get("required") or {}
            avail = bill.get("available") or {}
            if stock_at is not None and req and all(int(stock.get(i, 0)) <= int(stock_at.get(i, 0)) for i in req):
                exp_stuck.add(key)
            for item, count in req.items():
                missing = int(count) - int(avail.get(item, 0))
                if missing > 0:
                    exp_short[item] = max(exp_short.get(item, 0), missing)
                    if stock_at is not None:
                        exp_levels[item] = max(exp_levels.get(item, 0), int(stock_at.get(item, 0)) + missing)

    assert shortages(kept) == exp_short
    assert shortage_levels(kept) == exp_levels
    assert unchanged_failures(kept, stock) == exp_stuck

    exp_targets = {}
    for item, missing in exp_short.items():
        if plates_in(item, _MODEL_RECIPES) <= started and obtainable(_MODEL_RECIPES, item, stock):
            exp_targets[item] = exp_levels.get(item, stock.get(item, 0) + missing)
    for net in ghost_nets.values():
        for item, req in net["reserved"].items():
            if (req > stock.get(item, 0) and item in _MODEL_RECIPES
                    and plates_in(item, _MODEL_RECIPES) <= started and obtainable(_MODEL_RECIPES, item, stock)):
                exp_targets[item] = max(exp_targets.get(item, 0), req)
    exp_offered = {item: target for item, target in exp_targets.items() if stock.get(item, 0) < target}

    menu = compile_options(
        BOARD, results, recipes=_MODEL_RECIPES, stock=stock,
        transactions=transactions, construction_networks=ghost_nets,
    )
    actual_produce = {
        o["product"]: o["params"]["stock_target"]
        for o in menu["options"] if o["family"] == "produce"
    }
    assert actual_produce == exp_offered, f"produce {actual_produce} != expected {exp_offered}"
    for option in menu["options"]:
        if option["family"] in ("produce", "mall_slot"):
            key = (option["family"], option["params"].get("item"))
            assert option["features"]["unchanged_failure"] is (key in exp_stuck)
    return "matched"


def test_shortfall_menu_aggregation_and_retirements_match_reference():
    outcome = properties.run_property(
        "mall_shortfall_menu", SHORTFALL_CASES, _generated_shortfall_case, _check_shortfall_case,
        test_path=SHORTFALL_TEST_PATH, shrink=_shrink_shortfall_events,
    )
    assert outcome.outcomes["matched"] == outcome.cases


def test_imported_standing_mall_exposure_matches_reference():
    """Bounded-exhaustive check of raw-import standing-mall eligibility and billed craft exposure."""
    recipes = {
        "pumpjack": {"ingredients": [{"name": "iron-plate"}, {"name": "copper-plate"}]},
        "underground-belt": {"ingredients": [{"name": "iron-plate"}]},
        "assembling-machine-1": {"ingredients": [{"name": "iron-plate"}, {"name": "copper-plate"}]},
        "petroleum-gas": {"product_type": "fluid", "ingredients": [{"name": "iron-plate"}]},
    }
    base_manifest = {"production_authority": False, "checkpoint_lineage": {"origin": "unverified"}}
    base_facts = {"observation_scope": "deterministic_operations", "surface": "nauvis",
                  "force": "player", "tick": 785512, "mods": {"base": "2.1.25"}}
    base_cell = {"surface": "nauvis", "force": "player", "standing": True, "anchor": False,
                 "loaned": False, "unit_number": 41, "requester_unit_number": 45}

    def cases():
        for item, authority, scope_ok, cell_ok, has_copper, enabled in itertools.product(
            tuple(recipes), (False, True), (True, False), (True, False), (True, False), (True, False),
        ):
            yield {
                "item": item, "authority": authority, "scope_ok": scope_ok,
                "cell_ok": cell_ok, "has_copper": has_copper, "enabled": enabled,
            }

    def check(args):
        manifest = {**base_manifest, "production_authority": args["authority"]}
        facts = {**base_facts, "observation_scope": "deterministic_operations" if args["scope_ok"] else "other"}
        cell = {**base_cell, "loaned": not args["cell_ok"]}
        standing = observed_imported_mall(manifest, facts, {"cells": [cell]})
        expected_standing = (not args["authority"]) and args["scope_ok"] and args["cell_ok"]
        assert standing is expected_standing

        stock = {"iron-plate": 500, **({"copper-plate": 200} if args["has_copper"] else {})}
        history = [{
            "operation": "scale_production", "params": {"item": "production-science-pack"},
            "code": "material_shortage", "ok": False, "stock_at": {args["item"]: 0},
            "details": {"required": {args["item"]: 1}, "available": {}},
        }]
        expected_offer = (
            expected_standing
            and args["enabled"]
            and args["item"] != "petroleum-gas"
            and (args["item"] == "underground-belt" or args["has_copper"])
        )
        item = args["item"]
        for receipts, context in [
            (history, {}),
            ([], {"construction_networks": {"1": {"reserved": {item: 1}}}}),
            ([], {"transactions": {"opening_oil": {"missing": {item: 1}, "stock_levels": {item: 1}}}}),
        ]:
            menu = compile_options(BOARD, receipts, recipes=recipes, stock=stock, **context,
                                   enabled_recipes={item: args["enabled"]}, imported_mall_observed=standing)
            offered = {o["option_id"] for o in menu["options"]}
            assert (f"op.produce.{item}" in offered) is expected_offer
        return "offered" if expected_offer else "filtered"

    outcome = properties.exhaust("imported_standing_mall", cases(), check, test_path=SHORTFALL_TEST_PATH)
    assert outcome.cases == 4 * 2**5 and outcome.outcomes["offered"] and outcome.outcomes["filtered"]
