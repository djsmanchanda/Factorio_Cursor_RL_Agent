# Path: tests/test_dedicated_science_flow.py | Purpose: Trace first-craft delivery without changing commissioning.
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import dedicated_science as science, live_base, science_feedstocks
from orchestrator.work_state import WorkStateSignal

pytestmark = pytest.mark.deterministic
CIRCUIT = "electronic-circuit"


@pytest.fixture
def waiting(monkeypatch, tmp_path):
    catalog = json.loads((Path(__file__).parent / "fixtures/player_recipe_catalog.json").read_text())
    catalog["machines"] = []  # Keep the fixture's existing assembler tiers; don't install global capabilities.

    def row(item, origin, consumers, count):
        plan, ports, feeds = science._row_layout(
            item, origin, 0, count, consumers, consumer="inserter" if item == CIRCUIT else None,
        )
        sources = {}
        for part, (p, d) in feeds.items():
            sources[part] = [*science._after((*p, d), -1), d]
            link = [science._ghost("transport-belt", p, d)]
            if part == CIRCUIT:
                sources[part] = source["ports"][item]
                link = [
                    science._ghost("transport-belt", (0.5, -5.5), "west"),
                    science._ghost("transport-belt", (-0.5, -5.5), "south"),
                    {**science._ghost("underground-belt", (-0.5, -4.5), "south"), "underground_type": "input"},
                    {**science._ghost("underground-belt", (-0.5, -1.5), "south"), "underground_type": "output"},
                    *link,
                ]
            plan["phases"].append({"name": "feed_" + part, "actions": link})
        return {"origin": list(origin), "ports": ports, "sources": sources,
                "packets": [{"count": count, "plan": plan, "ack": science.plan_sha256(plan)}]}

    source = row(CIRCUIT, (11, -12), {"inserter", "advanced-circuit"}, 8)
    _, port, branch, _ = science._branch_geometry(source["origin"], 0)
    source["ports"]["advanced-circuit"] = port
    # A legacy provider may be physically drawing from the exact consumer
    # outlet even before the first confirmed delivery or stock cap.
    source.update(tap_count=1, logistic_side="south", logistic_target=7, logistic_port=source["ports"]["inserter"],
                  branches={"advanced-circuit": {"slot": 0, "unit": 12, "ack": science.plan_sha256(branch)}})
    rows = {CIRCUIT: source, "inserter": row("inserter", (0, 0), {"logistic-science-pack"}, 1)}
    session = SimpleNamespace(script_output=tmp_path, episode_id="fixture", client=SimpleNamespace(),
                              bridge=SimpleNamespace(export_recipe_catalog=lambda **_: catalog),
                              reference_point=(0, 0), emit=lambda _: None)
    science._save(session, {"version": 2, "episode_id": "fixture", "rows": rows})
    # The remaining graph is outside this two-row fixture. Retain the ordinary
    # source binding, packet validation, and first-craft signal path.
    monkeypatch.setattr(science_feedstocks, "FEEDSTOCKS", {"iron-plate", "iron-gear-wheel", "copper-cable"})
    monkeypatch.setattr(science_feedstocks, "ensure_science_feedstock",
                        lambda c, b, s, f, part, ref, emit, source_key: rows[source_key]["sources"][part])
    monkeypatch.setattr(science, "_reconcile", lambda *_: None)
    flow = {"sources": {CIRCUIT: {"position": source["ports"]["inserter"][:2], "items": 0}}, "outlets": {},
            "machines": [{"position": [1.5, 3.5], "status": "item_ingredient_shortage", "inlets": {
                CIRCUIT: {"missing": 1, "belt": {"items": 0, "position": [1.5, 0.5]},
                          "inserter": {"position": [1.5, 1.5], "status": "waiting_for_source_items"}}}}]}
    monkeypatch.setattr(science, "_observe", lambda s, r, item: {"reason": "verified", "crafts": 37} if item == CIRCUIT
                        else {"reason": "first_craft", "flow": flow})

    def attempt():
        before = science._path(session).read_bytes()
        with pytest.raises(WorkStateSignal) as exc:
            science.advance_science_line(session, item="inserter")
        assert science._path(session).read_bytes() == before
        assert (exc.value.code, exc.value.state) == ("dedicated_science_first_craft", "supply_wait")
        return exc.value.details["flow"]

    return session, rows, flow, attempt


