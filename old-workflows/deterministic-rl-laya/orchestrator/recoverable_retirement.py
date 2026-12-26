# Path: orchestrator/recoverable_retirement.py
# Purpose: Retire exact planner-owned entities through construction bots so their items are recovered.

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from datetime import datetime, timezone

from orchestrator import live_base, retirement_storage
from orchestrator.game_bridge import GameBridge, load_json
from orchestrator.session_config import (
    is_fast_execution,
    scaled_poll_seconds,
    scaled_wait_seconds,
)
from orchestrator.work_state import WorkStateSignal
from tools.rcon_client import RconClient, RconError

Point = tuple[float, float]


class RecoverableRetirementError(RuntimeError):
    """An exact owned teardown could not be completed through construction bots."""


class RecoverableRetirementPending(RecoverableRetirementError):
    """Recovery must resume when bots, draining stock, or readback progresses.

    The exact targets and any existing orders remain available on retry.
    """


class RecoverableRetirementStorageWait(RecoverableRetirementPending, WorkStateSignal):
    """Nothing was ordered: logistic storage cannot take what the bots would carry.

    Ordering anyway is how every construction bot ended up hovering with cargo
    over a full storage network. This is a typed supply wait, never a bug.
    """

    def __init__(self, message: str, *, needed: int, free: int) -> None:
        WorkStateSignal.__init__(
            self, message, code="teardown_storage_wait",
            classification="intended_difficulty", state="supply_wait",
            details={"stacks_needed": needed, "empty_storage_stacks": free},
        )


def require_teardown_storage_room(
    client: RconClient, surface: str, force: str,
    targets: tuple[tuple[str, Point], ...], label: str, *, bridge=None, emit=None,
) -> None:
    """Refuse to order a bot teardown whose cargo has nowhere to go.

    Unknown coverage fails closed: a missing survey is no proof that bots can
    return their recovered items. Clients without RCON (dry harnesses) skip
    the probe because they cannot order bots either.
    """
    if not targets or not callable(getattr(client, "command", None)):
        return
    room = live_base.teardown_storage_room(client, surface, force, targets)
    if room is None:
        raise RecoverableRetirementStorageWait(
            f"{label} waits for a covering logistic network with proven storage room",
            needed=1, free=0,
        )
    if room[1] < room[0]:
        if bridge is not None and emit is not None:
            retirement_storage.stage_storage(client, bridge, surface, force, targets[0][1], emit)
        raise RecoverableRetirementStorageWait(
            f"{label} waits for logistic storage: {room[0]} stack(s) to recover, "
            f"{room[1]} empty storage stack(s)", needed=room[0], free=room[1],
        )


def _remove_actions(plan: dict) -> tuple[dict, ...]:
    actions = tuple(
        action
        for phase in plan.get("phases", ())
        for action in phase.get("actions", ())
    )
    if not actions or any(
        action.get("action_type") != "remove_entity" for action in actions
    ):
        raise RecoverableRetirementError(
            "Recoverable retirement requires a non-empty removal-only plan"
        )
    return actions


