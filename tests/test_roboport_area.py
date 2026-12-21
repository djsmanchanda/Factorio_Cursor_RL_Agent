# Path: tests/test_roboport_area.py | Purpose: Verify scarce port reuse, square overlap and reachable first-hop placement.
from dataclasses import replace
import math
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from orchestrator import construction_coverage as coverage, live_base, roboport_placement as placement, stage_chemical
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners.infrastructure_geometry import footprint_tile_indices
from training.laya_clean_runner import ROOT
from training.laya_variants import apply, load_variant

pytestmark = pytest.mark.deterministic
AREA = OperationSessionConfig(roboport_area_planning=True)
PORT = (-152, -91)
CORNER = (-105.5, -61.5)  # Modular 206164, advanced-circuit plastic feed at decision 674.


def test_area_variant_is_one_factor():
    variants = ROOT / "docs/rl/laya_variants"
    base, rules, runtime = apply(load_variant(variants / "ops-purple-w6-direct.json"))
    test, policy, clock = apply(load_variant(variants / "ops-roboport-area.json"))
    assert not base.ops_roboport_area_planning
    assert (test, policy, clock) == (replace(base, ops_roboport_area_planning=True, catalog=test.catalog), rules, runtime)
    assert (ROOT / base.catalog).read_bytes() == (ROOT / test.catalog).read_bytes()


def test_overlap_counts_a_shared_strip_once():
    assert placement.overlap_area((0, 0), [(25, 0), (0, 25)], 25) == 1875
    assert placement._new_area((0, 0), [(25, 0), (25, 0)], 25) == 1250
    assert placement._new_area((0, 0), [(110, 0)], 55) == 12100
    assert placement._new_area((0, 0), [(0, 0)], 55) == 0


@pytest.mark.parametrize("enabled,reply,extend", [(True, "1", False), (False, "1", True), (True, "0", True)])
def test_native_corner_before_funding_bridge(monkeypatch, enabled, reply, extend):
    ports = [PORT]
    probes, requests = [], []
    client = SimpleNamespace(command=lambda text: probes.append(text) or reply)
    monkeypatch.setattr(live_base, "roboport_positions", lambda *a: ports)

    def add_port(c, b, s, f, target, emit, **kw):
        requests.append((target, kw["pending_positions"]))
        ports.append((-120, -71))
        return True

    monkeypatch.setattr(stage_chemical, "extend_roboport_coverage", add_port)
    actions = [dict(position=dict(x=x, y=y)) for x, y in [PORT, CORNER, CORNER]]
    with use_session_config(OperationSessionConfig(roboport_area_planning=enabled)):
        added = stage_chemical._ensure_plan_construction_coverage(
            client, None, "nauvis", "player", {"phases": [{"actions": actions}]},
            lambda _: None, reserved_tiles={(1, 1)})
    assert added == extend
    assert requests == ([(CORNER, [CORNER])] if extend else [])
    assert len(probes) == int(enabled)


def test_incomplete_survey_cannot_clear_a_batch():
    client = SimpleNamespace(command=lambda _: "1")
    with pytest.raises(live_base.TelemetryError):
        live_base.confirmed_construction_positions(client, "nauvis", "player", [PORT, CORNER])


@pytest.mark.skipif(not shutil.which("lua"), reason="Lua unavailable")
def test_actual_probe_requires_native_service_and_matching_powered_port():
    def command(text):
        lua = """
local network={network_id=9}
local port={position={x=-152,y=-91},energy=5,logistic_network=network,prototype={construction_radius=55}}
local surface={
  find_entities_filtered=function(q) assert(q.name=='roboport' and q.force==42) return {port} end,
  find_logistic_networks_by_construction_area=function(p,f)
    assert(f==42)
    port.energy=p[1]==-104 and 0 or 5
    if p[1]==-103 then return {} end
    if p[1]==-102 then return {{network_id=8}} end
    return {network}
  end
}
game={surfaces={nauvis=surface},forces={player=42}}
rcon={print=print}
"""
        return subprocess.check_output(["lua", "-"], text=True, input=lua + text.removeprefix("/sc "))

    points = [CORNER, (-104, -61), (-103, -61), (-102, -61), (-96, -61)]
    assert live_base.confirmed_construction_positions(SimpleNamespace(command=command), "nauvis", "player",
                                                       points * 22) == {CORNER}


