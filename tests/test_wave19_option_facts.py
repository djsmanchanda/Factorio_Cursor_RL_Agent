# Path: tests/test_wave19_option_facts.py | Purpose: Verify packet funding and physical supply evidence without a live world.

import json
from copy import deepcopy

import pytest

from orchestrator import foundation_capacity
from training.laya_factory_status import compact_status, compile_status, local_production, physical_supply
from training.laya_guided_policy import GuidedPolicy
from training.laya_ops_runner import add_construction_packet_facts, construction_packets, run

pytestmark = pytest.mark.training


@pytest.fixture
def native_lua():
    lua = pytest.importorskip("lupa").LuaRuntime()
    lua.execute("helpers={}; rcon={}")
    lua.globals().helpers.json_to_table = lambda raw: lua.table_from(json.loads(raw), recursive=True)

    def decode(value):
        if not hasattr(value, "items"):
            return value
        values = dict(value.items())
        if values and values.keys() == set(range(1, len(values) + 1)):
            return [decode(values[i]) for i in range(1, len(values) + 1)]
        return {key: decode(row) for key, row in values.items()}

    return lua, decode


def test_native_machine_samples_identify_working_gate_full_outlet_and_dead_grid(native_lua):
    lua, decode = native_lua
    lua.execute("""
local f={}
local function grid(id,generation,demand)
  return {id=id,parent_network={flow_last_tick={
    primary_output=generation,primary_output_usage=1,
    secondary_output=0,secondary_output_usage=0,solar_output=0,solar_output_usage=0,
    tertiary_output=0,tertiary_output_usage=0,maximum_production=generation,
    primary_demand=demand,primary_demand_usage=generation/demand,
    secondary_demand=0,secondary_demand_usage=0,consumption_satisfaction=generation/demand}}}
end
local live,dead=grid(10,120,120),grid(20,0,100)
local recipe={name='copper-cable',products={{name='copper-cable',type='item',amount=2}}}
defines={entity_status={working=1,disabled_by_control_behavior=2,
  full_output=3,no_power=4,waiting_for_space_in_destination=5}}
machines,arms={},{}
for n=1,4 do
  local status=n
  local full=n==3
  local line={get_item_count=function() return full and 4 or 1 end,
              can_insert_at_back=function() return not full end}
  local belt={unit_number=100+n,position={x=n,y=5},name='transport-belt',type='transport-belt',force=f,
              get_max_transport_line_index=function() return 2 end,
              get_transport_line=function() return line end}
  local electricity=n==4 and dead or live
  local e={unit_number=n,position={x=n,y=1},type='assembling-machine',status=status,
           electric_network=electricity,is_connected_to_electric_network=function() return n<4 end,
           products_finished=10,productivity_bonus=0,get_recipe=function() return recipe end,
           to_be_deconstructed=function() return false end}
  e.get_output_inventory=function() return {get_item_count=function() return n==3 and 20 or 0 end} end
  machines[n]=e
  local arm={unit_number=200+n,position={x=n,y=3},status=full and 5 or status,
    pickup_target=e,drop_target=belt,electric_network=electricity,
    is_connected_to_electric_network=e.is_connected_to_electric_network,held_stack={valid_for_read=false}}
  arms[n]={arm}
end
game={tick=100,surfaces={nauvis={find_entities_filtered=function(q)
  if q.type=='inserter' then return arms[q.position.x] end
  return machines
end}},forces={player=f}}
""")

    def survey(body):
        return {"ok": True, "value": decode(lua.execute(body))}

    previous = foundation_capacity.production_survey(survey, "nauvis", "player", {"copper-cable"})
    lua.execute("game.tick=160; machines[1].products_finished=12")
    sample = foundation_capacity.production_survey(survey, "nauvis", "player", {"copper-cable"})
    local = local_production(sample, previous)
    rows = {row["unit"]: row for row in local["machines"]["copper-cable"]}
    assert local["window_ticks"] == 60
    assert {unit: row["status"] for unit, row in rows.items()} == {
        1: "working", 2: "disabled_by_control_behavior", 3: "full_output", 4: "no_power",
    }
    assert [(rows[n]["craft_delta"], rows[n]["delivery_delta"]) for n in range(1, 5)] == [
        (2, 4), (0, 0), (0, 0), (0, 0),
    ]
    for unit, row in rows.items():
        arm, = row["inserters"].values()
        assert arm["outlet"]["unit"] == 100 + unit
        assert arm["grid"] == row["grid"]
        assert [lane["entry_open"] for lane in arm["outlet"]["lanes"]] == [unit != 3] * 2
        if unit == 3:
            assert arm["status"] == "waiting_for_space_in_destination"
            assert [lane["items"] for lane in arm["outlet"]["lanes"]] == [4, 4]
    assert rows[1]["grid"] == rows[2]["grid"] == rows[3]["grid"] == "10"
    assert rows[4]["grid"] == "20"
    assert local["grids"]["10"]["generation_w"] == local["grids"]["10"]["delivered_load_w"] == 7200
    assert local["grids"]["20"]["generation_w"] == local["grids"]["20"]["satisfaction"] == 0
    assert local["grids"]["20"]["requested_load_w"] == 6000
    assert local["grids"]["20"]["has_generation"] is False
    assert rows[4]["inserters"]["204"]["status"] == "no_power"
    # A replacement belt does not inherit the former outlet's delivery delta.
    sample["machines"]["1"]["inserters"]["201"]["outlet"]["unit"] = 500
    row = next(row for row in local_production(sample, previous)["machines"]["copper-cable"] if row["unit"] == 1)
    assert row["craft_delta"] == 2 and row["delivery_delta"] is None

    lua.execute("""
    game.tick=220
    local flow=machines[1].electric_network.parent_network.flow_last_tick
    flow.primary_output=60
    flow.primary_demand_usage=0.5
    flow.consumption_satisfaction=0.5
    """)
    joined = foundation_capacity.production_survey(survey, "nauvis", "player", {"copper-cable"})
    assert joined["machines"]["1"]["grid"] == "10"
    grid = joined["grids"]["10"]
    assert grid["has_generation"] and grid["satisfaction"] == 0.5
    assert grid["generation_w"] == grid["delivered_load_w"] == 3600
    assert grid["requested_load_w"] == 7200


