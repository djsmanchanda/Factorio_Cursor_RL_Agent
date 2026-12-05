# Path: tests/test_laya_wall_bounded_runner.py | Purpose: Exercise CLI tick and wall limits through offline saved-world and exact recovery boundaries.
from __future__ import annotations

import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools import laya_regression_scheduler as scheduler, run_laya_clean, run_laya_mixed
from tools.checkpoint_catalog import atomic_json
from training import laya_ops, laya_ops_checkpoint as checkpoint
from training.laya_saved_world import file_hash
from tests.test_laya_regression_scheduler import declared_contract, frozen_suite


pytestmark = pytest.mark.ops
CUTOFF = "2099-01-01T00:00:00+00:00"
TICK_CAP = 720_000
TICK_STEP = 240_000


class OfflineWorld:
    """An observation per operation with rising crafts on an owned finite batch."""

    def __init__(self, root, speed, clock):
        self.root, self.speed, self.clock = root, speed, clock
        self.manifest = json.loads((root / "manifest.json").read_text())
        initial = json.loads((root / "initial-state.json").read_text())
        self.tick = initial["tick"]
        self.crafts = (self.tick - 1000) // TICK_STEP
        self.bridge = SimpleNamespace(command=lambda _: "paused")
        self.extra_recipes = ()
        self.live_starts = 0
        self.closed = False

    def advance(self, _):
        self.clock.now += 1
        self.tick += TICK_STEP
        self.crafts += 1

    def query(self):
        return {"tick": self.tick, "production": {"iron-gear-wheel": self.crafts}, "consumption": {},
                "machines": [], "networks": {}, "ports": [], "resources": [], "recipes": {}}

    def checkpoint(self):
        self.clock.now += 0.25
        save = self.root / "saved.zip"
        atomic_json(save, self.query())
        return {"save": save, "facts": self.query(), "ancestor_source_sha256": self.manifest["source_sha256"]}

    def go_live(self):
        self.live_starts += 1

    def close(self):
        self.closed = True


class OfflineSession:
    def __init__(self, world, episode_id):
        self.world = world
        self.episode_id = episode_id or "offline-episode"
        self.reference_point = (0, 0)

    def run(self, operation, **params):
        self.world.advance(0)
        return {"ok": True, "operation": operation, "params": params}

    def active_batch_crafts(self):
        return {("owned-batch",): self.world.crafts}

    def close(self):
        pass


@pytest.fixture
def offline_entrypoints(tmp_path, monkeypatch):
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(time, "monotonic", lambda: clock.now)
    worlds = {}
    source = tmp_path / "source.zip"
    atomic_json(source, {"tick": 1000})

    def prepare(action, root, *argv):
        assert action == "prepare"
        clock.now += 0.5
        chosen = Path(argv[argv.index("--source-save") + 1])
        atomic_json(root / "manifest.json", {"game_port": 12345, "rcon_port": 12346, "source_sha256": file_hash(chosen),
                                           "mod_hashes": {}})
        atomic_json(root / "initial-state.json", json.loads(chosen.read_text()))
        return "offline world prepared"

    def open_world(root, speed):
        worlds[root] = OfflineWorld(root, speed, clock)
        return worlds[root]

    for runner in (run_laya_clean, run_laya_mixed):
        monkeypatch.setattr(runner, "owned_root", lambda path: path)
        monkeypatch.setattr(runner, "LiveWorld", open_world)
        monkeypatch.setattr(runner, "SOURCE_SAVE", source)
        monkeypatch.setattr(runner, "RUN_INDEX", tmp_path / "run-index.jsonl")
        monkeypatch.setattr(runner, "record_laya_run", lambda _: {"outcome": "offline", "highest_milestone": "C0"})
        monkeypatch.setattr(runner, "saved_world", prepare)
    monkeypatch.setattr(laya_ops, "DeterministicSession",
                        lambda root, logical_episode_id, **_: OfflineSession(worlds[root], logical_episode_id))
    monkeypatch.setattr(checkpoint, "ROOT", tmp_path)
    monkeypatch.setattr(checkpoint, "owned_root", lambda path: path)
    monkeypatch.setattr(checkpoint, "verify_instance", lambda root: {})
    monkeypatch.setattr(checkpoint, "_engine", lambda root: "offline-engine")
    monkeypatch.setattr(checkpoint, "source_hashes", lambda: {"runtime": "offline-test"})
    monkeypatch.setattr(checkpoint, "catalog_hashes", lambda _: {})
    return clock, source, worlds


