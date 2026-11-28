# Path: tests/test_rocket_feed.py | Purpose: Verify the funded operation and native Space Age rocket part production.
import json
import os
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from orchestrator import rocket_feed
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
    create(s,f,'steel-chest',x,-5.5)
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
end)
"""


@pytest.mark.integration
@pytest.mark.lua
def test_shipped_space_age_engine_bot_builds_feed_and_crafts_first_part(tmp_path, monkeypatch):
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
    (package / "control.lua").write_text(control)
    base = [binary, "--config", str(tmp_path / "config.ini"), "--mod-directory", str(package.parent)]
    save = str(tmp_path / "fixture.zip")
    for args in (["--create", save, "--map-gen-seed", "1"],
                 ["--benchmark", save, "--benchmark-ticks", "3601", "--benchmark-runs", "1"]):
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
    assert finish["silos"][0]["parts"] == 1, finish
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
    assert result["code"] == "rocket_parts_advanced" and result["details"]["parts_after"] == 1
