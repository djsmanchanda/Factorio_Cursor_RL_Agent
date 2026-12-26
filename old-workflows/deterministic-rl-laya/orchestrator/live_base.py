# Path: orchestrator/live_base.py
# Purpose: Observe a real, arbitrary Factorio base (surface/force) over RCON -- what's already built and working, what raw resources are nearby, what's blocking a spot, and where there's clear space to build.

from __future__ import annotations

import hashlib
import json
import logging
import math
import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Protocol

from orchestrator import operation_facts, resource_patches
from planners.infrastructure_geometry import native_construction_position
from planners.transport_occupancy import Occupant, OccupantIdentity, RouteOccupancy
from planners.recipe_data import DRILL_MINING_AREAS, drill_mining_reach
from tools.rcon_client import RconClient

Point = tuple[float, float]
ASSEMBLER_TIERS = (
    "assembling-machine-1", "assembling-machine-2", "assembling-machine-3",
)

# Entities safe to auto-clear when they block a planned placement: incidental
# map clutter a player would just chop/mine through without a second thought.
# Never includes anything a force actually built -- those get routed around,
# not bulldozed (see autonomous_builder.py's obstruction handling).
_SAFE_TO_CLEAR_TYPES = {"tree", "simple-entity"}


# Raw-Lua RCON gateway. Bulk exports and authorized mutations live in the
# versioned mod (factorio_mod/); deploy-free read probes and test-world clock
# control stay raw Lua, but every one is sent through these helpers so the
# console prefix is added in exactly one place (tests/test_source_boundaries.py).
SILENT_COMMAND_PREFIX = "/sc "
_LOG = logging.getLogger(__name__)


class CommandClient(Protocol):
    """Anything that sends one console command and returns the printed reply."""

    def command(self, text: str) -> str: ...


def silent_command(lua: str) -> str:
    """Console text that runs one bare Lua chunk silently over RCON."""
    if not isinstance(lua, str) or not lua.strip():
        raise ValueError("silent command needs a non-empty Lua chunk")
    if lua.lstrip().startswith("/"):
        raise ValueError("pass a bare Lua chunk; the gateway adds the console prefix")
    _LOG.debug("rcon silent command (%d chars): %.80s", len(lua), lua)
    return SILENT_COMMAND_PREFIX + lua


def run_silent_command(client: CommandClient, lua: str) -> str:
    """Run one bare Lua chunk and return the reply exactly as the client gave it."""
    return client.command(silent_command(lua))


def _sc(client: CommandClient, lua: str) -> str:
    return run_silent_command(client, lua).strip()


_LUA_NAMED_ESCAPES = {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\r": "\\r", "\t": "\\t"}


def lua_string(value: str) -> str:
    """A double-quoted Lua 5.2 literal: UTF-8 passes through; quotes, backslashes and control bytes are escaped.

    JSON is not Lua: ``json.dumps`` emits ``\\u00fc``, which Factorio's Lua rejects.
    """
    return '"' + "".join(_LUA_NAMED_ESCAPES.get(c) or (f"\\{ord(c):03d}" if ord(c) < 0x20 or ord(c) == 0x7F else c)
                         for c in value) + '"'


def game_tick(client: RconClient) -> int:
    """Current simulation time for deterministic scheduling and task aging."""
    return int(_sc(client, "rcon.print(game.tick)"))


def _diagnostic_json(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate diagnostic field")
            result[key] = value
        return result
    def invalid_constant(value):
        raise ValueError("nonfinite diagnostic field")
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid_constant)


def _validate_query_scope(value, surface, force):
    if (not isinstance(value, dict) or type(value.get("tick")) is not int or value["tick"] < 0
            or value.get("surface") != surface or value.get("force") != force
            or any(type(value.get(key)) is not int or value[key] < 1 for key in ("surface_index", "force_index"))):
        raise ValueError("invalid native scope/tick")


def _line_query_correlation(raw, surface, force):
    try:
        if "|@" not in raw:
            raise ValueError("native scope/tick suffix missing")
        metadata = _diagnostic_json(raw.split("|@", 1)[1])
        _validate_query_scope(metadata, surface, force)
        if set(metadata) != {"tick", "surface", "surface_index", "force", "force_index"}:
            raise ValueError("unexpected native correlation fields")
        return {"state": "validated", **metadata}
    except (ValueError, TypeError) as error:
        return {"state": "unknown", "reason": str(error)}


@dataclass(frozen=True)
class LineState:
    recipe: str
    machine_count: int
    working_count: int
    output_position: Point | None
    machine_positions: tuple[Point, ...] = ()
    produced_count: int = 0
    live_machine_count: int | None = None
    output_blocked_ready_count: int = 0
    working_machine_counts: Mapping[str, int] | None = None
    working_crafting_speed: float | None = None


@dataclass(frozen=True)
class DirectPlateStarter:
    """Identity needed to service and later retire one direct starter."""

    drill_position: Point
    output_direction: str
    pole_side: int
    additional_drill_positions: tuple[Point, ...] = ()


@dataclass(frozen=True)
class GhostRemovalResult:
    """Whether an exact force-owned entity ghost existed and was cleared."""

    found: bool
    cleared: bool


def find_line(
    client: RconClient, surface: str, force: str, recipe: str, machine: str,
    *, exact_machine: bool = False, exclude_upgrade_ordered: bool = False,
    include_ghosts: bool = True,
    exclude_positions: frozenset[Point] = frozenset(),
) -> LineState | None:
    """Every compatible machine with `recipe` set, anywhere on the base.

    An assembler-tier request spans all three native tiers so an in-place bot
    upgrade never makes a configured row disappear from controller telemetry.
    Non-assemblers remain exact; callers may request an exact assembler tier
    for upgrade inventory with ``exact_machine=True``.

    A recipe counts as "already produced" only when at least one such machine
    exists AND is not sitting idle for a structural reason (no_power,
    no_ingredients, item_ingredient_shortage, etc. all count as "exists but
    not yet verified working" -- callers decide what to do with a struggling
    line; this just reports what's there).

    Ghosts count toward ``machine_count`` by default to track pending work, but
    anchor protection must pass ``include_ghosts=False``: an unbuilt ghost is
    not a producer that remains after borrowing the only real machine.

    ``working_count`` keeps its instantaneous meaning. ``live_machine_count``
    excludes ghosts; ``output_blocked_ready_count`` counts only live, active,
    powered machines with a full output and solid inputs for their next craft.
    These are capacity facts, not measured delivery or production rates.
    Working counts by prototype and summed effective crafting speed describe
    observed consumers; a tier-spanning count must not inherit one planned tier.
    Missing speed readback stays unknown, including legacy survey payloads.
    """
    machine_names = (
        (machine,)
        if exact_machine or machine not in ASSEMBLER_TIERS
        else ASSEMBLER_TIERS
    )
    names = "{" + ",".join(f"'{name}'" for name in machine_names) + "}"
    ghost_scan = (
        "for _,g in pairs(s.find_entities_filtered{type='entity-ghost',force=f}) do "
        "for _,name in pairs(wanted) do if g.ghost_name==name then table.insert(machines,g) end end end;"
        if include_ghosts else ""
    )
    excluded = ""
    if exclude_positions:
        encoded = lua_string(json.dumps(sorted(exclude_positions), separators=(",", ":")))
        excluded = (
            "local excluded={};for _,p in ipairs(helpers.json_to_table(" + encoded + ")) do "
            "local xs=excluded[p[1]] or {};xs[p[2]]=true;excluded[p[1]]=xs end;"
        )
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local n=0;local w=0;local made=0;local live=0;local blocked=0;local pos={};"
        "local bytype={};local speed=0;local speedknown=true;"
        "local wanted=" + names + ";local machines={};"
        "for _,name in pairs(wanted) do for _,e in pairs(s.find_entities_filtered{name=name,force=f}) do "
        "machines[#machines+1]=e end end;"
        + ghost_scan + excluded +
        "for _,e in pairs(machines) do "
        "local ok,r=pcall(function() return e.get_recipe() end);"
        "if ok and r and r.name=='" + recipe + "' and ("
        + ("e.type=='entity-ghost' or not e.to_be_upgraded()" if exclude_upgrade_ordered else "true")
        + ")" + (" and not (excluded[e.position.x] or {})[e.position.y]" if excluded else "") + " then n=n+1;"
        "if e.type~='entity-ghost' and e.status==defines.entity_status.working then "
        "w=w+1;bytype[e.name]=(bytype[e.name] or 0)+1;"
        "local oks,v=pcall(function() return e.crafting_speed end);"
        "if oks and type(v)=='number' and v>=0 and v<math.huge then speed=speed+v "
        "else speedknown=false end end;"
        "if e.type~='entity-ghost' then live=live+1;"
        "if e.status==defines.entity_status.full_output and e.active and e.energy>0 then "
        "local inv=e.get_inventory(defines.inventory.crafter_input);local ready=true;"
        "for _,part in pairs(r.ingredients) do "
        "if part.type~='item' or not inv or inv.get_item_count(part.name)<part.amount then "
        "ready=false;break end end;"
        "if ready then blocked=blocked+1 end end end;"
        "local okp,p=pcall(function() return e.products_finished end);"
        "if okp and type(p)=='number' then made=made+p end;"
        "pos[#pos+1]=e.position.x..':'..e.position.y end end;"
        "local tiers={};for name,count in pairs(bytype) do tiers[#tiers+1]=name..':'..count end;"
        "table.sort(tiers);"
        "rcon.print(n..' '..w..' '..table.concat(pos,',')..' '..made..'|'..live..'|'..blocked"
        "..'|'..table.concat(tiers,',')..'|'..(speedknown and tostring(speed) or '?')"
    )
    if operation_facts.enabled():
        lua += (
            "..'|@'..helpers.table_to_json({tick=game.tick,surface=s.name,"
            "surface_index=s.index,force=f.name,force_index=f.index})"
        )
    lua += ")"
    request = {"surface": surface, "force": force, "recipe": recipe, "machine": machine,
               "exact_machine": exact_machine, "exclude_upgrade_ordered": exclude_upgrade_ordered,
               "include_ghosts": include_ghosts}
    if exclude_positions:
        request["exclude_positions"] = sorted(exclude_positions)
    for attempt in (1, 2):
        try:
            raw = _sc(client, lua)
        except Exception as error:
            operation_facts.record("line_query_error", query=lua, request=request,
                                   error=f"{type(error).__name__}: {error}")
            raise
        if raw:
            break
        # Only the read is safe to repeat. Keep the empty reply as an error so
        # production capability can correlate with the successful reply alone.
        operation_facts.record("line_query_error", query=lua, raw_reply=raw, request=request,
                               error="empty reply")
        if attempt == 1:
            _LOG.warning("Empty reply in line survey for %r on %s/%s. Retrying once", recipe, surface, force)
    else:
        raise TelemetryError(f"empty reply in line survey for {recipe!r} on {surface}/{force}")
    # Retain the native reply before parsing, including nonempty malformed replies.
    if operation_facts.enabled():
        operation_facts.record("line_query", query=lua, raw_reply=raw, request=request,
                               query_id=uuid.uuid4().hex,
                               correlation=_line_query_correlation(raw, surface, force))
    observation, *capacity = raw.split('|@', 1)[0].split('|')
    tokens = observation.split()
    count = int(tokens[0])
    if count == 0:
        return None
    working = int(tokens[1])
    produced_count = int(tokens[3]) if len(tokens) > 3 else 0
    position_payload = (
        " ".join(tokens[2:-1]) if len(tokens) > 3 else
        (tokens[2] if len(tokens) > 2 else "")
    )
    machines = tuple(
        (float(pair.split(":")[0]), float(pair.split(":")[1]))
        for pair in position_payload.split(",") if pair and ":" in pair
    )
    working_machine_counts = None
    working_crafting_speed = None
    if len(capacity) >= 4:
        try:
            pairs = [part.split(':') for part in capacity[2].split(',') if part]
            counts = {name: int(value) for name, value in pairs}
            if (len(counts) != len(pairs) or sum(counts.values()) != working
                    or any(name not in machine_names or value <= 0 for name, value in counts.items())):
                raise ValueError('inconsistent working-machine counts')
            working_machine_counts = counts
            speed = float(capacity[3])
            if math.isfinite(speed) and speed >= 0:
                working_crafting_speed = speed
        except (ValueError, TypeError):
            pass
    return LineState(
        recipe=recipe, machine_count=count, working_count=working,
        output_position=machines[-1] if machines else None,
        machine_positions=machines,
        produced_count=produced_count,
        live_machine_count=int(capacity[0]) if capacity else None,
        output_blocked_ready_count=int(capacity[1]) if capacity else 0,
        working_machine_counts=working_machine_counts,
        working_crafting_speed=working_crafting_speed,
    )


_DEFAULT_FIND_LINE = find_line


def working_recipe_speeds(client: RconClient, surface: str, force: str,
                          requests: Mapping[str, str]) -> dict[str, float] | None:
    """One native observation of effective crafting speed per requested recipe.

    Match find_line's tier compatibility and working status, but do not enumerate
    ghosts, read output inventories, or retain a cache across world mutations.
    """
    if not requests:
        return {}
    tiers = set(ASSEMBLER_TIERS)
    names = sorted(set(requests.values()) | (tiers if tiers.intersection(requests.values()) else set()))
    payload = json.dumps({"machines": names, "tiers": list(ASSEMBLER_TIERS),
                          "recipes": list(requests.items())}, separators=(",", ":"))
    lua = (
        f"local s=game.surfaces[{lua_string(surface)}];local f=game.forces[{lua_string(force)}];"
        f"local req=helpers.json_to_table({lua_string(payload)});"
        "local tier,idx,out={},{},{};for _,name in ipairs(req.tiers) do tier[name]=true end;"
        "for i,pair in ipairs(req.recipes) do idx[pair[1]]=i;out[i]=0 end;"
        "for _,e in pairs(s.find_entities_filtered{name=req.machines,force=f}) do "
        "if e.status==defines.entity_status.working then "
        "local ok,r=pcall(function() return e.get_recipe() end);local i=ok and r and idx[r.name];"
        "if i then local want=req.recipes[i][2];if e.name==want or (tier[e.name] and tier[want]) then "
        "local known,v=pcall(function() return e.crafting_speed end);"
        "if not known or type(v)~='number' or not (v>=0 and v<math.huge) then rcon.print('?');return end;"
        "out[i]=out[i]+v end end end end;rcon.print(table.concat(out,','))"
    )
    raw = _sc(client, lua)
    operation_facts.record("working_recipe_speeds", query=lua, raw_reply=raw, request=dict(requests))
    try:
        values = [float(value) for value in raw.split(",")]
    except ValueError:
        return None
    if len(values) != len(requests) or not all(math.isfinite(v) and v >= 0 for v in values):
        return None
    return dict(zip(requests, values))


def find_assembler_lines(
    client: RconClient, surface: str, force: str,
) -> dict[str, tuple[Point, ...]]:
    """Return every live (non-ghost) assembler position grouped by active recipe in one RCON call.

    Replaces O(|recipes| * |tiers|) repeated ``find_line`` scans in the mall
    borrow allocator (live s95034: 15-24s per loan start, 25% of wall time).
    """
    names = "{" + ",".join(f"'{name}'" for name in ASSEMBLER_TIERS) + "}"
    lua = (
        "local s=game.surfaces[" + json.dumps(surface) + "];"
        "local f=game.forces[" + json.dumps(force) + "];"
        "local out={};"
        "for _,name in pairs(" + names + ") do "
        "for _,e in pairs(s.find_entities_filtered{name=name,force=f}) do "
        "local ok,r=pcall(function() return e.get_recipe() end);"
        "if ok and r then out[#out+1]=r.name..'='..e.position.x..':'..e.position.y end "
        "end end;"
        "rcon.print(table.concat(out,','))"
    )
    raw = _sc(client, lua)
    by_recipe: dict[str, list[Point]] = {}
    for entry in raw.split(","):
        if "=" not in entry or ":" not in entry:
            continue
        recipe_name, coords = entry.split("=", 1)
        x_str, y_str = coords.split(":", 1)
        try:
            by_recipe.setdefault(recipe_name, []).append((float(x_str), float(y_str)))
        except ValueError:
            continue
    return {name: tuple(positions) for name, positions in by_recipe.items()}


def plan_entity_health(client: RconClient, surface: str, force: str, plan: dict) -> dict:
    """One read-only, tick-bound survey of exact planned identities, not ownership proof.

    The caller supplies its owned plan. Missing/replaced entities and unsupported
    fields remain explicit. The native mining area is surveyed completely; this
    is not the saved world's sparse patch sample or a new siting decision.
    """
    targets = [
        {"name": action["entity"], "position": action["position"]}
        for phase in plan["phases"] for action in phase["actions"]
        if action.get("action_type") in {"place_entity", "place_ghost", "configure_entity"}
    ]
    if not targets or len(targets) > 64:
        raise ValueError("plan health requires 1..64 exact targets")
    lua = (
        "local s=game.surfaces[" + json.dumps(surface) + "];local f=game.forces["
        + json.dumps(force) + "];local targets=helpers.json_to_table("
        + json.dumps(json.dumps(targets)) + ");local rows={};"
        "local names={};for name,id in pairs(defines.entity_status) do names[id]=name end;"
        "for _,target in ipairs(targets) do local row={expected=target,found=false,errors={}};"
        "local e=s.find_entities_filtered{name=target.name,position=target.position,radius=0.01,force=f}[1];"
        "if e and e.position.x==target.position.x and e.position.y==target.position.y then "
        "row.found=true;row.unit=e.unit_number;row.name=e.name;row.type=e.type;row.position=e.position;row.reads={};"
        "row.status=names[e.status] or 'unknown';row.direction=e.direction;"
        "local function read(key,fn) local ok,value=pcall(fn);"
        "if ok and value~=nil then row[key]=value;row.reads[key]='value' "
        "elseif ok then row.reads[key]='absent' "
        "else row.reads[key]='error';row.errors[key]=tostring(value) end end;"
        "read('deconstructing',function() return e.to_be_deconstructed() end);"
        "read('energy',function() return e.energy end);read('active',function() return e.active end);"
        "read('recipe',function() local r=e.get_recipe();return r and r.name end);"
        "read('lifetime_crafts',function() return e.products_finished end);"
        "read('electric_network_id',function() return e.electric_network_id end);"
        "if e.type=='furnace' or e.type=='assembling-machine' then "
        "read('input',function() local inv=e.get_inventory(defines.inventory.crafter_input);"
        "return inv and inv.get_contents() end);"
        "read('output',function() local inv=e.get_inventory(defines.inventory.crafter_output);"
        "return inv and inv.get_contents() end);end;"
        "if e.type=='container' or e.type=='logistic-container' then "
        "read('contents',function() local inv=e.get_inventory(defines.inventory.chest);"
        "return inv and inv.get_contents() end);"
        "read('inventory_bar',function() local inv=e.get_inventory(defines.inventory.chest);"
        "return inv and inv.supports_bar() and inv.get_bar() or nil end);"
        "read('inventory_slots',function() local inv=e.get_inventory(defines.inventory.chest);"
        "return inv and #inv end);end;"
        "if e.type=='inserter' then "
        "read('hand',function() local h=e.held_stack;"
        "return h.valid_for_read and {name=h.name,count=h.count} or {count=0} end);"
        "read('pickup_position',function() return e.pickup_position end);"
        "read('drop_position',function() return e.drop_position end);end;"
        "if e.type=='mining-drill' then "
        "read('mining_area',function() return e.mining_area end);"
        "read('mining_target',function() local r=e.mining_target;"
        "return r and {name=r.name,position=r.position,amount=r.amount} end);"
        "read('resources_in_mining_area',function() local resources={};"
        "local area=e.mining_area;if not area then error('mining area unavailable') end;"
        "for _,r in pairs(s.find_entities_filtered{type='resource',area=area}) do "
        "resources[#resources+1]={name=r.name,position=r.position,amount=r.amount} end;"
        "return resources end);read('drop_position',function() return e.drop_position end);end;"
        "if e.type=='transport-belt' then read('belt_contents',function() local items={};"
        "for i=1,2 do for _,stack in pairs(e.get_transport_line(i).get_contents()) do "
        "items[#items+1]={name=stack.name,count=stack.count} end end;return items end);end;"
        "else row.errors.entity='missing exact live identity' end;rows[#rows+1]=row end;"
        "rcon.print(helpers.table_to_json({tick=game.tick,surface=s.name,surface_index=s.index,"
        "force=f.name,force_index=f.index,entities=rows}))"
    )
    raw = _sc(client, lua)
    operation_facts.record("plan_health_query", query=lua, raw_reply=raw)
    result = _diagnostic_json(raw)
    _validate_query_scope(result, surface, force)
    if not isinstance(result.get("entities"), list) or len(result["entities"]) != len(targets):
        raise ValueError("invalid plan health reply")
    for row, target in zip(result["entities"], targets, strict=True):
        if (not isinstance(row, dict) or row.get("expected") != target or type(row.get("found")) is not bool
                or not isinstance(row.get("errors"), dict)
                or (row["found"] and (row.get("name") != target["name"]
                    or row.get("position") != target["position"] or not isinstance(row.get("status"), str)))):
            raise ValueError("invalid plan health identity")
        if row["found"]:
            required = {"energy", "active", "recipe", "lifetime_crafts", "electric_network_id"}
            required.update({
                "furnace": ("input", "output"), "assembling-machine": ("input", "output"),
                "container": ("contents",), "logistic-container": ("contents",),
                "inserter": ("hand", "pickup_position", "drop_position"),
                "mining-drill": ("mining_area", "mining_target", "resources_in_mining_area", "drop_position"),
                "transport-belt": ("belt_contents",),
            }.get(row.get("type"), ()))
            reads = row.get("reads")
            if not isinstance(row.get("type"), str) or not isinstance(reads, dict) or not required <= reads.keys():
                raise ValueError("missing plan health read states")
            for key, state in reads.items():
                if (state not in ("value", "absent", "error")
                        or (state == "value" and (key not in row or row[key] is None or key in row["errors"]))
                        or (state == "absent" and (key in row or key in row["errors"]))
                        or (state == "error" and (key in row or not isinstance(row["errors"].get(key), str)))):
                    raise ValueError("inconsistent plan health read state")
    return result


