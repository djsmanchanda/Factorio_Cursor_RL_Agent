# Path: tests/test_science_feed_readback.py | Purpose: Replay a bounded, unit-bound science side-feed sample without Factorio.
import json
from types import SimpleNamespace as NS

import pytest

from orchestrator import dedicated_science as science, live_base, science_feed_readback as readback

pytestmark = pytest.mark.deterministic
ITEM, PART = "copper-cable", "copper-plate"


def _manifest(session, count=3):
    first, ports, feeds = science._row_layout(ITEM, (10, 10), 0, 1, {ITEM})
    p, heading = feeds[PART]
    source = [*science._after((*p, heading), -1), heading]
    first["phases"].append({"name": "feed_" + PART, "actions": [science._ghost("transport-belt", p, heading)]})
    packets = []
    for offset, n in [(0, 1), (1, count), (1 + count, 1)]:
        plan = science._row_layout(ITEM, (10, 10), offset, n, set())[0] if offset else first
        for a in science.actions(plan):
            if "recipe" in a:
                a["entity"] = "assembling-machine-1"
        packets.append(dict(plan=plan, count=n, ack=None if offset > 1 else science.plan_sha256(plan)))
    route = [{**science._ghost("underground-belt", (14.5, y), "south"), "underground_type": role}
             for y, role in [(5.5, "input"), (8.5, "output")]]
    route.append(science._ghost("transport-belt", (14.5, 9.5), "south"))
    plan = {**science._plan([dict(name="supplement", actions=route)]), "atomic": True}
    feed = dict(ingredient=PART, source=[14.5, 4.5, "south", 11], intake=[14.5, 10.5, "east", 22],
                plan=plan, ack=science.plan_sha256(plan))
    row = dict(origin=[10, 10], sources={PART: source}, ports=ports, packets=packets, supplemental_input=feed)
    science._save(session, dict(version=2, episode_id=session.episode_id, rows={ITEM: row}))


def test_only_reads_acknowledged_owned_manifest_and_never_retries(tmp_path):
    session = NS(script_output=tmp_path, episode_id="case", client=NS(command=lambda _: pytest.fail("unbound read")))

    def read(**kw):
        return readback.observe_feed(session, ITEM, **kw)

    assert read()["reason"] == "not_acknowledged"
    _manifest(session)
    session.bridge = NS(script_output=tmp_path, episode_id="foreign")
    assert read()["reason"] == "session_mismatch"
    session.bridge.episode_id = session.episode_id
    assert read(ingredient="iron-plate")["reason"] == "ingredient_mismatch"
    record = science._load(session)
    for ack, reason in [(None, "not_acknowledged"), ("wrong", "invalid_manifest")]:
        record["rows"][ITEM]["supplemental_input"]["ack"] = ack
        science._save(session, record)
        assert read()["reason"] == reason
    _manifest(session)
    calls = []

    def timeout(cmd):
        calls.append(cmd)
        raise TimeoutError()

    session.client.command = timeout
    assert read()["reason"] == "read_failed" and len(calls) == 1
    session.client.command = lambda _: '{"tick":1,"tick":2}'
    assert read()["state"] == "unknown"


