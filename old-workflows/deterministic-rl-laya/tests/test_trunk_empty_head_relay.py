# Path: tests/test_trunk_empty_head_relay.py | Purpose: Fresh head_underground bypass from a deliberately empty trunk tip, including the two-span relay.
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from orchestrator import foundation_plate_trunks as trunks
from orchestrator import live_base, science_feedstocks
from orchestrator.session_config import OperationSessionConfig, use_session_config
from orchestrator.stage_transport import next_shared_consumer_port, shared_consumer_placements
from orchestrator.work_state import WorkStateSignal
from planners.transport_occupancy import Occupant, RouteOccupancy
from tests.test_foundation_plate_trunk_replay import FORCE, SURFACE, _ensure, world  # noqa: F401
from tests.test_trunk_extension_discharge import _foreign_line, _next_packet

pytestmark = pytest.mark.deterministic

NATIVE = {"north": 0, "east": 4, "south": 8, "west": 12}
IRON_TRUNK = SimpleNamespace(recipe="iron-plate", origin=[-61.0, -10.0], variant="basic", vertical_mirror=True,
                             furnace_count=6)
HEAD, TIP = (27.5, -22.5), (28.5, -22.5)
OWNER = "foundation_branch_iron-plate_4"


def _belt(tile, direction, name="transport-belt", **kw):
    return Occupant("live_entity", frozenset({tile}), name=name, direction=direction, **kw)


def _row():
    """W2 s206151 iron trunk: four packets; the fifth (copper-cable here) could not place its splitter."""
    row = trunks._new_row(IRON_TRUNK, "transport-belt", corridor=36)
    for consumer, rate in (("iron-gear-wheel", 0.55), ("iron-stick", 0.5), ("transport-belt", 0.125),
                           ("pipe", 0.1), ("copper-cable", 0.125)):
        row["consumer_ports"][consumer] = {**next_shared_consumer_port(row), "rate": rate}
    assert row["consumer_ports"]["pipe"]["trunk_continuation"] == [28.5, -22.5, "east"]
    return row


def _world(monkeypatch, lines=(29, 33), extra=(), sigs=None, reserved=frozenset()):
    """Trunk tail east to the continuation at x27, tip x28 empty, foreign northbound lines at ``lines``."""
    occupants = [_belt((x, -23), "east") for x in range(22, 28)]
    occupants += [_belt((27, -22), "south"), _belt((27, -20), "east"), _belt((28, -20), "east")]
    occupants += [_belt((x, y), "north") for x in lines for y in range(-25, -19)]
    occupants += list(extra)
    occ = RouteOccupancy(tuple(occupants))
    native = {HEAD: {"name": "transport-belt", "direction": NATIVE["east"]}}
    native.update({(x + 0.5, -22.5): {"name": "transport-belt", "direction": NATIVE["north"]} for x in lines})
    native.update(sigs or {})
    monkeypatch.setattr(live_base, "entity_signatures_at", lambda _c, _s, _f, positions: {
        p: native.get(tuple(p), {"name": "NONE"}) for p in positions})
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda _c, _b: 5)
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", lambda *_a, **_kw: SimpleNamespace(occupancy=occ))
    monkeypatch.setattr(science_feedstocks, "_district_reserved_tiles", lambda _b: set(reserved))
    monkeypatch.setattr(science_feedstocks, "owned_feedstock_power_tiles", lambda *_a, **_kw: set())
    occupied = {t for o in occupants for t in o.tiles}
    placed = []

    def placeable(_c, acts):
        placed.append(acts)
        return not any(t in occupied for a in acts for t in trunks.entity_footprint_tiles(a))

    monkeypatch.setattr(science_feedstocks, "_placeable", placeable)
    return placed


def _bypass(row, enabled=True):
    with use_session_config(OperationSessionConfig(trunk_head_underground_bypass=enabled)):
        return trunks._bypass_unbuilt_branch(object(), SimpleNamespace(), "nauvis", "player", row,
                                             "copper-cable", HEAD, OWNER)


def _layout(row, port):
    return [(a["entity"], a["position"]["x"], a["position"]["y"], a.get("underground_type"))
            for a in shared_consumer_placements(row, port)[4:]]


