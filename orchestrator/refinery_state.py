# Path: orchestrator/refinery_state.py
# Purpose: Recover planner-owned modular refineries from live furnace geometry and authorize only exact End/output removals.

from __future__ import annotations

from dataclasses import dataclass, replace
import json
import math

from orchestrator import live_base, operation_facts
from orchestrator.construction_coverage import StuckError, _ghost_materials, assert_affordable
from orchestrator.extraction_transport import planned_footprint_tiles
from orchestrator.material_reservations import active_material_ledger
from orchestrator.operation_invocations import plan_sha256
from planners.infrastructure import POLE_SPECS
from planners.plan_validation import actions as plan_actions, validate_build_plan
from planners.smelter_block import (
    BlockShape,
    RefineryInterfaces,
    block_shape,
    generate_managed_refinery_extension_plan,
    generate_managed_refinery_plan,
    split_managed_refinery_extension_plan,
    refinery_interfaces,
)
from tools.rcon_client import RconClient

Point = tuple[float, float]
_DIRECTIONS = {"north": 0, "east": 4, "south": 8, "west": 12}


@dataclass(frozen=True)
class ManagedRefineryState:
    recipe: str
    origin: Point
    shape: BlockShape
    machine_positions: tuple[Point, ...]
    interfaces: RefineryInterfaces
    variant: str = "standard"
    vertical_mirror: bool = False
    owned_actions: tuple[dict, ...] = ()

    @property
    def furnace_count(self) -> int:
        return len(self.machine_positions)


def infer_refinery_state(
    recipe: str, positions: tuple[Point, ...], *, variant: str = "standard",
    vertical_mirror: bool = False,
) -> ManagedRefineryState:
    """Infer only the exact rectangular furnace lattice produced by the templates."""
    if not positions:
        raise ValueError(f"{recipe} modular refinery has no furnaces")
    unique = tuple(sorted(set(positions)))
    xs = sorted({x for x, _y in unique})
    ys = sorted({y for _x, y in unique})
    if len(xs) % 2 or len(ys) % 3:
        raise ValueError(f"{recipe} furnaces do not form complete six-furnace modules")
    columns, rows = len(xs) // 2, len(ys) // 3
    origin = (
        xs[0] - 3.5,
        ys[-1] + 4.5 if vertical_mirror else ys[0] - 4.5,
    )
    expected_xs = [origin[0] + 3.5 + index * 6 for index in range(columns * 2)]
    y_step = -3 if vertical_mirror else 3
    expected_ys = [origin[1] + (-4.5 if vertical_mirror else 4.5) + index * y_step
                   for index in range(rows * 3)]
    expected = {(x, y) for x in expected_xs for y in expected_ys}
    if set(unique) != expected:
        raise ValueError(f"{recipe} furnaces are not one contiguous managed block")
    shape = block_shape(len(unique))
    if (shape.columns, shape.rows) != (columns, rows):
        raise ValueError(f"{recipe} furnace lattice does not match phased block growth")
    return ManagedRefineryState(
        recipe, origin, shape, unique,
        refinery_interfaces(
            len(unique), origin_x=origin[0], origin_y=origin[1], variant=variant,
            vertical_mirror=vertical_mirror,
        ),
        variant, vertical_mirror,
    )


def _action_position(action: dict) -> Point:
    return action["position"]["x"], action["position"]["y"]


def _matches_signature(action: dict, actual: dict | None) -> bool:
    if actual is None or actual.get("name") != action["entity"]:
        return False
    if "direction" in action and actual.get("direction") != _DIRECTIONS[action["direction"]]:
        return False
    return all(
        actual.get(field) == action[field]
        for field in ("input_priority", "output_priority") if field in action
    )


def _assert_live_actions(
    client: RconClient, surface: str, force: str, expected: list[dict], context: str,
) -> None:
    actual = live_base.entity_signatures_at(
        client, surface, force, [_action_position(action) for action in expected],
    )
    mismatches = [
        action for action in expected
        if not _matches_signature(action, actual.get(_action_position(action)))
    ]
    if mismatches:
        first = mismatches[0]
        raise ValueError(
            f"{context} is not the planner-owned template at "
            f"{_action_position(first)}: expected {first['entity']}"
        )


