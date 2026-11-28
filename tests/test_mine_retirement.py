# Path: tests/test_mine_retirement.py
# Purpose: Exercise managed-mine survey boundaries and retirement evidence.

from __future__ import annotations

import pytest

from orchestrator import live_base, mine_retirement
from orchestrator.extraction_state import ResourceMine
from orchestrator.mine_retirement import _managed_entities


class _Client:
    def __init__(self, response: str):
        self.response = response
        self.commands: list[str] = []

    def command(self, command: str) -> str:
        self.commands.append(command)
        return self.response


def test_managed_entity_survey_parses_valid_records() -> None:
    client = _Client("transport-belt,1.5,-2.5,0;medium-electric-pole,3,4,1")
    entities = _managed_entities(
        client, "nauvis", "player", ResourceMine((0.5, 0.5), 1),
    )

    assert entities == [
        {"name": "transport-belt", "position": {"x": 1.5, "y": -2.5}, "marked": False},
        {"name": "medium-electric-pole", "position": {"x": 3.0, "y": 4.0}, "marked": True},
    ]
    assert "{{{" not in client.commands[0]
    assert "position=p" in client.commands[0]


@pytest.mark.parametrize("response", ["Error while running command", "bad-record", "transport-belt,nope,2,0"])
def test_managed_entity_survey_rejects_malformed_records(response: str) -> None:
    with pytest.raises(RuntimeError, match="managed mine survey"):
        _managed_entities(
            _Client(response), "nauvis", "player", ResourceMine((0.5, 0.5), 1),
        )


def test_qualified_legacy_retirement_leaves_drills_on_exact_and_reserved_pads(monkeypatch) -> None:
    lupa = pytest.importorskip("lupa")
    runtime = lupa.LuaRuntime()
    runtime.execute('''
local entities = {
  {name='electric-mining-drill', position={x=4.5,y=-1.5}, mining_target={name='iron-ore'}},
  {name='electric-mining-drill', position={x=4.5,y=2.5}}, -- expired original drill
  {name='electric-mining-drill', position={x=7.5,y=-1.5}}, -- empty drill on a growth pad
  {name='electric-mining-drill', position={x=7.5,y=2.5}, status='no_power'},
  {name='transport-belt', position={x=2.5,y=0.5}},
  {name='medium-electric-pole', position={x=4.5,y=-3.5}},
  {name='steel-chest', position={x=0.5,y=0.5}},
  {name='inserter', position={x=1.5,y=0.5}},
}
local surface = {find_entities_filtered=function(query)
  local matches = {}
  assert(type(query.name)=='table' and query.position)
  for _, name in pairs(query.name) do
    assert(name~='electric-mining-drill' and name~='transport-belt' and name~='medium-electric-pole')
    for _, entity in pairs(entities) do
      if entity.name==name and entity.position.x==query.position[1]
        and entity.position.y==query.position[2] then
        entity.to_be_deconstructed=function() return false end
        matches[#matches+1]=entity
      end
    end
  end
  return matches
end}
game = {surfaces={nauvis=surface}, forces={player={}}}
rcon = {print=function(output) reply=output end}
''')

    class Client:
        discovery = "drill,4.5,-1.5,1;chest,0.5,0.5,1;inserter,1.5,0.5,1;" + ";".join(
            f"belt,{x},0.5,1" for x in (2.5, 3.5, 4.5)
        )

        def command(self, command):
            lua = command.removeprefix(live_base.SILENT_COMMAND_PREFIX)
            if "local function add(k,e,b)" in lua:
                return self.discovery
            runtime.execute(lua)
            return runtime.globals().reply

    class Bridge:
        def execute_deconstruction(self, authorization, plan, *, surface, force):
            assert (surface, force) == ("nauvis", "player")
            assert authorization["scope_limits"]["max_count"] == 2
            ordered.extend(action["name"] for action in plan["actions"])
            return {"actions": [{"status": "success"} for _ in plan["actions"]]}

    client, bridge = Client(), Bridge()
    ordered, messages = [], []
    monkeypatch.setattr(mine_retirement, "nearest_patch", lambda *_a: None)
    monkeypatch.setattr(mine_retirement, "load_json", lambda report: report)
    monkeypatch.setattr(live_base, "teardown_storage_room", lambda *_a: (2, 2))

    def signatures(_client, _surface, _force, positions):
        assert positions == ((0.5, 0.5), (1.5, 0.5))
        assert "ordered bot deconstruction of 2" in messages[-1]
        return {position: {"name": "NONE"} for position in positions}

    monkeypatch.setattr(live_base, "entity_signatures_at", signatures)

    assert mine_retirement.retire_depleted_mines(
        client, bridge, "nauvis", "player", "iron-ore", (0.0, 0.0), messages.append,
    ) == 1
    assert ordered == ["steel-chest", "inserter"]
    assert "verified 2 managed entities gone" in messages[-1]
