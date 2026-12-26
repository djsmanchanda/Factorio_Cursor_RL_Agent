# Path: tests/test_mall_outlet.py | Purpose: Exercise scoped, non-mutating mall outlet reads against native Lua doubles.
import json
from types import SimpleNamespace

import pytest

from orchestrator import live_base, mall_outlet

SURFACE, FORCE = 'training/mall', 'mall-owner'
LEFT = dict(machine=[33.5, 45.5], requester=[36.5, 45.5], provider=[36.5, 44.5],
            recipe='pipe', product='pipe', amount=1)
RIGHT = dict(LEFT, machine=[39.5, 45.5], provider=[36.5, 46.5], recipe='transport-belt')


def test_bad_requests_and_overflow_do_not_issue_commands():
    client = SimpleNamespace(command=lambda _: pytest.fail('unexpected read'))
    for requests in ([], [dict(LEFT, amount=True), dict(RIGHT, machine=[1, float('nan')])],
                     [LEFT] * (mall_outlet.MAX_BATCH + 1)):
        result = mall_outlet.observe_outlets(client, SURFACE, FORCE, requests)
        assert [r['state'] for r in result] == ['unknown'] * len(requests)


def test_read_failure_is_not_retried_or_treated_as_physical_evidence():
    calls = []

    def timeout(payload):
        calls.append(payload)
        raise TimeoutError()

    results = mall_outlet.observe_outlets(SimpleNamespace(command=timeout), SURFACE, FORCE,
                                         [LEFT] * mall_outlet.MAX_BATCH)
    assert len(calls) == 1
    assert results == [{'state': 'unknown', 'reason': 'read_failed'}] * mall_outlet.MAX_BATCH


@pytest.fixture
def mall():
    lua = pytest.importorskip('lupa.lua52').LuaRuntime()

    def unpack(value):
        if not hasattr(value, 'items'):
            return value
        if 1 in value:
            return [unpack(value[i]) for i in range(1, len(value) + 1)]
        return {k: unpack(v) for k, v in value.items()}

    world = lua.globals()
    world.helpers = lua.table_from({
        'json_to_table': lambda text: lua.table_from(json.loads(text), recursive=True),
        'table_to_json': lambda data: json.dumps(unpack(data)),
    })
    lua.execute("""
      local f={name='mall-owner',index=2}
      local s={name='training/mall',index=3}
      game={tick=1090131,surfaces={[s.name]=s},forces={[f.name]=f}}
      defines={inventory={chest=1},logistic_member_index={logistic_container=1},
        entity_status={working=1,full_output=2,disabled_by_control_behavior=3,waiting_for_source_items=4}}
      prototypes={item={pipe={stack_size=100},['transport-belt']={stack_size=100},
                        ['underground-belt']={stack_size=50}}}
      rcon={print=function(value) reply=value end}
      local entities={}
      function s.find_entities_filtered(q)
        assert(q.force==f and q.radius<=4 and q.limit<=65)
        local result={}
        for _,e in ipairs(entities) do
          local d2=(e.position.x-(q.position.x or q.position[1]))^2
                  +(e.position.y-(q.position.y or q.position[2]))^2
          if d2<=q.radius^2 and q.force==e.force and e.type==q.type and (not q.name or e.name==q.name) then
            result[#result+1]=e
            if #result==q.limit then break end
          end
        end
        return result
      end
      function stack(name,count,quality)
        return {valid_for_read=name~=nil,name=name,count=count,quality={name=quality or 'normal'}}
      end
      local function inventory()
        local inv={valid=true,bar=49}
        for i=1,48 do inv[i]=stack() end
        function inv.supports_bar() return true end
        function inv.get_bar() return inv.bar end
        function inv.get_item_count(item)
          local n=0
          for _,st in ipairs(inv) do
            if st.name==item.name and st.quality.name==item.quality then n=n+st.count end
          end
          return n
        end
        function inv.get_insertable_count(item)
          if type(item)=='string' then item={name=item,quality='normal'} end
          local n=0
          for i=1,inv.bar-1 do
            local st=inv[i]
            if not st.valid_for_read or st.name==item.name and st.quality.name==item.quality then
              n=n+prototypes.item[item.name].stack_size-(st.count or 0)
            end
          end
          return n
        end
        return inv
      end
      local function entity(unit,x,y,kind,name)
        local e={unit_number=unit,force=f,position={x=x,y=y},type=kind,name=name,valid=true,
                 status=1,active=true,energy=500,use_filters=false,held_stack=stack(),marked=false}
        function e.to_be_deconstructed() return e.marked end
        entities[#entities+1]=e
        return e
      end
      requester=entity(3491,36.5,45.5,'logistic-container','requester-chest')
      requester.get_logistic_sections=function() return {sections={
        {valid=true,active=true,group='mall:pipe:left'},
        {valid=true,active=true,group='mall:transport-belt:right'}}} end
      local function half(d,machine,feed,arm,provider,recipe)
        local m=entity(machine,36.5+3*d,45.5,'assembling-machine','assembling-machine-1')
        m.recipe=recipe; m.products_finished=3497; m.output=inventory()
        function m.get_recipe() if m.recipe then return {name=m.recipe},{name='normal'} end end
        function m.get_output_inventory() return m.output end
        local p=entity(provider,36.5,45.5+d,'logistic-container','passive-provider-chest')
        p.inv=inventory(); p.pickups={}
        function p.get_inventory() return p.inv end
        function p.get_logistic_point() return {targeted_items_pickup=p.pickups} end
        local a=entity(arm,36.5+d,45.5+d,'inserter','inserter')
        local i=entity(feed,36.5+d,45.5,'inserter','inserter')
        a.pickup_target=m; a.drop_target=p; i.pickup_target=requester; i.drop_target=m
        return {machine=m,feed=i,arm=a,provider=p,inv=p.inv}
      end
      left=half(-1,3486,3488,3487,3489,'pipe')
      right=half(1,3936,3930,3931,3935,'transport-belt')
      left.machine.status=2; left.machine.output[1]=stack('pipe',8)
      right.machine.status=3; right.arm.status=4
    """)
    calls = []

    def command(payload):
        assert payload.startswith(live_base.SILENT_COMMAND_PREFIX)
        calls.append(payload)
        world.reply = None
        lua.execute(payload.removeprefix(live_base.SILENT_COMMAND_PREFIX))
        return world.reply

    client = SimpleNamespace(command=command)
    return SimpleNamespace(run=lua.execute, world=world, calls=calls, client=client,
                           read=lambda *qs: mall_outlet.observe_outlets(client, SURFACE, FORCE, qs))


