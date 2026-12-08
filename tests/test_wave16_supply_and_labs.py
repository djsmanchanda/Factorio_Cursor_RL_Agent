# Path: tests/test_wave16_supply_and_labs.py | Purpose: Replay Wave 15 supply and first-lab blockers offline.

import copy
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, construction_coverage as coverage
from orchestrator import dedicated_science as science, finite_mall, live_base, research_operations, science_feedstocks
from orchestrator.operation_session import DeterministicSession
from orchestrator.parts_mall import MaterialShortage
from orchestrator.work_state import WorkStateSignal
from planners.plan_validation import actions
from planners.recipe_data import ITEM_STACK_SIZES
from planners.research_labs import lab_grid_site
from training.laya_guided_policy import GuidedPolicy, load_preferences
from training.laya_ops_runner import apply_site_retry_facts, site_retry_observation
from training.laya_research import ResearchObjective, add_research_options, dedicated_science_options

POLE = "medium-electric-pole"
ASSEMBLER = "assembling-machine-1"
CABLE, CIRCUIT, GEAR = "copper-cable", "electronic-circuit", "iron-gear-wheel"
RED, GREEN = "automation-science-pack", "logistic-science-pack"


def test_s99605_d33_d98_d99_recover_mall_stock_until_dedicated_provider_delivers(monkeypatch):
    session = object.__new__(DeterministicSession)
    session.ops_dedicated_science_lines = True
    session.client, session.bridge, session.reference_point = object(), object(), (0, 0)
    session.invocations = SimpleNamespace(require_clear=lambda: None)
    session.emit = lambda _: None
    standing = {CABLE: (37.5, 33.5), CIRCUIT: (41.5, 33.5)}
    dedicated = {CABLE: (73.5, 32.5), CIRCUIT: (73.5, 46.5)}
    excluded = {CABLE: frozenset({(84.5, 28.5)}), CIRCUIT: frozenset({(87.5, 42.5)})}
    available = {ASSEMBLER: 4, POLE: 12, CABLE: 2}
    delivering = set()
    mall_calls = []

    def request_dedicated(_session, *, item, stock_target, logistic_target, shared_stock, machines):
        assert shared_stock and stock_target == logistic_target
        if item in delivering:
            return {"details": {"provider": dedicated[item]}}
        if available[POLE] < 38:
            required = {ASSEMBLER: 9, POLE: 25 if item == CABLE else 38}
            raise MaterialShortage("dedicated_science_copper-cable_1", required, available)
        raise WorkStateSignal("waiting for capped provider delivery", code="dedicated_science_provider_delivery_wait",
                              state="supply_wait", classification="intended_difficulty")

    def request_mall(_c, _b, _s, _f, item, _ref, _emit, *, stock_target, **options):
        if item == POLE:
            assert available[CABLE] >= 2
            available[CABLE] -= 2
            available[POLE] += 1
            return (58.5, 69.5)
        assert options == {"dedicated_positions": excluded[item], "reuse_standing": True}
        mall_calls.append((item, stock_target))
        available[item] = stock_target
        return standing[item]

    monkeypatch.setattr(science, "owns_shared_intermediate", lambda _s, item: item in dedicated)
    monkeypatch.setattr(science, "dedicated_machine_positions", lambda _s, item: excluded.get(item, frozenset()))
    monkeypatch.setattr(science, "advance_science_line", request_dedicated)
    monkeypatch.setattr(ab, "produce_to_demand", request_mall)

    assert session._production_service(CABLE, stock_target=40, minimum_machines=6) == standing[CABLE]  # D33
    available.update({ASSEMBLER: 3, POLE: 11, CABLE: 0})
    assert session._produce(CIRCUIT, 3) == standing[CIRCUIT]  # D98
    assert finite_mall.execute(session, item=CABLE, stock_target=2)["details"]["provider"] == standing[CABLE]
    assert session._produce(POLE, 41) == (58.5, 69.5)  # D99 can now use two cables
    assert available[POLE] == 12
    available.update({ASSEMBLER: 9, POLE: 38})
    assert session._produce(CABLE, 5) == standing[CABLE]  # funded construction, first delivery pending
    delivering.update(dedicated)
    assert session._production_service(CABLE, stock_target=40, minimum_machines=6) == dedicated[CABLE]
    assert session._produce(CIRCUIT, 3) == dedicated[CIRCUIT]
    assert mall_calls == [(CABLE, 40), (CIRCUIT, 3), (CABLE, 2), (CABLE, 5)]


