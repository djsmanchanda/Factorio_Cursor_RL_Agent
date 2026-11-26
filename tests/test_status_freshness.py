# Path: tests/test_status_freshness.py
# Purpose: Keep CURRENT_STATUS.md within its declared archive cut-off and free of duplicate entries, without reading the clock.
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATUS = ROOT / "CURRENT_STATUS.md"
CUTOFF = re.compile(r"^Archive cut-off: (\d{4}-\d{2}-\d{2})\b", re.MULTILINE)
DATE = re.compile(r"(20\d\d-\d\d-\d\d)")
# An entry starts with a heading or a top-level dated bullet/paragraph; "- What:" lines are not entries.
ENTRY = re.compile(r"^(#{2,3} |- (\*\*)?20\d\d-\d\d-\d\d|20\d\d-\d\d-\d\d)")


def _cutoff(text: str) -> date:
    found = CUTOFF.findall(text)
    assert len(found) == 1, "CURRENT_STATUS.md must declare exactly one 'Archive cut-off: YYYY-MM-DD'"
    return date.fromisoformat(found[0])


def _entries(text: str) -> list[str]:
    return [line for line in text.splitlines() if ENTRY.match(line)]


def test_status_declares_a_valid_cutoff_with_an_archive_for_the_previous_month():
    cutoff = _cutoff(STATUS.read_text(encoding="utf-8"))
    previous = date(cutoff.year - (cutoff.month == 1), (cutoff.month - 2) % 12 + 1, 1)
    assert (ROOT / f"docs/archive/status/{previous:%Y-%m}.md").is_file()


def test_no_status_entry_predates_the_cutoff():
    text = STATUS.read_text(encoding="utf-8")
    cutoff = _cutoff(text)
    stale = [line[:100] for line in _entries(text)
             if (found := DATE.search(line)) and date.fromisoformat(found.group(1)) < cutoff]
    assert not stale, f"archive these entries under docs/archive/status/: {stale}"


def test_every_status_heading_is_dated_and_unique():
    headings = [line for line in _entries(STATUS.read_text(encoding="utf-8")) if line.startswith("#")]
    assert headings
    assert all(DATE.search(line) for line in headings), [line for line in headings if not DATE.search(line)]
    duplicates = sorted({line for line in headings if headings.count(line) > 1})
    assert not duplicates, duplicates
