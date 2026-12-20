# Path: tests/test_research_lab_grid.py | Purpose: Replay dual-lane commissioning, native readback and restart.
import copy
import json
import math
from collections import defaultdict
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, construction_coverage, dedicated_science, live_base
from orchestrator import research_operations as ops
from orchestrator.checkpoint_milestones import CheckpointEvaluator, FactorySnapshot, evaluate_milestone
from orchestrator.checkpoint_restart_state import (
    _validate_research_labs, export_restart_state, import_restart_state, sidecar_registry,
)
from orchestrator.material_reservations import MaterialReservationLedger, plan_material_bill
from orchestrator.operation_invocations import plan_sha256
from orchestrator.parts_mall import MaterialShortage
from orchestrator.work_state import WorkStateSignal
from planners.belt_bridge import DIRECTION_VECTORS
from planners.plan_validation import actions, entity_footprint_tiles
from planners.research_labs import (
    DEFAULT_LAB_GRID, LAB_GRID_VERSION, SCIENCE_BELT_SLOTS, SCIENCE_GRID_PACKS,
    belt_lab_grid, grid_pack_entrances, grid_transport_targets, lab_grid_reserved_tiles, lab_grid_site,
)
from planners.transport_occupancy import Occupant, RouteOccupancy
from training.laya_research import ResearchObjective, SCIENCE_PACKS, add_research_options, dedicated_science_options


def point(action):
    return action["position"]["x"], action["position"]["y"]


def step(pos, direction, distance=1):
    dx, dy = DIRECTION_VECTORS[direction]
    return pos[0] + distance * dx, pos[1] + distance * dy


def source_ports(grid, packs, gap):
    return {pack: [*step(entrance[:2], entrance[2], -gap), entrance[2]]
            for pack, entrance in grid_pack_entrances(grid).items() if pack in packs}


def plan_packet(grid, count, packs):
    return {"id": "belt_research_labs_0", "count": count, "sources": source_ports(grid, packs, 0),
            "plan": belt_lab_grid(grid, count, packs), "complete": True}


@pytest.mark.parametrize("dims", [DEFAULT_LAB_GRID, (1, 1), (1, 4), (4, 1), (2, 5), (4, 4)])
def test_repeating_grid_geometry_supports_all_slots_and_reachable_powered_prefixes(dims):
    rows, cols = dims
    grid = lab_grid_site((-17, 24), rows=rows, columns=cols)
    reserved = lab_grid_reserved_tiles(grid)
    entrances = grid_pack_entrances(grid)
    assert len(entrances) == len(set(entrances.values())) == 12
    assert sum(head[2] == "south" for head in entrances.values()) == 6
    assert sum(head[2] == "east" for head in entrances.values()) == 6
    assert {tuple(map(math.floor, p[:2])) for p in entrances.values()} <= reserved
    assert len(SCIENCE_BELT_SLOTS) == 6 and len(SCIENCE_GRID_PACKS) == 12
    assert SCIENCE_BELT_SLOTS[:2] == (("north", SCIENCE_PACKS[0], SCIENCE_PACKS[3]),
                                     ("north", SCIENCE_PACKS[1], SCIENCE_PACKS[2]))

    previous = []
    for count in range(1, rows * cols + 1):
        packet = plan_packet(grid, count, SCIENCE_GRID_PACKS)
        hardware = list(actions(packet["plan"]))
        assert all(a in hardware for a in previous)
        previous = hardware
        occupied = set()
        for a in hardware:
            footprint = entity_footprint_tiles(a)
            assert footprint <= reserved and occupied.isdisjoint(footprint)
            occupied.update(footprint)
        labs = [point(a) for a in hardware if a["entity"] == "lab"]
        assert labs == [(-15.5 + 4 * c, 25.5 + 4 * r) for r, c in (divmod(n, cols) for n in range(count))]
        poles = [point(a) for a in hardware if a["entity"] == "medium-electric-pole"]
        for a in hardware:
            if a["entity"] in {"lab", "fast-inserter"}:
                radius = 4.5 if a["entity"] == "lab" else 3.5
                x, y = point(a)
                assert any(max(abs(x - px), abs(y - py)) <= radius for px, py in poles)

        targets = grid_transport_targets(packet, grid)
        chains = [t for t in targets if t.get("pickup_name") == "lab"]
        reached = {labs[0]}
        for chain in chains:
            x, y = chain["pickup"]
            drop = chain["lab"]
            assert (drop[0] - x, drop[1] - y) in {(4, 0), (0, 4)}
            assert chain["pickup"] in reached and drop not in reached
            reached.add(drop)
        assert reached == set(labs)
        assert [t["lab"] for t in targets if t.get("pickup_name") == "transport-belt"] == [labs[0]] * 6


