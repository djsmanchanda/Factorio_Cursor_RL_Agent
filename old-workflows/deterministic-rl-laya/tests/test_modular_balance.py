# Path: tests/test_modular_balance.py
# Purpose: Verify exact fixed-system material balance and modular block-rate solver contracts.

from decimal import Decimal
from fractions import Fraction

import pytest

from core.material_balance import BalanceSolution, solve_fixed_balance
from core.modular_balance import MAX_GRAPH_NODES, solve_block_rates

pytestmark = pytest.mark.contracts


def _recipe(
    name: str,
    yield_amount: int | float | Fraction,
    ingredients: dict[str, int | float | Fraction],
    *,
    productivity_bonus: int | float | Fraction | None = None,
    enabled: object = True,
    arithmetic_supported: object = True,
    product_type: object = "item",
    energy_ticks: object = 60,
    product_extra: dict | None = None,
) -> dict:
    product = {"name": name, "type": product_type, "amount": yield_amount, "probability": 1}
    if product_extra:
        product.update(product_extra)
    spec = {
        "enabled": enabled,
        "arithmetic_supported": arithmetic_supported,
        "product_amount": yield_amount,
        "product_type": product_type,
        "energy_ticks": energy_ticks,
        "products": [product],
        "ingredients": [
            {"name": part, "type": "item", "amount": amount}
            for part, amount in ingredients.items()
        ],
    }
    if productivity_bonus is not None:
        spec["productivity_bonus"] = productivity_bonus
    return spec


# --- core.material_balance solver cases ---


def test_solve_fixed_balance_unique_and_cyclic_systems():
    assert solve_fixed_balance([[1, -1], [0, 2]], [0, 2]) == BalanceSolution(
        "unique", (Fraction(1), Fraction(1))
    )
    assert solve_fixed_balance([[2, -1], [1, 1]], [1, 1]) == BalanceSolution(
        "unique", (Fraction(2, 3), Fraction(1, 3))
    )


def test_solve_fixed_balance_rectangular_degenerate_and_negative_cases():
    assert solve_fixed_balance([[1], [2]], [2, 4]) == BalanceSolution("unique", (Fraction(2),))
    assert solve_fixed_balance([[1], [2]], [2, 5]).status == "inconsistent"
    assert solve_fixed_balance([[1, 1]], [1]).status == "underdetermined"
    assert solve_fixed_balance([[0, 0]], [1]).status == "inconsistent"
    assert solve_fixed_balance([[0, 0]], [0]).status == "underdetermined"
    assert solve_fixed_balance([[1]], [-1]) == BalanceSolution("unique", (Fraction(-1),))


@pytest.mark.parametrize(
    "matrix,demand",
    [([], []), ([[1]], []), ([[]], [1]), ([[1], [1, 2]], [1, 2])],
)
def test_solve_fixed_balance_invalid_dimensions(matrix, demand):
    with pytest.raises(ValueError):
        solve_fixed_balance(matrix, demand)


@pytest.mark.parametrize("matrix,demand", [([[0.1]], [1]), ([[True]], [1]), ([[1]], [False])])
def test_solve_fixed_balance_rejects_floats_and_bools(matrix, demand):
    with pytest.raises(TypeError):
        solve_fixed_balance(matrix, demand)


# --- core.modular_balance regressions ---


