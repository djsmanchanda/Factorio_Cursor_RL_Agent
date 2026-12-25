-- Path: forge/belt/ring.lua | Purpose: The belt loop of the mall: what goes round on it, how much of each, and what the arm at every machine takes.
--
-- blocks.lua draws it. Belts of plates run into it at the docks, and a row of machines beside it lays parts on it. One piece of the loop reads all of it, and a
-- wire stops what brings a thing while enough of it goes round, so that no kind can ever crowd out the others. The arm at a machine of the mall may take what its batch still
-- lacks and nothing else: the recipe can change at any time, and nothing is left over in the machine.
local M = {}
local floor, huge, max, min = math.floor, math.huge, math.max, math.min

-- How many of a thing go round. The outer lane holds what belts bring, the inner one what arms bring, about 290 each; three quarters of that is as full as a
-- lane may get while arms still find a gap.
local HOLD = {["iron-plate"] = 100, ["copper-plate"] = 45, ["steel-plate"] = 55, ["stone-brick"] = 25,
  ["iron-gear-wheel"] = 60, ["copper-cable"] = 60, ["electronic-circuit"] = 40, ["iron-stick"] = 30, ["advanced-circuit"] = 25, pipe = 30}
local BELT = {["iron-plate"] = true, ["copper-plate"] = true, ["steel-plate"] = true, ["stone-brick"] = true}
local FULL = 230
local MORE = 120   -- so many of any thing may go round while batches in hand take them and the lane has room
M.QUEUE = 2        -- machines that may stand waiting for a thing the loop has run out of; the others make what can be made
M.BIG = 300        -- of a heap larger than this (the steel of a rocket silo) the rest is carried in as well
local PATIENCE = 1800   -- a thing nobody has seen on the belt for so long is brought by hand again
local REACH = 10        -- pieces the arms of a machine fetch in the ten seconds for which things are dealt out: more is not kept from the others
local HORIZON = 120     -- seconds of what is brought that batches may count on

-- What the machines beside the loop really bring of a thing, a second. Their arms and their plates allow less than the arm that lays it on the belt could move, and that
-- was promised to batches for two minutes ahead: every machine of the mall began circuits and stood there waiting for cable. Only a time of want tells: a machine
-- that rests because enough goes round could do more.
local LOOK = 1200
local function measure(st, r)
  if game.tick - (r.look_t or -1e9) < LOOK then return end
  local span = r.look_t and (game.tick - r.look_t) / 60
  r.look_t, r.real, r.count = game.tick, r.real or {}, r.count or {}
  local sum = {}
  for _, w in ipairs(r.works) do if w.e and w.e.valid then sum[w.maker] = (sum[w.maker] or 0) + w.e.products_finished end end
  for n, q in pairs(sum) do
    local before, full = r.count[n], r.flow[n] or 0
    r.count[n] = q
    if before and span and q >= before and span < 3 * LOOK / 60 then
      local old = r.real[n] or full
      local brings = (q - before) * ((prototypes.recipe[n].main_product or prototypes.recipe[n].products[1]).amount or 1) / span
      if r.n[n] < HOLD[n] / 2 then r.real[n] = (old + brings) / 2 else r.real[n] = max(old, min(full, old + full / 8)) end
    end
  end
end
-- Red wire from the piece that counts to the arm it stops. (An upgraded arm is another arm: looked after again.)
local function wire(st, r)
  local red = defines.wire_connector_id.circuit_red
  for i, q in ipairs(r.read) do local b = q.e; if b and b.valid and r.wired[i] ~= b.unit_number then
    local c = b.get_or_create_control_behavior()
    c.read_contents = true
    c.read_contents_mode = defines.control_behavior.transport_belt.content_read_mode.entire_belt_hold
    r.wired[i] = b.unit_number
    for _, g in ipairs(r.gates) do g.wired = nil end
  end end
  -- a belt that brings a thing from far off counts itself, and stops the arm that loads it
  for _, q in ipairs(r.links or {}) do local a, b = q.arm.e, q.belt.e; if a and a.valid and b and b.valid and q.wired ~= a.unit_number .. ":" .. b.unit_number then
    local c = b.get_or_create_control_behavior()
    c.read_contents = true
    c.read_contents_mode = defines.control_behavior.transport_belt.content_read_mode.entire_belt_hold
    a.get_wire_connector(red, true).connect_to(b.get_wire_connector(red, true), false)
    a.get_or_create_control_behavior().circuit_enable_disable = true
    q.wired, q.top = a.unit_number .. ":" .. b.unit_number, nil
  end end
  for _, g in ipairs(r.gates) do local a, b = g.e, r.read[g.side].e; if a and a.valid and b and b.valid and g.wired ~= a.unit_number then
    a.get_wire_connector(red, true).connect_to(b.get_wire_connector(red, true), false)
    a.get_or_create_control_behavior().circuit_enable_disable = true
    g.wired, g.top = a.unit_number, nil
  end end
