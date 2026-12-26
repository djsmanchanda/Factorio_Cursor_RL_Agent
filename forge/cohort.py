#!/usr/bin/env python3
# Path: forge/cohort.py | Purpose: Freeze a cohort once, queue every arm and collect exact terminal receipts.
"""cohort.py NAME ARMS.json [--host miniship] [--mode single|many] [--submit-only]

The shared worker owns the games. Disconnecting from the collector cannot stop
them. Reattach using NAME --wait on the same host. --deadline is per game.
"""
import argparse
import filecmp
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
LAB = Path(os.environ.get("FORGE_LAB", Path.home() / "forge-lab")).resolve()


def summary(events):
    milestones, last = {}, {}
    for row in events:
        if row["event"] == "milestone":
            milestones[row["name"]] = row["tick"]
        elif row["event"] == "report":
            last = row
    return {"milestones": milestones, "end": last.get("tick"),
            "built": sum(last.get("built", {}).values()), "queue": last.get("queue")}


def work(name):
    import forge
    freeze = json.loads((ROOT / "freeze.json").read_text())
    if freeze["name"] != name:
        raise ValueError("wrong cohort freeze")
    (ROOT / "claimed").touch(exist_ok=False)
    submitted = {}
    for arm, cfg in freeze["arms"].items():
        run = f"{name}-{arm}"
        try:
            d = forge.submit(run, cfg.get("max_ticks", freeze["ticks"]), ROOT / "forge" / freeze["mod"], cfg,
                             seconds=freeze["seconds"], mode=freeze["mode"], origin=freeze["origin"],
                             cohort=name, workers=freeze["workers"])
            submitted[run] = {"ticket": json.loads((d / "job.json").read_text())["ticket"]}
        except (OSError, ValueError, RuntimeError) as exc:
            submitted[run] = {"error": str(exc)}
        forge.atomic(ROOT / "submitted.json", submitted)


def collect(name):
    import forge
    freeze = json.loads((ROOT / "freeze.json").read_text())
    submitted = json.loads((ROOT / "submitted.json").read_text())
    if freeze["name"] != name or set(submitted) != {f"{name}-{arm}" for arm in freeze["arms"]}:
        raise RuntimeError("incomplete submission, inspect the frozen manifest")
    path = LAB / "cohorts" / (name + ".json")
    path.parent.mkdir(exist_ok=True)
    partial = path.with_suffix(".partial")
    out = {}
    while len(out) < len(submitted):
        for run, attempt in submitted.items():
            if run in out:
                continue
            d = LAB / "runs" / run
            if "error" in attempt:
                result = dict(code="submit_failed", state="submit_failed", error=attempt["error"], wall=0)
                stats = summary(())
            elif (d / "result.json").is_file():
                result = json.loads((d / "result.json").read_text())
                if result.get("ticket") != attempt["ticket"]:
                    raise RuntimeError(f"receipt mismatch for {run}")
                stats = summary(forge.iter_rows(d))
            elif (LAB / "fifo" / (attempt["ticket"] + ".held")).exists():
                raise RuntimeError(f"{run} is held, release and reattach with --wait")
            else:
                continue
            out[run] = dict(cfg=freeze["arms"][run[len(name)+1:]], origin=freeze["origin"],
                            ticket=attempt.get("ticket"), code=result["code"], state=result["state"],
                            wall=result["wall"], error=result["error"][:500], **stats)
            forge.atomic(partial, out)
        if len(out) < len(submitted):
            if not forge.worker_ready():
                raise RuntimeError("worker offline, restart the bounded worker and reattach with --wait")
            time.sleep(2)
    try:
        path.hardlink_to(partial)
    except FileExistsError:
        if json.loads(path.read_text()) != out:
            raise RuntimeError(f"conflicting result {path}")
    partial.unlink(missing_ok=True)


def remote(host, command):
    subprocess.run(["ssh", "-o", "BatchMode=yes", host, command], check=True)


def launch(a):
    import forge
    arms = json.loads(Path(a.arms).read_text())
    if not isinstance(arms, dict) or not arms or a.workers < 0 or min(a.deadline, a.ticks) <= 0:
        raise ValueError("expected a nonempty cohort and positive deadline and ticks")
    for key, cfg in arms.items():
        forge.validate_name(f"{a.name}-{key}")
        if not isinstance(cfg, dict):
            raise ValueError("each arm must be an object")
    mod = ROOT / "forge" / forge.validate_name(a.mod)
    freeze = dict(name=a.name, arms=arms, mode=a.mode, ticks=a.ticks, workers=a.workers, mod=a.mod,
                  origin=forge.provenance(mod, a.owner), seconds=a.deadline)
    code = LAB / "code" / a.name
    if code.exists() or any((LAB / "cohorts" / (a.name + ext)).exists() for ext in (".json", ".partial")):
        raise FileExistsError(f"cohort already exists: {a.name}")
    with tempfile.TemporaryDirectory() as tmp:
        if a.host:
            remote(a.host, f"test ! -e forge-lab/cohorts/{a.name}.json && test ! -e forge-lab/cohorts/{a.name}.partial "
                           f"&& mkdir -p forge-lab/code && mkdir forge-lab/code/{a.name}")
            code = Path(tmp)
        else:
            code.mkdir(parents=True)
        shutil.copytree(ROOT / "forge", code / "forge", ignore=shutil.ignore_patterns("__pycache__"))
        (code / "saves").mkdir()
        shutil.copyfile(ROOT / "saves/mod_playground.zip", code / "saves/mod_playground.zip")
        forge.atomic(code / "freeze.json", freeze)
        if a.host:
            subprocess.run(["rsync", "-a", f"{code}/", f"{a.host}:forge-lab/code/{a.name}/"], check=True)
    invoke(a, "--work")


