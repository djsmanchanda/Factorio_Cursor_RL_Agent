# Path: tests/test_run_loop_bounds.py
# Purpose: Prove the run loop bounds a livelock and that a promoted line is sited beside the input it consumes fastest.

from __future__ import annotations

from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder
from orchestrator.autonomous_builder import (
    _MAX_UNCHANGED_PASSES,
    _PENDING_FOUNDATION_POLL_SECONDS,
    _controller_ground_progressed,
    _heaviest_source,
    _livelock_step,
    _outstanding_work_signature,
    _pass_signature,
    _prepare_core_mall_prerequisite,
    _refuse_to_spin,
    ProductionPrerequisiteDeferred,
)
from orchestrator.stage_services import StuckError



class _Task:
    def __init__(self, item: str, progress_percent: int) -> None:
        self.item, self.progress_percent = item, progress_percent


def test_repeating_the_same_task_at_the_same_completion_aborts() -> None:
    """Every observed livelock re-selected one task and never moved its
    completion -- fast-transport-belt at 8%, inserter at 45%, for hours."""
    signature = _pass_signature(_Task("inserter", 45), {"inserter": 20}, set())

    with pytest.raises(StuckError, match="No progress in"):
        _refuse_to_spin(_MAX_UNCHANGED_PASSES, signature, "inserter")


def test_one_pass_short_of_the_bound_keeps_going() -> None:
    signature = _pass_signature(_Task("inserter", 45), {"inserter": 20}, set())

    assert _refuse_to_spin(_MAX_UNCHANGED_PASSES - 1, signature, "inserter") is None
    assert 0 < _MAX_UNCHANGED_PASSES <= 50


def test_the_abort_names_what_was_stuck_and_at_what_completion() -> None:
    signature = _pass_signature(_Task("inserter", 45), {}, set())

    with pytest.raises(StuckError) as raised:
        _refuse_to_spin(_MAX_UNCHANGED_PASSES, signature, "goal")

    assert "inserter" in str(raised.value)
    assert "45%" in str(raised.value)
    assert raised.value.code == "no_progress"
    assert raised.value.classification == "bug"
    assert raised.value.details["progress_percent"] == 45


def test_the_abort_records_unbacked_draws_in_details() -> None:
    """Cycle 6 died on steel-plate while the message named electronic-circuit:
    the blocker record must carry the unbacked set structurally so the next
    identical verdict discriminates a true unbacked draw from a ladder cycle."""
    signature = _pass_signature(_Task("steel-plate", 0), {"steel-plate": 6}, set())
    autonomous_builder.UNBACKED_DRAWS.update({"electronic-circuit"})
    try:
        with pytest.raises(StuckError) as raised:
            _refuse_to_spin(_MAX_UNCHANGED_PASSES, signature, "automation-science-pack")
    finally:
        autonomous_builder.UNBACKED_DRAWS.clear()

    assert raised.value.details["selected_task"] == "steel-plate"
    assert raised.value.details["unbacked_draws"] == ["electronic-circuit"]


def test_the_abort_records_the_deferred_reason_in_details() -> None:
    """Cycle 10 died on fast-transport-belt behind a capability gate while cycle 9
    died on splitter behind a supply stall: the blocker record must carry the
    deferred reason structurally so the next identical verdict discriminates a
    gate wait from a starved prerequisite."""
    signature = _pass_signature(
        _Task("fast-transport-belt", 0), {"fast-transport-belt": 3}, set())

    with pytest.raises(StuckError) as raised:
        _refuse_to_spin(
            _MAX_UNCHANGED_PASSES, signature, "automation-science-pack",
            deferred_reason="its recipe consumes transport-belt and only 0 remain",
        )

    assert raised.value.details["selected_task"] == "fast-transport-belt"
    assert raised.value.details["deferred_reason"] == (
        "its recipe consumes transport-belt and only 0 remain"
    )


