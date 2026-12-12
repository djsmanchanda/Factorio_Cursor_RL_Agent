# Path: orchestrator/science_feed_readback.py | Purpose: Sample a funded science side feed and its downstream consumers at one tick.
"""Diagnostic only. An ACK is not installation; stock at a merge cannot identify its source."""

from orchestrator import dedicated_science as science, live_base
from orchestrator.operation_invocations import plan_sha256

MAX_MACHINES = 4


def _request(row, item):
    # Never survey a draft continuation, the upstream row, or a nearby mall assembler.
    row = {**row, "packets": [p for p in row["packets"] if p["ack"]]}
    feed = row["supplemental_input"]
    part = feed["ingredient"]
    route = feed["plan"]["phases"][0]["actions"]
    targets = science._hardware(row, item)
    graph = {t["p"]: t for t in targets}
    intake = tuple(feed["intake"][:2])
    last = science._position(route[-1])
    predecessor, = (p for p in graph[intake]["up"] if p != last)
    # A join at the very start of the row has an external original predecessor.
    x, y, heading = row["sources"][part]
    graph[(x, y)] = {"p": (x, y), "n": "transport-belt", "d": heading}
    points = {"source": tuple(feed["source"][:2]), "first": science._position(route[0]),
              "last": last, "predecessor": predecessor, "intake": intake}
    participants = []
    for machine in science._flow_machines(row, item, targets):
        arm = machine["inlets"].get(part)
        if not arm:
            continue
        try:
            science._trace_segment(graph, intake, arm["pick"], 4)
        except ValueError:  # The original pickup can be upstream of the new join.
            continue
        participants.append((machine["position"], arm))
    if not participants:
        raise ValueError("No downstream ingredient pickup")
    machines = []
    for i in science._sample_indices(len(participants), MAX_MACHINES):
        p, arm = participants[i]
        pickup = next((key for key, pos in points.items() if pos == arm["pick"]), f"pickup_{i}")
        points[pickup] = arm["pick"]
        machines.append({"p": p, "n": graph[p]["n"], "pickup": pickup,
                         "arm": {key: arm[key] for key in ("p", "n", "d")}})
    belts = {key: {k: graph[p][k] for k in ("p", "n", "d", "u", "peer", "unit") if k in graph[p]}
             for key, p in points.items()}
    # Check the two native seams; do not walk an arbitrarily long route in the game.
    belts["first"]["up"] = [points["source"]]
    belts["intake"]["up"] = [predecessor, last]
    return {"item": item, "ingredient": part, "ack": feed["ack"], "route_length": len(route),
            "participants": len(participants), "belts": belts, "machines": machines}


_READ = """
local s,f=game.surfaces.nauvis,game.forces.player
if not s or not f then return rcon.print('{}') end
local status,direction={},{}
for name,id in pairs(defines.entity_status) do status[id]=name end
for name,id in pairs(defines.direction) do direction[id]=name end
local function at(e,p)
  return e and e.valid and e.force==f and e.position.x==p[1] and e.position.y==p[2]
end
local function entity(t,r)
  local found=s.find_entities_filtered{position=t.p,radius=0.01,force=f,name=t.n,limit=2}
  local e=found[1]
  if #found~=1 or not at(e,t.p) or e.name~=t.n then return nil,'missing_or_ambiguous' end
  r.unit=e.unit_number
  if t.d then r.direction=direction[e.direction] end
  if e.to_be_deconstructed()~=false then return nil,'deconstructing' end
  if not r.unit or (t.unit and r.unit~=t.unit) then return nil,'unit_changed' end
  if t.d and r.direction~=t.d then return nil,'direction_changed' end
  return e
end
local function belt(e,t,r)
  if t.u then
    r.underground_type=e.belt_to_ground_type
    if r.underground_type~=t.u or not at(e.underground_belt_neighbour,t.peer) then return 'tunnel_changed' end
  end
  local n=e.get_max_transport_line_index()
  if n<1 or n>8 then return 'line_limit' end
  local lanes={}
  for i=1,n do
    local lane,count={},0
    for _,stack in pairs(e.get_transport_line(i).get_contents()) do
      count=count+1
      if count>16 then return 'contents_limit' end
      local name=stack.name
      local quality=stack.quality
      if quality and type(quality)~='string' then quality=quality.name end
      if quality and quality~='normal' then name=name..'@'..quality end
      lane[name]=(lane[name] or 0)+stack.count
    end
    lanes[i]=lane
  end
  r.lanes=lanes
  if t.up then
    local inputs=e.belt_neighbours.inputs
    if #inputs~=#t.up then return 'inputs_changed' end
    for _,p in ipairs(t.up) do
      if not at(inputs[1],p) and not at(inputs[2],p) then return 'inputs_changed' end
    end
  end
end
local function machine(e,t,r)
  local recipe,quality=e.get_recipe()
  r.recipe=recipe and recipe.name
  if r.recipe~=q.item or (quality and quality~='normal' and quality.name~='normal') then return 'recipe_changed' end
  r.status=status[e.status]; r.active=e.active; r.energy=e.energy; r.crafts=e.products_finished
  local input=e.get_inventory(defines.inventory.crafter_input or defines.inventory.assembling_machine_input)
  local output=e.get_output_inventory()
  if input then r.input=input.get_item_count(q.ingredient) end
  if output then r.output=output.get_item_count(q.item) end
  local a=entity(t.arm,{})
  local p=q.belts[t.pickup].p
  if not a or a.drop_target~=e then return 'inlet_changed' end
  if a.pickup_target then
    if not at(a.pickup_target,p) then return 'inlet_changed' end
  elseif a.pickup_position.x~=p[1] or a.pickup_position.y~=p[2] then return 'inlet_changed' end
  r.arm_unit=a.unit_number; r.arm_status=status[a.status]
end
local function sample(t,read)
  local r={position=t.p,name=t.n}
  local ok,reason=pcall(function()
    local e,why=entity(t,r)
    if not e then return why end
    return read(e,t,r)
  end)
  if not ok then r.unknown='native_read_failed' else r.unknown=reason end
  return r
end
local result={tick=game.tick,surface=s.name,surface_index=s.index,force=f.name,force_index=f.index,
              binding=q.binding,belts={},machines={}}
for role,t in pairs(q.belts) do result.belts[role]=sample(t,belt) end
for i,t in ipairs(q.machines) do result.machines[i]=sample(t,machine) end
rcon.print(helpers.table_to_json(result))
"""


