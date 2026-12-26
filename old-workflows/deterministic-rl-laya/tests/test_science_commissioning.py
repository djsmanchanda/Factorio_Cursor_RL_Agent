# Path: tests/test_science_commissioning.py | Purpose: Regressions for the commissioning faults that stopped the 2026-12-22 science cohorts.
import json
import math
from dataclasses import fields, replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import (
    build_diagnostics as diagnostics, construction_coverage as cc,
    extraction_state, live_base, research_operations as labs, resource_patches, stage_chemical, stage_transport,
)
from orchestrator.foundation_capacity import production_survey
from orchestrator.session_config import OperationSessionConfig, use_session_config
from orchestrator.stage_extraction import direct_mine_plan, planned_mine_service_geometry
from planners.plan_validation import entity_footprint_tiles
from planners.research_labs import grid_pack_entrances, lab_grid_reserved_tiles, lab_grid_site
from tests.test_bootstrap_steam_fuel_approach import COAL_BELT, _advance, _fuel_belt, steam_world  # noqa: F401
from tests.test_foundation_plate_trunk_replay import EPISODE, FORCE, SURFACE, _ensure, world  # noqa: F401
from tests.test_lab_refinery_conflict import RED, _make_recovery_harness, _setup_lab_ledger
from training.laya_clean_runner import Settings
from training.laya_factory_status import steady_deficit
from training.laya_ops_runner import add_power_options
from training.laya_variants import VariantError, apply, load_variant

pytestmark = pytest.mark.deterministic
ON = OperationSessionConfig(science_commissioning=True, roboport_area_planning=True)
OFF = OperationSessionConfig(roboport_area_planning=True)
POLE = "medium-electric-pole"
VARIANTS = Path("docs/rl/laya_variants")


def test_variant_adds_one_default_off_lever_to_the_compact_layout():
    base, policy, runtime = apply(load_variant(VARIANTS / "ops-forecast-compact-science-rows.json"))
    test, rules, clock = apply(load_variant(VARIANTS / "ops-science-commissioning.json"))
    assert not (base.ops_science_commissioning or Settings().ops_science_commissioning
                or OperationSessionConfig().science_commissioning)
    assert (test, rules, clock) == (replace(base, ops_science_commissioning=True, catalog=test.catalog), policy, runtime)
    assert base.ops_compact_science_rows and not base.ops_balanced_plate_outlet
    assert "science_commissioning" in {f.name for f in fields(OperationSessionConfig)}
    runner = Path("training/laya_ops_runner.py").read_text()
    assert "session.science_commissioning_enabled = settings.ops_science_commissioning" in runner
    assert '("ops_science_commissioning", settings.ops_science_commissioning)' in runner


# --- 1. A covered corner reaches its power step -------------------------------------------------

def _diagnose(monkeypatch, config, *, port=(-297.0, -40.0), confirmed=True, status="working"):
    origin, drills = (-334.0, 14.0), [(-330.5, 10.5)]
    calls = []

    def native(_c, _s, _f, points):
        calls.append(list(points))
        if confirmed == "unreadable":
            raise live_base.TelemetryError("no reply")
        return set(points) if confirmed else set()

    monkeypatch.setattr(live_base, "nearest_roboport", lambda *_: port)
    monkeypatch.setattr(live_base, "roboport_positions", lambda *_: [port])
    monkeypatch.setattr(live_base, "confirmed_construction_positions", native)
    monkeypatch.setattr(live_base, "entity_status_name", lambda *_: status)
    monkeypatch.setattr(live_base, "ghost_blockages", lambda *_: [])
    monkeypatch.setattr(live_base, "entity_statuses", lambda *_: {drills[0]: "no_power"})
    with use_session_config(config):
        issue = diagnostics._diagnose_blockage(None, "nauvis", "player", origin, (-329.0, 7.0), drills,
                                               area=((-350, 0), (-310, 30)))
    return issue[1], calls


def test_confirmed_square_corner_moves_on_to_power(monkeypatch):
    # Supply batch 206162: 65 tiles by circle, 54 by square, confirmed by the coverage planner.
    assert _diagnose(monkeypatch, OFF) == ("coverage", [])
    assert _diagnose(monkeypatch, ON) == ("stage_power", [[(-334.0, 14.0)]])


