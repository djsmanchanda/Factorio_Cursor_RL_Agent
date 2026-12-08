# Path: tests/test_wave19_trunk_branch_reservation.py | Purpose: Replay the Wave 17 inserter and iron trunk collision.
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from orchestrator import dedicated_science as science, foundation_plate_trunks as trunks, live_base, science_feedstocks
from orchestrator.stage_transport import next_shared_consumer_port, plan_new_belt_link, shared_consumer_placements
from orchestrator.work_state import WorkStateSignal
from planners.belt_bridge import DIRECTION_VECTORS
from planners.plan_validation import actions, entity_footprint_tiles, validate_build_plan
from planners.smelter_block import generate_managed_refinery_plan
from planners.transport_occupancy import Occupant, RouteOccupancy
from tests.support.belt_flow import tile_of, trace

pytestmark = pytest.mark.deterministic

IRON, RED, GREEN = "iron-plate", "automation-science-pack", "logistic-science-pack"
BELT, UNDERGROUND = "transport-belt", "underground-belt"
SURFACE, FORCE = "nauvis", "player"
ORIGIN = (157, 57)
SOURCES = {
    "electronic-circuit": [75.5, 46.5, "south"],
    "iron-gear-wheel": [164.5, 32.5, "south"],
    IRON: [153.5, 21.5, "south"],
}
COLLISION = (156.5, 20.5)
DIR_NUMBERS = {"north": 0, "east": 4, "south": 8, "west": 12}
REACH = {UNDERGROUND: 5}


# Wave 17 seq_shared, frozen revision 3e35b540. Both returned plans have
# digest 7f737764ac82ca05987fb71252e0ee9cec88312c687fbece8ceae8e6301e6ddb.
# s204110 D357-D372, invocation edd950385f2749029942baa3187af588, tick 951615.
# s99607 D251-D273, invocation 93914c5718c84bbaa42cdd4ead9b0119, tick 898297.
# The iron row's recorded source tier differs. The outlet, row, and paths agree.
RECORDED_SOURCE_TIERS = {204110: 12, 99607: 6}


def _run(x, y, direction, count=1):
    dx, dy = DIRECTION_VECTORS[direction]
    return [science._ghost(BELT, (x + n * dx, y + n * dy), direction) for n in range(count)]


def _tunnel(x, y, direction, span):
    dx, dy = DIRECTION_VECTORS[direction]
    return [
        {**science._ghost(UNDERGROUND, (x, y), direction), "underground_type": "input"},
        {**science._ghost(UNDERGROUND, (x + span * dx, y + span * dy), direction), "underground_type": "output"},
    ]


def _old_iron_feed():
    return [
        *_run(153.5, 22.5, "east", 3), *_run(156.5, 22.5, "north", 4),
        *_run(156.5, 18.5, "west", 2), *_run(154.5, 18.5, "south"),
        *_tunnel(154.5, 19.5, "south", 5), *_run(154.5, 25.5, "south", 5),
        *_tunnel(154.5, 30.5, "south", 5), *_run(154.5, 36.5, "south", 10),
        *_tunnel(154.5, 46.5, "south", 5), *_run(154.5, 52.5, "south", 4),
        *_tunnel(154.5, 56.5, "south", 2), *_run(154.5, 59.5, "east"),
        *_run(155.5, 59.5, "north", 2),
    ]


def _red_record():
    origin = (152, -27)
    plan, ports, inputs = science._row_layout(RED, origin, 0, 1, {RED})
    next(a for a in actions(plan) if a.get("recipe") == RED)["entity"] = "assembling-machine-1"
    sources = {"copper-plate": [137.5, -90.5, "south"], "iron-gear-wheel": [153.5, 31.5, "west"]}
    routes = {
        "copper-plate": [
            *_run(137.5, -89.5, "south"), *_run(137.5, -88.5, "east", 14),
            *_run(151.5, -88.5, "south", 62),
        ],
        "iron-gear-wheel": [
            *_run(152.5, 31.5, "west", 3), *_run(149.5, 31.5, "north", 9),
            *_tunnel(149.5, 22.5, "north", 5), *_run(149.5, 16.5, "east"),
            *_run(150.5, 16.5, "north", 36), *_tunnel(150.5, -19.5, "north", 5),
            *_run(150.5, -25.5, "north"),
        ],
    }
    plan["phases"].extend({"name": f"feed_{item}", "actions": route} for item, route in routes.items())
    assert science.plan_sha256(plan) == "cf31f7458f54e79dc46880ee77d329e876b3fdbce4b0fbbe10301a3c1fa283d5"
    row = {"origin": list(origin), "sources": sources, "ports": ports, "tap_count": 0, "branches": {},
           "packets": [{"count": 1, "plan": plan, "ack": science.plan_sha256(plan)}]}
    return row, routes, inputs


