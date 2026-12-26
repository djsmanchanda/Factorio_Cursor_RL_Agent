# Path: tests/test_bootstrap_steam_construction_demand.py
# Purpose: Protect the read-only projection of a prepared steam unit's bill into Laya's produce demand.

import json
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import bootstrap_steam_power as steam
from orchestrator.material_reservations import MaterialReservationLedger
from training.laya_ops_runner import compile_options

EPISODE = "laya-C0-frontier_capture-s99605"
PROJECT = f"bootstrap-steam:{EPISODE}"
# Native Wave 29 steam_fuel s99607 d98 (tick 756905): the ledger bill and the network had no steam hardware.
REQUIRED = {"boiler": 1, "inserter": 1, "medium-electric-pole": 3, "offshore-pump": 1, "pipe": 1,
            "steam-engine": 2, "transport-belt": 171, "underground-belt": 6}
NETWORK = {"inserter": 23, "medium-electric-pole": 19, "pipe": 121, "transport-belt": 341,
           "underground-belt": 10, "iron-plate": 4800, "iron-gear-wheel": 1171}
STEAM_ITEMS = {"boiler": 1, "offshore-pump": 1, "steam-engine": 2}
BOARD = {"needs": [{"item": "iron-plate", "condition": "satisfied"}]}
SLOT = {"ok": True, "operation": "mall_slot", "params": {"item": "iron-gear-wheel"}}


def _plan():
    counts = {**REQUIRED, "transport-belt": 172}  # The plan may place more than the ledger still owes.
    actions = [{"action_type": "place_ghost", "entity": entity, "position": {"x": 0.5 + i, "y": 10.5 + n}}
               for n, (entity, count) in enumerate(counts.items()) for i in range(count)]
    return {"surface": "nauvis", "force": "player", "phases": [{"name": "unit", "actions": actions}]}


def _world(tmp_path, monkeypatch, *, lifecycle="prepared", episode=EPISODE, stock=NETWORK):
    script_output = tmp_path / "script-output"
    plan = _plan()
    steam._save_state(script_output, {
        "version": 1, "surface": "nauvis", "force": "player", "episode_id": episode,
        "lifecycle": lifecycle, "project_id": f"bootstrap-steam:{episode}", "plan": plan,
        "plan_sha256": steam._plan_sha256(plan), "supply": {},
        "retirement_actions": [{"action_type": "remove_entity", "entity": "boiler",
                                "position": {"x": 0.5, "y": 10.5}}],
    })
    ledger = MaterialReservationLedger(script_output, episode_id=EPISODE, surface="nauvis", force="player")
    ledger.declare(PROJECT, REQUIRED, stock)
    ledger.declare("foreign-hold", {"pipe": 120}, stock)  # Another owner's hold stays out of the steam bill.
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    from training.laya_ops import DeterministicSession
    session = object.__new__(DeterministicSession)
    session.bridge = SimpleNamespace(script_output=script_output, episode_id=EPISODE)
    return session, ledger, script_output


def _bundle(stock=NETWORK, ghosts=()):
    return {"tick": 756905, "transferable": dict(stock), "ghosts": [list(g) for g in ghosts]}


def _offered(transactions, enabled=None):
    menu = compile_options(BOARD, [SLOT], transactions=transactions, enabled_recipes=enabled)
    return {o["product"]: o for o in menu["options"] if o["family"] == "produce"
            and "bootstrap_steam" in o["features"]["transactions"]}


def test_prepared_supply_wait_offers_exactly_the_missing_steam_hardware(tmp_path, monkeypatch):
    session, _ledger, _ = _world(tmp_path, monkeypatch)
    tx = session._bootstrap_steam_transaction(_bundle())["bootstrap_steam"]
    assert tx["project_id"] == PROJECT and tx["missing"] == STEAM_ITEMS
    assert tx["source_tick"] == 756905
    offered = _offered({"bootstrap_steam": tx})
    assert {item: o["features"]["shortage"] for item, o in offered.items()} == STEAM_ITEMS
    assert {item: o["params"]["stock_target"] for item, o in offered.items()} == STEAM_ITEMS
    # Generic recipe eligibility still applies: an unenabled recipe is not advertised.
    enabled = {"boiler": True, "offshore-pump": True, "steam-engine": False}
    assert set(_offered({"bootstrap_steam": tx}, enabled)) == {"boiler", "offshore-pump"}


