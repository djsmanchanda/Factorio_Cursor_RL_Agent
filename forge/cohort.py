#!/usr/bin/env python3
# Path: forge/cohort.py | Purpose: Run a set of Forge worlds from a frozen copy of the code, here or on another machine, and collect the results.
"""cohort.py NAME ARMS.json --ticks N [--host miniship] [--workers 10] [--mod belt]

ARMS.json maps an arm name to its configuration. The code is frozen under <lab>/code/NAME, the worlds run in a systemd user unit
with a deadline, so neither a dropped connection nor a restart of the caller stops them. Results land in <lab>/cohorts/NAME.json;
the event log of every world is copied back to the local lab. `--wait` follows an earlier launch."""
import argparse, json, os, shlex, subprocess, sys, time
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
    jobs = {f"{name}-{k}": {"max_ticks": ticks, **v} for k, v in arms.items()}
    for r in forge.sweep(jobs, workers, mode=mode, mod_dir=ROOT / "forge" / mod, timeout=deadline - 60, load_rows=False):
        out[r["name"]] = {"cfg": arms[r["name"][len(name) + 1:]], "code": r["code"], "wall": r["wall"],
                          **summary(forge.iter_rows(r["dir"])), "error": r["error"][:500]}
        path.write_text(json.dumps(out, indent=1))


def sh(host, cmd, **kw):
    return subprocess.run(["ssh", "-o", "BatchMode=yes", host, cmd] if host else ["bash", "-c", cmd], capture_output=True, text=True, **kw)


def launch(a):
    lab = "forge-lab" if a.host else str(LAB)
    code = f"{lab}/code/{a.name}"
    sh(a.host, f"rm -rf {shlex.quote(code)} && mkdir -p {shlex.quote(code)}/saves").check_returncode()
    to = f"{a.host}:" if a.host else ""
    subprocess.run(["rsync", "-a", "--exclude", "__pycache__", str(ROOT / "forge"), f"{to}{code}/"], check=True)
    subprocess.run(["rsync", "-a", str(ROOT / "saves/mod_playground.zip"), f"{to}{code}/saves/"], check=True)
    subprocess.run(["rsync", "-a", a.arms, f"{to}{code}/arms.json"], check=True)
    base = "$HOME/forge-lab" if a.host else str(LAB)
    r = sh(a.host, f'systemd-run --user --unit forge-{a.name} --collect -p RuntimeMaxSec={a.deadline} --setenv=FORGE_LAB="{base}" '
                   f'/usr/bin/env python3 "{base}/code/{a.name}/forge/cohort.py" {a.name} - --work --ticks {a.ticks} --workers {a.workers} --mode {a.mode} --mod {a.mod} --deadline {a.deadline}')
    if r.returncode:
        sys.exit(r.stderr)


def wait(a):
    while sh(a.host, f"systemctl --user is-active forge-{a.name}").stdout.strip() == "active":
        time.sleep(5)
    if a.host:
        (LAB / "cohorts").mkdir(exist_ok=True)
        subprocess.run(["rsync", "-a", f"{a.host}:forge-lab/cohorts/{a.name}.json", str(LAB / "cohorts/")], check=True)
        subprocess.run(["rsync", "-a", "--include=/%s-*/" % a.name, "--include=/*/script-output/", "--include=/*/script-output/**", "--exclude=*",
                        f"{a.host}:forge-lab/runs/", str(LAB / "runs/")], check=True)
    show(a.name)


def show(name):
    for k, v in sorted(json.loads((LAB / "cohorts" / f"{name}.json").read_text()).items()):
        m = v["milestones"]
        print(k, "exit", v["code"], "wall", v["wall"], "end", v["end"], "built", v["built"], "left", v["queue"], {x: m[x] for x in sorted(m, key=m.get) if x not in ("red", "green", "blue", "purple")}, v["error"][:200])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("name"); ap.add_argument("arms", nargs="?"); ap.add_argument("--ticks", type=int, default=600000); ap.add_argument("--host", default="")
    ap.add_argument("--workers", type=int, default=0, help="games at once (0: what --mode allows)"); ap.add_argument("--mode", choices=("many", "single"), default="many", help="most ticks over all games, or the soonest end of each one"); ap.add_argument("--mod", default="belt"); ap.add_argument("--deadline", type=int, default=5400)
    ap.add_argument("--wait", action="store_true", help="follow a cohort already launched"); ap.add_argument("--work", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.work:
        work(a.name, a.ticks, a.workers, a.mod, a.deadline, a.mode)
    else:
        if not a.wait:
            launch(a)
        wait(a)
