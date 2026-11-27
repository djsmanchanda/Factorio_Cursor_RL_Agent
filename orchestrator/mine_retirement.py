# Path: orchestrator/mine_retirement.py
# Purpose: Retire depleted planner-managed mines and release their exact footprint for reuse.

from __future__ import annotations

import math
import time
from collections.abc import Callable
from datetime import datetime, timezone

from orchestrator.extraction_state import ResourceMine, find_resource_mines
from orchestrator.game_bridge import GameBridge, load_json
from orchestrator.recoverable_retirement import (
    RecoverableRetirementStorageWait, require_teardown_storage_room,
)
from orchestrator.resource_patches import RETIRE_ACTIVE_PATCH_RESOURCE, nearest_patch
from orchestrator import live_base
from tools.rcon_client import RconClient

Point = tuple[float, float]

_ENTITY_NAMES = {
    "electric-mining-drill", "transport-belt", "fast-transport-belt",
    "express-transport-belt", "inserter", "fast-inserter", "bulk-inserter",
    "stack-inserter", "steel-chest", "passive-provider-chest",
    "medium-electric-pole", "substation",
}

# Belts and poles often form shared corridors between mines and refineries.
# They are infrastructure, not mine-owned teardown targets. Removing them
# during retirement can disconnect a still-live neighbouring resource line.
_RETIRABLE_ENTITY_NAMES = {
    "electric-mining-drill", "inserter", "fast-inserter", "bulk-inserter",
    "stack-inserter", "steel-chest", "passive-provider-chest",
}


def _candidate_positions(mine: ResourceMine) -> tuple[Point, ...]:
    """Exact positions belonging to the deterministic paired-mine geometry."""
    cx, belt_y = mine.output
    step = mine.expansion_step
    columns = max(mine.drill_count, mine.row_capacity)
    first_x = cx + 4 * step
    last_belt_x = cx + step * (6 + 3 * (columns - 1))
    belt_steps = round(abs(last_belt_x - (cx + 2 * step)))
    points = {
        mine.output,
        (cx + step, belt_y),
        *((cx + step * (2 + offset), belt_y) for offset in range(belt_steps + 1)),
    }
    for index in range(columns):
        x = cx + step * (4 + 3 * index)
        points.update({
            (x, belt_y - 2), (x, belt_y + 2),
            (x, belt_y - 4), (x, belt_y + 4),
        })
    if step == 1:
        anchor_x = first_x - 2
        for x in range(round(anchor_x), round(first_x + 3 * columns), 7):
            points.update({(float(x), belt_y - 4), (float(x), belt_y + 2)})
        points.update({
            (anchor_x - 4, belt_y - 4),
            (anchor_x - 4, belt_y + 2),
            (cx + step, belt_y + 2),
        })
    return tuple(sorted(points))


def _managed_entities(
    client: RconClient, surface: str, force: str, mine: ResourceMine,
    entity_names: set[str] | None = None,
) -> list[dict]:
    positions = _candidate_positions(mine)
    lua_positions = "{" + ",".join(
        "{" + str(x) + "," + str(y) + "}" for x, y in positions
    ) + "}"
    allowed_names = _ENTITY_NAMES if entity_names is None else entity_names
    allowed = "{" + ",".join(
        "['" + name + "']=true" for name in allowed_names
    ) + "}"
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local allowed=" + allowed + ";local out={};local seen={};"
        "for _,p in ipairs(" + lua_positions + ") do for _,e in pairs("
        "s.find_entities_filtered{position=p,radius=0.2,force=f}) do "
        "local name=e.type=='entity-ghost' and e.ghost_name or e.name;"
        "local key=name..':'..e.position.x..':'..e.position.y;"
        "if allowed[name] and not seen[key] then seen[key]=true;"
        "out[#out+1]=name..','..e.position.x..','..e.position.y end end end;"
        "rcon.print(table.concat(out,';'))"
    )
    raw = live_base.run_silent_command(client, lua).strip()
    if not raw:
        return []
    entities = []
    for record in raw.split(";"):
        fields = record.strip().split(",")
        if len(fields) != 3:
            raise RuntimeError(
                "managed mine survey returned malformed RCON data: "
                + record.strip()[:120]
            )
        name, x, y = fields
        try:
            position = {"x": float(x), "y": float(y)}
        except ValueError as error:
            raise RuntimeError(
                "managed mine survey returned invalid coordinates: "
                + record.strip()[:120]
            ) from error
        entities.append({"name": name, "position": position})
    return entities


