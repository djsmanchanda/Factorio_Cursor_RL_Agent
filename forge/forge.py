#!/usr/bin/env python3
# Path: forge/forge.py | Purpose: Run Forge worlds headless at full speed, one or many at a time, and collect results.
"""Client for the shared Forge Operations queue. Only the worker starts engines."""
import argparse, concurrent.futures as cf, fcntl, hashlib, json, os, re, shutil, socket, subprocess, sys, tempfile, time, uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAB = Path(os.environ.get("FORGE_LAB", Path.home() / "forge-lab")).resolve()
MODS = ["base", "elevated-rails", "quality", "recycler", "space-age", "factorio_forge"]


# Maps besides the playground: "KIND-SEED", made on first use. "rich" has the playground's own settings on other ground, "plain" is what the game offers
# a new player. Biters are peaceful on all of them: Forge builds no defences.
ORE = ("coal", "copper-ore", "crude-oil", "iron-ore", "stone", "uranium-ore")
KINDS = {
    "rich": {"starting_area": 4, "autoplace_controls": {**{n: {"frequency": 2, "size": 2, "richness": 2} for n in ORE}, "enemy-base": {"frequency": 0.75, "size": 2, "richness": 1}}},
    "plain": {},
}


# Two ways to use a machine (measured on 8 cores / 16 threads, docs/overhaul/evidence/forge_threads_20261224.json):
#   "many"   the most ticks a second over all games: as many games at once as memory and cores carry
#   "single" the soonest end of one game: one at a time, exclusive across the managed lab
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
        return 1
    budget = game_budget()
    if budget is None:
        return 1  # Only a client waiter until admission resumes.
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


def capacity(limit=None, memory=0, *, reserve=KEEP_GB, minimum=0):
    """Called with .gate held. Leave space for this launch and existing small games."""
    budget = game_budget()
    cap = _limit("at_once", int, float("inf"))
    if budget is None or cap is None:
        return
    budget = max(minimum, budget)
    games, own, growth = game_load(budget)
    if (own if limit is None else games) >= cap:
        return
    free = available()
    if (limit is not None and games >= limit) or free < max(memory, reserve + budget + growth):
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


def env():
    """Large memory pages for the game's own memory: a world is hundreds of MB read every tick (+13%, same results)."""
    old = os.environ.get("GLIBC_TUNABLES")
    return {**os.environ, "GLIBC_TUNABLES": (old + ":" if old else "") + "glibc.malloc.hugetlb=1"}


def validate_name(name):
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_-]{0,150}", name):
        raise ValueError(f"invalid Forge name: {name!r}")
    return name


def atomic(path, value):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as out:
        json.dump(value, out, sort_keys=True, allow_nan=False)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, path)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def mod_digest(mod):
    return hashlib.sha256(json.dumps([
        (str(p.relative_to(mod)), digest(p)) for p in sorted(mod.rglob("*")) if p.is_file()
    ]).encode()).hexdigest()


def provenance(mod, owner=None):
    """Resolve the source checkout, even when another worktree submitted the mod."""
    source = Path(mod).resolve()
    owner = owner or os.getenv("T3CODE_THREAD_ID") or os.getenv("FORGE_OWNER") or os.getenv("CODEX_THREAD_ID")
    if not owner or not owner.strip():
        raise ValueError("Set FORGE_OWNER or pass --owner when running outside a T3 thread")

    def git(where, *args):
        return subprocess.check_output(["git", "-C", where, *args], text=True, stderr=subprocess.DEVNULL).strip()

    generated = False
    try:
        root = Path(git(source, "rev-parse", "--show-toplevel"))
        if not git(source, "ls-files", "--", "."):
            generated = True
            root = ROOT
    except subprocess.CalledProcessError:
        # A generated test mod has no repository. Attribute its launcher and
        # preserve the actual frozen bytes separately.
        generated = True
        root = ROOT
    commit = git(root, "rev-parse", "--verify", "HEAD")
    branch = git(root, "branch", "--show-current") or "DETACHED"
    return dict(branch=branch, commit=commit, owner=owner.strip(), submit_host=socket.gethostname(),
                thread=os.getenv("T3CODE_THREAD_ID"), agent=os.getenv("CODEX_THREAD_ID") or owner.strip(), generated=generated,
                dirty=bool(git(root, "status", "--porcelain", "--untracked-files=normal")),
                source_root=str(root), source_mod=str(source), mod_sha256=mod_digest(source))


