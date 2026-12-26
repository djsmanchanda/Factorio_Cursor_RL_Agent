# Path: tests/test_post_ac_spendable_inputs.py | Purpose: Focused regressions for ops_post_ac_spendable_inputs (prevent unfundable POST-AC single-step loan retargeting while preserving multi-step, active, owned and funded loans).
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator.mall_bootstrap import MallBootstrapLoan
from orchestrator.material_reservations import MaterialReservationLedger
from orchestrator.operation_session import DeterministicSession
from orchestrator.parts_mall import MaterialShortage
from orchestrator.session_config import OperationSessionConfig, use_session_config
from training.laya_clean_runner import ROOT, Settings
from training.laya_ops_runner import shortage_levels, shortages, unchanged_failures
from training.laya_variants import apply

pytestmark = pytest.mark.deterministic

OFF = OperationSessionConfig(post_ac_finite_batch=True, post_ac_spendable_inputs=False)
ON = OperationSessionConfig(post_ac_finite_batch=True, post_ac_spendable_inputs=True)

RECIPES = {
    "assembling-machine-1": {
        "machine": "assembling-machine-1",
        "ingredients": ["electronic-circuit", "iron-gear-wheel", "iron-plate"],
        "amounts": [3, 5, 9],
        "product_amount": 1,
        "craft_time": 0.5,
    },
    "splitter": {
        "machine": "assembling-machine-1",
        "ingredients": ["electronic-circuit", "iron-plate", "transport-belt"],
        "amounts": [5, 5, 4],
        "product_amount": 1,
        "craft_time": 1.0,
    },
    "underground-belt": {
        "machine": "assembling-machine-1",
        "ingredients": ["iron-plate", "transport-belt"],
        "amounts": [10, 5],
        "product_amount": 2,
        "craft_time": 1.0,
    },
    "solar-panel": {
        "machine": "assembling-machine-1",
        "ingredients": ["copper-plate", "electronic-circuit", "steel-plate"],
        "amounts": [5, 15, 5],
        "product_amount": 1,
        "craft_time": 10.0,
    },
    "passive-provider-chest": {
        "machine": "assembling-machine-1",
        "ingredients": ["advanced-circuit", "electronic-circuit", "steel-chest"],
        "amounts": [1, 3, 1],
        "product_amount": 1,
        "craft_time": 0.5,
    },
    "electronic-circuit": {
        "machine": "assembling-machine-1",
        "ingredients": ["copper-cable", "iron-plate"],
        "amounts": [3, 1],
        "product_amount": 1,
        "craft_time": 0.5,
    },
    "steel-chest": {
        "machine": "assembling-machine-1",
        "ingredients": ["steel-plate"],
        "amounts": [8],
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
}


def test_flag_is_default_off_and_wired_through_every_layer():
    assert OperationSessionConfig().post_ac_spendable_inputs is False
    assert Settings().ops_post_ac_spendable_inputs is False
    assert DeterministicSession.post_ac_spendable_inputs_enabled is False

    session = DeterministicSession.__new__(DeterministicSession)
    session.post_ac_spendable_inputs_enabled = True
    assert session.config.post_ac_spendable_inputs is True

    runner = (ROOT / "training/laya_ops_runner.py").read_text()
    assert "session.post_ac_spendable_inputs_enabled = settings.ops_post_ac_spendable_inputs" in runner
    assert '("ops_post_ac_spendable_inputs", settings.ops_post_ac_spendable_inputs)' in runner

    settings, _policy, _runtime = apply({
        "version": "1.0.0",
        "variant_id": "test-post-ac-spendable-inputs",
        "description": "test wiring",
        "settings": {"ops_post_ac_spendable_inputs": True},
    })
    assert settings.ops_post_ac_spendable_inputs is True


@pytest.fixture
def post_ac_world(monkeypatch, tmp_path: Path):
    for name, spec in RECIPES.items():
        monkeypatch.setitem(ab.LINE_RECIPES, name, spec)
    ledger = MaterialReservationLedger(tmp_path / "out", episode_id="w3-post-ac", surface="nauvis", force="player")
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a, **_k: True)
    monkeypatch.setattr(ab, "_unfunded_ladder_ingredient", lambda *_a, **_k: None)
    monkeypatch.setattr(ab, "_production_started", lambda *_a, **_k: True)
    monkeypatch.setattr(ab.live_base, "find_line", lambda *_a, **_k: None)

    state = {
        "transferable": {},
        "available": {},
        "pending": {},
        "loans": [],
        "starts": [],
        "slot_shortage": {},
        "emitted": [],
    }

    monkeypatch.setattr(ab.live_base, "transferable_items", lambda *_a, **_k: dict(state["transferable"]))
    monkeypatch.setattr(ab.live_base, "available_items", lambda *_a, **_k: dict(state["available"]))
    monkeypatch.setattr(ab.live_base, "pending_construction_items", lambda *_a, **_k: dict(state["pending"]))
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *_a, **_k: list(state["loans"]))

    def fake_affordable(_c, _s, _f, item, _target, _ref, *, strict_unreserved=False, rejected_slot=None):
        assert strict_unreserved is True
        if rejected_slot is not None and state["slot_shortage"]:
            rejected_slot.update(
                owner=ab._material_project_id(item),
                required=dict(state["slot_shortage"]),
                available={name: 0 for name in state["slot_shortage"]},
                stock_at={name: int(state["transferable"].get(name, 0)) for name in state["slot_shortage"]},
                reserved_by={},
            )
        return False, dict(state["slot_shortage"])

    def fake_start(_c, _b, _s, _f, item, target, _ref, _emit, **kwargs):
        state["starts"].append((item, target, kwargs.get("spare_target_count")))
        return f"borrowed a half for {item}"

    monkeypatch.setattr(ab, "_bootstrap_demand_cell_affordable", fake_affordable)
    monkeypatch.setattr(ab, "_start_bootstrap_loan", fake_start)
    return state, ledger


