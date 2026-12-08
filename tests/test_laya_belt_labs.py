# Path: tests/test_laya_belt_labs.py | Purpose: Exercise physically routed, funded and resumed science labs.
import copy
import json
import math
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, construction_coverage, live_base, research_operations as ops
from orchestrator.checkpoint_restart_state import _validate_research_labs
from orchestrator.material_reservations import MaterialReservationLedger, plan_material_bill
from orchestrator.parts_mall import MaterialShortage
from orchestrator.science_diagnosis import SCIENCE_STATUS_VERSION
from orchestrator.work_state import WorkStateSignal
from planners.belt_bridge import DIRECTION_VECTORS
from planners.plan_validation import actions, entity_footprint_tiles
from planners.research_labs import (
    PACK_LANES, belt_lab_row, lab_transport_targets, lane_head, logistic_lab_row, validate_belt_lab_packet,
)
from planners.transport_occupancy import Occupant, RouteOccupancy

pytestmark = pytest.mark.deterministic
PACKS = dict.fromkeys(PACK_LANES, 1)


def test_all_four_belts_reach_every_lab_with_power():
    plan = belt_lab_row(6, PACKS, origin=(-21, -33))
    bill = plan_material_bill(plan)
    assert bill == {"lab": 6, "inserter": 12, "long-handed-inserter": 12,
                    "transport-belt": 72, "medium-electric-pole": 6}
    poles = [a["position"] for a in actions(plan) if a["entity"] == "medium-electric-pole"]
    labs = [a for a in actions(plan) if a["entity"] == "lab"]
    deliveries = {tuple(lab["position"].values()): set() for lab in labs}
    for arm in (a for a in actions(plan) if a["entity"].endswith("inserter")):
        x, y = arm["position"]["x"], arm["position"]["y"]
        dx, dy = DIRECTION_VECTORS[arm["direction"]]
        reach = 2 if arm["entity"] == "long-handed-inserter" else 1
        pickup, drop = (x + dx * reach, y + dy * reach), (x - dx * reach, y - dy * reach)
        assert any(a["entity"] == "transport-belt" and tuple(a["position"].values()) == pickup for a in actions(plan))
        pack = next(p for p in PACKS if lane_head((-21, -33), p)[1] == pickup[1])
        lab, = [a for a in labs if (math.floor(drop[0]), math.floor(drop[1])) in entity_footprint_tiles(a)]
        deliveries[tuple(lab["position"].values())].add(pack)
        assert any(max(abs(p["x"] - x), abs(p["y"] - y)) <= 3 for p in poles)
    assert all(delivered == PACKS.keys() for delivered in deliveries.values())


