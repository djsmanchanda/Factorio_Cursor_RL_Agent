# Path: tests/test_laya_plan_reads_lua.py | Purpose: Check scoped plan reads and sparse terrain sampling in the saved-world Lua.

from pathlib import Path

import pytest

from training.laya_saved_world import SavedWorldAdapter


@pytest.fixture
def lua():
    runtime = pytest.importorskip("lupa").LuaRuntime()
    adapter = object.__new__(SavedWorldAdapter)
    adapter.lua_source = Path("training/laya_saved_world.lua").read_text()
    runtime.execute("""
        surface, force = {}, {}
        game = {tick=42, tick_paused=true, ticks_to_run=0, surfaces={nauvis=surface}, forces={player=force}}
        defines = {entity_status={}, inventory={chest=1}, direction={north=0}}
        script = {active_mods={}}
        function read(request)
    """ + adapter._stripped_lua_source() + "\nend")
    return runtime


def test_inspection_reads_only_requested_centers_and_prefers_built(lua):
    lua.execute("""
        local function belt(x)
          return {name="transport-belt",position={x=x,y=0},type="transport-belt"}
        end
        local function ghost(x)
          return {name="entity-ghost",ghost_name="transport-belt",type="entity-ghost",position={x=x,y=0}}
        end
        surface.find_entities_filtered=function(q)
          assert(q.force==force and q.position and q.radius)
          local x=q.position.x
          if x==1 then return {ghost(x),belt(x)} end
          if x==2 then return {ghost(x)} end
          return {belt(x+0.01)}
        end
        local actions={}
        for x=1,3 do actions[x]={entity="transport-belt",position={x=x,y=0}} end
        local r=read{inspect={phases={{actions=actions}}}}
        assert(r.built==1 and r.pending==1 and r.missing==1)
    """)


def test_validation_reads_live_reservations_without_a_catalog_or_terrain(lua):
    lua.execute("""
        local net={network_id=1,all_construction_robots=2}
        local port={type="roboport",name="roboport",logistic_network=net,position={x=0,y=0},energy=1,
                    prototype={construction_radius=25,logistic_radius=10}}
        local proto={items_to_place_this={{name="transport-belt",count=1}}}
        prototypes={entity={["transport-belt"]=proto}}
        local ghost={name="entity-ghost",type="entity-ghost",position={x=1,y=1},ghost_prototype=proto}
        local stock=1
        local chest={type="logistic-container",name="storage-chest",prototype={logistic_mode="storage"},
                     logistic_network=net,get_inventory=function()
                       return {get_contents=function() return {["transport-belt"]=stock} end}
                     end}
        surface.find_entities_filtered=function(q)
          assert(q.force==force)
          if q.position then return {} end
          assert(type(q.type)=="table")
          return {ghost,chest,port}
        end
        surface.can_place_entity=function() return true end
        local action={entity="transport-belt",action_type="place_ghost",position={x=5,y=0}}
        local request={bounds={x_min=-20,y_min=-20,x_max_exclusive=20,y_max_exclusive=20},
          candidates={{network="1",option_id="belt",plan={phases={{actions={action}}}}}}}
        assert(read(request).validations.belt.reason=="item_shortfall:transport-belt")
        stock=2
        assert(read(request).validations.belt.bill["transport-belt"]==1)
        surface.can_place_entity=function() return false end
        assert(read(request).validations.belt.reason=="collision")
        action.position.x=19
        assert(read(request).validations.belt.reason=="scope")
    """)


def test_sparse_survey_preserves_order_at_group_edges_and_partial_bounds(lua):
    lua.execute("""
        game.players={}
        force.technologies,force.recipes={},{}
        prototypes={entity={},item={}}
        local function zero() return 0 end
        force.get_item_production_statistics=function() return {get_input_count=zero,get_output_count=zero} end
        local points={{-37.5,30.5},{-9.5,-37.5},{-5.5,-5.5},{30.5,30.5}}
        local function contains(box,p)
          return p[1]>=box[1][1] and p[1]<=box[2][1] and p[2]>=box[1][2] and p[2]<=box[2][2]
        end
        surface.count_entities_filtered=function(q)
          for _,p in ipairs(points) do if contains(q.area,p) then return 1 end end
          return 0
        end
        local samples=0
        surface.find_entities_filtered=function(q)
          if q.force then return {} end
          samples=samples+1
          for i,p in ipairs(points) do
            if contains(q.area,p) then return {{name="iron-ore",amount=i}} end
          end
          return {}
        end
        local r=read{bounds={x_min=-40,y_min=-40,x_max_exclusive=33,y_max_exclusive=33}}
        assert(#r.resources==#points and samples<18*18)
        for i,p in ipairs(points) do
          local row=r.resources[i]
          assert(row.position.x==p[1] and row.position.y==p[2] and row.remaining==i)
        end
    """)