def _run_batch(state, item: str, target: int, *, rejected_slot: dict | None = None):
    return ab._rationed_mall_batch(
        SimpleNamespace(),
        None,
        "nauvis",
        "player",
        item,
        target,
        (0.0, 0.0),
        state["emitted"].append,
        post_ac_fallback=True,
        rejected_slot=rejected_slot,
    )


def test_reproduces_and_prevents_w3_679_am1_unfundable_single_step_retarget(post_ac_world):
    """W3 C0-funding-s206152 #679: AM1 target=6 with stock=5 (1 craft = 3 EC); EC net=98 locked, transferable=0."""
    state, ledger = post_ac_world
    state["transferable"] = {
        "assembling-machine-1": 5,
        "iron-plate": 4799,
        "iron-gear-wheel": 995,
        "electronic-circuit": 0,
    }
    state["available"] = {**state["transferable"], "electronic-circuit": 98}
    state["slot_shortage"] = {"electronic-circuit": 3}

    # Flag OFF reproduces the bug: single-step borrow proceeds despite 0 transferable EC.
    with use_session_config(OFF):
        assert _run_batch(state, "assembling-machine-1", 6) is True
    assert state["starts"] == [("assembling-machine-1", 6, 6)]

    # Flag ON prevents retargeting, touches no ledger holds, and surfaces the true 1-craft bill (3 EC).
    state["starts"].clear()
    rejected: dict[str, object] = {}
    with use_session_config(ON), pytest.raises(MaterialShortage) as exc:
        _run_batch(state, "assembling-machine-1", 6, rejected_slot=rejected)
    assert state["starts"] == []
    assert ledger.projects == {}
    shortage = exc.value
    assert shortage.stage == "finite_batch_assembling-machine-1"
    assert shortage.required == {"electronic-circuit": 3}
    assert shortage.available == {"electronic-circuit": 0}
    assert shortage.details["standing_slot_claim"]["required"] == {"electronic-circuit": 3}

    # Existing ops-runner shortage/retry mechanisms turn the receipt into actionable EC demand.
    receipt = {
        "ok": False,
        "operation": "produce",
        "params": {"item": "assembling-machine-1", "stock_target": 6},
        "code": shortage.code,
        "details": shortage.details,
        "stock_at": {"electronic-circuit": 0},
    }
    assert shortages([receipt]) == {"electronic-circuit": 3}
    assert shortage_levels([receipt]) == {"electronic-circuit": 3}
    assert ("produce", "assembling-machine-1") in unchanged_failures([receipt], {"electronic-circuit": 0})
    assert ("produce", "assembling-machine-1") not in unchanged_failures([receipt], {"electronic-circuit": 1})