end
-- The arms to the machines, once both stand. They are kept with the machine's own two (mrp.lua, hand.lua).
local function attach(st, r)
  for i = #r.arms, 1, -1 do
    local a = r.arms[i]
    local p = st.pairs[a.take[1]]
    local c = p and p[a.take[2]]
    if c and a.e and a.e.valid then c.ins[a.take[3]], c.at[a.take[3]] = a.e, {a.x, a.y}; table.remove(r.arms, i) end
  end
end
-- (pieces a second; what a smelter gives the mall is a few plates a second, whatever its belt could carry)
local function speed(a) return a.type == "transport-belt" and 3 or a.name == "fast-inserter" and 2 or 0.8 end
-- Before every look at the mall: what goes round, what of it counts as delivered by the belt, and how much may be laid on it.
function M.tick(st, requests)
  local r = st.ring
  if not r then return end
  if not r.on then
    for _, id in ipairs(r.units) do if not st.units[id].done then return end end
    r.on = true
  end
  attach(st, r)
  wire(st, r)
  local b = r.read[1].e
  -- (robots that swap this belt for a better one leave it gone for a moment: all the figures of the last look stand until then)
  if not (b and b.valid) then r.asks = r.asks or {}; return end
  local red, lane = defines.wire_connector_id.circuit_red, {0, 0}
  r.n, r.flow = {}, {}
  for n in pairs(HOLD) do
    local q = b.get_signal({type = "item", name = n}, red)
    r.n[n] = q
    lane[BELT[n] and 1 or 2] = lane[BELT[n] and 1 or 2] + q
    if q > 0 then r.seen[n] = game.tick end
  end
  for _, g in ipairs(r.gates) do if g.wired and g.e.valid then r.flow[g.gate] = (r.flow[g.gate] or 0) + (g.pace or speed(g.e)); r.seen[g.gate] = r.seen[g.gate] or game.tick end end
  measure(st, r)
  -- Cable that is owed is copper that is owed. (Forty-five plates on seventy tiles of belt bring little more than one a second past any machine: two of them made two
  -- cables a second between them, and four hundred tiles for platforms take twenty each.)
  local cable = (r.owed["copper-cable"] or 0) - r.n["copper-cable"]
  if cable > 0 then r.owed["copper-plate"] = (r.owed["copper-plate"] or 0) + cable / 2 end
  for n, hold in pairs(HOLD) do
    -- (from the moment something brings it: machines that made their own gears took all the iron from the one that makes them for everybody. Until the belt
    -- has been without it for a while; then a dozen have to go round before anybody counts on it again)
    if not r.flow[n] then r.live[n] = nil elseif r.live[n] == false then r.live[n] = r.n[n] >= 12 else r.live[n] = game.tick - r.seen[n] < PATIENCE end
    -- batches that take more than what usually goes round get more of it while there is room on its lane
    local owed = r.owed[n] or 0
    r.top[n] = owed > hold and lane[BELT[n] and 1 or 2] < FULL and min(max(2 * hold, MORE), owed) or hold
  end
  for _, g in ipairs(r.gates) do if g.wired and g.top ~= r.top[g.gate] then
    g.top = r.top[g.gate]
    local a = g.e
    a.get_or_create_control_behavior().circuit_condition = {first_signal = {type = "item", name = g.gate}, comparator = "<", constant = g.top}
    if a.type == "inserter" then a.use_filters = false end
  end end
  -- (a hundred and fifty tiles of belt would hold twelve hundred red circuits, and blue science lives on them: only as many are sent as the batches in hand take, and a few)
  for _, q in ipairs(r.links or {}) do if q.wired and q.arm.e.valid then
    local top = max(10, min(200, (r.owed[q.item] or 0) + 60 - r.n[q.item]))
    if top ~= q.top then
      q.top = top
      q.arm.e.get_or_create_control_behavior().circuit_condition = {first_signal = {type = "item", name = q.item}, comparator = "<", constant = top}
      q.arm.e.use_filters = false
    end
  end end
  -- a chest at a dock, for what no belt brings: enough for the batches in hand and a few more
  for _, h in ipairs(r.hampers) do
    local x, n = h.ent.e, h.item
    local keep = min(200, 40 + (r.owed[n] or 0))
    h.keep = keep
    if x and x.valid and x.name == "requester-chest" and h.asked ~= keep then h.asked = keep; h.slots = h.slots or {}; requests(x, {[n] = keep}, h.slots, {[n] = keep + 20}) end
    if x and x.valid then r.n[n] = (r.n[n] or 0) + x.get_item_count(n) end
  end
  -- a part of which too little goes round although its machines never rest: more than they make is made elsewhere in the mall, as if there were no loop
  for _, w in ipairs(r.works) do if w.e and w.e.valid then
    local n = w.maker
    r.hard[n] = (r.hard[n] or 0) * 0.98 + (r.n[n] < HOLD[n] / 4 and w.e.is_crafting() and 0.02 or 0)
  end end
  r.owed, r.asks = {}, {}
