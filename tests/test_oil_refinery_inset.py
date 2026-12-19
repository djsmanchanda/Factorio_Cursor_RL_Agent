# Path: tests/test_oil_refinery_inset.py | Purpose: Protect the bounded inset fallback for a corner-anchored opening refinery row.

import pytest

from orchestrator import stage_chemical
from tests.support.oil_cell import stub_oil_cell_world

DISTRICT = (-198, -28)  # Wave 13 C0-control-s206153 clear 64x44 district.
BRIDGE = {(x, y) for x in range(-194, -190) for y in range(-33, -29)}
POLE = {(-188, -31)}


def _world(monkeypatch, blocked, *, fail_call=None):
    stub_oil_cell_world(monkeypatch, [])
    monkeypatch.setattr(stage_chemical, "_find_oil_cell_site", lambda *_a: DISTRICT)
    monkeypatch.setattr(stage_chemical.live_base, "nearest_resource", lambda *_a: ((-214.5, -4.5), 1_000_000))
    monkeypatch.setattr(stage_chemical, "_crude_patch_tiles", lambda *_a: [(-215.0, -5.0), (-216.0, -2.0)])
    monkeypatch.setattr(stage_chemical, "_find_plastic_site", lambda *_a: (-244.0, 9.0))
    monkeypatch.setattr(stage_chemical, "ensure_coal_mine", lambda *_a, **_k: (-322.5, 23.5))
    surveys, insets = [], []

    def occupied(*_a, **_k):
        surveys.append(_a[2:4])
        if fail_call is not None and len(surveys) == fail_call:
            raise RuntimeError("survey failed")
        return set(blocked)

    inset = stage_chemical._inset_refinery_candidates

    def spy(*args):
        result = inset(*args)
        insets.append(result[0])
        return result

    monkeypatch.setattr(stage_chemical.live_base, "occupied_tiles", occupied)
    monkeypatch.setattr(stage_chemical, "_inset_refinery_candidates", spy)
    return insets


def _plan(emitted):
    return stage_chemical._plan_opening_oil_cell(
        None, None, "nauvis", "player", (0, 0), lambda *_a, **_k: None,
        emitted.append, target_output="plastic-bar",
    )


def _refinery_tiles(intent):
    return stage_chemical.occupied_tile_indices([("refinery", intent["plans"][2])])


def _original_candidates(blocked):
    """The unchanged eight-transform search at the corner-derived centre."""
    recipe = stage_chemical.oil_processing_recipe(0)
    row = stage_chemical.generate_fluid_machine_row(recipe, stage_chemical.OPENING_REFINERY_COUNT, *DISTRICT)
    tiles = stage_chemical.occupied_tile_indices([("row", row)])
    centre = ((min(x for x, _ in tiles) + max(x for x, _ in tiles) + 1) / 2,
              (min(y for _, y in tiles) + max(y for _, y in tiles) + 1) / 2)
    assert centre == (-191.0, -23.5)
    return stage_chemical.oriented_fluid_row_candidates(
        recipe, stage_chemical.OPENING_REFINERY_COUNT, centre, {}, blocked_tiles=blocked,
    )


def test_corner_row_colliding_with_bridge_is_recentred_inside_clear_district(monkeypatch):
    blocked = BRIDGE | POLE
    assert _original_candidates(blocked) == []
    insets = _world(monkeypatch, blocked)
    emitted = []
    intent = _plan(emitted)
    tiles = _refinery_tiles(intent)
    ox, oy = DISTRICT
    assert tiles and tiles.isdisjoint(blocked)
    assert all(ox <= x < ox + 64 and oy <= y < oy + 44 for x, y in tiles)
    assert any("re-centred inside the clear district" in line for line in emitted)
    assert len(insets) == 1 and insets[0]  # one bounded fallback, only after the eight failed


def test_legal_corner_row_keeps_original_choice_without_extra_survey(monkeypatch):
    insets = _world(monkeypatch, set())
    emitted = []
    intent = _plan(emitted)
    ox, oy = DISTRICT
    # The legal corner choice is kept even though it spills outside the box.
    assert any(x < ox or y < oy for x, y in _refinery_tiles(intent))
    assert not any("re-centred" in line for line in emitted)
    assert insets == []


def test_failed_district_survey_fails_closed(monkeypatch):
    _world(monkeypatch, BRIDGE | POLE, fail_call=3)
    with pytest.raises(stage_chemical.StuckError, match="No legal rotated or mirrored oil-refinery layout"):
        _plan([])


def test_failed_layout_survey_never_triggers_inset(monkeypatch):
    insets = _world(monkeypatch, set(), fail_call=2)
    _plan([])
    assert insets == []  # the existing unsurveyed path is unchanged


def test_cluttered_district_fails_closed(monkeypatch):
    ox, oy = DISTRICT
    clutter = {(x, y) for x in range(ox - 8, ox + 64, 4) for y in range(oy - 8, oy + 44, 4)}
    insets = _world(monkeypatch, BRIDGE | POLE | clutter)
    with pytest.raises(stage_chemical.StuckError, match="No legal rotated or mirrored oil-refinery layout"):
        _plan([])
    assert insets == [[]]  # the bounded fallback ran once and found nothing


def test_second_survey_cannot_erase_the_first_surveys_blockers(monkeypatch):
    ox, oy = DISTRICT
    clutter = {(x, y) for x in range(ox - 8, ox + 64, 4) for y in range(oy - 8, oy + 44, 4)}
    insets = _world(monkeypatch, set())
    # Pumpjack survey, first layout survey, wider layout survey.
    snapshots = iter([set(), BRIDGE | POLE | clutter, set()])
    monkeypatch.setattr(stage_chemical.live_base, "occupied_tiles", lambda *_a, **_k: next(snapshots))
    with pytest.raises(stage_chemical.StuckError, match="No legal rotated or mirrored oil-refinery layout"):
        _plan([])
    assert insets == [[]]
