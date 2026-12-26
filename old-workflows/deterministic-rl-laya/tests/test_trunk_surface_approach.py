# Path: tests/test_trunk_surface_approach.py | Purpose: Bounded last-choice straight surface continuation past blocked trunk splitter outlets.
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from orchestrator import foundation_plate_trunks as trunks
from orchestrator import live_base, science_feedstocks
from orchestrator.parts_mall import MaterialShortage
from orchestrator.session_config import OperationSessionConfig, use_session_config
from orchestrator.stage_transport import next_shared_consumer_port, shared_consumer_placements
from orchestrator.work_state import WorkStateSignal
from planners.plan_validation import actions as plan_actions
from planners.plan_validation import entity_footprint_tiles, validate_build_plan
from planners.transport_occupancy import Occupant, RouteOccupancy
from tests.test_foundation_plate_trunk_replay import FORCE, SURFACE, _ensure, world  # noqa: F401

pytestmark = pytest.mark.deterministic

NATIVE = {"north": 0, "east": 4, "south": 8, "west": 12}
# Matches W3 C0-funding-s206151 iron trunk geometry: 6 installed ports ending at east belt (195.5, 20.5).
IRON_TRUNK = SimpleNamespace(recipe="iron-plate", origin=[100.0, 8.0], variant="basic", vertical_mirror=False,
                             furnace_count=6)
HEAD = (195.5, 20.5)
OWNER = "foundation_branch_iron-plate_6"


def _occupant(tiles, name, direction=None, **kw):
    return Occupant("live_entity", frozenset(tiles), name=name, direction=direction, **kw)


def _belt(tile, direction, name="transport-belt", **kw):
    return _occupant({tile}, name, direction=direction, **kw)


def _row(belt="transport-belt"):
    """Six standing branches plus the seventh consumer blocked by a furnace and its outbound line."""
    row = trunks._new_row(IRON_TRUNK, belt, corridor=36)
    for consumer, rate in (("c0", 0.5), ("c1", 0.5), ("c2", 0.5), ("c3", 0.5), ("c4", 0.5), ("c5", 0.5),
                           ("electronic-circuit", 1.0)):
        row["consumer_ports"][consumer] = {**next_shared_consumer_port(row), "rate": rate}
    assert row["consumer_ports"]["c5"]["trunk_continuation"] == [195.5, 20.5, "east"]
    assert row["consumer_ports"]["electronic-circuit"]["splitter_position"] == [196.5, 21.0]
    assert row["consumer_ports"]["electronic-circuit"]["port"] == [197.5, 21.5, "south"]
    return row


def _w3_obstacles():
    """W3 C0-funding-s206151 nearby obstacles: furnace (197.5,22.5), inserters and outbound belts through x203."""
    furnace_tiles = {(x, y) for x in (196, 197, 198) for y in (21, 22, 23)}
    return [
        _occupant({(193, 20), (193, 21)}, "splitter", direction="east"),
        _belt((194, 20), "east"),
        _belt((195, 20), "east"),
        _belt((194, 21), "south"),
        _occupant({(193, 23)}, "medium-electric-pole"),
        _belt((194, 22), "east"),
        _occupant({(195, 22)}, "inserter", direction="west"),
        _occupant(furnace_tiles, "electric-furnace"),
        _occupant({(199, 22)}, "inserter", direction="west"),
        _belt((200, 22), "east"),
        _belt((201, 22), "east"),
        _belt((202, 22), "east"),
        _belt((203, 22), "south"),
        _belt((203, 23), "south"),
    ]