def test_the_abort_defaults_to_an_unknown_deferred_reason() -> None:
    """Older callers record an explicit unknown instead of omitting the field,
    so the blocker schema stays stable across runs."""
    signature = _pass_signature(_Task("inserter", 45), {"inserter": 20}, set())

    with pytest.raises(StuckError) as raised:
        _refuse_to_spin(_MAX_UNCHANGED_PASSES, signature, "inserter")

    assert raised.value.details["deferred_reason"] is None


def test_the_goal_item_is_named_when_no_task_was_selected() -> None:
    signature = _pass_signature(None, {}, set())

    with pytest.raises(StuckError, match="logistic-science-pack"):
        _refuse_to_spin(_MAX_UNCHANGED_PASSES, signature, "logistic-science-pack")


def test_the_stall_signature_covers_every_kind_of_outstanding_work() -> None:
    """max_iterations never bounded this because the mall and prep paths
    `continue` without advancing it. Progress is therefore measured by what the
    pass chose AND by what work is still outstanding -- each component alone has
    to be able to break the tie."""
    base = _pass_signature(_Task("inserter", 45), {"inserter": 20}, {"copper-cable"})

    assert base == _pass_signature(
        _Task("inserter", 45), {"inserter": 20}, {"copper-cable"})
    assert base != _pass_signature(
        _Task("transport-belt", 45), {"inserter": 20}, {"copper-cable"})
    assert base != _pass_signature(
        _Task("inserter", 46), {"inserter": 20}, {"copper-cable"})
    assert base != _pass_signature(
        _Task("inserter", 45), {"inserter": 20, "lab": 4}, {"copper-cable"})
    assert base != _pass_signature(
        _Task("inserter", 45), {"inserter": 20}, {"copper-cable", "pipe"})


def test_a_raised_target_alone_is_not_progress() -> None:
    """Only the SET of outstanding items counts, not the quantities. Raising a
    target while nothing gets built is exactly the spin this bound catches."""
    assert _pass_signature(_Task("i", 1), {"drill": 6}, set()) == _pass_signature(
        _Task("i", 1), {"drill": 14}, set(),
    )


def test_the_signature_does_not_depend_on_dict_or_set_ordering() -> None:
    """Two passes that differ only in iteration order are the same pass."""
    assert _pass_signature(_Task("i", 1), {"a": 1, "b": 2}, {"x", "y"}) == \
        _pass_signature(_Task("i", 1), {"b": 2, "a": 1}, {"y", "x"})


def test_alternating_tasks_do_not_hide_unchanged_outstanding_work() -> None:
    advanced = _pass_signature(
        _Task("advanced-circuit", 0),
        {"advanced-circuit": 1, "steel-plate": 5}, set(),
    )
    steel = _pass_signature(
        _Task("steel-plate", 0),
        {"advanced-circuit": 1, "steel-plate": 5}, set(),
    )

    assert advanced != steel
    assert _outstanding_work_signature(advanced) == _outstanding_work_signature(steel)


def test_a_line_sites_beside_its_single_input() -> None:
    assert _heaviest_source("copper-cable", {"copper-plate": (80.0, -19.0)}, 6) == (80.0, -19.0)


def test_a_line_sites_beside_its_heaviest_input_not_its_first() -> None:
    """electronic-circuit eats three cable per one plate; the belt that would
    cost most is the one worth not building."""
    chosen = _heaviest_source(
        "electronic-circuit",
        {"copper-cable": (5.0, 5.0), "iron-plate": (-34.0, -26.0)}, 6,
    )

    assert chosen == (5.0, 5.0)


def test_an_unknown_source_has_no_preferred_site() -> None:
    assert _heaviest_source("copper-cable", {}, 6) is None


def test_bots_building_resets_the_livelock_bound() -> None:
    """A falling ghost count is construction, not a spin: the research-queue
    run of 2026-08-21 died while copper was mid-construction."""
    assert _livelock_step(False, True, 11) == 0
    assert _livelock_step(True, True, 11) == 0