@pytest.mark.parametrize("case", [
    {"confirmed": False}, {"confirmed": "unreadable"}, {"port": (-278.0, -40.0)},
])
def test_unconfirmed_or_distant_site_still_asks_for_coverage(monkeypatch, case):
    remedy, calls = _diagnose(monkeypatch, ON, **case)
    assert remedy == "coverage"
    assert bool(calls) is ("port" not in case)  # Beyond the square there is nothing to confirm.


def test_unpowered_covering_port_is_still_reported_inside_the_circle(monkeypatch):
    assert _diagnose(monkeypatch, ON, port=(-300.0, 0.0), status="no_power")[0] == "roboport_power"


@pytest.mark.parametrize("side", ["east", "west"])
@pytest.mark.parametrize("count", [1, 2, 4])
def test_new_mine_service_names_the_hardware_it_submitted(side, count):
    plan, output = direct_mine_plan((-332.0, 12.0), count, belt_type="transport-belt",
                                    inserter_type="fast-inserter", output_side=side, continuation_tiles=0)
    origin, (low, high), station, drills = planned_mine_service_geometry(plan, output)
    real = {name: sorted((a["position"]["x"], a["position"]["y"]) for phase in plan["phases"]
                         for a in phase["actions"] if a["entity"] == name)
            for name in ("electric-mining-drill", "substation")}
    assert drills == real["electric-mining-drill"] and len(drills) == 2 * count
    assert station in real["substation"]
    assert origin == (-332.0, 12.0)
    for x, y in [*drills, station, output]:
        assert low[0] < x < high[0] and low[1] < y < high[1]


@pytest.mark.parametrize("side,reference", [("east", (0.0, 0.0)), ("west", (-700.0, 0.0))])
def test_ensure_coal_mine_checks_real_drills_only_with_the_lever(monkeypatch, side, reference):
    origin, submitted, service = (-332.0, 12.0), [], []
    monkeypatch.setattr(stage_chemical, "_dedicated_coal_drill_positions", lambda *_: ())
    monkeypatch.setattr(stage_chemical, "retire_depleted_mines", lambda *_a, **_k: None)
    monkeypatch.setattr(extraction_state, "find_resource_mine", lambda *_a, **_k: None)
    monkeypatch.setattr(resource_patches, "nearest_viable_patch",
                        lambda *_: SimpleNamespace(nearest=origin, minimum=origin, maximum=origin))
    monkeypatch.setattr(stage_chemical, "_coal_compatible_mining_origins", lambda *_: [origin])
    monkeypatch.setattr(stage_chemical, "choose_mining_origin", lambda *_a, **_k: (origin, 2))
    monkeypatch.setattr(stage_chemical, "_submit", lambda _c, _b, _s, plan, *_a, **_k: submitted.append(plan))

    def drills_checked(config):
        with use_session_config(config):
            stage_chemical.ensure_coal_mine(None, None, "nauvis", "player", reference,
                                            lambda *a, **_k: service.append(a), lambda _: None)
        real = {(a["position"]["x"], a["position"]["y"]) for phase in submitted[-1]["phases"]
                for a in phase["actions"] if a["entity"] == "electric-mining-drill"}
        return len(real & set(service[-1][8])), len(real)

    assert drills_checked(ON) == (4, 4)
    legacy, total = drills_checked(OFF)
    assert legacy < total  # The control keeps its recorded behaviour.
    assert submitted[0] == submitted[1]


# --- 2. A bridge pole nobody can build is not work in progress ----------------------------------

CLIFF_HOP = (POLE, (-340.5, -44.5))


def _ghost(position, reason="placement_blocked", revive=False, overlaps=("cliff@-342.0,-45.5",)):
    return {"entity": POLE, "position": position, "reason": reason, "can_revive": revive,
            "overlap_entities": list(overlaps)}


def _release(monkeypatch, config, records, *, pending=(CLIFF_HOP,), cliffs=frozenset({(-341, -45)}), cleared=True):
    removed = []
    monkeypatch.setattr(cc, "_construction_ghost_diagnostics", lambda *_: records)
    monkeypatch.setattr(live_base, "cliff_tiles", lambda *_: set(cliffs))
    monkeypatch.setattr(live_base, "remove_ghost_at", lambda _c, _s, _f, name, position: (
        removed.append((name, position)), live_base.GhostRemovalResult(found=True, cleared=cleared))[1])
    with use_session_config(config):
        return cc._release_cliff_blocked_hops(object(), "nauvis", "player", list(pending), lambda _: None), removed