def lua_json(value):
    """Decode the arrays and dictionaries in the mock native receipt."""
    if not hasattr(value, "items"):
        return value
    entries = list(value.items())
    if entries and all(isinstance(key, int) for key, _ in entries):
        return [lua_json(value[i]) for i in range(1, len(entries) + 1)]
    return {key: lua_json(part) for key, part in entries}


def native_client(packet, *, blocked=None):
    """Generate mock engine topology and flow from placed footprint and belt direction."""
    lua = pytest.importorskip("lupa").LuaRuntime()
    lua.execute("""
        defines={direction={north=0,east=4,south=8,west=12},
                 entity_status={working=1},inventory={lab_input=1}}
        local f={}
        local entities={}
        local function find(name,x,y)
            for _,e in ipairs(entities) do
                if e.name==name and e.position.x==x and e.position.y==y then return e end
            end
        end
        local vec={north={0,-1},south={0,1},east={1,0},west={-1,0}}
        local function at(x,y)
            for _,e in ipairs(entities) do
                local bound=e.name=='lab' and 1.5 or 0.5
                if math.abs(e.position.x-x)<bound and math.abs(e.position.y-y)<bound then return e end
            end
        end
        function fixture(data, sources)
            for _,a in ipairs(data) do
                local e={name=a.entity,position=a.position,heading=a.direction,kind=a.underground_type,
                         direction=defines.direction[a.direction],force=f,unit_number=#entities+1,
                         status=0,inventory={},lines={{},{}},belt_neighbours={inputs={},outputs={}}}
                e.to_be_deconstructed=function() return false end
                e.get_transport_line=function(i) return {get_contents=function() return e.lines[i] end} end
                e.get_inventory=function() return {get_contents=function()
                    local out={}
                    for pack,count in pairs(e.inventory) do out[#out+1]={name=pack,count=count} end
                    return out
                end} end
                entities[#entities+1]=e
            end
            local required={}
            local function belt(e) return e and e.name=='transport-belt' end
            for pack,p in pairs(sources) do
                local e=find('transport-belt',p[1],p[2])
                e.lines[2]={{name=pack,count=1}}
                required[#required+1]={name=pack,amount=1}
            end
            f.current_research={name='mining-productivity-3',research_unit_ingredients=required}
            for _,e in ipairs(entities) do
                local x,y=e.position.x,e.position.y
                local d=vec[e.heading]
                if belt(e) then
                    local out=at(x+d[1],y+d[2])
                    if belt(out) then
                        e.belt_neighbours.outputs[1]=out
                        local parents=out.belt_neighbours.inputs
                        parents[#parents+1]=e
                    end
                elseif e.name=='fast-inserter' then
                    e.pickup_position={x=x+d[1],y=y+d[2]}
                    e.pickup_target=at(x+d[1],y+d[2])
                    e.drop_target=at(x-d[1],y-d[2])
                end
            end
            -- Follow surface belts, then repeatedly fill reachable lab inventories.
            -- An opposing side-load goes onto the near lane of a straight trunk.
            for pack,p in pairs(sources) do
                local e,lane=find('transport-belt',p[1],p[2]),2
                local limit=0
                while e.belt_neighbours.outputs[1] do
                    local out=e.belt_neighbours.outputs[1]
                    local d=vec[out.heading]
                    local dx,dy=e.position.x-out.position.x,e.position.y-out.position.y
                    if #out.belt_neighbours.inputs>1 and dx*d[1]+dy*d[2]==0 then
                        lane=(dx*d[2]-dy*d[1]>0) and 1 or 2
                    end
                    out.lines[lane][#out.lines[lane]+1]={name=pack,count=1}
                    e=out
                    limit=limit+1
                    assert(limit<=#entities)
                end
            end
            for _=1,#entities do
                local changed=false
                for _,e in ipairs(entities) do
                    local pick,drop=e.pickup_target,e.drop_target
                    if pick and drop and drop.name=='lab' then
                        local items=pick.inventory
                        if belt(pick) then
                            items={}
                            for _,lane in ipairs(pick.lines) do
                                for _,stack in ipairs(lane) do items[stack.name]=stack.count end
                            end
                        end
                        for pack,count in pairs(items) do
                            if not drop.inventory[pack] then drop.inventory[pack]=count;changed=true end
                        end
                    end
                end
                if not changed then break end
            end
            for _,e in ipairs(entities) do
                if e.name=='lab' then
                    local ready=true
                    for _,item in ipairs(required) do if not e.inventory[item.name] then ready=false end end
                    if ready then e.status=1 end
                end
            end
        end
        function edit(name,x,y) return find(name,x,y) end
        game={tick=120,forces={player=f},surfaces={nauvis={find_entities_filtered=function(q)
            if q.area then
                local devices={}
                for _,e in ipairs(entities) do
                    if e.name=='fast-inserter' then devices[#devices+1]=e end
                end
                return devices
            end
            local e=find(q.name,q.position[1],q.position[2])
            return e and {e} or {}
        end}}}
        rcon={print=function(s) result=s end}
    """)
    lua.globals().helpers = lua.table_from({
        "json_to_table": lambda value: lua.table_from(json.loads(value), recursive=True),
        "table_to_json": lambda value: json.dumps(lua_json(value)),
    })
    producers = [{"entity": "transport-belt", "direction": heading, "position": {"x": x, "y": y}}
                 for x, y, heading in packet["sources"].values()]
    hardware = [a for a in [*actions(packet["plan"]), *producers] if point(a) != blocked]
    lua.globals().fixture(lua.table_from(hardware, recursive=True),
                          lua.table_from(packet["sources"], recursive=True))

    def command(script):
        lua.execute(script.removeprefix(live_base.SILENT_COMMAND_PREFIX))
        return lua.globals().result

    return SimpleNamespace(command=command, edit=lua.globals().edit)


