-- Path: tests/forge_exports.lua | Purpose: Verify actual stock, passenger priority, and safe refit admission.
local M = require('exports')
local fiber, turret, sc, plate = 'carbon-fiber','rocket-turret','superconductor','holmium-plate'
local onboard, ground = {}, {}
local function holds(_,n) return onboard[n] or 0 end
local function trip(world)
  return {step='run', world=world, first=30, col={silo={valid=true},stock_seen={},role={}}}
end
local a,g,f=trip('aquilo'),trip('gleba'),trip('fulgora')
local st={cfg={},ship={},trips={g,f,a},stock_seen=ground}
assert(not M.enabled(st) and not M.gap(st,holds))
st.cfg.industrial_exports=true
assert(M.enabled(st))
local origin,item,gap=M.gap(st,holds)
assert(origin=='gleba' and item==fiber and gap==80)
g.col.stock_seen[fiber]=79
assert(not M.pick(st,g,holds,10))
g.col.stock_seen[fiber]=81
assert(M.pick(st,g,holds,10).amount==80)
st.ship.pick=1
assert(not M.pick(st,g,holds,10))
st.ship.pick=nil
g.export_retry=50
assert(not M.pick(st,g,holds,10))
onboard[fiber]=80
assert(not M.pick(st,g,holds,60))
assert(M.gap(st,holds)=='gleba') -- not yet on the surface
onboard[fiber]=nil
ground[turret]=1
ground[fiber]=60
assert(not M.gap(st,holds), 'a colony drawn without the chests cannot give it and is not waited for')
f.col.role.conductor_store={valid=true}
assert(M.gap(st,holds)=='fulgora')
f.step='dead'; assert(not M.gap(st,holds)); f.step='run'
f.col.stock_seen[sc]=60; f.col.stock_seen[plate]=100
assert(not M.pick(st,f,holds,60)) -- preserve bootstrap materials
f.col.role['electromagnetic-science-pack']={valid=true,products_finished=1}
assert(M.pick(st,f,holds,60).name==sc)
onboard[sc]=60
assert(M.pick(st,f,holds,60).name==plate)
onboard[plate]=100
assert(not M.pick(st,f,holds,60) and not M.gap(st,holds))
-- Armory requests can unload the landing supplies before the next haul.
do
  ground[sc],ground[plate],onboard[sc],onboard[plate]=48,100,7,0
  local world,part,short=M.gap(st,holds)
  local pickup=M.pick(st,f,holds,60)
  assert(world=='fulgora' and part==sc and short==5)
  assert(pickup.name==sc and pickup.target==12 and pickup.amount==short, 'request only the missing amount above existing cargo')
  onboard[sc]=12
  assert(not M.gap(st,holds) and not M.pick(st,f,holds,60), 'materials at home and aboard jointly cover the landing kit')
  ground[sc],ground[plate],onboard[sc],onboard[plate]=nil,nil,60,100
end
ground[fiber]=59
assert(M.gap(st,holds)=='gleba')
-- A parallel hull has spent the fiber before the hauler reaches the refit gate.
do
  ground[turret],ground[fiber]=0,1
  local y={step='arm',p={valid=true,hub={}},ents={}}
  st.polar_yard=y
  for i=1,4 do y.ents[i]={n=turret,e={valid=true}} end
  assert(not M.gap(st,holds) and not M.pick(st,g,holds,70), 'count installed weapons while arming')
  y.step='ready'
  onboard[sc]=59
  assert(M.gap(st,holds)=='fulgora', 'still require landing supplies')
  onboard[sc]=60
  y.ents[4].e.valid=false
  y.ents[5]={n=turret,g={valid=true}}
  y.ents[6]={n='gun-turret',e={valid=true}}
  local _,_,missing=M.gap(st,holds)
  assert(missing==19 and M.pick(st,g,holds,70).amount==19, 'only live rocket turrets count')
  y.ents[4].e.valid=true
  y.p.valid=false
  assert(M.pick(st,g,holds,70).amount==79, 'a lost ship cannot be promoted')
  y.p.valid=true
  y.step='build'
  assert(M.pick(st,g,holds,70).amount==79, 'do not refit the hauler on the strength of an unfinished ship')
  st.polar_yard=nil
end
st.ship.polar=true
assert(not M.gap(st,holds) and not M.pick(st,g,holds,70))
storage={}; defines={inventory={cargo_landing_pad_main=1}}
local assigned={}
st.pad_outer=true
st.hand={out={}}
st.pad={name='cargo-landing-pad',valid=true,position={x=1,y=2},
 get_requester_point=function()return {sections={{set_slot=function(i,v)assigned[i]=v end}}}end}
