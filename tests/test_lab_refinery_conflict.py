# Path: tests/test_lab_refinery_conflict.py | Purpose: Regressions for lab/refinery exclusion and opt-in uncommitted lab grid site recovery.
from __future__ import annotations

import json
import math
from types import SimpleNamespace

import pytest

from orchestrator import (
    autonomous_builder as ab,
    construction_coverage,
    dedicated_science,
    extraction_route,
    extraction_state,
    live_base,
    research_operations as ops,
    resource_patches,
    stage_extraction,
)
from orchestrator.bootstrap_district import BootstrapDistrictLedger, REQUIRED_RESERVATION_ROLES
from orchestrator.checkpoint_restart_state import _validate_research_labs, sidecar_registry
from orchestrator.material_reservations import MaterialReservationLedger
from orchestrator.session_config import OperationSessionConfig, use_session_config
from orchestrator.work_state import WorkStateSignal
from planners.belt_bridge import DIRECTION_VECTORS
from planners.plan_validation import actions, entity_footprint_tiles
from planners.research_labs import (
    LAB_GRID_PHASE,
    belt_lab_grid,
    grid_pack_entrances,
    grid_transport_targets,
    lab_grid_reserved_tiles,
    lab_grid_site,
)
from planners.smelter_block import generate_managed_refinery_plan, refinery_interfaces
from planners.transport_occupancy import Occupant, RouteOccupancy

RED = "automation-science-pack"


def _step(pos, direction, distance=1):
    dx, dy = DIRECTION_VECTORS[direction]
    return pos[0] + distance * dx, pos[1] + distance * dy


def _setup_lab_ledger(monkeypatch, tmp_path, *, grid, baseline_labs=0, packets=(), episode="conflict-ep"):
    root = tmp_path / "script-output"
    ledger = MaterialReservationLedger(root, episode_id=episode, surface="nauvis", force="player")
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    path = sidecar_registry(root, episode)["belt_research_labs"]
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"grid": grid, "baseline_labs": baseline_labs, "packets": list(packets)}
    path.write_text(json.dumps(record, sort_keys=True), encoding="utf-8")
    return root, ledger, path, record


def _stub_mine_for_plan_local_extraction(monkeypatch, *, ore="iron-ore", patch_origin=(0.0, 0.0)):
    mine = extraction_state.ResourceMine(
        output=(patch_origin[0] + 10.5, patch_origin[1] + 0.5),
        drill_count=3,
        pending=False,
        expansion_step=-1,
        belt_y=patch_origin[1] + 0.5,
        first_column_x=patch_origin[0] + 1.5,
        haul_head=(patch_origin[0] + 10.5, patch_origin[1] + 0.5),
        growth_direction=-1,
        row_capacity=6,
    )
    patch = resource_patches.ResourcePatch(
        nearest=patch_origin,
        minimum=(patch_origin[0] - 5.0, patch_origin[1] - 5.0),
        maximum=(patch_origin[0] + 10.0, patch_origin[1] + 5.0),
        amount=500_000,
    )
    monkeypatch.setattr(extraction_state, "find_resource_mines", lambda *a, **k: [mine])
    monkeypatch.setattr(extraction_state, "apply_growth_limits", lambda _c, _s, _o, mines: mines)
    monkeypatch.setattr(extraction_state, "pending_plate_smelter", lambda *a, **k: False)
    monkeypatch.setattr(extraction_state, "resource_drill_count", lambda *a, **k: 6)
    monkeypatch.setattr(extraction_state, "mining_productivity_bonus", lambda *a, **k: 0.0)
    monkeypatch.setattr(resource_patches, "patch_for_extraction", lambda *a, **k: patch)
    monkeypatch.setattr(stage_extraction, "adjacent_mine_row_state", lambda *a, **k: "complete")
    monkeypatch.setattr(stage_extraction.demand_siting, "demand_point", lambda _c, _s, _f, _r, ref: ref)
    return mine