def test_a_repeated_signature_with_no_ground_progress_accumulates() -> None:
    assert _livelock_step(False, False, 3) == 4
    assert _livelock_step(True, False, 3) == 0


def test_a_closer_roboport_frontier_is_controller_progress() -> None:
    """A built hop must reset the guard when its replacement keeps ghosts flat."""
    progressed = _controller_ground_progressed(
        1, 1, False, False, 3, 4,
    )

    assert progressed
    assert _livelock_step(False, progressed, 11) == 0


def test_an_unchanged_coverage_revision_does_not_mask_a_livelock() -> None:
    assert not _controller_ground_progressed(
        1, 1, False, False, 4, 4,
    )


def test_deferred_control_telemetry_summarizes_origins_and_reports_stock_deltas(
    monkeypatch,
) -> None:
    """Deferred logs point to full evidence without repeating every bill and item."""
    task = SimpleNamespace(item="fast-transport-belt", target=9)
    priorities = SimpleNamespace(items={
        "fast-transport-belt": SimpleNamespace(
            status="deferred", reason="fast belts wait for electric furnaces",
            retry_tick=4_600,
        ),
    })
    project = SimpleNamespace(
        sequence=1, project_id="expand_stone-brick_system", state="reserved",
        required={"fast-transport-belt": 9, "transport-belt": 4},
    )
    completed = SimpleNamespace(
        sequence=2, project_id="old_fast_belt_request", state="completed",
        required={"fast-transport-belt": 2, "inserter": 4},
    )
    ledger = SimpleNamespace(
        projects={
            project.project_id: project,
            completed.project_id: completed,
        },
        revision=17,
    )
    monkeypatch.setattr(
        autonomous_builder, "_MATERIAL_RESERVATION_LEDGER",
        ledger,
    )
    stock = {
        "fast-transport-belt": 0,
        "transport-belt": 52,
        "chemical-science-pack": 0,
        "automation-science-pack": 190,
    }
    monkeypatch.setattr(
        autonomous_builder.live_base, "available_items",
        lambda *_args: dict(stock),
    )
    emitted: list[str] = []

    autonomous_builder._emit_deferred_control_telemetry(
        object(), "nauvis", "player", task, 1_000,
        {"fast-transport-belt": 9}, {}, priorities,
        "chemical-science-pack", ("automation-science-pack",), emitted.append,
    )
    stock["transport-belt"] = 60
    stock["automation-science-pack"] = 191
    autonomous_builder._emit_deferred_control_telemetry(
        object(), "nauvis", "player", task, 1_000,
        {"fast-transport-belt": 9}, {}, priorities,
        "chemical-science-pack", ("automation-science-pack",), emitted.append,
    )

    assert "repeat=1; retry=3600t/60s" in emitted[0]
    assert "origins=2[completed=1,reserved=1; active=expand_stone-brick_system:reservedx9; ledger=r17]" in emitted[0]
    assert "belt-fallback=fast=0, regular=52, decision=not-applied" in emitted[0]
    assert "stock=tracked=2,nonzero=1,task=0,goal=0" in emitted[0]
    assert "repeat=2" in emitted[1]
    assert "stock-delta=automation-science-pack=+1" in emitted[1]
    assert "transport-belt=+8" not in emitted[1]


