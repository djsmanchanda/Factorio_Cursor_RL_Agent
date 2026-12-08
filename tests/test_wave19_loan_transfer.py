# Path: tests/test_wave19_loan_transfer.py | Purpose: Replay Wave 18 loan transfers and protect donor ownership.

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder, live_base
from training.laya_ops_runner import named_prerequisites


pytestmark = [pytest.mark.deterministic, pytest.mark.lua]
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
        function add_storage(name,amount,x)
          local inv=inventory();inv.insert{name=name,count=amount}
          chest(x,45.5,'storage-chest','storage',99,{
            get_logistic_point=function() return {targeted_items_pickup={},
              logistic_network={network_id=2}} end},inv)
        end
        function add_ghost(name,amount)
          entity(80,45.5,'entity-ghost','entity-ghost',100,{
            ghost_prototype={items_to_place_this={{name=name,count=amount}}}})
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


def test_transferable_stock_excludes_another_requester(cells, monkeypatch):
    cells.lua.execute("advanced.chest.insert{name='copper-cable',count=48};add_storage('copper-cable',5,80)")
    identity = builder._loan_cell_identity(cells.pole)
    row = live_base.observe_loan_cell(cells.client, SURFACE, FORCE, identity, 40, [CABLE],
                                      across_networks=True)["items"][CABLE]
    assert (row["aggregate"], row["transferable"], row["source_free"], row["reachable"]) == (53, 5, 5, 0)
    monkeypatch.setattr(live_base, "network_item_count", lambda *_: 0)
    builder._emit_loan_cell_telemetry(cells.client, SURFACE, FORCE, cells.pole,
                                     SimpleNamespace(recipe=POLE), {}, 40, cells.messages.append)
    assert "net copper-cable=53" in cells.messages[-1]
    assert "transferable copper-cable=5 | locked copper-cable=48" in cells.messages[-1]


@pytest.mark.parametrize("inventory,count", [("chest", 48), ("input", 6)])
def test_starved_donor_supplies_the_receiving_loan_and_keeps_a_craft(cells, inventory, count):
    cells.lua.execute(f"advanced.{inventory}.insert{{name='copper-cable',count={count}}}")
    cells.service()
    assert cells.world.advanced[inventory].get_item_count(CABLE) == count - 2
    assert cells.world.pole.chest.remove(cells.lua.table_from({"name": CABLE, "count": 2})) == 2
    assert len(cells.moves) == 1
    assert "LOAN INPUT RECLAIMED: 2 copper-cable" in cells.messages[-1]


@pytest.mark.parametrize("scoped", [False, True], ids=["default", "scoped-recovery"])
def test_electronic_circuit_donor_unblocks_the_advanced_circuit_operation(cells, monkeypatch, scoped):
    recipe = "fast-inserter"
    donor = builder.MallBootstrapLoan("inserter", recipe, 20, "left", (36.5, 53.5), recipe,
                                    step_recipe=recipe, machine_unit=30, requester_unit=31)
    monkeypatch.setitem(builder.LINE_RECIPES, recipe, {"ingredients": [CIRCUIT, "inserter"], "amounts": [2, 1]})
    loan = replace(cells.advanced, step_baseline_finished=40, step_required_crafts=12)
    monkeypatch.setattr(builder, "active_bootstrap_loans", lambda *_: (loan, donor))
    cells.world.donor = cells.world.cell(53.5, recipe, donor.live_group, 30,
                                       cells.lua.table_from([CIRCUIT, "inserter"]))
    cells.lua.execute("""
        advanced.chest.insert{name='copper-cable',count=48}
        donor.chest.insert{name='electronic-circuit',count=26}
    """)
    monkeypatch.setattr(builder, "_LOAN_INPUT_RECOVERY_ENABLED", scoped)
    monkeypatch.setattr(builder, "_BOOTSTRAP_LOAN_PROGRESS_REVISION", 0)
    monkeypatch.setattr(builder, "_missing_chemical_ladder_predecessor", lambda *_: None)
    monkeypatch.setattr(builder, "_bootstrap_loan_step_decision", lambda *a, **_k: (
        loan, False, False, 12, builder.MallBootstrapStep(ADVANCED, 12, 12),
    ))
    monkeypatch.setattr(builder, "_bootstrap_loan_products_finished", lambda _c, _s, cell: (
        cells.world.advanced.machine.products_finished if cell == loan else 40
    ))
    monkeypatch.setattr(builder, "_bootstrap_loan_poll_seconds", lambda: 0)
    monkeypatch.setattr(builder, "is_fast_execution", lambda: True)
    monkeypatch.setattr(builder, "_deliver_cell_ingredients", lambda *_: pytest.fail("unverified provider staging"))

    def craft_waiting_recipe(_label):
        cells.lua.execute("""
            if advanced.chest.get_item_count('electronic-circuit')>=2 then
              assert(advanced.chest.remove{name='copper-cable',count=4}==4)
              assert(advanced.chest.remove{name='electronic-circuit',count=2}==2)
              advanced.machine.products_finished=advanced.machine.products_finished+1
            end
        """)

    monkeypatch.setattr(builder, "consume_wait", craft_waiting_recipe)
    builder._submit_bootstrap_loan(cells.client, object(), SURFACE, FORCE, loan, cells.messages.append)
    if not scoped:
        builder._submit_bootstrap_loan(cells.client, object(), SURFACE, FORCE, loan, cells.messages.append)
    assert cells.world.donor.chest.get_item_count(CIRCUIT) == 24
    assert cells.world.advanced.machine.products_finished == 41
    assert any("LOAN INPUT RECLAIMED: 2 electronic-circuit" in line for line in cells.messages)


