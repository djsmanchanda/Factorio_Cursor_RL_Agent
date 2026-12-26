# Path: training/laya_factory_status.py
# Purpose: Compile Laya's factory status board (goal demand, measured supply, machine health, build/scale/upgrade needs) without ranking actions.

"""Factory status board for Laya.

The deterministic runner decides "what next" with hand-written priority rules.
Laya instead needs the *facts* those rules consume: what each goal requires,
what is actually produced, which machines are starved, blocked, unpowered or
undersized, and which upgrades are possible.  This module derives those facts
from live saved-world observations and recipe arithmetic.

It never ranks needs or selects an operation.  Needs are ordered by goal-tree
depth and item name; diagnoses describe the measured condition, not a remedy.
Unknown quantities stay ``None`` rather than becoming zero.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

from planners.recipe_data import MACHINE_SPEEDS

from orchestrator import mall_growth

VERSION = "laya-factory-status-v2"
RAW_ITEMS = frozenset({"iron-ore", "copper-ore", "stone", "coal"})
SMELTED_ITEMS = frozenset({"iron-plate", "copper-plate", "stone-brick", "steel-plate"})
FURNACE_SPEEDS = {"stone-furnace": 1.0, "steel-furnace": 2.0, "electric-furnace": 2.0}
ASSEMBLER_TIERS = ("assembling-machine-1", "assembling-machine-2", "assembling-machine-3")
LOCAL_SUPPLY_ITEMS = frozenset({"copper-cable", "copper-plate", "iron-plate", "iron-gear-wheel"})
# Satisfied means measured supply covers this share of the required rate.
SATISFIED_SHARE = 0.95
# Output-blocked machines whose accessible stock covers this many seconds of demand
# are idle because nothing draws from them, not because supply is missing.
STOCKED_SECONDS = 600

# Factorio entity_status names grouped into the conditions Laya must separate.
STATUS_BUCKETS = {
    "working": {"working", "normal"},
    "power": {"no_power", "low_power"},
    "starved": {"item_ingredient_shortage", "fluid_ingredient_shortage", "no_ingredients", "no_input_fluid"},
    # A stock or chest gate holding a machine off is output held by design, like a full chest.
    "blocked": {"full_output", "waiting_for_space_in_destination", "disabled_by_control_behavior"},
}


class FactoryStatusError(ValueError):
    """The goal or recipe facts cannot produce a trustworthy status board."""


def _bucket(status: str) -> str:
    return next((name for name, members in STATUS_BUCKETS.items() if status in members), "other")


def _deterministic_product(product: Mapping) -> bool:
    """Require observed yield probability, including Factorio 2.1's shared roll."""
    if (product.get("extra_count_fraction", 0) or product.get("ignored_by_productivity", 0)
            or "amount_min" in product or "amount_max" in product):
        return False
    if "independent_probability" in product:
        shared = product.get("shared_probability")
        return (product["independent_probability"] == 1 and isinstance(shared, Mapping)
                and shared.get("min") == 0 and shared.get("max") == 1)
    return product.get("probability") == 1  # Older explicit probability metadata.


def observed_recipes(facts: Mapping) -> dict[str, Mapping]:
    """Normalize the measured single-output subset without choosing oil routes.

    Legacy recipes are enabled solid operation recipes. The observation catalog
    is authoritative when present, including disabled and unsupported entries.
    Multi-output/alternative routes retain their raw facts but are not expanded.
    """
    catalog = facts.get("recipe_observations")
    if catalog is None:
        return dict(facts.get("recipes") or {})
    normalized = {}
    for name, spec in catalog.items():
        products = spec.get("products") or []
        product = products[0] if len(products) == 1 else None
        normalized[name] = {**spec, "enabled": spec.get("enabled"), "arithmetic_supported": False}
        if (product and product["name"] == name and product.get("amount", 0) > 0
                and _deterministic_product(product)
                and spec.get("energy_ticks", 0) > 0
                and all(part.get("amount", 0) > 0 for part in spec.get("ingredients") or [])):
            normalized[name] = {**spec, "enabled": spec.get("enabled"), "product_amount": product["amount"],
                                "product_type": product.get("type", "item"), "arithmetic_supported": True}
    return normalized


def recipe_availability(recipe: Mapping | None) -> str:
    if recipe is None:
        return "unknown"
    enabled = recipe.get("enabled", True)  # Legacy operation recipes were enabled-only.
    return "enabled" if enabled is True else "disabled" if enabled is False else "unknown"


