# Path: tests/test_mall_inputs.py | Purpose: Follow only observed input shortages through real requester and supplier links.
import json

import pytest

from orchestrator.foundation_capacity import production_survey
from orchestrator.mall_inputs import diagnose, summary

CELLS = [dict(unit_number=i, recipe=name, requester_unit_number=100+i, requester_position=[i, 1],
              side="left", position=[i, 0], loaned=i == 1)
         for i, name in enumerate(("splitter", "electronic-circuit", "copper-cable"), 1)]


def plain(table):
    if not hasattr(table, "items"):
        return table
    keys = list(table.keys())
    if sorted(keys) == list(range(1, len(keys)+1)):
        return [plain(table[i+1]) for i in range(len(keys))]
    return {key: plain(value) for key, value in table.items()}


@pytest.fixture
def survey():
    lua = pytest.importorskip("lupa").LuaRuntime()
    lua.globals().parse = lambda text: lua.table_from(json.loads(text), recursive=True)
    lua.execute("""
    helpers={json_to_table=parse}
    defines={entity_status={working=1,item_ingredient_shortage=2,no_power=3,full_output=4,disabled_by_control_behavior=5},
             inventory={crafter_input=1,chest=2},logistic_member_index={logistic_container=1}}
    local function alive() return false end
    local f={}
    net={network_id=7,get_item_count=function() return 0 end}
    machines,arms,chests,points={},{},{},{}
    local function machine(id,item,part,amount,have,status)
      local recipe={name=item,products={{name=item}},ingredients={{name=part,amount=amount,type='item'}}}
      local m={type='assembling-machine',force=f,position={x=id,y=0},status=status,unit_number=id,
        get_recipe=function() return recipe end,to_be_deconstructed=alive,
        get_inventory=function() return {get_item_count=function() return have end} end}
      machines[id]=m
      points[id]={logistic_network=net,targeted_items_deliver={}}
      local c={unit_number=100+id,name='requester-chest',force=f,to_be_deconstructed=alive,
        get_logistic_point=function() return points[id] end,
        get_inventory=function() return {get_item_count=function() return 0 end,get_insertable_count=function() return 100 end} end,
        get_logistic_sections=function() return {sections={{active=true,filters_count=1,
          get_slot=function() return {value={name=part},min=10} end}}} end}
      chests[id]=c
      local provider={force=f,type='logistic-container',name='passive-provider-chest',unit_number=200+id,
                      to_be_deconstructed=alive,prototype={logistic_mode='passive-provider'},logistic_network=net}
      arms[id]={{unit_number=300+id,status=1,pickup_target=c,drop_target=m,to_be_deconstructed=alive,
                 held_stack={valid_for_read=false}},
                {unit_number=400+id,status=1,pickup_target=m,drop_target=provider,to_be_deconstructed=alive}}
    end
    machine(1,'splitter','electronic-circuit',5,2,2)
    machine(2,'electronic-circuit','copper-cable',3,0,2)
    machine(3,'copper-cable','copper-plate',1,0,2)
    machine(4,'copper-plate','copper-ore',1,0,3)
    local function find(q)
      if q.type=='mining-drill' then
        return {{mining_target={name='copper-ore'},status=3,to_be_deconstructed=alive}}
      end
      if q.type=='inserter' then return arms[q.position.x] end
      return machines
    end
    game={tick=1234,forces={player=f},surfaces={nauvis={find_entities_filtered=find}}}
    """)

    def read(change=""):
        lua.execute(change)
        sample = production_survey(lambda body: {"ok": True, "value": plain(lua.execute(body))},
                                   "nauvis", "player", set(), mall_cells=CELLS)
        assert sample["tick"] == 1234 and not sample["machines"]
        return diagnose(sample, CELLS, [{"current_recipe": "splitter", "making": "conveyor",
                                        "requester_position": [1, 1], "side": "left"}])
    return read


@pytest.mark.lua
def test_native_trace_reads_all_levels_in_one_sample_and_separates_delivery(survey):
    result = survey()
    assert result["tick"] == 1234 and result["starved"] == 3 and result["unknown"] == 0
    assert result["slots"][0]["order"] == "conveyor"
    path, = result["slots"][0]["paths"]
    assert "electronic-circuit 2/5" in path and "copper-cable 0/3" in path and "copper-plate #4 (no power)" in path
    assert result["machines"]["1"]["missing"][0]["requested"] == 10
    assert path in summary(result)
    result = survey("points[1].targeted_items_deliver={{name='electronic-circuit',count=3}}")
    assert "delivery targeted, arrival unverified" in result["slots"][0]["paths"][0]
    assert "copper" not in result["slots"][0]["paths"][0]
    assert result["slots"][1]["paths"]


