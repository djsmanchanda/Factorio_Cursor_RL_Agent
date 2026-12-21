# Path: tests/test_dedicated_science.py | Purpose: Verify dedicated row reachability, fan-out, resumption and physical output proof.
import copy
import json
import math
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest

from orchestrator import dedicated_science as science
from orchestrator import live_base, science_feedstocks
from orchestrator.work_state import WorkStateSignal
from planners.belt_bridge import DIRECTION_VECTORS
from planners.plan_validation import actions, validate_build_plan
from planners.recipe_data import LINE_RECIPES, MACHINE_CAPABILITIES, MACHINE_SPEEDS
from planners.transport_occupancy import Occupant, RouteOccupancy

pytestmark = pytest.mark.deterministic
CATALOG = Path(__file__).parent / "fixtures/player_recipe_catalog.json"


@pytest.fixture
def graph(monkeypatch):
    # The deterministic session normally installs its force's assembler capabilities.
    dictionaries = (LINE_RECIPES, MACHINE_CAPABILITIES, MACHINE_SPEEDS)
    snapshots = [copy.deepcopy(data) for data in dictionaries]
    try:
        catalog = json.loads(CATALOG.read_text())
        science.install_catalog_line_recipes(catalog)
        science.install_catalog_machines(catalog)
        yield science._graph(catalog, science_feedstocks.FEEDSTOCKS)
    finally:
        for data, snapshot in zip(dictionaries, snapshots, strict=True):
            data.clear()
            data.update(snapshot)


def fake_survey(monkeypatch, occupied):
    def survey(*_, **kwargs):
        return SimpleNamespace(occupancy=RouteOccupancy(tuple(occupied)))

    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", survey)
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda *_: 5)


@pytest.mark.integration
def test_return_bridge_turns_into_the_preserved_outlet_when_straight_approach_is_blocked(monkeypatch):
    occupied = [
        Occupant("live_entity", frozenset({(1, 3)}), name="transport-belt", direction="south"),
        Occupant("live_entity", frozenset({(-1, 3)}), name="transport-belt", direction="west"),
    ]
    fake_survey(monkeypatch, occupied)
    kwargs = dict(source=(5.5, 0.5), source_heading="west", destination=(0.5, 3.5), heading="west",
                  owner="copper-cable", reserved_plan=science._plan([]))
    bridge = science.plan_new_belt_link(None, "nauvis", allow_destination_turn=True, **kwargs)
    validate_build_plan(science._plan([{"name": "return", "actions": bridge}]))
    assert bridge[-1] == science._ghost("transport-belt", (0.5, 3.5), "west")
    assert (science._position(bridge[-2]), bridge[-2]["direction"]) in {
        ((0.5, 2.5), "south"), ((0.5, 4.5), "north"),
    }
    assert not any(science.entity_footprint_tiles(action) & {(1, 3), (-1, 3)} for action in bridge)
    for tile in ((0, 2), (0, 4)):
        occupied.append(Occupant("live_entity", frozenset({tile}), name="pipe"))
    with pytest.raises(WorkStateSignal, match="no legal approach"):
        science.plan_new_belt_link(None, "nauvis", allow_destination_turn=True, **kwargs)