def _tiles(placements):
    return {tile for a in placements for tile in entity_footprint_tiles(a)}


def _delivery(route, source, intake, *, blocked=(), reserved=()):
    first = tile_of(source)
    result = trace([science._ghost(BELT, source[:2], source[2]), *route], first,
                   blocked=set(blocked) - {first}, reserved=set(reserved) - {first}, reach=REACH)
    point, heading = intake
    assert (result.last_tile, result.last_direction) == (tile_of(point), heading)


def _occupant(action):
    return Occupant("live_entity", entity_footprint_tiles(action), name=action["entity"],
                    direction=action.get("direction"), underground_type=action.get("underground_type"))


@pytest.fixture(params=RECORDED_SOURCE_TIERS, ids=lambda seed: f"wave17-s{seed}")
def replay(request, tmp_path, monkeypatch):
    seed = request.param
    episode = "laya-C0-frontier_capture-s99605"
    bridge = SimpleNamespace(episode_id=episode, script_output=tmp_path)
    session = SimpleNamespace(client=None, bridge=bridge, script_output=tmp_path, episode_id=episode)
    tier = RECORDED_SOURCE_TIERS[seed]
    state = SimpleNamespace(recipe=IRON, origin=[95., 8.], variant="basic", vertical_mirror=False, furnace_count=24)
    iron = trunks._new_row(state, BELT, source_tier=tier)
    for name, rate in (("iron-gear-wheel", 6.), ("inserter", 1.)):
        iron["consumer_ports"][name] = {**next_shared_consumer_port(iron), "rate": rate}
    next_port = next_shared_consumer_port(iron)
    next_branch = shared_consumer_placements(iron, next_port)
    assert tuple(next_port["port"]) == (156.5, 21.5, "south")
    assert any(science._position(a) == COLLISION and a["direction"] == "east" for a in next_branch)
    copper_state = SimpleNamespace(recipe="copper-plate", origin=[82., -79.], variant="basic",
                                   vertical_mirror=True, furnace_count=6)
    copper = trunks._new_row(copper_state, BELT)
    copper["consumer_ports"][RED] = {**next_shared_consumer_port(copper), "rate": .1}
    red, red_routes, red_inputs = _red_record()
    assert red["sources"]["copper-plate"] == copper["consumer_ports"][RED]["port"]
    # The standing gear input supplies the red pack and blocks the straight
    # iron approach to the inserter together with the recorded roboport.
    gear_input = [
        *_run(150.5, 22.5, "south"), *_run(150.5, 23.5, "east", 21), *_run(171.5, 23.5, "south", 2),
    ]
    red_path = [
        *actions(red["packets"][0]["plan"]), *gear_input,
        *shared_consumer_placements(copper, copper["consumer_ports"][RED]),
        science._ghost(BELT, (153.5, 31.5), "west"),
    ]
    roboport = science._ghost("roboport", (152, 26))
    refinery = generate_managed_refinery_plan(IRON, 24, origin_x=95., origin_y=8., variant="basic")
    poles = [science._ghost("medium-electric-pole", (148.5, y)) for y in (29.5, 35.5)]
    growth_claim = {(x, y) for x in range(94, 148) for y in range(8, 33)}
    tail = trunks._adapter_tail(state)
    standing = [*red_path, roboport, *poles, *actions(refinery), *trunks._spine(state, iron),
                science._ghost(BELT, SOURCES["electronic-circuit"][:2], "south"),
                science._ghost(BELT, SOURCES["iron-gear-wheel"][:2], "south")]
    for port in iron["consumer_ports"].values():
        standing.extend(shared_consumer_placements(iron, port))
    placed = {science._position(a): a for a in standing}
    assert len(placed) == len(standing)
    built = []
    rows = {IRON: iron, "copper-plate": copper}
    filename = trunks._path(bridge, SURFACE, FORCE)
    filename.parent.mkdir(parents=True)

    def save():
        trunks._save(filename, episode, SURFACE, FORCE, rows)

    def occupancy(_client, _surface, low, high):
        return SimpleNamespace(occupancy=RouteOccupancy(tuple(
            o for o in map(_occupant, placed.values())
            if any(low[0] <= x < high[0] and low[1] <= y < high[1] for x, y in o.tiles)
        )))

    def signatures(_client, _surface, _force, points):
        result = {}
        for point in points:
            a = placed.get(point, {})
            result[point] = {"name": a.get("entity", "NONE"), "direction": DIR_NUMBERS.get(a.get("direction")),
                             "output_priority": a.get("output_priority")}
        return result

    def placeable(_client, placements):
        return _tiles(placements).isdisjoint(_tiles(placed.values()))

    def submit(_client, _bridge, _surface, plan, owner, _emit, **kwargs):
        validate_build_plan(plan)
        assert kwargs["require_funded"]
        assert placeable(None, actions(plan))
        built.append(owner)
        placed.update({science._position(a): a for a in actions(plan)})

    def flow(_client, _surface, _force, _item, edges):
        for source, destination in edges:
            a, b = placed[source], placed[destination]
            if a.get("underground_type") == "input":
                assert b.get("underground_type") == "output"
                result = trace([a, b], tile_of(source), blocked=set(), reserved=set(), reach=REACH)
                assert result.last_tile == tile_of(destination)
            else:
                outgoing = {tile for tile, _ in trunks.belt_discharges([_occupant(a)])}
                assert outgoing & entity_footprint_tiles(b), (a, b)
        return True

    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", occupancy)
    monkeypatch.setattr(live_base, "occupied_tiles", lambda c, s, low, high: _tiles(placed.values()))
    monkeypatch.setattr(live_base, "find_clear_areas",
                        lambda _c, _s, anchors, *_a, **_kw: dict.fromkeys(anchors, (151, 54)))
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda *_: 5)
    monkeypatch.setattr(live_base, "entity_signatures_at", signatures)
    monkeypatch.setattr(live_base, "construction_entity_states", lambda _c, _s, _f, keys: {
        key: "installed" if placed.get(key[1], {}).get("entity") == key[0] else "unplaced" for key in keys
    })
    monkeypatch.setattr(live_base, "logistic_request_total", lambda *_: 0)
    monkeypatch.setattr(science_feedstocks, "_placeable", placeable)
    monkeypatch.setattr(science_feedstocks, "_district_reserved_tiles", lambda *_: growth_claim)
    monkeypatch.setattr(science, "_district_reserved_tiles", lambda *_: growth_claim)
    monkeypatch.setattr(trunks, "_district", lambda *_: None)
    monkeypatch.setattr(trunks, "_discover_imported", lambda *_: state)
    monkeypatch.setattr(trunks, "output_belts", lambda *_: (tail, BELT))
    monkeypatch.setattr(trunks, "capacity_observations", lambda *_: {IRON: {"plate_per_second": 12.}})
    monkeypatch.setattr(trunks, "_submit", submit)
    monkeypatch.setattr(trunks, "_verify_flow", flow)
    save()
    return SimpleNamespace(session=session, iron=iron, save=save, path=filename, placed=placed, built=built,
                           red=red, red_path=red_path, red_routes=red_routes, red_inputs=red_inputs,
                           next_port=next_port, next_branch=next_branch, growth_claim=growth_claim)


