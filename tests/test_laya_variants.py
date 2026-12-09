# Path: tests/test_laya_variants.py | Purpose: Protect Laya variants: patched catalogs still verify against the docs, settings are checked, the baseline is the default.

import dataclasses
import json

import pytest

from orchestrator.laya_knowledge import load_guideline_context
from training.laya_clean_runner import MISSION_CATALOG, ROOT, Settings
from tests.support.variant_catalog import variant_catalog
from training.laya_guided_policy import load_preferences
from training.laya_variants import VariantError, apply, load_variant


def test_baseline_is_the_current_workflow():
    settings, policy, runtime = apply(load_variant(None))
    assert settings == Settings() and settings.catalog == MISSION_CATALOG and not policy and not runtime


def test_catalog_patch_changes_only_weights_and_still_verifies(variant_catalog):
    root, apply_variant = variant_catalog
    variant = load_variant(ROOT / "docs/rl/laya_variants/archive/goal-weight-10.json")
    settings, _, _ = apply_variant(variant)
    prefs = load_preferences(root / settings.catalog)
    assert prefs["mission.phase-goals-first"][0]["weight"] == 10.0
    assert prefs["mission.serve-bottleneck"] == load_preferences()["mission.serve-bottleneck"]
    load_guideline_context(root, ["*"], catalog=settings.catalog, max_rules=32)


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


def test_dedicated_science_combined_variant_layers_both_opt_ins():
    directory = ROOT / "docs/rl/laya_variants"
    base, _, _ = apply(load_variant(directory / "ops-dedicated-science-incremental-lab-feeds.json"))
    combined, _, _ = apply(load_variant(directory / "ops-dedicated-science-seq-shared.json"))
    assert not base.ops_dedicated_science_sequential_packs and not base.ops_shared_science_feedstocks
    assert combined == dataclasses.replace(
        base, ops_dedicated_science_sequential_packs=True, ops_shared_science_feedstocks=True,
    )
