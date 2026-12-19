# Path: tests/test_trunk_standing_head_relay.py | Purpose: Last-choice two-tunnel relay from the tile past a standing trunk head.
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from orchestrator import foundation_plate_trunks as trunks
from orchestrator import live_base, science_feedstocks
from orchestrator.stage_transport import next_shared_consumer_port, shared_consumer_placements
from planners.transport_occupancy import Occupant, RouteOccupancy
from tests.test_trunk_empty_head_relay import IRON_TRUNK, _row

pytestmark = pytest.mark.deterministic

HEAD = (28.5, -22.5)


def _belt(tile, direction, name="transport-belt", **kw):
    return Occupant("live_entity", frozenset({tile}), name=name, direction=direction, **kw)


def _standing_row():
    row = _row()
    del row["consumer_ports"]["copper-cable"]
    return row


def _world(monkeypatch, lines=(30, 34, 35), extra=(), placeable=True, conflicts=False):
    """Standing head at x28 east; foreign northbound lines cross the trunk lane at ``lines``."""
    occupants = [_belt((x, -23), "east") for x in range(22, 29)]
    occupants += [_belt((x, y), "north") for x in lines for y in range(-25, -19)]
    occupants += list(extra)
    occ = RouteOccupancy(tuple(occupants))
    if conflicts:
        occ = SimpleNamespace(occupants=occ.occupants, underground_pairing_conflicts=lambda *_a, **_k: ("x",))
    bounds = []

    def snapshot(_c, _s, lo, hi):
        bounds.append((lo, hi))
        return SimpleNamespace(occupancy=occ)

    occupied = {t for o in occupants for t in o.tiles}
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", snapshot)
    monkeypatch.setattr(science_feedstocks, "_placeable", lambda _c, acts: placeable and not any(
        t in occupied for a in acts for t in trunks.entity_footprint_tiles(a)))
    return bounds


def _relay(row, reserved=frozenset()):
    return trunks._bypass_standing_relay(object(), "nauvis", "player", row, HEAD, 5, set(reserved))


def test_relay_enters_one_tile_past_the_standing_head(monkeypatch):
    """W12 s206151: last iron branch blocked past the standing head; gap 8 relay 3 clears all three lines."""
    row = _standing_row()
    bounds = _world(monkeypatch)
    port = _relay(row)
    assert port == next_shared_consumer_port(row, trunk_gap=8, head_relay=3)
    assert "head_underground" not in port and "fresh_head" not in port
    packet = shared_consumer_placements(row, port)
    assert [(a["entity"], a["position"]["x"], a.get("underground_type")) for a in packet[4:]] == [
        ("underground-belt", 29.5, "input"), ("underground-belt", 31.5, "output"),
        ("transport-belt", 32.5, None), ("underground-belt", 33.5, "input"), ("underground-belt", 36.5, "output")]
    # The standing head is not part of the packet and both spans fit a yellow tunnel.
    assert all(trunks._position(a) != HEAD for a in packet)
    assert port["head_relay"] - 1 == 2 and port["trunk_gap"] - port["head_relay"] - 2 == 3
    # The survey spans every candidate apron plus two reaches.
    (lo, hi), = bounds
    widest = trunks._branch_apron(row, next_shared_consumer_port(row, trunk_gap=13, head_relay=8))
    assert lo[0] <= 28 - 10 and hi[0] > max(t[0] for t in widest) + 10


@pytest.mark.parametrize("case", ["entrance_side_load", "entrance_reserved", "pairing", "unplaceable", "too_wide"])
def test_relay_refuses_unsafe_sites(monkeypatch, case):
    row = _standing_row()
    _world(monkeypatch,
           lines=range(30, 41) if case == "too_wide" else (30, 34, 35),
           extra=[_belt((29, -24), "south")] if case == "entrance_side_load" else (),
           placeable=case != "unplaceable", conflicts=case == "pairing")
    assert _relay(row, {(29, -23)} if case == "entrance_reserved" else ()) is None


def test_standing_relay_record_round_trips_and_rejects_malformed_flags(monkeypatch):
    row = _standing_row()
    _world(monkeypatch)
    row["consumer_ports"]["copper-cable"] = {**_relay(row), "rate": 0.125}
    loaded = json.loads(json.dumps(row))
    trunks._verify_row(IRON_TRUNK, loaded)
    assert loaded == row
    port = row["consumer_ports"]["copper-cable"]
    for bad in ({"head_relay": 2}, {"head_relay": True}, {"trunk_gap": 11},  # second span 6 > true reach 5
                {"trunk_gap": 9, "head_relay": 7}, {"head_underground": True},
                {"fresh_head": True}, {"surface_gap": True}, {"head_relay": 0}):
        broken = json.loads(json.dumps(row))
        broken["consumer_ports"]["copper-cable"] = {**port, **bad}
        with pytest.raises(ValueError):
            trunks._verify_row(IRON_TRUNK, broken)


@pytest.mark.parametrize("lines", [(), (30,), (34, 35)])
def test_two_tunnels_need_two_separate_crossings(monkeypatch, lines):
    _world(monkeypatch, lines=lines)
    assert _relay(_standing_row()) is None


@pytest.mark.parametrize("case", ["standing", "missing", "disabled"])
def test_standing_relay_is_the_last_choice_after_a_refused_surface_approach(monkeypatch, case):
    from tests import test_trunk_surface_approach as w3

    row = w3._row()
    crossings = [w3._belt((197, 20), "north"), w3._belt((201, 20), "north")]
    sigs = {w3.HEAD: {"name": "NONE"}} if case == "missing" else None
    w3._setup_world(monkeypatch, extra=crossings, sigs=sigs)
    port = w3._bypass(row, enabled=case != "disabled")
    if case != "standing":
        assert port is None
        return
    assert port["head_relay"] and not {"surface_gap", "head_underground", "fresh_head"} & set(port)
    short = {**row, "consumer_ports": {k: v for k, v in row["consumer_ports"].items() if k != "electronic-circuit"}}
    packet = shared_consumer_placements(short, port)
    occupied = {t for o in [*w3._w3_obstacles(), *crossings] for t in o.tiles}
    assert not {t for a in packet for t in trunks.entity_footprint_tiles(a)} & occupied
    trunks._verify_row(w3.IRON_TRUNK, {**short, "consumer_ports": {**short["consumer_ports"], "x": port}})
