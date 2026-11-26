# Path: tests/test_git_hygiene_report.py | Purpose: Verify the read-only git hygiene report finds each category in a real temporary repository and writes nothing.
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tools import git_hygiene_report as hygiene

pytestmark = pytest.mark.fast


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", *args],
                   cwd=cwd, check=True, capture_output=True)


def _commit(repo: Path, name: str) -> None:
    (repo / name).write_text(f"{name}\n")
    _git(repo, "add", name)
    _git(repo, "commit", "-qm", name)


def _git_state(repo: Path) -> dict[str, tuple[int, int]]:
    return {str(p.relative_to(repo)): (p.stat().st_size, p.stat().st_mtime_ns)
            for p in (repo / ".git").rglob("*") if p.is_file()}


def test_report_finds_each_hygiene_category_without_writing(tmp_path, capsys):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _commit(repo, "base.txt")
    _git(repo, "branch", "merged-topic")
    _git(repo, "checkout", "-qb", "feature")
    _commit(repo, "feature.txt")
    _git(repo, "checkout", "-qb", "archived-arm", "main")
    _commit(repo, "arm.txt")
    _git(repo, "tag", "-a", "archive/20261127/cohort/c1/archived-arm", "-m", "closed cohort arm")
    _git(repo, "checkout", "-q", "main")
    for name in ("wt-dirty", "wt-clean", "wt-gone"):
        _git(repo, "worktree", "add", "-q", "-b", f"{name}-branch", str(tmp_path / name))
    (tmp_path / "wt-dirty/base.txt").write_text("edited\n")
    (tmp_path / "wt-dirty/untracked.txt").write_text("new\n")
    shutil.rmtree(tmp_path / "wt-gone")
    before = _git_state(repo)

    data = hygiene.report(repo, "main")

    assert [e["branch"] for e in data["unmerged_unarchived_branches"]] == ["feature"]
    assert data["unmerged_unarchived_branches"][0]["ahead_of_base"] == 1
    assert sorted(e["branch"] for e in data["merged_branches"]) == [
        "merged-topic", "wt-clean-branch", "wt-dirty-branch", "wt-gone-branch"]
    assert [(Path(e["path"]).name, e["branch"], e["dirty_files"]) for e in data["dirty_worktrees"]] == [
        ("wt-dirty", "wt-dirty-branch", 2)]
    assert [(Path(e["path"]).name, e["branch"]) for e in data["missing_worktrees"]] == [("wt-gone", "wt-gone-branch")]
    assert _git_state(repo) == before, "the report must not touch refs, indexes or worktree metadata"

    assert hygiene.main(["--repo", str(repo), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["missing_worktrees"][0]["branch"] == "wt-gone-branch"
    assert hygiene.main(["--repo", str(tmp_path / "wt-clean")]) == 0  # Runs from a linked worktree too.
    text = capsys.readouterr().out
    assert "Unmerged branches without an archive/* tag (1):\n  feature  +1" in text
    assert "Dirty linked worktrees (1):" in text and "Missing or prunable worktree registrations (1):" in text
    assert hygiene.main(["--repo", str(repo), "--base", "no-such-base"]) == 2


def test_worktree_paths_line_porcelain_cannot_carry_are_read_exactly(tmp_path):
    # Line porcelain either C-quotes such paths (older git) or splits them at the newline (git 2.56);
    # the -z form carries them verbatim, so none is mangled or falsely reported missing.
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _commit(repo, "base.txt")
    dirty, gone = tmp_path / 'wt "quoted"\nünï space', tmp_path / "wt-gone “ä”\ttab"
    _git(repo, "worktree", "add", "-q", "-b", "quoted", str(dirty))
    _git(repo, "worktree", "add", "-q", "-b", "gone", str(gone))
    lines = subprocess.run(["git", "worktree", "list", "--porcelain"], cwd=repo, capture_output=True, text=True).stdout
    assert str(dirty) not in [line.removeprefix("worktree ") for line in lines.splitlines()]
    (dirty / "untracked.txt").write_text("new\n")
    shutil.rmtree(gone)

    data = hygiene.report(repo, "main")

    assert [(e["path"], e["branch"], e["dirty_files"]) for e in data["dirty_worktrees"]] == [(str(dirty), "quoted", 1)]
    assert [(e["path"], e["branch"]) for e in data["missing_worktrees"]] == [(str(gone), "gone")]