def observe_retirement_targets(
    client: RconClient, surface: str, force: str, plans: Mapping[str, dict],
) -> dict:
    """Sample exact pending removals and provider logistics in one read-only tick."""
    if not plans:
        return {}
    targets = {
        recipe: [{"name": action["entity"], "x": action["position"]["x"], "y": action["position"]["y"]}
                 for action in _remove_actions(plan)]
        for recipe, plan in plans.items()
    }
    payload = live_base.lua_string(json.dumps(targets, allow_nan=False, separators=(",", ":")))
    lua = (
        f"local s=game.surfaces[{live_base.lua_string(surface)}];"
        f"local f=game.forces[{live_base.lua_string(force)}];"
        "if not s or not f then return end;"
        f"local plans=helpers.json_to_table({payload});"
        "local result={tick=game.tick,targets={}};"
        "for recipe,targets in pairs(plans) do local rows={};result.targets[recipe]=rows;"
        "for _,t in ipairs(targets) do local p={x=t.x,y=t.y};local e=nil;local ghost=nil;"
        "for _,a in pairs(s.find_entities_filtered{position=p,radius=0.4,force=f}) do "
        "if a.position.x==p.x and a.position.y==p.y then "
        "if a.type=='entity-ghost' then ghost=a "
        "elseif a.type~='character' and a.type~='logistic-robot' and "
        "a.type~='construction-robot' and a.type~='combat-robot' then e=a;break end end end;"
        "local row={observed=e and e.name or (ghost and 'entity-ghost' or 'NONE')};"
        "rows[#rows+1]=row;"
        "if e and e.name==t.name and t.name=='passive-provider-chest' then "
        "row.ordered=e.to_be_deconstructed();"
        "local inv=e.get_inventory(defines.inventory.chest);"
        "if inv and inv.valid then local stock={};"
        "for _,it in pairs(inv.get_contents()) do stock[it.name]=(stock[it.name] or 0)+it.count end;"
        "row.stock=stock end;"
        "local net=e.logistic_network;row.network_id=net and tostring(net.network_id) or false;"
        "if net then row.logistic_robots=net.all_logistic_robots;"
        "local lp=e.get_logistic_point(defines.logistic_member_index.logistic_container);"
        "local targeted=lp and lp.targeted_items_pickup;"
        "if targeted then local pickups={};"
        "for _,it in pairs(targeted) do pickups[it.name]=(pickups[it.name] or 0)+it.count end;"
        "row.targeted_pickups=pickups end end end end end;"
        "rcon.print(helpers.table_to_json(result))"
    )
    try:
        sample = json.loads(live_base.run_silent_command(client, lua))
    except (OSError, RconError, ValueError):
        return {}
    if not isinstance(sample, dict) or type(sample.get("tick")) is not int:
        return {}
    observations = sample.get("targets")
    if not isinstance(observations, dict):
        return {}
    facts = {}
    for recipe, expected in targets.items():
        rows = observations.get(recipe)
        if not isinstance(rows, list) or len(rows) != len(expected) or any(
            not isinstance(row, dict) or not isinstance(row.get("observed"), str) for row in rows
        ):
            continue
        provider = None
        machinery_remaining = 0
        conflict = False
        for target, row in zip(expected, rows, strict=True):
            observed = row["observed"]
            conflict |= observed not in ("NONE", target["name"])
            if target["name"] != "passive-provider-chest":
                machinery_remaining += observed == target["name"]
                continue
            stock = _observed_item_counts(row.get("stock"))
            if observed == "NONE":
                status = "absent"
            elif observed != target["name"] or type(row.get("ordered")) is not bool:
                status = "unknown"
            elif row["ordered"]:
                status = "ordered"
            elif stock is None:
                status = "unknown"
            else:
                status = "stocked" if stock else "empty"
            network = row.get("network_id")
            robots = row.get("logistic_robots")
            provider = {"position": [target["x"], target["y"]], "status": status, "stock": stock,
                        "network_id": network if isinstance(network, str) else None,
                        "logistic_coverage": (bool(network) if isinstance(network, str) or network is False else None),
                        "logistic_robots": robots if type(robots) is int and robots >= 0 else None,
                        "targeted_pickups": _observed_item_counts(row.get("targeted_pickups"))}
        phase = "targets_absent"
        if conflict:
            phase = "target_conflict"
        elif machinery_remaining:
            phase = "machinery_pending"
        elif provider is not None and provider["status"] != "absent":
            phase = "provider_" + provider["status"]
        facts[recipe] = {"source_tick": sample["tick"], "phase": phase,
                         "machinery_remaining": machinery_remaining, "provider": provider}
    return facts


def _observed_item_counts(raw: object) -> dict[str, int] | None:
    if raw == []:  # Factorio may encode an empty Lua table as an array.
        return {}
    if isinstance(raw, dict) and all(isinstance(k, str) and type(v) is int and v > 0 for k, v in raw.items()):
        return raw
    return None


def _matching_actions(
    client: RconClient,
    surface: str,
    force: str,
    actions: tuple[dict, ...],
) -> tuple[dict, ...]:
    positions = tuple(
        (float(action["position"]["x"]), float(action["position"]["y"]))
        for action in actions
    )
    try:
        signatures = live_base.entity_signatures_at(client, surface, force, positions)
    except (OSError, RconError, live_base.TelemetryError, ValueError) as error:
        raise RecoverableRetirementPending("Exact retirement readback is unavailable") from error
    matching: list[dict] = []
    for action, position in zip(actions, positions, strict=True):
        observed = signatures.get(position, {}).get("name")
        if not observed:
            raise RecoverableRetirementPending(f"Exact retirement readback is missing at {position}")
        if observed == action["entity"]:
            matching.append(action)
        elif observed != "NONE":
            raise RecoverableRetirementError(
                f"Retirement target at {position} is {observed}, expected "
                f"planner-owned {action['entity']}"
            )
    return tuple(matching)


