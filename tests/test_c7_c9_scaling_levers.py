# Path: tests/test_c7_c9_scaling_levers.py | Purpose: Exercise the opt-in C7–C9 scaling contracts without a Factorio world.
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import stage_chemical as chemical, stage_extraction as extraction
from orchestrator.checkpoint_restart_state import (
    VERSION, _read_sidecars, install_sidecars, plan_sidecars, sidecar_registry,
)
from orchestrator.extraction_capacity import next_drill_phase
from orchestrator.extraction_state import ResourceMine
from orchestrator.operation_session import DeterministicSession
from orchestrator.resource_patches import ResourcePatch
from orchestrator.session_config import OperationSessionConfig, use_session_config
from planners.fluid_layout_search import oriented_fluid_row_candidates
from planners.plan_validation import actions, occupied_tile_indices, validate_no_collisions
from training.laya_clean_runner import Settings
from training.laya_guided_policy import GuidedPolicy
from training.laya_ops_runner import apply_terminal_extension_filter, compile_options, run
from tests.test_laya_ops_runner import FakeSession, FakeWorld


def test_scale_oil_menu_and_dispatch_are_default_off(monkeypatch):
    session = DeterministicSession.__new__(DeterministicSession)
    session.client, session.bridge, session.reference_point, session.emit = object(), object(), (0, 0), print
    assert "scale_oil" not in session._operations()
    assert (chemical.OPENING_REFINERY_COUNT, chemical.OPENING_PLASTIC_COUNT,
            chemical.OPENING_CRUDE_TARGET_PER_SECOND, chemical.DISTRICT_JACK_RADIUS) == (4, 2, 80, 120)
    fleet = [{"name": "oil-refinery", "recipe": "basic-oil-processing"}] * 4 + [
        {"name": "chemical-plant", "recipe": "plastic-bar", "products_finished": 1},
        {"name": "chemical-plant", "recipe": "plastic-bar", "status": "fluid_ingredient_shortage"},
    ]

    def option(demand, machines=fleet, *, enabled=False, results=()):
        board = {"needs": [{"item": "petroleum-gas", "required_per_s": demand, "goal_required_per_s": demand,
                            "condition": "fluid_supply_unknown"}]}
        return next((o for o in compile_options(board, list(results), machines=machines, scale_oil=enabled)["options"]
                     if o["option_id"] == "op.scale_oil"), None)

    assert option(45) is None
    assert option(36, enabled=True) is None
    assert option(45, fleet[:-1], enabled=True) is None
    offered = option(45, enabled=True)
    assert offered["params"] == {"required_petroleum_per_s": 45}
    assert offered["features"]["opening_petroleum_capacity_per_s"] == 36
    done = {"operation": "scale_oil", "ok": False, "code": "scale_oil_capacity_sufficient",
            "params": offered["params"], "tick": 1}
    assert option(45, enabled=True, results=[done]) is None
    assert option(50, enabled=True, results=[done]) is not None

    monkeypatch.setattr(chemical, "scale_oil", lambda *_a, **kwargs: kwargs)
    session.scale_oil_enabled = True
    dispatch = session._operations()["scale_oil"]
    assert dispatch(**offered["params"], jack_radius=260) == {
        "required_petroleum_per_second": 45.0, "jack_radius": 260.0,
    }


