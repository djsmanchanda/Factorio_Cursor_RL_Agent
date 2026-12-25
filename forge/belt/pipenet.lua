-- Path: forge/belt/pipenet.lua | Purpose: Which drawn pipes hang together, and how far they span: a net of more than 320 tiles stops flowing altogether.
local P = {}
local floor, huge, max, min = math.floor, math.huge, math.max, math.min
-- north, east, south, west: the side a buried pipe surfaces on is its direction
local SIDES = {[0] = {0, -1}, [4] = {1, 0}, [8] = {0, 1}, [12] = {-1, 0}}
P.LIMIT, P.DIVE = 315, 10   -- (between tile centres, with some room for the edges and the ends of a pump)
local function key(x, y) return floor(x) * 65536 + floor(y) end

function P.span(lists)
  local x0, x1, y0, y1 = huge, -huge, huge, -huge
  for _, l in ipairs(lists) do for _, e in ipairs(l) do x0, x1, y0, y1 = min(x0, e.x), max(x1, e.x), min(y0, e.y), max(y1, e.y) end end
  return max(x1 - x0, y1 - y0)
end
-- Everything in `lists` that is joined to the piece on tile (x, y), or, when none of them lies there, to those beside it. Pumps part two nets.
function P.net(lists, x, y)
  local at, open, seen, net = {}, {}, {}, {}
  for _, l in ipairs(lists) do for _, e in ipairs(l) do if e.n == "pipe" or e.n == "pipe-to-ground" then at[key(e.x, e.y)] = e end end end
  local function take(e) if e and not seen[e] then seen[e] = true; open[#open + 1] = e end end
  -- the piece beside `x, y` on side `d`, if it opens towards it
  local function beside(x, y, d)
    local e = at[key(x + SIDES[d][1], y + SIDES[d][2])]
    return e and (e.n == "pipe" or e.d == (d + 8) % 16) and e or nil
  end
  take(at[key(x, y)])
  if #open == 0 then for d = 0, 12, 4 do take(beside(x, y, d)) end end
  while #open > 0 do
    local e = table.remove(open)
    net[#net + 1] = e
    if e.n == "pipe" then for d = 0, 12, 4 do take(beside(e.x, e.y, d)) end
    else
      take(beside(e.x, e.y, e.d))
      -- underground it runs away from the side it opens to, up to the first one that faces the other way
      local back = (e.d + 8) % 16
      for q = 1, P.DIVE do
        local o = at[key(e.x + q * SIDES[back][1], e.y + q * SIDES[back][2])]
        if o and o.n == "pipe-to-ground" and o.d == back then take(o); break end
        if o and o.n == "pipe-to-ground" and o.d == e.d then break end
      end
    end
  end
  return net
end
-- The first place in `run` (its pieces, one after the other) where a pump can take two tiles of straight open pipe, with no more than the limit between it and
-- the far end of `net`. Returns the index of the first of the two.
function P.straight(run, net)
  for i = 2, #run - 2 do
    if P.span{net, {table.unpack(run, 1, i - 1)}} > P.LIMIT then return end
    local a, b, c, d = run[i - 1], run[i], run[i + 1], run[i + 2]
    local dx, dy = b.x - c.x, b.y - c.y
    if b.n == "pipe" and c.n == "pipe" and math.abs(dx) + math.abs(dy) == 1 and a.x - b.x == dx and a.y - b.y == dy and c.x - d.x == dx and c.y - d.y == dy then return i, dx, dy end
  end
end
return P
