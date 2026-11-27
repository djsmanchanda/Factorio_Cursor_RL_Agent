# Path: tests/test_ac_phase_gate_levers.py | Purpose: The three AC-phase gate levers stay default-off and key power, steel promotion and mall growth to measured facts.
import re
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import mall_builder, material_reservations
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners.mall_layout import generate_paired_mall_layout
from planners.plan_validation import validate_no_collisions
from planners.recipe_data import LINE_RECIPES

POWER = OperationSessionConfig(power_shortfall_unlocks_power_district=True)
STEEL = OperationSessionConfig(steel_demand_unlocks_promotion=True)
GRID = OperationSessionConfig(expandable_mall_grid=True)
REFERENCE = (0.0, 0.0)


def _unread(*_a, **_k):
    raise AssertionError("a default-off lever must not survey the world")


@pytest.fixture
def power_world(monkeypatch):
    """Pre-AC grid with no steam action; telemetry and the district call are scripted per case."""
    world = SimpleNamespace(firm=1000.0, total=1000.0, load=900.0, built=[], lines=[])
    monkeypatch.setattr(ab, "maybe_ensure_bootstrap_steam_power", lambda *_a: False)
    monkeypatch.setattr(ab, "_power_generation_capability_started", lambda *_a: False)
    monkeypatch.setattr(ab, "_power_storage_capability_started", lambda *_a: False)
    monkeypatch.setattr(ab.live_base, "network_firm_generation_kw", lambda *_a: world.firm)
    monkeypatch.setattr(ab.live_base, "network_generation_kw", lambda *_a: world.total)
    monkeypatch.setattr(ab, "recent_consumption_kw", lambda *_a: world.load)
    monkeypatch.setattr(ab, "ensure_power_capacity", lambda **kw: world.built.append(kw) or True)
    world.top_up = lambda: ab._top_up_solar_generation(
        SimpleNamespace(command=lambda _lua: ""), SimpleNamespace(), "nauvis", "player", (0.0, 0.0),
        world.lines.append, ensure_main_connection=False)
    return world


def test_power_gate_default_defers_before_ac_without_reading_telemetry(power_world, monkeypatch):
    monkeypatch.setattr(ab, "recent_consumption_kw", _unread)
    assert power_world.top_up() is False
    assert power_world.built == []
    assert any("POWER DISTRICT DEFERRED" in line for line in power_world.lines)


def test_power_shortfall_unlocks_the_district_only_on_a_measured_shortfall(power_world):
    with use_session_config(POWER):
        # 900 kW measured x 1.25 margin needs 1125 kW against 1000 kW firm.
        assert power_world.top_up() is True
        assert len(power_world.built) == 1 and power_world.built[0]["include_storage"] is False
        assert any("ops_power_shortfall_unlocks_power_district" in line for line in power_world.lines)
        power_world.load = 500.0  # 625 kW target: healthy headroom keeps the deferral
        assert power_world.top_up() is False
        power_world.load = 800.0  # exactly 1.25 x 800 == 1000 firm + 0.7 x 0 solar: equality is no shortfall
        assert power_world.top_up() is False
        power_world.firm, power_world.total = 0.0, 0.0  # zero load never unlocks, even with no generation
        power_world.load = 0.0
        assert power_world.top_up() is False
        power_world.firm, power_world.total, power_world.load = 1000.0, 1000.0, 900.0
        for firm, total, load in ((1000.0, 900.0, 900.0), (float("nan"), 1000.0, 900.0), (1000.0, None, 900.0),
                                  (1000.0, 1000.0, None)):  # solar < 0, NaN, missing generation, unmeasured
            power_world.firm, power_world.total, power_world.load = firm, total, load
            assert power_world.top_up() is False
        power_world.firm, power_world.total, power_world.load = 1000.0, 1000.0, 900.0

        def malformed(*_a):
            raise ab.live_base.TelemetryError("non-finite generation survey")

        ab.live_base.network_generation_kw, real = malformed, ab.live_base.network_generation_kw
        try:
            assert power_world.top_up() is False
        finally:
            ab.live_base.network_generation_kw = real
    assert len(power_world.built) == 1


