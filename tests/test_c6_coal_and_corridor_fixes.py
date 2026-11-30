# Path: tests/test_c6_coal_and_corridor_fixes.py | Purpose: Regression tests for C6 coal mine exclusion/orphan recovery and 12-furnace district corridor reservation.

from __future__ import annotations

import math
from types import SimpleNamespace

import pytest

from orchestrator import (
    construction_coverage,
    extraction_state,
    resource_patches,
    science_feedstocks,
    session_semantics,
    stage_chemical,
)
from orchestrator.bootstrap_district import (
    BootstrapDistrictLedger,
    REQUIRED_RESERVATION_ROLES,
)
from orchestrator import autonomous_builder as builder
from orchestrator.operation_invocations import Invocations
from orchestrator.operation_session import DeterministicSession
from orchestrator.work_state import WorkStateSignal
from planners.infrastructure import POLE_SPECS
from planners.infrastructure_geometry import footprint_tile_indices


def test_dedicated_coal_drill_is_excluded_from_chemical_mine_discovery(monkeypatch) -> None:
    """Starship 204106/204108: dedicated science coal drill at (29.5,-48.5) must not stall ensure_coal_mine."""
    dedicated = (29.5, -48.5)
    entities = [
        extraction_state.ExtractionEntity("drill", dedicated, True),
        extraction_state.ExtractionEntity("belt", (31.5, -48.5), True),
    ]
    assert extraction_state._classify_direct_mines(entities, (0.0, 0.0)) != []
    assert extraction_state._classify_direct_mines(entities, (0.0, 0.0), (dedicated,)) == []

    monkeypatch.setattr(
        extraction_state, "_resource_mine_entities",
        lambda *_a: list(entities),
    )
    assert extraction_state.find_resource_mine(
        object(), "nauvis", "player", "coal", (0.0, 0.0), (dedicated,),
    ) is None


def test_ensure_coal_mine_prefers_owned_ore_drill_positions_and_falls_back(monkeypatch) -> None:
    observed_exclusions: list[tuple] = []
    monkeypatch.setattr(stage_chemical, "retire_depleted_mines", lambda *_a, **_k: 0)
    monkeypatch.setattr(
        stage_chemical.extraction_state, "find_resource_mine",
        lambda _c, _s, _f, _r, _ref, *rest: observed_exclusions.append(rest) or None,
    )
    monkeypatch.setattr(
        stage_chemical.resource_patches, "nearest_viable_patch",
        lambda *_a: resource_patches.ResourcePatch((10, 10), (0, 0), (20, 20), 500_000),
    )
    monkeypatch.setattr(stage_chemical, "_coal_compatible_mining_origins", lambda *_a: [])

    monkeypatch.setattr(
        science_feedstocks, "owned_ore_drill_positions",
        lambda *_a: ((29.5, -48.5),),
        raising=False,
    )
    with pytest.raises(stage_chemical.StuckError):
        stage_chemical.ensure_coal_mine(
            object(), object(), "nauvis", "player", (0.0, 0.0),
            lambda *_a, **_k: None, lambda _m: None,
        )
    assert observed_exclusions == [(((29.5, -48.5),),)]

    observed_exclusions.clear()
    monkeypatch.delattr(science_feedstocks, "owned_ore_drill_positions", raising=False)
    monkeypatch.setattr(
        science_feedstocks, "verified_ore_drill_positions",
        lambda *_a: ((41.5, -69.5),),
    )
    with pytest.raises(stage_chemical.StuckError):
        stage_chemical.ensure_coal_mine(
            object(), object(), "nauvis", "player", (0.0, 0.0),
            lambda *_a, **_k: None, lambda _m: None,
        )
    assert observed_exclusions == [(((41.5, -69.5),),)]


