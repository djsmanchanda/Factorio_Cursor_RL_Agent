# Path: tests/test_modular_science.py | Purpose: Verify the optional modular planner from scoped plate reservations to dispatch.
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
import json
from types import SimpleNamespace

import pytest

from orchestrator import dedicated_science as science, foundation_plate_trunks as trunks, science_feedstocks
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners.modular_science import PlateSupply, plan_science_blocks
from planners.recipe_data import LINE_RECIPES, MACHINE_CAPABILITIES, MACHINE_SPEEDS
from training.laya_clean_runner import ROOT, Settings
from training.laya_factory_status import compile_status, observed_recipes
from training.laya_research import dedicated_science_options
from training.laya_science_frontier import add_modular_starts, add_rate_frontier, science_supply_graph
from training.laya_variants import apply, load_variant

pytestmark = pytest.mark.training
IRON, COPPER = "iron-plate", "copper-plate"
BLUE, ENGINE = "chemical-science-pack", "engine-unit"


def recipe(item, amount, seconds, **parts):
    return dict(enabled=True, energy_ticks=seconds * 60, machine_speeds={"assembling-machine-1": .5},
                ingredients=[dict(name=name, type="item", amount=n) for name, n in parts.items()],
                products=[dict(name=item, amount=amount, type="item", probability=1)])


def test_one_factor_relative_to_wave_seven_control():
    variants = ROOT / "docs/rl/laya_variants"
    control, policy, runtime = apply(load_variant(variants / "ops-purple-w6-direct.json"))
    assert not Settings().ops_modular_science and not control.ops_modular_science
    treatment, rules, clock = apply(load_variant(variants / "ops-modular-science.json"))
    assert (ROOT / control.catalog).read_bytes() == (ROOT / treatment.catalog).read_bytes()
    assert (treatment, rules, clock) == (replace(control, ops_modular_science=True, catalog=treatment.catalog),
                                         policy, runtime)
    assert control.ops_science_supply_graph and control.ops_propagated_science_demand


def test_share_uses_existing_port_once_and_protects_other_ports_and_mall():
    facts = {"recipe_observations": {
        "a": recipe("a", 1, 1, **{IRON: 4}), "b": recipe("b", 1, 1, **{IRON: 2})}}
    # 6/s total. Mall and a foreign outlet reserve 2/s. Consumer a already owns 3/s.
    # At half scale a keeps 3, b draws 1. Summing old + new would incorrectly cap at 1/6.
    supply = PlateSupply(6, 1, {"a": 3, "steel-plate": 1})
    rates, share, limit = plan_science_blocks({"a": 1, "b": 1}, observed_recipes(facts),
                                              {IRON: supply}, lane_rate=7.5)
    assert rates[IRON] == 6 and share == Fraction(1, 2) and limit == "supply:iron-plate"
    assert plan_science_blocks({"a": 1, "b": 1}, observed_recipes(facts),
                               {IRON: replace(supply, capacity=4)}, lane_rate=7.5)[1] == 0
    assert plan_science_blocks({"a": 1, "b": 1}, observed_recipes(facts),
                               {IRON: replace(supply, capacity=7.5)}, lane_rate=7.5)[1] == Fraction(11, 12)


def test_outlet_is_bound_to_its_own_episode_tick_and_district(tmp_path):
    bridge = SimpleNamespace(script_output=tmp_path, episode_id="fixture")
    observation = dict(source_tick=123, source="saved_world_machine_survey", known_statuses=6, expected_furnaces=6,
                       scope=dict(episode_id="fixture", surface="nauvis", force="player", origin=[2, 5]),
                       capacity=dict(plate_per_second=3.75, installed_furnaces=6))
    outputs = {IRON: observation}
    def read():
        return trunks.science_plate_supplies(bridge, outputs, 123, {IRON: 60})[IRON]
    assert read() == PlateSupply(3.75, 1, {})
    for change in (dict(source_tick=122), dict(known_statuses=5), dict(refinery_growth_target=12),
                   dict(scope={**observation["scope"], "episode_id": "foreign"})):
        outputs[IRON] = {**observation, **change}
        assert read() is None
    outputs[IRON] = observation
    path = trunks._path(bridge, "nauvis", "player")
    path.parent.mkdir(parents=True)
    state = SimpleNamespace(recipe=IRON, furnace_count=6, origin=(4, 5), variant="basic", vertical_mirror=False)
    trunks._save(path, "fixture", "nauvis", "player", {IRON: trunks._new_row(state, "transport-belt")})
    assert read() is None
    observation["scope"]["origin"] = [4, 5]
    assert read() == PlateSupply(3.75, 1, {})
    path.write_text("invalid")
    assert read() is None