@pytest.fixture
def steel_world(monkeypatch, tmp_path):
    """A compact seed on record with a 15-steel open bill, 5 steel in stock and a 6/8 iron line."""
    path = tmp_path / "ledger.json"
    path.with_suffix(".steel-seed.json").write_text("{}")
    oil = SimpleNamespace(project_id="oil", compact_cell=None, required={"steel-plate": 15}, reserved={})
    ledger = SimpleNamespace(path=path, projects={"oil": oil}, project_is_active=lambda _pid: True)
    world = SimpleNamespace(iron=(6, 8), promoted=[], lines=[])
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    monkeypatch.setattr(ab, "_power_generation_capability_started", lambda *_a: False)
    monkeypatch.setattr(ab, "_oil_ladder_waits_on_steel_seed", lambda *_a: False)
    monkeypatch.setattr(ab, "_transferable_or_available_stock", lambda *_a: {"steel-plate": 5})
    monkeypatch.setattr(ab, "_iron_capacity_for_fast_belts", lambda *_a: world.iron)
    monkeypatch.setattr(ab, "_promote_compact_steel", lambda *_a: world.promoted.append(True) or (1.5, 2.5))
    world.gate = lambda requested, **kw: ab._steel_demand_unlocks_promotion(
        object(), "nauvis", "player", requested, world.lines.append, **kw)
    world.prep = lambda requested: ab._prep_steel_district(
        object(), SimpleNamespace(), "nauvis", "player", (0.0, 0.0), {"steel-plate": requested},
        world.lines.append)
    return world


def test_steel_promotion_default_waits_for_ac_without_surveying_demand(steel_world, monkeypatch):
    monkeypatch.setattr(ab, "_transferable_or_available_stock", _unread)
    monkeypatch.setattr(ab, "_iron_capacity_for_fast_belts", _unread)
    assert steel_world.gate(400) is False
    assert steel_world.prep(400) is False and steel_world.promoted == []


def test_steel_demand_promotes_before_ac_only_with_demand_and_iron_headroom(steel_world, monkeypatch):
    with use_session_config(STEEL):
        # Seed capacity is one furnace for 300 s (37.5); demand counts requested-above-stock plus open bills.
        assert steel_world.gate(10) is False  # 5 + 15 = 20
        assert steel_world.gate(40) is True  # 35 + 15 = 50
        steel_world.iron = (6, 6)  # the district draws 3.75 iron/s: 6 furnaces and 8 drills
        assert steel_world.gate(400) is False
        assert any("keeping the seed" in line for line in steel_world.lines)
        # Laya's explicit request is refused typed, never answered with the seed's output.
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as short_iron:
            steel_world.gate(400, refuse_typed=True)
        assert short_iron.value.code == "needs_extend"
        assert (short_iron.value.details["extraction"], short_iron.value.details["required"]) == (
            "iron-plate", {"furnaces": 6, "drills": 8})
        steel_world.iron = (6, 8)
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as small:
            steel_world.gate(10, refuse_typed=True)
        assert small.value.code == "steel_promotion_within_seed"
        assert steel_world.prep(400) is True and steel_world.promoted == [True]
        # When the compact steel seed is exhausted with no legal refeed intake (steel_seed_source_wait),
        # effective seed capacity is 0 so even a capability check (requested=0) promotes if iron covers the district.
        assert steel_world.gate(0, seed_blocked=True) is True
        steel_world.iron = (6, 6)
        assert steel_world.gate(0, seed_blocked=True) is False
    # Default-off keeps seed_blocked=True closed too.
    assert steel_world.gate(0, seed_blocked=True) is False


