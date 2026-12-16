# Path: tests/test_wave3_mall_and_provider_safety.py | Purpose: Focused regressions for protecting uncommissioned paired mall cells and verifying provider logistic coverage before pioneer retirement.
import json
from pathlib import Path
from types import SimpleNamespace
import pytest

from orchestrator import autonomous_builder as ab
from orchestrator.session_config import OperationSessionConfig, use_session_config

pytestmark = pytest.mark.deterministic

ROOT = Path(__file__).resolve().parents[1]


def test_protect_uncommissioned_mall_excludes_dispatch_started_origins(monkeypatch):
    fake_project_active = SimpleNamespace(
        compact_cell=SimpleNamespace(allocation=((32, 56), "left"), dispatch_started=True),
    )
    fake_project_unstarted = SimpleNamespace(
        compact_cell=SimpleNamespace(allocation=((32, 62), "left"), dispatch_started=False),
    )
    fake_project_inactive = SimpleNamespace(
        compact_cell=SimpleNamespace(allocation=((32, 68), "right"), dispatch_started=True),
    )
    fake_ledger = SimpleNamespace(
        projects={
            "paired_mall_inserter": fake_project_active,
            "paired_mall_belt": fake_project_unstarted,
            "paired_mall_done": fake_project_inactive,
        },
        project_is_active=lambda owner: owner != "paired_mall_done",
    )
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", fake_ledger)

    # Default off: returns empty set.
    assert ab._uncommissioned_paired_mall_origins() == frozenset()

    # Opt-in on: excludes only active dispatch_started compact_cell origins.
    with use_session_config(OperationSessionConfig(protect_uncommissioned_mall=True)):
        assert ab._uncommissioned_paired_mall_origins() == frozenset({(32.0, 56.0)})


def test_start_bootstrap_loan_passes_uncommissioned_origins(monkeypatch):
    seen = {}
    fake_ledger = SimpleNamespace(
        projects={
            "paired_mall_inserter": SimpleNamespace(
                compact_cell=SimpleNamespace(allocation=((32, 56), "left"), dispatch_started=True),
            ),
        },
        project_is_active=lambda owner: True,
    )
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", fake_ledger)
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *a, **k: [])

    def fake_borrow(*a, **k):
        seen["excluded_origins"] = k["excluded_origins"]
        return None

    monkeypatch.setattr(ab, "_borrow_free_mall_cell", fake_borrow)

    ab._start_bootstrap_loan(object(), SimpleNamespace(), "nauvis", "player", "splitter", 4, (0.0, 0.0), lambda m: None)
    assert seen["excluded_origins"] == frozenset()

    with use_session_config(OperationSessionConfig(protect_uncommissioned_mall=True)):
        ab._start_bootstrap_loan(object(), SimpleNamespace(), "nauvis", "player", "splitter", 4, (0.0, 0.0), lambda m: None)
    assert (32.0, 56.0) in seen["excluded_origins"]


def test_require_provider_logistic_before_retire_blocks_uncovered_provider(monkeypatch):
    from orchestrator.bootstrap_district import BootstrapDistrictState, REQUIRED_RESERVATION_ROLES

    provider_pos = (4.5, -52.5)
    state = BootstrapDistrictState(
        episode_id="ep-1",
        surface="nauvis",
        force="player",
        bootstrap_profile="standard",
        recipe="iron-plate",
        ore="iron-ore",
        district_id="d-iron",
        lifecycle_state="provisioning",
        pioneer_actions=({"action_type": "place_entity", "entity": "electric-mining-drill", "position": {"x": 0.5, "y": 0.5}},),
        reservations={role: ((0, 0),) for role in REQUIRED_RESERVATION_ROLES},
        replacement_submitted=True,
        replacement_actions=({"action_type": "place_entity", "entity": "electric-furnace", "position": {"x": 2.5, "y": 2.5}},),
        replacement_origin=(0.0, 0.0),
        replacement_furnaces=6,
        replacement_provider=provider_pos,
        measured_output_count=1,
    )
    retired = []
    client = SimpleNamespace(command=lambda cmd: "")

    monkeypatch.setattr(ab, "_bootstrap_state", lambda recipe: state)
    monkeypatch.setattr(ab, "refinery_interfaces", lambda *a, **k: SimpleNamespace(provider=provider_pos, power_anchor=(0.5, 0.5)))
    monkeypatch.setattr(ab, "_ensure_power_anchor_on_generated_network", lambda *a, **k: None)
    monkeypatch.setattr(ab, "_measured_bootstrap_replacement_output", lambda *a, **k: 10)
    monkeypatch.setattr(ab.live_base, "chest_contents", lambda *a, **k: {"iron-plate": 100})
    monkeypatch.setattr(ab, "_retire_standing_bootstrap_cells", lambda *a, **k: retired.append("retired"))
    monkeypatch.setattr(ab, "_diagnose_machines", lambda *a, **k: [])

    def fake_bring_up(*a, **k):
        k["on_observation"]()

    monkeypatch.setattr(ab, "bring_stage_up", fake_bring_up)
    plan = {"phases": [{"actions": [{"action_type": "place_entity", "entity": "electric-furnace", "position": {"x": 2.5, "y": 2.5}}]}]}

    # Uncovered provider + opt-in on -> retirement is deferred!
    monkeypatch.setattr(ab.live_base, "logistic_networks_covering", lambda *a, **k: (None,))
    with use_session_config(OperationSessionConfig(require_provider_logistic_before_retire=True)):
        ab._bring_modular_refinery_up(client, SimpleNamespace(), "nauvis", "player", "iron-plate", plan, 6, (0.0, 0.0), lambda m: None)
    assert retired == []

    # Covered provider + opt-in on -> retirement proceeds!
    monkeypatch.setattr(ab.live_base, "logistic_networks_covering", lambda *a, **k: ("net-1",))
    with use_session_config(OperationSessionConfig(require_provider_logistic_before_retire=True)):
        ab._bring_modular_refinery_up(client, SimpleNamespace(), "nauvis", "player", "iron-plate", plan, 6, (0.0, 0.0), lambda m: None)
    assert retired == ["retired"]


def test_lab_relocate_only_enables_relocation_without_refinery_reservation():
    from orchestrator import research_operations as ro

    session = SimpleNamespace(lab_site_recovery_enabled=False, lab_relocate_only_enabled=False)
    assert ro._lab_grid_relocation_enabled(session) is False
    assert ro.refinery_lab_reservation_tiles("nauvis", "player") == set()

    with use_session_config(OperationSessionConfig(lab_relocate_only=True)):
        assert ro._lab_grid_relocation_enabled(session) is True
        assert ro._lab_site_recovery_enabled(session) is False
        assert ro.refinery_lab_reservation_tiles("nauvis", "player") == set()


def test_wave3_safety_variant_jsons():
    base = json.loads((ROOT / "docs/rl/laya_variants/ops-steel-seed-finite.json").read_text())
    for fname, flag in [
        ("ops-steel-protect-uncommissioned-mall.json", "ops_protect_uncommissioned_mall"),
        ("ops-steel-require-provider-logistic-before-retire.json", "ops_require_provider_logistic_before_retire"),
        ("ops-steel-lab-relocate-only.json", "ops_lab_relocate_only"),
    ]:
        data = json.loads((ROOT / "docs/rl/laya_variants" / fname).read_text())
        assert data["catalog"] == base["catalog"]
        assert flag not in base["settings"]
        assert data["settings"] == {**base["settings"], flag: True}