def _lua_client():
    lua = pytest.importorskip("lupa.lua52").LuaRuntime()

    def unpack(v):
        if not hasattr(v, "items"):
            return v
        if 1 in v:
            return [unpack(v[i]) for i in range(1, len(v) + 1)]
        return {k: unpack(x) for k, x in v.items()}

    world = lua.globals()
    world.helpers = lua.table_from({"json_to_table": lambda text: lua.table_from(json.loads(text), recursive=True),
                                    "table_to_json": lambda data: json.dumps(unpack(data))})
    lua.execute("""
      local f={name='player',index=1}
      local s={name='nauvis',index=1}
      game={tick=1000,surfaces={nauvis=s},forces={player=f}}
      defines={direction={north=0,east=4,south=8,west=12},inventory={crafter_input=1},
        entity_status={working=1,item_ingredient_shortage=2,full_output=3,no_power=4,waiting_for_source_items=5}}
      rcon={print=function(value) reply=value end}
      entities={}; reads=0
      function s.find_entities_filtered(q)
        reads=reads+1
        assert(q.position and q.radius==0.01 and q.limit==2 and q.name and q.force==f)
        local found={}
        for _,e in ipairs(entities) do
          if e.position.x==q.position[1] and e.position.y==q.position[2] and e.name==q.name and e.force==f then
            found[#found+1]=e
          end
        end
        return found
      end
      local function entity(unit,x,y,name,d)
        local e={unit_number=unit,position={x=x,y=y},name=name,direction=d,force=f,valid=true,marked=false}
        function e.to_be_deconstructed() return e.marked end
        entities[#entities+1]=e
        return e
      end
      function belt(unit,x,y,d,role)
        local e=entity(unit,x,y,role and 'underground-belt' or 'transport-belt',d)
        e.belt_to_ground_type=role; e.lanes={{},{}}; e.belt_neighbours={inputs={}}
        function e.get_max_transport_line_index() return #e.lanes end
        function e.get_transport_line(i) return {get_contents=function() return e.lanes[i] end} end
        return e
      end
      function machine(unit,x,y,arm_unit,pickup,status,crafts,output)
        local e=entity(unit,x,y,'assembling-machine-1')
        e.status=status; e.products_finished=crafts; e.active=true; e.energy=500; e.recipe='copper-cable'
        e.input=0; e.output=output
        function e.get_recipe() return {name=e.recipe},{name='normal'} end
        function e.get_inventory(index)
          assert(index==1)
          return {get_item_count=function(item) assert(item=='copper-plate'); return e.input end}
        end
        function e.get_output_inventory()
          return {get_item_count=function(item) assert(item=='copper-cable'); return e.output end}
        end
        local a=entity(arm_unit,x,y-2,'fast-inserter',0); a.status=5; a.drop_target=e
        a.pickup_position=pickup.position; e.arm=a
        return e
      end
    """)
    calls = []

    def command(payload):
        assert payload.startswith(live_base.SILENT_COMMAND_PREFIX)
        calls.append(payload)
        world.reply = None
        lua.execute(payload.removeprefix(live_base.SILENT_COMMAND_PREFIX))
        return world.reply

    return NS(command=command, run=lua.execute, world=world, calls=calls)


@pytest.fixture
def session(tmp_path):
    client = _lua_client()
    client.run("""
      source=belt(11,14.5,4.5,8); first=belt(12,14.5,5.5,8,'input'); last=belt(14,14.5,9.5,8)
      first.underground_belt_neighbour=belt(13,14.5,8.5,8,'output'); first.belt_neighbours.inputs={source}
      pred=belt(21,13.5,10.5,4); intake=belt(22,14.5,10.5,4); intake.belt_neighbours.inputs={last,pred}
      source.lanes[1]={{name='copper-plate',count=3}}; last.lanes[2]={{name='copper-plate',count=1}}
      pred.lanes[1]={{name='iron-plate',count=2}}
      machines={}
      for i=0,11 do
        local x=14.5+3*i
        local pick=i==0 and intake or belt(22+i,x,10.5,4)
        machines[i+1]=machine(100+i,x,13.5,200+i,pick,2,50+i,0)
      end
      machines[2].status=3; machines[2].input=1; machines[2].output=16
      machines[3].status=4; machines[3].energy=0
    """)
    session = NS(client=client, script_output=tmp_path, episode_id="case")
    _manifest(session)
    return session


@pytest.mark.lua
def test_one_tick_of_both_seams_and_only_acknowledged_downstream_machines(session):
    path = science._path(session)
    before = path.read_bytes()
    sample = readback.observe_feed(session, ITEM)
    assert sample["state"] == "sampled" and sample["tick"] == 1000 and sample["delivery"] == "unknown"
    assert len(session.client.calls) == 1 and session.client.world.reads == 13 and path.read_bytes() == before
    assert sample["craft_window"] is None and sample["participants"] == 3
    belts = sample["belts"]
    assert belts["source"]["lanes"] == [{PART: 3}, {}] and belts["first"]["underground_type"] == "input"
    assert belts["last"]["lanes"] == [{}, {PART: 1}] and belts["last"]["direction"] == "south"
    assert belts["predecessor"]["lanes"] == [{"iron-plate": 2}, {}] and belts["intake"]["direction"] == "east"
    a, b, c = sample["machines"]
    assert (a["unit"], a["status"], a["arm_unit"], a["crafts"]) == (100, "item_ingredient_shortage", 200, 50)
    assert belts[a["pickup"]]["unit"] == 22 and belts[a["pickup"]]["lanes"] == [{}, {}]
    assert (b["input"], b["output"], b["status"], b["powered"]) == (1, 16, "full_output", True)
    assert c["powered"] is False


