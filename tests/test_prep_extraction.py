# Path: tests/test_prep_extraction.py
# Purpose: Prove prep grows plate extraction to the draw it declares, before intermediates, and treats a blocked corridor as a deferral rather than a dead run.

from __future__ import annotations

from types import SimpleNamespace

import pytest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
from orchestrator import autonomous_builder  # noqa: E402
from orchestrator.baseline_production import (  # noqa: E402
    BASELINE_PLATES, BOOTSTRAP_FURNACE_CAPS,
    baseline_drill_phase,
    baseline_smelter_count,
    smelter_count_for_draw,
)
from orchestrator.parts_mall import MaterialShortage  # noqa: E402
from tests.support.run_loop import run_passes  # noqa: E402


def _plate_line_short_of(monkeypatch, plate: str, draw: float, have: int) -> list[str]:
    """Stub the survey so `plate` declares `draw` against `have` furnaces;
    return the plates build_mining_stage is asked to grow."""
    line = SimpleNamespace(machine_count=have, machine_positions=())
    monkeypatch.setattr(autonomous_builder.live_base, "available_items", lambda *_a: {})
    monkeypatch.setattr(autonomous_builder.live_base, "find_line", lambda *_a: line)
    monkeypatch.setattr(
        autonomous_builder, "demand_adjusted_plate_draw", lambda *_a: {plate: draw},
    )
    # A working electric-furnace producer lifts the bootstrap furnace cap.
    monkeypatch.setattr(
        autonomous_builder, "_electric_furnace_producer_started", lambda *_a: True,
    )
    monkeypatch.setattr(autonomous_builder, "_bootstrap_state", lambda *_a: None)
    builds: list[str] = []
    monkeypatch.setattr(
        autonomous_builder, "build_mining_stage",
        lambda *args, **_kwargs: builds.append(args[4]),
    )
    return builds


def test_metal_foundations_precede_the_belt_cell(monkeypatch) -> None:
    unready = run_passes(
        monkeypatch, _direct_plate_foundation_ready=False, _prep_plate_foundation=True,
    )
    assert "_prep_plate_foundation" in unready.steps(1)
    assert "_prep_the_belt_cell" not in unready.steps(1)

    ready = run_passes(monkeypatch).steps(1)
    assert "_prep_plate_foundation" not in ready
    assert ready.index("_prep_the_belt_cell") < ready.index("_prep_plate_extraction")


def test_plate_starter_retries_a_pending_roboport_coverage_wave(monkeypatch) -> None:
    """A ghost-only coverage hop is ordinary construction, not a starter failure."""
    monkeypatch.setattr(
        autonomous_builder.live_base, "direct_plate_starter", lambda *_args: None,
    )
    monkeypatch.setattr(autonomous_builder, "_bootstrap_state", lambda *_args: None)
    monkeypatch.setattr(
        autonomous_builder, "_direct_plate_foundation_ready", lambda *_args: False,
    )
    monkeypatch.setattr(
        autonomous_builder, "_bootstrap_direct_plate_line",
        lambda *_args: (_ for _ in ()).throw(
            autonomous_builder.ProductionPrerequisiteDeferred(
                "logistic coverage waits for bot-built roboport wave (28.0, -35.0)",
                code="roboport_coverage_construction_wait", state="constructing",
            ),
        ),
    )
    waits: list[float] = []
    monkeypatch.setattr(autonomous_builder.time, "sleep", waits.append)
    messages: list[str] = []

    assert autonomous_builder._prep_plate_foundation(
        object(), object(), "nauvis", "player", set(), {}, {}, (0.0, 0.0),
        messages.append, {}, {},
    )
    assert waits == [autonomous_builder._PENDING_FOUNDATION_POLL_SECONDS]
    assert any("PLATE STARTER COVERAGE WAIT" in message for message in messages)


@pytest.mark.parametrize("existing_machines", [0, 1])
def test_blocked_intermediate_hands_the_pass_to_the_mall(
    monkeypatch, existing_machines: int,
) -> None:
    """An intermediate shortage cannot stage a coherent mine/refinery plan."""
    line = SimpleNamespace(machine_count=existing_machines) if existing_machines else None
    monkeypatch.setattr(
        autonomous_builder, "baseline_build_order", lambda: ["electronic-circuit"],
    )
    monkeypatch.setattr(autonomous_builder.live_base, "find_line", lambda *_a: line)

    def short_of_cable(*_args, **_kwargs):
        raise MaterialShortage("electronic-circuit", {"copper-cable": 6}, {})

    monkeypatch.setattr(autonomous_builder, "ensure_produced", short_of_cable)
    prepped: set[str] = set()
    mall_targets: dict[str, int] = {}
    messages: list[str] = []

    spent = autonomous_builder._prep_intermediate(
        object(), object(), "nauvis", "player", prepped, mall_targets,
        (0.0, 0.0), messages.append,
    )

    assert spent is False
    assert prepped == set()
    assert mall_targets == {"copper-cable": 6}
    assert any("PREP BLOCKED" in message for message in messages)


