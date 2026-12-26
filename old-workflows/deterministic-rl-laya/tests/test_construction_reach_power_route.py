# Path: tests/test_construction_reach_power_route.py | Purpose: a prestaged port's power route keeps new relays inside the built port's construction reach.
import math

import pytest

from orchestrator import construction_coverage as cc

pytestmark = pytest.mark.deterministic

PORT = (75.0, -83.0)
ANCHOR = (122.5, -95.5)
NEW_PORT = (112.0, -64.0)
RADIUS, SQUARE = cc._ROBOPORT_SERVICE_AREAS["construction"]


def _box(margin=20.0):
    return ((min(ANCHOR[0], NEW_PORT[0]) - margin, min(ANCHOR[1], NEW_PORT[1]) - margin),
            (max(ANCHOR[0], NEW_PORT[0]) + margin, max(ANCHOR[1], NEW_PORT[1]) + margin))


def _inside(point):
    return cc.service_distance(PORT, point, square=SQUARE) <= RADIUS


def test_w7_hop_tile_is_outside_and_route_detours_inside_reach():
    outside = cc._outside_construction_reach_tiles((PORT, RADIUS, SQUARE), *_box())
    assert (130, -96) in outside  # W7 d876/d923 relay at (130.5,-95.5)
    blocked = outside - {(math.floor(ANCHOR[0]), math.floor(ANCHOR[1]))}
    hops = cc._searched_bridge_hops(ANCHOR, NEW_PORT, 9.0, blocked)
    assert hops and all(_inside(hop) for hop in hops)
    chain = [ANCHOR, *hops, NEW_PORT]
    assert all(math.dist(a, b) <= 9.0 for a, b in zip(chain, chain[1:]))


def test_normal_route_inside_reach_is_unchanged():
    start, end = (80.5, -80.5), (100.5, -80.5)
    outside = cc._outside_construction_reach_tiles((PORT, RADIUS, SQUARE), (60, -100), (120, -60))
    assert cc._searched_bridge_hops(start, end, 9.0, outside - {(80, -81)}) == \
        cc._searched_bridge_hops(start, end, 9.0, set())


def test_no_legal_detour_defers_with_value_error():
    # Reach so small that no relay between anchor and port fits inside it.
    outside = cc._outside_construction_reach_tiles(((122.5, -95.5), 3.0, SQUARE), *_box())
    with pytest.raises(ValueError):
        cc._searched_bridge_hops(ANCHOR, NEW_PORT, 9.0, outside - {(122, -96)})


@pytest.mark.parametrize("radius", [float("nan"), float("inf"), 0.0, None])
def test_unknown_coverage_blocks_every_tile(radius):
    box_min, box_max = (0.0, 0.0), (4.0, 4.0)
    outside = cc._outside_construction_reach_tiles(((2.0, 2.0), radius, SQUARE), box_min, box_max)
    assert outside == {(x, y) for x in range(5) for y in range(5)}

@pytest.mark.parametrize("square", [True, False])
def test_detours_can_cross_overlapping_built_construction_areas(square):
    ports = [(0.0, 0.0), (9.0, 3.0), (6.0, -7.0), (1000, 0)]
    outside = cc._outside_construction_reach_tiles(
        (ports[0], 8, square), (-12, -12), (20, 20), other_ports=ports[1:])
    assert outside == {(x, y) for x in range(-12, 21) for y in range(-12, 21)
                       if all(cc.service_distance(p, (x + .5, y + .5), square=square) > 7 for p in ports)}
