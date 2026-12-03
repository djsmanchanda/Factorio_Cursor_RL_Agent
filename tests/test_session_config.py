# Path: tests/test_session_config.py | Purpose: Operation-session levers are one frozen, context-scoped config; sessions never write builder globals.
import dataclasses
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator.operation_invocations import Invocations
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig, active_session_config, use_session_config
from training.laya_clean_runner import Settings

# Every lever wired from Settings.ops_<name> into the session, all default-off.
HEAD_LEVERS = (
    "ac_loan_unlocks_slots", "oil_kit_caps", "kit_loan_promotion", "ac_consumer_batch", "engine_batch",
    "ladder_placed_rungs", "ac_kit_promotion", "fast_loan_poll", "post_ac_finite_batch", "quad_mall_packing",
    "loan_input_recovery", "no_hidden_extend_substitution", "expose_chemical_ladder_rungs",
    "power_shortfall_unlocks_power_district", "steel_demand_unlocks_promotion", "expandable_mall_grid",
    "release_placed_mall_bill", "dependency_depth_reservations", "per_packet_oil_precheck",
    "scale_oil", "unbounded_post_plastic_extraction", "measured_belt_furnace_gates",
    "hard_filter_terminal_extension_block", "reconcile_superseded_pipe_claim",
    "district_clearance", "conversion_input_resume", "stage_delivery_yield",
    "pole_preserving_iron_growth",
)
# Wave 2C merged-main selection (session_semantics): by default every behaviour follows integrate.
MAIN_SEMANTICS_DEFAULTS = {"main_geometry_safety": False, "main_full_semantics": False, "main_behavior_overrides": ()}


def _builder_globals() -> dict:
    return {attribute: getattr(ab, attribute) for attribute in ab._SESSION_LEVER_GLOBALS.values()}


def _session(tmp_path, name: str, operation=None, **enabled) -> DeterministicSession:
    """A world-free session whose ``run`` dispatches one probe operation."""
    session = DeterministicSession.__new__(DeterministicSession)
    for lever, value in enabled.items():
        setattr(session, f"{lever}_enabled", value)
    (tmp_path / name).mkdir()
    session.invocations = Invocations(tmp_path / name, name)
    session.client = object()
    session.reference_point = (0.0, 0.0)
    session.bridge = SimpleNamespace(build_layout=lambda *_a, **_k: None)
    session._operations = lambda: {"probe": operation}
    session._maintain_mall = lambda: None
    return session


def test_defaults_match_head_and_every_builder_lever_has_a_module_fallback():
    config = OperationSessionConfig()
    assert dataclasses.asdict(config) == {
        **dict.fromkeys(HEAD_LEVERS, False), **MAIN_SEMANTICS_DEFAULTS,
        "fast_execution": False, "game_speed": 1.0,
    }
    assert config.main_behaviors() == frozenset()
    assert DeterministicSession.__new__(DeterministicSession).config == config
    assert all(getattr(Settings(), f"ops_{lever}") is False for lever in HEAD_LEVERS)
    assert set(ab._SESSION_LEVER_GLOBALS) == set(HEAD_LEVERS) - {
        "district_clearance", "scale_oil", "hard_filter_terminal_extension_block", "conversion_input_resume",
        "stage_delivery_yield",
    }
    assert set(_builder_globals().values()) == {False}
    assert (ab._BOOTSTRAP_LOAN_POLL_SECONDS, ab._FAST_BOOTSTRAP_LOAN_POLL_SECONDS) == (5.0, 0.75)
    assert ab._bootstrap_loan_poll_seconds() == 5.0
    with use_session_config(config):
        assert ab._bootstrap_loan_poll_seconds() == 5.0
    with use_session_config(OperationSessionConfig(fast_loan_poll=True)):
        assert ab._bootstrap_loan_poll_seconds() == 0.75
    with pytest.raises(dataclasses.FrozenInstanceError):
        config.fast_loan_poll = True  # type: ignore[misc]
    with pytest.raises(TypeError):
        with use_session_config({"fast_loan_poll": True}):  # type: ignore[arg-type]
            pass


def test_two_sessions_read_only_their_own_levers_even_when_an_operation_raises(tmp_path):
    seen: list[tuple[bool, bool]] = []

    def probe():
        seen.append((ab._session_lever("engine_batch"), ab._rationed_batch_item("engine-unit")))

    def failing():
        probe()
        raise RuntimeError("operation failed")

    plain = _session(tmp_path, "plain", probe)
    failing_plain = _session(tmp_path, "failing", failing)

    def nested():
        probe()
        plain.run("probe")
        probe()  # the outer session's levers return after the inner one finishes
        with pytest.raises(RuntimeError):
            failing_plain.run("probe")
        probe()  # ... and after the inner one raises

    engine = _session(tmp_path, "engine", nested, engine_batch=True)
    assert engine.run("probe")["ok"] is True
    assert seen == [(True, True), (False, False), (True, True), (False, False), (True, True)]
    assert active_session_config() is None

    seen.clear()
    with pytest.raises(RuntimeError):
        _session(tmp_path, "top", failing, engine_batch=True).run("probe")
    assert seen == [(True, True)]
    assert active_session_config() is None