def test_four_pack_closure_real_routes_and_straight_trunks(monkeypatch, graph):
    _, inputs, consumers = graph
    built = set()

    def visit(item):
        if item in science_feedstocks.FEEDSTOCKS or item in built:
            return
        for predecessor in inputs[item]:
            visit(predecessor)
        origin = (0, 0)
        plan, ports, feeds = science._row_layout(item, origin, 0, 2, consumers.get(item, set()))
        assert set(ports) == {item}
        assert all(a["entity"] != "splitter" for a in actions(plan))
        sources = {}
        occupied = []
        fake_survey(monkeypatch, occupied)
        for ingredient, (p, heading) in feeds.items():
            dx, dy = DIRECTION_VECTORS[heading]
            # The producer belt outlet sits four tiles back along its supply lane.
            source = (p[0] - dx * 4, p[1] - dy * 4)
            if len(feeds) == 3 and heading == "east":
                source = (p[0] - 7, p[1] + 6)
            sources[ingredient] = [*source, heading]
            occupied.append(
                Occupant(
                    "live_entity",
                    frozenset({(int(source[0] // 1), int(source[1] // 1))}),
                    name="transport-belt",
                    direction=heading,
                )
            )
            link = science.plan_new_belt_link(
                None,
                "nauvis",
                source=(source[0] + dx, source[1] + dy),
                source_heading=heading,
                destination=p,
                heading=heading,
                owner=item,
                reserved_plan=plan,
            )
            plan["phases"].append({"name": "feed_" + ingredient, "actions": link})
        assert all("chest" not in a["entity"] for a in actions(plan))
        validate_build_plan(plan)
        extension, _, _ = science._row_layout(item, origin, 2, 1, set())
        row = {
            "origin": list(origin),
            "sources": sources,
            "ports": ports,
            "packets": [
                {"count": 2, "plan": plan, "ack": science.plan_sha256(plan)},
                {"count": 1, "plan": extension, "ack": None},
            ],
        }
        science._hardware(row, item)
        record = {"version": 2, "episode_id": "fixture", "rows": {item: row}}
        assert science.decode_science_record(json.dumps(record, sort_keys=True).encode(), "fixture") == record
        # Drop the first connecting belt while leaving all the producer identities in place.
        damaged = copy.deepcopy(record)
        damaged["rows"][item]["packets"][0]["plan"]["phases"][1]["actions"].pop(0)
        damaged["rows"][item]["packets"][0]["ack"] = science.plan_sha256(damaged["rows"][item]["packets"][0]["plan"])
        with pytest.raises(ValueError):
            science.decode_science_record(json.dumps(damaged).encode(), "fixture")
        built.add(item)

    for pack in science.MINING_PRODUCTIVITY_PACKS:
        visit(pack)
    assert {
        "rail",
        "electric-furnace",
        "engine-unit",
        "productivity-module",
        "copper-cable",
        "electronic-circuit",
    } <= built


@pytest.mark.integration
@pytest.mark.lua
@pytest.mark.skipif(shutil.which("factorio") is None, reason="needs Factorio 2.1 with Space Age")
def test_bots_build_science_graph_and_lab_consumes_all_packs(tmp_path, graph):
    """Prepared feedstocks and counted transfers isolate assembly from inter-row routing."""
    from training.laya_factory_status import compile_status
    from training.laya_research import SCIENCE_PACKS, dedicated_science_options
    from training.laya_science_frontier import science_supply_graph

    recipes, inputs, _ = graph
    # Adapt the deterministic catalog fixture to the observation format.
    catalog = {name: {**recipes[name], "machine_speeds": {"assembling-machine-1": .5},
                      "products": [dict(p, probability=1) for p in recipes[name]["products"]]}
               for name in inputs}
    packs = dict.fromkeys(SCIENCE_PACKS, 1)
    facts = dict(tick=0, mods={"base": "2.1"}, surface="nauvis", force="player", recipe_observations=catalog)
    state = dict(available=True, previous=dict(tick=0, mods=facts["mods"], completed=False, packs=packs))
    board = compile_status(facts, dict.fromkeys(packs, .25))
    supply = science_supply_graph(board, facts, {}, state)
    menu = dedicated_science_options({"options": []}, board, facts, [], None, measurement_only=False,
                                     sequential_packs=True, incremental_lab_feeds=True, supply_graph=supply)
    assert {o["product"] for o in menu["options"]} == set(packs)
    rows = []
    raw = set()
    for index, item in enumerate(supply):
        origin = (-23 + 14 * (index % 4), -27 + 15 * (index // 4))
        plan, outlets, feeds = science._row_layout(item, origin, 0, 1, set())
        validate_build_plan(plan)
        raw.update(feeds.keys() - supply.keys())
        rows.append(dict(item=item, origin=origin, actions=list(actions(plan)), feeds=feeds, output=outlets[item][:2]))
    assert raw == {"iron-plate", "copper-plate", "steel-plate", "stone", "stone-brick", "plastic-bar", "sulfur"}
    assert len(rows) == 16

    from tests.support.science_factory import native_science

    design = dict(rows=rows, packs=packs, raw=dict.fromkeys(sorted(raw), True))
    output = native_science(tmp_path, CATALOG.parent / "science_supply.lua", design, 72001)
    result = json.loads(output.split("SCIENCE 72000 ")[1].splitlines()[0])
    assert result["ghosts"] == 0 and result["progress"] > 0
    assert set(result["produced"]) == set(supply) and min(result["produced"].values()) > 0
    assert set(result["consumed"]) == set(packs) and min(result["consumed"].values()) > 0


@pytest.mark.parametrize("item", ["iron-gear-wheel", "electronic-circuit", "copper-cable"])
def test_first_consumer_keeps_its_trunk_when_second_consumer_requests_a_splitter(monkeypatch, tmp_path, graph, item):
    from orchestrator.parts_mall import MaterialShortage
    from orchestrator.recoverable_retirement import RecoverableRetirementPending

    _, _, consumers = graph
    first, second, *later = sorted(consumers[item])
    plan, ports, feeds = science._row_layout(item, (0, 0), 0, 1, consumers[item], consumer=first)
    sources = {ingredient: [*science._after((*point, heading), -1), heading]
               for ingredient, (point, heading) in feeds.items()}
    for ingredient, (point, heading) in feeds.items():
        plan["phases"].append({"name": f"feed_{ingredient}", "actions": [science._ghost("transport-belt", point, heading)]})
    primary = ports[first].copy()
    row = {"origin": [0, 0], "sources": sources, "ports": ports, "tap_count": len(consumers[item]) - 1,
           "branches": {}, "packets": [{"count": 1, "plan": plan, "ack": science.plan_sha256(plan)}]}
    record = {"version": 2, "episode_id": "fixture", "rows": {item: row}}
    history = []
    bridge = SimpleNamespace(operation_invocations=SimpleNamespace(returned_plans=lambda **_: history))
    session = SimpleNamespace(script_output=tmp_path, episode_id="fixture", client=None, bridge=bridge, emit=lambda _: None)
    installed = {(a["entity"], science._position(a)): a for a in actions(plan)}
    ordered = set()
    funded = False
    coverage = []
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", lambda *_: SimpleNamespace(
        occupancy=RouteOccupancy(tuple(Occupant("live_entity", science.entity_footprint_tiles(a),
                                                 name=a["entity"], direction=a.get("direction"))
                                       for a in installed.values()))))
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_: {
        tile for a in installed.values() for tile in science.entity_footprint_tiles(a)
    })
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda *_: 5)
    monkeypatch.setattr(live_base, "construction_entity_states",
                        lambda _c, _s, _f, targets: {p: "installed" if p in installed else "unplaced" for p in targets})
    monkeypatch.setattr(live_base, "deconstruction_tiles", lambda *_: ordered)
    monkeypatch.setattr(science, "_tap_health", lambda _s, p: {
        "found": ("transport-belt", p) in installed, "unit": 11, "direction": 12,
    })
    monkeypatch.setattr(science, "_ensure_plan_construction_coverage",
                        lambda *a, reserved_tiles: coverage.append(reserved_tiles))
    monkeypatch.setattr(science, "_observe_targets", lambda *_: {"reason": "verified"})

    def fund(_c, _s, _f, plan, owner, _emit, *, reserve_project):
        assert reserve_project
        if not funded:
            raise MaterialShortage(owner, {"splitter": 1}, {})

    def retire(_c, _b, _s, _f, plan, _owner, _emit, *, await_completion):
        belt, = actions(plan)
        assert not await_completion and belt["action_type"] == "remove_entity" and coverage
        ordered.add(tuple(map(math.floor, science._position(belt))))
        raise RecoverableRetirementPending()

    def submit(_c, _b, _s, plan, _owner, _emit, *, require_funded, **_kw):
        assert require_funded
        for a in actions(plan):
            assert a["action_type"] == "place_ghost"
            installed[a["entity"], science._position(a)] = a
        receipt = {"ok": True, "tick": 2, "failed_placements": 0, "recipe_failures": 0}
        history.append({"plan": plan, "report": receipt})
        return receipt

    monkeypatch.setattr(science, "assert_affordable", fund)
    monkeypatch.setattr(science, "retire_entities_via_bots", retire)
    monkeypatch.setattr(science, "_submit", submit)
    science._save(session, record)
    assert science._consumer_port(session, item, row, record, first) == primary
    assert not any(entity == "splitter" for entity, _ in installed)
    assert science._branch_apron_tiles(row)

    with pytest.raises(MaterialShortage):
        science._consumer_port(session, item, row, record, second)
    assert not ordered and not history and row["ports"] == {first: primary}
    funded = True
    record = science._load(session)
    row = record["rows"][item]
    for _ in range(2):  # Order the belt once, then wait while the bot recovers it.
        with pytest.raises(WorkStateSignal, match="dedicated_science_construction"):
            science._reconcile(session, item, row, record)
    assert len(ordered) == 1 and not history
    tile, = ordered
    del installed["transport-belt", (tile[0] + 0.5, tile[1] + 0.5)]
    ordered.clear()
    with pytest.raises(WorkStateSignal, match="dedicated_science_construction"):
        science._reconcile(session, item, row, record)
    assert len(history) == 1 and row["ports"] == {first: primary}

    # Replay the returned layout receipt across the window before the row saved its ack.
    row["branches"][second]["ack"] = None
    science._save(session, record)
    record = science._load(session)
    row = record["rows"][item]
    science._reconcile(session, item, row, record)
    branch = science._consumer_port(session, item, row, record, second)
    assert branch[2] == "south" and row["ports"][first] == primary and len(history) == 1
    assert sum(entity == "splitter" for entity, _ in installed) == 1
    claims = science._plan([{"name": "claims", "actions": list(science._claimed_actions(record))}])
    link = science.plan_new_belt_link(
        session.client, science.SURFACE, source=science._after(branch), source_heading="south",
        destination=science._after(branch, 6), heading="south", owner=second, reserved_plan=claims,
    )
    assert science._position(link[-1]) == science._after(branch, 6)
    assert science._hardware(row, item)
    expected_ports = {first: primary, second: branch}
    if later:
        third = later[0]
        with pytest.raises(WorkStateSignal, match="dedicated_science_construction"):
            science._consumer_port(session, item, row, record, third)
        tile, = ordered
        del installed["transport-belt", (tile[0] + 0.5, tile[1] + 0.5)]
        ordered.clear()
        with pytest.raises(WorkStateSignal, match="dedicated_science_construction"):
            science._reconcile(session, item, row, record)
        science._reconcile(session, item, row, record)
        expected_ports[third] = row["ports"][third]
        assert len(history) == sum(entity == "splitter" for entity, _ in installed) == 2
    extension = science._build_packet(session, item, row, sources, consumers[item], 2, record)
    assert extension["count"] == 1
    assert science._load(session)["rows"][item]["ports"] == expected_ports


@pytest.mark.parametrize("enabled", [False, True])
def test_shared_feedstock_factor_reaches_the_source_request_only_when_enabled(monkeypatch, tmp_path, graph, enabled):
    session = SimpleNamespace(script_output=tmp_path, episode_id="fixture", emit=lambda _: None,
                              reference_point=(0, 0), client=object(),
                              bridge=SimpleNamespace(export_recipe_catalog=lambda **kw: CATALOG),
                              shared_science_feedstocks_enabled=enabled)
    calls = []

    def ensure(*args, **kwargs):
        calls.append(kwargs)
        raise RuntimeError("stop at the first source request")

    monkeypatch.setattr(science_feedstocks, "ensure_science_feedstock", ensure)
    with pytest.raises(RuntimeError, match="first source request"):
        science.advance_science_line(session, item="automation-science-pack")
    assert calls[0] == {"source_key": calls[0]["source_key"], **({"shared": True} if enabled else {})}


def test_public_operation_advances_one_prerequisite_then_resumes(monkeypatch, tmp_path, graph):
    session = SimpleNamespace(
        script_output=tmp_path,
        episode_id="fixture",
        emit=lambda _: None,
        reference_point=(0, 0),
        client=object(),
        bridge=SimpleNamespace(export_recipe_catalog=lambda **kw: CATALOG),
    )
    installed = set()
    occupied = []
    sources = {
        ("iron-plate", "iron-gear-wheel"): (0.5, -6.5, "east"),
        ("copper-plate", "automation-science-pack"): (0.5, -18.5, "east"),
    }
    monkeypatch.setattr(
        science_feedstocks,
        "ensure_science_feedstock",
        lambda c, b, s, f, item, ref, emit, source_key: sources[item, source_key],
    )
    monkeypatch.setattr(
        science_feedstocks,
        "science_feedstock_endpoint",
        lambda c, b, s, f, item, source_key, **_: sources.get((item, source_key)),
    )
    fake_survey(monkeypatch, occupied)
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_: set().union(*(o.tiles for o in occupied)))

    def find_sites(c, s, anchors, *args, **kwargs):
        return {a: (10, len(installed) // 3) for a in anchors}

    monkeypatch.setattr(live_base, "find_clear_areas", find_sites)
    monkeypatch.setattr(
        live_base,
        "construction_entity_states",
        lambda c, s, f, points: {p: "installed" if p in installed else "unplaced" for p in points},
    )
    monkeypatch.setattr(science, "active_material_ledger", lambda: None)

    def submit(c, b, s, plan, owner, emit, **kw):
        assert kw["require_funded"]
        for a in actions(plan):
            assert a["action_type"] == "place_ghost"
            installed.add((a["entity"], science._position(a)))
            occupied.append(
                Occupant(
                    "live_entity",
                    science.entity_footprint_tiles(a),
                    name=a["entity"],
                    direction=a.get("direction"),
                    underground_type=a.get("underground_type"),
                )
            )
        return {"ok": True, "tick": 1, "failed_placements": 0, "recipe_failures": 0}

    monkeypatch.setattr(science, "_submit", submit)
    observed = {"reason": "verified", "crafts": 5, "working": 1, "crafted_machines": 1}
    monkeypatch.setattr(science, "_observe", lambda *args: observed)
    root = "automation-science-pack"
    for expected in ("iron-gear-wheel", root):
        with pytest.raises(WorkStateSignal) as exc:
            science.advance_science_line(session, item=root, stock_target=50000)
        assert (exc.value.code, exc.value.details["item"]) == ("dedicated_science_construction", expected)
    receipt = science.advance_science_line(session, item=root, stock_target=50000)
    assert receipt["ok"] and receipt["details"]["crafts"] == 5
    assert list(science.physical_science_output(session, root)) == receipt["details"]["physical_outputs"][root]
    flow = {"machines": [{"position": [1.5, 2.5], "status": "item_ingredient_shortage",
                          "inlets": {"copper-plate": {"missing": 1, "belt": {"items": 0},
                                                     "inserter": {"status": "waiting_for_source_items"}}}}],
            "sources": {"copper-plate": {"items": 0}}, "outlets": {root: {"items": 0}}}
    observed.update(reason="first_craft", flow=flow)
    assert science.physical_science_output(session, root) is None
    with pytest.raises(WorkStateSignal) as exc:
        science.advance_science_line(session, item=root, stock_target=50000)
    assert exc.value.code == "dedicated_science_first_craft"
    assert exc.value.details["item"] == "iron-gear-wheel"
    assert exc.value.details["flow"] == flow
    from training.laya_research import dedicated_science_options

    menu = dedicated_science_options(
        {"options": [], "needs": []}, {"targets": {root: 1}}, {"enabled_recipes": {root: True}},
        [{"operation": "scale_production", "params": {"item": root}, "need_id": f"science-line:{root}",
          "ok": False, "code": exc.value.code, "details": exc.value.details}],
        None, measurement_only=False,
    )
    assert menu["options"][0]["operation_preview"] == {"blocked_row": "iron-gear-wheel", "flow": flow}
    observed.update(reason="verified")
    sources.clear()
    assert science.physical_science_output(session, root) is None


def test_outlet_depends_on_acknowledged_hardware_at_every_stage(monkeypatch):
    from itertools import product

    gear, pack = "iron-gear-wheel", "automation-science-pack"
    outlet = [13.5, 39.5, "west"]
    gear_port = [9.5, -25.5, "west"]
    rows = {
        gear: {"sources": {}, "ports": {pack: gear_port}},
        pack: {"sources": {gear: gear_port}, "ports": {pack: outlet}},
    }
    monkeypatch.setattr(science, "_load", lambda _: {"rows": rows})
    counts_by_row = product(range(3), repeat=2)
    extensions_by_row = product([False, True], repeat=2)
    for counts, pending, damaged in product(counts_by_row, extensions_by_row, [None, gear, pack]):
        installed = dict(zip((pack, gear), counts, strict=True))
        for (item, count), extending in zip(installed.items(), pending, strict=True):
            rows[item]["packets"] = [{"ack": str(i)} for i in range(count)]
            if extending or not count:
                rows[item]["packets"].append({"ack": None})
        before = copy.deepcopy(rows)

        def observe(session, row, item):
            assert row["packets"] == before[item]["packets"][: installed[item]]
            return {"reason": "hardware" if damaged == item else "verified"}

        monkeypatch.setattr(science, "_observe", observe)
        expected = tuple(outlet) if all(counts) and damaged is None else None
        assert science.physical_science_output(None, pack) == expected
        assert rows == before


@pytest.mark.parametrize("obstacle", ["belt_at_first_tile", "belt_points_into_second_tile", "owned_future_outlet"])
def test_unconnectable_output_retries_another_clear_site(monkeypatch, tmp_path, graph, obstacle):
    item = "automation-science-pack"
    # The planner interprets sites as the top-left corner of its surveyed box.
    # The first clear box yields origin (0,0); the second yields (20,0).
    monkeypatch.setattr(
        live_base, "find_clear_areas", lambda c, s, anchors, *a, **kw: {anchors[0]: (-6, -3), anchors[1]: (14, -3)}
    )
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_: set())
    occupied = []
    record = {"version": 2, "episode_id": "fixture", "rows": {}}
    if obstacle == "owned_future_outlet":
        # No underlying ghost or entity. The other row's future consumer owns its apron.
        record["rows"]["other"] = {"ports": {"future": [-2.5, 8.5, "north"]}, "packets": []}
    else:
        tile = (-2, 6) if obstacle == "belt_at_first_tile" else (-3, 7)
        occupied.append(Occupant("live_entity", frozenset({tile}), name="transport-belt", direction="north"))
    fake_survey(monkeypatch, occupied)
    sources = {"copper-plate": [18.5, -9.5, "south"], "iron-gear-wheel": [3.5, 2.5, "east"]}
    session = SimpleNamespace(script_output=tmp_path, episode_id="fixture", client=None)
    science._build_packet(session, item, None, sources, set(), 1, record)
    assert record["rows"][item]["origin"] == [20, 0]


def test_new_gear_feed_routes_around_district_tiles(monkeypatch, tmp_path, graph):
    session = SimpleNamespace(script_output=tmp_path, episode_id="fixture", client=None,
                              bridge=SimpleNamespace())
    fake_survey(monkeypatch, [])
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_: set())
    monkeypatch.setattr(live_base, "find_clear_areas",
                        lambda _c, _s, anchors, *a, **kw: {anchors[0]: (10, 0)})
    district = set()
    monkeypatch.setattr(science, "_district_reserved_tiles", lambda _bridge: district)
    item = "iron-gear-wheel"
    sources = {"iron-plate": [0.5, -6.5, "east"]}

    def plan():
        record = {"version": 2, "episode_id": "fixture", "rows": {}}
        return science._build_packet(session, item, None, sources, {"automation-science-pack"}, 1, record)["plan"]

    open_plan = plan()
    feed = next(phase["actions"] for phase in open_plan["phases"] if phase["name"] == "feed_iron-plate")
    district.update(science.entity_footprint_tiles(feed[len(feed) // 2]))
    assert science._footprint(open_plan) & district
    assert science._footprint(plan()).isdisjoint(district)


@pytest.mark.integration
@pytest.mark.parametrize("item", ["chemical-science-pack", "production-science-pack"])
def test_three_lane_science_row_uses_side_approach_at_its_clear_site(monkeypatch, tmp_path, graph, item):
    plan, _, feeds = science._row_layout(item, (0, 0), 0, 1, set())
    sources = {}
    for ingredient, (p, heading) in feeds.items():
        dx, dy = DIRECTION_VECTORS[heading]
        distance = 3 if heading == "north" else 5
        sources[ingredient] = [p[0] - distance * dx, p[1] - distance * dy, heading]
        if heading == "east":
            sources[ingredient][1] += 6
    north_feed = next(p for p, heading in feeds.values() if heading == "south")
    blocked = (math.floor(north_feed[0]), math.floor(north_feed[1]) - 1)
    fake_survey(monkeypatch, [Occupant("live_entity", frozenset({blocked}), name="pipe")])
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_: {blocked})
    left = min(x for x, _ in science._footprint(plan)) - 3
    monkeypatch.setattr(live_base, "find_clear_areas", lambda _c, _s, anchors, *a, **kw: {
        anchors[0]: (left, -3),
    })
    session = SimpleNamespace(script_output=tmp_path, episode_id="fixture", client=None)
    record = {"version": 2, "episode_id": "fixture", "rows": {}}
    packet = science._build_packet(session, item, None, sources, set(), 1, record)
    assert record["rows"][item]["origin"] == [0, 0]
    assert blocked not in science._footprint(packet["plan"])
    feed = next(phase["actions"] for phase in packet["plan"]["phases"]
                if science._position(phase["actions"][-1]) == north_feed)
    assert feed[-2]["direction"] in {"east", "west"}
    assert feed[-1]["direction"] == "south"


@pytest.mark.parametrize("prior_dispatch", [False, True])
def test_overlapped_gear_draft_requires_a_clear_dispatch_history(monkeypatch, tmp_path, prior_dispatch):
    item = "iron-gear-wheel"
    old_belt = science._ghost("transport-belt", (84.5, 8.5), "south")
    missing = science._ghost("transport-belt", (84.5, 7.5), "south")
    plan = science._plan([{"name": "feed_iron-plate", "actions": [missing, old_belt]}])
    packet = {"count": 1, "plan": plan, "ack": None}
    row = {"packets": [packet], "ports": {}}
    record = {"version": 2, "episode_id": "fixture", "rows": {item: row}}
    history = [{"plan": plan, "report": None}] if prior_dispatch else []
    bridge = SimpleNamespace(operation_invocations=SimpleNamespace(returned_plans=lambda: history))
    session = SimpleNamespace(script_output=tmp_path, episode_id="fixture", client=None, bridge=bridge)
    science._save(session, record)
    monkeypatch.setattr(science, "_district_reserved_tiles", lambda _bridge: {(84, 8)})
    monkeypatch.setattr(live_base, "construction_entity_states", lambda c, s, f, targets: {
        target: "installed" if target[1] == (84.5, 8.5) else "unplaced" for target in targets
    })
    released = []
    monkeypatch.setattr(science, "active_material_ledger", lambda: SimpleNamespace(fail=released.append))
    monkeypatch.setattr(science, "_submit", lambda *_a, **_kw: pytest.fail("draft submitted into copper claim"))
    with pytest.raises(WorkStateSignal) as exc:
        science._reconcile(session, item, row, record)

    retained = json.loads(science._path(session).read_text())["rows"]
    if prior_dispatch:
        assert exc.value.code == "dedicated_science_readback_required"
        assert retained[item]["packets"] == [packet]
        assert released == []
    else:
        assert exc.value.code == "dedicated_science_occupied"
        assert retained == {}
        assert released == ["dedicated_science_iron-gear-wheel_0"]


@pytest.mark.parametrize("dispatch", ["none", "returned_without_receipt", "uncertain"])
def test_99607_occupied_inserter_draft_replans_only_with_zero_submissions(monkeypatch, tmp_path, graph, dispatch):
    from orchestrator.material_reservations import MaterialReservationLedger
    from orchestrator.operation_invocations import Invocations, ReadbackRequired
    from planners.sandbox_infrastructure import build_layout_authorization

    item = "inserter"
    owner = "dedicated_science_inserter_0"
    journal = Invocations(tmp_path, "fixture")
    invocation = journal.begin("ensure_dedicated_science", {"item": item})
    session = SimpleNamespace(script_output=tmp_path, episode_id="fixture", client=None, emit=lambda _: None,
                              bridge=SimpleNamespace(operation_invocations=journal))
    record = {"version": 2, "episode_id": "fixture", "rows": {}}
    occupied = set()
    fake_survey(monkeypatch, [])
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_: occupied)
    monkeypatch.setattr(live_base, "find_clear_areas", lambda _c, _s, anchors, *a, **kw: {
        anchors[0]: (-6, -3), anchors[1]: (14, -3),
    })
    sources = {"iron-plate": [-1.5, 18.5, "north"], "iron-gear-wheel": [-14.5, 7.5, "east"],
               "electronic-circuit": [-0.5, -12.5, "south"]}
    packet = science._build_packet(session, item, None, sources, {"logistic-science-pack"}, 1, record)
    row = record["rows"][item]
    old_origin = row["origin"]
    plan = packet["plan"]
    occupied.update(science._footprint(science._plan(plan["phases"][:1])))
    fake_survey(monkeypatch, [Occupant("live_entity", frozenset({tile})) for tile in occupied])
    assert packet["ack"] is None
    monkeypatch.setattr(live_base, "construction_entity_states", lambda _c, _s, _f, targets: {
        target: "installed" if tuple(map(math.floor, target[1])) in occupied else "unplaced" for target in targets
    })
    ledger = MaterialReservationLedger(tmp_path / "script-output", episode_id="fixture",
                                       surface="nauvis", force="player")
    ledger.declare(owner, {"transport-belt": 1}, {"transport-belt": 1})
    assert ledger.projects[owner].reserved == {"transport-belt": 1}
    monkeypatch.setattr(science, "active_material_ledger", lambda: ledger)

    def native_submit(*_):
        if dispatch == "uncertain":
            raise TimeoutError
        return {}

    if dispatch != "none":
        submit = lambda: journal.submit(invocation, native_submit, build_layout_authorization([plan]), plan)
        if dispatch == "uncertain":
            with pytest.raises(TimeoutError):
                submit()
        else:
            submit()
    assert len(invocation["submissions"]) == (dispatch != "none")
    expected = ReadbackRequired if dispatch == "uncertain" else WorkStateSignal
    with pytest.raises(expected) as error:
        science._reconcile(session, item, row, record)
    saved = science._load(session)
    if dispatch == "none":
        assert error.value.code == "dedicated_science_occupied"
        assert saved["rows"] == {}
        assert ledger.projects[owner].state == "failed"
        assert ledger.projects[owner].reserved == {}
        replacement = science._build_packet(session, item, None, sources, {"logistic-science-pack"}, 1, saved)
        assert saved["rows"][item]["origin"] != old_origin
        assert science._footprint(replacement["plan"]).isdisjoint(occupied)
    else:
        if dispatch == "returned_without_receipt":
            assert error.value.code == "dedicated_science_readback_required"
        assert saved["rows"][item]["packets"] == [packet]
        assert ledger.projects[owner].reserved == {"transport-belt": 1}


def test_underground_crossings_preserve_existing_pairs():
    from orchestrator.stage_transport import _underground_conflicts

    old = [
        Occupant(
            "live_entity", frozenset({(0, 0)}), name="underground-belt", direction="east", underground_type="input"
        ),
        Occupant(
            "live_entity", frozenset({(5, 0)}), name="underground-belt", direction="east", underground_type="output"
        ),
    ]
    assert _underground_conflicts([((1, 0), (4, 0))], old, 5) == {(1, 0), (4, 0)}
    assert not _underground_conflicts([((2, -2), (2, 2))], old, 5)
    assert not _underground_conflicts([((6, 0), (9, 0))], old, 5)


def test_mall_pipe_order_uses_its_own_cell_while_belt_row_feeds_engines(tmp_path, monkeypatch, graph):
    from orchestrator import autonomous_builder as builder, mall_construction
    from orchestrator.operation_session import DeterministicSession

    session = DeterministicSession.__new__(DeterministicSession)
    session.script_output = tmp_path
    session.episode_id = "episode"
    session.ops_dedicated_science_lines = True
    session.reference_point = (0, 0)
    session.client = object()
    session.bridge = object()
    session.emit = lambda _: None

    plan, ports, feeds = science._row_layout("pipe", (0, 0), 0, 1, {"engine-unit"})
    intake, heading = feeds["iron-plate"]
    plan["phases"].append({"name": "feed_iron-plate", "actions": [science._ghost("transport-belt", intake, heading)]})
    row = {"origin": [0, 0], "sources": {"iron-plate": [intake[0], intake[1] - 1, heading]}, "ports": ports,
           "packets": [{"plan": plan, "count": 1, "ack": science.plan_sha256(plan)}]}
    record = {"version": 2, "episode_id": "episode", "rows": {"pipe": row}}
    science._save(session, record)
    pipe_row = (1.5, 3.5)
    mall_machine = (41.5, 40.5)
    mall_provider = (38.5, 41.5)
    seen, built, serviced = [], [], []
    pipe_machines = {pipe_row}

    def find_line(_client, _surface, _force, recipe, _machine, *, exclude_positions=frozenset()):
        if recipe == "medium-electric-pole":
            assert not exclude_positions
            return live_base.LineState(recipe, 1, 1, mall_machine, (mall_machine,))
        assert recipe == "pipe"
        assert exclude_positions == {pipe_row}
        seen.append(exclude_positions)
        points = tuple(sorted(pipe_machines - exclude_positions))
        return live_base.LineState(recipe, len(points), len(points), points[0], points) if points else None

    for name in ("_ensure_chemical_ladder_predecessor", "_reserve_compact_mall_project", "_complete_material_producer"):
        monkeypatch.setattr(builder, name, lambda *args, **kwargs: None)
    for name in ("_production_started", "_is_pre_core_temporary_mall_item", "_is_post_ac_finite_batch_item"):
        monkeypatch.setattr(builder, name, lambda *args, **kwargs: False)
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", object())
    monkeypatch.setattr(builder, "_MALL_STOCK_GATE_FLOORS", {})
    monkeypatch.setattr(builder, "_RAISED_STOCK_GATE_FLOORS", {})
    monkeypatch.setattr(builder, "_effective_mall_stock_gate", lambda *args, requested, **kwargs: requested)
    monkeypatch.setattr(builder, "_independent_mall_ready", lambda *_: True)
    monkeypatch.setattr(builder, "_pipe_is_temporary_batch", lambda *_: True)
    monkeypatch.setattr(builder, "_mall_request_multiplier", lambda *args, **kwargs: 1)
    monkeypatch.setattr(builder, "live_intermediate_demand", lambda *_a: 10 if _a[-1] == "pipe" else 0)
    monkeypatch.setattr(mall_construction, "resume_for_item", lambda *_: None)
    monkeypatch.setattr(live_base, "available_items", lambda *_: {})
    monkeypatch.setattr(live_base, "logistic_request_total", lambda *_: 0)
    monkeypatch.setattr(live_base, "find_line", find_line)
    monkeypatch.setattr(builder, "_refresh_mall_cell", lambda *args, **kwargs: mall_provider)
    monkeypatch.setattr(builder, "_serve_healthy_line", lambda *args, **kwargs: mall_provider)
    pump_loan = SimpleNamespace(target_item="offshore-pump")
    loans = [pump_loan]
    monkeypatch.setattr(builder, "active_bootstrap_loans", lambda *_: loans)

    def submit_loan(_client, _bridge, _surface, _force, loan, *_a, **_k):
        serviced.append(loan.target_item)
        return "active loan"

    def build(_client, _bridge, _surface, _force, item, _ref, _emit, plan, _provider, **kwargs):
        assert item == "pipe" and plan.existing is None and not plan.promote_to_line
        assert kwargs["upgrade_bootstrap"] is False
        built.append(item)

    monkeypatch.setattr(builder, "_submit_bootstrap_loan", submit_loan)
    monkeypatch.setattr(builder, "_build_assembled_stage", build)
    produce = session._operations()["produce"]
    assert produce("pipe", stock_target=4) is None
    assert built == ["pipe"] and serviced == []
    pipe_machines.add(mall_machine)
    assert produce("pipe", stock_target=4) == mall_provider
    assert len(seen) == 2 and built == ["pipe"] and serviced == []
    assert produce("medium-electric-pole", stock_target=4) == mall_provider
    assert serviced == []
    loans.append(SimpleNamespace(target_item="pipe"))
    with pytest.raises(builder.ProductionPrerequisiteDeferred, match="active loan"):
        produce("pipe", stock_target=4)
    assert serviced == ["pipe"]
    assert science._load(session) == record


def test_dedicated_precursor_growth_requires_owned_repeated_shortage_and_low_capacity():
    from training.laya_research import add_dedicated_input_capacity

    item, pack = "productivity-module", "production-science-pack"
    machine = "assembling-machine-1"
    precursor = {"unit_number": 12, "recipe": item, "name": machine, "position": {"x": 1.5, "y": 3.5}}
    consumer = {"unit_number": 13, "recipe": pack, "name": machine, "position": {"x": 7.5, "y": 3.5},
                "missing_solid_ingredients": {item: 1}}
    facts = {"surface": "nauvis", "force": "player", "tick": 200, "machines": [precursor, consumer],
             "recipes": {item: {"product_amount": 1, "energy_ticks": 900}}}
    prior = {**facts, "tick": 100}
    owned = {(item, machine, (1.5, 3.5)), (pack, machine, (7.5, 3.5))}

    def menu(previous=prior, acknowledged=owned, current=facts, demand=0.08, early=False):
        options = {"options": [], "needs": []}
        board = {"targets": {pack: 0.25}, "needs": [
            {"item": pack, "goal_required_per_s": 0.25}, {"item": item, "goal_required_per_s": demand}]}
        add_dedicated_input_capacity(options, board, current, previous, acknowledged, require_working=early)
        return options

    option, = menu()["options"]
    assert option["option_id"] == "op.scale_production.dedicated.productivity-module.3"
    assert option["features"]["starved_consumers"] == {pack: 1}
    assert menu()["needs"][0]["options"] == [option["option_id"]]
    assert not menu(acknowledged={(item, machine, (1.5, 3.5))})["options"]
    assert not menu(acknowledged={(pack, machine, (7.5, 3.5))})["options"]
    assert not menu(previous=facts)["options"]
    assert not menu(previous={**prior, "machines": [precursor, {**consumer, "unit_number": 99}]})["options"]
    assert not menu(previous={**prior, "machines": [precursor, {**consumer, "missing_solid_ingredients": None}]})["options"]
    assert not menu(previous={**prior, "machines": [precursor, {**consumer,
                    "missing_solid_ingredients": {item: 1, "rail": 1}}]})["options"]
    assert not menu(current={**facts, "recipes": {}})["options"]
    assert not menu(demand=0.03)["options"]
    busy = {**precursor, "status": "working"}
    prior_busy = {**prior, "machines": [busy, consumer]}
    assert menu(prior_busy, current={**facts, "machines": [busy, consumer]}, early=True)["options"]
    for status in ("full_output", "low_power", "item_ingredient_shortage"):
        assert not menu(prior_busy, current={**facts, "machines": [{**busy, "status": status}, consumer]},
                        early=True)["options"]


def test_blocked_row_builds_parallel_continuation_past_x99_rail_and_extends_inline(monkeypatch, tmp_path, graph):
    # Reproduce tick-2102490 advanced-circuit at [94, 53] (count=1) blocked at x=99 (rail:feed_steel-plate)
    # and x=102 (rail:feed_stone), where even count=1 east collides.
    item = "advanced-circuit"
    consumers = {"chemical-science-pack", "electric-furnace", "productivity-module"}
    sources = {
        "plastic-bar": [93.5, 51.5, "south"],
        "copper-cable": [89.5, 60.5, "east"],
        "electronic-circuit": [92.5, 55.5, "north"],
    }
    plan0, ports0, feeds0 = science._row_layout(item, (94, 53), 0, 1, consumers)
    for ing, (dst, hd) in feeds0.items():
        plan0["phases"].append({"name": "feed_" + ing, "actions": [science._ghost("transport-belt", dst, hd)]})
    row0 = {
        "origin": [94, 53],
        "sources": sources,
        "ports": ports0,
        "packets": [{"count": 1, "plan": plan0, "ack": science.plan_sha256(plan0)}],
    }
    record = {"version": 2, "episode_id": "tick2102490", "rows": {item: row0}}
    occupied = [
        Occupant("live_entity", science.entity_footprint_tiles(a), name=a["entity"],
                 direction=a.get("direction"), underground_type=a.get("underground_type"))
        for a in actions(plan0)
    ]
    for ing, src in sources.items():
        occupied.append(Occupant("live_entity", frozenset({(math.floor(src[0]), math.floor(src[1]))}),
                                 name="transport-belt", direction=src[2]))
    for rail_x in (99, 102):
        for y in range(45, 71):
            occupied.append(Occupant("live_entity", frozenset({(rail_x, y)}),
                                     name="transport-belt", direction="south"))
    fake_survey(monkeypatch, occupied)
    monkeypatch.setattr(live_base, "occupied_tiles",
                        lambda _c, _s, low, high: {t for o in occupied for t in o.tiles
                                                   if low[0] <= t[0] < high[0] and low[1] <= t[1] < high[1]})

    def find_clear(_c, _s, anchors, width, height, **_kw):
        # Offer an eastern continuation past x=102 with 2-tile western approach (origin=(105, 53)).
        return {anchors[2]: (103, 52)}

    monkeypatch.setattr(live_base, "find_clear_areas", find_clear)
    session = SimpleNamespace(script_output=tmp_path, episode_id="tick2102490", client=None)

    pkt1 = science._build_packet(session, item, record["rows"][item], sources, consumers, 15, record)
    assert pkt1["count"] == 12
    assert pkt1["origin"] == [105, 53]
    phase_names = [p["name"] for p in pkt1["plan"]["phases"]]
    assert phase_names[0] == "row" and set(phase_names[1:]) == {"bridge_main", "bridge_output", "bridge_aux"}
    # Bridges jump across x=99 and x=102 without colliding with rail feed belts.
    bridge_tiles = {t for p in pkt1["plan"]["phases"][1:] for a in p["actions"] for t in science.entity_footprint_tiles(a)}
    assert not (bridge_tiles & {(99, y) for y in range(45, 71)})
    assert not (bridge_tiles & {(102, y) for y in range(45, 71)})

    # Acknowledge pkt1 and extend the continuation segment inline for the remaining 2 machines.
    for a in actions(pkt1["plan"]):
        occupied.append(Occupant("live_entity", science.entity_footprint_tiles(a), name=a["entity"],
                                 direction=a.get("direction"), underground_type=a.get("underground_type")))
    pkt1["ack"] = science.plan_sha256(pkt1["plan"])
    pkt2 = science._build_packet(session, item, record["rows"][item], sources, consumers, 15, record)
    assert pkt2["count"] == 2 and "origin" not in pkt2
    assert [p["name"] for p in pkt2["plan"]["phases"]] == ["row"]
    encoded = json.dumps(record, sort_keys=True).encode()
    decoded = science.decode_science_record(encoded, "tick2102490")
    assert sum(p["count"] for p in decoded["rows"][item]["packets"]) == 15

    # Tampered continuation origin or missing bridge must fail decode_science_record.
    bad_origin = copy.deepcopy(record)
    bad_origin["rows"][item]["packets"][1]["origin"] = [94, 53]
    with pytest.raises(ValueError, match="continuation origin"):
        science.decode_science_record(json.dumps(bad_origin).encode(), "tick2102490")
    bad_bridge = copy.deepcopy(record)
    bad_bridge["rows"][item]["packets"][1]["plan"]["phases"].pop()
    bad_bridge["rows"][item]["packets"][1]["ack"] = science.plan_sha256(bad_bridge["rows"][item]["packets"][1]["plan"])
    with pytest.raises(ValueError, match="continuation links"):
        science.decode_science_record(json.dumps(bad_bridge).encode(), "tick2102490")


@pytest.mark.parametrize("provider_target, requested_rate", [(0, 9.333333333333334), (10, 10.383333333333333)])
def test_wave12_circuit_service_sizes_the_consumer_to_the_cable_lane(
        monkeypatch, tmp_path, graph, provider_target, requested_rate):
    cable, circuit = "copper-cable", "electronic-circuit"
    copper_port, iron_port, cable_port = [1.5, 2.5, "east"], [4.5, 5.5, "east"], [7.5, 8.5, "east"]
    supply = {"packets": [{"count": 6}], "sources": {"copper-plate": copper_port},
              "ports": {circuit: cable_port, "advanced-circuit": [9.5, 10.5, "east"]}}
    if provider_target:
        supply["logistic_target"] = provider_target
    consumer = {"packets": [{"count": 1}], "sources": {"iron-plate": iron_port, cable: cable_port}, "ports": {}}
    record = {"rows": {cable: supply, circuit: consumer}}
    _, demand = science._shared_demand(cable, supply, record, circuit, science._recipe_rate(circuit, 3, cable), provider_target)
    assert demand == pytest.approx(requested_rate)
    assert demand > science.ROW_BELT_CAPACITY
    built = []

    def build(_session, item, row, _sources, _consumers, wanted, _record, **_kwargs):
        assert item == circuit
        extra = wanted - sum(packet["count"] for packet in row["packets"])
        built.append(extra)
        row["packets"].append({"count": extra})

    session = SimpleNamespace(
        script_output=tmp_path, episode_id="fixture", client=object(), emit=lambda _: None, reference_point=(0, 0),
        bridge=SimpleNamespace(export_recipe_catalog=lambda **_: CATALOG), foundation_plate_trunks_enabled=True,
    )
    monkeypatch.setattr(science, "_load", lambda _: record)
    monkeypatch.setattr(science, "_save", lambda *_: None)
    monkeypatch.setattr(science, "_reconcile", lambda *_: None)
    monkeypatch.setattr(science, "_observe", lambda *_: {"reason": "verified", "crafts": 1, "working": 1, "crafted_machines": 1})
    monkeypatch.setattr(science, "_build_packet", build)
    monkeypatch.setattr(science, "_consumer_port", lambda _s, _i, row, _r, product: row["ports"][product])
    monkeypatch.setattr(science, "_provider_tap", lambda *_: (11.5, 12.5))
    monkeypatch.setattr(science_feedstocks, "ensure_science_feedstock", lambda _c, _b, _s, _f, part, *_a, **_k: {
        "copper-plate": copper_port, "iron-plate": iron_port,
    }[part])

    for _ in range(2):
        result = science.advance_science_line(session, item=circuit, machines=3, logistic_target=10)
        assert result["details"]["machines"] == 2
    assert built == [1]
    assert supply["science_rates"][circuit] == 6
    assert sum(supply["science_rates"].values()) + (science.feeder_rate("inserter") if provider_target else 0) <= 7.5


def test_wave12_detached_cable_packet_commissions_its_installed_pole_grid(monkeypatch, graph):
    item = "copper-cable"
    start, continuation = (83, 25), (103, -6)
    first, ports, _ = science._row_layout(item, start, 0, 1, {"advanced-circuit"})
    plan, _, _ = science._row_layout(item, continuation, 0, 5, set(), continuation=True)
    row = {"origin": list(start), "ports": ports, "packets": [
        {"count": 1, "plan": first, "ack": science.plan_sha256(first)},
        {"count": 5, "origin": list(continuation), "plan": plan, "ack": science.plan_sha256(plan)},
    ]}
    record = {"rows": {item: row}}
    session = SimpleNamespace(client=object(), bridge=object(), emit=lambda _: None)
    grid_power = 0
    called = []
    completed = []

    def extend(_client, _bridge, _surface, _force, anchor, _emit, *, reserved_tiles):
        assert "dedicated_science_copper-cable_1" in completed
        assert ("medium-electric-pole", anchor) in [(a["entity"], science._position(a)) for a in actions(plan)]
        assert science._footprint(plan) <= reserved_tiles
        called.append(anchor)

    monkeypatch.setattr(live_base, "construction_entity_states", lambda _c, _s, _f, keys: dict.fromkeys(keys, "installed"))
    monkeypatch.setattr(live_base, "network_generation_kw", lambda *_: grid_power)
    monkeypatch.setattr(science, "active_material_ledger", lambda: SimpleNamespace(complete=completed.append))
    monkeypatch.setattr(science, "extend_power", extend)
    with pytest.raises(WorkStateSignal) as waiting:
        science._reconcile(session, item, row, record)
    assert waiting.value.code == "dedicated_science_power"
    assert called == [(103.5, -4.5)]
    grid_power = 10000
    science._reconcile(session, item, row, record)
    assert len(called) == 1


def test_dedicated_expansion_apron_and_packet_size_validation():
    # Future expansion apron reserves 4 eastward slices for existing rows when routing later rows.
    item = "iron-gear-wheel"
    plan0, ports0, feeds0 = science._row_layout(item, (10, 10), 0, 1, {"automation-science-pack"})
    intake, heading = feeds0["iron-plate"]
    sources = {"iron-plate": [intake[0], intake[1] - 1, heading]}
    plan0["phases"].append({"name": "feed_iron-plate", "actions": [science._ghost("transport-belt", intake, heading)]})
    record = {"version": 2, "episode_id": "apron", "rows": {
        item: {"origin": [10, 10], "sources": sources, "ports": ports0,
               "packets": [{"count": 1, "plan": plan0, "ack": science.plan_sha256(plan0)}]}
    }}
    aprons = science._expansion_apron_actions(record)
    apron_xs = {math.floor(a["position"]["x"]) for a in aprons}
    assert {13, 16, 19, 22} <= apron_xs
    assert science._expansion_apron_actions(record, exclude_item=item) == []
    assert science.decode_science_record(json.dumps(record).encode(), "apron") == record
    too_big = copy.deepcopy(record)
    too_big["rows"][item]["packets"][0]["count"] = science.DEDICATED_PACKET_MAX + 1
    with pytest.raises(ValueError, match="packet"):
        science.decode_science_record(json.dumps(too_big).encode(), "apron")


def test_supplemental_input_requires_acknowledgement_and_resumes_without_resubmission(monkeypatch, tmp_path, graph):
    item, ingredient = "iron-gear-wheel", "iron-plate"
    plan, ports, feeds = science._row_layout(item, (10, 10), 0, 1, {"automation-science-pack"})
    intake, heading = feeds[ingredient]
    original = [*science._after((*intake, heading), -1), heading]
    plan["phases"].append({"name": "feed_" + ingredient, "actions": [science._ghost("transport-belt", intake, heading)]})
    row = {"origin": [10, 10], "sources": {ingredient: original}, "ports": ports,
           "packets": [{"count": 1, "plan": plan, "ack": science.plan_sha256(plan)}]}
    draft, _, _ = science._row_layout(item, (10, 10), 1, 1, set())
    row["packets"].append({"count": 1, "plan": draft, "ack": None})
    draft_positions = {science._position(action) for action in science.actions(draft)}
    record = {"version": 2, "episode_id": "fixture", "rows": {item: row}}
    source = [intake[0] - 2, intake[1], "east", 11]
    endpoint = [*intake, heading, 22]
    link = science._ghost("transport-belt", (intake[0] - 1, intake[1]), "east")
    returned = []
    journal = SimpleNamespace(require_clear=lambda: None, returned_plans=lambda: iter(returned))
    session = SimpleNamespace(client=None, bridge=SimpleNamespace(operation_invocations=journal),
                              emit=lambda message: None, script_output=tmp_path, episode_id="fixture")
    science._save(session, record)

    def route(*args, reserved_plan, **kwargs):
        assert draft_positions <= {science._position(action) for action in science.actions(reserved_plan)}
        return [link]

    def observe(_session, targets, _ingredients):
        assert draft_positions.isdisjoint(tuple(target["p"]) for target in targets)
        return {"reason": "verified", "crafts": 1, "working": 1, "crafted_machines": 1}

    monkeypatch.setattr(science, "plan_new_belt_link", route)
    monkeypatch.setattr(science, "_observe_targets", observe)

    def submit(client, bridge, surface, selected, owner, emit, **kwargs):
        assert kwargs["require_funded"]
        pending = science._load(session)["rows"][item]
        assert pending["supplemental_input"]["ack"] is None
        before = next(t for t in science._hardware(pending, item) if t["p"] == intake)
        assert before["up"] == [tuple(original[:2])]
        returned.append({"plan": selected, "report": {"ok": True, "tick": 5,
                                                       "failed_placements": 0, "recipe_failures": 0}})
        raise ConnectionError("lost response after the durable acknowledgement")

    monkeypatch.setattr(science, "_submit", submit)
    params = {"item": item, "ingredient": ingredient, "source": source, "intake": endpoint, "approach": "east"}
    with pytest.raises(ConnectionError):
        science.advance_science_input_feed(session, **params)
    assert science.advance_science_input_feed(session, **params)["ok"]
    assert science.advance_science_input_feed(session, **params)["ok"]
    assert len(returned) == 1
    accepted = science._load(session)["rows"][item]
    assert accepted["packets"][-1] == {"count": 1, "plan": draft, "ack": None}
    after = next(t for t in science._hardware(accepted, item) if t["p"] == intake)
    assert after["unit"] == 22 and after["up"] == [tuple(original[:2]), science._position(link)]
    corrupt = accepted["supplemental_input"]
    corrupt["plan"]["phases"][0]["actions"][0]["direction"] = "south"
    corrupt["ack"] = science.plan_sha256(corrupt["plan"])
    with pytest.raises(ValueError, match="Disconnected supplemental belt"):
        science._hardware(accepted, item)


@pytest.mark.live_regression
def test_compact_steel_seed_leaves_live_gear_feedstock_apron_clear(monkeypatch, tmp_path, graph):
    from orchestrator import autonomous_builder as builder
    from planners.steel_bootstrap import steel_seed

    bridge = SimpleNamespace(episode_id="fixture", script_output=tmp_path)
    client = SimpleNamespace(command=lambda _: "[[27.5,4.5]]")
    session = SimpleNamespace(script_output=tmp_path, episode_id="fixture", client=client, bridge=bridge)
    feed = science_feedstocks
    _, path = feed._identity(bridge, "nauvis", "player")
    data = feed._load(path, "fixture")
    for product, consumer, centre in (
        ("iron-ore", "iron-gear-wheel/iron-plate", (18.5, 4.5)),
        ("iron-plate", "iron-gear-wheel", (24.5, 4.5)),
    ):
        manifest = feed._manifest(product, consumer, centre, "east", [])
        data["sources"][feed._key(product, consumer)] = {
            "manifest": manifest, "sha256": feed.plan_sha256(manifest), "dispatch_started": True,
        }
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(data))
    apron = feed.owned_outlet_apron_tiles(bridge, "nauvis", "player")
    assert {(28, 4), (29, 4)} <= apron

    source = (27.5, 4.5)
    outlet = Occupant("live_entity", frozenset({(27, 4)}), name="transport-belt", direction="east")
    old_plan = steel_seed(source, "east")
    old_steel_tiles = science._footprint(old_plan)
    assert {(28, 4), (29, 4)} <= old_steel_tiles
    fake_survey(monkeypatch, [outlet, Occupant("live_entity", frozenset(old_steel_tiles))])
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_: set())
    surveys = []

    def sites(_c, _s, anchors, width, *_a, **_k):
        surveys.append(width)
        # The wider survey only finds a district-overlapping row.
        return {anchors[0]: (38, 10) if len(surveys) % 2 else (42, 0)}

    monkeypatch.setattr(live_base, "find_clear_areas", sites)
    monkeypatch.setattr(science, "_district_reserved_tiles", lambda _: {(45, 13)})
    item = "iron-gear-wheel"

    def packet():
        return science._build_packet(
            session, item, None, {"iron-plate": [*source, "east"]}, {"automation-science-pack"}, 1,
            {"version": 2, "episode_id": "fixture", "rows": {}},
        )

    with pytest.raises(WorkStateSignal) as refused:
        packet()
    assert "source tile (28, 4) is not a legal district interface" in refused.value.details["reason"]

    monkeypatch.setattr(builder, "_bootstrap_state", lambda _: SimpleNamespace(
        lifecycle_state="released", reservations={},
    ))
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", SimpleNamespace(path=tmp_path / "ledger.json"))
    monkeypatch.setattr(builder, "_transferable_or_available_stock", lambda *_: {})
    for name in ("_adopt_legacy_steel_seed_reservation", "assert_affordable", "_record_steel_seed_health",
                 "bring_stage_up", "_ensure_power_anchor_on_generated_network", "_diagnose_machines"):
        monkeypatch.setattr(builder, name, lambda *a, **k: None)
    submitted = []
    monkeypatch.setattr(builder, "_submit", lambda _c, _b, _s, plan, *a, **k: submitted.append(plan))
    # Occupy the north candidate to make the pre-fix ranking choose east.
    north = science._footprint(steel_seed(source, "north", pole_side=-1))
    north |= science._footprint(steel_seed(source, "north", pole_side=1))
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_: north)
    builder._build_compact_steel_seed(client, bridge, "nauvis", "player", source, source, lambda _: None)
    new_tiles = science._footprint(submitted[0])
    assert new_tiles.isdisjoint(apron)
    fake_survey(monkeypatch, [outlet, Occupant("live_entity", frozenset(new_tiles))])
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_: set())
    route = next(p["actions"] for p in packet()["plan"]["phases"] if p["name"] == "feed_iron-plate")
    assert science._position(route[0]) == (28.5, 4.5)
    assert len(surveys) == 4 and surveys[0] > surveys[1] == surveys[3]


