# Path: tests/test_dedicated_intermediate_provider_replay.py | Purpose: Exercise one shared logistic provider through the normal operation entry points.
import copy
import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder, dedicated_science as science, finite_mall, live_base, science_feedstocks
from orchestrator import construction_coverage, foundation_plate_trunks
from orchestrator.operation_session import DeterministicSession
from orchestrator.work_state import WorkStateSignal
from planners.belt_bridge import DIRECTION_VECTORS
from planners.plan_validation import actions, validate_build_plan
from planners.recipe_data import ITEM_STACK_SIZES, LINE_RECIPES, MACHINE_CAPABILITIES, MACHINE_SPEEDS
from planners.transport_occupancy import Occupant, RouteOccupancy


CATALOG = Path(__file__).parent / "fixtures/player_recipe_catalog.json"


@pytest.fixture
def format_recipes():
    tables = LINE_RECIPES, MACHINE_CAPABILITIES, MACHINE_SPEEDS
    originals = copy.deepcopy(tables)
    catalog = json.loads(CATALOG.read_text())
    science.install_catalog_line_recipes(catalog)
    science.install_catalog_machines(catalog)
    try:
        yield science._graph(catalog, science_feedstocks.FEEDSTOCKS)
    finally:
        for table, original in zip(tables, originals, strict=True):
            table.clear()
            table.update(original)


