#!/usr/bin/env python3
# Path: tools/fix_history_inventory.py | Purpose: Read-only inventory of fix commits across all reachable history, with an explicit denominator, cherry-pick groups, categories, HEAD retention and property-suite mapping.

"""Inventory historical fixes so invariants can be chosen from evidence.

Definitions, all reported with their counts:

* universe: every commit reachable from one snapshot of ``git for-each-ref``
  (every namespace; annotated tags peeled; refs naming trees are counted and
  excluded). Detached worktree tips and reflogs enter only if reachable from
  those refs. Concurrent commits after the snapshot are outside the universe.
* tool snapshot: a T3 checkpoint commit (``t3 checkpoint ref=...`` subject).
  These are worktree captures, not authored changes, and leave the denominator.
* strict fix: a non-merge authored commit whose conventional type is ``fix``.
* keyword fix: any other non-merge authored commit whose subject says fix, bug,
  regression, hotfix or repair.
* group: fixes joined by ``git patch-id --stable`` or by identical subject, so
  a fix cherry-picked onto several arm branches counts once.
* code retention: the share of a group's substantive added code lines (``.py``
  and ``.lua`` outside ``tests/``) still present in the same file at ``--head``,
  counted only over files that still exist (``file_gone`` when none do: the
  module was moved or archived). A fix that is an ancestor of ``--head`` yet
  retains almost none of its code in a living file is a *lost candidate* (for
  example, content dropped by an ``-s ours`` merge, or a later rewrite).

Subjects are a lower bound on fixes: a fix folded into a feat or refactor commit
without a keyword is invisible here, and retention is textual, so a later
refactor can lower it without losing behaviour. Categories are subject/path
heuristics; every rule that matched is recorded so a reader can audit it.

Usage::

    python tools/fix_history_inventory.py [--repo .] [--head HEAD] [--json OUT]
        [--list unmapped|lost|uncovered] [--limit 20]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

SNAPSHOT_SUBJECT = re.compile(r"^(T3 Code )?t3 checkpoint ref=")
CONVENTIONAL = re.compile(r"^(?P<type>[a-z]+)(?:\((?P<scope>[^)]*)\))?!?:\s")
FIX_KEYWORD = re.compile(r"\b(fix(e[sd])?|bug(s|fix)?|regression|hotfix|repair(s|ed)?)\b", re.IGNORECASE)
CODE_SUFFIXES = (".py", ".lua")
MIN_SUBSTANTIVE = 12
RETAINED, ABSENT = 0.75, 0.25

# (category, subject pattern, path pattern). A rule matches on either. Order is
# the primary-category priority: geometry first, then resources, then control
# flow, then operations. Paths are repository-relative.
CATEGORY_RULES: tuple[tuple[str, str, str], ...] = (
    ("geometry.belt_routing",
     r"\bbelts?\b|underground|detour|splitter|\broute[sd]?\b|routing|haul",
     r"^planners/(belt_bridge|item_routing|transport_occupancy)\.py$|^orchestrator/stage_transport\.py$"),
    ("geometry.collision_footprint",
     r"collision|footprint|overlap|occupan|clearance|preflight|\btiles?\b|rotat|orientation|centre|center",
     r"^planners/(plan_validation|preflight|infrastructure_geometry)\.py$|^factorio_mod/layout_executor\.lua$"),
    ("geometry.power",
     r"\bpoles?\b|substation|\bwires?\b|\bpower\b|electric|accumulator|steam",
     r"^orchestrator/(power_district|pole_obstruction|pole_relocation)\.py$"),
    ("fluids",
     r"\bpipes?\b|fluid|\bpumps?\b|refiner|\boil\b|crude|pumpjack|offshore",
     r"^planners/(fluid_\w+|pipe_bridge|refinery_\w+|pumpjack_siting)\.py$|^orchestrator/(oil_transaction|refinery_state)\.py$"),
    ("logistics_bots",
     r"roboport|logistic|\bbots?\b|robot|requester|provider|construction coverage",
     r"^orchestrator/(roboport_placement|logistic_chest_budget|construction_coverage)\.py$"),
    ("stock_reservations",
     r"reserv|\bstock|\bloans?\b|borrow|ration|\bfund|\bbills?\b|earmark|\bkits?\b|shortfall|shortage|inventory",
     r"^orchestrator/(material_reservations|construction_stock)\.py$"),
    ("mall",
     r"\bmall\b|\bcells?\b|\bslots?\b",
     r"^orchestrator/(mall_\w+|finite_mall|parts_mall)\.py$|^planners/(mall_layout|quad_mall_layout|laya_quad_cell)\.py$"),
    ("production_research",
     r"research|science|\blabs?\b|recipe|furnace|smelt|assembler|drill|\bmines?\b|\bores?\b|steel|circuit|plastic",
     r"^orchestrator/(research_\w+|dedicated_science|stage_extraction|stage_chemical)\.py$"),
    ("decision_progress",
     r"stall|progress|\bmenu\b|option|decision|phase|\bgates?\b|\bdefer|\bwaits?\b|priority|bottleneck|\bstage\b|"
     r"resum|blocked build|retr(y|ies)",
     r"^orchestrator/laya_\w+\.py$|^training/laya_(clean|ops)_runner\.py$"),
    ("milestones_evidence",
     r"milestone|checkpoint|\bC\d\b|acceptance|evidence|predicate|report|telemetry|metric|ledger|outcome",
     r"^orchestrator/(checkpoint_\w+|production_acceptance|chain_telemetry)\.py$"),
    ("campaign_ops",
     r"cohort|\bports?\b|freeze|frozen|restart|runner|systemd|coordinator|dashboard|replay|campaign|scheduler|"
     r"admission|worker|\bhost\b|deploy|\bsaves?\b|rcon|\bmods?\b|timeout|deadline",
     r"^tools/laya_\w+\.py$|^systemd/|^scripts/"),
    ("training_rl",
     r"\btraining\b|reward|\bpolicy\b|\bppo\b|curriculum|episode|surrogate",
     r"^training/(?!laya_)"),
)
_COMPILED_RULES = tuple(
    (name, re.compile(subject, re.IGNORECASE), re.compile(path)) for name, subject, path in CATEGORY_RULES
)

# Property families in tests/ that generalise specific historical fixes. Keys
# name the test module; values are commit-hash prefixes the family subsumes.
PROPERTY_FAMILIES: dict[str, tuple[str, ...]] = {
    "tests/test_property_belt_bridges.py": (
        "9033d4bc",  # never emit a severed belt route
        "f02e1ab2",  # turn belt corners the right way
        "6fe6aa22",  # route belts around what they cannot tunnel under
        "32b81d82",  # route stage-to-stage belts around what is actually there
        "33e75883",  # preserve source belt direction on conversion feeds
        "1e10b676",  # keep chest bridge belts clear of their endpoints
        "2fa32559",  # preserve chest endpoints and cap routed belt detours
        "aed6615b",  # route ore hauls around existing infrastructure
    ),
    "tests/test_property_collision_rotation_lua.py": (
        "c37ff36e",  # atomic preflight rotates south and west collision boxes
        "5b65dea0",  # rotate asymmetric collision boxes in every cardinal direction
        "db67bff8",  # restore offshore pump rotation in the merged pack
    ),
    "tests/test_property_footprints.py": (
        "0f65b598",  # match line power readback to native tile centres
    ),
    "tests/test_property_port_ranges.py": (
        "03461efd",  # keep cohort ports below the ephemeral range
        "dd76e70a",  # apply the ephemeral-port guard at freeze time
        "e82c5c15",  # apply the ephemeral-port guard at freeze time (arm copy)
    ),
}

ADDITIONAL_PROPERTY_TESTS: dict[str, tuple[str, ...]] = {
    "tests/test_property_campaign_accounting.py::"
    "test_campaign_lifecycle_journal_and_accounting_match_reference": ("53047ae1", "1b2b69c6", "e1d5e5bb", "e7d52c54", "1eb0e9e3"),
    "tests/test_property_campaign_accounting.py::"
    "test_waiting_campaign_heartbeats_only_after_interval": ("4c6f6792",),
    "tests/test_property_campaign_accounting.py::"
    "test_predecessor_closure_matches_ownership_model_exhaustively": ("53047ae1", "23a17d58", "0a29ae4d"),
    "tests/test_property_campaign_accounting.py::"
    "test_legacy_journal_import_preserves_plan_and_blocks_missing_rows": ("e1d5e5bb",),
    "tests/test_property_campaign_accounting.py::"
    "test_planned_job_accounting_conserves_denominator_and_tristate_totals": ("06fed000",),
    "tests/test_property_campaign_accounting.py::"
    "test_host_slot_accounting_and_world_liveness_exhaust_single_job_table": ("e9893836", "c2ee6a2b", "238a186e", "3481fcba"),
    "tests/test_property_campaign_accounting.py::"
    "test_host_slot_accounting_agrees_across_generated_multi_cohort_registries": ("3481fcba",),
    "tests/test_property_campaign_accounting.py::"
    "test_cleaned_dynamic_predecessor_accepts_reused_ports": ("1def9b47",),
    "tests/test_dedicated_science.py::"
    "test_outlet_depends_on_acknowledged_hardware_at_every_stage": ("811dacaa",),
    "tests/test_fluid_systems.py::"
    "test_pipeline_span_matches_occupied_tiles_at_each_axis_boundary": ("371d026e",),
    "tests/test_science_feedstocks_native.py::"
    "test_engine_mines_smelts_and_pipes_and_refuses_broken_sources": ("449c4036",),
    "tests/test_science_feedstocks.py::"
    "test_sulfur_retries_sites_on_the_source_side_of_terrain": ("92991d96",),
    "tests/test_science_feedstocks.py::"
    "test_branch_uses_the_connected_trunks_remaining_span": ("92991d96",),
    "tests/test_science_feedstocks.py::"
    "test_sulfur_pipes_leave_a_straight_belt_exit": ("1427b50d",),
    "tests/test_science_feedstocks.py::"
    "test_drill_survey_skips_sites_with_a_blocked_second_outlet_tile": ("e7d68e46",),
    "tests/test_laya_ops_checkpoint.py::"
    "test_ops_session_recovers_strict_evidence_and_keeps_missing_history_unknown": ("dc0a2f92",),
    "tests/test_laya_ops_checkpoint.py::"
    "test_ops_round_trip_retains_more_than_512_invocation_receipts": ("ea2069b0",),
    "tests/test_laya_ops_runner.py::"
    "test_owned_science_feedstock_installs_reset_stall_guard_without_false_progress": ("b563ef83",),
    "tests/test_transport_occupancy.py::"
    "test_typed_route_replays_the_required_side_lane_under_a_small_search_budget": ("bb79ce67",),
    "tests/test_checkpoint_milestones.py::"
    "test_c9_is_never_earned_from_a_level_already_complete_at_the_baseline": ("cbe4d1a6",),
    "tests/test_laya_research.py::"
    "test_repeatable_level_transition_counts_real_progress_across_reset": ("cbe4d1a6",),
    "tests/test_dedicated_science.py::"
    "test_mall_pipe_order_uses_its_own_cell_while_belt_row_feeds_engines": ("e807abaf", "3a06e407"),
    "tests/test_property_material_ledger.py::"
    "test_dependency_budget_and_multi_claimant_allocation_match_reference": ("12cd4519", "a6568b75", "3f79d9e4", "599474b9"),
    "tests/test_property_material_ledger.py::"
    "test_compact_cell_booking_supersession_and_dispatch_fence_match_reference": ("0658c5f1", "2594b75a", "c79605f5"),
    "tests/test_laya_ops_slot_claim_demand.py::"
    "test_shortfall_menu_aggregation_and_retirements_match_reference": (
        "515b5db1", "93ca905c", "06fe4ca0", "4e433f62", "56eb3d5f", "8ccdbfbd", "7284b4e0", "c79605f5",
    ),
    "tests/test_laya_ops_slot_claim_demand.py::"
    "test_imported_standing_mall_exposure_matches_reference": ("167f8e5d", "c79605f5"),
    "tests/test_property_material_ledger.py::"
    "test_material_ledger_lifecycle_matches_reference": ("9de56e38", "2c478bdb"),
    "tests/test_property_material_ledger.py::"
    "test_fundable_bill_survives_foreign_partial_demand": ("03bbf7d2",),
    "tests/test_reservation_modernization_levers.py::"
    "test_partial_installation_credit_is_conserved_across_repeated_surveys_and_reload": ("9de56e38",),
    "tests/test_material_reservations.py::"
    "test_failed_atomic_replace_preserves_the_ledger_and_allows_the_same_retry": ("2c478bdb",),
    "tests/test_material_reservations.py::"
    "test_hypothetical_stock_never_spends_another_projects_hold_or_mutates_the_episode": ("caea047f",),
    "tests/test_extraction_separation.py::"
    "test_collector_survey_contains_every_placement_across_the_reserved_strip": ("9811e953",),
    "tests/test_mining_site_batch.py::"
    "test_future_reservation_limits_both_search_paths_before_native_obstruction": ("6e4b6f55",),
    "tests/test_cohesive_smelter_expansion.py::"
    "test_replacement_and_ore_interface_preserve_every_foreign_occupant": ("bf105203",),
    "tests/test_underground_pairing_native.py::test_factorio_2125_underground_pairing": ("5ed5efb0",),
    "tests/test_property_belt_bridges.py::test_bridge_delivers_or_refuses": ("d1835abd",),
    "tests/test_property_collision_rotation_lua.py::"
    "test_atomic_placement_reuses_snapped_identity_and_explicit_actions_keep_exact_positions": ("d1835abd",),
    "tests/test_laya_ops_checkpoint.py::"
    "test_checkpoint_encoding_preserves_tuple_keys_sets_and_evaluator_types": ("ebb543ed",),
}


def git(repo: Path, *args: str, stdin: str | None = None) -> str:
    return subprocess.run(
        ["git", "--no-optional-locks", "-C", str(repo), *args], input=stdin, check=True,
        capture_output=True, text=True, errors="surrogateescape",
        env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
    ).stdout


@dataclass
class Commit:
    sha: str
    parents: tuple[str, ...]
    date: str
    subject: str
    kind: str = ""
    fix: str | None = None  # "strict", "keyword" or None
    files: tuple[str, ...] = ()
    patch_id: str | None = None
    added: dict[str, list[str]] = field(default_factory=dict)


def classify_subject(subject: str, parents: Sequence[str]) -> tuple[str, str | None]:
    """Return (kind, fix class) for one commit subject."""
    if SNAPSHOT_SUBJECT.match(subject):
        return "tool_snapshot", None
    if len(parents) > 1:
        return "merge", None
    match = CONVENTIONAL.match(subject)
    if match and match.group("type") == "fix":
        return "authored", "strict"
    if FIX_KEYWORD.search(subject) and not subject.startswith("Revert"):
        return "authored", "keyword"
    return "authored", None


def categorize(subject: str, files: Iterable[str]) -> list[str]:
    """Every category whose subject or path rule matches, in priority order."""
    files = list(files)
    return [
        name for name, subject_rule, path_rule in _COMPILED_RULES
        if subject_rule.search(subject) or any(path_rule.search(path) for path in files)
    ]


def substantive(line: str) -> str | None:
    """A normalised added line worth looking for later, or None."""
    text = line.strip()
    if len(text) < MIN_SUBSTANTIVE or text.startswith(("#", "--", '"""', "'''")):
        return None
    if not re.search(r"[A-Za-z_]{3}", text):
        return None
    return text


