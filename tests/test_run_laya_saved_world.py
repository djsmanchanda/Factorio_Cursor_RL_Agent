# Path: tests/test_run_laya_saved_world.py | Purpose: Protect declared runtime mod sets: 3-mod worlds require every mod, legacy 2-mod factories stay bootable.
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools import run_laya_saved_world as runner
from tools.laya_regression_scheduler import arm_runtime_mods
from training.laya_saved_world import SavedWorldError

pytestmark = pytest.mark.fast
ROOT = Path(__file__).resolve().parents[1]


def _mods(path: Path, *names: str) -> Path:
    for name in names:
        (path / name).mkdir(parents=True)
        (path / name / "control.lua").write_text("-- fixture\n")
        (path / name / "info.json").write_text("{}\n")
    return path


def test_three_mod_default_refuses_a_two_mod_snapshot_before_admission(tmp_path, monkeypatch):
    mods = _mods(tmp_path / "mods", "factorio_cursor_rl_agent", "factorio_training_lab")
    with pytest.raises(SavedWorldError, match=r"missing_runtime_mod: factorio_laya_agent .*mod set three-mod-v1; "
                                              r"available: factorio_cursor_rl_agent, factorio_training_lab"):
        runner.staged_mods(mods)
    assert runner.staged_mods(mods, "legacy-two-mod-v1") == runner.RUNTIME_MOD_SETS["legacy-two-mod-v1"]
    # A present but empty mod directory is refused by the files the server manager needs.
    (mods / "factorio_laya_agent").mkdir()
    with pytest.raises(SavedWorldError, match=r"missing_runtime_mod: factorio_laya_agent \(missing info.json, control.lua\)"):
        runner.staged_mods(mods)
    with pytest.raises(SavedWorldError, match="unsupported mod set"):
        runner.staged_mods(mods, "four-mod")
    # prepare() refuses before admission and before creating the world root.
    monkeypatch.setattr("tools.laya_admission.wait_for_admission", lambda *a, **k: pytest.fail("admitted"))
    root = ROOT / "data/laya-saved-world/pytest-missing-runtime-mod-never-created"
    source = tmp_path / "source.zip"
    source.write_bytes(b"save")
    args = SimpleNamespace(root=root, source_save=source, mods_source=mods, game_port=21900, rcon_port=21901)
    with pytest.raises(SavedWorldError, match="missing_runtime_mod"):
        runner.prepare(args)
    assert not root.exists()


def test_the_scheduler_reads_the_runner_declaration_it_will_stage():
    # The freeze validator and the runner share one declaration, and both real wrappers forward --mod-set.
    files = runner.REQUIRED_MOD_FILES
    for wrapper in ("tools/run_laya_clean.py", "tools/run_laya_mixed.py"):
        assert arm_runtime_mods(ROOT, None, wrapper) == (
            "three-mod-v1", ["factorio_cursor_rl_agent", "factorio_laya_agent", "factorio_training_lab"], files)
        assert arm_runtime_mods(ROOT, "legacy-two-mod-v1", wrapper) == (
            "legacy-two-mod-v1", ["factorio_cursor_rl_agent", "factorio_training_lab"], files)


def test_manager_derives_the_server_mod_flag_from_the_world_manifest(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setenv("LAYA_CHECKPOINT_RUNTIME_ROOT", str(tmp_path / "runtime"))
    monkeypatch.setattr(runner.subprocess, "run", lambda argv, **_: calls.append(argv) or SimpleNamespace(stdout=""))
    manifest = {"game_port": 21900, "rcon_port": 21901}
    for runtime_mods in (None, {"mod_set": "three-mod-v1", "mods": ["factorio_cursor_rl_agent", "factorio_laya_agent",
                                                                    "factorio_training_lab"]},
                         {"mod_set": "legacy-two-mod-v1", "mods": ["factorio_cursor_rl_agent", "factorio_training_lab"]}):
        (tmp_path / "manifest.json").write_text(json.dumps({**manifest, **({"runtime_mods": runtime_mods} if runtime_mods else {})}))
        runner.manager(tmp_path, "start")
    # Worlds prepared before the field existed staged three mods and keep doing so.
    assert ["--without-laya-mod" in argv for argv in calls] == [False, False, True]


def _frozen_world(tmp_path: Path, *mods: str) -> Path:
    frozen = tmp_path / "frozen"
    (frozen / "scripts").mkdir(parents=True)
    for script in ("manage_linux_deterministic_server.sh", "factorio_runtime_config.sh"):
        shutil.copy2(ROOT / "scripts" / script, frozen / "scripts" / script)
    folders = dict(runner.RUNTIME_MOD_SETS["three-mod-v1"])
    _mods(frozen, *(folders[name] for name in mods))
    runtime = tmp_path / "runtime"
    (runtime / "data/base").mkdir(parents=True)
    binary = runtime / "bin/x64/factorio"
    binary.parent.mkdir(parents=True)
    binary.write_text("#!/bin/sh\nexit 0\n")
    binary.chmod(0o755)
    (tmp_path / "baseline.zip").write_bytes(b"save")
    return frozen


def _bootstrap(tmp_path: Path, *flags: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(tmp_path / "frozen/scripts/manage_linux_deterministic_server.sh"), "bootstrap",
                           "--runtime-root", str(tmp_path / "runtime"), "--root", str(tmp_path / "server"),
                           "--fleet-mode", "--bootstrap-profile", "supplied-v1", "--game-port", "21900",
                           "--rcon-port", "21901", "--source-save", str(tmp_path / "baseline.zip"), *flags],
                          capture_output=True, text=True, timeout=60)