def test_shared_tap_requires_power_endpoints_cap_and_first_delivery(monkeypatch):
    port = [75.5, 32.5, "south"]
    row = {"ports": {RED: port}, "logistic_port": port, "logistic_side": "west", "logistic_target": 40}
    _, _, chest, _ = science._logistic_geometry(row, "west")
    belt = {"found": True, "deconstructing": False, "direction": 8}
    arm = {"found": True, "deconstructing": False, "direction": 4, "status": "no_power",
           "pickup_position": {"x": 75.5, "y": 32.5}, "drop_position": {"x": 73.3, "y": 32.5},
           "electric_network_id": 1, "energy": 3}
    provider = {"found": True, "deconstructing": False, "unit": 300, "inventory_bar": 49,
                "inventory_slots": 48, "contents": []}
    saved = []
    monkeypatch.setitem(ITEM_STACK_SIZES, CABLE, 200)
    monkeypatch.setattr(live_base, "plan_entity_health", lambda *_: {"entities": [belt, arm, provider]})
    monkeypatch.setattr(live_base, "logistic_network_ids", lambda *_: {chest: 7})
    monkeypatch.setattr(science, "_save", lambda *_: saved.append(row["logistic_delivery_unit"]))

    def delivered():
        return science._delivering_provider(SimpleNamespace(client=None), CABLE, row, {}, 40)

    assert delivered() is None  # A placed but uncapped and unpowered chest cannot take over.
    provider.update(inventory_bar=2, contents=[{"name": CABLE, "count": 2}])
    assert delivered() is None
    arm.update(status="working", drop_position={"x": 72.9, "y": 32.5})
    assert delivered() is None
    arm["drop_position"]["x"] = 73.3
    provider["contents"] = []
    assert delivered() is None
    provider["contents"] = [{"name": CABLE, "count": 2}]
    assert delivered() == chest
    provider["contents"] = []
    assert delivered() == chest  # The same chest can be emptied by a requester.
    provider["unit"] = 301
    assert delivered() is None  # Historical delivery cannot commission a replacement.
    assert saved == [300]