def test_first_craft_reads_mixed_belt_inlet_delivery_and_output(monkeypatch):
    lua = pytest.importorskip("lupa").LuaRuntime()
    lua.execute("""
        local function inv(items)
          return {get_item_count=function(item) return items[item] or 0 end,
                  get_insertable_count=function(_) return 42 end}
        end
        local function belt(item, count)
          return {type='transport-belt', status=1, get_max_transport_line_index=function() return 1 end,
                  get_transport_line=function() return {
                    can_insert_at_back=function() return count==0 end,
                    get_contents=function() return {{name=item,count=count}} end} end}
        end
        local machine={status=2, products_finished=0, crafting_progress=0,
                       get_recipe=function() return {name='inserter',ingredients={
                         {name='electronic-circuit',amount=1},{name='iron-gear-wheel',amount=1},
                         {name='iron-plate',amount=1}}} end,
                       get_inventory=function() return inv({['iron-plate']=2,['iron-gear-wheel']=1}) end,
                       get_output_inventory=function() return inv({}) end}
        local entities={
          [0]=belt('electronic-circuit',3), [1]=belt('electronic-circuit',0),
          [2]={status=3}, [3]=machine, [4]={status=1}, [5]=belt('inserter',0),
          [6]=belt('iron-gear-wheel',1), [7]={status=1}, [8]=belt('iron-plate',2), [9]={status=1}}
        game={surfaces={nauvis={find_entities_filtered=function(filter) return {entities[filter.position[1]]} end}}}
        defines={entity_status={working=1,item_ingredient_shortage=2,waiting_for_source_items=3},
                 inventory={crafter_input=1}}
    """)
    sources = {"electronic-circuit": [0, 0, "east"], "iron-gear-wheel": [6, 0, "east"],
               "iron-plate": [8, 0, "east"]}
    row = {"sources": sources, "ports": {"logistic-science-pack": [5, 0, "east"]}}
    targets = [
        # Wave 4A green science reached both ingredient origins via one arm.
        {"p": (1, 0), "up": [(0, 0), (8, 0)]}, {"p": (2, 0), "pick": (1, 0), "drop": (3, 0)},
        {"p": (3, 0), "recipe": "inserter"}, {"p": (4, 0), "pick": (3, 0), "drop": (5, 0)},
        {"p": (7, 0), "pick": (6, 0), "drop": (3, 0)},
    ]
    monkeypatch.setattr(science, "_hardware", lambda *_: targets)
    monkeypatch.setattr(science, "_observe_targets", lambda *_: {"reason": "verified", "crafts": 0})

    def lua_table(value):
        if isinstance(value, dict):
            return lua.table_from({k: lua_table(v) for k, v in value.items()})
        if isinstance(value, list):
            return lua.table_from([lua_table(v) for v in value])
        return value

    def python_value(value):
        if hasattr(value, "items"):
            data = {k: python_value(v) for k, v in value.items()}
            if data and set(data) == set(range(1, len(data) + 1)):
                return [data[k] for k in range(1, len(data) + 1)]
            return data
        return value

    responses = []
    lua.globals().helpers = lua.table_from({
        "json_to_table": lambda value: lua_table(json.loads(value)),
        "table_to_json": lambda value: json.dumps(python_value(value)),
    })
    lua.globals().rcon = lua.table_from({"print": responses.append})

    def command(script):
        lua.execute(script.removeprefix("/sc "))
        return responses.pop()

    observed = science._observe(SimpleNamespace(client=SimpleNamespace(command=command)), row, "inserter")
    assert observed["reason"] == "first_craft"
    flow = observed["flow"]
    machine, = flow["machines"]
    assert machine["status"] == "item_ingredient_shortage"
    assert flow["sources"]["electronic-circuit"]["items"] == 3
    circuit = machine["inlets"]["electronic-circuit"]
    assert (circuit["missing"], circuit["belt"]["items"], circuit["inserter"]["status"]) == (
        1, 0, "waiting_for_source_items",
    )
    assert machine["inlets"]["iron-gear-wheel"]["missing"] == 0
    assert machine["inlets"]["iron-plate"]["input"] == 2
    assert machine["inlets"]["iron-plate"]["inserter"]["position"] == circuit["inserter"]["position"]
    assert machine["outputs"][0]["destination"]["free_belt_entries"] == 1
    assert flow["outlets"]["logistic-science-pack"]["items"] == 0


