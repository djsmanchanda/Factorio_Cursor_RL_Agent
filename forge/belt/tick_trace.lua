-- Path: forge/belt/tick_trace.lua | Purpose: Record state changes after every simulated tick without changing planner or world state.
local M = {}
local previous, progress, study
local function engineer(st)
  local h, world = st.hand, storage.world or "nauvis"
  if not h then return "none", "-" end
  if h.away then
    for _, trip in ipairs(st.trips or {}) do
      local remote = trip.col and trip.col.hand
      if remote and not remote.away and remote.c.valid then h, world = remote, trip.world; break end
    end
  end
  if h.away or not h.c.valid then return "transit", "-" end
  local task = h.dig and "mine " .. h.dig.n or h.doing or "idle"
  return world, (h.c.walking_state.walking and "walk " or "") .. task
end

function M.tick(st, tick, network)
  local f, silo = game.forces.player, st.silo
  local name, value = f.current_research and f.current_research.name or "-", f.research_progress
  local labs = name == "-" and "none" or name ~= study and "change" or value > progress and "working" or "flat"
  study, progress = name, value
  local world, action = engineer(st)
  local net, p = network(), st.ship and st.ship.p
  local location = p and p.valid and (p.space_location and p.space_location.name or "flight") or "-"
  local state = table.concat({world, action, name, labs,
    net and net.all_construction_robots or 0, net and net.available_construction_robots or 0,
    silo and silo.valid and silo.rocket_parts or "-", silo and silo.valid and silo.rocket_silo_status or "-",
    location, #st.queue, #st.active, st.held and 1 or 0, st.wall and 1 or 0, tick % st.cfg.plan_every == 0 and 1 or 0}, "\t")
  -- Heartbeats bound the unknown tail on interruption. The last tick of a completed test is always explicit.
  local terminal = script.test_arg and (tick >= st.cfg.max_ticks or st.miles[st.cfg.stop_at])
  if state ~= previous or tick % 600 == 0 or terminal then
    helpers.write_file("ticks.tsv", tick .. "\t" .. state .. "\n", true)
    previous = state
  end
end
return M
