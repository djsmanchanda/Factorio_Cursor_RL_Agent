# Path: tests/test_intermediate_draw.py | Purpose: Verify same-tick consumer sampling and isolated remote power facts.
import json
from types import SimpleNamespace

import pytest

from orchestrator import foundation_capacity, intermediate_scaling, live_base
from orchestrator.session_config import OperationSessionConfig, use_session_config


def test_batch_preserves_draw_and_exclusions_and_never_reuses_a_read(monkeypatch):
    calls = []
    consumers = {name: {"machine": "assembling-machine-1", "ingredients": ["feed"],
                        "amounts": [2], "craft_time": 4} for name in ("a", "b", "c")}
    monkeypatch.setattr(intermediate_scaling, "LINE_RECIPES", consumers)

    def single(*args):
        calls.append(args[3])
        return SimpleNamespace(working_count=1, working_crafting_speed={"a": .5, "b": 1.25}[args[3]])

    monkeypatch.setattr(live_base, "find_line", single)
    replies = iter(["0.5,1.25", "0,0", "?", "0.5", "nan,0"])
    client = SimpleNamespace(command=lambda q: calls.append(q) or next(replies))

    def draw():
        return intermediate_scaling.live_intermediate_demand(client, 'nauvis', 'player', 'feed',
                                                            exclude_consumers=frozenset({'c'}))

    assert draw() == .875 and calls == ['a', 'b']
    with use_session_config(OperationSessionConfig(batch_intermediate_demand=True)):
        assert draw() == .875 and len(calls) == 3
        assert draw() == 0
        assert draw() is draw() is draw() is None
    assert draw() == .875


@pytest.mark.lua
def test_native_surveys_separate_drill_power_from_working_consumer_speed():
    lua = pytest.importorskip('lupa').LuaRuntime()
    lua.globals().parse = lambda text: lua.table_from(json.loads(text), recursive=True)
    lua.execute('''
      helpers={json_to_table=parse}; defines={entity_status={working=1,no_power=2}}
      rcon={print=function(s) reply=s end}
      local function machine(name,recipe,speed,status)
        return {name=name,get_recipe=function() return {name=recipe} end,crafting_speed=speed,status=status}
      end
      local mine={type='mining-drill',status=2,position={x=13,y=41},unit_number=8,
                  to_be_deconstructed=function() return false end,mining_target={name='iron-ore'}}
      local function find(q)
        if q.type then return q.type[1]=='mining-drill' and {mine} or {} end
        return {machine('assembling-machine-3','a',1.25,1),machine('assembling-machine-1','a',.5,1),
                machine('assembling-machine-1','b',1,2),machine('chemical-plant','a',1,1)}
      end
      game={surfaces={nauvis={find_entities_filtered=find}},forces={player={}},tick=42}
    ''')

    def send(command):
        lua.execute(command.removeprefix('/sc '))
        return lua.globals().reply

    assert live_base.working_recipe_speeds(SimpleNamespace(command=send), 'nauvis', 'player',
           {'a': 'assembling-machine-2', 'b': 'assembling-machine-1'}) == {'a': 1.75, 'b': 0}
    sample = foundation_capacity.production_survey(lambda body: {'ok': True, 'value': lua.execute(body)},
                                                    'nauvis', 'player', set(), remote_power=True)
    assert sample.tick == 42 and not list(sample.machines)
    assert sample.remote_consumers[1].item == 'iron-ore' and sample.remote_consumers[1].status == 'no_power'