def test_native_ore_trace_counts_live_and_dead_drills_by_drop_belt(native_lua, monkeypatch):
    lua, decode = native_lua
    lua.execute("""
local f={mining_drill_productivity_bonus=0}
local function belt(n)
  local line={get_item_count=function() return n end,can_insert_at_back=function() return n~=2 end}
  return {unit_number=n,position={x=n,y=0},type='transport-belt',force=f,valid=true,
          belt_neighbours={inputs={}},to_be_deconstructed=function() return false end,
          get_max_transport_line_index=function() return 2 end,get_transport_line=function() return line end}
end
local inlet,first,second,unconnected=belt(10),belt(1),belt(2),belt(3)
inlet.belt_neighbours.inputs={first,second}
local belts={[10]=inlet,[1]=first,[2]=second,[3]=unconnected}
local function drill(x,status)
  return {drop_position={x,0},status=status,active=true,
          mining_target={name='copper-ore',prototype={mineable_properties={mining_time=1}}},
          prototype={mining_speed=0.5},to_be_deconstructed=function() return false end}
end
defines={entity_status={working=1,waiting_for_space_in_destination=2,no_power=3}}
local drills={drill(1,1),drill(1,3),drill(2,2),drill(3,1)}
game={tick=60,surfaces={nauvis={find_entities_filtered=function(q)
  if q.name then return {{to_be_deconstructed=function() return false end}} end
  if q.type=='mining-drill' then return drills end
  return {belts[q.position[1]]}
end}},forces={player=f}}
""")
    replies = []
    lua.globals().helpers.table_to_json = lambda value: json.dumps(decode(value))
    lua.globals().rcon.print = replies.append

    def command(_client, body):
        lua.execute(body)
        return replies.pop()

    monkeypatch.setattr(foundation_capacity.live_base, "run_silent_command", command)
    requests = {"copper-plate": {
        "ore": "copper-ore", "inputs": [(10, 0)], "machine": "electric-furnace",
        "furnaces": [(8, 1)], "observe_outlets": True,
    }}
    drills, rate, local = foundation_capacity.connected_ore(None, "nauvis", "player", requests)["copper-plate"]
    assert (drills, rate) == (2, 1)
    assert local["tick"] == 60 and local["ore"] == "copper-ore"
    assert set(local["outlets"]) == {"1", "2"}
    assert local["outlets"]["1"]["drill_statuses"] == {"working": 1, "no_power": 1}
    assert local["outlets"]["1"]["drills"] == 2
    assert local["outlets"]["2"]["available_drills"] == 1
    assert all(not lane["entry_open"] for lane in local["outlets"]["2"]["lanes"])


