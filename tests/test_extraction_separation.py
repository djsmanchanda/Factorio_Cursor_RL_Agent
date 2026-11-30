# Path: tests/test_extraction_separation.py
# Purpose: Prove real-base extraction keeps furnace production off ore and out of the drill row.

from __future__ import annotations

import pytest

from orchestrator import (
    autonomous_builder, demand_siting, extraction_capacity, extraction_state,
    live_base, resource_patches, stage_extraction,
)
from orchestrator.extraction_state import (
    ExtractionEntity,
    ResourceMine,
    _classify_direct_mine,
)
from orchestrator.stage_extraction import (
    LocalExtractionRouteAssessment,
    LocalExtractionRouteBudget,
    LOCAL_MODE_MAX_LINK_TILES,
    LocalExtractionPlan,
    _align_area_anchor,
    _smelter_geometry,
    direct_mine_plan,
    ore_reservation,
    plan_local_extraction,
    planned_smelter_count_for_drills,
    smelter_count_for_drills,
    smelter_search_anchors,
)
from planners.smelter_block import generate_managed_refinery_plan
from planners.plan_validation import ENTITY_FOOTPRINTS, actions
from planners.zoning_geometry import Rect


@pytest.fixture(autouse=True)
def _disable_live_retirement(monkeypatch) -> None:
    monkeypatch.setattr(
        autonomous_builder, "retire_depleted_mines", lambda *_args, **_kwargs: 0,
    )


@pytest.fixture(autouse=True)
def _no_live_requesters(monkeypatch) -> None:
    # These planner fakes pass no RCON client. With no requester asking for
    # the item, demand falls back to the reference point, as it did before.
    monkeypatch.setattr(
        demand_siting, "demand_point",
        lambda _client, _surface, _force, _item, fallback: fallback,
    )

def _entities(plan: dict) -> list[str]:
    return [
        action["entity"]
        for phase in plan["phases"]
        for action in phase["actions"]
    ]


def test_post_plastic_drill_ladder_keeps_doubling_past_bootstrap() -> None:
    assert extraction_capacity.next_drill_phase(96) is None
    assert extraction_capacity.next_drill_phase(96, unbounded=True) == 192
    assert extraction_capacity.next_drill_phase(193, unbounded=True) == 384


def _clear_areas_at(position):
    return lambda _client, _surface, anchors, *_a, **_k: {
        anchor: position for anchor in anchors
    }


def test_direct_mine_plan_contains_drills_and_egress_but_no_furnaces() -> None:
    plan, output = direct_mine_plan(
        (10, 20), 3,
        belt_type="fast-transport-belt", inserter_type="fast-inserter",
    )

    assert output == (7.5, 20.5)
    assert _entities(plan).count("electric-mining-drill") == 6
    assert "electric-furnace" not in _entities(plan)
    assert "steel-chest" not in _entities(plan)
    assert "inserter" not in _entities(plan)


def test_east_direct_mine_paves_a_bounded_straight_collector_continuation() -> None:
    plan, output = direct_mine_plan(
        (40.0, -1.0), 6, belt_type="fast-transport-belt",
        inserter_type="fast-inserter", output_side="east",
        continuation_tiles=6,
    )

    # Drill head is x=56.5; the returned haul head is exactly six tiles past
    # it, and the continuation is counted once rather than twice.
    assert output == (64.5, -0.5)
    geometry = plan["collector_geometry"]
    assert geometry["collector_head"] == output
    # The unbuilt westward drill corridor is reserved even though its ghosts
    # are intentionally not placed until the next six-drill checkpoint.
    assert (10, -5) in {tuple(tile) for tile in plan["reserved_tiles"]}
    belts = [
        action for action in plan["phases"][1]["actions"]
        if action.get("entity") == "fast-transport-belt"
    ]
    assert belts[-1]["position"] == {"x": output[0], "y": output[1]}


def test_refinery_site_keeps_a_growth_buffer_from_another_refinery() -> None:
    reserved = (((100.0, 0.0), (118.0, 28.0)),)

    assert not stage_extraction._keeps_refinery_clearance(
        (120.0, 10.0), (144.0, 32.0), reserved,
    )
    assert stage_extraction._keeps_refinery_clearance(
        (128.0, 10.0), (152.0, 32.0), reserved,
    )


def test_paired_mine_uses_one_substation_per_six_drills() -> None:
    plan, _output = direct_mine_plan(
        (40.0, -1.0), 3, belt_type="transport-belt",
        inserter_type="inserter", output_side="east",
    )
    placed = actions(plan)
    substations = [action for action in placed if action["entity"] == "substation"]

    assert len(substations) == 1
    assert not any(
        action["entity"] in {"medium-electric-pole", "electric-energy-interface"}
        for action in placed
    )
    substation = substations[0]["position"]
    drills = [action["position"] for action in placed if action["entity"] == "electric-mining-drill"]
    assert all(
        max(abs(drill["x"] - substation["x"]), abs(drill["y"] - substation["y"])) <= 9
        for drill in drills
    )


def test_parallel_row_expansion_declares_splitter_merge() -> None:
    from planners.resource_layouts import generate_parallel_mining_row_expansion

    plan = generate_parallel_mining_row_expansion(
        [44.5, 47.5, 50.5, 53.5, 56.5, 59.5], -1.5, merge_x=64.5,
    )
    phase_actions = list(plan["phases"][1]["actions"])
    splitters = [action for action in phase_actions if action["entity"] == "fast-splitter"]
    tunnels = [action for action in phase_actions if action["entity"] == "fast-underground-belt"]
    removals = [action for action in phase_actions if action["action_type"] == "remove_entity"]
    belts = [action for action in phase_actions if action["entity"] == "fast-transport-belt"]
    assert len(splitters) == 1
    assert plan["atomic"] is True
    assert removals == [{
        "action_type": "remove_entity", "entity": "fast-transport-belt",
        "position": {"x": 64.5, "y": -1.5},
    }]
    assert {action["underground_type"] for action in tunnels} == {"input", "output"}
    assert all(action["position"]["x"] % 1 == 0.5 for action in belts)
    assert len([
        action for action in actions(plan) if action["entity"] == "substation"
    ]) == 2
    assert not any(
        action["entity"] in {"medium-electric-pole", "electric-energy-interface"}
        for action in actions(plan)
    )
    assert plan["parallel_merge"]["splitter"] == (
        splitters[0]["position"]["x"], splitters[0]["position"]["y"],
    )


def test_parallel_row_expansion_mirrors_merge_for_lower_reserved_band() -> None:
    from planners.resource_layouts import generate_parallel_mining_row_expansion

    plan = generate_parallel_mining_row_expansion(
        [44.5, 47.5, 50.5, 53.5, 56.5, 59.5], -1.5,
        belt_type="fast-transport-belt", parallel_belt_y=-9.5, merge_x=64.5,
    )
    actions = [
        action for phase in plan["phases"] for action in phase["actions"]
    ]
    tunnels = [
        action for action in actions
        if "underground-belt" in action["entity"]
    ]
    splitter = next(action for action in actions if "splitter" in action["entity"])

    assert [(item["position"]["y"], item["direction"], item["underground_type"])
            for item in tunnels] == [(-9.5, "south", "input"), (-2.5, "south", "output")]
    assert splitter["input_priority"] == "left"
    assert splitter["output_priority"] == "left"


def test_regular_belt_cannot_claim_unreachable_lower_band_merge() -> None:
    from planners.resource_layouts import generate_parallel_mining_row_expansion

    with pytest.raises(ValueError, match="transport-belt underground reach 5"):
        generate_parallel_mining_row_expansion(
            [44.5, 47.5, 50.5, 53.5, 56.5, 59.5], -1.5,
            belt_type="transport-belt", parallel_belt_y=-9.5, merge_x=64.5,
        )


def test_longitudinal_mine_module_adds_one_substation_not_poles() -> None:
    from planners.resource_layouts import generate_shared_belt_batch_expansion

    plan = generate_shared_belt_batch_expansion(
        [44.5, 47.5, 50.5], -1.5, belt_direction="east",
    )
    placed = actions(plan)

    assert [action["entity"] for action in placed if action["entity"] == "substation"] == [
        "substation",
    ]
    assert not any(action["entity"] == "medium-electric-pole" for action in placed)

def test_planned_metal_refinery_stays_proportional_to_drills() -> None:
    assert planned_smelter_count_for_drills("iron-plate", 6, 0.30) == 6
    assert planned_smelter_count_for_drills("copper-plate", 12, 0.30) == 12
    assert planned_smelter_count_for_drills("iron-plate", 20, 0.30) == 18


def test_furnaces_use_force_productivity_instead_of_copying_drill_count() -> None:
    assert smelter_count_for_drills("iron-plate", 2, 0.0) == 2
    assert smelter_count_for_drills("iron-plate", 5, 0.0) == 4
    assert smelter_count_for_drills("iron-plate", 2, 0.40) == 3


