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


def test_w27_coal_fed_plastic_cell_hooks_up_off_patch_instead_of_waiting(monkeypatch):
    # W27 sulfur_resume s204110 index 386: the paid plastic cell east of its
    # coal drill left its output inserter's whole medium-pole window on coal.
    from orchestrator import science_feedstocks as feed
    from orchestrator.autonomous_builder import ProductionPrerequisiteDeferred

    manifest = feed._manifest("plastic-bar", "advanced-circuit", (35.5, -48.5), "east", [])
    cell = feed._site_placements(manifest)
    consumer, anchor = (37.5, -48.5), ((33.5, -46.5), "medium-electric-pole")
    coal = {(x, y) for x in range(34, 41) for y in range(-52, -45)}
    built = feed._placement_tiles(cell) | {(33, -47), (33, -45)}
    monkeypatch.setattr(services.live_base, "pole_network_id", lambda _c, _s, p: None if p == consumer else 1)
    monkeypatch.setattr(services.live_base, "nearest_powered_pole", lambda *_a, **_k: anchor)
    monkeypatch.setattr(services.live_base, "entity_at", lambda *_a: {"name": "inserter"})
    monkeypatch.setattr(services.live_base, "occupied_tiles",
                        lambda *_a, include_resources=False: built | coal if include_resources else set(built))

    class Submitted(Exception):
        pass

    def submit(_client, _bridge, _surface, plan, *_a, **_k):
        raise Submitted(plan)

    monkeypatch.setattr(services, "_submit", submit)

    def hookup(loads):
        return services.extend_power(object(), object(), "nauvis", "player", consumer, lambda _: None,
                                     substation_loads=loads)

    with pytest.raises(ProductionPrerequisiteDeferred) as waited:
        hookup(())
    assert waited.value.code == "power_bridge_anchor_wait"
    assert waited.value.details["blocked_candidates"] == waited.value.details["geometric_candidates"] == 49

    loads = feed._source_substation_loads("plastic-bar", manifest, cell)
    assert sorted(p for p, _ in loads) == [(33.5, -48.5), (35.5, -48.5), (37.5, -48.5)]
    with pytest.raises(Submitted) as submitted:
        hookup(loads)
    terminal, = [a for a in submitted.value.args[0]["phases"][0]["actions"] if a["entity"] == "substation"]
    site = (terminal["position"]["x"], terminal["position"]["y"])
    assert services.footprint_tile_indices(site, 2).isdisjoint(coal | built)
    assert all(max(abs(a - b) for a, b in zip(point, site)) < 9 + size / 2 for point, size in loads)
