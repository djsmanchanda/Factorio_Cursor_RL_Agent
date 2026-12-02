# Path: tests/test_laya_production_services.py | Purpose: Verify selectable permanent services, owned bills and truthful evidence.
import copy
from pathlib import Path

import pytest

from training.laya_chain_facts import committed_chain_facts
from training.laya_ops_runner import add_c6_consumer_options, add_production_service_options, add_service_kit_facts, operation_faults
from training.laya_variants import apply, load_variant, VariantError
from tests.test_laya_chain_facts import world

pytestmark = pytest.mark.fast


def test_module_service_exposes_steel_kit_shortfall_to_an_optional_rule():
    from training.laya_guided_policy import matches

    menu = add_c6_consumer_options({"options": [], "needs": []}, {"phase_id": "S1"},
                                   {"recipe_observations": {"productivity-module": {"enabled": True}}})
    option = menu["options"][0]
    refusal = {"operation": "production_service", "params": option["params"], "ok": False,
               "code": "material_shortage", "details": {"stage": "steel_district",
               "required": {"fast-inserter": 23, "underground-belt": 2, "iron-plate": 20},
               "available": {"fast-inserter": 2, "iron-plate": 4800}},
               "stock_at": {"fast-inserter": 5, "underground-belt": 0, "iron-plate": 4800}}
    rule = load_variant(Path("docs/rl/laya_variants/ops-service-kit-stock.json"))[
        "catalog_patch"]["mission.ops-history-no-repeat"]["prefer"][0]

    add_service_kit_facts(menu, [refusal], {"fast-inserter": 5, "iron-plate": 5000})
    features = option["features"]
    assert features["last_construction_shortfall"] == {"fast-inserter": 21, "underground-belt": 2}
    assert features["last_construction_stage"] == "steel_district"
    assert features["service_kit_stock_unchanged"] is True
    assert matches(rule["when"], {"family": option["family"], **features})

    add_service_kit_facts(menu, [refusal], {"fast-inserter": 6})
    assert features["service_kit_stock_unchanged"] is False
    assert not matches(rule["when"], {"family": option["family"], **features})

    add_service_kit_facts(menu, [{**refusal, "stock_at": None}], {})
    assert features["service_kit_stock_unchanged"] is None
    for key in ("last_construction_shortfall", "last_construction_stage", "service_kit_stock_unchanged"):
        del features[key]
    add_service_kit_facts(menu, [refusal, {**refusal, "ok": True, "code": "producing"}], {})
    assert "last_construction_shortfall" not in features
    add_service_kit_facts(menu, [{**refusal, "params": {"item": "productivity-module"}}], {})
    assert "last_construction_shortfall" not in features