def recover_managed_refinery(
    client: RconClient, surface: str, force: str, recipe: str,
    machine_positions: tuple[Point, ...], *, owned_actions: tuple[dict, ...] = (),
) -> ManagedRefineryState:
    """Recover a block from its furnace lattice and stable splitter signature.

    Retained belts are repairable transport, not proof of ownership. Requiring
    every one to remain identical prevented a working six-furnace line from
    expanding after one belt was missing. Removals remain exact-checked by
    ``assert_refinery_removals_owned`` before a delta is submitted.
    """
    candidates = []
    first_error: ValueError | None = None
    for variant in ("standard", "basic"):
        for vertical_mirror in (False, True):
            state = infer_refinery_state(
                recipe, machine_positions, variant=variant,
                vertical_mirror=vertical_mirror,
            )
            plan = generate_managed_refinery_plan(
                recipe, state.furnace_count,
                origin_x=state.origin[0], origin_y=state.origin[1],
                variant=variant, vertical_mirror=vertical_mirror,
            )
            signature = [
                action for action in plan_actions(plan)
                if action["action_type"] in {"place_entity", "place_ghost"}
                and action.get("entity", "").endswith("splitter")
            ]
            try:
                _assert_live_actions(
                    client, surface, force, signature, f"{recipe} refinery",
                )
            except (KeyError, ValueError) as error:
                normalized = (
                    error if isinstance(error, ValueError)
                    else ValueError(str(error))
                )
                first_error = first_error or normalized
                candidates.append(normalized)
                continue
            return replace(state, owned_actions=owned_actions)
    raise first_error or (candidates[-1] if candidates else ValueError(
        f"{recipe} refinery has no approved template variant"
    ))


# A furnace's output belt can move plates while its passive outlet has no
# logistic network. Use the same exact chest in decision and cutover reads.
REFINERY_PROVIDER_LUA = """
local function refinery_provider(p,item)
  local row={tick=game.tick,position=p,installed=false}
  local e=s.find_entities_filtered{position=p,radius=0.01,force=f,name='passive-provider-chest',limit=1}[1]
  if e and not e.to_be_deconstructed() then
    local n=e.logistic_network
    row.installed=true
    row.unit=e.unit_number
    row.stock=e.get_inventory(defines.inventory.chest).get_item_count(item)
    row.logistic_coverage=n~=nil
    row.provider_network=n and tostring(n.network_id)
  end
  return row
end
"""


def refinery_provider_link(client, surface, force, recipe, previous, replacement):
    """Observe the new chest and the old service area together, even on cutover recovery."""
    lua = (
        f"local s=game.surfaces[{live_base.lua_string(surface)}];"
        f"local f=game.forces[{live_base.lua_string(force)}];"
        + REFINERY_PROVIDER_LUA
        + f"local anchor=s.find_logistic_network_by_position({{{previous[0]},{previous[1]}}},f);"
        f"local row=refinery_provider({{{replacement[0]},{replacement[1]}}},{live_base.lua_string(recipe)});"
        "row.previous_network=anchor and tostring(anchor.network_id);"
        "rcon.print(helpers.table_to_json(row))"
    )
    try:
        row = live_base._diagnostic_json(live_base.run_silent_command(client, lua))
        if (not isinstance(row, dict) or type(row.get("tick")) is not int or row["tick"] < 0
                or row.get("position") != list(replacement) or type(row.get("installed")) is not bool
                or (row["installed"] and (type(row.get("unit")) is not int or row["unit"] < 1
                    or row.get("logistic_coverage") is not ("provider_network" in row)))
                or any(key in row and (not isinstance(row[key], str) or not row[key])
                       for key in ("previous_network", "provider_network"))):
            raise ValueError("invalid provider observation")
    except (ValueError, TypeError) as error:
        raise live_base.TelemetryError("unreadable refinery provider networks") from error
    return row


