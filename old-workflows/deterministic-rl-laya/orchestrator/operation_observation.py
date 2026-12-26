# Path: orchestrator/operation_observation.py | Purpose: Pure stock, reservation and item-service facts shared by operation consumers.
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
import math

from orchestrator.bootstrap_district import BootstrapDistrictState
from planners.recipe_data import LINE_RECIPES


def refinery_output_observations(facts: Mapping, districts: tuple[BootstrapDistrictState, ...]) -> dict:
    """Match current native statuses to the committed replacement's exact furnace sites."""
    machines = facts.get("machines")
    if not districts or type(facts.get("tick")) is not int or not isinstance(machines, list):
        return {}
    by_site = {(m["name"], m["position"]["x"], m["position"]["y"]): m for m in machines}
    observations = {}
    for district in districts:
        if (not district.replacement_submitted or district.recipe not in LINE_RECIPES or
                (facts.get("surface"), facts.get("force")) != (district.surface, district.force)):
            continue
        prototype = LINE_RECIPES[district.recipe]["machine"]
        sites = {(prototype, a["position"]["x"], a["position"]["y"])
                 for a in district.replacement_actions if a["entity"] == prototype}
        expected = district.replacement_furnaces
        if not expected or len(sites) != expected:
            continue
        statuses = Counter()
        for site in sites:
            machine = by_site.get(site, {})
            status, recipe = machine.get("status"), machine.get("recipe")
            if status and status != "unknown" and recipe in (None, district.recipe):
                # An empty furnace can lose its active recipe. Attribute full output
                # only when the active recipe is identified as this district's product.
                if status != "full_output" or recipe == district.recipe:
                    statuses[status] += 1
        known = sum(statuses.values())
        observations[district.recipe] = {
            "source": "saved_world_machine_survey", "source_tick": facts["tick"],
            "scope": {"episode_id": district.episode_id, "surface": district.surface,
                      "force": district.force, "district_id": district.district_id,
                      "district_revision": district.revision, "origin": list(district.replacement_origin),
                      "provider_position": list(district.replacement_provider)},
            "expected_furnaces": expected, "known_statuses": known,
            "status_counts": dict(sorted(statuses.items())),
            "full_output_furnaces": statuses["full_output"] if known == expected else None,
        }
        pending = district.refinery_growth_target
        if pending is None and district.pending_refinery_growth is not None:
            pending = district.pending_refinery_growth["target_tier"]
        if pending is not None:
            observations[district.recipe]["refinery_growth_target"] = pending
        if district.recipe == "iron-plate" and (sample := _pole_preserving_output(facts, district, by_site, sites)):
            observations[district.recipe]["cutover_production"] = sample
    return observations


def _pole_preserving_output(facts, district, machines, sites):
    binding = next((event.get("binding") for event in reversed(district.history)
                    if event.get("event") == "pole_preserving_refinery_growth_bound"), None)
    if binding is None or district.replacement_furnaces != binding["target_tier"]:
        return None
    from planners.plan_validation import actions
    from planners.smelter_block import generate_managed_refinery_plan

    old = generate_managed_refinery_plan(
        district.recipe, binding["source_tier"], origin_x=district.replacement_origin[0],
        origin_y=district.replacement_origin[1], variant=binding["variant"],
        vertical_mirror=binding["vertical_mirror"],
    )
    old_sites = {(a["entity"], a["position"]["x"], a["position"]["y"])
                 for a in actions(old) if a["entity"] == "electric-furnace"}
    added = []
    for site in sorted(sites - old_sites):
        machine = machines.get(site, {})
        if (machine.get("recipe") not in {None, district.recipe} or type(machine.get("unit_number")) is not int
                or type(machine.get("products_finished")) is not int):
            return None
        added.append({"position": list(site[1:]), "unit": machine["unit_number"],
                      "products_finished": machine["products_finished"]})
    pole_sites = {(name, *point) for name, point, _unit in binding["retained_units"]}
    poles = [p for p in facts.get("poles", ()) if (p["name"], p["position"]["x"], p["position"]["y"]) in pole_sites]
    return {"tick": facts["tick"], "district_id": district.district_id, "added_furnaces": added,
            "cutover_sha256": binding["cutover_sha256"], "retained_poles": poles}


