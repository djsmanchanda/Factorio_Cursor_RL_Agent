# Path: tests/test_funded_direct_ladder_batch.py | Purpose: Focused deterministic regressions for ops_funded_direct_ladder_batch (allow bounded finite mall batch past missing transitive chemical rung when complete direct bill is provably spendable).
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import finite_mall
from orchestrator import science_feedstocks
from orchestrator.mall_bootstrap import MallBootstrapLoan
from orchestrator.material_reservations import MaterialReservationLedger
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig, use_session_bridge, use_session_config
from training.laya_clean_runner import ROOT, Settings
from training.laya_variants import apply

pytestmark = pytest.mark.deterministic

SCOPE = ("nauvis", "player")
REF = (3.0, -1.0)
OFF = OperationSessionConfig(funded_direct_ladder_batch=False)
ON = OperationSessionConfig(funded_direct_ladder_batch=True)
ON_EXCL_SCI = OperationSessionConfig(
    funded_direct_ladder_batch=True,
    exclude_science_feedstock_chemical=True,
)

# Real owned mall half for REF=(3.0, -1.0):
#   origin=(57, 31), side="left" -> assembler (58.5, 32.5), requester (61.5, 32.5), provider (61.5, 31.5)
MALL_ORIGIN = (57, 31)
MALL_ASSEMBLER = (58.5, 32.5)
MALL_REQUESTER = (61.5, 32.5)
MALL_PROVIDER = (61.5, 31.5)
SCIENCE_ASSEMBLER = (-18.5, -65.5)
SCIENCE_PLASTIC_PLANT = (-42.5, 19.5)

RECIPES = {
    "passive-provider-chest": {
        "machine": "assembling-machine-2",
        "ingredients": ["electronic-circuit", "advanced-circuit", "steel-chest"],
        "amounts": [3, 1, 1],
        "product_amount": 1,
        "craft_time": 0.5,
    },
    "substation": {
        "machine": "assembling-machine-2",
        "ingredients": ["steel-plate", "advanced-circuit", "copper-plate"],
        "amounts": [10, 5, 5],
        "product_amount": 1,
        "craft_time": 0.5,
    },
    "construction-robot": {
        "machine": "assembling-machine-2",
        "ingredients": ["flying-robot-frame", "electronic-circuit"],
        "amounts": [1, 2],
        "product_amount": 1,
        "craft_time": 0.5,
    },
    "flying-robot-frame": {
        "machine": "assembling-machine-2",
        "ingredients": ["electric-engine-unit", "battery", "steel-plate", "electronic-circuit"],
        "amounts": [1, 2, 1, 3],
        "product_amount": 1,
        "craft_time": 20.0,
    },
    "battery": {
        "machine": "chemical-plant",
        "ingredients": ["iron-plate", "copper-plate", "sulfuric-acid"],
        "amounts": [1, 1, 20],
        "fluid_ingredients": ["sulfuric-acid"],
        "product_amount": 1,
        "craft_time": 4.0,
    },
    "advanced-circuit": {
        "machine": "assembling-machine-2",
        "ingredients": ["electronic-circuit", "plastic-bar", "copper-cable"],
        "amounts": [2, 2, 4],
        "product_amount": 1,
        "craft_time": 6.0,
    },
    "steel-chest": {
        "machine": "assembling-machine-1",
        "ingredients": ["steel-plate"],
        "amounts": [8],
        "product_amount": 1,
        "craft_time": 0.5,
    },
    "electronic-circuit": {
        "machine": "assembling-machine-1",
        "ingredients": ["iron-plate", "copper-cable"],
        "amounts": [1, 3],
        "product_amount": 1,
        "craft_time": 0.5,
    },
    "copper-cable": {
        "machine": "assembling-machine-1",
        "ingredients": ["copper-plate"],
        "amounts": [1],
        "product_amount": 2,
        "craft_time": 0.5,
    },
    "transport-belt": {
        "machine": "assembling-machine-1",
        "ingredients": ["iron-gear-wheel", "iron-plate"],
        "amounts": [1, 1],
        "product_amount": 2,
        "craft_time": 0.5,
    },
    "plastic-bar": {
        "machine": "chemical-plant",
        "ingredients": ["coal", "petroleum-gas"],
        "amounts": [1, 20],
        "fluid_ingredients": ["petroleum-gas"],
        "product_amount": 2,
        "craft_time": 1.0,
    },
    "sulfuric-acid": {
        "machine": "chemical-plant",
        "ingredients": ["sulfur", "iron-plate", "water"],
        "amounts": [5, 1, 100],
        "fluid_ingredients": ["water"],
        "product_amount": 50,
        "craft_time": 1.0,
    },
    "sulfur": {
        "machine": "chemical-plant",
        "ingredients": ["petroleum-gas", "water"],
        "amounts": [30, 30],
        "fluid_ingredients": ["petroleum-gas", "water"],
        "product_amount": 2,
        "craft_time": 1.0,
    },
    "low-density-structure": {
        "machine": "assembling-machine-2",
        "ingredients": ["steel-plate", "copper-plate", "plastic-bar"],
        "amounts": [2, 20, 5],
        "product_amount": 1,
        "craft_time": 15.0,
    },
    "processing-unit": {
        "machine": "assembling-machine-2",
        "ingredients": ["electronic-circuit", "advanced-circuit", "sulfuric-acid"],
        "amounts": [20, 2, 5],
        "fluid_ingredients": ["sulfuric-acid"],
        "product_amount": 1,
        "craft_time": 10.0,
    },
}

