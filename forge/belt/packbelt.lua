-- Path: forge/belt/packbelt.lua | Purpose: Keeps the belts that bring packs to the labs free of anything no lab takes.
--
-- The run for military packs is laid piece by piece past the lanes of both buses. On two drawings a few hundred plates got onto it before it was whole, slid to the last arm and
-- stayed there: seventeen hundred packs stood behind them, the guns of the freighter were never studied, and its engineer waited beside a finished ship for four million ticks. A player
-- takes such plates off by hand. So does this, and they go into the chests.
local B = require("blocks")
local E = require("engine")
local M = {}
M.EVERY = 1200
-- What a lab takes, by the lab's own list. (Asked by the type of the item, no pack was one: the belts were cleared of a hundred military packs every five minutes.)
local INPUT
local function pack(n)
  if not INPUT then
    INPUT = {spoilage = true}
    for _, l in ipairs{"lab", "biolab"} do local p = prototypes.entity[l]; for _, i in ipairs(p and p.lab_inputs or {}) do INPUT[i] = true end end
  end
  return INPUT[n] or false
end
local function belt(x) return x and x.valid and (x.type == "transport-belt" or x.type == "underground-belt" or x.type == "splitter") end
-- What lies on a belt and is no pack, taken off when `net` can store it.
local function strip(x, net, taken)
  for i = 1, x.get_max_transport_line_index() do
    local line = x.get_transport_line(i)
    for _, q in ipairs(line.get_contents()) do if not pack(q.name) then
      local room = net and net.insert{name = q.name, count = q.count} or 0
      if room > 0 then
        local n = line.remove_item{name = q.name, count = room}
        if n < room then net.remove_item{name = q.name, count = room - n} end
        taken[q.name] = (taken[q.name] or 0) + n
      end
    end end
  end
end
local function dirty(x)
  for i = 1, x.get_max_transport_line_index() do for _, q in ipairs(x.get_transport_line(i).get_contents()) do if not pack(q.name) then return true end end end
  return false
end
-- The last tiles before the arm of each lab row, for the lane that `k` is.
local function feeds(st, k)
  local out = {}
  for _, l in ipairs(st.designs[1].labs or {}) do for a = 0, B.FEED - 1 do
    local x, y = l.F:at(4 * l.cells + 2 + a + 0.5, 2 + k + 0.5)
    out[#out + 1] = {x = x, y = y}
  end end
  return out
end
function M.tick(st)
  local d = st.D2
  if not pack("automation-science-pack") then return end   -- (without a list nothing is known to be foreign)
  if not d or not st.campus_t or game.tick % M.EVERY >= st.cfg.plan_every then return end
  local s, net = E.surface(), nil
  for _, x in pairs(d.exports or {}) do
    local ends, bad = {}, false
    for _, q in ipairs(feeds(st, x.k)) do
      local e = s.find_entities_filtered{position = {q.x, q.y}, type = {"transport-belt", "splitter"}, limit = 1}[1]
      if belt(e) then ends[#ends + 1] = e; bad = bad or dirty(e) end
    end
    if bad then
      net = net or s.find_logistic_network_by_position({st.mall[1].x + 9, st.mall[1].y + 9}, E.force())
      local taken, from = {}, nil
      for _, e in ipairs(ends) do strip(e, net, taken) end
      -- (a run lists its pieces from the labs back: the last one with something foreign on it is where that got on)
      for _, l in ipairs{x.arm or {}, x.run or {}} do for _, e in ipairs(l) do if belt(e.e) and dirty(e.e) then from = {e.x, e.y}; strip(e.e, net, taken) end end end
      if next(taken) then E.log{event = "pack_belt", pack = x.item, taken = taken, from = from} end
    end
  end
end
return M