def find_idle_machine_row(
    client: RconClient, surface: str, force: str, recipe: str, machine: str,
    near: Point, *, radius: float = 24.0,
) -> LineState | None:
    """Find unset machines near a known refinery origin for recovery.

    Furnaces infer their recipe from the inserted ore, so an unpowered or
    starved plate row has no recipe and is invisible to `find_line`. This
    narrow structural survey is only used by plate-recovery code; callers must
    validate the returned row's belts, output, and contiguity before reusing it.
    """
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local out={};local area={{" + str(near[0] - radius) + "," + str(near[1] - radius) + "},{"
        + str(near[0] + radius) + "," + str(near[1] + radius) + "}};"
        "local machines=s.find_entities_filtered{name='" + machine + "',force=f,area=area};"
        "for _,g in pairs(s.find_entities_filtered{type='entity-ghost',ghost_name='" + machine + "',force=f,area=area}) do "
        "table.insert(machines,g) end;"
        "for _,e in pairs(machines) do "
        "local ok,r=pcall(function() return e.get_recipe() end);"
        "if ok and not r then out[#out+1]=e.position.x..':'..e.position.y end end;"
        "rcon.print(table.concat(out,','))"
    )
    raw = _sc(client, lua)
    positions = tuple(
        sorted(
            (float(pair.split(":")[0]), float(pair.split(":")[1]))
            for pair in raw.split(",") if pair
        )
    )
    if not positions:
        return None
    return LineState(
        recipe=recipe, machine_count=len(positions), working_count=0,
        output_position=positions[-1], machine_positions=positions,
    )


def nearest_resource(
    client: RconClient, surface: str, resource: str, near: Point, *, search_radius: float = 400.0,
) -> tuple[Point, Point, Point] | None:
    """Nearest tile of `resource` to `near`, plus the bounding box of the
    contiguous patch it belongs to. Returns (nearest_tile, bbox_min, bbox_max),
    or None if nothing of that resource exists within `search_radius`."""
    min_x, min_y = near[0] - search_radius, near[1] - search_radius
    max_x, max_y = near[0] + search_radius, near[1] + search_radius
    lua = (
        "local s=game.surfaces['" + surface + "'];local nx,ny=" + str(near[0]) + "," + str(near[1]) + ";"
        "local best=nil;local bd=1e18;"
        "for _,e in pairs(s.find_entities_filtered{name='" + resource + "',"
        "area={{" + str(min_x) + "," + str(min_y) + "},{" + str(max_x) + "," + str(max_y) + "}}}) do "
        "local d=(e.position.x-nx)^2+(e.position.y-ny)^2;if d<bd then bd=d;best=e.position end end;"
        "if not best then rcon.print('NONE') return end;"
        "local patch=s.find_entities_filtered{name='" + resource + "',"
        "area={{best.x-40,best.y-40},{best.x+40,best.y+40}}};"
        "local minx,miny,maxx,maxy=best.x,best.y,best.x,best.y;"
        "for _,e in pairs(patch) do minx=math.min(minx,e.position.x);miny=math.min(miny,e.position.y);"
        "maxx=math.max(maxx,e.position.x);maxy=math.max(maxy,e.position.y) end;"
        "rcon.print(best.x..' '..best.y..' '..minx..' '..miny..' '..maxx..' '..maxy)"
    )
    raw = _sc(client, lua)
    if raw == "NONE":
        return None
    x, y, minx, miny, maxx, maxy = (float(part) for part in raw.split())
    return (x, y), (minx, miny), (maxx, maxy)


def direct_plate_starter(
    client: RconClient, surface: str, force: str, recipe: str, ore: str,
    near: Point,
) -> DirectPlateStarter | None:
    """Recognize the exact drill -> furnace -> provider starter stack."""
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local f=game.forces['" + force + "'];"
        "local nx,ny=" + str(near[0]) + "," + str(near[1]) + ";"
        "local function named(p,name) "
        "for _,e in pairs(s.find_entities_filtered{position=p,radius=0.4,force=f}) do "
        "if e.name==name or (e.type=='entity-ghost' and e.ghost_name==name) then "
        "return e end end return nil end;"
        "local function furnace_ok(p) local e=named(p,'electric-furnace');"
        "if not e then return false end;if e.type=='entity-ghost' then return true end;"
        "local ok,r=pcall(function() return e.get_recipe() end);"
        "return ok and (not r or r.name=='" + recipe + "') end;"
        "local dirs={{'north',0,-1,defines.direction.north},"
        "{'east',1,0,defines.direction.east},{'south',0,1,defines.direction.south},"
        "{'west',-1,0,defines.direction.west}};"
        "local two=" + ("true" if recipe in {"iron-plate", "stone-brick"} else "false") + ";"
        "local dual=" + ("true" if recipe == "iron-plate" else "false") + ";"
        "local drills=s.find_entities_filtered{name='electric-mining-drill',force=f};"
        "for _,g in pairs(s.find_entities_filtered{type='entity-ghost',force=f}) do "
        "if g.ghost_name=='electric-mining-drill' then drills[#drills+1]=g end end;"
        "local found={};for _,d in pairs(drills) do "
        "local mined=false;for _,r in pairs(s.find_entities_filtered{type='resource',"
        "area={{d.position.x-2.5,d.position.y-2.5},{d.position.x+2.5,d.position.y+2.5}}}) do "
        "if r.name=='" + ore + "' then mined=true end end;"
        "if mined then for _,v in pairs(dirs) do if d.direction==v[4] then "
        "local dx,dy=v[2],v[3];local fp={d.position.x+3*dx,d.position.y+3*dy};"
        "local ip={d.position.x+5*dx,d.position.y+5*dy};"
        "local cp={d.position.x+6*dx,d.position.y+6*dy};"
        "if furnace_ok(fp) and named(ip,'inserter') "
        "and named(cp,'passive-provider-chest') then "
        "local side=0;for _,ps in pairs({-1,1}) do "
        "local px,py=dy*ps,-dx*ps;"
        "if named({d.position.x+2*dx+2*px,d.position.y+2*dy+2*py},"
        "'medium-electric-pole') then side=ps end end;"
        "local extra=true;local sx,sy=0,0;if two then "
        "if side==0 then extra=false else local px,py=dy*side,-dx*side;"
        "local sd=dual and ((dx==0 and (dy>0 and defines.direction.north or defines.direction.south)) "
        "or (dx>0 and defines.direction.west or defines.direction.east)) "
        "or (px==0 and (py<0 and defines.direction.north or defines.direction.south) "
        "or (px>0 and defines.direction.east or defines.direction.west));"
        "if dual then sx,sy=cp[1]+6*dx,cp[2]+6*dy;"
        "local sf={cp[1]+3*dx,cp[2]+3*dy};local si={cp[1]+dx,cp[2]+dy};"
        "local spp={sx+2*px+2*py*side,sy+2*py-2*px*side};"
        "local sdri=named({sx,sy},'electric-mining-drill');"
        "extra=sdri and sdri.direction==sd and furnace_ok(sf) and "
        "named(si,'inserter') and named(spp,'medium-electric-pole')~=nil;"
        "else sx,sy=fp[1]-3*px,fp[2]-3*py;"
        "local sdri=named({sx,sy},'electric-mining-drill');"
        "extra=sdri and sdri.direction==sd and named({fp[1]-4*px+3*dx,"
        "fp[2]-4*py+3*dy},'medium-electric-pole')~=nil end;"
        "if extra then local has=false;for _,r in pairs(s.find_entities_filtered{"
        "type='resource',area={{sx-2.5,sy-2.5},{sx+2.5,sy+2.5}}}) do "
        "if r.name=='" + ore + "' then has=true else extra=false end end;"
        "extra=extra and has end end end;"
        "if extra then local dist=(d.position.x-nx)^2+(d.position.y-ny)^2;"
        "found[#found+1]={dist,d.position.x,d.position.y,v[1],side,sx,sy} end "
        "end end end end end;"
        "table.sort(found,function(a,b) return a[1]<b[1] end);"
        "if #found==0 then rcon.print('NONE') else local z=found[1];"
        "if two then rcon.print(z[2]..' '..z[3]..' '..z[4]..' '..z[5]..' '..z[6]..' '..z[7]) "
        "else rcon.print(z[2]..' '..z[3]..' '..z[4]..' '..z[5]) end end"
    )
    raw = _sc(client, lua)
    if raw == "NONE":
        return None
    fields = raw.split()
    if len(fields) not in {4, 6}:
        raise TelemetryError(f"malformed direct plate starter survey: {raw!r}")
    x, y, direction, pole_side, *additional = fields
    return DirectPlateStarter(
        (float(x), float(y)), direction, int(pole_side) or 1,
        tuple((float(additional[index]), float(additional[index + 1]))
              for index in range(0, len(additional), 2)),
    )


def direct_plate_starter_sites(
    client: RconClient, surface: str, force: str, ore: str, near: Point,
    *, search_radius: float = 400.0, limit: int = 4,
) -> tuple[DirectPlateStarter, ...]:
    """Nearest legal direct starter sites, including either pole side.

    Stone-brick requires two drill footprints; metal plates require one. Small
    patches are intentionally eligible. This is a temporary producer, not a
    claim on the later managed mining district. ``limit`` bounds how many
    passing sites are returned (nearest first); the survey cost of collecting
    a few is one short Lua scan.
    """
    limit = max(1, int(limit))
    min_x, min_y = near[0] - search_radius, near[1] - search_radius
    max_x, max_y = near[0] + search_radius, near[1] + search_radius
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local f=game.forces['" + force + "'];"
        "local nx,ny=" + str(near[0]) + "," + str(near[1]) + ";"
        "local out={};"
        "local rs=s.find_entities_filtered{name='" + ore + "',type='resource',"
        "area={{" + str(min_x) + "," + str(min_y) + "},{" + str(max_x) + "," + str(max_y) + "}}};"
        "table.sort(rs,function(a,b) local ad=(a.position.x-nx)^2+(a.position.y-ny)^2;"
        "local bd=(b.position.x-nx)^2+(b.position.y-ny)^2;return ad<bd end);"
        "local dirs={{'north',0,-1,defines.direction.north},"
        "{'east',1,0,defines.direction.east},{'south',0,1,defines.direction.south},"
        "{'west',-1,0,defines.direction.west}};"
        "local two=" + ("true" if ore in {"iron-ore", "stone"} else "false") + ";"
        "local dual=" + ("true" if ore == "iron-ore" else "false") + ";"
        "local limit=" + str(limit) + ";"
        "local function empty(p,r) local x,y=p.x or p[1],p.y or p[2];"
        "for _,e in pairs(s.find_entities_filtered{"
        "area={{x-r,y-r},{x+r,y+r}}}) do "
        "if e.type~='resource' then return false end end return true end;"
        "local function can(name,p,d,r) return empty(p,r) and s.can_place_entity{"
        "name=name,position=p,direction=d or defines.direction.north,force=f,"
        "build_check_type=defines.build_check_type.manual} end;"
        "local function mines_only(p) local found=false;"
        "for _,r in pairs(s.find_entities_filtered{type='resource',"
        "area={{p[1]-2.5,p[2]-2.5},{p[1]+2.5,p[2]+2.5}}}) do "
        "if r.name=='" + ore + "' then found=true else return false end end;return found end;"
        "local done=false;"
        "local function record(p)"
        " for _,v in pairs(dirs) do local dx,dy=v[2],v[3];"
        "local fp={p.x+3*dx,p.y+3*dy};local ip={p.x+5*dx,p.y+5*dy};"
        "local cp={p.x+6*dx,p.y+6*dy};"
        "if can('electric-mining-drill',p,v[4],1.4) "
        "and can('electric-furnace',fp,nil,1.4) "
        "and can('inserter',ip,nil,0.4) "
        "and can('passive-provider-chest',cp,nil,0.4) then "
        "for _,side in pairs({1,-1}) do local px,py=dy*side,-dx*side;"
        "local pp={p.x+2*dx+2*px,p.y+2*dy+2*py};"
        "local sd=dual and ((dx==0 and (dy>0 and defines.direction.north or defines.direction.south)) "
        "or (dx>0 and defines.direction.west or defines.direction.east)) "
        "or (px==0 and (py<0 and defines.direction.north or defines.direction.south) "
        "or (px>0 and defines.direction.east or defines.direction.west));"
        "local sp=dual and {cp[1]+6*dx,cp[2]+6*dy} or {fp[1]-3*px,fp[2]-3*py};"
        "local extra=not two or (mines_only(sp) and can('electric-mining-drill',sp,sd,1.4) "
        "and (not dual or (can('electric-furnace',{cp[1]+3*dx,cp[2]+3*dy},nil,1.4) "
        "and can('inserter',{cp[1]+dx,cp[2]+dy},nil,0.4) "
        "and can('medium-electric-pole',{sp[1]+2*px+2*py*side,sp[2]+2*py-2*px*side},nil,0.4))) "
        "and (dual or can('medium-electric-pole',{fp[1]-4*px+3*dx,fp[2]-4*py+3*dy},nil,0.4)));"
        "if can('medium-electric-pole',pp,nil,0.4) and extra then "
        "if two then out[#out+1]=p.x..' '..p.y..' '..v[1]..' '..side..' '..sp[1]..' '..sp[2] "
        "else out[#out+1]=p.x..' '..p.y..' '..v[1]..' '..side end;"
        "if #out>=limit then done=true return true end end end end end;"
        "return done end;"
        "for i=1,math.min(#rs,512) do if #out>=limit then break end local p=rs[i].position;"
        "if mines_only({p.x,p.y}) then if record(p) then break end end end;"
        "rcon.print(#out>0 and table.concat(out,';') or 'NONE')"
    )
    raw = _sc(client, lua)
    if raw == "NONE":
        return ()
    sites: list[DirectPlateStarter] = []
    for record in raw.split(";"):
        fields = record.split()
        if len(fields) not in {4, 6}:
            raise TelemetryError(
                f"malformed direct plate starter site survey: {raw!r}"
            )
        x, y, direction, pole_side, *additional = fields
        sites.append(DirectPlateStarter(
            (float(x), float(y)), direction, int(pole_side),
            tuple((float(additional[index]), float(additional[index + 1]))
                  for index in range(0, len(additional), 2)),
        ))
    return tuple(sites)


def direct_plate_starter_site(
    client: RconClient, surface: str, force: str, ore: str, near: Point,
    *, search_radius: float = 400.0,
) -> DirectPlateStarter | None:
    """The nearest legal direct starter site, or ``None``.

    Stone-brick requires two drill footprints; metal plates require one. Small
    patches are intentionally eligible. This is a temporary producer, not a
    claim on the later managed mining district.
    """
    sites = direct_plate_starter_sites(
        client, surface, force, ore, near, search_radius=search_radius, limit=1,
    )
    return sites[0] if sites else None



def drill_siting_conflicts(
    client: RconClient, surface: str, resource: str, centres: list[Point],
    *, drill: str = "electric-mining-drill",
) -> list[tuple[Point, str]]:
    """Every planned centre that cannot cleanly mine `resource`, and why.

    Two separate faults, both fatal to a mine:

    * nothing to mine -- resource entities do not block construction, so a clear
      staging box alone cannot prove a drill has ore under it.
    * MIXED ore -- a drill reaches beyond its own footprint (5x5 for the
      electric drill, 13x13 for the big one). Sited near where two patches
      touch, a drill standing entirely on iron still reaches the copper next to
      it, mines both, and jams its output with a second item that nothing
      downstream accepts.

    One query for every centre; an empty list means the whole row is safe.
    """
    if not centres:
        raise ValueError("at least one drill centre is required")
    reach = drill_mining_reach(drill)
    checks = ";".join(
        "do local t=#s.find_entities_filtered{name='" + resource + "',type='resource',"
        "area={{" + str(x - 1.5) + "," + str(y - 1.5) + "},{"
        + str(x + 1.5) + "," + str(y + 1.5) + "}}};"
        "local f='';for _,e in pairs(s.find_entities_filtered{type='resource',"
        "area={{" + str(x - reach) + "," + str(y - reach) + "},{"
        + str(x + reach) + "," + str(y + reach) + "}}}) do "
        "if e.name~='" + resource + "' then f=e.name end end;"
        "out[#out+1]=t..','..f end"
        for x, y in centres
    )
    lua = (
        "local s=game.surfaces['" + surface + "'];local out={};" + checks
        + ";rcon.print(table.concat(out,';')..';end')"
    )
    replies = _sc(client, lua).split(";")
    if len(replies) != len(centres) + 1 or replies[-1] != "end":
        raise TelemetryError("Incomplete drill siting survey")
    conflicts: list[tuple[Point, str]] = []
    for centre, reply in zip(centres, replies[:-1], strict=True):
        target, sep, foreign = reply.partition(",")
        if not sep or not target.isascii() or not target.isdecimal():
            raise TelemetryError("Invalid drill siting survey")
        if int(target) == 0:
            conflicts.append((centre, f"no {resource} under the drill"))
        elif foreign:
            conflicts.append((centre, (
                f"its {DRILL_MINING_AREAS[drill]}x{DRILL_MINING_AREAS[drill]} mining "
                f"area also reaches {foreign}, which would jam the output"
            )))
    return conflicts


def drill_footprints_have_resource(
    client: RconClient, surface: str, resource: str, centres: list[Point],
    *, drill: str = "electric-mining-drill",
) -> bool:
    """True only when every drill mines `resource` AND nothing else.

    Kept as the boolean gate every siting search already calls, so the
    mixed-ore rule cannot be forgotten by a future caller: see
    drill_siting_conflicts for the faults it rejects.
    """
    return not drill_siting_conflicts(
        client, surface, resource, centres, drill=drill,
    )


def blocked_collector_belt_tiles(
    client: RconClient, surface: str, force: str, positions: Sequence[Point],
    *, belt_type: str, direction: str,
) -> frozenset[Point]:
    """Survey one straight collector, including exact reusable belts and ghosts."""
    if not positions:
        return frozenset()
    # The executor snaps 1x1 belts to the centre of their tile.
    points = ",".join(f"{{{math.floor(x) + 0.5},{math.floor(y) + 0.5}}}" for x, y in positions)
    lua = f"""
        local s=game.surfaces[{lua_string(surface)}]
        local f=game.forces[{lua_string(force)}]
        local d=defines.direction[{lua_string(direction)}]
        if not s or not f or not d then return end
        local belt={lua_string(belt_type)}
        local transient={{resource=true,character=true,["tile-ghost"]=true,
            ["construction-robot"]=true,["logistic-robot"]=true,["combat-robot"]=true}}
        local out={{}}
        for _,p in ipairs({{{points}}}) do
            local x,y=p[1],p[2]
            local reuse,blocked=false,false
            for _,e in pairs(s.find_entities_filtered{{
                area={{{{x-0.499,y-0.499}},{{x+0.499,y+0.499}}}}
            }}) do
                local ghost=e.type=="entity-ghost"
                local exact=e.position.x==x and e.position.y==y
                local name=ghost and e.ghost_name or e.name
                if exact and e.force==f and name==belt and e.direction==d then
                    reuse=true
                elseif ghost or (exact and not transient[e.type]) then
                    blocked=true
                    break
                end
            end
            if not blocked and not reuse then
                blocked=not s.can_place_entity{{name=belt,position=p,direction=d,force=f,
                    build_check_type=defines.build_check_type.manual or
                        defines.build_check_type.ghost_revive}}
            end
            out[#out+1]=blocked and "x" or "."
        end
        rcon.print(table.concat(out))
    """
    reply = _sc(client, lua)
    if len(reply) != len(positions) or set(reply) - {".", "x"}:
        raise TelemetryError("Incomplete collector belt footprint survey")
    return frozenset(position for position, mark in zip(positions, reply, strict=True) if mark == "x")


