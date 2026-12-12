# Path: tests/test_laya_loan_and_supply.py | Purpose: Verify donor input recovery and delivery-gated handoff.

import json
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder, dedicated_science as science
from orchestrator.operation_session import DeterministicSession
from orchestrator.work_state import WorkStateSignal

SURFACE, FORCE = "nauvis", "player"
CABLE, CIRCUIT = "copper-cable", "electronic-circuit"
POLE, ADVANCED = "medium-electric-pole", "advanced-circuit"


@pytest.fixture
def cells(monkeypatch):
    lupa = pytest.importorskip("lupa")
    lua = lupa.LuaRuntime()
    pole = builder.MallBootstrapLoan(CIRCUIT, POLE, 20, "left", (36.5, 45.5), POLE,
                                    step_recipe=POLE, machine_unit=10, requester_unit=11)
    advanced = builder.MallBootstrapLoan("transport-belt", ADVANCED, 12, "left", (36.5, 49.5), ADVANCED,
                                        step_recipe=ADVANCED, machine_unit=20, requester_unit=21)
    monkeypatch.setitem(builder.LINE_RECIPES, POLE, {"ingredients": [CABLE], "amounts": [2]})
    monkeypatch.setitem(builder.LINE_RECIPES, ADVANCED, {"ingredients": [CABLE, CIRCUIT], "amounts": [4, 2]})
    monkeypatch.setattr(builder, "active_bootstrap_loans", lambda *_: (pole, advanced))
    monkeypatch.setattr(builder, "_bootstrap_loan_products_finished", lambda *_: 40)
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", None)

    def to_python(value):
        if lupa.lua_type(value) != "table":
            return value
        if 1 in value:
            return [to_python(item) for item in value.values()]
        return {key: to_python(item) for key, item in value.items()}

    lua.globals().encode = lambda obj: json.dumps(to_python(obj))
    lua.execute("""
        local force={}; local entities={}
        function inventory()
          local counts={}
          return {get_item_count=function(name) return counts[name] or 0 end,
            get_contents=function()
              local rows={}
              for name,count in pairs(counts) do rows[#rows+1]={name=name,count=count} end
              return rows
            end,
            insert=function(stack)
              counts[stack.name]=(counts[stack.name] or 0)+stack.count;return stack.count
            end,
            remove=function(stack)
              local count=math.min(counts[stack.name] or 0,stack.count)
              counts[stack.name]=(counts[stack.name] or 0)-count;return count
            end}
        end
        local function entity(x,y,name,kind,unit,fields)
          fields.position={x=x,y=y};fields.name=name;fields.type=kind
          fields.force=force;fields.unit_number=unit;entities[#entities+1]=fields;return fields
        end
        local function chest(x,y,name,mode,unit,fields,inv)
          fields.prototype={logistic_mode=mode};fields.get_inventory=function() return inv end
          return entity(x,y,name,'logistic-container',unit,fields)
        end
        function cell(y,recipe,group,base,items)
          local requested,output,input=inventory(),inventory(),inventory()
          local point={targeted_items_deliver={},targeted_items_pickup={},logistic_network={
            network_id=1,get_item_count=function() return 0 end}}
          local section={group=group,active=true,filters_count=#items,
                         get_slot=function(i) return {value={name=items[i]}} end}
          local c=chest(36.5,y,'requester-chest','requester',base+1,{
            get_logistic_sections=function() return {sections={section}} end,
            get_logistic_point=function() return point end},requested)
          local m=entity(33.5,y,'assembling-machine-1','assembling-machine',base,{
            get_recipe=function() return {name=recipe} end, status=4, products_finished=40,
            crafting_progress=0,get_inventory=function() return input end,
            get_output_inventory=function() return output end,get_control_behavior=function() end})
          chest(36.5,y-1,'passive-provider-chest','passive-provider',base+2,{
            get_logistic_point=function() return point end},output)
          entity(34.5,y,'inserter','inserter',base+3,{pickup_target=c,drop_target=m})
          return {chest=requested, machine=m, input=input, output=output, point=point}
        end
        local surface={find_entities_filtered=function(q)
          local found={}
          for _,e in ipairs(entities) do
            local kind=not q.type or q.type==e.type
            if type(q.type)=='table' then for _,k in ipairs(q.type) do kind=kind or k==e.type end end
            local pos=q.position
            local near=not pos or (e.position.x-(pos.x or pos[1]))^2
              +(e.position.y-(pos.y or pos[2]))^2<=q.radius^2
            if kind and near and (not q.name or e.name==q.name) then found[#found+1]=e end
          end
          return found
        end}
        game={tick=605535,surfaces={nauvis=surface},forces={player=force}}
        defines={inventory={chest=1,crafter_input=2},logistic_member_index={logistic_container=1},
                 entity_status={item_ingredient_shortage=4,working=5}}
        helpers={table_to_json=encode};rcon={print=function(v) response=tostring(v) end}
    """)
    world = lua.globals()
    world.pole = world.cell(45.5, POLE, pole.live_group, 10, lua.table_from([CABLE]))
    world.advanced = world.cell(49.5, ADVANCED, advanced.live_group, 20, lua.table_from([CABLE, CIRCUIT]))
    moves, messages = [], []

    def command(payload):
        if "loan input transfer rollback failed" in payload:
            moves.append(payload)
        lua.execute(payload.removeprefix("/sc "))
        return world.response

    client = SimpleNamespace(command=command)

    def service(loan=pole):
        builder._report_starved_loan(client, SURFACE, FORCE, loan, SimpleNamespace(recipe=loan.step_recipe),
                                     40, emit=messages.append)

    return SimpleNamespace(world=world, lua=lua, client=client, pole=pole, advanced=advanced,
                           service=service, moves=moves, messages=messages)