def _depleted_drills(
    client: RconClient, surface: str, force: str,
) -> list[dict]:
    """Built electric mining drills with no remaining ore in their 5x5 mining area.

    Checks ``d.mining_target == nil`` plus an empty 5x5 resource query rather
    than ``d.status == no_minable_resources`` alone, because Factorio gives
    ``no_power`` precedence over ``no_minable_resources`` on unpowered empty drills.
    """
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local out={};"
        "for _,d in pairs(s.find_entities_filtered{name='electric-mining-drill',force=f}) do "
        "if d.valid and not d.to_be_deconstructed() and d.mining_target==nil then "
        "local p=d.position;"
        "if #s.find_entities_filtered{type='resource',"
        "area={{p.x-2.5,p.y-2.5},{p.x+2.5,p.y+2.5}},limit=1}==0 then "
        "out[#out+1]=p.x..','..p.y end end end;"
        "rcon.print(table.concat(out,';'))"
    )
    raw = live_base.run_silent_command(client, lua).strip()
    if not raw:
        return []
    drills: list[dict] = []
    for record in raw.split(";"):
        fields = record.strip().split(",")
        if len(fields) != 2:
            raise RuntimeError(
                "depleted drill survey returned malformed RCON data: "
                + record.strip()[:120]
            )
        try:
            x, y = float(fields[0]), float(fields[1])
        except ValueError as error:
            raise RuntimeError(
                "depleted drill survey returned invalid coordinates: "
                + record.strip()[:120]
            ) from error
        drills.append({"name": "electric-mining-drill", "position": {"x": x, "y": y}})
    return drills


def reclaim_depleted_drills(
    client: RconClient,
    bridge: GameBridge,
    surface: str,
    force: str,
    emit: Callable[[str], None],
    *,
    wait: bool = False,
    timeout: float = 60.0,
) -> int:
    """Order bot reclamation of individual ore-empty drills without touching shared belts or poles.

    Targets only built ``electric-mining-drill`` entities reporting
    ``no_minable_resources`` with no resource tiles in their 5x5 mining area
    (excluding drills already marked for deconstruction).  Because planners
    reject ore-empty drill tiles, reclaiming edge drills or empty-mine drills
    cannot oscillate with rebuilds and returns drills to logistic storage.
    """
    entities = _depleted_drills(client, surface, force)
    if not entities:
        return 0
    from orchestrator import session_semantics
    if session_semantics.uses_main_behavior("storage_proven_teardown"):
        try:
            require_teardown_storage_room(client, surface, force, tuple(
                (entity["name"], entity["position"]["x"], entity["position"]["y"])
                for entity in entities
            ), f"{len(entities)} depleted mining drill(s)")
        except RecoverableRetirementStorageWait as error:
            emit(f"DEPLETED DRILL RECLAMATION DEFERRED: {error}")
            return 0
    actions = [
        {"action": "deconstruct_entity", **entity, "block": "depleted_drill"}
        for entity in entities
    ]
    authorization = {
        "approved_actions": ["apply_deconstruction"],
        "denied_actions": [],
        "scope_limits": {
            "max_count": len(actions),
            "block_filter": ["depleted_drill"],
        },
        "authorization_timestamp": datetime.now(timezone.utc).isoformat(),
        "authorization_source": "policy",
    }
    report = load_json(bridge.execute_deconstruction(
        authorization, {"actions": actions}, surface=surface, force=force,
    ))
    failed = [
        action for action in report.get("actions", [])
        if action.get("status") != "success"
    ]
    if failed:
        raise RuntimeError(f"Depleted drill reclamation rejected {len(failed)} drill(s)")
    emit(
        f"DEPLETED DRILL RECLAMATION: ordered bot deconstruction of {len(actions)} "
        f"ore-empty electric-mining-drill(s)"
    )
    if wait:
        deadline = time.monotonic() + timeout
        targets = {(e["position"]["x"], e["position"]["y"]) for e in entities}
        while True:
            sigs = live_base.entity_signatures_at(client, surface, force, sorted(targets))
            if not any(sigs.get(p, {}).get("name") == "electric-mining-drill" for p in targets):
                break
            if time.monotonic() >= deadline:
                raise RuntimeError(
                    f"Timed out waiting for construction bots to reclaim {len(targets)} depleted drill(s)"
                )
            time.sleep(2.0)
    return len(actions)


