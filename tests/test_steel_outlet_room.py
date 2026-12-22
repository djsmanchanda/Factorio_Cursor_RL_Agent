# Path: tests/test_steel_outlet_room.py | Purpose: Keep room for steel furnaces at iron outlets, and fetch raw stone from rocks.
import json
import math
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, foundation_plate_trunks as trunks, live_base, raw_stone, science_feedstocks
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners.plan_validation import actions, entity_footprint_tiles
from planners.transport_occupancy import Occupant, RouteOccupancy
from tests.test_foundation_plate_trunk_replay import EPISODE, FORCE, SURFACE, _ensure, world  # noqa: F401

pytestmark = pytest.mark.deterministic
ITEM, ENGINE, RAIL = "iron-plate", "engine-unit/steel-plate", "rail/steel-plate"
ON = OperationSessionConfig(compact_science_rows=True, steel_outlet_room=True)
OFF = OperationSessionConfig(compact_science_rows=True)


@pytest.fixture
def trunk(world, monkeypatch):  # noqa: F811
    """An iron foundation whose trunk head stands at (53, 12), with obstacles the test adds."""
    world.foundation(ITEM, (0, 0), owned=True)
    world.blocks = set()

    def survey(*_):
        placed = [Occupant("live_entity", entity_footprint_tiles(a), name=a["entity"], direction=a.get("direction"))
                  for a in world.placed.values()]
        stones = [Occupant("live_entity", frozenset({t}), name="stone-wall") for t in sorted(world.blocks)]
        return SimpleNamespace(occupancy=RouteOccupancy((*placed, *stones)))

    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", survey)
    monkeypatch.setattr(science_feedstocks, "_has_source_power_site", lambda *_, **__: True)
    world.rows = lambda: trunks._load(trunks._path(world.bridge, SURFACE, FORCE), EPISODE)[ITEM]
    world.reserved = lambda **kw: trunks.reserved_branch_tiles(world.bridge, SURFACE, FORCE, **kw)
    return world


def _cell(port, side):
    cell, pole = science_feedstocks.outlet_smelter(port, side)
    return {t for a in cell for t in entity_footprint_tiles(a)}, tuple(map(math.floor, pole))


def _endpoint(world, consumer, rate=0.5):  # noqa: F811
    for _ in range(6):
        try:
            return trunks.endpoint(world.client, world.bridge, SURFACE, FORCE, ITEM, consumer, rate=rate)
        except trunks.WorkStateSignal as error:
            assert error.code == "science_source_construction", error
    pytest.fail("trunk never finished")


def test_a_steel_outlet_keeps_land_that_its_own_furnace_may_use(trunk):
    with use_session_config(ON):
        port = _endpoint(trunk, ENGINE)
        entry = trunk.rows()["consumer_ports"][ENGINE]
        assert type(entry["smelter_side"]) is int  # A float side makes the whole ledger unreadable.
        cell, pole = _cell(port, entry["smelter_side"])
        assert cell | {pole} <= trunk.reserved()
        assert not cell & trunk.reserved(own={ENGINE})
        # A pole line may use the pole spot; it powers the furnace from there.
        assert pole not in trunk.reserved(poles=False) and cell <= trunk.reserved(poles=False)
        # The siting code itself accepts the kept land.
        parents = {ITEM: {"foundation": True, "item": ITEM, "consumer": ENGINE, "endpoint": list(port)}}
        kept = science_feedstocks._foundation_branch_reservations(trunk.bridge, parents)
        got = science_feedstocks._choose_manifest(trunk.client, "steel-plate", "engine-unit", (0, 0), parents, kept)
        assert {t for a in science_feedstocks._site_placements(got) for t in entity_footprint_tiles(a)} == cell
        # Another steel source plans around it.
        other = {ITEM: {**parents[ITEM], "consumer": RAIL}}
        assert cell <= science_feedstocks._foundation_branch_reservations(trunk.bridge, other).keys()


def test_a_blocked_side_or_stretch_moves_the_outlet(trunk):
    with use_session_config(ON):
        # A wall five tiles south leaves only the north side.
        trunk.blocks = {(x, 17) for x in range(40, 90)}
        north = _endpoint(trunk, ENGINE)
        assert north[2] == "north"
        # With both sides walled for a stretch, the trunk runs on until one side opens.
        trunk.blocks |= {(x, 6) for x in range(40, 68)}
        moved = _endpoint(trunk, RAIL)
        entry = trunk.rows()["consumer_ports"][RAIL]
        assert moved[2] == "north" and entry["trunk_gap"] > 0 and entry["surface_gap"]
        cell, pole = _cell(moved, entry["smelter_side"])
        assert not (cell | {pole}) & trunk.blocks
        # Later branches join on and the saved ledger stays readable.
        assert _endpoint(trunk, "electronic-circuit")
        trunks._verify_row(SimpleNamespace(recipe=ITEM, origin=[0, 0], variant="basic", vertical_mirror=False,
                                           furnace_count=6), trunk.rows())