def area_clear(
    client: RconClient, surface: str, min_point: Point, max_point: Point, *,
    avoid_resources: bool = False, resource_clearance: float = 0.0,
) -> bool:
    """Whether a box is buildable, optionally with an ore-free apron."""
    if resource_clearance < 0:
        raise ValueError("resource_clearance cannot be negative")
    resource_min = (
        min_point[0] - resource_clearance, min_point[1] - resource_clearance,
    )
    resource_max = (
        max_point[0] + resource_clearance, max_point[1] + resource_clearance,
    )
    resource_scan = (
        "local resources=#s.find_entities_filtered{type='resource',area={{" +
        str(resource_min[0]) + "," + str(resource_min[1]) + "},{" +
        str(resource_max[0]) + "," + str(resource_max[1]) + "}}};"
        if avoid_resources else "local resources=0;"
    )
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local n=0;for _,e in pairs(s.find_entities_filtered{area={{" +
        str(min_point[0]) + "," + str(min_point[1]) + "},{" +
        str(max_point[0]) + "," + str(max_point[1]) +
        "}}}) do if e.type~='resource' then n=n+1 end end;" + resource_scan +
        "local bad_tiles=0;"
        "for x=" + str(math.floor(min_point[0])) + "," + str(math.ceil(max_point[0])) + " do "
        "for y=" + str(math.floor(min_point[1])) + "," + str(math.ceil(max_point[1])) + " do "
        "local t=s.get_tile(x,y);if not t.valid or t.name:find('water') then bad_tiles=bad_tiles+1 end end end;"
        "rcon.print(n..' '..bad_tiles..' '..resources)"
    )
    counts = (int(part) for part in _sc(client, lua).split())
    return all(count == 0 for count in counts)


def mining_site_geometry(
    client: RconClient, surface: str, minimum: tuple[int, int], maximum: tuple[int, int],
) -> str | None:
    """Snapshot the blockers, ore geometry and terrain used by the row probes."""
    min_x, min_y = minimum
    max_x, max_y = maximum
    # This read only saves work for local patches. Larger searches still use
    # their ordinary candidate budget.
    if (max_x - min_x + 1) * (max_y - min_y + 1) > 10_000:
        return None
    lua = (
        "local s=game.surfaces[" + lua_string(surface) + "];local out={};"
        f"local area={{{{{min_x},{min_y}}},{{{max_x},{max_y}}}}};"
        "for _,e in pairs(s.find_entities_filtered{area=area}) do "
        "if e.type~='character' and e.type~='logistic-robot' and e.type~='construction-robot' "
        "and e.type~='combat-robot' then "
        "local b=e.bounding_box;local kind=e.type=='resource' and e.name or '#';"
        "out[#out+1]=table.concat({kind,b.left_top.x,b.left_top.y,"
        "b.right_bottom.x,b.right_bottom.y},',') end end;"
        f"for x={min_x},{max_x} do for y={min_y},{max_y} do "
        "local t=s.get_tile(x,y);if not t.valid or t.name:find('water') then "
        "out[#out+1]=x..','..y end end end;"
        # Two rolling checksums preserve change detection for patches whose
        # compressed survey would exceed the single RCON response packet.
        "table.sort(out);local data=table.concat(out,';');local key=helpers.encode_string(data);"
        "if #key>3900 then local a,b=0,0;"
        "for i=1,#data do local c=string.byte(data,i);"
        "a=(a*131+c)%2147483647;b=(b*257+c)%2147483629 end;"
        "key=table.concat({'digest',#data,a,b},':') end;"
        "rcon.print('mine-site|'..key..'|end')"
    )
    result = _sc(client, lua)
    if result.startswith("mine-site|") and result.endswith("|end"):
        return result
    return None


def mining_site_reserves(
    client: CommandClient, surface: str, resource: str,
    candidates: Sequence[tuple[Point, int]], row_boxes: Sequence[tuple[Point, Point]],
    drill_centres: Sequence[Point], machine_count: int,
) -> list[int | None]:
    """Survey ordered rows in one tick, up to each site's unreserved width.

    Boxes and paired drill centres are offsets from the candidate origin.
    Every area uses Factorio's native entity search, and water includes both
    tile endpoints just as in area_clear. Reuse overlapping tile and drill
    reads within this command. A full reserve ends the search immediately.
    """
    def rows(records):
        return "{" + ",".join("{" + ",".join(map(str, row)) + "}" for row in records) + "}"

    maximum_reserve = len(row_boxes) - 1
    column_count = machine_count + maximum_reserve
    lua = f"""
        local s=game.surfaces[{lua_string(surface)}]
        local ore={lua_string(resource)}
        local reach={drill_mining_reach('electric-mining-drill')}
        local candidates={rows((*origin, cap) for origin, cap in candidates)}
        local boxes={rows((*lower, *upper) for lower, upper in row_boxes)}
        local drills={rows(drill_centres)}
        local function memoize(check)
            local cache={{}}
            return function(x,y)
                local column=cache[x]
                if not column then column={{}}; cache[x]=column end
                local value=column[y]
                if value==nil then value=check(x,y); column[y]=value end
                return value
            end
        end
        local land=memoize(function(x,y)
            local t=s.get_tile(x,y)
            return t.valid and not t.name:find('water')
        end)
        local pure_drill=memoize(function(x,y)
            if #s.find_entities_filtered{{name=ore,type='resource',
                area={{{{x-1.5,y-1.5}},{{x+1.5,y+1.5}}}}}}==0 then return false end
            for _,e in pairs(s.find_entities_filtered{{type='resource',
                area={{{{x-reach,y-reach}},{{x+reach,y+reach}}}}}}) do
                if e.name~=ore then return false end
            end
            return true
        end)
        local function fits(x,y,reserve)
            local b=boxes[reserve+1]
            local lx,ly,ux,uy=x+b[1],y+b[2],x+b[3],y+b[4]
            for _,e in pairs(s.find_entities_filtered{{area={{{{lx,ly}},{{ux,uy}}}}}}) do
                if e.type~='resource' then return false end
            end
            for tx=math.floor(lx),math.ceil(ux) do
                for ty=math.floor(ly),math.ceil(uy) do
                    if not land(tx,ty) then return false end
                end
            end
            for i=1,{machine_count}+reserve do
                local upper,lower=drills[i],drills[i+{column_count}]
                if not pure_drill(x+upper[1],y+upper[2])
                    or not pure_drill(x+lower[1],y+lower[2]) then return false end
            end
            return true
        end
        local out={{}}
        for i,c in ipairs(candidates) do
            local x,y,cap=c[1],c[2],c[3]
            local best=-1
            if fits(x,y,0) then
                best=0
                local low,high=1,cap
                while low<=high do
                    local mid=math.floor((low+high)/2)
                    if fits(x,y,mid) then best=mid; low=mid+1 else high=mid-1 end
                end
            end
            out[i]=best
            if best=={maximum_reserve} then break end
        end
        rcon.print('mining-sites|'..table.concat(out,',')..'|end')
    """
    reply = _sc(client, " ".join(line.strip() for line in lua.splitlines()))
    prefix, sep, payload = reply.partition("|")
    values, _, suffix = payload.partition("|")
    codes = values.split(",")
    if (prefix != "mining-sites" or not sep or suffix != "end"
            or len(codes) > len(candidates)):
        raise TelemetryError("Incomplete mining site survey")
    reserves: list[int | None] = []
    for i, code in enumerate(codes):
        if code == "-1":
            reserves.append(None)
        elif (code.isascii() and code.isdecimal() and len(code) <= len(str(maximum_reserve))
              and int(code) <= candidates[i][1]):
            reserves.append(int(code))
        else:
            raise TelemetryError("Invalid mining site reserve")
    if maximum_reserve in reserves[:-1] or (
        len(reserves) < len(candidates) and reserves[-1] != maximum_reserve
    ):
        raise TelemetryError("Incomplete mining site survey")
    return reserves


def find_clear_area(
    client: RconClient, surface: str, near: Point, width: float, height: float, *,
    max_radius: float = 200.0, step: float = 10.0,
    avoid_resources: bool = False,
    resource_clearance: float = 0.0,
) -> Point | None:
    """Find the nearest deterministic clear box satisfying land reservations.

    Every terrain question is answered from two region-wide queries made once
    up front -- occupancy (entities, water, and clutter) and, when reserving
    mining land, where resources are at all -- so candidate evaluation is pure
    set arithmetic. Probing each candidate over its own RCON round-trip instead
    made siting cost one blocking game round-trip per rejected position, and
    every one of those answers was already contained in the region scan.

    ``box_has_reserved_patch`` is the one probe that still runs per candidate,
    because whether a patch is worth reserving depends on the whole patch's
    remaining amount rather than on anything visible in the box. It is asked
    only of candidates that actually overlap a resource tile; an ore-free box
    cannot touch a patch, and siting with ``avoid_resources`` is looking for
    ore-free land, so in practice it is asked rarely or never.
    """
    return find_clear_areas(
        client, surface, [near], width, height,
        max_radius=max_radius, step=step, avoid_resources=avoid_resources,
        resource_clearance=resource_clearance,
    )[near]


def _clear_area_candidates(
    near: Point, *, max_radius: float, step: float,
) -> list[Point]:
    candidates: list[tuple[float, Point]] = []
    radius = 0.0
    while radius <= max_radius:
        for dx in _ring_offsets(radius):
            for dy in _ring_offsets(radius):
                if radius > 0 and max(abs(dx), abs(dy)) != radius:
                    continue
                candidates.append((math.hypot(dx, dy), (near[0] + dx, near[1] + dy)))
        radius += step
        if len(candidates) > 40:
            break
    return [
        candidate for _distance, candidate
        in sorted(candidates, key=lambda item: item[0])
    ]


def find_clear_areas(
    client: RconClient, surface: str, near_points: Sequence[Point],
    width: float, height: float, *, max_radius: float = 200.0,
    step: float = 10.0, avoid_resources: bool = False,
    resource_clearance: float = 0.0,
    reserved_tiles: Collection[tuple[int, int]] = (), avoid_all_resources: bool = False,
    footprint: Collection[tuple[int, int]] = (),
) -> dict[Point, Point | None]:
    """Resolve several clear-area anchors from one terrain/resource survey.

    Refinery siting compares six anchors around one patch. Surveying the same
    broad land once per anchor made the first copper district spend minutes in
    read-only Lua. Candidate order and legality stay identical; only the shared
    evidence collection is consolidated here. An optional footprint describes
    tile offsets from the candidate origin inside the surveyed width and height.
    """
    ordered_by_anchor = {
        near: _clear_area_candidates(
            near, max_radius=max_radius, step=step,
        )
        for near in near_points
    }
    all_candidates = [
        candidate for ordered in ordered_by_anchor.values()
        for candidate in ordered
    ]
    if not all_candidates:
        return {near: None for near in near_points}
    region_min = (
        min(candidate[0] for candidate in all_candidates),
        min(candidate[1] for candidate in all_candidates),
    )
    region_max = (
        max(candidate[0] for candidate in all_candidates) + width,
        max(candidate[1] for candidate in all_candidates) + height,
    )
    occupied = occupied_tiles(
        client, surface, region_min, region_max, include_clutter=True,
    ) | set(reserved_tiles)
    # One tile wider than any apron a candidate can ask about, so the per-box
    # margin below can never look outside what this scan actually covered.
    reserved_region = (
        resource_patches.resource_tiles(
            client, surface,
            (region_min[0] - resource_clearance - 1, region_min[1] - resource_clearance - 1),
            (region_max[0] + resource_clearance + 1, region_max[1] + resource_clearance + 1),
        )
        if avoid_resources or avoid_all_resources else set()
    )
    resolved: dict[Point, Point | None] = {}
    reservation_cache: dict[tuple[Point, Point], bool] = {}
    for near, ordered in ordered_by_anchor.items():
        resolved[near] = None
        for candidate in ordered:
            candidate_max = (candidate[0] + width, candidate[1] + height)
            x, y = map(math.floor, candidate)
            box = {(x + dx, y + dy) for dx, dy in footprint} if footprint else _box_tiles(candidate, candidate_max)
            if box & occupied or (avoid_all_resources and box & reserved_region):
                continue
            if avoid_resources:
                reserved_box = (
                    candidate[0] - resource_clearance,
                    candidate[1] - resource_clearance,
                )
                reserved_box_max = (
                    candidate_max[0] + resource_clearance,
                    candidate_max[1] + resource_clearance,
                )
                if _box_tiles(
                    reserved_box, reserved_box_max, margin=1,
                ) & reserved_region:
                    # Strict site searches exclude even small patches in the
                    # clearance apron, so no per-candidate probe is necessary.
                    if avoid_all_resources:
                        continue
                    cache_key = (reserved_box, reserved_box_max)
                    reserved = reservation_cache.get(cache_key)
                    if reserved is None:
                        reserved = resource_patches.box_has_reserved_patch(
                            client, surface, reserved_box, reserved_box_max,
                        )
                        reservation_cache[cache_key] = reserved
                    if reserved:
                        continue
            resolved[near] = candidate
            break
    return resolved


def _box_tiles(
    min_point: Point, max_point: Point, *, margin: int = 0,
) -> set[tuple[int, int]]:
    """Tile indices a box covers, matching occupied_tiles' floor-based indexing.

    ``margin`` widens the result by whole tiles. Callers using this to decide
    whether an exact check is WORTH MAKING pass margin=1: a resource entity
    centred just outside a box still overlaps it, and floor-indexed tiles would
    otherwise miss that. Over-including only costs the exact check it guards.
    """
    return {
        (x, y)
        for x in range(math.floor(min_point[0]) - margin, math.ceil(max_point[0]) + margin)
        for y in range(math.floor(min_point[1]) - margin, math.ceil(max_point[1]) + margin)
    }


def _ring_offsets(radius: float) -> list[float]:
    return [0.0] if radius == 0 else [-radius, radius]


# Flying robots can cross a pole or a chest while it is surveyed. They
# must not hide the first stationary entity, including a real ghost.
def _stationary_entity_lua(point: str) -> str:
    return (
        "local e=nil;for _,candidate in pairs(s.find_entities_filtered{position="
        + point + ",radius=0.4}) do "
        "if candidate.type~='logistic-robot' and candidate.type~='construction-robot' "
        "and candidate.type~='combat-robot' then e=candidate break end end;"
    )


def entity_at(client: RconClient, surface: str, position: Point) -> dict | None:
    """The single entity (if any) occupying `position`, with enough detail to
    decide whether it's safe to auto-clear (see is_safe_to_clear)."""
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        + _stationary_entity_lua("{" + str(position[0]) + "," + str(position[1]) + "}")
        + "if not e then rcon.print('NONE') return end;"
        "local ghost=(e.type=='entity-ghost' and e.ghost_name or '-');"
        "rcon.print(e.name..' '..e.type..' '..(e.force and e.force.name or 'neutral')..' '..ghost)"
    )
    raw = _sc(client, lua)
    if raw == "NONE":
        return None
    parts = raw.split(" ", 3)
    name, entity_type, force = parts[:3]
    result = {"name": name, "type": entity_type, "force": force}
    if len(parts) == 4 and parts[3] != "-":
        result["ghost_name"] = parts[3]
    return result


def unset_assemblers_at(
    client: RconClient, surface: str, force: str, positions: Sequence[Point],
) -> dict[Point, str]:
    """Real (non-ghost) assemblers of `force` at `positions` with no recipe set, by position -> name."""
    if not positions:
        return {}
    literal = ",".join("{" + str(p[0]) + "," + str(p[1]) + "}" for p in positions)
    lua = (
        "local s=game.surfaces['" + surface + "'];local out={};"
        "for i,p in ipairs({" + literal + "}) do "
        "local e=s.find_entities_filtered{position=p,radius=0.4,type='assembling-machine',force='" + force + "',limit=1}[1];"
        "if e then local ok,r=pcall(function() return e.get_recipe() end);"
        "if ok and not r then out[#out+1]=i..'='..e.name end end end;"
        "rcon.print(table.concat(out,','))"
    )
    raw = _sc(client, lua)
    found: dict[Point, str] = {}
    for pair in raw.split(","):
        index, _, name = pair.partition("=")
        if index and name in ASSEMBLER_TIERS:
            found[tuple(positions[int(index) - 1])] = name
    return found


def entity_names_at(
    client: RconClient, surface: str, positions: Sequence[Point],
    *, ignore_flying_robots: bool = False,
) -> dict[Point, str | None]:
    """Resolve exact entity names for many positions in one RCON round trip."""
    if not positions:
        return {}
    literal = ",".join("{" + str(p[0]) + "," + str(p[1]) + "}" for p in positions)
    lua = (
        "local s=game.surfaces['" + surface + "'];local out={};"
        "for i,p in ipairs({" + literal + "}) do "
        + (_stationary_entity_lua("p") if ignore_flying_robots else
           "local e=s.find_entities_filtered{position=p,radius=0.4,limit=1}[1];")
        + "out[#out+1]=i..'='..(e and e.name or 'missing') end;"
        "rcon.print(table.concat(out,','))"
    )
    raw = _sc(client, lua)
    names: dict[Point, str | None] = {}
    for expected, pair in enumerate(raw.split(","), 1):
        if not pair:
            continue
        index, _, name = pair.partition("=")
        if ignore_flying_robots and (index != str(expected) or expected > len(positions) or not name):
            raise TelemetryError("Invalid position in stationary entity survey")
        names[tuple(positions[int(index) - 1])] = (
            None if name == "missing" else name
        )
    return names


def live_entity_positions(
    client: RconClient, surface: str, force: str, entity_name: str,
    positions: Sequence[Point],
) -> frozenset[Point]:
    """Return exact positions occupied by one real force-owned entity type.

    Generic position surveys can see an item-request proxy or another
    short-lived auxiliary entity before the machine sharing its centre.  A
    lifecycle identity check must instead ask Factorio for the expected live
    entity directly; ghosts deliberately do not satisfy this observation.
    """
    if not positions:
        return frozenset()
    literal = ",".join("{" + str(p[0]) + "," + str(p[1]) + "}" for p in positions)
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local out={};for i,p in ipairs({" + literal + "}) do local found=false;"
        "for _,e in pairs(s.find_entities_filtered{position=p,radius=0.4,"
        "name='" + entity_name + "',force=f}) do "
        "if e.type~='entity-ghost' and math.abs(e.position.x-p[1])<0.01 and "
        "math.abs(e.position.y-p[2])<0.01 then found=true break end end;"
        "if found then out[#out+1]=i end end;rcon.print(table.concat(out,','))"
    )
    raw = _sc(client, lua)
    return frozenset(
        tuple(positions[int(index) - 1])
        for index in raw.split(",") if index
    )


def transport_belt_direction_at(
    client: RconClient, surface: str, position: Point,
) -> str | None:
    """Return the cardinal flow direction of a built belt at ``position``."""
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local e=s.find_entities_filtered{type='transport-belt',position={"
        + str(position[0]) + "," + str(position[1]) + "},radius=0.2,limit=1}[1];"
        "if not e then rcon.print('NONE') return end;"
        "local dirs={[defines.direction.north]='north',"
        "[defines.direction.east]='east',[defines.direction.south]='south',"
        "[defines.direction.west]='west'};rcon.print(dirs[e.direction] or 'NONE')"
    )
    raw = _sc(client, lua)
    return None if raw == "NONE" else raw


def chest_stored_items(
    client: RconClient, surface: str, position: Point,
) -> int:
    """Total items held by the requester-chest at `position`.

    Returns -1 when the position does not hold a requester-chest. Live run 33
    (2026-08-23): an engine-unit cell's middle feed chest had lost its whole
    request group -- zero items delivered forever while its machines starved
    behind a 'healthy, just supply-starved' verdict. A labelled-but-empty
    feed is degradation, not patience; the 2.1.14 request-slot API does not
    exist on this build, so held content is the observable."""
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local e=s.find_entities_filtered{position={" + str(position[0]) + "," + str(position[1]) + "},"
        "radius=0.4,limit=1}[1];"
        "if not e or e.name~='requester-chest' then rcon.print('-1') return end;"
        "local inv=e.get_inventory(defines.inventory.chest);"
        "local total=0;"
        "for _,st in pairs(inv.get_contents()) do total=total+(st.count or 0) end;"
        "rcon.print(total)"
    )
    raw = _sc(client, lua)
    try:
        return int(raw)
    except ValueError:
        return -1



def entity_signatures_at(
    client: RconClient, surface: str, force: str, positions: Sequence[Point],
) -> dict[Point, dict]:
    """Read exact named occupants and belt settings in one bounded RCON call."""
    unique = tuple(dict.fromkeys(positions))
    if not unique:
        return {}
    points = "{" + ",".join(f"{{{x},{y}}}" for x, y in unique) + "}"
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local out={};for _,p in ipairs(" + points + ") do local e=nil;local ghost=nil;"
        "for _,candidate in pairs(s.find_entities_filtered{position=p,radius=0.4,force=f}) do "
        "if math.abs(candidate.position.x-p[1])<0.01 and "
        "math.abs(candidate.position.y-p[2])<0.01 then "
        "if candidate.type=='entity-ghost' then ghost=ghost or candidate "
        "elseif candidate.type~='logistic-robot' and "
        "candidate.type~='construction-robot' and candidate.type~='combat-robot' and "
        "candidate.type~='character' then e=candidate break end end end;"
        "e=e or ghost;"
        "if not e then out[#out+1]=p[1]..'|'..p[2]..'|NONE|-|-|-';else "
        "local name=(e.type=='entity-ghost' and e.ghost_name or e.name);"
        "local ip='-';local op='-';"
        "local ok,v=pcall(function() return e.splitter_input_priority end);"
        "if ok and v then ip=v end;"
        "ok,v=pcall(function() return e.splitter_output_priority end);"
        "if ok and v then op=v end;"
        "out[#out+1]=p[1]..'|'..p[2]..'|'..name..'|'..e.direction..'|'..ip..'|'..op end end;"
        "rcon.print(table.concat(out,';'))"
    )
    result: dict[Point, dict] = {}
    for record in _sc(client, lua).split(";"):
        x, y, name, direction, input_priority, output_priority = record.split("|")
        result[(float(x), float(y))] = {
            "name": name,
            "direction": int(direction) if direction != "-" else None,
            "input_priority": None if input_priority == "-" else input_priority,
            "output_priority": None if output_priority == "-" else output_priority,
        }
    return result


def logistic_request_total(
    client: RconClient, surface: str, force: str, item: str,
) -> int:
    """Total requested count for one item across requester and buffer chests."""
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local total=0;for _,e in pairs(s.find_entities_filtered{"
        "name={'requester-chest','buffer-chest'},force=f}) do "
        "local ok,sections=pcall(function() return e.get_logistic_sections() end);"
        "if ok and sections then for _,section in pairs(sections.sections) do "
        "for i=1,section.filters_count do local slot=section.get_slot(i);"
        "if slot and slot.value then local name=slot.value.name or slot.value;"
        "if name=='" + item + "' then total=total+(tonumber(slot.min) or 0) end end end end end end;"
        "rcon.print(math.ceil(total))"
    )
    return int(_sc(client, lua))


def is_safe_to_clear(entity: dict) -> bool:
    """Map clutter (trees, rocks) -- never anything a force actually built."""
    return entity["type"] in _SAFE_TO_CLEAR_TYPES and entity["force"] == "neutral"


def remove_entity_at(client: RconClient, surface: str, position: Point) -> bool:
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local e=s.find_entities_filtered{position={" + str(position[0]) + "," + str(position[1]) + "},"
        "radius=0.4,limit=1}[1];"
        "if e then e.destroy();rcon.print('OK') else rcon.print('NONE') end"
    )
    return _sc(client, lua) == "OK"


def remove_ghost_at(
    client: RconClient, surface: str, force: str, entity: str, position: Point,
    *, direction: str | None = None,
) -> GhostRemovalResult:
    """Remove only the named force-owned ghost and verify that it disappeared."""
    direction_clause = ""
    if direction is not None:
        if direction not in _CARDINAL_DIRECTIONS:
            raise ValueError(f"unsupported ghost direction: {direction!r}")
        direction_clause = " and g.direction==defines.direction." + direction
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local x,y=" + str(position[0]) + "," + str(position[1]) + ";"
        "local function target() local found=s.find_entities_filtered{"
        "type='entity-ghost',ghost_name='" + entity + "',force=f,"
        "position={x,y},radius=0.01};"
        "for _,g in pairs(found) do if math.abs(g.position.x-x)<0.001 and "
        "math.abs(g.position.y-y)<0.001" + direction_clause + " then return g end end end;"
        "local g=target();if not g then rcon.print('MISSING') return end;"
        "g.destroy();if target() then rcon.print('STILL_PRESENT') "
        "else rcon.print('REMOVED') end"
    )
    raw = _sc(client, lua)
    if raw == "REMOVED":
        return GhostRemovalResult(found=True, cleared=True)
    if raw == "MISSING":
        return GhostRemovalResult(found=False, cleared=True)
    if raw == "STILL_PRESENT":
        return GhostRemovalResult(found=True, cleared=False)
    raise TelemetryError(f"malformed exact ghost removal response: {raw!r}")


def entity_status_name(client: RconClient, surface: str, position: Point) -> str | None:
    """Decode an entity's live `.status` (e.g. "working", "no_power",
    "no_ingredients") for stuck-diagnosis -- never guess from symptoms alone."""
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local e=s.find_entities_filtered{position={" + str(position[0]) + "," + str(position[1]) + "},"
        "radius=0.4,limit=1}[1];"
        "if not e then rcon.print('NONE') return end;"
        "local st=e.status;for k,v in pairs(defines.entity_status) do if v==st then rcon.print(k) return end end;"
        "rcon.print('unknown_status_'..tostring(st))"
    )
    raw = _sc(client, lua)
    return None if raw == "NONE" else raw


def nearest_entity_site(
    client: RconClient, surface: str, force: str, name: str, near: Point,
) -> dict | None:
    """Nearest built/ghost entity centre and cardinal direction.

    Chemical-stage recovery needs the connector orientation of an existing
    offshore pump. Returning the observed direction keeps that recovery tied
    to live geometry instead of re-running shoreline selection and opening a
    second water source.
    """
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local nx,ny=" + str(near[0]) + "," + str(near[1]) + ";"
        "local best=nil;local bd=1e18;"
        "local entities=s.find_entities_filtered{name='" + name + "',force=f};"
        "for _,g in pairs(s.find_entities_filtered{type='entity-ghost',force=f}) do "
        "if g.ghost_name=='" + name + "' then table.insert(entities,g) end end;"
        "for _,e in pairs(entities) do local d=(e.position.x-nx)^2+(e.position.y-ny)^2;"
        "if d<bd then bd=d;best=e end end;"
        "if not best then rcon.print('NONE') return end;"
        "local names={[defines.direction.north]='north',[defines.direction.east]='east',"
        "[defines.direction.south]='south',[defines.direction.west]='west'};"
        "rcon.print(best.position.x..' '..best.position.y..' '..(names[best.direction] or 'north'))"
    )
    raw = _sc(client, lua)
    if raw == "NONE":
        return None
    x, y, direction = raw.split()
    return {"position": (float(x), float(y)), "direction": direction}


# A find_entities_filtered position+radius query matches an entity's CENTRE, not
# its footprint, so a lookup by planned position misses a pole the game centred
# elsewhere. A 2x2 substation planned on a .5 coordinate lands 0.707 tiles away;
# poles are >=2 tiles apart in every layout here, so 1.5 resolves the snap
# without ever reaching a neighbouring pole -- and the nearest match is taken
# rather than an arbitrary one.
_POLE_LOOKUP_RADIUS = 1.5


def pole_network_id(client: RconClient, surface: str, position: Point) -> int | None:
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local px,py=" + str(position[0]) + "," + str(position[1]) + ";"
        "local best,bd=nil,1e18;"
        "for _,e in pairs(s.find_entities_filtered{position={px,py},"
        "type='electric-pole',radius=" + str(_POLE_LOOKUP_RADIUS) + "}) do "
        "local d=(e.position.x-px)^2+(e.position.y-py)^2;"
        "if d<bd then bd=d;best=e end end;"
        "if not best then rcon.print('NONE') return end;"
        "local ok,id=pcall(function() return best.electric_network_id end);"
        "rcon.print(ok and tostring(id) or 'NONE')"
    )
    raw = _sc(client, lua)
    return None if raw in ("NONE", "nil") else int(raw)


def nearest_pole_on_other_network(
    client: RconClient, surface: str, force: str, near: Point, exclude_network_id: int,
) -> tuple[Point, str] | None:
    """Nearest existing pole/substation NOT on `exclude_network_id` -- i.e. a
    real bridge point into a different (presumably the main) power network."""
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local nx,ny=" + str(near[0]) + "," + str(near[1]) + ";"
        "local best=nil;local bd=1e18;local bname=nil;"
        "for _,e in pairs(s.find_entities_filtered{type='electric-pole',force=f}) do "
        "local ok,id=pcall(function() return e.electric_network_id end);"
        "if ok and id and id~=" + str(exclude_network_id) + " then "
        "local d=(e.position.x-nx)^2+(e.position.y-ny)^2;"
        "if d<bd then bd=d;best=e.position;bname=e.name end end end;"
        "if not best then rcon.print('NONE') return end;"
        "rcon.print(best.x..' '..best.y..' '..bname)"
    )
    raw = _sc(client, lua)
    if raw == "NONE":
        return None
    x, y, name = raw.split(" ", 2)
    return (float(x), float(y)), name


# Entity types that actually FEED an electric network. An accumulator is
# deliberately absent: it only stores what a source already produced, so a
# network holding nothing else generates nothing.
_GENERATOR_TYPES = (
    "'electric-energy-interface','generator','solar-panel',"
    "'burner-generator','fusion-generator'"
)


def nearest_powered_pole(
    client: RconClient, surface: str, force: str, near: Point,
    exclude_network_id: int | None = None,
    *, avoid_resources: bool = False, exclude_tiles: set[tuple[int, int]] | None = None,
) -> tuple[Point, str] | None:
    """Pole on the primary generated network, closest within that network.

    A nearby powered island is not necessarily the base grid. Prefer the
    network with the largest live generation before minimizing wire distance,
    so remote construction and a small local EEI island join the supplied main
    grid rather than repeatedly extending the weaker island.
    """
    eligible = (
        "true" if exclude_network_id is None
        else "id~=" + str(exclude_network_id)
    )
    exclusions = ""
    outside_tiles = ""
    if exclude_tiles:
        encoded = lua_string(json.dumps(sorted(exclude_tiles), separators=(",", ":")))
        exclusions = (
            f"local excluded={{}};for _,p in ipairs(helpers.json_to_table({encoded})) do "
            "local ys=excluded[p[1]] or {};ys[p[2]]=true;excluded[p[1]]=ys end;"
        )
        outside_tiles = " and not (excluded[math.floor(e.position.x)] or {})[math.floor(e.position.y)]"
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local nx,ny=" + str(near[0]) + "," + str(near[1]) + ";"
        "local avoid=" + ("true" if avoid_resources else "false") + ";"
        "local generation={};"
        "for _,e in pairs(s.find_entities_filtered{force=f,type={" + _GENERATOR_TYPES + "}}) do "
        "local ok,id=pcall(function() return e.electric_network_id end);"
        "if ok and id then local kw=0;"
        "if e.type=='electric-energy-interface' then "
        "local okw,w=pcall(function() return e.power_production end);"
        "if okw and type(w)=='number' and w==w and w~=math.huge and w~=-math.huge then kw=w*60/1000 end "
        "end;"
        "if kw==0 then local okp,p=pcall(function() return e.prototype.get_max_energy_production() end);"
        "if okp and type(p)=='number' and p==p and p~=math.huge and p~=-math.huge then kw=p*60/1000 end end;"
        "generation[id]=(generation[id] or 0)+kw end end;"
        "local selected,best_kw=nil,-1;"
        "for id,kw in pairs(generation) do "
        "if (" + eligible + ") and (kw>best_kw or (kw==best_kw and (selected==nil or id<selected))) "
        "then selected=id;best_kw=kw end end;"
        "if selected==nil or best_kw<=0 then rcon.print('NONE') return end;"
        + exclusions +
        "local best,bd,bname=nil,1e18,nil;"
        "for _,e in pairs(s.find_entities_filtered{type='electric-pole',force=f}) do "
        "local ok,id=pcall(function() return e.electric_network_id end);"
        "local clear=true;if avoid then "
        "clear=s.count_entities_filtered{type='resource',area=e.bounding_box}==0 end;"
        "if ok and id==selected and clear" + outside_tiles + " then "
        "local d=(e.position.x-nx)^2+(e.position.y-ny)^2;"
        "if d<bd then bd=d;best=e.position;bname=e.name end end end;"
        "if not best then rcon.print('NONE') return end;"
        "rcon.print(best.x..' '..best.y..' '..bname)"
    )
    raw = _sc(client, lua)
    if raw == "NONE":
        return None
    try:
        x, y, name = raw.split(" ", 2)
        return (float(x), float(y)), name
    except (TypeError, ValueError) as exc:
        raise TelemetryError(
            f"malformed primary-power-pole survey: {raw!r}",
        ) from exc


def occupied_tiles(
    client: RconClient, surface: str, min_point: Point, max_point: Point,
    *, ignore_names: Sequence[str] = (), include_resources: bool = False,
    include_clutter: bool = False, include_water: bool = True,
    ignore_exact: Mapping[tuple[str, Point], str] | None = None,
    ignore_types: Sequence[str] = (),
) -> set[tuple[int, int]]:
    """Every tile index inside the box that a route may not occupy.

    Resources stay traversable for belts/pipes by default; callers may opt in
    when a placement policy reserves mining land.

    Trees and rocks are likewise traversable by default -- a route may cross
    them because construction clears them (see _SAFE_TO_CLEAR_TYPES). A caller
    SITING a new area rather than routing through one wants them counted, since
    an area is chosen once and clutter there is work; `include_clutter` says so.

    This is what turns a naive L-route into one that goes around real
    infrastructure instead of demanding it be bulldozed.

    TERRAIN counts as occupancy too. A route is unbuildable on water whether or
    not anything stands there, and a ghost on water is worse than a rejected
    route: bots accept it, never build it, and the stage reports "bots still
    working" until its rounds run out. Observed live: one fast-transport-belt
    ghost at (-38.5, 44.5) on a water tile stalled a whole science stage.
    Water is therefore blocked unconditionally -- unlike ore, nothing can be
    built on it and no caller ever wants to route through it. Fluid routing is
    the sole exception: it requests ``include_water=False`` and handles the
    separately surveyed terrain only through pipe-to-ground/landfill actions.

    ``ignore_exact`` admits same-force placement replays and explicit removals
    by prototype and centre, including their ghost equivalents.
    """
    ignored = "{" + ",".join("['" + name + "']=true" for name in ignore_names) + "}"
    type_filter = "".join("e.type~=" + json.dumps(kind) + " and " for kind in ignore_types)
    exact_filter = ""
    exact_check = ""
    if ignore_exact:
        payload = json.dumps([
            [name, *position, force] for (name, position), force in ignore_exact.items()
        ])
        exact_filter = (
            "local exact=helpers.json_to_table(" + json.dumps(payload) + ");"
            "local function ignored_exact(e) "
            "local n=e.type=='entity-ghost' and e.ghost_name or e.name;"
            "for _,p in ipairs(exact) do "
            "if n==p[1] and e.position.x==p[2] and e.position.y==p[3] "
            "and e.force.name==p[4] then return true end end;return false end;"
        )
        exact_check = "not ignored_exact(e) and "
    water_scan = (
        "for _,t in pairs(s.find_tiles_filtered{area=area,collision_mask='water_tile'}) do "
        "out[#out+1]=t.position.x..','..t.position.y end;"
        if include_water else ""
    )
    resource_check = "" if include_resources else "e.type~='resource' and "
    clutter_check = (
        "" if include_clutter else
        "not (e.force and e.force.name=='neutral' and "
        "(e.type=='tree' or e.type=='simple-entity')) and "
    )
    lua = (
        "local s=game.surfaces['" + surface + "'];local out={};"
        "local ignored=" + ignored + ";"
        + exact_filter +
        "local area={{" + str(min_point[0]) + "," + str(min_point[1]) + "},"
        "{" + str(max_point[0]) + "," + str(max_point[1]) + "}};"
        + water_scan + "for _,e in pairs(s.find_entities_filtered{area=area}) do "
        "if " + resource_check + "e.type~='character' and "
        "e.type~='logistic-robot' and e.type~='construction-robot' and e.type~='combat-robot' and "
        + clutter_check + type_filter + exact_check + "not ignored[e.name] then "
        "local b=e.bounding_box;"
        "for x=math.floor(b.left_top.x),math.ceil(b.right_bottom.x)-1 do "
        "for y=math.floor(b.left_top.y),math.ceil(b.right_bottom.y)-1 do "
        "out[#out+1]=x..','..y end end end end;"
        "rcon.print(table.concat(out,';'))"
    )
    raw = _sc(client, lua)
    tiles: set[tuple[int, int]] = set()
    for pair in raw.split(";"):
        if not pair:
            continue
        x, _, y = pair.partition(",")
        tiles.add((int(x), int(y)))
    return tiles


