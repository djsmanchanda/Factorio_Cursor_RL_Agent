<!-- Path: forge/probes/robots/README.md | Purpose: What the robot analysis scripts and the port-chain probe do and how far they are tested. -->
# Robot probes, 26 December 2026

Nothing here is part of the mod that plays.

- `cmp.py NAME=RUN ...` compares milestones, camps, robots at rest beside open work, and ports of several games.
- `why.py NAME=RUN ...` says why late pieces wait. Network diagnoses require the seventh field recorded by `f1551b52`. A normal game leaves coverage unknown.
- `wait.py NAME=RUN ...` lists what was short and what was made, per 50k ticks.
- `chain.py`, `path.py` (need numpy) read a survey's `islands.tsv`: where a chain of roboports can go over land. `path.py` also gives the route.
- `rail.py` (needs numpy) reads `islands.tsv` and `deep.tsv`: can rail supports reach the scrap on land and shallow oil?
- `hop/` is a small mod for a disposable Fulgora: robots get only blueprints for a chain of ports with lightning rods, then haul goods back over the oil. **It has never been run.** Queue ticket `rb6-hop-a` is on hold.