def test_intermediate_prep_uses_only_inputs_already_producing(monkeypatch) -> None:
    producing_iron = type("Line", (), {
        "machine_count": 6, "working_count": 1, "produced_count": 3,
    })()
    calls = []

    def find_line(_client, _surface, _force, recipe, _machine):
        return producing_iron if recipe == "iron-plate" else None

    monkeypatch.setattr(autonomous_builder.live_base, "find_line", find_line)
    monkeypatch.setattr(
        autonomous_builder, "ensure_produced",
        lambda *_args, **_kwargs: calls.append(_args[4]),
    )

    assert autonomous_builder._prep_intermediate(
        object(), object(), "nauvis", "player", set(), {},
        (0.0, 0.0), lambda _message: None,
    )
    assert calls == ["iron-gear-wheel"]


def test_existing_intermediate_reobserves_a_new_rotating_loan(monkeypatch) -> None:
    """A live AM1 cell may be borrowed to seed its next ingredient. Starting
    that loan spends the pass; its supply-wait signal must not end the run."""
    line = type("Line", (), {
        "machine_count": 1, "working_count": 0, "produced_count": 0,
    })()
    messages: list[str] = []

    monkeypatch.setattr(
        autonomous_builder, "baseline_build_order",
        lambda: ["electronic-circuit"],
    )
    monkeypatch.setattr(
        autonomous_builder, "_baseline_recipe_ready", lambda *_args: True,
    )
    monkeypatch.setattr(
        autonomous_builder.live_base, "find_line", lambda *_args: line,
    )
    monkeypatch.setattr(
        autonomous_builder, "ensure_produced",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            autonomous_builder.ProductionPrerequisiteDeferred(
                "borrowed copper-cable cell is producing temporary "
                "electronic-circuit",
            ),
        ),
    )

    prepped: set[str] = set()
    spent = autonomous_builder._prep_intermediate(
        object(), object(), "nauvis", "player", prepped, {},
        (0.0, 0.0), messages.append,
    )

    assert spent is True
    assert prepped == set()
    assert messages == [
        "  PREP WAIT: electronic-circuit -- borrowed copper-cable cell is "
        "producing temporary electronic-circuit",
    ]


@pytest.mark.parametrize("shortfall", [1, 0])
def test_extraction_is_grown_to_the_declared_furnace_count(
    monkeypatch, shortfall: int,
) -> None:
    draw = 7.5
    wanted = smelter_count_for_draw("copper-plate", draw)
    builds = _plate_line_short_of(monkeypatch, "copper-plate", draw, wanted - shortfall)
    prepped: set[str] = set()
    messages: list[str] = []

    spent = autonomous_builder._prep_plate_extraction(
        object(), object(), "nauvis", "player", "copper-plate", prepped, {},
        {}, (0.0, 0.0), messages.append,
    )

    assert spent is True
    if shortfall:
        assert builds == ["copper-plate"]
        assert any(f"to {wanted} furnace(s)" in message for message in messages)
        assert "copper-plate" not in prepped
    else:
        assert builds == []
        assert "copper-plate" in prepped


def test_requester_bootstrap_never_counts_as_the_first_direct_refinery(
    monkeypatch,
) -> None:
    calls = []
    line = type("Line", (), {
        "machine_count": 2,
        "machine_positions": ((145.5, -77.5), (145.5, -71.5)),
    })()
    monkeypatch.setattr(
        autonomous_builder.live_base, "available_items", lambda *_args: {},
    )
    monkeypatch.setattr(
        autonomous_builder.live_base, "find_line", lambda *_args: line,
    )
    monkeypatch.setattr(
        autonomous_builder, "smelter_count_for_draw", lambda *_args: 6,
    )
    monkeypatch.setattr(
        autonomous_builder, "_electric_furnace_producer_started",
        lambda *_args: False,
    )
    monkeypatch.setattr(
        autonomous_builder, "build_mining_stage",
        lambda *_args, **kwargs: calls.append(kwargs["expand"]) or (10.5, 10.5),
    )

    autonomous_builder._prep_plate_extraction(
        object(), object(), "nauvis", "player", "copper-plate", set(), {},
        {}, (0.0, 0.0), lambda _message: None,
    )

    assert calls == [False]


def test_later_pipe_demand_reopens_completed_iron_prep(monkeypatch) -> None:
    """A chemical build can need more iron than the opening mall baseline."""
    calls: list[tuple[str, bool]] = []
    line = type(
        "Line", (),
        {"machine_count": 6, "working_count": 0, "produced_count": 0},
    )()
    autonomous_builder.MANAGED_INTERMEDIATE_SOURCES.clear()
    monkeypatch.setattr(
        autonomous_builder.live_base, "available_items", lambda *_args: {"pipe": 77},
    )
    monkeypatch.setattr(autonomous_builder.live_base, "find_line", lambda *_args: line)
    monkeypatch.setattr(
        autonomous_builder, "build_mining_stage",
        lambda *_args, **kwargs: calls.append((_args[4], kwargs["expand"]))
        or (13.5, 43.5),
    )

    spent = autonomous_builder._prep_plate_extraction(
        object(), object(), "nauvis", "player", "iron-plate", {"iron-plate"}, {},
        {"pipe": 685}, (0.0, 0.0), lambda _message: None,
    )

    assert spent is True
    assert calls == [("iron-plate", True)]
    assert autonomous_builder.MANAGED_INTERMEDIATE_SOURCES["iron-plate"] == (13.5, 43.5)
    autonomous_builder.MANAGED_INTERMEDIATE_SOURCES.clear()


