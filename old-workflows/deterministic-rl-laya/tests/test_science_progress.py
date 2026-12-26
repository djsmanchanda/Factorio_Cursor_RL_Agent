# Path: tests/test_science_progress.py | Purpose: Keep queued duplicates and one waiting input from holding up science.
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab, dedicated_science as science, live_base, science_feedstocks
from orchestrator.material_reservations import CompactCellClaim, MaterialReservationLedger
from orchestrator.operation_session import DeterministicSession
from orchestrator.parts_mall import MaterialShortage
from orchestrator.session_config import OperationSessionConfig, use_session_config
from orchestrator.work_state import WorkStateSignal
from planners.plan_validation import actions, entity_footprint_tiles
from planners.transport_occupancy import Occupant
from tests.test_dedicated_science import CATALOG, fake_survey, graph  # noqa: F401
from training.laya_clean_runner import Settings
from training.laya_variants import apply, load_variant

pytestmark = pytest.mark.deterministic
VARIANTS = Path("docs/rl/laya_variants")
CHEST = "passive-provider-chest"
CABLE, CIRCUIT, DRILL = (f"paired_mall_{i}" for i in ("copper-cable", "electronic-circuit", "electric-mining-drill"))
PLASTIC = ab._PLASTIC_OUTPUT_PACKET
GROWTH = "prepare_copper-plate_refinery_growth"
BLUE = "chemical-science-pack"
ON = OperationSessionConfig(pack_input_progress=True)


def test_each_arm_adds_one_default_off_lever():
    names = ("ops-forecast-compact-science-rows", "ops-science-commissioning", "ops-science-duplicates-last",
             "ops-science-pack-inputs")
    arms = [apply(load_variant(VARIANTS / f"{n}.json")) for n in names]
    levers = ("ops_science_commissioning", "ops_duplicate_cells_last", "ops_pack_input_progress")
    assert not any(getattr(Settings(), lever) for lever in levers)
    for (before, rules, clock), after, lever in zip(arms, arms[1:], levers):
        assert not getattr(before, lever)
        assert after == (replace(before, catalog=after[0].catalog, **{lever: True}), rules, clock)
    assert not any(a.ops_balanced_plate_outlet for a, _, _ in arms)
    shared = ("ops_pack_input_progress", "ops_raw_stone_from_rocks", "ops_steel_outlet_room")
    assert not any(getattr(Settings(), lever) for lever in shared) and Settings().steady_power_percent is None
    levers += shared[1:]
    runner = Path("training/laya_ops_runner.py").read_text()
    for lever in levers[1:]:
        assert f'("{lever}", settings.{lever})' in runner


def test_the_mixes_share_one_core_and_balance_every_tweak():
    control, _, clock = apply(load_variant(VARIANTS / "ops-science-commissioning.json"))
    core = dict.fromkeys(("ops_pack_input_progress", "ops_raw_stone_from_rocks", "ops_steel_outlet_room"), True)
    rules = lambda s: {r["rule_id"]: r for r in json.loads(Path(s.catalog).read_text())["rules"]}
    mixes = []
    for path in sorted((VARIANTS / "science-core").glob("*.json")):
        on = {"core": (), "all": ("steam", "chest", "growth", "calm")}.get(path.stem, tuple(path.stem.split("-")))
        got, policy, runtime = apply(load_variant(path))
        extra = {**({"steady_power_percent": 80} if "steam" in on else {}),
                 **({"ops_duplicate_cells_last": True} if "chest" in on else {})}
        assert got == replace(control, catalog=got.catalog, **core, **extra), path
        assert (policy, runtime) == ({"epsilon": 0.05} if "calm" in on else {}, clock)
        before, after = rules(control), rules(got)
        changed = {k for k in before if before[k] != after[k]}
        assert before.keys() == after.keys() and changed == (
            {"mission.ops-extend", "mission.ops-foundation"} if "growth" in on else set())
        for rule in changed:
            assert [(b["when"], b["weight"] * (3 if b["weight"] >= 1 else 1)) for b in before[rule]["prefer"]] == [
                (a["when"], a["weight"]) for a in after[rule]["prefer"]]
        mixes.append(frozenset(on))
    names = ("steam", "chest", "growth", "calm")
    assert len(set(mixes)) == len(mixes) == 8
    for i, a in enumerate(names):  # Every tweak, and every pair, appears equally often on and off.
        assert sum(a in m for m in mixes) == 4
        for b in names[i + 1:]:
            assert sum(a in m and b in m for m in mixes) == sum(not {a, b} & m for m in mixes) == 2


