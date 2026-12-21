# Path: tests/test_science_draft_demand.py | Purpose: Keep a bounded science draw across an interrupted first build.
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest

from orchestrator import dedicated_science as science, live_base, science_feedstocks
from orchestrator.work_state import WorkStateSignal
from planners.recipe_data import LINE_RECIPES, MACHINE_CAPABILITIES, MACHINE_SPEEDS
from planners.transport_occupancy import RouteOccupancy
from training.laya_clean_runner import ROOT
from training.laya_variants import apply, load_variant

pytestmark = pytest.mark.training


def test_only_draft_reservation_changes():
    variants = ROOT / "docs/rl/laya_variants"
    control, policy, runtime = apply(load_variant(variants / "ops-purple-w6-direct.json"))
    draft, rules, clock = apply(load_variant(variants / "ops-science-draft-demand.json"))
    assert not control.ops_science_draft_demand and control.ops_propagated_science_demand
    assert (ROOT / control.catalog).read_bytes() == (ROOT / draft.catalog).read_bytes()
    assert (draft, rules, clock) == (replace(control, ops_science_draft_demand=True, catalog=draft.catalog),
                                     policy, runtime)


@pytest.fixture
def catalog():
    stores = (LINE_RECIPES, MACHINE_CAPABILITIES, MACHINE_SPEEDS)
    copies = [deepcopy(d) for d in stores]
    try:
        yield ROOT / "tests/fixtures/player_recipe_catalog.json"
    finally:
        for store, saved in zip(stores, copies, strict=True):
            store.clear()
            store.update(saved)


@pytest.mark.parametrize("enabled,propagate,expected", [(False, True, 3), (True, True, .25), (True, False, 3)])
def test_reopen_unfunded_packet(tmp_path, monkeypatch, catalog, enabled, propagate, expected):
    events = []
    session = SimpleNamespace(
        script_output=tmp_path, episode_id="fixture", reference_point=(0, 0), client=object(), emit=events.append,
        bridge=SimpleNamespace(export_recipe_catalog=lambda **kw: catalog),
        foundation_plate_trunks_enabled=True, propagated_science_demand_enabled=propagate,
        science_draft_demand_enabled=enabled,
    )
    monkeypatch.setattr(science_feedstocks, "ensure_science_feedstock", lambda *a, **kw: (0.5, -6.5, "east"))
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot",
                        lambda *a, **kw: SimpleNamespace(occupancy=RouteOccupancy(())))
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda *_: 5)
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_: set())
    monkeypatch.setattr(live_base, "find_clear_areas", lambda *a, **kw: {(0, 0): (10, 0)})
    monkeypatch.setattr(live_base, "construction_entity_states",
                        lambda c, s, f, points: {p: "unplaced" for p in points})
    monkeypatch.setattr(science, "active_material_ledger", lambda: None)

    def unfunded(*args, **kwargs):
        assert kwargs["require_funded"]
        science._wait("material_shortage", "copper-cable", "supply_wait")

    monkeypatch.setattr(science, "_submit", unfunded)
    for _ in range(2):
        with pytest.raises(WorkStateSignal) as wait:
            science.advance_science_line(session, item="electronic-circuit", demand_rate=1 / 12)
        assert wait.value.code == "material_shortage"
        record = science._load(session)
        row = record["rows"]["copper-cable"]
        assert len(row["packets"]) == 1 and row["packets"][0]["ack"] is None
        assert not science.acknowledged_science_machines(session)
        rates, demand = science._shared_demand("copper-cable", row, record, "electronic-circuit", .25, False)
        assert rates == {"electronic-circuit": expected} and demand == expected
        assert science._shared_demand("copper-cable", row, record, "electronic-circuit", 6, False)[1] == 6
    assert sum("SCIENCE DRAFT DEMAND" in e for e in events) == int(enabled and propagate)


def test_cable_limit_preserves_mall_and_larger_bookings(catalog):
    data = science.load_json(catalog)
    science.install_catalog_line_recipes(data)
    science.install_catalog_machines(data)
    cable = {"logistic_target": 1, "science_rates": {"electronic-circuit": 6.15}}
    record = {"rows": {"copper-cable": cable}}
    limit = science._shared_input_machine_limit
    assert limit("advanced-circuit", "copper-cable", record) == 0
    cable["science_rates"]["electronic-circuit"] = 3 * (1.05 + .25)
    assert limit("advanced-circuit", "copper-cable", record) >= 1
    cable["science_rates"]["advanced-circuit"] = 3
    assert limit("advanced-circuit", "copper-cable", record, .01) == 0


def test_packet_forecast_changes_one_setting_on_area_variant():
    variants = ROOT / "docs/rl/laya_variants"
    base, policy, runtime = apply(load_variant(variants / "ops-roboport-area.json"))
    test, rules, clock = apply(load_variant(variants / "ops-science-packet-forecast.json"))
    assert base.ops_roboport_area_planning and not base.ops_science_packet_forecast
    assert (test, rules, clock) == (replace(base, ops_science_packet_forecast=True, catalog=test.catalog),
                                    policy, runtime)


@pytest.mark.parametrize("variant,field", [
    ("ops-released-mall-first", "ops_released_mall_first"),
    ("ops-current-construction-batch", "ops_current_construction_batch"),
    ("ops-forecast-compact-science-rows", "ops_compact_science_rows"),
    ("ops-forecast-science-smelter-bank", "ops_science_smelter_bank"),
    ("ops-balanced-plate-outlet", "ops_balanced_plate_outlet"),
    ("ops-science-mall-overflow", "ops_science_mall_overflow"),
    ("ops-science-one-per-second", "ops_science_one_per_second"),
    ("ops-steel-demand-horizon", "ops_steel_demand_horizon"),
    ("ops-steel-refeed-buffer", "ops_steel_refeed_buffer"),
])
def test_expansion_treatments_change_one_forecast_setting(variant, field):
    variants = ROOT / "docs/rl/laya_variants"
    base, policy, runtime = apply(load_variant(variants / "ops-science-packet-forecast.json"))
    test, rules, clock = apply(load_variant(variants / (variant + ".json")))
    assert not getattr(base, field)
    assert (test, rules, clock) == (replace(base, **{field: True}, catalog=test.catalog), policy, runtime)