def cliff_tiles(
    client: RconClient, surface: str, min_point: Point, max_point: Point,
) -> set[tuple[int, int]]:
    """Tiles whose interior a cliff really collides with inside the box.

    A cliff turns its collision shape, so its bounding box misses tiles that refuse a pole.
    Each tile beside a cliff is tested against the engine's own collision search instead.
    """
    lua = (
        "local s=game.surfaces['" + surface + "'];local out,seen={},{};"
        "local area={{" + str(min_point[0]) + "," + str(min_point[1]) + "},"
        "{" + str(max_point[0]) + "," + str(max_point[1]) + "}};"
        "for _,c in pairs(s.find_entities_filtered{type='cliff',area=area}) do local b=c.bounding_box;"
        "for x=math.floor(b.left_top.x)-2,math.ceil(b.right_bottom.x)+1 do "
        "for y=math.floor(b.left_top.y)-2,math.ceil(b.right_bottom.y)+1 do "
        "local key=x..','..y;if not seen[key] then seen[key]=true;"
        "if s.count_entities_filtered{type='cliff',area={{x+0.1,y+0.1},{x+0.9,y+0.9}},limit=1}>0 "
        "then out[#out+1]=key end end end end end;"
        "rcon.print('TILES '..table.concat(out,';'))"
    )
    raw = _sc(client, lua)
    if not raw.startswith("TILES"):
        raise TelemetryError(f"malformed cliff survey: {raw!r}")
    tiles: set[tuple[int, int]] = set()
    for pair in filter(None, raw[5:].strip().split(";")):
        x, _, y = pair.partition(",")
        tiles.add((int(x), int(y)))
    return tiles


def entity_tile_indices(
    client: RconClient, surface: str, names: Sequence[str],
    min_point: Point, max_point: Point,
) -> set[tuple[int, int]]:
    """Read tile indices for selected live/ghost entities in one bounded area."""
    if not names:
        return set()
    lua_names = "{" + ",".join("'" + name + "'" for name in names) + "}"
    ghost_names = "{" + ",".join("['" + name + "']=true" for name in names) + "}"
    lua = (
        "local s=game.surfaces['" + surface + "'];local out={};"
        "local area={{" + str(min_point[0]) + "," + str(min_point[1]) + "},"
        "{" + str(max_point[0]) + "," + str(max_point[1]) + "}};"
        "for _,e in pairs(s.find_entities_filtered{name=" + lua_names + ",area=area}) do "
        "out[#out+1]=math.floor(e.position.x)..','..math.floor(e.position.y) end;"
        "local wanted=" + ghost_names + ";"
        "for _,e in pairs(s.find_entities_filtered{type='entity-ghost',area=area}) do "
        "if wanted[e.ghost_name] then out[#out+1]=math.floor(e.position.x)..','.."
        "math.floor(e.position.y) end end;"
        "rcon.print(table.concat(out,';'))"
    )
    raw = _sc(client, lua)
    result: set[tuple[int, int]] = set()
    for pair in raw.split(";"):
        if not pair:
            continue
        x, _, y = pair.partition(",")
        result.add((int(x), int(y)))
    return result



def water_tiles(
    client: RconClient, surface: str, min_point: Point, max_point: Point,
) -> set[tuple[int, int]]:
    """Return water terrain in a bounded area for underground route planning."""
    lua = (
        "local s=game.surfaces['" + surface + "'];local out={};"
        "local area={{" + str(min_point[0]) + "," + str(min_point[1]) + "},"
        "{" + str(max_point[0]) + "," + str(max_point[1]) + "}};"
        "for _,t in pairs(s.find_tiles_filtered{area=area,collision_mask='water_tile'}) do "
        "out[#out+1]=t.position.x..','..t.position.y end;"
        "rcon.print(table.concat(out,';'))"
    )
    raw = _sc(client, lua)
    result: set[tuple[int, int]] = set()
    for pair in raw.split(';'):
        if not pair:
            continue
        x, _, y = pair.partition(',')
        result.add((int(x), int(y)))
    return result


def ghost_blockages(
    client: RconClient, surface: str, force: str,
    area: tuple[Point, Point] | None = None, *, include_assignments: bool = False,
) -> list[dict[str, object]]:
    """Explain why the remaining construction ghosts are not reviving.

    This is deliberately read-only.  It mirrors the mod's live ghost probe:
    coverage, construction-bot availability, the first required item, and
    Factorio's own ghost-revival collision check are observed together. Order
    and cargo evidence is scoped to deployed robots in covering networks.
    """
    area_clause = ""
    if area is not None:
        (min_x, min_y), (max_x, max_y) = area
        area_clause = (
            ",area={{" + str(min_x) + "," + str(min_y) + "},{"
            + str(max_x) + "," + str(max_y) + "}}"
        )
    robot_orders = (
        "local function ghost_key(g) return string.format('%s|%.6f|%.6f',"
        "g.ghost_name,g.position.x,g.position.y) end;"
        "local scanned={};local function assignments(network) "
        "local id=network.network_id or network;if scanned[id]~=nil then return scanned[id] end;"
        "local ok,result=pcall(function() "
        "local bots=network.construction_robots;if #bots>256 then return false end;"
        "local by_target={};for _,robot in ipairs(bots) do "
        "local seen={};for i,order in ipairs(robot.robot_order_queue) do "
        "local target=order.target;local key=target and target.valid and target.type=='entity-ghost' and ghost_key(target);"
        "if key and not seen[key] then seen[key]=true;local row=by_target[key] or {bots=0,cargo=0};"
        "row.bots=row.bots+1;local item=order.item_to_place;"
        "if row.cargo and i==1 and item then local inventory=robot.get_inventory(defines.inventory.robot_cargo);"
        "row.cargo=inventory and row.cargo+math.min(item.count,inventory.get_item_count(item.name));"
        "else row.cargo=false end;by_target[key]=row end end end;return by_target end);"
        "scanned[id]=ok and result or false;return scanned[id] end;"
        if include_assignments else ""
    )
    order_evidence = (
        "local n_assigned,n_cargo=0,0;"
        "for _,network in ipairs(networks) do local rows=assignments(network);"
        "if not rows then n_assigned=false;n_cargo=false;break end;"
        "local row=rows[ghost_key(g)];if row then n_assigned=n_assigned+row.bots;"
        "n_cargo=n_cargo and row.cargo and n_cargo+row.cargo end end;"
        "if n_assigned then assigned=tostring(n_assigned) end;"
        "if n_cargo then cargo=tostring(n_cargo) end;"
        if include_assignments else ""
    )
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local dirs={[defines.direction.north]='north',"
        "[defines.direction.east]='east',[defines.direction.south]='south',"
        "[defines.direction.west]='west'};"
        + robot_orders + "local out={};"
        "for _,g in pairs(s.find_entities_filtered{type='entity-ghost',force=f"
        + area_clause + "}) do "
        "local reason='pending';local netid='-';local bots='-';local free='-';"
        "local item_name='-';local need='-';local stock='-';"
        "local can_revive='-';local overlaps='-';"
        "local dir='-';local dir_ok,d=pcall(function() return g.direction end);"
        "if dir_ok and d~=nil and dirs[d] then dir=dirs[d] end;"
        "local gtype='-';local gt_ok,gt=pcall(function() return g.ghost_type end);"
        "if gt_ok and type(gt)=='string' and gt~='' then gtype=gt end;"
        "local revive_ok,revive=pcall(function() return s.can_place_entity{"
        "name=g.ghost_name,position=g.position,direction=g.direction,force=f,"
        "build_check_type=defines.build_check_type.ghost_revive} end);"
        "if revive_ok then can_revive=revive and '1' or '0';"
        "if not revive then local names={};"
        "local box_ok,box=pcall(function() return g.bounding_box end);"
        "if box_ok and box then for _,e in pairs(s.find_entities_filtered{area=box}) do "
        "if e.valid and e~=g and e.type~='character' and "
        "e.type~='construction-robot' and e.type~='logistic-robot' then "
        "local name=e.type=='entity-ghost' and e.ghost_name or e.name;"
        "names[#names+1]=string.format('%s@%.1f,%.1f',name,e.position.x,e.position.y) "
        "end end end;table.sort(names);"
        "if #names>8 then for i=#names,9,-1 do table.remove(names,i) end end;"
        "if #names>0 then overlaps=table.concat(names,'~') end end end;"
        "local proto=g.ghost_prototype;"
        "local item=proto.items_to_place_this and proto.items_to_place_this[1];"
        "if item then item_name=item.name;need=tostring(item.count or 1) end;"
        "local covered='-';local assigned='-';local cargo='-';"
        "local ok,networks=pcall(function() "
        "return s.find_logistic_networks_by_construction_area(g.position,f) end);"
        "if not ok or not networks then reason='construction_coverage_unknown' "
        "elseif #networks==0 then covered='0';reason='out_of_construction_range' else "
        "covered='1';if #networks==1 then netid=tostring(networks[1].network_id or '-') end;"
        "local all_bots,free_bots,most_stock=0,0,0;"
        "for _,network in pairs(networks) do "
        "local total_ok,total=pcall(function() return network.all_construction_robots end);"
        "all_bots=all_bots and total_ok and type(total)=='number' and all_bots+total;"
        "local free_ok,n=pcall(function() return network.available_construction_robots end);"
        "free_bots=free_bots and free_ok and type(n)=='number' and free_bots+n;"
        "if item then local have_ok,have=pcall(function() return network.get_item_count(item.name) end);"
        "most_stock=most_stock and have_ok and type(have)=='number' and math.max(most_stock,have) end end;"
        "if all_bots then bots=tostring(all_bots) end;"
        "if free_bots then free=tostring(free_bots) end;"
        "if item and most_stock then stock=tostring(most_stock) end;"
        "if all_bots==0 then reason='no_construction_robots' "
        "elseif item and most_stock and most_stock < (item.count or 1) then "
        "reason='missing_material:'..item_name..':'..need..':'..stock "
        "elseif revive_ok and not revive then reason='placement_blocked' "
        "elseif free_bots==0 then reason='no_available_construction_robots' end;"
        + order_evidence + "end;"
        "out[#out+1]=string.format('%.6f|%.6f|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s',"
        "g.position.x,g.position.y,g.ghost_name,reason,netid,bots,free,item_name,"
        "need,stock,can_revive,overlaps,covered,assigned,cargo,dir,gtype) end;"
        "rcon.print(table.concat(out,';'))"
    )
    raw = _sc(client, lua)
    records: list[dict[str, object]] = []
    for record in raw.split(";"):
        fields = record.split("|")
        if len(fields) not in {4, 10, 12, 13, 15, 16, 17}:
            continue
        try:
            position = (float(fields[0]), float(fields[1]))
        except ValueError:
            continue
        reason = fields[3]
        detail: dict[str, object] = {
            "position": position,
            "entity": fields[2],
            "reason": reason,
        }
        if len(fields) >= 10:
            numeric_fields = {
                "network_id": fields[4],
                "construction_robots": fields[5],
                "available_construction_robots": fields[6],
                "required": fields[8],
                "network_item_count": fields[9],
            }
            for key, value in numeric_fields.items():
                if value != "-":
                    try:
                        detail[key] = int(value)
                    except ValueError:
                        pass
            if fields[7] != "-":
                detail["item"] = fields[7]
        if len(fields) >= 12:
            if fields[10] in {"0", "1"}:
                detail["can_revive"] = fields[10] == "1"
            if fields[11] != "-":
                detail["overlap_entities"] = fields[11].split("~")
        if len(fields) >= 13:
            detail["construction_covered"] = {"0": False, "1": True}.get(fields[12])
        if len(fields) >= 15:
            for key, value in zip(("assigned_bots", "items_in_transit"), fields[13:15], strict=True):
                if value.isdigit():
                    detail[key] = int(value)
        if len(fields) >= 16 and fields[15] in _CARDINAL_DIRECTIONS:
            detail["direction"] = fields[15]
        if len(fields) >= 17 and fields[16] != "-":
            detail["ghost_type"] = fields[16]
        if reason.startswith("missing_material:"):
            _, item, required, available = reason.split(":", 3)
            detail.update({
                "item": item,
                "required": int(required),
                "available": int(available),
            })
        records.append(detail)
    return records


def area_entity_records(
    client: RconClient, surface: str, force: str,
    min_point: Point, max_point: Point,
) -> list[dict[str, object]]:
    """Return bounded placement evidence, including ghosts and tile ghosts."""
    lua = (
        "local s=game.surfaces['" + surface + "'];local out={};"
        "local area={{" + str(min_point[0]) + "," + str(min_point[1]) + "},"
        "{" + str(max_point[0]) + "," + str(max_point[1]) + "}};"
        "for _,e in pairs(s.find_entities_filtered{area=area}) do "
        "if e.type~='character' and e.type~='resource' then "
        "local ghost='';local tile='';"
        "if e.type=='entity-ghost' then ghost=e.ghost_name or '' end;"
        "if e.type=='tile-ghost' then tile=e.ghost_name or '' end;"
        "local decon=false;local okd,d=pcall(function() return e.to_be_deconstructed() end);"
        "if okd then decon=d and true or false end;"
        "out[#out+1]=table.concat({e.name,e.type,(e.force and e.force.name or 'neutral'),"
        "string.format('%.3f',e.position.x),string.format('%.3f',e.position.y),"
        "ghost,tile,tostring(decon)},'|') end end;"
        "rcon.print(table.concat(out,';'))"
    )
    records: list[dict[str, object]] = []
    for raw in _sc(client, lua).split(";"):
        if not raw:
            continue
        fields = raw.split("|", 7)
        if len(fields) != 8:
            continue
        records.append({
            "name": fields[0],
            "type": fields[1],
            "force": fields[2],
            "position": (float(fields[3]), float(fields[4])),
            "ghost_name": fields[5] or None,
            "tile_name": fields[6] or None,
            "deconstructed": fields[7].lower() == "true",
            "is_ghost": fields[1] in {"entity-ghost", "tile-ghost"},
        })
    return records


def deconstruction_tiles(
    client: RconClient, surface: str, min_point: Point, max_point: Point,
) -> set[tuple[int, int]]:
    """Tiles covered by an entity with a pending deconstruction order."""
    lua = (
        "local s=game.surfaces['" + surface + "'];local out={};"
        "local area={{" + str(min_point[0]) + "," + str(min_point[1]) + "},"
        "{" + str(max_point[0]) + "," + str(max_point[1]) + "}};"
        "for _,e in pairs(s.find_entities_filtered{area=area}) do "
        "local ok,d=pcall(function() return e.to_be_deconstructed() end);"
        "if ok and d then local b=e.bounding_box;"
        "for x=math.floor(b.left_top.x),math.ceil(b.right_bottom.x)-1 do "
        "for y=math.floor(b.left_top.y),math.ceil(b.right_bottom.y)-1 do "
        "out[#out+1]=x..','..y end end end end;"
        "rcon.print(table.concat(out,';'))"
    )
    tiles: set[tuple[int, int]] = set()
    for pair in _sc(client, lua).split(";"):
        if not pair:
            continue
        x, _, y = pair.partition(",")
        tiles.add((int(x), int(y)))
    return tiles


@dataclass(frozen=True, slots=True)
class TransportOccupancyObservation:
    """One bounded live fact plus transport-specific endpoint metadata."""

    occupant: Occupant
    position: Point | None = None
    underground_type: str | None = None


@dataclass(frozen=True, slots=True)
class TransportOccupancySnapshot:
    """Planner-ready occupancy without discarding richer live belt facts."""

    occupancy: RouteOccupancy
    observations: tuple[TransportOccupancyObservation, ...]


_TRANSPORT_LIVE_CATEGORIES = frozenset({
    "live_entity", "entity_ghost", "tile_ghost", "terrain",
    "deconstruction_order",
})
_TRANSIENT_TRANSPORT_ENTITY_TYPES = frozenset({
    "logistic-robot", "construction-robot", "combat-robot",
})
_CARDINAL_DIRECTIONS = frozenset({"north", "east", "south", "west"})
_UNDERGROUND_TYPES = frozenset({"input", "output"})


def transport_occupancy_snapshot(
    client: RconClient,
    surface: str,
    min_point: Point,
    max_point: Point,
    *,
    exact_identities: Mapping[
        tuple[str, str, float, float], OccupantIdentity
    ] | None = None,
    pending_claims: Sequence[Occupant] = (),
    district_reservations: Sequence[Occupant] = (),
    interfaces: Sequence[Occupant] = (),
) -> TransportOccupancySnapshot:
    """Observe typed route occupancy inside exactly one requested area.

    Live force and prototype membership never imply planner ownership. An
    identity is attached only when the caller supplies an exact category,
    prototype, and entity-centre key. Pending plans, reservations, and legal
    endpoint interfaces are supplied separately because none are discoverable
    from an arbitrary live entity.
    """
    lua = (
        "local s=game.surfaces['" + surface + "'];local out={};"
        "local area={{" + str(min_point[0]) + "," + str(min_point[1]) + "},{"
        + str(max_point[0]) + "," + str(max_point[1]) + "}};"
        "local dirs={[defines.direction.north]='north',"
        "[defines.direction.east]='east',[defines.direction.south]='south',"
        "[defines.direction.west]='west'};"
        "local function emit(category,e,name) local b=e.bounding_box;local tiles={};"
        "for x=math.floor(b.left_top.x),math.ceil(b.right_bottom.x)-1 do "
        "for y=math.floor(b.left_top.y),math.ceil(b.right_bottom.y)-1 do "
        "tiles[#tiles+1]=x..','..y end end;"
        "local underground='';if e.type=='underground-belt' or "
        "(e.type=='entity-ghost' and e.ghost_type=='underground-belt') then "
        "local oku,u=pcall(function() return e.belt_to_ground_type end);"
        "if oku and u then underground=tostring(u) end end;"
        "out[#out+1]=table.concat({category,name,dirs[e.direction] or '',"
        "underground,string.format('%.3f',e.position.x),"
        "string.format('%.3f',e.position.y),table.concat(tiles,':')},'|') end;"
        "for _,e in pairs(s.find_entities_filtered{area=area}) do "
        "if e.type~='character' and e.type~='resource' and "
        "e.type~='logistic-robot' and e.type~='construction-robot' and "
        "e.type~='combat-robot' then "
        "local category='live_entity';local name=e.name;"
        "if e.type=='entity-ghost' then category='entity_ghost';name=e.ghost_name "
        "elseif e.type=='tile-ghost' then category='tile_ghost';name=e.ghost_name end;"
        "emit(category,e,name or e.name);"
        "local okd,d=pcall(function() return e.to_be_deconstructed() end);"
        "if okd and d then emit('deconstruction_order',e,name or e.name) end end end;"
        "for _,t in pairs(s.find_tiles_filtered{area=area,collision_mask='water_tile'}) do "
        "out[#out+1]=table.concat({'terrain',t.name,'','','','',"
        "t.position.x..','..t.position.y},'|') end;"
        "rcon.print(table.concat(out,';'))"
    )
    observations: list[TransportOccupancyObservation] = []
    for index, raw_record in enumerate(_sc(client, lua).split(";"), start=1):
        if not raw_record:
            continue
        fields = raw_record.split("|", 6)
        if len(fields) != 7:
            raise TelemetryError(
                f"malformed transport occupancy record {index}: {raw_record!r}",
            )
        category, name, direction, underground, raw_x, raw_y, raw_tiles = fields
        # Flying robots have no stable collision footprint and can cross an
        # arbitrary route between the survey and the next tick. The Lua query
        # excludes them; keep this parser guard for an older/stale mod reply.
        if name in _TRANSIENT_TRANSPORT_ENTITY_TYPES:
            continue
        if category not in _TRANSPORT_LIVE_CATEGORIES:
            raise TelemetryError(
                f"unknown transport occupancy category in record {index}: {category!r}",
            )
        if direction and direction not in _CARDINAL_DIRECTIONS:
            raise TelemetryError(
                f"invalid transport occupancy direction in record {index}: {direction!r}",
            )
        if underground and underground not in _UNDERGROUND_TYPES:
            raise TelemetryError(
                f"invalid underground endpoint type in record {index}: {underground!r}",
            )
        try:
            tiles = frozenset(
                (int(pair.split(",", 1)[0]), int(pair.split(",", 1)[1]))
                for pair in raw_tiles.split(":") if pair
            )
        except (ValueError, IndexError) as exc:
            raise TelemetryError(
                f"malformed transport footprint in record {index}: {raw_tiles!r}",
            ) from exc
        if not tiles:
            raise TelemetryError(
                f"empty transport footprint in record {index}: {raw_record!r}",
            )
        position: Point | None = None
        identity = None
        if category != "terrain":
            try:
                position = (float(raw_x), float(raw_y))
            except ValueError as exc:
                raise TelemetryError(
                    f"malformed transport entity centre in record {index}: "
                    f"{raw_x!r},{raw_y!r}",
                ) from exc
            if not all(math.isfinite(value) for value in position):
                raise TelemetryError(
                    f"non-finite transport entity centre in record {index}: {position!r}",
                )
            identity = (exact_identities or {}).get(
                (category, name, position[0], position[1]),
            )
        occupant = Occupant(
            category=category,
            tiles=tiles,
            name=name or None,
            direction=direction or None,
            underground_type=underground or None,
            identity=identity,
        )
        observations.append(TransportOccupancyObservation(
            occupant=occupant,
            position=position,
            underground_type=underground or None,
        ))

    supplied = (
        ("pending-plan claim", "pending_plan", pending_claims),
        ("district-reservation claim", "district_reservation", district_reservations),
    )
    for label, expected, claims in supplied:
        for claim in claims:
            if claim.category != expected:
                raise TelemetryError(
                    f"{label} has category {claim.category!r}, expected {expected!r}",
                )
            if claim.identity is None:
                raise TelemetryError(f"{label} requires an exact planner identity")
            observations.append(TransportOccupancyObservation(occupant=claim))
    for interface in interfaces:
        if interface.category not in {"source_interface", "destination_interface"}:
            raise TelemetryError(
                "transport interface claim must be source_interface or "
                f"destination_interface, got {interface.category!r}",
            )
        if interface.identity is None:
            raise TelemetryError("transport interface requires an exact planner identity")
        observations.append(TransportOccupancyObservation(occupant=interface))

    observations.sort(key=lambda item: (
        item.occupant.category,
        item.occupant.name or "",
        item.occupant.direction or "",
        item.position or (float("-inf"), float("-inf")),
        tuple(sorted(item.occupant.tiles)),
        item.occupant.identity.district_id if item.occupant.identity else "",
        item.occupant.identity.entity_id if item.occupant.identity else "",
    ))
    return TransportOccupancySnapshot(
        occupancy=RouteOccupancy(tuple(item.occupant for item in observations)),
        observations=tuple(observations),
    )


def available_items(client: RconClient, surface: str, force: str) -> dict[str, int]:
    """Everything the force is holding in containers on this surface.

    This broad observation includes requester/buffer work-in-progress and is
    suitable for production progress and total-stock diagnostics. New
    construction and consumers must use ``transferable_items`` instead;
    requester-held ingredients cannot fund another project.
    """
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];local t={};"
        "for _,c in pairs(s.find_entities_filtered{force=f,type={'container','logistic-container'}}) do "
        "local inv=c.get_inventory(defines.inventory.chest);"
        "if inv then for _,it in pairs(inv.get_contents()) do "
        "t[it.name]=(t[it.name] or 0)+it.count end end end;"
        "local o={};for n,c in pairs(t) do o[#o+1]=n..'='..c end;rcon.print(table.concat(o,','))"
    )
    raw = _sc(client, lua)
    if not raw:
        return {}
    return _parse_stock_counts(raw)


def transferable_items(
    client: RconClient, surface: str, force: str,
) -> dict[str, int]:
    """Stock that can fund a new consumer or construction project.

    Requester and buffer inventories are work-in-progress already assigned to
    another consumer. Counting them as free stock let a finite fast-inserter
    cell pull every regular inserter into its requester while the refinery
    preflight continued to report those same items as a valid construction
    budget. Ordinary, passive-provider, and storage containers remain
    transferable: the controller can publish ordinary-container stock through
    a stage provider when the target network needs it.
    """
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local t={};"
        "for _,c in pairs(s.find_entities_filtered{"
        "type={'container','logistic-container'},force=f}) do "
        "local mode=nil;pcall(function() mode=c.prototype.logistic_mode end);"
        "if mode==nil or mode=='passive-provider' or mode=='storage' then "
        "local inv=c.get_inventory(defines.inventory.chest);"
        "if inv then for _,it in pairs(inv.get_contents()) do "
        "t[it.name]=(t[it.name] or 0)+it.count end end end end;"
        "local o={};for n,c in pairs(t) do o[#o+1]=n..'='..c end;"
        "rcon.print(table.concat(o,','))"
    )
    raw = _sc(client, lua)
    if not raw:
        return {}
    return _parse_stock_counts(raw)


def placed_entity_count(client: RconClient, surface: str, force: str, name: str) -> int:
    """Built entities named ``name`` on the surface (ghosts excluded)."""
    raw = _sc(client, (
        "local s=game.surfaces['" + surface + "'];"
        "rcon.print(s.count_entities_filtered{name='" + name + "',force='" + force + "'})"
    ))
    try:
        return int(str(raw).strip() or 0)
    except ValueError:
        return 0


def transferable_item_count(
    client: RconClient, surface: str, force: str, item: str,
) -> int:
    """Items an emergency stage provider may relocate without stealing WIP.

    ``available_items`` intentionally counts every force-owned chest because it
    is the construction budget.  Stage delivery is narrower: requester and
    buffer contents already belong to an active consumer, so ``transfer_stock``
    only draws from ordinary, passive-provider, and storage containers.  Use
    the same source contract before placing a temporary destination chest.
    """
    return transferable_items(client, surface, force).get(item, 0)