@pytest.fixture
def empty(monkeypatch):
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *a, **kw: set())
    monkeypatch.setattr(live_base, "area_clear", lambda *a, **kw: True)


def choose(first, target, pending, *, ports=((0, 0),), reserve=(), allowed=None, logistic=False, ghosts=()):
    return placement.improve_first_hop(
        None, "nauvis", (0, 0), target, first, pending=pending, ports=ports,
        service_radius=25 if logistic else 55, service_square=logistic, link_distance=46,
        reserved_tiles=set(reserve), site_ok=allowed, port_ghosts=ghosts,
    )


def test_pending_work_breaks_equal_overlap_ties(empty):
    target = (60, 0)
    other = (35, 78)
    p, = choose([(42, 0)], target, [target, other], allowed=lambda p: p in {(32, 33), (32, -33)})
    assert math.dist(p, (0, 0)) <= 46 and math.dist(p, target) <= 55
    assert max(abs(p[i] - other[i]) for i in (0, 1)) <= 55
    assert p != (42, 0)


def test_less_overlap_beats_more_pending_work(empty):
    first, alternative = (42, 0), (32, 33)
    target, optional = (60, 0), (80, -50)
    assert math.dist(first, optional) > 55  # Inside the service square near a corner.
    assert coverage.service_distance(first, optional, square=True) <= 55
    assert coverage.service_distance(alternative, optional, square=True) > 55
    assert choose([first], target, [optional], allowed=lambda p: p == alternative) == [alternative]


def test_pending_port_breaks_overlap_tie_without_granting_service(empty):
    sites = {(32, -33), (32, 33)}
    # The ghost could serve the target once built. Its side also serves extra work.
    assert choose([(42, 0)], (60, 0), [(35, -78)], allowed=sites.__contains__,
                  ghosts=[(45, -40)]) == [(32, 33)]


def test_shortcut_cannot_increase_overlap_with_a_neighbour(empty):
    chain = [(42, -8), (84, 0)]
    ports = [(0, 0), (42, 40)]
    shortcut = (45, 0)
    assert placement.logistics_overlap(shortcut, ports) > placement.logistics_overlap(chain[0], ports)
    assert choose(chain, (100, 0), [], ports=ports, allowed=lambda p: p == shortcut) == chain


def test_logistic_area_avoids_existing_neighbour_and_reservations(empty):
    ports = [(0, 0), (40, 35)]
    p, = choose([(41, 0)], (43, 0), [], ports=ports, logistic=True)
    assert placement._new_area(p, ports, 25) > placement._new_area((41, 0), ports, 25)
    assert max(abs(p[0] - 43), abs(p[1])) <= 25 and math.hypot(*p) <= 46
    reserve = footprint_tile_indices(p, 4)
    q, = choose([(41, 0)], (43, 0), [], ports=ports, logistic=True, reserve=reserve)
    assert not footprint_tile_indices(q, 4) & reserve


def test_retain_legal_chain_when_candidates_fail_and_keep_next_link(empty, monkeypatch):
    chain = [(42, 0), (84, 0)]
    target = (130, 0)
    p, q = choose(chain, target, [(35, 70)])
    assert q == chain[1] and math.dist(p, q) <= 46 and math.hypot(*p) <= 46
    assert choose(chain, target, [], allowed=lambda _: False) == chain
    checks = []
    monkeypatch.setattr(live_base, "area_clear", lambda *a, **kw: checks.append(kw) or False)
    assert choose([(42, 0)], (60, 0), []) == [(42, 0)]
    assert len(checks) == 8 and all(k["avoid_resources"] for k in checks)


