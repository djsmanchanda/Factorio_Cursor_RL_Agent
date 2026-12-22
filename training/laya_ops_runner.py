# Path: training/laya_ops_runner.py
# Purpose: Laya's decision loop over the deterministic runtime's operations: observe, offer operations, choose by the docs, run one, record.

"""Laya over the deterministic tooling.

Each decision:

1. observe the live world and compile the status board and mission phase;
2. offer operations (training/laya_ops.py): per unmet plate its starter,
   foundation (mine + six-furnace refinery + belt) or extension; ``produce``
   for items a blocked operation reported short; waits;
3. the doc-guided policy chooses (rules in docs/rl/laya_mission_guidelines.json
   weight the options through their ``features``);
4. the operation runs; its typed result (built, coverage wait, material
   shortage) becomes the next observation.

Same ``run`` signature as training/laya_clean_runner.run, so the CLI, console,
logs, ledger and helper are shared.  Sequencing lives in the docs, not here.
"""

from __future__ import annotations

from training.laya_operation_outcome import deterministic_deferral_cause, normalize, summarize_records
from training import laya_milestone_report as milestone_report

from orchestrator import mall_inputs
from orchestrator.build_decisions import supports_production_target
from orchestrator.operation_observation import economics_observation, item_service_observation
from orchestrator.session_config import clamp_game_speed
from orchestrator.session_semantics import parse_main_behavior_overrides

import argparse
import math
import time
import dataclasses
import copy
from collections import Counter
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from training.laya_run_log import ProcessTrace

from orchestrator.laya_knowledge import load_guideline_context
from training.laya_clean_runner import (ROOT, Settings, _append, _goal_gap, _status_line, _training_record,
                                        _write_status, rolling_measurement)
from training.laya_factory_status import (LOCAL_SUPPLY_ITEMS, STATUS_BUCKETS, apply_measured_delivery,
                                          compact_status, compile_status, grid_pressure, local_production, physical_supply,
                                          steady_deficit)
from training.laya_bridge_continuation import bridge_arm_targets, bridge_waits, stranded_bridges
from training.laya_mall_slots import FLUIDS, RAW, craftable, obtainable
from training.laya_mission import PHASES, current_phase
from training.laya_research import link_research_supply_options, research_supply_deficits
from training.laya_chain_facts import (ConsumerObservation, consumer_choices,
                                      committed_chain_facts, production_service_items, record_demand_sample,
                                      shared_intermediate_candidates)
from training.laya_phase_acceptance import LayaC6Acceptance, ops_phase_reached

PLATES = {"iron-plate": "iron-ore", "copper-plate": "copper-ore", "stone-brick": "stone"}
# ops_plate_capacity_gate (default off; G1 C4 proposal 1): a plate measured below this share of its
# required rate, with stock under the stocked window, is starving -- new cells that draw it wait.
PLATE_GATE_SHARE = 0.25
# Option families that stand a NEW cell in the world; every other family reuses or serves what exists.
PLATE_GATE_NEW_CELL_FAMILIES = frozenset({"mall_slot", "steel", "production_service"})
# The tooling is already making it (a mall batch or loan in progress, a borrow queued): wait, and it is progress.
IN_PROGRESS = {"temporary_mall_batch", "production_prerequisite_deferred", "rationed_mall_borrow_deferred",
               "rotating_mall_prerequisite_handoff", "prerequisite_advanced",
               # The ore's plate system is still being built by bots (stage_extraction.PendingSystemDeferred).
               "pending_system_construction"}
# Machine statuses of a recipe waiting on a fluid ingredient (laya_factory_status's "starved" bucket).
FLUID_STARVED = ("fluid_ingredient_shortage", "no_input_fluid")
# Receipts that put something into the world (training/laya_ops.receipt); a reservation or a wait does not.
BUILT = {"producing", "submitted", "prerequisite_advanced"}
STALL_TICKS = 18000  # five game minutes without measurable progress (loan batches are slow by design)
# Game time a run may go without a new proxy phase or strict acceptance, however busy it is. Cohort 7 part a
# (96 runs, 2.1.22): the longest gap that still ended in a new milestone was 206,803 ticks (base-s78010; the C5
# runs 144,255 and 110,392); four C0 loops went 379k-405k ticks without one. 80 minutes sits between.
# Off by default (None): the 2026-10-20 review separated it from rung progress, since an arm-specific
# stop changes the opportunity to reach C5/C6. Set it only in a variant that tests it on its own.
PHASE_BUDGET_TICKS: int | None = None
# Outcomes of the deterministic ladder step: their "rung" is the first missing predecessor, so its ladder
# index is the number of rungs already established.
LADDER_WAIT_CODES = {"chemical_capability_batch", "chemical_capability_wait", "chemical_ladder_borrow_deferred",
                     "chemical_rung_required"}
# Typed refusals whose details name an item to establish first (ops_expose_chemical_ladder_rungs adds
# chemical_rung_required: the ladder step named its rung instead of building it; ops_post_ac_finite_batch
# adds rotating_mall_prerequisite_wait: a loan kept its cell while a standing producer makes its input).
PREREQUISITE_HANDOFF_CODES = {"chemical_capability_handoff", "rotating_mall_prerequisite_handoff",
                              "chemical_rung_required", "rotating_mall_prerequisite_wait"}
# A plate's next lifecycle step by its stage: the remedy a typed needs_extend can actually be served by.
NEXT_PLATE_STEP = {"none": "starter", "starter": "foundation", "foundation": "extend"}
WAIT_EXPIRY = 1800  # ticks after which a "waiting" operation is worth retrying  # the tooling is already making it: wait, and count it as progress
SITE_RECHECK_TICKS = 4 * WAIT_EXPIRY


# Receipt facts about the operation boundary: a hidden extraction build, a blocking ladder rung, a named operation.
BOUNDARY_FACT_FIELDS = ("substituted_operation", "substituted_operations", "blocking_rung", "blocked_item",
                        "required_operation")
# The tooling made the item by lending another mall cell, not by standing a slot (the lent cell stops its own item).
BORROW_CODES = {"temporary_mall_batch", "rationed_mall_borrow_deferred"}


def in_progress(code: str | None) -> bool:
    return bool(code) and (code.endswith("_wait") or code in IN_PROGRESS)
WAIT_TICKS = (300, 1800)
# Rules for operations: the general mission rules plus mission.ops-*, quoting the same strategy doc
# (the full catalog's geometry rules -- power variants, line sites, quad slots -- do not apply here).
OPS_CATALOG = "docs/rl/laya_ops_guidelines.json"
SATURATED_STOCK = 10  # a flat-out producer with fewer than this in the network is the limit, not a full mall
POWER_OPERATIONS = frozenset({"power_bridge", "bootstrap_steam"})


def plate_stages(results: list[dict]) -> dict[str, str]:
    """Per plate, the furthest operation that succeeded this run: none -> starter -> foundation."""
    stage: dict[str, str] = {}
    for r in results:
        plate = (r.get("params") or {}).get("recipe")
        if r.get("ok") and plate in PLATES:
            if r["operation"] == "starter" and stage.get(plate) is None:
                stage[plate] = "starter"
            elif r["operation"] in ("foundation", "extend"):
                stage[plate] = "foundation"
    return stage


def retired(results: list[dict], plate: str) -> bool:
    """The tooling reported the plate's starter retired (its district released)."""
    return any(r.get("ok") and r["operation"] == "retire_starter" and (r.get("params") or {}).get("recipe") == plate
               and (r.get("result") or {}).get("lifecycle") == "released" for r in results)


def unchanged_failures(results: list[dict], stock: Mapping[str, int]) -> set[tuple]:
    """(operation, parameter) whose latest attempt was short of materials none of which has since increased.

    Retrying such an operation changes nothing in the world except, in the tooling's mall path, another
    power bridge to another abandoned slot.
    """
    latest: dict[tuple, dict] = {}
    for r in results:
        params = r.get("params") or {}
        latest[(r["operation"], params.get("recipe") or params.get("item"))] = r
    stuck = set()
    for key, r in latest.items():
        for bill in _demand_bills(r):
            seen = bill.get("stock_at", r.get("stock_at"))
            required = bill.get("required") or {}
            if seen is not None and required and all(
                    int(stock.get(item, 0)) <= int(seen.get(item, 0)) for item in required):
                stuck.add(key)
    return stuck


def last_codes(results: list[dict], tick: int | None = None) -> dict[tuple, str]:
    """The latest outcome code per (operation, main parameter); a waiting code expires after WAIT_EXPIRY ticks."""
    codes = {}
    for r in results:
        key = _key(r)
        code = "ok" if r.get("ok") else (r.get("code") or "error")
        if tick is not None and in_progress(code) and tick - r.get("tick", tick) >= WAIT_EXPIRY:
            code = "wait_expired"
        codes[key] = code
    return codes


def unbuildable_cause(results: list[dict], operation: str, plate: str) -> str | None:
    """The typed cause of this operation's latest outcome when it was an unbuildable district."""
    last = next((r for r in reversed(results) if _key(r) == (operation, plate)), None)
    if last is None or last.get("ok") or last.get("code") != "district_expansion_unbuildable":
        return None
    return (last.get("details") or {}).get("cause") or "untyped"


def site_refusal(result):
    if result.get("ok"):
        return None
    details = result.get("details") or {}
    if result.get("code") == "infrastructure_collision":
        return result["code"]
    if result.get("code") == "district_expansion_unbuildable" and details.get("cause") == "no_second_site":
        return "no_second_site"
    if result.get("code") == "dedicated_science_site_wait":
        return "corridor_occupied" if details.get("reason") == "Owned expansion corridor is occupied" else "site_wait"
    return None


def typed_fault(result):
    return bool(not result.get("ok") and result.get("code") and (
        result.get("state") == "failed" or normalize(result)["state"] == "fault"
        or result["code"] == "infrastructure_collision"
    ))


def network_stock(facts):
    stock = Counter()
    for network in (facts.get("networks") or {}).values():
        stock.update({item: int(count) for item, count in (network.get("items") or {}).items()})
    return stock


def _positive_production(facts: Mapping, item: str) -> bool:
    production = facts.get("production") if isinstance(facts, Mapping) else None
    if not isinstance(production, Mapping):
        return False
    value = production.get(item)
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def _positive_stock(facts: Mapping, item: str) -> bool:
    networks = facts.get("networks") if isinstance(facts, Mapping) else None
    if not isinstance(networks, Mapping):
        return False
    for network in networks.values():
        items = network.get("items") if isinstance(network, Mapping) else None
        if isinstance(items, Mapping):
            value = items.get(item)
            if type(value) in (int, float) and math.isfinite(value) and value > 0:
                return True
    return False


def site_retry_observation(result, stock, projects, observe_site):
    """Record the topology and material inputs a failed operation could observe."""
    details = result.get("details") or {}
    owner = details.get("reservation_owner") or details.get("owner") or details.get("plan")
    project = projects.get(owner) or {}
    bill = details.get("required") or project.get("required") or {}
    bill = bill if isinstance(bill, Mapping) else {}
    return {
        "topology": observe_site(details["site_bounds"]) if observe_site and details.get("site_bounds") else None,
        "allocation": project.get("state"),
        "funding": {item: min(stock.get(item, 0), amount) for item, amount in bill.items()},
        **({"reserved": dict(project.get("reserved") or {}),
            "stock": {item: stock.get(item, 0) for item in fault_stock_items(result)}}
           if typed_fault(result) or deterministic_deferral_cause(result) is not None else {}),
    }


def fault_stock_items(result):
    params = result.get("params") or {}
    items = set(blocker_items(result))
    if item := params.get("recipe") or params.get("item") or result.get("product"):
        items.add(item)
    return sorted(items)


def _apply_steel_site_retry(option, previous, observe_site, *, reselect_unavailable=False):
    """Carry the selected site through waits and withhold a known blocked footprint."""
    if previous is None or previous.get("ok"):
        return False
    attempt = previous.get("params") or {}
    details = previous.get("details") or {}
    site = attempt.get("steel_site")
    code = previous.get("code")
    if code == "steel_district_site_committed":
        site = details.get("steel_site")
    elif (reselect_unavailable and site is not None and code == "steel_district_site_unavailable"
          and details.get("cause") == "selected_site_unavailable" and details.get("steel_site") == site):
        # ops_steel_unavailable_site_reselect: the planner proved this exact carried site unusable
        # (W8 s206152 #570-623: 25 identical refusals). Drop it so the next attempt runs the planner's own search.
        site = None
    elif code == "infrastructure_collision" and details.get("plan") == "steel_district":
        if alternate := details.get("alternate_steel_site"):
            site = alternate
            option["features"].pop("funded_ready", None)
        elif details.get("cause") == "no_alternate_site":
            before = (previous.get("site_retry_observation") or {}).get("topology")
            bounds = details.get("site_bounds")
            now = observe_site(bounds) if before is not None and bounds and observe_site else None
            if now is None or now == before:
                return True
    if site is not None:
        option["params"] = {**option["params"], "steel_site": site}
    return False


def _unchanged_deterministic_deferral(attempts, option_id, latest, cause, last_progress, stock, projects, observe_site):
    matching = (pair for pair in reversed(attempts)
                if pair[1].get("option_id", option_id) == option_id)
    _, current = next(matching)
    prior_index, prior = next(matching, (-1, {}))
    before = latest.get("site_retry_observation")
    if (latest is not current or prior.get("params") != latest.get("params")
            or deterministic_deferral_cause(prior) != cause or before is None
            or before != prior.get("site_retry_observation")
            or (before.get("topology") is None and last_progress > prior_index)
            or any((attempt.get("product_delta") or 0) > 0 for attempt in (prior, latest))):
        return False
    return before == site_retry_observation(latest, stock, projects, observe_site)


def _same_mall_cap(receipt, slots, tick):
    """Material readiness does not establish that the rejected slot is now available."""
    details = receipt.get("details") or {}
    cap, occupied = slots.get("capacity"), slots.get("occupied")
    item = (receipt.get("params") or {}).get("item")
    return (
        receipt.get("code") == "bootstrap_mall_slot_cap" and not receipt.get("ok")
        and receipt.get("operation") in ("produce", "mall_slot") and item and details.get("item") == item
        and type(receipt.get("tick")) is int and 0 <= tick - receipt["tick"] < SITE_RECHECK_TICKS
        and receipt.get("product_delta") == 0
        and slots.get("scope") == "bootstrap" and slots.get("unlimited") is False
        and type(cap) is int and type(occupied) is int and occupied >= cap > 0
        and slots.get("free") == 0 and (cap, occupied) == (details.get("slot_cap"), details.get("committed_slots"))
    )


def _raw_loan_inputs_still_absent(receipt, stock):
    """The loan gate refused a borrow for raw inputs the network held none of; it still holds none."""
    raw = (receipt.get("details") or {}).get("raw_inputs")
    return (
        receipt.get("code") == "loan_raw_input_unavailable" and not receipt.get("ok")
        and isinstance(raw, dict) and bool(raw)
        and all(int(stock.get(item, 0)) <= 0 for item in raw)
    )


def apply_site_retry_facts(menu, results, tick, stock, projects, observe_site=None, *, mall_slots=None,
                           raw_input_retry=False, steel_site_reselect=False):
    latest, exact, district_streaks, by_option = {}, {}, {}, {}
    last_progress = -1
    for index, result in enumerate(results):
        key = _key(result)
        previous = latest.get(key, {})
        latest[key] = result
        if result["operation"] != "wait":
            exact.setdefault(key, []).append((index, result))
            if option_id := result.get("option_id"):
                by_option[(key, option_id)] = result
            if result.get("ok") or result.get("code") in BUILT:
                last_progress = index
        if key[0] == "extend" and site_refusal(result) == "no_second_site":
            current = result.get("site_retry_observation") or {}
            prior = previous.get("site_retry_observation") or {}
            district_streaks[key] = 1 + (
                district_streaks.get(key, 0)
                if result.get("params") == previous.get("params") and current == prior else 0
            )
        else:
            district_streaks.pop(key, None)
    blocked = set()
    for option in menu["options"]:
        key = _operation_key(option["family"], option.get("params") or {})
        if _apply_steel_site_retry(option, by_option.get((key, option["option_id"])), observe_site,
                                   reselect_unavailable=steel_site_reselect):
            blocked.add(option["option_id"])
            continue
        attempts = exact.get(key, ())
        attempt = next(((i, r) for i, r in reversed(attempts)
                        if r.get("params") == option.get("params")
                        and r.get("option_id", option["option_id"]) == option["option_id"]), None)
        if attempt is None:
            continue
        index, previous = attempt
        features = option["features"]
        if previous.get("product_delta") is not None:
            features["repeat_without_output"] = previous["product_delta"] <= 0
        if (mall_slots and latest[key] is previous and last_progress <= index
                and _same_mall_cap(previous, mall_slots, tick)):
            # Keep loans, other targets and the original option available to exploration.
            features.update(mall_cap_unchanged=True, unchanged_failure=True)
        if raw_input_retry and latest[key] is previous and _raw_loan_inputs_still_absent(previous, stock):
            # Re-borrowing cannot succeed until the named raw input reaches the network; keep it explorable.
            features.update(raw_input_unchanged=True, unchanged_failure=True)
        if key[0] == "extend" and not previous.get("ok") and previous.get("code") == "refinery_trunk_cutover_unroutable":
            target = (previous.get("details") or {}).get("target_furnaces")
            if target is not None and target == features.get("refinery_growth_target"):
                # Ordinary growth binds this tier. Reissuing the delta cannot move the owned trunk.
                features.update(extension_retry_wait=True, unchanged_failure=True)
            continue
        if key[0] == "extend" and not previous.get("ok") and previous.get("code") == "refinery_growth_construction_wait":
            prev_details = previous.get("details") or {}
            prev_ghosts = prev_details.get("remaining_ghosts")
            prev_target = prev_details.get("target_furnaces")
            age = tick - previous.get("tick", tick)
            short_unchanged = bool(prev_details.get("missing_items") and unchanged_failures([previous], stock))
            prior_same = any(
                i < index
                and r.get("params") == previous.get("params")
                and r.get("option_id", option["option_id"]) == option["option_id"]
                and not r.get("ok")
                and r.get("code") == "refinery_growth_construction_wait"
                and (r.get("details") or {}).get("remaining_ghosts") == prev_ghosts
                and (r.get("details") or {}).get("target_furnaces") == prev_target
                for i, r in attempts[-3:-1]
            )
            # A bot can install the last missing part without any increase in
            # provider stock. The old construction receipt then expires too.
            if (short_unchanged or (prev_ghosts and prior_same)) and age < WAIT_EXPIRY:
                features.update(extension_retry_wait=True, unchanged_failure=True)
            continue
        if (
            not previous.get("ok")
            and previous.get("code") == "material_shortage"
            and not features.get("unchanged_failure")
            and unchanged_failures([previous], stock)
        ):
            features["unchanged_failure"] = True
        cause = site_refusal(previous)
        details = previous.get("details") or {}
        if cause == "infrastructure_collision" or (typed_fault(previous) and details.get("site_bounds")):
            features["site_blocker_details"] = {k: details[k] for k in (
                "plan", "phase", "blocker_positions", "site_bounds", "blocked_tiles", "steel_site",
            ) if k in details}
        if typed_fault(previous) and "site_retry_observation" in previous and cause != "no_second_site":
            before = previous["site_retry_observation"]
            now = site_retry_observation(previous, stock, projects, observe_site)
            same_site = (before["topology"] == now["topology"]
                         and (now["topology"] is not None or last_progress <= index))
            unchanged = before == now and same_site
            features.update(last_code=previous["code"], unchanged_failure=unchanged)
            if cause is not None or details.get("site_bounds"):
                features.update(site_blocker=cause or previous["code"], site_blocker_unchanged=same_site)
                if same_site and cause == "infrastructure_collision":
                    features.pop("funded_ready", None)
            continue
        if cause is None:
            deferral = deterministic_deferral_cause(previous)
            if deferral is not None and _unchanged_deterministic_deferral(
                    attempts, option["option_id"], previous, deferral, last_progress, stock, projects, observe_site):
                features.update(last_code=previous["code"], unchanged_failure=True, repeat_without_output=True)
            continue
        if cause == "no_second_site" and (features.get("smelter_only") or features.get("refinery_cutover_pending")):
            features.pop("unbuildable_cause", None)
            features.pop("terminal_extension_block", None)
            continue
        before = previous.get("site_retry_observation") or {}
        now = site_retry_observation(previous, stock, projects, observe_site)
        unchanged = now == before if before else now["topology"] is None
        age = tick - previous.get("tick", tick)
        retry_ticks = SITE_RECHECK_TICKS
        if cause == "no_second_site":
            # Lost or newly readable samples are not evidence that the site opened.
            unchanged = all(
                before.get(field, now[field]) == now[field] for field in ("allocation", "funding")
            ) and (None in (before.get("topology"), now["topology"]) or before["topology"] == now["topology"])
            retry_ticks *= 2 ** min(4, district_streaks.get(key, 1) - 1)
        # A bounded site sample can miss changes elsewhere in the search.
        # Reopen the ordinary rank periodically as well as on observed change.
        if age >= retry_ticks:
            unchanged = False
        features.update(site_blocker=cause, site_blocker_unchanged=unchanged)
        if unchanged:
            features["unchanged_failure"] = True
            if cause == "no_second_site":
                features["extension_retry_wait"] = True
        elif cause == "no_second_site":
            features.pop("unbuildable_cause", None)
            features.pop("terminal_extension_block", None)
    if blocked:
        menu["options"] = [option for option in menu["options"] if option["option_id"] not in blocked]
        for need in menu.get("needs", ()):
            need["options"] = [option_id for option_id in need["options"] if option_id not in blocked]


def _demand_bills(result: Mapping, *, include_standing: bool = False):
    """Material bills reported by a failed operation, including a rejected mall claim."""
    if result.get("ok"):
        return
    details = result.get("details") or {}
    if result.get("code") == "material_shortage":
        yield details
    elif (
        result.get("code") == "refinery_growth_construction_wait"
        and isinstance(details.get("required"), Mapping)
        and isinstance(details.get("missing_items"), Mapping)
        and details.get("missing_items")
    ):
        yield details
    claim = details.get("slot_claim")
    if isinstance(claim, Mapping) and isinstance(claim.get("required"), Mapping):
        yield claim
    if include_standing:
        # A temporary loan may proceed while the permanent replacement needs
        # hardware. Replenish that hardware without pricing it into the loan.
        standing = details.get("standing_slot_claim")
        if isinstance(standing, Mapping) and isinstance(standing.get("required"), Mapping):
            yield standing


def stall_diagnosis(guard, results, research):
    """Explain the terminal observation without granting additional progress credit."""
    start = guard["last_reset"]["tick"]
    end = guard["observed_tick"]
    attempts = [r for r in results if type(r.get("tick")) is int and start <= r["tick"] <= end]
    outcomes = Counter((r.get("option_id"), r.get("code") or "unknown") for r in attempts
                       if not r.get("ok") and r.get("operation") != "wait")
    stocks = {}
    for row in attempts:
        for item, amount in (row.get("blocker_stock") or {}).items():
            if item in guard["remaining_shortages"]:
                trend = stocks.setdefault(item, {"first_tick": row["tick"], "first": amount})
                trend.update(last_tick=row["tick"], last=amount)
    interval = ((research or {}).get("science_sps") or {}).get("long")
    flow = "unmeasured"
    if not (research and research.get("available") and interval and interval["end_tick"] == end):
        interval = None
    elif any(interval["consumed"].values()):
        flow = "consumption_observed"
    elif any(interval["produced"].values()):
        flow = "production_without_consumption"
    else:
        flow = "no_pack_flow"
    return {"ticks_since_reset": end - start, "decisions_since_reset": len(attempts),
            "science_flow": flow, "science_window": interval,
            "shortage_stock_samples": stocks,
            "unsuccessful_choices": [{"option_id": key, "code": code, "count": count}
                                     for (key, code), count in outcomes.most_common()]}


def batch_advanced(previous: Mapping[tuple, int], current: Mapping[tuple, int]) -> bool:
    """Whether any batch seen last check has crafted since (a first sighting is not progress)."""
    return any(count > previous[key] for key, count in current.items() if key in previous)


def ladder_rungs(result: Mapping) -> int | None:
    """Chemical-ladder rungs established when this outcome waits at a rung, else None."""
    from orchestrator.baseline_production import CHEMICAL_BOOTSTRAP_LADDER
    details = result.get("details") or {}
    rung = details.get("rung") or details.get("predecessor")
    if result.get("code") not in LADDER_WAIT_CODES or rung not in CHEMICAL_BOOTSTRAP_LADDER:
        return None
    return CHEMICAL_BOOTSTRAP_LADDER.index(rung)


def shortages(results: list[dict], sources: dict | None = None) -> dict[str, int]:
    """Items the latest material shortage of each operation still asks for (``sources``: item -> plates blocked)."""
    latest: dict[tuple, dict] = {}
    for r in results:
        latest[_key(r)] = r
    short: Counter = Counter()
    for r in latest.values():
        for details in _demand_bills(r, include_standing=True):
            available = details.get("available") or {}
            for item, count in (details.get("required") or {}).items():
                missing = int(count) - int(available.get(item, 0))
                if missing > 0:
                    short[item] = max(short[item], missing)
                    if sources is not None:
                        params = r.get("params") or {}
                        product = params.get("recipe") or params.get("item")
                        if r["operation"] == "steel":
                            product = "steel-plate"
                        sources.setdefault(item, set()).add(product)
    return dict(short)


def _science_project_items(option: Mapping, demand: Mapping, owner: str, project: Mapping) -> set[str]:
    """Link a goal packet's refusal to its still-unfunded items, not to a stock estimate."""
    features = option["features"]
    science_line = option["family"] == "scale_production" and features.get("dedicated_science_line") is True
    if (features.get("goal_need") is not True or not (option["family"] == "research_labs" or science_line)
            or not isinstance(owner, str) or not owner or demand.get("stage") != owner
            or project.get("active") is not True or project.get("state") != "supply_wait"):
        return set()
    required, reserved, missing = (project.get(k) for k in ("required", "reserved", "missing"))
    refused, available = demand.get("required"), demand.get("available")
    if not all(isinstance(m, Mapping) for m in (required, reserved, missing, refused, available)):
        return set()
    # The refusal names network targets (possibly including foreign commitments).
    # Only the project's own ledger counts must balance.
    items = set()
    for item in refused.keys() & missing.keys():
        bill, held, gap = required.get(item), reserved.get(item, 0), missing[item]
        target, prior = refused[item], available.get(item, 0)
        if (all(type(n) is int for n in (bill, held, gap, target, prior)) and target > prior >= 0
                and held >= 0 and gap > 0 and held + gap == bill):
            items.add(item)
    return items


def construction_packets(menu: Mapping, results: list[dict], economics: Mapping, *,
                         science_project_demand: bool = False, science_order_queue: bool = False) -> dict:
    """Bind evidence to the exact resumable request and optionally pass its goal to existing supply."""
    transactions = economics.get("transactions") or {}
    projects = economics.get("projects") or {}
    goal_bills = {}
    # Do not promote older attempts when a newer receipt supersedes their material bill.
    latest = {(_key(r), r.get("need_id")): r for r in results}
    active_receipts = {id(r) for r in material_results(list(latest.values()), transactions)}
    packets = {}
    for option in menu["options"]:
        if (params := option.get("params")) is None:
            continue
        key = _operation_key(option["family"], params)
        result = latest.get((key, option["need_id"])) or latest.get((key, None)) or {}
        if result.get("params") != params:
            result = {}
        details = result.get("details") or {}
        demands = list(_demand_bills(result)) if id(result) in active_receipts else []
        demand = demands[-1] if demands else {}
        placement = site_refusal(result)
        if result.get("code") == "refinery_trunk_cutover_unroutable":
            placement = result["code"]
        ghosts = {
            (ghost["entity"], tuple(ghost["position"])): ghost
            for group in (details.get("entities"), details.get("diagnostics"))
            for ghost in (group or ()) if ghost.get("entity") and ghost.get("position")
        }
        owner = (option.get("bill_owner") or demand.get("reservation_owner") or demand.get("owner")
                 or demand.get("stage") or details.get("reservation_owner") or details.get("owner"))
        tx, project = transactions.get(owner) or {}, projects.get(owner) or {}
        bill = None
        tick = None
        basis = None
        if not tx.get("error") and isinstance(tx.get("missing"), Mapping):
            bill, basis = tx["missing"], "transaction"
        elif project.get("active") and isinstance(project.get("missing"), Mapping):
            bill, basis = project["missing"], "reservation"
            if ((science_project_demand or science_order_queue) and result.get("code") == "material_shortage"
                    and result.get("need_id") == option["need_id"] and demand is details):
                for item in _science_project_items(option, demand, owner, project):
                    goal_bills.setdefault(item, {})[owner] = bill[item]
        elif demand.get("required"):
            available = demand.get("available") or {}
            allocation = demand.get("material_allocation") or {}
            bill = {
                item: (allocation[item]["plan_required"] - allocation[item]["allocatable"]
                       if item in allocation else amount - available.get(item, 0))
                for item, amount in demand["required"].items()
            }
            basis, tick = "last_attempt", result.get("tick")
        planned_bill = option.get("row_bill")
        if not (owner or placement or ghosts or bill is not None or planned_bill is not None
                or (option.get("features") or {}).get("dedicated_science_line")):
            continue
        packets[option["option_id"]] = {
            "name": demand.get("stage") or details.get("stage") or owner or option["option_id"],
            "owner": owner, "unreserved_bill": None if bill is None else {i: n for i, n in bill.items() if n > 0},
            "bill_basis": basis, "bill_tick": tick, "planned_bill": planned_bill,
            "placement": placement, "placement_tick": result.get("tick") if placement else None,
            "funding_can_resolve_placement": (False if placement in {
                "no_second_site", "corridor_occupied", "refinery_trunk_cutover_unroutable",
                "infrastructure_collision"} else None),
            "ghosts": ghosts,
        }
    if goal_bills:
        for option in menu["options"]:
            if option["family"] != "produce" or option["product"] not in goal_bills:
                continue
            features = option["features"]
            if science_project_demand:
                features["goal_need"] = True
            if science_order_queue:
                # Keep the original network target. Reservations can overlap a
                # transaction or ghost bill, so do not add their quantities.
                gaps = goal_bills[option["product"]]
                features["science_order_gaps"] = gaps
                features["construction_shortfall"] = max(features.get("construction_shortfall", 0), *gaps.values())
    return packets


