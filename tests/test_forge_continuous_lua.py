# Path: tests/test_forge_continuous_lua.py | Purpose: Exercise continuing research and output-based supply choices.
import shutil
import subprocess
from pathlib import Path

import pytest


def test_continuous_policy():
    lua = shutil.which("lua")
    if not lua:
        pytest.skip("requires Lua")
    subprocess.run([lua, "-"], cwd=Path(__file__).resolve().parents[1] / "forge/mod", check=True,
                   text=True, input="""
local policy = require("continuous")
local config = require("config")
assert(config.load().stop_at == "mp4")
helpers = {json_to_table = function() return {continuous=true} end}
local st = {cfg=config.load("{}"), built={lab=2}, miles={mp4=700800, rocket=1025122}}
assert(st.cfg.stop_at == "time_only")
local function candidate(n, pack)
  return {enabled=true, researched=false, research_unit_count=n, level=4, prerequisites={},
          research_unit_ingredients={{name=pack or "production-science-pack", amount=1}}}
end
local tech = candidate(2000)
local f = {technologies={[st.cfg.research]=tech}}
f.technologies.steel = candidate(2250)
f.technologies.space = candidate(1, "space-science-pack")
f.technologies.locked = candidate(1)
f.technologies.locked.prerequisites = {tech}
assert(policy.choose(f, st.cfg.packs) == st.cfg.research)
tech.research_unit_count = 3000
assert(policy.choose(f, st.cfg.packs) == "steel")
local queued = 0
f.add_research = function(name) assert(name == "steel"); queued = queued + 1; return true end
policy.tick(st, f, 0, function() end)
f.current_research = tech
policy.tick(st, f, 30)
assert(queued == 1)
local function observe(t, science, parts)
  policy.observe(st, t, science, parts, function() end)
end
st.queue = {1}
policy.observe(st, 0, 0, 0, function() end, true)
policy.observe(st, 36000, 0, 0, function() end, true)
assert(policy.pause(st, "production-science-pack", 36000))
observe(0, 0, 0)
observe(36000, 1, 0)
assert(st.policy.mode == "science" and policy.pause(st, "rocket-fuel", 36000))
assert(not policy.pause(st, "rocket-fuel", 37800))
observe(72000, 51, 6)
assert(st.policy.mode == "rocket" and policy.pause(st, "chemical-science-pack", 72000))
assert(not policy.pause(st, "chemical-science-pack", 73800))
observe(108000, 51, 7)
assert(st.policy.mode == "science")
""")