# W4 C0-funding-s206151 d814 & d872 direct stock snapshots for passive-provider-chest (target=4).
D814_STOCK = {
    "passive-provider-chest": 0,
    "electronic-circuit": 21,
    "advanced-circuit": 4,
    "steel-chest": 4,
    "transport-belt": 40,
}
D872_STOCK = {
    "passive-provider-chest": 0,
    "electronic-circuit": 7,
    "advanced-circuit": 4,
    "steel-chest": 4,
    "transport-belt": 40,
}


def _live_client():
    return SimpleNamespace(command=lambda *_a, **_k: "")


def test_flag_is_default_off_and_wired_through_every_layer():
    assert OperationSessionConfig().funded_direct_ladder_batch is False
    assert Settings().ops_funded_direct_ladder_batch is False
    assert DeterministicSession.funded_direct_ladder_batch_enabled is False

    session = DeterministicSession.__new__(DeterministicSession)
    session.funded_direct_ladder_batch_enabled = True
    assert session.config.funded_direct_ladder_batch is True

    runner = (ROOT / "training/laya_ops_runner.py").read_text()
    assert "session.funded_direct_ladder_batch_enabled = settings.ops_funded_direct_ladder_batch" in runner
    assert '("ops_funded_direct_ladder_batch", settings.ops_funded_direct_ladder_batch)' in runner

    settings, _policy, _runtime = apply({
        "version": "1.0.0",
        "variant_id": "test-funded-direct-ladder-batch",
        "description": "test wiring",
        "settings": {"ops_funded_direct_ladder_batch": True},
    })
    assert settings.ops_funded_direct_ladder_batch is True


@pytest.fixture
def ladder_world(monkeypatch, tmp_path: Path):
    for name, spec in RECIPES.items():
        monkeypatch.setitem(ab.LINE_RECIPES, name, spec)
    ledger = MaterialReservationLedger(tmp_path / "out", episode_id="w4-ppc", surface="nauvis", force="player")
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a, **_k: False)
    monkeypatch.setattr(ab, "_metal_starter_transition_complete", lambda *_a, **_k: True)
    monkeypatch.setattr(ab, "_emit_oil_kit_cap_if_armed", lambda *_a, **_k: None)
    monkeypatch.setattr(ab, "_rationed_mall_spare_target", lambda _c, _s, _f, _i, target: target + 6)
    monkeypatch.setattr(ab, "_rationed_mall_completion_target", lambda _c, _s, _f, _i, target: target)
    monkeypatch.setattr(ab, "_bootstrap_demand_cell_affordable",
                        lambda *_a, **_k: pytest.fail("must not admit a permanent cell"))

    state = {
        "transferable": dict(D814_STOCK),
        "available": dict(D814_STOCK),
        "pending": {},
        "loans": [],
        "started": {"plastic-bar": False, "advanced-circuit": False, "sulfur": False, "sulfuric-acid": False},
        "emitted": [],
        "starts": [],
    }

    monkeypatch.setattr(ab.live_base, "transferable_items", lambda *_a, **_k: dict(state["transferable"]))
    monkeypatch.setattr(ab.live_base, "available_items", lambda *_a, **_k: dict(state["available"]))
    monkeypatch.setattr(ab.live_base, "pending_construction_items", lambda *_a, **_k: dict(state["pending"]))
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *_a, **_k: list(state["loans"]))
    monkeypatch.setattr(
        ab, "_chemical_capability_started",
        lambda _c, _s, _f, rung, **_k: state["started"].get(rung, True),
    )

    def fake_start(_c, _b, _s, _f, item, target, _ref, _emit, **kwargs):
        state["starts"].append((item, target, kwargs.get("spare_target_count")))
        return f"borrowed mall half for {item}={target}"

    monkeypatch.setattr(ab, "_start_bootstrap_loan", fake_start)
    return state, ledger


