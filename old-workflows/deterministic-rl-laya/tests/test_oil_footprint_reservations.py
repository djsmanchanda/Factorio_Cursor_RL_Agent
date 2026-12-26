# Path: tests/test_oil_footprint_reservations.py | Purpose: Protect committed oil packet footprints against later coverage and power planning.

import copy
import json
import math
from types import SimpleNamespace

import pytest

from orchestrator import construction_coverage as cc
from orchestrator import live_base
from orchestrator import research_operations
from orchestrator.oil_transaction import (
    OilTransactionError,
    OilTransactionStore,
    committed_oil_footprint_tiles,
)
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners.infrastructure_geometry import footprint_tile_indices

pytestmark = pytest.mark.deterministic

NO_EMIT = lambda _message: None  # noqa: E731

# W3 C0-funding-s206151 geometry: roboport_bridge start/goal and overlapping crude pipes.
START = (-342.0, -79.0)
GOAL = (-268.5, -98.5)
PREFERRED_IDEAL = (-301.0, -90.0)
OLD_CONFLICT_PORT = (-302.0, -90.0)
CRUDE_PIPE_POSITIONS = [
    (-303.5, -91.5),
    (-302.5, -91.5),
    (-301.5, -91.5),
    (-300.5, -91.5),
]
CRUDE_PIPE_TILES = {(-304, -92), (-303, -92), (-302, -92), (-301, -92)}


def _bridge(tmp_path, episode="laya-C0-funding-s206151"):
    return SimpleNamespace(script_output=tmp_path / "script-output", episode_id=episode)


def _oil_intent(pipe_positions=CRUDE_PIPE_POSITIONS, *, reserved_tiles=()):
    pipe_plan = {
        "phases": [{
            "name": "chemical_crude_pipeline",
            "actions": [
                {
                    "action_type": "place_ghost",
                    "entity": "pipe",
                    "position": {"x": x, "y": y},
                }
                for x, y in pipe_positions
            ],
        }],
    }
    empty_plan = {"phases": [{"name": "stage", "actions": []}]}
    if reserved_tiles:
        empty_plan["reserved_tiles"] = [list(tile) for tile in sorted(reserved_tiles)]
    return {
        "target_output": "plastic-bar",
        "plans": [copy.deepcopy(empty_plan) for _ in range(5)],
        "links": [["chemical_crude_pipeline", copy.deepcopy(pipe_plan)]],
        "packets": [
            ["chemical_power_backbone", copy.deepcopy(empty_plan)],
            ["chemical_crude_pipeline", pipe_plan],
        ],
        "coal": [-344.5, 2.5],
        "coal_actions": [],
        "coal_belt_type": "transport-belt",
    }


def _placed(plans):
    return [
        (action["position"]["x"], action["position"]["y"])
        for plan in plans
        for phase in plan["phases"]
        for action in phase["actions"]
    ]


def _stub_coverage_world(monkeypatch, *, unavailable=frozenset({PREFERRED_IDEAL}), start=START):
    monkeypatch.setattr(research_operations, "owned_lab_reservation_tiles", lambda *a, **k: set())
    monkeypatch.setattr(cc, "_district_claim_tiles", lambda *a, **k: set())
    monkeypatch.setattr(cc, "_repair_existing_roboport_power", lambda *a, **k: [])
    monkeypatch.setattr(cc, "_observe_coverage_frontier", lambda *a, **k: None)
    monkeypatch.setattr(
        live_base,
        "area_clear",
        lambda _client, _surface, lo, _hi, **_kw: (lo[0] + 2.0, lo[1] + 2.0) not in unavailable,
    )
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *a, **k: set())
    monkeypatch.setattr(live_base, "entity_at", lambda *a, **k: None)
    monkeypatch.setattr(live_base, "roboport_ghost_positions", lambda *a, **k: [])
    monkeypatch.setattr(live_base, "entity_status_name", lambda *a, **k: "working")
    submitted = []
    monkeypatch.setattr(
        live_base,
        "nearest_roboport",
        lambda _c, _s, _f, target: min([start, *_placed(submitted)], key=lambda p: math.dist(p, target)),
    )
    monkeypatch.setattr(cc, "_submit", lambda _c, _b, _s, plan, _n, _e, **_k: submitted.append(plan))
    return submitted


