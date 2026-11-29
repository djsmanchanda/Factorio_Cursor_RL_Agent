# Path: tests/test_w2_runner_speed_and_prereqs.py
# Purpose: Protect Wave 2 runner speed controls, batched RCON/schema caching, after->facts reuse, and prereq retirement.

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import operation_session
from orchestrator.mall_bootstrap import MallBootstrapLoan, MallBootstrapStep
from orchestrator.oil_transaction import OilTransactionStore
from orchestrator.operation_invocations import Invocations
from orchestrator.operation_session import (
    DeterministicSession,
    _load_oil_transaction_cached,
    load_cached_schema_validator,
)
from orchestrator.session_config import OperationSessionConfig, use_session_config
from training.laya_guided_policy import GuidedPolicy
from training.laya_ops_runner import build_arg_parser, compile_options, named_prerequisites, run


def test_fast_execution_and_game_speed_wire_from_cli_and_runner_into_builder(tmp_path: Path, monkeypatch) -> None:
    args = build_arg_parser().parse_args(["--root", str(tmp_path), "--fast-execution", "--game-speed", "32"])
    assert args.fast_execution is True
    assert args.game_speed == 32.0

    default_args = build_arg_parser().parse_args(["--root", str(tmp_path)])
    assert default_args.fast_execution is False
    assert default_args.game_speed == 1.0

    sleeps: list[float] = []
    clock = [0.0]

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        clock[0] += seconds

    monkeypatch.setattr(ab, "time", SimpleNamespace(monotonic=lambda: clock[0], sleep=fake_sleep))
    monkeypatch.setattr(ab.live_base, "logistic_network_ids", lambda *_a: {(0.5, 0.5): None})
    monkeypatch.setattr(ab.live_base, "ghost_blockages", lambda *_a: [{"reason": "out_of_construction_range"}])

    with use_session_config(OperationSessionConfig(fast_execution=True, game_speed=32.0)):
        assert ab._bootstrap_loan_poll_seconds() == 0.0
        assert ab._wait_for_logistic_service(object(), "nauvis", "player", [(0.5, 0.5)], lambda _m: None) is False
        assert ab._wait_for_construction_network(object(), "nauvis", "player", ((0.0, 0.0), (5.0, 5.0)), lambda _m: None) is False
        ab._sleep_wait(10.0)
    assert sleeps == []

    # Under fast_execution=False, game_speed=32 scales waits proportionally without skipping polling.
    with use_session_config(OperationSessionConfig(fast_execution=False, game_speed=32.0)):
        assert ab._bootstrap_loan_poll_seconds() == pytest.approx(5.0 / 32.0)
        ab._sleep_wait(8.0)
    assert sleeps == [pytest.approx(0.25)]

    # End-to-end propagation through run(..., fast_execution=True, game_speed=24.0) into session.config.
    seen_configs: list[OperationSessionConfig] = []

    class ProbeWorld:
        root = tmp_path
        speed = 1.0

        def __init__(self) -> None:
            self.tick = 100
            self.bridge = object()

        def query(self) -> dict:
            return {"tick": self.tick, "production": {}, "consumption": {}, "machines": [],
                    "networks": {}, "ports": [], "resources": [], "recipes": {}}

        def advance(self, ticks: int) -> None:
            self.tick += ticks

        def go_live(self) -> None:
            pass

    session = DeterministicSession.__new__(DeterministicSession)
    (tmp_path / "inv").mkdir()
    session.invocations = Invocations(tmp_path / "inv", "speed-wire")
    session.client = object()
    session.reference_point = (0.0, 0.0)
    session.bridge = SimpleNamespace(build_layout=lambda *_a, **_k: None)
    session.emit = lambda _m: None
    session._maintain_mall = lambda: None

    def probe_op(**_kw):
        from orchestrator.session_config import active_session_config
        seen_configs.append(active_session_config())
        return (1.0, 1.0)

    session._operations = lambda: {"reserve_steel_seed": probe_op}

    class PickFencePolicy(GuidedPolicy):
        def choose(self, state, menu):
            opt = next(o for o in menu["options"] if o["family"] == "reserve_steel_seed")
            return {**opt, "probability": 1.0, "rules": [], "distribution": []}

    world = ProbeWorld()
    run(world, PickFencePolicy(1), journal=tmp_path / "j.jsonl", decisions=1, measure_ticks=600,
        seed=1, run_id="speed-wire", session=session, fast_execution=True, game_speed=24.0)
    assert world.speed == 24.0
    assert seen_configs and seen_configs[0].fast_execution is True
    assert seen_configs[0].game_speed == 24.0


