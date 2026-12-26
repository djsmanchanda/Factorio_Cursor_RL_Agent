# Path: tests/test_science_crude_extraction.py | Purpose: Verify pulsed crude extraction readback needs native pump evidence.
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from orchestrator import science_feedstocks as sources


def _lua(value):
    if isinstance(value, dict):
        return '{' + ','.join(f'[{_lua(k)}]={_lua(v)}' for k, v in value.items() if v is not None) + '}'
    if isinstance(value, (list, tuple)):
        return '{' + ','.join(_lua(v) for v in value) + '}'
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, str):
        return '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'
    return repr(value)


# A fake engine built from the real cell: one port pipe joined to the machine and a draining consumer.
_ENGINE = """
local ST={working=1,no_power=2,not_plugged_in_electric_network=3,pipeline_overextended=4,disabled_by_script=5}
defines={direction={north=0,east=4,south=8,west=12},entity_status=ST}
local out={} rcon={print=function(v) out[#out+1]=v end}
helpers={json_to_table=function() return Q end}
local function xy(p) return p.x or p[1], p.y or p[2] end
local S={entities={}}
game={surfaces={nauvis=S},forces={player={recipes={}}}}
local TYPES={pumpjack='mining-drill',pipe='pipe',['offshore-pump']='offshore-pump'}
local function ent(t)
  t.valid=true t.force='player' t.surface=S t.status=t.status or ST.working
  t.to_be_deconstructed=function() return false end
  return t
end
for i,a in ipairs(Q.cell) do
  local x,y=xy(a.position)
  S.entities[#S.entities+1]=ent{name=a.entity,type=TYPES[a.entity],position={x=x,y=y},unit_number=i,
    direction=a.direction and defines.direction[a.direction],mirroring=a.mirroring}
end
local machine=S.entities[1]
local px,py=xy(Q.ports[Q.item])
local port
for _,e in ipairs(S.entities) do if e.position.x==px and e.position.y==py then port=e end end
local oil=ent{name='crude-oil',type='resource',position=machine.position,amount=420187,initial_amount=514937}
machine.mining_target=oil machine.mining_progress=0.3
machine.get_fluid_source_fluid=function() return 'water' end
local consumer=ent{name='oil-refinery',type='assembling-machine',position={x=0,y=0},unit_number=99}
local flow='input'
consumer.get_fluid_box_pipe_connections=function() return {{target=port,flow_direction=flow}} end
local fluid,segment,filter=nil,7,nil
local neighbours={{entity=machine,index=1},{entity=consumer,index=1}}
port.get_fluid_segment_fluid=function() return fluid end
port.get_fluid_segment_id=function() return segment end
port.get_fluid_segment_filter=function() return filter end
port.get_fluid_box_neighbours=function() return neighbours end
function S.find_entities_filtered(f)
  if f.area then return {} end
  local found={}
  if f.type=='resource' then
    if oil and oil.position==machine.position and (not f.position or xy(f.position)==machine.position.x) then found[1]=oil end
    return found
  end
  local x,y=xy(f.position)
  for _,e in ipairs(S.entities) do
    if e.name==f.name and e.position.x==x and e.position.y==y then found[#found+1]=e end
  end
  return found
end
"""


def _readback(item, centre, direction, tweak):
    captured = {}
    def query(client, name, value, lua):
        captured.update(q=value, lua=lua)
        return 'captured'
    real = sources._query
    sources._query = query
    try:
        sources._observe(SimpleNamespace(), sources._manifest(item, '', centre, direction, []), {})
    finally:
        sources._query = real
    # Match the RCON command form: _query joins every Lua line with spaces.
    script = ('Q=' + _lua(captured['q']) + '\n' + _ENGINE + tweak + '\nlocal function observe() local q=helpers.json_to_table() '
              + ' '.join((captured['lua']).splitlines()) + ' end\nobserve() print(out[1])\n')
    run = subprocess.run(['lua', '-'], input=script, capture_output=True, text=True, timeout=10)
    assert run.returncode == 0, run.stderr
    return run.stdout.strip()


CRUDE = ('crude-oil', (2.5, 8.5), 'north')


@pytest.mark.lua
@pytest.mark.skipif(shutil.which('lua') is None, reason='Lua interpreter unavailable')
@pytest.mark.parametrize('tweak, expected', [
    ('', 'verified'),  # W7: working pump, own tapped deposit mid-cycle, pipe drained between pulses
    ("fluid={name='crude-oil'} oil.amount=oil.initial_amount machine.mining_progress=0", 'verified'),
    ('oil.amount=oil.initial_amount', 'await extraction'),  # fresh deposit: no extraction yet
    ('oil.amount=0', 'await extraction'),  # dry
    ('machine.status=ST.disabled_by_script', 'await extraction'),  # inactive
    ('machine.mining_progress=0', 'await extraction'),
    ("machine.mining_target=ent{name='crude-oil',type='resource',position={x=9,y=9},amount=1,initial_amount=9}",
     'await extraction'),  # mining another deposit
    ('machine.mining_target=nil', 'await extraction'),
    ('oil.initial_amount=nil', 'await extraction'),
    ('oil=nil', 'no crude oil'),
    ('segment=0', 'mixed or disconnected pipe'),
    ("filter={name='water'}", 'mixed or disconnected pipe'),
    ("fluid={name='water'}", 'mixed or disconnected pipe'),
    ('neighbours={{entity=consumer,index=1}}', 'disconnected machine fluid port'),
    ("flow='output'", 'foreign fluid supplier'),
    ('machine.status=ST.no_power', 'power 2.5 8.5'),
])
def test_drained_crude_pipe_needs_native_extraction_evidence(tweak, expected):
    assert _readback(*CRUDE, tweak) == expected


@pytest.mark.lua
@pytest.mark.skipif(shutil.which('lua') is None, reason='Lua interpreter unavailable')
def test_empty_water_segment_still_awaits_extraction():
    m = sources._manifest('water', '', (-7.5, -10.5), 'south', [])
    assert m['plan']['phases'][0]['actions'][0]['entity'] == 'offshore-pump'
    assert _readback('water', (-7.5, -10.5), 'south', '') == 'await extraction'
    assert _readback('water', (-7.5, -10.5), 'south', "fluid={name='water'}") == 'verified'