def test_physical_lab_packet_funds_resumes_and_extends(monkeypatch, tmp_path):
    from orchestrator import dedicated_science
    ledger = MaterialReservationLedger(tmp_path, episode_id="physical", surface="nauvis", force="player")
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    path = ledger.path.with_suffix(".belt-research-labs.json")
    legacy = ledger.path.with_suffix(".research-labs.json")
    legacy.parent.mkdir(parents=True, exist_ok=True)
    old_plan = logistic_lab_row(1, PACKS, origin=(90, 90))
    old_plan.update(surface="nauvis", force="player")
    inherited = json.dumps({"baseline_labs": 0, "packets": [
        {"id": "research_labs_0", "count": 1, "complete": True, "plan": old_plan}]})
    legacy.write_text(inherited)
    native = {"schema_version": SCIENCE_STATUS_VERSION, "ok": True, "surface": "nauvis", "force": "player",
              "tick": 100, "labs": {"total": 1}}
    monkeypatch.setattr(ops, "load_json", lambda value: value)
    sites = []
    sources = {pack: (-8.5, lane_head((0, 0), pack)[1], "east") for pack in PACKS}
    sources["automation-science-pack"] = (-8.5, 4.5, "north")
    missing_pack = next(iter(PACKS))
    monkeypatch.setattr(dedicated_science, "physical_science_output",
                        lambda _s, pack, **_: None if pack == missing_pack else sources[pack])
    occupants = [Occupant("live_entity", frozenset({(math.floor(x), math.floor(y))}),
                          name="transport-belt", direction=heading)
                 for x, y, heading in sources.values()]
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot",
                        lambda *_: SimpleNamespace(occupancy=RouteOccupancy(tuple(occupants))))
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda *_: 5)
    blocker = set()
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_: set(blocker))
    def site(_c, _s, near, width, height, **kwargs):
        sites.append(near)
        extending = bool(json.loads(path.read_text())["packets"])
        assert (width, height) == ((3, 9) if extending else (11, 9))
        return dict.fromkeys(near, (9, 0) if extending else (-2, 0))
    monkeypatch.setattr(live_base, "find_clear_areas", site)
    states = {}
    monkeypatch.setattr(live_base, "construction_entity_states",
                        lambda _c, _s, _f, keys: {k: states.get(k, "unplaced") for k in keys})
    plans = []
    funded = False
    quoted_bill = {}
    def submit(_c, _b, _surface, plan, _owner, _emit, **kwargs):
        assert kwargs["require_funded"]
        assert all(a["action_type"] == "place_ghost" for a in actions(plan))
        if not funded:
            quoted_bill.update(plan_material_bill(plan))
            raise MaterialShortage("owned lab build", quoted_bill, {})
        plans.append(copy.deepcopy(plan))
        for a in actions(plan):
            key = a["entity"], (a["position"]["x"], a["position"]["y"])
            assert key not in states
            states[key] = "pending"
        return dict(ok=True, tick=51, failed_placements=0, recipe_failures=0)

    def wait(_c, _s, _f, placements, _emit, **kwargs):
        if any(states[k] != "installed" for k in placements):
            raise WorkStateSignal("building", code="construction_wait", classification="intended_difficulty",
                                  state="constructing")

    monkeypatch.setattr(ab, "_submit", submit)
    monkeypatch.setattr(construction_coverage, "_await_bot_built_infrastructure", wait)
    monkeypatch.setattr(ab, "extend_power", lambda *_: True)
    monkeypatch.setattr(ab, "ensure_logistic_coverage", lambda *_: pytest.fail("bot-fed lab"))
    power, broken = 100, []
    monkeypatch.setattr(live_base, "plan_entity_health", lambda *_args: {"entities": [
        {"expected": {"name": a["entity"], "position": a["position"]}, "found": True,
         "electric_network_id": 1, "energy": power, "status": "working"}
        for a in actions(_args[-1])]})
    session = SimpleNamespace(client=SimpleNamespace(command=lambda _: json.dumps({"bad": broken})),
                              bridge=SimpleNamespace(science_status=lambda *_: native),
                              reference_point=(0, 0), emit=lambda _: None, ops_dedicated_science_lines=True)
    assert ops.observe_owned_belt_labs(session, PACKS) == {"state": "unowned"}
    assert ops.build_labs(session, count=1, packs=PACKS)["code"] == "research_lab_unowned"
    restored_row_record = json.dumps({"baseline_labs": 1, "packets": []})
    path.write_text(restored_row_record)
    with pytest.raises(WorkStateSignal, match="verified"):
        ops.build_labs(session, count=4, packs=PACKS)
    assert not sites and not plans and path.read_text() == restored_row_record
    missing_pack = None
    blocker.add((1, 4))
    with pytest.raises(WorkStateSignal, match="occupied"):
        ops.build_labs(session, count=4, packs=PACKS)
    assert not plans and path.read_text() == restored_row_record
    blocker.clear()
    with pytest.raises(MaterialShortage):
        ops.build_labs(session, count=4, packs=PACKS)
    assert quoted_bill["lab"] == 3 and quoted_bill["transport-belt"] > 3 * 3 * 4
    assert not plans and not states and path.exists()
    assert ops.observe_owned_belt_labs(session, PACKS) == {
        "state": "pending", "reason": "construction", "committed": 3, "target_count": 4}
    selected = json.loads(path.read_text())["packets"][0]["plan"]
    funded = True
    with pytest.raises(WorkStateSignal, match="building"):
        ops.build_labs(session, count=4, packs=PACKS)
    _validate_research_labs(path.read_bytes(), dedicated=True)
    packet = json.loads(path.read_text())["packets"][0]
    assert path.exists() and packet["construction_ack"] and len(sites) == 2
    assert {a["entity"] for a in actions(plans[0])} <= {
        "lab", "inserter", "long-handed-inserter", "transport-belt", "underground-belt", "medium-electric-pole",
    }
    assert plans[0] == selected and plan_material_bill(plans[0]) == quoted_bill
    assert quoted_bill["inserter"] == 3 * 2
    for phase in selected["phases"][1:]:
        assert all(a["entity"] in {"transport-belt", "underground-belt"} for a in phase["actions"])
    # Resumption checks the line's current identity and never adopts a relocated output.
    first = next(iter(PACKS))
    original = sources[first]
    sources[first] = (original[0], original[1], "west")
    with pytest.raises(WorkStateSignal, match="verified"):
        ops.build_labs(session, count=4, packs=PACKS)
    sources[first] = original
    states.update(dict.fromkeys(states, "installed"))
    assert ops.build_labs(session, count=4, packs=PACKS)["ok"]
    assert len(plans) == 1 and len(sites) == 2
    lost = ("transport-belt", lane_head((0, 0), first))
    del states[lost]
    with pytest.raises(WorkStateSignal, match="building"):
        ops.build_labs(session, count=5, packs=PACKS)
    assert plan_material_bill(plans[-1]) == {"transport-belt": 1} and states[lost] == "pending"
    states[lost] = "installed"
    with pytest.raises(WorkStateSignal, match="building"):
        ops.build_labs(session, count=5, packs=PACKS)
    states.update(dict.fromkeys(states, "installed"))
    receipt = ops.build_labs(session, count=5, packs=PACKS)
    assert receipt == {"ok": True, "code": "research_labs_submitted", "committed": 4, "target_count": 5,
                       "baseline_labs": 1, "feed_mode": "belt"}
    before_observation = path.read_bytes()
    def observed():
        return ops.observe_owned_belt_labs(session, PACKS)

    assert observed() == {"state": "ready", "committed": 4, "target_count": 5, "working": 4}
    power = 0
    assert observed()["reason"] == "equipment_or_power"
    power = 100
    broken.append([2.5, 4.5])
    assert observed()["reason"] == "research_lab_belt_readback_wait"
    broken.clear()
    assert path.read_bytes() == before_observation
    assert legacy.read_text() == inherited and packet["id"] == "belt_research_labs_0"
    _validate_research_labs(path.read_bytes(), dedicated=True)
    assert len(plans) == 3 and len(plans[-1]["phases"]) == 1
    for pack in PACKS:
        x, y = lane_head((0, 0), pack)
        assert states["transport-belt", (x + 8, y)] == states["transport-belt", (x + 9, y)] == "installed"
    bad = copy.deepcopy(packet)
    bad["plan"]["phases"][1]["actions"].pop()
    with pytest.raises(ValueError, match="Disconnected"):
        validate_belt_lab_packet(bad)
    bad = copy.deepcopy(packet)
    bad["plan"]["phases"][1]["actions"][0]["entity"] = "inserter"
    with pytest.raises(ValueError, match="route hardware"):
        validate_belt_lab_packet(bad)
    bad = copy.deepcopy(packet)
    bad["sources"][first] = bad["sources"][first][:2]
    with pytest.raises(ValueError, match="pack sources"):
        validate_belt_lab_packet(bad)


