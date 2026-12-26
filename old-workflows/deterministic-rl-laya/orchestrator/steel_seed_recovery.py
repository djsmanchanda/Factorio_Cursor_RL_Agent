# Path: orchestrator/steel_seed_recovery.py | Purpose: Refeed an exhausted owned steel seed or restore its missing outlet without replacing production or emptying providers.
from __future__ import annotations

import hashlib
import json
import math
import os

from orchestrator import live_base, operation_facts
from orchestrator.construction_coverage import assert_affordable
from orchestrator.parts_mall import MaterialShortage
from orchestrator.session_config import active_session_config
from orchestrator.stage_services import StuckError, _LOGISTIC_REQUEST
from orchestrator.stage_transport import _plan_belt_transport, _through_belt_source, _transport_mode
from orchestrator.work_state import WorkStateSignal
from planners.belt_bridge import DIRECTION_VECTORS
from planners.plan_validation import entity_footprint_tiles, validate_build_plan, validate_no_collisions
from planners.steel_bootstrap import (
    mined_seed_interfaces, steel_seed_intakes, steel_seed_source_taps, steel_seed_through_handoff,
)


class SteelSeedRecoveryWait(RuntimeError):
    """A missing or conflicting fact cannot authorize source recovery."""


class SteelSeedRefeedCoverageWait(SteelSeedRecoveryWait):
    """ops_steel_seed_refeed_logistic_coverage: legal stocked feeds stand outside every logistic network.

    A requester outside every roboport's logistic area is never filled (W8 C0-w8_frontier-s99615:
    the feed chest at (28.5, 3.5) sat 25.5 tiles from each port, empty). ``positions`` are the
    requester tiles that need logistic coverage before any such feed is commissioned.
    """

    code = "steel_seed_refeed_coverage_wait"

    def __init__(self, message, *, positions, candidate):
        super().__init__(message)
        self.positions = [list(position) for position in positions]
        self.candidate = candidate


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _seed_hash(plan):
    return _hash({key: value for key, value in plan.items() if key != "source_recovery"})


def save_seed(path, plan):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(plan, sort_keys=True, allow_nan=False))
    os.replace(temporary, path)


def _units(health):
    units = [row.get("unit") for row in health["entities"]]
    if any(type(unit) is not int or unit <= 0 for unit in units) or len(set(units)) != len(units):
        raise SteelSeedRecoveryWait("steel seed identities are unknown")
    return units


def _row(health, action):
    return next(row for row in health["entities"] if row["expected"] == {
        "name": action["entity"], "position": action["position"]})


def _count(row, key, item):
    if row.get("reads", {}).get(key) != "value":
        raise SteelSeedRecoveryWait(f"steel seed {key} read is unknown")
    contents = row[key]
    if contents == {}:
        contents = []  # Factorio serializes an empty native table as {}.
    if not isinstance(contents, list) or any(
        not isinstance(stack, dict) or not isinstance(stack.get("name"), str)
        or type(stack.get("count")) is not int or stack["count"] < 0 for stack in contents
    ):
        raise SteelSeedRecoveryWait(f"steel seed {key} is malformed")
    return sum(stack["count"] for stack in contents if stack["name"] == item)


def _baseline(health, interfaces):
    furnace = _row(health, interfaces["furnace"])
    if (furnace.get("reads", {}).get("lifetime_crafts") != "value"
            or type(furnace.get("lifetime_crafts")) is not int or furnace["lifetime_crafts"] < 0):
        raise SteelSeedRecoveryWait("steel seed craft counter is unknown")
    return {"tick": health["tick"], "crafts": furnace["lifetime_crafts"],
            "provider_steel": _count(_row(health, interfaces["provider"]), "contents", "steel-plate")}


def _valid_sample(value):
    return (isinstance(value, dict) and set(value) == {"tick", "crafts", "provider_steel"}
            and all(type(count) is int and count >= 0 for count in value.values()))


