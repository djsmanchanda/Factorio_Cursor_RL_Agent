# Path: training/laya_guided_policy.py
# Purpose: Doc-guided policy until a trained Laya checkpoint exists: weight options by the preferences of the rules Laya sees, keep an exploration floor, and record why.

"""Guided policy.

Behavior comes from the documents, not this code: each soft rule in
``docs/rl/laya_mission_guidelines.json`` (quoting
``docs/rl/Laya_Strategy_Guidelines.md``) may carry ``prefer`` entries::

    {"when": {"need": "stock:*", "family": ["assemble"], "in_bottleneck": true}, "weight": 2.5}

Only rules present in the decision state's ``guidelines`` apply, so the
policy acts on exactly what Laya is shown. Weights multiply. An optional
``priority_over`` condition sets a floor of the declared multiplier times
the strongest matching ordinary option after all rules. A uniform
exploration floor keeps every legal option possible.  The full distribution,
matched rules and features of every option are returned for the journal and
later fine-tuning.
"""

from __future__ import annotations

import json
import random
from fnmatch import fnmatch
from collections.abc import Mapping
from pathlib import Path

from training.laya_research import research_decision_features

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "docs/rl/laya_mission_guidelines.json"
GUIDED_MODEL = {"model_id": "laya-guided-prior-v1", "model_hash": "sha256:" + "0" * 64}
LEGACY_ENCODER_VERSION = "legacy-v2"
SCIENCE_ENCODER_VERSION = "science-v3"
_SUPPLY_FAMILIES = ("produce", "production_service")
_SCIENCE_SUPPLY_FAMILIES = _SUPPLY_FAMILIES + ("starter", "foundation", "extend")

# Exact Factorio 2.1 science-pack crafting prerequisites (supplementing live
# prerequisite_for facts before a top-level pack fails on material_shortage).
_SCIENCE_PACK_PREREQS: dict[str, tuple[str, ...]] = {
    "automation-science-pack": ("iron-gear-wheel",),
    "logistic-science-pack": ("inserter", "transport-belt"),
    "chemical-science-pack": ("advanced-circuit", "engine-unit", "sulfur"),
    "production-science-pack": ("electric-furnace", "productivity-module", "rail"),
}
_INTERMEDIATE_PREREQS: dict[str, tuple[str, ...]] = {
    "engine-unit": ("pipe", "iron-gear-wheel", "steel-plate"),
    "electric-furnace": ("advanced-circuit", "steel-plate", "stone-brick"),
    "productivity-module": ("advanced-circuit", "electronic-circuit"),
    "rail": ("iron-stick", "steel-plate"),
    "inserter": ("electronic-circuit", "iron-gear-wheel"),
    "transport-belt": ("iron-gear-wheel",),
}


def _transitive_prereqs(item: str) -> set[str]:
    found: set[str] = set()
    stack = list(_SCIENCE_PACK_PREREQS.get(item, ())) + list(_INTERMEDIATE_PREREQS.get(item, ()))
    while stack:
        dep = stack.pop()
        if dep in found:
            continue
        found.add(dep)
        stack.extend(_INTERMEDIATE_PREREQS.get(dep, ()))
    return found


def load_preferences(path: Path = CATALOG) -> dict[str, list[dict]]:
    catalog = json.loads(path.read_text())
    return {r["rule_id"]: r["prefer"] for r in catalog["rules"] if r.get("prefer")}


def _any_known(values) -> bool | None:
    unknown = False
    for value in values:
        if value is True:
            return True
        unknown |= value is None
    return None if unknown else False


def _owner_input_shortage(project: Mapping, stock: Mapping, item: str) -> bool | None:
    """Compare a live owner's bill and holds with the surveyed network stock."""
    if (project.get("state") not in {"ready", "supply_wait"} or stock.get("scope") != "logistic_networks"
            or not isinstance(stock.get("network"), Mapping)):
        return None
    bill, own, missing = (project.get(key) for key in ("required", "reserved", "missing"))
    reserved = stock.get("reserved")
    if not all(isinstance(part, Mapping) for part in (bill, reserved, own, missing)):
        return None
    required = bill.get(item)
    if type(required) is not int or required <= 0:
        return None
    total = stock["network"].get(item, 0)
    held, all_held, short = own.get(item, 0), reserved.get(item, 0), missing.get(item, 0)
    if any(type(count) is not int or count < 0 for count in (total, held, all_held, short)):
        return None
    if not held <= min(required, all_held) or held + short != required:
        return None
    # Unclaimed stock is potential supply. Only the owner's funded reservation
    # establishes coverage, and inconsistent stock/holds leave coverage unknown.
    if all_held > total:
        return None
    if total - all_held + held < required:
        return True
    return False if held == required else None


