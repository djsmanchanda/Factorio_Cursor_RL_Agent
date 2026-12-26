# Path: tests/test_rcon_inline_bridge.py
# Purpose: Verify GameBridge inline RCON JSON transport, fallbacks, and mod inline emitters.

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from orchestrator.game_bridge import (
    LAYOUT_REPORT_SUBDIR,
    BridgeError,
    GameBridge,
    InlineProtocolUnsupported,
    load_json,
)
from orchestrator.operation_invocations import Invocations
from orchestrator.session_config import OperationSessionConfig, use_session_config
from tools.runtime_namespace import LAYA_RUNTIME, resolve as resolve_runtime

ROOT = Path(__file__).resolve().parents[1]
MOD_DIR = ROOT / "factorio_mod"
LUA = shutil.which("lua") or shutil.which("lua5.4") or shutil.which("lua5.1")


def _stub_bridge(runtime: str = "deterministic", script_output: Path | None = None) -> GameBridge:
    bridge = GameBridge.__new__(GameBridge)
    bridge._namespace = resolve_runtime(runtime)
    bridge._inline_supported = None
    bridge._research_bundle_supported = None
    bridge._poll_interval = 0.01
    bridge._retain_reports = 200
    if script_output is not None:
        bridge.script_output = script_output
    return bridge


def test_load_json_accepts_dict_and_path(tmp_path: Path) -> None:
    payload = {"ok": True, "tick": 12}
    assert load_json(payload) is payload
    assert GameBridge.load_json(payload) is payload

    path = tmp_path / "report.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert load_json(path) == payload
    assert GameBridge.load_json(path) == payload


@pytest.mark.parametrize("speed", [4, 6, 8])
def test_report_poll_backoff_scales_without_shortening_wall_timeout(tmp_path, monkeypatch, speed):
    from orchestrator import game_bridge

    sleeps = []
    monkeypatch.setattr(game_bridge.time, "monotonic", lambda: sum(sleeps))
    monkeypatch.setattr(game_bridge.time, "sleep", sleeps.append)
    bridge = _stub_bridge(script_output=tmp_path)
    bridge._poll_interval = 0.5
    with use_session_config(OperationSessionConfig(game_speed=speed)):
        with pytest.raises(BridgeError, match="Timed out"):
            bridge._wait_for_new_file(Path("reports"), {}, 1.0)
    assert max(sleeps) == 0.5 / speed
    assert sum(sleeps) == 1.0


def test_run_inline_parses_prefixed_json_even_with_error_or_blocked_fields() -> None:
    bridge = _stub_bridge()
    bridge.command = lambda _cmd: '__RCON_JSON__:{"ok":true,"error":null,"blocked":false}\n'  # type: ignore[method-assign]

    parsed = bridge._run_inline('/build_layout_plan {"inline":true}')

    assert parsed == {"ok": True, "error": None, "blocked": False}


def test_run_inline_rejects_unprefixed_and_invalid_responses() -> None:
    bridge = _stub_bridge()
    bridge.command = lambda _cmd: ""  # type: ignore[method-assign]
    with pytest.raises(InlineProtocolUnsupported):
        bridge._run_inline("/build_layout_plan {}")

    bridge.command = lambda _cmd: "Unknown command \"research_bundle\""  # type: ignore[method-assign]
    with pytest.raises(InlineProtocolUnsupported):
        bridge._run_inline("/research_bundle {}")

    bridge.command = lambda _cmd: "BuildPlan error: bad payload"  # type: ignore[method-assign]
    with pytest.raises(BridgeError, match="BuildPlan error"):
        bridge._run_inline("/build_layout_plan {}")

    bridge.command = lambda _cmd: "__RCON_JSON__:{not json"  # type: ignore[method-assign]
    with pytest.raises(BridgeError, match="invalid inline JSON"):
        bridge._run_inline("/research_bundle {}")


def test_research_bundle_inline_returns_exact_sections_and_falls_back_cleanly() -> None:
    bridge = _stub_bridge(LAYA_RUNTIME)
    sent: list[str] = []
    bundle_payload = {
        "ok": True,
        "tick": 100,
        "research": {"ok": True, "tick": 100},
        "science": {"ok": True, "tick": 100},
        "options": {"ok": True, "tick": 100, "options": []},
        "capacity": {"tick": 100, "force": "player", "canonical": "automation"},
    }

    def fake_command(cmd: str) -> str:
        sent.append(cmd)
        return "__RCON_JSON__:" + json.dumps(bundle_payload)

    bridge.command = fake_command  # type: ignore[method-assign]
    result = bridge.research_bundle_inline("nauvis", "player", "automation")

    assert result == {
        "research": bundle_payload["research"],
        "science": bundle_payload["science"],
        "options": bundle_payload["options"],
        "capacity": bundle_payload["capacity"],
    }
    assert sent[0].startswith("/laya_research_bundle ")
    assert json.loads(sent[0].split(" ", 1)[1])["inline"] is True

    # Old/archived mod without research_bundle -> returns None and caches unsupported.
    old_bridge = _stub_bridge()
    calls: list[str] = []
    old_bridge.command = lambda cmd: (calls.append(cmd) or 'Unknown command "research_bundle"')  # type: ignore[method-assign]
    assert old_bridge.research_bundle_inline("nauvis", "player", "automation") is None
    assert old_bridge.research_bundle_inline("nauvis", "player", "automation") is None
    assert len(calls) == 1


