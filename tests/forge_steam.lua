-- Path: tests/forge_steam.lua | Purpose: Compare both feeds before committing a steam bank.
script = {register_metatable = function() end}
defines = {build_check_type = {manual = 1}}
local pump = {tile_width = 1, tile_height = 1, fluidbox_prototypes = {{pipe_connections = {{direction = 0}}}}}
prototypes = {entity = setmetatable({["offshore-pump"] = pump,
  boiler = {tile_width = 3, tile_height = 2}, ["steam-engine"] = {tile_width = 3, tile_height = 5}},
  {__index = function() return {tile_width = 1, tile_height = 1} end})}
local T, E, D, frame = require("terrain"), require("engine"), require("design"), require("frame")
local function get(fn, name)
  for i = 1, 100 do
    local k, v = debug.getupvalue(fn, i)
    if k == name then return v end
  end
  error(name)
end
local routes = get(get(get(D.plan, "settle"), "attempt"), "steam_routes")
local travel = get(routes, "travel")
T.water = {-25 * 4096 - 2}
T.blocked = function() return 0 end
T.clear = function() return true end
T.firm, T.any_ore = T.clear, T.blocked
E.surface = function() return {can_place_entity = function(q)
  return q.position[1] == -24.5 and q.position[2] == -1.5 and q.direction == 4
end} end
E.log = function() end
local near, far = frame(nil, 0, 0, 0), frame(nil, 7, 1, 2)
local function draw(sites)
  local st = {cfg = {}, occ = {}, fl = {}, ug = {}, ugb = {}, pumps = {}, journal = {}}
  for _, F in ipairs(sites) do assert(E.rect_free(st, F:rect(-2, -13, 9, 27))) end
  local b = {strip = {exit = {-20, 0}, dir = 2}}
  routes(st, b, sites, 1)
  assert(#st.pumps == 1 and b.water and b.run)
  return st, b
end
local _, around = draw({far})
local st, best = draw({far, near})
assert(best.F == near and travel(best.run) == 18 and travel(best.water) == 23)
assert(travel(around.run) > travel(best.run) and travel(around.water) > travel(best.water))
local direct = draw({near})
for _, tab in ipairs{"occ", "fl", "ug", "ugb"} do
  for k, v in pairs(direct[tab]) do assert(st[tab][k] == v) end
  for k, v in pairs(st[tab]) do assert(direct[tab][k] == v) end
end
E.rollback(st, 0)
assert(not next(st.occ) and not next(st.fl) and not next(st.ug) and not next(st.ugb))
-- A reserved strip forces water around it even though coal can run straight.
local obstruction = {}
for x = -15, -5 do for y = -14, -1 do obstruction[x * 4096 + y] = "reserved" end end
local function blocked(sites)
  local grid = {occ = {}, fl = {}, ug = {}, ugb = {}, pumps = {}, cfg = {}}
  for k, v in pairs(obstruction) do grid.occ[k] = v end
  for _, F in ipairs(sites) do assert(E.rect_free(grid, F:rect(-2, -13, 9, 27))) end
  local b = {strip = {exit = {-20, 0}, dir = 2}}
  routes(grid, b, sites, 1)
  for k, v in pairs(obstruction) do assert(grid.occ[k] == v) end
  return b
end
local alternate = frame(nil, -29, -7, 3)
local old, improved = blocked({near}), blocked({near, alternate})
assert(improved.F == alternate and travel(improved.water) < travel(old.water))
-- A nearby forest is a cost, not a veto on the last legal site.
local trees = T.trees
T.trees = function(x, y, w, h)
  if x <= 0 and y <= 0 and x + w > 0 and y + h > 0 then return 20 end
  return 0
end
local function closest(F) return math.abs(F.ox) + math.abs(F.oy) end
local function site(reach)
  return D.find_block({occ = {}}, 1, 1, 0, 0, 0, 0, reach, closest)
end
assert(closest(site(6)) == 3 and closest(site(0)) == 0)
T.trees = trees

-- A forward output still serves the first pair before the next pair exists.
local B = require("blocks")
local draw_line = get(get(get(get(D.plan, "settle"), "attempt"), "ore_line"), "draw_line")
local choose = get(draw_line, "smelter_exit")
local column = get(draw_line, "through_column")
local function key(F, a, b)
  local x, y = F:tile(a, b)
  return x * 4096 + y
end
for rot = 0, 3 do
  local F = frame(nil, 0, 0, rot)
  for _, length in ipairs{12, 16} do
    local body, head, tap = column(F, length, {tap=true, item="test"}, 6)
    local track = {}
    for _,e in ipairs(head) do
      assert(e.d == F:dir(8))
      if e.n == "splitter" then assert(e.d == tap[1].d)
      else track[math.floor(e.x)*4096 + math.floor(e.y)] = true end
    end
    for q=0,length-1 do assert(track[key(body,5,q)]) end
    assert(tap[4].tap == "test" and tap[4].bar == 6)
    for i=0,1 do
      local chunk = length == 16 and B.steel_chunk(body,i,false,true) or B.smelter_pair(body,i,true)
      for _,e in ipairs(chunk) do
        if e.n == "transport-belt" then assert(not track[math.floor(e.x)*4096+math.floor(e.y)] and e.d == F:dir(8)) end
      end
    end
    for case,target in ipairs{length+10, -16, length+10} do
      local grid = {cfg={},occ={},fl={},ugb={},journal={}}
      E.claim_rect(grid,F:rect(0,-6,10,length+7))
      grid.occ[key(F,5,-6)] = nil
      if case == 3 then grid.occ[key(F,5,length+1)] = true end
      local x,y = F:tile(5,target)
      local run, through = choose(grid,"test",F,length,x,y,F:dir(target>0 and 8 or 0)/4+1)
      assert(run and through == (case == 1))
      if case ~= 3 then assert(travel(run) == 10) end
      assert(not next(grid.ugb), "discarded span survived")
    end
  end
end