def test_reproduces_and_prevents_w3_695_splitter_unfundable_single_step_retarget(post_ac_world):
    """W3 C0-funding-s206152 #695: splitter target=5 with stock=3 (2 crafts = 10 EC); EC net=98 locked, transferable=0."""
    state, ledger = post_ac_world
    state["transferable"] = {
        "splitter": 3,
        "iron-plate": 4800,
        "transport-belt": 543,
        "electronic-circuit": 0,
    }
    state["available"] = {**state["transferable"], "electronic-circuit": 98}
    # Permanent cell first-craft claim only needed 5 EC; true 2-craft finite bill needs 10 EC.
    state["slot_shortage"] = {"electronic-circuit": 5}

    with use_session_config(OFF):
        assert _run_batch(state, "splitter", 5) is True
    assert state["starts"] == [("splitter", 5, 5)]

    state["starts"].clear()
    rejected: dict[str, object] = {}
    with use_session_config(ON), pytest.raises(MaterialShortage) as exc:
        _run_batch(state, "splitter", 5, rejected_slot=rejected)
    assert state["starts"] == []
    assert ledger.projects == {}
    shortage = exc.value
    assert shortage.stage == "finite_batch_splitter"
    assert shortage.required == {"electronic-circuit": 10}
    assert shortage.available == {"electronic-circuit": 0}

    receipt = {
        "ok": False,
        "operation": "produce",
        "params": {"item": "splitter", "stock_target": 5},
        "code": shortage.code,
        "details": shortage.details,
        "stock_at": {"electronic-circuit": 0},
    }
    assert shortages([receipt]) == {"electronic-circuit": 10}
    assert shortage_levels([receipt]) == {"electronic-circuit": 10}


def test_preserves_funded_single_step_and_multi_output_craft_math(post_ac_world):
    """Funded single-step loans proceed; craft count uses remaining / product_amount, not full target."""
    state, _ledger = post_ac_world
    # W3 #645 shape: AM1 target=8, stock=4 -> 4 crafts -> 12 EC; 18 EC spendable, hardware kit unavailable.
    state["transferable"] = {
        "assembling-machine-1": 4,
        "electronic-circuit": 18,
        "iron-gear-wheel": 1016,
        "iron-plate": 4833,
    }
    state["available"] = dict(state["transferable"])
    state["slot_shortage"] = {"passive-provider-chest": 1}

    with use_session_config(ON):
        assert _run_batch(state, "assembling-machine-1", 8) is True
    assert state["starts"] == [("assembling-machine-1", 8, 8)]

    # Multi-output recipe: underground-belt makes 2 per craft. target=5, stock=2 -> remaining=3 -> 2 crafts
    # (needs 20 iron-plate, 10 transport-belt; full target=5 would wrongly demand 50 iron-plate, 25 belt).
    state["starts"].clear()
    state["transferable"] = {"underground-belt": 2, "iron-plate": 20, "transport-belt": 10}
    state["available"] = dict(state["transferable"])
    with use_session_config(ON):
        assert _run_batch(state, "underground-belt", 5) is True
    assert state["starts"] == [("underground-belt", 5, 5)]


