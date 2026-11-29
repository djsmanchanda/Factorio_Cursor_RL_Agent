# Path: tests/test_invariant_inventory.py
# Purpose: Pin the invariant inventory's guard extraction, evidence statuses, determinism and curated-reference resolution.

from __future__ import annotations

import json
from pathlib import Path

from tools.invariant_inventory import (
    REPO_ROOT,
    build_inventory,
    curated_properties,
    lua_scan,
    python_guards,
)
from tools.underground_pairing_audit import audit

_LUA = '''
local command_support = require("command_support")
--[[ a long comment with if and end keywords ]]
local function place(surface, payload)
  if type(payload.authorization) ~= "table" then
    return nil, "payload must include authorization"
  elseif payload.mode == "end" then
    error("mode end is reserved for teardown")
  else
    assert(surface.valid, "surface is gone")
  end
  return surface.create_entity({ name = payload.entity })
end

commands.add_command("place_thing", "help text", function(command)
  local ok, payload = pcall(function()
    return helpers.json_to_table(command.parameter or "")
  end)
  if not ok then
    game.print("PlaceThing error: payload is not JSON")
    return
  end
  place(game.surfaces["planner-sandbox"], payload)
end)

commands.add_command("bump_research", "help", function(command)
  game.forces.player.add_research("automation")
end)
'''


def test_lua_scanner_tracks_branch_predicates_handlers_and_mutators() -> None:
    guards, summary = lua_scan(_LUA, "factorio_mod/fixture.lua")
    by_message = {guard.outcome["message"]: guard for guard in guards}

    missing = by_message["payload must include authorization"]
    assert missing.function == "place"
    assert missing.predicate == ['(type(payload.authorization) ~= "table")']
    assert {fact["path"] for fact in missing.facts} == {"payload.authorization"}

    reserved = by_message["mode end is reserved for teardown"]
    assert reserved.predicate[0].startswith("not (type(payload.authorization)")
    assert reserved.predicate[1] == '(payload.mode == "end")'

    surface = by_message["surface is gone"]
    assert surface.kind == "assert"
    assert len(surface.predicate) == 3 and surface.predicate[-1] == "(surface.valid)"

    reported = by_message["PlaceThing error: payload is not JSON"]
    assert reported.kind == "return-after-report"
    assert reported.function == "command:place_thing"

    assert summary["commands"] == {"bump_research": "command:bump_research", "place_thing": "command:place_thing"}
    handler = summary["functions"]["command:place_thing"]
    assert "place" in handler["calls"] and "json_to_table" in handler["calls"]
    assert summary["functions"]["place"]["mutators"] == ["create_entity"]
    assert summary["functions"]["place"]["authorization"] is True


_PYTHON = '''
from orchestrator import live_base

class RouteFailure:
    def __init__(self, reason, detail):
        self.reason, self.detail = reason, detail

def plan(client, surface, budget):
    snapshot = live_base.transport_occupancy_snapshot(client, surface)
    if snapshot.belts.get("east") is None:
        return RouteFailure("blocked_source", "source belt is not eastbound")
    if budget.max_tiles <= 0:
        raise ValueError("route budget must be positive")
    try:
        int(surface)
    except TypeError:
        raise RuntimeError("surface name is not an integer index")
    raise NotImplementedError
'''


def test_python_guards_record_predicate_facts_provenance_and_outcomes(tmp_path: Path) -> None:
    path = tmp_path / "module.py"
    path.write_text(_PYTHON, encoding="utf-8")
    guards = {guard.outcome.get("code") or guard.outcome["message"]: guard for guard in python_guards(path, "planners/module.py")}

    failure = guards["blocked_source"]
    assert failure.kind == "return-failure" and failure.outcome["message"] == "source belt is not eastbound"
    assert failure.facts == [{
        "path": "snapshot.belts['east']",
        "source": "call:live_base.transport_occupancy_snapshot",
        "live": True,
    }]
    budget = guards["route budget must be positive"]
    assert budget.predicate == ["budget.max_tiles <= 0"]
    assert budget.facts[0]["source"] == "param" and budget.facts[0]["live"] is False

    # Predicates are enclosing branch conditions, not negations of earlier exits.
    translated = guards["surface name is not an integer index"]
    assert translated.in_except and translated.predicate == ["except TypeError"]
    # An unconditional raise is an abstract default, not a guard.
    assert all(guard.outcome["type"] != "NotImplementedError" for guard in guards.values())


