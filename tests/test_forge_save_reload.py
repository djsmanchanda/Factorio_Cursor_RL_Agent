# Path: tests/test_forge_save_reload.py | Purpose: A belt world must survive a save and reload in the middle of its build.
"""Test mode never saves, so a private headless server on a free localhost port does it. Needs the engine under FORGE_LAB and
is skipped where that is missing. Takes about three minutes; most of it is the flight to the other planet."""
import importlib.util
import json
import socket
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("forge_runner", ROOT / "forge/forge.py")
forge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(forge)

pytestmark = [pytest.mark.slow, pytest.mark.skipif(not (forge.LAB / "runtime/bin/x64/factorio").exists(), reason="no private Factorio runtime")]
SAVE_AT, END = 24000, 36000


def reports(d):
    return {r["tick"]: r for r in forge.rows(d) if r["event"] == "report"}


def serve(name, cfg, save_at=SAVE_AT, end=END, *, mod_dir=ROOT / "forge/belt", command="forge"):
    """Build with Forge on a server, save at `save_at`, carry on to `end`. Returns the run directory."""
    d = forge.stage(name, mod_dir, ROOT / "saves/mod_playground.zip")
    (d / "saves").mkdir(exist_ok=True)
    (d / "server.json").write_text(json.dumps({"name": name, "description": "", "visibility": {"public": False, "lan": False}, "auto_pause": False,
        "require_user_verification": False, "autosave_interval": 0, "non_blocking_saving": False}))
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with open(d / "stdout.txt", "w") as out:
        p = subprocess.Popen([str(forge.LAB / "runtime/bin/x64/factorio"), "-c", str(d / "config.ini"), "--mod-directory", str(d / "mods"), "--start-server",
            str(d / "start.zip"), "--server-settings", str(d / "server.json"), "--bind", f"127.0.0.1:{port}"], stdin=subprocess.PIPE, stdout=out, stderr=subprocess.STDOUT, cwd=d, text=True)
        try:
            p.stdin.write(f"/{command} " + json.dumps({"save_at": save_at, "speed": 1000, **cfg}) + "\n")
            p.stdin.flush()
            stop = time.time() + 420   # drawing two buses takes minutes on a busy machine
            while time.time() < stop and p.poll() is None and max(reports(d), default=0) < end:
                time.sleep(0.5)
        finally:
            p.terminate()
            p.wait(30)
    return d


@pytest.mark.parametrize("name, cfg", [("all", {"start": "base", "campus": True, "space": True}), ("no-research", {"start": "base", "known": "none"}),
                                       ("new-game", {"start": "scratch", "campus": False, "space": False})])
def test_reloaded_world_builds_on_exactly_like_one_never_reloaded(tmp_path, name, cfg):
    d = serve(f"test-save-server-{name}", cfg)
    log = (d / "stdout.txt").read_text()
    assert "Cannot serialise" not in log and "non-recoverable" not in log
    straight = reports(d)
    assert max(straight, default=0) >= END, log[-800:]
    kept = tmp_path / "mid.zip"
    kept.write_bytes((d / "saves/forge-mid.zip").read_bytes())

    run = forge.run(f"test-save-resumed-{name}", {"max_ticks": END - SAVE_AT + 5}, mod_dir=ROOT / "forge/belt", save=kept)
    assert "non-recoverable" not in (Path(run["dir"]) / "stdout.txt").read_text()
    resumed = reports(run["dir"])
    later = [t for t in resumed if SAVE_AT < t <= END]
    assert len(later) >= 5
    for t in later:
        for key in ("built", "made", "queue", "active"):
            assert json.dumps(resumed[t][key], sort_keys=True) == json.dumps(straight[t][key], sort_keys=True), (t, key)


def test_reloaded_colony_builds_on_exactly_like_one_never_reloaded(tmp_path):
    """Home from endless chests, the engineer on Vulcanus, the freighter on its way: all of it has to come back from the save."""
    at, end = 229200, 241200
    d = serve("test-save-server-colony", {"bench": "planets", "planets": ["vulcanus"], "max_ticks": 1000000, "stop_at": "none"}, at, end)
    log = (d / "stdout.txt").read_text()
    assert "Cannot serialise" not in log and "non-recoverable" not in log
    straight = reports(d)
    assert max(straight, default=0) >= end, log[-800:]
    trip = straight[end]["far"]["trips"][0]
    assert trip[0] == "vulcanus" and trip[2]["built"], trip[:2]
    kept = tmp_path / "mid.zip"
    kept.write_bytes((d / "saves/forge-mid.zip").read_bytes())
    run = forge.run("test-save-resumed-colony", {"max_ticks": end - at + 5}, mod_dir=ROOT / "forge/belt", save=kept)
    assert "non-recoverable" not in (Path(run["dir"]) / "stdout.txt").read_text()
    resumed = reports(run["dir"])
    later = [t for t in resumed if at < t <= end]
    assert len(later) >= 5
    for t in later:
        a, b = resumed[t]["far"], straight[t]["far"]
        for key in ("built", "made", "queue", "active"):
            assert json.dumps(a["trips"][0][2][key], sort_keys=True) == json.dumps(b["trips"][0][2][key], sort_keys=True), (t, key)
        assert a["hub"] == b["hub"] and a.get("at") == b.get("at"), t