def _source_health(client, surface, force, action, *, expected_unit=None, allow_empty=False):
    health = live_base.plan_entity_health(client, surface, force,
        {"phases": [{"name": "iron_source_identity", "actions": [action]}]})
    row = health["entities"][0]
    if not row["found"] or row.get("type") != "transport-belt":
        raise SteelSeedRecoveryWait("iron output terminal is missing")
    unit = _units(health)[0]
    if expected_unit is not None and unit != expected_unit:
        raise SteelSeedRecoveryWait("iron output terminal identity changed")
    cardinal = {0: "north", 4: "east", 8: "south", 12: "west"}.get(row.get("direction"))
    if cardinal != action["direction"]:
        raise SteelSeedRecoveryWait("iron output terminal heading changed")
    iron = _count(row, "belt_contents", "iron-plate")
    total = sum(stack["count"] for stack in row["belt_contents"]) if row["belt_contents"] != {} else 0
    if total != iron or (not allow_empty and not iron):
        raise SteelSeedRecoveryWait("iron output terminal has no verified pure iron supply")
    return unit


def _terminal(client, surface, force, provider):
    tail = _through_belt_source(client, surface, "iron-plate", provider)
    for _ in range(64):
        if tail is None:
            break
        entity = live_base.entity_at(client, surface, tail)
        if not entity or entity.get("type") != "transport-belt" or entity.get("force") != force:
            break
        direction = live_base.transport_belt_direction_at(client, surface, tail)
        if direction not in DIRECTION_VECTORS:
            break
        dx, dy = DIRECTION_VECTORS[direction]
        following = (tail[0] + dx, tail[1] + dy)
        next_entity = live_base.entity_at(client, surface, following)
        if next_entity is None:
            action = {"action_type": "place_ghost", "entity": entity["name"],
                      "position": {"x": tail[0], "y": tail[1]}, "direction": direction}
            unit = _source_health(client, surface, force, action)
            return tail, action, unit
        tail = following
    raise SteelSeedRecoveryWait("steel seed waits for an unused verified iron-output terminal")


def _logistic_feed(surface, force, endpoint, inserter, *, count=_LOGISTIC_REQUEST):
    return {"surface": surface, "force": force, "phases": [{"name": "steel_seed_iron_refeed",
        "actions": [inserter, {"action_type": "place_ghost", "entity": "requester-chest",
            "position": {"x": endpoint[0], "y": endpoint[1]},
            "logistic_request": {"name": "iron-plate", "count": count}}]}]}


def _stocked_requester(client, surface, force, repair):
    try:
        # Use execution's transferable stock, pending-ghost accounting and
        # allocator. Requester WIP and another project's chest are not stock.
        assert_affordable(client, surface, force, repair, "steel_seed_refeed", lambda _: None)
    except MaterialShortage as shortage:
        return "requester-chest" not in shortage.required
    return True


def logistic_refeed_retirement_actions(plan):
    record = plan.get("source_recovery", {})
    if record.get("transport_mode") != "logistic":
        return []
    repair = record.get("plan")
    if record.get("plan_sha256") != _hash(repair) or not any(
        repair == _logistic_feed(plan["surface"], plan["force"], endpoint, inserter)
        for endpoint, _, inserter in steel_seed_intakes(plan)
    ):
        raise SteelSeedRecoveryWait("steel seed logistic retirement ownership changed")
    return [{"action_type": "remove_entity", "entity": a["entity"], "position": a["position"]}
            for phase in repair["phases"] for a in phase["actions"]]


