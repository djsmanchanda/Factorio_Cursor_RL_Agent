# Path: tests/test_rocket_feed.py | Purpose: Verify the funded operation and native Space Age rocket part production.
import json
import os
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from orchestrator import platform_starter_launch, rocket_feed
from orchestrator.work_state import WorkStateSignal
from training.laya_rocket_feed import add_rocket_feed_options


def test_stale_selection_and_funding_refuse_before_dispatch(monkeypatch):
    row = {"unit": 7, "selection": "current", "code": "rocket_feed_available",
           "plan": rocket_feed._construction_plan([{"position": {"x": .5, "y": -4.5}, "direction": "north"}])}
    session = SimpleNamespace(client=object(), bridge=SimpleNamespace(), emit=None)
    monkeypatch.setattr(rocket_feed, "observe", lambda *args, **kw: {"tick": 9, "silos": [row]})
    with pytest.raises(WorkStateSignal, match="rocket feed selection changed"):
        rocket_feed.advance(session, silo_unit=7, selection="stale")

    denied = WorkStateSignal("unfunded", code="material_shortage", state="supply_wait",
                             classification="intended_difficulty")
    def deny(*args):
        raise denied
    monkeypatch.setattr(rocket_feed, "assert_affordable", deny)
    with pytest.raises(WorkStateSignal, match="unfunded"):
        rocket_feed.advance(session, silo_unit=7, selection="current")


def test_feed_menu_binds_only_surveyed_feasible_silo():
    plan = rocket_feed._construction_plan([{"position": {"x": .5, "y": -4.5}, "direction": "north"}])
    ready = {"unit": 7, "code": "rocket_feed_available", "selection": "x", "plan": plan,
             "feeds": [[.5, -4.5, "north", 8]], "missing": {"rocket-fuel": 1}}
    blocked = {"unit": 9, "code": "rocket_feed_adjacent_stock_required", "missing": {"rocket-fuel": 1}}
    menu = {"options": [], "needs": []}
    compact = add_rocket_feed_options(menu, {"silos": [ready, blocked]})
    assert [x["params"] for x in menu["options"]] == [{"silo_unit": 7, "selection": "x"}]
    assert menu["options"][0]["bill"] == {"inserter": 1}
    assert compact["silos"][1] == blocked
    assert "plan" not in compact["silos"][0]


_SETUP = """
local function create(s, f, name, x, y, direction)
  return assert(s.create_entity{name=name,position={x,y},direction=direction,force=f}, name)
end
script.on_init(function()
  local s,f=game.surfaces.nauvis,game.forces.player
  s.request_to_generate_chunks({0,0},2)
  s.force_generate_chunk_requests()
  for _,e in pairs(s.find_entities_filtered{area={{-24,-24},{24,24}}}) do
    if e.type~='character' then e.destroy() end
  end
  local tiles={}
  for x=-24,24 do for y=-24,24 do tiles[#tiles+1]={name='landfill',position={x,y}} end end
  s.set_tiles(tiles)
  for _, name in ipairs({'rocket-silo','processing-unit','rocket-fuel','low-density-structure'}) do
    f.technologies[name].researched=true
  end
  assert(not f.technologies['logistic-system'].researched)
  local silo=create(s,f,'rocket-silo',0.5,0.5)
  storage.silo=silo
  local eei=create(s,f,'electric-energy-interface',10,-6)
  eei.power_production=100000000
  create(s,f,'substation',7,-6)
  create(s,f,'substation',-8,-6)
  local port=create(s,f,'roboport',8,1)
  assert(port.get_inventory(defines.inventory.roboport_robot).insert{name='construction-robot',count=3}==3)
  local hardware=create(s,f,'storage-chest',10.5,-2.5)
  assert(hardware.insert{name='inserter',count=3}==3)
  for _, pair in ipairs({{-3.5,'processing-unit'},{0.5,'low-density-structure'},{3.5,'rocket-fuel'}}) do
    local x,name=pair[1],pair[2]
    local chest=create(s,f,'steel-chest',x,-5.5)
    if flight then
      local stock=collector_case and 99 or 49
      assert(chest.insert{name=name,count=stock}==stock)
    end
    create(s,f,'inserter',x,-6.5,defines.direction.north)
    local machine=create(s,f,'assembling-machine-3',x,-8.5)
    machine.set_recipe(name)
    for _, ingredient in pairs(f.recipes[name].ingredients) do
      if ingredient.type=='fluid' then
        assert(machine.insert_fluid{name=ingredient.name,amount=ingredient.amount}==ingredient.amount)
      else
        assert(machine.insert{name=ingredient.name,count=ingredient.amount}==ingredient.amount)
      end
    end
  end
  if flight then
    silo.use_transitional_requests=false
    create(s,f,'substation',7,7)
    create(s,f,'inserter',0.5,5.5,defines.direction.south)
    storage.pack_machine=create(s,f,'assembling-machine-3',0.5,7.5)
    local name='space-platform-starter-pack'
    storage.pack_machine.set_recipe(name)
    for _, ingredient in pairs(f.recipes[name].ingredients) do
      assert(storage.pack_machine.insert{name=ingredient.name,count=ingredient.amount}==ingredient.amount)
    end
    assert(#f.platforms==0 and not f.technologies['space-platform'].researched)
  end
  if collector_case then
    create(s,f,'inserter',-4.5,0.5,defines.direction.west)
    storage.collector_machine=create(s,f,'assembling-machine-3',-6.5,0.5)
    create(s,f,'fast-inserter',-8.5,0.5,defines.direction.west)
    local chest=create(s,f,'steel-chest',-9.5,0.5)
    for _, ingredient in pairs(f.recipes['asteroid-collector'].ingredients) do
      assert(chest.insert{name=ingredient.name,count=ingredient.amount}==ingredient.amount)
    end
    assert(not f.technologies['space-science-pack'].researched)
  end
end)
"""


