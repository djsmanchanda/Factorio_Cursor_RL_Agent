# Path: orchestrator/recoverable_retirement.py
# Purpose: Retire exact planner-owned entities through construction bots so their items are recovered.

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime, timezone

from orchestrator import live_base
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
    targets: tuple[tuple[str, Point], ...], label: str,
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
    if require_empty_provider or session_semantics.uses_main_behavior("storage_proven_teardown"):
        # Even after its contents drain, the provider itself needs a return slot.
        require_teardown_storage_room(client, surface, force, tuple(
            (action["entity"], (float(action["position"]["x"]), float(action["position"]["y"])))
            for action in matching
        ), label)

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
