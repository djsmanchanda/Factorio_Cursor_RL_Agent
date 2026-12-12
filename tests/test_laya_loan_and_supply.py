# Path: tests/test_laya_loan_and_supply.py | Purpose: Verify donor input recovery and delivery-gated handoff.

import hashlib
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder, dedicated_science as science, live_base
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
        function cell(y,recipe,group,base,items,x,side)
          x=x or 36.5;side=side or -1
          local requested,output,input=inventory(),inventory(),inventory()
          local point={targeted_items_deliver={},targeted_items_pickup={},logistic_network={
            network_id=1,get_item_count=function() return 0 end}}
          local section={group=group,active=true,filters_count=#items,
                         get_slot=function(i) return {value={name=items[i]}} end}
          local c=chest(x,y,'requester-chest','requester',base+1,{
            get_logistic_sections=function() return {sections={section}} end,
            get_logistic_point=function() return point end},requested)
          local m=entity(x+3*side,y,'assembling-machine-1','assembling-machine',base,{
            get_recipe=function() return {name=recipe} end, status=4, products_finished=40,
            crafting_progress=0,get_inventory=function() return input end,
            get_output_inventory=function() return output end,get_control_behavior=function() end})
          local p=chest(x,y+side,'passive-provider-chest','passive-provider',base+2,{
            get_logistic_point=function() return point end},output)
          entity(x+2*side,y,'inserter','inserter',base+3,{pickup_target=c,drop_target=m})
          return {chest=requested,machine=m,input=input,output=output,point=point,provider=p,section=section}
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
@pytest.mark.parametrize("available_in_provider", [False, True])
def test_completed_loan_rechecks_progress_before_reconciling_output(cells, available_in_provider):
    # Wave 23 seed 99602 decision 24 retains this loan tag, scope and expected
    # counter. The later tick, units and advancing counter are replay inputs.
    loan = builder.MallBootstrapLoan(
        "iron-stick", "iron-stick", 1, "right", (42.5, 38.5), "iron-stick",
        step_recipe="iron-stick", step_target_count=1, step_baseline_finished=183,
        step_required_crafts=1, step_minimum_crafts=1, machine_unit=30, requester_unit=31,
    )
    cell = cells.world.cell(38.5, "iron-stick", loan.live_group, 30, cells.lua.table_from(["iron-plate"]), 42.5, 1)
    assert loan.live_group == "mall-bootstrap:v4:iron-stick:iron-stick:1:1:right:iron-stick:1:183:1:1:-"
    cell.machine.products_finished = 193
    # Output in the assembler is genuine pending output, not transferable stock.
    cell.machine.get_output_inventory = cells.lua.eval(
        "function() local inv=inventory();inv.insert{name='iron-stick',count=2};return inv end"
    )
    if available_in_provider:
        cell.output.insert(cells.lua.table_from({"name": "iron-stick", "count": 1}))
    calls = 0

    def command(payload):
        nonlocal calls
        if "local function observe(receipt)" in payload:
            calls += 1
            cells.world.game.tick = 691000 + calls
        return cells.client.command(payload)

    client = SimpleNamespace(command=command)
    if available_in_provider:
        assert builder._reconcile_finished_loan(
            client, SURFACE, FORCE, loan, 192, {}, cells.messages.append,
        ) == (1, 193, None)
    else:
        with pytest.raises(builder.ProductionPrerequisiteDeferred) as waiting:
            builder._reconcile_finished_loan(
                client, SURFACE, FORCE, loan, 192, {}, cells.messages.append,
            )

        assert waiting.value.code == "mall_loan_output_wait"
        assert waiting.value.details["crafts_done"] == 10
        assert waiting.value.details["tick"] == 691002
        assert waiting.value.details["output"]["assembler_output"] == 2
    assert calls == 2
    assert "counter 192 -> 193, ticks 691001 -> 691002, units 30/31/32" in cells.messages[0]
    assert not cells.moves