def is_code_path(path: str) -> bool:
    return path.endswith(CODE_SUFFIXES) and not path.startswith(("tests/", "data/", "docs/"))


def retention(added: dict[str, list[str]], head_lines: dict[str, set[str] | None]) -> tuple[float | None, int]:
    """Share of substantive added code lines, in files still at HEAD, that are still present.

    Returns (None, n) when the fix added n code lines but none of their files survive.
    """
    total = living = present = 0
    for path, lines in added.items():
        if not is_code_path(path):
            continue
        current = head_lines.get(path)
        total += len(lines)
        if current is None:
            continue
        living += len(lines)
        present += sum(line in current for line in lines)
    return (present / living if living else None), total


def verdict(value: float | None, code_lines: int = 0) -> str:
    if value is None:
        return "file_gone" if code_lines else "no_code"
    if value >= RETAINED:
        return "retained"
    return "absent" if value < ABSENT else "partial"


def snapshot_refs(repo: Path) -> tuple[list[str], dict[str, Any]]:
    """Commit tips of every ref at one instant, with a digest of the snapshot."""
    raw = git(repo, "for-each-ref", "--format=%(objectname) %(objecttype) %(*objectname) %(*objecttype) %(refname)")
    tips: set[str] = set()
    namespaces: Counter[str] = Counter()
    non_commit = []
    lines = sorted(line for line in raw.splitlines() if line.strip())
    for line in lines:
        oid, kind, peeled, peeled_kind, name = line.split(" ", 4)
        target = oid if kind == "commit" else peeled if peeled_kind == "commit" else None
        if peeled_kind == "tag":
            # for-each-ref exposes only the first level of a nested tag.
            target = git(repo, "rev-parse", "--quiet", "--verify", f"{oid}^{{}}").strip()
            if git(repo, "cat-file", "-t", target).strip() != "commit":
                target = None
        if target is None:
            non_commit.append(name)
            continue
        tips.add(target)
        namespaces["/".join(name.split("/")[:3]) if name.startswith("refs/t3/") else "/".join(name.split("/")[:2])] += 1
    digest = hashlib.sha256("\n".join(lines).encode()).hexdigest()
    return sorted(tips), {
        "refs": len(lines), "commit_tips": len(tips), "non_commit_refs": len(non_commit),
        "non_commit_ref_names": sorted(non_commit),
        "namespaces": dict(namespaces.most_common()), "snapshot_sha256": digest,
    }