# --- 1. An unbuilt second cell waits behind everything else -------------------------------------

def _cell(x, side="left", **kw):
    return CompactCellClaim(((x, 44), side), **kw)


@pytest.fixture
def scarce(tmp_path):
    """Compact 206152, decisions 178 to 435: three chests in stock, all held, and copper growth short of one."""
    ledger = MaterialReservationLedger(tmp_path / "script-output", episode_id="t", surface="nauvis", force="player")
    stock = {CHEST: 3, "requester-chest": 4, "inserter": 30, "assembling-machine-1": 4, "electric-furnace": 6}
    kit = {CHEST: 1, "requester-chest": 1, "inserter": 2, "assembling-machine-1": 1}
    with use_session_config(OperationSessionConfig(dependency_depth_reservations=True)):
        ledger.declare(PLASTIC, {CHEST: 1}, stock, target_item="plastic-bar", priority=110)
        for project, item, x in ((CABLE, "copper-cable", 43), (CIRCUIT, "electronic-circuit", 54),
                                 (DRILL, "electric-mining-drill", 32)):
            ledger.declare(project, kit, stock, target_item=item, priority=100, hold_until_producing=True,
                           compact_cell=_cell(x))
        ledger.declare(GROWTH, {CHEST: 1, "inserter": 12, "electric-furnace": 6}, stock)
        yield ledger, stock


def _holders(ledger, stock):
    ledger.shortage_targets(GROWTH, stock)
    return {p.project_id for p in ledger.projects.values() if p.reserved.get(CHEST)}


def test_queued_duplicates_release_the_chest_growth_and_a_first_producer_need(scarce):
    ledger, stock = scarce
    assert _holders(ledger, stock) == {PLASTIC, CABLE, CIRCUIT}
    assert ledger.projects[GROWTH].state == ledger.projects[DRILL].state == "supply_wait"
    ledger.standing_items = frozenset({"copper-cable", "electronic-circuit"})
    assert _holders(ledger, stock) == {PLASTIC, DRILL, GROWTH}
    assert ledger.projects[GROWTH].state == ledger.projects[DRILL].state == "ready"
    # The duplicates keep their bills and are funded as soon as chests arrive.
    assert {ledger.projects[k].state for k in (CABLE, CIRCUIT)} == {"supply_wait"}
    stock[CHEST] = 5
    assert _holders(ledger, stock) == {PLASTIC, DRILL, GROWTH, CABLE, CIRCUIT}


def test_other_work_holds_a_chest_before_a_complete_duplicate_bill(scarce):
    """A smelter also short of a splitter is not fundable yet, but its chest must still be there."""
    ledger, stock = scarce
    ledger.declare(GROWTH, {CHEST: 1, "splitter": 1}, stock)
    ledger.projects[DRILL] = replace(ledger.projects[DRILL], state="completed", reserved={})
    stock[CHEST] = 2
    assert GROWTH not in _holders(ledger, stock)
    ledger.standing_items = frozenset({"copper-cable", "electronic-circuit"})
    assert _holders(ledger, stock) == {PLASTIC, GROWTH}


def test_second_cells_get_no_kit_chest_until_the_base_makes_one(scarce):
    """82 of 90 runs spent kit chests on second cells, before any smelter had asked for one."""
    ledger, stock = scarce
    for project in (GROWTH, DRILL):
        ledger.projects[project] = replace(ledger.projects[project], state="completed", reserved={})
    ledger.standing_items = frozenset({"copper-cable", "electronic-circuit"})
    ledger.kit_chests_only = True
    stock[CHEST] = 9
    assert ledger.shortage_targets(CABLE, stock) == {CHEST: 10}
    assert _holders(ledger, stock) == {PLASTIC}
    assert ledger.preview_allocatable_stock(stock, claimant=CABLE)[CHEST] == 0
    # Only second cells are held back.
    assert ledger.preview_allocatable_stock(stock, claimant="modular_iron-plate_refinery")[CHEST] == 8
    ledger.kit_chests_only = False
    assert _holders(ledger, stock) == {PLASTIC, CABLE, CIRCUIT}