@pytest.mark.lua
@pytest.mark.live_regression
def test_terminal_pair_and_foreign_hand_counterexample(mall):
    # C6-control-s99607, tick 1090131: shared requester, separate passive providers.
    mall.run("""
      for i=1,46 do left.inv[i]=stack('transport-belt',100) end
      left.inv[47]=stack('passive-provider-chest',2); left.inv[48]=stack('steel-chest',3)
      left.arm.held_stack=stack('transport-belt',1)
    """)
    right, left = mall.read(RIGHT, LEFT)
    assert len(mall.calls) == 1 and left['tick'] == right['tick'] == 1090131
    assert [left[k] for k in ('machine_unit', 'arm_unit', 'provider_unit', 'requester_unit')] == [3486, 3487, 3489, 3491]
    assert [right[k] for k in ('machine_unit', 'arm_unit', 'provider_unit', 'requester_unit')] == [3936, 3931, 3935, 3491]
    assert (left['state'], left['machine_output'], left['insertable']) == ('blocked', 8, 0)
    assert (right['state'], right['empty_slots'], right['arm_status']) == ('open', 48, 'waiting_for_source_items')
    # C6-remote-s204110: the next item *alone* fits; a stale hand still cannot clear.
    mall.run("left.inv[46]=stack('underground-belt',6); left.provider.pickups={{name='transport-belt',count=100}}")
    q = dict(LEFT, product='underground-belt', amount=2)
    row, = mall.read(q)
    assert (row['state'], row['reason'], row['insertable']) == ('blocked', 'held_stack_no_room', 44)
    assert row['targeted_pickups'] == 100 and row['held']['name'] == 'transport-belt'
    assert mall.world.left.arm.held_stack.count == 1 and mall.world.left.inv[46].count == 6
    mall.run('left.inv[1]=stack()')  # Only actual space counts, not the scheduled pickup.
    row, = mall.read(q)
    assert (row['state'], row['room_after_hand']) == ('open', 44)


