# Path: tests/test_laya_regression_scheduler.py | Purpose: Verify earned restart bundles, shared admission, planned accounting and crash recovery.
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from orchestrator.checkpoint_milestones import CheckpointEvaluator
from tests.support.clock import EPOCH, ManualClock
from tests.support.laya_campaign import declared_contract, dispatched_run_command, drive_campaign_polls, frozen_suite
from tests.support.laya_workflow import FakeClient, snapshot
from tools import laya_checkpoint_regression as regression
from tools import laya_regression_scheduler as scheduler
from tools.checkpoint_catalog import atomic_json
from tools.laya_checkpoint_regression import handoff_ready, report
from training import laya_restart_checkpoint as checkpoint
from training.laya_restart_state import export_restart_state


@pytest.mark.fast
def test_real_strict_baseline_save_bundle_roundtrip_and_tamper_rejection(tmp_path):
    root = tmp_path/'source'
    server = root/'server'
    for name in ('saves', 'script-output', 'logs'):
        (server/name).mkdir(parents=True)
    manifest = {'production_authority': False, 'runtime': 'disposable_saved_world',
                'checkpoint_lineage': {'origin': 'C0', 'source_sha256': 'a'*64},
                'mod_hashes': {'mod/control.lua': 'hash'},
                'repository_revision': 'abcdef0123456789'}
    baseline, current = snapshot(0, 1), snapshot(100, 2)
    evaluator = CheckpointEvaluator()
    assert evaluator.evaluate('C4', current, baseline=baseline).passed
    client = FakeClient(server)
    class Bridge:
        def command(self, command):
            if 'tick_paused=' in command:
                return ''
            if 'paused=game.tick_paused' in command:
                return json.dumps({'tick':100,'paused':True})
            response = client.command(command)
            return '100' if 'server_save' in command else response
    session = SimpleNamespace(_baseline=baseline, _history=[baseline, current], episode_id='laya-origin',
        acceptance=lambda: {'C4': 'passed'}, export_restart_state=lambda mod_scope: export_restart_state(
            server/'script-output', 'laya-origin', mod_scope, baseline, [baseline, current], evaluator))
    adapter = SimpleNamespace(root=root, manifest=manifest, bridge=Bridge(),
        checkpoint_ownership_complete=lambda s: s is session,
        checkpoint_engine_receipt={'version':'2.1.24','build':87808,'binary_sha256':'a'*64,'validated':True})
    (server/'script-output/logs').mkdir()
    (server/'script-output/logs/deterministic-plan-reservations.jsonl').write_text('{"claim":"owned"}\n')
    bundle = checkpoint.capture(adapter, session, 'C4', {'phases_reached':['C0','C1','C2','C3'],
        '_checkpoint_boundary':{'pid':os.getpid(),'run_id':'test-run','operation_active':False,'decisions':3}},
        [{'ok': True, 'operation': 'starter', 'params': {'recipe':'iron-plate'}}], run_id='test-run')
    metadata, context = checkpoint.load(bundle)
    assert metadata['capture_tick'] == 100
    assert context['exact_continuation'] is False
    assert context['lifecycle'][0]['operation'] == 'starter'
    from tools import laya_checkpoint_bank as bank
    generation = bank.register(tmp_path/'bank', bundle)
    assert bank.discover(tmp_path/'bank')['C4'][0]['validated'] is False
    with pytest.raises(ValueError,match='no live reload'):
        bank.select(tmp_path/'bank','C4',generation)
    with pytest.raises(ValueError,match='already registered'):
        bank.register(tmp_path/'bank',bundle)
    destination = tmp_path/'copy'
    destination.mkdir()
    atomic_json(destination/'manifest.json', {**manifest, 'source_sha256': metadata['world']['sha256']})
    restored, context = checkpoint.restore(bundle, destination)
    assert restored.baseline == baseline
    assert restored.history[-1] == current
    assert restored.evaluator.reached == {'C4'}
    assert (destination/'server/script-output/logs/deterministic-plan-reservations.jsonl').read_text() == '{"claim":"owned"}\n'
    (bundle/'state/logs/laya-restart-context.json').write_text('{}')
    with pytest.raises(ValueError, match='hash'):
        checkpoint.load(bundle)


@pytest.mark.fast
def test_host_admission_counts_stale_and_reserved_worlds_and_stale_gate_blocks(tmp_path):
    registry = tmp_path/'registry'
    atomic_json(registry/'_host-scheduler-gate/job-status.json', {'updated': 100, 'controller': {'slots': 2}})
    atomic_json(registry/'old/job-status.json', {'updated': 0, 'jobs': [{'status':'running'}]})
    atomic_json(registry/'new/job-status.json', {'jobs': [{'status':'queued','admission_reserved':True}]})
    assert not scheduler.may_admit(registry, 100, available_gb=20)
    atomic_json(registry/'new/job-status.json', {'jobs': []})
    assert scheduler.may_admit(registry, 100, available_gb=20)
    assert not scheduler.may_admit(registry, 281, available_gb=20)
    assert not scheduler.may_admit(registry, 100, available_gb=2)


@pytest.mark.fast
def test_freeze_requires_predecessor_host_budget_and_full_window(tmp_path, monkeypatch):
    from datetime import datetime

    root, registry = frozen_suite(tmp_path)
    assert len(scheduler.read(root/'job-status.json')['jobs']) == 4
    assert scheduler.run_one(root) == 'waiting_for_predecessors'
    atomic_json(registry/'predecessor/job-status.json', {'jobs':[{'status':'completed'}]})
    assert scheduler.run_one(root) == 'waiting_for_host_budget'
    assert report(root)['planned'] == 4
    assert sum(g['unknown'] for g in report(root)['groups']) == 4

    spec = scheduler.read(root/'regression.json')
    cutoff = datetime.fromisoformat(spec['until']).timestamp() - spec['trial_wall_seconds']
    monkeypatch.setattr(scheduler, 'may_admit', lambda *_: True)
    monkeypatch.setattr(scheduler, 'ports_free', lambda *_: True)
    monkeypatch.setattr(scheduler.time, 'time', lambda: cutoff)
    _, _, admitted = scheduler._reserve_job(root)
    assert admitted['admission_reserved'] is True

    monkeypatch.setattr(scheduler.time, 'time', lambda: cutoff + 1)
    assert scheduler._reserve_job(root) == 'deadline'
    jobs = scheduler.read(root/'job-status.json')['jobs']
    assert jobs[0]['status'] == 'preparing' and jobs[0]['admission_reserved'] is True
    assert all(job['status'] == 'cancelled' and job['termination_cause'] == 'campaign_deadline_unstarted'
               and not job['admission_reserved'] for job in jobs[1:])


def test_full_origin_cohort_runs_a_control_and_several_variants_on_shared_seeds(tmp_path):
    root, _ = frozen_suite(tmp_path, arms=('reference', 'hold', 'chests', 'plastic'))
    jobs = scheduler.read(root/'job-status.json')['jobs']
    # Each seed's arms are admitted together, so every variant pairs with the control.
    assert [j['arm'] for j in jobs[:4]] == ['reference', 'hold', 'chests', 'plastic']
    assert {j['seed'] for j in jobs[:4]} == {1} and len(jobs) == 8
    assert len(scheduler.read(root/'freeze.json')['arms']) == 4
    (tmp_path/'too-many').mkdir()
    with pytest.raises(ValueError, match='measurement arms'):
        frozen_suite(tmp_path/'too-many', arms=tuple(f'arm{i}' for i in range(10)))


def test_full_origin_plans_c7_strict_stop_when_declared(tmp_path):
    root, _ = frozen_suite(tmp_path, spec_updates={'full_strict_target': 'C7'})
    jobs = scheduler.read(root/'planned-jobs.json')['jobs']
    assert len(jobs) == 4
    assert all(j['origin'] == 'C0' and j['strict_target'] == 'C7' for j in jobs)


def test_capture_selection_rejects_invalid_or_nonsetup_lanes(tmp_path):
    spec = {'name':'setup', 'purpose':'disposable_source_setup', 'arms':{'reference':{}},
            'seeds':[1], 'max_game_ticks':100, 'trial_wall_seconds':60,
            'checkpoint_catalog':'catalog', 'capture_checkpoints':['C1', 'C1']}
    with pytest.raises(ValueError, match='Capture selection'):
        scheduler.enqueue(tmp_path, tmp_path/'registry', spec)
    spec['capture_checkpoints'] = ['C0']
    with pytest.raises(ValueError, match='Capture selection'):
        scheduler.enqueue(tmp_path, tmp_path/'registry', spec)
    assert not (tmp_path/'registry').exists()


@pytest.mark.fast
def test_dispatch_records_an_actual_command_failure_and_cleans_reservation(tmp_path, monkeypatch):
    root, registry = frozen_suite(tmp_path)
    atomic_json(registry/'predecessor/job-status.json', {'jobs':[{'status':'completed'}]})
    monkeypatch.setattr(scheduler,'may_admit',lambda *a,**kw: True)
    monkeypatch.setattr(scheduler,'ports_free',lambda *a: True)
    calls=[]
    def fail(command, **kwargs):
        calls.append(command)
        raise subprocess.CalledProcessError(7,command)
    assert scheduler.run_one(root, executor=fail) == 'infrastructure_failure'
    job = scheduler.read(root/'job-status.json')['jobs'][0]
    assert job['admission_reserved'] is False
    assert 'CalledProcessError' in job['termination_cause']
    assert calls[0][2] == 'prepare'
    assert report(root)['planned'] == 4


