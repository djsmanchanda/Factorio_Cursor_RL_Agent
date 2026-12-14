# Path: tests/test_intermediate_draw.py | Purpose: Verify same-tick consumer sampling and isolated remote power facts.
import json
from types import SimpleNamespace

import pytest

from orchestrator import foundation_capacity, intermediate_scaling, live_base
from orchestrator.session_config import OperationSessionConfig, use_session_config


@pytest.mark.lua
def test_construction_queue_cable_draw_batches_the_full_catalog(monkeypatch):
    """Reproduce the two 14-recipe reads at C0-starter-s99615 decision 419."""
    from copy import deepcopy
    from dataclasses import replace
    from pathlib import Path

    from planners import recipe_data
    from training.laya_clean_runner import ROOT
    from training.laya_variants import apply, load_variant

    directory = ROOT / "docs/rl/laya_variants"
    control, policy, runtime = apply(load_variant(directory / "ops-construction-queue.json"))
    treatment = replace(control, ops_batch_intermediate_demand=True)
    assert not control.ops_batch_intermediate_demand
    assert apply(load_variant(directory / "ops-queue-batch-demand.json")) == (treatment, policy, runtime)

    catalog = json.loads((Path(__file__).parent / "fixtures/player_recipe_catalog.json").read_text())
    recipes = deepcopy(recipe_data.LINE_RECIPES)
    monkeypatch.setattr(recipe_data, "LINE_RECIPES", recipes)
    monkeypatch.setattr(intermediate_scaling, "LINE_RECIPES", recipes)
    recipe_data.install_catalog_line_recipes(catalog)
    lua = pytest.importorskip("lupa").LuaRuntime()
    lua.globals().parse = lambda text: lua.table_from(json.loads(text), recursive=True)
    lua.execute("""
        helpers={json_to_table=parse}
        defines={entity_status={working=1,full_output=2}}
        rcon={print=function(s) reply=s end}
        local function unit(name,recipe,speed,x)
            return {name=name, get_recipe=function() return {name=recipe} end,
                    status=1, crafting_speed=speed, position={x=x,y=3}}
        end
        a=unit('assembling-machine-1','electronic-circuit',.5,1)
        b=unit('assembling-machine-3','advanced-circuit',1.25,5)
        local function find(q)
            local matches={}
            local names=type(q.name)=='table' and q.name or {q.name}
            for _,v in ipairs({a,b}) do
                for _,name in ipairs(names) do
                    if v.name==name then table.insert(matches,v) end
                end
            end
            return matches
        end
        game={surfaces={nauvis={find_entities_filtered=find}},forces={player={}}}
    """)

    def draw(settings):
        calls = []

        def send(command):
            calls.append(command)
            lua.execute(command.removeprefix("/sc "))
            return lua.globals().reply

        def sample():
            return intermediate_scaling.live_intermediate_demand(SimpleNamespace(command=send),
                                                                 "nauvis", "player", "copper-cable")

        with use_session_config(OperationSessionConfig(batch_intermediate_demand=settings.ops_batch_intermediate_demand)):
            lua.globals().a.status = 1
            first = sample()
            lua.globals().a.status = 3
            second = sample()
            return (first, second), len(calls)

    expected, single = draw(control)
    observed, batched = draw(treatment)
    assert expected == observed and expected[0] > expected[1] > 0
    assert (single, batched) == (28, 2)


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