def _science_prerequisites(goal_items, options, economics) -> dict[str, dict[str, bool | None]]:
    """Locate funded or short ingredients along a science goal's observed owner bills."""
    goals = _SCIENCE_PACK_PREREQS.keys() & goal_items
    if not goals:
        return {}
    options_by_item: dict[str, list] = {}
    for option in options:
        item = option.get("product")
        if option["family"] in _SCIENCE_SUPPLY_FAMILIES and item:
            options_by_item.setdefault(item, []).append(option)
    stock = economics.get("stock") or {}
    projects_by_item: dict[str, dict] = {}
    projects = economics.get("projects")
    projects = projects if isinstance(projects, Mapping) else {}
    complete = all(isinstance(project, Mapping) for project in projects.values())
    for owner, project in projects.items():
        if isinstance(project, Mapping) and project.get("active") is True and isinstance(project.get("target_item"), str):
            projects_by_item.setdefault(project["target_item"], {})[owner] = project

    def project_for(item: str) -> Mapping:
        projects = projects_by_item.get(item, {})
        owners = {(option.get("operation_preview") or {}).get("reservation_owner") or option.get("bill_owner")
                  for option in options_by_item.get(item, ())} - {None}
        if len(owners) == 1:
            return projects.get(next(iter(owners)), {})
        if not owners and complete and len(projects) == 1:
            return next(iter(projects.values()))
        return {}

    results: dict[str, dict[str, bool | None]] = {}
    for pack in goals:
        explicit = {item for item, choices in options_by_item.items()
                    if any(pack in ((opt.get("features") or {}).get("prerequisite_for") or ()) for opt in choices)}
        demand: dict[str, bool | None] = {pack: True}
        pending = {pack}
        while pending:
            item = pending.pop()
            project = project_for(item)
            children = set(_SCIENCE_PACK_PREREQS.get(item, ())) | set(_INTERMEDIATE_PREREQS.get(item, ()))
            bill = project.get("required")
            if isinstance(bill, Mapping):
                # Actual owner bills may charge ingredients absent from the old
                # recipe table, including those in a funded preparation step.
                children.update(bill)
            if item == pack:
                children |= explicit
            for child in children - {item, pack}:
                short = _owner_input_shortage(project, stock, child)
                # An uncertain upstream demand cannot confirm a deeper shortage.
                if short is True and demand[item] is None:
                    short = None
                before = demand.get(child, False)
                merged = _any_known((before, short))
                demand[child] = merged
                if merged is not before:
                    pending.add(child)
        results[pack] = {item: demand.get(item) for item in
                         (_transitive_prereqs(pack) | (demand.keys() - {pack})) & options_by_item.keys()}
    return results


