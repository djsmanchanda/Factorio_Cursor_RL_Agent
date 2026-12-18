# Path: tests/test_wave6_pkg2_blue_purple.py | Purpose: Focused regressions for Wave 6 package 2 levers (steel science power, gated AC cell, second-collector link, steel trunk surplus, network-aware construction funding).
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import construction_coverage as coverage
from orchestrator import foundation_plate_trunks as trunks
from orchestrator import live_base, mall_construction
from orchestrator import science_feedstocks as feed
from orchestrator import stage_extraction
from orchestrator.extraction_state import ResourceMine
from orchestrator.operation_session import DeterministicSession
from orchestrator.parts_mall import MaterialShortage
from orchestrator.session_config import OperationSessionConfig, use_session_config
from orchestrator.work_state import WorkStateSignal
from training.laya_clean_runner import Settings

pytestmark = pytest.mark.deterministic

ROOT = Path(__file__).resolve().parents[1]
LEVERS = ("science_steel_power_fallback", "verify_managed_ac_live", "second_collector_own_corridor",
          "steel_trunk_surplus_rate", "network_aware_construction_funding")


# --- Fix A: steel-plate science source on an ore field (C0-w5_frontier-s206151) ---------------------

def _steel_on_ore(monkeypatch, config, *, ore=True):
    """The s206151 port (36.5, -21.5) on iron ore, with a dedicated belt row at y=-19.5."""
    source = (36.5, -21.5, 'south')
    parent = dict(foundation=True, item='iron-plate', consumer='engine-unit/steel-plate',
                  endpoint=list(source), plan=feed._plan([]))
    monkeypatch.setattr(feed, '_placeable', lambda *_: True)
    monkeypatch.setattr(feed.live_base, 'nearest_powered_pole', lambda *_: None)
    field = {(x, y) for x in range(0, 80) for y in range(-45, 20)} if ore else set()
    monkeypatch.setattr(feed.live_base, 'occupied_tiles',
                        lambda *_a, include_resources: set(field) if include_resources else set())
    calls = []
    real = feed._has_source_power_site

    def recorded(client, footprint, reserved, *, allow_ore=False):
        calls.append(allow_ore)
        return real(client, footprint, reserved, allow_ore=allow_ore)

    monkeypatch.setattr(feed, '_has_source_power_site', recorded)
    reserved = {(x, -20): 'transport-belt' for x in range(27, 60)}
    with use_session_config(config):
        return feed._choose_manifest(None, 'steel-plate', 'engine-unit', (0, 0), {'iron-plate': parent},
                                     reserved), calls


def test_steel_source_on_ore_takes_ore_pole_only_after_ore_safe_layouts_fail(monkeypatch):
    with pytest.raises(feed.StuckError, match='no ore-safe power hookup') as wait:
        _steel_on_ore(monkeypatch, OperationSessionConfig(smelter_belt_extension=True))
    assert wait.value.code == 'science_source_site_wait'

    m, calls = _steel_on_ore(monkeypatch, OperationSessionConfig(smelter_belt_extension=True,
                                                                 science_steel_power_fallback=True))
    assert m['inlet_span'] == 2 and m['endpoint'][2] == 'south'  # first tunnel layout, straight outlet
    assert False in calls and calls[-1] is True  # every ore-safe check ran before the ore pass
    feed.validate_build_plan(m['plan'])

    # Off ore the ore-safe pass already succeeds, so the fallback never relaxes anything.
    m_safe, calls = _steel_on_ore(monkeypatch, OperationSessionConfig(smelter_belt_extension=True,
                                                                      science_steel_power_fallback=True), ore=False)
    assert m_safe == m and True not in calls


def test_ore_power_fallback_applies_only_to_processed_plate_smelters():
    with use_session_config(OperationSessionConfig(science_steel_power_fallback=True)):
        assert feed._ore_power_fallback('steel-plate')
        assert not any(feed._ore_power_fallback(i) for i in ('iron-plate', 'copper-plate', 'plastic-bar', 'coal'))
    with use_session_config(OperationSessionConfig()):
        assert not feed._ore_power_fallback('steel-plate')


