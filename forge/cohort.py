#!/usr/bin/env python3
# Path: forge/cohort.py | Purpose: Run a set of Forge worlds from a frozen copy of the code, here or on another machine, and collect the results.
"""cohort.py NAME ARMS.json --ticks N [--host miniship] [--workers 10] [--mod belt]

ARMS.json maps an arm name to its configuration. The code is frozen under <lab>/code/NAME, the worlds run in a systemd user unit
with a deadline, so neither a dropped connection nor a restart of the caller stops them. Results land in <lab>/cohorts/NAME.json;
interrupted workers leave NAME.partial. Use a new name for every submission.
The event log of every world is copied back to the local lab. `--wait` follows an earlier launch."""
import argparse, filecmp, json, os, re, shlex, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAB = Path(os.environ.get("FORGE_LAB", Path.home() / "Github_Desktop/Factorio_Cursor_RL_Agent/data/forge-lab"))


def summary(events):
    milestones, last = {}, {}
    for row in events:
        if row["event"] == "milestone":
            milestones[row["name"]] = row["tick"]
        elif row["event"] == "report":
            last = row
    return {"milestones": milestones, "end": last.get("tick"),
            "built": sum(last.get("built", {}).values()), "queue": last.get("queue")}


def work(name, ticks, workers, mod, deadline, mode="many"):
    """Runs on the machine that simulates."""
    sys.path.insert(0, str(ROOT / "forge"))
    import forge
    arms = json.loads((ROOT / "arms.json").read_text())
    out, path = {}, forge.LAB / "cohorts" / f"{name}.json"
    path.parent.mkdir(exist_ok=True)
    partial = path.with_suffix(".partial")
    if os.path.lexists(path):
        sys.exit(f"Result already exists: {path}")
    partial.touch(exist_ok=False)
    jobs = {f"{name}-{k}": {"max_ticks": ticks, **v} for k, v in arms.items()}
    for r in forge.sweep(jobs, workers, mode=mode, mod_dir=ROOT / "forge" / mod, timeout=deadline - 60, load_rows=False):
        out[r["name"]] = {"cfg": arms[r["name"][len(name) + 1:]], "code": r["code"], "wall": r["wall"],
                          **summary(forge.iter_rows(r["dir"])), "error": r["error"][:500]}
        partial.write_text(json.dumps(out, indent=1))
    if not jobs or out.keys() != jobs.keys():
        sys.exit(f"Incomplete sweep for {name}")
    # Only a normally exhausted sweep publishes. link() cannot overwrite another result.
    path.hardlink_to(partial)
    partial.unlink()


def sh(host, cmd, **kw):
    return subprocess.run(["ssh", "-o", "BatchMode=yes", host, cmd] if host else ["bash", "-c", cmd], capture_output=True, text=True, **kw)


def launch(a):
    lab = "forge-lab" if a.host else str(LAB)
    code = f"{lab}/code/{a.name}"
    if a.host and any(os.path.lexists(LAB / path) for path in
                      (f"code/{a.name}", f"cohorts/{a.name}.json", f"cohorts/{a.name}.partial")):
        sys.exit(f"Local cohort {a.name} already exists")
    # mkdir without -p is the ownership claim on the simulation host, even for simultaneous submissions.
    claim = sh(a.host, f'lab={shlex.quote(lab)} && '
                       f'result="$lab/cohorts/{a.name}" && '
                       'test ! -e "$result.json" && test ! -L "$result.json" && '
                       'test ! -e "$result.partial" && test ! -L "$result.partial" && '
                       f'mkdir -p "$lab/code" && mkdir "$lab/code/{a.name}" && mkdir "$lab/code/{a.name}/saves"')
    if claim.returncode:
        sys.exit(f"Cannot reserve cohort {a.name} (already exists or inaccessible): {claim.stderr}")
    to = f"{a.host}:" if a.host else ""
    subprocess.run(["rsync", "-a", "--exclude", "__pycache__", str(ROOT / "forge"), f"{to}{code}/"], check=True)
    subprocess.run(["rsync", "-a", str(ROOT / "saves/mod_playground.zip"), f"{to}{code}/saves/"], check=True)
    subprocess.run(["rsync", "-aL", a.arms, f"{to}{code}/arms.json"], check=True)
    base = '"$HOME/forge-lab"' if a.host else shlex.quote(str(LAB))
    # Let systemd retain failed units. A successful transient unit may already be unloaded by --wait.
    r = sh(a.host, f'lab={base} && systemd-run --user --unit forge-{a.name} -p RuntimeMaxSec={a.deadline} --setenv=FORGE_LAB="$lab" '
                   f'/usr/bin/env python3 "$lab/code/{a.name}/forge/cohort.py" {a.name} - --work --ticks {a.ticks} --workers {a.workers} --mode {a.mode} --mod {shlex.quote(a.mod)} --deadline {a.deadline}')
    if r.returncode:
        sys.exit(r.stderr)