def test_drill_count_alone_does_not_force_an_iron_expansion(monkeypatch) -> None:
    calls: list[bool] = []
    line = type(
        "Line", (), {
            "machine_count": 6,
            "working_count": 6,
            "produced_count": 1,
            "machine_positions": (),
        },
    )()
    monkeypatch.setattr(
        autonomous_builder.live_base, "available_items", lambda *_args: {},
    )
    monkeypatch.setattr(autonomous_builder.live_base, "find_line", lambda *_args: line)
    monkeypatch.setattr(
        autonomous_builder, "smelter_count_for_draw", lambda *_args: 6,
    )
    monkeypatch.setattr(
        autonomous_builder, "_electric_furnace_producer_started",
        lambda *_args: False,
    )
    monkeypatch.setattr(
        autonomous_builder, "build_mining_stage",
        lambda *_args, **kwargs: calls.append(kwargs["expand"]) or (10.5, 10.5),
    )

    autonomous_builder._prep_plate_extraction(
        object(), object(), "nauvis", "player", "iron-plate", set(), {},
        {}, (0.0, 0.0), lambda _message: None,
    )

    assert calls == []


def test_plate_foundation_uses_copper_before_permitting_iron_growth(monkeypatch) -> None:
    calls: list[tuple[str, int, tuple[tuple[float, float], ...]]] = []
    ready = {"iron-plate"}
    copper_starter = autonomous_builder.live_base.DirectPlateStarter(
        (57.5, 26.5), "north", 1,
    )
    stone_starter = autonomous_builder.live_base.DirectPlateStarter(
        (54.5, -64.5), "north", 1, ((57.5, -67.5),),
    )
    monkeypatch.setattr(
        autonomous_builder, "_direct_plate_foundation_ready",
        lambda *_args: _args[3] in ready,
    )
    monkeypatch.setattr(
        autonomous_builder.live_base, "direct_plate_starter",
        lambda *_args: {
            "copper-plate": copper_starter,
            "stone-brick": stone_starter,
        }.get(_args[3]),
    )
    monkeypatch.setattr(
        autonomous_builder, "_prep_plate_extraction",
        lambda *_args, **kwargs: calls.append((
            _args[4], kwargs["furnace_target"],
            kwargs["excluded_drill_positions"],
        )) or True,
    )

    assert autonomous_builder._prep_plate_foundation(
        object(), object(), "nauvis", "player", set(), {}, {}, (0.0, 0.0),
        lambda _message: None, {}, {},
    )
    assert calls == [("copper-plate", 6, ((57.5, 26.5),))]


def test_plate_starters_precede_both_full_foundations(monkeypatch) -> None:
    starters: list[str] = []
    standing: set[str] = set()
    monkeypatch.setattr(
        autonomous_builder, "_direct_plate_foundation_ready",
        lambda *_args: False,
    )
    monkeypatch.setattr(
        autonomous_builder.live_base, "direct_plate_starter",
        lambda *_args: object() if _args[3] in standing else None,
    )

    def build_starter(*args):
        plate = args[4]
        starters.append(plate)
        standing.add(plate)
        return (0.0, 0.0)

    monkeypatch.setattr(
        autonomous_builder, "_bootstrap_direct_plate_line", build_starter,
    )
    monkeypatch.setattr(
        autonomous_builder, "_prep_plate_extraction",
        lambda *_args, **_kwargs: pytest.fail(
            "full foundation must wait until both direct starters exist"
        ),
    )

    for _ in range(3):
        assert autonomous_builder._prep_plate_foundation(
            object(), object(), "nauvis", "player", set(), {}, {}, (0.0, 0.0),
            lambda _message: None, {}, {},
        )

    assert starters == ["iron-plate", "copper-plate", "stone-brick"]


def test_stone_foundation_excludes_both_temporary_starter_drills(
    monkeypatch,
) -> None:
    stone = autonomous_builder.live_base.DirectPlateStarter(
        (54.5, -64.5), "north", 1, ((57.5, -67.5),),
    )
    captured = {}
    monkeypatch.setattr(
        autonomous_builder, "_direct_plate_foundation_ready",
        lambda *_args: _args[3] in {"iron-plate", "copper-plate"},
    )
    monkeypatch.setattr(
        autonomous_builder.live_base, "direct_plate_starter",
        lambda *_args: stone if _args[3] == "stone-brick" else None,
    )
    monkeypatch.setattr(
        autonomous_builder, "_prep_plate_extraction",
        lambda *_args, **kwargs: captured.update(kwargs) or True,
    )

    assert autonomous_builder._prep_plate_foundation(
        object(), object(), "nauvis", "player", set(), {}, {}, (0.0, 0.0),
        lambda _message: None, {}, {},
    )
    assert captured["excluded_drill_positions"] == (
        (54.5, -64.5), (57.5, -67.5),
    )


def test_foundation_resurvey_survives_a_just_retired_starter(monkeypatch) -> None:
    """A transient second survey may lose readiness after the starter is gone."""
    copper_checks = iter((True, False))

    def ready(*args):
        plate = args[3]
        return next(copper_checks) if plate == "copper-plate" else True

    captured: dict[str, object] = {}
    monkeypatch.setattr(autonomous_builder, "_direct_plate_foundation_ready", ready)
    monkeypatch.setattr(
        autonomous_builder.live_base, "direct_plate_starter", lambda *_args: None,
    )
    monkeypatch.setattr(
        autonomous_builder, "_prep_plate_extraction",
        lambda *_args, **kwargs: captured.update(kwargs) or True,
    )

    assert autonomous_builder._prep_plate_foundation(
        object(), object(), "nauvis", "player", set(), {}, {}, (0.0, 0.0),
        lambda _message: None, {}, {},
    )
    assert captured["excluded_drill_positions"] == ()


