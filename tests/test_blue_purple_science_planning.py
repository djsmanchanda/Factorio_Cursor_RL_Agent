# Path: tests/test_blue_purple_science_planning.py | Purpose: Focused regressions for Blue/Purple science menu lockout and upstream plate-trunk demand inflation.
import copy
import json
from pathlib import Path
from types import SimpleNamespace
import pytest

from orchestrator import dedicated_science as science
from orchestrator import foundation_plate_trunks as trunks
from orchestrator import science_feedstocks
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners.recipe_data import LINE_RECIPES, MACHINE_CAPABILITIES, MACHINE_SPEEDS
from training.laya_research import SCIENCE_PACKS, dedicated_science_options
from training.laya_science_frontier import add_rate_frontier

pytestmark = pytest.mark.deterministic

ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = Path(__file__).parent / "fixtures/player_recipe_catalog.json"


@pytest.fixture
def restored_recipes():
    dictionaries = (LINE_RECIPES, MACHINE_CAPABILITIES, MACHINE_SPEEDS)
    snapshots = [copy.deepcopy(data) for data in dictionaries]
    try:
        yield
    finally:
        for data, snapshot in zip(dictionaries, snapshots, strict=True):
            data.clear()
            data.update(snapshot)


def test_propagated_science_demand_eliminates_12x_intermediate_inflation(tmp_path, monkeypatch, restored_recipes):
    """Replay C0-w4_full_scale-s99615 against the real recipe catalog: logistic-science-pack (0.0833/s) must not inflate copper-cable to 3.0/s."""

    def run_once(propagated: bool):
        record = {"version": 2, "episode_id": "fixture", "rows": {}}
        feedstock_calls = []

        def fake_feedstock(_c, _b, _s, _f, part, *_a, source_key=None, demand_rate=None, **_k):
            feedstock_calls.append((source_key, part, demand_rate))
            return (10.5, 10.5, "south")

        def fake_build(session, product, row, sources, consumers, requested, rec, consumer=None):
            rec["rows"][product] = {
                "origin": [0, 0],
                "sources": sources,
                "ports": {consumer or product: [20.5, 20.5, "south"]},
                "packets": [{"count": requested, "plan": {}, "ack": "ok"}],
            }

        monkeypatch.setattr(science, "_load", lambda _s: record)
        monkeypatch.setattr(science, "_save", lambda *_a: None)
        monkeypatch.setattr(science, "_reconcile", lambda *_a: None)
        monkeypatch.setattr(science, "_observe", lambda *_a: {"reason": "verified", "crafts": 1, "working": 1, "crafted_machines": 1})
        monkeypatch.setattr(science, "_build_packet", fake_build)
        monkeypatch.setattr(science, "_consumer_port", lambda _s, _i, r, _rec, prod: r["ports"].get(prod, [20.5, 20.5, "south"]))
        monkeypatch.setattr(science_feedstocks, "ensure_science_feedstock", fake_feedstock)

        session = SimpleNamespace(
            script_output=tmp_path, episode_id="fixture", client=object(), emit=lambda _: None,
            reference_point=(0, 0),
            bridge=SimpleNamespace(export_recipe_catalog=lambda **_: CATALOG_PATH),
            foundation_plate_trunks_enabled=True,
            propagated_science_demand_enabled=propagated,
        )
        with use_session_config(OperationSessionConfig(propagated_science_demand=propagated)):
            science.advance_science_line(session, item="logistic-science-pack", machines=1)
        return record["rows"], feedstock_calls

    # Default off: preserves legacy nominal 1-machine booking (inserter -> 1.0 EC/s -> 3.0 cable/s -> 2 cable machines).
    legacy_rows, legacy_feeds = run_once(False)
    assert legacy_rows["electronic-circuit"]["science_rates"]["inserter"] == pytest.approx(1.0)
    assert legacy_rows["copper-cable"]["science_rates"]["electronic-circuit"] == pytest.approx(3.0)
    assert sum(p["count"] for p in legacy_rows["copper-cable"]["packets"]) == 2
    assert dict(((src, part), rate) for src, part, rate in legacy_feeds)[("copper-cable", "copper-plate")] == pytest.approx(2.0)

    # Opt-in on: propagates true logistic-science-pack draw (1/12/s -> 0.0833 EC/s -> 0.25 cable/s -> 1 cable machine, 0.125 copper/s).
    prop_rows, prop_feeds = run_once(True)
    assert prop_rows["electronic-circuit"]["science_rates"]["inserter"] == pytest.approx(1 / 12)
    assert prop_rows["copper-cable"]["science_rates"]["electronic-circuit"] == pytest.approx(0.25)
    assert sum(p["count"] for p in prop_rows["copper-cable"]["packets"]) == 1
    prop_feed_map = {(src, part): rate for src, part, rate in prop_feeds}
    assert prop_feed_map[("copper-cable", "copper-plate")] == pytest.approx(0.125)
    assert prop_feed_map[("iron-gear-wheel", "iron-plate")] == pytest.approx(0.25)  # (1/12 + 1/24) * 2
    assert prop_feed_map[("electronic-circuit", "iron-plate")] == pytest.approx(1 / 12)


