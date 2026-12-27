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
ground[fiber]=59
assert(M.gap(st,holds)=='gleba')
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
print('ok')