def test_opt_in_only_and_bad_read_preserves_native_wait(waiting):
    session, _, flow, attempt = waiting
    calls = []
    session.client.command = lambda script: calls.append(script) or "truncated"
    for flag in (False, 1, "true"):
        session.science_flow_trace_enabled = flag
        assert attempt() == flow
    session.science_flow_trace_enabled = True
    flow["machines"][0]["inlets"][CIRCUIT]["belt"]["items"] = 1
    assert attempt() == flow and not calls
    flow["machines"][0]["inlets"][CIRCUIT]["belt"]["items"] = 0
    assert attempt() == {**flow, "upstream": {CIRCUIT: {"state": "unverified"}}}
    assert len(calls) == 1 and "upstream" not in flow


def test_trace_never_follows_an_unbound_or_unacknowledged_source(waiting):
    session, rows, flow, _ = waiting
    source = rows[CIRCUIT]
    checked = {(CIRCUIT, "inserter", None): (source, {"reason": "verified"})}
    session.client.command = lambda _: pytest.fail("not a verified producer for this consumer")
    port = source["ports"].pop("inserter")
    for draft in (False, True):
        if draft:
            source["ports"]["inserter"] = port
            source["packets"][0]["ack"] = None
        result = science._trace_delivery(session, "inserter", rows["inserter"], flow, [CIRCUIT], checked)
        assert result == {CIRCUIT: {"state": "unverified"}}


