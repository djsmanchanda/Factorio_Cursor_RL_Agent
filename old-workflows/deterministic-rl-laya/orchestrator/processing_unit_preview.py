# Path: orchestrator/processing_unit_preview.py | Purpose: Size a post-MP4 consumer beside a standard acid cell, offline only.
"""Geometry and supply preview. No dispatch, progression decisions or runtime authority."""
from collections import Counter
from math import ceil

from orchestrator.foundation_capacity import BELT_RATES
from orchestrator.stage_transport import _publish_output_chest, _swap_infinity_chests
from planners.fluid_layouts import (
    FLUID_MACHINE_SPEEDS, FLUID_RECIPES, fluid_network_segments, generate_fluid_machine_row, header_attachment,
)
from planners.fluid_routing import plan_shortest_fluid_chain_link
from planners.infrastructure import ROBOPORT_CONSTRUCTION_RADIUS, ROBOPORT_LOGISTIC_RADIUS, strip_local_power
from planners.infrastructure_geometry import chebyshev_distance
from planners.plan_validation import actions, entity_footprint_tiles, validate_build_plan, validate_no_collisions

PRODUCT, ACID = "processing-unit", "sulfuric-acid"
MACHINES = 6


def _rates():
    spec = FLUID_RECIPES[PRODUCT]
    speed = FLUID_MACHINE_SPEEDS[spec["machine"]]
    crafts = MACHINES * speed / spec["craft_time"]
    inputs = dict(zip(spec["item_ingredients"], spec["item_amounts"], strict=True))
    inputs.update(spec["fluid_ingredients"])
    demand = {name: crafts * qty for name, qty in inputs.items()}
    acid = FLUID_RECIPES[ACID]
    fraction = demand[ACID] / acid["fluid_products"][ACID]
    acid_inputs = dict(zip(acid["item_ingredients"], acid["item_amounts"], strict=True))
    acid_inputs.update(acid["fluid_ingredients"])
    return dict(output=crafts * spec["item_product_amounts"][PRODUCT], inputs=demand,
                acid_inputs={name: fraction * qty for name, qty in acid_inputs.items()})


def _inlet(x, y):
    # Keep the junction straight even while only the green feeder is connected.
    # Side-loading from the south matches the north requester inserters' far lane.
    def belt(dx, dy, direction, tier="fast-transport-belt"):
        return dict(action_type="place_ghost", entity=tier, direction=direction,
                    position=dict(x=x + dx, y=y + dy))
    approach = [belt(-1, 0, "east"), belt(0, 0, "east")]
    green = [belt(0, dy, "north") for dy in (2, 1)]
    red = [belt(0, dy, "south", "transport-belt") for dy in (-2, -1)]
    return {"phases": [
        {"name": "direct_green", "actions": approach + green},
        {"name": "direct_red", "actions": red},
    ]}


def preview_processing_units(acid_origin, *, network_ports, blocked_tiles=()):
    """Use a standard unrotated one-plant producer and port centres from one network.

    The acid template is for clearance only. Count only new work, including
    reserved future inlets. Upstream circuits, water and power are external.
    """
    ax, ay = acid_origin
    ox, oy = ax, ay + 14
    rates = _rates()
    acid = strip_local_power(generate_fluid_machine_row(ACID, 1, ax, ay), remove_substations=False)
    _swap_infinity_chests(acid, {})
    row = strip_local_power(generate_fluid_machine_row(
        PRODUCT, MACHINES, ox, oy, belt_type="fast-transport-belt"), remove_substations=False)
    _swap_infinity_chests(row, {})
    _publish_output_chest(row)
    requests = [a["logistic_request"] for a in actions(row) if "logistic_request" in a]
    slots = Counter(r["name"] for r in requests)
    recipe = FLUID_RECIPES[PRODUCT]
    amounts = dict(zip(recipe["item_ingredients"], recipe["item_amounts"], strict=True))
    for request in requests:
        name = request["name"]
        # Buffer two AM2 cycles across all feeders, without multiplying the full bill per chest.
        request["count"] = ceil(2 * MACHINES * amounts[name] / slots[name])
    belt_y = oy + 0.5
    for a in actions(row):
        if a["entity"] == "fast-transport-belt" and a["position"]["y"] != belt_y:
            a["entity"] = "transport-belt"
    west = min(a["position"]["x"] for a in actions(row) if a["entity"] == "fast-transport-belt")
    inlet = _inlet(west - 1, belt_y)
    start = header_attachment(ACID, ACID, 1, ax, ay)["attach"]
    end = header_attachment(PRODUCT, ACID, MACHINES, ox, oy)["attach"]
    segments = fluid_network_segments(ACID, 1, ax, ay) + fluid_network_segments(PRODUCT, MACHINES, ox, oy)
    link, _ = plan_shortest_fluid_chain_link(start, [end], ACID, foreign=segments, respect_pipeline_span=True)
    startup = {"phases": row["phases"] + link["phases"]}
    validate_build_plan(startup)
    validate_build_plan(inlet)
    validate_no_collisions([("existing acid", acid), ("startup", startup), ("future inputs", inlet)])
    ports = tuple(network_ports)
    blocked = set(blocked_tiles)
    for x, y in ports:
        blocked.update(entity_footprint_tiles(dict(entity="roboport", position=dict(x=x, y=y))))
    for plan in (startup, inlet):
        for a in actions(plan):
            if blocked & entity_footprint_tiles(a):
                raise ValueError("Processing-unit row or future approach is occupied")
            point = a["position"]["x"], a["position"]["y"]
            radius = ROBOPORT_LOGISTIC_RADIUS if a["entity"].endswith("-chest") else ROBOPORT_CONSTRUCTION_RADIUS
            if not any(chebyshev_distance(point, p) <= radius for p in ports):
                raise ValueError(f"No service for {a['entity']} at {point}")
    for phase, item in zip(inlet["phases"], FLUID_RECIPES[PRODUCT]["item_ingredients"], strict=True):
        if rates["inputs"][item] > BELT_RATES[phase["actions"][-1]["entity"]] / 2:
            raise ValueError(f"Insufficient lane capacity for {item}")
    return dict(startup=startup, direct=inlet, per_second=rates)