def read_results(lab, name):
    arms = json.loads((lab / "code" / name / "arms.json").read_text())
    out = json.loads((lab / "cohorts" / f"{name}.json").read_text())
    if not isinstance(arms, dict) or not arms or not isinstance(out, dict):
        raise ValueError("expected nonempty arm and result mappings")
    expected = {f"{name}-{key}": cfg for key, cfg in arms.items()}
    if out.keys() != expected.keys():
        raise ValueError("results do not match the frozen arms")
    fields = {"cfg", "code", "wall", "milestones", "end", "built", "queue", "error"}
    for key, row in out.items():
        if not isinstance(row, dict) or not fields <= row.keys() or row["cfg"] != expected[key]:
            raise ValueError(f"incomplete or mismatched result for {key}")
    return out


def collect_logs(host, out, tmp):
    # A previous local game may have logs even when this arm crashed before its first row.
    # Compare repeat downloads in full and never merge remote output into a local run.
    for key in out:
        if Path(key).name != key or any(c in key for c in "*?[]\\"):
            raise ValueError(f"invalid run name {key!r}")
    subprocess.run(["rsync", "-a", *(f"--include=/{key}/" for key in out),
                    "--include=/*/script-output/", "--include=/*/script-output/**", "--exclude=*",
                    f"{host}:forge-lab/runs/", str(tmp)], check=True)
    runs = LAB / "runs"
    runs.mkdir(exist_ok=True)
    for key in out:
        src, dest = tmp / key / "script-output", runs / key / "script-output"
        if dest.parent.exists():
            def files(folder):
                return {p.relative_to(folder) for p in folder.rglob("*") if p.is_file()}
            names = files(src)
            if names != files(dest) or any(not filecmp.cmp(src / n, dest / n, shallow=False) for n in names):
                raise ValueError(f"conflicting local logs for {key}")
        elif src.is_dir():
            dest.parent.mkdir()
            src.rename(dest)


def retrieve(host, name):
    dest = LAB / "cohorts" / f"{name}.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    # A failed fetch must never fall back to a previous local copy, even on a repeated --wait.
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        subprocess.run(["rsync", "-aR", f"{host}:forge-lab/./code/{name}/arms.json",
                        f"{host}:forge-lab/./cohorts/{name}.json", tmp], check=True)
        out = read_results(Path(tmp), name)
        fresh = Path(tmp) / "cohorts" / dest.name
        if dest.is_symlink() or (dest.exists() and dest.read_bytes() != fresh.read_bytes()):
            raise ValueError(f"conflicting local result {dest}")
        collect_logs(host, out, Path(tmp) / "runs")
        try:
            dest.hardlink_to(fresh)
        except FileExistsError:
            if dest.is_symlink() or dest.read_bytes() != fresh.read_bytes():
                raise
        return out


def wait(a):
    while True:
        r = sh(a.host, f"systemctl --user is-active forge-{a.name}")
        state = r.stdout.strip()
        if r.returncode in (0, 3, 4) and state in ("inactive", "unknown"):
            break
        if r.returncode not in (0, 3) or state not in ("activating", "active", "reloading", "deactivating"):
            sys.exit(f"Cannot confirm completion of forge-{a.name}: {state} {r.stderr}")
        time.sleep(5)
    try:
        out = retrieve(a.host, a.name) if a.host else read_results(LAB, a.name)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Cannot collect cohort {a.name}: {exc}")
    for k, v in sorted(out.items()):
        m = v["milestones"]
        print(k, "exit", v["code"], "wall", v["wall"], "end", v["end"], "built", v["built"], "left", v["queue"], {x: m[x] for x in sorted(m, key=m.get) if x not in ("red", "green", "blue", "purple")}, v["error"][:200])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("name"); ap.add_argument("arms", nargs="?"); ap.add_argument("--ticks", type=int, default=600000); ap.add_argument("--host", default="")
    ap.add_argument("--workers", type=int, default=0, help="games at once (0: what --mode allows)"); ap.add_argument("--mode", choices=("many", "single"), default="many", help="most ticks over all games, or the soonest end of each one"); ap.add_argument("--mod", default="belt"); ap.add_argument("--deadline", type=int, default=5400)
    ap.add_argument("--wait", action="store_true", help="follow a cohort already launched"); ap.add_argument("--work", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", a.name):
        ap.error("invalid cohort name")
    if not (a.work or a.wait or a.arms):
        ap.error("ARMS.json required for launch")
    if a.work:
        work(a.name, a.ticks, a.workers, a.mod, a.deadline, a.mode)
    else:
        if not a.wait:
            launch(a)
        wait(a)
