-- Path: forge/belt/frame.lua | Purpose: Local coordinate frames, so every block is drawn once and placed in any orientation.
--
-- A frame is plain data with a registered metatable. The design is kept in `storage`, and a save file cannot hold functions.
local floor, min, max = math.floor, math.min, math.max
local Frame = {}
Frame.__index = Frame
script.register_metatable("forge_frame", Frame)

-- A frame maps local tiles (a, b) to its parent: optional mirrors, then `rot` quarter turns clockwise, then an offset.
-- Directions use Factorio's 16 steps: north 0, east 4, south 8, west 12.
local function frame(parent, ox, oy, rot, mx, my)
  return setmetatable({parent = parent, ox = ox, oy = oy, rot = rot or 0, mx = mx or false, my = my or false}, Frame)
end
function Frame:at(a, b)
  local rot = self.rot
  if self.mx then a = -a end
  if self.my then b = -b end
  if rot == 1 then a, b = -b, a elseif rot == 2 then a, b = -a, -b elseif rot == 3 then a, b = b, -a end
  a, b = self.ox + a, self.oy + b
  if self.parent then return self.parent:at(a, b) end
  return a, b
end
function Frame:dir(d)
  if self.mx and (d == 4 or d == 12) then d = 16 - d end
  if self.my and (d == 0 or d == 8) then d = 8 - d end
  d = (d + 4 * self.rot) % 16
  if self.parent then return self.parent:dir(d) end
  return d
end
function Frame:tile(a, b)
  local x, y = self:at(a + 0.5, b + 0.5)
  return floor(x), floor(y)
end
-- World rectangle x, y, w, h covering local tiles a..a+w-1, b..b+h-1.
function Frame:rect(a, b, w, h)
  local x1, y1 = self:at(a, b)
  local x2, y2 = self:at(a + w, b + h)
  local x, y = min(x1, x2), min(y1, y2)
  return floor(x + 0.01), floor(y + 0.01), floor(max(x1, x2) - x + 0.01), floor(max(y1, y2) - y + 0.01)
end
-- Entity whose lowest local tile is (a, b) and which covers w x h local tiles.
function Frame:ent(name, a, b, d, w, h, extra)
  local x, y = self:at(a + (w or 1) / 2, b + (h or 1) / 2)
  local e = {n = name, x = x, y = y, d = d and self:dir(d) or nil}
  if extra then for k, v in pairs(extra) do e[k] = v end end
  return e
end
return frame
