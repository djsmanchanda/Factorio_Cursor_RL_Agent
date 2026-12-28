-- Path: tests/forge_handoff.lua | Purpose: The engineer leaves a working colony with its first rocket; one for the packs is not waited for.
defines = {rocket_silo_status = {rocket_ready = 7, building_rocket = 0}, inventory = {crafter_input = 1, cargo_landing_pad_main = 2}}
local H = require("handoff")
local net = {valid = true, network_id = 1, all_construction_robots = 5, all_logistic_robots = 5}
local surface = {find_logistic_network_by_position = function() return net end, find_entity = function() return {valid = true, energy = 1} end,
  count_entities_filtered = function() return 0 end}
local empty = {get_item_count = function() return 0 end}
local function box() return {valid = true, position = {x = 0, y = 0}, surface = surface, energy = 1, rocket_parts = 0, get_inventory = function() return empty end} end
local silo = box(); silo.rocket_silo_status = 7
local col = {cfg = {}, silo = silo, pad = box(), hand = {c = {valid = true, crafting_queue_size = 0}}, base = {x = 0, y = 0}, role = {packs = box()},
  dark = {}, queue = {}, active = {}, units = {}, flow = {good = 1000}}
local P = {PACK = "pack", STOCK = {["rocket-fuel"] = 100}}
local function why() local ok, w = H.ready(col, P, 1000); return ok and "go" or w end
assert(why() == "go", "a rocket stands there and the packs flow")
col.cfg.export_first = true; assert(why() == "export rocket", "unless it is asked for")
col.cfg.export_first = nil
assert(not H.spare(col, P) and H.spare(col, {}), "nothing lies there for a second one")
silo.rocket_parts = 50; assert(H.spare(col, P)); silo.rocket_parts = 0
silo.rocket_silo_status = 0; assert(why() == "ride", "there is none yet")
silo.rocket_silo_status = 7; col.flow.good = -5000; assert(why() == "flow", "nothing has been made for a while")
col.flow.good = 1000; col.dark = {1}; assert(why() == "power")
-- A piece that is `aside` does not keep him, unless he has come back for it.
col.dark, col.units, col.queue = {}, {{aside = true, extra = {egg = 1}, ents = {}}}, {1}
assert(why() == "go")
-- Unless it is worth a while of waiting beside the rocket.
col.units[1].stay = true; assert(why() == "local work"); col.stay_t = col.stay_t - H.STAY; assert(why() == "go", "but not for ever")
col.units[1].stay = nil
col.stock_seen = {}
col.units[1].aside = nil; assert(why() == "local work"); col.units[1].aside = true
-- What a demolisher broke is mended by robots as soon as the part comes; other pieces without their parts still need him.
surface.find_logistic_networks_by_construction_area = function() return {net} end
net.get_item_count = function() return 0 end
col.units[2] = {kind = "mend", ents = {{n = "fast-underground-belt", x = 5, y = 5}}}; col.queue = {1, 2}
assert(why() == "go", "one belt is no reason to stay")
col.units[2].kind = "works"; assert(why() == "local work")
col.units[2].kind = "bank"; assert(why() == "local work", "the first accumulators stand before he leaves")
col.units[2].unmanned = true; assert(why() == "go", "for the others he does not wait")
col.units[2].kind = "mend"; surface.find_logistic_networks_by_construction_area = function() return {} end; assert(why() == "local work", "no robot gets there")
col.units[2], col.queue = nil, {1}
col.crew_for = "carbon-fiber"; assert(why() == "carbon-fiber")
H.observe(col, P, {get_input_count = function() return 1 end}, 1000); assert(not col.rescue, "he has not left")
col.departed = 900; H.observe(col, P, {get_input_count = function() return 2 end}, 1000); assert(col.rescue == 1000, "so somebody goes there")
