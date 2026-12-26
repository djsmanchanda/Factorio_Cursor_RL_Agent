-- Path: tests/forge_compact.lua | Purpose: Compact real rows keep both lanes, direct transfers and power at every growth step.
script = {register_metatable = function() end}
local frame, B, D = require("frame"), require("blocks"), require("design")
local function get(fn, name)
  for i = 1, 100 do
    local k, v = debug.getupvalue(fn, i)
    if k == name then return v end
  end
  error(name)
end
local specs = get(get(D.plan, "base_plan"), "ROWS")
local function check(spec, joint, n, rot, mirror)
  local F = frame(nil, 0, 0, rot, mirror)
  local r = B.compact(spec)
  local seq, grid, poles, old, new = {}, {}, {}, 0, 0
  for i = 1, n do seq[i] = r.pattern[(i-1) % #r.pattern+1] end
  local function key(x,y) return x*4096+y end
  local function put(x,y,e)
    local k = key(x,y)
    assert(not grid[k], r.key .. " overlap")
    grid[k] = e
  end
  for i = 0, n-1, #r.pattern do
    local last = i + #r.pattern - 1
    local belts = B.row_belts(F,r,i,last,joint)
    old = old + #B.row_belts(F,spec,i,last,joint)
    new = new + #belts
    for _, e in ipairs(belts) do put(e.x,e.y,e) end
    local cells = B.row_cells(F,r,seq,i,last,"assembling-machine-1",joint)
    for _, e in ipairs(cells) do
      if e.n:find("pole") then poles[#poles+1] = e end
      local radius = e.recipe and 1 or 0
      for x=e.x-radius,e.x+radius do for y=e.y-radius,e.y+radius do put(x,y,e) end end
    end
    for _, e in ipairs(cells) do
      local powered = false
      for _, p in ipairs(poles) do
        if math.max(math.abs(p.x-e.x),math.abs(p.y-e.y)) <= 2 then powered = true end
      end
      assert(powered, r.key .. " wood reach")
      if e.n:find("inserter") then
        local d = e.d/4+1
        local length = e.n:find("long") and 2 or 1
        local dx,dy = ({0,1,0,-1})[d]*length, ({-1,0,1,0})[d]*length
        local src,dst = grid[key(e.x+dx,e.y+dy)],grid[key(e.x-dx,e.y-dy)]
        assert(src and dst and (src.recipe or dst.recipe), r.key .. " empty handoff")
        assert(not src.n:find("pole") and not dst.n:find("pole"))
      end
    end
  end
  for i=2,#poles do
    local a,b = poles[i-1],poles[i]
    assert((a.x-b.x)^2+(a.y-b.y)^2 <= 7.5^2)
  end
  assert(new < old and #poles < n)
  if spec.key == "circuit" then assert(#poles == 4 * n / 5) end
  if spec.key == "gear" then assert(#poles == math.ceil(n / 2)) end
end
local checked, covered = 0, {}
for _, r in ipairs(specs) do
  if B.compact(r).group then
    checked = checked + 1; covered[r.key] = true
    for rot=0,3 do for _, flip in ipairs{false,true} do
      for _, joint in ipairs{false,{A=true,B=true}} do
        check(r,joint,#r.pattern*4,rot,flip)
        check(r,joint,#r.pattern*3,rot,flip)
      end
    end end
  end
end
assert(checked >= 5 and covered.circuit and covered.gear)

-- With a clear choice, the nearby side wins even when the alternating preference
-- points across two live lanes. The rejected route must leave no reservations.
local place = get(get(get(D.plan, "settle"), "attempt"), "place_row")
local T = require("terrain")
T.clear = function() return true end
T.any_ore = function() return 0 end
for _, sd in ipairs{-1, 1} do
  local st = {cfg = {}, occ = {}, ugb = {}}
  local b = {F = frame(nil, 0, 0), flip = sd == -1, w = 9, len = 50, k = 3, lanes = {}, pre = "", axis_off = 0}
  for k = 0, 2 do b.lanes[k] = {{k = k, v0 = 1, cuts = {}}} end
  local lane = b.lanes[sd == -1 and 0 or 2][1]
  local row = place(st, b, {key = "test", pattern = {"P"}, belts = {B = "iron-plate"}}, {take = 1, inp = {B = lane}})
  assert(row.sd == sd and #row.runs == 3 and not next(st.ugb))
  assert(lane.last_branch == lane.last and lane.cuts[lane.last] == sd)
end
