# Path: tests/test_laya_science_frontier.py | Purpose: Check pack-independent commissioning and capacity derived from actual dedicated hardware.
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest

from orchestrator.dedicated_science import science_row_census
from training.laya_factory_status import compile_status
from training.laya_research import SCIENCE_PACKS, dedicated_science_options
from training.laya_science_frontier import add_rate_frontier, science_only_products, science_supply_graph

pytestmark = pytest.mark.training
RED, GREEN, BLUE, PURPLE = SCIENCE_PACKS
AC = "advanced-circuit"
AM = "assembling-machine-1"


def recipe(name, yield_, time, **parts):
    return dict(enabled=True, energy_ticks=time*60, machine_speeds={AM: .5},
                ingredients=[dict(name=item, type="item", amount=num) for item, num in parts.items()],
                products=[dict(name=name, amount=yield_, type="item", probability=1)])


@pytest.fixture
def factory():
    # Include both blue and purple paths to AC. Recipe yields matter at every level.
    catalog = {RED: recipe(RED, 1, 5, copper=1), GREEN: recipe(GREEN, 1, 6, belt=1),
               BLUE: recipe(BLUE, 2, 24, **{AC: 3, "sulfur": 1}),
               PURPLE: recipe(PURPLE, 3, 21, **{"rail": 30, "electric-furnace": 1, "productivity-module": 1}),
               "rail": recipe("rail", 2, .5, **{"iron-stick": 1, "stone": 1, "steel-plate": 1}),
               "electric-furnace": recipe("electric-furnace", 1, 5, **{AC: 5}),
               "productivity-module": recipe("productivity-module", 1, 15, **{AC: 5}),
               AC: recipe(AC, 1, 6, **{"copper-cable": 4})}
    facts = dict(surface="nauvis", force="player", tick=4200, mods={"base": "2"}, recipe_observations=catalog,
                 machines=[dict(recipe=p, name=AM, unit_number=i, status="working", products_finished=20,
                                position=dict(x=i+.5, y=.5)) for i, p in enumerate((RED, AC, "rail"), 1)])
    rows = {p: dict(planned=1, acknowledged=((AM, (i+.5, .5)),)) for i, p in enumerate((RED, AC), 1)}
    prior = deepcopy(facts)
    prior["tick"] = 3600
    prior["machines"][1]["products_finished"] = 19
    state = dict(available=True, previous=dict(tick=4200, mods=facts["mods"], completed=False), target=.25,
                 science_sps={"recent": dict(end_tick=4200, produced=dict.fromkeys(SCIENCE_PACKS, 0))})
    return SimpleNamespace(facts=facts, prior=prior, state=state, rows=rows, targets=dict.fromkeys(SCIENCE_PACKS, .25))


def options(f):
    board = compile_status(f.facts, f.targets)
    menu = dedicated_science_options({"options": [], "needs": []}, board, f.facts, [], None,
                                     measurement_only=False, sequential_packs=True, incremental_lab_feeds=True)
    baseline = deepcopy(menu)
    for _ in range(2):
        add_rate_frontier(menu, board, f.facts, f.prior, f.rows, f.state)
    assert menu["options"][:len(baseline["options"])] == baseline["options"]
    assert len({o["option_id"] for o in menu["options"]}) == len(menu["options"]) == len(menu["needs"])
    return {o["product"]: o for o in menu["options"] if "rate_action" in o["features"]}


def test_open_purple_inputs_before_blue_and_count_only_owned_rows(factory):
    offered = options(factory)
    assert set(offered) == {"rail", "electric-furnace", "productivity-module", AC}
    assert offered["rail"]["features"]["required_per_s"] == 2.5
    assert offered["rail"]["features"]["capacity_per_s"] == 0  # A mall copy does not supply the row.
    assert offered["rail"]["params"]["machines"] == 1
    assert offered[AC]["params"]["machines"] == 2
    features = offered[AC]["features"]
    assert features["prerequisite_for"] == [BLUE, PURPLE]
    assert features["required_per_s"] == pytest.approx(1.2083333333)
    assert features["capacity_per_s"] == pytest.approx(1/12)
    assert features["nominal_sets_per_s"] == pytest.approx(1/58)


