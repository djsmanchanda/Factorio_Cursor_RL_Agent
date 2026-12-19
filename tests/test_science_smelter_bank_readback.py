# Path: tests/test_science_smelter_bank_readback.py | Purpose: Protect native readback of parallel science smelter banks.
import json
import os
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from orchestrator import science_feedstocks as sf
from orchestrator import science_smelter_bank as bank

SHAPE = {'count': 3, 'pitch': 3, 'side': 'south'}
PARENTS = {'iron-plate': {'endpoint': [-3.5, 0.5, 'east']}}


def _record(shape=SHAPE, item='steel-plate', direction='east', **extra):
    actions, endpoint, _ = bank.bank_layout((0.5, 0.5), direction, {**SHAPE, 'count': 1} if shape is None else shape,
                                            inlet_heading=direction)
    return {'item': item, 'consumer': '', 'centre': [0.5, 0.5], 'direction': direction, 'endpoint': list(endpoint),
            'ports': {}, 'plan': sf._plan(actions), **({'bank': shape} if shape is not None else {}), **extra}


def _capture(monkeypatch, m, parents=PARENTS):
    seen = {}
    real = sf._query
    def query(client, name, value, lua):
        seen['q'] = json.loads(json.dumps(value))
        return real(client, name, value, lua)
    def command(lua):
        seen['lua'] = lua.removeprefix(sf.live_base.SILENT_COMMAND_PREFIX)
        return 'verified'
    with monkeypatch.context() as patch:
        patch.setattr(sf, '_query', query)
        result = sf._observe(SimpleNamespace(command=command), m, parents)
    return result, seen


@pytest.mark.deterministic
def test_bank_readback_pairs_every_cell_and_every_lane_edge(monkeypatch):
    result, seen = _capture(monkeypatch, _record())
    assert result == 'verified'
    q = seen['q']
    actions, _, _ = bank.bank_layout((0.5, 0.5), 'east', SHAPE, inlet_heading='east')
    assert q['cell'] == actions
    centres = [[0.5, 0.5], [0.5, 3.5], [0.5, 6.5]]
    assert q['bank']['machines'] == centres
    assert q['bank']['outlet'] == [3.5, 0.5]
    # Each cell: the input arm lifts from its feed lane tile into its own furnace; the output arm drops on its out lane tile.
    assert q['transfers'] == [t for x, y in centres for t in (
        {'arm': [x + 2, y], 'pick': ['electric-furnace', [x, y]], 'drop': ['transport-belt', [x + 3, y]]},
        {'arm': [x - 2, y], 'pick': ['transport-belt', [x - 3, y]], 'drop': ['electric-furnace', [x, y]]})]
    lanes = {tuple(l['pos']): l for l in q['bank']['lanes']}
    feed = [(-2.5, y + 0.5) for y in range(7)]
    out = [(3.5, y + 0.5) for y in range(7)]
    assert set(lanes) == set(feed) | set(out)
    # Feed lane: the intake keeps its upstream check; every later tile takes only the previous one; the end leaks nothing.
    assert 'input' not in lanes[feed[0]] and lanes[feed[0]]['output'] == list(feed[1])
    assert all(lanes[feed[k]]['input'] == list(feed[k - 1]) for k in range(1, 7))
    assert 'output' not in lanes[feed[-1]] and all(lanes[p]['feed'] and lanes[p]['check_output'] for p in feed)
    # Output lane: the far end has no input; each tile drains only toward the unchanged endpoint and its apron.
    assert 'input' not in lanes[out[-1]] and all(lanes[out[k]]['input'] == list(out[k + 1]) for k in range(6))
    assert all(lanes[out[k]]['output'] == list(out[k - 1]) for k in range(1, 7))
    assert not lanes[out[0]]['check_output'] and not any(lanes[p]['feed'] for p in out)
    assert q['intake'] == [-2.5, 0.5] and q['solid_source'] == [-3.5, 0.5] and q['belt_item'] == 'iron-plate'
    assert q['recipe'] == 'steel-plate'
    xs = [a['position']['x'] for a in actions]
    ys = [a['position']['y'] for a in actions]
    assert q['area'] == [[min(xs) - 5, min(ys) - 5], [max(xs) + 5, max(ys) + 5]]


@pytest.mark.deterministic
def test_single_cell_and_bank_of_one_read_back_as_the_legacy_cell(monkeypatch):
    legacy = _capture(monkeypatch, _record(None))
    single = _capture(monkeypatch, _record({'count': 1, 'pitch': 3, 'side': 'south'}))
    assert legacy[0] == single[0] == 'verified'
    assert 'bank' not in legacy[1]['q'] and legacy[1]['q'] == single[1]['q']
    assert len(legacy[1]['q']['transfers']) == 2


@pytest.mark.deterministic
@pytest.mark.parametrize('change', [
    {'item': 'iron-plate'},                          # not a processed plate
    {'inlet_span': 2},                               # tunnelled inlet
    {'inlet_flow': 'north'},
    {'endpoint': [3.5, 0.5, 'north']},               # turned outlet
    {'endpoint': [4.5, 0.5, 'east']},                # endpoint not where the bank returns
    {'bank': {'count': 3, 'pitch': 5, 'side': 'south'}},
    {'bank': {'count': 3, 'pitch': 3, 'side': 'west'}},
    {'bank': {'count': 3, 'pitch': 3, 'side': 'south', 'extra': 1}},
    {'bank': [3, 3, 'south']},
])
def test_bank_readback_refuses_shapes_it_cannot_certify(change):
    client = SimpleNamespace(command=lambda lua: pytest.fail('refused bank must not query the game'))
    assert sf._observe(client, {**_record(), **change}, PARENTS) == 'invalid smelter bank'