def test_explicit_game_speed_propagates_and_legacy_roots_keep_1x(tmp_path, monkeypatch):
    root, registry = frozen_suite(tmp_path, spec_updates={'game_speed': 3.25})
    assert scheduler.read(root/'regression.json')['game_speed'] == 3.25
    run = dispatched_run_command(root, registry, monkeypatch)
    assert run[run.index('--speed')+1] == '3.25'
    assert run[run.index('--max-game-ticks')+1] == '1000'
    assert '--max-wall-seconds' not in run and '--campaign-deadline' not in run
    spec = scheduler.read(root/'regression.json')
    del spec['game_speed']  # a root frozen before the field existed
    atomic_json(root/'regression.json', spec)
    scheduler._publish(root, lambda status: status.update(last_admit=0))
    freeze = scheduler.read(root/'freeze.json')
    atomic_json(root/'freeze.json', {**freeze, 'spec_sha256': scheduler.sha(root/'regression.json')})
    run = dispatched_run_command(root, registry, monkeypatch)
    assert run[run.index('--speed')+1] == '1'


@pytest.mark.fast
def test_recovery_retains_reservation_when_owned_cleanup_cannot_be_verified(tmp_path, monkeypatch):
    root, registry = frozen_suite(tmp_path)
    data=scheduler.read(root/'job-status.json')
    data['jobs'][0].update(status='running',admission_reserved=True,world=str(tmp_path/'orphan'))
    atomic_json(root/'job-status.json',data)
    def blocked(*args): raise ValueError('still alive')
    monkeypatch.setattr(scheduler,'scoped_stop',blocked)
    with pytest.raises(ValueError,match='still alive'):
        scheduler.run_one(root)
    assert scheduler.read(root/'job-status.json')['jobs'][0]['admission_reserved'] is True


@pytest.mark.fast
def test_recovery_preserves_a_published_terminal_result(tmp_path, monkeypatch):
    root, _ = frozen_suite(tmp_path)
    status = scheduler.read(root/'job-status.json')
    status['jobs'][0].update(status='completed', admission_reserved=True, world=str(tmp_path/'world'),
                             termination_cause='stalled', strict_reached={'C6':123})
    atomic_json(root/'job-status.json', status)
    monkeypatch.setattr(scheduler, 'scoped_stop', lambda *args: None)
    scheduler.recover(root)
    job = scheduler.read(root/'job-status.json')['jobs'][0]
    assert job['status'] == 'completed' and job['termination_cause'] == 'stalled'
    assert job['strict_reached'] == {'C6':123}
    assert job['cleanup_completed'] and not job['admission_reserved']


@pytest.mark.fast
@pytest.mark.parametrize('dynamic, observed, requested, free, process_kind, error', [
    (True, 41002, 0, False, None, None),
    (False, 41002, 0, True, None, None),
    (False, 41002, 0, False, None, 'ports remain occupied'),
    (True, 41003, 0, False, None, 'ports remain occupied'),
    (True, 41002, 41002, False, None, 'ports remain occupied'),
    (True, 41002, 0, False, 'runner', 'Owned runner remains alive'),
    (True, 41002, 0, False, 'server', 'Owned Factorio remains alive'),
    (True, 41002, 0, False, 'reused_pid', 'Server identity cannot be established'),
])
def test_cleanup_releases_reused_ports_only_with_verified_dynamic_scope(
        tmp_path, monkeypatch, dynamic, observed, requested, free, process_kind, error):
    root = tmp_path/'old'
    code = root/'arms/a/code'
    world = code/'data/laya-saved-world/old/job'
    atomic_json(root/'regression.json', {
        'dynamic_ports': dynamic, 'python': sys.executable, 'factorio_binary': sys.executable,
    })
    atomic_json(root/'job-status.json', {'jobs': [{
        'id': 'job', 'arm': 'a', 'world': str(world), 'status': 'running',
        'admission_reserved': True, 'game_port': 41001, 'rcon_port': observed,
    }]})
    atomic_json(world/'manifest.json', {
        'game_port': 41001, 'rcon_port': 41002, 'requested_game_port': 0, 'requested_rcon_port': requested,
    })
    proc = tmp_path/'proc'
    process = proc/'100'
    process.mkdir(parents=True)
    config = str(world/'server/config.ini')
    runner = str(code/'tools/run_laya_clean.py')
    args = ['factorio', '--config', f'{config}.other-world', '--rcon-port', '41002']
    owned_args = {
        'runner': [sys.executable, runner, 'run', '--root', str(world)],
        'server': ['factorio', '--config', config],
    }
    if process_kind == 'reused_pid':
        (world/'server').mkdir()
        (world/'server/factorio.pid').write_text(process.name)
    (process/'cmdline').write_bytes(b'\0'.join(arg.encode() for arg in owned_args.get(process_kind, args)) + b'\0')
    monkeypatch.setattr(scheduler, 'Path', lambda path: proc if path == '/proc' else Path(path))
    monkeypatch.setattr(scheduler, 'time', ManualClock())
    monkeypatch.setattr(scheduler, 'ports_free', lambda *ports: free)

    def recover_under_lock(path):
        with (path/'coordinator.lock').open('a') as handle:
            with pytest.raises(BlockingIOError):
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        scheduler.recover(path)

    monkeypatch.setattr(regression, 'recover', recover_under_lock)
    command = ['cleanup', '--root', str(root), '--registry', str(tmp_path)]
    if error:
        with pytest.raises(ValueError, match=error):
            regression.main(command)
    else:
        assert regression.main(command) == 0
    job = scheduler.read(root/'job-status.json')['jobs'][0]
    assert job['admission_reserved'] is bool(error)
    assert job['cleanup_completed'] is (error is None)
    assert job['status'] == 'infrastructure_failure'
    assert job['termination_cause'] == 'coordinator_interrupted_attempt'


@pytest.mark.fast
def test_missing_telemetry_is_unknown_and_success_is_not_fresh_acceptance(tmp_path):
    job={'strict_target':'C6','bundle':'checkpoint'}
    result=scheduler.collect_result(tmp_path,job)
    assert result['successor_passed'] is None
    evidence=tmp_path/'evidence'
    evidence.mkdir()
    rows=[{'event':'acceptance','tick':100,'statuses':{'C5':'passed','C6':'failed'}},
          {'event':'acceptance','tick':120,'statuses':{'C5':'passed','C6':'passed'}}]
    (evidence/'clean-decisions.jsonl').write_text('\n'.join(map(json.dumps,rows)))
    result=scheduler.collect_result(tmp_path,job)
    assert result['successor_passed'] is None and result['legacy_latch_reached']['C6']==120
    rows += [{'event':'strict_current','loaded_tick':100,'tick':120,'statuses':{'C6':True},
              'elapsed_seconds':2,'decisions':3}]
    (evidence/'clean-decisions.jsonl').write_text('\n'.join(map(json.dumps,rows)))
    result=scheduler.collect_result(tmp_path,job)
    assert result['successor_passed'] is True and result['strict_reached']['C6']==120
    assert result['full_run_acceptance_gate']=='not_evaluated'
    assert result['exact_continuation'] is False


def test_research_evidence_is_reported_per_origin_and_missing_is_unknown(tmp_path):
    root, _ = frozen_suite(tmp_path)
    spec = scheduler.read(root/'regression.json')
    spec['research_target'] = 'mining-productivity-4'
    atomic_json(root/'regression.json', spec)
    status = scheduler.read(root/'job-status.json')
    status['jobs'][0].update(status='completed', started=1, loaded_tick=20_000,
        research_acceptance={'available': True, 'earned': False, 'research_units': 2.2,
                             'sustain_ticks': 18_000, 'rungs': [
                                 {'start_tick': 1_000, 'tick': 19_000, 'rate': 0.25},
                                 {'start_tick': 19_000, 'tick': 39_000, 'rate': 0.5},
                                 {'start_tick': 39_000, 'tick': 57_000, 'rate': 1},
                                 {'start_tick': 57_000, 'tick': 75_000, 'rate': 2},
                             ]})
    atomic_json(root/'job-status.json', status)
    groups = report(root)['groups']
    assert sum(g['research']['observed'] for g in groups) == 1
    assert sum(g['research']['progressed'] for g in groups) == 1
    assert sum(g['research']['earned'] for g in groups) == 0
    assert sum(g['research']['unknown'] for g in groups) == 3
    assert all(g['research']['target'] == 'mining-productivity-4' for g in groups)
    assert sum(g['research']['sustain_evidence_runs'] for g in groups) == 1
    assert [g['research']['runs_by_highest_sustained_units_per_game_minute'] for g in groups
            if g['research']['sustain_evidence_runs']] == [{120: 1}]
    for units, expected in [(2.2, 2.2), (0, 0), (None, None), (True, None), (-1, None)]:
        status['jobs'][0]['research_acceptance']['research_units'] = units
        atomic_json(root/'job-status.json', status)
        counters = [group['research'] for group in report(root)['groups']]
        known = [c['max_research_units'] for c in counters if c['units_observed']]
        assert known == ([] if expected is None else [expected])
        assert sum(c['progressed'] for c in counters) == (expected is not None and expected > 0)
    del status['jobs'][0]['research_acceptance']['rungs'][2:]
    atomic_json(root/'job-status.json', status)
    groups = report(root)['groups']
    assert sum(g['research']['sustain_evidence_runs'] for g in groups) == 1
    assert all(not g['research']['runs_by_highest_sustained_units_per_game_minute'] for g in groups)
    del status['jobs'][0]['research_acceptance']['rungs'][0]['start_tick']
    atomic_json(root/'job-status.json', status)
    assert all(not g['research']['sustain_evidence_runs'] for g in report(root)['groups'])