def test_s99605_funded_power_prefix_survives_pending_bots_and_resumes(monkeypatch):
    start, target = (0.5, 0.5), (360.5, 0.5)
    powered = {start}
    plans, installed = [], {}
    stock = {POLE: 0}
    invocations = SimpleNamespace(capturing_submissions=True)
    invocations.record_power_bridge_wait = lambda pos, digest: plans.append((pos, digest, submitted[-1]))
    invocations.acknowledged_power_bridge_wait = lambda _s, _f, pos: next(
        (plan for pending, _, plan in reversed(plans) if pending == pos), None,
    )
    bridge = SimpleNamespace(operation_invocations=invocations)
    client = SimpleNamespace(command=lambda _: "")
    submitted = []

    def submit(_c, _b, _s, plan, owner, _emit, *, require_funded):
        assert owner == "power_bridge" and require_funded
        positions = [science._position(a) for a in actions(plan)]
        if len(positions) > stock[POLE]:
            raise MaterialShortage(owner, {POLE: len(positions)}, stock)
        assert positions[0] not in powered
        submitted.append(plan)
        installed.update({(POLE, p): "pending" for p in positions})
        return {"ok": True, "tick": len(submitted), "failed_placements": 0, "recipe_failures": 0}

    def await_install(_c, _s, _f, placements, _emit, **_kwargs):
        if any(installed[key] == "pending" for key in placements):
            raise coverage.StuckError("bots have the poles", code="infrastructure_construction_wait",
                                      classification="intended_difficulty", state="constructing")

    monkeypatch.setattr(live_base, "pole_network_id", lambda _c, _s, point: 1 if point in powered else
                        2 if point == target else None)
    monkeypatch.setattr(live_base, "nearest_powered_pole", lambda *_a, **_k: (start, POLE))
    monkeypatch.setattr(live_base, "entity_at", lambda *_a: {"name": POLE})
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_a, **_k: {tuple(map(int, p)) for p in powered})
    monkeypatch.setattr(live_base, "transferable_items", lambda *_a: stock)
    monkeypatch.setattr(live_base, "pending_construction_items", lambda *_a, **_k: {})
    monkeypatch.setattr(live_base, "construction_entity_states", lambda _c, _s, _f, keys: {
        key: installed[key] for key in keys})
    monkeypatch.setattr(live_base, "network_generation_kw", lambda _c, _s, _f, point: 500 if point in powered else 0)
    monkeypatch.setattr(coverage, "active_material_ledger", lambda: None)
    monkeypatch.setattr(coverage, "_PENDING_POWER_BRIDGES", {})
    monkeypatch.setattr(coverage, "_submit", submit)
    monkeypatch.setattr(coverage, "_await_bot_built_infrastructure", await_install)
    monkeypatch.setattr(ab, "_top_up_solar_generation", lambda *_a, **_k: None)

    def extend():
        return coverage.extend_power(client, bridge, "nauvis", "player", target, lambda _: None,
                                     avoid_resources=False)

    with pytest.raises(MaterialShortage) as short:
        extend()
    assert short.value.required == {POLE: 1}
    assert short.value.details["remaining_bridge_bill"] == {POLE: 39}
    stock[POLE] = 11
    with pytest.raises(WorkStateSignal) as pending:
        extend()
    assert pending.value.details["remaining_bridge_bill"] == {POLE: 28}
    assert len(list(actions(submitted[0]))) == 11
    assert submitted[0]["phases"][0]["name"] == "power_bridge_prefix"
    with pytest.raises(WorkStateSignal, match="bots have the poles"):
        extend()
    assert len(submitted) == 1 and target not in powered

    for name, position in installed:
        installed[name, position] = "installed"
        powered.add(position)
    stock[POLE] = 28

    def finish(_c, _s, _f, placements, _emit, **_kwargs):
        if any(installed[key] == "pending" for key in placements):
            assert len(placements) == 28
            assert placements[0][1] == (108.5, 0.5)
            powered.add(target)

    monkeypatch.setattr(coverage, "_await_bot_built_infrastructure", finish)
    assert extend()
    assert len(submitted) == 2
    assert submitted[-1]["phases"][0]["name"] == "power_bridge"
    assert not {science._position(a) for a in actions(submitted[0])} & {
        science._position(a) for a in actions(submitted[1])}


