# Path: tools/laya_cohort_owner.py | Purpose: Capture explicit or initiating thread ownership before freezing a cohort.
from __future__ import annotations

import os
import re

COHORT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
RETIRED = "94dcfaf2-9531-4234-bde5-b6ae616de9b1"
REFERENCE = re.compile(r"(?P<provider>t3|codex|claude|opencode):(?P<thread>[A-Za-z0-9][A-Za-z0-9_.:-]{0,511})")
LINK = re.compile(r"https://app\.t3\.codes/threads/[A-Za-z0-9-]+/([A-Za-z0-9][A-Za-z0-9_.:-]{0,511})")


def normalize_owner(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("expected an owner thread reference")
    value = value.strip()
    if value.startswith("t3-thread://v2/"):
        value = "https://app.t3.codes/threads/" + value.removeprefix("t3-thread://v2/")
    if value.startswith("t3-context://v1/thread/thread_"):
        value = "t3:" + value.removeprefix("t3-context://v1/thread/thread_")
    if ":" not in value:
        value = "t3:" + value
    if not (REFERENCE.fullmatch(value) or LINK.fullmatch(value)):
        raise ValueError("use a T3 link or t3:, codex:, claude: or opencode: followed by a thread ID")
    if RETIRED in value.lower():
        raise ValueError("retired closeout owner")
    return value


def capture_owner(explicit=None):
    if explicit is not None:
        return normalize_owner(explicit)
    if os.environ.get("LAYA_CLOSEOUT_OWNER"):
        return normalize_owner(os.environ["LAYA_CLOSEOUT_OWNER"])
    # A native session ID alone does not prove the existence of a T3 inbox.
    thread = os.environ.get("T3CODE_THREAD_ID")
    if not thread:
        raise ValueError("A responsible thread is required. Pass --owner or set LAYA_CLOSEOUT_OWNER.")
    return normalize_owner("t3:" + thread)