def test_roboport_coverage_avoids_committed_oil_pipeline_and_preserves_checksum(monkeypatch, tmp_path):
    submitted = _stub_coverage_world(monkeypatch)
    bridge = _bridge(tmp_path)

    # Without an oil transaction, the bridge selects (-302, -90), which overlaps 4 pipe tiles.
    cc.extend_roboport_coverage(None, bridge, "nauvis", "player", GOAL, NO_EMIT)
    assert _placed(submitted) == [OLD_CONFLICT_PORT]
    assert footprint_tile_indices(OLD_CONFLICT_PORT, 4) & CRUDE_PIPE_TILES == CRUDE_PIPE_TILES

    # Persist an incomplete opening oil transaction before coverage planning runs.
    store = OilTransactionStore.for_bridge(bridge, "nauvis", "player")
    store.save(_oil_intent(), complete=False)
    frozen_bytes = store.path.read_bytes()
    frozen_sha = store.load()["intent_sha256"]

    submitted.clear()
    cc.extend_roboport_coverage(None, bridge, "nauvis", "player", GOAL, NO_EMIT)
    assert len(_placed(submitted)) == 1
    chosen = _placed(submitted)[0]
    assert chosen == (-301.0, -89.0)
    assert footprint_tile_indices(chosen, 4).isdisjoint(CRUDE_PIPE_TILES)

    # Immutable oil transaction file and checksum are completely untouched.
    assert store.path.read_bytes() == frozen_bytes
    assert store.load()["intent_sha256"] == frozen_sha


def test_roboport_hookup_siting_fallback_still_respects_committed_oil_tiles(monkeypatch, tmp_path):
    submitted = _stub_coverage_world(monkeypatch)
    bridge = _bridge(tmp_path)
    store = OilTransactionStore.for_bridge(bridge, "nauvis", "player")
    store.save(_oil_intent(), complete=False)

    # Force hookup-siting's district-claim pass to fall back to the unreserved pass.
    huge_district = {(x, y) for x in range(-360, -250) for y in range(-150, -40)}
    monkeypatch.setattr(cc, "_district_claim_tiles", lambda *a, **k: set(huge_district))

    with use_session_config(OperationSessionConfig(roboport_hookup_siting=True)):
        cc.extend_roboport_coverage(None, bridge, "nauvis", "player", GOAL, NO_EMIT)
    chosen = _placed(submitted)[0]
    assert chosen == (-301.0, -89.0)
    assert footprint_tile_indices(chosen, 4).isdisjoint(CRUDE_PIPE_TILES)


@pytest.mark.parametrize(
    ("other_episode", "other_surface", "other_force"),
    [
        ("other-episode", "nauvis", "player"),
        ("laya-C0-funding-s206151", "training/1", "player"),
        ("laya-C0-funding-s206151", "nauvis", "training-1"),
    ],
    ids=["episode", "surface", "force"],
)
def test_oil_footprint_reservations_are_isolated_by_episode_surface_and_force(
    monkeypatch, tmp_path, other_episode, other_surface, other_force,
):
    submitted = _stub_coverage_world(monkeypatch)
    owner_bridge = _bridge(tmp_path, "laya-C0-funding-s206151")
    store = OilTransactionStore.for_bridge(owner_bridge, "nauvis", "player")
    store.save(_oil_intent(), complete=False)

    other_bridge = _bridge(tmp_path, other_episode)
    assert committed_oil_footprint_tiles(other_bridge, other_surface, other_force) == set()

    cc.extend_roboport_coverage(None, other_bridge, other_surface, other_force, GOAL, NO_EMIT)
    assert _placed(submitted) == [OLD_CONFLICT_PORT]