def test_s99602_d151_d154_sibling_cutover_uses_installed_graph(monkeypatch):
    origin = (172, 25)
    old_belt, new_port, branch_plan, _ = science._branch_geometry(origin, 0)
    assert new_port == [164.5, 32.5, "south"]
    plan, ports, feeds = science._row_layout(GEAR, origin, 0, 1, {RED, GREEN, "inserter", "rail", "engine"}, consumer=RED)
    assert ports[RED] == [153.5, 31.5, "west"]
    part = "iron-plate"
    inlet, heading = feeds[part]
    sources = {part: [*science._after((*inlet, heading), -1), heading]}
    plan["phases"].append({"name": "feed_iron-plate", "actions": [science._ghost("transport-belt", inlet, heading)]})
    branch = {"slot": 0, "unit": 12002, "ack": None}
    gear = {"origin": origin, "ports": ports, "sources": sources, "branches": {"inserter": branch},
            "packets": [{"ack": science.plan_sha256(plan), "plan": plan}]}
    red_port = [151.5, -20.5, "west"]
    red = {"ports": {RED: red_port}, "sources": {GEAR: ports[RED]}, "packets": [{"ack": "verified"}]}
    record = {"rows": {GEAR: gear, RED: red}}
    session = SimpleNamespace(client=None, bridge=None)
    state = "pending"

    monkeypatch.setattr(science, "_load", lambda _: record)
    monkeypatch.setattr(science_feedstocks, "science_feedstock_endpoint", lambda *_a, **_k: tuple(sources[part]))
    monkeypatch.setattr(live_base, "construction_entity_states", lambda _c, _s, _f, keys: {
        key: "pending" if state == "splitter_only" and key[0] != "splitter" else
        "installed" if state == "splitter_only" else state for key in keys})
    observe = science._observe
    native_splice = (164.5, 31.5)
    splitter = (old_belt[0], old_belt[1] + 0.5)

    def native_readback(_session, targets, _ingredients):
        sample = next(a for a in targets if a["p"] == native_splice)
        if splitter not in sample["up"]:
            return {"reason": "disconnected_belt" if state == "pending" else "foreign_belt", "p": native_splice}
        assert sample["up"] == [splitter]
        return {"reason": "verified", "crafts": 16, "working": 0, "crafted_machines": 1}

    monkeypatch.setattr(science, "_observe_targets", native_readback)
    monkeypatch.setattr(science, "_observe", lambda s, row, item: observe(s, row, item) if item == GEAR else
                        {"reason": "verified", "crafts": 16})
    with pytest.raises(WorkStateSignal) as d151:
        research_operations._physical_pack_sources(session, {RED: 1}, {RED: red_port})
    assert d151.value.details["source_failure"]["reason"] == "disconnected_belt"
    assert d151.value.details["source_failure"]["position"] == native_splice

    branch["ack"] = science.plan_sha256(branch_plan)
    state = "splitter_only"
    assert research_operations._physical_pack_sources(session, {RED: 1}, {RED: red_port}) == {RED: red_port}
    state = "installed"
    assert research_operations._physical_pack_sources(session, {RED: 1}, {RED: red_port}) == {RED: red_port}
    assert gear["ports"] == {RED: [153.5, 31.5, "west"]}  # A read leaves the branch publication to its installer.