def test_collect_result_preserves_research_receipt(tmp_path):
    evidence = tmp_path/'evidence'
    evidence.mkdir()
    receipt = {'available':True, 'earned':True, 'research_units':10}
    (evidence/'clean-decisions.jsonl').write_text(json.dumps({'event':'summary',
        'objective_version':'laya-research-consumption-v1','research_acceptance':receipt})+'\n')
    result = scheduler.collect_result(tmp_path, {'origin':'C0','strict_target':None})
    assert result['research_acceptance'] == receipt
    assert result['objective_version'] == 'laya-research-consumption-v1'


def test_collect_result_preserves_live_mission_and_initial_eligibility(tmp_path):
    evidence = tmp_path/'evidence'
    evidence.mkdir()
    mission = {'objective_mode':'research_completion', 'research_target':'mining-productivity-4',
               'operation_families':['research_select','research_labs','scale_production'],
               'eligibility_version':'initial-research-eligibility-v1'}
    eligibility = {'state':'eligible', 'target':'mining-productivity-4', 'requested_level':4, 'tick':512000}
    job = {'origin':'C0'}
    journal = evidence/'clean-decisions.jsonl'
    journal.write_text(json.dumps({'event':'mission_start', **mission, 'initial_eligibility':eligibility})+'\n')
    result = scheduler.collect_result(tmp_path, job)
    assert result['observed_mission'] == mission
    assert result['initial_research_eligibility'] == eligibility
    journal.write_text(json.dumps({'event':'summary', 'accepted':[]})+'\n')
    result = scheduler.collect_result(tmp_path, job)
    assert result['observed_mission'] is None and result['initial_research_eligibility'] is None


@pytest.mark.parametrize('field', ['game_port_base', 'rcon_port_base'])
@pytest.mark.parametrize('base', [0, 65533, 65600, True, '29100'])
def test_invalid_port_range_rejected_before_freeze(tmp_path, field, base):
    spec = {'game_port_base': 29100, 'rcon_port_base': 29200, field: base}
    with pytest.raises(ValueError, match=field):
        scheduler.validate_port_ranges(spec, 4, tmp_path/'registry')
    assert not (tmp_path/'registry').exists()


@pytest.mark.fast
def test_ports_conflict_only_with_same_protocol_or_unreleased_worlds(tmp_path):
    registry = tmp_path/'registry'
    root = registry/'old'
    atomic_json(root/'regression.json', {'game_port_base': 20000, 'rcon_port_base': 21000})
    atomic_json(root/'freeze.json', {'planned_jobs': 4})
    atomic_json(root/'job-status.json', {'jobs': [{'status': 'running'}]})
    spec = {'game_port_base': 20002, 'rcon_port_base': 22000}
    with pytest.raises(ValueError, match='overlaps old'):
        scheduler.validate_port_ranges(spec, 4, registry)
    scheduler.validate_port_ranges({**spec, 'after': ['old']}, 4, registry)
    # UDP and TCP can use the same numeric port. Bounds are inclusive.
    scheduler.validate_port_ranges({'game_port_base': 21000, 'rcon_port_base': 20000}, 4, registry)
    scheduler.validate_port_ranges({'game_port_base': 65532, 'rcon_port_base': 65532}, 4)
    atomic_json(root/'job-status.json', {'jobs': [{'status': 'completed', 'world': 'owned'}]})
    with pytest.raises(ValueError, match='overlaps old'):
        scheduler.validate_port_ranges(spec, 4, registry)
    atomic_json(root/'job-status.json', {'jobs': [{'status': 'cancelled_before_start'}]})
    scheduler.validate_port_ranges(spec, 4, registry)


@pytest.mark.fast
def test_dynamic_ports_opt_in_bypasses_static_port_ranges_and_conflicts(tmp_path):
    registry = tmp_path/'registry'
    root = registry/'old'
    atomic_json(root/'regression.json', {'game_port_base': 20000, 'rcon_port_base': 21000})
    atomic_json(root/'freeze.json', {'planned_jobs': 4})
    atomic_json(root/'job-status.json', {'jobs': [{'status': 'running'}]})
    facts = scheduler.validate_port_ranges({'dynamic_ports': True}, 12, registry)
    assert facts['dynamic_ports'] is True
    # Another cohort using fixed ports must also coexist cleanly with an active dynamic-port cohort.
    dyn = registry/'dyn'
    atomic_json(dyn/'regression.json', {'dynamic_ports': True})
    atomic_json(dyn/'freeze.json', {'planned_jobs': 6})
    atomic_json(dyn/'job-status.json', {'jobs': [{'status': 'running'}]})
    scheduler.validate_port_ranges({'game_port_base': 22000, 'rcon_port_base': 23000}, 4, registry)


def test_geometry_status_receipts_are_not_invented_tool_errors(tmp_path):
    evidence = tmp_path/'evidence'
    evidence.mkdir()
    outcomes = [{'status': 'planned'}, {'status': 'construction_pending'},
                {'ok': True}, {'ok': False, 'code': 'power_route_unavailable'},
                {'status': 'failed', 'error_type': 'SavedWorldError', 'error': 'selected plan became illegal'}]
    (evidence/'decision-states.jsonl').write_text('\n'.join(
        json.dumps({'outcome': outcome}) for outcome in outcomes))
    result = scheduler.collect_result(tmp_path, {'origin': 'C0'})
    assert result['faults'] == {'power_route_unavailable': 1, 'runner_error:SavedWorldError': 1}
    (evidence/'clean-decisions.jsonl').write_text(json.dumps({'event': 'summary', 'faults': {}, 'stop': 'stalled'}))
    assert scheduler.collect_result(tmp_path, {'origin': 'C0'})['faults'] == {}
    assert scheduler.collect_result(tmp_path, {'origin': 'C0'})['stop_classification'] == 'genuine_failure'


def test_report_uses_early_latches_after_history_trim_and_per_arm_target(tmp_path):
    root, _ = frozen_suite(tmp_path)
    spec = scheduler.read(root/'regression.json')
    spec['arms']['candidate']['research_target'] = 'mining-productivity-4'
    atomic_json(root/'regression.json', spec)
    status = scheduler.read(root/'job-status.json')
    status['jobs'][0].update(status='completed', loaded_tick=100, strict_reached={'C4': 120, 'C7': 150},
                            strict_current=[{'tick': 2000, 'statuses': {'C4': False, 'C7': None}}])
    atomic_json(root/'job-status.json', status)
    group = next(g for g in report(root)['groups'] if g['arm'] == 'candidate')
    assert group['strict_reach']['C4']['reached'] == 1
    assert group['strict_reach']['C7']['reached'] == 1
    assert group['held_at_end']['C7']['unknown'] == 2
    assert group['research']['target'] == 'mining-productivity-4'


@pytest.mark.fast
def test_waiting_dispatch_heartbeats_without_rewriting_the_whole_status(tmp_path, monkeypatch):
    """Large status projections must not be rewritten on every waiting poll."""
    root = tmp_path/'cohort'
    path = root/'job-status.json'
    clock = ManualClock()
    monkeypatch.setattr(scheduler, 'time', clock)
    status = {'updated': clock.time(), 'jobs': [{'id': 'a', 'status': 'queued'}]}
    atomic_json(path, status)
    before = path.stat().st_ino
    waiting = lambda status: 'waiting_for_host_budget'

    clock.sleep(239)
    assert scheduler._publish(root, waiting, min_interval=240) == 'waiting_for_host_budget'
    assert path.stat().st_ino == before
    assert scheduler.read(path)['updated'] == EPOCH

    clock.sleep(1)
    scheduler._publish(root, waiting, min_interval=240)
    assert scheduler.read(path)['updated'] == clock.time()
    clock.sleep(1)
    scheduler._publish(root, lambda status: {'id': 'a', 'status': 'preparing'}, min_interval=240)
    assert scheduler.read(path)['updated'] == clock.time()


def test_max_workers_defaults_to_the_pool_size_and_is_bounded():
    assert scheduler.cohort_workers({}) == scheduler.MAX_MIXED_WORKERS
    assert scheduler.cohort_workers({'max_workers': 8}) == 8
    for bad in (0, -1, scheduler.MAX_MIXED_WORKERS + 1, '8', 8.0, True):
        with pytest.raises(ValueError):
            scheduler.cohort_workers({'max_workers': bad})


