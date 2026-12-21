# Path: training/laya_science_frontier.py | Purpose: Offer independent dedicated inputs and measured capacity growth for a science rate.
"""Translate a research rate into existing operations. Only the executor can commit a packet."""
from collections import defaultdict
import math

from orchestrator.dedicated_science import DEDICATED_PACKET_MAX, ROW_BELT_CAPACITY
from orchestrator.science_feedstocks import FEEDSTOCKS
from planners.assembler_tiers import TIERS
from training.laya_factory_status import goal_demand, machine_rate, observed_recipes
from training.laya_research import SCIENCE_PACKS


def science_capacity_plan(board):
    """Science-only gross flow, before dividing demand among physical routes."""
    items = {}
    for need in board["needs"]:
        rate = need["goal_required_per_s"]
        if not rate:
            continue
        entry = {"per_s": rate, "machines_by_tier": need["machines_needed"]}
        if need["material_type"] == "item":
            entry["yellow_lanes"] = max(1, math.ceil(rate / ROW_BELT_CAPACITY - 1e-9))
        items[need["item"]] = entry
    return {"targets": board["targets"], "lane_per_s": ROW_BELT_CAPACITY, "items": items}


def _assemblers(facts):
    for item, spec in observed_recipes(facts).items():
        parts = spec.get("ingredients") or ()
        if (item not in FEEDSTOCKS and spec.get("enabled") is True and spec.get("arithmetic_supported")
                and spec.get("product_type") == "item" and 1 <= len(parts) <= 3
                and all(p.get("type") == "item" for p in parts)
                and any(k.startswith("assembling-machine-") and v > 0
                        for k, v in spec.get("machine_speeds", {}).items())):
            yield item, spec


def science_supply_graph(board, facts, rows, state):
    """Return the assembler dependencies of the current science mission, or no override.

    A valid empty episode census permits a first build. An unreadable census
    cannot establish ownership. Feedstocks have a separate physical builder.
    """
    sample = state.get("previous") or {}
    targets = board.get("targets") or {}
    if (rows is None or not targets or not targets.keys() <= set(SCIENCE_PACKS)
            or not state.get("available") or sample.get("completed") is not False
            or type(facts.get("tick")) is not int or sample.get("tick") != facts["tick"]
            or (facts.get("surface"), facts.get("force")) != ("nauvis", "player")
            or not facts.get("mods") or sample.get("mods") != facts["mods"]
            or set(sample.get("packs") or {}) != targets.keys()):
        return {}
    recipes = dict(_assemblers(facts))
    graph = {}

    def visit(item, path):
        if item in graph or item in FEEDSTOCKS:
            return True
        if item in path or item not in recipes:
            return False
        parts = tuple(p["name"] for p in recipes[item]["ingredients"])
        if not all(visit(part, path | {item}) for part in parts):
            return False
        graph[item] = parts
        return True

    return graph if all(visit(pack, set()) for pack in targets) else {}


def science_only_products(graph, economics):
    """Preserve existing mall work even when its product is also a science input."""
    projects, loans = economics.get("projects"), economics.get("loans")
    if not graph or projects is None or loans is None:
        return set()
    committed = {p.get("target_item") for p in projects.values()}
    for project in projects.values():
        committed.update(project.get("missing") or {})
    committed.update(loan.get("making") for loan in loans)
    return graph.keys() - committed


def add_balanced_starts(menu, board, facts, rows, graph, results=()):
    """Offer a second first-build size using the common rate the physical rows can support."""
    if not graph or rows is None:
        return
    recipes = dict(_assemblers(facts))
    demand = goal_demand(board["targets"], recipes)
    # Scale the entire bill together. Rounding each path separately oversizes
    # shared inputs, especially when several packs draw advanced circuits.
    rates = {}
    fraction = 1.0
    for item, need in demand.items():
        required = need["required_per_s"]
        if not math.isfinite(required) or required <= 0:
            return
        fraction = min(fraction, ROW_BELT_CAPACITY / required)
        if item in graph:
            recipe = recipes[item]
            tier = next((t for t in TIERS if recipe["machine_speeds"].get(t, 0) > 0), None)
            rate = machine_rate(tier, item, recipe) if tier else None
            if not rate or not math.isfinite(rate) or rate <= 0:
                return
            rates[item] = rate
            fraction = min(fraction, DEDICATED_PACKET_MAX * rate / required)

    needs = {n["need_id"]: n for n in menu["needs"]}
    existing = {o["option_id"] for o in menu["options"]}
    latest = {r.get("need_id"): r for r in results if r.get("operation") == "scale_production"}
    for option in list(menu["options"]):
        item = option.get("product")
        features = option.get("features", {})
        if (item not in rates or item in rows or not features.get("dedicated_science_line")
                or option["params"].get("machines") != 1
                or features.get("rate_action", "commission") != "commission"):
            continue
        required = demand[item]["required_per_s"] * fraction
        size = math.ceil(required / rates[item] - 1e-9)
        # A pending source is shared by both sizes. A refusal on the actual
        # row, including a capacity shortfall, binds the original request.
        prior = latest.get(option["need_id"])
        if prior:
            code = prior.get("code")
            source_wait = code in {"science_source_construction", "science_source_power"} or (
                code == "needs_extend" and (prior.get("details") or {}).get("reason") in {
                    "foundation_unverified", "foundation_output_unverified", "refinery_cutover_pending"})
            attempted = prior.get("params") or {}
            if (prior.get("ok") is not False or attempted.get("item") != item
                    or (attempted.get("machines") != size and not (source_wait and attempted.get("machines") == 1))):
                continue
        key = f"op.scale_production.dedicated.{item}.{size}"
        if size <= 1 or key in existing:
            continue
        menu["options"].append({
            **option, "option_id": key, "params": {**option["params"], "machines": size},
            "summary": f"commission {size} dedicated {item} machines for {required:.4g}/s",
            "features": {**features, "balanced_start": True, "design_required_per_s": required,
                         "design_capacity_per_s": size * rates[item]},
        })
        needs[option["need_id"]]["options"].append(key)
        existing.add(key)


