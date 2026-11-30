# Path: tests/test_batch_prefix.py
# Purpose: Prove a reserved mining corridor that has grown into an obstacle yields a shorter batch instead of failing the same way on every later pass.

from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
from orchestrator import live_base, stage_extraction  # noqa: E402
from orchestrator.extraction_capacity import (  # noqa: E402
    owned_parallel_band_orders, parallel_phase_batch_positions,
    phase_batch_positions,
)
from orchestrator.extraction_state import ResourceMine  # noqa: E402
from planners.plan_validation import actions

_CLIENT = object()


def _corridor(pairs: int) -> tuple[tuple[float, float], ...]:
    mine = ResourceMine(
        output=(0.0, 0.0), drill_count=0, row_capacity=pairs, expansion_step=1,
    )
    return phase_batch_positions(mine, pairs * 2)


@pytest.fixture
def survey(monkeypatch):
    """Model the two live probes a corridor check makes."""
    state = {"blocked": set(), "conflicts": set()}

    def area_clear(client, surface, minimum, maximum):
        centre = ((minimum[0] + maximum[0]) / 2, (minimum[1] + maximum[1]) / 2)
        return centre not in state["blocked"]

    def conflicts(client, surface, ore, positions):
        return [(p, "adjacent copper-ore") for p in positions if p in state["conflicts"]]

    monkeypatch.setattr(live_base, "area_clear", area_clear)
    monkeypatch.setattr(live_base, "drill_siting_conflicts", conflicts)
    return state


def _prefix(positions):
    return stage_extraction.buildable_batch_prefix(
        _CLIENT, "nauvis", "iron-ore", positions,
    )


def test_a_clear_corridor_is_returned_whole(survey) -> None:
    positions = _corridor(4)

    assert _prefix(positions) == positions


def test_direct_east_head_grows_away_from_its_haul() -> None:
    mine = ResourceMine(
        output=(12.5, -1.5), drill_count=3, row_capacity=13,
        belt_y=-1.5, first_column_x=16.5, haul_head=(24.5, -1.5),
        growth_direction=-1,
    )

    positions = phase_batch_positions(mine, 6)

    assert positions == (
        (13.5, -3.5), (13.5, 0.5),
        (10.5, -3.5), (10.5, 0.5),
        (7.5, -3.5), (7.5, 0.5),
    )
    assert mine.haul_head not in positions


@pytest.fixture
def stone_extension(survey, monkeypatch):
    state = stage_extraction.extraction_state
    state.clear_growth_limits()
    monkeypatch.setattr(state, "pending_plate_smelter", lambda *_a: False)
    monkeypatch.setattr(state, "mining_productivity_bonus", lambda *_a: 0.0)
    monkeypatch.setattr(
        stage_extraction.resource_patches, "patch_for_extraction",
        lambda *_a, **_k: stage_extraction.resource_patches.ResourcePatch(
            (59.5, -79.5), (45.5, -100.5), (90.5, -60.5), 500_000,
        ),
    )
    monkeypatch.setattr(stage_extraction.demand_siting, "demand_point", lambda *_a: (0, 0))

    def plan(client, first_column_x=59.5, system_drills=6):
        mine = ResourceMine(
            (5.5, -79.5), 3, row_capacity=9, first_column_x=first_column_x,
            haul_head=(first_column_x + 8, -79.5), growth_direction=-1,
        )
        monkeypatch.setattr(state, "find_resource_mines", lambda *_a: [mine])
        monkeypatch.setattr(state, "resource_drill_count", lambda *_a: system_drills)
        return stage_extraction.plan_local_extraction(
            client, "nauvis", "player", "stone-brick", (0, 0), 3,
            belt_type="transport-belt", inserter_type="inserter",
            reuse_existing=False, owned_smelter_origin=(0, -60),
        )

    yield plan
    state.clear_growth_limits()