def test_scale_oil_replays_the_validated_row_after_an_interrupted_submission(tmp_path, monkeypatch):
    recipe = "basic-oil-processing"
    opening = oriented_fluid_row_candidates(
        recipe, 4, (0, 0), {"crude-oil": [(0, 30)], "petroleum-gas": [(0, -40)]},
    )[0]
    positions = chemical._positions(opening.plan, "oil-refinery")
    occupied = occupied_tile_indices([("opening", opening.plan)])
    plastic = SimpleNamespace(machine_positions=[(31, 18), (31, 22)], working_count=0, produced_count=1)
    refinery = SimpleNamespace(machine_positions=positions.copy())
    monkeypatch.setattr(chemical.live_base, "find_line",
                        lambda _c, _s, _f, item, *_a, **_k: plastic if item == "plastic-bar" else refinery)
    monkeypatch.setattr(chemical.live_base, "nearest_container", lambda *_a, **_k: (32, 22))
    monkeypatch.setattr(chemical, "_recover_fluid_row_layout",
                        lambda *_a: (opening.origin, opening.direction, opening.mirror))
    monkeypatch.setattr(chemical.live_base, "occupied_tiles", lambda *_a, **_k: occupied)
    monkeypatch.setattr(chemical.live_base, "water_tiles", lambda *_a: set())
    monkeypatch.setattr(chemical, "_connect_oil_cell_power", lambda *_a, **_k: None)
    surveys = []

    def jacks(_c, _s, _p, radius=chemical.DISTRICT_JACK_RADIUS, *, force):
        surveys.append((radius, force))
        return ([(0, 0)] * (4 if radius == 120 else 13), 0)

    monkeypatch.setattr(chemical, "_district_pumpjacks", jacks)
    episode = "scale-oil-test"
    src = tmp_path / "src" / "script-output"
    dst = tmp_path / "dst" / "script-output"
    bridge = SimpleNamespace(episode_id=episode, script_output=src)
    attempts = []

    def submit(_c, _b, _s, _f, packets, _emit, **_kwargs):
        attempts.append(packets)
        validate_no_collisions([("opening", opening.plan), *packets])
        if len(attempts) == 1:
            refinery.machine_positions += chemical._positions(packets[1][1], "oil-refinery")
            raise RuntimeError("interrupted")

    monkeypatch.setattr(chemical, "_submit_oil_cell_packets", submit)

    def run():
        return chemical.scale_oil(object(), bridge, "nauvis", "player", lambda *_a: None,
                                  lambda _m: None, required_petroleum_per_second=45, jack_radius=260)

    with pytest.raises(RuntimeError, match="interrupted"):
        run()
    bundle = {"version": VERSION, "scope": {"episode_id": episode},
              "sidecars": _read_sidecars(sidecar_registry(src, episode), episode)}
    assert len(bundle["sidecars"]["scale_oil"]) == 1
    install_sidecars(plan_sidecars(bundle, dst, episode_id=episode))
    bridge.script_output = dst
    result = run()
    assert result["ok"] and result["refineries"] == 5 and result["crude_target_per_s"] == 100
    assert surveys == [(120, "player"), (260, "player")]
    assert attempts[0] == attempts[1]
    record = chemical._load_scale_oil_record(sidecar_registry(dst, episode)["scale_oil"])
    assert record["rows"][0]["complete"] is True
    with pytest.raises(chemical.WorkStateSignal) as caught:
        run()
    assert caught.value.code == "scale_oil_capacity_sufficient"
    assert len(attempts) == 2


def test_scale_oil_remote_search_and_capacity_follow_the_requested_radius(monkeypatch):
    script = []

    def read(_client, lua):
        script.append(lua)
        return "1.5,1.5|0"

    monkeypatch.setattr(chemical.live_base, "run_silent_command", read)
    client = object()
    for radius in (None, 260):
        assert chemical._district_pumpjacks(client, "nauvis", (0, 0), radius, force="player") == ([(1.5, 1.5)], 0)
    assert "<=14400.0" in script[0] and "<=67600" in script[1]
    asked = []
    surveyed = {}
    packets = []
    occupied = {(200, y) for y in range(-96, 31)} | {(200, 33)}
    water = {(200, 31), (200, 32)}

    def grid(_c, _s, _anchor, *, radius):
        asked.append(radius)
        return {(4, 0): 5}

    real_spots = chemical.extra_pumpjack_spots

    def spots(tiles, first, dest, *, draw_per_second, **kwargs):
        assert tiles == [(220.5, 0.5)] and draw_per_second == 100 - 8
        return real_spots(tiles, first, dest, draw_per_second=draw_per_second, **kwargs)

    def terrain(kind, tiles):
        def survey(_client, _surface, lo, hi, **_kwargs):
            surveyed[kind] = (lo, hi)
            return {(x, y) for x, y in tiles if lo[0] <= x < hi[0] and lo[1] <= y < hi[1]}
        return survey

    monkeypatch.setattr(chemical, "_crude_patch_grid", grid)
    monkeypatch.setattr(chemical, "_CRUDE_EXPANSION_FAILED_CELLS", set())
    monkeypatch.setattr(chemical, "_crude_patch_tiles", lambda *_a, **_k: [(220.5, 0.5), (270.5, 0.5)])
    monkeypatch.setattr(chemical, "extra_pumpjack_spots", spots)
    monkeypatch.setattr(chemical.live_base, "occupied_tiles", terrain("occupied", occupied))
    monkeypatch.setattr(chemical.live_base, "water_tiles", terrain("water", water))
    monkeypatch.setattr(chemical, "_submit_oil_cell_packets",
                        lambda _c, _b, _s, _f, plans, _emit: packets.extend(plans))
    assert chemical._expand_remote_crude_if_starved(
        client, object(), "nauvis", "player", lambda *_a: None, lambda _m: None, (0, 0),
        crude_target=100, district_jacks=([(1.5, 1.5)], 0), jack_radius=260, crude_to=(181, 0),
    )
    assert asked == [260]
    lo, hi = surveyed["occupied"]
    assert surveyed["water"] == (lo, hi)
    assert lo == (181 - 96, -96) and hi[1] >= 97
    route = {(int(action["position"]["x"]), int(action["position"]["y"]))
             for action in actions(packets[0][1])}
    assert route.isdisjoint(occupied | water)
    assert any(x == 200 and y >= 34 for x, y in route)
    assert all(lo[0] <= x < hi[0] and lo[1] <= y < hi[1] for x, y in route)