def test_one_hop_replaces_two_when_an_edge_site_covers_the_target(empty):
    target = (100, 0)
    before = coverage.roboport_chain((0, 0), target, 55)
    assert len(before) == 2
    p, = choose(before, target, [target])
    assert math.dist((0, 0), p) <= 46 and math.dist(p, target) <= 55


def test_area_selection_reaches_funding_gate_without_bypassing_reservations(monkeypatch, wide_map):
    target, other = (60, 0), (35, 78)
    client = SimpleNamespace(command=lambda _: pytest.fail("unexpected probe"))
    bridge = SimpleNamespace(operation_invocations=SimpleNamespace(capturing_submissions=True))
    blocked = {(50, 50)}
    captured, messages = [], []

    def funding(c, s, f, plan, owner, emit):
        assert owner == "roboport_bridge"
        action, = plan["phases"][0]["actions"]
        captured.append((action["position"]["x"], action["position"]["y"]))
        raise coverage.MaterialShortage(owner, {"roboport": 1}, {})

    monkeypatch.setattr(coverage, "assert_affordable", funding)
    with use_session_config(AREA), pytest.raises(coverage.MaterialShortage):
        coverage.extend_roboport_coverage(client, bridge, "nauvis", "player", target, messages.append,
                                           pending_positions=[target, other], reserved_tiles=blocked)
    assert any("overlap" in msg and "of 12100 square tiles" in msg for msg in messages)
    point, = captured
    assert not wide_map and not footprint_tile_indices(point, 4) & blocked
    assert math.dist(point, target) <= 55
    first, = coverage.roboport_chain((0, 0), target, 55)
    assert placement._new_area(point, [(0, 0)], 55) > placement._new_area(first, [(0, 0)], 55)


@pytest.fixture
def wide_map(monkeypatch, empty):
    """Powered source at the origin. Capture the real power router's and port planner's orders."""
    from orchestrator import autonomous_builder, research_operations

    monkeypatch.setattr(research_operations, "owned_lab_reservation_tiles", lambda *_: set())
    monkeypatch.setattr(coverage, "_oil_reservation_tiles", lambda *_: set())
    monkeypatch.setattr(coverage, "_district_claim_tiles", lambda *_: set())
    monkeypatch.setattr(coverage, "_district_claims", lambda *_: {})
    monkeypatch.setattr(coverage, "_repair_existing_roboport_power", lambda *a, **kw: ())
    monkeypatch.setattr(coverage, "_observe_coverage_frontier", lambda *_: None)
    monkeypatch.setattr(coverage, "_PENDING_POWER_BRIDGES", {})
    monkeypatch.setattr(coverage, "_await_bot_built_infrastructure", lambda *a, **kw: None)
    monkeypatch.setattr(coverage, "_await_built_status", lambda *a, **kw: "working")
    monkeypatch.setattr(coverage.resource_patches, "box_has_reserved_patch", lambda *a, **kw: True)
    monkeypatch.setattr(autonomous_builder, "_top_up_solar_generation", lambda *a, **kw: None)
    monkeypatch.setattr(live_base, "nearest_roboport", lambda *_: (0, 0))
    monkeypatch.setattr(live_base, "roboport_positions", lambda *_: [(0, 0)])
    monkeypatch.setattr(live_base, "roboport_ghost_positions", lambda *_: [])
    monkeypatch.setattr(live_base, "entity_status_name", lambda *_: "working")
    monkeypatch.setattr(live_base, "entity_at", lambda *_: None)
    monkeypatch.setattr(live_base, "pole_network_id", lambda *_: None)
    monkeypatch.setattr(live_base, "nearest_powered_pole", lambda *a, **kw: ((3.5, 0.5), "medium-electric-pole"))
    monkeypatch.setattr(live_base, "network_generation_kw", lambda *_: 100000)
    monkeypatch.setattr(live_base, "transferable_items", lambda *_: {"medium-electric-pole": 20})
    actions = []

    def capture(client, bridge, surface, plan, owner, emit, **kw):
        if owner == "power_bridge":
            assert kw["require_funded"]
        actions.extend(plan["phases"][0]["actions"])

    monkeypatch.setattr(coverage, "_submit", capture)
    return actions


