# Path: tests/test_independent_steel_seed.py | Purpose: Guard the independent self-mined steel seed and upstream chest budget against pioneer/ledger regressions.
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, construction_coverage, live_base, science_feedstocks
from orchestrator.material_reservations import (
    CompactCellClaim, MaterialReservationLedger, plan_material_bill,
)
from orchestrator.parts_mall import MaterialShortage
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners.steel_bootstrap import mined_seed_interfaces, steel_seed

pytestmark = pytest.mark.deterministic

CHEST = "passive-provider-chest"
POLE = "medium-electric-pole"
STEEL = "conversion_steel-plate"
PLASTIC = ab._PLASTIC_OUTPUT_PACKET
SCOPE = ("nauvis", "player")


def _ledger(tmp_path, episode_id: str = "trial") -> MaterialReservationLedger:
    return MaterialReservationLedger(
        tmp_path / "script-output", episode_id=episode_id, surface="nauvis", force="player",
    )


def _iron_state(
    lifecycle: str = "provisioning",
    *,
    replacement_submitted: bool = False,
    reservations: dict | None = None,
    pioneer_actions: tuple = (),
):
    return SimpleNamespace(
        lifecycle_state=lifecycle,
        replacement_submitted=replacement_submitted,
        reservations=reservations if reservations is not None else {},
        pioneer_actions=pioneer_actions,
        replacement_actions=(),
        transport_actions=(),
    )


def _patch_steel_runtime(monkeypatch, ledger, stock, *, state, sites=(), occupied=frozenset(), pending=None):
    pending = {} if pending is None else pending
    submitted: list[dict] = []
    coverage_reserved: list[set] = []
    recovery_calls: list[tuple] = []

    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(construction_coverage, "active_material_ledger", lambda: ledger)
    monkeypatch.setattr(ab, "_bootstrap_state", lambda recipe: state if recipe == "iron-plate" else None)
    monkeypatch.setattr(science_feedstocks, "owned_outlet_apron_tiles", lambda *_: set())
    monkeypatch.setattr(ab, "_transferable_or_available_stock", lambda *_: dict(stock))
    monkeypatch.setattr(live_base, "transferable_items", lambda *_: dict(stock))
    monkeypatch.setattr(live_base, "pending_construction_items", lambda *_, **kw: dict(pending))
    monkeypatch.setattr(
        live_base, "plan_construction_status",
        lambda _c, _s, _f, plan, **kw: {
            "remaining": plan_material_bill(plan),
            "unplaced": plan_material_bill(plan),
        },
    )
    monkeypatch.setattr(live_base, "direct_plate_starter_sites", lambda *_, **kw: tuple(sites))
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_, **kw: set(occupied))
    monkeypatch.setattr(ab, "_record_steel_seed_health", lambda *_, **kw: None)
    monkeypatch.setattr(ab, "bring_stage_up", lambda *_, **kw: None)
    monkeypatch.setattr(ab, "_ensure_power_anchor_on_generated_network", lambda *_, **kw: None)
    monkeypatch.setattr(ab, "_diagnose_machines", lambda *_, **kw: None)
    monkeypatch.setattr(ab, "_recover_steel_seed_source", lambda *a: recovery_calls.append(a))

    def fake_submit(_c, _b, _s, plan, project, _emit, *, stage_coverage=None, **kw):
        if stage_coverage is not None:
            stage_coverage()
        submitted.append(plan)
        for item, count in plan_material_bill(plan).items():
            pending[item] = pending.get(item, 0) + count
        remaining_stock = {item: max(0, count - pending.get(item, 0)) for item, count in stock.items()}
        ledger.mark_constructing(project, remaining_stock)
        return {"ok": True}

    def fake_coverage(_c, _b, _s, _f, _plan, _emit, *, reserved_tiles=frozenset()):
        coverage_reserved.append(set(reserved_tiles))

    monkeypatch.setattr(ab, "_submit", fake_submit)
    monkeypatch.setattr(ab, "_ensure_plan_construction_coverage", fake_coverage)
    return SimpleNamespace(
        submitted=submitted,
        coverage_reserved=coverage_reserved,
        recovery_calls=recovery_calls,
    )