@pytest.mark.lua
@pytest.mark.parametrize("change,reason", [
    ("points[1].logistic_network=nil", "requester outside logistics"),
    ("arms[1][1].status=3", "input inserter unpowered"),
    ("arms[1][1].status=5", "input inserter disabled by control behavior"),
    ("arms[2][2].status=3", "output inserter unpowered"),
    ("chests[1].unit_number=500", "requester link unverified"),
    ("arms[2][2].drop_target.logistic_network={network_id=10}", "provider outside requester network"),
    ("net.get_item_count=function() return 5 end", "network stocked"),
    ("arms[2][2].drop_target={force=game.forces.player,name='transport-belt'}", "no direct provider link"),
    ("chests[1].get_logistic_sections=function() return {sections={}} end", "no active request"),
    ("arms[1][1].held_stack={valid_for_read=true,name='electronic-circuit',count=3}", "in inserter hand"),
    ("chests[1].get_inventory=function() return {get_item_count=function() return 3 end,get_insertable_count=function() return 0 end} end", "stock at requester"),
    ("chests[1].get_inventory=function() return {get_item_count=function() return 0 end,"
     "get_insertable_count=function() return 0 end} end", "no requester space for item"),
    ("table.insert(arms[1],arms[1][1])", "requester link unverified"),
    ("machines[2].status=1", "working"),
    ("machines[2].status=4", "full output"),
    ("machines[2].get_recipe().ingredients[1].name='splitter'; chests[2].get_logistic_sections=function() return nil end", "cycle at #1"),
])
def test_native_local_waits_and_boundaries(survey, change, reason):
    result = survey(change)
    path, = result["slots"][0]["paths"]
    assert reason in path
    if reason != "no direct provider link":
        assert "copper-plate" not in path


@pytest.mark.lua
def test_stale_or_broken_read_is_unknown_and_preserves_other_slots(survey):
    for change in ("chests[1].get_inventory=nil", "machines[1].get_recipe().name='other'"):
        result = survey(change)
        assert result["unknown"] == 1 and not result["slots"][0]["paths"]
        assert result["slots"][1]["paths"]
    assert diagnose(None, CELLS, [])["available"] is False


def test_runner_persists_slot_observations_with_their_own_tick(tmp_path):
    from tests.test_laya_ops_runner import FakeWorld, FakeSession, GuidedPolicy, run

    class World(FakeWorld):
        runtime = "disposable_saved_world"

        def query(self):
            return dict(super().query(), surface="nauvis", force="player")

        def _read_observation(self, body):
            assert "trace_slots" in body
            return {"ok": True, "value": {"tick": 9876, "machines": {}, "mall": {"machines": {
                "1": {"unit": 1, "current": True, "recipe": "splitter", "status": "item_ingredient_shortage",
                      "missing": [{"item": "gear", "kind": "item", "required": 2, "have": 0}]}}}}}

    class Session(FakeSession):
        def economics(self):
            return {"cells": CELLS[:1], "slots": {"occupied": 1}, "loans": []}

    latest = tmp_path/"status.json"
    log = []
    run(World(), GuidedPolicy(1), journal=tmp_path/"record.jsonl", status_path=latest, decisions=1,
        measure_ticks=300, seed=1, run_id="slots", session=Session(), emit=log.append)
    decision = json.loads((tmp_path/"decision-states.jsonl").read_text())
    trace = decision["state"]["observation_digest"]["mall_economics"]["slots"]["input_trace"]
    assert trace == json.loads(latest.read_text())["mall_inputs"]
    assert trace["tick"] == 9876 and decision["tick"] != trace["tick"]
    assert any("MALL INPUTS" in line and "gear 0/2" in line for line in log)


@pytest.mark.lua
def test_multiple_precursors_and_partial_delivery_keep_separate_upstream_evidence(survey):
    trace = survey("""
      machines[4].status=2
      points[1].targeted_items_deliver={{name='electronic-circuit',count=1}}
      table.insert(machines[1].get_recipe().ingredients,{name='gear',amount=3,type='item'})
      chests[1].get_logistic_sections=function() return nil end
    """)
    first, second = trace["slots"][0]["paths"]
    assert "copper-ore 0/1" in first and "drills observed 1 no power, route unverified" in first
    assert "gear 2/3 (no observed source)" in second
    assert trace["machines"]["1"]["missing"][0]["incoming"] == 1


@pytest.mark.lua
def test_multiple_suppliers_show_the_matching_provider_first(survey):
    trace = survey("""
      machines[4].get_recipe().products[1].name='electronic-circuit'
      arms[2][2].drop_target.logistic_network={network_id=11}
    """)
    first, second = trace["slots"][0]["paths"]
    assert "#4 (no power)" in first
    assert "#2 provider outside requester network" in second


