# Path: tests/test_science_feedstocks_native.py | Purpose: Verify native science feedstock readback and drill-to-belt commissioning.
import json
import os
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from orchestrator import science_feedstocks as sources


@pytest.mark.integration
@pytest.mark.lua
@pytest.mark.skipif(shutil.which('factorio') is None, reason='requires a local Factorio 2.1 executable')
@pytest.mark.parametrize('inlet_span', [None, 2])
def test_engine_mines_smelts_and_pipes_and_refuses_broken_sources(tmp_path, monkeypatch, inlet_span):
    # The standalone benchmark uses fixture placement and power. Supply is mined or pumped.
    cells = {}
    def cell(item, x, y, direction='east', pipes=()):
        parent = {i: cells[i] for i in sources._inputs(item)}
        route = [sources._ghost('pipe', p) for p in pipes]
        m = sources._manifest(item, '', (x, y), direction, route,
                              inlet_span=inlet_span if item in {'steel-plate', 'plastic-bar'} else None)
        sources._validate_links(m, parent, route)
        cells[item] = m
    cell('iron-ore', -29.5, 10.5)
    cell('iron-plate', -23.5, 10.5)
    cell('steel-plate', -16.5 if inlet_span is None else -15.5 + inlet_span, 10.5)
    cell('stone', -29.5, 19.5)
    cell('stone-brick', -23.5, 19.5)
    cell('copper-ore', -29.5, 28.5)
    cell('copper-plate', -23.5, 28.5)
    cell('water', -7.5, -10.5, 'south')
    cell('crude-oil', 2.5, 8.5, 'north')
    cell('petroleum-gas', 0.5, 0.5, pipes=[(1.5, 4.5), (1.5, 5.5)])
    cell('coal', 16.5 if inlet_span is None else 17.5 + inlet_span, -1.5, 'west')
    cell('plastic-bar', 10.5, -1.5, 'west', [(x + .5, -3.5) for x in range(2, 9)])
    # Route to a different face of the refinery's gas port, away from the plastic branch.
    gas = [(1.5,-2.5),(1.5,-3.5),(1.5,-4.5),(1.5,-5.5),(2.5,-5.5),(2.5,-6.5)]
    gas += [(3.5,-6.5),(3.5,-11.5),(2.5,-11.5)]
    gas += [(4.5, y+.5) for y in range(-12,-5)]
    water = [(x+.5, -11.5) for x in range(-7, -1)]
    cell('sulfur', 0.5, -9.5, pipes=gas+water)
    rows = []
    captures = {}
    def capture(name, reply):
        def command(lua):
            captures[name] = lua.removeprefix(sources.live_base.SILENT_COMMAND_PREFIX)
            return reply
        return SimpleNamespace(command=command)
    sulfur = cells['sulfur']
    sulfur_parents = {i: cells[i] for i in sources._inputs('sulfur')}
    route_size = len(gas + water)
    route = sulfur['plan']['phases'][0]['actions'][-route_size:]
    installed = ['installed'] * route_size
    sources._states(capture('sulfur_route', json.dumps(installed)), route)
    with monkeypatch.context() as patch:
        patch.setattr(sources.live_base, 'construction_entity_states',
                      lambda client, surface, force, batch: dict.fromkeys(batch, 'installed'))
        for item, m in cells.items():
            sources._observe(capture(item, 'verified'), m, {i: cells[i] for i in sources._inputs(item)})
            rows += m['plan']['phases'][0]['actions']
    sources._foreign_ports(capture('ports', '[]'), (-10,-15), (12,10), (2.5,-2.5))
    sources._solid_raw_site(capture('raw-site', '[-36.5,-13.5,"east"]'), 'stone', (-36.5,-13.5), {})
    sources._placeable(capture('legal-site', 'clear'), sources._cell('stone',(-36.5,-13.5),'east')[0])
    sources._solid_raw_site(capture('occupied-mine', '[-36.5,10.5,"east"]'),
                            'iron-ore', (-29.5, 10.5), {})
    sources._placeable(capture('occupied-drill', 'blocked'),
                       sources._cell('iron-ore', (-29.5, 10.5), 'west')[0])
    write = tmp_path/'write'
    write.mkdir()
    package = tmp_path/'mods'/'physical-test_1.0.0'
    package.mkdir(parents=True)
    (tmp_path/'config.ini').write_text('[path]\nread-data='+os.environ.get('FACTORIO_READ_DATA', '__PATH__system-read-data__')+'\nwrite-data='+str(write)+'\n')
    (package/'info.json').write_text(json.dumps({'name':'physical-test','version':'1.0.0',
        'title':'Physical feedstock test','author':'test','factorio_version':'2.1','dependencies':['base']}))
    def literal(value):
        return sources.live_base.lua_string(json.dumps(value))
    (package/'data.lua').write_text("data.raw['electric-pole'].substation.supply_area_distance=64\n")
    setup = """
script.on_init(function()
  local s=game.surfaces.nauvis
  s.request_to_generate_chunks({0,0},2)
  s.force_generate_chunk_requests()
  for _,e in pairs(s.find_entities_filtered{area={{-45,-25},{35,40}}}) do
    if e.type~='character' then e.destroy() end
  end
  local tiles={}
  for x=-45,35 do for y=-25,40 do
    local lake=x>=-11 and x<=-5 and y>=-10 and y<=-7
    tiles[#tiles+1]={name=lake and 'water' or 'landfill',position={x,y}}
  end end
  s.set_tiles(tiles)
  local f=game.forces.player
  f.research_all_technologies()
  for _,r in pairs(resources) do s.create_entity{name=r[1],position=r[2],amount=1000000} end
  for _,a in pairs(actions) do
    local e=assert(s.create_entity{name=a.entity,position=a.position,direction=defines.direction[a.direction or 'north'],
                                   force=f,mirroring=a.mirroring,recipe=a.recipe,type=a.underground_type})
    if a.mirroring~=nil then e.mirroring=a.mirroring end
    if a.recipe then e.set_recipe(a.recipe) end
  end
  local e=s.create_entity{name='electric-energy-interface',position={32,32},force=f}
  e.power_production=1000000
  s.create_entity{name='substation',position={31,35},force=f}
end)
"""
    setup = 'local actions=helpers.json_to_table('+literal(rows)+')\n' + setup
    resources = [[i,cells[i]['centre']] for i in [*sorted(sources.ORES),'crude-oil']]
    resources.append(['stone',[-36.5,-13.5]])
    resources.append(['iron-ore',[-36.5,10.5]])
    setup = 'local resources=helpers.json_to_table('+literal(resources)+')\n' + setup
    checks = '\n'.join('local function inspect_'+i.replace('-','_')+'() '+c+' end' for i,c in captures.items())
    checks = "local result local rcon={print=function(v) result=v end}\n"+checks
    checks += "\nscript.on_nth_tick(3000,function(e) if e.tick==0 then return end local s=game.surfaces.nauvis\n"
    for i in cells:
        checks += 'inspect_'+i.replace('-','_')+"() log('SCIENCE "+i+" '..tostring(result))\n"
    checks += """
inspect_ports()
local ports=helpers.json_to_table(result)
local blocked=false
for _,p in pairs(ports) do if p[1]==1 and p[2]==4 then blocked=true end end
log('SCIENCE surveyed_fluids '..tostring(blocked))
inspect_raw_site()
local site=helpers.json_to_table(result)
log('SCIENCE surveyed_ore '..site[1]..' '..site[2]..' '..site[3])
inspect_legal_site() log('SCIENCE buildable '..result)
inspect_occupied_mine()
site=helpers.json_to_table(result)
log('SCIENCE free_mine '..site[1]..' '..site[2])
inspect_occupied_drill() log('SCIENCE occupied_drill '..result)
local belt=s.find_entity('transport-belt',{-27.5,10.5})
belt.get_transport_line(1).clear()
belt.get_transport_line(2).clear()
inspect_iron_ore() log('SCIENCE empty '..tostring(result))
belt.get_transport_line(1).insert_at_back{name='copper-ore',count=1}
inspect_iron_ore() log('SCIENCE mixed '..tostring(result))
belt.get_transport_line(1).clear()
s.create_entity{name='inserter',position={-27.5,9.5},direction=defines.direction.north,force='player'}
s.create_entity{name='requester-chest',position={-27.5,8.5},force='player'}

-- Translate the retained Starship elbow: an installed pipe to the west,
-- one pending connector and the installed onward pipe to its north.
assert(s.find_entity('pipe',{2.5,-5.5}).destroy())
assert(s.create_entity{name='entity-ghost',inner_name='pipe',position={2.5,-5.5},force='player'})
local supplier=assert(s.create_entity{name='infinity-pipe',position={5.5,-8.5},force='player'})
supplier.set_infinity_pipe_filter{name='petroleum-gas',percentage=1,mode='at-least'}
end)
script.on_nth_tick(3001,function(e) if e.tick==0 then return end local s=game.surfaces.nauvis
inspect_iron_ore() log('SCIENCE injected '..tostring(result))
local west=s.find_entity('pipe',{1.5,-5.5})
local north=s.find_entity('pipe',{2.5,-6.5})
local ghost=s.find_entity('entity-ghost',{2.5,-5.5})
local ghost_edge, onward_edge=false,false
for _,n in pairs(west.get_fluid_box_neighbours(1)) do
  if n.entity==ghost then ghost_edge=true end
end
for _,c in pairs(ghost.get_fluid_box_pipe_connections(1)) do
  if c.target==north and c.flow_direction=='input-output' then onward_edge=true end
end
log('SCIENCE ghost_elbow '..tostring(ghost_edge and onward_edge))
inspect_sulfur_route() log('SCIENCE pending_route '..result)
inspect_petroleum_gas() log('SCIENCE source_beside_ghost '..result)
inspect_sulfur() log('SCIENCE downstream_beyond_ghost '..result)
assert(ghost.destroy())
assert(s.create_entity{name='pipe',position={2.5,-5.5},force='player'})
end)
script.on_nth_tick(3002,function(e) if e.tick==0 then return end local s=game.surfaces.nauvis
inspect_petroleum_gas() log('SCIENCE connected_foreign_supplier '..result)
assert(s.find_entity('infinity-pipe',{5.5,-8.5}).destroy())
end)
script.on_nth_tick(3003,function(e) if e.tick==0 then return end local s=game.surfaces.nauvis
inspect_sulfur_route() log('SCIENCE installed_route '..result)
inspect_petroleum_gas() log('SCIENCE reconnected_source '..result)
inspect_sulfur() log('SCIENCE reconnected_downstream '..result)
assert(s.create_entity{name='pipe',position={5.5,-8.5},force='neutral'})
end)
script.on_nth_tick(3004,function(e) if e.tick==0 then return end local s=game.surfaces.nauvis
inspect_petroleum_gas() log('SCIENCE foreign_force_pipe '..result)
assert(s.find_entity('pipe',{5.5,-8.5}).destroy())
local pipe=s.find_entity('pipe',{1.5,4.5}) if pipe then pipe.destroy() end
inspect_petroleum_gas() log('SCIENCE broken '..tostring(result))
s.find_entity('substation',{31,35}).destroy()
end)
script.on_nth_tick(3300,function(e) if e.tick==0 then return end
inspect_crude_oil() log('SCIENCE unpowered '..tostring(result))
local s=game.surfaces.nauvis
for _,distance in ipairs({319,320}) do
  local y=(distance-319)*2+45.5
  for x=0,distance do assert(s.create_entity{name='pipe',position={x+0.5,y},force='player'}) end
  local pipe=s.find_entity('pipe',{0.5,y})
  log('SCIENCE pipe_distance '..distance..' overextended '..tostring(pipe.status==defines.entity_status.pipeline_overextended))
end
end)
"""
    (package/'control.lua').write_text(setup+checks)
    base = ['factorio','--config',str(tmp_path/'config.ini'),'--mod-directory',str(package.parent)]
    for args in (['--create', str(tmp_path/'fixture.zip'), '--map-gen-seed','1'],
                 ['--benchmark', str(tmp_path/'fixture.zip'), '--benchmark-ticks','3301']):
        run = subprocess.run(base+args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=90)
        (tmp_path/f'{args[0][2:]}.log').write_text(run.stdout)
        assert run.returncode == 0, run.stdout[-4000:]
    readbacks = [line.split('SCIENCE ',1)[1] for line in run.stdout.splitlines() if 'SCIENCE ' in line]
    def route_readback(label):
        row, = [row for row in readbacks if row.startswith(label + ' ')]
        readbacks.remove(row)
        return row.split(' ', 1)[1]
    pending = route_readback('pending_route')
    expected = installed.copy()
    expected[gas.index((2.5, -5.5))] = 'pending'
    assert json.loads(pending) == expected
    assert json.loads(route_readback('installed_route')) == installed
    assert sources._observe(SimpleNamespace(command=lambda _: pending), sulfur, sulfur_parents) == 'incomplete pipe route'
    assert sorted(readbacks) == sorted([i+' verified' for i in cells] +
                                      ['pipe_distance 319 overextended false', 'pipe_distance 320 overextended true',
                                       'injected foreign item feed', 'broken disconnected upstream pipe', 'empty verified',
                                       'mixed mixed belt', 'unpowered power 2.5 8.5', 'surveyed_fluids true',
                                       'surveyed_ore -36.5 -13.5 east', 'buildable clear',
                                       'free_mine -36.5 10.5', 'occupied_drill blocked',
                                       'ghost_elbow true', 'source_beside_ghost verified',
                                       'downstream_beyond_ghost disconnected upstream pipe',
                                       'connected_foreign_supplier foreign fluid supplier',
                                       'foreign_force_pipe foreign fluid network',
                                       'reconnected_source verified', 'reconnected_downstream verified']), readbacks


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
