# Path: tests/test_laya_variants.py | Purpose: Protect Laya variants: patched catalogs still verify against the docs, settings are checked, the baseline is the default.

import dataclasses
import json

import pytest

from orchestrator.laya_knowledge import load_guideline_context
from training.laya_clean_runner import MISSION_CATALOG, ROOT, Settings
from training.laya_guided_policy import GuidedPolicy, load_preferences
from training.laya_mission import PHASES
from training.laya_variants import VariantError, apply, load_variant


def test_baseline_is_the_current_workflow():
    settings, policy, runtime = apply(load_variant(None))
    assert settings == Settings() and settings.catalog == MISSION_CATALOG and not policy and not runtime


def test_catalog_patch_changes_only_weights_and_still_verifies():
    variant = load_variant(ROOT / "docs/rl/laya_variants/archive/goal-weight-10.json")
    settings, _, _ = apply(variant)
    prefs = load_preferences(ROOT / settings.catalog)
    assert prefs["mission.phase-goals-first"][0]["weight"] == 10.0
    assert prefs["mission.serve-bottleneck"] == load_preferences()["mission.serve-bottleneck"]
    load_guideline_context(ROOT, PHASES[0]["scopes"], catalog=settings.catalog, max_rules=32)  # quotes verified


def test_catalog_replacement_keeps_the_previous_file_readable(tmp_path, monkeypatch):
    from training import laya_variants as variants
    monkeypatch.setattr(variants, "ROOT", tmp_path)
    monkeypatch.setattr(variants, "GENERATED", tmp_path / "generated")
    base = tmp_path / "base.json"
    base.write_text(json.dumps({"rules": [{"rule_id": "rule", "note": "old"}]}))
    variant = {"variant_id": "test", "catalog": "base.json", "catalog_patch": {"rule": {"weight": 2}}}
    target = tmp_path / variants._catalog(variant)
    old = target.read_text()
    base.write_text(json.dumps({"rules": [{"rule_id": "rule", "note": "new"}]}))
    replace = variants.os.replace

    def checked_replace(source, destination):
        assert target.read_text() == old
        assert json.loads(source.read_text())["rules"][0]["note"] == "new"
        replace(source, destination)

    monkeypatch.setattr(variants.os, "replace", checked_replace)
    variants._catalog(variant)
    assert json.loads(target.read_text())["rules"][0]["note"] == "new"
    assert list((tmp_path / "generated").iterdir()) == [target]


@pytest.mark.parametrize("bad", [{"settings": {"no_such_knob": 1}}, {"catalog_patch": {"mission.nope": {}}}, {"extra": 1}])
def test_bad_variants_fail_closed(tmp_path, bad):
    path = tmp_path / "v.json"
    path.write_text(json.dumps({"version": "1.0.0", "variant_id": "bad", **bad}))
    with pytest.raises(VariantError):
        apply(load_variant(path))


def test_main_behavior_overrides_fail_closed_at_load(tmp_path):
    path = tmp_path / "v.json"

    def load(overrides):
        path.write_text(json.dumps({"version": "1.0.0", "variant_id": "bisect",
                                    "settings": {"main_behavior_overrides": overrides}}))
        return load_variant(path)

    for bad, reason in (("bridge_hop_latice", "unknown"), ("starter_provider_retention", "protected"),
                        (["bridge_hop_lattice"], "comma-separated string")):
        with pytest.raises(VariantError, match=reason):
            load(bad)
    assert apply(load("bridge_hop_lattice"))[0].main_behavior_overrides == "bridge_hop_lattice"


NO_REPEAT = ROOT / "docs/rl/laya_variants/ops-steel-no-repeat.json"
OPS_CATALOG = "docs/rl/laya_ops_guidelines.json"


