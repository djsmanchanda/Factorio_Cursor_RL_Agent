# Path: planners/modular_science.py | Purpose: Size first science blocks against shared, already-booked plate outlets.
"""Pure proposal arithmetic. A rate ceiling is neither a construction bill nor proof of delivery."""
from dataclasses import dataclass
from fractions import Fraction

from core.modular_balance import exact_rate, solve_block_rates


@dataclass(frozen=True)
class PlateSupply:
    capacity: float
    mall: float
    bookings: dict[str, float]


def _rate(value):
    rate = exact_rate(value)
    if rate < 0:
        raise ValueError("Invalid supply rate")
    return rate


def _outlet_share(supply, draws):
    """Largest x in [0, 1] with mall + sum(max(booked_i, x * draw_i)) <= capacity."""
    booked = {name: _rate(rate) for name, rate in supply.bookings.items()}
    spare = _rate(supply.capacity) - _rate(supply.mall) - sum(booked.values())
    if spare < 0:
        return Fraction(0)
    # As demand scales, each named consumer begins using spare capacity
    # only once it exceeds its own existing allocation.
    slope = 0
    for threshold, draw in sorted((booked.get(name, 0) / rate, rate) for name, rate in draws.items()):
        if slope and spare / slope <= threshold:
            break
        spare += threshold * draw
        slope += draw
    return min(Fraction(1), spare / slope)


def plate_shortfalls(targets, recipes, supplies, machine_rates):
    """Preview one machine per direct consumer, keeping other live trunk bookings intact."""
    rates = solve_block_rates(targets, recipes)
    deficits = {}
    for plate, supply in supplies.items():
        if supply is None:
            continue
        booked = {name: _rate(rate) for name, rate in supply.bookings.items()}
        extra = {}
        for product in sorted(recipes.keys() & rates.keys()):
            spec = recipes[product]
            amount = sum(_rate(p["amount"]) for p in spec["ingredients"] if p["name"] == plate)
            if not amount or product not in machine_rates:
                continue
            output = _rate(spec["product_amount"]) * (1 + _rate(spec.get("productivity_bonus", 0)))
            draw = min(rates[product], _rate(machine_rates[product])) * amount / output
            if draw > booked.get(product, 0):
                extra[product] = draw - booked.get(product, 0)
        need = sum(booked.values()) + _rate(supply.mall) + sum(extra.values())
        # Fully booked consumers can already exceed today's connected ore supply.
        if (extra or any(booked.values())) and need > _rate(supply.capacity) + Fraction(1, 10**9):
            deficits[plate] = dict(capacity=supply.capacity, projected=float(need),
                                   added_draw={k: float(v) for k, v in extra.items()})
    return deficits


def plan_science_blocks(targets, recipes, supplies, *, lane_rate):
    """Balance all active pack paths once. Non-plate feedstocks stay external requirements."""
    rates = solve_block_rates(targets, recipes)
    lane = _rate(lane_rate)
    constraints = {"target": Fraction(1)}
    draws = {name: {} for name in supplies}
    for product in sorted(rates.keys() & recipes.keys()):
        spec = recipes[product]
        constraints[f"output:{product}"] = lane / rates[product]
        crafts = rates[product] / (_rate(spec["product_amount"]) * (1 + _rate(spec.get("productivity_bonus", 0))))
        for part in spec["ingredients"]:
            name = part["name"]
            draw = crafts * _rate(part["amount"])
            constraints[f"input:{product}:{name}"] = lane / draw
            if name in draws:
                draws[name][product] = draws[name].get(product, 0) + draw
    for name, consumers in sorted(draws.items()):
        if consumers:
            if supplies[name] is None:
                raise ValueError(f"Missing outlet capacity for {name}")
            constraints[f"supply:{name}"] = _outlet_share(supplies[name], consumers)
    limit = min(constraints, key=constraints.get)
    return rates, constraints[limit], limit


def size_science_rows(demands, recipes, machines, *, lane_rate, headroom_percent):
    """Return full targets and the common fraction supportable by one row per item."""
    from math import ceil

    if type(headroom_percent) is not int or not 0 <= headroom_percent <= 100:
        raise ValueError("Invalid science row headroom")
    lane = _rate(lane_rate)
    spare = Fraction(100 + headroom_percent, 100)
    share = Fraction(1)
    limits = {}
    for item, (tier, per_machine) in machines.items():
        recipe = recipes[item]
        demand, speed = _rate(demands[item]), _rate(per_machine)
        output = _rate(recipe["product_amount"]) * (1 + _rate(recipe.get("productivity_bonus", 0)))
        if min(demand, speed, lane, output) <= 0:
            raise ValueError("Science row rates must be positive")
        # Each material has a lane. A recipe consuming 30 rails per three
        # packs hits its rail limit long before it fills the output belt.
        limit = min(lane, speed * 256)
        for part in recipe["ingredients"]:
            quantity = _rate(part["amount"])
            if not quantity:
                raise ValueError("Science row requires positive input quantities")
            limit = min(limit, lane * output / quantity)
        limits[item] = tier, demand, speed, limit, output
        share = min(share, limit / demand)

    def units(rate, speed):
        # Observations can include a repeating decimal from a previous yield.
        return max(1, ceil(rate / speed - Fraction(1, 10**9)))

    # If green circuits alone can claim every cable, red circuits never
    # start. Split the lane in proportion to each consumer's real demand.
    return {item: {"tier": tier, "units_per_craft": float(output),
                   "required_per_s": float(demand), "per_machine_per_s": float(speed),
                   "minimum_machines": units(demand, speed), "design_machines": units(demand * spare, speed),
                   "headroom_percent": headroom_percent, "row_machines": units(min(demand * share * spare, limit), speed),
                   "row_demand_per_s": float(demand * share), "row_limit_per_s": float(limit),
                   "unserved_per_s": float(demand * (1 - share))}
            for item, (tier, demand, speed, limit, output) in limits.items()}