@pytest.fixture
def packet_fixture():
    item = "medium-electric-pole"
    owner = "dedicated_copper_feed"
    option = {"option_id": "op.scale.chemical-science-pack.1", "family": "scale_production",
              "need_id": "science-line:chemical-science-pack", "product": "chemical-science-pack",
              "params": {"item": "chemical-science-pack", "machines": 1}, "features": {}}
    ghost = {"entity": item, "item": item, "position": [30, 12], "network_id": 4,
             "can_revive": True, "construction_covered": True, "items_in_transit": 0}
    receipt = {"ok": False, "code": "material_shortage", "operation": option["family"], "tick": 100,
               "need_id": option["need_id"], "params": dict(option["params"]),
               "details": {"stage": owner, "required": {item: 8}, "available": {item: 4},
                           "diagnostics": [ghost]}}
    wait = {"option_id": "wait", "family": "wait", "need_id": "wait", "params": {}, "features": {}}
    menu = {"options": [option, wait], "needs": [{"need_id": option["need_id"], "condition": "available",
                                                "options": [option["option_id"]]}]}
    economics = {"projects": {owner: {"active": True, "required": {item: 8}, "reserved": {item: 5},
                                     "missing": {item: 3}},
                              "other": {"active": True, "reserved": {item: 42}}}}
    local = {"tick": 180, "window_ticks": 60, "machines": {item: [
        {"unit": 9, "position": {"x": 18, "y": 20}, "status": "working", "craft_delta": 1, "delivery_delta": 2,
         "inserters": {"21": {"role": "output", "outlet": {"provider_network": "4"}}}},
        {"unit": 10, "position": {"x": 38, "y": 20}, "status": "working", "craft_delta": 3, "delivery_delta": 6,
         "inserters": {"22": {"role": "output", "outlet": {"provider_network": "5"}}}},
    ]}}
    facts = {"networks": {"4": {"items": {item: 2}, "reserved": {item: 1}}, "5": {"items": {item: 42}}}}
    return item, menu, receipt, economics, local, facts, ghost


@pytest.mark.parametrize("case", ["filling", "starved", "placement"])
def test_packet_row_proves_filling_starvation_and_a_funding_independent_placement(packet_fixture, case):
    item, menu, receipt, economics, local, facts, ghost = packet_fixture
    if case == "starved":
        local["machines"][item][0].update(status="item_ingredient_shortage", craft_delta=0, delivery_delta=0)
    else:
        ghost["items_in_transit"] = 1
        ghost["can_revive"] = case != "placement"
    packets = construction_packets(menu, [receipt], economics)
    add_construction_packet_facts(menu, packets, local, facts, lambda targets: {
        "window": {"start_tick": 181, "end_tick": 182}, "ghosts": [ghost],
    })
    row = menu["options"][0]["construction_packet"]
    assert row["unreserved_bill"] == {item: 3}
    assert row["bill_basis"] == "reservation"
    supply = row["supply"][item]
    assert supply["destination_networks"] == ["4"]
    assert supply["observed_stock"] == {"4": {"stock": 2, "ghost_reserved": 1}}
    working, unreachable = supply["suppliers"]
    assert working["reaches_packet"] is True and unreachable["reaches_packet"] is False
    assert supply["in_transit"] == (0 if case == "starved" else 1)
    if case == "starved":
        assert working["status"] == "item_ingredient_shortage"
        assert working["craft_delta"] == working["delivery_delta"] == 0
    else:
        assert working["delivery_delta"] == 2 and working["craft_delta"] == 1
    if case == "placement":
        assert row["placement"] == "native_ghost_collision" and row["funding_can_resolve_placement"] is False
    else:
        assert row["placement"] is None and row["funding_can_resolve_placement"] is None


