# Path: tests/test_roboport_transfer.py | Purpose: Check exact port identity, retry and time-limited robot evacuation.
from pathlib import Path
import json
from types import SimpleNamespace as S

import jsonschema
import pytest

from orchestrator import autonomous_builder as ab, roboport_transfer as transfer
from orchestrator.session_config import OperationSessionConfig, use_session_config
from orchestrator.work_state import WorkStateSignal

ROOT = Path(__file__).resolve().parents[1]


def test_port_retry_keeps_one_site_and_never_sends_direct_removal(monkeypatch):
    plans, orders, receipts = [], [], []
    source = (0, 0)
    ports = [source, (12, 0)]
    client = S(command=lambda cmd: '{"configuration_preconditions":1,"roboport_transfer":1}')
    invocations = S(episode_id="move", capturing_submissions=True, returned_plans=lambda **_: receipts)
    def execute(auth, plan, **scope):
        jsonschema.validate(plan, json.loads((ROOT/'schemas/deconstruction_plan.schema.json').read_text()))
        orders.append(plan['actions'][0])
        return {"actions": [{"status": "failed", "reason": "draining"}]}
    bridge = S(episode_id="move", operation_invocations=invocations, execute_deconstruction=execute)
    monkeypatch.setattr(transfer, "load_json", lambda r: r)
    monkeypatch.setattr(transfer, "_unit", lambda c, p: 12 if p == source else 14)
    monkeypatch.setattr(ab.live_base, "roboport_positions", lambda *_: ports)
    monkeypatch.setattr(ab.live_base, "area_clear", lambda _c, _s, lo, hi: lo[0] >= 2)
    monkeypatch.setattr(ab.live_base, "teardown_storage_room", lambda *_: (3, 4))
    monkeypatch.setattr(ab, "extend_power", lambda *_: True)
    def submit(_c, _b, _s, plan, *_):
        action = plan["phases"][0]["actions"][0]
        assert action["action_type"] == "place_entity"
        action["action_type"] = "place_ghost"
        ports.append((action["position"]["x"], action["position"]["y"]))
        plans.append(plan)
        receipts.append(dict(plan=plan, report=dict(ok=True, tick=8, failed_placements=0, recipe_failures=0)))
    monkeypatch.setattr(ab, "_submit", submit)
    def move():
        ab._relocate_roboport_for_expansion(client, bridge, "nauvis", "player", source, set(), print)
    with use_session_config(OperationSessionConfig(roboport_transfer=True)):
        for _ in range(2):
            with pytest.raises(WorkStateSignal, match="draining"):
                move()
        assert len(plans) == 1 and len(orders) == 2 and orders[0] == orders[1]
        assert orders[0]["transfer"]["source_unit"] == 12 and orders[0]["transfer"]["receiver_unit"] == 14
        monkeypatch.setattr(ab.live_base, "teardown_storage_room", lambda *_: (3, 1))
        with pytest.raises(WorkStateSignal, match="storage"):
            move()
        client.command = lambda _: '{"configuration_preconditions":1}'
        with pytest.raises(WorkStateSignal, match="executor"):
            move()
        assert len(plans) == 1 and len(orders) == 2


@pytest.mark.lua
def test_native_port_request_expires_and_cannot_retire_wrong_or_loaded_port():
    lua = pytest.importorskip("lupa.lua52").LuaRuntime()
    lua.globals().path = str(ROOT/'factorio_mod')
    lua.execute("""
    package.path=path..'/?.lua;'..package.path
    local transfer=require('roboport_transfer')
    storage={} game={tick=3}
    defines={inventory={roboport_robot=1}}
    prototypes={item={['construction-robot']={stack_size=50}}}
    local n={all_construction_robots=50}
    local function port(unit)
      return {name='roboport',unit_number=unit,valid=true,force=1,surface=1,energy=100,logistic_network=n,
        logistic_cell={transmitting=true,neighbours={},is_neighbour_with=function() return false end},
        to_be_deconstructed=function() return false end}
    end
    local a,b=port(12),port(14)
    local count=27
    a.get_inventory=function() return {is_empty=function() return count==0 end,
      get_item_count=function(name) return name=='construction-robot' and count or 0 end} end
    local sections={sections={}}
    sections.add_section=function()
      local s={index=1,filters_count=0,group='',valid=true}
      s.set_slot=function(i,row) s[i]={value={name=row.value},min=row.min} s.filters_count=i end
      s.get_slot=function(i) return s[i] end
      sections.sections[1]=s
      return s
    end
    sections.remove_section=function(i) assert(i==1) sections.sections[1]=nil return true end
    b.get_logistic_sections=function() return sections end
    local guard={source_unit=12,receiver_unit=14}
    assert(transfer.prepare(a,b,{source_unit=12,receiver_unit=15})=='identity')
    a.logistic_cell.neighbours={{}}
    assert(transfer.prepare(a,b,guard)=='links')
    a.logistic_cell.neighbours={b.logistic_cell}
    b.energy=0
    assert(transfer.prepare(a,b,guard)=='network')
    b.energy=100
    assert(transfer.prepare(a,b,guard)=='draining')
    assert(sections.sections[1][1].min==50)
    assert(transfer.prepare(a,b,guard)=='draining')
    transfer.expire(603)
    assert(not storage.port_transfer and #sections.sections==0)
    assert(transfer.prepare(a,b,guard)=='draining')
    count=0
    assert(transfer.prepare(a,b,guard)=='ready')
    assert(not storage.port_transfer and #sections.sections==0)
    """)
