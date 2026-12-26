# Path: tests/test_laya_backfill.py | Purpose: Verify independent cohort handoffs against the shared admission gate.
import pytest

from tests.support.clock import ManualClock
from tests.support.laya_campaign import frozen_suite
from tools import laya_regression_scheduler as scheduler
from tools.checkpoint_catalog import atomic_json
from tools.laya_checkpoint_regression import handoff_ready

pytestmark = pytest.mark.ops


def previous(registry):
    old = registry/'old'
    planned = [dict(id=str(i), arm='a') for i in range(62)]
    atomic_json(old/'regression.json', dict(name='old', dynamic_ports=True))
    atomic_json(old/'freeze.json', dict(state='ready', planned_jobs=62, spec_sha256=scheduler.sha(old/'regression.json')))
    atomic_json(old/'planned-jobs.json', dict(jobs=planned))
    jobs = [dict(j, status='completed' if i < 57 else 'running', world=str(old/j['id']),
                 cleanup_completed=i < 57, admission_reserved=i >= 57) for i, j in enumerate(planned)]
    atomic_json(old/'job-status.json', dict(name='old', jobs=jobs))
    return old, jobs


def test_backfill_only_unused_slots_then_replenish_after_cleanup(tmp_path, monkeypatch):
    root, registry = frozen_suite(tmp_path, spec_updates=dict(
        after=[], backfill_after=['old'], dynamic_ports=True, seeds=list(range(20))))
    old, jobs = previous(registry)
    clock = ManualClock()
    monkeypatch.setattr(scheduler, 'time', clock)
    monkeypatch.setattr(scheduler.subprocess, 'check_output', lambda *a, **kw: 'active')
    admit = scheduler.may_admit
    monkeypatch.setattr(scheduler, 'may_admit', lambda reg, now: admit(reg, now, available_gb=12))
    gate = registry/'_host-scheduler-gate/job-status.json'
    assert handoff_ready(root, old)
    assert not scheduler.predecessors_done(registry, ['old'])
    assert scheduler._reserve_job(root) == 'waiting_for_host_budget'
    atomic_json(gate, dict(controller=dict(slots=11), updated=clock.time()))
    original = scheduler.sha(root/'regression.json')
    for _ in range(6):
        _, _, job = scheduler._reserve_job(root)
        assert job['backfill_running'] == {'old': 5}
        assert job['admission_reserved'] and job['status'] == 'preparing'
        if _ == 0:
            assert scheduler._reserve_job(root) == 'waiting_for_admission_interval'
        clock.sleep(10)
    assert scheduler._reserve_job(root) == 'waiting_for_host_budget'
    assert not handoff_ready(root, old)
    jobs[-1].update(status='completed')
    atomic_json(old/'job-status.json', dict(name='old', jobs=jobs))
    assert scheduler._reserve_job(root) == 'waiting_for_backfill'
    jobs[-1].update(admission_reserved=False, cleanup_completed=True)
    atomic_json(old/'job-status.json', dict(name='old', jobs=jobs))
    _, _, job = scheduler._reserve_job(root)
    assert job['backfill_running'] == {'old': 4}
    assert scheduler._reserve_job(root) == 'waiting_for_host_budget'
    rows = scheduler.read(root/'job-status.json')['jobs']
    assert len(rows) == 40 and sum(j['status'] == 'queued' for j in rows) == 33
    assert scheduler.sha(root/'regression.json') == original