def roboports_needing_power(
    client: RconClient, surface: str, force: str,
) -> list[tuple[Point, str]]:
    """Built roboports that cannot yet provide reliable construction/logistics."""
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local names={};for k,v in pairs(defines.entity_status) do names[v]=k end;"
        "local powered={};for _,g in pairs(s.find_entities_filtered{type={"
        "'electric-energy-interface','generator','solar-panel','burner-generator',"
        "'fusion-generator'}}) do local ok,id=pcall(function() return g.electric_network_id end);"
        "if ok and id then powered[id]=true end end;"
        "local out={};for _,e in pairs(s.find_entities_filtered{name='roboport',force=f}) do "
        "local status=names[e.status];local ok,id=pcall(function() return e.electric_network_id end);"
        "if status=='no_power' or (status=='low_power' and not (ok and id and powered[id])) then "
        "out[#out+1]=e.position.x..','..e.position.y..','..status end end;"
        "rcon.print(table.concat(out,';'))"
    )
    raw = _sc(client, lua)
    result = []
    for record in raw.split(";"):
        if record:
            x, y, status = record.split(",")
            result.append(((float(x), float(y)), status))
    return result

def roboport_positions(client: RconClient, surface: str, force: str) -> list[Point]:
    """Every built roboport position for the force, in one round trip."""
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local out={};for _,e in pairs(s.find_entities_filtered{name='roboport',force=f}) do "
        "out[#out+1]=string.format('%.2f %.2f',e.position.x,e.position.y) end;"
        "rcon.print(table.concat(out,';'))"
    )
    raw = _sc(client, lua)
    if not raw:
        return []
    return [tuple(float(v) for v in record.split()) for record in raw.split(";")]


def confirmed_construction_positions(
    client: RconClient, surface: str, force: str, positions: Sequence[Point],
) -> set[Point]:
    """Require native construction coverage by a network with a powered, built port in range."""
    confirmed = set()
    for start in range(0, len(positions), 96):
        batch = positions[start:start + 96]
        literal = ",".join(f"{{{float(x)},{float(y)}}}" for x, y in batch)
        reply = _sc(client, (
            f"local s=game.surfaces[{lua_string(surface)}];local f=game.forces[{lua_string(force)}];"
            "local ports=s.find_entities_filtered{name='roboport',force=f};local out={};"
            "for i,p in ipairs({" + literal + "}) do local ids={};out[i]='0';"
            "for _,n in pairs(s.find_logistic_networks_by_construction_area(p,f) or {}) do "
            "ids[n.network_id]=true end;"
            "for _,e in pairs(ports) do local n=e.logistic_network;local r=e.prototype.construction_radius;"
            "if n and ids[n.network_id] and e.energy>0 and math.abs(p[1]-e.position.x)<=r "
            "and math.abs(p[2]-e.position.y)<=r then out[i]='1' break end end end;"
            "rcon.print(table.concat(out))"
        ))
        if len(reply) != len(batch) or set(reply) - {"0", "1"}:
            raise TelemetryError("incomplete native construction coverage")
        confirmed.update(p for p, bit in zip(batch, reply, strict=True) if bit == "1")
    return confirmed


def roboport_ghost_positions(
    client: RconClient, surface: str, force: str,
) -> list[Point]:
    """Every pending force-owned roboport ghost, in one round trip.

    Coverage planning must see these separately from built ports: a ghost does
    not provide service yet, but forgetting it exists lets a concurrent stage
    request place a second port a few tiles away from the first wave.
    """
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local out={};for _,e in pairs(s.find_entities_filtered{"
        "type='entity-ghost',ghost_name='roboport',force=f}) do "
        "out[#out+1]=string.format('%.2f %.2f',e.position.x,e.position.y) end;"
        "rcon.print(table.concat(out,';'))"
    )
    raw = _sc(client, lua)
    if not raw:
        return []
    return [tuple(float(v) for v in record.split()) for record in raw.split(";")]


class TelemetryError(RuntimeError):
    """A live survey failed to provide usable readback."""


#: Malformed stock-response chunks skipped instead of killing the run.
#: 2026-09-04: a loan-record tail ('250|39.5|32.5|assembling-machine-1')
#: arrived glued into an available_items response and ended a run on a bare
#: ValueError. Prototype names and counts have strict shapes, so a chunk that
#: is not exactly name=integer cannot be real stock; the next survey
#: re-reads it. Retained (capped) for post-run diagnosis.
_MALFORMED_STOCK_CHUNKS: list[str] = []
_MALFORMED_STOCK_CHUNK_LIMIT = 32


def _note_malformed_stock_chunk(chunk: str) -> None:
    _MALFORMED_STOCK_CHUNKS.append(chunk)
    del _MALFORMED_STOCK_CHUNKS[:-_MALFORMED_STOCK_CHUNK_LIMIT]


def _parse_stock_counts(raw: str) -> dict[str, int]:
    """Parse name=count responses, skipping garbled chunks, never raising."""
    counts: dict[str, int] = {}
    for pair in raw.split(","):
        if not pair:
            continue
        name, sep, count = pair.partition("=")
        if not sep or not name:
            _note_malformed_stock_chunk(pair)
            continue
        try:
            counts[name] = int(count)
        except ValueError:
            _note_malformed_stock_chunk(pair)
    return counts


def belt_underground_reach(client: RconClient, belt_type: str) -> int:
    """Live maximum entrance-to-exit distance for one selected belt tier."""
    lua = (
        "local p=prototypes.entity['" + belt_type + "'];"
        "if not p then rcon.print('INVALID|missing-prototype') return end;"
        "local ok,v=pcall(function() return p.max_underground_distance or "
        "(p.related_underground_belt and p.related_underground_belt.max_underground_distance) end);"
        "if not ok or type(v)~='number' then "
        "rcon.print('INVALID|max_underground_distance-unavailable') return end;"
        "if v~=v or v==math.huge or v==-math.huge or v<=0 then "
        "rcon.print('INVALID|max_underground_distance|'..tostring(v)) return end;"
        "rcon.print(tostring(v))"
    )
    raw = _sc(client, lua)
    try:
        value = float(raw)
    except ValueError as exc:
        raise TelemetryError(
            f"invalid underground reach for {belt_type!r}: {raw!r}",
        ) from exc
    if not math.isfinite(value) or value <= 0 or not value.is_integer():
        raise TelemetryError(
            f"invalid underground reach for {belt_type!r}: {raw!r}",
        )
    return int(value)


def _network_generation_kw_impl(
    client: RconClient, surface: str, force: str, near: Point,
    *, include_solar: bool,
) -> float | None:
    """Combined generation capacity (kW) of the electric network nearest
    `near`, or None when no electric pole defines that network.

    Factorio 2.1 energy rates are joules per tick for both entity EEI
    power_production and prototype get_max_energy_production(). Multiply by
    60/1000 for kW. A 10 MW EEI reports 166666.67 J/tick, a standard solar panel
    1000 J/tick, and an engine 15000 J/tick. Accumulators are storage only.
    """
    types = _GENERATOR_TYPES if include_solar else _GENERATOR_TYPES.replace(",'solar-panel'", "")
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local nx,ny=" + str(near[0]) + "," + str(near[1]) + ";"
        "local best=nil;local bd=1e18;"
        "for _,e in pairs(s.find_entities_filtered{type='electric-pole',force=f}) do "
        "local d=(e.position.x-nx)^2+(e.position.y-ny)^2;if d<bd then bd=d;best=e end end;"
        "if not best then rcon.print('NONE') return end;"
        "local ok,net=pcall(function() return best.electric_network_id end);"
        "if not ok or net==nil then rcon.print('NONE') return end;"
        "local total=0;"
        "for _,g in pairs(s.find_entities_filtered{force=f,type={" + types + "}}) do "
        "local okid,id=pcall(function() return g.electric_network_id end);"
        "if okid and id==net then "
        "local kw=nil;"
        "if g.type=='electric-energy-interface' then "
        "local okw,w=pcall(function() return g.power_production end);"
        "if okw and type(w)=='number' and w==w and w~=math.huge and w~=-math.huge "
        "then kw=w*60/1000 elseif okw and type(w)=='number' then "
        "rcon.print('INVALID|'..g.type..'|'..g.name..'|'..g.position.x..','"
        "..g.position.y..'|power_production|'..tostring(w)) return end end;"
        "if kw==nil then "
        "local okp,p=pcall(function() return g.prototype.get_max_energy_production() end);"
        "if okp and type(p)=='number' and p==p and p~=math.huge and p~=-math.huge "
        "then kw=p*60/1000 elseif okp and type(p)=='number' then "
        "rcon.print('INVALID|'..g.type..'|'..g.name..'|'..g.position.x..','"
        "..g.position.y..'|get_max_energy_production|'..tostring(p)) return end end;"
        "if kw==nil then rcon.print('INVALID|'..g.type..'|'..g.name..'|'"
        "..g.position.x..','..g.position.y..'|generation|unavailable') return end;"
        "total=total+kw end end;"
        "rcon.print(tostring(math.floor(total*10+0.5)/10))"
    )
    raw = _sc(client, lua)
    if raw == "NONE":
        return None
    if raw.startswith("INVALID|"):
        raise TelemetryError(f"non-finite or unavailable generation survey: {raw}")
    try:
        value = float(raw)
    except ValueError as exc:
        raise TelemetryError(f"malformed generation survey: {raw!r}") from exc
    if not math.isfinite(value) or value < 0:
        raise TelemetryError(f"invalid generation survey value: {value}")
    return value


def network_generation_kw(
    client: RconClient, surface: str, force: str, near: Point,
) -> float | None:
    """Nameplate generation including solar. See network_firm_generation_kw
    before using this to license night-time-sensitive decisions."""
    return _network_generation_kw_impl(
        client, surface, force, near, include_solar=True,
    )


def network_firm_generation_kw(
    client: RconClient, surface: str, force: str, near: Point,
) -> float | None:
    """Generation capacity (kW) EXCLUDING solar panels on the nearest network.

    Live evidence 2026-08-23: a standard solar panel reports 1000 J/tick (60 kW)
    nameplate while producing nothing after dusk -- with zero accumulators
    the whole base still depends on its firm interface every night.
    Night-survivable capacity is FIRM capacity; licensing placement bursts
    against daylight nameplate browns out after sundown."""
    return _network_generation_kw_impl(
        client, surface, force, near, include_solar=False,
    )


def network_accumulator_storage_mj(
    client: RconClient, surface: str, force: str, near: Point,
) -> float | None:
    """Maximum accumulator energy on the nearest pole's electric network."""
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local nx,ny=" + str(near[0]) + "," + str(near[1]) + ";"
        "local best,bd=nil,1e18;"
        "for _,e in pairs(s.find_entities_filtered{type='electric-pole',force=f}) do "
        "local d=(e.position.x-nx)^2+(e.position.y-ny)^2;if d<bd then bd=d;best=e end end;"
        "if not best then rcon.print('NONE') return end;"
        "local ok,net=pcall(function() return best.electric_network_id end);"
        "if not ok or net==nil then rcon.print('NONE') return end;"
        "local mj=0;"
        "for _,a in pairs(s.find_entities_filtered{name='accumulator',force=f}) do "
        "local okid,id=pcall(function() return a.electric_network_id end);"
        "if okid and id==net then "
        "local joules=nil;"
        "local okb,b=pcall(function() return a.prototype.buffer_capacity end);"
        "if okb and type(b)=='number' and b==b and b~=math.huge and b~=-math.huge "
        "then joules=b elseif okb and type(b)=='number' then "
        "rcon.print('INVALID|'..a.type..'|'..a.name..'|'..a.position.x..','"
        "..a.position.y..'|buffer_capacity|'..tostring(b)) return end;"
        "if joules==nil then "
        "local oke,e=pcall(function() return a.electric_buffer_size end);"
        "if oke and type(e)=='number' and e==e and e~=math.huge and e~=-math.huge "
        "then joules=e elseif oke and type(e)=='number' then "
        "rcon.print('INVALID|'..a.type..'|'..a.name..'|'..a.position.x..','"
        "..a.position.y..'|electric_buffer_size|'..tostring(e)) return end end;"
        "if joules==nil then rcon.print('INVALID|'..a.type..'|'..a.name..'|'"
        "..a.position.x..','..a.position.y..'|storage|unavailable') return end;"
        "mj=mj+joules/1000000 end end;"
        "rcon.print(tostring(math.floor(mj*1000+0.5)/1000))"
    )
    raw = _sc(client, lua)
    if raw == "NONE":
        return None
    try:
        value = float(raw)
    except ValueError as exc:
        raise TelemetryError(f"malformed accumulator-storage survey: {raw!r}") from exc
    if not math.isfinite(value) or value < 0:
        raise TelemetryError(f"invalid accumulator-storage value: {value}")
    return value


def drill_drop_belt_tile(
    client: RconClient, surface: str, ore_output: Point,
) -> Point:
    """The belt tile beside a drill drop column nearest `ore_output`.

    The output tile can be the UPSTREAM tail of the mine belt -- on eastbound
    rows nothing ever passes it, and an intake there waits for source items
    forever (live run 8: 86 frozen ore east of a starving intake). A tile
    beside a drill's drop column receives ore by construction. Raises
    ValueError when no drill/belt pairing exists near the row."""
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local ox,oy=" + str(ore_output[0]) + "," + str(ore_output[1]) + ";"
        "local best=nil;local bd=1e18;"
        "for _,d in pairs(s.find_entities_filtered{type='mining-drill'}) do "
        "if math.abs(d.position.y-oy)<=1.5 then "
        "for _,b in pairs(s.find_entities_filtered{type='transport-belt',"
        "area={{d.position.x-1,oy-0.5},{d.position.x+1,oy+0.5}}}) do "
        "local dist=math.abs(b.position.x-ox);"
        "if dist<bd then bd=dist;best=b.position end end end end;"
        "if not best then rcon.print('NONE') return end;"
        "rcon.print(best.x..' '..best.y)"
    )
    raw = _sc(client, lua)
    parts = raw.split()
    if len(parts) != 2:
        raise ValueError(f"no drill drop column near the {surface} belt row")
    return (float(parts[0]), float(parts[1]))


def chained_clear_spots(
    client: RconClient, surface: str,
    placements: Sequence[tuple[str, int]], start: Point,
    *, step_radius: float = 6.0,
) -> list[tuple[str, float, float]]:
    """Non-colliding centres for a compact cluster of prototypes.

    Each unit is placed within `step_radius` of the previous one, so the
    cluster stays contiguous -- solar arrays must sit inside their own supply
    pole's area, not scattered around it. Returns (name, x, y) triples; fewer
    than requested when the terrain runs out.

    Spots must also be DISTINCT: live run 2026-08-22 22:27 showed
    find_non_colliding_position returning the cursor tile itself whenever that
    tile is still clear, so an eight-panel array collapsed onto one tile (mod
    report attempted=9 placed=2 already_present=7 ok=true) and the base kept
    running on its starved grid. Probed duplicates now walk the cursor off the
    taken tile before the next search.
    """
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local cur={" + str(start[0]) + "," + str(start[1]) + "};"
        "local out={};"
        "local used={};"
        "local function spot_key(x,y) return string.format('%.2f|%.2f',x,y) end;"
        "local wanted={"
        + ",".join(
            "{'" + name + "'," + str(count) + "}"
            for name, count in placements
        )
        + "};"
        "for _,w in ipairs(wanted) do "
        "for i=1,w[2] do "
        "local p=s.find_non_colliding_position(w[1],cur," + str(step_radius) + ",0.5);"
        "local probes=0;"
        "while p and used[spot_key(p.x,p.y)] and probes<8 do "
        "probes=probes+1;"
        "cur={cur[1]+2.0*math.cos(probes),cur[2]+2.0*math.sin(probes)};"
        "p=s.find_non_colliding_position(w[1],cur," + str(step_radius) + ",0.5);"
        "end;"
        "if p then used[spot_key(p.x,p.y)]=true;out[#out+1]=w[1]..' '..p.x..' '..p.y;cur={p.x,p.y} end "
        "end end;"
        "rcon.print(table.concat(out,';'))"
    )
    raw = _sc(client, lua)
    spots: list[tuple[str, float, float]] = []
    for entry in raw.split(";"):
        parts = entry.split()
        if len(parts) == 3:
            spots.append((parts[0], float(parts[1]), float(parts[2])))
    return spots


def nearest_roboport(client: RconClient, surface: str, force: str, near: Point) -> Point | None:
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local nx,ny=" + str(near[0]) + "," + str(near[1]) + ";"
        "local best=nil;local bd=1e18;"
        "for _,e in pairs(s.find_entities_filtered{name='roboport',force=f}) do "
        "local d=(e.position.x-nx)^2+(e.position.y-ny)^2;if d<bd then bd=d;best=e.position end end;"
        "if not best then rcon.print('NONE') return end;"
        "rcon.print(best.x..' '..best.y)"
    )
    raw = _sc(client, lua)
    if raw == "NONE":
        return None
    x, y = raw.split()
    return (float(x), float(y))


def roboport_energy(
    client: RconClient, surface: str, force: str, near: Point,
) -> float | None:
    """Internal buffer energy (J) of the roboport at `near`, or None if absent.

    A fresh roboport lands at roughly half its 100 MJ buffer (live-verified)
    and draws megawatts while charging its internal batteries -- the transient
    that stacks into a production-killing spike when whole chains land at once.

    An unparseable reply also reads None: live run 29 lost the whole mission
    when one poll arrived truncated at the server and float() raised. The
    reading is advisory charge telemetry; a skipped sample just delays the
    next poll.
    """
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "for _,e in pairs(s.find_entities_filtered{name='roboport',force=f}) do "
        "if math.abs(e.position.x-" + str(near[0]) + ")<0.5 and "
        "math.abs(e.position.y-" + str(near[1]) + ")<0.5 then "
        "local ok,v=pcall(function() return e.energy end);"
        "if ok and type(v)=='number' then rcon.print(string.format('%.1f',v)) return end end end;"
        "rcon.print('NONE')"
    )
    raw = _sc(client, lua)
    if raw == "NONE":
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def occupied_tile_owner_records(
    client: RconClient, surface: str, min_point: Point, max_point: Point,
    *, include_resources: bool = False, acknowledged_ghosts: Sequence[tuple[str, float, float]] = (),
    ghost_force: str | None = None,
) -> list[tuple[tuple[int, int], tuple[str, float, float]]]:
    """Same survey as occupied_tiles (clutter/water excluded) but recording
    WHICH entity occupies each tile: name plus exact centre position.

    Tile arithmetic against declared footprint constants cannot classify a
    collision reliably -- a live bounding box can cover tiles the declared
    footprint never claims -- but an entity we PLANNED is identifiable by its
    exact centre no matter how wide its box surveys as. Omit only exact ghosts
    vouched for by the caller's acknowledged submission in this force."""
    exclude = ""
    if acknowledged_ghosts and ghost_force is not None:
        payload = [[name, *native_construction_position(name, x, y)] for name, x, y in acknowledged_ghosts]
        exclude = (
            "local function key(name,x,y) return string.format('%s|%.6f|%.6f',name,x,y) end;"
            "local owned={};for _,g in ipairs(helpers.json_to_table(" + json.dumps(json.dumps(payload)) + ")) do "
            "owned[key(g[1],g[2],g[3])]=true end;"
        )
    lua = (
        "local s=game.surfaces['" + surface + "'];local out={};"
        "local area={{" + str(min_point[0]) + "," + str(min_point[1]) + "},"
        "{" + str(max_point[0]) + "," + str(max_point[1]) + "}};"
        + exclude +
        "for _,e in pairs(s.find_entities_filtered{area=area}) do "
        "if " + ("" if include_resources else "e.type~='resource' and ")
        + ("not (e.type=='entity-ghost' and e.force.name==" + json.dumps(ghost_force)
           + " and owned[key(e.ghost_name,e.position.x,e.position.y)]) and " if exclude else "")
        + "e.type~='character' and "
        "e.type~='logistic-robot' and e.type~='construction-robot' and e.type~='combat-robot' and "
        "not (e.force and e.force.name=='neutral' and "
        "(e.type=='tree' or e.type=='simple-entity')) then "
        "local b=e.bounding_box;"
        "for x=math.floor(b.left_top.x),math.ceil(b.right_bottom.x)-1 do "
        "for y=math.floor(b.left_top.y),math.ceil(b.right_bottom.y)-1 do "
        "out[#out+1]=x..','..y..' '..e.name..' '..string.format('%.3f %.3f',"
        "e.position.x,e.position.y) end end end end;"
        "out[#out+1]='end';rcon.print(table.concat(out,';'))"
    )
    records = _sc(client, lua).split(";")
    if records.pop() != "end":
        raise TelemetryError("Incomplete infrastructure ownership survey")
    owners = []
    for record in records:
        tile, _, rest = record.partition(" ")
        name, _, centre = rest.partition(" ")
        cx, cy = centre.split()
        x, y = tile.split(",")
        owners.append(((int(x), int(y)), (name, float(cx), float(cy))))
    return owners


def occupied_tile_owners(
    client: RconClient, surface: str, min_point: Point, max_point: Point,
    *, include_resources: bool = False,
) -> dict[tuple[int, int], tuple[str, float, float]]:
    return dict(occupied_tile_owner_records(
        client, surface, min_point, max_point, include_resources=include_resources,
    ))


def pending_construction_items(
    client: RconClient, surface: str, force: str, *,
    exclude: Sequence[tuple[str, Point]] = (),
) -> dict[str, int]:
    """Remaining entity-ghost bill, optionally excluding an exact retried plan."""
    exclusions = ""
    if exclude:
        payload = json.dumps([[name, *native_construction_position(name, *position)] for name, position in exclude])
        exclusions = (
            "local excluded={};local function key(name,p) return name..':'.."
            "string.format('%.6f:%.6f',p.x,p.y) end;"
            "for _,p in pairs(helpers.json_to_table(" + json.dumps(payload) + ")) do "
            "excluded[key(p[1],{x=p[2],y=p[3]})]=true end;"
        )
    lua = (
        "local s=game.surfaces['" + surface + "'];local counts={};"
        + exclusions +
        "for _,g in pairs(s.find_entities_filtered{type='entity-ghost',force='" + force + "'}) do "
        + ("if not excluded[key(g.ghost_name,g.position)] then " if exclude else "") +
        "local items=g.ghost_prototype.items_to_place_this;local item=items and items[1];"
        "if item then counts[item.name]=(counts[item.name] or 0)+(item.count or 1) end "
        + ("end " if exclude else "") + "end;"
        "local out={};for name,count in pairs(counts) do out[#out+1]=name..'='..count end;"
        "rcon.print(table.concat(out,','))"
    )
    raw = _sc(client, lua)
    return {name: int(count) for name, count in (part.split('=') for part in raw.split(',') if part)}


def plan_construction_status(
    client: RconClient, surface: str, force: str, plan: Mapping,
    *, after_removals: bool = False,
) -> dict[str, dict[str, int]]:
    """Exact selected-plan placements: installed material, pending ghosts and unplaced work.

    Adapted from the queue branch's unbuilt_plan_items observation (0a50565), with tile support,
    duplicate-placement reconciliation and strict reply validation. A ghost is never delivered credit.
    """
    placements = {}
    removals = set()
    for phase in plan.get("phases", ()):
        for action in phase.get("actions", ()):
            kind = action.get("action_type")
            if after_removals and kind == "remove_entity":
                removals.add((False, action["entity"], action["position"]["x"], action["position"]["y"]))
            if kind not in {"place_entity", "place_ghost", "place_tile_ghost"}:
                continue
            tile = kind == "place_tile_ghost"
            name = action["tile" if tile else "entity"]
            x, y = action["position"]["x"], action["position"]["y"]
            if not tile:
                x, y = native_construction_position(name, x, y)
            placements[(tile, name, x, y)] = {"tile": tile, "name": name, "x": x, "y": y}
    states = _construction_placement_states(client, surface, force, list(placements.values()))
    result = {key: {} for key in ("required", "installed", "pending", "unplaced", "remaining")}
    for (key, action), state in zip(placements.items(), states, strict=True):
        if key in removals:
            # The executor destroys this exact entity or ghost before placing
            # the new one. Neither the old placement nor its item can pay.
            state = "unplaced"
        name = action["name"]
        for key in ("required", state) + (() if state == "installed" else ("remaining",)):
            result[key][name] = result[key].get(name, 0) + 1
    return result


def construction_entity_states(
    client: RconClient, surface: str, force: str,
    placements: Sequence[tuple[str, Point]],
) -> dict[tuple[str, Point], str]:
    """Return exact force-owned ghost or installed state for each placement."""
    targets = []
    for name, position in placements:
        x, y = native_construction_position(name, *position)
        targets.append({"tile": False, "name": name, "x": x, "y": y})
    states = _construction_placement_states(client, surface, force, targets)
    return dict(zip(placements, states, strict=True))


def construction_placement_states(
    client: RconClient, surface: str, force: str,
    placements: Sequence[tuple[bool, str, float, float]],
) -> dict[tuple[bool, str, float, float], str]:
    """Read exact entity and tile placements, keyed by the selected plan coordinates."""
    targets = []
    for tile, name, x, y in placements:
        if not tile:
            x, y = native_construction_position(name, x, y)
        targets.append({"tile": tile, "name": name, "x": x, "y": y})
    states = _construction_placement_states(client, surface, force, targets)
    return dict(zip(placements, states, strict=True))


def _construction_placement_states(
    client: RconClient, surface: str, force: str, placements: Sequence[dict],
) -> list[str]:
    if not placements:
        return []
    payload = json.dumps(placements, separators=(",", ":"), allow_nan=False)
    lua = (
        f"local s=game.surfaces[{json.dumps(surface)}];local f=game.forces[{json.dumps(force)}];"
        "local out={};for _,a in ipairs(helpers.json_to_table(" + json.dumps(payload) + ")) do "
        "local p={x=a.x,y=a.y};local state='unplaced';"
        "if a.tile then if s.get_tile(p).name==a.name then state='installed' "
        "elseif #s.find_entities_filtered{type='tile-ghost',ghost_name=a.name,position=p,force=f}>0 "
        "then state='pending' end else "
        "for _,e in pairs(s.find_entities_filtered{name=a.name,position=p,radius=0.05,force=f}) do "
        "if e.type~='entity-ghost' and math.abs(e.position.x-a.x)<0.01 "
        "and math.abs(e.position.y-a.y)<0.01 then state='installed';break end end;"
        "if state~='installed' then for _,g in pairs(s.find_entities_filtered{"
        "type='entity-ghost',ghost_name=a.name,position=p,radius=0.05,force=f}) do "
        "if math.abs(g.position.x-a.x)<0.01 and math.abs(g.position.y-a.y)<0.01 "
        "then state='pending';break end end end end;"
        "out[#out+1]=state end;rcon.print(helpers.table_to_json(out))"
    )
    try:
        states = json.loads(_sc(client, lua))
    except (ValueError, TypeError) as error:
        raise TelemetryError("unreadable selected-plan construction survey") from error
    if (not isinstance(states, list) or len(states) != len(placements)
            or any(state not in {"installed", "pending", "unplaced"} for state in states)):
        raise TelemetryError("incomplete selected-plan construction survey")
    return states