@pytest.mark.parametrize("item", sorted(science.SHARED_INTERMEDIATES))
@pytest.mark.parametrize("legacy", [True, False])
def test_mall_request_grows_the_owned_row_and_builds_exactly_one_capped_provider(
        item, legacy, format_recipes, tmp_path, monkeypatch):
    _, inputs, consumers = format_recipes
    logged, installed = [], {}
    provider_ghosts, bars = {}, {}
    stack_size = json.loads(CATALOG.read_text())["stack_sizes"][item]
    monkeypatch.setitem(ITEM_STACK_SIZES, item, stack_size)
    session = object.__new__(DeterministicSession)
    session.ops_dedicated_science_lines = True
    session.shared_science_feedstocks_enabled = not legacy
    session.script_output = tmp_path
    session.episode_id = "c6-resumed-science"
    session.client = None
    session.emit = lambda _: None
    session.reference_point = (0, 0)
    journal = SimpleNamespace(returned_plans=lambda **_: logged, require_clear=lambda: None)
    session.invocations = journal
    session.bridge = SimpleNamespace(operation_invocations=journal, export_recipe_catalog=lambda **_: CATALOG)
    # This row's recorded input outlets are already installed in the fixture.
    monkeypatch.setattr(science_feedstocks, "FEEDSTOCKS", science_feedstocks.FEEDSTOCKS | set(inputs[item]))

    consumer = sorted(consumers[item])[0]
    allowed = {consumer} if legacy else {consumer, science.LOGISTIC_CONSUMER}
    plan, ports, feeds = science._row_layout(item, (0, 0), 0, 1, allowed, consumer=consumer)
    sources = {part: [*science._after((*point, heading), -1), heading]
               for part, (point, heading) in feeds.items()}
    for part, (point, heading) in feeds.items():
        plan["phases"].append({"name": f"feed_{part}", "actions": [science._ghost("transport-belt", point, heading)]})
    primary = ports[consumer].copy()
    per_machine = science._recipe_rate(item, 1)
    reserved = per_machine - 0.01
    row = {"origin": [0, 0], "sources": sources, "ports": ports, "tap_count": 0 if legacy else 1,
           "branches": {}, "packets": [{"count": 1, "plan": plan, "ack": science.plan_sha256(plan)}],
           "science_rates": {consumer: reserved}}
    if not legacy:
        row["logistic_slot"] = 0
    record = {"version": 2, "episode_id": session.episode_id, "rows": {item: row}}
    science._save(session, record)

    def install(plan):
        for a in actions(plan):
            point = science._position(a)
            if a["action_type"] == "remove_entity":
                installed.pop(point)
            elif a["entity"] == "passive-provider-chest":
                if a["action_type"] == "place_ghost":
                    assert "inventory_limit" not in a
                    assert point not in provider_ghosts
                    provider_ghosts[point] = a
                else:
                    assert installed[point]["entity"] == "passive-provider-chest"
                    assert a["action_type"] == "configure_entity"
                    assert a["configuration_preconditions"] == {"unit_number": 300}
                    assert a["inventory_limit"]["name"] == item
                    bars[point] = math.ceil(a["inventory_limit"]["count"] / stack_size) + 1
            elif a["action_type"] != "configure_entity":
                installed[point] = a

    install(plan)
    assert not any(a["entity"] in {"splitter", "passive-provider-chest"} for a in installed.values())

    def submit(_c, _b, _s, plan, owner, _emit, **_kw):
        validate_build_plan(plan)
        install(plan)
        receipt = {"ok": True, "tick": len(logged) + 1, "failed_placements": 0, "recipe_failures": 0}
        logged.append({"plan": plan, "report": receipt, "owner": owner})
        return receipt

    def signatures(_c, _s, _f, points):
        return {p: {"name": installed.get(p, {}).get("entity", "NONE"),
                    "direction": {"east": 4, "west": 12, "north": 0, "south": 8}.get(
                        installed.get(p, {}).get("direction")),
                    "output_priority": installed.get(p, {}).get("output_priority")} for p in points}

    def feed(*args, **kwargs):
        assert kwargs["demand_rate"] > 0 and kwargs.get("shared", False) is not legacy
        return tuple(sources[args[4]])

    monkeypatch.setattr(science_feedstocks, "ensure_science_feedstock", feed)
    monkeypatch.setattr(science_feedstocks, "_placeable", lambda *_: True)
    def absent_standing_provider(*_a, **kwargs):
        assert kwargs["reuse_standing"]
        raise autonomous_builder.ProductionPrerequisiteDeferred(
            "no standing cell in this replay", code="standing_mall_provider_unavailable", state="supply_wait",
        )

    monkeypatch.setattr(autonomous_builder, "produce_to_demand", absent_standing_provider)
    monkeypatch.setattr(autonomous_builder, "ensure_produced",
                        lambda *_a, **_k: pytest.fail("a permanent service duplicated the dedicated row"))
    monkeypatch.setattr(live_base, "construction_entity_states", lambda _c, _s, _f, keys: {
        key: "installed" if installed.get(key[1], {}).get("entity") == key[0] else
        "pending" if key[0] == "passive-provider-chest" and key[1] in provider_ghosts else "unplaced"
        for key in keys})
    monkeypatch.setattr(live_base, "entity_signatures_at", signatures)
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_: {
        t for a in installed.values() for t in science.entity_footprint_tiles(a)})
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot",
                        lambda *_: SimpleNamespace(occupancy=RouteOccupancy(())))
    monkeypatch.setattr(live_base, "deconstruction_tiles", lambda *_: set())
    monkeypatch.setattr(science, "_tap_health", lambda _s, p: {
        "found": installed.get(p, {}).get("entity") == "transport-belt", "unit": 11, "direction": 12})
    monkeypatch.setattr(science, "_observe_targets", lambda *_: {
        "reason": "verified", "crafts": 7, "working": 1, "crafted_machines": 1})
    monkeypatch.setattr(science, "_ensure_plan_construction_coverage", lambda *_a, **_k: None)
    monkeypatch.setattr(science, "assert_affordable", lambda *_a, **_k: None)
    monkeypatch.setattr(science, "retire_entities_via_bots", lambda _c, _b, _s, _f, p, *_a, **_k: install(p))
    monkeypatch.setattr(science, "_submit", submit)
    monkeypatch.setattr(foundation_plate_trunks, "_submit", submit)
    monkeypatch.setattr(construction_coverage, "ensure_logistic_coverage", lambda *_a, **_k: None)

    def health(_c, _s, _f, plan):
        entities = []
        directions = {"north": 0, "east": 4, "south": 8, "west": 12}
        for action in actions(plan):
            point = science._position(action)
            built = installed.get(point, {})
            row = {"found": action["entity"] == built.get("entity"), "deconstructing": False,
                   "direction": directions.get(built.get("direction"))}
            if action["entity"] == "inserter":
                x, y = point
                dx, dy = DIRECTION_VECTORS[action["direction"]]
                row.update(pickup_position={"x": x + dx, "y": y + dy},
                           drop_position={"x": x - 1.2 * dx, "y": y - 1.2 * dy},
                           status="working", electric_network_id=1, energy=100)
            elif action["entity"] == "passive-provider-chest":
                row.update(unit=300, inventory_slots=48, inventory_bar=bars.get(point, 49),
                           contents=[{"name": item, "count": 2}] if point in bars else [])
            entities.append(row)
        return {"entities": entities}

    monkeypatch.setattr(live_base, "plan_entity_health", health)
    monkeypatch.setattr(live_base, "logistic_network_ids", lambda _c, _s, positions: dict.fromkeys(positions, 1))

    def ready(call):
        for _ in range(8):
            try:
                return call()
            except WorkStateSignal as signal:
                assert signal.state == "constructing", signal
                if provider_ghosts:
                    assert not bars
                    installed.update(provider_ghosts)
                    provider_ghosts.clear()
        pytest.fail("owned provider did not reconcile")

    assert finite_mall.observe(session, item, 20)["reason"] == "dedicated_stock_provider"
    provider = ready(lambda: session._produce(item, 20))
    assert installed[provider]["entity"] == "passive-provider-chest"
    assert bars == {provider: 2}
    current = science._load(session)["rows"][item]
    assert current["ports"][consumer] == primary
    assert current["science_rates"] == {consumer: reserved}
    preferred = math.ceil((reserved + science.feeder_rate("inserter")) / per_machine)
    assert sum(p["count"] for p in current["packets"]) == (2 if item == "electronic-circuit" else preferred)
    if not legacy:
        assert next(a for a in installed.values() if a["entity"] == "splitter")["output_priority"] == "right"
    larger_target = stack_size + 1
    result = ready(lambda: finite_mall.execute(session, item=item, stock_target=larger_target))
    assert result["details"]["provider"] == provider
    assert result["details"]["provider_stock_target"] == larger_target
    assert result["details"]["science_reserved_per_second"] == reserved
    assert session._production_service(item, stock_target=larger_target, minimum_machines=1) == provider
    assert sum(a["entity"] == "passive-provider-chest" for a in installed.values()) == 1
    limits = [a["inventory_limit"]["count"] for entry in logged for a in actions(entry["plan"])
              if a["entity"] == "passive-provider-chest" and "inventory_limit" in a]
    assert limits == [20, larger_target]
    assert bars == {provider: 3}


