# Path: tests/test_laya_observation_readback.py | Purpose: Replay missing readbacks at the Laya startup and saved-world observation boundaries.

import json
import re
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, live_base, operation_facts
from orchestrator.game_bridge import GameBridge
from training import laya_saved_world
from training.laya_saved_world import SavedWorldAdapter

pytestmark = pytest.mark.training


def _minimal_facts(tick):
    return {
        "version": "saved-world-v1", "observation_scope": "deterministic_operations",
        "tick": tick, "surface": "nauvis", "force": "player", "mods": {"base": "2.1.25"},
        "networks": {}, "ports": [], "poles": [], "machines": [],
        "player_stock": {}, "production": {}, "consumption": {},
        "researched": {}, "pending_ghosts": 0,
    }


@pytest.mark.parametrize(("retry_reply", "started"), [
    ("1 1 25.5:4.5 1|1|0|chemical-plant:1|1.25", True),
    ("0 0  0|0|0||0", False),
    ("", None),
])
def test_startup_plastic_line_retries_empty_reply_with_fresh_capability_evidence(
    retry_reply, started, monkeypatch, caplog,
):
    sent, facts = [], []
    replies = iter(["", retry_reply + (
        '|@{"tick":123,"surface":"nauvis","surface_index":1,"force":"player","force_index":1}'
        if retry_reply else ""
    )])

    def command(text):
        sent.append(text)
        return next(replies)

    monkeypatch.setitem(ab.LINE_RECIPES, "plastic-bar", {"machine": "chemical-plant"})
    client = SimpleNamespace(command=command)
    with operation_facts.capture(facts.append):
        if started is None:
            with pytest.raises(live_base.TelemetryError, match="empty reply.*plastic-bar"):
                ab._production_started(client, "nauvis", "player", "plastic-bar")
        else:
            assert ab._production_started(client, "nauvis", "player", "plastic-bar") is started

    assert len(sent) == 2 and sent[0] == sent[1]
    assert "Empty reply in line survey for 'plastic-bar' on nauvis/player" in caplog.text
    assert facts[0]["kind"] == "line_query_error"
    assert facts[0]["raw_reply"] == ""
    if started is None:
        assert [fact["kind"] for fact in facts] == ["line_query_error", "line_query_error"]
    else:
        retained = facts[-1]["query_evidence"]
        assert retained["query_id"] == facts[1]["query_id"]
        assert retained["correlation"]["tick"] == 123


@pytest.fixture
def observation_adapter(tmp_path):
    adapter = object.__new__(SavedWorldAdapter)
    adapter.lua_source = "return {tick=game.tick}"
    adapter.bridge = object.__new__(GameBridge)
    adapter.bridge.script_output = tmp_path
    adapter.bridge._poll_interval = .01
    (tmp_path / "laya_saved_world").mkdir()
    return adapter


@pytest.mark.parametrize("partial", [False, True])
def test_observation_waits_for_exact_report_after_token(observation_adapter, monkeypatch, partial):
    paths = []
    directory = observation_adapter.bridge.script_output / "laya_saved_world"
    unrelated = directory / "different-request.json"
    unrelated.write_text(json.dumps({"ok": True, "value": _minimal_facts(477000)}))
    load_json = laya_saved_world.load_json

    def command(text):
        path = directory.parent / re.search(r'helpers\.write_file\("([^"]+)"', text)[1]
        paths.append(path)
        if partial:
            path.write_text("{")
        return "saved-world-report"

    def load_with_delayed_write(path):
        try:
            return load_json(path)
        except (FileNotFoundError, json.JSONDecodeError):
            path.write_text(json.dumps({"ok": True, "value": _minimal_facts(478839)}))
            raise

    observation_adapter.bridge.command = command
    monkeypatch.setattr(laya_saved_world, "load_json", load_with_delayed_write)

    assert observation_adapter.query_operations() == _minimal_facts(478839)
    assert len(paths) == 1 and not paths[0].exists()
    assert unrelated.exists()


@pytest.mark.parametrize(("first_reply", "report_attempt"), [
    ("saved-world-report", 2),
    ("", 1),
    ("", 2),
    ("saved-world-report", None),
])
def test_observation_uses_fresh_report_or_raises_typed_error(observation_adapter, first_reply, report_attempt, caplog):
    paths = []
    directory = observation_adapter.bridge.script_output

    def command(text):
        assert text.startswith("/sc ")
        path = directory / re.search(r'helpers\.write_file\("([^"]+)"', text)[1]
        paths.append(path)
        if len(paths) == report_attempt:
            path.write_text(json.dumps({"ok": True, "value": _minimal_facts(478839)}))
        return first_reply if len(paths) == 1 else "saved-world-report"

    observation_adapter.bridge.command = command
    if report_attempt is None:
        with pytest.raises(live_base.TelemetryError, match="saved-world-report.*missing") as error:
            observation_adapter.query_operations()
        assert paths[-1].name in str(error.value)
        assert len(paths) == 2
    else:
        assert observation_adapter.query_operations() == _minimal_facts(478839)
        assert len(set(paths)) == report_attempt
    assert not any(path.exists() for path in paths)
    if not first_reply and report_attempt == 1:
        assert "Using the same-request report" in caplog.text
