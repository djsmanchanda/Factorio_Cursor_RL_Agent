# Path: tools/laya_regression_scheduler.py | Purpose: Durable, host-admitted full and checkpoint restart regression jobs.
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
from functools import lru_cache
import copy
import hashlib
import json
import os
from pathlib import Path
import socket
import shutil
import signal
import subprocess
import sys
import time
import uuid
import re
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED

from tools.checkpoint_catalog import atomic_json
from tools import laya_status_journal, runner_process, laya_experiment_contract, laya_coordinator_health
from tools import laya_manipulation_check
from tools import laya_restart_launch
from tools.deterministic_fleet_runtime import create_detached_checkout
from training.laya_restart_checkpoint import load as load_checkpoint
from training.laya_mission_contract import (campaign_cutoff, frozen_capability, mission_settings,
                                            positive_wall_seconds, validate_tick_limit)
from training.laya_policy_artifact import model_pin, read_artifact
from training import laya_milestone_report
from training.laya_operation_outcome import read_records, summarize_records, planned_job_accounting

# 2026-10-30 latest user directives (supersede the same-day 3-day scale
# request): mixed cohorts are 120-150 jobs — the cohort owner picks the exact
# count — and the temporary -25% concurrency cut is discarded, so per-cohort
# workers go back to the pre-cut nominal 30 (the batch config C43-C46c ran
# with; host admission still gates at the ~20-23 slot plateau those cohorts
# actually reached). C47's frozen 200-job/15-worker plan is untouched and
# runs to completion; these bounds apply to the queued successor and later.
MIN_MIXED_JOBS = 120
MAX_MIXED_JOBS = 150
MAX_MIXED_WORKERS = 30
MAX_MEASUREMENT_ARMS = 9  # A control and a balanced half of four two-way tweaks.
# cancelled_before_start is written by close-out/refreeze paths; without it a
# successor's after= gate treats a closed cohort as still running.
TERMINAL = {"completed", "failed", "timeout", "cancelled", "cancelled_before_start",
            "infrastructure_failure", "incompatible"}
#: strict_current is a convenience copy of the journal; only the last row is
#: needed for strict_current_at_end and strict_reached is already computed.
#: Keeping every row made one cohort's job-status.json 55 MB.
STRICT_CURRENT_KEEP = 20
# Live game speed is frozen per cohort. New cohorts default to 6x (360 UPS)
# following owner directive 2026-12-08 after RCON packet coalescing (fe7fd335)
# restored proportional decision cadence; historical 2x cohorts retain their
# frozen field, and legacy roots without the field keep the runner's 1x default.
DEFAULT_GAME_SPEED = 6.0
LEGACY_GAME_SPEED = 1.0
DEFAULT_HELPER_SAMPLE_RATE = 0.20
HELPER_ROOT_ENV = 'LAYA_HELPER_ROOT'
ACTION_PATH = 'deterministic'
#: Full-cohort size by arm count, validation set included (user directive
#: 2026-11-26, restated 2026-11-27): the single source for cohort sizing. Every
#: freeze records its rule; smaller smoke, pilot and stage freezes stay legal.
COHORT_SIZE_BY_ARMS = {2: 120, 3: 150, 4: 180, 5: 200}
#: The validation stage is about one 18-slot host wave, rounded up to whole
#: seeds per arm (3 arms: 18 validation + 132 continuation).
VALIDATION_WAVE_JOBS = 18
#: Bare milestone ids (C0-C9, C47 ...) are not cohort names.
BARE_MILESTONE_NAME = re.compile(r'C\d+', re.IGNORECASE)
#: Each frozen arm declares the runtime mods it stages here (RUNTIME_MOD_SETS).
SAVED_WORLD_RUNNER = 'tools/run_laya_saved_world.py'


def cohort_size_rule(arms, planned_jobs=None):
    """Arm-scaled cohort size and its validation/continuation split; None fields when no rule covers ``arms``."""
    total = COHORT_SIZE_BY_ARMS.get(arms)
    validation = -(-VALIDATION_WAVE_JOBS // arms) * arms if total else None
    rule = {'version': 1, 'source': 'user directive 2026-11-27', 'arms': arms, 'total_jobs': total,
            'validation_jobs': validation, 'continuation_jobs': total - validation if total else None,
            'seeds_per_arm': total // arms if total else None}
    if planned_jobs is not None:
        stages = {total: 'full', validation: 'validation', rule['continuation_jobs']: 'continuation'} if total else {}
        rule.update(planned_jobs=planned_jobs, planned_stage=stages.get(planned_jobs, 'off_rule' if total else 'no_rule'))
    return rule


def validate_cohort_name(name):
    if not isinstance(name, str) or not name or Path(name).name != name or name.startswith(('.', '_')):
        raise ValueError('Invalid suite name')
    if BARE_MILESTONE_NAME.fullmatch(name):
        raise ValueError(f'Cohort name {name!r} collides with milestone ids; use a descriptive name '
                         f'such as laya-{name.lower()}-<design>-<jobs>-<YYYYMMDD>')


def _sample_helper_jobs(name, jobs, rate):
    def rank(job_id):
        return hashlib.sha256(f'{name}\0{job_id}'.encode('utf-8')).digest(), job_id

    count = int(len(jobs) * rate + 0.5)
    return sorted((job['id'] for job in jobs), key=rank)[:count]


def _mod_set(spec, arm):
    """Explicit runtime mod set for an arm (arm overrides cohort); None keeps the runner default."""
    return ((spec.get('arms') or {}).get(arm) or {}).get('runtime_mod_set') or spec.get('runtime_mod_set')


#: What the server manager requires in each staged mod, for arms that predate REQUIRED_MOD_FILES.
LEGACY_REQUIRED_MOD_FILES = ('info.json', 'control.lua')
DEFAULT_RUNNER = 'tools/run_laya_clean.py'
WALL_BOUNDED_RUNNERS = {DEFAULT_RUNNER, 'tools/run_laya_mixed.py'}


def _wall_only_budget(spec):
    return {'max_game_ticks': None, 'max_wall_seconds': spec['trial_wall_seconds'],
            'campaign_deadline': spec['until']}
INFERENCE_ARTIFACT_PIN_VERSION = 1


def _module_literals(text, names):
    """Top-level literal assignments from Python source, without importing it."""
    import ast
    values = {}
    for node in ast.parse(text).body:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        for target in targets:
            if isinstance(target, ast.Name) and target.id in names and node.value:
                values[target.id] = ast.literal_eval(node.value)
    return values


def _declares_option(text, option):
    """True when the source registers ``option`` with an argparse add_argument call."""
    import ast
    return any(isinstance(node, ast.Call) and getattr(node.func, 'attr', None) == 'add_argument'
               and any(isinstance(arg, ast.Constant) and arg.value == option for arg in node.args)
               for node in ast.walk(ast.parse(text)))


def _forwards_mod_set(text):
    """True when a wrapper registers --mod-set and its saved-world ``prepare`` call carries it.

    The contract, read statically: a list pairing "--mod-set" with ``<args>.mod_set`` reaches a
    call whose arguments include "prepare", inline or through a variable the call unpacks, as
    tools/run_laya_clean.py and tools/run_laya_mixed.py do. Parsing the flag and then dropping it fails.
    """
    import ast
    if not _declares_option(text, '--mod-set'):
        return False
    tree = ast.parse(text)
    def forwards(node):
        return any(isinstance(item, (ast.List, ast.Tuple)) and any(
            isinstance(a, ast.Constant) and a.value == '--mod-set'
            and isinstance(b, ast.Attribute) and b.attr == 'mod_set' for a, b in zip(item.elts, item.elts[1:]))
            for item in ast.walk(node))
    carriers = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AugAssign)) and forwards(node.value):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            carriers.update(t.id for t in targets if isinstance(t, ast.Name))
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and any(isinstance(a, ast.Constant) and a.value == 'prepare' for a in node.args)):
            continue
        if any(forwards(arg) or (isinstance(arg, ast.Starred) and isinstance(arg.value, ast.Name)
                                 and arg.value.id in carriers) for arg in node.args):
            return True
    return False


def arm_runtime_mods(code, mod_set=None, runner=DEFAULT_RUNNER):
    """(mod set, mod names, required files) the arm's selected runner stages, read by AST without importing.

    A runner that wraps the saved-world helper must ship it in the frozen arm; an explicit mod set
    also requires the runner to forward --mod-set. A runner that stages no saved world needs no mods.
    """
    code = Path(code)
    runner_path = code / runner
    runner_text = runner_path.read_text(encoding='utf-8') if runner_path.is_file() else ''
    if Path(SAVED_WORLD_RUNNER).name not in runner_text:
        if mod_set:
            raise ValueError(f'unsupported_mod_set: runner {runner} stages no saved world, so it cannot select {mod_set}')
        return None, [], ()
    path = code / SAVED_WORLD_RUNNER
    if not path.is_file():
        raise ValueError(f'missing_saved_world_helper: runner {runner} wraps {SAVED_WORLD_RUNNER}, '
                         'which the frozen arm does not contain')
    if mod_set and not _forwards_mod_set(runner_text):
        raise ValueError(f'unsupported_mod_set: runner {runner} does not forward --mod-set to its saved-world prepare '
                         f'call, so it cannot select {mod_set}')
    text = path.read_text(encoding='utf-8')
    values = _module_literals(text, {'RUNTIME_MOD_SETS', 'DEFAULT_MOD_SET', 'REQUIRED_MOD_FILES'})
    files = tuple(values.get('REQUIRED_MOD_FILES', LEGACY_REQUIRED_MOD_FILES))
    declared = values.get('RUNTIME_MOD_SETS')
    if declared is None:
        # Arms frozen before mod sets were declared stage a fixed list: three mods once the Laya mod exists.
        if mod_set:
            raise ValueError(f'unsupported_mod_set: {SAVED_WORLD_RUNNER} predates declared mod sets; cannot select {mod_set}')
        names = ['factorio_cursor_rl_agent', 'factorio_training_lab']
        if 'factorio_laya_agent' in text:
            names.insert(1, 'factorio_laya_agent')
        return 'implicit', names, files
    if mod_set and not _declares_option(text, '--mod-set'):
        raise ValueError(f'unsupported_mod_set: {SAVED_WORLD_RUNNER} does not accept --mod-set')
    selected = mod_set or values.get('DEFAULT_MOD_SET')
    if selected not in declared:
        raise ValueError(f'unsupported_mod_set: {selected} is not declared by the arm ({", ".join(sorted(declared))})')
    return selected, [name for name, _folder in declared[selected]], files


