#!/usr/bin/env python3
# Path: forge/tl.py | Purpose: Compact timeline of one Forge run for diagnosis.
import json, sys, os
from pathlib import Path
LAB = Path(os.environ.get("FORGE_LAB", Path.home() / "Github_Desktop/Factorio_Cursor_RL_Agent/data/forge-lab"))
rows = [json.loads(l) for l in open(LAB / "runs" / sys.argv[1] / "script-output/forge.jsonl")]
step = int(sys.argv[2]) if len(sys.argv) > 2 else 10
print("miles", {r["name"]: r["tick"] for r in rows if r["event"] == "milestone"})
reps = [r for r in rows if r["event"] == "report"]
if not reps:
    print("No reports recorded.")
prev = None
for r in reps[:-1:step] + reps[-1:]:
    m, d = r["made"], None
    dt = (r["tick"] - prev["tick"]) / 60 if prev else 0
    rt = {k: (m[k] - prev["made"][k]) / dt for k in m} if dt else {k: 0 for k in m}
    short = {k: v for k, v in (r.get("short") or {}).items()} if isinstance(r.get("short"), dict) else {}
    print(f"{r['tick']:>7} pw {r.get('power') or 0:.2f} {r.get('load') or 0:.0f}/{r.get('supply') or 0:.0f}MW bots {r.get('bots')} idle {r.get('idle')} q {r['queue']} res {r['research'][1]:.3f} | rate/s "
          + " ".join(f"{n}:{rt[k]:.2f}" for n, k in [("fe", "iron-plate"), ("cu", "copper-plate"), ("st", "steel-plate"), ("pl", "plastic-bar"), ("ec", "electronic-circuit"), ("ac", "advanced-circuit"), ("R", "automation-science-pack"), ("G", "logistic-science-pack"), ("B", "chemical-science-pack"), ("P", "production-science-pack")]))
    if '-p' in sys.argv: print('        use', r.get('flow', {}).get('use'), 'gen', r.get('flow', {}).get('gen'))
    prev = r