M.receive(st);M.receive(st)
assert(#st.hand.out==1 and assigned[6].min==80 and assigned[6].value.name==fiber)
st.trips={g,f}
assert(not M.enabled(st))
-- With Aquilo in the itinerary they are collected by themselves; what a game says itself counts.
local all={'gleba','fulgora','aquilo'}
assert(M.on{planets=all} and not M.on{planets={'gleba'}} and not M.on{} and M.on{industrial_exports=true})
assert(not M.on{planets=all, industrial_exports=false, given={industrial_exports=true}})
assert(M.on{planets=all, industrial_exports=false, given={}}, 'an older game that never said so')
-- Full Edge armory exports via liner_pick: Vulcanus tungsten, Fulgora EM plant & superconductors, Gleba 430 fiber.
do
  local v = trip('vulcanus')
  local g2, f2, a2 = trip('gleba'), trip('fulgora'), trip('aquilo')
  local st2 = {cfg = {edge = true, aquilo_armory = true, planets = {'vulcanus', 'fulgora', 'gleba', 'aquilo'}}, ship = {polar = true}, trips = {v, f2, g2, a2}, stock_seen = {}}
  v.col.stock_seen['tungsten-carbide'] = 120
  local p1 = M.liner_pick(st2, v, function() return 0 end)
  assert(p1 and p1.name == 'tungsten-carbide' and p1.amount == 120, 'liner must pick up tungsten-carbide for Aquilo armory')
  st2.stock_seen['tungsten-carbide'] = 320
  v.col.stock_seen['tungsten-plate'] = 120
  local p2 = M.liner_pick(st2, v, function() return 0 end)
  assert(p2 and p2.name == 'tungsten-plate' and p2.amount == 120, 'liner must pick up tungsten-plate for Aquilo armory')
  f2.col.stock_seen['electromagnetic-plant'] = 1
  local p3 = M.liner_pick(st2, f2, function() return 0 end)
  assert(p3 and p3.name == 'electromagnetic-plant' and p3.amount == 1, 'liner must pick up spare EM plant for Aquilo armory')
  g2.col.stock_seen[fiber] = 200
  local p4 = M.liner_pick(st2, g2, function() return 0 end)
  assert(p4 and p4.name == fiber and p4.amount == 200, 'liner must pick up remaining carbon-fiber up to 430')
  -- Receive registers armory landing pad slots 8..12 and 430 fiber on slot 6.
  local slots = {}
  st2.pad_outer, st2.hand = true, {out = {}}
  st2.pad = {name = 'cargo-landing-pad', valid = true, position = {x = 1, y = 2},
    get_requester_point = function() return {sections = {{set_slot = function(i, val) slots[i] = val end}}} end}
  M.receive(st2)
  assert(slots[6].min == 500 and slots[8].value.name == 'tungsten-carbide' and slots[12].value.name == 'electromagnetic-plant', 'armory pad slots registered')
end
-- Aquilo stands without holmium and home has none: what lies on Fulgora goes before everything.
do
  prototypes = {item = {['holmium-plate'] = {weight = 1000}}}
  local f3, a3 = trip('fulgora'), trip('aquilo')
  f3.first = f3.first or 1
  local st3 = {cfg = {edge = true, planets = {'fulgora', 'aquilo'}}, ship = {polar = true}, trips = {f3, a3}, stock_seen = {}}
  local none = function() return 0 end
  f3.col.stock_seen['holmium-plate'], a3.col.want = 700, {['holmium-plate'] = 600}
  local p = M.pressing(st3, f3, none); assert(p and p.amount == 600 and p.pressing)
  st3.stock_seen['holmium-plate'] = 250; assert(not M.pressing(st3, f3, none), 'home has some for the next flight')
  st3.stock_seen['holmium-plate'] = nil; a3.col.want['holmium-plate'] = 200; assert(not M.pressing(st3, f3, none), 'it is not that short')
end
-- What the ship to Aquilo is loading or has aboard the pad below it does not ask for; when it has left it asks again.
do
  local slots, aboard, over = {}, {}, 'nauvis'
  local pad = {valid = true, get_requester_point = function() return {sections = {{set_slot = function(i, v) slots[i] = v.min end, clear_slot = function(i) slots[i] = nil end}}} end}
  local hub = {valid = true, get_inventory = function() return {get_item_count = function(n) return aboard[n] or 0 end} end}
  local t = {world = 'aquilo', step = 'kit', kit = {[sc] = 60}}
  local st5 = {export_pad_ver = 2, export_pad = pad, pad = pad, trips = {t}, ship = {polar = true, load = {}, p = setmetatable({valid = true, hub = hub}, {__index = function(_, k) return k == 'space_location' and over and {name = over} or nil end})}}
  local was = game; game = {tick = 0}; defines = defines or {}; defines.inventory = defines.inventory or {}; defines.inventory.hub_main = defines.inventory.hub_main or 1
  M.leave(st5); assert(not slots[10] and slots[11] == 1200 and slots[6] == 500, 'superconductors of the kit stay aboard')
  t.step, aboard[fiber] = 'run', 17; M.leave(st5); assert(slots[10] == 560 and not slots[6], 'and fiber for the guns')
  over = 'aquilo'; M.leave(st5); assert(slots[6] == 500)
  over, st5.ship.polar = 'nauvis', nil; M.leave(st5); assert(slots[6] == 500, 'an ordinary ship brings it home')
  game = was
end
-- The guns are ready, the ship for the Edge lacks two turrets and home has one: twenty pieces are fetched for the other, and none once it stands.
do
  local g4, a4 = trip('gleba'), trip('aquilo')
  g4.first = g4.first or 1
  a4.col.armory = {ready = true}
  local function gun(up) return {n = 'rocket-turret', e = {valid = up}} end
  local st4 = {cfg = {edge = true, planets = {'gleba', 'aquilo'}}, ship = {polar = true}, trips = {g4, a4}, stock_seen = {['rocket-turret'] = 1},
    edge_yard = {step = 'build', ents = {gun(true), gun(true), gun(false), gun(false)}}}
  local none = function() return 0 end
  g4.col.stock_seen[fiber] = 300
  local p = M.liner_pick(st4, g4, none); assert(p and p.name == fiber and p.amount == 20 and M.hull(st4) == 20)
  st4.stock_seen[fiber] = 20; assert(not M.liner_pick(st4, g4, none) and M.hull(st4) == 0, 'what lies at home will do')
  st4.stock_seen[fiber], st4.edge_yard.step = nil, 'arm'; assert(not M.liner_pick(st4, g4, none), 'it has left')
end
print('ok')