def test_research_bundle_inline_raises_on_mod_error_and_validates_inputs() -> None:
    bridge = _stub_bridge()
    bridge.command = lambda _cmd: '__RCON_JSON__:{"ok":false,"error":"Unknown surface: bad"}'  # type: ignore[method-assign]
    with pytest.raises(BridgeError, match="Unknown surface: bad"):
        bridge.research_bundle_inline("bad", "player", "automation")

    with pytest.raises(ValueError):
        bridge.research_bundle_inline("", "player", "automation")
    with pytest.raises(ValueError):
        bridge.research_bundle_inline("nauvis", "", "automation")
    with pytest.raises(ValueError):
        bridge.research_bundle_inline("nauvis", "player", "")
    with pytest.raises(ValueError):
        bridge.research_bundle_inline("nauvis", "player", "automation", timeout=0)


def test_build_layout_inline_uses_inline_and_falls_back_to_run_and_collect(tmp_path: Path) -> None:
    bridge = _stub_bridge(script_output=tmp_path)
    inline_report = {"ok": True, "tick": 55, "failed_placements": 0, "recipe_failures": 0}
    bridge.command = lambda _cmd: "__RCON_JSON__:" + json.dumps(inline_report)  # type: ignore[method-assign]
    bridge._run_and_collect = lambda *_a, **_kw: pytest.fail("unexpected disk fallback")  # type: ignore[method-assign]

    res = bridge.build_layout_inline({"approved_actions": ["project_more_ghosts"]}, {"phases": []})
    assert res == inline_report
    assert bridge._inline_supported is True

    # Unsupported mod executes /build_layout_plan only ONCE on first fallback, collects the
    # pre-snapshot disk report without re-sending, and skips inline on subsequent calls.
    fallback_bridge = _stub_bridge(script_output=tmp_path)
    layout_dir = tmp_path / LAYOUT_REPORT_SUBDIR
    layout_dir.mkdir(parents=True)
    commands_sent: list[str] = []

    def fake_cmd(cmd: str) -> str:
        commands_sent.append(cmd)
        idx = len(commands_sent)
        (layout_dir / f"layout_{idx}.json").write_text(
            json.dumps({**inline_report, "tick": 100 + idx}), encoding="utf-8",
        )
        return ""

    fallback_bridge.command = fake_cmd  # type: ignore[method-assign]

    plan = {"surface": "nauvis", "force": "player", "phases": [{"name": "stock_gate", "actions": [
        {"action_type": "configure_entity", "entity": "assembling-machine-1",
         "position": {"x": 10.5, "y": 10.5},
         "logistic_condition": {"signal": "inserter", "comparator": "<", "constant": 44}},
    ]}]}
    journal = Invocations(tmp_path, "test-episode")
    record = journal.begin("raise_stock_gate", {})
    with journal.capture_submissions(record, fallback_bridge):
        r1 = fallback_bridge.build_layout_inline({"a": 1}, plan, timeout=15.0)
        r2 = fallback_bridge.build_layout_inline({"a": 1}, plan, timeout=15.0)
    assert isinstance(r1, Path) and r1.name == "layout_1.json"
    assert isinstance(r2, Path) and r2.name == "layout_2.json"
    assert fallback_bridge._inline_supported is False
    assert len(commands_sent) == 2
    assert json.loads(commands_sent[0].split(" ", 1)[1]).get("inline") is True
    assert "inline" not in json.loads(commands_sent[1].split(" ", 1)[1])
    reopened = Invocations(tmp_path, "test-episode")
    reopened.require_clear()
    assert [entry["report"]["tick"] for entry in reopened.returned_plans()] == [101, 102]


