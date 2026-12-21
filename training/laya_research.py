# Path: training/laya_research.py | Purpose: Versioned earned research acceptance and measured science-demand curriculum.
from __future__ import annotations
import copy
import math
from collections import Counter, defaultdict
from collections.abc import Mapping

from training.laya_science_rates import update_science_rates

VERSION = "laya-research-consumption-v1"
DECISION_SAMPLE_VERSION = "laya-research-decision-sample-v1"
SCIENCE_PACKS = ("automation-science-pack", "logistic-science-pack",
                 "chemical-science-pack", "production-science-pack")
SUPPORT = ("iron-plate", "copper-plate", "steel-plate", "electronic-circuit", "advanced-circuit", "plastic-bar")


def _observed_count(value):
    return value if type(value) in (int, float) and math.isfinite(value) and value >= 0 else None


def _positive_production(facts, item):
    production = facts.get("production") if isinstance(facts, Mapping) else None
    if not isinstance(production, Mapping):
        return False
    value = production.get(item)
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def _scoped_observation(observation):
    return (observation.get("available") is True
            and (observation.get("surface"), observation.get("force")) == ("nauvis", "player")
            and type(observation.get("tick")) is int)


def decision_research_sample(observation: Mapping, facts: Mapping, objective: ResearchObjective) -> dict | None:
    """Journal the decision's scoped cumulative counters alongside its native lab report."""
    if (not _scoped_observation(observation) or observation["tick"] != facts.get("tick")
            or (facts.get("surface"), facts.get("force")) != ("nauvis", "player") or not facts.get("mods")):
        return None
    previous = objective.state.get("previous") or {}
    # The earned-supply sampler proves that no observed alternate machine consumes these packs.
    current = objective.state.get("available") is True and previous.get("tick") == observation["tick"]
    validated = (previous.get("consumed") or {}) if current else {}
    now = facts.get("consumption") or {}
    consumed = {pack: count for pack, count in validated.items() if now.get(pack) == count}
    counters = {"produced": facts.get("production"), "consumed": consumed}
    return {"version": DECISION_SAMPLE_VERSION, "tick": observation["tick"],
            **{key: {pack: count for pack in SCIENCE_PACKS
                     if (count := _observed_count(counts.get(pack))) is not None}
               for key, counts in counters.items() if isinstance(counts, Mapping)}}


def research_decision_features(research: Mapping) -> dict:
    """Read native lab values and separately scoped counters, with None for unsampled fields."""
    observation = research.get("observation")
    available = isinstance(observation, Mapping) and _scoped_observation(observation)
    labs = observation.get("labs", {}) if available else {}
    labs = labs if isinstance(labs, Mapping) else {}
    sample = research.get("feature_sample")
    if (not available or not isinstance(sample, Mapping) or sample.get("version") != DECISION_SAMPLE_VERSION
            or sample.get("tick") != observation["tick"]):
        sample = {}
    inventory = labs.get("input_inventory")
    # Native lab inventory is a complete sparse census. Counter maps only contain sampled items.
    inventory_known = isinstance(inventory, Mapping) and all(
        type(count) is int and count >= 0 for count in inventory.values())
    result = {"lab_inventory": {pack: inventory.get(pack, 0) if inventory_known else None for pack in SCIENCE_PACKS},
              "labs": _observed_count(labs.get("total")), "working_labs": _observed_count(labs.get("working"))}
    for key in ("produced", "consumed"):
        counts = sample.get(key)
        result[key] = {pack: _observed_count(counts.get(pack)) if isinstance(counts, Mapping) else None
                       for pack in SCIENCE_PACKS}
    return result


def _stock(facts):
    total = {}
    for network in (facts.get("networks") or {}).values():
        for item, count in network.get("items", {}).items():
            total[item] = total.get(item, 0) + count
    return total


def _sample(observation, facts):
    if (not observation.get("available") or observation["tick"] != facts["tick"]
            or (facts.get("surface"), facts.get("force")) != ("nauvis", "player") or not facts.get("mods")):
        raise ValueError("fresh scoped research evidence unavailable")
    tech = observation["technology"]
    packs = tech["science_packs"]
    if facts.get("infrastructure_counts", {}).get("recycler", 0):
        raise ValueError("non-lab science consumption cannot be excluded")
    # Do not attribute pack statistics to labs if another installed machine
    # can consume the same packs. The complete live recipe catalog supplies this proof.
    recipes = facts.get("recipe_observations")
    if not isinstance(recipes, dict) or not recipes:
        raise ValueError("complete consumption recipe catalog unavailable")
    for recipe in recipes.values():
        if recipe.get("enabled") and any(i.get("name") in packs for i in recipe.get("ingredients", [])):
            if any(facts.get("infrastructure_counts", {}).get(m, 0) for m in recipe.get("machine_speeds", {})):
                raise ValueError("alternate pack consumer present")
    produced = {p: facts["production"][p] for p in packs}
    consumed = {p: facts["consumption"][p] for p in packs}
    if any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in [*produced.values(), *consumed.values()]):
        raise ValueError("pack statistics unavailable")
    return {"tick": facts["tick"], "mods": facts["mods"], "packs": packs,
            "produced": produced, "consumed": consumed, "stock": _stock(facts),
            "lab_inventory": dict(observation["labs"]["input_inventory"]),
            "level": tech.get("current_level"), "canonical": tech["canonical_name"],
            "current": observation.get("current"), "progress": observation["progress"],
            "completed": tech["target_completed"], "units": tech.get("research_unit_count"),
            "labs": observation["labs"]["total"]}


