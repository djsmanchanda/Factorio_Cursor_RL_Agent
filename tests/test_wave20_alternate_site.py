# Path: tests/test_wave20_alternate_site.py | Purpose: Verify a selected steel site through the Laya menu and operation receipt.

from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, mall_construction, science_feedstocks, stage_transport
from orchestrator.operation_invocations import Invocations
from orchestrator.operation_session import DeterministicSession
from training.laya_guided_policy import GuidedPolicy, load_preferences
from training.laya_ops_runner import OPS_CATALOG, apply_site_retry_facts, compile_options, site_retry_observation

pytestmark = pytest.mark.deterministic

SITE_A = {"split_side": -1, "origin": [144, 0]}
SITE_B = {"split_side": 1, "origin": [144, 0]}
PUMPJACK_BILL = {
    "operation": "scale_production", "ok": False, "code": "material_shortage",
    "params": {"item": "chemical-science-pack"},
    "details": {"required": {"pumpjack": 1}, "available": {"pumpjack": 0}},
}
FOUNDATION = {"operation": "foundation", "ok": True, "params": {"recipe": "iron-plate"}}
HISTORY = [FOUNDATION, PUMPJACK_BILL]


@pytest.fixture
def world(monkeypatch, tmp_path):
    session = DeterministicSession.__new__(DeterministicSession)
    session.client = SimpleNamespace(command=lambda *_: pytest.fail("unexpected RCON"))
    session.bridge = SimpleNamespace(build_layout=lambda *_: pytest.fail("unexpected submission"))
    session.reference_point, session.emit = (128, 0), lambda _: None
    session._maintain_mall = lambda: None
    session.invocations = Invocations(tmp_path, "steel-site-test")
    ledger = SimpleNamespace(path=tmp_path / "materials.json", surface="nauvis", force="player", projects={})
    ledger.path.with_suffix(".steel-seed.json").write_text('{"phases": []}')
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(ab, "_power_generation_capability_started", lambda *_: True)
    monkeypatch.setattr(ab, "_bootstrap_state", lambda _: SimpleNamespace(replacement_provider=(148.5, 20.5)))
    monkeypatch.setattr(ab, "MANAGED_INTERMEDIATE_SOURCES", {})
    monkeypatch.setattr(ab, "_MALL_STOCK_GATE_FLOORS", {})
    monkeypatch.setattr(ab, "_LADDER_CREDIT", {})
    monkeypatch.setattr(ab, "_LADDER_CREDIT_ERRORS", {})
    monkeypatch.setattr(ab, "_missing_chemical_ladder_predecessor", lambda *_: "steel-plate")
    monkeypatch.setattr(mall_construction, "resume_managed_paired_mall", lambda *_: None)
    monkeypatch.setattr(mall_construction, "resume_for_item", lambda *_: None)
    monkeypatch.setattr(stage_transport, "_through_belt_source", lambda *_: (148.5, 20.5))
    monkeypatch.setattr(stage_transport, "_plan_belt_transport", lambda *a, **kw: ([], "transport-belt", False))
    monkeypatch.setattr(ab.live_base, "transport_belt_direction_at", lambda *_: "east")
    monkeypatch.setattr(ab.live_base, "entity_at", lambda *_: None)
    occupied = {(149, 19)}
    reserved = set()
    pending = {}
    monkeypatch.setattr(ab.live_base, "occupied_tiles", lambda *_a, **_kw: occupied.copy())
    monkeypatch.setattr(ab.live_base, "plan_construction_status", lambda *_: {"installed": {}, "pending": pending})
    monkeypatch.setattr(science_feedstocks, "_district_reserved_tiles", lambda _: reserved.copy())
    monkeypatch.setattr(ab.live_base, "machine_health", lambda _c, _s, machines: ({}, dict.fromkeys(machines, 1000)))
    monkeypatch.setattr(ab.live_base, "chest_contents", lambda *_: {"steel-plate": 1})
    monkeypatch.setattr(ab, "_ensure_power_anchor_on_generated_network", lambda *_: None)
    monkeypatch.setattr(ab, "retire_entities_via_bots", lambda *_: None)
    monkeypatch.setattr(ab, "_retire_unused_starter_power_branch", lambda *_: None)
    monkeypatch.setattr(ab, "_refresh_owned_standing_gates", lambda *a, **kw: None)
    monkeypatch.setattr(ab, "bring_stage_up", lambda *a, **kw: None)
    monkeypatch.setattr(ab, "_diagnose_machines", lambda *a, **kw: None)
    calls = []

    def record_plan(phase, plan):
        splitter = plan["phases"][0]["actions"][0]["position"]
        calls.append((phase, splitter))

    monkeypatch.setattr(ab, "assert_affordable", lambda _c, _s, _f, plan, *_a, **_kw: record_plan("reserve", plan))
    monkeypatch.setattr(ab, "_submit", lambda _c, _b, _s, plan, *_a, **_kw: record_plan("submit", plan))
    return SimpleNamespace(session=session, occupied=occupied, reserved=reserved, pending=pending, calls=calls,
                           record=ledger.path.with_suffix(".steel-district.json"),
                           observe=lambda _: repr(sorted(occupied | reserved)))