@pytest.mark.lua
@pytest.mark.parametrize("progress", [0, 0.5], ids=["starved", "crafting"])
def test_loan_recovery_preserves_donor_crafts_and_committed_pickups(cells, progress):
    donor = cells.world.advanced
    receiver = cells.world.pole
    donor.chest.insert(cells.lua.table_from({"name": CABLE, "count": 7}))
    donor.point.targeted_items_pickup = cells.lua.eval("{{name='copper-cable',count=1}}")
    donor.machine.crafting_progress = progress

    if progress:
        with pytest.raises(builder.ProductionPrerequisiteDeferred) as refused:
            cells.service()
        probe, = refused.value.details["inputs"][CABLE]["donor_probes"]
        assert probe["reason"] == "craft_in_progress"
        assert donor.chest.get_item_count(CABLE) == 7
        assert receiver.chest.get_item_count(CABLE) == 0
        assert not cells.moves
    else:
        cells.service()
        assert donor.chest.get_item_count(CABLE) == 5  # One craft plus the committed pickup.
        assert receiver.chest.get_item_count(CABLE) == 2
        assert len(cells.moves) == 1


def test_shared_supply_keeps_the_standing_provider_until_first_delivery(monkeypatch):
    session = object.__new__(DeterministicSession)
    session.ops_dedicated_science_lines = True
    session.client, session.bridge, session.reference_point = object(), object(), (0, 0)
    session.invocations = SimpleNamespace(require_clear=lambda: None)
    session.emit = lambda _: None

    standing, dedicated = (10.5, 10.5), (20.5, 20.5)
    delivered = False
    calls = []

    def request_dedicated(_session, **params):
        assert params["shared_stock"]
        if delivered:
            return {"details": {"provider": dedicated}}
        raise WorkStateSignal("waiting for first delivery", code="dedicated_science_provider_delivery_wait",
                              state="supply_wait", classification="intended_difficulty")

    def request_mall(_client, _bridge, _surface, _force, item, *_args, **params):
        calls.append((item, params["reuse_standing"]))
        return standing

    monkeypatch.setattr(science, "owns_shared_intermediate", lambda _session, item: item == CABLE)
    monkeypatch.setattr(science, "dedicated_machine_positions", lambda *_: frozenset())
    monkeypatch.setattr(science, "advance_science_line", request_dedicated)
    monkeypatch.setattr(builder, "produce_to_demand", request_mall)

    assert session._production_service(CABLE, stock_target=10) == standing
    delivered = True
    assert session._production_service(CABLE, stock_target=10) == dedicated
    assert calls == [(CABLE, True)]
