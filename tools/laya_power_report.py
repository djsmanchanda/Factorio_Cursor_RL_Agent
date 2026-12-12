# Path: tools/laya_power_report.py | Purpose: Separate generation shortfalls from local power faults in an ops decision journal.
"""Read one decision-states.jsonl without a world, controller or write access."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from training.laya_factory_status import grid_pressure


UNPOWERED = ("no_power", "not_plugged_in_electric_network")


def _record(summary, tick, count, *, peak="peak_count"):
    """Count observations, not distinct devices or uninterrupted outage time."""
    if count:
        summary.setdefault("first_tick", tick)
        summary.update(last_tick=tick, observations=summary.get("observations", 0) + 1)
        summary[peak] = max(count, summary.get(peak, 0))


def _count(statuses, total):
    if (type(total) is int and total >= 0 and isinstance(statuses, dict)
            and all(type(n) is int and n >= 0 for n in statuses.values()) and sum(statuses.values()) == total):
        return sum(statuses.get(status, 0) for status in UNPOWERED)
    return None


def _ore_sample(ores, ore, survey):
    tick = survey["tick"]
    rows = survey.get("outlets")
    if not isinstance(rows, dict) or not rows:
        return
    affected = []
    for key, row in rows.items():
        count = _count(row.get("drill_statuses"), row.get("drills"))
        if count is None or str(row.get("unit")) != key:
            return  # A partial census is not evidence that all drills have power.
        if count:
            affected.append((key, row, count))
    summary = ores.setdefault(ore, {"surveys": 0, "unpowered": {}, "affected_outlets": {}})
    summary["surveys"] += 1
    summary["latest"] = {"tick": tick, "unpowered": sum(n for _, _, n in affected),
                         "drills": sum(r["drills"] for r in rows.values())}
    _record(summary["unpowered"], tick, summary["latest"]["unpowered"])
    for key, row, count in affected:
        outlet = summary["affected_outlets"].setdefault(key, {"position": row.get("position")})
        _record(outlet, tick, count)


def _grid_sample(grids, physical, previous):
    tick = physical["tick"]
    pressure = grid_pressure(physical, previous)
    for key, flow in (physical.get("grids") or {}).items():
        summary = grids.setdefault(key, {"observations": 0, "generating_samples": 0, "below_95": 0,
                                        "streaks": 0, "sustained": [], "unserved_without_generation": {}})
        summary["observations"] += 1
        demand = flow.get("requested_load_w")
        if not (type(demand) in (int, float) and math.isfinite(demand) and demand > 0):
            continue
        if (flow.get("has_generation") is False and all(
                type(flow.get(k)) in (int, float) and flow[k] == 0
                for k in ("available_generation_w", "delivered_load_w"))):
            _record(summary["unserved_without_generation"], tick, demand, peak="peak_requested_w")
        share = flow.get("satisfaction")
        if flow.get("has_generation") is True and type(share) in (int, float) and 0 <= share <= 1:
            summary["generating_samples"] += 1
        if key not in pressure:
            continue
        streak = pressure[key]
        prior = previous.get(key)
        summary["below_95"] += 1
        continuing = prior and prior["start"] == streak["start"] and prior["tick"] <= tick
        if not continuing:
            summary["streaks"] += 1
        # Preserve the worst observation from the buildup, not just those after qualification.
        if continuing and prior["minimum"]["share"] <= share:
            streak["minimum"] = prior["minimum"]
        else:
            streak["minimum"] = {"tick": tick, "share": share, "requested_w": demand,
                                 "delivered_w": flow.get("delivered_load_w")}
        if streak["sustained"]:
            if continuing and prior["sustained"]:
                summary["sustained"][-1] = streak
            else:
                summary["sustained"].append(streak)
    return pressure


def report(decisions, *, through_tick=None):
    """Use each native clock independently. Never join a lab or drill to a grid by proximity."""
    def included(tick):
        return type(tick) is int and (through_tick is None or tick <= through_tick)

    run_id = last_index = None
    pressure, grids, ores = {}, {}, {}
    labs = {"surveys": 0, "unpowered": {}}
    observed, grid_surveys = 0, 0
    for row in decisions:
        index = row["index"]
        if not row.get("run_id") or (run_id and row["run_id"] != run_id):
            raise ValueError("expected one identified run")
        if last_index is not None:
            if index <= last_index:
                raise ValueError("expected increasing decision indices")
            if index != last_index + 1:
                pressure = {}
        run_id, last_index = row["run_id"], index
        if not included(row["tick"]):
            continue
        observed += 1
        digest = row["state"]["observation_digest"]
        physical = (digest.get("factory_status") or {}).get("physical_supply") or {}
        if included(physical.get("tick")):
            pressure = _grid_sample(grids, physical, pressure)
            grid_surveys += int(bool(physical.get("grids")))
        else:
            pressure = {}
        for ore, survey in (physical.get("ore_outlets") or {}).items():
            if included(survey.get("tick")) and survey.get("ore") == ore:
                _ore_sample(ores, ore, survey)
        research = (digest.get("research") or {}).get("observation") or {}
        tick = (research.get("report_ticks") or {}).get("science")
        sample = research.get("labs") or {}
        count = _count(sample.get("status_counts"), sample.get("total"))
        if research.get("available") is True and included(tick) and count is not None:
            labs["surveys"] += 1
            labs["latest"] = {"tick": tick, "total": sample["total"], "unpowered": count,
                              "working": sample.get("working"), "status_counts": sample["status_counts"]}
            _record(labs["unpowered"], tick, count)
    if not run_id:
        raise ValueError("empty decision journal")
    return {"version": "laya-power-report-v1", "run_id": run_id, "through_tick": through_tick,
            "decisions": observed, "grid_surveys": grid_surveys, "grids": grids,
            "linked_drills": ores, "labs": labs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journal", type=Path)
    parser.add_argument("--through-tick", type=int, help="Inclusive native cutoff for a matched comparison")
    args = parser.parse_args()
    with args.journal.open() as stream:
        data = report(map(json.loads, stream), through_tick=args.through_tick)
    print(json.dumps(data, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
