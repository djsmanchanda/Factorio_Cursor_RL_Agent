# Path: tests/test_science_throughput_routes.py | Purpose: Exercise constrained row search and fresh, funded ore replacements.
from dataclasses import replace
from pathlib import Path

import pytest

from orchestrator import construction_coverage, operation_facts, science_feedstocks as feed
from orchestrator.material_reservations import plan_material_bill
from orchestrator.session_config import OperationSessionConfig, use_session_config
from orchestrator.stage_transport import plan_new_belt_link
from orchestrator.work_state import WorkStateSignal
from planners.plan_validation import validate_build_plan
from tests.test_science_belt_budget import survey
from training.laya_variants import apply, load_variant

pytestmark = pytest.mark.deterministic


@pytest.mark.parametrize("lever", ["route-focus", "repair-budget", "rate-frontier"])
def test_each_variant_is_one_factor(lever):
    docs = Path("docs/rl/laya_variants")
    control, policy, runtime = apply(load_variant(docs / "ops-dedicated-science-seq-shared-no-scoped-loan-recovery.json"))
    key = "ops_science_" + lever.replace("-", "_")
    assert getattr(control, key) is False
    assert apply(load_variant(docs / f"ops-science-{lever}.json")) == (
        replace(control, **{key: True}), policy, runtime)


def test_purple_focus_only_changes_the_trunk_search_setting():
    docs = Path("docs/rl/laya_variants")
    control, policy, runtime = apply(load_variant(docs / "ops-purple-w7-trunk.json"))
    assert control.ops_science_fluid_trunk and not control.ops_science_route_focus
    treatment, *rest = apply(load_variant(docs / "ops-purple-w8-focus.json"))
    assert Path(treatment.catalog).read_bytes() == Path(control.catalog).read_bytes()
    assert treatment == replace(control, catalog=treatment.catalog, ops_science_route_focus=True)
    assert rest == [policy, runtime]


def test_scale_operation_reopens_exact_first_search(tmp_path, monkeypatch):
    from tests.test_laya_async_invocations import check_route_capture

    check_route_capture(tmp_path, monkeypatch, "scale_production")