@pytest.mark.integration
@pytest.mark.lua
@pytest.mark.parametrize('flight,collector_case', [(False, False), (True, False), (True, True)],
                         ids=['first-part', 'platform-flight', 'platform-collector'])
def test_shipped_space_age_engine_bot_builds_feed_and_crafts_rocket(tmp_path, monkeypatch, flight, collector_case):
    runtime = Path.home() / ".local/share/factorio-rl/runtime/factorio-2.1.25"
    binary = os.getenv("FACTORIO_ROCKET_BINARY", str(runtime / "bin/x64/factorio"))
    if not shutil.which(binary):
        pytest.skip("requires the private Factorio 2.1.25 runtime or FACTORIO_ROCKET_BINARY")
    data = Path(os.getenv("FACTORIO_ROCKET_READ_DATA", str(runtime / "data")))
    if not (data / "space-age" / "info.json").is_file():
        pytest.skip("requires matching Space Age data")
    write = tmp_path / "write"
    write.mkdir()
    package = tmp_path / "mods" / "rocket-test_1.0.0"
    package.mkdir(parents=True)
    (tmp_path / "config.ini").write_text(f"[path]\nread-data={data}\nwrite-data={write}\n")
    (package.parent / "mod-list.json").write_text(json.dumps({"mods": [
        {"name": name, "enabled": True}
        for name in ("base", "elevated-rails", "quality", "space-age", "rocket-test")
    ]}))
    (package / "info.json").write_text(json.dumps({"name": "rocket-test", "version": "1.0.0",
        "title": "Rocket feed test", "author": "test", "factorio_version": "2.1", "dependencies": ["space-age"]}))
    mod = Path(rocket_feed.__file__).resolve().parents[1] / "factorio_mod"
    for name in ("sandbox_shared", "logistic_sections", "trash_requesters", "cell_release"):
        shutil.copyfile(mod / f"{name}.lua", package / f"{name}.lua")
    (package / "layout_executor.lua").write_text((mod / "layout_executor.lua").read_text()
                                              + "\nreturn execute_build_plan\n")
    plan = rocket_feed._construction_plan([{"position": {"x": x, "y": -4.5}, "direction": "north"}
                                          for x in (-3.5, .5, 3.5)])
    literal = json.dumps(json.dumps(plan))
    control = """
local execute=require('layout_executor')
local rcon={print=function(value) log('ROCKET_SURVEY '..value) end}
local function survey(selected)
""" + rocket_feed._SURVEY + """
end
""" + _SETUP + """
script.on_nth_tick(2400,function(e)
  if e.tick~=2400 then return end
  assert(storage.silo.rocket_parts==0)
  survey(nil)
  local authorization={approved_actions={'project_more_ghosts'}}
  local plan=helpers.json_to_table(""" + literal + """)
  local counts=execute(authorization,plan)
  counts.ok=counts.failed_placements==0
  counts.tick=game.tick
  log('ROCKET_LAYOUT '..helpers.table_to_json(counts))
end)
script.on_nth_tick(3600,function(e)
  if e.tick~=3600 then return end
  survey(storage.silo.unit_number)
end)
"""
    if flight:
        control += _launch_control()
    if collector_case:
        control += _COLLECTOR_CONTROL
    fixture_flags = f'local flight={str(flight).lower()};local collector_case={str(collector_case).lower()}\n'
    (package / "control.lua").write_text(fixture_flags + control)
    base = [binary, "--config", str(tmp_path / "config.ini"), "--mod-directory", str(package.parent)]
    save = str(tmp_path / "fixture.zip")
    tick_bound = "38401" if collector_case else ("24001" if flight else "3601")
    for args in (["--create", save, "--map-gen-seed", "1"],
                 ["--benchmark", save, "--benchmark-ticks", tick_bound, "--benchmark-runs", "1"]):
        run = subprocess.run(base + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, timeout=60)
        assert run.returncode == 0, run.stdout[-5000:]

    def records(kind):
        return [json.loads(line.split(kind, 1)[1]) for line in run.stdout.splitlines() if kind in line]

    start, finish = records("ROCKET_SURVEY ")
    layout, = records("ROCKET_LAYOUT ")
    assert not start.get("error"), start
    assert not finish.get("error"), finish
    live_silo, = start["silos"]
    assert start["ingredients"] == {"processing-unit": 1, "low-density-structure": 1, "rocket-fuel": 1}
    row = rocket_feed._candidate(live_silo, start["ingredients"])
    assert row.get("plan") == plan, (row, start)
    assert layout["placed_ghosts"] == 3 and layout["placed_entities"] == 0, layout
    assert finish["silos"][0]["parts"] >= 1 if flight else finish["silos"][0]["parts"] == 1, finish
    assert finish["silos"][0]["required"] == 50

    # Exercise the Python operation with those engine readbacks and the real layout acknowledgement.
    engine_replies = iter([start, start, finish])
    client = SimpleNamespace(command=lambda _cmd: json.dumps(next(engine_replies)))
    layout_path = tmp_path / "layout.json"
    layout_path.write_text(json.dumps(layout))
    def submit(auth, selected_plan):
        assert auth["approved_actions"] == ["project_more_ghosts"]
        assert selected_plan == plan
        return layout_path
    session = SimpleNamespace(client=client, bridge=SimpleNamespace(build_layout=submit), emit=None)
    monkeypatch.setattr(rocket_feed, "assert_affordable", lambda *args: None)
    result = rocket_feed.advance(session, silo_unit=live_silo["unit"], selection=row["selection"])
    assert result["code"] == "rocket_parts_advanced" and result["details"]["parts_after"] == finish["silos"][0]["parts"]
    if flight:
        _assert_platform_flight(records, live_silo['unit'], collector_case)