def packet_supply_items(packet: Mapping) -> set[str]:
    return ((packet["unreserved_bill"] or {}).keys() | (packet["planned_bill"] or {}).keys()
            | {ghost["item"] for ghost in packet["ghosts"].values() if ghost.get("item")})


def add_construction_packet_facts(menu: dict, packets: Mapping, local: Mapping, facts: Mapping, observe_ghosts=None):
    """Describe reachable supply and cargo only against identified packet destinations."""
    for option in menu["options"]:
        packet = packets.get(option["option_id"])
        if packet is None:
            continue
        row = {key: value for key, value in packet.items() if key != "ghosts"}
        known_ghosts = packet["ghosts"]
        targets = set(known_ghosts)
        survey = observe_ghosts(targets) if targets and observe_ghosts is not None else None
        ghosts = {} if survey is None else {
            (ghost["entity"], tuple(ghost["position"])): ghost for ghost in survey["ghosts"]
            if (ghost["entity"], tuple(ghost["position"])) in targets
        }
        if survey is not None:
            row["ghost_sample"] = survey["window"]
        supply_items = packet_supply_items(packet) | {ghost["item"] for ghost in ghosts.values() if ghost.get("item")}
        for item in sorted(supply_items):
            current = [ghost for ghost in ghosts.values() if ghost.get("item") == item]
            missing_targets = any(ghost.get("item") in (None, item) and key not in ghosts
                                  for key, ghost in known_ghosts.items())
            destinations = {str(ghost["network_id"]) for ghost in current if "network_id" in ghost}
            coverage_known = (bool(current) and not missing_targets
                              and all("network_id" in ghost or ghost.get("construction_covered") is False
                                      for ghost in current))
            transit = (sum(ghost["items_in_transit"] for ghost in current)
                       if current and not missing_targets
                       and all("items_in_transit" in ghost for ghost in current) else None)
            suppliers = []
            for machine in (local.get("machines") or {}).get(item, ()):
                outputs = [arm.get("outlet") or {} for arm in (machine.get("inserters") or {}).values()
                           if arm["role"] == "output"]
                networks = {outlet["provider_network"] for outlet in outputs if "provider_network" in outlet}
                reaches = True if networks & destinations else False if networks and coverage_known else None
                suppliers.append({
                    "unit": machine["unit"], "position": machine["position"], "status": machine.get("status"),
                    "grid": machine.get("grid"),
                    "provider_networks": sorted(networks), "reaches_packet": reaches,
                    "craft_delta": machine.get("craft_delta"), "delivery_delta": machine.get("delivery_delta"),
                    "delivery_basis": machine.get("delivery_basis"),
                })
            stock_sources = {}
            for network in sorted(destinations):
                if network in (facts.get("networks") or {}):
                    observed = facts["networks"][network]
                    stock_sources[network] = {"stock": (observed.get("items") or {}).get(item, 0),
                                              "ghost_reserved": (observed.get("reserved") or {}).get(item, 0)}
            row.setdefault("supply", {})[item] = {
                "destination_networks": sorted(destinations) if coverage_known else None,
                "observed_stock": stock_sources, "in_transit": transit, "suppliers": suppliers if local else None,
                "supplier_tick": local.get("tick"), "supplier_window_ticks": local.get("window_ticks"),
            }
        if any(ghost.get("can_revive") is False for ghost in ghosts.values()):
            row.update(placement="native_ghost_collision", placement_tick=survey["window"]["end_tick"],
                       funding_can_resolve_placement=False)
        option["construction_packet"] = row


def observe_packet_ghosts(client, surface: str, force: str, targets: set[tuple]) -> dict | None:
    """Reuse the native assignment and collision probe for the recorded packet's bounds."""
    from orchestrator import live_base

    xs, ys = zip(*(position for _, position in targets), strict=True)
    bounds = ((min(xs) - 1, min(ys) - 1), (max(xs) + 1, max(ys) + 1))
    try:
        before = live_base.game_tick(client)
        ghosts = live_base.ghost_blockages(client, surface, force, bounds, include_assignments=True)
        after = live_base.game_tick(client)
    except (RuntimeError, OSError, ValueError, TypeError, KeyError):
        return None
    return {"window": {"start_tick": before, "end_tick": after},
            "ghosts": [ghost for ghost in ghosts if (ghost["entity"], tuple(ghost["position"])) in targets]}


def shortage_levels(results: list[dict]) -> dict[str, int]:
    """Network level each short item needed when its operation failed: the stock then plus the shortfall.

    Fixed at failure time. A level read off today's stock drifts upward forever when the blocked operation is
    not retried (live 2026-10-15: "splitter short 1" made one splitter per loan up to 158).
    """
    latest: dict[tuple, dict] = {}
    for r in results:
        latest[_key(r)] = r
    levels: dict[str, int] = {}
    for r in latest.values():
        for details in _demand_bills(r, include_standing=True):
            stock_at = details.get("stock_at", r.get("stock_at"))
            if stock_at is None:
                continue
            available = details.get("available") or {}
            for item, count in (details.get("required") or {}).items():
                missing = int(count) - int(available.get(item, 0))
                if missing > 0:
                    levels[item] = max(levels.get(item, 0), int(stock_at.get(item, 0)) + missing)
    return levels


def preflight_restock_targets(result: Mapping, projects: Mapping | None) -> dict[str, int]:
    """The minimum transferable stock implied by a claimant's last failed preflight."""
    if result.get("code") != "material_shortage":
        return {}
    details = result.get("details") or {}
    targets = {}
    for item, bill in (details.get("material_allocation") or {}).items():
        # Use the actual preflight survey. Pre-operation stock can differ after
        # other work in the same dispatch has consumed or released materials.
        target = details["required"][item]
        if projects is not None:
            for owner, held in bill["foreign_reservations"].items():
                current = (projects.get(owner, {}).get("reserved") or {}).get(item, 0)
                target += current - held
        targets[item] = max(bill["plan_required"], target)
    return targets


def named_prerequisites(results: list[dict]) -> dict[str, dict]:
    """Outstanding typed handoffs, retired by the parent's next outcome or a later producing receipt, independent of proxy phase.

    A rung without a quantity names a capability to establish, not a claim that one item pays its bill.
    The toolkit retains its recipe/geometry admission and internal batch sizing.
    """
    latest: dict[tuple, tuple[int, dict]] = {}
    producing_events: dict[str, list[tuple[int, int | None]]] = {}
    for idx, r in enumerate(results):
        latest[_key(r)] = (idx, r)
        if r.get("ok") is not True:
            continue
        op = r.get("operation")
        params = r.get("params") or {}
        if r.get("code") == "producing" and op in ("produce", "production_service", "mall_slot", "steel"):
            prod_item = "steel-plate" if op == "steel" else params.get("item")
        elif op in ("extend", "foundation", "starter") and r.get("code") == "submitted":
            prod_item = params.get("recipe")
        else:
            continue
        if isinstance(prod_item, str) and prod_item:
            target_val = params.get("stock_target")
            producing_events.setdefault(prod_item, []).append(
                (idx, int(target_val) if isinstance(target_val, (int, float)) else None),
            )
    demands: dict[str, dict] = {}
    for key, (idx, r) in latest.items():
        if r.get("ok"):
            continue
        details = r.get("details") or {}
        inputs = details.get("blocked_inputs") or {}
        requests = dict(inputs) if isinstance(inputs, Mapping) else {}
        if r.get("code") in PREREQUISITE_HANDOFF_CODES:
            item = details.get("rung") or details.get("prerequisite")
            if isinstance(item, str) and item:
                requests[item] = details.get("required")
        parent = details.get("target") if isinstance(details.get("target"), str) else None
        parent = parent or details.get("item") or key[1]
        for item, quantity in requests.items():
            if not item or item in {parent, key[1]}:
                continue
            target = int(quantity) if isinstance(quantity, (int, float)) and quantity > 0 else None
            missing = inputs.get(item)
            supplier_input = type(missing) is int and missing > 0
            observed_stock = (r.get("blocker_stock") or {}).get(item)
            if supplier_input and observed_stock is not None:
                target = max(target or 0, int(observed_stock) + missing)
            capability = target is None or details.get("completion") == "capability"
            if any(p_idx > idx and (capability or p_target is None or p_target >= target)
                   for p_idx, p_target in producing_events.get(item, ())):
                continue
            demand = demands.setdefault(item, {"target": 1, "capability": False, "parents": []})
            demand["target"] = max(demand["target"], target or 1)
            demand["capability"] |= capability
            demand["parents"].append(f"{key[0]}:{parent}")
            if supplier_input:
                demand["supplier_input"] = True
                demand["missing"] = max(demand.get("missing", 0), missing)
            if r.get("code") == "chemical_rung_required" and isinstance(details.get("ladder_index"), int):
                demand["ladder_index"] = details["ladder_index"]
    return demands


def extend_requests(results: list[dict], *, tick: int | None = None,
                    retain_pending: bool = False) -> dict[str, list[str]]:
    """Plate -> items whose latest outcome was a typed needs_extend naming that plate's extraction.

    Production gates and dedicated feedstock reservations name the plate lifecycle that unblocks them. A request retires
    once its named remedy succeeds so the consumer can retry (and re-issue needs_extend if still short),
    while staying active through any prerequisite starter or foundation steps needed to reach it.
    With ``retain_pending`` a recent refusal also survives later non-plate outcomes until its named plate
    operation progresses, the pack line itself succeeds or WAIT_EXPIRY elapses.
    """
    latest: dict[tuple[str, str], tuple[int, dict]] = {}
    latest_needs_extend: dict[tuple[str, str], tuple[int, dict]] = {}
    latest_remedy_ok: dict[tuple[str, str], int] = {}
    plate_progress: dict[str, int] = {}
    for idx, r in enumerate(results):
        key = _key(r)
        latest[key] = (idx, r)
        if r.get("ok"):
            latest_remedy_ok[key] = idx
        if r.get("code") == "needs_extend" and not r.get("ok"):
            latest_needs_extend[key] = (idx, r)
        family, item = key
        if family in PLATE_OPERATIONS and (r.get("ok") or r.get("code") in BUILT):
            plate_progress[item] = idx
    requests: dict[str, set[str]] = {}
    for key, (idx, r) in latest.items():
        retained = False
        if r.get("ok") or r.get("code") != "needs_extend":
            if not retain_pending:
                continue
            refusal = latest_needs_extend.get(key)
            if refusal is None:
                continue
            idx, r = refusal
            retained = True
        details = r.get("details")
        details = details if isinstance(details, Mapping) else {}
        extraction, blocked = details.get("extraction"), details.get("target_item") or key[1]
        remedy_family = details.get("family") if isinstance(details.get("family"), str) and details.get("family") else "extend"
        if not (isinstance(extraction, str) and isinstance(blocked, str)):
            continue
        if latest_remedy_ok.get((remedy_family, extraction), -1) > idx:
            continue
        if retained and (
                latest_remedy_ok.get(key, -1) > idx or plate_progress.get(extraction, -1) > idx
                or type(tick) is not int or type(r.get("tick")) is not int
                or not 0 <= tick - r["tick"] < WAIT_EXPIRY):
            continue
        requests.setdefault(extraction, set()).add(blocked)
    return {plate: sorted(items) for plate, items in requests.items()}


def extend_remedies(requests: Mapping[str, list[str]], stages: Mapping[str, str],
                    starters_done: bool) -> dict[tuple[str, str], list[str]]:
    """(operation, plate) -> the needs_extend consumers that lifecycle step serves.

    The named extend is the remedy once the plate's foundation stands; before that the plate's next
    legal step is (a foundation waits for every plate's starter, so a missing starter comes first).
    """
    remedies: dict[tuple[str, str], set[str]] = {}
    for plate, items in requests.items():
        if plate not in PLATES:
            continue
        stage = stages.get(plate, "none")
        if stage == "starter" and not starters_done:
            steps = [("starter", other) for other in ("iron-plate", "copper-plate")
                     if stages.get(other, "none") == "none"]
        else:
            steps = [(NEXT_PLATE_STEP[stage], plate)]
        for step in steps:
            remedies.setdefault(step, set()).update(items)
    return {step: sorted(items) for step, items in remedies.items()}


def recipe_demand(results: list[dict], economics: Mapping | None = None) -> tuple[str, ...]:
    """Prototype queries follow mission data and outstanding work; no phase-specific recipe whitelist."""
    items = {item for phase in PHASES for item in phase["targets"]}
    items.update(shortages(results))
    items.update(named_prerequisites(results))
    for project in ((economics or {}).get("projects") or {}).values():
        items.update(project.get("missing") or {})
    for transaction in ((economics or {}).get("transactions") or {}).values():
        items.update(transaction.get("remaining") or {})
    return tuple(sorted(items))


def material_results(results: list[dict], transactions: Mapping | None) -> list[dict]:
    """A current owned remaining bill supersedes its historical shortage, never another consumer's.

    Stage names are shared between consumers (``chemical_oil_cell_packets`` is both the plastic
    opening's and the deferred sulfur stage's packet bill), so a transaction only retires shortages
    of its own ``target_item``: a finished plastic ``opening_oil`` still retires plastic's paid bill
    but never hides sulfur's (live laya-c7-ladder-198-20261125 s94715: chemical-plant and
    pipe-to-ground were never offered).
    """
    superseded = [
        (set(tx.get("replaces_shortage_stages", ())), tx.get("target_item"))
        for tx in (transactions or {}).values()
        if not tx.get("error")
    ]
    if not superseded:
        return list(results)

    def _replaced(r: Mapping) -> bool:
        if r.get("code") != "material_shortage":
            return False
        stage = (r.get("details") or {}).get("stage")
        params = r.get("params") or {}
        item = params.get("recipe") or params.get("item")
        for stages, target_item in superseded:
            if stage in stages and (target_item is None or item == target_item):
                return True
        return False

    return [r for r in results if not _replaced(r)]


RECENT = 8  # decisions kept verbatim in the history; older ones survive only in the per-operation summary
STUCK_DECISIONS = 6  # decisions without a built operation after which Laya counts itself stuck


def _key(r: Mapping) -> tuple:
    return _operation_key(r["operation"], r.get("params") or {})


def _operation_key(operation: str, params: Mapping) -> tuple:
    if operation == "production_service" and params.get("shared_line") is True:
        operation = "production_service.shared"
    if operation in POWER_OPERATIONS:
        return operation, (params.get("x"), params.get("y"))
    return operation, params.get("recipe") or params.get("item")


def _needs_extend_identity(details) -> tuple:
    details = details if isinstance(details, Mapping) else {}
    return (details.get("extraction"), details.get("target_item"),
            details.get("reason"), details.get("consumer"))


def add_science_source_retry_facts(menu, results, tick):
    """Link repeated science refusals to the still-offered plate operation that can resolve them."""
    remedies = {(o["product"], consumer): o["option_id"] for o in menu["options"]
                if o["family"] in {"starter", "foundation", "extend"}
                for consumer in o["features"].get("needs_extend_for", ())}
    if not remedies:
        return
    attempts, progress = {}, {}
    for i, result in enumerate(results):
        family, item = _key(result)
        if family in PLATE_OPERATIONS and (result.get("ok") or result.get("code") in BUILT):
            progress[item] = i
        if family == "scale_production":
            attempts.setdefault(item, []).append((i, result))
    for option in menu["options"]:
        if not option.get("features", {}).get("dedicated_science_line"):
            continue
        pair = attempts.get(option["product"], [])[-2:]
        if len(pair) != 2:
            continue
        details = pair[-1][1].get("details") or {}
        plate, consumer = details.get("extraction"), details.get("target_item")
        remedy = remedies.get((plate, consumer))
        if not remedy or progress.get(plate, -1) > pair[0][0]:
            continue
        identity = _needs_extend_identity(details)
        if all(r.get("ok") is False and r.get("code") == "needs_extend" and r.get("product_delta") == 0
               and r.get("need_id") == option["need_id"] and r.get("params") == option["params"]
               and _needs_extend_identity(r.get("details")) == identity
               and type(r.get("tick")) is int and 0 <= tick - r["tick"] < WAIT_EXPIRY
               for _, r in pair):
            option["features"].update(unchanged_failure=True, awaiting_plate_operation=remedy)


def link_blocked_orders(menu: dict, results: list[dict], packets: Mapping, stock: Mapping, tick: int) -> None:
    """Give an offered supplier the still-missing part of an exact refused bill."""
    suppliers = {o["product"]: o for o in menu["options"] if o["family"] == "produce"}
    latest = {(_key(r), r.get("need_id")): r for r in results}
    gaps = {}
    for order in menu["options"]:
        key = order["option_id"]
        prior = latest.get((_operation_key(order["family"], order.get("params") or {}), order["need_id"]))
        packet = packets.get(key)
        if (not prior or not packet or prior.get("option_id") != key or prior.get("code") != "material_shortage"
                or prior.get("ok") is not False or prior.get("product_delta") != 0
                or prior.get("params") != order.get("params")
                or type(prior.get("tick")) is not int or not 0 <= tick - prior["tick"] < WAIT_EXPIRY
                or order["features"].get("funded_ready")):
            continue
        seen = prior.get("stock_at") or {}
        missing = packet.get("unreserved_bill") or {}
        if not missing or any(item not in seen or stock.get(item, 0) > seen[item] for item in missing):
            continue
        gaps[key] = missing

    # Resolve against the same menu snapshot in both directions. A blocked
    # supplier (including the reverse handoff in a cycle) is not a remedy.
    for order in menu["options"]:
        key = order["option_id"]
        remedies = []
        for item, gap in gaps.get(key, {}).items():
            supplier = suppliers.get(item)
            if (not supplier or supplier["option_id"] in gaps or supplier["features"].get("unchanged_failure")
                    or f"produce:{item}" in order["features"].get("prerequisite_for", ())):
                continue
            features = supplier["features"]
            features.setdefault("missing_for_orders", {})[key] = gap
            features["construction_shortfall"] = max(gap, features.get("construction_shortfall", 0))
            remedies.append(supplier["option_id"])
        if remedies:
            order["features"].update(unchanged_failure=True, awaiting_supply_options=sorted(remedies))


def suppress_unchanged_failure_priority(menu: dict) -> None:
    """ops_priority_respects_unchanged_failure: an unchanged failure keeps its no-blind-retry penalty.

    ``priority_over`` floors a construction-queue option at a multiple of its best ordinary peer
    after every multiplicative rule. Live Wave 7 s206152 #571: boiler and stone-furnace carried
    ``raw_input_unchanged`` and ``unchanged_failure`` yet the 4x floor over a 10.0 peer restored
    weight 40.0 and the loan was retried 19 times. The marked row is neither lifted nor a peer.
    """
    for option in menu["options"]:
        features = option.get("features")
        if features and (features.get("unchanged_failure") or features.get("raw_input_unchanged")):
            features["priority_floor_suppressed"] = True


def add_producing_retry_facts(menu: dict, results: list[dict], tick: int) -> None:
    """A recent producer receipt covers the same request for one retry window."""
    latest = {_key(result): result for result in results}
    for option in menu["options"]:
        if option["family"] not in {"produce", "produce_finite", "production_service", "scale_production", "mall_slot"}:
            continue
        params = option["params"]
        receipt = latest.get(_operation_key(option["family"], params))
        if (receipt and receipt.get("ok") and receipt.get("code") == "producing"
                and receipt.get("params") == params and type(receipt.get("tick")) is int
                and 0 <= tick - receipt["tick"] < WAIT_EXPIRY):
            option.setdefault("features", {})["recent_producing"] = True


MAJOR = {"starter", "foundation", "extend", "steel", "retire_starter"}  # operations that change the factory's shape
PLATE_OPERATIONS = {"starter", "foundation", "extend", "retire_starter"}
NO_PROGRESS_CAP = 5  # blocked-attempt streaks are capped so catalog rules can match exact values
BRIEF_CHARS = 8000  # ~2k tokens: the brief's room, reserved before the doc rules
CONTEXT_CHARS = 16000  # brief + doc rules; rules past what fits are left out, lowest priority first
# Doc rules that act on each brief line: the brief carries the values, the rules the strategy, so neither repeats
# the other. A line names only the rules shown in the same decision.
USES = {"GOAL": ("mission.goal", "mission.science"),
        "NOW": ("mission.phase-goals-first", "mission.serve-bottleneck"),
        "MAJOR": ("mission.ops-foundation", "mission.ops-extend", "mission.ops-retire-starter",
                  "mission.ops-starters-before-foundations"),
        "RECENT": ("mission.ops-history-no-repeat", "mission.ops-history-follow-through", "mission.ops-one-batch",
                   "mission.ops-retry-after-wait"),
        "TRIED": ("mission.ops-no-blind-retry", "mission.ops-no-idle-loans"),
        "MALL": ("mission.ops-no-idle-loans", "mission.ops-one-batch"),
        "RESERVED": ("mission.ops-shortage",),
        "CAPACITY": ("mission.rotating-mall", "mission.ops-no-idle-loans"),
        "STARTERS": ("mission.ops-starters-before-foundations",),
        "BLOCKED": ("mission.ops-history-no-repeat", "mission.ops-no-blind-retry"),
        "SINCE LAST BUILD": ("mission.ops-history-unstick",)}


def _outcome(r: Mapping, *, explain: bool = False) -> str:
    if r.get("ok"):
        return r.get("code") or "ok"
    details = r.get("details") or {}
    required, available = details.get("required"), details.get("available")
    # Only a material shortage carries item maps; other codes may report a bare count here.
    if not isinstance(required, Mapping):
        required = {}
    available = available if isinstance(available, Mapping) else {}
    missing = {i: int(n) - int(available.get(i, 0)) for i, n in required.items()}
    allocation = (details.get("material_allocation") or {}) if explain else {}
    summary = []
    for item, count in missing.items():
        if count <= 0:
            continue
        bill = allocation.get(item)
        if bill is None:
            summary.append(f"{item} {count}")
        else:
            summary.append(f"{item} {bill['allocatable']}/{bill['plan_required']} allocatable")
    if explain and r.get("code") == "steel_iron_retirement_wait" and details.get("waiting_for"):
        summary.append(details["waiting_for"])
    if explain and r.get("blocking_rung"):
        summary.append(f"waits for {r['blocking_rung']}")
    if explain and details.get("site_search") and r.get("message"):
        summary.append(r["message"])
    return (r.get("code") or "error") + (f" ({', '.join(summary)})" if summary else "")



def mall_capacity(economics: Mapping | None, results: list[dict]) -> dict:
    """Mall capacity facts: slots, observed cells, recipes covered, and why the latest borrow was refused.

    Unknown surveys stay None. ``lendable`` counts observed non-anchor cells not already lent; it is an
    observation, not the tooling's borrowability decision, which ``borrow_blocked`` reports when it refused.
    """
    economics = economics or {}
    slots, cells, loans = economics.get("slots") or {}, economics.get("cells"), economics.get("loans")
    fact = {"slot_capacity": slots.get("capacity"), "slots_committed": slots.get("occupied"),
            "slots_free": slots.get("free"), "unlimited": slots.get("unlimited"),
            "cells": None, "anchors": None, "loaned": None, "lendable": None, "covered_recipes": None,
            "active_loans": None if loans is None else len(loans), "borrow_blocked": None}
    if cells is not None:
        fact.update(cells=len(cells), anchors=sum(bool(c.get("anchor")) for c in cells),
                    loaned=sum(bool(c.get("loaned")) for c in cells),
                    lendable=sum(not c.get("anchor") and not c.get("loaned") for c in cells),
                    covered_recipes=sorted({c["recipe"] for c in cells if c.get("recipe")}))
    last = next((r for r in reversed(results) if r["operation"] in ("produce", "mall_slot")), None)
    if last is not None and last.get("code") == "rationed_mall_borrow_deferred":
        details = last.get("details") or {}
        reason = (f"no borrowable assembler for {details.get('item') or _key(last)[1]}"
                  f" ({len(details.get('active_loans') or ())} active loan(s))")
        claim = (details.get("slot_claim") or {}).get("required")
        if isinstance(claim, Mapping) and claim:
            reason += "; a new slot is short of " + ", ".join(f"{i} {n}" for i, n in sorted(claim.items()))
        fact["borrow_blocked"] = reason
    return fact


def no_progress_band(count: int) -> str:
    """A blocked-attempt streak as a band: "none" (0), "repeat" (1-4), "severe" (NO_PROGRESS_CAP and over)."""
    return "none" if count <= 0 else "severe" if count >= NO_PROGRESS_CAP else "repeat"


def no_progress(attempts: list[dict]) -> int:
    """Trailing attempts that ended blocked with the latest one's unchanged outcome (nothing ok or built)."""
    count = 0
    for r in reversed(attempts):
        if r.get("ok") or r.get("code") in BUILT or _outcome(r) != _outcome(attempts[-1]):
            break
        count += 1
    return count