def test_the_order_holds_inside_a_projection_and_is_never_saved(scarce):
    ledger, stock = scarce
    ledger.standing_items = frozenset({"copper-cable", "electronic-circuit"})
    assert ledger.preview_allocatable_stock(stock, claimant=GROWTH)[CHEST] == 1
    ledger.shortage_targets(GROWTH, stock)
    assert "standing_items" not in ledger.path.read_text()
    fresh = MaterialReservationLedger(ledger.path.parents[2] / "script-output", episode_id="t",
                                      surface="nauvis", force="player")
    assert fresh.standing_items == frozenset() and _holders(fresh, stock) == {PLASTIC, CABLE, CIRCUIT}


@pytest.mark.parametrize("case", ["first_producer", "dispatched", "demand_slot", "released", "claimant"])
def test_only_an_untouched_duplicate_gives_way(scarce, case):
    ledger, stock = scarce
    ledger.standing_items = frozenset({"copper-cable"} if case != "first_producer" else {"electronic-circuit"})
    cable = ledger.projects[CABLE]
    if case == "dispatched":
        ledger.begin_compact_dispatch(CABLE)
    elif case == "demand_slot":
        ledger.projects[CABLE] = replace(cable, compact_cell=_cell(43, demand_slot=True))
    elif case == "released":
        ledger.projects[CABLE] = replace(cable, released_hardware={"inserter": 1})
    elif case == "claimant":
        ledger.dependency_claimants = (CABLE,)
    assert not ledger.is_duplicate_cell(ledger.projects[CABLE])
    assert CABLE in _holders(ledger, stock)


def test_session_counts_lent_cells_and_waits_for_the_first_made_chest(scarce, monkeypatch):
    ledger, _ = scarce
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    log = []
    session = DeterministicSession.__new__(DeterministicSession)
    session.emit = log.append
    # Smoke 206211, decision 49: the cable cell runs beside a neighbour lent to make pipes, and the pair
    # is marked loaned. The circuit cell itself is lent out. The drill order is a first cell.
    cells = [{"recipe": "copper-cable", "standing": True, "loaned": True},
             {"recipe": "pipe", "standing": False, "loaned": True}]
    loans = [{"lender": "electronic-circuit", "making": "pipe"}]
    for _ in range(2):
        session.queue_duplicate_cells(cells, loans, 15)
    assert ledger.standing_items == {"copper-cable", "electronic-circuit"} and ledger.kit_chests_only
    assert log == [f"  DUPLICATE CELLS LAST (ops_duplicate_cells_last): {CABLE}, {CIRCUIT}; "
                   "no chests until the base makes one"]
    session.queue_duplicate_cells(cells, loans, 16)
    assert not ledger.kit_chests_only and log[-1].endswith("; behind all other work")
    session.queue_duplicate_cells(None, None, None)
    assert not ledger.standing_items and ": none" in log[-1]


# --- 2. One waiting input does not stop the others ----------------------------------------------

def _signal(code, classification="intended_difficulty"):
    return WorkStateSignal(code, code=code, classification=classification, state="constructing")


@pytest.fixture
def pack(tmp_path, monkeypatch, graph):  # noqa: F811
    log, calls, answers = [], [], {}
    session = SimpleNamespace(script_output=tmp_path, episode_id="fixture", emit=log.append, reference_point=(0, 0),
                              client=object(), bridge=SimpleNamespace(export_recipe_catalog=lambda **_: CATALOG))

    def ensure(c, b, s, f, item, ref, emit, source_key):
        calls.append((item, source_key))
        raise answers.get(source_key, _signal("science_source_construction"))

    monkeypatch.setattr(science_feedstocks, "ensure_science_feedstock", ensure)

    def attempt(item=BLUE, config=ON):
        calls.clear()
        with use_session_config(config), pytest.raises(WorkStateSignal) as raised:
            science.advance_science_line(session, item=item)
        return raised.value.code, list(calls)

    return SimpleNamespace(attempt=attempt, answers=answers, log=log, inputs=graph[1])


