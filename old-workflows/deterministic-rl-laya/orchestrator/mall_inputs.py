# Path: orchestrator/mall_inputs.py | Purpose: Read same-tick shortages along the supply paths of occupied mall slots.
"""Supplement the production census without another command or any production credit."""

from itertools import islice

MAX_SLOTS = 64


def slot_requests(cells):
    """Pin the observed recipe and both ends of the requester handoff."""
    return [{"unit": c["unit_number"], "recipe": c["recipe"], "requester": c.get("requester_unit_number")}
            for c in (cells or ())[:MAX_SLOTS] if c.get("unit_number") and c.get("recipe")]


# Index the existing force-scoped production survey. Read inventories only
# for actual ingredient waits, and enqueue producers only for observed deficits.
SURVEY = """
local function trace_slots()
  local rows,slots,queue,queued,products={},{},{},{},{}
  local out={machines=rows,limited=false}
  local raw={}
  local function issue(stage,id)
    out.limited=true
    out.issue_count=(out.issue_count or 0)+1
    out.first_issue=out.first_issue or {stage=stage,unit=id}
  end
  local function enqueue(id)
    if not queued[id] then
      if #queue>=96 then out.limited=true; return end
      queue[#queue+1]=id; queued[id]=true
    end
  end
  for _,q in ipairs(request.mall) do slots[q.unit]=q; enqueue(q.unit) end
  local function index_products(id,v)
    -- Factorio 2.1 wraps the previous furnace recipe and quality together.
    -- Its name field is the prototype. Keep this hint out of current production.
    local recipe=v.recipe
    if not v.current and type(recipe.name)~='string' then recipe=recipe.name end
    if not recipe or not recipe.products then return false end
    v.recipe=recipe
    for _,product in pairs(recipe.products) do
      local list=products[product.name] or {}
      list[#list+1]=id; products[product.name]=list
    end
    return true
  end
  for id,v in pairs(candidates) do
    local ok,indexed=pcall(index_products,id,v)
    if not ok or not indexed then issue('products',id) end
  end
  local function check_requester(c,part)
    local point=c.get_logistic_point(defines.logistic_member_index.logistic_container)
    local net=point and point.logistic_network
    if point then part.connected=net~=nil end
    if net then
      part.network=tostring(net.network_id)
      part.network_stock=net.get_item_count(part.item)
    end
    local inv=c.get_inventory(defines.inventory.chest)
    if inv then
      part.chest=inv.get_item_count(part.item)
      part.room=inv.get_insertable_count(part.item)
    end
    if point and point.targeted_items_deliver then
      part.incoming=0
      for _,d in pairs(point.targeted_items_deliver) do
        if d.name==part.item then part.incoming=part.incoming+d.count end
      end
    end
    local sections=c.get_logistic_sections()
    if sections then
      local requested=0
      for _,section in pairs(sections.sections) do
        if section.active then
          for index=1,section.filters_count do
            local filter=section.get_slot(index)
            if filter and filter.value and filter.value.name==part.item then
              requested=requested+(filter.min or 0)*(section.multiplier or 1)
            end
          end
        end
      end
      part.requested=requested
    end
  end
  local function read_control(e)
    local b=e.get_control_behavior()
    if not b then return end
    local gate={circuit=b.circuit_enable_disable}
    if not b.connect_to_logistic_network then return gate end
    local condition=b.logistic_condition
    local c=condition and (condition.condition or condition)
    local sig=c and c.first_signal
    if not sig or not sig.name or (sig.type and sig.type~='item')
        or (sig.quality and sig.quality~='normal') or c.second_signal
        or not c.constant or not c.comparator then return gate end
    gate.signal=sig.name
    gate.comparator=c.comparator
    gate.constant=c.constant
    gate.fulfilled=condition.fulfilled
    local net=s.find_logistic_network_by_position(e.position,f)
    gate.covered=net~=nil
    if net then
      gate.network=tostring(net.network_id)
      gate.stock=net.get_item_count(sig.name)
    end
    return gate
  end
  local function inspect(id)
    local v,q=candidates[id],slots[id]
    if not v or (q and (not v.current or v.recipe.name~=q.recipe)) then return end
    local e,r=v.entity,v.recipe
    local row={unit=id,recipe=r.name,status=names[e.status],position=e.position,
               current=v.current,crafts=e.products_finished,missing={},outputs={}}
    if row.status=='disabled_by_control_behavior' and e.type=='assembling-machine' then
      local ok,gate=pcall(read_control,e)
      if ok then row.control=gate else issue('control',id) end
    end
    local arm,chest
    for _,a in pairs(s.find_entities_filtered{position=e.position,radius=4,type='inserter',force=f}) do
      if not a.to_be_deconstructed() then
        if a.pickup_target==e then
          local dest=a.drop_target
          local d={unit=a.unit_number,status=names[a.status]}
          if dest and dest.force==f then
            d.destination=dest.name
            if dest.type=='logistic-container' and not dest.to_be_deconstructed() then
              local mode=dest.prototype.logistic_mode
              if mode=='passive-provider' or mode=='active-provider' or mode=='storage' then
                d.provider=dest.unit_number
                local net=dest.logistic_network
                if net then d.network=tostring(net.network_id) end
              end
            end
          end
          table.insert(row.outputs,d)
        elseif q and a.drop_target==e and a.pickup_target then
          local c=a.pickup_target
          if c.force==f and c.unit_number==q.requester and c.name=='requester-chest'
              and not c.to_be_deconstructed() then
            if arm then row.ambiguous_input=true end
            arm=a; chest=c
          end
        end
      end
    end
    if row.ambiguous_input then arm=nil; chest=nil end
    if q then
      row.requester=q.requester
      row.mall=true
      if arm then row.arm=arm.unit_number; row.arm_status=names[arm.status] end
    end
    if row.status=='item_ingredient_shortage' or row.status=='no_ingredients'
        or row.status=='fluid_ingredient_shortage' or row.status=='no_input_fluid' then
      local inv=e.get_inventory(defines.inventory.crafter_input or defines.inventory.assembling_machine_input)
      for _,ingredient in pairs(r.ingredients) do
        local have
        if ingredient.type=='item' and inv then have=inv.get_item_count(ingredient.name)
        elseif ingredient.type=='fluid' and e.fluidbox then
          have=0
          for k=1,#e.fluidbox do
            local fluid=e.fluidbox[k]
            if fluid and fluid.name==ingredient.name then have=have+fluid.amount end
          end
        end
        if have and have<ingredient.amount then
          local part={item=ingredient.name,kind=ingredient.type,required=ingredient.amount,have=have,suppliers={}}
          if chest and ingredient.type=='item' then
            local h=arm.held_stack
            part.hand=h.valid_for_read and h.name==part.item and h.count or 0
            check_requester(chest,part)
          end
          local producers=products[ingredient.name] or {}
          table.sort(producers,function(a,b)
            if (slots[a]~=nil)~=(slots[b]~=nil) then return slots[a]~=nil end
            return a<b
          end)
          for index,supplier in ipairs(producers) do
            if index>96 then out.limited=true; break end
            table.insert(part.suppliers,supplier); enqueue(supplier)
          end
          if #producers==0 then raw[part.item]=true end
          table.insert(row.missing,part)
        elseif not have then row.partial=true end
      end
    end
    return row
  end
  local index=1
  while index<=#queue do
    local id=queue[index]; index=index+1
    local ok,row=pcall(inspect,id)
    if not ok then issue('machine',id)
    elseif row then rows[tostring(id)]=row end
  end
  -- A drill target is evidence about extraction, not a proved belt link.
  local function survey_drills()
    local drills=s.find_entities_filtered{type='mining-drill',force=f,limit=129}
    if #drills>128 then out.limited=true end
    out.extraction={}
    for index,d in ipairs(drills) do
      if index>128 then break end
      local target=d.mining_target
      if target and raw[target.name] and not d.to_be_deconstructed() then
        local counts=out.extraction[target.name] or {}
        local state=names[d.status] or 'unknown'
        counts[state]=(counts[state] or 0)+1
        out.extraction[target.name]=counts
      end
    end
  end
  if next(raw) and not pcall(survey_drills) then issue('extraction') end
  return out
end
local ok,trace=pcall(trace_slots)
if ok then result.mall=trace
else result.mall={unavailable=true,limited=true,issue_count=1,first_issue={stage='survey'}} end
"""

