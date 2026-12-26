# Path: tests/test_c6_consumer_and_source_retry.py | Purpose: Protect the opt-in C6 consumer preservation and science source retry matching/link persistence.
from dataclasses import replace

import pytest

from training.laya_clean_runner import ROOT, Settings
from training.laya_ops_runner import (WAIT_EXPIRY, add_c6_consumer_options, add_science_source_retry_facts,
                                      compile_options)
from training.laya_research import SCIENCE_PACKS, dedicated_science_options
from training.laya_variants import apply, load_variant

pytestmark = pytest.mark.training

AC = "advanced-circuit"
PM = "productivity-module"
PM_OPTION_ID = "op.production_service.productivity-module"
PM_PARAMS = {"item": PM, "stock_target": 1, "minimum_machines": 1, "upgrade_bootstrap": True,
             "allow_promotion": False, "zero_provider": True, "machine_cap": 1}


def consumer_facts(*, ac_produced=0, pm_produced=0, ac_stock=0, enabled=True):
    return {
        "recipe_observations": {PM: {"enabled": enabled}},
        "production": {AC: ac_produced, PM: pm_produced},
        "networks": {"main": {"items": {AC: ac_stock}}},
    }


def consumer_menu(facts):
    menu = add_c6_consumer_options({"options": [], "needs": []}, {"phase_id": "C4"}, facts,
                                   preserve_c6_consumer=True)
    resume = {"option_id": "op.resume_conversion_inputs.productivity-module.layout",
              "family": "resume_conversion_inputs", "product": PM,
              "need_id": "service:productivity-module",
              "params": {"item": PM, "layout_sha256": "layout"},
              "summary": "complete input supply to the installed productivity-module line",
              "features": {"goal_need": True}}
    menu["options"].append(resume)
    next(need for need in menu["needs"] if need["need_id"] == "service:productivity-module")[
        "options"].append(resume["option_id"])
    return menu


def test_defaults_and_c6_consumer_behavior_stay_unchanged_when_flags_are_off():
    assert not Settings().ops_c6_consumer_preserve
    assert not Settings().ops_science_source_retry

    # Default add_c6_consumer_options remains gated to C6/S1 even when AC is already produced.
    default = {"options": [], "needs": []}
    off_phase = add_c6_consumer_options(default, {"phase_id": "C4"}, consumer_facts(ac_produced=7))
    assert off_phase["options"] == [] and off_phase["needs"] == []
    on_phase = add_c6_consumer_options({"options": [], "needs": []}, {"phase_id": "C6"},
                                       consumer_facts(ac_produced=7))
    assert [option["option_id"] for option in on_phase["options"]] == [PM_OPTION_ID]
    assert on_phase["options"][0]["params"] == PM_PARAMS
    assert on_phase["needs"] == [{"need_id": "service:productivity-module", "condition": "available",
                                  "options": [PM_OPTION_ID]}]
    # Existing behavior still offers in C6 after PM output; the new stop applies only with the flag.
    assert [option["option_id"] for option in add_c6_consumer_options(
        {"options": [], "needs": []}, {"phase_id": "C6"}, consumer_facts(pm_produced=1))["options"]] == [PM_OPTION_ID]

    # Default dedicated science lines still strip the compact PM service and its conversion resumption.
    menu = consumer_menu(consumer_facts(ac_produced=7))
    stripped = dedicated_science_options(menu, {"targets": {}}, consumer_facts(ac_produced=7), [], None,
                                         measurement_only=False)
    assert stripped["options"] == [] and stripped["needs"] == []


