# Path: orchestrator/research_operations.py | Purpose: Observe and explicitly select force-scoped research without running a research cascade.
"""Shared research mechanics. No construction, grants, or strategy live here."""
from __future__ import annotations

import math
import json
from collections.abc import Mapping
from itertools import product

from orchestrator.game_bridge import load_json
from orchestrator.science_diagnosis import diagnose_science_status, report_identity
from orchestrator.work_state import WorkStateSignal
from orchestrator import live_base

MAX_REPORT_AGE = 300
OBSERVATION_VERSION = "research-observation-v1"
LAB_SITE_RECOVERY_MAX_CANDIDATES = 8
_NEAR_SOURCE_MAX_CANDIDATES = 16
_LAB_SITE_RECOVERY_MAX_RADIUS = 48.0
_LAB_SITE_RECOVERY_STEP = 8.0


def _number(value, *, minimum=0):
    return (not isinstance(value, bool) and isinstance(value, (int, float))
            and math.isfinite(value) and value >= minimum)


def _technology(report: Mapping, force: str, requested: str) -> dict:
    if report.get("ok") is not True or report.get("force") != force:
        raise ValueError("research report failed or has wrong force")
    if not _number(report.get("tick")) or not isinstance(report["tick"], int):
        raise ValueError("research tick unavailable")
    tech = report.get("technology") or {}
    canonical = tech.get("canonical_name")
    if (tech.get("requested_name") != requested or not canonical or tech.get("name") != canonical
            or not isinstance(tech.get("target_completed"), bool)
            or not isinstance(tech.get("researched"), bool) or not isinstance(tech.get("enabled"), bool)):
        raise ValueError("requested/canonical technology identity unavailable")
    level = tech.get("requested_level")
    if level is not None:
        stem, _, suffix = requested.rpartition("-")
        if (not suffix.isdigit() or level != int(suffix) or isinstance(level, bool)
                or not isinstance(level, int) or not canonical.startswith(stem + "-")
                or not _number(tech.get("current_level"), minimum=1)
                or not isinstance(tech["current_level"], int)):
            raise ValueError("requested/current level mismatch")
        completed = level < tech["current_level"] or (level == tech["current_level"] and tech["researched"])
        if completed != tech["target_completed"]:
            raise ValueError("inconsistent level completion")
    elif canonical != requested or tech["target_completed"] != tech["researched"]:
        raise ValueError("non-ranged technology mismatch")
    if tech.get("state") not in {"available", "current", "future", "completed"}:
        raise ValueError("technology state unavailable")
    if (tech["state"] == "completed") != tech["target_completed"]:
        raise ValueError("technology completion/state mismatch")
    packs = tech.get("science_packs")
    if (not isinstance(packs, Mapping) or not packs
            or any(not isinstance(k, str) or not k or not _number(v, minimum=0.000001)
                   for k, v in packs.items())):
        raise ValueError("live research ingredients unavailable")
    if not _number(report.get("research_progress")) or report["research_progress"] > 1:
        raise ValueError("research progress unavailable")
    queue = report.get("research_queue")
    if not isinstance(queue, list) or any(not isinstance(t, str) or not t for t in queue):
        raise ValueError("research queue unavailable")
    return dict(tech)


_RESEARCH_BUNDLE_LUA = (
    "local f=game.forces[FORCE];local s=game.surfaces[SURFACE];local req=REQ;"
    "if not f or not s then rcon.print(helpers.table_to_json{error='unknown force or surface'}) return end;"
    "local exact=f.technologies[req];local stem,lvl_s=req:match('^(.*)%-(%d+)$');"
    "local req_lvl=lvl_s and tonumber(lvl_s) or nil;local t=nil;"
    "if exact then t=exact;if t.prototype.max_level<=t.prototype.level then req_lvl=nil end "
    "elseif stem and req_lvl then for name,tech in pairs(f.technologies) do local p=tech.prototype;"
    "if (name==stem or name:match('^(.*)%-%d+$')==stem) and p.max_level>p.level and p.level<=req_lvl and req_lvl<=p.max_level then "
    "if t then rcon.print(helpers.table_to_json{error='ambiguous technology: '..req}) return end;t=tech end end end;"
    "if not t then rcon.print(helpers.table_to_json{error='unknown technology: '..req}) return end;"
    "local function packs(tech) local out={};if tech then for _,ing in pairs(tech.research_unit_ingredients) do "
    "if ing.amount>0 then out[ing.name]=(out[ing.name] or 0)+ing.amount end end end return out end;"
    "local completed,state=false,'available';"
    "if req_lvl==nil then completed=t.researched;state=completed and 'completed' or 'available' "
    "elseif req_lvl<t.level then completed=true;state='completed' "
    "elseif req_lvl>t.level then completed=false;state=(req_lvl==t.level+1 and t.prototype.max_level>t.prototype.level) and 'available' or 'future' "
    "elseif t.researched then completed=true;state='completed' else completed=false;state='current' end;"
    "local cur=f.current_research;local queue={};for _,qt in ipairs(f.research_queue) do queue[#queue+1]=qt.name end;"
    "local function in_qc(cname) if cur and cur.name==cname then return true end;"
    "for _,qn in ipairs(queue) do if qn==cname then return true end end return false end;"
    "local opts={};if t.enabled then local tp=t.prototype;"
    "if tp.max_level>tp.level and t.level<tp.max_level then local ts=t.name:match('^(.*)%-%d+$');"
    "if ts then if not t.researched then "
    "opts[#opts+1]={technology=ts..'-'..t.level,canonical_name=t.name,state=(in_qc(t.name) and 'running' or 'available'),"
    "current_level=t.level,max_level=tp.max_level,science_packs=packs(t)} else "
    "opts[#opts+1]={technology=ts..'-'..(t.level+1),canonical_name=t.name,state='available',"
    "current_level=t.level,max_level=tp.max_level,science_packs=packs(t)} end end "
    "elseif not t.researched then "
    "opts[#opts+1]={technology=t.name,canonical_name=t.name,state='available',"
    "current_level=t.level,max_level=tp.max_level,science_packs=packs(t)} end end;"
    "local snames={};for k,v in pairs(defines.entity_status) do snames[v]=k end;"
    "local sc,inv,total,working={},{},0,0;"
    "for _,lab in pairs(s.find_entities_filtered{type='lab',force=f}) do if lab.valid then total=total+1;"
    "local ok_s,st=pcall(function() return lab.status end);"
    "local stname=(ok_s and st~=nil and snames[st]) or 'unknown';"
    "sc[stname]=(sc[stname] or 0)+1;if stname=='working' then working=working+1 end;"
    "local li=lab.get_inventory(defines.inventory.lab_input);"
    "if li and li.valid~=false then for _,item in ipairs(li.get_contents()) do "
    "if item.count>0 then inv[item.name]=(inv[item.name] or 0)+item.count end end end end end;"
    "local tick=game.tick;"
    "rcon.print(helpers.table_to_json{"
    "research={ok=true,tick=tick,force=f.name,current_research=cur and cur.name or nil,"
    "research_progress=f.research_progress or 0,research_queue=queue,science_packs=packs(cur),"
    "technology={name=t.name,canonical_name=t.name,requested_name=req,requested_level=req_lvl,"
    "current_level=t.level,prototype_level=t.prototype.level,max_level=t.prototype.max_level,"
    "researched=t.researched,enabled=t.enabled,target_completed=completed,state=state,"
    "research_unit_count=t.research_unit_count,science_packs=packs(t)}},"
    "science={schema_version='1.0.0',ok=true,tick=tick,surface=s.name,force=f.name,"
    "research={current=cur and cur.name or nil,progress=f.research_progress or 0,queue=queue,"
    "current_science_packs=packs(cur),current_research_unit_count=cur and cur.research_unit_count or 0},"
    "labs={total=total,working=working,status_counts=sc,input_inventory=inv,entries={}}},"
    "options={ok=true,tick=tick,force=f.name,research_queue=queue,options=opts},"
    "capacity={tick=tick,force=f.name,canonical=t.name,unit_energy=t.research_unit_energy,"
    "lab_speed=prototypes.entity.lab.get_researching_speed('normal'),speed_bonus=f.laboratory_speed_modifier}"
    "})"
)


def _normalize_research_bundle(bundle: Mapping) -> dict:
    """Normalize empty Lua tables decoded as dicts for known list fields."""
    if bundle.get("error"):
        return {"error": str(bundle["error"])[:240]}
    out = dict(bundle)
    research = dict(out.get("research") or {})
    if research.get("research_queue") == {}:
        research["research_queue"] = []
    out["research"] = research
    science = dict(out.get("science") or {})
    sci_res = dict(science.get("research") or {})
    if sci_res.get("queue") == {}:
        sci_res["queue"] = []
    science["research"] = sci_res
    labs = dict(science.get("labs") or {})
    if labs.get("entries") == {}:
        labs["entries"] = []
    science["labs"] = labs
    out["science"] = science
    options = dict(out.get("options") or {})
    if options.get("options") == {}:
        options["options"] = []
    if options.get("research_queue") == {}:
        options["research_queue"] = []
    out["options"] = options
    return out