def test_two_science_packs_share_advanced_circuit_and_ignore_unreachable():
    recipes = {
        "chemical-science-pack": _recipe(
            "chemical-science-pack", 2, {"advanced-circuit": 3, "engine-unit": 2, "sulfur": 1}
        ),
        "production-science-pack": _recipe(
            "production-science-pack", 3, {"rail": 30, "electric-furnace": 1, "productivity-module": 1}
        ),
        "electric-furnace": _recipe(
            "electric-furnace", 1, {"advanced-circuit": 5, "steel-plate": 10, "stone-brick": 10}
        ),
        "productivity-module": _recipe(
            "productivity-module", 1, {"advanced-circuit": 5, "electronic-circuit": 5}
        ),
        "advanced-circuit": _recipe(
            "advanced-circuit", 1, {"electronic-circuit": 2, "plastic-bar": 2, "copper-cable": 4}
        ),
        "electronic-circuit": _recipe("electronic-circuit", 1, {"iron-plate": 1, "copper-cable": 3}),
        "copper-cable": _recipe("copper-cable", 2, {"copper-plate": 1}),
        "rail": _recipe("rail", 2, {"stone": 1, "iron-stick": 1, "steel-plate": 1}),
        "iron-stick": _recipe("iron-stick", 2, {"iron-plate": 1}),
        "engine-unit": _recipe("engine-unit", 1, {"steel-plate": 1, "iron-gear-wheel": 1, "pipe": 2}),
        "iron-gear-wheel": _recipe("iron-gear-wheel", 1, {"iron-plate": 2}),
        "pipe": _recipe("pipe", 1, {"iron-plate": 1}),
        # Unreachable invalid/disabled/cyclic/malformed recipes must not affect the result.
        "unreachable-disabled": _recipe("unreachable-disabled", 1, {"iron-plate": 1}, enabled=False),
        "unreachable-fluid": _recipe("unreachable-fluid", 10, {"crude-oil": 10}, product_type="fluid"),
        "unreachable-cycle-a": _recipe("unreachable-cycle-a", 1, {"unreachable-cycle-b": 1}),
        "unreachable-cycle-b": _recipe("unreachable-cycle-b", 1, {"unreachable-cycle-a": 1}),
        "unreachable-malformed": "not-a-mapping",
    }

    rates = solve_block_rates(
        {"chemical-science-pack": 0.25, "production-science-pack": Fraction(1, 4)},
        recipes,
    )

    assert rates == {
        "chemical-science-pack": Fraction(1, 4),
        "production-science-pack": Fraction(1, 4),
        "electric-furnace": Fraction(1, 12),
        "productivity-module": Fraction(1, 12),
        "advanced-circuit": Fraction(29, 24),
        "electronic-circuit": Fraction(17, 6),
        "copper-cable": Fraction(40, 3),
        "rail": Fraction(5, 2),
        "iron-stick": Fraction(5, 4),
        "engine-unit": Fraction(1, 4),
        "iron-gear-wheel": Fraction(1, 4),
        "pipe": Fraction(1, 2),
        "copper-plate": Fraction(20, 3),
        "iron-plate": Fraction(107, 24),
        "plastic-bar": Fraction(29, 12),
        "steel-plate": Fraction(7, 3),
        "stone": Fraction(5, 4),
        "stone-brick": Fraction(5, 6),
        "sulfur": Fraction(1, 8),
    }


def test_target_that_is_also_intermediate_and_leaf_targets():
    recipes = {
        "advanced-circuit": _recipe("advanced-circuit", 1, {"electronic-circuit": 2, "copper-cable": 4}),
        "electronic-circuit": _recipe("electronic-circuit", 1, {"iron-plate": 1, "copper-cable": 3}),
    }
    rates = solve_block_rates(
        {"advanced-circuit": 1, "electronic-circuit": Decimal("0.5"), "coal": 0.1},
        recipes,
    )
    assert rates == {
        "advanced-circuit": Fraction(1),
        "electronic-circuit": Fraction(5, 2),
        "iron-plate": Fraction(5, 2),
        "copper-cable": Fraction(23, 2),
        "coal": Fraction(1, 10),
    }


def test_productivity_bonus_reduces_upstream_inputs_exactly():
    recipes = {
        "pack": _recipe("pack", 1, {"cable": 5}, productivity_bonus=0.25),
        "cable": _recipe("cable", 2, {"copper-plate": 3}, productivity_bonus=Fraction(1, 5)),
    }
    rates = solve_block_rates({"pack": 1}, recipes)
    # pack effective output = 1 * 5/4 = 5/4 -> crafts = 4/5 -> cable = 4
    # cable effective output = 2 * 6/5 = 12/5 -> crafts = 5/3 -> copper-plate = 5
    assert rates == {
        "pack": Fraction(1),
        "cable": Fraction(4),
        "copper-plate": Fraction(5),
    }

    zero_prod = {"gear": _recipe("gear", 1, {"iron-plate": 2}, productivity_bonus=0)}
    default_prod = {"gear": _recipe("gear", 1, {"iron-plate": 2})}
    assert solve_block_rates({"gear": 3}, zero_prod) == solve_block_rates({"gear": 3}, default_prod)


def test_factorio_2_1_shared_probability_product_accepted():
    recipe = _recipe("gear", 1, {"iron-plate": 2})
    recipe["products"] = [
        {
            "name": "gear",
            "type": "item",
            "amount": 1,
            "independent_probability": 1,
            "shared_probability": {"min": 0, "max": 1},
            "extra_count_fraction": 0,
            "ignored_by_productivity": 0,
        }
    ]
    assert solve_block_rates({"gear": 2}, {"gear": recipe}) == {
        "gear": Fraction(2),
        "iron-plate": Fraction(4),
    }


def test_node_limit_boundary():
    recipes = {f"n{i}": _recipe(f"n{i}", 1, {f"n{i + 1}": 1}) for i in range(MAX_GRAPH_NODES - 1)}
    solved = solve_block_rates({"n0": 1}, recipes)
    assert len(solved) == MAX_GRAPH_NODES
    assert solved[f"n{MAX_GRAPH_NODES - 1}"] == Fraction(1)

    recipes[f"n{MAX_GRAPH_NODES - 1}"] = _recipe(f"n{MAX_GRAPH_NODES - 1}", 1, {f"n{MAX_GRAPH_NODES}": 1})
    with pytest.raises(ValueError, match="limit"):
        solve_block_rates({"n0": 1}, recipes)


