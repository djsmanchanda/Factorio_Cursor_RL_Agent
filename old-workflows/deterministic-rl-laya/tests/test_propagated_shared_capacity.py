# Path: tests/test_propagated_shared_capacity.py | Purpose: Shared-input admission uses the same propagated effective draw the recursion books.
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import dedicated_science as science
from orchestrator import science_feedstocks
from orchestrator.session_config import OperationSessionConfig, use_session_config
from orchestrator.work_state import WorkStateSignal
from planners.recipe_data import LINE_RECIPES, MACHINE_CAPABILITIES, MACHINE_SPEEDS

pytestmark = pytest.mark.deterministic

CATALOG_PATH = Path(__file__).parent / "fixtures/player_recipe_catalog.json"
PLATE = [10.5, 10.5, "south"]
CABLE_TO_EC = [30.5, 20.5, "south"]


@pytest.fixture
def catalog_recipes():
    dictionaries = (LINE_RECIPES, MACHINE_CAPABILITIES, MACHINE_SPEEDS)
    snapshots = [copy.deepcopy(data) for data in dictionaries]
    catalog = json.loads(CATALOG_PATH.read_text())
    science.install_catalog_line_recipes(catalog)
    science.install_catalog_machines(catalog)
    try:
        yield
    finally:
        for data, snapshot in zip(dictionaries, snapshots, strict=True):
            data.clear()
            data.update(snapshot)


def w7_record(booked_ec=4.4):
    """W7 trunk s206151 final row: 2 EC machines; cable books EC 4.4/s, AC 0.667/s and a provider (target 84)."""
    return {"version": 2, "episode_id": "fixture", "rows": {
        "copper-cable": {
            "sources": {"copper-plate": PLATE},
            "ports": {"electronic-circuit": CABLE_TO_EC, "advanced-circuit": [31.5, 20.5, "south"],
                      "logistic-provider": [32.5, 20.5, "south"]},
            "packets": [{"count": 4, "plan": {}, "ack": "ok"}],
            "science_rates": {"electronic-circuit": booked_ec, "advanced-circuit": 2 / 3},
            "logistic_target": 84,
        },
        "electronic-circuit": {
            "sources": {"iron-plate": PLATE, "copper-cable": CABLE_TO_EC},
            "ports": {"advanced-circuit": [40.5, 20.5, "south"], "inserter": [41.5, 20.5, "south"]},
            "packets": [{"count": 2, "plan": {}, "ack": "ok"}],
            "science_rates": {"advanced-circuit": 1 / 6, "inserter": 0.25},
        },
    }}


def other_draw(record):
    rates, demand = science._shared_demand("copper-cable", record["rows"]["copper-cable"], record, None, None, 84)
    return demand - rates["electronic-circuit"]


def test_bounded_demand_admits_installed_rows_that_nominal_rejects(catalog_recipes):
    record = w7_record()
    nominal = science._recipe_rate("electronic-circuit", 2, "copper-cable")
    assert other_draw(record) + nominal > science.ROW_BELT_CAPACITY  # the replayed whole-machine rejection
    assert science._shared_input_machine_limit("electronic-circuit", "copper-cable", record) < 2
    # EC serves 0.417/s, so cable draws max(booked 4.4, 1.25) and the row stays at 6.12 <= 7.5/s.
    assert other_draw(record) + 4.4 <= science.ROW_BELT_CAPACITY
    assert science._shared_input_machine_limit("electronic-circuit", "copper-cable", record, 1 / 6 + 0.25) is None


def test_true_overload_still_rejects_or_keeps_whole_machine_cap(catalog_recipes):
    record = w7_record()
    whole = science._shared_input_machine_limit("electronic-circuit", "copper-cable", record)
    # A bound whose actual cable draw (6/s) overfills the row falls back to nominal machines that fit.
    assert science._shared_input_machine_limit("electronic-circuit", "copper-cable", record, 2.0) == whole
    # Prior bookings alone overfill the row: nothing is admissible, however small the new bound.
    overbooked = w7_record(booked_ec=6.0)
    assert other_draw(overbooked) + 6.0 > science.ROW_BELT_CAPACITY
    assert science._shared_input_machine_limit("electronic-circuit", "copper-cable", overbooked, 0.01) == 0


def advance_w7(tmp_path, monkeypatch, record, *, propagated):
    monkeypatch.setattr(science, "_load", lambda _s: record)
    monkeypatch.setattr(science, "_save", lambda *_a: None)
    monkeypatch.setattr(science, "_reconcile", lambda *_a: None)
    monkeypatch.setattr(science, "_observe",
                        lambda *_a: {"reason": "verified", "crafts": 1, "working": 1, "crafted_machines": 1})
    monkeypatch.setattr(science, "_build_packet", lambda *_a, **_k: pytest.fail("installed rows must not grow"))
    monkeypatch.setattr(science, "_consumer_port", lambda _s, _i, row, _rec, product: row["ports"][product])
    feeds = []
    monkeypatch.setattr(science_feedstocks, "ensure_science_feedstock",
                        lambda *a, source_key=None, demand_rate=None, **_k: feeds.append((source_key, a[4], demand_rate))
                        or tuple(PLATE))
    session = SimpleNamespace(
        script_output=tmp_path, episode_id="fixture", client=object(), emit=lambda _: None, reference_point=(0, 0),
        bridge=SimpleNamespace(export_recipe_catalog=lambda **_: CATALOG_PATH),
        foundation_plate_trunks_enabled=True, propagated_science_demand_enabled=propagated,
    )
    with use_session_config(OperationSessionConfig(propagated_science_demand=propagated)):
        return science.advance_science_line(session, item="electronic-circuit", machines=2), feeds