def brief(results: list[dict], board: Mapping | None, phase: Mapping | None, phase_ticks: Mapping[str, int],
          start_tick: int, rules: set[str] = frozenset(), limit: int = BRIEF_CHARS,
          economics: Mapping | None = None) -> str:
    """Laya's own run, layered and compact: goal, now, next, major changes, recent moves, older attempts.

    Older decisions survive only in TRIED (attempts and last outcome per operation). Each line is tagged with
    the shown doc rules (``rules``) that act on it.
    """
    from training.laya_mission import MISSION_ID, PHASES
    ids = [p["phase_id"] for p in PHASES]
    sections = {"GOAL": [f"{MISSION_ID.removeprefix('mod-playground-')} via {' > '.join(ids)}"]}
    if phase and board:
        needs = {n["item"]: n for n in board["needs"]}
        sections["NOW"] = [f"{phase['phase_id']} {phase['name']}: " + "; ".join(
            f"{item} {(needs.get(item) or {}).get('measured_per_s') or 0:.2f}/{rate}/s"
            + ("" if (needs.get(item) or {}).get("condition") == "satisfied" else " short")
            for item, rate in phase["targets"].items())]
        if phase["phase_id"] in ids:
            later = ids.index(phase["phase_id"]) + 1
            if later < len(PHASES):
                step = PHASES[later]
                sections["NEXT"] = [f"{step['phase_id']} {step['name']}: "
                                    + ", ".join(f"{i} {r}/s" for i, r in step["targets"].items())]
    minutes = lambda tick: f"+{(tick - start_tick) / 3600:.1f}min"
    last_by_key = {_key(r): r for r in results}
    major = [(start_tick + t, f"{pid} reached") for pid, t in phase_ticks.items()]
    major += [(r.get("tick", start_tick), f"{r['operation']} {(r.get('params') or {}).get('recipe') or ''}".strip()
               + ("" if r.get("ok") else f" -> {_outcome(r, explain=True)}"))
              for r in results if r["operation"] in MAJOR and (r.get("ok") or last_by_key.get(_key(r)) is r)]
    sections["MAJOR"] = [f"{minutes(t)} {text}" for t, text in sorted(major)]
    # Recent moves, oldest first; identical consecutive moves collapse into one with a count.
    recent: list[list] = []
    for r in results[-3 * RECENT:]:
        text = "wait" if r["operation"] == "wait" else (
            f"{' '.join(str(k) for k in _key(r) if k)} -> {_outcome(r, explain=True)}"
        )
        if recent and recent[-1][0] == text:
            recent[-1][1] += 1
        else:
            recent.append([text, 1])
    sections["RECENT"] = [t + (f" x{n}" if n > 1 else "") for t, n in recent][-RECENT:]
    tried = {}  # Option -> (attempts, last code, streak), in order of last attempt.
    for r in results:
        if r["operation"] != "wait":
            name = r.get("option_id") or " ".join(str(k) for k in _key(r) if k)
            attempts, previous, streak = tried.pop(name, (0, None, 0))
            code = r.get("code") or ("ok" if r.get("ok") else "error")
            tried[name] = (attempts + 1, code, streak + 1 if code == previous else 1)
    sections["TRIED"] = [f"{name} {n}x last {code} (streak {streak})"
                         for name, (n, code, streak) in list(tried.items())[-20:]]
    if economics is not None:
        value = lambda n: "?" if n is None else str(n)
        loans = economics.get("loans")
        sections["MALL"] = (["loans unknown (survey failed)"] if loans is None else
                            [f"{loan['lender']} cell lent to make {loan['making']} (to {loan['target']})" for loan in loans]
                            or ["no loans"])
        # Keep the old loan vocabulary while adding identity and measured stock progress.
        if loans:
            sections["MALL"] = [text + (f" owner={loan['owner']} step={loan.get('current_recipe')}"
                                       f" network={value(loan.get('network_stock'))}/{loan['target']}"
                                       f" remaining={value(loan.get('remaining_to_target'))}"
                                       f" crafts={value(loan.get('step_completed_crafts'))}/{value(loan.get('step_required_crafts'))}"
                                       f" status={value(loan.get('machine_status'))}"
                                       f" credits={loan.get('completed_step_targets', {})}"
                                       if "owner" in loan else "")
                                for text, loan in zip(sections["MALL"], loans)]
        slots = economics.get("slots")
        if slots is not None:
            sections["SLOTS"] = [f"{slots.get('scope', 'bootstrap')} capacity="
                                 + ("unlimited" if slots.get("unlimited") else value(slots.get("capacity")))
                                 + f" occupied={value(slots.get('occupied'))} free={value(slots.get('free'))}"
                                   " (committed incl ghosts; materials/borrowability separate)"]
        stock = economics.get("stock")
        if stock is not None:
            def count(field, item):
                values = stock.get(field)
                return "?" if values is None else str(values.get(item, 0))
            sections["STOCK"] = [f"{item} network={count('network', item)} reserved={count('reserved', item)}"
                                 f" unreserved={count('unreserved', item)}"
                                 for item in ("iron-plate", "copper-plate")]
        projects = economics.get("projects")
        sections["RESERVED"] = (["owners unknown"] if projects is None else
                                [f"{pid} {project['state']} missing "
                                 + (", ".join(f"{i} {n}" for i, n in project["missing"].items()) or "none")
                                 + " reserved " + (", ".join(f"{i} {n}" for i, n in project["reserved"].items()) or "none")
                                 for pid, project in projects.items()] or ["no active owners"])
        sections["BILLS"] = [f"{tid}: " + (f"unknown ({tx['error']})" if tx.get("error") else
                             "remaining " + str(tx.get("remaining", {})) + "; missing " + str(tx.get("missing", {}))
                             + ("" if "packets_pending" not in tx else "; packets_pending "
                                + value(None if tx["packets_pending"] is None else len(tx["packets_pending"]))))
                             for tid, tx in (economics.get("transactions") or {}).items()]
        capacity = economics.get("capacity")
        if capacity is not None:
            sections["CAPACITY"] = [
                f"cells={value(capacity['cells'])} anchors={value(capacity['anchors'])}"
                f" loaned={value(capacity['loaned'])} lendable={value(capacity['lendable'])}"
                f" covers {'?' if capacity['covered_recipes'] is None else ', '.join(capacity['covered_recipes']) or 'nothing'}"]
            if capacity.get("borrow_blocked"):
                sections["CAPACITY"].append(f"last borrow refused: {capacity['borrow_blocked']}")
        starters = economics.get("starters")
        if starters is not None:
            sections["STARTERS"] = [f"{name} {fact['blocker']} out={value(fact.get('output_count'))}"
                                    for name, fact in starters.items()]
    blocked = []
    attempts_by_key: dict[tuple, list[dict]] = {}
    for r in results:
        if r["operation"] != "wait":
            attempts_by_key.setdefault(_key(r), []).append(r)
    for key, attempts in attempts_by_key.items():
        if (count := no_progress(attempts)) >= 2:
            blocked.append(f"{' '.join(str(k) for k in key if k)} {_outcome(attempts[-1], explain=True)} x{count}")
    if blocked:
        sections["BLOCKED"] = blocked
    sections["SINCE LAST BUILD"] = [f"{since_build(results)} decisions"]

    def render() -> str:
        lines = []
        for name, entries in sections.items():
            tags = [rule for rule in USES.get(name, ()) if rule in rules]
            lines.append(f"{name}{' [' + ', '.join(tags) + ']' if tags else ''}: {' | '.join(entries) or 'none yet'}")
        return "\n".join(lines)
    # Over budget: drop the least recent attempts summary first, then the oldest major change and recent move.
    trim = ("TRIED", "MAJOR", "RECENT")
    while len(text := render()) > limit and any(sections.get(k) for k in trim):
        next(sections[k] for k in trim if sections.get(k)).pop(0)
    # Economic lists can grow independently of history. Mark omitted entries and
    # bound even unusually long names/bills; never silently claim complete coverage.
    for name in ("MALL", "RESERVED", "BLOCKED"):
        omitted = 0
        while len(text := render()) > limit and len(sections.get(name, [])) > 1:
            sections[name].pop()
            omitted += 1
        if omitted:
            sections[name].append(f"+{omitted} omitted")
    text = render()
    if len(text) > limit:
        marker = " … [brief truncated]"
        return (text[:max(0, limit - len(marker))] + marker)[:max(0, limit)]
    return text


def with_economics(menu: dict, results: list[dict], economics: Mapping | None, *, reconcile_loans: bool = False) -> dict:
    """Attach what each option is known to cost and displace (audit finding 3).

    ``bill`` is the item bill the operation last reported short of; without one, ``bill_known`` is False, so a
    missing bill never reads as "costs nothing" (the policy's scarce/starves_goal facts come from the bill).
    ``cell_lent``: the item's own mall cell is lent to make something else, so producing it waits on that loan.
    """
    bills = {}
    for r in material_results(results, (economics or {}).get("transactions")):
        for demand in _demand_bills(r):
            required = demand.get("required")
            if isinstance(required, Mapping):
                bills[_key(r)] = {i: int(n) for i, n in required.items()}
    from orchestrator.mall_control import raise_options
    from orchestrator.mall_construction import options as construction_options
    additions = raise_options(economics)
    additions += construction_options(economics)
    if reconcile_loans:
        from orchestrator.mall_reconciliation import options as reconciliation_options
        additions += reconciliation_options(economics)
    menu["options"].extend(additions)
    for option in additions:
        need = next((n for n in menu["needs"] if n["need_id"] == option["need_id"]), None)
        if need is None:
            need = {"need_id": option["need_id"], "condition": "available", "options": []}
            menu["needs"].append(need)
        need["options"].append(option["option_id"])
    loans = (economics or {}).get("loans")
    lent = {loan["lender"] for loan in loans or ()}
    capacity = (economics or {}).get("capacity") or {}
    starters = (economics or {}).get("starters")
    for option in menu["options"]:
        if option["family"] in PLATE_OPERATIONS and option.get("product") in PLATES:
            starter = None if starters is None else starters.get(PLATES[option["product"]].removesuffix("-ore"))
            option["features"]["starter_blocker"] = None if starter is None else starter["blocker"]
        if option["family"] == "wait":
            continue
        if option["family"] == "raise_stock_gate":
            option["bill"] = {}
            option["features"]["bill_known"] = True
            continue
        if option["family"] == "reconcile_mall_loan":
            option["features"]["bill_known"] = True  # Existing-cell transaction, not a construction bill.
            continue
        if option["family"] in POWER_OPERATIONS:
            continue  # Power bills are bound to the observed consumer by add_power_options.
        params = option["params"]
        bill = bills.get((option["family"], params.get("recipe") or params.get("item")))
        for tid, transaction in ((economics or {}).get("transactions") or {}).items():
            if (not transaction.get("error") and "remaining" in transaction
                    and option["family"] == "produce" and params.get("item") == transaction.get("target_item")):
                bill = transaction["remaining"]
                option["bill_owner"] = tid
        if bill is not None:
            option["bill"] = bill
        option["features"]["bill_known"] = bill is not None
        if option["family"] in ("produce", "mall_slot"):
            option["features"]["cell_lent"] = None if loans is None else option["product"] in lent
            option["features"]["borrow_blocked"] = bool(capacity.get("borrow_blocked")) if capacity else None
            option["features"]["lendable_cells"] = capacity.get("lendable")
    return menu


def add_consumer_options(menu: dict, facts: Mapping, results: list[dict], economics: Mapping,
                         stock: Mapping[str, int]) -> dict:
    """Offer existing batch operations when observed inputs cover one craft; construction is not previewed."""
    projects, networks = economics.get("projects"), facts.get("networks")
    if (not isinstance(projects, Mapping) or not isinstance(networks, Mapping) or not networks
            or any(not isinstance(project, Mapping) or not isinstance(project.get("reserved"), Mapping)
                   for project in projects.values())
            or any(not isinstance(network, Mapping) or not isinstance(network.get("items"), Mapping)
                   or not isinstance(network.get("reserved"), Mapping) for network in networks.values())):
        return menu
    counts = [project["reserved"] for project in projects.values()]
    counts.extend(part for network in networks.values() for part in (network["items"], network["reserved"]))
    if any(type(value) is not int or value < 0 for values in counts for value in values.values()):
        return menu
    from planners.recipe_data import LINE_RECIPES
    from training.laya_factory_status import accessible_stock
    reserved = sum((Counter(project["reserved"]) for project in projects.values()), Counter())
    available = accessible_stock(facts)
    free = {item: max(0, count - reserved.get(item, 0)) for item, count in available.items()}
    latest = {_key(result): result for result in results}
    slots = any(operation == "mall_slot" and result.get("ok") and result.get("code") == "producing"
                for (operation, _), result in latest.items())
    existing = {option["option_id"] for option in menu["options"]}
    for candidate in consumer_choices(facts, free, LINE_RECIPES) if slots else ():
        item = candidate["item"]
        option_id = f"op.produce.{item}"
        if option_id in existing:
            continue
        need_id = f"stock:{item}"
        menu["options"].append({"option_id": option_id, "family": "produce", "product": item,
            "need_id": need_id, "summary": f"produce consumer {item}",
            "params": {"item": item, "stock_target": stock.get(item, 0) + 1},
            "features": {"consumer_goal": True, "bill_known": False,
                         "active_loan_count": None if economics.get("loans") is None else len(economics["loans"])},
            "consumer_input_bill": candidate["input_bill"]})
        need = next((need for need in menu["needs"] if need["need_id"] == need_id), None)
        if need is None:
            need = {"need_id": need_id, "condition": "available", "options": []}
            menu["needs"].append(need)
        need["options"].append(option_id)
    return menu


def add_starter_retirement_facts(menu: dict, retirements: Mapping, recipes: Mapping) -> None:
    """Surface the current retry stage and mark existing choices that use stocked ingredients."""
    if not retirements:
        return
    stocked = set()
    for recipe, fact in retirements.items():
        provider = fact.get("provider") or {}
        if (fact["phase"] == "provider_stocked" and provider.get("logistic_coverage") is True
                and (provider.get("logistic_robots") or 0) > 0
                and (provider.get("stock") or {}).get(recipe, 0) > 0):
            stocked.add(recipe)
    for option in menu["options"]:
        item = option.get("product")
        if option["family"] == "retire_starter" and item in retirements:
            fact = retirements[item]
            phase = fact["phase"]
            option["features"]["starter_retirement_phase"] = phase
            if phase == "provider_stocked":
                provider = fact["provider"]
                held = provider["stock"]
                stock = ", ".join(f"{n} {name}" for name, n in sorted(held.items()))
                service = ""
                if provider["logistic_coverage"] is False:
                    service = ", outside logistic coverage"
                elif provider["logistic_robots"] == 0:
                    service = ", no logistic robots in network"
                option["summary"] += f" (provider holds {stock}{service})"
            elif phase == "provider_empty":
                option["summary"] += " (provider empty, check recovery storage)"
            elif phase == "targets_absent":
                option["summary"] += " (reconcile observed absence)"
        if option["family"] not in {"produce", "production_service"} or not stocked:
            continue
        preview = option.get("operation_preview") or {}
        loan = preview.get("active_loan") or {}
        if loan:
            ingredient_items = (preview.get("ingredient_bill") or {}).get("items") or {}
        else:
            ingredient_items = {row["name"] for row in (recipes.get(item) or {}).get("ingredients", ())
                                if row.get("type", "item") == "item" and row.get("name")}
        inputs = sorted(stocked.intersection(ingredient_items))
        if inputs:
            option["features"]["retiring_starter_recipe_inputs"] = inputs


def add_production_service_options(
    menu: dict, board: Mapping, facts: Mapping, *, shared_inputs: frozenset[str] | None = None,
) -> dict:
    from planners.recipe_data import LINE_RECIPES
    from planners.fluid_layouts import FLUID_RECIPES
    if shared_inputs is not None:
        board = {**board, "needs": [
            need for need in board.get("needs", ()) if (need.get("goal_required_per_s") or 0) > 0
            and shared_inputs.intersection(LINE_RECIPES.get(need.get("item"), {}).get("ingredients", ()))
        ]}
    for item in production_service_items(board, facts, LINE_RECIPES, FLUID_RECIPES):
        option_id, need_id = f"op.production_service.{item}", f"service:{item}"
        if any(option["option_id"] == option_id for option in menu["options"]):
            continue
        menu["options"].append({"option_id": option_id, "family": "production_service",
            "product": item, "need_id": need_id, "params": {"item": item},
            "summary": f"advance permanent production service for {item}",
            "features": {"goal_need": True, "bill_known": False,
                         "sustained_service_verified": False, "borrows": False}})
        menu["needs"].append({"need_id": need_id, "condition": "available", "options": [option_id]})
    return menu


def add_shared_intermediate_options(menu: dict, candidates: Mapping, results: list[dict]) -> None:
    latest = {r["params"]["item"]: r for r in results
              if r["operation"] == "production_service" and r.get("params", {}).get("shared_line") is True}
    for item in sorted(candidates.keys() | latest.keys()):
        evidence = candidates.get(item)
        last = latest.get(item, {})
        params = last.get("params", {})
        layout = (last.get("details") or {}).get("layout_sha256")
        if last.get("ok") or (evidence is None and not layout):
            continue
        if not layout:
            params = {"item": item, "shared_line": True, "minimum_machines": evidence["minimum_machines"]}
        option_id, need_id = f"op.production_service.shared.{item}", f"shared-service:{item}"
        menu["options"].append({"option_id": option_id, "family": "production_service",
            "product": item, "need_id": need_id, "params": params,
            "summary": f"commission shared {item} line ({params['minimum_machines']} machines)",
            "features": {"goal_need": bool(evidence and any(r["planned_required_per_s"]
                         for r in evidence["consumers"].values())), "bill_known": False,
                         "sustained_service_verified": False, "shared_line": True,
                         "shared_line_demand": evidence, "shared_line_layout_sha256": layout}})
        menu["needs"].append({"need_id": need_id, "condition": "available", "options": [option_id]})


def operation_faults(results: list[dict]) -> dict:
    """Separate expected blocks from hard faults; event counts are not run counts."""
    counts: dict[str, Counter] = {name: Counter() for name in ("blocked", "typed_fault", "untyped_fault")}
    for result in results:
        if result.get("ok"):
            continue
        code = result.get("code") or "missing_code"
        if code in {"tool_error", "untyped_stuck", "missing_code"}:
            group = "untyped_fault"
        elif result.get("classification") in {"bug", "safety", "invalid_plan"}:
            group = "typed_fault"
        elif (result.get("classification") == "intended_difficulty"
              or result.get("state") in {"supply_wait", "constructing", "waiting", "producing"}
              or code in {"material_shortage", "prerequisite_advanced"} or in_progress(code)):
            group = "blocked"
        else:
            group = "typed_fault"
        counts[group][code] += 1
    return {"event_counts": {name: dict(count) for name, count in counts.items()},
            "affected_run": {name: bool(count) for name, count in counts.items()}}


def fit_rules(guidelines: list[dict], brief_text: str, limit: int = CONTEXT_CHARS) -> list[dict]:
    """The doc rules that fit after the brief: hard rules always, soft ones in the loader's priority order."""
    import json
    room = limit - len(brief_text)
    kept = [g for g in guidelines if g.get("kind") == "hard"]
    kept_ids = {id(g) for g in kept}
    # Incremental exact JSON array length avoids O(R^2) json.dumps calls per decision.
    current_len = 2 if not kept else 2 + sum(len(json.dumps(g)) for g in kept) + 2 * (len(kept) - 1)
    for rule in (g for g in guidelines if g.get("kind") != "hard"):
        rule_len = len(json.dumps(rule))
        added = rule_len if not kept else rule_len + 2
        if current_len + added <= room:
            kept.append(rule)
            kept_ids.add(id(rule))
            current_len += added
    return [g for g in guidelines if id(g) in kept_ids]


def _last_of(results: list[dict], r: Mapping) -> bool:
    """r is the latest attempt of its operation (a failed major operation stays visible until retried)."""
    return next(x for x in reversed(results) if _key(x) == _key(r)) is r


def since_build(results: list[dict]) -> int:
    """Decisions since the last operation that put something into the world (a BUILT receipt)."""
    for back, r in enumerate(reversed(results)):
        if r.get("code") in BUILT:
            return back
    return len(results)


def repeat_fails(results: list[dict], key: tuple) -> int:
    """How many of this option's latest attempts, in a row, failed with the same code (capped at 3)."""
    attempts = [r for r in results if r["operation"] != "wait" and _key(r) == key]
    count = 0
    for r in reversed(attempts):
        # A success or a built stage ends the streak; so does a different failure.
        if r.get("ok") or r.get("code") in BUILT or r.get("code") != attempts[-1].get("code"):
            break
        count += 1
    return min(count, 3)


# Outcome details fields that name an item the outcome lacks or waits on (single names / bills).
BLOCKER_ITEM_FIELDS = ("item", "rung", "prerequisite", "predecessor", "target")
BLOCKER_BILL_FIELDS = ("required", "missing")


def blocker_items(result: Mapping) -> list[str]:
    """Items a refused or deferred outcome names in its own details (what it lacks or waits on)."""
    details = result.get("details") or {}
    items = {details[f] for f in BLOCKER_ITEM_FIELDS if isinstance(details.get(f), str)}
    for bill in [details.get(f) for f in (*BLOCKER_BILL_FIELDS, "blocked_inputs")] + [(details.get("slot_claim") or {}).get("required")]:
        if isinstance(bill, Mapping):
            items.update(bill)
    return sorted(items)


def blocker_unchanged(results: list[dict], key: tuple, stock: Mapping[str, int]) -> bool:
    """This option's latest attempt was refused or deferred and nothing it depended on has changed since.

    The remembered signature is the outcome's code plus the network stock of the items its details named
    (``blocker_stock``, recorded at the failure). The fact clears when any named item gained stock, when any
    operation since succeeded or put something into the world (tiles, power, slots and loans may have
    changed), or when the option itself succeeded. A failure recorded without ``blocker_stock`` (older
    checkpoint) cannot be re-derived and is not marked.
    """
    last = None
    for back, r in enumerate(reversed(results)):
        if r["operation"] != "wait" and _key(r) == key:
            last, later = r, results[len(results) - back:]
            break
    if last is None or last.get("ok") or last.get("code") in BUILT or "blocker_stock" not in last:
        return False
    if any(int(stock.get(item, 0)) > int(seen) for item, seen in last["blocker_stock"].items()):
        return False
    return not any((r.get("ok") and r["operation"] != "wait") or r.get("code") in BUILT for r in later)


def history_features(results: list[dict], key: tuple, family: str) -> dict:
    """What Laya's recent decisions say about one option (rules in docs/rl/laya_ops_guidelines.json weigh them)."""
    last = next((r for r in reversed(results) if r["operation"] != "wait"), None)
    return {"repeat_fails": repeat_fails(results, key),
            "after_success_same_family": bool(last and last.get("ok") and last["operation"] == family),
            "tried": any(r["operation"] != "wait" and _key(r) == key for r in results),
            "stuck": since_build(results) >= STUCK_DECISIONS}


def plates_in(item: str, recipes: Mapping, seen: frozenset = frozenset()) -> set[str]:
    """Plates an item's recipe chain consumes (iron gear -> iron plate; circuit -> iron and copper plate)."""
    if item in PLATES:
        return {item}
    recipe = recipes.get(item)
    if not recipe or item in seen:
        return set()
    return set().union(*(plates_in(i["name"], recipes, seen | {item}) for i in recipe.get("ingredients", [])))


def gated_plates(board: Mapping | None) -> dict[str, dict]:
    """Plates whose measured rate is far under their required rate with stock under the stocked window.

    Facts from the needs board only (the numbers STATUS prints); this never prescribes a remedy.
    A plate with stocked demand or without a measured rate is never gated, so a full mall that
    measures 0/s (laya_factory_status's blocked+stocked "satisfied") and an unmeasured starter
    phase stay ungated.
    """
    from training.laya_factory_status import STOCKED_SECONDS
    gates: dict[str, dict] = {}
    for need in (board or {}).get("needs") or ():
        item, required, measured = need.get("item"), need.get("required_per_s"), need.get("measured_per_s")
        numeric = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
        if (item not in PLATES or not numeric(required) or required <= 0 or not numeric(measured)):
            continue
        if measured < PLATE_GATE_SHARE * required and (need.get("stock") or 0) < required * STOCKED_SECONDS:
            gates[item] = {"measured_per_s": measured, "required_per_s": required, "stock": int(need.get("stock") or 0)}
    return gates


def without_families(menu: dict, families) -> dict:
    """Drop ``families`` options and their need references; every other option is untouched."""
    dropped = {o["option_id"] for o in menu.get("options") or () if o.get("family") in families}
    if not dropped:
        return menu
    return {**menu, "options": [o for o in menu["options"] if o["option_id"] not in dropped],
            "needs": [{**need, "options": [i for i in need.get("options") or () if i not in dropped]}
                      for need in menu.get("needs") or ()]}


def withhold_second_cells(menu: dict, waiting) -> dict:
    """ops_duplicate_cells_last: a second cell that cannot get a chest yet is not a choice.

    In a live check it was picked and refused up to 25 times, for 9.5% of one run.
    """
    dropped = {o["option_id"] for o in menu["options"] if o["family"] == "mall_slot" and o.get("product") in waiting}
    kept = [o for o in menu["options"] if o["option_id"] not in dropped]
    if not dropped or all(o["family"] == "wait" for o in kept):
        return menu
    needs = [{**need, "options": left} for need in menu["needs"]
             if (left := [i for i in need["options"] if i not in dropped])]
    return {**menu, "options": kept, "needs": needs}


def apply_terminal_extension_filter(menu: dict, *, enabled: bool = False,
                                    emit: Callable[[str], None] = lambda _line: None) -> dict:
    """Withhold terminally refused extensions until the blocker changes."""
    held = {
        option["option_id"] for option in menu["options"]
        if option["family"] == "extend"
        and (option.get("params") or {}).get("force_extend") is not True
        and option["features"].get("extension_retry_wait")
    }
    dropped = held | {
        option["option_id"] for option in menu["options"]
        if enabled and option["family"] == "extend"
        and (option.get("params") or {}).get("force_extend") is not True
        and option["features"].get("terminal_extension_block")
        and option["features"].get("blocker_unchanged")
    }
    if not dropped:
        return menu
    kept = [option for option in menu["options"] if option["option_id"] not in dropped]
    if all(option["family"] == "wait" for option in kept):
        if not held:
            return menu
        dropped = held
        kept = [option for option in menu["options"] if option["option_id"] not in dropped]
    needs = []
    for need in menu["needs"]:
        remaining = [option_id for option_id in need["options"] if option_id not in dropped]
        if remaining:
            needs.append({**need, "options": remaining})
    emit("TERMINAL EXTENSION FILTER: withheld " + ", ".join(sorted(dropped)))
    return {**menu, "options": kept, "needs": needs}


def apply_plate_capacity_gate(menu: dict, board: Mapping | None, recipes: Mapping | None, *,
                              enabled: bool = False,
                              emit: Callable[[str], None] = lambda _line: None) -> dict:
    """Withhold new-cell options that draw a starving plate (ops_plate_capacity_gate, default off).

    The plate's own lifecycle options, batch production through existing cells, retargets, raises,
    resumes and waits are never gated, so the plate keeps every route to recover. A menu that the
    gate would leave wait-only is returned untouched: the lever may slow construction, never
    manufacture a stall.
    """
    gates = gated_plates(board) if enabled else {}
    if not gates:
        return menu
    withheld: list[tuple[dict, set]] = []
    kept: list[dict] = []
    for option in menu.get("options") or ():
        if option.get("family") not in PLATE_GATE_NEW_CELL_FAMILIES:
            kept.append(option)
            continue
        # The steel seed always draws iron even before its recipe is observed.
        chain = plates_in(option.get("product") or (option.get("params") or {}).get("item"), recipes or {})
        if option.get("family") == "steel":
            chain = {"iron-plate"} | chain
        hit = chain & set(gates)
        if hit:
            withheld.append((option, hit))
        else:
            kept.append(option)
    held = withheld and all(option.get("family") == "wait" for option in kept)
    if held:  # Every non-wait option draws a starved plate: hold this decision's gate instead.
        emit("PLATE CAPACITY GATE (ops_plate_capacity_gate) HELD: every non-wait option draws a gated plate")
        menu["plate_capacity_gate"] = {"plates": gates, "withheld": [], "held": True}
        return menu
    if withheld:
        menu["options"] = kept
        withheld_ids = {option["option_id"] for option, _ in withheld}
        menu["needs"] = [
            {**need, "options": [oid for oid in need.get("options") or () if oid not in withheld_ids]}
            for need in menu.get("needs") or ()]
        menu["needs"] = [need for need in menu["needs"] if need.get("options") or need.get("need_id") == "wait"]
        starved = "; ".join(f"{plate} {facts['measured_per_s']:.3g}/{facts['required_per_s']:.3g}/s"
                            for plate, facts in sorted(gates.items()))
        names = [option["option_id"] for option, _ in withheld]
        shown = ", ".join(names[:5]) + (f" (+{len(names) - 5} more)" if len(names) > 5 else "")
        emit(f"PLATE CAPACITY GATE (ops_plate_capacity_gate): {starved} short -- withheld {shown}")
    menu["plate_capacity_gate"] = {"plates": gates,
                                   "withheld": [{"option_id": option["option_id"], "plates": sorted(plates)}
                                                for option, plates in withheld]}
    return menu


def saturated_feedstock(machines: list[Mapping], recipes: Mapping, stock: Mapping[str, int],
                        growable: tuple[str, ...]) -> dict[str, dict]:
    """Growable items whose machines all run flat out while another mall machine starves for them.

    Facts only: the item's machine count, how many consumers are starved, and its network stock (almost none).
    """
    found = {}
    for item in growable:
        own = [m for m in machines if m.get("recipe") == item]
        if not own or any(m.get("status") not in STATUS_BUCKETS["working"] for m in own):
            continue
        if int(stock.get(item, 0)) >= SATURATED_STOCK:
            continue
        starved = [m for m in machines if m.get("status") in STATUS_BUCKETS["starved"]
                   and any(i.get("name") == item for i in (recipes.get(m.get("recipe")) or {}).get("ingredients", ()))]
        if starved:
            found[item] = {"machines": len(own), "starved_consumers": len(starved)}
    return found


def service_construction_blocks(results: list[dict], stock: Mapping[str, int]) -> dict[str, dict]:
    """Production services whose last attempt was short of its construction bill and has not progressed.

    Re-picking a blocked service only re-enters the same bill. Hold it while the bill is unstocked
    *and* nothing improved since the failure; release as soon as any missing item gains stock. The
    missing items themselves are already offered by ``shortages``.
    """
    latest = {}
    for result in results:
        if _key(result)[0] == "production_service":
            latest[(result.get("params") or {}).get("item")] = result
    blocked = {}
    for item, result in latest.items():
        if not item or result.get("ok") or result.get("code") != "material_shortage":
            continue
        details = result.get("details") or {}
        available = details.get("available") or {}
        missing = {name: int(count) - int(available.get(name, 0))
                   for name, count in (details.get("required") or {}).items()}
        missing = {name: count for name, count in missing.items() if count > 0}
        if not missing:
            continue
        if any(int(stock.get(name, 0)) > int(available.get(name, 0)) for name in missing):
            continue  # the bill is being funded: retry
        blocked[item] = missing
    return blocked


def add_cable_capacity_option(menu: dict, board: Mapping, phase: Mapping, facts: Mapping,
                              results: list[dict] | None = None,
                              stock: Mapping[str, int] | None = None) -> dict:
    """Offer one permanent copper-cable capacity cell when the AC cell is input-starved on cable."""
    if phase.get("phase_id") not in {"C6", "S1"}:
        return menu
    need = next((n for n in board.get("needs") or () if n.get("item") == "advanced-circuit"), None)
    if not need or need.get("condition") != "input_starved":
        return menu
    if "copper-cable" not in (facts.get("recipes") or {}):
        return menu
    option_id = "op.production_service.copper-cable"
    if any(option["option_id"] == option_id for option in menu["options"]):
        return menu
    if "copper-cable" in service_construction_blocks(results or [], stock or {}):
        return menu
    menu["options"].append({"option_id": option_id, "family": "production_service",
        "product": "copper-cable", "need_id": "service:copper-cable",
        "params": {"item": "copper-cable", "stock_target": 40, "minimum_machines": 6,
                   "upgrade_bootstrap": True, "allow_promotion": True},
        "summary": "add a permanent copper-cable capacity cell",
        "features": {"goal_need": True, "bill_known": False, "sustained_service_verified": False}})
    menu["needs"].append({"need_id": "service:copper-cable", "condition": "available",
                          "options": [option_id]})
    return menu