def test_off_preserves_w4_d814_chemical_handoff(ladder_world):
    state, _ledger = ladder_world
    client = _live_client()
    with use_session_config(OFF):
        assert ab._unfunded_ladder_ingredient(client, *SCOPE, "passive-provider-chest", 4) == "plastic-bar"
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as exc:
            ab._rationed_mall_batch(client, None, *SCOPE, "passive-provider-chest", 4, REF, state["emitted"].append)
    assert exc.value.code == "chemical_capability_handoff"
    assert exc.value.details == {"target": "passive-provider-chest", "rung": "plastic-bar"}
    assert state["starts"] == []


def test_on_admits_w4_d814_bounded_finite_loan_without_spares_or_permanent_cell(ladder_world):
    state, _ledger = ladder_world
    client = _live_client()
    with use_session_config(ON):
        assert ab._unfunded_ladder_ingredient(client, *SCOPE, "passive-provider-chest", 4) is None
        assert ab._rationed_mall_batch(
            client, None, *SCOPE, "passive-provider-chest", 4, REF, state["emitted"].append,
        ) is True
    assert state["starts"] == [("passive-provider-chest", 4, 4)]
    assert any("FUNDED DIRECT LADDER BATCH (ops_funded_direct_ladder_batch)" in line for line in state["emitted"])


