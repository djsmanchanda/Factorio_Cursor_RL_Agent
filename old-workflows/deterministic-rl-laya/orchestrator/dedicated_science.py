# Path: orchestrator/dedicated_science.py | Purpose: Build and verify permanent, physically fed Nauvis science rows.
"""One additive construction step per selection, with an episode-owned source graph."""

from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple

from orchestrator import live_base, science_overflow
from orchestrator.checkpoint_milestones import MINING_PRODUCTIVITY_PACKS
from orchestrator.construction_coverage import _owner_construction_stock, _submit, assert_affordable, extend_power
from orchestrator.foundation_capacity import BELT_RATES
from orchestrator.foundation_plate_trunks import outlet_route_source, reserved_branch_tiles
from orchestrator.game_bridge import load_json
from orchestrator.material_reservations import active_material_ledger
from orchestrator.operation_invocations import acknowledged_layout, plan_sha256
from orchestrator.packet_forecast import packet_forecast
from orchestrator.parts_mall import MaterialShortage
from orchestrator.roboport_placement import construction_site_cost
from orchestrator.recoverable_retirement import RecoverableRetirementPending, retire_entities_via_bots
from orchestrator.science_feedstocks import (
    _district_reserved_tiles,
    owned_feedstock_power_tiles,
    owned_outlet_apron_tiles,
    owned_unsubmitted_feedstock_source_tiles,
)
from orchestrator.session_config import active_session_config
from orchestrator.stage_chemical import _ensure_plan_construction_coverage
from orchestrator.stage_transport import _CARDINAL_DIRECTION, belt_discharges, plan_new_belt_link, terminal_provider_limit
from orchestrator.work_state import WorkStateSignal
from planners.assembler_tiers import BaseCapability, line_machine
from planners.belt_bridge import DIRECTION_VECTORS, UNDERGROUND_REACH, opposite
from planners.infrastructure import ROBOPORT_LOGISTIC_RADIUS
from planners.local_layout_planner import LocalLayoutPlanner
from planners.plan_validation import actions, entity_footprint_tiles, validate_build_plan
from planners.recipe_data import (
    CHAIN_NORTH_JUNCTION_COL,
    CHAIN_SOUTH_JUNCTION_COL,
    CHAINED_BELT_WEST,
    ITEM_STACK_SIZES,
    LINE_RECIPES,
    MACHINE_SPEEDS,
    MACHINE_WIDTH,
    feeder_rate,
    install_catalog_line_recipes,
    install_catalog_machines,
)

SURFACE, FORCE = "nauvis", "player"
DEDICATED_PACKET_MAX = 12
EXPANSION_APRON_SLICES = 4
MAX_OUTPUT_TAPS = 32
PACKS = (*MINING_PRODUCTIVITY_PACKS, "military-science-pack")
SHARED_INTERMEDIATES = frozenset({"electronic-circuit", "iron-gear-wheel", "copper-cable"})
PROVIDER_PRODUCTS = SHARED_INTERMEDIATES | {"advanced-circuit"}
LOGISTIC_CONSUMER = "logistic-provider"
ROW_BELT_CAPACITY = BELT_RATES["transport-belt"] / 2
ROW_ENTITIES = {
    "assembling-machine-1",
    "assembling-machine-2",
    "assembling-machine-3",
    "transport-belt",
    "underground-belt",
    "inserter",
    "fast-inserter",
    "long-handed-inserter",
    "medium-electric-pole",
    "splitter",
}


def _wait(code, item, state, **details):
    raise WorkStateSignal(
        f"{item}: {code}",
        code=code,
        state=state,
        classification="intended_difficulty",
        details={"item": item, **details},
    )


def _point(value):
    return (
        isinstance(value, list) and len(value) == 2 and all(type(n) in (int, float) and math.isfinite(n) for n in value)
    )


def _outlet(value):
    return (
        isinstance(value, list)
        and len(value) == 3
        and _point(value[:2])
        and all(v % 1 == 0.5 for v in value[:2])
        and isinstance(value[2], str) and value[2] in DIRECTION_VECTORS
    )


def _after(outlet, distance=1):
    x, y, heading = outlet
    dx, dy = DIRECTION_VECTORS[heading]
    return x + dx * distance, y + dy * distance


def _position(a):
    return (a["position"]["x"], a["position"]["y"])


def _plan(phases):
    return {"surface": SURFACE, "force": FORCE, "phases": phases}


def _path(session):
    from orchestrator.checkpoint_restart_state import validate_episode_id

    return (
        Path(session.script_output)
        / "dedicated-science"
        / validate_episode_id(session.episode_id)
        / "nauvis-player.json"
    )


def _save(session, record):
    path = _path(session)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(record, allow_nan=False, separators=(",", ":")))
    temp.replace(path)


def _load(session):
    path = _path(session)
    if path.exists():
        return decode_science_record(path.read_bytes(), session.episode_id)
    return {"version": 2, "episode_id": session.episode_id, "rows": {}}


class _RowSummary(NamedTuple):
    planned: int
    acknowledged: tuple[tuple[str, tuple[float, float]], ...]
    belt_only: bool


def _summarize_row(item, row):
    return _RowSummary(
        sum(p["count"] for p in row["packets"]),
        tuple((a["entity"], _position(a)) for p in row["packets"] if p["ack"]
              for a in actions(p["plan"]) if a.get("recipe") == item),
        not any(k.startswith("logistic_") for k in row)
        and LOGISTIC_CONSUMER not in row["ports"] and LOGISTIC_CONSUMER not in row.get("branches", {}),
    )


@lru_cache(maxsize=1)
def _row_index(raw: bytes, episode_id: str):
    """Keep one immutable ownership index. Mutable dispatch records still use _load."""
    rows = decode_science_record(raw, episode_id)["rows"]
    return MappingProxyType({item: _summarize_row(item, row) for item, row in rows.items()})


def _ownership(session):
    path = _path(session)
    return _row_index(path.read_bytes(), session.episode_id) if path.exists() else {}


def science_row_census(session):
    """Include drafts so a missing ACK never looks like a free site for expansion."""
    try:
        rows = _ownership(session)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return {item: {"planned": row.planned, "acknowledged": row.acknowledged} for item, row in rows.items()}


def acknowledged_science_machines(session):
    """Read exact assembler identities authorized by the episode's acknowledged packets."""
    return frozenset((item, name, pos) for item, row in (science_row_census(session) or {}).items()
                     for name, pos in row["acknowledged"])


def _name(value):
    return isinstance(value, str) and re.fullmatch("[a-z0-9][a-z0-9-]{0,99}", value) is not None


def decode_science_record(raw: bytes, episode_id: str) -> dict:
    """Reject foreign scope, unbound ports, mutable settings and non-construction actions."""
    record = json.loads(raw)
    if (
        not isinstance(record, dict)
        or set(record) != {"version", "episode_id", "rows"}
        or type(record["version"]) is not int
        or record["version"] != 2
        or record["episode_id"] != episode_id
        or not isinstance(record["rows"], dict)
    ):
        raise ValueError("Invalid dedicated science scope")
    for item, row in record["rows"].items():
        if (
            not _name(item)
            or not isinstance(row, dict)
            or not {"origin", "sources", "ports", "packets"} <= set(row)
            or set(row) - {"origin", "sources", "ports", "packets", "supplemental_input", "tap_count", "branches",
                           "logistic_slot", "logistic_target", "logistic_side", "logistic_port",
                           "logistic_delivery_unit", "science_rates", "growth_slots"}
            or ("growth_slots" in row and (type(row["growth_slots"]) is not int
                                           or not 1 <= row["growth_slots"] <= 256))
            or not _point(row["origin"])
            or not all(type(n) is int for n in row["origin"])
            or not isinstance(row["sources"], dict)
            or not 1 <= len(row["sources"]) <= 3
            or not isinstance(row["ports"], dict)
            or not row["ports"]
            or any(
                not _name(k) or not _outlet(v) for mapping in (row["sources"], row["ports"]) for k, v in mapping.items()
            )
            or len({tuple(v[:2]) for v in row["ports"].values()}) != len(row["ports"])
            or len({tuple(v[:2]) for v in row["sources"].values()}) != len(row["sources"])
            or not isinstance(row["packets"], list)
            or not row["packets"]
        ):
            raise ValueError("Invalid dedicated science row")
        count = 0
        seg_origin = tuple(row["origin"])
        seg_count = 0
        seen_origins = {seg_origin}
        for index, packet in enumerate(row["packets"]):
            allowed_keys = {"plan", "count", "ack"} | ({"origin"} if index > 0 else set())
            if (
                not isinstance(packet, dict)
                or not {"plan", "count", "ack"} <= set(packet) <= allowed_keys
                or type(packet["count"]) is not int
                or not 1 <= packet["count"] <= DEDICATED_PACKET_MAX
            ):
                raise ValueError("Invalid dedicated science packet")
            if "origin" in packet:
                if (
                    not _point(packet["origin"])
                    or not all(type(n) is int for n in packet["origin"])
                    or tuple(packet["origin"]) in seen_origins
                ):
                    raise ValueError("Invalid dedicated science continuation origin")
                seg_origin = tuple(packet["origin"])
                seg_count = 0
                seen_origins.add(seg_origin)
            plan = packet["plan"]
            if (
                not isinstance(plan, dict)
                or set(plan) != {"surface", "force", "phases"}
                or plan["surface"] != SURFACE
                or plan["force"] != FORCE
                or not isinstance(plan["phases"], list)
                or not all(
                    isinstance(p, dict)
                    and set(p) == {"name", "actions"}
                    and isinstance(p["actions"], list)
                    and isinstance(p["name"], str)
                    for p in plan["phases"]
                )
                or packet["ack"] not in (None, plan_sha256(plan))
                or (index + 1 < len(row["packets"]) and not packet["ack"])
            ):
                raise ValueError("Invalid dedicated science packet identity")
            machines = []
            for phase in plan["phases"]:
                if any(isinstance(a, dict) and "output_priority" in a for a in phase["actions"]):
                    if index or item != "advanced-circuit" or phase["name"] != "feed_plastic-bar":
                        raise ValueError("Unexpected dedicated feed priority")
                    try:
                        science_overflow.decode(phase["actions"])
                    except (KeyError, TypeError, AttributeError) as error:
                        raise ValueError("Malformed ingredient overflow") from error
            for a in actions(plan):
                if (
                    not isinstance(a, dict)
                    or set(a) - {"action_type", "entity", "position", "recipe", "direction", "underground_type", "output_priority"}
                    or a.get("action_type") != "place_ghost"
                    or a.get("entity") not in ROW_ENTITIES
                    or not isinstance(a.get("position"), dict)
                    or set(a["position"]) != {"x", "y"}
                    or not _point(list(_position(a)))
                    or ("direction" in a and a["direction"] not in {"north", "south", "east", "west"})
                    or ("underground_type" in a and a["underground_type"] not in {"input", "output"})
                ):
                    raise ValueError("Invalid dedicated science placement")
                if a["entity"].startswith("assembling-machine"):
                    if a.get("recipe") != item:
                        raise ValueError("Dedicated science recipe mismatch")
                    machines.append(_position(a))
                elif "recipe" in a:
                    raise ValueError("Unexpected dedicated science recipe")
                if (a["entity"] == "underground-belt") != ("underground_type" in a):
                    raise ValueError("Invalid underground endpoint role")
                if a["entity"].endswith(("inserter", "belt", "splitter")) and "direction" not in a:
                    raise ValueError("Physical transport needs a heading")
            sx, sy = seg_origin
            expected = [(sx + MACHINE_WIDTH * i + 1.5, sy + 3.5) for i in range(seg_count, seg_count + packet["count"])]
            if machines != expected:
                raise ValueError("Dedicated science geometry does not own its machines")
            phase_names = [p["name"] for p in plan["phases"]]
            if "origin" in packet:
                expected_bridges = {"bridge_main", "bridge_output"} | (
                    {"bridge_aux"} if len(row["sources"]) == 3 else set()
                )
                if (
                    phase_names[:1] != ["row"]
                    or len(phase_names[1:]) != len(expected_bridges)
                    or set(phase_names[1:]) != expected_bridges
                    or any(
                        a["entity"] not in {"transport-belt", "underground-belt"}
                        for phase in plan["phases"][1:]
                        for a in phase["actions"]
                    )
                ):
                    raise ValueError("Invalid dedicated science continuation links")
            elif index == 0 and (
                phase_names[:1] != ["row"] or sorted(phase_names[1:]) != sorted("feed_" + n for n in row["sources"])
            ):
                raise ValueError("Dedicated science ingredient links missing")
            elif index and phase_names != ["row"]:
                raise ValueError("Invalid dedicated science extension")
            seg_count += packet["count"]
            count += packet["count"]
        _validate_branches(row)
        rates = row.get("science_rates", {})
        if (not isinstance(rates, dict) or any(not _name(k) or k == LOGISTIC_CONSUMER
                or type(v) not in (int, float) or not math.isfinite(v) or v <= 0 for k, v in rates.items())):
            raise ValueError("Invalid dedicated science demand")
        if "logistic_target" in row and (item not in PROVIDER_PRODUCTS
                or type(row["logistic_target"]) is not int or row["logistic_target"] < 1):
            raise ValueError("Invalid dedicated logistic target")
        if "logistic_delivery_unit" in row and ("logistic_target" not in row
                or type(row["logistic_delivery_unit"]) is not int or row["logistic_delivery_unit"] <= 0):
            raise ValueError("Invalid dedicated logistic delivery identity")
        if "logistic_slot" in row and (item not in PROVIDER_PRODUCTS or
                type(row["logistic_slot"]) is not int or not 0 <= row["logistic_slot"] < row.get("tap_count", 0)):
            raise ValueError("Invalid dedicated logistic tap slot")
        if item == "advanced-circuit" and "logistic_target" in row and "logistic_slot" not in row:
            raise ValueError("Circuit pickup requires a reserved tap")
        if "logistic_side" in row and (item not in SHARED_INTERMEDIATES or "logistic_slot" in row
                or row["logistic_side"] not in {"north", "south", "east", "west"}
                or "logistic_target" not in row):
            raise ValueError("Invalid dedicated logistic side tap")
        if "logistic_port" in row and ("logistic_side" not in row or row["logistic_port"] not in row["ports"].values()
                or not _perpendicular(row["logistic_port"][2], row["logistic_side"])):
            raise ValueError("Invalid dedicated logistic side tap outlet")
        _hardware(row, item)
        if count > 256:
            raise ValueError("Dedicated science machine limit exceeded")
    return record


def _graph(catalog, feedstocks):
    recipes = {r["name"]: r for r in catalog["recipes"]}
    inputs, consumers = {}, {}

    def visit(item, active):
        if item in active:
            raise ValueError(f"Cycle in dedicated science graph at {item}")
        if item in inputs or item in feedstocks:
            return
        recipe = recipes.get(item)
        if recipe is None:
            return
        parts = [p["name"] for p in recipe["ingredients"]]
        inputs[item] = parts
        for ingredient in parts:
            consumers.setdefault(ingredient, set()).add(item)
            visit(ingredient, active | {item})

    for pack in PACKS:
        visit(pack, set())
    return recipes, inputs, consumers


def _ghost(entity, pos, direction=None):
    result = {"action_type": "place_ghost", "entity": entity, "position": dict(zip(("x", "y"), pos))}
    if direction:
        result["direction"] = direction
    return result


def _row_segments(row):
    """Return ordered segment origins and machine counts for an existing row."""
    segments = [{"origin": tuple(row["origin"]), "count": 0}]
    for packet in row["packets"]:
        if "origin" in packet:
            segments.append({"origin": tuple(packet["origin"]), "count": packet["count"]})
        else:
            segments[-1]["count"] += packet["count"]
    return segments