class ResearchObjective:
    def __init__(self, requested="mining-productivity-4", *, progressive=True, sustain_ticks=18000, state=None,
                 one_per_second=False):
        if type(sustain_ticks) is not int or sustain_ticks < 300:
            raise ValueError("research sustain window must be >=300 ticks")
        self.state = copy.deepcopy(state) if state is not None else {
            "version": VERSION, "requested": requested, "progressive": progressive,
            "sustain_ticks": sustain_ticks, "target": 1.0 if one_per_second else 0.25, "achieved": 0.0,
            **({"one_per_second": True} if one_per_second else {}),
            "initial": None, "previous": None, "window": [], "rungs": [], "earned": False,
            "available": False, "research_units": 0.0}
        if (self.state.get("one_per_second", False) != one_per_second
                or self.state.get("version") != VERSION or self.state.get("requested") != requested
                or self.state.get("progressive") != progressive or self.state.get("sustain_ticks") != sustain_ticks):
            raise ValueError("incompatible research objective state")

    def snapshot(self):
        return copy.deepcopy(self.state)

    def brief(self):
        return copy.deepcopy({k: v for k, v in self.state.items() if k not in {"window", "previous", "initial", "sps_samples"}})

    def targets(self, observation):
        return {p: self.state["target"] * coefficient
                for p, coefficient in observation.get("technology", {}).get("science_packs", {}).items()}

    def observe(self, observation, facts, *, service_ok=False, clean=True):
        s = self.state
        s["advanced"] = False
        s["progressed"] = False
        try:
            sample = _sample(observation, facts)
            initial, previous = s["initial"], s["previous"]
            if initial is None:
                s["initial"] = initial = sample
                s["ineligible_start"] = sample["completed"]
            if any(sample[k] != initial[k] for k in ("mods", "packs", "canonical")):
                raise ValueError("research provenance changed")
            if previous:
                if (sample["tick"] < previous["tick"] or any(sample[part][p] < previous[part][p]
                        for part in ("produced", "consumed") for p in sample["packs"])):
                    raise ValueError("research tick/counter regressed")
                if sample["tick"] == previous["tick"]:
                    return self.snapshot()
                before, now = previous["level"], sample["level"]
                if before is not None and now is not None and now < before:
                    raise ValueError("research level regressed")
                units = 0.0
                if (not previous["completed"] and previous["current"] == sample["canonical"]
                        and previous["units"]):
                    if before == now:
                        end = 1.0 if sample["completed"] else sample["progress"] if sample["current"] == sample["canonical"] else previous["progress"]
                        units = max(0, end - previous["progress"]) * previous["units"]
                    elif before is not None and now == before + 1:
                        units = (1 - previous["progress"]) * previous["units"]
                        if not sample["completed"] and sample["current"] == sample["canonical"] and sample["units"]:
                            units += sample["progress"] * sample["units"]
                s["research_units"] += units
                s["progressed"] = units > 0
            s["previous"] = sample
            s["available"] = True
            s["reason"] = "observing"
            update_science_rates(s, sample)
            earned_supply = all(sample[part][p] > initial[part][p]
                                for part in ("produced", "consumed") for p in sample["packs"])
            s["earned"] = bool(not s["ineligible_start"] and sample["completed"] and sample["labs"] > 0
                               and sample["tick"] > initial["tick"] and earned_supply and s["research_units"] > 0)
            if s["earned"]:
                s["reason"] = "requested_level_completed_with_earned_supply"
                return self.snapshot()
            window = s["window"]
            if not service_ok or not clean or not sample["labs"] or s["ineligible_start"]:
                window.clear()
                return self.snapshot()
            if window:
                base = window[0]["sample"]
                if (any(sample["stock"].get(p, 0) < base["stock"].get(p, 0) for p in (*SUPPORT, *sample["packs"]))
                        or any(sample["lab_inventory"].get(p, 0) < base["lab_inventory"].get(p, 0) for p in sample["packs"])):
                    window.clear()
            window.append({"sample": sample, "units": s["research_units"]})
            while len(window) > 1 and sample["tick"] - window[1]["sample"]["tick"] >= s["sustain_ticks"]:
                window.pop(0)
            base = window[0]["sample"]
            seconds = (sample["tick"] - base["tick"]) / 60
            if seconds * 60 < s["sustain_ticks"]:
                return self.snapshot()
            rates = {part: {p: (sample[part][p] - base[part][p]) / seconds for p in sample["packs"]}
                     for part in ("produced", "consumed")}
            delivered = {p: rates["consumed"][p] + (sample["lab_inventory"].get(p, 0) - base["lab_inventory"].get(p, 0)) / seconds
                         for p in sample["packs"]}
            units_rate = (s["research_units"] - window[0]["units"]) / seconds
            s["rates"] = {**rates, "delivered_to_labs": delivered, "research_units": units_rate}
            target = s["target"]
            if (units_rate + 1e-9 >= target and all(rates[k][p] + 1e-9 >= target * amount
                    for k in rates for p, amount in sample["packs"].items())
                    and all(delivered[p] + 1e-9 >= target * amount for p, amount in sample["packs"].items())):
                s["achieved"] = max(s["achieved"], target)
                if not s["rungs"] or s["rungs"][-1]["rate"] != target:
                    s["rungs"].append({"rate": target, "start_tick": base["tick"], "tick": sample["tick"]})
                if s["progressive"]:
                    s["target"] *= 2
                    s["advanced"] = True
                    window.clear()
            return self.snapshot()
        except (KeyError, TypeError, ValueError) as error:
            s.update(available=False, earned=False, reason=str(error), window=[], sps_samples=[], science_sps=None)
            return self.snapshot()


_LAB_UNAVAILABLE = {"no_power", "not_plugged_in_electric_network", "disabled_by_control_behavior",
                    "disabled_by_script", "disabled"}
_PACK_SUPPLY_FAMILIES = {"produce", "scale_production", "production_service", "mall_slot",
                         "resume_mall_cell", "raise_stock_gate", "grow", "starter", "foundation", "extend", "steel"}