def _setup_world(
    monkeypatch,
    *,
    occupants=None,
    extra=(),
    sigs=None,
    reserved=frozenset(),
    power_reserved=frozenset(),
    belt="transport-belt",
    reach=5,
    placeable_fn=None,
):
    all_occupants = list(_w3_obstacles() if occupants is None else occupants) + list(extra)
    occ = RouteOccupancy(tuple(all_occupants))
    native = {HEAD: {"name": belt, "direction": NATIVE["east"]}}
    native.update(sigs or {})
    monkeypatch.setattr(live_base, "entity_signatures_at", lambda _c, _s, _f, positions: {
        p: native.get(tuple(p), {"name": "NONE"}) for p in positions})
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda _c, _b: reach)
    windows = []

    def survey(_c, _s, low, high):
        windows.append((low, high))
        return SimpleNamespace(occupancy=occ)

    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", survey)
    monkeypatch.setattr(science_feedstocks, "_district_reserved_tiles", lambda _b: set(reserved))
    monkeypatch.setattr(science_feedstocks, "owned_feedstock_power_tiles", lambda *_a, **_kw: set(power_reserved))
    occupied = {t for o in all_occupants for t in o.tiles}
    placed = []

    def placeable(client, acts):
        placed.append(acts)
        if placeable_fn is not None:
            return placeable_fn(client, acts)
        return not any(t in occupied for a in acts for t in entity_footprint_tiles(a))

    monkeypatch.setattr(science_feedstocks, "_placeable", placeable)
    return placed, windows


def _bypass(row, *, enabled=True, bridge=None):
    with use_session_config(OperationSessionConfig(trunk_head_underground_bypass=enabled)):
        return trunks._bypass_unbuilt_branch(
            object(), bridge or SimpleNamespace(), SURFACE, FORCE, row, "electronic-circuit", HEAD, OWNER,
        )


def test_w3_funding_s206151_geometry_continues_on_surface_without_retiring_head(monkeypatch, tmp_path):
    """W3 C0-funding-s206151: gaps 2..6 fail on outlet approaches through x203; 7 surface belts clear to x204.5."""
    row = _row()
    placed, windows = _setup_world(monkeypatch)
    assert _bypass(row, enabled=False) is None
    assert placed == []

    port = _bypass(row, enabled=True)
    assert port is not None
    assert port["trunk_gap"] == 7 and port["surface_gap"] is True
    assert "head_underground" not in port and "fresh_head" not in port and "head_relay" not in port
    assert port["splitter_position"] == [203.5, 21.0]
    assert port["port"] == [204.5, 21.5, "south"]
    assert port["trunk_continuation"] == [205.5, 20.5, "east"]
    assert port["rate"] == 1.0

    # Survey window covers incoming and outgoing discharge tiles out to the maximum surface gap.
    low, high = windows[-1]
    assert low == (195 - 2 * 5, 19)
    assert high[0] >= 195 + trunks._MAX_SURFACE_GAP + 5 and high[1] >= 24

    trunk = {**row, "consumer_ports": {**row["consumer_ports"], "electronic-circuit": port}}
    placements = shared_consumer_placements(trunk, port)
    # 7 ordinary surface belts in flow order x196.5..202.5, all place_ghost (no retirement).
    assert all(a["action_type"] == "place_ghost" for a in placements)
    assert [(a["entity"], a["position"]["x"], a["position"]["y"], a["direction"]) for a in placements[4:]] == [
        ("transport-belt", 196.5 + i, 20.5, "east") for i in range(7)
    ]
    validate_build_plan(trunks._plan(SURFACE, FORCE, OWNER, placements))
    assert placed == [placements]

    # Footprint/apron includes all 7 surface belts, splitter, continuation, next_head, outlet, and outlet approach.
    apron = trunks._branch_apron(trunk, port)
    assert {(196 + i, 20) for i in range(7)} <= apron
    assert {(203, 20), (203, 21), (204, 20), (205, 20), (204, 21), (204, 22)} <= apron

    # No head retirement even when a matching belt stands on the head.
    submitted = []
    monkeypatch.setattr(trunks, "_submit", lambda *_a, **_kw: submitted.append(_a))
    trunks._retire_head_belt_if_present(object(), SimpleNamespace(), SURFACE, FORCE, trunk, port, placements,
                                        OWNER, lambda _m: None)
    assert submitted == []

    # Saved row reserves all surface continuation tiles and next apron.
    bridge = SimpleNamespace(episode_id="ep-surface", script_output=tmp_path)
    path = trunks._path(bridge, SURFACE, FORCE)
    path.parent.mkdir(parents=True, exist_ok=True)
    trunks._save(path, bridge.episode_id, SURFACE, FORCE, {"iron-plate": trunk})
    reserved_branches = trunks.reserved_branch_tiles(bridge, SURFACE, FORCE)
    assert {(196 + i, 20) for i in range(7)} <= reserved_branches
    assert {(203, 20), (203, 21), (204, 20), (205, 20), (204, 21)} <= reserved_branches
    assert trunks.reserved_trunk_tiles(bridge, SURFACE, FORCE) >= reserved_branches