def _installed(rows, facts):
    """Join exact acknowledged recipe, tier and location. Ghosts and mall copies cannot contribute."""
    observed = defaultdict(list)
    for machine in facts.get("machines", ()):
        item = machine.get("recipe")
        pos = machine.get("position") or {}
        unit = machine.get("unit_number")
        if item in rows and type(unit) is int and unit > 0:
            observed[item, machine.get("name"), (pos.get("x"), pos.get("y"))].append(machine)
    installed = {}
    for item, row in rows.items():
        machines = []
        for tier, point in row["acknowledged"]:
            matches = observed[item, tier, point]
            if len(matches) == 1:
                machines.append(matches[0])
        if len(machines) == len({m["unit_number"] for m in machines}) == row["planned"]:
            installed[item] = machines
    return installed


def crafted_pack_rows(rows, facts, observation):
    """Identify owned pack machines worth checking for a live outlet at dispatch."""
    if (not rows or type(facts.get("tick")) is not int or facts["tick"] != observation.get("tick")
            or (facts.get("surface"), facts.get("force")) != ("nauvis", "player")
            or (observation.get("surface"), observation.get("force")) != ("nauvis", "player")):
        return frozenset()
    # An unfunded expansion may increase the planned count. Match the installed
    # prefix, leaving live inspection of the entire feed to research_labs.
    owned = {item: {**row, "planned": len(row["acknowledged"])}
             for item, row in rows.items() if item in SCIENCE_PACKS and row["acknowledged"]}
    return frozenset(item for item, machines in _installed(owned, facts).items()
                     if all(type(m.get("products_finished")) is int and m["products_finished"] > 0
                            for m in machines))


def _working_pair(before, after):
    return (before["unit_number"] == after["unit_number"] and before.get("status") == after.get("status") == "working"
            and type(before.get("products_finished")) is int and type(after.get("products_finished")) is int
            and 0 <= before["products_finished"] < after["products_finished"])