def test_two_crossing_lines_get_two_short_tunnels_from_the_empty_tip(monkeypatch):
    """W2 s206151: 44 site waits for the fifth iron branch behind northbound lines at x29.5 and x33.5."""
    row = _row()
    _world(monkeypatch)
    assert _bypass(row, enabled=False) is None
    port = _bypass(row)
    assert port == {**next_shared_consumer_port({**row, "consumer_ports": {
        k: v for k, v in row["consumer_ports"].items() if k != "copper-cable"}}, trunk_gap=6, head_underground=True,
        fresh_head=True, head_relay=3), "rate": 0.125}
    # The copied-save check: tunnels x28.5->30.5 and x32.5->34.5, one surface belt at x31.5, splitter at x35.5.
    assert port["splitter_position"] == [35.5, -22.0] and port["port"] == [36.5, -21.5, "south"]
    assert port["trunk_continuation"] == [37.5, -22.5, "east"]
    trunk = {**row, "consumer_ports": {**row["consumer_ports"], "copper-cable": port}}
    assert _layout(trunk, port) == [
        ("underground-belt", 28.5, -22.5, "input"), ("underground-belt", 30.5, -22.5, "output"),
        ("transport-belt", 31.5, -22.5, None),
        ("underground-belt", 32.5, -22.5, "input"), ("underground-belt", 34.5, -22.5, "output")]


def test_one_crossing_line_gets_a_single_fresh_tunnel(monkeypatch):
    row = _row()
    _world(monkeypatch, lines=(29,))
    port = _bypass(row)
    assert port["trunk_gap"] == 2 and port["fresh_head"] is True and "head_relay" not in port
    trunk = {**row, "consumer_ports": {**row["consumer_ports"], "copper-cable": port}}
    assert _layout(trunk, port) == [("underground-belt", 28.5, -22.5, "input"),
                                    ("underground-belt", 30.5, -22.5, "output")]


@pytest.mark.parametrize("case", ["foreign_feed_into_tip", "reserved_tip", "tip_occupied", "standing_head_missing"])
def test_empty_tip_counterexamples_do_not_route(monkeypatch, case):
    row = _row()
    if case == "foreign_feed_into_tip":
        # A southbound foreign belt above the tip would side-load the fresh entrance.
        _world(monkeypatch, extra=[_belt((28, -24), "south")])
        assert _bypass(row) is None
    elif case == "reserved_tip":
        _world(monkeypatch, reserved={(28, -23)})
        assert _bypass(row) is None
    elif case == "tip_occupied":
        # Not the deliberately empty tip: the old single-tunnel path keeps its standing-head contract.
        _world(monkeypatch, sigs={TIP: {"name": "transport-belt", "direction": NATIVE["east"]}})
        assert trunks._deliberately_empty_tip(object(), "nauvis", "player", {
            **row, "consumer_ports": {k: v for k, v in row["consumer_ports"].items() if k != "copper-cable"}},
            HEAD) is None
    else:
        _world(monkeypatch, sigs={HEAD: {"name": "NONE"}})
        assert trunks._deliberately_empty_tip(object(), "nauvis", "player", {
            **row, "consumer_ports": {k: v for k, v in row["consumer_ports"].items() if k != "copper-cable"}},
            HEAD) is None


def test_third_crossing_line_exhausts_the_bounded_search(monkeypatch):
    row = _row()
    placed = _world(monkeypatch, lines=(29, 31, 33, 35, 37, 39, 41))
    assert _bypass(row) is None
    assert placed == []  # every candidate failed on occupancy before any native placement query


def test_fresh_entrance_never_retires_a_belt(monkeypatch):
    row = _row()
    _world(monkeypatch)
    port = _bypass(row)
    trunk = {**row, "consumer_ports": {**row["consumer_ports"], "copper-cable": port}}
    # A same-type eastbound belt appearing on the tip later is not the old head: leave it, site-wait instead.
    monkeypatch.setattr(live_base, "entity_signatures_at", lambda _c, _s, _f, positions: {
        p: {"name": "transport-belt", "direction": NATIVE["east"]} for p in positions})
    submitted = []
    monkeypatch.setattr(trunks, "_submit", lambda *_a, **_kw: submitted.append(_a))
    trunks._retire_head_belt_if_present(object(), SimpleNamespace(), "nauvis", "player", trunk, port,
                                        shared_consumer_placements(trunk, port), OWNER, lambda _m: None)
    assert submitted == []
    # The legacy standing-head port still retires its owned head.
    legacy = {k: v for k, v in port.items() if k not in ("fresh_head", "head_relay")}
    with pytest.raises(WorkStateSignal):
        trunks._retire_head_belt_if_present(object(), SimpleNamespace(), "nauvis", "player", trunk, legacy,
                                            shared_consumer_placements(trunk, legacy), OWNER, lambda _m: None)
    assert len(submitted) == 1