def _lab_capacity(observation: Mapping, total: int, working: int, target: float,
                  normal_labs: int | None) -> dict:
    counts = observation["labs"].get("status_counts")
    blocked = (sum(counts.get(status, 0) for status in _LAB_UNAVAILABLE)
               if isinstance(counts, Mapping) else None)
    spec = observation.get("capacity")
    nominal = (total * 60 * spec["lab_speed"] * (1 + spec["speed_bonus"]) / spec["unit_energy"]
               if spec else None)
    if total and not working and blocked == total:
        state = "unavailable"
    elif normal_labs == total and nominal is not None and nominal < target:
        state = "nominal_below_target"
    elif working:
        state = "working"
    else:
        state = "usable_capacity_unknown"
    return {"state": state, "nominal_units_per_s_at_normal_lab_speed": nominal, "target_units_per_s": target,
            "observed_unavailable_labs": blocked, "total": total, "working": working}


def _first_craft(item: str, facts: Mapping, stock: Mapping) -> tuple[str, list[dict]]:
    """Check one recipe against the surveyed provider pool and the shared operations catalog."""
    from planners.recipe_data import LINE_RECIPES
    catalog = facts.get("recipe_observations") or {}
    recipe = catalog.get(item)
    if not recipe:
        return "recipe_unknown", []
    if recipe.get("enabled") is not True:
        return "recipe_disabled" if recipe.get("enabled") is False else "recipe_unknown", []
    if item not in LINE_RECIPES:
        return "operation_unsupported", []
    if not isinstance(recipe.get("ingredients"), list):
        return "inputs_unknown", []
    missing = []
    for part in recipe["ingredients"]:
        name, kind, amount = part.get("name"), part.get("type"), _observed_count(part.get("amount"))
        if not name or kind not in {"item", "fluid"} or not amount:
            return "inputs_unknown", []
        have = stock.get(name, 0) if kind == "item" else None
        if have is None or have < amount:
            missing.append({"item": name, "type": kind, "required_for_one_craft": amount,
                            "observed_provider_stock": have})
    return ("inputs_missing_or_unverified" if missing else "ready"), missing


def research_supply_deficits(observation: Mapping, facts: Mapping, objective: ResearchObjective,
                             measurement: Mapping | None) -> tuple[dict, dict]:
    """Describe an idle research target and propose supply requests from the existing survey."""
    from training.laya_factory_status import accessible_stock

    report = {"version": "laya-research-supply-deficit-v1", "tick": facts.get("tick"),
              "state": "telemetry_unknown", "packs": {}}
    requests = {}
    if (not _scoped_observation(observation) or observation["tick"] != facts.get("tick")
            or (facts.get("surface"), facts.get("force")) != ("nauvis", "player") or not facts.get("mods")):
        return report, requests
    labs, technology = observation["labs"], observation["technology"]
    total, working = _observed_count(labs.get("total")), _observed_count(labs.get("working"))
    if total is None or working is None:
        return report, requests
    normal_labs = (facts.get("infrastructure_counts") or {}).get("lab")
    report["lab_capacity"] = capacity = _lab_capacity(observation, total, working, objective.state["target"],
                                                       normal_labs)
    level = technology.get("requested_level")
    if (observation.get("current") != technology["canonical_name"]
            or (level is not None and level != technology.get("current_level"))
            or technology.get("state") != "current" or technology.get("target_completed")):
        report["state"] = "target_not_running"
        return report, requests
    if not total or working:
        report["state"] = "labs_working" if working else "no_occupied_labs"
        return report, requests

    inventory = labs.get("input_inventory")
    if not isinstance(inventory, Mapping) or any(type(count) is not int or count < 0 for count in inventory.values()):
        return report, requests
    report.update(state="idle_labs_observed", lab_report_tick=(observation.get("report_ticks") or {}).get("science"),
                  provider_stock_scope="surveyed_logistic_networks",
                  lab_accessible_provider_stock=None)
    stock = accessible_stock(facts) if isinstance(facts.get("networks"), Mapping) else None
    production = facts.get("production") or {}
    rates = (measurement or {}).get("production") or {}
    machines = facts.get("machines")
    producers = Counter(machine.get("recipe") for machine in machines) if isinstance(machines, list) else None
    targets = objective.targets(observation)
    for pack, rate_target in targets.items():
        coefficient = technology["science_packs"][pack]
        count = inventory.get(pack, 0)
        produced = _observed_count(production.get(pack))
        rate = _observed_count((rates.get(pack) or {}).get("per_second"))
        in_network = None if stock is None else stock.get(pack, 0)
        row = {"required_per_unit": coefficient, "target_per_s": rate_target,
               "lab_input_total": count, "production_count": produced, "production_per_s": rate,
               "configured_producers": None if producers is None else producers[pack],
               "provider_stock_after_ghost_reservations": in_network}
        report["packs"][pack] = row
        if count >= coefficient:
            row["deficit"] = ("lab_capacity" if capacity["state"] in {"unavailable", "nominal_below_target"}
                              else "buffered")
        elif in_network:
            row["deficit"] = "lab_capacity" if capacity["state"] == "unavailable" else "delivery_gap"
        elif produced == 0:
            row["deficit"] = "absent_production"
        elif rate is not None and rate < rate_target:
            row["deficit"] = "production_shortfall"
        else:
            row["deficit"] = "telemetry_unknown"
        if row["deficit"] not in {"absent_production", "production_shortfall"}:
            continue
        if stock is None:
            row["first_prerequisite"] = "provider_stock_unknown"
            continue
        readiness, missing = _first_craft(pack, facts, stock)
        if readiness == "ready":
            requests[pack] = {"target": max(math.ceil(coefficient), requests.get(pack, {}).get("target", 0)),
                              "standing": True}
        else:
            row.update(first_prerequisite=readiness, missing_inputs=missing)
        # Check immediate suppliers using the same observed pool. Live admission
        # still owns allocation, routing and construction funding.
        for part in missing:
            item = part["item"]
            if part["type"] != "item":
                continue
            supplier_state, supplier_missing = _first_craft(item, facts, stock)
            part["supplier_state"] = supplier_state
            if supplier_missing:
                part["supplier_missing_inputs"] = supplier_missing
            if supplier_state == "ready":
                target = math.ceil(part["required_for_one_craft"])
                if target > requests.get(item, {}).get("target", 0):
                    requests[item] = {"target": target, "standing": item in targets}
    return report, requests