@pytest.mark.parametrize('ore_safe, avoid', [(False, False), (True, True)])
def test_steel_source_power_dispatch_wires_on_ore_only_without_ore_safe_hookup(monkeypatch, ore_safe, avoid):
    m = feed._manifest('steel-plate', 'engine-unit', (36.5, -14.5), 'south', [], inlet_span=2)
    actions = m['plan']['phases'][0]['actions']
    states = {(a['entity'], feed._position(a)): 'installed' for a in actions}
    monkeypatch.setattr(feed, '_has_source_power_site', lambda *_a, **_k: ore_safe)
    wired = []
    monkeypatch.setattr(feed, 'extend_power', lambda *_a, **kw: wired.append(kw['avoid_resources']))
    for ore_power, expected in ((True, avoid), (False, True)):
        with pytest.raises(feed.StuckError) as wait:
            feed._submit_plan_step(None, None, {}, None, 'steel-plate', 'engine-unit', {'manifest': m},
                                   m['plan'], 'a' * 64, False, set(), lambda _m: None,
                                   observe_result='power 36.5 -14.5', construction_states=states,
                                   ore_power=ore_power)
        assert wait.value.code == 'science_source_power'
        assert wired.pop() is expected


# --- Fix B: cached advanced-circuit cell disabled at zero crafts (C0-w5_frontier-s206155) -----------

CELL = (55.5, 45.5)
CACHED = (58.5, 44.5)


@pytest.fixture
def gated_ac(monkeypatch):
    monkeypatch.setattr(ab, 'MANAGED_INTERMEDIATE_SOURCES', {'advanced-circuit': CACHED})
    monkeypatch.setattr(ab, '_RAISED_STOCK_GATE_FLOORS', {})
    monkeypatch.setattr(mall_construction, 'resume_managed_paired_mall', lambda *_a: None)
    monkeypatch.setattr(mall_construction, 'resume_for_item', lambda *_a: None)
    monkeypatch.setattr(ab, '_complete_material_producer', lambda _item: None)
    monkeypatch.setattr(ab, '_production_started', lambda *_a, **_k: False)
    line = live_base.LineState(recipe='advanced-circuit', machine_count=1, working_count=0,
                               output_position=CACHED, machine_positions=(CELL,))
    monkeypatch.setattr(ab.live_base, 'find_line', lambda *_a, **_k: line)
    monkeypatch.setattr(ab, '_unborrowed_recipe_positions', lambda *_a: (CELL,))
    status = {'value': 'disabled_by_control_behavior'}
    monkeypatch.setattr(ab.live_base, 'entity_statuses', lambda _c, _s, positions: {p: status['value'] for p in positions})
    monkeypatch.setattr(ab.live_base, 'network_item_count', lambda *_a: 1)
    gates = []
    monkeypatch.setattr(ab, '_configure_owned_mall_gate',
                        lambda *a: gates.append((a[4], a[5].machine_positions, a[7])))
    client = SimpleNamespace(command=lambda *_a: '')

    def produce(**config):
        with use_session_config(OperationSessionConfig(**config)):
            return ab.ensure_produced(client, None, 'nauvis', 'player', 'advanced-circuit', (0.0, 0.0),
                                      lambda _m: None)
    return SimpleNamespace(produce=produce, gates=gates, status=status)


def test_gated_managed_ac_opens_its_gate_instead_of_stale_producing(gated_ac):
    assert gated_ac.produce() == CACHED  # default: the stale cached answer
    assert gated_ac.gates == []
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as wait:
        gated_ac.produce(verify_managed_ac_live=True)
    assert wait.value.code == 'managed_producer_first_craft'
    assert wait.value.details['network_stock'] == 1 and wait.value.details['gate_target'] == 2
    assert gated_ac.gates == [('advanced-circuit', (CELL,), 2)]
    # The raised floor keeps later standing-gate refreshes from closing it before the first craft.
    assert ab._RAISED_STOCK_GATE_FLOORS[('nauvis', 'player', 'advanced-circuit')] == 2


