-- Path: tests/forge_benches.lua | Purpose: Robots take over the chests of the workshop and the silo. Checked without the game (see test_forge_benches.py); run in forge/belt.
package.path = "./?.lua;" .. package.path
local any = setmetatable({}, {__index = function() return setmetatable({}, {__index = function() return 0 end}) end})
script, defines, prototypes = setmetatable({}, {__index = function() return function() end end}), {inventory = {chest = 1}}, any
storage, game = {}, {tick = 1200000, forces = {player = {worker_robots_storage_bonus = 0, worker_robots_speed_modifier = 0}}}
package.loaded.engine = {force = function() return game.forces.player end, log = function() end}
for _, m in ipairs{"terrain", "router", "design", "pipenet", "blocks", "ring"} do package.loaded[m] = {} end
package.loaded.tech = {locked = function() return false end}
local W, MRP = require("workshop"), require("mrp")
-- a requester chest as the game shows it
local id = 0
local function chest(name, items, dark)
  id = id + 1
  local x = {valid = true, name = name, unit_number = id, items = items, asked = {}, coming = {}}
  if name == "requester-chest" then x.logistic_network = not dark and {} or nil end
  function x.get_item_count(n) return x.items[n] or 0 end
  function x.get_inventory() return x end
  local sec = {set_slot = function(i, q) x.asked[i] = q end, clear_slot = function(i) x.asked[i] = nil end}
  function x.get_requester_point() return {sections = {sec}, targeted_items_deliver = x.coming, trash_not_requested = true} end
  return x
end
local function ask(x, n) for _, q in pairs(x.asked) do if q.value.name == n then return q.min, q.max end end end
local function ent(x, role) return {n = "iron-chest", fixed = true, role = role, e = x, x = 0, y = 0} end
local function fill(e, item, keep) return {ent = e, x = 0, y = 0, item = item, keep = keep} end

local cu, acid, blue, hop, far = chest("requester-chest", {}), chest("requester-chest", {}), chest("requester-chest", {}), chest("requester-chest", {}), chest("requester-chest", {}, true)
local ea, out = ent(acid, "hamper"), ent(chest("iron-chest", {}))
local e = {ent(cu, "hamper"), ea, ent(blue, "hamper"), ent(hop, "hamper"), ent(far, "hamper"), out}
local st = {cfg = {plan_every = 30}, stock_seen = {battery = 900, ["electric-engine-unit"] = 900}, pending = {}, silo = {valid = true}, units = {{kind = "shop", ents = e, better = {}}}, shop = {later = {}}, benches = {
  {give = {battery = 0.25, ["electric-engine-unit"] = 0.07}, cap = 80, caps = {["electric-engine-unit"] = 260}, fill = {fill(ea, "iron-plate", 40)}},
  {give = {["low-density-structure"] = 0.11}, cap = 300, fill = {fill(e[1], "copper-plate", 1000), fill(e[5], "copper-plate", 1000)}},
  {give = {["processing-unit"] = 0.15}, cap = 460, fill = {fill(e[3], "electronic-circuit", 800)}},
  {give = {["rocket-part"] = 0}, silo = true, fill = {fill(e[4], "processing-unit", 100)}}}}
