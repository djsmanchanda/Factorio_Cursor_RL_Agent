# Path: tests/test_recipe_catalog_drift.py | Purpose: Prove the read-only recipe catalog drift checker reports recipe and game-version drift.

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from planners.recipe_data import LINE_RECIPES, RUNTIME_GAME_VERSION
from tools.check_recipe_catalog_drift import DEFAULT_CATALOG, check_catalog, main

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def catalog() -> dict:
    """The committed export relabelled as the runtime's own release."""
    payload = json.loads(DEFAULT_CATALOG.read_text(encoding="utf-8"))
    payload["fixture_provenance"]["game_version"] = RUNTIME_GAME_VERSION
    return payload


def _recipe(payload: dict, name: str) -> dict:
    return next(recipe for recipe in payload["recipes"] if recipe["name"] == name)


def test_matching_catalog_reports_no_drift(catalog) -> None:
    report = check_catalog(catalog)
    assert report["catalog_drift"] == []
    assert report["version_status"] == "current" and report["version_stale"] is False
    assert report["ok"] is True


def test_changed_ingredients_craft_time_category_and_missing_recipes_are_drift(catalog) -> None:
    drifted = copy.deepcopy(catalog)
    # The exported assembler crafts every category its line recipes use today.
    categories = sorted({_recipe(catalog, name)["category"] for name, spec in LINE_RECIPES.items()
                         if spec["machine"] == "assembling-machine-2"})
    drifted["machines"] = [{"name": "assembling-machine-2", "type": "assembling-machine", "ingredient_count": 255,
                            "crafting_speed": 0.75, "categories": categories}]
    _recipe(drifted, "electronic-circuit")["category"] = "metallurgy"
    gear = _recipe(drifted, "iron-gear-wheel")
    gear["ingredients"][0]["amount"] = 3
    gear["energy_ticks"] = 60
    drifted["recipes"].remove(_recipe(drifted, "copper-cable"))

    findings = {(item["recipe"], item["field"]): item for item in check_catalog(drifted)["catalog_drift"]}

    assert set(findings) == {
        ("copper-cable", "recipe"), ("electronic-circuit", "category"),
        ("iron-gear-wheel", "energy_ticks"), ("iron-gear-wheel", "ingredients"),
    }
    assert findings[("electronic-circuit", "category")]["actual"] == "metallurgy"
    assert findings[("iron-gear-wheel", "ingredients")]["actual"] == {"item:iron-plate": 3}
    assert findings[("iron-gear-wheel", "energy_ticks")] == {
        "recipe": "iron-gear-wheel", "field": "energy_ticks", "expected": 30, "actual": 60,
    }


def test_fluid_item_type_changes_are_drift(catalog) -> None:
    drifted = copy.deepcopy(catalog)
    acid = next(part for part in _recipe(drifted, "processing-unit")["ingredients"] if part["name"] == "sulfuric-acid")
    acid["type"] = "item"
    _recipe(drifted, "plastic-bar")["products"][0]["type"] = "fluid"

    report = check_catalog(drifted)
    findings = {(item["recipe"], item["field"]): item for item in report["catalog_drift"]}

    assert set(findings) == {("processing-unit", "ingredients"), ("plastic-bar", "product")}
    assert "item:sulfuric-acid" in findings[("processing-unit", "ingredients")]["actual"]
    assert findings[("plastic-bar", "product")]["actual"] == {"fluid:plastic-bar": 2}
    assert report["ok"] is False


@pytest.mark.parametrize("payload", ["null", "7", "[]"])
def test_non_object_catalog_is_an_input_error(tmp_path, capsys, payload) -> None:
    path = tmp_path / "catalog.json"
    path.write_text(payload, encoding="utf-8")
    with pytest.raises(ValueError, match="JSON object"):
        check_catalog(json.loads(payload))
    assert main(["--catalog", str(path)]) == 2
    assert "catalog must be a JSON object" in capsys.readouterr().err


@pytest.mark.parametrize(("version", "status"), [("2.0.77", "stale"), ("9.0.0", "ahead"), (None, "unknown")])
def test_catalog_from_another_release_is_not_current(catalog, version, status) -> None:
    if version is None:
        del catalog["fixture_provenance"]
    else:
        catalog["fixture_provenance"]["game_version"] = version
    report = check_catalog(catalog)
    assert report["catalog_drift"] == []
    assert report["version_status"] == status
    assert report["version_stale"] is (status == "stale")
    assert report["ok"] is False


def test_cli_reads_the_committed_fixture_and_labels_raw_exports(tmp_path, capsys) -> None:
    fixture = json.loads(DEFAULT_CATALOG.read_text(encoding="utf-8"))
    recorded = fixture["fixture_provenance"]["game_version"]
    assert main(["--json"]) == (0 if recorded == RUNTIME_GAME_VERSION else 1)
    report = json.loads(capsys.readouterr().out)
    assert report["catalog_drift"] == [] and report["catalog_game_version"] == recorded

    raw = tmp_path / "recipe_catalog_1.json"
    del fixture["fixture_provenance"]
    raw.write_text(json.dumps(fixture), encoding="utf-8")
    assert main(["--catalog", str(raw), "--game-version", RUNTIME_GAME_VERSION]) == 0
    assert capsys.readouterr().out.rstrip().endswith("OK")
    assert main(["--catalog", str(tmp_path / "missing.json")]) == 2
    raw.write_text(json.dumps({"version": "1.2.0", "recipes": []}), encoding="utf-8")
    assert main(["--catalog", str(raw)]) == 2


def test_runtime_version_is_the_documented_native_runtime() -> None:
    operations = (ROOT / "docs" / "factorio_operations.md").read_text(encoding="utf-8")
    assert f"The current native runtime is **Factorio {RUNTIME_GAME_VERSION} " in operations