def test_copper_and_stone_pass_96_only_in_the_independent_opt_in_session(monkeypatch):
    independent = False
    line = SimpleNamespace(machine_count=48, machine_positions=((0.5, 0.5),))
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a: independent)
    monkeypatch.setattr(ab, "_bootstrap_state", lambda *_a: None)
    monkeypatch.setattr(ab.live_base, "available_items", lambda *_a: {})
    monkeypatch.setattr(ab.live_base, "find_line", lambda *_a, **_k: line)
    monkeypatch.setattr(ab, "_refinery_machine_positions", lambda *_a: line.machine_positions)
    monkeypatch.setattr(ab, "recover_managed_refinery", lambda *_a, **_k: SimpleNamespace(furnace_count=48))
    phases = []

    def plan(*_args, **kwargs):
        phases.append(next_drill_phase(96, unbounded=kwargs["unbounded_growth"]))
        raise extraction.PendingSystemDeferred("test observation")

    monkeypatch.setattr(ab, "plan_local_extraction", plan)
    client = object()

    def observe():
        for recipe in ("copper-plate", "stone-brick"):
            with pytest.raises(ab.ProductionPrerequisiteDeferred, match="test observation"):
                ab.build_mining_stage(client, object(), "nauvis", "player", recipe, (0, 0), print, expand=True)

    with use_session_config(OperationSessionConfig(unbounded_post_plastic_extraction=True)):
        observe()
        independent = True
        observe()
        for recipe in ("copper-plate", "stone-brick"):
            _, target = ab._cohesive_smelter_target(
                client, "nauvis", "player", recipe,
                SimpleNamespace(smelter_origin=(0, 0), drill_count=96, system_drill_count_before=96,
                                mining_productivity_bonus=0, ore=ab.LINE_RECIPES[recipe]["ingredients"][0]),
                True, lambda _m: None,
            )
            assert target > line.machine_count
    observe()
    assert phases == [None, None, 192, 192, None, None]


def test_bounded_search_preserves_limits_and_attaches_exhaustion_fact(monkeypatch):
    owned = ResourceMine(output=(0.5, 0.5), drill_count=3, row_capacity=3, belt_y=0.5,
                         first_column_x=4.5, haul_head=(12.5, 0.5), growth_direction=-1)
    patch = ResourcePatch((0, 0), (-30, -30), (30, 30), 3000)

    def no_site(*_a, **_k):
        raise extraction.PendingSystemDeferred("no disjoint row")

    monkeypatch.setattr(extraction, "_cached_new_direct_mine", no_site)
    results = []
    for enabled in (False, True):
        with use_session_config(OperationSessionConfig(unbounded_post_plastic_extraction=enabled)):
            with pytest.raises(extraction.DistrictExpansionUnbuildable) as caught:
                extraction._second_collector(
                    object(), "nauvis", "copper-ore", owned, patch, 6, belt_type="transport-belt",
                    inserter_type="fast-inserter", belt_stock=0, reserved_tiles=frozenset(),
                    link_route=lambda *_a: "reuse refused", causes={},
                )
        details = caught.value.details
        assert details["attempts"] == [{"stage": "row", "reason": "no disjoint row"}]
        assert details["row_limit"] == extraction.SECOND_COLLECTOR_MAX_ROWS
        assert details["site_probe_limit"] == extraction.NEW_MINE_MAX_CANDIDATES
        results.append(details)
    assert results[1] == {**results[0], "search_exhausted": True}


