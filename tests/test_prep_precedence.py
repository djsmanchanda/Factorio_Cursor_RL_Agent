# Path: tests/test_prep_precedence.py
# Purpose: Prove production prep fills its mall cells to the baseline count instead of being overridden by promotion on the second pass.

from __future__ import annotations

import inspect
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
from orchestrator import autonomous_builder  # noqa: E402
from orchestrator.baseline_production import BASELINE_MACHINES  # noqa: E402
from orchestrator.intermediate_scaling import (  # noqa: E402
    PROMOTED_LINE_MIN_MACHINES,
    PROMOTED_LINE_PHASES,
    promoted_line_machine_count,
)
from tests.support.line_plan import plan_line  # noqa: E402


def test_ensure_produced_can_be_told_not_to_promote() -> None:
    signature = inspect.signature(autonomous_builder.ensure_produced)

    assert signature.parameters["allow_promotion"].default is True
    assert signature.parameters["minimum_machines"].default == 1


@pytest.mark.parametrize("built", [False, True])
def test_prep_asks_for_mall_cells_and_forbids_promotion(monkeypatch, built: bool) -> None:
    """The live fault: prep asked for 2 copper-cable machines, and promotion
    turned the second pass into a 6-machine dedicated line instead."""
    recipe = "copper-cable"
    wanted = BASELINE_MACHINES[recipe]
    line = SimpleNamespace(machine_count=wanted) if built else None
    monkeypatch.setattr(autonomous_builder, "baseline_build_order", lambda: [recipe])
    monkeypatch.setattr(autonomous_builder.live_base, "find_line", lambda *_a: line)
    requests: list[dict] = []
    monkeypatch.setattr(
        autonomous_builder, "ensure_produced",
        lambda *_args, **kwargs: requests.append(kwargs),
    )

    assert autonomous_builder._prep_intermediate(
        object(), object(), "nauvis", "player", set(), {}, (0.0, 0.0),
        lambda _message: None,
    )

    assert len(requests) == 1
    assert requests[0]["minimum_machines"] == wanted
    assert requests[0]["allow_promotion"] is False


def test_promotion_is_gated_on_the_flag(monkeypatch) -> None:
    """The same backed-up line promotes only when the caller allows it."""
    backed_up = {"machines": 1, "available": 0, "stock_target": 100_000}

    allowed, _ = plan_line(monkeypatch, allow_promotion=True, **backed_up)
    forbidden, messages = plan_line(monkeypatch, allow_promotion=False, **backed_up)

    assert allowed.promote_to_line is True
    assert allowed.promoted_count == PROMOTED_LINE_MIN_MACHINES
    assert forbidden.promote_to_line is False
    assert not any("INTERMEDIATE PROMOTION" in message for message in messages)


def test_a_prep_sized_cell_is_far_below_the_promotion_floor() -> None:
    """Prep counts and promotion phases are different scales on purpose -- had
    they overlapped, this collision would not have mattered."""
    assert max(BASELINE_MACHINES.values()) < PROMOTED_LINE_PHASES[0]


def test_promotion_still_fires_once_prep_is_not_driving() -> None:
    """Suppressing promotion during prep must not disable it afterwards."""
    assert promoted_line_machine_count(
        "copper-cable", 0.0, BASELINE_MACHINES["copper-cable"], saturated=True,
    ) == PROMOTED_LINE_PHASES[0]