@pytest.mark.parametrize("change", ["blocked", "stopped", "unknown", "stale", "foreign", "enough", "low_target"])
def test_no_growth_on_missing_or_contradictory_evidence(factory, change):
    prior = factory.prior["machines"][1]
    if change == "blocked":
        prior["status"] = "full_output"
    elif change == "stopped":
        prior["products_finished"] = 20
    elif change == "unknown":
        factory.state["science_sps"] = None
    elif change == "stale":
        factory.prior["tick"] = factory.facts["tick"]
    elif change == "foreign":
        prior["unit_number"] = 999
    elif change == "enough":
        factory.state["science_sps"]["recent"]["produced"] = factory.targets
    else:
        factory.targets = dict.fromkeys(SCIENCE_PACKS, .01)
        factory.state["target"] = .01
    assert AC not in options(factory)


def test_only_compatible_enabled_rows_and_reconcile_before_growing(factory):
    catalog = factory.facts["recipe_observations"]
    catalog["productivity-module"]["enabled"] = False
    catalog["electric-furnace"]["ingredients"][0]["type"] = "fluid"
    factory.rows["rail"] = dict(planned=2, acknowledged=())
    offered = options(factory)
    assert offered["rail"]["features"]["rate_action"] == "reconcile"
    assert offered["rail"]["params"]["machines"] == 2
    assert not {"productivity-module", "electric-furnace"} & offered.keys()
    factory.rows.pop(RED)
    assert not options(factory)


def test_foreign_sidecar_cannot_authorize_commissioning(tmp_path, factory):
    session = SimpleNamespace(script_output=tmp_path, episode_id="current")
    path = tmp_path/"dedicated-science/current/nauvis-player.json"
    path.parent.mkdir(parents=True)
    path.write_text('{"episode_id":"other","version":2,"rows":{}}')
    factory.rows = science_row_census(session)
    assert factory.rows is None and not options(factory)


def test_supply_graph_opens_independent_work_before_first_pack(factory):
    from training.laya_clean_runner import ROOT, Settings
    from training.laya_variants import apply, load_variant

    variants = ROOT / "docs/rl/laya_variants"
    control, policy, runtime = apply(load_variant(variants / "ops-science-rate-frontier.json"))
    assert apply(load_variant(variants / "ops-science-supply-graph.json")) == (
        replace(control, ops_science_supply_graph=True), policy, runtime)
    assert not Settings().ops_science_supply_graph

    f = factory
    recipes = f.facts["recipe_observations"]
    recipes[RED] = recipe(RED, 1, 5, **{"copper-plate": 1})
    recipes[GREEN] = recipe(GREEN, 1, 6, **{"iron-plate": 1})
    recipes["iron-stick"] = recipe("iron-stick", 2, .5, **{"iron-plate": 1})
    recipes["copper-cable"] = recipe("copper-cable", 2, .5, **{"copper-plate": 1})
    f.state["previous"]["packs"] = dict.fromkeys(SCIENCE_PACKS, 1)
    board = compile_status(f.facts, f.targets)
    graph = science_supply_graph(board, f.facts, {}, f.state)
    history = [dict(operation="scale_production", params={"item": RED}, need_id=f"science-line:{RED}",
                    ok=False, code="material_shortage")]
    menu = dedicated_science_options({"options": []}, board, f.facts, history, None, measurement_only=False,
                                     sequential_packs=True, incremental_lab_feeds=True, supply_graph=graph)
    for _ in range(2):
        add_rate_frontier(menu, board, f.facts, None, {}, f.state, supply_graph=graph)
    offers = {o["product"]: o for o in menu["options"]}
    assert set(offers) == {*SCIENCE_PACKS, "iron-stick", "copper-cable"}
    assert offers["copper-cable"]["features"]["prerequisite_for"] == [BLUE, PURPLE]
    assert len(menu["options"]) == len(menu["needs"]) == len(offers)
    # The survey contains a rail machine, but that mall copy cannot unlock the assembly chain.
    assert all(o["params"]["machines"] == 1 for o in offers.values())
    history[0].update(ok=True, code="producing", details={"crafts": 1})
    resumed = dedicated_science_options({"options": []}, board, f.facts, history, None,
                                        measurement_only=False, supply_graph=graph)
    assert {o["product"] for o in resumed["options"]} == {GREEN, BLUE, PURPLE}
    assert not science_supply_graph(board, f.facts, None, f.state)
    assert not science_supply_graph(board, {**f.facts, "tick": 4201}, {}, f.state)
    recipes["iron-stick"]["enabled"] = False
    assert not science_supply_graph(board, f.facts, {}, f.state)