def test_research_bundle_inline_sets_inline_supported_and_allows_fallback(tmp_path: Path) -> None:
    bridge = _stub_bridge(script_output=tmp_path)
    bundle_payload = {
        "ok": True,
        "tick": 100,
        "research": {"ok": True, "tick": 100},
        "science": {"ok": True, "tick": 100},
        "options": {"ok": True, "tick": 100, "options": []},
        "capacity": {"tick": 100, "force": "player", "canonical": "automation"},
    }
    bridge.command = lambda _cmd: "__RCON_JSON__:" + json.dumps(bundle_payload)  # type: ignore[method-assign]
    assert bridge.research_bundle_inline("nauvis", "player", "automation") is not None
    assert bridge._inline_supported is True

    # If a specific command unexpectedly omits inline JSON, it still collects once without re-sending.
    layout_dir = tmp_path / LAYOUT_REPORT_SUBDIR
    layout_dir.mkdir(parents=True)
    sent: list[str] = []

    def layout_cmd(cmd: str) -> str:
        sent.append(cmd)
        (layout_dir / "layout_single.json").write_text('{"ok":true,"tick":200}', encoding="utf-8")
        return ""

    bridge.command = layout_cmd  # type: ignore[method-assign]
    collected = bridge.build_layout_inline({"a": 1}, {"phases": []}, timeout=5.0)
    assert isinstance(collected, Path) and collected.name == "layout_single.json"
    assert len(sent) == 1
    assert bridge._inline_supported is False


@pytest.mark.skipif(LUA is None, reason="Lua interpreter unavailable")
def test_lua_command_modules_emit_inline_json_without_disk_writes() -> None:
    script = f'''
package.path = "{MOD_DIR.as_posix()}/?.lua;" .. package.path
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
local writes = {{}}
local rcon_lines = {{}}
rcon = {{ print = function(s) rcon_lines[#rcon_lines + 1] = s end }}
local decoded = nil
helpers = {{
  json_to_table = function(text)
    if text:sub(1, 1) == "{{" then return decoded end
    return decoded
  end,
  table_to_json = to_json,
  write_file = function(path, _, _) writes[#writes + 1] = path end,
}}
defines = {{
  entity_status = {{ working = 1 }},
  inventory = {{ lab_input = 1, crafter_modules = 1 }},
  direction = {{ north = 0 }},
}}
local force = {{
  name = "player",
  recipes = {{}},
  technologies = {{}},
  research_queue = {{}},
  current_research = nil,
  research_progress = 0,
  laboratory_speed_modifier = 0,
}}
local surface = {{
  name = "nauvis",
  find_entities_filtered = function() return {{}} end,
}}
prototypes = {{ entity = {{}}, asteroid_chunk = {{}}, item = {{}} }}
game = {{
  tick = 321,
  surfaces = {{ nauvis = surface }},
  forces = {{ player = force }},
  print = function() end,
}}
storage = {{}}

dofile("{MOD_DIR.as_posix()}/science_telemetry.lua")
dofile("{MOD_DIR.as_posix()}/logistic_inventory.lua")
dofile("{MOD_DIR.as_posix()}/recipe_catalog.lua")
dofile("{MOD_DIR.as_posix()}/upgrades.lua")
dofile("{MOD_DIR.as_posix()}/deconstruction.lua")

decoded = {{ surface = "nauvis", force = "player", inline = true }}
commands.registered.science_status({{ parameter = "{{}}" }})
commands.registered.logistic_inventory({{ parameter = "{{}}" }})

decoded = {{ force = "player", inline = true }}
commands.registered.export_recipe_catalog({{ parameter = '{{"force":"player","inline":true}}' }})

decoded = {{
  surface = "nauvis", force = "player", inline = true,
  authorization = {{ approved_actions = {{ "apply_upgrades", "apply_deconstruction" }} }},
  upgrade_plan = {{ actions = {{}} }},
  deconstruction_plan = {{ actions = {{}} }},
}}
commands.registered.execute_upgrade_plan({{ parameter = "{{}}" }})
commands.registered.execute_deconstruction_plan({{ parameter = "{{}}" }})

assert(#writes == 0, "expected 0 disk writes for inline=true, got " .. tostring(#writes))
assert(#rcon_lines == 5, "expected 5 inline rcon lines, got " .. tostring(#rcon_lines))
for i = 1, 5 do
  assert(rcon_lines[i]:sub(1, 14) == "__RCON_JSON__:", "missing prefix at " .. i)
  print(rcon_lines[i]:sub(15))
end
'''
    proc = subprocess.run([LUA, "-"], input=script, text=True, capture_output=True)
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.strip().splitlines()
    assert len(lines) == 5
    parsed = [json.loads(line) for line in lines]
    assert parsed[0]["ok"] is True and parsed[0]["surface"] == "nauvis"
    assert parsed[1]["ok"] is True and parsed[1]["networks"] == []
    assert parsed[2]["force"] == "player" and parsed[2]["version"] == "1.2.0"
    assert parsed[3]["actions"] == [] and parsed[3]["force"] == "player"
    assert parsed[4]["actions"] == [] and parsed[4]["surface"] == "nauvis"