def test_stone_brick_furnaces_are_sized_on_two_stone_per_craft() -> None:
    # Six drills at +30% produce 3.9 stone/s; each electric furnace consumes
    # 1.25 stone/s for stone-brick, so four furnaces cover that row.
    assert smelter_count_for_drills("stone-brick", 6, 0.30) == 4

def test_exact_smelter_bounds_include_west_feed_and_substation() -> None:
    bounds, feed = _smelter_geometry(
        "iron-plate", 2, "fast-transport-belt", "fast-inserter"
    )

    assert bounds == Rect(-1.0, 0.0, 17.0, 16.0)
    assert feed == (-0.5, 0.5)


def test_smelter_search_alignment_produces_integer_line_origins() -> None:
    bounds = Rect(-5.0, -2.0, 8.0, 7.0)
    aligned = _align_area_anchor((-18.5, 10.5), bounds)

    assert aligned == (-19.0, 10.0)
    assert (aligned[0] - bounds.min_x).is_integer()
    assert (aligned[1] - bounds.min_y).is_integer()


def test_smelter_anchors_never_overlap_the_approximate_ore_apron() -> None:
    patch_min, patch_max = (0.0, 0.0), (40.0, 30.0)
    footprint = (13.0, 9.0)
    reserved_min, reserved_max = ore_reservation(patch_min, patch_max)
    reserved = Rect(*reserved_min, *reserved_max)

    first = smelter_search_anchors(
        patch_min, patch_max, footprint, reference_point=(-100.0, 0.0)
    )
    assert first == smelter_search_anchors(
        patch_min, patch_max, footprint, reference_point=(-100.0, 0.0)
    )
    for min_x, min_y in first:
        assert not Rect(
            min_x, min_y, min_x + footprint[0], min_y + footprint[1]
        ).overlaps(reserved)


class _AreaRcon:
    """Models the distinct queries find_clear_area makes, so a test can drive
    each independently: the region occupancy scan, the region resource
    prefilter, and the exact per-candidate reserved-patch check."""

    commands: list[str]

    def __init__(
        self, *, occupied: str = "", resources: str = "",
        patch_amount: int = resource_patches.MINIMUM_NEW_PATCH_RESOURCE,
    ) -> None:
        self.commands = []
        self.occupied = occupied
        self.resources = resources
        self.patch_amount = patch_amount

    def command(self, command: str) -> str:
        self.commands.append(command)
        if "collision_mask='water_tile'" in command:
            return self.occupied
        if "local grid={}" in command:  # nearest_patch's flood fill
            return f"80 80 80 80 81 81 {self.patch_amount}"
        if "seen[e.name]" in command:  # box_has_reserved_patch's name sample
            return "iron-ore,80.5,80.5" if self.resources else ""
        if "type='resource'" in command:  # region resource_tiles prefilter
            return self.resources
        return "0 0 0"

    def issued(self, marker: str) -> list[str]:
        return [command for command in self.commands if marker in command]


def test_clear_area_checks_an_ore_apron_beyond_the_actual_footprint() -> None:
    """The exact reserved-patch check must cover the apron, not just the
    footprint -- a furnace row flush against ore still blocks the drills."""
    client = _AreaRcon(resources="80,80")

    live_base.find_clear_area(
        client, "nauvis", (80.0, 80.0), 13.0, 9.0,
        max_radius=0.0, avoid_resources=True, resource_clearance=5.0,
    )

    exact_check = next(iter(client.issued("seen[e.name]")))
    assert "area={{75.0,75.0},{98.0,94.0}}" in exact_check


def test_clear_area_rejects_resources_found_only_inside_the_apron() -> None:
    client = _AreaRcon(resources="75,75")  # apron-only: outside the 80..93 footprint

    assert live_base.find_clear_area(
        client, "nauvis", (80.0, 80.0), 13.0, 9.0,
        max_radius=0.0, avoid_resources=True, resource_clearance=5.0,
    ) is None


def test_clear_area_keeps_land_whose_patch_is_too_depleted_to_reserve() -> None:
    """Ore alone does not reserve land -- only ore still worth mining does."""
    client = _AreaRcon(
        resources="75,75",
        patch_amount=resource_patches.MINIMUM_NEW_PATCH_RESOURCE - 1,
    )

    assert live_base.find_clear_area(
        client, "nauvis", (80.0, 80.0), 13.0, 9.0,
        max_radius=0.0, avoid_resources=True, resource_clearance=5.0,
    ) == (80.0, 80.0)


def test_clear_area_skips_the_patch_probe_for_ore_free_candidates() -> None:
    """The expensive per-candidate patch flood must not run where the region
    scan already proved there is no resource at all."""
    client = _AreaRcon(resources="")

    assert live_base.find_clear_area(
        client, "nauvis", (80.0, 80.0), 13.0, 9.0,
        max_radius=0.0, avoid_resources=True, resource_clearance=5.0,
    ) == (80.0, 80.0)
    assert client.issued("seen[e.name]") == []
    assert client.issued("local grid={}") == []


def test_clear_area_scans_each_region_once_regardless_of_candidate_count() -> None:
    """Siting cost must not scale with the number of positions probed."""
    client = _AreaRcon(occupied="80,80")  # forces the first candidates to be rejected

    live_base.find_clear_area(
        client, "nauvis", (80.0, 80.0), 13.0, 9.0,
        max_radius=60.0, avoid_resources=True, resource_clearance=5.0,
    )

    assert len(client.issued("collision_mask='water_tile'")) == 1
    assert len(client.issued("out[#out+1]=math.floor(e.position.x)")) == 1


def test_clear_area_batch_scans_once_for_every_refinery_anchor() -> None:
    client = _AreaRcon()
    anchors = [(80.0, 80.0), (140.0, 80.0), (80.0, 140.0)]

    resolved = live_base.find_clear_areas(
        client, "nauvis", anchors, 13.0, 9.0,
        max_radius=60.0, avoid_resources=True, resource_clearance=5.0,
    )

    assert set(resolved) == set(anchors)
    assert len(client.issued("collision_mask='water_tile'")) == 1
    assert len(client.issued("out[#out+1]=math.floor(e.position.x)")) == 1


class _StateRcon:
    def __init__(self, replies: list[str]) -> None:
        self.replies = iter(replies)
        self.commands: list[str] = []

    def command(self, command: str) -> str:
        self.commands.append(command)
        return next(self.replies)


def _mine_entities(*, pending_drill: bool = False, pending_belt: bool = False):
    entities = [
        ExtractionEntity("drill", (11.5, 18.5), True),
        ExtractionEntity("drill", (14.5, 18.5), not pending_drill),
        ExtractionEntity("chest", (18.5, 20.5), True),
        ExtractionEntity("inserter", (17.5, 20.5), True),
    ]
    entities.extend(
        ExtractionEntity("belt", (x + 0.5, 20.5), not (pending_belt and x == 13))
        for x in range(11, 17)
    )
    return entities


def test_direct_mine_classifier_requires_every_drill_and_belt_built() -> None:
    assert _classify_direct_mine(
        _mine_entities(), (0.0, 0.0)
    ) == ResourceMine((18.5, 20.5), 2, active_ghost_count=0)
    assert _classify_direct_mine(
        _mine_entities(pending_drill=True), (0.0, 0.0)
    ) == ResourceMine(
        (18.5, 20.5), 2, pending=True,
        missing_components=("electric-mining-drill=1",),
        ghost_components=("electric-mining-drill=1",), active_ghost_count=1,
    )
    assert _classify_direct_mine(
        _mine_entities(pending_belt=True), (0.0, 0.0)
    ) == ResourceMine(
        (18.5, 20.5), 2, pending=True,
        missing_components=("transport-belt=1",),
        ghost_components=("transport-belt=1",), active_ghost_count=1,
    )


def test_direct_mine_classifier_reports_absent_belt_as_gap_not_ghost() -> None:
    entities = [
        entity for entity in _mine_entities()
        if entity.kind != "belt" or entity.position != (13.5, 20.5)
    ]

    mine = _classify_direct_mine(entities, (0.0, 0.0))

    assert mine is not None
    assert mine.pending
    assert mine.missing_components == ("transport-belt=1",)
    assert mine.ghost_components == ()
    assert mine.active_ghost_count == 0


def test_direct_mine_classifier_recognizes_side_tapped_output() -> None:
    entities = [
        ExtractionEntity("chest", (7.5, 18.5), True),
        ExtractionEntity("inserter", (7.5, 19.5), True),
        *(ExtractionEntity("belt", (x + 0.5, 20.5), True) for x in range(7, 15)),
        ExtractionEntity("drill", (11.5, 18.5), True),
        ExtractionEntity("drill", (14.5, 18.5), True),
    ]

    assert _classify_direct_mine(entities, (0.0, 0.0)) == ResourceMine(
        (7.5, 18.5), 2, active_ghost_count=0,
        expansion_step=1, row_capacity=12, belt_y=20.5,
    )