_STARVED = {"item_ingredient_shortage", "no_ingredients", "fluid_ingredient_shortage", "no_input_fluid"}
_NO_POWER = {"no_power", "not_plugged_in_electric_network"}


def _delivery(row, part):
    """Identify a local wait before following possible upstream production."""
    if part["kind"] != "item" or not row.get("mall"):
        return None
    if not row.get("arm"):
        return "requester link unverified"
    if row.get("arm_status") in _NO_POWER:
        return "input inserter unpowered"
    if row.get("arm_status") in {"disabled_by_control_behavior", "disabled_by_script"}:
        return "input inserter " + row["arm_status"].replace("_", " ")
    short = part["required"] - part["have"]
    local = part.get("hand", 0) + part.get("chest", 0)
    if local >= short:
        return "in inserter hand" if part.get("hand", 0) >= short else "stock at requester"
    if part.get("connected") is False:
        return "requester outside logistics"
    if "connected" not in part:
        return "requester network unknown"
    if part.get("room") == 0 and not part.get("chest"):
        return "no requester space for item"
    if part.get("incoming", 0) + local >= short:
        return "delivery targeted, arrival unverified"
    if part.get("requested") == 0:
        return "no active request"
    if part.get("network_stock", 0) >= short - local:
        return "network stocked, awaiting delivery"
    return None


