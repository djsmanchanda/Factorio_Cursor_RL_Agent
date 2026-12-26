# Path: tests/support/run_loop.py | Purpose: Drive autonomous_builder.run() passes with every pass step replaced by a recorder, so run-loop ordering contracts are tested by behavior instead of source text.

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, Callable

from orchestrator import autonomous_builder as builder
from orchestrator import controller_budget, material_reservations


class _PassLimitReached(Exception):
    """Raised from the next survey once the requested passes have run."""


class _NoLiveBoundary:
    """Fake RCON/bridge: any unexpected live call fails the test loudly."""

    def __init__(self, *_args, **_kwargs) -> None:
        pass

    def close(self) -> None:
        pass


# Every module-level step run() takes during one pass, with a neutral result:
# work steps report "did not spend the pass" so control falls through to the
# next decision. A callable is invoked with the step's arguments.
_NEUTRAL_STEPS: dict[str, Any] = {
    "validate_builder_target": None,
    "_open_the_run": lambda *_a, **_k: ({}, {}, SimpleNamespace(items={})),
    "_restore_bootstrap_reservations": None,
    "_reconcile_bootstrap_work": None,
    "_refresh_logistic_chest_budget": None,
    "_refresh_owned_standing_gates": None,
    "active_bootstrap_loans": (),
    "_emit_no_progress_verdict_stock": None,
    "_refuse_to_spin": None,
    "_top_up_solar_generation": False,
    "_release_completed_construction_loans": None,
    "_prep_intermediate": False,
    "_promote_mall_after_iron": False,
    "_prep_post_metal_stack_reserves": None,
    "_direct_plate_foundation_ready": True,
    "_prep_plate_foundation": False,
    "_serve_ready_pass": None,
    "_prep_the_belt_cell": False,
    "_prep_steel_district": False,
    "_core_mall_ready": True,
    "_prep_core_mall": False,
    "_upgrade_bootstrap_mall": False,
    "_retrofit_bootstrap_mall_outputs": False,
    "_prep_plate_extraction": False,
    "_emit_iteration_limit_verdict": None,
}
# Survey and bookkeeping steps are not decisions; keep them out of the order.
_UNRECORDED = frozenset({
    "validate_builder_target", "_open_the_run", "_restore_bootstrap_reservations",
    "_reconcile_bootstrap_work", "_refresh_logistic_chest_budget",
    "_refresh_owned_standing_gates", "active_bootstrap_loans",
    "_emit_no_progress_verdict_stock", "_refuse_to_spin",
})


@dataclass
class RunLoopRecord:
    """Decision steps run() took, grouped by controller pass (1-based)."""

    calls: list[tuple[int, str, tuple]] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)
    result: dict | None = None

    def steps(self, pass_number: int) -> list[str]:
        return [name for number, name, _args in self.calls if number == pass_number]

    def plates(self, pass_number: int) -> list[str]:
        """Plates offered to `_prep_plate_extraction` during one pass."""
        return [
            args[4] for number, name, args in self.calls
            if number == pass_number and name == "_prep_plate_extraction"
        ]


def run_passes(
    monkeypatch, passes: int = 1, *, task: object | None = None, **steps: Any,
) -> RunLoopRecord:
    """Run `passes` controller passes of run() with recorded pass steps.

    `task` is what every survey reports as the ready priority task. Keyword
    overrides replace a neutral step result, e.g.
    ``_direct_plate_foundation_ready=False`` or
    ``_prep_plate_extraction=lambda *args: ...``.
    """
    unknown = set(steps) - set(_NEUTRAL_STEPS)
    if unknown:
        raise TypeError(f"not a recorded run() step: {sorted(unknown)}")
    record = RunLoopRecord()
    current_pass = 0

    def survey(*_args, **_kwargs):
        nonlocal current_pass
        if current_pass >= passes:
            raise _PassLimitReached
        current_pass += 1
        return current_pass * builder._GENERATION_CHECK_INTERVAL_TICKS, task

    def recorder(name: str, outcome: Any) -> Callable:
        def step(*args, **kwargs):
            if name not in _UNRECORDED:
                record.calls.append((current_pass, name, args))
            return outcome(*args, **kwargs) if callable(outcome) else outcome
        return step

    for name, neutral in _NEUTRAL_STEPS.items():
        monkeypatch.setattr(builder, name, recorder(name, steps.get(name, neutral)))
    # run() clears or resets these process-global ledgers and caches; give it
    # fresh ones and let monkeypatch restore the originals afterwards.
    monkeypatch.setattr(builder, "_STAGE_DELIVERY_ATTEMPTS", type(builder._STAGE_DELIVERY_ATTEMPTS)())
    monkeypatch.setattr(builder, "_TRANSFERABLE_WAITS", type(builder._TRANSFERABLE_WAITS)())
    for ledger in (
        "_BOOTSTRAP_DISTRICT_LEDGER", "_MATERIAL_RESERVATION_LEDGER", "_BOOTSTRAP_WORK_LEDGER",
    ):
        monkeypatch.setattr(builder, ledger, getattr(builder, ledger))
    monkeypatch.setattr(material_reservations, "_ACTIVE_LEDGER", material_reservations.active_material_ledger())
    monkeypatch.setattr(controller_budget, "_ACTIVE", controller_budget._ACTIVE)
    monkeypatch.setattr(builder, "_survey_pass", survey)
    monkeypatch.setattr(builder, "RconClient", _NoLiveBoundary)
    monkeypatch.setattr(builder, "GameBridge", _NoLiveBoundary)
    monkeypatch.setattr(builder.live_base, "pending_ghost_count", lambda *_a: 0)
    monkeypatch.setattr(builder.live_base, "available_items", lambda *_a: {})
    try:
        record.result = builder.run(
            "electronic-circuit", max_iterations=passes + 1,
            emit=record.messages.append,
        )
    except _PassLimitReached:
        pass
    return record