def test_science_only_demand_cannot_erase_real_construction_or_loan():
    from training.laya_ops_runner import compile_options

    graph = {"rail": (), "electric-furnace": (), "productivity-module": (), "inserter": ()}
    economics = {"projects": {"open": {"target_item": "electric-furnace"}},
                 "loans": [{"making": "productivity-module"}]}
    assert not science_only_products(graph, {**economics, "loans": None})
    board = {"targets": {PURPLE: .25}, "needs": [
        {"item": i, "condition": "unbuilt", "goal_required_per_s": 1} for i in graph]}
    history = [dict(operation="mall_slot", params={"item": "iron-gear-wheel"}, ok=True),
               dict(operation="scale_production", params={"item": PURPLE}, ok=False,
                    code="material_shortage", stock_at={"inserter": 1},
                    details={"required": {"inserter": 4}, "available": {"inserter": 1}})]
    menu = compile_options(board, history, enabled_recipes=dict.fromkeys(graph, True),
                           stock={"inserter": 1}, dedicated_products=science_only_products(graph, economics))
    offers = {o["product"]: o["params"] for o in menu["options"] if o["family"] == "produce"}
    assert set(offers) == {"electric-furnace", "productivity-module", "inserter"}
    assert offers["inserter"] == {"item": "inserter", "stock_target": 4}


def test_balanced_start_sizes_the_whole_graph_and_keeps_the_fallback(factory):
    from training.laya_clean_runner import ROOT, Settings
    from training.laya_science_frontier import add_balanced_starts
    from training.laya_variants import apply, load_variant

    variants = ROOT / "docs/rl/laya_variants"
    control, policy, runtime = apply(load_variant(variants / "ops-science-supply-graph.json"))
    assert apply(load_variant(variants / "ops-science-balanced-start.json")) == (
        replace(control, ops_science_balanced_start=True), policy, runtime)
    assert not Settings().ops_science_balanced_start

    f = factory
    recipes = f.facts["recipe_observations"]
    recipes[RED] = recipe(RED, 1, 5, **{"copper-plate": 1})
    recipes[GREEN] = recipe(GREEN, 1, 6, **{"iron-plate": 1})
    recipes["iron-stick"] = recipe("iron-stick", 2, .5, **{"iron-plate": 1})
    recipes["copper-cable"] = recipe("copper-cable", 2, .5, **{"copper-plate": 1})
    f.state["previous"]["packs"] = dict.fromkeys(SCIENCE_PACKS, 1)
    board = compile_status(f.facts, f.targets)
    graph = science_supply_graph(board, f.facts, {}, f.state)
    menu = dedicated_science_options({"options": []}, board, f.facts, [], None, measurement_only=False,
                                     sequential_packs=True, incremental_lab_feeds=True, supply_graph=graph)
    add_rate_frontier(menu, board, f.facts, None, {}, f.state, supply_graph=graph)
    single = deepcopy(menu)
    for _ in range(2):
        add_balanced_starts(menu, board, f.facts, {}, graph)
    sizes = {o["product"]: o["params"]["machines"] for o in menu["options"] if o["features"].get("balanced_start")}
    # Shared AC needs 14.5 machines. One 12-machine packet scales every branch by 12/14.5.
    assert sizes == {RED: 3, GREEN: 3, BLUE: 5, PURPLE: 3, "copper-cable": 2}
    assert menu["options"][:len(single["options"])] == single["options"]
    for need in menu["needs"]:
        assert need["options"] == [o["option_id"] for o in menu["options"] if o["need_id"] == need["need_id"]]
    rejected = deepcopy(single)
    add_balanced_starts(rejected, board, f.facts, None, graph)
    add_balanced_starts(rejected, board, f.facts, {}, {})
    assert rejected == single
    add_balanced_starts(rejected, board, f.facts, {PURPLE: {"planned": 1, "acknowledged": ()}}, graph)
    assert [o["params"]["machines"] for o in rejected["options"] if o["product"] == PURPLE] == [1]
    for attempted in (1, 3):
        resumed = deepcopy(single)
        receipt = dict(operation="scale_production", need_id=f"science-line:{PURPLE}", ok=False,
                       code="material_shortage", params={"item": PURPLE, "machines": attempted})
        add_balanced_starts(resumed, board, f.facts, {}, graph, [receipt])
        assert {o["params"]["machines"] for o in resumed["options"] if o["product"] == PURPLE} == {1, attempted}
    for code, reason, sizes in (
        ("science_source_construction", None, {1, 3}),
        ("science_source_power", None, {1, 3}),
        ("needs_extend", "foundation_unverified", {1, 3}),
        ("needs_extend", "foundation_plate_capacity", {1}),
        ("dedicated_science_site_wait", None, {1}),
    ):
        resumed = deepcopy(single)
        prior = dict(receipt, params={"item": PURPLE, "machines": 1}, code=code, details={"reason": reason})
        add_balanced_starts(resumed, board, f.facts, {}, graph, [prior])
        assert {o["params"]["machines"] for o in resumed["options"] if o["product"] == PURPLE} == sizes


