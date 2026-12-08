# Path: tests/test_wave12_refinery_services.py | Purpose: Replay native occupancy and power surveys against Wave 12 refinery geometry.

import json
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as builder, live_base
from planners.smelter_block import generate_managed_refinery_extension_plan, split_managed_refinery_extension_plan


@pytest.fixture
def survey(monkeypatch):
    lua = pytest.importorskip("lupa").LuaRuntime()
    lua.execute("""
world={}
player={name='player'}
other={name='other'}
function entity(name, x, y, kind, radius, size, grid)
  local e={name=name,type=kind,position={x=x,y=y},unit_number=#world+1,force=player,
    prototype={electric_energy_source_prototype=kind=='roboport'},quality={name='normal'},
    bounding_box={left_top={x=x-size,y=y-size},right_bottom={x=x+size,y=y+size}},
    electric_network_id=grid,to_be_deconstructed=function() return false end,
    get_wire_connector=function() return nil end}
  function e.prototype.get_supply_area_distance(quality)
    assert(quality==e.quality)
    return radius
  end
  world[#world+1]=e
  return e
end
surface={find_entities_filtered=function(q)
  local result={}
  for _,e in ipairs(world) do
    local include=(not q.force or q.force==e.force) and (not q.type or q.type==e.type)
      and (not q.name or q.name==e.name)
    if q.position then include=include and q.position.x==e.position.x and q.position.y==e.position.y end
    if q.area then
      local b=e.bounding_box
      include=include and b.left_top.x<q.area[2][1] and b.right_bottom.x>q.area[1][1]
        and b.left_top.y<q.area[2][2] and b.right_bottom.y>q.area[1][2]
    end
    if include then result[#result+1]=e end
  end
  return result
end}
game={surfaces={nauvis=surface},forces={player=player}}
defines={wire_connector_id={pole_copper=1}}
helpers={}
rcon={}
""")
    replies = []
    lua.globals().helpers.json_to_table = lambda raw: lua.table_from(json.loads(raw), recursive=True)
    lua.globals().helpers.table_to_json = lambda points: json.dumps(
        [list(p.values()) for p in points.values()] or {}
    )
    lua.globals().rcon.print = replies.append

    def query(_client, chunk):
        lua.execute(chunk)
        return replies.pop()

    monkeypatch.setattr(live_base, "run_silent_command", query)
    return lua


def test_wave12_roboport_needs_end_pole_until_alternate_is_on_its_grid(survey):
    survey.execute("""
old=entity('medium-electric-pole',107.5,23.5,'electric-pole',3.5,0.35,1)
entity('roboport',110,25,'roboport',0,1.8,1)
entity('medium-electric-pole',114.5,15.5,'electric-pole',3.5,0.35,1)
entity('medium-electric-pole',120.5,15.5,'electric-pole',3.5,0.35,1)
entity('medium-electric-pole',119.5,23.5,'electric-pole',3.5,0.35,1)
""")
    removal = {"entity": "medium-electric-pole", "position": {"x": 107.5, "y": 23.5}}

    def required():
        return live_base.cutover_service_poles(None, "nauvis", "player", [removal])

    assert required() == {(107.5, 23.5)}
    survey.execute("alternate=entity('medium-electric-pole',113.5,25.5,'electric-pole',3.5,0.35,2)")
    assert required() == {(107.5, 23.5)}
    survey.execute("alternate.electric_network_id=1")
    assert required() == set()


@pytest.mark.parametrize("raw, expected", [("{}", set()), ("[]", set()), ("[[107.5,23.5]]", {(107.5, 23.5)})])
def test_cutover_survey_parses_native_power_response(raw, expected):
    client = SimpleNamespace(command=lambda _: raw)
    assert live_base.cutover_service_poles(client, "nauvis", "player", []) == expected


def test_cutover_survey_refuses_incomplete_native_power_response():
    client = SimpleNamespace(command=lambda _: '{"error":"survey failed"}')
    with pytest.raises(live_base.TelemetryError, match="Incomplete refinery cutover power survey"):
        live_base.cutover_service_poles(client, "nauvis", "player", [])


def test_wave12_site_ignores_only_acknowledged_growth_ghosts(survey, monkeypatch):
    surface, force, recipe = "nauvis", "player", "iron-plate"
    delta = generate_managed_refinery_extension_plan(
        recipe, 12, 18, origin_x=95., origin_y=8., current_variant="basic",
    )
    delta.update(surface=surface, force=force)
    growth, _ = split_managed_refinery_extension_plan(delta, recipe)
    survey.execute("""
ghosts={entity('entity-ghost',126.5,15.5,'entity-ghost',0,0.35,1),
        entity('entity-ghost',131.5,23.5,'entity-ghost',0,0.35,1),
        entity('entity-ghost',132.5,15.5,'entity-ghost',0,0.35,1)}
for _,g in ipairs(ghosts) do g.ghost_name='medium-electric-pole' end
""")
    report = {"ok": False, "tick": 747005, "failed_placements": 1, "recipe_failures": 0}
    bridge = SimpleNamespace(operation_invocations=SimpleNamespace(returned_plans=lambda **_: [
        {"plan": growth, "report": report},
    ]))
    monkeypatch.setattr(live_base, "water_tiles", lambda *_: set())
    client = SimpleNamespace(command=lambda _: pytest.fail("use replayed Lua survey"))

    def validate_site():
        return builder._plate_expansion_foundation(client, surface, force, recipe, delta, bridge=bridge)

    with pytest.raises(builder.StuckError) as refused:
        validate_site()
    assert len(refused.value.details["blockers"]) == 3

    report.update(ok=True, failed_placements=0)
    assert validate_site() is None
    survey.execute("ghosts[1].ghost_name='small-electric-pole';ghosts[2].force=other;ghosts[3].position.x=132.6")
    with pytest.raises(builder.StuckError) as refused:
        validate_site()
    assert [b["position"] for b in refused.value.details["blockers"]] == [[126.5, 15.5], [131.5, 23.5], [132.6, 15.5]]