def test_orphan_ghostless_one_drill_coal_mine_recovers_even_under_session_semantics(monkeypatch) -> None:
    """Miniship 205004: lone 1-drill pending coal mine with zero nearby ghosts must recover, not deadlock."""
    was_active = session_semantics.in_operation_session()
    session_semantics.enter_operation_session()
    try:
        assert session_semantics.integrate_behavior("coal_component_diagnosis")

        orphan = extraction_state.ResourceMine(
            (47.5, -55.5), 1, pending=True,
            missing_components=(), ghost_components=(), active_ghost_count=0,
            expansion_step=-1, belt_y=None,
        )
        calls: list[tuple] = []
        submitted: list[str] = []
        messages: list[str] = []

        def fake_find(_c, _s, _f, _r, _ref, *rest):
            calls.append(rest)
            if not rest:
                return orphan
            return None

        monkeypatch.setattr(stage_chemical, "retire_depleted_mines", lambda *_a, **_k: 0)
        monkeypatch.setattr(stage_chemical.extraction_state, "find_resource_mine", fake_find)
        monkeypatch.setattr(stage_chemical.live_base, "ghost_blockages", lambda *_a, **_k: [])
        monkeypatch.setattr(
            stage_chemical.resource_patches, "nearest_viable_patch",
            lambda *_a: resource_patches.ResourcePatch((24.5, -49.5), (15.0, -55.0), (35.0, -40.0), 500_000),
        )
        monkeypatch.setattr(stage_chemical, "_coal_compatible_mining_origins", lambda *_a: [(20.0, -50.0)])
        monkeypatch.setattr(stage_chemical, "choose_mining_origin", lambda *_a, **_k: ((20.0, -50.0), 2))
        monkeypatch.setattr(stage_chemical, "direct_mine_plan", lambda *_a, **_k: ({"phases": []}, (20.5, -49.5)))
        monkeypatch.setattr(stage_chemical, "strip_local_power", lambda plan, **_k: plan)
        monkeypatch.setattr(stage_chemical, "_publish_output_chest", lambda _plan: None)
        monkeypatch.setattr(stage_chemical, "_ensure_plan_construction_coverage", lambda *_a, **_k: None)
        monkeypatch.setattr(
            stage_chemical, "_submit",
            lambda _c, _b, _s, _plan, name, *_a, **_k: submitted.append(name),
        )
        monkeypatch.setattr(
            stage_chemical, "existing_mine_service_geometry",
            lambda *_a, **_k: ((0.0, 0.0), ((-1.0, -1.0), (1.0, 1.0)), (0.0, 0.0), []),
        )

        result = stage_chemical.ensure_coal_mine(
            object(), object(), "nauvis", "player", (-192.5, -91.0),
            lambda *_a, **_k: None, messages.append,
        )

        assert result is None
        assert submitted == ["mining_coal"]
        assert calls == [(), (((43.5, -57.5),),)]
        assert any("orphan ghostless 1-drill" in message for message in messages)
    finally:
        if not was_active:
            session_semantics.leave_operation_session()


def test_incomplete_collector_coal_mine_without_ghosts_still_fails_when_diagnosis_enabled(monkeypatch) -> None:
    was_active = session_semantics.in_operation_session()
    session_semantics.leave_operation_session()
    try:
        pending = SimpleNamespace(
            output=(24.5, -49.5), drill_count=1, pending=True, expansion_step=1,
            missing_components=("electric-mining-drill=1", "transport-belt=2"),
            ghost_components=(),
        )
        monkeypatch.setattr(stage_chemical, "retire_depleted_mines", lambda *_a, **_k: 0)
        monkeypatch.setattr(stage_chemical.extraction_state, "find_resource_mine", lambda *_a: pending)
        monkeypatch.setattr(stage_chemical.live_base, "ghost_blockages", lambda *_a, **_k: [])

        with pytest.raises(WorkStateSignal) as raised:
            stage_chemical.ensure_coal_mine(
                object(), object(), "nauvis", "player", (-237.0, -91.0),
                lambda *_a, **_k: None, lambda _m: None,
            )
        assert raised.value.code == "incomplete_system_missing_ghosts"
    finally:
        if was_active:
            session_semantics.enter_operation_session()


