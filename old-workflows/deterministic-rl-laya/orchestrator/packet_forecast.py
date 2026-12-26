# Path: orchestrator/packet_forecast.py | Purpose: Estimate construction work before a routed packet owns a site.
from collections import Counter
from graphlib import TopologicalSorter
from math import ceil

from orchestrator.material_reservations import plan_material_bill
from orchestrator.roboport_placement import construction_site_cost
from planners.plan_validation import actions
from planners.recipe_data import LINE_RECIPES


def recurring_hardware(bills):
    """Estimate one more order from the last two independent short bills per part, newest first."""
    from orchestrator.construction_stock import BULK_CONSTRUCTION_ITEMS, FALLBACK_STACK_SIZE
    from orchestrator.logistic_chest_budget import FINITE_LOGISTIC_CHESTS
    from planners.assembler_tiers import TIERS
    from planners.recipe_data import ITEM_STACK_SIZES

    hardware = BULK_CONSTRUCTION_ITEMS.union(FINITE_LOGISTIC_CHESTS, TIERS)
    first, forecast, seen = {}, {}, set()
    for bill in bills:
        owner = bill.get("stage")
        if not isinstance(owner, str) or not owner or owner in seen:
            continue
        seen.add(owner)
        available = bill.get("available") or {}
        for part, count in (bill.get("required") or {}).items():
            if (part not in hardware or part in forecast
                    or type(count) is not int or count <= available.get(part, 0)):
                continue
            if part in first:
                forecast[part] = min(first[part], count, ITEM_STACK_SIZES.get(part, FALLBACK_STACK_SIZE))
            else:
                first[part] = count
    return forecast


def construction_forecast(bill, stock):
    """Expand the solid bill once per item, including demand shared by different parents."""
    demand = Counter(bill)
    missing = dict(demand - Counter(stock))
    graph = TopologicalSorter()
    pending = list(bill)
    recipes = {}
    while pending:
        item = pending.pop()
        if item in recipes:
            continue
        spec = LINE_RECIPES.get(item)
        # Leave bulk plates and chemical products at the supply boundary.
        if item in {"iron-plate", "copper-plate"} or not spec or spec.get("fluid_ingredients"):
            recipes[item] = None
            graph.add(item)
            continue
        recipes[item] = spec
        graph.add(item, *spec["ingredients"])
        pending.extend(spec["ingredients"])

    crafts, inputs = {}, {}
    work = 0.0
    for item in reversed(tuple(graph.static_order())):
        net = demand[item] - stock.get(item, 0)
        if net <= 0:
            continue
        recipe = recipes[item]
        if not recipe:
            inputs[item] = net
            continue
        batches = ceil(net / recipe["product_amount"])
        crafts[item] = batches
        work += batches * recipe["craft_time"]
        for part, amount in zip(recipe["ingredients"], recipe["amounts"], strict=True):
            demand[part] += batches * amount
    return dict(missing=missing, crafts=crafts, inputs=inputs, base_craft_seconds=work)


def packet_forecast(plan, stock, ports, *, preserves_apron):
    points = ((a["position"]["x"], a["position"]["y"]) for a in actions(plan))
    port_floor, uncovered = construction_site_cost(points, ports)
    bill = plan_material_bill(plan)
    if port_floor:
        bill["roboport"] = bill.get("roboport", 0) + port_floor
    forecast = construction_forecast(bill, stock)
    # This comparison never reserves the estimated ports or claims native service.
    missing = forecast["missing"]
    rank = (bool(missing), missing.get("roboport", 0), not preserves_apron, port_floor,
            forecast["base_craft_seconds"], sum(forecast["inputs"].values()), sum(bill.values()), uncovered)
    return dict(rank=rank, bill=bill, port_floor=port_floor, preserves_apron=preserves_apron, **forecast)
