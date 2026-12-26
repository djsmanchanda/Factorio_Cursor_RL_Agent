# Path: planners/city_planner/phases/transport_strategy_phase.py
# Purpose: Produce a read-only transport strategy phase result.

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from planners.city_planner.phases.result import PlanningPhaseResult


@dataclass(frozen=True)
class PhaseResult(PlanningPhaseResult):
    """Result of the transport strategy phase."""


def evaluate_transport_strategy(
    phase_entry: dict,
    capability_resolution: dict,
    prior_phase_results: Optional[List[dict]] = None,
    metrics: Optional[dict] = None,
    schema_path: Optional[Path] = None,
) -> PhaseResult:
    scope = capability_resolution.get("scope", "local")
    available = set(capability_resolution.get("available", []))
    blocked = set(capability_resolution.get("blocked", []))

    decision = "belt_preferred"
    alternatives: List[str] = []
    rationale: List[str] = []

    if scope == "city" and "rail_corridor_planning" in available:
        decision = "rail_preferred"
        alternatives = ["belt_preferred"]
        rationale.append("city_scope")
        rationale.append("rail_capability_available")
    else:
        decision = "belt_preferred"
        alternatives = ["rail_preferred"] if "rail_corridor_planning" not in blocked else []
        rationale.append("rail_capability_unavailable" if "rail_corridor_planning" in blocked else "local_scope")

    constraints = list(phase_entry.get("constraints", []))

    result = PhaseResult(
        phase=phase_entry.get("phase"),
        decision=decision,
        alternatives=alternatives,
        rationale=rationale,
        constraints=constraints,
    )

    result.validate(schema_path)
    return result