def assert_refinery_removals_owned(
    client: RconClient, surface: str, force: str,
    state: ManagedRefineryState, delta: dict,
) -> None:
    """Authorize a delta only when every removal still matches the old template."""
    if state.owned_actions:
        source_actions = state.owned_actions
    else:
        full = generate_managed_refinery_plan(
            state.recipe, state.furnace_count,
            origin_x=state.origin[0], origin_y=state.origin[1], variant=state.variant,
            vertical_mirror=state.vertical_mirror,
        )
        source_actions = tuple(plan_actions(full))
    owned = {
        (action["entity"], _action_position(action)): action
        for action in source_actions
    }
    removals = [
        action for action in plan_actions(delta)
        if action["action_type"] == "remove_entity"
    ]
    expected = []
    for removal in removals:
        action = owned.get((removal["entity"], _action_position(removal)))
        if action is None:
            raise ValueError("Refinery delta attempts to remove an unowned placement")
        expected.append(action)
    actual = live_base.entity_signatures_at(
        client, surface, force, [_action_position(action) for action in expected],
    )
    mismatches = [
        action for action in expected
        # The executor removes only an exact same-name entity or ghost.  If an
        # old End/output action is already absent, its removal is a no-op and
        # the replacement plan can safely recreate the complete adapter.  A
        # different live occupant (or changed orientation/configuration) must
        # still fail closed: that could be somebody else's infrastructure.
        if actual.get(_action_position(action), {}).get("name") != "NONE"
        and not _matches_signature(action, actual.get(_action_position(action)))
    ]
    if mismatches:
        first = mismatches[0]
        raise ValueError(
            f"{state.recipe} removable End is not the planner-owned template at "
            f"{_action_position(first)}: expected {first['entity']}"
        )


def live_refinery_placements(
    client: RconClient, surface: str, force: str, state: ManagedRefineryState,
) -> set[tuple[str, float, float]]:
    """Return only live entities that still match the recovered old plan."""
    if not hasattr(client, "command"):
        return set()
    if state.owned_actions:
        source_actions = state.owned_actions
    else:
        full = generate_managed_refinery_plan(
            state.recipe, state.furnace_count,
            origin_x=state.origin[0], origin_y=state.origin[1], variant=state.variant,
            vertical_mirror=state.vertical_mirror,
        )
        source_actions = tuple(plan_actions(full))
    expected = [
        action for action in source_actions
        if action["action_type"] in {"place_entity", "place_ghost"}
    ]
    actual = live_base.entity_signatures_at(
        client, surface, force, [_action_position(action) for action in expected],
    )
    return {
        (action["entity"], *_action_position(action))
        for action in expected
        if _matches_signature(action, actual.get(_action_position(action)))
    }


def missing_refinery_placements(
    client: RconClient, surface: str, force: str, plan: dict,
) -> tuple[dict, ...]:
    """Return exact refinery placements absent as both entities and ghosts."""
    expected = [
        action for action in plan_actions(plan)
        if action.get("action_type") in {"place_entity", "place_ghost"}
    ]
    actual = live_base.entity_signatures_at(
        client, surface, force, [_action_position(action) for action in expected],
    )
    return tuple(
        action for action in expected
        if not _matches_signature(action, actual.get(_action_position(action)))
    )


def unbuilt_refinery_placements(
    client: RconClient, surface: str, force: str, plan: dict,
) -> tuple[tuple[dict, str], ...]:
    """Return exact owned placements not yet installed, with their pending/unplaced state.

    Unlike ``missing_refinery_placements`` an owned ghost still counts as unbuilt,
    while ghosts at any other position (sibling work) are never reported here.
    """
    expected = [
        action for action in plan_actions(plan)
        if action.get("action_type") in {"place_entity", "place_ghost"}
    ]
    keys = [(action["entity"], _action_position(action)) for action in expected]
    states = live_base.construction_entity_states(client, surface, force, keys)
    return tuple(
        (action, states[key]) for action, key in zip(expected, keys)
        if states[key] != "installed"
    )


def _identity(action):
    position = action["position"]
    return action["entity"], (position["x"], position["y"])


def _plan(rows, name):
    return {"phases": [{"name": name, "actions": list(rows)}]}


def owned_extra_poles(state):
    """Power service carried in the district ledger beyond its regular tier."""
    if not state.owned_actions:
        return ()
    ordinary = generate_managed_refinery_plan(
        state.recipe, state.furnace_count, origin_x=state.origin[0], origin_y=state.origin[1],
        variant=state.variant, vertical_mirror=state.vertical_mirror,
    )
    template = {_identity(action) for action in plan_actions(ordinary)}
    return tuple(action for action in state.owned_actions
                 if action["entity"] in POLE_SPECS and _identity(action) not in template)


def add_owned_power(full, retained):
    existing = {_identity(action) for action in plan_actions(full)}
    extra = [action for action in retained if _identity(action) not in existing]
    if not extra:
        return full
    result = {**full, "phases": [*full["phases"], *_plan(extra, "retained_refinery_power")["phases"]]}
    validate_build_plan(result)
    return result