def invocation(root, *extra):
    return ["run", "--root", str(root), "--actions", "deterministic", "--no-helper", *extra]


def journal_rows(root):
    return [json.loads(row) for row in (root / "evidence/clean-decisions.jsonl").read_text().splitlines()]


@pytest.mark.parametrize("runner", [run_laya_clean, run_laya_mixed], ids=["clean", "mixed"])
def test_progressing_cli_runs_past_old_cap_and_stops_at_wall(tmp_path, offline_entrypoints, capsys, runner):
    _, source, worlds = offline_entrypoints
    results = {}
    for arm, limits in {
        "capped": ["--max-game-ticks", str(TICK_CAP)],
        "wall-only": ["--max-wall-seconds", "5", "--campaign-deadline", CUTOFF],
    }.items():
        root = tmp_path / arm
        assert runner.main(["prepare", "--root", str(root), "--source-save", str(source)]) == 0
        assert runner.main(invocation(root, *limits)) == 0
        summary = journal_rows(root)[-1]
        manifest = json.loads((root / "manifest.json").read_text())
        index = json.loads((tmp_path / "run-index.jsonl").read_text().splitlines()[-1])
        results[arm] = summary
        assert worlds[root].closed and not (root / "laya-runner.pid.json").exists()
        assert summary["progress_guard"]["last_reset"]["reasons"] == ["owned_batch"]
        assert summary["progress_guard"]["observed_tick"] == worlds[root].tick
        assert summary["failures"] == 0 and summary["cumulative_wall_seconds"] == summary["decisions"]
        if arm == "wall-only":
            expected = {"max_game_ticks": None, "max_wall_seconds": 5, "campaign_deadline": CUTOFF}
            assert manifest["run_budget"] == summary["run_budget"] == expected
            assert index["window"] == {"until_phase": None, **expected}
        else:
            assert "run_budget" not in manifest
            assert index["window"]["max_game_ticks"] == TICK_CAP
    capped, wall_only = results.values()
    assert (capped["decisions"], capped["stop"], capped["stop_classification"]) == (3, "window_timeout", "tick_timeout")
    assert (wall_only["decisions"], wall_only["stop"], wall_only["stop_classification"]) == (5, "wall_budget", "wall_timeout")
    assert capped["progress_guard"]["observed_tick"] == 721_000
    assert wall_only["progress_guard"]["observed_tick"] == 1_201_000
    capsys.readouterr()
    print(f"{runner.__name__}: 3 decisions through tick 721000 (tick_timeout); "
          "5 decisions through tick 1201000 (wall_timeout at 5s); owned batch progressed in both")


