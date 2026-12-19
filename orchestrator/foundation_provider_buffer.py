# Path: orchestrator/foundation_provider_buffer.py | Purpose: Opt-in half-slot stock bar on an owned foundation refinery's tap provider.
"""Leave plate on the trunk once a consumer's installed flow is verified.

The refinery's storage side tap (fast inserter -> passive provider) can take
every plate before the trunk reaches a downstream branch. Opt-in sessions bar
only that exact, committed, episode-owned provider to half its slots, or more
when current reservations or live network requests need more. Never clears
stock, never loosens a tighter existing bar, never gates a consumer.
"""
from __future__ import annotations

import json
import math

from orchestrator import live_base
from orchestrator.configuration_preconditions import supports_guarded_configuration
from orchestrator.material_reservations import active_material_ledger
from orchestrator.session_config import active_session_config
from planners.plan_validation import actions, validate_build_plan
from planners.smelter_block import generate_managed_refinery_plan

PROVIDER = "passive-provider-chest"
_GROUPS = dict.fromkeys(("production", "logistics", "intermediate-products"), 1)


def enabled() -> bool:
    config = active_session_config()
    return config is not None and getattr(config, "foundation_provider_buffer", False) is True


def _key(action):
    return action["entity"], (action["position"]["x"], action["position"]["y"])


def tap_actions(state):
    """Return the planned (tap belt, inserter, provider) or None when the geometry is not exact."""
    plan = generate_managed_refinery_plan(
        state.recipe, state.furnace_count, origin_x=state.origin[0], origin_y=state.origin[1],
        variant=state.variant, vertical_mirror=state.vertical_mirror,
    )
    placed = [a for a in actions(plan) if a["action_type"] == "place_ghost"]
    x, y = state.interfaces.plate_outputs[-1]
    tail, provider = (x + 1, y), tuple(state.interfaces.provider)
    belts = [a for a in placed if _key(a)[1] == tail and a["entity"].endswith("transport-belt")]
    chests = [a for a in placed if _key(a) == (PROVIDER, provider)]
    inserters = [a for a in placed if a["entity"].endswith("inserter") and _key(a)[1][0] == tail[0] == provider[0]
                 and abs(_key(a)[1][1] - tail[1]) == 1 and abs(_key(a)[1][1] - provider[1]) == 1]
    if len(belts) != 1 or len(chests) != 1 or len(inserters) != 1:
        return None
    return belts[0], inserters[0], chests[0]


def _tile(point):
    if not isinstance(point, dict):
        return None
    x, y = point.get("x"), point.get("y")
    if type(x) not in (int, float) or type(y) not in (int, float) or not (math.isfinite(x) and math.isfinite(y)):
        return None
    return math.floor(x), math.floor(y)


def _network_read(client, surface, force, item, position):
    """Read the exact provider's unit, item stack size, and logistic network connection."""
    px, py = position
    if type(px) not in (int, float) or type(py) not in (int, float) or not (math.isfinite(px) and math.isfinite(py)):
        return None
    lua = (
        f"local s=game.surfaces[{live_base.lua_string(surface)}];"
        f"local f=game.forces[{live_base.lua_string(force)}];"
        "if not s or not f then rcon.print('{}') return end;"
        f"local e=s.find_entities_filtered{{name='{PROVIDER}',position={{x={px!r},y={py!r}}},radius=0.01,force=f}}[1];"
        f"if not e or e.position.x~={px!r} or e.position.y~={py!r} then rcon.print('{{}}') return end;"
        f"local proto=prototypes.item[{live_base.lua_string(item)}];"
        "local n=e.logistic_network;"
        "rcon.print(helpers.table_to_json({"
        "unit=e.unit_number,"
        "stack_size=proto and proto.stack_size or 0,"
        "network_id=n and n.network_id or false"
        "}))"
    )
    try:
        reply = json.loads(live_base.run_silent_command(client, lua))
    except (ValueError, TypeError, live_base.TelemetryError):
        return None
    if (not isinstance(reply, dict)
            or type(reply.get("unit")) is not int or reply["unit"] <= 0
            or type(reply.get("stack_size")) is not int or reply["stack_size"] <= 0):
        return None
    network_id = reply.get("network_id")
    if network_id is not False and network_id is not None and (type(network_id) is not int or network_id <= 0):
        return None
    return {"unit": reply["unit"], "stack_size": reply["stack_size"],
            "network_id": network_id if type(network_id) is int else None}


def _rows(client, surface, force, plan):
    health = live_base.plan_entity_health(client, surface, force, plan)
    if not isinstance(health, dict) or not isinstance(health.get("entities"), list):
        raise ValueError("invalid plan health reply")
    try:
        return {(row["expected"]["name"], (row["expected"]["position"]["x"], row["expected"]["position"]["y"])): row
                for row in health["entities"]}
    except (KeyError, TypeError) as error:
        raise ValueError("malformed plan health row") from error


def _has_reads(row, *keys) -> bool:
    reads = row.get("reads") if isinstance(row, dict) else None
    return (isinstance(reads, dict) and row.get("found") is True
            and row.get("deconstructing") is False
            and all(reads.get(k) == "value" for k in ("deconstructing", *keys)))


def _reserved_stock(ledger, surface, force, bridge, item):
    if ledger is None:
        return 0
    if (getattr(ledger, "surface", surface), getattr(ledger, "force", force)) != (surface, force):
        return None
    episode = getattr(bridge, "episode_id", None)
    if episode is not None and getattr(ledger, "episode_id", episode) != episode:
        return None
    required = ledger.required_stock(item)
    if type(required) is not int or required < 0:
        return None
    return required