@pytest.mark.fast
def test_contended_admission_does_not_queue_dispatch_threads(tmp_path):
    root, _ = frozen_suite(tmp_path)
    atomic_json(root.parent/'predecessor/job-status.json', {'jobs':[{'status':'completed'}]})
    with scheduler.lock(root.parent/'.host-admission.lock'):
        assert scheduler._reserve_job(root) == 'waiting_for_admission_lock'
    assert all(j['status']=='queued' for j in scheduler.read(root/'job-status.json')['jobs'])


def test_adaptive_campaign_exceeds_old_cap_but_obeys_host_budget(tmp_path, monkeypatch):
    from threading import Event

    frozen_cap, host_cap = 8, 10
    root, registry = frozen_suite(tmp_path, arms=tuple(f'arm{i}' for i in range(6)),
                                  spec_updates={'max_workers': frozen_cap})
    freeze_hash = scheduler.sha(root/'regression.json')
    atomic_json(registry/'predecessor/job-status.json', {'jobs': [{'status': 'completed'}]})
    release = Event()

    def budget(*args, **kwargs):
        jobs = scheduler.read(root/'job-status.json')['jobs']
        occupied = sum(bool(job.get('admission_reserved')) for job in jobs)
        assert occupied <= host_cap
        if occupied == host_cap:
            assert sum(job['status'] == 'queued' for job in jobs) == 2
            release.set()
            return False
        return True

    def execute(root, executor, spec, freeze, job):
        assert release.wait(10), 'host cap was never reached'
        scheduler._update_job(root, job['id'], {
            'status': 'completed', 'admission_reserved': False, 'cleanup_completed': True,
        })
        return 'completed'

    drive_campaign_polls(monkeypatch, lambda active: release.is_set())
    monkeypatch.setattr(scheduler, 'may_admit', budget)
    monkeypatch.setattr(scheduler, 'ports_free', lambda *args: True)
    monkeypatch.setattr(scheduler, '_execute_job', execute)
    assert scheduler.run_campaign(root, adaptive=True) == 'complete'
    assert release.is_set()
    assert scheduler.read(root/'dispatch-control.json')['frozen_max_workers'] == frozen_cap
    assert scheduler.sha(root/'regression.json') == freeze_hash


@pytest.mark.fast
def test_declared_contract_freeze_reservation_and_missing_outcomes(tmp_path, monkeypatch):
    root, registry = frozen_suite(tmp_path, contract=declared_contract())
    freeze = scheduler.read(root/'freeze.json')
    assert freeze['experiment_contract']['sha256'] == scheduler.sha(root/'experiment-contract.json')
    assert report(root)['experiment_contract']['state'] == 'valid_declared'
    atomic_json(registry/'predecessor/job-status.json', {'jobs': [{'status': 'completed'}]})
    monkeypatch.setattr(scheduler, 'may_admit', lambda *a, **kw: True)
    monkeypatch.setattr(scheduler, 'ports_free', lambda *a: True)
    assert scheduler._reserve_job(root)[2]['admission_reserved'] is True
    result = report(root)
    assert result['planned'] == 4 and sum(g['unknown'] for g in result['groups']) == 4
    assert result['exposure_evidence'] == result['effective_intervention_evidence'] == 'unknown'
    (root/'job-status.json').unlink()
    result = report(root)
    assert result['planned'] == 4 and sum(g['unknown'] for g in result['groups']) == 4


def test_legacy_and_calibration_remain_descriptive(tmp_path, monkeypatch):
    monkeypatch.setattr(scheduler, 'frozen_capability', lambda *args: {'objective_modes': ['measurement_only']})
    root, _ = frozen_suite(tmp_path, spec_updates={'objective_mode': 'measurement_only'})
    result = report(root)
    assert result['experiment_contract']['state'] == 'descriptive_unknown'
    assert result['inference_eligibility'] == 'unknown' and result['planned'] == 4


@pytest.mark.parametrize('change', ['missing', 'arm', 'window', 'path', 'actual_path', 'unknown_field', 'boolean_tick'])
def test_bad_contract_rejected_before_freeze(tmp_path, change):
    contract = declared_contract()
    updates = {}
    if change == 'missing':
        del contract['hypothesis']
    elif change == 'arm':
        contract['arms']['control'] = 'absent'
    elif change == 'window':
        contract['window']['game_ticks'] += 1
    elif change == 'path':
        updates['action_path'] = 'geometry'
    elif change == 'actual_path':
        contract['action_path'] = 'geometry'
    elif change == 'unknown_field':
        contract['endpoint_typo'] = 'wrong'
    else:
        contract['window']['game_ticks'] = True
    with pytest.raises(ValueError):
        frozen_suite(tmp_path, contract=contract, spec_updates=updates)


@pytest.mark.parametrize('change', ['contract', 'missing', 'order', 'job', 'arm', 'status_arm'])
def test_tampered_binding_blocks_reservation(tmp_path, change):
    root, registry = frozen_suite(tmp_path, contract=declared_contract())
    atomic_json(registry/'predecessor/job-status.json', {'jobs': [{'status': 'completed'}]})
    if change == 'contract':
        (root/'experiment-contract.json').write_text('{}')
    elif change == 'missing':
        (root/'experiment-contract.json').unlink()
    elif change in ('order', 'job'):
        plan = scheduler.read(root/'planned-jobs.json')
        if change == 'order':
            plan['jobs'].reverse()
        else:
            plan['jobs'][0]['seed'] = 99
        atomic_json(root/'planned-jobs.json', plan)
    elif change == 'arm':
        freeze = scheduler.read(root/'freeze.json')
        freeze['arms'][0]['code_sha256'] = 'changed'
        atomic_json(root/'freeze.json', freeze)
    else:
        status = scheduler.read(root/'job-status.json')
        status['jobs'][0]['arm'] = 'reference'
        atomic_json(root/'job-status.json', status)
    with pytest.raises(ValueError):
        scheduler._reserve_job(root)
    assert not any(j.get('admission_reserved') for j in scheduler.read(root/'job-status.json')['jobs'])


@pytest.mark.parametrize('change', ['missing', 'duplicate', 'wrong_arm', 'wrong_seed', 'malformed_file', 'plan_order'])
def test_contract_report_preserves_bound_denominator_and_identity(tmp_path, change):
    root, _ = frozen_suite(tmp_path, contract=declared_contract())
    status = scheduler.read(root/'job-status.json')
    expected = status['jobs'][0]
    if change == 'missing':
        status['jobs'].pop(0)
    elif change == 'duplicate':
        status['jobs'].append({**expected, 'successor_passed': True})
    elif change == 'wrong_arm':
        status['jobs'][0] = {**expected, 'arm': 'reference', 'successor_passed': True}
    elif change == 'wrong_seed':
        status['jobs'][0] = {**expected, 'seed': 99, 'successor_passed': True}
    elif change == 'plan_order':
        planned = scheduler.read(root/'planned-jobs.json')
        planned['jobs'].reverse()
        atomic_json(root/'planned-jobs.json', planned)
    atomic_json(root/'job-status.json', status)
    if change == 'malformed_file':
        (root/'job-status.json').write_text('{broken')
    result = report(root)
    assert result['denominator_evidence']['state'] == 'bound_plan'
    assert result['planned'] == 4 and sum(g['planned'] for g in result['groups']) == 4
    assert result['jobs'][0]['arm'] == expected['arm'] and result['jobs'][0]['seed'] == expected['seed']
    assert sum(g['observed_successors'] for g in result['groups']) == 0
    assert sum(g['unknown'] for g in result['groups']) == 4
    if change == 'plan_order':
        assert result['experiment_contract']['state'] == 'invalid'
    assert result['inference_eligibility'] == 'unknown'


def test_contract_publication_is_durable_and_exclusive(tmp_path, monkeypatch):
    from tools import laya_experiment_contract as contract
    binding = contract.make_binding(declared_contract(), [], [])
    original = contract.publish(tmp_path, binding)
    raw = (tmp_path/'experiment-contract.json').read_bytes()
    with pytest.raises(FileExistsError):
        contract.publish(tmp_path, {**binding, 'version': 2})
    assert (tmp_path/'experiment-contract.json').read_bytes() == raw
    assert original['sha256'] == scheduler.sha(tmp_path/'experiment-contract.json')
    failed = tmp_path/'failed'
    failed.mkdir()
    monkeypatch.setattr(contract.os, 'fsync', lambda _: (_ for _ in ()).throw(OSError('flush failed')))
    with pytest.raises(OSError):
        contract.publish(failed, binding)
    assert list(failed.iterdir()) == []


@pytest.mark.fast
def test_binding_boolean_version_and_changed_spec_are_refused(tmp_path):
    root, _ = frozen_suite(tmp_path, contract=declared_contract())
    from tools import laya_experiment_contract as contract
    freeze = scheduler.read(root/'freeze.json')
    binding = contract.load_binding(root, freeze['experiment_contract'])
    binding['version'] = True
    (root/'experiment-contract.json').write_bytes(contract.canonical(binding))
    freeze['experiment_contract']['sha256'] = scheduler.sha(root/'experiment-contract.json')
    atomic_json(root/'freeze.json', freeze)
    assert report(root)['experiment_contract']['state'] == 'invalid'
    with pytest.raises(ValueError):
        scheduler._reserve_job(root)
    # Restore the original artifact, then change an otherwise unvalidated spec field.
    binding['version'] = 1
    (root/'experiment-contract.json').write_bytes(contract.canonical(binding))
    freeze['experiment_contract']['sha256'] = scheduler.sha(root/'experiment-contract.json')
    atomic_json(root/'freeze.json', freeze)
    spec = scheduler.read(root/'regression.json')
    spec['seeds'] = [99]
    atomic_json(root/'regression.json', spec)
    assert report(root)['experiment_contract']['state'] == 'invalid'