@pytest.mark.lua
def test_native_lab_readback_checks_outlet_belt_underground_peer_and_lab_targets():
    lua = pytest.importorskip("lupa").LuaRuntime()
    lua.execute("""
        local entities={}
        local f={}
        local function entity(name,x,y,dir)
            local e={name=name,position={x=x,y=y},direction=dir,belt_neighbours={inputs={}},
                     unit_number=#entities+1,force=f,to_be_deconstructed=function() return false end}
            entities[#entities+1]=e
            return e
        end
        source=entity("transport-belt",-6.5,1.5,4)
        entrance=entity("underground-belt",-5.5,1.5,4)
        exit=entity("underground-belt",-1.5,1.5,4)
        entrance.belt_to_ground_type="input";exit.belt_to_ground_type="output"
        entrance.underground_belt_neighbour=exit;exit.underground_belt_neighbour=entrance
        source.belt_neighbours.outputs={entrance}
        entrance.belt_neighbours.inputs={source}
        local prior=exit
        for x=-0.5,2.5 do
            local b=entity("transport-belt",x,1.5,4);b.belt_neighbours.inputs={prior};prior=b
        end
        lab=entity("lab",1.5,4.5,0)
        arm=entity("inserter",1.5,2.5,0)
        arm.pickup_position={x=1.5,y=1.5};arm.drop_target=lab
        defines={direction={north=0,east=4,south=8,west=12}}
        foreign=entity("inserter",1.5,6.5,8)
        game={forces={player=f},surfaces={nauvis={find_entities_filtered=function(q)
            if q.area then return {arm,foreign} end
            for _,e in ipairs(entities) do
                if e.name==q.name and e.position.x==q.position[1] and e.position.y==q.position[2] then
                    return {e}
                end
            end
            return {}
        end}}}
        rcon={print=function(s) result=s end}
    """)
    lua.globals().helpers = lua.table_from({
        "json_to_table": lambda payload: lua.table_from(json.loads(payload), recursive=True),
        "table_to_json": lambda reply: json.dumps({"bad": [list(p.values()) for p in reply.bad.values()]}),
    })
    def command(script):
        lua.execute(script.removeprefix(live_base.SILENT_COMMAND_PREFIX))
        return lua.globals().result
    pack = "automation-science-pack"
    plan = belt_lab_row(1, {pack: 1})
    def ghost(name, x, facing="east", **kwargs):
        return dict(action_type="place_ghost", entity=name, position={"x": x, "y": 1.5}, direction=facing, **kwargs)
    plan["phases"].append({"name": "supply_" + pack, "actions": [
        ghost("underground-belt", -5.5, underground_type="input"),
        ghost("underground-belt", -1.5, underground_type="output"), ghost("transport-belt", -0.5),
    ]})
    packet = dict(id="belt_research_labs_0", count=1, origin=[0, 0], plan=plan, sources={pack: [-6.5, 1.5, "east"]})
    check = lambda: ops._check_lab_transport(SimpleNamespace(command=command), packet, None)
    check()
    for change, restore in (
        ("exit.underground_belt_neighbour=nil", "exit.underground_belt_neighbour=entrance"),
        ("entrance.belt_neighbours.inputs={source,exit}", "entrance.belt_neighbours.inputs={source}"),
        ("source.belt_neighbours.outputs={}", "source.belt_neighbours.outputs={entrance}"),
        ("arm.drop_target=nil", "arm.drop_target=lab"),
        ("source.direction=12", "source.direction=4"),
        ("foreign.drop_target=lab", "foreign.drop_target=nil"),
        ("foreign.drop_position=entrance.position", "foreign.drop_position=nil"),
    ):
        lua.execute(change)
        with pytest.raises(WorkStateSignal, match="verified route"):
            check()
        lua.execute(restore)
        check()


