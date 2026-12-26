# Path: tests/test_science_preflight.py | Purpose: Protect real orders, measured plate supply and alternative delivery paths.
from types import SimpleNamespace

import pytest

from orchestrator import operation_facts, science_feedstocks as feed
from orchestrator.packet_forecast import recurring_hardware
from orchestrator.session_config import OperationSessionConfig, use_session_config
from orchestrator.stage_transport import plan_new_belt_link
from orchestrator.work_state import WorkStateSignal
from planners.modular_science import PlateSupply
from planners.plan_validation import validate_build_plan
from tests.test_modular_science import frontier, IRON, COPPER
from tests.test_science_belt_budget import survey
from training.laya_ops_runner import compile_options
from training.laya_science_frontier import forecast_plate_shortfalls

pytestmark = pytest.mark.training
FORECAST = OperationSessionConfig(roboport_area_planning=True, science_packet_forecast=True,
                                  smelter_belt_extension=True)


def test_forecast_requests_both_plate_totals_in_the_existing_survey(monkeypatch):
    from orchestrator import live_base
    from orchestrator.operation_session import DeterministicSession

    session = object.__new__(DeterministicSession)
    session.client = SimpleNamespace(command=lambda *_: None)
    session.roboport_area_planning_enabled = True
    session.science_packet_forecast_enabled = True
    calls = []
    monkeypatch.setattr(live_base, 'run_silent_command', lambda client, cmd: calls.append(cmd) or '{"tick":1}')
    session._query_live_bundle(draw_items=['inserter'])
    assert len(calls) == 1 and all(name in calls[0] for name in ('inserter', IRON, COPPER))


def test_forecast_uses_distinct_unpaid_bills_and_no_extra_orders():
    part = 'passive-provider-chest'
    def bill(stage, n):
        return dict(stage=stage, required={part: n, 'inserter': 12, 'electronic-circuit': 4},
                    available={'inserter': 12})
    one, two = bill('refinery', 4), bill('mall', 5)
    assert not recurring_hardware([one, one])
    forecast = recurring_hardware([one, one, two])
    assert forecast == {part: 4}
    results = [dict(operation='mall_slot', params={'item':'gear'}, ok=True)]
    def orders(stock, target, preview):
        menu = compile_options({'needs': []}, results, recipes={part: {'product_amount': 1, 'ingredients': []}},
                               stock={part: stock}, construction_networks={'1': {'reserved': {part: target}}},
                               construction_queue=True, mall_forecast=preview)
        assert menu['shortfalls'] == {}
        return [o for o in menu['options'] if o['family']=='produce']
    assert not orders(4, 4, forecast) and not orders(0, 0, forecast)
    assert orders(1, 4, None)[0]['params']['stock_target'] == 4
    for stock in (1, 2, 3):
        order, = orders(stock, 4, forecast)
        assert order['params']['stock_target'] == 8
        assert order['features']['construction_shortfall'] == 4 - stock
        assert order['features']['forecast_buffer'] == 4
    assert orders(0, 1, forecast)[0]['params']['stock_target'] == 2


def test_projected_supply_keeps_named_bookings_and_only_opens_verified_extension():
    _, board, facts, rows, graph = frontier()
    supply = {IRON: PlateSupply(3.25, .5, {'steel-plate':2, 'pipe':.45}), COPPER: None}
    session = SimpleNamespace(science_plate_supplies=lambda *_: supply)
    outputs = {IRON: dict(source_tick=99, full_output_furnaces=0)}
    assert not forecast_plate_shortfalls(board, facts, graph, session, outputs, None)
    estimates = forecast_plate_shortfalls(board, facts, graph, session, outputs, {IRON:30})
    assert estimates == {IRON: dict(capacity=3.25, projected=3.5,
                                   added_draw={'pipe':.05, 'iron-gear-wheel':.5})}
    supply[IRON] = PlateSupply(3.5, .5, {'steel-plate':2, 'pipe':.45})
    assert not forecast_plate_shortfalls(board, facts, graph, session, outputs, {IRON:30})
    assert not forecast_plate_shortfalls(board, facts, {}, session, outputs, {})
    supply[IRON] = PlateSupply(3.25, .5, {"steel-plate": 2, "pipe": .5, "iron-gear-wheel": .5})
    assert forecast_plate_shortfalls(board, facts, graph, session, outputs, {IRON: 30}) == {
        IRON: dict(capacity=3.25, projected=3.5, added_draw={})}
    def extensions(preview, tick=99):
        menu = compile_options({'needs': [{'item':IRON,'condition':'satisfied'}]},
                               [dict(operation='foundation', params={'recipe': IRON}, ok=True)],
                               tick=tick, refinery_outputs=outputs, plate_forecast=preview)
        return [o for o in menu['options'] if o['family']=='extend']
    assert not extensions(None) and not extensions(estimates, 100)
    option, = extensions(estimates)
    assert option['features']['science_plate_forecast'] == estimates[IRON]
    assert option['features']['goal_need'] and 'needs_extend_for' not in option['features']
    outputs[IRON]['installation'] = {'complete':False}
    assert not extensions(estimates)


def test_focus_stays_on_science_rows_and_honours_the_same_search_bound(monkeypatch):
    survey(monkeypatch, {(10,y) for y in range(-2,13)})
    def link(phase):
        return plan_new_belt_link(None, 'nauvis', source=(.5,.5), destination=(22.5,12.5),
                                  source_heading='east', heading='east', owner='row', max_search_nodes=60,
                                  reserved_plan={'phases':[{'name':phase,'actions':[]}]})
    events=[]
    with use_session_config(FORECAST), operation_facts.capture(events.append):
        with pytest.raises(WorkStateSignal, match='exceeded 60'):
            link('unrelated')
        validate_build_plan(feed._plan(link('row')))
    assert any(e['kind']=='science_route_focus' and e['expanded']==30 and e['result']=='route' for e in events)


def test_steel_prefers_a_sibling_safe_adjacent_site_and_retains_fallback(monkeypatch):
    monkeypatch.setattr(feed,'_placeable',lambda *_:True)
    monkeypatch.setattr(feed,'_has_source_power_site',lambda *_:True)
    parent = {'iron-plate':dict(item='iron-plate',endpoint=(.5,.5,'south'))}
    def select():
        return feed._choose_manifest(None,'steel-plate','rail',(0,0),parent,{},sibling_taps=[(3.5,.5,'south')])
    original = select()
    monkeypatch.setattr(feed,'_sibling_keeper',lambda *_:lambda footprint:
                        not feed._placement_tiles(footprint) & {(0,4)})
    with use_session_config(FORECAST):
        moved=select()
        assert moved['centre'] != original['centre'] and 'inlet_span' not in moved
        validate_build_plan(moved['plan'])
        monkeypatch.setattr(feed,'_sibling_keeper',lambda *_:lambda footprint:False)
        assert select()==original


def test_projected_steel_demand_is_net_of_stock_and_merges_existing_bills():
    from training.laya_ops_runner import steel_promotion_option
    seed = [{"operation": "steel", "ok": True, "params": {}}]
    def offer(rate, have, missing=0):
        return steel_promotion_option(seed, "ok", {"steel-plate": have}, {"steel-plate": missing},
                                      {}, {}, {}, forecast_rate=rate)
    assert offer(0, 107) is None and offer(1, 301) is None
    promotion = offer(1, 107, 20)
    assert promotion["params"] == {"stock_target": 300, "promote": True}
    assert promotion["features"]["steel_missing"] == 193
    assert offer(1, 107, 220)["params"]["stock_target"] == 327