def goal_demand(targets: Mapping[str, float], recipes: Mapping[str, Mapping]) -> dict[str, dict]:
    """Expand supported single-output recipes; typed fluids remain prerequisite leaves.

    Returns ``{item: {"required_per_s", "depth", "consumers"}}``.  Items with no
    observed recipe are unknown leaves. Fluid routing and coproduct allocation are not inferred.
    """
    demand: dict[str, float] = defaultdict(float)
    depth: dict[str, int] = {}
    consumers: dict[str, set[str]] = defaultdict(set)
    kinds: dict[str, str] = {}

    def visit(item: str, rate: float, level: int, path: tuple[str, ...], kind: str = "item") -> None:
        kinds[item] = kind
        if item in path:
            raise FactoryStatusError(f"recipe cycle through {item}: {' -> '.join(path + (item,))}")
        demand[item] += rate
        depth[item] = min(depth.get(item, level), level)
        recipe = recipes.get(item)
        if (kind == "fluid" or recipe is None or item in RAW_ITEMS
                or recipe.get("arithmetic_supported") is False):
            return
        crafts = rate / (float(recipe["product_amount"]) * (1 + float(recipe.get('productivity_bonus',0))))
        for part in recipe["ingredients"]:
            consumers[part["name"]].add(item)
            visit(part["name"], crafts * float(part["amount"]), level + 1, path + (item,), part.get("type", "item"))

    for item, rate in sorted(targets.items()):
        if not rate or rate <= 0:
            raise FactoryStatusError(f"goal rate for {item} must be positive")
        visit(item, float(rate), 0, (), (recipes.get(item) or {}).get("product_type", "item"))
    return {item: {"required_per_s": demand[item], "depth": depth[item], "consumers": sorted(consumers[item]), "material_type": kinds[item]}
            for item in demand}


def machine_rate(machine: str, item: str, recipe: Mapping | None) -> float | None:
    """Theoretical items/s of one machine on ``item``; ``None`` when unknown."""
    if recipe is None or recipe.get("arithmetic_supported") is False:
        return None
    if "machine_speeds" in recipe:
        speed = recipe["machine_speeds"].get(machine)
        return (None if not speed else float(speed) * float(recipe["product_amount"])
                * (1 + float(recipe.get("productivity_bonus", 0))) * 60 / float(recipe["energy_ticks"]))
    speed = FURNACE_SPEEDS.get(machine) if item in SMELTED_ITEMS else None
    speed = speed if speed is not None else MACHINE_SPEEDS.get(machine)
    if not speed:
        return None
    return speed * float(recipe["product_amount"]) * (1 + float(recipe.get('productivity_bonus',0))) * 60.0 / float(recipe["energy_ticks"])


def accessible_stock(facts: Mapping) -> dict[str, int]:
    """Provider/storage stock not already reserved by pending ghosts."""
    stock: dict[str, int] = defaultdict(int)
    for network in (facts.get("networks") or {}).values():
        reserved = network.get("reserved") or {}
        for item, count in (network.get("items") or {}).items():
            stock[item] += max(0, int(count) - int(reserved.get(item, 0)))
    return dict(stock)


def construction_shortfall(facts: Mapping) -> dict[str, int]:
    """Items pending ghosts reserve beyond the stock their network holds."""
    shortfall: dict[str, int] = defaultdict(int)
    for network in (facts.get("networks") or {}).values():
        items = network.get("items") or {}
        for item, count in (network.get("reserved") or {}).items():
            missing = int(count) - int(items.get(item, 0))
            if missing > 0:
                shortfall[item] += missing
    return dict(shortfall)


def _measured(measurement: Mapping | None, kind: str, item: str) -> float | None:
    if measurement is None:
        return None
    entry = (measurement.get(kind) or {}).get(item)
    return None if entry is None else float(entry["per_second"])