def stock_capped_mall_positions(client: RconClient, surface: str, force: str, recipe: str) -> list[Point]:
    """Real powered assemblers deliberately stopped by a satisfied item cap."""
    lua = (
        "local s=game.surfaces['" + surface + "'];local out={};"
        "for _,e in pairs(s.find_entities_filtered{type='assembling-machine',force='" + force + "'}) do "
        "local r=e.get_recipe();local b=e.get_control_behavior();"
        "if r and r.name=='" + recipe + "' and e.energy>0 and "
        "e.status==defines.entity_status.disabled_by_control_behavior and b and b.connect_to_logistic_network then "
        "local c=b.logistic_condition; c=c and (c.condition or c);"
        "local net=s.find_logistic_network_by_position(e.position,e.force);"
        "if c and c.first_signal and c.first_signal.name==r.name and c.comparator=='<' "
        "and c.constant and c.constant>0 and net and net.get_item_count(r.name)>=c.constant then "
        "out[#out+1]=e.position.x..':'..e.position.y end end end;"
        "rcon.print(table.concat(out,','))"
    )
    raw = _sc(client, lua)
    return [tuple(map(float, part.split(':'))) for part in raw.split(',') if part]


def pending_ghost_count(
    client: RconClient, surface: str, force: str,
) -> int:
    """Entity + tile ghosts outstanding for the force, whole surface.

    One cheap query used as a construction-progress signal: a falling count
    means bots are visibly building, so a repeated decision signature is
    patience rather than a livelock."""
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local n=s.count_entities_filtered{type='entity-ghost',force=f}"
        "+s.count_entities_filtered{type='tile-ghost',force=f};"
        "rcon.print(n)"
    )
    return int(_sc(client, lua))


def nearest_container(
    client: RconClient, surface: str, force: str, near: Point,
    names: Sequence[str] = ("passive-provider-chest", "steel-chest"),
    *, max_distance: float | None = None,
) -> Point | None:
    """Nearest output chest to a line's machines.

    A pre-existing line is only usable as an ingredient source if its
    collection chest can be found; find_line reports machines, not chests.
    """
    literal = ",".join("'" + n + "'" for n in names)
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local nx,ny=" + str(near[0]) + "," + str(near[1]) + ";local best;local bd=1e18;"
        "for _,e in pairs(s.find_entities_filtered{name={" + literal + "},force=f}) do "
        "local d=(e.position.x-nx)^2+(e.position.y-ny)^2;"
        "if d<bd then bd=d;best=e.position end end;"
        "if not best then rcon.print('NONE') return end;rcon.print(best.x..' '..best.y)"
    )
    raw = _sc(client, lua)
    if raw == "NONE":
        return None
    x, y = raw.split()
    position = (float(x), float(y))
    if max_distance is not None and math.dist(position, near) > max_distance:
        return None
    return position


def entity_statuses(
    client: RconClient, surface: str, positions: Sequence[Point],
) -> dict[Point, str]:
    """Decoded `.status` for many entities in ONE round trip.

    Diagnosis polls every machine in a stage repeatedly; one query per machine
    per poll was ~50ms each and scaled with stage size for no reason.
    """
    if not positions:
        return {}
    literal = ",".join("{" + str(p[0]) + "," + str(p[1]) + "}" for p in positions)
    lua = (
        "local s=game.surfaces['" + surface + "'];local out={};"
        "local names={};for k,v in pairs(defines.entity_status) do names[v]=k end;"
        "for i,p in ipairs({" + literal + "}) do "
        "local e=s.find_entities_filtered{position=p,radius=0.4,limit=1}[1];"
        "out[#out+1]=i..'='..(e and (names[e.status] or 'unknown') or 'missing') end;"
        "rcon.print(table.concat(out,','))"
    )
    raw = _sc(client, lua)
    statuses: dict[Point, str] = {}
    for pair in raw.split(","):
        if not pair:
            continue
        index, _, status = pair.partition("=")
        statuses[tuple(positions[int(index) - 1])] = status
    return statuses


def machine_input_shortages(
    client: RconClient, surface: str, force: str, recipe: str, positions: Sequence[Point],
) -> dict[str, int]:
    """Largest observed next-craft deficit per item across starved machines."""
    if not positions:
        return {}
    lua = f"""local s=game.surfaces[{lua_string(surface)}];
local f=game.forces[{lua_string(force)}];local expected={lua_string(recipe)};
local positions=helpers.json_to_table({lua_string(json.dumps(positions))});""" + """
local missing={}
for _,p in ipairs(positions) do
  for _,e in pairs(s.find_entities_filtered{position=p,radius=0.01,force=f,type={'assembling-machine','furnace'}}) do
    local r=e.get_recipe()
    local inv=e.get_inventory(defines.inventory.crafter_input or defines.inventory.assembling_machine_input)
    if r and inv and r.name==expected and
       (e.status==defines.entity_status.item_ingredient_shortage or e.status==defines.entity_status.no_ingredients) then
      for _,part in pairs(r.ingredients) do
        if part.type=='item' then
          local deficit=part.amount-inv.get_item_count(part.name)
          if deficit>0 then missing[part.name]=math.max(missing[part.name] or 0,deficit) end
        end
      end
    end
  end
end
rcon.print(helpers.table_to_json(missing))
"""
    missing = json.loads(_sc(client, lua))
    if missing == []:
        return {}
    if not isinstance(missing, dict) or any(type(n) is not int or n <= 0 for n in missing.values()):
        raise TelemetryError("Invalid machine input shortage readback")
    return missing


def progress_counters(
    client: RconClient, surface: str, positions: Sequence[Point],
) -> dict[Point, float]:
    """A per-machine number that MOVES while the machine is doing its job.

    Status alone cannot separate "correctly built and waiting for its first
    item" from "starved because the feed is broken" -- both read
    no_ingredients. Progress can: a machine that has produced anything, or is
    part-way through a craft, is demonstrably fed. Preferring an observation to
    a timer is also what keeps the health check independent of belt tier, route
    length and craft time, none of which a fixed grace window can track.

    `products_finished` (crafting machines) is monotonic; `mining_progress` and
    `crafting_progress` are cyclic, so callers must treat any CHANGE as
    progress rather than only an increase. Entities exposing none of these are
    omitted and stay judged on status alone.
    """
    if not positions:
        return {}
    literal = ",".join("{" + str(p[0]) + "," + str(p[1]) + "}" for p in positions)
    lua = (
        "local s=game.surfaces['" + surface + "'];local out={};"
        "for i,p in ipairs({" + literal + "}) do "
        "local e=s.find_entities_filtered{position=p,radius=0.4,limit=1}[1];"
        "if e then "
        "local v=nil;"
        "local ok,n=pcall(function() return e.products_finished end);"
        "if ok and n then v=n*1000 end;"
        "local ok2,m=pcall(function() return e.mining_progress end);"
        "if ok2 and m then v=(v or 0)+m end;"
        "local ok3,c=pcall(function() return e.crafting_progress end);"
        "if ok3 and c then v=(v or 0)+c end;"
        "if v then out[#out+1]=i..'='..string.format('%.4f',v) end "
        "end end;"
        "rcon.print(table.concat(out,','))"
    )
    raw = _sc(client, lua)
    counters: dict[Point, float] = {}
    for pair in raw.split(","):
        if not pair:
            continue
        index, _, value = pair.partition("=")
        counters[tuple(positions[int(index) - 1])] = float(value)
    return counters


def machine_health(
    client: RconClient, surface: str, positions: Sequence[Point],
) -> tuple[dict[Point, str], dict[Point, float]]:
    """Read machine status and progress for a whole stage in one RCON call."""
    if not positions:
        return {}, {}
    literal = ",".join("{" + str(p[0]) + "," + str(p[1]) + "}" for p in positions)
    lua = (
        "local s=game.surfaces['" + surface + "'];local out={};"
        "local names={};for k,v in pairs(defines.entity_status) do names[v]=k end;"
        "for i,p in ipairs({" + literal + "}) do "
        "local e=s.find_entities_filtered{position=p,radius=0.4,limit=1}[1];"
        "local status=e and (names[e.status] or 'unknown') or 'missing';local v='';"
        "if e then local n=nil;local ok,x=pcall(function() return e.products_finished end);"
        "if ok and x then n=x*1000 end;"
        "local ok2,y=pcall(function() return e.mining_progress end);"
        "if ok2 and y then n=(n or 0)+y end;"
        "local ok3,z=pcall(function() return e.crafting_progress end);"
        "if ok3 and z then n=(n or 0)+z end;"
        "if n then v=string.format('%.4f',n) end end;"
        "out[#out+1]=i..'='..status..'@'..v end;"
        "rcon.print(table.concat(out,','))"
    )
    statuses: dict[Point, str] = {}
    counters: dict[Point, float] = {}
    for pair in _sc(client, lua).split(","):
        if not pair:
            continue
        index, _, payload = pair.partition("=")
        status, _, value = payload.partition("@")
        position = tuple(positions[int(index) - 1])
        statuses[position] = status
        if value:
            counters[position] = float(value)
    return statuses, counters

def logistic_robot_speed(client: RconClient, force: str) -> float:
    """Tiles per second a logistic robot actually flies, research included.

    Prototype speed is per TICK and worker-robot-speed research multiplies it,
    so a base 0.05 becomes 14.1 tiles/s at a +3.7 modifier. Reading both live is
    the only way a delivery estimate stays right as research lands.
    """
    lua = (
        "local p=prototypes.entity['logistic-robot'];"
        "local f=game.forces['" + force + "'];"
        "rcon.print(p.speed*60*(1+f.worker_robots_speed_modifier))"
    )
    return float(_sc(client, lua))


def unpowered_entities(
    client: RconClient, surface: str, area: tuple[Point, Point],
) -> list[Point]:
    """Every non-generator entity inside `area` reading no_power, nearest-first.

    A stage's health cannot be judged from its machines alone. An inserter that
    moves the product is not a "machine", so a mining row whose pole supply area
    reaches the drills but stops one tile short of the output row reports every
    drill as fine while the output inserter sits dead and the belt backs up.

    Generation sources are excluded: a solar panel after dusk also reads
    no_power, and live runs 26-27 (2026-08-22) then classified it as an
    unpowered support entity and waited out every round for a generator to
    "charge". An idle source is physics, not a wiring defect; a genuinely
    starved grid is the generation-capacity observation's business.
    """
    (min_x, min_y), (max_x, max_y) = area
    lua = (
        "local s=game.surfaces['" + surface + "'];local out={};"
        "local gens={['solar-panel']=true,['generator']=true,['accumulator']=true,"
        "['reactor']=true,['electric-energy-interface']=true,"
        "['fusion-generator']=true,['burner-generator']=true};"
        "for _,e in pairs(s.find_entities_filtered{area={{" + str(min_x) + "," + str(min_y) + "},"
        "{" + str(max_x) + "," + str(max_y) + "}}}) do "
        "if e.status==defines.entity_status.no_power and not gens[e.type] then "
        "out[#out+1]=string.format('%s %.1f %.1f',e.name,e.position.x,e.position.y) end end;"
        "rcon.print(table.concat(out,';'))"
    )
    raw = _sc(client, lua)
    found: list[Point] = []
    for record in raw.split(";"):
        if not record:
            continue
        _name, x, y = record.rsplit(" ", 2)
        found.append((float(x), float(y)))
    return found


def logistic_network_ids(
    client: RconClient, surface: str, positions: Sequence[Point],
) -> dict[Point, int | None]:
    """Which logistic network serves each position, in ONE round trip.

    A coloured logistic chest (passive/active provider, requester, buffer,
    storage) only takes part in the logistic system while it stands inside a
    roboport's LOGISTIC supply area -- a radius of 25, less than half the
    construction radius of 55 that let bots build it there in the first place.
    Outside it `entity.logistic_network` is nil, so a provider supplies nothing
    and a requester is never filled, with no error anywhere. Live-verified on
    the running base: two passive-provider chests ~28 tiles from the nearest
    roboport built fine and then reported no network at all, starving every
    stage downstream of them.

    A position with NOTHING built on it yet is left OUT of the result rather
    than mapped to None. The distinction matters: an unbuilt chest is still a
    ghost the bots are working on, while a built one reporting no network is a
    real, permanent fault. Collapsing them would make every stage look broken
    for as long as it was under construction.

    Reading `.logistic_network` is safe on any entity (verified live against a
    substation, drill, belt and steel chest -- all return nil, none error).
    """
    if not positions:
        return {}
    literal = ",".join("{" + str(p[0]) + "," + str(p[1]) + "}" for p in positions)
    lua = (
        "local s=game.surfaces['" + surface + "'];local out={};"
        "for i,p in ipairs({" + literal + "}) do "
        "local e=s.find_entities_filtered{position=p,radius=0.4,limit=1}[1];"
        "local n=e and e.logistic_network;"
        "out[#out+1]=i..'='..(e and (n and tostring(n.network_id) or '-') or 'x') end;"
        "rcon.print(table.concat(out,','))"
    )
    served: dict[Point, int | None] = {}
    for pair in _sc(client, lua).split(","):
        if not pair:
            continue
        index, _, network = pair.partition("=")
        if network == "x":
            continue
        served[tuple(positions[int(index) - 1])] = None if network == "-" else int(network)
    return served


def chest_contents(client: RconClient, surface: str, position: Point) -> dict[str, int]:
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local c=s.find_entities_filtered{position={" + str(position[0]) + "," + str(position[1]) + "},"
        "radius=0.5,limit=1}[1];"
        "if not c then rcon.print('NONE') return end;"
        "if c.type~='container' and c.type~='logistic-container' then "
        "rcon.print('NONE') return end;"
        "local inv=c.get_inventory(defines.inventory.chest);local out={};"
        "for _,it in pairs(inv.get_contents()) do out[#out+1]=it.name..'='..it.count end;"
        "rcon.print(table.concat(out,','))"
    )
    raw = _sc(client, lua)
    if raw in ("NONE", ""):
        return {}
    return {pair.split("=")[0]: int(pair.split("=")[1]) for pair in raw.split(",") if pair}


def passive_provider_retirement_state(
    client: RconClient, surface: str, force: str, position: Point,
) -> str:
    """Read an exact provider's inventory and deconstruction mark together.

    `unknown` includes a missing entity or inventory. Exact absence is checked
    separately by the retirement survey, which also detects wrong occupants.
    """
    x, y = position
    lua = (
        f"local s=game.surfaces[{lua_string(surface)}];"
        f"local f=game.forces[{lua_string(force)}];"
        "if not s or not f then rcon.print('unknown') return end;"
        f"local p={{x={x},y={y}}};"
        "for _,e in pairs(s.find_entities_filtered{name='passive-provider-chest',"
        "position=p,radius=0.4,force=f}) do "
        "if e.position.x==p.x and e.position.y==p.y then "
        "if e.to_be_deconstructed() then rcon.print('ordered') return end;"
        "local inv=e.get_inventory(defines.inventory.chest);"
        "if inv and inv.valid then "
        "rcon.print(inv.is_empty() and 'empty' or 'stocked') return end end end;"
        "rcon.print('unknown')"
    )
    raw = _sc(client, lua)
    return raw if raw in {"empty", "stocked", "ordered"} else "unknown"


def teardown_storage_room(
    client: RconClient, surface: str, force: str,
    targets: Sequence[tuple[str, Point]],
) -> tuple[int, int] | None:
    """(stacks needed, empty storage stacks) to deconstruct ``targets`` through bots.

    Needed counts every item the bots will carry: each entity's own item plus
    all of its inventories, held inserter stacks and belt lines. Free space
    already in partial storage stacks of the same item absorbs some of it
    first; the rest needs empty storage stacks in a network whose construction
    area covers every target, which is where bots unload. Target storage
    chests are not counted as room: they are being removed with their contents.
    Filtered or deconstructing storage is not generic room either.

    ``None`` means the survey cannot prove a covering network with room (no
    target found, no covering network, or targets do not share the same
    covering network set). Callers must treat that as unknown, not as
    available room.
    """
    if not targets:
        return None
    literal = ",".join(
        "{'" + name + "'," + str(x) + "," + str(y) + "}" for name, (x, y) in targets
    )
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local need={};local units={};local coverage=nil;local found=false;"
        "local function add(n,c) if c and c>0 then need[n]=(need[n] or 0)+c end end;"
        "local function inv(i) if i and i.valid then for _,it in pairs(i.get_contents()) do "
        "add(it.name,it.count) end end end;"
        # Only unfiltered, not-deconstructing storage is generic room. A filter
        # reserves stacks for one item; a pending deconstruction removes them.
        "local function usable(st) local ok,v=false,false;"
        "pcall(function() v=st.valid and st.storage_filter==nil "
        "and not st.to_be_deconstructed() end);return v end;"
        "for _,t in ipairs({" + literal + "}) do "
        # Every target must have the same covering networks: a network that
        # covers only some targets can still dispatch bots, so a differing set
        # is unknown coverage, not a proven shared pool.
        "local ids={};for _,n in pairs("
        "s.find_logistic_networks_by_construction_area({t[2],t[3]},f) or {}) do "
        "if n then ids[n.network_id]=n end end;"
        "if not next(ids) then rcon.print('NONE') return end;"
        "if coverage==nil then coverage=ids else "
        "for id in pairs(coverage) do if not ids[id] then rcon.print('NONE') return end end;"
        "for id in pairs(ids) do if not coverage[id] then rcon.print('NONE') return end end end;"
        "for _,e in pairs(s.find_entities_filtered{name=t[1],position={t[2],t[3]},"
        "radius=0.4,force=f}) do found=true;if e.unit_number then "
        "units[e.unit_number]=true end;"
        "local items=e.prototype.items_to_place_this;"
        "if items and items[1] then add(items[1].name,items[1].count or 1) end;"
        "local ok,m=pcall(function() return e.get_max_inventory_index() end);"
        "if ok and m then for i=1,m do "
        "pcall(function() inv(e.get_inventory(i)) end) end end;"
        "pcall(function() local h=e.held_stack;if h and h.valid_for_read then "
        "add(h.name,h.count) end end);"
        "pcall(function() for l=1,e.get_max_transport_line_index() do "
        "for _,it in pairs(e.get_transport_line(l).get_contents()) do "
        "add(it.name,it.count) end end end) "
        "end end;"
        "if not found or not coverage or not next(coverage) then rcon.print('NONE') return end;"
        # Bots may be dispatched from any covering network, so report the
        # worst one: the roomiest network cannot save a full sibling.
        "local best_need,best_free,best_slack=nil,nil,nil;"
        "for _,net in pairs(coverage) do local free=0;local partial={};"
        "for _,st in pairs(net.storages or {}) do "
        "if not units[st.unit_number] and usable(st) then "
        "local si=st.get_inventory(defines.inventory.chest);if si then "
        "free=free+si.count_empty_stacks();"
        "for n in pairs(need) do local size=prototypes.item[n].stack_size;"
        "partial[n]=(partial[n] or 0)+math.max(0,"
        "si.get_insertable_count(n)-si.count_empty_stacks()*size) end "
        "end end end;"
        "local stacks=0;for n,c in pairs(need) do local size=prototypes.item[n].stack_size;"
        "stacks=stacks+math.ceil(math.max(0,c-(partial[n] or 0))/size) end;"
        "local slack=free-stacks;"
        "if best_slack==nil or slack<best_slack then "
        "best_need,best_free,best_slack=stacks,free,slack end end;"
        "rcon.print(best_need..' '..best_free)"
    )
    raw = _sc(client, lua)
    if raw == "NONE":
        return None
    parts = raw.split()
    if len(parts) != 2 or not all(part.isdigit() for part in parts):
        raise TelemetryError(f"malformed teardown storage survey: {raw[:120]!r}")
    return int(parts[0]), int(parts[1])


def _loan_cell_inventory_query(surface: str, requester_position: Point, machine_position: Point, item: str) -> str:
    def at(point: Point, kind: str) -> str:
        return (f"s.find_entities_filtered{{position={{{point[0]},{point[1]}}},radius=0.5,"
                f"type='{kind}',limit=1}}[1]")
    return (
        "local s=game.surfaces[" + json.dumps(surface) + "];local item=" + json.dumps(item) + ";local n=0;"
        "local c=" + at(requester_position, "logistic-container") + ";"
        "local m=" + at(machine_position, "assembling-machine") + ";"
        "if not c or not m then rcon.print('UNKNOWN') return end;"
        "n=n+c.get_inventory(defines.inventory.chest).get_item_count(item);"
        "local inv=m.get_inventory(defines.inventory.crafter_input or defines.inventory.assembling_machine_input);"
        "if not inv then rcon.print('UNKNOWN') return end;"
        "n=n+inv.get_item_count(item);"
        "for _,i in pairs(s.find_entities_filtered{position=m.position,radius=4,type='inserter'}) do "
        "local h=i.held_stack;if i.drop_target==m and h and h.valid_for_read and h.name==item then "
        "n=n+h.count end end;"
    )


def loan_cell_item_count(
    client: RconClient, surface: str, requester_position: Point, machine_position: Point, item: str,
) -> int:
    """Count the item in the requester, machine input and its feeding inserters."""
    raw = _sc(client, _loan_cell_inventory_query(surface, requester_position, machine_position, item) + "rcon.print(n)")
    if not raw.isdigit():
        raise RuntimeError(f"loan cell query returned {raw[:80]!r}")
    return int(raw)


def loan_cell_input_supply(
    client: RconClient, surface: str, force: str, requester: Point, machine: Point,
    recipe: str, item: str, products_finished: int,
) -> tuple[int, int, int] | None:
    """Sample the local, reachable and incoming counts for a starved loan in one read."""
    lua = _loan_cell_inventory_query(surface, requester, machine, item) + (
        "local force=game.forces[" + json.dumps(force) + "];local recipe=m.get_recipe();"
        "if c.force~=force or m.force~=force or not recipe or recipe.name~=" + json.dumps(recipe)
        + " or m.products_finished~=" + str(products_finished)
        + " or m.status~=defines.entity_status.item_ingredient_shortage then rcon.print('UNKNOWN') return end;"
        "local p=c.get_logistic_point(defines.logistic_member_index.logistic_container);"
        "local net=p and p.logistic_network;"
        "local deliveries=p and p.targeted_items_deliver;"
        "if net and not deliveries then rcon.print('UNKNOWN') return end;"
        "local incoming=0;for _,delivery in pairs(deliveries or {}) do "
        "if delivery.name==item then incoming=incoming+delivery.count end end;"
        "rcon.print(n..' '..(net and net.get_item_count(item) or 0)..' '..incoming)"
    )
    counts = _sc(client, lua).split()
    if len(counts) != 3 or not all(count.isdigit() for count in counts):
        return None
    local, reachable, incoming = map(int, counts)
    return local, reachable, incoming


@dataclass(frozen=True)
class LoanCellIdentity:
    machine: Point
    requester: Point
    provider: Point
    machine_name: str
    recipe: str
    group: str
    machine_unit: int | None = None
    requester_unit: int | None = None
    provider_unit: int | None = None


@dataclass(frozen=True)
class LoanInputDonor:
    cell: LoanCellIdentity
    counter: int
    blocked_item: str
    blocked_amount: int
    retained_amount: int