def test_lab_packet_cap_is_twelve_and_backward_compatible(monkeypatch, tmp_path):
    plan = belt_lab_row(12, PACKS, origin=(0, 0))
    assert sum(a["entity"] == "lab" for a in actions(plan)) == 12
    logistic = logistic_lab_row(12, PACKS, origin=(0, 0))
    assert sum(a["entity"] == "lab" for a in actions(logistic)) == 12
    with pytest.raises(ValueError, match="1..12"):
        belt_lab_row(13, PACKS, origin=(0, 0))
    with pytest.raises(ValueError, match="1..12"):
        logistic_lab_row(13, PACKS, origin=(0, 0))
    record = {"baseline_labs": 0, "packets": [
        {"id": "belt_research_labs_0", "count": 12, "origin": [0, 0], "complete": True,
         "plan": {**plan, "surface": "nauvis", "force": "player"},
         "sources": {pack: [-5.5, lane_head((0, 0), pack)[1], "east"] for pack in PACKS}},
    ]}
    # Legacy packets with <=6 labs and new packets up to 12 labs validate cleanly.
    small = {"baseline_labs": 0, "packets": [
        {"id": "research_labs_0", "count": 6, "complete": True,
         "plan": {**logistic_lab_row(6, PACKS), "surface": "nauvis", "force": "player"}},
    ]}
    _validate_research_labs(json.dumps(small).encode(), dedicated=False)
    for pack, src in record["packets"][0]["sources"].items():
        record["packets"][0]["plan"]["phases"].append({"name": "supply_" + pack, "actions": [
            {"action_type": "place_ghost", "entity": "transport-belt", "direction": "east",
             "position": {"x": src[0] + d, "y": src[1]}} for d in range(1, 6)
        ]})
    _validate_research_labs(json.dumps(record).encode(), dedicated=True)