@pytest.mark.parametrize(
    "targets,recipes",
    [
        ({}, {}),
        ([], {}),
        ({"": 1}, {}),
        ({"   ": 1}, {}),
        ({"a": 0}, {}),
        ({"a": -1}, {}),
        ({"a": True}, {}),
        ({"a": False}, {}),
        ({"a": float("nan")}, {}),
        ({"a": float("inf")}, {}),
        ({"a": float("-inf")}, {}),
        ({"a": Decimal("NaN")}, {}),
        ({"a": "1"}, {}),
        ({"a": None}, {}),
        ({"a": 1}, "not-a-mapping"),
    ],
)
def test_invalid_targets_and_containers_rejected(targets, recipes):
    with pytest.raises(ValueError):
        solve_block_rates(targets, recipes)


@pytest.mark.parametrize(
    "bad_recipe",
    [
        "not-a-dict",
        _recipe("a", 1, {"b": 1}, enabled=False),
        _recipe("a", 1, {"b": 1}, enabled=None),
        _recipe("a", 1, {"b": 1}, arithmetic_supported=False),
        _recipe("a", 1, {"b": 1}, arithmetic_supported=None),
        _recipe("a", 1, {"b": 1}, product_type="fluid"),
        _recipe("a", 0, {"b": 1}),
        _recipe("a", -1, {"b": 1}),
        _recipe("a", True, {"b": 1}),
        _recipe("a", 1, {"b": 0}),
        _recipe("a", 1, {"b": -2}),
        _recipe("a", 1, {"b": True}),
        _recipe("a", 1, {"b": float("nan")}),
        _recipe("a", 1, {"b": 1}, productivity_bonus=-0.1),
        _recipe("a", 1, {"b": 1}, productivity_bonus=True),
        _recipe("a", 1, {"b": 1}, productivity_bonus=float("inf")),
        _recipe("a", 1, {"b": 1}, energy_ticks=0),
        _recipe("a", 1, {"b": 1}, energy_ticks=True),
        _recipe("a", 1, {"b": 1}, product_extra={"probability": 0.5}),
        _recipe("a", 1, {"b": 1}, product_extra={"probability": True}),
        _recipe("a", 1, {"b": 1}, product_extra={"amount_min": 1, "amount_max": 2}),
        _recipe("a", 1, {"b": 1}, product_extra={"extra_count_fraction": 0.5}),
        _recipe("a", 1, {"b": 1}, product_extra={"ignored_by_productivity": 1}),
        _recipe("a", 1, {"b": 1}, product_extra={"name": "other"}),
        _recipe("a", 1, {"b": 1}, product_extra={"amount": 2}),
        {**_recipe("a", 1, {"b": 1}), "products": []},
        {
            **_recipe("a", 1, {"b": 1}),
            "products": [
                {"name": "a", "type": "item", "amount": 1, "probability": 1},
                {"name": "c", "type": "item", "amount": 1, "probability": 1},
            ],
        },
        {**_recipe("a", 1, {"b": 1}), "ingredients": [{"name": "water", "type": "fluid", "amount": 5}]},
        {**_recipe("a", 1, {"b": 1}), "ingredients": "bad"},
        {**_recipe("a", 1, {"b": 1}), "productivity_bonus": None},
    ],
)
def test_invalid_reachable_recipes_rejected(bad_recipe):
    with pytest.raises(ValueError):
        solve_block_rates({"a": 1}, {"a": bad_recipe})


def test_cycles_and_invalid_max_nodes_rejected():
    with pytest.raises(ValueError, match="cycle"):
        solve_block_rates({"a": 1}, {"a": _recipe("a", 1, {"a": 1})})

    with pytest.raises(ValueError, match="cycle"):
        solve_block_rates(
            {"a": 1},
            {"a": _recipe("a", 1, {"b": 1}), "b": _recipe("b", 1, {"a": 1})},
        )

    with pytest.raises(ValueError, match="cycle"):
        solve_block_rates(
            {"root": 1},
            {
                "root": _recipe("root", 1, {"x": 1}),
                "x": _recipe("x", 1, {"y": 1}),
                "y": _recipe("y", 1, {"z": 1}),
                "z": _recipe("z", 1, {"x": 1}),
            },
        )

    for bad_limit in (0, -5, True, False):
        with pytest.raises(ValueError):
            solve_block_rates({"a": 1}, {}, max_nodes=bad_limit)