def test_ownership_index_rechecks_exact_content_and_episode(tmp_path, monkeypatch):
    item = "iron-gear-wheel"
    session = SimpleNamespace(script_output=tmp_path, episode_id="owned")
    plan, ports, feeds = science._row_layout(item, (10, 10), 0, 1, set())
    intake, heading = feeds["iron-plate"]
    plan["phases"].append({"name": "feed_iron-plate", "actions": [science._ghost("transport-belt", intake, heading)]})
    packet = dict(count=1, plan=plan, ack=science.plan_sha256(plan))
    row = dict(origin=[10, 10], sources={"iron-plate": [intake[0], intake[1] - 1, heading]},
               ports=ports, packets=[packet])
    record = dict(version=2, episode_id="owned", rows={item: row})
    science._save(session, record)
    path = science._path(session)
    snapshot = path.read_bytes()
    reads = []
    original = science.decode_science_record

    def trace(raw, episode):
        reads.append(episode)
        return original(raw, episode)

    monkeypatch.setattr(science, "decode_science_record", trace)
    science._row_index.cache_clear()
    first = science.science_row_census(session)
    acknowledged = first[item]["acknowledged"]
    first[item].clear()
    assert science.owns_shared_intermediate(session, item)
    assert science.dedicated_machine_positions(session, item) == {(11.5, 13.5)}
    assert science.belt_only_machines(session, item) == set(acknowledged)
    assert science.science_row_census(session)[item] == {"planned": 1, "acknowledged": acknowledged}
    assert reads == ["owned"]

    foreign = SimpleNamespace(script_output=tmp_path, episode_id="other")
    science._save(foreign, record)
    assert science.science_row_census(foreign) is None
    assert reads[-1] == "other"

    # Invalid content even if a checkpoint restore preserves size and mtime.
    import os
    stamp = path.stat().st_mtime_ns
    path.write_bytes(snapshot.replace(b'"nauvis"', b'"vulcan"'))
    os.utime(path, ns=(stamp, stamp))
    assert path.stat().st_size == len(snapshot)
    assert science.science_row_census(session) is None
    with pytest.raises(ValueError, match="packet identity"):
        science.dedicated_machine_positions(session, item)
    packet["ack"] = None
    science._save(session, record)
    assert science.science_row_census(session)[item] == {"planned": 1, "acknowledged": ()}
    assert not science.belt_only_machines(session, item)
    path.unlink()
    assert science.science_row_census(session) == {}


