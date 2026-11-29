# Path: tests/support/properties.py | Purpose: Seeded property-case generation, shrinking and reproducible counterexample reports without extra dependencies.

"""Small property-testing kit for invariants generalised from historical fixes.

Every case draws from its own ``random.Random(f"{seed}:{family}:{index}")`` so
one failing case replays from its index alone, independent of how many cases
ran before it. ``FIX_PROPERTY_SEED`` changes the seed, ``FIX_PROPERTY_SCALE``
multiplies every family's case count (``FIX_PROPERTY_SCALE=10`` for a deeper
scheduled sweep) and ``FIX_PROPERTY_CASE=<index>`` runs that one generated case.
A failure is shrunk, then reported with the minimal arguments and a replay
command naming the exact pytest node and case index.
"""

from __future__ import annotations

import os
import random
import re
import shlex
import sys
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

DEFAULT_SEED = "20261129"


def seed() -> str:
    return os.environ.get("FIX_PROPERTY_SEED", DEFAULT_SEED)


def scaled(count: int) -> int:
    return max(1, int(count * float(os.environ.get("FIX_PROPERTY_SCALE", "1"))))


def replaying() -> bool:
    """A single-case replay: coverage ratios are meaningless, verdicts are not."""
    return bool(os.environ.get("FIX_PROPERTY_CASE"))


def case_rng(family: str, index: int) -> random.Random:
    return random.Random(f"{seed()}:{family}:{index}")


class Refused(Exception):
    """The production API declined the case through its documented failure path."""


@dataclass
class Outcome:
    """Coverage counters for one property run; `cases` is the explicit denominator."""

    cases: int = 0
    outcomes: Counter = field(default_factory=Counter)

    def share(self, label: str) -> float:
        return self.outcomes[label] / self.cases if self.cases else 0.0


def shrink_set(values: frozenset, fails: Callable[[frozenset], bool]) -> frozenset:
    """Delta-debug a failing set down to a 1-minimal failing subset."""
    current = frozenset(values)
    chunk = max(1, len(current) // 2)
    while current and chunk >= 1:
        ordered = sorted(current)
        removed = False
        for start in range(0, len(ordered), chunk):
            candidate = current - frozenset(ordered[start:start + chunk])
            if fails(candidate):
                current, removed = candidate, True
                break
        if not removed:
            if chunk == 1:
                break
            chunk = max(1, chunk // 2)
    return current


def _node_id(test_path: str) -> str:
    """The running pytest node (parametrised ids included), else the module path."""
    current = os.environ.get("PYTEST_CURRENT_TEST", "")
    return current.rsplit(" (", 1)[0] if "::" in current else test_path


def counterexample(
    family: str, index: int | None, test_path: str, args: dict[str, Any], failure: str,
) -> str:
    """One self-contained report: failure, minimal arguments and replay command."""
    node = _node_id(test_path)
    replay = shlex.join([sys.executable, "-m", "pytest", node])
    if index is not None:
        replay = f"FIX_PROPERTY_SEED={shlex.quote(seed())} FIX_PROPERTY_CASE={index} {replay}"
    lines = [f"{family} counterexample" + ("" if index is None else f" (case {index})") + f": {failure}"]
    lines += [f"    {key} = {value!r}" for key, value in args.items()]
    lines.append(f"  replay: {replay}")
    return "\n".join(lines)


def run_property(
    family: str,
    count: int,
    generate: Callable[[random.Random], dict[str, Any]],
    check: Callable[[dict[str, Any]], str],
    *,
    test_path: str,
    shrink: Callable[[dict[str, Any], Callable[[dict[str, Any]], bool]], dict[str, Any]] | None = None,
) -> Outcome:
    """Run `check` on `count` generated cases; raise the first shrunk counterexample.

    `check` returns an outcome label for a satisfied case, raises AssertionError
    with a reason for a violation, and may raise Refused for a declined case.
    """
    outcome = Outcome()
    only = os.environ.get("FIX_PROPERTY_CASE")
    for index in [int(only)] if only else range(scaled(count)):
        args = generate(case_rng(family, index))
        outcome.cases += 1
        try:
            outcome.outcomes[check(args)] += 1
        except Refused:
            outcome.outcomes["refused"] += 1
        except AssertionError as error:
            if shrink is not None:
                args = shrink(args, lambda smaller: _violates(check, smaller))
            raise AssertionError(counterexample(
                family, index, test_path, args, _reason(check, args) or str(error),
            )) from None
    return outcome


def exhaust(
    family: str,
    cases: Iterable[dict[str, Any]],
    check: Callable[[dict[str, Any]], str],
    *,
    test_path: str,
) -> Outcome:
    """Check every case of a finite domain; the first violation is reported verbatim."""
    outcome = Outcome()
    for args in cases:
        outcome.cases += 1
        try:
            outcome.outcomes[check(args)] += 1
        except Refused:
            outcome.outcomes["refused"] += 1
        except AssertionError as error:
            raise AssertionError(counterexample(family, None, test_path, args, str(error))) from None
    return outcome


def census(
    family: str, count: int, generate: Callable[[random.Random], dict[str, Any]],
    check: Callable[[dict[str, Any]], str],
) -> tuple[Outcome, dict[str, tuple[int, dict[str, Any]]]]:
    """Measure every case instead of stopping: outcome counts plus the first case of each violation class.

    A violation class is the assertion message up to its first digit or bracket,
    so coordinates do not split one class into many.
    """
    outcome, first = Outcome(), {}
    for index in range(scaled(count)):
        args = generate(case_rng(family, index))
        outcome.cases += 1
        try:
            outcome.outcomes[check(args)] += 1
        except Refused:
            outcome.outcomes["refused"] += 1
        except AssertionError as error:
            label = "violation: " + re.split(r"[\d(\[{]", str(error), maxsplit=1)[0].strip()
            outcome.outcomes[label] += 1
            first.setdefault(label, (index, args))
    return outcome, first


def _violates(check: Callable[[dict[str, Any]], str], args: dict[str, Any]) -> bool:
    try:
        check(args)
    except Refused:
        return False
    except AssertionError:
        return True
    return False


def _reason(check: Callable[[dict[str, Any]], str], args: dict[str, Any]) -> str | None:
    try:
        check(args)
    except AssertionError as error:
        return str(error)
    except Refused:
        return None
    return None