def _extend_corner(target=(101, 101), purpose="construction"):
    with use_session_config(AREA):
        return coverage.extend_roboport_coverage(
            SimpleNamespace(command=lambda _: pytest.fail("unexpected probe")), SimpleNamespace(),
            "nauvis", "player", target, lambda _: None, purpose=purpose,
        )


def test_wide_hop_stages_medium_relays_before_port_and_verifies_target(monkeypatch, wide_map):
    monkeypatch.setattr(live_base, "confirmed_construction_positions", lambda *args: set(args[-1]))
    assert _extend_corner()
    *poles, port = wide_map
    assert port["entity"] == "roboport" and port["position"] == {"x": 50, "y": 50}
    assert all(a["action_type"] == "place_ghost" for a in wide_map)
    assert all(a["entity"] == "medium-electric-pole" for a in poles)
    points = [(p["position"]["x"], p["position"]["y"]) for p in poles]
    assert all(math.dist(a, b) <= 9 for a, b in zip([(3.5, 0.5), *points], points))
    assert all(max(abs(x), abs(y)) <= 54 for x, y in points)
    assert max(abs(v - 50) for v in points[-1]) < 5.5
    assert not any(footprint_tile_indices(p, 1) & footprint_tile_indices((50, 50), 4) for p in points)


def test_diagonal_port_ghost_defers_duplicate_and_unverified_coverage_waits(monkeypatch, wide_map):
    from orchestrator.autonomous_builder import ProductionPrerequisiteDeferred

    monkeypatch.setattr(live_base, "roboport_ghost_positions", lambda *_: [(50, 50)])
    with pytest.raises(ProductionPrerequisiteDeferred):
        _extend_corner()
    assert not wide_map
    monkeypatch.setattr(live_base, "roboport_ghost_positions", lambda *_: [(51, 50)])
    monkeypatch.setattr(live_base, "confirmed_construction_positions", lambda *_: set())
    with pytest.raises(ProductionPrerequisiteDeferred):
        _extend_corner()
    position = wide_map[-1]["position"]
    assert 46 <= position["x"] <= 50 and 46 <= position["y"] <= 50
    assert not footprint_tile_indices((position["x"], position["y"]), 4) & footprint_tile_indices((51, 50), 4)


def test_relocation_preserves_even_a_diagonal_neighbour(monkeypatch):
    from orchestrator import autonomous_builder as builder, research_operations

    monkeypatch.setattr(research_operations, "refinery_lab_reservation_tiles", lambda *_: set())
    monkeypatch.setattr(live_base, "roboport_positions", lambda *_: [(0, 0), (-10, 0), (50, 50)])
    monkeypatch.setattr(live_base, "area_clear", lambda *args: True)
    monkeypatch.setattr(builder, "extend_power", lambda *_: True)
    plans = []
    monkeypatch.setattr(builder, "_submit", lambda c, b, s, plan, *_: plans.append(plan))
    with use_session_config(AREA):
        builder._relocate_roboport_for_expansion(None, None, "nauvis", "player", (0, 0), set(), print)
    point = plans[0]["phases"][0]["actions"][0]["position"]
    assert point["x"] >= 0 and point["y"] >= 0


def test_logistic_link_reaches_edge_without_duplicating_supply_area(monkeypatch, wide_map):
    networks = []

    def survey(c, s, f, positions):
        networks.extend(positions)
        return ("7",)

    monkeypatch.setattr(live_base, "logistic_networks_covering", survey)
    assert _extend_corner((74, 74), purpose="logistic")
    assert wide_map[-1]["position"] == {"x": 50, "y": 50}
    assert networks == [(74, 74)]


def test_medium_pole_shortage_blocks_the_new_port(monkeypatch, wide_map):
    def refuse(client, bridge, surface, plan, owner, emit, **kw):
        assert owner == "power_bridge" and kw["require_funded"]
        bill = coverage._ghost_materials(plan)
        assert bill["medium-electric-pole"] > 1
        raise coverage.MaterialShortage(owner, bill, {})

    monkeypatch.setattr(coverage, "_submit", refuse)
    with pytest.raises(coverage.MaterialShortage):
        _extend_corner()


