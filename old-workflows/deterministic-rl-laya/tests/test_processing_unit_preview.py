# Path: tests/test_processing_unit_preview.py | Purpose: Validate the offline post-MP4 row and its reserved direct inlets.
from collections import Counter

import pytest

from orchestrator.material_reservations import plan_material_bill
from orchestrator.processing_unit_preview import preview_processing_units
from planners.plan_validation import actions

pytestmark = pytest.mark.deterministic


@pytest.mark.parametrize("x,y", [(0, 0), (-37, 117)])
def test_acid_connection_and_bootstrap_without_sandbox_entities(x, y):
    preview = preview_processing_units((x, y), network_ports=[(x + 8, y + 7)])
    startup = preview["startup"]
    bill = plan_material_bill(startup)
    assert bill["assembling-machine-2"] == 6
    assert bill["requester-chest"] == 4 and bill["passive-provider-chest"] == 1
    assert not {"infinity-chest", "electric-energy-interface", "chemical-plant"} & bill.keys()
    assert {a["recipe"] for a in actions(startup) if "recipe" in a} == {"processing-unit"}
    requests = Counter()
    for a in actions(startup):
        if "logistic_request" in a:
            request = a["logistic_request"]
            requests[request["name"]] += request["count"]
    assert requests == {"electronic-circuit": 240, "advanced-circuit": 24}
    link = startup["phases"][-1]["actions"]
    assert [(a["position"]["x"], a["position"]["y"]) for a in link] == [
        (x - .5, y + dy + .5) for dy in range(9, 12)]
    rates = preview["per_second"]
    assert rates["output"] * 60 == 27
    assert rates["inputs"] == {"sulfuric-acid": 2.25, "electronic-circuit": 9, "advanced-circuit": .9}
    assert rates["acid_inputs"] == pytest.approx({"water": 4.5, "sulfur": .225, "iron-plate": .045})


def test_direct_feeds_keep_the_requester_lanes_and_the_fast_trunk():
    preview = preview_processing_units((0, 0), network_ports=[(8, 7)])
    green, red = preview["direct"]["phases"]
    trunk = [a for a in actions(preview["startup"]) if a["entity"] == "fast-transport-belt"]
    west = min(a["position"]["x"] for a in trunk)
    junction = green["actions"][1]["position"]
    assert junction == {"x": west - 1, "y": 14.5}
    assert all(a["direction"] == "east" and a["position"]["y"] == 14.5 for a in trunk)
    for phase, dy, direction, tier in [(green, 1, "north", "fast-transport-belt"), (red, -1, "south", "transport-belt")]:
        for step, a in enumerate(reversed(phase["actions"][-2:]), 1):
            assert a["entity"] == tier and a["direction"] == direction
            assert a["position"] == {"x": west - 1, "y": 14.5 + step * dy}


def test_future_inlet_or_unserved_output_disqualifies_site():
    with pytest.raises(ValueError, match="occupied"):
        preview_processing_units((0, 0), network_ports=[(8, 7)], blocked_tiles={(-5, 12)})
    with pytest.raises(ValueError, match="passive-provider-chest"):
        preview_processing_units((0, 0), network_ports=[(-6, 7)])
    with pytest.raises(ValueError, match="requester-chest"):
        preview_processing_units((0, 0), network_ports=[(23, 7)])
