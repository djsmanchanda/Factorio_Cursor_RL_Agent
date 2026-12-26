# Path: tests/test_forge_check_plan.py | Purpose: The plan checker must catch the breaks that once stopped a belt factory.
import importlib.util
import shutil
import subprocess
from collections import Counter
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("check_plan", Path(__file__).parents[1] / "forge/check_plan.py")
cp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cp)
pytestmark = pytest.mark.contracts


def ent(n, x, y, d=0, kind="k", recipe=False, io=False):
    return dict(n=n, x=x + 0.5, y=y + 0.5, d=d, kind=kind, uid=1, recipe=recipe, io=io)


def belts(*xs, y=0, d=4, kind="k"):
    return [ent("transport-belt", x, y, d, kind) for x in xs]


def test_belt_runs_through_an_underground_pair():
    ents = belts(0, 5) + [ent("underground-belt", 1, 0, 4, io="input"), ent("underground-belt", 4, 0, 4, io="output")]
    _, feeds, dead, bad, clash = cp.check(ents)
    assert not bad and not clash
    assert (5, 0) in cp.reach(feeds, [(0, 0)])


def test_two_belts_on_one_tile_are_a_clash():
    *_, clash = cp.check(belts(0, 1, kind="lane") + belts(1, kind="trunk"))
    assert clash == [((1, 0), "lane", "trunk")]


def test_entrance_that_pairs_with_another_entrance_is_bad():
    ents = [ent("underground-belt", 0, 0, 4, io="input"), ent("underground-belt", 2, 0, 4, io="input"), ent("underground-belt", 4, 0, 4, io="output")]
    _, _, _, bad, _ = cp.check(ents)
    assert bad[0][2] == "pairs with another entrance"


def test_red_undergrounds_reach_seven_tiles_and_only_pair_with_red():
    red = [dict(ent("underground-belt", 0, 0, 4, io="input"), hop=7), dict(ent("underground-belt", 7, 0, 4, io="output"), hop=7)]
    assert not cp.check(red)[3]
    mixed = [red[0], dict(ent("underground-belt", 5, 0, 4, io="output"), hop=5)]
    assert cp.check(mixed)[3][0][2] == "no exit"


def test_a_plant_with_one_fluid_takes_it_only_at_its_first_port():
    plant = ent("chemical-plant", 0, 0, 0, recipe="solid-fuel-from-light-oil")
    left, _ = cp.pipes([plant, ent("pipe", -1, -2)])
    right, _ = cp.pipes([plant, ent("pipe", 1, -2)])
    assert left == [(1, {"solid-fuel-from-light-oil:light": 1})]
    assert right == []


def test_water_and_crude_pipes_side_by_side_are_one_system():
    well = [ent("pumpjack", 0, 5, 0), ent("pipe", 1, 3), ent("pipe", 1, 2)]
    pump = [ent("offshore-pump", 4, 2, 0), ent("pipe", 3, 2)]
    apart, _ = cp.pipes(well + pump)
    joined, _ = cp.pipes(well + pump + [ent("pipe", 2, 2)])
    assert not any("WELL" in c and "PUMP" in c for _, c in apart)
    assert any("WELL" in c and "PUMP" in c for _, c in joined)


def test_a_water_pipe_at_the_end_of_a_steam_engine_holds_two_fluids():
    pump = [ent("offshore-pump", 4, -3, 0), ent("pipe", 3, -3), ent("pipe", 2, -3), ent("pipe", 1, -3)]
    engine = ent("steam-engine", 0, 0, 0)
    beside, _ = cp.pipes(pump + [engine])
    touching, _ = cp.pipes(pump + [engine, ent("pipe", 0, -3)])
    assert not any("steam-engine:steam" in c for _, c in beside)
    assert any("steam-engine:steam" in c and "PUMP" in c for _, c in touching)


def test_a_pipe_drawn_twice_is_reported():
    assert cp.doubled([ent("pipe", 0, 0), ent("pipe", 1, 0), ent("pipe", 0, 0)]) == [("pipe", 0.5, 0.5)]