@pytest.mark.lua
def test_read_budget_does_not_scale_with_row_size(session):
    _manifest(session, count=12)
    old = readback.observe_feed(session, ITEM, run_id="A")
    assert old["participants"] == 12 and len(old["machines"]) == readback.MAX_MACHINES
    assert [m["unit"] for m in old["machines"]] == [100, 103, 107, 111]
    assert len(session.client.calls) == 1 and session.client.world.reads <= 5 + 3 * readback.MAX_MACHINES
    session.client.run("game.tick=1200; machines[1].products_finished=55")
    assert readback.observe_feed(session, ITEM, previous=old, run_id="A")["craft_window"] is None


@pytest.mark.lua
def test_same_tile_route_and_missing_second_input_are_not_equivalent(session):
    record = science._load(session)
    feed = record["rows"][ITEM]["supplemental_input"]
    feed["source"] = [14.5, 8.5, "south", 80]
    actions = feed["plan"]["phases"][0]["actions"]
    actions[:] = actions[-1:]
    feed["ack"] = science.plan_sha256(feed["plan"])
    science._save(session, record)
    session.client.run("first.underground_belt_neighbour.position.y=80.5; last.belt_neighbours.inputs={belt(80,14.5,8.5,8)}")
    old = readback.observe_feed(session, ITEM, run_id="A")
    assert old["state"] == "sampled" and old["belts"]["first"] == old["belts"]["last"]
    session.client.run("intake.belt_neighbours.inputs={pred}; game.tick=1200")
    new = readback.observe_feed(session, ITEM, run_id="A", previous=old)
    assert new["belts"]["intake"]["unknown"] == "inputs_changed" and new["craft_window"] is None
    assert new["belts"]["intake"]["lanes"] == [{}, {}]


@pytest.mark.lua
def test_unbound_native_replies_are_never_attached_to_a_different_manifest(session):
    assert readback.observe_feed(session, ITEM)["state"] == "sampled"
    reply = json.loads(session.client.world.reply)
    for changed in [dict(reply, binding="wrong"), dict(reply, force="foreign"), dict(reply, tick=True),
                    dict(reply, machines=reply["machines"][::-1]),
                    dict(reply, belts={**reply["belts"], "source": dict(reply["belts"]["source"], unit=999)})]:
        session.client.command = lambda _: json.dumps(changed)
        result = readback.observe_feed(session, ITEM)
        assert result["state"] == "unknown" and "belts" not in result


@pytest.mark.lua
def test_replaced_endpoints_bad_links_and_unknowns_never_become_delivery(session):
    old = readback.observe_feed(session, ITEM, run_id="A")
    session.client.run("""
      game.tick=1200; source.unit_number=999; intake.direction=0; first.underground_belt_neighbour=nil
      last.marked=true; pred.force={}; machines[1].recipe='iron-gear-wheel'; machines[2].arm.drop_target=nil
      machines[3].get_output_inventory=function() return nil end
    """)
    sample = readback.observe_feed(session, ITEM, previous=old, run_id="A")
    assert (sample["state"], sample["delivery"], sample["craft_window"]) == ("partial", "unknown", None)
    belts = sample["belts"]
    assert (belts["source"]["expected_unit"], belts["source"]["unit"]) == (11, 999)
    assert belts["intake"]["direction"] == "north" and "lanes" not in belts["source"]
    assert [belts[k]["unknown"] for k in ("source", "first", "last", "predecessor", "intake")] == [
        "unit_changed", "tunnel_changed", "deconstructing", "missing_or_ambiguous", "direction_changed"]
    assert [m["unknown"] for m in sample["machines"]] == ["recipe_changed", "inlet_changed", "machine_read_incomplete"]
    assert "crafts" not in sample["machines"][0]