def test_session_calls_never_write_builder_lever_globals(tmp_path, monkeypatch):
    before = _builder_globals()
    armed = dict.fromkeys(HEAD_LEVERS, True)
    seen = {}
    session = _session(tmp_path, "armed", lambda: seen.update(
        {lever: ab._session_lever(lever) for lever in ab._SESSION_LEVER_GLOBALS}), **armed)
    assert session.config == OperationSessionConfig(**armed)

    session.run("probe")
    assert seen == dict.fromkeys(ab._SESSION_LEVER_GLOBALS, True)
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", None)
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a: False)
    monkeypatch.setattr(ab, "_production_started", lambda *_a: False)
    monkeypatch.setattr(ab, "_AC_BOOTSTRAP_SEED_DELIVERED", True)
    monkeypatch.setattr(ab, "mall_slot_count", lambda *_a: 8)
    assert session.economics()["slots"]["unlimited"] is True  # lever A armed in scope
    assert session.active_batch_crafts() == {}
    assert _builder_globals() == before
    assert ab._session_lever("ac_loan_unlocks_slots") is False


def test_constructing_a_session_keeps_out_of_session_fallbacks_and_only_the_opener_disarms(tmp_path, monkeypatch):
    from orchestrator import material_reservations
    from orchestrator import operation_session

    root = tmp_path / "world"
    (root / "server" / "script-output").mkdir(parents=True)
    (root / "server" / "rcon-password").write_text("test-only")
    (root / "manifest.json").write_text('{"rcon_port": 1}')
    catalog = tmp_path / "catalog.json"
    catalog.write_text('{"recipes": [], "machines": [], "stack_sizes": {}}')
    exports = []
    bridge = SimpleNamespace(export_recipe_catalog=lambda *, force: exports.append(force) or catalog,
                             build_layout=lambda *_a, **_k: None)
    monkeypatch.setattr(operation_session, "GameBridge", lambda **_k: bridge)
    monkeypatch.setattr(operation_session, "RconClient", lambda *_a: object())
    for name in ("_BOOTSTRAP_DISTRICT_LEDGER", "_MATERIAL_RESERVATION_LEDGER", "_BOOTSTRAP_WORK_LEDGER"):
        monkeypatch.setattr(ab, name, None)
    monkeypatch.setattr(material_reservations, "_ACTIVE_LEDGER", None)
    for name in ("_restore_bootstrap_reservations", "_reconcile_bootstrap_work", "_reserve_plastic_output_chest"):
        monkeypatch.setattr(ab, name, lambda *_a, **_k: None)
    monkeypatch.setattr(ab, "_ENGINE_BATCH_ENABLED", True)  # an out-of-session override

    session = DeterministicSession(root, emit=lambda _line: None)
    assert exports == ["player"]  # the real initialize_operation_runtime ran
    assert ab._ENGINE_BATCH_ENABLED is True
    seen = []
    session._operations = lambda: {"probe": lambda: seen.append(ab._rationed_batch_item("engine-unit"))}
    session._maintain_mall = lambda: None
    session.run("probe")
    assert seen == [False]  # the session's own default-off config applies in scope
    assert ab._ENGINE_BATCH_ENABLED is True and ab._rationed_batch_item("engine-unit")

    class Opened(Exception):
        pass

    def opened(*_a):
        raise Opened

    monkeypatch.setattr(ab, "initialize_operation_runtime", opened)
    with pytest.raises(Opened):
        ab._open_the_run(object(), bridge, "nauvis", "player", "automation-science-pack", (), root, print,
                         bootstrap_profile_name="reduced-v1", reference_point=(0.0, 0.0))
    assert set(_builder_globals().values()) == {False}  # the deterministic run still opens default-off


def test_direct_module_monkeypatches_still_drive_the_builder_outside_a_session(monkeypatch):
    monkeypatch.setattr(ab, "_production_started", lambda *_a: False)
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a: False)
    monkeypatch.setattr(ab, "_dense_bootstrap_mall_enabled", lambda *_a: False)
    monkeypatch.setattr(ab, "_AC_BOOTSTRAP_SEED_DELIVERED", True)
    monkeypatch.setattr(ab, "_AC_LOAN_UNLOCKS_MALL_SLOTS", True)
    monkeypatch.setattr(ab, "_ENGINE_BATCH_ENABLED", True)
    assert ab._bootstrap_mall_slot_limit(object(), "nauvis", "player") is None
    assert ab._rationed_batch_item("engine-unit")
    # Inside a session only its config counts: a stray module write cannot arm a lever.
    with use_session_config(OperationSessionConfig()):
        assert ab._bootstrap_mall_slot_limit(object(), "nauvis", "player") == 8
        assert not ab._rationed_batch_item("engine-unit")