def test_newly_funded_lab_outranks_unchanged_wave15_site_waits(monkeypatch):
    owner = "belt_research_labs_0"
    red_port = [151.5, -20.5, "west"]
    lab_params = {"count": 1, "packs": {RED: 1}}
    pack_params = {"item": GREEN, "machines": 1, "stock_target": 1}
    extend_params = {"recipe": "iron-plate"}
    lab_wait = {"operation": "research_labs", "params": lab_params, "ok": False, "code": "material_shortage",
                "details": {"stage": owner, "required": {"lab": 1}}}
    green_wait = {"operation": "scale_production", "params": pack_params, "ok": False, "tick": 794724,
                  "need_id": f"science-line:{GREEN}", "code": "dedicated_science_site_wait",
                  "details": {"reason": "Owned expansion corridor is occupied", "site_bounds": [[10, 20], [30, 40]]}}
    mine_wait = {"operation": "extend", "params": extend_params, "ok": False, "tick": 794724,
                 "code": "district_expansion_unbuildable",
                 "details": {"cause": "no_second_site", "site_bounds": [[1, 2], [3, 4]], "required": {POLE: 4}}}
    red_receipt = {"operation": "scale_production", "params": {"item": RED}, "need_id": f"science-line:{RED}",
                   "ok": True, "code": "producing", "details": {"crafts": 16, "physical_outputs": {RED: red_port}}}
    history = [red_receipt, lab_wait, green_wait, mine_wait]
    grid = lab_grid_site((-30, -30))
    observation = {"available": True, "technology": {"science_packs": {RED: 1, GREEN: 1}}, "queue": [],
                   "labs": {"total": 0, "working": 0}, "owned_labs": {
                       "state": "pending", "target_count": 1, "committed": 1, "packs": [RED], "grid": grid}}
    board = {"targets": {RED: 1, GREEN: 1}, "needs": []}
    facts = {"enabled_recipes": {RED: True, GREEN: True}}
    base = {"options": [{"option_id": "op.extend.iron-plate", "family": "extend", "product": "iron-plate",
                        "need_id": "item:iron-plate", "params": extend_params, "features": {
                            "unbuildable_cause": "no_second_site", "terminal_extension_block": True}}],
            "needs": [{"need_id": "item:iron-plate", "condition": "available", "options": ["op.extend.iron-plate"]}]}
    projects = {owner: {"state": "ready"}}
    revisions = {10: "branch blockers", 1: "mine blockers"}
    observe_site = lambda bounds: revisions[bounds[0][0]]
    stock = {"lab": 1, POLE: 3}
    for failure in (green_wait, mine_wait):
        failure["site_retry_observation"] = site_retry_observation(failure, stock, projects, observe_site)

    lab_plan = {"phases": [{"actions": [science._ghost("lab", (0.5, 0.5))]}]}
    record = {"baseline_labs": 0, "packets": [{"count": 1, "id": owner, "plan": lab_plan,
                                              "sources": {RED: red_port}}]}
    use_source = {"verified": False}
    session = SimpleNamespace(client=None)
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", SimpleNamespace(path=Path("material.json")))
    monkeypatch.setattr(research_operations, "_read_belt_lab_record", lambda _: record)
    monkeypatch.setattr(live_base, "plan_construction_status", lambda *_a: {"remaining": {"lab": 1}})
    monkeypatch.setattr(coverage, "_owner_construction_stock", lambda *_a: stock)
    monkeypatch.setattr(science, "physical_science_output",
                        lambda *_a, **_k: tuple(red_port) if use_source["verified"] else None)

    def menu():
        selected = add_research_options(
            copy.deepcopy(base), board, observation, facts, ResearchObjective(), dedicated=True,
            lab_receipt=lab_wait, incremental_lab_history=history, construction_projects=projects,
            funded_lab_packet=lambda **params: research_operations.funded_belt_lab_packet(session, **params),
        )
        selected = dedicated_science_options(selected, board, facts, history, observation, measurement_only=False,
                                             incremental_lab_feeds=True, sequential_packs=True)
        apply_site_retry_facts(selected, history, 798365, stock, projects, observe_site)
        return selected

    def by_family(selected, family):
        return next(o for o in selected["options"] if o["family"] == family)["features"]

    assert "funded_ready" not in by_family(menu(), "research_labs")  # The bill alone cannot certify a source.
    use_source["verified"] = True
    stock["lab"] = 0
    assert "funded_ready" not in by_family(menu(), "research_labs")  # Native scope overrides the earlier menu snapshot.
    stock["lab"] = 1
    selected = menu()
    assert by_family(selected, "research_labs")["funded_ready"] is True
    assert next(o for o in selected["options"] if o["family"] == "research_labs")["row_bill"] == {"lab": 1}
    assert by_family(selected, "scale_production")["site_blocker"] == "corridor_occupied"
    assert by_family(selected, "scale_production")["unchanged_failure"] is True
    assert by_family(selected, "extend")["unchanged_failure"] is True

    rule = "mission.ops-no-blind-retry"
    policy = GuidedPolicy(99602, preferences=load_preferences(Path("docs/rl/laya_ops_guidelines.json")))
    dist = policy.distribution({"guidelines": [{"rule_id": rule}]}, selected)
    assert max(dist, key=lambda row: row["probability"])["option_id"] == "op.research_labs.1"

    revisions[10] = "corridor cleared"
    stock[POLE] = 4
    refreshed = menu()
    assert not by_family(refreshed, "scale_production")["site_blocker_unchanged"]
    assert not by_family(refreshed, "extend")["site_blocker_unchanged"]
    assert "terminal_extension_block" not in by_family(refreshed, "extend")