def add_rate_frontier(menu, board, facts, prior, rows, state, *, supply_graph=None, propagate_demand=False):
    """Let a later pack's first ingredients compete with the sequential pack operation.

    Once built, only add capacity to rows demonstrably crafting below the required
    nominal capacity. A dry or blocked machine is an execution problem instead.
    """
    tick = facts.get("tick")
    sample = state.get("previous") or {}
    if (rows is None or not (rows or supply_graph) or not state.get("available") or sample.get("completed") is not False
            or type(tick) is not int or sample.get("tick") != tick
            or (facts.get("surface"), facts.get("force")) != ("nauvis", "player")
            or sample.get("mods") != facts.get("mods")):
        return
    targets = board["targets"]
    current = _installed(rows, facts)
    producing = {item for item, machines in current.items()
                 if all(type(m.get("products_finished")) is int and m["products_finished"] > 0 for m in machines)}
    if not supply_graph and not producing.intersection(targets, SCIENCE_PACKS):
        return

    recipes = dict(_assemblers(facts))
    direct, served = defaultdict(set), defaultdict(set)
    for pack, rate in targets.items():
        if pack not in SCIENCE_PACKS or pack not in recipes:
            continue
        for part in recipes[pack]["ingredients"]:
            if pack not in producing:
                direct[part["name"]].add(pack)
        for part in goal_demand({pack: rate}, recipes):
            served[part].add(pack)

    recent = (state.get("science_sps") or {}).get("recent")
    previous = {}
    if (recent and recent["end_tick"] == tick and prior and type(prior.get("tick")) is int
            and prior["tick"] < tick and all(facts.get(k) == prior.get(k) for k in ("surface", "force", "mods"))):
        previous = _installed(rows, prior)
    existing = {option["need_id"] for option in menu["options"]}
    for need in board["needs"]:
        item, required = need["item"], need["goal_required_per_s"]
        key = f"science-line:{item}"
        if item in SCIENCE_PACKS or item not in recipes or key in existing or not served[item] or required <= 0:
            continue
        if item not in producing:
            if supply_graph:
                # Offer the next independent assembly step of each branch. A
                # draft still needs reconciliation even if an input went dry.
                if item not in supply_graph or (item not in rows and
                        any(p not in FEEDSTOCKS and p not in producing for p in supply_graph[item])):
                    continue
            elif not direct[item]:
                continue
            count = rows.get(item, {}).get("planned", 1)
            capacity = None if item in rows else 0.0
            kind = "reconcile" if item in rows else "commission"
        else:
            if item not in previous or not any(recent["produced"][p] < targets[p] for p in served[item]):
                continue
            machines = current[item]
            if not all(_working_pair(a, b) for a, b in zip(previous[item], machines)):
                continue
            rates = [machine_rate(m["name"], item, recipes[item]) for m in machines]
            if any(rate is None or rate <= 0 for rate in rates):
                continue
            capacity = sum(rates)
            if capacity >= min(required, ROW_BELT_CAPACITY) - 1e-9 or len(machines) >= 256:
                continue
            count = len(machines) + 1
            kind = "expand"
        option_id = f"op.scale_production.dedicated.{item}.{count}"
        features = {"goal_need": True, "dedicated_science_line": True, "rate_action": kind,
                    "prerequisite_for": sorted(served[item]), "required_per_s": required,
                    "capacity_per_s": capacity, "target_sets_per_s": state["target"],
                    "nominal_sets_per_s": None if capacity is None else capacity * state["target"] / required}
        params = {"item": item, "machines": count, "stock_target": 1}
        if propagate_demand and kind in {"commission", "reconcile"}:
            params["demand_rate"] = round(required, 6)
        menu["options"].append({"option_id": option_id, "family": "scale_production", "product": item,
                                "need_id": key, "params": params,
                                "summary": f"{kind} dedicated {item} toward {required:.4g}/s for science",
                                "features": features})
        menu["needs"].append({"need_id": key, "condition": "available", "options": [option_id]})


def forecast_plate_shortfalls(board, facts, graph, session, outputs, requester_draws):
    """Use the same scoped outlet survey and supported recipes as modular starts."""
    from planners.modular_science import plate_shortfalls

    if not graph or not outputs or not requester_draws:
        return {}
    recipes = {item: spec for item, spec in _assemblers(facts) if item in graph}
    if recipes.keys() != graph.keys():
        return {}
    supplies = {
        plate: supply for plate, supply in session.science_plate_supplies(
            outputs, facts["tick"], requester_draws).items()
        if supply is not None and type(requester_draws.get(plate)) is int and requester_draws[plate] >= 0
        and not outputs.get(plate, {}).get("capacity", {}).get("output_belt_saturated")
    }
    if not supplies:
        return {}
    speeds = {}
    for item, recipe in recipes.items():
        tier = next((t for t in TIERS if recipe["machine_speeds"].get(t, 0) > 0), None)
        if tier:
            speeds[item] = machine_rate(tier, item, recipe)
    try:
        return plate_shortfalls(board["targets"], recipes, supplies, speeds)
    except ValueError:
        return {}