def _count(n, minimum=0):
    return type(n) is int and minimum <= n <= 2**53 - 1


def _check(row, target, item):
    if row["position"] != list(target["p"]) or row["name"] != target["n"]:
        raise ValueError("Wrong sample target")
    if "unit" in target:
        row["expected_unit"] = target["unit"]
    if "d" in target and target["d"] != row.get("direction"):
        row["expected_direction"] = target["d"]
    if row.get("unknown"):
        return
    if not _count(row.get("unit"), 1) or ("unit" in target and row["unit"] != target["unit"]):
        raise ValueError("Wrong native identity")
    if "d" in target:
        if row.get("direction") != target["d"] or row.get("underground_type") != target.get("u"):
            raise ValueError("Wrong belt heading")
        lanes = row.get("lanes")
        if (not isinstance(lanes, list) or not 1 <= len(lanes) <= 8
                or not all(isinstance(lane, dict) and len(lane) <= 16 and all(_count(n) for n in lane.values())
                           for lane in lanes)):
            row["unknown"] = "contents_unavailable"
    else:
        if row.get("recipe") != item:
            raise ValueError("Wrong machine recipe")
        for key in ("energy", "active", "status", "input", "output", "crafts", "arm_unit", "arm_status"):
            row.setdefault(key, None)
        energy = row["energy"]
        row["powered"] = None
        if type(energy) in (int, float) and 0 <= energy < float("inf") and isinstance(row["status"], str):
            row["powered"] = energy > 0 and row["status"] not in {
                "no_power", "not_connected_to_electric_network", "not_plugged_in_electric_network"}
        if (row["powered"] is None or type(row["active"]) is not bool or not isinstance(row["arm_status"], str)
                or not _count(row["arm_unit"], 1) or not all(_count(row[k]) for k in ("input", "output", "crafts"))):
            row["unknown"] = "machine_read_incomplete"


def _craft_window(old, new):
    # Checkpoint siblings can share the episode, geometry, units and even the same ticks.
    if (not isinstance(new["run_id"], str) or not new["run_id"].strip() or not old
            or new["participants"] != len(new["machines"])):
        return None
    try:
        live_base._validate_query_scope(old, science.SURFACE, science.FORCE)
        if (new["state"] != "sampled" or old["state"] != "sampled"
                or any(old[k] != new[k] for k in ("binding", "run_id", "episode_id", "ack", "surface_index", "force_index"))
                or new["tick"] <= old["tick"]
                or any(old["belts"][k]["unit"] != b["unit"] for k, b in new["belts"].items())):
            return None
        crafts = 0
        for a, b in zip(old["machines"], new["machines"], strict=True):
            if (any(a[k] != b[k] for k in ("unit", "arm_unit", "recipe", "position"))
                    or not _count(a["crafts"]) or a["crafts"] > b["crafts"]):
                return None
            crafts += b["crafts"] - a["crafts"]
        ticks = new["tick"] - old["tick"]
        return {"from_tick": old["tick"], "ticks": ticks, "crafts": crafts, "crafts_per_s": 60 * crafts / ticks}
    except (TypeError, ValueError, KeyError):
        return None