def test_normal_cli_exact_capture_and_resume_keep_wall_allowance(tmp_path, offline_entrypoints, capsys, monkeypatch):
    clock, source, worlds = offline_entrypoints
    root, bundles, resumed = (tmp_path / "data" / part for part in ("run", "bundles", "resumed"))
    assert run_laya_clean.main(["prepare", "--root", str(root), "--source-save", str(source)]) == 0
    # Simulate a controlled stop after four decisions, past the previous tick cap.
    signal_handlers = {}
    monkeypatch.setattr(run_laya_clean.signal, "signal", lambda sig, handler: signal_handlers.update({sig: handler}))
    normal_advance = OfflineWorld.advance

    def stop_after_four(world, ticks):
        normal_advance(world, ticks)
        if world.root == root and world.crafts == 4:
            signal_handlers[run_laya_clean.signal.SIGTERM]()

    monkeypatch.setattr(OfflineWorld, "advance", stop_after_four)
    assert run_laya_clean.main(invocation(root, "--ops-checkpoint-dir", str(bundles), "--max-wall-seconds", "8",
                                          "--campaign-deadline", CUTOFF)) == 0
    prefix = journal_rows(root)[-1]
    assert prefix["stop"] == "stopped" and prefix["decisions"] == 4
    bundle = bundles / "tick-961000-decision-4"
    meta, controller = checkpoint.load_bundle(bundle)
    assert meta["tick"] == 961_000 and controller["settings"]["max_game_ticks"] is None
    assert meta["run_budget"] == prefix["run_budget"]
    assert meta["cumulative_active_wall_seconds"] == 5
    assert meta["capture_seconds"] == 0.25

    recover = ["--ops-resume-bundle", str(bundle)]
    assert run_laya_clean.main(["prepare", "--root", str(resumed), *recover]) == 0
    cli = invocation(resumed, *recover)
    for override in (["--max-game-ticks", str(TICK_CAP)], ["--max-wall-seconds", "9"],
                     ["--campaign-deadline", "2099-01-02T00:00:00Z"]):
        with pytest.raises(SystemExit, match="2"):
            run_laya_clean.main(cli + override)
    assert resumed not in worlds
    clock.now += 20  # Paused host downtime counts against the absolute cutoff only.
    assert run_laya_clean.main(cli) == 0
    rows = journal_rows(resumed)
    summary = rows[-1]
    assert summary["run_id"] == prefix["run_id"] == controller["run_id"]
    assert summary["run_budget"] == prefix["run_budget"]
    assert next(row for row in rows if row["event"] == "ops_recovery")["cumulative_wall_seconds"] == 5.5
    assert (summary["decisions"], summary["stop"], summary["cumulative_wall_seconds"]) == (7, "wall_budget", 8.5)
    assert worlds[resumed].tick == 1_681_000 and worlds[resumed].closed
    name = "evidence/clean-decisions.jsonl.components.json"
    assert (resumed / name).read_bytes() == (bundle / "context" / name).read_bytes()
    assert Path(summary["runtime_components"]["path"]) != resumed / name
    assert Path(summary["runtime_components"]["path"]).is_file()
    assert checkpoint.load_bundle(bundle) == (meta, controller)
    capsys.readouterr()
    print("exact recovery: generation at tick 961000, 5s captured + 0.5s preparation; "
          "resumed at decision 4 with 2.5s left and stopped at cumulative 8.5s at the next decision boundary")


def test_mixed_cli_can_hit_campaign_cutoff_before_active_wall(tmp_path, offline_entrypoints, capsys):
    _, source, worlds = offline_entrypoints
    root = tmp_path / "deadline"
    assert run_laya_mixed.main(["prepare", "--root", str(root), "--source-save", str(source)]) == 0
    cutoff = datetime.fromtimestamp(time.time() + 2.5, timezone.utc).isoformat()
    assert run_laya_mixed.main(invocation(root, "--max-wall-seconds", "20", "--campaign-deadline", cutoff)) == 0
    summary = journal_rows(root)[-1]
    assert (summary["decisions"], summary["stop"], summary["cumulative_wall_seconds"]) == (3, "wall_budget", 3)
    assert worlds[root].closed
    capsys.readouterr()
    print("mixed CLI: absolute cutoff at 2.5s stopped before the 20s active allowance")


@pytest.mark.parametrize("runner", [run_laya_clean, run_laya_mixed], ids=["clean", "mixed"])
def test_invalid_wall_only_contract_refused_before_world_open(tmp_path, offline_entrypoints, capsys, runner):
    root = tmp_path / "unopened"
    invalid = [
        ["--campaign-deadline", CUTOFF],
        ["--campaign-deadline", CUTOFF, "--max-wall-seconds", "nan"],
        ["--campaign-deadline", CUTOFF, "--max-wall-seconds", "inf"],
        ["--campaign-deadline", CUTOFF, "--max-wall-seconds", "0"],
        ["--campaign-deadline", "2099-01-01T00:00:00", "--max-wall-seconds", "5"],
        ["--campaign-deadline", "2001-01-01T00:00:00Z", "--max-wall-seconds", "5"],
        ["--max-game-ticks", "-1"],
        ["--max-game-ticks", "0"],
    ]
    variant = tmp_path / "variant.json"
    atomic_json(variant, {"variant_id": "explicit-null", "version": "1.0.0", "settings": {"max_game_ticks": None}})
    invalid.append(["--variant", str(variant), "--max-wall-seconds", "5"])
    for flags in invalid:
        with pytest.raises(SystemExit, match="2"):
            runner.main(invocation(root, *flags))
    assert root not in offline_entrypoints[-1]
    assert not root.exists()
    assert capsys.readouterr().err.count("error:") == len(invalid)