def test_relay_record_round_trips_and_rejects_malformed_entries(monkeypatch):
    row = _row()
    _world(monkeypatch)
    port = _bypass(row)
    row["consumer_ports"]["copper-cable"] = port
    trunks._verify_row(IRON_TRUNK, row)
    loaded = json.loads(json.dumps(row))
    trunks._verify_row(IRON_TRUNK, loaded)
    assert loaded == row
    assert shared_consumer_placements(loaded, loaded["consumer_ports"]["copper-cable"]) == \
        shared_consumer_placements(row, port)
    # Legacy rows without the new keys stay valid.
    trunks._verify_row(IRON_TRUNK, _row())
    for bad in ({"head_relay": True}, {"head_relay": 2}, {"head_relay": 4}, {"fresh_head": 1},
                {"head_relay": 3, "fresh_head": False}, {"trunk_gap": 13, "head_relay": 3}):
        entry = {**port, **bad}
        if entry.get("fresh_head") is False:
            entry.pop("fresh_head")
        broken = json.loads(json.dumps(row))
        broken["consumer_ports"]["copper-cable"] = entry
        with pytest.raises(ValueError):
            trunks._verify_row(IRON_TRUNK, broken)


def test_endpoint_builds_the_relay_behind_a_shortened_packet_and_reuses_it(world, monkeypatch):  # noqa: F811
    """Endpoint walk: shortened packet, site wait, fresh two-span bypass, readback, idempotent retry."""
    world.foundation("iron-plate", (95., 8.), owned=True)
    _ensure(world, "iron-plate", "iron-gear-wheel", 0.25, shared=False)
    _placements, tip, discharge = _next_packet(world)
    lines = [(tip[0] + dx, tip[1] + dy) for dx in (1, 5) for dy in range(-2, 3)]
    for tile in lines:
        _foreign_line(world, tile)
    foreign = {p: world.placed[p] for p in lines}
    _ensure(world, "iron-plate", "electronic-circuit", 0.25, shared=False)
    assert tip not in world.placed

    def occupancy(*_a, **_kw):
        return SimpleNamespace(occupancy=RouteOccupancy(tuple(
            Occupant("live_entity", frozenset(trunks.entity_footprint_tiles(a)), name=a["entity"],
                     direction=a.get("direction"), underground_type=a.get("underground_type"))
            for a in world.placed.values())))

    blocked = {t for a in foreign.values() for t in trunks.entity_footprint_tiles(a)}
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", occupancy)
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda _c, _b: 5)
    monkeypatch.setattr(science_feedstocks, "_district_reserved_tiles", lambda _b: set())
    monkeypatch.setattr(science_feedstocks, "owned_feedstock_power_tiles", lambda *_a, **_kw: set())
    monkeypatch.setattr(science_feedstocks, "_placeable", lambda _c, acts: not any(
        t in blocked for a in acts for t in trunks.entity_footprint_tiles(a)))
    with use_session_config(OperationSessionConfig(trunk_head_underground_bypass=True)):
        outlet = _ensure(world, "iron-plate", "iron-stick", 0.25, shared=False)
        sent = len(world.sent)
        assert _ensure(world, "iron-plate", "iron-stick", 0.25, shared=False) == outlet
    assert len(world.sent) == sent
    row = trunks._load(trunks._path(world.bridge, SURFACE, FORCE), world.bridge.episode_id)["iron-plate"]
    port = row["consumer_ports"]["iron-stick"]
    assert (port["trunk_gap"], port["head_relay"], port["fresh_head"]) == (6, 3, True)
    assert world.placed[tip]["entity"] == "underground-belt" and world.placed[tip]["underground_type"] == "input"
    assert world.placed[(tip[0] + 3, tip[1])]["entity"] == "transport-belt"
    assert all(world.placed[p] == a for p, a in foreign.items())
    assert not any(a["action_type"] == "remove_entity" for _, plan in world.sent
                   for phase in plan["phases"] for a in phase["actions"])


@pytest.mark.parametrize("gap,relay", [(6, 0), (10, 7), (10, 3)])
def test_fresh_head_rejects_an_overlong_span_even_with_consistent_coordinates(gap, relay):
    row = _row()
    ports = row["consumer_ports"]
    del ports["copper-cable"]
    port = next_shared_consumer_port(row, trunk_gap=gap, head_underground=True, fresh_head=True, head_relay=relay)
    ports["copper-cable"] = {**port, "rate": 0.125}
    with pytest.raises(ValueError, match="Invalid foundation consumer allocation"):
        trunks._verify_row(IRON_TRUNK, row)


def test_pairing_survey_includes_possible_peers_of_nearby_undergrounds(monkeypatch):
    _world(monkeypatch)
    snapshot = live_base.transport_occupancy_snapshot
    windows = []

    def survey(client, surface, low, high):
        windows.append((low, high))
        return snapshot(client, surface, low, high)

    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", survey)
    row = _row()
    port = _bypass(row)
    (low, high), = windows
    for action in shared_consumer_placements(row, port):
        if action.get("underground_type"):
            x = action["position"]["x"]
            assert low[0] <= x - 2 * 5 and high[0] >= x + 2 * 5
