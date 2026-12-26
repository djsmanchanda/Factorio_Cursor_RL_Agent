# Path: tests/test_forge_colony_repair.py | Purpose: Check colony replacement orders without launching Factorio.
from tests.support.forge_ops import run_lua


def test_started_jobs_replace_only_missing_craftable_parts():
    run_lua("forge_colony_repair.lua")