@pytest.mark.parametrize("recipe,variant,origin,provider,corridor_tiles", [
    ("stone-brick", "basic", (78.0, -95.0), (93.5, -80.5), {(84, -83), (92, -83)}),
    ("iron-plate", "basic", (-60.0, -24.0), (-44.5, -9.5), {(-41, -15), (-40, -15)}),
    ("copper-plate", "basic", (82.0, -79.0), (97.5, -93.5), {(96, -83)}),
])
def test_planned_placement_tiles_reserves_12_furnace_expansion_corridor(
    tmp_path, monkeypatch, recipe, variant, origin, provider, corridor_tiles,
) -> None:
    """Miniship 205000: 6-furnace districts reserve their 12-furnace expansion tiles against extend_power."""
    ledger = BootstrapDistrictLedger(
        tmp_path / "script-output", episode_id="ep-205000", surface="nauvis",
        force="player", bootstrap_profile="reduced-v1",
    )
    initial_action = {
        "action_type": "place_ghost",
        "entity": "electric-furnace",
        "position": {"x": origin[0] + 1.5, "y": origin[1] + 2.5},
    }
    ore = {"stone-brick": "stone", "iron-plate": "iron-ore", "copper-plate": "copper-ore"}[recipe]
    ledger.record_pioneer(recipe, ore, [initial_action])
    ledger.provision(
        recipe,
        reservations={role: frozenset({(200, 200)}) for role in REQUIRED_RESERVATION_ROLES},
        replacement_origin=origin,
        replacement_provider=provider,
        replacement_furnaces=6,
        replacement_actions=[initial_action],
    )
    claims = ledger.planned_placement_tiles()
    assert corridor_tiles <= claims[recipe]

    if recipe in {"stone-brick", "copper-plate"}:
        hookup = recipe == "copper-plate"
        source = (95.5, -86.5) if hookup else (76.5, -82.5)
        destination = (107.0, -58.0) if hookup else (112.0, -58.0)
        bridge = SimpleNamespace(episode_id="ep-205000", build_layout=lambda *_: None)
        session = object.__new__(DeterministicSession)
        session.bridge = bridge
        session.invocations = Invocations(tmp_path / "script-output", "ep-205000")
        session.capture_capability_facts = False
        session._maintain_mall = lambda: None
        monkeypatch.setattr(builder, "_BOOTSTRAP_DISTRICT_LEDGER", ledger)
        monkeypatch.setattr(construction_coverage, "_PENDING_POWER_BRIDGES", {})
        submitted = []
        monkeypatch.setattr(construction_coverage.live_base, "pole_network_id", lambda *_a: None if hookup else 8)
        monkeypatch.setattr(
            construction_coverage.live_base, "nearest_powered_pole",
            lambda *_a, **_k: (source, "medium-electric-pole"),
        )
        monkeypatch.setattr(construction_coverage.live_base, "entity_at",
                            lambda *_a: {"name": "roboport" if hookup else "substation"})
        monkeypatch.setattr(construction_coverage.live_base, "occupied_tiles", lambda *_a, **_k: set())
        monkeypatch.setattr(construction_coverage.resource_patches, "box_has_reserved_patch", lambda *_a, **_k: True)
        monkeypatch.setattr(
            construction_coverage.live_base, "transferable_items",
            lambda *_a: {"medium-electric-pole": 20, "big-electric-pole": 8 if hookup else 0},
        )
        monkeypatch.setattr(
            construction_coverage, "_submit",
            lambda _c, _b, _s, plan, *_a, **_kw: submitted.append(plan),
        )
        monkeypatch.setattr(construction_coverage, "_await_bot_built_infrastructure", lambda *_a, **_k: None)
        monkeypatch.setattr(construction_coverage.live_base, "network_generation_kw", lambda *_a: 167.0)

        def extend():
            return construction_coverage.extend_power(
                SimpleNamespace(command=lambda *_a: ""), bridge, "nauvis", "player",
                destination, lambda _m: None,
            )

        session._operations = lambda: {"extend": extend}
        assert session.run("extend")["ok"]
        assert len(submitted) == 1
        poles = [
            (action["entity"], (action["position"]["x"], action["position"]["y"]))
            for action in submitted[0]["phases"][0]["actions"]
        ]
        for name, point in poles:
            assert footprint_tile_indices(point, int(POLE_SPECS[name]["size"])).isdisjoint(claims[recipe])
            assert math.dist(point, source) >= 1.0