@pytest.mark.parametrize("recipe,ore", [
    ("iron-plate", "iron-ore"),
    ("copper-plate", "copper-ore"),
    ("stone-brick", "stone"),
])
def test_new_modular_refinery_siting_excludes_owned_lab_reservation_and_growth(
    monkeypatch, tmp_path, recipe, ore,
):
    # Place the uncommitted lab grid right where the iron/copper/stone anchors want to sit.
    grid = lab_grid_site((-29, -29))
    lab_tiles = lab_grid_reserved_tiles(grid)
    assert (-30, -30) in lab_tiles
    _setup_lab_ledger(monkeypatch, tmp_path, grid=grid)
    _stub_mine_for_plan_local_extraction(monkeypatch, ore=ore, patch_origin=(10.0, -20.0))

    seen_reserved = []
    real_find_clear_areas = live_base.find_clear_areas

    def spy_find_clear_areas(*args, **kwargs):
        seen_reserved.append(set(kwargs.get("reserved_tiles") or ()))
        return real_find_clear_areas(*args, **kwargs)

    monkeypatch.setattr(live_base, "find_clear_areas", spy_find_clear_areas)
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *a, **k: set())
    monkeypatch.setattr(resource_patches, "resource_tiles", lambda *a, **k: set())

    plan = stage_extraction.plan_local_extraction(
        SimpleNamespace(), "nauvis", "player", recipe, (0.0, 0.0), 3,
        belt_type="transport-belt", inserter_type="inserter", reuse_existing=True,
        siting_exclusions=frozenset(lab_tiles),
    )

    assert seen_reserved and lab_tiles <= seen_reserved[0]
    reserved_min, reserved_max = plan.smelter_reserved_area
    growth_tiles = ab._area_tiles((reserved_min, reserved_max))
    assert growth_tiles.isdisjoint(lab_tiles)
    envelope = generate_managed_refinery_plan(
        recipe, 12, origin_x=plan.smelter_origin[0], origin_y=plan.smelter_origin[1],
        variant="basic", vertical_mirror=plan.smelter_vertical_mirror,
    )
    assert ab.planned_footprint_tiles(envelope).isdisjoint(lab_tiles)


def test_new_modular_refinery_rejects_growth_overlap_when_clear_area_bypassed(monkeypatch, tmp_path):
    grid = lab_grid_site((40, 0))
    lab_tiles = lab_grid_reserved_tiles(grid)
    _setup_lab_ledger(monkeypatch, tmp_path, grid=grid)
    _stub_mine_for_plan_local_extraction(monkeypatch, ore="iron-ore", patch_origin=(-10.0, 0.0))

    # Simulate a bypassed/mocked clear-area finder returning one site whose 12-furnace growth
    # envelope clips the lab grid and one completely clear fallback site.
    bad_origin = (10.0, 0.0)   # 6-furnace reaches x=27, 12-furnace reaches x=39 (hits west apron at x=25..39)
    good_origin = (-120.0, -80.0)

    def bypassed_clear_areas(_client, _surface, anchors, _w, _h, **_kwargs):
        resolved = {anchor: None for anchor in anchors}
        resolved[anchors[0]] = (bad_origin[0] - 1.0, bad_origin[1])
        resolved[anchors[1]] = (good_origin[0] - 1.0, good_origin[1])
        return resolved

    monkeypatch.setattr(live_base, "find_clear_areas", bypassed_clear_areas)

    plan = stage_extraction.plan_local_extraction(
        SimpleNamespace(), "nauvis", "player", "iron-plate", (0.0, 0.0), 3,
        belt_type="transport-belt", inserter_type="inserter", reuse_existing=True,
        siting_exclusions=frozenset(lab_tiles),
        refinery_reserve_furnaces=6,
    )
    assert plan.smelter_origin == good_origin
    assert ab._area_tiles(plan.smelter_reserved_area).isdisjoint(lab_tiles)


