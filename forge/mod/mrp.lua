-- Path: forge/mod/mrp.lua | Purpose: Material planning. Turns the build queue into batches on a pool of flexible crafters.
--
-- Every pass explodes the bill of all funded units through live stock and work in progress, in queue
-- order, then hands idle crafters the first item whose ingredients exist. No fixed mall slots: any
-- machine makes whatever is short, so one missing part can never wait behind an unrelated recipe.
local M = {}
local floor, ceil, min, max = math.floor, math.ceil, math.min, math.max

local FLUIDLESS = {crafting = true, ["advanced-crafting"] = true, electronics = true}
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
      if ok then out[name] = {t = r.energy, i = ings, y = main.amount or 1} end
    end
  end
  st.recipes = out
  return out
end

local function set_requests(req, want)
  local point = req.get_requester_point()
  if not point then return end
  if not point.trash_not_requested then point.trash_not_requested = true end
  local sec = point.sections[1] or point.add_section()
  local i = 0
  for name, n in pairs(want) do
    if n > 0 then
      i = i + 1
      sec.set_slot(i, {value = {type = "item", name = name, quality = "normal", comparator = "="}, min = n})
    end
  end
  for k = sec.filters_count, i + 1, -1 do sec.clear_slot(k) end
end

M.set_requests = set_requests

local function start(c, job)
  if c.recipe ~= job.item then
    -- leftovers go back to the shared chest, which returns them to the network
    for _, left in pairs(c.m.set_recipe(job.item)) do c.pair.req.insert(left) end
    for _, ins in pairs(c.ins) do
      local h = ins.held_stack
      if h.valid_for_read then c.pair.req.insert(h); h.clear() end
    end
    c.recipe = job.item
  end
  job.f0, job.t, job.seen = c.m.products_finished, game.tick, 0
  c.job = job
end

-- Remaining ingredient need of one running batch, net of what the machine already holds.
local function remaining(c)
  local job, w = c.job, {}
  if not job then return w end
  local rem = job.n - (c.m.products_finished - job.f0)
  if c.m.is_crafting() then rem = rem - 1 end
  if rem <= 0 then return w end
  local inv = c.m.get_inventory(defines.inventory.crafter_input)
  for name, a in pairs(job.i) do
    local q = a * rem - inv.get_item_count(name)
    if q > 0 then w[name] = q end
  end
  return w
end

function M.refresh(st)
  local tick = game.tick
  st.pending, st.wip, st.rate = {}, {}, {}
  for _, p in pairs(st.pairs) do if p.req then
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
        elseif tick - job.t > st.cfg.stuck_ticks then
          st.stuck[job.item] = (st.stuck[job.item] or 0) + 1
          c.job, c.next = nil, nil
        else
          st.wip[job.item] = (st.wip[job.item] or 0) + (job.n - done) * job.y
        end
        if c.job then for n, q in pairs(remaining(c)) do want[n] = (want[n] or 0) + q end end
        if c.next then
          st.wip[c.next.item] = (st.wip[c.next.item] or 0) + c.next.n * c.next.y
          for n, a in pairs(c.next.i) do want[n] = (want[n] or 0) + a * c.next.n end
        end
      end
    end
    -- dedicated machines run from a standing buffer until the network holds their cap
    if p.fixed then for _, c in pairs(p.fixed) do
      st.rate[c.item] = (st.rate[c.item] or 0) + c.rate
      if (st.stock_seen and st.stock_seen[c.item] or 0) < (st.cfg.cap[c.item] or 200) + min(600, st.short and st.short[c.item] or 0) then
        for name, amt in pairs(c.i) do want[name] = (want[name] or 0) + ceil(amt * max(6, c.rate * 12)) end
      end
    end end
    if p.labs then for _, k in pairs(st.cfg.packs) do want[k] = p.labs * 4 end end
    local sig = ""
    for n, q in pairs(want) do sig = sig .. n .. q .. ";" end
    if sig ~= p.sig then p.sig = sig; set_requests(p.req, want) end
    if sig ~= "" then
      local inv = p.req.get_inventory(defines.inventory.chest)
      local coming = {}
      for _, t in pairs(p.req.get_requester_point().targeted_items_deliver) do coming[t.name] = t.count end
      for n, q in pairs(want) do
        local d = q - inv.get_item_count(n) - (coming[n] or 0)
        if d > 0 then st.pending[n] = (st.pending[n] or 0) + d end
      end
    end
  end end
