# Path: training/laya_guided_policy.py
# Purpose: Doc-guided policy until a trained Laya checkpoint exists: weight options by the preferences of the rules Laya sees, keep an exploration floor, and record why.

"""Guided policy.

Behavior comes from the documents, not this code: each soft rule in
``docs/rl/laya_mission_guidelines.json`` (quoting
``docs/rl/Laya_Strategy_Guidelines.md``) may carry ``prefer`` entries::

    {"when": {"need": "stock:*", "family": ["assemble"], "in_bottleneck": true}, "weight": 2.5}

Only rules present in the decision state's ``guidelines`` apply, so the
policy acts on exactly what Laya is shown.  Weights multiply; a uniform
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

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "docs/rl/laya_mission_guidelines.json"
GUIDED_MODEL = {"model_id": "laya-guided-prior-v1", "model_hash": "sha256:" + "0" * 64}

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


def option_features(state: Mapping, menu: Mapping) -> dict[str, dict]:
    """Facts a rule can condition on, per option."""
    status = (state.get("observation_digest") or {}).get("factory_status") or {}
    chains = [chain.split(" <- ") for chain in status.get("bottleneck") or []]
    in_chain = {link.split(":")[0] for chain in chains for link in chain}
    deepest = {chain[-1].split(":")[0] for chain in chains if chain}
    # Items the phase goals need (goal rate > 0), as opposed to stock-chain-only items.
    goal_items = {row["item"] for row in status.get("needs") or [] if row.get("goal", row.get("required") or 0) > 0}
    phase = (state.get("observation_digest") or {}).get("mission_phase")
    projects = ((state.get("observation_digest") or {}).get("mall_economics") or {}).get("projects")
    # A submitted project may already be consuming its reservation. Only an
    # observed shortfall on a waiting goal project supports this preference.
    owned_goal_supply = {
        item for project in (projects.values() if isinstance(projects, Mapping) else ())
        if isinstance(project, Mapping) and project.get("active") is True
        and project.get("state") == "supply_wait" and project.get("target_item") in goal_items
        and isinstance(project.get("missing"), Mapping)
        for item, missing in project["missing"].items() if type(missing) is int and missing > 0
    }
    conditions = {n["need_id"]: n.get("condition") for n in menu["needs"]}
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
    research_prev = ((((state.get("observation_digest") or {}).get("research") or {}).get("objective") or {})
                     .get("previous") or {})
    produced_science = research_prev.get("produced") or {}
    any_science_produced = any(
        int(produced_science.get(pack) or 0) > 0 or pack in made for pack in _SCIENCE_PACK_PREREQS
    )
    _SUPPLY_FAMILIES = ("produce", "production_service")
    menu_produce_items = {
        o.get("product") for o in menu["options"] if o.get("family") in _SUPPLY_FAMILIES and o.get("product")
    }
    goal_prereq_map: dict[str, set[str]] = {}
    prereq_to_goals: dict[str, set[str]] = {}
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

    def _is_missing_science(product: str | None, family: str) -> bool:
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
        features[option["option_id"]] = {
            "need": need, "family": option["family"], "power": option.get("power"), "product": product,
            "condition": conditions.get(need), "phase": phase, "in_bottleneck": item in in_chain,
            "deepest_bottleneck": item in deepest, "others_available": others,
            "goal_need": item in goal_items, "goal_options_available": goal_options,
            "unmet_prerequisite_of_goal": bool(is_produce and product and product in prereq_to_goals),
            "goal_has_unmet_prereq": bool(is_produce and product and product in goal_prereq_map),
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
    ) -> None:
        if not 0 <= epsilon <= 1:
            raise ValueError("epsilon must be in [0, 1]")
        if isinstance(beta, bool) or not isinstance(beta, (int, float)) or beta <= 0:
            raise ValueError("beta must be > 0")
        self.rng = random.Random(seed)
        self.epsilon = epsilon
        self.beta = float(beta)
        self.preferences = dict(preferences) if preferences is not None else load_preferences()

    def distribution(self, state: Mapping, menu: Mapping) -> list[dict]:
        seen = {g["rule_id"] for g in state.get("guidelines", [])}
        active = {rule: prefs for rule, prefs in self.preferences.items() if rule in seen}
        features = option_features(state, menu)
        rows = []
        for option in menu["options"]:
            f = features[option["option_id"]]
            weight, hits = 1.0, []
            for rule, prefs in active.items():
                for pref in prefs:
                    if matches(pref["when"], f):
                        weight *= float(pref["weight"])
                        hits.append(rule)
            rows.append({"option_id": option["option_id"], "need_id": f["need"], "weight": weight,
                         "rules": hits, "features": f})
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
