# Path: tools/qualify_managed_drill_binding.py | Purpose: Run the bot-build ownership probe in a fresh offline Factorio save.

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_MOD_NAME = "managed_drill_binding_probe"
_PLACEMENT_BRANCH = 'elseif action.action_type == "place_ghost" then'
_GHOST_SUCCESS = "            counts.placed_ghosts = counts.placed_ghosts + 1"


def prepare_probe(mods: Path) -> str:
    """Instrument only the successful creation branch in a disposable copy."""
    mod = mods / f"{_MOD_NAME}_0.1.0"
    mod.mkdir(parents=True)
    source = _ROOT / "factorio_mod"
    executor = (source / "layout_executor.lua").read_bytes()
    text = executor.decode("utf-8")
    if text.count(_PLACEMENT_BRANCH) != 1:
        raise RuntimeError("Could not identify the production place_ghost branch")
    prefix, branch = text.split(_PLACEMENT_BRANCH, 1)
    body, following = branch.split('elseif action.action_type == "place_entity" then', 1)
    if body.count(_GHOST_SUCCESS) != 1:
        raise RuntimeError("Could not identify a newly accepted ghost placement")
    hook = '            binding_probe.observe_created_ghost(ghost)'
    body = body.replace(_GHOST_SUCCESS, f"{hook}\n{_GHOST_SUCCESS}")
    instrumented = (
        'local binding_probe = require("managed_drill_binding")\n'
        + prefix + _PLACEMENT_BRANCH + body
        + 'elseif action.action_type == "place_entity" then' + following
        + "\nreturn execute_build_plan\n"
    )
    (mod / "layout_executor.lua").write_text(instrumented, encoding="utf-8")
    for name in ("sandbox_shared.lua", "logistic_sections.lua", "trash_requesters.lua", "cell_release.lua"):
        shutil.copyfile(source / name, mod / name)
    shutil.copyfile(
        _ROOT / "tests" / "fixtures" / "managed_drill_binding.lua", mod / "managed_drill_binding.lua",
    )
    (mod / "control.lua").write_text(
        'require("managed_drill_binding").install(require("layout_executor"))\n',
        encoding="utf-8",
    )
    (mod / "info.json").write_text(json.dumps({
        "name": _MOD_NAME,
        "version": "0.1.0",
        "title": "Managed drill binding qualification",
        "author": "Factorio Cursor RL Agent",
        "factorio_version": "2.1",
        "dependencies": ["base >= 2.1.0"],
    }), encoding="utf-8")
    (mods / "mod-list.json").write_text(json.dumps({
        "mods": [{"name": name, "enabled": True} for name in ("base", _MOD_NAME)],
    }), encoding="utf-8")
    return hashlib.sha256(executor).hexdigest()


def _run(command: list[str], workdir: Path) -> str:
    result = subprocess.run(
        command, cwd=workdir, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, timeout=90, check=False,
    )
    if result.returncode:
        detail = "\n".join(result.stdout.splitlines()[-35:])
        raise RuntimeError(f"Factorio exited with status {result.returncode}\n{detail}")
    return result.stdout


def qualify(factorio: Path, read_data: Path) -> dict:
    with tempfile.TemporaryDirectory(prefix="managed-drill-binding-") as temporary:
        root = Path(temporary)
        mods, config, save = root / "mods", root / "config.ini", root / "probe.zip"
        write_data = root / "game"
        write_data.mkdir()
        executor_sha256 = prepare_probe(mods)
        config.write_text(
            f"[path]\nread-data={read_data}\nwrite-data={write_data}\n", encoding="utf-8",
        )
        common = [str(factorio), "--config", str(config), "--mod-directory", str(mods)]
        _run([*common, "--create", str(save)], root)
        benchmark = _run([*common, "--benchmark", str(save), "--benchmark-ticks", "1500"], root)
        report_path = write_data / "script-output" / "managed-drill-binding.json"
        if not report_path.is_file():
            detail = "\n".join(benchmark.splitlines()[-35:])
            raise RuntimeError(f"Factorio produced no bot-build qualification report\n{detail}")
        report = json.loads(report_path.read_text(encoding="utf-8"))
        report["layout_executor_sha256"] = executor_sha256
        return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--factorio", required=True, type=lambda path: Path(path).resolve())
    parser.add_argument("--read-data", required=True, type=lambda path: Path(path).resolve())
    args = parser.parse_args()
    if not (args.read_data / "base").is_dir() or not (args.read_data / "core").is_dir():
        parser.error("--read-data must contain Factorio's base and core directories")
    try:
        report = qualify(args.factorio, args.read_data)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        print(error, file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    if report["status"] in {"incomplete_bot_builds", "expected_event_tags_missing"}:
        return 2
    return 0 if report["qualified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