def read_universe(repo: Path, tips: Sequence[str]) -> list[Commit]:
    raw = git(repo, "log", "--stdin", "--format=%x1e%H%x1f%P%x1f%aI%x1f%s", stdin="\n".join(tips) + "\n")
    commits = []
    for record in raw.split("\x1e")[1:]:
        sha, parents, date, subject = record.rstrip("\n").split("\x1f", 3)
        commit = Commit(sha, tuple(parents.split()), date, subject)
        commit.kind, commit.fix = classify_subject(subject, commit.parents)
        commits.append(commit)
    return commits


def read_fix_diffs(repo: Path, fixes: Sequence[Commit]) -> None:
    """Fill files, added substantive lines and patch ids for fix commits."""
    by_sha = {commit.sha: commit for commit in fixes}
    shas = "\n".join(by_sha) + "\n"
    raw = git(repo, "log", "--no-walk=unsorted", "--stdin", "--no-renames", "-p", "-U0", "--no-color",
              "--format=%x1e%H", stdin=shas)
    for record in raw.split("\x1e")[1:]:
        sha, _, body = record.partition("\n")
        commit = by_sha[sha]
        files: list[str] = []
        current: str | None = None
        for line in body.splitlines():
            if line.startswith("diff --git "):
                current = line.split(" b/", 1)[1] if " b/" in line else None
                if current:
                    files.append(current)
            elif line.startswith("+++ /dev/null"):
                current = None
            elif current and line.startswith("+") and not line.startswith("+++"):
                text = substantive(line[1:])
                if text:
                    commit.added.setdefault(current, []).append(text)
        commit.files = tuple(files)
    patch_raw = subprocess.run(
        ["git", "-C", str(repo), "patch-id", "--stable"], input=git(
            repo, "log", "--no-walk=unsorted", "--stdin", "-p", "--no-color", "--format=commit %H", stdin=shas),
        check=True, capture_output=True, text=True, errors="surrogateescape",
    ).stdout
    for line in patch_raw.splitlines():
        patch_id, sha = line.split()
        if sha in by_sha:
            by_sha[sha].patch_id = patch_id