def _row_layout(item, origin, offset, count, consumers, *, continuation=False, consumer=None):
    """Extend the vanilla three-lane chained row eastward, keeping its western output ports fixed."""
    x, y = origin
    spec = LINE_RECIPES[item]
    machine = line_machine(item, BaseCapability())
    # Reuse the planner's single machine slice. Capacity additions share the existing input
    # lanes and westbound collection belt, so a running lab never loses its pack endpoint.
    template = LocalLayoutPlanner().generate_line_layout(item, 1, feed_style="chained", terminal_collector=False)
    core = template["phases"][1]["actions"]
    ghosts = []
    for i in range(offset, offset + count):
        for a in core:
            cx, cy = _position(a)
            if cx < 0 and (i > 0 or continuation):
                continue
            pos = (x + i * MACHINE_WIDTH + cx, y + cy)
            placed = {**a, "position": {"x": pos[0], "y": pos[1]}}
            if "recipe" in a:
                placed["entity"] = machine
            if a["entity"] == "transport-belt" and cy == 6.5:
                placed["direction"] = "west"
            ghosts.append(placed)
    ports = {}
    if not offset and not continuation:
        # Leave straight trunk tiles for future splitter cutovers. The main outlet
        # remains at the same belt tile as consumers are added or machines grow.
        last = _trunk_end(consumers)
        for col in range(last, 0):
            ghosts.append(_ghost("transport-belt", (x + col + 0.5, y + 6.5), "west"))
        ports[consumer or item] = [x + last + 0.5, y + 6.5, "west"]
    feeds = {}
    if not continuation:
        ingredients = spec["ingredients"]
        feeds = {ingredients[0]: ((x + CHAIN_NORTH_JUNCTION_COL + 0.5, y - 0.5), "south")}
        if len(ingredients) >= 2:
            feeds[ingredients[-1]] = ((x + CHAIN_SOUTH_JUNCTION_COL + 0.5, y + 1.5), "north")
        if len(ingredients) == 3:
            feeds[ingredients[1]] = ((x + CHAINED_BELT_WEST - 0.5, y + 7.5), "east")
    return _plan([{"name": "row", "actions": ghosts}]), ports, feeds


def _footprint(plan):
    return {tile for a in actions(plan) for tile in entity_footprint_tiles(a)}


def _trunk_end(consumers):
    return -7 - 3 * (len(consumers) - 1) if len(consumers) > 1 else -1


def _branch_geometry(origin, slot, *, logistic=False):
    x, y = origin
    x -= 6.5 + 3 * slot
    belt = (x, y + 6.5)
    port = [x - 1, y + 7.5, "south"]
    plan = _plan([{"name": "science_output_branch", "actions": [
        {**_ghost("splitter", (x, y + 7), "west"), **({"output_priority": "right"} if logistic else {})},
        _ghost("transport-belt", port[:2], port[2]),
    ]}])
    reserve = (_footprint(plan) - {(math.floor(x), y + 6)}) | _exit_tiles({"branch": port})
    reserve.add((math.floor(x) + 1, y + 7))  # Keep the unused input of the splitter clear.
    return belt, port, plan, reserve


def _branch_apron_tiles(row):
    used = {branch["slot"] for name, branch in row.get("branches", {}).items() if name in row["ports"]}
    reserve = set()
    for slot in range(row.get("tap_count", 0)):
        belt, _, _, apron = _branch_geometry(row["origin"], slot)
        if slot in used:
            # The outlet is now routable. Its unused splitter inlet stays protected.
            reserve.add((math.floor(belt[0]) + 1, math.floor(belt[1]) + 1))
        else:
            reserve.update(apron)
    return reserve


def _validate_branches(row):
    if "tap_count" not in row and "branches" not in row:
        return  # Existing version-2 rows keep their original splitter ports.
    count, branches = row.get("tap_count"), row.get("branches")
    if (type(count) is not int or not 0 <= count <= MAX_OUTPUT_TAPS or not isinstance(branches, dict)
            or len(set(row["ports"]) - branches.keys()) != 1):
        raise ValueError("Invalid dedicated science branch ledger")
    trunk = {_position(a): a for a in actions(row["packets"][0]["plan"])}
    footprint = _footprint(row["packets"][0]["plan"])
    for slot in range(count):
        belt, _, _, reserve = _branch_geometry(row["origin"], slot)
        if (trunk.get(belt) != _ghost("transport-belt", belt, "west")
                or reserve & footprint):
            raise ValueError("Missing reserved dedicated science tap")
    used = set()
    for consumer, branch in branches.items():
        if (not _name(consumer) or not isinstance(branch, dict) or set(branch) != {"slot", "unit", "ack"}
                or type(branch["slot"]) is not int or not 0 <= branch["slot"] < count
                or branch["slot"] in used or type(branch["unit"]) is not int or branch["unit"] <= 0):
            raise ValueError("Invalid dedicated science branch identity")
        used.add(branch["slot"])
        logistic = consumer == LOGISTIC_CONSUMER
        if logistic != (branch["slot"] == row.get("logistic_slot")):
            raise ValueError("Incorrect dedicated logistic tap assignment")
        _, port, plan, _ = _branch_geometry(row["origin"], branch["slot"], logistic=logistic)
        if (branch["ack"] not in (None, plan_sha256(plan))
                or (consumer in row["ports"] and (row["ports"][consumer] != port or branch["ack"] is None))):
            raise ValueError("Invalid dedicated science branch port")


def _row_hardware_actions(row):
    readback = row.get("_installed_branch_actions", {})
    branches = []
    for consumer, branch in row.get("branches", {}).items():
        if consumer in readback or consumer in row["ports"]:
            belt, _, plan, _ = _branch_geometry(row["origin"], branch["slot"], logistic=consumer == LOGISTIC_CONSUMER)
            branches.append((belt, readback[consumer] if consumer in readback else list(actions(plan))))
    replaced = {belt for belt, _ in branches}
    for packet in row["packets"]:
        yield from (a for a in actions(packet["plan"]) if _position(a) not in replaced)
    for _, branch_actions in branches:
        yield from branch_actions


def _plastic_port(row):
    phases = row["packets"][0]["plan"]["phases"]
    return next((science_overflow.decode(p["actions"]) for p in phases if p["name"] == "feed_plastic-bar"), None)


def _claimed_actions(record, *, skip_input=None):
    for item, row in record["rows"].items():
        yield from _row_hardware_actions(row)
        if item == "advanced-circuit" and (port := _plastic_port(row)):
            yield from science_overflow.hardware(port)
            split = next(a for a in actions(row["packets"][0]["plan"]) if "output_priority" in a)
            yield science_overflow.guard(port, split["direction"])
        for x, y in _branch_apron_tiles(row):
            yield _ghost("transport-belt", (x + 0.5, y + 0.5))
        if "logistic_side" in row or LOGISTIC_CONSUMER in row["ports"]:
            _, arm, chest, direction = _logistic_geometry(row, row.get("logistic_side"))
            yield _ghost("inserter", arm, direction)
            yield _ghost("passive-provider-chest", chest)
        if item != skip_input and "supplemental_input" in row:
            yield from actions(row["supplemental_input"]["plan"])


@lru_cache(maxsize=1)
def _growth_tiles(raw, episode_id):
    # Immutable, scoped to the current ledger contents. Discarded drafts
    # must release land instead of leaving permanent construction claims.
    record = decode_science_record(raw, episode_id)
    return frozenset(tile for a in _expansion_apron_actions(record) for tile in entity_footprint_tiles(a))


def reserved_science_growth(bridge, surface, force):
    """Future machine slices only. Labs must still be able to leave each outlet."""
    if ((surface, force) != (SURFACE, FORCE)
            or not getattr(active_session_config(), "compact_science_rows", False)
            or not getattr(bridge, "episode_id", None) or not getattr(bridge, "script_output", None)):
        return frozenset()
    path = _path(bridge)
    return _growth_tiles(path.read_bytes(), bridge.episode_id) if path.exists() else frozenset()


def owned_science_layout_tiles(session):
    """Owned rows and their open consumer exits, including unfunded intentions."""
    rows = _load(session)["rows"]
    config = active_session_config()
    space = _expansion_apron_actions({"rows": rows}) if config and getattr(config, "compact_science_rows", False) else []
    return ({tile for a in _claimed_actions({"rows": rows}) for tile in entity_footprint_tiles(a)}
            | {tile for a in space for tile in entity_footprint_tiles(a)}
            | {tile for row in rows.values() for tile in _exit_tiles(row["ports"])})


def _exit_tiles(ports, distances=(1, 2)):
    return {tuple(map(math.floor, _after(port, d))) for port in ports.values() for d in distances}


def _exit_conflict(client, ports):
    return _transport_conflict(client, _exit_tiles(ports, (0, 1, 2)))


def _transport_conflict(client, apron):
    if not apron:
        return False
    low = (min(x for x, y in apron) - 2, min(y for x, y in apron) - 2)
    high = (max(x for x, y in apron) + 3, max(y for x, y in apron) + 3)
    occupants = live_base.transport_occupancy_snapshot(client, SURFACE, low, high).occupancy.occupants
    return any(apron & o.tiles for o in occupants) or any(p in apron for p, _ in belt_discharges(occupants))


_INCOMING_SURVEY_MAX_AREA = 512


def _accepts_incoming_flow(entity, direction, underground_type, incoming_direction):
    """Whether a planned belt-network entity accepts surface flow from incoming_direction."""
    if direction not in DIRECTION_VECTORS or incoming_direction not in DIRECTION_VECTORS:
        return False
    if entity.endswith("splitter"):
        return incoming_direction == direction
    if entity.endswith("underground-belt") and underground_type == "output":
        return _perpendicular(direction, incoming_direction)
    if entity.endswith(("transport-belt", "underground-belt")):
        return incoming_direction != opposite(direction)
    return False


def _surface_discharges(planned):
    """(tile, heading) pairs where planned belts, splitters or underground exits push surface items."""
    for action in planned:
        entity, direction = action["entity"], action.get("direction")
        if direction not in DIRECTION_VECTORS or not (
            entity.endswith(("transport-belt", "splitter"))
            or entity.endswith("underground-belt") and action.get("underground_type") != "input"
        ):
            continue
        dx, dy = DIRECTION_VECTORS[direction]
        for x, y in entity_footprint_tiles(action):
            yield (x + dx, y + dy), direction


def _legal_incoming_discharges(row, index):
    """Declared upstream sources and earlier owned row hardware that may feed packet index."""
    legal = set()
    for outlet in row.get("sources", {}).values():
        dx, dy = DIRECTION_VECTORS[outlet[2]]
        legal.add(((math.floor(outlet[0]) + dx, math.floor(outlet[1]) + dy), outlet[2]))
    for earlier in row["packets"][:index]:
        legal.update(_surface_discharges(actions(earlier["plan"])))
    return legal


def _receiver_chunks(plan, replaced):
    """Group drafted belt-network tiles into bounded survey boxes per phase."""
    chunks = []
    for phase in plan["phases"]:
        chunk = {}
        min_x = min_y = max_x = max_y = None
        for action in phase["actions"]:
            entity = action["entity"]
            if (
                _position(action) in replaced
                or not entity.endswith(("transport-belt", "underground-belt", "splitter"))
                or action.get("direction") not in DIRECTION_VECTORS
            ):
                continue
            spec = (entity, action["direction"], action.get("underground_type"))
            tiles = entity_footprint_tiles(action)
            tx0 = min(x for x, _ in tiles)
            ty0 = min(y for _, y in tiles)
            tx1 = max(x for x, _ in tiles)
            ty1 = max(y for _, y in tiles)
            if chunk:
                nx0, ny0 = min(min_x, tx0), min(min_y, ty0)
                nx1, ny1 = max(max_x, tx1), max(max_y, ty1)
                if (nx1 - nx0 + 5) * (ny1 - ny0 + 5) > _INCOMING_SURVEY_MAX_AREA:
                    chunks.append(((min_x - 2, min_y - 2), (max_x + 3, max_y + 3), chunk))
                    chunk = {}
                    min_x = min_y = max_x = max_y = None
            if not chunk:
                min_x, min_y, max_x, max_y = tx0, ty0, tx1, ty1
            else:
                min_x, min_y = min(min_x, tx0), min(min_y, ty0)
                max_x, max_y = max(max_x, tx1), max(max_y, ty1)
            for tile in tiles:
                chunk[tile] = spec
        if chunk:
            chunks.append(((min_x - 2, min_y - 2), (max_x + 3, max_y + 3), chunk))
    return chunks


def _unexpected_incoming_flow(client, row, index, plan, replaced):
    """Detect live or ghost transport discharging unexpectedly into an unbuilt draft."""
    chunks = _receiver_chunks(plan, replaced)
    if not chunks:
        return False
    legal = _legal_incoming_discharges(row, index)
    for low, high, receivers in chunks:
        occupants = live_base.transport_occupancy_snapshot(client, SURFACE, low, high).occupancy.occupants
        for tile, incoming in belt_discharges(occupants):
            spec = receivers.get(tile)
            if spec is None or (tile, incoming) in legal:
                continue
            if _accepts_incoming_flow(*spec, incoming):
                return True
    return False


def _foreign_row_discharge(plan, record, item):
    """First planned discharge into a different saved row's belt that the row did not declare as a feed."""
    incoming = {}
    for tile, heading in _surface_discharges(actions(plan)):
        incoming.setdefault(tile, []).append(heading)
    for other_item, other_row in record["rows"].items():
        if other_item == item or not other_row.get("packets"):
            continue
        legal = _legal_incoming_discharges(other_row, 0)
        for action in _row_hardware_actions(other_row):
            entity = action["entity"]
            if not entity.endswith(("transport-belt", "underground-belt", "splitter")):
                continue
            for tile in entity_footprint_tiles(action):
                for heading in incoming.get(tile, ()):
                    if (tile, heading) not in legal and _accepts_incoming_flow(
                        entity, action.get("direction"), action.get("underground_type"), heading
                    ):
                        return other_item, tile
    return None


def _expansion_apron_actions(record, *, exclude_item=None, slices=EXPANSION_APRON_SLICES, keep_open=frozenset()):
    """Reserve eastward growth slices for active dedicated rows so later routes avoid boxing them in.

    ``keep_open`` holds the exit tiles of feeds that are already installed. A row gives up the
    unbuilt slices from the first one covering such a tile. It can still grow in a parallel segment.
    """
    reserved = []
    for other_item, other_row in record["rows"].items():
        if (
            other_item == exclude_item
            or other_item not in LINE_RECIPES
            or "origin" not in other_row
            or not other_row.get("packets")
        ):
            continue
        segments = _row_segments(other_row)
        last_seg = segments[-1]
        remaining = other_row.get("growth_slots", 0) - sum(seg["count"] for seg in segments)
        for width in range(max(slices, remaining), 0, -1):
            apron, _, _ = _row_layout(
                other_item, last_seg["origin"], last_seg["count"], width, set(), continuation=True
            )
            claim = apron["phases"][0]["actions"]
            if not keep_open or keep_open.isdisjoint(t for a in claim for t in entity_footprint_tiles(a)):
                reserved.extend(claim)
                break
    return reserved


def _bridge_specs(item, last_seg, new_origin):
    """Return (phase_name, source, source_heading, destination, heading) specs bridging segments."""
    lx, ly = last_seg["origin"]
    end_x = lx + last_seg["count"] * MACHINE_WIDTH
    nx, ny = new_origin
    specs = [
        ("bridge_main", (end_x + 0.5, ly + 0.5), "east", (nx - 0.5, ny + 0.5), "east"),
        ("bridge_output", (nx - 0.5, ny + 6.5), "west", (end_x + 0.5, ly + 6.5), "west"),
    ]
    if len(LINE_RECIPES[item]["ingredients"]) == 3:
        specs.append(("bridge_aux", (end_x + 0.5, ly + 7.5), "east", (nx - 0.5, ny + 7.5), "east"))
    return specs


def _row_power_link(client, plan, blocked):
    """Include the wire route to the generating grid in the initial funded row."""
    from orchestrator.construction_coverage import _power_bridge_hops
    from orchestrator.science_feedstocks import _placeable
    from planners.infrastructure import POLE_SPECS

    pole = "medium-electric-pole"
    poles = [_position(a) for a in actions(plan) if a["entity"] == pole]
    anchor = live_base.nearest_powered_pole(client, SURFACE, FORCE, poles[0])
    if not anchor or anchor[1] not in POLE_SPECS:
        raise ValueError("No generating grid available for row")
    start, name = anchor
    end = min(poles, key=lambda p: math.dist(start, p))
    reach = min(POLE_SPECS[name]["wire"], POLE_SPECS[pole]["wire"])
    if math.dist(start, end) <= reach:
        return []
    low = tuple(min(a, b) - 17 for a, b in zip(start, end))
    high = tuple(max(a, b) + 17 for a, b in zip(start, end))
    obstacles = live_base.occupied_tiles(client, SURFACE, low, high, include_resources=True)
    hops = _power_bridge_hops(start, end, reach, blocked | obstacles, orthogonal=True)
    relays = [_ghost(pole, point) for point in hops]
    if (any(not (low[0] <= x < high[0] and low[1] <= y < high[1]) for x, y in hops)
            or not _placeable(client, relays)):
        raise ValueError("No surveyed power corridor to row")
    return relays