def prepare_seed_refeed(client, surface, force, plan, provider, *, reserved_tiles=()):
    """Observe viability, then return one durable additive transport transaction.

    Ownership comes from the episode seed plan; native unit identities bind a
    persisted repair to those same entities on retries. No historical recipe
    fallback, new furnace, provider, removal or gate change is used. A stocked
    requester can serve this one furnace when no legal belt connection fits.
    """
    interfaces = mined_seed_interfaces(plan)
    if interfaces is None:
        return None
    if plan.get("surface") != surface or plan.get("force") != force:
        raise SteelSeedRecoveryWait("steel seed plan scope is unknown")
    health = live_base.plan_entity_health(client, surface, force, plan)
    if not all(row["found"] for row in health["entities"]):
        if "source_recovery" in plan:
            raise SteelSeedRecoveryWait("owned steel seed recovery target disappeared")
        return None  # Original, unfinished construction still owns this pass.
    units = _units(health)
    drill = _row(health, interfaces["drill"])
    reads = drill["reads"]
    resources = drill.get("resources_in_mining_area")
    if (reads.get("resources_in_mining_area") != "value" or reads.get("mining_area") != "value"
            or not isinstance(resources, list) and resources != {}):
        raise SteelSeedRecoveryWait("steel seed mining-area census is unknown")
    exhausted = (drill["status"] == "no_minable_resources" and resources in ([], {})
                 and reads.get("mining_target") == "absent")
    operation_facts.record("steel_seed_source_viability", tick=health["tick"], surface=surface,
                          force=force, units=units, state="exhausted" if exhausted else "not_exhausted",
                          observation=health)
    record = plan.get("source_recovery")
    if record is None and not exhausted:
        return None
    for action, recipe in ((interfaces["furnace"], "steel-plate"),):
        row = _row(health, action)
        if (row["reads"].get("recipe") not in ("value", "absent")
                or row.get("recipe") not in (None, recipe)):
            raise SteelSeedRecoveryWait("owned steel furnace recipe is unknown or changed")
    if record is not None:
        if (not isinstance(record, dict) or type(record.get("version")) is not int or record["version"] != 1
                or record.get("seed_sha256") != _seed_hash(plan) or record.get("units") != units
                or record.get("plan_sha256") != _hash(record.get("plan"))
                or type(record.get("source_unit")) is not int or record["source_unit"] <= 0
                or type(record.get("delivery_observed")) is not bool
                or not _valid_sample(record.get("baseline"))
                or "submission" not in record or "built_baseline" not in record
                or any(record[key] is not None and not _valid_sample(record[key]) for key in ("submission", "built_baseline"))
                or (record["built_baseline"] is not None and record["submission"] is None)
                or (record["delivery_observed"] and record["built_baseline"] is None)):
            raise SteelSeedRecoveryWait("steel seed recovery ownership or plan changed")
        repair = record["plan"]
        validate_build_plan(repair)
        validate_no_collisions([("seed", plan), ("refeed", repair)])
        mode = record.get("transport_mode", "belt")
        allowed = {"inserter", "transport-belt", "underground-belt"} if mode == "belt" else {"inserter", "requester-chest"}
        if (repair.get("surface") != surface or repair.get("force") != force
                or mode not in {"belt", "logistic"}
                or any(a.get("action_type") != "place_ghost" or a.get("entity") not in allowed
                    for phase in repair["phases"] for a in phase["actions"])):
            raise SteelSeedRecoveryWait("steel seed recovery must remain additive in its owned scope")
        if mode == "logistic" and not any(
            repair == _logistic_feed(surface, force, endpoint, inserter)
            for endpoint, _, inserter in steel_seed_intakes(plan)
        ):
            raise SteelSeedRecoveryWait("steel seed logistic feed differs from its furnace intake")
        _source_health(client, surface, force, record["source"],
                       expected_unit=record["source_unit"], allow_empty=True)
        return record
    tail, source, source_unit = _terminal(client, surface, force, provider)
    centre = interfaces["furnace"]["position"]
    reserved = set(reserved_tiles)
    blocked = set(reserved)
    for phase in plan["phases"]:
        for action in phase["actions"]:
            blocked.update(entity_footprint_tiles(action))
    blocked.update(steel_seed_through_handoff(tail, source["direction"]))
    nearby = live_base.occupied_tiles(client, surface,
        (min(centre["x"], tail[0]) - 5, min(centre["y"], tail[1]) - 5),
        (max(centre["x"], tail[0]) + 5, max(centre["y"], tail[1]) + 5)) | blocked
    candidates = []
    tap_observations = []
    route_attempts = 0
    for tap, tap_heading, tap_actions in steel_seed_source_taps(tail, source["direction"]):
        tap_tiles = {tile for action in tap_actions for tile in entity_footprint_tiles(action)}
        tap_observations.append({"position": tap, "reserved": sorted(tap_tiles & reserved),
                                 "blocked": sorted(tap_tiles & nearby)})
        if tap_tiles & nearby:
            continue
        for endpoint, heading, inserter in steel_seed_intakes(plan):
            endpoint_tile = (math.floor(endpoint[0]), math.floor(endpoint[1]))
            if (entity_footprint_tiles(inserter) | {endpoint_tile}) & (nearby | tap_tiles):
                continue
            try:
                route_attempts += 1
                actions, _, _ = _plan_belt_transport(client, surface, force, "iron-plate", tap, endpoint,
                    reuse_existing=False, max_belt_route_tiles=256,
                    additional_blocked=blocked | tap_tiles | set(entity_footprint_tiles(inserter)),
                    destination_is_belt=True, destination_belt_direction=heading,
                    planned_belt_source=tap, through_flow_direction=tap_heading,
                    required_belt_type="transport-belt", defer_required_tier_affordability=True)
                # The shared belt-to-belt bridge joins existing endpoints.
                # Both endpoints here are new: explicitly own and price them.
                pickup = {"action_type": "place_ghost", "entity": "transport-belt",
                          "position": {"x": endpoint[0], "y": endpoint[1]}, "direction": heading}
                actions = [a for a in actions if a.get("position") not in (tap_actions[1]["position"], pickup["position"])]
                repair = {"surface": surface, "force": force, "phases": [{"name": "steel_seed_iron_refeed",
                    "actions": [*tap_actions, *actions, pickup, inserter]}]}
                if any(a.get("action_type") != "place_ghost" for a in actions):
                    raise ValueError("seed recovery must be additive")
                validate_build_plan(repair)
                validate_no_collisions([("seed", plan), ("refeed", repair)])
                candidates.append(repair)
            except (StuckError, ValueError):
                continue
            except WorkStateSignal as error:
                if error.code != "direct_belt_approach_wait":
                    raise
    operation_facts.record("steel_seed_refeed_options", source=source, source_unit=source_unit,
                          taps=tap_observations, belt_route_attempts=route_attempts, belt_plans=len(candidates))
    mode = "belt"
    if not candidates and _transport_mode("steel-plate", "iron-plate", 1) == "logistic":
        # A one-furnace repair can use the shared low-demand bot contract.
        # Require an existing chest: making a new logistic chest can depend on
        # this very steel/advanced-circuit ladder. Funding still owns the bill.
        for endpoint, _, inserter in steel_seed_intakes(plan):
            repair = _logistic_feed(surface, force, endpoint, inserter)
            tiles = {tile for a in repair["phases"][0]["actions"] for tile in entity_footprint_tiles(a)}
            if not tiles & nearby and _stocked_requester(client, surface, force, repair):
                validate_build_plan(repair)
                validate_no_collisions([("seed", plan), ("refeed", repair)])
                candidates.append(repair)
        mode = "logistic"
    if not candidates:
        raise SteelSeedRecoveryWait("steel seed has no legal source pickup/belt route or stocked low-demand logistic intake")
    repair = min(candidates, key=lambda p: len(p["phases"][0]["actions"]))
    record = {"version": 1, "transport_mode": mode, "seed_sha256": _seed_hash(plan), "units": units,
              "source": source, "source_unit": source_unit, "plan": repair,
              "plan_sha256": _hash(repair), "baseline": _baseline(health, interfaces),
              "submission": None, "built_baseline": None, "delivery_observed": False}
    plan["source_recovery"] = record
    operation_facts.record("steel_seed_refeed_plan", **record)
    return record