def validate_mod_snapshot(mods_dir, required, *, files=LEGACY_REQUIRED_MOD_FILES, arm=None, mod_set=None):
    """Fail the freeze when the frozen mod snapshot lacks a runtime mod the arm stages, or a file it needs."""
    mods_dir = Path(mods_dir)
    available = sorted(p.name for p in mods_dir.iterdir() if p.is_dir()) if mods_dir.is_dir() else []
    gaps = []
    for name in required:
        if name not in available:
            gaps.append(f'{name} (absent)')
            continue
        missing = [file for file in files if not (mods_dir / name / file).is_file()]
        if missing:
            gaps.append(f'{name} (missing {", ".join(missing)})')
    if gaps:
        raise ValueError(f'missing_runtime_mod: arm {arm} (mod set {mod_set}) stages {"; ".join(gaps)} '
                         f'from {mods_dir}; snapshot has {", ".join(available) or "no mods"}. '
                         'Freeze a snapshot with every runtime mod, or declare runtime_mod_set legacy-two-mod-v1 '
                         'for a factory captured before the Laya mod')
    return available


def sha(path):
    result = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(chunk)
    return result.hexdigest()


def read(path):
    return json.loads(Path(path).read_text())


@contextmanager
def lock(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open('a') as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        yield


def tracked_hash(code):
    names = subprocess.check_output(['git', 'ls-files', '-z'], cwd=code).decode().split('\0')
    names += subprocess.check_output(['git','ls-files','--others','--exclude-standard','-z'],cwd=code).decode().split('\0')
    result = hashlib.sha256()
    for name in sorted(set(filter(None, names))):
        path = code / name
        if path.is_symlink() or not path.is_file():
            raise ValueError('Frozen source must contain regular tracked files')
        result.update(name.encode() + b'\0' + sha(path).encode() + b'\n')
    return result.hexdigest()


def tree_hash(root):
    result = hashlib.sha256()
    for path in sorted(root.rglob('*')):
        if path.is_symlink():
            raise ValueError('Frozen mod input cannot contain symlinks')
        if path.is_file():
            result.update(path.relative_to(root).as_posix().encode()+b'\0'+sha(path).encode())
    return result.hexdigest()


_OCCUPANCY_CACHE: dict[Path, tuple[tuple[int, int, int, int], int]] = {}
_OCCUPANCY_CACHE_LIMIT = 512
_PROJECTION_SYNCED: dict[Path, tuple[tuple[int, int, int, int], tuple[int, int, int, int] | None]] = {}
_RUNTIME_KEYS = frozenset({'update_threads', 'cpu_affinity', 'nice', 'python_nice', 'python_trace'})


def _file_sig(path: Path) -> tuple[int, int, int, int] | None:
    try:
        st = path.stat()
        return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
    except OSError:
        return None


def _validate_runtime(runtime, label='runtime'):
    if runtime is None:
        return {}
    if not isinstance(runtime, dict):
        raise ValueError(f'{label} must be a mapping')
    unknown = set(runtime) - _RUNTIME_KEYS
    if unknown:
        raise ValueError(f'{label} has unsupported keys: {", ".join(sorted(unknown))}')
    threads = runtime.get('update_threads')
    if threads is not None and (type(threads) is not int or not 1 <= threads <= 64):
        raise ValueError(f'{label}.update_threads must be an integer in 1..64')
    affinity = runtime.get('cpu_affinity')
    if affinity is not None and (not isinstance(affinity, str) or not affinity.strip()):
        raise ValueError(f'{label}.cpu_affinity must be a nonempty string')
    for field in ('nice', 'python_nice'):
        val = runtime.get(field)
        if val is not None and (type(val) is not int or not 0 <= val <= 19):
            raise ValueError(f'{label}.{field} must be an integer in 0..19')
    if 'python_trace' in runtime and type(runtime['python_trace']) is not bool:
        raise ValueError(f'{label}.python_trace must be a boolean')
    return dict(runtime)


def _runtime_settings(spec, arm):
    merged = _validate_runtime(spec.get('runtime'), 'runtime')
    arm_cfg = (spec.get('arms') or {}).get(arm) or {}
    merged.update(_validate_runtime(arm_cfg.get('runtime'), f'arms.{arm}.runtime'))
    return merged


def _cohort_occupied(path: Path) -> int:
    sig = _file_sig(path)
    if sig is None:
        return 0
    cached = _OCCUPANCY_CACHE.get(path)
    if cached is not None and cached[0] == sig:
        return cached[1]
    data = read(path)
    jobs = data if isinstance(data, list) else data.get('jobs', [])
    count = sum(bool(j.get('admission_reserved')) or j.get('status') in {'preparing', 'running'}
                for j in jobs if isinstance(j, dict))
    if len(_OCCUPANCY_CACHE) >= _OCCUPANCY_CACHE_LIMIT:
        _OCCUPANCY_CACHE.clear()
    _OCCUPANCY_CACHE[path] = (sig, count)
    return count


def may_admit(registry, now, *, available_gb=None):
    """Caller must hold the same admission lock as the frozen cohort runners."""
    try:
        gate = read(registry / '_host-scheduler-gate/job-status.json')
        cap = gate['controller']['slots']
        if type(cap) is not int or cap < 0 or not 0 <= now - gate['updated'] <= 180:
            return False
        occupied = 0
        for path in registry.glob('*/job-status.json'):
            if path.parent.name.startswith('_host-scheduler'):
                continue
            occupied += _cohort_occupied(path)
        if available_gb is None:
            for line in Path('/proc/meminfo').read_text().splitlines():
                if line.startswith('MemAvailable:'):
                    available_gb = int(line.split()[1]) / 1048576
        return occupied < cap and available_gb is not None and available_gb >= 4.5
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _never_started(job):
    """A job closed out before admission (wind-up or refreeze) never had a world to clean up."""
    if job.get('world') or job.get('attempts') or job.get('preparation_started') is not None:
        return False
    return job.get('status') == 'cancelled_before_start' or (
        job.get('status') == 'cancelled' and job.get('termination_cause') in {
            'campaign_deadline_unstarted', laya_manipulation_check.FAILED_CAUSE,
        }
    )


def _dynamic_job_ports(cohort, job):
    if cohort.get('dynamic_ports') is True:
        return job.get('game_port'), job.get('rcon_port')
    return None


def _verified_dynamic_ports(manifest, observed):
    bound = manifest['game_port'], manifest['rcon_port']
    requested = manifest.get('requested_game_port'), manifest.get('requested_rcon_port')
    return (bound == observed
            and all(type(port) is int and 1 <= port <= 65535 for port in (*bound, *observed))
            and all(type(port) is int and port == 0 for port in requested))


def _handoff_signature(root):
    return tuple(_file_sig(root / name) for name in
                 ('freeze.json', 'regression.json', 'planned-jobs.json', 'job-status.json'))


@lru_cache(maxsize=16)
def _handoff_snapshot(root, signature):
    """Cache only small facts, keyed by the atomic files, never unit liveness."""
    if None in signature:
        return None
    freeze = read(root/'freeze.json')
    spec = read(root/'regression.json')
    status = read(root/'job-status.json')
    if (freeze['state'] != 'ready' or freeze['spec_sha256'] != sha(root/'regression.json')
            or spec['name'] != root.name or status['name'] != root.name):
        return None
    planned = read(root/'planned-jobs.json')['jobs']
    jobs = status['jobs']
    if (not jobs or len(jobs) != freeze['planned_jobs'] or len({j['id'] for j in jobs}) != len(jobs)
            or [(j['id'], j['arm']) for j in jobs] != [(j['id'], j['arm']) for j in planned]):
        return None
    laya_experiment_contract.verify(root, spec, freeze, status, action_path=ACTION_PATH)
    running = 0
    for job in jobs:
        if (job['status'] == 'running' and job.get('admission_reserved') is True
                and job.get('world') and not job.get('cleanup_completed')):
            running += 1
        elif (job['status'] not in TERMINAL or job.get('admission_reserved') is not False
              or not (job.get('cleanup_completed') is True or _never_started(job))):
            return None
    return freeze.get('unit', root.name + '.service'), running


def backfill_ready(predecessor):
    """Return the observed file versions and remaining load, or None while blocked."""
    try:
        signature = _handoff_signature(predecessor)
        facts = _handoff_snapshot(predecessor, signature)
        if facts is None:
            return None
        unit, running = facts
        if running:
            state = subprocess.check_output(
                ['systemctl', '--user', 'show', unit, '-p', 'ActiveState', '--value'], text=True, timeout=5)
            if state.strip() != 'active':
                return None
        if _handoff_signature(predecessor) == signature:
            return signature, running
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
        pass
    return None


def predecessors_done(registry, names):
    for name in names:
        try:
            data = read(registry / name / 'job-status.json')
            jobs = data['jobs']
            if not jobs or any(j.get('status') not in TERMINAL or j.get('admission_reserved') for j in jobs):
                return False
            freeze_path = registry / name / 'freeze.json'
            if freeze_path.exists():
                freeze = read(freeze_path)
                plan = read(registry/name/'planned-jobs.json')['jobs']
                if (len(jobs) != freeze['planned_jobs'] or len({j['id'] for j in jobs}) != len(jobs)
                        or {j['id'] for j in jobs} != {j['id'] for j in plan}
                        or not all(j.get('cleanup_completed') or _never_started(j) for j in jobs)):
                    return False
                unit = freeze.get('unit', name+'.service')
                active = subprocess.check_output(['systemctl','--user','show',unit,'-p','ActiveState','--value'],text=True).strip()
                if active not in {'inactive','failed'}:
                    return False
                configs = set()
                for job in jobs:
                    if _never_started(job):
                        continue  # a wound-up cohort's unstarted rows own no world, ports or process
                    world = Path(job['world'])
                    configs.add(str(world/'server/config.ini').encode())
                    manifest = read(world/'manifest.json')
                    ports = manifest['game_port'], manifest['rcon_port']
                    # Dynamic sockets can belong to another world after scoped cleanup.
                    observed = _dynamic_job_ports(freeze, job)
                    if observed not in (None, (0, 0)):
                        if not _verified_dynamic_ports(manifest, observed):
                            return False
                    elif not ports_free(*ports):
                        return False
                for proc in Path('/proc').glob('[0-9]*'):
                    try:
                        if configs.intersection((proc/'cmdline').read_bytes().split(b'\0')):
                            return False
                    except OSError:
                        continue
        except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError):
            return False
    return True