@pytest.mark.lua
@pytest.mark.parametrize(("first_change", "second_change", "reason"), [
    ("machine.unit_number=19;cell.machine.products_finished=41", "", "machine_identity_changed"),
    ("machine.get_recipe=function() return {name='iron-stick'} end", "", "recipe_changed"),
    ("machine.products_finished=39", "", "craft_counter_changed"),
    ("machine.get_output_inventory=function() end", "", "cell_inventory_missing"),
    ("machine.products_finished=41", "cell.section.active=false", "owned_request_section_changed"),
    ("machine.products_finished=41", "cell.provider.unit_number=19", "provider_identity_changed"),
    ("machine.products_finished=41", "machine.products_finished=42", "craft_counter_changed"),
    ("machine.products_finished=41", "game.tick=game.tick-1", "scope_tick_regressed"),
])
def test_loan_scope_reports_first_refused_guard_and_bounds_recheck(cells, first_change, second_change, reason):
    calls = 0

    def command(payload):
        nonlocal calls
        calls += 1
        change = (first_change, second_change)[calls - 1]
        cells.lua.execute("local cell=pole;local machine=cell.machine;" + change)
        return cells.client.command(payload)

    with pytest.raises(builder.ProductionPrerequisiteDeferred) as refused:
        builder._scoped_loan_inventory(
            SimpleNamespace(command=command), SURFACE, FORCE, cells.pole, 40, [CABLE],
            recheck_on_progress=cells.messages.append,
        )

    assert refused.value.code == "mall_loan_scope_unverified"
    details = refused.value.details
    assert details["counter"] == 40
    assert details["scope_refusal"]["tick"] == 605535
    assert "readback" not in details["scope_refusal"]
    if second_change:
        assert calls == 2
        assert details["scope_refusal"]["reason"] == "craft_counter_changed"
        assert details["scope_refusal"]["products_finished"] == 41
        assert details["scope_recheck"]["reason"] == reason
    else:
        assert calls == 1
        assert details["scope_refusal"]["reason"] == reason
        assert "scope_recheck" not in details
    assert not cells.messages
    assert not cells.moves


@pytest.mark.lua
@pytest.mark.parametrize(("reply", "shape", "offset"), [
    (" \r\n", "empty", 0),
    ("  junk private-ö-response\n", "non_json", 0),
    ('{"tick":605535,', "json_like", 15),
    ("Cannot execute command. Error: private-response", "engine_error_like", 0),
], ids=["empty", "junk", "partial", "engine_error"])
@pytest.mark.parametrize("finished", [False, True], ids=["starved", "finished"])
def test_malformed_loan_readback_captures_structure_without_move_or_release(
    cells, monkeypatch, reply, shape, offset, finished,
):
    calls = []

    def command(payload):
        assert "local function observe(receipt)" in payload
        calls.append(payload)
        return reply

    def unexpected(*args, **kwargs):
        pytest.fail("an unverified loan scope reached a mutation")

    loan = replace(cells.pole, step_baseline_finished=36, step_required_crafts=8)
    counter = 44 if finished else 40
    monkeypatch.setattr(builder, "_loan_gate_retry_store", lambda *_: None)
    monkeypatch.setattr(builder, "_session_lever", lambda key: key == "loan_input_recovery")
    monkeypatch.setattr(builder, "_bootstrap_loan_products_finished", lambda *_: counter)
    monkeypatch.setattr(builder, "_loan_machine_status", lambda *_: "item_ingredient_shortage")
    monkeypatch.setattr(live_base, "transferable_items", lambda *_: {loan.target_item: 20 if finished else 0})
    monkeypatch.setattr(live_base, "pending_construction_items", lambda *_: {})
    monkeypatch.setattr(live_base, "deliver_loan_input", unexpected)
    monkeypatch.setattr(builder, "_restore_bootstrap_loan", unexpected)
    monkeypatch.setattr(builder, "MANAGED_INTERMEDIATE_SOURCES", {})
    monkeypatch.setattr(builder, "_BLOCKING_MALL_ITEMS", set())

    client = SimpleNamespace(command=command)
    with pytest.raises(builder.ProductionPrerequisiteDeferred) as refused:
        if finished:
            builder._submit_bootstrap_loan(
                client, None, SURFACE, FORCE, loan, cells.messages.append, release_when_met=True,
            )
        else:
            builder._reconcile_starved_loan(
                client, SURFACE, FORCE, loan, SimpleNamespace(recipe=POLE), counter, {}, cells.messages.append,
            )

    assert refused.value.code == "mall_loan_scope_unverified"
    details = refused.value.details
    assert details["counter"] == counter
    assert details["group"] == loan.live_group
    assert details["scope_refusal"] == {
        "reason": "invalid_readback",
        "error_type": "JSONDecodeError",
        "readback": {
            "across_networks": False,
            "returned_chars": len(reply),
            "stripped_chars": len(reply.strip()),
            "shape": shape,
            "parser_offset": offset,
            "decoded_sha256": hashlib.sha256(reply.encode()).hexdigest(),
        },
    }
    assert "private-" not in json.dumps(details)
    assert "private-" not in str(refused.value)
    assert "scope_recheck" not in details
    assert len(calls) == 1
    assert not cells.moves and not cells.messages