def test_native_transport_reaches_grid_frontier_and_strict_milestones():
    grid = lab_grid_site()
    packet = plan_packet(grid, 9, SCIENCE_PACKS)
    client = native_client(packet)
    transport = ops._check_lab_transport(client, packet, None, grid=grid)
    assert transport["frontier"]["position"] == [9.5, 9.5]
    assert transport["frontier"]["research"] == "mining-productivity-3"
    assert transport["arrived_at_frontier"] == transport["researching_at_frontier"] == sorted(SCIENCE_PACKS)
    assert [(row["packs"], row["counts"]) for row in transport["lanes"]] == [
        ([SCIENCE_PACKS[0], SCIENCE_PACKS[3]], [1, 1]), ([SCIENCE_PACKS[1], SCIENCE_PACKS[2]], [1, 1]),
    ]
    all_science = plan_packet(grid, 9, SCIENCE_GRID_PACKS)
    proof = ops._check_lab_transport(native_client(all_science), all_science, None, grid=grid)
    assert proof["arrived_at_frontier"] == sorted(SCIENCE_GRID_PACKS)
    assert [row["packs"] for row in proof["lanes"]] == [list(slot[1:]) for slot in SCIENCE_BELT_SLOTS]

    def snapshot(level, produced, consumed):
        return FactorySnapshot(tick=120, science={
            "labs": 9, "recyclers": 0, "mining_productivity_completed_level": level,
            "packs": {pack: {"produced": produced, "consumed": consumed} for pack in SCIENCE_PACKS},
        })

    baseline = snapshot(3, 0, 0)
    for milestone, version in (("C7", "c7-v1"), ("C8", "c8-v1"), ("C9", "c9-v2")):
        assert evaluate_milestone(milestone, snapshot(4, 1, 0), baseline=baseline).failed
        earned = evaluate_milestone(milestone, snapshot(4, 1, 1), baseline=baseline)
        assert earned.passed and earned.predicate_version == version
    assert evaluate_milestone("C9", snapshot(4, 1, 1), baseline=snapshot(4, 0, 0)).failed