def item_service_observation(current: Mapping, previous: Mapping | None, item: str) -> dict:
    """Describe measured stock and flows; a stocked plateau never proves sustained service."""
    networks = current.get("networks")
    stock = None
    if isinstance(networks, Mapping) and all(
        isinstance(n, Mapping) and isinstance(n.get("items"), Mapping) for n in networks.values()
    ):
        values = [n["items"].get(item, 0) for n in networks.values()]
        if all(type(v) is int and v >= 0 for v in values):
            stock = sum(values)
    result = {"version": "item-service-observation-v1", "item": item,
              "surface": current.get("surface"), "force": current.get("force"),
              "tick": current.get("tick"), "network_stock_items": stock,
              "production_delta_items": None, "consumption_delta_items": None,
              "production_rate_per_second": None, "consumption_rate_per_second": None,
              "status": "unknown", "sustained_service": None}
    if previous is None:
        return result
    if (not current.get("surface") or not current.get("force") or not current.get("mods")
            or any(current.get(k) != previous.get(k) for k in ("surface", "force", "mods"))):
        return result
    now, before = current.get("tick"), previous.get("tick")
    if type(now) is not int or type(before) is not int or now <= before:
        return result
    result["window_ticks"] = now - before
    for field in ("production", "consumption"):
        current_counts, previous_counts = current.get(field), previous.get(field)
        if not isinstance(current_counts, Mapping) or not isinstance(previous_counts, Mapping):
            return result
        a, b = current_counts.get(item), previous_counts.get(item)
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0
               for v in (a, b)) or a < b:
            return result
        result[field + "_delta_items"] = a - b
        result[field + "_rate_per_second"] = (a - b) * 60 / (now - before)
    if result["production_delta_items"] > 0:
        result["status"] = "producing"
    elif stock is not None and stock > 0 and result["consumption_delta_items"] == 0:
        result["status"] = "stocked_plateau"
    else:
        result["status"] = "no_output_in_window"
    return result


def economics_observation(economics: Mapping | None, networks: Mapping | None) -> dict:
    """Project independent surveys without rebalancing or spending the material ledger.

    Network stock is the saved-world logistic-network survey, not requester WIP or
    transferable stock. Unreserved counts subtract the ledger's recorded owners;
    they do not establish a claim's affordability or a cell's borrowability.
    """
    observed = {"version": 1, "projects": None, "loans": None, "slots": None, **(economics or {})}
    stock = None
    if isinstance(networks, Mapping) and all(isinstance(n, Mapping) and isinstance(n.get("items"), Mapping)
                                             for n in networks.values()):
        stock = dict(sum((Counter(n["items"]) for n in networks.values()), Counter()))
    projects = observed.get("projects")
    reserved = None
    if projects is not None:
        reserved = dict(sum((Counter(p["reserved"]) for p in projects.values()), Counter()))
    observed["stock"] = {
        "scope": "logistic_networks", "network": stock,
        "reserved": reserved,
        "unreserved": ({i: max(0, n - reserved.get(i, 0)) for i, n in stock.items()}
                       if stock is not None and reserved is not None else None)}
    # Jobs and unbuilt ghosts may claim the same items. Expose each view
    # independently. A surplus in one network cannot fund a ghost in another.
    if stock is not None and all(isinstance(n.get("reserved"), Mapping) for n in networks.values()):
        ghosts, free, short = Counter(), Counter(), Counter()
        for network in networks.values():
            items = Counter(network["items"])
            claims = Counter(network["reserved"])
            ghosts.update(claims)
            free.update(items - claims)
            short.update(claims - items)
        observed["stock"].update(ghost_reserved=dict(ghosts), free_after_ghosts=dict(free),
                                 ghost_shortfall=dict(short))
    if observed.get("loans") is not None:
        observed["loans"] = [dict(loan, network_stock=None if stock is None else stock.get(loan["making"], 0),
                                   remaining_to_target=None if stock is None else
                                   max(0, loan["target"] - stock.get(loan["making"], 0)))
                             for loan in observed["loans"]]
    return observed


def assembler_utilization(facts: Mapping, economics: Mapping) -> dict:
    """Instantaneous survey status, not a measured working-time fraction or a reward."""
    from orchestrator.mall_reconciliation import ready_reason

    machines = facts.get("machines")
    loans = economics.get("loans")
    result = {"version": "assembler-utilization-sample-v1", "tick": facts.get("tick"),
              "scope": "survey_assemblers", "basis": "instantaneous_status_sample",
              "assemblers": None, "known_statuses": None, "status_counts": None,
              "working_sample_share": None,
              "ready_loans": None if loans is None else sum(bool(ready_reason(l)) for l in loans)}
    if not isinstance(machines, list):
        return result
    assemblers = [m for m in machines if m.get("name") in
                  {"assembling-machine-1", "assembling-machine-2", "assembling-machine-3"}]
    counts = Counter(m["status"] for m in assemblers if isinstance(m.get("status"), str))
    known = sum(counts.values())
    result.update(assemblers=len(assemblers), known_statuses=known, status_counts=dict(counts),
                  working_sample_share=counts["working"] / known if known else None)
    return result