def grid_pressure(local: dict, previous: Mapping) -> dict:
    """Track sampled shortfalls, not instantaneous demand spikes or nameplate watts.

    Keep constant space per current network. A missing survey, healthy sample,
    replaced grid, backwards clock or long observation gap breaks continuity.
    """
    tick = local.get("tick")
    if type(tick) is not int:
        return {}
    streaks = {}
    for grid_id, grid in (local.get("grids") or {}).items():
        demand, satisfaction = grid.get("requested_load_w"), grid.get("satisfaction")
        if not (grid.get("has_generation") is True and type(demand) in (int, float)
                and math.isfinite(demand) and demand > 0 and type(satisfaction) in (int, float)
                and 0 <= satisfaction < SATISFIED_SHARE):
            continue
        last = previous.get(grid_id)
        if not last or not 0 <= tick - last["tick"] <= 1800:
            last = {"start": tick, "tick": tick, "samples": 1}
        count = last["samples"] + int(tick > last["tick"])
        duration = tick - last["start"]
        streaks[grid_id] = {"start": last["start"], "tick": tick, "samples": count,
                            "span_ticks": duration, "sustained": duration >= 3600 and count >= 4}
    return streaks


def steady_deficit(local: dict, previous: Mapping, percent: int | None = None) -> dict:
    """Track load that outruns what a grid's generators can sustain, before any brownout.

    Stored energy keeps satisfaction at 1 until it is spent, so ``grid_pressure`` warns too late to
    build a boiler. Over 100 recorded runs this rule came first in 33 of 34 brownouts, 78,000
    ticks ahead at the median, on under 1% of decisions. One charging spike cannot satisfy it.
    ``percent`` warns at that share of the steady supply instead of all of it.
    """
    share = 1 if percent is None else percent / 100
    tick = local.get("tick")
    if type(tick) is not int:
        return {}
    streaks = {}
    for grid_id, grid in (local.get("grids") or {}).items():
        demand, steady = grid.get("requested_load_w"), grid.get("steady_generation_w")
        if not (grid.get("has_generation") is True
                and all(type(v) in (int, float) and math.isfinite(v) for v in (demand, steady))
                and demand > steady * share > 0):
            continue
        last = previous.get(grid_id)
        if not last or not 0 <= tick - last["tick"] <= 1800:
            last = {"start": tick, "tick": tick, "samples": 1}
        count = last["samples"] + int(tick > last["tick"])
        duration = tick - last["start"]
        streaks[grid_id] = {"start": last["start"], "tick": tick, "samples": count,
                            "span_ticks": duration, "sustained": duration >= 1800 and count >= 3}
    return streaks


def local_production(current: Mapping | None, previous: Mapping | None) -> dict:
    """Keep each native machine, arm, outlet and grid distinct across the sample window."""
    if not current:
        return {}
    previous = previous or {}
    tick, before = current["tick"], previous.get("tick")
    window = tick - before if before is not None and tick > before else None
    machines = defaultdict(list)
    for unit, machine in (current.get("machines") or {}).items():
        old = (previous.get("machines") or {}).get(unit, {})
        craft_delta = delivery_delta = None
        arms = machine.get("inserters") or {}
        outputs = {key: arm for key, arm in arms.items() if arm["role"] == "output"}
        if window and machine["item"] == old.get("item") and machine["position"] == old.get("position"):
            count, baseline = machine.get("crafts"), old.get("crafts")
            if (machine.get("current_recipe") and old.get("current_recipe")
                    and type(count) is int and type(baseline) is int and count >= baseline):
                craft_delta = count - baseline
            if len(outputs) == 1 and craft_delta is not None:
                key, arm = next(iter(outputs.items()))
                old_outputs = {k: a for k, a in (old.get("inserters") or {}).items() if a["role"] == "output"}
                old_arm = old_outputs.get(key, {})
                outlet, old_outlet = (reading.get("outlet") or {} for reading in (arm, old_arm))
                stock, old_stock = machine.get("output_stock"), old.get("output_stock")
                held, old_held = arm.get("held_product"), old_arm.get("held_product")
                batch = machine.get("fixed_yield")
                # Balance finished items against local WIP. A replaced arm/outlet,
                # variable yield, or a counter reset leaves the transfer unknown.
                if (old_outputs.keys() == outputs.keys() and outlet.get("target_confirmed")
                        and old_outlet.get("target_confirmed") and outlet.get("unit") is not None
                        and outlet["unit"] == old_outlet.get("unit") and batch and batch == old.get("fixed_yield")
                        and all(type(value) is int for value in (stock, old_stock, held, old_held))):
                    transferred = craft_delta * batch + old_stock + old_held - stock - held
                    if transferred >= 0:
                        delivery_delta = transferred
        row = {**machine, "grid": machine.get("grid"), "craft_delta": craft_delta,
               "delivery_delta": delivery_delta,
               "delivery_basis": "machine_output_and_inserter_balance" if delivery_delta is not None else None}
        machines[machine["item"]].append(row)
    return {"tick": tick, "window_ticks": window, "grids": current.get("grids") or {},
            "machines": dict(machines)}


