# Path: tests/test_forge_fulgora_supply.py | Purpose: Verify Fulgora export controls and both scrap feeds without launching Factorio.
from tests.support.forge_ops import load, run_lua


def test_fulgora_supply(tmp_path):
    plan = tmp_path / "plan.json"
    run_lua("forge_fulgora_supply.lua", str(plan), preferred="lua")
    check = load("check_plan")
    assert check.main(plan) == 0
    networks, orphans = check.pipes(check.load(plan))
    assert not orphans
    for fluid in ("solution", "water"):
        assert any(touches.get(f"holmium-solution:{fluid}") == 2 for _, touches in networks)