def test_fixed_foundation_target_suppresses_iron_proactive_growth(monkeypatch) -> None:
    line = type("Line", (), {
        "machine_count": 6,
        "machine_positions": (),
    })()
    calls = []
    monkeypatch.setattr(autonomous_builder.live_base, "available_items", lambda *_args: {})
    monkeypatch.setattr(autonomous_builder.live_base, "find_line", lambda *_args: line)
    monkeypatch.setattr(
        autonomous_builder, "_electric_furnace_producer_started", lambda *_args: False,
    )
    monkeypatch.setattr(
        autonomous_builder.extraction_state, "resource_drill_count", lambda *_args: 12,
    )
    monkeypatch.setattr(
        autonomous_builder, "build_mining_stage", lambda *_args, **_kwargs: calls.append(True),
    )

    assert autonomous_builder._prep_plate_extraction(
        object(), object(), "nauvis", "player", "iron-plate", set(), {}, {},
        (0.0, 0.0), lambda _message: None, furnace_target=6,
    )
    assert calls == []


def test_post_plastic_iron_demand_bypasses_the_bootstrap_furnace_cap(
    monkeypatch,
) -> None:
    line = type("Line", (), {
        "machine_count": 6,
        "machine_positions": (),
    })()
    calls: list[bool] = []
    monkeypatch.setattr(autonomous_builder.live_base, "available_items", lambda *_a: {})
    monkeypatch.setattr(autonomous_builder.live_base, "find_line", lambda *_a: line)
    monkeypatch.setattr(autonomous_builder, "smelter_count_for_draw", lambda *_a: 24)
    monkeypatch.setattr(
        autonomous_builder, "_electric_furnace_producer_started", lambda *_a: False,
    )
    monkeypatch.setattr(
        autonomous_builder, "_independent_mall_ready", lambda *_a: True,
    )
    monkeypatch.setattr(
        autonomous_builder, "build_mining_stage",
        lambda *_a, **kwargs: calls.append(kwargs["expand"]) or (10.5, 10.5),
    )

    assert autonomous_builder._prep_plate_extraction(
        object(), object(), "nauvis", "player", "iron-plate", set(), {}, {},
        (0.0, 0.0), lambda _message: None,
    )
    assert calls == [True]
    autonomous_builder.MANAGED_INTERMEDIATE_SOURCES.clear()


def test_foundation_ready_merges_fed_and_unset_furnaces(monkeypatch) -> None:
    """A furnace has no recipe until ore reaches it, so four fed plus two
    unset machines can still be the complete opening module."""
    visible = (
        (95.5, 16.5), (101.5, 16.5),
        (95.5, 19.5), (101.5, 19.5),
    )
    idle = ((95.5, 22.5), (101.5, 22.5))
    line = type("Line", (), {
        "machine_count": 4,
        "machine_positions": visible,
        "output_position": visible[-1],
    })()
    idle_row = type("Line", (), {"machine_positions": idle})()
    monkeypatch.setattr(
        autonomous_builder.live_base, "find_line", lambda *_args: line,
    )
    monkeypatch.setattr(
        autonomous_builder.live_base, "find_idle_machine_row",
        lambda *_args, **_kwargs: idle_row,
    )
    monkeypatch.setattr(
        autonomous_builder, "logistic_smelter_origin", lambda _positions: None,
    )

    assert autonomous_builder._direct_plate_foundation_ready(
        object(), "nauvis", "player", "iron-plate",
    )


def test_partial_foundation_never_requests_expansion(monkeypatch) -> None:
    line = type("Line", (), {
        "machine_count": 4,
        "machine_positions": ((95.5, 16.5),),
    })()
    calls: list[bool] = []
    monkeypatch.setattr(autonomous_builder.live_base, "available_items", lambda *_a: {})
    monkeypatch.setattr(autonomous_builder.live_base, "find_line", lambda *_a: line)
    monkeypatch.setattr(
        autonomous_builder, "_electric_furnace_producer_started", lambda *_a: False,
    )
    monkeypatch.setattr(
        autonomous_builder, "build_mining_stage",
        lambda *_a, **kwargs: calls.append(kwargs["expand"]) or (10.5, 10.5),
    )

    assert autonomous_builder._prep_plate_extraction(
        object(), object(), "nauvis", "player", "iron-plate", set(), {}, {},
        (0.0, 0.0), lambda _message: None, furnace_target=6,
    )
    assert calls == [False]
    autonomous_builder.MANAGED_INTERMEDIATE_SOURCES.clear()