def collect_research_reports(bridge, *, surface: str, force: str, requested: str) -> dict:
    """Read research reports via inline bundle, 1-call Lua RCON fallback, or legacy file reports."""
    try:
        bundle_fn = getattr(bridge, "research_bundle_inline", None)
        if callable(bundle_fn):
            bundle = bundle_fn(surface=surface, force=force, technology=requested)
            if bundle is not None:
                return _normalize_research_bundle(bundle)
        if hasattr(bridge, "command"):
            lua = (
                f"local FORCE={json.dumps(force)};local SURFACE={json.dumps(surface)};"
                f"local REQ={json.dumps(requested)};{_RESEARCH_BUNDLE_LUA}"
            )
            raw = live_base.run_silent_command(bridge, lua).strip()
            if raw:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    if parsed.get("error"):
                        return {"error": str(parsed["error"])[:240]}
                    if {"research", "science", "options", "capacity"} <= parsed.keys():
                        return _normalize_research_bundle(parsed)
        reports = {"research": load_json(bridge.research_status(force=force, technology=requested)),
                "science": load_json(bridge.science_status(surface, force)),
                "options": load_json(bridge.research_options(force=force))}
        canonical = reports["research"]["technology"]["canonical_name"]
        lua = ("local f=game.forces[" + json.dumps(force) + "];local t=f.technologies[" + json.dumps(canonical)
               + "];rcon.print(helpers.table_to_json{tick=game.tick,force=f.name,canonical=t.name,"
               "unit_energy=t.research_unit_energy,lab_speed=prototypes.entity.lab.get_researching_speed('normal'),"
               "speed_bonus=f.laboratory_speed_modifier})")
        reports["capacity"] = json.loads(live_base.run_silent_command(bridge, lua).strip())
        return reports
    except Exception as error:
        return {"error": f"{type(error).__name__}: {error}"[:240]}


def research_observation(reports: Mapping, *, tick: int, surface: str, force: str,
                         requested: str, max_age: int = MAX_REPORT_AGE) -> dict:
    """Fail closed on stale, future, wrong-force, wrong-level or incomplete evidence."""
    result = {"version": OBSERVATION_VERSION, "tick": tick, "surface": surface, "force": force,
              "requested": requested, "available": False}
    try:
        if reports.get("error"):
            raise ValueError(reports["error"])
        research, science = reports["research"], reports["science"]
        tech = _technology(research, force, requested)
        identity = report_identity(science)
        if identity["surface"] != surface or identity["force"] != force:
            raise ValueError("science scope mismatch")
        if any(not 0 <= tick - t <= max_age for t in (research["tick"], science["tick"])):
            raise ValueError("research/science reports stale or from future")
        diagnosis = diagnose_science_status(science)
        result.update(available=True, technology=tech, current=research.get("current_research"),
                      progress=research["research_progress"], queue=research["research_queue"],
                      report_ticks={"research": research["tick"], "science": science["tick"]},
                      labs={k: science["labs"][k] for k in ("total", "working", "status_counts", "input_inventory")},
                      diagnosis=diagnosis["diagnosis"], selection_candidates=[])
        capacity = reports.get("capacity", {})
        if (capacity.get("force") == force and capacity.get("canonical") == tech["canonical_name"]
                and _number(capacity.get("tick")) and 0 <= tick - capacity["tick"] <= max_age
                and _number(capacity.get("unit_energy"), minimum=0.000001)
                and _number(capacity.get("lab_speed"), minimum=0.000001)
                and _number(capacity.get("speed_bonus"))):
            result["capacity"] = dict(capacity)
        options = reports.get("options") or {}
        if (options.get("ok") is True and options.get("force") == force
                and _number(options.get("tick")) and 0 <= tick - options["tick"] <= max_age):
            # Use live requested names, including the currently open earlier repeatable level.
            # Do not invent a prerequisite tree or infer base-game MP4 ingredients.
            for candidate in options.get("options") or []:
                if (candidate.get("canonical_name") == tech["canonical_name"]
                        and candidate.get("state") in {"available", "running"}
                        and isinstance(candidate.get("technology"), str)):
                    result["selection_candidates"].append(dict(candidate))
        return result
    except (KeyError, TypeError, ValueError) as error:
        result.update(available=False, reason=str(error)[:240])
        return result


def select_research(bridge, *, force: str, technology: str, expected_queue: list[str],
                    expected_current: str | None, replace_queue: bool = False) -> dict:
    """One selected operation with an exact queue guard and independent readback.

    Queue replacement is an explicit parameter. Repeating a selection already in
    the live queue never calls the destructive setter. No prerequisite is selected.
    """
    def fail(code, message):
        raise WorkStateSignal(message, code=code, classification="intended_difficulty", state="supply_wait")

    if not force or not technology or not isinstance(expected_queue, list) or not isinstance(replace_queue, bool):
        fail("research_selection_invalid", "Explicit force, target, queue and replacement flag required")
    before = load_json(bridge.research_status(force=force, technology=technology))
    try:
        tech = _technology(before, force, technology)
    except (TypeError, ValueError) as error:
        fail("research_observation_unavailable", str(error))
    if before["research_queue"] != expected_queue or before.get("current_research") != expected_current:
        fail("research_queue_changed", "Research queue changed since selection; observe again")
    if tech["target_completed"] or tech["state"] == "future" or not tech["enabled"]:
        fail("research_target_unavailable", "Target is completed, future or disabled")
    canonical = tech["canonical_name"]
    already = canonical in before["research_queue"] or before.get("current_research") == canonical
    replaces = bool(before["research_queue"] or before.get("current_research")) and not already
    if replaces and not replace_queue:
        fail("research_queue_replacement_required", "Replacing existing research requires replace_queue=true")
    if not already:
        submission = load_json(bridge.set_research(technology, force=force))
        if (submission.get("ok") is not True or submission.get("force") != force
                or submission.get("technology") != technology or submission.get("canonical_name") != canonical
                or not _number(submission.get("tick")) or submission["tick"] < before["tick"]):
            fail("research_selection_failed", "Research setter did not confirm the requested selection")
    after = load_json(bridge.research_status(force=force, technology=technology))
    try:
        observed = _technology(after, force, technology)
    except (TypeError, ValueError) as error:
        fail("research_readback_failed", str(error))
    if (after["tick"] < before["tick"] or observed["canonical_name"] != canonical
            or not (observed["target_completed"] or after.get("current_research") == canonical
                    or canonical in after["research_queue"])):
        fail("research_readback_failed", "Selected research absent from fresh readback")
    return {"ok": True, "code": "research_selected", "verified": True, "submitted": not already,
            "idempotent": already, "replaced_queue": replaces, "before": before, "observed": after}


def _physical_pack_sources(session, packs, expected):
    from orchestrator.dedicated_science import physical_science_output
    from planners.research_labs import valid_pack_outlet

    sources = {}
    # Never reuse a source proof across calls, especially between preview and dispatch.
    survey = {}
    for pack in sorted(packs):
        failure = {}
        outlet = physical_science_output(session, pack, failure=failure, _survey=survey)
        if not valid_pack_outlet(outlet) or (pack in expected and list(outlet) != expected[pack]):
            raise WorkStateSignal(
                f"Dedicated lab lane needs its verified {pack} output",
                code="research_lab_source_wait", state="supply_wait", classification="intended_difficulty",
                details={"item": pack, "expected_source": expected.get(pack, failure.get("recorded_outlet")),
                         "source_failure": failure or {"product": pack, "reason": "outlet_unverified",
                                                       "observed": outlet}},
            )
        sources[pack] = list(outlet)
    return sources


def _check_lab_placement_space(client, actions, *, clear_tiles=(), reserved_tiles=()):
    from planners.plan_validation import entity_footprint_tiles

    tiles = set(clear_tiles).union(*(entity_footprint_tiles(a) for a in actions))
    if not tiles:
        return
    xs, ys = zip(*tiles)
    occupied = live_base.occupied_tiles(client, "nauvis", (min(xs), min(ys)), (max(xs) + 1, max(ys) + 1))
    collisions = sorted(tiles & (occupied | set(reserved_tiles)))
    if collisions:
        raise WorkStateSignal("Physical lab footprint or corridor is occupied", code="research_lab_collision_wait",
                              state="planned", classification="intended_difficulty", details={"tile": collisions[0]})