def test_seeded_assignment_boundaries(tmp_path, monkeypatch):
    from collections import Counter
    from tools import laya_mixed_design

    def mixed_jobs(origins, *, arms, policy_seeds, **kwargs):
        return {'jobs': [dict(id=f'pair-{i}-{arm}', pair_id=i, origin='C0', checkpoint='C0',
                              arm=arm, seed=seed, source=origins['C0'], strict_target=None, status='queued')
                         for i, seed in enumerate(policy_seeds) for arm in arms]}
    monkeypatch.setattr(laya_mixed_design, 'build_jobs', mixed_jobs)
    monkeypatch.setattr(scheduler, 'frozen_capability', lambda *args: {'objective_modes': ['measurement_only']})
    for mixed in (False, True):
        plans = []
        for seed in (41, 41, 42):
            case = tmp_path / f'{mixed}-{len(plans)}'
            case.mkdir()
            contract = declared_contract()
            contract['assignment'] = {'method': 'sha256-rotations-v1', 'seed': seed}
            updates = {'seeds': list(range(60 if mixed else 12))}
            if mixed:
                updates.update(design='mixed-start-v1', objective_mode='measurement_only', origins={'C0': {'generation_id': 'source'}},
                               factorio_version='2.1.23')
            root, registry = frozen_suite(case, contract=contract, spec_updates=updates)
            plan = scheduler.read(root/'planned-jobs.json')['jobs']
            plans.append([j['id'] for j in plan])
            assert len(set(plans[-1])) == len(plan) == 2 * len(updates['seeds'])
            assert all(len({j['seed'] for j in plan[i:i+2]}) == 1 for i in range(0, len(plan), 2))
            assert Counter(j['arm'] for j in plan[::2]) == Counter(j['arm'] for j in plan[1::2])
            assert report(root)['planned'] == len(plan)
            atomic_json(registry/'predecessor/job-status.json', {'jobs': [{'status': 'completed'}]})
            monkeypatch.setattr(scheduler, 'may_admit', lambda *a, **kw: True)
            monkeypatch.setattr(scheduler, 'ports_free', lambda *a: True)
            assert scheduler._reserve_job(root)[2]['id'] == plan[0]['id']
            reordered = scheduler.read(root/'planned-jobs.json')
            reordered['jobs'].reverse()
            atomic_json(root/'planned-jobs.json', reordered)
            with pytest.raises(ValueError):
                scheduler._reserve_job(root)
            assert report(root)['planned'] == len(plan)
        assert plans[0] == plans[1] and plans[0] != plans[2]
        assert set(plans[0]) == set(plans[2])


@pytest.mark.parametrize('declaration', [{'method': 'sha256-rotations-v1', 'seed': True},
                                          {'method': 'sha256-rotations-v1', 'seed': -1},
                                          {'method': 'unknown', 'seed': 1}])
def test_assignment_bad_declaration_refused_before_publication(tmp_path, declaration):
    contract = declared_contract()
    contract['assignment'] = declaration
    with pytest.raises(ValueError):
        frozen_suite(tmp_path, contract=contract)
    assert not (tmp_path/'registry').exists()


def test_assignment_rejects_incomplete_blocks_before_publication(tmp_path, monkeypatch):
    from tools import laya_experiment_assignment
    original = laya_experiment_assignment.assign
    def broken(jobs, *args, **kwargs):
        return original(jobs[:-1], *args, **kwargs)
    monkeypatch.setattr(laya_experiment_assignment, 'assign', broken)
    contract = declared_contract()
    contract['assignment'] = {'method': 'sha256-rotations-v1', 'seed': 3}
    with pytest.raises(ValueError, match='complete matched'):
        frozen_suite(tmp_path, contract=contract)
    assert not (tmp_path/'registry').exists()


@pytest.mark.fast
def test_assignment_rotations_balance_remainders_and_reject_bad_blocks():
    from collections import Counter
    from tools.laya_experiment_assignment import assign
    arms = ['a', 'b', 'c', 'd']
    jobs = [dict(id=f'{seed}-{arm}', arm=arm, seed=seed, origin='C0', bundle=None,
                 strict_target=None) for seed in range(11) for arm in arms]
    declaration = {'method': 'sha256-rotations-v1', 'seed': 7}
    ordered = assign(jobs, arms, declaration, mixed=False)
    for position in range(len(arms)):
        counts = Counter(row['arm'] for row in ordered[position::len(arms)])
        assert max(counts.values()) - min(counts.values()) <= 1
    assert assign(ordered, arms, declaration, mixed=False) == ordered
    for bad in (jobs[:-1], jobs + [jobs[0]], jobs[:1] + [{**jobs[1], 'strict_target': 'C2'}] + jobs[2:]):
        with pytest.raises(ValueError):
            assign(bad, arms, declaration, mixed=False)


def test_assignment_recomputed_even_if_binding_and_plan_rewritten(tmp_path):
    from tools import laya_experiment_contract as contract_module
    contract = declared_contract()
    contract['assignment'] = {'method': 'sha256-rotations-v1', 'seed': 5}
    root, _ = frozen_suite(tmp_path, contract=contract, spec_updates={'seeds': list(range(8))})
    freeze = scheduler.read(root/'freeze.json')
    binding = contract_module.load_binding(root, freeze['experiment_contract'])
    binding['planned_jobs'].reverse()
    (root/'experiment-contract.json').write_bytes(contract_module.canonical(binding))
    freeze['experiment_contract']['sha256'] = scheduler.sha(root/'experiment-contract.json')
    atomic_json(root/'freeze.json', freeze)
    atomic_json(root/'planned-jobs.json', {'version': 1, 'jobs': binding['planned_jobs']})
    with pytest.raises(ValueError, match='assignment order'):
        scheduler._reserve_job(root)


def test_assignment_uses_real_mixed_origin_generator_before_freeze_and_admission(tmp_path, monkeypatch):
    import hashlib
    from collections import Counter
    from tools import laya_checkpoint_bank
    from tools.laya_mixed_design import build_jobs
    origins = {f'C{i}': {'generation_id': f'g{i}', 'validated': True, 'immutable': True} for i in range(7)}
    for origin, source in origins.items():
        if origin == 'C0':
            continue
        bundle = tmp_path / 'bundles' / origin
        bundle.mkdir(parents=True)
        (bundle / 'checkpoint.json').write_text('{}')
        source.update(bundle=str(bundle), bank=str(tmp_path / 'bank'))
    predicate_hash = hashlib.sha256(b'# fixture source\n').hexdigest()
    def checkpoint_metadata(path):
        name = Path(path).name
        origin = 'C' + name[1:] if name.startswith('g') else name
        return ({'checkpoint_id': origin, 'generation_id': origins[origin]['generation_id']},
                {'predicate_sha256': predicate_hash})
    monkeypatch.setattr(scheduler, 'load_checkpoint', checkpoint_metadata)
    monkeypatch.setattr(laya_checkpoint_bank, 'validated_receipts', lambda *a: [{'offline': True}])
    monkeypatch.setattr(scheduler, 'frozen_capability', lambda *a: {'objective_modes': ['measurement_only']})
    contract = declared_contract()
    contract['assignment'] = {'method': 'sha256-rotations-v1', 'seed': 2026}
    root, registry = frozen_suite(tmp_path, contract=contract, spec_updates={
        'seeds': list(range(60)), 'total_runs': 120, 'design': 'mixed-start-v1', 'objective_mode': 'measurement_only',
        'origins': origins, 'factorio_version': '2.1.24'})
    freeze = scheduler.read(root / 'freeze.json')
    original = build_jobs(origins, arms=('candidate', 'reference'), policy_seeds=range(60),
                          engine='2.1.24', mods=freeze['mods_sha256'], budget={'ticks': 1000, 'wall_seconds': 60})['jobs']
    plan = scheduler.read(root / 'planned-jobs.json')['jobs']
    fields = ('id', 'pair_id', 'origin', 'checkpoint', 'arm', 'seed', 'source',
              'generation_id', 'engine', 'mods', 'budget', 'strict_target')
    by_id = lambda rows: {row['id']: {field: row[field] for field in fields} for row in rows}
    assert by_id(plan) == by_id(original)
    assert Counter(row['origin'] for row in plan) == Counter(row['origin'] for row in original)
    assert Counter(row['arm'] for row in plan[::2]) == Counter(row['arm'] for row in plan[1::2])
    assert [row['id'] for row in plan] != [row['id'] for row in original]
    atomic_json(registry / 'predecessor/job-status.json', {'jobs': [{'status': 'completed'}]})
    monkeypatch.setattr(scheduler, 'may_admit', lambda *a, **k: True)
    monkeypatch.setattr(scheduler, 'ports_free', lambda *a: True)
    assert scheduler._reserve_job(root)[2]['id'] == plan[0]['id']
    assert report(root)['planned'] == len(original) == 120