def physical_supply(board: Mapping, local: Mapping, refinery_outputs: Mapping | None, *,
                    include_machines: bool = True) -> dict:
    """Preserve physical supply outside the depth-limited aggregate status rows."""
    rates = {need["item"]: {key: need.get(key) for key in (
        "required_per_s", "measured_per_s", "goal_required_per_s", "capacity_per_s",
        "delivery_per_s", "delivery_condition", "status_counts",
    )} for need in board["needs"] if need["item"] in RAW_ITEMS | LOCAL_SUPPLY_ITEMS}
    ore = {}
    for refinery in (refinery_outputs or {}).values():
        if witness := (refinery.get("capacity") or {}).get("ore_outlets"):
            ore[witness["ore"]] = witness
    result = {"rates": rates, "ore_outlets": ore, "tick": local.get("tick"),
              "window_ticks": local.get("window_ticks"), "grids": local.get("grids") or {}}
    installations = {item: row["installation"] for item, row in (refinery_outputs or {}).items()
                     if "installation" in row}
    if installations:
        result["foundation_installations"] = installations
    if include_machines:
        result["machines"] = {item: rows for item, rows in (local.get("machines") or {}).items()
                              if item in LOCAL_SUPPLY_ITEMS}
    return result


def apply_measured_delivery(board: dict, local: Mapping) -> None:
    """Use observed outlet transfers only when the sample covers the full item census."""
    window = local.get("window_ticks")
    conditions = {}
    delivery_inputs = defaultdict(set)
    for need in board["needs"]:
        rows = (local.get("machines") or {}).get(need["item"]) or ()
        counts = [row.get("delivery_delta") for row in rows]
        delivered = (sum(counts) * 60 / window if window and counts
                     and len(counts) == sum(need["machines"].values())
                     and all(count is not None for count in counts) else None)
        need["delivery_per_s"] = delivered
        need["delivery_condition"] = ("unmeasured" if delivered is None else
                                      "short" if delivered < need["required_per_s"] * SATISFIED_SHARE
                                      else "satisfied")
        if need["delivery_condition"] == "short" and need["condition"] in {"satisfied", "short", "unmeasured"}:
            need["condition"] = "delivery_short"
        if need["condition"] == "delivery_short":
            for consumer in need["consumers"]:
                delivery_inputs[consumer].add(need["item"])
        conditions[need["item"]] = need["condition"]
    for need in board["needs"]:
        if (need.get("satisfied_by") == "consumers_satisfied"
                and any(conditions[item] != "satisfied" for item in need["consumers"])):
            del need["satisfied_by"]
            need["condition"] = "unmeasured" if need["measured_per_s"] is None else "short"
        need["short_inputs"] = sorted(set(need["short_inputs"]) | delivery_inputs[need["item"]])


def _upgrade_fact(machines: Sequence[Mapping], item: str, recipe: Mapping | None,
                  recipes: Mapping, stock: Mapping[str, int]) -> dict | None:
    """Next assembler tier for this item's lowest-tier machines, as facts only."""
    tiers = [m["name"] for m in machines if m["name"] in ASSEMBLER_TIERS]
    if not tiers:
        return None
    lowest = min(tiers, key=ASSEMBLER_TIERS.index)
    index = ASSEMBLER_TIERS.index(lowest)
    if index + 1 >= len(ASSEMBLER_TIERS):
        return None
    target = ASSEMBLER_TIERS[index + 1]
    before, after = machine_rate(lowest, item, recipe), machine_rate(target, item, recipe)
    availability = recipe_availability(recipes.get(target))
    return {"from": lowest, "to": target, "eligible_machines": tiers.count(lowest),
            "gain_per_machine_per_s": None if before is None or after is None else after - before,
            "target_in_stock": int(stock.get(target, 0)), "target_recipe_enabled": None if availability == "unknown" else availability == "enabled"}