def _loan_cell_scope_lua(
    surface: str, force: str, cell: LoanCellIdentity, counter: int | None, *, diagnostic: bool = False,
) -> str:
    """Bind every observation or move to the exact current recipe and requester tag."""
    def at(position: Point, name: str) -> str:
        return (f"s.find_entities_filtered{{position={{{position[0]},{position[1]}}},"
                f"radius=0.01,name={lua_string(name)},force=f,limit=1}}[1]")

    return (
        ("local function unknown(reason) if receipt then receipt.reason=reason end end;"
         if diagnostic else "local function unknown() rcon.print('UNKNOWN') end;")
        + f"local s=game.surfaces[{lua_string(surface)}];local f=game.forces[{lua_string(force)}];"
        "if not s or not f then return unknown('surface_or_force_missing') end;"
        f"local m={at(cell.machine, cell.machine_name)};local c={at(cell.requester, 'requester-chest')};"
        f"local p={at(cell.provider, 'passive-provider-chest')};local group={lua_string(cell.group)};"
        + ("if receipt then receipt.machine_unit=m and m.unit_number;"
           "receipt.requester_unit=c and c.unit_number;receipt.provider_unit=p and p.unit_number end;"
           if diagnostic else "")
        + "if not m or not c or not p or not m.unit_number or not c.unit_number "
        "then return unknown('cell_identity_missing') end;"
        + (f"if m.unit_number~={cell.machine_unit} then return unknown('machine_identity_changed') end;"
           if cell.machine_unit else "")
        + (f"if c.unit_number~={cell.requester_unit} then return unknown('requester_identity_changed') end;"
           if cell.requester_unit else "")
        + (f"if p.unit_number~={cell.provider_unit} then return unknown('provider_identity_changed') end;"
           if cell.provider_unit else "")
        + "local recipe=m.get_recipe();"
        + ("if receipt then receipt.recipe=recipe and recipe.name end;" if diagnostic else "")
        + f"if not recipe or recipe.name~={lua_string(cell.recipe)} "
        "then return unknown('recipe_changed') end;"
        + "local products_finished=m.products_finished;"
        + ("if receipt then receipt.products_finished=products_finished end;" if diagnostic else "")
        + (f"if products_finished~={counter} then return unknown('craft_counter_changed') end;"
           if counter is not None else "")
        + "local sections=c.get_logistic_sections();if not sections then return unknown('request_sections_missing') end;"
        "local groups={};local owned=0;local owned_section;local own_items,other_items,own_min={},{},{};"
        "for index,section in pairs(sections.sections) do "
        "if section.group~='' then groups[#groups+1]=section.group end;"
        "local own=section.group==group;local identity={index=index,group=section.group};"
        "if own and section.active then owned=owned+1;owned_section=identity end;"
        "if section.active then for i=1,section.filters_count do "
        "local slot=section.get_slot(i);local value=slot and slot.value;"
        "if value and value.name then local name=value.name;"
        "if own then own_items[name]=true;own_min[name]=(own_min[name] or 0)"
        "+(slot.min or 0)*(section.multiplier or 1) "
        "else local others=other_items[name] or {};others[index]=identity;other_items[name]=others end end end end end;"
        "if owned~=1 then return unknown('owned_request_section_changed') end;table.sort(groups);"
        "local ci=c.get_inventory(defines.inventory.chest);"
        "local mi=m.get_inventory(defines.inventory.crafter_input or defines.inventory.assembling_machine_input);"
        "local mo=m.get_output_inventory();local pi=p.get_inventory(defines.inventory.chest);"
        "if not ci or not mi or not mo or not pi then return unknown('cell_inventory_missing') end;"
        "local point=c.get_logistic_point(defines.logistic_member_index.logistic_container);"
        "local net=point and point.logistic_network;"
        "local deliveries=point and point.targeted_items_deliver;"
        "local incoming,feeding,outgoing={},{},{};local linked=false;"
        "for _,d in pairs(deliveries or {}) do incoming[d.name]=(incoming[d.name] or 0)+d.count end;"
        "for _,i in pairs(s.find_entities_filtered{position=m.position,radius=4,type='inserter',force=f}) do "
        "if i.pickup_target==c and i.drop_target==m then linked=true end;"
        "local h=i.held_stack;if h and h.valid_for_read then "
        "if i.drop_target==m then feeding[h.name]=(feeding[h.name] or 0)+h.count end;"
        "if i.pickup_target==m and i.drop_target==p then "
        "outgoing[h.name]=(outgoing[h.name] or 0)+h.count end end end;"
        + _LOAN_MOVABLE_LUA
        + "local function pickup(chest) "
        "if not net then return nil end;"
        "if chest.type=='container' then "
        "local cover=s.find_logistic_network_by_position(chest.position,f);"
        "if cover and cover.network_id==net.network_id then return {} end;return nil end;"
        "local lp=chest.get_logistic_point(defines.logistic_member_index.logistic_container);"
        "if lp and lp.logistic_network and lp.logistic_network.network_id==net.network_id "
        "then return lp.targeted_items_pickup end end;"
    )


_LOAN_MOVABLE_LUA = (
    "local function movable(chest) if chest.type=='container' then return true end;"
    "local mode=chest.prototype.logistic_mode;return mode=='passive-provider' or mode=='storage' end;"
)


_LOAN_FORCE_PICKUPS_LUA = (
    "pickup=function(chest) if chest.type=='container' then return {} end;"
    "local lp=chest.get_logistic_point(defines.logistic_member_index.logistic_container);"
    "if lp and lp.logistic_network then return lp.targeted_items_pickup end;"
    "if lp then return {} end end;"
)


_LOAN_GENERAL_SOURCES_LUA = (
    "local sources={};local total=0;"
    "for _,chest in pairs(s.find_entities_filtered{type={'container','logistic-container'},force=f}) do "
    "if movable(chest) then local inv=chest.get_inventory(defines.inventory.chest);"
    "local pickups=pickup(chest);if inv and pickups then local count=inv.get_item_count(item);"
    "for _,d in pairs(pickups) do if d.name==item then count=count-d.count end end;if count>0 then "
    "sources[#sources+1]={inv=inv,count=count};total=total+count end end end end;"
)


_LOAN_MACHINE_STATUS_LUA = (
    "local status=nil;for k,v in pairs(defines.entity_status) do if v==m.status then status=k end end;"
)


def _loan_donor_source_lua(surface: str, force: str, donor: LoanInputDonor, item: str) -> str:
    """Check that a donor still lacks another ingredient and can spare the requested input."""
    return _loan_cell_scope_lua(surface, force, donor.cell, donor.counter, diagnostic=True) + (
        f"local item,blocked={lua_string(item)},{lua_string(donor.blocked_item)};"
        "local requester=ci.get_item_count(item);local input=mi.get_item_count(item);"
        "local blocked_local=ci.get_item_count(blocked)+mi.get_item_count(blocked)+(feeding[blocked] or 0);"
        "local blocked_reachable=net and net.get_item_count(blocked) or 0;local committed=0;"
        "for _,d in pairs(point and point.targeted_items_pickup or {}) do "
        "if d.name==item then committed=committed+d.count end end;"
        "if receipt then "
        + _LOAN_MACHINE_STATUS_LUA
        + "receipt.status=status;receipt.crafting_progress=m.crafting_progress;receipt.inserter_linked=linked;"
        "receipt.input_stock={requester=requester,assembler_input=input,feeding=feeding[item] or 0};"
        "receipt.blocked_stock={local_stock=blocked_local,reachable=blocked_reachable,"
        "incoming=(deliveries or not net) and (incoming[blocked] or 0) or nil};"
        "receipt.committed_pickups=committed end;"
        "if m.status~=defines.entity_status.item_ingredient_shortage then return unknown('machine_not_starved') end;"
        "if m.crafting_progress~=0 then return unknown('craft_in_progress') end;"
        "if not own_items[item] or other_items[item] then return unknown('reclaim_item_request_not_exclusive') end;"
        "if not own_items[blocked] or other_items[blocked] then return unknown('blocked_item_request_not_exclusive') end;"
        "if net and not deliveries then return unknown('blocked_incoming_unknown') end;"
        "if blocked_reachable>0 then return unknown('blocked_item_reachable') end;"
        "if (incoming[blocked] or 0)>0 then return unknown('blocked_item_incoming') end;"
        f"if blocked_local>={donor.blocked_amount} then return unknown('blocked_input_sufficient') end;"
        "if not linked then return unknown('requester_inserter_unlinked') end;"
        # Keep a craft with the donor. Reclaim requester stock before touching its assembler input.
        f"local keep=math.max(0,{donor.retained_amount}-(feeding[item] or 0));"
        "local chest=math.max(0,requester-committed-math.max(0,keep-input));local wip=math.max(0,input-keep);"
        "if chest+wip==0 then return unknown(requester+input<=keep and 'retained_craft' or 'committed_pickups') end;"
        "return ci,chest,mi,wip;"
    )


def loan_donor_input_count(client: RconClient, surface: str, force: str, donor: LoanInputDonor, item: str) -> dict:
    """Read general stock and the guarded donor count, with the first failed guard at the same tick."""
    lua = (
        f"local s=game.surfaces[{lua_string(surface)}];local f=game.forces[{lua_string(force)}];"
        f"local item={lua_string(item)};local pickup;"
        + _LOAN_MOVABLE_LUA + _LOAN_FORCE_PICKUPS_LUA + _LOAN_GENERAL_SOURCES_LUA
        + "local receipt={tick=game.tick,general_stock=total};local function source(receipt) "
        + _loan_donor_source_lua(surface, force, donor, item)
        + "end;local _,chest,_,input=source(receipt);receipt.donor_stock=(chest or 0)+(input or 0);"
        "rcon.print(helpers.table_to_json(receipt))"
    )
    receipt = json.loads(_sc(client, lua))
    if (
        not isinstance(receipt, dict)
        or any(type(receipt.get(key)) is not int or receipt[key] < 0
               for key in ("tick", "general_stock", "donor_stock"))
        or (receipt["donor_stock"] == 0 and not isinstance(receipt.get("reason"), str))
        or (receipt["donor_stock"] > 0 and ("reason" in receipt or receipt.get("inserter_linked") is not True))
    ):
        raise TelemetryError("malformed loan donor probe")
    return {
        **receipt, "candidate": asdict(donor.cell), "counter": donor.counter, "item": item,
        "blocked_item": donor.blocked_item, "blocked_amount": donor.blocked_amount,
        "retained_amount": donor.retained_amount,
    }


class LoanCellScopeRefused(TelemetryError):
    """The first failed guard from a native loan cell observation."""

    def __init__(self, receipt: dict) -> None:
        super().__init__(receipt["reason"])
        self.receipt = receipt


class MalformedLoanCellReadback(TelemetryError):
    """Structural facts about a scoped reply rejected by the JSON decoder."""

    def __init__(
        self, returned: str, payload: str, error: ValueError, *,
        across_networks: bool, emitted_bytes: int | None,
    ) -> None:
        super().__init__("invalid_readback")
        if not payload:
            shape = "empty"
        elif payload.startswith(("Cannot execute command. Error:", "Error while running command:")):
            shape = "engine_error_like"
        elif payload.startswith(("{", "[")):
            shape = "json_like"
        else:
            shape = "non_json"
        readback = {
            "across_networks": across_networks,
            "returned_chars": len(returned),
            "stripped_chars": len(returned.strip()),
            "shape": shape,
            "parser_offset": error.pos if isinstance(error, json.JSONDecodeError) else None,
            "decoded_sha256": hashlib.sha256(returned.encode("utf-8", errors="surrogatepass")).hexdigest(),
        }
        if emitted_bytes is not None:
            readback["emitted_json_bytes"] = emitted_bytes
            readback["received_json_bytes"] = len(payload.encode("utf-8", errors="surrogatepass"))
        self.receipt = {
            "reason": "invalid_readback",
            "error_type": type(error).__name__,
            "readback": readback,
        }


def observe_loan_cell(
    client: RconClient, surface: str, force: str, cell: LoanCellIdentity,
    counter: int, items: Sequence[str], *, across_networks: bool = False,
) -> dict:
    """Read cell WIP and force-owned stock at one tick without counting requests as cargo."""
    literal = ",".join(lua_string(item) for item in dict.fromkeys(items))
    lua = "local receipt={tick=game.tick};local function observe(receipt) " + (
        _loan_cell_scope_lua(surface, force, cell, counter, diagnostic=True)
    ) + (
        (_LOAN_FORCE_PICKUPS_LUA if across_networks else "") +
        _LOAN_MACHINE_STATUS_LUA +
        "local b=m.get_control_behavior();local gate=nil;"
        "if b and b.connect_to_logistic_network==false then gate=false end;"
        "if b and b.connect_to_logistic_network==true then local rule=b.logistic_condition;"
        "local con=rule and (rule.condition or rule);local sig=con and con.first_signal;"
        "if sig and (not sig.type or sig.type=='item') and (not sig.quality or sig.quality=='normal') "
        "and not con.second_signal then gate={signal=sig.name,comparator=con.comparator,constant=con.constant} end end;"
        "local result={tick=receipt.tick,machine_unit=m.unit_number,requester_unit=c.unit_number,"
        "provider_unit=p.unit_number,products_finished=products_finished,"
        "groups=groups,status=status,gate=gate,network_id=net and net.network_id,"
        "crafting=(m.crafting_progress>0),items={}};"
        "if b then result.circuit_enabled=b.circuit_enable_disable end;"
        f"for _,item in ipairs({{{literal}}}) do "
        "local others={};for _,section in pairs(other_items[item] or {}) do others[#others+1]=section end;"
        "table.sort(others,function(a,b) return a.index<b.index end);"
        "local ownership=not own_items[item] and 'item_absent_from_owned_section' "
        "or other_items[item] and 'item_requested_by_other_active_section' or 'exclusive';"
        "result.items[item]={aggregate=0,transferable=0,source_free=0,requester=ci.get_item_count(item),"
        "assembler_input=mi.get_item_count(item),feeding=feeding[item] or 0,"
        "incoming=(deliveries or not net) and (incoming[item] or 0) or nil,"
        "reachable=net and net.get_item_count(item) or 0,"
        "exclusive_request=own_items[item]==true and not other_items[item],"
        "request_ownership={case=ownership,owned_section=owned_section,other_sections=#others>0 and others or nil},"
        "assembler_output=mo.get_item_count(item),output_hand=outgoing[item] or 0,provider=pi.get_item_count(item)} end;"
        "for _,chest in pairs(s.find_entities_filtered{type={'container','logistic-container'},force=f}) do "
        "local inventory=chest.get_inventory(defines.inventory.chest);if inventory then "
        "local free=movable(chest);local pickups=free and pickup(chest);local reserved={};"
        "for _,d in pairs(pickups or {}) do reserved[d.name]=(reserved[d.name] or 0)+d.count end;"
        "local counts={};for _,stack in pairs(inventory.get_contents()) do "
        "counts[stack.name]=(counts[stack.name] or 0)+stack.count end;"
        "for name,count in pairs(counts) do "
        "local row=result.items[name];if row then row.aggregate=row.aggregate+count;"
        "if free then row.transferable=row.transferable+count;"
        "if pickups then row.source_free=row.source_free+math.max(0,count-(reserved[name] or 0)) end end end end end end;"
        "return result end;local body=helpers.table_to_json(observe(receipt) or receipt);"
        "rcon.print('loan-json:'..#body..':'..body)"
    )
    returned = run_silent_command(client, lua)
    payload = returned.strip()
    emitted_bytes = None
    if payload.startswith("loan-json:"):
        # A size from this very reply can show whether a malformed JSON
        # body is shorter than what the native command serialized.
        length, separator, body = payload.removeprefix("loan-json:").partition(":")
        if separator and len(length) <= 9 and length.isascii() and length.isdecimal():
            emitted_bytes, payload = int(length), body
    try:
        result = _diagnostic_json(payload)
    except ValueError as error:
        raise MalformedLoanCellReadback(
            returned, payload, error, across_networks=across_networks, emitted_bytes=emitted_bytes,
        ) from None
    if isinstance(result, dict) and "reason" in result:
        if (
            result["reason"] not in (
                "surface_or_force_missing", "cell_identity_missing", "machine_identity_changed",
                "requester_identity_changed", "provider_identity_changed", "recipe_changed",
                "craft_counter_changed", "request_sections_missing", "owned_request_section_changed",
                "cell_inventory_missing",
            )
            or type(result.get("tick")) is not int or result["tick"] < 0
            or any(key in result and (type(result[key]) is not int or result[key] < 1)
                   for key in ("machine_unit", "requester_unit", "provider_unit"))
            or ("recipe" in result and not isinstance(result["recipe"], str))
            or ("products_finished" in result
                and (type(result["products_finished"]) is not int or result["products_finished"] < 0))
        ):
            raise TelemetryError("malformed loan cell scope refusal")
        raise LoanCellScopeRefused(result)
    if (
        not isinstance(result, dict) or not isinstance(result.get("items"), dict)
        or set(result["items"]) != set(items) or not isinstance(result.get("groups"), list)
        or cell.group not in result["groups"] or type(result.get("crafting")) is not bool
        or not isinstance(result.get("status"), str)
        or type(result.get("tick")) is not int or result["tick"] < 0
        or any(type(result.get(field)) is not int or result[field] < 1
               or (expected is not None and result[field] != expected)
               for field, expected in (("machine_unit", cell.machine_unit), ("requester_unit", cell.requester_unit)))
        or ("provider_unit" in result
            and (type(result["provider_unit"]) is not int or result["provider_unit"] < 1))
        or (cell.provider_unit is not None and result.get("provider_unit") != cell.provider_unit)
        or type(result.get("products_finished")) is not int or result["products_finished"] != counter
    ):
        raise TelemetryError("incomplete scoped loan inventory")
    counts = ("aggregate", "transferable", "source_free", "requester", "assembler_input", "feeding",
              "assembler_output", "output_hand", "provider")
    for row in result["items"].values():
        if (
            not isinstance(row, dict) or type(row.get("exclusive_request")) is not bool
            or any(type(row.get(field)) is not int or row[field] < 0 for field in counts)
            or any(field in row and (type(row[field]) is not int or row[field] < 0)
                   for field in ("reachable", "incoming"))
        ):
            raise TelemetryError("malformed scoped loan item counts")
        ownership = row.get("request_ownership")
        if (
            not isinstance(ownership, dict) or not isinstance(ownership.get("case"), str)
            or not isinstance(ownership.get("owned_section"), dict)
            or not isinstance(ownership.setdefault("other_sections", []), list)
        ):
            raise TelemetryError("malformed scoped loan request ownership")
    return result


def deliver_loan_input(
    client: RconClient, surface: str, force: str, cell: LoanCellIdentity,
    counter: int | None, item: str, per_craft: int, limit: int, protected: int,
    *, across_networks: bool = False, fill_request: bool = False, donor: LoanInputDonor | None = None,
    allow_paired_sibling: bool = False, allow_sibling_loan_tag: bool = False,
) -> int | None:
    """Refill a tagged requester up to one craft or its configured request.

    ``allow_sibling_loan_tag`` (ops_prune_stale_same_side_loan_sections) also accepts the
    opposite half's live ``mall-bootstrap:v4`` loan tag as the paired sibling's section.
    """
    # A standing cell can consume a single craft before its next controller pass.
    # Cap the refill at the live request and deduct stock already in the feed.
    target = "math.ceil(own_min[item] or 0)" if fill_request else str(per_craft)
    if donor is not None and (donor.cell.machine == cell.machine or donor.cell.requester == cell.requester):
        return None
    donor_source = ""
    if donor is not None:
        donor_source = (
            # Ordinary providers still count toward obligations. Only the verified donor supplies this reclaim.
            "sources={};local function donor_source(receipt) " + _loan_donor_source_lua(surface, force, donor, item)
            + "end;local chest,count,input,wip=donor_source();"
            "if chest and count>0 then sources[#sources+1]={inv=chest,count=count};total=total+count end;"
            "if input and wip>0 then sources[#sources+1]={inv=input,count=wip};total=total+wip end;"
        )
    sibling_suffix = None
    if allow_paired_sibling:
        if ":left:" in cell.group or cell.group.endswith(":left"):
            sibling_suffix = ":right"
        elif ":right:" in cell.group or cell.group.endswith(":right"):
            sibling_suffix = ":left"
    if sibling_suffix is not None:
        other_check = (
            f"local foreign=false;local sib={lua_string(sibling_suffix)};"
            "for _,sec in pairs(other_items[item] or {}) do "
            "local g=sec.group or '';if not (g:sub(1,5)=='mall:' and g:sub(-#sib)==sib) "
            + ("and g:match('^mall%-bootstrap:v4:[^:]*:[^:]*:[^:]*:[^:]*:([^:]*)')~=sib:sub(2) "
               if allow_sibling_loan_tag else "")
            + "then foreign=true end end;"
            "if not own_items[item] or foreign "
        )
    else:
        other_check = "if not own_items[item] or other_items[item] "
    lua = _loan_cell_scope_lua(surface, force, cell, counter) + (
        f"local item={lua_string(item)};" + other_check
        + ("or (net and not deliveries) " if across_networks else "or not deliveries ")
        + "or m.status~=defines.entity_status.item_ingredient_shortage "
        + ("or m.crafting_progress~=0 " if donor is not None else "")
        + "then return unknown() end;"
        + (
            "if not linked then return unknown() end;"
            + _LOAN_FORCE_PICKUPS_LUA
            if across_networks else ""
        )
        + f"local need=math.min({limit},{target}-ci.get_item_count(item)-mi.get_item_count(item)"
        "-(feeding[item] or 0)-(incoming[item] or 0));"
        "if need<=0 then rcon.print(0);return end;"
        + _LOAN_GENERAL_SOURCES_LUA
        + donor_source
        # Submitted construction can still owe material after its ledger hold
        # is released. Recheck ghosts alongside pickups in the transfer tick.
        + "local pending=0;for _,g in pairs(s.find_entities_filtered{type='entity-ghost',force=f}) do "
        "local bill=g.ghost_prototype.items_to_place_this;local part=bill and bill[1];"
        "if part and part.name==item then pending=pending+(part.count or 1) end end;"
        f"local remaining=math.min(need,math.max(0,total-{protected}-pending));local planned=remaining;"
        "for _,source in ipairs(sources) do if remaining<=0 then break end;"
        "local inserted=ci.insert{name=item,count=math.min(source.count,remaining)};"
        "if inserted>0 then local ok,removed=pcall(function() return source.inv.remove{name=item,count=inserted} end);"
        "removed=ok and removed or 0;"
        "if removed<inserted then assert(ci.remove{name=item,count=inserted-removed}==inserted-removed,"
        "'loan input transfer rollback failed') end;remaining=remaining-removed end end;"
        "rcon.print(planned-remaining)"
    )
    raw = _sc(client, lua)
    if raw == "UNKNOWN":
        return None
    if not raw.isdigit():
        raise TelemetryError(f"malformed loan transfer receipt: {raw[:80]!r}")
    return int(raw)


def built_network_count(client: RconClient, surface: str, force: str) -> int:
    """Built (not ghost) electric poles and roboports of `force` on the whole surface: the power and
    coverage chains the tooling builds toward distant sites, which no machine count sees."""
    lua = (
        "rcon.print(game.surfaces['" + surface + "'].count_entities_filtered{force='" + force + "',"
        "type={'electric-pole','roboport'}})"
    )
    raw = _sc(client, lua)
    if not raw.isdigit():
        raise RuntimeError(f"network count query returned {raw[:80]!r}")
    return int(raw)


def bot_and_power_summary(client: RconClient, surface: str, force: str) -> dict:
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local rp=s.find_entities_filtered{name='roboport',force=f}[1];"
        "local net=rp and rp.logistic_network;"
        "local nets={};for _,e in pairs(s.find_entities_filtered{type='electric-pole',force=f}) do "
        "local ok,id=pcall(function() return e.electric_network_id end);if ok and id then nets[id]=true end end;"
        "local nc=0;for _ in pairs(nets) do nc=nc+1 end;"
        "rcon.print((net and net.all_logistic_robots or 0)..' '..(net and net.all_construction_robots or 0)..' '..nc)"
    )
    logistic, construction, networks = (int(part) for part in _sc(client, lua).split())
    return {"logistic_bots": logistic, "construction_bots": construction, "electric_networks": networks}


def pole_context(
    client: RconClient, surface: str, position: Point,
) -> dict | None:
    """The pole at `position` with what it powers and what it is wired to.

    One round trip, because deciding whether a pole may step aside needs both
    halves at once: the consumers inside its supply area, and the poles its
    copper wire actually reaches. Reading them separately let the two answers
    describe different moments.

    `supplied` deliberately excludes other poles -- a pole standing inside
    another's supply area is not powered BY it, and counting one would pin a
    nudge to a constraint that does not exist.
    """
    x, y = position[0], position[1]
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local p=s.find_entities_filtered{position={" + str(x) + "," + str(y) + "},"
        "radius=0.4,limit=1}[1];"
        "if not p or p.type~='electric-pole' then rcon.print('NONE') return end;"
        "local r=p.prototype.supply_area_distance;"
        "local sup={};"
        "for _,e in pairs(s.find_entities_filtered{area={{p.position.x-r,p.position.y-r},"
        "{p.position.x+r,p.position.y+r}}}) do "
        "local proto=e.type=='entity-ghost' and e.ghost_prototype or e.prototype;"
        "if e.valid and proto and proto.type~='electric-pole' and proto.electric_energy_source_prototype then "
        "sup[#sup+1]=string.format('%.1f,%.1f',e.position.x,e.position.y) end end;"
        "local nb={};"
        "for _,n in pairs(p.neighbours and p.neighbours.copper or {}) do "
        "nb[#nb+1]=string.format('%.1f,%.1f',n.position.x,n.position.y) end;"
        "rcon.print(p.name..'|'..table.concat(sup,';')..'|'..table.concat(nb,';'))"
    )
    raw = _sc(client, lua)
    if raw == "NONE" or "|" not in raw:
        return None
    name, supplied_raw, neighbours_raw = raw.split("|", 2)

    def _points(blob: str) -> list[Point]:
        return [
            (float(part.split(",")[0]), float(part.split(",")[1]))
            for part in blob.split(";") if part
        ]

    return {
        "name": name,
        "supplied": _points(supplied_raw),
        "neighbours": _points(neighbours_raw),
    }


def cutover_service_poles(client: RconClient, surface: str, force: str, removals: Sequence[dict]) -> set[Point]:
    """Find retiring poles whose installed supply or copper links are still needed."""
    targets = []
    for action in removals:
        name, pos = action["entity"], action["position"]
        x, y = native_construction_position(name, pos["x"], pos["y"])
        targets.append([name, x, y])
    lua = f"""
local s=game.surfaces[{json.dumps(surface)}]
local f=game.forces[{json.dumps(force)}]
local targets=helpers.json_to_table({json.dumps(json.dumps(targets))})
""" + """
local retiring={}
local poles={}
for _,target in ipairs(targets) do
  local p={x=target[2],y=target[3]}
  for _,e in pairs(s.find_entities_filtered{name=target[1],position=p,radius=0.01,force=f}) do
    if e.position.x==p.x and e.position.y==p.y and e.unit_number then
      retiring[e.unit_number]=true
      if e.type=='electric-pole' then poles[#poles+1]=e end
    end
  end
end
local function area(p,r) return {{p.x-r,p.y-r},{p.x+r,p.y+r}} end
local function survives(e) return not retiring[e.unit_number] and not e.to_be_deconstructed() end
local function links(e)
  local out={}
  local wire=e.get_wire_connector(defines.wire_connector_id.pole_copper,false)
  for _,connection in pairs(wire and wire.connections or {}) do
    local pole=connection.target.owner
    if pole.type=='electric-pole' then out[#out+1]=pole end
  end
  return out
end
local function keeps_grid(pole)
  local neighbors=links(pole)
  if #neighbors<2 then return true end
  local todo={neighbors[1]}
  local seen={}
  local reached=0
  while #todo>0 and reached<128 do
    local e=table.remove(todo)
    if survives(e) and not seen[e.unit_number] then
      seen[e.unit_number]=true
      reached=reached+1
      local complete=true
      for _,n in ipairs(neighbors) do if not seen[n.unit_number] then complete=false break end end
      if complete then return true end
      for _,n in ipairs(links(e)) do if not seen[n.unit_number] then todo[#todo+1]=n end end
    end
  end
  return false
end
local function keeps_supply(pole)
  local p=pole.position
  local r=pole.prototype.get_supply_area_distance(pole.quality)
  if r<=0 then return true end
  local grid=pole.electric_network_id
  for _,e in pairs(s.find_entities_filtered{area=area(p,r),force=f}) do
    if e.type~='electric-pole' and e.type~='entity-ghost' and e.type~='tile-ghost'
        and e.prototype.electric_energy_source_prototype and survives(e) then
      local b=e.bounding_box
      local nearby={{b.left_top.x-32,b.left_top.y-32},{b.right_bottom.x+32,b.right_bottom.y+32}}
      local covered=false
      for _,other in pairs(s.find_entities_filtered{area=nearby,type='electric-pole',force=f}) do
        local q=other.position
        local reach=other.prototype.get_supply_area_distance(other.quality)
        if survives(other) and grid and other.electric_network_id==grid
            and b.left_top.x<q.x+reach and b.right_bottom.x>q.x-reach
            and b.left_top.y<q.y+reach and b.right_bottom.y>q.y-reach then
          covered=true
          break
        end
      end
      if not covered then return false end
    end
  end
  return true
end
local required={}
for _,pole in ipairs(poles) do
  if not keeps_supply(pole) or not keeps_grid(pole) then
    required[#required+1]={pole.position.x,pole.position.y}
  end
end
rcon.print(helpers.table_to_json(required))
"""
    try:
        points = _diagnostic_json(_sc(client, lua))
        # Factorio encodes an empty Lua table as an empty JSON object.
        if points == {}:
            return set()
        if not isinstance(points, list) or any(
            not isinstance(p, list) or len(p) != 2
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in p)
            for p in points
        ):
            raise ValueError("missing cutover power positions")
        return {(float(x), float(y)) for x, y in points}
    except (OverflowError, TypeError, ValueError) as error:
        raise TelemetryError("Incomplete refinery cutover power survey") from error