def test_packet_does_not_claim_reachability_or_reuse_a_receipt_for_another_request(packet_fixture):
    item, menu, receipt, _, local, facts, ghost = packet_fixture
    receipt["details"]["diagnostics"] = []
    receipt["details"]["material_allocation"] = {item: {"plan_required": 5, "allocatable": 2}}
    packets = construction_packets(menu, [receipt], {})
    add_construction_packet_facts(menu, packets, local, facts)
    packet = menu["options"][0]["construction_packet"]
    assert packet["bill_basis"] == "last_attempt" and packet["bill_tick"] == 100
    assert packet["unreserved_bill"] == {item: 3}
    assert packet["supply"][item]["destination_networks"] is None
    assert packet["supply"][item]["in_transit"] is None
    assert all(row["reaches_packet"] is None for row in packet["supply"][item]["suppliers"])
    menu["options"][0]["params"]["machines"] = 2
    assert construction_packets(menu, [receipt], {}) == {}


def test_new_facts_preserve_the_options_and_guided_distribution(packet_fixture):
    _, menu, receipt, economics, local, facts, _ = packet_fixture
    original = deepcopy(menu)
    board = compile_status({"recipes": {
        "copper-cable": {"product_amount": 2, "energy_ticks": 30,
                         "ingredients": [{"name": "copper-plate", "amount": 1}]},
        "copper-plate": {"product_amount": 1, "energy_ticks": 192,
                         "ingredients": [{"name": "copper-ore", "amount": 1}]},
    }}, {"copper-cable": 14.0833})
    old = compact_status(board, limit=0)
    observed = compact_status(board, limit=0, physical=physical_supply(board, local, None))
    assert observed["physical_supply"]["rates"]["copper-cable"]["goal_required_per_s"] == 14.0833
    assert observed["physical_supply"]["rates"]["copper-ore"]["required_per_s"] == pytest.approx(7.04165)
    add_construction_packet_facts(menu, construction_packets(menu, [receipt], economics), local, facts)
    assert [option["option_id"] for option in menu["options"]] == [option["option_id"] for option in original["options"]]
    assert menu["needs"] == original["needs"]
    policy = GuidedPolicy(5, preferences={"test": [{"when": {"family": "scale_production"}, "weight": 7}]})
    state = {"guidelines": [{"rule_id": "test"}], "observation_digest": {"factory_status": old}}
    before = policy.distribution(state, original)
    state["observation_digest"]["factory_status"] = observed
    assert policy.distribution(state, menu) == before
    assert {row["weight"] for row in before} == {1, 7}


def test_runner_persists_packet_facts_on_the_existing_operation_row(tmp_path):
    class World:
        tick = 120

        def query(self):
            return {"tick": self.tick, "production": {}, "consumption": {}, "machines": [], "networks": {},
                    "ports": [], "recipes": {}}

        def advance(self, ticks):
            self.tick += ticks

    class Session:
        def close(self):
            pass

    class ChooseWait(GuidedPolicy):
        def choose(self, state, menu):
            return {"option_id": "wait.300", "need_id": "wait", "probability": 1, "rules": []}

    carried = [
        {"operation": "starter", "params": {"recipe": item}, "ok": True}
        for item in ("iron-plate", "copper-plate")
    ]
    carried.append({"operation": "foundation", "params": {"recipe": "iron-plate"},
                    "ok": False, "code": "material_shortage", "tick": 100,
                    "details": {"stage": "iron_packet", "required": {"transport-belt": 4}, "available": {}}})
    run(World(), ChooseWait(1), journal=tmp_path / "journal.jsonl", decisions=1, measure_ticks=300,
        seed=1, run_id="packets", session=Session(), carried=carried)
    recorded = json.loads((tmp_path / "decision-states.jsonl").read_text())
    packet, = (row["construction_packet"] for row in recorded["options"]
               if row["option_id"] == "op.foundation.iron-plate")
    assert packet["name"] == "iron_packet" and packet["unreserved_bill"] == {"transport-belt": 4}
    assert packet["supply"]["transport-belt"]["in_transit"] is None
    assert "physical_supply" in recorded["state"]["observation_digest"]["factory_status"]