@pytest.mark.parametrize("case", ["funded", "submitted", "active", "completed", "absent"])
def test_funded_or_disappeared_steam_bill_is_not_offered(tmp_path, monkeypatch, case):
    stock = {**NETWORK, **STEAM_ITEMS} if case == "funded" else NETWORK
    lifecycle = case if case in {"submitted", "active"} else "prepared"
    session, ledger, script_output = _world(tmp_path, monkeypatch, lifecycle=lifecycle)
    if case == "completed":
        ledger.complete(PROJECT)
    if case == "absent":
        steam._state_path(script_output).unlink()
    transactions = session._bootstrap_steam_transaction(_bundle(stock))
    assert not (transactions.get("bootstrap_steam") or {}).get("missing")
    assert _offered(transactions) == {}


@pytest.mark.parametrize("case", ["foreign_episode", "foreign_project", "own_ghost", "unreadable", "foreign_plan"])
def test_unknown_steam_state_is_reported_without_offering_a_job(tmp_path, monkeypatch, case):
    episode = "laya-C6-other-s1" if case == "foreign_episode" else EPISODE
    session, ledger, script_output = _world(tmp_path, monkeypatch, episode=episode)
    ghosts = [("boiler", 0.5, 10.5, "boiler", 1)] if case == "own_ghost" else ()
    if case == "foreign_project":
        state = steam._load_state(script_output, "nauvis", "player", episode_id=EPISODE)
        state["project_id"] = "foreign-hold"
        steam._save_state(script_output, state)
    if case == "unreadable":
        steam._state_path(script_output).write_text("{")
    if case == "foreign_plan":
        ledger.declare(PROJECT, {**REQUIRED, "assembling-machine-2": 1}, NETWORK)
    transactions = session._bootstrap_steam_transaction(_bundle(ghosts=ghosts))
    assert transactions["bootstrap_steam"]["error"]
    assert _offered(transactions) == {}


def test_projection_leaves_the_ledger_and_prepared_state_untouched(tmp_path, monkeypatch):
    session, ledger, script_output = _world(tmp_path, monkeypatch)
    state_bytes = steam._state_path(script_output).read_bytes()
    ledger_bytes = ledger.path.read_bytes()
    projects = dict(ledger.projects)
    # Foreign ghosts consume stock (fewer belts) without being mistaken for the unit's own.
    ghosts = [("transport-belt", 900.5, 900.5, "transport-belt", 1)]
    for _ in range(2):
        tx = session._bootstrap_steam_transaction(_bundle(ghosts=ghosts))["bootstrap_steam"]
        assert tx["missing"] == STEAM_ITEMS and tx["foreign_pending"] == {"transport-belt": 1}
    assert ledger.projects == projects and ledger.path.read_bytes() == ledger_bytes
    assert steam._state_path(script_output).read_bytes() == state_bytes
    assert json.loads(ledger_bytes)["revision"] == ledger.revision


def test_steam_demand_reaches_normal_economics_when_oil_state_is_unreadable(tmp_path, monkeypatch):
    session, _ledger, _ = _world(tmp_path, monkeypatch)
    session.chain_economics_enabled = False

    def unavailable_oil():
        raise ValueError("unreadable oil state")

    monkeypatch.setattr(session, "_oil_plan_context", unavailable_oil)
    monkeypatch.setattr(session, "_query_live_bundle", lambda **kwargs: {**_bundle(), "built_network": 12})
    monkeypatch.setattr(session, "_active_batch_crafts_from_bundle", lambda *args, **kwargs: {})
    monkeypatch.setattr(session, "_build_economics", lambda **kwargs: {"transactions": kwargs["transactions_override"]})

    initial = session.economics.__wrapped__(session)["transactions"]
    post_decision = session.post_decision_bundle.__wrapped__(session)
    assert post_decision["material_transactions"] == post_decision["economics"]["transactions"] == initial
    assert initial["opening_oil"]["error"]
    assert {item: option["params"]["stock_target"] for item, option in _offered(initial).items()} == STEAM_ITEMS
