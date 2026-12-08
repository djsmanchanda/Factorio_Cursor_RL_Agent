# Path: tests/test_laya_regression_helper_sampling.py | Purpose: Verify reproducible cohort helper sampling and scoped dispatch.
from pathlib import Path
from subprocess import CompletedProcess

import pytest

from tests.test_laya_regression_scheduler import frozen_suite
from tools import laya_regression_scheduler as scheduler
from tools.checkpoint_catalog import atomic_json
from tools.laya_checkpoint_regression import report
from tools.laya_helper_agent import CAMPAIGN_ROOT_ENV


def test_default_cohort_samples_two_of_twelve_and_dispatches_all_jobs(tmp_path, monkeypatch):
    root, registry = frozen_suite(tmp_path, spec_updates={'seeds': list(range(1, 7))},
                                  files={'tools/laya_helper_agent.py': f'CAMPAIGN_ROOT_ENV = {CAMPAIGN_ROOT_ENV!r}\n'})
    spec = scheduler.read(root / 'regression.json')
    job_plan = scheduler.read(root / 'planned-jobs.json')['jobs']
    freeze = scheduler.read(root / 'freeze.json')
    expected = ['C0-reference-s5', 'C0-candidate-s2']
    assert spec['helper_sample_rate'] == 0.20
    assert freeze['helper_sampled_jobs'] == expected
    assert scheduler._sample_helper_jobs(spec['name'], job_plan[::-1], spec['helper_sample_rate']) == expected

    atomic_json(registry / 'predecessor/job-status.json', {'jobs': [{'status': 'completed'}]})
    monkeypatch.setattr(scheduler, 'may_admit', lambda *_: True)
    monkeypatch.setattr(scheduler, 'ports_free', lambda *_: True)
    monkeypatch.setattr(scheduler, 'verify_engine', lambda *_: None)
    monkeypatch.setattr(scheduler, 'scoped_stop', lambda *_: None)
    monkeypatch.setenv(CAMPAIGN_ROOT_ENV, str(tmp_path / 'other-campaign'))
    runs = {}

    def execute(command, *, env, **kwargs):
        helper_root = env.get(CAMPAIGN_ROOT_ENV)
        if command[2] == 'run':
            job_id = Path(command[command.index('--root') + 1]).name
            runs[job_id] = ('--no-helper' in command, helper_root)
        else:
            assert helper_root is None
        return CompletedProcess(command, 0)

    for _ in job_plan:
        scheduler._publish(root, lambda status: status.update(last_admit=0))
        assert scheduler.run_one(root, executor=execute) == 'completed'

    jobs = scheduler.read(root / 'job-status.json')['jobs']
    assert len(runs) == report(root)['planned'] == 12
    for job in jobs:
        job_id = job['id']
        no_helper, helper_root = runs[job_id]
        attempt = job['attempts'][0]
        if job_id in expected:
            assert not no_helper
            assert helper_root == attempt['helper_root'] == str(root / 'laya_helper_runs' / job_id / attempt['id'])
        else:
            assert no_helper
            assert helper_root is None


def test_legacy_helper_requires_explicit_opt_out(tmp_path):
    files = {'tools/laya_helper_agent.py': '# The legacy launcher uses unscoped paths.\n'}
    with pytest.raises(ValueError, match='lacks campaign-owned helper output support'):
        frozen_suite(tmp_path, files=files)
    compatible_root = tmp_path / 'disabled'
    compatible_root.mkdir()
    root, _ = frozen_suite(compatible_root, spec_updates={'helper_sample_rate': 0}, files=files)
    assert scheduler.read(root / 'freeze.json')['helper_sampled_jobs'] == []