def test_direct_mine_classifier_recognizes_belt_only_output() -> None:
    entities = [
        *(ExtractionEntity("drill", (x, 18.5), True) for x in (11.5, 14.5)),
        *(ExtractionEntity("drill", (x, 22.5), True) for x in (11.5, 14.5)),
        *(ExtractionEntity("belt", (x + 0.5, 20.5), True) for x in range(7, 17)),
    ]

    assert _classify_direct_mine(entities, (0.0, 0.0)) == ResourceMine(
        (7.5, 20.5), 2, active_ghost_count=0,
        expansion_step=1, row_capacity=12, belt_y=20.5,
        first_column_x=11.5, haul_head=(16.5, 20.5), growth_direction=-1,
    )


def test_direct_mine_classifier_does_not_adopt_its_downstream_route() -> None:
    entities = [
        *(ExtractionEntity("drill", (x, 18.5), True) for x in (11.5, 14.5)),
        *(ExtractionEntity("drill", (x, 22.5), True) for x in (11.5, 14.5)),
        *(ExtractionEntity("belt", (x + 0.5, 20.5), True) for x in range(7, 25)),
    ]

    mine = _classify_direct_mine(entities, (0.0, 0.0))

    assert mine is not None
    assert mine.haul_head == (16.5, 20.5)


def test_direct_mine_classifier_ignores_disconnected_same_row_belt() -> None:
    entities = [
        *(ExtractionEntity("drill", (x, 18.5), True) for x in (11.5, 14.5)),
        *(ExtractionEntity("belt", (x + 0.5, 20.5), True) for x in range(7, 17)),
        *(ExtractionEntity("belt", (x + 0.5, 20.5), True) for x in range(-288, -260)),
    ]

    mine = _classify_direct_mine(entities, (0.0, 0.0))

    assert mine is not None
    assert mine.output == (7.5, 20.5)
    assert mine.haul_head == (16.5, 20.5)


def test_direct_mine_classifier_marks_belt_only_ghosts_pending() -> None:
    entities = [
        ExtractionEntity("drill", (11.5, 18.5), True),
        ExtractionEntity("drill", (14.5, 18.5), False),
        *(ExtractionEntity("belt", (x + 0.5, 20.5), x != 10) for x in range(7, 17)),
    ]

    assert _classify_direct_mine(entities, (0.0, 0.0)).pending

def test_direct_mine_classifier_fails_closed_on_orphan_drill_ghost() -> None:
    entities = [ExtractionEntity("drill", (11.5, 18.5), False)]

    assert _classify_direct_mine(entities, (0.0, 0.0)) == ResourceMine(
        (15.5, 20.5), 1, pending=True,
        missing_components=("electric-mining-drill=1",),
        ghost_components=("electric-mining-drill=1",), active_ghost_count=1,
    )


def test_extraction_state_reads_force_bonus_and_live_entity_records() -> None:
    raw = ";".join(
        f"{entity.kind},{entity.position[0]},{entity.position[1]},"
        f"{1 if entity.built else 0}"
        for entity in _mine_entities()
    )
    client = _StateRcon(["0.4", raw])

    assert extraction_state.mining_productivity_bonus(client, "player") == 0.4
    assert extraction_state.find_resource_mine(
        client, "nauvis", "player", "iron-ore", (0.0, 0.0)
    ) == ResourceMine((18.5, 20.5), 2, active_ghost_count=0)
    assert "mining_drill_productivity_bonus" in client.commands[0]
    assert "d.mining_target" in client.commands[1]
    assert "ghost_name=='electric-mining-drill'" in client.commands[1]
    assert "table.concat(out,';')" in client.commands[1]


def test_extraction_state_reconciles_pending_direct_mine_records() -> None:
    raw = "drill,11.5,18.5,0"
    client = _StateRcon([raw])

    assert extraction_state.find_resource_mine(
        client, "nauvis", "player", "iron-ore", (0.0, 0.0)
    ) == ResourceMine(
        (15.5, 20.5), 1, pending=True,
        missing_components=("electric-mining-drill=1",),
        ghost_components=("electric-mining-drill=1",), active_ghost_count=1,
    )


def test_starter_drill_is_not_classified_as_a_persistent_mine() -> None:
    client = _StateRcon(["drill,17.5,-2.5,1"])

    mines = extraction_state.find_resource_mines(
        client, "nauvis", "player", "iron-ore", (0.0, 0.0),
        ((17.5, -2.5),),
    )

    assert mines == []


def test_starter_drill_is_not_counted_in_persistent_capacity() -> None:
    client = _StateRcon(["0"])

    assert extraction_state.resource_drill_count(
        client, "nauvis", "player", "iron-ore", ((17.5, -2.5),),
    ) == 0
    lua = client.commands[0]
    assert "math.abs(d.position.x-(17.5))<0.1" in lua
    assert "math.abs(d.position.y-(-2.5))<0.1" in lua


def test_pending_smelter_probe_is_ghost_and_radius_specific() -> None:
    completed = _StateRcon(["0"])
    pending = _StateRcon(["1"])

    assert not extraction_state.pending_plate_smelter(
        completed, "nauvis", "player", "copper-ore", (0.0, 0.0)
    )
    assert extraction_state.pending_plate_smelter(
        pending, "nauvis", "player", "copper-ore", (0.0, 0.0)
    )
    # Completeness is ghost-ness and nothing else. A furnace has no settable
    # recipe -- it auto-selects one from the first ore inserted -- so probing
    # get_recipe() reported every row that had not been fed yet as pending
    # forever, and plan_local_extraction refused to continue before reaching the
    # remediation that would have unstarved it. Asserting the probe is ABSENT is
    # the regression guard against reintroducing that deadlock.
    assert "entity-ghost'" in completed.commands[0]
    assert "get_recipe" not in completed.commands[0]
    # The modular templates lay furnaces out in vertical columns, so the old
    # horizontal row walk never matched a pending modular system and the runner
    # opened a duplicate one. The probe is now row-shape-blind: any furnace
    # ghost within the pending radius of the mine's output counts.
    assert "ghost_name=='electric-furnace'" in completed.commands[0]
    assert str(extraction_state._PENDING_SMELTER_RADIUS) in completed.commands[0]


def test_a_pending_system_defers_the_mission_instead_of_ending_it(monkeypatch) -> None:
    """The 2026-08-21 landfill failure: a pending system was treated as stuck,
    the run ended, and the duplicate it opened died on its own preflight."""
    monkeypatch.setattr(live_base, "available_items", lambda *_args: {})

    def pending(*_args, **_kwargs):
        raise stage_extraction.PendingSystemDeferred(
            "A pending off-ore smelter already exists near (1.0, 2.0); "
            "refusing to submit a duplicate line"
        )

    monkeypatch.setattr(autonomous_builder, "plan_local_extraction", pending)
    with pytest.raises(autonomous_builder.ProductionPrerequisiteDeferred):
        autonomous_builder.build_mining_stage(
            object(), object(), "nauvis", "player", "iron-plate",
            (0.0, 0.0), lambda _message: None,
        )


def test_plan_local_extraction_reports_a_pending_system_as_deferred(monkeypatch) -> None:
    _patch_and_rates(monkeypatch, existing=ResourceMine(
        output=(49.5, -65.5), drill_count=3,
    ))
    monkeypatch.setattr(
        extraction_state, "pending_plate_smelter", lambda *_args: True,
    )
    with pytest.raises(stage_extraction.PendingSystemDeferred):
        plan_local_extraction(
            None, "nauvis", "player", "iron-plate", (0.0, 0.0), 3,
            belt_type="transport-belt", inserter_type="inserter",
        )


def test_expansion_defers_a_pending_mine_instead_of_replanning_its_batch(
    monkeypatch,
) -> None:
    """Mine ghosts submitted beside furnace growth must be resumed, not duplicated."""
    _patch_and_rates(monkeypatch, existing=ResourceMine(
        output=(49.5, -65.5), drill_count=6, pending=True,
        row_capacity=16, belt_y=-65.5, first_column_x=40.5,
        haul_head=(78.5, -65.5), growth_direction=-1,
    ))

    with pytest.raises(
        stage_extraction.PendingSystemDeferred,
        match="refusing to submit a duplicate expansion batch",
    ):
        plan_local_extraction(
            object(), "nauvis", "player", "iron-plate", (0.0, 0.0), 3,
            belt_type="transport-belt", inserter_type="inserter",
            reuse_existing=False,
        )


def test_owned_refinery_origin_resumes_through_pending_ghosts(monkeypatch) -> None:
    _patch_and_rates(monkeypatch, existing=ResourceMine(
        output=(49.5, -65.5), drill_count=3,
    ))
    monkeypatch.setattr(
        extraction_state, "pending_plate_smelter", lambda *_args: True,
    )
    monkeypatch.setattr(
        live_base, "find_clear_area",
        lambda *_args, **_kwargs: pytest.fail("owned site must not be resurveyed"),
    )

    planned = plan_local_extraction(
        None, "nauvis", "player", "iron-plate", (0.0, 0.0), 3,
        belt_type="transport-belt", inserter_type="inserter",
        owned_smelter_origin=(88.0, -100.0),
    )

    assert planned.smelter_origin == (88.0, -100.0)
    assert planned.build_plan is None