@pytest.fixture
def lab_recovery():
    with use_session_config(OperationSessionConfig(lab_site_recovery=True)):
        yield


def test_existing_owned_refinery_is_retained_despite_lab_reservation(monkeypatch, tmp_path, lab_recovery):
    grid = lab_grid_site((-28, -28))
    lab_tiles = lab_grid_reserved_tiles(grid)
    root, _ledger, _path, _record = _setup_lab_ledger(monkeypatch, tmp_path, grid=grid)
    _stub_mine_for_plan_local_extraction(monkeypatch, ore="iron-ore", patch_origin=(0.0, -28.0))

    owned_origin = (-40.0, -32.0)
    assert ab._area_tiles(((owned_origin[0] - 1, owned_origin[1]), (owned_origin[0] + 53, owned_origin[1] + 25))) & lab_tiles

    plan = stage_extraction.plan_local_extraction(
        SimpleNamespace(), "nauvis", "player", "iron-plate", (0.0, 0.0), 3,
        belt_type="transport-belt", inserter_type="inserter", reuse_existing=True,
        siting_exclusions=frozenset(lab_tiles),
        owned_smelter_origin=owned_origin,
    )
    assert plan.smelter_origin == owned_origin

    # Existing provisioned bootstrap district at owned_origin is also retained in _prepare_initial_refinery.
    districts = BootstrapDistrictLedger(
        root, episode_id="conflict-ep", surface="nauvis", force="player", bootstrap_profile="reduced-v1",
    )
    interface = refinery_interfaces(6, origin_x=owned_origin[0], origin_y=owned_origin[1], variant="basic")
    owned_plan = generate_managed_refinery_plan(
        "iron-plate", 6, origin_x=owned_origin[0], origin_y=owned_origin[1], variant="basic",
    )
    owned_route = [{"action_type": "place_ghost", "entity": "transport-belt", "direction": "east",
                    "position": {"x": 11.5, "y": -27.5}}]
    districts.record_pioneer("iron-plate", "iron-ore", [{"action_type": "place_ghost", "entity": "electric-furnace",
                                                         "position": {"x": 0.5, "y": 0.5}}])
    districts.provision(
        "iron-plate",
        reservations={role: frozenset({(0, 0)}) for role in REQUIRED_RESERVATION_ROLES},
        replacement_origin=owned_origin,
        replacement_provider=interface.provider,
        replacement_furnaces=6,
        replacement_actions=list(actions(owned_plan)),
        transport_source=plan.ore_output,
        transport_actions=owned_route,
    )
    monkeypatch.setattr(ab, "_BOOTSTRAP_DISTRICT_LEDGER", districts)
    monkeypatch.setattr(ab, "_plate_expansion_foundation", lambda *a, **k: None)
    monkeypatch.setattr(ab, "assert_affordable", lambda *a, **k: None)

    prepared_plan, _foundation, provider, _belt_type, _belt_tiles = ab._prepare_initial_refinery(
        SimpleNamespace(), "nauvis", "player", "iron-plate", plan, plan.ore_output, lambda _: None,
        preflight_only=True,
    )
    assert provider == interface.provider
    assert prepared_plan["phases"][-1]["actions"] == owned_route