def _c0_finite_s206155_ledger(tmp_path):
    """Exact active project shape from C0-finite-s206155 ticks 363833 / 382048."""
    ledger = _ledger(tmp_path, episode_id="C0-finite-s206155")
    stock = {
        "electric-furnace": 41,
        "electric-mining-drill": 4,
        "fast-inserter": 3,
        "inserter": 55,
        "medium-electric-pole": 57,
        "requester-chest": 6,
        "assembling-machine-1": 1,
        "copper-cable": 2005,
        "iron-plate": 20,
        "splitter": 7,
        "transport-belt": 383,
        CHEST: 3,
    }
    ledger.declare(PLASTIC, {CHEST: 1}, stock, target_item="plastic-bar", priority=100)
    ledger.declare(STEEL, {POLE: 2}, stock, target_item="steel-plate", priority=100)
    ledger.declare(
        "paired_mall_electronic-circuit",
        {"assembling-machine-1": 1, "copper-cable": 3, "inserter": 2, "iron-plate": 1,
         CHEST: 1, "requester-chest": 1},
        stock, target_item="electronic-circuit", priority=100,
        compact_cell=CompactCellClaim(((32, 62), "left")),
    )
    ledger.declare(
        "modular_stone-brick_refinery",
        {"electric-furnace": 6, "fast-inserter": 1, "inserter": 12, POLE: 4,
         CHEST: 1, "splitter": 3, "transport-belt": 70},
        stock, priority=50,
    )
    ledger.declare(
        "modular_iron-plate_refinery",
        {"electric-furnace": 6, "fast-inserter": 1, "inserter": 12, POLE: 4,
         CHEST: 1, "splitter": 3, "transport-belt": 186},
        stock, priority=50,
    )
    ledger.declare(
        "prepare_copper-plate_refinery_growth",
        {"electric-furnace": 6, "fast-inserter": 1, "inserter": 12, POLE: 3,
         CHEST: 1, "splitter": 1, "transport-belt": 29},
        stock, priority=50,
    )
    return ledger, stock


def test_default_off_keeps_steel_iron_retirement_wait_before_iron_replacement(tmp_path, monkeypatch):
    ledger, stock = _c0_finite_s206155_ledger(tmp_path)
    state = _iron_state("provisioning", replacement_submitted=False)
    _patch_steel_runtime(monkeypatch, ledger, stock, state=state)
    monkeypatch.setattr(
        live_base, "direct_plate_starter_sites",
        lambda *a, **kw: pytest.fail("disabled independent_steel_seed must not survey mined sites"),
    )
    before = ledger.path.read_bytes()
    bridge = SimpleNamespace(episode_id="C0-finite-s206155", script_output=tmp_path / "script-output")
    with use_session_config(OperationSessionConfig(steel_seed_direct_mining=True)):
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as wait:
            ab._build_compact_steel_seed(object(), bridge, *SCOPE, (10.5, 10.5), (0.0, 0.0), lambda _: None)
    assert wait.value.code == "steel_iron_retirement_wait"
    assert wait.value.details["replacement_submitted"] is False
    assert not ledger.path.with_suffix(".steel-seed.json").exists()
    assert ledger.path.read_bytes() == before