def link_research_supply_options(report: dict, menu: Mapping) -> dict:
    """Refer only to supply operations that survived the normal menu compiler and filters."""
    by_product = {}
    for option in menu["options"]:
        if option["family"] in _PACK_SUPPLY_FAMILIES:
            by_product.setdefault(option["product"], []).append(option["option_id"])
    lab_options = [o["option_id"] for o in menu["options"] if o["family"] == "research_labs"]
    refusals = menu.get("research_supply_refusals", {})
    for pack, row in report["packs"].items():
        if row["deficit"] == "delivery_gap":
            row["options"] = [o for o in lab_options if o == "op.research_labs.reconcile"]
        elif row["deficit"] == "lab_capacity":
            row["options"] = lab_options
        elif row["deficit"] in {"absent_production", "production_shortfall"}:
            items = dict.fromkeys([pack, *(part["item"] for part in row.get("missing_inputs", []))])
            row["options"] = [o for item in items for o in by_product.get(item, ())]
            if blocked := {item: refusals[item] for item in items if item in refusals}:
                row["operation_prerequisites"] = blocked
        else:
            row["options"] = []
    return report


def _incremental_lab_packs(observation, results, *, crafted_rows=()):
    from planners.research_labs import valid_pack_outlet

    targets = observation["technology"]["science_packs"]
    latest = {}
    last_lab = None
    for receipt in reversed(results):
        operation = receipt.get("operation")
        params = receipt.get("params") or {}
        item = params.get("item")
        if operation == "research_labs" and last_lab is None:
            last_lab = receipt
        if operation == "scale_production" and item in targets and receipt.get("need_id") == f"science-line:{item}":
            latest.setdefault(item, receipt)
        if latest.keys() == targets.keys() and last_lab is not None:
            break

    packs = {}
    for item, receipt in latest.items():
        if receipt.get("ok") and receipt.get("code") == "producing":
            details = receipt.get("details") or {}
            outlet = (details.get("physical_outputs") or {}).get(item)
            if _observed_count(details.get("crafts")) and valid_pack_outlet(outlet):
                packs[item] = targets[item]

    owned = observation.get("owned_labs") or {}
    if not packs and crafted_rows and owned.get("state") == "unowned":
        # A failed order for more hardware does not erase an installed pack
        # row. Offer a first intake check, never treat it as a verified route.
        for item, receipt in latest.items():
            if (item in crafted_rows and receipt.get("ok") is False
                    and receipt.get("code") == "material_shortage"):
                if (last_lab and last_lab.get("code") == "research_lab_source_wait"
                        and (last_lab.get("details") or {}).get("item") == item
                        and last_lab.get("tick", 0) >= receipt.get("tick", 0)):
                    continue
                packs[item] = targets[item]
    if owned.get("grid"):
        if owned.get("reason") == "missing_lane" and packs.keys() <= set(owned["packs"]):
            return {}
        return packs
    previous_packs = ((last_lab or {}).get("params") or {}).get("packs") or {}
    if (packs.keys() < targets.keys() and owned.get("reason") == "missing_lane"
            and (last_lab or {}).get("ok") and packs.keys() <= previous_packs.keys()):
        return {}
    return packs