@pytest.fixture
def collector_survey():
    lua = pytest.importorskip("lupa").LuaRuntime()
    lua.execute("""
        player = {}
        entities = {}
        defines={direction={east=4,west=12},build_check_type={manual=1}}
        local surface={
            find_entities_filtered=function(q)
                local left, right = q.area[1], q.area[2]
                local found = {}
                for _, e in ipairs(entities) do
                    if e[1] < right[1] and e[3] > left[1]
                        and e[2] < right[2] and e[4] > left[2] then
                        found[#found+1] = e
                    end
                end
                return found
            end,
            can_place_entity=function(q)
                return q.position[1] ~= water_x
            end,
        }
        game={surfaces={nauvis=surface},forces={player=player}}
        rcon={print=function(value) reply=value end}
    """)

    class Client:
        calls = 0

        def command(self, text):
            self.calls += 1
            lua.execute(text.removeprefix("/sc "))
            return lua.globals().reply

    def survey_belts(xs, heading, *, ghost=False, belt="transport-belt", y=-79.5, water_x=None):
        world = lua.globals()
        world.water_x = water_x
        world.entities = lua.table_from([{
            1: x - 0.4, 2: y - 0.4, 3: x + 0.4, 4: y + 0.4,
            "position": {"x": x, "y": y},
            "type": "entity-ghost" if ghost else "transport-belt",
            "name": "entity-ghost" if ghost else belt,
            "ghost_name": belt if ghost else None,
            "direction": world.defines.direction[heading],
            "force": world.player,
        } for x in xs], recursive=True)
        return Client()

    return survey_belts


@pytest.mark.lua
@pytest.mark.parametrize("ghost", [False, True])
def test_stone_extension_routes_around_the_foundation_belt(
    stone_extension, collector_survey, ghost,
) -> None:
    # Seed 204101, decision 120 at tick 374206. The earlier foundation
    # acknowledged westbound belts on these exact nine proposed east tiles.
    client = collector_survey([50.5 + offset for offset in range(9)], "west", ghost=ghost)

    with pytest.raises(stage_extraction.DistrictExpansionUnbuildable) as raised:
        stone_extension(client)

    assert raised.value.details["causes"]["straight"] == "corridor_blocked"
    assert raised.value.details["causes"]["second"] == "no_second_site"
    assert client.calls == 1


@pytest.mark.lua
@pytest.mark.parametrize("ghost", [False, True])
def test_stone_extension_can_reuse_the_same_heading(
    stone_extension, collector_survey, ghost,
) -> None:
    xs = [50.5 + offset for offset in range(9)]
    client = collector_survey(xs, "east", ghost=ghost)

    plan = stone_extension(client)

    assert plan.expansion_positions == tuple(
        (x, y) for x in (56.5, 53.5, 50.5) for y in (-81.5, -77.5)
    )
    assert [
        (a["position"]["x"], a["position"]["y"], a["direction"])
        for a in actions(plan.build_plan) if a["entity"] == "transport-belt"
    ] == [(x, -79.5, "east") for x in xs]
    assert client.calls == 1


@pytest.mark.lua
@pytest.mark.parametrize("obstacle", ["opposite belt ghost", "splitter footprint", "water"])
def test_stone_extension_keeps_only_the_contiguous_complete_module(
    stone_extension, collector_survey, obstacle,
) -> None:
    # The conflict is the third belt tile of the fourth column. The first
    # three (eastmost) columns still form a complete six-drill expansion.
    if obstacle == "water":
        client = collector_survey([], "west", water_x=58.5)
    elif obstacle == "splitter footprint":
        client = collector_survey([58.5], "east", ghost=True, belt="splitter", y=-79)
    else:
        client = collector_survey([58.5], "west", ghost=True)

    plan = stone_extension(client, first_column_x=68.5, system_drills=12)

    assert plan.expansion_positions == tuple(
        (x, y) for x in (65.5, 62.5, 59.5) for y in (-81.5, -77.5)
    )
    assert [
        a["position"]["x"] for a in actions(plan.build_plan)
        if a["entity"] == "transport-belt"
    ] == [59.5 + offset for offset in range(9)]


def test_parallel_band_reuses_existing_columns() -> None:
    mine = ResourceMine(
        output=(12.5, -1.5), drill_count=6, row_capacity=16,
        belt_y=-1.5, first_column_x=16.5, haul_head=(24.5, -1.5),
        growth_direction=-1,
    )

    positions = parallel_phase_batch_positions(mine, 6)

    assert positions == (
        (16.5, 4.5), (16.5, 8.5),
        (19.5, 4.5), (19.5, 8.5),
        (22.5, 4.5), (22.5, 8.5),
    )