def _build_packet(session, item, row, sources, consumers, needed, record, *, consumer=None, initial_rate=None):
    config = active_session_config()
    overflow = bool(item == "advanced-circuit" and config and getattr(config, "science_mall_overflow", False))
    reserve_logistic = overflow or (item in SHARED_INTERMEDIATES and getattr(session, "foundation_plate_trunks_enabled", False))
    if reserve_logistic:
        consumers = (consumers or {item}) | {LOGISTIC_CONSUMER}
    offset = sum(p["count"] for p in row["packets"]) if row else 0
    count = min(DEDICATED_PACKET_MAX, needed - offset)
    owner = f"dedicated_science_{item}_{offset}"
    bridge = getattr(session, "bridge", None)
    district_tiles = (
        _district_reserved_tiles(bridge)
        | owned_feedstock_power_tiles(bridge, SURFACE, FORCE)
        | owned_unsubmitted_feedstock_source_tiles(bridge, SURFACE, FORCE)
    )
    district_tiles.update(reserved_branch_tiles(bridge, SURFACE, FORCE))
    compact = bool(config and getattr(config, "compact_science_rows", False))
    preflight = compact or bool(config and config.roboport_area_planning and config.science_packet_forecast)
    growth_slices = EXPANSION_APRON_SLICES
    if compact and not row:
        # Protect the demand-sized row before the first feed is routed. Only
        # ghost the current funded packet. Another lane needs its own site.
        rate = getattr(session, "science_layout_demand", {}).get(item, 0)
        plan = getattr(session, "science_row_plans", {}).get(item)
        if plan:
            growth_slices = max(growth_slices, plan["row_machines"] - count)
        elif rate > 0:
            machines = math.ceil(min(rate, ROW_BELT_CAPACITY) / _recipe_rate(item, 1) - 1e-9)
            growth_slices = max(growth_slices, min(256, machines) - count)
    if preflight:
        # Other sources may be waiting on a future row. Only our own inlets
        # need to use their two-tile approach during the initial connection.
        open_exits = owned_outlet_apron_tiles(bridge, SURFACE, FORCE)
        district_tiles.update(open_exits - (_exit_tiles(sources) if not row else set()))
    if config and config.science_avoid_drill_drop_tiles and (sources or row):
        # ops_science_avoid_drill_drop_tiles: a protected row belt must never be a drill's or a
        # foreign inserter's drop tile (_OBSERVE refuses it as foreign_item_feed).
        anchors = [tuple(p[:2]) for p in sources.values()] + ([tuple(row["origin"])] if row else [])
        margin = 48
        district_tiles.update(live_base.item_drop_tiles(
            session.client, SURFACE,
            (min(x for x, _ in anchors) - margin, min(y for _, y in anchors) - margin),
            (max(x for x, _ in anchors) + margin, max(y for _, y in anchors) + margin)))
    owned = list(_claimed_actions(record))
    # An earlier row may have a future consumer. Its first two outlet tiles must stay
    # available even while no downstream ghosts occupy them.
    ports_in_use = set(map(tuple, sources.values()))
    for other in record["rows"].values():
        for port in other["ports"].values():
            if tuple(port) not in ports_in_use:
                owned.extend(_ghost("transport-belt", _after(port, d)) for d in (1, 2))
    # ops_pack_input_progress: an installed outlet outranks a neighbour's unused growth. In 206170 the
    # steel port opened onto land kept for four iron-stick machines, and engines never found a site.
    keep_open = _exit_tiles(sources) if config and getattr(config, "pack_input_progress", False) else frozenset()
    other_aprons = _expansion_apron_actions(record, exclude_item=item, keep_open=keep_open)
    other_apron_tiles = {tile for a in other_aprons for tile in entity_footprint_tiles(a)}
    if compact:
        from orchestrator.construction_coverage import _oil_reservation_tiles
        from orchestrator.foundation_plate_trunks import reserved_trunk_tiles

        if getattr(session, "reference_point", None) is not None:
            from orchestrator.mall_builder import mall_grid_reserved_tiles, shared_substation_sites
            from planners.infrastructure_geometry import footprint_tile_indices

            reference = tuple(session.reference_point)
            district_tiles.update(mall_grid_reserved_tiles(reference))
            for site, _ in shared_substation_sites(reference):
                district_tiles.update(footprint_tile_indices(site, 2))
        district_tiles.update(other_apron_tiles)
        district_tiles.update(_oil_reservation_tiles(bridge, SURFACE, FORCE))
        district_tiles.update(reserved_trunk_tiles(bridge, SURFACE, FORCE))
    site_bounds = None
    coverage_ports = None

    def site_rank(origin):
        nonlocal coverage_ports
        layout, _, feeds = _row_layout(item, origin, 0, count, consumers, continuation=bool(row))
        apron_conflict = bool(_footprint(layout) & other_apron_tiles)
        if not preflight and not (config and config.roboport_area_planning):
            return (apron_conflict,)
        # Survey once across all candidates. Belts are routed and checked independently.
        if coverage_ports is None:
            coverage_ports = live_base.roboport_positions(session.client, SURFACE, FORCE)
        cost = construction_site_cost((_position(a) for a in actions(layout)), coverage_ports)
        if compact and not row:
            distance = sum(abs(pos[0] - sources[part][0]) + abs(pos[1] - sources[part][1])
                           for part, (pos, _) in feeds.items())
            return apron_conflict, distance, cost
        return apron_conflict, cost

    def _space_clear(tiles):
        nonlocal site_bounds
        corners = (
            (min(x for x, y in tiles), min(y for x, y in tiles)),
            (max(x for x, y in tiles) + 1, max(y for x, y in tiles) + 1),
        )
        site_bounds = corners
        if tiles & district_tiles:
            return False
        return not (
            tiles & live_base.occupied_tiles(session.client, SURFACE, *corners)
            or any(tiles & entity_footprint_tiles(a) for a in owned)
        )

    def _candidate(plan, *, candidate_origin=None, candidate_ports=None, packet_origin=None):
        packet = {"count": count, "plan": plan, "ack": None}
        if packet_origin is not None:
            packet["origin"] = list(packet_origin)
        candidate = (
            dict(row)
            if row
            else {"origin": list(candidate_origin), "sources": sources, "ports": candidate_ports,
                  "tap_count": max(0, len(consumers) - 1), "branches": {}}
        )
        candidate["packets"] = [*(row["packets"] if row else []), packet]
        if compact and row is None:
            candidate["growth_slots"] = count + growth_slices
        if row is None and reserve_logistic and len(consumers) > 1:
            candidate["logistic_slot"] = len(consumers) - 2
        validate_build_plan(plan)
        if row is None or packet_origin is not None:
            # A fresh site must not push items into another row's protected belt (_OBSERVE
            # refuses that as foreign_belt); raising lets siting try another candidate.
            foreign = _foreign_row_discharge(plan, record, item)
            if foreign:
                raise ValueError(f"Planned belt discharges into dedicated {foreign[0]} row belt at {foreign[1]}")
        _hardware(candidate, item)
        return candidate

    def _commit(candidate):
        # A funding or construction wait can interrupt before the first observation.
        # Persist the named port and its known draw together so retry cannot infer a full machine.
        if initial_rate is not None:
            candidate["science_rates"] = {consumer: initial_rate}
        record["rows"][item] = candidate
        _save(session, record)
        if initial_rate is not None:
            session.emit(f"  SCIENCE DRAFT DEMAND: {item} -> {consumer} {initial_rate:.9g}/s")
        return candidate["packets"][-1]

    if row:
        segments = _row_segments(row)
        last_seg = segments[-1]
        seg_origin, seg_offset = last_seg["origin"], last_seg["count"]
        inline_plan, _, _ = _row_layout(
            item, seg_origin, seg_offset, count, consumers, continuation=len(segments) > 1
        )
        if _space_clear(_footprint(inline_plan)):
            return _commit(_candidate(inline_plan))
        # Inline eastward growth is blocked (e.g. an orthogonal cross-belt): open a
        # parallel/offset continuation segment bridged from the previous segment's east end.
        lx, ly = seg_origin
        end_x = lx + seg_count * MACHINE_WIDTH if (seg_count := last_seg["count"]) else lx
        anchors = [
            (lx - 2, ly - 12),
            (lx - 2, ly + 12),
            (end_x + 4, ly - 1),
            (end_x + 8, ly - 1),
            (lx - 2, ly - 24),
            (lx - 2, ly + 24),
        ]
        seen_origins = {s["origin"] for s in segments}
        trouble = "Owned expansion corridor is occupied"
        for east_apron in (EXPANSION_APRON_SLICES * MACHINE_WIDTH, 0):
            sites = live_base.find_clear_areas(
                session.client,
                SURFACE,
                anchors,
                count * MACHINE_WIDTH + 2 + east_apron,
                10,
                avoid_resources=True,
            )
            candidates = list(
                dict.fromkeys((round(site[0]) + 2, round(site[1]) + 1) for site in sites.values() if site)
            )
            ordered = sorted(candidates, key=site_rank)
            for origin in ordered:
                if origin in seen_origins:
                    continue
                seen_origins.add(origin)
                base_plan, _, _ = _row_layout(item, origin, 0, count, consumers, continuation=True)
                if not _space_clear(_footprint(base_plan)):
                    trouble = "Owned expansion corridor is occupied"
                    continue
                specs = _bridge_specs(item, last_seg, origin)
                for slices, extra_aprons in ((growth_slices, other_aprons), (1, [])):
                    plan = {"surface": base_plan["surface"], "force": base_plan["force"], "phases": [dict(base_plan["phases"][0])]}
                    future = _row_layout(item, origin, count, slices, consumers, continuation=True)[0]["phases"][0]["actions"]
                    try:
                        for phase_name, src, src_dir, dst, dst_dir in specs:
                            approaches = []
                            for other_name, o_src, o_src_dir, o_dst, o_dst_dir in specs:
                                if other_name == phase_name:
                                    continue
                                for d in (0, 1):
                                    approaches.append(_ghost("transport-belt", _after((*o_src, o_src_dir), d)))
                                    approaches.append(_ghost("transport-belt", _after((*o_dst, o_dst_dir), -d)))
                            reserve = {"name": "other_claims", "actions": [*owned, *extra_aprons, *future, *approaches]}
                            link = plan_new_belt_link(
                                session.client,
                                SURFACE,
                                source=src,
                                source_heading=src_dir,
                                destination=dst,
                                heading=dst_dir,
                                owner=owner,
                                reserved_plan=_plan([*plan["phases"], reserve]),
                                reserved_tiles=district_tiles,
                                max_search_nodes=48000,
                                allow_destination_turn=phase_name == "bridge_output",
                            )
                            plan["phases"].append({"name": phase_name, "actions": link})
                        return _commit(_candidate(plan, packet_origin=origin))
                    except (WorkStateSignal, ValueError) as exc:
                        if isinstance(exc, WorkStateSignal) and exc.code != "dedicated_belt_route_wait":
                            raise
                        trouble = str(exc)
                        continue
        _wait("dedicated_science_site_wait", item, "planned", reason=trouble, owner=owner, site_bounds=site_bounds)

    template, template_ports, template_feeds = _row_layout(item, (0, 0), 0, count, consumers)
    tiles = _footprint(template)
    left = min(x for x, _ in tiles) - 3
    base_width = max(x for x, _ in tiles) - left + 5
    near = (
        round(sum(p[0] for p in sources.values()) / len(sources)),
        round(sum(p[1] for p in sources.values()) / len(sources)),
    )
    anchors = [(near[0] + dx, near[1] + dy) for dx, dy in ((0, 0), (15, 0), (-15, 0), (0, 15), (0, -15))]
    # Terrain alone can repeatedly return the very same reserved site. Let the
    # batched survey search past unfunded claims before spending a routing attempt.
    avoid = {}
    if preflight:
        claims = {tile for action in owned for tile in entity_footprint_tiles(action)}
        avoid["reserved_tiles"] = district_tiles | claims | _exit_tiles(sources, (0, 1, 2))

    if compact:
        # Search by inlet, not the top-left corner of a large empty rectangle.
        # Leave open ground between parallel rows usable by other routes.
        growth = _row_layout(item, (0, 0), count, growth_slices, consumers, continuation=True)[0]
        shape = tiles | _footprint(growth) | _exit_tiles(template_ports) | _branch_apron_tiles(
            {"origin": (0, 0), "ports": template_ports, "tap_count": max(0, len(consumers) - 1)})
        avoid.update(footprint={(x - left, y + 3) for x, y in shape}, step=4)
        centres = [(source[0] - template_feeds[part][0][0], source[1] - template_feeds[part][0][1])
                   for part, source in sources.items()]
        cx, cy = (round(sum(axis) / len(axis)) for axis in zip(*centres))
        anchors = [(cx + left + dx, cy - 3 + dy) for dx, dy in
                   ((0, 4), (0, -10), (5, 0), (-5, 0), (0, 12), (12, 4), (-12, 4))]
        anchors.extend((near[0] + dx, near[1] + dy) for dx, dy in ((0, 0), (-15, 0), (0, -15)))

    def candidate_origins():
        seen = set()
        for apron_extra in ((growth_slices * MACHINE_WIDTH,) if compact
                            else (EXPANSION_APRON_SLICES * MACHINE_WIDTH, 0)):
            sites = live_base.find_clear_areas(
                session.client, SURFACE, anchors, base_width + apron_extra, 17, avoid_resources=True, **avoid
            )
            origins = list(dict.fromkeys(
                (round(site[0]) - left, round(site[1]) + 3) for site in sites.values() if site
            ))
            origins.sort(key=site_rank)
            for origin in origins:
                if origin not in seen:
                    seen.add(origin)
                    yield origin, bool(apron_extra)

    stock = None
    if preflight:
        stock = _owner_construction_stock(session.client, SURFACE, FORCE, (), owner)
    choices = []
    trouble = "No clear row site"
    last_attempt = None
    for attempt, (origin, wide_site) in enumerate(candidate_origins()):
        # Spend at most two more origin attempts after the first legal route.
        if last_attempt is not None and attempt > last_attempt:
            break
        base_plan, ports, feeds = _row_layout(item, origin, 0, count, consumers, consumer=consumer)
        branch_apron = _branch_apron_tiles(
            {"origin": origin, "ports": ports, "tap_count": max(0, len(consumers) - 1)},
        )
        tiles = _footprint(base_plan) | _exit_tiles(ports) | branch_apron
        if (_exit_conflict(session.client, ports) or _transport_conflict(session.client, branch_apron)
                or tiles & _exit_tiles(sources, (0, 1, 2))):
            trouble = "The output belt lacks a clear continuation or receives foreign items"
            continue
        if not _space_clear(tiles):
            trouble = "Owned expansion corridor is occupied"
            continue
        # Preserve the two-tile straight exit every future consumer will need at its source.
        outgoing = [_ghost("transport-belt", _after(port, d)) for port in ports.values() for d in (1, 2)]
        outgoing.extend(_ghost("transport-belt", (x + 0.5, y + 0.5)) for x, y in sorted(branch_apron))
        for slices, extra_aprons in ((growth_slices, other_aprons), (1, [])):
            if compact and slices == 1:
                break
            plan = {"surface": base_plan["surface"], "force": base_plan["force"], "phases": [dict(base_plan["phases"][0])]}
            future = _row_layout(item, origin, count, slices, consumers, continuation=True)[0]["phases"][0]["actions"]
            future_tiles = {t for a in future for t in entity_footprint_tiles(a)}
            if compact and not _space_clear(future_tiles):
                trouble = "Row has no clear inline expansion space"
                continue
            try:
                for ingredient, source in sources.items():
                    # Route ordering cannot consume another ingredient's inlet or source exit.
                    approaches = [
                        _ghost("transport-belt", _after((*pos, face), -d))
                        for part, (pos, face) in feeds.items()
                        if part != ingredient
                        for d in (0, 1)
                    ]
                    approaches.extend(
                        _ghost("transport-belt", _after(port, d))
                        for part, port in sources.items()
                        if part != ingredient
                        for d in (1, 2)
                    )
                    reserve = {"name": "other_claims", "actions": [*owned, *extra_aprons, *future, *outgoing, *approaches]}
                    destination, heading = feeds[ingredient]
                    link = plan_new_belt_link(
                        session.client,
                        SURFACE,
                        source=_after(source),
                        source_heading=source[2],
                        destination=destination,
                        heading=heading,
                        owner=owner,
                        reserved_plan=_plan([*plan["phases"], reserve]),
                        reserved_tiles=district_tiles,
                        allow_source_turn=True,
                        allow_destination_turn=True,
                    )
                    plan["phases"].append({"name": "feed_" + ingredient, "actions": link})
                if overflow:
                    plastic = next(p["actions"] for p in plan["phases"] if p["name"] == "feed_plastic-bar")
                    blocked = district_tiles | future_tiles | _footprint(plan) | tiles | _exit_tiles(sources, (0, 1, 2))
                    blocked.update(t for a in [*owned, *other_aprons] for t in entity_footprint_tiles(a))
                    port = science_overflow.draft(plastic, blocked, lambda land: (
                        _space_clear(land) and not _transport_conflict(session.client, land)))
                    if port:
                        tiles.update(_exit_tiles({"plastic": port}))
                        split = next(a for a in plastic if "output_priority" in a)
                        tiles.update(entity_footprint_tiles(science_overflow.guard(port, split["direction"])))
                if compact:
                    blocked = district_tiles | claims | future_tiles | _footprint(plan) | tiles | _exit_tiles(sources)
                    relays = _row_power_link(session.client, plan, blocked)
                    plan["phases"][0]["actions"] = [*plan["phases"][0]["actions"], *relays]
                candidate = _candidate(plan, candidate_origin=origin, candidate_ports=ports)
                if stock is None:
                    return _commit(candidate)
                protected = (wide_site and slices == growth_slices
                             and not ((_footprint(plan) | future_tiles) & other_apron_tiles)
                             and not (future_tiles & district_tiles)
                             and not any(future_tiles & entity_footprint_tiles(a) for a in owned))
                forecast = packet_forecast(plan, stock, coverage_ports, preserves_apron=protected)
                if compact:
                    feed_tiles = sum(len(phase["actions"]) for phase in plan["phases"][1:])
                    forecast.update(feed_tiles=feed_tiles, power_relays=len(relays))
                    # Include new ports as a cost, without letting one port
                    # outweigh an arbitrarily long detour.
                    rank = forecast["rank"]
                    forecast["rank"] = (rank[0], rank[2], feed_tiles + len(relays) + 2 * ROBOPORT_LOGISTIC_RADIUS * forecast["port_floor"],
                                        *rank[3:])
                if not choices:
                    last_attempt = attempt + 2
                choices.append((candidate, forecast))
                break
            except (WorkStateSignal, ValueError) as exc:
                trouble = str(exc)
                if isinstance(exc, WorkStateSignal):
                    if exc.code != "dedicated_belt_route_wait":
                        raise
                    trouble = f"{ingredient} feed at {origin}, {_after(source)} to {destination}: {exc}"
                continue
    if choices:
        best, forecast = min(choices, key=lambda pair: pair[1]["rank"])
        comparison = [(c["origin"], f["rank"]) for c, f in choices]
        session.emit(f"  SCIENCE FORECAST {item} " + json.dumps(
            dict(origin=best["origin"], compared=comparison, **forecast), sort_keys=True))
        return _commit(best)
    _wait("dedicated_science_site_wait", item, "planned", reason=trouble, owner=owner, site_bounds=site_bounds)


