# Path: tests/test_native_power_centres.py | Purpose: Match line power plans and historical receipts to Factorio's grid.
from copy import deepcopy

import pytest

from orchestrator import construction_coverage, live_base
from planners.local_layout_planner import LocalLayoutPlanner


@pytest.mark.parametrize("direction, substation_x", [("east", -16), ("west", -5)])
def test_run99408_module_scaffolding_uses_native_centres(direction, substation_x):
    plan = LocalLayoutPlanner().generate_line_layout(
        "productivity-module", 1, -12, 23, belt_type="transport-belt",
        inserter_type="inserter", flow_direction=direction,
    )
    positions = {a["entity"]: a["position"] for a in plan["phases"][0]["actions"]}
    assert positions["substation"] == {"x": substation_x, "y": 28}
    assert positions["electric-energy-interface"]["y"] == 30


def test_historical_power_receipts_keep_their_identity_and_exact_state(monkeypatch):
    placements = [
        ("substation", (-16, 27.5)), ("substation", (-16, 28)),
        ("substation", (-15, 28)), ("substation", (4, -7.5)),
        ("inserter", (-12.5, 23.5)),
    ]
    observed = {("substation", -16, 28): "installed", ("substation", 4, -7): "pending",
                ("inserter", -12.5, 23.5): "installed"}

    def exact_read(_client, _surface, _force, targets):
        return [observed.get((a["name"], a["x"], a["y"]), "unplaced") for a in targets]

    monkeypatch.setattr(live_base, "_construction_placement_states", exact_read)
    states = live_base.construction_entity_states(None, "nauvis", "player", placements)
    assert list(states.items()) == list(zip(placements, [
        "installed", "installed", "unplaced", "pending", "installed"], strict=True))
    plan = {"phases": [{"actions": [
        {"action_type": "place_ghost", "entity": name, "position": {"x": x, "y": y}}
        for name, (x, y) in placements]}]}
    original = deepcopy(plan)
    result = live_base.plan_construction_status(None, "nauvis", "player", plan)
    assert result["required"] == {"substation": 3, "inserter": 1}
    assert result["remaining"] == {"substation": 2}
    assert result["pending"] == result["unplaced"] == {"substation": 1}
    assert plan == original
    monkeypatch.setattr(live_base, "ghost_blockages", lambda *a, **kw: [
        {"entity": "substation", "position": [4, -7], "reason": "pending"},
        {"entity": "substation", "position": [5, -7], "reason": "pending"},
    ])
    assert construction_coverage._construction_ghost_diagnostics(None, "nauvis", "player", [placements[3]]) == [
        {"entity": "substation", "position": [4, -7.5], "reason": "pending"}]


def test_historical_sulfur_delivery_uses_the_exact_native_chest(monkeypatch):
    name = "passive-provider-chest"
    submitted = (name, (-318.5, -44.0))
    adjacent = (name, (-318.5, -45.0))
    normalized = (-318.5, -43.5)

    def exact_read(_client, _surface, _force, targets):
        return ["installed" if (a["x"], a["y"]) == normalized else "unplaced" for a in targets]

    monkeypatch.setattr(live_base, "_construction_placement_states", exact_read)
    assert live_base.construction_entity_states(None, "nauvis", "player", [submitted, adjacent]) == {
        submitted: "installed", adjacent: "unplaced",
    }
    monkeypatch.setattr(live_base, "ghost_blockages", lambda *a, **kw: [
        {"entity": name, "position": normalized, "reason": "pending"},
        {"entity": name, "position": (-318.5, -44.5), "reason": "pending"},
    ])
    assert construction_coverage._construction_ghost_diagnostics(None, "nauvis", "player", [submitted]) == [
        {"entity": name, "position": list(submitted[1]), "reason": "pending"},
    ]
