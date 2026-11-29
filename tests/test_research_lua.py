# Path: tests/test_research_lua.py
# Purpose: Protect live research option discovery and repeatable-level gating.

from pathlib import Path
import json
import shutil
import subprocess

import pytest


MODULE = Path(__file__).resolve().parents[1] / "factorio_mod" / "research.lua"
LUA = shutil.which("lua") or shutil.which("lua5.4") or shutil.which("lua5.1")


def test_research_mod_registers_open_options_and_remembers_explicit_target() -> None:
    source = MODULE.read_text(encoding="utf-8")

    assert 'commands.add_command("research_options"' in source
    assert "research_targets()[force.name] = requested_name" in source
    assert 'current_target = remembered' in source
    assert '"queued-next"' in source
    assert 'local active_technology = active and force.technologies[active.name]' in source
    assert 'if not technology.researched then' in source


def test_research_mod_allows_only_the_immediate_repeatable_level() -> None:
    source = MODULE.read_text(encoding="utf-8")

    assert 'requested_level == technology.level + 1' in source
    assert 'return false, "future"' in source
    assert 'if state == "future" then' in source


def test_research_status_report_is_named_by_validated_request_id() -> None:
    source = MODULE.read_text(encoding="utf-8")

    assert 'payload.request_id:match("^[%w_-]+$")' in source
    assert 'request_id = request_id' in source
    assert 'local suffix = status.request_id or tostring(game.tick)' in source
    assert 'research_status_" .. suffix .. ".json"' in source


@pytest.mark.skipif(LUA is None, reason="Lua interpreter unavailable")
def test_research_inline_and_research_bundle_behavioral() -> None:
    mod_dir = MODULE.parent
    script = f'''
package.path = "{mod_dir.as_posix()}/?.lua;" .. package.path
local function to_json(val)
  if type(val) == "nil" then return "null" end
  if type(val) == "boolean" or type(val) == "number" then return tostring(val) end
  if type(val) == "string" then
    return '"' .. val:gsub('\\\\', '\\\\\\\\'):gsub('"', '\\\\"') .. '"'
  end
  local is_arr = (#val > 0)
  if is_arr then
    local parts = {{}}
    for i = 1, #val do parts[#parts + 1] = to_json(val[i]) end
    return "[" .. table.concat(parts, ",") .. "]"
  end
  local keys = {{}}
  for k in pairs(val) do keys[#keys + 1] = k end
  table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
  local parts = {{}}
  for _, k in ipairs(keys) do
    parts[#parts + 1] = to_json(tostring(k)) .. ":" .. to_json(val[k])
  end
  return "{{" .. table.concat(parts, ",") .. "}}"
end

commands = {{ registered = {{}} }}
function commands.add_command(name, _, fn) commands.registered[name] = fn end
writes = {{}}
rcon_prints = {{}}
rcon = {{ print = function(msg) rcon_prints[#rcon_prints + 1] = msg end }}
defines = {{
  entity_status = {{ working = 1, no_power = 2 }},
  inventory = {{ lab_input = 1 }},
}}
storage = {{}}
local next_param = nil
helpers = {{
  json_to_table = function(_) return next_param end,
  table_to_json = to_json,
  write_file = function(path, body, _) writes[#writes + 1] = {{ path = path, body = body }} end,
}}
local mp3 = {{
  name = "mining-productivity-3",
  level = 3,
  researched = true,
  enabled = true,
  research_unit_count = 1000,
  research_unit_energy = 60,
  research_unit_ingredients = {{{{ name = "automation-science-pack", amount = 1 }}}},
  prototype = {{ level = 1, max_level = 100 }},
}}
local auto = {{
  name = "automation",
  level = 1,
  researched = false,
  enabled = true,
  research_unit_count = 10,
  research_unit_energy = 10,
  research_unit_ingredients = {{{{ name = "automation-science-pack", amount = 1 }}}},
  prototype = {{ level = 1, max_level = 1 }},
}}
local lab_inv = {{ valid = true, get_contents = function() return {{{{ name = "automation-science-pack", quality = "normal", count = 5 }}}} end }}
local lab = {{ valid = true, unit_number = 7, position = {{ x = 1.5, y = 2.5 }}, status = 1, get_inventory = function() return lab_inv end }}
local surface = {{ name = "nauvis", find_entities_filtered = function() return {{ lab }} end }}
local force = {{
  name = "player",
  technologies = {{ ["mining-productivity-3"] = mp3, ["automation"] = auto }},
  research_queue = {{}},
  current_research = nil,
  research_progress = 0,
  laboratory_speed_modifier = 0.5,
  add_research = function(name)
    if name == "mining-productivity-3" then
      force.research_queue = {{ mp3 }}
      force.current_research = mp3
      mp3.level = 4
      mp3.researched = false
      return true
    end
    return false
  end,
}}
prototypes = {{ entity = {{ lab = {{ get_researching_speed = function() return 1.0 end }} }} }}
game = {{ tick = 500, surfaces = {{ nauvis = surface }}, forces = {{ player = force }} }}

dofile("{MODULE.as_posix()}")
require = function() error("require is unavailable after control.lua parsing") end

-- 1) Default research_status writes disk file, no rcon output.
next_param = {{ force = "player", technology = "mining-productivity-4", request_id = "req1" }}
commands.registered.research_status({{ parameter = "{{}}" }})
assert(#writes == 1 and #rcon_prints == 0)

-- 2) Inline research_status emits __RCON_JSON__: and skips disk write.
next_param = {{ force = "player", technology = "mining-productivity-4", request_id = "req2", inline = true }}
commands.registered.research_status({{ parameter = "{{}}" }})
assert(#writes == 1 and #rcon_prints == 1)
assert(rcon_prints[1]:sub(1, 14) == "__RCON_JSON__:")

-- 3) research_bundle inline emits all 4 sections with options filtered to canonical_name.
next_param = {{ surface = "nauvis", force = "player", technology = "mining-productivity-4", inline = true }}
commands.registered.research_bundle({{ parameter = "{{}}" }})
assert(#writes == 1 and #rcon_prints == 2)
print(rcon_prints[2])
'''
    proc = subprocess.run([LUA, "-"], input=script, text=True, capture_output=True)
    assert proc.returncode == 0, proc.stderr
    line = proc.stdout.strip()
    assert line.startswith("__RCON_JSON__:")
    bundle = json.loads(line[len("__RCON_JSON__:"):])
    assert bundle["ok"] is True
    assert bundle["research"]["technology"]["canonical_name"] == "mining-productivity-3"
    assert bundle["science"]["labs"]["total"] == 1
    assert bundle["capacity"]["canonical"] == "mining-productivity-3"
    assert bundle["capacity"]["unit_energy"] == 60
    assert bundle["capacity"]["lab_speed"] == 1.0
    assert bundle["capacity"]["speed_bonus"] == 0.5
    opts = bundle["options"]["options"]
    assert len(opts) == 1
    assert opts[0]["canonical_name"] == "mining-productivity-3"
    assert opts[0]["technology"] == "mining-productivity-4"
