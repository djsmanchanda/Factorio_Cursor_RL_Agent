-- Path: forge/belt/fleet.lua | Purpose: More robots when the work outruns them, and solar farms when the boilers do.
local T = require("terrain")
local E = require("engine")
local frame = require("frame")
local K = require("tech")
local M = {}
local floor, abs, max, min = math.floor, math.abs, math.max, math.min

---------------------------------------------------------------- robots
-- A hangar is a requester chest and an inserter beside a roboport: robots bring new robots, the inserter puts them to work.
local SIDE = {{1, 0, 4}, {-1, 0, 12}, {0, -1, 0}, {0, 1, 8}}
local function hangar(st)
  for _, p in ipairs(st.ports) do if st.posts[p.k].active then
    for _, d in ipairs(SIDE) do for _, s in ipairs{-1.5, -0.5, 0.5, 1.5} do
      local function at(name, f, dir, opt) local e = {n = name, x = p.x + d[1] * f + abs(d[2]) * s, y = p.y + d[2] * f + abs(d[1]) * s, d = dir}; for k, v in pairs(opt or {}) do e[k] = v end return e end
      local ents = {at("inserter", 2.5, d[3]), at("requester-chest", 3.5, nil, {hangar = true})}
      local ok = E.free(st, ents)
      for _, e in ipairs(ents) do ok = ok and T.clear(floor(e.x), floor(e.y), 1, 1) end
      if ok then
        E.claim(st, ents)
        local pole = E.spot(st, ents[1].x, ents[1].y, "medium-electric-pole", 3)
        if pole then E.claim(st, {pole}); ents[3] = pole; E.join(st, ents); return E.add(st, {kind = "hangar", ents = ents, frame = p.k}) end
        return
      end
    end end
  end end