def test_independent_mined_steel_seed_breaks_c0_finite_s206155_cycle_without_pioneer_reliance(
    tmp_path, monkeypatch,
):
    ledger, stock = _c0_finite_s206155_ledger(tmp_path)
    assert ledger.projects["modular_iron-plate_refinery"].state == "supply_wait"
    assert ledger.shortage_targets("modular_iron-plate_refinery", stock) == {CHEST: 5}

    blocked_origin = (20.5, 4.5)
    clean_origin = (40.5, 4.5)
    iron_reservations = {
        "mine_growth": frozenset({(20, 4), (21, 4)}),
        "refinery_growth": frozenset({(5, 5)}),
    }
    state = _iron_state(
        "provisioning", replacement_submitted=False, reservations=iron_reservations,
        pioneer_actions=({"action_type": "place_entity", "entity": "electric-mining-drill",
                          "position": {"x": 16.5, "y": 1.5}},),
    )
    sites = (
        live_base.DirectPlateStarter(blocked_origin, "east", 1),
        live_base.DirectPlateStarter(clean_origin, "east", 1),
    )
    hooks = _patch_steel_runtime(monkeypatch, ledger, stock, state=state, sites=sites)
    monkeypatch.setattr(
        live_base, "run_silent_command",
        lambda *a, **kw: pytest.fail("independent mined steel seed must never scan pioneer belts"),
    )
    monkeypatch.setattr(
        ab, "_verified_iron_pioneer_output",
        lambda *a, **kw: pytest.fail("unsubmitted iron replacement must not check pioneer output"),
    )
    bridge = SimpleNamespace(episode_id="C0-finite-s206155", script_output=tmp_path / "script-output")
    client = SimpleNamespace(command=None)
    cfg = OperationSessionConfig(
        dependency_depth_reservations=True,
        steel_seed_priority=True,
        steel_seed_direct_mining=True,
        independent_steel_seed=True,
    )
    with use_session_config(cfg):
        output = ab._build_compact_steel_seed(client, bridge, *SCOPE, (16.5, 1.5), (0.0, 0.0), lambda _: None)

    assert len(hooks.submitted) == 1
    chosen = hooks.submitted[0]
    assert mined_seed_interfaces(chosen)["drill"]["position"] == {"x": 40.5, "y": 4.5}
    assert output == (50.5, 4.5)
    assert iron_reservations["mine_growth"] <= hooks.coverage_reserved[0]
    assert iron_reservations["refinery_growth"] <= hooks.coverage_reserved[0]
    assert ledger.path.with_suffix(".steel-seed.json").exists()
    assert ledger.projects[PLASTIC].reserved == {CHEST: 1}
    assert ledger.projects["paired_mall_electronic-circuit"].reserved.get(CHEST) == 1
    assert ledger.projects["modular_stone-brick_refinery"].state == "supply_wait"
    assert ledger.projects["modular_iron-plate_refinery"].state == "supply_wait"


@pytest.mark.parametrize("saved_kind", ["belt", "mined_with_recovery"])
@pytest.mark.parametrize("submitted", [False, True])
def test_independent_steel_seed_never_mutates_or_replaces_committed_belt_plan(
    tmp_path, monkeypatch, saved_kind, submitted,
):
    ledger, stock = _c0_finite_s206155_ledger(tmp_path)
    seed_path = ledger.path.with_suffix(".steel-seed.json")
    if saved_kind == "belt":
        saved = dict(steel_seed((12.5, 8.5), "east", mined=False), surface="nauvis", force="player")
    else:
        saved = dict(
            steel_seed((40.5, 4.5), "east", mined=True),
            surface="nauvis", force="player", source_recovery={"version": 1},
        )
    seed_path.write_text(json.dumps(saved, sort_keys=True))
    before_seed = seed_path.read_bytes()
    before_ledger = ledger.path.read_bytes()

    state = _iron_state("provisioning", replacement_submitted=submitted)
    hooks = _patch_steel_runtime(
        monkeypatch, ledger, stock, state=state,
        sites=(live_base.DirectPlateStarter((40.5, 4.5), "east", 1),),
    )
    monkeypatch.setattr(ab, "_verified_iron_pioneer_output", lambda *a: False)
    monkeypatch.setattr(
        live_base, "direct_plate_starter_sites",
        lambda *a, **kw: pytest.fail("committed seed must not be replaced by a new mined survey"),
    )
    bridge = SimpleNamespace(episode_id="C0-finite-s206155", script_output=tmp_path / "script-output")
    cfg = OperationSessionConfig(independent_steel_seed=True, steel_seed_direct_mining=True)
    with use_session_config(cfg):
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as wait:
            ab._build_compact_steel_seed(object(), bridge, *SCOPE, (12.5, 8.5), (0.0, 0.0), lambda _: None)

    assert wait.value.code == "steel_iron_retirement_wait"
    assert seed_path.read_bytes() == before_seed
    assert ledger.path.read_bytes() == before_ledger
    assert not hooks.submitted


