# Path: orchestrator/chemical_survey.py
# Purpose: Read-only live shoreline selection for the Nauvis chemical oil cell.

from __future__ import annotations

import json
from collections.abc import Sequence

from orchestrator.live_base import Point, _sc
from tools.rcon_client import RconClient


def petroleum_pipes(
    client: RconClient, surface: str, force: str,
    refineries: Sequence[Point], headers: Sequence[Point],
    minimum: Point, maximum: Point, *, unmarked_taps: bool = False,
) -> tuple[set[tuple[int, int]], set[tuple[int, int]], set[tuple[int, int]]]:
    """Find same-force plain pipes on a header joined to a standing refinery output."""
    ready = " and not e.to_be_deconstructed()" if unmarked_taps else ""
    lua = (
        f"local s=game.surfaces[{json.dumps(surface)}];local f=game.forces[{json.dumps(force)}];"
        "local out={taps={},network={},gas={}};if not s or not f then rcon.print(helpers.table_to_json(out));return end;"
        "local function segment(e,i) "
        "local ok,id,fluid,filter=pcall(function() return e.get_fluid_segment_id(i),"
        "e.get_fluid_segment_fluid(i),e.get_fluid_segment_filter(i) end);"
        "if ok then return id,fluid and fluid.name,filter and filter.name end end;"
        "local function pure(fluid,filter) "
        "return (fluid=='petroleum-gas' or filter=='petroleum-gas') "
        "and (not fluid or fluid=='petroleum-gas') and (not filter or filter=='petroleum-gas') end;"
        "local function exact(name,x,y) local e=s.find_entity(name,{x,y});"
        "if e and e.force==f and e.position.x==x and e.position.y==y then return e end end;"
        f"local producers=helpers.json_to_table({json.dumps(json.dumps(refineries))});"
        f"local headers=helpers.json_to_table({json.dumps(json.dumps(headers))});"
        "local refinery_segments={};for _,p in ipairs(producers) do local e=exact('oil-refinery',p[1],p[2]);"
        "if e then local r=e.get_recipe();"
        "if r and (r.name=='basic-oil-processing' or r.name=='advanced-oil-processing') then "
        "for i=1,e.fluids_count do local box=e.get_fluid_box_prototype(i);"
        "if type(box)=='table' then box=box[1] end;"
        "if box and box.production_type=='output' then "
        "for _,neighbor in pairs(e.get_fluid_box_neighbours(i) or {}) do "
        "if neighbor.entity.force==f then local n,fluid,filter=segment(neighbor.entity,neighbor.index);"
        "if n and n>0 and pure(fluid,filter) then refinery_segments[n]=true end end end end end end end end;"
        "local id=nil;for _,p in ipairs(headers) do local e=exact('pipe',p[1]+0.5,p[2]+0.5);"
        "if e then local n,fluid,filter=segment(e,1);"
        "if refinery_segments[n] and pure(fluid,filter) then id=n;break end end end;"
        f"local area={{{{{minimum[0]},{minimum[1]}}},{{{maximum[0]},{maximum[1]}}}}};"
        "for _,e in pairs(s.find_entities_filtered{area=area,type={'pipe','pipe-to-ground'}}) do "
        "local n,fluid,filter=segment(e,1);local same=id~=nil and n==id;"
        "local point={math.floor(e.position.x),math.floor(e.position.y)};"
        "if same or fluid=='petroleum-gas' or filter=='petroleum-gas' then out.gas[#out.gas+1]=point end;"
        "if same then out.network[#out.network+1]=point end;"
        f"if same and e.force==f and e.name=='pipe' and pure(fluid,filter){ready} then out.taps[#out.taps+1]=point end;"
        "end;rcon.print(helpers.table_to_json(out))"
    )
    reply = json.loads(_sc(client, lua))
    return (
        {tuple(tile) for tile in reply["taps"]},
        {tuple(tile) for tile in reply["network"]},
        {tuple(tile) for tile in reply["gas"]},
    )


