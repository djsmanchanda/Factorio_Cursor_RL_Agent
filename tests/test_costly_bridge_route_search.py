# Path: tests/test_costly_bridge_route_search.py | Purpose: ops_costly_bridge_route_search replaces a needlessly long clean power-bridge detour with a shorter legal searched chain (W8 s206152 #664).
from __future__ import annotations

import math

import pytest

from orchestrator import construction_coverage as cc
from orchestrator import session_semantics
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners.infrastructure_geometry import distance
from training.laya_clean_runner import ROOT, Settings
from training.laya_variants import apply, load_variant

pytestmark = pytest.mark.deterministic

# W8 C0-w8_frontier-s206152 decision 664: lab island hookup from the powered pole.
SOURCE, LAB = (149.5, 12.5), (155.5, -8.5)
SPACING = 9.0  # medium-pole wire reach
LEVER = OperationSessionConfig(costly_bridge_route_search=True)


def band(*, gap: range = range(0), x: range = range(120, 190)) -> set[tuple[int, int]]:
    """A 12-tile obstruction (wider than wire reach) between source and lab, with an optional gap."""
    return {(tx, ty) for tx in x for ty in range(-3, 9) if tx not in gap}


@pytest.fixture(params=[False, True], ids=["fine-lattice", "coarse-lattice"])
def lattice(request, monkeypatch):
    # Coarse lattice is the operation-session (integrate) semantics of bridge_hop_lattice.
    monkeypatch.setattr(session_semantics, "_operation_session_active", request.param)
    monkeypatch.setattr(session_semantics, "_main_session_integrate_semantics", request.param)
    assert session_semantics.integrate_behavior("bridge_hop_lattice") is request.param


def routes(blocked, *, orthogonal):
    legacy = cc._power_bridge_hops(SOURCE, LAB, SPACING, blocked, orthogonal=orthogonal)
    with use_session_config(LEVER):
        improved = cc._power_bridge_hops(SOURCE, LAB, SPACING, blocked, orthogonal=orthogonal)
    return legacy, improved


def assert_legal(hops, blocked, *, orthogonal, source=SOURCE):
    chain = [source, *hops, LAB]
    assert not any((math.floor(x), math.floor(y)) in blocked for x, y in hops)
    assert all(distance(a, b) <= SPACING for a, b in zip(chain, chain[1:]))
    if orthogonal:
        assert all(min(abs(a[0] - b[0]), abs(a[1] - b[1])) <= 0.5 for a, b in zip(chain, chain[1:]))


def test_lever_is_default_off_and_wired_through_every_layer():
    assert OperationSessionConfig().costly_bridge_route_search is False
    assert Settings().ops_costly_bridge_route_search is False
    assert DeterministicSession.costly_bridge_route_search_enabled is False
    session = DeterministicSession.__new__(DeterministicSession)
    session.costly_bridge_route_search_enabled = True
    assert session.config.costly_bridge_route_search is True
    runner = (ROOT / "training/laya_ops_runner.py").read_text()
    assert '("ops_costly_bridge_route_search", settings.ops_costly_bridge_route_search)' in runner
    assert ("session.costly_bridge_route_search_enabled = settings.ops_costly_bridge_route_search"
            in runner)
    variants = ROOT / "docs/rl/laya_variants"
    w8 = load_variant(variants / "ops-steel-w8-frontier.json")["settings"]
    variant = load_variant(variants / "ops-steel-w8-costly-bridge-route-search.json")
    assert variant["settings"] == {**w8, "ops_costly_bridge_route_search": True}
    assert apply(variant)[0].ops_costly_bridge_route_search is True


@pytest.mark.parametrize("orthogonal", [False, True], ids=["free", "orthogonal"])
def test_cited_lab_island_gap_uses_the_legal_shorter_route(lattice, orthogonal):
    blocked = band(gap=range(140, 143))
    legacy, improved = routes(blocked, orthogonal=orthogonal)
    # Legacy: the -32 offset detour, 11 clean bridge poles (+ hookup) for a 22-tile gap.
    assert len(legacy) == 11
    assert len(legacy) > cc._costly_bridge_hop_limit(SOURCE, LAB, SPACING) == 6
    assert len(improved) <= 5
    assert_legal(legacy, blocked, orthogonal=orthogonal)
    assert_legal(improved, blocked, orthogonal=orthogonal)
    # The improvement passes through the real gap; it does not jump the 12-tile band.
    assert any(140 <= math.floor(x) <= 142 and -3 <= math.floor(y) < 9 for x, y in improved)


