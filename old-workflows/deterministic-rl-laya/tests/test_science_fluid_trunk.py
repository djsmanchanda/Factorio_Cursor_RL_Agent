# Path: tests/test_science_fluid_trunk.py | Purpose: Protect physical gas distribution and construction routing on shared science sources.
from dataclasses import replace

import pytest

from orchestrator import construction_coverage, science_feedstocks as feed
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners.fluid_routing import reachable_pipe_tap

pytestmark = pytest.mark.deterministic


def test_fresh_variant_only_changes_physical_gas_distribution():
    from training.laya_clean_runner import ROOT, Settings
    from training.laya_variants import apply, load_variant

    def arm(name):
        return apply(load_variant(ROOT / 'docs/rl/laya_variants' / f'ops-purple-{name}.json'))

    settings, policy, runtime = arm('w6-direct')
    assert not Settings().ops_science_fluid_trunk and not settings.ops_science_fluid_trunk
    treatment, policy2, runtime2 = arm('w7-trunk')
    assert (ROOT / treatment.catalog).read_bytes() == (ROOT / settings.catalog).read_bytes()
    assert (treatment, policy2, runtime2) == (
        replace(settings, catalog=treatment.catalog, ops_science_fluid_trunk=True), policy, runtime)


def test_multi_source_search_reaches_past_enclosed_nearest_taps():
    taps = {(x, 0) for x in range(30)}
    wall = {(x, 2) for x in range(5, 33)} | {(5, 1)}
    ring = {(x, y) for x in range(30) for y in (-1, 1)}
    assert reachable_pipe_tap(taps, (28, 4), taps | wall, ring, (0, 0), (32, 6)) == (4, 0)
    assert reachable_pipe_tap(taps, (28, 4), taps | wall | ring | {(30, 0), (-1, 0)},
                              ring, (0, 0), (32, 6)) is None


def test_coverage_mask_matches_packet_geometry():
    ports = [(-10., 8.), (24., -9.)]
    low, high = (-75, -70), (85, 69)
    radius, square = construction_coverage._ROBOPORT_SERVICE_AREAS['construction']
    outside = feed._outside_construction(low, high, ports)
    assert outside == {(x, y) for x in range(-75, 86) for y in range(-70, 70)
                       if all(construction_coverage.service_distance(p, (x + .5, y + .5), square=square) > radius
                              for p in ports)}


@pytest.fixture
def ground(monkeypatch):
    monkeypatch.setattr(feed.live_base, 'occupied_tiles', lambda *a, **kw: set())
    monkeypatch.setattr(feed, '_foreign_ports', lambda *a: set())
    monkeypatch.setattr(feed.live_base, 'roboport_positions', lambda *a: [(0., 0.)])
    monkeypatch.setattr(feed, '_placeable', lambda *a: True)
    monkeypatch.setattr(feed, '_has_source_power_site', lambda *a: True)


def test_covered_corridor_avoids_bridge_without_altering_source_or_losing_reservations(ground, monkeypatch):
    gas = {'item': 'petroleum-gas', 'endpoint': [-49.5, -25.5]}
    parents = {'petroleum-gas': gas}
    draft = feed._manifest('plastic-bar', 'advanced-circuit', (49.5, -23.5), 'east', [])
    source = feed._tile(gas['endpoint'])
    reserved = {source: 'pipe', (0, -26): 'transport-belt'}
    monkeypatch.setattr(feed.live_base, 'roboport_positions', lambda *a: [(-39., 20.), (39., 20.)])
    direct, _ = feed._pipe_routes(None, draft, parents, reserved)
    trunk = set(), {source}
    changed, taps = feed._pipe_routes(None, draft, parents, reserved, trunk=trunk)
    mask = feed._outside_construction((-80, -80), (80, 80), [(-39., 20.), (39., 20.)])
    assert mask & feed._placement_tiles(direct)
    assert not taps and not (feed._placement_tiles(changed) & (mask | reserved.keys()))
    assert len(changed) <= len(direct) + feed.ROUTE_SEARCH_MARGIN
    # A covered alternative over the detour allowance must not inflate this bill.
    for ports in ([(-44., 25.), (44., 25.)], []):
        monkeypatch.setattr(feed.live_base, 'roboport_positions', lambda *a: ports)
        assert feed._pipe_routes(None, draft, parents, reserved, trunk=trunk) == (direct, {})


def test_owned_verified_header_supplies_second_plant_and_is_rechecked(ground, monkeypatch):
    gas = {'item': 'petroleum-gas', 'endpoint': [-100.5, -20.5], 'centre': [-102.5, -17.5]}
    water = {'item': 'water', 'endpoint': [-3.5, 20.5]}
    parents = {'petroleum-gas': gas, 'water': water}
    owned = {(x, -21) for x in range(-101, 5)}
    foreign = (-5, -20)
    reserved = dict.fromkeys(owned, 'pipe')
    reserved[feed._tile(water['endpoint'])] = 'pipe'
    live = {(-7, -21), foreign}
    monkeypatch.setattr(feed, '_petroleum_segment', lambda *a: (live, owned | {foreign}))
    anchors = []

    def candidates(client, inputs):
        anchors.append(inputs['petroleum-gas']['endpoint'])
        yield (-7.5, .5), 'east'

    monkeypatch.setattr(feed, '_fluid_cell_candidates', candidates)
    assert feed._science_gas_trunk(None, parents, reserved) is None
    with use_session_config(OperationSessionConfig(science_fluid_trunk=True)):
        m = feed._choose_manifest(None, 'sulfur', 'chemical-science-pack', (0, 0), parents, reserved)
    assert anchors == [(-6.5, -20.5)]
    assert m['taps'] == {'petroleum-gas': [-6.5, -20.5]}
    assert m['dependencies']['petroleum-gas'] == feed._key('petroleum-gas', '')
    hardware = m['plan']['phases'][0]['actions']
    assert len(hardware) < 60 and not feed._placement_tiles(hardware) & owned
    feed._check_petroleum_tap(None, m, parents, hardware)
    live.remove((-7, -21))
    with pytest.raises(feed.StuckError, match='no longer connected'):
        feed._check_petroleum_tap(None, m, parents, hardware)
    with use_session_config(OperationSessionConfig(science_fluid_trunk=True)):
        assert not feed._science_gas_trunk(None, parents, reserved)[0]


def test_new_tap_cannot_bypass_the_live_span_check(monkeypatch):
    m = {'taps': {'petroleum-gas': [1.5, .5]}, 'ports': {'petroleum-gas': [3.5, .5]}}
    monkeypatch.setattr(feed, '_petroleum_segment', lambda *a: ({(1, 0)}, {(1, 0), (-317, 0)}))
    with pytest.raises(feed.StuckError, match='MAX_PIPELINE_SPAN'):
        feed._check_petroleum_tap(None, m, {'petroleum-gas': {}}, [feed._ghost('pipe', (2.5, .5))])