def option_features(state: Mapping, menu: Mapping, *, encoder_version: str = LEGACY_ENCODER_VERSION) -> dict[str, dict]:
    """Facts a rule can condition on, per option."""
    if encoder_version not in (LEGACY_ENCODER_VERSION, SCIENCE_ENCODER_VERSION):
        raise ValueError(f"unsupported encoder version: {encoder_version!r}")
    corrected = encoder_version == SCIENCE_ENCODER_VERSION
    digest = state.get("observation_digest") or {}
    status = digest.get("factory_status") or {}
    chains = [chain.split(" <- ") for chain in status.get("bottleneck") or []]
    in_chain = {link.split(":")[0] for chain in chains for link in chain}
    deepest = {chain[-1].split(":")[0] for chain in chains if chain}
    # Items the phase goals need (goal rate > 0), as opposed to stock-chain-only items.
    goal_items = {row["item"] for row in status.get("needs") or [] if row.get("goal", row.get("required") or 0) > 0}
    phase = digest.get("mission_phase")
    economics = digest.get("mall_economics") or {}
    projects = economics.get("projects")
    # A submitted project may already be consuming its reservation. Only an
    # observed shortfall on a waiting goal project supports this preference.
    owned_goal_supply = {
        item for project in (projects.values() if isinstance(projects, Mapping) else ())
        if isinstance(project, Mapping) and project.get("active") is True
        and project.get("state") == "supply_wait" and project.get("target_item") in goal_items
        and isinstance(project.get("missing"), Mapping)
        for item, missing in project["missing"].items() if type(missing) is int and missing > 0
    }
    conditions = {n["need_id"]: n.get("condition") for n in menu.get("needs") or ()}
    others = any(o["family"] != "wait" for o in menu["options"])
    # Accessible stock: provider/storage items minus what pending ghosts already reserve.
    world = (state.get("observation_digest") or {}).get("saved_world") or {}
    stock: dict[str, int] = {}
    for network, items in (world.get("provider_stock") or {}).items():
        reserved = (world.get("reserved_stock") or {}).get(network, {})
        for name, count in items.items():
            stock[name] = stock.get(name, 0) + max(0, int(count) - int(reserved.get(name, 0)))
    def is_goal(option: Mapping) -> bool:
        need = option.get("need_id", "wait")
        return (need.split(":", 1)[1] if ":" in need else None) in goal_items

    goal_builds = [o for o in menu["options"] if o["family"] != "wait" and is_goal(o)]
    goal_options = bool(goal_builds)

    def spend(option: Mapping) -> dict[str, int]:
        """What a build takes from the network: its bill plus what its requester chests will pull in."""
        total = dict(option.get("bill") or {})
        for name, count in (option.get("draws") or {}).items():
            total[name] = total.get(name, 0) + count
        return total

    def starves_goal(option: Mapping) -> bool:
        """What it takes leaves too little of some item for every legal goal build to still be affordable."""
        bill = spend(option)
        if not goal_builds or is_goal(option) or not bill:
            return False
        left = {name: stock.get(name, 0) - count for name, count in bill.items()}
        return all(any(left.get(name, stock.get(name, 0)) < count for name, count in (g.get("bill") or {}).items())
                   for g in goal_builds)

    # Items being made now (measured > 0); an input neither made nor stocked would leave a requester waiting.
    made = {row["item"] for row in status.get("needs") or [] if (row.get("measured") or 0) > 0}
    # Science-pack production counts (when research telemetry is present) and
    # menu-level prerequisite relationships so rules can prefer unmet leaf
    # prerequisites over top-level science packs and balance missing packs.
    research = digest.get("research") or {}
    if corrected:
        produced_science = research_decision_features(research)["produced"]
        science_prereqs = _science_prerequisites(goal_items, menu["options"], economics)
    else:
        research_prev = (research.get("objective") or {}).get("previous") or {}
        produced_science = research_prev.get("produced") or {}
        science_prereqs = {}
    any_science_produced = any(
        ((produced_science.get(pack) or 0) if corrected else int(produced_science.get(pack) or 0)) > 0 or pack in made
        for pack in _SCIENCE_PACK_PREREQS
    )
    goal_prereq_map: dict[str, set[str]] = {}
    prereq_to_goals: dict[str, set[str]] = {}
    if not corrected:
        menu_produce_items = {
            o.get("product") for o in menu["options"] if o.get("family") in _SUPPLY_FAMILIES and o.get("product")
        }
        for option in menu["options"]:
            if option.get("family") not in _SUPPLY_FAMILIES:
                continue
            prod = option.get("product")
            if not prod:
                continue
            if prod in goal_items and prod in _SCIENCE_PACK_PREREQS:
                unmet_deps = {dep for dep in _transitive_prereqs(prod) if dep in menu_produce_items and dep not in made}
                if unmet_deps:
                    goal_prereq_map.setdefault(prod, set()).update(unmet_deps)
                    for dep in unmet_deps:
                        prereq_to_goals.setdefault(dep, set()).add(prod)
            for parent in (option.get("features") or {}).get("prerequisite_for") or ():
                if parent in goal_items and parent in _SCIENCE_PACK_PREREQS and prod not in made:
                    goal_prereq_map.setdefault(parent, set()).add(prod)
                    prereq_to_goals.setdefault(prod, set()).add(parent)

    def missing_from_sample(pack: str) -> bool | None:
        count = produced_science.get(pack)
        if pack in made or (count is not None and count > 0):
            return False
        if count is None or (not any_science_produced and None in produced_science.values()):
            return None
        return any_science_produced and count == 0

    def serves_missing_pack(pack: str, shortage: bool | None) -> bool | None:
        absent = missing_from_sample(pack)
        if shortage is False or absent is False:
            return False
        return absent if shortage is True else None

    def _is_missing_science(product: str | None, family: str) -> bool | None:
        if corrected:
            if family not in _SCIENCE_SUPPLY_FAMILIES or not product:
                return False
            if product in _SCIENCE_PACK_PREREQS:
                return missing_from_sample(product)
            return _any_known(serves_missing_pack(pack, deps[product])
                              for pack, deps in science_prereqs.items() if product in deps)
        if not any_science_produced or family not in _SUPPLY_FAMILIES or not product:
            return False
        if product in _SCIENCE_PACK_PREREQS:
            return int(produced_science.get(product) or 0) == 0 and product not in made
        served_packs = prereq_to_goals.get(product, set()) & set(_SCIENCE_PACK_PREREQS)
        return any(int(produced_science.get(pack) or 0) == 0 and pack not in made for pack in served_packs)

    features = {}
    for option in menu["options"]:
        need = option.get("need_id", "wait")
        item = need.split(":", 1)[1] if ":" in need else None
        product = option.get("product")
        is_produce = option["family"] in _SUPPLY_FAMILIES
        if corrected and option["family"] in _SCIENCE_SUPPLY_FAMILIES and product:
            is_prereq = _any_known(deps[product] for deps in science_prereqs.values() if product in deps)
            has_prereq = _any_known(science_prereqs.get(product, {}).values())
        else:
            is_prereq = bool(is_produce and product and product in prereq_to_goals)
            has_prereq = bool(is_produce and product and product in goal_prereq_map)
        features[option["option_id"]] = {
            "need": need, "family": option["family"], "power": option.get("power"), "product": product,
            "condition": conditions.get(need), "phase": phase, "in_bottleneck": item in in_chain,
            "deepest_bottleneck": item in deepest, "others_available": others,
            "goal_need": item in goal_items, "goal_options_available": goal_options,
            "unmet_prerequisite_of_goal": is_prereq,
            "goal_has_unmet_prereq": has_prereq,
            "missing_science_pack": _is_missing_science(product, option["family"]),
            "owned_goal_supply": option["family"] == "produce" and option.get("product") in owned_goal_supply,
            "starves_goal": starves_goal(option),
            # Retargets of an existing mall slot (training/laya_mall_slots.py): what giving the slot away costs.
            "slot_free": bool(option.get("slot")) and (option["slot"]["idle"] or option["slot"]["stocked"]),
            "slot_permanent": bool(option.get("slot")) and option["slot"]["permanent"],
            "slot_from_goal": bool(option.get("slot")) and option["slot"]["from_goal"],
            "slot_recent": bool(option.get("slot")) and option["slot"].get("recent", False),
            # Lines: the nearest free site to the item block's anchor (training/laya_lines.next_slot).
            "next_slot": bool(option.get("next_slot")),
            # A side build that would leave less than the unbuilt goal starters need (menu["goal_reserve"]).
            "dips_goal_reserve": not is_goal(option) and any(
                stock.get(name, 0) - count < (menu.get("goal_reserve") or {}).get(name, 0)
                for name, count in spend(option).items() if name in (menu.get("goal_reserve") or {})),
            "stock_target": item in set(status.get("stock_targets") or []),
            # A bill that would use more than half of what is left of any item spends scarce stock.
            "inputs_missing": any(stock.get(name, 0) == 0 and name not in made for name in (option.get("draws") or {})),
            "scarce": any(count > 0.5 * stock.get(name, 0) for name, count in spend(option).items()),
            "bill_items": sum((option.get("bill") or {}).values())}
        dependency = (state.get('observation_digest', {}).get('dependency_context') or {}).get(option['option_id'])
        if dependency is not None:
            features[option['option_id']].update(
                blocks_other_builds=dependency['blocks_other_builds'] > 0,
                unbacked_inputs=bool(dependency['unbacked_inputs']),
                available_input_crafts=dependency['available_input_crafts'])
        outcomes=state.get('observation_digest',{}).get('action_outcomes')
        if outcomes is not None:
            previous=[h for h in outcomes if h.get('product')==option.get('product') and h.get('family')==option['family']]
            features[option['option_id']]['repeat_without_output']=bool(previous and not previous[-1].get('produced',{}).get(option.get('product'),0))
    # Options may carry their own facts (deterministic operations: plate_stage, last_code, constructing).
    for option in menu["options"]:
        features[option["option_id"]].update(option.get("features") or {})
    return features


