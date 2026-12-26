# Path: tests/test_coal_mine_discharge.py | Purpose: Coal mine service keeps its terminal belt's discharge tile free of power poles.

from __future__ import annotations

import copy
from types import SimpleNamespace

import pytest

from orchestrator import extraction_state, live_base, resource_patches, stage_chemical
from orchestrator.stage_extraction import direct_mine_plan

# Wave 12 site 206153: east-flow end belt at (-344.5, 2.5); the bridge pole
# landed on (-343.5, 2.5), the mandatory first tile beyond the mine.
EAST_HEAD = (-344.5, 2.5)
EAST_DISCHARGE = {(-344, 2)}


class _Client:
    def command(self, *_a, **_k):  # Marks a live client; reads are monkeypatched.
        return ""


def _mine(**overrides) -> extraction_state.ResourceMine:
    fields = dict(
        output=(-360.5, 2.5), drill_count=2, expansion_step=0,
        belt_y=2.5, first_column_x=-352.0, haul_head=EAST_HEAD,
    )
    fields.update(overrides)
    return extraction_state.ResourceMine(**fields)


def _record_service(calls: list):
    def service_stage(*args, **kwargs):
        calls.append(kwargs)
    return service_stage


def _directions(monkeypatch, mapping: dict) -> None:
    monkeypatch.setattr(
        live_base, "transport_belt_direction_at",
        lambda _c, _s, point: mapping.get(tuple(point)),
    )


@pytest.mark.parametrize("direction", ["east", "west", None])
def test_service_reserves_only_a_verified_belt_discharge(monkeypatch, direction):
    mine = _mine()
    head = EAST_HEAD if direction == "east" else mine.output
    _directions(monkeypatch, {head: direction})
    calls = []
    client = _Client()
    terminal = stage_chemical._coal_belt_terminal(client, "nauvis", mine)
    assert terminal == (head, direction)
    stage_chemical._service_coal_mine(
        client, object(), "nauvis", "player", mine, _record_service(calls), print, terminal=terminal,
    )
    assert calls[0]["logistic_chest_positions"] == []
    if direction is None:
        assert "reserved_tiles" not in calls[0]
    else:
        assert calls[0]["reserved_tiles"] == (EAST_DISCHARGE if direction == "east" else {(-362, 2)})


def test_reserved_resume_services_with_discharge_reservation(monkeypatch):
    _directions(monkeypatch, {EAST_HEAD: "east"})
    monkeypatch.setattr(stage_chemical, "_dedicated_coal_drill_positions", lambda *_a: ())
    monkeypatch.setattr(extraction_state, "find_resource_mine", lambda *_a: _mine())
    calls: list = []
    stage_chemical._service_reserved_coal_mine(
        _Client(), object(), "nauvis", "player", EAST_HEAD, _record_service(calls), print,
    )
    assert calls[0]["reserved_tiles"] == EAST_DISCHARGE


@pytest.mark.parametrize("side, step", [("east", 1), ("west", -1)])
def test_planned_discharge_follows_final_belt_without_mutating_plan(side, step):
    plan, output = direct_mine_plan(
        (-350.0, 0.0), 2, belt_type="transport-belt", inserter_type="fast-inserter",
        output_side=side, continuation_tiles=0,
    )
    before = copy.deepcopy(plan)
    tiles = stage_chemical._planned_discharge_tiles(plan, output)
    assert tiles == stage_chemical.footprint_tile_indices((output[0] + step, output[1]), 1)
    assert plan == before


def test_new_mine_reserves_planned_discharge_at_submit_and_service(monkeypatch):
    origin = (-350.0, 0.0)
    monkeypatch.setattr(stage_chemical, "_dedicated_coal_drill_positions", lambda *_a: ())
    monkeypatch.setattr(stage_chemical, "retire_depleted_mines", lambda *_a, **_k: None)
    monkeypatch.setattr(extraction_state, "find_resource_mine", lambda *_a: None)
    monkeypatch.setattr(
        resource_patches, "nearest_viable_patch",
        lambda *_a: SimpleNamespace(
            nearest=origin, minimum=(-360.0, -10.0), maximum=(-340.0, 10.0), amount=10**6,
        ),
    )
    monkeypatch.setattr(stage_chemical, "_coal_compatible_mining_origins", lambda *_a: [origin])
    monkeypatch.setattr(stage_chemical, "choose_mining_origin", lambda *_a, **_k: (origin, 2))
    submitted: dict = {}

    def fake_submit(_client, _bridge, _surface, plan, name, _emit, *, stage_coverage):
        submitted.update(name=name, plan=copy.deepcopy(plan))
        stage_coverage()

    coverage: list = []
    monkeypatch.setattr(stage_chemical, "_submit", fake_submit)
    monkeypatch.setattr(
        stage_chemical, "_ensure_plan_construction_coverage",
        lambda _c, _b, _s, _f, plan, _e, **kwargs: coverage.append((plan, kwargs)),
    )
    calls: list = []
    stage_chemical.ensure_coal_mine(
        object(), object(), "nauvis", "player", (0.0, 0.0), _record_service(calls), print,
    )
    plan = submitted["plan"]
    generated, output = direct_mine_plan(
        origin, 2, belt_type="transport-belt", inserter_type="fast-inserter",
        output_side="east", continuation_tiles=0,
    )
    discharge = stage_chemical.footprint_tile_indices((output[0] + 1, output[1]), 1)
    # Packet identity is untouched: its own corridor reservation is the generator's.
    assert plan.get("reserved_tiles") == generated.get("reserved_tiles")
    assert not discharge & {tuple(tile) for tile in plan.get("reserved_tiles", ())}
    covered_plan, kwargs = coverage[0]
    assert kwargs["reserved_tiles"] == (
        stage_chemical.planned_footprint_tiles(covered_plan) | discharge
    )
    assert calls[0]["reserved_tiles"] == discharge
