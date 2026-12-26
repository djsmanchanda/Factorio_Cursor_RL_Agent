# Path: tests/test_second_collector_protected_tail.py | Purpose: Protected foreign belts are never adopted as a collector tail nor fed by a second-collector link (W13 C0-mall-s206152).
from __future__ import annotations

from types import SimpleNamespace

import pytest

from orchestrator import stage_extraction
from orchestrator.extraction_state import ExtractionEntity, ResourceMine, _classify_direct_mines
from orchestrator.session_config import OperationSessionConfig, use_session_config

BELT_Y = -43.5
DRILL_XS = (69.5, 72.5, 75.5, 78.5, 81.5, 84.5)


def _row(first_belt_x: float) -> list[ExtractionEntity]:
    # Owned collector drills on y-2; one contiguous belt run along y from first_belt_x east.
    belts = [ExtractionEntity("belt", (first_belt_x + i, BELT_Y), True)
             for i in range(round(89.5 - first_belt_x) + 1)]
    drills = [ExtractionEntity("drill", (x, BELT_Y - 2), True) for x in DRILL_XS]
    return belts + drills


def test_unprotected_collector_keeps_its_contiguous_tail():
    [mine] = _classify_direct_mines(_row(66.5), (80.0, BELT_Y))
    assert mine.output == (66.5, BELT_Y)


def test_touching_protected_belt_is_not_adopted_as_collector_tail():
    # W13: protected electronic-circuit iron belt at (66.5,-43.5) touched the owned run.
    [mine] = _classify_direct_mines(_row(66.5), (80.0, BELT_Y), protected_tiles=frozenset({(66, -44)}))
    assert mine.output == (67.5, BELT_Y)
    assert mine.haul_head == (86.5, BELT_Y)


def _owned(output_x: float) -> ResourceMine:
    return ResourceMine(output=(output_x, BELT_Y), drill_count=6, row_capacity=6, belt_y=BELT_Y,
                        first_column_x=DRILL_XS[0], haul_head=(89.5, BELT_Y))


def _second(owned, link, protected, monkeypatch, **config):
    patch = SimpleNamespace(minimum=(40.0, -80.0), maximum=(120.0, -20.0), nearest=(80.0, -43.0))
    plan = {"phases": [{"name": "mine", "actions": []}], "reserved_tiles": []}
    monkeypatch.setattr(stage_extraction, "_new_direct_mine",
                        lambda *_a, **_k: ((100.0, -60.0), 6, plan, (115.5, -52.5)))
    with use_session_config(OperationSessionConfig(**config)):
        return stage_extraction._second_collector(
            None, "nauvis", "copper-ore", owned, patch, 6, belt_type="transport-belt",
            inserter_type="inserter", belt_stock=100, reserved_tiles=protected,
            link_route=link, causes={"straight": "corridor_blocked", "parallel": "merge_reach"},
            protected_tiles=protected)


def test_protected_tail_fails_closed_before_routing(monkeypatch):
    calls = []
    with pytest.raises(stage_extraction.DistrictExpansionUnbuildable) as failure:
        _second(_owned(67.5), lambda *a: calls.append(a) or (), frozenset({(66, -44)}), monkeypatch,
                second_collector_own_corridor=True)
    assert failure.value.details["causes"]["second"] == "link_unroutable"
    assert calls == []


def test_adjacent_protected_belt_stays_avoided_inside_own_band(monkeypatch):
    # Tail (66.5) is legal; the protected belt west of it lies inside the own growth band.
    protected = frozenset({(65, -44)})
    seen = []

    def link(head, tail, avoid):
        seen.append((tail, avoid))
        return ()

    origin, drills, built, head, _belt = _second(_owned(67.5), link, protected, monkeypatch,
                                                 second_collector_own_corridor=True)
    assert seen[-1][0] == (66.5, BELT_Y) and protected <= seen[-1][1]
    assert (drills, head) == (6, (89.5, BELT_Y))
    assert built["phases"][-1]["name"] == "second_collector_link"


def test_link_placing_on_protected_belt_is_refused(monkeypatch):
    protected = frozenset({(65, -44)})
    onto = {"entity": "transport-belt", "position": {"x": 65.5, "y": BELT_Y}, "direction": "east"}
    with pytest.raises(stage_extraction.DistrictExpansionUnbuildable) as failure:
        _second(_owned(67.5), lambda *_a: [onto], protected, monkeypatch)
    assert failure.value.details["causes"]["second"] == "link_unroutable"
    assert failure.value.details["last_rejection"]["reason"] == "link crosses a protected belt"


def test_normal_second_collector_without_protection_is_unchanged(monkeypatch):
    origin, drills, built, head, _belt = _second(_owned(66.5), lambda *_a: (), frozenset(), monkeypatch)
    assert built["second_collector"]["owned_tail"] == (65.5, BELT_Y)
    assert head == (89.5, BELT_Y)


def test_protected_parallel_science_row_is_not_a_second_copper_collector():
    # The upper drills sit two tiles from both belts. Only the lower belt
    # receives ore. Without ownership, the closer science row wins the survey.
    drills = [ExtractionEntity("drill", (x, y), True)
              for x in (81.5, 84.5, 87.5) for y in (-41.5, -37.5)]
    science = [ExtractionEntity("belt", (x + 0.5, -43.5), True) for x in range(66, 92)]
    collector = [ExtractionEntity("belt", (x + 0.5, -39.5), True) for x in range(77, 90)]
    entities = drills + science + collector
    protected = frozenset((x, -44) for x in range(66, 92))
    [mine] = _classify_direct_mines(entities, (0, 0), protected_tiles=protected)
    assert mine.output == (77.5, -39.5)
    assert mine.haul_head == (89.5, -39.5)
    assert mine.drill_count == 3 and not mine.pending
