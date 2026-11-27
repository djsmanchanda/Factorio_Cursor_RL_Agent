# Path: tests/test_mall_density.py
# Purpose: Prove the denser paired-mall grid remains collision-free.

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
from orchestrator import mall_builder  # noqa: E402
from orchestrator.mall_builder import _CELL_PITCH  # noqa: E402
from planners.mall_layout import generate_paired_mall_layout  # noqa: E402
from planners.plan_validation import validate_no_collisions  # noqa: E402
from planners.recipe_data import LINE_RECIPES  # noqa: E402


def _cell_plan(index: int, origin, side: str) -> tuple[str, dict]:
    recipes = ("copper-cable", "iron-gear-wheel", "electronic-circuit")
    recipe = recipes[index % len(recipes)]
    spec = LINE_RECIPES[recipe]
    return f"cell-{index}", generate_paired_mall_layout(
        recipe, spec["machine"], spec["ingredients"], spec["amounts"], origin,
        side, stock_target=6, product_amount=spec.get("product_amount", 1),
        craft_time=spec["craft_time"], set_recipe=spec.get("set_recipe", True),
    )


@pytest.mark.policy_constant
def test_dense_mall_geometry_constants_are_pinned() -> None:
    assert _CELL_PITCH == (11, 6)
    assert len(mall_builder._cell_origins((0.0, 0.0))) == 30
    assert mall_builder.DEMAND_MALL_SLOT_TARGET == 12


@pytest.mark.parametrize("parity", [0, 1])
def test_every_district_origin_is_collision_free(parity: int) -> None:
    """The allocator's real origins, including the staggered seed pair, never
    overlap a neighbouring cell's machines or substations."""
    origins = mall_builder._cell_origins((3.0, -1.0))

    assert len(set(origins)) == len(origins)
    validate_no_collisions([
        _cell_plan(index, origin, ("left", "right")[(index + parity) % 2])
        for index, origin in enumerate(origins)
    ])


def test_dense_mall_pitch_keeps_adjacent_cells_clear() -> None:
    """The tighter 3x3 district must not overlap machines or substations.

    Each cell is tested with a different side assignment so this covers the
    allocator's normal left/right alternation, not just one symmetric layout.
    """
    sides = ("left", "right", "right", "left", "left", "right", "right", "left", "right")
    plans = []
    for index, side in enumerate(sides):
        row, column = divmod(index, 3)
        origin = (column * _CELL_PITCH[0], row * _CELL_PITCH[1])
        plans.append(_cell_plan(index, origin, side))

    validate_no_collisions(plans)


def test_permanent_anchors_use_separate_seed_cells(monkeypatch) -> None:
    reference = (3.0, -1.0)
    circuit_cell, belt_cell, *_rest = mall_builder._cell_origins(reference)
    states = {
        origin: ("-", "-", "-")
        for origin in mall_builder._cell_origins(reference)
    }
    states[circuit_cell] = ("iron-gear-wheel", "-", "requester-chest")
    states[belt_cell] = ("-", "-", "-")
    monkeypatch.setattr(mall_builder, "_district_state", lambda *_args: states)
    monkeypatch.setattr(mall_builder, "_side_clear", lambda *_args: True)
    monkeypatch.setattr(
        mall_builder.live_base, "area_clear", lambda *_args, **_kwargs: True,
    )
    monkeypatch.setattr(
        mall_builder.resource_patches,
        "box_has_reserved_patch",
        lambda *_args, **_kwargs: False,
    )

    assert mall_builder._choose_slot(
        object(), "nauvis", "copper-cable", reference,
    ) == (belt_cell, "left")

    states[circuit_cell] = ("iron-gear-wheel", "-", "requester-chest")
    assert mall_builder._choose_slot(
        object(), "nauvis", "transport-belt", reference,
    ) != (circuit_cell, "right")


def test_post_plastic_demand_bank_reserves_twelve_separate_slots(
    monkeypatch,
) -> None:
    reference = (3.0, -1.0)
    origins = mall_builder._cell_origins(reference)
    demand_origins = origins[-mall_builder._DEMAND_CELL_COUNT:]
    states = {origin: ("-", "-", "-") for origin in origins}
    monkeypatch.setattr(mall_builder, "_district_state", lambda *_args: states)
    monkeypatch.setattr(
        mall_builder.live_base, "area_clear", lambda *_a, **_k: True,
    )
    monkeypatch.setattr(
        mall_builder.resource_patches,
        "box_has_reserved_patch",
        lambda *_a, **_k: False,
    )

    permanent = mall_builder._choose_slot(
        object(), "nauvis", "iron-gear-wheel", reference,
    )
    demand = mall_builder._choose_slot(
        object(), "nauvis", "iron-gear-wheel", reference,
        demand_slot=True,
    )

    assert permanent == (origins[0], "left")
    assert demand == (demand_origins[0], "left")
    # Two halves per cell: the reserved bank holds the whole demand target,
    # and no reserved cell is also offered to permanent recipes.
    assert 2 * len(demand_origins) >= mall_builder.DEMAND_MALL_SLOT_TARGET
    assert not set(demand_origins) & set(origins[:-len(demand_origins)])