WALL_RUNNER = """
import argparse
import json
import os
from pathlib import Path
import socket
import time

p = argparse.ArgumentParser()
p.add_argument('action')
p.add_argument('--root', type=Path, required=True)
p.add_argument('--max-wall-seconds', type=float)
p.add_argument('--campaign-deadline')
args, _ = p.parse_known_args()
if args.action == 'run':
    manifest = json.loads((args.root / 'manifest.json').read_text())
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as game, socket.socket() as rcon:
        game.bind(('127.0.0.1', manifest['game_port']))
        rcon.bind(('127.0.0.1', manifest['rcon_port']))
        rcon.listen()
        (args.root / 'started').write_text(str(os.getpid()))
        time.sleep(60)
"""


def test_wall_only_spec_and_declared_window_freeze_and_reach_terminal_result(tmp_path, monkeypatch):
    contract = declared_contract()
    contract['window']['game_ticks'] = None
    root, registry = frozen_suite(tmp_path, contract=contract, spec_updates={'max_game_ticks': None},
                                  files={scheduler.DEFAULT_RUNNER: WALL_RUNNER})
    spec = scheduler.read(root/'regression.json')
    budget = {'max_game_ticks': None, 'max_wall_seconds': 60, 'campaign_deadline': spec['until']}
    assert spec['max_game_ticks'] is None
    assert scheduler.read(root/'freeze.json')['run_budget'] == budget
    assert scheduler.read(root/'experiment-contract.json')['contract']['window']['game_ticks'] is None
    atomic_json(registry/'predecessor/job-status.json', {'jobs': [{'status': 'completed'}]})
    monkeypatch.setattr(scheduler, 'may_admit', lambda *a, **kw: True)
    monkeypatch.setattr(scheduler, 'ports_free', lambda *a: True)
    monkeypatch.setattr(scheduler, 'verify_engine', lambda *a: None)

    def cooperative_exit(command, **kwargs):
        if command[2] == 'run':
            assert '--max-game-ticks' not in command
            assert command[command.index('--max-wall-seconds') + 1] == '60'
            assert command[command.index('--campaign-deadline') + 1] == spec['until']
            world = Path(command[command.index('--root') + 1])
            journal = world/'evidence/clean-decisions.jsonl'
            journal.parent.mkdir(parents=True)
            journal.write_text(json.dumps({'event': 'summary', 'stop': 'wall_budget',
                                           'stop_classification': 'wall_timeout', 'run_budget': budget}) + '\n')
        return subprocess.CompletedProcess(command, 0)

    assert scheduler.run_one(root, executor=cooperative_exit) == 'timeout'
    job = scheduler.read(root/'job-status.json')['jobs'][0]
    assert job['run_budget'] == job['observed_run_budget'] == job['attempts'][0]['run_budget'] == budget
    assert job['runner_stop'] == job['termination_cause'] == 'wall_budget'
    assert job['stop_classification'] == 'wall_timeout' and job['cleanup_completed']
    assert not job['admission_reserved']
    freeze = scheduler.read(root/'freeze.json')
    atomic_json(root/'freeze.json', {**freeze, 'run_budget': {**budget, 'max_wall_seconds': 600}})
    with pytest.raises(ValueError, match='Frozen wall-only run budget'):
        scheduler._reserve_job(root)


