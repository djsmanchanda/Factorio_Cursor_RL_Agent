# Path: training/laya_science_rates.py | Purpose: Report native science flow per game second independently of the research gate.
"""Counter deltas, not buffer levels. A complete set needs every pack in the tech recipe."""
from __future__ import annotations

import math
from collections.abc import Mapping


def _valid(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def science_interval(start, end, packs):
    """Return observed SPS and the limiting complete-set rate over one common interval."""
    if not all(isinstance(row, Mapping) for row in (start, end, packs)) or not packs:
        return None
    a, b = start.get("tick"), end.get("tick")
    if type(a) is not int or type(b) is not int or not 0 <= a < b:
        return None
    seconds = (b - a) / 60
    result = {"start_tick": a, "end_tick": b, "game_seconds": seconds}
    for field in ("produced", "consumed"):
        initial, final = start.get(field), end.get(field)
        if not isinstance(initial, Mapping) or not isinstance(final, Mapping):
            return None
        rates = {}
        for item, amount in packs.items():
            if not (isinstance(item, str) and item and _valid(amount) and amount and _valid(initial.get(item)) and _valid(final.get(item))
                    and final[item] >= initial[item]):
                return None
            rates[item] = (final[item] - initial[item]) / seconds
        result[field] = rates
        sets = {item: rate / packs[item] for item, rate in rates.items()}
        limit = min(sets.values())
        result[field + "_sets_per_s"] = limit
        if field == "produced":
            result["limiting_packs"] = sorted(item for item in sets if math.isclose(sets[item], limit))
    return result


def run_sps(evidence, *, loaded_tick=None, requested=None):
    """Allow existing frozen jobs to report rates too; never mix a prefix with a research sample."""
    if not isinstance(evidence, Mapping) or evidence.get("available") is not True:
        return None
    if requested and requested != evidence.get("requested"):
        return None
    start, end = evidence.get("initial"), evidence.get("previous")
    if not isinstance(start, Mapping) or not isinstance(end, Mapping):
        return None
    if any(not start.get(key) or start[key] != end.get(key) for key in ("packs", "canonical", "mods")):
        return None
    interval = science_interval(start, end, start["packs"])
    if interval and (loaded_tick is None or type(loaded_tick) is int and 0 <= loaded_tick <= interval["start_tick"]):
        return interval
    return None


def update_science_rates(state, sample):
    """Report real windows even before any lab exists. Never advance the sustained-service gate here."""
    history = state.setdefault("sps_samples", [])
    end = {k: sample[k] for k in ("tick", "produced", "consumed")}
    # Keep at most one baseline per game second, plus the boundary sample.
    if not history or end["tick"] - history[-1]["tick"] >= 60:
        history.append(end)
    windows = {"recent": 3600, "long": state["sustain_ticks"]}
    if state.get("one_per_second"):
        windows["ten_minutes"] = 36000
    earliest = end["tick"] - max(windows.values())
    while len(history) > 1 and history[1]["tick"] <= earliest:
        history.pop(0)
    rates = {"run": run_sps(state)}
    for key, span in windows.items():
        base = next((row for row in reversed(history) if row["tick"] <= end["tick"] - span), None)
        rates[key] = science_interval(base, end, sample["packs"])
    state["science_sps"] = rates


def format_sps(interval):
    """Keep produced and attributed lab consumption in the same order everywhere."""
    if not interval:
        return "SPS unavailable"
    labels = {"automation-science-pack": "red", "logistic-science-pack": "green",
              "chemical-science-pack": "blue", "production-science-pack": "purple"}
    packs = interval["produced"]
    order = [p for p in labels if p in packs] + sorted(packs.keys() - labels.keys())
    pairs = " ".join(f"{labels.get(p, p)}={packs[p]:.5g}/{interval['consumed'][p]:.5g}" for p in order)
    return (f"SPS made/used ({interval['game_seconds']:.2f} game s) {pairs} "
            f"sets/s={interval['produced_sets_per_s']:.5g}/{interval['consumed_sets_per_s']:.5g}")