def head_files(repo: Path, head: str, paths: Iterable[str]) -> dict[str, set[str] | None]:
    """Stripped line sets of each path at `head`, None when absent."""
    paths = sorted(set(paths))
    result: dict[str, set[str] | None] = {path: None for path in paths}
    if not paths:
        return result
    proc = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "--batch"],
        input="".join(f"{head}:{path}\n" for path in paths).encode("utf-8", "surrogateescape"),
        check=True, capture_output=True,
    )
    data, offset = proc.stdout, 0
    for path in paths:
        end = data.index(b"\n", offset)
        header = data[offset:end].decode("utf-8", "replace").split()
        offset = end + 1
        if len(header) != 3 or not header[2].isdigit():
            continue
        size = int(header[2])
        text = data[offset:offset + size].decode("utf-8", "replace")
        offset += size + 1
        if header[1] == "blob":
            result[path] = {line.strip() for line in text.splitlines()}
    return result


def group_fixes(fixes: Sequence[Commit]) -> list[list[Commit]]:
    """Union fixes sharing a patch id or an identical subject."""
    parent = {commit.sha: commit.sha for commit in fixes}

    def find(sha: str) -> str:
        while parent[sha] != sha:
            parent[sha] = parent[parent[sha]]
            sha = parent[sha]
        return sha

    for key in ("patch_id", "subject"):
        first: dict[str, str] = {}
        for commit in fixes:
            value = getattr(commit, key)
            if not value:
                continue
            if value in first:
                parent[find(commit.sha)] = find(first[value])
            else:
                first[value] = commit.sha
    groups: dict[str, list[Commit]] = defaultdict(list)
    for commit in fixes:
        groups[find(commit.sha)].append(commit)
    return sorted((sorted(group, key=lambda c: c.date) for group in groups.values()), key=lambda g: g[0].date)


