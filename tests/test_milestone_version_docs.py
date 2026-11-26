# Path: tests/test_milestone_version_docs.py
# Purpose: Keep documented checkpoint predicate versions and the helper prompt in step with the milestone registry.
import re
from pathlib import Path

import pytest

from orchestrator.checkpoint_milestones import DEFAULT_MILESTONES, MILESTONE_IDS, MILESTONE_VERSIONS
from tools import laya_helper_agent as helper

ROOT = Path(__file__).resolve().parents[1]
VERSIONED_TABLES = (
    "docs/rl/Laya_Clean_Runner.md",
    "docs/deterministic/checkpoint_fleet.md",
    "docs/deterministic/checkpoint_evidence_contract.md",
)
FENCE = re.compile(r"^(```|~~~).*?^\1[^\n]*$", re.MULTILINE | re.DOTALL)
CELL = re.compile(r"^`([^`]+)`$")


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _version_table(text: str) -> list[tuple[str, str]]:
    """Rows of the one Markdown table headed ``| ID | Version | ...``, outside fenced code."""
    tables: list[list[str]] = []
    current: list[str] = []
    for line in [*FENCE.sub("", text).splitlines(), ""]:
        if line.lstrip().startswith("|"):
            current.append(line)
        elif current:  # any non-table line closes the table
            tables.append(current)
            current = []
    matching = [table for table in tables if _cells(table[0])[:2] == ["ID", "Version"]]
    assert len(matching) == 1, f"expected one '| ID | Version |' table, found {len(matching)}"
    header, separator, *body = matching[0]
    assert set(separator.replace("|", "").strip()) <= set("-: "), "missing table separator row"
    rows = []
    for line in body:
        identifier, version = (CELL.match(cell) for cell in _cells(line)[:2])
        assert identifier and version, f"rows must quote ID and version in backticks: {line}"
        rows.append((identifier.group(1), version.group(1)))
    return rows


def test_versions_follow_the_registry_order():
    assert tuple(MILESTONE_VERSIONS) == MILESTONE_IDS
    assert MILESTONE_VERSIONS == {m.checkpoint_id: m.predicate_version for m in DEFAULT_MILESTONES}
    assert all(version.startswith(f"{checkpoint.lower()}-v") for checkpoint, version in MILESTONE_VERSIONS.items())


@pytest.mark.parametrize("path", VERSIONED_TABLES)
def test_documented_milestone_table_matches_the_registry(path):
    rows = _version_table((ROOT / path).read_text(encoding="utf-8"))
    assert [checkpoint for checkpoint, _ in rows] == list(MILESTONE_IDS), f"{path}: one row per milestone, in order"
    assert dict(rows) == MILESTONE_VERSIONS, f"{path} drifted from MILESTONE_VERSIONS"


def test_helper_prompt_quotes_current_versions_and_never_calls_c1_v2_active(tmp_path):
    message = helper.prompt({"run_id": "now", "commit": "abc"}, None, tmp_path / "packet.md",
                            tmp_path / "findings.md", "commits")
    assert f"C1={MILESTONE_VERSIONS['C1']}" in message
    assert "inherited_start.predicates[*].version" in message
    lowered = message.lower()
    assert not re.search(r"c1-v2 (is|remains) (the )?(active|current)", lowered)
    assert "active c1-v2" not in lowered


def test_version_table_parser_ignores_fenced_code_and_other_tables():
    text = """| ID | Predicate |
|---|---|
| `C0` | `c0-v9` |

```text
| ID | Version |
|---|---|
| `C0` | `c0-v8` |
```

| ID | Version | Role |
|---|---|---|
| `C0` | `c0-v1` | Primary |
| `C6a` | `c6a-v1` | Secondary |
"""
    assert _version_table(text) == [("C0", "c0-v1"), ("C6a", "c6a-v1")]