def _control_note(row):
    gate = row.get("control") or {}
    notes = []
    if gate.get("signal"):
        condition = f"{gate['signal']} {gate['comparator']} {gate['constant']}"
        if gate.get("covered") is False:
            condition += ", machine outside logistics"
        elif "stock" in gate:
            condition += f", stock {gate['stock']} on network {gate['network']}"
        if isinstance(gate.get("fulfilled"), bool):
            condition += ", condition met" if gate["fulfilled"] else ", condition unmet"
        notes.append(condition)
    if gate.get("circuit"):
        notes.append("circuit control enabled")
    return ", ".join(notes)


def _paths(rows, extraction, unit, trail=()):
    if unit in trail:
        yield f"cycle at #{unit}"
        return
    if len(trail) >= 10:
        yield "depth limit"
        return
    row = rows.get(str(unit))
    if not row:
        yield f"#{unit} unverified"
        return
    name = f"{row['recipe']} #{unit}"
    if not row.get("current"):
        name += " (previous recipe)"
    status = row.get("status", "unknown")
    if status not in _STARVED:
        detail = ", ".join(filter(None, (status.replace("_", " "), _control_note(row))))
        yield f"{name} ({detail})"
        return
    if not row.get("missing") or row.get("partial"):
        yield f"{name} (input unknown)"
    # Show the first explanation for each input before additional suppliers.
    branches = [_ingredient_paths(rows, extraction, row, name, part, trail + (unit,))
                for part in row.get("missing") or ()]
    while branches:
        for branch in branches.copy():
            path = next(branch, None)
            if path is None:
                branches.remove(branch)
            else:
                yield path


def _ingredient_paths(rows, extraction, row, name, part, trail):
    step = f"{name} → {part['item']} {part['have']:g}/{part['required']:g}"
    if reason := _delivery(row, part):
        yield f"{step} ({reason})"
        return
    if 0 < part.get("requested", 0) < part["required"] - part["have"] - part.get("hand", 0):
        step += " (request target below remaining craft inputs)"
    suppliers = part.get("suppliers") or ()
    if not suppliers:
        states = extraction.get(part["item"])
        if states:
            counts = ", ".join(f"{n} {status.replace('_', ' ')}" for status, n in sorted(states.items()))
            yield f"{step} (drills observed {counts}, route unverified)"
        else:
            yield f"{step} (no observed source)"
        return

    def direct(source):
        producer = rows.get(str(source)) or {}
        return bool(part.get("network")) and any(
            arm.get("network") == part["network"] for arm in producer.get("outputs") or ())

    for source in sorted(suppliers, key=direct, reverse=True):
        producer = rows.get(str(source)) or {}
        outputs = producer.get("outputs") or ()
        if part.get("network") and producer:
            linked = [arm for arm in outputs if arm.get("network") == part["network"]]
            if not linked:
                if any(a.get("provider") for a in outputs):
                    yield f"{step} (#{source} provider outside requester network)"
                    continue
                # Furnaces can reach a common provider by belt. Preserve the
                # upstream observation without asserting delivery.
                for tail in _paths(rows, extraction, source, trail):
                    yield f"{step} (no direct provider link) → {tail}"
                continue
            if all(a.get("status") in _NO_POWER for a in linked):
                yield f"{step} (#{source} output inserter unpowered)"
                continue
        for tail in _paths(rows, extraction, source, trail):
            yield f"{step} → {tail}"


