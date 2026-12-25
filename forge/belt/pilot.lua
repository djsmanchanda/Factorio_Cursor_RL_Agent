-- Path: forge/belt/pilot.lua | Purpose: The first labs. A start without research earns its first technologies from packs the mall makes by hand.
--
-- Four labs round one requester chest, close to the mall. Robots bring red and green packs. Once the belt-fed labs hold both, the
-- pilot is taken down and its labs go back to the mall.
local T = require("terrain")
local E = require("engine")
local frame = require("frame")
local K = require("tech")
local P = {}
local floor, abs, max, min, ceil = math.floor, math.abs, math.max, math.min, math.ceil
local N, EA, SO, W = 0, 4, 8, 12
P.PACKS = {["automation-science-pack"] = true, ["logistic-science-pack"] = true}

-- Needed only by a start that has red or green technologies still to earn before belts can run.
function P.known() return not K.locked("assembling-machine-2") end
local function block(F)
  return {F:ent("requester-chest", 4, 4, nil, 1, 1, {pilot = "chest"}), F:ent("medium-electric-pole", 3, 3),
    F:ent("lab", 0, 3, N, 3, 3, {pilot = "lab"}), F:ent("inserter", 3, 4, EA), F:ent("lab", 6, 3, N, 3, 3, {pilot = "lab"}), F:ent("inserter", 5, 4, W),
    F:ent("lab", 3, 0, N, 3, 3, {pilot = "lab"}), F:ent("inserter", 4, 3, SO), F:ent("lab", 3, 6, N, 3, 3, {pilot = "lab"}), F:ent("inserter", 4, 5, N)}
