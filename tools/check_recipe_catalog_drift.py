#!/usr/bin/env python3
# Path: tools/check_recipe_catalog_drift.py | Purpose: Read-only comparison of an exported recipe catalog with planners/recipe_data.py and RUNTIME_GAME_VERSION.

"""Report where an exported recipe catalog disagrees with the planner's constants.

The catalog is the JSON written by the mod command
``/export_recipe_catalog player`` (or the committed fixture
``tests/fixtures/player_recipe_catalog.json``). Every assembled recipe in
``planners.recipe_data.LINE_RECIPES`` is checked for presence, typed
ingredients (item or fluid, name, amount), its typed primary product and craft
time; when the export lists
crafting machines, the recipe's category must be one its machine can craft.
Furnace recipes are planner shorthands and only get the category check.

The catalog's game version comes from ``fixture_provenance.game_version`` or,
for a raw mod export, from ``--game-version``. It is compared with
``RUNTIME_GAME_VERSION``: an older export is ``stale``, a newer one ``ahead``.

The tool only reads the file; it never connects to Factorio. Exit status is 0
when there is no drift and the version is current, 1 otherwise, and 2 when the
catalog cannot be read or validated. Usage::

    python tools/check_recipe_catalog_drift.py [--catalog PATH] [--game-version X.Y.Z] [--json]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from jsonschema import ValidationError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.recipe_dag import validate_recipe_catalog  # noqa: E402
from planners.recipe_data import LINE_RECIPES, RUNTIME_GAME_VERSION  # noqa: E402

DEFAULT_CATALOG = ROOT / "tests" / "fixtures" / "player_recipe_catalog.json"
_SHORTHAND_MACHINES = {"electric-furnace"}


def _version_key(version: str) -> tuple[int, ...]:
    parts = version.split(".")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        raise ValueError(f"game version must be X.Y.Z, got {version!r}")
    return tuple(int(part) for part in parts)


def version_status(catalog_version: str | None, runtime_version: str = RUNTIME_GAME_VERSION) -> str:
    """``current``, ``stale`` (older export), ``ahead`` (newer export) or ``unknown``."""
    if catalog_version is None:
        return "unknown"
    catalog_key, runtime_key = _version_key(catalog_version), _version_key(runtime_version)
    if catalog_key == runtime_key:
        return "current"
    return "stale" if catalog_key < runtime_key else "ahead"


def catalog_drift(catalog: Mapping, line_recipes: Mapping[str, Mapping] | None = None) -> list[dict[str, Any]]:
    """One finding per planner fact the exported catalog contradicts, in recipe order."""
    line_recipes = LINE_RECIPES if line_recipes is None else line_recipes
    recipes = {recipe["name"]: recipe for recipe in catalog["recipes"]}
    machine_categories = {machine["name"]: set(machine["categories"]) for machine in catalog.get("machines", [])}
    findings: list[dict[str, Any]] = []

    def drift(name: str, field: str, expected: Any, actual: Any) -> None:
        findings.append({"recipe": name, "field": field, "expected": expected, "actual": actual})

    def typed(parts) -> dict[str, Any]:
        return {f"{part['type']}:{part['name']}": part["amount"] for part in parts}

    for name in sorted(line_recipes):
        spec = line_recipes[name]
        actual = recipes.get(name)
        shorthand = spec["machine"] in _SHORTHAND_MACHINES
        if actual is None:
            if not shorthand:
                drift(name, "recipe", "present", None)
            continue
        if spec["machine"] in machine_categories and actual["category"] not in machine_categories[spec["machine"]]:
            drift(name, "category", sorted(machine_categories[spec["machine"]]), actual["category"])
        if shorthand:
            continue
        # The planner models belt-fed ingredients as items and pipe-fed ones as
        # fluids, and every line product as an item.
        expected_ingredients = {f"item:{item}": amount
                                for item, amount in zip(spec["ingredients"], spec["amounts"], strict=True)}
        expected_ingredients.update({f"fluid:{fluid}": amount
                                     for fluid, amount in spec.get("fluid_ingredients", {}).items()})
        live_ingredients = typed(actual["ingredients"])
        if expected_ingredients != live_ingredients:
            drift(name, "ingredients", expected_ingredients, live_ingredients)
        expected_product = {f"item:{name}": spec["product_amount"]}
        live_product = {key: amount for key, amount in typed(actual["products"]).items()
                        if key.split(":", 1)[1] == name}
        if expected_product != live_product:
            drift(name, "product", expected_product, live_product)
        if round(spec["craft_time"] * 60) != actual["energy_ticks"]:
            drift(name, "energy_ticks", round(spec["craft_time"] * 60), actual["energy_ticks"])
    return findings


def check_catalog(
    catalog: Mapping,
    *,
    game_version: str | None = None,
    runtime_version: str = RUNTIME_GAME_VERSION,
    line_recipes: Mapping[str, Mapping] | None = None,
) -> dict[str, Any]:
    """Validate the export, then report recipe drift and version staleness."""
    if not isinstance(catalog, Mapping):
        raise ValueError(f"catalog must be a JSON object, got {type(catalog).__name__}")
    validate_recipe_catalog(catalog)
    recorded = (catalog.get("fixture_provenance") or {}).get("game_version")
    if game_version is not None and recorded is not None and game_version != recorded:
        raise ValueError(f"--game-version {game_version} contradicts fixture provenance {recorded}")
    catalog_version = game_version or recorded
    status = version_status(catalog_version, runtime_version)
    findings = catalog_drift(catalog, line_recipes)
    return {
        "runtime_game_version": runtime_version,
        "catalog_game_version": catalog_version,
        "version_status": status,
        "version_stale": status == "stale",
        "catalog_drift": findings,
        "checked_recipes": len(LINE_RECIPES if line_recipes is None else line_recipes),
        "ok": not findings and status == "current",
    }


def _text(report: Mapping[str, Any], catalog_path: Path) -> str:
    lines = [
        f"catalog: {catalog_path}",
        f"game version: {report['catalog_game_version'] or 'unknown'} "
        f"(runtime {report['runtime_game_version']}): {report['version_status']}",
        f"catalog_drift: {len(report['catalog_drift'])} finding(s) over {report['checked_recipes']} recipes",
    ]
    lines.extend(
        f"  {item['recipe']}.{item['field']}: planner {item['expected']!r} != catalog {item['actual']!r}"
        for item in report["catalog_drift"]
    )
    problems = [f"{len(report['catalog_drift'])} drift finding(s)"] if report["catalog_drift"] else []
    if report["version_status"] != "current":
        problems.append(f"game version {report['version_status']}")
    lines.append("OK" if report["ok"] else "NOT OK: " + ", ".join(problems))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG, help="exported recipe catalog JSON")
    parser.add_argument("--game-version", help="game version of a raw export without fixture provenance")
    parser.add_argument("--json", action="store_true", help="emit the report as JSON")
    args = parser.parse_args(argv)
    try:
        catalog = json.loads(args.catalog.read_text(encoding="utf-8"))
        if args.game_version is not None:
            _version_key(args.game_version)
        report = check_catalog(catalog, game_version=args.game_version)
    except ValidationError as error:
        print(f"cannot check {args.catalog}: catalog fails schema: {error.message}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as error:
        print(f"cannot check {args.catalog}: {type(error).__name__}: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True) if args.json else _text(report, args.catalog))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