def apply(client, bridge, surface, force, item, district, state, emit=print) -> str:
    """Bar the exact owned tap provider; return a short outcome code. Propagates submit/work errors."""
    from orchestrator.construction_coverage import _submit
    from orchestrator.foundation_plate_trunks import _cutover_has_started

    if not enabled():
        return "disabled"
    if (surface, force) != ("nauvis", "player"):
        return "foreign_scope"
    if district is None or state is None:
        return "unowned"
    if getattr(district, "surface", None) != surface or getattr(district, "force", None) != force:
        return "foreign_scope"
    bridge_episode = getattr(bridge, "episode_id", None)
    if bridge_episode is not None and getattr(district, "episode_id", None) != bridge_episode:
        return "unowned"
    if (getattr(district, "recipe", None) != item or getattr(state, "recipe", None) != item
            or getattr(district, "replacement_submitted", False) is not True):
        return "unowned"
    origin = getattr(district, "replacement_origin", None)
    provider = getattr(district, "replacement_provider", None)
    if (origin is None or tuple(origin) != tuple(state.origin)
            or provider is None or tuple(provider) != tuple(state.interfaces.provider)
            or getattr(district, "replacement_furnaces", None) != state.furnace_count):
        return "unowned"
    if (getattr(district, "refinery_growth_target", None)
            or getattr(district, "pending_refinery_growth", None)
            or _cutover_has_started(bridge, surface, force, state)):
        return "cutover_pending"
    tap = tap_actions(state)
    if tap is None:
        return "tap_mismatch"
    district_owned = {_key(a) for a in (getattr(district, "replacement_actions", None) or ())}
    if not all(_key(a) in district_owned for a in tap):
        return "unowned"
    if getattr(state, "owned_actions", None):
        state_owned = {_key(a) for a in state.owned_actions}
        if not all(_key(a) in state_owned for a in tap):
            return "unowned"
    belt, inserter, chest = tap
    probe = {"surface": surface, "force": force, "phases": [{"name": "foundation_provider_buffer_probe", "actions": [
        {**a, "action_type": "place_ghost"} for a in tap]}]}
    try:
        rows = _rows(client, surface, force, probe)
    except (ValueError, live_base.TelemetryError):
        return "unverified"
    b, i, c = (rows.get(_key(a)) for a in tap)
    # Native plan_entity_health reports recipe/lifetime_crafts errors on containers, belts and inserters;
    # require only the reads directly used here.
    if not (_has_reads(b)
            and _has_reads(i, "pickup_position", "drop_position")
            and _has_reads(c, "contents", "inventory_bar", "inventory_slots")):
        return "unverified"
    pickup, drop = _tile(i.get("pickup_position")), _tile(i.get("drop_position"))
    if pickup is None or drop is None:
        return "unverified"
    if pickup != _tile(belt["position"]) or drop != _tile(chest["position"]):
        return "tap_mismatch"
    if c.get("type") != "logistic-container":
        return "unverified"
    contents = c.get("contents")
    if contents == {}:
        stacks = []
    elif isinstance(contents, list):
        stacks = contents
    else:
        return "unverified"
    for entry in stacks:
        if (not isinstance(entry, dict) or not isinstance(entry.get("name"), str) or not entry["name"]
                or type(entry.get("count")) is not int or entry["count"] <= 0):
            return "unverified"
        if entry["name"] != item:
            return "mixed_chest"
    slots, bar, unit = c.get("inventory_slots"), c.get("inventory_bar"), c.get("unit")
    if (type(slots) is not int or slots <= 0
            or type(bar) is not int or not 1 <= bar <= slots + 1
            or type(unit) is not int or unit <= 0):
        return "unverified"
    network = _network_read(client, surface, force, item, _key(chest)[1])
    if network is None or network.get("unit") != unit:
        return "unverified"
    if type(network.get("network_id")) is not int or network["network_id"] <= 0:
        return "no_network"
    stack = network.get("stack_size")
    if type(stack) is not int or stack <= 0:
        return "unverified"
    try:
        requests = live_base.logistic_request_total(client, surface, force, item)
    except (ValueError, live_base.TelemetryError):
        return "unverified"
    if type(requests) is not int or requests < 0:
        return "unverified"
    reserved = _reserved_stock(active_material_ledger(), surface, force, bridge, item)
    if reserved is None:
        return "unverified"
    need = max(math.ceil(slots / 2), math.ceil((reserved + requests) / stack))
    target = min(slots + 1, need + 1)
    if bar <= target:
        return "matched" if bar == target else "tighter_existing"
    if not supports_guarded_configuration(client, "container_configuration_preconditions"):
        return "unsupported"
    name = f"foundation_provider_buffer_{item}"
    plan = {"surface": surface, "force": force, "phases": [{"name": name, "actions": [{
        "action_type": "configure_entity", "entity": PROVIDER, "position": dict(chest["position"]),
        "inventory_limit": {"name": item, "count": need * stack, "minimum_stacks_by_group": dict(_GROUPS)},
        "configuration_preconditions": {"unit_number": unit},
    }]}]}
    validate_build_plan(plan)
    _submit(client, bridge, surface, plan, name, emit, max_retries=0)
    try:
        after = _rows(client, surface, force, probe).get(_key(chest))
    except (ValueError, live_base.TelemetryError):
        emit(f"{name}: readback mismatch")
        return "readback_mismatch"
    if not _has_reads(after, "inventory_bar") or after.get("unit") != unit or after.get("inventory_bar") != target:
        emit(f"{name}: readback mismatch")
        return "readback_mismatch"
    emit(f"{name}: provider bar {bar} -> {target} of {slots}")
    return "configured"