def test_permanent_service_reuses_shared_executor_without_claiming_sustained_output(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from orchestrator.operation_invocations import Invocations
    from training import laya_ops
    calls = []
    monkeypatch.setattr(laya_ops.ab, "ensure_produced", lambda *a, **kw: calls.append((a, kw)))
    session = laya_ops.DeterministicSession.__new__(laya_ops.DeterministicSession)
    session.client, session.bridge, session.reference_point, session.emit = object(), SimpleNamespace(build_layout=None), (0, 0), lambda _: None
    # Merge note (O1): Track A's single session journals every dispatch (8f535be9), so a bare
    # session needs an invocation journal and a bridge whose build_layout it can wrap.
    session.invocations = Invocations(tmp_path, "laya-test")
    session._maintain_mall = lambda: None
    menu = add_production_service_options({"options": [], "needs": []},
        {"needs": [{"item": "chemical-science-pack", "condition": "unmeasured"}]}, world())
    option = menu["options"][0]
    receipt = session.run(option["family"], **option["params"])
    assert calls[0][0][4] == "chemical-science-pack"
    # Merge note (O1): one production_service operation is kept (Track A, 8d437e15). It passes its
    # explicit defaults and returns the shared "producing" receipt; the harness-only
    # "producer_available" receipt and receipt-level sustained flag were not kept. The option
    # itself still declares sustained_service_verified=False.
    assert calls[0][1]["upgrade_bootstrap"] is True
    assert "shared_line" not in calls[0][1]
    assert receipt["code"] == "prerequisite_advanced" and receipt["ok"] is False
    assert option["features"]["sustained_service_verified"] is False
    session.run("production_service", item="iron-gear-wheel", minimum_machines=6, shared_line=True)
    assert calls[-1][1]["shared_line"] is True and calls[-1][1]["minimum_machines"] == 6
    monkeypatch.setattr(laya_ops.ab, "ensure_produced", lambda *a, **kw: (5, 7))
    receipt = session.run(option["family"], **option["params"])
    assert receipt["code"] == "producing"


def test_service_rejects_disabled_changed_recipe_and_plate_lifecycle_bypass():
    board = {"needs": [{"item": "chemical-science-pack", "condition": "unmeasured"},
                        {"item": "iron-plate", "condition": "unmeasured"}]}
    for mutation in ("disabled", "fluid", "bill", "satisfied"):
        facts, observed = copy.deepcopy(world()), copy.deepcopy(board)
        recipe = facts["recipe_observations"]["chemical-science-pack"]
        if mutation == "disabled": recipe["enabled"] = False
        elif mutation == "fluid": recipe["ingredients"][0]["type"] = "fluid"
        elif mutation == "bill": recipe["ingredients"][0]["amount"] = 10
        else: observed["needs"][0]["condition"] = "satisfied"
        assert add_production_service_options({"options": [], "needs": []}, observed, facts)["options"] == []

    # A shared supply row allows a permanent service for a named, ongoing need.
    # A finite bill or an unrelated source still uses the normal mall options.
    board["needs"][0]["goal_required_per_s"] = 0.5
    assert [o["product"] for o in add_production_service_options(
        {"options": [], "needs": []}, board, world(), shared_inputs=frozenset({"engine-unit"}),
    )["options"]] == ["chemical-science-pack"]
    assert add_production_service_options(
        {"options": [], "needs": []}, board, world(), shared_inputs=frozenset({"pipe"}),
    )["options"] == []
    del board["needs"][0]["goal_required_per_s"]
    assert add_production_service_options(
        {"options": [], "needs": []}, board, world(), shared_inputs=frozenset({"engine-unit"}),
    )["options"] == []


def test_owned_complete_bills_individually_funded_cannot_share_one_stock_pool():
    economics = {"stock": {"network": {"assembling-machine-1": 2}}, "projects": {
        "a": {"state": "ready", "required": {"assembling-machine-1": 2}, "reserved": {"assembling-machine-1": 1}},
        "b": {"state": "ready", "required": {"assembling-machine-1": 1}, "reserved": {}}}, "loans": []}
    before = copy.deepcopy(economics)
    facts = committed_chain_facts(economics)
    assert all(owner["funded_with_own_allocation"] for owner in facts["owners"].values())
    assert facts["jointly_funded"] is False
    assert facts["joint_shortfall"] == {"assembling-machine-1": 1}
    assert facts["future_chain_bill_complete"] is False and facts["requester_draws"] is None
    assert economics == before
    economics["projects"]["a"]["reserved"]["assembling-machine-1"] = 3
    assert committed_chain_facts(economics)["status"] == "unknown"


def test_construction_in_flight_is_not_charged_again_and_lender_loss_is_unknown():
    economics = {"stock": {"network": {}}, "projects": {"a": {"state": "constructing",
        "required": {"chest": 2}, "reserved": {"chest": 2}}},
        "loans": [{"lender": "electronic-circuit", "making": "chest", "remaining_to_target": 5}]}
    facts = committed_chain_facts(economics)
    assert facts["total_unsubmitted_bill"] == {}
    assert facts["owners"]["a"]["funded_with_own_allocation"] is None
    assert facts["lender_costs"][0]["lost_output_per_second"] is None


def test_fault_events_are_not_affected_run_counts_or_expected_blocks():
    facts = operation_faults([
        {"ok": False, "code": "material_shortage"},
        {"ok": False, "code": "power_route", "classification": "bug"},
        {"ok": False, "code": "power_route", "classification": "bug"},
        {"ok": False, "code": "untyped_stuck"}, {"ok": True}])
    assert facts["event_counts"] == {"blocked": {"material_shortage": 1},
        "typed_fault": {"power_route": 2}, "untyped_fault": {"untyped_stuck": 1}}
    assert facts["affected_run"] == {"blocked": True, "typed_fault": True, "untyped_fault": True}


def test_factors_are_separate_loadable_settings_and_live_survey_anchor_is_preserved(tmp_path):
    from training.laya_clean_runner import RECIPE_LINE, PAUSED_ASSERTION
    source = Path("training/laya_saved_world.lua").read_text()
    assert RECIPE_LINE in source and PAUSED_ASSERTION in source
    names = {"consumer-menu-v1": "ops_consumer_choices", "solid-fluid-filter-v1": "ops_solid_fluid_filter",
             "committed-chain-facts-v1": "ops_chain_economics", "production-services-v1": "ops_production_services"}
    for name, field in names.items():
        settings, _, _ = apply(load_variant(Path("docs/rl/laya_variants") / (name + ".json")))
        assert getattr(settings, field) is True
        assert sum(getattr(settings, key) for key in names.values()) == 1
    bad = tmp_path / "bad.json"
    bad.write_text('{"version":"1.0.0","variant_id":"bad","settings":{"ops_production_services":"false"}}')
    with pytest.raises(VariantError, match="boolean"):
        load_variant(bad)


def test_chemical_services_require_the_shared_backend_recipe_contract():
    from planners.fluid_layouts import FLUID_RECIPES
    board = {"needs": [{"item": "sulfuric-acid", "condition": "unmeasured"}]}
    spec = FLUID_RECIPES["sulfuric-acid"]
    recipe = {"enabled": True, "ingredients": [
        {"type": "item", "name": name, "amount": n} for name, n in
        zip(spec["item_ingredients"], spec["item_amounts"]) ] + [
        {"type": "fluid", "name": name, "amount": n} for name, n in spec["fluid_ingredients"].items()],
        "products": [{"type": "fluid", "name": "sulfuric-acid", "amount": 50}]}
    facts = {"recipe_observations": {"sulfuric-acid": recipe}}
    assert len(add_production_service_options({"options": [], "needs": []}, board, facts)["options"]) == 1
    for field in ("ingredients", "products"):
        changed = copy.deepcopy(facts)
        changed["recipe_observations"]["sulfuric-acid"][field][0]["amount"] += 1
        assert not add_production_service_options({"options": [], "needs": []}, board, changed)["options"]