def dedicated_science_options(menu, board, facts, results, observation, *, measurement_only,
                              incremental_lab_feeds=False, sequential_packs=False, workfront=False,
                              supply_graph=None, science_rows=None, preserve_c6_consumer=False,
                              parallel_packs=False):
    """Expose unfinished pack chains without displacing unrelated construction choices.

    ``sequential_packs`` opens only the first unfinished pack in ``SCIENCE_PACKS`` order,
    unless ``workfront`` lets a second chain overlap a pending final row.
    """
    # A fresh C0 still needs its construction mall. Its stock and machines cannot
    # qualify as material sources for the dedicated operation.
    pack_names = set(SCIENCE_PACKS)
    scale = {o["product"]: o for o in menu["options"] if o["family"] == "scale_production"}
    preserve_consumer = preserve_c6_consumer and not _positive_production(facts, "productivity-module")
    kept = [o for o in menu["options"]
            if o.get("product") not in pack_names
            and o["family"] != "scale_production"
            and not (o["family"] in {"production_service", "resume_conversion_inputs"}
                     and o.get("product") == "productivity-module"
                     and not preserve_consumer)]
    if observation is None:
        targets = board.get("targets", {})
    elif observation.get("available"):
        targets = observation["technology"]["science_packs"]
    else:
        targets = {}
    catalog = facts.get("recipe_observations")
    eligible = [p for p in SCIENCE_PACKS if p in targets and not measurement_only and
                ((catalog.get(p) or {}).get("enabled") is True if catalog is not None
                 else (facts.get("enabled_recipes") or {}).get(p) is True)]
    # The same history is restored on exact recovery. Counts, network inventory
    # and unrelated crafts do not discharge a selected pack's construction.
    latest, latest_index = {}, {}
    commissioned = set()
    lab_block = None
    for index, result in enumerate(results):
        item = (result.get("params") or {}).get("item")
        if result.get("operation") == "scale_production" and result.get("need_id") == f"science-line:{item}":
            latest[item] = result
            latest_index[item] = index
            if incremental_lab_feeds and result.get("ok") and result.get("code") == "producing":
                commissioned.add(item)
        if result.get("operation") == "research_labs":
            lab_block = (index, (result.get("details") or {}).get("item")) if result.get("code") == "research_lab_source_wait" else None
    active = next((p for p in eligible if p in latest and not latest[p].get("ok")), None)
    remaining = [p for p in eligible if not latest.get(p, {}).get("ok")]
    if not targets or (not incremental_lab_feeds and (set(targets) - set(eligible) or remaining)):
        kept = [o for o in kept if o["family"] != "research_labs"]
    ids_needed = set()
    first_pack = eligible[0] if eligible else None
    first_pack_done = first_pack is not None and first_pack not in remaining
    if remaining and (supply_graph or (parallel_packs and first_pack_done)):
        # Each pack can advance its own physical suppliers. No pack receipt
        # can close a sibling chain or prevent its resumption.
        candidates = remaining
    elif active and workfront:
        # Keep both resumptions reachable, even if the newer one changes state.
        # Never fan out from a blocked shared precursor, bill or unknown readback.
        candidates = [p for p in remaining if p in latest]
        prior = latest[active]
        if (len(candidates) == 1 and prior.get("code") in {
                "dedicated_science_construction", "dedicated_science_first_craft"}
                and (prior.get("details") or {}).get("item") == active):
            candidates.extend([p for p in remaining if p not in latest][:1])
    elif active:
        candidates = [active]
    elif remaining:
        candidates = remaining[:1] if sequential_packs else remaining
    else:
        # A verified row keeps its outlet in the world. Offer another operation
        # when the board needs extra machines or lab readback finds a lost source.
        candidates = []
        for item in eligible:
            last = latest[item]
            installed = (last.get("details") or {}).get("machines", (last.get("params") or {}).get("machines", 1))
            wanted = scale.get(item, {}).get("params", {}).get("machines", 1)
            if wanted > installed:
                candidates.append(item)
    # A fresh preview supersedes a historical outlet failure. Keep the root
    # pack as the operation target even if a nested supplier failed the read.
    lab = next((o for o in kept if o["family"] == "research_labs"), None)
    lab_features = (lab or {}).get("features", {})
    source_wait = lab_features.get("lab_source_wait")
    if source_wait:
        lab_block = (len(results), source_wait["item"])
    elif lab_block and lab_block[1] in lab_features.get("verified_science_sources", {}):
        lab_block = None
    repair = None
    if lab_block:
        index, item = lab_block
        if item in eligible and index > latest_index.get(item, -1):
            repair = item
            if item not in candidates:
                candidates.append(item)
    for item in candidates:
        capacity = scale.get(item, {})
        previous = latest.get(item, {})
        params = {"item": item, "machines": 1, "stock_target": 1, **capacity.get("params", {})}
        if item == repair:
            params["machines"] = (previous.get("details") or {}).get("machines", 1)
        if incremental_lab_feeds and item not in commissioned:
            # Finish the first row before requesting growth. A balanced draft
            # already owns its full footprint, even before funding or ACK.
            params["machines"] = 1
            planned = ((science_rows or {}).get(item) or {}).get("planned")
            if (supply_graph and type(planned) is int and planned > 1 and previous.get("ok") is False
                    and previous.get("params") == {**params, "machines": planned}):
                params["machines"] = planned
        key = f"science-line:{item}"
        name = f"op.scale_production.dedicated.{item}.{params['machines']}"
        details = previous.get("details") or {}
        flow = details.get("flow")
        kept.append({"option_id": name, "family": "scale_production", "product": item,
                     "need_id": key, "params": params,
                     "summary": f"build or reconcile the dedicated {item} line and its physical feeds",
                     "features": {**capacity.get("features", {}), "goal_need": True,
                                  "last_code": previous.get("code", "new"),
                                  "dedicated_science_line": True},
                     **({"operation_preview": {"blocked_row": details.get("item"), "flow": flow}}
                        if flow else {})})
        if item == repair and source_wait:
            lab_features["awaiting_supply_options"] = [name]
            kept[-1]["features"]["lab_source_repair"] = source_wait["source_failure"]
        ids_needed.add(key)
    ids = {o["option_id"] for o in kept}
    needs = []
    for need in menu.get("needs", []):
        choices = [n for n in need["options"] if n in ids]
        if choices:
            needs.append({**need, "options": choices})
    needs.extend({"need_id": o["need_id"], "condition": "available", "options": [o["option_id"]]}
                 for o in kept if o["need_id"] in ids_needed)
    return {**menu, "needs": needs, "options": kept}


def first_lab_arrivals(observation, objective, seen):
    """One stall-clock signal per newly supplied pack, never consumption or earned RU."""
    current, initial = objective.state.get("previous"), objective.state.get("initial")
    if (not _scoped_observation(observation) or not objective.state.get("available") or not initial or not current
            or current["tick"] != observation["tick"] or current["tick"] <= initial["tick"]):
        return {}
    owned = observation.get("owned_labs") or {}
    # Incremental grids report repair until the other lanes exist. Missing lanes
    # alone do not invalidate the equipment and route checks on installed lanes.
    if not owned.get("grid") or not (owned.get("state") == "ready" or (
            owned.get("state") == "repair" and owned.get("reason") == "missing_lane")):
        return {}
    transport = owned.get("transport") or {}
    frontier = transport.get("frontier") or {}
    if not isinstance(frontier, Mapping):
        return {}
    tick, unit, inventory = frontier.get("tick"), frontier.get("unit"), frontier.get("inventory")
    if (type(tick) is not int or tick < current["tick"] or type(unit) is not int or unit <= 0
            or not isinstance(inventory, Mapping)):
        return {}
    arrivals = {}
    for pack in SCIENCE_PACKS:
        if (pack not in seen and pack in current["packs"] and pack in owned.get("packs", ())
                and pack in transport.get("arrived_at_frontier", ()) and not initial["lab_inventory"].get(pack)
                and current["produced"][pack] > initial["produced"][pack]
                and type(inventory.get(pack)) is int and inventory[pack] > 0):
            arrivals[pack] = {"tick": tick, "unit": unit}
    seen.update(arrivals)
    return arrivals


def dedicated_pack_commissioned(result, earlier):
    """A newly built pack row opens its first usable outlet once per episode."""
    item = (result.get("params") or {}).get("item")
    need = f"science-line:{item}"
    if (item not in SCIENCE_PACKS or result.get("need_id") != need or result.get("operation") != "scale_production"
            or not result.get("ok") or result.get("code") != "producing"
            or not _observed_count((result.get("details") or {}).get("crafts"))):
        return False
    previous = [r for r in earlier if r.get("need_id") == need and r.get("operation") == "scale_production"]
    return not any(r.get("code") == "producing" for r in previous) and any(
        r.get("code") == "dedicated_science_construction" and (r.get("details") or {}).get("item") == item
        for r in previous)


