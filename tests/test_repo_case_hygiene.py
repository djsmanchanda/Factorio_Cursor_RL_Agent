# Path: tests/test_repo_case_hygiene.py
# Purpose: Keep repository paths distinct under case-insensitive checkouts (no two paths differ only by ASCII case).
import shutil
import subprocess
from collections import defaultdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _repository_paths() -> set[str]:
    """Tracked and unignored untracked files that exist now, plus every parent directory.

    Reading the working tree (not just the index) catches an uncommitted rename in either direction.
    """
    if shutil.which("git") is None or not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT, check=True, capture_output=True,
    ).stdout.decode("utf-8", "surrogateescape").split("\0")
    paths: set[str] = set()
    for name in filter(None, listed):
        path = ROOT / name
        if not (path.exists() or path.is_symlink()):  # a dangling symlink is still a path
            continue
        parts = name.split("/")
        paths.update("/".join(parts[:end]) for end in range(1, len(parts) + 1))
    return paths


def _case_collisions(paths: set[str]) -> list[list[str]]:
    groups: dict[str, list[str]] = defaultdict(list)
    for path in paths:
        groups[path.lower()].append(path)
    return sorted(sorted(group) for group in groups.values() if len(group) > 1)


def test_collision_finder_reports_directories_that_differ_only_by_case():
    paths = {"Helper_Agent", "Helper_Agent/README.md", "helper_agent", "helper_agent/cli.py", "docs"}
    assert _case_collisions(paths) == [["Helper_Agent", "helper_agent"]]


def test_no_two_repository_paths_differ_only_by_case():
    assert _case_collisions(_repository_paths()) == []