def _hardware(row, item):
    """Trace the planned belts, tunnels and inserter transfers for native readback."""

    def step(pos, direction, distance=1):
        dx, dy = DIRECTION_VECTORS[direction]
        return pos[0] + dx * distance, pos[1] + dy * distance

    def tile(pos):
        return math.floor(pos[0]), math.floor(pos[1])

    belt_types = {"transport-belt", "underground-belt", "splitter"}
    targets, by_tile, edges = {}, {}, {}
    sources = {tuple(v[:2]): v[2] for v in row["sources"].values()}
    machine_points = set()
    source_tiles = {tile(p) for p in sources}
    for a in _row_hardware_actions(row):
        pos, name = _position(a), a["entity"]
        targets[pos] = {"p": pos, "n": name}
        t = targets[pos]
        for field, key in (("direction", "d"), ("underground_type", "u"), ("recipe", "recipe"),
                           ("output_priority", "priority")):
            if field in a:
                t[key] = a[field]
        if name in belt_types:
            t["up"] = []
        if "recipe" in a:
            machine_points.add(pos)
        for cell in entity_footprint_tiles(a):
            if cell in by_tile or cell in source_tiles:
                raise ValueError("Overlapping dedicated science routes")
            by_tile[cell] = pos

    def edge(start, end):
        edges.setdefault(start, set()).add(end)

    # The producer owns the previous belt tile. This row's first new tile must receive
    # directly from that exact native belt, including after a checkpoint transfer.
    for pos, heading in sources.items():
        head = step(pos, heading)
        t = targets.get(head, {})
        surface_belt = t.get("n") == "transport-belt" and t.get("d") in DIRECTION_VECTORS
        if (not surface_belt or t["d"] == opposite(heading)) and not (
            t.get("u") == "input" and t.get("d") == heading
        ):
            raise ValueError("Disconnected dedicated source belt")
        t["up"].append(pos)
        edge(pos, head)
    output_points = set()
    for x, y, heading in row["ports"].values():
        p = (x, y)
        if targets.get(p, {}).get("n") != "transport-belt" or targets[p].get("d") != heading:
            raise ValueError("Missing dedicated output belt")
        output_points.add(p)
    for pos, t in targets.items():
        name = t["n"]
        if name.endswith("inserter"):
            reach = 2 if name == "long-handed-inserter" else 1
            pick = by_tile.get(tile(step(pos, t["d"], reach)))
            drop = by_tile.get(tile(step(pos, t["d"], -reach)))
            if pick is None or drop not in targets:
                raise ValueError("Disconnected dedicated science inserter")
            t["pick"], t["drop"] = pick, drop
            targets[drop].setdefault("feeders", []).append(pos)
            edge(pick, drop)
        if name not in belt_types:
            continue
        if t.get("u") == "input":
            for span in range(1, UNDERGROUND_REACH["transport-belt"] + 1):
                peer = step(pos, t["d"], span)
                other = targets.get(peer)
                if other and other.get("u") == "output" and other["d"] == t["d"]:
                    if "peer" in other:
                        raise ValueError("Ambiguous dedicated underground belt")
                    t["peer"], other["peer"] = peer, pos
                    edge(pos, peer)
                    break
            else:
                raise ValueError("Unpaired dedicated underground belt")
            continue
        for here in entity_footprint_tiles(
            {"entity": name, "position": dict(zip(("x", "y"), pos)), "direction": t["d"]}
        ):
            downstream = by_tile.get(tile(step((here[0] + 0.5, here[1] + 0.5), t["d"])))
            other = targets.get(downstream, {})
            if (
                other.get("n") in belt_types
                and other.get("u") != "output"
                and step((0, 0), t["d"]) != step((0, 0), other["d"], -1)
            ):
                if pos not in other["up"]:
                    other["up"].append(pos)
                edge(pos, downstream)
    if any(t.get("u") and "peer" not in t for t in targets.values()):
        raise ValueError("Unpaired dedicated underground exit")

    def reachable(start):
        seen, todo = {start}, [start]
        while todo:
            p = todo.pop()
            for dest in edges.get(p, ()):
                if dest not in seen:
                    seen.add(dest)
                    if dest not in machine_points:
                        todo.append(dest)
        return seen

    if (
        not machine_points
        or any(not machine_points <= reachable(p) for p in sources)
        or any(not output_points <= reachable(p) for p in machine_points)
    ):
        raise ValueError(f"Disconnected dedicated science graph for {item}")
    if item == "advanced-circuit" and (port := _plastic_port(row)):
        source = tuple(row["sources"]["plastic-bar"][:2])
        if (tuple(port[:2]) not in reachable(source)
                or _exit_tiles({"plastic": port}) & (by_tile.keys() | source_tiles)):
            raise ValueError("Disconnected or obstructed plastic overflow")
    if "supplemental_input" in row:
        feed = row["supplemental_input"]
        intake, route = _supplemental_hardware(feed, row, targets, by_tile, reachable)
        if feed["ack"] is not None:
            targets[intake]["unit"] = feed["intake"][3]
            targets[intake]["up"].append(route[-1]["p"])
            return [*targets.values(), *route]
    return list(targets.values())


def _belt_identity(value):
    return (
        isinstance(value, list) and len(value) == 4 and _outlet(value[:3])
        and type(value[3]) is int and value[3] > 0
    )


def _supplemental_hardware(feed, row, targets, by_tile, reachable):
    """Bind a linear, additive belt route to one already owned ingredient lane."""
    if (
        not isinstance(feed, dict) or set(feed) != {"ingredient", "source", "intake", "plan", "ack"}
        or not _name(feed["ingredient"]) or feed["ingredient"] not in row["sources"]
        or not all(_belt_identity(feed[key]) for key in ("source", "intake"))
    ):
        raise ValueError("Invalid dedicated science supplemental input")
    source, intake = feed["source"], feed["intake"]
    start, end = tuple(source[:2]), tuple(intake[:2])
    if (
        source[3] == intake[3] or start == end or tuple(map(math.floor, start)) in by_tile
        or any(start == tuple(port[:2]) for port in row["sources"].values())
        or targets.get(end, {}).get("n") != "transport-belt" or targets[end]["d"] != intake[2]
        or any(end == tuple(port[:2]) for port in row["ports"].values())
        or not any(packet["ack"] and any(_position(a) == end for a in actions(packet["plan"]))
                   for packet in row["packets"])
        or {part for part, port in row["sources"].items() if end in reachable(tuple(port[:2]))}
        != {feed["ingredient"]}
    ):
        raise ValueError("Supplemental input must join the named ingredient's owned belt")
    plan = feed["plan"]
    if (
        not isinstance(plan, dict) or set(plan) != {"surface", "force", "phases", "atomic"}
        or plan["surface"] != SURFACE or plan["force"] != FORCE or plan["atomic"] is not True
        or not isinstance(plan["phases"], list) or len(plan["phases"]) != 1
        or not isinstance(plan["phases"][0], dict) or set(plan["phases"][0]) != {"name", "actions"}
        or not isinstance(plan["phases"][0]["name"], str)
        or not isinstance(plan["phases"][0]["actions"], list) or not plan["phases"][0]["actions"]
    ):
        raise ValueError("Invalid supplemental belt plan")
    route = [{"p": start, "n": "transport-belt", "d": source[2], "unit": source[3], "external": True}]
    used = {start, *(tuple(p[:2]) for p in row["sources"].values())}
    for a in plan["phases"][0]["actions"]:
        if (
            not isinstance(a, dict) or not {"position", "direction"} <= set(a)
            or not isinstance(a["position"], dict) or set(a["position"]) != {"x", "y"}
            or not _outlet([*_position(a), a["direction"]])
            or a.get("entity") not in ("transport-belt", "underground-belt")
            or a != {**_ghost(a["entity"], _position(a), a["direction"]),
                     **({"underground_type": a.get("underground_type")} if a["entity"] == "underground-belt" else {})}
            or (a["entity"] == "underground-belt" and a["underground_type"] not in ("input", "output"))
        ):
            raise ValueError("Invalid supplemental belt placement")
        pos = _position(a)
        if pos in used or tuple(map(math.floor, pos)) in by_tile:
            raise ValueError("Supplemental belt overlaps owned hardware")
        used.add(pos)
        target = {"p": pos, "n": a["entity"], "d": a["direction"], "up": [route[-1]["p"]]}
        if "underground_type" in a:
            target["u"] = a["underground_type"]
        route.append(target)
    if feed["ack"] not in (None, plan_sha256(plan)):
        raise ValueError("Invalid supplemental belt acknowledgement")
    validate_build_plan(plan)
    for previous, current in zip(route, [*route[1:], targets[end]], strict=True):
        p, heading = previous["p"], previous["d"]
        previous["ingredient"] = feed["ingredient"]
        if previous.get("u") == "input":
            if (current.get("u") != "output" or current["d"] != heading
                    or current["p"] not in {_after((*p, heading), n)
                                            for n in range(1, UNDERGROUND_REACH["transport-belt"] + 1)}):
                raise ValueError("Invalid supplemental underground pair")
            previous["peer"], current["peer"] = current["p"], p
            # Factorio exposes this hop as underground_belt_neighbour, outside
            # the surface outputs in belt_neighbours.
            continue
        if (current.get("u") == "output" or current["p"] != _after((*p, heading))
                or _after((*current["p"], current["d"])) == p
                or (current.get("u") == "input" and current["d"] != heading)):
            raise ValueError("Disconnected supplemental belt")
        previous["next"] = current["p"]
    return end, route


_OBSERVE = """
local s=game.surfaces.nauvis
local function finish(reason,p) rcon.print(helpers.table_to_json({reason=reason,p=p})) end
local function same(e,p) return e and e.position.x==p[1] and e.position.y==p[2] end
local function arm_end(arm,side,p)
  local actual=arm[side..'_target']
  if same(actual,p) then return true end
  local pos=arm[side..'_position']
  local belt=s.find_entities_filtered{type={'transport-belt','underground-belt'},position=pos,force='player'}[1]
  return same(belt,p)
end
local protect={}
local crafts,working,crafted_machines=0,0,0
for _,a in ipairs(q) do
  local e=s.find_entities_filtered{position=a.p,radius=0.01,force='player',name=a.n}[1]
  if not same(e,a.p) or e.to_be_deconstructed() then return finish('hardware',a.p) end
  if a.unit and e.unit_number~=a.unit then return finish('belt_identity',a.p) end
  if not a.external then protect[e.unit_number]=a.feeders or {} end
  if a.d and e.direction~=defines.direction[a.d] then return finish('direction',a.p) end
  if a.priority and e.splitter_output_priority~=a.priority then return finish('splitter_priority',a.p) end
  if a.u and (e.belt_to_ground_type~=a.u or not same(e.underground_belt_neighbour,a.peer)) then
    return finish('tunnel',a.p)
  end
  if a.up and a.u~='output' then
    local found={}
    for _,other in pairs(e.belt_neighbours.inputs) do
      local expected=false
      for i,p in ipairs(a.up) do if same(other,p) then found[i]=true expected=true end end
      if not expected then return finish('foreign_belt',a.p) end
    end
    for i,_ in ipairs(a.up) do if not found[i] then return finish('disconnected_belt',a.p) end end
  end
  if a.next~=nil then
    local count=0
    for _,other in pairs(e.belt_neighbours.outputs) do
      if not a.next or not same(other,a.next) then return finish('foreign_belt_output',a.p) end
      count=count+1
    end
    if a.next and count~=1 then return finish('disconnected_belt',a.p) end
  end
  if a.ingredient then
    local stocked=false
    for lane=1,2 do
      for _,stack in pairs(e.get_transport_line(lane).get_contents()) do
        if stack.name~=a.ingredient then return finish('foreign_belt_item',a.p) end
        stocked=true
      end
    end
    if a.require_stock and not stocked then return finish('empty_belt',a.p) end
  end
  if a.pick and (not arm_end(e,'pickup',a.pick) or not arm_end(e,'drop',a.drop)) then
    return finish('inserter',a.p)
  end
  if a.pick or a.recipe then
    if e.status==defines.entity_status.no_power or e.status==defines.entity_status.not_connected_to_electric_network then
      return finish('power',a.p)
    end
  end
  if a.recipe then
    local r=e.get_recipe()
    if not r or r.name~=a.recipe then return finish('recipe',a.p) end
    local matched=0
    for _,part in pairs(r.ingredients) do
      if part.type~='item' or not inputs[part.name] then return finish('recipe_inputs',a.p) end
      matched=matched+1
    end
    for _ in pairs(inputs) do matched=matched-1 end
    if matched~=0 then return finish('recipe_inputs',a.p) end
    if e.products_finished>0 then crafted_machines=crafted_machines+1 end
    if e.status==defines.entity_status.working then working=working+1 end
    crafts=crafts+e.products_finished
  end
end
for _,e in pairs(s.find_entities_filtered{area=box,type={'inserter','mining-drill'}}) do
  local allowed=e.drop_target and protect[e.drop_target.unit_number]
  if not allowed and not e.drop_target and e.drop_position then
    local belt=s.find_entities_filtered{position=e.drop_position,type={'transport-belt','underground-belt','splitter'}}[1]
    allowed=belt and protect[belt.unit_number]
  end
  if allowed then
    local ours=false
    for _,p in ipairs(allowed) do if e.force==game.forces.player and same(e,p) then ours=true break end end
    if not ours then return finish('foreign_item_feed',{e.position.x,e.position.y}) end
  end
end
rcon.print(helpers.table_to_json({reason='verified',crafts=crafts,working=working,crafted_machines=crafted_machines}))
"""