def test_logistic_overlap_counts_triple_coverage_and_beats_construction_area(empty):
    # Two existing 50x50 squares overlap in a 10x50 strip under the proposed port.
    assert placement.logistics_overlap((20, 0), [(0, 0), (40, 0)]) == (2500, 500)
    ports = [(0, 0)]
    # The diagonal adds more construction area, but duplicates 306 logistics tiles.
    assert placement._new_area((32, 33), ports, 55) > placement._new_area((50, 0), ports, 55)
    assert placement.logistics_overlap((50, 0), ports) == (0, 0)
    p, = placement.improve_first_hop(
        None, "nauvis", (0, 0), (80, 0), [(32, 33)], ports=ports, pending=[],
        service_radius=55, service_square=True, link_distance=50, link_square=True,
        reserved_tiles=set(), site_ok=lambda q: q == (50, 0),
    )
    assert p == (50, 0)


def test_shared_port_covers_both_ends_without_duplicate_supply(monkeypatch, wide_map):
    targets = [(101.5, -51.5), (101.5, 51.5)]
    monkeypatch.setattr(live_base, "confirmed_construction_positions", lambda *args: set(args[-1]))
    with use_session_config(AREA):
        assert coverage.extend_roboport_coverage(
            SimpleNamespace(command=lambda _: pytest.fail("unexpected probe")), SimpleNamespace(),
            "nauvis", "player", targets[0], lambda _: None, pending_positions=targets,
        )
    port, = [a for a in wide_map if a["entity"] == "roboport"]
    point = (port["position"]["x"], port["position"]["y"])
    assert all(coverage.service_distance(point, p, square=True) <= 55 for p in targets)
    assert placement.logistics_overlap(point, [(0, 0)]) == (0, 0)


def test_shared_site_can_use_another_anchor_only_on_the_same_network(monkeypatch, empty):
    ports = [(0, 0), (40, 0)]
    targets = {(60, 0), (130, 0)}

    def choose_site(network):
        monkeypatch.setattr(live_base, "logistic_networks_covering", lambda *args: ("1", network))
        return placement.shared_port_site(
            None, "nauvis", "player", ports[0], targets, ports=ports, port_ghosts=[],
            service_radius=55, link_distance=50, reserved_tiles=set(), site_ok=lambda p: True,
        )

    assert choose_site("2") is None
    assert choose_site(None) is None
    point, anchor = choose_site("1")
    assert anchor == ports[1] and 75 <= point[0] <= 90


def test_split_long_routes_on_actual_work_and_preserve_target():
    points = [(float(x), 0) for x in range(0, 251, 10)]
    for target in points:
        group = placement.coverage_group(points, target, 55)
        assert target in group and group <= set(points)
        assert max(group)[0] - min(group)[0] <= 110


def test_fluid_cell_prefers_an_existing_construction_square(monkeypatch):
    from orchestrator import science_feedstocks as sources

    monkeypatch.setattr(live_base, "roboport_positions", lambda *_: [(0, 0)])
    monkeypatch.setattr(live_base, "find_clear_areas", lambda *a, **kw: {0: (50, 47), 1: (46, 46)})
    with use_session_config(AREA):
        candidate = next(sources._fluid_cell_candidates(None, {"water": {"endpoint": (50, 50)}}))
    assert candidate == ((50.5, 50.5), "east")


def test_shared_port_does_not_duplicate_an_alternate_anchor_ghost(monkeypatch, wide_map):
    from orchestrator.autonomous_builder import ProductionPrerequisiteDeferred

    monkeypatch.setattr(live_base, "roboport_positions", lambda *_: [(0, 0), (0, 50)])
    monkeypatch.setattr(live_base, "roboport_ghost_positions", lambda *_: [(50, 60)])
    monkeypatch.setattr(live_base, "logistic_networks_covering", lambda *args: ("1",) * len(args[-1]))
    with use_session_config(AREA), pytest.raises(ProductionPrerequisiteDeferred) as wait:
        coverage.extend_roboport_coverage(
            SimpleNamespace(command=lambda _: None), SimpleNamespace(), "nauvis", "player",
            (70, 20), lambda _: None, pending_positions=[(70, 20), (90, 110)],
        )
    assert wait.value.details["wave"] == [[50, 60]]
    assert not wide_map