def _requester_progress(row, before, ticks):
    """Follow a targeted item only across unchanged physical endpoints."""
    if (not before or not row.get("current") or not before.get("current")
            or any(row.get(k) is None or row[k] != before.get(k) for k in
                   ("unit", "recipe", "requester", "arm"))):
        return {}
    old = {p["item"]: p for p in before.get("missing") or () if p.get("incoming")}
    progress = {}
    for part in row.get("missing") or ():
        prior = old.get(part["item"])
        if (not prior or not part.get("network") or prior.get("network") != part["network"]
                or not part.get("incoming") or prior.get("required") != part.get("required")):
            continue
        fields = ("chest", "hand", "have")
        if (any(type(p.get(k)) is not int for p in (part, prior) for k in fields)
                or any(type(r.get("crafts")) is not int for r in (row, before))
                or row["crafts"] < before["crafts"]):
            continue
        delta = sum(part[k] - prior[k] for k in fields)
        crafts = row["crafts"] - before["crafts"]
        progress[part["item"]] = dict(window_ticks=ticks, craft_delta=crafts, local_stock_delta=delta,
                                      progress_observed=crafts > 0 or delta > 0)
    return progress


def diagnose(sample, cells, loans, *, previous=None):
    """Retain branch evidence once per unit and compact readable paths per slot."""
    trace = (sample or {}).get("mall") or {}
    rows = trace.get("machines") or {}
    extraction = trace.get("extraction") or {}
    slots = []
    limited = bool(trace.get("limited") or len(cells or ()) > MAX_SLOTS)
    for cell in (cells or ())[:MAX_SLOTS]:
        unit, recipe = cell.get("unit_number"), cell.get("recipe")
        row = rows.get(str(unit)) or {}
        if row.get("unit") != unit or not row.get("current") or row.get("recipe") != recipe:
            row = {}
        matches = [loan for loan in loans or () if cell.get("loaned") and cell.get("requester_position")
                   and loan.get("requester_position") == cell["requester_position"]
                   and loan.get("side") == cell.get("side") and loan.get("current_recipe") == recipe]
        order = matches[0].get("making") if len(matches) == 1 else None
        state = row.get("status", "unknown")
        paths = list(islice(_paths(rows, extraction, unit), 9)) if state in _STARVED else []
        if any(path.endswith("depth limit") for path in paths):
            limited = True
        if len(paths) > 8:
            limited = True
            paths[8] = "additional paths omitted"
        slots.append({"unit": unit, "recipe": recipe, "order": order, "status": state,
                      "position": cell.get("position"), "paths": paths, "control_note": _control_note(row)})
        start, end = (previous or {}).get("tick"), (sample or {}).get("tick")
        if type(start) is int and type(end) is int and end > start:
            prior = ((previous.get("mall") or {}).get("machines") or {}).get(str(unit))
            if progress := _requester_progress(row, prior, end - start):
                slots[-1]["targeted_delivery"] = progress
    unknown = sum(s["status"] == "unknown" for s in slots)
    return {"tick": (sample or {}).get("tick"), "slots": slots, "machines": rows,
            "limited": limited, "extraction": extraction, "unknown": unknown, "starved": sum(bool(s["paths"]) for s in slots),
            "issue_count": trace.get("issue_count", 0), "first_issue": trace.get("first_issue"),
            "available": cells is not None and (not cells or (bool(trace) and not trace.get("unavailable")))}


def summary(trace):
    """Bound the runner log. Full per-slot branches remain in the decision record."""
    paths = [(f"{s['order']} via " if s["order"] and s["order"] != s["recipe"] else "") + s["paths"][0]
             for s in trace["slots"] if s["paths"]]
    if paths or trace.get("first_issue"):
        parts = paths[:3]
        if issue := trace.get("first_issue"):
            unit = f" #{issue['unit']}" if issue.get("unit") else ""
            parts.append(f"{trace['issue_count']} read errors, first at {issue['stage']}{unit}")
        return f"MALL INPUTS t{trace['tick']} ({len(paths)} known waits) " + " | ".join(parts)
    return None