def _check_red(replay):
    assert all(replay.placed[science._position(a)] == a for a in replay.red_path)
    for item, route in replay.red_routes.items():
        _delivery(route, replay.red["sources"][item], replay.red_inputs[item])


def _install_next(replay, *, build=True):
    return trunks.endpoint(None, replay.session.bridge, SURFACE, FORCE, IRON, BELT,
                           rate=1. if build else None)


def test_wave17_inserter_feed_keeps_the_next_iron_branch_installable(replay):
    record = {"version": 2, "episode_id": replay.session.episode_id, "rows": {RED: deepcopy(replay.red)}}
    packet = science._build_packet(replay.session, "inserter", None, SOURCES, {GREEN}, 1, record, consumer=GREEN)
    assert record["rows"]["inserter"]["origin"] == list(ORIGIN)
    _, _, inputs = science._row_layout("inserter", ORIGIN, 0, 1, {GREEN}, consumer=GREEN)
    reserve = _tiles(replay.next_branch) | {tile_of(science._after(replay.next_port["port"]))}
    old_collisions = _tiles(_old_iron_feed()) & reserve
    assert {tile_of(COLLISION), (156, 21), (156, 22)} <= old_collisions

    assert _tiles(actions(packet["plan"])).isdisjoint(_tiles(replay.red_path) | reserve)
    for phase in packet["plan"]["phases"][1:]:
        item = phase["name"].removeprefix("feed_")
        _delivery(phase["actions"], SOURCES[item], inputs[item], blocked=_tiles(replay.placed.values()),
                  reserved=reserve)
    replay.placed.update({science._position(a): a for a in actions(packet["plan"])})

    with pytest.raises(WorkStateSignal, match="awaits construction") as waiting:
        _install_next(replay)
    assert waiting.value.code == "science_source_construction"
    assert _install_next(replay) == _install_next(replay, build=False) == tuple(replay.next_port["port"])
    assert replay.built == ["foundation_branch_iron-plate_2"]
    assert all(replay.placed[science._position(a)] == a for a in replay.next_branch)
    _check_red(replay)