def test_cliff_blocked_hop_is_withdrawn_once_nothing_else_is_building(monkeypatch):
    record = _ghost(CLIFF_HOP[1])
    assert _release(monkeypatch, ON, [record]) == (True, [CLIFF_HOP])
    assert _release(monkeypatch, OFF, [record]) == (False, [])
    other = (POLE, (-340.5, -52.5))
    assert _release(monkeypatch, ON, [record, _ghost(other[1], "pending", True, ())],
                    pending=[CLIFF_HOP, other]) == (False, [])


@pytest.mark.parametrize("record,kwargs", [
    (_ghost(CLIFF_HOP[1], "pending", True, ()), {}),
    (_ghost(CLIFF_HOP[1], overlaps=("tree-01@-340.5,-44.5",)), {}),  # Bots clear trees.
    (_ghost(CLIFF_HOP[1], "missing_material:medium-electric-pole:1:0"), {}),
    (_ghost(CLIFF_HOP[1]), {"cliffs": frozenset()}),  # A new route could pick the same tile again.
])
def test_ambiguous_blockers_keep_the_ordinary_wait(monkeypatch, record, kwargs):
    assert _release(monkeypatch, ON, [record], **kwargs) == (False, [])


def test_uncleared_ghost_is_not_reported_as_released(monkeypatch):
    assert _release(monkeypatch, ON, [_ghost(CLIFF_HOP[1])], cleared=False)[0] is False


def _bridge(monkeypatch, config, cliffs):
    """Route the reuse 206169 bridge from its powered pole to the dead refinery substation."""
    target, consumer, sent = (-340.5, -36.5), (-342.0, -60.0), []
    networks = {consumer: 9}
    monkeypatch.setattr(live_base, "pole_network_id", lambda _c, _s, point: networks.get(tuple(point)))
    monkeypatch.setattr(live_base, "nearest_powered_pole", lambda *_a, **_k: (target, POLE))
    monkeypatch.setattr(live_base, "entity_at", lambda *_: {"name": "substation"})
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_a, **_k: set())
    monkeypatch.setattr(live_base, "cliff_tiles", lambda *_: set(cliffs))
    monkeypatch.setattr(live_base, "transferable_items", lambda *_: {POLE: 20})
    monkeypatch.setattr(live_base, "network_generation_kw", lambda *_: 10_000.0)
    monkeypatch.setattr(resource_patches, "box_has_reserved_patch", lambda *_a, **_k: True)
    monkeypatch.setattr(labs, "owned_lab_reservation_tiles", lambda *_: set())
    monkeypatch.setattr(cc, "_oil_reservation_tiles", lambda *_: set())
    monkeypatch.setattr(cc, "_district_claims", lambda *_: {})
    monkeypatch.setattr(cc, "_submit", lambda _c, _b, _s, plan, *_a, **_k: sent.append(plan))
    monkeypatch.setattr(cc, "_await_bot_built_infrastructure", lambda *_a, **_k: None)
    with use_session_config(config):
        assert cc.extend_power(SimpleNamespace(command=None), SimpleNamespace(), "nauvis", "player", consumer,
                               lambda _: None, top_up_generation=False)
    return [(a["position"]["x"], a["position"]["y"]) for a in sent[0]["phases"][0]["actions"]], target, consumer


def test_new_bridge_routes_around_the_cliff_the_bounding_box_missed(monkeypatch):
    straight, *_ = _bridge(monkeypatch, OFF, set())
    cliffs = {tile for x, y in straight for tile in {(math.floor(x), math.floor(y))}}
    assert _bridge(monkeypatch, OFF, cliffs)[0] == straight  # The control still walks onto it.
    hops, start, end = _bridge(monkeypatch, ON, cliffs)
    assert not {(math.floor(x), math.floor(y)) for x, y in hops} & cliffs
    chain = [start, *hops, end]
    assert all(math.dist(a, b) <= 9 for a, b in zip(chain, chain[1:]))
    assert _bridge(monkeypatch, ON, set())[0] == straight  # No cliff, no detour.