def frontier():
    recipes = {
        BLUE: recipe(BLUE, 2, 24, **{ENGINE: 2, "advanced-circuit": 3, "sulfur": 1}),
        ENGINE: recipe(ENGINE, 1, 10, **{"iron-gear-wheel": 1, "pipe": 2, "steel-plate": 1}),
        "iron-gear-wheel": recipe("iron-gear-wheel", 1, .5, **{IRON: 2}),
        "pipe": recipe("pipe", 1, .5, **{IRON: 1}),
        "advanced-circuit": recipe("advanced-circuit", 1, 6, **{COPPER: 4}),
    }
    facts = dict(surface="nauvis", force="player", tick=99, mods={"base": "2.1.26"},
                 recipe_observations=recipes, machines=[])
    rows = {}
    for i, name in enumerate(("pipe", "iron-gear-wheel"), start=1):
        rows[name] = dict(planned=1, acknowledged=(("assembling-machine-1", (i, 1)),))
        facts["machines"].append(dict(recipe=name, unit_number=i, name="assembling-machine-1",
                                      products_finished=3, status="working", position={"x": i, "y": 1}))
    state = dict(available=True, target=.25, previous=dict(tick=99, mods=facts["mods"], completed=False, packs={BLUE: 1}))
    board = compile_status(facts, {BLUE: .25})
    graph = science_supply_graph(board, facts, rows, state)
    menu = dedicated_science_options({"options": []}, board, facts, [], None, measurement_only=False,
                                     incremental_lab_feeds=True, supply_graph=graph)
    add_rate_frontier(menu, board, facts, None, rows, state, supply_graph=graph, propagate_demand=True)
    return menu, board, facts, rows, graph


def offers(menu, board, facts, rows, graph, supplies, results=()):
    session = SimpleNamespace(science_plate_supplies=lambda *_: supplies)
    add_modular_starts(menu, board, facts, rows, graph, results, session, {}, {})
    return [o for o in menu["options"] if o["features"].get("modular_start")]


def test_menu_sizing_scope_and_repeatable_reconciliation():
    menu, board, facts, rows, graph = frontier()
    original = deepcopy(menu)
    supplies = {IRON: PlateSupply(3.75, .25, {"steel-plate": 3}), COPPER: PlateSupply(3, 0, {})}
    args = menu, board, facts, rows, graph
    assert not offers(*args, {})
    assert not offers(*args, {**supplies, COPPER: None})
    assert menu == original
    for _ in range(2):
        sized = offers(*args, supplies)
        assert len(sized) == 2
        assert menu["options"][:len(original["options"])] == original["options"]
        assert all(n["options"] == [o["option_id"] for o in menu["options"] if o["need_id"] == n["need_id"]]
                   for n in menu["needs"])
    engine = next(o for o in sized if o["product"] == ENGINE)
    assert engine["params"] == dict(item=ENGINE, machines=3, stock_target=1, demand_rate=.125)
    assert engine["features"]["block_target_share"] == .5
    assert all(o["product"] != BLUE for o in sized)
    json.dumps(menu, allow_nan=False)
    # A partially installed draft already owns its footprint and bill.
    rows[ENGINE] = dict(planned=3, acknowledged=())
    receipt = dict(operation="scale_production", ok=False, code="material_shortage",
                   params=engine["params"], need_id=engine["need_id"], option_id=engine["option_id"])
    retry = dict(options=[], needs=[])
    state = dict(available=True, target=.25, previous=dict(tick=99, mods=facts["mods"], completed=False))
    add_rate_frontier(retry, board, facts, None, rows, state, supply_graph=graph, propagate_demand=True)
    offers(retry, board, facts, rows, graph, {IRON: None, COPPER: None}, [receipt])
    assert [o["params"] for o in retry["options"] if o["product"] == ENGINE] == [engine["params"]]


