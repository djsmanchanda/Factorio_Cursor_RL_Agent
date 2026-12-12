# Path: orchestrator/operation_invocations.py | Purpose: Persist selected submissions and survey their exact construction read-only.
"""Invocation evidence belongs to one episode and never resubmits a plan."""
import copy
import hashlib
import json
import os
import re
import tempfile
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from orchestrator import live_base
from planners.plan_validation import validate_build_plan


class ReadbackRequired(RuntimeError):
    """Prior dispatch provenance is unknown; mutation requires correlated readback."""


def plan_sha256(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _valid_ack(report):
    return (isinstance(report, dict)
            and set(report) == {'ok', 'tick', 'failed_placements', 'recipe_failures'}
            and type(report['ok']) is bool
            and all(type(report[key]) is int and report[key] >= 0
                    for key in ('tick', 'failed_placements', 'recipe_failures')))


def _compact_ack(report):
    if isinstance(report, dict):
        compact = {key: report.get(key) for key in
                   ('ok', 'tick', 'failed_placements', 'recipe_failures')}
        if _valid_ack(compact):
            return compact
    return None


def acknowledged_layout(report):
    """An executor acknowledgement of the complete submitted layout."""
    if not isinstance(report, dict):
        return False
    ack = {key: report.get(key) for key in ('ok', 'tick', 'failed_placements', 'recipe_failures')}
    return (_valid_ack(ack) and ack['ok']
            and ack['failed_placements'] == 0 and ack['recipe_failures'] == 0)


def _strict_json(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('duplicate invocation field')
            result[key] = value
        return result
    def invalid_constant(value):
        raise ValueError('nonfinite invocation field')
    return json.loads(data, object_pairs_hook=unique, parse_constant=invalid_constant)


def decode_record(data, name, episode_id):
    """Validate transferred evidence without treating an uncertain call as returned."""
    record = _strict_json(data)
    if name == 'legacy-unknown.json':
        if record != {'provenance': 'unknown'}:
            raise ValueError('invalid legacy provenance marker')
        return record
    if (not re.fullmatch(r'[0-9a-f]{32}\.json', name)
            or not isinstance(record, dict) or record.get('operation_id') != name[:-5]
            or not isinstance(record.get('operation'), str) or not isinstance(record.get('params'), dict)
            or record.get('scope') != {'surface': 'nauvis', 'force': 'player'}
            or type(record.get('finished')) is not bool or not isinstance(record.get('submissions'), list)):
        raise ValueError('malformed invocation')
    # Earlier local journals were scoped by their episode directory only.
    if ('episode_id' in record or 'version' in record) and (
            type(record.get('version')) is not int or record['version'] != 1
            or record.get('episode_id') != episode_id):
        raise ValueError('invocation episode mismatch')
    waits = record.get('power_bridge_waits', [])
    if not isinstance(waits, list) or any(
            not isinstance(wait, dict) or not isinstance(wait.get('target'), list)
            or len(wait['target']) != 2 or any(type(n) not in (int, float) for n in wait['target'])
            or not isinstance(wait.get('plan_sha256'), str)
            or not re.fullmatch(r'[0-9a-f]{64}', wait['plan_sha256']) for wait in waits):
        raise ValueError('invalid power bridge wait identity')
    for entry in record['submissions']:
        if (not isinstance(entry, dict) or not isinstance(entry.get('authorization'), dict)
                or not isinstance(entry.get('plan'), dict) or entry.get('dispatch') not in ('uncertain', 'returned')
                or (entry['dispatch'] == 'returned' and not isinstance(entry.get('receipt'), str))):
            raise ValueError('malformed submission')
        if entry.get('report') is not None and not _valid_ack(entry['report']):
            raise ValueError('malformed submission acknowledgement')
        if entry['plan'].get('surface') != 'nauvis' or entry['plan'].get('force') != 'player':
            raise ValueError('invalid submission scope')
        validate_build_plan(entry['plan'])
        if any(action.get('surface', 'nauvis') != 'nauvis' or action.get('force', 'player') != 'player'
               for phase in entry['plan']['phases'] for action in phase['actions']):
            raise ValueError('invalid action scope')
        if 'paired_mall' in entry:
            mall = entry['paired_mall']
            if (not isinstance(mall, dict) or not isinstance(mall.get('owner'), str)
                    or type(mall.get('sequence')) is not int or mall['sequence'] <= 0
                    or not isinstance(mall.get('selected_plan_sha256'), str)
                    or not re.fullmatch(r'[0-9a-f]{64}', mall['selected_plan_sha256'])
                    or not isinstance(mall.get('prerequisites'), list)
                    or any(not isinstance(p, list) or len(p) != 2
                           or any(type(v) not in (int, float) for v in p) for p in mall['prerequisites'])
                    or not isinstance(mall.get('settings'), list)
                    or any(not isinstance(a, dict) or a.get('action_type') != 'configure_entity'
                           for a in mall['settings'])
                    or [a.get('entity') for a in mall['settings']]
                    != ['requester-chest', 'passive-provider-chest']):
                raise ValueError('invalid paired mall continuation')
            validate_build_plan({**record['scope'], 'phases': [{'name': 'paired_mall_settings',
                                'actions': mall['settings']}]})
        if 'paired_mall_commissioning' in entry:
            guard = entry['paired_mall_commissioning']
            if (not isinstance(guard, dict) or type(guard.get('machine_unit')) is not int
                    or guard['machine_unit'] <= 0 or not isinstance(guard.get('groups'), list)
                    or any(not isinstance(g, str) or not g for g in guard['groups'])):
                raise ValueError('invalid paired mall commissioning identity')
    return record


class Invocations:
    def __init__(self, directory, episode_id):
        self.episode_id = episode_id
        self.directory = Path(directory) / ('operation-invocations-' + hashlib.sha256(episode_id.encode()).hexdigest()[:20])
        # Stat-keyed decoded-record cache avoids O(N^2) re-parsing and
        # plan-validation across hundreds of finished invocations on long runs.
        self._record_cache = {}
        # Invocations already observed completely installed (pending=0, unplaced=0)
        # or finished without eligible placement submissions need no repeated RCON surveys.
        self._observed_complete = set()
        self._ineligible_finished = set()
        self._selected_record = ContextVar('selected_invocation', default=None)
        self._pipe_transfer = ContextVar('pending_pipe_transfer', default=None)
        self._paired_mall = ContextVar('pending_paired_mall', default=None)
        self._check_directory()
        parents = []
        parent = self.directory
        while not parent.exists():
            parent = parent.parent
            parents.append(parent)
        self.directory.mkdir(parents=True, exist_ok=True)
        for parent in parents:
            descriptor = os.open(parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)

    def _check_directory(self):
        if any(path.is_symlink() for path in (self.directory, *self.directory.parents)):
            raise ReadbackRequired('Invocation directory crosses a symlink')

    def save(self, record):
        self._check_directory()
        path = self.directory / (record['operation_id'] + '.json')
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.directory,
                                             prefix='.' + path.name, delete=False) as handle:
                temporary = Path(handle.name)
                json.dump(record, handle, sort_keys=True, allow_nan=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
            if hasattr(os, 'O_DIRECTORY'):
                descriptor = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def begin(self, operation, params):
        self.require_clear()
        record = {'version': 1, 'episode_id': self.episode_id,
                  'operation_id': uuid.uuid4().hex, 'operation': operation, 'params': copy.deepcopy(params),
                  'scope': {'surface': 'nauvis', 'force': 'player'}, 'submissions': [], 'finished': False}
        self.save(record)
        return record

    @contextmanager
    def capture_submissions(self, record, bridge):
        """Bind selected submissions to a single durable invocation."""
        token = self._selected_record.set(record)
        original = bridge.build_layout
        bridge.build_layout = lambda authorization, plan, *args, **kwargs: self.submit(
            record, original, authorization, plan, *args, **kwargs)
        has_inline = hasattr(bridge, 'build_layout_inline')
        original_inline = bridge.build_layout_inline if has_inline else None
        if has_inline:
            bridge.build_layout_inline = lambda authorization, plan, *args, **kwargs: self.submit(
                record, original_inline, authorization, plan, *args, **kwargs)
        try:
            yield
        finally:
            bridge.build_layout = original
            if has_inline:
                bridge.build_layout_inline = original_inline
            self._selected_record.reset(token)

    @contextmanager
    def capture_pipe_transfer(self, bridge, plan, claim):
        """Retain the exact guarded promotion, including when upkeep selected it."""
        token = self._pipe_transfer.set({'plan_sha256': plan_sha256(plan), 'claim': claim})
        try:
            if self._selected_record.get() is not None:
                yield
            else:
                record = self.begin('maintain_pipe_transfer', {})
                with self.capture_submissions(record, bridge):
                    yield
                record['finished'] = True
                self.save(record)
        finally:
            self._pipe_transfer.reset(token)

    def record_pipe_claim_retirement(self, proof):
        """Persist the exact authorization before the ledger can reuse the project ID."""
        record = self._selected_record.get()
        if record is None:
            return False
        record.setdefault('pipe_claim_retirement_authorizations', []).append(copy.deepcopy(proof))
        self.save(record)
        return True

    @property
    def capturing_submissions(self):
        return self._selected_record.get() is not None

    def next_submission_ref(self):
        """Correlate a native marker with this invocation, never with a previous loan on that cell."""
        record = self._selected_record.get()
        if record is not None:
            return f"{record['operation_id']}.{len(record['submissions'])}"
        return None

    def acknowledged_submission(self, ref):
        """Read a returned plan from this episode only, after the normal uncertainty fence."""
        if not isinstance(ref, str) or not re.fullmatch(r'[0-9a-f]{32}\.(?:0|[1-9][0-9]{0,7})', ref):
            return None
        self.require_clear()
        operation, index = ref.split('.')
        cached = self._record_cache.get(operation + '.json')
        if not cached or cached[1].get('episode_id') != self.episode_id:
            return None
        submissions = cached[1]['submissions']
        if int(index) >= len(submissions):
            return None
        entry = submissions[int(index)]
        if entry['dispatch'] != 'returned' or not acknowledged_layout(entry.get('report')):
            return None
        return copy.deepcopy(entry['plan'])

    @contextmanager
    def capture_paired_mall(self, plan, **evidence):
        """Bind continuation evidence to an exact native submission."""
        token = self._paired_mall.set((plan_sha256(plan), evidence))
        try:
            yield
        finally:
            self._paired_mall.reset(token)

    def record_power_bridge_wait(self, target, submitted_hash):
        """Bind the acknowledged plan to the consumer that will retry it."""
        record = self._selected_record.get()
        record.setdefault('power_bridge_waits', []).append({
            'target': list(target), 'plan_sha256': submitted_hash,
        })
        self.save(record)

    def acknowledged_power_bridge_wait(self, surface, force, target):
        self.require_clear()
        candidates = []
        for _, record, _ in self._record_cache.values():
            if record['scope'] != {'surface': surface, 'force': force}:
                continue
            hashes = {wait['plan_sha256'] for wait in record.get('power_bridge_waits', ())
                      if wait['target'] == list(target)}
            if not hashes:
                continue
            for entry in record['submissions']:
                if plan_sha256(entry['plan']) not in hashes:
                    continue
                report = entry.get('report') or self._report(entry['receipt'])
                if acknowledged_layout(report):
                    candidates.append((report['tick'], entry['plan']))
        if candidates:
            return max(candidates, key=lambda pair: pair[0])[1]
        return None

    def _load_cached(self, path):
        stat = path.stat()
        key = (stat.st_mtime_ns, stat.st_size)
        cached = self._record_cache.get(path.name)
        if cached is not None and cached[0] == key:
            return cached[1], cached[2]
        record = decode_record(path.read_bytes(), path.name, self.episode_id)
        uncertain = (path.name == 'legacy-unknown.json'
                     or any(entry['dispatch'] != 'returned' for entry in record['submissions']))
        self._record_cache[path.name] = (key, record, uncertain)
        return record, uncertain

    def require_clear(self):
        try:
            self._check_directory()
            seen = set()
            for path in self.directory.iterdir():
                if path.is_symlink() or not path.is_file():
                    raise ValueError("unknown invocation provenance")
                seen.add(path.name)
                _record, uncertain = self._load_cached(path)
                if uncertain:
                    raise ValueError('unresolved submission provenance')
            if len(self._record_cache) > len(seen):
                for stale in set(self._record_cache) - seen:
                    self._record_cache.pop(stale, None)
        except (OSError, ValueError, TypeError) as error:
            raise ReadbackRequired("Invocation readback required; prior dispatch is unknown") from error

    def submit(self, record, call, authorization, plan, *args, **kwargs):
        self.require_clear()
        entry = {'authorization': copy.deepcopy(authorization), 'plan': copy.deepcopy(plan), 'dispatch': 'uncertain'}
        transfer = self._pipe_transfer.get()
        if transfer is not None and transfer['plan_sha256'] == plan_sha256(plan):
            entry['pipe_transfer'] = copy.deepcopy(transfer)
        mall = self._paired_mall.get()
        if mall is not None and mall[0] == plan_sha256(plan):
            entry.update(copy.deepcopy(mall[1]))
        record['submissions'].append(entry)
        self.save(record)  # Durable before dispatch, including an interrupted call.
        result = call(authorization, plan, *args, **kwargs)
        entry['dispatch'] = 'returned'
        if isinstance(result, dict):
            tick = result.get('tick')
            entry['receipt'] = f"inline:{tick}" if type(tick) is int else 'inline'
            entry['report'] = _compact_ack(result)
        else:
            entry['receipt'] = str(result)
            entry['report'] = self._report(entry['receipt'])
        self.save(record)
        return result

    def _report(self, receipt):
        """Retain the returned acknowledgement across checkpoint relocation."""
        if receipt == 'inline' or receipt.startswith('inline:'):
            return None
        try:
            path = Path(receipt)
            if path.is_symlink() or not path.resolve().is_relative_to(self.directory.parent.resolve()):
                return None
            return _compact_ack(_strict_json(path.read_text()))
        except (OSError, ValueError, TypeError):
            pass
        return None

    def returned_plans(self, *, include_operation=False, phase_prefixes=()):
        """Selected evidence, including construction waits; this never clears a fence."""
        self.require_clear()
        for path in sorted(self.directory.glob('*.json')):
            record, _uncertain = self._load_cached(path)
            for index, entry in enumerate(record['submissions']):
                if entry['dispatch'] == 'returned':
                    if phase_prefixes and not any(p['name'].startswith(phase_prefixes)
                                                  for p in entry['plan']['phases']):
                        continue
                    report = entry.get('report')
                    if report is None and 'pipe_transfer' not in entry:
                        report = self._report(entry['receipt'])
                    result = {"operation_id": record['operation_id'], "submission": index,
                              "plan": copy.deepcopy(entry['plan']),
                              "report": copy.deepcopy(report)}
                    if include_operation:
                        result.update(operation=record['operation'], params=copy.deepcopy(record['params']))
                    if 'pipe_transfer' in entry:
                        result['pipe_transfer'] = copy.deepcopy(entry['pipe_transfer'])
                    if 'paired_mall' in entry:
                        result['paired_mall'] = copy.deepcopy(entry['paired_mall'])
                    if 'paired_mall_commissioning' in entry:
                        result['paired_mall_commissioning'] = copy.deepcopy(entry['paired_mall_commissioning'])
                    yield result

    def has_acknowledged_construction_wait(self, owner, selected_hash, surface, force, *, reservation_owner):
        """Recognize hardware waiting under the same submitted owner and plan."""
        self.require_clear()
        for path in self.directory.glob('*.json'):
            record, _uncertain = self._load_cached(path)
            outcome = record.get('outcome')
            if (not record['finished'] or not isinstance(outcome, dict)
                    or outcome.get('code') not in {'infrastructure_construction_wait', 'construction_coverage_required'}
                    or not isinstance(details := outcome.get('details'), dict)
                    or record['scope'] != {'surface': surface, 'force': force}
                    or (details.get('owner'), details.get('plan_sha256')) != (owner, selected_hash)
                    or details.get('reservation_owner') != reservation_owner):
                continue
            submitted_hash = details.get('submitted_plan_sha256')
            if any(entry['dispatch'] == 'returned'
                   and acknowledged_layout(entry.get('report') or self._report(entry['receipt']))
                   and plan_sha256(entry['plan']) == submitted_hash for entry in record['submissions']):
                return True
        return False

    def observe(self, client):
        for path in sorted(self.directory.glob('*.json')):
            if path.name in self._observed_complete or path.name in self._ineligible_finished:
                continue
            try:
                record, _uncertain = self._load_cached(path)
                submissions = record['submissions']
                if (not record['finished'] or not submissions
                        or record.get('outcome', {}).get('code') not in {'submitted', 'prerequisite_advanced'}
                        or record['scope'] != {'surface': 'nauvis', 'force': 'player'}):
                    if record.get('finished'):
                        self._ineligible_finished.add(path.name)
                    continue
                totals = dict.fromkeys(('required', 'installed', 'pending', 'unplaced'), 0)
                for entry in submissions:
                    if entry['dispatch'] != 'returned':
                        raise ValueError('uncertain dispatch')
                    plan = entry['plan']
                    if plan.get("surface") != "nauvis" or plan.get("force") != "player":
                        raise ValueError("scope mismatch")
                    actions = [a for phase in plan['phases'] for a in phase['actions']]
                    if not actions or any(a.get('action_type') not in {'place_entity', 'place_ghost', 'place_tile_ghost'} for a in actions):
                        self._ineligible_finished.add(path.name)
                        raise ValueError('unsupported plan')
                    if any(a.get('surface', 'nauvis') != 'nauvis' or a.get('force', 'player') != 'player' for a in actions):
                        raise ValueError('scope mismatch')
                    survey = live_base.plan_construction_status(client, 'nauvis', 'player', plan)
                    for key in totals:
                        values = survey[key]
                        if not isinstance(values, dict) or any(type(n) is not int or n < 0 for n in values.values()):
                            raise ValueError('invalid survey')
                        totals[key] += sum(values.values())
                    names = set().union(*(survey[key] for key in totals))
                    if any(survey['required'].get(name, 0) != sum(
                            survey[key].get(name, 0) for key in ('installed', 'pending', 'unplaced'))
                           for name in names):
                        raise ValueError('inconsistent item survey')
                if not totals['required'] or totals['installed'] + totals['pending'] + totals['unplaced'] != totals['required']:
                    raise ValueError('incomplete survey')
                outcome = {'operation': record['operation'], 'construction': {**totals, 'missing': totals['unplaced']}}
                outcome['status'] = 'observed' if not totals['pending'] and not totals['unplaced'] else 'construction_pending'
                if outcome['status'] == 'observed':
                    self._observed_complete.add(path.name)
            except Exception:  # Unreadable or unsupported evidence stays unknown.
                continue
            yield record['operation_id'], outcome