@pytest.mark.parametrize("unblock", ["machine.status=5", "machine.crafting_progress=0.5",
                                     "machine.products_finished=41",
                                     "point.targeted_items_deliver={{name='electronic-circuit',count=2}}"])
def test_transfer_rechecks_that_the_donor_has_not_resumed_since_the_read(cells, monkeypatch, unblock):
    cells.lua.execute("advanced.chest.insert{name='copper-cable',count=48}")
    observe = live_base.loan_donor_input_count

    def progress_after_read(*args):
        count = observe(*args)
        cells.lua.execute(f"advanced.{unblock}")
        return count

    monkeypatch.setattr(live_base, "loan_donor_input_count", progress_after_read)
    with pytest.raises(builder.ProductionPrerequisiteDeferred):
        cells.service()
    assert len(cells.moves) == 1
    assert cells.world.advanced.chest.get_item_count(CABLE) == 48
    assert cells.world.pole.chest.get_item_count(CABLE) == 0


def test_reclaim_respects_a_pending_construction_bill_before_dispatch(cells):
    cells.lua.execute("advanced.chest.insert{name='copper-cable',count=6};add_ghost('copper-cable',2)")
    with pytest.raises(builder.ProductionPrerequisiteDeferred) as result:
        cells.service()
    row = result.value.details["inputs"][CABLE]
    assert (row["reclaimable"], row["sourceable"]) == (2, 0)
    assert not cells.moves
    assert cells.world.advanced.chest.get_item_count(CABLE) == 6


def test_locked_electronic_circuits_surface_a_supplier_need_without_dispatch(cells):
    cells.lua.execute("""
        advanced.chest.insert{name='copper-cable',count=48}
        pole.chest.insert{name='electronic-circuit',count=26}
    """)
    for _ in range(2):
        with pytest.raises(builder.ProductionPrerequisiteDeferred) as result:
            cells.service(cells.advanced)
        signal = result.value
        assert signal.code == "mall_loan_input_unavailable"
        assert "electronic-circuit: stock_outside_owner_scope" in str(signal)
        assert signal.details["blocked_inputs"] == {CIRCUIT: 2}
        row = signal.details["inputs"][CIRCUIT]
        assert (row["net"], row["transferable"], row["locked"], row["sourceable"]) == (26, 0, 26, 0)
        assert row["reason"] == "stock_outside_owner_scope"
    assert not cells.moves
    demand = named_prerequisites([{"operation": "produce", "params": {"item": ADVANCED}, "ok": False,
                                   "details": signal.details, "code": signal.code, "blocker_stock": {CIRCUIT: 26}}])
    assert demand[CIRCUIT]["target"] == 28
