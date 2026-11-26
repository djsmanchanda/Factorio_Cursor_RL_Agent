#!/usr/bin/env python3
# Path: tools/git_hygiene_report.py | Purpose: Read-only report of unarchived unmerged branches, merged branches, dirty linked worktrees and missing worktree registrations.

"""Report git branch and worktree hygiene without changing anything.

AGENTS.md keeps ``main`` as the only long-lived branch: closed experiment arms
are merged with ``-s ours`` and tagged ``archive/<YYYYMMDD>/...`` before their
branch is deleted, and worktrees are snapshotted before removal. This report
lists what still needs that treatment:

  (a) local branches with commits outside ``--base`` and no ``archive/*`` tag at their tip,
  (b) local branches already contained in ``--base`` (safe to delete),
  (c) linked worktrees with uncommitted or untracked files,
  (d) worktree registrations whose directory is gone (``git worktree prune`` candidates).

It runs only read commands, with optional locks disabled so ``git status``
never rewrites an index. Usage::

    python tools/git_hygiene_report.py [--repo PATH] [--base main] [--json]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

DIRTY_SAMPLE = 10


def git(repo: Path, *args: str) -> str:
    # surrogateescape round-trips non-UTF-8 path bytes back to the filesystem unchanged.
    return subprocess.run(["git", "--no-optional-locks", "-C", str(repo), *args], check=True, capture_output=True,
                          text=True, errors="surrogateescape",
                          env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"}).stdout


def _worktree_records(repo: Path) -> list[dict[str, str]]:
    """`git worktree list --porcelain -z`: NUL-terminated attributes, an empty field ends a record.

    Unlike line porcelain, paths are never C-quoted, so spaces, quotes and non-ASCII survive.
    """
    records, current = [], {}
    for field in git(repo, "worktree", "list", "--porcelain", "-z").split("\0"):
        if not field:
            if current:
                records.append(current)
            current = {}
            continue
        key, _, value = field.partition(" ")
        current[key] = value
    if current:
        records.append(current)
    return records


def _archived_commits(repo: Path) -> set[str]:
    """Commits an archive/* tag points at (annotated tags peeled to their commit)."""
    lines = git(repo, "for-each-ref", "--format=%(objectname) %(*objectname)", "refs/tags/archive").splitlines()
    return {line.split()[-1] for line in lines if line.strip()}


def _branches(repo: Path, base: str, base_sha: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    archived = _archived_commits(repo)
    unarchived, merged = [], []
    # NUL-terminated fields: a worktree path may itself contain a newline. Each record still ends with
    # git's newline, which lands at the start of the next (newline-free) branch name.
    fields = git(repo, "for-each-ref", "--format=%(refname:short)%00%(objectname)%00%(worktreepath)%00",
                 "refs/heads").split("\0")
    for index in range(0, len(fields) - 2, 3):
        name, tip, worktree = fields[index].lstrip("\n"), fields[index + 1], fields[index + 2]
        if name == base:
            continue
        ahead = int(git(repo, "rev-list", "--count", f"{base_sha}..{tip}").strip())
        entry = {"branch": name, "tip": tip, "ahead_of_base": ahead, "worktree": worktree or None}
        if ahead == 0:
            merged.append(entry)
        elif tip not in archived:
            unarchived.append(entry)
    return unarchived, merged


def _worktrees(repo: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    dirty, missing = [], []
    for position, fields in enumerate(_worktree_records(repo)):
        if "worktree" not in fields:
            continue
        path = Path(fields["worktree"])
        entry = {"path": str(path), "head": fields.get("HEAD") or None,
                 "branch": fields.get("branch", "").removeprefix("refs/heads/") or None}
        if "prunable" in fields or not path.is_dir():
            missing.append({**entry, "reason": fields.get("prunable") or "directory missing",
                            "locked": "locked" in fields})
            continue
        if position == 0 or "bare" in fields:
            continue  # The main worktree is not a linked worktree.
        try:
            changes = [line for line in git(path, "status", "--porcelain=v1").splitlines() if line]
        except subprocess.CalledProcessError as error:
            dirty.append({**entry, "dirty_files": None, "error": (error.stderr or str(error)).strip()})
            continue
        if changes:
            dirty.append({**entry, "dirty_files": len(changes), "sample": changes[:DIRTY_SAMPLE]})
    return dirty, missing


def report(repo: Path, base: str = "main") -> dict[str, Any]:
    repo = Path(repo).resolve()
    base_sha = git(repo, "rev-parse", "--verify", f"{base}^{{commit}}").strip()
    unarchived, merged = _branches(repo, base, base_sha)
    dirty, missing = _worktrees(repo)
    return {"repo": str(repo), "base": base, "base_sha": base_sha,
            "unmerged_unarchived_branches": unarchived, "merged_branches": merged,
            "dirty_worktrees": dirty, "missing_worktrees": missing}


def render(data: dict[str, Any]) -> str:
    lines = [f"Git hygiene for {data['repo']} (base {data['base']} @ {data['base_sha'][:10]})"]
    sections = [
        ("Unmerged branches without an archive/* tag", data["unmerged_unarchived_branches"],
         lambda e: f"{e['branch']}  +{e['ahead_of_base']}  {e['tip'][:10]}" + (f"  [{e['worktree']}]" if e["worktree"] else "")),
        (f"Branches already contained in {data['base']}", data["merged_branches"],
         lambda e: f"{e['branch']}  {e['tip'][:10]}" + (f"  [{e['worktree']}]" if e["worktree"] else "")),
        ("Dirty linked worktrees", data["dirty_worktrees"],
         lambda e: f"{e['path']}  {e['branch'] or 'detached'}  "
                   + (f"{e['dirty_files']} files" if e["dirty_files"] is not None else f"unreadable: {e['error']}")),
        ("Missing or prunable worktree registrations", data["missing_worktrees"],
         lambda e: f"{e['path']}  {e['branch'] or 'detached'}  ({e['reason']}{', locked' if e['locked'] else ''})"),
    ]
    for title, entries, line in sections:
        lines.append(f"\n{title} ({len(entries)}):")
        lines += [f"  {line(entry)}" for entry in entries] or ["  none"]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--base", default="main")
    parser.add_argument("--json", action="store_true", help="Machine-readable output")
    args = parser.parse_args(argv)
    try:
        data = report(args.repo, args.base)
    except subprocess.CalledProcessError as error:
        print(f"git hygiene report failed: {(error.stderr or str(error)).strip()}", file=sys.stderr)
        return 2
    print(json.dumps(data, indent=2) if args.json else render(data))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