def test_on_end_to_end_loan_selection_protects_science_producers_and_standing_gates(monkeypatch, tmp_path: Path):
    """End-to-end: science-only plastic plant stays excluded, science assembler is never borrowed, owned mall half runs exact 4-craft step."""
    for name, spec in RECIPES.items():
        monkeypatch.setitem(ab.LINE_RECIPES, name, spec)
    ledger = MaterialReservationLedger(tmp_path / "out", episode_id="w4-e2e", surface="nauvis", force="player")
    bridge = SimpleNamespace(episode_id="w4-e2e", script_output=tmp_path / "out")
    client = _live_client()
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a, **_k: False)
    monkeypatch.setattr(ab, "_metal_starter_transition_complete", lambda *_a, **_k: True)
    monkeypatch.setattr(ab, "_emit_oil_kit_cap_if_armed", lambda *_a, **_k: None)
    monkeypatch.setattr(ab, "_rationed_mall_spare_target", lambda _c, _s, _f, _i, target: target + 6)
    monkeypatch.setattr(ab, "_rationed_mall_completion_target", lambda _c, _s, _f, _i, target: target)
    monkeypatch.setattr(ab, "_bootstrap_demand_cell_affordable",
                        lambda *_a, **_k: pytest.fail("must not admit permanent demand cell"))

    # Science-only plastic chemical plant is excluded from mall capability; science belt assembler sits outside the mall.
    monkeypatch.setattr(
        science_feedstocks, "owned_chemical_machine_positions",
        lambda _b, _s, _f, recipe: {SCIENCE_PLASTIC_PLANT} if recipe == "plastic-bar" else set(),
    )

    early_rungs = frozenset({"pipe", "steel-plate", "chemical-plant", "oil-refinery", "offshore-pump", "pumpjack"})
    monkeypatch.setattr(ab, "_chemical_rung_credit_mode", lambda *_a, **_k: None)

    def fake_find_line(_c, _s, _f, recipe, machine, *, include_ghosts=True, exclude_positions=()):
        excluded = set(exclude_positions)
        if recipe in early_rungs:
            return SimpleNamespace(
                recipe=recipe, machine_count=1, working_count=1,
                produced_count=10, machine_positions=((10.5, 10.5),),
            )
        if recipe == "plastic-bar" and machine == "chemical-plant":
            positions = [p for p in (SCIENCE_PLASTIC_PLANT,) if p not in excluded]
            if not positions:
                return None
            return SimpleNamespace(
                recipe=recipe, machine_count=len(positions), working_count=len(positions),
                produced_count=50, machine_positions=tuple(positions),
            )
        if recipe == "transport-belt" and machine == "assembling-machine-1":
            # Both a science-only belt assembler outside the mall and one owned mall half exist.
            positions = (SCIENCE_ASSEMBLER, MALL_ASSEMBLER)
            return SimpleNamespace(
                recipe=recipe, machine_count=2, working_count=2,
                produced_count=200, machine_positions=positions,
            )
        return None

    entities = {
        MALL_ASSEMBLER: {"name": "assembling-machine-1", "position": MALL_ASSEMBLER, "force": "player"},
        MALL_REQUESTER: {"name": "requester-chest", "position": MALL_REQUESTER, "force": "player"},
        MALL_PROVIDER: {"name": "passive-provider-chest", "position": MALL_PROVIDER, "force": "player"},
        SCIENCE_ASSEMBLER: {"name": "assembling-machine-1", "position": SCIENCE_ASSEMBLER, "force": "player"},
    }
    monkeypatch.setattr(ab.live_base, "find_line", fake_find_line)
    monkeypatch.setattr(ab.live_base, "entity_at", lambda _c, _s, pos: entities.get(tuple(pos)))
    monkeypatch.setattr(ab.live_base, "transferable_items", lambda *_a, **_k: dict(D814_STOCK))
    monkeypatch.setattr(ab.live_base, "available_items", lambda *_a, **_k: dict(D814_STOCK))
    monkeypatch.setattr(ab.live_base, "pending_construction_items", lambda *_a, **_k: {})
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *_a, **_k: [])
    monkeypatch.setattr(ab, "mall_slot_uses_shared_provider", lambda *_a, **_k: False)
    monkeypatch.setattr(ab, "_bootstrap_loan_products_finished", lambda *_a, **_k: 12)
    monkeypatch.setattr(ab, "_prune_stale_loan_side_groups", lambda *_a, **_k: None)

    submitted: list[tuple[str, dict]] = []
    monkeypatch.setattr(
        ab, "_submit",
        lambda _c, _b, _s, plan, label, _emit: submitted.append((label, plan)),
    )

    emitted: list[str] = []
    with use_session_config(ON_EXCL_SCI), use_session_bridge(bridge):
        # Science-only plastic chemical plant is STILL not counted as mall capability.
        assert ab._chemical_capability_started(client, *SCOPE, "plastic-bar", bridge=bridge) is False
        # Standing chemical ladder gate for advanced-circuit is NOT relaxed.
        assert ab._missing_chemical_ladder_predecessor(client, *SCOPE, "advanced-circuit", bridge=bridge) == "plastic-bar"
        # Finite batch for passive-provider-chest succeeds on the owned mall half, never touching the science assembler.
        assert ab._rationed_mall_batch(
            client, bridge, *SCOPE, "passive-provider-chest", 4, REF, emitted.append,
        ) is True

    assert len(submitted) == 1
    label, plan = submitted[0]
    assert label == "bootstrap_loan_passive-provider-chest"
    actions = [action for phase in plan["phases"] for action in phase["actions"]]
    configured_positions = {tuple(a["position"].values()) for a in actions if "position" in a}
    assert SCIENCE_ASSEMBLER not in configured_positions
    assert MALL_ASSEMBLER in configured_positions
    assert MALL_REQUESTER in configured_positions
    # Exact 4-craft finite bill, no spare headroom.
    machine_cfg = next(a for a in actions if tuple(a["position"].values()) == MALL_ASSEMBLER)
    requester_cfg = next(a for a in actions if tuple(a["position"].values()) == MALL_REQUESTER)
    assert machine_cfg["recipe"] == "passive-provider-chest"
    assert machine_cfg["logistic_condition"]["constant"] == 4
    assert ":4:4:left:passive-provider-chest:4:" in requester_cfg["logistic_sections"][0]["group"]