_FLOW_ENTITIES = """
local s=game.surfaces.nauvis
local statuses={}
for name,id in pairs(defines.entity_status) do statuses[id]=name end
local function entity(p,kind)
  return s.find_entities_filtered{position=p,radius=0.01,force='player',type=kind}[1]
end
local function status(e)
  return e and (statuses[e.status] or 'unknown') or 'missing'
end
local function endpoint(p,item)
  local e=entity(p,{'transport-belt','underground-belt','splitter','container','logistic-container'})
  local result={position=p,status=status(e)}
  if not e then return result end
  if e.type=='container' or e.type=='logistic-container' then
    local inv=e.get_inventory(defines.inventory.chest)
    result.items=inv.get_item_count(item)
    result.insertable=inv.get_insertable_count(item)
  else
    result.items=0
    result.free_belt_entries=0
    for lane=1,e.get_max_transport_line_index() do
      local line=e.get_transport_line(lane)
      if line.can_insert_at_back() then result.free_belt_entries=result.free_belt_entries+1 end
      for _,stack in pairs(line.get_contents()) do
        if stack.name==item then result.items=result.items+stack.count end
      end
    end
  end
  return result
end
local function arm(p)
  local e=entity(p,'inserter')
  local result={position=p,status=status(e)}
  local h=e and e.held_stack
  if h and h.valid_for_read then result.held={item=h.name,count=h.count} end
  return result
end
"""

_FLOW_ROW = """local result={machines={},sources={},outlets={}}
for item,p in pairs(q.sources) do result.sources[item]=endpoint(p,item) end
for consumer,p in pairs(q.ports) do result.outlets[consumer]=endpoint(p,q.item) end
for _,m in ipairs(q.machines) do
  local e=entity(m.position,'assembling-machine')
  local out={position=m.position,status=status(e),inlets={},outputs={}}
  local r=e and e.get_recipe()
  if r and r.name==q.item then
    local input=e.get_inventory(defines.inventory.crafter_input or defines.inventory.assembling_machine_input)
    local output=e.get_output_inventory()
    out.crafts=e.products_finished
    out.crafting_progress=e.crafting_progress
    out.output_items=output.get_item_count(q.item)
    out.output_insertable=output.get_insertable_count(q.item)
    for _,part in pairs(r.ingredients) do
      local inlet=m.inlets[part.name]
      if inlet then
        local belt=endpoint(inlet.pick,part.name)
        local inserter=arm(inlet.p)
        local count=input.get_item_count(part.name)
        out.inlets[part.name]={belt=belt,inserter=inserter,input=count,required=part.amount,
                               missing=math.max(0,part.amount-count)}
      end
    end
    for _,a in ipairs(m.outputs) do
      table.insert(out.outputs,{inserter=arm(a.p),destination=endpoint(a.drop,q.item)})
    end
  end
  table.insert(result.machines,out)
end
"""

_FLOW_READBACK = _FLOW_ENTITIES + _FLOW_ROW + "rcon.print(helpers.table_to_json(result))\n"

# One tick for all traced producers, their competing outlets and both sides of
# the handoff. Empty samples describe stock at that tick, not a broken route.
_FLOW_TRACE = _FLOW_ENTITIES + """
local function trace(q)
""" + _FLOW_ROW + """
  for i,m in ipairs(result.machines) do
    local e=entity(m.position,'assembling-machine')
    if not e or e.name~=q.machines[i].name or e.to_be_deconstructed() or not m.crafts then
      return {state='unverified'}
    end
    m.unit=e.unit_number
  end
  local function sample(a)
    local e=entity(a.position,a.entity)
    if not e or e.name~=a.entity or e.to_be_deconstructed() or e.direction~=defines.direction[a.direction]
       or (a.underground_type and e.belt_to_ground_type~=a.underground_type) then
      return {index=a.index,position=a.position,status='unverified'}
    end
    a.unit=e.unit_number
    a.status=status(e)
    if e.type=='splitter' then a.priority=e.splitter_output_priority end
    a.items=0
    a.other_items=0
    for lane=1,e.get_max_transport_line_index() do
      for _,stack in pairs(e.get_transport_line(lane).get_contents()) do
        if stack.name==q.item then a.items=a.items+stack.count else a.other_items=a.other_items+stack.count end
      end
    end
    return a
  end
  for _,key in ipairs({'collection','delivery'}) do
    result[key]={}
    for i,a in ipairs(q[key]) do result[key][i]=sample(a) end
  end
  if q.provider then
    local p=q.provider
    local a=entity(p.arm,'inserter')
    local chest=entity(p.chest,'logistic-container')
    result.provider={pickup=p.pickup,target=p.target,recorded_unit=p.unit,
                     inserter={position=p.arm,status=a and 'unverified' or 'missing'},
                     chest={position=p.chest,status=chest and 'unverified' or 'missing'}}
    if a and a.name=='inserter' and not a.to_be_deconstructed() and a.direction==defines.direction[p.direction] then
      local hand=arm(p.arm)
      hand.unit=a.unit_number
      hand.pickup_position=a.pickup_position
      hand.drop_position=a.drop_position
      result.provider.inserter=hand
    end
    if chest and chest.name=='passive-provider-chest' and not chest.to_be_deconstructed()
       and (not p.unit or chest.unit_number==p.unit) then
      local inv=chest.get_inventory(defines.inventory.chest)
      local stock=endpoint(p.chest,q.item)
      stock.unit=chest.unit_number
      stock.inventory_slots=#inv
      if inv.supports_bar() then stock.inventory_bar=inv.get_bar() end
      result.provider.chest=stock
    end
  end
  result.tick=game.tick
  result.state='sampled'
  return result
end
local traces={}
for part,q in pairs(probes) do traces[part]=trace(q) end
rcon.print(helpers.table_to_json(traces))
"""


def _lua_payload(value):
    return "helpers.json_to_table(" + live_base.lua_string(json.dumps(value, separators=(",", ":"))) + ")"


def _flow_machines(row, item, targets, *, limit=None):
    machines = {t["p"]: {"position": t["p"], "inlets": {}, "outputs": []}
                for t in targets if t.get("recipe") == item}
    if limit is not None:
        points = list(machines)
        machines = {points[i]: machines[points[i]] for i in _sample_indices(len(points), limit)}
    # Walk each planned inlet backwards to its owned source. The graph already
    # disallows overlap and has verified all planned paths and inserter ends.
    upstream = {t["p"]: [tuple(p) for p in t.get("up", ())]
                + ([t["peer"]] if t.get("u") == "output" else []) for t in targets}
    origins = {tuple(p[:2]): ingredient for ingredient, p in row["sources"].items()}
    extra = row.get("supplemental_input")
    if extra and extra["ack"] is not None:
        origins[tuple(extra["source"][:2])] = extra["ingredient"]
    for t in targets:
        if "pick" not in t:
            continue
        if t["pick"] in machines:
            machines[t["pick"]]["outputs"].append(t)
        if t["drop"] not in machines:
            continue
        todo, seen, ingredients = [t["pick"]], set(), set()
        while todo:
            p = todo.pop()
            if p in seen:
                continue
            seen.add(p)
            if p in origins:
                ingredients.add(origins[p])
            todo.extend(upstream.get(p, ()))
        # A mixed belt can legitimately feed two ingredients through one arm.
        # The native readback still counts each ingredient independently.
        for ingredient in ingredients:
            machines[t["drop"]]["inlets"][ingredient] = t
    return list(machines.values())


def _observe_flow(session, row, item, targets):
    """Survey the actual delivery ends of the verified graph, in bounded batches."""
    result = {"machines": [], "sources": {}, "outlets": {}}
    rows = _flow_machines(row, item, targets)
    for offset in range(0, len(rows), 24):
        payload = {"item": item, "machines": rows[offset:offset + 24],
                   "sources": {k: p[:2] for k, p in row["sources"].items()},
                   "ports": {k: p[:2] for k, p in row["ports"].items()}}
        proof = json.loads(live_base.run_silent_command(
            session.client, "local q=" + _lua_payload(payload) + ";" + " ".join(_FLOW_READBACK.splitlines()),
        ))
        result["machines"].extend(proof["machines"])
        for key in ("sources", "outlets"):
            result[key].update(proof[key] or {})
    return result