def _diagnose(item: str, recipe: Mapping | None, buckets: Mapping[str, int], machine_count: int,
              required: float, capacity: float | None, measured: float | None, stock: int = 0) -> str:
    """Describe the measured condition of one need; never prescribe a remedy."""
    if measured is not None and measured >= required * SATISFIED_SHARE:
        return "satisfied"
    if buckets.get("blocked", 0) * 2 > machine_count and stock >= required * STOCKED_SECONDS:
        return "satisfied"  # A full mall measures 0/s while its stock meets demand.
    if item in RAW_ITEMS:
        return "short" if measured is not None else "unmeasured"
    if recipe_availability(recipe) == "disabled":
        return "recipe_disabled"
    if recipe_availability(recipe) == "unknown":
        return "recipe_unknown"
    if recipe.get("arithmetic_supported") is False:
        return "recipe_unsupported"
    if machine_count == 0:
        return "unbuilt"
    for bucket, condition in (("power", "power_limited"), ("starved", "input_starved"), ("blocked", "output_blocked")):
        if buckets.get(bucket, 0) * 2 > machine_count:
            return condition
    if capacity is not None and capacity < required * SATISFIED_SHARE:
        return "under_capacity"
    return "short" if measured is not None else "unmeasured"


def compile_status(facts: Mapping, targets: Mapping[str, float], measurement: Mapping | None = None,
                   built: Mapping[str, int] | None = None, stock: Mapping[str, float] | None = None,
                   *, local: Mapping | None = None) -> dict:
    """Build the full status board for ``targets`` (items/s) from saved-world facts.

    ``built`` counts machines the runner itself built per product (from its
    receipts); machines that never ran report no recipe, so this separates
    "built but idle" from "unbuilt".
    """
    built = built or {}
    # Construction items reported short join the demand tree at a small rate, so their
    # inputs (e.g. steel for poles) become visible needs; goals stay the phase targets.
    stock_targets = {item: rate for item, rate in (stock or {}).items() if item not in targets}
    recipes = observed_recipes(facts)
    demand = goal_demand({**targets, **stock_targets}, recipes)
    goal_only = goal_demand(targets, recipes)  # Phase goals are judged on these rates alone.
    stock = accessible_stock(facts)
    by_recipe: dict[str, list[Mapping]] = defaultdict(list)
    for machine in facts.get("machines") or []:
        if machine.get("recipe"):
            by_recipe[machine["recipe"]].append(machine)

    needs = []
    for item, info in demand.items():
        recipe = None if item in RAW_ITEMS else recipes.get(item)
        kind = info["material_type"]
        machines = [] if kind == "fluid" else by_recipe.get(item, [])
        statuses: dict[str, int] = defaultdict(int)
        buckets: dict[str, int] = defaultdict(int)
        tiers: dict[str, int] = defaultdict(int)
        rates = []
        for machine in machines:
            statuses[machine["status"]] += 1
            buckets[_bucket(machine["status"])] += 1
            tiers[machine["name"]] += 1
            rates.append(machine_rate(machine["name"], item, recipe))
        capacity = None if not machines or None in rates else sum(rates)
        required = info["required_per_s"]
        measured = None if kind == "fluid" else _measured(measurement, "production", item)
        machines_needed = {}
        candidates = (list(recipe["machine_speeds"]) if recipe and "machine_speeds" in recipe
                      else list(FURNACE_SPEEDS) if item in SMELTED_ITEMS else list(ASSEMBLER_TIERS))
        if kind == "fluid":
            candidates = []
        for tier in candidates if recipe is not None else ():
            per_machine = machine_rate(tier, item, recipe)
            if per_machine:
                machines_needed[tier] = math.ceil(required / per_machine - 1e-9)
        condition = _diagnose(item, recipe, buckets, len(machines), required, capacity, measured,
                              int(stock.get(item, 0)))
        if kind == "fluid":
            condition = "fluid_supply_unknown"
        if condition == "unbuilt" and built.get(item, 0) > 0:
            condition = "built_idle"  # Built by the runner but never ran (usually starved of input).
        needs.append({
            "need_id": f"{kind}:{item}", "item": item, "material_type": kind,
            "recipe_availability": recipe_availability(recipe),
            "recipe_observation_state": "unobserved" if recipe is None else "observed",
            "recipe_arithmetic_supported": None if recipe is None else recipe.get("arithmetic_supported", True),
            "category": None if recipe is None else recipe.get("category"),
            "fluid_supply": None if kind != "fluid" else {"routing": None, "connected_stock": None},
            "built": int(built.get(item, 0)), "depth": info["depth"], "consumers": info["consumers"],
            "required_per_s": required, "measured_per_s": measured,
            "delivery_per_s": None, "delivery_condition": "unmeasured",
            "goal_required_per_s": goal_only[item]["required_per_s"] if item in goal_only else 0.0,
            "consumed_per_s": None if kind == "fluid" else _measured(measurement, "consumption", item),
            "gap_per_s": None if measured is None else max(0.0, required - measured),
            "capacity_per_s": capacity,
            "capacity_basis": (None if kind == "fluid" or recipe is None or recipe.get("arithmetic_supported") is False
                               else "prototype_speed" if "machine_speeds" in recipe else "legacy_speed"),
            "effective_capacity_per_s": None, "machines": dict(tiers), "status_counts": dict(statuses),
            "machines_needed": machines_needed, "stock": None if kind == "fluid" else int(stock.get(item, 0)),
            "upgrade": None if recipe is None or kind == "fluid" else _upgrade_fact(machines, item, recipe, recipes, stock),
            "condition": condition,
        })
    conditions = {n["item"]: n["condition"] for n in needs}
    # A raw ore whose every consumer is satisfied (often from full stock, which measures 0/s) is not
    # short: C11 offered "extend copper-plate" for 75 game minutes with ~4800 copper plates in stock.
    for need in needs:
        if (need["item"] in RAW_ITEMS and need["item"] not in targets and need["item"] not in stock_targets
                and need["condition"] in {"short", "unmeasured"} and need["consumers"]
                and all(conditions.get(c) == "satisfied" for c in need["consumers"])):
            need["condition"] = conditions[need["item"]] = "satisfied"
            need["satisfied_by"] = "consumers_satisfied"
    for need in needs:
        recipe = recipes.get(need["item"]) if need["item"] not in RAW_ITEMS else None
        need["short_inputs"] = sorted(part["name"] for part in (recipe or {}).get("ingredients", ())
                                      if conditions.get(part["name"]) not in (None, "satisfied"))
    needs.sort(key=lambda n: (n["depth"], n["item"]))
    # Capacity/plate-surplus facts for choosing mall growth, in the same shape
    # the deterministic admission uses. Measured rates only: a missing counter
    # stays None, never a stock-delta substitute.
    plate_production = {
        item: _measured(measurement, "production", item)
        for item in mall_growth.PLATE_ITEMS
    }
    plate_consumption = {
        item: _measured(measurement, "consumption", item)
        for item in mall_growth.PLATE_ITEMS
    }
    growth_facts = {
        "version": mall_growth.VERSION,
        "measurement_scope": "surface/force counters, including all consumers",
        "plate_surplus_per_s": mall_growth.plate_surplus(
            plate_production, plate_consumption,
        ),
        "seed_ready": mall_growth.seed_ready(stock),
        "free_slots": None,  # live slot capacity is owned by the running controller
    }
    board = {
        "version": VERSION, "targets": dict(sorted(targets.items())), "stock_targets": dict(sorted(stock_targets.items())),
        "measured": measurement is not None,
        "window_ticks": None if measurement is None else measurement.get("window_ticks"),
        "needs": needs,
        "mall_growth": growth_facts,
        "construction": {"pending_ghosts": int(facts.get("pending_ghosts", 0)),
                         "shortfall": construction_shortfall(facts)},
    }
    if local:
        apply_measured_delivery(board, local)
    return board