def test_surface_continuation_supports_faster_belt_tier_without_hardcoding(monkeypatch):
    row = _row(belt="fast-transport-belt")
    # Extend the outlet obstruction through x205 so fast-underground (gap 2..8) fails and surface gap 9 wins.
    _setup_world(
        monkeypatch,
        belt="fast-transport-belt",
        reach=7,
        extra=[_belt((204, 22), "south"), _belt((205, 22), "south")],
    )
    port = _bypass(row, enabled=True)
    assert port is not None and port["trunk_gap"] == 9 and port["surface_gap"] is True
    placements = shared_consumer_placements(row, port)
    assert placements[0]["entity"] == "fast-splitter"
    assert all(a["entity"] == "fast-transport-belt" for a in placements[1:])
    validate_build_plan(trunks._plan(SURFACE, FORCE, OWNER, placements))


def test_route_order_keeps_existing_underground_bypasses_and_empty_tip_first(monkeypatch):
    """Surface continuation is last-choice: Arm 1, Arm 2, and empty-tip keep priority."""
    row = _row()
    # Arm 1 wins when gap 2 legacy underground is clear.
    furnace = _occupant({(x, y) for x in (196, 197) for y in (21, 22)}, "electric-furnace")
    _setup_world(monkeypatch, occupants=[_belt((194, 20), "east"), _belt((195, 20), "east"), furnace])
    arm1 = _bypass(row, enabled=True)
    assert arm1 is not None and arm1["trunk_gap"] == 2
    assert "head_underground" not in arm1 and "surface_gap" not in arm1

    # Arm 2 wins when x196 is blocked on the trunk axis (Arm 1 fails) and head_underground jumps over it.
    _setup_world(monkeypatch, occupants=[
        _belt((194, 20), "east"), _belt((195, 20), "east"), _belt((196, 20), "north"),
    ])
    arm2 = _bypass(row, enabled=True)
    assert arm2 is not None and arm2["trunk_gap"] == 2 and arm2["head_underground"] is True
    assert "surface_gap" not in arm2

    # When gap 0 and underground gaps 2..6 are blocked but gap 1 is clear, Arm 3 selects gap 1.
    _setup_world(monkeypatch, occupants=[
        _belt((194, 20), "east"),
        _belt((195, 20), "east"),
        _occupant({(196, 21)}, "medium-electric-pole"),
        *(_occupant({(x, 22)}, "medium-electric-pole") for x in range(199, 204)),
    ])
    gap1 = _bypass(row, enabled=True)
    assert gap1 is not None and gap1["trunk_gap"] == 1 and gap1["surface_gap"] is True
    assert [trunks._position(a) for a in shared_consumer_placements(row, gap1)[4:]] == [(196.5, 20.5)]

    # Standing head on a reserved tile skips Arm 2 (no retirement) and still allows additive Arm 3.
    _setup_world(monkeypatch, reserved={(195, 20)})
    port = _bypass(row, enabled=True)
    assert port is not None and port["trunk_gap"] == 7 and port["surface_gap"] is True