def test_dispatch_uses_sized_engine_packet_and_propagates_its_demand(tmp_path, monkeypatch):
    menu, board, facts, rows, graph = frontier()
    supplies = {IRON: PlateSupply(3.75, .25, {"steel-plate": 3}), COPPER: PlateSupply(3, 0, {})}
    engine = next(o for o in offers(menu, board, facts, rows, graph, supplies) if o["product"] == ENGINE)
    catalog = ROOT / "tests/fixtures/player_recipe_catalog.json"
    bridge = SimpleNamespace(export_recipe_catalog=lambda **_: catalog)
    session = SimpleNamespace(script_output=tmp_path, episode_id="modular", bridge=bridge, client=object(),
                              reference_point=(0, 0), foundation_plate_trunks_enabled=True, emit=lambda _: None)
    feeds = {}
    packets = {}
    def feed(*args, source_key, demand_rate, **_):
        feeds[source_key, args[4]] = demand_rate
        return 10.5, 20.5, "south"

    class PacketReady(Exception):
        pass

    def build(session, item, row, sources, consumers, needed, record, *, consumer):
        packets[item] = needed
        if item == ENGINE:
            plan, _, _ = science._row_layout(item, (0, 0), 0, needed, consumers)
            assert sum(a.get("recipe") == item for a in science.actions(plan)) == needed
            raise PacketReady
        record["rows"][item] = {"packets": [{"count": needed}], "ports": {}, "sources": sources}

    monkeypatch.setattr(science_feedstocks, "ensure_science_feedstock", feed)
    monkeypatch.setattr(science, "outlet_route_source", lambda *a, **kw: a[5])
    monkeypatch.setattr(science, "_build_packet", build)
    monkeypatch.setattr(science, "_reconcile", lambda *_: None)
    monkeypatch.setattr(science, "_observe", lambda *_: {"reason": "verified"})
    monkeypatch.setattr(science, "_consumer_port", lambda *_: (14.5, 7.5, "south"))
    monkeypatch.setattr(science, "_save", lambda *_: None)
    catalogs = (LINE_RECIPES, MACHINE_CAPABILITIES, MACHINE_SPEEDS)
    saved = deepcopy(catalogs)
    try:
        with use_session_config(OperationSessionConfig(propagated_science_demand=True)):
            with pytest.raises(PacketReady):
                science.advance_science_line(session, **engine["params"])
    finally:
        for current, old in zip(catalogs, saved, strict=True):
            current.clear()
            current.update(old)
    assert packets[ENGINE] == 3
    assert feeds == {("iron-gear-wheel", IRON): .25, ("pipe", IRON): .25, (ENGINE, "steel-plate"): .125}


@pytest.mark.integration
def test_ops_runner_exposes_and_dispatches_block_only_with_variant(tmp_path, monkeypatch):
    from tests.test_laya_research import reports
    from training.laya_guided_policy import GuidedPolicy
    from training.laya_mission import PHASES
    from training.laya_ops_runner import run

    _, _, facts, rows, _ = frontier()
    facts.update(production={BLUE: 0}, consumption={BLUE: 0}, networks={}, ports=[], resources=[], recipes={},
                 infrastructure_counts={"lab": 1})
    report = reports(facts["tick"])
    report["research"]["technology"]["science_packs"] = {BLUE: 1}
    monkeypatch.setattr("orchestrator.research_operations.collect_research_reports", lambda *_a, **_kw: report)
    supplies = {IRON: PlateSupply(3.75, .25, {"steel-plate": 3}), COPPER: PlateSupply(3, 0, {})}

    class SelectEngine(GuidedPolicy):
        def choose(self, state, menu):
            sizing = state["observation_digest"]["research"].get("modular_science")
            if enabled:
                assert sizing["share"] == .5 and sizing["limit"] == "supply:iron-plate"
            else:
                assert sizing is None
            options = [o for o in menu["options"] if o.get("product") == ENGINE and o["family"] == "scale_production"]
            assert [o["params"]["machines"] for o in options] == ([1, 3] if enabled else [1])
            return super().choose(state, {**menu, "options": options[-1:]})

    for enabled in (False, True):
        calls = []
        def select(family, **params):
            calls.append(params)
            return dict(operation=family, params=params, ok=False, code="science_source_power", state="power_wait")

        session = SimpleNamespace(bridge=object(), close=lambda: None, science_row_census=lambda: rows,
                                  science_plate_supplies=lambda *_: supplies, run=select)
        run(SimpleNamespace(root=None, query=lambda: deepcopy(facts)), SelectEngine(3),
            journal=tmp_path / str(enabled) / "clean-decisions.jsonl", decisions=1, measure_ticks=600,
            seed=3, run_id="modular", session=session, initial_reached=[p["phase_id"] for p in PHASES[:-1]],
            settings=Settings(research_target="mining-productivity-4", ops_dedicated_science_lines=True,
                              ops_science_rate_frontier=True, ops_science_supply_graph=True,
                              ops_propagated_science_demand=True, ops_modular_science=enabled),
            objective_mode="research_completion")
        assert calls == [dict(item=ENGINE, machines=3 if enabled else 1, stock_target=1,
                              demand_rate=.125 if enabled else .25)]
