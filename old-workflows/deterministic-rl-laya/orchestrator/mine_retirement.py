# Path: orchestrator/mine_retirement.py
# Purpose: Recover legacy chests and inserters from qualified low-reserve mines.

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
from orchestrator.session_config import (
    effective_game_speed,
    is_fast_execution,
    scaled_poll_seconds,
    scaled_wait_seconds,
)
from orchestrator import live_base, retirement_storage
from tools.rcon_client import RconClient

Point = tuple[float, float]

_ENTITY_NAMES = {
    "transport-belt", "fast-transport-belt",
    "express-transport-belt", "inserter", "fast-inserter", "bulk-inserter",
    "stack-inserter", "steel-chest", "passive-provider-chest",
    "medium-electric-pole", "substation",
}

# Belts and poles often form shared corridors between mines and refineries.
# They are infrastructure, not mine-owned teardown targets. Removing them
# during retirement can disconnect a still-live neighbouring resource line.
# The accepted-plan journal records claimed tiles, including unbuilt growth
# pads. Neither those claims nor a live layout match identify who built a drill.
_RETIRABLE_ENTITY_NAMES = {
    "inserter", "fast-inserter", "bulk-inserter",
    "stack-inserter", "steel-chest", "passive-provider-chest",
}


def _candidate_positions(mine: ResourceMine) -> tuple[Point, ...]:
    """Candidate positions for the legacy mine's non-drill components."""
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
    positions = "{" + ",".join(f"{{{x},{y}}}" for x, y in _candidate_positions(mine)) + "}"
    allowed_names = _ENTITY_NAMES if entity_names is None else entity_names
    allowed = "{" + ",".join(
        live_base.lua_string(name) for name in sorted(allowed_names)
    ) + "}"
    lua = (
        f"local s=game.surfaces[{live_base.lua_string(surface)}];"
        f"local f=game.forces[{live_base.lua_string(force)}];local out={{}};"
        f"local allowed={allowed};for _,p in ipairs({positions}) do for _,e in pairs("
        "s.find_entities_filtered{position=p,radius=0.2,force=f,name=allowed}) do "
        "if e.position.x==p[1] and e.position.y==p[2] then "
        "local marked=e.to_be_deconstructed();"
        "out[#out+1]=e.name..','..p[1]..','..p[2]..','..(marked and '1' or '0') "
        "end end end;"
        "rcon.print(table.concat(out,';'))"
    )
    raw = live_base.run_silent_command(client, lua).strip()
    if not raw:
        return []
    entities = []
    for record in raw.split(";"):
        fields = record.strip().split(",")
        if len(fields) != 4 or fields[0] not in allowed_names or fields[3] not in {"0", "1"}:
            raise RuntimeError(
                "managed mine survey returned malformed RCON data: "
                + record.strip()[:120]
            )
        name, x, y, marked = fields
        try:
            position = {"x": float(x), "y": float(y)}
        except ValueError as error:
            raise RuntimeError(
                "managed mine survey returned invalid coordinates: "
                + record.strip()[:120]
            ) from error
        entities.append({"name": name, "position": position, "marked": marked == "1"})
    return entities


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
    excluded_drill_positions: tuple[Point, ...] = (),
) -> int:
    """Return the number of qualified mines whose teardown targets are verified gone."""
    retired = 0
    mines = (
        find_resource_mines(client, surface, force, resource, near, excluded_drill_positions)
        if excluded_drill_positions
        else find_resource_mines(client, surface, force, resource, near)
    )
    for mine in mines:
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
        unordered = [entity for entity in entities if not entity["marked"]]
        from orchestrator import session_semantics
        if unordered and (retirement_storage.enabled() or session_semantics.uses_main_behavior("storage_proven_teardown")):
            # Chests full of ore would otherwise send every bot to a full
            # storage. Operation-session semantics: integrate orders the
            # teardown without this room proof.
            try:
                require_teardown_storage_room(client, surface, force, tuple(
                    (entity["name"], (entity["position"]["x"], entity["position"]["y"]))
                    for entity in entities
                ), f"{resource} mine at {drill}", bridge=bridge, emit=emit)
            except RecoverableRetirementStorageWait as error:
                emit(f"MINE RETIREMENT DEFERRED: {error}")
                continue
        actions = [
            {"action": "deconstruct_entity", "name": entity["name"],
             "position": entity["position"], "block": "managed_mine"}
            for entity in unordered
        ]
        if actions:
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
            results = report.get("actions", [])
            if len(results) != len(actions) or any(
                result.get("status") != "success" for result in results
            ):
                raise RuntimeError(f"Mine retirement did not confirm all {len(actions)} deconstruction orders")
            emit(
                f"MINE RETIREMENT: {resource} patch at {drill} has {remaining:,} left; "
                f"ordered bot deconstruction of {len(actions)} managed mine entities"
            )
        targets = {
            (entity["position"]["x"], entity["position"]["y"]): entity["name"]
            for entity in entities
        }
        effective_timeout = (
            scaled_wait_seconds(timeout, min_seconds=2.0)
            if is_fast_execution() or effective_game_speed() > 1.0
            else timeout
        )
        effective_poll = scaled_poll_seconds(2.0)
        deadline = time.monotonic() + effective_timeout
        while True:
            signatures = live_base.entity_signatures_at(client, surface, force, tuple(targets))
            if all(
                signatures.get(position, {}).get("name", name) != name
                for position, name in targets.items()
            ):
                break
            if time.monotonic() >= deadline:
                raise RuntimeError(
                    f"Timed out waiting for construction bots to retire {resource} mine at {drill}"
                )
            time.sleep(effective_poll)
        emit(f"MINE RETIREMENT: verified {len(targets)} managed entities gone at {drill}")
        retired += 1
    return retired
