# Path: tests/test_laya_science_frontier.py | Purpose: Check pack-independent commissioning and capacity derived from actual dedicated hardware.
from copy import deepcopy
from types import SimpleNamespace

import pytest

from orchestrator.dedicated_science import science_row_census
from training.laya_factory_status import compile_status
from training.laya_research import SCIENCE_PACKS, dedicated_science_options
from training.laya_science_frontier import add_rate_frontier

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