def test_independent_steel_seed_resumes_existing_mined_plan_without_pioneer_recovery(tmp_path, monkeypatch):
    ledger, stock = _c0_finite_s206155_ledger(tmp_path)
    saved = dict(steel_seed((40.5, 4.5), "east", mined=True), surface="nauvis", force="player")
    seed_path = ledger.path.with_suffix(".steel-seed.json")
    seed_path.write_text(json.dumps(saved, sort_keys=True))
    before_seed = seed_path.read_bytes()

    state = _iron_state("provisioning", replacement_submitted=False)
    hooks = _patch_steel_runtime(monkeypatch, ledger, stock, state=state)
    bridge = SimpleNamespace(episode_id="C0-finite-s206155", script_output=tmp_path / "script-output")
    cfg = OperationSessionConfig(independent_steel_seed=True, steel_seed_direct_mining=True)
    with use_session_config(cfg):
        output = ab._build_compact_steel_seed(
            SimpleNamespace(command=None), bridge, *SCOPE, (16.5, 1.5), (0.0, 0.0), lambda _: None,
        )

    assert output == (50.5, 4.5)
    assert hooks.submitted == [saved]
    assert not hooks.recovery_calls
    assert seed_path.read_bytes() == before_seed


@pytest.mark.parametrize(
    "case",
    ["no_site", "blocked_by_iron_reservation", "short_drill", "constructing_holds_chest", "only_plastic_chest_left"],
)
def test_independent_steel_seed_refuses_when_unfunded_or_no_legal_site_without_side_effects(
    tmp_path, monkeypatch, case,
):
    ledger, stock = _c0_finite_s206155_ledger(tmp_path)
    sites = (live_base.DirectPlateStarter((40.5, 4.5), "east", 1),)
    reservations = {}
    if case == "no_site":
        sites = ()
    elif case == "blocked_by_iron_reservation":
        reservations = {"mine_growth": frozenset({(40, 4)})}
    elif case == "short_drill":
        stock["electric-mining-drill"] = 0
    elif case == "constructing_holds_chest":
        stock[CHEST] = 2
        ledger.declare(
            "paired_mall_inserter", {CHEST: 1}, stock,
            target_item="inserter", priority=100, hold_until_producing=True,
        )
        ledger.mark_constructing("paired_mall_inserter", stock)
        assert ledger.projects["paired_mall_inserter"].reserved == {CHEST: 1}
        assert ledger.projects[PLASTIC].reserved == {CHEST: 1}
    elif case == "only_plastic_chest_left":
        stock[CHEST] = 1
        ledger.shortage_targets(PLASTIC, stock)
        assert ledger.projects[PLASTIC].reserved == {CHEST: 1}

    before_ledger = ledger.path.read_bytes()
    state = _iron_state("provisioning", replacement_submitted=False, reservations=reservations)
    hooks = _patch_steel_runtime(monkeypatch, ledger, stock, state=state, sites=sites)
    bridge = SimpleNamespace(episode_id="C0-finite-s206155", script_output=tmp_path / "script-output")
    cfg = OperationSessionConfig(
        dependency_depth_reservations=True,
        steel_seed_priority=True,
        steel_seed_direct_mining=True,
        independent_steel_seed=True,
    )
    expected_error = (
        ab.ProductionPrerequisiteDeferred
        if case in {"no_site", "blocked_by_iron_reservation"}
        else MaterialShortage
    )
    with use_session_config(cfg):
        with pytest.raises(expected_error) as exc:
            ab._build_compact_steel_seed(
                SimpleNamespace(command=None), bridge, *SCOPE, (16.5, 1.5), (0.0, 0.0), lambda _: None,
            )

    if expected_error is ab.ProductionPrerequisiteDeferred:
        assert exc.value.code == "steel_iron_retirement_wait"
        assert "independent_mined_fallback" in exc.value.details
    if case == "constructing_holds_chest":
        assert ledger.projects["paired_mall_inserter"].reserved == {CHEST: 1}
    if case == "only_plastic_chest_left":
        assert ledger.projects[PLASTIC].reserved == {CHEST: 1}
    assert not hooks.submitted
    assert not ledger.path.with_suffix(".steel-seed.json").exists()
    assert ledger.path.read_bytes() == before_ledger