def add_c6_consumer_options(menu: dict, phase: Mapping, facts: Mapping,
                            preserve_c6_consumer: bool = False) -> dict:
    """Offer the permanent consumer service while the C6 advanced-circuit goal is active."""
    active = phase.get("phase_id") in {"C6", "S1"}
    if preserve_c6_consumer:
        if _positive_production(facts, "productivity-module"):
            return menu
        active = active or (_positive_production(facts, "advanced-circuit")
                            or _positive_stock(facts, "advanced-circuit"))
    if not active:
        return menu
    catalog = facts.get("recipe_observations")
    recipe = catalog.get("productivity-module") if isinstance(catalog, Mapping) else None
    if not isinstance(recipe, Mapping) or recipe.get("enabled") is not True:
        return menu
    option_id = "op.production_service.productivity-module"
    # The generic service helper may have added this item first; replace it with the compact C6 cell
    # (one machine, no promotion, outside the bootstrap cap), or the params never reach the operation.
    menu["options"] = [option for option in menu["options"] if option["option_id"] != option_id]
    menu["options"].append({"option_id": option_id, "family": "production_service",
        "product": "productivity-module", "need_id": "service:productivity-module",
        "params": {"item": "productivity-module", "stock_target": 1, "minimum_machines": 1,
                   "upgrade_bootstrap": True, "allow_promotion": False,
                   "zero_provider": True, "machine_cap": 1},
        "summary": "build a permanent productivity-module consumer line",
        "features": {"goal_need": True, "bill_known": False, "sustained_service_verified": False}})
    menu["needs"].append({"need_id": "service:productivity-module", "condition": "available",
                          "options": [option_id]})
    return menu


def add_conversion_input_options(menu: dict, rows: list[dict]) -> None:
    """Keep acknowledged input work visible after the phase that bought the row."""
    replaced_params = [row["replaces_service_params"] for row in rows if row.get("replaces_service_params")]
    replaced = {o["option_id"] for o in menu["options"]
                if o["family"] == "production_service" and o["params"] in replaced_params}
    menu["options"] = [o for o in menu["options"] if o["option_id"] not in replaced]
    for need in menu["needs"]:
        need["options"] = [option_id for option_id in need["options"] if option_id not in replaced]
    for row in rows:
        item, layout = row["item"], row["layout_sha256"]
        if not row["actionable"]:
            continue
        option_id = f"op.resume_conversion_inputs.{item}.{layout}"
        need_id = f"service:{item}"
        menu["options"].append({
            "option_id": option_id, "family": "resume_conversion_inputs", "product": item,
            "need_id": need_id, "summary": f"complete input supply to the installed {item} line",
            "params": {"item": item, "layout_sha256": layout},
            "features": {"goal_need": True, "conversion_inputs_actionable": True},
            "operation_preview": row,
        })
        need = next((n for n in menu["needs"] if n["need_id"] == need_id), None)
        if need is None:
            need = {"need_id": need_id, "condition": "available", "options": []}
            menu["needs"].append(need)
        need["options"].append(option_id)
    if any(row["progressing"] and not row["actionable"] for row in rows):
        for option in menu["options"]:
            if option["family"] == "wait":
                option["features"]["constructing"] = True


def add_service_kit_facts(menu: dict, results: list[dict], stock: Mapping[str, int]) -> None:
    """Expose the last matching service refusal and whether the named inputs have changed."""
    latest = {_key(result): result for result in results if result["operation"] == "production_service"}
    for option in menu["options"]:
        if option["family"] != "production_service":
            continue
        key = _operation_key("production_service", option["params"])
        result = latest.get(key)
        if not result or result.get("ok") or result.get("params") != option["params"]:
            continue
        details = result.get("details") or {}
        if blocked := details.get("blocked_inputs"):
            option["features"].update(blocked_inputs=blocked, waiting=blocker_unchanged(results, key, stock))
        if result.get("code") != "material_shortage":
            continue
        available = details.get("available") or {}
        shortfall = {item: int(count) - int(available.get(item, 0))
                     for item, count in (details.get("required") or {}).items()
                     if int(count) > int(available.get(item, 0))}
        if not shortfall:
            continue
        stock_at = result.get("stock_at")
        option["features"].update(
            last_construction_shortfall=shortfall,
            last_construction_stage=details.get("stage"),
            service_kit_stock_unchanged=(all(int(stock.get(item, 0)) == stock_at[item] for item in shortfall)
                                         if stock_at is not None and shortfall.keys() <= stock_at.keys() else None),
        )


PLANNED_PLASTIC_SOURCE = "laya_ops_runner.status_board.required_per_s"


def planned_plastic_rate(board: Mapping | None) -> float | None:
    """The plastic-bar rate (bars/s) the status board plans for, as STATUS prints it; None when not planned."""
    need = next((n for n in (board or {}).get("needs", ()) if n.get("item") == "plastic-bar"), None)
    rate = None if need is None else need.get("required_per_s")
    return round(float(rate), 4) if isinstance(rate, (int, float)) and not isinstance(rate, bool) and rate > 0 else None


def scale_oil_option(board: Mapping, machines: list[Mapping] | None, last: Mapping | None) -> dict | None:
    """Offer additive oil growth for planned petroleum demand past the standing opening."""
    from planners.pumpjack_siting import BASIC_PETROLEUM_PER_REFINERY, OPENING_PLASTIC_COUNT, OPENING_REFINERY_COUNT

    need = next((need for need in board["needs"] if need["item"] == "petroleum-gas"), {})
    required = need.get("required_per_s") or 0
    opening_capacity = OPENING_REFINERY_COUNT * BASIC_PETROLEUM_PER_REFINERY
    if required <= opening_capacity:
        return None
    observed = machines or ()
    refineries = sum(machine.get("name") == "oil-refinery" and machine.get("recipe") == "basic-oil-processing"
                     for machine in observed)
    plastic = [machine for machine in observed if machine.get("recipe") == "plastic-bar"
               and machine.get("name") == "chemical-plant"]
    if (refineries < OPENING_REFINERY_COUNT or len(plastic) < OPENING_PLASTIC_COUNT
            or not any(machine.get("status") in STATUS_BUCKETS["working"] or (machine.get("products_finished") or 0) > 0
                       for machine in plastic)):
        return None
    if last and last.get("code") in {"scale_oil_capacity_sufficient", "scale_oil_corridor_full"}:
        if (last.get("params") or {}).get("required_petroleum_per_s") == required:
            return None
    return {"option_id": "op.scale_oil", "family": "scale_oil", "product": "petroleum-gas",
            "need_id": "fluid:petroleum-gas", "summary": f"scale oil toward {required:g}/s petroleum gas",
            "params": {"required_petroleum_per_s": required},
            "features": {"goal_need": (need.get("goal_required_per_s") or 0) > 0,
                         "required_petroleum_per_s": required, "opening_petroleum_capacity_per_s": opening_capacity,
                         "observed_refineries": refineries}}


def declare_plastic_target(session: Any, board: Mapping | None, declared: dict) -> None:
    """Record the planned plastic rate in the game for strict C5 (c5-v2 and later); measurement only, never fatal.

    ``declared`` holds the last rate written by this process so an unchanged plan costs no RCON write.
    """
    rate, client = planned_plastic_rate(board), getattr(session, "client", None)
    if rate is None or client is None or declared.get("rate") == rate:
        return
    from orchestrator.checkpoint_observer import declare_planned_rate
    try:
        if declare_planned_rate(client, "plastic-bar", rate, PLANNED_PLASTIC_SOURCE) is not None:
            declared["rate"] = rate
    except Exception:  # noqa: BLE001 -- a failed declaration leaves C5 unknown, never stops the run
        pass


# A promotion refusal that only new demand can change; any other failed attempt is still under way (resume).
STEEL_PROMOTION_TERMINAL = frozenset({"steel_promotion_within_seed", "steel_promotion_no_seed"})


def steel_promotion_option(results: list[dict], last_code: str, stock: Mapping[str, int] | None,
                           short: Mapping[str, int], levels: Mapping[str, int], transactions: Mapping | None,
                           prerequisites: Mapping[str, dict], *, forecast_rate=0.0) -> dict | None:
    """ops_steel_demand_unlocks_promotion: once the seed stands, offer its promotion to the six-furnace district.

    Offered for real unmet steel demand (a bill's shortfall, a selected transaction's missing steel, a named
    prerequisite) or to resume a promotion whose last attempt is still under way, until one succeeds. The
    tooling weighs the target against the seed's capacity and the iron line and refuses typed
    (``needs_extend`` names iron-plate), so the menu carries the demand, never the decision.
    """
    steel = [r for r in results if r["operation"] == "steel"]
    if not any(r.get("ok") for r in steel) or any(r.get("ok") and (r.get("params") or {}).get("promote")
                                                  for r in steel):
        return None
    have = int((stock or {}).get("steel-plate", 0))
    missing = int(short.get("steel-plate", 0))
    target = int(levels.get("steel-plate", have + missing)) if missing > 0 else 0
    for transaction in (transactions or {}).values():
        lack = 0 if transaction.get("error") or transaction.get("complete") else int(
            (transaction.get("missing") or {}).get("steel-plate", 0))
        if lack > 0:
            missing = max(missing, lack)
            target = max(target, int((transaction.get("stock_levels") or {}).get("steel-plate", have + lack)))
    named = prerequisites.get("steel-plate")
    if named and int(named["target"]) > have:
        missing = max(missing, int(named["target"]) - have)
        target = max(target, int(named["target"]))
    # Price the next horizon once. Do not add a second claim for the same bill.
    projected = math.ceil(forecast_rate * 300)
    if projected > have:
        target = max(target, projected)
        missing = max(missing, projected - have)
    last = steel[-1]
    attempt = last.get("params") or {}
    resuming = bool(attempt.get("promote")) and not last.get("ok") and last.get("code") not in STEEL_PROMOTION_TERMINAL
    if missing <= 0 and not resuming:
        return None
    if resuming:
        target = max(target, int(attempt.get("stock_target") or 0))
    return {"option_id": "op.steel.promote", "family": "steel", "product": "steel-plate",
            "need_id": "stock:steel-plate",
            "summary": f"promote the steel seed to the six-furnace district for {target} steel",
            "params": {"stock_target": max(1, target), "promote": True},
            "features": {"goal_need": missing > 0, "last_code": last_code, "waiting": in_progress(last_code),
                         "steel_missing": missing, "resuming": resuming,
                         **({"steel_forecast_per_s": forecast_rate} if forecast_rate else {})}}


def observed_imported_mall(manifest: Mapping, facts: Mapping, economics: Mapping) -> bool:
    """An imported world can have a standing mall before this controller holds any receipts."""
    return ((manifest.get("checkpoint_lineage") or {}).get("origin") == "unverified"
            and manifest.get("production_authority") is False
            and facts.get("observation_scope") == "deterministic_operations"
            and (facts.get("surface"), facts.get("force")) == ("nauvis", "player")
            and type(facts.get("tick")) is int and bool(facts.get("mods"))
            and any(isinstance(cell, Mapping) and cell.get("standing") is True
                    and cell.get("anchor") is False and cell.get("loaned") is False
                    and (cell.get("surface"), cell.get("force")) == ("nauvis", "player")
                    and cell.get("unit_number") and cell.get("requester_unit_number")
                    for cell in economics.get("cells") or ()))


STARTER_PLATES = {"iron": "iron-plate", "copper": "copper-plate", "stone": "stone-brick"}


def observed_starters(starter_facts: Mapping | None) -> dict[str, bool]:
    """Plate -> the acceptance sample observes its starter ready (present, healthy and producing)."""
    return {plate: ((starter_facts or {}).get(name) or {}).get("blocker") == "ready"
            for name, plate in STARTER_PLATES.items()}


def add_power_options(menu: dict, board: Mapping, local: Mapping, results: list[dict],
                      stock: Mapping, tick: int | None) -> None:
    """Expose existing power operations from the native consumer and grid sample."""
    grids = local.get("grids") or {}
    candidates = {}
    by_item = {item: list(rows) for item, rows in (local.get("machines") or {}).items()}
    # A drill is a power consumer, not another assembler for the delivery census.
    for consumer in local.get("remote_consumers") or ():
        item = consumer["item"]
        by_item.setdefault(item, []).append(consumer)
    for item, machines in sorted(by_item.items()):
        consumers = [consumer for machine in machines
                     for consumer in (machine, *(machine.get("inserters") or {}).values())]
        for consumer in sorted(consumers, key=lambda row: (row["position"]["x"], row["position"]["y"])):
            grid_id = consumer.get("grid")
            grid = grids.get(grid_id, {})
            satisfaction = grid.get("satisfaction")
            status = consumer.get("status")
            position = consumer["position"]
            point = (position["x"], position["y"])
            if grid_id is None and status in {"no_power", "not_plugged_in_electric_network"}:
                operation = "power_bridge"
            elif grid.get("has_generation") is False and satisfaction != 1:
                operation = "power_bridge"
            elif (grid.get("has_generation") is True
                  and (grid.get("requested_load_w") or 0) > 0
                  and satisfaction is not None and 0 <= satisfaction < 1):
                if "brownout" in grid and not grid["brownout"].get("sustained"):
                    if not (grid.get("steady_deficit") or {}).get("sustained"):
                        continue
                operation = "bootstrap_steam"
            elif grid.get("has_generation") is True and (grid.get("steady_deficit") or {}).get("sustained"):
                # The operation measures a minute of load itself and refuses without a real deficit.
                operation = "bootstrap_steam"
            else:
                continue
            # One operation can repair the same grid for every consumer on it.
            candidates.setdefault((operation, grid_id if grid_id is not None else point),
                                  (item, point, status, grid_id, grid))
    bridges = local.get("stranded_bridges") or {}
    for grid_id, bridge in bridges.items():
        # Re-enter the exact owned pole, not a nearby machine or a fresh mine.
        candidates["power_bridge", grid_id] = (bridge["item"], bridge["point"], "no_power", grid_id, grids[grid_id])
    if not candidates:
        return

    goal = {need["item"] for need in board["needs"] if (need.get("goal_required_per_s") or 0) > 0}
    last_attempts = {}
    for result in results:
        details = result.get("details") or {}
        if result["operation"] in POWER_OPERATIONS:
            last_attempts[_key(result)] = result
        elif details.get("stage") == "power_bridge" and details.get("consumer_position"):
            last_attempts[("power_bridge", tuple(details["consumer_position"]))] = result

    needs = {need["need_id"]: need for need in menu["needs"]}
    for (operation, _), (item, (x, y), status, grid_id, grid) in candidates.items():
        key = (operation, (x, y))
        previous = last_attempts.get(key, {})
        continuation = bridges.get(grid_id) if operation == "power_bridge" else None
        if continuation and (not previous or previous.get("tick", -1) < continuation["receipt"]["tick"]):
            previous = continuation["receipt"]
        details = previous.get("details") or {}
        demand = next(_demand_bills(previous), {})
        required = demand.get("required")
        available = demand.get("available") or {}
        code = last_codes([previous], tick)[_key(previous)] if previous else "new"
        features = {
            **history_features(results, key, operation),
            **grid,
            "machine_grid": grid_id, "consumer_status": status, "power_sample_tick": local.get("tick"),
            "goal_need": item in goal, "last_code": code, "waiting": in_progress(code),
            "unchanged_failure": bool(previous and unchanged_failures([previous], stock)),
            "blocker_unchanged": blocker_unchanged(results, key, stock),
            "bill_known": bool(required),
        }
        if continuation:
            receipt = continuation["receipt"]
            prefix = receipt["details"]
            features.update(tried=True, bridge_prefix=prefix["submitted_plan_sha256"],
                            bridge_prefix_tick=receipt["tick"], bridge_pole=continuation["pole"],
                            disconnected_units=sorted(continuation["units"]),
                            remaining_bridge_bill=prefix["remaining_bridge_bill"])
            if "machine_pair" in continuation:
                features["bridge_machine_pair"] = continuation["machine_pair"]
        if previous and not previous.get("ok"):
            features["last_attempt_tick"] = previous.get("tick")
            features.update({name: details[name] for name in (
                "prerequisite", "coal_source", "water_source", "coal_destination", "remaining_bridge_bill",
            ) if name in details})
        if required:
            features.update(
                last_construction_stage=demand.get("stage"),
                last_construction_shortfall={item: count - available.get(item, 0)
                                             for item, count in required.items() if count > available.get(item, 0)},
            )
        option_id = f"op.{operation}.{x},{y}"
        need_id = f"item:{item}"
        option = {
            "option_id": option_id, "family": operation, "need_id": need_id, "product": item,
            "summary": f"{operation} for {item} at ({x}, {y})", "params": {"x": x, "y": y},
            "features": features,
        }
        if required:
            option["bill"] = required
        if need_id not in needs:
            needs[need_id] = {"need_id": need_id, "condition": "available", "options": []}
            menu["needs"].append(needs[need_id])
        needs[need_id]["options"].append(option_id)
        menu["options"].append(option)


def project_construction_targets(projects):
    """Recover open bills even after an unrelated operation supersedes a refusal.

    Held stock is already in the provider census. Count it once, and only
    reopen products with a balanced, still-missing owner bill.
    """
    held, gaps = Counter(), Counter()
    for project in projects.values():
        if project.get("active") is not True or project.get("error"):
            continue
        reserved = project.get("reserved") or {}
        held.update({k: n for k, n in reserved.items() if type(n) is int and n > 0})
        if project.get("state") != "supply_wait":
            continue
        for item, missing in (project.get("missing") or {}).items():
            allocated = reserved.get(item, 0)
            required = (project.get("required") or {}).get(item)
            if (type(missing) is int and missing > 0 and type(allocated) is int and allocated >= 0
                    and type(required) is int and allocated + missing == required):
                gaps[item] += missing
    return {item: held[item] + missing for item, missing in gaps.items()}


def construction_inputs(targets, recipes, stock, eligible):
    """Price one outstanding network bill through the solid mall recipes.

    Different ghosts can need the same input. Reserve direct demand first,
    share stock across parents and round up once per product, including belts.
    """
    levels = Counter(targets)
    parents = {}
    # Visit parents before inputs so shared dependencies see their full bill.
    order, visited = [], set()

    def visit(item, path):
        if item in path:
            return False
        if item in visited:
            return True
        for part in recipes[item].get("ingredients", ()):
            child = part["name"]
            if eligible(child) and not visit(child, path | {item}):
                return False
        order.append(item)
        visited.add(item)
        return True

    if not all(visit(item, set()) for item in sorted(targets)):
        return {}, {}
    for item in reversed(order):
        missing = levels[item] - stock.get(item, 0)
        if missing <= 0:
            continue
        recipe = recipes[item]
        crafts = math.ceil(missing / recipe["product_amount"])
        for part in recipe.get("ingredients", ()):
            child = part["name"]
            if child not in visited:
                continue
            count = math.ceil(crafts * part["amount"])
            levels[child] += count
            parents.setdefault(child, set()).add(item)
    return {item: levels[item] for item in parents if levels[item] > stock.get(item, 0)}, parents


def add_provider_pressure(menu, economics, packets, refineries):
    """Attach a soft comparison only where the chest cost has an identified basis."""
    from orchestrator.logistic_chest_budget import provider_pressure

    pressure = provider_pressure(economics)
    if pressure is None:
        return
    recorded = pressure["recorded"]
    need = sum(recorded.values()) + pressure["projected"]
    chest = "passive-provider-chest"
    for option in menu["options"]:
        item, family = option.get("product"), option["family"]
        features = option["features"]
        if item in pressure["borrowed"] or not item:
            continue
        packet = packets.get(option["option_id"]) or {}
        owner = packet.get("owner")
        project = economics["projects"].get(owner) or {}
        duplicate = False
        growth = False
        if project.get("active") and project.get("required", {}).get(chest, 0):
            cost = project["missing"].get(chest, 0)
            basis = "current_project"
            duplicate = (family in {"grow", "produce", "production_service", "mall_slot"}
                         and project.get("target_item") == item and item in pressure["standing"])
        elif (family == "extend" and features.get("smelter_only") and not features.get("needs_extend_for")
              and (features.get("plate_condition") == "satisfied"
                   or (not features.get("goal_need") and not features.get("plate_condition")))
              and not features.get("reserved_growth_ready") and item in refineries
              and not refineries[item].get("refinery_growth_target")
              and refineries[item].get("capacity", {}).get("smelter_only_target") == features["refinery_growth_target"]
              and f"prepare_{item}_refinery_growth" not in economics["projects"]):
            # The new outlet is installed before the previous provider is retired.
            cost, basis, growth = 1, "new_refinery_outlet", True
        else:
            continue
        margin = pressure["free"] - need - cost + recorded.get(owner, 0)
        features.update(provider_free=pressure["free"], provider_dependency_estimate=need,
                        provider_cost=cost, provider_cost_basis=basis, provider_margin=margin,
                        provider_competition=bool(cost and need and margin < 0 and (duplicate or growth)))


def prioritize_orders(menu, economics, recipes=None, machines=()):
    """Distinguish unfinished construction from an already covered production request."""
    choices = {o["product"]: o for o in menu["options"] if o["family"] == "produce"}
    construction = set()
    handoffs = {}
    for item, option in choices.items():
        f = option["features"]
        f.pop("queue_priority", None)
        if f.get("construction_shortfall") or f.get("construction_ghost_target") or f.get("construction_input_for"):
            construction.add(item)
        for parent in f.get("prerequisite_for", ()):
            family, _, product = parent.partition(":")
            if family == "produce" and product in choices and product != item:
                handoffs.setdefault(product, set()).add(item)

    # A typed handoff can reach beyond the solid recipe graph.
    pending = list(construction)
    while pending:
        for child in handoffs.get(pending.pop(), ()):
            if child not in construction:
                construction.add(child)
                pending.append(child)

    def target_for(item):
        option = choices[item]
        return option["features"].get("construction_target", option["params"]["stock_target"])

    covered = set()
    # A working belt-fed science machine cannot fill a mall order. Only
    # credit a matching standing mall unit with enough gate headroom.
    working = {m["unit_number"]: m.get("recipe") for m in machines or ()
               if m.get("unit_number") and m.get("status") == "working"}
    for cell in economics.get("cells") or ():
        item, gate = cell.get("recipe"), cell.get("gate")
        if (item in construction and cell.get("standing") and not cell.get("loaned")
                and working.get(cell.get("unit_number")) == item and isinstance(gate, Mapping)
                and gate.get("signal") == item and gate.get("comparator") == "<"
                and type(gate.get("constant")) is int
                and gate["constant"] >= target_for(item)):
            covered.add(item)
    for loan in economics.get("loans") or ():
        step = loan.get("step_recipe")
        if (not step or loan.get("current_recipe") != step or loan.get("machine_status") != "working"
                or loan.get("releasing") or loan.get("ready_reason")):
            continue
        required, done = loan.get("step_required_crafts"), loan.get("step_completed_crafts")
        for item, target in ((loan.get("making"), loan.get("production_target")), (step, loan.get("step_target"))):
            if item not in choices or type(target) is not int or target < target_for(item):
                continue
            f = choices[item]["features"]
            # A batch's original target can outlive the items already consumed
            # elsewhere. Credit only the crafts it still has left to run.
            if item == step and type(required) is int and type(done) is int:
                amount = (recipes or {}).get(item, {}).get("product_amount") or 1
                if max(0, required - done) * amount < f.get("construction_shortfall", 1):
                    continue
            covered.add(item)

    for item, option in choices.items():
        f = option["features"]
        if item in handoffs or f.get("awaiting_supply_options"):
            f["queue_priority"] = "awaiting_input"
        elif item in covered or (f.get("recent_producing") and item not in construction):
            f["queue_priority"] = "in_progress"
        elif item in construction:
            f["queue_priority"] = "construction"
        elif f.get("prerequisite_for"):
            f["queue_priority"] = "needed"