def pole_has_alternate_wire_path(
    client: RconClient, surface: str, position: Point,
    neighbours: Sequence[Point], *, max_poles: int = 64,
) -> bool:
    """Prove all neighbours remain connected without this pole; fail closed.

    Use existing copper edges, never geometric reach or assumed auto-rewiring.
    The bounded survey keeps cleanup from traversing the whole factory.
    """
    if len(neighbours) < 2:
        return True
    pending = [neighbours[0]]
    seen = {position}
    reached: set[Point] = set()
    while pending and len(reached) < max_poles:
        point = pending.pop()
        if point in seen:
            continue
        seen.add(point)
        context = pole_context(client, surface, point)
        if context is None:
            return False
        reached.add(point)
        if set(neighbours).issubset(reached):
            return True
        pending.extend(p for p in context.get("neighbours", ()) if p not in seen)
    return False


def poles_in_area(
    client: RconClient, surface: str, area: tuple[Point, Point],
) -> list[tuple[str, Point]]:
    """Every electric pole inside `area`, as (name, position)."""
    (min_x, min_y), (max_x, max_y) = area
    lua = (
        "local s=game.surfaces['" + surface + "'];local out={};"
        "for _,e in pairs(s.find_entities_filtered{type='electric-pole',"
        "area={{" + str(min_x) + "," + str(min_y) + "},"
        "{" + str(max_x) + "," + str(max_y) + "}}}) do "
        "out[#out+1]=string.format('%s %.1f %.1f',e.name,e.position.x,e.position.y) end;"
        "rcon.print(table.concat(out,';'))"
    )
    found: list[tuple[str, Point]] = []
    for record in _sc(client, lua).split(";"):
        if not record:
            continue
        name, x, y = record.rsplit(" ", 2)
        found.append((name, (float(x), float(y))))
    return found


def bootstrap_cell_origins(
    client: RconClient, surface: str, force: str, ore: str,
) -> list[Point]:
    """Origins of standing compact bootstrap cells requesting exactly `ore`.

    A cell's furnaces carry no recipe until first craft, so machine surveys
    cannot see them -- its REQUESTER is the identity: first logistic-section
    slot requesting exactly `ore` x50 is the cell's signature."""
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local out={};"
        "for _,c in pairs(s.find_entities_filtered{name='requester-chest'}) do "
        "local ok=false;"
        "pcall(function() local sec=c.get_logistic_sections().sections[1];"
        "local sl=sec and sec.get_slot(1);"
        "if sl and sl.value and sl.value.name=='" + ore + "' "
        "and sl.min==50 then ok=true end end);"
        "if ok then out[#out+1]=c.position.x..' '..c.position.y end end;"
        "rcon.print(table.concat(out,';'))"
    )
    raw = _sc(client, lua)
    origins: list[Point] = []
    for entry in filter(None, raw.split(";")):
        parts = entry.split()
        if len(parts) == 2:
            origins.append((float(parts[0]), float(parts[1])))
    return origins


def intake_candidate_tiles(
    client: RconClient, surface: str, ore_output: Point,
) -> list[Point]:
    """Belt tiles PROVEN to hold or receive ore, best first, ends as fallback.

    Ground truth over geometry: a tile qualifies when a drill drops onto it,
    or its lanes hold items right now. Everything else -- upstream tails,
    west-of-drop edges on eastbound rows -- waited forever with 'no source
    items' beside frozen ore (live runs 8-10). Both entity kinds are
    snapshotted to plain numbers before any second query.

    Ghost corridor belts count toward the row's true ends: the prebuilt
    corridor paves ghost belts past the last built tile, and an intake
    anchored inside them has every side occupied (live run of 2026-08-24
    06:30 starved copper this way). Anchoring past the ghosts is safe -- the
    inserter picks from the corridor belt once bots finish it.

    Only the DOWNSTREAM end is offered as an end candidate: items jam where
    the belt flow leaves the row, and an east-flow row's west tail (paved so
    the surveyed anchor stays first-column-minus-4) is an upstream dead-end
    that never holds ore (live run of 2026-08-24 15:10 starved the logistic
    feed from an intake on that tail)."""
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local f=game.forces['player'];"
        "local ox,oy=" + str(ore_output[0]) + "," + str(ore_output[1]) + ";"
        "local offs={[0]={0,-2},[4]={2,0},[8]={0,2},[12]={-2,0}};"
        "local tiles={};local drops={};local drills={};"
        "local minx,maxx=nil,nil;"
        "local minx_dir,maxx_dir=nil,nil;"
        "for _,d in pairs(s.find_entities_filtered{type='mining-drill'}) do "
        "if math.abs(d.position.y-oy)<=3 then "
        "local dd={x=d.position.x,y=d.position.y,dir=d.direction};"
        "drills[#drills+1]=dd;"
        "local off=offs[dd.dir] or {0,2};"
        "drops[math.floor(dd.x+off[1])..'_'..math.floor(dd.y+off[2])]=true end end;"
        "for _,b in pairs(s.find_entities_filtered{type='transport-belt'}) do "
        "if math.abs(b.position.y-oy)<0.6 and math.abs(b.position.x-ox)<=40 then "
        "local n=0;"
        "for _,li in ipairs({b.get_transport_line(1),b.get_transport_line(2)}) do "
        "for _,c in pairs(li.get_contents()) do n=n+c.count end end;"
        "local key=math.floor(b.position.x)..'_'..math.floor(b.position.y);"
        "tiles[#tiles+1]={x=b.position.x,y=b.position.y,n=n,"
        "drop=not not drops[key],key=key};"
        "if not minx or b.position.x<minx then minx=b.position.x; minx_dir=b.direction end "
        "if not maxx or b.position.x>maxx then maxx=b.position.x; maxx_dir=b.direction end end end;"
        "for _,g in pairs(s.find_entities_filtered{type='entity-ghost',force=f}) do "
        "if math.abs(g.position.y-oy)<0.6 and math.abs(g.position.x-ox)<=40 then "
        "local gn=g.ghost_name or '';"
        "if string.sub(gn,-14)=='transport-belt' then "
        "tiles[#tiles+1]={x=g.position.x,y=g.position.y,n=0,drop=false,"
        "key=math.floor(g.position.x)..'_'..math.floor(g.position.y)};"
        "if not minx or g.position.x<minx then minx=g.position.x end "
        "if not maxx or g.position.x>maxx then maxx=g.position.x end "
        "end end end;"
        "local out={};local seen={};"
        "for _,t in ipairs(tiles) do "
        "if (t.drop or t.n>0) and not seen[t.key] then seen[t.key]=true;"
        "out[#out+1]=t.x..' '..t.y end end;"
        "local function emit_end(ex) "
        "for _,t in ipairs(tiles) do "
        "if t.x==ex and not seen[t.key] then seen[t.key]=true;"
        "out[#out+1]=t.x..' '..t.y end end end;"
        "if minx_dir==4 then emit_end(maxx) "
        "elseif minx_dir==12 then emit_end(minx) "
        "else "
        "for _,t in ipairs(tiles) do "
        "if (t.x==minx or t.x==maxx) and not seen[t.key] then seen[t.key]=true;"
        "out[#out+1]=t.x..' '..t.y end end end;"
        "rcon.print(table.concat(out,';'))"
    )
    raw = _sc(client, lua)
    tiles_out: list[Point] = []
    seen: set[tuple[float, float]] = set()
    for entry in filter(None, raw.split(";")):
        parts = entry.split()
        if len(parts) == 2:
            key = (float(parts[0]), float(parts[1]))
            if key not in seen:
                seen.add(key)
                tiles_out.append(key)
    return tiles_out


def blocked_drill_drop_tile(
    client: RconClient, surface: str, near: Point, *, radius: float = 40.0,
) -> Point | None:
    """An empty drop tile of an ore-blocked drill near `near`, if any.

    A drill reporting waiting-for-space stares at a drop tile where this
    blueprint laid no belt -- exactly the tile a logistic intake needs. A
    provider chest placed there turns the blocked drill into the mine's ore
    interface with zero demolition."""
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local f=game.forces['player'];"
        "local nx,ny=" + str(near[0]) + "," + str(near[1]) + ";"
        "local offs={[0]={0,-2},[4]={2,0},[8]={0,2},[12]={-2,0}};"
        "for _,d in pairs(s.find_entities_filtered{type='mining-drill',force=f}) do "
        "if math.abs(d.position.x-nx)<=radius and math.abs(d.position.y-ny)<=radius then "
        "local ok,st=pcall(function() return d.status end);"
        "if ok and st==defines.entity_status.waiting_for_space_in_destination then "
        "local off=offs[d.direction] or {0,2};"
        "local tx,ty=d.position.x+off[1],d.position.y+off[2];"
        "local e=s.find_entities_filtered{position={tx,ty}}[1];"
        "local b=s.find_entities_filtered{position={tx,ty},type='transport-belt'}[1];"
        "if not e and not b then rcon.print(tx..' '..ty) return end "
        "end end end;"
        "rcon.print('NONE')"
    )
    raw = _sc(client, lua)
    parts = raw.split()
    if len(parts) == 2:
        return (float(parts[0]), float(parts[1]))
    return None


def chest_has_items(
    client: RconClient, surface: str, position: Point,
) -> bool:
    """Whether the chest at `position` holds anything at all."""
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local e=s.find_entities_filtered{position={"
        + str(position[0]) + "," + str(position[1]) + "},radius=0.4,limit=1}[1];"
        "if not e then rcon.print('EMPTY') return end;"
        "local ok=false;"
        "pcall(function() local i=e.get_inventory(defines.inventory.chest);"
        "for k=1,#i do local st=i[k] if st and st.valid_for_read then ok=true end end end);"
        "rcon.print(ok and 'FULL' or 'EMPTY')"
    )
    raw = _sc(client, lua)
    return raw.strip() == "FULL"


def network_item_count(
    client: RconClient, surface: str, force: str, near: Point, item: str,
) -> int | None:
    """Units of `item` inside the logistic network covering `near` (None: none).

    Live 2026-09-18: the same probe family read iron-plate at -2..-5 through
    24 of 38 calls beside a loan cell with force-wide stock -- a network
    inventory count cannot be negative, so those readings are a lookup or
    sentinel fault, unknown-not-zero. Fail closed: report None, which callers
    treat as "unknown" (the telemetry hides the probe; the delivery predicate
    treats unknown as never skip) instead of an authoritative number.
    """
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local n=s.find_logistic_network_by_position({"
        + str(near[0]) + "," + str(near[1]) + "},f);"
        "if not n then rcon.print('NONE') return end;"
        "rcon.print(tostring(n.get_item_count('" + item + "')))"
    )
    raw = _sc(client, lua)
    if raw == "NONE":
        return None
    try:
        count = int(float(raw))
    except ValueError:
        return None
    if count < 0:
        return None
    return count


def logistic_networks_covering(client: RconClient, surface: str, force: str, positions: Sequence[Point]) -> tuple[str | None, ...]:
    """Exact source/destination network identities; missing coverage is unknown, never one synthetic pool."""
    if not positions:
        return ()
    payload = json.dumps(list(positions), separators=(",", ":"))
    raw = _sc(client, f"local s=game.surfaces[{json.dumps(surface)}];local f=game.forces[{json.dumps(force)}];"
              "local out={};for _,p in ipairs(helpers.json_to_table(" + json.dumps(payload) + ")) do "
              "local n=s.find_logistic_network_by_position({x=p[1],y=p[2]},f);"
              "out[#out+1]=n and tostring(n.network_id) or false end;rcon.print(helpers.table_to_json(out))")
    try:
        ids = json.loads(raw)
    except (ValueError, TypeError) as error:
        raise TelemetryError("unreadable logistic network identities") from error
    if not isinstance(ids, list) or len(ids) != len(positions) or any(
            value is not False and (not isinstance(value, str) or not value) for value in ids):
        raise TelemetryError("incomplete logistic network identities")
    return tuple(None if value is False else value for value in ids)


def transfer_stock(
    client: RconClient, surface: str, item: str, count: int, to_position: Point,
) -> int:
    """Relocate up to `count` of `item` from our containers INTO the chest at
    `to_position`. Conservation-honest: units are removed at the source in
    the same Lua transaction that inserts them at the destination. Returns
    the number actually moved."""
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local f=game.forces['player'];"
        "local dst=s.find_entities_filtered{position={"
        + str(to_position[0]) + "," + str(to_position[1]) + "},radius=0.4,"
        "type='logistic-container',force=f,limit=1}[1];"
        "if not dst then rcon.print('NODST') return end;"
        "local remaining=" + str(count) + ";"
        "for _,c in pairs(s.find_entities_filtered{type={'container','logistic-container'},force=f}) do "
        "if remaining<=0 then break end;"
        "if c.unit_number~=dst.unit_number then "
        "local mode=nil;pcall(function() mode=c.prototype.logistic_mode end);"
        "if mode==nil or mode=='passive-provider' or mode=='storage' then "
        "pcall(function() local i=c.get_inventory(defines.inventory.chest);"
        "local n=i.get_item_count('" + item + "');"
        "if n>0 then local take=math.min(n,remaining);"
        "local inserted=dst.insert({name='" + item + "',count=take});"
        "if inserted>0 then local removed_ok,got=pcall(function() return i.remove({name='" + item + "',count=inserted}) end);"
        "got=removed_ok and (tonumber(got) or 0) or 0;"
        "if got<inserted then local undone=dst.get_inventory(defines.inventory.chest).remove({name='" + item + "',count=inserted-got});"
        "assert(undone==inserted-got,'transfer rollback failed') end;"
        "remaining=remaining-got end end end) end end end;"
        "rcon.print(tostring(" + str(count) + "-remaining))"
    )
    raw = _sc(client, lua)
    try:
        return int(raw)
    except ValueError:
        return 0


def publish_to_construction_network(
    client: RconClient, surface: str, force: str, item: str, count: int, near: Point,
) -> int:
    """Move up to `count` transferable `item` from outside the one network covering `near` into it.

    Sources follow ``transfer_stock`` (ordinary, passive-provider and storage chests) but exclude
    the target network, whose stock bots can already reach. The destination is a storage chest of
    that network, else a passive provider. Units leave a source in the same transaction that
    inserts them. Returns the number moved; 0 when no single network or destination exists.
    """
    if not item.replace("-", "").isalnum() or count <= 0:
        return 0
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        "local nets=s.find_logistic_networks_by_construction_area({"
        + str(near[0]) + "," + str(near[1]) + "},f);"
        "if not nets or #nets~=1 then rcon.print('0') return end;local n=nets[1];"
        "local function net(c) local ok,v=pcall(function() return c.logistic_network end);"
        "if ok then return v end;return nil end;"
        "local function mode(c) local m=nil;pcall(function() m=c.prototype.logistic_mode end);return m end;"
        "local dst=nil;"
        "for _,c in pairs(s.find_entities_filtered{type='logistic-container',force=f}) do "
        "local m=mode(c);"
        "if (m=='storage' or m=='passive-provider') and net(c)==n "
        "and c.can_insert({name='" + item + "',count=1}) then "
        "if m=='storage' then dst=c break end;dst=dst or c end end;"
        "if not dst then rcon.print('0') return end;"
        "local remaining=" + str(int(count)) + ";"
        "for _,c in pairs(s.find_entities_filtered{type={'container','logistic-container'},force=f}) do "
        "if remaining<=0 then break end;local m=mode(c);"
        "if c.unit_number~=dst.unit_number and net(c)~=n "
        "and (m==nil or m=='passive-provider' or m=='storage') then "
        "pcall(function() local i=c.get_inventory(defines.inventory.chest);"
        "local have=i.get_item_count('" + item + "');"
        "if have>0 then local take=math.min(have,remaining);"
        "local inserted=dst.insert({name='" + item + "',count=take});"
        "if inserted>0 then local ok,got=pcall(function() return i.remove({name='" + item + "',count=inserted}) end);"
        "got=ok and (tonumber(got) or 0) or 0;"
        "if got<inserted then local undone=dst.get_inventory(defines.inventory.chest).remove({name='" + item
        + "',count=inserted-got});assert(undone==inserted-got,'publish rollback failed') end;"
        "remaining=remaining-got end end end) end end;"
        "rcon.print(tostring(" + str(int(count)) + "-remaining))"
    )
    raw = _sc(client, lua)
    try:
        return max(0, int(raw))
    except ValueError:
        return 0


def requester_requesting(
    client: RconClient, surface: str, item: str, near: Point,
    *, radius: float = 30.0,
) -> Point | None:
    """A requester chest whose first section slot asks for `item`, nearest
    `near` -- the identity of the mall cell producing from it."""
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local f=game.forces['player'];"
        "local nx,ny=" + str(near[0]) + "," + str(near[1]) + ";"
        "local best=nil;local bd=1e18;"
        "for _,c in pairs(s.find_entities_filtered{name='requester-chest',force=f}) do "
        "local d=(c.position.x-nx)^2+(c.position.y-ny)^2;"
        "if d<bd then "
        "local ok,matched=pcall(function() "
        "local secs=c.get_logistic_sections();"
        "for _,sec in pairs(secs.sections) do "
        "local sl=sec.get_slot(1);"
        "if sl and sl.value and sl.value.name=='" + item + "' then return true end "
        "end return false end);"
        "if ok and matched then best=c.position;bd=d end end end;"
        "if best then rcon.print(best.x..' '..best.y) else rcon.print('NONE') end"
    )
    raw = _sc(client, lua)
    parts = raw.split()
    if len(parts) == 2:
        return (float(parts[0]), float(parts[1]))
    return None


def item_drop_tiles(
    client: RconClient, surface: str, low: Point, high: Point,
) -> set[tuple[int, int]]:
    """Tiles where a mining drill (built or ghost) or a built inserter in the box puts its items."""
    lua = (
        "local s=game.surfaces[" + lua_string(surface) + "];local out={};"
        "local area={{" + f"{low[0]},{low[1]}" + "},{" + f"{high[0]},{high[1]}" + "}};"
        "local function put(p) out[#out+1]=math.floor(p.x)..','..math.floor(p.y) end;"
        "for _,e in pairs(s.find_entities_filtered{area=area,type={'mining-drill','inserter'}}) do "
        "local ok,p=pcall(function() return e.drop_position end);if ok and p then put(p) end end;"
        # A ghost drill has no drop_position; rotate its prototype's north-facing output vector.
        "for _,e in pairs(s.find_entities_filtered{area=area,ghost_type='mining-drill'}) do "
        "local v=e.ghost_prototype.vector_to_place_result;if v then "
        "local x,y=v[1] or v.x,v[2] or v.y;local d=e.direction;"
        "if d==defines.direction.east then x,y=-y,x elseif d==defines.direction.south then x,y=-x,-y "
        "elseif d==defines.direction.west then x,y=y,-x end;"
        "put({x=e.position.x+x,y=e.position.y+y}) end end;"
        "rcon.print(table.concat(out,';'))"
    )
    raw = _sc(client, lua).strip()
    return {tuple(int(v) for v in entry.split(",")) for entry in raw.split(";") if entry}


def requester_request_count(
    client: RconClient, surface: str, force: str, position: Point, item: str,
) -> int | None:
    """Total ``item`` requested by the built requester chest at ``position``; None without one."""
    lua = (
        "local s=game.surfaces[" + lua_string(surface) + "];local f=game.forces[" + lua_string(force) + "];"
        "local c=nil;for _,e in pairs(s.find_entities_filtered{position={"
        + str(position[0]) + "," + str(position[1]) + "},radius=0.4,name='requester-chest',force=f}) do "
        "if math.abs(e.position.x-(" + str(position[0]) + "))<0.01 and "
        "math.abs(e.position.y-(" + str(position[1]) + "))<0.01 then c=e break end end;"
        "if not c then rcon.print('NONE') return end;"
        "local ok,sections=pcall(function() return c.get_logistic_sections() end);"
        "if not ok or not sections then rcon.print('NONE') return end;"
        "local total=0;for _,section in pairs(sections.sections) do "
        "for i=1,section.filters_count do local slot=section.get_slot(i);"
        "if slot and slot.value then local name=slot.value.name or slot.value;"
        "if name==" + lua_string(item) + " then total=total+(tonumber(slot.min) or 0) end end end end;"
        "rcon.print(math.floor(total))"
    )
    raw = _sc(client, lua).strip()
    return None if raw == "NONE" else int(raw)


def requester_logistic_groups(
    client: RconClient, surface: str, position: Point,
) -> tuple[str, ...]:
    """Named request sections currently attached to one requester chest."""
    lua = (
        "local s=game.surfaces['" + surface + "'];"
        "local c=s.find_entities_filtered{position={"
        + str(position[0]) + "," + str(position[1]) + "},radius=0.4,"
        "name='requester-chest',limit=1}[1];"
        "if not c then rcon.print('NONE') return end;"
        "local sections=c.get_logistic_sections();local out={};"
        "if sections then for _,section in pairs(sections.sections) do "
        "if section.valid and section.group and section.group~='' then "
        "out[#out+1]=section.group end end end;table.sort(out);"
        "rcon.print(table.concat(out,'|'))"
    )
    raw = _sc(client, lua)
    if raw in {"", "NONE"}:
        return ()
    return tuple(group for group in raw.split("|") if group)


def mall_gate_rows_lua(
    force_filter: str, *, include_unconfigured: bool = False, position: Point | None = None,
    bundled: bool = False,
) -> str:
    """Survey assembler gates into ``gates`` on the Lua surface ``s``.

    Bundled rows require a recipe and leave absent control behavior unknown.
    """
    location = "" if position is None else f",position={{{position[0]},{position[1]}}},radius=0.01"
    recipe = 'r.name' if bundled else 'r and r.name or ""'
    circuit_default = 'true' if bundled else 'b~=nil'
    absent_gate = '' if bundled else 'if not b then row.gate=false end;'
    return (
        'local gates={};'
        'for _,e in pairs(s.find_entities_filtered{type="assembling-machine",force='
        + force_filter + location + '}) do '
        'local r=e.get_recipe();local b=e.get_control_behavior();'
        'if r or ' + ('true' if include_unconfigured else 'false') + ' then '
        'local row={entity=e.name,unit_number=e.unit_number,recipe=' + recipe + ','
        'surface=s.name,force=e.force.name,position={e.position.x,e.position.y},'
        'circuit_enabled=' + circuit_default + '};' + absent_gate +
        'if b then local ok,v=pcall(function() return b.circuit_enable_disable end);'
        'if ok and type(v)=="boolean" then row.circuit_enabled=v end;'
        'if b.connect_to_logistic_network==false then row.gate=false end;'
        'local c=b.logistic_condition;c=c and (c.condition or c);'
        'if b.connect_to_logistic_network==true and c and c.first_signal and '
        '(not c.first_signal.type or c.first_signal.type=="item") and '
        '(not c.first_signal.quality or c.first_signal.quality=="normal") and '
        'not c.second_signal and c.constant then '
        'row.gate={signal=c.first_signal.name,comparator=c.comparator,constant=c.constant} end end;'
        'row.requesters={};for _,dx in ipairs({-3,3}) do '
        'local p={e.position.x+dx,e.position.y};'
        'local chest=s.find_entities_filtered{position=p,radius=0.01,name="requester-chest",limit=1}[1];'
        'if chest then local groups={};local sections=chest.get_logistic_sections();'
        'if sections then for _,section in pairs(sections.sections) do '
        'if section.valid and section.group and section.group~="" then groups[#groups+1]=section.group end end end;'
        'table.sort(groups);row.requesters[#row.requesters+1]={position=p,unit_number=chest.unit_number,'
        'force=chest.force.name,groups=groups} end end;'
        'gates[#gates+1]=row end end;'
    )


def mall_gate_survey(
    client: RconClient, surface: str, force: str, *, include_unconfigured=False, position: Point | None = None,
) -> list[dict]:
    """Read real assembler identity and simple logistic gates; never configure.

    Compound, quality-specific and circuit-controlled conditions are ineligible
    for the stock-control slice. Missing/unsupported telemetry fails closed.
    """
    lua = (
        'local s=game.surfaces[' + json.dumps(surface) + '];'
        + mall_gate_rows_lua(json.dumps(force), include_unconfigured=include_unconfigured, position=position)
        + 'rcon.print(helpers.table_to_json(gates))'
    )
    result = json.loads(_sc(client, lua))
    if result == {}:  # Factorio serializes an empty Lua table as an object.
        return []
    if not isinstance(result, list):
        raise ValueError('Mall gate survey did not return a list')
    return result