def goal_met(need: Mapping) -> bool:
    """A goal item meets its phase rate (stock demand on the same item is not part of the goal)."""
    measured = need["measured_per_s"]
    goal = need.get("goal_required_per_s", need["required_per_s"])
    return measured is not None and measured >= goal * SATISFIED_SHARE


def bottleneck_chain(board: Mapping) -> list[str]:
    """One causal chain per unmet goal item, following short inputs to the deepest cause.

    Each chain reads ``goal:condition <- input:condition <- ...``.  This is
    causal attribution over measured facts, not a choice of remedy.
    """
    needs = {n["item"]: n for n in board["needs"]}
    chains: list[str] = []
    for item in [*sorted(board["targets"]), *sorted(board.get("stock_targets") or {})]:
        current = needs[item]
        links, seen = [], set()
        while current["condition"] != "satisfied" and current["item"] not in seen:
            seen.add(current["item"])
            link = f"{current['item']}:{current['condition']}"
            if current.get("delivery_condition") == "short":
                link += f" ({current['delivery_per_s']:.3f}/{current['required_per_s']:.3f}/s delivered)"
            links.append(link)
            if not current["short_inputs"]:
                break
            current = needs[current["short_inputs"][0]]
        if links:
            chains.append(" <- ".join(links))
    return chains


