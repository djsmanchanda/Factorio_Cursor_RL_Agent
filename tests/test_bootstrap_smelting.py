# Path: tests/test_bootstrap_smelting.py
# Purpose: Verify the plate bootstrap has no circular belt dependency.

from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder
from orchestrator import live_base
from orchestrator.bootstrap_district import BootstrapDistrictLedger, REQUIRED_RESERVATION_ROLES
from orchestrator.mall_builder import mall_grid_reserved_tiles
from orchestrator.operation_invocations import Invocations
from planners.bootstrap_smelting import (
    direct_smelter_positions,
    generate_direct_smelter,
    logistic_smelter_origin,
    retire_direct_smelter_plan,
    retire_logistic_smelter_plan,
)
from planners.plan_validation import validate_no_collisions
from planners.infrastructure import ROBOPORT_SIZE
from planners.roboport_coverage import footprint_tiles, plan_coverage_roboports
from planners.smelter_block import generate_managed_refinery_plan

_REFERENCE = (3.0, -1.0)


def test_direct_starter_matches_the_live_reference_stack() -> None:
    positions = direct_smelter_positions((61.5, 24.5), "north")

    assert positions == {
        "drill": (61.5, 24.5),
        "furnace": (61.5, 21.5),
        "inserter": (61.5, 19.5),
        "provider": (61.5, 18.5),
        "power": (59.5, 22.5),
    }
    plan = generate_direct_smelter(
        "copper-plate", "copper-ore", (61.5, 24.5), "north",
    )
    actions = plan["phases"][0]["actions"]
    assert [action["entity"] for action in actions] == [
        "medium-electric-pole",
        "electric-mining-drill",
        "electric-furnace",
        "inserter",
        "passive-provider-chest",
    ]
    assert not any("transport-belt" in action["entity"] for action in actions)
    assert not any("requester" in action["entity"] for action in actions)


def test_stone_starter_uses_two_drills_feeding_one_furnace() -> None:
    positions = direct_smelter_positions(
        (54.5, -64.5), "north", drill_count=2,
    )
    assert positions["secondary_drill"] == (57.5, -67.5)
    plan = generate_direct_smelter(
        "stone-brick", "stone", (54.5, -64.5), "north",
    )
    actions = plan["phases"][0]["actions"]

    drills = [
        action for action in actions
        if action["entity"] == "electric-mining-drill"
    ]
    assert [(action["position"], action["direction"]) for action in drills] == [
        ({"x": 57.5, "y": -67.5}, "west"),
        ({"x": 54.5, "y": -64.5}, "north"),
    ]
    assert sum(action["entity"] == "electric-furnace" for action in actions) == 1
    assert sum(action["entity"] == "medium-electric-pole" for action in actions) == 2
    assert not any("transport-belt" in action["entity"] for action in actions)
    assert not any("requester" in action["entity"] for action in actions)


def test_iron_starter_uses_two_direct_lanes_with_one_provider() -> None:
    positions = direct_smelter_positions(
        (61.5, 24.5), "north", drill_count=2, furnace_count=2,
    )
    plan = generate_direct_smelter(
        "iron-plate", "iron-ore", (61.5, 24.5), "north",
    )
    actions = plan["phases"][0]["actions"]

    assert positions["secondary_drill"] == (61.5, 12.5)
    assert positions["secondary_furnace"] == (61.5, 15.5)
    assert positions["secondary_inserter"] == (61.5, 17.5)
    assert sum(action["entity"] == "electric-mining-drill" for action in actions) == 2
    assert sum(action["entity"] == "electric-furnace" for action in actions) == 2
    assert sum(action["entity"] == "passive-provider-chest" for action in actions) == 1
    secondary = next(
        action for action in actions
        if action["entity"] == "electric-mining-drill"
        and action["position"] == {"x": 61.5, "y": 12.5}
    )
    assert secondary["direction"] == "south"


@pytest.mark.parametrize("direction", ["north", "east", "south", "west"])
@pytest.mark.parametrize("pole_side", [-1, 1])
def test_two_lane_iron_starter_is_collision_free_in_every_orientation(
    direction: str, pole_side: int,
) -> None:
    plan = generate_direct_smelter(
        "iron-plate", "iron-ore", (61.5, 24.5), direction,
        pole_side=pole_side,
    )

    validate_no_collisions([("iron-starter", plan)])