def add_dedicated_input_capacity(menu, research_board, facts, previous, acknowledged, *, require_working=False):
    """Expose an upstream row when an owned consumer repeatedly lacks its sole input."""
    from training.laya_chain_facts import _repeated_shortages
    from training.laya_factory_status import machine_rate, observed_recipes

    if (not acknowledged or not previous or (facts.get("surface"), facts.get("force")) != ("nauvis", "player")
            or type(facts.get("tick")) is not int):
        return

    def scoped(world):
        machines = []
        for machine in world.get("machines", ()):
            pos = machine.get("position")
            if isinstance(pos, Mapping):
                identity = (machine.get("recipe"), machine.get("name"), (pos.get("x"), pos.get("y")))
                if identity in acknowledged:
                    machines.append(machine)
        return {"surface": world.get("surface"), "force": world.get("force"),
                "tick": world.get("tick"), "machines": machines}

    current, prior = scoped(facts), scoped(previous)
    shortages = _repeated_shortages(current, prior)
    if not shortages:
        return
    needs = {n["item"]: n["goal_required_per_s"] for n in research_board["needs"] if n["goal_required_per_s"] > 0}
    recipes = observed_recipes(facts)
    owned = defaultdict(list)
    for machine in current["machines"]:
        owned[machine["recipe"]].append(machine["name"])
    candidates = (shortages.keys() & needs.keys() & owned.keys()) - set(SCIENCE_PACKS)
    if require_working:
        # A dry consumer with a full, unpowered or idle source needs delivery
        # or power, not more machines. Require the same producers both times.
        def working(world):
            return {(m["recipe"], m["unit_number"]) for m in world["machines"]
                    if type(m.get("unit_number")) is int and m.get("status") == "working"}

        productive = Counter(recipe for recipe, _ in working(current) & working(prior))
        candidates = {item for item in candidates if productive[item] == len(owned[item])}
    for item in sorted(candidates):
        consumers = {consumer: quantity for consumer, quantity in shortages[item].items() if consumer in needs}
        recipe = recipes.get(item)
        rates = [machine_rate(name, item, recipe) for name in owned[item]]
        if not consumers or not rates or any(rate is None or rate <= 0 for rate in rates):
            continue
        needed = needs[item]
        installed = len(rates)
        capacity = sum(rates)
        if capacity >= needed or installed >= 256:
            continue
        count = min(256, max(installed + 1, math.ceil(needed * installed / capacity - 1e-9)))
        need_id = f"science-line:{item}"
        option_id = f"op.scale_production.dedicated.{item}.{count}"
        menu["options"].append({"option_id": option_id, "family": "scale_production", "product": item,
            "need_id": need_id, "summary": f"expand dedicated {item} for its short-fed consumers",
            "params": {"item": item, "machines": count, "stock_target": max(1, math.ceil(needed * 300))},
            "features": {"goal_need": True, "in_bottleneck": True, "dedicated_science_line": True,
                         "required_per_s": needed, "capacity_per_s": capacity, "starved_consumers": consumers}})
        menu["needs"].append({"need_id": need_id, "condition": "available", "options": [option_id]})


def _bind_lab_reservation(option, owner, projects, preview, *, from_grid):
    """The ledger identifies the work. The current survey establishes readiness."""
    if not owner:
        return
    project = (projects or {}).get(owner) or {}
    if from_grid:
        option["bill_owner"] = owner
        if project.get("active") is not True or project.get("missing"):
            return
    if project.get("state") != "ready" or preview is None:
        return
    proof = preview(owner=owner, **option["params"])
    if proof is None:
        return
    if "source_wait" in proof:
        option["features"]["lab_source_wait"] = proof["source_wait"]
        return
    option["row_bill"] = proof["remaining"]
    option["features"].update(funded_ready=True, verified_science_sources=proof["verified_sources"])


