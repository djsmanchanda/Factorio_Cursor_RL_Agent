# Path: planners/city_planner/phases/result.py | Purpose: Serialize and validate the common read-only planning phase contract.
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from core.schema_validation import validate_schema

_DEFAULT_SCHEMA = Path(__file__).resolve().parents[3] / "schemas" / "phase_result.schema.json"


@dataclass(frozen=True)
class PlanningPhaseResult:
    phase: str
    decision: str
    alternatives: List[str] = field(default_factory=list)
    rationale: List[str] = field(default_factory=list)
    constraints: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "phase": self.phase,
            "decision": self.decision,
            "alternatives": list(self.alternatives),
            "rationale": list(self.rationale),
            "constraints": list(self.constraints),
        }

    def validate(self, schema_path: Optional[Path] = None) -> None:
        validate_schema(self.to_dict(), _DEFAULT_SCHEMA if schema_path is None else schema_path, "Phase result")


def find_phase_decision(prior_results: List[dict], phase_name: str) -> Optional[str]:
    for result in prior_results:
        if result.get("phase") == phase_name:
            return result.get("decision")
    return None
