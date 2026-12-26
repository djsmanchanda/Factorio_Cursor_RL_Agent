# Path: tests/test_steel_seed_outlet_repair.py | Purpose: Guard the credited steel seed's missing-outlet reconciliation: a gone chest is re-placed as one funded ghost and never credited as producing.
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import live_base
from orchestrator import steel_seed_recovery as recovery
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners.steel_bootstrap import steel_seed

pytestmark = pytest.mark.deterministic

LIVE = SimpleNamespace(command=lambda *_a: pytest.fail("unexpected raw RCON"))
OUTLET = (27.5, 2.5)  # Wave 2 C0-research-s206152: the recorded seed chest, gone at tick 681252.


def _seed():
    return {**steel_seed((17.5, 2.5), "east", mined=True, pole_side=1), "surface": "nauvis", "force": "player"}


def _health(state, plan):
    rows = []
    for unit, action in enumerate((a for p in plan["phases"] for a in p["actions"]), start=1):
        name = action["entity"]
        found = name not in state["missing"]
        row = {"expected": {"name": name, "position": action["position"]}, "found": found, "reads": {}}
        if found:
            row.update(unit=unit, status=state["statuses"].get(name, "working"),
                       deconstructing=name in state["deconstructing"])
        rows.append(row)
    return {"tick": 681_252, "entities": rows}


@pytest.fixture
def world(monkeypatch, tmp_path):
    book = SimpleNamespace(path=tmp_path / "laya-run.json")
    book.path.with_suffix(".steel-seed.json").write_text(json.dumps(_seed()))
    state = {"missing": {"passive-provider-chest"}, "deconstructing": set(), "construction": "unplaced",
             "statuses": {"electric-furnace": "full_output", "inserter": "waiting_for_space_in_destination"},
             "submitted": [], "facts": [], "reads": 0}

    def health(_c, _s, _f, plan):
        state["reads"] += 1
        return _health(state, plan)

    def submit(_c, _b, _s, plan, owner, _e, **kwargs):
        state["submitted"].append((owner, plan, kwargs))

    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", book)
    monkeypatch.setattr(ab, "_submit", submit)
    monkeypatch.setitem(ab.MANAGED_INTERMEDIATE_SOURCES, "steel-plate", OUTLET)
    monkeypatch.setattr(live_base, "plan_entity_health", health)
    monkeypatch.setattr(live_base, "construction_entity_states",
                        lambda _c, _s, _f, targets: {t: state["construction"] for t in targets})
    monkeypatch.setattr(recovery.operation_facts, "record", lambda name, **facts: state["facts"].append((name, facts)))
    return SimpleNamespace(state=state, book=book, lines=[])


def _repair(world, *, lever=True):
    with use_session_config(OperationSessionConfig(steel_seed_capability_credit=lever)):
        ab._repair_steel_seed_outlet(LIVE, None, "nauvis", "player", world.lines.append)


def test_credited_seed_with_gone_outlet_submits_only_its_recorded_chest(world):
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as wait:
        _repair(world)
    assert wait.value.code == "steel_seed_outlet_wait"
    assert wait.value.details["outlet"] == list(OUTLET) and wait.value.details["repair_submitted"] is True
    [(owner, plan, kwargs)] = world.state["submitted"]
    assert owner == "steel_seed_outlet_repair"
    assert kwargs["require_funded"] is True
    assert kwargs["reservation_owner"] == "conversion_steel-plate"
    assert kwargs["reservation_priority"] == ab._STEEL_STARTER_RESERVATION_PRIORITY
    assert plan["phases"] == [{"name": "steel_seed_outlet_repair", "actions": [
        {"action_type": "place_ghost", "entity": "passive-provider-chest", "position": {"x": 27.5, "y": 2.5}}]}]
    [(fact, evidence)] = world.state["facts"]
    assert fact == "steel_seed_outlet_missing" and evidence["construction"] == "unplaced"
    assert ["electric-furnace", "full_output"] in evidence["statuses"]


def test_pending_outlet_ghost_waits_without_resubmitting(world):
    world.state["construction"] = "pending"
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as wait:
        _repair(world)
    assert wait.value.details["repair_submitted"] is False
    assert world.state["submitted"] == []


@pytest.mark.parametrize("change", ["outlet_standing", "furnace_missing", "furnace_deconstructing", "installed"])
def test_intact_unfinished_or_retiring_seed_is_left_to_its_lifecycle(world, change):
    if change == "outlet_standing":
        world.state["missing"] = set()
    elif change == "furnace_missing":
        world.state["missing"].add("electric-furnace")
    elif change == "furnace_deconstructing":
        world.state["deconstructing"].add("electric-furnace")
    else:
        world.state["construction"] = "installed"
    _repair(world)
    assert world.state["submitted"] == []


@pytest.mark.parametrize("change", ["lever_off", "uncredited", "other_source", "district"])
def test_outlet_check_runs_only_for_a_credited_seed_under_the_lever(world, change):
    lever = change != "lever_off"
    if change == "uncredited":
        ab.MANAGED_INTERMEDIATE_SOURCES.pop("steel-plate")
    elif change == "other_source":
        ab.MANAGED_INTERMEDIATE_SOURCES["steel-plate"] = (60.5, 10.5)
    elif change == "district":
        world.book.path.with_suffix(".steel-district.json").write_text("{}")
    _repair(world, lever=lever)
    assert world.state["reads"] == 0 and world.state["submitted"] == []


def test_ensure_produced_reconciles_before_returning_the_cached_outlet(world, monkeypatch):
    monkeypatch.setattr(ab, "_refeed_starved_steel_seed", lambda *_a: None)
    with use_session_config(OperationSessionConfig(steel_seed_capability_credit=True)):
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as wait:
            ab.ensure_produced(LIVE, None, "nauvis", "player", "steel-plate", (0.0, 0.0), world.lines.append)
    assert wait.value.code == "steel_seed_outlet_wait"
    assert len(world.state["submitted"]) == 1