def test_focus_uses_same_survey_and_bound_for_science_only(monkeypatch):
    from planners import belt_bridge

    blocked = {(10, y) for y in range(-2, 13)}
    survey(monkeypatch, blocked)
    original, observed, facts = belt_bridge.plan_belt_route, [], []

    def observe(*args, **kwargs):
        observed.append("focus_observer" in kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(belt_bridge, "plan_belt_route", observe)

    def search(name="row", cap=60):
        return plan_new_belt_link(None, "nauvis", source=(.5, .5), destination=(22.5, 12.5),
                                  source_heading="east", heading="east", owner="example",
                                  max_search_nodes=cap, reserved_plan={"phases": [{"name": name, "actions": []}]})

    with operation_facts.capture(facts.append):
        with pytest.raises(WorkStateSignal, match="exceeded 60"):
            search()
        with use_session_config(OperationSessionConfig(science_route_focus=True)):
            with pytest.raises(WorkStateSignal, match="exceeded 60"):
                search("unrelated")
            assert observed == [False, False] and facts == []
            with pytest.raises(WorkStateSignal, match="exceeded 3"):
                search(cap=3)
            route = search()
            validate_build_plan(feed._plan(route))
            assert not any(feed.entity_footprint_tiles(a) & blocked for a in route)
            search(cap=100_000)  # Completes before half its budget: no switch, no fact.
    assert observed == [False, False, True, True, True]
    assert facts == [
        {"kind": "science_route_focus", "owner": "example", "source": (.5, .5), "destination": (22.5, 12.5),
         "attempt": 1, "max_search_nodes": cap, "expanded": cap // 2, "result": result}
        for cap, result in [(3, "search_limit"), (60, "route")]
    ]


def test_focus_observer_reports_only_the_actual_weight_switch():
    from planners.belt_bridge import plan_belt_route
    from planners.transport_occupancy import Occupant, RouteOccupancy

    wall = Occupant("terrain", frozenset({(10, y) for y in range(-2, 13)}))
    kwargs = dict(belt_type="transport-belt", occupancy=RouteOccupancy((wall,)), district_id="row",
                  source_heading="east", destination_heading="east")
    for focus, cap, expected in [(True, 60, [30]), (True, 100_000, []), (False, 60, [])]:
        switches = []
        route = plan_belt_route((.5, .5), (22.5, 12.5), max_search_nodes=cap, focus_after_half=focus,
                                focus_observer=switches.append, **kwargs)
        assert switches == expected
        assert route == plan_belt_route((.5, .5), (22.5, 12.5), max_search_nodes=cap, focus_after_half=focus,
                                        **kwargs)


@pytest.mark.parametrize("full_capture", [False, True])
def test_first_focus_switch_survives_journal_reopen_with_exact_search_limit(tmp_path, monkeypatch, full_capture):
    import json
    from orchestrator import belt_route_evidence
    from tests.test_laya_async_invocations import session

    s, submissions = session(tmp_path)
    s.science_route_focus_enabled = True
    s.capture_capability_facts = full_capture
    survey(monkeypatch, {(10, y) for y in range(-2, 13)})

    def link(owner):
        return plan_new_belt_link(s.client, "nauvis", source=(.5, .5), destination=(22.5, 12.5),
                                  source_heading="east", heading="east", owner=owner, max_search_nodes=3,
                                  reserved_plan={"phases": [{"name": "row", "actions": []}]})

    def try_links():
        with pytest.raises(WorkStateSignal, match="exceeded 3"):
            link("first")
        return link("second")

    s._operations = lambda: {"scale_production": try_links}
    result = s.run("scale_production")
    assert result["code"] == "dedicated_belt_route_wait" and not submissions
    record = json.loads((s.invocations.directory / (result["operation_id"] + ".json")).read_text())
    limit, focus = record["facts"]
    assert focus["kind"] == "science_route_focus" and focus["owner"] == "first"
    assert focus["expanded"] == 1 and focus["result"] == "search_limit"
    assert limit["kind"] == belt_route_evidence.SEARCH_LIMIT_FACT
    assert "focus_observer" not in limit["parameters"]
    assert belt_route_evidence.replay_search_limit(limit).reason == "search_limit"


@pytest.fixture
def repair(monkeypatch):
    # Two disconnected surface regions. Reaching the first drill requires a tunnel.
    survey(monkeypatch, {(x, 19) for x in range(0, 60)} | {(x, 20) for x in range(32, 36)})
    sites = [((32.5, 16.5), "east", [{"name": "medium-electric-pole", "position": [34.5, 14.5]}]),
             ((31.5, 24.5), "north", [{"name": "medium-electric-pole", "position": [33.5, 24.5]}])]
    monkeypatch.setattr(feed, "_ore_replacement_candidates", lambda *_: (True, sites))
    entry = (29.5, 20.5), "north", "west", (30.5, 20.5)
    monkeypatch.setattr(feed, "_clear_ore_entry_sides", lambda *_: [entry])
    manifest = {"endpoint": [29.5, 19.5, "east"], "centre": [27.5, 19.5]}

    def choose(stock, *, enabled=True):
        calls, facts = [], []

        def available(*args):
            calls.append(args[-1])
            return stock[len(calls) - 1]

        monkeypatch.setattr(construction_coverage, "_owner_construction_stock", available)
        with use_session_config(OperationSessionConfig(science_repair_budget=enabled)), operation_facts.capture(facts.append):
            rep, reason = feed._choose_ore_replacement(None, "iron-ore", manifest, {})
        assert not reason and rep["dispatch_started"] is False
        feed._validate_replacement_record("iron-ore", manifest, rep, set(), set())
        return rep, calls, facts

    return choose


def test_choose_funded_alternative_before_pin_then_recheck_owner(repair):
    original, _, _ = repair([], enabled=False)
    assert plan_material_bill(original["plan"]) == {"electric-mining-drill": 1, "transport-belt": 13, "underground-belt": 2}
    stock = {"electric-mining-drill": 1, "transport-belt": 5}
    rep, calls, facts = repair([stock, stock])
    assert calls == ["science_source_iron-ore_" + p["sha256"][:12] for p in (original, rep)]
    assert plan_material_bill(rep["plan"]) == stock
    assert facts[0]["selected"] and facts[0]["attempts"] == 2
    # The proposed owner's hold is smaller. No unfunded substitution.
    fallback, _, evidence = repair([stock, {**stock, "transport-belt": 4}])
    assert fallback == original and not evidence[0]["selected"]


@pytest.mark.parametrize("stock", [None, {"electric-mining-drill": 1, "transport-belt": 4},
                                    {"electric-mining-drill": 1, "transport-belt": 13, "underground-belt": 2}])
def test_unavailable_or_adequate_stock_keeps_original(repair, stock):
    assert repair([stock])[0] == repair([], enabled=False)[0]