def compact_status(board: Mapping, limit: int = 12, *, physical: Mapping | None = None) -> dict:
    """Bounded model projection: goal items first, then the deepest unmet needs.

    Rows past ``limit`` are dropped by depth order, so goal items always remain.
    """
    rows = []
    for need in board["needs"][:limit]:
        row = {"item": need["item"], "condition": need["condition"],
               "required": round(need["required_per_s"], 3),
               "measured": None if need["measured_per_s"] is None else round(need["measured_per_s"], 3),
               "material_type": need.get("material_type", "item"),
               "recipe_availability": need.get("recipe_availability", "unknown"),
               "recipe_observation_state": need.get("recipe_observation_state", "unobserved"),
               "capacity_basis": need.get("capacity_basis"),
               "effective_capacity_per_s": need.get("effective_capacity_per_s"),
               "category": need.get("category"),
               "recipe_arithmetic_supported": need.get("recipe_arithmetic_supported"),
               "fluid_supply": need.get("fluid_supply"),
               "capacity": None if need["capacity_per_s"] is None else round(need["capacity_per_s"], 3),
               "delivered": None if need.get("delivery_per_s") is None else round(need["delivery_per_s"], 3),
               "delivery_condition": need.get("delivery_condition", "unmeasured"),
               "status_counts": need.get("status_counts", {}),
               "machines": sum(need["machines"].values()), "stock": need["stock"]}
        if "goal_required_per_s" in need and abs(need["goal_required_per_s"] - need["required_per_s"]) > 1e-9:
            row["goal"] = round(need["goal_required_per_s"], 3)  # Phase goal; 'required' also counts stock demand.
        if need["short_inputs"]:
            row["short_inputs"] = need["short_inputs"]
        if need["upgrade"]:
            row["upgrade"] = f"{need['upgrade']['from']}->{need['upgrade']['to']}x{need['upgrade']['eligible_machines']}"
        rows.append(row)
    return {"version": VERSION, "needs": rows, "omitted": max(0, len(board["needs"]) - limit),
            **({"physical_supply": physical} if physical is not None else {}),
            "stock_targets": sorted(board.get("stock_targets") or {}),
            "mall_growth": {
                "plate_surplus_per_s": {
                    item: (None if value is None else round(value, 3))
                    for item, value in (board.get("mall_growth") or {}).get(
                        "plate_surplus_per_s", {},
                    ).items()
                },
                "seed_ready": (board.get("mall_growth") or {}).get("seed_ready"),
            },
            "bottleneck": bottleneck_chain(board), "construction_shortfall": board["construction"]["shortfall"]}


def apply_to_state(state: dict, board: Mapping) -> dict:
    """Fill a Laya decision state's goal/stock/production digest from the board.

    Mutates and returns ``state``; the caller still runs ``validate_state``.
    """
    needs = {n["item"]: n for n in board["needs"]}
    goals = [needs[item] for item in board["targets"]]
    measured = [g["measured_per_s"] for g in goals]
    current = None if None in measured else sum(measured)
    target = sum(g.get("goal_required_per_s", g["required_per_s"]) for g in goals)
    for goal in state["goal_stack"]:
        goal["gap"] = None if current is None else max(0.0, target - current)
        if current is not None and all(goal_met(g) for g in goals):
            goal["status"] = "satisfied"
    gap = state["acceptance_gap"]
    gap.update(current=current, target=target, remaining=None if current is None else max(0.0, target - current))
    # Stock shortages are item counts; rate gaps stay in the factory_status rows.
    shortages = sorted(((float(c), i) for i, c in board["construction"]["shortfall"].items()), reverse=True)
    state["state_digest"]["stock"]["top_shortages"] = [{"item": i, "amount": a} for a, i in shortages[:8]]
    production = state["state_digest"]["production"]
    production.update(rate_now=current, rate_target=target)
    chain = bottleneck_chain(board)
    # The state's hint is a bounded string (512); the full chains stay in factory_status.
    hint = " | ".join(chain)
    production["bottleneck_hint"] = (hint if len(hint) <= 512 else hint[:509] + "...") if chain else None
    state.setdefault("observation_digest", {})["factory_status"] = compact_status(board)
    return state