def invoke(a, action):
    if a.host:
        remote(a.host, f'FORGE_LAB="$HOME/forge-lab" python3 forge-lab/code/{a.name}/forge/cohort.py {a.name} {action}')
    else:
        subprocess.run([sys.executable, LAB / "code" / a.name / "forge/cohort.py", a.name, action],
                       env={**os.environ, "FORGE_LAB": str(LAB)}, check=True)


def read_results(lab, name):
    freeze = json.loads((lab / "code" / name / "freeze.json").read_text())
    submitted = json.loads((lab / "code" / name / "submitted.json").read_text())
    out = json.loads((lab / "cohorts" / f"{name}.json").read_text())
    expected = {f"{name}-{arm}": cfg for arm, cfg in freeze["arms"].items()}
    if not expected or freeze["name"] != name or set(submitted) != set(expected) or set(out) != set(expected):
        raise ValueError("incomplete cohort")
    for run, row in out.items():
        if not {"state", "code", "wall", "error", "end", "built", "milestones", "cfg", "origin", "ticket"} <= row.keys():
            raise ValueError(f"incomplete result for {run}")
        if (row["cfg"] != expected[run] or row["origin"] != freeze["origin"]
                or row["ticket"] != submitted[run].get("ticket")):
            raise ValueError(f"wrong result for {run}")
    return out


def retrieve(host, name):
    """Stage only exact arms. Never overlay local runs or return a stale copy on SSH failure."""
    dest = LAB / "cohorts" / f"{name}.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp)
        base = f"{host}:forge-lab/./"
        subprocess.run(["rsync", "-aR", base + f"code/{name}/freeze.json", base + f"code/{name}/submitted.json",
                        base + f"cohorts/{name}.json", tmp], check=True)
        out = read_results(stage, name)
        fresh = stage / "cohorts" / dest.name
        if dest.is_symlink() or (dest.exists() and dest.read_bytes() != fresh.read_bytes()):
            raise ValueError(f"conflicting local result {dest}")
        runs = [run for run, row in out.items() if row["ticket"]]
        for run in runs:
            if Path(run).name != run or any(c in run for c in "*?[]"):
                raise ValueError("invalid remote arm")
        if runs:
            subprocess.run(["rsync", "-a", *(f"--include=/{run}/" for run in runs),
                            "--include=/*/script-output/", "--include=/*/script-output/**",
                            "--include=/*/job.json", "--include=/*/launch.json", "--include=/*/result.json",
                            "--exclude=*", f"{host}:forge-lab/runs/", str(stage / "runs")], check=True)
        (LAB / "runs").mkdir(exist_ok=True)
        for run in runs:
            src, target = stage / "runs" / run, LAB / "runs" / run
            receipt = (src / "result.json").read_bytes()
            if json.loads(receipt)["ticket"] != out[run]["ticket"]:
                raise ValueError(f"wrong remote run {run}")
            if target.is_symlink():
                raise ValueError(f"conflicting local run {run}")
            if target.exists():
                def logs(folder):
                    return {p.relative_to(folder) for p in (folder / "script-output").rglob("*") if p.is_file()}
                paths = logs(src)
                if (not (target / "result.json").is_file() or (target / "result.json").read_bytes() != receipt
                        or paths != logs(target) or any(not filecmp.cmp(src / n, target / n, shallow=False) for n in paths)):
                    raise ValueError(f"conflicting local run {run}")
            else:
                src.rename(target)
        if not dest.exists():
            dest.hardlink_to(fresh)
        return out


def wait(a):
    invoke(a, "--collect")
    results = retrieve(a.host, a.name) if a.host else read_results(LAB, a.name)
    for run, row in sorted(results.items()):
        print(run, row["state"], row["origin"]["branch"], row["origin"]["commit"], row["origin"]["owner"], "wall", row["wall"], "end", row["end"], "built", row["built"],
              row["milestones"], row["error"][:200])
    if any(row["code"] != 0 for row in results.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    import forge
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("name")
    ap.add_argument("arms", nargs="?")
    ap.add_argument("--ticks", type=int, default=600000)
    ap.add_argument("--host", default="", choices=("", "miniship", "starship"))
    ap.add_argument("--workers", type=int, default=0, help="additional ceiling for this cohort")
    ap.add_argument("--mode", choices=("many", "single"), default="many")
    ap.add_argument("--owner")
    ap.add_argument("--mod", default="belt")
    ap.add_argument("--deadline", type=int, default=5400)
    ap.add_argument("--submit-only", action="store_true")
    ap.add_argument("--wait", action="store_true")
    ap.add_argument("--work", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--collect", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args()
    forge.validate_name(a.name)
    if not (a.work or a.collect or a.wait or a.arms):
        ap.error("ARMS.json is required to launch")
    if a.work:
        work(a.name)
    elif a.collect:
        collect(a.name)
    else:
        if not a.wait:
            launch(a)
        if not a.submit_only:
            wait(a)
