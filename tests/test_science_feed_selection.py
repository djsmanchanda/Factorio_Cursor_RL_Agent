# Path: tests/test_science_feed_selection.py | Purpose: Exercise owned expansion intake selection and frozen feed retries.
from copy import deepcopy
from types import SimpleNamespace

import pytest

from orchestrator import dedicated_science as science, live_base
from orchestrator.science_feed_selection import select_feed
from planners.transport_occupancy import Occupant, RouteOccupancy

pytestmark = pytest.mark.deterministic
ITEM, PLATE = "copper-cable", "copper-plate"
OUTLET = (18.5, 4.5, "south")


def _row(item=ITEM):
    first, ports, feeds = science._row_layout(item, (10, 10), 0, 1, {"consumer"})
    sources = {}
    for part, (p, d) in feeds.items():
        sources[part] = [*science._after((*p, d), -1), d]
        first["phases"].append({"name": "feed_" + part, "actions": [science._ghost("transport-belt", p, d)]})
    addition, _, _ = science._row_layout(item, (10, 10), 1, 3, set())
    return {"origin": [10, 10], "sources": sources, "ports": ports,
            "packets": [{"count": n, "plan": p, "ack": science.plan_sha256(p)}
                        for n, p in ((1, first), (3, addition))]}


@pytest.fixture
def world(tmp_path, monkeypatch):
    session = SimpleNamespace(client=None, bridge=SimpleNamespace(operation_invocations=SimpleNamespace(
        require_clear=lambda: None)), episode_id="case", script_output=tmp_path, emit=lambda _: None)
    belts = [dict(found=True, unit=11, direction=8, deconstructing=False),
             dict(found=True, unit=22, direction=4, deconstructing=False)]
    occupants = [Occupant("live_entity", frozenset({(18, 4)}), name="transport-belt", direction="south")]
    reads = []
    surveys = []

    def health(client, surface, force, plan):
        assert (surface, force) == ("nauvis", "player")
        reads.append([(a["entity"], science._position(a)) for a in science.actions(plan)])
        return {"entities": belts}

    def survey(client, surface, low, high):
        surveys.append((high[0] - low[0], high[1] - low[1]))
        return SimpleNamespace(occupancy=RouteOccupancy(tuple(occupants)))

    monkeypatch.setattr(live_base, "plan_entity_health", health)
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", survey)
    return SimpleNamespace(session=session, row=_row(), belts=belts, occupants=occupants, reads=reads, surveys=surveys)


def test_selects_first_expansion_pickup_and_resumes_the_funded_route(world, monkeypatch):
    session, row = world.session, world.row
    original = deepcopy(row)
    params = select_feed(session, ITEM, row, PLATE, OUTLET)
    assert params == {"item": ITEM, "ingredient": PLATE, "source": [*OUTLET, 11],
                      "intake": [14.5, 10.5, "east", 22], "approach": "south"}
    assert world.reads == [[("transport-belt", OUTLET[:2]), ("transport-belt", (14.5, 10.5))]]
    assert all(width <= 7 and height <= 7 for width, height in world.surveys)
    assert row == original and not science._path(session).exists()

    # Exercise the existing planner, ownership validation and persistence, not a second router.
    science._save(session, {"version": 2, "episode_id": "case", "rows": {ITEM: row}})
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda *_: 5)
    monkeypatch.setattr(science, "_observe_targets", lambda *_: {"reason": "verified", "crafts": 1})

    def submit(*_, require_funded, **kwargs):
        assert require_funded
        return {"ok": True, "tick": 1, "failed_placements": 0, "recipe_failures": 0}

    monkeypatch.setattr(science, "_submit", submit)
    assert science.advance_science_input_feed(session, **params)["ok"]
    saved = science._load(session)["rows"][ITEM]
    feed = saved["supplemental_input"]
    assert feed["ack"] == science.plan_sha256(feed["plan"])
    intake = next(t for t in science._hardware(saved, ITEM) if t["p"] == (14.5, 10.5))
    assert intake["up"] == [(13.5, 10.5), (14.5, 9.5)]
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", lambda *_: pytest.fail("must not re-site"))
    assert select_feed(session, ITEM, saved, PLATE, OUTLET) == params
    feed["ack"] = None
    assert select_feed(session, ITEM, saved, PLATE, OUTLET) == params
    assert select_feed(session, ITEM, saved, PLATE, (19.5, 4.5, "south")) is None
    assert select_feed(session, ITEM, saved, "iron-plate", OUTLET) is None
    for belt in world.belts:
        belt["unit"] += 1
        assert select_feed(session, ITEM, saved, PLATE, OUTLET) is None
        belt["unit"] -= 1


def test_continuation_inlet_is_reached_through_the_owned_tunnel(world):
    extension, _, _ = science._row_layout(ITEM, (18, 10), 0, 3, set(), continuation=True)
    for name, y, d, ends in (("bridge_main", 10.5, "east", (13.5, 17.5)),
                             ("bridge_output", 16.5, "west", (17.5, 13.5))):
        extension["phases"].append({"name": name, "actions": [
            {**science._ghost("underground-belt", (x, y), d), "underground_type": role}
            for x, role in zip(ends, ("input", "output"))
        ]})
    world.row["packets"][1].update(origin=[18, 10], plan=extension, ack=science.plan_sha256(extension))
    params = select_feed(world.session, ITEM, world.row, PLATE, OUTLET)
    assert params["intake"] == [19.5, 10.5, "east", 22]
    assert params["approach"] == "south"


def test_blocked_approach_walks_upstream_instead_of_skipping_an_added_machine(world):
    # One clear tile is not enough for the existing router's fixed final heading.
    world.occupants.append(Occupant("entity_ghost", frozenset({(14, 8)}), name="pipe"))
    params = select_feed(world.session, ITEM, world.row, PLATE, OUTLET)
    assert params["intake"] == [13.5, 10.5, "east", 22]
    assert params["approach"] == "south"


@pytest.mark.parametrize("tile, heading", [((18, 5), "east"), ((17, 5), "east"), ((14, 9), "south")])
def test_refuses_taken_exit_or_preexisting_side_load(world, tile, heading):
    world.occupants.append(Occupant("live_entity", frozenset({tile}), name="transport-belt", direction=heading))
    assert select_feed(world.session, ITEM, world.row, PLATE, OUTLET) is None


def test_never_adopts_original_supply_outputs_drafts_or_mixed_lanes(world):
    session, row = world.session, world.row
    assert select_feed(session, ITEM, row, PLATE, row["sources"][PLATE]) is None
    assert select_feed(session, ITEM, row, PLATE, row["ports"][ITEM]) is None
    assert select_feed(session, "electronic-circuit", _row("electronic-circuit"), "iron-plate", OUTLET) is None
    row["packets"][1]["ack"] = None
    params = select_feed(session, ITEM, row, PLATE, OUTLET)
    assert params["intake"][:2] == [11.5, 10.5]
    row["packets"][0]["ack"] = None
    assert select_feed(session, ITEM, row, PLATE, OUTLET) is None


@pytest.mark.parametrize("index, change", [
    (0, {"reads": {"belt_contents": "error"}}), (0, {"found": False}), (1, {"deconstructing": True}), (0, {"direction": 0}), (1, {"direction": 12}),
    (0, {"unit": True}), (1, {"unit": 0}), (1, {"unit": 11}), (0, {"belt_contents": [{"name": "iron-plate"}]}),
])
def test_both_belts_need_distinct_installed_identities_and_exact_headings(world, index, change):
    world.belts[index].update(change)
    assert select_feed(world.session, ITEM, world.row, PLATE, OUTLET) is None
