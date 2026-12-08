# Path: tests/test_wave19_power_menu.py | Purpose: Verify that native grid facts expose selectable power repairs.

import json

import pytest

from training.laya_factory_status import local_production
from training.laya_guided_policy import GuidedPolicy
from training.laya_ops_runner import POWER_OPERATIONS, compile_options, run

pytestmark = pytest.mark.ops

ITEM = "copper-cable"
POLE = "medium-electric-pole"
POSITION = {"x": 153.5, "y": -23.5}
BOARD = {"needs": [{"item": ITEM, "condition": "power_limited", "goal_required_per_s": 2},
                   {"item": "iron-plate", "condition": "unbuilt", "goal_required_per_s": 1}]}
DEAD = {"has_generation": False, "available_generation_w": 0, "requested_load_w": 6000, "satisfaction": 0}
DEFICIT = {"has_generation": True, "available_generation_w": 3600,
           "requested_load_w": 7200, "satisfaction": 0.5}


def _sample(grid, status, *, position=POSITION):
    machine = {"item": ITEM, "unit": 10, "position": position, "status": status}
    if grid is not None:
        machine["grid"] = "9"
    return {"tick": 180, "machines": {"10": machine}, "grids": {"9": grid} if grid is not None else {}}


def _menu(grid, status, results=(), *, position=POSITION, board=BOARD):
    return compile_options(board, list(results), tick=180, stock={POLE: 2},
                           local=local_production(_sample(grid, status, position=position), None))


def _power(menu):
    return [option for option in menu["options"] if option["family"] in POWER_OPERATIONS]


@pytest.mark.parametrize("grid", [None, DEAD], ids=["unwired", "dead_grid"])
def test_bridge_is_selectable_at_the_unpowered_consumer(grid):
    menu = _menu(grid, "no_power")
    row, = _power(menu)
    assert row["family"] == "power_bridge" and row["params"] == POSITION
    assert row["need_id"] == f"item:{ITEM}"
    assert row["option_id"] in next(need["options"] for need in menu["needs"] if need["need_id"] == row["need_id"])
    assert row["features"]["machine_grid"] == ("9" if grid else None)
    assert row["features"]["consumer_status"] == "no_power"
    assert not row["features"]["bill_known"]


def test_bridge_prices_only_a_matching_pole_shortfall():
    receipt = {"operation": "scale_production", "ok": False, "code": "material_shortage",
               "tick": 150, "params": {"item": "chemical-science-pack"},
               "details": {"stage": "power_bridge", "required": {POLE: 9}, "available": {POLE: 2},
                           "consumer_position": [POSITION["x"], POSITION["y"]], "remaining_bridge_bill": {POLE: 9}},
               "stock_at": {POLE: 2}}
    row, = _power(_menu(DEAD, "no_power", [receipt]))
    assert row["bill"] == {POLE: 9}
    assert row["features"]["last_construction_shortfall"] == {POLE: 7}
    assert row["features"]["remaining_bridge_bill"] == {POLE: 9}
    assert row["features"]["last_attempt_tick"] == 150
    assert row["features"]["unchanged_failure"] is True
    other, = _power(_menu(DEAD, "no_power", [receipt], position={"x": 30, "y": 40}))
    assert not other["features"]["bill_known"]


def test_joined_deficit_offers_one_steam_row_for_the_grid():
    sample = _sample(DEFICIT, "low_power")
    machine = sample["machines"]["10"]
    machine["inserters"] = {"20": {"unit": 20, "grid": "9", "position": {"x": 154.5, "y": -23.5},
                                  "role": "output", "status": "low_power"}}
    row, = _power(compile_options(BOARD, [], local=local_production(sample, None)))
    assert row["family"] == "bootstrap_steam" and row["params"] == POSITION
    assert row["features"]["has_generation"] is True
    assert row["features"]["requested_load_w"] == 7200
    assert row["features"]["satisfaction"] == 0.5


@pytest.mark.parametrize(("code", "details"), [
    ("material_shortage", {"stage": "bootstrap-steam:episode", "required": {"boiler": 1, "steam-engine": 2},
                           "available": {"steam-engine": 1}, "coal_source": [10, 20], "water_source": [30, 40]}),
    ("bootstrap_steam_coal_wait", {"prerequisite": "a serviced coal mine"}),
    ("bootstrap_steam_water_unavailable", {"prerequisite": "a legal east/west shoreline for water",
                                           "coal_source": [10, 20]}),
    ("bootstrap_steam_coal_route_unavailable", {"prerequisite": "a clear coal belt approach",
                                                "coal_source": [10, 20], "water_source": [30, 40],
                                                "coal_destination": [30, 41]}),
])
def test_steam_carries_the_last_typed_prerequisite(code, details):
    receipt = {"operation": "bootstrap_steam", "ok": False, "code": code, "tick": 150,
               "params": POSITION, "details": details}
    row, = _power(_menu(DEFICIT, "low_power", [receipt]))
    assert row["features"]["last_code"] == code
    assert row["features"]["last_attempt_tick"] == 150
    for fact in details.keys() - {"stage", "required", "available"}:
        assert row["features"][fact] == details[fact]
    if code == "material_shortage":
        assert row["bill"] == details["required"]
        assert row["features"]["last_construction_shortfall"] == {"boiler": 1, "steam-engine": 1}


def test_satisfied_grid_preserves_the_entire_menu_and_guided_distribution():
    board = {"needs": [dict(BOARD["needs"][0], condition="satisfied"), BOARD["needs"][1]]}
    baseline = compile_options(board, [], tick=180, stock={POLE: 2})
    policy = GuidedPolicy(1)
    state = {"guidelines": [{"rule_id": rule} for rule in policy.preferences],
             "observation_digest": {"factory_status": {"needs": board["needs"]}}}
    for grid in ({**DEFICIT, "satisfaction": 1}, {**DEAD, "satisfaction": 1}, {}):
        menu = _menu(grid, "working", board=board)
        assert not _power(menu)
        assert menu == baseline
        assert policy.distribution(state, menu) == policy.distribution(state, baseline)


def test_runner_dispatches_the_power_row_from_the_live_menu_path(tmp_path):
    class World:
        runtime = "disposable_saved_world"

        def query(self):
            return {"tick": 180, "surface": "nauvis", "force": "player", "production": {}, "consumption": {},
                    "machines": [], "networks": {}, "ports": [], "recipes": {}}

        def _read_observation(self, _body):
            return {"ok": True, "value": _sample(DEAD, "no_power")}

    class Session:
        def run(self, operation, **params):
            assert operation == "power_bridge" and params == POSITION
            return {"ok": True, "operation": operation, "params": params, "code": "done"}

        def close(self):
            pass

    class ChooseBridge(GuidedPolicy):
        def choose(self, state, menu):
            row, = _power(menu)
            return {"option_id": row["option_id"], "need_id": row["need_id"], "probability": 1, "rules": []}

    run(World(), ChooseBridge(1), journal=tmp_path / "journal.jsonl", decisions=1, measure_ticks=300,
        seed=1, run_id="power-menu", session=Session())
    record = json.loads((tmp_path / "decision-states.jsonl").read_text())
    row, = _power(record)
    assert row["features"]["power_sample_tick"] == 180
    assert record["choice"]["option_id"] == row["option_id"]
    assert record["outcome"]["code"] == "done"
