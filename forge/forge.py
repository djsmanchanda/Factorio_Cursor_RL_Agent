#!/usr/bin/env python3
# Path: forge/forge.py | Purpose: Run Forge worlds headless at full speed, one or many at a time, and collect results.
"""Each run is one Factorio process in --test-save mode: no server, no RCON, no network ports."""
import argparse, concurrent.futures as cf, contextlib, fcntl, json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAB = Path(os.environ.get("FORGE_LAB", Path.home() / "Github_Desktop/Factorio_Cursor_RL_Agent/data/forge-lab"))
MODS = ["base", "elevated-rails", "quality", "recycler", "space-age", "factorio_forge"]


# Maps besides the playground: "KIND-SEED", made on first use. "rich" has the playground's own settings on other ground, "plain" is what the game offers
# a new player. Biters are peaceful on all of them: Forge builds no defences.
ORE = ("coal", "copper-ore", "crude-oil", "iron-ore", "stone", "uranium-ore")
KINDS = {
    "rich": {"starting_area": 4, "autoplace_controls": {**{n: {"frequency": 2, "size": 2, "richness": 2} for n in ORE}, "enemy-base": {"frequency": 0.75, "size": 2, "richness": 1}}},
    "plain": {},
}


def world(name):
    path = LAB / "maps" / f"{name}.zip"
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    # The thread pool and separate cohorts can request the same new seed together.
    # Keep the lock inode in place, even after publication, for callers already waiting.
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.exists():
            return path
        kind, seed = name.rsplit("-", 1)
        with tempfile.TemporaryDirectory(prefix=f"make-{name}-", dir=path.parent) as tmp:
            d = Path(tmp)
            (d / "mods").mkdir(parents=True)
            (d / "mods/mod-list.json").write_text(json.dumps({"mods": [{"name": m, "enabled": True} for m in MODS[:-1]]}))
            (d / "config.ini").write_text(f"[path]\nread-data={LAB}/runtime/data\nwrite-data={d}\n[other]\ncheck-updates=false\n")
            (d / "gen.json").write_text(json.dumps({"peaceful_mode": True, **KINDS[kind]}))
            cmd = [str(LAB / "runtime/bin/x64/factorio"), "-c", str(d / "config.ini"), "--mod-directory", str(d / "mods"),
                   "--create", str(d / "map.zip"), "--map-gen-settings", str(d / "gen.json"), "--map-gen-seed", seed]
            with turn():
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            if r.returncode:
                raise RuntimeError(r.stdout[-2000:])
            os.replace(d / "map.zip", path)
    return path


# Two ways to use a machine (measured on 8 cores / 16 threads, docs/overhaul/evidence/forge_threads_20261224.json):
#   "many"   the most ticks a second over all games: as many games at once as memory and cores carry
#   "single" the soonest end of one game: two at a time, so that they hardly slow each other down
# Either way a Forge world gets ONE update thread. Its time goes into the mod's script and the inserters, which Factorio runs on one thread; a second thread
# only waits (2 threads -3%, 16 threads -18%). A base of tens of thousands of belts and machines is different: pass threads=4 to 8 there (+33%).
GAME_GB, KEEP_GB = 2.5, 3   # minimum per game and reserve for the rest of the host (GiB)


def _limit(name, parse, default):
    """Only a missing file means default. A partial rewrite pauses admission until the next poll."""
    try:
        return parse((LAB / name).read_text())
    except FileNotFoundError:
        return default
    except (OSError, ValueError):
        return None


def game_budget():
    """A floor for each game's growth, not a prediction of its final size."""
    value = _limit("game_gib", float, GAME_GB)
    if value is not None and 0 < value < float("inf"):
        return value


def available():
    return next(int(line.split()[1]) for line in Path("/proc/meminfo").read_text().splitlines()
                if line.startswith("MemAvailable:")) / 2**20


