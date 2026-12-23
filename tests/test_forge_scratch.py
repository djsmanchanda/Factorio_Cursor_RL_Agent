# Path: tests/test_forge_scratch.py | Purpose: A new game must start from the engineer's own pockets and reach power and the first science by hand.
"""No robots, no base, no free power, no research: eight iron plates, a burner drill and a stone furnace. Needs the engine under FORGE_LAB and is
skipped where that is missing. Takes about half a minute."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("forge_runner", ROOT / "forge/forge.py")
forge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(forge)

pytestmark = [pytest.mark.slow, pytest.mark.skipif(not (forge.LAB / "runtime/bin/x64/factorio").exists(), reason="no private Factorio runtime")]


def test_an_engineer_with_empty_hands_reaches_the_first_technology():
    run = forge.run("test-scratch", {"max_ticks": 66000, "campus": False, "space": False}, mod_dir=ROOT / "forge/belt", timeout=170)
    assert not run["error"], run["error"]
    begin = next(r for r in run["rows"] if r["event"] == "scratch")
    assert begin["items"] == {"iron-plate": 8, "wood": 1, "stone-furnace": 1, "burner-mining-drill": 1}
    assert next(r for r in run["rows"] if r["event"] == "rollback")["known"] == 0
    done = [r["name"] for r in run["rows"] if r["event"] == "researched"]
    # the first three come from doing, the others from packs made by hand
    assert set(done[:3]) == {"steam-power", "electronics", "automation-science-pack"}
    assert {"electric-mining-drill", "automation"} <= set(done)
    reports = [r for r in run["rows"] if r["event"] == "report"]
    assert reports[0]["supply"] == 0 and not reports[0].get("fleet")
    assert reports[-1]["supply"] >= 1.8
    hand = reports[-1]["hand"]["stats"]
    # everything that stands was carried there, and the engineer walked all the way
    assert hand["built"] >= 60 and hand["walked"] > 2000 and hand["squeezed"] <= 2