def _launch_control():
    return '''
local launch_reply
local function launch_probe(selected, dispatch, platform_name)
  local rcon={print=function(value) launch_reply=helpers.json_to_table(value) end}
''' + platform_starter_launch._LUA + '''
  return launch_reply
end
local function write(kind, value) log(kind..' '..helpers.table_to_json(value)) end
local function consumption(silo)
  local stats=silo.force.get_item_production_statistics(silo.surface)
  local counts={}
  for _,name in pairs({'processing-unit','low-density-structure','rocket-fuel',
      'space-platform-foundation','steel-plate'}) do
    counts[name]=stats.get_output_count(name)
  end
  return counts
end
local continue_to_collector
script.on_event(defines.events.on_rocket_launched,function(e)
  write('PAID_ROCKET_FLIGHT',{silo=e.rocket_silo.unit_number,tick=e.tick})
end)
script.on_nth_tick(60,function(e)
  if e.tick==0 then return end
  if storage.finished then
    if continue_to_collector then continue_to_collector(e.tick) end
    return
  end
  local silo=storage.silo
  local report=launch_probe(silo.unit_number,false)
  if e.tick==2460 then write('PAID_ROCKET_EARLY',launch_probe(silo.unit_number,true,'too early')) end
  if e.tick%2400==0 then write('PAID_ROCKET_PROGRESS',report) end
  if report.error then error(report.error) end
  if not storage.ordered and report.silos[1].code=='platform_launch_available' then
    assert(storage.pack_machine.products_finished==1)
    local order=launch_probe(silo.unit_number,true,''' + json.dumps(platform_starter_launch.PLATFORM_NAME) + ''')
    order.consumed=consumption(silo)
    write('PAID_ROCKET_ORDER',order)
    assert(order.ordered,order.error or order.code)
    storage.ordered=order.ordered_platform
  end
  if storage.ordered and report.platforms[1] and report.platforms[1].hub and report.platform_researched then
    storage.finished=true
    local hub=silo.force.platforms[storage.ordered].hub
    report.foundation=hub.surface.count_tiles_filtered{name='space-platform-foundation'}
    report.duplicate=launch_probe(silo.unit_number,true,'duplicate').code
    write('PAID_ROCKET_PLATFORM',report)
  end
end)
'''