@pytest.mark.lua
def test_native_trace_distinguishes_dry_inputs_from_stock_in_delivery(waiting):
    session, rows, _, attempt = waiting
    session.science_flow_trace_enabled = True
    lua = pytest.importorskip("lupa").LuaRuntime()
    targets = [t for item, row in rows.items() for t in science._hardware(row, item)]
    lua.globals().targets = lua.table_from(json.loads(json.dumps(targets)), recursive=True)
    lua.execute("""
        defines={direction={north=0,east=4,south=8,west=12},inventory={crafter_input=1,chest=2},
                 entity_status={working=1,item_ingredient_shortage=2,full_output=3}}
        local function inv(items)
          return {get_item_count=function(k) return items[k] or 0 end,get_insertable_count=function() return 0 end}
        end
        local function find(filter)
          assert(filter.force=='player' and filter.radius==0.01)
          local x,y=filter.position[1],filter.position[2]
          local e={to_be_deconstructed=function() return false end,status=1}
          if x==1.5 and y==-4.5 then
            e.type='inserter';e.name='inserter';e.unit_number=76;e.direction=0
            e.pickup_position={x=1.5,y=-5.5};e.drop_position={x=1.5,y=-3.25}
            e.held_stack={valid_for_read=true,name='electronic-circuit',count=1}
            return {e}
          end
          if x==1.5 and y==-3.5 then
            e.type='logistic-container';e.name='passive-provider-chest';e.unit_number=77
            e.get_inventory=function()
              local stock=inv({['electronic-circuit']=433})
              stock.supports_bar=function() return true end
              stock.get_bar=function() return 49 end
              return setmetatable(stock,{__len=function() return 48 end})
            end
            return {e}
          end
          for i,t in ipairs(targets) do
            if x==t.p[1] and y==t.p[2] then
              e.unit_number=i;e.name=t.n;e.type=t.n;e.direction=defines.direction[t.d];e.belt_to_ground_type=t.u
              e.splitter_output_priority=t.priority
              if t.recipe then
                e.type='assembling-machine';e.status=backlog and 3 or 2;e.products_finished=backlog and 43 or 37
                e.get_recipe=function() return {name=t.recipe,ingredients={
                  {name='copper-cable',amount=3},{name='iron-plate',amount=1}}} end
                e.get_inventory=function() return inv({['iron-plate']=2,['copper-cable']=backlog and 3 or 0}) end
                e.get_output_inventory=function() return inv({['electronic-circuit']=backlog and 4 or 0}) end
              elseif t.pick then e.type='inserter'
              else
                e.get_max_transport_line_index=function() return 1 end
                e.get_transport_line=function() return {can_insert_at_back=function() return true end,
                  get_contents=function()
                    if y==0.5 then return {{name='iron-plate',count=4}} end
                    if x==3.5 and y==-4.5 then return {{name='electronic-circuit',count=2}} end
                    if backlog and t.u=='input' then return {{name='electronic-circuit',count=3}} end
                    return {}
                  end} end
              end
              return {e}
            end
          end
          return {}
        end
        game={tick=123,surfaces={nauvis={find_entities_filtered=find}}}
    """)

    def native(value):
        if not hasattr(value, "items"):
            return value
        data = {k: native(v) for k, v in value.items()}
        return [data[i+1] for i in range(len(data))] if 1 in data else data

    calls = []
    lua.globals().helpers = lua.table_from({
        "json_to_table": lambda text: lua.table_from(json.loads(text), recursive=True),
        "table_to_json": lambda value: json.dumps(native(value)),
    })
    lua.globals().rcon = lua.table_from({"print": calls.append})

    def command(script):
        lua.execute(script.removeprefix(live_base.SILENT_COMMAND_PREFIX))
        return calls[-1]

    session.client.command = command
    dry = attempt()["upstream"][CIRCUIT]
    assert (dry["state"], dry["tick"], dry["consumer"], dry["origin"]) == ("sampled", 123, "inserter", [11, -12])
    assert len(dry["machines"]) == 4 < dry["machine_count"] == 8
    machine = dry["machines"][0]
    assert machine["status"] == "item_ingredient_shortage" and machine["crafts"] == 37
    assert machine["inlets"]["copper-cable"]["missing"] == 3 and machine["inlets"]["iron-plate"]["input"] == 2
    assert dry["outlets"]["inserter"]["items"] == 0 and dry["outlets"]["advanced-circuit"]["items"] == 2
    provider = dry["provider"]
    assert provider["pickup"] == dry["outlets"]["inserter"]["position"] and provider["target"] == 7
    assert provider["inserter"]["held"] == {"item": CIRCUIT, "count": 1}
    assert provider["inserter"]["drop_position"] == {"x": 1.5, "y": -3.25}
    assert [provider["chest"][k] for k in ("unit", "items", "inventory_slots", "inventory_bar")] == [77, 433, 48, 49]
    assert dry["collection"][0]["position"] == machine["outputs"][0]["destination"]["position"]
    assert any(p["entity"] == "splitter" for p in dry["collection"])
    assert dry["collection"][-1]["position"] == dry["delivery"][0]["position"] == [1.5, -5.5]
    assert dry["delivery"][-1]["position"] == [1.5, 0.5] and dry["delivery"][-1]["other_items"] == 4
    assert [(p["underground_type"], p["direction"]) for p in dry["delivery"] if "underground_type" in p] == [
        ("input", "south"), ("output", "south")]
    assert len(dry["collection"]) <= 6 and len(dry["delivery"]) <= 8
    lua.execute("game.tick=999;backlog=true")
    queued = attempt()["upstream"][CIRCUIT]
    assert len(calls) == 2 and queued["tick"] == 999 and queued["machines"][0]["unit"] == machine["unit"]
    assert queued["machines"][0]["crafts"] == 43 and queued["machines"][0]["output_items"] == 4
    assert sum(p["items"] for p in queued["delivery"]) == 3
    lua.execute("for _,t in ipairs(targets) do if t.u=='input' then t.d='north' end end")
    stale = attempt()["upstream"][CIRCUIT]
    mismatch, = (p for p in stale["delivery"] if p["position"] == [-0.5, -4.5])
    assert mismatch["status"] == "unverified" and "items" not in mismatch