def test_no_repeat_variant_changes_only_the_history_rule():
    variant = load_variant(NO_REPEAT)
    assert set(variant) == {"version", "variant_id", "description", "catalog", "catalog_patch"}
    assert set(variant["catalog_patch"]) == {"mission.ops-history-no-repeat"}
    settings, policy, runtime = apply(variant)
    assert not policy and not runtime
    base, patched = load_preferences(ROOT / OPS_CATALOG), load_preferences(ROOT / settings.catalog)
    assert patched["mission.ops-history-no-repeat"] == [{"when": {"repeat_fails": 2}, "weight": 0.2},
                                                        {"when": {"repeat_fails": 3}, "weight": 0.05}]
    assert {k for k in set(base) | set(patched) if base.get(k) != patched.get(k)} == {"mission.ops-history-no-repeat"}


def test_no_repeat_variant_lowers_steel_after_two_same_failures():
    fixture = json.loads((ROOT / "tests/fixtures/laya_steel_repeat_state.json").read_text())
    state, menu = fixture["state"], fixture["menu"]
    settings, _, _ = apply(load_variant(NO_REPEAT))

    def steel(rows):
        return next(row for row in rows if row["option_id"] == "op.steel")

    baseline = steel(GuidedPolicy(0, epsilon=0.15, preferences=load_preferences(ROOT / OPS_CATALOG)).distribution(state, menu))
    variant = steel(GuidedPolicy(0, epsilon=0.15, preferences=load_preferences(ROOT / settings.catalog)).distribution(state, menu))
    assert baseline["features"]["repeat_fails"] == 2
    assert "mission.ops-history-no-repeat" not in baseline["rules"] and "mission.ops-history-no-repeat" in variant["rules"]
    assert variant["probability"] < baseline["probability"]


@pytest.mark.parametrize("name, setting", [("ops-no-hidden-extend", "ops_no_hidden_extend_substitution"),
                                           ("ops-expose-chemical-rungs", "ops_expose_chemical_ladder_rungs"),
                                           ("ops-main-geometry-safety", "ops_main_geometry_safety"),
                                           ("ops-main-full-semantics", "ops_main_full_semantics"),
                                           ("ops-power-shortfall-gate", "ops_power_shortfall_unlocks_power_district"),
                                           ("ops-steel-demand-promotion", "ops_steel_demand_unlocks_promotion"),
                                           ("ops-expandable-mall-grid", "ops_expandable_mall_grid"),
                                           ("ops-release-placed-mall-bill", "ops_release_placed_mall_bill"),
                                           ("ops-dependency-depth-reservations",
                                            "ops_dependency_depth_reservations"),
                                           ("ops-per-packet-oil-precheck", "ops_per_packet_oil_precheck"),
                                           ("ops-scale-oil", "ops_scale_oil"),
                                           ("ops-unbounded-plate-extraction", "ops_unbounded_post_plastic_extraction"),
                                           ("ops-measured-belt-furnace-gates", "ops_measured_belt_furnace_gates"),
                                           ("ops-hard-filter-dead-extensions", "ops_hard_filter_terminal_extension_block")])
def test_operation_boundary_variants_change_one_default_off_setting(name, setting):
    variant = load_variant(ROOT / f"docs/rl/laya_variants/{name}.json")
    assert variant["variant_id"] == name and set(variant["settings"]) == {setting}
    settings, policy, runtime = apply(variant)
    assert not policy and not runtime and getattr(Settings(), setting) is False
    assert settings == dataclasses.replace(Settings(), catalog=OPS_CATALOG, **{setting: True})


def test_dedicated_science_combined_variant_layers_both_opt_ins():
    directory = ROOT / "docs/rl/laya_variants"
    base, _, _ = apply(load_variant(directory / "ops-dedicated-science-incremental-lab-feeds.json"))
    combined, _, _ = apply(load_variant(directory / "ops-dedicated-science-seq-shared.json"))
    assert not base.ops_dedicated_science_sequential_packs and not base.ops_shared_science_feedstocks
    assert combined == dataclasses.replace(
        base, ops_dedicated_science_sequential_packs=True, ops_shared_science_feedstocks=True,
    )