def test_on_does_not_promote_completed_loan_while_chemical_rung_unstarted(monkeypatch, tmp_path: Path):
    for name, spec in RECIPES.items():
        monkeypatch.setitem(ab.LINE_RECIPES, name, spec)
    ledger = MaterialReservationLedger(tmp_path / "out", episode_id="w4-nopromote", surface="nauvis", force="player")
    client = _live_client()
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(ab, "_chemical_capability_started", lambda _c, _s, _f, rung, **_k: False)
    monkeypatch.setattr(ab.live_base, "transferable_items", lambda *_a, **_k: {"passive-provider-chest": 4})
    monkeypatch.setattr(ab.live_base, "available_items", lambda *_a, **_k: {"passive-provider-chest": 4})
    monkeypatch.setattr(ab.live_base, "pending_construction_items", lambda *_a, **_k: {})
    monkeypatch.setattr(ab, "_bootstrap_loan_products_finished", lambda *_a, **_k: 16)
    # Even when the host has surplus capacity (2 > 1), a core-mall loan must restore rather than promote.
    monkeypatch.setattr(ab, "_mall_promotion_host_surplus", lambda *_a, **_k: (2, 1))
    monkeypatch.setattr(ab, "promote_bootstrap_loan_plan",
                        lambda *_a, **_k: pytest.fail("must not promote to permanent cell"))

    restored: list[str] = []
    monkeypatch.setattr(
        ab, "_restore_bootstrap_loan",
        lambda _c, _b, _s, _f, loan, _emit, *, reason, **_k: restored.append(reason),
    )

    loan = MallBootstrapLoan(
        original_recipe="transport-belt",
        target_item="passive-provider-chest",
        target_count=4,
        side="left",
        requester_position=MALL_REQUESTER,
        current_recipe="passive-provider-chest",
        spare_target_count=4,
        step_recipe="passive-provider-chest",
        step_target_count=4,
        step_baseline_finished=12,
        step_required_crafts=4,
    )
    with use_session_config(ON):
        result = ab._advance_bootstrap_loan(
            client, None, *SCOPE, loan, lambda _m: None,
            preempt_for=None, reference_point=REF, release_when_met=False,
        )
    assert "restored" in result
    assert len(restored) == 1
    assert "chemical ladder capability is unstarted" in restored[0]


def test_d872_partial_direct_coverage_never_admits_full_batch(ladder_world):
    """W4 C0-funding-s206151 d872: target=4 with EC=7 (only 2 crafts), AC=4, steel-chest=4 must NOT admit."""
    state, _ledger = ladder_world
    state["transferable"] = dict(D872_STOCK)
    state["available"] = dict(D872_STOCK)
    client = _live_client()
    with use_session_config(ON):
        assert ab._unfunded_ladder_ingredient(client, *SCOPE, "passive-provider-chest", 4) == "plastic-bar"
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as exc:
            ab._rationed_mall_batch(client, None, *SCOPE, "passive-provider-chest", 4, REF, state["emitted"].append)
    assert exc.value.code == "chemical_capability_handoff"
    assert state["starts"] == []


def test_remaining_crafts_respect_target_and_existing_transferable_stock(ladder_world):
    """If 2 chests are already transferable toward target=4, only 2 remaining crafts (6 EC, 2 AC, 2 steel-chest) are required."""
    state, _ledger = ladder_world
    state["transferable"] = {
        "passive-provider-chest": 2,
        "electronic-circuit": 7,
        "advanced-circuit": 2,
        "steel-chest": 2,
    }
    state["available"] = dict(state["transferable"])
    client = _live_client()
    with use_session_config(ON):
        assert ab._unfunded_ladder_ingredient(client, *SCOPE, "passive-provider-chest", 4) is None
        assert ab._rationed_mall_batch(
            client, None, *SCOPE, "passive-provider-chest", 4, REF, state["emitted"].append,
        ) is True
        # Raising target to 5 (3 remaining crafts = 9 EC, 3 AC, 3 steel-chest) is NOT covered and parks.
        assert ab._unfunded_ladder_ingredient(client, *SCOPE, "passive-provider-chest", 5) == "plastic-bar"
    assert state["starts"] == [("passive-provider-chest", 4, 4)]


def test_locked_wip_stock_is_not_counted_as_spendable(ladder_world):
    state, _ledger = ladder_world
    # 21 EC available globally, but 14 are locked in requester chests (only 7 transferable).
    state["transferable"] = {**D814_STOCK, "electronic-circuit": 7}
    state["available"] = dict(D814_STOCK)
    client = _live_client()
    with use_session_config(ON):
        assert ab._unfunded_ladder_ingredient(client, *SCOPE, "passive-provider-chest", 4) == "plastic-bar"