def test_default_east_collector_ends_after_the_drill_head() -> None:
    plan, output = direct_mine_plan(
        (40.0, -1.0), 3, belt_type="transport-belt",
        inserter_type="inserter", output_side="east",
    )

    assert output == (49.5, -0.5)
    belt_xs = [
        action["position"]["x"]
        for phase in plan["phases"] for action in phase["actions"]
        if action.get("entity") == "transport-belt"
    ]
    assert max(belt_xs) == output[0]

def _patch_and_rates(monkeypatch, *, existing: ResourceMine | None = None) -> None:
    monkeypatch.setattr(
        extraction_state, "find_resource_mine", lambda *_args: existing,
    )
    monkeypatch.setattr(
        extraction_state, "find_resource_mines",
        lambda *_args: [existing] if existing is not None else [],
    )
    monkeypatch.setattr(
        extraction_state, "resource_drill_count",
        lambda *_args: existing.drill_count * 2 if existing is not None else 0,
    )
    monkeypatch.setattr(
        extraction_state, "mining_productivity_bonus", lambda *_args: 0.0,
    )
    monkeypatch.setattr(
        extraction_state, "pending_plate_smelter", lambda *_args: False,
    )
    monkeypatch.setattr(live_base, "area_clear", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(
        live_base, "drill_footprints_have_resource", lambda *_args: True,
    )
    monkeypatch.setattr(
        resource_patches, "patch_for_extraction",
        lambda *_args, **_kwargs: resource_patches.ResourcePatch(
            (5.0, 5.0), (0.0, 0.0), (40.0, 30.0), 500_000,
        ),
    )
    if existing is not None:
        monkeypatch.setattr(
            "orchestrator.stage_extraction.adjacent_mine_row_state",
            lambda *_args: "complete",
        )


def test_coal_direct_belt_endpoint_is_not_checked_as_a_logistic_chest(monkeypatch) -> None:
    from orchestrator import stage_chemical

    captured = {}
    monkeypatch.setattr(stage_chemical, "retire_depleted_mines", lambda *_a, **_k: 0)
    monkeypatch.setattr(stage_chemical.extraction_state, "find_resource_mine", lambda *_a: None)
    monkeypatch.setattr(
        stage_chemical.resource_patches, "nearest_viable_patch",
        lambda *_a, **_k: resource_patches.ResourcePatch((10, 10), (0, 0), (20, 20), 500_000),
    )
    monkeypatch.setattr(
        stage_chemical, "_coal_compatible_mining_origins", lambda *_a: [(10, 10)],
    )
    monkeypatch.setattr(stage_chemical, "choose_mining_origin", lambda *_a, **_k: ((10, 10), 2))
    monkeypatch.setattr(stage_chemical, "direct_mine_plan", lambda *_a, **_k: ({"phases": []}, (7.5, 12.5)))
    monkeypatch.setattr(stage_chemical, "strip_local_power", lambda plan, **_k: plan)
    monkeypatch.setattr(stage_chemical, "_publish_output_chest", lambda _plan: None)
    monkeypatch.setattr(stage_chemical, "_submit", lambda *_a, **_k: None)
    monkeypatch.setattr(
        stage_chemical, "existing_mine_service_geometry",
        lambda *_a, **_k: ((0, 0), ((-1, -1), (1, 1)), (0, 0), []),
    )
    service_stage = lambda *_a, **kwargs: captured.update(kwargs)

    stage_chemical.ensure_coal_mine(object(), object(), "nauvis", "player", (0, 0), service_stage, lambda _m: None)
    assert captured["logistic_chest_positions"] == []


def test_oil_district_ignores_a_remote_existing_coal_mine(monkeypatch) -> None:
    from orchestrator import stage_chemical

    messages = []
    remote = extraction_state.ResourceMine((24.5, -49.5), 2)
    monkeypatch.setattr(stage_chemical, "retire_depleted_mines", lambda *_a, **_k: 0)
    monkeypatch.setattr(
        stage_chemical.extraction_state, "find_resource_mine", lambda *_a: remote,
    )
    monkeypatch.setattr(
        stage_chemical.resource_patches, "nearest_viable_patch",
        lambda *_a, **_k: resource_patches.ResourcePatch(
            (-340.0, 20.0), (-350.0, 10.0), (-330.0, 30.0), 500_000,
        ),
    )
    monkeypatch.setattr(
        stage_chemical, "_coal_compatible_mining_origins",
        lambda *_a: [(-345.0, 15.0)],
    )
    monkeypatch.setattr(
        stage_chemical, "choose_mining_origin",
        lambda *_a, **_k: ((-345.0, 15.0), 2),
    )
    monkeypatch.setattr(
        stage_chemical, "direct_mine_plan",
        lambda *_a, **_k: ({"phases": []}, (-350.5, 15.5)),
    )
    monkeypatch.setattr(stage_chemical, "strip_local_power", lambda plan, **_k: plan)
    monkeypatch.setattr(stage_chemical, "_publish_output_chest", lambda _plan: None)
    monkeypatch.setattr(stage_chemical, "_submit", lambda *_a, **_k: None)
    monkeypatch.setattr(
        stage_chemical, "existing_mine_service_geometry",
        lambda *_a, **_k: ((0, 0), ((-1, -1), (1, 1)), (0, 0), []),
    )

    result = stage_chemical.ensure_coal_mine(
        object(), object(), "nauvis", "player", (-237.0, -91.0),
        lambda *_a, **_k: None, messages.append,
        prefer_nearest_patch=True,
    )

    assert result is None
    assert any("versus" in message for message in messages)

def test_pending_existing_coal_mine_is_a_construction_wait_not_a_stuck_run(
    monkeypatch,
) -> None:
    from orchestrator import stage_chemical
    from orchestrator.stage_services import StuckError
    from orchestrator.work_state import WorkStateSignal

    messages = []
    pending = extraction_state.ResourceMine((24.5, -49.5), 2, pending=True)
    monkeypatch.setattr(stage_chemical, "retire_depleted_mines", lambda *_a, **_k: 0)
    monkeypatch.setattr(
        stage_chemical.extraction_state, "find_resource_mine", lambda *_a: pending,
    )
    monkeypatch.setattr(
        stage_chemical, "_submit",
        lambda *_a, **_k: pytest.fail("a pending coal mine must not be duplicated"),
    )
    monkeypatch.setattr(
        stage_chemical.live_base, "ghost_blockages",
        lambda *_a, **_k: [{"reason": "out_of_construction_range"}] * 3
        + [{"reason": "missing_material:transport-belt:1:0"}],
    )

    with pytest.raises(WorkStateSignal) as raised:
        stage_chemical.ensure_coal_mine(
            object(), object(), "nauvis", "player", (-237.0, -91.0),
            lambda *_a, **_k: None, messages.append,
        )

    assert not isinstance(raised.value, StuckError)
    assert raised.value.state == "constructing"
    assert raised.value.code == "pending_system_construction"
    assert raised.value.classification == "intended_difficulty"
    assert "refusing to duplicate" in str(raised.value)
    assert any("still constructing" in message for message in messages)
    # The wait names why the mine's ghosts are not reviving.
    assert any("out_of_construction_range=3" in message for message in messages)


def test_incomplete_coal_mine_without_component_ghosts_fails_with_observed_gap(
    monkeypatch,
) -> None:
    from orchestrator import stage_chemical
    from orchestrator.work_state import WorkStateSignal
    from types import SimpleNamespace

    messages = []
    pending = SimpleNamespace(
        output=(24.5, -49.5), drill_count=1, pending=True, expansion_step=1,
        missing_components=("electric-mining-drill=1", "transport-belt=2"),
        ghost_components=(),
    )
    monkeypatch.setattr(stage_chemical, "retire_depleted_mines", lambda *_a: 0)
    monkeypatch.setattr(
        stage_chemical.extraction_state, "find_resource_mine", lambda *_a: pending,
    )
    monkeypatch.setattr(stage_chemical.live_base, "ghost_blockages", lambda *_a, **_k: [])
    monkeypatch.setattr(
        stage_chemical, "_submit",
        lambda *_a, **_k: pytest.fail("an unowned structural gap must not be duplicated"),
    )

    with pytest.raises(WorkStateSignal) as raised:
        stage_chemical.ensure_coal_mine(
            object(), object(), "nauvis", "player", (-237.0, -91.0),
            lambda *_a, **_k: None, messages.append,
        )

    assert raised.value.state == "failed"
    assert raised.value.code == "incomplete_system_missing_ghosts"
    assert raised.value.classification == "bug"
    assert raised.value.details["missing_components"] == [
        "electric-mining-drill=1", "transport-belt=2",
    ]
    assert raised.value.details["coverage_status"] == "unknown"
    assert raised.value.details["material_status"] == "unknown"
    assert any("no active component ghosts" in message for message in messages)



def test_planner_translates_checked_bounds_to_the_exact_line_origin(
    monkeypatch,
) -> None:
    _patch_and_rates(monkeypatch)
    batch_calls: list[tuple] = []
    messages: list[str] = []
    monkeypatch.setattr(live_base, "find_clear_area", lambda *_a, **_k: (0.0, 0.0))

    def find_clear_areas(*args, **kwargs):
        batch_calls.append((args, kwargs))
        return {anchor: (80.0, 80.0) for anchor in args[2]}

    monkeypatch.setattr(live_base, "find_clear_areas", find_clear_areas)
    monkeypatch.setattr(
        "orchestrator.stage_extraction.choose_mining_origin",
        lambda *_args: ((10.0, 20.0), 2),
    )

    planned = plan_local_extraction(
        object(), "nauvis", "player", "iron-plate", (0.0, 0.0), 2,
        belt_type="fast-transport-belt", inserter_type="fast-inserter",
        observe=messages.append,
    )

    assert planned.smelter_origin == (81.0, 80.0)
    assert "SURVEY START: iron-plate new_mine_site" in messages
    assert any(
        message.startswith("SURVEY END: iron-plate new_mine_site elapsed=")
        for message in messages
    )
    assert batch_calls[0][1] == {
        "max_radius": 60.0,
        "avoid_resources": True,
        "resource_clearance": 5.0,
    }
    assert batch_calls[0][0][3:5] == (54.0, 25.0)
    layout = generate_managed_refinery_plan(
        "iron-plate", 48, origin_x=planned.smelter_origin[0],
        origin_y=planned.smelter_origin[1],
    )
    for action in actions(layout):
        size = ENTITY_FOOTPRINTS.get(action["entity"], 1)
        x, y = action["position"]["x"], action["position"]["y"]
        assert 80.0 <= x - size / 2 and x + size / 2 <= 134.0
        assert 80.0 <= y - size / 2 and y + size / 2 <= 105.0


def test_foundation_plans_six_drills_beside_but_not_from_the_starter(
    monkeypatch,
) -> None:
    _patch_and_rates(monkeypatch)
    observed: dict[str, tuple[tuple[float, float], ...]] = {}

    def mines(*args):
        observed["mine_exclusions"] = args[5]
        return []

    def count(*args):
        observed["count_exclusions"] = args[4]
        return 0

    monkeypatch.setattr(extraction_state, "find_resource_mines", mines)
    monkeypatch.setattr(extraction_state, "resource_drill_count", count)
    monkeypatch.setattr(live_base, "find_clear_area", lambda *_a, **_k: (80.0, 80.0))
    monkeypatch.setattr(live_base, "find_clear_areas", _clear_areas_at((80.0, 80.0)))
    monkeypatch.setattr(
        "orchestrator.stage_extraction.choose_mining_origin",
        lambda *_args: ((10.0, 20.0), 3),
    )

    planned = plan_local_extraction(
        object(), "nauvis", "player", "iron-plate", (0.0, 0.0), 3,
        belt_type="transport-belt", inserter_type="inserter",
        excluded_drill_positions=((17.5, -2.5),),
    )

    assert planned.drill_count == 6
    assert planned.build_plan is not None
    assert observed == {
        "mine_exclusions": ((17.5, -2.5),),
        "count_exclusions": ((17.5, -2.5),),
    }


def test_planner_reuses_existing_direct_mine_on_retry(monkeypatch) -> None:
    _patch_and_rates(monkeypatch, existing=ResourceMine((18.5, 20.5), 2))
    monkeypatch.setattr(live_base, "find_clear_areas", _clear_areas_at((80.0, 80.0)))

    planned = plan_local_extraction(
        object(), "nauvis", "player", "iron-plate", (0.0, 0.0), 2,
        belt_type="fast-transport-belt", inserter_type="fast-inserter",
    )

    assert planned.build_plan is None
    assert planned.mine_origin is None
    assert planned.ore_output == (18.5, 20.5)


@pytest.mark.parametrize("belt_type", ["transport-belt", "fast-transport-belt"])
def test_longitudinal_expansion_preserves_selected_belt_tier(monkeypatch, belt_type) -> None:
    # The opening collector is already paved through the next drill module.
    # Expansion must reconcile that tier instead of ghosting fast over yellow.
    mine = ResourceMine(
        output=(36.5, -11.5), drill_count=3, row_capacity=6,
        belt_y=-11.5, first_column_x=49.5, haul_head=(61.5, -11.5),
        growth_direction=-1,
    )
    _patch_and_rates(monkeypatch, existing=mine)
    monkeypatch.setattr(live_base, "find_clear_areas", _clear_areas_at((80.0, 80.0)))
    monkeypatch.setattr(live_base, "drill_siting_conflicts", lambda *_a: [])

    def survey_collector(_client, _surface, _force, positions, **settings):
        assert settings == {"belt_type": belt_type, "direction": "east"}
        assert set(positions) == {(x + 0.5, -11.5) for x in range(40, 49)}
        return frozenset()

    monkeypatch.setattr(live_base, "blocked_collector_belt_tiles", survey_collector)

    planned = plan_local_extraction(
        object(), "nauvis", "player", "iron-plate", (0.0, 0.0), 12,
        belt_type=belt_type, inserter_type="inserter", reuse_existing=False,
    )
    belts = [a for a in actions(planned.build_plan) if a["entity"].endswith("transport-belt")]
    assert len(belts) == 9
    assert {a["entity"] for a in belts} == {belt_type}
    assert next(a for a in belts if a["position"] == {"x": 46.5, "y": -11.5})["entity"] == belt_type


def test_full_straight_corridor_uses_parallel_splitter_band(monkeypatch) -> None:
    mine = ResourceMine(
        output=(36.5, -1.5), drill_count=3, row_capacity=3,
        belt_y=-1.5, first_column_x=46.5, haul_head=(78.5, -1.5),
        growth_direction=-1,
    )
    _patch_and_rates(monkeypatch, existing=mine)
    monkeypatch.setattr(
        resource_patches, "patch_for_extraction",
        lambda *_a, **_k: resource_patches.ResourcePatch(
            (50.0, 5.0), (0.0, -20.0), (60.0, 30.0), 500_000,
        ),
    )
    monkeypatch.setattr(live_base, "find_clear_areas", _clear_areas_at((80.0, 80.0)))
    monkeypatch.setattr(live_base, "drill_siting_conflicts", lambda *_a: [])

    planned = plan_local_extraction(
        object(), "nauvis", "player", "iron-plate", (0.0, 0.0), 3,
        belt_type="fast-transport-belt", inserter_type="fast-inserter",
        reuse_existing=False,
    )

    assert planned.expansion_positions == (
        (46.5, 4.5), (46.5, 8.5),
        (49.5, 4.5), (49.5, 8.5),
        (52.5, 4.5), (52.5, 8.5),
    )
    assert planned.ore_output == (78.5, -1.5)
    assert {phase["name"] for phase in planned.build_plan["phases"]} == {
        "parallel_mine_power", "parallel_mine_row",
    }


def test_planner_resumes_matching_mine_ghosts_instead_of_duplicating(
    monkeypatch,
) -> None:
    pending = ResourceMine((18.5, 20.5), 2, pending=True)
    _patch_and_rates(monkeypatch, existing=pending)
    monkeypatch.setattr(
        "orchestrator.stage_extraction.adjacent_mine_row_state",
        lambda *_args: "partial",
    )
    monkeypatch.setattr(live_base, "find_clear_areas", _clear_areas_at((80.0, 80.0)))

    planned = plan_local_extraction(
        object(), "nauvis", "player", "iron-plate", (0.0, 0.0), 2,
        belt_type="fast-transport-belt", inserter_type="fast-inserter",
    )

    assert planned.build_plan is None
    assert planned.ore_output == pending.output
    assert planned.drill_count == 4


def test_planner_services_non_pending_partial_mine_row(monkeypatch) -> None:
    existing = ResourceMine((18.5, 20.5), 2, pending=False)
    _patch_and_rates(monkeypatch, existing=existing)
    monkeypatch.setattr(
        "orchestrator.stage_extraction.adjacent_mine_row_state",
        lambda *_args: "partial",
    )
    monkeypatch.setattr(live_base, "find_clear_areas", _clear_areas_at((80.0, 80.0)))

    planned = plan_local_extraction(
        object(), "nauvis", "player", "iron-plate", (0.0, 0.0), 2,
        belt_type="fast-transport-belt", inserter_type="fast-inserter",
    )

    assert planned.drill_count == 2
    assert planned.ore_output == existing.output

def test_planner_refuses_duplicate_pending_smelter(monkeypatch) -> None:
    existing = ResourceMine((18.5, 20.5), 2)
    _patch_and_rates(monkeypatch, existing=existing)
    monkeypatch.setattr(
        extraction_state, "pending_plate_smelter", lambda *_args: True,
    )
    monkeypatch.setattr(
        live_base, "nearest_resource",
        lambda *_args: pytest.fail("pending smelter must stop before site search"),
    )

    with pytest.raises(
        stage_extraction.PendingSystemDeferred, match="pending off-ore smelter",
    ):
        plan_local_extraction(
            object(), "nauvis", "player", "iron-plate", (0.0, 0.0), 2,
            belt_type="fast-transport-belt", inserter_type="fast-inserter",
        )

def test_planner_fails_closed_beyond_local_mode_link_limit(monkeypatch) -> None:
    _patch_and_rates(monkeypatch, existing=ResourceMine((18.5, 20.5), 2))
    monkeypatch.setattr(
        live_base, "find_clear_areas", _clear_areas_at((1000.0, 1000.0)),
    )

    def blocked_route(_source, _destination, _budget):
        return LocalExtractionRouteAssessment(
            legal=False, reason="no legal route around the occupied district",
        )

    with pytest.raises(ValueError, match="occupied district"):
        plan_local_extraction(
            object(), "nauvis", "player", "iron-plate", (0.0, 0.0), 2,
            belt_type="fast-transport-belt", inserter_type="fast-inserter",
            route_preflight=blocked_route,
        )
    assert LOCAL_MODE_MAX_LINK_TILES > 300


def test_a_legal_route_over_300_tiles_is_accepted_within_budget(monkeypatch) -> None:
    _patch_and_rates(monkeypatch, existing=ResourceMine((18.5, 20.5), 2))
    monkeypatch.setattr(
        live_base, "find_clear_areas", _clear_areas_at((1000.0, 1000.0)),
    )
    budget = LocalExtractionRouteBudget(
        max_route_tiles=640, max_actions=2_048, max_material_items=4_096,
    )

    def legal_long_route(_source, _destination, _budget):
        return LocalExtractionRouteAssessment(
            legal=True, route_tiles=401, action_count=450,
            material_bill={"transport-belt": 401, "inserter": 2},
        )

    planned = plan_local_extraction(
        object(), "nauvis", "player", "iron-plate", (0.0, 0.0), 2,
        belt_type="fast-transport-belt", inserter_type="fast-inserter",
        route_budget=budget, route_preflight=legal_long_route,
    )

    assert planned.smelter_origin == (1001.0, 1000.0)


@pytest.mark.parametrize(
    ("assessment", "message"),
    [
        (
            LocalExtractionRouteAssessment(
                legal=True, route_tiles=641, action_count=10,
            ),
            "route needs 641 tiles",
        ),
        (
            LocalExtractionRouteAssessment(
                legal=True, route_tiles=20, action_count=2_049,
            ),
            "route needs 2049 actions",
        ),
        (
            LocalExtractionRouteAssessment(
                legal=True, route_tiles=20, action_count=10,
                material_bill={"transport-belt": 4_097},
            ),
            "route needs 4097 material items",
        ),
    ],
)
def test_exhausted_route_budget_rejects_before_site_selection(
    monkeypatch, assessment, message,
) -> None:
    _patch_and_rates(monkeypatch)
    monkeypatch.setattr(
        live_base, "find_clear_area", lambda *_a, **_k: (0.0, 0.0),
    )
    monkeypatch.setattr(
        live_base, "find_clear_areas", _clear_areas_at((80.0, 80.0)),
    )

    def exhausted_route(_source, _destination, _budget):
        return assessment

    with pytest.raises(ValueError, match=message):
        plan_local_extraction(
            object(), "nauvis", "player", "iron-plate", (0.0, 0.0), 2,
            belt_type="fast-transport-belt", inserter_type="fast-inserter",
            route_preflight=exhausted_route,
        )


def test_real_builder_submits_ore_then_calls_modular_refinery(
    monkeypatch,
) -> None:
    submitted: list[dict] = []
    conversion: dict = {}
    monkeypatch.setattr(live_base, "available_items", lambda *_args: {})
    mine_plan, ore_output = direct_mine_plan(
        (10.0, 20.0), 2,
        belt_type="fast-transport-belt", inserter_type="fast-inserter",
    )
    planned = LocalExtractionPlan(
        ore="iron-ore", mine_origin=(10.0, 20.0), drill_count=2,
        furnace_count=2, mining_productivity_bonus=0.0,
        smelter_origin=(85.0, 82.0), ore_output=ore_output,
        build_plan=mine_plan,
    )
    monkeypatch.setattr(
        autonomous_builder, "plan_local_extraction", lambda *_a, **_k: planned,
    )
    monkeypatch.setattr(
        autonomous_builder, "_submit",
        lambda _client, _bridge, _surface, plan, _name, _emit, **_k: submitted.append(plan),
    )
    monkeypatch.setattr(autonomous_builder, "bring_stage_up", lambda *_a, **_k: None)
    monkeypatch.setattr(autonomous_builder, "_diagnose_machines", lambda *_a, **_k: [])
    monkeypatch.setattr(
        autonomous_builder, "_ensure_power_anchor_on_generated_network",
        lambda *_a, **_k: None,
    )

    def build_modular(*args, **_kwargs):
        conversion["recipe"] = args[4]
        conversion["extraction"] = args[5]
        conversion["ore_output"] = args[6]
        return (120.5, 90.5)

    monkeypatch.setattr(
        autonomous_builder, "_build_initial_plate_smelter", build_modular,
    )

    output = autonomous_builder.build_mining_stage(
        object(), object(), "nauvis", "player", "iron-plate",
        (0.0, 0.0), lambda _message: None,
    )

    assert output == (120.5, 90.5)
    assert len(submitted) == 1
    assert "electric-furnace" not in _entities(submitted[0])
    assert "passive-provider-chest" not in _entities(submitted[0])
    assert conversion == {
        "recipe": "iron-plate", "extraction": planned,
        "ore_output": (7.5, 20.5),
    }


def test_new_mine_relocates_poles_off_collector_before_submission(
    monkeypatch,
) -> None:
    calls = []
    mine_plan, ore_output = direct_mine_plan(
        (10.0, 20.0), 3,
        belt_type="fast-transport-belt", inserter_type="fast-inserter",
    )
    extraction = LocalExtractionPlan(
        ore="iron-ore", mine_origin=(10.0, 20.0), drill_count=6,
        furnace_count=6, mining_productivity_bonus=0.0,
        smelter_origin=(85.0, 82.0), ore_output=ore_output,
        build_plan=mine_plan,
    )
    client = type("Client", (), {"command": lambda *_a: ""})()
    monkeypatch.setattr(autonomous_builder.live_base, "occupied_tile_owners", lambda *_: {})
    monkeypatch.setattr(
        autonomous_builder, "relocate_blocking_poles",
        lambda *_a: calls.append("relocate") or 1,
    )
    monkeypatch.setattr(
        autonomous_builder, "_submit",
        lambda *_a, **_k: calls.append("submit"),
    )
    monkeypatch.setattr(autonomous_builder, "bring_stage_up", lambda *_a, **_k: None)
    monkeypatch.setattr(autonomous_builder, "_diagnose_machines", lambda *_a, **_k: [])
    monkeypatch.setattr(
        autonomous_builder, "_ensure_power_anchor_on_generated_network",
        lambda *_a, **_k: None,
    )

    autonomous_builder._place_new_mine(
        client, object(), "nauvis", "player", extraction, lambda _message: None,
    )

    assert calls[0] == "relocate"
    assert calls[-1] == "submit"


def test_over_limit_route_rejects_before_smelter_submission(monkeypatch) -> None:
    submitted = []
    monkeypatch.setattr(
        autonomous_builder, "preflight_ingredient_transport",
        lambda *_a, **_k: (_ for _ in ()).throw(
            ValueError("CityPlanner rail handoff is required")
        ),
    )
    monkeypatch.setattr(
        autonomous_builder, "_submit", lambda *_args: submitted.append(_args[3]),
    )
    # The stage reads the base's stock to pick an inserter tier it can actually
    # build; this test drives it with a bare object for a client.
    monkeypatch.setattr(live_base, "available_items", lambda *_a, **_k: {})

    with pytest.raises(ValueError, match="CityPlanner rail handoff"):
        autonomous_builder.build_conversion_stage(
            object(), object(), "nauvis", "player", "iron-plate",
            {"iron-ore": (18.5, 20.5)}, (0.0, 0.0), lambda _message: None,
            placement_origin=(85.0, 82.0), machine_count=6,
            max_belt_route_tiles=300,
        )
    assert submitted == []


def test_find_line_includes_configured_machine_ghosts() -> None:
    client = _StateRcon(["2 0 86.5:85.5,89.5:85.5"])

    line = live_base.find_line(
        client, "nauvis", "player", "iron-plate", "electric-furnace"
    )

    assert line is not None and line.machine_count == 2 and line.working_count == 0
    assert "local wanted={'electric-furnace'}" in client.commands[0]
    assert "g.ghost_name==name" in client.commands[0]


def test_find_line_parses_a_proven_machine_with_no_reported_position() -> None:
    client = _StateRcon(["1 0 0"])

    line = live_base.find_line(
        client, "nauvis", "player", "iron-plate", "electric-furnace"
    )

    assert line is not None
    assert line.machine_count == 1
    assert line.working_count == 0
    assert line.produced_count == 0
    assert line.machine_positions == ()


def test_intake_candidates_treat_ghost_corridor_belts_as_row_ends() -> None:
    """Live run of 2026-08-24 06:30: prebuilt ghost belts extended the mine
    row past its built head, so every side of the built end was occupied and
    the temporary smelter's intake had nowhere to go. The end scan must see
    ghost belts so the intake anchors past the corridor."""
    client = _StateRcon([""])

    live_base.intake_candidate_tiles(client, "nauvis", (89.5, -39.5))

    lua = client.commands[0]
    assert "type='entity-ghost'" in lua
    assert "string.sub(gn,-14)=='transport-belt'" in lua
    # Factorio 2.x directions are 16-valued: east=4, west=12 (matching the
    # drill drop-offset tables). Eastbound rows jam at their east end.
    assert "if minx_dir==4 then emit_end(maxx) " in lua
    assert "elseif minx_dir==12 then emit_end(minx) " in lua


def test_pending_smelter_is_repaired_instead_of_duplicate_mining(monkeypatch) -> None:
    existing = live_base.LineState(
        recipe="iron-plate", machine_count=2, working_count=0,
        output_position=(89.5, 85.5),
        machine_positions=((86.5, 85.5), (89.5, 85.5)),
    )
    monkeypatch.setattr(live_base, "find_line", lambda *_a: existing)
    monkeypatch.setattr(live_base, "nearest_container", lambda *_a, **_k: None)
    monkeypatch.setattr(live_base, "nearest_pole_on_other_network", lambda *_a: None)
    monkeypatch.setattr(live_base, "entity_statuses", lambda *_a: {})
    # Promotion now weighs the OUTSTANDING requirement against what the built
    # cells can clear, so the survey reads stock.
    monkeypatch.setattr(live_base, "available_items", lambda *_a, **_k: {})
    monkeypatch.setattr(autonomous_builder, "bring_stage_up", lambda *_a, **_k: None)
    monkeypatch.setattr(
        autonomous_builder, "build_mining_stage",
        lambda *_a, **_k: pytest.fail("pending smelter must not duplicate mining"),
    )

    assert autonomous_builder.ensure_produced(
        object(), object(), "nauvis", "player", "iron-plate",
        (0.0, 0.0), lambda _message: None,
    ) is None

def test_real_builder_does_not_resubmit_a_reconciled_mine(monkeypatch) -> None:
    serviced = []
    monkeypatch.setattr(live_base, "available_items", lambda *_args: {})
    planned = LocalExtractionPlan(
        ore="iron-ore", mine_origin=None, drill_count=2, furnace_count=2,
        mining_productivity_bonus=0.0, smelter_origin=(85.0, 82.0),
        ore_output=(18.5, 20.5), build_plan=None,
    )
    monkeypatch.setattr(
        autonomous_builder, "plan_local_extraction", lambda *_a, **_k: planned,
    )
    monkeypatch.setattr(
        autonomous_builder, "_submit",
        lambda *_a, **_k: pytest.fail("reconciled mine must not be resubmitted"),
    )
    monkeypatch.setattr(
        autonomous_builder, "_build_initial_plate_smelter",
        lambda *_a, **_k: (1.0, 2.0),
    )
    monkeypatch.setattr(
        autonomous_builder, "bring_stage_up",
        lambda *_a, **_k: serviced.append((_a[4], _a[7], tuple(_a[8]))),
    )

    assert autonomous_builder.build_mining_stage(
        object(), object(), "nauvis", "player", "iron-plate",
        (0.0, 0.0), lambda _message: None,
    ) == (1.0, 2.0)
    assert serviced == [(
        "existing mine for iron-ore", (13.0, 15.0),
        ((14.5, 18.5), (11.5, 18.5), (14.5, 22.5), (11.5, 22.5)),
    )]


def test_direct_belt_endpoint_is_not_checked_as_a_logistic_chest(monkeypatch) -> None:
    """A reconciled mine's belt endpoint must not create a fake coverage fault."""
    class _Client:
        def command(self, _text: str) -> str:
            return ""

    extraction = LocalExtractionPlan(
        ore="stone", mine_origin=None, drill_count=2, furnace_count=2,
        mining_productivity_bonus=0.0, smelter_origin=(3.0, -91.0),
        ore_output=(49.5, -65.5), build_plan=None,
        row_drill_count=2, expansion_step=-1, shared_belt_y=-65.5,
    )
    captured: dict = {}
    monkeypatch.setattr(
        live_base, "entity_at",
        lambda *_args, **_kwargs: {"name": "transport-belt", "type": "transport-belt"},
    )
    monkeypatch.setattr(
        autonomous_builder, "bring_stage_up",
        lambda *_args, **kwargs: captured.update(kwargs),
    )

    autonomous_builder._service_legacy_mine(
        _Client(), object(), "nauvis", "player", extraction, extraction.ore_output,
        lambda _message: None,
    )

    assert captured["logistic_chest_positions"] == []


def test_choose_mining_origin_probing_is_bounded(monkeypatch) -> None:
    """Live run 28 (2026-08-22): a patch saturated by our own drill rows made
    the origin scan probe 2226 staging boxes over ~4 silent RCON minutes
    before dying. Exhaustion must surface after a bounded budget."""
    probes = 0

    def never_clear(*_args):
        nonlocal probes
        probes += 1
        return False

    picked = stage_extraction.choose_mining_origin(
        (12.5, -1.5), (17.5, -26.5), (47.5, 23.5), 4,
        never_clear, lambda _centres: True,
    )

    assert picked is None
    assert probes <= 301


def test_choose_mining_origin_honors_bulk_resource_prefilter() -> None:
    clear_calls: list[tuple] = []

    def clear(minimum, maximum):
        clear_calls.append((minimum, maximum))
        return True

    picked = stage_extraction.choose_mining_origin(
        (0.0, 0.0), (-1.0, -1.0), (6.0, 2.0), 2,
        clear, lambda _centres: True,
        allowed_origins={(0.0, 0.0)},
    )

    assert picked == ((0.0, 0.0), 2)
    assert len(clear_calls) == 1


def test_reserve_search_has_one_global_candidate_budget() -> None:
    """Reserve fallback must not restart the same 300 live probes for every
    smaller reserve size, as the reduced-v1 copper siting run did."""
    probes = 0

    def never_clear(*_args):
        nonlocal probes
        probes += 1
        return False

    picked = stage_extraction.choose_mining_origin_with_reserve(
        (12.5, -1.5), (17.5, -26.5), (47.5, 23.5), 3, 12,
        never_clear, lambda _centres: True,
    )

    assert picked is None
    assert probes == 300


def test_collector_survey_contains_every_placement_across_the_reserved_strip():
    from planners.plan_validation import actions, entity_footprint_tiles

    # Include negative coordinates, odd/even substation centres, partial
    # modules and starts shifted east within a surveyed growth corridor.
    for x, y in ((112, -38), (-17, 7), (0, 0), (1, -1)):
        for columns in range(1, 9):
            for spare in (0, 1, 3):
                low, high = stage_extraction._mining_row_box((x, y), columns + spare)
                for side in ("west", "east"):
                    plan, _ = stage_extraction.direct_mine_plan(
                        (x + 3 * spare, y), columns, belt_type="transport-belt",
                        inserter_type="inserter", reserved_pair_columns=spare, output_side=side,
                    )
                    for action in actions(plan):
                        assert all(low[0] <= px < high[0] and low[1] <= py < high[1]
                                   for px, py in entity_footprint_tiles(action)), action


def test_second_collector_rejects_98005_substation_site_over_standing_copper_belt():
    obstacle = frozenset({(113, -44), (114, -44)})
    def clear(low, high):
        return not stage_extraction.box_touches_tiles(obstacle, low, high)

    # Decision 469 chose a single pair whose substation centre was (114,-43).
    chosen = stage_extraction.choose_mining_origin_with_reserve(
        (112, -38), (110, -42), (119, -34), 1, 0, clear, lambda _drills: True,
    )
    assert chosen is not None
    origin, _ = chosen
    assert origin != (112, -38)
    assert clear(*stage_extraction._mining_row_box(origin, 1))


def test_reserve_search_keeps_the_largest_supported_nearest_row() -> None:
    picked = stage_extraction.choose_mining_origin_with_reserve(
        (0.0, 0.0), (-1.0, -1.0), (6.0, 2.0), 2, 2,
        lambda *_a: True,
        # Two opening columns plus one reserve column fit; the second reserve
        # would put the final drill pair beyond this synthetic patch slice.
        lambda centres: len(centres) <= 6,
    )

    assert picked == ((0.0, 0.0), 1)


def test_coal_candidates_are_prefiltered_by_one_bulk_survey(monkeypatch) -> None:
    from orchestrator import stage_chemical

    coal_tiles = {(1, -2), (1, 3)}
    monkeypatch.setattr(
        resource_patches, "resource_tiles",
        lambda *_args, **_kwargs: coal_tiles,
    )

    origins = stage_chemical._coal_compatible_mining_origins(
        object(), "nauvis", (-5.0, -5.0), (5.0, 5.0), (0.0, 0.0),
    )

    assert (0.0, 0.0) in origins
    assert (4.0, 0.0) not in origins


def test_coal_exhaustion_reports_patch_and_candidate_evidence(monkeypatch) -> None:
    from orchestrator import stage_chemical

    monkeypatch.setattr(stage_chemical, "retire_depleted_mines", lambda *_a: 0)
    monkeypatch.setattr(
        stage_chemical.extraction_state, "find_resource_mine", lambda *_a: None,
    )
    monkeypatch.setattr(
        stage_chemical.resource_patches, "nearest_viable_patch",
        lambda *_a, **_k: resource_patches.ResourcePatch(
            (10, 10), (0, 0), (20, 20), 123456,
        ),
    )
    monkeypatch.setattr(
        stage_chemical, "_coal_compatible_mining_origins", lambda *_a: [],
    )

    def forbidden(*_args, **_kwargs):
        raise AssertionError("empty prefilter must not invoke live siting")

    with pytest.raises(stage_chemical.StuckError, match="ore_compatible_candidates=0"):
        stage_chemical.ensure_coal_mine(
            object(), object(), "nauvis", "player", (0, 0),
            forbidden, lambda _message: None,
        )


def test_saturated_patch_defers_instead_of_killing_the_run(monkeypatch) -> None:
    """A patch whose strips are all owned by standing infrastructure is
    geography, not a bug: the fast-belt capacity gate must pause on
    PendingSystemDeferred instead of crashing the whole mission."""
    monkeypatch.setattr(live_base, "find_clear_area", lambda *_a, **_k: None)

    with pytest.raises(stage_extraction.PendingSystemDeferred):
        stage_extraction._new_direct_mine(
            object(), "nauvis", "iron-ore", (17.5, 3.5),
            (17.5, -26.5), (47.5, 23.5), 3,
            "fast-transport-belt", "fast-inserter", 40,
        )


def test_new_mine_site_survey_is_cached_until_construction_changes(monkeypatch) -> None:
    calls = []
    client = object()
    stage_extraction.clear_new_mine_cache()
    result = ((10, 20), 6, {"phases": [{"actions": []}]}, (30.5, 20.5))
    monkeypatch.setattr(
        stage_extraction, "_new_direct_mine",
        lambda *_a, **_k: calls.append(True) or result,
    )
    args = (
        client, "nauvis", "iron-ore", (17.5, 3.5),
        (17.5, -26.5), (47.5, 23.5), 3,
        "fast-transport-belt", "fast-inserter", 40,
    )

    first = stage_extraction._cached_new_direct_mine(*args)
    first[2]["surface"] = "mutation-must-not-leak"
    second = stage_extraction._cached_new_direct_mine(*args)

    assert calls == [True]
    assert "surface" not in second[2]
    stage_extraction.invalidate_new_mine_cache(client, "nauvis", "iron-ore")
    stage_extraction._cached_new_direct_mine(*args)
    assert calls == [True, True]


def test_mine_short_of_furnace_appetite_flags_half_fed_stone() -> None:
    """2026-09-03: six stone drills fed three of six furnaces while every
    machine looked healthy, so no starvation rule fired at 50% fed. Ore-rate
    math must name the shortfall; 1:1 metals keep legacy behavior exactly."""
    from orchestrator.stage_extraction import mine_short_of_furnace_appetite

    assert mine_short_of_furnace_appetite("stone-brick", 6, 6, 0.3) is True
    assert mine_short_of_furnace_appetite("stone-brick", 6, 6, 0.0) is True
    assert mine_short_of_furnace_appetite("stone-brick", 12, 6, 0.3) is False
    assert mine_short_of_furnace_appetite("iron-plate", 6, 6, 0.3) is False
    assert mine_short_of_furnace_appetite("copper-plate", 6, 6, 0.0) is False
    assert mine_short_of_furnace_appetite("iron-plate", 0, 6, 0.0) is False


def _mine_stage_harness(monkeypatch, *, ore: str, statuses: dict) -> None:
    """Drive build_mining_stage to its refinery-health check without RCON."""
    from types import SimpleNamespace

    extraction = SimpleNamespace(
        drill_count=6, furnace_count=6, mining_productivity_bonus=0.3,
        smelter_origin=(0.0, 0.0), smelter_reserved_area=None, ore=ore,
        ore_output=(0.0, 0.0), smelter_flow_direction="east",
        smelter_vertical_mirror=False, haul_head=(0.0, 0.0), output=(0.0, 0.0),
        shared_belt_y=0.0, pending=False, first_column_x=None,
        growth_direction=1, expansion_step=0,
    )
    monkeypatch.setattr(autonomous_builder, "_essential_belt_type", lambda *_a: "transport-belt")
    monkeypatch.setattr(autonomous_builder, "_bootstrap_state", lambda *_a: None)
    monkeypatch.setattr(
        autonomous_builder.live_base, "available_items", lambda *_a: {},
    )
    monkeypatch.setattr(
        autonomous_builder, "plan_local_extraction", lambda *_a, **_k: extraction,
    )
    monkeypatch.setattr(
        autonomous_builder.live_base, "find_line",
        lambda *_a: SimpleNamespace(produced_count=5),
    )
    monkeypatch.setattr(
        autonomous_builder, "_refinery_machine_positions",
        lambda *_a: [(float(index), 0.0) for index in range(6)],
    )
    monkeypatch.setattr(
        autonomous_builder.live_base, "entity_statuses", lambda *_a: dict(statuses),
    )
    monkeypatch.setattr(
        autonomous_builder, "_repair_unpowered_existing_mine", lambda *_a: False,
    )
    monkeypatch.setattr(
        autonomous_builder, "_build_initial_plate_smelter", lambda *_a, **_k: None,
    )
    monkeypatch.setattr(
        autonomous_builder, "_submit_mining_plan", lambda *_a, **_k: None,
    )


def test_half_fed_stone_module_expands_its_own_mine(monkeypatch) -> None:
    """2026-09-03: six stone drills fed three of six furnaces indefinitely
    because the starvation rule only fires at a quarter fed. Ore-rate
    adequacy must expand the mine; 1:1 metals at full feed must not."""
    _mine_stage_harness(
        monkeypatch, ore="stone",
        statuses={
            **{(float(index), 0.0): "working" for index in range(3)},
            **{(float(index), 0.0): "no_ingredients" for index in range(3, 6)},
        },
    )

    calls: list[bool] = []

    def _expansion(*_a, **_k):
        calls.append(bool(_k.get("expand", False)))
        raise RuntimeError("expansion requested")

    real_stage = autonomous_builder.build_mining_stage
    monkeypatch.setattr(autonomous_builder, "build_mining_stage", _expansion)

    with __import__("pytest").raises(RuntimeError, match="expansion requested"):
        real_stage(
            object(), object(), "nauvis", "player", "stone-brick",
            (0.0, 0.0), lambda _message: None,
        )

    assert calls == [True]


def test_fully_fed_iron_module_does_not_expand(monkeypatch) -> None:
    """Six drills feeding six iron furnaces is adequate: no expansion."""
    _mine_stage_harness(
        monkeypatch, ore="iron-ore",
        statuses={(float(index), 0.0): "working" for index in range(6)},
    )
    monkeypatch.setattr(
        autonomous_builder, "_cohesive_smelter_target",
        lambda *_a: (None, None),
    )

    autonomous_builder.build_mining_stage(
        object(), object(), "nauvis", "player", "iron-plate",
        (0.0, 0.0), lambda _message: None,
    )


@pytest.mark.parametrize("expand", [False, True])
def test_starter_drills_never_count_toward_the_owned_districts_next_phase(monkeypatch, expand) -> None:
    # Cohort 7: in expand mode the two starter drills were counted with the six-drill mine, so the
    # 12-drill phase asked for 4 and the six-drill prefix cut that to 0 (3,029 iron/stone
    # district_expansion_unbuildable outcomes; both successful extends counted exactly 6 drills).
    from types import SimpleNamespace
    from orchestrator import autonomous_builder as builder

    seen = {}

    class Captured(Exception):
        pass

    def capture(*_args, **kwargs):
        seen.update(kwargs)
        raise Captured

    monkeypatch.setattr(builder, "_independent_mall_ready", lambda *_a: False)
    monkeypatch.setattr(builder, "_essential_belt_type", lambda *_a: "transport-belt")
    monkeypatch.setattr(builder, "_bootstrap_state", lambda _r: SimpleNamespace(
        pioneer_actions=[{"entity": "electric-mining-drill", "position": {"x": 17.5, "y": 1.5}}],
        lifecycle_state="pioneer", replacement_origin=None))
    monkeypatch.setattr(builder.live_base, "available_items", lambda *_a: {})
    monkeypatch.setattr(builder, "plan_local_extraction", capture)
    with pytest.raises(Captured):
        builder.build_mining_stage(object(), object(), "nauvis", "player", "iron-plate", (0, 0),
                                   lambda _m: None, expand=expand)
    assert seen["excluded_drill_positions"] == ((17.5, 1.5),)
