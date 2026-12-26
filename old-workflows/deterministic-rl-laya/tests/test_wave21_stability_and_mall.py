# Path: tests/test_wave21_stability_and_mall.py
# Purpose: Behavioral tests for Wave 21 mall anchor/batching cleanup and Blue/Purple + refinery stall fixes.

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder
from orchestrator.construction_stock import mall_reserve
from training import laya_ops_runner as runner

pytestmark = pytest.mark.fast


def test_electronic_circuit_is_permanent_mall_anchor_with_chest_cap(monkeypatch) -> None:
    monkeypatch.setitem(builder.ITEM_STACK_SIZES, "electronic-circuit", 200)
    assert builder._MALL_RECIPE_ANCHORS["electronic-circuit"] == 1
    assert builder._feedstock_chest_cap("electronic-circuit") == 1000
    reserve = mall_reserve("electronic-circuit", 10, stack_sizes={"electronic-circuit": 200})
    assert reserve.fill_chest is True


def test_post_starter_rotating_batch_bounds_small_demands_instead_of_full_stack(monkeypatch) -> None:
    monkeypatch.setattr(builder, "_metal_starter_transition_complete", lambda *_a: True)
    monkeypatch.setattr(builder, "_startup_mall_item_cap", lambda *_a: None)
    monkeypatch.setattr(builder, "_has_producer", lambda *_a: False)
    monkeypatch.setattr(builder, "_rationed_mall_wip_gap", lambda *_a: 0)

    splitter_batch = builder._rationed_mall_spare_target(object(), "nauvis", "player", "splitter", 3)
    inserter_batch = builder._rationed_mall_spare_target(object(), "nauvis", "player", "inserter", 10)
    pumpjack_batch = builder._rationed_mall_spare_target(object(), "nauvis", "player", "pumpjack", 1)
    pumpjack_reserve = builder.mall_reserve_for(object(), "nauvis", "player", "pumpjack", 1)

    assert 3 < splitter_batch <= 10
    assert 10 < inserter_batch <= 15
    assert pumpjack_batch == 1
    assert pumpjack_reserve.storage_count <= 3


def test_ensure_produced_honors_allow_promotion_false_for_steel_plate(monkeypatch) -> None:
    promoted: list[str] = []

    class _Client:
        def command(self, _cmd: str) -> str:
            return "{}"

    monkeypatch.setattr(builder, "_power_generation_capability_started", lambda *_a: True)
    monkeypatch.setattr(builder, "_promote_compact_steel", lambda *_a, **_k: promoted.append("promoted") or (10.0, 10.0))
    monkeypatch.setattr("orchestrator.mall_construction.resume_managed_paired_mall", lambda *_a, **_k: None)
    monkeypatch.setattr("orchestrator.mall_construction.resume_for_item", lambda *_a, **_k: None)
    monkeypatch.setitem(builder.MANAGED_INTERMEDIATE_SOURCES, "steel-plate", (1.0, 2.0))
    monkeypatch.setattr(builder, "_refresh_owned_standing_gates", lambda *_a, **_k: None)
    monkeypatch.setattr(builder, "_complete_material_producer", lambda *_a, **_k: None)

    out_no_promote = builder.ensure_produced(
        _Client(), object(), "nauvis", "player", "steel-plate", (0.0, 0.0), lambda _m: None,
        allow_promotion=False,
    )
    assert out_no_promote == (1.0, 2.0)
    assert promoted == []

    out_promote = builder.ensure_produced(
        _Client(), object(), "nauvis", "player", "steel-plate", (0.0, 0.0), lambda _m: None,
        allow_promotion=True,
    )
    assert out_promote == (10.0, 10.0)
    assert promoted == ["promoted"]


def test_chemical_capability_credits_stocked_steel_seed_when_furnace_idle(
    tmp_path: Path, monkeypatch,
) -> None:
    class _Client:
        def command(self, _cmd: str) -> str:
            return "{}"

    ledger_path = tmp_path / "reservations.json"
    ledger_path.with_suffix(".steel-seed.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", SimpleNamespace(path=ledger_path))
    monkeypatch.setattr(builder, "_production_started", lambda *_a: False)
    monkeypatch.setattr(builder.live_base, "transferable_items", lambda *_a: {"steel-plate": 12})

    assert builder._chemical_capability_started(_Client(), "nauvis", "player", "steel-plate") is True

    monkeypatch.setattr(builder.live_base, "transferable_items", lambda *_a: {"steel-plate": 2})
    assert builder._chemical_capability_started(_Client(), "nauvis", "player", "steel-plate") is False