def add_research_options(menu, board, observation, facts, objective, *, dedicated=False, lab_receipt=None,
                         research_board=None, incremental_lab_history=None, funded_lab_packet=None,
                         construction_projects=None, crafted_rows=(), research_committed=False):
    """Expose independent mechanics and measured capacity facts without choosing one."""
    if not observation.get("available"):
        return menu
    from planners.research_labs import LAB_PACKET_MAX, SCIENCE_GRID_PACKS, belt_lab_grid, logistic_lab_row
    from orchestrator.material_reservations import plan_material_bill
    row_plan = logistic_lab_row
    if dedicated:
        from planners.research_labs import belt_lab_row
        row_plan = belt_lab_row
    options = list(menu["options"])
    packs = observation["technology"]["science_packs"]
    current_goal = research_committed or bool(set(packs) & set(board["targets"]))
    labs = observation["labs"]["total"]
    capacity = observation.get("capacity")
    wanted = 1 if not labs else labs
    if capacity:
        wanted = max(1, math.ceil(objective.state["target"] * capacity["unit_energy"] /
                                 (60 * capacity["lab_speed"] * (1 + capacity["speed_bonus"]))))
    lab_packs = packs
    if dedicated and incremental_lab_history is not None:
        lab_packs = _incremental_lab_packs(observation, incremental_lab_history, crafted_rows=crafted_rows)
    working = observation["labs"]["working"]
    count = None
    owned = (observation.get("owned_labs") or {}) if dedicated else {}
    grid = owned.get("grid")
    owned_state = owned.get("state", "unknown")
    legacy_unowned = lab_receipt is None or lab_receipt.get("code") == "research_lab_unowned"
    first_owned_lab = dedicated and (owned_state == "unowned" or (owned_state == "unknown" and legacy_unowned))
    pending = None
    if owned_state == "pending":
        pending = owned["target_count"]
    elif owned_state == "unknown" and lab_receipt and not lab_receipt.get("ok"):
        pending = (lab_receipt.get("params") or {}).get("count")
    pending_addition = dedicated and type(pending) is int and pending > labs
    # A later scale order can replace the producing receipt for a pack.
    # Resume the persisted grid packet, never a union with those newer orders.
    pending_owner = None
    if (grid and owned_state == "pending" and incremental_lab_history is not None
            and owned.get("packs") and set(owned["packs"]) <= packs.keys() & SCIENCE_GRID_PACKS):
        lab_packs = {pack: packs[pack] for pack in owned["packs"]}
        pending_owner = owned.get("pending_owner")
    lab_supported = not dedicated or bool(lab_packs) and set(lab_packs) <= (
        SCIENCE_GRID_PACKS if grid else set(SCIENCE_PACKS)
    )
    packet_base = labs
    if dedicated:
        # Existing labs in a compatible world import establish the baseline.
        # Keep the selected addition available through any pending bill.
        if pending_addition:
            count = pending
        elif first_owned_lab or (not labs and owned_state == "unknown"):
            packet_base = owned.get("baseline_labs", labs)
            count = packet_base + 1
        elif grid and owned_state == "ready":
            committed = owned["committed"]
            # Commission one complete row before filling the reserved grid.
            columns = grid["columns"]
            proposed = columns if committed < columns else grid["rows"] * columns
            if proposed > committed:
                count = owned["target_count"] + proposed - committed
                packet_base = owned["target_count"]
        elif owned_state == "ready":
            owned_committed = owned.get("committed")
            owned_working = owned.get("working")
            owned_target = owned.get("target_count")
            if (type(owned_committed) is int and type(owned_working) is int and type(owned_target) is int
                    and owned_committed >= 0 and owned_working == owned_committed and wanted > owned_committed):
                baseline_labs = max(0, owned_target - owned_committed)
                proposed = min(256, baseline_labs + min(wanted, owned_committed + LAB_PACKET_MAX))
                if proposed > owned_target:
                    count = proposed
                    packet_base = owned_target
        elif owned_state == "unknown" and working == labs and wanted > labs:
            count = min(wanted, labs + LAB_PACKET_MAX)
    elif labs < wanted or not working:
        count = max(labs + 1, min(labs + LAB_PACKET_MAX, wanted))

    if lab_supported and count is not None and labs < 256:
        count = min(256, count)
        packet_count = max(1, min(LAB_PACKET_MAX, count - packet_base))
        if grid:
            old_count = owned.get("committed", 0)
            new_count = old_count + packet_count if not pending_addition else old_count
            new = plan_material_bill(belt_lab_grid(grid, new_count, set(owned["packs"]) | lab_packs.keys()))
            old = plan_material_bill(belt_lab_grid(grid, old_count, owned["packs"])) if old_count and not pending_addition else {}
            bill = {item: amount - old.get(item, 0) for item, amount in new.items() if amount > old.get(item, 0)}
        else:
            bill = plan_material_bill(row_plan(packet_count, lab_packs))
        features = {"goal_need": current_goal, "lab_capacity_needed": wanted}
        if first_owned_lab and crafted_rows and lab_packs.keys() & crafted_rows:
            features["first_lab_crafted_packs"] = sorted(lab_packs.keys() & crafted_rows)
        options.append({"option_id": f"op.research_labs.{count}", "family": "research_labs",
                        "need_id": "research:labs", "product": "lab",
                        "summary": f"fund and supply owned labs through {count} (currently {labs})",
                        "params": {"count": count, "packs": lab_packs},
                        ("row_bill" if dedicated else "bill"): bill,
                        "features": features})
        if pending_addition:
            receipt = lab_receipt or {}
            owner = pending_owner
            if (not owner and receipt.get("code") == "material_shortage"
                    and (receipt.get("params") or {}).get("count") == count):
                owner = (receipt.get("details") or {}).get("stage")
            _bind_lab_reservation(options[-1], owner, construction_projects, funded_lab_packet,
                                  from_grid=bool(pending_owner))
    # Repair/reconfigure existing owned packets without inventing a fresh site.
    reconcile_count = labs if owned_state == "unknown" else 0
    if owned_state in {"repair", "pending"}:
        reconcile_count = owned["target_count"]
    if reconcile_count and lab_supported and not (first_owned_lab or pending_addition):
        option = {"option_id": "op.research_labs.reconcile", "family": "research_labs", "product": "lab",
                        "need_id": "research:labs", "summary": "reconcile funded lab power and belt feeds" if dedicated else "reconcile funded lab power and pack requests",
                        "params": {"count": reconcile_count, "packs": lab_packs}, "features": {"goal_need": current_goal}}
        if dedicated and owned_state in {"pending", "repair"} and not working and labs:
            # An installed lab still needs power even when the upstream belt is empty.
            if (observation["labs"].get("status_counts") or {}).get("no_power") == labs:
                option["features"]["lab_power_missing"] = True
        if dedicated and lab_receipt and lab_receipt.get("params") == option["params"]:
            remaining = (lab_receipt.get("details") or {}).get("remaining_bridge_bill")
            attempt_tick = lab_receipt.get("tick")
            if remaining and type(attempt_tick) is int:
                option["features"].update(remaining_bridge_bill=remaining, last_attempt_tick=attempt_tick)
        if grid and owned_state == "repair" and lab_packs.keys() - set(owned["packs"]):
            installed = plan_material_bill(belt_lab_grid(grid, owned["committed"], owned["packs"]))
            proposed = plan_material_bill(
                belt_lab_grid(grid, owned["committed"], set(owned["packs"]) | lab_packs.keys())
            )
            option["row_bill"] = {item: n - installed.get(item, 0) for item, n in proposed.items()
                                  if n > installed.get(item, 0)}
        if pending_owner:
            _bind_lab_reservation(option, pending_owner, construction_projects, funded_lab_packet, from_grid=True)
        options.append(option)
    for candidate in observation.get("selection_candidates", []):
        target = candidate["technology"]
        canonical = candidate["canonical_name"]
        if observation.get("current") == canonical or canonical in observation["queue"]:
            continue
        replaces = bool(observation.get("current") or observation["queue"])
        options.append({"option_id": f"op.research_select.{target}", "family": "research_select", "product": target,
                        "need_id": "research:selection", "summary": f"select {target}" + (" replacing observed queue" if replaces else ""),
                        "params": {"technology": target, "expected_queue": observation["queue"],
                                   "expected_current": observation.get("current"), "replace_queue": replaces},
                        "features": {"goal_need": current_goal, "replaces_queue": replaces}})
    # A verified belt-fed laboratory can use additional packs while a fresh
    # controller is still measuring early phase targets on an imported factory.
    pack_capacity_board = research_board if owned_state == "ready" else None
    capacity_needs = (pack_capacity_board or board)["needs"]
    for need in capacity_needs:
        item = need["item"]
        if pack_capacity_board and item not in packs:
            continue
        present = sum(need.get("machines", {}).values())
        if not present or need.get("condition") != "under_capacity" or not need.get("machines_needed"):
            continue
        count = min(256, max(present + 1, min(need["machines_needed"].values())))
        if count <= present:
            continue
        options.append({"option_id": f"op.scale_production.{item}.{count}", "family": "scale_production", "product": item,
                        "need_id": need["need_id"], "summary": f"scale {item} capacity through {count} machines",
                        "params": {"item": item, "machines": count,
                                   "stock_target": max(1, math.ceil(need["required_per_s"] * 300))},
                        "features": {"goal_need": item in board["targets"], "in_bottleneck": True,
                                     "required_per_s": need["required_per_s"], "capacity_per_s": need["capacity_per_s"]}})
    return {**menu, "options": options}