def test_wave14_cable_provider_accepts_off_center_drop_on_recorded_chest_tile(monkeypatch):
    # The three failing jobs submitted this same legacy tap. The native
    # inserter prototype has a 1.2-tile drop reach at the recorded east facing.
    item = "copper-cable"
    row = {"ports": {"advanced-circuit": [75.5, 32.5, "south"], "electronic-circuit": [73.5, 31.5, "west"]},
           "packets": [], "logistic_side": "west", "logistic_target": 40}
    record = {"rows": {item: row}}
    receipts = []
    bridge = SimpleNamespace(operation_invocations=SimpleNamespace(returned_plans=lambda **_: receipts))
    session = SimpleNamespace(client=None, bridge=bridge, emit=lambda _: None)
    monkeypatch.setattr(construction_coverage, "ensure_logistic_coverage", lambda *_a, **_k: None)
    monkeypatch.setattr(foundation_plate_trunks, "_install", lambda *_a, **_k: True)
    arm = {"found": True, "status": "working", "pickup_position": {"x": 75.5, "y": 32.5},
           "drop_position": {"x": 72.9, "y": 32.5}}

    def health(_c, _s, _f, plan):
        assert [(a["entity"], science._position(a), a.get("direction")) for a in actions(plan)] == [
            ("inserter", (74.5, 32.5), "east"), ("passive-provider-chest", (73.5, 32.5), None)]
        return {"entities": [arm, {"found": True, "unit": 300}]}

    def submit(_c, _b, _s, plan, _owner, _emit, **kwargs):
        assert kwargs["require_funded"]
        action, = actions(plan)
        assert action["action_type"] == "configure_entity"
        assert action["configuration_preconditions"] == {"unit_number": 300}
        assert action["inventory_limit"]["count"] == 40
        report = {"ok": True, "tick": 753311, "failed_placements": 0, "recipe_failures": 0}
        receipts.append({"plan": plan, "report": report})
        return report

    monkeypatch.setattr(live_base, "plan_entity_health", health)
    monkeypatch.setattr(science, "_submit", submit)
    with pytest.raises(WorkStateSignal) as mismatch:
        science._provider_tap(session, item, row, record)
    assert mismatch.value.code == "dedicated_science_readback_required"
    assert receipts == []

    arm["drop_position"]["x"] = 73.3
    assert science._provider_tap(session, item, row, record) == (73.5, 32.5)
    assert science._provider_tap(session, item, row, record) == (73.5, 32.5)
    assert len(receipts) == 1