def test_empty_tip_path_is_preserved_and_never_uses_surface_gap(monkeypatch):
    """When the previous tip was deliberately omitted before a foreign line, fresh_head runs, not surface_gap."""
    row = _row()
    # Prior port c5 continuation is (194.5, 20.5); tip (195.5, 20.5) is empty before northbound belt at (196.5, 20.5).
    prev_cont = (194.5, 20.5)
    occupants = [
        _belt((193, 20), "east"),
        _belt((194, 20), "east"),
        *(_belt((196, y), "north") for y in range(18, 24)),
    ]
    _setup_world(
        monkeypatch,
        occupants=occupants,
        sigs={
            prev_cont: {"name": "transport-belt", "direction": NATIVE["east"]},
            HEAD: {"name": "NONE"},
            (196.5, 20.5): {"name": "transport-belt", "direction": NATIVE["north"]},
        },
    )
    with use_session_config(OperationSessionConfig(trunk_head_underground_bypass=True)):
        port = trunks._bypass_unbuilt_branch(
            object(), SimpleNamespace(), SURFACE, FORCE, row, "electronic-circuit", prev_cont, OWNER,
        )
    assert port is not None and port["fresh_head"] is True and port["head_underground"] is True
    assert "surface_gap" not in port


@pytest.mark.parametrize("case", [
    "head_missing",
    "head_wrong_direction",
    "foreign_into_head",
    "surface_lane_blocked",
    "incoming_south_into_first_belt",
    "incoming_north_into_middle_belt",
    "outgoing_into_foreign_belt",
    "outgoing_into_foreign_splitter",
    "outgoing_into_foreign_underground",
    "district_reserved_surface_lane",
    "power_reserved_surface_lane",
    "native_placeable_false",
    "bounded_gap_exhausted",
    "partial_previous_built",
    "journal_already_submitted",
])
def test_surface_continuation_refusal_cases(monkeypatch, case):
    row = _row()
    bridge = SimpleNamespace()
    if case == "head_missing":
        _setup_world(monkeypatch, sigs={HEAD: {"name": "NONE"}})
    elif case == "head_wrong_direction":
        _setup_world(monkeypatch, sigs={HEAD: {"name": "transport-belt", "direction": NATIVE["north"]}})
    elif case == "foreign_into_head":
        _setup_world(monkeypatch, extra=[_belt((195, 19), "south")])
    elif case == "surface_lane_blocked":
        placed, _ = _setup_world(monkeypatch, extra=[_occupant({(199, 20)}, "medium-electric-pole")])
        assert _bypass(row, enabled=True) is None
        assert placed == []
        return
    elif case == "incoming_south_into_first_belt":
        _setup_world(monkeypatch, extra=[_belt((196, 19), "south")])
    elif case == "incoming_north_into_middle_belt":
        _setup_world(monkeypatch, extra=[_belt((200, 21), "north")])
    elif case == "outgoing_into_foreign_belt":
        # Northbound foreign belt at x206 would be side-loaded by next_head at (205.5, 20.5).
        _setup_world(monkeypatch, extra=[_belt((206, 20), "north")])
    elif case == "outgoing_into_foreign_splitter":
        _setup_world(monkeypatch, extra=[_occupant({(206, 20), (206, 21)}, "splitter", direction="east")])
    elif case == "outgoing_into_foreign_underground":
        _setup_world(monkeypatch, extra=[_belt((206, 20), "east", name="underground-belt", underground_type="input")])
    elif case == "district_reserved_surface_lane":
        _setup_world(monkeypatch, reserved={(198, 20)})
    elif case == "power_reserved_surface_lane":
        _setup_world(monkeypatch, power_reserved={(201, 20)})
    elif case == "native_placeable_false":
        _setup_world(monkeypatch, placeable_fn=lambda _c, _a: False)
    elif case == "bounded_gap_exhausted":
        # Block every outlet approach beyond _MAX_SURFACE_GAP so the bounded search stops cleanly.
        wall = [_belt((204 + i, 22), "south") for i in range(trunks._MAX_SURFACE_GAP)]
        placed, _ = _setup_world(monkeypatch, extra=wall)
        assert _bypass(row, enabled=True) is None
        assert placed == []
        return
    elif case == "partial_previous_built":
        # One placement of the default port already stands -> partial guard refuses relocation.
        prev_cont = (197.5, 20.5)
        _setup_world(monkeypatch, sigs={prev_cont: {"name": "transport-belt", "direction": NATIVE["east"]}})
    else:  # journal_already_submitted
        _setup_world(monkeypatch)
        bridge = SimpleNamespace(operation_invocations=SimpleNamespace(
            returned_plans=lambda **_kw: [{"plan": {"phases": [{"name": OWNER, "actions": []}]}}],
        ))
    assert _bypass(row, enabled=True, bridge=bridge) is None