def _physical_lab_plan(session, packet, previous, packs):
    from orchestrator.dedicated_science import reserved_science_growth
    from orchestrator.science_feedstocks import owned_feedstock_power_tiles

    c = session.client
    bridge = getattr(session, "bridge", None)
    power_tiles = owned_feedstock_power_tiles(bridge, "nauvis", "player") | reserved_science_growth(
        bridge, "nauvis", "player")
    old_sources = packet.get("sources", {})
    sources = _physical_pack_sources(session, old_sources.keys() | packs.keys(), old_sources)
    amount = packet["count"]
    if "origin" in packet:
        origins = [tuple(packet["origin"])]
    else:
        if previous:
            near = (previous["origin"][0] + 3 * previous["count"], previous["origin"][1])
        else:
            near = tuple(round(sum(p[axis] for p in sources.values()) / len(sources)) for axis in (0, 1))
        # The first packet's four input routes need two approach tiles outside
        # the lab rectangle. Extensions may join the previous packet directly.
        apron = 0 if previous else 2
        anchors = [(near[0] - apron + dx, near[1] + dy) for dx, dy in ((0, 0), (12, 0), (15, 0), (0, 12), (0, -12))]
        sites = live_base.find_clear_areas(c, "nauvis", anchors, amount * 3 + apron, 9,
                                          avoid_resources=True, resource_clearance=5)
        origins = list(dict.fromkeys((round(x) + apron, round(y)) for x, y in filter(None, sites.values())))
    last_error = None
    old_sides = packet.get("side_feeds", {})
    missing = sorted(sources.keys() - old_sources.keys())
    # Installed loaders are immutable. New lanes may use a default row or a free end.
    approaches = _lab_side_assignments(old_sides, missing) if old_sources and amount == 1 else [old_sides]
    for origin in origins:
        for side_feeds in approaches:
            try:
                return _route_lab_packet(c, packet, previous, sources, origin, side_feeds=side_feeds,
                                         reserved_tiles=power_tiles)
            except WorkStateSignal as error:
                if error.code not in {"dedicated_belt_route_wait", "research_lab_collision_wait"}:
                    raise
                last_error = error
    if last_error:
        raise last_error
    raise WorkStateSignal("No clear physical lab row", code="research_lab_site_wait", state="planned",
                          classification="intended_difficulty")


def _lab_side_assignments(existing, missing):
    available = [side for side in ("west", "east") if side not in existing.values()]
    assignments = []
    for choices in product((None, *available), repeat=len(missing)):
        ends = {pack: side for pack, side in zip(missing, choices) if side}
        if len(ends) == len(set(ends.values())):
            assignments.append({**existing, **ends})
    return sorted(assignments, key=len)


def _route_lab_packet(client, packet, previous, sources, origin, *, side_feeds=None, reserved_tiles=()):
    from planners.research_labs import PACK_LANES

    side_feeds = packet.get("side_feeds", {}) if side_feeds is None else side_feeds
    missing = sorted(PACK_LANES.keys() - sources.keys())
    assignments = _lab_side_assignments(side_feeds, missing) if packet["count"] == 1 else [side_feeds]
    for future_sides in assignments:
        try:
            return _route_lab_approaches(client, packet, previous, sources, origin, side_feeds, future_sides,
                                         reserved_tiles)
        except WorkStateSignal as error:
            if error.code not in {"research_lab_collision_wait", "dedicated_belt_route_wait"}:
                raise
            last_error = error
    raise last_error


def _route_lab_approaches(client, packet, previous, sources, origin, side_feeds, future_sides, reserved_tiles):
    from orchestrator.stage_transport import plan_new_belt_link
    from planners.belt_bridge import DIRECTION_VECTORS
    from planners.plan_validation import entity_footprint_tiles
    from planners.research_labs import (
        PACK_LANES, belt_lab_row, lab_lane_connection, lab_lane_input, validate_belt_lab_packet,
    )

    old_sources = packet.get("sources", {})
    amount = packet["count"]
    plan = belt_lab_row(amount, dict.fromkeys(sources, 1), origin=origin, side_feeds=side_feeds)
    plan.update(surface="nauvis", force="player")
    plan["phases"].extend(packet.get("plan", {}).get("phases", [])[1:])
    existing = {(a["entity"], a["position"]["x"], a["position"]["y"])
                for phase in packet.get("plan", {}).get("phases", []) for a in phase["actions"]}

    def additions(actions):
        return [a for a in actions if (a["entity"], a["position"]["x"], a["position"]["y"]) not in existing]

    # Reserve the lane rows and entrances of future packs as well.
    all_lanes = (belt_lab_row(amount, dict.fromkeys(PACK_LANES, 1), origin=origin,
                             side_feeds=future_sides)["phases"][0]
                 if set(sources) != PACK_LANES.keys() else plan["phases"][0])

    def approach(pack, distance):
        (x, y), heading = lab_lane_input(origin, pack, future_sides)
        dx, dy = DIRECTION_VECTORS[heading]
        return x - distance * dx, y - distance * dy

    # An end belt must not discharge science onto an unrelated installed belt.
    new_side_exits = {
        tuple(map(math.floor, approach(pack, -1))) for pack in side_feeds.keys() - old_sources.keys()
    }
    _check_lab_placement_space(client, additions(plan["phases"][0]["actions"]), clear_tiles=new_side_exits,
                               reserved_tiles=reserved_tiles)

    future_clear = set()
    if amount == 1:
        missing = PACK_LANES.keys() - sources.keys()
        current = {(a["entity"], a["position"]["x"], a["position"]["y"])
                   for a in plan["phases"][0]["actions"]}
        future_actions = [a for a in all_lanes["actions"]
                          if (a["entity"], a["position"]["x"], a["position"]["y"]) not in current]
        future_clear = {
            tuple(map(math.floor, approach(pack, distance)))
            for pack in missing for distance in ((1, -1) if pack in future_sides else (1, 2, -3))
        }
        _check_lab_placement_space(client, future_actions, clear_tiles=future_clear, reserved_tiles=reserved_tiles)
        future_body = set().union(*(entity_footprint_tiles(a) for a in future_actions))
        owned_routes = set().union(*(entity_footprint_tiles(a) for phase in plan["phases"][1:]
                                    for a in phase["actions"]))
        if (future_clear | future_body) & owned_routes:
            raise WorkStateSignal("Owned lab routes obstruct a future science lane",
                                  code="research_lab_collision_wait", state="planned",
                                  classification="intended_difficulty")
        lab_body = set().union(*(entity_footprint_tiles(a) for a in all_lanes["actions"]))
        for pack in missing & future_sides.keys():
            x, y = map(math.floor, approach(pack, 1))
            entries = {(x - 1, y), (x + 1, y), (x, y + 1)} - lab_body - future_clear - owned_routes - set(reserved_tiles)
            if entries:
                xs, ys = zip(*entries)
                entries -= live_base.occupied_tiles(
                    client, "nauvis", (min(xs), min(ys)), (max(xs) + 1, max(ys) + 1),
                )
            if not entries:
                raise WorkStateSignal("No entry to the future end loader", code="research_lab_collision_wait",
                                      state="planned", classification="intended_difficulty")
            future_clear.update(entries)
        future_clear.update(tuple(map(math.floor, approach(pack, -1))) for pack in side_feeds)

    for pack in sorted(sources.keys() - old_sources.keys()):
        head, heading = lab_lane_input(origin, pack, side_feeds)
        entrances = []
        for other in PACK_LANES.keys() - {pack}:
            _, other_heading = lab_lane_input(origin, other, future_sides)
            distances = (1,) if other in future_sides else (1, 2)
            for distance in distances:
                x, y = approach(other, distance)
                entrances.append({"action_type": "place_ghost", "entity": "transport-belt",
                                  "direction": other_heading, "position": {"x": x, "y": y}})
        # Reserve each sibling lane's (source, source + 1) discharge corridor so off-axis
        # routes expanding past obstacles route around rather than crowding adjacent outlets.
        exits = []
        for other in sources.keys() - old_sources.keys():
            if other == pack:
                continue
            _, other_start, other_dir = lab_lane_connection(other, sources[other], previous)
            if other_start == lab_lane_input(origin, other, side_feeds)[0]:
                continue
            dx, dy = DIRECTION_VECTORS[other_dir]
            for distance in (0, 1):
                exits.append({"action_type": "place_ghost", "entity": "transport-belt", "direction": other_dir,
                              "position": {"x": other_start[0] + dx * distance,
                                           "y": other_start[1] + dy * distance}})
        reserved = [all_lanes, *plan["phases"][1:], {"name": "lab_lane_entrances", "actions": entrances},
                    {"name": "lab_lane_exits", "actions": exits}]
        kwargs = dict(destination=approach(pack, 1), heading=heading, owner=packet["id"],
                      reserved_plan={"phases": reserved}, reserved_tiles=future_clear.union(reserved_tiles), max_search_nodes=48000,
                      allow_destination_turn=pack in side_feeds)
        _, start, direction = lab_lane_connection(pack, sources[pack], previous)
        if start == head:
            continue
        route = plan_new_belt_link(client, "nauvis", source=start, source_heading=direction, **kwargs)
        plan["phases"].append({"name": "supply_" + pack, "actions": route})
    updated = {**packet, "plan": plan, "origin": list(origin), "sources": sources}
    if side_feeds:
        updated["side_feeds"] = side_feeds
    validate_belt_lab_packet(updated, previous)
    _check_lab_placement_space(client, additions(a for phase in plan["phases"] for a in phase["actions"]))
    return updated