def update_seed_refeed(plan, health):
    record = plan.get("source_recovery")
    if record is None:
        return
    if _units(health) != record["units"]:
        raise SteelSeedRecoveryWait("steel seed recovery identities changed")
    observed = _baseline(health, mined_seed_interfaces(plan))
    baseline = record.get("built_baseline")
    if record.get("submission") is None or baseline is None:
        operation_facts.record("steel_seed_refeed_progress", state="awaiting_submission_or_construction",
                              observed=observed, delivery_observed=False)
        return
    if observed["tick"] < baseline["tick"] or observed["crafts"] < baseline["crafts"]:
        raise SteelSeedRecoveryWait("steel seed recovery clock or craft counter reset")
    delivered = observed["crafts"] > baseline["crafts"] and observed["provider_steel"] > baseline["provider_steel"]
    record["latest"] = observed
    record["delivery_observed"] = record["delivery_observed"] or delivered
    operation_facts.record("steel_seed_refeed_progress", baseline=baseline, observed=observed,
                          delivery_observed=record["delivery_observed"], units=record["units"])


def note_seed_refeed_submission(client, surface, force, plan):
    record = plan["source_recovery"]
    if record["submission"] is None:
        health = live_base.plan_entity_health(client, surface, force, plan)
        if _units(health) != record["units"]:
            raise SteelSeedRecoveryWait("steel seed submission identities changed")
        record["submission"] = _baseline(health, mined_seed_interfaces(plan))
        operation_facts.record("steel_seed_refeed_submission", observed=record["submission"],
                              plan_sha256=record["plan_sha256"])


