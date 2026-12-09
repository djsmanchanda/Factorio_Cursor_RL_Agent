# Path: tests/test_laya_operation_outcome.py | Purpose: Verify typed operation receipts, correlated reconciliation and planned-job accounting.
import json

import pytest

from training.laya_operation_outcome import count, normalize, planned_job_accounting, reconcile_records, summarize_records

@pytest.mark.fast
def test_receipt_states_and_unknowns():
    rows = [{}, {"ok": False}, {"error_type": "ValueError"},
            {"code": "prerequisite_advanced"}, {"code": "material_shortage"},
            {"status": "construction_pending"}, {"status": "observed", "construction": {"pending": 0, "missing": 0}},
            {"code": "producing", "ok": True}, {"code": "done", "ok": True}]
    outcomes = [normalize(r) for r in rows]
    assert [o["state"] for o in outcomes] == ["unknown", "unknown", "fault", "prerequisite_advanced", "deferred", "constructing", "delivered", "producing", "completed"]
    totals = count(outcomes)
    assert totals["observed_decisions"] == 9
    assert sum(totals["states"].values()) == 9
    assert totals["states"]["fault"] == 1

@pytest.mark.fast
def test_collector_reconciles_only_correlated_receipt(tmp_path):
    import json
    from tools.laya_regression_scheduler import collect_result
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    identity = "transaction-" + "a" * 32 + ".json"
    (evidence / identity).write_text(json.dumps({"status": "observed", "construction": {"pending": 0, "missing": 0}}))
    rows = [{"outcome": {"status": "construction_pending", "transaction_id": identity}},
            {"outcome": {"status": "construction_pending"}}, {"outcome": {}},
            {"outcome": {"status": "failed", "error_type": "ValueError"}}]
    (evidence / "decision-states.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    result = collect_result(tmp_path, {"origin": "C0"})["outcome_counts"]
    assert result["observed_decisions"] == 4
    assert result["states"]["delivered"] == result["states"]["constructing"] == result["states"]["unknown"] == result["states"]["fault"] == 1

@pytest.mark.fast
def test_done_requires_explicit_consistent_success():
    assert normalize({"code": "done", "ok": False})["state"] == "unknown"
    assert normalize({"code": "done"})["state"] == "unknown"
    assert normalize({"code": "done", "ok": True})["state"] == "completed"

@pytest.mark.fast
def test_collector_checks_sibling_and_contradictory_envelopes(tmp_path):
    import json
    from tools.laya_regression_scheduler import collect_result
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    claim = normalize({"code": "done", "ok": True}, "build")
    rows = [{"outcome": {"code": "done", "ok": False}, "typed_outcome": claim},
            {"outcome": {"code": "done", "ok": True}, "typed_outcome": claim},
            {"outcome": {"typed_outcome": {"version": 1, "state": "completed", "evidence": {}}}}]
    (evidence / "decision-states.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    states = collect_result(tmp_path, {"origin": "C0"})["outcome_counts"]["states"]
    assert states["unknown"] == 2
    assert states["completed"] == 1


@pytest.mark.fast
def test_collector_preserves_unknown_rows_and_uses_shared_summary(tmp_path):
    import json
    from tools.laya_regression_scheduler import collect_result
    from training.laya_operation_outcome import summarize_records
    evidence = tmp_path / 'evidence'
    evidence.mkdir()
    records = evidence / 'decision-states.jsonl'
    row = {'run_id': 'one', 'index': 0, 'choice': {'family': 'wait'}, 'outcome': {'ok': True}}
    records.write_text(json.dumps(row) + '\n' + json.dumps(row) + '\n{broken\n')
    (evidence / 'clean-decisions.jsonl').write_text('[]\n' + json.dumps({'event': 'summary', 'loaded_tick': 1}) + '\n')
    result = collect_result(tmp_path, {'origin': 'C0', 'strict_target': 'C6'})
    assert result['outcome_counts'] == summarize_records(records)['outcome_counts']
    assert result['outcome_counts']['observed_decisions'] == 2
    assert result['duplicate_records'] == 1
    assert result['successor_passed'] is None


@pytest.mark.fast
def test_inherited_current_pass_is_not_an_earned_target(tmp_path):
    import json
    from tools.laya_regression_scheduler import collect_result
    evidence = tmp_path / 'evidence'
    evidence.mkdir()
    contract = {'observed_events': [], 'inherited_start': {'predicates': {'C1': {'status': 'passed'}}}}
    rows = [{'event': 'strict_current', 'tick': 20, 'loaded_tick': 10, 'statuses': {'C1': True},
             'predicate_evidence': {'_contract': contract}}]
    (evidence / 'clean-decisions.jsonl').write_text(''.join(json.dumps(row) + '\n' for row in rows))
    result = collect_result(tmp_path, {'origin': 'C0', 'strict_target': 'C1'})
    assert result['legacy_current_pass_reached'] == {'C1': 20}
    assert result['strict_reached'] == {}
    assert result['objective_eligible'] is False and result['successor_passed'] is None


@pytest.mark.fast
def test_status_publication_counts_every_frozen_planned_job(tmp_path):
    import json
    from tools.laya_regression_scheduler import _publish
    (tmp_path / 'planned-jobs.json').write_text(json.dumps({'jobs': [{'id': 'one'}, {'id': 'missing'}]}))
    (tmp_path / 'job-status.json').write_text(json.dumps({'jobs': [{'id': 'one', 'status': 'cancelled'}]}))
    _publish(tmp_path, lambda _: None)
    result = json.loads((tmp_path / 'job-status.json').read_text())['accounting']
    assert result['planned_jobs'] == 2 and result['missing_status_jobs'] == ['missing']
    assert sum(result['process_states'].values()) == 2


@pytest.mark.fast
def test_recorded_production_prerequisite_deferral_preserves_cause():
    # The shared builder emits a planned intended-difficulty signal, rather
    # than the generic waiting state, while upstream construction is pending.
    receipt = {"ok": False, "code": "production_prerequisite_deferred",
               "classification": "intended_difficulty", "state": "planned"}
    outcome = normalize(receipt, operation="produce")
    assert outcome["state"] == "deferred"
    assert outcome["cause"] == "production_prerequisite_deferred"
    assert outcome["evidence"] == receipt
    assert normalize({**receipt, "code": "unrecognized_deferred"})["state"] == "unknown"
    assert normalize({**receipt, "error_type": "ValueError"})["state"] == "fault"


def decision(index, outcome, *, family="assemble", operation_id=None):
    return {"run_id": "one", "index": index, "phase": "C6", "operation_id": operation_id,
            "choice": {"option_id": f"build.{index}", "family": family, "need_id": "advanced-circuit"},
            "outcome": outcome}


def test_pending_construction_joins_its_actual_receipt_without_completing_objective(tmp_path):
    name = "transaction-" + "a" * 32 + ".json"
    rows = [decision(0, {"status": "construction_pending", "transaction_id": name}),
            decision(1, {"status": "construction_pending"})]
    records = tmp_path / "decision-states.jsonl"
    records.write_text("".join(json.dumps(r) + "\n" for r in rows))
    (tmp_path / name).write_text(json.dumps({"transaction_id": name,
        "candidate": {"option_id": "build.0"}, "status": "observed", "construction": {"pending": 0, "missing": 0}}))
    result = summarize_records(records)
    assert result["initial_outcome_counts"]["states"]["constructing"] == 2
    assert result["outcome_counts"]["states"]["delivered"] == 1
    assert result["outcome_counts"]["states"]["constructing"] == 1
    assert result["outcome_counts"]["states"]["completed"] == 0
    assert result["objective_attempted"] is True


def test_operation_observations_match_the_invocation_and_preserve_initial_faults():
    rows = [decision(0, {"code": "submitted"}, operation_id="first"),
            decision(1, {"error_type": "ValueError"}, operation_id="second")]
    updates = [{"event": "operation_observation", "operation_id": "first",
                "outcome": {"operation": "assemble", "code": "done", "ok": True}},
               {"event": "operation_observation", "operation_id": "other",
                "outcome": {"code": "done", "ok": True}},
               {"event": "operation_observation", "operation_id": "second",
                "outcome": {"operation": "retire", "code": "done", "ok": True}}]
    result = reconcile_records(rows, observations=updates)
    assert result["outcome_counts"]["states"]["completed"] == 1
    assert result["outcome_counts"]["states"]["fault"] == 1
    assert result["initial_outcome_counts"]["states"]["fault"] == 1
    assert result["unmatched_observations"] == 1


def test_duplicate_and_malformed_rows_do_not_inflate_or_disappear(tmp_path):
    row = decision(0, {"code": "done", "ok": True})
    conflict = decision(0, {"code": "done", "ok": False})
    records = tmp_path / "decision-states.jsonl"
    records.write_text(json.dumps(row) + "\n" + json.dumps(row) + "\n" + json.dumps(conflict) + "\n{broken\n[]\n")
    result = summarize_records(records)
    assert result["outcome_counts"]["observed_decisions"] == 3
    assert result["outcome_counts"]["states"]["unknown"] == 3
    assert result["duplicate_records"] == 2
    assert result["conflicting_records"] == 1
    assert result["operation_attempts"] == {"attempted": 1, "wait_or_plan": 0,
        "identity_unknown": 2, "definition": "selected_nonwait_operation"}


def test_receipt_with_other_transaction_or_option_cannot_complete_work():
    name = "transaction-" + "a" * 32 + ".json"
    rows = [decision(0, {"status": "construction_pending", "transaction_id": name})]
    for changes in ({"transaction_id": "transaction-" + "b" * 32 + ".json"},
                    {"candidate": {"option_id": "build.8"}}):
        receipt = {"status": "observed", "construction": {"pending": 0, "missing": 0}, **changes}
        result = reconcile_records(rows, receipt_loader=lambda _: receipt)
        assert result["outcome_counts"]["states"]["constructing"] == 1
        assert result["unmatched_observations"] == 1


def test_all_planned_jobs_include_cancelled_failed_and_missing_status():
    planned = [{"id": x} for x in ("success", "cancelled", "fault", "missing")]
    jobs = [{"id": "success", "status": "completed", "objective_attempted": True, "successor_passed": True},
            {"id": "cancelled", "status": "cancelled", "objective_attempted": False},
            {"id": "fault", "status": "infrastructure_failure", "successor_passed": False}]
    result = planned_job_accounting(planned, jobs)
    assert result["planned_jobs"] == sum(result["process_states"].values()) == 4
    assert result["missing_status_jobs"] == ["missing"]
    assert result["objective_attempted_jobs"] == result["objective_completed_jobs"] == 1
    assert result["objective_attempt_unknown_jobs"] == result["objective_result_unknown_jobs"] == 2


def test_wait_is_an_observed_decision_and_legacy_anonymous_outcome_stays_unknown():
    result = reconcile_records([decision(0, {"ok": True}, family="wait"), {"outcome": {}}])
    assert result["outcome_counts"]["observed_decisions"] == 2
    assert result["operation_attempts"]["attempted"] == 0
    assert result["operation_attempts"]["wait_or_plan"] == 1
    assert result["objective_attempted"] is None