def test_explanation_budget_preserves_other_shortages_and_stops_deep_chains():
    machines = {str(i): {"unit": i, "recipe": "splitter" if i == 1 else f"part-{i}",
                         "status": "no_ingredients", "current": True,
                         "missing": [{"item": f"part-{i+1}", "kind": "item",
                                      "have": 0, "required": 1, "suppliers": [i + 1]}]}
                for i in range(1, 14)}
    parts = machines["1"]["missing"]
    parts[0]["suppliers"] = list(range(2, 14))
    parts.append({"item": "gear", "kind": "item", "have": 1, "required": 2})
    trace = diagnose({"tick": 5, "mall": {"machines": machines}}, CELLS[:1], [])
    paths = trace["slots"][0]["paths"]
    assert paths[0].endswith("depth limit")
    assert "gear 1/2" in paths[1]
    assert trace["limited"] and len(paths) == 9 and paths[-1] == "additional paths omitted"


@pytest.mark.lua
def test_previous_furnace_recipe_uses_wrapped_prototype_as_a_hint_only(survey):
    trace = survey("""
        local furnace=machines[4]
        furnace.type='furnace'
        furnace.previous_recipe={name=furnace.get_recipe(),quality={name='normal'}}
        furnace.get_recipe=function() return nil end
        furnace.status=2
    """)
    assert trace["available"] and not trace["limited"] and not trace["unknown"]
    assert trace["machines"]["4"]["current"] is False
    path, = trace["slots"][0]["paths"]
    assert "copper-plate #4 (previous recipe)" in path and "copper-ore 0/1" in path


@pytest.mark.lua
def test_bad_product_index_does_not_erase_slots(survey):
    trace = survey("machines[4].get_recipe().products=nil")
    assert trace["available"] and trace["limited"] and trace["unknown"] == 0
    assert trace["first_issue"] == {"stage": "products", "unit": 4}
    assert "products #4" in summary(trace)
    assert "copper-plate 0/1 (no observed source)" in trace["slots"][0]["paths"][0]


@pytest.mark.lua
def test_drill_read_error_leaves_machine_observations_intact(survey):
    trace = survey("""
        machines[4].status=2
        local find=game.surfaces.nauvis.find_entities_filtered
        game.surfaces.nauvis.find_entities_filtered=function(q)
            if q.type=='mining-drill' then error('drill unavailable') end
            return find(q)
        end
    """)
    assert trace["first_issue"] == {"stage": "extraction"} and trace["limited"]
    assert trace["available"] and trace["starved"] == 3 and trace["unknown"] == 0
    assert "copper-ore 0/1" in trace["slots"][0]["paths"][0]


@pytest.mark.lua
def test_disabled_supplier_reports_its_own_control_and_coverage(survey):
    trace = survey("""
      machines[2].status=5
      machines[2].get_control_behavior=function()
        return {connect_to_logistic_network=true,circuit_enable_disable=true,
                logistic_condition={condition={first_signal={name='electronic-circuit'},
                                    comparator='<',constant=38},fulfilled=false}}
      end
      game.surfaces.nauvis.find_logistic_network_by_position=function()
        return {network_id=22,get_item_count=function() return 41 end}
      end
    """)
    note = trace["slots"][1]["control_note"]
    assert "electronic-circuit < 38, stock 41 on network 22, condition unmet" in note
    assert "circuit control enabled" in note and note in trace["slots"][0]["paths"][0]
    trace = survey("game.surfaces.nauvis.find_logistic_network_by_position=function() return nil end")
    assert "machine outside logistics" in trace["slots"][1]["control_note"]
    assert "stock 0" not in trace["slots"][1]["control_note"]
    trace = survey("machines[2].get_control_behavior=nil")
    assert trace["first_issue"] == {"stage": "control", "unit": 2}
    assert "disabled by control behavior" in trace["slots"][0]["paths"][0]


def test_targeted_delivery_records_observed_progress_only_for_the_same_requester():
    def sample(tick, stock, crafts, requester=101):
        missing = dict(item="plastic-bar", kind="item", have=0, required=2, incoming=4,
                       network="2", connected=True, network_stock=4800, chest=stock, hand=0)
        machine = dict(unit=1, recipe="advanced-circuit", current=True, status="item_ingredient_shortage",
                       mall=True, requester=requester, arm=50, crafts=crafts, missing=[missing])
        return {"tick": tick, "mall": {"machines": {"1": machine}}}

    def compare(now):
        cells = [dict(unit_number=1, recipe="advanced-circuit")]
        return diagnose(now, cells, [], previous=sample(100, 0, 4))["slots"][0].get("targeted_delivery")
    assert compare(sample(200, 0, 4))["plastic-bar"] == dict(
        window_ticks=100, craft_delta=0, local_stock_delta=0, progress_observed=False)
    assert compare(sample(200, 1, 4))["plastic-bar"]["progress_observed"]
    assert compare(sample(200, 0, 5))["plastic-bar"]["progress_observed"]
    assert compare(sample(200, 1, 4, requester=999)) is None
    assert compare(sample(200, 0, 3)) is None