def test_counted_port_rates_recursively_bounds_non_shared_blue_purple_rows(monkeypatch, restored_recipes):
    """Replay C0-w4_full_scale-s99615 iron-plate trunk: iron-stick (1.0), pipe (1.0), EC (1.0) must not block Green."""
    catalog = json.loads(CATALOG_PATH.read_text())
    science.install_catalog_line_recipes(catalog)
    science.install_catalog_machines(catalog)

    record = {
        "rows": {
            "iron-stick": {"science_rates": {"rail": 0.357}, "packets": [{"count": 1}]},
            "pipe": {"science_rates": {"engine-unit": 0.1}, "packets": [{"count": 1}]},
            "electronic-circuit": {"science_rates": {"inserter": 1.0}, "packets": [{"count": 1}]},
            "inserter": {"science_rates": {"logistic-science-pack": 1 / 12}, "packets": [{"count": 1}]},
            "logistic-science-pack": {"packets": [{"count": 1}]},
        }
    }
    monkeypatch.setattr(science, "_load", lambda _s: record)
    ports = {
        "iron-stick": {"rate": 1.0},
        "pipe": {"rate": 1.0},
        "electronic-circuit": {"rate": 1.0},
    }
    bridge = SimpleNamespace(script_output=Path("/tmp"), episode_id="ep")

    # Legacy trunk_science_draw (all_rows=False): ignores iron-stick & pipe, and uses un-recursed EC=1.0 -> total 3.0!
    legacy = trunks._counted_port_rates(bridge, "iron-plate", ports, all_rows=False)
    assert sum(legacy.values()) == pytest.approx(3.0)

    # Propagated (all_rows=True): counts all 3 rows at true recursive science draw (~0.362/s total instead of 3.0/s!).
    prop = trunks._counted_port_rates(bridge, "iron-plate", ports, all_rows=True)
    assert prop["iron-stick"] == pytest.approx(0.357 / 2)
    assert prop["pipe"] == pytest.approx(0.1)
    assert prop["electronic-circuit"] == pytest.approx(1 / 12)
    assert sum(prop.values()) < 0.4


def test_parallel_science_packs_unlocks_blue_and_purple_after_red_even_when_green_stalls():
    """Verify sequential lockout vs parallel_packs=True when Green stalls before phase S1."""
    board = {"targets": dict.fromkeys(SCIENCE_PACKS, 0.25)}
    facts = {"enabled_recipes": dict.fromkeys(SCIENCE_PACKS, True)}
    results_before_red = [
        {"operation": "scale_production", "need_id": "science-line:automation-science-pack",
         "params": {"item": "automation-science-pack", "machines": 1}, "ok": False, "code": "material_shortage"},
    ]
    results_green_stalled = [
        {"operation": "scale_production", "need_id": "science-line:automation-science-pack",
         "params": {"item": "automation-science-pack", "machines": 1}, "ok": True, "code": "producing"},
        {"operation": "scale_production", "need_id": "science-line:logistic-science-pack",
         "params": {"item": "logistic-science-pack", "machines": 1}, "ok": False, "code": "needs_extend"},
    ]

    # Before Red is commissioned: stays sequential (C0-C2 safe) even when parallel_packs=True.
    pre_red = dedicated_science_options(
        {"options": [], "needs": []}, board, facts, results_before_red, None,
        measurement_only=False, incremental_lab_feeds=True, sequential_packs=True, parallel_packs=True,
    )
    assert [o["product"] for o in pre_red["options"]] == ["automation-science-pack"]

    # After Red finishes and Green stalls: default off locks out Blue and Purple!
    locked = dedicated_science_options(
        {"options": [], "needs": []}, board, facts, results_green_stalled, None,
        measurement_only=False, incremental_lab_feeds=True, sequential_packs=True, parallel_packs=False,
    )
    assert [o["product"] for o in locked["options"]] == ["logistic-science-pack"]

    # With parallel_packs=True: Green, Blue, AND Purple are ALL offered in parallel!
    unlocked = dedicated_science_options(
        {"options": [], "needs": []}, board, facts, results_green_stalled, None,
        measurement_only=False, incremental_lab_feeds=True, sequential_packs=True, parallel_packs=True,
    )
    assert [o["product"] for o in unlocked["options"]] == [
        "logistic-science-pack", "chemical-science-pack", "production-science-pack",
    ]