def test_new_refinery_route_preflight_and_initial_refinery_bypass_exclude_lab_tiles(monkeypatch, tmp_path, lab_recovery):
    grid = lab_grid_site((0, 0))
    lab_tiles = lab_grid_reserved_tiles(grid)
    root, _ledger, _path, _record = _setup_lab_ledger(monkeypatch, tmp_path, grid=grid)

    # 1. live_route_preflight blocks lab reservation tiles via pending_claims.
    captured_claims = []

    def fake_snapshot(_client, _surface, _low, _high, *, pending_claims=()):
        captured_claims.append(pending_claims)
        return SimpleNamespace(occupancy=RouteOccupancy(tuple(pending_claims)))

    monkeypatch.setattr(live_base, "transport_belt_direction_at", lambda *a, **k: "east")
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", fake_snapshot)
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda *a, **k: 5)

    preflight = extraction_route.live_route_preflight(
        SimpleNamespace(), "nauvis", "player", belt_type="transport-belt", reserved_tiles=frozenset(lab_tiles))
    assessment = preflight((-20.5, 0.5), (15.5, 0.5), stage_extraction.LocalExtractionRouteBudget(max_route_tiles=120))
    assert captured_claims and captured_claims[0]
    claimed = set().union(*(o.tiles for o in captured_claims[0]))
    assert (0, 0) in claimed
    assert assessment.legal  # Detoured cleanly around the lab grid rather than crossing it.

    # 2. _prepare_initial_refinery passes lab tiles to preflight_ingredient_transport and rejects a
    #    direct bypass attempting to place a NEW refinery overlapping the lab grid.
    districts = BootstrapDistrictLedger(
        root, episode_id="conflict-ep", surface="nauvis", force="player", bootstrap_profile="reduced-v1",
    )
    monkeypatch.setattr(ab, "_BOOTSTRAP_DISTRICT_LEDGER", districts)
    blocked_seen = []

    def fake_preflight(*_args, **kwargs):
        blocked_seen.append(set(kwargs.get("additional_blocked") or ()))
        return ([{"action_type": "place_ghost", "entity": "transport-belt", "direction": "east",
                  "position": {"x": -25.5, "y": 1.5}}], "transport-belt")

    monkeypatch.setattr(ab, "preflight_ingredient_transport", fake_preflight)

    overlapping_extraction = SimpleNamespace(
        ore="iron-ore",
        furnace_count=6,
        smelter_origin=(-5.0, 0.0),
        smelter_vertical_mirror=False,
        smelter_reserved_area=((-6.0, 0.0), (48.0, 25.0)),
        build_plan=None,
        ore_output=(-26.5, 1.5),
    )
    with pytest.raises(ab.StuckError) as exc_info:
        ab._prepare_initial_refinery(
            SimpleNamespace(), "nauvis", "player", "iron-plate", overlapping_extraction,
            overlapping_extraction.ore_output, lambda _: None, preflight_only=True,
        )
    assert exc_info.value.code == "refinery_lab_reservation_conflict"
    assert blocked_seen and lab_tiles <= blocked_seen[0]
    assert districts.load("iron-plate") is None  # Nothing persisted before conflict check.

    # 3. _relocate_roboport_for_expansion never lands a roboport on lab reservation tiles.
    monkeypatch.setattr(live_base, "roboport_positions", lambda *a, **k: [(0.0, 0.0), (10.0, 0.0)])
    monkeypatch.setattr(live_base, "area_clear", lambda *a, **k: True)
    submitted = []
    monkeypatch.setattr(ab, "_submit", lambda _c, _b, _s, plan, owner, _emit, **_k: submitted.append((owner, plan)))
    monkeypatch.setattr(ab, "extend_power", lambda *a, **k: True)
    ab._relocate_roboport_for_expansion(
        SimpleNamespace(), SimpleNamespace(), "nauvis", "player", (0.0, 0.0), set(), lambda _: None,
    )
    placed_port = submitted[0][1]["phases"][0]["actions"][0]["position"]
    assert ab.footprint_tile_indices((placed_port["x"], placed_port["y"]), 4).isdisjoint(lab_tiles)


