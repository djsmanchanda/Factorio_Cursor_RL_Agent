# Path: training/laya_chain_facts.py | Purpose: Conservative consumer continuity and joint construction-bill facts.

"""Observations only; these facts neither certify a milestone nor reserve stock."""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter, defaultdict
from collections.abc import Mapping

from orchestrator.intermediate_scaling import (
    PROMOTED_LINE_MIN_MACHINES,
    output_per_machine,
    promoted_line_machine_count,
    supports_shared_intermediate,
)
from planners.recipe_data import BELT_TIERS, LINE_RECIPES, machine_ingredient_rates
from training.laya_factory_status import machine_rate, observed_recipes


class ConsumerObservation:
    """Compare consecutive surveys of identified machines on an unchanged catalog."""

    def __init__(self, ingredient: str):
        self.ingredient = ingredient
        self.previous = None

    def observe(self, facts: Mapping) -> dict:
        catalog = facts.get("recipe_observations")
        machines = facts.get("machines")
        tick = facts.get("tick")
        if (facts.get("surface") != "nauvis" or facts.get("force") != "player"
                or not isinstance(facts.get("mods"), Mapping) or not isinstance(catalog, Mapping)
                or not isinstance(machines, list) or type(tick) is not int or tick < 0):
            self.previous = None
            return {"status": "unknown", "reason": "incomplete_scope_or_catalog"}
        try:
            signature = hashlib.sha256(json.dumps([facts["mods"], catalog], sort_keys=True,
                                                   separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        except (TypeError, ValueError):
            self.previous = None
            return {"status": "unknown", "reason": "invalid_catalog"}
        consumers = set()
        for name, recipe in catalog.items():
            if not isinstance(recipe, Mapping):
                self.previous = None
                return {"status": "unknown", "reason": "invalid_catalog"}
            ingredients = recipe.get("ingredients")
            # Factorio serializes empty Lua arrays (zero-ingredient recipes such
            # as biter-egg or parameter-0..9) as empty JSON objects {}.
            if isinstance(ingredients, Mapping) and not ingredients:
                ingredients = []
            elif not isinstance(ingredients, list):
                self.previous = None
                return {"status": "unknown", "reason": "invalid_catalog"}
            if any(not isinstance(part, Mapping) or not isinstance(part.get("name"), str)
                   or type(part.get("amount")) not in (int, float) or not math.isfinite(part["amount"])
                   or part["amount"] <= 0 for part in ingredients):
                self.previous = None
                return {"status": "unknown", "reason": "invalid_catalog"}
            if any(isinstance(part, Mapping) and part.get("name") == self.ingredient
                   and part.get("type", "item") == "item" and isinstance(part.get("amount"), (int, float))
                   and not isinstance(part.get("amount"), bool) and part["amount"] > 0
                   for part in ingredients):
                consumers.add(name)
        current = {}
        invalid = False
        for machine in machines:
            if not isinstance(machine, Mapping):
                invalid = True
                continue
            recipe = machine.get("recipe")
            if recipe not in consumers:
                continue
            ident, count = machine.get("unit_number"), machine.get("products_finished")
            if type(ident) is not int or ident <= 0 or type(count) is not int or count < 0 or ident in current:
                invalid = True
                continue
            current[ident] = (recipe, count)
        previous = self.previous
        self.previous = None if invalid else (tick, signature, current)
        result = {"status": "unknown", "reason": "baseline_required", "consumer_recipes": sorted(consumers)}
        if invalid:
            return {**result, "reason": "consumer_identity_or_counter_missing"}
        if previous is None or previous[1] != signature:
            return result
        if tick <= previous[0]:
            self.previous = None
            return {**result, "reason": "non_increasing_tick"}
        progress = []
        reset = False
        for ident, (recipe, count) in current.items():
            old = previous[2].get(ident)
            if old and old[0] == recipe:
                if count < old[1]:
                    reset = True
                elif count > old[1]:
                    progress.append({"unit_number": ident, "recipe": recipe, "baseline": old[1],
                                     "observed": count, "from_tick": previous[0], "tick": tick})
        if reset:
            self.previous = None
            return {**result, "reason": "counter_reset"}
        if progress:
            return {**result, "status": "observed", "reason": "counter_progress", "progress": progress}
        return {**result, "reason": "no_continuous_progress"}


def consumer_choices(facts: Mapping, free_stock: Mapping | None, supported: Mapping) -> list[dict]:
    """Find catalog-backed solid consumers with one craft's inputs, not a funded construction plan."""
    catalog = facts.get("recipe_observations")
    if not isinstance(catalog, Mapping) or not isinstance(free_stock, Mapping):
        return []
    choices = []
    for name, recipe in sorted(catalog.items()):
        spec = supported.get(name)
        if not isinstance(recipe, Mapping) or recipe.get("enabled") is not True or not isinstance(spec, Mapping):
            continue
        ingredients, products = recipe.get("ingredients"), recipe.get("products")
        if (not isinstance(ingredients, list) or not ingredients or not isinstance(products, list)
                or len(products) != 1 or not isinstance(products[0], Mapping)
                or products[0].get("name") != name or products[0].get("type", "item") != "item"
                or not str(spec.get("machine", "")).startswith("assembling-machine-")
                or spec.get("fluid_ingredients")
                or not isinstance(recipe.get("machine_speeds"), Mapping)
                or not recipe["machine_speeds"].get(spec["machine"])):
            continue
        bill = {}
        for part in ingredients:
            if (not isinstance(part, Mapping) or part.get("type", "item") != "item"
                    or not isinstance(part.get("name"), str) or isinstance(part.get("amount"), bool)
                    or not isinstance(part.get("amount"), (int, float))
                    or not math.isfinite(part["amount"]) or part["amount"] <= 0):
                break
            bill[part["name"]] = bill.get(part["name"], 0) + math.ceil(part["amount"])
        else:
            expected = dict(zip(spec.get("ingredients", ()), spec.get("amounts", ())))
            if ("advanced-circuit" in bill and bill == expected
                    and all(type(free_stock.get(item)) is int and free_stock[item] >= count
                            for item, count in bill.items())):
                choices.append({"item": name, "input_bill": bill})
    return choices


def bill_facts(bills: Mapping | None, free_stock: Mapping | None, *, complete: bool) -> dict:
    """Compare complete, disjoint stage bills with one shared stock pool, without allocating it."""
    if not complete or not isinstance(bills, Mapping) or not bills or not isinstance(free_stock, Mapping):
        return {"status": "unknown", "jointly_funded": None, "stages": None}
    if any(not isinstance(bill, Mapping) for bill in bills.values()):
        return {"status": "unknown", "jointly_funded": None, "stages": None}
    if any(type(value) is not int or value < 0 for value in free_stock.values()):
        return {"status": "unknown", "jointly_funded": None, "stages": None}
    if any(not isinstance(item, str) or type(count) is not int or count < 0
           for bill in bills.values() for item, count in bill.items()):
        return {"status": "unknown", "jointly_funded": None, "stages": None}
    total = sum((Counter(bill) for bill in bills.values()), Counter())
    missing = {item: count - free_stock.get(item, 0) for item, count in total.items()
               if count > free_stock.get(item, 0)}
    return {"status": "known", "jointly_funded": not missing, "joint_shortfall": missing,
            "total": dict(total), "stages": {name: {"funded_individually": all(
                count <= free_stock.get(item, 0) for item, count in bill.items())} for name, bill in bills.items()}}


def committed_chain_facts(economics: Mapping) -> dict:
    """Expose complete recorded bills and ownership without treating WIP as free.

    These are current registered obligations, not a speculative geometry bill
    for a future line. Requester demand can keep changing; it is shown separately.
    """
    projects = economics.get("projects")
    stock = (economics.get("stock") or {}).get("network")
    unknown = {"version": "committed-chain-v1", "status": "unknown",
               "scope": "registered_material_projects", "future_chain_bill_complete": False,
               "jointly_funded": None, "owners": None}
    if not isinstance(projects, Mapping) or not isinstance(stock, Mapping):
        return unknown
    if any(type(value) is not int or value < 0 for value in stock.values()):
        return unknown
    required, reserved, owners = Counter(), Counter(), {}
    for owner, project in projects.items():
        if not isinstance(project, Mapping):
            return unknown
        bill, allocation = project.get("required"), project.get("reserved")
        if (not isinstance(bill, Mapping) or not isinstance(allocation, Mapping)
                or any(type(n) is not int or n < 0 for n in (*bill.values(), *allocation.values()))
                or any(n > bill.get(item, 0) for item, n in allocation.items())):
            return unknown
        # Construction already handed to bots can consume its bill between
        # surveys. Its original bill is not a new stock obligation.
        constructing = project.get("state") == "constructing"
        owners[owner] = {"target_item": project.get("target_item"),
                         "state": project.get("state"), "required": dict(bill),
                         "reserved": dict(allocation), "construction_in_flight": constructing,
                         "shortfall": None if constructing else {
                             item: n - allocation.get(item, 0) for item, n in bill.items()
                             if n > allocation.get(item, 0)}}
        if not constructing:
            required.update(bill)
            reserved.update(allocation)
    if any(n > stock.get(item, 0) for item, n in reserved.items()):
        return {**unknown, "reason": "allocation_exceeds_observed_transferable_stock", "owners": owners}
    unreserved = {item: max(0, n - reserved.get(item, 0)) for item, n in stock.items()}
    shortfall = {item: n - stock.get(item, 0) for item, n in required.items() if n > stock.get(item, 0)}
    for owner, row in owners.items():
        row["funded_with_own_allocation"] = (None if row["construction_in_flight"] else all(
            n <= row["reserved"].get(item, 0) + unreserved.get(item, 0)
            for item, n in row["required"].items()))
    loans = economics.get("loans")
    return {**unknown, "status": "known", "owners": owners, "jointly_funded": not shortfall,
            "joint_shortfall": shortfall, "total_unsubmitted_bill": dict(required),
            "reserved_by_owners": dict(reserved), "unreserved": unreserved,
            "requester_draws": economics.get("requester_draws"),
            "lender_costs": None if loans is None else [
                {"owner": loan.get("owner"), "displaced_recipe": loan.get("lender"),
                 "making": loan.get("making"), "remaining_to_target": loan.get("remaining_to_target"),
                 "completed_crafts": loan.get("step_completed_crafts"),
                 "lost_output_per_second": None} for loan in loans],
            "funding_is_snapshot": True}


def production_service_items(board: Mapping, facts: Mapping, supported: Mapping, chemical_specs: Mapping) -> list[str]:
    """Enabled recipes backed by the permanent deterministic operation.

    Plate and mine lifecycle operations remain explicit in their own menu.
    Fluid outputs are admitted only through a real chemical backend.
    """
    catalog = facts.get("recipe_observations")
    if not isinstance(catalog, Mapping):
        return []
    excluded = {"iron-plate", "copper-plate", "stone-brick", "steel-plate",
                "iron-ore", "copper-ore", "stone", "coal"}
    chemical = {"plastic-bar", "sulfur", "sulfuric-acid", "battery"}
    items = set()
    for need in board.get("needs", ()):
        item = need.get("item")
        recipe = catalog.get(item)
        if (item in excluded or need.get("condition") == "satisfied"
                or not isinstance(recipe, Mapping) or recipe.get("enabled") is not True):
            continue
        products = recipe.get("products") or []
        if len(products) != 1 or products[0].get("name") != item:
            continue
        if item in chemical:
            spec = chemical_specs.get(item)
            if not isinstance(spec, Mapping):
                continue
            expected = {("item", name): amount for name, amount in
                        zip(spec["item_ingredients"], spec["item_amounts"])}
            expected.update({("fluid", name): amount for name, amount in spec["fluid_ingredients"].items()})
            actual = Counter()
            for part in recipe.get("ingredients") or []:
                if (not isinstance(part, Mapping) or not isinstance(part.get("name"), str)
                        or type(part.get("amount")) not in (int, float)
                        or not math.isfinite(part["amount"]) or part["amount"] <= 0):
                    break
                actual[(part.get("type", "item"), part["name"])] += part["amount"]
            else:
                product = products[0]
                output = (spec["item_product_amounts"].get(item) if product.get("type", "item") == "item"
                          else spec["fluid_products"].get(item))
                if dict(actual) == expected and output is not None and product.get("amount") == output:
                    items.add(item)
            continue
        spec = supported.get(item)
        if not isinstance(spec, Mapping) or spec.get("fluid_ingredients"):
            continue
        ingredients = recipe.get("ingredients") or []
        if (not ingredients or any(part.get("type", "item") != "item" for part in ingredients)
                or products[0].get("type", "item") != "item"):
            continue
        bill = Counter()
        for part in ingredients:
            if type(part.get("amount")) not in (int, float) or not math.isfinite(part["amount"]) or part["amount"] <= 0:
                break
            bill[part["name"]] += part["amount"]
        else:
            if dict(bill) == dict(zip(spec.get("ingredients", ()), spec.get("amounts", ()))):
                items.add(item)
    return sorted(items)


DEMAND_WINDOW_TICKS = 600


def record_demand_sample(samples: list, facts: Mapping, loans: list | None) -> None:
    """Retain two complete game-time intervals of same-machine craft counters."""
    tick = facts.get("tick")
    if ((facts.get("surface"), facts.get("force")) != ("nauvis", "player")
            or type(tick) is not int or loans is None or not isinstance(facts.get("machines"), list)):
        samples.clear()
        return
    if samples and tick < samples[-1][0]:
        samples.clear()
    borrowed = {loan.get("current_recipe") for loan in loans}
    if samples and tick - samples[-1][0] < DEMAND_WINDOW_TICKS:
        # Exclude a finite loan even when it starts and finishes inside this window.
        samples[-1][2].update(borrowed)
        return
    counters = {m["unit_number"]: (m["recipe"], m["products_finished"])
                for m in facts["machines"] if m.get("recipe") and type(m.get("unit_number")) is int
                and type(m.get("products_finished")) is int and m["products_finished"] >= 0}
    samples.append((tick, counters, borrowed))
    del samples[:-3]


def _sustained_crafts(samples: list) -> dict:
    if len(samples) != 3:
        return {}
    (start, first, _), (middle, second, _), (end, last, _) = samples
    borrowed = set().union(*(sample[2] for sample in samples))
    rates = Counter()
    for unit, (recipe, latest) in last.items():
        a, b = first.get(unit), second.get(unit)
        if a and b and a[0] == b[0] == recipe and recipe not in borrowed and a[1] < b[1] < latest:
            rates[recipe] += min((b[1] - a[1]) * 60 / (middle - start), (latest - b[1]) * 60 / (end - middle))
    return dict(rates)


def _repeated_shortages(facts: Mapping, previous: Mapping | None) -> dict:
    """Require the same installed consumer and sole missing solid input twice."""
    previous = previous or {}
    if ((previous.get("surface"), previous.get("force")) != ("nauvis", "player")
            or type(previous.get("tick")) is not int or previous["tick"] >= facts["tick"]):
        return {}
    def missing(world):
        return {(m["unit_number"], m["recipe"], next(iter(parts))) for m in world.get("machines", ())
                if type(m.get("unit_number")) is int and m.get("recipe")
                and isinstance(parts := m.get("missing_solid_ingredients"), Mapping) and len(parts) == 1}
    counts = defaultdict(Counter)
    for _, recipe, ingredient in missing(previous) & missing(facts):
        counts[ingredient][recipe] += 1
    return counts


_READY_PRODUCER_STATUSES = frozenset({
    "working", "normal", "full_output", "waiting_for_space_in_destination", "disabled_by_control_behavior",
})


def _machine_identity_key(machine: Mapping) -> tuple[str | None, str | None, tuple[float, float]] | None:
    position = machine.get("position")
    if isinstance(position, Mapping) and "x" in position and "y" in position:
        return (machine.get("recipe"), machine.get("name"), (position["x"], position["y"]))
    return None


def _evaluate_shared_intermediate_candidates(
    board: Mapping, facts: Mapping, previous: Mapping | None,
    samples: list, stock: Mapping, loans: list | None,
    *, exclude_machines: frozenset = frozenset(),
) -> tuple[dict, dict]:
    if ((facts.get("surface"), facts.get("force")) != ("nauvis", "player")
            or type(facts.get("tick")) is not int or not isinstance(facts.get("machines"), list)):
        return {}, {}
    recipes = observed_recipes(facts)
    rates = _sustained_crafts(samples)
    starving = _repeated_shortages(facts, previous)
    if loans is not None:
        borrowed = {loan.get("current_recipe") for loan in loans}
    else:
        # Unknown ownership does not establish ongoing demand from starved cells.
        starving, borrowed = {}, set()
    needs = {need["item"]: need for need in board.get("needs", ())}
    by_recipe = defaultdict(list)
    for machine in facts["machines"]:
        if exclude_machines and _machine_identity_key(machine) in exclude_machines:
            continue
        by_recipe[machine.get("recipe")].append(machine)
    consumers = defaultdict(dict)
    for name in sorted(needs.keys() | rates.keys() | {name for rows in starving.values() for name in rows}):
        recipe = recipes.get(name) or {}
        if recipe.get("enabled") is not True or not recipe.get("arithmetic_supported"):
            continue
        output = recipe["product_amount"] * (1 + recipe.get("productivity_bonus", 0))
        for part in recipe["ingredients"]:
            item, amount = part["name"], part["amount"]
            if part.get("type") != "item" or not supports_shared_intermediate(item):
                continue
            planned = (needs.get(name, {}).get("goal_required_per_s") or 0) * amount / output
            observed = rates.get(name, 0) * amount
            # A full provider and a starved machine points to access, rather than output capacity.
            repeated = (starving.get(item, {}).get(name, 0)
                        if name not in borrowed and stock.get(item, 0) < amount else 0)
            if planned or observed or repeated:
                consumers[item][name] = {"planned_required_per_s": planned or None,
                    "observed_craft_draw_per_s": observed or None, "repeatedly_starved_machines": repeated}
    express_spec = recipes.get("express-transport-belt")
    express_disabled = (
        isinstance(express_spec, Mapping)
        and express_spec.get("enabled") is False
        and stock.get("express-transport-belt", 0) <= 0
    )
    candidates, blocked = {}, {}
    for item, rows in consumers.items():
        spec, recipe = LINE_RECIPES[item], recipes.get(item) or {}
        if (recipe.get("enabled") is not True or not recipe.get("arithmetic_supported")
                or recipe.get("product_type") != "item"
                or recipe["product_amount"] != spec.get("product_amount", 1)
                or [(p["name"], p.get("type"), p["amount"]) for p in recipe["ingredients"]]
                != [(spec["ingredients"][0], "item", spec["amounts"][0])]):
            continue
        capacity_rates = [machine_rate(m["name"], item, recipe) for m in by_recipe[item]]
        capacity = None if None in capacity_rates else sum(capacity_rates)
        draw = sum(max(row["planned_required_per_s"] or 0, row["observed_craft_draw_per_s"] or 0)
                   for row in rows.values())
        repeated = any(row["repeatedly_starved_machines"] for row in rows.values())
        # Busy producers alone can be filling one finite order or an idle output chest.
        saturated = bool(by_recipe[item]) and all(m["status"] == "working" for m in by_recipe[item])
        over_capacity = capacity is not None and draw > capacity + 1e-9
        if not over_capacity and not (repeated and saturated):
            continue
        minimum_machines = promoted_line_machine_count(item, draw, saturated=True)
        effective_machines = max(PROMOTED_LINE_MIN_MACHINES, minimum_machines)
        upstream_item = spec["ingredients"][0]
        required_upstream = machine_ingredient_rates(item, effective_machines)[0]
        upstream_recipe = recipes.get(upstream_item)
        available_upstream: float | None = None
        if isinstance(upstream_recipe, Mapping) and upstream_recipe.get("arithmetic_supported"):
            if upstream_recipe.get("enabled") is False:
                blocked[item] = {
                    "reason": "upstream_disabled", "upstream_item": upstream_item,
                    "required_upstream_per_s": required_upstream, "available_upstream_per_s": 0.0,
                    "minimum_machines": minimum_machines,
                }
                continue
            upstream_rates = [
                machine_rate(m["name"], upstream_item, upstream_recipe)
                for m in by_recipe[upstream_item]
                if m.get("status") in _READY_PRODUCER_STATUSES
            ]
            available_upstream = None if None in upstream_rates else sum(upstream_rates)
            if available_upstream is not None and available_upstream + 1e-9 < required_upstream:
                blocked[item] = {
                    "reason": "needs_extend", "upstream_item": upstream_item,
                    "required_upstream_per_s": required_upstream,
                    "available_upstream_per_s": available_upstream,
                    "minimum_machines": minimum_machines,
                }
                continue
        single_lane_output = 2 * output_per_machine(item) * effective_machines
        if express_disabled and max(required_upstream, single_lane_output) > BELT_TIERS["fast-transport-belt"]:
            blocked[item] = {
                "reason": "express_belt_locked", "upstream_item": upstream_item,
                "required_upstream_per_s": required_upstream,
                "available_upstream_per_s": available_upstream,
                "required_belt_capacity_per_s": max(required_upstream, single_lane_output),
                "minimum_machines": minimum_machines,
            }
            continue
        candidates[item] = {"consumers": rows, "required_per_s": draw or None,
            "standing_nominal_capacity_per_s": capacity,
            "measured_force_consumption_per_s": needs.get(item, {}).get("consumed_per_s"),
            "minimum_machines": minimum_machines,
            "upstream_item": upstream_item,
            "required_upstream_per_s": required_upstream,
            "available_upstream_per_s": available_upstream,
            "evidence_tick": facts["tick"], "surface": facts["surface"], "force": facts["force"]}
    return candidates, blocked


def shared_intermediate_candidates(board: Mapping, facts: Mapping, previous: Mapping | None,
                                   samples: list, stock: Mapping, loans: list | None, *,
                                   exclude_machines: frozenset = frozenset()) -> dict:
    candidates, _ = _evaluate_shared_intermediate_candidates(
        board, facts, previous, samples, stock, loans, exclude_machines=exclude_machines,
    )
    return candidates


def shared_intermediate_upstream_blocks(board: Mapping, facts: Mapping, previous: Mapping | None,
                                        samples: list, stock: Mapping, loans: list | None, *,
                                        exclude_machines: frozenset = frozenset()) -> dict:
    """Expose shared-row candidates gated on upstream plate extension or express-belt research."""
    _, blocked = _evaluate_shared_intermediate_candidates(
        board, facts, previous, samples, stock, loans, exclude_machines=exclude_machines,
    )
    return blocked