def observe_seed_refeed(client, surface, force, plan):
    record = plan["source_recovery"]
    if record["submission"] is None:
        return
    status = live_base.plan_construction_status(client, surface, force, record["plan"])
    operation_facts.record("steel_seed_refeed_construction", status=status, plan_sha256=record["plan_sha256"])
    if not status["required"] or status["remaining"] or status["installed"] != status["required"]:
        return
    health = live_base.plan_entity_health(client, surface, force, plan)
    if _units(health) != record["units"]:
        raise SteelSeedRecoveryWait("steel seed construction identities changed")
    observed = _baseline(health, mined_seed_interfaces(plan))
    if (observed["tick"] < record["submission"]["tick"]
            or observed["crafts"] < record["submission"]["crafts"]):
        raise SteelSeedRecoveryWait("steel seed recovery clock or craft counter reset after submission")
    if record["built_baseline"] is None:
        record["built_baseline"] = observed
        operation_facts.record("steel_seed_refeed_built_baseline", observed=record["built_baseline"])
    update_seed_refeed(plan, health)


# Wave 7 ops_steel_seed_starvation_refeed. One furnace makes a steel plate every 8-16 s, so two
# observations this far apart with an unchanged craft counter and a starved furnace prove the
# seed's own source has stopped (live s206152/s99615: the 1-drill seed's iron furnace sat at 0
# ore; s206155: steel furnace at 4/5 iron for 500 s) while the network held 4,800 iron plates.
STARVATION_WINDOW_TICKS = 7200
_STARVED_STATUSES = frozenset({"no_ingredients", "item_ingredient_shortage"})
_STEEL_IRON_PER_CRAFT = 5  # steel-plate: 5 iron-plate -> 1 steel-plate


def _logistic_networks(client, surface, force, positions):
    try:
        return live_base.logistic_networks_covering(client, surface, force, positions)
    except live_base.TelemetryError as error:
        raise SteelSeedRecoveryWait("steel seed feed logistic coverage is unreadable") from error


