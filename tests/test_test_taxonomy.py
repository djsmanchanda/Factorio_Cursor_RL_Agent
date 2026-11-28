# Path: tests/test_test_taxonomy.py | Purpose: Protect pytest marker and state-isolation rules.

import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests import conftest as taxonomy

ROOT = Path(__file__).resolve().parents[1]

# Reviewed ceiling for the per-change gate. Raising it is a deliberate review
# decision; new breadth belongs in `deterministic_policy`, `slow`, or the
# complete suite instead of silently lengthening every change.
# The two dedicated science runtime modules each add one automatic module integrity check.
FAST_GATE_TEST_BUDGET = 2202

# Safety, isolation, contract, and smoke files the fast gate must never drop.
_REQUIRED_FAST_FILES = {
    "test_undefined_names.py", "test_milestone_version_docs.py",
    "test_status_freshness.py", "test_repo_case_hygiene.py",
    "test_training_isolation.py", "test_sandbox_contracts.py",
    "test_runtime_mod_split.py", "test_preflight.py",
    "test_plan_self_collision.py", "test_reservation_stock_smoke.py",
    "test_module_integrity.py", "test_test_taxonomy.py",
}


def _recollect_fast_gate() -> tuple[int, frozenset[str]]:
    """Collect the default suite's fast gate in a clean interpreter.

    Inherited ``PYTEST_ADDOPTS`` and ini ``addopts`` are both dropped, so an
    outer ``-k``/``--ignore`` cannot shrink the measurement and let the budget
    pass vacuously.
    """
    env = {key: value for key, value in os.environ.items() if key != "PYTEST_ADDOPTS"}
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "-o", "addopts=", "-p", "no:cacheprovider",
         "-m", "fast", "--collect-only", "-qq"],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=300, check=False,
    )
    assert completed.returncode == 0, completed.stdout[-2000:] + completed.stderr[-2000:]
    counts = {
        Path(name).name: int(count)
        for name, _sep, count in (
            line.rpartition(": ") for line in completed.stdout.splitlines()
        )
        if name.startswith("tests/") and count.isdigit()
    }
    return sum(counts.values()), frozenset(counts)


def _fast_gate(config: pytest.Config) -> tuple[int, frozenset[str]]:
    """Fast cases and files from this session when it collected every test
    file (counted before `-m`/`-k` deselection); otherwise re-collect."""
    summary = config.stash.get(taxonomy.FAST_GATE_SUMMARY, None)
    on_disk = {path.name for path in (ROOT / "tests").glob("test_*.py")}
    if summary is not None and on_disk <= summary.collected_files:
        return summary.fast_count, summary.fast_files
    return _recollect_fast_gate()


def test_fast_gate_stays_within_its_reviewed_budget(request) -> None:
    count, files = _fast_gate(request.config)

    # Every safety file is present, so a shrunken measurement cannot pass.
    assert _REQUIRED_FAST_FILES <= files, sorted(_REQUIRED_FAST_FILES - files)
    assert count <= FAST_GATE_TEST_BUDGET, (
        f"fast gate has {count} cases (budget {FAST_GATE_TEST_BUDGET}); move "
        "breadth out of tests/conftest.py::_FAST_FILES or review the budget"
    )


def test_curated_fast_files_exist_and_do_not_contradict_other_tiers() -> None:
    present = {path.name for path in (ROOT / "tests").glob("test_*.py")}

    assert not taxonomy._FAST_FILES - present, "stale _FAST_FILES entries"
    assert _REQUIRED_FAST_FILES <= taxonomy._FAST_FILES
    # A curated fast file that is wholly lua/integration/slow/policy never
    # contributes a fast case; listing it would only misreport the gate.
    for excluded in (
        taxonomy._DETERMINISTIC_POLICY_FILES, taxonomy._SLOW_FILES,
        taxonomy._LUA_FILES, taxonomy._INTEGRATION_FILES,
    ):
        assert not taxonomy._FAST_FILES & excluded


@pytest.mark.parametrize("marker", sorted(taxonomy._NEVER_FAST_MARKERS))
def test_policy_and_experimental_cases_never_join_the_fast_gate(marker: str) -> None:
    filename = "test_preflight.py"
    nodeid = f"tests/{filename}::test_case"

    assert taxonomy._fast_eligible(filename, nodeid, {"contracts"})
    assert not taxonomy._fast_eligible(filename, nodeid, {"contracts", marker})


def test_moved_policy_breadth_and_tooling_integrity_leave_the_fast_gate() -> None:
    integrity = "tests/test_module_integrity.py::test_module_calls_only_names_it_can_resolve"

    assert not taxonomy._fast_eligible(
        "test_construction_stock.py", "tests/test_construction_stock.py::t", set(),
    )
    assert taxonomy._fast_eligible(
        "test_module_integrity.py", f"{integrity}[orchestrator/live_base.py]", set(),
    )
    assert not taxonomy._fast_eligible(
        "test_module_integrity.py", f"{integrity}[tools/run_laya.py]", set(),
    )


def test_fixture_reads_are_not_source_tripwires():
    assert not taxonomy._source_tripwire_matches(
        "test_example.py",
        "tests/test_example.py::test_reads_fixture",
        "payload = fixture_path.read_text()",
    )


def test_function_local_source_inspection_is_a_source_tripwire():
    assert taxonomy._source_tripwire_matches(
        "test_example.py",
        "tests/test_example.py::test_checks_source",
        "source = inspect.getsource(target)",
    )


def test_module_level_source_snapshot_only_marks_consumers():
    assert taxonomy._source_tripwire_matches(
        "test_example.py",
        "tests/test_example.py::test_checks_snapshot",
        "assert 'guard' in _SOURCE",
        frozenset({"_SOURCE"}),
    )
    assert not taxonomy._source_tripwire_matches(
        "test_example.py",
        "tests/test_example.py::test_behavior",
        "assert execute() == 'guard'",
        frozenset({"_SOURCE"}),
    )


def test_explicit_lua_source_contract_is_a_source_tripwire():
    assert taxonomy._source_tripwire_matches(
        "test_stock_gating.py",
        "tests/test_stock_gating.py::test_the_executor_applies_the_gate",
        "lua = path.read_text()",
    )
    assert not taxonomy._source_tripwire_matches(
        "test_stock_gating.py",
        "tests/test_stock_gating.py::test_schema_fixture_round_trips",
        "schema = path.read_text()",
    )


def test_mutable_state_restore_preserves_container_identity():
    module = SimpleNamespace(cache={"dirty": 1}, seen={"dirty"}, order=["dirty"])
    original_ids = (id(module.cache), id(module.seen), id(module.order))

    taxonomy._restore_mutable_value(module, "cache", {"clean": 2})
    taxonomy._restore_mutable_value(module, "seen", {"clean"})
    taxonomy._restore_mutable_value(module, "order", ["clean"])

    assert (id(module.cache), id(module.seen), id(module.order)) == original_ids
    assert module.cache == {"clean": 2}
    assert module.seen == {"clean"}
    assert module.order == ["clean"]


def test_mutable_state_restore_preserves_shared_dataclass_identity():
    @dataclass
    class State:
        revision: int = 0
        frontiers: dict = field(default_factory=dict)

    shared = State(3, {"dirty": 10})
    frontiers = shared.frontiers
    module = SimpleNamespace(state=shared)
    taxonomy._restore_mutable_value(module, "state", State(1, {"clean": 2}))

    assert module.state is shared
    assert module.state.frontiers is frontiers
    assert shared.revision == 1
    assert shared.frontiers == {"clean": 2}
