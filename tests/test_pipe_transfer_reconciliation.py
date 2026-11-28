# Path: tests/test_pipe_transfer_reconciliation.py | Purpose: Exercise guarded compact-mall claim retirement after a permanent pipe transfer.
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder, live_base
from orchestrator.material_reservations import CompactCellClaim, MaterialReservationLedger
from orchestrator.session_config import OperationSessionConfig, use_session_config
from training.laya_variants import apply, load_variant


VARIANTS = Path(__file__).resolve().parents[1] / "docs/rl/laya_variants"
BASELINE = "ops-ladder-post-ac-finite-batch.json"
TREATMENT = "ops-postac-reconcile-pipe-transfer.json"


def test_pipe_transfer_arm_has_exactly_one_settings_difference():
    control, control_policy, control_runtime = apply(load_variant(VARIANTS / BASELINE))
    treatment, policy, runtime = apply(load_variant(VARIANTS / TREATMENT))
    assert not control.ops_reconcile_superseded_pipe_claim
    assert treatment.ops_reconcile_superseded_pipe_claim
    assert asdict(control) | {"ops_reconcile_superseded_pipe_claim": True} == asdict(treatment)
    assert (policy, runtime) == (control_policy, control_runtime)


@pytest.mark.parametrize("case", [
    "control", "verified", "no_new_site", "wrong_donor", "missing_ack", "pending_hardware",
    "live_loan", "changed_recipe", "later_placement", "unreadable",
])
def test_pipe_transfer_reconciles_only_the_verified_stale_claim(tmp_path, monkeypatch, case):
    old_allocation = ((32, 62), "right")
    replacement = ((54, 80), "left")
    owner = "paired_mall_electric-furnace"
    stock = {"assembling-machine-1": 1, "passive-provider-chest": 2}
    script_output = tmp_path / "script-output"
    ledger = MaterialReservationLedger(script_output, episode_id="episode", surface="nauvis", force="player")
    ledger.declare("unrelated", {"passive-provider-chest": 1}, stock)
    original = ledger.declare(
        owner, {"assembling-machine-1": 1}, stock, target_item="electric-furnace",
        hold_until_producing=True, compact_cell=CompactCellClaim(old_allocation),
    )
    ledger.begin_compact_dispatch(original.project_id)
    before = ledger.path.read_bytes()
    machine = {"entity": "assembling-machine-1", "position": {"x": 39.5, "y": 63.5}}
    donor = "inserter" if case == "wrong_donor" else "electric-furnace"
    loan = f"mall-bootstrap:v1:{donor}:pipe:100:right"

    def receipt(tick, name, *actions):
        return {
            "operation_id": f"operation-{tick}",
            "report": {"ok": True, "tick": tick, "failed_placements": 0, "recipe_failures": 0},
            "plan": {"surface": "nauvis", "force": "player",
                     "phases": [{"name": name, "actions": actions}]},
        }

    placement = receipt(10, owner, {**machine, "action_type": "place_ghost"})
    promotion = receipt(30, "promote_bootstrap_loan_pipe",
                        {**machine, "action_type": "configure_entity", "recipe": "pipe"},
                        {"entity": "requester-chest", "action_type": "configure_entity",
                         "position": {"x": 36.5, "y": 63.5}, "clear_logistic_groups": [loan],
                         "logistic_sections": [{"group": "mall:pipe:right"}]})
    entries = [placement, promotion]
    if case == "missing_ack":
        promotion["report"] = None
    if case == "later_placement":
        entries.append(receipt(40, owner, {**machine, "action_type": "place_ghost"}))
    journal_reads = []

    def returned_plans():
        journal_reads.append(True)
        return iter(entries)

    surveys = []

    def survey(*_):
        surveys.append("construction")
        installed = {} if case == "pending_hardware" else {"assembling-machine-1": 1}
        return {"required": {"assembling-machine-1": 1}, "installed": installed,
                "pending": {} if installed else {"assembling-machine-1": 1}, "unplaced": {}}

    def live_mall(*_):
        surveys.append("mall")
        if case == "unreadable":
            raise live_base.TelemetryError("missing mall readback")
        groups = ["mall:pipe:right"] + ([loan] if case == "live_loan" else [])
        return [{"position": [39.5, 63.5], "unit_number": 101, "entity": machine["entity"],
                 "recipe": "electric-furnace" if case == "changed_recipe" else "pipe",
                 "surface": "nauvis", "force": "player",
                 "requesters": [{"position": [36.5, 63.5], "unit_number": 102,
                                 "force": "player", "groups": groups}]}]

    for name, stub in {
        "_quad_bootstrap_mall_enabled": lambda *_: False,
        "_independent_mall_ready": lambda *_: False,
        "preview_mall_allocation": lambda *_a, required_allocation=None, **_kw:
            None if required_allocation or case == "no_new_site" else replacement,
        "compact_mall_project_bill": lambda *_a, **_kw: {"assembling-machine-1": 1},
        "_material_sources_and_rates": lambda *_: ({}, {}),
        "_compact_dispatch_readback": lambda *_: {"readback": "existing refusal"},
    }.items():
        monkeypatch.setattr(builder, name, stub)
    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(live_base, "transferable_items", lambda *_: stock)
    monkeypatch.setattr(live_base, "pending_construction_items", lambda *_: {})
    monkeypatch.setattr(live_base, "plan_construction_status", survey)
    monkeypatch.setattr(live_base, "mall_gate_survey", live_mall)
    client = SimpleNamespace(command=lambda *_: pytest.fail("unexpected native action"))
    bridge = SimpleNamespace(operation_invocations=SimpleNamespace(returned_plans=returned_plans))
    plan = SimpleNamespace(mall_storage_limit=1, fill_provider=False, mall_request_multiplier=None)
    messages = []

    def reserve():
        return builder._reserve_compact_mall_project(
            client, "nauvis", "player", "electric-furnace", plan, None, messages.append,
            bridge=bridge, reference_point=(0, 0),
        )

    with use_session_config(OperationSessionConfig(reconcile_superseded_pipe_claim=case != "control")):
        if case == "verified":
            project = reserve()
            assert project.compact_cell.allocation == replacement
            assert project.state == "ready"
        else:
            with pytest.raises(builder.ProductionPrerequisiteDeferred) as error:
                reserve()
            expected = "compact_mall_allocation_changed" if case == "no_new_site" else "compact_mall_dispatch_wait"
            assert error.value.code == expected
    assert ledger.projects["unrelated"].reserved == {"passive-provider-chest": 1}
    if case in {"verified", "no_new_site"}:
        assert surveys == ["construction", "mall"]
        assert any("COMPACT PIPE TRANSFER VERIFIED" in message and "operation-30" in message
                   for message in messages)
        assert not ledger.projects[owner].compact_cell.dispatch_started or case == "no_new_site"
        if case == "no_new_site":
            reloaded = MaterialReservationLedger(
                script_output, episode_id="episode", surface="nauvis", force="player",
            )
            assert not reloaded.project_is_active(owner)
    else:
        assert ledger.path.read_bytes() == before
        assert not messages
    if case == "control":
        assert not journal_reads and not surveys