@pytest.mark.lua
def test_shared_last_slot_partials_bar_and_quality(mall):
    mall.run("""
      left.inv.bar=3; left.inv[1]=stack('transport-belt',99)
      left.arm.held_stack=stack('transport-belt',2)
    """)
    row, = mall.read(LEFT)
    assert (row['state'], row['insertable'], row['room_after_hand']) == ('blocked', 100, 0)
    mall.run('left.inv[1].count=98')
    row, = mall.read(LEFT)
    assert (row['state'], row['empty_slots'], row['room_after_hand']) == ('open', 1, 100)
    mall.run("left.arm.held_stack=stack('pipe',1,'rare'); left.inv[1]=stack('pipe',99,'rare')")
    row, = mall.read(LEFT)
    assert (row['state'], row['room_after_hand'], row['held']['quality']) == ('open', 100, 'rare')
    mall.run("left.inv[1]=stack('pipe',99); left.inv.bar=2")
    row, = mall.read(LEFT)
    assert (row['state'], row['reason']) == ('blocked', 'held_stack_no_room')
    mall.run("left.arm.held_stack=stack('pipe',1); left.inv[1].count=97")
    fits, short = mall.read(dict(LEFT, amount=2), dict(LEFT, amount=3))
    assert (fits['state'], short['state'], fits['room_after_hand']) == ('open', 'blocked', 2)


@pytest.mark.lua
def test_multiple_foreign_partials_do_not_create_an_empty_slot(mall):
    mall.run("""
      left.inv.bar=3; left.inv[1]=stack('transport-belt',30); left.inv[2]=stack('transport-belt',10)
      left.arm.held_stack=stack('transport-belt',1)
    """)
    row, = mall.read(LEFT)
    assert (row['state'], row['reason'], row['room_after_hand']) == ('blocked', 'product_no_room', 0)


@pytest.mark.lua
def test_second_read_pins_every_unit_and_a_vacancy_requires_an_unset_recipe(mall):
    row, = mall.read(LEFT)
    pins = {k: row[k] for k in ('machine_unit', 'requester_unit', 'provider_unit', 'arm_unit')}
    pinned = dict(LEFT, **pins)
    candidates = [pinned, *(dict(pinned, **{k: 9999}) for k in pins), dict(LEFT, recipe='-')]
    assert [r['state'] for r in mall.read(*candidates)] == ['open'] + ['unknown'] * 5
    mall.run('left.machine.recipe=nil; left.machine.get_output_inventory=function() return nil end')
    assert [r['state'] for r in mall.read(pinned, candidates[-1])] == ['unknown', 'open']


@pytest.mark.lua
@pytest.mark.parametrize('change', [
    'left.machine.recipe="transport-belt"', 'left.provider.marked=true', 'left.arm.marked=true',
    'left.arm.pickup_target=right.machine', 'left.arm.drop_target=right.provider',
    'left.feed.pickup_target=nil', 'left.machine.force={}', 'left.provider.position.y=44.504',
    'left.arm.active=false', 'left.arm.status=3', 'left.arm.use_filters=true',
    'left.arm.held_stack=nil', 'left.inv.valid=false', 'left.provider.unit_number=1234',
    'left.inv.get_insertable_count=function() return 1 end', 'left.inv.bar=nil',
])
def test_unverified_half_never_supplies_clearance_or_hides_a_peer(mall, change):
    mall.run(change)
    left, invalid, right = mall.read(dict(LEFT, provider_unit=3489), {}, RIGHT)
    assert [left['state'], invalid['state'], right['state']] == ['unknown', 'unknown', 'open']
    assert len(mall.calls) == 1


@pytest.mark.lua
def test_wrong_scope_reordered_or_truncated_samples_are_not_admitted(mall):
    command = mall.client.command
    for corrupt in (lambda r: r.update(surface='another'), lambda r: r['rows'].reverse(),
                    lambda r: r['rows'].pop(), lambda r: r.update(tick=True)):
        def reply(payload):
            report = json.loads(command(payload))
            corrupt(report)
            return json.dumps(report)
        mall.client.command = reply
        assert [r['state'] for r in mall.read(LEFT, RIGHT)] == ['unknown', 'unknown']


@pytest.mark.lua
def test_read_errors_are_guarded_at_both_candidate_and_batch_boundaries(mall):
    mall.run("left.inv.get_bar=function() error('unreadable') end")
    left, right = mall.read(LEFT, RIGHT)
    assert (left['state'], left['reason'], right['state']) == ('unknown', 'native_read_failed', 'open')
    mall.run("helpers.table_to_json=function() error('unserializable') end")
    assert [r['state'] for r in mall.read(LEFT, RIGHT)] == ['unknown', 'unknown']