def test_wave14_circuit_provider_uses_another_owned_legacy_outlet(format_recipes, tmp_path, monkeypatch):
    item, origin = "electronic-circuit", (86, 39)
    consumers = ["advanced-circuit", "inserter", "productivity-module"]
    plan, ports, feeds = science._row_layout(item, origin, 0, 1, set(consumers), consumer=consumers[-1])
    outlets = {}
    for slot, consumer in enumerate(consumers[:-1]):
        belt, outlets[consumer], branch, _ = science._branch_geometry(origin, slot)
        plan["phases"][0]["actions"] = [
            a for a in actions(plan) if science._position(a) != belt
        ] + list(actions(branch))
    outlets.update(ports)
    assert list(outlets.values()) == [[78.5, 46.5, "south"], [75.5, 46.5, "south"], [73.5, 45.5, "west"]]
    sources = {part: [*science._after((*p, d), -1), d] for part, (p, d) in feeds.items()}
    for part, (point, heading) in feeds.items():
        plan["phases"].append({"name": f"feed_{part}", "actions": [science._ghost("transport-belt", point, heading)]})
    row = {"origin": list(origin), "ports": outlets, "sources": sources, "logistic_target": 7,
           "packets": [{"count": 1, "plan": plan, "ack": science.plan_sha256(plan)}]}
    record = {"version": 2, "episode_id": "wave14-replay", "rows": {item: row}}
    session = SimpleNamespace(client=None, bridge=SimpleNamespace(), emit=lambda _: None,
                              episode_id="wave14-replay", script_output=tmp_path)
    science._save(session, record)
    occupants = tuple(Occupant("live_entity", science.entity_footprint_tiles(a), name=a["entity"],
                               direction=a.get("direction")) for a in actions(plan))
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot",
                        lambda *_: SimpleNamespace(occupancy=RouteOccupancy(occupants)))
    # At the first recorded outlet, the two neighboring splitters occupy
    # opposite sides. One also discharges into the other side's chest tile.
    assert science._transport_conflict(None, {(79, 46), (80, 46)})
    assert science._transport_conflict(None, {(77, 46), (76, 46)})
    submitted = []

    def install(_c, _b, _s, _f, _name, placements, _emit, *, build):
        assert build
        submitted.extend(placements)
        raise WorkStateSignal("provider ghosts pending", code="science_source_construction", state="constructing",
                              classification="intended_difficulty")

    monkeypatch.setattr(construction_coverage, "ensure_logistic_coverage", lambda *_a, **_k: None)
    monkeypatch.setattr(foundation_plate_trunks, "_install", install)
    with pytest.raises(WorkStateSignal) as pending:
        science._provider_tap(session, item, row, record)
    assert pending.value.code == "science_source_construction"
    assert row["logistic_port"] == outlets["inserter"]
    pickup, arm, chest, direction = science._logistic_geometry(row, row["logistic_side"])
    assert (pickup, arm, chest, direction) == ((75.5, 46.5), (74.5, 46.5), (73.5, 46.5), "east")
    assert submitted == [science._ghost("inserter", arm, direction), science._ghost("passive-provider-chest", chest)]

    loaded = science._load(session)["rows"][item]
    assert loaded["ports"] == outlets
    # Reload and reorder keys. The persisted outlet binds the same provider.
    loaded["ports"] = dict(reversed(list(loaded["ports"].items())))
    assert science._logistic_geometry(loaded, loaded["logistic_side"]) == (pickup, arm, chest, direction)