def _enabled(tmp_path: Path) -> list[str]:
    return [m["name"] for m in json.loads((tmp_path / "server/mods/mod-list.json").read_text())["mods"]][5:]


def test_legacy_two_mod_world_bootstraps_with_exactly_two_runtime_mods(tmp_path):
    _frozen_world(tmp_path, "factorio_cursor_rl_agent", "factorio_training_lab")
    result = _bootstrap(tmp_path, "--without-laya-mod")
    assert result.returncode == 0, result.stderr
    assert sorted(p.name for p in (tmp_path / "server/mods").iterdir() if p.is_dir()) == [
        "factorio_cursor_rl_agent", "factorio_training_lab"]
    assert _enabled(tmp_path) == ["factorio_cursor_rl_agent", "factorio_training_lab"]


def test_three_mod_world_still_requires_and_enables_the_laya_mod(tmp_path):
    _frozen_world(tmp_path, "factorio_cursor_rl_agent", "factorio_training_lab")
    result = _bootstrap(tmp_path)
    assert result.returncode != 0 and "Laya runtime mod source is missing" in result.stderr
    _mods(tmp_path / "frozen", "factorio_laya_agent")
    assert _bootstrap(tmp_path).returncode == 0
    assert _enabled(tmp_path) == ["factorio_cursor_rl_agent", "factorio_laya_agent", "factorio_training_lab"]


def _script(tmp_path: Path, action: str, *args: str) -> subprocess.CompletedProcess:
    # Point the canonical deterministic root into tmp_path so a refusal regression can never touch the real one.
    env = {**os.environ, "XDG_DATA_HOME": str(tmp_path / "xdg"), "HOME": str(tmp_path / "home")}
    return subprocess.run(["bash", str(tmp_path / "frozen/scripts/manage_linux_deterministic_server.sh"), action,
                           "--runtime-root", str(tmp_path / "runtime"), "--fleet-mode", "--bootstrap-profile",
                           "supplied-v1", "--game-port", "21900", "--rcon-port", "21901",
                           "--source-save", str(tmp_path / "baseline.zip"), *args],
                          capture_output=True, text=True, timeout=60, env=env)


def test_two_mod_mode_refuses_the_canonical_root_and_unsupported_actions(tmp_path):
    _frozen_world(tmp_path, "factorio_cursor_rl_agent", "factorio_training_lab")
    canonical = tmp_path / "xdg/factorio-rl/deterministic"
    canonical.mkdir(parents=True)
    (tmp_path / "alias").symlink_to(tmp_path / "xdg/factorio-rl")
    refusals = {
        "requires an explicit disposable --root": ("bootstrap", "--without-laya-mod"),
        "refuses the canonical deterministic root": ("bootstrap", "--without-laya-mod", "--root", str(canonical)),
        "refuses the canonical deterministic root: " + str(tmp_path / "alias/deterministic"):
            ("bootstrap", "--without-laya-mod", "--root", str(tmp_path / "alias/deterministic")),
        "refuses the canonical deterministic root: " + str(tmp_path / "xdg/factorio-rl/x/../deterministic"):
            ("bootstrap", "--without-laya-mod", "--root", str(tmp_path / "xdg/factorio-rl/x/../deterministic")),
        "supports only bootstrap, start, stop and status, not deploy-if-required":
            ("deploy-if-required", "--without-laya-mod", "--root", str(tmp_path / "server")),
        "supports only bootstrap, start, stop and status, not reset":
            ("reset", "--without-laya-mod", "--root", str(tmp_path / "server")),
    }
    for message, (action, *args) in refusals.items():
        result = _script(tmp_path, action, *args)
        assert result.returncode != 0 and message in result.stderr, (args, result.stderr)
    # Refused before any lifecycle action: nothing was written to either root.
    assert list(canonical.iterdir()) == [] and not (tmp_path / "server").exists()
    assert _script(tmp_path, "bootstrap", "--without-laya-mod", "--root", str(tmp_path / "server")).returncode == 0


def _tree(root: Path) -> dict[str, bytes | str]:
    return {str(p.relative_to(root)): (p.read_bytes() if p.is_file() else "dir")
            for p in sorted(root.rglob("*"))}


def test_two_mod_mode_refuses_a_mods_symlink_into_another_server(tmp_path):
    # $root/mods -> the deterministic server's mods would let two-mod mode delete its Laya mod.
    _frozen_world(tmp_path, "factorio_cursor_rl_agent", "factorio_training_lab")
    canonical = tmp_path / "xdg/factorio-rl/deterministic"
    _mods(canonical / "mods", "factorio_cursor_rl_agent", "factorio_laya_agent", "factorio_training_lab")
    (canonical / "mods/mod-list.json").write_text('{"mods":[]}\n')
    disposable = tmp_path / "server"
    disposable.mkdir()
    (disposable / "mods").symlink_to(canonical / "mods")
    before = _tree(canonical)
    for action in ("bootstrap", "start", "stop", "status"):
        result = _script(tmp_path, action, "--without-laya-mod", "--root", str(disposable))
        assert result.returncode != 0, result.stdout
        assert "refuses a mods directory outside the disposable root" in result.stderr, result.stderr
    assert _tree(canonical) == before
    assert [p.name for p in disposable.iterdir()] == ["mods"]