def test_fast_belt_gate_uses_throughput_with_producer_and_nominal_fallback(monkeypatch):
    class NativeClient:
        calls = []
        readings = iter(("0,0", "600,80.0", "1200,81", "1800,81", "2400,nan", "3000,inf", "NONE"))

        def command(self, lua):
            self.calls.append(lua)
            return next(self.readings)

    client = NativeClient()
    working = False
    irons = (24, 24)
    monkeypatch.setattr(ab, "_electric_furnace_producer_started", lambda *_a: working)
    monkeypatch.setattr(ab, "_iron_capacity_for_fast_belts", lambda *_a: irons)

    def gate():
        return ab._fast_transport_belt_gate_open(client, "nauvis", "player")

    assert not gate()
    working = True
    assert gate() and client.calls == []
    with use_session_config(OperationSessionConfig(measured_belt_furnace_gates=True)):
        assert gate()  # first sample: 24/24
        irons = (12, 12)
        assert gate()  # measured 8/s
        irons = (24, 24)
        assert not gate()  # measured 0.1/s
        for _ in range(4):
            assert gate()  # idle, NaN, infinity and missing telemetry all use 24/24
    assert all('get_input_count("iron-plate")' in lua for lua in client.calls)


def test_bootstrap_furnace_headroom_uses_measured_draw_and_unreserved_stock(monkeypatch):
    draw = None
    stock = 18
    monkeypatch.setattr(ab, "_measured_item_rate", lambda *_a, consumed: draw if consumed else None)
    monkeypatch.setattr(ab, "_stocked_furnaces_cover_growth",
                        lambda _c, _s, _f, _r, wanted, existing: wanted - existing <= stock)
    assert ab.BOOTSTRAP_FURNACE_CAPS == {
        "iron-plate": 12, "copper-plate": 6, "stone-brick": 6, "steel-plate": ab.STEEL_BASELINE_FURNACES,
    }
    client = object()

    def cap(recipe="copper-plate"):
        nominal = ab.BOOTSTRAP_FURNACE_CAPS[recipe]
        return ab._bootstrap_furnace_headroom(client, "nauvis", "player", recipe, nominal, 24, nominal)

    assert cap() == 24
    assert cap("steel-plate") == 1
    with use_session_config(OperationSessionConfig(measured_belt_furnace_gates=True)):
        assert cap() == 24
        spec = ab.LINE_RECIPES["copper-plate"]
        draw = 11.5 * ab.MACHINE_SPEEDS[spec["machine"]] * spec.get("product_amount", 1) / spec["craft_time"]
        assert cap() == 12
        stock = 4
        assert cap() == 6
        stock = 18
        for draw in (None, 0.0, -1.0, float("nan"), float("inf")):
            assert cap() == 24
            assert cap("steel-plate") == 6
        draw = 0.01
        assert cap("steel-plate") == 1  # the six-furnace fallback applies only when draw is unavailable
    assert cap() == 24