def test_starved_or_started_ac_keeps_the_cached_source(gated_ac, monkeypatch):
    gated_ac.status['value'] = 'item_ingredient_shortage'
    assert gated_ac.produce(verify_managed_ac_live=True) == CACHED
    gated_ac.status['value'] = 'disabled_by_control_behavior'
    monkeypatch.setattr(ab, '_production_started', lambda *_a, **_k: True)
    assert gated_ac.produce(verify_managed_ac_live=True) == CACHED
    assert gated_ac.gates == []


# --- Fix C1: second-collector link into the owned tail (C0-w5_frontier-s206151) ---------------------

def test_second_collector_link_may_cross_the_owned_mine_growth_band(monkeypatch):
    # Verified growth limit: no spare column, so the owned corridor starts at x=41.
    owned = ResourceMine(output=(41.5, -8.5), drill_count=6, row_capacity=6, belt_y=-8.5,
                         first_column_x=45.5, haul_head=(55.5, -8.5))
    band = frozenset((x, y) for x in range(20, 54) for y in range(-13, -4))  # mining_iron-ore reservation
    foreign = frozenset({(39, -20), (60, 0)})
    patch = SimpleNamespace(minimum=(3.0, -33.0), maximum=(71.0, 33.0), nearest=(40.0, -8.0))
    plan = {'phases': [{'name': 'mine', 'actions': []}], 'reserved_tiles': []}
    monkeypatch.setattr(stage_extraction, '_new_direct_mine', lambda *_a, **_k: ((30.0, 13.0), 6, plan, (39.5, 13.5)))
    seen = []

    def link(head, tail, avoid):
        seen.append(avoid)
        tile = (int(tail[0] // 1), int(tail[1] // 1))
        return f'blocked_destination: destination tile {tile} is not a legal district interface' if tile in avoid else ()

    def second(**config):
        with use_session_config(OperationSessionConfig(**config)):
            return stage_extraction._second_collector(
                None, 'nauvis', 'iron-ore', owned, patch, 6, belt_type='transport-belt',
                inserter_type='inserter', belt_stock=100, reserved_tiles=band | foreign,
                link_route=link, causes={'straight': 'corridor_blocked', 'parallel': 'merge_reach'})

    with pytest.raises(stage_extraction.DistrictExpansionUnbuildable) as failure:
        second()
    assert failure.value.details['attempts'][0]['reason'].startswith('blocked_destination')
    assert (40, -9) in seen[-1]
    origin, drills, built, head, _belt = second(second_collector_own_corridor=True)
    assert (origin, drills, head) == ((30.0, 13.0), 6, owned.haul_head)
    assert built['phases'][-1]['name'] == 'second_collector_link'
    assert (40, -9) not in seen[-1] and foreign <= seen[-1]


# --- Fix C2: steel trunk port beyond trunk surplus (C0-w5_frontier-s206151 / s206159) ---------------

def test_steel_trunk_port_beyond_surplus_falls_back_to_provider_feed(tmp_path, monkeypatch):
    bridge = SimpleNamespace(episode_id='ep-steel', script_output=tmp_path)
    monkeypatch.setattr(trunks, '_load', lambda _p, _ep: {'iron-plate': {'consumer_ports': {}}})
    reason = {'value': 'foundation_plate_capacity'}

    def short(*_a, rate=None, emit=print):
        trunks._needs_extend('iron-plate', 'steel-plate', reason=reason['value'], standing_rate=3.9,
                             reserved_rate=2.99, baseline_rate=0.35, required_rate=rate)

    monkeypatch.setattr(trunks, 'endpoint', short)
    lines = []
    port = lambda: ab._steel_iron_trunk_port(object(), bridge, 'nauvis', 'player', lines.append)  # noqa: E731
    with use_session_config(OperationSessionConfig(steel_trunk_tail_feed=True)), pytest.raises(WorkStateSignal):
        port()
    with use_session_config(OperationSessionConfig(steel_trunk_tail_feed=True, steel_trunk_surplus_rate=True)):
        assert port() is None
        assert 'surplus 0.560/s < steel district draw 3.750/s' in lines[-1]
        reason['value'] = 'refinery_growth_owns_spine'  # other extension states are not capacity booking
        with pytest.raises(WorkStateSignal):
            port()


# --- Fix D: owner stock outside the ghost's network (C0-w5_frontier-s206152) ------------------------

GHOST = ('passive-provider-chest', (47.5, 62.5))


@pytest.fixture
def ppc_ghost(monkeypatch):
    monkeypatch.setattr(coverage.live_base, 'construction_entity_states', lambda *_a: {GHOST: 'pending'})
    monkeypatch.setattr(coverage, '_owner_construction_stock', lambda *_a: {'passive-provider-chest': 1})
    record = {'entity': GHOST[0], 'position': list(GHOST[1]), 'item': 'passive-provider-chest', 'required': 1,
              'reason': 'missing_material:passive-provider-chest:1:0', 'network_item_count': 0,
              'construction_covered': True, 'construction_robots': 50, 'available_construction_robots': 50}
    monkeypatch.setattr(coverage, '_construction_ghost_diagnostics', lambda *_a: [record])
    monkeypatch.setattr(coverage, 'construction_supply_chain_is_scheduled', lambda *_a: False)
    moved = {'value': 1, 'calls': []}

    def publish(_c, _s, _f, item, count, near):
        moved['calls'].append((item, count, near))
        return moved['value']

    monkeypatch.setattr(coverage.live_base, 'publish_to_construction_network', publish)

    def wait(**config):
        with use_session_config(OperationSessionConfig(fast_execution=True, **config)):
            coverage._await_bot_built_infrastructure(
                SimpleNamespace(command=lambda *_a: ''), 'nauvis', 'player', [GHOST], lambda _m: None,
                owner='paired_mall_passive-provider-chest', submitted_hash='b' * 64, yield_while_pending=True)
    return SimpleNamespace(wait=wait, moved=moved)


def test_out_of_network_funding_publishes_stock_or_returns_the_bill(ppc_ghost):
    with pytest.raises(WorkStateSignal) as legacy:
        ppc_ghost.wait()
    assert legacy.value.code == 'infrastructure_construction_wait' and ppc_ghost.moved['calls'] == []

    with pytest.raises(WorkStateSignal) as published:
        ppc_ghost.wait(network_aware_construction_funding=True)
    assert published.value.code == 'infrastructure_construction_wait'
    assert ppc_ghost.moved['calls'] == [('passive-provider-chest', 1, GHOST[1])]

    ppc_ghost.moved['value'] = 0
    with pytest.raises(MaterialShortage) as shortage:
        ppc_ghost.wait(network_aware_construction_funding=True)
    assert shortage.value.required == {'passive-provider-chest': 1}


def test_publish_rejects_unsafe_item_names_without_a_query():
    client = SimpleNamespace(command=lambda *_a: pytest.fail('no RCON for a rejected name'))
    assert live_base.publish_to_construction_network(client, 'nauvis', 'player', "x');--", 1, (0, 0)) == 0
    assert live_base.publish_to_construction_network(client, 'nauvis', 'player', 'pipe', 0, (0, 0)) == 0


# --- Wiring ------------------------------------------------------------------------------------------

def test_package2_levers_default_off_and_single_flag_variants():
    for name in LEVERS:
        assert getattr(Settings(), f'ops_{name}') is False
        assert getattr(OperationSessionConfig(), name) is False
        assert getattr(DeterministicSession, f'{name}_enabled') is False
    variants = ROOT / 'docs/rl/laya_variants'
    base = json.loads((variants / 'ops-steel-seed-finite.json').read_text())
    files = {'ops-steel-science-steel-power-fallback.json': 'ops_science_steel_power_fallback',
             'ops-steel-verify-managed-ac-live.json': 'ops_verify_managed_ac_live',
             'ops-steel-second-collector-own-corridor.json': 'ops_second_collector_own_corridor',
             'ops-steel-trunk-surplus-rate.json': 'ops_steel_trunk_surplus_rate',
             'ops-steel-network-aware-construction-funding.json': 'ops_network_aware_construction_funding'}
    w6 = json.loads((variants / 'ops-steel-w6-frontier.json').read_text())
    for fname, flag in files.items():
        data = json.loads((variants / fname).read_text())
        assert data['variant_id'] == fname.removesuffix('.json') and data['catalog'] == base['catalog']
        assert flag not in base['settings'] and data['settings'] == {**base['settings'], flag: True}
        assert w6['settings'][flag] is True