local lies = 5000
local net = {available_logistic_robots = 0, get_item_count = function() return lies end}
local function tend() st.pending = {}; W.tend(st, net, MRP.set_requests, MRP.standing) end
tend()
assert(e[1].want == "requester-chest" and out.want == "passive-provider-chest" and not e[1].fixed and not out.fixed and not st.units[1].better, "an old world: its chests may be swapped now")
assert(#st.benches[3].fill == 2, "the acid of the blue chips is theirs to look after")
assert(not st.benches[1].on and st.benches[2].on, "the battery bench should stop while the structure bench runs")
local iron = ask(acid, "iron-plate")
assert(iron == 40 or iron == 4, "iron for the acid although nobody wants batteries")
assert(ask(cu, "copper-plate") == 100, "all robots are out: a tenth")
assert(st.pending["copper-plate"] == 100 and st.pending["electronic-circuit"] == nil, "plates on their way are spoken for")
assert(st.benches[3].fill[1].due == 80, "and circuits the mall may have to make")
assert(ask(hop, "processing-unit") == 100, "the rocket gets all it wants")
assert(next(far.asked) == nil and st.benches[2].fill[2].due == nil, "where no robot comes the engineer goes on")
net.available_logistic_robots = 600
tend()
assert(ask(cu, "copper-plate") == 200, "what half of the idle ones can bring, after the iron for the acid")
cu.items["copper-plate"] = 300; net.available_logistic_robots = 4000
tend()
assert(ask(cu, "copper-plate") == 1000 and select(2, ask(cu, "copper-plate")) == 1020)
cu.items["copper-plate"] = 1000; tend(); cu.items["copper-plate"] = 700; tend()
local lo, hi = ask(cu, "copper-plate")
assert(lo == 0 and hi == 1020, "full once: not again for every single plate, and nothing is taken out")
cu.items["copper-plate"] = 390; tend()
assert(ask(cu, "copper-plate") == 1000)
cu.items["copper-plate"], lies = 0, 250; tend()
assert(ask(cu, "copper-plate") == 0 and ask(hop, "processing-unit") == 100, "what little lies there is the mall's, but for the rocket")
lies = 5000; tend()
st.stock_seen["low-density-structure"] = 300; tend()
lo, hi = ask(cu, "copper-plate")
assert(lo == 0 and hi == 1020 and st.pending["copper-plate"] == nil, "nobody wants structures: nothing is asked for")
-- the plan itself names the chests of the robots
local F = {ent = function(_, n, x, y, d, w, h, extra) local q = {n = n, x = x, y = y, d = d}; for k, v in pairs(extra or {}) do q[k] = v end return q end}
local list, fills = W.frames(F)
local n = {}
for _, q in ipairs(list) do n[q.n] = (n[q.n] or 0) + 1; assert(not (q.n:find("chest") and q.fixed)) end
assert(n["requester-chest"] == 3 and n["passive-provider-chest"] == 3 and not n["iron-chest"] and #fills == 9)
-- Once silo and pad stand the mixer makes the refined slabs for the first foundries, and goes back to plain ones when there are enough.
do
  local bin, set = chest("iron-chest", {["stone-brick"] = 40}), {}
  bin.insert = function(q) bin.items[q.name] = (bin.items[q.name] or 0) + q.count; return q.count end
  local mixer = {recipe = "concrete", e = {valid = true, set_recipe = function(n) set[#set + 1] = n; return {{name = "stone-brick", count = 10}} end}}
  local e = {e = bin, x = 3, y = 4}
  local bench = {give = {concrete = 0.75}, cap = 1250, fill = {{ent = e, x = 3, y = 4, item = "stone-brick", keep = 300}, {ent = e, x = 3, y = 4, item = "iron-ore", keep = 60}}}
  local y = {hand = {}, stock_seen = {concrete = 200}, shop = {mixer = mixer, mix = bench}, silo = {valid = true}, pad = {valid = true}}
  W.refine(y); assert(#set == 0, "the pad has first call on the slabs there are")
  y.stock_seen.concrete = 600; y.pad = nil; W.refine(y); assert(#set == 0, "no pad yet"); y.pad = {valid = true}
  W.refine(y); assert(set[1] == "refined-concrete" and mixer.recipe == set[1] and bench.give["refined-concrete"] and bench.cap == W.FINE and bin.items["stone-brick"] == 50)
  local keep = {}; for _, f in ipairs(bench.fill) do keep[f.item] = f.keep end
  assert(keep.concrete == 200 and keep["iron-stick"] == 80 and keep["steel-plate"] == 10 and not keep["stone-brick"], "what a hundred of them take")
  W.refine(y); assert(#set == 1, "once")
  y.stock_seen["refined-concrete"] = 100; W.refine(y); assert(set[2] == "concrete" and bench.cap == 1250 and bench.fill[1].item == "stone-brick")
  y.stock_seen["refined-concrete"] = 0; W.refine(y); assert(#set == 2, "robots see to more of them later")
end
-- What a ship waits for by the hundred the chests beside the silos hand over, as long as a rocket stands ready, and for a while only.
do
  local W, was, now = require("workshop"), defines, game.tick
  defines = {rocket_silo_status = {rocket_ready = 7}}
  local q = {silo = {valid = true, rocket_silo_status = 7}}
  assert(not next(W.lends(q)))
  q.chips_t = now; assert(W.lends(q)["processing-unit"] and not W.lends(q)["rocket-fuel"])
  q.silo.rocket_silo_status = 0; assert(not next(W.lends(q)), "the next rocket is paid first")
  q.silo.rocket_silo_status, q.chips_t = 7, now - 1200; assert(not next(W.lends(q)))
  defines = was
end
print("ok")
