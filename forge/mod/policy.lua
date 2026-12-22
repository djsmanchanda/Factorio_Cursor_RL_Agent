-- Path: forge/mod/policy.lua | Purpose: Evolved settings for the repository's start save, verified to MP4 and a rocket.
-- Sites and build order only make sense on this map, so other seeds fall back to config.lua and pick their own.
return {seed = 2359350696, values = [=[
{
  "px": 38,
  "py": 45,
  "order": [["iron", 3], ["copper", 1], ["gear", 1], ["craft", 3], ["circuit", 1], ["copper", 2], ["iron", 5], ["iron", 9], ["steel", 3], ["brick", 1], ["coal", 1], ["copper", 4], ["steel", 4], ["oil", 1], ["plastic", 1], ["iron", 11], ["plastic", 2], ["circuit", 3], ["copper", 6], ["craft", 7], ["gear", 2], ["advanced", 2], ["steel", 7], ["band", 1], ["advanced", 5], ["steel", 9], ["iron", 13], ["stone", 1], ["band", 2], ["band", 3]],
  "ladder": [0.08, 0.16, 0.25, 0.35, 0.5],
  "boost": {"iron": 1.2, "copper": 1.2, "circuit": 1.2, "advanced": 1.2, "gear": 1.5, "lab": 1.15, "plastic": 0.7, "steel": 0.85},
  "band_halves": 2,
  "steel_halves": 2,
  "steam_blocks": 2,
  "power_cells": 24,
  "power_radius": 200,
  "power_margin": 0.85,
  "power_ceiling": 1.1,
  "robot_mw": 2.5,
  "frame_cost": 40,
  "batch_seconds": 10,
  "buffer_seconds": 40,
  "window_units": 30,
  "invest_rung": 0.25,
  "invest_ticks": 120000,
  "growth_share": 0,
  "grow_until": 400000,
  "mods_rung": 0.25,
  "crude_per_jack": 22,
  "hold_subs": 12,
  "hold_ports": 8,
  "machine_late": "assembling-machine-2"
}]=]}
