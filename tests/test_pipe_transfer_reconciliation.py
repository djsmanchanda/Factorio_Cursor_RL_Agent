# Path: tests/test_pipe_transfer_reconciliation.py | Purpose: Exercise guarded compact-mall claim retirement after a permanent pipe transfer.
import json
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder, live_base
from orchestrator.material_reservations import CompactCellClaim, MaterialReservationLedger
from orchestrator.operation_invocations import Invocations, plan_sha256
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners.fluid_machine_settings import complete_fluid_mirroring_settings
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
    "live_loan", "changed_recipe", "later_placement", "unreadable", "historical",
    "replacement_assembler", "replacement_requester", "replacement_both", "changed_claim",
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
            "operation_id": f"operation-{tick}", "submission": 0,
            "report": {"ok": True, "tick": tick, "failed_placements": 0, "recipe_failures": 0},
            "plan": {"surface": "nauvis", "force": "player",
                     "phases": [{"name": name, "actions": actions}]},
        }

    placement = receipt(10, owner, {**machine, "action_type": "place_ghost"})
    guard = {"unit_number": 101, "requester": {"position": {"x": 36.5, "y": 63.5}, "unit_number": 102}}
    promotion = receipt(30, "promote_bootstrap_loan_pipe",
                        {**machine, "action_type": "configure_entity", "recipe": "pipe",
                         "configuration_preconditions": guard},
                        {"entity": "requester-chest", "action_type": "configure_entity",
                         "position": {"x": 36.5, "y": 63.5}, "clear_logistic_groups": [loan],
                         "logistic_sections": [{"group": "mall:pipe:right"}]})
    if case != "historical":
        promotion["pipe_transfer"] = {
            "plan_sha256": plan_sha256(promotion["plan"]),
            "claim": {"episode_id": "episode", "scope": {"surface": "nauvis", "force": "player"},
                      "project_id": owner, "project_sequence": original.sequence + (case == "changed_claim"),
                      "target_item": "electric-furnace", "compact_cell": ledger.projects[owner].compact_cell.to_dict(),
                      "placement": {"operation_id": "operation-10", "submission": 0, "tick": 10}},
        }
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

    def live_mall(*_, position):
        surveys.append("mall")
        assert position == (39.5, 63.5)
        if case == "unreadable":
            raise live_base.TelemetryError("missing mall readback")
        groups = ["mall:pipe:right"] + ([loan] if case == "live_loan" else [])
        machine_unit = 99001 if case in {"replacement_assembler", "replacement_both"} else 101
        requester_unit = 99002 if case in {"replacement_requester", "replacement_both"} else 102
        return [{"position": [39.5, 63.5], "unit_number": machine_unit, "entity": machine["entity"],
                 "recipe": "electric-furnace" if case == "changed_recipe" else "pipe",
                 "surface": "nauvis", "force": "player",
                 "requesters": [{"position": [36.5, 63.5], "unit_number": requester_unit,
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
    retirement_proofs = []

    def persist(proof):
        assert ledger.path.read_bytes() == before
        retirement_proofs.append(proof)
        return True

    bridge = SimpleNamespace(operation_invocations=SimpleNamespace(
        episode_id="episode", returned_plans=returned_plans, record_pipe_claim_retirement=persist,
    ))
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
        assert [(p["unit_number"], p["requester_unit_number"]) for p in retirement_proofs] == [(101, 102)]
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
        assert not messages and not retirement_proofs
    if case == "control":
        assert not journal_reads and not surveys


@pytest.mark.parametrize("mode", ["selected", "upkeep", "control"])
def test_pipe_promotion_persists_native_guard_and_retirement_across_operations(tmp_path, monkeypatch, mode):
    from orchestrator import mall_construction

    script_output = tmp_path / "script-output"
    invocations = Invocations(script_output, "episode")
    ledger = MaterialReservationLedger(script_output, episode_id="episode", surface="nauvis", force="player")
    owner = "paired_mall_electric-furnace"
    ledger.declare(owner, {"assembling-machine-1": 1}, {"assembling-machine-1": 1},
                   target_item="electric-furnace", hold_until_producing=True,
                   compact_cell=CompactCellClaim(((32, 62), "right")))
    ledger.begin_compact_dispatch(owner)
    loan = builder.MallBootstrapLoan(
        original_recipe="electric-furnace", target_item="pipe", target_count=100,
        side="right", requester_position=(36.5, 63.5), current_recipe="electric-furnace", proposed=True,
    )
    machine = {"entity": loan.machine_name, "position": {"x": 39.5, "y": 63.5}}
    surveys = []
    journal_native_plans = []
    client = object()

    def native(_, plan):
        journal_native_plans.append(plan)
        tick = len(journal_native_plans) * 10
        path = script_output / f"layout_{tick}.json"
        path.write_text(json.dumps({"tick": tick, "ok": True, "failed_placements": 0, "recipe_failures": 0}))
        return path

    bridge = SimpleNamespace(build_layout=native, operation_invocations=invocations)
    placement = invocations.begin("produce", {"item": "electric-furnace"})
    invocations.submit(placement, native, {}, {"surface": "nauvis", "force": "player", "phases": [
        {"name": owner, "actions": [{**machine, "action_type": "place_ghost"}]},
    ]})
    placement["finished"] = True
    invocations.save(placement)

    def mall_gate_survey(*_, position):
        assert position == loan.machine_position
        surveys.append(position)
        old_recipe = len(journal_native_plans) == 1
        return [{"position": list(position), "unit_number": 101, "entity": loan.machine_name,
                 "recipe": loan.current_recipe if old_recipe else "pipe", "surface": "nauvis",
                 "force": "player", "circuit_enabled": False, "gate": False,
                 "requesters": [{"position": list(loan.requester_position), "unit_number": 102,
                                 "force": "player", "groups": [(
                                     "mall:electric-furnace:right" if old_recipe else "mall:pipe:right"
                                 )]}]}]

    monkeypatch.setattr(builder, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(builder, "_all_plate_pioneers_released", lambda: True)
    monkeypatch.setattr(builder, "_independent_mall_ready", lambda *_: True)
    monkeypatch.setattr(builder, "_bootstrap_loan_stock", lambda *_: ({"pipe": 100}, {"pipe": 100}))
    monkeypatch.setattr(mall_construction, "supports_configuration_preconditions", lambda *_: True)
    monkeypatch.setattr(live_base, "mall_gate_survey", mall_gate_survey)
    monkeypatch.setattr(live_base, "plan_construction_status", lambda *_: {
        "required": {"assembling-machine-1": 1}, "installed": {"assembling-machine-1": 1},
        "pending": {}, "unplaced": {},
    })
    monkeypatch.setattr(builder, "_submit",
                        lambda _c, b, _s, plan, _n, _emit: b.build_layout({}, complete_fluid_mirroring_settings(plan)))

    def promote():
        return builder._submit_bootstrap_loan(client, bridge, "nauvis", "player", loan, lambda _: None)

    session = DeterministicSession.__new__(DeterministicSession)
    session.reconcile_superseded_pipe_claim_enabled = mode != "control"
    session.invocations, session.bridge = invocations, bridge
    session._maintain_mall = lambda: None
    session._operations = lambda: {"produce": promote}
    if mode == "upkeep":
        with use_session_config(session.config):
            promote()
    else:
        session.run("produce")

    promotion, = journal_native_plans[1:]
    actions = promotion["phases"][0]["actions"]
    if mode == "control":
        assert not surveys
        assert all("configuration_preconditions" not in action for action in actions)
        assert all("pipe_transfer" not in entry for entry in invocations.returned_plans())
        return
    native_guard = actions[0]["configuration_preconditions"]
    assert native_guard["unit_number"] == 101
    assert native_guard["requester"]["unit_number"] == 102
    assert actions[1]["entity"] == "requester-chest"

    reopened = Invocations(script_output, "episode")
    proof = mall_construction.pipe_transfer_readback(client, reopened, "nauvis", "player", ledger.projects[owner])
    assert proof["claim"]["placement"]["operation_id"] == placement["operation_id"]
    assert proof["promotion_plan_sha256"] == plan_sha256(promotion)
    assert not reopened.record_pipe_claim_retirement(proof)
    recheck = reopened.begin("produce", {"item": "electric-furnace"})
    with reopened.capture_submissions(recheck, bridge):
        assert reopened.record_pipe_claim_retirement(proof)
        ledger.fail(owner)
        ledger.declare(owner, {"assembling-machine-1": 1}, {"assembling-machine-1": 1},
                       target_item="electric-furnace", compact_cell=CompactCellClaim(((54, 80), "left")))
    persisted = json.loads((reopened.directory / (recheck["operation_id"] + ".json")).read_text())
    assert persisted["pipe_claim_retirement_authorizations"] == [proof]
    assert ledger.projects[owner].compact_cell.allocation == ((54, 80), "left")
    # A reused receipt path cannot retroactively acknowledge a guarded transfer.
    saved_path = reopened.directory / (proof["operation_id"] + ".json")
    saved = json.loads(saved_path.read_text())
    submission = saved["submissions"][proof["submission"]]
    assert Path(submission["receipt"]).exists()
    submission["report"] = None
    reopened.save(saved)
    transfer = next(entry for entry in reopened.returned_plans() if "pipe_transfer" in entry)
    assert transfer["report"] is None