def _chest_action(entity, x, y, kind="place_ghost"):
    return dict(action_type=kind, entity=entity, position=dict(x=x, y=y))


def test_logistic_edges_share_one_port_and_one_power_route(monkeypatch, wide_map):
    targets = [(74.5, -24.5), (74.5, 24.5)]
    seen = []

    def survey(client, surface, force, positions):
        seen.append(list(positions))
        return tuple("7" if wide_map else None for p in positions)

    monkeypatch.setattr(live_base, "logistic_networks_covering", survey)
    plan = {"phases": [{"actions": [
        _chest_action("passive-provider-chest", *targets[0]),
        _chest_action("requester-chest", *targets[1]),
        _chest_action("steel-chest", 101.5, 51.5),
    ]}]}
    with use_session_config(AREA):
        assert coverage._stage_chest_coverage(
            SimpleNamespace(command=None), SimpleNamespace(), "nauvis", plan, print, coverage._new_logistic_chests(plan),
        )
    assert seen[0] == seen[-1] == targets
    *relays, port = wide_map
    assert relays and all(a["entity"] == "medium-electric-pole" for a in relays)
    assert port["entity"] == "roboport" and port["position"] == {"x": 50, "y": 0}


def test_logistic_edge_advances_toward_demand_and_shares_construction(empty):
    def site(other):
        point, _ = placement.shared_port_site(
            None, "nauvis", "player", (0, 0), {(30.5, 29.5)}, ports=[(0, 0)], port_ghosts=[],
            service_radius=25, link_distance=50, reserved_tiles=set(), site_ok=lambda p: True,
            construction_targets=other,
        )
        return point

    # Both edges avoid overlap. The east edge follows demand, unless a
    # different site can also build the distant machine in the same plan.
    assert site([]) == (50, 5)
    assert site([(0.5, 104.5)]) == (50, 50)


def test_stage_only_new_logistics_chests_with_snapped_positions_and_reservations(monkeypatch):
    captured = []
    monkeypatch.setattr(coverage, "ensure_logistic_coverage", lambda *a, **kw: captured.append((a, kw)))
    actions = [_chest_action(name, x, -1, "place_entity") for x, name in enumerate([
        "requester-chest", "active-provider-chest", "passive-provider-chest", "buffer-chest", "storage-chest",
    ])]
    actions += [_chest_action("requester-chest", 0.5, -0.5), _chest_action("steel-chest", 9.5, 1.5),
                _chest_action("requester-chest", 20, 20, "configure_entity"),
                _chest_action("storage-chest", 30, 30, "remove_entity")]
    plan = {"force": "ally", "phases": [{"actions": actions}]}
    coverage._stage_chest_coverage(None, None, "test", plan, print, coverage._new_logistic_chests(plan), {(8, 8)})
    (args, kw), = captured
    assert args[2:5] == ("test", "ally", [(x + 0.5, -0.5) for x in range(5)])
    assert kw["construction_targets"] == [(9.5, 1.5)]
    assert {(x, -1) for x in range(5)} | {(8, 8), (9, 1)} <= kw["reserved_tiles"]