def finite_material_progress(memory, results, transactions, production):
    """Bound manufactured progress by current owned obligations, not background output."""
    from training.laya_ops_runner import material_results, _demand_bills
    demands = []
    for result in material_results(results, transactions):
        for bill in _demand_bills(result):
            params = result.get("params") or {}
            identity = (result["operation"], params.get("recipe") or params.get("item"), bill.get("stage"))
            for item, required in bill.get("required", {}).items():
                missing = max(0, required - bill.get("available", {}).get(item, 0))
                if missing:
                    demands.append(((*identity, item), item, missing))
    for tid, tx in transactions.items():
        if not tx.get("error") and tx.get("intent_sha256"):
            for item, missing in tx.get("missing", tx.get("remaining", {})).items():
                if missing:
                    demands.append(((tid, tx["intent_sha256"], item), item, missing))
    advanced = []
    for key, item, missing in demands:
        count = production.get(item)
        if type(count) not in (int, float) or count < 0:
            continue
        previous = memory.get(key)
        if previous is None:
            memory[key] = {"baseline": count, "required": missing, "credited": 0, "item": item}
            continue
        credit = min(previous["required"], max(0, count - previous["baseline"]))
        if credit > previous["credited"]:
            previous["credited"] = credit
            advanced.append({"obligation": key, **previous})
    return advanced


def add_feed_supplements(menu, session, facts, previous, results):
    """Offer a new physical supply path, never infer one from aggregate stock."""
    from orchestrator.science_feed_capacity import feed_deficits
    from training.laya_chain_facts import _machine_identity_key, _repeated_shortages

    if (facts.get('surface'), facts.get('force')) != ('nauvis', 'player') or type(facts.get('tick')) is not int:
        return
    deficits = feed_deficits(session)
    if not deficits:
        return
    owned = session.acknowledged_science_machines()

    def scoped(world):
        return {**world, 'machines': [m for m in world.get('machines', ())
                if _machine_identity_key(m) in owned
                and m.get('status') in ('item_ingredient_shortage', 'no_ingredients')]}

    shortages = _repeated_shortages(scoped(facts), scoped(previous or {}))
    for fact in deficits:
        item, part = fact['item'], fact['ingredient']
        params = {key: fact[key] for key in ('item', 'ingredient', 'source_id')}
        last = next((r for r in reversed(results) if r['operation'] == 'science_feed_capacity'
                     and r.get('params') == params), {})
        if fact['acknowledged'] and last.get('ok'):
            # The original route has finished. Only a larger science commitment
            # can open a separate allocation review; never resubmit its geometry.
            old = (last.get('details') or {}).get('feed_capacity') or {}
            review = fact.get('review')
            if (review and last.get('code') == 'science_input_verified'
                    and old.get('source_id') == fact['source_id']
                    and type(old.get('science_output_reserved_per_s')) in (int, float)
                    and fact['science_output_reserved_per_s'] > old['science_output_reserved_per_s'] + 1e-9):
                family = 'reprice_science_feed'
                option_id, need_id = f'op.{family}.{item}.{part}', f'science-reservation:{item}:{part}'
                menu['options'].append({'option_id': option_id, 'family': family, 'product': item,
                    'params': {**params, 'binding': review['binding']}, 'need_id': need_id, 'bill': {},
                    'summary': f'check the larger {part} reservation for {item} on the existing branch',
                    'features': {'goal_need': True, 'feed_capacity': fact}})
                menu['needs'].append({'need_id': need_id, 'condition': 'available', 'options': [option_id]})
            continue
        dry = shortages.get(part, {}).get(item, 0)
        if not dry and not fact['pending']:
            continue
        option_id, need_id = f'op.science_feed_capacity.{item}.{part}', f'science-feed:{item}:{part}'
        menu['options'].append({'option_id': option_id, 'family': 'science_feed_capacity', 'product': item,
            'params': params, 'need_id': need_id, 'summary': f'supplement {part} feed to dedicated {item}',
            'features': {'goal_need': True, 'in_bottleneck': bool(dry), 'starved_machines': dry,
                         'feed_capacity': fact}})
        menu['needs'].append({'need_id': need_id, 'condition': 'available', 'options': [option_id]})