def test_wave14_red_pack_funding_wait_precedes_lab_grid_commissioning(format_recipes, tmp_path, monkeypatch):
    from orchestrator.parts_mall import MaterialShortage
    from planners.research_labs import lab_grid_site
    from training.laya_research import ResearchObjective, add_research_options, dedicated_science_options

    red, gear = "automation-science-pack", "iron-gear-wheel"
    poles = "medium-electric-pole"
    session = SimpleNamespace(client=None, bridge=SimpleNamespace(export_recipe_catalog=lambda **_: CATALOG),
                              emit=lambda _: None, reference_point=(0, 0), script_output=tmp_path,
                              episode_id="wave14-red", foundation_plate_trunks_enabled=True)
    targets = {red: 1, "logistic-science-pack": 1}
    board = {"targets": targets, "needs": []}
    facts = {"enabled_recipes": dict.fromkeys(targets, True)}
    observation = {"available": True, "technology": {"science_packs": targets}, "queue": [],
                   "labs": {"total": 0, "working": 0}, "owned_labs": {
                       "state": "unowned", "baseline_labs": 0, "committed": 0, "packs": [],
                       "grid": lab_grid_site((-30, -30))}}
    params = {"item": red, "machines": 1, "stock_target": 1}
    history = []

    def options():
        menu = add_research_options({"options": []}, board, observation, facts, ResearchObjective(),
                                    dedicated=True, incremental_lab_history=history)
        return dedicated_science_options(menu, board, facts, history, observation, measurement_only=False,
                                         incremental_lab_feeds=True, sequential_packs=True)["options"]

    def feed(_c, _b, _s, _f, item, _position, _emit, *, source_key, **_kwargs):
        if source_key == gear:
            return (150.5, 21.5, "south")
        assert (item, source_key) == ("copper-plate", red)
        return (137.5, -90.5, "south")

    def block_gear(_session, item, _row, _sources, _consumers, _needed, _record, **_kwargs):
        assert item == gear
        raise MaterialShortage("dedicated_science_iron-gear-wheel_0",
                               {"assembling-machine-1": 5, poles: 27}, {"assembling-machine-1": 4, poles: 8})

    monkeypatch.setattr(science_feedstocks, "ensure_science_feedstock", feed)
    monkeypatch.setattr(science, "_build_packet", block_gear)
    with pytest.raises(MaterialShortage) as blocked:
        science.advance_science_line(session, **params)
    assert blocked.value.details["required"] == {"assembling-machine-1": 5, poles: 27}
    attempt = {"operation": "scale_production", "need_id": f"science-line:{red}", "params": params}
    history.append({**attempt, "ok": False, "code": blocked.value.code, "details": blocked.value.details})
    assert [option["option_id"] for option in options()] == [f"op.scale_production.dedicated.{red}.1"]
    assert science.physical_science_output(session, red) is None

    history.append({**attempt, "ok": True, "code": "producing", "details": {
        "crafts": 1, "machines": 1, "physical_outputs": {red: [151.5, -20.5, "west"]}}})
    lab, = (option for option in options() if option["family"] == "research_labs")
    assert lab["params"] == {"count": 1, "packs": {red: 1}}


