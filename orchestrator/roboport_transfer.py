# Path: orchestrator/roboport_transfer.py | Purpose: Resume the same powered replacement and recover an obstructing port via bots.
from __future__ import annotations

import json
from datetime import datetime, timezone

from orchestrator import live_base
from orchestrator.configuration_preconditions import supports_guarded_configuration
from orchestrator.game_bridge import load_json
from orchestrator.operation_invocations import acknowledged_layout
from orchestrator.recoverable_retirement import require_teardown_storage_room
from orchestrator.work_state import WorkStateSignal


def wait(reason):
    raise WorkStateSignal(f"Service port relocation waits for {reason}", code="roboport_transfer_wait",
                          state="constructing", classification="intended_difficulty", details={"reason": reason})


def _unit(client, point):
    pos = live_base.lua_string(json.dumps(point, allow_nan=False))
    lua = (f"local p=helpers.json_to_table({pos}) local s=game.surfaces.nauvis "
           "local e=s.find_entity('roboport',p) "
           "if not e or e.force~=game.forces.player or e.position.x~=p[1] or e.position.y~=p[2] "
           "or e.to_be_deconstructed() then rcon.print('wait') return end rcon.print(e.unit_number)")
    value = live_base.run_silent_command(client, lua).strip()
    if not value.isdigit() or int(value) <= 0:
        wait("installed unmarked port")
    return int(value)


def resume(client, bridge, surface, force, old):
    invocations = getattr(bridge, "operation_invocations", None)
    if ((surface, force) != ("nauvis", "player") or not invocations or not invocations.capturing_submissions
            or invocations.episode_id != bridge.episode_id or not supports_guarded_configuration(client, "roboport_transfer")):
        wait("guarded executor and episode")
    source = _unit(client, old)
    phase = f"relocate_smelter_roboport_{source}"
    sites = set()
    for entry in invocations.returned_plans(phase_prefixes=(phase,)):
        plan = entry["plan"]
        if not any(p["name"] == phase for p in plan["phases"]):
            continue
        if (plan.get("surface"), plan.get("force")) != (surface, force) or len(plan["phases"]) != 1:
            wait("matching placement scope")
        if not acknowledged_layout(entry.get("report")):
            continue
        actions = plan["phases"][0]["actions"]
        if len(actions) != 1 or actions[0]["entity"] != "roboport" or actions[0]["action_type"] != "place_ghost":
            wait("exact replacement receipt")
        p = actions[0]["position"]
        sites.add((p["x"], p["y"]))
    if len(sites) > 1:
        wait("unambiguous replacement")
    return source, phase, next(iter(sites), None)


def retire(client, bridge, old, source, replacement, emit):
    receiver = _unit(client, replacement)
    require_teardown_storage_room(client, "nauvis", "player", (("roboport", old),),
                                  "service port", bridge=bridge, emit=emit)
    block = "retire_obstructing_roboport"
    authorization = {
        "approved_actions": ["apply_deconstruction"], "denied_actions": [],
        "scope_limits": {"max_count": 1, "block_filter": [block]},
        "authorization_timestamp": datetime.now(timezone.utc).isoformat(), "authorization_source": "policy",
    }
    action = {"action": "deconstruct_entity", "name": "roboport", "position": dict(zip(("x", "y"), old)),
              "block": block, "transfer": {"source_unit": source, "receiver_unit": receiver,
                                           "position": dict(zip(("x", "y"), replacement))}}
    result = load_json(bridge.execute_deconstruction(authorization, {"actions": [action]},
                                                    surface="nauvis", force="player"))
    rows = result.get("actions", [])
    if len(rows) != 1 or rows[0].get("status") != "success":
        wait(rows[0].get("reason", "readback") if len(rows) == 1 else "readback")
    emit(f"Construction robots retiring empty port {source} after handoff to {receiver}")
    wait("physical removal")
