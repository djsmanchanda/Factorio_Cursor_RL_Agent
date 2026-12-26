# Path: tests/support/laya_workflow.py | Purpose: Share Laya scenario, checkpoint, and operation fixtures.

import copy
import json
from pathlib import Path
import zipfile

from orchestrator.checkpoint_milestones import FactorySnapshot


def _state_builder(observation, candidates):
    state = {
        "version": "1.0.0",
        "run": {"run_id": "run-1", "episode_id": "episode-1", "tick": 0, "elapsed_ticks": 0, "bootstrap_profile": "training-v1", "surface": "training/1", "force": "training-1", "runtime": "disposable_training"},
        "objective": {"family": "mining", "description": "Deliver ore", "target": 1.0, "unit": "per_tick"},
        "goal_stack": [{"goal_id": "goal-1", "kind": "objective", "objective": "Deliver ore", "status": "active", "gap": 1.0, "age_ticks": 0, "retry_count": 0, "last_failure_kind": "none"}],
        "acceptance_gap": {"metric": "rate", "current": 0.0, "target": 1.0, "remaining": 1.0, "unit": "per_tick", "sustained_ticks": 0, "required_sustained_ticks": 10},
        "current_transaction": None,
        "state_digest": {
            "power": {"generation_kw": None, "firm_generation_kw": None, "accumulator_mj": None, "unpowered_consumers": None, "poles": None},
            "logistics": {"robots": None, "providers_available": None, "pending_ghosts": None, "ghost_blockages_top3": []},
            "stock": {"total": None, "accessible": None, "allocated": None, "top_shortages": []},
            "production": {"rate_now": 0.0, "rate_target": 1.0, "sustained_ticks": 0, "bottleneck_hint": None},
            "resource": {"remaining": None, "patch_bounds_hint": None},
            "space": {"free_area_tiles": None, "reserved_area_tiles": None, "occupied_footprint_tiles": None, "candidate_site_count": len(candidates)},
        },
        "recent_history": [], "active_failures": [],
        "guidelines": [{"rule_id": "rule-1", "kind": "hard", "statement": "Stay isolated."}],
        "options": [
            {"option_id": candidate["action_id"], "operation_family": "mine", "tool_id": "training.mine", "signature": "sha256:" + "0" * 64, "plan_hash": None, "summary": candidate["action_id"], "features": candidate["features"], "scope": {"surface": "training/1", "force": "training-1", "bounds": None}, "risk_tier": "ghost_submit"}
            for candidate in candidates
        ],
        "provenance": {"renderer_version": "1.0.0", "state_snapshot_hash": "sha256:" + "0" * 64, "guideline_pack": {"id": "pack-1", "version": "1.0.0", "hash": "sha256:" + "0" * 64}, "tool_registry": {"id": "registry-1", "version": "1.0.0", "hash": "sha256:" + "0" * 64}, "model": {"model_id": "model-1", "model_hash": "sha256:" + "0" * 64}},
        "budget": {"materials_remaining": None, "construction_budget_remaining": None, "action_count_remaining": None, "elapsed_ticks_remaining": None},
    }
    return state

def _candidates():
    return [{"action_id": "a", "features": {"rate": 1.0}}, {"action_id": "b", "features": {"rate": 2.0}}]


class Bridge:
    def __init__(self, scenario):
        self.report = {
            "status": "ready",
            "scenario_id": scenario["scenario_id"],
            "surface": scenario["environment"]["surface_name"],
            "force": scenario["environment"]["force_name"],
            "tick": 1,
            "objective": {
                "target_rate_per_tick": scenario["objective"]["target_rate_per_tick"],
                "stage_index": 1,
            },
            "metrics": {"rate_per_tick": 0.0, "sustained_ticks": 0},
        }
        self.executions = []

    def observe(self, _episode_id):
        return copy.deepcopy(self.report)

    def execute(self, episode_id, authorization, plan):
        self.executions.append((episode_id, authorization, plan))
        return {"succeeded_placements": 1, "failed_placements": 0}


def snapshot(tick, count):
    return FactorySnapshot.from_mapping({"tick": tick, "base_valid": True,
        "production": {"plastic-bar": {"produced": count, "craft_count": count}},
        "providers": {"plastic-bar": {"delivered": count}},
        "plastic": {"produced": count, "declared_target": {"rate": 0.5, "tick": 0, "source": "test"}}})


class FakeClient:
    def __init__(self, root: Path):
        self.root = root

    def command(self, command: str) -> str:
        if "helpers.write_file" in command:
            name = command.split('write_file("', 1)[1].split('"', 1)[0]
            nonce = command.split('nonce="', 1)[1].split('"', 1)[0]
            output = self.root / "script-output"
            output.mkdir(parents=True, exist_ok=True)
            (output / name).write_text(json.dumps({"nonce": nonce}), encoding="utf-8")
            return ""
        name = command.split('server_save("', 1)[1].split('"', 1)[0]
        with zipfile.ZipFile(self.root / "saves" / f"{name}.zip", "w") as archive:
            archive.writestr("level.dat", "world")
        return "1234"


PLAN = {'surface': 'nauvis', 'force': 'player', 'atomic': True, 'phases': [{'name': 'p', 'actions': [
    {'action_type': 'place_ghost', 'entity': 'transport-belt', 'position': {'x': 10, 'y': 10}}]}]}