def test_off_axis_lab_routing_reserves_source_plus_one_corridor(monkeypatch):
    # Tick-2102490 geometry: previous 1-lab packet at [8, 42] ends at x=10.5; x=21.5 has a crossing belt.
    previous = {
        "id": "belt_research_labs_0",
        "count": 1,
        "origin": [8, 42],
        "sources": {pack: [0.5, lane_head((8, 42), pack)[1], "east"] for pack in PACKS},
        "plan": {**belt_lab_row(1, PACKS, origin=(8, 42)), "surface": "nauvis", "force": "player"},
    }
    occupants = [
        Occupant("live_entity", frozenset({(math.floor(a["position"]["x"]), math.floor(a["position"]["y"]))}),
                 name=a["entity"], direction=a.get("direction"))
        for a in actions(previous["plan"])
    ]
    # Vertical iron-plate belt blocking inline expansion at x=21.5.
    for y in range(40, 53):
        occupants.append(Occupant("live_entity", frozenset({(21, y)}), name="transport-belt", direction="south"))
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot",
                        lambda *_: SimpleNamespace(occupancy=RouteOccupancy(tuple(occupants))))
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda *_: 5)
    monkeypatch.setattr(live_base, "occupied_tiles",
                        lambda _c, _s, low, high: {t for o in occupants for t in o.tiles
                                                   if low[0] <= t[0] < high[0] and low[1] <= t[1] < high[1]})

    packet = {"id": "belt_research_labs_1", "count": 4}
    # Off-axis south (11, 54) and east past x=21.5 (24, 42) must both route without crowding (source + 1).
    for origin in ((11, 54), (24, 42)):
        routed = ops._route_lab_packet(None, packet, previous, previous["sources"], origin)
        validate_belt_lab_packet(routed, previous)
        source_plus_one = {
            pack: (12.5, lane_head((8, 42), pack)[1]) for pack in PACKS
        }
        for phase in routed["plan"]["phases"][1:]:
            pack = phase["name"].removeprefix("supply_")
            positions = {(a["position"]["x"], a["position"]["y"]) for a in phase["actions"]}
            for other, pt in source_plus_one.items():
                if other != pack:
                    assert pt not in positions