def stage(name, mod_dir, save, threads=1):
    d = LAB / "runs" / validate_name(name)
    d.mkdir(parents=True)  # exclusive claim, including already completed runs
    shutil.copytree(mod_dir, d / "mods/factorio_forge")
    (d / "mods/mod-list.json").write_text(json.dumps({"mods": [{"name": m, "enabled": True} for m in MODS]}))
    (d / "config.ini").write_text(f"[path]\nread-data={LAB}/runtime/data\nwrite-data={d}\n[other]\ncheck-updates=false\n"
                                  f"update-runner-threads-count={threads}\n")
    if save is not None:
        shutil.copyfile(save, d / "start.zip")
    return d


def submit(name, ticks, mod, cfg, resume=None, seconds=10800, *, save=None, mode="many",
           owner=None, origin=None, cohort=None, command=None, workers=0):
    validate_name(name)
    if type(workers) is not int or workers < 0:
        raise ValueError("invalid worker limit")
    if not isinstance(cfg, dict) or type(ticks) is not int or type(seconds) is not int:
        raise ValueError("expected a configuration object and integer ticks and timeout")
    if mode not in ("many", "single") or min(ticks, seconds) <= 0:
        raise ValueError("expected many or single and positive ticks and timeout")
    if command and not re.fullmatch("forge[a-z0-9-]*", command):
        raise ValueError("invalid test command")
    if not (mod / "control.lua").is_file():
        raise FileNotFoundError(mod / "control.lua")
    origin = origin or provenance(mod, owner)
    if not all(origin.get(k) for k in ("commit", "branch", "owner", "mod_sha256")):
        raise ValueError("missing frozen source identity")
    seed = cfg.get("map") if not resume else None
    if seed is not None and (not isinstance(seed, str) or not re.fullmatch(r"(plain|rich)-[0-9]+", seed)):
        raise ValueError("invalid map")
    source = resume or (LAB / "maps" / (seed + ".zip") if seed else save or ROOT / "saves/mod_playground.zip")
    if not source.is_file() and not seed:
        raise FileNotFoundError(source)
    jobs = LAB / "fifo"
    jobs.mkdir(parents=True, exist_ok=True)
    policy = fifo_policy()
    if policy is not None and not policy.get("managed"):
        raise RuntimeError("old worker active, wait for the Forge Operations worker")
    d = stage(name, mod, source if source.is_file() else None)
    if mod_digest(d / "mods/factorio_forge") != origin["mod_sha256"]:
        raise ValueError("mod changed during freeze")
    job = dict(name=name, ticks=ticks, seconds=seconds, resume=bool(resume), command=command,
               source=str(source.resolve()), mod=str(mod.resolve()), cfg={**cfg, "max_ticks": ticks} if not command else cfg,
               mode=mode, origin=origin, cohort=cohort, workers=workers, submitted=time.time(),
               config_sha256=digest(d / "config.ini"), mods_sha256=digest(d / "mods/mod-list.json"),
               save_sha256=digest(d / "start.zip") if (d / "start.zip").exists() else None)
    with (jobs / ".submit").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lock.seek(0)
        seq = int(lock.read() or 0) + 1
        lock.seek(0)
        lock.truncate()
        lock.write(str(seq))
        lock.flush()
        job["ticket"] = f"{seq:012}-{name}"
        atomic(d / "job.json", job)
        (d / "job.sha256").write_text(digest(d / "job.json"))
        (jobs / (job["ticket"] + ".waiting")).hardlink_to(d / "job.json")
    return d


def worker_ready():
    policy = fifo_policy() or {}
    if not policy.get("managed"):
        return False
    try:
        status = json.loads((LAB / "fifo/status.json").read_text())
        return time.time() - status["time"] <= 60 and status["worker"]["pid"] == policy["pid"]
    except (KeyError, OSError, ValueError, TypeError):
        return False