def test_stone_foundation_has_a_declared_rate_without_plate_draw(monkeypatch) -> None:
    calls: list[bool] = []
    messages: list[str] = []
    monkeypatch.setattr(autonomous_builder.live_base, "available_items", lambda *_a: {})
    monkeypatch.setattr(autonomous_builder.live_base, "find_line", lambda *_a: None)
    monkeypatch.setattr(
        autonomous_builder, "demand_adjusted_plate_draw",
        lambda *_a: {"iron-plate": 1.0, "copper-plate": 1.0},
    )
    monkeypatch.setattr(
        autonomous_builder, "_electric_furnace_producer_started", lambda *_a: False,
    )
    monkeypatch.setattr(
        autonomous_builder, "build_mining_stage",
        lambda *_a, **kwargs: calls.append(kwargs["expand"]) or (10.5, 10.5),
    )

    assert autonomous_builder._prep_plate_extraction(
        object(), object(), "nauvis", "player", "stone-brick", set(), {}, {},
        (0.0, 0.0), messages.append, furnace_target=6,
    )
    assert calls == [False]
    assert any("stone-brick extraction" in message for message in messages)
    autonomous_builder.MANAGED_INTERMEDIATE_SOURCES.clear()


@pytest.mark.parametrize("blocked", [
    autonomous_builder.StuckError("reserved drill corridor is blocked"),
    ValueError("no legal drill site"),
])
def test_a_blocked_corridor_defers_instead_of_ending_the_run(
    monkeypatch, blocked: Exception,
) -> None:
    """Reserved drill sites have been blocked for days of runs; that should
    cost a pass, not the run -- the ladder still climbs on demand."""
    draw = 7.5
    wanted = smelter_count_for_draw("iron-plate", draw)
    _plate_line_short_of(monkeypatch, "iron-plate", draw, 1)

    def blocked_corridor(*_args, **_kwargs):
        raise blocked

    monkeypatch.setattr(autonomous_builder, "build_mining_stage", blocked_corridor)
    prepped: set[str] = set()
    deferred: dict[str, int] = {}
    messages: list[str] = []
    args = (
        object(), object(), "nauvis", "player", "iron-plate", prepped, deferred,
        {}, (0.0, 0.0), messages.append,
    )

    assert autonomous_builder._prep_plate_extraction(*args) is True
    assert deferred == {"iron-plate": wanted}
    assert "iron-plate" in prepped
    assert any("PREP DEFERRED" in message for message in messages)
    # The same demand does not retry the corridor every pass ...
    assert autonomous_builder._prep_plate_extraction(*args) is False
    # ... but rising demand reopens it.
    _plate_line_short_of(monkeypatch, "iron-plate", draw * 2, 1)
    monkeypatch.setattr(autonomous_builder, "build_mining_stage", blocked_corridor)
    assert autonomous_builder._prep_plate_extraction(*args) is True
    assert deferred["iron-plate"] > wanted


@pytest.mark.parametrize("queued", [False, True])
def test_pending_foundation_yields_to_queued_construction(monkeypatch, queued) -> None:
    waits: list[float] = []
    deferred: dict[str, int] = {}
    monkeypatch.setattr(autonomous_builder.live_base, "available_items", lambda *_a: {})
    monkeypatch.setattr(autonomous_builder.live_base, "find_line", lambda *_a: None)
    monkeypatch.setattr(autonomous_builder.time, "sleep", waits.append)
    monkeypatch.setattr(autonomous_builder, "consume_wait", lambda *_a: None)

    def pending(*_args, **_kwargs):
        cause = autonomous_builder.stage_extraction.PendingSystemDeferred(
            "pending off-ore smelter",
        )
        raise autonomous_builder.ProductionPrerequisiteDeferred(
            str(cause), code=cause.code, classification=cause.classification,
            state=cause.state,
        ) from cause

    monkeypatch.setattr(autonomous_builder, "build_mining_stage", pending)

    targets = {"electric-mining-drill": 6, "inserter": 12, "splitter": 2} if queued else {}
    pending_bill = {"iron-plate": dict(targets)}
    monkeypatch.setattr(
        autonomous_builder, "construction_supply_chain_is_scheduled", lambda *_a: False,
    )
    spent = autonomous_builder._prep_plate_extraction(
        object(), object(), "nauvis", "player", "iron-plate", set(),
        deferred, targets, (0.0, 0.0), lambda _message: None,
        pending_materials=pending_bill, furnace_target=6,
    )

    assert spent is (not queued)
    assert deferred == {}
    assert waits == ([] if queued else [autonomous_builder._PENDING_FOUNDATION_POLL_SECONDS])
    if queued:
        assert pending_bill == {"iron-plate": targets}


@pytest.mark.parametrize(
    "reason,state",
    [
        (
            "copper-plate mine power was repaired; waiting for ore delivery",
            "power_wait",
        ),
        ("copper-plate direct refinery has not produced yet", "producing"),
    ],
)
def test_foundation_recovery_holds_startup_instead_of_spinning_the_goal(
    monkeypatch, reason: str, state: str,
) -> None:
    waits: list[float] = []
    deferred: dict[str, int] = {}
    monkeypatch.setattr(autonomous_builder.live_base, "available_items", lambda *_a: {})
    monkeypatch.setattr(autonomous_builder.live_base, "find_line", lambda *_a: None)
    monkeypatch.setattr(autonomous_builder.time, "sleep", waits.append)
    monkeypatch.setattr(autonomous_builder, "consume_wait", lambda *_a: None)
    monkeypatch.setattr(
        autonomous_builder, "build_mining_stage",
        lambda *_a, **_k: (_ for _ in ()).throw(
            autonomous_builder.ProductionPrerequisiteDeferred(reason, state=state),
        ),
    )

    spent = autonomous_builder._prep_plate_extraction(
        object(), object(), "nauvis", "player", "copper-plate", set(),
        deferred, {}, (0.0, 0.0), lambda _message: None, furnace_target=6,
    )

    assert spent is True
    assert deferred == {}
    assert waits == [autonomous_builder._PENDING_FOUNDATION_POLL_SECONDS]


