# Path: tests/test_science_belt_budget.py | Purpose: Exercise bounded, owner-funded science belt alternatives offline.
import json
import math
from types import SimpleNamespace

import pytest

from orchestrator import belt_route_evidence, construction_coverage, live_base, operation_facts, research_operations
from orchestrator.material_reservations import plan_material_bill
from orchestrator.parts_mall import MaterialShortage
from orchestrator.session_config import OperationSessionConfig, use_session_config
from orchestrator.stage_transport import plan_new_belt_link
from planners import belt_bridge
from planners.plan_validation import entity_footprint_tiles, validate_build_plan
from planners.research_labs import belt_lab_grid, grid_pack_entrances, grid_transport_targets, lab_grid_site
from planners.transport_occupancy import Occupant, OccupantIdentity, RouteOccupancy

pytestmark = pytest.mark.deterministic


def survey(monkeypatch, blocked, reach=5):
    occupancy = RouteOccupancy((Occupant("terrain", frozenset(blocked)),))
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", lambda *_: SimpleNamespace(occupancy=occupancy))
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda *_: reach)


def row_link(*, end=8.5, phases=(), **kwargs):
    plan = {"surface": "nauvis", "force": "player", "phases": [
        {"name": "row", "actions": [belt_bridge._surface_action((0, 6), "transport-belt", "east")]}, *phases,
    ]}
    return plan_new_belt_link(None, "nauvis", source=(0.5, 0.5), source_heading="east",
                              destination=(end, 0.5), heading="east", owner="row-owner", reserved_plan=plan, **kwargs)


def test_detour_needs_free_surface_belts_after_packet_ghosts_and_holds(monkeypatch):
    survey(monkeypatch, {(4, 0), (10, 0)})
    feed = {"name": "feed_previous", "actions": [
        belt_bridge._surface_action((0, 8), "transport-belt", "east"),
        belt_bridge._underground_action((1, 8), "transport-belt", "east", "input"),
        belt_bridge._underground_action((4, 8), "transport-belt", "east", "output"),
    ]}
    claim = {"name": "other_claims", "actions": [belt_bridge._surface_action((4, 1), "transport-belt", "east")]}
    stock = {"transport-belt": 22, "underground-belt": 6}
    monkeypatch.setattr(live_base, "transferable_items", lambda *_: stock)
    monkeypatch.setattr(live_base, "pending_construction_items", lambda *_, **kw: {"transport-belt": 1})

    def preview(free, *, claimant):
        assert claimant == "row-owner"
        return {**free, "underground-belt": free["underground-belt"] - 2}

    ledger = SimpleNamespace(preview_allocatable_stock=preview)
    monkeypatch.setattr(construction_coverage, "active_material_ledger", lambda: ledger)
    searches = []
    original = belt_bridge.plan_belt_route

    def search(*args, occupancy, **kwargs):
        searches.append(occupancy)
        return original(*args, occupancy=occupancy, **kwargs)

    monkeypatch.setattr(belt_bridge, "plan_belt_route", search)
    events = []
    with use_session_config(OperationSessionConfig(science_belt_budget=True)), operation_facts.capture(events.append):
        route = row_link(end=16.5, phases=[feed, claim], reserved_tiles={(2, 1)})
        assert events[0]["selected"] and events[0]["preferred"]["underground-belt"] == 4
        assert events[0]["alternative"] == {"transport-belt": 19}
        assert len(searches) == 2 and searches[0] is searches[1]
        assert len(route) == 19 and all(a["entity"] == "transport-belt" for a in route)
        assert route[0]["direction"] == route[-1]["direction"] == "east"
        assert not {(4, 0), (10, 0), (4, 1), (2, 1)} & set().union(*(entity_footprint_tiles(a) for a in route))
        validate_build_plan({"phases": [feed, {"name": "feed_next", "actions": route}]})
        stock["transport-belt"] -= 1  # Enough total actions, but not enough surface belts.
        assert sum("underground_type" in a for a in row_link(end=16.5, phases=[feed, claim])) == 4


def test_default_unknown_or_sufficient_budget_preserves_original_crossing(monkeypatch):
    survey(monkeypatch, {(4, 0)})
    monkeypatch.setattr(construction_coverage, "_owner_construction_stock", lambda *_: pytest.fail("unexpected read"))
    preferred = row_link()
    with use_session_config(OperationSessionConfig()):
        assert row_link() == preferred
    with use_session_config(OperationSessionConfig(science_belt_budget=True)):
        for stock in (None, {"transport-belt": 100, "underground-belt": 2}):
            monkeypatch.setattr(construction_coverage, "_owner_construction_stock", lambda *_: stock)
            assert row_link() == preferred