def _gap_error(code="construction_coverage_required"):
    return cc.StuckError("gap", code=code, details={"target": [-298.5, -62.5]})


def test_bridge_gap_asks_the_coverage_planner_once(monkeypatch):
    calls = []

    def extend(_c, _b, _s, _f, target, _emit, **kwargs):
        calls.append((target, kwargs["reserved_tiles"]))
        cc._cover_bridge_gap(None, None, "nauvis", "player", _gap_error(), print, None)  # Its own hookup.

    monkeypatch.setattr(cc, "extend_roboport_coverage", extend)
    for config, code in ((OFF, "construction_coverage_required"), (ON, "infrastructure_construction_wait")):
        with use_session_config(config):
            cc._cover_bridge_gap(None, None, "nauvis", "player", _gap_error(code), print, {(1, 1)})
    assert calls == []
    with use_session_config(ON):
        cc._cover_bridge_gap(None, None, "nauvis", "player", _gap_error(), print, {(1, 1)})
    assert calls == [((-298.5, -62.5), {(1, 1)})]
    assert cc._COVERING_BRIDGE_GAP.get() is False


# --- 3. The lab sits beside its packs and keeps its lanes ---------------------------------------

def _build_lab(monkeypatch, tmp_path, config, outlet, **kwargs):
    grid = lab_grid_site((-29, -29))
    harness = _make_recovery_harness(monkeypatch, tmp_path, grid=grid, outlet=outlet, **kwargs)
    with use_session_config(config):
        labs.build_labs(harness.session, count=1, packs={RED: 1})
    return grid, json.loads(harness.path.read_bytes())


def _distance(grid, outlet):
    x, y, _ = grid_pack_entrances(grid)[RED]
    return abs(x - outlet[0]) + abs(y - outlet[1])


def test_legal_default_site_moves_beside_the_first_pack_row(monkeypatch, tmp_path):
    outlet = [57.5, 27.5, "west"]  # Sizing spare0 206152's red outlet.
    control = OperationSessionConfig(lab_relocate_only=True)
    grid, saved = _build_lab(monkeypatch, tmp_path / "off", control, outlet)
    assert saved["grid"]["origin"] == grid["origin"]
    far = _distance(grid, outlet)
    _, saved = _build_lab(monkeypatch, tmp_path / "on", replace(control, science_commissioning=True), outlet)
    assert _distance(saved["grid"], outlet) < far / 2
    assert len(saved["packets"]) == 1 and saved["packets"][0]["sources"] == {RED: outlet}


def test_default_site_stays_when_nothing_closer_is_legal(monkeypatch, tmp_path):
    grid, saved = _build_lab(
        monkeypatch, tmp_path, OperationSessionConfig(lab_relocate_only=True, science_commissioning=True),
        [57.5, 27.5, "west"], find_clear_override=lambda _c, _s, anchors, *_a, **_k: {a: None for a in anchors})
    assert saved["grid"]["origin"] == grid["origin"] and saved["packets"]


@pytest.mark.parametrize("committed", [False, True])
def test_only_a_committed_lab_claim_blocks_ordinary_belts(monkeypatch, tmp_path, committed):
    grid = lab_grid_site((84, 54))  # Compact 206185, whose steam coal belt crossed (91, 47).
    claim = lab_grid_reserved_tiles(grid)
    assert (91, 47) in claim
    _, _, path, record = _setup_lab_ledger(monkeypatch, tmp_path, grid=grid)
    monkeypatch.setattr(labs, "owned_lab_reservation_tiles", lambda *_: set(claim))
    if committed:
        path.write_text(json.dumps({**record, "packets": [{"id": "belt_research_labs_0"}]}))
    outside, inside = (0.5, 0.5), (91.5, 47.5)
    with use_session_config(ON):
        assert stage_transport._committed_lab_tiles("nauvis", "player", [outside]) == (claim if committed else set())
        assert stage_transport._committed_lab_tiles("nauvis", "player", [outside, inside]) == set()
        assert stage_transport._committed_lab_tiles("other", "player", [outside]) == set()
    with use_session_config(OFF):
        assert stage_transport._committed_lab_tiles("nauvis", "player", [outside]) == set()