end
-- Ground is claimed with the mall; the labs are built as soon as somebody knows how.
-- By hand: labs in fours round a small pole, filled from the engineer's pockets.
local function hand_site(st, n)
  local m, best = st.mall[1], nil
  local w = 7 * ceil(n / 4)
  -- (a walk to labs further out is a small price: without any, nothing is ever learnt)
  for _, far in ipairs{45, 120} do if not best then
    for x = m.x - far, m.x + far + 15 do for y = m.y - far, m.y + far + 15 do
      local v = abs(x + w / 2 - m.x - 9) + abs(y + 3 - m.y - 9)
      if (not best or v < best.v) and E.buildable(x, y, w, 7) and E.rect_free(st, x - 1, y - 1, w + 2, 9) then best = {v = v, x = x, y = y} end
    end end
  end end
  if not best then E.log{event = "pilot", why = "no ground"}; return end
  st.pilot = {ents = {}, labs = {}, wait = {}, x = best.x + w / 2, y = best.y + 3.5}
  for k = 0, ceil(n / 4) - 1 do
    local pole = {n = "small-electric-pole", x = best.x + 7 * k + 3.5, y = best.y + 3.5}
    for i, d in ipairs{{1.5, 1.5}, {5.5, 1.5}, {1.5, 5.5}, {5.5, 5.5}} do
      local ents = {{n = "lab", x = best.x + 7 * k + d[1], y = best.y + d[2], pilot = "lab"}}
      if i == 1 then ents[2] = pole end
      E.claim(st, ents)
      for _, e in ipairs(ents) do st.pilot.ents[#st.pilot.ents + 1] = e end
      st.pilot.wait[#st.pilot.wait + 1] = ents
    end
  end
end
-- `n` labs in all.
function P.labs(st, n)
  if not st.pilot then hand_site(st, st.cfg.scratch.labs) end
  local p = st.pilot
  if not p then return end
  p.up = p.up or 0
  while p.up < min(n, #p.wait) do
    p.up = p.up + 1
    local ents = p.wait[p.up]
    if ents[2] then E.join(st, ents) end
    for i = 3, #ents do p.ents[#p.ents + 1] = ents[i] end
    E.add(st, {kind = "pilot", ents = ents})
  end
end
function P.site(st)
  local m, best = st.mall[1], nil
  for _, q in ipairs(st.ports) do
    for x = floor(q.x) - 24, floor(q.x) + 15 do for y = floor(q.y) - 24, floor(q.y) + 15 do
      local v = abs(x + 4 - m.x - 11) + abs(y + 4 - m.y - 9)
      if (not best or v < best.v) and E.buildable(x, y, 9, 9) and E.rect_free(st, x - 1, y - 1, 11, 11) then best = {v = v, x = x, y = y, k = q.k} end
    end end
  end
  if not best then E.log{event = "pilot", why = "no ground"}; return end
  local ents = block(frame(nil, best.x, best.y, 0))
  E.claim(st, ents)
  E.join(st, ents)
  -- the chest, the pole and one lab first; the other three follow when parts allow
  local first, rest = {}, {{ents[5], ents[6]}, {ents[7], ents[8]}, {ents[9], ents[10]}}
  for i = 1, 4 do first[i] = ents[i] end
  for i = 11, #ents do first[#first + 1] = ents[i] end   -- the poles that join it to the grid
  st.pilot = {ents = ents, x = best.x + 4, y = best.y + 4}
  E.add(st, {kind = "pilot", ents = first, frame = best.k})
  for _, r in ipairs(rest) do E.add(st, {kind = "pilot", ents = r, frame = best.k}) end
end
function P.stands(st) return st.pilot and not st.pilot.gone and (st.pilot.chest and st.pilot.chest.valid or st.pilot.labs and #st.pilot.labs > 0) or false end
-- Ask for the packs of the present technology. Returns what the mall should make, as one group. `ahead`: how many it may have in the works;
-- a pack passes four machines, and with slow robots every step takes a minute.
function P.tend(st, set_requests, ahead)
  local p = st.pilot
  if not P.stands(st) then return end
  local f, s = E.force(), E.surface()
  -- the belts have taken over when the big labs hold both packs
  if st.lab_up and st.pilot_from then
    local lab = st.pilot_from
    if lab.valid then
      local inv, all = lab.get_inventory(defines.inventory.lab_input), true
      for n in pairs(P.PACKS) do all = all and inv.get_item_count(n) > 0 end
      if all then
        p.gone = true
        -- its poles stay: by now other parts of the grid hang from them
        local gone = {}
        for _, e in ipairs(p.ents) do if not E.WIRE[e.n] then gone[#gone + 1] = e end end
        E.add(st, {kind = "clear", ents = {}, remove = gone, tag = "pilot"})
        E.log{event = "pilot", why = "belts deliver"}
        return
      end
    end
  end
  local t, want, group = f.current_research, {}, {}
  local lab_n = st.hand and max(1, #p.labs) or 4
  if t then
    -- a few more than the technology takes, plus a standing lookahead buffer in scratch games so labs stay fed across transitions
    local rest = ceil(t.research_unit_count * (1 - f.research_progress)) + 4
    if st.hand then rest = max(rest, min(ahead, lab_n * 4)) end
    for _, g in pairs(t.research_unit_ingredients) do
      if not P.PACKS[g.name] then want, group = {}, {}; break end
      local have, short, each = 0, 0, st.hand and min(12, max(4, ceil(rest * g.amount / lab_n))) or 0
      for _, e in ipairs(p.ents) do if e.pilot == "lab" then
        local m = s.find_entity("lab", {e.x, e.y})
        local q = m and m.get_inventory(defines.inventory.lab_input).get_item_count(g.name)
        if q then have = have + q; short = short + max(0, each - q) end
      end end
      local lack = max(0, rest * g.amount - have)
      if st.hand then
        -- shared out over the labs, and every one of them needs its share: what others hold is of no use to it. What lies in the pockets and chests is
        -- counted by the mall.
        lack = max(lack, short)
        want[g.name] = each
        if lack > 0 then group[#group + 1] = {g.name, min(lack, ahead)} end
      elseif lack > 0 then
        want[g.name] = min(lack, 24)
        local chest = p.chest.get_inventory(defines.inventory.chest).get_item_count(g.name)
        if lack > chest then group[#group + 1] = {g.name, min(lack - chest, ahead)} end
      end
    end
  elseif st.hand and not st.lab_up then
    -- keep unlocked pilot packs topped up during brief gaps between technologies
    for _, pname in ipairs{"automation-science-pack", "logistic-science-pack"} do
      if not K.locked(pname) then
        local each, short = 4, 0
        for _, e in ipairs(p.ents) do if e.pilot == "lab" then
          local m = s.find_entity("lab", {e.x, e.y})
          local q = m and m.get_inventory(defines.inventory.lab_input).get_item_count(pname)
          if q then short = short + max(0, each - q) end
        end end
        want[pname] = each
        if short > 0 then group[#group + 1] = {pname, min(short, ahead)} end
      end
    end
  end
  if st.hand then p.feed = want; return #group > 0 and group or nil end
  p.slots = p.slots or {}
  local sig = ""
  for n, q in pairs(want) do sig = sig .. n .. q .. ";" end
  if sig ~= p.sig then p.sig = sig; set_requests(p.chest, want, p.slots, {}) end
  return #group > 0 and group or nil
end
return P