def add_modular_starts(menu, board, facts, rows, graph, results, session, outputs, requester_draws):
    """Offer a sized first block using the ordinary funded operation and its retry identity."""
    from orchestrator.foundation_capacity import PLATES
    from planners.modular_science import plan_science_blocks

    if not graph or rows is None:
        return
    latest = {r.get("need_id"): r for r in results if r.get("operation") == "scale_production"}
    candidates = []
    for option in menu["options"]:
        item = option.get("product")
        features = option.get("features", {})
        if (item not in graph or item in SCIENCE_PACKS or not features.get("dedicated_science_line")
                or option["family"] != "scale_production"):
            continue
        if item in rows:
            # The recorded draft owns its size. Restore the precise inlet
            # rate of a selected block, even if the next survey is unavailable.
            prior = latest.get(option["need_id"], {})
            params = prior.get("params") or {}
            if (features.get("rate_action") == "reconcile" and prior.get("ok") is False
                    and prior.get("option_id") == option["option_id"] and params.get("item") == item
                    and params.get("machines") == rows[item]["planned"] > 1 and "demand_rate" in params):
                option["params"]["demand_rate"] = params["demand_rate"]
            continue
        if features.get("rate_action") == "commission" and option["params"]["machines"] == 1:
            candidates.append(option)
    if not candidates:
        return
    recipes = {item: spec for item, spec in _assemblers(facts) if item in graph}
    if recipes.keys() != graph.keys():
        return
    supplies = session.science_plate_supplies(outputs, facts["tick"], requester_draws)
    if supplies.keys() != PLATES:
        return {"status": "unavailable", "reason": "incomplete plate survey"}
    try:
        rates, share, limit = plan_science_blocks(board["targets"], recipes, supplies, lane_rate=ROW_BELT_CAPACITY)
    except ValueError as error:
        return {"status": "unavailable", "reason": str(error)}
    needs = {n["need_id"]: n for n in menu["needs"]}
    existing = {o["option_id"] for o in menu["options"]}
    for option in candidates:
        item = option["product"]
        recipe = recipes[item]
        tier = next((t for t in TIERS if recipe["machine_speeds"].get(t, 0) > 0), None)
        speed = machine_rate(tier, item, recipe) if tier else None
        if not speed or not math.isfinite(speed) or speed <= 0:
            continue
        rate = min(float(rates[item] * share), speed * DEDICATED_PACKET_MAX)
        count = math.ceil(rate / speed - 1e-9)
        key = f"op.scale_production.dedicated.{item}.{count}"
        if count < 2 or key in existing:
            continue
        menu["options"].append({
            **option, "option_id": key,
            "params": {**option["params"], "machines": count, "demand_rate": rate},
            "summary": f"commission {count} dedicated {item} machines for {rate:.4g}/s",
            "features": {**option["features"], "modular_start": True, "design_required_per_s": rate,
                         "design_capacity_per_s": count * speed, "block_limit": limit,
                         "block_target_share": float(share)},
        })
        needs[option["need_id"]]["options"].append(key)
        existing.add(key)
    return {"status": "sized" if share else "no_spare_capacity", "limit": limit, "share": float(share),
            "target_rates": {name: float(rate) for name, rate in rates.items()},
            "outlets": {name: {"capacity": supply.capacity, "mall": supply.mall, "bookings": supply.bookings}
                        for name, supply in supplies.items() if supply is not None}}


def size_dedicated_rows(menu, board, facts, rows, headroom_percent):
    """Size new rows and permitted expansions. Keep repair and draft ownership intact."""
    from planners.modular_science import size_science_rows

    if rows is None:
        return {}
    recipes = dict(_assemblers(facts))
    # Stop at physical feedstocks and sum shared consumers before rounding.
    demands = {item: need["required_per_s"] for item, need in goal_demand(board["targets"], recipes).items()}
    machines = {}
    for item in sorted(recipes.keys() & demands.keys()):
        recipe = recipes[item]
        tier = next((t for t in TIERS if recipe["machine_speeds"].get(t, 0) > 0), None)
        if tier:
            machines[item] = tier, machine_rate(tier, item, recipe)
    plans = size_science_rows(demands, recipes, machines, lane_rate=ROW_BELT_CAPACITY,
                              headroom_percent=headroom_percent)
    capped = set()
    renamed = {}
    for option in menu["options"]:
        item = option.get("product")
        features = option.get("features", {})
        if (item not in plans or option["family"] != "scale_production"
                or not features.get("dedicated_science_line") or "lab_source_repair" in features):
            continue
        plan = plans[item]
        params = option["params"]
        owned = rows.get(item, {}).get("planned", 0)
        # A reconcile operation can never authorize new hardware. Preserve
        # installation counts even when the science target has fallen.
        expand = features.get("rate_action") == "expand" or features.get("starved_consumers")
        if expand and owned >= plan["row_machines"]:
            capped.add(option["option_id"])
            continue
        count = plan["row_machines"] if not owned or expand else owned
        params.update(machines=count, demand_rate=plan["row_demand_per_s"])
        new_id = f"op.scale_production.dedicated.{item}.{count}"
        renamed[option["option_id"]] = new_id
        option["option_id"] = new_id
        features["design_required_per_s"] = plan["required_per_s"]
        features["design_capacity_per_s"] = min(count * plan["per_machine_per_s"], plan["row_limit_per_s"])
    menu["options"] = [o for o in menu["options"] if o["option_id"] not in capped]
    for need in menu["needs"]:
        need["options"] = [renamed.get(k, k) for k in need["options"] if k not in capped]
    if capped:
        menu["needs"] = [n for n in menu["needs"] if n["options"]]
    for option in menu["options"]:
        features = option.get("features", {})
        if features.get("awaiting_supply_options"):
            features["awaiting_supply_options"] = [
                renamed.get(k, k) for k in features["awaiting_supply_options"] if k not in capped
            ]
    return plans