def workers(mode="many"):
    if mode == "single":
        return 2
    budget = game_budget()
    if budget is None:
        return 1  # This thread will wait in turn() for a valid budget.
    return int(max(1, min((available() - KEEP_GB) / budget, (os.cpu_count() or 4) * 3 // 4)))


def _games():
    for comm in Path("/proc").glob("[0-9]*/comm"):
        try:
            if comm.read_text(errors="replace").strip() == "factorio":
                yield comm.parent
        except OSError:
            continue  # A process may have exited during the scan.


def game_load(budget):
    """Count all games for the FIFO, reserving unallocated memory only for this lab."""
    games = own = 0
    growth = 0
    exe = os.fsencode(LAB / "runtime/bin/x64/factorio")
    for proc in _games():
        games += 1
        try:
            if (proc / "cmdline").read_bytes().split(b"\0", 1)[0] != exe:
                continue
            own += 1
            status = (proc / "status").read_text().splitlines()
            private = next((int(s.split()[1]) for s in status if s.startswith("RssAnon:")), 0) / 2**20
            growth += max(0, budget - private)
        except OSError:
            continue  # A process may have exited during the scan.
    return games, own, growth


def running():
    return game_load(0)[1]


def capacity(limit=None, memory=0):
    """Called with .gate held. Leave space for this launch and existing small games."""
    budget = game_budget()
    cap = _limit("at_once", int, float("inf"))
    if budget is None or cap is None:
        return
    games, own, growth = game_load(budget)
    if (own if limit is None else games) >= cap:
        return
    free = available()
    if (limit is not None and games >= limit) or free < max(memory, KEEP_GB + budget + growth):
        return
    return games, free


def fifo_policy():
    """Only a worker holding the exclusive lock owns the limits on disk."""
    path = LAB / "fifo/.worker"
    if path.exists():
        with path.open() as worker:
            try:
                fcntl.flock(worker, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                # An old or starting worker has not published a policy. Yield to it.
                try:
                    return json.load(worker)
                except ValueError:
                    return {}


def mark_start(source):
    # The gate serializes writers. An interrupted write must not strand a worker.
    tmp = LAB / ".last_start.tmp"
    tmp.write_text(json.dumps([source, time.monotonic()]))
    tmp.replace(LAB / ".last_start")


def cooling_down(source):
    path = LAB / ".last_start"
    if not path.exists():
        return False
    previous, started = json.loads(path.read_text())
    if source == previous == "fifo":
        return False  # The worker already enforces its own gap between tickets.
    policy = fifo_policy()
    return bool(policy) and 0 <= time.monotonic() - started < policy["gap"]


@contextlib.contextmanager
def turn():
    """Direct launches share a live worker's limits and yield to its waiting tickets."""
    warned = False
    while True:
        with (LAB / ".gate").open("a") as gate:
            fcntl.flock(gate, fcntl.LOCK_EX)
            policy = fifo_policy()
            if policy is None:
                ready = capacity()
            elif policy and not any((LAB / "fifo").glob("*.waiting")) and not cooling_down("direct"):
                ready = capacity(policy["limit"], policy["memory"])
            else:
                ready = None
            if ready:
                if policy:
                    mark_start("direct")
                yield
                return
        if not warned:
            print("Waiting for Forge capacity. Check available RAM, game_gib, at_once and the FIFO worker.", file=sys.stderr)
            warned = True
        time.sleep(2)  # Never hold the gate while waiting for a ticket or memory.


def env():
    """Large memory pages for the game's own memory: a world is hundreds of MB read every tick (+13%, same results)."""
    old = os.environ.get("GLIBC_TUNABLES")
    return {**os.environ, "GLIBC_TUNABLES": (old + ":" if old else "") + "glibc.malloc.hugetlb=1"}


def _check_replacement(d, replace):
    if (d / "job.json").exists():
        raise FileExistsError(f"FIFO job already owns {d}")
    if not replace:
        raise FileExistsError(f"Run already exists: {d}")
    # Older frozen runners and standalone fixtures also launch Factorio with cwd=d.
    for proc in _games():
        try:
            active = (proc / "cwd").samefile(d)
        except OSError:
            continue
        if active:
            raise FileExistsError(f"Run already active: {d}")


@contextlib.contextmanager
def staged(name, mod_dir, save, threads=1, *, replace=True, map_name=None):
    """Keep the name locked through play or publication of the FIFO ownership record."""
    if not name or name in (".", "..") or os.path.basename(name) != name:
        raise ValueError("expected a single run name")
    d = LAB / "runs" / name
    locks = LAB / ".run-locks"
    locks.mkdir(parents=True, exist_ok=True)
    with (locks / name).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise FileExistsError(f"Run already active: {d}") from None
        if map_name:
            if d.exists():
                _check_replacement(d, replace)
            save = world(map_name)
        # A cold map can take minutes. Recheck before removing any files.
        if d.exists():
            _check_replacement(d, replace)
            shutil.rmtree(d)
        _stage(d, mod_dir, save, threads)
        yield d


def _stage(d, mod_dir, save, threads):
    d.mkdir(parents=True)
    (d / "mods").mkdir()
    shutil.copytree(mod_dir, d / "mods" / "factorio_forge")
    (d / "mods/mod-list.json").write_text(json.dumps({"mods": [{"name": m, "enabled": True} for m in MODS]}))
    (d / "config.ini").write_text(f"[path]\nread-data={LAB}/runtime/data\nwrite-data={d}\n[other]\ncheck-updates=false\n"
                                  f"update-runner-threads-count={threads}\n")
    shutil.copy(save, d / "start.zip")


def stage(name, mod_dir, save, threads=1, *, replace=True):
    with staged(name, mod_dir, save, threads, replace=replace) as d:
        return d


def run(name, cfg, mod_dir=ROOT / "forge/mod", save=ROOT / "saves/mod_playground.zip", timeout=3600, threads=1, *, load_rows=True):
    with staged(name, mod_dir, save, threads, map_name=cfg.get("map")) as d:
        return _play(d, cfg, timeout, load_rows)


def _play(d, cfg, timeout, load_rows):
    t = time.time()
    cmd = [str(LAB / "runtime/bin/x64/factorio"), "-c", str(d / "config.ini"), "--mod-directory", str(d / "mods"),
           "--test-save", str(d / "start.zip"), "--test-ticks", str(cfg.get("max_ticks", 400000) + 10), "--test-arg", json.dumps(cfg)]
    with open(d / "stdout.txt", "w") as out:
        try:
            with turn():
                t = time.time()   # (the wait for a turn does not count)
                game = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, cwd=d, env=env())
            code = game.wait(timeout)
        except subprocess.TimeoutExpired:
            game.kill()
            game.wait()
            code = "timeout"
    log = (d / "stdout.txt").read_text()
    err = log[log.find("non-recoverable") - 60:][:1500] if "non-recoverable" in log else ""
    result = {"name": d.name, "code": code, "wall": round(time.time() - t, 1), "dir": str(d), "error": err}
    if load_rows:
        result["rows"] = rows(d)
    return result


def iter_rows(d):
    """Read complete records only. A truncated write must not hide earlier corruption."""
    path = Path(d) / "script-output/forge.jsonl"
    if path.exists():
        with path.open("rb") as log:
            for line in log:
                if line.endswith(b"\n"):
                    yield json.loads(line)


def rows(d):
    return list(iter_rows(d))


def show(r, every=1, quiet=False):
    print(f"== {r['name']} code={r['code']} wall={r['wall']}s {r['error']}")
    n = 0
    for x in r["rows"]:
        if x["event"] == "inspect":
            for k, v in sorted(x["e"].items()): print("      ", v, k)
            continue
        if x["event"] != "report":
            print("  ", x["tick"], json.dumps({k: v for k, v in x.items() if k not in ("tick", "cfg")})[:1800]); continue
        n += 1
        if n % every: continue
        m = {k.replace("-plate", "").replace("-circuit", "").replace("-science-pack", ""): v for k, v in x["made"].items() if v}
        print("  ", x["tick"], "built", x["built"], "| q/act/idle", x["queue"], x["active"], x.get("idle"), "| made", m, "| pw %.2f" % (x.get("power") or 0), "load %.1f/%.1f" % (x.get("load") or 0, x.get("supply") or 0), "bots", x.get("bots"), "res", x.get("research"))
        if not quiet: print("        stock", x["stock"], "short", x.get("short"), "wait", x.get("waiting"), "stuck", x.get("stuck"), "gh", x.get("ghosted"))


def milestones(r):
    return {x["name"]: x["tick"] for x in r["rows"] if x["event"] == "milestone"}


def sweep(jobs, at_once=None, mode="many", **kw):
    """jobs: {name: cfg}. Runs them in parallel processes, `at_once` or as many as `mode` allows; yields results as they finish."""
    with cf.ThreadPoolExecutor(at_once or workers(mode)) as ex:
        pending = {ex.submit(run, n, c, **kw) for n, c in jobs.items()}
        for f in cf.as_completed(pending):
            pending.remove(f)
            yield f.result()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("name"); ap.add_argument("--cfg", default="{}"); ap.add_argument("--ticks", type=int, default=60000)
    ap.add_argument("--every", type=int, default=1)
    ap.add_argument("-q", action="store_true", help="one line per report")
    ap.add_argument("--mod", default="mod", help="mod directory under forge/")
    a = ap.parse_args()
    cfg = {"max_ticks": a.ticks, **json.loads(a.cfg)}
    result = run(a.name, cfg, mod_dir=ROOT / "forge" / a.mod)
    show(result, a.every, a.q)
    code = result["code"]
    if code == "timeout":
        sys.exit(124)
    sys.exit(code if code >= 0 else 128 - code)
