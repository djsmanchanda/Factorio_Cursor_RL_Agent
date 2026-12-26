# Path: tests/test_wave2_cap_anchor_belt.py | Purpose: Focused regressions for steam-kit finite loans, prestaged roboport footprint, and saturated belt upgrades.
import json
from pathlib import Path
from types import SimpleNamespace
import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import construction_coverage as cc
from orchestrator.session_config import OperationSessionConfig, use_session_config

pytestmark = pytest.mark.deterministic

ROOT = Path(__file__).resolve().parents[1]


def test_steam_kit_finite_batch_default_off_and_opt_in():
    for item in ("boiler", "steam-engine", "stone-furnace"):
        assert not ab._rationed_batch_item(item)
    with use_session_config(OperationSessionConfig(steam_kit_finite_batch=True)):
        for item in ("boiler", "steam-engine", "stone-furnace"):
            assert ab._rationed_batch_item(item)
        # Unrelated non-rationed item remains excluded.
        assert not ab._rationed_batch_item("productivity-module-3")


def test_prestaged_roboport_footprint_expands_hookup_ring(monkeypatch):
    monkeypatch.setattr(cc.live_base, "entity_at", lambda client, surface, pos: None)
    # Without consumer_footprint (default off), a planned 4x4 roboport at (122, -89)
    # gets footprint=1 -> 64 candidates (8x8 around center).
    default_sites = cc._hookup_pole_candidates(
        object(), "nauvis", (122.0, -89.0), set(), (100.0, -89.0), "medium-electric-pole",
    )
    assert len(default_sites) == 64

    # With consumer_footprint=4 (roboport), reach = 3.5 + 2.0 = 5.5 -> 11x11 or 12x12 ring.
    # Block every tile of the inner 8x8 ring; outer ring must still offer legal hookup sites!
    inner_tiles = {
        (int(x // 1), int(y // 1)) for x, y in default_sites
    }
    assert cc._hookup_pole_position(
        object(), "nauvis", (122.0, -89.0), inner_tiles, (100.0, -89.0), "medium-electric-pole",
    ) is None

    outer_sites = cc._hookup_pole_candidates(
        object(), "nauvis", (122.0, -89.0), inner_tiles, (100.0, -89.0), "medium-electric-pole",
        consumer_footprint=4,
    )
    assert len(outer_sites) > 0
    chosen = cc._hookup_pole_position(
        object(), "nauvis", (122.0, -89.0), inner_tiles, (100.0, -89.0), "medium-electric-pole",
        consumer_footprint=4,
    )
    assert chosen in outer_sites
    # Legality: medium-electric-pole supply area (3.5) + roboport half-size (2.0) = 5.5.
    assert max(abs(chosen[0] - 122.0), abs(chosen[1] - (-89.0))) < 5.5


def test_belt_upgrade_on_saturation_runs_before_capacity_limit(monkeypatch):
    """When basic 24-furnace iron saturates yellow belts, opt-in flag runs belt upgrade before raising."""
    from orchestrator.bootstrap_district import BootstrapDistrictState, REQUIRED_RESERVATION_ROLES
    from orchestrator import foundation_capacity

    bootstrap = BootstrapDistrictState(
        episode_id="ep-test",
        surface="nauvis",
        force="player",
        bootstrap_profile="standard",
        recipe="iron-plate",
        ore="iron-ore",
        district_id="d-iron",
        lifecycle_state="released",
        pioneer_actions=({"action_type": "place_entity", "entity": "electric-mining-drill", "position": {"x": 0.5, "y": 0.5}},),
        reservations={role: ((0, 0),) for role in REQUIRED_RESERVATION_ROLES},
        replacement_submitted=True,
        replacement_actions=({"action_type": "place_entity", "entity": "electric-furnace", "position": {"x": 2.5, "y": 2.5}},),
        replacement_origin=(0.0, 0.0),
        replacement_furnaces=24,
        replacement_provider=(0.5, 0.5),
        measured_output_count=10,
    )
    fake_state = SimpleNamespace(variant="basic", furnace_count=24)
    sat_fact = {
        "connected_drills": 24,
        "connected_ore_per_second": 15.6,
        "installed_furnaces": 24,
        "furnace_ore_per_second": 15.0,
        "plate_per_second": 15.0,
        "ore_exceeds_smelting": True,
        "output_belt_saturated": True,
        "next_furnace_tier": 30,
        "smelter_only_target": None,
    }
    calls = []

    monkeypatch.setattr(ab, "_post_plastic_extraction_growth", lambda *a, **k: True)
    monkeypatch.setattr(ab, "_essential_belt_type", lambda *a, **k: "transport-belt")
    monkeypatch.setattr(ab, "_production_started", lambda *a, **k: True)
    monkeypatch.setattr(ab, "_bootstrap_state", lambda recipe: bootstrap)
    monkeypatch.setattr(ab.live_base, "find_line", lambda *a, **k: None)
    monkeypatch.setattr(foundation_capacity, "foundation_installations", lambda *a, **k: {"iron-plate": {"complete": True}})
    monkeypatch.setattr(foundation_capacity, "committed_refinery", lambda b: fake_state)
    monkeypatch.setattr(foundation_capacity, "capacity_observations", lambda *a, **k: {"iron-plate": dict(sat_fact)})
    monkeypatch.setattr(ab, "_upgrade_owned_plate_transport", lambda *a, **k: (calls.append("upgrade") or 12))

    # Default off: raises refinery_capacity_limit without calling _upgrade_owned_plate_transport.
    with pytest.raises(ab.ProductionPrerequisiteDeferred) as exc_off:
        ab.build_mining_stage(object(), SimpleNamespace(), "nauvis", "player", "iron-plate", (0.0, 0.0), lambda m: None, expand=True)
    assert exc_off.value.code == "refinery_capacity_limit"
    assert calls == []

    # Opt-in on: calls _upgrade_owned_plate_transport and yields constructing wait when belts upgraded.
    with use_session_config(OperationSessionConfig(belt_upgrade_on_saturation=True)):
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as exc_on:
            ab.build_mining_stage(object(), SimpleNamespace(), "nauvis", "player", "iron-plate", (0.0, 0.0), lambda m: None, expand=True)
    assert calls == ["upgrade"]
    assert exc_on.value.code == "refinery_growth_construction_wait"
    assert exc_on.value.details["upgraded_belts"] == 12

    # Opt-in on with 0 upgraded belts: still raises refinery_capacity_limit with needs_fast_belt=True.
    monkeypatch.setattr(ab, "_upgrade_owned_plate_transport", lambda *a, **k: 0)
    with use_session_config(OperationSessionConfig(belt_upgrade_on_saturation=True)):
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as exc_zero:
            ab.build_mining_stage(object(), SimpleNamespace(), "nauvis", "player", "iron-plate", (0.0, 0.0), lambda m: None, expand=True)
    assert exc_zero.value.code == "refinery_capacity_limit"
    assert exc_zero.value.details.get("needs_fast_belt") is True


def test_new_wave2_variant_jsons_are_single_flag_diffs():
    base = json.loads((ROOT / "docs/rl/laya_variants/ops-steel-seed-finite.json").read_text())
    expected = {
        "ops-steel-steam-kit-finite-batch.json": "ops_steam_kit_finite_batch",
        "ops-steel-prestaged-roboport-footprint.json": "ops_prestaged_roboport_footprint",
        "ops-steel-belt-upgrade-on-saturation.json": "ops_belt_upgrade_on_saturation",
    }
    for fname, flag in expected.items():
        data = json.loads((ROOT / "docs/rl/laya_variants" / fname).read_text())
        assert data["catalog"] == base["catalog"]
        assert flag not in base["settings"]
        assert data["settings"] == {**base["settings"], flag: True}
