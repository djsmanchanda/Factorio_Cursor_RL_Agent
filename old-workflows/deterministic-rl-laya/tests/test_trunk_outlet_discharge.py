# Path: tests/test_trunk_outlet_discharge.py | Purpose: Fresh unsubmitted plate trunk branch outlets must not discharge into existing foreign belts or ghosts.
"""W9 control s206151: an eastbound electronic-circuit belt at (39.5,-20.5) was later side-loaded
by fresh south iron-plate outlets at (39.5,-21.5) and (42.5,-21.5). Geometry here is derived from
each row, not hardcoded to that world."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from orchestrator import foundation_plate_trunks as trunks
from orchestrator import live_base, science_feedstocks
from orchestrator.construction_coverage import StuckError
from orchestrator.session_config import OperationSessionConfig, use_session_config
from orchestrator.stage_transport import next_shared_consumer_port, shared_consumer_placements
from planners.plan_validation import entity_footprint_tiles
from planners.transport_occupancy import Occupant, RouteOccupancy
from tests.test_foundation_plate_trunk_replay import FORCE, SURFACE, _ensure, world  # noqa: F401

pytestmark = pytest.mark.deterministic

ITEM = "iron-plate"


def _row(world, item=ITEM):
    return trunks._load(trunks._path(world.bridge, SURFACE, FORCE), world.bridge.episode_id)[item]


def _next_outlet_and_discharge(world, item=ITEM):
    row = _row(world, item)
    port = next_shared_consumer_port(row)
    placements = shared_consumer_placements(row, port)
    outlet = trunks._position(placements[3])
    dx, dy = trunks.DIRECTION_VECTORS[placements[3]["direction"]]
    return port, placements, outlet, (outlet[0] + dx, outlet[1] + dy)


def _place_foreign(world, pos, *, entity="transport-belt", direction="east", **extra):
    action = {
        "action_type": "place_ghost",
        "entity": entity,
        "position": {"x": pos[0], "y": pos[1]},
        "direction": direction,
        **extra,
    }
    world.placed[pos] = action
    return action


def _wire_occupancy(world, monkeypatch, *, extra_occupants=(), reserved=frozenset(), reach=5):
    """Connect live_base occupancy and placeability mocks to ``world.placed``."""
    def snapshot(*_a, **_kw):
        occupants = [
            Occupant(
                "live_entity",
                frozenset(entity_footprint_tiles(a)),
                name=a["entity"],
                direction=a.get("direction"),
                underground_type=a.get("underground_type"),
            )
            for a in world.placed.values()
        ]
        occupants.extend(extra_occupants)
        return SimpleNamespace(occupancy=RouteOccupancy(tuple(occupants)))

    def placeable(_client, acts):
        occupied = {t for a in world.placed.values() for t in entity_footprint_tiles(a)}
        occupied.update(t for o in extra_occupants for t in o.tiles)
        return not any(t in occupied for a in acts for t in entity_footprint_tiles(a))

    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", snapshot)
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda _c, _b: reach)
    monkeypatch.setattr(science_feedstocks, "_district_reserved_tiles", lambda _b: set(reserved))
    monkeypatch.setattr(science_feedstocks, "owned_feedstock_power_tiles", lambda *_a, **_kw: set())
    monkeypatch.setattr(science_feedstocks, "_placeable", placeable)


def test_crossfeed_fresh_outlet_bypasses_existing_foreign_eastbound_belt(world, monkeypatch):
    """A fresh unsubmitted branch avoids side-loading an eastbound foreign belt via existing _bypass_unbuilt_branch."""
    world.foundation(ITEM, (95.0, 8.0), owned=True)
    _ensure(world, ITEM, "iron-gear-wheel", 0.5, shared=False)
    _port, _placements, blocked_outlet, discharge = _next_outlet_and_discharge(world)
    # Foreign eastbound EC belt fed from the west right below the fresh south outlet.
    foreign = {
        (discharge[0] - 1, discharge[1]): _place_foreign(world, (discharge[0] - 1, discharge[1]), direction="east"),
        discharge: _place_foreign(world, discharge, direction="east"),
    }
    _wire_occupancy(world, monkeypatch)

    outlet = _ensure(world, ITEM, "engine-unit", 0.5, shared=False)

    assert outlet[:2] != blocked_outlet
    assert blocked_outlet not in world.placed
    assert all(world.placed[p] == a for p, a in foreign.items())
    assert not any(
        a["action_type"] == "remove_entity"
        for _, plan in world.sent for phase in plan["phases"] for a in phase["actions"]
    )
    row = _row(world)
    assert row["consumer_ports"]["engine-unit"]["trunk_gap"] >= 2
    state = SimpleNamespace(recipe=ITEM, origin=row["origin"], variant=row["variant"],
                            vertical_mirror=row["vertical_mirror"], furnace_count=row["source_tier"])
    trunks._verify_row(state, json.loads(json.dumps(row)))
    assert science_feedstocks.science_feedstock_endpoint(
        world.client, world.bridge, SURFACE, FORCE, ITEM, source_key="engine-unit",
    ) == outlet


def test_crossfeed_long_parallel_belt_uses_safe_outlet_tunnel_when_interface_enabled(world, monkeypatch):
    """When a long eastbound foreign belt blocks every downstream surface outlet, reuse safe outlet_tunnel."""
    world.foundation(ITEM, (95.0, 8.0), owned=True)
    _ensure(world, ITEM, "iron-gear-wheel", 0.5, shared=False)
    _port, _placements, canonical_outlet, discharge = _next_outlet_and_discharge(world)
    # Continuous eastbound foreign belt under every candidate surface outlet (W9 parallel EC belt shape).
    foreign = {
        (discharge[0] + dx, discharge[1]): _place_foreign(world, (discharge[0] + dx, discharge[1]), direction="east")
        for dx in range(-2, 22)
    }
    _wire_occupancy(world, monkeypatch)

    with use_session_config(OperationSessionConfig(
        trunk_head_underground_bypass=True,
        trunk_outlet_source_interface=True,
    )):
        outlet = _ensure(world, ITEM, "engine-unit", 0.5, shared=False)
        sent_after_build = len(world.sent)
        assert _ensure(world, ITEM, "engine-unit", 0.5, shared=False) == outlet
        exit_source = trunks.outlet_route_source(world.client, world.bridge, SURFACE, FORCE, ITEM, outlet)

    assert len(world.sent) == sent_after_build
    assert outlet[:2] == canonical_outlet
    assert world.placed[canonical_outlet]["entity"] == "underground-belt"
    assert world.placed[canonical_outlet]["underground_type"] == "input"
    assert tuple(exit_source[:2]) == (canonical_outlet[0], canonical_outlet[1] + 2)
    assert world.placed[tuple(exit_source[:2])]["entity"] == "underground-belt"
    assert world.placed[tuple(exit_source[:2])]["underground_type"] == "output"
    assert all(world.placed[p] == a for p, a in foreign.items())
    row = _row(world)
    assert row["consumer_ports"]["engine-unit"]["outlet_tunnel"] == 2
    state = SimpleNamespace(recipe=ITEM, origin=row["origin"], variant=row["variant"],
                            vertical_mirror=row["vertical_mirror"], furnace_count=row["source_tier"])
    trunks._verify_row(state, json.loads(json.dumps(row)))


def test_no_safe_bypass_defers_without_submission_and_recovers_once_clear(world, monkeypatch):
    """When no legal bypass or tunnel exists, defer with site wait without submitting any branch ghosts."""
    world.foundation(ITEM, (95.0, 8.0), owned=True)
    _ensure(world, ITEM, "iron-gear-wheel", 0.5, shared=False)
    _port, placements, blocked_outlet, discharge = _next_outlet_and_discharge(world)
    # Long eastbound foreign belt blocks all downstream surface outlets; outlet tunnel interface is disabled.
    foreign = {
        (discharge[0] + dx, discharge[1]): _place_foreign(world, (discharge[0] + dx, discharge[1]), direction="east")
        for dx in range(-2, 22)
    }
    _wire_occupancy(world, monkeypatch)
    sent_before = len(world.sent)

    for _ in range(2):
        with pytest.raises(StuckError) as error:
            _ensure(world, ITEM, "steel-plate", 0.5, shared=False)
        assert error.value.code == "foundation_trunk_site_wait"
        assert error.value.state == "planned"
        assert len(world.sent) == sent_before
        assert all(trunks._position(a) not in world.placed for a in placements)

    # Even with outlet_source_interface enabled, a blocked tunnel exit corridor also defers without submission.
    south_blockers = {
        (discharge[0], discharge[1] + dy): _place_foreign(world, (discharge[0], discharge[1] + dy), direction="east")
        for dy in range(1, 6)
    }
    with use_session_config(OperationSessionConfig(trunk_outlet_source_interface=True)):
        with pytest.raises(StuckError) as error:
            _ensure(world, ITEM, "steel-plate", 0.5, shared=False)
        assert error.value.code == "foundation_trunk_site_wait"
        assert len(world.sent) == sent_before
        assert blocked_outlet not in world.placed

    # Once the foreign belt is cleared, retry installs the canonical branch cleanly.
    for pos in (*foreign, *south_blockers):
        del world.placed[pos]
    outlet = _ensure(world, ITEM, "steel-plate", 0.5, shared=False)
    assert outlet[:2] == blocked_outlet
    assert world.placed[blocked_outlet]["entity"] == "transport-belt"


def test_clear_normal_and_non_belt_neighbors_build_canonical_branch(world):
    """Clear ground and non-belt neighbors do not trigger bypass or occupancy queries."""
    world.foundation(ITEM, (95.0, 8.0), owned=True)
    first = _ensure(world, ITEM, "iron-gear-wheel", 0.5, shared=False)
    _port, _placements, canonical_outlet, discharge = _next_outlet_and_discharge(world)
    # Non-belt entities cannot receive plates via belt discharge.
    _place_foreign(world, discharge, entity="small-electric-pole", direction="north")

    second = _ensure(world, ITEM, "electronic-circuit", 0.5, shared=False)

    assert second[:2] == canonical_outlet
    assert second != first
    row = _row(world)
    assert "trunk_gap" not in row["consumer_ports"]["electronic-circuit"]
    assert "outlet_tunnel" not in row["consumer_ports"]["electronic-circuit"]


def test_existing_connected_consumer_and_acknowledged_branch_are_preserved(world, monkeypatch):
    """Built branches with connected consumer belts and acknowledged submissions are never relocated or blocked."""
    world.foundation(ITEM, (95.0, 8.0), owned=True)
    built_outlet = _ensure(world, ITEM, "iron-gear-wheel", 0.5, shared=False)
    sent_after_first = len(world.sent)
    # Ordinary consumer connects its own belt directly to the built outlet's discharge tile.
    connected_tile = (built_outlet[0], built_outlet[1] + 1)
    _place_foreign(world, connected_tile, direction="east")

    # Retry and readback on the existing built branch succeed untouched.
    assert _ensure(world, ITEM, "iron-gear-wheel", 0.5, shared=False) == built_outlet
    assert len(world.sent) == sent_after_first
    assert science_feedstocks.science_feedstock_endpoint(
        world.client, world.bridge, SURFACE, FORCE, ITEM, source_key="iron-gear-wheel",
    ) == built_outlet

    # Next fresh branch is still protected while the predecessor stays preserved.
    _port, _placements, second_outlet, second_discharge = _next_outlet_and_discharge(world)
    _place_foreign(world, second_discharge, direction="east")
    # Simulate an already-acknowledged submission in operation_invocations for branch 1.
    owner = f"foundation_branch_{ITEM}_1"
    world.bridge.operation_invocations = SimpleNamespace(
        returned_plans=lambda phase_prefixes=(): [{"plan": {"phases": [{"name": owner, "actions": []}]}}]
    )
    row = _row(world)
    next_port = next_shared_consumer_port(row)
    next_placements = shared_consumer_placements(row, next_port)
    assert trunks._outlet_feeds_foreign_line(world.client, SURFACE, FORCE, row, next_port, next_placements) == second_discharge
    assert trunks._fresh_outlet_foreign_discharge(
        world.client, world.bridge, SURFACE, FORCE, row, next_port, next_placements, owner,
    ) is None


@pytest.mark.parametrize(
    "entity,offset,direction",
    [
        ("transport-belt", (0.0, 0.0), "east"),
        ("fast-transport-belt", (0.0, 0.0), "south"),
        ("underground-belt", (0.0, 0.0), "west"),
        ("splitter", (0.0, 0.5), "east"),
        ("splitter", (0.5, 0.0), "north"),
    ],
)
def test_scope_detects_foreign_belt_variants_ghosts_splitters_and_copper_trunk(world, entity, offset, direction):
    """Guard applies across plate items and detects 1x1 belts/undergrounds/ghosts as well as 2x1 splitters."""
    world.foundation("copper-plate", (95.0, 8.0), owned=True)
    _ensure(world, "copper-plate", "copper-cable", 0.5, shared=False)
    row = _row(world, "copper-plate")
    port = next_shared_consumer_port(row)
    placements = shared_consumer_placements(row, port)
    outlet = trunks._position(placements[3])
    discharge = (outlet[0], outlet[1] + 1)
    probe_pos = (discharge[0] + offset[0], discharge[1] + offset[1])

    # Clear first.
    assert trunks._fresh_outlet_foreign_discharge(
        world.client, world.bridge, SURFACE, FORCE, row, port, placements, "foundation_branch_copper-plate_1",
    ) is None

    # Foreign entity or ghost (entity_signatures_at reports ghost_name in the same shape).
    _place_foreign(world, probe_pos, entity=entity, direction=direction)
    assert trunks._fresh_outlet_foreign_discharge(
        world.client, world.bridge, SURFACE, FORCE, row, port, placements, "foundation_branch_copper-plate_1",
    ) == discharge


def test_crossfeed_foreign_belt_ghost_in_occupancy_defers_or_bypasses(world, monkeypatch):
    """Foreign belt ghosts (entity_ghost category) block both initial outlet discharge and bypass aprons."""
    world.foundation(ITEM, (95.0, 8.0), owned=True)
    _ensure(world, ITEM, "iron-gear-wheel", 0.5, shared=False)
    _port, _placements, blocked_outlet, discharge = _next_outlet_and_discharge(world)
    # Ghost belt at the canonical discharge tile (visible in both entity_signatures_at and occupancy).
    _place_foreign(world, discharge, direction="east")
    ghost_occ = Occupant("entity_ghost", frozenset({(int(discharge[0] // 1), int(discharge[1] // 1))}),
                         name="transport-belt", direction="east")
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot",
                        lambda *_a, **_kw: SimpleNamespace(occupancy=RouteOccupancy((ghost_occ,))))
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda _c, _b: 5)
    monkeypatch.setattr(science_feedstocks, "_district_reserved_tiles", lambda _b: set())
    monkeypatch.setattr(science_feedstocks, "owned_feedstock_power_tiles", lambda *_a, **_kw: set())
    monkeypatch.setattr(science_feedstocks, "_placeable", lambda _c, acts: not any(
        t in ghost_occ.tiles for a in acts for t in entity_footprint_tiles(a)))

    outlet = _ensure(world, ITEM, "engine-unit", 0.5, shared=False)
    assert outlet[:2] != blocked_outlet
    assert blocked_outlet not in world.placed


def test_scope_outlet_tunnel_respects_reservations_and_extension_guard(world, monkeypatch):
    """Unbuilt outlet tunnel refuses reserved exit tiles and still protects terminal extension discharge."""
    world.foundation(ITEM, (95.0, 8.0), owned=True)
    _ensure(world, ITEM, "iron-gear-wheel", 0.5, shared=False)
    _port, placements, canonical_outlet, discharge = _next_outlet_and_discharge(world)
    for dx in range(-2, 22):
        _place_foreign(world, (discharge[0] + dx, discharge[1]), direction="east")
    # Reserve every candidate tunnel exit tile south of the outlet.
    reserved = {(int(canonical_outlet[0] // 1), int((canonical_outlet[1] + d) // 1)) for d in range(2, 7)}
    _wire_occupancy(world, monkeypatch, reserved=reserved)
    sent_before = len(world.sent)

    with use_session_config(OperationSessionConfig(trunk_outlet_source_interface=True)):
        with pytest.raises(StuckError) as error:
            _ensure(world, ITEM, "engine-unit", 0.5, shared=False)
    assert error.value.code == "foundation_trunk_site_wait"
    assert len(world.sent) == sent_before

    # Clear reservations, add a foreign northbound belt past the terminal extension: tunnel builds and omits extension.
    ext = trunks._position(placements[2])
    _place_foreign(world, (ext[0] + 1, ext[1]), direction="north")
    _wire_occupancy(world, monkeypatch, reserved=frozenset())
    with use_session_config(OperationSessionConfig(trunk_outlet_source_interface=True)):
        outlet = _ensure(world, ITEM, "engine-unit", 0.5, shared=False)
    assert outlet[:2] == canonical_outlet
    assert ext not in world.placed
    assert world.placed[canonical_outlet]["underground_type"] == "input"