@dataclass(frozen=True)
class PolePreservingGrowth:
    target: int
    ordinary_delta: dict
    full: dict
    growth: dict
    cutover: dict
    delta: dict
    retained: tuple

    def binding(self, state, units):
        return {
            "source_tier": state.furnace_count,
            "target_tier": self.target,
            "variant": state.variant,
            "vertical_mirror": state.vertical_mirror,
            "growth_sha256": plan_sha256(self.growth),
            "cutover_sha256": plan_sha256(self.cutover),
            "retained_units": [[name, list(point), unit] for (name, point), unit in sorted(units.items())],
        }

    @classmethod
    def at_tier(cls, surface, force, state, target):
        recipe = state.recipe
        site = {"origin_x": state.origin[0], "origin_y": state.origin[1],
                "vertical_mirror": state.vertical_mirror}
        ordinary = generate_managed_refinery_extension_plan(
            recipe, state.furnace_count, target, current_variant=state.variant, **site,
        )
        removed = {_identity(action) for action in plan_actions(ordinary)
                   if action["action_type"] == "remove_entity" and action["entity"] in POLE_SPECS}
        retained = tuple(action for action in state.owned_actions if _identity(action) in removed)
        if not removed or {_identity(action) for action in retained} != removed:
            raise ValueError("The ordinary End removals lack exact committed pole ownership")
        retained += owned_extra_poles(state)
        full = add_owned_power(generate_managed_refinery_plan(
            recipe, target, variant=state.variant, **site,
        ), retained)
        delta = {**ordinary, "surface": surface, "force": force, "phases": []}
        for phase in ordinary["phases"]:
            keep = [action for action in phase["actions"]
                    if action["action_type"] != "remove_entity" or _identity(action) not in removed]
            if keep:
                delta["phases"].append({**phase, "actions": keep})
        validate_build_plan(delta)
        growth, cutover = split_managed_refinery_extension_plan(delta, recipe)
        cutover["atomic"] = True
        validate_build_plan(cutover)
        return cls(target, ordinary, full, growth, cutover, delta, retained)

    def check_retained(self, client, surface, force):
        poles = [_identity(action) for action in self.retained]
        observed = live_base.plan_entity_health(client, surface, force, _plan(self.retained, "retained"))
        rows = observed["entities"]
        grids = {row.get("electric_network_id") for row in rows}
        generation = live_base.network_generation_kw(client, surface, force, poles[0][1])
        if (len(grids) != 1 or None in grids or not all(row["found"] and row.get("unit") for row in rows)
                or generation is None or generation <= 0):
            raise StuckError("Owned End poles must remain installed on their generating grid",
                             code="refinery_retained_power_unverified")
        grid = next(iter(grids))
        units = {pole: row["unit"] for pole, row in zip(poles, rows, strict=True)}
        operation_facts.record("refinery_retained_poles", tick=observed["tick"], grid=grid, generation_kw=generation,
                               poles=[[name, list(point), unit] for (name, point), unit in sorted(units.items())])
        return grid, units

    def check_power(self, client, surface, force, *, built):
        grid, units = self.check_retained(client, surface, force)
        poles = [_identity(action) for action in plan_actions(self.growth) if action["entity"] in POLE_SPECS]
        if built:
            electrical = [action for action in plan_actions(self.growth)
                          if action["entity"] in POLE_SPECS or action["entity"] == "electric-furnace"
                          or action["entity"].endswith("inserter")]
            rows = live_base.plan_entity_health(client, surface, force, _plan(electrical, "growth_power"))["entities"]
            if any(not row["found"] or row.get("electric_network_id") != grid
                   or row["status"] in {"no_power", "low_power"} for row in rows):
                raise StuckError("Built refinery growth has unverified electricity service",
                                 code="refinery_growth_power_unverified")
        else:
            spacing = max(spec["wire"] for spec in POLE_SPECS.values())
            points = [point for _, point in poles]
            area = ((min(x for x, _ in points) - spacing, min(y for _, y in points) - spacing),
                    (max(x for x, _ in points) + spacing, max(y for _, y in points) + spacing))
            reached = [(name, point) for name, point in live_base.poles_in_area(client, surface, area)
                       if name in POLE_SPECS and live_base.pole_network_id(client, surface, point) == grid]
            remaining = set(poles)
            while remaining:
                wave = {(name, point) for name, point in remaining
                        if any(math.dist(point, prior) <= min(POLE_SPECS[name]["wire"], POLE_SPECS[other]["wire"])
                               for other, prior in reached)}
                if not wave:
                    raise StuckError("Refinery growth poles have no wire reach to the generating grid",
                                     code="refinery_growth_power_unreachable")
                reached.extend(wave)
                remaining -= wave
        return units

    def check_funding(self, client, surface, force, recipe, emit):
        ledger = active_material_ledger()
        growth_owner = f"prepare_{recipe}_refinery_growth"
        cutover_owner = f"cutover_{recipe}_refinery_output"
        claimants = []
        if ledger is not None:
            for owner, plan in ((growth_owner, self.growth), (cutover_owner, self.cutover)):
                project = ledger.projects.get(owner)
                if project is None or project.state != "ready" or not ledger.project_is_active(owner):
                    continue
                # A retry can owe a smaller exact bill after installation.
                required = live_base.plan_construction_status(
                    client, surface, force, plan, after_removals=True,
                )["remaining"]
                if project.required in (_ghost_materials(plan), required):
                    claimants.append(owner)
        assert_affordable(client, surface, force, self.delta, f"expand_{recipe}_system", emit,
                          reservation_claimants=claimants, after_removals=True)
        operation_facts.record(
            "refinery_growth_paid_preview", growth_sha256=plan_sha256(self.growth),
            cutover_sha256=plan_sha256(self.cutover), reservation_claimants=claimants,
            growth_bill=_ghost_materials(self.growth), cutover_bill=_ghost_materials(self.cutover),
        )
        emit(f"REFINERY PAID PREVIEW: growth={plan_sha256(self.growth)} cutover={plan_sha256(self.cutover)} "
             f"owners={list(claimants)}")

    def check_site(self, client, surface, force, provider):
        targets = [
            {"name": action["entity"], "position": action["position"],
             "direction": action.get("direction"), "type": action.get("underground_type")}
            for action in plan_actions(self.delta) if action["action_type"] == "place_ghost"
        ]
        bill = live_base.plan_construction_status(
            client, surface, force, self.delta, after_removals=True,
        )["remaining"]
        payload = json.dumps(json.dumps({"targets": targets, "provider": provider, "bill": bill}))
        lua = (
            f"local s=game.surfaces[{json.dumps(surface)}];local f=game.forces[{json.dumps(force)}];"
            f"local p=helpers.json_to_table({payload});"
            "local n=s.find_logistic_network_by_position(p.provider,f);"
            "if not n or n.all_construction_robots==0 then rcon.print('provider_network');return end;"
            "for _,a in ipairs(p.targets) do local pos=a.position;local covered=false;"
            "for _,other in pairs(s.find_logistic_networks_by_construction_area(pos,f) or {}) do "
            "if other.network_id==n.network_id then covered=true end end;"
            "if not covered then rcon.print('construction_coverage:'..pos.x..','..pos.y);return end;"
            "local e=s.find_entities_filtered{position=pos,radius=0.01,force=f,name=a.name}[1];"
            "local g=s.find_entities_filtered{position=pos,radius=0.01,force=f,type='entity-ghost',ghost_name=a.name}[1];"
            "if not (e or g) and not s.can_place_entity{name=a.name,position=pos,force=f,"
            "direction=a.direction and defines.direction[a.direction],type=a.type,"
            "build_check_type=defines.build_check_type.manual} then "
            "rcon.print('native_placement:'..a.name..':'..pos.x..','..pos.y);return end end;"
            "for name,count in pairs(p.bill) do if n.get_item_count(name)<count then "
            "rcon.print('network_stock:'..name..':'..count);return end end;rcon.print('ok')"
        )
        result = live_base.run_silent_command(client, lua).strip()
        if result != "ok":
            raise StuckError(f"Smaller refinery packet failed its native site or network check: {result}",
                             code="refinery_growth_site_unverified")

    def check_retention_tile(self, client, surface):
        tiles = planned_footprint_tiles(_plan(self.retained, "retained"))
        low = min(x for x, _ in tiles), min(y for _, y in tiles)
        high = max(x for x, _ in tiles) + 1, max(y for _, y in tiles) + 1
        if tiles & live_base.deconstruction_tiles(client, surface, low, high):
            raise StuckError("A retained refinery pole is marked for deconstruction",
                             code="refinery_retained_power_unverified")