def test_owned_parallel_band_search_stays_inside_measured_patch() -> None:
    mine = ResourceMine(
        output=(12.5, -1.5), drill_count=6, row_capacity=16,
        belt_y=-1.5, first_column_x=16.5, haul_head=(24.5, -1.5),
        growth_direction=-1,
    )

    assert owned_parallel_band_orders(
        mine, 6, (15.0, -12.0), (24.0, -6.0),
    ) == (-1,)


def test_blocked_parallel_side_uses_the_other_reserved_band(monkeypatch) -> None:
    mine = ResourceMine(
        output=(12.5, -1.5), drill_count=3, row_capacity=3,
        belt_y=-1.5, first_column_x=16.5, haul_head=(24.5, -1.5),
        growth_direction=-1,
    )
    monkeypatch.setattr(
        stage_extraction.extraction_state, "find_resource_mines",
        lambda *_a: [mine],
    )
    monkeypatch.setattr(
        stage_extraction.extraction_state, "pending_plate_smelter",
        lambda *_a: False,
    )
    monkeypatch.setattr(
        stage_extraction.extraction_state, "resource_drill_count",
        lambda *_a: 6,
    )
    monkeypatch.setattr(
        stage_extraction.extraction_state, "mining_productivity_bonus",
        lambda *_a: 0.0,
    )
    patch = stage_extraction.resource_patches.ResourcePatch(
        (20.0, 0.0), (15.0, -12.0), (24.0, 10.0), 500_000,
    )
    monkeypatch.setattr(
        stage_extraction.resource_patches, "patch_for_extraction",
        lambda *_a, **_k: patch,
    )
    surveyed_bands = []

    def buildable(_client, _surface, _ore, positions):
        if not positions:
            return ()
        surveyed_bands.append(positions[0][1])
        return positions if positions[0][1] < 0 else ()

    monkeypatch.setattr(stage_extraction, "buildable_batch_prefix_with_cause", lambda *args: (buildable(*args), "corridor_blocked"))
    monkeypatch.setattr(
        stage_extraction, "_smelter_layout_geometry",
        lambda *_a, **_k: (stage_extraction.Rect(0, 0, 2, 2), (0, 0), (2, 0)),
    )
    monkeypatch.setattr(
        stage_extraction.demand_siting, "demand_point", lambda *_a: (0.0, 0.0),
    )

    plan = stage_extraction.plan_local_extraction(
        object(), "nauvis", "player", "iron-plate", (0.0, 0.0), 3,
        belt_type="fast-transport-belt", inserter_type="inserter",
        reuse_existing=False, owned_smelter_origin=(100.0, 100.0),
    )

    assert surveyed_bands == [4.5, -11.5]
    assert len(plan.expansion_positions) == 6
    assert {y for _x, y in plan.expansion_positions} == {-11.5, -7.5}
    assert plan.build_plan["parallel_merge"]["parallel_belt_y"] == -9.5


def test_a_blocked_column_truncates_the_batch(survey) -> None:
    positions = _corridor(4)
    survey["blocked"].add(positions[4])

    assert _prefix(positions) == positions[:4]


@pytest.mark.parametrize(
    ("count", "expected"),
    [(0, 0), (2, 0), (4, 0), (6, 6), (8, 6), (12, 12)],
)
def test_capacity_phases_keep_only_complete_six_drill_modules(
    count: int, expected: int,
) -> None:
    positions = tuple((float(index), 0.5) for index in range(count))

    assert len(stage_extraction.complete_six_drill_prefix(positions)) == expected


def test_either_half_of_a_column_truncates_it(survey) -> None:
    """Half a column is a drill with no partner and a belt paved past it."""
    positions = _corridor(4)
    survey["blocked"].add(positions[5])

    assert _prefix(positions) == positions[:4]


def test_a_clean_column_past_a_blocked_one_is_not_reached(survey) -> None:
    """The shared belt is paved per column, so a gap severs everything beyond
    it -- taking the clean subset would build drills that feed nothing."""
    positions = _corridor(4)
    survey["blocked"].add(positions[2])

    assert _prefix(positions) == positions[:2]