def test_every_blue_input_advances_while_the_first_one_waits(pack):
    code, control = pack.attempt(config=OperationSessionConfig())
    assert len(control) == 1 and not pack.log
    waiting, calls = pack.attempt()
    assert waiting == code and calls[0] == control[0]
    # One bounded step each: a branch still stops at its own first wait.
    assert len(calls) == len(pack.inputs[BLUE]) == 3
    assert ("sulfur", BLUE) in calls
    assert len(pack.log) == 2 and all("PACK INPUTS (ops_pack_input_progress)" in line for line in pack.log)


def test_shortages_and_faults_still_stop_at_the_first_input(pack):
    first = pack.attempt(config=OperationSessionConfig())[1][0]
    pack.answers[first[1]] = MaterialShortage("row", {"pipe": 5}, {"pipe": 1})
    assert pack.attempt() == ("material_shortage", [first])
    pack.answers[first[1]] = _signal("infrastructure_collision", "bug")
    assert pack.attempt() == ("infrastructure_collision", [first])


def test_a_later_shortage_does_not_replace_the_first_wait(pack):
    pack.answers[BLUE] = MaterialShortage("sulfur", {"chemical-plant": 1}, {})
    code, calls = pack.attempt()
    assert code == "science_source_construction" and len(calls) == 3
    assert any("sulfur material_shortage" in line for line in pack.log)


def test_an_intermediate_row_keeps_its_ordinary_order(pack):
    assert len(pack.attempt("advanced-circuit")[1]) == 1


@pytest.mark.parametrize("config, built", [(OperationSessionConfig(), 1), (ON, 2)])
def test_one_attempt_builds_and_saves_a_real_row_in_each_assembled_branch(
        tmp_path, monkeypatch, graph, config, built):  # noqa: F811
    installed, occupied, sites, ports = set(), [], [], {}
    session = SimpleNamespace(script_output=tmp_path, episode_id="fixture", emit=lambda _: None, reference_point=(0, 0),
                              client=object(), bridge=SimpleNamespace(export_recipe_catalog=lambda **_: CATALOG))

    def ensure(c, b, s, f, item, ref, emit, source_key):
        return ports.setdefault((item, source_key), (0.5, -60.5 + 12 * len(ports), "east"))

    def find_sites(c, s, anchors, *a, **kw):
        sites.append(1)
        return {p: (14, -60 + 40 * len(sites)) for p in anchors}

    def submit(c, b, s, plan, owner, emit, **kw):
        for a in actions(plan):
            installed.add((a["entity"], science._position(a)))
            occupied.append(Occupant("live_entity", entity_footprint_tiles(a), name=a["entity"],
                                     direction=a.get("direction"), underground_type=a.get("underground_type")))
        return {"ok": True, "tick": 1, "failed_placements": 0, "recipe_failures": 0}

    fake_survey(monkeypatch, occupied)
    monkeypatch.setattr(science_feedstocks, "ensure_science_feedstock", ensure)
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_a, **_k: set().union(*(o.tiles for o in occupied)))
    monkeypatch.setattr(live_base, "find_clear_areas", find_sites)
    monkeypatch.setattr(live_base, "construction_entity_states", lambda c, s, f, points: {
        p: "installed" if p in installed else "unplaced" for p in points})
    monkeypatch.setattr(science, "active_material_ledger", lambda: None)
    monkeypatch.setattr(science, "_submit", submit)
    with use_session_config(config), pytest.raises(WorkStateSignal) as wait:
        science.advance_science_line(session, item=BLUE)
    assert wait.value.code == "dedicated_science_construction"
    rows = science._load(session)["rows"]
    assert len(rows) == built and wait.value.details["item"] in rows
    assert all(p["ack"] for row in rows.values() for p in row["packets"])
    assert (("sulfur", BLUE) in ports) == config.pack_input_progress