@pytest.mark.parametrize("enabled,expected", [(False, [60, 0]), (True, [30, 0])])
def test_fresh_science_row_prefers_existing_construction_coverage(monkeypatch, tmp_path, graph, enabled, expected):
    from orchestrator.session_config import OperationSessionConfig, use_session_config

    session = SimpleNamespace(script_output=tmp_path, episode_id="fixture", client=None)
    fake_survey(monkeypatch, [])
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_: set())
    monkeypatch.setattr(live_base, "find_clear_areas", lambda *a, **kw: {0: (54, -3), 1: (24, -3)})
    monkeypatch.setattr(live_base, "roboport_positions", lambda *_: [(0, 0)])
    record = {"version": 2, "episode_id": "fixture", "rows": {}}
    item = "iron-gear-wheel"
    with use_session_config(OperationSessionConfig(roboport_area_planning=enabled)):
        science._build_packet(session, item, None, {"iron-plate": [0.5, -6.5, "east"]},
                              {"automation-science-pack"}, 1, record)
    assert record["rows"][item]["origin"] == expected


@pytest.mark.parametrize("enabled,available,expected", [(False, 100, 45), (True, None, 45), (True, 33, 18)])
def test_compare_complete_feeds_before_saving_one_site(monkeypatch, tmp_path, graph, enabled, available, expected):
    from orchestrator.session_config import OperationSessionConfig, use_session_config

    events, surveys, saves = [], [], []
    session = SimpleNamespace(script_output=tmp_path, episode_id="fixture", client=None, emit=events.append)
    fake_survey(monkeypatch, [])
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_: set())
    monkeypatch.setattr(live_base, "find_clear_areas", lambda *a, **kw: {i: (x-6, -3) for i, x in enumerate((45, 32, 18, 12))})
    monkeypatch.setattr(live_base, "roboport_positions", lambda *_: [(0, 0)])
    def stock(*args):
        surveys.append(args[-1])
        if available is not None:
            return {**dict.fromkeys(science.ROW_ENTITIES, 100), "transport-belt": available}
    monkeypatch.setattr(science, "_owner_construction_stock", stock)
    monkeypatch.setattr(science, "_save", lambda s, r: saves.append(copy.deepcopy(r)))
    record = {"version": 2, "episode_id": "fixture", "rows": {}}
    item = "iron-gear-wheel"
    with use_session_config(OperationSessionConfig(roboport_area_planning=True, science_packet_forecast=enabled)):
        packet = science._build_packet(session, item, None, {"iron-plate": [0.5, -6.5, "east"]},
                                       {"automation-science-pack"}, 1, record)
    assert saves == [record] and record["rows"][item]["origin"] == [expected, 0]
    assert len(surveys) == int(enabled)
    if expected == 18:
        data = json.loads(events[0].split(item + " ", 1)[1])
        assert len(data["compared"]) == 3
        assert data["compared"][0][1][0] and not data["missing"]
        assert data["bill"]["transport-belt"] == sum(a["entity"] == "transport-belt" for a in actions(packet["plan"]))
    else:
        assert not events