def _lab_baseline(bridge):
    baseline = 0
    if callable(getattr(bridge, "science_status", None)):
        status = load_json(bridge.science_status("nauvis", "player"))
        identity = report_identity(status)
        if (identity["surface"], identity["force"]) != ("nauvis", "player"):
            raise ValueError("lab baseline scope mismatch")
        baseline = status["labs"]["total"]
        if type(baseline) is not int or baseline < 0:
            raise ValueError("lab baseline unavailable")
    return baseline


def _save_lab_record(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(record, sort_keys=True))
    temporary.replace(path)


def _grid_external_reservations(session):
    from orchestrator.dedicated_science import reserved_science_growth
    from orchestrator.mall_builder import mall_grid_reserved_tiles, _reserved_district_tiles
    from orchestrator.power_district import load_reserved_tiles
    from orchestrator.science_feedstocks import owned_feedstock_power_tiles

    bridge = session.bridge
    output = getattr(bridge, "script_output", None)
    return (
        mall_grid_reserved_tiles(session.reference_point)
        | _reserved_district_tiles("nauvis", "player", include_labs=False)
        | (load_reserved_tiles(output) if output is not None else set())
        | owned_feedstock_power_tiles(bridge, "nauvis", "player")
        | reserved_science_growth(bridge, "nauvis", "player")
    )


def reserve_belt_lab_grid(session, *, dimensions=None, path=None, baseline=None):
    """Reserve the whole lab district before producers and mall cells take land."""
    from orchestrator import autonomous_builder as ab
    from orchestrator.dedicated_science import _transport_conflict
    from planners.research_labs import DEFAULT_LAB_GRID, lab_grid_reserved_tiles, lab_grid_site

    if path is None:
        ledger = ab._MATERIAL_RESERVATION_LEDGER
        if ledger is None:
            raise ValueError("lab reservation requires an owned episode ledger")
        path = ledger.path.with_suffix(".belt-research-labs.json")
    if path.exists():
        record = _read_belt_lab_record(path)
        grid = record.get("grid") or {}
        if dimensions is not None and tuple(dimensions) != (grid.get("rows"), grid.get("columns")):
            raise ValueError("Requested lab grid dimensions differ from the owned site")
        return record
    rows, columns = DEFAULT_LAB_GRID if dimensions is None else dimensions
    relative = lab_grid_reserved_tiles(lab_grid_site(rows=rows, columns=columns))
    xs, ys = zip(*relative)
    left, top = min(xs), min(ys)
    width, height = max(xs) - left + 1, max(ys) - top + 1
    x, y = map(round, session.reference_point)
    center = x - width // 2, y - height // 2
    anchors = [center, *((center[0] + dx * width, center[1] + dy * height)
                         for dx, dy in ((0, -1), (-1, 0), (1, 0), (0, 1)))]
    reserved = _grid_site_external_reservations(session, _grid_external_reservations(session))
    sites = live_base.find_clear_areas(
        session.client, "nauvis", anchors, width, height,
        avoid_all_resources=True, reserved_tiles=reserved,
        footprint={(x - left, y - top) for x, y in relative},
    )
    for sx, sy in dict.fromkeys(site for site in sites.values() if site is not None):
        grid = lab_grid_site((round(sx) - left, round(sy) - top), rows=rows, columns=columns)
        if _transport_conflict(session.client, lab_grid_reserved_tiles(grid)):
            continue
        record = {"grid": grid, "baseline_labs": _lab_baseline(session.bridge) if baseline is None else baseline,
                  "packets": []}
        _save_lab_record(path, record)
        return record
    raise WorkStateSignal("No clear lab grid and belt approach footprint", code="research_lab_site_wait",
                          state="planned", classification="intended_difficulty")


def owned_lab_reservation_tiles(surface, force):
    """Return the scoped geometric claim, including unbuilt lab and belt tiles."""
    from orchestrator import autonomous_builder as ab
    from planners.plan_validation import actions, entity_footprint_tiles
    from planners.research_labs import lab_grid_reserved_tiles

    ledger = ab._MATERIAL_RESERVATION_LEDGER
    if ledger is None or (ledger.surface, ledger.force) != (surface, force):
        return set()
    try:
        record = json.loads(ledger.path.with_suffix(".belt-research-labs.json").read_bytes())
    except FileNotFoundError:
        return set()
    if "grid" not in record:
        return set()
    reserved = lab_grid_reserved_tiles(record["grid"])
    reserved.update(tile for packet in record["packets"] for a in actions(packet["plan"])
                    for tile in entity_footprint_tiles(a))
    return reserved


def committed_lab_reservation_tiles(surface, force):
    """The lab claim once a packet exists. An unbuilt default site can still move out of the way."""
    from orchestrator import autonomous_builder as ab

    ledger = ab._MATERIAL_RESERVATION_LEDGER
    if ledger is None or (ledger.surface, ledger.force) != (surface, force):
        return set()
    try:
        record = json.loads(ledger.path.with_suffix(".belt-research-labs.json").read_bytes())
    except FileNotFoundError:
        return set()
    return owned_lab_reservation_tiles(surface, force) if record.get("packets") else set()


def _near_source_siting_enabled() -> bool:
    """ops_science_commissioning: site the first lab beside the packs it will burn."""
    from orchestrator.session_config import active_session_config

    config = active_session_config()
    return bool(config and getattr(config, "science_commissioning", False))


def _grid_route_distance(grid, sources):
    from planners.research_labs import grid_pack_entrances

    entrances = grid_pack_entrances(grid)
    return sum(abs(entrances[pack][0] - port[0]) + abs(entrances[pack][1] - port[1])
               for pack, port in sources.items())


def _lab_site_recovery_enabled(session) -> bool:
    """Opt-in recovery lever read from active session config or session attribute."""
    from orchestrator.session_config import active_session_config

    config = active_session_config()
    if config is not None and hasattr(config, "lab_site_recovery"):
        return bool(config.lab_site_recovery)
    return bool(getattr(session, "lab_site_recovery_enabled", False))


def _lab_grid_relocation_enabled(session) -> bool:
    """Enable uncommitted lab grid relocation without shifting bootstrap iron refinery placement."""
    if _lab_site_recovery_enabled(session) or _near_source_siting_enabled():
        return True
    from orchestrator.session_config import active_session_config

    config = active_session_config()
    if config is not None and hasattr(config, "lab_relocate_only"):
        return bool(config.lab_relocate_only)
    return bool(getattr(session, "lab_relocate_only_enabled", False))


def refinery_lab_reservation_tiles(surface, force):
    """Respect the lab claim during new refinery siting only in the recovery arm."""
    if not _lab_site_recovery_enabled(None):
        return set()
    return owned_lab_reservation_tiles(surface, force)


def _grid_site_external_reservations(session, external):
    from orchestrator.dedicated_science import owned_science_layout_tiles

    reserved = set(external)
    if getattr(session, "episode_id", None) and getattr(session, "script_output", None):
        reserved |= owned_science_layout_tiles(session)
    return reserved


def _lab_grid_is_uncommitted(session, record, ledger, owner: str) -> bool:
    """True only when a reserved lab grid has zero saved, funded, submitted or live commitments."""
    from planners.research_labs import LAB_GRID_PHASE, LAB_PITCH

    grid = record.get("grid")
    if not grid or record.get("packets"):
        return False
    if ledger is not None:
        if ledger.project_is_active(owner):
            return False
        projects = getattr(ledger, "projects", None)
        if isinstance(projects, Mapping) and any(
            (pid == owner or pid.startswith("belt_research_labs"))
            and getattr(project, "state", None) != "failed"
            for pid, project in projects.items()
        ):
            return False
    invocations = getattr(getattr(session, "bridge", None), "operation_invocations", None)
    if invocations is not None:
        if any(
            phase.get("name") == LAB_GRID_PHASE
            for entry in invocations.returned_plans(phase_prefixes=(LAB_GRID_PHASE,))
            for phase in entry.get("plan", {}).get("phases", ())
        ):
            return False
    client = getattr(session, "client", None)
    if hasattr(client, "command"):
        from tools.rcon_client import RconError

        ox, oy = grid["origin"]
        lab_keys = [
            ("lab", (ox + 1.5 + LAB_PITCH * col, oy + 1.5 + LAB_PITCH * row))
            for row in range(grid["rows"]) for col in range(grid["columns"])
        ]
        try:
            states = live_base.construction_entity_states(client, "nauvis", "player", lab_keys)
        except (RconError, live_base.TelemetryError, OSError, ValueError):
            return False
        if any(states.get(key) != "unplaced" for key in lab_keys):
            return False
    return True


