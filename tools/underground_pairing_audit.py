# Path: tools/underground_pairing_audit.py | Purpose: Replay retained plan submissions per run lineage and report underground-belt pairing conflicts.
"""Check submitted plans in each retained invocation directory.

This is a cumulative replay of declared layouts. It assumes old submissions
were projected as specified and stayed in place. It cannot determine the
actual built state, which may differ due to placement failures, edits,
inherited infrastructure or operations absent from the journal.

    python -m tools.underground_pairing_audit --data-root DATA --out report.json
"""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from pathlib import Path

from planners.belt_bridge import UNDERGROUND_REACH
from planners.underground_pairing import UndergroundEndpoint, endpoints_from_actions, pairing_conflicts

REACH = {belt.replace("transport-belt", "underground-belt"): reach for belt, reach in UNDERGROUND_REACH.items()}
LIMITATIONS = (
    "Cumulative model replay of declarations, including submissions with failed placements. "
    "Inherited, removed, altered and unrecorded undergrounds are unknown. "
    "Undated submissions and cross-submission tick ties cannot establish placement order."
)


def _invocation_dirs(data_root: Path) -> list[Path]:
    found = []
    for directory, subdirs, _files in os.walk(data_root):
        keep = []
        for name in subdirs:
            if name.startswith("operation-invocations-"):
                found.append(Path(directory) / name)
            elif name not in {"saves", "mods", "__pycache__"}:
                keep.append(name)
        subdirs[:] = keep
    return sorted(found)


def _underground_submissions(path: Path) -> list[dict]:
    record = json.loads(path.read_bytes())
    submissions = []
    for index, submission in enumerate(record.get("submissions") or []):
        added, intended, phases = [], {}, []
        for phase in (submission.get("plan") or {}).get("phases") or []:
            endpoints, spans = endpoints_from_actions(phase.get("actions") or [])
            if endpoints:
                phases.append(phase.get("name") or "(unnamed)")
                added.extend(endpoints)
                intended.update(spans)
        if added:
            report = submission.get("report") or {}
            submissions.append({
                "file": path.name,
                "tick": report.get("tick"),
                "failed_placements": report.get("failed_placements"),
                "operation": record.get("operation"),
                "phases": sorted(set(phases)),
                "index": index,
                "endpoints": tuple(added),
                "intended": intended,
            })
    return submissions


def _key(submission: dict) -> tuple:
    return (
        submission["file"], submission["index"], submission["tick"], submission["endpoints"],
        tuple(sorted(submission["intended"].items())),
    )


def audit(data_root: Path) -> dict:
    """Replay each directory independently, deduplicating declarations only for counts."""
    conflicts: dict[tuple, dict] = {}
    files: set[str] = set()
    submissions: set[tuple] = set()
    runs_with_undergrounds = undated = unreadable = file_instances = 0
    phases: Counter[str] = Counter()
    directories = _invocation_dirs(data_root)
    for directory in directories:
        events = []
        for path in sorted(directory.glob("*.json")):
            files.add(path.name)
            file_instances += 1
            try:
                events.extend(_underground_submissions(path))
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                unreadable += 1
        if not events:
            continue
        runs_with_undergrounds += 1
        for submission in events:
            key = _key(submission)
            if key not in submissions:
                submissions.add(key)
                phases.update(submission["phases"])
                undated += not isinstance(submission["tick"], int)
        world: dict[tuple[int, int], UndergroundEndpoint] = {}
        dated = (submission for submission in events if isinstance(submission["tick"], int))
        for submission in sorted(dated, key=lambda item: (item["tick"], item["file"], item["index"])):
            added, intended = submission["endpoints"], submission["intended"]
            found = pairing_conflicts(tuple(world.values()), added, intended, REACH)
            for conflict in found:
                conflicts.setdefault((_key(submission), conflict), {
                    "operation_file": submission["file"], "submission": submission["index"], "conflict": conflict,
                    "run": str(directory.relative_to(data_root)), "tick": submission["tick"],
                    "operation": submission["operation"], "phases": submission["phases"],
                    "failed_placements": submission["failed_placements"],
                })
            for endpoint in added:
                world.setdefault(endpoint.tile, endpoint)
    return {
        "limitations": LIMITATIONS,
        "run_directories": len(directories),
        "runs_with_undergrounds": runs_with_undergrounds,
        "operation_file_instances": file_instances,
        "unique_operation_filenames": len(files),
        "unreadable_operation_file_instances": unreadable,
        "unique_submissions_with_undergrounds": len(submissions),
        "undated_unique_submissions_with_undergrounds": undated,
        "phases": dict(sorted(phases.items())),
        "conflicts": len(conflicts),
        "conflicting_submissions": len({key[0] for key in conflicts}),
        "examples": list(conflicts.values())[:200],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    report = audit(args.data_root)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "examples"}, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