def compile_options(board: Mapping, results: list[dict], tick: int | None = None, recipes: Mapping | None = None,
                    stock: Mapping[str, int] | None = None, machines: list[Mapping] | None = None,
                    growable: tuple[str, ...] = (), enabled_recipes: Mapping | None = None,
                    transactions: Mapping | None = None, foundations: Mapping | None = None,
                    *, starters: Mapping | None = None,
                    filter_fluid_shortages: bool = False, steel_promotion: bool = False,
                    scale_oil: bool = False, force_extend: bool = False,
                    construction_projects: Mapping | None = None, project_inputs: bool = False,
                    refinery_outputs: Mapping | None = None,
                    plate_forecast: Mapping | None = None, mall_forecast: Mapping | None = None,
                    starter_retirements: Mapping | None = None,
                    research_supply_requests: Mapping | None = None,
                    dedicated_products: frozenset[str] | set[str] = frozenset(),
                    construction_networks: Mapping | None = None, construction_queue: bool = False,
                    current_construction_batch: bool = False, steel_forecast_rate: float = 0.0,
                    imported_mall_observed: bool = False,
                    compact_mall_retry_available: Callable[[Mapping], bool] | None = None,
                    local: Mapping | None = None, science_source_retry: bool = False) -> dict:
    """Operations worth offering now, each tagged with the need it serves and the facts rules weigh.

    ``foundations`` (plate -> observed ready) advances a plate past "starter" when the world shows its foundation
    delivering, even if the foundation operation itself last returned a wait. ``starters`` (plate -> observed
    ready) does the same for a starter this run attempted.
    """
    conditions = {n["item"]: n["condition"] for n in board["needs"]}
    unmet = {item for item, condition in conditions.items() if condition != "satisfied"}
    goal = {n["item"] for n in board["needs"] if (n.get("goal_required_per_s") or 0) > 0}
    current_materials = material_results(results, transactions)
    stuck = unchanged_failures(current_materials, stock or {})
    sources: dict[str, set] = {}
    stages, codes, short = plate_stages(results), last_codes(results, tick), shortages(current_materials, sources)
    # Bots can finish a starter after its operation returned a wait (live s206151: stone-brick's starter waited
    # on roboport coverage, then produced 2228 bricks while oil-refinery, which needs them, was never offered).
    attempted = {(r.get("params") or {}).get("recipe") for r in results if r.get("operation") == "starter"}
    for plate, ready in (starters or {}).items():
        if ready is True and plate in attempted and stages.get(plate, "none") == "none":
            stages[plate] = "starter"
    for plate, ready in (foundations or {}).items():
        if ready is True and stages.get(plate) == "starter":
            stages[plate] = "foundation"
    unfinished = {item for item, row in (refinery_outputs or {}).items()
                  if row.get("source_tick") == tick and not row.get("refinery_growth_target")
                  and row.get("installation", {}).get("complete") is False}
    for plate, observation in (refinery_outputs or {}).items():
        if (observation.get("source_tick") == tick and plate not in unfinished and
                (observation.get("refinery_growth_target") or observation.get("capacity", {}).get("smelter_only_target"))):
            stages[plate] = "foundation"
    prerequisites = named_prerequisites(results)
    for item, demand in prerequisites.items():
        sources.setdefault(item, set()).update(parent.split(":", 1)[1] for parent in demand["parents"])
    extend_needs = extend_requests(results, tick=tick, retain_pending=science_source_retry)
    for plate in PLATES.keys() & prerequisites.keys():
        demand = prerequisites[plate]
        if demand.get("supplier_input"):
            consumers = [parent.split(":", 1)[1] for parent in demand["parents"]]
            extend_needs[plate] = sorted(set(extend_needs.get(plate, ())) | set(consumers))
    for tx in (transactions or {}).values():
        if not tx.get("error") and tx.get("target_item"):
            for item in tx.get("missing", {}):
                sources.setdefault(item, set()).add(tx["target_item"])
    # A bill item or named prerequisite serves the same goals as the consumer it unblocks.
    # This is dependency evidence for the existing rules, not a new recipe priority or policy weight.
    changed = True
    while changed:
        changed = False
        for parents in sources.values():
            before = len(parents)
            parents.update(*(sources.get(parent, set()) for parent in tuple(parents)))
            changed |= len(parents) != before
    waiting = any(in_progress(c) for c in codes.values())
    # A mall batch or loan is under way: asking for other items makes the loans preempt each other.
    batch_active = any(in_progress(code) for (operation, _), code in codes.items() if operation in ("produce", "mall_slot"))
    options = []
    # A foundation reserves its whole bill when placed (earmarked), including the drills a starter needs, so
    # foundations wait until the iron and copper starters stand (docs/deterministic/planning.md: startup builds
    # the starters before any mine-to-refinery foundation).
    # Pre-index history once so long runs stay O(N + M) instead of scanning results per option.
    by_key: dict[tuple, list[dict]] = {}
    by_need: dict[Any, list[dict]] = {}
    last_all_by_key: dict[tuple, dict] = {}
    last_idx_by_key: dict[tuple, int] = {}
    retired_plates: set[str] = set()
    steel_made = False
    grow_seen: list[dict] = []
    last_non_wait: dict | None = None
    last_progress_idx = -1
    for idx, r in enumerate(results):
        key = _key(r)
        last_all_by_key[key] = r
        op = r["operation"]
        if op == "retire_starter" and r.get("ok") and (r.get("result") or {}).get("lifecycle") == "released":
            plate_name = (r.get("params") or {}).get("recipe")
            if plate_name:
                retired_plates.add(plate_name)
        elif op == "steel" and r.get("ok"):
            steel_made = True
        elif op == "grow":
            grow_seen.append(r.get("params") or {})
        if op != "wait":
            last_non_wait = r
            by_key.setdefault(key, []).append(r)
            last_idx_by_key[key] = idx
            by_need.setdefault(r.get("need_id"), []).append(r)
            if r.get("ok"):
                last_progress_idx = idx
        if r.get("code") in BUILT:
            last_progress_idx = idx
    since_build_count = since_build(results)
    stuck_now = since_build_count >= STUCK_DECISIONS

    starters_done = {"iron-plate", "copper-plate"} <= {p for p, s in stages.items() if s != "none"}
    remedies = extend_remedies(extend_needs, stages, starters_done)
    projects = construction_projects or {}
    for plate, ore in PLATES.items():
        output = (refinery_outputs or {}).get(plate)
        preview = (plate_forecast or {}).get(plate) if output and output.get("source_tick") == tick else None
        growth_target = None
        if output and output.get("source_tick") == tick:
            growth_target = output.get("refinery_growth_target") or output.get("capacity", {}).get("smelter_only_target")
        # Hard lifecycle order of the tooling (its ledgers break otherwise): starter -> foundation -> extend,
        # and retiring the starter once the foundation stands.
        legal = {"none": ("starter",), "starter": ("foundation",) if starters_done else (),
                 "foundation": ("extend",) + (() if plate in retired_plates else ("retire_starter",))}[stages.get(plate, "none")]
        if plate in (starter_retirements or {}) and "retire_starter" not in legal:
            # A selected teardown can survive a runner that lost its earlier foundation receipts.
            legal = tuple(operation for operation in legal if operation == "extend") + ("retire_starter",)
        # A working drill count or furnace census cannot prove that the
        # submitted line has all its splitters, arms and transport in place.
        if plate in unfinished:
            legal = tuple(operation for operation in legal if operation not in {"starter", "extend"})
        growth_owners = [f"prepare_{plate}_refinery_growth"]
        mine_owner = f"mining_{ore}"
        last_extend = last_all_by_key.get(("extend", plate), {})
        # A mine bill can also belong to initial construction or another operation.
        # Resume it here only if this extension last reported the same shortage.
        if last_extend.get("code") == "material_shortage" and (last_extend.get("details") or {}).get("stage") == mine_owner:
            growth_owners.append(mine_owner)
        reserved_growth_ready = any(project.get("active") is True and project.get("state") == "ready"
                                    for owner in growth_owners if (project := projects.get(owner)))
        if plate not in unmet and ore not in unmet:
            # Retiring a starter is lifecycle cleanup, not production, so it outlives the plate's goal (live
            # 2026-10-15: once C4's board held only plastic, the iron starter was never retired). A step a
            # typed needs_extend names stays too: its consumer's demand is not on the board.
            legal = tuple(operation for operation in legal
                          if operation == "retire_starter" or (operation, plate) in remedies
                          or (operation == "extend" and (reserved_growth_ready or growth_target or preview)))
        for operation in legal:
            features = {"plate_stage": stages.get(plate, "none"), "last_code": codes.get((operation, plate), "new"),
                        "goal_need": plate in goal or bool(sources.get(plate, set()) & goal),
                        # The tooling said it waits on bots or coverage: retry after a wait, not at once.
                        "waiting": in_progress(codes.get((operation, plate))),
                        "unchanged_failure": (operation, plate) in stuck}
            if operation == "extend" and plate in conditions:
                features["plate_condition"] = conditions[plate]
            if operation == "extend" and preview:
                features.update(goal_need=True, science_plate_forecast=preview)
            if operation == "extend" and reserved_growth_ready:
                features["reserved_growth_ready"] = True
            if operation == "extend" and growth_target is not None:
                # A paid cutover survives a drop in ore. It does not prove
                # fresh smelting capacity would increase plate throughput.
                if output.get("refinery_growth_target"):
                    features["refinery_cutover_pending"] = True
                if output.get("capacity", {}).get("smelter_only_target") == growth_target:
                    features["smelter_only"] = True
                features["refinery_growth_target"] = growth_target
            if (operation, plate) in remedies:
                features["needs_extend_for"] = remedies[(operation, plate)]
            last_op = last_all_by_key.get((operation, plate))
            if last_op is not None and not last_op.get("ok") and last_op.get("code") == "district_expansion_unbuildable":
                # Typed and terminal for this district: re-picking it cannot change the outcome.
                features["unbuildable_cause"] = (last_op.get("details") or {}).get("cause") or "untyped"
            params = {"recipe": plate}
            if operation == "extend" and force_extend:
                params["force_extend"] = True
            option = {
                "option_id": f"op.{operation}.{plate}", "family": operation, "product": plate,
                "need_id": f"item:{plate}", "summary": f"{operation} {plate}", "params": params,
                "features": features}
            if operation == "extend":
                source_tick = output.get("source_tick") if output else None
                age = tick - source_tick if tick is not None and source_tick is not None else None
                option["refinery_output"] = None if output is None else {**output, "source_age_ticks": age}
                features["refinery_full_output_furnaces"] = output["full_output_furnaces"] if age == 0 else None
            options.append(option)
    # Steel: the poles every foundation and power bridge needs are made from it. Fence the seed's poles first,
    # then build the seed once the iron foundation stands (the tooling's own order).
    if not steel_made and codes.get(("reserve_steel_seed", None)) != "ok":
        options.append({"option_id": "op.reserve_steel_seed", "family": "reserve_steel_seed", "product": "steel-plate",
                        "need_id": "stock:steel-plate", "summary": "fence the steel starter's poles",
                        "params": {}, "features": {"goal_need": True}})
    steel_preflight = preflight_restock_targets(last_all_by_key.get(("steel", None), {}), construction_projects)
    steel_missing = {item: target - (stock or {}).get(item, 0) for item, target in steel_preflight.items()
                     if target > (stock or {}).get(item, 0)}
    if not steel_made and stages.get("iron-plate") == "foundation" and not steel_missing:
        options.append({"option_id": "op.steel", "family": "steel", "product": "steel-plate",
                        "need_id": "stock:steel-plate", "summary": "build the compact steel seed", "params": {},
                        "features": {"goal_need": True, "last_code": codes.get(("steel", None), "new"),
                                     "waiting": in_progress(codes.get(("steel", None)))}})
    if steel_promotion:
        promotion = steel_promotion_option(results, codes.get(("steel", None), "new"), stock, short,
                                           shortage_levels(current_materials), transactions, prerequisites,
                                           forecast_rate=steel_forecast_rate)
        if promotion is not None:
            options.append(promotion)
    if scale_oil:
        oil = scale_oil_option(board, machines, last_all_by_key.get(("scale_oil", None)))
        if oil is not None:
            options.append(oil)
    # Standing bootstrap-mall slots (gear, cable, circuit, belt): which first is Laya's choice. Legal once the
    # starters for every plate in the item's chain exist; while a goal plate is short of materials they serve it.
    from orchestrator.baseline_production import baseline_build_order
    started = {plate for plate, stage in stages.items() if stage != "none"}
    goal_blocked = any(src & goal for src in sources.values())
    for item in baseline_build_order():
        chain = plates_in(item, recipes or {})
        if codes.get(("mall_slot", item)) != "ok" and chain and chain <= started and (
                not recipes or obtainable(recipes, item, stock or {})):
            last_slot = last_all_by_key.get(("mall_slot", item))
            options.append({
                "option_id": f"op.mall_slot.{item}", "family": "mall_slot", "product": item, "need_id": f"stock:{item}",
                "summary": f"mall slot for {item}", "params": {"item": item},
                "features": {"last_code": codes.get(("mall_slot", item), "new"),
                             "waiting": in_progress(codes.get(("mall_slot", item))),
                             "unchanged_failure": ("mall_slot", item) in stuck, "batch_active": batch_active,
                             "shortage": short.get(item, 0),
                             "borrows": (None if last_slot is None else last_slot.get("code")) in BORROW_CODES,
                             "goal_need": goal_blocked or bool(sources.get(item, set()) & goal)}})
    # Borrowing a slot to batch an item needs standing slots to borrow from.
    slots = any(code == "ok" for (operation, _), code in codes.items() if operation == "mall_slot")
    # Producing an item whose chain needs an unstarted plate would make the tooling open that plate's
    # foundation ahead of its starter (bootstrap_lifecycle_conflict): not legal yet.
    # Nor an item whose chain needs something nothing can make yet (requester chests need advanced circuits,
    # so plastic): its loan never finishes and blocks every other batch (chemical_capability_handoff).
    provider_stock = stock or {}
    supplied_plates = started | {plate for plate in PLATES if provider_stock.get(plate, 0) > 0}

    def from_started_plates(item):
        return not recipes or (plates_in(item, recipes) <= started and obtainable(recipes, item, provider_stock))

    def imported_craft(item):
        if not (imported_mall_observed and recipes and enabled_recipes and provider_stock):
            return False
        return (enabled_recipes.get(item) is True and craftable(recipes, item)
                and item not in FLUIDS and recipes[item].get("product_type") != "fluid"
                and plates_in(item, recipes) <= supplied_plates and obtainable(recipes, item, provider_stock))

    def billed_craft(item):
        return (slots and from_started_plates(item)) or imported_craft(item)

    bill_shortages = {i: m for i, m in short.items() if billed_craft(i)}
    if filter_fluid_shortages:
        bill_shortages = {item: missing for item, missing in bill_shortages.items()
                          if item not in FLUIDS and (recipes or {}).get(item, {}).get("product_type") != "fluid"}
    levels = shortage_levels(current_materials)
    if steel_preflight:
        other_levels = shortage_levels([r for r in current_materials if _key(r) != ("steel", None)])
        for item in steel_preflight.keys() & bill_shortages.keys():
            levels[item] = max(steel_preflight[item], other_levels.get(item, 0))
    # The same ghost can appear in several roboports' networks. A single network's
    # gross bill is a lower bound on distinct ghosts; summing the bills can overbuy.
    # Compare that fixed level with global provider stock, the mall operation's scope.
    reserved = Counter()
    for network in (construction_networks or {}).values():
        for item, required in (network.get("reserved") or {}).items():
            if type(required) is int and required > 0:
                reserved[item] = max(required, reserved[item])
    ghost_targets = {item: count for item, count in reserved.items()
                     if count > provider_stock.get(item, 0) and item in (recipes or {})
                     and (enabled_recipes is None or enabled_recipes.get(item))
                     and item not in PLATES and (from_started_plates(item) or imported_craft(item))}
    for item, target in ghost_targets.items():
        # Historical bills without a stock snapshot still keep their own implied level.
        have = int((stock or {}).get(item, 0))
        if slots or imported_craft(item):
            levels[item] = max(target, levels.get(item, have + bill_shortages.get(item, 0)))
            bill_shortages[item] = max(bill_shortages.get(item, 0), target - have)
    # A small construction blocker is still a legal choice beside larger unrelated bills.
    demands = {item: {"target": levels.get(item, int((stock or {}).get(item, 0)) + missing),
                      "missing": missing, "capability": False, "parents": []}
               for item, missing in sorted(bill_shortages.items(), key=lambda kv: -kv[1])}
    # Typed prerequisites remain selectable alongside construction shortages.
    # They can establish upstream capability that obtainable() cannot yet prove (e.g. plastic before oil).
    for item, demand in prerequisites.items():
        if item in PLATES or not plates_in(item, recipes or {}) <= started:
            continue
        if enabled_recipes is not None and not enabled_recipes.get(item):
            continue
        missing = demand.get("missing", 0)
        existing = demands.setdefault(item, {**demand, "missing": missing})
        existing.update(target=max(existing["target"], demand["target"]), missing=max(existing["missing"], missing),
                        capability=demand["capability"], parents=demand["parents"])
        if "ladder_index" in demand:
            existing["ladder_index"] = demand["ladder_index"]
    # Rebuild the outstanding bill every decision. Partial installation
    # shrinks it, while an earlier successful craft cannot erase it.
    construction_levels = reserved.copy() if construction_queue else Counter()
    if construction_queue and project_inputs:
        for item, target in project_construction_targets(projects).items():
            have = provider_stock.get(item, 0)
            if (target <= have or item in PLATES or item in RAW or item not in (recipes or {})
                    or (enabled_recipes is not None and not enabled_recipes.get(item)) or not billed_craft(item)):
                continue
            # Ghosts, projects and transactions can describe the same build.
            construction_levels[item] = max(construction_levels[item], target)
            demand = demands.setdefault(item, {"target": 0, "missing": 0, "parents": [], "capability": False})
            demand.update(target=max(target, demand["target"]), missing=max(target - have, demand["missing"]))
    # A persisted selected bill supplies current demand before another operation has to fail.
    # Every missing bill item is a choice; neither proxy phase nor larger unrelated shortages hide it.
    for tid, transaction in (transactions or {}).items():
        if transaction.get("error") or transaction.get("complete"):
            continue
        for item, missing in (transaction.get("missing") or {}).items():
            if (item in PLATES or not billed_craft(item)
                    or (enabled_recipes is not None and not enabled_recipes.get(item))):
                continue
            target = transaction["stock_levels"][item]
            demand = demands.setdefault(item, {"target": target, "missing": missing, "capability": False,
                                                "parents": []})
            demand["target"] = max(demand["target"], target)
            demand["missing"] = max(demand["missing"], missing)
            demand.setdefault("transactions", []).append(tid)
            if construction_queue and missing > 0:
                # The transaction can include the same ghosts as the network.
                construction_levels[item] = max(construction_levels[item], target)
    if construction_levels:
        def eligible(item):
            return (item not in PLATES and item not in RAW and craftable(recipes or {}, item)
                    and (recipes[item].get("product_amount") or 0) > 0
                    and (enabled_recipes is None or enabled_recipes.get(item)) and billed_craft(item))

        inputs, parents = construction_inputs(
            {item: count for item, count in construction_levels.items() if eligible(item)},
            recipes, provider_stock, eligible,
        )
        for item, target in inputs.items():
            construction_levels[item] = target
            demand = demands.setdefault(item, {"target": 0, "missing": 0, "parents": [], "capability": False})
            demand.update(target=max(target, demand["target"]),
                          missing=max(target - provider_stock.get(item, 0), demand["missing"]),
                          construction_input_for=sorted(parents[item]))
    # Unreleased packets of each selected chemical transaction, by its output item (None: survey unreadable).
    packets_pending = {tx["target_item"]: None if tx["packets_pending"] is None else len(tx["packets_pending"])
                       for tx in (transactions or {}).values()
                       if not tx.get("error") and tx.get("target_item") and "packets_pending" in tx}
    for need in board["needs"]:
        item = need["item"]
        if item in dedicated_products:
            # Only the synthetic standing-capability request belongs to the
            # science row. Keep all actual bills, ghosts and named prerequisites
            # above, including their original finite quantities.
            continue
        # Built but starved of a fluid, or its packets not all released: capability is still missing upstream
        # (cohort 7: plastic machines stood, petroleum never arrived, and the menu went wait-only).
        starved = need["condition"] == "input_starved" and (
            any((need.get("status_counts") or {}).get(status) for status in FLUID_STARVED)
            or packets_pending.get(item))
        if (item in goal and item not in PLATES and (need["condition"] in {"unbuilt", "recipe_unavailable"} or starved)
                and ((recipes or {}) if enabled_recipes is None else enabled_recipes).get(item)
                and plates_in(item, recipes or {}) <= started):
            demand = demands.setdefault(item, {"target": 1, "missing": 0, "parents": []})
            demand["capability"] = True
    research_refusals = {}
    research_recipes = (recipes or {}) if enabled_recipes is None else enabled_recipes
    for item, request in (research_supply_requests or {}).items():
        if item in demands or item in PLATES:
            continue  # Preserve the existing operation and its owned demand.
        if not research_recipes.get(item):
            research_refusals[item] = {"state": "recipe_not_admitted"}
            continue
        missing_plates = plates_in(item, recipes or {}) - started
        if missing_plates:
            research_refusals[item] = {"state": "missing_plate_starters", "items": sorted(missing_plates)}
            continue
        demands[item] = {"target": request["target"], "missing": 0, "parents": [],
                         "capability": request["standing"], "summary": f"produce {item} for research supply"}
    for item, demand in demands.items():
        if item in RAW and not supports_production_target(item):
            if research_supply_requests and item in research_supply_requests:
                research_refusals[item] = {"state": "production_operation_unavailable"}
            continue  # Keep unsupplied inputs in shortfalls without advertising a craft for them.
        # The tooling's stock_target is a network level (the mall's stock gate), not a delta: asking for the
        # bare shortage gated a drill cell at 4 while the network held 6 and the starter needed 8.
        have = int((stock or {}).get(item, 0))
        target, missing = demand["target"], demand["missing"]
        # Only enlarge an already necessary finite batch. The forecast neither
        # opens a speculative loan nor becomes a construction/progress claim.
        buffer = 0
        if (target > have and not demand["capability"] and not demand.get("transactions")
                and not demand.get("parents") and not demand.get("construction_input_for")):
            buffer = min(target, (mall_forecast or {}).get(item, 0))
            target += buffer
        # An old refusal or a forecast can ask for more than today's actual build.
        # Keep the gross level (including held stock) and reprice after delivery.
        current = construction_levels.get(item, 0)
        if (current_construction_batch and have < current < target and not demand["capability"]
                and not demand.get("transactions") and not demand["parents"]):
            target, missing, buffer = current, current - have, 0
        if have >= target and not demand["capability"] and not demand.get("transactions"):
            if research_supply_requests and item in research_supply_requests:
                research_refusals[item] = {"state": "network_stock_gate_satisfied",
                                           "network_stock": have, "stock_target": target}
            continue  # Made since the failure: retrying the blocked operation is the next step, not more stock.
        options.append({
            "option_id": f"op.produce.{item}", "family": "produce", "product": item, "need_id": f"stock:{item}",
            "summary": demand.get("summary", f"produce {item} (short {missing})"),
            "params": {"item": item, "stock_target": target, **({"finite": False} if demand["capability"] else {})},
            # Items a goal plate's operation is blocked on serve that goal.
            "features": {"last_code": codes.get(("produce", item), "new"), "shortage": missing,
                         **({"forecast_buffer": buffer} if buffer else {}),
                         "prerequisite_for": sorted(demand["parents"]),
                         "transactions": sorted(demand.get("transactions", [])),
                         "waiting": in_progress(codes.get(("produce", item))),
                         "unchanged_failure": ("produce", item) in stuck, "batch_active": batch_active,
                         "goal_need": item in goal or bool(sources.get(item, set()) & goal),
                         **({"chemical_ladder_index": demand["ladder_index"]} if "ladder_index" in demand else {}),
                         **({"packets_pending": packets_pending[item]} if item in packets_pending else {}),
                         **({"construction_target": construction_levels[item],
                             "construction_shortfall": construction_levels[item] - have}
                            if construction_levels.get(item, 0) > have else {}),
                         **({"construction_input_for": demand["construction_input_for"]}
                            if "construction_input_for" in demand else {}),
                         **({"construction_ghost_target": ghost_targets[item]} if item in ghost_targets else {})}})
    # A feedstock producer at its limit (live 2026-10-15: one gear AM1 behind every belt, inserter and drill).
    for item, fact in saturated_feedstock(machines or [], recipes or {}, stock or {}, growable).items():
        if {"item": item, "machines": fact["machines"]} in grow_seen:
            continue  # Growth from this count was already asked for; its cell is still being built.
        options.append({
            "option_id": f"op.grow.{item}", "family": "grow", "product": item, "need_id": f"stock:{item}",
            "summary": f"grow {item} ({fact['machines']} machine(s) flat out, {fact['starved_consumers']} starved)",
            "params": {"item": item, "machines": fact["machines"]},
            "features": {"last_code": codes.get(("grow", item), "new"), "saturated": True,
                         "starved_consumers": fact["starved_consumers"], "batch_active": batch_active,
                         "goal_need": bool(sources.get(item, set()) & goal)}})
    stock_map = stock or {}
    available_options = []
    for option in options:  # Laya's own recent decisions, per option and per need
        params = option["params"]
        key = (option["family"], params.get("recipe") or params.get("item"))
        mine = by_key.get(key) or ()
        if mine and mine[-1].get("code") == "compact_mall_no_site":
            allocator = (mine[-1].get("details") or {}).get("allocator")
            if isinstance(allocator, Mapping):
                retry_facts = dict(allocator)
                if "finite_stock_target" in retry_facts:
                    if params.get("finite", True):
                        retry_facts["finite_stock_target"] = params.get("stock_target", allocator["finite_stock_target"])
                    else:
                        del retry_facts["finite_stock_target"]
                if compact_mall_retry_available is None or not compact_mall_retry_available(retry_facts):
                    continue
                option["features"]["compact_mall_retry_available"] = True
        available_options.append(option)
        # Equivalent to repeat_fails(results, key) in O(|mine|) instead of O(N).
        rep_count = 0
        if mine:
            last_code = mine[-1].get("code")
            for r in reversed(mine):
                if r.get("ok") or r.get("code") in BUILT or r.get("code") != last_code:
                    break
                rep_count += 1
        # Equivalent to blocker_unchanged(results, key, stock_map) in O(1).
        unchanged_blocker = False
        if mine:
            last_attempt = mine[-1]
            if (not last_attempt.get("ok") and last_attempt.get("code") not in BUILT
                    and "blocker_stock" in last_attempt
                    and not any(int(stock_map.get(item, 0)) > int(seen)
                                for item, seen in last_attempt["blocker_stock"].items())):
                unchanged_blocker = last_progress_idx <= last_idx_by_key[key]
        option["features"].update(
            repeat_fails=min(rep_count, 3),
            after_success_same_family=bool(last_non_wait and last_non_wait.get("ok")
                                           and last_non_wait["operation"] == option["family"]),
            tried=bool(mine),
            stuck=stuck_now,
            blocker_unchanged=unchanged_blocker,
        )
        if mine and (blocked := (mine[-1].get("details") or {}).get("blocked_inputs")):
            option["features"].update(blocked_inputs=blocked, waiting=unchanged_blocker)
        if option["family"] == "extend" and mine:
            latest = mine[-1]
            details = latest.get("details") or {}
            if details.get("search_exhausted") is True:
                option["features"]["search_exhausted"] = True
                option["extension_search"] = {
                    "state": "last_attempt_unrevalidated", "tick": latest.get("tick"),
                    **{key: copy.deepcopy(details[key])
                       for key in ("search_exhausted", "attempts", "row_limit", "site_probe_limit") if key in details},
                }
            coverage = details.get("search_coverage")
            is_conflict = (not latest.get("ok")
                           and (details.get("refusal_code") == "managed_extension_infrastructure_conflict"
                                or latest.get("code") == "managed_extension_infrastructure_conflict"))
            if is_conflict:
                option["features"]["extension_conflict"] = True
                if isinstance(coverage, Mapping):
                    option["extension_search"] = {
                        "state": "last_attempt_unrevalidated", "tick": latest.get("tick"),
                        "refusal_code": "managed_extension_infrastructure_conflict",
                        "search_coverage": copy.deepcopy(coverage),
                        "first_validator_refusal": details.get("first_validator_refusal"),
                        "collision_tiles": copy.deepcopy(details.get("collision_tiles")),
                    }
        if option["family"] == "extend" and (
            "unbuildable_cause" in option["features"] or option["features"].get("extension_conflict")
        ):
            option["features"]["terminal_extension_block"] = True
        served = by_need.get(option["need_id"]) or ()
        # Capped like repeat_fails so catalog rules can match exact values; the brief shows the full count.
        # no_progress_band is additive: rules matching the exact capped value are unchanged.
        streak = no_progress(mine) if mine else 0
        option["features"].update(no_progress=min(streak, NO_PROGRESS_CAP),
                                  no_progress_band=no_progress_band(streak),
                                  need_no_progress=min(no_progress(served), NO_PROGRESS_CAP) if served else 0)
    options = available_options
    for ticks in WAIT_TICKS:
        options.append({"option_id": f"wait.{ticks}", "family": "wait", "need_id": "wait", "wait_ticks": ticks,
                        "summary": f"Wait {ticks / 60:g} game seconds", "features": {"constructing": waiting, "stuck": stuck_now}})
    needs = sorted({o["need_id"] for o in options})
    menu = {"needs": [{"need_id": n, "condition": "available", "options": [o["option_id"] for o in options
                                                                         if o["need_id"] == n]} for n in needs],
            "options": options, "shortfalls": short,
            **({"research_supply_refusals": research_refusals} if research_refusals else {})}
    if local:
        add_power_options(menu, board, local, results, stock or {}, tick)
    return menu


# What a restarted controller must know about the world it inherits: which plates have starters, foundations or
# retired starters, which mall slots and growth it already stood. Demand, failures and waits are not carried.
LIFECYCLE_OPERATIONS = ("starter", "foundation", "extend", "retire_starter", "steel", "reserve_steel_seed",
                        "mall_slot", "grow")


def lifecycle_receipts(records: Path) -> list[dict]:
    """Successful lifecycle receipts of earlier controller segments on this world (jumpstart experiment)."""
    import json
    carried = []
    if not records.exists():
        return carried
    for line in records.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        chosen = next((o for o in record.get("options") or () if o.get("option_id") == record["choice"]["option_id"]),
                      None)
        outcome = record.get("outcome") or {}
        if chosen and chosen.get("family") in LIFECYCLE_OPERATIONS and outcome.get("ok"):
            carried.append({"ok": True, "operation": chosen["family"], "params": chosen.get("params") or {},
                            "code": outcome.get("code"), "result": outcome.get("result"), "tick": record.get("tick")})
    return carried


class _DecisionLoopTiming:
    """Measure admitted iterations through the decision-state write or an early exit."""

    SPANS = ("research_reads", "observation", "menu", "policy", "operation", "selected_wait", "journal")

    def __init__(self):
        self.started: float | None = None
        self.cpu_started = 0.0
        self.attempts = self.completed = 0
        self.wall_seconds = self.cpu_seconds = 0.0
        self.seconds = dict.fromkeys(self.SPANS, 0.0)
        self.calls: Counter[str] = Counter()

    def begin(self) -> None:
        self.started = time.monotonic()
        self.cpu_started = time.thread_time()

    def record(self, span: str, started: float) -> float:
        seconds = time.monotonic() - started
        self.seconds[span] += seconds
        self.calls[span] += 1
        return seconds

    def measure(self, span: str, call: Callable, *args, **kwargs) -> tuple[Any, float]:
        started = time.monotonic() if self.started is not None else None
        try:
            result = call(*args, **kwargs)
        finally:
            seconds = self.record(span, started) if started is not None else 0.0
        return result, seconds

    def finish(self, *, completed: bool) -> None:
        if self.started is None:
            return
        self.cpu_seconds += time.thread_time() - self.cpu_started
        self.wall_seconds += time.monotonic() - self.started
        self.attempts += 1
        self.completed += int(completed)
        self.started = None

    def summary(self) -> dict:
        return {
            "scope": "runner_segment_through_decision_record",
            "attempts": self.attempts,
            "completed_decisions": self.completed,
            "early_exits": self.attempts - self.completed,
            "wall_seconds": self.wall_seconds,
            "runner_thread_cpu_seconds": self.cpu_seconds,
            "spans": {name: {"wall_seconds": self.seconds[name], "calls": self.calls[name]}
                      for name in self.SPANS},
            "other_wall_seconds": max(0.0, self.wall_seconds - math.fsum(self.seconds.values())),
        }