def _sample_indices(size, limit):
    if size <= limit:
        return range(size)
    return [i * (size - 1) // (limit - 1) for i in range(limit)]


def _trace_segment(targets, start, end, limit):
    """Walk only directed belt edges, including underground pairs and mixed-lane joins."""
    onward, todo = {end: None}, [end]
    for pos in todo:
        if pos == start:
            break
        belt = targets.get(pos, {})
        for prev in ([belt["peer"]] if belt.get("u") == "output" else belt.get("up", ())):
            if prev not in onward:
                onward[prev] = pos
                todo.append(prev)
    if start not in onward:
        raise ValueError("No owned delivery path to sampled pickup")
    path = []
    while start is not None:
        path.append(targets[start])
        start = onward[start]
    # Keep the nearest diverging splitters even on a long collection trunk.
    taps = [i for i, t in enumerate(path) if t["n"] == "splitter"][-(limit - 2):]
    indices = sorted(set(taps).union(_sample_indices(len(path), limit - len(taps))))
    return [{"index": i, "position": path[i]["p"], "entity": path[i]["n"], "direction": path[i]["d"],
             **({"underground_type": path[i]["u"]} if "u" in path[i] else {})}
            for i in indices]


def _dry_pickup(flow, part, delivery):
    for machine in flow["machines"]:
        inlet = (machine.get("inlets") or {}).get(part)
        if (not inlet or not inlet["missing"] or inlet["belt"].get("items") != 0
                or inlet["inserter"].get("held")):
            continue
        arm = delivery[tuple(inlet["inserter"]["position"])]
        if arm["drop"] == tuple(machine["position"]) and arm["pick"] == tuple(inlet["belt"]["position"]):
            return arm["pick"]
    return None


def _trace_delivery(session, item, row, flow, dry, checked):
    """Sample one hop of this invocation's verified sources, never a nearby or draft row."""
    sources = {part: source for (part, consumer, _), (source, proof) in checked.items()
               if consumer == item and part in dry and proof["reason"] == "verified"}
    traced = {part: {"state": "unverified"} for part in sources}
    if not sources:
        return traced
    try:
        delivery = {t["p"]: t for t in _hardware(row, item)}
        probes = {}
        # At most three ingredients, four assemblers and six outlets per producer,
        # independent of total machine count, branch count or distance.
        for part, source in sources.items():
            port = row["sources"][part]
            if (source["ports"].get(item) != port or flow["sources"][part]["position"] != port[:2]
                    or not all(p["ack"] for p in source["packets"])):
                continue
            pickup = _dry_pickup(flow, part, delivery)
            if pickup is None:
                continue
            targets = _hardware(source, part)
            collection = {t["p"]: t for t in targets}
            outlet = tuple(port[:2])
            delivery[outlet] = collection[outlet]
            sample = _flow_machines(source, part, targets, limit=4)
            for machine in sample:
                machine["name"] = collection[machine["position"]]["n"]
            ports = sorted(source["ports"], key=lambda k: (k != item, k != LOGISTIC_CONSUMER, k))[:6]
            probes[part] = {
                "item": part, "machines": sample,
                "sources": {k: v[:2] for k, v in source["sources"].items()},
                "ports": {k: source["ports"][k][:2] for k in ports},
                "collection": _trace_segment(collection, sample[0]["outputs"][0]["drop"], outlet, 6),
                "delivery": _trace_segment(delivery, outlet, pickup, 8),
            }
            if LOGISTIC_CONSUMER in ports or "logistic_side" in source:
                pickup, arm, chest, direction = _logistic_geometry(source, source.get("logistic_side"))
                probes[part]["provider"] = {"pickup": pickup, "arm": arm, "chest": chest,
                                            "direction": direction, "target": source.get("logistic_target"),
                                            "unit": source.get("logistic_delivery_unit")}
        if probes:
            data = live_base._diagnostic_json(live_base.run_silent_command(
                session.client, "local probes=" + _lua_payload(probes) + ";" + " ".join(_FLOW_TRACE.splitlines()),
            ))
            for part, probe in probes.items():
                result = data[part]
                if (result["state"] == "sampled" and type(result["tick"]) is int and result["tick"] >= 0
                        and all([v["position"] for v in result[k]] == [list(v["position"]) for v in probe[k]]
                                for k in ("machines", "collection", "delivery"))
                        and set(result["outlets"]) == set(probe["ports"])
                        and set(result["sources"]) == set(probe["sources"])):
                    source = sources[part]
                    traced[part] = {**result, "consumer": item, "origin": source["origin"],
                                    "machine_count": sum(p["count"] for p in source["packets"]),
                                    "outlet_count": len(source["ports"])}
    except (OSError, RuntimeError, ValueError, KeyError, IndexError, TypeError):
        # An optional read cannot discard the original flow or change the wait.
        pass
    return traced


def _observe(session, row, item):
    targets = _hardware(row, item)
    proof = _observe_targets(session, targets, row["sources"])
    if proof["reason"] == "verified" and not proof["crafts"]:
        proof["reason"] = "first_craft"
    if proof["reason"] in {"first_craft", "power"}:
        try:
            proof["flow"] = _observe_flow(session, row, item, targets)
        except (OSError, RuntimeError, ValueError, KeyError, TypeError):
            proof["flow"] = {"state": "unverified"}
    return proof


def _observe_targets(session, targets, ingredients):
    proof = {"reason": "verified", "crafts": 0, "working": 0, "crafted_machines": 0}
    # Keep readback bounded when an existing outlet row is expanded to hundreds of machines.
    for offset in range(0, len(targets), 96):
        group = targets[offset : offset + 96]
        positions = [t["p"] for t in group]
        box = [[min(p[i] for p in positions) - 4 for i in (0, 1)], [max(p[i] for p in positions) + 4 for i in (0, 1)]]
        lua = (
            "local q="
            + _lua_payload(group)
            + ";local box="
            + _lua_payload(box)
            + ";local inputs="
            + _lua_payload(dict.fromkeys(ingredients, True))
            + ";"
            + " ".join(_OBSERVE.splitlines())
        )
        data = json.loads(live_base.run_silent_command(session.client, lua))
        if not isinstance(data, dict) or not isinstance(data.get("reason"), str):
            raise live_base.TelemetryError("Incomplete dedicated science observation")
        if data["reason"] != "verified":
            return data
        for key in ("crafts", "working", "crafted_machines"):
            if type(data.get(key)) is not int or data[key] < 0:
                raise live_base.TelemetryError("Invalid dedicated science craft readback")
            proof[key] += data[key]
    return proof


def advance_science_input_feed(session, *, item, ingredient, source, intake, approach):
    """Fund and reconcile one explicitly selected supplemental feed to an owned row."""
    import fcntl

    if (
        not _name(item) or not _name(ingredient) or not _belt_identity(source) or not _belt_identity(intake)
        or not isinstance(approach, str) or approach not in DIRECTION_VECTORS
    ):
        raise ValueError("Invalid supplemental feed selection")
    journal = session.bridge.operation_invocations
    owner = f"dedicated_science_input_{item}"
    path = _path(session)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        record = _load(session)
        row = record["rows"].get(item)
        packets = [packet for packet in row["packets"] if packet["ack"] is not None] if row else []
        if not packets:
            _wait("dedicated_science_input_row_wait", item, "constructing", owner=owner)
        feed = row.get("supplemental_input")
        if feed and (
            (feed["ingredient"], feed["source"], feed["intake"]) != (ingredient, source, intake)
            or feed["plan"]["phases"][0]["actions"][-1]["direction"] != approach
        ):
            raise ValueError("Supplemental feed selection differs from its recorded route")
        if feed and feed["ack"] is None:
            digest = plan_sha256(feed["plan"])
            if any(acknowledged_layout(e["report"]) and plan_sha256(e["plan"]) == digest
                   for e in journal.returned_plans()):
                feed["ack"] = digest
                _save(session, record)

        if not feed or feed["ack"] is None:
            journal.require_clear()
            observed = _observe(session, {**row, "packets": packets}, item)
            if observed["reason"] not in ("verified", "first_craft"):
                _wait("dedicated_science_input_row_wait", item, "planned", readback=observed)
            ends = [
                {"p": source[:2], "n": "transport-belt", "d": source[2], "unit": source[3],
                 "external": True, "next": False, "ingredient": ingredient, "require_stock": True},
                {"p": intake[:2], "n": "transport-belt", "d": intake[2], "unit": intake[3], "external": True},
            ]
            observed = _observe_targets(session, ends, ())
            if observed["reason"] != "verified":
                _wait("dedicated_science_input_endpoint_wait", item, "supply_wait", readback=observed)
            # Keep both existing estates and planned extensions clear. When retrying,
            # survey the original feed as an unbuilt route against current occupancy.
            claimed = [*_claimed_actions(record, skip_input=item), *_expansion_apron_actions(record)]
            for other in record["rows"].values():
                claimed.extend(_ghost("transport-belt", _after(port, n))
                               for port in other["ports"].values() for n in (1, 2))
            reserved_tiles = (
                owned_feedstock_power_tiles(session.bridge, SURFACE, FORCE)
                | owned_unsubmitted_feedstock_source_tiles(session.bridge, SURFACE, FORCE)
                | reserved_branch_tiles(session.bridge, SURFACE, FORCE)
            )
            link = plan_new_belt_link(
                session.client, SURFACE, source=_after(source[:3]), source_heading=source[2],
                destination=_after((*intake[:2], approach), -1), heading=approach, owner=owner,
                reserved_plan=_plan([{"name": "claimed", "actions": claimed}]), reserved_tiles=reserved_tiles,
            )
            plan = {**_plan([{"name": owner, "actions": link}]), "atomic": True}
            if feed and plan != feed["plan"]:
                _wait("dedicated_science_input_route_changed", item, "planned", owner=owner)
            if feed is None:
                feed = {"ingredient": ingredient, "source": source, "intake": intake, "plan": plan, "ack": None}
                row["supplemental_input"] = feed
                _hardware(row, item)
                _save(session, record)
            reply = _submit(
                session.client, session.bridge, SURFACE, plan, owner, session.emit,
                require_funded=True, max_retries=0,
                stage_coverage=lambda: _ensure_plan_construction_coverage(
                    session.client, session.bridge, SURFACE, FORCE, plan, session.emit,
                    reserved_tiles=_footprint(plan) | _exit_tiles(row["ports"]) | reserved_tiles,
                ),
            )
            if not acknowledged_layout(reply):
                _wait("dedicated_science_input_readback_required", item, "constructing", owner=owner)
            feed["ack"] = plan_sha256(plan)
            _save(session, record)

        observed = _observe(session, {**row, "packets": packets}, item)
        if observed["reason"] == "hardware":
            placements = [(a["entity"], _position(a)) for a in actions(feed["plan"])]
            states = live_base.construction_entity_states(session.client, SURFACE, FORCE, placements)
            if "pending" in states.values() and "unplaced" not in states.values():
                _wait("dedicated_science_input_construction", item, "constructing", owner=owner)
        if observed["reason"] not in ("verified", "first_craft"):
            _wait("dedicated_science_input_readback_required", item, "supply_wait", readback=observed)
        ledger = active_material_ledger()
        if ledger is not None:
            ledger.complete(owner)
        return {"ok": True, "code": "science_input_verified", "details": observed}


def _tap_health(session, belt):
    plan = _plan([{"name": "tap", "actions": [_ghost("transport-belt", belt, "west")]}])
    return live_base.plan_entity_health(session.client, SURFACE, FORCE, plan)["entities"][0]


def _installed_branch_actions(session, row):
    """Read an acknowledged splitter as soon as it restores the straight trunk."""
    installed = {}
    for consumer, branch in row.get("branches", {}).items():
        if consumer in row["ports"] or branch["ack"] is None:
            continue
        _, _, plan, _ = _branch_geometry(
            row["origin"], branch["slot"], logistic=consumer == LOGISTIC_CONSUMER,
        )
        branch_actions = list(actions(plan))
        placements = [(a["entity"], _position(a)) for a in branch_actions]
        states = live_base.construction_entity_states(session.client, SURFACE, FORCE, placements)
        if states[placements[0]] == "installed":  # The splitter replaces the original trunk belt.
            installed[consumer] = [a for a, key in zip(branch_actions, placements, strict=True)
                                   if states[key] == "installed"]
    return installed


def _reconcile_branch(session, item, row, record, consumer, branch):
    belt, port, plan, apron = _branch_geometry(row["origin"], branch["slot"], logistic=consumer == LOGISTIC_CONSUMER)
    owner = f"dedicated_science_branch_{item}_{branch['slot']}"
    journal = getattr(session.bridge, "operation_invocations", None)
    digest = plan_sha256(plan)
    if branch["ack"] is None and journal is not None:
        receipts = [entry["report"] for entry in journal.returned_plans(phase_prefixes=("science_output_branch",))
                    if plan_sha256(entry["plan"]) == digest]
        if any(acknowledged_layout(report) for report in receipts):
            branch["ack"] = digest
            _save(session, record)
        elif receipts:
            _wait("dedicated_science_readback_required", item, "constructing", owner=owner)
    placements = [(a["entity"], _position(a)) for a in actions(plan)]
    states = live_base.construction_entity_states(session.client, SURFACE, FORCE, placements)
    absent = [a for a, key in zip(actions(plan), placements, strict=True) if states[key] == "unplaced"]
    if branch["ack"] is None and len(absent) != len(placements):
        _wait("dedicated_science_readback_required", item, "constructing", owner=owner)

    power_tiles = owned_feedstock_power_tiles(session.bridge, SURFACE, FORCE)
    pipe_tiles = owned_unsubmitted_feedstock_source_tiles(session.bridge, SURFACE, FORCE)
    reserved = _footprint(plan) | apron | _exit_tiles(row["ports"]) | _branch_apron_tiles(row) | power_tiles | pipe_tiles

    def coverage():
        _ensure_plan_construction_coverage(
            session.client, session.bridge, SURFACE, FORCE, plan, session.emit, reserved_tiles=reserved,
        )

    if branch["ack"] is None:
        if ((apron | _footprint(plan)) & (_district_reserved_tiles(session.bridge) | power_tiles | pipe_tiles)
                or _transport_conflict(session.client, apron)):
            _wait("dedicated_science_site_wait", item, "planned", consumer=consumer, owner=owner)
        old = _tap_health(session, belt)
        if old["found"]:
            if old.get("unit") != branch["unit"] or _CARDINAL_DIRECTION.get(old.get("direction")) != "west":
                _wait("dedicated_science_occupied", item, "planned", consumer=consumer, owner=owner)
            tile = (math.floor(belt[0]), math.floor(belt[1]))
            if tile in live_base.deconstruction_tiles(session.client, SURFACE, (tile[0], tile[1]),
                                                      (tile[0] + 1, tile[1] + 1)):
                _wait("dedicated_science_construction", item, "constructing", consumer=consumer, owner=owner)
            # Fund and cover the exact replacement before interrupting the main outlet.
            assert_affordable(session.client, SURFACE, FORCE, plan, owner, session.emit, reserve_project=True)
            coverage()
            fresh = _tap_health(session, belt)
            if fresh.get("unit") != branch["unit"] or _CARDINAL_DIRECTION.get(fresh.get("direction")) != "west":
                _wait("dedicated_science_occupied", item, "planned", consumer=consumer, owner=owner)
            removal = {**_ghost("transport-belt", belt), "action_type": "remove_entity"}
            try:
                retire_entities_via_bots(
                    session.client, session.bridge, SURFACE, FORCE, _plan([{"name": owner, "actions": [removal]}]),
                    owner, session.emit, await_completion=False,
                )
            except RecoverableRetirementPending as error:
                if isinstance(error, WorkStateSignal):
                    raise
            _wait("dedicated_science_construction", item, "constructing", consumer=consumer, owner=owner)
    if absent:
        tiles = {tile for a in absent for tile in entity_footprint_tiles(a)}
        low = (min(x for x, y in tiles), min(y for x, y in tiles))
        high = (max(x for x, y in tiles) + 1, max(y for x, y in tiles) + 1)
        if tiles & live_base.occupied_tiles(session.client, SURFACE, low, high):
            _wait("dedicated_science_occupied", item, "planned", consumer=consumer, owner=owner)
        remaining = plan if branch["ack"] is None else _plan([{"name": "repair_science_output_branch", "actions": absent}])
        reply = _submit(
            session.client, session.bridge, SURFACE, remaining, owner, session.emit,
            require_funded=True, max_retries=0, stage_coverage=coverage, preserve_poles=True,
        )
        if not acknowledged_layout(reply):
            _wait("dedicated_science_readback_required", item, "constructing", owner=owner)
        branch["ack"] = digest
        _save(session, record)
        _wait("dedicated_science_construction", item, "constructing", consumer=consumer, owner=owner)
    if "pending" in states.values():
        coverage()
        _wait("dedicated_science_construction", item, "constructing", consumer=consumer, owner=owner)
    if consumer not in row["ports"]:
        candidate = {**row, "ports": {**row["ports"], consumer: port}}
        candidate["_installed_branch_actions"] = _installed_branch_actions(session, candidate)
        readback = _observe_targets(session, _hardware(candidate, item), row["sources"])
        if readback["reason"] not in {"verified", "power"}:
            _wait("dedicated_science_readback_required", item, "constructing", owner=owner, readback=readback)
        row["ports"][consumer] = port
        _save(session, record)
    ledger = active_material_ledger()
    if ledger is not None:
        ledger.complete(owner)


def _consumer_port(session, item, row, record, consumer):
    if consumer in row["ports"]:
        return row["ports"][consumer]
    if consumer != LOGISTIC_CONSUMER and "tap_count" in row and item not in PACKS and item in row["ports"]:
        # A directly requested precursor's trunk is unassigned until its first consumer.
        row["ports"][consumer] = row["ports"].pop(item)
        _save(session, record)
        return row["ports"][consumer]

    used = {branch["slot"] for branch in row.get("branches", {}).values()}
    district = (
        _district_reserved_tiles(session.bridge)
        | owned_feedstock_power_tiles(session.bridge, SURFACE, FORCE)
        | owned_unsubmitted_feedstock_source_tiles(session.bridge, SURFACE, FORCE)
    )
    for slot in range(row.get("tap_count", 0)):
        logistic = consumer == LOGISTIC_CONSUMER
        if logistic != (slot == row.get("logistic_slot")):
            continue
        belt, port, plan, apron = _branch_geometry(row["origin"], slot, logistic=logistic)
        if slot in used or apron & district or _transport_conflict(session.client, apron):
            continue
        old = _tap_health(session, belt)
        unit = old.get("unit")
        if not old["found"] or type(unit) is not int or unit <= 0 or _CARDINAL_DIRECTION.get(old.get("direction")) != "west":
            continue
        branch = {"slot": slot, "unit": unit, "ack": None}
        candidate = {**row, "ports": {**row["ports"], consumer: port}, "branches": {**row["branches"], consumer: branch}}
        validate_build_plan(plan)
        _hardware(candidate, item)
        row["branches"][consumer] = branch
        _save(session, record)
        _reconcile_branch(session, item, row, record, consumer, branch)
        return row["ports"][consumer]
    _wait("dedicated_science_site_wait", item, "planned", consumer=consumer, reason="No clear reserved splitter tap")


def _reconcile(session, item, row, record):
    """Reconcile the saved packet before considering more machines or a replacement site."""
    trunk_tiles = reserved_branch_tiles(session.bridge, SURFACE, FORCE)
    replaced = {_branch_geometry(row["origin"], branch["slot"])[0] for branch in row.get("branches", {}).values()}
    for index, packet in enumerate(row["packets"]):
        plan = packet["plan"]
        offset = sum(p["count"] for p in row["packets"][:index])
        owner = f"dedicated_science_{item}_{offset}"
        journal = getattr(session.bridge, "operation_invocations", None)
        unsubmitted = False
        if packet["ack"] is None:
            digest = plan_sha256(plan)
            receipts = [
                entry["report"] for entry in journal.returned_plans() if plan_sha256(entry["plan"]) == digest
            ] if journal is not None else []
            if any(acknowledged_layout(report) for report in receipts):
                packet["ack"] = digest
                _save(session, record)
            # The journal fences uncertain dispatches and includes returned calls
            # whose receipts are missing. Only an absent submission proves this
            # packet could not have placed the matching entities.
            unsubmitted = journal is not None and not receipts
        selected = [a for a in actions(plan) if _position(a) not in replaced]
        placements = [(a["entity"], _position(a)) for a in selected]
        states = live_base.construction_entity_states(session.client, SURFACE, FORCE, placements)
        absent = [a for a, key in zip(selected, placements, strict=True) if states[key] == "unplaced"]
        matching_occupants = len(absent) != len(placements)
        if packet["ack"] is None and not unsubmitted and (journal is not None or matching_occupants):
            _wait("dedicated_science_readback_required", item, "constructing", owner=owner)
        power_tiles = owned_feedstock_power_tiles(session.bridge, SURFACE, FORCE)
        pipe_tiles = owned_unsubmitted_feedstock_source_tiles(session.bridge, SURFACE, FORCE)
        branch_apron = _branch_apron_tiles(row)
        reserved = _footprint(plan) | _exit_tiles(row["ports"]) | branch_apron | power_tiles | pipe_tiles | trunk_tiles
        config = active_session_config()
        if config and getattr(config, "compact_science_rows", False):
            reserved.update(tile for a in _expansion_apron_actions(record) for tile in entity_footprint_tiles(a))
        blocked = (
            (unsubmitted and (
                matching_occupants
                or bool((_district_reserved_tiles(session.bridge) | power_tiles | trunk_tiles) & _footprint(plan))
            ))
            or (packet["ack"] is None and bool(pipe_tiles & _footprint(plan)))
        )
        if absent:
            tiles = {tile for a in absent for tile in entity_footprint_tiles(a)}
            low = (min(x for x, y in tiles), min(y for x, y in tiles))
            high = (max(x for x, y in tiles) + 1, max(y for x, y in tiles) + 1)
            blocked = blocked or bool(tiles & live_base.occupied_tiles(session.client, SURFACE, low, high))
        closed_exit = (
            not blocked and index == 0 and packet["ack"] is None
            and (_exit_conflict(session.client, row["ports"]) or _transport_conflict(session.client, branch_apron))
        )
        foreign_incoming = (
            not blocked and not closed_exit
            and packet["ack"] is None and unsubmitted and not matching_occupants
            and index == len(row["packets"]) - 1
            and _unexpected_incoming_flow(session.client, row, index, plan, replaced)
        )
        if blocked or closed_exit or foreign_incoming:
            if packet["ack"] is None:
                if not unsubmitted:
                    _wait("dedicated_science_readback_required", item, "constructing", owner=owner)
                # Release the draft and bill so the next selection can choose another site.
                ledger = active_material_ledger()
                if ledger is not None:
                    ledger.fail(owner)
                row["packets"].pop()
                if not row["packets"]:
                    del record["rows"][item]
                _save(session, record)
            _wait("dedicated_science_occupied", item, "planned", owner=owner)
        if absent:
            remaining = plan if packet["ack"] is None else _plan([{"name": "repair", "actions": absent}])
            reply = _submit(
                session.client,
                session.bridge,
                SURFACE,
                remaining,
                owner,
                session.emit,
                require_funded=True,
                stage_coverage=lambda plan=plan: _ensure_plan_construction_coverage(
                    session.client,
                    session.bridge,
                    SURFACE,
                    FORCE,
                    plan,
                    session.emit,
                    reserved_tiles=reserved,
                ),
            )
            if not acknowledged_layout(reply):
                _wait("dedicated_science_readback_required", item, "constructing", owner=owner)
            packet["ack"] = plan_sha256(plan)
            _save(session, record)
            _wait("dedicated_science_construction", item, "constructing", owner=owner)
        if "pending" in states.values():
            _ensure_plan_construction_coverage(
                session.client,
                session.bridge,
                SURFACE,
                FORCE,
                plan,
                session.emit,
                reserved_tiles=reserved,
            )
            _wait("dedicated_science_construction", item, "constructing", owner=owner)
        ledger = active_material_ledger()
        if ledger is not None:
            ledger.complete(owner)
        if "origin" in packet or (index == 0 and config and getattr(config, "compact_science_rows", False)):
            # The belt bridges on a detached continuation carry no power.
            # Connect its installed pole grid before commissioning the row.
            anchor = next(_position(a) for a in actions(plan) if a["entity"] == "medium-electric-pole")
            if not live_base.network_generation_kw(session.client, SURFACE, FORCE, anchor):
                extend_power(
                    session.client, session.bridge, SURFACE, FORCE, anchor, session.emit,
                    reserved_tiles=reserved | _district_reserved_tiles(session.bridge)
                    | {tile for a in _claimed_actions(record) for tile in entity_footprint_tiles(a)},
                )
                if not live_base.network_generation_kw(session.client, SURFACE, FORCE, anchor):
                    _wait("dedicated_science_power", item, "power_wait", owner=owner, position=anchor)
    for consumer, branch in row.get("branches", {}).items():
        _reconcile_branch(session, item, row, record, consumer, branch)


def dedicated_machine_positions(session, item):
    """Positions committed to belt delivery by the episode's acknowledged row."""
    row = _ownership(session).get(item)
    return frozenset(pos for _, pos in row.acknowledged) if row else frozenset()


def dedicated_crafting_positions(session):
    """Protect all acknowledged row machines during commissioning, before their first craft."""
    return frozenset(pos for row in _ownership(session).values() for _, pos in row.acknowledged)


def belt_only_machines(session, item):
    """Acknowledged row placements, excluding rows with even a pending provider outlet."""
    row = _ownership(session).get(item)
    return frozenset(row.acknowledged) if row and row.belt_only else frozenset()


def owns_shared_intermediate(session, item):
    return item in SHARED_INTERMEDIATES and item in _ownership(session)


def _recipe_rate(item, machines, ingredient=None):
    spec = LINE_RECIPES[item]
    # Dedicated rows use the supported vanilla line tier chosen by _row_layout.
    machine = line_machine(item, BaseCapability())
    amount = (spec.get("product_amount", 1) if ingredient is None
              else spec["amounts"][list(spec["ingredients"]).index(ingredient)])
    return machines * MACHINE_SPEEDS[machine] * amount / spec["craft_time"]


def _shared_demand(item, row, record, consumer, rate, mall):
    rates = dict((row or {}).get("science_rates", {}))
    for product in (row or {}).get("ports", {}):
        if product in (item, LOGISTIC_CONSUMER) or product in rates or product not in LINE_RECIPES:
            continue
        downstream = record["rows"].get(product)
        if item in LINE_RECIPES[product]["ingredients"]:
            rates[product] = _recipe_rate(product, sum(p["count"] for p in downstream["packets"]) if downstream else 1, item)
    if consumer is not None and rate is not None:
        rates[consumer] = max(rates.get(consumer, 0), rate)
    return rates, sum(rates.values()) + (feeder_rate("inserter") if mall else 0)


def _shared_input_machine_limit(product, part, record, demand_bound=None):
    """Machines of product the shared part row can feed beside its other draws and provider allowance.

    Without a bounded product rate each machine draws its full nominal input. With propagated
    demand the product draws max(booked, min(nominal, bound)) of part, exactly what the recursion
    books, so None means this input does not cap the machine count.
    """
    source = record["rows"].get(part)
    rates, demand = _shared_demand(part, source, record, None, None, (source or {}).get("logistic_target"))
    booked = rates.get(product, 0)
    other_draw = demand - booked
    per_machine = _recipe_rate(product, 1, part)
    whole = math.floor((ROW_BELT_CAPACITY - other_draw + 1e-9) / per_machine)
    if demand_bound is None:
        return whole
    spec = LINE_RECIPES[product]
    bound = demand_bound * spec["amounts"][list(spec["ingredients"]).index(part)] / spec.get("product_amount", 1)
    if other_draw + max(booked, bound) <= ROW_BELT_CAPACITY + 1e-9:
        return None
    # Past the bound only nominal machines up to the remaining capacity fit, and none if prior bookings exceed it.
    return whole if other_draw + booked <= ROW_BELT_CAPACITY + 1e-9 else 0


def _perpendicular(heading, side):
    dx, dy = DIRECTION_VECTORS[heading]
    sx, sy = DIRECTION_VECTORS[side]
    return dx * sx + dy * sy == 0


def _logistic_geometry(row, side, *, port=None):
    port = port or row["ports"].get(LOGISTIC_CONSUMER)
    if port is None:
        # Side taps saved before the outlet was stored used the first legacy port.
        port = row.get("logistic_port") or next(v for k, v in row["ports"].items() if k not in row.get("branches", {}))
    if side is not None:
        port = [*port[:2], side]
    pickup = tuple(port[:2])
    arm, chest = _after(port), _after(port, 2)
    dx, dy = DIRECTION_VECTORS[port[2]]
    direction = next(key for key, v in DIRECTION_VECTORS.items() if v == (-dx, -dy))
    return pickup, arm, chest, direction


def _select_logistic_side(session, item, row, record, reserved):
    for port in row["ports"].values():
        for side in DIRECTION_VECTORS:
            if not _perpendicular(port[2], side):
                continue
            _, arm, chest, _ = _logistic_geometry(row, side, port=port)
            tiles = {tuple(map(math.floor, p)) for p in (arm, chest)}
            if not tiles & reserved and not _transport_conflict(session.client, tiles):
                row.update(logistic_port=port, logistic_side=side)
                _save(session, record)
                return
    _wait("dedicated_science_site_wait", item, "planned", consumer=LOGISTIC_CONSUMER)


def _provider_tap(session, item, row, record):
    """Attach one bounded provider to a verified row without moving any consumer endpoint."""
    if "logistic_slot" in row:
        _consumer_port(session, item, row, record, LOGISTIC_CONSUMER)
    reserved = (
        _district_reserved_tiles(session.bridge)
        | owned_feedstock_power_tiles(session.bridge, SURFACE, FORCE)
        | owned_unsubmitted_feedstock_source_tiles(session.bridge, SURFACE, FORCE)
    )
    reserved.update(tile for a in _claimed_actions(record) for tile in entity_footprint_tiles(a))
    reserved.update(tile for other in record["rows"].values() for tile in _exit_tiles(other["ports"]))
    if "logistic_slot" not in row and "logistic_side" not in row:
        _select_logistic_side(session, item, row, record, reserved)
    return _install_provider_pair(session, item, row, record, reserved)


def _install_provider_pair(session, item, row, record, reserved):
    from orchestrator.construction_coverage import ensure_logistic_coverage
    from orchestrator.foundation_plate_trunks import _install

    pickup, arm, chest, direction = _logistic_geometry(row, row.get("logistic_side"))
    owner = f"dedicated_science_provider_{item}"
    target = row["logistic_target"]
    limit = terminal_provider_limit(item, target)
    hardware = [_ghost("inserter", arm, direction), _ghost("passive-provider-chest", chest)]
    reserved.update(tile for a in [*hardware, *_expansion_apron_actions(record)] for tile in entity_footprint_tiles(a))
    ensure_logistic_coverage(session.client, session.bridge, SURFACE, FORCE, [chest], session.emit, reserved_tiles=reserved)
    _install(session.client, session.bridge, SURFACE, FORCE, owner, hardware, session.emit, build=True)
    proof = live_base.plan_entity_health(session.client, SURFACE, FORCE, _plan([{"name": owner, "actions": hardware}]))
    inserter, provider = proof["entities"]
    if (not inserter["found"] or not provider["found"] or provider.get("unit") is None
            or not _same_endpoint_tile(inserter.get("pickup_position"), pickup)
            or not _same_endpoint_tile(inserter.get("drop_position"), chest)):
        _wait("dedicated_science_readback_required", item, "constructing", owner=owner,
              pickup=pickup, drop=chest, inserter_found=inserter["found"], provider_found=provider["found"],
              observed_pickup=inserter.get("pickup_position"), observed_drop=inserter.get("drop_position"))
    needs_power = inserter["status"] in {"no_power", "low_power"}
    # A power extension yields the operation and the mall may take over permanently.
    # Bound this verified pickup first, without treating its bar as delivered stock.
    if needs_power and getattr(session, "provider_cap_before_power_enabled", False) is True:
        if (type(provider["unit"]) is not int or provider["unit"] <= 0
                or any(e.get("deconstructing") is not False for e in (inserter, provider))
                or row.get("logistic_delivery_unit", provider["unit"]) != provider["unit"]):
            _wait("dedicated_science_readback_required", item, "constructing", owner=owner)
        _configure_provider(session, item, target, limit, owner, chest, provider)
    if needs_power:
        extend_power(session.client, session.bridge, SURFACE, FORCE, arm, session.emit, reserved_tiles=reserved)
        _wait("dedicated_science_power", item, "power_wait", owner=owner)
    _configure_provider(session, item, target, limit, owner, chest, provider)
    return chest


def _pickup_available(session, item, port, *, branch=None):
    """Only start a funded, additive pickup. Never adopt a matching foreign chest."""
    owner = f"dedicated_science_provider_{item}"
    hardware = science_overflow.hardware(port)
    keys = [(a["entity"], _position(a)) for a in hardware]
    journal = getattr(session.bridge, "operation_invocations", None)
    if not journal:
        return False
    states = live_base.construction_entity_states(session.client, SURFACE, FORCE, keys)
    if any(states.get(k) not in {"installed", "pending", "unplaced"} for k in keys):
        return False
    occupied = [a for k, a in zip(keys, hardware) if states[k] != "unplaced"]
    if occupied:
        # Match the exact owner's acknowledged actions, including partial repairs.
        for entry in journal.returned_plans(phase_prefixes=(owner,)):
            plan = entry["plan"]
            if (plan["surface"], plan["force"]) != (SURFACE, FORCE) or not acknowledged_layout(entry["report"]):
                continue
            for phase in plan["phases"]:
                if phase["name"] == owner:
                    occupied = [a for a in occupied if a not in phase["actions"]]
            if not occupied:
                break
        if occupied:
            return False
    missing = [key for key in keys if states[key] == "unplaced"]
    if branch:
        # Before touching a working belt, budget the entire optional branch.
        # A committed replacement has its own funding and reconciliation path.
        missing.extend((a["entity"], _position(a)) for a in actions(branch))
    if not missing:
        return True
    stock = _owner_construction_stock(session.client, SURFACE, FORCE, missing, owner)
    return bool(stock and all(stock.get(name, 0) > 0 for name, _ in missing))


def _commission_mall_overflow(session, item, row, record):
    """Keep a priority outlet usable while a spare chest is unavailable."""
    slot = row.get("logistic_slot")
    if slot is None:
        return
    _, port, plan, _ = _branch_geometry(row["origin"], slot, logistic=True)
    branch = None if LOGISTIC_CONSUMER in row["branches"] else plan
    if _pickup_available(session, item, port, branch=branch):
        if "logistic_target" not in row:
            row["logistic_target"] = 1
            _save(session, record)
        _provider_tap(session, item, row, record)
        _delivering_provider(session, item, row, record, 1)
    if item == "advanced-circuit" and (plastic := _plastic_port(row)) and _pickup_available(
            session, "plastic-bar", plastic):
        reserved = (_district_reserved_tiles(session.bridge)
                    | owned_feedstock_power_tiles(session.bridge, SURFACE, FORCE)
                    | owned_unsubmitted_feedstock_source_tiles(session.bridge, SURFACE, FORCE)
                    | owned_science_layout_tiles(session))
        pickup = {"ports": {LOGISTIC_CONSUMER: plastic}, "logistic_target": 1}
        _install_provider_pair(session, "plastic-bar", pickup, record, reserved)


def _configure_provider(session, item, target, limit, owner, chest, provider):
    # The layout executor's guarded inventory-limit operation verifies the
    # native slot bar. Only reconfigure if the owned stock target changed.
    cap = {"action_type": "configure_entity", "entity": "passive-provider-chest",
           "position": {"x": chest[0], "y": chest[1]}, "inventory_limit": limit,
           "configuration_preconditions": {"unit_number": provider["unit"]}}
    plan = _plan([{"name": owner, "actions": [cap]}])
    receipts = getattr(session.bridge, "operation_invocations", None)
    observed_bar = provider.get("inventory_bar")
    expected_bar = _provider_bar(item, target, provider.get("inventory_slots"))
    if (receipts is None or (expected_bar is not None and observed_bar != expected_bar)
            or not any(entry["plan"] == plan and acknowledged_layout(entry["report"])
                       for entry in receipts.returned_plans(phase_prefixes=(owner,)))):
        reply = _submit(session.client, session.bridge, SURFACE, plan, owner, session.emit,
                        require_funded=True, max_retries=0)
        if not acknowledged_layout(reply):
            _wait("dedicated_science_readback_required", item, "constructing", owner=owner)


def _provider_bar(item, target, slots):
    stack_size = ITEM_STACK_SIZES.get(item)
    if stack_size and type(slots) is int and slots > 0:
        return min(slots, math.ceil(target / stack_size)) + 1
    return None


def _delivering_provider(session, item, row, record, target):
    """Verify the owned tap and remember first delivery for this exact chest."""
    if (row.get("logistic_target", 0) < target
            or ("logistic_side" not in row and LOGISTIC_CONSUMER not in row["ports"])):
        return None
    pickup, arm, chest, direction = _logistic_geometry(row, row.get("logistic_side"))
    plan = _plan([{"name": "shared_provider_readback", "actions": [
        _ghost("transport-belt", pickup), _ghost("inserter", arm, direction),
        _ghost("passive-provider-chest", chest),
    ]}])
    belt, inserter, provider = live_base.plan_entity_health(session.client, SURFACE, FORCE, plan)["entities"]
    unit = provider.get("unit")
    expected_bar = _provider_bar(item, row["logistic_target"], provider.get("inventory_slots"))
    port = (row["ports"].get(LOGISTIC_CONSUMER) or row.get("logistic_port")
            or next(port for port in row["ports"].values() if tuple(port[:2]) == pickup))
    if (any(not entity["found"] or entity.get("deconstructing") is not False
            for entity in (belt, inserter, provider))
            or type(unit) is not int or unit <= 0 or expected_bar is None
            or provider.get("inventory_bar") != expected_bar
            or _CARDINAL_DIRECTION.get(belt.get("direction")) != port[2]
            or _CARDINAL_DIRECTION.get(inserter.get("direction")) != direction
            or not _same_endpoint_tile(inserter.get("pickup_position"), pickup)
            or not _same_endpoint_tile(inserter.get("drop_position"), chest)
            or inserter.get("electric_network_id") is None or (inserter.get("energy") or 0) <= 0
            or inserter.get("status") in {"no_power", "low_power"}
            or live_base.logistic_network_ids(session.client, SURFACE, [chest]).get(chest) is None):
        return None
    if row.get("logistic_delivery_unit") != unit:
        if not any(stack["name"] == item and stack["count"] > 0 for stack in provider.get("contents", ())):
            return None
        row["logistic_delivery_unit"] = unit
        _save(session, record)
    return chest


def _same_endpoint_tile(value, expected):
    # Native inserters drop off-center within the target tile.
    if not isinstance(value, dict):
        return False
    point = [value.get("x"), value.get("y")]
    return _point(point) and tuple(map(math.floor, point)) == tuple(map(math.floor, expected))


def physical_science_output(session, item, *, failure=None, _survey=None):
    """Read a pack's physical output, verifying every upstream line and feedstock without mutation."""
    from orchestrator.science_feedstocks import FEEDSTOCKS, science_feedstock_endpoint

    if item not in PACKS:
        return None
    # Multiple lab lanes may share an intermediate. Verify its hardware
    # once per read, but always compare the specific consumer's port below.
    if _survey is None:
        _survey = {}
    if "rows" not in _survey:
        _survey["rows"] = _load(session), set()
    record, checked = _survey["rows"]

    def fail(product, consumer, reason, **details):
        if failure is not None and not failure:
            failure.update(product=product, consumer=consumer, reason=reason, **details)
        return None

    def inspect(product, consumer, active):
        if product in FEEDSTOCKS:
            outlet = science_feedstock_endpoint(
                session.client, session.bridge, SURFACE, FORCE, product, source_key=consumer, failure=failure,
                _survey=_survey.setdefault("feedstocks", {}),
            )
            return outlet or fail(product, consumer, "feedstock_unverified")
        row = record["rows"].get(product)
        if not row or product in active:
            return fail(product, consumer, "cyclic_source" if row else "missing_row")
        if product not in checked:
            # An unfunded extension shares the existing outlet. Survey all acknowledged hardware.
            packets = [packet for packet in row["packets"] if packet["ack"] is not None]
            if not packets:
                return fail(product, consumer, "unacknowledged_row")
            for part, point in row["sources"].items():
                outlet = inspect(part, product, active | {product})
                if outlet != tuple(point):
                    return fail(part, product, "source_changed", expected=list(point), observed=outlet)
            # A sibling's acknowledged replacement may already be installed
            # before its port has been published. Verify the installed branch
            # in the graph without assigning a new consumer in this read.
            view = {**row, "packets": packets, "_installed_branch_actions": _installed_branch_actions(session, row)}
            proof = _observe(session, view, product)
            if proof["reason"] != "verified":
                details = {"position": proof["p"]} if "p" in proof else {}
                return fail(product, consumer, proof["reason"], **details)
            checked.add(product)
        port = row["ports"].get(consumer)
        return tuple(port) if port else fail(product, consumer, "missing_outlet")

    outlet = inspect(item, item, set())
    if outlet is None and failure is not None:
        row = record["rows"].get(item)
        if row and any(packet["ack"] is not None for packet in row["packets"]):
            failure["recorded_outlet"] = row["ports"].get(item)
    return outlet


def _propagated_science_demand_enabled(session) -> bool:
    """Propagate effective downstream science demand rather than full 1-machine nominal rates."""
    from orchestrator.session_config import active_session_config

    config = active_session_config()
    if config is not None and hasattr(config, "propagated_science_demand"):
        return bool(config.propagated_science_demand)
    return bool(getattr(session, "propagated_science_demand_enabled", False))


def advance_science_line(session, *, item, machines=1, stock_target=1, logistic_target=None, shared_stock=False,
                         demand_rate=None):
    """Advance the selected recipe through its recursive graph. Stock target records demand only."""
    import fcntl

    from orchestrator.science_feedstocks import FEEDSTOCKS, ensure_science_feedstock

    if (type(machines) is not int or not 1 <= machines <= 256 or type(stock_target) is not int or stock_target < 1
            or (shared_stock and (item not in SHARED_INTERMEDIATES or type(logistic_target) is not int
                                  or logistic_target < 1))
            or (demand_rate is not None and (type(demand_rate) not in (int, float)
                                             or not math.isfinite(demand_rate) or demand_rate <= 0))):
        raise ValueError("Invalid dedicated science capacity")
    catalog = load_json(session.bridge.export_recipe_catalog(force=FORCE))
    if catalog.get("force") != FORCE:
        raise ValueError("Wrong force recipe catalog")
    install_catalog_line_recipes(catalog)
    install_catalog_machines(catalog)
    recipes, inputs, consumers = _graph(catalog, FEEDSTOCKS)
    if item not in inputs:
        _wait("dedicated_science_unsupported", item, "planned")
    path = _path(session)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        record = _load(session)
        owned = record["rows"].get(item)
        if shared_stock and owned:
            provider = _delivering_provider(session, item, owned, record, 1)
            if provider:
                if logistic_target > owned["logistic_target"]:
                    owned["logistic_target"] = logistic_target
                    _save(session, record)
                    _provider_tap(session, item, owned, record)
                    if not _delivering_provider(session, item, owned, record, logistic_target):
                        _wait("dedicated_science_provider_delivery_wait", item, "supply_wait", provider=provider)
                return {"ok": True, "code": "producing", "details": {
                    "item": item, "provider": provider, "stock_target": stock_target,
                    "provider_stock_target": owned["logistic_target"],
                    "science_reserved_per_second": sum(owned.get("science_rates", {}).values()),
                }}
        checked = {}
        # Only a sized science order may change its recursive construction.
        # A provider refill, lab repair or independent grow has its own bill.
        plans = getattr(session, "science_row_plans", {}) if demand_rate is not None and not shared_stock else {}

        def advance(product, requested, active, consumer=None, demand_rate=None):
            key = product, consumer, demand_rate
            if key in checked:
                return checked[key]
            recipe = recipes.get(product, {})
            spec = LINE_RECIPES.get(product, {})
            if not recipe.get("enabled"):
                _wait("dedicated_science_recipe_locked", product, "supply_wait")
            if (
                product in active
                or not recipe.get("supported")
                or not spec.get("machine", "").startswith("assembling-machine-")
                or not 1 <= len(inputs[product]) <= 3
                or set(inputs[product]) != set(spec["ingredients"])
                or any(p["type"] != "item" for p in recipe["ingredients"])
                or len(recipe["products"]) != 1
                or recipe["products"][0]["name"] != product
            ):
                _wait("dedicated_science_unsupported", product, "planned")
            row = record["rows"].get(product)
            previous_count = sum(p["count"] for p in row["packets"]) if row else 0
            requested = max(previous_count, requested)
            use_trunks = getattr(session, "foundation_plate_trunks_enabled", False)
            propagate = use_trunks and _propagated_science_demand_enabled(session)
            plan = plans.get(product) if propagate else None
            if plan and plan["tier"] != line_machine(product, BaseCapability()):
                _wait("dedicated_science_tier_changed", product, "planned", expected=plan["tier"])
            if plan and consumer is not None and row is None:
                # A nested ingredient has no separate menu selection. Give
                # its first packet the same aggregate target as a direct start.
                requested = plan["row_machines"]
            rates = None
            required = None
            minimum = max(previous_count, 1)
            target = logistic_target if product == item else None
            if use_trunks and product in SHARED_INTERMEDIATES:
                target = max(target or 0, (row or {}).get("logistic_target", 0))
                rates, required = _shared_demand(product, row, record, consumer, demand_rate, target)
                if required > ROW_BELT_CAPACITY + 1e-9 or required > _recipe_rate(product, 256):
                    _wait("dedicated_science_capacity", product, "supply_wait", required_per_second=required)
                per_machine = _recipe_rate(product, 1)
                useful = math.ceil(ROW_BELT_CAPACITY / per_machine - 1e-9)
                requested = max(previous_count, min(requested, useful), math.ceil(required / per_machine - 1e-9))
                # Reserve enough output for science. The mall tap can fill
                # more slowly if the inlet cannot feed an extra machine just
                # to run its provider inserter at full speed.
                minimum = max(minimum, math.ceil(sum(rates.values()) / per_machine - 1e-9))
            elif propagate and product not in MINING_PRODUCTIVITY_PACKS and consumer is not None and demand_rate is not None:
                rates = dict((row or {}).get("science_rates", {}))
                rates[consumer] = max(rates.get(consumer, 0), demand_rate)
            # Bounded effective product rate under propagated demand; None keeps whole-machine nominal draws.
            demand_bound = None
            if propagate:
                if product in SHARED_INTERMEDIATES:
                    if required is not None and required > 0:
                        demand_bound = required
                    elif demand_rate is not None:
                        demand_bound = demand_rate
                elif product not in MINING_PRODUCTIVITY_PACKS:
                    if rates:
                        demand_bound = sum(rates.values())
                    elif demand_rate is not None:
                        demand_bound = demand_rate
            if plan:
                # A spare assembler is capacity, not a second commitment
                # against each upstream trunk. Preserve existing bookings.
                demand_bound = max(demand_bound or 0, plan["row_demand_per_s"])
            if use_trunks:
                for part in spec["ingredients"]:
                    if part not in SHARED_INTERMEDIATES:
                        continue
                    limit = _shared_input_machine_limit(product, part, record, demand_bound)
                    if limit is None:
                        continue
                    if limit < minimum:
                        upstream = record["rows"].get(part)
                        draw = _recipe_rate(product, minimum, part)
                        if demand_bound is not None:
                            draw = min(draw, _recipe_rate(product, 1, part) / _recipe_rate(product, 1) * demand_bound)
                        _, demand = _shared_demand(part, upstream, record, product, draw,
                                                   (upstream or {}).get("logistic_target"))
                        _wait("dedicated_science_capacity", part, "supply_wait", required_per_second=demand)
                    requested = min(requested, limit)
            # Request only the active packet's inputs so construction can advance in bounded steps.
            supplied_machines = min(requested, previous_count + DEDICATED_PACKET_MAX)
            effective_output = None
            if propagate:
                nominal = (plan["per_machine_per_s"] * supplied_machines if plan
                           else _recipe_rate(product, supplied_machines))
                effective_output = nominal if demand_bound is None else min(nominal, demand_bound)

            def _part_demand(part):
                if not use_trunks:
                    return None
                if not propagate:
                    return _recipe_rate(product, supplied_machines, part)
                idx = list(spec["ingredients"]).index(part)
                output = plan["units_per_craft"] if plan else spec.get("product_amount", 1)
                return effective_output * spec["amounts"][idx] / output

            def _source(part):
                part_rate = _part_demand(part)
                if part in FEEDSTOCKS:
                    pos = ensure_science_feedstock(
                        session.client,
                        session.bridge,
                        SURFACE,
                        FORCE,
                        part,
                        session.reference_point,
                        session.emit,
                        source_key=product,
                        # Default runs keep the legacy call; the opt-in factor may tap owned outlets.
                        **({"shared": True} if getattr(session, "shared_science_feedstocks_enabled", False) is True
                           else {}),
                        **({"demand_rate": part_rate} if use_trunks else {}),
                    )
                    if use_trunks:
                        # Opt-in: a trunk outlet facing a foreign occupant serves this row from its tunnel exit.
                        pos = outlet_route_source(
                            session.client, session.bridge, SURFACE, FORCE, part, pos,
                            convert=record["rows"].get(product) is None, emit=session.emit,
                        )
                else:
                    if part not in inputs:
                        _wait("dedicated_science_unsupported", part, "planned")
                    upstream, _ = advance(part, 1, active | {product}, consumer=product,
                                          demand_rate=part_rate if use_trunks else None)
                    pos = _consumer_port(session, part, upstream, record, product)
                return list(pos)

            sources = {}
            config = active_session_config()
            independent = bool(config and getattr(config, "pack_input_progress", False)
                               and consumer is None and product in MINING_PRODUCTIVITY_PACKS)
            waiting = None
            for part in spec["ingredients"]:
                try:
                    sources[part] = _source(part)
                    result = "ready"
                except WorkStateSignal as signal:
                    # A shortage stops here: other inputs would compete for the same parts.
                    # A tooling fault stops here too, so it stays the reported blocker.
                    if not independent or (waiting is None and (
                            isinstance(signal, MaterialShortage) or signal.classification == "bug")):
                        raise
                    result = signal.code
                    # Drop whatever the interrupted branch had not saved, as a fresh attempt would.
                    record.clear()
                    record.update(_load(session))
                    checked.clear()
                    if waiting is None:
                        waiting = signal
                        continue
                if waiting is not None:
                    session.emit(f"  PACK INPUTS (ops_pack_input_progress): {product} waits on {waiting.code}; "
                                 f"{part} {result}")
            if waiting is not None:
                raise waiting
            row = record["rows"].get(product)
            if row is not None and row["sources"] != sources:
                _wait("dedicated_science_source_changed", product, "supply_wait")
            count = 0
            if row:
                _reconcile(session, product, row, record)
                count = sum(p["count"] for p in row["packets"])
            if count < requested:
                book_draft = (row is None and propagate and product in SHARED_INTERMEDIATES
                              and consumer is not None and demand_rate is not None
                              and (plan is not None or getattr(session, "science_draft_demand_enabled", False) is True))
                _build_packet(session, product, row, sources, consumers.get(product, set()), requested, record,
                              consumer=consumer, **({"initial_rate": demand_rate} if book_draft else {}))
                row = record["rows"][product]
                _reconcile(session, product, row, record)
            observed = _observe(session, row, product)
            reason = observed["reason"]
            if reason != "verified":
                if reason == "power":
                    reserved = _exit_tiles(row["ports"]) | _branch_apron_tiles(row)
                    reserved.update(tile for a in _row_hardware_actions(row) for tile in entity_footprint_tiles(a))
                    reserved.update(owned_feedstock_power_tiles(session.bridge, SURFACE, FORCE))
                    reserved.update(owned_unsubmitted_feedstock_source_tiles(session.bridge, SURFACE, FORCE))
                    extend_power(
                        session.client,
                        session.bridge,
                        SURFACE,
                        FORCE,
                        tuple(observed["p"]),
                        session.emit,
                        reserved_tiles=reserved,
                    )
                flow = observed.get("flow")
                if flow:
                    statuses = sorted({m["status"] for m in flow.get("machines", ())})
                    dry = sorted({ingredient for m in flow.get("machines", ())
                                  for ingredient, inlet in (m.get("inlets") or {}).items()
                                  if inlet["missing"] and not inlet["belt"].get("items")
                                  and not inlet["inserter"].get("held")})
                    if reason == "first_craft" and dry and getattr(session, "science_flow_trace_enabled", False) is True:
                        upstream = _trace_delivery(session, product, row, flow, dry, checked)
                        if upstream:
                            flow = {**flow, "upstream": upstream}
                    session.emit(f"  SCIENCE FLOW: {product} machines={statuses} dry_inlets={dry} "
                                 f"sources={flow.get('sources')} outlets={flow.get('outlets')}")
                _wait(
                    "dedicated_science_" + reason,
                    product,
                    "power_wait" if reason == "power" else "supply_wait",
                    position=observed.get("p"),
                    **({"flow": flow} if flow else {}),
                )
            if use_trunks and sum(p["count"] for p in row["packets"]) < requested:
                _wait("dedicated_science_construction", product, "constructing")
            if rates is not None and (rates != row.get("science_rates", {}) or target != row.get("logistic_target", 0)):
                row["science_rates"] = rates
                if target:
                    row["logistic_target"] = target
                _save(session, record)
            config = active_session_config()
            if (config and getattr(config, "science_mall_overflow", False)
                    and product in {"advanced-circuit", "iron-gear-wheel"} and logistic_target is None):
                _commission_mall_overflow(session, product, row, record)
            checked[key] = row, observed
            return checked[key]

        root_demand = demand_rate if _propagated_science_demand_enabled(session) else None
        row, observed = advance(item, machines, set(), demand_rate=root_demand)
        provider = _provider_tap(session, item, row, record) if logistic_target is not None else None
        if shared_stock and not _delivering_provider(session, item, row, record, logistic_target):
            _wait("dedicated_science_provider_delivery_wait", item, "supply_wait", provider=provider)
        return {
            "ok": True,
            "code": "producing",
            "details": {
                "item": item,
                "machines": sum(p["count"] for p in row["packets"]),
                "stock_target": stock_target,
                "crafts": observed["crafts"],
                "working_machines": observed["working"],
                "machines_with_crafts": observed["crafted_machines"],
                "physical_outputs": row["ports"],
                **({"belt_capacity_per_second": min(ROW_BELT_CAPACITY,
                                                     _recipe_rate(item, sum(p["count"] for p in row["packets"]))),
                    "science_reserved_per_second": sum(row.get("science_rates", {}).values())}
                   if getattr(session, "foundation_plate_trunks_enabled", False) else {}),
                **({"provider": provider, "provider_stock_target": row["logistic_target"]} if provider else {}),
            },
        }