def retire_entities_via_bots(
    client: RconClient,
    bridge: GameBridge,
    surface: str,
    force: str,
    plan: dict,
    label: str,
    emit: Callable[[str], None],
    *,
    timeout: float = 120.0,
    poll_seconds: float = 2.0,
    await_completion: bool = True,
    wait_for_provider_drain: bool = False,
    require_storage_room: bool = False,
) -> int:
    """Order exact removals, with an optional wait for bot recovery."""
    actions = _remove_actions(plan)
    providers = tuple(
        action for action in actions
        if wait_for_provider_drain and action["entity"] == "passive-provider-chest"
    )
    machinery = tuple(action for action in actions if action not in providers)
    removed = _retire_actions_via_bots(
        client, bridge, surface, force, machinery, label, emit,
        timeout, poll_seconds, await_completion,
        require_storage_room=require_storage_room,
    )
    # The upstream inserters must be absent before the provider can drain.
    for provider in providers:
        removed += _retire_actions_via_bots(
            client, bridge, surface, force, (provider,), label, emit,
            timeout, poll_seconds, await_completion, require_empty_provider=True,
        )
    return removed


def _retire_actions_via_bots(
    client: RconClient, bridge: GameBridge, surface: str, force: str,
    actions: tuple[dict, ...], label: str, emit: Callable[[str], None],
    timeout: float, poll_seconds: float, await_completion: bool,
    *, require_empty_provider: bool = False,
    require_storage_room: bool = False,
) -> int:
    from orchestrator import session_semantics
    if not actions:
        return 0
    matching = _matching_actions(client, surface, force, actions)
    if not matching:
        return 0
    if require_empty_provider:
        position = (float(matching[0]["position"]["x"]), float(matching[0]["position"]["y"]))
        try:
            state = live_base.passive_provider_retirement_state(client, surface, force, position)
        except (OSError, RconError, live_base.TelemetryError) as error:
            raise RecoverableRetirementPending(f"{label} provider readback is unavailable") from error
        if state == "stocked":
            raise RecoverableRetirementPending(f"{label} provider at {position} is still draining")
        if state == "ordered":
            raise RecoverableRetirementPending(f"Construction bots are recovering {label} provider at {position}")
        if state != "empty":
            raise RecoverableRetirementPending(f"{label} provider readback is unknown at {position}")
    if (require_storage_room or require_empty_provider or retirement_storage.enabled()
            or session_semantics.uses_main_behavior("storage_proven_teardown")):
        require_teardown_storage_room(client, surface, force, tuple(
            (action["entity"], (float(action["position"]["x"]), float(action["position"]["y"])))
            for action in matching
        ), label, bridge=bridge, emit=emit)

    block = f"recoverable_{label}"
    deconstruction_actions = [
        {
            "action": "deconstruct_entity",
            "name": action["entity"],
            "position": {
                "x": float(action["position"]["x"]),
                "y": float(action["position"]["y"]),
            },
            "block": block,
        }
        for action in matching
    ]
    authorization = {
        "approved_actions": ["apply_deconstruction"],
        "denied_actions": [],
        "scope_limits": {
            "max_count": len(deconstruction_actions),
            "block_filter": [block],
        },
        "authorization_timestamp": datetime.now(timezone.utc).isoformat(),
        "authorization_source": "policy",
    }
    report = load_json(bridge.execute_deconstruction(
        authorization, {"actions": deconstruction_actions},
        surface=surface, force=force,
    ))
    emit(
        f"RECOVERABLE RETIREMENT: {label} ordered {len(matching)} exact "
        "entity deconstruction(s); waiting for construction bots"
    )

    failed_orders = tuple(
        action for action in report.get("actions", ())
        if action.get("status") != "success"
    )
    if failed_orders:
        remaining = _matching_actions(client, surface, force, matching)
        if remaining:
            raise RecoverableRetirementError(
                f"Bot deconstruction rejected {len(failed_orders)} {label} "
                f"order(s); {len(remaining)} exact entity(s) remain"
            )
        return len(matching)

    if not await_completion or is_fast_execution():
        remaining = _matching_actions(client, surface, force, matching)
        if not remaining:
            return len(matching)
        raise RecoverableRetirementPending(
            f"Construction bots are recovering {label}; "
            f"{len(remaining)} exact entity(s) remain"
        )

    effective_timeout = scaled_wait_seconds(timeout)
    effective_poll = scaled_poll_seconds(poll_seconds)
    deadline = time.monotonic() + effective_timeout
    while True:
        remaining = _matching_actions(client, surface, force, matching)
        if not remaining:
            return len(matching)
        if time.monotonic() >= deadline:
            raise RecoverableRetirementPending(
                f"Timed out waiting for construction bots to recover {label}; "
                f"{len(remaining)} exact entity(s) remain"
            )
        time.sleep(effective_poll)
