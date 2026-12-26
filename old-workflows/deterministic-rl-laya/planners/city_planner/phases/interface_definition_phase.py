# Path: planners/city_planner/phases/interface_definition_phase.py
# Purpose: Produce a read-only interface definition phase result.

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from planners.city_planner.phases.result import PlanningPhaseResult, find_phase_decision


@dataclass(frozen=True)
class PhaseResult(PlanningPhaseResult):
    """Result of the interface definition phase."""


def evaluate_interface_definition(
    phase_entry: dict,
    capability_resolution: dict,
    prior_phase_results: List[dict],
    metrics: Optional[dict] = None,
    schema_path: Optional[Path] = None,
) -> PhaseResult:
    scope = capability_resolution.get("scope", "local")
    available = set(capability_resolution.get("available", []))

    transport_decision = find_phase_decision(prior_phase_results, "transport_strategy_selection")
    if transport_decision is None:
        raise ValueError("Missing transport_strategy_selection phase result")

    decision = "belt_only_interfaces"
    alternatives: List[str] = []
    rationale: List[str] = []
    constraints: List[str] = []

    if transport_decision == "rail_preferred":
        if "station_interface_definition" not in available:
            raise ValueError("Missing capability: station_interface_definition")

        decision = "station_based_interfaces"
        alternatives = ["hybrid_interfaces"]
        rationale.extend(["rail_preferred_transport", "city_scope"])
        constraints.extend(
            [
                "no_mainline_stations",
                "station_on_siding_only",
                "fixed_train_length",
                "no_cross_block_belts",
                "no_cross_block_bots",
            ]
        )
    elif transport_decision == "belt_preferred" and scope in {"local", "block"}:
        decision = "belt_only_interfaces"
        alternatives = ["hybrid_interfaces"]
        rationale.extend(["belt_preferred_transport", f"{scope}_scope"])
        constraints.extend(["limited_distance_only", "no_cross_block_rails"])
    elif transport_decision == "belt_preferred" and scope == "city":
        decision = "hybrid_interfaces"
        alternatives = ["belt_only_interfaces"]
        rationale.extend(["belt_preferred_transport", "city_scope"])
        constraints.extend(["no_cross_block_belts", "station_required_for_long_distance", "belts_internal_only"])
    else:
        raise ValueError(f"Unsupported transport decision: {transport_decision}")

    constraints.extend(list(phase_entry.get("constraints", [])))

    result = PhaseResult(
        phase=phase_entry.get("phase"),
        decision=decision,
        alternatives=alternatives,
        rationale=rationale,
        constraints=constraints,
    )

    result.validate(schema_path)
    return result