def test_earmarked_foundation_retires_starter_after_live_output(monkeypatch) -> None:
    starter = autonomous_builder.live_base.DirectPlateStarter(
        (17.5, -2.5), "north", 1, ((17.5, 9.5),),
    )
    retired: list[str] = []
    monkeypatch.setattr(
        autonomous_builder, "_direct_plate_foundation_ready",
        lambda *_args: _args[-1] == "iron-plate",
    )
    monkeypatch.setattr(
        autonomous_builder.live_base, "direct_plate_starter",
        lambda *_args: starter if _args[3] == "iron-plate" else None,
    )
    line = type("Line", (), {"working_count": 1, "produced_count": 1})()
    monkeypatch.setattr(autonomous_builder.live_base, "find_line", lambda *_a: line)
    monkeypatch.setattr(
        autonomous_builder, "_retire_standing_bootstrap_cells",
        lambda *_args: retired.append(_args[4]),
    )

    spent = autonomous_builder._prep_plate_foundation(
        object(), object(), "nauvis", "player", set(), {}, {}, (0.0, 0.0),
        lambda _message: None, {}, {},
    )

    assert spent is True
    assert retired == ["iron-plate"]


def test_submitted_foundation_reconciles_before_structural_readiness(
    tmp_path, monkeypatch,
) -> None:
    ledger = autonomous_builder.BootstrapDistrictLedger(
        tmp_path, episode_id="episode-1", surface="nauvis", force="player",
        bootstrap_profile="reduced-v1",
    )
    action = {
        "action_type": "place_ghost", "entity": "electric-furnace",
        "position": {"x": 20.5, "y": 30.5},
    }
    ledger.record_pioneer("iron-plate", "iron-ore", [action])
    ledger.provision(
        "iron-plate",
        reservations={
            role: frozenset({(index, 0)})
            for index, role in enumerate(
                sorted(autonomous_builder.REQUIRED_RESERVATION_ROLES)
            )
        },
        replacement_origin=(20.0, 30.0),
        replacement_provider=(34.5, 42.5), replacement_furnaces=6,
        replacement_actions=[action], transport_source=(10.5, 10.5),
        transport_actions=[{
            "action_type": "place_ghost", "entity": "transport-belt",
            "position": {"x": 10.5, "y": 10.5},
        }],
    )
    ledger.mark_replacement_submitted("iron-plate")
    monkeypatch.setattr(
        autonomous_builder, "_BOOTSTRAP_DISTRICT_LEDGER", ledger,
    )
    starter = autonomous_builder.live_base.DirectPlateStarter(
        (17.5, -2.5), "north", 1,
    )
    monkeypatch.setattr(
        autonomous_builder.live_base, "direct_plate_starter",
        lambda *_args: starter if _args[3] == "iron-plate" else None,
    )
    monkeypatch.setattr(
        autonomous_builder, "_direct_plate_foundation_ready",
        lambda *_args: pytest.fail(
            "submitted construction must reconcile before furnace counting"
        ),
    )
    reconciled: list[str] = []
    monkeypatch.setattr(
        autonomous_builder, "_reconcile_submitted_bootstrap_replacement",
        lambda *_args: reconciled.append(_args[4].recipe) or (34.5, 42.5),
    )

    assert autonomous_builder._prep_plate_foundation(
        object(), object(), "nauvis", "player", set(), {}, {}, (0.0, 0.0),
        lambda _message: None, {}, {},
    )
    assert reconciled == ["iron-plate"]


def test_submitted_foundation_shortage_is_queued_for_the_mall(
    tmp_path, monkeypatch,
) -> None:
    """A consumed construction item must not abort persisted foundation work."""
    ledger = autonomous_builder.BootstrapDistrictLedger(
        tmp_path, episode_id="episode-1", surface="nauvis", force="player",
        bootstrap_profile="reduced-v1",
    )
    action = {
        "action_type": "place_ghost", "entity": "electric-furnace",
        "position": {"x": 20.5, "y": 30.5},
    }
    ledger.record_pioneer("iron-plate", "iron-ore", [action])
    ledger.provision(
        "iron-plate",
        reservations={
            role: frozenset({(index, 0)})
            for index, role in enumerate(
                sorted(autonomous_builder.REQUIRED_RESERVATION_ROLES)
            )
        },
        replacement_origin=(20.0, 30.0),
        replacement_provider=(34.5, 42.5), replacement_furnaces=6,
        replacement_actions=[action], transport_source=(10.5, 10.5),
        transport_actions=[{
            "action_type": "place_ghost", "entity": "transport-belt",
            "position": {"x": 10.5, "y": 10.5},
        }],
    )
    state = ledger.mark_replacement_submitted("iron-plate")
    monkeypatch.setattr(
        autonomous_builder, "_BOOTSTRAP_DISTRICT_LEDGER", ledger,
    )
    starter = autonomous_builder.live_base.DirectPlateStarter(
        (17.5, -2.5), "north", 1,
    )
    monkeypatch.setattr(
        autonomous_builder.live_base, "direct_plate_starter",
        lambda *_args: starter if _args[3] == "iron-plate" else None,
    )
    shortage = autonomous_builder.MaterialShortage(
        "modular refinery for iron-plate", {"splitter": 1}, {},
    )
    monkeypatch.setattr(
        autonomous_builder, "_reconcile_submitted_bootstrap_replacement",
        lambda *_args: (_ for _ in ()).throw(shortage),
    )
    messages: list[str] = []
    mall_targets: dict[str, int] = {}

    assert not autonomous_builder._prep_plate_foundation(
        object(), object(), "nauvis", "player", set(), {}, mall_targets,
        (0.0, 0.0), messages.append, {}, {},
    )
    assert mall_targets == {"splitter": 1}
    assert any("queued for the mall" in message for message in messages)