def _milestone_versions(path):
    """Predicate version per checkpoint from an arm's MilestoneDefinition calls (AST, no import)."""
    import ast
    versions = {}
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if (isinstance(node, ast.Call) and getattr(node.func, "id", "") == "MilestoneDefinition"
                and len(node.args) >= 3):
            try:
                versions[ast.literal_eval(node.args[0])] = ast.literal_eval(node.args[2])
            except Exception:
                continue
    return versions


def _variant_for_arm(code, variant):
    if not variant:
        return {}
    path = (code / variant).resolve()
    if not path.is_relative_to(code.resolve()) or not path.is_file():
        raise ValueError('Variant must be tracked inside the frozen arm')
    return read(path)


def _calibration_controls(spec, identity, variant, check):
    policy = dict(variant.get('policy', {}))
    policy.pop('model_path', None)
    policy.pop('model_sha256', None)
    runtime = _runtime_settings(spec, identity['id'])
    return {
        'code': identity['code_sha256'],
        'runner': identity['runner'],
        'interface': identity['common_interface'],
        'mission': (identity['effective_mission'], identity['mission_capability']),
        'runtime mods': identity['runtime_mods'],
        'policy': policy,
        'model SHA-256': identity.get('inference_artifact', {}).get('sha256'),
        'catalog': (variant.get('catalog'), variant.get('catalog_patch') or {}),
        'variant settings': variant.get('settings', {}),
        'game speed': float(variant.get('runtime', {}).get('speed', spec['game_speed'])),
        'host runtime': (runtime.get('update_threads'), runtime.get('cpu_affinity'),
                         runtime.get('nice') or 0, runtime.get('python_nice') or 0,
                         runtime.get('python_trace', False)),
        'manipulation check': check,
    }


def _model_path_for_arm(arm):
    return Path('inputs/policies') / arm / 'policy_model.json'


def _freeze_model(repo, code, root, arm, runner, pin):
    path, digest = pin
    if not _declares_option((code / runner).read_text(), '--frozen-model'):
        raise ValueError(f'Frozen runner for {arm} lacks inference artifact pinning')
    path = path.expanduser()
    source = code / path
    if not source.is_file():
        source = Path(repo) / path
    artifact = read_artifact(source, digest)
    relative = _model_path_for_arm(arm)
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('xb') as output:
        output.write(artifact.data)
    return {'path': relative.as_posix(), 'sha256': artifact.sha256}


def _frozen_model_args(root, code, freeze, identity, variant):
    version = freeze.get('inference_artifact_pin_version')
    artifact = identity.get('inference_artifact')
    if version is None:
        if artifact is not None:
            raise ValueError('Frozen inference artifact pin version is missing')
        return []  # Historical freezes use their original runner and variant path.
    if version != INFERENCE_ARTIFACT_PIN_VERSION:
        raise ValueError('Unsupported inference artifact pin version')
    pin = model_pin(_variant_for_arm(code, variant).get('policy', {}))
    if pin is None and artifact is None:
        return []
    relative = _model_path_for_arm(identity['id'])
    if pin is None or artifact != {'path': relative.as_posix(), 'sha256': pin[1]}:
        raise ValueError('Frozen inference artifact binding differs from variant')
    model = root.resolve() / relative
    if model.resolve() != model:
        raise ValueError('Frozen inference artifact path contains a symlink')
    read_artifact(model, pin[1])
    return ['--frozen-model', str(model)]


