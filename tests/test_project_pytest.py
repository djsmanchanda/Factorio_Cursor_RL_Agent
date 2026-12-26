# Path: tests/test_project_pytest.py | Purpose: Check pytest launch behavior in simulated worktrees.
import os
from pathlib import Path
import shutil
import subprocess

import pytest

LAUNCHER = Path(__file__).resolve().parents[1] / "scripts" / "project_pytest.sh"


def _executable(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture
def worktrees(tmp_path, monkeypatch):
    checkout = tmp_path / "selected checkout"
    main = tmp_path / "main checkout"
    main.mkdir()
    launcher = checkout / "scripts" / LAUNCHER.name
    launcher.parent.mkdir(parents=True)
    shutil.copy(LAUNCHER, launcher)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    monkeypatch.setenv("MAIN", str(main))
    _executable(tmp_path / "git", r"""
[ "$*" = "worktree list --porcelain -z" ] || exit 2
printf 'worktree %s\0HEAD abc\0\0worktree %s\0HEAD def\0\0' "$MAIN" "$PWD"
exit "${FAKE_GIT_EXIT:-0}"
""")
    return checkout, main, launcher


@pytest.mark.parametrize("local", [True, False], ids=["local", "main"])
def test_runs_once_from_selected_checkout(worktrees, local):
    checkout, main, launcher = worktrees
    python = Path(".venv/bin/python")
    recorder = 'printf "%s\\n" "$0" "$PWD" "$@"\nexit 5\n'
    _executable(main / python, recorder)
    if local:
        _executable(checkout / python, recorder)
    args = ["tests/example.py::test_case[1]", "-k", "one or two", "-x"]
    result = subprocess.run([launcher, *args], cwd=main, capture_output=True, text=True)
    assert result.returncode == 5, result.stderr
    assert result.stdout.splitlines() == [
        str((checkout if local else main) / python), str(checkout), "-m", "pytest", *args,
    ]
    assert (checkout / ".venv").exists() == local


@pytest.mark.parametrize("reason", ["missing", "broken-local", "git-failed"])
def test_missing_interpreter_fails_closed(worktrees, monkeypatch, reason):
    checkout, main, launcher = worktrees
    if reason == "broken-local":
        (checkout / ".venv").mkdir()
    if reason == "git-failed":
        monkeypatch.setenv("FAKE_GIT_EXIT", "1")
    if reason != "missing":
        _executable(main / ".venv/bin/python", "exit 0\n")
    for name in ("python", "python3", "pytest"):
        _executable(main.parent / name, "exit 0\n")
    result = subprocess.run([launcher], cwd=checkout, capture_output=True, text=True)
    assert result.returncode == 127
    assert ".venv/bin/python" in result.stderr