def _assert_platform_flight(records, silo_unit, collector_case):
    early, = records('PAID_ROCKET_EARLY ')
    assert early['code'] == 'platform_rocket_not_ready' and not early['platforms'], early
    assert records('PAID_ROCKET_ORDER '), records('PAID_ROCKET_PROGRESS ')
    order, = records('PAID_ROCKET_ORDER ')
    rocket, = order['silos']
    assert rocket['rockets_built'] == 1 and rocket['required'] == 50 and rocket['pack'] == 1, order
    # In the collector fixture the silo starts its next batch during the first rocket's assembly.
    rocket_sets = 50 if not collector_case else order['consumed']['rocket-fuel']
    assert 50 <= rocket_sets <= 51 + rocket['parts'], order
    assert order['consumed'] == {'processing-unit': 20 + rocket_sets, 'low-density-structure': rocket_sets,
                                 'rocket-fuel': rocket_sets, 'space-platform-foundation': 60, 'steel-plate': 22}, order
    launched, *later = records('PAID_ROCKET_FLIGHT ')
    assert launched['silo'] == silo_unit and launched['tick'] > order['tick']
    arrived, = records('PAID_ROCKET_PLATFORM ')
    assert arrived['tick'] >= launched['tick']
    assert arrived['foundation'] == 100 and arrived['duplicate'] == 'platform_already_requested', arrived
    replies = iter([order, arrived])
    client = SimpleNamespace(command=lambda _cmd: json.dumps(next(replies)))
    receipt = platform_starter_launch.launch(SimpleNamespace(client=client), silo_unit=silo_unit)
    assert receipt['details']['rocket_launches_after'] == 1
    assert receipt['details']['location'] == 'nauvis'
    assert receipt['details']['platform_index'] == order['ordered_platform']
    if collector_case:
        _assert_collector(records, silo_unit, later, arrived)
    else:
        assert not later