@pytest.mark.parametrize("replies,code,staged", [
    (["[]"], "logistic_coverage_unknown", False),
    (["[false]", "[false]"], "logistic_coverage_wait", False),
    (['["7"]', "[false]"], "logistic_coverage_wait", True),
])
def test_submit_waits_for_native_chest_service_before_dispatch(monkeypatch, replies, code, staged):
    for fn in ("clear_plan_clutter", "relocate_obstructing_poles", "assert_affordable"):
        monkeypatch.setattr(coverage, fn, lambda *args, **kwargs: None)
    monkeypatch.setattr(coverage, "extend_roboport_coverage", lambda *args, **kwargs: False)
    plan = {"phases": [{"actions": [_chest_action("requester-chest", 25, 0)]}]}
    calls = []
    client = SimpleNamespace(command=lambda _: replies.pop(0))
    def stage():
        coverage._stage_chest_coverage(client, None, "nauvis", plan, print, coverage._new_logistic_chests(plan))
        calls.append("stage")

    with use_session_config(AREA), pytest.raises(coverage.StuckError) as caught:
        coverage._submit(client, SimpleNamespace(), "nauvis", plan, "test", print,
                         stage_coverage=stage if staged else None)
    assert (caught.value.state, caught.value.code) == ("coverage_wait", code)
    assert caught.value.details["positions"] == [(25.5, 0.5)]
    assert bool(calls) == staged and not replies


def test_mall_extension_uses_future_chest_columns_without_moving_existing_ports(monkeypatch, wide_map):
    from orchestrator import mall_builder

    reference = (0, 0)
    anchor = (40, 26)
    current = (32, 56)
    plan = mall_builder.paired_mall_cell_plan("inserter", reference, (current, "left"))
    reserved = mall_builder.compact_cell_reserved_tiles(plan, reference, current)
    monkeypatch.setattr(live_base, "nearest_roboport", lambda *_: anchor)
    monkeypatch.setattr(live_base, "roboport_positions", lambda *_: [anchor])
    monkeypatch.setattr(live_base, "nearest_powered_pole", lambda *a, **kw: ((29.5, 30.5), "medium-electric-pole"))
    monkeypatch.setattr(live_base, "logistic_networks_covering",
                        lambda *args: tuple("1" if wide_map else None for p in args[-1]))
    with use_session_config(AREA):
        chests = coverage._new_logistic_chests(plan)
        assert coverage._stage_chest_coverage(
            SimpleNamespace(command=None), SimpleNamespace(storage_reference=reference),
            "nauvis", plan, print, chests, reserved,
        )
    port, = [a for a in wide_map if a["entity"] == "roboport"]
    point = (port["position"]["x"], port["position"]["y"])
    assert point[1] == anchor[1] + 50 and placement.logistics_overlap(point, [anchor]) == (0, 0)
    assert not footprint_tile_indices(point, 4) & reserved
    future = mall_builder.planned_mall_chests(reference)
    assert {(58.5, 51.5), (36.5, 82.5), *chests} <= future
    assert all(coverage.service_distance(point, p, square=True) <= 25 for p in future if p[1] > 51)
    assert all((math.floor(x), math.floor(y)) not in footprint_tile_indices(point, 4) for x, y in future)


@pytest.mark.parametrize("chemical", [False, True])
def test_plan_staging_checks_chest_service_inside_construction_and_keeps_sibling_tiles(monkeypatch, chemical):
    from orchestrator import autonomous_builder

    stage = stage_chemical if chemical else autonomous_builder
    plan = {"phases": [{"actions": [_chest_action("buffer-chest", 35.5, 2.5)]}]}
    client = SimpleNamespace(command=None)
    calls = []
    monkeypatch.setattr(live_base, "roboport_positions", lambda *a: [(0, 0)])
    monkeypatch.setattr(live_base, "logistic_networks_covering", lambda *a: ("8" if calls else None,))
    monkeypatch.setattr(coverage, "extend_roboport_coverage", lambda *a, **kw: calls.append((a, kw)) or True)
    for enabled in (False, True):
        with use_session_config(OperationSessionConfig(roboport_area_planning=enabled)):
            added = stage._ensure_plan_construction_coverage(
                client, None, "test", "ally", plan, print, reserved_tiles={(43, 5)},
            )
        assert len(calls) == int(enabled)
        if chemical:
            assert added is enabled
    (args, kw), = calls
    assert args[3:5] == ("ally", (35.5, 2.5))
    assert {(43, 5), (35, 2)} <= kw["reserved_tiles"]