def test_owned_refinery_power_uses_an_installed_same_network_edge_pole(tmp_path, monkeypatch):
    ledger = BootstrapDistrictLedger(
        tmp_path / "script-output", episode_id="trace", surface="nauvis",
        force="player", bootstrap_profile="reduced-v1",
    )
    inside, edge, isolated = (-48.5, -25.5), (-59.5, -17.5), (-61.5, -22.5)
    name = "medium-electric-pole"
    actions = [{"action_type": "place_ghost", "entity": name, "position": {"x": x, "y": y}}
               for x, y in (inside, edge, isolated)]
    ledger.record_pioneer("iron-plate", "iron-ore", actions)
    growth = frozenset((x, y) for x in range(-62, -8) for y in range(-35, -10))
    state = ledger.provision(
        "iron-plate", reservations={role: growth for role in REQUIRED_RESERVATION_ROLES},
        replacement_origin=(-61, -10), replacement_provider=(-45.5, -24.5),
        replacement_furnaces=6, replacement_actions=actions,
    )
    bridge = SimpleNamespace(episode_id="trace")
    placements = {(name, inside): "pending", (name, edge): "installed", (name, isolated): "installed"}
    bridges = []
    monkeypatch.setattr(builder, "_BOOTSTRAP_DISTRICT_LEDGER", ledger)
    monkeypatch.setattr(builder.live_base, "construction_entity_states", lambda *_: placements)
    monkeypatch.setattr(builder.live_base, "pole_network_id",
                        lambda _c, _s, point: {inside: 7, edge: 7, isolated: 8}[point])
    monkeypatch.setattr(builder.live_base, "network_generation_kw", lambda *_: 500 if bridges else 0)
    def extend(_c, _b, _s, _f, point, _emit, *, reserved_tiles):
        if point == inside:
            raise construction_coverage.StuckError("interior pole is enclosed", code="power_route_unavailable")
        bridges.append((point, reserved_tiles))
        return True

    monkeypatch.setattr(construction_coverage, "extend_power", extend)

    def repair():
        builder._ensure_power_anchor_on_generated_network(
            object(), bridge, "nauvis", "player", inside, "iron refinery", lambda _: None,
            refinery=state,
        )

    with pytest.raises(WorkStateSignal) as pending:
        repair()
    assert pending.value.code == "refinery_power_anchor_pending" and not bridges
    placements[(name, inside)] = "installed"
    placements[(name, edge)] = "pending"
    with pytest.raises(WorkStateSignal) as pending_edge:
        repair()
    assert pending_edge.value.code == "refinery_power_anchor_pending" and not bridges
    placements[(name, edge)] = "installed"
    repair()
    assert bridges == [(edge, ledger.planned_placement_tiles()["iron-plate"])]


def test_planned_placement_tiles_retains_the_persisted_refinery_growth(tmp_path):
    """Miniship 205002: the site reservation already covered the pole that blocked 6→18 growth."""
    ledger = BootstrapDistrictLedger(
        tmp_path / "script-output", episode_id="ep-205002", surface="nauvis",
        force="player", bootstrap_profile="reduced-v1",
    )
    furnace = {
        "action_type": "place_ghost", "entity": "electric-furnace",
        "position": {"x": -59.5, "y": -12.5},
    }
    growth = frozenset((x, y) for x in range(-62, -8) for y in range(-35, -10))
    reservations = {role: frozenset({(200, 200)}) for role in REQUIRED_RESERVATION_ROLES}
    reservations["refinery_growth"] = growth
    ledger.record_pioneer("iron-plate", "iron-ore", [furnace])
    ledger.provision(
        "iron-plate", reservations=reservations, replacement_origin=(-61.0, -10.0),
        replacement_provider=(-45.5, -24.5), replacement_furnaces=6, replacement_actions=[furnace],
    )

    claims = ledger.planned_placement_tiles()["iron-plate"]
    assert footprint_tile_indices((-34.0, -16.0), 2) <= claims
    assert growth <= claims