def plan_starved_seed_refeed(client, surface, force, plan, sidecar, *, require_coverage=False):
    """Return a stocked requester feed for a mined seed whose own source stopped, else None.

    Exhaustion (drill on an empty mining area) is proved by one observation; starvation by
    the steel furnace's counter standing still for ``STARVATION_WINDOW_TICKS`` while it waits
    for ingredients. The sample lives in ``sidecar`` so the seed plan's hash never changes.
    The feed is the same one-inserter, one-requester intake the exhausted-source recovery uses,
    but it needs no iron belt terminal: the iron comes from the logistic network.
    ``require_coverage`` (ops_steel_seed_refeed_logistic_coverage) only accepts an intake whose
    requester stands in a logistic network; with legal stocked intakes but none covered it raises
    ``SteelSeedRefeedCoverageWait`` instead of commissioning a feed no bot can fill.
    """
    interfaces = mined_seed_interfaces(plan)
    if interfaces is None or "source_recovery" in plan:
        return None  # A belt-side seed or an existing source recovery owns this furnace.
    if plan.get("surface") != surface or plan.get("force") != force:
        raise SteelSeedRecoveryWait("steel seed plan scope is unknown")
    state = json.loads(sidecar.read_text()) if sidecar.exists() else {}
    if state.get("submitted"):
        return None
    health = live_base.plan_entity_health(client, surface, force, plan)
    if not all(row["found"] for row in health["entities"]):
        return None
    drill = _row(health, interfaces["drill"])
    furnace = _row(health, interfaces["furnace"])
    crafts = furnace.get("lifetime_crafts")
    if furnace["reads"].get("lifetime_crafts") != "value" or type(crafts) is not int or crafts < 0:
        raise SteelSeedRecoveryWait("steel seed craft counter is unknown")
    resources = drill.get("resources_in_mining_area")
    exhausted = (drill["status"] == "no_minable_resources" and resources in ([], {})
                 and drill["reads"].get("mining_target") == "absent")
    sample = state.get("sample")
    waiting = furnace["status"] in _STARVED_STATUSES
    starved = (waiting and isinstance(sample, dict) and sample.get("crafts") == crafts
               and type(sample.get("tick")) is int
               and health["tick"] - sample["tick"] >= STARVATION_WINDOW_TICKS)
    if not (exhausted or starved):
        if not (waiting and isinstance(sample, dict) and sample.get("crafts") == crafts):
            save_seed(sidecar, {**state, "sample": {"tick": health["tick"], "crafts": crafts}})
        return None
    centre = interfaces["furnace"]["position"]
    nearby = live_base.occupied_tiles(client, surface, (centre["x"] - 5, centre["y"] - 5),
                                      (centre["x"] + 5, centre["y"] + 5))
    intakes = [(endpoint, inserter) for endpoint, _, inserter in steel_seed_intakes(plan)]
    # One batched read; the requester stands on the intake endpoint (see _logistic_feed).
    networks = (_logistic_networks(client, surface, force, [endpoint for endpoint, _ in intakes])
                if require_coverage else (None,) * len(intakes))
    # Four crafts cover 32 seconds on an electric furnace. Persist the
    # quantity with the ghost so retries always configure the original bill.
    config = active_session_config()
    count = 4 * _STEEL_IRON_PER_CRAFT if getattr(config, "steel_refeed_buffer", False) else _LOGISTIC_REQUEST
    uncovered = []
    for (endpoint, inserter), network in zip(intakes, networks, strict=True):
        repair = _logistic_feed(surface, force, endpoint, inserter, count=count)
        tiles = {tile for action in repair["phases"][0]["actions"] for tile in entity_footprint_tiles(action)}
        if tiles & nearby:
            continue
        if require_coverage and network is None:
            uncovered.append((endpoint, repair))  # Legal, but no bot can fill it; never commission it.
            continue
        if not _stocked_requester(client, surface, force, repair):
            continue
        validate_build_plan(repair)
        validate_no_collisions([("seed", plan), ("refeed", repair)])
        record = {"version": 1, "evidence": "exhausted" if exhausted else "starved",
                  "plan": repair, "plan_sha256": _hash(repair),
                  "observed": {"tick": health["tick"], "crafts": crafts,
                               "drill_status": drill["status"], "furnace_status": furnace["status"]},
                  "sample": sample}
        if require_coverage:
            record["logistic_network"] = network
        operation_facts.record("steel_seed_starvation_refeed_plan", **record)
        return record
    if uncovered and _stocked_requester(client, surface, force, uncovered[0][1]):
        candidate = uncovered[0][1]
        validate_build_plan(candidate)
        validate_no_collisions([("seed", plan), ("refeed", candidate)])
        positions = [list(endpoint) for endpoint, _ in uncovered]
        operation_facts.record("steel_seed_starvation_refeed_coverage_wait", positions=positions, submitted=False)
        raise SteelSeedRefeedCoverageWait(
            f"starved steel seed's legal stocked furnace intakes {positions} stand outside every logistic network",
            positions=positions, candidate=candidate)
    raise SteelSeedRecoveryWait("starved steel seed has no free furnace intake with a stocked requester chest")