def _make_recovery_harness(
    monkeypatch, tmp_path, *,
    grid,
    outlet,
    external_tiles=frozenset(),
    wall_tiles=frozenset(),
    baseline_labs=0,
    packets=(),
    find_clear_override=None,
    lab_states=None,
    invocations=None,
    session_flag=False,
):
    root, ledger, path, record = _setup_lab_ledger(
        monkeypatch, tmp_path, grid=grid, baseline_labs=baseline_labs, packets=packets,
    )
    outlet_action = {"entity": "transport-belt", "direction": outlet[2], "position": {"x": outlet[0], "y": outlet[1]}}
    wall_actions = [{"entity": "stone-wall", "position": {"x": x + 0.5, "y": y + 0.5}} for x, y in wall_tiles]
    live_occupants = tuple(
        Occupant("live_entity", entity_footprint_tiles(a), name=a["entity"], direction=a.get("direction"))
        for a in (outlet_action, *wall_actions)
    )
    live_occupied = set().union(*(o.tiles for o in live_occupants)) if live_occupants else set()

    monkeypatch.setattr(dedicated_science, "physical_science_output", lambda _s, pack, **_: outlet if pack == RED else None)
    monkeypatch.setattr(ops, "_grid_external_reservations", lambda _s: set(external_tiles))
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda *_: 5)
    monkeypatch.setattr(live_base, "occupied_tiles", lambda _c, _s, low, high, **_k: {
        t for t in live_occupied if low[0] <= t[0] < high[0] and low[1] <= t[1] < high[1]
    })
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot",
                        lambda *_: SimpleNamespace(occupancy=RouteOccupancy(live_occupants)))
    monkeypatch.setattr(resource_patches, "resource_tiles", lambda *a, **k: set())

    find_calls = []
    real_find_clear_areas = live_base.find_clear_areas

    def tracked_find_clear_areas(*args, **kwargs):
        find_calls.append((args, kwargs))
        if find_clear_override is not None:
            return find_clear_override(*args, **kwargs)
        return real_find_clear_areas(*args, **kwargs)

    monkeypatch.setattr(live_base, "find_clear_areas", tracked_find_clear_areas)

    installed = {}
    pending = {}
    submitted_plans = []

    def entity_states(_c, _s, _f, keys):
        if lab_states is not None:
            return {k: lab_states.get(k, "unplaced") for k in keys}
        return {k: "installed" if k in installed else "pending" if k in pending else "unplaced" for k in keys}

    monkeypatch.setattr(live_base, "construction_entity_states", entity_states)

    def submit(_c, _b, _s, plan, _owner, _emit, **_k):
        submitted_plans.append(plan)
        for a in actions(plan):
            key = (a["entity"], (a["position"]["x"], a["position"]["y"]))
            installed[key] = a
        return {"ok": True, "tick": 200, "failed_placements": 0, "recipe_failures": 0}

    monkeypatch.setattr(ab, "_submit", submit)
    monkeypatch.setattr(construction_coverage, "_await_bot_built_infrastructure", lambda *a, **k: None)
    monkeypatch.setattr(ab, "extend_power", lambda *a, **k: True)
    monkeypatch.setattr(ops, "_check_lab_transport", lambda *a, **k: {"arrived_at_frontier": [RED], "frontier": {"working": True}})
    monkeypatch.setattr(live_base, "plan_entity_health", lambda _c, _s, _f, plan: {
        "entities": [{"expected": {"name": a["entity"], "position": a["position"]}, "found": True,
                      "status": "working", "electric_network_id": 1, "energy": 10} for a in actions(plan)]
    })

    emitted = []
    session = SimpleNamespace(
        client=SimpleNamespace(command=lambda _lua: "{}"),
        bridge=SimpleNamespace(operation_invocations=invocations),
        reference_point=(0, 0),
        ops_dedicated_science_lines=True,
        lab_site_recovery_enabled=session_flag,
        emit=emitted.append,
    )
    return SimpleNamespace(
        root=root, ledger=ledger, path=path, record=record, session=session,
        find_calls=find_calls, submitted_plans=submitted_plans, emitted=emitted,
    )