def test_assignment_nonfinite_identity_fails_before_publication(tmp_path, monkeypatch):
    from tools import laya_experiment_assignment
    original = laya_experiment_assignment.assign
    def invalid(jobs, *args, **kwargs):
        for job in jobs:
            job['unknown_source_fact'] = float('nan')
        return original(jobs, *args, **kwargs)
    monkeypatch.setattr(laya_experiment_assignment, 'assign', invalid)
    contract = declared_contract()
    contract['assignment'] = {'method': 'sha256-rotations-v1', 'seed': 1}
    with pytest.raises(ValueError, match='finite JSON'):
        frozen_suite(tmp_path, contract=contract)
    assert not (tmp_path / 'registry').exists()


def test_assignment_checkpoint_order_survives_input_relocation_at_freeze(tmp_path, monkeypatch):
    import hashlib
    bundle = tmp_path / 'original-checkpoint'
    bundle.mkdir()
    (bundle / 'checkpoint.json').write_text('{}')
    predicate_hash = hashlib.sha256(b'# fixture source\n').hexdigest()
    monkeypatch.setattr(scheduler, 'load_checkpoint', lambda path: (
        {'checkpoint_id': 'C2', 'generation_id': 'generation-C2'}, {'predicate_sha256': predicate_hash}))
    contract = declared_contract()
    contract['assignment'] = {'method': 'sha256-rotations-v1', 'seed': 29}
    root, registry = frozen_suite(tmp_path, contract=contract, spec_updates={
        'seeds': list(range(8)), 'checkpoints': [str(bundle)]})
    plan = scheduler.read(root / 'planned-jobs.json')['jobs']
    assert len(plan) == 32
    assert all(row['bundle'] != str(bundle) for row in plan if row['origin'] == 'C2')
    atomic_json(registry / 'predecessor/job-status.json', {'jobs': [{'status': 'completed'}]})
    monkeypatch.setattr(scheduler, 'may_admit', lambda *a, **k: True)
    monkeypatch.setattr(scheduler, 'ports_free', lambda *a: True)
    assert scheduler._reserve_job(root)[2]['id'] == plan[0]['id']
    assert report(root)['experiment_contract']['state'] == 'valid_declared'


def test_cohort_port_windows_default_to_below_the_ephemeral_range(monkeypatch):
    monkeypatch.setattr(scheduler, 'ephemeral_port_range', lambda: (32768, 60999))
    with pytest.raises(ValueError, match='ephemeral'):
        scheduler.validate_port_ranges({'game_port_base': 44000, 'rcon_port_base': 44300}, 198)
    scheduler.validate_port_ranges({'game_port_base': 21000, 'rcon_port_base': 21300}, 198)
    scheduler.validate_port_ranges({'game_port_base': 44000, 'rcon_port_base': 44300}, 198, reject_ephemeral=False)


def test_new_freezes_stay_below_the_ephemeral_range_even_inside_reserved_ports(monkeypatch):
    # ip_local_reserved_ports protects cohorts frozen there before the guard; new cohorts stay below 32768.
    assert scheduler.parse_reserved_ports('40000-46999,50000\n') == [(40000, 46999), (50000, 50000)]
    assert scheduler.parse_reserved_ports('') == [] and scheduler.parse_reserved_ports('x,9-1,70000') == []
    monkeypatch.setattr(scheduler, 'ephemeral_port_range', lambda: (32768, 60999))
    monkeypatch.setattr(scheduler, 'reserved_local_ports', lambda: [(40000, 46999)])
    with pytest.raises(ValueError, match=r'ephemeral outgoing ports 32768-60999 \(/proc/sys/net/ipv4/ip_local_port_range\): '
                                         r'game_port_base, rcon_port_base; pick bases below 32768'):
        scheduler.validate_port_ranges({'game_port_base': 44000, 'rcon_port_base': 44300}, 198)
    # Frozen-cohort replay keeps its window and reports the host facts the freeze records.
    facts = scheduler.validate_port_ranges({'game_port_base': 44000, 'rcon_port_base': 44300}, 198, reject_ephemeral=False)
    assert facts == {'ephemeral_range_at_freeze': [32768, 60999], 'reserved_ports_at_freeze': [[40000, 46999]]}
    # The message follows the host's range rather than a fixed window.
    monkeypatch.setattr(scheduler, 'ephemeral_port_range', lambda: (30000, 60999))
    with pytest.raises(ValueError, match=r'30000-60999 .*rcon_port_base; pick bases below 30000'):
        scheduler.validate_port_ranges({'game_port_base': 21000, 'rcon_port_base': 29900}, 198)
    # An unreadable reservation file is recorded as unknown.
    monkeypatch.setattr(scheduler, 'reserved_local_ports', lambda: None)
    assert scheduler.validate_port_ranges({'game_port_base': 21000, 'rcon_port_base': 21300}, 4) == {
        'ephemeral_range_at_freeze': [30000, 60999], 'reserved_ports_at_freeze': None}


def test_freeze_records_host_ports_and_the_arm_scaled_size_rule(tmp_path, monkeypatch):
    assert scheduler.COHORT_SIZE_BY_ARMS == {2: 120, 3: 150, 4: 180, 5: 200}
    rule = scheduler.cohort_size_rule(3, 18)
    assert (rule['total_jobs'], rule['validation_jobs'], rule['continuation_jobs'], rule['seeds_per_arm'],
            rule['planned_stage']) == (150, 18, 132, 50, 'validation')
    assert [scheduler.cohort_size_rule(arms)['validation_jobs'] for arms in (2, 3, 4, 5)] == [18, 18, 20, 20]
    assert scheduler.cohort_size_rule(3, 132)['planned_stage'] == 'continuation'
    assert scheduler.cohort_size_rule(5, 200)['planned_stage'] == 'full'
    assert scheduler.cohort_size_rule(1, 4)['total_jobs'] is None and scheduler.cohort_size_rule(1, 4)['planned_stage'] == 'no_rule'
    monkeypatch.setattr(scheduler, 'ephemeral_port_range', lambda: (32768, 60999))
    monkeypatch.setattr(scheduler, 'reserved_local_ports', lambda: [(40000, 46999)])
    monkeypatch.delenv('LAYA_CLOSEOUT_OWNER', raising=False)
    monkeypatch.setenv('T3CODE_THREAD_ID', 'launch-owner')
    root, _ = frozen_suite(tmp_path, owner=None)
    freeze = scheduler.read(root/'freeze.json')
    assert freeze['closeout_owner'] == 't3:launch-owner'
    assert freeze['ephemeral_range_at_freeze'] == [32768, 60999]
    assert freeze['reserved_ports_at_freeze'] == [[40000, 46999]]
    # A 2-arm, 4-job smoke freeze stays legal and is labelled against the 120-job rule.
    assert freeze['cohort_size_rule'] == {**scheduler.cohort_size_rule(2), 'planned_jobs': 4, 'planned_stage': 'off_rule'}
    assert freeze['cohort_size_rule']['total_jobs'] == 120


@pytest.mark.parametrize('name', ['C7', 'c9', 'C47', 'c0'])
def test_bare_milestone_cohort_names_are_refused_before_freeze(tmp_path, name):
    with pytest.raises(ValueError, match='collides with milestone ids'):
        frozen_suite(tmp_path, spec_updates={'name': name})
    assert not (tmp_path/'registry').exists()


@pytest.mark.parametrize('name', ['laya-c7-factorial-e82c-val-20-20261126', 'main-postac-3arm-150-20261127', 'C7a', 'c7-pilot'])
def test_descriptive_cohort_names_pass_the_lint(name):
    scheduler.validate_cohort_name(name)


# A saved-world wrapper as the clean/mixed runners are: it calls the helper and forwards --mod-set.
WRAPPER_PARSE = ('import argparse\np = argparse.ArgumentParser()\np.add_argument("--mod-set")\nargs = p.parse_args()\n'
                 'def saved_world(action, *extra):\n    return ["tools/run_laya_saved_world.py", action, *extra]\n'
                 'extra = []\nif args.mod_set:\n    extra += ["--mod-set", args.mod_set]\n')
WRAPPER = WRAPPER_PARSE + 'saved_world("prepare", "--root", "world", *extra)\n'
# Registers and even builds the forward, then drops it on the helper call.
DROPPING_WRAPPER = WRAPPER_PARSE + 'saved_world("prepare", "--root", "world")\n'
# The same wrapper before --mod-set existed (b7a7638a and earlier).
OLD_WRAPPER = 'HELPER = "tools/run_laya_saved_world.py"\n'

DECLARED_HELPER = """# fixture helper
import argparse
RUNTIME_MOD_SETS = {
    "three-mod-v1": (("factorio_cursor_rl_agent", "factorio_mod"),
                     ("factorio_laya_agent", "factorio_laya_agent"),
                     ("factorio_training_lab", "factorio_training_lab")),
    "legacy-two-mod-v1": (("factorio_cursor_rl_agent", "factorio_mod"),
                          ("factorio_training_lab", "factorio_training_lab")),
}
DEFAULT_MOD_SET = "three-mod-v1"
REQUIRED_MOD_FILES = ("info.json", "control.lua")
argparse.ArgumentParser().add_argument("--mod-set")
"""


