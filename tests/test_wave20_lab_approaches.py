# Path: tests/test_wave20_lab_approaches.py | Purpose: Replay the Wave 19 second-pack lab routing failure.
import json
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder, construction_coverage, dedicated_science, live_base
from orchestrator import research_operations as ops
from orchestrator.work_state import WorkStateSignal
from planners.belt_bridge import RouteFailure, plan_belt_route
from planners.plan_validation import actions, entity_footprint_tiles
from planners.research_labs import (
    SCIENCE_GRID_PACKS, belt_lab_grid, grid_pack_entrances, grid_transport_targets,
    lab_grid_reserved_tiles, lab_grid_site,
)
from planners.transport_occupancy import Occupant, RouteOccupancy
from tests.support.belt_flow import step, tile_of, trace


pytestmark = pytest.mark.deterministic

RED = "automation-science-pack"
GREEN = "logistic-science-pack"
OWNER = "belt_research_labs_0"
GRID = lab_grid_site((-30, -30))
OUTLETS = {RED: [151.5, -20.5, "west"], GREEN: [176.5, 74.5, "west"]}


def belt(tile, heading, underground_type=None):
    x, y = tile
    return {
        "action_type": "place_ghost", "entity": "underground-belt" if underground_type else "transport-belt",
        "position": {"x": x + 0.5, "y": y + 0.5}, "direction": heading,
        **({"underground_type": underground_type} if underground_type else {}),
    }


def recorded_red_packet():
    # Wave 19 C6-seq_shared-s99602, frozen 59286b7f. Runs from the saved 199-belt
    # supply phase, in order. Its plan hash below pins the replayed geometry.
    segments = (
        ((150, -21), "west", 76, None),
        ((74, -21), "north", 7, None),
        ((74, -28), "north", 1, "input"),
        ((74, -33), "north", 1, "output"),
        ((74, -34), "north", 12, None),
        ((74, -46), "west", 100, None),
        ((-26, -46), "south", 2, None),
    )
    route = [belt(step(start, heading, n), heading, role)
             for start, heading, length, role in segments for n in range(length)]
    plan = belt_lab_grid(GRID, 1, {RED: 1})
    plan["phases"].append({"name": f"supply_{RED}", "actions": route})
    return {"id": OWNER, "count": 1, "sources": {RED: OUTLETS[RED]}, "plan": plan, "complete": True,
            "construction_ack": "c7871b9c6a9c36471b503ece4719a462106d6b57b323fbb9ecf5dd4f1f409a9e"}


def occupant(action):
    return Occupant("live_entity", entity_footprint_tiles(action), name=action["entity"],
                    direction=action.get("direction"), underground_type=action.get("underground_type"))


def test_recorded_wave19_red_route_blocks_green_predecessor():
    # Decision 372, tick 984646, invocation fa604424497b47db9c65d11da4a42977.
    occupied = tuple(map(occupant, actions(recorded_red_packet()["plan"])))
    result = plan_belt_route(
        (175.5, 74.5), (-20.5, -44.5), belt_type="transport-belt", occupancy=RouteOccupancy(occupied),
        district_id=OWNER, source_heading="west", destination_heading="south",
    )
    assert isinstance(result, RouteFailure)
    assert result.reason == "blocked_destination_approach"
    assert not result.actions


def test_recorded_red_only_prefix_still_loads_and_delivers(tmp_path):
    path = tmp_path / "lab.belt-research-labs.json"
    packet = recorded_red_packet()
    record = {"baseline_labs": 0, "grid": GRID, "packets": [packet]}
    path.write_text(json.dumps(record))
    assert ops._read_belt_lab_record(path) == record

    first, route = packet["plan"]["phases"]
    destination = trace(route["actions"], (150, -21), blocked=set(), reserved=set(),
                        reach={"underground-belt": 5})
    assert (destination.last_tile, destination.last_direction) == ((-26, -45), "south")
    assert len(first["actions"]) == 21
    targets = grid_transport_targets(packet, GRID)
    assert [target["lab"] for target in targets if target.get("pickup_name") == "transport-belt"] == [
        (-28.5, -28.5),
    ]