def test_laya_steel_promotion_runs_seed_then_promotion_then_resume(steel_world, monkeypatch, tmp_path):
    from orchestrator.operation_invocations import Invocations
    from orchestrator.operation_session import DeterministicSession
    from training.laya_ops_runner import compile_options

    session = DeterministicSession.__new__(DeterministicSession)
    session.steel_demand_unlocks_promotion_enabled = True
    (tmp_path / "invocations").mkdir()
    session.invocations = Invocations(tmp_path / "invocations", "steel-promotion")
    session.client, session.reference_point = SimpleNamespace(command=lambda _lua: ""), (0.0, 0.0)
    session.emit, session._maintain_mall = steel_world.lines.append, lambda: None
    session.bridge = SimpleNamespace(build_layout=lambda *_a, **_k: None)
    monkeypatch.setitem(ab.MANAGED_INTERMEDIATE_SOURCES, "steel-plate", (9.5, 9.5))  # the standing seed
    district = [ab.ProductionPrerequisiteDeferred("steel replacement waits for first delivery"), (1.5, 2.5)]

    def promote(*_a):
        step = district.pop(0) if len(district) > 1 else district[0]
        if isinstance(step, Exception):
            raise step
        return step

    monkeypatch.setattr(ab, "_promote_compact_steel", promote)
    steel_world.iron = (6, 6)
    oil_bill = {"ok": False, "operation": "produce", "params": {"item": "oil-refinery"}, "code": "material_shortage",
                "details": {"required": {"steel-plate": 60}, "available": {"steel-plate": 5}},
                "stock_at": {"steel-plate": 5}}

    def promote_option(results, *, lever=True):
        menu = compile_options({"needs": []}, results, stock={"steel-plate": 5}, steel_promotion=lever)["options"]
        return next((o for o in menu if o["option_id"] == "op.steel.promote"), None)

    seed = session.run("steel")
    assert (seed["ok"], seed["code"], seed["result"]) == (True, "producing", "(9.5, 9.5)")
    assert promote_option([seed]) is None  # no unmet steel demand
    assert promote_option([seed, oil_bill], lever=False) is None  # HEAD menu
    option = promote_option([seed, oil_bill])
    assert option["params"] == {"stock_target": 60, "promote": True}
    refused = session.run("steel", **option["params"])  # iron 6/6 cannot feed the district
    assert (refused["ok"], refused["code"]) == (False, "needs_extend")
    assert refused["required_operation"] == {"family": "extend", "params": {"recipe": "iron-plate"}}
    steel_world.iron = (6, 8)  # Laya extended iron
    started = session.run("steel", **promote_option([seed, oil_bill, refused])["params"])
    assert (started["ok"], started["code"]) == (False, "production_prerequisite_deferred")
    resume = promote_option([seed, refused, started])  # demand gone from the board: still resumed
    assert resume["params"] == {"stock_target": 60, "promote": True} and resume["features"]["resuming"]
    done = session.run("steel", **resume["params"])
    assert done["ok"] and ab.MANAGED_INTERMEDIATE_SOURCES["steel-plate"] == (1.5, 2.5)
    assert promote_option([seed, oil_bill, refused, started, done]) is None


