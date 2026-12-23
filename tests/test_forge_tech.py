# Path: tests/test_forge_tech.py | Purpose: A start without any research must earn its first technologies itself.
"""Everything is forgotten at tick 0; the mall makes the packs and four robot-fed labs study what the build waits for. Needs the engine under
FORGE_LAB and is skipped where that is missing. Takes about half a minute."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("forge_runner", ROOT / "forge/forge.py")
forge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(forge)

pytestmark = [pytest.mark.slow, pytest.mark.skipif(not (forge.LAB / "runtime/bin/x64/factorio").exists(), reason="no private Factorio runtime")]


def test_a_start_without_research_studies_what_its_build_needs():
    run = forge.run("test-tech", {"max_ticks": 66000, "start": "base", "known": "none"}, mod_dir=ROOT / "forge/belt", timeout=150)
    assert not run["error"], run["error"]
    back = next(r for r in run["rows"] if r["event"] == "rollback")
    assert back["known"] == 0 and back["robots"] == 0 and back["cargo"] == 0 and back["mining"] == 0
    done = [r["name"] for r in run["rows"] if r["event"] == "researched"]
    # the first three come from doing, the others from packs
    assert done[:3] == ["steam-power", "electronics", "automation-science-pack"]
    assert {"automation", "logistics", "electric-mining-drill"} <= set(done)
    # nothing is studied that belt-fed science does not wait for
    assert not {"railway", "engine", "circuit-network", "research-speed-1"} & {r["name"] for r in run["rows"] if r["event"] == "study"}
    last = [r for r in run["rows"] if r["event"] == "report"][-1]
    # robots with nowhere to put their load stop for good
    assert last["room"] >= 24, last["room"]


def test_the_test_base_keeps_its_research():
    run = forge.run("test-tech-all", {"max_ticks": 1900, "start": "base"}, mod_dir=ROOT / "forge/belt", timeout=120)
    assert not run["error"], run["error"]
    assert not [r for r in run["rows"] if r["event"] == "rollback"]
    assert next(r for r in run["rows"] if r["event"] == "order")["pick"] == "full"