def property_for(shas: Iterable[str]) -> list[str]:
    shas = list(shas)
    return sorted(
        family for family, prefixes in (PROPERTY_FAMILIES | ADDITIONAL_PROPERTY_TESTS).items()
        if any(sha.startswith(prefix) for sha in shas for prefix in prefixes)
    )


def build_report(repo: Path, head: str = "HEAD") -> dict[str, Any]:
    tips, ref_facts = snapshot_refs(repo)
    head_sha = git(repo, "rev-parse", head).strip()
    commits = read_universe(repo, tips)
    head_ancestors = set(git(repo, "rev-list", head_sha).split())
    kinds = Counter(commit.kind for commit in commits)
    fixes = [commit for commit in commits if commit.fix]
    read_fix_diffs(repo, fixes)
    lines_at_head = head_files(repo, head_sha, (path for c in fixes for path in c.added if is_code_path(path)))

    groups = []
    for members in group_fixes(fixes):
        subject = members[0].subject
        files = sorted({path for commit in members for path in commit.files})
        categories = categorize(subject, files)
        scores = [retention(commit.added, lines_at_head) for commit in members]
        best = max((score for score, _ in scores if score is not None), default=None)
        in_head = any(commit.sha in head_ancestors for commit in members)
        state = verdict(best, max(total for _, total in scores))
        groups.append({
            "id": members[0].sha[:12],
            "subject": subject,
            "date": members[0].date,
            "fix_class": "strict" if any(c.fix == "strict" for c in members) else "keyword",
            "members": [commit.sha for commit in members],
            "patch_ids": sorted({c.patch_id for c in members if c.patch_id}),
            "categories": categories,
            "primary_category": categories[0] if categories else None,
            "in_head_history": in_head,
            "code_lines": max(total for _, total in scores),
            "code_retention": None if best is None else round(best, 3),
            "retention": state,
            "lost_candidate": in_head and state == "absent",
            "properties": property_for(c.sha for c in members),
        })

    strict = [g for g in groups if g["fix_class"] == "strict"]
    links = PROPERTY_FAMILIES | ADDITIONAL_PROPERTY_TESTS
    mapped_hashes = {prefix for prefixes in links.values() for prefix in prefixes}
    resolved = {prefix for prefix in mapped_hashes if any(c.sha.startswith(prefix) for c in fixes)}
    property_counts = Counter(test for group in groups for test in group["properties"])
    linked_groups = sum(bool(group["properties"]) for group in groups)
    summary = {
        "head": head_sha,
        "refs": ref_facts,
        "denominator": {
            "universe_commits": len(commits),
            "tool_snapshots": kinds["tool_snapshot"],
            "merges": kinds["merge"],
            "authored_non_merge": kinds["authored"],
            "fix_commits_strict": sum(1 for c in fixes if c.fix == "strict"),
            "fix_commits_keyword": sum(1 for c in fixes if c.fix == "keyword"),
            "fix_groups": len(groups),
            "fix_groups_strict": len(strict),
            "fix_groups_in_head_history": sum(g["in_head_history"] for g in groups),
        },
        "categories_primary": dict(Counter(g["primary_category"] or "unmapped" for g in groups).most_common()),
        "categories_any": dict(Counter(c for g in groups for c in g["categories"]).most_common()),
        "unmapped_groups": sum(1 for g in groups if not g["categories"]),
        "retention": dict(Counter(g["retention"] for g in groups if g["in_head_history"]).most_common()),
        "lost_candidates": sum(g["lost_candidate"] for g in groups),
        "property_coverage": {
            "families": {family: len(prefixes) for family, prefixes in PROPERTY_FAMILIES.items()},
            "linked_groups_by_test": {test: property_counts[test] for test in links},
            "groups_linked_to_four_modules": sum(
                any(test in PROPERTY_FAMILIES for test in group["properties"]) for group in groups
            ),
            "mapped_hashes": len(mapped_hashes),
            "mapped_hashes_resolved": len(resolved),
            "unresolved_hashes": sorted(mapped_hashes - resolved),
            "groups_covered": linked_groups,
            "groups_unlinked": len(groups) - linked_groups,
            "groups_total": len(groups),
        },
        "caveats": [
            "Fix detection reads subjects only; fixes inside feat/refactor commits are not counted.",
            "Retention is textual line presence in the same path at HEAD, a heuristic, not a semantic check.",
            "Categories are audited regex rules; one group can carry several.",
            "A property link covers a specific behavior in a group; groups without a link have unknown property coverage.",
        ],
    }
    return {"summary": summary, "groups": groups}