def attempt(world, option):
    result = world.session.run(option["family"], **option["params"])
    result.update(option_id=option["option_id"], product=option["product"], tick=1)
    result["site_retry_observation"] = site_retry_observation(result, {}, {}, world.observe)
    return result


def option(menu, option_id):
    return next(row for row in menu["options"] if row["option_id"] == option_id)


def compile_menu(history):
    recipes = {"pumpjack": {"ingredients": [{"name": "iron-plate"}]}}
    return compile_options({"needs": []}, history, recipes=recipes, stock={"iron-plate": 100},
                           enabled_recipes={"pumpjack": True}, imported_mall_observed=True)


def record_site_a(world):
    world.occupied.clear()
    record, collision = ab._plan_steel_district(
        world.session.client, "nauvis", "player", world.session.reference_point, set(), SITE_A,
    )
    assert collision is None
    world.record.write_text(json.dumps(record))
    world.occupied.add((149, 19))
    return record


@pytest.mark.parametrize("option_id", ["op.steel", "op.produce.pumpjack"])
def test_alternate_flows_from_menu_to_the_same_operation_and_receipt(world, option_id):
    if option_id == "op.produce.pumpjack":
        record_site_a(world)
    before = world.record.read_text() if world.record.exists() else None
    first = option(compile_menu(HISTORY), option_id)
    refused = attempt(world, first)
    assert (refused["code"], refused["details"]["steel_site"], refused["details"]["alternate_steel_site"]) == (
        "infrastructure_collision", SITE_A, SITE_B,
    )
    assert world.calls == []
    assert (world.record.read_text() if world.record.exists() else None) == before

    history = [*HISTORY, refused]
    menu = compile_menu(history)
    ids = [row["option_id"] for row in menu["options"]]
    apply_site_retry_facts(menu, history, 2, {}, {}, world.observe)
    alternate = option(menu, option_id)
    assert [row["option_id"] for row in menu["options"]] == ids
    assert alternate["params"] == {**first["params"], "steel_site": SITE_B}
    assert not alternate["features"].get("site_blocker_unchanged")

    result = attempt(world, alternate)
    expected = "producing" if option_id == "op.steel" else "chemical_capability_wait"
    assert result["code"] == expected
    assert result["params"]["steel_site"] == SITE_B
    invocation = world.session.invocations.directory / f'{result["operation_id"]}.json'
    assert json.loads(invocation.read_text())["params"] == result["params"]
    record = json.loads(world.record.read_text())
    assert (record["complete"], record["site"]) == (True, SITE_B)
    assert world.calls == [("reserve", {"x": 149.5, "y": 21}), ("submit", {"x": 149.5, "y": 21})]