@pytest.mark.parametrize("case,extra,expected_gap", [
    # Foreign eastbound belt at (202, 21) feeds the south lane of splitter (203, 21) at gap 7 -> skip to gap 8.
    ("incoming_into_splitter_second_lane", [_belt((202, 21), "east")], 8),
    # Foreign northbound belt at (204, 23) discharges into outlet approach (204, 22) at gap 7 -> skip to gap 8.
    ("incoming_into_outlet_approach", [_belt((204, 23), "north")], 8),
    # Reserved district tile on outlet approach (204, 22) at gap 7 -> skip to gap 8.
    ("reserved_outlet_approach", [], 8),
    # Reserved feedstock power tile on outlet approach (204, 22) at gap 7 -> skip to gap 8.
    ("power_reserved_outlet_approach", [], 8),
])
def test_surface_continuation_skips_contaminated_or_reserved_gap_to_next_clear_gap(
    monkeypatch, case, extra, expected_gap,
):
    row = _row()
    reserved = {(204, 22)} if case == "reserved_outlet_approach" else frozenset()
    power_reserved = {(204, 22)} if case == "power_reserved_outlet_approach" else frozenset()
    _setup_world(monkeypatch, extra=extra, reserved=reserved, power_reserved=power_reserved)
    port = _bypass(row, enabled=True)
    assert port is not None and port["trunk_gap"] == expected_gap and port["surface_gap"] is True


def test_surface_continuation_respects_other_plate_trunk_reservations(monkeypatch, tmp_path):
    """An already-saved copper-plate trunk overlapping iron's surface lane blocks that lane."""
    row = _row()
    copper_state = SimpleNamespace(recipe="copper-plate", origin=[122.0, 8.0], variant="basic",
                                   vertical_mirror=False, furnace_count=6)
    copper_row = trunks._new_row(copper_state, "transport-belt", corridor=36)
    copper_row["consumer_ports"]["copper-cable"] = {**next_shared_consumer_port(copper_row), "rate": 0.5}
    # Verify copper's branch/spine overlaps iron's surface continuation window on y=20.
    copper_tiles = {t for a in shared_consumer_placements(copper_row, copper_row["consumer_ports"]["copper-cable"])
                    for t in entity_footprint_tiles(a)}
    assert {(200, 20), (201, 20), (202, 20)} & copper_tiles

    bridge = SimpleNamespace(episode_id="ep-two-trunks", script_output=tmp_path)
    path = trunks._path(bridge, SURFACE, FORCE)
    path.parent.mkdir(parents=True, exist_ok=True)
    trunks._save(path, bridge.episode_id, SURFACE, FORCE, {"iron-plate": row, "copper-plate": copper_row})

    _setup_world(monkeypatch)
    assert _bypass(row, enabled=True, bridge=bridge) is None