def test_wave17_installed_inserter_feed_recovers_with_a_funded_iron_bypass(replay):
    old_feed = _old_iron_feed()
    _, _, inputs = science._row_layout("inserter", ORIGIN, 0, 1, {GREEN}, consumer=GREEN)
    _delivery(old_feed, SOURCES[IRON], inputs[IRON], blocked=_tiles(replay.placed.values()))
    replay.placed.update({science._position(a): a for a in old_feed})
    replay.iron["consumer_ports"][BELT] = {**replay.next_port, "rate": 1.}
    replay.save()
    with pytest.raises(WorkStateSignal) as refused:
        trunks._install(None, replay.session.bridge, SURFACE, FORCE, "foundation_branch_iron-plate_2",
                        replay.next_branch, print, build=True)
    assert refused.value.code == "foundation_trunk_site_wait"
    assert refused.value.details["position"] == list(COLLISION)

    with pytest.raises(WorkStateSignal) as waiting:
        _install_next(replay)
    assert waiting.value.code == "science_source_construction"
    row = trunks.decode_trunk_record(replay.path.read_bytes(), replay.session.episode_id)["rows"][IRON]
    port = row["consumer_ports"][BELT]
    assert port["trunk_gap"] > 1 and port["rate"] == 1.
    assert all(row["consumer_ports"][item] == replay.iron["consumer_ports"][item] for item in ("inserter", "iron-gear-wheel"))
    bypass = shared_consumer_placements(row, port)
    assert _tiles(bypass).isdisjoint(_tiles(old_feed) | _tiles(replay.red_path))
    assert _install_next(replay) == _install_next(replay, build=False) == tuple(port["port"])
    assert replay.built == ["foundation_branch_iron-plate_2"]
    assert all(replay.placed[science._position(a)] == a for a in old_feed)
    _check_red(replay)


def test_wave17_roboport_blocks_the_straight_exit_but_preserves_a_turn(replay):
    plan, _, inputs = science._row_layout("inserter", ORIGIN, 0, 1, {GREEN}, consumer=GREEN)
    destination, heading = inputs[IRON]
    route_args = {"source": science._after(SOURCES[IRON]), "source_heading": "south",
                  "destination": destination, "heading": heading, "owner": "inserter",
                  "reserved_plan": plan, "allow_destination_turn": True,
                  "reserved_tiles": (replay.growth_claim
                                     | trunks.reserved_branch_tiles(replay.session.bridge, SURFACE, FORCE))}
    with pytest.raises(WorkStateSignal) as blocked:
        plan_new_belt_link(None, SURFACE, **route_args)
    assert blocked.value.code == "dedicated_belt_route_wait"
    route = plan_new_belt_link(None, SURFACE, allow_source_turn=True, **route_args)
    assert route[0]["direction"] in {"east", "west"}
    _delivery(route, SOURCES[IRON], inputs[IRON], blocked=_tiles(replay.placed.values()),
              reserved=route_args["reserved_tiles"])


@pytest.mark.lua
def test_foundation_flow_requires_the_published_underground_pair(monkeypatch):
    lua = pytest.importorskip("lupa").LuaRuntime()
    lua.execute("""
local function underground(role)
  return {type='underground-belt', belt_to_ground_type=role, belt_neighbours={inputs={}},
          to_be_deconstructed=function() return false end}
end
entrance,exit,foreign=underground('input'),underground('output'),underground('input')
entrance.underground_belt_neighbour=exit
game={surfaces={nauvis={find_entities_filtered=function(q)
  return {q.position[1]==155.5 and entrance or exit}
end}},forces={player={}}}
helpers={}
rcon={}
""")
    lua.globals().helpers.json_to_table = lambda raw: lua.table_from(json.loads(raw), recursive=True)
    replies = []
    lua.globals().rcon.print = replies.append

    def query(_client, chunk):
        lua.execute(chunk)
        return replies.pop()

    monkeypatch.setattr(live_base, "run_silent_command", query)
    edges = [((155.5, 20.5), (157.5, 20.5))]
    assert trunks._verify_flow(None, SURFACE, FORCE, IRON, edges)
    lua.execute("entrance.underground_belt_neighbour=nil; exit.belt_neighbours.inputs={entrance}")
    assert not trunks._verify_flow(None, SURFACE, FORCE, IRON, edges)
    lua.execute("entrance.underground_belt_neighbour=exit; exit.belt_neighbours.inputs={foreign}")
    assert not trunks._verify_flow(None, SURFACE, FORCE, IRON, edges)