def test_deferred_control_telemetry_limits_active_origin_examples(monkeypatch) -> None:
    task = SimpleNamespace(item="passive-provider-chest", target=4)
    priorities = SimpleNamespace(items={
        task.item: SimpleNamespace(
            status="deferred", reason="chemical ladder is establishing plastic-bar",
            retry_tick=4_600,
        ),
    })
    projects = {
        f"project-{index}": SimpleNamespace(
            sequence=index, project_id=f"project-{index}",
            state="constructing", required={task.item: 1, "inserter": 12},
        )
        for index in range(1, 8)
    }
    monkeypatch.setattr(
        autonomous_builder, "_MATERIAL_RESERVATION_LEDGER",
        SimpleNamespace(projects=projects, revision=23),
    )
    monkeypatch.setattr(
        autonomous_builder.live_base, "available_items", lambda *_args: {task.item: 1},
    )
    emitted: list[str] = []

    autonomous_builder._emit_deferred_control_telemetry(
        object(), "nauvis", "player", task, 1_000,
        {task.item: 4}, {}, priorities,
        "automation-science-pack", (), emitted.append,
    )

    assert "origins=7[constructing=7; active=" in emitted[0]
    assert "project-1:constructingx1" in emitted[0]
    assert "project-4:constructingx1,+3 more; ledger=r23]" in emitted[0]
    assert "bill=" not in emitted[0]
    assert "belt-fallback" not in emitted[0]


@pytest.mark.parametrize(("wait_ticks", "expected_seconds"), [
    (3507, 30.0),
    (291, 291 / 60),
    (0, 1.0),
])
def test_priority_wait_sleeps_to_due_tick_without_busy_polling(
    monkeypatch, wait_ticks: int, expected_seconds: float,
) -> None:
    slept = []
    priorities = type("Priorities", (), {
        "wait_ticks": lambda self, _targets, _tick: wait_ticks,
        "next": lambda self, _targets, _tick: None,
    })()
    monkeypatch.setattr(autonomous_builder.time, "sleep", slept.append)

    result = autonomous_builder._serve_ready_pass(
        object(), object(), "nauvis", "player", None, 0,
        {"splitter": 3}, {}, priorities, (0.0, 0.0),
        "automation-science-pack", lambda _message: None,
    )

    assert result is autonomous_builder._SHORTAGE
    assert slept == [expected_seconds]


def _core_mall_wait_case(monkeypatch, code: str):
    """Run one core-mall prerequisite pass whose ladder defers with `code`."""
    monkeypatch.setitem(autonomous_builder.LINE_RECIPES, "passive-provider-chest", {
        "ingredients": ["advanced-circuit"], "amounts": [1], "product_amount": 1,
    })
    monkeypatch.setattr(
        autonomous_builder, "_core_mall_prerequisites",
        lambda *_args: ("advanced-circuit",),
    )

    def _defer(*_args, **_kwargs):
        raise ProductionPrerequisiteDeferred(
            "construction coverage waits for bot-built roboport wave",
            code=code, state="constructing",
        )

    monkeypatch.setattr(autonomous_builder, "ensure_produced", _defer)
    slept: list[float] = []
    monkeypatch.setattr(autonomous_builder.time, "sleep", slept.append)
    emitted: list[str] = []

    result = _prepare_core_mall_prerequisite(
        object(), object(), "nauvis", "player", "passive-provider-chest",
        {}, (0.0, 0.0), emitted.append,
    )
    return result, slept, emitted


def test_core_mall_coverage_wait_paces_at_the_foundation_poll(monkeypatch) -> None:
    """Cycle 21 and the identical Sep-10 run died mid-wave: this wait spun
    ~1s passes while the coal coverage wave advanced 338->128 tiles, so the
    12-pass livelock bound fired ~12-30s into healthy wave-building instead
    of after its ~120s horizon. The plate-starter coverage wait already
    paces the identical wait code; the core-mall path must match it."""
    result, slept, emitted = _core_mall_wait_case(
        monkeypatch, "roboport_coverage_construction_wait")

    assert result is True
    assert slept == [_PENDING_FOUNDATION_POLL_SECONDS]
    assert any("CORE MALL WAIT" in line for line in emitted)