@pytest.mark.parametrize("deep", [False, True])
@pytest.mark.parametrize("rotation", range(4))
def test_workshop_balances_oil(rotation, deep):
    """Draw the actual workshop off the start grid, with one pipe at each inlet."""
    if not shutil.which("lua"):
        pytest.skip("requires Lua")
    drawing = subprocess.check_output(["lua", "-"], cwd=Path(__file__).parents[1] / "forge/belt", text=True, input="""
script = {register_metatable = function() end}
local shop = require("workshop")
local F = require("frame")(nil, 100, 100, %d)
local o = shop.plan(F, %s)
local x0, y0 = F:tile(-7, 8)
local axis = F:dir(12) %% 8 == 0 and 1 or 0
assert(o.ug[1] == (x0 * 4096 + y0) * 2 + axis)
local x, y, w, h = F:rect(shop.X, shop.Y, shop.W, %s)
for _, port in ipairs{o.water, o.crude} do table.insert(o.pipes, F:ent("pipe", port[1], port[2])) end
local all = {o.pipes, o.works}
for _, q in ipairs(o.later) do all[#all + 1] = q.works end
for _, list in ipairs(all) do for _, e in ipairs(list) do
  if e.stock then
    assert(e.box.n == "storage-tank" and (e.x-e.box.x)^2 + (e.y-e.box.y)^2 <= 9^2)
  end
  print(e.n, e.x - x + 100, e.y - y + 100, e.d or 0, e.recipe or "-", w, h)
end end
""" % ((rotation, "true", "shop.DEEP") if deep else (rotation, "false", "shop.H")))
    occupied, ents = set(), []
    for line in drawing.splitlines():
        n, x, y, d, recipe, width, height = line.split()
        x, y = int(float(x)), int(float(y))
        w, h = (3, 3) if n == "storage-tank" else cp.SIZE.get(n, (1, 1))
        for i in range(x - w // 2, x + w // 2 + 1):
            for j in range(y - h // 2, y + h // 2 + 1):
                assert 100 <= i < 100 + int(width) and 100 <= j < 100 + int(height)
                assert (i, j) not in occupied
                occupied.add((i, j))
        ents.append(ent(n, x, y, int(d), recipe=recipe))
    assert not cp.unpowered(ents)
    next(e for e in ents if e["n"] == "medium-electric-pole")["kind"] = "start"
    assert not cp.loose(ents)
    systems, orphan = cp.pipes(ents)
    assert not orphan
    expected = {
        "crude": {"advanced-oil-processing"},
        "water": {"advanced-oil-processing", "heavy-oil-cracking", "light-oil-cracking", "sulfur", "sulfuric-acid", "concrete"},
        "heavy": {"advanced-oil-processing", "lubricant", "heavy-oil-cracking"},
        "light": {"advanced-oil-processing", "heavy-oil-cracking", "light-oil-cracking"} | ({"solid-fuel-from-light-oil", "rocket-fuel"} if deep else set()),
        "gas": {"advanced-oil-processing", "light-oil-cracking", "sulfur"},
        "lubricant": {"lubricant", "electric-engine-unit"},
        "acid": {"sulfuric-acid", "battery", "processing-unit"},
    }
    assert len(systems) == len(expected)
    for _, ports in systems:
        fluid = next(iter(ports)).split(":")[1]
        assert set(ports) == {f"{recipe}:{fluid}" for recipe in expected.pop(fluid)}


@pytest.mark.parametrize("right", [False, True])
def test_workshop_exports_only_into_the_basic_gas_line(right):
    if not shutil.which("lua"):
        pytest.skip("requires Lua")
    drawing = subprocess.check_output(["lua", "-"], cwd=Path(__file__).parents[1] / "forge/belt", text=True, input="""
script = {register_metatable = function() end}
local E, D, T, B = require("engine"), require("design"), require("terrain"), require("blocks")
local shop, frame = require("workshop"), require("frame")
T.firm, T.any_ore = function() return true end, function() return 0 end
local size = {["chemical-plant"]=3, ["assembling-machine-2"]=3, ["oil-refinery"]=5, ["storage-tank"]=3}
prototypes = {entity=setmetatable({}, {__index=function(_, n)
  return {tile_width=size[n] or 1, tile_height=size[n] or (n=="pump" and 2 or 1)}
end})}
local right = %s
local F, G = frame(nil, 100, 100, 0), frame(nil, 140, 60, 0, not right, right)
local o, b = shop.plan(F), B.oil(G, 3, 1)
local oil = {F=G, o=b, row={nr=3}}
local st = {occ={}, fl={}, ug={}, journal={}}
local function emit(es)
  for _, e in ipairs(es) do print(e.n, e.x, e.y, e.d or 0, e.recipe or "-") end
end
for _, list in ipairs{o.pipes, o.works, b.pipes, b.sulfur, b.plastic[1]} do E.claim(st, list); emit(list) end
for _, list in ipairs(b.refineries) do E.claim(st, list); emit(list) end
for _, k in ipairs(o.ug) do st.ug[k] = true end
E.claim_rect(st, G:rect(0, 0, B.oil_len(3) - 3, B.OIL_H))
local mark, span = #st.journal, D.PIPE_SPAN
for row=2,4 do
  local _, x, y = B.gas_inlet(G, 3, row)
  st.fl[(x+1)*4096+y] = true
end
assert(not shop.export_gas(st, F, o, oil) and #st.journal == mark)
local _, x, y = B.gas_inlet(G, 3, right and 2 or 4)
st.fl[(x+1)*4096+y] = nil
if right then st.occ[106*4096+100] = true end
D.PIPE_SPAN = 1
assert(not shop.export_gas(st, F, o, oil) and #st.journal == mark)
D.PIPE_SPAN = span
local link, pump = shop.export_gas(st, F, o, oil)
assert(link and pump.d == 0 and pump.box == o.gas and pump.stock.comparator == ">")
emit(link); emit{pump}
""" % str(right).lower())
    ents = []
    for line in drawing.splitlines():
        n, x, y, d, recipe = line.split()
        ents.append(dict(n=n, x=float(x), y=float(y), d=int(d), recipe=recipe, kind="shop"))
    assert not cp.doubled(ents)
    systems, _ = cp.pipes(ents)
    gas = [c for _, c in systems if any(k.endswith(":gas") for k in c)]
    assert len(gas) == 1
    assert set(gas[0]) == {"advanced-oil-processing:gas", "light-oil-cracking:gas", "sulfur:gas",
                           "basic-oil-processing:gas", "plastic-bar:gas"}
    assert gas[0]["sulfur:gas"] == 2


@pytest.mark.parametrize("piece, expected", [
    ("frames", {"low-density-structure": 3}),
    ("tiles", {"space-platform-foundation": 2, "copper-cable": 1}),
])
@pytest.mark.parametrize("rotation", range(4))
def test_workshop_frames_stand_apart_and_have_power(rotation, piece, expected):
    if not shutil.which("lua"):
        pytest.skip("requires Lua")
    drawing = subprocess.check_output(["lua", "-"], cwd=Path(__file__).parents[1] / "forge/belt", text=True, input="""
script = {register_metatable = function() end}
local shop = require("workshop")
local F = require("frame")(nil, 100, 100, %d)
for _, e in ipairs((shop.%s(F))) do print(e.n, e.x, e.y, e.d or 0, e.recipe or "-") end
""" % (rotation, piece))
    ents = [ent(n, float(x), float(y), int(d), recipe=recipe) for n, x, y, d, recipe in (line.split() for line in drawing.splitlines())]
    assert Counter(e["recipe"] for e in ents if e["n"] == "assembling-machine-2") == expected
    assert not cp.doubled(ents) and not cp.unpowered(ents)