def test_default_off_keeps_the_legacy_detour():
    blocked = band(gap=range(140, 143))
    assert len(cc._power_bridge_hops(SOURCE, LAB, SPACING, blocked)) == 11  # no session scope
    with use_session_config(OperationSessionConfig()):
        assert len(cc._power_bridge_hops(SOURCE, LAB, SPACING, blocked)) == 11


@pytest.mark.parametrize("orthogonal", [False, True], ids=["free", "orthogonal"])
def test_cheap_clear_route_is_left_alone(lattice, orthogonal):
    legacy, improved = routes(set(), orthogonal=orthogonal)
    assert improved == legacy and len(legacy) <= cc._costly_bridge_hop_limit(SOURCE, LAB, SPACING)


@pytest.mark.parametrize("orthogonal", [False, True], ids=["free", "orthogonal"])
def test_no_gap_keeps_legacy_unless_a_legal_chain_has_fewer_poles(lattice, orthogonal):
    blocked = band()
    legacy, improved = routes(blocked, orthogonal=orthogonal)
    assert len(legacy) == 11
    assert_legal(improved, blocked, orthogonal=orthogonal)
    # Never more poles; either the same detour or a strictly cheaper legal one around the band's end.
    assert improved == legacy or len(improved) < len(legacy)
    assert all(math.floor(x) < 120 or not -3 <= math.floor(y) < 9 for x, y in improved)


def test_budget_refuses_a_chain_that_cannot_beat_the_detour():
    # No route around a wall this wide fits inside a two-pole budget.
    with pytest.raises(ValueError):
        cc._searched_bridge_hops(SOURCE, LAB, SPACING, band(), max_length=2 * SPACING)
    legacy = [(149.5, 12.5 - 1.0 * step) for step in range(1, 8)]  # a fake 7-pole clean route
    assert cc._cheaper_bridge_hops(SOURCE, LAB, SPACING, band(), legacy) == legacy


def test_expensive_coarse_search_reconsiders_shorter_hops(monkeypatch):
    # Reduced occupancy from the last paid pole of W8 s206152. Every
    # fixed route collides, and the eight-tile search misses a short exit.
    monkeypatch.setattr(session_semantics, "_operation_session_active", True)
    monkeypatch.setattr(session_semantics, "_main_session_integrate_semantics", True)
    start = (157.5, 12.5)
    blocked = {
        (131, 12), (149, -4), (149, 4), (149, 12), (155, -2), (155, 0), (157, -12),
        (157, -9), (157, -5), (157, -4), (157, 20), (163, -9), (164, -9), (165, -20),
    }
    old = cc._power_bridge_hops(start, LAB, SPACING, blocked, orthogonal=True)
    with use_session_config(LEVER):
        new = cc._power_bridge_hops(start, LAB, SPACING, blocked, orthogonal=True)
    assert len(old) == 12 and len(new) <= 6
    assert_legal(new, blocked, orthogonal=True, source=start)


@pytest.mark.parametrize("orthogonal", [False, True])
@pytest.mark.parametrize("vertical", [False, True])
def test_blocked_midpoint_never_splices_backtracking_legs(lattice, orthogonal, vertical):
    # A collinear U-turn used to splice a 16-tile edge across a 9-tile wire.
    start = (0.5, 0.5)
    end = (0.5, 15.5) if vertical else (15.5, 0.5)
    blocked = {(0, 8) if vertical else (8, 0)}
    with use_session_config(LEVER):
        chain = [start, *cc._power_bridge_hops(start, end, SPACING, blocked, orthogonal=orthogonal), end]
    assert len(chain) == len(set(chain))
    assert not blocked.intersection((math.floor(x), math.floor(y)) for x, y in chain)
    assert all(distance(a, b) <= SPACING for a, b in zip(chain, chain[1:]))