def test_core_mall_non_coverage_wait_does_not_sleep(monkeypatch) -> None:
    """Supply waits yield to ready tasks; only coverage owns a poll sleep."""
    result, slept, emitted = _core_mall_wait_case(
        monkeypatch, "production_prerequisite_deferred")

    assert result is False
    assert slept == []
    assert any("CORE MALL WAIT" in line for line in emitted)


# W27 sulfur_resume s204110, decision 344 (tick 1036118): the plastic pipeline's
# first uncovered tile, the built port it chains from, and the recorded hop.
_W27_SOURCE, _W27_TARGET, _W27_HOP = (-296.0, -67.0), (-242.5, -51.5), (-256.0, -55.0)


def _replay_w27_coverage_pass(monkeypatch, bridge_wait: dict) -> list[str]:
    from orchestrator import construction_coverage as coverage, live_base, research_operations

    submitted: list[str] = []

    def bridge_yield(client, bridge, surface, force, position, emit, **kwargs):
        submitted.append("power_bridge")
        raise StuckError(
            "acknowledged funded infrastructure is still pending; yielding to other work",
            code="infrastructure_construction_wait", classification="intended_difficulty",
            state="constructing",
            details={"owner": "power_bridge", "submitted_plan_sha256": "a" * 64, **bridge_wait},
        )

    monkeypatch.setattr(coverage, "_repair_existing_roboport_power", lambda *a, **k: ())
    monkeypatch.setattr(live_base, "nearest_roboport", lambda *a: _W27_SOURCE)
    monkeypatch.setattr(live_base, "roboport_ghost_positions", lambda *a: [])
    monkeypatch.setattr(live_base, "entity_status_name", lambda *a: "working")
    monkeypatch.setattr(research_operations, "owned_lab_reservation_tiles", lambda *a: set())
    monkeypatch.setattr(coverage, "clear_chain_positions", lambda c, s, n, t, ideals, **k: ideals)
    monkeypatch.setattr(coverage, "assert_affordable", lambda *a, **k: None)
    monkeypatch.setattr(coverage, "extend_power", bridge_yield)
    monkeypatch.setattr(
        coverage, "_submit",
        lambda client, bridge, surface, plan, name, emit, **k: submitted.append(
            (name, plan["phases"][0]["actions"][0]["position"], k.get("require_funded"))
        ),
    )
    bridge = SimpleNamespace(operation_invocations=SimpleNamespace(capturing_submissions=True))
    with pytest.raises(StuckError) as raised:
        coverage.extend_roboport_coverage(
            SimpleNamespace(command=None), bridge, "nauvis", "player", _W27_TARGET,
            lambda _message: None,
        )
    assert raised.value.code == "infrastructure_construction_wait"
    return submitted


@pytest.mark.live_regression
def test_w27_funded_bridge_wait_dispatches_its_roboport_hop_in_the_same_pass(monkeypatch) -> None:
    """The recorded hop paid its pole bridge, yielded, and needed a second pass for the port."""
    submitted = _replay_w27_coverage_pass(
        monkeypatch, {"background_construction": True, "consumer_position": list(_W27_HOP)},
    )

    assert submitted == [
        "power_bridge", ("roboport_bridge", {"x": _W27_HOP[0], "y": _W27_HOP[1]}, True),
    ]


@pytest.mark.parametrize("bridge_wait", [
    {"background_construction": True, "consumer_position": list(_W27_HOP),
     "remaining_bridge_bill": {"medium-electric-pole": 4}},
    {"background_construction": True},
    {"consumer_position": list(_W27_HOP)},
    {"background_construction": True, "consumer_position": list(_W27_HOP),
     "submitted_plan_sha256": None},
], ids=["funded_prefix", "resumed_wait", "construction_window", "unacknowledged"])
def test_partial_or_unattributed_bridge_wait_keeps_the_port_behind_power(
    monkeypatch, bridge_wait,
) -> None:
    assert _replay_w27_coverage_pass(monkeypatch, bridge_wait) == ["power_bridge"]