def enqueue(repo, registry, spec, *, owner=None):
    """Freeze immutable Git arms and every planned job before any dispatch."""
    if 'experiment_contract' in spec:
        laya_experiment_contract.validate(spec['experiment_contract'], spec, action_path=ACTION_PATH)
    name = spec['name']
    validate_cohort_name(name)
    for arm in spec.get('arms', {}):
        mission_settings(spec, arm, new=True)
        if _mod_set(spec, arm) is not None and not isinstance(_mod_set(spec, arm), str):
            raise ValueError('runtime_mod_set must be a mod set name')
    setup = spec.get('purpose') == 'disposable_source_setup'
    mixed = spec.get('design') == 'mixed-start-v1'
    assignment = spec.get('experiment_contract', {}).get('assignment')
    full_strict_target = spec.get('full_strict_target')
    if full_strict_target is not None:
        from orchestrator.checkpoint_milestones import MILESTONE_IDS

        if mixed or not spec.get('include_full', True) or full_strict_target not in MILESTONE_IDS[1:]:
            raise ValueError('full_strict_target requires an explicit full-origin milestone')
    # Full-origin/checkpoint cohorts may run a control plus several one-factor
    # variants on the same seeds, as the batch cohorts did (owner 2026-11-06);
    # the mixed-start A/A design stays two arms.
    arm_counts = {1} if setup else {2} if mixed else set(range(2, MAX_MEASUREMENT_ARMS+1))
    if len(spec['arms']) not in arm_counts or any(not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*', arm) for arm in spec['arms']):
        raise ValueError(f'Safe arm labels and one setup arm, two mixed-start arms or 2-{MAX_MEASUREMENT_ARMS} measurement arms required')
    if (not spec['seeds'] or any(type(s) is not int or s < 0 for s in spec['seeds'])
            or len(set(spec['seeds'])) != len(spec['seeds'])):
        raise ValueError('Distinct nonnegative seeds required')
    if 'max_game_ticks' not in spec:
        raise ValueError('max_game_ticks must be supplied as a positive integer or explicit null')
    ticks = spec['max_game_ticks']
    validate_tick_limit(ticks)
    if not positive_wall_seconds(spec.get('trial_wall_seconds')):
        raise ValueError('trial_wall_seconds must be finite and positive')
    if ticks is None and any((config.get('runner') or spec.get('runner', DEFAULT_RUNNER)) not in WALL_BOUNDED_RUNNERS
                             for config in spec['arms'].values()):
        raise ValueError('Wall-bounded runs without a tick cap require the clean or mixed Laya runner')
    if spec.get('max_workers') is not None and (
            type(spec['max_workers']) is not int or not 1 <= spec['max_workers'] <= MAX_MIXED_WORKERS):
        raise ValueError(f'max_workers must be an integer in 1..{MAX_MIXED_WORKERS}')
    speed = spec.setdefault('game_speed', DEFAULT_GAME_SPEED)
    if type(speed) not in (int, float) or not .25 <= speed <= 8:
        raise ValueError('Game speed must be 0.25..8')
    helper_rate = spec.setdefault('helper_sample_rate', DEFAULT_HELPER_SAMPLE_RATE)
    if type(helper_rate) not in (int, float) or not 0 <= helper_rate <= 1:
        raise ValueError('helper_sample_rate must be a number in 0..1')
    _validate_runtime(spec.get('runtime'), 'runtime')
    for _arm, _config in (spec.get('arms') or {}).items():
        if isinstance(_config, dict):
            _validate_runtime(_config.get('runtime'), f'arms.{_arm}.runtime')
        _target = (_config or {}).get('research_target')
        if _target is not None and (
                not isinstance(_target, str)
                or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,127}', _target)):
            raise ValueError('Per-arm research target must be a bounded technology name')
    if spec.get('research_target') is not None and (
            not isinstance(spec['research_target'], str) or
            not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,127}', spec['research_target'])):
        raise ValueError('Research target must be a bounded technology name')
    if spec.get('validate_reload_only') and (spec.get('include_full', True) or not setup):
        raise ValueError('Reload-only validation is an explicit checkpoint setup job')
    selection = spec.get('capture_checkpoints')
    if selection is not None and (not setup or not spec.get('checkpoint_catalog') or
            not isinstance(selection, list) or not selection or
            any(not isinstance(value, str) or value not in {f'C{i}' for i in range(1, 7)} for value in selection) or
            len(set(selection)) != len(selection)):
        raise ValueError('Capture selection requires distinct C1-C6 setup checkpoints and a catalog')
    cutoff = (campaign_cutoff(spec.get('until')) if ticks is None else datetime.fromisoformat(spec['until']).timestamp())
    now = time.time()
    if cutoff <= now:
        raise ValueError('A future campaign deadline is required')
    if ticks is None and now + spec['trial_wall_seconds'] > cutoff:
        raise ValueError('Campaign deadline must leave a full trial wall window')
    backfill = spec.get('backfill_after', [])
    if not isinstance(backfill, list):
        raise ValueError('backfill_after must list independent cohort names')
    for predecessor in backfill:
        validate_cohort_name(predecessor)
        if predecessor == name or predecessor in spec['after'] or backfill.count(predecessor) != 1:
            raise ValueError('backfill_after requires distinct cohorts outside strict after dependencies')
    for predecessor in spec['after']:
        if Path(predecessor).name != predecessor or predecessor.startswith('.'):
            raise ValueError('Invalid predecessor')
    if mixed:
        from tools.laya_mixed_design import build_jobs
        from tools.laya_checkpoint_bank import validated_receipts
        origins = spec['origins']
        for origin, source in origins.items():
            if source.get('unavailable'):
                raise ValueError(f'C47 blocked: {origin} unavailable; no redistribution allowed')
            if origin == 'C0':
                continue
            bundle = Path(source['bundle'])
            meta, _ = load_checkpoint(bundle)
            if meta['checkpoint_id'] != origin or meta['generation_id'] != source['generation_id']:
                raise ValueError('Origin/generation pairing differs')
            if not validated_receipts(Path(source['bank']), source['generation_id']):
                raise ValueError(f'{origin} has no verified disposable reload')
        plan = build_jobs(origins, arms=tuple(spec['arms']), total_runs=spec.get('total_runs', MAX_MIXED_JOBS),
                          full_origin_fraction=spec.get('full_origin_fraction', .4),
                          policy_seeds=spec['seeds'], engine=spec['factorio_version'],
                          excluded=spec.get('excluded_origins'),
                          mods=tree_hash(Path(spec['mods_source'])),
                          budget={'ticks': spec['max_game_ticks'], 'wall_seconds': spec['trial_wall_seconds']})
        jobs = plan['jobs']
        if not MIN_MIXED_JOBS <= len(jobs) <= MAX_MIXED_JOBS:
            raise ValueError(f'Mixed cohort planned {len(jobs)} jobs; user size band is {MIN_MIXED_JOBS}-{MAX_MIXED_JOBS}')
        for job in jobs:
            job['bundle'] = (job['source'].get('bundle') if job['origin'] != 'C0' else None)
            job['bundle_sha256'] = sha(Path(job['bundle'])/'checkpoint.json') if job['bundle'] else None
            job['admission_reserved'] = False
    else:
        # Explicit source/reload setup, or legacy full-origin API. Never label
        # this as the requested mixed suite or redistribute unavailable lanes.
        inputs = [(None, 'C0', full_strict_target)] if spec.get('include_full', True) else []
        for value in spec.get('checkpoints', []):
            path = Path(value).resolve()
            metadata, _ = load_checkpoint(path)
            origin = metadata['checkpoint_id']
            target = f'C{int(origin[1:])+2}' if origin in {'C1','C2','C3','C4'} else None
            inputs.append((str(path), origin, target))
        if not inputs:
            raise ValueError('No explicitly selected setup/full-origin input')
        jobs = []
        for bundle, origin, target in inputs:
            for seed in spec['seeds']:
                for arm in spec['arms']:
                    if assignment and arm == assignment.get('control') and seed not in assignment['control_seeds']:
                        continue
                    jobs.append({'id': f'{origin}-{arm}-s{seed}', 'arm': arm, 'seed': seed,
                        'origin': origin, 'checkpoint': origin, 'strict_target': target,
                        'bundle': bundle, 'bundle_sha256': sha(Path(bundle)/'checkpoint.json') if bundle else None,
                        'status': 'queued', 'admission_reserved': False})
        if setup and len(jobs) > 12:
            raise ValueError('Disposable setup cap exceeded')
    if assignment is not None:
        from tools.laya_experiment_assignment import assign
        jobs = assign(jobs, spec['arms'], assignment, mixed=mixed)
    helper_jobs = _sample_helper_jobs(name, jobs, helper_rate)
    helper_arms = {job['arm'] for job in jobs if job['id'] in helper_jobs}
    checks = {arm: laya_manipulation_check.validate(raw, sum(job['arm'] == arm for job in jobs))
              for arm, raw in laya_manipulation_check.declarations(spec).items()}
    port_facts = validate_port_ranges(spec, len(jobs), registry)
    from tools.laya_cohort_owner import COHORT_NAME, capture_owner
    if not COHORT_NAME.fullmatch(name):
        raise ValueError("Expected a cohort name with letters, digits, dots, underscores or hyphens")
    owner = capture_owner(owner)
    root = registry / name
    root.mkdir(parents=True, exist_ok=False)
    status = {'name': name, 'updated': time.time(), 'jobs': jobs}
    atomic_json(root/'job-status.json', status)
    freeze = {'state': 'preparing', 'closeout_owner': owner, 'planned_jobs': len(jobs), 'arms': [],
              'helper_sampled_jobs': helper_jobs,
              'engine': spec.get('factorio_version', '2.1.23'), 'until': spec['until'],
              'kind': 'laya-mixed-start-v1' if mixed else 'laya-source-setup-v1', 'full_run_acceptance_gate': 'not_evaluated',
              'inference_artifact_pin_version': INFERENCE_ARTIFACT_PIN_VERSION,
              'cohort_size_rule': cohort_size_rule(len(spec['arms']), len(jobs)), **port_facts}
    if ticks is None:
        freeze['run_budget'] = _wall_only_budget(spec)
    atomic_json(root/'freeze.json', freeze)
    atomic_json(root/'regression.json', spec)
    atomic_json(root/'planned-jobs.json', {'version':1, 'jobs':jobs})
    try:
        inputs_root = root/'inputs'
        inputs_root.mkdir()
        source = Path(spec['source_save']).resolve()
        original_hash = sha(source)
        shutil.copy2(source, inputs_root/'source.zip')
        if sha(source) != original_hash or sha(inputs_root/'source.zip') != original_hash:
            raise ValueError('Source save changed during freeze')
        mods = Path(spec['mods_source']).resolve()
        original_mods = tree_hash(mods)
        shutil.copytree(mods, inputs_root/'mods', symlinks=True)
        if tree_hash(mods) != original_mods or tree_hash(inputs_root/'mods') != original_mods:
            raise ValueError('Mod inputs changed during freeze')
        for job in jobs:
            if job['bundle']:
                meta, _ = load_checkpoint(job['bundle'])
                target = inputs_root / 'checkpoints' / meta['generation_id']
                if not target.exists():
                    shutil.copytree(job['bundle'], target)
                load_checkpoint(target)
                job['bundle'] = str(target)
                job['generation_id'] = meta['generation_id']
        atomic_json(root/'job-status.json', status)
        atomic_json(root/'planned-jobs.json', {'version':1, 'jobs':jobs})
        spec = {**spec, 'source_save': str(inputs_root/'source.zip'), 'mods_source': str(inputs_root/'mods')}
        binary = Path(spec['factorio_binary'])
        freeze['engine_sha256'] = sha(binary)
        if 'restart_mod_migration' in spec:
            spec['restart_mod_migration'] = laya_restart_launch.stage(
                root, spec['restart_mod_migration'], jobs, original_hash, inputs_root/'mods',
                freeze['engine_sha256'])
            freeze['restart_launcher'] = _restart_launcher_identity()
        atomic_json(root/'regression.json', spec)
        freeze['spec_sha256'] = sha(root/'regression.json')
        freeze['mods_sha256'] = original_mods
        predicate = None
        calibration_controls = []
        for arm, config in spec['arms'].items():
            code = root/'arms'/arm/'code'
            revision = create_detached_checkout(repo, code, config['revision'])
            interface = None
            if spec.get('reference_interface'):
                from tools.laya_reference_interface import install
                interface = install(repo, code)
            required = ['training/laya_restart_checkpoint.py', 'training/laya_restart_state.py']
            if not all((code/p).is_file() for p in required):
                raise ValueError('Every frozen arm requires the restart benchmark interface')
            runner = config.get('runner') or spec.get('runner', DEFAULT_RUNNER)
            if ticks is None:
                path = code / runner
                text = path.read_text() if path.is_file() else ''
                if not all(_declares_option(text, flag) for flag in ('--max-wall-seconds', '--campaign-deadline')):
                    raise ValueError(f'Frozen arm {arm} lacks wall-only budget support')
            if ('restart_mod_migration' in spec
                    and not _declares_option((code/runner).read_text(), '--mod-migration-contract')):
                raise ValueError(f'Frozen runner for {arm} lacks restart mod migration support')
            helper = code/'tools/laya_helper_agent.py'
            if arm in helper_arms and helper.is_file():
                scope = _module_literals(helper.read_text(), {'CAMPAIGN_ROOT_ENV'})
                if scope.get('CAMPAIGN_ROOT_ENV') != HELPER_ROOT_ENV:
                    raise ValueError(f'Frozen arm {arm} lacks campaign-owned helper output support; '
                                     'use a compatible revision or set helper_sample_rate to 0')
            mod_set, runtime_mods, mod_files = arm_runtime_mods(code, _mod_set(spec, arm), runner)
            freeze['mod_snapshot'] = validate_mod_snapshot(inputs_root/'mods', runtime_mods, files=mod_files,
                                                           arm=arm, mod_set=mod_set)
            current = sha(code/'orchestrator/checkpoint_milestones.py')
            if predicate is not None and predicate != current:
                raise ValueError('Strict predicate source differs between arms')
            predicate = current
            arm_versions = _milestone_versions(code/'orchestrator/checkpoint_milestones.py')
            for job in jobs:
                if not job['bundle']:
                    continue
                bundle_meta, bundle_ctx = load_checkpoint(job['bundle'])
                if bundle_ctx['predicate_sha256'] == current:
                    continue
                # A newer milestone version (c6-v2) changes the whole-file hash while the origin
                # predicate is unchanged. Accept only when the origin version still matches.
                origin = bundle_meta.get('checkpoint_id')
                bundle_version = ((bundle_meta.get('predicate') or {}).get('version'))
                if not bundle_version or arm_versions.get(origin) != bundle_version:
                    raise ValueError('Checkpoint predicate source differs from frozen arm')
            variant = _variant_for_arm(code, config.get('variant'))
            if ticks is None and variant.get('settings', {}).get('max_game_ticks') is not None:
                raise ValueError(f'Frozen variant for {arm} supplies a tick cap for a wall-only run')
            pin = model_pin(variant.get('policy', {}))
            artifact = _freeze_model(repo, code, root, arm, runner, pin) if pin else None
            if arm in checks:
                laya_manipulation_check.validate_against_code(checks[arm], code)
            mission = mission_settings(spec, arm)
            capability = frozen_capability(code, runner, spec['python']) if mission['objective_mode'] != 'legacy_unspecified' else None
            mission = mission_settings(spec, arm, capability=capability)
            identity = {'id': arm, 'revision': revision, 'runner': runner,
                        'runtime_mods': {'mod_set': mod_set, 'mods': runtime_mods},
                        'mission_capability_version': 1 if capability else None,
                        'mission_capability': capability, 'effective_mission': mission, 'code_sha256': tracked_hash(code),
                        'predicate_sha256': current, 'common_interface': interface,
                        **({'inference_artifact': artifact} if artifact else {})}
            freeze['arms'].append(identity)
            if mixed:
                calibration_controls.append(_calibration_controls(spec, identity, variant, checks.get(arm)))
        freeze['source_sha256'] = sha(spec['source_save'])
        if mixed:
            first, second = calibration_controls
            differing = [field for field in first if first[field] != second[field]]
            if differing:
                raise ValueError(f'A/A calibration requires identical controls; differences in {", ".join(differing)}')
        if 'experiment_contract' in spec:
            binding = laya_experiment_contract.make_binding(spec['experiment_contract'], jobs, freeze['arms'])
            freeze['experiment_contract'] = laya_experiment_contract.publish(root, binding)
        freeze['state'] = 'ready'
    except Exception as error:
        freeze.update(state='incompatible', error=str(error))
        for job in jobs:
            job.update(status='incompatible', termination_cause=str(error))
        atomic_json(root/'job-status.json', status)
        raise
    finally:
        atomic_json(root/'freeze.json', freeze)
    return root


EPHEMERAL_RANGE_PATH = Path('/proc/sys/net/ipv4/ip_local_port_range')
RESERVED_PORTS_PATH = Path('/proc/sys/net/ipv4/ip_local_reserved_ports')


def ephemeral_port_range() -> tuple[int, int] | None:
    """Read Linux's outgoing ephemeral port range so cohorts can avoid random collisions."""
    try:
        parts = EPHEMERAL_RANGE_PATH.read_text().split()
        low, high = int(parts[0]), int(parts[1])
        if 1 <= low <= high <= 65535:
            return (low, high)
    except (OSError, ValueError, IndexError):
        pass
    return None


def parse_reserved_ports(text) -> list[tuple[int, int]]:
    """Parse ip_local_reserved_ports ('40000-46999,50000'); malformed entries are ignored."""
    windows = []
    for item in text.replace(',', ' ').split():
        low, _, high = item.partition('-')
        try:
            low, high = int(low), int(high or low)
        except ValueError:
            continue
        if 1 <= low <= high <= 65535:
            windows.append((low, high))
    return sorted(windows)


def reserved_local_ports() -> list[tuple[int, int]] | None:
    """Port windows the kernel never hands out as ephemeral ports (explicit binds still work).

    A host-level safeguard for cohorts frozen inside the ephemeral range before the
    freeze guard (Miniship reserves 40000-46999, /etc/sysctl.d/90-laya-reserved-ports.conf,
    2026-11-25). New freezes still stay below ip_local_port_range; this is recorded only.
    Returns None when unreadable and [] when nothing is reserved.
    """
    try:
        return parse_reserved_ports(RESERVED_PORTS_PATH.read_text())
    except OSError:
        return None


def ephemeral_port_overlap(spec, planned_jobs, ephemeral=None) -> list[str]:
    """Return port base fields whose planned range overlaps Linux's ephemeral outgoing ports."""
    bounds = ephemeral_port_range() if ephemeral is None else ephemeral
    if bounds is None or planned_jobs <= 0:
        return []
    eph_low, eph_high = bounds
    overlaps = []
    for field in ('game_port_base', 'rcon_port_base'):
        base = spec.get(field)
        if type(base) is int and base <= eph_high and eph_low <= base + planned_jobs - 1:
            overlaps.append(field)
    return overlaps


def validate_port_ranges(spec, planned_jobs, registry=None, *, reject_ephemeral=True):
    """Reject impossible ranges before creating a freeze or reserving a world.

    Factorio game ports are UDP and RCON is TCP: equal port numbers across
    those protocols do not collide. Same-protocol reuse needs an explicit
    predecessor gate, or proof the old jobs have released their worlds.
    Returns the host port facts the check used, recorded in freeze.json.
    """
    eph, reserved = ephemeral_port_range(), reserved_local_ports()
    facts = {'ephemeral_range_at_freeze': list(eph) if eph else None,
             'reserved_ports_at_freeze': None if reserved is None else [list(window) for window in reserved]}
    if spec.get('dynamic_ports') is True:
        facts['dynamic_ports'] = True
        return facts
    ranges = {}
    for field in ('game_port_base', 'rcon_port_base'):
        base = spec.get(field)
        if type(base) is not int or not 1 <= base <= base + planned_jobs - 1 <= 65535:
            raise ValueError(f'{field} range must fit in 1..65535 for {planned_jobs} jobs')
        ranges[field] = (base, base + planned_jobs - 1)
    if reject_ephemeral:
        # The whole ephemeral range is refused, reserved windows included: those protect
        # cohorts frozen there earlier; new cohorts stay below the lower bound.
        eph_overlaps = ephemeral_port_overlap(spec, planned_jobs, ephemeral=eph)
        if eph_overlaps:
            raise ValueError(
                f'Port range overlaps ephemeral outgoing ports {eph[0]}-{eph[1]} ({EPHEMERAL_RANGE_PATH}): '
                f'{", ".join(eph_overlaps)}; pick bases below {eph[0]} for new cohorts '
                f'({RESERVED_PORTS_PATH.name} only safeguards cohorts already frozen there); random outgoing '
                'sockets otherwise take cohort ports (2026-11-25: cloudflared held UDP 44048 and stalled ackit-198)'
            )
    if registry is None:
        return facts
    predecessors = set()
    pending = list(spec.get('after', []))
    while pending:
        name = pending.pop()
        if name in predecessors:
            continue
        predecessors.add(name)
        path = registry/name/'regression.json'
        if path.exists():
            pending.extend(read(path).get('after', []))
    for path in registry.glob('*/regression.json'):
        if path.parent.name in predecessors:
            continue
        other = read(path)
        if other.get('dynamic_ports') is True:
            continue
        status_path = path.parent/'job-status.json'
        if not status_path.exists():
            continue
        # Read the potentially large status only for a numeric overlap.
        count = read(path.parent/'freeze.json')['planned_jobs']
        overlaps = [field for field, (low, high) in ranges.items()
                    if type(other.get(field)) is int
                    and low <= other[field] + count - 1 and other[field] <= high]
        if not overlaps:
            continue
        jobs = read(status_path)['jobs']
        if any(j.get('status') not in TERMINAL or j.get('admission_reserved')
               or (j.get('world') and not j.get('cleanup_completed')) for j in jobs):
            raise ValueError(f'Port range overlaps {path.parent.name}: {", ".join(overlaps)}; '
                             'use distinct ranges or an explicit predecessor gate')
    return facts


def ports_free(game, rcon):
    sockets = []
    try:
        for port, kind in ((game, socket.SOCK_DGRAM), (rcon, socket.SOCK_STREAM)):
            sock = socket.socket(socket.AF_INET, kind)
            sockets.append(sock)
            # Ignore TCP TIME_WAIT from cleanly closed RCON sessions; active LISTEN
            # sockets on Linux still fail bind() with EADDRINUSE.
            if kind == socket.SOCK_STREAM:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(('127.0.0.1', port))
        return True
    except OSError:
        return False
    finally:
        for sock in sockets:
            sock.close()


def verify_engine(world, checksum):
    pid = int((world/'server/factorio.pid').read_text())
    if sha((Path('/proc')/str(pid)/'exe').resolve()) != checksum:
        raise ValueError('Prepared engine differs from frozen binary')


def scoped_stop(code, world, python, runtime_root=None, dynamic_job_ports=None):
    from tools.runner_process import running_runner_pid
    world_arg = str(world).encode()
    config_arg = str(world/'server/config.ini').encode()
    scripts = {str(code/'tools/run_laya_clean.py').encode(), str(code/'tools/run_laya_mixed.py').encode()}
    record = world/'laya-runner.pid.json'
    runner = running_runner_pid(record)
    if runner is not None:
        arguments = (Path('/proc')/str(runner)/'cmdline').read_bytes().split(b'\0')
        if world_arg not in arguments or not scripts.intersection(arguments):
            raise ValueError('Runner identity differs; reservation retained')
        descriptor = os.pidfd_open(runner)
        try:
            if running_runner_pid(record) == runner:
                signal.pidfd_send_signal(descriptor, signal.SIGTERM)
        finally:
            os.close(descriptor)
        deadline = time.monotonic()+30
        while running_runner_pid(record) is not None and time.monotonic() < deadline:
            time.sleep(.2)
        if running_runner_pid(record) is not None:
            raise ValueError('Runner still finishing an operation; reservation retained')
    pidfile = world/'server/factorio.pid'
    if pidfile.exists():
        pid = int(pidfile.read_text())
        proc = Path('/proc')/str(pid)
        if proc.exists():
            args = (proc/'cmdline').read_bytes().split(b'\0')
            if config_arg not in args or (proc/'exe').resolve().name != 'factorio':
                raise ValueError('Server identity cannot be established; reservation retained')
            subprocess.run([python, str(code/'tools/run_laya_clean.py'), 'stop', '--root', str(world)],
                           cwd=code, check=True, capture_output=True, timeout=90,
                           env={**os.environ, **({'LAYA_CHECKPOINT_RUNTIME_ROOT':str(runtime_root)} if runtime_root else {})})
            if proc.exists():
                raise ValueError('Server remains alive; reservation retained')

    manifest = world/'manifest.json'
    if manifest.exists():
        data = read(manifest)
        # A verified dynamic port can be reused by a different world or service.
        if dynamic_job_ports is None or not _verified_dynamic_ports(data, dynamic_job_ports):
            for attempt in range(5):
                if ports_free(data['game_port'], data['rcon_port']):
                    break
                if attempt < 4:
                    time.sleep(0.25)
            else:
                raise ValueError('Owned ports remain occupied; reservation retained')

    # A removed PID file must not turn a still-alive owned process into a free slot.
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            arguments = (proc/'cmdline').read_bytes().split(b'\0')
        except OSError:
            continue
        if config_arg in arguments:
            raise ValueError('Owned Factorio remains alive; reservation retained')
        if world_arg in arguments and scripts.intersection(arguments):
            raise ValueError('Owned runner remains alive; reservation retained')


def _prune_terminal_world_scratch(world: Path) -> None:
    """Remove disposable post-stop runtime copies while preserving all diagnostic evidence.

    Keeps evidence/*, logs/*, server/logs/*, server/factorio-current.log,
    server/script-output/operation-invocations-*, manifest.json, and initial-state.json.
    Removes only duplicated saves, autosaves, ephemeral saved-world queries, and
    per-world mod/script copies already anchored by manifest hashes and arms/*/code.
    """
    if not world.exists():
        return
    for file_path in (world / 'baseline.zip', world / 'server/saves/mod_playground.zip'):
        try:
            file_path.unlink(missing_ok=True)
        except OSError:
            pass
    saves_dir = world / 'server/saves'
    if saves_dir.is_dir():
        for autosave in saves_dir.glob('_autosave*.zip'):
            try:
                autosave.unlink(missing_ok=True)
            except OSError:
                pass
    for dir_path in (world / 'server/script-output/laya_saved_world', world / 'frozen', world / 'server/mods'):
        if dir_path.is_dir():
            shutil.rmtree(dir_path, ignore_errors=True)


def collect_result(world, job):
    latches, final, errors, observations, summary, research = {}, None, [], [], {}, None
    observed_mission, initial_eligibility = None, None
    journal = world/'evidence/clean-decisions.jsonl'
    if journal.exists():
        for line in journal.read_text().splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                errors.append('malformed_acceptance_journal')
                continue
            if not isinstance(row, dict):
                errors.append('malformed_acceptance_journal')
                continue
            if row.get('event') == 'strict_current':
                observations.append(row)
            elif row.get('event') == 'summary':
                summary = row
            elif row.get('event') == 'research_acceptance':
                research = row
            elif row.get('event') == 'mission_start':
                observed_mission = {field: row[field] for field in ('objective_mode', 'research_target',
                    'operation_families', 'eligibility_version') if field in row}
                initial_eligibility = row.get('initial_eligibility')
            elif row.get('event') == 'acceptance':
                statuses = row.get('statuses') or {}
                if not isinstance(statuses, dict):
                    errors.append('malformed_acceptance_statuses')
                    final = None
                    continue
                final = None if 'error' in statuses else [k for k,v in statuses.items() if v == 'passed']
                for key in final or []:
                    latches.setdefault(key, row.get('tick'))
    records = world/'evidence/decision-states.jsonl'
    rows = read_records(records)
    outcomes = [(r.get('outcome') if isinstance(r.get('outcome'), dict) else {}, r.get('typed_outcome'))
                for r in rows]
    errors.extend('malformed_decision_journal' for r in rows if r.get('evidence_error'))
    updates = []
    if journal.exists():
        updates = [r for r in read_records(journal) if r.get('event') == 'operation_observation']
    accounting = summarize_records(records, observations=updates)
    loaded = summary.get('loaded_tick')
    if type(loaded) is not int:
        loaded = next((r['loaded_tick'] for r in observations if type(r.get('loaded_tick')) is int), None)
    reached, latency = {}, {}
    for row in observations:
        if type(loaded) is not int or type(row.get('tick')) is not int or row['tick'] <= loaded:
            continue
        statuses = row.get('statuses')
        for stage, passed in (statuses.items() if isinstance(statuses, dict) else ()):
            if passed is True and stage not in reached:
                reached[stage] = row['tick']
                latency[stage] = {'ticks':row['tick']-loaded, 'time_seconds':row.get('elapsed_seconds'),
                                  'decisions':row.get('decisions')}
    target = job.get('strict_target')
    known_target = [(r.get('statuses') or {}).get(target) for r in observations
                    if isinstance(r.get('statuses'), dict) and type(r.get('tick')) is int
                    and type(loaded) is int and r['tick'] > loaded]
    legacy_reached = dict(reached)
    contracts = [(r.get('predicate_evidence') or {}).get('_contract') for r in observations
                 if isinstance(r.get('predicate_evidence'), dict)]
    contract = next((c for c in reversed(contracts) if isinstance(c, dict)), None)
    basis, eligible = 'legacy_current_pass_after_load', None
    if contract is not None:
        basis = 'observed_predicate_transitions'
        reached = {}
        for event in contract.get('observed_events') or ():
            if (isinstance(event, dict) and event.get('kind') == 'predicate_transition'
                    and isinstance(event.get('checkpoint'), str) and type(event.get('tick')) is int
                    and type(loaded) is int and event['tick'] > loaded):
                reached.setdefault(event['checkpoint'], event['tick'])
        inherited = contract.get('inherited_start')
        initial = (inherited.get('predicates') or {}).get(target) if isinstance(inherited, dict) else None
        if isinstance(initial, dict) and initial.get('status') in ('passed', 'failed'):
            eligible = initial['status'] == 'failed'
    if contract is not None:
        samples_by_tick = {r.get('tick'): r for r in observations if type(r.get('tick')) is int}
        latency = {stage: {'ticks': tick-loaded,
                          'time_seconds': samples_by_tick.get(tick, {}).get('elapsed_seconds'),
                          'decisions': samples_by_tick.get(tick, {}).get('decisions')}
                   for stage, tick in reached.items()}
    passed = (True if target in reached and eligible is not False else False if any(v is False for v in known_target)
              and (contract is None or eligible is True) else None)
    # Geometry receipts use status rather than ok. A missing field is unknown,
    # not a failed tool call; an explicitly empty summary is authoritative too.
    faults = summary.get('faults')
    if faults is None:
        faults = dict(__import__('collections').Counter(
            str(r.get('code') or ('runner_error:' + str(r.get('error_type') or 'unknown')
                                  if r.get('status') == 'failed' else 'tool_error'))
            for r, _ in outcomes if r.get('ok') is False or r.get('status') == 'failed'))
    classification = summary.get('stop_classification')
    if classification is None:
        classification = 'genuine_failure' if summary.get('stop') == 'stalled' else 'unknown'
    # One milestone block for every reader: contract evidence when present, else the same rule over polls, else the latch.
    milestones = laya_milestone_report.from_journal_rows(observations, loaded, ever=sorted(latches), final=final)
    from_contract = milestones['source'] == 'contract'
    from orchestrator.checkpoint_milestones import MILESTONE_IDS
    rank = lambda stage: MILESTONE_IDS.index(stage) if stage in MILESTONE_IDS else len(MILESTONE_IDS)
    relevant = [stage for stage in reached if rank(stage) > rank(job.get('origin', job.get('checkpoint', 'C0')))]
    versions = milestones.get('predicate_versions') or {}
    first = min(relevant, key=lambda stage: reached[stage]) if relevant else None
    return {**accounting, 'legacy_counter_meanings': {'failures':'runner caught exceptions', 'faults':'historical summary or legacy fallback'}, 'faults':faults,
            **({'observed_run_budget': summary['run_budget']} if 'run_budget' in summary else {}),
            'milestones':milestones, 'accepted_ever':milestones['earned'] if from_contract else sorted(latches),
            # c5-v1 (stable window) and c5-v2 (planned rate) measure different things; readers must not pool them.
            'c5_predicate_version':versions.get('C5'), 'c6a_predicate_version':versions.get('C6a'),
            'c6_predicate_version':versions.get('C6'),
            'accepted_ever_basis':'earned_events' if from_contract else 'legacy_latch', 'accepted_final':final,
            'legacy_latch_reached':latches, 'strict_reached':reached, 'loaded_tick':loaded,
            'strict_reached_basis':basis, 'legacy_current_pass_reached':legacy_reached,
            'objective_eligible':eligible, 'milestone_evidence':contract,
            'strict_current':observations[-STRICT_CURRENT_KEEP:], 'strict_current_at_end':observations[-1].get('statuses') if observations else None,
            'stage_latency':latency, 'progress_latency':latency.get(first, {}),
            'runner_stop':summary.get('stop'), 'stop_classification':classification,
            'research_acceptance':summary.get('research_acceptance') or research,
            'observed_mission':summary.get('effective_mission') or observed_mission,
            'initial_research_eligibility':initial_eligibility,
            'objective_version':summary.get('objective_version'),
            'decisions':summary.get('decisions'), 'failures':summary.get('failures'),
            'evidence_errors':errors, 'successor_passed':passed,
            'segment_results_are_conditional':job.get('bundle') is not None,
            'exact_continuation':False, 'full_run_acceptance_gate':'not_evaluated'}


#: A dispatch that finds no host budget changes nothing, but rewriting the whole
#: job-status (which carries every job's strict history) on each poll holds the
#: global admission lock for seconds. Refresh the cohort's liveness at this
#: interval instead, so the host keeps seeing it without the write storm.
HEARTBEAT_SECONDS = 240
WAITING_OUTCOMES = frozenset({
    'waiting_for_host_budget', 'waiting_for_admission_interval', 'ports_unavailable',
    'waiting_for_admission_lock', 'waiting_for_backfill',
})


def _publish(root, mutate, min_interval=0.0):
    with lock(root/'status.lock'):
        status, seq, plan = laya_status_journal.load(root)
        projection = root/'job-status.json'
        journal_path = root/'job-status.journal.jsonl'
        proj_key = projection.resolve()
        proj_sig = _file_sig(projection)
        journal_sig = _file_sig(journal_path)
        synced = _PROJECTION_SYNCED.get(proj_key)
        if proj_sig is None or synced != (proj_sig, journal_sig):
            try:
                projected = read(projection)
            except FileNotFoundError:
                projected = None
            except (OSError, ValueError) as exc:
                raise laya_status_journal.JournalUnavailable(f'status projection unavailable: {exc}') from exc
            if projected != status:
                atomic_json(projection, status)
                proj_sig = _file_sig(projection)
            if proj_sig is not None:
                _PROJECTION_SYNCED[proj_key] = (proj_sig, journal_sig)
        previous = copy.deepcopy(status)
        value = mutate(status)
        if (isinstance(value, str) and value in WAITING_OUTCOMES
                and time.time() - float(status.get('updated') or 0.0) < min_interval):
            return value
        status['updated'] = time.time()
        plan_path = root/'planned-jobs.json'
        if plan_path.is_file():
            status['accounting'] = planned_job_accounting(read(plan_path)['jobs'],
                [job for job in status['jobs'] if not job.get('legacy_status_missing')])
        laya_status_journal.append(root, previous, status, seq, plan)
        atomic_json(root/'job-status.json', status)
        new_proj_sig = _file_sig(projection)
        new_journal_sig = _file_sig(journal_path)
        if new_proj_sig is not None:
            _PROJECTION_SYNCED[proj_key] = (new_proj_sig, new_journal_sig)
        return value


def _update_job(root, identity, values):
    def change(status):
        next(j for j in status['jobs'] if j['id'] == identity).update(values)
        status['progress_updated'] = time.time()
    _publish(root, change)


def record_checks(spec, status):
    """Evaluate declared manipulation checks in place; a failure here must not block publication."""
    try:
        return laya_manipulation_check.evaluate(spec, status, TERMINAL)
    except Exception as error:  # noqa: BLE001 -- the check is advisory for terminal publication and recovery
        status['manipulation_check_error'] = f'{type(error).__name__}: {error}'
        return []


def finalize_checks(root, spec):
    """Durably publish any declared verdict that is due, whether or not more admissions follow.

    Writes nothing when no verdict is due, so it is cheap to call at recovery and at campaign end.
    """
    if not laya_manipulation_check.declarations(spec):
        return []
    if not laya_manipulation_check.evaluate(spec, copy.deepcopy(read(root/'job-status.json')), TERMINAL):
        return []
    return _publish(root, lambda status: record_checks(spec, status))


def recover(root):
    """Recover interrupted attempts while the caller holds the coordinator lock."""
    spec = read(root/'regression.json')
    jobs = _publish(root, lambda status: copy.deepcopy(status['jobs']))
    for job in jobs:
        if job.get('admission_reserved'):
            def interrupted(status):
                row = next(j for j in status['jobs'] if j['id'] == job['id'])
                if row.get('status') not in TERMINAL:
                    row.update(status='infrastructure_failure', termination_cause='coordinator_interrupted_attempt',
                               cleanup_completed=False)
                if row.get('attempts'):
                    attempt = row['attempts'][-1]
                    attempt['outcome'] = attempt.get('outcome') or {'kind':'unknown', 'reason':'coordinator_interrupted'}
                    for invocation in attempt['invocations']:
                        if invocation.get('outcome') is None:
                            invocation['outcome'] = {'kind':'unknown', 'reason':'coordinator_interrupted'}
                            invocation['recovered_at'] = time.time()
            _publish(root, interrupted)
            scoped_stop(root/'arms'/job['arm']/'code', Path(job['world']), spec['python'],
                        Path(spec['factorio_binary']).resolve().parents[2], _dynamic_job_ports(spec, job))
            updates = {'admission_reserved':False, 'cleanup_completed':True,
                       'runner_exited':job.get('runner_exited') or time.time()}
            # A terminal result is published before cleanup; a coordinator
            # interruption in that interval must not erase the result.
            if job.get('status') not in TERMINAL:
                updates.update(status='infrastructure_failure', termination_cause='coordinator_interrupted_attempt')
            _update_job(root, job['id'], updates)
    finalize_checks(root, spec)


def _reserve_job(root):
    spec, freeze = read(root/'regression.json'), read(root/'freeze.json')
    if sha(root/'regression.json') != freeze.get('spec_sha256') or freeze['state'] != 'ready':
        raise ValueError('Suite is not ready or frozen specification changed')
    if 'restart_mod_migration' in spec and freeze.get('restart_launcher') != _restart_launcher_identity():
        raise ValueError('Frozen restart launcher changed')
    laya_experiment_contract.verify(root, spec, freeze, action_path=ACTION_PATH)
    if not predecessors_done(root.parent, spec['after']):
        return 'waiting_for_predecessors'
    # Read large predecessor projections and inspect units outside the host lock.
    handoffs = {name: backfill_ready(root.parent/name) for name in spec.get('backfill_after', [])}

    def reserve(status):
        laya_experiment_contract.verify(root, spec, freeze, status, action_path=ACTION_PATH)
        if any(j.get('legacy_status_missing') for j in status['jobs']):
            raise laya_status_journal.JournalUnavailable('legacy job status missing; dispatch unavailable')
        ticks = spec.get('max_game_ticks')
        if 'max_game_ticks' not in spec or (ticks is not None and (type(ticks) is not int or ticks <= 0)):
            raise ValueError('max_game_ticks must be supplied as a positive integer or explicit null')
        if ticks is None and freeze.get('run_budget') != _wall_only_budget(spec):
            raise ValueError('Frozen wall-only run budget differs from specification')
        now = time.time()
        if now + spec['trial_wall_seconds'] > datetime.fromisoformat(spec['until']).timestamp():
            for item in status['jobs']:
                if item['status'] == 'queued':
                    item.update(status='cancelled', termination_cause='campaign_deadline_unstarted')
            return 'deadline'
        # Declared arms only; a new verdict is published before any further admission.
        if laya_manipulation_check.evaluate(spec, status, TERMINAL):
            return 'manipulation_check_recorded'
        job = next((j for j in status['jobs'] if j['status'] == 'queued'), None)
        if job is None:
            return 'complete'
        # Recheck under the same lock as the host-wide occupancy count. A
        # changed projection needs a fresh eligibility check on the next poll.
        if any(state is None or _handoff_signature(root.parent/name) != state[0]
               for name, state in handoffs.items()):
            return 'waiting_for_backfill'
        if spec.get('dynamic_ports') is True:
            game, rcon = 0, 0
        else:
            game, rcon = spec['game_port_base']+status['jobs'].index(job), spec['rcon_port_base']+status['jobs'].index(job)
            if not (1 <= game <= 65535 and 1 <= rcon <= 65535) or not ports_free(game, rcon):
                return 'ports_unavailable'
        if not may_admit(root.parent, now):
            return 'waiting_for_host_budget'
        if now - status.get('last_admit', 0) < 10:
            return 'waiting_for_admission_interval'
        world = root/'arms'/job['arm']/'code/data/laya-saved-world'/root.name/job['id']
        job.update(status='preparing', world=str(world), game_port=game, rcon_port=rcon,
                   admission_reserved=True, preparation_started=now)
        if handoffs:
            job['backfill_running'] = {name: state[1] for name, state in handoffs.items()}
        status['last_admit'] = now
        return dict(job)
    # All admission records, including this suite, use the host's real lock.
    # Do not queue a cohort's idle workers on the shared lock.
    with (root.parent/'.host-admission.lock').open('a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 'waiting_for_admission_lock'
        job = _publish(root, reserve, min_interval=HEARTBEAT_SECONDS)
    return job if isinstance(job, str) else (spec, freeze, job)


def _dispatch(root, executor):
    reserved = _reserve_job(root)
    return reserved if isinstance(reserved, str) else _execute_job(root, executor, *reserved)


def _restart_launcher_identity():
    return {Path(path).name: sha(path) for path in (__file__, laya_restart_launch.__file__)}


def _execute_job(root, executor, spec, freeze, job):
    code = root/'arms'/job['arm']/'code'
    world = Path(job['world'])
    identity = next(a for a in freeze['arms'] if a['id'] == job['arm'])
    deadline = time.monotonic()+min(spec['trial_wall_seconds'], datetime.fromisoformat(spec['until']).timestamp()-time.time())
    wall_only = spec['max_game_ticks'] is None
    budget = freeze['run_budget'] if wall_only else None
    result = {}
    attempt_id = uuid.uuid4().hex
    try:
        try:
            boot_id = Path('/proc/sys/kernel/random/boot_id').read_text().strip() or None
        except OSError:
            boot_id = None
        runtime_cfg = _runtime_settings(spec, job['arm'])
        helper_root = None
        if job['id'] in freeze.get('helper_sampled_jobs', ()):
            helper_root = root/'laya_helper_runs'/job['id']/attempt_id
            if helper_root.resolve() != helper_root:
                raise ValueError('Helper output path must be owned by the cohort')
        attempt = {'version':1, 'id':attempt_id, 'started':time.time(),
                   'boot_id':boot_id, 'coordinator':{'pid':os.getpid(),
                   'creation_token':runner_process._process_creation_token(os.getpid())},
                   'child_identity':None, 'runner_identity':None,
                   'frozen_identity':{'arm':identity, 'source_sha256':freeze.get('source_sha256'),
                       'mods_sha256':freeze.get('mods_sha256'), 'engine_sha256':freeze.get('engine_sha256'),
                       'spec_sha256':freeze.get('spec_sha256'), 'bundle_sha256':job.get('bundle_sha256')},
                   'mission':mission_settings(spec, job['arm']),
                   **({'run_budget': budget} if wall_only else {}),
                   **({'runtime': runtime_cfg} if runtime_cfg else {}),
                   **({'helper_root': str(helper_root)} if helper_root is not None else {}),
                   'invocations':[], 'outcome':None}
        def begin(status):
            row = next(j for j in status['jobs'] if j['id'] == job['id'])
            row.setdefault('attempts', []).append(attempt)
            row['cleanup_completed'] = False
            if wall_only:
                row['run_budget'] = budget
        _publish(root, begin)
        if (tracked_hash(code) != identity['code_sha256'] or sha(spec['source_save']) != freeze['source_sha256']
                or tree_hash(Path(spec['mods_source'])) != freeze['mods_sha256']
                or sha(spec['factorio_binary']) != freeze['engine_sha256']):
            raise ValueError('Frozen inputs changed')
        variant = spec['arms'][job['arm']].get('variant')
        frozen_model_args = _frozen_model_args(root, code, freeze, identity, variant)
        if job['bundle']:
            load_checkpoint(job['bundle'])
            if sha(Path(job['bundle'])/'checkpoint.json') != job['bundle_sha256']:
                raise ValueError('Checkpoint manifest changed')
        migration = spec.get('restart_mod_migration')
        migration_path = laya_restart_launch.contract_path(root, migration) if migration else None
        (root/'logs').mkdir(exist_ok=True)
        with (root/'logs'/f'{job["id"]}.log').open('a') as log:
            # Track B arms run a different binary interface; allow one runner
            # per arm, falling back to the cohort-wide runner.
            arm_runner = ((spec.get('arms') or {}).get(job.get('arm')) or {}).get('runner')
            base = [spec['python'], str(code/(arm_runner or spec.get('runner', 'tools/run_laya_clean.py')))]
            effective = mission_settings(spec, job['arm'])
            capability = {}
            if effective['objective_mode'] != 'legacy_unspecified':
                selected_runner = arm_runner or spec.get('runner', 'tools/run_laya_clean.py')
                capability = frozen_capability(code, selected_runner, spec['python'])
                if identity.get('runner') != selected_runner or identity.get('mission_capability') != capability:
                    raise ValueError('Frozen mission capability changed')
                effective = mission_settings(spec, job['arm'], capability=capability)
            def set_mission(status):
                row = next(j for j in status['jobs'] if j['id'] == job['id'])
                next(a for a in row['attempts'] if a['id'] == attempt_id)['mission'] = effective
            _publish(root, set_mission)
            def execute(arguments, *, nice=0, entrypoint=base, phase=None):
                command = (['nice', '-n', str(nice)] if nice else []) + entrypoint + arguments
                receipt = {'phase':phase or arguments[0], 'argv':command, 'cwd':str(code),
                           'started':time.time(), 'child_identity':None, 'runner_identity':None, 'outcome':None}
                if arguments[0] == 'prepare':
                    receipt['fresh_world'] = not world.exists()
                def add(status):
                    row = next(j for j in status['jobs'] if j['id'] == job['id'])
                    next(a for a in row['attempts'] if a['id'] == attempt_id)['invocations'].append(receipt)
                _publish(root, add)
                try:
                    remaining = deadline - time.monotonic()
                    if wall_only and remaining <= 0:
                        raise subprocess.TimeoutExpired(command, 0)
                    env = {**os.environ,
                           'LAYA_CHECKPOINT_RUNTIME_ROOT':str(Path(spec['factorio_binary']).resolve().parents[2])}
                    env.pop(HELPER_ROOT_ENV, None)
                    if helper_root is not None and arguments[0] == 'run':
                        env[HELPER_ROOT_ENV] = str(helper_root)
                    completed = executor(command, cwd=code, check=True, stdout=log, stderr=subprocess.STDOUT,
                                env=env,
                                timeout=remaining if wall_only else max(.1, remaining))
                except BaseException as error:
                    if isinstance(error, subprocess.CalledProcessError):
                        outcome = ({'kind':'signal', 'signal':-error.returncode} if error.returncode < 0
                                   else {'kind':'exit', 'code':error.returncode})
                    elif isinstance(error, subprocess.TimeoutExpired):
                        outcome = {'kind':'timeout'}
                    elif isinstance(error, Exception):
                        outcome = {'kind':'exception', 'type':type(error).__name__}
                    else:
                        outcome = {'kind':'interruption', 'type':type(error).__name__}
                    def finish_error(status):
                        row = next(j for j in status['jobs'] if j['id'] == job['id'])
                        next(a for a in row['attempts'] if a['id'] == attempt_id)['invocations'][-1].update(
                            outcome=outcome, finished=time.time())
                    try:
                        _publish(root, finish_error)
                    except BaseException as publication_error:
                        if not isinstance(error, (KeyboardInterrupt, SystemExit)):
                            raise
                        error.add_note(f'Invocation evidence publication failed: {type(publication_error).__name__}')
                    raise
                code_returned = getattr(completed, 'returncode', None)
                if type(code_returned) is not int:
                    outcome = {'kind':'unknown', 'reason':'returncode_unavailable'}
                else:
                    outcome = ({'kind':'signal', 'signal':-code_returned} if code_returned < 0
                               else {'kind':'exit', 'code':code_returned})
                def finish(status):
                    row = next(j for j in status['jobs'] if j['id'] == job['id'])
                    next(a for a in row['attempts'] if a['id'] == attempt_id)['invocations'][-1].update(
                        outcome=outcome, finished=time.time())
                _publish(root, finish)
                if type(code_returned) is not int:
                    raise RuntimeError('Executor return code is unavailable')
                if code_returned != 0:
                    raise subprocess.CalledProcessError(code_returned, command)
                return completed
            restart = ['--restart-checkpoint', job['bundle']] if job['bundle'] else []
            common = ['--root',str(world),'--actions',ACTION_PATH]
            prepare_runtime = []
            if runtime_cfg.get('update_threads') is not None:
                prepare_runtime += ['--update-threads', str(runtime_cfg['update_threads'])]
            if runtime_cfg.get('cpu_affinity'):
                prepare_runtime += ['--cpu-affinity', str(runtime_cfg['cpu_affinity'])]
            if int(runtime_cfg.get('nice') or 0) > 0:
                prepare_runtime += ['--nice', str(runtime_cfg['nice'])]
            mod_set = _mod_set(spec, job['arm'])
            prior = job.get('attempts') or []
            if prior and world.is_dir() and job.get('cleanup_completed') is True:
                previous_prepare = next((inv for attempt in reversed(prior) for inv in attempt.get('invocations', [])
                                         if inv['phase'] == 'prepare'), {})
                if not (previous_prepare.get('fresh_world') or previous_prepare.get('outcome') == {'kind':'exit', 'code':0}):
                    raise ValueError('Previous attempt did not establish ownership of the existing world')
                # Keep the preceding attempt's evidence and give prepare its required fresh root.
                archived = world.with_name(f'{world.name}.interrupted-{attempt_id}')
                world.rename(archived)
                def record_archive(status):
                    row = next(j for j in status['jobs'] if j['id'] == job['id'])
                    next(a for a in row['attempts'] if a['id'] == attempt_id)['archived_world'] = str(archived)
                _publish(root, record_archive)
            execute(['prepare',*common,'--game-port',str(job['game_port']), '--rcon-port',str(job['rcon_port']),
                     '--mods-source',spec['mods_source'],'--source-save',spec['source_save'],
                     *(['--mod-set', mod_set] if mod_set else []),*prepare_runtime,*restart])
            verify_engine(world, freeze['engine_sha256'])
            running_fields = {'status':'running','started':time.time()}
            if migration_path is not None:
                execute([str(world), job['bundle'], str(migration_path), *map(str, migration['initial_network_robots'])],
                        entrypoint=[spec['python'], *laya_restart_launch.PROBE_ENTRY], phase='restart_preflight')
                running_fields.update(restart_preflight=str(world/'evidence/restart-preflight.json'),
                                      reload_receipt=str(world/'evidence/reload-receipt.json'))
            if job['game_port'] == 0 or job['rcon_port'] == 0:
                manifest = read(world/'manifest.json')
                running_fields['game_port'] = manifest['game_port']
                running_fields['rcon_port'] = manifest['rcon_port']
            _update_job(root, job['id'], running_fields)
            job.update(running_fields)
            limits = (['--max-wall-seconds', str(budget['max_wall_seconds']), '--campaign-deadline', budget['campaign_deadline']]
                      if wall_only else ['--max-game-ticks', str(spec['max_game_ticks'])])
            helper_args = [] if helper_root is not None else ['--no-helper']
            run = ['run',*common,*helper_args,'--seed',str(job['seed']), *limits,
                   '--speed',f"{float(spec.get('game_speed', LEGACY_GAME_SPEED)):g}",*restart]
            if migration_path is not None:
                run += ['--mod-migration-contract', str(migration_path)]
            if runtime_cfg.get('python_trace'):
                run.append('--python-trace')
            if job.get('strict_target'):
                run += ['--strict-target',job['strict_target']]
            arm_research = ((spec.get('arms') or {}).get(job.get('arm')) or {}).get('research_target')
            target = (effective['research_target'] if effective['objective_mode'] != 'legacy_unspecified'
                      else arm_research or spec.get('research_target'))
            if target:
                run += ['--research-target', target]
            if spec.get('checkpoint_catalog'):
                run += ['--checkpoint-catalog',spec['checkpoint_catalog']]
            if spec.get('capture_checkpoints'):
                run += ['--capture-checkpoints', *spec['capture_checkpoints']]
            if spec.get('checkpoint_bank'):
                run += ['--checkpoint-bank',spec['checkpoint_bank']]
            if spec.get('validate_reload_only'):
                run += ['--validate-reload-only']
            if variant:
                run += ['--variant',str(code/variant)]
            run += frozen_model_args
            if effective['objective_mode'] != 'legacy_unspecified':
                run += ['--objective-mode', effective['objective_mode']]
                _update_job(root, job['id'], {'effective_mission': effective, 'run_command': base + run})
            execute(run, nice=int(runtime_cfg.get('python_nice') or 0))
            if tracked_hash(code) != identity['code_sha256']:
                raise ValueError('Frozen code changed during attempt')
            result = {'status':'completed', **collect_result(world,job)}
            if wall_only and result['runner_stop'] == 'wall_budget':
                result.update(status='timeout', termination_cause='wall_budget', stop_classification='wall_timeout')
    except subprocess.TimeoutExpired:
        result = {'status':'timeout', **collect_result(world,job),
                  'termination_cause':'wall_budget', 'stop_classification':'wall_timeout'}
    except Exception as error:
        result = {'status':'infrastructure_failure', **collect_result(world,job),
                  'termination_cause':f'{type(error).__name__}: {error}', 'stop_classification':'infrastructure_failure'}
    except BaseException as error:
        result = {'status':'infrastructure_failure', 'termination_cause':f'interrupted: {type(error).__name__}',
                  'stop_classification':'unknown'}
        raise
    finally:
        declared = laya_manipulation_check.declarations(spec).get(job['arm'])
        if result and declared is not None:
            result['exposure'] = laya_manipulation_check.measure_job(
                world, laya_manipulation_check.validate(declared, freeze['planned_jobs']))
        # Publish terminal evidence before cleanup; retain the reservation if
        # physical cleanup fails, so the host cannot over-admit.
        def terminal(status):
            row = next(j for j in status['jobs'] if j['id'] == job['id'])
            row.update(result or {'status':'infrastructure_failure', 'termination_cause':'unknown_attempt_outcome'})
            row['cleanup_completed'] = False
            for item in row.get('attempts', []):
                if item['id'] == attempt_id:
                    item['outcome'] = {'kind':row['status'], 'termination_cause':row.get('termination_cause')}
                    item['finished'] = time.time()
            # The verdict is published with the result that completes it, so it does not wait for another admission.
            record_checks(spec, status)
        pending = sys.exception()
        try:
            _publish(root, terminal)
            scoped_stop(code, world, spec['python'], Path(spec['factorio_binary']).resolve().parents[2],
                        _dynamic_job_ports(spec, job))
            _prune_terminal_world_scratch(world)
            _update_job(root, job['id'], {'admission_reserved':False,'cleanup_completed':True,
                'runner_exited':time.time(), 'server_seconds':time.time()-job['preparation_started']})
        except BaseException as cleanup_error:
            if not isinstance(pending, (KeyboardInterrupt, SystemExit)):
                raise
            pending.add_note(f'Publication or cleanup failed: {type(cleanup_error).__name__}; reservation retained if not durably released')
    return result['status']


def run_one(root, *, executor=subprocess.run):
    root = root.resolve()
    with lock(root/'coordinator.lock'), laya_coordinator_health.coordinator_health(root):
        recover(root)
        return _dispatch(root, executor)


def cohort_workers(spec, workers=MAX_MIXED_WORKERS, *, adaptive=False):
    """Retain the frozen pool limit unless host-adaptive dispatch is requested.

    Adaptive mode raises only the execution-pool ceiling. The host admission
    gate still approves each world before it receives an execution thread.
    """
    value = spec.get('max_workers')
    if value is None:
        return int(workers)
    if type(value) is not int or not 1 <= value <= int(workers):
        raise ValueError(f'max_workers must be an integer in 1..{int(workers)}')
    return int(workers) if adaptive else value


def run_campaign(root, *, workers=MAX_MIXED_WORKERS, executor=subprocess.run, adaptive=False):
    """Interleave the frozen plan with concurrent, host-admitted attempts."""
    root = root.resolve()
    with lock(root/'coordinator.lock'), laya_coordinator_health.coordinator_health(root):
        recover(root)
        spec = read(root/'regression.json')
        # The ephemeral-range guard is a freeze-time rule; a cohort frozen before it keeps its
        # window (the host reserves 40000-46999 from ephemeral allocation for those).
        validate_port_ranges(spec, len(read(root/'job-status.json')['jobs']), reject_ephemeral=False)
        workers = cohort_workers(spec, workers, adaptive=adaptive)
        if adaptive:
            atomic_json(root/'dispatch-control.json', {'mode':'host-adaptive', 'pool_max':workers,
                'frozen_max_workers':spec.get('max_workers'), 'started':time.time(),
                'coordinator_pid':os.getpid(), 'scheduler_source_sha256':sha(Path(__file__))})
        with ThreadPoolExecutor(max_workers=workers) as pool:
            active = set()
            status_path = root/'job-status.json'
            last_status_sig = None
            queued = True
            while True:
                sig = _file_sig(status_path)
                if sig is None or sig != last_status_sig:
                    status = read(status_path)
                    queued = any(j['status']=='queued' for j in status['jobs'])
                    last_status_sig = sig
                if not active and not queued:
                    finalize_checks(root, spec)
                    return 'complete'
                idle = False
                if len(active) < workers and queued:
                    reserved = _reserve_job(root)
                    if isinstance(reserved, str):
                        idle = reserved.startswith('waiting') or reserved == 'ports_unavailable'
                    else:
                        active.add(pool.submit(_execute_job, root, executor, *reserved))
                done, active = wait(active, timeout=1, return_when=FIRST_COMPLETED)
                for future in done:
                    outcome = future.result()
                    idle |= outcome.startswith('waiting') or outcome == 'ports_unavailable'
                if idle:
                    time.sleep(10)
