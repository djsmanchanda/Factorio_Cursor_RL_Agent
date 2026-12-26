# Path: tests/support/laya_campaign.py | Purpose: Build disposable frozen cohorts and record scheduler dispatches.

import subprocess
import sys
from concurrent.futures import Future, wait

from tools import laya_regression_scheduler as scheduler
from tools.checkpoint_catalog import atomic_json
from tests.support.clock import ManualClock


class InlineExecutor:
    """Complete each fake worker before the next batch poll."""

    def __init__(self, max_workers):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def submit(self, fn, *args):
        future = Future()
        try:
            future.set_result(fn(*args))
        except Exception as error:
            future.set_exception(error)
        return future


def drive_campaign_polls(monkeypatch, ready):
    """Advance admissions until the test's release condition, then await worker events."""
    clock = ManualClock()

    def poll(active, *, timeout, return_when):
        if not active or not ready(active):
            clock.sleep(timeout)
            assert clock.monotonic() < 1_000, "scripted campaign made no progress"
            return set(), active
        done, pending = wait(active, timeout=10, return_when=return_when)
        assert done, "released workers did not complete"
        return done, pending

    monkeypatch.setattr(scheduler, "time", clock)
    monkeypatch.setattr(scheduler, "wait", poll)
    return clock


def frozen_suite(tmp_path, arms=('candidate', 'reference'), contract=None, spec_updates=None, files=None, *, owner='t3:test'):
    repo = tmp_path/'repo'
    repo.mkdir()
    sources = {name: '# fixture source\n' for name in ('training/laya_restart_checkpoint.py','training/laya_restart_state.py',
               'orchestrator/checkpoint_milestones.py','tools/run_laya_clean.py')}
    for name, text in {**sources, **(files or {})}.items():
        file=repo/name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
    (repo/'.gitignore').write_text('data/\n')
    subprocess.run(['git','init','-q',str(repo)],check=True)
    subprocess.run(['git','add','.'],cwd=repo,check=True)
    subprocess.run(['git','-c','user.name=Fixture','-c','user.email=fixture@example.invalid',
                    'commit','-qm','fixture'],cwd=repo,check=True)
    source = tmp_path/'source.zip'
    source.write_bytes(b'fixture source')
    mods = tmp_path/'mods'
    mods.mkdir()
    (mods/'mod-list.json').write_text('{"mods":[]}')
    spec = {'name':'regression-test','arms':{arm:{'revision':'HEAD'} for arm in arms},
        'seeds':[1,2], 'max_game_ticks':1000,'trial_wall_seconds':60,'until':'2099-01-01T00:00:00+00:00',
        'source_save':str(source),'mods_source':str(mods),'python':sys.executable,
        'factorio_binary':sys.executable, 'after':['predecessor'], 'game_port_base':29100,'rcon_port_base':29200}
    if contract is not None:
        spec['experiment_contract'] = contract
    spec.update(spec_updates or {})
    registry = tmp_path/'registry'
    root = scheduler.enqueue(repo,registry,spec,owner=owner)
    return root, registry

def dispatched_run_command(root, registry, monkeypatch):
    atomic_json(registry/'predecessor/job-status.json', {'jobs':[{'status':'completed'}]})
    monkeypatch.setattr(scheduler,'may_admit',lambda *a,**kw: True)
    monkeypatch.setattr(scheduler,'ports_free',lambda *a: True)
    monkeypatch.setattr(scheduler,'verify_engine',lambda *a: None)
    calls=[]
    def record(command, **kwargs):
        calls.append(command)
        if command[2] == 'run':
            raise subprocess.CalledProcessError(7,command)
        return subprocess.CompletedProcess(command, 0)
    scheduler.run_one(root, executor=record)
    return calls[-1]

def declared_contract():
    return {'version': 1, 'hypothesis': 'Treatment improves completion', 'factor': 'policy weight',
            'arms': {'control': 'reference', 'treatment': ['candidate']}, 'action_path': 'deterministic',
            'eligible_start': 'all full-origin starts', 'endpoint': 'C1 completion', 'predicate_version': 'c1-v1',
            'window': {'game_ticks': 1000, 'wall_seconds': 60}, 'sampling_unit': 'job',
            'sampling_rule': 'each planned seed and arm', 'missing_outcome_rule': 'retain_all_planned_jobs',
            'adoption_rule': 'docs/rl/laya_variants/README.md'}