def test_preserves_valid_multi_step_loans(post_ac_world):
    """Valid multi-step loans (W3 #655 solar-panel -> EC, #636 PPC -> steel-chest) stay allowed."""
    state, _ledger = post_ac_world
    # W3 #655: solar-panel target=12 needs 180 EC; available EC=77 < 180 so step 1 crafts EC.
    state["transferable"] = {
        "solar-panel": 0,
        "electronic-circuit": 0,
        "copper-plate": 4819,
        "steel-plate": 61,
        "iron-plate": 4800,
        "copper-cable": 1011,
    }
    state["available"] = {**state["transferable"], "electronic-circuit": 77}
    state["slot_shortage"] = {"electronic-circuit": 15, "passive-provider-chest": 1}
    with use_session_config(ON):
        assert _run_batch(state, "solar-panel", 12) is True
    assert state["starts"] == [("solar-panel", 12, 12)]

    # W3 #636: passive-provider-chest target=3, stock=2 needs 1 steel-chest; available=0 so step 1 crafts steel-chest.
    state["starts"].clear()
    state["transferable"] = {
        "passive-provider-chest": 2,
        "advanced-circuit": 5,
        "electronic-circuit": 14,
        "steel-chest": 0,
        "steel-plate": 287,
    }
    state["available"] = dict(state["transferable"])
    state["slot_shortage"] = {"passive-provider-chest": 1, "steel-chest": 1}
    with use_session_config(ON):
        assert _run_batch(state, "passive-provider-chest", 3) is True
    assert state["starts"] == [("passive-provider-chest", 3, 3)]


def test_preserves_active_own_loan(post_ac_world):
    """An already-active loan for the same item is never blocked by the fresh-start guard."""
    state, _ledger = post_ac_world
    state["transferable"] = {
        "assembling-machine-1": 5,
        "iron-plate": 4799,
        "iron-gear-wheel": 995,
        "electronic-circuit": 0,
    }
    state["available"] = {**state["transferable"], "electronic-circuit": 98}
    state["loans"] = [
        MallBootstrapLoan(
            original_recipe="advanced-circuit",
            target_item="assembling-machine-1",
            target_count=6,
            side="left",
            requester_position=(47.5, 63.5),
            current_recipe="assembling-machine-1",
            step_recipe="assembling-machine-1",
            step_baseline_finished=18,
            step_required_crafts=1,
            step_minimum_crafts=1,
        )
    ]

    with use_session_config(ON):
        assert _run_batch(state, "assembling-machine-1", 6) is True
    assert state["starts"] == [("assembling-machine-1", 6, 6)]


def test_protects_foreign_reservations_and_funded_ghost_orders_without_mutating_ledger(post_ac_world):
    """Foreign ledger holds and pending construction ghosts remain protected; own holds remain usable."""
    state, ledger = post_ac_world
    state["transferable"] = {
        "splitter": 3,
        "iron-plate": 4800,
        "transport-belt": 543,
        "electronic-circuit": 10,
    }
    # Available has enough EC that next_bootstrap_step plans a single-step splitter loan.
    state["available"] = {**state["transferable"], "electronic-circuit": 98}
    state["slot_shortage"] = {"passive-provider-chest": 1}

    # Foreign project holds all 10 transferable EC.
    ledger.declare("foreign_science", {"electronic-circuit": 10}, state["transferable"], hold_until_producing=True)
    with use_session_config(ON), pytest.raises(MaterialShortage) as exc:
        _run_batch(state, "splitter", 5)
    assert state["starts"] == []
    assert exc.value.required == {"electronic-circuit": 10}
    assert exc.value.available == {"electronic-circuit": 0}
    # Foreign hold untouched and no new project created.
    assert set(ledger.projects) == {"foreign_science"}
    assert ledger.projects["foreign_science"].reserved == {"electronic-circuit": 10}
    receipt = {
        "ok": False,
        "operation": "produce",
        "params": {"item": "splitter", "stock_target": 5},
        "code": exc.value.code,
        "details": exc.value.details,
        "stock_at": {"electronic-circuit": 10},
    }
    assert shortage_levels([receipt]) == {"electronic-circuit": 20, "passive-provider-chest": 1}

    # Release foreign hold, give own claimant the hold -> splitter is now funded.
    ledger.fail("foreign_science")
    ledger.declare(ab._material_project_id("splitter"), {"electronic-circuit": 10}, state["transferable"], hold_until_producing=True)
    with use_session_config(ON):
        assert _run_batch(state, "splitter", 5) is True
    assert state["starts"] == [("splitter", 5, 5)]

    # Pending construction ghosts owe 540 of 543 transport-belts -> only 3 spendable < 8 needed for 2 crafts.
    state["starts"].clear()
    state["pending"] = {"transport-belt": 540}
    with use_session_config(ON), pytest.raises(MaterialShortage) as exc:
        _run_batch(state, "splitter", 5)
    assert state["starts"] == []
    assert exc.value.required == {"transport-belt": 8}
    assert exc.value.available == {"transport-belt": 3}