def test_a_foreign_ore_conflict_truncates_like_an_obstacle(survey) -> None:
    positions = _corridor(3)
    survey["conflicts"].add(positions[2])

    assert _prefix(positions) == positions[:2]


def test_a_corridor_blocked_at_its_first_column_is_finished(survey) -> None:
    """An empty answer is the signal to site a new row rather than to fail."""
    positions = _corridor(3)
    survey["blocked"].add(positions[0])

    assert _prefix(positions) == ()


def test_an_empty_corridor_is_finished(survey) -> None:
    assert _prefix(()) == ()


def test_conflicts_are_surveyed_in_one_call(survey, monkeypatch) -> None:
    """One query for the whole batch; per-column probing was the cost this
    batching removed and truncation must not reintroduce it."""
    calls = []
    inner = live_base.drill_siting_conflicts
    monkeypatch.setattr(
        live_base, "drill_siting_conflicts",
        lambda *a: (calls.append(a[3]), inner(*a))[1],
    )

    _prefix(_corridor(4))

    assert len(calls) == 1
    assert len(calls[0]) == 8


def test_an_exhausted_corridor_never_opens_an_independent_mine(monkeypatch) -> None:
    """A legacy collector cannot take a tail link, so no independent mine opens."""
    mine = ResourceMine(
        output=(0.5, 0.5), drill_count=3, row_capacity=10,
        expansion_step=1, belt_y=0.5,
    )
    monkeypatch.setattr(
        stage_extraction.extraction_state, "find_resource_mines", lambda *_a: [mine],
    )
    monkeypatch.setattr(
        stage_extraction.extraction_state, "pending_plate_smelter", lambda *_a: False,
    )
    monkeypatch.setattr(
        stage_extraction.extraction_state, "resource_drill_count", lambda *_a: 6,
    )
    monkeypatch.setattr(
        stage_extraction.extraction_state, "mining_productivity_bonus", lambda *_a: 0.0,
    )
    monkeypatch.setattr(
        stage_extraction.resource_patches, "patch_for_extraction",
        lambda *_a, **_k: stage_extraction.resource_patches.ResourcePatch(
            (1.0, 1.0), (-20.0, -20.0), (80.0, 80.0), 500_000,
        ),
    )
    monkeypatch.setattr(
        stage_extraction, "buildable_batch_prefix_with_cause",
        lambda *_a: ((), "off_patch"),
    )
    monkeypatch.setattr(
        stage_extraction, "_new_direct_mine",
        lambda *_a, **_k: pytest.fail("an existing district cannot spawn a new mine"),
    )

    with pytest.raises(stage_extraction.DistrictExpansionUnbuildable, match="district") as raised:
        stage_extraction.plan_local_extraction(
            object(), "nauvis", "player", "iron-plate", (0.0, 0.0), 3,
            belt_type="transport-belt", inserter_type="inserter",
            reuse_existing=False,
        )
    # Nothing is under construction, so this must not read as a wait.
    assert raised.value.code == "district_expansion_unbuildable"
    assert raised.value.state == "failed"

    assert raised.value.details["cause"] == "no_second_site"
    assert raised.value.details["causes"] == {
        "straight": "off_patch", "parallel": "merge_reach", "second": "no_second_site",
    }


def test_the_batch_is_no_longer_all_or_nothing() -> None:
    import inspect

    source = inspect.getsource(stage_extraction.plan_local_extraction)

    assert "expansion drill site" not in source
    assert "cannot mine cleanly" not in source


def test_mirrored_merge_splitter_covers_both_connected_lanes():
    from planners.resource_layouts import generate_parallel_mining_row_expansion
    plan = generate_parallel_mining_row_expansion(
        [16.5, 19.5, 22.5], -1.5, belt_type="fast-transport-belt", parallel_belt_y=-9.5,
    )
    actions = [a for phase in plan["phases"] for a in phase["actions"]]
    splitter = next(a for a in actions if a["entity"] == "fast-splitter")
    outlet = next(a for a in actions if a.get("underground_type") == "output")
    lane_centers = {splitter["position"]["y"] - 0.5, splitter["position"]["y"] + 0.5}
    assert lane_centers == {-1.5, outlet["position"]["y"]}
