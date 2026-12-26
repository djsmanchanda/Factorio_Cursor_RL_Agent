# Path: tests/test_trunk_extension_discharge.py | Purpose: A new plate trunk extension must not discharge into a foreign belt line.
"""Native W2 s206151: iron-plate branch 3's terminal (28.5,-22.5) east fed a northbound
iron-stick belt at (29.5,-22.5) that predated it (12 rail iron-stick foreign_belt failures).
Geometry here is derived from the row, not copied from that world."""
import pytest

from orchestrator import foundation_plate_trunks as trunks
from orchestrator import science_feedstocks
from orchestrator.stage_transport import next_shared_consumer_port, shared_consumer_placements
from tests.test_foundation_plate_trunk_replay import FORCE, SURFACE, _ensure, world  # noqa: F401


ITEM = "iron-plate"


def _row(world):
    return trunks._load(trunks._path(world.bridge, SURFACE, FORCE), world.bridge.episode_id)[ITEM]


def _next_packet(world):
    row = _row(world)
    placements = shared_consumer_placements(row, next_shared_consumer_port(row))
    extension = trunks._position(placements[2])
    return placements, extension, (extension[0] + 1, extension[1])


def _foreign_line(world, tile):
    # A working northbound belt that predates the branch, crossing the trunk axis.
    world.placed[tile] = {"action_type": "place_ghost", "entity": "transport-belt",
                          "position": {"x": tile[0], "y": tile[1]}, "direction": "north"}


def test_unbuilt_extension_stops_short_of_a_foreign_line_and_serves_its_consumer(world):
    world.foundation(ITEM, (95., 8.), owned=True)
    _ensure(world, ITEM, "iron-gear-wheel", 1, shared=False)
    placements, extension, discharge = _next_packet(world)
    _foreign_line(world, discharge)

    outlet = _ensure(world, ITEM, "electronic-circuit", 1, shared=False)

    assert extension not in world.placed
    assert world.placed[discharge]["direction"] == "north"
    built = {trunks._position(a) for a in placements} - {extension}
    assert built <= world.placed.keys()
    assert all(extension not in map(trunks._position, plan["phases"][0]["actions"]) for _, plan in world.sent)
    # Readback serves the consumer from the shortened packet.
    assert science_feedstocks.science_feedstock_endpoint(
        world.client, world.bridge, SURFACE, FORCE, ITEM, source_key="electronic-circuit",
    ) == outlet

    # Once the crossing line is gone the extension is restored; nothing was rebuilt by hand.
    del world.placed[discharge]
    _ensure(world, ITEM, "electronic-circuit", 1, shared=False)
    assert world.placed[extension]["direction"] == "east"


def test_guard_preserves_built_extensions_and_owned_downstream_packets(world, monkeypatch):
    world.foundation(ITEM, (95., 8.), owned=True)
    _ensure(world, ITEM, "iron-gear-wheel", 1, shared=False)
    row = _row(world)
    placements, extension, discharge = _next_packet(world)
    check = lambda: trunks._extension_feeds_foreign_line(world.client, SURFACE, FORCE, row, placements)  # noqa: E731

    assert check() is False  # clear ground
    _foreign_line(world, discharge)
    assert check() is True
    # A built extension stays as found (existing infrastructure is not rewritten).
    world.placed[extension] = placements[2]
    assert check() is False
    del world.placed[extension]
    # Non-belt neighbours cannot receive plates.
    world.placed[discharge] = {**world.placed[discharge], "entity": "small-electric-pole"}
    assert check() is False
    # This row's own downstream bypass entrance is the intended receiver, not a foreign line.
    del world.placed[discharge]
    row["consumer_ports"]["electronic-circuit"] = {**next_shared_consumer_port(row), "rate": 1}
    current = shared_consumer_placements(row, row["consumer_ports"]["electronic-circuit"])
    bypass = next_shared_consumer_port(row, trunk_gap=2)
    entrance = shared_consumer_placements(row, bypass)[-2]
    tail = trunks._position(current[2])
    assert trunks._position(entrance) == (tail[0] + 1, tail[1])
    world.placed[trunks._position(entrance)] = entrance
    assert trunks._extension_feeds_foreign_line(world.client, SURFACE, FORCE, row, current) is True
    row["consumer_ports"]["iron-stick"] = {**bypass, "rate": 1}
    assert trunks._extension_feeds_foreign_line(world.client, SURFACE, FORCE, row, current) is False
