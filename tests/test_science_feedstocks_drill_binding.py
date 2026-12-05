# Path: tests/test_science_feedstocks_drill_binding.py | Purpose: Certify a new ore drill on its owned belt before the engine binds drop_target.
import json
import os
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from orchestrator import science_feedstocks as sources

# Four build orders seen in robot construction: belt first, drill first, ghost-revived belt,
# and a belt revived beside a drill that has already idled.
SITES = {'A': ((-20.5, 0.5), 'east'), 'B': ((-10.5, 0.5), 'west'),
         'C': ((0.5, 0.5), 'north'), 'D': ((10.5, 0.5), 'south')}


def _drops_onto_lua():
    start = sources._OBSERVE.index('local function drops_onto')
    return sources._OBSERVE[start:sources._OBSERVE.index('\nend\n', start) + 5]


@pytest.mark.lua
@pytest.mark.skipif(shutil.which('lua') is None, reason='Lua interpreter unavailable')
def test_unbound_drill_needs_its_drop_tile_on_the_owned_belt():
    script = _drops_onto_lua() + """
local belt={position={x=22.5,y=0.5}}
local other={position={x=22.5,y=0.5}}
print(drops_onto({drop_target=belt},belt), drops_onto({drop_target=other},belt),
      drops_onto({drop_position={x=22.35,y=0.5}},belt), drops_onto({drop_position={x=21.35,y=0.5}},belt),
      drops_onto({},belt))
"""
    run = subprocess.run(['lua', '-'], input=script, capture_output=True, text=True, timeout=10)
    assert run.returncode == 0, run.stderr
    assert run.stdout.split() == ['true', 'false', 'true', 'false', 'false']


@pytest.mark.integration
@pytest.mark.lua
@pytest.mark.live_regression
@pytest.mark.skipif(shutil.which('factorio') is None, reason='requires a local Factorio 2.1 executable')
def test_engine_reads_new_ore_drill_as_connected_before_first_output(tmp_path):
    captures, cells = {}, {}
    for name, (centre, direction) in SITES.items():
        m = sources._manifest('iron-ore', '', centre, direction, [])
        cells[name] = m['plan']['phases'][0]['actions']
        def command(lua, name=name):
            captures[name] = lua.removeprefix(sources.live_base.SILENT_COMMAND_PREFIX)
            return 'verified'
        assert sources._observe(SimpleNamespace(command=command), m, {}) == 'verified'
    literal = lambda value: sources.live_base.lua_string(json.dumps(value))
    control = 'local cells=helpers.json_to_table(' + literal(cells) + ')\n'
    control += 'local result local rcon={print=function(v) result=v end}\n'
    control += '\n'.join(f'local function inspect_{n}() {lua} end' for n, lua in captures.items())
    control += """
local inspect={A=inspect_A,B=inspect_B,C=inspect_C,D=inspect_D}
local function place(a, ghost)
  local s=game.surfaces.nauvis
  local spec={position=a.position,direction=defines.direction[a.direction],force='player'}
  if not ghost then spec.name=a.entity return assert(s.create_entity(spec)) end
  spec.name,spec.inner_name='entity-ghost',a.entity
  local _,e=assert(s.create_entity(spec)).revive()
  return assert(e)
end
local function report(tag, names)
  local s=game.surfaces.nauvis
  for _,n in ipairs(names) do
    local drill=s.find_entity('electric-mining-drill',cells[n][1].position)
    result=nil inspect[n]()
    log('BIND '..tag..' '..n..' '..(drill.drop_target and 'bound' or 'unbound')..' '..tostring(result))
  end
end
script.on_init(function()
  local s=game.surfaces.nauvis
  s.request_to_generate_chunks({0,0},2) s.force_generate_chunk_requests()
  for _,e in pairs(s.find_entities_filtered{area={{-40,-20},{40,40}}}) do if e.type~='character' then e.destroy() end end
  local tiles={} for x=-40,40 do for y=-20,40 do tiles[#tiles+1]={name='landfill',position={x,y}} end end
  s.set_tiles(tiles)
  for _,a in pairs(cells) do for dx=-2,2 do for dy=-2,2 do
    s.create_entity{name='iron-ore',position={a[1].position.x+dx,a[1].position.y+dy},amount=100000}
  end end end
  local e=s.create_entity{name='electric-energy-interface',position={32,32},force='player'} e.power_production=1000000
  s.create_entity{name='substation',position={31,35},force='player'}
end)
script.on_nth_tick(60,function(ev) if ev.tick~=60 then return end
  place(cells.A[2]) place(cells.A[1])
  place(cells.B[1]) place(cells.B[2])
  place(cells.C[1]) place(cells.C[2], true)
  place(cells.D[1])
end)
script.on_nth_tick(61,function(ev) if ev.tick==61 then report('first', {'A','B','C'}) end end)
script.on_nth_tick(400,function(ev) if ev.tick==400 then place(cells.D[2], true) report('idle', {'D'}) end end)
script.on_nth_tick(500,function(ev) if ev.tick==500 then report('later', {'A','B','C','D'}) end end)
"""
    write = tmp_path / 'write'
    write.mkdir()
    package = tmp_path / 'mods' / 'drill-binding_1.0.0'
    package.mkdir(parents=True)
    data = os.environ.get('FACTORIO_READ_DATA', '__PATH__system-read-data__')
    (tmp_path / 'config.ini').write_text(f'[path]\nread-data={data}\nwrite-data={write}\n')
    (package / 'info.json').write_text(json.dumps({'name': 'drill-binding', 'version': '1.0.0', 'title': 'Drill binding',
                                                   'author': 'test', 'factorio_version': '2.1', 'dependencies': ['base']}))
    (package / 'data.lua').write_text("data.raw['electric-pole'].substation.supply_area_distance=64\n")
    (package / 'control.lua').write_text(control)
    base = ['factorio', '--config', str(tmp_path / 'config.ini'), '--mod-directory', str(package.parent)]
    for args in (['--create', str(tmp_path / 'fixture.zip'), '--map-gen-seed', '1'],
                 ['--benchmark', str(tmp_path / 'fixture.zip'), '--benchmark-ticks', '501']):
        run = subprocess.run(base + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=90)
        assert run.returncode == 0, run.stdout[-4000:]
    rows = sorted(line.split('BIND ', 1)[1] for line in run.stdout.splitlines() if 'BIND ' in line)
    # The engine leaves drop_target unbound until first output; the owned drop tile still certifies.
    assert rows == sorted(['first A unbound verified', 'first B unbound verified', 'first C unbound verified',
                           'idle D unbound verified', 'later A bound verified', 'later B bound verified',
                           'later C bound verified', 'later D bound verified'])