def test_forecast_surveys_past_future_claims_and_keeps_the_selected_feed_open(monkeypatch, tmp_path, graph):
    from orchestrator.session_config import OperationSessionConfig, use_session_config

    session = SimpleNamespace(script_output=tmp_path, episode_id="fixture", client=None, emit=lambda _: None)
    fake_survey(monkeypatch, [])
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_: set())
    monkeypatch.setattr(live_base, "roboport_positions", lambda *_: [(0, 0)])
    monkeypatch.setattr(science, "_owner_construction_stock", lambda *_: {})
    monkeypatch.setattr(science, "_district_reserved_tiles", lambda *_: {(20, 3)})
    monkeypatch.setattr(science, "owned_outlet_apron_tiles", lambda *_: {(1, -7), (2, -7), (9, -7)})

    def sites(*args, reserved_tiles, **kwargs):
        assert {(20, 3), (9, -7), (1, -7), (2, -7)} <= reserved_tiles
        return {0: (24, -3)}

    monkeypatch.setattr(live_base, "find_clear_areas", sites)
    record = {"version": 2, "episode_id": "fixture", "rows": {}}
    with use_session_config(OperationSessionConfig(roboport_area_planning=True, science_packet_forecast=True)):
        packet = science._build_packet(session, "iron-gear-wheel", None, {"iron-plate": [.5, -6.5, "east"]},
                                       {"automation-science-pack"}, 1, record)
    tiles = science._footprint(packet["plan"])
    assert (1, -7) in tiles and not tiles & {(20, 3), (9, -7)}


