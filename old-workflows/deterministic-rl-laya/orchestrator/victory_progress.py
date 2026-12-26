# Path: orchestrator/victory_progress.py | Purpose: Measure Factorio's native victory and a grounded ladder toward it, beside C0-C9.
"""Native victory and the progression ladder past C9, measured per force and per run.

Grounding (Factorio 2.1.25 build 88022, the private runtime's shipped ``data``):

* ``base/script/freeplay/control.lua`` and ``base/script/sandbox/control.lua`` load
  ``core/lualib/space-finish-script.lua`` when ``space-age`` is active, else ``core/lualib/silo-script.lua``.
  Laya cohort saves use the sandbox scenario and training saves use freeplay; both load one of the two.
* space-finish-script: on ``on_space_platform_changed_state``, a platform whose
  ``last_visited_space_location`` is ``victory_location`` (default ``solar-system-edge``) finishes the game
  for its force unless ``no_victory``. ``storage.space_finish_script.finished[force]`` records it.
* silo-script: the first ``on_rocket_launched`` of a force finishes the game unless ``no_victory``.
  ``storage.silo_script.finished[force]`` records it. With Space Age a rocket launch is not victory.
* Ladder technologies, research triggers and effects come from the same engine's ``--dump-data``.

Verified on that engine (scratch freeplay world, 2026-11-29): a platform at ``solar-system-edge`` set
``storage.space_finish_script.finished.player = true``; a silo launch moved ``rockets_launched`` 0 -> 1.

C9 (mining-productivity level 4) is a strict checkpoint, not victory; nothing here reads it. Rungs are
reported beside C0-C9 and are never registered in ``DEFAULT_MILESTONES``. Each rung is a durable native
fact, so a run *earns* a rung only when it was measured failed at the run's baseline and passed later;
a rung already passing at the baseline is *inherited*. An unmeasured baseline leaves both unknown.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

VICTORY_LADDER_VERSION = "victory-ladder-v1"
SPACE_AGE_MOD = "space-age"
DEFAULT_VICTORY_LOCATION = "solar-system-edge"  # space-finish-script.lua script_data.victory_location
VICTORY_ID = "VICTORY"

NATIVE_RULES: Mapping[str, Mapping[str, str]] = {
    "space-age": {"script": "core/lualib/space-finish-script.lua", "event": "on_space_platform_changed_state",
                  "condition": "a force platform's last_visited_space_location is the victory location",
                  "record": "storage.space_finish_script.finished[force]"},
    "base": {"script": "core/lualib/silo-script.lua", "event": "on_rocket_launched",
             "condition": "the force launched a rocket", "record": "storage.silo_script.finished[force]"},
}


@dataclass(frozen=True)
class Rung:
    """One ladder rung: any listed technology researched, a rocket launched, or the native victory."""

    rung_id: str
    name: str
    technologies: tuple[str, ...] = ()
    fact: str = "technology"  # "technology" | "rocket_launched" | "victory"
    source: str = ""  # the literal 2.1.25 trigger/effect the rung reads


ROCKET_SILO = Rung("V1", "rocket_silo_researched", ("rocket-silo",),
                   source="technology rocket-silo: 1000 units red/green/blue; unlocks rocket-part and space platforms")
ROCKET_LAUNCHED = Rung("V2", "rocket_launched", fact="rocket_launched", source="LuaForce.rockets_launched >= 1")
VICTORY = Rung(VICTORY_ID, "native_victory", fact="victory", source="see NATIVE_RULES")

LADDERS: Mapping[str, tuple[Rung, ...]] = {
    "space-age": (
        ROCKET_SILO,
        ROCKET_LAUNCHED,
        Rung("V3", "space_platform", ("space-platform",), source="research trigger create-space-platform"),
        Rung("V4", "space_science", ("space-science-pack",), source="research trigger build-entity asteroid-collector"),
        Rung("V5", "interplanetary_travel",
             ("planet-discovery-vulcanus", "planet-discovery-fulgora", "planet-discovery-gleba"),
             source="effect unlock-travel-to-space-platforms"),
        Rung("V6", "metallurgic_science", ("metallurgic-science-pack",), source="research trigger craft-item tungsten-plate"),
        Rung("V7", "electromagnetic_science", ("electromagnetic-science-pack",),
             source="research trigger craft-item supercapacitor"),
        Rung("V8", "agricultural_science", ("agricultural-science-pack",),
             source="research trigger craft-item bioflux x100"),
        Rung("V9", "cryogenic_science", ("cryogenic-science-pack",), source="research trigger craft-item cryogenic-plant"),
        Rung("V10", "solar_system_edge_discovered", ("stellar-discovery-solar-system-edge",),
             source="effect unlock-space-location solar-system-edge"),
        VICTORY,
    ),
    "base": (ROCKET_SILO, ROCKET_LAUNCHED, VICTORY),
}

#: Every technology a ladder reads; the survey asks for exactly these.
LADDER_TECHNOLOGIES: tuple[str, ...] = tuple(dict.fromkeys(
    tech for ladder in LADDERS.values() for rung in ladder for tech in rung.technologies))


def survey_lua(force: str) -> str:
    """One read-only Lua chunk: the force's ladder facts and the scenario's own victory records."""
    techs = "{" + ",".join(json.dumps(name) for name in LADDER_TECHNOLOGIES) + "}"
    return (
        f"local f=game.forces[{json.dumps(force)}];local o={{tick=game.tick,force=f.name,technologies={{}}}};"
        f"o.mods={{base=script.active_mods['base'],space_age=script.active_mods[{json.dumps(SPACE_AGE_MOD)}]}};"
        f"for _,n in pairs({techs}) do local t=f.technologies[n];if t then o.technologies[n]=t.researched end end;"
        "o.rockets_launched=f.rockets_launched;"
        "pcall(function() local p={count=0,at={},last_visited={}};for _,x in pairs(f.platforms) do if x.valid then "
        "p.count=p.count+1;local a=x.space_location and x.space_location.name;"
        "local v=x.last_visited_space_location and x.last_visited_space_location.name;"
        "if a then p.at[a]=(p.at[a] or 0)+1 end;if v then p.last_visited[v]=(p.last_visited[v] or 0)+1 end "
        "end end;o.platforms=p end);"
        "local s=storage.space_finish_script;o.space_finish=s and {present=true,"
        "finished=(s.finished and s.finished[f.name])==true,victory_location=s.victory_location,"
        "no_victory=s.no_victory==true} or {present=false};"
        "local r=storage.silo_script;o.silo=r and {present=true,finished=(r.finished and r.finished[f.name])==true,"
        "no_victory=r.no_victory==true} or {present=false};"
        "o.game={finished=game.finished,finished_but_continuing=game.finished_but_continuing};"
        "o.planet_surfaces={};pcall(function() for n,p in pairs(game.planets) do if p.surface then "
        "o.planet_surfaces[n]=true end end end);"
        "rcon.print(helpers.table_to_json(o))"
    )


def _counts(value: Any) -> dict[str, int] | None:
    if not isinstance(value, Mapping):
        return None
    if any(not isinstance(k, str) or type(v) is not int or v < 0 for k, v in value.items()):
        return None
    return dict(sorted(value.items()))


def _record(value: Any, *keys: str) -> dict[str, Any] | None:
    if not isinstance(value, Mapping) or type(value.get("present")) is not bool:
        return None
    if not value["present"]:
        return {"present": False}
    if any(type(value.get(key)) is not bool for key in keys):
        return None
    record = {"present": True, **{key: value[key] for key in keys}}
    if "victory_location" in value:
        if not isinstance(value["victory_location"], (str, type(None))):
            return None
        record["victory_location"] = value["victory_location"]
    return record


def normalize_sample(result: Any) -> dict[str, Any]:
    """Validated survey reply, or ``{"unavailable_reason": ...}``; never a guessed fact."""
    if not isinstance(result, Mapping):
        return {"unavailable_reason": "victory_read_malformed"}
    mods, techs = result.get("mods"), result.get("technologies")
    if (type(result.get("tick")) is not int or not isinstance(result.get("force"), str)
            or not isinstance(mods, Mapping) or not isinstance(mods.get("base"), str)
            or not isinstance(mods.get("space_age", ""), str)
            or not isinstance(techs, Mapping) or any(type(v) is not bool for v in techs.values())
            or type(result.get("rockets_launched")) is not int or result["rockets_launched"] < 0):
        return {"unavailable_reason": "victory_read_malformed"}
    space_finish = _record(result.get("space_finish"), "finished", "no_victory")
    silo = _record(result.get("silo"), "finished", "no_victory")
    game = result.get("game")
    if (space_finish is None or silo is None or not isinstance(game, Mapping)
            or any(type(game.get(key)) is not bool for key in ("finished", "finished_but_continuing"))):
        return {"unavailable_reason": "victory_read_malformed"}
    platforms = result.get("platforms")
    if isinstance(platforms, Mapping):
        at, visited = _counts(platforms.get("at")), _counts(platforms.get("last_visited"))
        platforms = ({"count": platforms["count"], "at": at, "last_visited": visited}
                     if type(platforms.get("count")) is int and at is not None and visited is not None else None)
    else:
        platforms = None
    surfaces = result.get("planet_surfaces")
    return {
        "tick": result["tick"], "force": result["force"],
        "engine": mods["base"], "space_age": isinstance(mods.get("space_age"), str),
        "technologies": dict(sorted(techs.items())), "rockets_launched": result["rockets_launched"],
        "platforms": platforms,  # None: the platform read failed (victory condition unknown)
        "space_finish": space_finish, "silo": silo,
        "game": {"finished": game["finished"], "finished_but_continuing": game["finished_but_continuing"]},
        "planet_surfaces": sorted(surfaces) if isinstance(surfaces, Mapping) else None,
    }


def _available(sample: Any) -> bool:
    return isinstance(sample, Mapping) and not sample.get("unavailable_reason") and "space_age" in sample


def ruleset(sample: Any) -> str | None:
    """Which shipped victory script applies to this sample, as the scenario control.lua chooses it."""
    return None if not _available(sample) else ("space-age" if sample["space_age"] else "base")


def victory_facts(sample: Any) -> dict[str, Any]:
    """The native victory condition, the scenario record and how they combine for one sample."""
    rules = ruleset(sample)
    if rules is None:
        return {"status": None}
    if rules == "space-age":
        record = sample["space_finish"]
        location = record.get("victory_location") or DEFAULT_VICTORY_LOCATION
        platforms = sample["platforms"]
        condition = None if platforms is None else platforms["last_visited"].get(location, 0) > 0
    else:
        record, location = sample["silo"], None
        condition = sample["rockets_launched"] >= 1
    recorded = record["finished"] if record["present"] else None
    return {"status": recorded, "ruleset": rules, "condition_met": condition, "scenario_recorded": recorded,
            "scenario_script_present": record["present"], "no_victory": record.get("no_victory"),
            "victory_location": location, "game_finished": sample["game"]["finished"],
            "game_finished_but_continuing": sample["game"]["finished_but_continuing"]}


def rung_status(rung: Rung, sample: Any) -> bool | None:
    """True/False when measured on this sample, None when the fact was not observed."""
    if not _available(sample):
        return None
    if rung.fact == "victory":
        return victory_facts(sample)["status"]
    if rung.fact == "rocket_launched":
        return sample["rockets_launched"] >= 1
    values = [sample["technologies"].get(name) for name in rung.technologies]
    if any(value is True for value in values):
        return True
    return None if any(value is None for value in values) else False


def _sample(snapshot: Any) -> Any:
    return getattr(snapshot, "victory", None)


def _tick(snapshot: Any) -> int | None:
    sample = _sample(snapshot)
    tick = sample.get("tick") if isinstance(sample, Mapping) else None
    tick = tick if type(tick) is int else getattr(snapshot, "tick", None)
    return tick if type(tick) is int else None


def _rung_report(rung: Rung, baseline: Any, samples: Sequence[Any], current: Any) -> dict[str, Any]:
    start, now = rung_status(rung, _sample(baseline)), rung_status(rung, _sample(current))
    origin = _tick(baseline)
    statuses = [(rung_status(rung, _sample(item)), _tick(item)) for item in samples]
    statuses = [(status, tick) for status, tick in statuses if tick is not None and (origin is None or tick > origin)]
    first = next((index for index, (status, _) in enumerate(statuses) if status is True), None)
    if start is not True and first is not None:
        # The transition lies between the last measured failure before the first retained pass (or the
        # baseline) and that pass. Bounded history may have dropped earlier passes; the bracket still holds.
        after = next((tick for status, tick in reversed(statuses[:first]) if status is False), origin)
        window = {"after_tick": after, "by_tick": statuses[first][1]}
    else:
        window = None
    if start is None:
        earned = None
    elif start is True:
        earned = False
    else:
        earned = True if first is not None else (None if any(status is None for status, _ in statuses) else False)
    return {"id": rung.rung_id, "name": rung.name, "now": now, "inherited": None if start is None else start,
            "earned": earned, "window": window if earned else None}


def victory_report(baseline: Any, history: Sequence[Any], *, current_available: bool = True) -> dict[str, Any] | None:
    """Ladder block for one run: per-rung now/inherited/earned and the native victory facts.

    ``baseline`` and ``history`` are checkpoint snapshots (objects with ``victory`` and ``tick``); the last
    history sample is current. ``current_available=False`` (the latest poll failed) leaves every "now"
    unknown while keeping earned transitions already observed. None when nothing was ever surveyed.
    """
    samples = list(history)
    if baseline is None or not samples or not any(isinstance(_sample(item), Mapping) for item in (baseline, *samples)):
        return None  # Never surveyed (older observers and journals): unmeasured, not failed.
    current = samples[-1] if current_available else None
    ruleset_now = ruleset(_sample(current)) or ruleset(_sample(baseline)) or next(
        (ruleset(_sample(item)) for item in reversed(samples) if ruleset(_sample(item))), None)
    base_rules = ruleset(_sample(baseline))
    report: dict[str, Any] = {
        # Rule details live in NATIVE_RULES; rows name only the shipped script to stay small per poll.
        "version": VICTORY_LADDER_VERSION, "ruleset": ruleset_now,
        "native_script": NATIVE_RULES[ruleset_now]["script"] if ruleset_now else None,
        "scope": {"force": (_sample(current) or _sample(baseline) or {}).get("force"),
                  "baseline_tick": _tick(baseline), "tick": _tick(current)},
        "baseline_available": base_rules is not None, "current_available": ruleset(_sample(current)) is not None,
    }
    if ruleset_now is None:
        report.update(rungs=[], earned=[], holds_now=[], inherited=[], victory={"status": "unknown"})
        if isinstance(_sample(current), Mapping) and _sample(current).get("unavailable_reason"):
            report["unavailable_reason"] = _sample(current)["unavailable_reason"]
        return report
    scopes = {(sample.get("force"), sample.get("engine"), ruleset(sample))
              for item in (baseline, *samples) if _available(sample := _sample(item))}
    if len(scopes) > 1:
        # The current fact is visible, but a different force or ruleset cannot earn it for this run.
        baseline = None
        report["baseline_available"] = False
    rungs = [_rung_report(rung, baseline, samples, current) for rung in LADDERS[ruleset_now]]
    report["rungs"] = rungs
    report["earned"] = [row["id"] for row in rungs if row["earned"] is True]
    report["holds_now"] = [row["id"] for row in rungs if row["now"] is True]
    report["inherited"] = [row["id"] for row in rungs if row["inherited"] is True]
    final = rungs[-1]
    facts = victory_facts(_sample(current))
    facts.pop("status", None)
    report["victory"] = {"status": {True: "passed", False: "failed", None: "unknown"}[final["now"]],
                         "inherited": final["inherited"], "earned": final["earned"], "window": final["window"],
                         **facts}
    if isinstance(_sample(current), Mapping) and _sample(current).get("planet_surfaces") is not None:
        report["planet_surfaces"] = _sample(current)["planet_surfaces"]
    return report


def text(report: Any) -> str:
    """Compact log token: ``victory=failed ladder_now=V1,V2 ladder_earned=V2``."""
    if not isinstance(report, Mapping):
        return "victory=unmeasured"
    victory = report.get("victory") or {}
    status = victory.get("status", "unknown")
    if victory.get("inherited") is True:
        status += ":inherited"
    elif victory.get("earned") is True:
        status += ":earned"
    return (f"victory={status} ladder_now={','.join(report.get('holds_now') or []) or 'none'} "
            f"ladder_earned={','.join(report.get('earned') or []) or 'none'}")