def test_uncommitted_lab_grid_recovery_opt_in_default_off_and_config_flag(monkeypatch, tmp_path):
    # Reproduce the district.json iron conflict covering (-30, -30) on an uncommitted lab grid.
    grid = lab_grid_site((-29, -29))
    iron_overlap = {(x, y) for x in range(-45, -10) for y in range(-38, -15)}
    assert (-30, -30) in (iron_overlap & lab_grid_reserved_tiles(grid))
    outlet = [15.5, -50.5, "south"]

    harness = _make_recovery_harness(
        monkeypatch, tmp_path, grid=grid, outlet=outlet, external_tiles=iron_overlap,
        baseline_labs=1, session_flag=False,
    )
    before_bytes = harness.path.read_bytes()

    with pytest.raises(WorkStateSignal) as exc_info:
        ops.build_labs(harness.session, count=2, packs={RED: 1})
    assert exc_info.value.code == "research_lab_collision_wait"
    assert harness.find_calls == []
    assert harness.path.read_bytes() == before_bytes

    # Active session config opt-in flag (`active_session_config().lab_site_recovery`) enables recovery,
    # and an explicit False overrides any stray session attribute.
    from orchestrator import session_config
    harness.session.lab_site_recovery_enabled = True
    monkeypatch.setattr(
        session_config, "active_session_config",
        lambda: SimpleNamespace(lab_site_recovery=False, science_route_focus=False, science_belt_budget=False),
    )
    with pytest.raises(WorkStateSignal) as exc_off:
        ops.build_labs(harness.session, count=2, packs={RED: 1})
    assert exc_off.value.code == "research_lab_collision_wait"
    assert harness.find_calls == []

    harness.session.lab_site_recovery_enabled = False
    monkeypatch.setattr(
        session_config, "active_session_config",
        lambda: SimpleNamespace(lab_site_recovery=True, science_route_focus=False, science_belt_budget=False),
    )
    receipt = ops.build_labs(harness.session, count=2, packs={RED: 1})
    assert receipt["ok"]
    assert receipt["grid"]["origin"] != grid["origin"]
    assert receipt["baseline_labs"] == 1


@pytest.mark.parametrize("enabled", [False, True])
def test_build_mining_stage_passes_lab_reservation_for_new_refinery_siting(monkeypatch, tmp_path, enabled):
    grid = lab_grid_site((-29, -29))
    lab_tiles = frozenset(lab_grid_reserved_tiles(grid))
    _setup_lab_ledger(monkeypatch, tmp_path, grid=grid)

    monkeypatch.setattr(ab, "_post_plastic_extraction_growth", lambda *a, **k: False)
    monkeypatch.setattr(ab, "_essential_belt_type", lambda *a, **k: "transport-belt")
    monkeypatch.setattr(ab, "_bootstrap_state", lambda *a, **k: None)
    monkeypatch.setattr(live_base, "direct_plate_starter", lambda *a, **k: None)
    monkeypatch.setattr(live_base, "available_items", lambda *a, **k: {"transport-belt": 500})

    captured = {}

    def spy_route_preflight(_c, _s, _f, *, belt_type, reserved_tiles=frozenset()):
        captured["route_reserved"] = reserved_tiles
        return lambda *_a, **_k: stage_extraction.LocalExtractionRouteAssessment(True)

    def spy_plan_local_extraction(*_args, **kwargs):
        captured["plan_reserved"] = kwargs["siting_exclusions"]
        raise stage_extraction.PendingSystemDeferred("stop after siting capture")

    monkeypatch.setattr(ab, "live_route_preflight", spy_route_preflight)
    monkeypatch.setattr(ab, "plan_local_extraction", spy_plan_local_extraction)

    with use_session_config(OperationSessionConfig(lab_site_recovery=enabled)), pytest.raises(ab.ProductionPrerequisiteDeferred):
        ab.build_mining_stage(
            SimpleNamespace(command=lambda _s: ""), SimpleNamespace(script_output=None),
            "nauvis", "player", "iron-plate", (0.0, 0.0), lambda _: None, expand=False,
        )

    lab_tiles = lab_tiles if enabled else frozenset()
    assert captured["route_reserved"] == lab_tiles
    assert captured["plan_reserved"] == lab_tiles