end

-- needs: ordered list of {item, count}. stock: free items after unit reservations.
function M.plan(st, needs, stock)
  local rec = M.recipes(st)
  local avail, wip = {}, {}
  for k, v in pairs(stock) do avail[k] = v end
  for k, v in pairs(st.wip) do wip[k] = v end
  local short, waiting = {}, {}
  st.why = {}
  local idle, late = {}, {}
  for _, p in pairs(st.pairs) do for s = 1, 2 do
    local c = p.req and p[s]
    if c and not c.next then
      local j = c.job
      if not j then idle[#idle + 1] = c
      elseif (j.n - j.seen) * c.t / c.speed < 8 then late[#late + 1] = c end
    end
  end end
  st.idle = #idle
  for _, c in ipairs(late) do idle[#idle + 1] = c end
  local phys = {}
  for k, v in pairs(stock) do phys[k] = v end

  local dem, list, use
  local function need(item, q, depth)
    local a = min(avail[item] or 0, q)
    if a > 0 then avail[item] = avail[item] - a; q = q - a; use[item] = (use[item] or 0) + a end
    if q <= 0 then return end
    a = min(wip[item] or 0, q)
    if a > 0 then wip[item] = wip[item] - a; q = q - a end
    if q <= 0 then return end
    local r = rec[item]
    -- a dedicated line covers this unless the need outruns 20 s of its output
    if st.rate[item] and q <= st.rate[item] * 20 + 5 then short[item] = (short[item] or 0) + q; return end
    if not r or depth > 12 then short[item] = (short[item] or 0) + q; return end
    local crafts = max(ceil(q / r.y), st.cfg.min_batch[item] or 1)
    local d = dem[item]
    if not d then d = {item = item, n = 0, r = r}; dem[item] = d; list[#list + 1] = d end
    d.n = d.n + crafts
    wip[item] = (wip[item] or 0) + crafts * r.y - q
    for ing, amt in pairs(r.i) do need(ing, amt * crafts, depth + 1) end
  end

  for _, group in ipairs(needs) do
    dem, list, use = {}, {}, {}
    for _, n in ipairs(group) do need(n[1], n[2], 0) end
    for _, d in ipairs(list) do
      while d.n > 0 and #idle > 0 do
        local k = d.n
        for ing, amt in pairs(d.r.i) do k = min(k, floor((phys[ing] or 0) / amt)) end
        if k < 1 then
          for ing, amt in pairs(d.r.i) do if (phys[ing] or 0) < amt then st.why[d.item] = ing end end
          break
        end
        -- prefer a machine already set to this recipe
        local pick
        for i, c in ipairs(idle) do if c.recipe == d.item then pick = i; break end end
        local c = table.remove(idle, pick or #idle)
        k = min(k, max(1, ceil(st.cfg.batch_seconds * c.speed / d.r.t)))
        local job = {item = d.item, n = k, i = d.r.i, y = d.r.y}
        c.t = d.r.t
        if c.job then c.next = job else start(c, job) end
        d.n = d.n - k
        for ing, amt in pairs(d.r.i) do
          phys[ing] = phys[ing] - k * amt
          use[ing] = (use[ing] or 0) - k * amt
        end
      end
      if d.n > 0 and #waiting < 24 then waiting[#waiting + 1] = d.item end
    end
    -- whatever this unit still needs stays out of reach of every later unit
    for item, q in pairs(use) do if q > 0 then phys[item] = max(0, (phys[item] or 0) - q) end end
  end
  st.short = short
  st.waiting = waiting
end
return M
