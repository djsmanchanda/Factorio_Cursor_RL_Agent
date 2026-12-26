# Path: tests/test_covered_conversion_site.py | Purpose: a bot-fed conversion line is sited inside its sources' logistic network.
from orchestrator import autonomous_builder as ab

PROBE = {"phases": [{"actions": [
    {"entity": "assembling-machine-2", "position": {"x": 0.5, "y": 0.5}},
    {"entity": "requester-chest", "position": {"x": -2.5, "y": 0.5}},
    {"entity": "transport-belt", "position": {"x": 3.5, "y": 0.5}},
]}]}
BOX = (3, 1, 8, 3)


def _run(monkeypatch, covered):
    calls = {"net": 0, "clear": 0}

    def networks(_c, _s, _f, positions):
        calls["net"] += 1
        return tuple("7" if covered(p) else None for p in positions)

    def clear(_c, _s, anchors, *_a, **kw):
        calls["clear"] += 1
        assert kw["max_radius"] == 0 and kw["avoid_all_resources"] and kw["resource_clearance"] == 5
        return {a: a for a in anchors}

    monkeypatch.setattr(ab.live_base, "logistic_networks_covering", networks)
    monkeypatch.setattr(ab.live_base, "find_clear_areas", clear)
    site = ab._served_conversion_origin(
        None, "nauvis", "player", "advanced-circuit", PROBE, (162, 71), (123.5, 37.5),
        BOX, [(140.0, 10.0)], lambda _m: None,
    )
    return site, calls


def test_uncovered_default_moves_to_nearest_covered_site(monkeypatch):
    site, calls = _run(monkeypatch, lambda p: p[1] < 30)
    assert site[1] + 0.5 < 30 and site != (162, 71)
    assert calls == {"net": 2, "clear": 1}


def test_covered_default_is_kept_without_search(monkeypatch):
    site, calls = _run(monkeypatch, lambda _p: True)
    assert site == (162, 71) and calls == {"net": 1, "clear": 0}


def test_no_covered_candidate_keeps_original(monkeypatch):
    site, _ = _run(monkeypatch, lambda p: p == (140.0, 10.0))
    assert site == (162, 71)


def test_side_tap_and_all_requesters_must_share_source_network(monkeypatch):
    # The raw plan has infinity chests and its terminal collector is two tiles
    # north of the provider that will actually be built.
    probes = []

    def networks(_c, _s, _f, positions):
        probes.append(positions)
        return tuple(None if p == (181.5, 79.5) else "7" for p in positions)

    monkeypatch.setattr(ab.live_base, "logistic_networks_covering", networks)
    monkeypatch.setattr(ab.live_base, "find_clear_area", lambda *a, **kw: (153.5, 67.5))
    monkeypatch.setattr(ab.live_base, "find_clear_areas",
                        lambda _c, _s, anchors, *a, **kw: {a: a for a in anchors})
    site = ab._conversion_origin(
        None, "nauvis", "player", "advanced-circuit", ab.LocalLayoutPlanner(),
        6, (123.5, 37.5), None, "transport-belt", "fast-inserter", "east",
        lambda _m: None,
        layout_options=dict(feed_style="chest", direct_bus_ingredients=frozenset(),
                            terminal_collector=True, terminal_collector_only=False),
        served_sources=[(123.5, 37.5)],
    )
    assert site != (162, 71)
    assert len(probes[0]) == 11
    assert {(181.5, 79.5), (160.5, 69.5), (160.5, 73.5), (160.5, 80.5)} <= set(probes[0])
    assert len(probes[1]) == 10 * ab._SERVED_SITE_LIMIT


def test_disjoint_sources_skip_search(monkeypatch):
    monkeypatch.setattr(ab.live_base, "logistic_networks_covering",
                        lambda *a: ("2", "3", None, None))
    assert ab._served_conversion_origin(
        None, "nauvis", "player", "advanced-circuit", PROBE, (162, 71),
        (123.5, 37.5), BOX, [(10, 10), (50, 50)], lambda _m: None,
    ) == (162, 71)


def test_strict_apron_rejects_resource_without_remote_patch_probes(monkeypatch):
    live = ab.live_base
    monkeypatch.setattr(live, "occupied_tiles", lambda *a, **kw: set())
    monkeypatch.setattr(live.resource_patches, "resource_tiles", lambda *a: {(-3, 0)})
    calls = []
    monkeypatch.setattr(live.resource_patches, "box_has_reserved_patch",
                        lambda *a: calls.append(a) or False)
    args = (None, "nauvis", [(0, 0), (20, 0)], 8, 4)
    options = dict(max_radius=0, avoid_resources=True, resource_clearance=5)
    assert live.find_clear_areas(*args, **options, avoid_all_resources=True) == {
        (0, 0): None, (20, 0): (20, 0),
    }
    assert not calls
    assert live.find_clear_areas(*args, **options)[0, 0] == (0, 0)
    assert len(calls) == 1