end
-- A new game has no robots until the labs know them and the second bus makes their frames. The engineer then sets the mall's roboport and puts the
-- first ones in; the other ports follow where the lines run. Robots build whatever blueprint they reach, beside the engineer.
function M.first(st, promote)
  if not st.hand or game.tick % 300 >= st.cfg.plan_every then return end
  local h = st.hand
  if not h.port then
    if K.locked("construction-robot") or K.locked("roboport") or not st.tapped["flying-robot-frame"] then return end
    local m = st.designs[1].mall
    local ents = {{n = "roboport", x = m.x + 21, y = m.y + 13}, {n = "big-electric-pole", x = m.x + 21, y = m.y + 16}}
    E.join(st, ents, nil, true)
    st.robots_up = true
    h.port = E.add(st, {kind = "port", key = "p0", ents = ents}).id
    local c = st.cfg.scratch.robots
    local ids = {h.port}
    for _, n in ipairs{"construction-robot", "logistic-robot"} do if not K.locked(n) then
      local u = E.add(st, {kind = "robots", ents = {}, extra = {[n] = c.first}, loads = {{n = n, q = c.first, x = m.x + 21, y = m.y + 13}}})
      u.deps = {[h.port] = true}
      ids[#ids + 1] = u.id
    end end
    promote(st, ids)
    E.log{event = "robots", name = "first", want = c.first}
  elseif st.units[h.port].done and #st.wait_ports > 0 and (st.port_t or 0) + 1800 < game.tick then
    -- one port at a time, the nearest to those that stand first
    local best, bd
    for i, w in ipairs(st.wait_ports) do for _, q in ipairs(st.ports) do if st.posts[q.k] and st.posts[q.k].active then
      local d = max(abs(q.x - w.e.x), abs(q.y - w.e.y))
      if d <= 49 and (not bd or d < bd) then best, bd = i, d end
    end end end
    if best then
      local w = table.remove(st.wait_ports, best)
      st.port_t = game.tick
      E.add(st, {kind = "port", key = w.key, ents = {w.e}})
    end
  end
end
-- `strain`: how long every robot of a kind has been out while work was waiting, smoothed over some minutes.
function M.robots(st, net, promote)
  local c = st.cfg.bots
  if not c or st.hand and not st.robots_up or not st.tapped["flying-robot-frame"] or game.tick % 60 >= st.cfg.plan_every then return end
  local waiting = #st.queue + #st.active
  st.strain = st.strain or {["construction-robot"] = 0, ["logistic-robot"] = 0}
  local out = {["construction-robot"] = net.available_construction_robots == 0 and #st.active > 6, ["logistic-robot"] = net.available_logistic_robots == 0 and waiting > 0}
  local have = {["construction-robot"] = net.all_construction_robots, ["logistic-robot"] = net.all_logistic_robots}
  if not st.fleet then st.fleet = {want = {}}; for n, q in pairs(have) do st.fleet.want[n] = q end end
  local f = st.fleet
  for _, n in ipairs{"construction-robot", "logistic-robot"} do
    st.strain[n] = st.strain[n] + ((out[n] and 1 or 0) - st.strain[n]) * 0.02
    if st.strain[n] > c.strain and have[n] >= f.want[n] and f.want[n] < c.most then
      if st.hand and not st.hand.away then
        local p = st.ports[1]
        f.want[n] = f.want[n] + c.step; st.strain[n] = 0
        promote(st, {E.add(st, {kind = "robots", ents = {}, extra = {[n] = c.step}, loads = {{n = n, q = c.step, x = p.x, y = p.y}}}).id})
        E.log{event = "robots", name = n, want = f.want[n], waiting = waiting}
        return
      end
      if not f.unit then f.unit = hangar(st); if not f.unit then return end; promote(st, {f.unit.id}) end
      f.want[n] = f.want[n] + c.step
      st.strain[n] = 0
      promote(st, {E.add(st, {kind = "robots", ents = {}, extra = {[n] = c.step}}).id})
      E.log{event = "robots", name = n, want = f.want[n], waiting = waiting}
    end
  end
  if st.hangar and st.hangar.valid then
    local point = st.hangar.get_requester_point()
    local sec = point.sections[1] or point.add_section()
    for i, n in ipairs{"construction-robot", "logistic-robot"} do
      local lack = f.want[n] - have[n]
      if lack > 0 then sec.set_slot(i, {value = {type = "item", name = n, quality = "normal", comparator = "="}, min = lack}) else sec.clear_slot(i) end
    end
  end
end

---------------------------------------------------------------- solar farm
-- A field is 18 x 18: four rows of six panels, a band of accumulators between them and a substation in the middle that powers all of it.
-- Over a day and a night it gives one megawatt, and the accumulators carry it through the night. Roboports stand round the farm.
M.FIELD, M.FIELD_MW = 18, 1.0
function M.field(F)
  local e = {F:ent("substation", 8, 8, nil, 2, 2)}
  for _, b in ipairs{0, 3, 12, 15} do for a = 0, 15, 3 do e[#e + 1] = F:ent("solar-panel", a, b, nil, 3, 3) end end
  for b = 6, 10, 2 do for a = 0, 16, 2 do
    if not (a == 8 and b == 8) then e[#e + 1] = F:ent("accumulator", a, b, nil, 2, 2) end
  end end
  return e
end
-- Ground for `nx` by `ny` fields, well away from the factory. The nearest one beyond `st.cfg.solar.away` wins.
local function site(st, nx, ny)
  local w, h, best = nx * M.FIELD, ny * M.FIELD, nil
  for x = -T.R + 10, T.R - 10 - w, 6 do for y = -T.R + 10, T.R - 10 - h, 6 do
    local d = max(abs(x + w / 2 - st.hub.x), abs(y + h / 2 - st.hub.y))
    if d >= st.cfg.solar.away then
      local near = 1e9
      for _, p in ipairs(st.ports) do near = min(near, max(abs(p.x - x - w / 2), abs(p.y - y - h / 2))) end
      if (not best or near < best.v) and E.buildable(x - 5, y - 5, w + 10, h + 10) and E.rect_free(st, x, y, w, h) then best = {v = near, x = x, y = y, nx = nx, ny = ny, used = 0} end
    end
  end end
  return best
end
-- One more field, or nil when there is no ground left.
function M.solar(st)
  if not st.cfg.solar or not st.tapped.battery then return end
  local s = st.farm
  if not s or s.used >= s.nx * s.ny then
    if not T.ready() then T.survey(E.surface()) end
    s = site(st, 5, 4) or site(st, 3, 3) or site(st, 2, 2)
    if not s then return end
    st.farm = s
    -- all of it is taken at once, so that no pole or roboport of the first field stands in the next one
    st.tag = "farm"
    E.claim_rect(st, s.x, s.y, s.nx * M.FIELD, s.ny * M.FIELD)
    E.log{event = "farm", x = s.x, y = s.y, fields = s.nx * s.ny}
  end
  local i, j = s.used % s.nx, floor(s.used / s.nx)
  s.used = s.used + 1
  local F = frame(nil, s.x + i * M.FIELD, s.y + j * M.FIELD, 0)
  E.emit(st, "solar", M.field(F), {size = 30})
  st.solar_planned = (st.solar_planned or 0) + M.FIELD_MW
  return true
end
return M
