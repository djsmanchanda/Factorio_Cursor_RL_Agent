-- Path: tests/forge_multisilo.lua | Purpose: Verify multi-silo block geometry, zero overlaps, and pole connectivity across all orientations.
package.path = "./?.lua;" .. package.path
script = {register_metatable = function() end}
local frame, B = require("frame"), require("blocks")
local floor, abs, max = math.floor, math.abs, math.max
local SIZE = {["rocket-silo"] = {9, 9}}
local function size(n) return (SIZE[n] or {1, 1})[1], (SIZE[n] or {1, 1})[2] end

for _, count in ipairs{1, 2, 3, 4} do
  assert(B.silo_w(count) == 14 + 10 * (count - 1))
  for rot = 0, 3 do
    for _, mirror in ipairs{false, true} do
      local F = frame(nil, 0, 0, rot, mirror)
      local belts, primary, extra = B.silo(F, count)
      assert(#primary == 7 and primary[1].silo == true)
      assert((count == 1 and extra == nil) or (#extra == count - 1))
      local occ, all, poles = {}, {}, {}
      local function add(list)
        for _, e in ipairs(list) do
          all[#all + 1] = e
          if e.n == "medium-electric-pole" then poles[#poles + 1] = e end
          local w, h = size(e.n)
          local x0, y0 = floor(e.x - w / 2 + 0.01), floor(e.y - h / 2 + 0.01)
          for x = x0, x0 + w - 1 do
            for y = y0, y0 + h - 1 do
              local k = x .. "," .. y
              assert(not occ[k], string.format("overlap at %s for count=%d rot=%d mirror=%s: %s on %s", k, count, rot, tostring(mirror), e.n, tostring(occ[k])))
              occ[k] = e.n
            end
          end
        end
      end
      add(belts); add(primary)
      for _, group in ipairs(extra or {}) do add(group) end
      -- Every pole in the multi-silo block must form a single connected component with span <= 9.
      local seen, q, head = {[1] = true}, {1}, 1
      while q[head] do
        local a = poles[q[head]]; head = head + 1
        for i, b in ipairs(poles) do
          if not seen[i] and (a.x - b.x) ^ 2 + (a.y - b.y) ^ 2 <= 81 then
            seen[i] = true; q[#q + 1] = i
          end
        end
      end
      assert(#q == #poles, string.format("disconnected poles in multi-silo count=%d rot=%d: %d/%d", count, rot, #q, #poles))
    end
  end
end