def matches(when: Mapping, features: Mapping) -> bool:
    for key, expected in when.items():
        value = features.get(key)
        if key == "need":
            patterns = expected if isinstance(expected, list) else [expected]
            if not any(fnmatch(value or "", p) for p in patterns):
                return False
        elif isinstance(expected, dict) and "not" in expected:  # {"not": [...]}: any value except these
            if value in expected["not"]:
                return False
        elif isinstance(expected, list):
            if value not in expected:
                return False
        elif value != expected:
            return False
    return True


class GuidedPolicy:
    """Sample options in proportion to doc-rule weights, with an exploration floor."""

    authority = "guided_exploration"
    model_ref = GUIDED_MODEL

    def __init__(
        self,
        seed: int,
        epsilon: float = 0.15,
        preferences: Mapping[str, list] | None = None,
        beta: float = 1.0,
        encoder_version: str = LEGACY_ENCODER_VERSION,
    ) -> None:
        if not 0 <= epsilon <= 1:
            raise ValueError("epsilon must be in [0, 1]")
        if isinstance(beta, bool) or not isinstance(beta, (int, float)) or beta <= 0:
            raise ValueError("beta must be > 0")
        if encoder_version not in (LEGACY_ENCODER_VERSION, SCIENCE_ENCODER_VERSION):
            raise ValueError(f"unsupported encoder version: {encoder_version!r}")
        self.rng = random.Random(seed)
        self.epsilon = epsilon
        self.beta = float(beta)
        self.encoder_version = encoder_version
        self.preferences = dict(preferences) if preferences is not None else load_preferences()

    def distribution(self, state: Mapping, menu: Mapping) -> list[dict]:
        seen = {g["rule_id"] for g in state.get("guidelines", [])}
        active = {rule: prefs for rule, prefs in self.preferences.items() if rule in seen}
        features = option_features(state, menu, encoder_version=self.encoder_version)
        rows = []
        priorities = {}
        for option in menu["options"]:
            f = features[option["option_id"]]
            weight, hits = 1.0, []
            for rule, prefs in active.items():
                for pref in prefs:
                    if matches(pref["when"], f):
                        weight *= float(pref["weight"])
                        hits.append(rule)
                        if "priority_over" in pref:
                            priorities[option["option_id"]] = pref
            rows.append({"option_id": option["option_id"], "need_id": f["need"], "weight": weight,
                         "rules": hits, "features": f})
        # Compare against ordinary options only, after all multiplicative
        # rules. Equally urgent peers never ratchet up one another's scores.
        # A row marked ``priority_floor_suppressed`` (ops_priority_respects_unchanged_failure: its
        # last attempt failed unchanged) keeps its penalized weight and sets no peer floor.
        if priorities:
            ordinary = [row for row in rows if row["option_id"] not in priorities
                        and not row["features"].get("priority_floor_suppressed")]
            for row in rows:
                if row["features"].get("priority_floor_suppressed"):
                    continue
                if pref := priorities.get(row["option_id"]):
                    best = max((peer["weight"] for peer in ordinary
                                if matches(pref["priority_over"], peer["features"])), default=1.0)
                    row["weight"] = max(row["weight"], best * float(pref["weight"]))
        scaled = [r["weight"] ** self.beta for r in rows] if self.beta != 1.0 else [r["weight"] for r in rows]
        total = sum(scaled)
        for row, eff in zip(rows, scaled):
            row["probability"] = (1 - self.epsilon) * eff / total + self.epsilon / len(rows)
        return rows

    def choose(self, state: Mapping, menu: Mapping) -> dict:
        rows = self.distribution(state, menu)
        pick = self.rng.choices(rows, weights=[r["probability"] for r in rows])[0]
        return {"need_id": pick["need_id"], "option_id": pick["option_id"], "probability": pick["probability"],
                "rules": pick["rules"], "distribution": rows}