def _grid_footprint_conflict(client, grid, external_reservations, sources):
    """Return the first conflicting tile on the reserved grid, or None if completely clear."""
    from planners.research_labs import _step, grid_pack_approach_tiles, grid_pack_entrances, lab_grid_reserved_tiles

    reserved = lab_grid_reserved_tiles(grid)
    entrances = grid_pack_entrances(grid)
    allowed_source_tiles = set()
    for pack, port in sources.items():
        if pack not in entrances:
            continue
        approach = grid_pack_approach_tiles(entrances[pack])
        pack_exit = {tuple(map(math.floor, _step(port[:2], port[2], distance))) for distance in (0, 1, 2)}
        allowed_source_tiles.update(pack_exit & approach)
    check_tiles = reserved - allowed_source_tiles
    overlap = check_tiles & external_reservations
    if overlap:
        return sorted(overlap)[0]
    if check_tiles:
        xs, ys = zip(*check_tiles)
        occupied = live_base.occupied_tiles(
            client, "nauvis", (min(xs), min(ys)), (max(xs) + 1, max(ys) + 1),
        )
        hit = check_tiles & occupied
        if hit:
            return sorted(hit)[0]
    return None


def _recover_uncommitted_lab_grid(
    session, grid, packet, count, packs, *, sources, external, site_reserved,
    max_candidates: int = LAB_SITE_RECOVERY_MAX_CANDIDATES, closer_than: float | None = None,
):
    """Search bounded legal sites using the real planner for an entirely uncommitted lab grid."""
    from orchestrator.dedicated_science import _transport_conflict
    from planners.research_labs import lab_grid_reserved_tiles, lab_grid_site

    rows, columns = grid["rows"], grid["columns"]
    relative = lab_grid_reserved_tiles(lab_grid_site(rows=rows, columns=columns))
    xs, ys = zip(*relative)
    left, top = min(xs), min(ys)
    width, height = max(xs) - left + 1, max(ys) - top + 1
    footprint = {(x - left, y - top) for x, y in relative}

    mean_x = round(sum(port[0] for port in sources.values()) / len(sources))
    mean_y = round(sum(port[1] for port in sources.values()) / len(sources))
    source_center = (mean_x - width // 2, mean_y - height // 2)
    ref_x, ref_y = map(round, session.reference_point)
    ref_center = (ref_x - width // 2, ref_y - height // 2)

    offsets = (
        (0, 0),
        (0, -1), (-1, 0), (1, 0), (0, 1),
        (-1, -1), (1, -1), (-1, 1), (1, 1),
        (0, -2), (-2, 0), (2, 0), (0, 2),
    )
    anchors = [(source_center[0] + dx * width, source_center[1] + dy * height) for dx, dy in offsets]
    if abs(ref_center[0] - source_center[0]) <= 2 * width and abs(ref_center[1] - source_center[1]) <= 2 * height:
        anchors.append(ref_center)
    anchors = list(dict.fromkeys(anchors))

    def collect_candidates(anchor_list, seen_origins):
        sites = live_base.find_clear_areas(
            session.client, "nauvis", anchor_list, width, height,
            max_radius=_LAB_SITE_RECOVERY_MAX_RADIUS, step=_LAB_SITE_RECOVERY_STEP,
            avoid_all_resources=True, reserved_tiles=site_reserved, footprint=footprint,
        )
        found = []
        for sx, sy in dict.fromkeys(site for site in sites.values() if site is not None):
            origin = (round(sx) - left, round(sy) - top)
            if origin in seen_origins:
                continue
            seen_origins.add(origin)
            candidate = lab_grid_site(origin, rows=rows, columns=columns)
            route_dist = _grid_route_distance(candidate, sources)
            drift = abs(origin[0] - grid["origin"][0]) + abs(origin[1] - grid["origin"][1])
            found.append((route_dist, drift, origin[0], origin[1], candidate))
        found.sort()
        return [candidate for *_, candidate in found]

    seen = {tuple(grid["origin"])}
    candidates = collect_candidates(anchors, seen)
    if not candidates and ref_center not in anchors:
        ref_anchors = [ref_center, *((ref_center[0] + dx * width, ref_center[1] + dy * height)
                                     for dx, dy in ((0, -1), (-1, 0), (1, 0), (0, 1)))]
        candidates = collect_candidates(list(dict.fromkeys(ref_anchors)), seen)

    if closer_than is not None:
        candidates = [c for c in candidates if _grid_route_distance(c, sources) < closer_than]
    for candidate in candidates[:max_candidates]:
        # Rank from the shared clear-area survey before spending per-site
        # occupancy and transport reads. Stop at the first verified route.
        if _grid_footprint_conflict(session.client, candidate, site_reserved, sources) is not None:
            continue
        if _transport_conflict(session.client, lab_grid_reserved_tiles(candidate)):
            continue
        candidate_verified = {}
        try:
            planned = _physical_grid_plan(
                session, packet, candidate, count, packs,
                verified_sources=candidate_verified, sources=sources, external=external,
            )
        except WorkStateSignal as error:
            if error.code not in {"dedicated_belt_route_wait", "research_lab_collision_wait"}:
                raise
            continue
        return candidate, planned, candidate_verified
    return None


def _physical_grid_plan(session, packet, grid, count, packs, *, verified_sources, sources=None, external=None):
    from orchestrator.stage_transport import plan_new_belt_link
    from planners.plan_validation import actions, entity_footprint_tiles
    from planners.research_labs import (
        _step, belt_lab_grid, grid_pack_approach_tiles, grid_pack_entrances, grid_transport_targets,
        lab_grid_reserved_tiles,
    )

    old_sources = packet.get("sources", {})
    missing_packs = packs.keys() - old_sources.keys()
    sources = (
        _physical_pack_sources(session, old_sources.keys() | packs.keys(), old_sources)
        if sources is None else dict(sources)
    )
    verified_sources.update(sources)
    plan = belt_lab_grid(grid, count, sources)
    plan["phases"].extend(packet.get("plan", {}).get("phases", [])[1:])
    reserved = lab_grid_reserved_tiles(grid)
    external = _grid_external_reservations(session) if external is None else external
    entrances = grid_pack_entrances(grid)
    # Protect exits of all sibling sources being connected in this transaction.
    exits = {pack: {tuple(map(math.floor, _step(port[:2], port[2], step))) for step in (0, 1)}
             for pack, port in sources.items()}
    for pack in sorted(missing_packs):
        x, y, direction = sources[pack]
        entrance = entrances[pack]
        ex, ey, heading = entrance
        blocked = reserved - grid_pack_approach_tiles(entrance)
        source_tile = math.floor(x), math.floor(y)
        if source_tile in blocked:
            raise WorkStateSignal("Dedicated lab source overlaps the reserved grid",
                                  code="research_lab_collision_wait", state="planned",
                                  classification="intended_difficulty", details={"item": pack, "tile": source_tile})
        start = _step((x, y), direction)
        if start == _step((ex, ey), heading):
            continue
        blocked |= external
        blocked.update(tile for sibling, tiles in exits.items() if sibling != pack for tile in tiles)
        route = plan_new_belt_link(
            session.client, "nauvis", source=start, source_heading=direction, destination=(ex, ey), heading=heading,
            owner=packet["id"], reserved_plan=plan, reserved_tiles=blocked, max_search_nodes=48000,
        )
        plan["phases"].append({"name": "supply_" + pack, "actions": route})
    updated = {"id": packet["id"], "count": count, "plan": plan, "sources": sources}
    grid_transport_targets(updated, grid)
    installed = {tile for a in actions(packet.get("plan", {})) for tile in entity_footprint_tiles(a)}
    _check_lab_placement_space(session.client,
                               [a for a in actions(plan) if not entity_footprint_tiles(a) <= installed],
                               reserved_tiles=external)
    return updated


_LAB_TRANSPORT_SURVEY = """
local s,f=game.surfaces.nauvis,game.forces.player
local bad,protected,belts,lanes,frontier={},{},{},{},nil
local function same(e,p) return e and p and e.position.x==p[1] and e.position.y==p[2] end
local function tile(p,q) return p and math.floor(p.x)==math.floor(q[1]) and math.floor(p.y)==math.floor(q[2]) end
local function key(p) return math.floor(p.x)..','..math.floor(p.y) end
local west,north,east,south
for _,a in ipairs(targets) do
  local e=s.find_entities_filtered{name=a.name,force=f,position=a.pos,radius=0.01}[1]
  local ok=same(e,a.pos) and not e.to_be_deconstructed()
  if ok and a.dir then ok=e.direction==defines.direction[a.dir] end
  if ok and a.role then ok=e.belt_to_ground_type==a.role and same(e.underground_belt_neighbour,a.peer) end
  if ok and a.out then
    local outputs=e.belt_neighbours.outputs
    ok=#outputs==1 and same(outputs[1],a.out) and outputs[1].force==f
  end
  if ok and a.lab then
    ok=same(e.drop_target,a.lab) and (not a.pickup_name and tile(e.pickup_position,a.pickup)
       or a.pickup_name and e.drop_target.force==f)
    if ok and a.pickup_name then
      local pick=e.pickup_target
      if a.pickup_name=='transport-belt' and not pick and tile(e.pickup_position,a.pickup) then
        pick=s.find_entities_filtered{name=a.pickup_name,force=f,position=a.pickup,radius=0.01}[1]
      end
      ok=same(pick,a.pickup) and pick.name==a.pickup_name and pick.force==f and not pick.to_be_deconstructed()
    end
  end
  if ok and a.belt and a.role~='output' then
    local parents=a.parents or (a.up and {a.up} or {})
    local seen=0
    for _,v in pairs(e.belt_neighbours.inputs) do
      seen=seen+1
      local matched=false
      for _,p in ipairs(parents) do if same(v,p) then matched=true end end
      if v.force~=f or not matched then ok=false end
    end
    if seen~=#parents then ok=false end
  end
  if ok and (a.lanes or a.allowed_pack) then
    local counts={0,0}
    for lane=1,2 do
      local allowed=a.allowed_pack or a.lanes[lane]
      for _,stack in pairs(e.get_transport_line(lane).get_contents()) do
        if stack.name~=allowed then ok=false end
        counts[lane]=counts[lane]+stack.count
      end
    end
    if a.lane_sample then lanes[#lanes+1]={position=a.pos,packs=a.lanes,counts=counts,tick=game.tick} end
  end
  if ok and a.frontier then
    local inventory={}
    for _,item in pairs(e.get_inventory(defines.inventory.lab_input).get_contents()) do
      inventory[item.name]=(inventory[item.name] or 0)+item.count
    end
    local research=f.current_research
    local required={}
    if research then
      for _,item in pairs(research.research_unit_ingredients) do required[item.name]=true end
    end
    frontier={position=a.pos,unit=e.unit_number,inventory=inventory,tick=game.tick,
      working=e.status==defines.entity_status.working,required=required,research=research and research.name}
  end
  if not ok then bad[#bad+1]=a.pos
  elseif a.loaders then
    protected[e.unit_number]=a
    if a.belt then belts[key(e.position)]=a end
    local x,y=a.pos[1],a.pos[2]
    west=math.min(west or x,x);north=math.min(north or y,y)
    east=math.max(east or x,x);south=math.max(south or y,y)
  end
end
if west then
  for _,arm in pairs(s.find_entities_filtered{area={{west-4,north-4},{east+4,south+4}},type={'inserter','mining-drill'}}) do
    local target=arm.drop_target and protected[arm.drop_target.unit_number]
    if not target and arm.drop_position then target=belts[key(arm.drop_position)] end
    if target then
      local allowed=false
      for _,pos in ipairs(target.loaders) do if arm.force==f and same(arm,pos) then allowed=true end end
      if not allowed then bad[#bad+1]=target.pos end
    end
  end
end
rcon.print(helpers.table_to_json({bad=bad,lanes=lanes,frontier=frontier}))
"""


def _check_lab_transport(client, packet, previous, *, grid=None):
    """Read back native pack sources, inserter targets, tunnel pairings and all incoming feeds."""
    from planners.research_labs import grid_transport_targets, lab_transport_targets

    targets = grid_transport_targets(packet, grid) if grid else lab_transport_targets(packet, previous)
    evidence = {"lanes": [], "frontier": None}
    for offset in range(0, len(targets), 48):
        payload = json.dumps(targets[offset:offset + 48], separators=(",", ":"))
        lua = "local targets=helpers.json_to_table(" + json.dumps(payload) + "); " + " ".join(_LAB_TRANSPORT_SURVEY.splitlines())
        survey = json.loads(live_base.run_silent_command(client, lua))
        if survey["bad"]:
            raise WorkStateSignal("Owned lab feed differs from its verified route",
                                  code="research_lab_belt_readback_wait", state="constructing",
                                  classification="intended_difficulty",
                                  details={"owner": packet["id"], "positions": survey["bad"]})
        evidence["lanes"].extend(survey.get("lanes") or ())
        if survey.get("frontier") is not None:
            evidence["frontier"] = survey["frontier"]
    if grid and (evidence["frontier"] is None
                 or len(evidence["lanes"]) != sum(bool(target.get("lane_sample")) for target in targets)):
        raise ValueError("Incomplete native lab grid telemetry")
    if grid:
        frontier = evidence["frontier"]
        packs = packet["sources"].keys()
        evidence["arrived_at_frontier"] = sorted(packs & frontier["inventory"].keys())
        evidence["researching_at_frontier"] = sorted(packs & frontier["required"].keys()) if frontier["working"] else []
    return evidence


def _read_belt_lab_record(path):
    from orchestrator.checkpoint_restart_state import _validate_research_labs

    raw = path.read_bytes()
    _validate_research_labs(raw, dedicated=True)
    return json.loads(raw)


def funded_belt_lab_packet(session, *, count, packs, owner):
    """Return verified funding or the specific outlet blocking an affordable packet."""
    from orchestrator import autonomous_builder as ab
    from orchestrator.construction_coverage import _owner_construction_stock
    from tools.rcon_client import RconError

    ledger = ab._MATERIAL_RESERVATION_LEDGER
    if ledger is None:
        return None
    try:
        record = _read_belt_lab_record(ledger.path.with_suffix(".belt-research-labs.json"))
        owned = record["packets"]
        packet = next((p for p in owned if not p.get("complete")), None)
        if (packet is None or packet["id"] != owner
                or record["baseline_labs"] + sum(p["count"] for p in owned) != count
                or not packs.keys() <= packet["sources"].keys()):
            return None
        surface, force = "nauvis", "player"
        plan = packet["plan"]
        remaining = live_base.plan_construction_status(session.client, surface, force, plan)["remaining"]
        placements = [(a["entity"], (a["position"]["x"], a["position"]["y"]))
                      for phase in plan["phases"] for a in phase["actions"]]
        stock = _owner_construction_stock(session.client, surface, force, placements, owner)
        if stock is None or any(stock.get(item, 0) < amount for item, amount in remaining.items()):
            return None
        sources = _physical_pack_sources(session, packet["sources"], packet["sources"])
        return {"remaining": remaining, "verified_sources": sources}
    except WorkStateSignal as error:
        if error.code == "research_lab_source_wait":
            return {"source_wait": error.details}
        return None
    except (OSError, ValueError, KeyError, TypeError, RconError, live_base.TelemetryError):
        return None


def _lab_equipment_health(client, actions):
    powered = [a for a in actions if a["entity"] in {"lab", "inserter", "fast-inserter", "long-handed-inserter"}]
    return [row for offset in range(0, len(powered), 64)
            for row in live_base.plan_entity_health(
                client, "nauvis", "player", {"phases": [{"actions": powered[offset:offset + 64]}]},
            )["entities"]]


def _unpowered_lab_equipment(health):
    return [row["expected"]["position"] for row in health
            if not row["found"] or row.get("electric_network_id") is None or (row.get("energy") or 0) <= 0
            or row.get("status") == "no_power"]


def observe_owned_belt_labs(session, packs):
    """Read the current service state of the episode's exact lab packets."""
    from orchestrator import autonomous_builder as ab
    from tools.rcon_client import RconError

    ledger = ab._MATERIAL_RESERVATION_LEDGER
    if ledger is None:
        return {"state": "unknown"}
    path = ledger.path.with_suffix(".belt-research-labs.json")
    try:
        record = _read_belt_lab_record(path)
    except FileNotFoundError:
        return {"state": "unowned"}
    except (OSError, ValueError, KeyError, TypeError):
        return {"state": "unknown"}
    packets = record["packets"]
    grid = record.get("grid")
    grid_facts = ({"grid": grid, "baseline_labs": record["baseline_labs"],
                   "packs": sorted(packets[0]["sources"]) if packets else []} if grid else {})
    if not packets:
        return {"state": "unowned", **grid_facts}
    committed = sum(packet["count"] for packet in packets)
    facts = {"committed": committed, "target_count": min(256, record["baseline_labs"] + committed), **grid_facts}
    if any(not p.get("complete") or p.get("coverage_target") for p in packets):
        # A grid has exactly one validated cumulative packet. Its expansion
        # can add a lane without changing the number of labs.
        if grid and not packets[0].get("construction_ack") and not packets[0].get("complete"):
            facts["pending_owner"] = packets[0]["id"]
        return {**facts, "state": "pending", "reason": "construction"}
    missing_lanes = any(packs.keys() - p["sources"].keys() for p in packets)
    if missing_lanes and not grid:
        return {**facts, "state": "repair", "reason": "missing_lane"}
    working = 0
    try:
        for index, packet in enumerate(packets):
            previous = packets[index - 1] if index else None
            if grid:
                _physical_pack_sources(session, packet["sources"], packet["sources"])
                facts["transport"] = _check_lab_transport(session.client, packet, None, grid=grid)
            else:
                _check_lab_transport(session.client, packet, previous)
            equipment = [a for phase in packet["plan"]["phases"] for a in phase["actions"]]
            health = _lab_equipment_health(session.client, equipment)
            if _unpowered_lab_equipment(health):
                return {**facts, "state": "repair", "reason": "equipment_or_power"}
            working += sum(row["expected"]["name"] == "lab" and row.get("status") == "working" for row in health)
    except WorkStateSignal as error:
        return {**facts, "state": "repair", "reason": error.code, **({"details": error.details} if grid else {})}
    except (OSError, ValueError, KeyError, TypeError, RconError, live_base.TelemetryError):
        return {**facts, "state": "unknown"}
    if missing_lanes:
        return {**facts, "state": "repair", "reason": "missing_lane", "working": working}
    return {**facts, "state": "ready", "working": working}


def _repair_grid_power(session, placements, reserved_tiles, unpowered):
    if not unpowered:
        return
    from orchestrator import autonomous_builder as ab

    consumer = unpowered[0]["x"], unpowered[0]["y"]
    poles = [point for entity, point in placements if entity == "medium-electric-pole"]
    nearest = min(poles, key=lambda point: math.dist(point, consumer))
    ab.extend_power(session.client, session.bridge, "nauvis", "player", nearest, session.emit,
                    reserved_tiles=reserved_tiles)


def build_labs(session, *, count: int, packs: dict[str, float]) -> dict:
    """One funded, persisted lab packet; retries reconcile the same geometry."""
    from planners.research_labs import (
        BELT_LAB_PHASE, LAB_GRID_PHASE, LAB_PACKET_MAX, PACK_LANES, SCIENCE_GRID_PACKS,
        lab_grid_reserved_tiles, logistic_lab_row,
    )
    from orchestrator import autonomous_builder as ab
    from orchestrator.science_feedstocks import owned_feedstock_power_tiles
    from orchestrator.construction_coverage import (
        _await_bot_built_infrastructure, _construction_ghost_diagnostics,
    )
    from orchestrator.extraction_transport import planned_footprint_tiles
    from orchestrator.operation_invocations import acknowledged_layout, plan_sha256
    if type(count) is not int or not 1 <= count <= 256:
        raise ValueError("explicit lab target must be 1..256")
    c, b, emit = session.client, session.bridge, session.emit
    surface, force = "nauvis", "player"
    physical = getattr(session, "ops_dedicated_science_lines", False)
    if physical and (not packs or set(packs) - SCIENCE_GRID_PACKS
                     or any(not _number(v, minimum=0.000001) for v in packs.values())):
        raise ValueError("Dedicated lab supply requires observed packs with assigned belt slots")
    ledger = ab._MATERIAL_RESERVATION_LEDGER
    if ledger is None:
        raise ValueError("lab construction requires an owned episode ledger")
    path = ledger.path.with_suffix(".belt-research-labs.json" if physical else ".research-labs.json")

    def save():
        _save_lab_record(path, record)

    if path.exists():
        record = _read_belt_lab_record(path) if physical else json.loads(path.read_bytes())
    else:
        record = {"packets": [], "baseline_labs": _lab_baseline(b)}
        if physical and count > record["baseline_labs"]:
            record = reserve_belt_lab_grid(session, path=path, baseline=record["baseline_labs"])
    owned = record["packets"]
    grid = record.get("grid")
    if physical and owned and not grid and set(packs) - PACK_LANES.keys():
        raise ValueError("This legacy lab row only supports MP4 science packs")
    if any((p["plan"]["phases"][0]["name"] in {BELT_LAB_PHASE, LAB_GRID_PHASE}) != physical for p in owned):
        raise ValueError("Owned lab packet supply mode differs from this episode")
    committed = sum(p["count"] for p in owned)
    owned_target = max(0, count - record.get("baseline_labs", 0))
    packet = next((p for p in record["packets"] if not p.get("complete") or p.get("coverage_target")), None)
    new_packet = None
    verified_sources = {}
    if grid and packet is None:
        amount = min(grid["rows"] * grid["columns"], max(owned_target, committed))
        existing = owned[0] if owned else {"id": "belt_research_labs_0"}
        if amount and (amount > committed or packs.keys() - existing["sources"].keys()):
            if (_lab_grid_relocation_enabled(session)
                    and _lab_grid_is_uncommitted(session, record, ledger, existing["id"])):
                sources = _physical_pack_sources(session, packs.keys(), {})
                external = _grid_external_reservations(session)
                site_reserved = _grid_site_external_reservations(session, external)
                conflict_tile = _grid_footprint_conflict(session.client, grid, site_reserved, sources)
                primary_error = None
                recovered = None
                near_source = _near_source_siting_enabled()
                if near_source and conflict_tile is None:
                    # The default site predates every science row. A legal one costs up to 245
                    # tiles of belt that fill with packs before a lab sees them.
                    recovered = _recover_uncommitted_lab_grid(
                        session, grid, existing, amount, packs,
                        sources=sources, external=external, site_reserved=site_reserved,
                        closer_than=_grid_route_distance(grid, sources),
                    )
                if recovered is None and conflict_tile is None:
                    try:
                        new_packet = packet = _physical_grid_plan(
                            session, existing, grid, amount, packs,
                            verified_sources=verified_sources, sources=sources, external=external,
                        )
                    except WorkStateSignal as error:
                        if error.code not in {"dedicated_belt_route_wait", "research_lab_collision_wait"}:
                            raise
                        primary_error = error
                elif recovered is None:
                    primary_error = WorkStateSignal(
                        "Uncommitted lab grid conflicts with external reservations",
                        code="research_lab_collision_wait", state="planned",
                        classification="intended_difficulty", details={"tile": list(conflict_tile)},
                    )
                if packet is None:
                    if recovered is None:
                        recovered = _recover_uncommitted_lab_grid(
                            session, grid, existing, amount, packs,
                            sources=sources, external=external, site_reserved=site_reserved,
                            **({"max_candidates": _NEAR_SOURCE_MAX_CANDIDATES} if near_source else {}),
                        )
                    if recovered is None:
                        raise primary_error
                    recovered_grid, recovered_packet, recovered_verified = recovered
                    old_origin = grid["origin"]
                    record["grid"] = grid = recovered_grid
                    verified_sources.update(recovered_verified)
                    new_packet = packet = recovered_packet
                    if callable(emit):
                        emit(
                            f"LAB SITE RECOVERY: relocated uncommitted {grid['rows']}x{grid['columns']} "
                            f"lab grid from {old_origin} to {grid['origin']}"
                        )
            else:
                new_packet = packet = _physical_grid_plan(
                    session, existing, grid, amount, packs, verified_sources=verified_sources,
                )
            owned[:] = [packet]
            save()
    if physical and not grid and packet is None:
        packet = next((p for p in owned if packs.keys() - p["sources"].keys()), None)
        if packet is not None:
            index = owned.index(packet)
            updated = _physical_lab_plan(session, packet, owned[index - 1] if index else None, packs)
            updated.pop("construction_ack", None)
            updated.pop("complete", None)
            owned[index] = packet = updated
            save()
    if not grid and packet is None and committed < owned_target:
        amount = min(LAB_PACKET_MAX, owned_target - committed)
        owner_prefix = "belt_research_labs" if physical else "research_labs"
        packet = {"count": amount, "id": f"{owner_prefix}_{committed}"}
        if physical:
            packet = _physical_lab_plan(session, packet, owned[-1] if owned else None, packs)
        else:
            area = live_base.find_clear_area(c, surface, session.reference_point, amount * 3 + 2, 7,
                                             avoid_resources=True, resource_clearance=5)
            if area is None:
                raise WorkStateSignal("No legal lab site", code="research_lab_site_wait", state="planned",
                                      classification="intended_difficulty")
            origin = (round(area[0]) + 1, round(area[1]) + 1)
            packet["plan"] = logistic_lab_row(amount, packs, origin=origin)
            packet["plan"].update(surface=surface, force=force)
        new_packet = packet
        record["packets"].append(packet)
        save()
    if packet is None:
        # Re-submit owned plans to reconcile damage/configuration, never choose a new site.
        packets = record["packets"]
    elif physical:
        # A belt extension draws through every preceding row. Repair upstream gaps first.
        packets = owned[:owned.index(packet) + 1]
    else:
        packets = [packet]
    transport = None
    for packet in packets:
        plan = packet["plan"]
        owner = packet["id"]
        plan_hash = plan_sha256(plan)
        actions = [a for phase in plan["phases"] for a in phase["actions"]]
        source_wait = None
        if physical:
            expected = packet["sources"]
            unchecked = {p for p in expected if verified_sources.get(p) != expected[p]}
            try:
                verified_sources.update(_physical_pack_sources(session, unchecked, expected))
            except WorkStateSignal as error:
                # An existing lab can regain power while its upstream outlet
                # is unavailable. Never build or certify a lane on that basis.
                if (error.code != "research_lab_source_wait" or not grid
                        or packet.get("construction_ack") != plan_hash or not hasattr(c, "command")):
                    raise
                source_wait = error
            index = owned.index(packet)
            previous = owned[index - 1] if index else None
        placements = [(a["entity"], (a["position"]["x"], a["position"]["y"])) for a in actions]
        reserved_tiles = planned_footprint_tiles(plan)
        power_tiles = owned_feedstock_power_tiles(b, surface, force) if physical else set()
        reserved_tiles.update(power_tiles)
        if grid:
            reserved_tiles.update(lab_grid_reserved_tiles(grid) | _grid_external_reservations(session))
        scope = {"owner": owner, "plan_sha256": plan_hash, "surface": surface, "force": force}
        recorded_ack = packet.get("construction_ack")
        if recorded_ack is not None and recorded_ack != plan_hash:
            raise ValueError("lab acknowledgement does not match its owned plan")
        invocations = getattr(b, "operation_invocations", None)
        if recorded_ack is None and invocations is not None and not packet.get("complete") and packet is not new_packet:
            if any(acknowledged_layout(entry["report"]) and plan_sha256(entry["plan"]) == plan_hash
                   for entry in invocations.returned_plans()):
                recorded_ack = packet["construction_ack"] = plan_hash
                save()
        missing = actions
        if hasattr(c, "command") and (physical or recorded_ack or packet.get("complete")):
            states = live_base.construction_entity_states(c, surface, force, placements)
            if source_wait is not None:
                if all(states.get(key) == "installed" for key in placements):
                    health = _lab_equipment_health(c, actions)
                    if health and all(row["found"] for row in health):
                        _repair_grid_power(session, placements, reserved_tiles, _unpowered_lab_equipment(health))
                raise source_wait
            missing = [a for a, key in zip(actions, placements, strict=True) if states[key] == "unplaced"]
            coverage_target = packet.get("coverage_target")
            if coverage_target is not None:
                nearby = [key for key in placements if key[1] == tuple(coverage_target) and states[key] == "pending"]
                try:
                    diagnostics = _construction_ghost_diagnostics(c, surface, force, nearby)
                except (RuntimeError, OSError, ValueError):
                    diagnostics = []
                if any(d.get("construction_covered") is False for d in diagnostics):
                    try:
                        ab.extend_roboport_coverage(
                            c, b, surface, force, tuple(coverage_target), emit, reserved_tiles=reserved_tiles,
                        )
                    except WorkStateSignal as error:
                        error.details.update(scope)
                        raise
        submitted_hash = None
        if missing:
            if physical:
                _check_lab_placement_space(c, missing, reserved_tiles=power_tiles)
            missing_ids = {id(a) for a in missing}
            phases = [{**phase, "actions": [a for a in phase["actions"] if id(a) in missing_ids]}
                      for phase in plan["phases"]]
            delta = {**plan, "phases": [phase for phase in phases if phase["actions"]]}
            report = ab._submit(
                c, b, surface, delta, owner, emit, reservation_priority=50, require_funded=True,
                stage_coverage=lambda: ab._ensure_plan_construction_coverage(
                    c, b, surface, force, delta, emit, reserved_tiles=reserved_tiles),
            )
            if acknowledged_layout(report):
                packet["construction_ack"] = plan_hash
                save()
                if grid:
                    submitted_hash = plan_sha256(delta)
            elif hasattr(c, "command"):
                raise WorkStateSignal(
                    "Owned lab placement acknowledgement is unavailable",
                    code="research_lab_readback_required", state="constructing",
                    classification="intended_difficulty", details=scope,
                )
        try:
            _await_bot_built_infrastructure(
                c, surface, force, placements, emit, owner=owner, plan_hash=plan_hash,
                submitted_hash=submitted_hash, yield_while_pending=submitted_hash is not None,
            )
        except WorkStateSignal as error:
            if error.code == "construction_coverage_required":
                packet["coverage_target"] = error.details["target"]
                save()
            raise
        ledger.complete(owner)
        if not physical:
            # Current live ingredient requirements refresh existing requester configuration.
            template = logistic_lab_row(packet["count"], packs)
            requests = next(a["logistic_sections"] for a in template["phases"][0]["actions"]
                            if a["entity"] == "requester-chest")
            configuration = [{**a, "action_type": "configure_entity", "logistic_sections": requests}
                             for a in actions if a["entity"] == "requester-chest"]
            ab._submit(c, b, surface, {"surface": surface, "force": force,
                       "phases": [{"name": "configure_owned_labs", "actions": configuration}]},
                       owner + "_requests", emit)
        def unpowered_equipment():
            return _unpowered_lab_equipment(_lab_equipment_health(c, actions))

        if physical:
            transport = (_check_lab_transport(c, packet, previous, grid=grid) if grid
                         else _check_lab_transport(c, packet, previous))
        unpowered = unpowered_equipment() if physical else []
        if not physical or unpowered:
            if grid:
                _repair_grid_power(session, placements, reserved_tiles, unpowered)
            else:
                poles = [position for entity, position in placements if entity == "medium-electric-pole"]
                for position in poles:
                    ab.extend_power(c, b, surface, force, position, emit)
            if not physical:
                ab.ensure_logistic_coverage(c, b, surface, force,
                                           [p for name, p in placements if name == "requester-chest"], emit)
            if hasattr(c, "command"):
                unpowered = unpowered_equipment()
                if unpowered:
                    raise WorkStateSignal(
                        "Owned lab equipment is waiting for power",
                        code="research_lab_power_wait", state="power_wait",
                        classification="intended_difficulty", details={**scope, "pending": unpowered},
                    )
        if hasattr(c, "command") and not physical:
            requester_positions = [p for name, p in placements if name == "requester-chest"]
            networks = live_base.logistic_network_ids(c, surface, requester_positions)
            uncovered = [p for p in requester_positions if networks.get(p) is None]
            if uncovered:
                raise WorkStateSignal(
                    "Owned lab requesters are waiting for logistic coverage",
                    code="research_lab_logistic_coverage_wait", state="coverage_wait",
                    classification="intended_difficulty", details={**scope, "pending": uncovered},
                )
        packet.pop("coverage_target", None)
        packet["complete"] = True
        save()
    result = {"ok": True, "code": "research_labs_submitted", "target_count": count,
              "committed": sum(p["count"] for p in owned)}
    if physical:
        result.update(baseline_labs=record["baseline_labs"], feed_mode="belt")
        if grid:
            result.update(grid=grid, packs=sorted(owned[0]["sources"]) if owned else [], transport=transport)
        if not owned:
            result.update(ok=False, code="research_lab_unowned")
        elif result["committed"] < owned_target or any(packs.keys() - p["sources"].keys() for p in owned):
            result.update(ok=False, code="research_lab_feed_pending")
    return result


def scale_production(session, *, item: str, machines: int, stock_target: int) -> object:
    """Request explicit capacity from the shared line operation, bypassing its output cache."""
    from orchestrator import autonomous_builder as ab
    if type(machines) is not int or not 1 <= machines <= 256 or type(stock_target) is not int or stock_target < 1:
        raise ValueError("invalid selected capacity")
    if item not in ab.LINE_RECIPES:
        raise ValueError("recipe is not supported by shared production tooling")
    # A cached producing endpoint proves output, not the newly selected machine count.
    ab.MANAGED_INTERMEDIATE_SOURCES.pop(item, None)
    return ab.ensure_produced(session.client, session.bridge, "nauvis", "player", item,
                             session.reference_point, session.emit, upgrade_bootstrap=False,
                             stock_target=stock_target, minimum_machines=machines, allow_promotion=True,
                             storage_limit=stock_target)