def test_add_rate_frontier_passes_demand_rate_when_propagated():
    def _rec(name, yield_, time, **parts):
        return dict(
            enabled=True, energy_ticks=time * 60, machine_speeds={"assembling-machine-1": 0.5},
            ingredients=[dict(name=item, type="item", amount=num) for item, num in parts.items()],
            products=[dict(name=name, amount=yield_, type="item", probability=1)],
        )

    board = {
        "targets": {"automation-science-pack": 0.25, "chemical-science-pack": 0.25},
        "needs": [{"item": "engine-unit", "goal_required_per_s": 0.25}],
    }
    facts = {
        "tick": 1000, "surface": "nauvis", "force": "player", "mods": {"a": "1"},
        "machines": [{"recipe": "automation-science-pack", "name": "assembling-machine-1",
                      "position": {"x": 1.5, "y": 0.5}, "unit_number": 7, "products_finished": 5}],
        "recipe_observations": {
            "automation-science-pack": _rec("automation-science-pack", 1, 5, **{"copper-plate": 1}),
            "chemical-science-pack": _rec("chemical-science-pack", 2, 24, **{"engine-unit": 2}),
            "engine-unit": _rec("engine-unit", 1, 10, **{"steel-plate": 1}),
        },
    }
    rows = {"automation-science-pack": {"planned": 1, "acknowledged": (("assembling-machine-1", (1.5, 0.5)),)}}
    state = {"available": True, "target": 0.25, "previous": {"tick": 1000, "completed": False, "mods": {"a": "1"}}}

    m_off = {"options": [], "needs": []}
    add_rate_frontier(m_off, board, facts, None, rows, state, propagate_demand=False)
    assert len(m_off["options"]) == 1
    assert "demand_rate" not in m_off["options"][0]["params"]

    m_on = {"options": [], "needs": []}
    add_rate_frontier(m_on, board, facts, None, rows, state, propagate_demand=True)
    assert len(m_on["options"]) == 1
    assert m_on["options"][0]["params"]["demand_rate"] == 0.25


def test_blue_purple_planning_variant_jsons():
    base = json.loads((ROOT / "docs/rl/laya_variants/ops-steel-seed-finite.json").read_text())
    for fname, flag in [
        ("ops-steel-propagated-science-demand.json", "ops_propagated_science_demand"),
        ("ops-steel-parallel-science-packs.json", "ops_parallel_science_packs"),
    ]:
        data = json.loads((ROOT / "docs/rl/laya_variants" / fname).read_text())
        assert data["variant_id"] == fname.removesuffix(".json")
        assert data["catalog"] == base["catalog"]
        assert flag not in base["settings"]
        assert data["settings"] == {**base["settings"], flag: True}

    w4 = json.loads((ROOT / "docs/rl/laya_variants/ops-steel-w4-full-scale.json").read_text())
    w5 = json.loads((ROOT / "docs/rl/laya_variants/ops-steel-w5-blue-purple.json").read_text())
    assert w5["catalog"] == w4["catalog"]
    assert w5["settings"] == {
        **w4["settings"],
        "ops_science_supply_graph": True,
        "ops_parallel_science_packs": True,
        "ops_propagated_science_demand": True,
    }


@pytest.mark.parametrize("bounded,steel_rate,expected", [
    (False, 1.0, 5.0), (True, 1.0, 0.625), (True, 0.05, 0.25),
])
def test_rail_iron_booking_matches_single_feed_furnace(tmp_path, monkeypatch, restored_recipes,
                                                        bounded, steel_rate, expected):
    """Wave 8 seed 206152 decision 514. The rail row wants more than one steel furnace can supply."""
    from orchestrator.work_state import WorkStateSignal

    catalog = json.loads(CATALOG_PATH.read_text())
    science.install_catalog_line_recipes(catalog)
    science.install_catalog_machines(catalog)
    row = {"belt_type": "transport-belt", "consumer_ports": {"other": {"rate": 1.075}}}
    monkeypatch.setattr(trunks, "capacity_observations", lambda *_: {"iron-plate": {"plate_per_second": 3.9}})
    monkeypatch.setattr(trunks.live_base, "logistic_request_total", lambda *_: 33)

    class Admitted(Exception):
        pass

    def endpoint(client, bridge, surface, force, item, consumer, *, rate, emit):
        assert (item, consumer) == ("iron-plate", "rail/steel-plate")
        assert rate == pytest.approx(expected)
        trunks._require_capacity(client, surface, force, None, row, "transport-belt", item, consumer, rate)
        raise Admitted

    monkeypatch.setattr(trunks, "endpoint", endpoint)
    with use_session_config(OperationSessionConfig(science_smelter_draw=bounded)):
        with pytest.raises(Admitted if bounded else WorkStateSignal) as caught:
            science_feedstocks.ensure_science_feedstock(
                None, SimpleNamespace(script_output=tmp_path, episode_id="rail-draw"),
                "nauvis", "player", "steel-plate", (0, 0), source_key="rail", demand_rate=steel_rate)
    if not bounded:
        assert caught.value.details["shortfall_rate"] == pytest.approx(2.725)