def test_submitted_foundation_coverage_wave_holds_startup(monkeypatch) -> None:
    """A bot-built coverage wave is retried, not raised out of reconciliation."""
    state = type("State", (), {
        "recipe": "iron-plate",
        "lifecycle_state": "provisioning",
        "replacement_submitted": True,
    })()
    monkeypatch.setattr(
        autonomous_builder.live_base, "direct_plate_starter", lambda *_a: None,
    )
    monkeypatch.setattr(
        autonomous_builder, "_bootstrap_state",
        lambda plate: state if plate == "iron-plate" else None,
    )
    deferred = autonomous_builder.ProductionPrerequisiteDeferred(
        "construction coverage waits for bot-built roboport wave (63.0, -110.0)",
        code="roboport_coverage_construction_wait", state="constructing",
        details={
            "purpose": "construction", "target": [82.0, -79.0],
            "wave": [[63.0, -110.0]],
        },
    )
    monkeypatch.setattr(
        autonomous_builder, "_reconcile_submitted_bootstrap_replacement",
        lambda *_a: (_ for _ in ()).throw(deferred),
    )
    waits: list[float] = []
    wait_keys: list[str] = []
    monkeypatch.setattr(autonomous_builder.time, "sleep", waits.append)
    monkeypatch.setattr(autonomous_builder, "consume_wait", wait_keys.append)
    messages: list[str] = []

    assert autonomous_builder._prep_plate_foundation(
        object(), object(), "nauvis", "player", set(), {}, {}, (0.0, 0.0),
        messages.append, {}, {},
    )

    assert waits == [autonomous_builder._PENDING_FOUNDATION_POLL_SECONDS]
    assert wait_keys == ["submitted_iron-plate_foundation"]
    assert any("(63.0, -110.0); holding startup" in message for message in messages)


def test_plate_shortage_stops_later_plate_from_spending_belts(monkeypatch) -> None:
    """The first blocked plate must not let the other baseline plate submit."""
    first = BASELINE_PLATES[0]

    def first_plate_short_on_belts(*args):
        plate, pending = args[4], args[11]
        if plate == first:
            pending[plate] = {"transport-belt": 120}
        return False

    record = run_passes(monkeypatch, _prep_plate_extraction=first_plate_short_on_belts)

    assert record.plates(1) == [first]
    steps = record.steps(1)
    # The same pass falls through to the mall that builds the missing belts.
    assert steps.index("_prep_plate_extraction") < steps.index("_serve_ready_pass")


def test_plate_foundation_gate_runs_before_demand_driven_extraction(monkeypatch) -> None:
    record = run_passes(monkeypatch, passes=2, _direct_plate_foundation_ready=False)

    for pass_number in (1, 2):
        steps = record.steps(pass_number)
        assert steps.index("_prep_plate_foundation") < steps.index("_serve_ready_pass")
        assert "_prep_plate_extraction" not in steps


def test_material_blocked_plate_earmarks_before_its_supply_chain_exists(
    monkeypatch,
) -> None:
    available = {"fast-transport-belt": 73}
    attempts: list[dict] = []
    pending = {"iron-plate": {"fast-transport-belt": 74}}
    monkeypatch.setattr(autonomous_builder.live_base, "available_items", lambda *_a: available)
    monkeypatch.setattr(autonomous_builder.live_base, "find_line", lambda *_a: None)
    monkeypatch.setattr(
        autonomous_builder, "build_mining_stage",
        lambda *_a, **kwargs: attempts.append(kwargs),
    )
    prepped: set[str] = set()
    deferred: dict[str, int] = {}

    assert autonomous_builder._prep_plate_extraction(
        object(), object(), "nauvis", "player", "iron-plate", prepped,
        deferred, {"fast-transport-belt": 74}, (0.0, 0.0), lambda _m: None,
        pending_materials=pending,
    )
    assert len(attempts) == 1
    assert attempts[0]["earmark_unfunded"] is True
    assert not pending