@pytest.mark.parametrize("dims,baseline", [((3, 3), 0), ((2, 4), 2)])
def test_uncommitted_lab_grid_recovers_from_external_iron_conflict_and_preserves_metadata(
    monkeypatch, tmp_path, dims, baseline,
):
    rows, columns = dims
    grid = lab_grid_site((-28, -28), rows=rows, columns=columns)
    iron_overlap = {(x, y) for x in range(-50, -5) for y in range(-45, -10)}
    assert len(iron_overlap & lab_grid_reserved_tiles(grid)) > 200
    outlet = [25.5, -55.5, "south"]

    harness = _make_recovery_harness(
        monkeypatch, tmp_path, grid=grid, outlet=outlet, external_tiles=iron_overlap,
        baseline_labs=baseline, session_flag=True,
    )

    receipt = ops.build_labs(harness.session, count=baseline + 1, packs={RED: 1})
    assert receipt["ok"]
    new_grid = receipt["grid"]
    assert new_grid["origin"] != grid["origin"]
    assert (new_grid["rows"], new_grid["columns"]) == (rows, columns)
    assert receipt["baseline_labs"] == baseline

    saved_bytes = harness.path.read_bytes()
    _validate_research_labs(saved_bytes, dedicated=True)
    saved = json.loads(saved_bytes)
    assert saved["grid"] == new_grid
    assert saved["baseline_labs"] == baseline
    assert len(saved["packets"]) == 1
    assert saved["packets"][0]["sources"] == {RED: outlet}
    assert lab_grid_reserved_tiles(new_grid).isdisjoint(iron_overlap)
    assert ops.owned_lab_reservation_tiles("nauvis", "player") >= lab_grid_reserved_tiles(new_grid)
    assert grid_transport_targets(saved["packets"][0], new_grid)


def test_uncommitted_lab_grid_recovers_when_existing_site_unroutable_and_bounds_candidates(monkeypatch, tmp_path):
    grid = lab_grid_site((-29, -29))
    outlet = [25.5, -55.5, "south"]
    # Seal off the existing grid's red-science entrance with a thick barrier (wider than underground
    # reach 5) outside its reserved footprint so the footprint itself is clear, but no incoming belt
    # route can reach the existing site's red entrance.
    ex, ey, _heading = grid_pack_entrances(grid)[RED]
    etx, ety = math.floor(ex), math.floor(ey)
    wall_tiles = {
        (x, y) for x in range(etx - 10, etx + 11) for y in range(ety - 8, ety - 1)
    } | {
        (x, y) for x in range(etx - 10, etx - 2) for y in range(ety - 8, ety + 4)
    } | {
        (x, y) for x in range(etx + 3, etx + 11) for y in range(ety - 8, ety + 4)
    }
    wall_tiles -= lab_grid_reserved_tiles(grid)

    harness = _make_recovery_harness(
        monkeypatch, tmp_path, grid=grid, outlet=outlet, wall_tiles=wall_tiles, session_flag=True,
    )

    plan_calls = []
    real_plan = ops._physical_grid_plan

    def spy_plan(*args, **kwargs):
        plan_calls.append(args[2]["origin"])
        return real_plan(*args, **kwargs)

    monkeypatch.setattr(ops, "_physical_grid_plan", spy_plan)

    receipt = ops.build_labs(harness.session, count=1, packs={RED: 1})
    assert receipt["ok"]
    assert receipt["grid"]["origin"] != grid["origin"]
    # 1 initial attempt on existing grid + at most LAB_SITE_RECOVERY_MAX_CANDIDATES recovery attempts.
    assert 2 <= len(plan_calls) <= 1 + ops.LAB_SITE_RECOVERY_MAX_CANDIDATES
    _validate_research_labs(harness.path.read_bytes(), dedicated=True)