def retire_depleted_mines(
    client: RconClient,
    bridge: GameBridge,
    surface: str,
    force: str,
    resource: str,
    near: Point,
    emit: Callable[[str], None],
    *,
    timeout: float = 120.0,
) -> int:
    """Order and await bounded teardown of managed mines below the reserve floor."""
    retired = 0
    for mine in find_resource_mines(client, surface, force, resource, near):
        if mine.pending:
            continue
        drill = (mine.output[0] + 4 * mine.expansion_step, mine.shared_belt_y - 2)
        patch = nearest_patch(client, surface, resource, drill)
        remaining = patch.amount if patch is not None and math.dist(patch.nearest, drill) <= 4 else 0
        if remaining >= RETIRE_ACTIVE_PATCH_RESOURCE:
            continue
        entities = _managed_entities(
            client, surface, force, mine, _RETIRABLE_ENTITY_NAMES,
        )
        if not entities:
            continue
        from orchestrator import session_semantics
        if session_semantics.uses_main_behavior("storage_proven_teardown"):
            # Chests full of ore would otherwise send every bot to a full
            # storage. Operation-session semantics: integrate orders the
            # teardown without this room proof.
            try:
                require_teardown_storage_room(client, surface, force, tuple(
                    (entity["name"], (entity["position"]["x"]), (entity["position"]["y"]))
                    for entity in entities
                ), f"{resource} mine at {drill}")
            except RecoverableRetirementStorageWait as error:
                emit(f"MINE RETIREMENT DEFERRED: {error}")
                continue
        actions = [
            {"action": "deconstruct_entity", **entity, "block": "managed_mine"}
            for entity in entities
        ]
        authorization = {
            "approved_actions": ["apply_deconstruction"],
            "denied_actions": [],
            "scope_limits": {
                "max_count": len(actions),
                "block_filter": ["managed_mine"],
            },
            "authorization_timestamp": datetime.now(timezone.utc).isoformat(),
            "authorization_source": "policy",
        }
        report = load_json(bridge.execute_deconstruction(
            authorization, {"actions": actions}, surface=surface, force=force,
        ))
        failed = [
            action for action in report.get("actions", [])
            if action.get("status") != "success"
        ]
        if failed:
            raise RuntimeError(f"Mine retirement rejected {len(failed)} managed entities")
        emit(
            f"MINE RETIREMENT: {resource} patch at {drill} has {remaining:,} left; "
            f"deconstructing {len(actions)} managed mine entities"
        )
        deadline = time.monotonic() + timeout
        while _managed_entities(
            client, surface, force, mine, _RETIRABLE_ENTITY_NAMES,
        ):
            if time.monotonic() >= deadline:
                raise RuntimeError(
                    f"Timed out waiting for construction bots to retire {resource} mine at {drill}"
                )
            time.sleep(2.0)
        retired += 1
    reclaim_depleted_drills(client, bridge, surface, force, emit)
    return retired
