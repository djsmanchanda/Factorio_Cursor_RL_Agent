# Path: tests/test_trunk_empty_head_outlet_tunnel.py | Purpose: Fresh empty-head crossing whose outlet tunnels under a foreign parallel lane.
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from orchestrator import foundation_plate_trunks as trunks
from orchestrator.session_config import OperationSessionConfig, use_session_config
from orchestrator.stage_transport import shared_consumer_placements
from tests.test_trunk_empty_head_relay import HEAD, IRON_TRUNK, OWNER, _belt, _row, _world

pytestmark = pytest.mark.deterministic


def _westbound_lane(y=-21, end=50):
    """W6 s206152 shape, shifted to the fixture: a westbound lane one tile below every outlet,
    tunnelling west under the northbound line at x29 (native undergrounds 11822 -> 11823)."""
    lane = [_belt((27, y), "west"),
            _belt((28, y), "west", name="underground-belt", underground_type="output"),
            _belt((30, y), "west", name="underground-belt", underground_type="input")]
    return lane + [_belt((x, y), "west") for x in range(31, end + 1)]


def _bypass(row, *, outlet_interface):
    config = OperationSessionConfig(trunk_head_underground_bypass=True,
                                    trunk_outlet_source_interface=outlet_interface)
    with use_session_config(config):
        return trunks._bypass_unbuilt_branch(object(), SimpleNamespace(), "nauvis", "player", row,
                                             "copper-cable", HEAD, OWNER)


def _layout(row, port):
    trunk = {**row, "consumer_ports": {**row["consumer_ports"], "copper-cable": port}}
    return [(a["entity"], a["position"]["x"], a["position"]["y"], a["direction"], a.get("underground_type"))
            for a in shared_consumer_placements(trunk, port)[3:]]


def test_parallel_lane_below_every_outlet_gets_a_combined_head_and_outlet_tunnel(monkeypatch):
    """W6 C0-direct-s206152 branch 3: 0 candidates before; one head crossing plus one outlet tunnel after."""
    row = _row()
    _world(monkeypatch, lines=(29,), extra=_westbound_lane())
    # Without the outlet source interface a consumer could not start at a tunnel exit: no change.
    assert _bypass(row, outlet_interface=False) is None
    port = _bypass(row, outlet_interface=True)
    assert (port["trunk_gap"], port["fresh_head"], port["head_underground"], port["outlet_tunnel"]) == (2, True, True, 2)
    assert port["port"] == [32.5, -21.5, "south"] and port["rate"] == 0.125
    assert _layout(row, port) == [
        ("underground-belt", 32.5, -21.5, "south", "input"),
        ("underground-belt", 28.5, -22.5, "east", "input"), ("underground-belt", 30.5, -22.5, "east", "output"),
        ("underground-belt", 32.5, -19.5, "south", "output")]
    # The saved record round-trips through row verification and outlet_route_source's exit arithmetic.
    row["consumer_ports"]["copper-cable"] = port
    trunks._verify_row(IRON_TRUNK, json.loads(json.dumps(row)))


def test_outlet_tunnel_lengthens_before_the_crossing_moves_when_its_exit_approach_is_taken(monkeypatch):
    row = _row()
    _world(monkeypatch, lines=(29,), extra=[*_westbound_lane(), _belt((32, -19), "east")])
    port = _bypass(row, outlet_interface=True)
    # Distance 2 discharges onto (32,-19) and distance 3 would exit on it; the crossing stays at gap 2.
    assert (port["trunk_gap"], port["outlet_tunnel"]) == (2, 4)
    assert _layout(row, port)[-1] == ("underground-belt", 32.5, -17.5, "south", "output")