def starvation_refeed_commission(client, surface, force, plan, sidecar, *, require_coverage=False):
    """Next step for a submitted starvation feed, or None once its furnace crafted from it.

    A ghost's request never survives construction: the mod's ``on_robot_built_entity`` hook
    (``factorio_mod/control.lua`` -> ``trash_requesters.revive_with_trash``) recreates every
    bot-built player requester with only the trash flag. Live Wave 7 built five such feeds that
    requested nothing (+0/+18/+0/+14/+0 steel). The request is therefore written to the built
    chest with ``configure_entity`` and re-checked until the furnace's counter moves.

    ``require_coverage`` (ops_steel_seed_refeed_logistic_coverage): a built requester outside
    every logistic network is kept as paid hardware and reported as ``uncovered`` instead of
    being configured, and delivery needs iron observed in the feed plus more crafts than the
    furnace's own buffered iron and in-progress craft explain at configuration time.
    """
    state = json.loads(sidecar.read_text()) if sidecar.exists() else {}
    if not state.get("submitted") or state.get("delivery_observed"):
        return None
    repair = state.get("plan")
    if not isinstance(repair, dict) or state.get("plan_sha256") != _hash(repair):
        raise SteelSeedRecoveryWait("steel seed starvation feed ownership changed")
    placements = [a for phase in repair["phases"] for a in phase["actions"]]
    chest = next(a for a in placements if a["entity"] == "requester-chest")
    request = chest["logistic_request"]
    position = (chest["position"]["x"], chest["position"]["y"])

    def step(name, **facts):
        if state.get("commission") != name:
            save_seed(sidecar, {**state, "commission": name, **facts})
            operation_facts.record("steel_seed_starvation_refeed_commission", state=name, **facts)
        return {"state": name, "changed": state.get("commission") != name, **facts}

    targets = [(a["entity"], (a["position"]["x"], a["position"]["y"])) for a in placements]
    states = live_base.construction_entity_states(client, surface, force, targets)
    if "unplaced" in states.values():
        return {**step("unplaced"), "plan": repair}  # Resubmit the same owned ghosts.
    # An iron-filled chest cannot feed the furnace while the inserter is still a ghost.
    if states[("requester-chest", position)] != "installed" or (require_coverage and "pending" in states.values()):
        return step("constructing")
    if require_coverage:
        [network] = _logistic_networks(client, surface, force, [position])
        if network is None:
            return {**step("uncovered", uncovered=list(position)), "plan": repair}
    requested = live_base.requester_request_count(client, surface, force, position, request["name"])
    if requested is None:
        raise SteelSeedRecoveryWait("starvation feed requester request is unreadable")
    if requested < request["count"]:
        return {**step("configure"), "requested": requested, "plan": {
            "surface": surface, "force": force, "phases": [{"name": "steel_seed_starvation_refeed_configure",
                "actions": [{"action_type": "configure_entity", "entity": "requester-chest",
                             "position": dict(chest["position"]), "logistic_request": dict(request)}]}]}}
    if require_coverage:
        return _attributed_delivery(client, surface, force, plan, sidecar, repair, chest, state, step)
    health = live_base.plan_entity_health(client, surface, force, plan)
    furnace = _row(health, mined_seed_interfaces(plan)["furnace"])
    crafts = furnace.get("lifetime_crafts")
    if not furnace["found"] or furnace["reads"].get("lifetime_crafts") != "value" or type(crafts) is not int:
        raise SteelSeedRecoveryWait("steel seed craft counter is unknown")
    configured = state.get("configured")
    if not isinstance(configured, dict) or type(configured.get("crafts")) is not int:
        return step("configured", configured={"tick": health["tick"], "crafts": crafts})
    if crafts > configured["crafts"]:
        return step("delivered", delivery_observed=True,
                    delivered={"tick": health["tick"], "crafts": crafts, "baseline": configured["crafts"]})
    return step("configured")