def run(adapter: Any, policy: Any, *, journal: Path, decisions: int | None, measure_ticks: int, seed: int,
        run_id: str, emit: Callable[[str], None] = lambda _: None, should_stop: Callable[[], bool] = lambda: False,
        status_path: Path | None = None, settings: Settings = Settings(), session: Any = None,
        carried: list[dict] = (), recovery: dict | None = None,
        checkpoint_dir: Path | None = None, checkpoint_ticks: int = 54000,
        recovery_wall_seconds: float = 0, initial_reached=(), strict_target=None, checkpoint_callback=None,
        loaded_tick=None, objective_mode=None, force_extend: bool | None = None,
        fast_execution: bool | None = None, game_speed: float | None = None,
        process_trace: ProcessTrace | None = None) -> dict:
    """Observe -> board -> operations -> choose -> run one -> record, until the mission ends or stalls.

    ``carried`` seeds the history with an earlier segment's lifecycle receipts when a fresh controller is
    restarted on the same world; everything else starts fresh.
    Set ``force_extend=True`` to keep terminally refused extensions available for policy selection.
    """
    from training.laya_mission_capabilities import (ELIGIBILITY_VERSION, FAMILIES, NOT_ATTEMPTED_BY_CONTRACT,
                                                    observe_start_and_research, refusal_message, validate_mode)
    if fast_execution is not None:
        if not isinstance(fast_execution, bool):
            raise TypeError("fast_execution must be a bool")
        settings = dataclasses.replace(settings, fast_execution=fast_execution)
    if game_speed is not None:
        settings = dataclasses.replace(settings, game_speed=clamp_game_speed(game_speed))
    from training.laya_mission_contract import run_budget, validate_run_budget, wall_deadline
    validate_mode(objective_mode, settings.research_target)
    cutoff = validate_run_budget(settings.max_game_ticks, settings.max_wall_seconds, settings.campaign_deadline,
                                 checkpoint=checkpoint_dir is not None or recovery is not None)
    from training.laya_ops import DeterministicSession
    journal.parent.mkdir(parents=True, exist_ok=True)
    active_started = time.monotonic()
    if recovery:
        recovery = copy.deepcopy(recovery)
    if recovery and carried:
        raise ValueError("exact ops recovery cannot be mixed with jumpstart receipts")
    if recovery and recovery.get("objective_mode") != objective_mode:
        raise ValueError("ops recovery objective mode differs")
    if checkpoint_ticks < 300:
        raise ValueError("checkpoint interval must be >=300 ticks")
    if recovery:
        try:
            saved_settings = dataclasses.asdict(Settings(**recovery["settings"]))
        except TypeError as exc:
            raise ValueError("ops recovery settings/logical run mismatch") from exc
        if (saved_settings != dataclasses.asdict(settings) or recovery["run_id"] != run_id
                or recovery["decision_limit"] != decisions):
            raise ValueError("ops recovery settings/logical run mismatch")
    if recovery:
        saved_force_extend = recovery.get("force_extend", False)
        if force_extend is not None and force_extend != saved_force_extend:
            raise ValueError("ops recovery force_extend differs")
        force_extend = saved_force_extend
    records = journal.parent / "decision-states.jsonl"
    reached: list[str] = list(initial_reached)
    results: list[dict] = list(carried)
    if carried:
        emit(f"JUMPSTART: restarting on the same world with {len(carried)} lifecycle receipt(s) from earlier "
             f"segments: {', '.join(sorted({r['operation'] for r in carried}))}")
    samples: list = []
    measurement = None
    summary: dict = {"decisions": 0, "failures": 0, "phases_reached": reached, "stop": "decision_budget",
                     "objective_version": "laya-research-consumption-v1" if settings.research_target else "legacy-science-readiness-v1"}
    if cutoff is not None:
        summary["run_budget"] = run_budget(settings)
    stall = {"since": 0, "best_gap": math.inf, "tick": None, "machines": 0, "missing": math.inf, "made": {},
             "batches": {}, "installed": {}, "network": None, "rungs": None, "mark": None, "mark_tick": None}
    c6 = LayaC6Acceptance(run_id)
    from training.laya_science_rates import format_sps
    from training.laya_research import (ResearchObjective, SUPPORT, add_research_options,
                                        decision_research_sample, dedicated_pack_commissioned, first_lab_arrivals)
    from training.laya_mission import research_phase
    from orchestrator.research_operations import collect_research_reports, research_observation
    from orchestrator.work_state import WorkStateSignal
    objective = (ResearchObjective(settings.research_target, progressive=settings.research_progressive,
                                  sustain_ticks=settings.research_sustain_ticks,
                                  one_per_second=settings.ops_science_one_per_second,
                                  state=recovery.get("research") if recovery else None) if settings.research_target else None)
    effective_mission = {"objective_mode": objective_mode or "legacy_unspecified",
                         "eligibility_version": ELIGIBILITY_VERSION,
                         "research_target": settings.research_target,
                         "operation_families": FAMILIES if settings.research_target else []}
    measurement_only = objective_mode == "measurement_only"
    rocket_feed_enabled = settings.ops_rocket_feed and not measurement_only
    platform_launch_enabled = settings.ops_platform_starter_launch and not measurement_only
    platform_collector_enabled = settings.ops_platform_collector and not measurement_only
    optional_operations = [name for name, enabled in (
        ("rocket_feed", rocket_feed_enabled), ("platform_starter_launch", platform_launch_enabled),
        ("platform_collector", platform_collector_enabled),
    ) if enabled]
    if optional_operations:
        effective_mission["optional_operations"] = optional_operations
    if measurement_only:  # Research and C7 labs are out of scope, not failed: say so in every summary.
        effective_mission["research_status"] = NOT_ATTEMPTED_BY_CONTRACT
    summary["effective_mission"] = effective_mission
    from orchestrator.runtime_component_manifest import build_manifest, install_manifest
    from training.laya_ops_checkpoint import VERSION as OPS_RESTART_VERSION
    from training.laya_operation_outcome import VERSION as OUTCOME_VERSION
    components = build_manifest(
        entrypoint="training.laya_ops_runner.run", mission={**effective_mission, "objective_version": summary["objective_version"]},
        world_root=getattr(adapter, "root", None), episode={"run_id": run_id, "seed": seed},
        runner_contracts={"ops_restart": OPS_RESTART_VERSION, "typed_operation_outcome": OUTCOME_VERSION})
    components_path = journal.with_name(journal.name + ".components.json")
    legacy_components = bool(recovery) or (journal.exists() and journal.stat().st_size > 0)
    declared_world = components["runtime"]["declared_world"]
    if recovery and components_path.exists() and declared_world["state"] == "declared":
        # The inherited artifact still describes the source world. Record the verified restored world separately.
        components_path = journal.with_name(f"{journal.name}.components-{declared_world['artifact_sha256']}.json")
        legacy_components = False
    manifest_ref = install_manifest(components_path, components, legacy=legacy_components)
    summary["runtime_components"] = manifest_ref
    resolved_fast = settings.fast_execution
    configured_speed = settings.game_speed
    adapter_speed = getattr(adapter, "speed", 1.0)
    resolved_speed = clamp_game_speed(configured_speed if configured_speed is not None else adapter_speed)
    session = session or DeterministicSession(
        adapter.root, emit=lambda line: emit(f"  TOOL {line}"),
        logical_episode_id=recovery["session"]["episode_id"] if recovery else None,
        main_session_integrate_semantics=settings.main_session_integrate_semantics,
        main_geometry_safety=settings.ops_main_geometry_safety,
        main_full_semantics=settings.ops_main_full_semantics,
        main_behavior_overrides=parse_main_behavior_overrides(settings.main_behavior_overrides),
        fast_execution=resolved_fast,
        game_speed=resolved_speed,
    )
    session.fast_execution_enabled = resolved_fast
    session.game_speed = resolved_speed
    if configured_speed is not None and hasattr(adapter, "speed"):
        if adapter.speed != resolved_speed:
            adapter.speed = resolved_speed
            if hasattr(adapter, "go_live") and getattr(adapter, "bridge", None) is not None:
                adapter.go_live()
    elif configured_speed is not None and hasattr(getattr(session, "bridge", None), "set_game_speed"):
        session.bridge.set_game_speed(resolved_speed)
    query_operations = getattr(adapter, "query_operations", None)
    track_feed = settings.ops_dedicated_science_lines and settings.ops_science_feed_capacity
    steel_monitor = None
    if (settings.ops_steel_seed_readback and objective and not measurement_only
            and getattr(adapter, "runtime", None) == "disposable_saved_world"):
        from orchestrator.steel_seed_readback import SteelSeedMonitor
        steel_monitor = SteelSeedMonitor()
    feed_monitor = None
    if (track_feed and settings.ops_science_feed_readback and objective and not measurement_only
            and getattr(adapter, "runtime", None) == "disposable_saved_world"):
        from orchestrator.science_feed_readback import FeedMonitor
        feed_monitor = FeedMonitor(run_id)
    if track_feed or settings.ops_shared_intermediate_lines or getattr(adapter, "observe_ingredient_shortages", False):
        adapter.observe_ingredient_shortages = track_feed or settings.ops_shared_intermediate_lines

    def query():
        return query_operations() if query_operations is not None else adapter.query()

    session.chain_economics_enabled = settings.ops_chain_economics
    session.modular_science_enabled = settings.ops_modular_science
    session.science_draft_demand_enabled = settings.ops_science_draft_demand
    session.stock_networks = lambda: query().get("networks")
    # Default-off deterministic levers (Settings.ops_*); the session pushes them
    # into the deterministic runtime on every operation (its module owns that
    # import; the training layer may not).
    session.ac_loan_unlocks_slots_enabled = settings.ops_ac_loan_unlocks_slots
    session.oil_kit_caps_enabled = settings.ops_oil_kit_caps
    session.kit_loan_promotion_enabled = settings.ops_kit_loan_promotion
    session.ac_consumer_batch_enabled = settings.ops_ac_consumer_batch
    session.engine_batch_enabled = settings.ops_engine_batch
    session.ladder_placed_rungs_enabled = settings.ops_ladder_placed_rungs
    session.ac_kit_promotion_enabled = settings.ops_ac_kit_promotion
    session.fast_loan_poll_enabled = settings.ops_fast_loan_poll
    session.post_ac_finite_batch_enabled = settings.ops_post_ac_finite_batch
    session.quad_mall_packing_enabled = settings.ops_quad_mall_packing
    session.reconcile_superseded_pipe_claim_enabled = settings.ops_reconcile_superseded_pipe_claim
    session.district_clearance_enabled = settings.ops_district_clearance
    session.loan_input_recovery_enabled = settings.ops_loan_input_recovery
    session.ops_dedicated_science_lines = settings.ops_dedicated_science_lines
    session.shared_science_feedstocks_enabled = settings.ops_shared_science_feedstocks
    session.conversion_input_resume_enabled = settings.ops_conversion_input_resume
    session.stage_delivery_yield_enabled = settings.ops_stage_delivery_yield
    session.no_hidden_extend_substitution_enabled = settings.ops_no_hidden_extend_substitution
    session.expose_chemical_ladder_rungs_enabled = settings.ops_expose_chemical_ladder_rungs
    session.power_shortfall_unlocks_power_district_enabled = settings.ops_power_shortfall_unlocks_power_district
    session.power_bridge_receipts_enabled = settings.ops_power_bridge_receipts and settings.ops_power_bridge_continuation
    session.power_bridge_projection_enabled = settings.ops_power_bridge_projection and session.power_bridge_receipts_enabled
    session.power_bridge_finish_enabled = settings.ops_power_bridge_finish and session.power_bridge_projection_enabled
    session.batch_intermediate_demand_enabled = settings.ops_batch_intermediate_demand
    session.chemical_source_power_enabled = settings.ops_chemical_source_power
    session.science_fluid_trunk_enabled = settings.ops_science_fluid_trunk
    session.science_route_focus_enabled = settings.ops_science_route_focus
    session.science_repair_budget_enabled = settings.ops_science_repair_budget
    session.science_belt_budget_enabled = settings.ops_science_belt_budget
    session.mall_outlet_clearance_enabled = settings.ops_mall_outlet_clearance
    session.mall_donor_gate_enabled = settings.ops_mall_donor_gate
    session.mall_cap_ownership_enabled = settings.ops_mall_cap_ownership
    session.mall_displaced_input_enabled = settings.ops_mall_displaced_input
    session.funded_compact_seed_enabled = settings.ops_funded_compact_seed
    session.steel_seed_priority_enabled = settings.ops_steel_seed_priority
    session.steel_seed_direct_mining_enabled = settings.ops_steel_seed_direct_mining
    session.dedicated_mall_batch_enabled = settings.ops_dedicated_mall_batch
    session.lab_site_recovery_enabled = settings.ops_lab_site_recovery
    session.independent_steel_seed_enabled = settings.ops_independent_steel_seed
    session.upstream_mall_preview_enabled = settings.ops_upstream_mall_preview
    session.stalled_loan_recovery_enabled = settings.ops_stalled_loan_recovery
    session.quad_request_continuity_enabled = settings.ops_quad_request_continuity
    session.pipe_tail_recovery_enabled = settings.ops_pipe_tail_recovery
    session.smelter_belt_extension_enabled = settings.ops_smelter_belt_extension
    session.central_storage_enabled = settings.ops_central_storage
    session.roboport_transfer_enabled = settings.ops_roboport_transfer
    session.refinery_growth_corridor_enabled = settings.ops_refinery_growth_corridor
    session.released_mall_first_enabled = settings.ops_released_mall_first
    session.steel_refeed_buffer_enabled = settings.ops_steel_refeed_buffer
    session.balanced_plate_outlet_enabled = settings.ops_balanced_plate_outlet
    session.compact_science_rows_enabled = settings.ops_compact_science_rows
    session.science_mall_overflow_enabled = settings.ops_science_mall_overflow
    session.science_commissioning_enabled = settings.ops_science_commissioning
    session.pack_input_progress_enabled = settings.ops_pack_input_progress
    session.trunk_science_draw_enabled = settings.ops_trunk_science_draw
    session.power_bridge_tail_restock_enabled = settings.ops_power_bridge_tail_restock
    session.ppc_ladder_reserve_enabled = settings.ops_ppc_ladder_reserve
    session.stocked_ingredient_loan_enabled = settings.ops_stocked_ingredient_loan
    session.steam_kit_finite_batch_enabled = settings.ops_steam_kit_finite_batch
    session.prestaged_roboport_footprint_enabled = settings.ops_prestaged_roboport_footprint
    session.belt_upgrade_on_saturation_enabled = settings.ops_belt_upgrade_on_saturation
    session.protect_uncommissioned_mall_enabled = settings.ops_protect_uncommissioned_mall
    session.require_provider_logistic_before_retire_enabled = settings.ops_require_provider_logistic_before_retire
    session.lab_relocate_only_enabled = settings.ops_lab_relocate_only
    session.roboport_hookup_siting_enabled = settings.ops_roboport_hookup_siting
    session.roboport_area_planning_enabled = settings.ops_roboport_area_planning
    session.science_packet_forecast_enabled = settings.ops_science_packet_forecast
    session.quota_aware_loan_borrow_enabled = settings.ops_quota_aware_loan_borrow
    session.exhausted_loan_restore_enabled = settings.ops_exhausted_loan_restore
    session.pole_self_borrow_fallback_enabled = settings.ops_pole_self_borrow_fallback
    session.propagated_science_demand_enabled = settings.ops_propagated_science_demand
    session.exclude_steel_seed_drills_enabled = settings.ops_exclude_steel_seed_drills
    session.shared_requester_loan_delivery_enabled = settings.ops_shared_requester_loan_delivery
    session.steel_trunk_tail_feed_enabled = settings.ops_steel_trunk_tail_feed
    session.transitive_stocked_loan_enabled = settings.ops_transitive_stocked_loan
    session.trunk_head_underground_bypass_enabled = settings.ops_trunk_head_underground_bypass
    session.exclude_science_feedstock_chemical_enabled = settings.ops_exclude_science_feedstock_chemical
    session.trunk_outlet_source_interface_enabled = settings.ops_trunk_outlet_source_interface
    session.science_steel_power_fallback_enabled = settings.ops_science_steel_power_fallback
    session.verify_managed_ac_live_enabled = settings.ops_verify_managed_ac_live
    session.second_collector_own_corridor_enabled = settings.ops_second_collector_own_corridor
    session.steel_trunk_surplus_rate_enabled = settings.ops_steel_trunk_surplus_rate
    session.steel_port_uncommitted_release_enabled = settings.ops_steel_port_uncommitted_release
    session.science_smelter_draw_enabled = settings.ops_science_smelter_draw
    session.science_smelter_extension_enabled = settings.ops_science_smelter_extension
    session.science_smelter_bank_enabled = settings.ops_science_smelter_bank
    session.foundation_provider_buffer_enabled = settings.ops_foundation_provider_buffer
    session.network_aware_construction_funding_enabled = settings.ops_network_aware_construction_funding
    session.science_construction_funding_enabled = settings.ops_science_construction_funding
    session.post_ac_spendable_inputs_enabled = settings.ops_post_ac_spendable_inputs
    session.prune_stale_same_side_loan_sections_enabled = settings.ops_prune_stale_same_side_loan_sections
    session.steel_seed_starvation_refeed_enabled = settings.ops_steel_seed_starvation_refeed
    session.steel_seed_refeed_logistic_coverage_enabled = settings.ops_steel_seed_refeed_logistic_coverage
    session.steel_seed_capability_credit_enabled = settings.ops_steel_seed_capability_credit
    session.partial_stocked_ladder_batch_enabled = settings.ops_partial_stocked_ladder_batch
    session.funded_direct_ladder_batch_enabled = settings.ops_funded_direct_ladder_batch
    session.trunk_head_pole_clear_or_reserve_enabled = settings.ops_trunk_head_pole_clear_or_reserve
    session.science_avoid_drill_drop_tiles_enabled = settings.ops_science_avoid_drill_drop_tiles
    session.refinery_cutover_and_provider_guard_enabled = settings.ops_refinery_cutover_and_provider_guard
    session.costly_bridge_route_search_enabled = settings.ops_costly_bridge_route_search
    session.science_flow_trace_enabled = settings.ops_science_flow_trace
    session.ops_science_feed_capacity = settings.ops_science_feed_capacity
    session.ops_science_feed_reprice = settings.ops_science_feed_reprice
    session.ops_finish_science_provider = settings.ops_finish_science_provider
    session.provider_cap_before_power_enabled = settings.ops_provider_cap_before_power
    session.steel_demand_unlocks_promotion_enabled = settings.ops_steel_demand_unlocks_promotion
    session.expandable_mall_grid_enabled = settings.ops_expandable_mall_grid
    session.release_placed_mall_bill_enabled = settings.ops_release_placed_mall_bill
    session.paid_mall_hardware_enabled = settings.ops_paid_mall_hardware and settings.ops_release_placed_mall_bill
    session.dependency_depth_reservations_enabled = settings.ops_dependency_depth_reservations
    session.per_packet_oil_precheck_enabled = settings.ops_per_packet_oil_precheck
    session.unbounded_post_plastic_extraction_enabled = settings.ops_unbounded_post_plastic_extraction
    session.pole_preserving_iron_growth_enabled = settings.ops_pole_preserving_iron_growth
    session.measured_belt_furnace_gates_enabled = settings.ops_measured_belt_furnace_gates
    session.scale_oil_enabled = settings.ops_scale_oil
    session.hard_filter_terminal_extension_block_enabled = settings.ops_hard_filter_terminal_extension_block
    session.main_geometry_safety_enabled = settings.ops_main_geometry_safety
    session.main_full_semantics_enabled = settings.ops_main_full_semantics
    session.main_behavior_overrides_enabled = parse_main_behavior_overrides(settings.main_behavior_overrides)
    if rocket_feed_enabled:
        session.rocket_feed_enabled = True
    if platform_launch_enabled:
        session.platform_starter_launch_enabled = True
    if platform_collector_enabled:
        session.platform_collector_enabled = True
    _armed = ", ".join(
        lever for lever, on in (
            ("ops_ac_loan_unlocks_slots", settings.ops_ac_loan_unlocks_slots),
            ("ops_oil_kit_caps", settings.ops_oil_kit_caps),
            ("ops_kit_loan_promotion", settings.ops_kit_loan_promotion),
            ("ops_ac_consumer_batch", settings.ops_ac_consumer_batch),
            ("ops_engine_batch", settings.ops_engine_batch),
            ("ops_ladder_placed_rungs", settings.ops_ladder_placed_rungs),
            ("ops_ac_kit_promotion", settings.ops_ac_kit_promotion),
            ("ops_fast_loan_poll", settings.ops_fast_loan_poll),
            ("ops_post_ac_finite_batch", settings.ops_post_ac_finite_batch),
            ("ops_quad_mall_packing", settings.ops_quad_mall_packing),
            ("ops_reconcile_superseded_pipe_claim", settings.ops_reconcile_superseded_pipe_claim),
            ("ops_district_clearance", settings.ops_district_clearance),
            ("ops_loan_input_recovery", settings.ops_loan_input_recovery),
            ("ops_conversion_input_resume", settings.ops_conversion_input_resume),
            ("ops_stage_delivery_yield", settings.ops_stage_delivery_yield),
            ("ops_dedicated_science_lines", settings.ops_dedicated_science_lines),
            ("ops_c6_consumer_preserve", settings.ops_c6_consumer_preserve),
            ("ops_sustained_grid_deficit", settings.ops_sustained_grid_deficit),
            ("ops_remote_power_consumers", settings.ops_remote_power_consumers),
            ("ops_power_bridge_continuation", settings.ops_power_bridge_continuation),
            ("ops_power_bridge_receipts", settings.ops_power_bridge_receipts),
            ("ops_power_bridge_projection", settings.ops_power_bridge_projection),
            ("ops_power_bridge_pairs", settings.ops_power_bridge_pairs),
            ("ops_power_bridge_finish", settings.ops_power_bridge_finish),
            ("ops_science_workfront", settings.ops_science_workfront),
            ("ops_science_project_demand", settings.ops_science_project_demand),
            ("ops_project_construction_inputs", settings.ops_project_construction_inputs),
            ("ops_research_commitment", settings.ops_research_commitment),
            ("ops_mall_capacity_retry", settings.ops_mall_capacity_retry),
            ("ops_early_input_capacity", settings.ops_early_input_capacity),
            ("ops_incremental_lab_feeds", settings.ops_incremental_lab_feeds),
            ("ops_first_lab_arrival", settings.ops_first_lab_arrival),
            ("ops_dedicated_science_sequential_packs", settings.ops_dedicated_science_sequential_packs),
            ("ops_shared_science_feedstocks", settings.ops_shared_science_feedstocks),
            ("ops_supply_construction_ghosts", settings.ops_supply_construction_ghosts),
            ("ops_construction_queue", settings.ops_construction_queue),
            ("ops_current_construction_batch", settings.ops_current_construction_batch),
            ("ops_provider_pressure", settings.ops_provider_pressure),
            ("ops_science_order_queue", settings.ops_science_order_queue),
            ("ops_science_source_retry", settings.ops_science_source_retry),
            ("ops_research_supply_deficit", settings.ops_research_supply_deficit),
            ("ops_no_hidden_extend_substitution", settings.ops_no_hidden_extend_substitution),
            ("ops_expose_chemical_ladder_rungs", settings.ops_expose_chemical_ladder_rungs),
            ("ops_power_shortfall_unlocks_power_district", settings.ops_power_shortfall_unlocks_power_district),
            ("ops_batch_intermediate_demand", settings.ops_batch_intermediate_demand),
            ("ops_chemical_source_power", settings.ops_chemical_source_power),
            ("ops_science_fluid_trunk", settings.ops_science_fluid_trunk),
            ("ops_science_route_focus", settings.ops_science_route_focus),
            ("ops_science_repair_budget", settings.ops_science_repair_budget),
            ("ops_science_rate_frontier", settings.ops_science_rate_frontier),
            ("ops_science_one_per_second", settings.ops_science_one_per_second),
            ("ops_science_supply_graph", settings.ops_science_supply_graph),
            ("ops_science_balanced_start", settings.ops_science_balanced_start),
            ("ops_modular_science", settings.ops_modular_science),
            ("ops_science_draft_demand", settings.ops_science_draft_demand),
            ("ops_science_belt_budget", settings.ops_science_belt_budget),
            ("ops_mall_outlet_clearance", settings.ops_mall_outlet_clearance),
            ("ops_mall_donor_gate", settings.ops_mall_donor_gate),
            ("ops_mall_cap_ownership", settings.ops_mall_cap_ownership),
            ("ops_mall_displaced_input", settings.ops_mall_displaced_input),
            ("ops_funded_compact_seed", settings.ops_funded_compact_seed),
            ("ops_steel_seed_priority", settings.ops_steel_seed_priority),
            ("ops_steel_seed_direct_mining", settings.ops_steel_seed_direct_mining),
            ("ops_dedicated_mall_batch", settings.ops_dedicated_mall_batch),
            ("ops_lab_site_recovery", settings.ops_lab_site_recovery),
            ("ops_independent_steel_seed", settings.ops_independent_steel_seed),
            ("ops_upstream_mall_preview", settings.ops_upstream_mall_preview),
            ("ops_stalled_loan_recovery", settings.ops_stalled_loan_recovery),
            ("ops_quad_request_continuity", settings.ops_quad_request_continuity),
            ("ops_pipe_tail_recovery", settings.ops_pipe_tail_recovery),
            ("ops_smelter_belt_extension", settings.ops_smelter_belt_extension),
            ("ops_central_storage", settings.ops_central_storage),
            ("ops_roboport_transfer", settings.ops_roboport_transfer),
            ("ops_refinery_growth_corridor", settings.ops_refinery_growth_corridor),
            ("ops_released_mall_first", settings.ops_released_mall_first),
            ("ops_steel_refeed_buffer", settings.ops_steel_refeed_buffer),
            ("ops_steel_demand_horizon", settings.ops_steel_demand_horizon),
            ("ops_balanced_plate_outlet", settings.ops_balanced_plate_outlet),
            ("ops_compact_science_rows", settings.ops_compact_science_rows),
            (f"science_row_headroom_percent={settings.science_row_headroom_percent}",
             settings.science_row_headroom_percent is not None),
            ("ops_science_mall_overflow", settings.ops_science_mall_overflow),
            ("ops_science_commissioning", settings.ops_science_commissioning),
            ("ops_duplicate_cells_last", settings.ops_duplicate_cells_last),
            ("ops_pack_input_progress", settings.ops_pack_input_progress),
            ("ops_trunk_science_draw", settings.ops_trunk_science_draw),
            ("ops_power_bridge_tail_restock", settings.ops_power_bridge_tail_restock),
            ("ops_ppc_ladder_reserve", settings.ops_ppc_ladder_reserve),
            ("ops_stocked_ingredient_loan", settings.ops_stocked_ingredient_loan),
            ("ops_steam_kit_finite_batch", settings.ops_steam_kit_finite_batch),
            ("ops_prestaged_roboport_footprint", settings.ops_prestaged_roboport_footprint),
            ("ops_belt_upgrade_on_saturation", settings.ops_belt_upgrade_on_saturation),
            ("ops_protect_uncommissioned_mall", settings.ops_protect_uncommissioned_mall),
            ("ops_require_provider_logistic_before_retire", settings.ops_require_provider_logistic_before_retire),
            ("ops_lab_relocate_only", settings.ops_lab_relocate_only),
            ("ops_roboport_hookup_siting", settings.ops_roboport_hookup_siting),
            ("ops_roboport_area_planning", settings.ops_roboport_area_planning),
            ("ops_science_packet_forecast", settings.ops_science_packet_forecast),
            ("ops_quota_aware_loan_borrow", settings.ops_quota_aware_loan_borrow),
            ("ops_exhausted_loan_restore", settings.ops_exhausted_loan_restore),
            ("ops_pole_self_borrow_fallback", settings.ops_pole_self_borrow_fallback),
            ("ops_propagated_science_demand", settings.ops_propagated_science_demand),
            ("ops_parallel_science_packs", settings.ops_parallel_science_packs),
            ("ops_exclude_steel_seed_drills", settings.ops_exclude_steel_seed_drills),
            ("ops_shared_requester_loan_delivery", settings.ops_shared_requester_loan_delivery),
            ("ops_steel_trunk_tail_feed", settings.ops_steel_trunk_tail_feed),
            ("ops_transitive_stocked_loan", settings.ops_transitive_stocked_loan),
            ("ops_trunk_head_underground_bypass", settings.ops_trunk_head_underground_bypass),
            ("ops_exclude_science_feedstock_chemical", settings.ops_exclude_science_feedstock_chemical),
            ("ops_trunk_outlet_source_interface", settings.ops_trunk_outlet_source_interface),
            ("ops_suppress_raw_input_loan_retry", settings.ops_suppress_raw_input_loan_retry),
            ("ops_science_steel_power_fallback", settings.ops_science_steel_power_fallback),
            ("ops_verify_managed_ac_live", settings.ops_verify_managed_ac_live),
            ("ops_second_collector_own_corridor", settings.ops_second_collector_own_corridor),
            ("ops_steel_trunk_surplus_rate", settings.ops_steel_trunk_surplus_rate),
            ("ops_steel_port_uncommitted_release", settings.ops_steel_port_uncommitted_release),
            ("ops_science_smelter_draw", settings.ops_science_smelter_draw),
            ("ops_science_smelter_extension", settings.ops_science_smelter_extension),
            ("ops_science_smelter_bank", settings.ops_science_smelter_bank),
            ("ops_foundation_provider_buffer", settings.ops_foundation_provider_buffer),
            ("ops_network_aware_construction_funding", settings.ops_network_aware_construction_funding),
            ("ops_science_construction_funding", settings.ops_science_construction_funding),
            ("ops_post_ac_spendable_inputs", settings.ops_post_ac_spendable_inputs),
            ("ops_prune_stale_same_side_loan_sections", settings.ops_prune_stale_same_side_loan_sections),
            ("ops_steel_seed_starvation_refeed", settings.ops_steel_seed_starvation_refeed),
            ("ops_steel_seed_refeed_logistic_coverage", settings.ops_steel_seed_refeed_logistic_coverage),
            ("ops_steel_seed_capability_credit", settings.ops_steel_seed_capability_credit),
            ("ops_partial_stocked_ladder_batch", settings.ops_partial_stocked_ladder_batch),
            ("ops_funded_direct_ladder_batch", settings.ops_funded_direct_ladder_batch),
            ("ops_priority_respects_unchanged_failure", settings.ops_priority_respects_unchanged_failure),
            ("ops_trunk_head_pole_clear_or_reserve", settings.ops_trunk_head_pole_clear_or_reserve),
            ("ops_science_avoid_drill_drop_tiles", settings.ops_science_avoid_drill_drop_tiles),
            ("ops_refinery_cutover_and_provider_guard", settings.ops_refinery_cutover_and_provider_guard),
            ("ops_costly_bridge_route_search", settings.ops_costly_bridge_route_search),
            ("ops_lab_outlet_recovery", settings.ops_lab_outlet_recovery),
            ("ops_blocked_order_recovery", settings.ops_blocked_order_recovery),
            ("ops_science_flow_trace", settings.ops_science_flow_trace),
            ("ops_science_feed_capacity", settings.ops_science_feed_capacity),
            ("ops_science_feed_reprice", settings.ops_science_feed_reprice),
            ("ops_district_relief", settings.ops_district_relief),
            ("ops_science_feed_readback", settings.ops_science_feed_readback),
            ("ops_steel_seed_readback", settings.ops_steel_seed_readback),
            ("ops_finish_science_provider", settings.ops_finish_science_provider),
            ("ops_provider_cap_before_power", settings.ops_provider_cap_before_power),
            ("ops_steel_demand_unlocks_promotion", settings.ops_steel_demand_unlocks_promotion),
            ("ops_steel_unavailable_site_reselect", settings.ops_steel_unavailable_site_reselect),
            ("ops_expandable_mall_grid", settings.ops_expandable_mall_grid),
            ("ops_release_placed_mall_bill", settings.ops_release_placed_mall_bill),
            ("ops_paid_mall_hardware", settings.ops_paid_mall_hardware),
            ("ops_dependency_depth_reservations", settings.ops_dependency_depth_reservations),
            ("ops_per_packet_oil_precheck", settings.ops_per_packet_oil_precheck),
            ("ops_unbounded_post_plastic_extraction", settings.ops_unbounded_post_plastic_extraction),
            ("ops_pole_preserving_iron_growth", settings.ops_pole_preserving_iron_growth),
            ("ops_measured_belt_furnace_gates", settings.ops_measured_belt_furnace_gates),
            ("ops_scale_oil", settings.ops_scale_oil),
            ("ops_hard_filter_terminal_extension_block", settings.ops_hard_filter_terminal_extension_block),
            ("ops_main_geometry_safety", settings.ops_main_geometry_safety),
            ("ops_main_full_semantics", settings.ops_main_full_semantics),
            (f"main_behavior_overrides={settings.main_behavior_overrides}", settings.main_behavior_overrides),
        ) if on
    )
    if _armed:
        emit(f"LEVER: deterministic runtime levers armed: {_armed}")
    if settings.ops_plate_capacity_gate:  # Menu lever: it reshapes options, not the deterministic runtime.
        emit("LEVER: ops_plate_capacity_gate armed (new cells drawing a plate measured "
             f"<{PLATE_GATE_SHARE:.0%} of required with sub-window stock are withheld)")
    _append(journal, {"run_id": run_id, "event": "runtime_components", "runtime_components": manifest_ref})
    if not objective and objective_mode:
        _append(journal, {"run_id": run_id, "event": "mission_start", **summary["effective_mission"],
                          "initial_eligibility": None})
    if objective and recovery and "initial_eligibility" not in objective.state:
        objective.state["initial_eligibility"] = {"state": "unknown", "target": settings.research_target}
    research = {}
    summary["laya_acceptance"] = {"C6": c6.snapshot()}
    loop_timing = _DecisionLoopTiming()

    def append_journal(path: Path, row: dict) -> None:
        loop_timing.measure("journal", _append, path, row)

    def record_c6() -> None:
        evidence = c6.snapshot()
        if evidence != summary["laya_acceptance"]["C6"]:
            summary["laya_acceptance"]["C6"] = evidence
            append_journal(journal, {"run_id": run_id, "event": "laya_acceptance", "phase": "C6", **evidence})

    from training.laya_segment_evidence import current_predicates, stop_classification
    import os
    summary['loaded_tick'] = loaded_tick
    consumer_observation = ConsumerObservation("advanced-circuit")
    summary['seed'] = seed
    accept = getattr(session, "acceptance", None)
    declared_plastic: dict = {}

    def check_acceptance(event: str) -> None:
        """Deterministic milestone predicates beside the rate proxies (audit finding 7)."""
        if accept is None:
            return
        try:
            statuses = accept()
        except Exception as error:  # Observation must never stop the run.
            statuses = {"error": f"{type(error).__name__}: {error}"[:200]}
        summary["acceptance"] = statuses
        passed = [c for c, status in statuses.items() if status == "passed"]
        summary["accepted"] = sorted(set(summary.get("accepted", [])) | set(passed))
        summary["accepted_ever"] = list(summary["accepted"])
        # Final means passing on the latest sample (stateless predicates), not the latched history; a session
        # without fresh statuses reports unknown rather than echoing the latch.
        fresh = getattr(session, "acceptance_fresh", None)
        summary["accepted_final"] = (None if "error" in statuses or fresh is None
                                     else sorted(c for c, status in fresh.items() if status == "passed"))
        append_journal(journal, {"run_id": run_id, "event": "acceptance", "at": event, "statuses": statuses,
                                "fresh": fresh, "checks": getattr(session, "acceptance_checks", None),
                                "production_service": summary.get("production_service"),
                                "foundations": getattr(session, "foundation_observations", None)})
        tick = session._history[-1].tick if getattr(session, '_history', None) else None
        proxy = {"version": "laya-runner-phase-v1", "reached": list(reached)}
        current, evidence = (current_predicates(session, proxy_phase=proxy)
                             if 'error' not in statuses or getattr(session, '_evidence_state', None) is not None
                             else ({}, {}))
        row = {'event':'strict_current', 'run_id':run_id, 'at':event, 'tick':tick,
               'loaded_tick':summary['loaded_tick'], 'statuses':current, 'predicate_evidence':evidence,
               'decisions':summary['decisions'], 'elapsed_seconds':time.monotonic()-active_started}
        summary.setdefault('strict_current', []).append(row)
        summary['strict_current_at_end'] = current
        # Earned / holds-now / inherited from the evidence contract; ``phases_reached`` is only the goal-ladder proxy.
        summary['milestones'] = milestone_report.from_contract(evidence.get('_contract'), summary.get('loaded_tick'))
        append_journal(journal, row)
        if checkpoint_callback is not None and 'error' not in statuses:
            summary['_checkpoint_boundary'] = {'pid':os.getpid(), 'run_id':run_id,
                                               'operation_active':False, 'decisions':summary['decisions']}
            try:
                checkpoint_callback(adapter,session,statuses,summary,results)
            finally:
                summary.pop('_checkpoint_boundary',None)
    if not recovery:
        check_acceptance("start")
        _append(journal, {"run_id": run_id, "event": "laya_acceptance", "phase": "C6", **c6.snapshot()})
    previous_service_facts = None
    previous_local_production = None
    previous_districts = {}
    pressure = recovery.get("grid_pressure", {}) if recovery else {}
    deficit = recovery.get("steady_deficit", {}) if recovery else {}
    shared_demand_samples = []
    index = -1
    elapsed_before = recovery_wall_seconds
    last_checkpoint = None
    if recovery:
        from training.laya_ops_checkpoint import policy_config, restore_session
        saved_policy = dict(recovery["policy"])
        if saved_policy.get("beta") == 1.0:
            saved_policy.pop("beta")
        if saved_policy != policy_config(policy):
            raise ValueError("ops recovery policy differs")
        restore_session(session, recovery["session"])
        policy.rng.setstate(recovery["rng"])
        reached[:] = recovery["reached"]
        results, samples, measurement, summary, stall = (recovery[k] for k in ("results", "samples", "measurement", "summary", "stall"))
        summary["phases_reached"] = reached
        summary["stop"] = "decision_budget"
        c6.evidence = recovery["c6"]
        if c6.evidence.get("run_id") != run_id:
            raise ValueError("C6 recovery belongs to a different logical run")
        previous_service_facts = recovery["previous_service_facts"]
        shared_demand_samples = recovery.get("shared_demand_samples", [])
        index = summary["decisions"] - 1
        elapsed_before += recovery["elapsed_wall"]
        last_checkpoint = recovery["checkpoint_tick"]
        _append(journal, {"run_id": run_id, "event": "ops_recovery", "index": index,
                          "cumulative_wall_seconds": elapsed_before})
        summary["effective_mission"] = effective_mission
        summary["runtime_components"] = manifest_ref

    wall_end = wall_deadline(active_started, settings.max_wall_seconds, cutoff, elapsed_before=elapsed_before)

    from orchestrator.science_feedstocks import installed_feedstock_counts

    stall_installed = stall["installed"]
    if settings.ops_dedicated_science_lines:
        # Take a baseline for inherited plans without assigning installation credit.
        for key, count in installed_feedstock_counts(session, stall_installed).items():
            stall_installed.setdefault(key, count)

    def save_checkpoint(tick, *, final=False):
        nonlocal last_checkpoint
        if checkpoint_dir is None or (not final and last_checkpoint is not None and tick - last_checkpoint < checkpoint_ticks):
            return
        if cutoff is not None and time.monotonic() >= wall_end:
            return
        from training.laya_ops_checkpoint import capture
        controller = {"run_id": run_id, "seed": seed, "settings": dataclasses.asdict(settings), "decision_limit": decisions, "reached": reached,
                      "objective_mode": objective_mode,
                      "results": results, "samples": samples, "measurement": measurement, "summary": summary,
                      "stall": stall, "c6": c6.snapshot(), "previous_service_facts": previous_service_facts,
                      "research": objective.snapshot() if objective else None,
                      "elapsed_wall": elapsed_before + time.monotonic() - active_started,
                      "checkpoint_tick": tick, "extra_recipes": tuple(adapter.extra_recipes)}
        if settings.ops_sustained_grid_deficit:
            controller["grid_pressure"] = pressure
        if settings.ops_science_commissioning:
            controller["steady_deficit"] = deficit
        if force_extend is True:
            controller["force_extend"] = True
        if settings.ops_shared_intermediate_lines:
            controller["shared_demand_samples"] = shared_demand_samples
        destination = Path(checkpoint_dir) / f"tick-{tick}-decision-{summary['decisions']}"
        if destination.exists():
            return
        meta = capture(adapter, policy, session, destination, controller)
        last_checkpoint = meta["tick"]
        summary["latest_checkpoint"] = {"path": str(destination), "tick": meta["tick"],
                                         "capture_seconds": meta["capture_seconds"]}

    default_catalog = Settings().catalog
    cached_after_facts: dict | None = None
    cached_after_extra: set[str] = set()
    cached_after_shortages: bool = False
    cached_economics: dict | None = None
    lab_site_checked = False

    def observe_research(reports, facts):
        nonlocal lab_site_checked
        research = research_observation(reports, tick=facts["tick"], surface="nauvis", force="player",
                                        requested=settings.research_target)
        if (settings.ops_dedicated_science_lines and not measurement_only and research.get("available")
                and not research["technology"]["target_completed"] and not lab_site_checked):
            lab_site_checked = True
            if hasattr(session, "reserve_belt_lab_grid"):
                try:
                    session.reserve_belt_lab_grid()
                except WorkStateSignal as error:
                    emit(f"  LAB SITE: {error}")
        if (settings.ops_dedicated_science_lines and not measurement_only and research.get("available")
                and hasattr(session, "owned_lab_observation")):
            owned_labs = research["owned_labs"] = session.owned_lab_observation(research["technology"]["science_packs"])
            if "grid" in owned_labs:
                previous_labs = summary.get("owned_lab_grid") or {}
                if any(previous_labs.get(key) != owned_labs.get(key) for key in ("committed", "packs")):
                    summary.pop("lab_grid_working_sample", None)
                summary["owned_lab_grid"] = owned_labs
                transport = owned_labs.get("transport") or {}
                if transport.get("researching_at_frontier") and owned_labs.get("working"):
                    summary["lab_grid_working_sample"] = transport
        targets = objective.targets(research)
        support_board = compile_status(facts, targets, measurement) if targets else None
        service_ok = bool(support_board and all(n["condition"] == "satisfied" for n in support_board["needs"]
                                               if n["item"] in SUPPORT))
        first, eligibility, evidence = observe_start_and_research(
            objective, research, facts, target=settings.research_target, service_ok=service_ok,
            clean=not results or results[-1].get("classification") not in {"bug", "safety"})
        summary["effective_mission"]["initial_eligibility"] = eligibility
        summary["research_acceptance"] = evidence
        if settings.ops_science_one_per_second and support_board and evidence.get("available"):
            from training.laya_science_frontier import science_capacity_plan

            summary["science_capacity_plan"] = {"tick": facts["tick"], **science_capacity_plan(support_board)}
        rates = evidence.get("science_sps") or {}
        recent = rates.get("recent")
        if recent and recent["end_tick"] - summary.get("last_sps_tick", -3600) >= 3600:
            emit(f"  RECENT {format_sps(recent)}")
            summary["last_sps_tick"] = recent["end_tick"]
        return research, support_board, first, eligibility, evidence

    def finish_research(tick, evidence):
        if "R1" not in reached:
            reached.append("R1")
            summary.setdefault("phase_ticks", {})["R1"] = tick - samples[0][0]
            append_journal(journal, {"run_id": run_id, "event": "phase_reached", "phase": "R1",
                                    "tick": tick, "acceptance_version": evidence["version"]})
        append_journal(journal, {"run_id": run_id, "event": "research_acceptance", **evidence})
        emit(f"RESEARCH COMPLETE: {settings.research_target} at tick {tick}")
        summary["stop"] = "research_complete"

    while decisions is None or index + 1 < decisions:
        index += 1
        if strict_target and summary.get('strict_current_at_end', {}).get(strict_target) is True:
            summary['stop'] = 'strict_target_reached'
            break
        if should_stop():
            summary["stop"] = "stopped"
            break
        if time.monotonic() >= wall_end:
            summary["stop"] = "wall_budget"
            break
        loop_timing.begin()
        if cached_economics is not None:
            economics = cached_economics
            cached_economics = None
        else:
            economics = session.economics() if hasattr(session, "economics") else None
        adapter.extra_recipes = recipe_demand(results, economics)
        reports = None
        if objective:
            reports, _ = loop_timing.measure("research_reads", collect_research_reports, session.bridge,
                                             surface="nauvis", force="player", requested=settings.research_target)
            packs = ((reports.get("research") or {}).get("technology") or {}).get("science_packs", {})
            adapter.extra_recipes = (*adapter.extra_recipes, *packs, "lab")
        need_extra = set(getattr(adapter, "extra_recipes", ()))
        need_shortages = bool(getattr(adapter, "observe_ingredient_shortages", False))
        if (
            index >= 1
            and cached_after_facts is not None
            and objective is None
            and not (need_extra - cached_after_extra)
            and (not need_shortages or cached_after_shortages)
        ):
            facts, observation_seconds = cached_after_facts, 0.0
        else:
            facts, observation_seconds = loop_timing.measure("observation", query)
        cached_after_facts = None
        if hasattr(session, "observe_invocations"):
            for operation_id, observation in session.observe_invocations():
                append_journal(journal.parent / "clean-decisions.jsonl", {"event": "operation_observation", "run_id": run_id,
                        "operation_id": operation_id, "tick": facts["tick"], "outcome": observation})
        support_board = None
        if objective:
            research, support_board, first, eligibility, evidence = observe_research(reports, facts)
            if first:
                append_journal(journal, {"run_id": run_id, "event": "mission_start", **summary["effective_mission"],
                                        "initial_eligibility": eligibility})
            if first and eligibility["state"] == "inherited":
                # A target the save already completed can never be earned: refuse before any decision.
                import json
                try:
                    manifest = json.loads((Path(getattr(adapter, "root", None)) / "manifest.json").read_text())
                except (OSError, TypeError, ValueError):
                    manifest = {}
                message = refusal_message(settings.research_target, manifest, tick=facts["tick"],
                                          evidence="first live research observation")
                append_journal(journal, {"run_id": run_id, "event": "mission_refused",
                                        "reason": "research_target_already_complete", "message": message})
                emit("MISSION REFUSED: " + message)
                summary["stop"] = "research_target_already_complete"
                summary["refusal"] = message
                break
            if evidence["earned"]:
                finish_research(facts["tick"], evidence)
                break
        prior_facts = previous_service_facts
        summary["production_service"] = item_service_observation(facts, prior_facts, "plastic-bar")
        previous_service_facts = facts
        c6.observe(facts)
        record_c6()
        consumer_fact = consumer_observation.observe(facts)
        samples.append((facts["tick"], dict(facts["production"]), dict(facts["consumption"])))
        measurement = rolling_measurement(samples, settings.rate_window_ticks) or measurement
        if cutoff is not None and time.monotonic() >= wall_end:
            summary["stop"] = "wall_budget"
            break
        if settings.max_game_ticks and facts["tick"] - (loaded_tick if loaded_tick is not None else samples[0][0]) >= settings.max_game_ticks:
            summary["stop"] = "window_timeout"
            break
        get_phase = lambda: research_phase(reached, objective.targets(research)) if objective else current_phase(reached)
        phase = get_phase()
        board = compile_status(facts, phase["targets"], measurement) if phase else None
        while phase and phase["phase_id"] != "R1" and ops_phase_reached(phase, board, c6.snapshot()):
            reached.append(phase["phase_id"])
            summary.setdefault("phase_ticks", {})[phase["phase_id"]] = facts["tick"] - samples[0][0]
            append_journal(journal, {"run_id": run_id, "event": "phase_reached", "phase": phase["phase_id"],
                                    "tick": facts["tick"],
                                    **({"acceptance_version": c6.snapshot()["version"]} if phase["phase_id"] == "C6" else {})})
            emit(f"PHASE REACHED: {phase['phase_id']} {phase['name']} at tick {facts['tick']} ({'Laya choice/output' if phase['phase_id'] == 'C6' else 'rate proxy'})")
            check_acceptance(f"proxy {phase['phase_id']}")
            emit(f"ACCEPTANCE: {summary.get('acceptance')}")
            stall.update(since=0, best_gap=math.inf)
            phase = get_phase()
            board = compile_status(facts, phase["targets"], measurement) if phase else None
        if strict_target and summary.get('strict_current_at_end', {}).get(strict_target) is True:
            summary['stop'] = 'strict_target_reached'
            break
        if phase is None:
            summary["stop"] = "phase_ladder_complete"
            summary["research_completion_verified"] = False
            break
        if settings.until_phase and settings.until_phase in reached:
            summary["stop"] = "window_reached"
            break
        declare_plastic_target(session, board, declared_plastic)
        menu_started = time.monotonic()
        stock = network_stock(facts)
        economics = economics_observation(economics, facts.get("networks"))
        if settings.ops_duplicate_cells_last:
            session.queue_duplicate_cells(economics.get("cells"), economics.get("loans"),
                                          (facts.get("production") or {}).get("passive-provider-chest"))
        economics["capacity"] = mall_capacity(economics, results)
        from orchestrator.operation_observation import assembler_utilization
        economics["utilization"] = assembler_utilization(facts, economics)
        economics["starters"] = getattr(session, "starter_facts", None)
        supply_report, supply_requests = None, None
        if objective and settings.ops_research_supply_deficit and not settings.ops_dedicated_science_lines and not measurement_only:
            supply_report, supply_requests = research_supply_deficits(research, facts, objective, measurement)
        refinery_outputs = (session.refinery_output_observations(facts)
                            if hasattr(session, "refinery_output_observations") else None)
        iron_output = (refinery_outputs or {}).get("iron-plate", {})
        if cutover_sample := iron_output.pop("cutover_production", None):
            append_journal(journal, {"event": "refinery_cutover_production", "run_id": run_id, **cutover_sample})
        retirements = (session.starter_retirement_observations(facts)
                       if hasattr(session, "starter_retirement_observations") else {})
        # A paid plan can disappear from the last failure while its ghosts still
        # need hardware. Keep that supply path open throughout commissioning.
        pending_foundation = any(row.get("installation", {}).get("pending")
                                 for row in (refinery_outputs or {}).values())
        supply_graph = {}
        block_sizing = None
        dedicated_products = set()
        science_active = (settings.ops_dedicated_science_lines and objective and support_board
                          and not measurement_only and objective.state.get("available")
                          and research.get("available") and not research["technology"]["target_completed"])
        # Current research can need a second pack long before the rate ladder
        # reaches S1. Require the same scoped, fresh recipe graph as late play.
        committed_research = bool(settings.ops_research_commitment and science_active
                                  and research.get("current") == research["technology"].get("canonical_name")
                                  and research.get("current") and objective.state.get("initial_eligibility", {}).get("state") == "eligible")
        route_science = settings.ops_science_supply_graph and (committed_research or phase["phase_id"] in {"S1", "R1"})
        science_rows = (session.science_row_census() if science_active and
                        (route_science or settings.ops_science_rate_frontier or settings.ops_lab_outlet_recovery
                         or settings.science_row_headroom_percent is not None)
                        else None)
        if science_active and route_science:
            from training.laya_science_frontier import science_only_products, science_supply_graph
            supply_graph = science_supply_graph(support_board, facts, science_rows, objective.state)
            # During bootstrap a component may still be needed by a standing mall.
            if phase["phase_id"] in {"S1", "R1"}:
                dedicated_products = science_only_products(supply_graph, economics)
        science_demand = {n["item"]: n.get("goal_required_per_s") or 0
                          for n in support_board["needs"]} if science_active else {}
        if settings.ops_compact_science_rows:
            session.science_layout_demand = science_demand
        plate_forecast, mall_forecast = {}, {}
        if settings.ops_science_packet_forecast and settings.ops_roboport_area_planning and science_active:
            from orchestrator.packet_forecast import recurring_hardware
            from training.laya_science_frontier import forecast_plate_shortfalls

            mall_forecast = recurring_hardware(
                bill for result in reversed(results[-128:]) for bill in _demand_bills(result, include_standing=True)
            )
            plate_forecast = forecast_plate_shortfalls(
                support_board, facts, supply_graph, session, refinery_outputs, economics.get("plate_draws"))
        menu = with_economics(compile_options(board, results, facts["tick"], facts.get("recipes"), stock,
                                              facts.get("machines"), getattr(session, "growable", ()),
                                              enabled_recipes=facts.get("enabled_recipes"),
                                              transactions=(economics or {}).get("transactions"),
                                              foundations=getattr(session, "foundation_facts", None),
                                              starters=observed_starters(getattr(session, "starter_facts", None)),
                                              filter_fluid_shortages=(settings.ops_solid_fluid_filter or
                                                  getattr(session, "filter_fluid_shortages_enabled", False)),
                                              steel_promotion=settings.ops_steel_demand_unlocks_promotion,
                                              steel_forecast_rate=(science_demand.get("steel-plate", 0)
                                                                   if settings.ops_steel_demand_horizon else 0),
                                              scale_oil=settings.ops_scale_oil, force_extend=force_extend is True,
                                              construction_projects=economics.get("projects"),
                                              project_inputs=settings.ops_project_construction_inputs,
                                              refinery_outputs=refinery_outputs,
                                              plate_forecast=plate_forecast, mall_forecast=mall_forecast,
                                              starter_retirements=retirements,
                                              research_supply_requests=supply_requests,
                                              dedicated_products=dedicated_products,
                                              construction_networks=(facts.get("networks")
                                                  if settings.ops_supply_construction_ghosts or pending_foundation
                                                  or settings.ops_construction_queue else None),
                                              construction_queue=settings.ops_construction_queue,
                                              current_construction_batch=settings.ops_current_construction_batch,
                                              compact_mall_retry_available=getattr(
                                                  session, "compact_mall_retry_available", None),
                                              imported_mall_observed=observed_imported_mall(
                                                  getattr(adapter, "manifest", None) or {}, facts, economics),
                                              science_source_retry=settings.ops_science_source_retry),
                              results, economics, reconcile_loans=settings.mall_loan_reconciliation)
        if settings.production_service:
            menu = add_c6_consumer_options(menu, phase, facts,
                                           preserve_c6_consumer=settings.ops_c6_consumer_preserve)
        if settings.cable_capacity:
            menu = add_cable_capacity_option(menu, board, phase, facts, results, stock)
        if objective:
            if settings.ops_dedicated_science_lines:
                lab_receipt = next((r for r in reversed(results) if r["operation"] == "research_labs"), None)
                if "owned_labs" in research:
                    # Collect the extra native inventory facts on the next observation.
                    adapter.observe_ingredient_shortages = (
                        track_feed or settings.ops_shared_intermediate_lines or settings.ops_early_input_capacity
                        or research["owned_labs"]["state"] == "ready"
                    )
                crafted_rows = ()
                if (settings.ops_lab_outlet_recovery and settings.ops_incremental_lab_feeds and science_rows
                        and research.get("owned_labs", {}).get("state") == "unowned"):
                    from training.laya_science_frontier import crafted_pack_rows
                    crafted_rows = crafted_pack_rows(science_rows, facts, research)
                menu = add_research_options(menu, board, research, facts, objective, dedicated=True,
                                            crafted_rows=crafted_rows,
                                            lab_receipt=lab_receipt, research_board=support_board,
                                            research_committed=committed_research,
                                            incremental_lab_history=results if settings.ops_incremental_lab_feeds else None,
                                            funded_lab_packet=getattr(session, "funded_lab_packet", None),
                                            construction_projects=economics.get("projects"))
            else:
                menu = add_research_options(menu, board, research, facts, objective)
        if hasattr(session, "preview_options"):
            menu = session.preview_options(menu, economics)
        from training.laya_decision_pacing import apply_waits, multiplier
        elapsed_game_ticks = facts["tick"] - samples[0][0]
        menu = apply_waits(menu, settings, elapsed_game_ticks)
        reserved: Counter = Counter()
        for project in ((economics or {}).get("projects") or {}).values():
            reserved.update(project["reserved"])
        if settings.ops_consumer_choices or getattr(session, "consumer_choices_enabled", False):
            add_consumer_options(menu, facts, results, economics, stock)
        if settings.ops_production_services:
            add_production_service_options(menu, board, facts)
        elif settings.ops_shared_intermediate_lines and hasattr(session, "registered_shared_inputs"):
            shared_inputs = session.registered_shared_inputs()
            if shared_inputs:
                add_production_service_options(menu, board, facts, shared_inputs=shared_inputs)
        science_capacity_ready = (settings.ops_dedicated_science_lines and objective and support_board
                                  and not measurement_only and (settings.ops_early_input_capacity
                                      or research.get("owned_labs", {}).get("state") == "ready"))
        owned_science = frozenset()
        if (settings.ops_dedicated_science_lines and (settings.ops_shared_intermediate_lines or science_capacity_ready)
                and hasattr(session, "acknowledged_science_machines")):
            owned_science = session.acknowledged_science_machines()
        if settings.ops_shared_intermediate_lines:
            loans = economics.get("loans")
            record_demand_sample(shared_demand_samples, facts, loans)
            candidates = shared_intermediate_candidates(board, facts, prior_facts, shared_demand_samples, stock, loans,
                                                        exclude_machines=owned_science)
            add_shared_intermediate_options(menu, candidates, results)
        conversion_inputs = []
        if settings.ops_conversion_input_resume and hasattr(session, "conversion_inputs"):
            conversion_inputs = session.conversion_inputs(facts.get("machines"))
            if conversion_inputs:
                add_conversion_input_options(menu, conversion_inputs)
        add_service_kit_facts(menu, results, stock)
        if settings.ops_plate_capacity_gate:
            menu = apply_plate_capacity_gate(menu, board, facts.get("recipes"), enabled=True, emit=emit)
        if settings.ops_dedicated_science_lines:
            from training.laya_research import add_dedicated_input_capacity, dedicated_science_options
            menu = dedicated_science_options(menu, board, facts, results, research if objective else None,
                                             measurement_only=measurement_only,
                                             incremental_lab_feeds=settings.ops_incremental_lab_feeds,
                                             sequential_packs=settings.ops_dedicated_science_sequential_packs,
                                             workfront=settings.ops_science_workfront, supply_graph=supply_graph,
                                             science_rows=science_rows if settings.ops_science_balanced_start else None,
                                             preserve_c6_consumer=settings.ops_c6_consumer_preserve,
                                             parallel_packs=settings.ops_parallel_science_packs)
            if (settings.ops_finish_science_provider and objective and not measurement_only
                    and research.get("available") and not research["technology"]["target_completed"]):
                from orchestrator.science_provider_finish import options as provider_options
                for option in provider_options(session):
                    menu["options"].append(option)
                    menu["needs"].append({"need_id": option["need_id"], "condition": "available",
                                          "options": [option["option_id"]]})
            if (settings.ops_science_feed_capacity and objective and not measurement_only
                    and research.get("available") and not research["technology"]["target_completed"]):
                from training.laya_research import add_feed_supplements
                add_feed_supplements(menu, session, facts, prior_facts, results)
            if science_capacity_ready:
                add_dedicated_input_capacity(menu, support_board, facts, prior_facts, owned_science,
                                             require_working=research.get("owned_labs", {}).get("state") != "ready")
            if settings.ops_science_rate_frontier and science_active:
                from training.laya_science_frontier import add_rate_frontier
                add_rate_frontier(menu, support_board, facts, prior_facts, science_rows,
                                  objective.state, supply_graph=supply_graph,
                                  propagate_demand=settings.ops_propagated_science_demand)
                if settings.ops_modular_science and settings.ops_propagated_science_demand and supply_graph:
                    from training.laya_science_frontier import add_modular_starts
                    block_sizing = add_modular_starts(
                        menu, support_board, facts, science_rows, supply_graph, results,
                        session, refinery_outputs or {}, economics.get("plate_draws"),
                    )
                elif settings.ops_science_balanced_start and supply_graph:
                    from training.laya_science_frontier import add_balanced_starts
                    add_balanced_starts(menu, support_board, facts, science_rows, supply_graph, results)
        if settings.science_row_headroom_percent is not None:
            from training.laya_science_frontier import size_dedicated_rows

            session.science_row_plans = (size_dedicated_rows(
                menu, support_board, facts, science_rows, settings.science_row_headroom_percent)
                if science_active and settings.ops_propagated_science_demand else {})
            if session.science_row_plans:
                block_sizing = {"status": "demand_sized", "rows": session.science_row_plans}
        if measurement_only:  # The contract offers no mission family (research/labs), whatever a builder adds.
            menu = without_families(menu, FAMILIES)
        observe_site = getattr(session, "blocked_site_revision", None)
        projects = economics.get("projects") or {}
        apply_site_retry_facts(menu, results, facts["tick"], stock, projects, observe_site,
                               mall_slots=economics.get("slots") if settings.ops_mall_capacity_retry else None,
                               raw_input_retry=settings.ops_suppress_raw_input_loan_retry,
                               steel_site_reselect=settings.ops_steel_unavailable_site_reselect)
        add_producing_retry_facts(menu, results, facts["tick"])
        menu = apply_terminal_extension_filter(menu, enabled=settings.ops_hard_filter_terminal_extension_block, emit=emit)
        if settings.ops_duplicate_cells_last:
            menu = withhold_second_cells(menu, session.waiting_second_cells())
        if settings.ops_science_source_retry and science_active:
            add_science_source_retry_facts(menu, results, facts["tick"])
        add_starter_retirement_facts(menu, retirements, facts.get("recipes") or {})
        live_goal = ((settings.ops_science_project_demand or settings.ops_science_order_queue)
                     and objective is not None and not measurement_only and research.get("available") is True
                     and research["technology"]["target_completed"] is False)
        packets = construction_packets(
            menu, results, economics,
            science_project_demand=live_goal and settings.ops_science_project_demand,
            science_order_queue=live_goal and settings.ops_construction_queue and settings.ops_science_order_queue)
        if settings.ops_construction_queue:
            if settings.ops_blocked_order_recovery:
                link_blocked_orders(menu, results, packets, stock, facts["tick"])
            prioritize_orders(menu, economics, facts.get("recipes"), facts.get("machines"))
        local = {}
        bridge_survey = None
        mall_trace = None
        observe_ghosts = None
        read_observation = getattr(adapter, "_read_observation", None)
        if (getattr(adapter, "runtime", None) == "disposable_saved_world" and callable(read_observation)
                and (facts.get("surface"), facts.get("force")) == ("nauvis", "player")):
            from orchestrator.foundation_capacity import production_survey

            surface, force = facts["surface"], facts["force"]
            native_items = LOCAL_SUPPLY_ITEMS.union(*(packet_supply_items(packet) for packet in packets.values()))
            native_items |= {machine["recipe"] for machine in facts.get("machines") or ()
                             if machine.get("recipe") and machine.get("status") in STATUS_BUCKETS["power"]}
            pending_power = (bridge_waits(results, surface, force) if settings.ops_power_bridge_continuation else {})
            arm_targets = bridge_arm_targets(pending_power) if settings.ops_power_bridge_pairs else {}
            sample = production_survey(read_observation, surface, force, native_items,
                                       remote_power=settings.ops_remote_power_consumers,
                                       bridge_targets=tuple(pending_power), mall_cells=economics.get("cells"),
                                       **({"steady_power": True} if settings.ops_science_commissioning else {}),
                                       **({"bridge_arms": tuple(arm_targets.values())} if arm_targets else {}))
            mall_trace = mall_inputs.diagnose(sample, economics.get("cells"), economics.get("loans"),
                                              previous=previous_local_production)
            if economics.get("slots") is not None:
                economics["slots"] = {**economics["slots"], "input_trace": mall_trace}
            local = local_production(sample, previous_local_production)
            if pending_power and sample:
                local["stranded_bridges"] = stranded_bridges(sample, pending_power, arm_targets=arm_targets)
            if pending_power:
                # Journal the native joins even when no option qualified. Network IDs for
                # matching poles and loads need not equal the flow grid key in the board.
                bridge_survey = {
                    "targets": [{"anchor": list(point), "prefix": r["details"]["submitted_plan_sha256"],
                                 "ack_tick": r["details"].get("bridge_ack_tick")} for point, r in pending_power.items()],
                    "tick": (sample or {}).get("tick"),
                    "anchors": (sample.get("bridge_anchors") or []) if sample else None,
                    "loads": (sample.get("bridge_loads") or []) if sample else None,
                    "eligible_grids": sorted(local.get("stranded_bridges", {})) if sample else None,
                }
                if arm_targets:
                    bridge_survey["arm_targets"] = [{"anchor": list(k), "arm": list(v)} for k, v in arm_targets.items()]
                    bridge_survey["machine_pairs"] = (sample.get("bridge_pairs") or []) if sample else None
            if settings.ops_remote_power_consumers and sample:
                local["remote_consumers"] = sample.get("remote_consumers") or []
            if sample and (not previous_local_production or sample["tick"] != previous_local_production["tick"]):
                previous_local_production = sample
            if hasattr(session, "client"):
                observe_ghosts = lambda targets: observe_packet_ghosts(session.client, surface, force, targets)
        if settings.ops_sustained_grid_deficit:
            pressure = grid_pressure(local, pressure)
            local["grids"] = {key: {**grid, "brownout": pressure.get(key, {"sustained": False})}
                              for key, grid in (local.get("grids") or {}).items()}
        if settings.ops_science_commissioning:
            deficit = steady_deficit(local, deficit)
            local["grids"] = {key: {**grid, "steady_deficit": deficit.get(key, {"sustained": False})}
                              for key, grid in (local.get("grids") or {}).items()}
        add_construction_packet_facts(menu, packets, local, facts, observe_ghosts)
        # The survey's recipe scope includes suppliers named by the completed menu.
        # The active science supply chain can extend beyond the current
        # bootstrap phase. Its disconnected machines serve the same goal.
        power_board = board
        if settings.ops_compact_science_rows and science_active:
            power_board = {"needs": [*board["needs"], *support_board["needs"]]}
        add_power_options(menu, power_board, local, results, stock, facts["tick"])
        if local:
            apply_measured_delivery(board, local)
            if support_board:
                apply_measured_delivery(support_board, local)
        compact = compact_status(board, physical=physical_supply(
            (support_board or board) if objective else board, local, refinery_outputs, include_machines=False,
        ))
        if settings.ops_district_relief and objective and not measurement_only:
            from training.laya_expansion_relief import add_expansion_relief
            previous_districts = add_expansion_relief(
                menu, compact, previous_districts, episode_id=getattr(session, "episode_id", None),
                tick=facts["tick"], projects=projects,
            )
        catalog = OPS_CATALOG if settings.catalog == default_catalog else settings.catalog
        scopes = list(phase["scopes"])
        if settings.ops_construction_queue:
            scopes.append("mission.construction_queue")
        if settings.ops_provider_pressure:
            add_provider_pressure(menu, economics, packets, refinery_outputs or {})
            scopes.append("mission.provider_pressure")
        guidance = load_guideline_context(ROOT, scopes, catalog=catalog, max_rules=32)
        # The brief comes first and has its room reserved; the doc rules fill what is left.
        shown = {g["rule_id"] for g in guidance["guidelines"]}
        told = brief(results, board, phase, summary.get("phase_ticks", {}), samples[0][0], shown,
                     economics=economics)
        rules = fit_rules(guidance["guidelines"], told)
        if len(rules) < len(shown):  # Tag only the rules that made it in.
            told = brief(results, board, phase, summary.get("phase_ticks", {}), samples[0][0],
                         {g["rule_id"] for g in rules}, economics=economics)
        state = {"brief": told,
                 "observation_digest": {"factory_status": compact, "mission_phase": phase["phase_id"],
                                        "advanced_circuit_consumer": consumer_fact,
                                        "mall_economics": economics,
                                        **({"starter_retirement": retirements} if retirements else {}),
                                        "transactions": (economics or {}).get("transactions", {}),
                                        "saved_world": {"provider_stock": {"network": stock},
                                                        "source_networks": facts.get("networks", {}),
                                                        "reserved_stock": {"network": dict(reserved)}}},
                 "guidelines": rules}
        if objective:
            state["observation_digest"]["research"] = {
                "observation": research, "objective": objective.brief(),
                "feature_sample": decision_research_sample(research, facts, objective),
            }
            if support_board and research.get("owned_labs", {}).get("state") == "ready":
                state["observation_digest"]["research"]["pack_capacity"] = {
                    need["item"]: {key: need[key] for key in (
                        "condition", "required_per_s", "measured_per_s", "capacity_per_s", "short_inputs")}
                    for need in support_board["needs"] if need["item"] in support_board["targets"]
                }
            if block_sizing is not None:
                state["observation_digest"]["research"]["modular_science"] = block_sizing
            if supply_report is not None:
                state["observation_digest"]["research"]["supply_deficit"] = link_research_supply_options(supply_report, menu)
        if settings.decision_wait_schedule != "off":
            state["observation_digest"]["decision_pacing"] = {
                "schedule": settings.decision_wait_schedule, "clock": "elapsed_game_ticks",
                "elapsed_ticks": elapsed_game_ticks, "wait_multiplier": multiplier(settings, elapsed_game_ticks),
                "maximum_multiplier": settings.decision_wait_max_multiplier,
                "minimum_wait_ticks": settings.decision_wait_min_ticks}
        if conversion_inputs:
            state["observation_digest"]["conversion_inputs"] = conversion_inputs
        if settings.ops_chain_economics:
            state["observation_digest"]["committed_chain"] = committed_chain_facts(economics)
        if rocket_feed_enabled:
            from training.laya_rocket_feed import add_rocket_feed_options
            observed = add_rocket_feed_options(menu, session.rocket_feed_observation())
            state["observation_digest"]["rocket_feed"] = summary["rocket_feed"] = observed
        if platform_launch_enabled:
            from training.laya_rocket_feed import add_platform_launch_options
            launch = session.platform_starter_launch_observation()
            add_platform_launch_options(menu, launch)
            state["observation_digest"]["platform_starter_launch"] = summary["platform_starter_launch"] = launch
        if platform_collector_enabled:
            from training.laya_rocket_feed import add_platform_collector_options
            collector = session.platform_collector_observation()
            add_platform_collector_options(menu, collector, results)
            state["observation_digest"]["platform_collector"] = summary["platform_collector"] = collector
        # Later builders add options that were absent from packet and extension assembly.
        # Apply the same retry facts to those families without re-surveying earlier options.
        apply_site_retry_facts({"options": [o for o in menu["options"] if o["family"] in {
            *POWER_OPERATIONS, "rocket_feed", "platform_starter_launch", "platform_collector",
        }]}, results, facts["tick"], stock, projects, observe_site)
        if settings.ops_priority_respects_unchanged_failure:
            suppress_unchanged_failure_priority(menu)
        loop_timing.record("menu", menu_started)
        if process_trace is None:
            choice, policy_seconds = loop_timing.measure("policy", policy.choose, state, menu)
        else:
            choice, policy_seconds = loop_timing.measure(
                "policy", process_trace.call, index, facts["tick"], "policy", None, policy.choose, state, menu,
            )
        chosen = next(o for o in menu["options"] if o["option_id"] == choice["option_id"])
        emit(f"DECISION {index} phase={phase['phase_id']} tick={facts['tick']} need={chosen['need_id']} "
             f"p={choice['probability']:.3f} rules={','.join(sorted(set(choice['rules'])))}: {chosen['summary']}")
        status = _status_line(compact)
        emit(f"  STATUS: {status}")
        if mall_trace and (line := mall_inputs.summary(mall_trace)):
            emit(f"  {line}")
        record = {"run_id": run_id, "event": "decision", "index": index, "tick": facts["tick"],
                  "phase": phase["phase_id"], "choice": {k: choice[k] for k in ("option_id", "need_id", "probability")},
                  "summary": chosen["summary"], "operation_preview": chosen.get("operation_preview"),
                  "extension_search": chosen.get("extension_search"),
                  "refinery_output": chosen.get("refinery_output"),
                  **({"params": chosen["params"]} if "steel_site" in (chosen.get("params") or {}) else {})}
        append_journal(journal, record)
        # Observe the owned seed at the chosen operation, outside scoring and the C6 measurement window.
        steel_sample = None
        if steel_monitor is not None and (facts.get("surface"), facts.get("force")) == ("nauvis", "player"):
            steel_sample, elapsed = loop_timing.measure("observation", steel_monitor.sample, session, facts["tick"])
            observation_seconds += elapsed
        # Fresh baseline after selection, immediately before execution; never reuse a rate-window baseline.
        try:
            if c6.explicit_choice(chosen):
                choice_facts, choice_observation_seconds = loop_timing.measure("observation", query)
                observation_seconds += choice_observation_seconds
            else:
                choice_facts = facts
        except Exception:  # Extra instrumentation failure must not prevent the selected operation.
            choice_facts = {}
        c6.choose(chosen, choice_facts, index=index)
        record_c6()
        operation_span = "selected_wait" if chosen["family"] == "wait" else "operation"
        operation_started = time.monotonic()
        if chosen["family"] == "wait":
            if process_trace is None:
                adapter.advance(chosen["wait_ticks"])
            else:
                process_trace.call(index, facts["tick"], "wait", chosen["option_id"],
                                   adapter.advance, chosen["wait_ticks"])
            result = {"ok": True, "operation": "wait", "params": {"ticks": chosen["wait_ticks"]}}
            if "base_wait_ticks" in chosen:
                result["params"]["base_ticks"] = chosen["base_wait_ticks"]
        else:
            try:
                if hasattr(session, "last_operation_id"):
                    session.last_operation_id = None
                if process_trace is None:
                    result = session.run(chosen["family"], **chosen["params"])
                else:
                    result = process_trace.call(index, facts["tick"], "operation", chosen["option_id"],
                                                session.run, chosen["family"], **chosen["params"])
            except Exception as error:  # A tooling bug is recorded and the run continues; three in a row stop it.
                result = {"ok": False, "operation": chosen["family"], "params": chosen["params"],
                          "code": "tool_error", "classification": "bug", "state": "failed",
                          "message": f"{type(error).__name__}: {error}"[:400]}
                if getattr(session, "last_operation_id", None):
                    result["operation_id"] = session.last_operation_id
                summary["failures"] += 1
        operation_seconds = loop_timing.record(operation_span, operation_started)
        result["tick"] = facts["tick"]
        result["option_id"] = chosen["option_id"]
        result["product"] = chosen.get("product")
        result["need_id"] = chosen["need_id"]  # per-need no-progress facts
        if result.get("code") == "material_shortage":  # What was in stock when it failed, to see change later.
            result["stock_at"] = {item: stock.get(item, 0) for item in ((result.get("details") or {}).get("required") or {})}
        if chosen["family"] != "wait" and not result.get("ok") and result.get("code") not in BUILT:
            # The blocker's signature: stock of the items the refusal names, to see later whether it changed.
            result["blocker_stock"] = {item: int(stock.get(item, 0)) for item in blocker_items(result)}
        results.append(result)
        after_extra = set(getattr(adapter, "extra_recipes", ()))
        after_shortages = bool(getattr(adapter, "observe_ingredient_shortages", False))
        if process_trace is None:
            after, after_observation_seconds = loop_timing.measure("observation", query)
        else:
            after, after_observation_seconds = loop_timing.measure(
                "observation", process_trace.call, index, facts["tick"], "observation", chosen["option_id"], query,
            )
        observation_seconds += after_observation_seconds
        cached_after_facts = after
        cached_after_extra = after_extra
        cached_after_shortages = after_shortages
        if c6.explicit_choice(chosen):
            c6.outcome(result)
        c6.observe(after)
        record_c6()
        if hasattr(session, "post_decision_bundle"):
            post_bundle = session.post_decision_bundle(bounded=bool(objective))
            after_transactions = post_bundle["material_transactions"]
            post_batches = post_bundle["active_batch_crafts"]
            post_network = post_bundle["built_network"]
            cached_economics = post_bundle.get("economics")
        else:
            after_transactions = session.material_transactions() if hasattr(session, "material_transactions") else {}
            post_batches = None
            post_network = None
            cached_economics = None
        if (result["product"] is not None and isinstance(facts.get("production"), Mapping)
                and isinstance(after.get("production"), Mapping)):
            product = result["product"]
            delta = int(after["production"].get(product, 0)) - int(facts["production"].get(product, 0))
            if delta >= 0:
                result["product_delta"] = delta
        if site_refusal(result) or typed_fault(result) or deterministic_deferral_cause(result) is not None:
            after_projects = (cached_economics or {}).get("projects")
            result["site_retry_observation"] = site_retry_observation(
                result, network_stock(after), projects if after_projects is None else after_projects, observe_site,
            )
        substituted = result.get("substituted_operation") or {}
        emit(f"  OUTCOME: {'ok' if result.get('ok') else result.get('code')}"
             + (f" -- {result.get('message', '')[:200]}" if not result.get("ok") else "")
             + (f" [hidden {substituted.get('family')} {substituted.get('target')} via {substituted.get('gate')}]"
                if substituted else ""))
        # Keep post-selection diagnostics out of policy inputs, progress counters and checkpoint state.
        feed_sample = None
        if feed_monitor is not None:
            try:
                feed_sample, elapsed = loop_timing.measure("observation", feed_monitor.sample, session, result, after["tick"])
                observation_seconds += elapsed
            except Exception as error:  # A diagnostic must never abort a completed operation or prompt a retry.
                feed_sample = {"state": "unknown", "reason": type(error).__name__, "delivery": "unknown"}
        # Keep the scorer's menu inputs with its distribution for offline replay.
        choice_distribution = choice.get("distribution")
        choice_record = {k: v for k, v in choice.items() if k != "distribution"}
        # Report journal timing in the summary after the decision record has been written.
        loop_timing.measure("journal", _training_record, records,
                         run_id=run_id, index=index, tick=facts["tick"], phase=phase["phase_id"],
                         state=state, needs=menu.get("needs"), goal_reserve=menu.get("goal_reserve"),
                         options=[{k: o.get(k) for k in ("option_id", "family", "need_id", "product",
                                                                      "params", "features", "bill", "bill_owner", "construction_packet",
                                                                      "operation_preview", "extension_search",
                                                                      "refinery_output",
                                                                      "wait_ticks", "base_wait_ticks", "consumer_input_bill",
                                                                      "draws", "power", "slot", "next_slot")} for o in menu["options"]],
                         distribution=choice_distribution, choice=choice_record,
                         **({"steel_seed_readback": steel_sample} if steel_sample is not None else {}),
                         **({"bridge_survey": bridge_survey} if bridge_survey is not None else {}),
                         outcome={**{k: result.get(k) for k in ("ok", "code", "classification", "state", "details", "operation_id",
                                                                 "message", "result")},
                                  # Boundary facts (orchestrator.operation_session.boundary_facts) only when present.
                                  **{k: result[k] for k in BOUNDARY_FACT_FIELDS if k in result},
                                  **{k: result[k] for k in ("site_retry_observation", "product_delta") if k in result},
                                  **({'configuration_receipt': {
                                      k: result[k] for k in ('submitted', 'submission_attempted', 'verified',
                                                            'observed', 'error') if k in result}}
                                     if chosen['family'] == 'raise_stock_gate' else {}),
                                  **({'reconciliation_receipt': {
                                      k: result[k] for k in ('attempted', 'configuration_changed', 'observed', 'error')
                                      if k in result}} if chosen['family'] == 'reconcile_mall_loan' else {}),
                                  **({"feed_readback": feed_sample} if feed_sample is not None else {}),
                                  "ticks": after["tick"] - facts["tick"], "material_transactions": after_transactions,
                                  "typed_outcome": normalize(result, chosen["family"]),
                                  "timing": {"policy_wall_seconds": policy_seconds,
                                             "operation_wall_seconds": operation_seconds,
                                             "observation_wall_seconds": observation_seconds,
                                             "model_client_seconds": choice.get("client_latency_s")}})
        loop_timing.finish(completed=True)
        summary["decisions"] = index + 1
        wall_elapsed = elapsed_before + time.monotonic() - active_started
        game_elapsed = after["tick"] - samples[0][0]
        summary["decision_timing"] = {
            "wall_seconds": wall_elapsed, "game_ticks": game_elapsed,
            "decisions_per_wall_second": summary["decisions"] / wall_elapsed if wall_elapsed > 0 else None,
            "decisions_per_game_second": summary["decisions"] * 60 / game_elapsed if game_elapsed > 0 else None,
            "wait_schedule": settings.decision_wait_schedule,
            "wait_multiplier": multiplier(settings, game_elapsed)}
        summary["mall_utilization"] = economics["utilization"]
        _write_status(status_path, {"run_id": run_id, "index": index, "tick": facts["tick"], "phase": phase,
                                    "research_acceptance": objective.brief() if objective else None,
                                    "reached": reached, "laya_acceptance": summary["laya_acceptance"],
                                    "production_service": summary.get("production_service"), "board": compact, "brief": state["brief"], "choice": {**choice_record, "summary": chosen["summary"]},
                                    "menu": {o["option_id"]: o["summary"] for o in menu["options"]},
                                    "mall_utilization": summary["mall_utilization"],
                                    "mall_inputs": mall_trace,
                                    "decision_timing": summary["decision_timing"],
                                    "decisions": index + 1, "failures": summary["failures"],
                                    "authority": policy.authority})
        if checkpoint_callback is not None or summary["decisions"] % 10 == 0:
            check_acceptance(f"decision {index}")
            if checkpoint_callback is not None:
                cached_after_facts = None
                cached_economics = None
        gap = _goal_gap(compile_status(after, phase["targets"], measurement))
        # Progress is measurable change, not a busy signal (a loan that never finishes once kept a run alive for
        # 2 hours): more machines, fewer missing materials, or a closer goal.
        machines = len(after.get("machines") or [])
        short = shortages(results)
        missing = sum(short.values())
        # Crafting a short item is progress even before the blocked operation is retried.
        made = {item: int((after.get("production") or {}).get(item, 0)) for item in short}
        crafted = any(count > stall["made"].get(item, count) for item, count in made.items())
        finite_credits = []
        if objective:
            from training.laya_research import finite_material_progress
            finite_credits = finite_material_progress(stall.setdefault("demand_credit", {}), results,
                                                      after_transactions, after.get("production") or {})
            crafted = bool(finite_credits)
        stall["made"] = {**stall["made"], **made}
        # An active finite batch whose craft counter rose is progress the shortage map cannot see (internal
        # chemical-ladder batches); a first sighting or an unchanged counter is not.
        batches = (
            post_batches if post_batches is not None else (
                session.active_batch_crafts(**({"bounded": True} if objective else {}))
                if hasattr(session, "active_batch_crafts") else {}
            )
        )
        advancing = batch_advanced(stall["batches"], batches)
        stall["batches"] = batches
        installed = {(tid, tx["intent_sha256"]): sum(tx["installed"].values())
                     for tid, tx in after_transactions.items() if not tx.get("error") and "installed" in tx}
        if settings.ops_dedicated_science_lines:
            installed.update(installed_feedstock_counts(session, stall_installed))
        delivered = batch_advanced(stall_installed, installed)
        # Keep a high-water mark per immutable intent: demolition/rebuild cycles cannot reset the guard.
        for key, count in installed.items():
            stall_installed[key] = max(stall_installed.get(key, 0), count)
        # Poles and roboports the tooling chains out to a distant site (outside the facts' bounds) are
        # construction progress; a high-water mark keeps demolition/rebuild from counting twice.
        network = (
            post_network if post_network is not None
            else (session.built_network() if hasattr(session, "built_network") else None)
        )
        extended = network is not None and stall["network"] is not None and network > stall["network"]
        if network is not None:
            stall["network"] = max(stall["network"] or 0, network)
        # A rung loan that finishes inside one decision never shows as an advancing batch; the next rung the
        # ladder waits at does. A high-water mark keeps a consumed, re-made rung from counting again.
        rungs = ladder_rungs(result)
        climbed = rungs is not None and stall["rungs"] is not None and rungs > stall["rungs"]
        if rungs is not None:
            stall["rungs"] = max(stall["rungs"] if stall["rungs"] is not None else rungs, rungs)
        progress_signals = {"research_units": bool(objective and objective.state.get("progressed")),
                            "machines": machines > stall["machines"], "missing_materials": missing < stall["missing"],
                            "goal_gap": gap < stall["best_gap"] * .95, "material_crafts": crafted,
                            "owned_batch": advancing, "installed": delivered, "network": extended, "ladder": climbed}
        if settings.ops_dedicated_science_lines:
            progress_signals["pack_commissioned"] = dedicated_pack_commissioned(result, results[:-1])
        track_arrivals = objective and settings.ops_dedicated_science_lines and settings.ops_first_lab_arrival
        if track_arrivals:
            seen = stall.setdefault("lab_arrivals", {})
            arrivals = first_lab_arrivals(research, objective, seen)
            if arrivals:
                # Do not credit time spent in a long operation after this survey.
                stall["tick"] = research["owned_labs"]["transport"]["frontier"]["tick"]
                stall["last_reset"] = {"tick": stall["tick"], "reasons": ["first_lab_arrival"],
                                       "material_obligations": []}
        research_completed = None
        if (objective and stall["tick"] is not None and after["tick"] - stall["tick"] >= STALL_TICKS
                and not any(progress_signals.values())):
            # A long operation can span the stall window while the labs are still working.
            # Pair fresh reports with a fresh factory snapshot before declaring a stall.
            reports = collect_research_reports(session.bridge, surface="nauvis", force="player",
                                               requested=settings.research_target)
            after = cached_after_facts = query()
            fresh, _, _, _, evidence = observe_research(reports, after)
            if track_arrivals:
                progress_signals["first_lab_arrival"] = bool(first_lab_arrivals(fresh, objective, seen))
            progress_signals["research_units"] = evidence["progressed"]
            if evidence["earned"]:
                research_completed = evidence
        progressed = any(progress_signals.values())
        stall["machines"], stall["missing"] = max(stall["machines"], machines), min(stall["missing"], missing)
        stall["best_gap"] = min(stall["best_gap"], gap)
        if progressed or stall["tick"] is None:
            stall["tick"] = after["tick"]
            stall["last_reset"] = {"tick": after["tick"], "reasons": [name for name, value in progress_signals.items() if value],
                                  "material_obligations": finite_credits}
        summary["progress_guard"] = {"last_reset": stall.get("last_reset"), "observed_tick": after["tick"],
                                     "stall_after_ticks": STALL_TICKS, "remaining_shortages": short}
        if track_arrivals:
            summary["progress_guard"]["lab_arrivals"] = dict(seen)
        if research_completed is not None:
            finish_research(after["tick"], research_completed)
            break
        # Operations decide in seconds of game time, so the stall limit is game time, not a decision count.
        if after["tick"] - stall["tick"] >= STALL_TICKS:
            summary["stop"] = "stalled"
            guard = summary["progress_guard"]
            if not guard["last_reset"]:  # Older checkpoints kept just the timer.
                guard["last_reset"] = {"tick": stall["tick"], "reasons": ["unknown"]}
            diagnosis = stall_diagnosis(guard, results, summary.get("research_acceptance"))
            guard["diagnosis"] = diagnosis
            emit(f"STALLED: {diagnosis['ticks_since_reset']} ticks since {guard['last_reset']['reasons']} "
                 f"(limit {STALL_TICKS}), science {diagnosis['science_flow']}, "
                 f"most frequent unsuccessful choices {diagnosis['unsuccessful_choices'][:3]}")
            break
        # Busy is not progress either: the mission must reach a new phase or acceptance within the budget.
        mark = (len(reached), len(summary.get("accepted", [])))
        if mark != stall["mark"]:
            stall["mark_tick"] = samples[0][0] if stall["mark"] is None else after["tick"]
            stall["mark"] = mark
        if PHASE_BUDGET_TICKS is not None and after["tick"] - stall["mark_tick"] >= PHASE_BUDGET_TICKS:
            summary["stop"] = "phase_budget"
            emit(f"PHASE BUDGET: {PHASE_BUDGET_TICKS} ticks without a new proxy phase or strict acceptance")
            break
        if summary["failures"] >= 3 and all(r.get("code") == "tool_error" for r in results[-3:]):
            summary["stop"] = "safe_stop_after_repeated_failures"
            break
        # Receipt, progress guard and acceptance state belong to one generation.
        save_checkpoint(after["tick"])
    loop_timing.finish(completed=False)
    summary["decision_loop_timing"] = loop_timing.summary()
    check_acceptance("end")
    summary['stop_classification'] = stop_classification(summary['stop'])
    if checkpoint_dir is not None and samples and not (cutoff is not None and time.monotonic() >= wall_end):
        final_tick = cached_after_facts["tick"] if cached_after_facts is not None else query()["tick"]
        save_checkpoint(final_tick, final=True)
    summary["cumulative_wall_seconds"] = elapsed_before + time.monotonic() - active_started
    session.close()
    # Typed outcomes, not only caught exceptions: an untyped_stuck is a tool fault even when nothing raised.
    summary["codes"] = dict(Counter(r.get("code") or "error" for r in results if not r.get("ok")))
    summary["classifications"] = dict(Counter(r.get("classification") or "unclassified"
                                               for r in results if not r.get("ok")))
    summary["faults"] = operation_faults(results)
    summary.update(summarize_records(records))
    _append(journal, {"run_id": run_id, "event": "summary", **summary})
    if objective:
        rates = objective.state.get("science_sps") or {}
        emit(f"RUN {format_sps(rates.get('run'))}")
        if rates.get("long"):
            emit(f"LONG {format_sps(rates['long'])}")
    emit(f"SUMMARY: stop={summary['stop']} decisions={summary['decisions']} failures={summary['failures']} "
         f"{milestone_report.text(summary.get('milestones'))} "
         f"proxy_phases={','.join(reached) or 'none'} latch_accepted={','.join(summary.get('accepted', [])) or 'none'} "
         f"latch_final={'unknown' if summary.get('accepted_final') is None else ','.join(summary['accepted_final']) or 'none'}")
    return summary