@pytest.fixture
def route_world(monkeypatch):
    # Reuse the recorded outlets and grid. The surrounding terrain in this
    # reduced routing replay is synthetic.
    outlets = OUTLETS.copy()
    installed = []

    def occupants():
        producers = [belt(tile_of(port), port[2]) for port in outlets.values()]
        return tuple(map(occupant, [*installed, *producers]))

    monkeypatch.setattr(dedicated_science, "physical_science_output", lambda _, pack, **__: outlets.get(pack))
    monkeypatch.setattr(ops, "_grid_external_reservations", lambda _: set())
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot",
                        lambda *_: SimpleNamespace(occupancy=RouteOccupancy(occupants())))
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda *_: 5)
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_, **__: set().union(*(o.tiles for o in occupants())))
    session = SimpleNamespace(client=SimpleNamespace(command=lambda _: None), bridge=SimpleNamespace(),
                              ops_dedicated_science_lines=True, emit=lambda _: None)
    return session, installed, outlets


def test_wave19_outlets_submit_green_after_red_is_installed(route_world, monkeypatch, tmp_path):
    session, installed, _ = route_world
    red = ops._physical_grid_plan(session, {"id": OWNER}, GRID, 1, {RED: 1}, verified_sources={})
    installed.extend(actions(red["plan"]))
    path = tmp_path / "lab.json"
    monkeypatch.setattr(autonomous_builder, "_MATERIAL_RESERVATION_LEDGER", SimpleNamespace(path=path))
    record_path = path.with_suffix(".belt-research-labs.json")
    record_path.write_text(json.dumps({"baseline_labs": 0, "grid": GRID, "packets": [{**red, "complete": True}]}))
    installed_keys = {(a["entity"], tuple(a["position"].values())) for a in installed}
    monkeypatch.setattr(live_base, "construction_entity_states", lambda _c, _s, _f, placements: {
        key: "installed" if key in installed_keys else "unplaced" for key in placements
    })
    submitted = []

    def submit(_c, _b, _surface, plan, owner, _emit, *, require_funded, **_):
        assert owner == OWNER and require_funded
        submitted.append(plan)
        return {"ok": True, "tick": 120, "failed_placements": 0, "recipe_failures": 0}

    def construction_wait(*_, **__):
        raise WorkStateSignal("building", code="construction_wait", state="constructing",
                              classification="intended_difficulty")

    monkeypatch.setattr(autonomous_builder, "_submit", submit)
    monkeypatch.setattr(construction_coverage, "_await_bot_built_infrastructure", construction_wait)
    with pytest.raises(WorkStateSignal, match="building"):
        ops.build_labs(session, count=1, packs={RED: 1, GREEN: 1})

    packet, = ops._read_belt_lab_record(record_path)["packets"]
    assert packet["plan"]["phases"][1] == red["plan"]["phases"][1]
    delta, = submitted
    green_phase = packet["plan"]["phases"][2]
    assert green_phase["name"] == f"supply_{GREEN}" and green_phase["actions"]
    assert green_phase in delta["phases"]
    assert installed_keys.isdisjoint((a["entity"], tuple(a["position"].values())) for a in actions(delta))
    targets = grid_transport_targets(packet, GRID)
    assert [t["lab"] for t in targets if t.get("pickup_name") == "transport-belt"] == [(-28.5, -28.5)] * 2


def test_a_foreign_lane_cannot_build_on_the_green_predecessor(route_world):
    session, _, outlets = route_world
    # Red's first new belt would land on green's approach predecessor.
    outlets[RED] = [-21.5, -45.5, "east"]
    with pytest.raises(WorkStateSignal, match=r"source tile \(-21, -46\)") as error:
        ops._physical_grid_plan(session, {"id": OWNER}, GRID, 1, {RED: 1}, verified_sources={})
    assert error.value.code == "dedicated_belt_route_wait"


def test_a_foreign_producer_cannot_use_the_green_predecessor_as_its_outlet(route_world):
    session, _, outlets = route_world
    outlets[RED] = [-20.5, -45.5, "north"]
    with pytest.raises(WorkStateSignal) as error:
        ops._physical_grid_plan(session, {"id": OWNER}, GRID, 1, {RED: 1}, verified_sources={})
    assert error.value.code == "research_lab_collision_wait"
    assert error.value.details == {"item": RED, "tile": (-21, -46)}


def test_full_grid_reserves_every_lane_approach_and_all_six_belts():
    entrances = grid_pack_entrances(GRID)
    approaches = {step(tile_of(entry), entry[2], distance) for entry in entrances.values() for distance in (-1, 0)}
    reserved = lab_grid_reserved_tiles(GRID)
    assert len(approaches) == 24 and approaches <= reserved
    plan = belt_lab_grid(GRID, 9, SCIENCE_GRID_PACKS)
    assert all(entity_footprint_tiles(action) <= reserved for action in actions(plan))