@pytest.mark.parametrize("failure", ["wrong_lane", "disconnected_merge", "missing_arm", "reversed_arm", "bad_pickup"])
def test_native_transport_rejects_corrupt_lane_merge_or_lab_inserter(failure):
    grid = lab_grid_site()
    packet = plan_packet(grid, 9, SCIENCE_PACKS)
    targets = grid_transport_targets(packet, grid)
    arm = next(t for t in targets if t.get("pickup_name") == "lab")
    client = native_client(packet, blocked=arm["pos"] if failure == "missing_arm" else None)
    if failure == "wrong_lane":
        lane = next(t for t in targets if t.get("lane_sample"))
        belt = client.edit(lane["name"], *lane["pos"])
        belt.lines[1], belt.lines[2] = belt.lines[2], belt.lines[1]
    elif failure == "disconnected_merge":
        merge = next(t for t in targets if len(t.get("parents", ())) == 3)
        belt = client.edit(merge["name"], *merge["pos"])
        belt.belt_neighbours.inputs[3] = None
    elif failure == "reversed_arm":
        client.edit(arm["name"], *arm["pos"]).direction = 4
    elif failure == "bad_pickup":
        client.edit(arm["name"], *arm["pos"]).pickup_target = None
    with pytest.raises(WorkStateSignal, match="differs"):
        ops._check_lab_transport(client, packet, None, grid=grid)


