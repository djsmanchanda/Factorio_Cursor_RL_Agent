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

-- Stage the longer bank first. Both banks pick up the same physical belts
-- regardless of bus rotation, without laying any tile a second time.
local shareable = get(get(get(D.plan, "settle"), "attempt"), "shareable")
local function paired(r, rot, sd, mixed)
  local st = {cfg = {lane_cap = 14.2}, occ = {}, ugb = {}}
  local b = {F = frame(nil, 0, 0, rot), w = 21, len = 50, k = 7, lanes = {}, pre = "", axis_off = rot % 2}
  local lane, out = {}, {item = r.product, cuts = {}}
  for i, slot in ipairs{"A", "B", "D"} do
    local k = sd == -1 and i or 6-i
    lane[slot] = {k=k, item=r.belts[slot], v0=1, cuts={}}
    b.lanes[k] = {lane[slot]}
  end
  local function bank(n)
    return {out=out, side=1, take=n, inp=lane, want=sd, need={A=1,B=1,D=1}, joint=mixed and {A=true,B=true}}
  end
  local a, c = bank(2), bank(1)
  assert(shareable(st.cfg, r, a, c))
  c.need.B = 13
  assert(not shareable(st.cfg, r, a, c))
  c.need.B = 1
  local top, bottom = place(st, b, r, a, c)
  assert(top and bottom and out.joined and (not not a.joint) == mixed, r.key)
  local grid = {}
  local function add(e)
    local k = e.x * 4096 + e.y
    assert(not grid[k], "duplicate " .. e.n)
    grid[k] = e
  end
  for _, row in ipairs{top,bottom} do
    for _, e in ipairs(row.runs) do add(e) end
    for i=0,row.cells-1,#r.pattern do
      local last = i + #r.pattern-1
      for _,e in ipairs(B.row_belts(row.F,row.spec,i,last,row.row.joint)) do add(e) end
      for _,e in ipairs(B.row_cells(row.F,row.spec,row.seq,i,last,"assembling-machine-2",row.row.joint)) do add(e) end
    end
  end
  for _, entry in ipairs{{"B",1},{"A",0}} do
    local slot,q = entry[1],entry[2]
    if r.belts[slot] and not (mixed and q == 0) then
      local x,y = bottom.F:at(2.5,q+0.5)
      local belt = assert(grid[x*4096+y])
      assert(belt.n == "transport-belt" and belt.d == bottom.F:dir(4))
      local u,v = top.F:at(2.5,(r.belts.A and not mixed and 1-q or q)+0.5)
      assert(x == u and y == v)
    end
  end
  return grid
end
for _,r in ipairs(specs) do
  if r.key == "gear" or r.key == "circuit" or r.key == "advanced" then
    for rot=0,3 do for _,side in ipairs{-1,1} do
      paired(r,rot,side,false)
      if r.belts.A then paired(r,rot,side,true) end
    end end
  end
end

-- Three adjacent pairs. The outer feed is a single belt even when demand
-- opens the last pair first.
local function repeat_banks(r, side)
  local st = {cfg = {lane_cap=14.2}, occ={}, ugb={}}
  local b = {F=frame(nil,0,0,0), w=27, len=90, k=9, lanes={}, pre="", axis_off=0}
  local inputs, banks = {}, {}
  for i,slot in ipairs{"A","B","D"} do
    local k = side == -1 and i+2 or 6-i
    inputs[slot] = {k=k,item=r.belts[slot],v0=1,cuts={}}
    b.lanes[k]={inputs[slot]}
  end
  for i=1,3 do
    local out = {item=r.product,cuts={}}
    local function bank(n)
      return {side=n, out=out, take=2, inp=inputs, want=side, need={A=1,B=1,D=1}}
    end
    local top,bottom = place(st,b,r,bank(1),bank(2),banks[#banks])
    assert(top and bottom)
    if i>1 then assert(top.feed and top.feed.cut and banks[#banks].feed == top.feed, "unshared pair "..i) end
    banks[#banks+1]=top
    banks[#banks+1]=bottom
  end
  local tiles, belts, separate = {}, 0, 0
  local function put(e)
    local k = e.x*4096+e.y
    assert(not tiles[k], "overlap "..e.x..","..e.y)
    tiles[k]=e
  end
  for _,i in ipairs{5,6,3,4,1,2} do
    local p=banks[i]
    if p.feed and p.feed.runs then
      for _,e in ipairs(p.feed.runs) do put(e) end
      p.feed.runs=nil
    end
    for _,e in ipairs(p.runs) do put(e) end
    for n=0,p.cells-1,#r.pattern do
      local last=n+#r.pattern-1
      separate = separate + #B.row_belts(p.F,B.compact(r),n,last)
      for _,e in ipairs(B.row_belts(p.F,p.spec,n,last,nil,nil,p.feed)) do
        put(e)
        belts = belts + 1
      end
      for _,e in ipairs(B.row_cells(p.F,p.spec,p.seq,n,last,"assembling-machine-2")) do put(e) end
    end
  end
  assert(belts == 384 and separate == 576)
  assert(banks[6].v0+9-banks[1].v0 == 46)
end
for _,r in ipairs(specs) do
  if r.key=="advanced" then repeat_banks(r,1); repeat_banks(r,-1) end
end