def _fixture_tree(root: Path) -> None:
    (root / "planners").mkdir(parents=True)
    (root / "factorio_mod").mkdir()
    (root / "tests").mkdir()
    (root / "planners" / "thing.py").write_text(
        "def check(value):\n"
        "    if value < 0:\n"
        "        raise ValueError('thing value must be non-negative here')\n"
        "    if value > 9:\n"
        "        raise KeyError('thing value is beyond the catalogue')\n",
        encoding="utf-8",
    )
    (root / "factorio_mod" / "thing.lua").write_text(
        'commands.add_command("do_thing", "h", function(command)\n'
        '  if not command.parameter then error("do_thing needs a JSON parameter") end\n'
        'end)\n',
        encoding="utf-8",
    )
    (root / "tests" / "test_thing.py").write_text(
        "import pytest\n"
        "from planners.thing import check\n\n"
        "def test_negative():\n"
        "    with pytest.raises(ValueError, match='must be non-negative here'):\n"
        "        check(-1)\n\n"
        "def test_bridge_fake():\n"
        "    reply = 'do_thing needs a JSON parameter'\n"
        "    assert 'do_thing' in reply\n",
        encoding="utf-8",
    )


def test_inventory_statuses_and_output_are_deterministic(tmp_path: Path) -> None:
    _fixture_tree(tmp_path)
    first = build_inventory(tmp_path, properties_path=tmp_path / "none.json")
    second = build_inventory(tmp_path, properties_path=tmp_path / "none.json")
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)

    status = {guard["outcome"]["message"]: guard["status"] for guard in first["guards"]}
    assert status["thing value must be non-negative here"] == "tested"
    assert status["thing value is beyond the catalogue"] == "unknown"
    # Asserted only by a Python test that never executes the Lua file.
    assert status["do_thing needs a JSON parameter"] == "model-only"

    registry = {item["id"]: item for item in first["boundaries"]}["boundary.command_registry"]
    assert registry["denominator"]["registered"] == 1


def test_curated_property_references_resolve_in_this_tree() -> None:
    properties = curated_properties(REPO_ROOT, [REPO_ROOT], boundaries=[])
    assert properties, "tools/invariant_properties.json must list curated properties"
    broken = {item["id"]: item["broken_references"] for item in properties if item["broken_references"]}
    assert broken == {}
    for item in properties:
        assert item["status"] in {"proved", "tested", "model-only", "unknown"}
        assert item.get("scope"), item["id"]


def test_curated_property_is_downgraded_for_missing_symbols(tmp_path: Path) -> None:
    _fixture_tree(tmp_path)
    registry = tmp_path / "properties.json"
    registry.write_text(json.dumps({"properties": [{
        "id": "broken", "status": "proved",
        "enforced_by": ["planners/thing.py::missing"],
        "evidence": [{"kind": "artifact", "ref": "data/optional.json"}],
    }]}), encoding="utf-8")
    item, = curated_properties(tmp_path, [tmp_path], [], registry)
    assert item["status"] == "unknown"
    assert item["broken_references"] == ["planners/thing.py::missing"]
    assert not item["evidence"][0]["resolved"]


def test_pairing_replay_uses_each_lineages_own_copy_of_an_operation(tmp_path: Path) -> None:
    def action(x, role, heading="east"):
        return {"position": {"x": x + 0.5, "y": 0.5}, "entity": "underground-belt",
                "direction": heading, "underground_type": role, "action_type": "place_ghost"}

    def record(tick, actions):
        return json.dumps({"operation": "test", "submissions": [{
            "plan": {"phases": [{"name": "bridge", "actions": actions}]}, "report": {"tick": tick},
        }]})

    for run, prior in (("a", action(6, "input", "west")), ("b", action(5, "input", "west"))):
        directory = tmp_path / run / "operation-invocations-test"
        directory.mkdir(parents=True)
        (directory / "prior.json").write_text(record(10, [prior]), encoding="utf-8")
        (directory / "route.json").write_text(record(11, [action(0, "input"), action(4, "output")]),
                                             encoding="utf-8")
        (directory / "undated.json").write_text(record(None, [action(2, "output")]), encoding="utf-8")
    report = audit(tmp_path)
    assert report["operation_file_instances"] == 6
    assert report["unique_operation_filenames"] == 3
    assert report["unique_submissions_with_undergrounds"] == 4
    assert report["undated_unique_submissions_with_undergrounds"] == 1
    assert report["conflicting_submissions"] == report["conflicts"] == 1
    assert "reverse opposite-flow" in report["examples"][0]["conflict"]
    assert report["examples"][0]["run"] == "b/operation-invocations-test"