# --- 3. An installed outlet outranks a neighbour's unused growth --------------------------------

def _stick_row():
    """Control 206170: iron-stick had one machine at (14, -39) and kept land for five."""
    item = "iron-stick"
    plan, ports, _ = science._row_layout(item, (14, -39), 0, 1, {"rail"})
    return {item: {"origin": [14, -39], "ports": ports, "sources": {"iron-plate": [10.5, -45.5, "east"]},
                   "tap_count": 0, "branches": {}, "growth_slots": 5,
                   "packets": [{"count": 1, "plan": plan, "ack": None}]}}


@pytest.mark.parametrize("port, kept", [((27.5, -32.5, "north"), 3), ((24.5, -31.5, "north"), 2),
                                        ((60.5, -32.5, "north"), 4)])
def test_growth_gives_up_only_the_slices_over_an_installed_exit(graph, port, kept):  # noqa: F811
    record = {"rows": _stick_row()}
    tiles = lambda claim: {t for a in claim for t in entity_footprint_tiles(a)}  # noqa: E731
    full = tiles(science._expansion_apron_actions(record))
    open_exit = science._exit_tiles({"steel-plate": port})
    trimmed = tiles(science._expansion_apron_actions(record, keep_open=open_exit))
    expected = science._row_layout("iron-stick", (14, -39), 1, kept, set(), continuation=True)[0]
    assert trimmed == science._footprint(expected) <= full
    assert trimmed.isdisjoint(open_exit) and bool(full & open_exit) == (kept < 4)


@pytest.mark.parametrize("config", [OperationSessionConfig(), ON])
def test_engine_row_leaves_the_steel_outlet_206170_could_not_use(monkeypatch, tmp_path, graph, config):  # noqa: F811
    config = replace(config, compact_science_rows=True)
    session = SimpleNamespace(script_output=tmp_path, episode_id="fixture", client=None, emit=lambda _: None)
    session.bridge = SimpleNamespace(script_output=tmp_path, episode_id="fixture")
    rows = _stick_row()
    standing = [Occupant("live_entity", entity_footprint_tiles(a), name=a["entity"], direction=a.get("direction"),
                         underground_type=a.get("underground_type")) for a in actions(rows["iron-stick"]["packets"][0]["plan"])]
    sources = {"steel-plate": [27.5, -32.5, "north"], "iron-gear-wheel": [45.5, -60.5, "east"],
               "pipe": [45.5, -48.5, "east"]}
    fake_survey(monkeypatch, standing)
    monkeypatch.setattr(live_base, "occupied_tiles", lambda *_a, **_k: set().union(*(o.tiles for o in standing)))
    monkeypatch.setattr(live_base, "roboport_positions", lambda *_: [(40, -40)])
    monkeypatch.setattr(live_base, "nearest_powered_pole", lambda *_: ((60.5, -40.5), "medium-electric-pole"))
    monkeypatch.setattr(live_base, "find_clear_areas", lambda *_a, **_k: {0: (56, -56)})
    monkeypatch.setattr(science_feedstocks, "_placeable", lambda *_: True)
    monkeypatch.setattr(science, "_owner_construction_stock", lambda *_: dict.fromkeys(science.ROW_ENTITIES, 500))
    record = {"version": 2, "episode_id": "fixture", "rows": rows}
    build = lambda: science._build_packet(session, "engine-unit", None, sources, {BLUE}, 1, record)  # noqa: E731
    with use_session_config(config):
        if not config.pack_input_progress:
            with pytest.raises(WorkStateSignal) as blocked:
                build()
            assert blocked.value.code == "dedicated_science_site_wait"
            assert "source tile (27, -34) is not a legal district interface" in blocked.value.details["reason"]
            return
        plan = build()["plan"]
    feed = next(p["actions"] for p in plan["phases"] if p["name"] == "feed_steel-plate")
    assert science._position(feed[0]) == (27.5, -33.5)
    built = {t for o in standing for t in o.tiles}
    assert science._footprint(plan).isdisjoint(built) and record["rows"]["engine-unit"]["sources"] == sources