def pipeline_pipe_conflict(client: RconClient, surface: str, force: str, fluid: str,
                           installed: Sequence[dict]) -> str | None:
    """Return the first installed packet pipe whose native signature is incompatible."""
    payload = [{k: action[k] for k in ("entity", "position") if k in action}
               | {"direction": action.get("direction", "north")} for action in installed]
    lua = (
        f"local s=game.surfaces[{json.dumps(surface)}];local f=game.forces[{json.dumps(force)}];"
        f"local fluid={json.dumps(fluid)};local points=helpers.json_to_table({json.dumps(json.dumps(payload))});"
        "for _,a in ipairs(points) do local p=a.position;local e=s.find_entity(a.entity,p);"
        "local ok=false;if e and e.force==f and e.position.x==p.x and e.position.y==p.y "
        "and (e.type=='pipe' or e.direction==defines.direction[a.direction]) then "
        "local current=e.get_fluid_segment_fluid(1);local filter=e.get_fluid_segment_filter(1);"
        "ok=(not current or current.name==fluid) and (not filter or filter.name==fluid) end;"
        "if not ok then rcon.print(a.entity..' at ('..p.x..', '..p.y..')');return end end;"
        "rcon.print('OK')"
    )
    reply = _sc(client, lua)
    return None if reply == "OK" else reply[:160]


def nearest_offshore_pump_site(
    client: RconClient, surface: str, near: Point, *, search_radius: float = 400.0,
    allowed_directions: Sequence[str] | None = None,
) -> dict | None:
    """Nearest shoreline where an offshore pump and land pipe can exist."""
    allowed = tuple(allowed_directions or ("north", "east", "south", "west"))
    if not allowed or set(allowed) - {"north", "east", "south", "west"}:
        raise ValueError("allowed offshore-pump directions must be cardinal")
    min_x, min_y = near[0] - search_radius, near[1] - search_radius
    max_x, max_y = near[0] + search_radius, near[1] + search_radius
    lua = (
        "local s=game.surfaces['" + surface + "'];local nx,ny=" + str(near[0]) + "," + str(near[1]) + ";"
        # Each tuple starts with the ENTITY direction (toward water), followed
        # by the opposite landward vector and adjacent pipe coordinate.
        "local specs={{'south',0,-1,0.5,-0.5,0,-2},{'west',1,0,1.5,0.5,2,0},"
        "{'north',0,1,0.5,1.5,0,2},{'east',-1,0,-0.5,0.5,-2,0}};"
        "local allowed={" + ",".join("['" + direction + "']=true" for direction in allowed) + "};"
        "local best=nil;local bd=1e18;"
        "for _,t in pairs(s.find_tiles_filtered{name={'water','deepwater'},area={{" +
        str(min_x) + "," + str(min_y) + "},{" + str(max_x) + "," + str(max_y) + "}}}) do "
        "local x,y=t.position.x,t.position.y;for _,p in ipairs(specs) do "
        "local n=s.get_tile(x+p[2],y+p[3]).name;"
        "if n~='water' and n~='deepwater' then local px,py=x+p[4],y+p[5];"
        "local ox,oy=x+p[6],y+p[7];local clear=true;"
        "local qx,qy=-p[3],p[2];for side=-1,1 do "
        "local wn=s.get_tile(x+qx*side,y+qy*side).name;"
        "local ln=s.get_tile(x+p[2]+qx*side,y+p[3]+qy*side).name;"
        "if (wn~='water' and wn~='deepwater') or ln=='water' or ln=='deepwater' then clear=false end end;"
        "for step=1,4 do local tx=x+p[2]*step;local ty=y+p[3]*step;"
        "local tn=s.get_tile(tx,ty).name;if tn=='water' or tn=='deepwater' then clear=false end end;"
        "local dir=defines.direction[p[1]];if allowed[p[1]] and clear and s.can_place_entity{name='offshore-pump',"
        "position={px,py},direction=dir,force='neutral'} then local d=(px-nx)^2+(py-ny)^2;"
        "if d<bd then bd=d;best={px,py,ox,oy,p[1]} end end end end end;"
        "if not best then rcon.print('NONE') else rcon.print(table.concat(best,' ')) end"
    )
    raw = _sc(client, lua)
    if raw == "NONE":
        return None
    px, py, ox, oy, direction = raw.split()
    return {
        "position": (float(px), float(py)), "output": (float(ox), float(oy)),
        "resource": "water", "direction": direction,
    }