def test_wave4a_owned_lab_adds_feeds_around_green_line_crossing(monkeypatch):
    red, green, blue, purple = PACKS
    origin = (10, 80)

    def belt(x, y, direction):
        return {"action_type": "place_ghost", "entity": "transport-belt", "direction": direction,
                "position": {"x": x, "y": y}}

    # C6-sequential_packs-s99602, first wait at tick 867937. The green line's
    # inserter ingredient feed crosses the red-fed lab's south loader row.
    outlets = {red: (9.5, 79.5, "west"), green: (-16.5, 94.5, "west"),
               blue: (-58.5, -23.5, "west"), purple: (25.5, 94.5, "west")}
    plan = belt_lab_row(1, {red: 1}, origin=origin)
    plan.update(surface="nauvis", force="player")
    plan["phases"].append({"name": "supply_" + red, "actions": [
        belt(8.5, 79.5, "west"), belt(7.5, 79.5, "south"), belt(7.5, 80.5, "south"),
        *(belt(x + 0.5, 81.5, "east") for x in range(7, 10)),
    ]})
    packet = {"id": "belt_research_labs_0", "count": 1, "origin": list(origin),
              "complete": True, "sources": {red: list(outlets[red])}, "plan": plan}
    feed = [belt(x + 0.5, 86.5, "west") for x in range(-16, 64)]
    feed.extend(belt(-16.5, y + 0.5, "south") for y in (86, 87))
    red_output = [belt(x + 0.5, 79.5, "west") for x in range(9, 13)]
    infrastructure = [*feed, *red_output, *actions(plan), belt(*outlets[green])]
    monkeypatch.setattr("orchestrator.dedicated_science.physical_science_output",
                        lambda _, pack, **__: outlets[pack])

    def occupied(_c, _s, low, high):
        return {tile for action in infrastructure for tile in entity_footprint_tiles(action)
                if low[0] <= tile[0] < high[0] and low[1] <= tile[1] < high[1]}

    def snapshot(*_):
        occupants = tuple(Occupant("live_entity", entity_footprint_tiles(a), name=a["entity"],
                                   direction=a.get("direction"), underground_type=a.get("underground_type"))
                          for a in infrastructure)
        return SimpleNamespace(occupancy=RouteOccupancy(occupants))

    monkeypatch.setattr(live_base, "occupied_tiles", occupied)
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", snapshot)
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda *_: 5)
    monkeypatch.setattr(live_base, "find_clear_areas", lambda *_a, **_kw: pytest.fail("lab is already sited"))

    sources = {pack: list(outlets[pack]) for pack in (red, green)}
    with pytest.raises(WorkStateSignal) as collision:
        ops._route_lab_packet(None, packet, None, sources, origin, side_feeds={})
    assert collision.value.code == "research_lab_collision_wait"
    assert collision.value.details["tile"] == (10, 86)

    session = SimpleNamespace(client=None)
    for pack in (green, blue, purple):
        if pack != green:
            # Purple had no recorded outlet. Use a separate east approach to exercise both end faces.
            infrastructure.append(belt(*outlets[pack]))
        old = list(actions(packet["plan"]))
        updated = ops._physical_lab_plan(session, packet, None, dict.fromkeys((*packet["sources"], pack), 1))
        assert updated["origin"] == list(origin) and updated["count"] == 1
        assert pack in updated["sources"]
        current = list(actions(updated["plan"]))
        assert all(a in current for a in old)
        additions = [a for a in current if a not in old]
        assert not {t for a in additions for t in entity_footprint_tiles(a)} & occupied(
            None, "nauvis", (-200, -200), (200, 200)
        )
        _validate_research_labs(json.dumps({"baseline_labs": 0, "packets": [updated]}).encode(), dedicated=True)
        infrastructure.extend(additions)
        packet = updated

    assert packet["side_feeds"] == {green: "west", purple: "east"}
    targets = lab_transport_targets(packet)
    loaders = {a["pos"]: (a["pickup"], a["lab"]) for a in targets if "lab" in a}
    assert loaders == {
        (11.5, 82.5): ((11.5, 81.5), (11.5, 84.5)),
        (9.5, 84.5): ((8.5, 84.5), (11.5, 84.5)),
        (12.5, 82.5): ((12.5, 80.5), (11.5, 84.5)),
        (13.5, 84.5): ((14.5, 84.5), (11.5, 84.5)),
    }


def test_collect_research_reports_uses_inline_bundle_and_single_rcon_fallback():
    bundle = {
        "research": {"ok": True, "tick": 100, "force": "player", "research_queue": []},
        "science": {"schema_version": "1.0.0", "ok": True, "tick": 100, "surface": "nauvis", "force": "player",
                    "research": {"current": None, "progress": 0, "queue": [], "current_science_packs": {}},
                    "labs": {"total": 1, "working": 1, "status_counts": {"working": 1}, "input_inventory": {},
                             "entries": {}}},
        "options": {"ok": True, "tick": 100, "force": "player", "research_queue": {}, "options": {}},
        "capacity": {"tick": 100, "force": "player", "canonical": "mining-productivity-3",
                     "unit_energy": 3600, "lab_speed": 1, "speed_bonus": 2.5},
    }
    calls = []
    bridge_inline = SimpleNamespace(
        research_bundle_inline=lambda **kw: (calls.append(kw), bundle)[1],
        research_status=lambda **_: pytest.fail("should not fall back to file reports"),
    )
    out = ops.collect_research_reports(bridge_inline, surface="nauvis", force="player", requested="mining-productivity-4")
    assert calls == [{"surface": "nauvis", "force": "player", "technology": "mining-productivity-4"}]
    assert out["options"]["options"] == [] and out["options"]["research_queue"] == []
    assert out["science"]["labs"]["entries"] == []

    # When research_bundle_inline returns None (archived/older mod), fall back to 1 inline Lua RCON read.
    rcon_cmds = []
    bridge_rcon = SimpleNamespace(
        research_bundle_inline=lambda **_: None,
        command=lambda text: (rcon_cmds.append(text), json.dumps(bundle))[1],
        research_status=lambda **_: pytest.fail("should not use 4-file fallback when single RCON succeeds"),
    )
    out2 = ops.collect_research_reports(bridge_rcon, surface="nauvis", force="player", requested="mining-productivity-4")
    assert len(rcon_cmds) == 1 and rcon_cmds[0].startswith("/sc ")
    assert out2["capacity"]["unit_energy"] == 3600 and out2["options"]["options"] == []