def test_hold_on_unknown_queued_unreleased_or_inactive_then_accept_clean(tmp_path, monkeypatch):
    root, registry = frozen_suite(tmp_path, spec_updates=dict(after=[], backfill_after=['old'], dynamic_ports=True))
    assert scheduler._reserve_job(root) == 'waiting_for_backfill'
    old, jobs = previous(registry)
    monkeypatch.setattr(scheduler.subprocess, 'check_output', lambda *a, **kw: 'active')
    for update in [dict(status='queued', admission_reserved=False), dict(status='preparing'),
                   dict(admission_reserved=False), dict(id='0'), dict(arm='other'), dict(world=None),
                   dict(status='failed', admission_reserved=False, cleanup_completed=False)]:
        atomic_json(old/'job-status.json', dict(name='old', jobs=jobs[:-1] + [dict(jobs[-1], **update)]))
        assert scheduler._reserve_job(root) == 'waiting_for_backfill'
    atomic_json(old/'job-status.json', dict(name='old', jobs=jobs))
    assert handoff_ready(root, old)
    monkeypatch.setattr(scheduler.subprocess, 'check_output', lambda *a, **kw: 'inactive')
    assert scheduler._reserve_job(root) == 'waiting_for_backfill'
    for job in jobs:
        job.update(status='completed', admission_reserved=False, cleanup_completed=True)
    atomic_json(old/'job-status.json', dict(name='old', jobs=jobs))
    assert handoff_ready(root, old)
    assert scheduler._reserve_job(root) == 'waiting_for_host_budget'
    atomic_json(old/'regression.json', {'name': 'changed'})
    assert scheduler._reserve_job(root) == 'waiting_for_backfill'


def test_hard_dependencies_and_port_conflicts_remain_strict(tmp_path, monkeypatch):
    root, registry = frozen_suite(tmp_path, spec_updates=dict(after=['old'], dynamic_ports=True))
    old, jobs = previous(registry)
    monkeypatch.setattr(scheduler.subprocess, 'check_output', lambda *a, **kw: 'active')
    assert not handoff_ready(root, old)
    assert scheduler._reserve_job(root) == 'waiting_for_predecessors'
    fixed = dict(game_port_base=20200, rcon_port_base=20800)
    atomic_json(old/'regression.json', fixed)
    with pytest.raises(ValueError, match='overlaps old'):
        scheduler.validate_port_ranges(dict(fixed, after=[], backfill_after=['old']), 40, registry)


@pytest.mark.parametrize('names', ['old', ['../bad'], ['old', 'old'], ['regression-test'], ['predecessor']])
def test_invalid_backfill_declarations_rejected_before_freeze(tmp_path, names):
    with pytest.raises(ValueError, match='backfill_after|Invalid suite'):
        frozen_suite(tmp_path, spec_updates=dict(backfill_after=names))
    assert not (tmp_path/'registry/regression-test').exists()


def test_predecessor_changes_before_host_lock(tmp_path, monkeypatch):
    root, registry = frozen_suite(tmp_path, spec_updates=dict(after=[], backfill_after=['old'], dynamic_ports=True))
    old, jobs = previous(registry)
    monkeypatch.setattr(scheduler.subprocess, 'check_output', lambda *a, **kw: 'active')
    publish = scheduler._publish

    def raced(*args, **kwargs):
        jobs[-1].update(status='queued', admission_reserved=False)
        atomic_json(old/'job-status.json', dict(name='old', jobs=jobs))
        return publish(*args, **kwargs)

    monkeypatch.setattr(scheduler, '_publish', raced)
    assert scheduler._reserve_job(root) == 'waiting_for_backfill'
    assert not any(j['admission_reserved'] for j in scheduler.read(root/'job-status.json')['jobs'])


def test_hard_validation_still_blocks_independent_handoff_and_deadline_is_enforced(tmp_path, monkeypatch):
    from datetime import datetime

    root, registry = frozen_suite(tmp_path, spec_updates=dict(backfill_after=['old'], dynamic_ports=True))
    old, jobs = previous(registry)
    monkeypatch.setattr(scheduler.subprocess, 'check_output', lambda *a, **kw: 'active')
    assert scheduler._reserve_job(root) == 'waiting_for_predecessors'
    atomic_json(registry/'predecessor/job-status.json', dict(jobs=[dict(status='completed')]))
    assert scheduler._reserve_job(root) == 'waiting_for_host_budget'
    jobs[-1].update(status='preparing')
    atomic_json(old/'job-status.json', dict(name='old', jobs=jobs))
    assert scheduler._reserve_job(root) == 'waiting_for_backfill'
    spec = scheduler.read(root/'regression.json')
    cutoff = datetime.fromisoformat(spec['until']).timestamp() - spec['trial_wall_seconds']
    monkeypatch.setattr(scheduler, 'time', ManualClock(wall=cutoff + 1))
    assert scheduler._reserve_job(root) == 'deadline'
    rows = scheduler.read(root/'job-status.json')['jobs']
    assert all(row['termination_cause'] == 'campaign_deadline_unstarted' for row in rows)