@pytest.mark.lua
@pytest.mark.skipif(shutil.which('luac') is None, reason='Lua compiler unavailable')
def test_bank_readback_lua_compiles(monkeypatch):
    _, seen = _capture(monkeypatch, _record())
    run = subprocess.run(['luac', '-p', '-'], input=seen['lua'], capture_output=True, text=True, timeout=10)
    assert run.returncode == 0, run.stderr


@pytest.mark.integration
@pytest.mark.lua
@pytest.mark.skipif(shutil.which('factorio') is None, reason='requires a local Factorio 2.1 executable')
def test_engine_verifies_a_crafting_bank_and_refuses_leaks_feeds_and_contamination(tmp_path, monkeypatch):
    m = _record()
    _, seen = _capture(monkeypatch, m)
    literal = lambda value: sf.live_base.lua_string(json.dumps(value))
    control = 'local cell=helpers.json_to_table(' + literal(m['plan']['phases'][0]['actions']) + ')\n'
    control += 'local result local rcon={print=function(v) result=v end}\n'
    control += 'local function inspect() ' + seen['lua'] + ' end\n'
    control += """
local function s() return game.surfaces.nauvis end
local function put(name, x, y, dir)
  return assert(s().create_entity{name=name,position={x,y},direction=dir and defines.direction[dir],force='player'})
end
local function report(tag) result=nil inspect() log('BANK '..tag..' '..tostring(result)) end
script.on_init(function()
  local surface=s()
  surface.request_to_generate_chunks({0,0},2) surface.force_generate_chunk_requests()
  for _,e in pairs(surface.find_entities_filtered{area={{-30,-20},{30,30}}}) do if e.type~='character' then e.destroy() end end
  local tiles={} for x=-30,30 do for y=-20,30 do tiles[#tiles+1]={name='landfill',position={x,y}} end end
  surface.set_tiles(tiles)
  game.forces.player.research_all_technologies()
  local e=put('electric-energy-interface',20,20) e.power_production=100000000
  put('substation',18,23)
  for _,a in ipairs(cell) do put(a.entity,a.position.x,a.position.y,a.direction) end
  --[[Straight upstream terminal: plates arrive heading east into the turned intake.]]
  for x=-12,-4 do
    put('transport-belt',x+0.5,0.5,'east')
    if x<-4 then
      local chest=put('iron-chest',x+0.5,-1.5) chest.insert{name='iron-plate',count=3000}
      put('fast-inserter',x+0.5,-0.5,'north')
    end
  end
end)
local steps={
  [2400]=function() report('clean') end,
  [2401]=function()
    local chest=put('wooden-chest',-4.5,3.5) local arm=put('inserter',-3.5,3.5,'east')
    storage.leak={chest,arm}
  end,
  [2402]=function() report('leak') for _,e in pairs(storage.leak) do e.destroy() end end,
  [2403]=function() storage.side=put('transport-belt',-3.5,4.5,'east') end,
  [2404]=function() report('sideload') storage.side.destroy() end,
  [2405]=function() storage.tail=put('transport-belt',-2.5,7.5,'south') end,
  [2406]=function() report('extension') storage.tail.destroy() end,
  [2407]=function() report('restored') end,
  [2408]=function()
    local f=s().find_entity('electric-furnace',{0.5,6.5})
    local source=f.get_inventory(defines.inventory.crafter_input) source.clear()
    log('BANK inserted '..source.insert{name='copper-ore',count=1})
    report('contaminated')
  end,
  --[[A replaced last cell is installed, powered and paired but has not crafted yet.]]
  [2409]=function() s().find_entity('electric-furnace',{0.5,6.5}).destroy() put('electric-furnace',0.5,6.5) end,
  [2440]=function() report('fresh') end,
}
script.on_event(defines.events.on_tick,function(ev) local step=steps[ev.tick] if step then step() end end)
"""
    write = tmp_path / 'write'
    write.mkdir()
    package = tmp_path / 'mods' / 'bank-readback_1.0.0'
    package.mkdir(parents=True)
    data = os.environ.get('FACTORIO_READ_DATA', '__PATH__system-read-data__')
    (tmp_path / 'config.ini').write_text(f'[path]\nread-data={data}\nwrite-data={write}\n')
    (package / 'info.json').write_text(json.dumps({'name': 'bank-readback', 'version': '1.0.0', 'title': 'Bank readback',
                                                   'author': 'test', 'factorio_version': '2.1', 'dependencies': ['base']}))
    (package / 'data.lua').write_text("data.raw['electric-pole'].substation.supply_area_distance=64\n")
    (package / 'control.lua').write_text(control)
    base = ['factorio', '--config', str(tmp_path / 'config.ini'), '--mod-directory', str(package.parent)]
    for args in (['--create', str(tmp_path / 'fixture.zip'), '--map-gen-seed', '1'],
                 ['--benchmark', str(tmp_path / 'fixture.zip'), '--benchmark-ticks', '2442']):
        run = subprocess.run(base + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=180)
        assert run.returncode == 0, run.stdout[-4000:]
    rows = [line.split('BANK ', 1)[1] for line in run.stdout.splitlines() if 'BANK ' in line]
    assert rows == ['clean verified', 'leak foreign item leak', 'sideload foreign belt feed',
                    'extension bank lane leak', 'restored verified', 'inserted 1',
                    'contaminated contaminated furnace', 'fresh await craft'], run.stdout[-4000:]