@pytest.mark.parametrize("direction", ["north", "east", "south", "west"])
@pytest.mark.parametrize("pole_side", [-1, 1])
def test_two_drill_starter_is_collision_free_in_every_orientation(
    direction: str, pole_side: int,
) -> None:
    plan = generate_direct_smelter(
        "stone-brick", "stone", (54.5, -64.5), direction,
        pole_side=pole_side,
    )

    validate_no_collisions([("stone-brick-starter", plan)])


def test_stone_starter_retirement_removes_both_drills() -> None:
    retirement = retire_direct_smelter_plan(
        "stone-brick", "stone", (54.5, -64.5), "north",
    )
    actions = retirement["phases"][0]["actions"]

    assert sum(action["entity"] == "electric-mining-drill" for action in actions) == 2
    assert not any(action["entity"] == "medium-electric-pole" for action in actions)


def test_direct_starter_retirement_keeps_its_pole_and_retains_its_provider() -> None:
    retirement = retire_direct_smelter_plan(
        "copper-plate", "copper-ore", (61.5, 24.5), "north",
    )
    actions = retirement["phases"][0]["actions"]

    # The provider drains in place; only production machinery is removed.
    assert {action["entity"] for action in actions} == {
        "electric-mining-drill",
        "electric-furnace",
        "inserter",
    }
    assert all(action["action_type"] == "remove_entity" for action in actions)
    assert retirement["retained"] == [
        {"entity": "passive-provider-chest", "position": {"x": 61.5, "y": 18.5}},
    ]
    unmanaged = retire_direct_smelter_plan(
        "copper-plate", "copper-ore", (61.5, 24.5), "north", retain_provider=False,
    )
    assert "passive-provider-chest" in {
        action["entity"] for action in unmanaged["phases"][0]["actions"]
    }
    assert unmanaged["retained"] == []


def test_new_direct_starter_stages_power_before_its_blueprint(monkeypatch) -> None:
    class _LiveClient:
        def command(self, _text: str) -> str:
            return ""

    events: list[str] = []
    starter = live_base.DirectPlateStarter((54.5, -64.5), "north", 1)
    coverage_reservations: list[set[tuple[int, int]]] = []
    monkeypatch.setattr(
        builder, "_ensure_plan_construction_coverage",
        lambda *_a, **kwargs: (
            events.append("coverage")
            or coverage_reservations.append(kwargs["reserved_tiles"])
        ),
    )
    monkeypatch.setattr(
        builder, "extend_power",
        lambda *_a, **_k: events.append("power") or True,
    )
    monkeypatch.setattr(builder, "assert_affordable", lambda *_a, **_k: None)
    monkeypatch.setattr(
        builder, "_submit",
        lambda *_a, **_k: events.append("blueprint") or {},
    )
    monkeypatch.setattr(builder, "bring_stage_up", lambda *_a, **_k: None)
    verified = []
    monkeypatch.setattr(
        builder, "_ensure_power_anchor_on_generated_network",
        lambda *args, **_kwargs: verified.append(args[4]),
    )
    monkeypatch.setattr(builder, "_diagnose_machines", lambda *_a, **_k: [])
    monkeypatch.setattr(builder, "_record_bootstrap_pioneer", lambda *_a: None)

    builder._serve_direct_plate_starter(
        _LiveClient(), object(), "nauvis", "player", "stone-brick", "stone",
        starter, lambda _message: None, _REFERENCE, submit=True,
    )

    assert events[:3] == ["coverage", "power", "blueprint"]
    assert len(set(verified)) == 2
    assert coverage_reservations == [
        mall_grid_reserved_tiles(_REFERENCE)
        | builder.planned_footprint_tiles(
            generate_direct_smelter(
                "stone-brick", "stone", (54.5, -64.5), "north",
                pole_side=1,
            )
        )
    ]