@pytest.mark.parametrize("inherited_labs", [0, 2])
def test_sequential_grid_commission_restart_and_incremental_funding(monkeypatch, tmp_path, inherited_labs):
    from orchestrator.mall_builder import _mall_footprints_clear
    from orchestrator.science_feedstocks import _district_reserved_tiles

    episode = "grid-run"
    root = tmp_path / "opening/script-output"
    ledger = MaterialReservationLedger(root, episode_id=episode, surface="nauvis", force="player")
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    path = sidecar_registry(root, episode)["belt_research_labs"]
    grid = lab_grid_site((0, 0))
    reserve = lab_grid_reserved_tiles(grid)
    all_outlets = source_ports(grid, SCIENCE_PACKS, 5)
    available = {}
    monkeypatch.setattr(dedicated_science, "physical_science_output", lambda _s, pack, **_: available.get(pack))
    monkeypatch.setattr(ops, "load_json", lambda data: data)
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda *_: 5)
    sites = []

    def find_sites(_client, _surface, anchors, width, height, **constraints):
        sites.append((anchors, width, height, constraints))
        return {anchors[0]: (min(x for x, _ in reserve), min(y for _, y in reserve))}

    monkeypatch.setattr(live_base, "find_clear_areas", find_sites)
    installed, pending, bills = {}, {}, []
    submitted_hashes, waits = [], []
    power_failed = None
    funded = False

    def occupants():
        producer_belts = [dict(entity="transport-belt", direction=d, position={"x": x, "y": y})
                          for x, y, d in available.values()]
        return [Occupant("live_entity", entity_footprint_tiles(a),
                         name=a["entity"], direction=a.get("direction"),
                         underground_type=a.get("underground_type"))
                for a in [*installed.values(), *pending.values(), *producer_belts]]

    def occupied(_c, _s, low, high, **_kwargs):
        return {tile for o in occupants() for tile in o.tiles
                if low[0] <= tile[0] < high[0] and low[1] <= tile[1] < high[1]}

    monkeypatch.setattr(live_base, "transport_occupancy_snapshot",
                        lambda *_: SimpleNamespace(occupancy=RouteOccupancy(tuple(occupants()))))
    monkeypatch.setattr(live_base, "occupied_tiles", occupied)
    monkeypatch.setattr(live_base, "construction_entity_states",
                        lambda _c, _s, _f, keys: {key: "installed" if key in installed else
                                                 "pending" if key in pending else "unplaced" for key in keys})

    def submit(_c, _b, _surface, plan, _owner, _emit, **kwargs):
        assert kwargs["require_funded"]
        bill = plan_material_bill(plan)
        if not funded:
            raise MaterialShortage("grid", bill, {})
        bills.append(bill)
        submitted_hashes.append(plan_sha256(plan))
        for a in actions(plan):
            key = a["entity"], point(a)
            assert key not in installed and key not in pending
            pending[key] = a
        return {"ok": True, "tick": 120, "failed_placements": 0, "recipe_failures": 0}

    def await_placement(_c, _s, _f, placements, _emit, **scope):
        waits.append(scope)
        if not set(placements) <= installed.keys():
            raise WorkStateSignal("building", code="construction_wait", state="constructing",
                                  classification="intended_difficulty")

    monkeypatch.setattr(ab, "_submit", submit)
    monkeypatch.setattr(construction_coverage, "_await_bot_built_infrastructure", await_placement)
    monkeypatch.setattr(ab, "extend_power", lambda *args, **kwargs: True)

    def equipment_health(_c, _s, _f, plan):
        return {"entities": [{"expected": {"name": a["entity"], "position": a["position"]}, "found": True,
                               "status": "no_power" if power_failed == a["entity"] else "working",
                               "electric_network_id": 7, "energy": 10} for a in actions(plan)]}

    monkeypatch.setattr(live_base, "plan_entity_health", equipment_health)

    def command(script):
        return native_client(json.loads(path.read_bytes())["packets"][0]).command(script)

    status = {"schema_version": "1.0.0", "ok": True, "surface": "nauvis", "force": "player",
              "tick": 120, "labs": {"total": inherited_labs}}
    session = SimpleNamespace(client=SimpleNamespace(command=command),
                              bridge=SimpleNamespace(science_status=lambda *_: status),
                              reference_point=(0, 0), ops_dedicated_science_lines=True, emit=lambda _: None)

    assert ops.reserve_belt_lab_grid(session)["grid"] == grid
    assert sites[0][3]["avoid_all_resources"] is True
    assert _district_reserved_tiles(session.bridge) == reserve
    overlapping_mall = {"phases": [{"actions": [{"action_type": "place_ghost", "entity": "assembling-machine-2",
                                                "position": {"x": 9.5, "y": 9.5}}]}]}
    assert not _mall_footprints_clear(session.client, "nauvis", "player", overlapping_mall)
    objective = ResearchObjective()
    packs = dict.fromkeys(SCIENCE_PACKS, 1)
    board = {"needs": [], "targets": packs}
    history = []

    def lab_menu(*, incremental=True):
        observation = {
            "available": True, "technology": {"science_packs": packs}, "queue": [],
            "labs": {"total": inherited_labs + sum(name == "lab" for name, _ in installed), "working": 0},
            "owned_labs": ops.observe_owned_belt_labs(session, packs),
        }
        # Only the packs whose outlets have come online are unlocked in the C0 replay.
        enabled = packs if inherited_labs else available
        facts = {"enabled_recipes": dict.fromkeys(enabled, True)}
        menu = add_research_options({"options": []}, board, observation, facts, objective, dedicated=True,
                                    incremental_lab_history=history if incremental else None)
        menu = dedicated_science_options(menu, board, facts, history, observation, measurement_only=False,
                                         incremental_lab_feeds=incremental, sequential_packs=incremental)
        return [o for o in menu["options"] if o["family"] == "research_labs"]

    assert not lab_menu()
    prior_plan = []
    for index, pack in enumerate(SCIENCE_PACKS):
        available[pack] = all_outlets[pack]
        history.append({"operation": "scale_production", "need_id": f"science-line:{pack}", "params": {"item": pack},
                        "ok": True, "code": "producing", "details": {
                            "crafts": 1, "physical_outputs": {pack: available[pack]}}})
        option, = lab_menu()
        assert set(option["params"]["packs"]) == set(SCIENCE_PACKS[:index + 1])
        assert option["params"]["count"] == 1 + inherited_labs
        if index == 0:
            with pytest.raises(MaterialShortage):
                ops.build_labs(session, **option["params"])
            assert ops.observe_owned_belt_labs(session, packs)["state"] == "pending"
            funded = True
        with pytest.raises(WorkStateSignal, match="building"):
            ops.build_labs(session, **option["params"])
        proposed = json.loads(path.read_bytes())
        assert waits[-1]["yield_while_pending"] is True
        assert waits[-1]["submitted_hash"] == submitted_hashes[-1]
        assert proposed["packets"][0]["construction_ack"] == plan_sha256(proposed["packets"][0]["plan"])
        assert not proposed["packets"][0].get("complete")
        _validate_research_labs(path.read_bytes(), dedicated=True)
        proposal = list(actions(proposed["packets"][0]["plan"]))
        assert all(a in proposal for a in prior_plan)
        prior_plan = proposal
        assert bills[-1].get("fast-inserter", 0) == (1 if index < 2 else 0)
        assert bills[-1].get("lab", 0) == (1 if index == 0 else 0)
        if index == 1:
            with pytest.raises(WorkStateSignal, match="building"):
                ops.build_labs(session, **option["params"])
            assert len(bills) == 2
            assert waits[-1].get("submitted_hash") is None
            assert not waits[-1].get("yield_while_pending")
            restored_output = tmp_path / "restored/script-output"
            src = sidecar_registry(root, episode)
            for role in ("material_reservations", "steel_seed", "steel_district", "bootstrap_work", "oil_transaction"):
                src[role].parent.mkdir(parents=True, exist_ok=True)
                src[role].write_text("{}")
            baseline = FactorySnapshot()
            bundle = export_restart_state(root, episode, "mods-v1", baseline, [baseline], CheckpointEvaluator())
            import_restart_state(bundle, restored_output, episode_id=episode, mod_scope="mods-v1")
            restored = sidecar_registry(restored_output, episode)["belt_research_labs"]
            assert restored.read_bytes() == path.read_bytes()
            # Preserve native installed/ghost state while rebuilding the Python controller's ledger path.
            ledger.path = sidecar_registry(restored_output, episode)["material_reservations"]
            path = restored

        installed.update(pending)
        pending.clear()
        receipt = ops.build_labs(session, **option["params"])
        assert receipt["ok"] and receipt["grid"] == grid
        assert set(receipt["packs"]) == available.keys()
        assert len(bills) == index + 1 and len(sites) == 1
        if index < 3:
            assert not lab_menu() and not lab_menu(incremental=False)

    for equipment in ("lab", "fast-inserter"):
        power_failed = equipment
        assert ops.observe_owned_belt_labs(session, packs)["reason"] == "equipment_or_power"
        with pytest.raises(WorkStateSignal) as error:
            ops.build_labs(session, count=1 + inherited_labs, packs=packs)
        assert error.value.code == "research_lab_power_wait"
    power_failed = None
    prior = available[SCIENCE_PACKS[0]]
    available[SCIENCE_PACKS[0]] = [*prior[:2], "north"]
    assert ops.observe_owned_belt_labs(session, packs)["reason"] == "research_lab_source_wait"
    # Loss of the upstream outlet must not strand a verified, installed lab.
    power_failed = "lab"
    bridges = []
    monkeypatch.setattr(ab, "extend_power", lambda *args, **kw: bridges.append(args[4]))
    before = path.read_bytes()
    with pytest.raises(WorkStateSignal) as error:
        ops.build_labs(session, count=1 + inherited_labs, packs=packs)
    assert error.value.code == "research_lab_source_wait"
    assert len(bridges) == 1 and ("medium-electric-pole", bridges[0]) in installed
    assert path.read_bytes() == before
    key = next(key for key in installed if key[0] == "lab")
    pending[key] = installed.pop(key)
    with pytest.raises(WorkStateSignal) as error:
        ops.build_labs(session, count=1 + inherited_labs, packs=packs)
    assert error.value.code == "research_lab_source_wait" and len(bridges) == 1
    installed[key] = pending.pop(key)
    power_failed = None
    available[SCIENCE_PACKS[0]] = prior

    while sum(name == "lab" for name, _ in installed) < 9:
        (option,) = lab_menu(incremental=False)
        with pytest.raises(WorkStateSignal, match="building"):
            ops.build_labs(session, **option["params"])
        assert bills[-1] == option["row_bill"]
        installed.update(pending)
        pending.clear()
        assert ops.build_labs(session, **option["params"])["ok"]

    assert not lab_menu(incremental=False)
    observed = ops.observe_owned_belt_labs(session, packs)
    assert observed["state"] == "ready" and observed["committed"] == 9
    assert observed["transport"]["frontier"]["position"] == [9.5, 9.5]
    assert set(observed["transport"]["researching_at_frontier"]) == set(SCIENCE_PACKS)