def test_surface_gap_record_round_trips_and_rejects_malformed_entries(monkeypatch):
    row = _row()
    _setup_world(monkeypatch)
    port = _bypass(row, enabled=True)
    row["consumer_ports"]["electronic-circuit"] = port
    # A subsequent consumer port after a surface_gap port also validates and decodes cleanly.
    row["consumer_ports"]["steel-plate"] = {**next_shared_consumer_port(row), "rate": 0.25}
    raw = json.dumps({"version": 1, "episode_id": "ep-1", "surface": SURFACE, "force": FORCE,
                      "rows": {"iron-plate": row}}).encode()
    decoded = trunks.decode_trunk_record(raw, "ep-1")["rows"]["iron-plate"]
    assert decoded == row
    assert shared_consumer_placements(decoded, decoded["consumer_ports"]["electronic-circuit"]) == \
        shared_consumer_placements(row, port)

    # Boundary gaps (1 and _MAX_SURFACE_GAP) and outlet_tunnel composition are valid.
    for valid_gap, extra in ((1, {}), (trunks._MAX_SURFACE_GAP, {}), (7, {"outlet_tunnel": 2})):
        base = _row()
        del base["consumer_ports"]["electronic-circuit"]
        entry = {**next_shared_consumer_port(base, trunk_gap=valid_gap, surface_gap=True), "rate": 1.0, **extra}
        base["consumer_ports"]["electronic-circuit"] = entry
        trunks._verify_row(IRON_TRUNK, base)

    # Legacy rows without surface_gap remain valid.
    trunks._verify_row(IRON_TRUNK, _row())

    # Malformed surface_gap records are rejected even when coordinates match.
    for bad_kwargs in (
        {"trunk_gap": 0, "surface_gap": True},
        {"trunk_gap": -1, "surface_gap": True},
        {"trunk_gap": trunks._MAX_SURFACE_GAP + 1, "surface_gap": True},
        {"trunk_gap": 7, "surface_gap": True, "head_underground": True},
        {"trunk_gap": 7, "surface_gap": True, "fresh_head": True},
        {"trunk_gap": 6, "surface_gap": True, "head_underground": True, "fresh_head": True, "head_relay": 3},
    ):
        base = _row()
        del base["consumer_ports"]["electronic-circuit"]
        base["consumer_ports"]["electronic-circuit"] = {**next_shared_consumer_port(base, **bad_kwargs), "rate": 1.0}
        with pytest.raises(ValueError, match="Invalid foundation consumer allocation"):
            trunks._verify_row(IRON_TRUNK, base)

    for mutation in (
        {"surface_gap": 1},
        {"surface_gap": False},
        {"surface_gap": None},
        {"trunk_gap": True},
        {"trunk_gap": 7.0},
        {"splitter_position": [204.5, 21.0]},
        {"extra_key": 1},
    ):
        broken = json.loads(json.dumps(row))
        broken["consumer_ports"]["electronic-circuit"].update(mutation)
        with pytest.raises(ValueError, match="Invalid foundation consumer allocation"):
            trunks._verify_row(IRON_TRUNK, broken)