def test_uncovered_direct_starter_never_submits_a_power_chain(monkeypatch) -> None:
    class _LiveClient:
        def command(self, _text: str) -> str:
            return ""

    starter = live_base.DirectPlateStarter((54.5, -64.5), "north", 1)
    monkeypatch.setattr(builder, "assert_affordable", lambda *_a, **_k: None)
    monkeypatch.setattr(
        builder, "_ensure_plan_construction_coverage",
        lambda *_a, **_k: (_ for _ in ()).throw(
            builder.StuckError("coverage unavailable")
        ),
    )
    monkeypatch.setattr(
        builder, "extend_power",
        lambda *_a, **_k: pytest.fail("uncovered power chain was submitted"),
    )

    with pytest.raises(builder.StuckError, match="coverage unavailable"):
        builder._serve_direct_plate_starter(
            _LiveClient(), object(), "nauvis", "player",
            "stone-brick", "stone", starter, lambda _message: None,
            _REFERENCE, submit=True,
        )


@pytest.mark.parametrize("loop", [False, True])
def test_retired_starter_power_prunes_only_empty_leaf_branch(monkeypatch, loop) -> None:
    class _LiveClient:
        def command(self, _text: str) -> str:
            return ""

    active = {"starter-a", "starter-b", "bridge", "junction"}
    positions = {
        "starter-a": (0.5, 0.5),
        "starter-b": (0.5, 7.5),
        "bridge": (8.5, 0.5),
        "junction": (16.5, 0.5),
    }
    edges = {
        "starter-a": {"starter-b", "bridge"},
        "starter-b": {"starter-a"},
        "bridge": {"starter-a", "junction"},
        "junction": {"bridge"},
    }
    if loop:
        edges["starter-b"].add("bridge")
        edges["bridge"].add("starter-b")

    def context(_client, _surface, position):
        name = next((key for key, value in positions.items() if value == position), None)
        if name not in active:
            return None
        return {
            "name": "medium-electric-pole",
            "supplied": [(20.5, 0.5)] if name == "junction" else [],
            "neighbours": [
                positions[other] for other in edges[name] if other in active
            ],
        }

    removed: list[str] = []

    def retire(_client, _bridge, _surface, _force, plan, *_args, **_kwargs):
        position = plan["phases"][0]["actions"][0]["position"]
        point = (position["x"], position["y"])
        name = next(key for key, value in positions.items() if value == point)
        active.remove(name)
        removed.append(name)
        return 1

    monkeypatch.setattr(builder.live_base, "pole_context", context)
    monkeypatch.setattr(builder, "retire_entities_via_bots", retire)

    count = builder._retire_unused_starter_power_branch(
        _LiveClient(), object(), "nauvis", "player",
        [("medium-electric-pole", positions["starter-a"]),
         ("medium-electric-pole", positions["starter-b"])],
        "stone-brick", lambda _message: None,
    )

    assert count == 3
    assert set(removed) == {"starter-a", "starter-b", "bridge"}
    assert active == {"junction"}


@pytest.mark.parametrize("alternate", [True, False])
def test_pole_cleanup_requires_existing_alternate_wires(monkeypatch, alternate):
    removed, left, right, detour = (0, 0), (1, 0), (2, 0), (1, 1)
    edges = {
        left: [removed, detour], right: [removed, detour] if alternate else [removed],
        detour: [left, right] if alternate else [left],
    }
    monkeypatch.setattr(
        live_base, "pole_context",
        lambda _c, _s, point: {"neighbours": edges[point]},
    )
    assert live_base.pole_has_alternate_wire_path(
        object(), "nauvis", removed, [left, right],
    ) is alternate
    assert not live_base.pole_has_alternate_wire_path(
        object(), "nauvis", removed, [left, right], max_poles=1,
    )


def test_legacy_logistic_cell_remains_recognizable_for_retirement_only() -> None:
    origin = logistic_smelter_origin(((-29.5, -25.5), (-29.5, -19.5)))
    retirement = retire_logistic_smelter_plan("iron-plate", "iron-ore", origin)
    assert origin == (-31, -26)
    actions = retirement["phases"][0]["actions"]
    assert sum(a["entity"] == "requester-chest" for a in actions) == 1
    assert all(
        action["action_type"] == "remove_entity"
        for action in actions
    )