def test_explicitly_selecting_a_blocked_site_stays_illegal(world):
    chosen = option(compile_menu(HISTORY), "op.produce.pumpjack")
    chosen["params"]["steel_site"] = SITE_A
    chosen["features"]["funded_ready"] = True
    refused = attempt(world, chosen)
    assert refused["code"] == "infrastructure_collision"
    assert world.calls == []

    menu = {"options": [chosen]}
    apply_site_retry_facts(menu, [refused], 2, {}, {}, world.observe)
    assert [row["params"]["steel_site"] for row in menu["options"]] == [SITE_B]
    assert not chosen["features"].get("funded_ready")

    world.reserved.add((149, 21))
    stale_choice = attempt(world, chosen)
    assert stale_choice["details"]["steel_site"] == SITE_B
    assert stale_choice["details"]["cause"] == "no_alternate_site"
    assert world.calls == []


@pytest.mark.parametrize("committed", [False, True])
def test_no_legal_alternate_is_typed_and_withholds_even_a_funded_choice(world, committed):
    if committed:
        record = record_site_a(world)
        world.pending["electric-furnace"] = 1
    else:
        world.reserved.add((149, 21))

    menu = compile_menu(HISTORY)
    chosen = option(menu, "op.produce.pumpjack")
    chosen["features"]["funded_ready"] = True
    refused = attempt(world, chosen)
    assert refused["code"] == "infrastructure_collision"
    assert refused["details"]["cause"] == "no_alternate_site"
    assert "alternate_steel_site" not in refused["details"]
    assert not world.calls
    if committed:
        assert json.loads(world.record.read_text()) == json.loads(json.dumps(record))

    apply_site_retry_facts(menu, [refused], 2, {"pumpjack": 10}, {}, world.observe)
    assert chosen not in menu["options"]
    assert all(chosen["option_id"] not in need["options"] for need in menu["needs"])

    world.occupied.clear()
    reopened = compile_menu(HISTORY)
    apply_site_retry_facts(reopened, [refused], 3, {}, {}, world.observe)
    assert option(reopened, chosen["option_id"])["params"] == chosen["params"]


def test_alternate_resumes_and_yields_to_another_committed_site(world):
    first = option(compile_menu(HISTORY), "op.produce.pumpjack")
    refused = attempt(world, first)
    menu = compile_menu(HISTORY)
    apply_site_retry_facts(menu, [refused], 2, {}, {}, world.observe)
    alternate = option(menu, first["option_id"])
    waiting = {**refused, "code": "material_shortage", "params": alternate["params"], "details": {}}
    menu = compile_menu(HISTORY)
    apply_site_retry_facts(menu, [refused, waiting], 3, {}, {}, world.observe)
    assert option(menu, first["option_id"])["params"]["steel_site"] == SITE_B

    record_site_a(world)
    world.occupied.clear()
    world.pending["electric-furnace"] = 1
    committed = attempt(world, alternate)
    assert committed["code"] == "steel_district_site_committed"
    assert world.calls == []
    menu = compile_menu(HISTORY)
    apply_site_retry_facts(menu, [refused, waiting, committed], 4, {}, {}, world.observe)
    assert option(menu, first["option_id"])["params"]["steel_site"] == SITE_A


def test_healthy_menu_weights_and_rules_are_preserved(world):
    world.occupied.clear()
    first = option(compile_menu(HISTORY), "op.steel")
    result = attempt(world, first)
    assert result["ok"] and result["params"] == {}

    history = [*HISTORY, result]
    menu = compile_menu(history)
    baseline = deepcopy(menu)
    catalog = Path(__file__).resolve().parents[1] / OPS_CATALOG
    policy = GuidedPolicy(seed=1, preferences=load_preferences(catalog))
    state = {"guidelines": [{"rule_id": rule} for rule in policy.preferences]}
    expected = policy.distribution(state, baseline)
    apply_site_retry_facts(menu, history, 2, {}, {}, world.observe)
    assert menu == baseline
    assert policy.distribution(state, menu) == expected
