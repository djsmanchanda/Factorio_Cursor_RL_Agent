# Path: training/laya_science_frontier.py | Purpose: Offer independent dedicated inputs and measured capacity growth for a science rate.
"""Translate a research rate into existing operations. Only the executor can commit a packet."""
from collections import defaultdict

from orchestrator.dedicated_science import ROW_BELT_CAPACITY
from orchestrator.science_feedstocks import FEEDSTOCKS
from training.laya_factory_status import goal_demand, machine_rate, observed_recipes
from training.laya_research import SCIENCE_PACKS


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


def _working_pair(before, after):
    return (before["unit_number"] == after["unit_number"] and before.get("status") == after.get("status") == "working"
            and type(before.get("products_finished")) is int and type(after.get("products_finished")) is int
            and 0 <= before["products_finished"] < after["products_finished"])


def add_rate_frontier(menu, board, facts, prior, rows, state, *, supply_graph=None):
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
        menu["options"].append({"option_id": option_id, "family": "scale_production", "product": item,
                                "need_id": key, "params": {"item": item, "machines": count, "stock_target": 1},
                                "summary": f"{kind} dedicated {item} toward {required:.4g}/s for science",
                                "features": features})
        menu["needs"].append({"need_id": key, "condition": "available", "options": [option_id]})