def test_grid_extension_budgets_only_unplaced_belts_and_validates_the_complete_feed(monkeypatch):
    grid = lab_grid_site()
    red, green = "automation-science-pack", "logistic-science-pack"
    entrances = grid_pack_entrances(grid)
    x, y, heading = entrances[green]
    survey(monkeypatch, {(math.floor(x), math.floor(y) - 4)})
    sources = {red: list(entrances[red]), green: [x, y - 9, heading]}
    old = belt_lab_grid(grid, 1, [red])
    packet = {"id": "belt_research_labs_0", "sources": {red: sources[red]}, "count": 1, "plan": old}
    new = belt_lab_grid(grid, 1, sources)
    delta = plan_material_bill(new)["transport-belt"] - plan_material_bill(old)["transport-belt"]
    monkeypatch.setattr(research_operations, "_physical_pack_sources", lambda *_: sources)
    monkeypatch.setattr(research_operations, "_grid_external_reservations", lambda *_: set())
    monkeypatch.setattr(research_operations, "_check_lab_placement_space", lambda *_, **kw: None)
    monkeypatch.setattr(construction_coverage, "_owner_construction_stock", lambda *_: {"transport-belt": delta + 11})
    monkeypatch.setattr(live_base, "plan_construction_status", lambda *_: {"unplaced": {"transport-belt": delta}})
    with use_session_config(OperationSessionConfig(science_belt_budget=True)):
        result = research_operations._physical_grid_plan(
            SimpleNamespace(client=None), packet, grid, 1, {green: 1}, verified_sources={},
        )
    assert grid_transport_targets(result, grid)
    assert result["plan"]["phases"][-1]["name"] == "supply_" + green
    assert plan_material_bill(result["plan"]).get("underground-belt", 0) == 0


def test_required_tunnel_stays_within_reach_and_must_still_be_funded(monkeypatch):
    survey(monkeypatch, {(4, y) for y in range(-17, 19)} | {(10, 0)}, reach=3)
    monkeypatch.setattr(live_base, "transferable_items", lambda *_: {"transport-belt": 100})
    monkeypatch.setattr(live_base, "pending_construction_items", lambda *_, **kw: {})
    monkeypatch.setattr(construction_coverage, "active_material_ledger", lambda: None)
    assert sum("underground_type" in a for a in row_link(end=16.5)) == 4
    events = []
    with use_session_config(OperationSessionConfig(science_belt_budget=True)), operation_facts.capture(events.append):
        route = row_link(end=16.5)
    entry, exit_ = [a for a in route if "underground_type" in a]
    assert (entry["underground_type"], exit_["underground_type"]) == ("input", "output")
    assert entry["direction"] == exit_["direction"] == "east"
    assert entry["position"]["y"] == exit_["position"]["y"]
    assert 0 < exit_["position"]["x"] - entry["position"]["x"] <= 3
    with pytest.raises(MaterialShortage) as exc:
        construction_coverage.assert_affordable(None, "nauvis", "player", {"phases": [{"actions": route}]},
                                                "row-owner", lambda *_: None)
    assert exc.value.required == {"underground-belt": 2}


def test_optional_search_exhaustion_replays_and_does_not_hide_the_valid_route(monkeypatch):
    survey(monkeypatch, {(4, 0)})
    monkeypatch.setattr(construction_coverage, "_owner_construction_stock", lambda *_: {"transport-belt": 12})
    preferred = row_link(max_search_nodes=10)
    facts = []
    with use_session_config(OperationSessionConfig(science_belt_budget=True)), operation_facts.capture_first(
        belt_route_evidence.SEARCH_LIMIT_FACT, facts.append,
    ):
        assert row_link(max_search_nodes=10) == preferred
    fact, = json.loads(json.dumps(facts))
    assert fact["attempt"] == 2 and fact["parameters"]["prefer_surface"]
    assert belt_route_evidence.replay_search_limit(fact).reason == "search_limit"


def test_owned_pair_is_not_repriced_as_a_new_tunnel():
    pair = tuple(Occupant("live_entity", frozenset({(x, 0)}), "underground-belt", "east", role,
                          OccupantIdentity("row", role)) for x, role in [(1, "input"), (4, "output")])
    kwargs = dict(belt_type="transport-belt", occupancy=RouteOccupancy(pair), district_id="row",
                  source_heading="east", destination_heading="east")
    default = belt_bridge.plan_belt_route((0.5, 0.5), (8.5, 0.5), **kwargs)
    assert default.reused_tiles == {(1, 0), (4, 0)}
    assert belt_bridge.plan_belt_route((0.5, 0.5), (8.5, 0.5), prefer_surface=True, **kwargs) == default