def test_uncommitted_lab_grid_recovery_fails_safely_when_no_alternative_exists(monkeypatch, tmp_path):
    grid = lab_grid_site((-28, -28))
    iron_overlap = {(x, y) for x in range(-45, -10) for y in range(-45, -15)}
    outlet = [25.5, -55.5, "south"]

    harness = _make_recovery_harness(
        monkeypatch, tmp_path, grid=grid, outlet=outlet, external_tiles=iron_overlap,
        find_clear_override=lambda _c, _s, anchors, *_a, **_k: {a: None for a in anchors},
        baseline_labs=3, session_flag=True,
    )
    before_bytes = harness.path.read_bytes()

    with pytest.raises(WorkStateSignal) as exc_info:
        ops.build_labs(harness.session, count=4, packs={RED: 1})
    assert exc_info.value.code == "research_lab_collision_wait"
    assert harness.path.read_bytes() == before_bytes
    assert json.loads(harness.path.read_bytes())["packets"] == []


@pytest.mark.parametrize("commitment", [
    "saved_packet", "funded_ledger", "submitted_invocation", "pending_hardware", "installed_hardware",
])
def test_lab_grid_recovery_never_moves_committed_funded_submitted_or_live_hardware(
    monkeypatch, tmp_path, commitment,
):
    grid = lab_grid_site((-28, -28))
    iron_overlap = {(x, y) for x in range(-45, -10) for y in range(-45, -15)}
    red_entrance = grid_pack_entrances(grid)[RED]
    outlet = [*_step(red_entrance[:2], red_entrance[2], 0), red_entrance[2]]

    packets = ()
    lab_states = None
    invocations = None
    if commitment == "saved_packet":
        packets = ({
            "id": "belt_research_labs_0",
            "count": 1,
            "sources": {RED: outlet},
            "plan": belt_lab_grid(grid, 1, {RED: 1}),
            "complete": True,
        },)
    elif commitment == "submitted_invocation":
        invocations = SimpleNamespace(returned_plans=lambda **_k: [
            {"plan": {"phases": [{"name": LAB_GRID_PHASE, "actions": []}]}}
        ])
    elif commitment in {"pending_hardware", "installed_hardware"}:
        ox, oy = grid["origin"]
        lab_states = {("lab", (ox + 1.5, oy + 1.5)): "pending" if commitment == "pending_hardware" else "installed"}

    harness = _make_recovery_harness(
        monkeypatch, tmp_path, grid=grid, outlet=outlet, external_tiles=iron_overlap,
        packets=packets, lab_states=lab_states, invocations=invocations, session_flag=True,
    )
    if commitment == "funded_ledger":
        harness.ledger.declare("belt_research_labs_0", {"lab": 1}, priority=50, stock={"lab": 1})

    before_bytes = harness.path.read_bytes()
    target_packs = {RED: 1, "logistic-science-pack": 1} if commitment == "saved_packet" else {RED: 1}
    with pytest.raises(WorkStateSignal):
        ops.build_labs(harness.session, count=1, packs=target_packs)

    assert harness.find_calls == []
    assert harness.path.read_bytes() == before_bytes
    assert json.loads(harness.path.read_bytes())["grid"] == grid


def test_uncommitted_lab_grid_does_not_relocate_when_pack_source_unverified(monkeypatch, tmp_path):
    grid = lab_grid_site((-28, -28))
    iron_overlap = {(x, y) for x in range(-45, -10) for y in range(-45, -15)}
    outlet = [25.5, -55.5, "south"]

    harness = _make_recovery_harness(
        monkeypatch, tmp_path, grid=grid, outlet=outlet, external_tiles=iron_overlap, session_flag=True,
    )
    monkeypatch.setattr(dedicated_science, "physical_science_output", lambda *_a, **_k: None)
    before_bytes = harness.path.read_bytes()

    with pytest.raises(WorkStateSignal) as exc_info:
        ops.build_labs(harness.session, count=1, packs={RED: 1})
    assert exc_info.value.code == "research_lab_source_wait"
    assert harness.find_calls == []
    assert harness.path.read_bytes() == before_bytes
