# Path: tests/test_trunk_compact_relay.py | Purpose: Back-to-back standing-head relay, tried only after every ordinary relay.
from __future__ import annotations

import json

import pytest

from orchestrator import foundation_plate_trunks as trunks
from orchestrator.stage_transport import next_shared_consumer_port, shared_consumer_placements
from tests.test_trunk_empty_head_relay import IRON_TRUNK
from tests.test_trunk_standing_head_relay import HEAD, _belt, _relay, _standing_row, _world

pytestmark = pytest.mark.deterministic

# Standing head at x28; crossings at x31 and x34 leave only x32-x33 free, too few for exit, belt and entrance.
LINES = (31, 34)


def test_compact_relay_fits_two_free_tiles_between_crossings(monkeypatch):
    row = _standing_row()
    _world(monkeypatch, lines=LINES)
    port = _relay(row)
    assert port == next_shared_consumer_port(row, trunk_gap=7, head_relay=3, compact_relay=True)
    assert port["compact_relay"] is True and port["head_relay"] == 3
    assert not {"head_underground", "fresh_head", "surface_gap", "outlet_tunnel"} & set(port)
    packet = shared_consumer_placements(row, port)
    # Entrance H+1, exit H+relay+1, second entrance H+relay+2, exit H+gap; no surface belt between.
    assert [(a["entity"], a["position"]["x"], a.get("underground_type")) for a in packet[4:]] == [
        ("underground-belt", 29.5, "input"), ("underground-belt", 32.5, "output"),
        ("underground-belt", 33.5, "input"), ("underground-belt", 35.5, "output")]
    assert all(trunks._position(a) != HEAD for a in packet)


def test_ordinary_relay_keeps_precedence(monkeypatch):
    """A site the ordinary relay can cross never gets the compact shape."""
    row = _standing_row()
    _world(monkeypatch)
    port = _relay(row)
    assert port == next_shared_consumer_port(row, trunk_gap=8, head_relay=3)
    assert "compact_relay" not in port


@pytest.mark.parametrize("case", ["one_crossing", "entrance_reserved", "entrance_side_load",
                                  "pairing", "unplaceable"])
def test_compact_relay_keeps_every_refusal(monkeypatch, case):
    _world(monkeypatch, lines=(31,) if case == "one_crossing" else LINES,
           extra=[_belt((29, -24), "south")] if case == "entrance_side_load" else (),
           placeable=case != "unplaceable", conflicts=case == "pairing")
    assert _relay(_standing_row(), {(29, -23)} if case == "entrance_reserved" else ()) is None


def test_compact_relay_record_round_trips_and_rejects_malformed_flags(monkeypatch):
    row = _standing_row()
    _world(monkeypatch, lines=LINES)
    row["consumer_ports"]["copper-cable"] = {**_relay(row), "rate": 0.125}
    loaded = json.loads(json.dumps(row))
    trunks._verify_row(IRON_TRUNK, loaded)
    assert loaded == row
    port = row["consumer_ports"]["copper-cable"]
    for bad in ({"compact_relay": 1}, {"compact_relay": "true"}, {"compact_relay": False}, {"head_relay": 0},
                {"trunk_gap": 11}, {"head_underground": True}, {"fresh_head": True},
                {"surface_gap": True}, {"outlet_tunnel": None}, {"outlet_tunnel": 2}):
        broken = json.loads(json.dumps(row))
        broken["consumer_ports"]["copper-cable"] = {**port, **bad}
        with pytest.raises(ValueError):
            trunks._verify_row(IRON_TRUNK, broken)
    # A consistently rebuilt port whose first span exceeds true reach is still refused.
    wide = _standing_row()
    wide["consumer_ports"]["copper-cable"] = {**next_shared_consumer_port(
        wide, trunk_gap=10, head_relay=6, compact_relay=True), "rate": 0.125}
    with pytest.raises(ValueError):
        trunks._verify_row(IRON_TRUNK, wide)
    # An older relay record without the flag still loads unchanged.
    older = _standing_row()
    older["consumer_ports"]["copper-cable"] = {**next_shared_consumer_port(older, trunk_gap=8, head_relay=3),
                                               "rate": 0.125}
    trunks._verify_row(IRON_TRUNK, json.loads(json.dumps(older)))