@pytest.mark.parametrize(("variant", "cable_provider"), [
    ("incremental-lab-feeds", 0),  # control
    ("sequential-packs", 0),
    ("seq-shared", 0),
    ("seq-shared", 40),
])
def test_wave13_stock_request_reserves_science_within_the_single_cable_lane(
        variant, cable_provider, format_recipes, tmp_path, monkeypatch):
    cable, circuit = "copper-cable", "electronic-circuit"
    variants = CATALOG.parents[2] / "docs/rl/laya_variants"
    settings = json.loads((variants / f"ops-dedicated-science-{variant}.json").read_text())["settings"]
    session = object.__new__(DeterministicSession)
    session.ops_dedicated_science_lines = settings["ops_dedicated_science_lines"]
    session.shared_science_feedstocks_enabled = settings.get("ops_shared_science_feedstocks", False)
    session.script_output = tmp_path
    session.client = None
    session.emit = lambda _: None
    session.reference_point = (0, 0)
    session.episode_id = "wave13-replay"
    session.bridge = SimpleNamespace(export_recipe_catalog=lambda **_: CATALOG)

    copper_port, iron_port, cable_port = [1.5, 2.5, "east"], [4.5, 5.5, "east"], [73.5, 31.5, "west"]
    cable_row = {"packets": [{"count": 1}, {"count": 3}], "sources": {"copper-plate": copper_port},
                 "ports": {circuit: cable_port, "advanced-circuit": [75.5, 32.5, "south"]}}
    if cable_provider:
        cable_row.update(logistic_target=cable_provider,
                         science_rates={"advanced-circuit": 1 / 3, circuit: 6.0})
    circuit_row = {"packets": [{"count": 1}], "sources": {"iron-plate": iron_port, cable: cable_port},
                   "ports": {"advanced-circuit": [78.5, 46.5, "south"], "inserter": [75.5, 46.5, "south"],
                             "productivity-module": [73.5, 45.5, "west"]}}
    record = {"rows": {cable: cable_row, circuit: circuit_row}}
    circuits, preferred = science._shared_demand(circuit, circuit_row, record, None, None, 4)
    assert sum(circuits.values()) == pytest.approx(4 / 3)
    assert math.ceil(preferred / science._recipe_rate(circuit, 1)) == 3
    _, failed = science._shared_demand(cable, cable_row, record, circuit, science._recipe_rate(circuit, 3, cable),
                                     cable_provider)
    assert failed == pytest.approx(9 + 1 / 3 + (science.feeder_rate("inserter") if cable_provider else 0))

    def build(_session, item, row, _sources, _consumers, wanted, _record, **_kwargs):
        assert item == circuit and wanted == 2
        row["packets"].append({"count": 1})

    def feed(_client, _bridge, _surface, _force, part, *_args, **kwargs):
        assert kwargs.get("shared", False) == session.shared_science_feedstocks_enabled
        return {"copper-plate": copper_port, "iron-plate": iron_port}[part]

    provider = (11.5, 12.5)
    monkeypatch.setattr(science, "_load", lambda _: record)
    monkeypatch.setattr(science, "_save", lambda *_: None)
    monkeypatch.setattr(science, "_build_packet", build)
    monkeypatch.setattr(science, "_reconcile", lambda *_: None)
    monkeypatch.setattr(science, "_observe", lambda *_: {
        "reason": "verified", "crafts": 1, "working": 1, "crafted_machines": 1})
    monkeypatch.setattr(science, "_consumer_port", lambda _s, _i, row, _r, product: row["ports"][product])
    taps = []
    monkeypatch.setattr(science, "_provider_tap", lambda *_: taps.append(provider) or provider)
    monkeypatch.setattr(science, "_delivering_provider", lambda *_: taps[-1] if taps else None)
    monkeypatch.setattr(science_feedstocks, "ensure_science_feedstock", feed)

    # The stock request was op.produce.electronic-circuit on all three arms.
    assert session._produce(circuit, 4) == provider
    assert session._produce(circuit, 4) == provider
    assert sum(p["count"] for p in circuit_row["packets"]) == 2
    assert circuit_row["science_rates"] == circuits
    assert cable_row["science_rates"][circuit] == 6.0
    _, admitted = science._shared_demand(cable, cable_row, record, None, None, cable_provider)
    assert admitted < science.ROW_BELT_CAPACITY