def test_direct_starter_first_coverage_reserves_the_whole_mall_grid(monkeypatch) -> None:
    """The first direct starter's coverage must dodge the shared mall grid.

    Live 2026-10-10: the initial starter reserved only its own footprint, so its
    first coverage chain placed a roboport ghost at (40,26) that intersected the
    future north quad. The reference point's mall_grid_reserved_tiles must reach
    the starter's very first coverage call, and the exact first candidate that
    call plans must stay off the bank.
    """
    class _LiveClient:
        def command(self, _text: str) -> str:
            return ""

    starter = live_base.DirectPlateStarter((61.5, 24.5), "north", 1)
    reservations: list[set[tuple[int, int]]] = []
    monkeypatch.setattr(
        builder.live_base, "direct_plate_starter", lambda *_a, **_k: None,
    )
    monkeypatch.setattr(
        builder.live_base, "direct_plate_starter_site",
        lambda *_a, **_k: starter,
    )
    monkeypatch.setattr(builder, "assert_affordable", lambda *_a, **_k: None)
    monkeypatch.setattr(
        builder, "_ensure_plan_construction_coverage",
        lambda *_a, **kwargs: reservations.append(kwargs["reserved_tiles"]),
    )
    monkeypatch.setattr(builder, "extend_power", lambda *_a, **_k: True)
    monkeypatch.setattr(builder, "_submit", lambda *_a, **_k: {})
    monkeypatch.setattr(builder, "bring_stage_up", lambda *_a, **_k: None)
    monkeypatch.setattr(
        builder, "_ensure_power_anchor_on_generated_network",
        lambda *_a, **_k: None,
    )
    monkeypatch.setattr(builder, "_diagnose_machines", lambda *_a, **_k: [])
    monkeypatch.setattr(builder, "_record_bootstrap_pioneer", lambda *_a: None)

    builder._bootstrap_direct_plate_line(
        _LiveClient(), object(), "nauvis", "player", "iron-plate",
        _REFERENCE, lambda _message: None,
    )

    assert reservations, "the starter must plan construction coverage first"
    first = reservations[0]
    bank = mall_grid_reserved_tiles(_REFERENCE)
    assert bank <= first
    assert builder.planned_footprint_tiles(
        generate_direct_smelter(
            "iron-plate", "iron-ore", (61.5, 24.5), "north", pole_side=1,
        )
    ) <= first

    # The unguarded first candidate lands its 4x4 footprint on the bank (the
    # exact (40,26) tile seen live); the candidate planned with the starter's
    # reservation stays clear.
    source, target = (-1.0, 27.0), (79.0, 27.0)
    unguarded = plan_coverage_roboports([source], [target])
    guarded = plan_coverage_roboports([source], [target], obstacles=first)
    assert footprint_tiles(unguarded[0], ROBOPORT_SIZE) & bank
    assert not footprint_tiles(guarded[0], ROBOPORT_SIZE) & bank


def _district_ledger(tmp_path: Path) -> BootstrapDistrictLedger:
    return BootstrapDistrictLedger(
        tmp_path / "script-output", episode_id="episode-1", surface="nauvis",
        force="player", bootstrap_profile="reduced-v1",
    )