def _arm_files(helper=DECLARED_HELPER, runner=WRAPPER):
    return {'tools/run_laya_clean.py': runner, **({'tools/run_laya_saved_world.py': helper} if helper else {})}


def _mods(tmp_path, *names, empty=()):
    mods = tmp_path/'snapshot-mods'
    for name in names:
        (mods/name).mkdir(parents=True)
        if name not in empty:
            (mods/name/'info.json').write_text('{}')
            (mods/name/'control.lua').write_text('-- fixture\n')
    return {'mods_source': str(mods)}


def test_three_mod_arm_against_a_two_mod_snapshot_fails_at_freeze(tmp_path):
    # 2026-11-26 09:24 IST: laya-c7-factorial-val-20 froze a 2-mod C6 snapshot and lost all 5 arms in prepare.
    spec = _mods(tmp_path, 'factorio_cursor_rl_agent', 'factorio_training_lab')
    with pytest.raises(ValueError, match=r'missing_runtime_mod: arm candidate \(mod set three-mod-v1\) stages '
                                         r'factorio_laya_agent \(absent\).*snapshot has factorio_cursor_rl_agent, '
                                         r'factorio_training_lab'):
        frozen_suite(tmp_path, spec_updates=spec, files=_arm_files())
    freeze = scheduler.read(tmp_path/'registry/regression-test/freeze.json')
    assert freeze['state'] == 'incompatible' and 'missing_runtime_mod' in freeze['error']
    assert {j['status'] for j in scheduler.read(tmp_path/'registry/regression-test/job-status.json')['jobs']} == {'incompatible'}


def test_an_empty_mod_directory_fails_at_freeze_naming_the_missing_files(tmp_path):
    spec = _mods(tmp_path, 'factorio_cursor_rl_agent', 'factorio_laya_agent', 'factorio_training_lab',
                 empty=('factorio_training_lab',))
    with pytest.raises(ValueError, match=r'missing_runtime_mod: arm candidate \(mod set three-mod-v1\) stages '
                                         r'factorio_training_lab \(missing info.json, control.lua\)'):
        frozen_suite(tmp_path, spec_updates=spec, files=_arm_files())


def test_arm_runner_without_declared_sets_is_judged_by_what_it_stages(tmp_path):
    # Arms frozen before the declaration (b7a7638a and earlier) stage the Laya mod unconditionally.
    spec = _mods(tmp_path, 'factorio_cursor_rl_agent', 'factorio_training_lab')
    old_helper = 'for name in ("factorio_cursor_rl_agent", "factorio_laya_agent", "factorio_training_lab"): pass\n'
    with pytest.raises(ValueError, match='missing_runtime_mod: arm candidate \\(mod set implicit\\)'):
        frozen_suite(tmp_path, spec_updates=spec, files=_arm_files(old_helper, OLD_WRAPPER))
    (tmp_path/'legacy').mkdir()
    with pytest.raises(ValueError, match='unsupported_mod_set: runner tools/run_laya_clean.py does not forward --mod-set'):
        frozen_suite(tmp_path/'legacy', spec_updates={**spec, 'runtime_mod_set': 'legacy-two-mod-v1'},
                     files=_arm_files(old_helper, OLD_WRAPPER))


@pytest.mark.parametrize('case', ['wrapper_lacks_mod_set', 'helper_missing', 'runner_stages_no_world'])
def test_the_selected_runner_must_ship_the_helper_and_forward_an_explicit_mod_set(tmp_path, case):
    spec = _mods(tmp_path, 'factorio_cursor_rl_agent', 'factorio_training_lab')
    files, extra, message = {
        'wrapper_lacks_mod_set': (_arm_files(runner=OLD_WRAPPER), {'runtime_mod_set': 'legacy-two-mod-v1'},
                                  'unsupported_mod_set: runner tools/run_laya_clean.py does not forward --mod-set'),
        'helper_missing': (_arm_files(helper=None), {},
                           'missing_saved_world_helper: runner tools/run_laya_clean.py wraps tools/run_laya_saved_world.py'),
        'runner_stages_no_world': (_arm_files(runner='# fixture source\n'), {'runtime_mod_set': 'legacy-two-mod-v1'},
                                   'unsupported_mod_set: runner tools/run_laya_clean.py stages no saved world'),
    }[case]
    with pytest.raises(ValueError, match=message):
        frozen_suite(tmp_path, spec_updates={**spec, **extra}, files=files)


def test_a_wrapper_that_parses_but_drops_mod_set_is_refused(tmp_path):
    spec = _mods(tmp_path, 'factorio_cursor_rl_agent', 'factorio_training_lab')
    with pytest.raises(ValueError, match='unsupported_mod_set: runner tools/run_laya_clean.py does not forward '
                                         '--mod-set to its saved-world prepare call'):
        frozen_suite(tmp_path, spec_updates={**spec, 'runtime_mod_set': 'legacy-two-mod-v1'},
                     files=_arm_files(runner=DROPPING_WRAPPER))
    # The default mod set needs no forwarding, so the same wrapper still freezes without one.
    (tmp_path/'default').mkdir()
    spec = _mods(tmp_path/'default', 'factorio_cursor_rl_agent', 'factorio_laya_agent', 'factorio_training_lab')
    root, _ = frozen_suite(tmp_path/'default', spec_updates=spec, files=_arm_files(runner=DROPPING_WRAPPER))
    assert scheduler.read(root/'freeze.json')['state'] == 'ready'


def test_the_freeze_checks_each_arms_selected_runner_not_the_default(tmp_path):
    # The candidate runs the mixed runner without --mod-set; the default clean runner would accept it.
    spec = _mods(tmp_path, 'factorio_cursor_rl_agent', 'factorio_training_lab')
    arms = {'candidate': {'revision': 'HEAD', 'runner': 'tools/run_laya_mixed.py'}, 'reference': {'revision': 'HEAD'}}
    with pytest.raises(ValueError, match='unsupported_mod_set: runner tools/run_laya_mixed.py does not forward --mod-set'):
        frozen_suite(tmp_path, spec_updates={**spec, 'arms': arms, 'runtime_mod_set': 'legacy-two-mod-v1'},
                     files={**_arm_files(), 'tools/run_laya_mixed.py': OLD_WRAPPER})


def test_valid_three_mod_freeze_records_the_snapshot_and_each_arm_mod_set(tmp_path):
    spec = _mods(tmp_path, 'factorio_cursor_rl_agent', 'factorio_laya_agent', 'factorio_training_lab')
    root, _ = frozen_suite(tmp_path, spec_updates=spec, files=_arm_files())
    freeze = scheduler.read(root/'freeze.json')
    assert freeze['state'] == 'ready'
    assert freeze['mod_snapshot'] == ['factorio_cursor_rl_agent', 'factorio_laya_agent', 'factorio_training_lab']
    assert {a['id']: a['runtime_mods'] for a in freeze['arms']} == {arm: {'mod_set': 'three-mod-v1', 'mods': [
        'factorio_cursor_rl_agent', 'factorio_laya_agent', 'factorio_training_lab']} for arm in ('candidate', 'reference')}


def test_explicit_legacy_two_mod_freeze_is_staged_as_two_mods(tmp_path, monkeypatch):
    spec = _mods(tmp_path, 'factorio_cursor_rl_agent', 'factorio_training_lab')
    root, registry = frozen_suite(tmp_path, spec_updates={**spec, 'runtime_mod_set': 'legacy-two-mod-v1'},
                                  files=_arm_files())
    freeze = scheduler.read(root/'freeze.json')
    assert freeze['state'] == 'ready'
    assert {a['runtime_mods']['mod_set'] for a in freeze['arms']} == {'legacy-two-mod-v1'}
    atomic_json(registry/'predecessor/job-status.json', {'jobs': [{'status': 'completed'}]})
    monkeypatch.setattr(scheduler, 'may_admit', lambda *a, **k: True)
    monkeypatch.setattr(scheduler, 'ports_free', lambda *a: True)
    monkeypatch.setattr(scheduler, 'verify_engine', lambda *a: None)
    monkeypatch.setattr(scheduler, 'scoped_stop', lambda *a, **k: None)
    seen = []
    def fake_exec(cmd, **kwargs):
        seen.append(cmd)
        return type('Done', (), {'returncode': 0})()
    assert scheduler.run_one(root, executor=fake_exec) == 'completed'
    prepare = seen[0]
    assert prepare[prepare.index('--mod-set') + 1] == 'legacy-two-mod-v1'
    assert '--mod-set' not in seen[1]
    # An undeclared set is refused at freeze, not at prepare.
    (tmp_path/'bad').mkdir()
    with pytest.raises(ValueError, match='unsupported_mod_set: four-mod is not declared'):
        frozen_suite(tmp_path/'bad', spec_updates={**spec, 'runtime_mod_set': 'four-mod'}, files=_arm_files())