def test_incremental_green_route_preserves_both_end_loaders_for_blue_and_purple(monkeypatch):
    red, green, blue, purple = PACK_LANES
    origin = (0, 0)
    outlets = {red: (-8.5, 1.5, "east"), green: (8.5, 5.5, "west"),
               blue: (-15.5, 10.5, "east"), purple: (14.5, 10.5, "west")}

    def belt(x, y, heading):
        return {"action_type": "place_ghost", "entity": "transport-belt", "direction": heading,
                "position": {"x": x, "y": y}}

    plan = belt_lab_row(1, {red: 1}, origin=origin)
    plan.update(surface="nauvis", force="player")
    plan["phases"].append({"name": "supply_" + red,
                          "actions": [belt(x + .5, 1.5, "east") for x in range(-8, 0)]})
    packet = {"id": "belt_research_labs_0", "count": 1, "origin": list(origin),
              "sources": {red: list(outlets[red])}, "plan": plan}
    hardware = [*actions(plan), belt(*outlets[red]), belt(*outlets[green])]
    blocked = {(0, 0), (0, 8), (5, 6), (6, 6), (7, 6)}
    # Without an end reservation the cheap green route crosses both end approaches
    # on its way to the default south lane.
    west_approach = (-2, 5)

    def occupied(_client, _surface, low, high):
        tiles = blocked.union(*(entity_footprint_tiles(a) for a in hardware))
        return {tile for tile in tiles if low[0] <= tile[0] < high[0] and low[1] <= tile[1] < high[1]}

    def snapshot(*_):
        occupants = [Occupant("live_entity", entity_footprint_tiles(a), name=a["entity"],
                              direction=a.get("direction"), underground_type=a.get("underground_type"))
                     for a in hardware]
        occupants.append(Occupant("terrain", frozenset(blocked)))
        return SimpleNamespace(occupancy=RouteOccupancy(tuple(occupants)))

    monkeypatch.setattr(live_base, "occupied_tiles", occupied)
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", snapshot)
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda *_: 5)
    monkeypatch.setattr("orchestrator.dedicated_science.physical_science_output",
                        lambda _, pack, **__: outlets[pack])
    session = SimpleNamespace(client=None)
    for pack in (green, blue, purple):
        if pack != green:
            hardware.append(belt(*outlets[pack]))
        old = list(actions(packet["plan"]))
        updated = ops._physical_lab_plan(session, packet, None, dict.fromkeys((*packet["sources"], pack), 1))
        new = list(actions(updated["plan"]))
        assert all(a in new for a in old)
        added = [a for a in new if a not in old]
        added_tiles = set().union(*(entity_footprint_tiles(a) for a in added))
        assert added_tiles.isdisjoint(occupied(None, "nauvis", (-100, -100), (100, 100)))
        if pack == green:
            assert west_approach not in added_tiles
            assert (4, 5) not in added_tiles
        hardware.extend(added)
        packet = updated
    assert set(packet["side_feeds"]) == {blue, purple}
    assert set(packet["side_feeds"].values()) == {"west", "east"}
    assert len([target for target in lab_transport_targets(packet) if "lab" in target]) == 4
