# Path: planners/city_planner/phases/block_boundary_definition_phase.py
# Purpose: Produce a read-only block boundary definition phase result.

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from planners.city_planner.phases.result import PlanningPhaseResult, find_phase_decision


@dataclass(frozen=True)
class PhaseResult(PlanningPhaseResult):
    """Result of the block boundary definition phase."""


def evaluate_block_boundary_definition(
    phase_entry: dict,
    capability_resolution: dict,
    prior_phase_results: List[dict],
    metrics: Optional[dict] = None,
    schema_path: Optional[Path] = None,
) -> PhaseResult:
    scope = capability_resolution.get("scope", "local")
    available = set(capability_resolution.get("available", []))

    transport_decision = find_phase_decision(prior_phase_results, "transport_strategy_selection")
    interface_decision = find_phase_decision(prior_phase_results, "interface_definition")

    if transport_decision is None:
        raise ValueError("Missing transport_strategy_selection phase result")
    if interface_decision is None:
        raise ValueError("Missing interface_definition phase result")

    decision = "monolithic_layout"
    alternatives: List[str] = []
    rationale: List[str] = []
    constraints: List[str] = []

    if transport_decision == "rail_preferred" and interface_decision == "station_based_interfaces":
        if "block_planning" not in available:
            raise ValueError("Missing capability: block_planning")

        decision = "strict_block_isolation"
        alternatives = ["soft_block_isolation"]
        rationale.extend(["rail_preferred_transport", "station_based_interfaces"])
        constraints.extend(
            [
                "no_cross_block_belts",
                "no_cross_block_bots",
                "rail_only_inter_block",
                "blocks_immutable",
                "shadow_blocks_only",
            ]
        )
    elif interface_decision == "hybrid_interfaces":
        if "block_planning" not in available:
            raise ValueError("Missing capability: block_planning")

        decision = "soft_block_isolation"
        alternatives = ["strict_block_isolation"]
        rationale.append("hybrid_interfaces")
        constraints.extend(
            [
                "rail_only_long_distance",
                "block_internal_bots_allowed",
                "no_cross_block_mainline_belts",
            ]
        )
    elif interface_decision == "belt_only_interfaces" and scope in {"local", "block"}:
        decision = "monolithic_layout"
        alternatives = []
        rationale.extend(["belt_only_interfaces", f"{scope}_scope"])
        constraints.append("organic_growth_allowed")
    else:
        raise ValueError(
            f"Unsupported interface decision/scope combination: {interface_decision} / {scope}"
        )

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