_COLLECTOR_CONTROL = """
local collector='asteroid-collector'
local foundation='space-platform-foundation'
local function collector_ghost(platform)
  local position={x=0.5,y=-5.5}
  local plan={surface=platform.surface.name,force=platform.force.name,atomic=true,phases={{
      name='install-paid-collector',actions={{action_type='place_ghost',entity=collector,position=position,direction='north'}}}}}
  local report=execute({approved_actions={'project_more_ghosts'}},plan)
  write('COLLECTOR_GHOST',{tick=game.tick,ghosts=report.placed_ghosts,direct=report.placed_entities,
                           failures=report.placement_failures})
  assert(report.placed_ghosts==1 and report.placed_entities==0)
end
script.on_event(defines.events.on_space_platform_built_entity,function(e)
  if e.entity.name==collector then
    write('COLLECTOR_BUILD',{tick=e.tick,platform=e.platform.index,unit=e.entity.unit_number,
                            surface=e.entity.surface.index,x=e.entity.position.x,y=e.entity.position.y})
  end
end)
script.on_event(defines.events.on_space_platform_built_tile,function(e)
  if e.tile.name==foundation then
    write('COLLECTOR_FOUNDATION',{tick=e.tick,platform=e.platform.index,count=#e.tiles})
  end
end)
script.on_event(defines.events.on_research_finished,function(e)
  if e.research.name=='space-science-pack' then
    write('COLLECTOR_V4',{tick=e.tick,by_script=e.by_script,force=e.research.force.name})
  end
end)
continue_to_collector=function(tick)
  if storage.collector_complete then return end
  local silo=storage.silo
  local force=silo.force
  local platform=assert(force.platforms[storage.ordered])
  local hub=assert(platform.hub)
  local inventory=hub.get_inventory(defines.inventory.hub_main)
  if not storage.collector_started then
    assert(force.recipes[collector].enabled and not force.technologies['space-science-pack'].researched)
    storage.collector_machine.set_recipe(collector)
    assert(inventory.get_item_count(foundation)==10)
    for x=-1,1 do
      assert(platform.surface.create_entity{name='tile-ghost',inner_name=foundation,position={x,-6},force=force})
    end
    storage.collector_started=tick
  end
  if not storage.collector_shipped and silo.rocket_silo_status==defines.rocket_silo_status.rocket_ready then
    local cargo=silo.get_inventory(defines.inventory.rocket_silo_rocket).get_contents()
    if #cargo==1 and cargo[1].name==collector and cargo[1].count==1 and cargo[1].quality=='normal' then
      assert(storage.collector_machine.products_finished==1)
      assert(platform.space_location.name==silo.surface.planet.name)
      assert(silo.products_finished==2 and force.rockets_launched==1)
      assert(silo.launch_rocket{type=defines.cargo_destination.station,station=hub})
      local consumed=consumption(silo)
      consumed['electric-engine-unit']=force.get_item_production_statistics(silo.surface).get_output_count('electric-engine-unit')
      write('COLLECTOR_ORDER',{tick=tick,platform=platform.index,hub=hub.unit_number,cargo=cargo,consumed=consumed})
      storage.collector_shipped=true
    end
  end
  if storage.collector_shipped and not storage.collector_projected and inventory.get_item_count(collector)==1 then
    assert(not force.technologies['space-science-pack'].researched)
    assert(platform.surface.count_tiles_filtered{name=foundation}==103)
    assert(inventory.get_item_count(foundation)==7)
    write('COLLECTOR_DELIVERY',{tick=tick,platform=platform.index,hub=hub.unit_number,rockets=force.rockets_launched,
                               stock=inventory.get_item_count(collector),foundation=103,researched=false})
    collector_ghost(platform)
    storage.collector_projected=true
  end
  if storage.collector_projected and force.technologies['space-science-pack'].researched then
    local entity=assert(platform.surface.find_entity(collector,{0.5,-5.5}))
    write('COLLECTOR_DONE',{tick=tick,platform=platform.index,unit=entity.unit_number,surface=entity.surface.index,
                           stock=inventory.get_item_count(collector),researched=true,
                           recipe=force.recipes['space-science-pack'].enabled})
    storage.collector_complete=true
  end
  if tick==36000 then
    write('COLLECTOR_TIMEOUT',{tick=tick,parts=silo.rocket_parts,rockets=force.rockets_launched,
      crafted=storage.collector_machine.products_finished,collector=inventory.get_item_count(collector),
      foundation=inventory.get_item_count(foundation),projected=storage.collector_projected==true})
  end
end
"""


def _assert_collector(records, silo_unit, launches, first_hub):
    kinds = ('ORDER', 'DELIVERY', 'GHOST', 'FOUNDATION', 'BUILD', 'V4', 'DONE')
    evidence = {kind: records(f'COLLECTOR_{kind} ') for kind in kinds}
    assert all(evidence.values()), (evidence, records('COLLECTOR_TIMEOUT '))
    order, = evidence['ORDER']
    assert order['consumed'] == {'processing-unit': 125, 'low-density-structure': 120, 'rocket-fuel': 100,
                                 'space-platform-foundation': 60, 'steel-plate': 22, 'electric-engine-unit': 8}, order
    launched, = launches
    delivery, = evidence['DELIVERY']
    assert order['tick'] < launched['tick'] <= delivery['tick'] and launched['silo'] == silo_unit
    platform, = first_hub['platforms']
    assert order['hub'] == delivery['hub'] == platform['hub']
    assert order['platform'] == delivery['platform'] == platform['index']
    assert delivery['rockets'] == 2 and delivery['stock'] == 1 and delivery['foundation'] == 103
    assert sum(row['count'] for row in evidence['FOUNDATION'] if row['platform'] == platform['index']) == 3
    ghost, = evidence['GHOST']
    assert ghost['ghosts'] == 1 and ghost['direct'] == 0 and not ghost['failures']
    built, = evidence['BUILD']
    research, = evidence['V4']
    final, = evidence['DONE']
    assert delivery['tick'] <= built['tick'] <= final['tick']
    assert built['unit'] == final['unit'] and built['surface'] == final['surface']
    assert built['platform'] == final['platform'] == platform['index']
    assert research['force'] == 'player' and research['by_script'] is False
    assert research['tick'] == built['tick'] and final['stock'] == 0 and final['recipe'] is True