def test_ensure_produced_propagates_material_shortage_without_recursion(post_ac_world, monkeypatch):
    """Through ensure_produced, flag OFF yields temporary_mall_batch while flag ON raises MaterialShortage cleanly."""
    state, ledger = post_ac_world
    state["transferable"] = {
        "assembling-machine-1": 5,
        "iron-plate": 4799,
        "iron-gear-wheel": 995,
        "electronic-circuit": 0,
    }
    state["available"] = {**state["transferable"], "electronic-circuit": 98}
    state["slot_shortage"] = {"electronic-circuit": 3}
    monkeypatch.setattr(ab, "_is_pre_core_temporary_mall_item", lambda *_a, **_k: False)
    monkeypatch.setattr(ab, "_is_post_ac_finite_batch_item", lambda *_a, **_k: True)
    monkeypatch.setattr(ab, "_maybe_announce_post_starter", lambda *_a, **_k: False)

    with use_session_config(OFF), pytest.raises(ab.ProductionPrerequisiteDeferred) as deferred:
        ab.ensure_produced(
            SimpleNamespace(), None, "nauvis", "player", "assembling-machine-1",
            (0.0, 0.0), state["emitted"].append, upgrade_bootstrap=False, stock_target=6,
        )
    assert deferred.value.code == "temporary_mall_batch"
    assert state["starts"] == [("assembling-machine-1", 6, 6)]

    state["starts"].clear()
    with use_session_config(ON), pytest.raises(MaterialShortage) as shortage:
        ab.ensure_produced(
            SimpleNamespace(), None, "nauvis", "player", "assembling-machine-1",
            (0.0, 0.0), state["emitted"].append, upgrade_bootstrap=False, stock_target=6,
        )
    assert state["starts"] == []
    assert ledger.projects == {}
    assert shortage.value.stage == "finite_batch_assembling-machine-1"
    assert shortage.value.required == {"electronic-circuit": 3}
    assert shortage.value.available == {"electronic-circuit": 0}


@pytest.mark.parametrize("field", ["surface", "force"])
def test_direct_batch_never_consults_another_networks_ledger(post_ac_world, monkeypatch, field):
    state, ledger = post_ac_world
    state["transferable"] = {"splitter": 3, "iron-plate": 10, "transport-belt": 8, "electronic-circuit": 10}
    state["available"] = dict(state["transferable"])
    monkeypatch.setattr(ledger, field, "other")
    monkeypatch.setattr(ledger, "preview_allocatable_stock", lambda *_a, **_k: pytest.fail("foreign ledger"))
    assert ab._post_ac_unfundable_single_step_inputs(
        object(), "nauvis", "player", "splitter", 5, state["transferable"],
    ) is None