@pytest.mark.lua
def test_rate_is_only_for_same_run_physical_units_and_nondecreasing_per_machine_counters(session):
    def read(previous=None, run="A"):
        return readback.observe_feed(session, ITEM, previous=previous, run_id=run)

    old = read()
    unscoped = read(run=None)
    session.client.run("game.tick=1060; machines[1].products_finished=55")
    assert read(unscoped, run=None)["craft_window"] is None
    new = read(old)
    assert new["craft_window"] == {"from_tick": 1000, "ticks": 60, "crafts": 5, "crafts_per_s": 5}
    assert new["delivery"] == "unknown" and read(new)["craft_window"] is None
    assert read(old, "B")["craft_window"] is None
    session.client.run("machines[2].products_finished=50")  # Aggregate still increased, one counter reset.
    assert read(old)["craft_window"] is None
    session.client.run("machines[2].products_finished=51; machines[2].unit_number=999")
    assert read(old)["craft_window"] is None
    session.client.run("machines[2].unit_number=101; last.unit_number=777")
    assert read(old)["craft_window"] is None


def _result(code='science_input_verified'):
    return dict(operation='science_feed_capacity', params={'item': ITEM, 'ingredient': PART},
                operation_id='operation', ok=code == 'science_input_verified', code=code)


@pytest.mark.lua
def test_monitor_ack_installation_and_later_physical_crafts_are_distinct(session):
    monitor = readback.FeedMonitor('run')
    wait = {'operation': 'wait'}
    pending = _result('dedicated_science_input_construction')
    assert monitor.sample(session, wait, 100) is None
    assert monitor.sample(session, _result('material_shortage'), 500) is None
    assert not session.client.calls
    ack = monitor.sample(session, pending, 950)
    assert ack['event'] == 'acknowledged' and ack['tick'] == 1000 and ack['trigger_tick'] == 950
    assert monitor.sample(session, pending, 1030) is None
    assert monitor.sample(session, wait, 6000) is None
    session.client.run('game.tick=6040; machines[1].products_finished=61')
    baseline = monitor.sample(session, _result(), 6010)
    assert baseline['event'] == 'verified' and baseline['craft_window'] is None
    assert monitor.sample(session, _result(), 6050) is None
    assert monitor.sample(session, wait, 7809) is None
    session.client.run('game.tick=8440; machines[1].products_finished=81')
    after = monitor.sample(session, wait, 8380)
    assert after['event'] == 'followup' and after['delivery'] == 'unknown'
    assert after['craft_window'] == dict(from_tick=6040, ticks=2400, crafts=20, crafts_per_s=.5)
    session.client.run('game.tick=246044')
    assert monitor.sample(session, wait, 246040)['craft_window']['crafts'] == 0
    assert monitor.sample(session, wait, 246041) is None
    assert len(session.client.calls) == 4


def test_missing_or_unknown_read_cannot_credit_delivery_or_span_unknown_window(tmp_path):
    calls = []
    session = NS(script_output=tmp_path, episode_id='case', client=NS(command=lambda cmd: calls.append(cmd)))
    monitor = readback.FeedMonitor('run')
    assert not monitor.sample(session, _result('dedicated_science_input_readback_required'), 850)
    assert not calls
    _manifest(session)
    wait = {'operation': 'wait'}
    for at in [0, *monitor.OFFSETS]:
        row = monitor.sample(session, wait if at else _result(), 1000 + at)
        assert row['delivery'] == 'unknown' and row['state'] == 'unknown' and row['craft_window'] is None
    assert len(calls) == len(monitor.OFFSETS) + 1
    assert monitor.sample(session, wait, 300000) is None


def test_science_feed_readback_is_common_instrumentation_not_another_power_lever():
    from dataclasses import replace
    from training.laya_clean_runner import ROOT, Settings
    from training.laya_variants import load_variant, apply

    def variant(name):
        return apply(load_variant(ROOT / 'docs/rl/laya_variants' / ('ops-' + name + '.json')))

    baseline, policy, runtime = variant('science-feed-capacity')
    assert not baseline.ops_science_feed_readback and not Settings().ops_science_feed_readback
    control = replace(baseline, ops_science_feed_readback=True)
    assert variant('observe-science-feed') == (control, policy, runtime)
    assert variant('observe-feed-chemical-power') == (replace(control, ops_chemical_source_power=True), policy, runtime)


@pytest.mark.lua
def test_stale_native_sample_does_not_establish_a_rate_baseline(session):
    monitor = readback.FeedMonitor('run')
    assert monitor.sample(session, _result(), 1001)['reason'] == 'stale_tick'
    session.client.run('game.tick=3000; machines[1].products_finished=71')
    later = monitor.sample(session, {'operation': 'wait'}, 2900)
    assert later['state'] == 'sampled' and later['craft_window'] is None