def test_plate_blueprint_releases_when_pending_material_chain_is_live(monkeypatch) -> None:
    attempts: list[dict] = []
    pending = {"iron-plate": {"transport-belt": 132}}
    monkeypatch.setattr(
        autonomous_builder.live_base, "available_items",
        lambda *_args: {"transport-belt": 0},
    )
    monkeypatch.setattr(autonomous_builder.live_base, "find_line", lambda *_a: None)
    monkeypatch.setattr(
        autonomous_builder, "construction_supply_chain_is_scheduled",
        lambda *_args: True,
    )
    monkeypatch.setattr(
        autonomous_builder, "build_mining_stage",
        lambda *_args, **kwargs: attempts.append(kwargs),
    )

    assert autonomous_builder._prep_plate_extraction(
        object(), object(), "nauvis", "player", "iron-plate", set(),
        {}, {"transport-belt": 132}, (0.0, 0.0), lambda _message: None,
        pending_materials=pending, furnace_target=6,
    )

    assert len(attempts) == 1
    assert attempts[0]["earmark_unfunded"] is True
    assert pending == {}


@pytest.mark.parametrize("constructing", [False, True])
def test_new_plate_shortage_submits_its_additive_blueprint_immediately(
    monkeypatch, constructing,
) -> None:
    attempts: list[bool] = []
    shortage = autonomous_builder.MaterialShortage(
        "initial_iron-plate_system",
        {"electric-mining-drill": 6, "transport-belt": 128},
        {},
    )

    def build(*_args, **kwargs):
        earmarked = bool(kwargs.get("earmark_unfunded"))
        attempts.append(earmarked)
        if not earmarked:
            raise shortage
        if constructing:
            raise autonomous_builder.ProductionPrerequisiteDeferred(
                "growth ghosts must finish before cutover", state="constructing",
            )
        return None

    monkeypatch.setattr(
        autonomous_builder.live_base, "available_items", lambda *_a: {},
    )
    monkeypatch.setattr(
        autonomous_builder.live_base, "find_line", lambda *_a: None,
    )
    monkeypatch.setattr(autonomous_builder, "build_mining_stage", build)
    binding: list[autonomous_builder.MaterialShortage] = []
    monkeypatch.setattr(
        autonomous_builder, "_mark_binding_demands", binding.append,
    )
    targets: dict[str, int] = {}
    pending: dict[str, dict[str, int]] = {}
    messages: list[str] = []

    spent = autonomous_builder._prep_plate_extraction(
        object(), object(), "nauvis", "player", "iron-plate", set(), {},
        targets, (0.0, 0.0), messages.append,
        pending_materials=pending, furnace_target=6,
    )
    assert spent is (not constructing)

    assert attempts == [False, True]
    assert targets == {
        "electric-mining-drill": 6,
        "transport-belt": 128,
    }
    assert pending == ({"iron-plate": shortage.required} if constructing else {})
    assert binding == [shortage]
    assert constructing or any(
        "exact missing construction bill now has binding priority" in message
        for message in messages
    )


def test_fast_belts_wait_for_an_electric_furnace_producer(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(
        autonomous_builder, "_electric_furnace_producer_started", lambda *_a: False,
    )
    monkeypatch.setattr(
        autonomous_builder, "build_mining_stage",
        lambda *_a, **_k: calls.append((_a[4], _k["expand"])),
    )

    with pytest.raises(autonomous_builder.ProductionPrerequisiteDeferred):
        autonomous_builder.ensure_produced(
            object(), object(), "nauvis", "player", "fast-transport-belt",
            (0.0, 0.0), lambda _message: None,
        )

    assert calls == []


def test_fast_belts_expand_iron_after_furnace_production_starts(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(
        autonomous_builder, "_electric_furnace_producer_started", lambda *_a: True,
    )
    monkeypatch.setattr(
        autonomous_builder, "_iron_capacity_for_fast_belts", lambda *_a: (6, 6),
    )
    monkeypatch.setattr(
        autonomous_builder, "build_mining_stage",
        lambda *_a, **_k: calls.append((_a[4], _k["expand"])),
    )

    with pytest.raises(autonomous_builder.ProductionPrerequisiteDeferred):
        autonomous_builder.ensure_produced(
            object(), object(), "nauvis", "player", "fast-transport-belt",
            (0.0, 0.0), lambda _message: None,
        )

    assert calls == [("iron-plate", True)]

def test_bootstrap_furnace_caps_match_the_early_resource_policy() -> None:
    assert BOOTSTRAP_FURNACE_CAPS == {
        "iron-plate": 12, "copper-plate": 6,
        "stone-brick": 6, "steel-plate": 1,
    }


def test_furnace_cap_lifts_only_after_a_working_furnace_producer(monkeypatch) -> None:
    line = type(
        "Line", (), {"working_count": 0, "produced_count": 0},
    )()
    monkeypatch.setattr(
        autonomous_builder.live_base, "find_line", lambda *_args: line,
    )
    assert not autonomous_builder._electric_furnace_producer_started(
        object(), "nauvis", "player",
    )
    line.working_count = 1
    assert autonomous_builder._electric_furnace_producer_started(
        object(), "nauvis", "player",
    )


def test_iron_prep_asks_for_more_than_a_starting_row() -> None:
    """The reduced one-anchor baseline stays on the smaller iron phase."""
    assert baseline_smelter_count("iron-plate") == 10
    assert baseline_drill_phase("iron-plate") == 12


def test_copper_prep_is_satisfied_by_a_smaller_row() -> None:
    assert baseline_smelter_count("copper-plate") == 3


def test_every_prep_plate_has_a_declared_size() -> None:
    for plate in BASELINE_PLATES:
        assert baseline_smelter_count(plate) > 0
        assert baseline_drill_phase(plate) > 0