def test_balanced_pack_draft_preserves_its_funding_and_retry_identity(factory):
    from training.laya_ops_runner import apply_site_retry_facts, construction_packets

    owner = f"dedicated_science_{PURPLE}_0"
    need = f"science-line:{PURPLE}"
    key = f"op.scale_production.dedicated.{PURPLE}.2"
    params = dict(item=PURPLE, machines=2, stock_target=1)
    refusal = dict(operation="scale_production", option_id=key, params=params, need_id=need,
                   code="material_shortage", tick=4100, ok=False, stock_at={"fast-inserter": 1},
                   details=dict(stage=owner, required={"fast-inserter": 4}, available={"fast-inserter": 1}))
    history = [refusal, {"operation": "wait", "tick": 4110, "ok": True}]

    def project(rows):
        return dedicated_science_options(
            {"options": []}, {"targets": {PURPLE: .1}}, factory.facts, history, None,
            measurement_only=False, incremental_lab_feeds=True, supply_graph={PURPLE: ("rail",)}, science_rows=rows)

    menu = project({PURPLE: {"planned": 2, "acknowledged": ()}})
    assert menu["needs"] == [{"need_id": need, "condition": "available", "options": [key]}]
    assert menu["options"][0]["params"] == params
    apply_site_retry_facts(menu, history, 4200, {"fast-inserter": 1}, {})
    assert menu["options"][0]["features"]["unchanged_failure"]
    packet = construction_packets(menu, history, {})[key]
    assert packet["owner"] == owner and packet["unreserved_bill"] == {"fast-inserter": 3}
    ready = {owner: {"active": True, "missing": {}}}
    assert construction_packets(menu, history, {"projects": ready})[key]["unreserved_bill"] == {}
    for stale in (None, {}, {PURPLE: {"planned": 3}}):
        fallback = project(stale)
        assert fallback["options"][0]["params"]["machines"] == 1
        assert next(iter(construction_packets(fallback, history, {}).values()))["owner"] is None