def test_endpoint_funding_flow_retry_and_subsequent_branch_with_surface_gap(world, monkeypatch):  # noqa: F811
    """End-to-end _endpoint: site wait -> surface_gap -> funding shortage -> funded install -> flow -> retry -> next branch."""
    world.foundation("iron-plate", (95.0, 8.0), owned=True)
    _ensure(world, "iron-plate", "iron-gear-wheel", 0.25, shared=False)
    row = trunks._load(trunks._path(world.bridge, SURFACE, FORCE), world.bridge.episode_id)["iron-plate"]
    cont = row["consumer_ports"]["iron-gear-wheel"]["trunk_continuation"]
    tip = (cont[0], cont[1])

    # Place a furnace + outbound belt row blocking splitter/outlet/approach for gaps 0..6 while trunk row stays clear.
    furnace = {"action_type": "place_ghost", "entity": "electric-furnace",
               "position": {"x": tip[0] + 2.0, "y": tip[1] + 2.0}, "direction": "north"}
    world.placed[(tip[0] + 2.0, tip[1] + 2.0)] = furnace
    belt_row = [
        {"action_type": "place_ghost", "entity": "transport-belt",
         "position": {"x": tip[0] + dx, "y": tip[1] + 2.0},
         "direction": "south" if dx == 8.0 else "east"}
        for dx in (4.0, 5.0, 6.0, 7.0, 8.0)
    ]
    for b in belt_row:
        world.placed[trunks._position(b)] = b
    foreign_snapshot = {trunks._position(a): dict(a) for a in (furnace, *belt_row)}

    def occupancy(*_a, **_kw):
        return SimpleNamespace(occupancy=RouteOccupancy(tuple(
            Occupant("live_entity", frozenset(entity_footprint_tiles(a)), name=a["entity"],
                     direction=a.get("direction"), underground_type=a.get("underground_type"))
            for a in world.placed.values())))

    foreign_tiles = {t for a in foreign_snapshot.values() for t in entity_footprint_tiles(a)}
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", occupancy)
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda _c, _b: 5)
    monkeypatch.setattr(science_feedstocks, "_district_reserved_tiles", lambda _b: set())
    monkeypatch.setattr(science_feedstocks, "owned_feedstock_power_tiles", lambda *_a, **_kw: set())
    monkeypatch.setattr(science_feedstocks, "_placeable", lambda _c, acts: not any(
        t in foreign_tiles for a in acts for t in entity_footprint_tiles(a)))

    # Track verified edges and enforce require_funded=True on first attempt.
    checked_edges = []
    monkeypatch.setattr(trunks, "_verify_flow", lambda _c, _s, _f, _i, edges: (
        checked_edges.append(list(edges)),
        all(p in world.placed for edge in edges for p in edge),
    )[1])

    real_submit = world.submit
    funding_checks = []
    short = {"active": True}

    def funded_submit(client, bridge, surface, plan, owner, emit, **kwargs):
        funding_checks.append((owner, kwargs.get("require_funded"), len(list(plan_actions(plan)))))
        if short["active"] and owner == "foundation_branch_iron-plate_1":
            raise MaterialShortage(owner, {"transport-belt": 10, "splitter": 1}, {"transport-belt": 2, "splitter": 1})
        return real_submit(client, bridge, surface, plan, owner, emit, **kwargs)

    monkeypatch.setattr(trunks, "_submit", funded_submit)

    with use_session_config(OperationSessionConfig(trunk_head_underground_bypass=True)):
        # Attempt 1: surface_gap port is persisted, then funding check rejects submission cleanly.
        with pytest.raises(MaterialShortage):
            science_feedstocks.ensure_science_feedstock(
                world.client, world.bridge, SURFACE, FORCE, "iron-plate", (0, 0), lambda _: None,
                source_key="electronic-circuit", demand_rate=0.25, shared=False,
            )
        assert funding_checks == [("foundation_branch_iron-plate_1", True, 11)]
        row = trunks._load(trunks._path(world.bridge, SURFACE, FORCE), world.bridge.episode_id)["iron-plate"]
        assert row["consumer_ports"]["electronic-circuit"]["trunk_gap"] == 7
        assert row["consumer_ports"]["electronic-circuit"]["surface_gap"] is True

        # Attempt 2: once funded, installs all 11 placements, verifies flow through every surface belt, returns outlet.
        short["active"] = False
        outlet = _ensure(world, "iron-plate", "electronic-circuit", 0.25, shared=False)
        assert outlet == (tip[0] + 9.0, tip[1] + 1.0, "south")

        # Every surface belt edge is present in flow order in _verify_flow.
        surface_edges = [
            ((tip[0] + i, tip[1]), (tip[0] + i + 1, tip[1])) for i in range(7)
        ] + [((tip[0] + 7.0, tip[1]), (tip[0] + 8.0, tip[1] + 0.5))]
        for edge in surface_edges:
            assert edge in checked_edges[-1]

        # Idempotent retry and readback perform zero additional submissions.
        sent_after_install = len(world.sent)
        assert _ensure(world, "iron-plate", "electronic-circuit", 0.25, shared=False) == outlet
        assert science_feedstocks.science_feedstock_endpoint(
            world.client, world.bridge, SURFACE, FORCE, "iron-plate", source_key="electronic-circuit",
        ) == outlet
        assert len(world.sent) == sent_after_install

        # A subsequent consumer allocates directly past the surface_gap branch's trunk_continuation.
        next_outlet = _ensure(world, "iron-plate", "iron-stick", 0.25, shared=False)
        assert next_outlet == (tip[0] + 12.0, tip[1] + 1.0, "south")

    # Zero retirements and zero foreign modifications across the entire lifecycle.
    assert not any(a["action_type"] == "remove_entity" for _, plan in world.sent for a in plan_actions(plan))
    assert all(world.placed[p] == a for p, a in foreign_snapshot.items())