def build_arg_parser() -> argparse.ArgumentParser:
    """CLI parser for standalone ``training.laya_ops_runner`` invocations."""
    parser = argparse.ArgumentParser(description="Run Laya over deterministic Factorio operations.")
    parser.add_argument("--root", type=Path, required=True, help="Owned saved-world root directory")
    parser.add_argument("--journal", type=Path, help="Decision journal output path")
    parser.add_argument("--decisions", type=int, default=0, help="Decision budget (0 = unlimited)")
    parser.add_argument("--measure-ticks", type=int, default=1800)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--fast-execution", action="store_true",
                        help="Enable non-blocking fast yields in deterministic wait loops")
    parser.add_argument("--game-speed", type=float, default=1.0,
                        help="Factorio game speed multiplier (clamped to 0.25..64)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    from training.laya_clean_runner import LiveWorld
    from training.laya_guided_policy import GuidedPolicy

    args = build_arg_parser().parse_args(argv)
    speed = clamp_game_speed(args.game_speed)
    world = LiveWorld(args.root, speed=speed)
    journal = args.journal or (args.root / "evidence" / "clean-decisions.jsonl")
    run_id = args.run_id or f"{args.root.name}-s{args.seed}-{int(time.time())}"
    try:
        world.go_live()
        summary = run(
            world, GuidedPolicy(args.seed), journal=journal,
            decisions=args.decisions or None, measure_ticks=args.measure_ticks,
            seed=args.seed, run_id=run_id, fast_execution=args.fast_execution,
            game_speed=speed,
        )
        print(summary.get("stop", "done"))
    finally:
        world.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