def test_c6_consumer_preserve_offers_on_ac_output_before_proxy_c6():
    facts = consumer_facts(ac_produced=7)
    menu = add_c6_consumer_options({"options": [], "needs": []}, {"phase_id": "C4"}, facts,
                                   preserve_c6_consumer=True)
    option = menu["options"][0]
    assert option["option_id"] == PM_OPTION_ID and option["family"] == "production_service"
    assert option["product"] == PM and option["need_id"] == "service:productivity-module"
    assert option["params"] == PM_PARAMS
    assert menu["needs"] == [{"need_id": "service:productivity-module", "condition": "available",
                              "options": [PM_OPTION_ID]}]

    # AC stock alone (zero production) also admits the compact consumer cell.
    stocked = add_c6_consumer_options({"options": [], "needs": []}, {"phase_id": "C4"},
                                      consumer_facts(ac_stock=4), preserve_c6_consumer=True)
    assert [item["option_id"] for item in stocked["options"]] == [PM_OPTION_ID]
    # No AC output yet keeps the proxy-phase gate; a disabled recipe stays closed.
    assert add_c6_consumer_options({"options": [], "needs": []}, {"phase_id": "C4"},
                                   consumer_facts(), preserve_c6_consumer=True)["options"] == []
    assert add_c6_consumer_options({"options": [], "needs": []}, {"phase_id": "C4"},
                                   consumer_facts(ac_produced=7, enabled=False),
                                   preserve_c6_consumer=True)["options"] == []


def test_c6_consumer_preserve_survives_dedicated_science_lines_until_pm_output():
    facts = consumer_facts(ac_produced=5)
    menu = consumer_menu(facts)
    kept = dedicated_science_options(menu, {"targets": {}}, facts, [], None, measurement_only=False,
                                     preserve_c6_consumer=True)
    option_ids = {option["option_id"] for option in kept["options"]}
    assert option_ids == {PM_OPTION_ID, "op.resume_conversion_inputs.productivity-module.layout"}
    resume_id = "op.resume_conversion_inputs.productivity-module.layout"
    assert kept["needs"] == [{"need_id": "service:productivity-module", "condition": "available",
                              "options": [PM_OPTION_ID, resume_id]}]

    produced = consumer_facts(ac_produced=5, pm_produced=1)
    stripped = dedicated_science_options(menu, {"targets": {}}, produced, [], None, measurement_only=False,
                                         preserve_c6_consumer=True)
    assert stripped["options"] == [] and stripped["needs"] == []
    # Likewise the offer stops once PM has positive production, even in C6/S1.
    for phase_id in ("C4", "C6"):
        assert add_c6_consumer_options({"options": [], "needs": []}, {"phase_id": phase_id}, produced,
                                       preserve_c6_consumer=True)["options"] == []


def test_science_source_retry_matches_live_telemetry_identity_and_clears_on_plate_progress():
    green = SCIENCE_PACKS[1]
    params = {"item": green, "machines": 1, "stock_target": 1}
    need = f"science-line:{green}"
    first_details = {"extraction": "iron-plate", "target_item": "electronic-circuit",
                     "consumer": "electronic-circuit", "reason": "foundation_plate_capacity",
                     "standing_rate": 3.2, "shortfall_rate": 0.45,
                     "ore_outlets": {"tick": 1000, "rows": [{"item": "iron-plate"}]}}
    second_details = {**first_details, "standing_rate": 3.05, "shortfall_rate": 0.60,
                      "ore_outlets": {"tick": 1240, "rows": [{"item": "iron-plate"}]}}
    first = {"operation": "scale_production", "need_id": need, "params": params, "ok": False,
             "code": "needs_extend", "product_delta": 0, "tick": 1000, "details": first_details}
    second = {**first, "tick": 1240, "details": second_details}
    remedy = {"option_id": "op.extend.iron-plate", "family": "extend", "product": "iron-plate",
              "params": {"recipe": "iron-plate"}, "features": {"needs_extend_for": ["electronic-circuit"]}}

    def retry_features(results, tick=1300):
        science = {"option_id": f"op.scale_production.dedicated.{green}.1",
                   "family": "scale_production", "product": green, "need_id": need, "params": params,
                   "features": {"dedicated_science_line": True}}
        menu = {"options": [science, remedy]}
        add_science_source_retry_facts(menu, results, tick)
        return dict(science["features"])

    matched = retry_features([first, second])
    assert matched.get("unchanged_failure") is True
    assert matched.get("awaiting_plate_operation") == remedy["option_id"]
    # A changed reason or consumer is a different refusal identity.
    assert "awaiting_plate_operation" not in retry_features(
        [first, {**second, "details": {**second_details, "reason": "foundation_unverified"}}])
    assert "awaiting_plate_operation" not in retry_features(
        [first, {**second, "details": {**second_details, "consumer": "iron-gear-wheel"}}])
    # Named plate progress clears the link; expiry also clears it.
    progressed = [first, second, {"operation": "extend", "params": {"recipe": "iron-plate"},
                                  "ok": True, "code": "submitted", "tick": 1270}]
    assert "awaiting_plate_operation" not in retry_features(progressed)
    assert "awaiting_plate_operation" not in retry_features([first, second], tick=first["tick"] + WAIT_EXPIRY)