def test_packet_forecast_nets_shared_stock_before_rounding(graph):
    from orchestrator.packet_forecast import construction_forecast
    stock = {"transport-belt": 2, "iron-gear-wheel": 1, "iron-plate": 4}
    result = construction_forecast({"underground-belt": 1, "transport-belt": 3}, stock)
    assert result["crafts"] == {"underground-belt": 1, "transport-belt": 3, "iron-gear-wheel": 2}
    assert result["inputs"] == {"iron-plate": 13}
    assert stock == {"transport-belt": 2, "iron-gear-wheel": 1, "iron-plate": 4}


def test_forecast_includes_remote_feed_coverage_and_port_ingredients(graph):
    from orchestrator.packet_forecast import packet_forecast
    plan = science._plan([{"name": "feed", "actions": [science._ghost("transport-belt", (70.5, 0.5))]}])
    result = packet_forecast(plan, {"transport-belt": 1, "advanced-circuit": 44}, [(0, 0)], preserves_apron=True)
    assert result["port_floor"] == 1 and result["missing"] == {"roboport": 1}
    assert result["crafts"]["advanced-circuit"] == 1
    assert result["crafts"]["steel-plate"] == result["crafts"]["iron-gear-wheel"] == 45
    assert packet_forecast(plan, {"transport-belt": 1}, [(50, 0)], preserves_apron=False)["missing"] == {}


