# Path: tests/test_service_failure_receipts.py | Purpose: Preserve route blockers through the Laya receipt boundary without weakening collision safety.

import pytest

from orchestrator import construction_coverage as services
from training.laya_ops import DeterministicSession

pytestmark = [pytest.mark.deterministic, pytest.mark.fast]


def test_unroutable_power_keeps_typed_geometry_evidence_and_submits_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(services.live_base, "pole_network_id", lambda *_a: 3)
    monkeypatch.setattr(services.live_base, "nearest_powered_pole",
                        lambda *_a, **_k: ((0.5, 0.5), "medium-electric-pole"))
    monkeypatch.setattr(services.live_base, "entity_at", lambda *_a: {"name": "medium-electric-pole"})
    monkeypatch.setattr(services.live_base, "occupied_tiles", lambda *_a, **_k: {(5, 5)})
    routes = []

    def no_route(source, endpoint, spacing, blocked, **kwargs):
        routes.append((source, endpoint, set(blocked)))
        raise ValueError("no legal hop around occupied corridor")

    monkeypatch.setattr(services, "_power_bridge_hops", no_route)
    monkeypatch.setattr(services, "_submit", lambda *_a, **_k: pytest.fail("blocked route must not submit"))
    session = DeterministicSession.__new__(DeterministicSession)
    from orchestrator.operation_invocations import Invocations
    from types import SimpleNamespace
    session.invocations = Invocations(tmp_path, 'test')
    session.bridge = SimpleNamespace(build_layout=lambda *args: pytest.fail('unexpected build'))
    monkeypatch.setattr(session, "_maintain_mall", lambda: None)
    monkeypatch.setattr(session, "_operations", lambda: {
        "coverage": lambda **_k: services.extend_power(
            object(), object(), "nauvis", "player", (40.5, 0.5), lambda _: None,
            reserved_tiles={(4, 4)}),
    })
    receipt = session.run("coverage", x=40.5, y=0.5)
    assert receipt["ok"] is False
    assert receipt["code"] == "power_route_unavailable"
    assert receipt["classification"] == "bug" and receipt["state"] == "failed"
    assert receipt["details"] == {
        "surface": "nauvis", "force": "player", "consumer_position": [40.5, 0.5],
        "source_position": [0.5, 0.5], "endpoint": [40.5, 0.5],
        "bridge_pole": "medium-electric-pole", "blocked_tiles": 2,
        "reason": "no legal hop around occupied corridor",
    }
    assert routes == [((0.5, 0.5), (40.5, 0.5), {(5, 5), (4, 4)})]


def test_submitted_chemical_cell_can_power_its_outlet_off_patch(monkeypatch, tmp_path):
    # Frontier workfront 99607: 49/49 blocked. Model the whole window as coal;
    # the receipt samples owners, not a complete tile map.
    from orchestrator import science_feedstocks as feed
    from orchestrator.autonomous_builder import ProductionPrerequisiteDeferred
    from orchestrator.session_config import OperationSessionConfig, use_session_config

    m = feed._manifest('plastic-bar', 'advanced-circuit', (35.5, -48.5), 'east', [])
    key = feed._key(m['item'], m['consumer'])
    record = {'manifest': m, 'sha256': feed._source_sha(m, {}), 'dispatch_started': True}
    cell = feed._site_placements(m)
    consumer, anchor = (37.5, -48.5), ((33.5, -46.5), 'medium-electric-pole')
    coal = {(x, y) for x in range(34, 41) for y in range(-52, -45)}
    built = feed._placement_tiles(cell) | {(33, -47), (33, -45)}
    monkeypatch.setattr(feed, '_district_reserved_tiles', lambda _: set())
    monkeypatch.setattr(feed, '_observe', lambda *_: 'power 37.5 -48.5')
    monkeypatch.setattr(feed, '_states', lambda c, actions: {
        (a['entity'], feed._position(a)): 'installed' for a in actions})
    monkeypatch.setattr(services.live_base, 'pole_network_id', lambda _c, _s, p: None if p == consumer else 1)
    monkeypatch.setattr(services.live_base, 'nearest_powered_pole', lambda *_a, **_k: anchor)
    monkeypatch.setattr(services.live_base, 'entity_at', lambda *_a: {'name': 'inserter'})
    monkeypatch.setattr(services.live_base, 'occupied_tiles',
                        lambda *_a, include_resources=False: built | coal if include_resources else set(built))

    class Submitted(Exception):
        pass

    def submit(_client, _bridge, _surface, plan, *_a, **_k):
        raise Submitted(plan)

    monkeypatch.setattr(services, '_submit', submit)

    def walk():
        feed._walk(object(), object(), {'sources': {key: record}}, key, (0, 0), lambda _: None,
                   build=True, path=tmp_path / 'unused', checked={k: {} for k in m['dependencies'].values()})

    with pytest.raises(ProductionPrerequisiteDeferred) as waited:
        walk()
    assert waited.value.code == 'power_bridge_anchor_wait'
    assert waited.value.details['blocked_candidates'] == waited.value.details['geometric_candidates'] == 49
    with use_session_config(OperationSessionConfig(chemical_source_power=True)), pytest.raises(Submitted) as sent:
        walk()
    terminal, = [a for a in sent.value.args[0]['phases'][0]['actions'] if a['entity'] == 'substation']
    site = feed._position(terminal)
    assert services.footprint_tile_indices(site, 2).isdisjoint(coal | built)
    loads = feed._source_power_loads(cell)
    assert sorted(loads) == [((33.5, -48.5), 1), ((35.5, -48.5), 3), ((37.5, -48.5), 1)]
    assert all(max(abs(a - b) for a, b in zip(point, site)) < 9 + size / 2 for point, size in loads)
    assert record['manifest'] is m and not list(tmp_path.iterdir())