def test_propagated_advance_admits_w7_and_books_effective_cable_draw(tmp_path, monkeypatch, catalog_recipes):
    record = w7_record()
    result, feeds = advance_w7(tmp_path, monkeypatch, record, propagated=True)
    assert result["ok"] and result["details"]["machines"] == 2
    cable = record["rows"]["copper-cable"]
    # Recursion keeps the prior 4.4 booking (max with the effective 1.25/s), all other draws and the provider.
    assert cable["science_rates"] == pytest.approx({"electronic-circuit": 4.4, "advanced-circuit": 2 / 3})
    assert cable["logistic_target"] == 84
    assert dict(((src, part), rate) for src, part, rate in feeds)[("electronic-circuit", "iron-plate")] == \
        pytest.approx(1 / 6 + 0.25)


def test_flag_off_keeps_whole_machine_rejection(tmp_path, monkeypatch, catalog_recipes):
    with pytest.raises(WorkStateSignal) as signal:
        advance_w7(tmp_path, monkeypatch, w7_record(), propagated=False)
    assert signal.value.code == "dedicated_science_capacity"
    assert signal.value.details["item"] == "copper-cable"


def test_no_bounded_demand_keeps_whole_machine_cap(catalog_recipes):
    record = w7_record()
    source = record["rows"]["copper-cable"]
    rates, demand = science._shared_demand("copper-cable", source, record, None, None, 84)
    expected = int((science.ROW_BELT_CAPACITY - (demand - rates["electronic-circuit"]) + 1e-9)
                   // science._recipe_rate("electronic-circuit", 1, "copper-cable"))
    assert science._shared_input_machine_limit("electronic-circuit", "copper-cable", record) == expected
    assert science._shared_input_machine_limit("electronic-circuit", "copper-cable", record, None) == expected


def test_sized_recursive_chains_share_cable_without_compounding_spare(tmp_path, monkeypatch, catalog_recipes):
    from training.laya_science_frontier import SCIENCE_PACKS, size_dedicated_rows

    catalog = json.loads(CATALOG_PATH.read_text())
    _, inputs, _ = science._graph(catalog, science_feedstocks.FEEDSTOCKS)
    facts = {"recipe_observations": {
        r["name"]: {**r, "machine_speeds": {"assembling-machine-1": .5},
                    "products": [dict(product, probability=1) for product in r["products"]]}
        for r in catalog["recipes"] if r["name"] in inputs}}
    plans = size_dedicated_rows({"options": [], "needs": []}, {"targets": dict.fromkeys(SCIENCE_PACKS, .25)},
                                facts, {}, 25)
    assert plans["copper-cable"]["required_per_s"] == pytest.approx(14 + 1 / 12)
    assert plans["copper-cable"]["row_demand_per_s"] == pytest.approx(7.5)
    record = {"rows": {}}
    monkeypatch.setattr(science, "_load", lambda _: record)
    monkeypatch.setattr(science, "_save", lambda *_: None)
    monkeypatch.setattr(science, "_reconcile", lambda *_: None)
    monkeypatch.setattr(science, "_observe",
                        lambda *_: {"reason": "verified", "crafts": 1, "working": 1, "crafted_machines": 1})
    monkeypatch.setattr(science, "_consumer_port", lambda *_: PLATE)
    monkeypatch.setattr(science, "outlet_route_source", lambda *a, **kw: PLATE)
    feeds = {}
    monkeypatch.setattr(science_feedstocks, "ensure_science_feedstock",
                        lambda *a, source_key, demand_rate, **kw: feeds.update({(source_key, a[4]): demand_rate})
                        or PLATE)

    def build(session, item, row, sources, consumers, requested, record, **kwargs):
        assert row is None and requested == plans[item]["row_machines"]
        record["rows"][item] = {"packets": [{"count": requested}], "ports": {}, "sources": sources}

    monkeypatch.setattr(science, "_build_packet", build)
    session = SimpleNamespace(
        script_output=tmp_path, episode_id="fixture", client=object(), emit=lambda _: None, reference_point=(0, 0),
        bridge=SimpleNamespace(export_recipe_catalog=lambda **_: CATALOG_PATH), science_row_plans=plans,
        foundation_plate_trunks_enabled=True, propagated_science_demand_enabled=True)
    for item in SCIENCE_PACKS:
        plan = plans[item]
        result = science.advance_science_line(session, item=item, machines=plan["row_machines"],
                                              demand_rate=plan["row_demand_per_s"])
        assert result["ok"]
    rates = record["rows"]["copper-cable"]["science_rates"]
    assert set(rates) == {"electronic-circuit", "advanced-circuit"}
    assert sum(rates.values()) == pytest.approx(7.5)
    assert feeds["copper-cable", "copper-plate"] == pytest.approx(3.75)
    assert feeds["rail", "steel-plate"] == pytest.approx(plans["rail"]["row_demand_per_s"] / 2)