def observe_feed(session, item, *, ingredient=None, run_id=None, previous=None):
    """Read one acknowledged sidecar route, including on later planner observations.

    ``input`` counts the named ingredient; ``output`` counts the recipe product.
    Pass the prior result and a unique, uninterrupted run ID for a craft window
    across all downstream participants (None if incomparable). Neither proves delivery.
    """
    context = {"item": item, "delivery": "unknown", "craft_window": None}
    try:
        bridge = getattr(session, "bridge", session)
        if bridge.episode_id != session.episode_id or bridge.script_output != session.script_output:
            return dict(context, state="unknown", reason="session_mismatch")
        row = science._load(session)["rows"].get(item, {})
        feed = row.get("supplemental_input")
        if not feed or not feed["ack"]:
            return dict(context, state="unknown", reason="not_acknowledged")
        if ingredient is not None and feed["ingredient"] != ingredient:
            return dict(context, state="unknown", reason="ingredient_mismatch")
        q = _request(row, item)
        context.update(episode_id=session.episode_id, run_id=run_id,
                       **{k: v for k, v in q.items() if k not in ("belts", "machines")})
        q["binding"] = plan_sha256({**q, "episode_id": session.episode_id, "run_id": run_id})
    except (OSError, RuntimeError, AttributeError, TypeError, ValueError, OverflowError, KeyError, IndexError):
        return dict(context, state="unknown", reason="invalid_manifest")
    try:
        lua = "local q=" + science._lua_payload(q) + ";" + " ".join(_READ.splitlines())
        raw = live_base.run_silent_command(session.client, lua)
        if not isinstance(raw, str) or len(raw) > 65_536:
            raise ValueError("Invalid readback")
        data = live_base._diagnostic_json(raw)
        live_base._validate_query_scope(data, science.SURFACE, science.FORCE)
        if data["binding"] != q["binding"] or data["belts"].keys() != q["belts"].keys():
            raise ValueError("Wrong feed request")
        for key, belt in data["belts"].items():
            _check(belt, q["belts"][key], item)
        for machine, target in zip(data["machines"], q["machines"], strict=True):
            machine["pickup"] = target["pickup"]
            _check(machine, target, item)
        rows = [*data["belts"].values(), *data["machines"]]
        state = "partial" if any(r.get("unknown") for r in rows) else "sampled"
        if state == "sampled":
            # On a one-tile addition first and last are legitimately the same entity.
            units = {r["unit"] for r in rows} | {m["arm_unit"] for m in data["machines"]}
            if len(units) != len({tuple(r["position"]) for r in rows}) + len(data["machines"]):
                raise ValueError("Inconsistent entity identities")
        result = {**data, **context, "state": state}
        result["craft_window"] = _craft_window(previous, result)
        return result
    except (OSError, RuntimeError, AttributeError, TypeError, ValueError, KeyError, IndexError):
        return dict(context, state="unknown", reason="read_failed")


class FeedMonitor:
    """One optional journal observation per decision; never update the scoring or stall inputs."""

    # Native samples are cheap near commissioning; spread later probes across the demand cycle.
    OFFSETS = (1800, 3600, 5400, 7200, 10800, 14400, 18000, 27000, 36000, 54000, 90000, 180000)

    def __init__(self, run_id):
        self.run_id = run_id
        self._seen = set()
        self._watching = {}

    def _read(self, session, key, tick, previous=None):
        reading = observe_feed(session, key[0], ingredient=key[1], run_id=self.run_id, previous=previous)
        if reading.get('tick', tick) < tick:
            return dict(item=key[0], ingredient=key[1], state='unknown', reason='stale_tick',
                        delivery='unknown', craft_window=None)
        return reading

    def sample(self, session, result, tick):
        """Bind at most once at ACK and again at verification. Never backfill missed ticks."""
        if not _count(tick):
            return None
        if result.get('operation') == 'science_feed_capacity':
            params = result['params']
            key = (params['item'], params['ingredient'])
            verified = result.get('ok') is True and result.get('code') == 'science_input_verified'
            if (verified or result.get('code') in {'dedicated_science_input_construction',
                                                   'dedicated_science_input_readback_required'}):
                event = 'verified' if verified else 'acknowledged'
                if (key, event) not in self._seen and (key, 'verified') not in self._seen:
                    reading = self._read(session, key, tick)
                    if reading.get('reason') == 'not_acknowledged':
                        return None
                    self._seen.add((key, event))
                    if verified:
                        self._watching[key] = (tick, 0, reading)
                    return {**reading, 'event': event if reading.get('ack') else 'unverified',
                            'trigger_tick': tick, 'operation_id': result.get('operation_id')}
        for key, (start, index, previous) in self._watching.items():
            elapsed = tick - start
            if index >= len(self.OFFSETS) or elapsed < self.OFFSETS[index]:
                continue
            while index < len(self.OFFSETS) and elapsed >= self.OFFSETS[index]:
                index += 1
            reading = self._read(session, key, tick, previous)
            self._watching[key] = (start, index, reading)
            return {**reading, 'event': 'followup', 'trigger_tick': tick, 'verified_trigger_tick': start}
        return None