@pytest.mark.parametrize("evidence", ["exact", "failed", "different_plan", "replacement_submitted", "overlap"])
def test_stone_starter_recovers_its_exact_pioneer_after_foundation_shortage(
    tmp_path, monkeypatch, evidence,
) -> None:
    ledger = _district_ledger(tmp_path)
    recipe = "stone-brick"
    standing = builder.live_base.DirectPlateStarter(
        (54.5, -64.5), "north", 1, ((57.5, -67.5),),
    )
    starter = generate_direct_smelter(recipe, "stone", standing.drill_position, "north")
    starter.update(surface="nauvis", force="player")
    refinery = generate_managed_refinery_plan(
        recipe, 6, origin_x=8, origin_y=-85, variant="basic", vertical_mirror=True,
    )
    # D87 reserved the unfunded refinery as its own pioneer, after D12 built
    # the separate starter and returned a coverage wait.
    ledger.record_pioneer(recipe, "stone", builder._placement_actions(refinery))
    reservations = {
        role: frozenset({(index, 10)})
        for index, role in enumerate(sorted(REQUIRED_RESERVATION_ROLES))
    }
    transport_source = (55.5, -64.5) if evidence == "overlap" else (67.5, -83.5)
    before = ledger.provision(
        recipe, reservations=reservations, replacement_origin=(8.0, -85.0),
        replacement_provider=(23.5, -99.5), replacement_furnaces=6,
        replacement_actions=builder._placement_actions(refinery),
        transport_source=transport_source,
        transport_actions=[{
            "action_type": "place_ghost", "entity": "transport-belt",
            "position": dict(zip(("x", "y"), transport_source)),
        }],
    )
    if evidence == "replacement_submitted":
        before = ledger.mark_replacement_submitted(recipe)
    invocations = Invocations(tmp_path / "script-output", ledger.episode_id)
    record = invocations.begin("starter", {"recipe": recipe})
    submitted = starter
    if evidence == "different_plan":
        submitted = generate_direct_smelter(recipe, "stone", (60.5, -64.5), "north")
        submitted.update(surface="nauvis", force="player")
    invocations.submit(record, lambda *_a: {
        "ok": evidence != "failed", "tick": 253084,
        "failed_placements": int(evidence == "failed"),
        "recipe_failures": 0,
    }, {}, submitted)
    record.update(finished=True, outcome={"code": "roboport_coverage_construction_wait"})
    invocations.save(record)
    bridge = SimpleNamespace(operation_invocations=invocations)
    monkeypatch.setattr(builder, "_BOOTSTRAP_DISTRICT_LEDGER", ledger)
    monkeypatch.setattr(builder.live_base, "direct_plate_starter", lambda *_a: standing)
    monkeypatch.setattr(builder, "_submit", lambda *_a, **_k: pytest.fail("starter resubmitted"))
    serviced = []
    monkeypatch.setattr(builder, "_ensure_power_anchor_on_generated_network", lambda *_a, **_k: None)
    monkeypatch.setattr(builder, "bring_stage_up", lambda *_a, **_k: serviced.append(True))
    monkeypatch.setattr(builder, "_diagnose_machines", lambda *_a, **_k: [])

    def retry():
        return builder._bootstrap_direct_plate_line(
            object(), bridge, "nauvis", "player", recipe, (0.0, 0.0), print,
        )

    if evidence != "exact":
        reason = "overlaps its reserved replacement" if evidence == "overlap" else "pioneer identity differs"
        with pytest.raises(builder.StuckError, match=reason):
            retry()
        assert ledger.load(recipe) == before
        assert not serviced
        return
    assert retry() == (54.5, -70.5)
    recovered = ledger.load(recipe)
    assert recovered.pioneer_actions != before.pioneer_actions
    assert len(recovered.pioneer_actions) == len(builder._placement_actions(starter)) == 7
    assert all(action in recovered.pioneer_actions for action in builder._placement_actions(starter))
    assert recovered.replacement_actions == before.replacement_actions
    assert recovered.transport_actions == before.transport_actions
    assert recovered.reservations == before.reservations
    assert recovered.lifecycle_state == "provisioning"
    assert recovered.replacement_submitted is False
    assert recovered.measured_output_count == 0
    assert retry() == (54.5, -70.5)
    assert ledger.load(recipe) == recovered


def test_submitted_stone_starter_is_recorded_before_coverage_wait(tmp_path, monkeypatch) -> None:
    ledger = _district_ledger(tmp_path)
    monkeypatch.setattr(builder, "_BOOTSTRAP_DISTRICT_LEDGER", ledger)
    standing = builder.live_base.DirectPlateStarter((54.5, -64.5), "north", 1)
    monkeypatch.setattr(builder.live_base, "direct_plate_starter", lambda *_a: None)
    monkeypatch.setattr(builder.live_base, "direct_plate_starter_site", lambda *_a: standing)
    submitted = []
    monkeypatch.setattr(builder, "_submit", lambda _c, _b, _s, plan, *_a, **_k: submitted.append(plan))

    def coverage_wait(*_a, **_k):
        raise builder.ProductionPrerequisiteDeferred(
            "logistic coverage waits for bot-built roboport wave (53.0, -61.0)",
            code="roboport_coverage_construction_wait", state="constructing",
        )

    monkeypatch.setattr(builder, "bring_stage_up", coverage_wait)
    with pytest.raises(builder.ProductionPrerequisiteDeferred, match="coverage waits"):
        builder._bootstrap_direct_plate_line(
            object(), object(), "nauvis", "player", "stone-brick", (0.0, 0.0), print,
        )

    state = ledger.load("stone-brick")
    assert state.lifecycle_state == "pioneer"
    assert len(submitted) == 1
    assert len(state.pioneer_actions) == len(builder._placement_actions(submitted[0])) == 7
    assert all(action in state.pioneer_actions for action in builder._placement_actions(submitted[0]))
