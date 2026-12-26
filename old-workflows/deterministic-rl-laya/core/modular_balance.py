# Path: core/modular_balance.py
# Purpose: Solve exact rational material rates across a validated solid single-output recipe subset.

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
import math
from typing import Any

from core.material_balance import solve_fixed_balance

MAX_GRAPH_NODES = 64


@dataclass(frozen=True)
class _ValidatedRecipe:
    effective_output: Fraction
    ingredients: tuple[tuple[str, Fraction], ...]


def exact_rate(value: object, label: str = "rate") -> Fraction:
    """Preserve observed decimal values without importing binary float roundoff."""
    if type(value) not in (int, float, Fraction, Decimal) or (
            isinstance(value, float) and not math.isfinite(value)) or (
            isinstance(value, Decimal) and not value.is_finite()):
        raise ValueError(f"{label} must be a finite number")
    return Fraction(str(value)) if isinstance(value, float) else Fraction(value)


def _positive(value: object, label: str) -> Fraction:
    rate = exact_rate(value, label)
    if rate <= 0:
        raise ValueError(f"{label} must be positive")
    return rate


def _require_name(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value


def _validate_recipe(item: str, spec: object) -> _ValidatedRecipe:
    if (not isinstance(spec, Mapping) or spec.get("enabled") is not True
            or spec.get("arithmetic_supported") is not True or spec.get("product_type") != "item"):
        raise ValueError(f"Unsupported solid recipe {item}")
    amount = _positive(spec.get("product_amount"), item)
    if "products" in spec:
        products = spec["products"]
        if not isinstance(products, (list, tuple)) or len(products) != 1 or not isinstance(products[0], Mapping):
            raise ValueError(f"Expected one product for {item}")
        product = products[0]
        if (product.get("name") != item or product.get("type", "item") != "item"
                or exact_rate(product.get("amount")) != amount or "amount_min" in product or "amount_max" in product
                or any(exact_rate(product.get(key, 0)) for key in ("extra_count_fraction", "ignored_by_productivity"))):
            raise ValueError(f"Uncertain product for {item}")
        if "independent_probability" in product:
            shared = product.get("shared_probability")
            certain = (exact_rate(product["independent_probability"]) == 1 and isinstance(shared, Mapping)
                       and exact_rate(shared.get("min")) == 0 and exact_rate(shared.get("max")) == 1)
        else:
            certain = exact_rate(product.get("probability")) == 1
        if not certain:
            raise ValueError(f"Probabilistic yield for {item}")
    if "energy_ticks" in spec:
        _positive(spec["energy_ticks"], "energy_ticks")
    bonus = exact_rate(spec.get("productivity_bonus", 0))
    if bonus < 0 or not isinstance(spec.get("ingredients"), (list, tuple)):
        raise ValueError(f"Invalid productivity or ingredients for {item}")
    ingredients = []
    for part in spec["ingredients"]:
        if not isinstance(part, Mapping) or part.get("type", "item") != "item":
            raise ValueError(f"Expected solid inputs for {item}")
        name = _require_name(part.get("name"), "ingredient")
        ingredients.append((name, _positive(part.get("amount"), name)))
    return _ValidatedRecipe(amount * (1 + bonus), tuple(ingredients))


def solve_block_rates(
    targets: Mapping[str, int | float | Decimal | Fraction],
    recipes: Mapping[str, Mapping[str, Any]],
    *,
    max_nodes: int = MAX_GRAPH_NODES,
) -> dict[str, Fraction]:
    """Solve exact total required material rates (units/s) for reachable products and leaves.

    Items present in ``recipes`` are expanded and validated as enabled, solid,
    single-output deterministic recipes; all items outside ``recipes`` are leaves.
    Shared dependencies are counted once at their total required rate.
    """
    if type(max_nodes) is not int or not 1 <= max_nodes <= MAX_GRAPH_NODES:
        raise ValueError("Invalid graph size limit")
    if not isinstance(targets, Mapping) or not targets:
        raise ValueError("targets must be a non-empty mapping")
    if not isinstance(recipes, Mapping):
        raise ValueError("recipes must be a mapping")

    target_rates: dict[str, Fraction] = {}
    for raw_item, raw_rate in targets.items():
        item = _require_name(raw_item, "target item")
        target_rates[item] = _positive(raw_rate, item)

    validated: dict[str, _ValidatedRecipe] = {}
    nodes: set[str] = set()
    state: dict[str, int] = {}
    path: list[str] = []

    def visit(item: str) -> None:
        status = state.get(item, 0)
        if status == 1:
            raise ValueError(f"recipe cycle detected: {' -> '.join([*path, item])}")
        if status == 2:
            return
        if len(nodes) >= max_nodes:
            raise ValueError(f"reachable graph exceeds limit of {max_nodes} nodes")
        nodes.add(item)
        if item not in recipes:
            state[item] = 2
            return
        recipe = _validate_recipe(item, recipes[item])
        validated[item] = recipe
        state[item] = 1
        path.append(item)
        for ingredient_name, _ in recipe.ingredients:
            visit(ingredient_name)
        path.pop()
        state[item] = 2

    for item in sorted(target_rates):
        visit(item)

    ordered = sorted(nodes)
    index = {item: pos for pos, item in enumerate(ordered)}
    size = len(ordered)
    coefficients: list[list[Fraction]] = [[Fraction(0)] * size for _ in range(size)]
    demand = [target_rates.get(item, Fraction(0)) for item in ordered]

    for col, item in enumerate(ordered):
        recipe = validated.get(item)
        if recipe is None:
            coefficients[col][col] = Fraction(1)
        else:
            coefficients[col][col] = recipe.effective_output
            for ingredient_name, amount in recipe.ingredients:
                coefficients[index[ingredient_name]][col] -= amount

    solution = solve_fixed_balance(coefficients, demand)
    if solution.status != "unique" or solution.rates is None:
        raise ValueError(f"material balance is {solution.status}")

    rates: dict[str, Fraction] = {}
    for pos, item in enumerate(ordered):
        solved = solution.rates[pos]
        recipe = validated.get(item)
        material_rate = solved if recipe is None else solved * recipe.effective_output
        if material_rate <= 0:
            raise ValueError(f"non-positive solved rate for {item!r}: {material_rate}")
        rates[item] = material_rate
    return rates