def test_power_preflight_includes_routed_pipe_and_reserved_tiles(monkeypatch):
    from orchestrator import science_feedstocks as feed
    from orchestrator.session_config import OperationSessionConfig, use_session_config

    # Only a 2x2 perimeter pocket remains. A pipe or a single reserved tile consumes it.
    pocket = {(x, y) for x in (7, 8) for y in (0, 1)}
    blocked = {(x, y) for x in range(-15, 16) for y in range(-15, 16)} - pocket
    monkeypatch.setattr(feed, '_fluid_cell_candidates', lambda *_: [((0.5, 0.5), 'east')])
    monkeypatch.setattr(feed, '_placeable', lambda *_: True)
    monkeypatch.setattr(feed, '_validate_links', lambda *_a, **_k: None)
    pipes = []
    monkeypatch.setattr(feed, '_pipe_routes', lambda *_: (pipes, {}))
    monkeypatch.setattr(feed.live_base, 'nearest_powered_pole', lambda *_: None)
    monkeypatch.setattr(feed.live_base, 'occupied_tiles', lambda *_a, include_resources: blocked if include_resources else set())

    def choose(reserved):
        return feed._choose_manifest(None, 'petroleum-gas', '', (0, 0), {'crude-oil': {}}, reserved)

    with use_session_config(OperationSessionConfig(chemical_source_power=True)):
        m = choose({})
        assert feed._source_power_loads(feed._site_placements(m)) == (((0.5, 0.5), 5),)
        with pytest.raises(feed.StuckError, match='no ore-safe power hookup'):
            choose({(7, 1): 'district'})
        pipes.append(feed._ghost('pipe', (7.5, 0.5)))
        with pytest.raises(feed.StuckError, match='no ore-safe power hookup') as wait:
            choose({})
        assert wait.value.code == 'science_source_site_wait'
    assert choose({})['centre'] == [0.5, 0.5]


def test_chemical_draft_losing_power_site_before_dispatch_is_replanned(monkeypatch, tmp_path):
    from orchestrator import science_feedstocks as feed, stage_chemical
    from orchestrator.session_config import OperationSessionConfig, use_session_config

    m = feed._manifest('sulfur', 'chemical-science-pack', (0.5, 0.5), 'east', [])
    key = feed._key(m['item'], m['consumer'])
    draft = {'manifest': m, 'sha256': feed._source_sha(m, {}), 'dispatch_started': False}
    path = tmp_path / 'draft.json'
    occupied = set()
    monkeypatch.setattr(feed, '_placeable', lambda *_: True)
    monkeypatch.setattr(feed, '_district_reserved_tiles', lambda _: set())
    monkeypatch.setattr(feed.live_base, 'occupied_tiles', lambda *_a, **_k: occupied)
    monkeypatch.setattr(feed.live_base, 'nearest_powered_pole', lambda *_: None)
    monkeypatch.setattr(feed, '_recipe_ready', lambda *_: None)
    monkeypatch.setattr(stage_chemical, '_ensure_plan_construction_coverage',
                        lambda *_a, **_k: occupied.update((x, y) for x in range(-15, 16) for y in range(-15, 16)))

    def submit(*_a, stage_coverage, require_funded, **_k):
        assert require_funded
        stage_coverage()
        pytest.fail('must not dispatch after losing the last hookup')

    class Replanned(Exception):
        pass

    def replan(*_a, **_k):
        raise Replanned

    monkeypatch.setattr(feed, '_submit', submit)
    monkeypatch.setattr(feed, '_choose_manifest', replan)

    def walk():
        feed._walk(None, object(), {'sources': {key: draft}}, key, (0, 0), lambda _: None,
                   build=True, path=path, checked={k: {} for k in m['dependencies'].values()})

    with use_session_config(OperationSessionConfig(chemical_source_power=True)):
        with pytest.raises(feed.StuckError) as wait:
            walk()
        assert wait.value.code == 'science_source_site_wait' and not draft['dispatch_started'] and not path.exists()
        with pytest.raises(Replanned):
            walk()
