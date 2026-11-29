# Path: tests/test_fix_history_inventory.py | Purpose: Check the fix-history inventory's denominator, cherry-pick grouping and lost-fix detection on a synthetic repository.

from __future__ import annotations

import ast
import os
import subprocess
from pathlib import Path

from tools import fix_history_inventory as inventory


def test_every_curated_history_link_names_an_existing_test():
    root = Path(__file__).resolve().parents[1]
    for ref in inventory.PROPERTY_FAMILIES | inventory.ADDITIONAL_PROPERTY_TESTS:
        path, _, name = ref.partition("::")
        module = ast.parse((root / path).read_text(encoding="utf-8"))
        tests = {node.name for node in module.body if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")}
        assert tests and (not name or name in tests), ref


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
        env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
             "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_AUTHOR_DATE": "2026-11-01T00:00:00+00:00",
             "GIT_COMMITTER_DATE": "2026-11-01T00:00:00+00:00", "HOME": str(repo),
             "PATH": os.environ.get("PATH", "/usr/bin:/bin")},
    ).stdout.strip()


def _commit(repo: Path, path: str, text: str, subject: str) -> str:
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    _git(repo, "add", path)
    _git(repo, "commit", "-q", "-m", subject)
    return _git(repo, "rev-parse", "HEAD")


def test_inventory_counts_groups_and_flags_a_fix_dropped_by_an_ours_merge(
    tmp_path: Path, monkeypatch,
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    base = "def area(box, direction):\n    return box\n"
    _commit(repo, "planners/geometry.py", base, "feat(geometry): add oriented areas")
    rotate = base + "    rotated_south_box = rotate_box_clockwise(box, turns=2)\n"

    _git(repo, "checkout", "-q", "-b", "arm")
    lost = _commit(repo, "planners/geometry.py", rotate, "fix(geometry): rotate south collision boxes")
    _git(repo, "checkout", "-q", "-b", "arm-copy", "main")
    copy = _commit(repo, "planners/geometry.py", rotate, "fix(geometry): rotate south boxes on the arm copy")
    _git(repo, "checkout", "-q", "main")
    _git(repo, "merge", "-q", "-s", "ours", "-m", "merge(history): record arm", "arm")
    kept = _commit(
        repo, "planners/belt_bridge.py", "def bridge():\n    reserved_endpoints = chest_and_inserter_tiles()\n",
        "fix(belt): keep bridge belts off their endpoints",
    )
    _commit(repo, "docs/notes.md", "notes\n", "docs: note a bug in the dashboard")
    snapshot = _git(repo, "commit-tree", _git(repo, "rev-parse", "HEAD^{tree}"), "-p", "HEAD", "-m",
                    "t3 checkpoint ref=refs/t3/checkpoints/x/turn/0")
    _git(repo, "update-ref", "refs/t3/checkpoints/x/turn/0", snapshot)
    _git(repo, "tag", "-a", "first", "-m", "direct tag", copy)
    _git(repo, "tag", "-a", "nested", "-m", "nested tag", "first")
    _git(repo, "tag", "-a", "tree", "-m", "tree tag", "HEAD^{tree}")
    _git(repo, "tag", "-d", "first")
    _git(repo, "branch", "-D", "arm-copy")
    monkeypatch.setitem(inventory.PROPERTY_FAMILIES, "synthetic suite", (lost, copy))
    monkeypatch.setitem(inventory.ADDITIONAL_PROPERTY_TESTS, "synthetic extra test", (kept,))

    report = inventory.build_report(repo)
    summary, den = report["summary"], report["summary"]["denominator"]

    def group_of(sha):
        return next(group for group in report["groups"] if sha in group["members"])

    assert den["universe_commits"] == 7
    assert (den["tool_snapshots"], den["merges"], den["authored_non_merge"]) == (1, 1, 5)
    assert (den["fix_commits_strict"], den["fix_commits_keyword"]) == (3, 1)
    # The arm copy shares the lost fix's patch id: one group, two members.
    assert den["fix_groups"] == 3
    lost_group = group_of(lost)
    assert sorted(lost_group["members"]) == sorted([lost, copy])
    assert lost_group["in_head_history"] and lost_group["retention"] == "absent" and lost_group["lost_candidate"]
    kept_group = group_of(kept)
    assert kept_group["retention"] == "retained" and not kept_group["lost_candidate"]
    assert kept_group["primary_category"] == "geometry.belt_routing"
    assert lost_group["primary_category"] == "geometry.collision_footprint"
    assert summary["lost_candidates"] == 1
    assert "lost: 1 groups" in inventory.render(report, "lost", 5)
    assert summary["refs"]["refs"] == 5
    assert summary["refs"]["commit_tips"] == 4
    assert summary["refs"]["non_commit_ref_names"] == ["refs/tags/tree"]
    coverage = summary["property_coverage"]
    assert coverage["groups_linked_to_four_modules"] == 1
    assert coverage["groups_covered"] == 2
    assert coverage["groups_unlinked"] == 1
    assert coverage["linked_groups_by_test"]["synthetic suite"] == 1
    assert coverage["linked_groups_by_test"]["synthetic extra test"] == 1


def test_subject_classification_separates_snapshots_merges_and_fix_classes() -> None:
    assert inventory.classify_subject("t3 checkpoint ref=refs/t3/x", ("a",)) == ("tool_snapshot", None)
    assert inventory.classify_subject("fix(RL mall): x", ("a", "b")) == ("merge", None)
    assert inventory.classify_subject("fix(RL mall): fund slots", ("a",)) == ("authored", "strict")
    assert inventory.classify_subject("feat: bootstrap pipeline fixes", ("a",)) == ("authored", "keyword")
    assert inventory.classify_subject("feat: prefix fixture", ("a",)) == ("authored", None)
    assert inventory.categorize("fix: something odd", ["README.txt"]) == []
