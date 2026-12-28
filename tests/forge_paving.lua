-- Path: tests/forge_paving.lua | Purpose: On Aquilo every machine gets firm ground, also those that wait outside the queue for their parts.
package.path = "forge/belt/?.lua;" .. package.path
local ice = {collides_with = function(m) return m == "meltable" end}
local E = {surface = function() return {get_tile = function() return ice end} end, size = function() return 5, 5 end, log = function() end, free = function() return true end}
E.add = function(col, u) u.id = #col.units + 1; col.units[u.id] = u; col.queue[#col.queue + 1] = u.id; return u end
for _, n in ipairs{"design", "router", "terrain", "tech", "frame"} do package.loaded[n] = {} end
package.loaded.engine, package.loaded.colony = E, {PLANET = {}}
package.loaded.armory = {EMP = "electromagnetic-plant", CHIP = "quantum-processor", GUN = "railgun-turret"}
prototypes = {entity = {["cryogenic-plant"] = {collision_mask = {layers = {meltable = true}}}}}
local function upvalue(fn, name)
  for i = 1, 200 do local k, v = debug.getupvalue(fn, i); if k == name then return v end; if not k then break end end
  error(name)
end
local paving = upvalue(upvalue(require("aquilo").design, "draw"), "paving")
local function plant(x) return {kind = "cryo2", ents = {{n = "cryogenic-plant", x = x + 0.5, y = 0.5}}} end
local col = {units = {plant(0), plant(20)}, queue = {1}, scale_waiting = {2}, crossing = 0}
paving(col)
local tiles = {}
for _, u in ipairs(col.units) do for _, q in ipairs(u.tiles or {}) do tiles[q[1] .. "," .. q[2]] = u.tile end end
assert(tiles["0,0"] == "concrete" and tiles["20,0"] == "concrete" and tiles["22,2"] == "concrete", "both plants stand on concrete")
local waits = 0; for _ in pairs(col.units[2].deps or {}) do waits = waits + 1 end
assert(waits > 0, "and the second waits for it")
for _, id in ipairs(col.queue) do assert(id ~= 2, "but is not in line yet") end
assert(#col.scale_waiting == 1)
print("paving: ok")