def test_foreign_ledger_holds_budget_and_pending_ghosts_block_admission(ladder_world):
    state, ledger = ladder_world
    client = _live_client()

    # 1) Pending construction ghost consumes 1 steel-chest -> only 3/4 remain.
    state["pending"] = {"steel-chest": 1}
    with use_session_config(ON):
        assert ab._unfunded_ladder_ingredient(client, *SCOPE, "passive-provider-chest", 4) == "plastic-bar"
    state["pending"] = {}

    # 2) Foreign ledger hold reserves 10 EC -> only 11/12 remain.
    ledger.declare(
        "other:project",
        {"electronic-circuit": 10},
        state["transferable"],
        priority=10,
    )
    with use_session_config(ON):
        assert ab._unfunded_ladder_ingredient(client, *SCOPE, "passive-provider-chest", 4) == "plastic-bar"
    ledger.complete("other:project")

    # 3) Unclaimed dependency budget reserves 10 EC -> only 11/12 remain.
    ledger.set_dependency_budget({"electronic-circuit": 10}, claimants=("other:claimant",))
    with use_session_config(ON):
        assert ab._unfunded_ladder_ingredient(client, *SCOPE, "passive-provider-chest", 4) == "plastic-bar"
    ledger.set_dependency_budget({}, claimants=())

    # 4) Once holds, budget and pending ghosts clear, d814 is spendable again.
    with use_session_config(ON):
        assert ab._unfunded_ladder_ingredient(client, *SCOPE, "passive-provider-chest", 4) is None


@pytest.mark.parametrize("field", ["surface", "force"])
def test_foreign_ledger_scope_fails_closed_without_consulting_ledger(ladder_world, monkeypatch, field):
    _state, ledger = ladder_world
    monkeypatch.setattr(ledger, field, "other")
    monkeypatch.setattr(ledger, "preview_allocatable_stock", lambda *_a, **_k: pytest.fail("foreign ledger consulted"))
    client = _live_client()
    with use_session_config(ON):
        assert ab._unfunded_ladder_ingredient(client, *SCOPE, "passive-provider-chest", 4) == "plastic-bar"


def test_uncertain_telemetry_fails_closed(ladder_world, monkeypatch):
    client = _live_client()

    # Unreadable pending ghosts fail closed.
    monkeypatch.setattr(ab.live_base, "pending_construction_items",
                        lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("rcon timeout")))
    with use_session_config(ON):
        assert ab._unfunded_ladder_ingredient(client, *SCOPE, "passive-provider-chest", 4) == "plastic-bar"

    # Unreadable transferable stock fails closed.
    monkeypatch.setattr(ab.live_base, "pending_construction_items", lambda *_a, **_k: {})
    monkeypatch.setattr(ab.live_base, "transferable_items",
                        lambda *_a, **_k: (_ for _ in ()).throw(OSError("rcon dropped")))
    with use_session_config(ON):
        assert ab._unfunded_ladder_ingredient(client, *SCOPE, "passive-provider-chest", 4) == "plastic-bar"

    # Unreadable capability observation still raises capability_observation_wait.
    monkeypatch.setattr(ab.live_base, "transferable_items", lambda *_a, **_k: dict(D814_STOCK))
    monkeypatch.setattr(ab, "_chemical_capability_started",
                        lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("survey error")))
    with use_session_config(ON), pytest.raises(ab.ProductionPrerequisiteDeferred) as exc:
        ab._unfunded_ladder_ingredient(client, *SCOPE, "passive-provider-chest", 4)
    assert exc.value.code == "capability_observation_wait"


