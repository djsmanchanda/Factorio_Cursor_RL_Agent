# Path: tests/test_forge_refill.py | Purpose: When the ore under a mine runs out, a fresh one must take over before the line dries up.
"""The test base builds until its lines run; then the ore under every second drill is gone. Needs the engine under FORGE_LAB and is skipped where that is
missing. Takes about a minute and a half."""
import importlib.util
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("forge_runner", ROOT / "forge/forge.py")
forge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(forge)

pytestmark = [pytest.mark.slow, pytest.mark.skipif(not (forge.LAB / "runtime/bin/x64/factorio").exists(), reason="no private Factorio runtime")]
DRY_AT = 262000
DRAIN = """  if t == %d then
    for _, d in ipairs(E.surface().find_entities_filtered{name = "electric-mining-drill", force = "player"}) do
      if d.position.y %% 28 < 16 then for _, r in pairs(E.surface().find_entities_filtered{type = "resource", position = d.position, radius = 3.5}) do r.amount = 1 end end
    end
  end
""" % DRY_AT


def test_drained_mines_are_replaced(tmp_path):
    mod = tmp_path / "belt"
    shutil.copytree(ROOT / "forge/belt", mod)
    code = (mod / "control.lua").read_text()
    hook = "  if t % st.cfg.report_every == 0 then report(st) end\n"
    assert code.count(hook) == 1
    (mod / "control.lua").write_text(code.replace(hook, hook + DRAIN))
    run = forge.run("test-refill", {"start": "base", "max_ticks": 345600, "stop_at": "none"}, mod_dir=mod, timeout=240)
    assert not run["error"], run["error"]
    refills = [r for r in run["rows"] if r["event"] == "refill"]
    lines = {r["line"] for r in refills}
    assert len(lines) >= 6, lines
    # the far end of the old mine is often walled in: every line has to find some way in all the same
    assert {r["line"] for r in refills if r.get("got")} == lines, [r for r in refills if not r.get("got")]
    packs = {r["tick"]: r["made"].get("automation-science-pack", 0) for r in run["rows"] if r["event"] == "report"}
    last = max(packs)
    assert packs[last] - packs[last - 36000] >= 150, packs[last]