def test_science_source_retry_keeps_needs_extend_link_across_interleaved_refusal():
    green = SCIENCE_PACKS[1]
    params = {"item": green, "machines": 1, "stock_target": 1}
    need = f"science-line:{green}"
    refusal = {"operation": "scale_production", "params": params, "need_id": need, "ok": False,
               "code": "needs_extend", "product_delta": 0, "tick": 1000,
               "details": {"extraction": "iron-plate", "target_item": "electronic-circuit",
                           "consumer": "electronic-circuit", "reason": "foundation_plate_capacity",
                           "standing_rate": 3.2, "shortfall_rate": 0.45,
                           "ore_outlets": {"tick": 1000, "rows": []}}}
    # Same operation key as the pack line: the latest outcome is no longer needs_extend.
    power = {"operation": "scale_production", "params": params, "need_id": need, "ok": False,
             "code": "power_bridge_anchor_wait", "tick": 1200,
             "details": {"position": [10.5, -4.5], "reason": "occupied"}}
    setup = [
        {"operation": "starter", "params": {"recipe": "iron-plate"}, "ok": True, "code": "submitted", "tick": 100},
        {"operation": "starter", "params": {"recipe": "copper-plate"}, "ok": True, "code": "submitted", "tick": 100},
        {"operation": "foundation", "params": {"recipe": "iron-plate"}, "ok": True, "code": "submitted", "tick": 200},
    ]
    board = {"needs": [{"item": "iron-plate", "condition": "short"}]}
    results = [*setup, refusal, power]

    def extend_option(menu):
        return next(option for option in menu["options"] if option["option_id"] == "op.extend.iron-plate")

    assert "needs_extend_for" not in extend_option(compile_options(board, results, tick=1500))["features"]
    enabled = compile_options(board, results, tick=1500, science_source_retry=True)
    assert extend_option(enabled)["features"]["needs_extend_for"] == ["electronic-circuit"]
    # Expiry, plate progress and pack-line success each retire the retained link.
    expired = compile_options(board, results, tick=refusal["tick"] + WAIT_EXPIRY,
                              science_source_retry=True)
    assert "needs_extend_for" not in extend_option(expired)["features"]
    progressed = [*results, {"operation": "extend", "params": {"recipe": "iron-plate"},
                             "ok": True, "code": "submitted", "tick": 1300}]
    assert "needs_extend_for" not in extend_option(
        compile_options(board, progressed, tick=1500, science_source_retry=True))["features"]
    built = [*results, {"operation": "scale_production", "params": params, "need_id": need,
                        "ok": True, "code": "producing", "tick": 1300}]
    assert "needs_extend_for" not in extend_option(
        compile_options(board, built, tick=1500, science_source_retry=True))["features"]


def test_c6_consumer_preserve_variant_is_one_flag_over_finite_control():
    directory = ROOT / "docs/rl/laya_variants"
    finite = load_variant(directory / "ops-steel-seed-finite.json")
    variant = load_variant(directory / "ops-steel-c6-consumer-preserve.json")
    assert variant["variant_id"] == "ops-steel-c6-consumer-preserve"
    assert variant["catalog"] == finite["catalog"]
    assert set(variant) == set(finite)
    assert variant["settings"] == {**finite["settings"], "ops_c6_consumer_preserve": True}
    assert set(variant["settings"]) ^ set(finite["settings"]) == {"ops_c6_consumer_preserve"}
    settings, policy, runtime = apply(variant)
    control, _, _ = apply(finite)
    assert settings == replace(control, ops_c6_consumer_preserve=True)
    assert policy == {} and runtime == {}