end
-- What a batch still lacks (`lack`) and the belt carries, for the arm at its machine. Returns what is left to bring by hand or robot. `slow`: this machine has not
-- finished a thing for a while, so whoever comes by brings the rest as well.
function M.share(st, c, lack, slow)
  local r, arm = st.ring, c.ins[3]
  if not (r and r.on and arm and arm.valid) then return lack end
  local rest, names = {}, {}
  local more = c.ins[4] and c.ins[4].valid and c.ins[4] or nil
  local hands, box = {arm.held_stack, more and more.held_stack}, c.pair.req
  for n, q in pairs(lack) do
    if HOLD[n] then
      if r.live[n] then
        r.owed[n] = (r.owed[n] or 0) + q
        if slow then rest[n] = q elseif q > M.BIG then rest[n] = q - M.BIG end
      else rest[n] = q end
      -- (what is in its hand, or lies in the chest already, need not be fetched off the belt as well)
      for _, h in ipairs(hands) do if h.valid_for_read and h.name == n then q = q - h.count end end
      if box and box.valid then q = q - box.get_item_count(n) end
      if q > 0 then names[#names + 1] = {n, q} end
    else rest[n] = q end
  end
  table.sort(names, function(a, b) return a[1] < b[1] end)
  r.asks[#r.asks + 1] = {c = c, arm = arm, more = more, born = c.job and c.job.born or 0, list = names}
  return rest
end
-- Who may take what, once every machine has said what it lacks: the oldest batch first, as far as what goes round and comes in the next seconds. (With twenty
-- machines fishing for the same few plates each had some and none had enough.)
function M.deal(st)
  local r = st.ring
  if not (r and r.on and r.asks) then return end
  table.sort(r.asks, function(a, b) if a.born ~= b.born then return a.born < b.born end return a.arm.unit_number < b.arm.unit_number end)
  -- (while gears are short, iron for them comes first: two plates each. Everything takes gears)
  local gears = max(0, (r.owed["iron-gear-wheel"] or 0) - r.n["iron-gear-wheel"])
  local given = {["iron-plate"] = min(2 * gears, 2 * REACH)}
  for _, a in ipairs(r.asks) do
    local take = {}
    for _, q in ipairs(a.list) do
      local n = q[1]
      -- (at least three at a time: a rocket silo must not keep all steel from everybody else)
      local all = max(3, r.n[n] + 10 * (r.flow[n] or 0))
      if (given[n] or 0) < all then take[#take + 1] = n; given[n] = (given[n] or 0) + min(q[2], REACH, all / 3) end
    end
    local sig = a.arm.unit_number .. ":" .. (a.more and a.more.unit_number or 0) .. table.concat(take, ";")
    if sig ~= a.c.aim then
      a.c.aim = sig
      for _, x in ipairs{a.arm, a.more} do
        x.use_filters = true
        for i = 1, x.filter_slot_count do x.set_filter(i, take[i]) end
      end
    end
  end
  r.asks = nil
end
-- For a batch that is only planned: what of it has to be brought ahead.
function M.ahead(st, c, n, q)
  local r, arm = st.ring, c.ins[3]
  if not (r and r.on and arm and arm.valid and r.live[n]) then return q end
  r.owed[n] = (r.owed[n] or 0) + q
  return q > M.BIG and q - M.BIG or 0
end
-- What new batches may count on: what goes round, and what comes in the next minutes, less what the batches in hand will take. One piece may always be begun, by M.QUEUE machines.
-- The second list: parts of which the mall has to make some itself, and how many of them the loop still brings.
function M.room(st)
  local r = st.ring
  if not (r and r.on) then return {}, {} end
  local o, own = {}, {}
  for n, on in pairs(r.live) do if on then
    o[n] = max(0, floor(r.n[n] + HORIZON * min(r.flow[n], r.real and r.real[n] or huge) - (r.owed[n] or 0)))
    if (r.hard[n] or 0) > 0.6 then own[n] = o[n] end
  end end
  return o, own
end
return M