def test_general_recipe_and_direct_rung_or_fluid_boundaries(ladder_world):
    """Works generally for any solid assembler recipe with transitive chemical rungs; never bypasses direct rungs or fluid recipes."""
    state, _ledger = ladder_world
    client = _live_client()

    # General solid recipe (construction-robot) has transitive sulfur/sulfuric-acid via flying-robot-frame -> battery.
    state["transferable"] = {"flying-robot-frame": 3, "electronic-circuit": 6, "construction-robot": 0}
    state["available"] = dict(state["transferable"])
    with use_session_config(ON):
        assert ab._unfunded_ladder_ingredient(client, *SCOPE, "construction-robot", 3) is None
        # Short by 1 EC -> blocked.
        state["transferable"]["electronic-circuit"] = 5
        assert ab._unfunded_ladder_ingredient(client, *SCOPE, "construction-robot", 3) == "sulfur"

    # Fluid-ingredient recipe (processing-unit) is NEVER admitted even with abundant solid inputs.
    state["transferable"] = {"electronic-circuit": 100, "advanced-circuit": 20, "processing-unit": 0}
    state["available"] = dict(state["transferable"])
    with use_session_config(ON):
        assert ab._unfunded_ladder_ingredient(client, *SCOPE, "processing-unit", 1) == "plastic-bar"

    # Direct unstarted plastic-bar ingredient (low-density-structure) with short plastic-bar stays blocked.
    state["transferable"] = {"steel-plate": 20, "copper-plate": 100, "plastic-bar": 2, "low-density-structure": 0}
    state["available"] = dict(state["transferable"])
    with use_session_config(ON):
        assert ab._unfunded_ladder_ingredient(client, *SCOPE, "low-density-structure", 1) == "plastic-bar"


def test_already_owned_loan_is_preserved_after_inputs_move_to_requester(ladder_world, monkeypatch):
    """Once a funded direct loan owns its cell and bots pull its inputs into the requester, it keeps advancing."""
    state, _ledger = ladder_world
    # Inputs left transferable storage and are now inside the loan's requester chest.
    state["transferable"] = {"passive-provider-chest": 0, "electronic-circuit": 0, "advanced-circuit": 0, "steel-chest": 0}
    state["available"] = dict(D814_STOCK)
    loan = MallBootstrapLoan(
        original_recipe="transport-belt",
        target_item="passive-provider-chest",
        target_count=4,
        side="left",
        requester_position=MALL_REQUESTER,
        current_recipe="passive-provider-chest",
        spare_target_count=4,
        step_recipe="passive-provider-chest",
        step_target_count=4,
        step_baseline_finished=12,
        step_required_crafts=4,
    )
    state["loans"] = [loan]
    client = _live_client()

    # Preserved even without loan_input_recovery.
    with use_session_config(ON):
        assert ab._rationed_mall_batch(
            client, None, *SCOPE, "passive-provider-chest", 4, REF, state["emitted"].append,
        ) is True
    assert state["starts"] == [("passive-provider-chest", 4, 4)]

    # And preserved with loan_input_recovery enabled (serviced directly before ladder check).
    submitted: list[str] = []
    monkeypatch.setattr(ab, "_submit_bootstrap_loan", lambda _c, _b, _s, _f, l, _e, **_k: submitted.append(l.target_item) or "serviced")
    with use_session_config(OperationSessionConfig(funded_direct_ladder_batch=True, loan_input_recovery=True)):
        assert ab._rationed_mall_batch(
            client, None, *SCOPE, "passive-provider-chest", 4, REF, state["emitted"].append,
        ) is True
    assert submitted == ["passive-provider-chest"]


def test_proposed_loan_refuses_prereq_step_when_chemical_rung_unstarted(monkeypatch, tmp_path: Path):
    """If stock drops before step planning and a fresh proposed loan tries to descend into a prerequisite, refuse without mutating donor."""
    for name, spec in RECIPES.items():
        monkeypatch.setitem(ab.LINE_RECIPES, name, spec)
    ledger = MaterialReservationLedger(tmp_path / "out", episode_id="w4-race", surface="nauvis", force="player")
    client = _live_client()
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(ab, "_chemical_capability_started", lambda _c, _s, _f, rung, **_k: False)
    # EC covers 4 crafts, AC covers 4 crafts, but steel-chest dropped to 2 -> next_bootstrap_step descends to steel-chest.
    stock = {"passive-provider-chest": 0, "electronic-circuit": 21, "advanced-circuit": 4, "steel-chest": 2, "steel-plate": 32}
    monkeypatch.setattr(ab.live_base, "transferable_items", lambda *_a, **_k: dict(stock))
    monkeypatch.setattr(ab.live_base, "available_items", lambda *_a, **_k: dict(stock))
    monkeypatch.setattr(ab.live_base, "pending_construction_items", lambda *_a, **_k: {})
    monkeypatch.setattr(ab, "_bootstrap_loan_products_finished", lambda *_a, **_k: 5)
    monkeypatch.setattr(ab, "_emit_loan_cell_telemetry", lambda *_a, **_k: None)
    monkeypatch.setattr(ab, "_submit", lambda *_a, **_k: pytest.fail("donor must not be mutated"))

    proposed = MallBootstrapLoan(
        original_recipe="transport-belt",
        target_item="passive-provider-chest",
        target_count=4,
        side="left",
        requester_position=MALL_REQUESTER,
        current_recipe="transport-belt",
        spare_target_count=4,
        proposed=True,
    )
    with use_session_config(ON), pytest.raises(ab.ProductionPrerequisiteDeferred) as exc:
        ab._advance_bootstrap_loan(
            client, None, *SCOPE, proposed, lambda _m: None,
            preempt_for=None, reference_point=REF, release_when_met=False,
        )
    assert exc.value.code == "chemical_capability_handoff"
    assert exc.value.details["rung"] == "plastic-bar"