def test_terminal_filter_guards_wait_menu_force_and_no_progress_bands(tmp_path, monkeypatch):
    import dataclasses
    import training.laya_ops_checkpoint as checkpoint

    board = {"needs": [{"item": "iron-plate", "condition": "under_capacity", "goal_required_per_s": 1}]}
    foundation = {"operation": "foundation", "params": {"recipe": "iron-plate"}, "ok": True, "code": "submitted"}
    refused = {"operation": "extend", "params": {"recipe": "iron-plate"}, "ok": False,
               "code": "district_expansion_unbuildable", "blocker_stock": {"drills": 5}, "tick": 10,
               "details": {"search_exhausted": True, "attempts": [], "row_limit": 8, "site_probe_limit": 300}}

    def menu(streak, **kwargs):
        return compile_options(board, [foundation] + [refused] * streak, **kwargs)

    def extend(result):
        return next((option for option in result["options"] if option["family"] == "extend"), None)

    for streak, band in ((0, "none"), (1, "repeat"), (4, "repeat"), (5, "severe"), (9, "severe")):
        features = extend(menu(streak))["features"]
        assert (features["no_progress"], features["no_progress_band"]) == (min(5, streak), band)
    blocked = menu(9)
    option = extend(blocked)
    assert option["extension_search"]["search_exhausted"] is True
    assert apply_terminal_extension_filter(blocked) is blocked
    filtered = apply_terminal_extension_filter(blocked, enabled=True)
    assert extend(filtered) is None
    assert all(option["option_id"] not in need["options"] for need in filtered["needs"])
    minimal = {"options": [o for o in blocked["options"] if o["family"] in {"extend", "wait"}], "needs": []}
    assert apply_terminal_extension_filter(minimal, enabled=True) is minimal
    for eligible in (menu(9, force_extend=True), menu(9, stock={"drills": 6})):
        assert apply_terminal_extension_filter(eligible, enabled=True) is eligible

    class ExtensionPolicy(GuidedPolicy):
        def choose(self, state, menu):
            self.extension = extend(menu)
            chosen = self.extension or next(o for o in menu["options"] if o["family"] == "wait")
            return {"option_id": chosen["option_id"], "need_id": chosen["need_id"], "probability": 1.0, "rules": []}

    settings = Settings(ops_hard_filter_terminal_extension_block=True)
    for force in (False, True):
        policy, session = ExtensionPolicy(1), FakeSession()
        summary = run(FakeWorld(), policy, session=session, settings=settings,
                      journal=tmp_path / str(force) / "journal.jsonl", decisions=1, measure_ticks=600,
                      run_id="terminal-extension", seed=1, carried=[foundation, refused],
                      **({"force_extend": True} if force else {}))
        assert summary["decisions"] == 1 and summary["failures"] == 0
        if force:
            assert policy.extension["features"]["terminal_extension_block"] is True
            assert policy.extension["features"]["blocker_unchanged"] is True
            assert session.calls == [("extend", {"recipe": "iron-plate", "force_extend": True})]
        else:
            assert policy.extension is None and session.calls == []

    # Exact recovery accepts a pre-Wave-3C checkpoint dict omitting the four default-off fields,
    # while still rejecting a caller that tries to toggle one of those fields on during recovery.
    captures = []

    def fake_capture(adapter, policy, session, destination, controller):
        stored = {**controller, "rng": policy.rng.getstate(), "session": {"episode_id": "logical"},
                  "policy": {"class": type(policy).__name__, "epsilon": policy.epsilon,
                             "preferences": policy.preferences}}
        captures.append(checkpoint.decode(checkpoint.encode(stored)))
        return {"tick": adapter.tick, "capture_seconds": 0}

    monkeypatch.setattr(checkpoint, "capture", fake_capture)
    monkeypatch.setattr(checkpoint, "restore_session", lambda *a: None)
    default_settings = Settings(max_game_ticks=540000, max_wall_seconds=6000)
    run(FakeWorld(), GuidedPolicy(3), session=FakeSession(),
        journal=tmp_path / "legacy-prefix.jsonl", decisions=2, measure_ticks=600,
        seed=3, run_id="legacy-recovery", settings=default_settings,
        checkpoint_dir=tmp_path / "bundles", checkpoint_ticks=300)
    legacy_state = captures[0]
    for omitted in ("ops_scale_oil", "ops_unbounded_post_plastic_extraction",
                    "ops_measured_belt_furnace_gates", "ops_hard_filter_terminal_extension_block"):
        legacy_state["settings"].pop(omitted, None)
    restored_settings = Settings(**legacy_state["settings"])
    resumed = run(FakeWorld(), GuidedPolicy(999), session=FakeSession(),
                  journal=tmp_path / "legacy-resumed.jsonl", decisions=2, measure_ticks=600,
                  seed=3, run_id="legacy-recovery", settings=restored_settings, recovery=legacy_state)
    assert resumed["decisions"] == 2
    with pytest.raises(ValueError, match="mismatch"):
        run(FakeWorld(), GuidedPolicy(999), session=FakeSession(),
            journal=tmp_path / "legacy-bad.jsonl", decisions=2, measure_ticks=600,
            seed=3, run_id="legacy-recovery",
            settings=dataclasses.replace(restored_settings, ops_scale_oil=True), recovery=legacy_state)