def test_repeated_science_source_refusal_needs_a_current_matching_remedy():
    """Outlets C0-requests-s99615, decisions 160-162. The iron foundation was still missing."""
    from training.laya_clean_runner import ROOT, Settings
    from training.laya_ops_runner import WAIT_EXPIRY, add_science_source_retry_facts
    from training.laya_variants import apply, load_variant

    variants = ROOT / "docs/rl/laya_variants"
    control, policy, runtime = apply(load_variant(variants / "ops-construction-queue.json"))
    assert apply(load_variant(variants / "ops-science-source-retry.json")) == (
        replace(control, ops_science_source_retry=True), policy, runtime)
    assert not Settings().ops_science_source_retry

    params = dict(item=RED, machines=1, stock_target=1)
    key = f"science-line:{RED}"
    previous = dict(operation="scale_production", need_id=key, params=params, ok=False, tick=327081,
                    code="needs_extend", product_delta=0, details=dict(extraction="iron-plate",
                    target_item="iron-gear-wheel", consumer="iron-gear-wheel", reason="foundation_unverified"))
    last = dict(previous, tick=327354)
    foundation = dict(option_id="op.foundation.iron-plate", family="foundation", product="iron-plate",
                      params={"recipe": "iron-plate"}, features={"needs_extend_for": ["iron-gear-wheel"]})

    def retry(results, tick=327605, remedies=(foundation,)):
        science = dict(family="scale_production", need_id=key, params=params, product=RED,
                       features={"dedicated_science_line": True})
        menu = {"options": [science, *remedies]}
        add_science_source_retry_facts(menu, results, tick)
        assert menu["options"][0] is science
        return science["features"].get("awaiting_plate_operation")

    pair = [previous, last]
    # An unrelated production confirmation cannot prove that the foundation changed.
    unrelated = dict(operation="produce", params={"item": "inserter"}, ok=True, code="producing")
    assert retry([*pair, unrelated]) == foundation["option_id"]
    assert not retry([last])
    assert not retry(pair, remedies=())
    assert not retry(pair, tick=previous["tick"] + WAIT_EXPIRY)
    assert not retry([previous, dict(last, product_delta=1)])
    assert not retry([previous, dict(last, params=dict(params, machines=2))])
    assert not retry([previous, dict(last, details=dict(last["details"], reason="foundation_plate_capacity"))])
    assert not retry([*pair, dict(operation="foundation", params=foundation["params"], ok=True)])


def test_first_lab_can_recheck_a_crafted_row_after_an_unfunded_order(factory):
    from training.laya_research import ResearchObjective, add_research_options
    from training.laya_science_frontier import crafted_pack_rows

    facts = factory.facts
    machine = facts["machines"][0]
    machine.update(status="full_output", products_finished=16)
    factory.rows[RED]["planned"] = 2  # The second assembler is only a draft.
    observed = dict(surface="nauvis", force="player", tick=facts["tick"], available=True,
                    technology={"science_packs": dict.fromkeys(SCIENCE_PACKS, 1)},
                    owned_labs={"state": "unowned"}, labs={"total": 0, "working": 0})
    refusal = dict(operation="scale_production", need_id=f"science-line:{RED}", params={"item": RED},
                   tick=4000, ok=False, code="material_shortage")
    board = {"targets": factory.targets, "needs": []}

    def offered(history, rows):
        menu = add_research_options({"options": []}, board, observed, facts, ResearchObjective(),
                                    dedicated=True, incremental_lab_history=history, crafted_rows=rows)
        return [o for o in menu["options"] if o["family"] == "research_labs"]

    assert not offered([refusal], ())
    candidates = crafted_pack_rows(factory.rows, facts, observed)
    lab, = offered([refusal], candidates)
    assert lab["params"] == {"count": 1, "packs": {RED: 1}}
    assert lab["features"]["first_lab_crafted_packs"] == [RED]
    assert "funded_ready" not in lab["features"]
    broken = dict(operation="research_labs", code="research_lab_source_wait", tick=4100, details={"item": RED})
    assert not offered([refusal, broken], candidates)
    assert not offered([dict(refusal, code="dedicated_science_occupied")], candidates)
    assert not crafted_pack_rows(factory.rows, facts, dict(observed, tick=4100))
    assert not crafted_pack_rows(factory.rows, facts, dict(observed, force="other"))
    for change in ({"products_finished": 0}, {"unit_number": None}, {"position": {"x": 4.5, "y": 5.5}}):
        assert not crafted_pack_rows(factory.rows, dict(facts, machines=[dict(machine, **change)]), observed)