@pytest.mark.loopback
@pytest.mark.parametrize('limiting_bound', ['trial', 'campaign'])
def test_wall_only_outer_timeout_reaps_runner_and_releases_listeners(tmp_path, monkeypatch, limiting_bound):
    from datetime import datetime
    import socket

    trial_seconds = 1 if limiting_bound == 'trial' else 60
    root, registry = frozen_suite(tmp_path, spec_updates={'max_game_ticks': None, 'trial_wall_seconds': trial_seconds,
                                                        'dynamic_ports': True},
                                  files={scheduler.DEFAULT_RUNNER: WALL_RUNNER})
    atomic_json(registry/'predecessor/job-status.json', {'jobs': [{'status': 'completed'}]})
    monkeypatch.setattr(scheduler, 'may_admit', lambda *a, **kw: True)
    monkeypatch.setattr(scheduler, 'verify_engine', lambda *a: None)
    timeouts = []

    def prepare_then_execute(command, **kwargs):
        timeouts.append(kwargs['timeout'])
        if command[2] == 'prepare':
            world = Path(command[command.index('--root') + 1])
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as game, socket.socket() as rcon:
                game.bind(('127.0.0.1', 0))
                rcon.bind(('127.0.0.1', 0))
                atomic_json(world/'manifest.json', {'game_port': game.getsockname()[1], 'rcon_port': rcon.getsockname()[1]})
            time.sleep(.05)
            return subprocess.CompletedProcess(command, 0)
        return subprocess.run(command, **kwargs)

    if limiting_bound == 'trial':
        outcome = scheduler.run_one(root, executor=prepare_then_execute)
    else:
        spec, freeze, admitted = scheduler._reserve_job(root)
        cutoff = datetime.fromisoformat(spec['until']).timestamp()
        monkeypatch.setattr(scheduler.time, 'time', lambda: cutoff - 1)
        outcome = scheduler._execute_job(root, prepare_then_execute, spec, freeze, admitted)
    assert outcome == 'timeout'
    assert 0 < timeouts[1] < timeouts[0] <= 1
    job = scheduler.read(root/'job-status.json')['jobs'][0]
    runner_pid = int((Path(job['world'])/'started').read_text())
    assert not Path(f'/proc/{runner_pid}').exists()
    assert scheduler.ports_free(job['game_port'], job['rcon_port'])
    assert job['cleanup_completed'] is True and job['admission_reserved'] is False
    assert job['runner_stop'] is None and job['stop_classification'] == 'wall_timeout'
    assert job['attempts'][0]['invocations'][-1]['outcome'] == {'kind': 'timeout'}
    print(f'scheduler: 1s {limiting_bound} bound killed and reaped subprocess, released UDP/TCP and admission')


@pytest.mark.parametrize(('updates', 'reason'), [
    ({'max_game_ticks': False}, 'max_game_ticks'),
    ({'max_game_ticks': 1.5}, 'max_game_ticks'),
    ({'max_game_ticks': '720000'}, 'max_game_ticks'),
    ({'trial_wall_seconds': True}, 'trial_wall_seconds'),
    ({'trial_wall_seconds': float('inf')}, 'trial_wall_seconds'),
    ({'trial_wall_seconds': float('nan')}, 'trial_wall_seconds'),
    ({'until': '2099-01-01T00:00:00'}, 'campaign deadline'),
    ({'until': '2001-01-01T00:00:00Z'}, 'campaign deadline'),
    ({'trial_wall_seconds': 1e100}, 'full trial wall window'),
    ({'runner': 'other.py'}, 'clean or mixed'),
])
def test_malformed_wall_only_spec_fails_before_freeze(tmp_path, updates, reason):
    with pytest.raises(ValueError, match=reason):
        frozen_suite(tmp_path, spec_updates={'max_game_ticks': None, **updates})
    assert not (tmp_path/'registry').exists()


def test_wall_only_freeze_refuses_legacy_runner_and_capped_variant(tmp_path):
    legacy = tmp_path/'legacy'
    legacy.mkdir()
    with pytest.raises(ValueError, match='lacks wall-only budget support'):
        frozen_suite(legacy, spec_updates={'max_game_ticks': None})
    variant = 'docs/rl/laya_variants/capped.json'
    candidate = tmp_path/'capped'
    candidate.mkdir()
    with pytest.raises(ValueError, match='supplies a tick cap'):
        frozen_suite(candidate, spec_updates={'max_game_ticks': None,
            'arms': {'candidate': {'revision': 'HEAD', 'variant': variant}, 'reference': {'revision': 'HEAD'}}},
            files={scheduler.DEFAULT_RUNNER: WALL_RUNNER, variant: '{"settings":{"max_game_ticks":720000}}'})