@pytest.mark.parametrize("independent_enabled", [False, True])
def test_pioneer_belt_checks_stay_strict_when_iron_submitted_with_empty_pioneer(
    tmp_path, monkeypatch, independent_enabled,
):
    ledger, stock = _c0_finite_s206155_ledger(tmp_path)
    state = _iron_state("provisioning", replacement_submitted=True)
    _patch_steel_runtime(monkeypatch, ledger, stock, state=state, sites=())
    monkeypatch.setattr(ab, "_verified_iron_pioneer_output", lambda *a: False)
    monkeypatch.setattr(
        live_base, "run_silent_command",
        lambda *a, **kw: pytest.fail("empty pioneer must never fall through to pioneer belt scan"),
    )
    bridge = SimpleNamespace(episode_id="C0-finite-s206155", script_output=tmp_path / "script-output")
    cfg = OperationSessionConfig(
        independent_steel_seed=independent_enabled, steel_seed_direct_mining=True,
    )
    with use_session_config(cfg):
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as wait:
            ab._build_compact_steel_seed(object(), bridge, *SCOPE, (16.5, 1.5), (0.0, 0.0), lambda _: None)

    assert wait.value.code == "steel_iron_retirement_wait"
    assert wait.value.details["replacement_submitted"] is True
    assert wait.value.details["waiting_for"] == "verified iron in the pioneer provider"