def test_overflow_rows_are_bounded_pitch_aligned_and_collision_free():
    fixed = mall_builder._cell_origins(REFERENCE)
    overflow = mall_builder._overflow_cell_origins(REFERENCE)
    start = (round(REFERENCE[0]) + 32, round(REFERENCE[1]) + 32)
    pitch = mall_builder._CELL_PITCH
    last_row = max((y - start[1]) // pitch[1] for _x, y in fixed)
    rows = {(y - start[1]) // pitch[1] for _x, y in overflow}
    assert overflow and len(overflow) <= (mall_builder._OVERFLOW_ROWS + 1) * mall_builder._CELL_COLUMNS
    assert min(rows) >= last_row and max(rows) <= last_row + mall_builder._OVERFLOW_ROWS
    assert all((x - start[0]) % pitch[0] == 0 and (y - start[1]) % pitch[1] == 0 for x, y in overflow)
    assert not set(overflow) & set(fixed) and len(set(overflow)) == len(overflow)
    assert not set().union(*(mall_builder._cell_footprint_tiles(o) for o in overflow)) & (
        mall_builder.seed_expansion_reserved_tiles(REFERENCE))
    spec = LINE_RECIPES["iron-gear-wheel"]

    def cell(origin, substation):
        """Both halves as one plan: the shared requester (and substation) placed once."""
        unique = {}
        for side in ("left", "right"):
            plan = generate_paired_mall_layout(
                "iron-gear-wheel", spec["machine"], spec["ingredients"], spec["amounts"], origin, side,
                craft_time=spec["craft_time"], set_recipe=False, include_substation=substation,
                substation_position=mall_builder.cell_substation(REFERENCE, origin), shared_provider=False)
            for phase in plan["phases"]:
                for action in phase["actions"]:
                    unique.setdefault((action.get("entity"), str(action.get("position"))), action)
        return {"phases": [{"name": "cell", "actions": list(unique.values())}]}

    stations = sorted({mall_builder.cell_substation(REFERENCE, o) for o in fixed}
                      | {mall_builder.seed_shared_substation(REFERENCE)})
    validate_no_collisions(
        [(f"fixed-{o}", cell(o, False)) for o in fixed]
        + [("fixed-substations", {"phases": [{"name": "s", "actions": [
            {"action_type": "place_ghost", "entity": "substation", "position": {"x": x, "y": y}}
            for x, y in stations]}]})]
        + [(f"overflow-{o}", cell(o, True)) for o in overflow])


@pytest.fixture
def full_grid(monkeypatch, tmp_path):
    """Every fixed cell half is taken; overflow sites are empty unless a case fills them."""
    ledger = material_reservations.MaterialReservationLedger(
        tmp_path / "script-output", episode_id="overflow", surface="nauvis", force="player")
    monkeypatch.setattr(material_reservations, "_ACTIVE_LEDGER", ledger)
    states = {origin: ("inserter", "inserter", "requester-chest") for origin in mall_builder._cell_origins(REFERENCE)}
    blocked_boxes: set = set()
    monkeypatch.setattr(mall_builder, "_district_state",
                        lambda _c, _s, origins: {o: states.get(o, ("-", "-", "-")) for o in origins})
    monkeypatch.setattr(mall_builder.live_base, "area_clear", lambda _c, _s, low, _high: low not in blocked_boxes)
    monkeypatch.setattr(mall_builder.resource_patches, "box_has_reserved_patch", lambda *_a, **_k: False)
    monkeypatch.setattr(ab, "_BOOTSTRAP_DISTRICT_LEDGER", None)
    monkeypatch.setattr(ab, "_REFINERY_SITE_RESERVATIONS", {})
    return SimpleNamespace(states=states, blocked_boxes=blocked_boxes, choose=lambda fallback=True: mall_builder._choose_slot(
        object(), "nauvis", "chemical-science-pack", REFERENCE, allow_bank_fallback=fallback))


def test_mall_grid_default_keeps_the_fixed_ceiling(full_grid):
    first = mall_builder._overflow_cell_origins(REFERENCE)[0]
    mall_builder._record_owned_overflow_cell("nauvis", "player", first)  # even a recorded site stays unseen
    assert full_grid.choose() is None
    assert mall_builder._district_origins(REFERENCE) == mall_builder._cell_origins(REFERENCE)
    assert mall_builder.locate_mall_cell(mall_builder._slot_position(first, "left"), REFERENCE) is None


def test_expandable_mall_grid_takes_legal_overflow_rows_only_after_the_fixed_grid_fills(full_grid, monkeypatch):
    first, second, third, *_ = overflow = mall_builder._overflow_cell_origins(REFERENCE)
    with use_session_config(GRID):
        assert full_grid.choose(fallback=False) is None  # pre-AC banks never reach overflow rows
        assert full_grid.choose() == (first, "left")
        full_grid.blocked_boxes.add((first[0] - 2, first[1]))  # a live entity on the first site
        assert full_grid.choose() == (second, "left")
        ab._REFINERY_SITE_RESERVATIONS[("nauvis", "player", "iron-plate")] = (second, (second[0] + 3, second[1] + 3))
        assert full_grid.choose() == (third, "left")  # a reserved refinery district is never overlapped
        for origin in overflow:
            mall_builder._record_owned_overflow_cell("nauvis", "player", origin)
        full_grid.states.update({o: ("inserter", "inserter", "requester-chest") for o in overflow})
        assert full_grid.choose() is None  # the row cap is the ceiling
        monkeypatch.setattr(material_reservations, "_ACTIVE_LEDGER", None)
        full_grid.states.update({o: ("-", "-", "-") for o in overflow})
        assert full_grid.choose() is None  # no run ledger to record ownership: no overflow at all


def test_unclaimed_overflow_hardware_is_never_treated_as_a_mall_cell(full_grid, monkeypatch, tmp_path):
    from orchestrator.checkpoint_milestones import CheckpointEvaluator, FactorySnapshot
    from orchestrator.checkpoint_restart_state import export_restart_state, import_restart_state

    first, mid, *_ = overflow = mall_builder._overflow_cell_origins(REFERENCE)
    far = overflow[4]  # well below the fixed grid's whole rectangle, beyond unclaimed `mid`
    # Foreign hardware on unclaimed overflow sites: `first` (spare column) + `mid` (between fixed grid and `far`).
    full_grid.states[first] = ("iron-gear-wheel", "-", "requester-chest")
    full_grid.states[mid] = ("iron-gear-wheel", "-", "requester-chest")
    station = mall_builder.cell_substation(REFERENCE, first)
    monkeypatch.setattr(mall_builder, "quad_mall_slot_count", lambda *_a: 0)
    monkeypatch.setattr(mall_builder.live_base, "area_entity_records", lambda *_a: [
        {"name": "substation", "position": list(station), "force": "player", "is_ghost": False}])
    monkeypatch.setattr(mall_builder.live_base, "pole_network_id", lambda *_a: 7)
    monkeypatch.setattr(mall_builder.live_base, "network_generation_kw", lambda *_a: 500.0)
    queries: list[str] = []
    monkeypatch.setattr(mall_builder.live_base, "run_silent_command", lambda _c, lua: queries.append(lua) or "")
    client, fixed_slots = SimpleNamespace(command=lambda _lua: ""), 2 * len(mall_builder._cell_origins(REFERENCE))

    def query_boxes():
        mall_builder.mall_entity_positions(client, "nauvis", "player", REFERENCE, "assembling-machine-1")
        return [((float(x1), float(y1)), (float(x2), float(y2)))
                for x1, y1, x2, y2 in re.findall(r"\{\{([-\d.]+),([-\d.]+)\},\{([-\d.]+),([-\d.]+)\}\}", queries[-1])]

    def point_in_boxes(point, boxes):
        return any(lx <= point[0] <= hx and ly <= point[1] <= hy for (lx, ly), (hx, hy) in boxes)

    first_pos = mall_builder._slot_position(first, "left")
    mid_pos = mall_builder._slot_position(mid, "left")
    far_pos = mall_builder._slot_position(far, "left")

    def seen():
        boxes = query_boxes()
        return (mall_builder.locate_mall_cell(first_pos, REFERENCE),
                {o for o, _side, _p in mall_builder.mall_slot_positions(REFERENCE)} & {first, mid, far},
                mall_builder.mall_slot_count(object(), "nauvis", REFERENCE) - fixed_slots,
                station in mall_builder._reserved_mall_substation_positions(REFERENCE, "nauvis", "player"),
                mall_builder.powered_reserved_substation_neighbor(client, "nauvis", "player", REFERENCE,
                                                                  (station[0] + 6, station[1])),
                point_in_boxes(mid_pos, boxes),
                point_in_boxes(far_pos, boxes))

    with use_session_config(GRID):
        assert full_grid.choose() == (overflow[2], "left")  # never pairs with foreign halves at `first` or `mid`
        assert seen() == (None, set(), 0, False, None, False, False)  # lookup, borrowing, count, substations, upgrades
        # Claiming a distant overflow cell (`far`) must NOT widen the upgrade rectangle over unclaimed `mid`.
        mall_builder._record_owned_overflow_cell("nauvis", "player", far)
        assert seen() == (None, {far}, 0, False, None, False, True)
        # Checkpoint export -> restore into a fresh runtime directory preserves overflow ownership.
        source_out = tmp_path / "script-output"
        source_out.mkdir(parents=True, exist_ok=True)
        snap = FactorySnapshot(tick=10)
        bundle = export_restart_state(source_out, "overflow", "factorio-2/test-mod", snap, [snap], CheckpointEvaluator())
        restored_out = tmp_path / "restored" / "script-output"
        restored_out.mkdir(parents=True)
        import_restart_state(bundle, restored_out, episode_id="overflow", mod_scope="factorio-2/test-mod")
        restored_ledger = material_reservations.MaterialReservationLedger(
            restored_out, episode_id="overflow", surface="nauvis", force="player")
        monkeypatch.setattr(material_reservations, "_ACTIVE_LEDGER", restored_ledger)
        mall_builder.reset_owned_overflow_cells()
        assert mall_builder.owned_overflow_cells("nauvis", "player") == (far,)
        assert seen() == (None, {far}, 0, False, None, False, True)
        # Once `first` is also recorded by this run, all paths see it too (while unclaimed `mid` stays excluded).
        mall_builder._record_owned_overflow_cell("nauvis", "player", first)
        mall_builder.reset_owned_overflow_cells()
        assert seen() == ((first, "left"), {first, far}, 1, True, station, False, True)
    assert seen()[:4] == (None, set(), 0, False)  # the default runtime never reads the record