def test_refinery_growth_wait_surfaces_short_items_and_withholds_unchanged_repeat() -> None:
    results = [{
        "ok": False,
        "operation": "extend",
        "option_id": "op.extend.iron-plate",
        "params": {"recipe": "iron-plate"},
        "code": "refinery_growth_construction_wait",
        "tick": 1000,
        "details": {
            "recipe": "iron-plate",
            "target_furnaces": 12,
            "remaining_ghosts": 2,
            "missing_items": {"inserter": 2},
            "required": {"inserter": 2},
            "available": {"inserter": 0},
            "stock_at": {"inserter": 0},
        },
    }]
    assert runner.shortages(results) == {"inserter": 2}

    menu = {
        "options": [
            {"option_id": "op.extend.iron-plate", "family": "extend", "product": "iron-plate",
             "params": {"recipe": "iron-plate"}, "features": {}},
            {"option_id": "op.produce.inserter", "family": "produce", "product": "inserter",
             "params": {"item": "inserter", "stock_target": 2}, "features": {}},
            {"option_id": "wait.300", "family": "wait", "params": {"ticks": 300}, "features": {}},
        ],
        "needs": [
            {"need_id": "item:iron-plate", "condition": "short", "options": ["op.extend.iron-plate"]},
            {"need_id": "stock:inserter", "condition": "short", "options": ["op.produce.inserter"]},
            {"need_id": "wait", "condition": "available", "options": ["wait.300"]},
        ],
    }
    runner.apply_site_retry_facts(menu, results, tick=1300, stock={"inserter": 0}, projects={})
    ext_opt = menu["options"][0]
    assert ext_opt["features"]["unchanged_failure"] is True
    assert ext_opt["features"]["extension_retry_wait"] is True

    filtered = runner.apply_terminal_extension_filter(menu, enabled=True)
    assert [o["option_id"] for o in filtered["options"]] == ["op.produce.inserter", "wait.300"]

    # An inserter delivered directly to its ghost never increases network stock.
    ext_opt["features"] = {}
    runner.apply_site_retry_facts(menu, results, tick=1000 + runner.WAIT_EXPIRY,
                                  stock={"inserter": 0}, projects={})
    assert not ext_opt["features"].get("extension_retry_wait")

    # Once inserters arrive, extension reopens.
    menu["options"][0]["features"] = {}
    runner.apply_site_retry_facts(menu, results, tick=1300, stock={"inserter": 2}, projects={})
    assert not menu["options"][0]["features"].get("extension_retry_wait")


def test_dedicated_science_material_shortage_sets_unchanged_failure() -> None:
    results = [{
        "ok": False,
        "operation": "scale_production",
        "option_id": "op.scale_production.dedicated.chemical-science-pack.1",
        "params": {"item": "chemical-science-pack", "machines": 1, "stock_target": 1},
        "code": "material_shortage",
        "tick": 2000,
        "stock_at": {"pumpjack": 0},
        "details": {"required": {"pumpjack": 1}, "available": {"pumpjack": 0}, "stock_at": {"pumpjack": 0}},
    }]
    menu = {
        "options": [{
            "option_id": "op.scale_production.dedicated.chemical-science-pack.1",
            "family": "scale_production",
            "product": "chemical-science-pack",
            "params": {"item": "chemical-science-pack", "machines": 1, "stock_target": 1},
            "features": {"goal_need": True, "dedicated_science_line": True},
        }],
        "needs": [],
    }
    runner.apply_site_retry_facts(menu, results, tick=2300, stock={"pumpjack": 0}, projects={})
    assert menu["options"][0]["features"]["unchanged_failure"] is True

    menu["options"][0]["features"] = {"goal_need": True, "dedicated_science_line": True}
    runner.apply_site_retry_facts(menu, results, tick=2300, stock={"pumpjack": 1}, projects={})
    assert not menu["options"][0]["features"].get("unchanged_failure")