def test_completed_oil_transaction_releases_reservation_but_incomplete_scale_or_sulfur_reserves(
    monkeypatch, tmp_path,
):
    submitted = _stub_coverage_world(monkeypatch)
    bridge = _bridge(tmp_path)
    store = OilTransactionStore.for_bridge(bridge, "nauvis", "player")
    store.save(_oil_intent(), complete=True)

    assert committed_oil_footprint_tiles(bridge, "nauvis", "player") == set()
    cc.extend_roboport_coverage(None, bridge, "nauvis", "player", GOAL, NO_EMIT)
    assert _placed(submitted) == [OLD_CONFLICT_PORT]

    # An incomplete deferred sulfur branch persisted in scale_path must still be respected.
    def _packet(name, actions):
        return {
            "surface": "nauvis",
            "force": "player",
            "phases": [{"name": name, "actions": actions}],
        }

    sulfur_packets = [
        ["chemical_sulfur_power", _packet("power", [
            {"action_type": "place_ghost", "entity": "substation", "position": {"x": -328.0, "y": -148.0}},
        ])],
        ["chemical_sulfur_machines", _packet("machines", [
            {"action_type": "place_ghost", "entity": "chemical-plant", "position": {"x": -324.5, "y": -151.5}},
            {"action_type": "place_ghost", "entity": "chemical-plant", "position": {"x": -320.5, "y": -151.5}},
        ])],
        ["chemical_sulfur_petroleum_pipeline", _packet("petrol", [
            {"action_type": "place_ghost", "entity": "pipe", "position": {"x": x, "y": y}}
            for x, y in CRUDE_PIPE_POSITIONS
        ])],
        ["chemical_sulfur_water_pipeline", _packet("water", [
            {"action_type": "place_ghost", "entity": "pipe", "position": {"x": -326.5, "y": -156.5}},
        ])],
    ]
    record = {
        "version": 1,
        "rows": [],
        "deferred_sulfur": {"complete": False, "packets": sulfur_packets, "feed": None},
    }
    store.scale_path.write_text(json.dumps(record))

    assert CRUDE_PIPE_TILES <= committed_oil_footprint_tiles(bridge, "nauvis", "player")
    submitted.clear()
    cc.extend_roboport_coverage(None, bridge, "nauvis", "player", GOAL, NO_EMIT)
    assert _placed(submitted) == [(-301.0, -89.0)]
    assert footprint_tile_indices(_placed(submitted)[0], 4).isdisjoint(CRUDE_PIPE_TILES)

    record["deferred_sulfur"]["complete"] = True
    store.scale_path.write_text(json.dumps(record))
    assert committed_oil_footprint_tiles(bridge, "nauvis", "player") == set()


def test_extend_power_avoids_committed_oil_pipeline_tiles(monkeypatch, tmp_path):
    bridge = _bridge(tmp_path)
    # Place an incomplete oil pipe directly on the straight power corridor from (0.5, 0.5) to (18.5, 0.5).
    pipe_corridor = [(x + 0.5, 0.5) for x in range(4, 15)]
    pipe_tiles = {(x, 0) for x in range(4, 15)}
    store = OilTransactionStore.for_bridge(bridge, "nauvis", "player")
    store.save(_oil_intent(pipe_positions=pipe_corridor), complete=False)

    monkeypatch.setattr(research_operations, "owned_lab_reservation_tiles", lambda *a, **k: set())
    monkeypatch.setattr(cc, "_district_claims", lambda *a, **k: {})
    monkeypatch.setattr(live_base, "pole_network_id", lambda _c, _s, pos: 1 if pos == (0.5, 0.5) else 2)
    monkeypatch.setattr(live_base, "nearest_powered_pole", lambda *a, **k: ((0.5, 0.5), "medium-electric-pole"))
    monkeypatch.setattr(live_base, "entity_at", lambda *a, **k: {"name": "medium-electric-pole"})
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *a, **k: set())
    monkeypatch.setattr(live_base, "network_generation_kw", lambda *a, **k: 1000.0)
    monkeypatch.setattr(cc, "_await_bot_built_infrastructure", lambda *a, **k: None)

    submitted = []
    monkeypatch.setattr(cc, "_submit", lambda _c, _b, _s, plan, _n, _e, **_k: submitted.append(plan) or {})

    assert cc.extend_power(
        object(), bridge, "nauvis", "player", (18.5, 0.5), NO_EMIT, top_up_generation=False,
    )
    poles = _placed(submitted)
    assert poles
    for px, py in poles:
        assert (math.floor(px), math.floor(py)) not in pipe_tiles


@pytest.mark.parametrize("damage", ["checksum", "identity", "json", "scale_corrupt"])
def test_corrupt_oil_reservations_fail_loud_instead_of_ignoring(monkeypatch, tmp_path, damage):
    _stub_coverage_world(monkeypatch)
    bridge = _bridge(tmp_path)
    store = OilTransactionStore.for_bridge(bridge, "nauvis", "player")
    store.save(_oil_intent(), complete=False)

    if damage == "json":
        store.path.write_text("{")
    elif damage == "scale_corrupt":
        store.scale_path.write_text("{")
    else:
        data = json.loads(store.path.read_text())
        if damage == "checksum":
            data["intent"]["coal"] = [999, 0]
        elif damage == "identity":
            data["identity"]["force"] = "other"
        store.path.write_text(json.dumps(data))

    with pytest.raises(OilTransactionError):
        committed_oil_footprint_tiles(bridge, "nauvis", "player")

    with pytest.raises(cc.StuckError) as error:
        cc.extend_roboport_coverage(None, bridge, "nauvis", "player", GOAL, NO_EMIT)
    assert error.value.code == "oil_transaction_reservations_unreadable"