def test_compact_row_funds_real_power_link_and_keeps_demand_sized_sites(monkeypatch, tmp_path, graph):
    from orchestrator.session_config import OperationSessionConfig, use_session_config

    session = SimpleNamespace(script_output=tmp_path, episode_id="fixture", client=None, emit=lambda _: None)
    session.bridge = SimpleNamespace(script_output=tmp_path, episode_id=session.episode_id)
    fake_survey(monkeypatch, [])
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *a, **kw: set())
    monkeypatch.setattr(live_base, "roboport_positions", lambda *_: [(0, 0)])
    monkeypatch.setattr(live_base, "nearest_powered_pole", lambda *_: ((18.5, -16.5), "medium-electric-pole"))
    monkeypatch.setattr(science_feedstocks, "_placeable", lambda *_: True)
    monkeypatch.setattr(science, "_owner_construction_stock", lambda *_: dict.fromkeys(science.ROW_ENTITIES, 200))
    from orchestrator import mall_builder
    session.reference_point = (0, 0)
    monkeypatch.setattr(mall_builder, "shared_substation_sites", lambda _: [((58, 97), ())])

    def sites(*args, **kwargs):
        assert {(57, 96), (58, 96), (57, 97), (58, 97)} <= kwargs["reserved_tiles"]
        assert kwargs["footprint"] and kwargs["step"] < 10
        return {i: (x-6, -3) for i, x in enumerate((45, 32, 28, 18))}
    monkeypatch.setattr(live_base, "find_clear_areas", sites)
    item = "iron-gear-wheel"
    record = {"version": 2, "episode_id": "fixture", "rows": {}}
    session.science_layout_demand = {item: 7 * science._recipe_rate(item, 1)}
    with use_session_config(OperationSessionConfig(compact_science_rows=True)):
        packet = science._build_packet(session, item, None, {"iron-plate": [.5, -6.5, "east"]},
                                       {"automation-science-pack"}, 1, record)
        row = science._load(session)["rows"][item]
        assert row["origin"] == [18, 0]
        assert row["packets"] == [packet]
        poles = [science._position(a) for a in actions(packet["plan"]) if a["entity"] == "medium-electric-pole"]
        assert len(poles) >= 3
        chain = [(18.5, -16.5), *poles[2:], poles[0]]
        assert all(math.dist(a, b) <= 9 for a, b in zip(chain, chain[1:]))
        assert row["growth_slots"] == 7
        future = science._row_layout(item, row["origin"], 1, 6, set(), continuation=True)[0]
        assert science._footprint(future).isdisjoint(science._footprint(packet["plan"]))
        assert science._footprint(future) <= science.owned_science_layout_tiles(session)
        monkeypatch.setattr(live_base, "nearest_powered_pole", lambda *_: None)
        with pytest.raises(ValueError, match="generating grid"):
            science._row_power_link(session.client, packet["plan"], set())


def test_overflow_keeps_a_verified_science_path_and_skips_unfunded_pickup(tmp_path, graph, monkeypatch):
    from orchestrator.session_config import OperationSessionConfig, use_session_config

    item = "advanced-circuit"
    consumers = {"chemical-science-pack"}
    template, _, feeds = science._row_layout(item, (0, 0), 0, 1, consumers | {science.LOGISTIC_CONSUMER})
    sources = {}
    for ingredient, (point, heading) in feeds.items():
        dx, dy = DIRECTION_VECTORS[heading]
        sources[ingredient] = [point[0] - 14 * dx, point[1] - 14 * dy + (6 if heading == "east" else 0), heading]
    left = min(x for x, _ in science._footprint(template)) - 3
    fake_survey(monkeypatch, [])
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_: set())
    monkeypatch.setattr(live_base, "find_clear_areas", lambda *_a, **_k: {0: (left, -3)})
    bridge = SimpleNamespace(script_output=tmp_path, episode_id="fixture",
                             operation_invocations=SimpleNamespace(returned_plans=lambda **_: []))
    session = SimpleNamespace(script_output=tmp_path, episode_id="fixture", client=None, bridge=bridge)
    record = science._load(session)
    with use_session_config(OperationSessionConfig(science_mall_overflow=True)):
        packet = science._build_packet(session, item, None, sources, consumers, 1, record)
        row = science._load(session)["rows"][item]
        assert row["logistic_slot"] == 0
        plastic = science._plastic_port(row)
        assert plastic and science._exit_tiles({"plastic": plastic}) <= science.owned_science_layout_tiles(session)
        assert not any("chest" in a["entity"] for a in actions(packet["plan"]))
        monkeypatch.setattr(live_base, "construction_entity_states",
                            lambda *a: {k: "unplaced" for k in a[-1]})
        monkeypatch.setattr(science, "_owner_construction_stock", lambda *_: {"inserter": 2})
        science._commission_mall_overflow(session, item, row, record)
        assert "logistic_target" not in row and not row["branches"]
        stock = {"inserter": 1, "passive-provider-chest": 1}
        monkeypatch.setattr(science, "_owner_construction_stock", lambda *_: stock)
        assert science._pickup_available(session, "plastic-bar", plastic)
        _, port, branch, _ = science._branch_geometry(row["origin"], 0, logistic=True)
        assert not science._pickup_available(session, item, port, branch=branch)
        stock.update({"splitter": 1, "transport-belt": 1})
        assert science._pickup_available(session, item, port, branch=branch)
        monkeypatch.setattr(live_base, "construction_entity_states",
                            lambda *a: {k: "installed" for k in a[-1]})
        assert not science._pickup_available(session, "plastic-bar", plastic)
        receipt = {"plan": science._plan([{"name": "dedicated_science_provider_plastic-bar",
                                          "actions": science.science_overflow.hardware(plastic)}]),
                   "report": dict(ok=True, tick=1, failed_placements=0, recipe_failures=0)}
        bridge.operation_invocations.returned_plans = lambda **_: [receipt]
        assert science._pickup_available(session, "plastic-bar", plastic)
        split = next(a for a in actions(packet["plan"]) if "output_priority" in a)
        guard = science.science_overflow.guard(plastic, split["direction"])
        assert science.entity_footprint_tiles(guard) <= science.owned_science_layout_tiles(session)
        split["output_priority"] = "left" if split["output_priority"] == "right" else "right"
        with pytest.raises(ValueError, match="overflow"):
            science.decode_science_record(json.dumps(record).encode(), session.episode_id)


def test_no_straight_plastic_run_keeps_the_original_feed():
    from orchestrator import science_overflow
    link = [science._ghost("transport-belt", (x + .5, .5), "east") for x in range(4)]
    original = copy.deepcopy(link)
    assert science_overflow.draft(link, set(), lambda _: False) is None
    assert link == original and science_overflow.decode(link) is None


def test_saved_growth_space_diverts_foreign_lab_belts_and_power_but_allows_inline_growth(tmp_path, monkeypatch, graph):
    from orchestrator import construction_coverage, research_operations
    from orchestrator.session_config import OperationSessionConfig, use_session_config

    # Control 206158. A later lab belt at x=70 crossed the second red assembler.
    item = "automation-science-pack"
    origin = [66, 37]
    bridge = SimpleNamespace(script_output=tmp_path, episode_id="fixture")
    session = SimpleNamespace(bridge=bridge, client=None, reference_point=(-200, -200),
                              script_output=tmp_path, episode_id="fixture")
    plan, ports, feeds = science._row_layout(item, origin, 0, 1, set())
    sources = {}
    for name, (point, heading) in feeds.items():
        sources[name] = [*science._after((*point, heading), -1), heading]
        plan["phases"].append({"name": "feed_" + name, "actions": [science._ghost("transport-belt", point, heading)]})
    row = dict(origin=origin, ports=ports, sources=sources, growth_slots=7,
               packets=[dict(count=1, plan=plan, ack=science.plan_sha256(plan))])
    science._save(session, dict(version=2, episode_id="fixture", rows={item: row}))
    fake_survey(monkeypatch, [])
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_a, **_k: set())
    monkeypatch.setattr(live_base, "pole_network_id", lambda *_: 3)
    monkeypatch.setattr(live_base, "nearest_powered_pole", lambda *_a, **_k: ((70.5, 22.5), "medium-electric-pole"))
    monkeypatch.setattr(live_base, "entity_at", lambda *_: {"name": "medium-electric-pole"})
    body = {(x, y) for x in range(69, 72) for y in range(39, 42)}
    assert not body & research_operations._grid_external_reservations(session)

    def route():
        blocked = research_operations._grid_external_reservations(session)
        link = science.plan_new_belt_link(None, "nauvis", source=(70.5, 32.5), source_heading="south",
                                          destination=(70.5, 48.5), heading="south", owner="belt_research_labs_0",
                                          reserved_plan=science._plan([]), reserved_tiles=blocked)
        return {tile for a in link for tile in science.entity_footprint_tiles(a)}

    assert body & route()
    with use_session_config(OperationSessionConfig(compact_science_rows=True)):
        reserved = science.reserved_science_growth(bridge, "nauvis", "player")
        assert body <= reserved and (85, 40) in reserved
        assert not science.reserved_science_growth(bridge, "nauvis", "enemy")
        assert not reserved & science._exit_tiles(ports)
        assert not reserved & route()

        def capture(*args, **kwargs):
            assert reserved <= args[3]
            raise RuntimeError("bridge checked")
        monkeypatch.setattr(construction_coverage, "_power_bridge_hops", capture)
        with pytest.raises(RuntimeError, match="bridge checked"):
            construction_coverage.extend_power(object(), bridge, "nauvis", "player", (70.5, 57.5), lambda _: None)

        def coverage(*args, reserved_tiles):
            assert reserved <= reserved_tiles
            raise RuntimeError("coverage checked")
        monkeypatch.setattr(construction_coverage, "_repair_existing_roboport_power", coverage)
        with pytest.raises(RuntimeError, match="coverage checked"):
            construction_coverage.extend_roboport_coverage(object(), bridge, "nauvis", "player", (70.5, 57.5), print)

        saved = science._load(session)
        packet = science._build_packet(session, item, saved["rows"][item], sources, set(), 2, saved)
        assert "origin" not in packet and body <= science._footprint(packet["plan"])
        assert not body & science.reserved_science_growth(bridge, "nauvis", "player")