def wait(d, *, load_rows=True):
    receipt = d / "result.json"
    ticket = json.loads((d / "job.json").read_text())["ticket"]
    while not receipt.is_file():
        if (LAB / "fifo" / (ticket + ".held")).exists():
            raise RuntimeError(f"ticket held: {ticket}")
        if not worker_ready():
            if receipt.exists():
                break
            raise RuntimeError(f"Forge worker offline. Inspect {d.name} with fifo.py show before resuming")
        time.sleep(0.5)
    result = json.loads(receipt.read_text())
    if result.get("ticket") != ticket:
        raise RuntimeError(f"receipt mismatch for {d.name}")
    if load_rows:
        result["rows"] = rows(d)
    return result


def run(name, cfg, mod_dir=ROOT / "forge/mod", save=ROOT / "saves/mod_playground.zip", timeout=3600,
        threads=1, *, load_rows=True, mode="many", owner=None, origin=None, cohort=None, command=None, end=None):
    if threads != 1:
        raise ValueError("Forge uses one update thread")
    if not worker_ready():
        raise RuntimeError("start the Forge Operations worker first (fifo.py start)")
    # Repeated tests retain each attempt instead of deleting the last run.
    if not cohort and (LAB / "runs" / validate_name(name)).exists():
        name = f"{name}-{uuid.uuid4().hex[:10]}"
    d = submit(name, end or cfg.get("max_ticks", 400000), mod_dir, cfg, seconds=timeout, save=save,
               mode=mode, owner=owner, origin=origin, cohort=cohort, command=command)
    return wait(d, load_rows=load_rows)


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
    origin = r["origin"]
    print(f"{origin['branch']}@{origin['commit']}  owner {origin['owner']}")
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
        pending = {ex.submit(run, n, c, mode=mode, **kw) for n, c in jobs.items()}
        for f in cf.as_completed(pending):
            pending.remove(f)
            yield f.result()


def choose_map(name, maps, cfg, **kwargs):
    """Draw each fresh start through Operations, then start the winner from tick zero."""
    if "map" in cfg or cfg.get("start", "scratch") != "scratch":
        raise ValueError("--maps needs a fresh scratch start without a pinned map")
    if not maps or any(not re.fullmatch(r"(plain|rich)-[0-9]+", seed) for seed in maps):
        raise ValueError("expected plain-SEED or rich-SEED candidates")
    choices = []
    for i, seed in enumerate(dict.fromkeys(maps)):
        probe = dict(cfg, map=seed, scout=True, max_ticks=1)
        result = run(f"{name}-scout-{i}", probe, mod_dir=ROOT / "forge/belt", **kwargs)
        row = next((r for r in result["rows"] if r["event"] == "scout"), None)
        if result["state"] != "done" or not row or row["fail"] or not row["wood"] or not row["campus"]:
            print(seed, "no viable opening", result["state"])
            continue
        print(seed, "rate", row["rate"], "nearby trees", row["trees"])
        choices.append((-row["rate"], row["trees"], i, seed))
    if not choices:
        raise RuntimeError("no candidate produced a viable opening")
    return min(choices)[-1]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("name"); ap.add_argument("--cfg", default="{}"); ap.add_argument("--ticks", type=int, default=60000)
    ap.add_argument("--every", type=int, default=1)
    ap.add_argument("-q", action="store_true", help="one line per report")
    ap.add_argument("--mod", default="mod", help="mod directory under forge/")
    ap.add_argument("--mode", choices=("many", "single"), default="many")
    ap.add_argument("--owner")
    ap.add_argument("--maps", nargs="+", help="choose among fresh belt maps by design rate and nearby trees")
    a = ap.parse_args()
    cfg = {"max_ticks": a.ticks, **json.loads(a.cfg)}
    if a.maps:
        if a.mod != "belt":
            ap.error("--maps requires --mod belt")
        cfg["map"] = choose_map(a.name, a.maps, cfg, mode=a.mode, owner=a.owner)
        print("Selected", cfg["map"])
    result = run(a.name, cfg, mod_dir=ROOT / "forge" / a.mod, mode=a.mode, owner=a.owner)
    show(result, a.every, a.q)
    if result["state"] == "timeout":
        sys.exit(124)
    code = result["code"]
    sys.exit((code if code >= 0 else 128 - code) if isinstance(code, int) else 1)
