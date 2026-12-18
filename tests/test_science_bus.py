# Path: tests/test_science_bus.py | Purpose: Check physical science from catalog arithmetic through bot construction and earned MP4.
import base64
from copy import deepcopy
import json
from pathlib import Path
import re
import shutil
import zlib

import pytest

from orchestrator.science_bus import science_bus
from planners.plan_validation import actions
from planners.recipe_data import LINE_RECIPES, MACHINE_CAPABILITIES, MACHINE_SPEEDS
from planners.research_labs import PACK_LANES
from tests.support.science_factory import native_science, physical_factory
from tools.plan_science_bus import blueprint_string, from_catalog

pytestmark = pytest.mark.deterministic
FIXTURES = Path(__file__).parent / "fixtures"
PACKS = dict.fromkeys(PACK_LANES, 1)


@pytest.fixture
def catalog():
    tables = (LINE_RECIPES, MACHINE_CAPABILITIES, MACHINE_SPEEDS)
    snapshots = deepcopy(tables)
    try:
        yield json.loads((FIXTURES / "player_recipe_catalog.json").read_text())
    finally:
        for table, snapshot in zip(tables, snapshots, strict=True):
            table.clear()
            table.update(snapshot)


@pytest.mark.slow
@pytest.mark.integration
@pytest.mark.lua
@pytest.mark.skipif(shutil.which("factorio") is None, reason="needs Factorio 2.1 with Space Age")
def test_blueprint_earns_mp4_from_mined_materials(tmp_path, catalog):
    bus = from_catalog(catalog, PACKS, rate=.1, labs=5)
    design = physical_factory(bus)
    assert not PACKS.keys() & design["bill"].keys()
    output = native_science(tmp_path, FIXTURES / "science_bus.lua", design, 1620001)
    sample = json.loads(output.split("SCIENCE 108000 ")[1].splitlines()[0])
    assert sample["ghosts"] == 0 and sample["progress"] > 0
    assert set(sample["used"]) == PACKS.keys()
    assert all(sample["made"][p] >= sample["used"][p] > 0 for p in PACKS)
    # Factorio increments the infinite tech level after completing the queued level four.
    assert re.search(r"EARNED [1-9]\d* mining-productivity-3 5 false", output)


def test_shared_rows_round_once_and_export_connected_power(catalog):
    bus = from_catalog(catalog, PACKS, rate=.1, labs=5)
    assert bus.demand["rail"] == pytest.approx(1)
    assert bus.demand["advanced-circuit"] == pytest.approx(.1 * (3/2 + 10/3))
    assert bus.machines["advanced-circuit"] == 6
    assert bus.machines["steel-plate"] == 8
    assert bus.demand["iron-ore"] == pytest.approx(7.2)
    assert set(bus.inlets) == {"iron-ore", "copper-ore", "stone", "plastic-bar", "sulfur"}
    assert all(a["action_type"] == "place_ghost" and "chest" not in a["entity"] for a in actions(bus.plan))
    encoded = blueprint_string(bus)
    data = json.loads(zlib.decompress(base64.b64decode(encoded[1:])))["blueprint"]
    assert len(data["entities"]) == sum(bus.bill.values())
    assert sum(e.get("type") == "input" for e in data["entities"]) * 2 == bus.bill["underground-belt"]
    assert len(data["wires"]) + 1 == bus.bill["medium-electric-pole"]


def test_partial_research_can_start_at_existing_plate_belts(catalog):
    packs = {"automation-science-pack": 2, "logistic-science-pack": 1}
    plan = from_catalog(catalog, packs, rate=.1, labs=2, origin=(-85, 120), smelt=False)
    assert set(plan.inlets) == {"iron-plate", "copper-plate"}
    assert plan.machines["automation-science-pack"] == 2
    for x, y in plan.inlets.values():
        start = next(a for a in actions(plan.plan) if a["position"] == {"x": x, "y": y})
        assert start["direction"] == "south" and y == 114.5
    assert not set(plan.machines).intersection({"chemical-science-pack", "production-science-pack"})
    assert blueprint_string(plan).startswith("0")


def test_fail_before_export_on_locked_drifted_or_overloaded_row(catalog):
    recipe = next(r for r in catalog["recipes"] if r["name"] == "rail")
    recipe["enabled"] = False
    with pytest.raises(ValueError, match="locked.*rail"):
        from_catalog(catalog, PACKS, rate=.1, labs=5)
    recipe["enabled"] = True
    recipe = next(r for r in catalog["recipes"] if r["name"] == "iron-plate")
    recipe["products"][0]["amount"] += 1
    with pytest.raises(ValueError, match="drift.*iron-plate"):
        from_catalog(catalog, PACKS, rate=.1, labs=5)
    with pytest.raises(ValueError, match="iron-plate.*above one belt lane"):
        science_bus(PACKS, rate=.11, labs=5)
    for invalid in ({'rate': float('nan')}, {'origin': [0]}, {'labs': 0}, {'smelt': 1}):
        with pytest.raises(ValueError):
            science_bus(PACKS, **{"rate": .1, "labs": 5, **invalid})


def test_purple_priority_reorders_dependencies_without_changing_demand(catalog):
    purple = "production-science-pack"
    base = from_catalog(catalog, PACKS, rate=.1, labs=5)
    first = from_catalog(catalog, PACKS, rate=.1, labs=5, priority_pack=purple, belt="fast-transport-belt")
    assert first.machines == base.machines
    assert first.demand == pytest.approx(base.demand)
    assert next(item for item in first.machines if item in PACKS) == purple
    assert list(first.machines).index("rail") < list(first.machines).index(purple)
    assert sum(first.bill.values()) < sum(base.bill.values())
    encoded = json.loads(zlib.decompress(base64.b64decode(blueprint_string(first)[1:])))["blueprint"]
    entities = encoded["entities"]
    assert any(e.get("recipe") == "transport-belt" for e in entities)  # Green still wants yellow belts.
    for item in ("transport-belt", "underground-belt", "splitter"):
        assert item not in first.bill
        assert sum(e["name"] == "fast-" + item for e in entities) == first.bill["fast-" + item] > 0


def test_priority_requires_a_requested_pack_and_available_transport(catalog):
    with pytest.raises(ValueError, match="priority pack"):
        science_bus({"automation-science-pack": 1}, rate=.1, labs=1, priority_pack="production-science-pack")
    next(r for r in catalog["recipes"] if r["name"] == "fast-splitter")["enabled"] = False
    with pytest.raises(ValueError, match="fast-splitter"):
        from_catalog(catalog, PACKS, rate=.1, labs=5, belt="fast-transport-belt")