def test_grid_sidecar_rejects_invalid_version_geometry_and_missing_route():
    grid = lab_grid_site()
    record = {"grid": grid, "baseline_labs": 0, "packets": [plan_packet(grid, 9, SCIENCE_PACKS)]}
    _validate_research_labs(json.dumps(record).encode(), dedicated=True)
    old = {"baseline_labs": 0, "packets": []}
    _validate_research_labs(json.dumps(old).encode(), dedicated=True)

    for key, value in (("version", "unknown-grid"), ("rows", 1)):
        invalid = copy.deepcopy(record)
        invalid["grid"][key] = value
        with pytest.raises(ValueError):
            _validate_research_labs(json.dumps(invalid).encode(), dedicated=True)
    invalid = copy.deepcopy(record)
    invalid["packets"][0]["sources"][SCIENCE_PACKS[0]][1] -= 1
    with pytest.raises(ValueError, match="Disconnected"):
        _validate_research_labs(json.dumps(invalid).encode(), dedicated=True)
    assert grid["version"] == LAB_GRID_VERSION


def test_unbuilt_science_lanes_reserve_their_approach_predecessors():
    grid = lab_grid_site((0, 0))
    reserved = lab_grid_reserved_tiles(grid)
    entrances = grid_pack_entrances(grid)
    for x, y, heading in entrances.values():
        assert tuple(map(math.floor, step((x, y), heading, -1))) in reserved


