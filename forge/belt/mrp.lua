-- Path: forge/belt/mrp.lua | Purpose: Material planning. Turns the build queue into batches on a pool of flexible crafters.
--
-- Every pass explodes the bill of all funded units through live stock and work in progress, in queue
-- order, then hands idle crafters the first item whose ingredients exist. No fixed mall slots: any
-- machine makes whatever is short, so one missing part can never wait behind an unrelated recipe.

local Ring = require("ring")
local M = {}
local floor, ceil, min, max = math.floor, math.ceil, math.min, math.max
local CHEST, CRAFTER_IN = defines.inventory.chest, defines.inventory.crafter_input
local EMPTY = {}

local FLUIDLESS = {crafting = true, ["advanced-crafting"] = true, electronics = true}
local HAND = {crafting = true, ["hand-crafting"] = true}
function M.recipes(st)
  if st.recipes then return st.recipes end
  local out = {}
  for name, r in pairs(game.forces.player.recipes) do
    local main = r.prototype.main_product or (#r.products == 1 and r.products[1]) or nil
    if r.enabled and not r.hidden and main and main.type == "item" and main.name == name then
      local ok, cat, ings = false, nil, {}
      for c in pairs(r.prototype.categories) do
        local cn = type(c) == "string" and c or r.prototype.categories[c]
        if FLUIDLESS[cn] then ok = true end
      end
      for _, i in pairs(r.ingredients) do
        if i.type ~= "item" then ok = false end
        ings[i.name] = i.amount
      end
      local hand = false
      for c in pairs(r.prototype.categories) do local cn = type(c) == "string" and c or r.prototype.categories[c]; if HAND[cn] then hand = true end end
      if ok then out[name] = {t = r.energy, i = ings, y = main.amount or 1, hand = hand} end
    end
  end
  -- a colony may make a thing by a recipe of another name
  for item, name in pairs(st.ways or {}) do
    local r, ings = game.forces.player.recipes[name], {}
    if r and r.enabled then
      for _, i in pairs(r.ingredients) do ings[i.name] = i.amount end
      out[item] = {t = r.energy, i = ings, y = r.products[1].amount or 1, hand = true, name = name}
    end
  end
  st.recipes = out
  return out
end

-- want: item -> count to request. hold: item -> count to tolerate without requesting. Anything else is returned.
-- Slots are stable per item, so reordering can never make one filter overwrite another.
local function set_requests(req, want, slots, hold)
  local point = req.get_requester_point()
  if not point then return end
  if not point.trash_not_requested then point.trash_not_requested = true end
  local sec = point.sections[1] or point.add_section()
  local used = {}
  for name, i in pairs(slots) do
    if not want[name] and not (hold and hold[name]) then sec.clear_slot(i); slots[name] = nil else used[i] = true end
  end
  local function put(name, lo, hi)
    local i = slots[name]
    if not i then i = 1; while used[i] do i = i + 1 end; used[i] = true; slots[name] = i end
    sec.set_slot(i, {value = {type = "item", name = name, quality = "normal", comparator = "="}, min = lo, max = hi})
  end
  for name, n in pairs(want) do if n > 0 then put(name, n, hold and hold[name] and max(n, hold[name]) or nil) end end
  if hold then for name, n in pairs(hold) do if not want[name] or want[name] <= 0 then put(name, 0, n) end end end
end

M.set_requests = set_requests

local function start(c, job)
  if not job or c.recipe ~= job.item then
    -- leftovers go back to the shared chest, which returns them to the network
    -- nothing may vanish: what the chest cannot take is spilled and marked for the robots
    -- (with an engineer they go where products go. In the chest for parts nobody counts them: a rocket silo lay there for a hundred and seventy thousand ticks,
    -- while the factory gathered the parts for another one)
    local req, box = c.pair.req, storage.F.hand and c.pair.prov
    if box and box.valid then req = box end
    local function back(stack)
      local n = req.insert(stack)
      if n < stack.count then
        req.surface.spill_item_stack{position = req.position, stack = {name = stack.name, count = stack.count - n, quality = "normal"}, force = req.force, allow_belts = false}
      end
    end
    for _, left in pairs(c.m.set_recipe(job and job.item or nil)) do back({name = left.name, count = left.count}) end
    for _, ins in pairs(c.ins) do
      -- (an arm that is just being changed for a better one is gone for a moment: a game ended here)
      local h = ins.valid and ins.held_stack
      if h and h.valid_for_read then back({name = h.name, count = h.count}); h.clear() end
    end
    c.recipe = job and job.item or nil
  end
  if not job then return end
  job.f0, job.t, job.seen, job.born = c.m.products_finished, game.tick, 0, game.tick
  c.job = job
end

-- Standing stock with hysteresis. A robot leaves as soon as one item is missing, so a plain request
-- moves items one at a time; asking only when stock is low fills every robot (4 items a trip).
local function standing(req, fill, full, want, paused)
  local inv = req.get_inventory(defines.inventory.chest)
  for name, f in pairs(full) do
    f = 4 * ceil(f / 4)
    local have = inv.get_item_count(name)
    if have <= f * 0.4 then fill[name] = true elseif have >= f - 1 then fill[name] = nil end
    if fill[name] and not (paused and paused[name]) then want[name] = (want[name] or 0) + f end
  end
end
M.standing = standing
function M.tend(st)
  for _, b in pairs(st.tended) do
    if b.req.valid then
      local want = {}
      standing(b.req, b.fill, {[b.item] = b.full}, want)
      local q = want[b.item] or 0
      if q > 0 then
        local d = q - b.req.get_inventory(defines.inventory.chest).get_item_count(b.item)
        for _, t in pairs(b.req.get_requester_point().targeted_items_deliver) do if t.name == b.item then d = d - t.count end end
        if d > 0 then st.pending[b.item] = (st.pending[b.item] or 0) + d end
      end
      if q ~= b.q then b.q = q; set_requests(b.req, want, b.slots, {[b.item] = b.full + 12}) end
    end
  end
end

-- Remaining ingredient need of one running batch, net of what the machine already holds.
local function remaining(c)
  local job = c.job
  if not job then return EMPTY end
  local rem = job.n - (c.m.products_finished - job.f0)
  if c.m.is_crafting() then rem = rem - 1 end
  if rem <= 0 then return EMPTY end
  local w, inv = {}, c.m.get_inventory(CRAFTER_IN)
  for name, a in pairs(job.i) do
    local q = a * rem - inv.get_item_count(name)
    if q > 0 then w[name] = q end
  end
  return w
end
M.remaining = remaining

-- How much longer deliveries take than in a factory whose robots have been improved: 1 with the usual bonuses, 6 without any.
function M.slow()
  if storage.F and storage.F.hand then return 1 end
  local f = game.forces.player
  return max(1, 3 / (1 + f.worker_robots_speed_modifier)) * max(1, 2 / (1 + f.worker_robots_storage_bonus))
end
-- The same for how long a machine must live on one delivery. An engineer comes by every minute or so, with full pockets.
local function lag() local h = storage.F and storage.F.hand; return h and storage.F.cfg.scratch.round / 10 or M.slow() end
-- How long robots need to carry a batch in: a silo takes 2,500 parts. Counts on fifteen robots and half a minute a trip at base speed.
local function haul(job)
  if not job.haul then
    local f, parts = game.forces.player, 0
    for _, a in pairs(job.i) do parts = parts + a * job.n end
    job.haul = parts / (1 + f.worker_robots_storage_bonus) / 15 * 1800 / (1 + f.worker_robots_speed_modifier)
  end
  return job.haul
end
-- Does the engineer have in the bag all that is missing of something? (He came from the nest with ten eggs, four hundred and fifty tiles off, when the order for the biolab was given; it was taken back before he was
-- there, twelve times in a row, and he fetched ten more each time.)
M.BEAR = 30000
function M.carried(st, missing)
  local h = st.hand
  local c = h and not h.away and h.c
  local bag = c and c.valid and c.get_main_inventory and c.get_main_inventory()
  if not bag then return false end
  for n, q in pairs(missing) do if q > 0 and bag.get_item_count(n) >= q then return true end end
  return false
end
function M.refresh(st)
  local tick = game.tick
  st.pending, st.wip, st.rate = {}, {}, {}
  -- what the engineer keeps filled (workshop.lua), while there is something in it
  st.bench = {}
  for _, b in ipairs(st.benches or {}) do
    local runs = b.on ~= nil
    for _, f in ipairs(b.fill) do local x = f.ent.e; runs = runs and x and x.valid and x.get_item_count(f.item) >= 5 end
    if runs then for n, r in pairs(b.give) do st.rate[n], st.bench[n] = (st.rate[n] or 0) + r, true end end
  end
  if st.hand and M.by_hand then M.by_hand(st, st.wip) end
  st.pass = (st.pass or 0) + 1
  local patience = st.cfg.stuck_ticks * lag()
  -- (robots swap a chest or a machine for a better one between two looks: that pair waits until its record is up to date)
  for id, p in pairs(st.pairs) do if p.req and p.req.valid and not (p[1] and not p[1].m.valid) and not (p[2] and not p[2].m.valid) then
    local busy = p[1] and p[1].job or p[2] and p[2].job
    if not busy and p.sig == "" and not p.fixed and not p.labs then goto continue end
    -- a line with only standing orders changes slowly: look at it every fourth pass, reuse its figures in between
    if not busy and p.pend and (st.pass + id) % 4 ~= 0 then
      for item, r in pairs(p.rates) do st.rate[item] = (st.rate[item] or 0) + r end
      for item, d in pairs(p.pend) do st.pending[item] = (st.pending[item] or 0) + d end
      goto continue
    end
    p.rates, p.pend = {}, {}
    local want = {}
    for s = 1, 2 do
      local c = p[s]
      if c and c.job then
        local job = c.job
        local done = c.m.products_finished - job.f0
        if done ~= job.seen then job.seen = done; job.t = tick end
        if done >= job.n then
          c.job = nil
          st.made[job.item] = (st.made[job.item] or 0) + job.n * job.y
          if c.next then start(c, c.next); c.next = nil end
        elseif tick - job.t > max(patience, 1.5 * haul(job)) and tick - job.born < M.BEAR and M.carried(st, remaining(c)) then   -- (it is on its way)
        elseif tick - job.t > max(patience, 1.5 * haul(job)) then
          st.stuck[job.item] = (st.stuck[job.item] or 0) + 1
          c.shun = c.shun or {}; c.shun[job.item] = tick
          c.job, c.next = nil, nil
          -- (What it holds goes back to the chests: ten eggs, a lab and two pieces of uranium lay in a machine that nobody asked for one again, and he fetched the next ten eggs.)
          start(c, nil)
        end
        if c.job then
          local j = c.job
          st.wip[j.item] = (st.wip[j.item] or 0) + (j.n - j.seen) * j.y
        end
        -- (what goes round on the belt of the mall an arm takes from there)
        for n, q in pairs(Ring.share(st, c, remaining(c), c.job and tick - c.job.t > 3600 + 60 * c.t / c.speed)) do want[n] = (want[n] or 0) + q end
        if c.next then
          st.wip[c.next.item] = (st.wip[c.next.item] or 0) + c.next.n * c.next.y
          for n, a in pairs(c.next.i) do local q = Ring.ahead(st, c, n, a * c.next.n); if q > 0 then want[n] = (want[n] or 0) + q end end
        end
      end
    end
    -- dedicated machines run from a standing buffer until the network holds their cap
    local full, paused
    if p.fixed then for _, c in pairs(p.fixed) do
      st.rate[c.item] = (st.rate[c.item] or 0) + c.rate
      p.rates[c.item] = (p.rates[c.item] or 0) + c.rate
      -- a line at its cap stops asking but keeps its buffer: shipping it out and back would waste robots
      local run = (st.short and st.short[c.item] or 0) > 0 or (st.stock_seen and st.stock_seen[c.item] or 0) < (st.cfg.cap[c.item] or 200)
      -- while the factory is still being funded, packs wait: circuits compound faster as machines
      local defer = st.growing or (st.miles.mp4 and not st.cfg.continuous) or st.cfg.rocket_only
      if defer and st.cfg.defer[c.item] then run = false end
      
      full = full or {}
      paused = paused or {}
      for name, amt in pairs(c.i) do
        full[name] = (full[name] or 0) + max(8, amt * max(2, c.crafts * st.cfg.buffer_seconds))
        if run then paused[name] = false elseif paused[name] == nil then paused[name] = true end
      end
    end end
    if p.labs then full = {}; for _, k in pairs(st.cfg.packs) do full[k] = p.labs * 6 end end
    local base_want
    if full then
      p.fill = p.fill or {}
      base_want = {}; for n, q in pairs(want) do base_want[n] = q end
      standing(p.req, p.fill, full, want, paused)
    end
    local sig = ""
    for n, q in pairs(want) do sig = sig .. n .. q .. ";" end
    if st.hand then p.want = want end   -- the engineer looks here
    if sig ~= p.sig then
      -- tolerate a small surplus instead of paying a robot to carry it away
      local hold = {}
      for n, q in pairs(base_want or want) do hold[n] = q + 12 end
      if full then for n, q in pairs(full) do hold[n] = 4 * ceil(q / 4) + 8 + (base_want[n] or 0) end end
      p.sig = sig; p.slots = p.slots or {}; set_requests(p.req, want, p.slots, hold)
    end
    if sig ~= "" then
      local inv = p.req.get_inventory(CHEST)
      if p._log_req ~= p.req then p._log_req, p._is_log = p.req, p.req.type == "logistic-container" end
      local coming
      if p._is_log then
        local point = p.req.get_requester_point()
        local deliv = point and point.targeted_items_deliver
        if deliv and next(deliv) then
          coming = {}
          for _, t in pairs(deliv) do coming[t.name] = t.count end
        end
      end
      for n, q in pairs(want) do
        local d = q - inv.get_item_count(n) - (coming and coming[n] or 0)
        if d > 0 then st.pending[n] = (st.pending[n] or 0) + d; p.pend[n] = d end
      end
    end
    ::continue::
  end end
  Ring.deal(st)
end

-- needs: ordered list of {item, count}. stock: free items after unit reservations.
M.SHUN = 36000
function M.plan(st, needs, stock)
  local rec = M.recipes(st)
  local batch = st.cfg.batch_seconds * lag()   -- a batch must outlast the trip that brings the next one
  local load = st.hand and 400 or st.cfg.batch_load * (1 + game.forces.player.worker_robots_storage_bonus)
  local avail, wip = {}, {}
  for k, v in pairs(stock) do avail[k] = v end
  for k, v in pairs(st.wip) do wip[k] = v end
  local short, waiting = {}, {}
  local idle, late = {}, {}
  for _, p in pairs(st.pairs) do for s = 1, 2 do
    local c = p.req and p.req.valid and p[s]
    if c and not c.m.valid then c = nil end
    if c and not c.next then
      local j = c.job
      if not j then idle[#idle + 1] = c
      elseif (j.n - j.seen) * c.t / c.speed < 0.8 * batch then late[#late + 1] = c end
    end
  end end
  st.idle = #idle
  -- machines are taken from the end: idle ones before those that would only be pre-loaded
  for _, c in ipairs(idle) do late[#late + 1] = c end
  idle = late
  if #idle == 0 and st.pass % 4 ~= 0 then return end
  st.why = {}
  -- (a thing the loop has run out of is waited for as well)
  for n, q in pairs(Ring.room(st)) do if q == 0 and st.ring.n[n] < 5 then st.why["loop " .. n] = n end end
  st.by_hand = {}   -- what is left for the hands stays until the next look
  local phys = {}
  for k, v in pairs(stock) do phys[k] = v end
  local room, own = Ring.room(st)   -- what comes by belt is nobody's work here, and no chest has to hold it
  -- Machines that wait for a thing the loop has run out of, or recipes that already have a machine sitting idle waiting for ingredients.
  -- (All twenty-two once had begun one circuit each and waited for cable, or five machines sat at 0% waiting for assembling-machine-1.)
  local wait, stuck_item, now_t = {}, {}, game.tick
  local ring_on = st.ring and st.ring.on
  local SHORT_ST = defines and defines.entity_status and defines.entity_status.item_ingredient_shortage
  for _, p in pairs(st.pairs) do for s = 1, 2 do local c = p[s]; if c then
    if ring_on and c.job and c.m and c.m.valid and SHORT_ST and c.m.status == SHORT_ST and now_t - (c.job.t or now_t) > 900 + 60 * (c.t or 1) / (c.speed or 0.75) then
      stuck_item[c.job.item] = (stuck_item[c.job.item] or 0) + 1
    end
    for _, j in pairs{c.job, c.next} do
      for ing in pairs(j.i or {}) do if room[ing] and room[ing] < j.i[ing] then wait[ing] = (wait[ing] or 0) + 1 end end
    end
  end end end

  local dem, list, use, quiet
  local allowance = {}   -- one share of each dedicated line per pass, spent in queue order
  local function need(item, q, depth)
    if depth > 0 and room[item] then
      if not own[item] then return end
      local a = min(own[item], q)
      own[item] = own[item] - a; q = q - a
      if q <= 0 then return end
    end
    local a = min(avail[item] or 0, q)
    if a > 0 then avail[item] = avail[item] - a; q = q - a; use[item] = (use[item] or 0) + a end
    if q <= 0 then return end
    a = min(wip[item] or 0, q)
    if a > 0 then wip[item] = wip[item] - a; q = q - a end
    if q <= 0 then return end
    local r = rec[item]
    -- a dedicated line covers this unless the need outruns 20 s of its output
    if st.rate[item] then
      local left = allowance[item] or st.rate[item] * (st.bench[item] and 90 or 20) + 5
      local own = min(left, q)
      allowance[item] = left - own
      if not quiet then short[item] = (short[item] or 0) + own end
      q = q - own
      if q <= 0 then return end
    end
    if not r or depth > 12 then if not quiet then short[item] = (short[item] or 0) + q end return end
    local crafts = max(ceil(q / r.y), st.cfg.min_batch[item] or 1)
    local d = dem[item]
    if not d then d = {item = item, n = 0, r = r}; dem[item] = d; list[#list + 1] = d end
    d.n = d.n + crafts
    wip[item] = (wip[item] or 0) + crafts * r.y - q
    for ing, amt in pairs(r.i) do need(ing, amt * crafts, depth + 1) end
  end

  for at, group in ipairs(needs) do
    dem, list, use, quiet = {}, {}, {}, group.quiet   -- (`quiet`: made with what is left over, and nobody is to hold back because it lacks something)
    for _, n in ipairs(group) do need(n[1], n[2], 0) end
    for _, d in ipairs(list) do
      while d.n > 0 and #idle > 0 and (stuck_item[d.item] or 0) < 2 do
        local k = d.n
        -- A rocket silo takes a thousand plates of steel, and all chests together hold hardly more. It is begun with four hundred and gets the rest as it comes:
        -- waiting for the whole heap kept that and everything after it from the steel for up to two hundred thousand ticks.
        for ing, amt in pairs(d.r.i) do local have = room[ing] and ((wait[ing] or 0) < Ring.QUEUE and max(room[ing], amt) or room[ing]) or phys[ing] or 0; k = min(k, amt > 400 and have >= 0.4 * amt and max(1, floor(have / amt)) or floor(have / amt)) end
        if k < 1 then
          if not quiet then for ing, amt in pairs(d.r.i) do if not room[ing] and (phys[ing] or 0) < amt then st.why[d.item] = ing end end end
          break
        end
        -- prefer a machine already set to this recipe
        local pick
        -- (but not one that gave the same thing up lately, as long as there is another: twelve times in a row one machine got the order for a biolab with all its parts lying there, and gave it up. Ten eggs were
        -- fetched for it each time, and four labs did the work of ten for three hundred thousand ticks)
        local function shy(c) local t = c.shun and c.shun[d.item]; return t and now_t - t < M.SHUN end
        for i, c in ipairs(idle) do if c.recipe == d.item and not shy(c) then pick = i; break end end
        if not pick then for i = #idle, 1, -1 do if not shy(idle[i]) then pick = i; break end end end
        local c = table.remove(idle, pick or #idle)
        -- long recipes run for a while on one delivery; quick ones would ask for a hundred plates, carried one by one
        local parts = 0
        for _, amt in pairs(d.r.i) do parts = parts + amt end
        k = min(k, max(1, min(ceil(batch * c.speed / d.r.t), max(ceil(st.cfg.batch_seconds * c.speed / d.r.t), ceil(load / parts)))))
        local job = {item = d.item, n = k, i = d.r.i, y = d.r.y}
        c.t = d.r.t
        if c.job then c.next = job else start(c, job) end
        d.n = d.n - k
        for ing, amt in pairs(d.r.i) do
          if room[ing] and room[ing] < k * amt then wait[ing] = (wait[ing] or 0) + 1 end
          if room[ing] then room[ing] = room[ing] - k * amt else
            phys[ing] = phys[ing] - k * amt
            use[ing] = (use[ing] or 0) - k * amt
          end
        end
      end
      if d.n > 0 and #waiting < 24 then waiting[#waiting + 1] = d.item end
      if st.hand and at <= 6 and d.n > 0 and d.r.hand and #st.by_hand < 12 then st.by_hand[#st.by_hand + 1] = {item = d.item, n = d.n * d.r.y} end
    end
    -- whatever this unit still needs stays out of reach of every later unit
    for item, q in pairs(use) do if q > 0 then phys[item] = max(0, (phys[item] or 0) - q) end end
  end
  st.short = short
  st.waiting = waiting
end
return M