def test_steel_starter_chest_budget_protects_upstream_chest_and_preserves_bottlenecks(tmp_path, monkeypatch):
    ledger = _ledger(tmp_path, episode_id="budget")
    stock = {
        "electric-furnace": 12,
        "electric-mining-drill": 4,
        "inserter": 20,
        POLE: 20,
        CHEST: 2,
    }
    ledger.declare(PLASTIC, {CHEST: 1}, stock, target_item="plastic-bar", priority=100)
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(ab, "_production_started", lambda *a: False)
    monkeypatch.setattr(ab, "_transferable_or_available_stock", lambda *a: dict(stock))
    monkeypatch.setattr(ab, "_material_sources_and_rates", lambda *a: ({POLE: "stock"}, {POLE: None}))

    # Disabled by default: reserve_steel_starter_power_seed does not alter dependency_budget.
    with use_session_config(OperationSessionConfig()):
        ab._reserve_steel_starter_power_seed(object(), *SCOPE, {"steel-plate": 1}, lambda _: None)
    assert ledger.dependency_budget == {}
    assert ledger.dependency_claimants == ()

    # Enabled: derives the chest count from the canonical steel seed plan and holds it idempotently.
    cfg = OperationSessionConfig(independent_steel_seed=True, steel_seed_direct_mining=True)
    with use_session_config(cfg):
        ab._reserve_steel_starter_power_seed(object(), *SCOPE, {"steel-plate": 1}, lambda _: None)
        ab._reserve_steel_starter_power_seed(object(), *SCOPE, {"steel-plate": 1}, lambda _: None)
    assert ledger.dependency_budget == ab._steel_starter_finite_chest_bill() == {CHEST: 1}
    assert ledger.dependency_claimants == (STEEL,)
    assert ledger.projects[PLASTIC].reserved == {CHEST: 1}

    # A discretionary refinery cannot spend steel's held chest, and its shortage target honestly
    # includes the undeclared dependency hold instead of reporting "need 2, short 0".
    iron = ledger.declare("modular_iron-plate_refinery", {CHEST: 1}, stock, priority=50)
    assert iron.state == "supply_wait"
    assert iron.reserved == {}
    assert ledger.shortage_targets("modular_iron-plate_refinery", stock) == {CHEST: 2}
    with use_session_config(cfg):
        assert ledger.shortage_targets("modular_iron-plate_refinery", stock) == {CHEST: 3}

    # Bottleneck preservation: a 2-chest requirement stays short even if 1 chest is freed.
    big = ledger.declare("two_chest_refinery", {CHEST: 2}, {**stock, CHEST: 1}, priority=50)
    assert big.state == "supply_wait"
    with use_session_config(cfg):
        assert ledger.shortage_targets("two_chest_refinery", {**stock, CHEST: 1}) == {CHEST: 5}
    ledger.fail("two_chest_refinery")

    # Never steals from a committed constructing project holding the only physical chest.
    ledger.declare(
        "committed_mall", {CHEST: 1}, {**stock, CHEST: 1},
        target_item="inserter", priority=50, hold_until_producing=True,
    )
    ledger.mark_constructing("committed_mall", {**stock, CHEST: 1})
    assert ledger.projects["committed_mall"].reserved == {CHEST: 1}
    assert ledger.allocatable_stock({**stock, CHEST: 1}, claimant=STEEL)[CHEST] == 0
    ledger.complete("committed_mall")

    # Submitting the independent steel seed spends its held chest and releases the budget hold cleanly.
    state = _iron_state("provisioning", replacement_submitted=False)
    _patch_steel_runtime(
        monkeypatch, ledger, stock, state=state,
        sites=(live_base.DirectPlateStarter((40.5, 4.5), "east", 1),),
    )
    bridge = SimpleNamespace(episode_id="budget", script_output=tmp_path / "script-output")
    with use_session_config(cfg):
        ab._build_compact_steel_seed(
            SimpleNamespace(command=None), bridge, *SCOPE, (16.5, 1.5), (0.0, 0.0), lambda _: None,
        )
    assert ledger.dependency_budget == {}
    assert ledger.dependency_claimants == ()
    assert ledger.projects[PLASTIC].reserved == {CHEST: 1}

    # Defensive cleanup when steel is already producing.
    ledger.set_dependency_budget({CHEST: 1}, claimants=(STEEL,))
    monkeypatch.setattr(ab, "_production_started", lambda *a: True)
    with use_session_config(cfg):
        ab._reserve_steel_starter_power_seed(object(), *SCOPE, {"steel-plate": 1}, lambda _: None)
    assert ledger.dependency_budget == {}
    assert ledger.dependency_claimants == ()

    from orchestrator.operation_session import DeterministicSession

    ledger.set_dependency_budget({CHEST: 2}, claimants=(PLASTIC, STEEL))
    with use_session_config(cfg):
        result = DeterministicSession._reserve_steel_seed(SimpleNamespace(client=object()))
    assert result["code"] == "seed_producing"
    assert ledger.dependency_budget == {CHEST: 1}
    assert ledger.dependency_claimants == (PLASTIC,)


def test_retiring_iron_pioneer_protected_for_belt_and_preferred_mined_until_released(tmp_path, monkeypatch):
    pioneer = (
        {"action_type": "place_entity", "entity": "electric-furnace", "position": {"x": 10.5, "y": 7.5}},
        {"action_type": "place_entity", "entity": "electric-mining-drill", "position": {"x": 20.5, "y": 4.5}},
    )
    sites = (
        live_base.DirectPlateStarter((20.5, 4.5), "east", 1),
        live_base.DirectPlateStarter((40.5, 4.5), "east", 1),
    )
    monkeypatch.setattr(ab, "_verified_iron_pioneer_output", lambda *a: True)
    monkeypatch.setattr(live_base, "run_silent_command", lambda *a, **kw: "[[10.5, 10.5]]")

    def run_case(tag: str, lifecycle: str, *, direct_mining: bool = False):
        ledger, stock = _c0_finite_s206155_ledger(tmp_path / tag)
        stock[CHEST] = 10
        state = _iron_state(lifecycle, replacement_submitted=True, pioneer_actions=pioneer)
        hooks = _patch_steel_runtime(monkeypatch, ledger, stock, state=state, sites=sites)
        bridge = SimpleNamespace(episode_id=tag, script_output=tmp_path / tag / "script-output")
        with use_session_config(OperationSessionConfig(steel_seed_direct_mining=direct_mining)):
            output = ab._build_compact_steel_seed(object(), bridge, *SCOPE, (10.5, 10.5), (10.5, 10.5), lambda _: None)
        return output, hooks

    belt_out, belt_hooks = run_case("retiring-belt", "retiring")
    assert belt_out == (16.5, 10.5) and {(10, 7), (20, 4)} <= belt_hooks.coverage_reserved[0]

    mined_out, mined_hooks = run_case("retiring-preferred", "retiring", direct_mining=True)
    assert mined_seed_interfaces(mined_hooks.submitted[0])["drill"]["position"] == {"x": 40.5, "y": 4.5}
    assert mined_out == (50.5, 4.5)

    released_out, _ = run_case("released-belt", "released")
    assert released_out == (10.5, 4.5)


