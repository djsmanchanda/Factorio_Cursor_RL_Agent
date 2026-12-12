# Path: tests/test_test_taxonomy.py | Purpose: Protect pytest marker and state-isolation rules.

from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests import conftest as taxonomy

ROOT = Path(__file__).resolve().parents[1]

# Reviewed ceiling for the per-change gate. Raising it is a deliberate review
# decision; new breadth belongs in `deterministic_policy`, `slow`, or the
# complete suite instead of silently lengthening every change.
# Dec 8–12 integration adds 16 steam, 8 cleanup, 10 mall, 5 coverage and 1 lab case.
FAST_GATE_TEST_BUDGET = 940

# Safety, isolation, contract, and smoke files the fast gate must never drop.
_REQUIRED_FAST_FILES = {
    "test_milestone_version_docs.py",
    "test_repo_case_hygiene.py",
    "test_sandbox_contracts.py",
    "test_runtime_mod_split.py",
    "test_training_isolation.py", "test_preflight.py",
    "test_plan_self_collision.py", "test_reservation_stock_smoke.py",
    "test_transport_occupancy_contract.py", "test_test_taxonomy.py",
}


def test_fast_gate_stays_within_its_reviewed_budget(request) -> None:
    summary = request.config.stash[taxonomy.FAST_GATE_SUMMARY]
    on_disk = {path.name for path in (ROOT / "tests").glob("test_*.py")}
    if not on_disk <= summary.collected_files:
        pytest.skip("the fast-gate budget requires collecting the whole test directory")
    count, files = summary.fast_count, summary.fast_files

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
    assert not taxonomy._FAST_FILES & taxonomy._LUA_FILES
    for nodeids in (taxonomy._LUA_NODE_FRAGMENTS, taxonomy._SCHEDULED_BREADTH_NODE_FRAGMENTS):
        assert {nodeid.split("::", 1)[0] for nodeid in nodeids} <= present


@pytest.mark.parametrize("marker", sorted(taxonomy._FAST_EXCLUSIONS))
def test_excluded_markers_never_join_the_fast_gate(marker: str) -> None:
    filename = "test_preflight.py"
    nodeid = f"tests/{filename}::test_case"

    assert taxonomy._fast_eligible(filename, nodeid, {"contracts"})
    assert not taxonomy._fast_eligible(filename, nodeid, {"contracts", marker})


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
