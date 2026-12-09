# Path: tests/test_electronics_block.py
# Purpose: Verify immutable, surveyed raw-resource electronics phases and contracts.

from __future__ import annotations

import json
from pathlib import Path

import pytest

from planners.electronics_block import DEPENDENCIES_2B, build_electronics_block
from planners.electronics_world import ElectronicsWorldSpec, load_electronics_world_spec
from planners.infrastructure import validate_power_connectivity
from planners.plan_validation import actions, validate_no_collisions

_FIXTURE = Path(__file__).parent / "fixtures" / "electronics_world_spec.json"


@pytest.fixture(scope="module")
def processing():
    return build_electronics_block(include_processing=True, world=load_electronics_world_spec(_FIXTURE))


def _all_actions(bundle):
    return [
        action
        for _, plan in bundle["infrastructure"] + bundle["plans"]
        for action in actions(plan)
    ]


def test_processing_chain_consumes_sulfur_and_uses_reserved_interface(processing):
    assert set(map(tuple, processing["dependencies"])) == DEPENDENCIES_2B
    plans = dict(processing["plans"])
    assert {"sulfur", "sulfuric_acid", "processing_unit", "sulfur_to_acid"} <= plans.keys()
    assert {"reserve_ac_output", "ac_to_pu"} <= plans.keys()
    emitted = _all_actions(processing)
    assert not {"infinity-chest", "infinity-pipe"} & {a.get("entity") for a in emitted}
    assert not any(a["action_type"] == "remove_entity" for a in emitted)
    assert sum(a.get("entity") == "electric-energy-interface" for a in emitted) == 1

def test_world_spec_is_schema_loaded_and_fails_closed_without_observed_resources():
    payload = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    payload["ore_lines"][0]["patch_id"] = "coal"
    with pytest.raises(ValueError, match="matching surveyed patch"):
        ElectronicsWorldSpec.from_payload(payload)

    payload = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    payload["unexpected"] = True
    with pytest.raises(ValueError, match="Additional properties"):
        ElectronicsWorldSpec.from_payload(payload)


def test_relocated_power_spine_stays_connected_and_nonoverlapping(processing):
    complete = processing["infrastructure"] + processing["plans"]
    combined = {
        "phases": [
            {"name": f"{name}/{phase['name']}", "actions": phase["actions"]}
            for name, plan in complete
            for phase in plan["phases"]
        ]
    }

    validate_power_connectivity(combined)
    validate_no_collisions(complete)