@pytest.mark.parametrize("labs", [0, 1])
def test_pending_grid_funding_survives_new_scale_orders_and_source_wait(tmp_path, monkeypatch, labs):
    """The final lane uses the existing lab and may outlive the refusal that funded it."""
    ledger = MaterialReservationLedger(tmp_path / "script-output", episode_id="resume", surface="nauvis", force="player")
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    grid = lab_grid_site((0, 0))
    packet = plan_packet(grid, 1, SCIENCE_PACKS)
    packet.pop("complete")
    path = ledger.path.with_suffix(".belt-research-labs.json")
    path.parent.mkdir(parents=True)
    record = {"grid": grid, "baseline_labs": 0, "packets": [packet]}
    path.write_text(json.dumps(record))
    original = path.read_bytes()
    packs = dict.fromkeys(SCIENCE_PACKS, 1)
    blue = "chemical-science-pack"
    owner = packet["id"]
    session = SimpleNamespace(client=object())
    remaining = {"transport-belt": 236, "underground-belt": 14}
    stock = remaining.copy()
    sources = copy.deepcopy(packet["sources"])
    monkeypatch.setattr(live_base, "plan_construction_status", lambda *_: {"remaining": remaining})
    monkeypatch.setattr(construction_coverage, "_owner_construction_stock",
                        lambda *args: stock if args[-1] == owner else None)
    monkeypatch.setattr(dedicated_science, "physical_science_output", lambda _, p, **kw: sources.get(p))
    history = [
        {"operation": "scale_production", "need_id": f"science-line:{blue}", "params": {"item": blue},
         "ok": False, "code": "material_shortage"},
        {"operation": "research_labs", "code": "research_lab_source_wait", "details": {"item": blue},
         "params": {"count": 1, "packs": packs}, "ok": False},
    ]
    project = {"state": "ready", "active": True, "missing": {}, "required": remaining, "reserved": remaining}
    calls = []

    def preview(**kwargs):
        calls.append(kwargs)
        return ops.funded_belt_lab_packet(session, **kwargs)

    def option(**override):
        observed = {"available": True, "technology": {"science_packs": packs}, "queue": [],
                    "labs": {"total": labs, "working": 0}, "owned_labs": ops.observe_owned_belt_labs(session, packs)}
        menu = add_research_options(
            {"options": []}, {"targets": packs, "needs": []}, observed, {}, ResearchObjective(), dedicated=True,
            incremental_lab_history=history, lab_receipt=history[-1], funded_lab_packet=preview,
            construction_projects={owner: {**project, **override}},
        )
        result, = menu["options"]
        return result

    for change in ({"active": False}, {"state": "supply_wait"}, {"missing": {"underground-belt": 1}}):
        assert not option(**change)["features"].get("funded_ready")
    assert not calls
    stock["underground-belt"] -= 1
    assert not option()["features"].get("funded_ready")
    stock.update(remaining)
    sources[blue][0] += 1
    assert not option()["features"].get("funded_ready")
    sources[blue][0] -= 1
    recovered = option()
    assert recovered["option_id"] == ("op.research_labs.reconcile" if labs else "op.research_labs.1")
    assert recovered["bill_owner"] == owner and recovered["row_bill"] == remaining
    assert recovered["params"] == {"count": 1, "packs": packs}
    assert recovered["features"]["verified_science_sources"] == sources
    assert recovered["features"]["funded_ready"] is True
    assert path.read_bytes() == original
    packet["construction_ack"] = plan_sha256(packet["plan"])
    path.write_text(json.dumps(record))
    calls.clear()
    assert not option()["features"].get("funded_ready")
    assert not calls