@pytest.mark.parametrize("percent,expected", [(0, 25), (10, 28), (25, 32)])
def test_sizing_uses_speed_yield_and_spare_without_inflating_demand(factory, percent, expected):
    from training.laya_science_frontier import size_dedicated_rows

    spec = factory.facts["recipe_observations"][RED]
    spec.update(productivity_bonus=.25, machine_speeds={"assembling-machine-2": .8})
    board = {"targets": {RED: 5}}
    menu = dedicated_science_options({"options": [], "needs": []}, board, factory.facts, [], None,
                                     measurement_only=False, incremental_lab_feeds=True)
    plan = size_dedicated_rows(menu, board, factory.facts, {}, percent)[RED]
    assert plan["minimum_machines"] == 25 and plan["design_machines"] == expected
    assert plan["tier"] == "assembling-machine-2" and plan["per_machine_per_s"] == pytest.approx(.2)
    option, = menu["options"]
    assert option["params"]["machines"] == expected and option["params"]["demand_rate"] == 5
    assert menu["needs"][0]["options"] == [option["option_id"]] == [f"op.scale_production.dedicated.{RED}.{expected}"]


def test_sizing_physical_limit_and_existing_draft(factory):
    from training.laya_science_frontier import size_dedicated_rows

    board = {"targets": {PURPLE: 1}}
    menu = dedicated_science_options({"options": [], "needs": []}, board, factory.facts, [], None,
                                     measurement_only=False, incremental_lab_feeds=True)
    plans = size_dedicated_rows(menu, board, factory.facts, {PURPLE: {"planned": 4}}, 25)
    assert plans[PURPLE]["minimum_machines"] == 14
    assert plans[PURPLE]["row_limit_per_s"] == .75  # 30 rails per three packs
    assert plans[PURPLE]["unserved_per_s"] >= .25
    assert plans["rail"]["required_per_s"] == 10
    assert plans["rail"]["row_demand_per_s"] == pytest.approx(plans[PURPLE]["row_demand_per_s"] * 10)
    assert menu["options"][0]["params"]["machines"] == 4
    menu["options"][0]["features"]["lab_source_repair"] = "power"
    unchanged = deepcopy(menu)
    size_dedicated_rows(menu, board, factory.facts, {}, 10)
    assert menu == unchanged
    assert size_dedicated_rows(menu, board, factory.facts, None, 10) == {}


def test_sizing_variants_change_only_headroom_and_reject_invalid_values(tmp_path):
    import json
    from training.laya_clean_runner import ROOT
    from training.laya_variants import VariantError, apply, load_variant

    variants = ROOT / "docs/rl/laya_variants"
    control, policy, runtime = apply(load_variant(variants / "ops-forecast-compact-science-rows.json"))
    assert control.science_row_headroom_percent is None
    for pct in (0, 10, 25):
        variant = load_variant(variants / f"ops-science-sizing-{pct}.json")
        test, rules, clock = apply(variant)
        assert (test, rules, clock) == (replace(control, science_row_headroom_percent=pct, catalog=test.catalog),
                                         policy, runtime)
    for value in (True, 0.25, -1, 101, None):
        variant["settings"]["science_row_headroom_percent"] = value
        path = tmp_path / "variant.json"
        path.write_text(json.dumps(variant))
        with pytest.raises(VariantError, match="headroom"):
            load_variant(path)


def test_no_repeat_expansion_when_the_first_lane_is_full(factory):
    from training.laya_science_frontier import size_dedicated_rows

    menu = {"options": [options(factory)[AC]], "needs": [{"options": [options(factory)[AC]["option_id"]]}]}
    board = {"targets": factory.targets}
    plans = size_dedicated_rows(menu, board, factory.facts, {AC: {"planned": 20}}, 0)
    assert plans[AC]["row_machines"] < 20
    assert menu == {"options": [], "needs": []}
