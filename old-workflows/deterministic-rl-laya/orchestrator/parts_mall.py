# Path: orchestrator/parts_mall.py
# Purpose: Turn construction-material shortages into persistent mall stock demands.

from __future__ import annotations

import time
from collections.abc import Callable, Mapping

from orchestrator import live_base
from orchestrator.session_config import scaled_poll_seconds, scaled_wait_seconds
from orchestrator.work_state import WorkStateSignal
from tools.rcon_client import RconClient


# Opening stock, before anything is known about what the mission will cost.
#
# The belt figure is sized from a REAL connection, not from a round number: the
# observed mine at (12.5,-3.5) feeding a refinery at (-34,-26) is about seventy
# tiles on its own, and a conversion stage bridges one route per ingredient on
# top of its own line. 50 was under a third of a single link, so the first
# bridge failed, raised the target through MaterialShortage, and cost a pass
# doing it -- every time. User report, 2026-08-02: "just to connect two
# different spots sometimes 200+ belts are required".
#
# Undergrounds are placed in pairs wherever a route meets an obstacle, and a
# long cross-base run meets several.
STARTER_MALL_TARGETS = (
    ("transport-belt", 200),
    ("underground-belt", 20),
    ("inserter", 20),
    ("assembling-machine-1", 6),
)
# Generation stock is demand-driven only after advanced-circuit output proves
# the mission-critical oil and electronics ladder is already operating.
_MACHINE_STOCK_TARGETS = {
    "assembling-machine-2": 6,
    "chemical-plant": 4,
}

# Electric furnaces are deliberately demand-driven. Their own recipe consumes
# steel, stone-brick, and advanced circuits, so keeping them as a background
# reserve creates a circular bootstrap demand before coal and oil are running.
# Once a real construction shortage requests one, ensure_produced resolves the
# prerequisite chain normally.

_OIL_STOCK_TARGETS = {
    "oil-refinery": 2,
    "pumpjack": 2,
    "offshore-pump": 2,
}


def mission_mall_targets(
    goals: tuple[str, ...], recipes: Mapping[str, Mapping],
) -> dict[str, int]:
    """Small construction stock needed before a complete mission starts."""
    targets = dict(STARTER_MALL_TARGETS)
    visited: set[str] = set()

    def visit(item: str) -> None:
        if item in visited:
            return
        visited.add(item)
        spec = recipes.get(item)
        if spec is None:
            return
        machine = spec.get("machine")
        if machine in _MACHINE_STOCK_TARGETS:
            targets[machine] = max(
                targets.get(machine, 0), _MACHINE_STOCK_TARGETS[machine],
            )
        if item in {"iron-plate", "copper-plate"}:
            targets["electric-mining-drill"] = max(
                targets.get("electric-mining-drill", 0), 6,
            )
        if machine == "chemical-plant" or spec.get("fluid_ingredients"):
            for equipment, count in _OIL_STOCK_TARGETS.items():
                targets[equipment] = max(targets.get(equipment, 0), count)
        for ingredient in spec.get("ingredients", ()):
            visit(ingredient)

    for goal in goals:
        visit(goal)
    if goals:
        targets["lab"] = 4
    return {item: count for item, count in targets.items() if item in recipes}


class MaterialShortage(WorkStateSignal):
    """A build plan can proceed after the base manufactures more stock."""

    def __init__(
        self, stage: str, required: Mapping[str, int], available: Mapping[str, int],
    ) -> None:
        self.stage = stage
        self.required = dict(required)
        self.available = dict(available)
        detail = ", ".join(
            f"{item}: need {target}, short {target - self.available.get(item, 0)}"
            for item, target in sorted(self.required.items())
        )
        super().__init__(
            f"{stage} needs material the base does not have -- {detail}",
            code="material_shortage",
            classification="intended_difficulty",
            state="supply_wait",
            details={
                "stage": stage, "required": self.required,
                "available": self.available,
            },
        )


def add_demands(targets: dict[str, int], shortage: MaterialShortage) -> None:
    """Keep the largest requested stock target for every mall item."""
    for item, target in shortage.required.items():
        targets[item] = max(targets.get(item, 0), target)


def standing_gate_target(
    demand: int, reserve: int = 0, *, wip_gap: int = 0,
) -> int:
    """The network level one standing mall cell must reach for live demand.

    The cap is the outstanding demand plus the legitimate standing reserve,
    recomputed from what is open now -- not the largest target the cell ever
    saw. That matters because one-off bills are large: the electronic-circuit
    seed once borrowed a cell to make 600 copper cable, and a monotonic floor
    kept the cable cell filling 600 long after the seed was covered. Following
    current demand lets production stop when the useful target is met and
    restart when a new open bill appears.

    ``wip_gap`` is requester-held work-in-progress the logistic network counts
    as present but a construction bill cannot spend. The assembler's logistic
    stock gate only sees network content, so folding the gap into the constant
    makes the gate close when transferable stock -- not requester WIP -- covers
    the demand. Never returns a bare zero: a target below one would refuse the
    cell any craft at all.
    """
    return max(
        1,
        max(0, int(demand)) + max(0, int(reserve)) + max(0, int(wip_gap)),
    )


def wait_for_stock(
    client: RconClient, surface: str, force: str, item: str, target: int,
    emit: Callable[[str], None], *, poll_seconds: float = 5.0,
    report_seconds: float = 30.0, expansion_seconds: float = 60.0,
    on_stalled: Callable[[], bool] | None = None,
    stock_reader: Callable[[], Mapping[str, int]] | None = None,
    max_stalled_attempts: int | None = 1,
) -> bool:
    """Wait for stock; yield after bounded evidence-backed remediation.

    A successful upstream action is work, not proof that this target should
    keep the controller.  Returning after a bounded attempt lets another
    independent material bill run while production catches up; the next survey
    resumes this demand from its existing reservation.
    """
    read_stock = stock_reader or (
        lambda: live_base.available_items(client, surface, force)
    )
    effective_poll = scaled_poll_seconds(poll_seconds)
    effective_report = scaled_wait_seconds(report_seconds, fast_seconds=0.0)
    effective_expansion = scaled_wait_seconds(expansion_seconds, fast_seconds=0.0)
    last_report = 0.0
    next_expansion = time.monotonic() + effective_expansion
    best_have = -1
    stalled_attempts = 0
    while True:
        have = read_stock().get(item, 0)
        if have >= target:
            emit(f"  MALL READY: {item} stock reached {have}/{target}")
            return True
        now = time.monotonic()
        if have > best_have:
            best_have = have
            next_expansion = now + effective_expansion
        if on_stalled is not None and now >= next_expansion:
            emit(
                f"  MALL CAPACITY: {item} made no stock progress for "
                f"{effective_expansion:.0f}s and remains below {target}; "
                "requesting the next upstream expansion phase"
            )
            if not on_stalled():
                return False
            stalled_attempts += 1
            if (
                max_stalled_attempts is not None
                and stalled_attempts >= max_stalled_attempts
            ):
                emit(
                    f"  MALL YIELD: {item} remediation was submitted; "
                    "re-surveying before another stock wait"
                )
                return False
            next_expansion = time.monotonic() + effective_expansion
        if now - last_report >= effective_report:
            emit(f"  MALL WAIT: {item} stock is {have}/{target}; production continues")
            last_report = now
        time.sleep(effective_poll)