@pytest.mark.fast
def test_may_admit_caches_unchanged_status_files_and_invalidates_on_change(tmp_path, monkeypatch):
    registry = tmp_path / 'registry'
    now = EPOCH
    atomic_json(registry / '_host-scheduler-gate/job-status.json', {'updated': now, 'controller': {'slots': 2}})
    archived = registry / 'archived/job-status.json'
    active = registry / 'active/job-status.json'
    atomic_json(archived, {'jobs': [{'id': 'done', 'status': 'completed'}]})
    atomic_json(active, {'jobs': [{'id': 'r1', 'status': 'running', 'admission_reserved': True}]})

    scheduler._OCCUPANCY_CACHE.clear()
    reads = []
    real_read = scheduler.read
    def spy(path):
        reads.append(Path(path))
        return real_read(path)
    monkeypatch.setattr(scheduler, 'read', spy)

    assert scheduler.may_admit(registry, now, available_gb=10.0) is True
    assert reads.count(archived) == 1 and reads.count(active) == 1
    reads.clear()
    # Second call reuses cached occupancy for unchanged status files.
    assert scheduler.may_admit(registry, now, available_gb=10.0) is True
    assert archived not in reads and active not in reads
    # Atomic update to active invalidates only active and blocks admission at cap.
    atomic_json(active, {'jobs': [
        {'id': 'r1', 'status': 'running', 'admission_reserved': True},
        {'id': 'r2', 'status': 'preparing', 'admission_reserved': True},
    ]})
    assert scheduler.may_admit(registry, now, available_gb=10.0) is False
    assert archived not in reads and reads.count(active) == 1


def test_runtime_settings_forward_update_threads_and_python_nice_and_reject_invalid(tmp_path, monkeypatch):
    for sub in ('bad', 'bad2', 'ok'):
        (tmp_path / sub).mkdir()
    with pytest.raises(ValueError, match='update_threads'):
        frozen_suite(tmp_path / 'bad', spec_updates={'runtime': {'update_threads': 0}})
    with pytest.raises(ValueError, match='unsupported keys'):
        frozen_suite(tmp_path / 'bad2', spec_updates={'runtime': {'bogus': 1}})

    root, registry = frozen_suite(tmp_path / 'ok', spec_updates={
        'runtime': {'update_threads': 1, 'python_nice': 5},
    })
    atomic_json(registry / 'predecessor/job-status.json', {'jobs': [{'status': 'completed'}]})
    monkeypatch.setattr(scheduler, 'may_admit', lambda *a, **k: True)
    monkeypatch.setattr(scheduler, 'ports_free', lambda *a: True)
    monkeypatch.setattr(scheduler, 'verify_engine', lambda *a: None)
    monkeypatch.setattr(scheduler, 'scoped_stop', lambda *a, **k: None)
    seen = []
    def fake_exec(cmd, **kwargs):
        seen.append(cmd)
        return type('Done', (), {'returncode': 0})()
    assert scheduler.run_one(root, executor=fake_exec) == 'completed'
    assert '--update-threads' in seen[0] and seen[0][seen[0].index('--update-threads') + 1] == '1'
    assert seen[1][:3] == ['nice', '-n', '5']
    job = scheduler.read(root / 'job-status.json')['jobs'][0]
    assert job['attempts'][0]['runtime'] == {'update_threads': 1, 'python_nice': 5}


def test_a_cohort_frozen_in_the_ephemeral_range_still_starts(tmp_path, monkeypatch):
    # The guard applies when freezing; ackit-198 (44000/44300, frozen before it) must keep running.
    monkeypatch.setattr(scheduler, 'ephemeral_port_range', lambda: (32768, 60999))
    monkeypatch.setattr(scheduler, 'recover', lambda root: None)
    atomic_json(tmp_path/'regression.json', {'game_port_base': 44000, 'rcon_port_base': 44300})
    atomic_json(tmp_path/'job-status.json', {'jobs': [{'status': 'queued'}] * 198})
    class Reached(Exception):
        pass
    def stop(*_args, **_kwargs):
        raise Reached
    monkeypatch.setattr(scheduler, 'cohort_workers', stop)
    with pytest.raises(Reached):
        scheduler.run_campaign(tmp_path)


@pytest.mark.fast
def test_a_wound_up_predecessor_releases_its_successor(tmp_path, monkeypatch):
    # 2026-11-26: scaleup-200c's 9 never-started rows (cancelled_before_start, no world) held the factorial back.
    registry = tmp_path/'registry'
    old = registry/'old'
    world = tmp_path/'world'
    atomic_json(world/'manifest.json', {'game_port': 1, 'rcon_port': 1})
    done = {'id': 'a', 'status': 'completed', 'cleanup_completed': True, 'world': str(world)}
    skipped = {'id': 'b', 'status': 'cancelled_before_start'}
    atomic_json(old/'freeze.json', {'planned_jobs': 2})
    atomic_json(old/'planned-jobs.json', {'jobs': [{'id': 'a'}, {'id': 'b'}]})
    atomic_json(old/'job-status.json', {'jobs': [done, skipped]})
    monkeypatch.setattr(scheduler.subprocess, 'check_output', lambda *a, **k: 'inactive\n')
    monkeypatch.setattr(scheduler, 'ports_free', lambda game, rcon: True)
    assert scheduler.predecessors_done(registry, ['old'])
    # A started job still needs its cleanup receipt and its world checked.
    atomic_json(old/'job-status.json', {'jobs': [done, {**skipped, 'world': str(world)}]})
    assert not scheduler.predecessors_done(registry, ['old'])


def test_declared_control_subset_keeps_all_treatment_seeds_and_balances_pairs(tmp_path, monkeypatch):
    from tools.laya_experiment_assignment import assign

    contract = declared_contract()
    assignment = contract['assignment'] = dict(method='sha256-control-subset-v1', seed=41,
                                               control='reference', control_seeds=list(range(0, 30, 3)))
    root, registry = frozen_suite(tmp_path, contract=contract, spec_updates={'seeds': list(range(30))})
    jobs = scheduler.read(root/'planned-jobs.json')['jobs']
    assert len(jobs) == 40 and report(root)['planned'] == 40
    assert sorted(j['seed'] for j in jobs if j['arm'] == 'candidate') == list(range(30))
    pairs = [j for j in jobs if j['seed'] % 3 == 0]
    assert len(pairs) == 20 and sum(j['arm'] == 'reference' for j in pairs[::2]) == 5
    assert all(a['seed'] == b['seed'] and a['arm'] != b['arm'] for a, b in zip(pairs[::2], pairs[1::2]))
    contract_arms = ['candidate', 'reference']
    assert assign(jobs[::-1], contract_arms, assignment, mixed=False) == jobs
    with pytest.raises(ValueError, match='complete matched'):
        assign([j for j in jobs if j != pairs[0]], contract_arms, assignment, mixed=False)
    atomic_json(registry/'predecessor/job-status.json', {'jobs': [{'status': 'completed'}]})
    monkeypatch.setattr(scheduler, 'may_admit', lambda *a, **kw: True)
    monkeypatch.setattr(scheduler, 'ports_free', lambda *a: True)
    assert scheduler._reserve_job(root)[2]['id'] == jobs[0]['id']


@pytest.mark.parametrize('control,seeds', [('reference', []), ('reference', [True]), ('reference', [1, 1]),
                                           ('reference', [3]), ('reference', [1, 2]), ('candidate', [1])])
def test_control_subset_rejects_ambiguous_or_unmatched_declarations(tmp_path, control, seeds):
    contract = declared_contract()
    contract['assignment'] = dict(method='sha256-control-subset-v1', seed=41, control=control, control_seeds=seeds)
    with pytest.raises(ValueError, match='control subset'):
        frozen_suite(tmp_path, contract=contract)
    assert not (tmp_path/'registry').exists()


def test_freeze_requires_owner_before_creating_registry(tmp_path, monkeypatch):
    monkeypatch.delenv('T3CODE_THREAD_ID', raising=False)
    monkeypatch.delenv('LAYA_CLOSEOUT_OWNER', raising=False)
    with pytest.raises(ValueError, match='responsible thread'):
        frozen_suite(tmp_path, owner=None)
    assert not (tmp_path/'registry').exists()


def test_control_subset_rotates_full_and_treatment_only_blocks_separately(tmp_path):
    from collections import Counter
    from itertools import groupby
    from tools.laya_experiment_assignment import assign

    arms = ['reference', 'a1', 'a2', 'a3']
    contract = declared_contract()
    contract['arms']['treatment'] = arms[1:]
    assignment = contract['assignment'] = dict(method='sha256-control-subset-v1', seed=41,
                                               control='reference', control_seeds=list(range(0, 20, 2)))
    root, _ = frozen_suite(tmp_path, arms=arms, contract=contract, spec_updates={'seeds': list(range(20))})
    jobs = scheduler.read(root/'planned-jobs.json')['jobs']
    assert report(root)['planned'] == 70
    assert assign(jobs[::-1], arms, assignment, mixed=False) == jobs
    blocks = {k: [j['arm'] for j in rows] for k, rows in groupby(jobs, lambda j: j['seed'])}
    assert set(blocks) == set(range(20))
    for parity, expected in enumerate([arms, arms[1:]]):
        subset = [block for seed, block in blocks.items() if seed % 2 == parity]
        assert all(sorted(block) == sorted(expected) for block in subset)
        for position in zip(*subset):
            counts = Counter(position)
            assert set(counts) == set(expected) and max(counts.values()) - min(counts.values()) <= 1
    with pytest.raises(ValueError, match='complete matched'):
        assign([j for j in jobs if not (j['seed'] == 1 and j['arm'] == 'a2')], arms, assignment, mixed=False)