def test_no_room_falls_back_and_other_outlets_are_untouched(trunk):
    trunk.blocks = {(x, y) for x in range(40, 90) for y in (6, 17)}
    log = []
    with use_session_config(ON):
        row = trunks._new_row(SimpleNamespace(recipe=ITEM, origin=[0, 0], variant="basic", vertical_mirror=False,
                                              furnace_count=6), "transport-belt")
        got = trunks._new_port(trunk.client, trunk.bridge, SURFACE, FORCE, row, ITEM, ENGINE, log.append)
        assert "smelter_side" not in got and "no outlet with room" in log[0]
        assert got == trunks._direct_port(trunk.client, trunk.bridge, SURFACE, FORCE, row)
        trunk.blocks = set()
        assert "smelter_side" not in trunks._new_port(trunk.client, trunk.bridge, SURFACE, FORCE, row, ITEM, "pipe", log.append)
    with use_session_config(OFF):
        assert "smelter_side" not in trunks._new_port(trunk.client, trunk.bridge, SURFACE, FORCE, row, ITEM, ENGINE, log.append)
    assert len(log) == 1


def test_the_strip_ahead_of_the_trunk_stays_open_only_with_the_lever(trunk):
    with use_session_config(ON):
        _endpoint(trunk, "pipe")
        x, y, _ = trunk.rows()["consumer_ports"]["pipe"]["trunk_continuation"]
        lane = {(math.floor(x) + n, math.floor(y) + s) for n in range(1, 17) for s in (-1, 0, 1)}
        assert lane <= trunk.reserved()
    with use_session_config(OFF):
        assert not lane <= trunk.reserved()


@pytest.mark.parametrize("side", (0, 2, 1.0, True, "1"))
def test_a_damaged_side_is_refused(trunk, side):
    with use_session_config(ON):
        _endpoint(trunk, ENGINE)
        row = trunk.rows()
        row["consumer_ports"][ENGINE]["smelter_side"] = side
        with pytest.raises(ValueError):
            trunks._verify_row(SimpleNamespace(recipe=ITEM, origin=[0, 0], variant="basic", vertical_mirror=False,
                                               furnace_count=6), row)


@pytest.mark.parametrize("ordered", ([[-9.5, 40.2], [3.0, 60.0]], {}))
def test_rocks_are_ordered_once_and_reported(monkeypatch, ordered):
    sent, log = [], []
    monkeypatch.setattr(live_base, "run_silent_command",
                        lambda _c, lua: sent.append(lua) or json.dumps({"pending": 57, "ordered": ordered, "rocks": 9}))
    assert raw_stone.mine_rocks(object(), SURFACE, FORCE, 5, (0, 0), log.append) == 57
    assert '\\"amount\\": 50' in sent[0] or '"amount": 50' in sent[0]
    assert "\n" not in sent[0] and bool(log) == bool(ordered)


@pytest.mark.parametrize("lever, raw, calls", ((True, {"stone": 5}, 1), (True, {"coal": 1}, 0), (False, {"stone": 5}, 0)))
def test_a_refused_boiler_sends_robots_for_stone(monkeypatch, lever, raw, calls):
    got = []
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *_: [])
    monkeypatch.setattr(ab, "_absent_raw_loan_inputs", lambda *_: dict(raw))
    monkeypatch.setattr(raw_stone, "mine_rocks", lambda *a: got.append(a[3]) or 57)
    client = SimpleNamespace(command=lambda _: "")
    with use_session_config(OperationSessionConfig(exhausted_loan_restore=True, raw_stone_from_rocks=lever)):
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as refused:
            ab._start_bootstrap_loan(client, SimpleNamespace(), SURFACE, FORCE, "boiler", 1, (0, 0), lambda _: None)
    # The refusal keeps its code and inputs, so the menu still waits for stock instead of retrying.
    assert refused.value.code == "loan_raw_input_unavailable" and refused.value.details["raw_inputs"] == raw
    assert len(got) == calls and refused.value.details.get("raw_inputs_coming") == ({"stone": 57} if calls else None)