def test_finite_mall_observe_stays_aligned_off_vs_on(ladder_world, monkeypatch):
    state, _ledger = ladder_world
    client = _live_client()
    monkeypatch.setattr(finite_mall, "pending_cells", lambda *_a, **_k: [])
    monkeypatch.setattr(ab, "_bootstrap_mall_slot_limit", lambda *_a, **_k: 12)
    monkeypatch.setattr(ab, "mall_slot_count", lambda *_a, **_k: 4)
    monkeypatch.setattr(
        ab, "_borrow_free_mall_cell",
        lambda *_a, **_k: ("transport-belt", MALL_ASSEMBLER, MALL_ORIGIN, "left", "assembling-machine-1"),
    )
    session = SimpleNamespace(
        client=client, reference_point=REF,
        invocations=SimpleNamespace(require_clear=lambda: None),
        ops_dedicated_science_lines=False,
    )
    with use_session_config(OFF):
        off_facts = finite_mall.observe(session, "passive-provider-chest", 4)
    assert off_facts["eligible"] is False and off_facts["reason"] == "chemical_capability_wait"

    with use_session_config(ON):
        on_facts = finite_mall.observe(session, "passive-provider-chest", 4)
    assert on_facts["eligible"] is True and on_facts["reason"] == "existing_half"


def test_post_ac_fallback_never_admits_permanent_cell_while_transitive_rung_unstarted(ladder_world, monkeypatch):
    """Even in post_ac_fallback=True, bypassing a transitive rung stays a finite loan and never opens a permanent cell."""
    state, _ledger = ladder_world
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a, **_k: True)
    monkeypatch.setattr(ab.live_base, "find_line", lambda *_a, **_k: None)
    client = _live_client()
    cfg = OperationSessionConfig(
        post_ac_finite_batch=True,
        post_ac_spendable_inputs=True,
        funded_direct_ladder_batch=True,
    )
    with use_session_config(cfg):
        assert ab._rationed_mall_batch(
            client, None, *SCOPE, "passive-provider-chest", 4, REF, state["emitted"].append,
            post_ac_fallback=True,
        ) is True
    assert state["starts"] == [("passive-provider-chest", 4, 4)]



def test_partial_ladder_clamp_cannot_bypass_unstarted_indirect_rung(ladder_world):
    state, _ = ladder_world
    for scope in ("transferable", "available"):
        state[scope]["advanced-circuit"] = 2
    config = OperationSessionConfig(funded_direct_ladder_batch=True, partial_stocked_ladder_batch=True)
    with use_session_config(config), pytest.raises(ab.ProductionPrerequisiteDeferred) as error:
        ab._rationed_mall_batch(
            _live_client(), None, *SCOPE, "passive-provider-chest", 4, REF, state["emitted"].append,
        )
    assert error.value.code == "chemical_capability_handoff"
    assert state["starts"] == []


def test_s206170_current_bill_can_use_last_advanced_circuit_without_extras(ladder_world):
    state, _ = ladder_world
    for scope in ("transferable", "available"):
        state[scope] = {"passive-provider-chest": 2, "steel-chest": 1, "advanced-circuit": 1,
                        "electronic-circuit": 3}
    with use_session_config(ON):
        assert ab._rationed_mall_batch(
            _live_client(), None, *SCOPE, "passive-provider-chest", 3, REF, state["emitted"].append,
        )
    assert state["starts"] == [("passive-provider-chest", 3, 3)]