def test_choose_slot_falls_back_across_banks_only_when_allow_bank_fallback_enabled(monkeypatch):
    # Live s95034: regular bank (origins[:-6]) filled up while demand bank (origins[-6:])
    # still had free slots, blocking new science recipes (chemical-science-pack) 37x.
    reference = (0, 0)
    origins = mall_builder._cell_origins(reference)
    regular_origins = origins[:-mall_builder._DEMAND_CELL_COUNT]
    demand_origins = origins[-mall_builder._DEMAND_CELL_COUNT:]
    states = {origin: ("inserter", "inserter", "requester-chest") for origin in regular_origins}
    for origin in demand_origins:
        states[origin] = ("-", "-", "-")
    monkeypatch.setattr(mall_builder, "_district_state", lambda *_args: states)
    monkeypatch.setattr(mall_builder.live_base, "area_clear", lambda *_a, **_k: True)
    monkeypatch.setattr(mall_builder.resource_patches, "box_has_reserved_patch", lambda *_a, **_k: False)

    # Pre-AC default preserves the demand bank partition strictly.
    assert mall_builder._choose_slot(object(), "nauvis", "chemical-science-pack", reference) is None
    # Post-AC overflow falls back cleanly into open demand-bank cells.
    assert mall_builder._choose_slot(
        object(), "nauvis", "chemical-science-pack", reference, allow_bank_fallback=True,
    ) == (demand_origins[0], "left")


def test_pair_preview_checks_the_substation_beyond_the_open_machine_half(monkeypatch):
    reference = (0, 0)
    origins = mall_builder._cell_origins(reference)
    blocked = origins[2]
    fallback = origins[4]
    states = {origin: ("inserter", "inserter", "requester-chest") for origin in origins}
    states[blocked] = ("iron-gear-wheel", "-", "requester-chest")
    states[fallback] = ("-", "-", "-")
    monkeypatch.setattr(mall_builder, "_district_state", lambda *_a: states)
    monkeypatch.setattr(mall_builder, "_side_clear", lambda *_a: True)
    monkeypatch.setattr(mall_builder.live_base, "area_clear", lambda *_a: True)
    monkeypatch.setattr(mall_builder.resource_patches, "box_has_reserved_patch", lambda *_a: False)
    station = mall_builder.cell_substation(reference, blocked)
    occupied_tile = (int(station[0]) - 1, int(station[1]) - 1)

    def survey(_client, _surface, _min_point, _max_point, *, ignore_exact, **_options):
        if ("substation", station) in ignore_exact:
            return {occupied_tile}
        return set()

    monkeypatch.setattr(mall_builder.live_base, "occupied_tiles", survey)
    client = SimpleNamespace(command=lambda _lua: "")
    assert mall_builder.preview_mall_allocation(
        client, "nauvis", "inserter", reference, required_allocation=(blocked, "right"),
    ) is None
    assert mall_builder.preview_mall_allocation(
        client, "nauvis", "inserter", reference,
    ) == (fallback, "left")


def test_shared_output_right_half_gets_one_permanent_provider(monkeypatch) -> None:
    reference = (3.0, -1.0)
    origin, *_rest = mall_builder._cell_origins(reference)
    states = {
        cell: ("-", "-", "-")
        for cell in mall_builder._cell_origins(reference)
    }
    states[origin] = ("copper-cable", "advanced-circuit", "requester-chest")
    upper = (origin[0] + 4.5, origin[1] + 0.5)
    lower = (origin[0] + 4.5, origin[1] + 2.5)
    old_output = (origin[0] + 5.5, origin[1] + 0.5)
    entities = {
        upper: {"name": "passive-provider-chest"},
        old_output: {"name": "fast-inserter"},
    }
    monkeypatch.setattr(mall_builder, "_district_state", lambda *_a: states)
    monkeypatch.setattr(
        mall_builder.live_base, "entity_at",
        lambda _c, _s, position: entities.get(position),
    )

    assert mall_builder.mall_slot_uses_shared_provider(
        object(), "nauvis", (origin[0] + 1.5, origin[1] + 1.5), reference,
    )

    candidate = mall_builder.next_shared_provider_retrofit_plan(
        object(), "nauvis", "player", reference,
    )

    assert candidate is not None
    recipe, chosen_origin, plan = candidate
    actions = plan["phases"][0]["actions"]
    assert (recipe, chosen_origin) == ("advanced-circuit", origin)
    assert actions[0] == {
        "action_type": "remove_entity", "entity": "fast-inserter",
        "position": {"x": old_output[0], "y": old_output[1]},
    }
    assert any(
        action.get("entity") == "passive-provider-chest"
        and action["position"] == {"x": lower[0], "y": lower[1]}
        for action in actions
    )