def test_submit_bootstrap_loan_fast_execution_yields_without_sleep_or_false_clock_regression(monkeypatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(ab, "time", SimpleNamespace(monotonic=lambda: 0.0, sleep=sleeps.append))
    monkeypatch.setattr(ab, "_loan_gate_retry_store", lambda *_a: None)
    monkeypatch.setattr(ab, "_bootstrap_loan_stock", lambda *_a: ({}, {}))
    monkeypatch.setattr(ab, "_bootstrap_loan_products_finished", lambda *_a: 3)
    loan = MallBootstrapLoan(
        original_recipe="inserter", target_item="pipe", target_count=10, spare_target_count=10,
        side="left", requester_position=(10.5, 10.5), current_recipe="pipe",
        step_recipe="pipe", step_target_count=10, step_baseline_finished=0,
        step_required_crafts=5, step_minimum_crafts=5,
    )
    monkeypatch.setattr(ab, "_bootstrap_loan_step_decision",
                        lambda *_a, **_k: (loan, False, False, 10, MallBootstrapStep("pipe", 10, 5)))
    monkeypatch.setattr(ab, "_deliver_cell_ingredients", lambda *_a, **_k: None)
    monkeypatch.setattr(ab.live_base, "game_tick", lambda *_a: 500)

    emitted: list[str] = []
    with use_session_config(OperationSessionConfig(fast_execution=True, game_speed=32.0)):
        message = ab._submit_bootstrap_loan(
            object(), object(), "nauvis", "player", loan, emitted.append,
        )
    assert sleeps == []
    assert "is producing temporary pipe" in message
    assert not any("OBSERVATION WAIT" in line for line in emitted)


def test_session_submit_stock_gate_prefers_inline_and_falls_back(tmp_path: Path, monkeypatch) -> None:
    session = DeterministicSession.__new__(DeterministicSession)
    session.invocations = Invocations(tmp_path, "inline-gate")
    calls: list[str] = []
    monkeypatch.setattr(operation_session, "validate_build_plan", lambda _plan: None)
    session.bridge = SimpleNamespace(
        build_layout_inline=lambda _auth, _plan: calls.append("inline") or {"ok": True},
        build_layout=lambda _auth, _plan: calls.append("disk") or {"ok": True},
    )
    plan = {"surface": "nauvis", "force": "player", "phases": [{
        "name": "p",
        "actions": [{"action_type": "configure_entity", "entity": "assembling-machine-1",
                     "position": {"x": 0.5, "y": 0.5}, "recipe": "inserter"}],
    }]}
    assert session._submit_stock_gate(plan, "mall_stock_gate_inserter") == {"ok": True}
    assert calls == ["inline"]

    # Mock bridge without build_layout_inline falls back cleanly to build_layout.
    calls.clear()
    session.bridge = SimpleNamespace(
        build_layout=lambda _auth, _plan: calls.append("disk") or {"ok": True},
    )
    assert session._submit_stock_gate(plan, "mall_stock_gate_inserter") == {"ok": True}
    assert calls == ["disk"]


def test_batched_live_bundle_and_schema_cache_serve_all_queries_and_fallback(tmp_path: Path, monkeypatch) -> None:
    # 1) Schema validator cache hits by (path, mtime_ns) and invalidates when mtime changes.
    schema_path = tmp_path / "test.schema.json"
    schema_path.write_text('{"type":"object","required":["a"]}', encoding="utf-8")
    read_count = 0
    orig_read_text = Path.read_text

    def counting_read_text(self: Path, *args, **kwargs) -> str:
        nonlocal read_count
        if self.resolve() == schema_path.resolve():
            read_count += 1
        return orig_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", counting_read_text)
    first = load_cached_schema_validator(schema_path)
    second = load_cached_schema_validator(schema_path)
    assert first is second and read_count == 1

    st = schema_path.stat()
    os.utime(schema_path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    third = load_cached_schema_validator(schema_path)
    assert third is not first and read_count == 2

    # 2) Oil transaction cache hits without re-validating schema on unchanged mtime.
    script_output = tmp_path / "script-output"
    script_output.mkdir()
    store = OilTransactionStore(script_output, "ep-bundle", "nauvis", "player")
    sample_plan = {"surface": "nauvis", "force": "player", "phases": [{
        "name": "p", "actions": [{"action_type": "place_ghost", "entity": "pipe", "position": {"x": 1.5, "y": 2.5}}],
    }]}
    intent = {
        "target_output": "plastic-bar",
        "plans": [sample_plan] * 5,
        "links": [],
        "packets": [["opening_oil", sample_plan]],
        "coal": [10.0, 20.0],
        "coal_belt_type": "transport-belt",
        "coal_actions": [],
    }
    store.save(intent, complete=False)
    tx1 = _load_oil_transaction_cached(store)
    tx2 = _load_oil_transaction_cached(store)
    assert tx1 == tx2 and tx1 is not tx2

    # 3) Batched RCON /sc query serves economics + post_decision_bundle in 1 RCON call each.
    rcon_commands: list[str] = []
    bundle_response = {
        "tick": 1234,
        "built_network": 17,
        "transferable": {"pipe": 4},
        "available": {"pipe": 4},
        "ghosts": [],
        "mall_gates": [],
        "loans": [{
            "raw": "mall-bootstrap:v4:inserter:pipe:10:10:left:pipe:10:2:5:0:-|10.5|10.5|assembling-machine-1,pipe,11|-|active|12",
            "ls": "working", "lp": 4000.0, "rs": "missing", "rp": None, "x": 10.5, "y": 10.5,
        }],
        "oil_states": ["pending"],
    }

    class SingleBundleClient:
        def command(self, text: str) -> str:
            rcon_commands.append(text)
            return json.dumps(bundle_response)

    session = DeterministicSession.__new__(DeterministicSession)
    session.script_output = script_output
    session.episode_id = "ep-bundle"
    session.invocations = Invocations(tmp_path / "inv2", "ep-bundle")
    session.reference_point = (0.0, 0.0)
    session.client = SingleBundleClient()
    session.bridge = SimpleNamespace(script_output=script_output, episode_id="ep-bundle")
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", None)
    monkeypatch.setattr(ab, "observe_mall_slot_budget",
                        lambda *_a, **_k: ab.MallSlotBudget(independent=True, unlimited=True, cap=None))
    monkeypatch.setattr(ab, "mall_demand_slot_count", lambda *_a, **_k: 2)
    monkeypatch.setattr(operation_session.mall_control, "observe_cells", lambda *_a, **_k: [])
    monkeypatch.setattr("orchestrator.configuration_preconditions.supports_configuration_preconditions", lambda *_a: True)

    post = session.post_decision_bundle(bounded=True)
    assert len(rcon_commands) == 1
    assert post["built_network"] == 17
    assert post["material_transactions"]["opening_oil"]["packets_pending"] == []
    assert post["material_transactions"]["opening_oil"]["pending"] == {"pipe": 1}
    assert post["active_batch_crafts"] == {("inserter", "pipe", "pipe", 7.5, 10.5, 2, 5): 2}
    assert post["economics"]["slots"]["occupied"] == 2
    assert len(post["economics"]["loans"]) == 1
    assert post["economics"]["loans"][0]["step_completed_crafts"] == 2

    # 4) Unrecognized / mock RCON response falls back gracefully to individual helpers.
    session.client = SimpleNamespace(command=lambda _t: "")
    monkeypatch.setattr(session, "material_transactions", lambda: {"fallback": True})
    monkeypatch.setattr(session, "active_batch_crafts", lambda **_k: {("a",): 9})
    monkeypatch.setattr(session, "built_network", lambda: 42)
    fallback = session.post_decision_bundle()
    assert fallback == {
        "material_transactions": {"fallback": True},
        "active_batch_crafts": {("a",): 9},
        "built_network": 42,
        "economics": None,
    }


def test_starship_204107_producing_retires_named_prerequisite_without_hiding_unmet_builds() -> None:
    handoff = {
        "ok": False, "operation": "produce", "params": {"item": "requester-chest"},
        "code": "chemical_capability_handoff", "details": {"rung": "advanced-circuit"},
    }
    slot = {"ok": True, "operation": "mall_slot", "params": {"item": "iron-gear-wheel"}}
    producing = {
        "ok": True, "operation": "produce",
        "params": {"item": "advanced-circuit", "stock_target": 1, "finite": False},
        "code": "producing",
    }
    board = {"needs": [{"item": "iron-plate", "condition": "satisfied", "goal_required_per_s": 0.5}]}

    # Before op.produce.advanced-circuit succeeds with code="producing", it is offered.
    assert "advanced-circuit" in named_prerequisites([slot, handoff])
    before_ids = {o["option_id"] for o in compile_options(board, [slot, handoff])["options"]}
    assert "op.produce.advanced-circuit" in before_ids

    # Once op.produce.advanced-circuit returns code="producing", the prerequisite retires so
    # it cannot spin in a 533x producing no-op loop.
    after_results = [slot, handoff, producing]
    assert "advanced-circuit" not in named_prerequisites(after_results)
    after_ids = {o["option_id"] for o in compile_options(board, after_results)["options"]}
    assert "op.produce.advanced-circuit" not in after_ids

    # Genuine unmet prerequisite outcomes (prerequisite_advanced / material_shortage) stay active.
    still_building = {"ok": False, "operation": "produce", "params": {"item": "advanced-circuit"},
                      "code": "prerequisite_advanced"}
    assert "advanced-circuit" in named_prerequisites([slot, handoff, still_building])

    # A fresh handoff emitted AFTER an earlier producing receipt re-opens the prerequisite.
    reopened = [slot, producing, handoff]
    assert "advanced-circuit" in named_prerequisites(reopened)


def test_ops_runner_reuses_after_facts_and_requeries_on_new_extra_recipes(tmp_path: Path) -> None:
    class CountingWorld:
        root = None

        def __init__(self) -> None:
            self.tick = 1000
            self.extra_recipes: tuple[str, ...] = ()
            self.observe_ingredient_shortages = False
            self.queries = 0

        def query_operations(self) -> dict:
            self.queries += 1
            return {
                "tick": self.tick, "production": {}, "consumption": {}, "machines": [],
                "networks": {}, "ports": [], "recipes": {},
                "queried_extra": list(self.extra_recipes),
            }

        def advance(self, ticks: int) -> None:
            self.tick += ticks

    class CountingSession:
        def __init__(self) -> None:
            self.runs = 0
            self.econ_calls = 0
            self.bundle_calls = 0

        def economics(self) -> dict:
            self.econ_calls += 1
            return {"version": 1, "projects": None, "loans": None, "slots": None}

        def post_decision_bundle(self, *, bounded: bool = False) -> dict:
            self.bundle_calls += 1
            return {
                "material_transactions": {},
                "active_batch_crafts": {},
                "built_network": None,
                "economics": {"version": 1, "projects": None, "loans": None, "slots": None},
            }

        def run(self, operation: str, **params) -> dict:
            self.runs += 1
            if self.runs == 1:
                return {"ok": False, "operation": operation, "params": params,
                        "code": "chemical_capability_handoff", "details": {"rung": "new-rung-item"}}
            return {"ok": True, "operation": operation, "params": params, "code": "done"}

        def close(self) -> None:
            pass

    world = CountingWorld()
    session = CountingSession()
    summary = run(world, GuidedPolicy(2), journal=tmp_path / "j.jsonl", decisions=4,
                  measure_ticks=600, seed=2, run_id="reuse", session=session)
    assert summary["decisions"] == 4
    # Decision 0: 2 queries (start + after).
    # Decision 1: new extra_recipe "new-rung-item" forces re-query (start + after = 2).
    # Decision 2 & 3: no new extra_recipes -> reuses after (1 query each = 2). Total = 6 (vs 8 without reuse).
    assert world.queries == 6
    assert session.econ_calls == 1  # economics reused from post_decision_bundle after decision 0
    assert session.bundle_calls == 4