def test_non_independent_mined_fallback_preserves_retiring_pioneer_and_reservations(tmp_path, monkeypatch):
    ledger, stock = _c0_finite_s206155_ledger(tmp_path)
    stock[CHEST] = 10
    state = _iron_state(
        "retiring", replacement_submitted=True,
        reservations={"mine_growth": frozenset({(20, 4)})},
        pioneer_actions=({"action_type": "place_entity", "entity": "electric-furnace",
                          "position": {"x": 30.5, "y": 4.5}},),
    )
    sites = (
        live_base.DirectPlateStarter((20.5, 4.5), "east", 1),
        live_base.DirectPlateStarter((30.5, 4.5), "east", 1),
        live_base.DirectPlateStarter((45.5, 4.5), "east", 1),
    )
    hooks = _patch_steel_runtime(monkeypatch, ledger, stock, state=state, sites=sites)
    monkeypatch.setattr(ab, "_verified_iron_pioneer_output", lambda *a: True)
    monkeypatch.setattr(live_base, "run_silent_command", lambda *a, **kw: "[]")
    bridge = SimpleNamespace(episode_id="retiring-fallback", script_output=tmp_path / "script-output")
    with use_session_config(OperationSessionConfig()):
        output = ab._build_compact_steel_seed(object(), bridge, *SCOPE, (10.5, 10.5), (10.5, 10.5), lambda _: None)
    assert mined_seed_interfaces(hooks.submitted[0])["drill"]["position"] == {"x": 45.5, "y": 4.5}
    assert output == (55.5, 4.5) and {(20, 4), (30, 4)} <= hooks.coverage_reserved[0]


def test_retiring_iron_preserves_existing_persisted_steel_seed(tmp_path, monkeypatch):
    ledger, stock = _c0_finite_s206155_ledger(tmp_path)
    stock[CHEST] = 10
    saved = dict(steel_seed((10.5, 10.5), "north", pole_side=-1), surface="nauvis", force="player")
    seed_path = ledger.path.with_suffix(".steel-seed.json")
    seed_path.write_text(json.dumps(saved, sort_keys=True))
    before = seed_path.read_bytes()
    state = _iron_state(
        "retiring", replacement_submitted=True,
        pioneer_actions=({"action_type": "place_entity", "entity": "electric-furnace",
                          "position": {"x": 10.5, "y": 7.5}},),
    )
    hooks = _patch_steel_runtime(monkeypatch, ledger, stock, state=state)
    monkeypatch.setattr(ab, "_verified_iron_pioneer_output", lambda *a: True)
    monkeypatch.setattr(live_base, "run_silent_command", lambda *a, **kw: pytest.fail("persisted seed must not resurvey"))
    bridge = SimpleNamespace(episode_id="C0-finite-s206155", script_output=tmp_path / "script-output")
    with use_session_config(OperationSessionConfig()):
        output = ab._build_compact_steel_seed(object(), bridge, *SCOPE, (10.5, 10.5), (10.5, 10.5), lambda _: None)
    assert output == (10.5, 4.5) and hooks.submitted == [saved] and seed_path.read_bytes() == before
