# Path: training/laya_mission_contract.py | Purpose: Validate a disposable Laya run's mission and budget against its frozen contract.
from dataclasses import replace
from datetime import datetime
import json
import math
import re
import subprocess
import time
from pathlib import Path

REQUIRED = {'research_select', 'research_labs', 'scale_production'}


def mission_settings(spec, arm, *, new=False, capability=None):
    config = (spec.get('arms') or {}).get(arm) or {}
    mode = config.get('objective_mode', spec.get('objective_mode'))
    target = config.get('research_target', spec.get('research_target'))
    if mode is None:
        if new and (spec.get('design') == 'mixed-start-v1' or target is not None):
            raise ValueError('configuration: objective_mode required for calibration or research target')
        return {'objective_mode': 'legacy_unspecified', 'research_target': target, 'operation_families': None}
    if mode not in ('measurement_only', 'research_completion'):
        raise ValueError('configuration: invalid objective_mode')
    if mode == 'measurement_only' and target is not None:
        raise ValueError('configuration: measurement_only cannot activate a research target')
    if capability is not None and mode not in capability.get('objective_modes', []):
        raise ValueError('unsupported capability: frozen runner cannot enforce objective_mode')
    if mode == 'research_completion':
        if not isinstance(target, str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,127}', target):
            raise ValueError('configuration: research_completion requires a nonempty research_target')
        if capability is not None and (mode not in capability.get('objective_modes', []) or
                                       capability.get('actions') != 'deterministic' or
                                       not REQUIRED <= set(capability.get('operation_families', []))):
            raise ValueError('unsupported capability: frozen runner lacks research completion operations')
    families = [] if mode == 'measurement_only' else capability.get('operation_families') if capability else None
    return {'objective_mode': mode, 'research_target': target, 'operation_families': families}


def frozen_capability(code, runner, python):
    code = Path(code).resolve()
    runner_path = (code / runner).resolve()
    try:
        runner_path.relative_to(code)
    except ValueError:
        raise ValueError('unsupported capability: runner outside frozen code') from None
    manifest = code / 'training/laya_mission_capabilities.py'
    if not runner_path.is_file() or not manifest.is_file():
        return {}
    try:
        result = subprocess.run([python, str(manifest), '--manifest'], cwd=code, capture_output=True,
                                text=True, timeout=10, check=True)
        data = json.loads(result.stdout)
        if not isinstance(data, dict) or data.get('version') != 1 or not isinstance(data.get('runners'), dict):
            return {}
        entry = data.get('runners', {}).get(runner)
        return entry if isinstance(entry, dict) else {}
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return {}


def validate_tick_limit(ticks):
    if ticks is not None and (type(ticks) is not int or ticks <= 0):
        raise ValueError("max_game_ticks must be a positive integer or null")


def positive_wall_seconds(seconds):
    try:
        return type(seconds) in (int, float) and seconds > 0 and math.isfinite(seconds)
    except OverflowError:
        return False


def campaign_cutoff(deadline):
    try:
        parsed = datetime.fromisoformat(deadline)
        if parsed.utcoffset() is not None:
            return parsed.timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        pass
    raise ValueError("campaign deadline must be an ISO 8601 timestamp with a time zone")


def validate_run_budget(ticks, wall_seconds, deadline, *, checkpoint=False):
    validate_tick_limit(ticks)
    if wall_seconds is not None and not positive_wall_seconds(wall_seconds):
        raise ValueError("wall budget must be finite and positive")
    if (deadline is not None or checkpoint) and wall_seconds is None:
        raise ValueError("campaign and coherent ops checkpoint runs require a finite positive wall budget")
    if checkpoint and ticks is None and deadline is None:
        raise ValueError("coherent ops checkpoints without a tick cap require a campaign deadline")
    if deadline is not None:
        return campaign_cutoff(deadline)
    return None


def configured_budget(settings, ticks, wall_seconds, deadline, *, explicit_null=False):
    """Apply CLI overrides while keeping a variant's existing tick cap explicit."""
    if deadline is not None and ticks is None and settings.max_game_ticks is not None:
        raise ValueError("campaign run cannot omit --max-game-ticks when its variant sets a tick cap")
    settings = replace(settings,
                       max_game_ticks=settings.max_game_ticks if ticks is None else ticks,
                       max_wall_seconds=settings.max_wall_seconds if wall_seconds is None else wall_seconds,
                       campaign_deadline=settings.campaign_deadline if deadline is None else deadline)
    if explicit_null and settings.max_game_ticks is None and settings.campaign_deadline is None:
        raise ValueError("explicit null max_game_ticks requires a campaign deadline")
    return settings


def run_budget(settings):
    return {"max_game_ticks": settings.max_game_ticks, "max_wall_seconds": settings.max_wall_seconds,
            "campaign_deadline": settings.campaign_deadline}


def wall_deadline(started, wall_seconds, cutoff, *, elapsed_before=0):
    active = math.inf if wall_seconds is None else started + (wall_seconds - elapsed_before)
    return active if cutoff is None else min(active, time.monotonic() + (cutoff - time.time()))