def render(report: dict[str, Any], listing: str | None, limit: int) -> str:
    summary = report["summary"]
    den, cover = summary["denominator"], summary["property_coverage"]
    lines = [
        f"HEAD {summary['head'][:12]}; ref snapshot {summary['refs']['snapshot_sha256'][:16]} "
        f"({summary['refs']['refs']} refs, {summary['refs']['commit_tips']} commit tips, "
        f"{summary['refs']['non_commit_refs']} non-commit refs excluded)",
        f"universe {den['universe_commits']} commits = {den['tool_snapshots']} tool snapshots + "
        f"{den['merges']} merges + {den['authored_non_merge']} authored",
        f"fix commits: {den['fix_commits_strict']} strict + {den['fix_commits_keyword']} keyword "
        f"-> {den['fix_groups']} groups ({den['fix_groups_strict']} strict, "
        f"{den['fix_groups_in_head_history']} in HEAD history)",
        "primary categories: " + ", ".join(f"{k}={v}" for k, v in summary["categories_primary"].items()),
        f"HEAD-history retention: " + ", ".join(f"{k}={v}" for k, v in summary["retention"].items())
        + f"; lost candidates {summary['lost_candidates']}",
        f"property links: {cover['mapped_hashes_resolved']}/{cover['mapped_hashes']} mapped hashes resolve; "
        f"{cover['groups_covered']}/{cover['groups_total']} groups linked "
        f"({cover['groups_linked_to_four_modules']} in the four property modules, "
        f"{cover['groups_unlinked']} unlinked)",
    ]
    for test, count in cover["linked_groups_by_test"].items():
        lines.append(f"  {test}: {count}")
    if cover["unresolved_hashes"]:
        lines.append("unresolved property hashes: " + ", ".join(cover["unresolved_hashes"]))
    selectors = {
        "unmapped": lambda g: not g["categories"],
        "lost": lambda g: g["lost_candidate"],
        "uncovered": lambda g: not g["properties"],
    }
    if listing:
        chosen = [g for g in report["groups"] if selectors[listing](g)]
        lines.append(f"{listing}: {len(chosen)} groups (showing {min(limit, len(chosen))})")
        for group in chosen[:limit]:
            lines.append(
                f"  {group['id']} {group['date'][:10]} [{group['retention']}"
                f"{'' if group['code_retention'] is None else ' %.2f' % group['code_retention']}] {group['subject']}"
            )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--json", type=Path, help="write the full report (all groups) here")
    parser.add_argument("--list", choices=("unmapped", "lost", "uncovered"))
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args(argv)
    report = build_report(args.repo, args.head)
    if args.json:
        args.json.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(render(report, args.list, args.limit))
    return 0


if __name__ == "__main__":
    sys.exit(main())