def _attributed_delivery(client, surface, force, plan, sidecar, repair, chest, state, step):
    """Require feed iron and a subsequent craft beyond the furnace's initial buffer.

    A single survey covers the seed and feed. It cannot identify individual plates
    if the original drill also resumes, so this is evidence of service, not provenance.
    """
    health = live_base.plan_entity_health(client, surface, force,
                                          {"phases": [*plan["phases"], *repair["phases"]]})
    furnace = _row(health, mined_seed_interfaces(plan)["furnace"])
    crafts = furnace.get("lifetime_crafts")
    if not furnace["found"] or furnace["reads"].get("lifetime_crafts") != "value" or type(crafts) is not int:
        raise SteelSeedRecoveryWait("steel seed craft counter is unknown")
    configured = state.get("configured")
    if (state.get("commission") != "configured" or not isinstance(configured, dict)
            or type(configured.get("crafts")) is not int or type(configured.get("buffered_crafts")) is not int):
        state.pop("feed_iron", None)
        buffered = (_count(furnace, "input", "iron-plate") // _STEEL_IRON_PER_CRAFT
                    + int(furnace["status"] == "working"))
        state["configured"] = {"tick": health["tick"], "crafts": crafts, "buffered_crafts": buffered}
        save_seed(sidecar, state)  # step() saves only on a state change; a legacy baseline may already be "configured".
        return step("configured")
    feed_chest = _row(health, chest)
    inserter = next(a for phase in repair["phases"] for a in phase["actions"] if a["entity"] == "inserter")
    feed_inserter = _row(health, inserter)
    if not feed_chest["found"] or not feed_inserter["found"]:
        raise SteelSeedRecoveryWait("starvation feed requester or inserter is missing")
    hand = feed_inserter.get("hand") or {}
    feed_iron = _count(feed_chest, "contents", "iron-plate") + (
        hand.get("count", 0) if hand.get("name") == "iron-plate" else 0)
    seen = state.get("feed_iron")
    if seen is None and feed_iron > 0:
        seen = state["feed_iron"] = {"tick": health["tick"], "count": feed_iron, "crafts": crafts}
        save_seed(sidecar, state)
    threshold = max(configured["crafts"] + configured["buffered_crafts"], seen["crafts"] if seen else crafts)
    if seen is not None and crafts > threshold:
        return step("delivered", delivery_observed=True, delivered={
            "tick": health["tick"], "crafts": crafts, "baseline": configured["crafts"],
            "buffered_crafts": configured["buffered_crafts"], "feed_iron": seen})
    return {**step("configured"), "crafts": crafts, "threshold": threshold, "feed_iron": feed_iron}


def seed_outlet(plan):
    """The owned seed's single recorded passive-provider outlet action."""
    outlets = [a for phase in plan["phases"] for a in phase["actions"] if a.get("entity") == "passive-provider-chest"]
    if len(outlets) != 1 or outlets[0].get("action_type") != "place_ghost":
        raise SteelSeedRecoveryWait("steel seed outlet ownership is unknown")
    return outlets[0]


def missing_seed_outlet(client, surface, force, plan):
    """Reconcile a standing owned seed whose recorded outlet chest is gone; None while it is intact.

    Wave 2 C0-research-s206152 tick 681252: the seed's provider at its recorded position was gone,
    its steel furnace sat full_output with 100 plates and the output inserter held one with no drop
    target, while every steel request still returned that outlet as producing. Only that one chest
    is re-placed, as a ghost at its recorded position, and only while every other owned seed entity
    stands with a native identity and none is marked for deconstruction. An unfinished original
    build or an ordered teardown keeps its own lifecycle.
    """
    if plan.get("surface") != surface or plan.get("force") != force:
        raise SteelSeedRecoveryWait("steel seed plan scope is unknown")
    outlet = seed_outlet(plan)
    health = live_base.plan_entity_health(client, surface, force, plan)
    row = _row(health, outlet)
    if row["found"]:
        return None
    standing = [r for r in health["entities"] if r is not row]
    if not all(r["found"] and r.get("deconstructing") is not True for r in standing):
        return None
    units = [r.get("unit") for r in standing]
    if any(type(unit) is not int or unit <= 0 for unit in units) or len(set(units)) != len(units):
        raise SteelSeedRecoveryWait("steel seed identities are unknown")
    position = (outlet["position"]["x"], outlet["position"]["y"])
    target = (outlet["entity"], position)
    construction = live_base.construction_entity_states(client, surface, force, [target])[target]
    if construction == "installed":
        return None  # Rebuilt between the two reads.
    record = {"tick": health["tick"], "position": list(position), "construction": construction, "units": units,
              "statuses": [[r["expected"]["name"], r.get("status")] for r in standing], "plan": None}
    if construction == "unplaced":
        record["plan"] = {"surface": surface, "force": force, "phases": [
            {"name": "steel_seed_outlet_repair", "actions": [json.loads(json.dumps(outlet))]}]}
        validate_build_plan(record["plan"])
    operation_facts.record("steel_seed_outlet_missing", **record)
    return record


def starvation_refeed_retirement_actions(sidecar):
    """Remove the starvation feed with the seed it served."""
    if not sidecar.exists():
        return []
    record = json.loads(sidecar.read_text())
    if not record.get("submitted") or record.get("plan_sha256") != _hash(record.get("plan")):
        return []
    return [{"action_type": "remove_entity", "entity": a["entity"], "position": a["position"]}
            for phase in record["plan"]["phases"] for a in phase["actions"]]