def test_steam_coal_belt_goes_around_a_built_lab(steam_world, monkeypatch, tmp_path):  # noqa: F811
    def belt_tiles(config, name):
        steam_world.bridge.script_output = tmp_path / name  # Each attempt prepares its own unit.
        steam_world.submitted.clear()
        with use_session_config(config):
            assert _advance(steam_world)["ok"]
        plan, = steam_world.submitted
        bridge = next(p for p in plan["phases"] if p["name"] == "bridge_coal_to_bootstrap_steam")
        return {tile for a in bridge["actions"] for tile in entity_footprint_tiles(a)}, _fuel_belt(plan)

    direct, fuel = belt_tiles(OFF, "off")
    ends = {tuple(map(math.floor, p)) for p in (COAL_BELT, (fuel["position"]["x"], fuel["position"]["y"]))}
    middle = sorted(direct)[len(direct) // 2]
    lane = {(middle[0] + dx, middle[1] + dy) for dx in range(-2, 3) for dy in range(-2, 3)}
    assert not lane & ends
    monkeypatch.setattr(labs, "committed_lab_reservation_tiles", lambda *_: set(lane))
    assert belt_tiles(OFF, "control")[0] & lane
    surface = belt_tiles(ON, "treatment")[0]
    assert surface and not surface & lane


# --- 4. The plate line keeps clear of later furnaces --------------------------------------------

@pytest.mark.parametrize("mirror", [False, True])
def test_commissioned_trunk_stays_off_every_later_furnace_and_belt(world, mirror, monkeypatch):  # noqa: F811
    """The split line crossed two later furnaces at every step, and 30 of 30 runs made no science."""
    from orchestrator import foundation_plate_trunks as trunks
    from planners.plan_validation import actions
    from planners.smelter_block import generate_managed_refinery_plan
    from planners.transport_occupancy import RouteOccupancy

    monkeypatch.setattr(live_base, "transport_occupancy_snapshot",
                        lambda *_: SimpleNamespace(occupancy=RouteOccupancy(())))
    world.foundation("iron-plate", (0, 0), owned=True, mirror=mirror)
    with use_session_config(replace(ON, compact_science_rows=True, refinery_growth_corridor=True)):
        _ensure(world, "iron-plate", "iron-gear-wheel", 1, shared=False)
    row = trunks._load(trunks._path(world.bridge, SURFACE, FORCE), EPISODE)["iron-plate"]
    for tier in range(row["source_tier"], 30, 6):
        state = SimpleNamespace(recipe="iron-plate", origin=tuple(row["origin"]), variant=row["variant"],
                                vertical_mirror=row["vertical_mirror"], furnace_count=tier)
        spine = trunks._spine(state, row)
        line = {t for a in spine for t in entity_footprint_tiles(a)}
        later = [a for a in actions(generate_managed_refinery_plan(
            "iron-plate", tier + 6, origin_x=state.origin[0], origin_y=state.origin[1], variant=state.variant,
            vertical_mirror=state.vertical_mirror)) if a["action_type"] == "place_ghost"]
        shared = [a for a in later if entity_footprint_tiles(a) & line]
        assert not any("furnace" in a["entity"] or "inserter" in a["entity"] for a in shared)
        # A tile both plans use must carry the same belt, or growth is refused as a foreign claim.
        assert all(a in spine for a in shared if "belt" in a["entity"])


@pytest.mark.parametrize("mirror", [False, True])
def test_split_variant_keeps_both_compact_sides(world, mirror, monkeypatch):  # noqa: F811
    from orchestrator import foundation_plate_trunks as trunks
    from planners.transport_occupancy import Occupant, RouteOccupancy

    item = "iron-plate"
    world.foundation(item, (0, 0), owned=True, mirror=mirror)
    blocker = []
    monkeypatch.setattr(live_base, "transport_occupancy_snapshot",
                        lambda *_: SimpleNamespace(occupancy=RouteOccupancy(tuple(blocker))))
    with use_session_config(OperationSessionConfig(compact_science_rows=True, balanced_plate_outlet=True)):
        first = _ensure(world, item, "iron-gear-wheel", 1, shared=False)
        row = trunks._load(trunks._path(world.bridge, SURFACE, FORCE), EPISODE)[item]
        x, y, _ = row["priority_trunk"]
        ahead = trunks.next_shared_consumer_port(row)["port"]
        blocker.append(Occupant("live_entity", frozenset({(math.floor(ahead[0]), math.floor(ahead[1]) + 2)}),
                                name="transport-belt", direction="east"))
        second = _ensure(world, item, "electronic-circuit", 1, shared=False)
        assert _ensure(world, item, "iron-gear-wheel", 1, shared=False) == first
    assert row["balanced"] is True and {first[2], second[2]} == {"north", "south"}
    split = [a for _, plan in world.sent for phase in plan["phases"] for a in phase["actions"]
             if a["entity"] == "splitter" and a.get("output_priority") == "none"]
    assert len(split) == 1  # Ahead of the pickup, once.


def test_control_trunk_is_unchanged(world):  # noqa: F811
    from orchestrator import foundation_plate_trunks as trunks

    world.foundation("iron-plate", (0, 0), owned=True)
    with use_session_config(OperationSessionConfig(refinery_growth_corridor=True)):
        _ensure(world, "iron-plate", "iron-gear-wheel", 1, shared=False)
    row = trunks._load(trunks._path(world.bridge, SURFACE, FORCE), EPISODE)["iron-plate"]
    assert "balanced" not in row


# --- 5. Steady supply is visible before the stored energy runs out ------------------------------

def _load(tick, prior, *, demand=14e6, steady=10e6, **changes):
    grid = {"has_generation": True, "requested_load_w": demand, "satisfaction": 1,
            "available_generation_w": 30e9, "steady_generation_w": steady, **changes}
    return steady_deficit({"tick": tick, "grids": {"0": grid}}, prior), grid


def test_steady_deficit_needs_a_lasting_overload_not_a_charging_spike():
    prior = {}
    for tick in (100, 1000, 1899):
        prior, _ = _load(tick, prior)
        assert not prior["0"]["sustained"]
    sustained, _ = _load(1900, prior)
    assert sustained["0"]["sustained"]
    for reset in ({"demand": 9e6}, {"steady": None}, {"steady": 0}, {"has_generation": False}, {"demand": None}):
        assert not _load(2000, sustained, **reset)[0]
    assert not _load(3701, sustained)[0]["0"]["sustained"]  # An observation gap starts again.
    assert steady_deficit({}, sustained) == {}


def test_steam_can_be_asked_for_at_the_load_its_builder_already_accepts():
    from orchestrator.bootstrap_steam_power import measured_steam_need

    grid = {"has_generation": True, "requested_load_w": 8.1e6, "steady_generation_w": 10e6}
    for percent, warned in ((None, False), (100, False), (80, True)):
        prior = {}
        for tick in (0, 900, 1800):
            prior = steady_deficit({"tick": tick, "grids": {"0": grid}}, prior, percent)
        assert bool(prior.get("0", {}).get("sustained")) == warned
    # The builder plans a 25% margin, so 80% is the first load it will act on.
    assert measured_steam_need(10_000, 8_100).required_units == 1 and measured_steam_need(10_000, 7_900).required_units == 0


@pytest.mark.parametrize("value", (49, 101, 80.0, True))
def test_a_bad_steam_share_is_refused(tmp_path, value):
    path = tmp_path / "v.json"
    path.write_text(json.dumps({"version": "1.0.0", "variant_id": "x", "settings": {"steady_power_percent": value}}))
    with pytest.raises(VariantError):
        load_variant(path)


@pytest.mark.parametrize("deficit,brownout,satisfaction,offered", [
    (True, False, 1, True), (False, False, 1, False), (None, False, 1, False),
    (False, True, .8, True), (True, False, .8, True), (False, False, .8, False),
])
def test_early_overload_offers_the_existing_steam_operation(deficit, brownout, satisfaction, offered):
    _, grid = _load(1900, {}, satisfaction=satisfaction)
    grid["brownout"] = {"sustained": brownout}
    if deficit is not None:
        grid["steady_deficit"] = {"sustained": deficit}
    machine = {"unit": 1, "position": {"x": 4.5, "y": 2.5}, "grid": "0", "status": "working", "inserters": {}}
    menu = {"options": [], "needs": []}
    local = {"tick": 1900, "grids": {"0": grid}, "machines": {"iron-gear-wheel": [machine]}}
    add_power_options(menu, {"needs": []}, local, [], {}, 1900)
    assert [o["family"] for o in menu["options"]] == (["bootstrap_steam"] if offered else [])


def _survey_body(**kwargs):
    seen = []
    production_survey(lambda body: seen.append(body) or {"ok": True, "value": {}}, "nauvis", "player", (), **kwargs)
    return seen[0]


def test_control_survey_is_byte_identical():
    assert _survey_body() == _survey_body(steady_power=False)
    assert "steady_generation_w" not in _survey_body() and "steady_generation_w" in _survey_body(steady_power=True)


@pytest.mark.lua
def test_steady_survey_reads_production_not_the_stored_buffer():
    lua = pytest.importorskip("lupa").LuaRuntime()
    lua.globals().parse = lambda text: lua.table_from(json.loads(text), recursive=True)
    lua.execute("""
      helpers={json_to_table=parse}; defines={entity_status={working=1}}
      local function no() return false end; local function yes() return true end
      local flow=setmetatable({primary_output=5e8,primary_demand=2e5},{__index=function() return 0 end})
      local net={id=0,parent_network={flow_last_tick=flow}}
      local other={id=7,parent_network={flow_last_tick=flow}}
      local gear={type='assembling-machine',unit_number=1,position={x=1,y=1},status=1,electric_network=net,
        products_finished=3,productivity_bonus=0,to_be_deconstructed=no,is_connected_to_electric_network=yes,
        get_recipe=function() return {name='iron-gear-wheel',products={}} end,get_output_inventory=no}
      local function gen(kind,network,power,max)
        return {type=kind,power_production=power,electric_network=network,
                prototype={get_max_energy_production=function() return max end}}
      end
      gens={gen('electric-energy-interface',net,1e7/60),gen('generator',net,nil,15000),
            gen('generator',other,nil,15000)}
      local function find(q)
        if type(q.type)=='table' and q.type[1]=='electric-energy-interface' then return gens end
        if type(q.type)=='table' and q.type[1]=='assembling-machine' then return {gear} end
        return {}
      end
      game={surfaces={nauvis={find_entities_filtered=find}},forces={player={}},tick=5}
    """)

    def grids():
        seen = production_survey(lambda body: {"ok": True, "value": lua.execute(body)}, "nauvis", "player",
                                 ("iron-gear-wheel",), steady_power=True)["grids"]
        return {key: seen[key]["steady_generation_w"] for key in seen}, [seen[k]["available_generation_w"] for k in seen]

    steady, available = grids()
    assert steady == {"0": pytest.approx(10.9e6)}  # The unsurveyed grid adds no row.
    assert available == [30e9]
    lua.execute("gens[2].prototype={get_max_energy_production=function() error('gone') end}")
    assert grids()[0] == {"0": None}  # Never publish a partial total.


@pytest.mark.lua
def test_cliff_survey_uses_the_collision_search_beyond_the_bounding_box():
    lua = pytest.importorskip("lupa").LuaRuntime()
    printed = []
    lua.globals().say = printed.append
    lua.execute("""
      rcon={print=say}
      local cliff={type='cliff',bounding_box={left_top={x=-343,y=-46.5},right_bottom={x=-342,y=-45}}}
      game={surfaces={nauvis={
        find_entities_filtered=function(q) assert(q.type=='cliff'); return {cliff} end,
        count_entities_filtered=function(q)
          local x,y=q.area[1][1],q.area[1][2]
          return x>-341.2 and x<-340 and y>-45.2 and y<-44 and 1 or 0 end}}}
    """)

    def silent(_client, body):
        printed.clear()
        lua.execute(body)
        return printed[0]

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(live_base, "_sc", silent)
        assert live_base.cliff_tiles(None, "nauvis", (-400, -100), (-300, 0)) == {(-341, -45)}
        patch.setattr(live_base, "_sc", lambda *_: "TILES ")
        assert live_base.cliff_tiles(None, "nauvis", (0, 0), (1, 1)) == set()
        patch.setattr(live_base, "_sc", lambda *_: "error")
        with pytest.raises(live_base.TelemetryError):
            live_base.cliff_tiles(None, "nauvis", (0, 0), (1, 1))