def test_grid_verifies_shared_producer_once_but_checks_both_ports_and_resurveys(monkeypatch):
    red, green = SCIENCE_PACKS[:2]
    gear = "iron-gear-wheel"
    sources = {red: [0.5, 3.5, "east"], green: [12.5, 4.5, "west"]}
    ports = {red: [1.5, 3.5, "east"], green: [11.5, 4.5, "west"]}
    rows = {p: {"packets": [{"ack": "ok"}], "sources": {gear: ports[p]}, "ports": {p: sources[p]}}
            for p in sources}
    rows[gear] = {"packets": [{"ack": "ok"}], "sources": {}, "ports": ports}
    seen = []
    monkeypatch.setattr(dedicated_science, "_load", lambda _: {"rows": rows})

    def verify(session, view, item):
        seen.append(item)
        return {"reason": "verified"}

    monkeypatch.setattr(dedicated_science, "_observe", verify)
    assert ops._physical_pack_sources(None, sources, sources) == sources
    assert seen == [gear, red, green]
    rows[green]["sources"][gear] = ports[red]
    with pytest.raises(WorkStateSignal) as error:
        ops._physical_pack_sources(None, sources, sources)
    assert error.value.details["source_failure"]["reason"] == "source_changed"
    assert seen == [gear, red, green, gear, red]


def test_affordable_but_blocked_lane_links_the_correct_repair_and_clears_stale_failure():
    """A failed crude survey belongs to the chemical pack, not to a new oil operation."""
    blue = "chemical-science-pack"
    packs = dict.fromkeys(SCIENCE_PACKS, 1)
    failure = {"item": blue, "source_failure": {"product": "crude-oil", "reason": "await extraction"}}
    history = [{"operation": "scale_production", "params": {"item": p}, "need_id": f"science-line:{p}",
                "ok": True, "code": "producing", "details": {"machines": 1}} for p in packs]
    observed = {"available": True, "technology": {"science_packs": packs}}

    def compile_options(features, receipts, disabled=()):
        lab = {"option_id": "op.research_labs.reconcile", "need_id": "research:labs", "family": "research_labs",
               "features": features}
        return dedicated_science_options(
            {"options": [lab], "needs": [{"need_id": "research:labs", "options": [lab["option_id"]]}]},
            {"targets": packs}, {"enabled_recipes": {p: p not in disabled for p in packs}}, receipts,
            observed, incremental_lab_feeds=True, sequential_packs=True, measurement_only=False,
        )["options"]

    lab, repair = compile_options({"lab_source_wait": failure}, history)
    assert repair["params"]["item"] == blue
    assert lab["features"]["awaiting_supply_options"] == [repair["option_id"]]
    assert repair["features"]["lab_source_repair"] == failure["source_failure"]
    assert "funded_ready" not in lab["features"]
    disabled, = compile_options({"lab_source_wait": failure}, history, [blue])
    assert "awaiting_supply_options" not in disabled["features"]
    history.append({"operation": "research_labs", "code": "research_lab_source_wait", "details": failure})
    assert len(compile_options({}, history)) == 2
    lab, = compile_options({"verified_science_sources": {blue: [1.5, 0.5, "west"]}}, history)
    assert lab["family"] == "research_labs"