@pytest.mark.lua
def test_malformed_loan_readback_stops_an_existing_counter_recheck(cells):
    calls = []
    cells.world.pole.machine.products_finished = 41

    def command(payload):
        calls.append(payload)
        return cells.client.command(payload) if len(calls) == 1 else '{"tick":'

    with pytest.raises(builder.ProductionPrerequisiteDeferred) as refused:
        builder._scoped_loan_inventory(
            SimpleNamespace(command=command), SURFACE, FORCE, cells.pole, 40, [CABLE],
            recheck_on_progress=cells.messages.append,
        )

    details = refused.value.details
    assert details["scope_refusal"]["reason"] == "craft_counter_changed"
    assert details["scope_refusal"]["products_finished"] == 41
    assert details["scope_recheck"]["reason"] == "invalid_readback"
    assert details["scope_recheck"]["readback"]["shape"] == "json_like"
    assert len(calls) == 2
    assert "p.unit_number~=12" in calls[1]
    assert not cells.moves and not cells.messages


def test_scoped_readback_reports_probe_mode_for_strict_json_rejection():
    cell = live_base.LoanCellIdentity((1, 2), (2, 2), (2, 3), "assembling-machine-1", POLE, "group", 10, 11)
    client = SimpleNamespace(command=lambda _: '{"tick":1,"tick":2}')
    with pytest.raises(live_base.MalformedLoanCellReadback) as refused:
        live_base.observe_loan_cell(client, SURFACE, FORCE, cell, 40, [CABLE], across_networks=True)
    assert refused.value.receipt["error_type"] == "ValueError"
    assert refused.value.receipt["readback"]["parser_offset"] is None
    assert refused.value.receipt["readback"]["across_networks"] is True


def test_scoped_readback_retains_same_reply_size_for_partial_json(cells):
    cells.world.game.tick = 605535
    loan = cells.pole
    counter = 40
    sizes = {}

    def command(payload):
        native = cells.client.command(payload)
        marker, size, body = native.split(":", 2)
        assert marker == "loan-json"
        assert int(size) == len(body.encode())
        sizes.update(emitted=int(size), received=len(body[:-8].encode()))
        return f"{marker}:{size}:{body[:-8]}\n"

    with pytest.raises(builder.ProductionPrerequisiteDeferred) as refused:
        builder._scoped_loan_inventory(
            SimpleNamespace(command=command), SURFACE, FORCE, loan, counter, [CABLE],
        )

    readback = refused.value.details["scope_refusal"]["readback"]
    assert readback["emitted_json_bytes"] == sizes["emitted"]
    assert readback["received_json_bytes"] == sizes["received"]
    assert readback["emitted_json_bytes"] > readback["received_json_bytes"]
    assert "scope_recheck" not in refused.value.details


@pytest.mark.lua
def test_loan_yield_requires_the_original_unstarted_counter(cells, monkeypatch):
    monkeypatch.setattr(builder, "_session_lever", lambda _: True)
    loan = replace(cells.pole, step_baseline_finished=40)
    cells.world.pole.machine.products_finished = 41
    reads = []

    def command(payload):
        reads.append(payload)
        return cells.client.command(payload)

    assert not builder._loan_yield_verified(SimpleNamespace(command=command), SURFACE, FORCE, loan, CABLE)
    assert len(reads) == 1
    assert not cells.moves


@pytest.mark.lua
@pytest.mark.parametrize("counter_in_move", [41, 42])
def test_starved_loan_moves_only_at_fresh_counter(cells, counter_in_move):
    loan = replace(cells.pole, step_baseline_finished=36, step_required_crafts=8)
    cells.world.pole.machine.products_finished = 41
    cells.world.advanced.output.insert(cells.lua.table_from({"name": CABLE, "count": 7}))
    calls = []

    def command(payload):
        if "loan input transfer rollback failed" in payload:
            calls.append(payload)
            cells.world.pole.machine.products_finished = counter_in_move
        return cells.client.command(payload)

    def reconcile():
        return builder._reconcile_starved_loan(
            SimpleNamespace(command=command), SURFACE, FORCE, loan, SimpleNamespace(recipe=POLE),
            40, {}, cells.messages.append,
        )

    if counter_in_move == 42:
        with pytest.raises(builder.ProductionPrerequisiteDeferred) as refused:
            reconcile()
        assert refused.value.details["inputs"][CABLE]["reason"] == "transfer_receipt_unverified"
        assert cells.world.pole.chest.get_item_count(CABLE) == 0
    else:
        assert reconcile() is None
        assert cells.world.pole.chest.get_item_count(CABLE) == 2
    assert len(calls) == 1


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
