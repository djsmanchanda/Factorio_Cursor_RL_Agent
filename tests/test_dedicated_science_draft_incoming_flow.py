# Path: tests/test_dedicated_science_draft_incoming_flow.py | Purpose: Verify pre-release foreign incoming flow detection for unsubmitted dedicated science drafts.
import copy
import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import dedicated_science as science
from orchestrator import live_base, science_feedstocks
from orchestrator.material_reservations import MaterialReservationLedger
from orchestrator.operation_invocations import Invocations, ReadbackRequired
from orchestrator.work_state import WorkStateSignal
from planners.belt_bridge import DIRECTION_VECTORS
from planners.plan_validation import actions, validate_build_plan
from planners.recipe_data import LINE_RECIPES, MACHINE_CAPABILITIES, MACHINE_SPEEDS
from planners.sandbox_infrastructure import build_layout_authorization
from planners.transport_occupancy import Occupant, RouteOccupancy

pytestmark = pytest.mark.deterministic
CATALOG = Path(__file__).parent / "fixtures/player_recipe_catalog.json"


@pytest.fixture
def graph():
    dictionaries = (LINE_RECIPES, MACHINE_CAPABILITIES, MACHINE_SPEEDS)
    snapshots = [copy.deepcopy(data) for data in dictionaries]
    try:
        catalog = json.loads(CATALOG.read_text())
        science.install_catalog_line_recipes(catalog)
        science.install_catalog_machines(catalog)
        yield science._graph(catalog, science_feedstocks.FEEDSTOCKS)
    finally:
        for data, snapshot in zip(dictionaries, snapshots, strict=True):
            data.clear()
            data.update(snapshot)


def _area_survey(monkeypatch, occupants, calls=None):
    def survey(_client, _surface, low, high, **_kwargs):
        if calls is not None:
            calls.append((low, high))
        selected = tuple(
            o for o in occupants
            if any(low[0] <= x < high[0] and low[1] <= y < high[1] for x, y in o.tiles)
        )
        return SimpleNamespace(occupancy=RouteOccupancy(selected))

    monkeypatch.setattr(live_base, "transport_occupancy_snapshot", survey)
    monkeypatch.setattr(live_base, "belt_underground_reach", lambda *_: 5)
    monkeypatch.setattr(
        live_base,
        "occupied_tiles",
        lambda _c, _s, low, high: {
            tile for o in occupants for tile in o.tiles
            if low[0] <= tile[0] < high[0] and low[1] <= tile[1] < high[1]
        },
    )


def _circuit_draft(monkeypatch, tmp_path, occupants):
    """Build a realistic electronic-circuit draft with an eastbound iron feed."""
    journal = Invocations(tmp_path, "fixture")
    session = SimpleNamespace(
        script_output=tmp_path,
        episode_id="fixture",
        client=None,
        emit=lambda _: None,
        bridge=SimpleNamespace(operation_invocations=journal),
    )
    record = {"version": 2, "episode_id": "fixture", "rows": {}}
    _area_survey(monkeypatch, occupants)
    monkeypatch.setattr(
        live_base,
        "find_clear_areas",
        lambda _c, _s, anchors, *a, **kw: {anchors[0]: (10, -20), anchors[1]: (30, -20)},
    )
    # Iron arrives from the west so its feed travels eastbound across multiple clear tiles.
    sources = {
        "iron-plate": [6.5, -14.5, "east"],
        "copper-cable": [25.5, -24.5, "south"],
    }
    occupants.extend([
        Occupant("live_entity", frozenset({(6, -15)}), name="transport-belt", direction="east"),
        # Model copper-cable's declared source as one lane of a 2-tile southbound splitter.
        Occupant("live_entity", frozenset({(25, -25), (26, -25)}), name="splitter", direction="south"),
    ])
    packet = science._build_packet(session, "electronic-circuit", None, sources, {"logistic-science-pack"}, 1, record)
    return session, journal, record, sources, packet


def test_normal_declared_inputs_and_splitters_pass_pre_release_check(monkeypatch, tmp_path, graph):
    occupants = []
    session, _journal, record, _sources, packet = _circuit_draft(monkeypatch, tmp_path, occupants)
    item = "electronic-circuit"
    row = record["rows"][item]
    plan = packet["plan"]

    iron_feed = next(p["actions"] for p in plan["phases"] if p["name"] == "feed_iron-plate")
    east_belt = next(a for a in iron_feed if a["entity"] == "transport-belt" and a["direction"] == "east")
    ex, ey = map(math.floor, science._position(east_belt))
    # Harmless neighbors: parallel belt, away-facing belt, and a southbound underground input.
    occupants.extend([
        Occupant("live_entity", frozenset({(ex, ey - 1)}), name="underground-belt",
                 direction="south", underground_type="input"),
        Occupant("live_entity", frozenset({(ex, ey + 1)}), name="transport-belt", direction="south"),
    ])
    # Head-on opposite belt facing the east tip of the row's eastbound input belt does not connect.
    row_east_tip = max(
        (a for a in plan["phases"][0]["actions"] if a["entity"] == "transport-belt" and a["direction"] == "east"),
        key=lambda a: a["position"]["x"],
    )
    tx, ty = map(math.floor, science._position(row_east_tip))
    occupants.append(Occupant("live_entity", frozenset({(tx + 1, ty)}), name="transport-belt", direction="west"))

    monkeypatch.setattr(live_base, "construction_entity_states", lambda _c, _s, _f, keys: dict.fromkeys(keys, "unplaced"))
    submitted = []
    monkeypatch.setattr(
        science,
        "_submit",
        lambda _c, _b, _s, submitted_plan, owner, _emit, **_kw: (
            submitted.append(owner) or {"ok": True, "tick": 10, "failed_placements": 0, "recipe_failures": 0}
        ),
    )

    with pytest.raises(WorkStateSignal) as exc:
        science._reconcile(session, item, row, record)

    assert exc.value.code == "dedicated_science_construction"
    assert submitted == ["dedicated_science_electronic-circuit_0"]
    assert science._load(session)["rows"][item]["packets"][0]["ack"] == science.plan_sha256(plan)


def test_new_foreign_side_feed_releases_unsubmitted_draft_and_replans_around_it(monkeypatch, tmp_path, graph):
    occupants = []
    session, _journal, record, sources, packet = _circuit_draft(monkeypatch, tmp_path, occupants)
    item = "electronic-circuit"
    owner = "dedicated_science_electronic-circuit_0"
    row = record["rows"][item]
    old_plan = packet["plan"]

    iron_feed = next(p["actions"] for p in old_plan["phases"] if p["name"] == "feed_iron-plate")
    east_belts = [a for a in iron_feed if a["entity"] == "transport-belt" and a["direction"] == "east"]
    assert len(east_belts) >= 2
    target = east_belts[len(east_belts) // 2]
    tx, ty = map(math.floor, science._position(target))
    # Simulate a later feedstock placing a southbound belt one tile north of the drafted eastbound feed.
    occupants.append(Occupant("live_entity", frozenset({(tx, ty - 1)}), name="transport-belt", direction="south"))

    ledger = MaterialReservationLedger(tmp_path / "script-output", episode_id="fixture", surface="nauvis", force="player")
    ledger.declare(owner, {"transport-belt": 4}, {"transport-belt": 4})
    monkeypatch.setattr(science, "active_material_ledger", lambda: ledger)
    monkeypatch.setattr(live_base, "construction_entity_states", lambda _c, _s, _f, keys: dict.fromkeys(keys, "unplaced"))
    monkeypatch.setattr(science, "_submit", lambda *_a, **_kw: pytest.fail("stale draft with side-feed must not submit"))

    with pytest.raises(WorkStateSignal) as exc:
        science._reconcile(session, item, row, record)

    assert exc.value.code == "dedicated_science_occupied"
    saved = science._load(session)
    assert saved["rows"] == {}
    assert ledger.projects[owner].state == "failed"
    assert ledger.projects[owner].reserved == {}

    # Replanning now observes the southbound belt and avoids its discharge tile (tx, ty).
    replacement = science._build_packet(session, item, None, sources, {"logistic-science-pack"}, 1, saved)
    validate_build_plan(replacement["plan"])
    assert (tx, ty) not in science._footprint(replacement["plan"])

    submitted = []
    monkeypatch.setattr(
        science,
        "_submit",
        lambda _c, _b, _s, submitted_plan, sub_owner, _emit, **_kw: (
            submitted.append(sub_owner) or {"ok": True, "tick": 20, "failed_placements": 0, "recipe_failures": 0}
        ),
    )
    with pytest.raises(WorkStateSignal) as exc:
        science._reconcile(session, item, saved["rows"][item], saved)
    assert exc.value.code == "dedicated_science_construction"
    assert submitted == [owner]


@pytest.mark.parametrize(
    "case, drafted_action, foreign_occupant, should_release",
    [
        (
            "ghost_side_belt",
            science._ghost("transport-belt", (10.5, 5.5), "east"),
            Occupant("entity_ghost", frozenset({(10, 4)}), name="transport-belt", direction="south"),
            True,
        ),
        (
            "foreign_splitter_lane",
            science._ghost("transport-belt", (10.5, 5.5), "east"),
            Occupant("live_entity", frozenset({(9, 4), (10, 4)}), name="splitter", direction="south"),
            True,
        ),
        (
            "foreign_underground_output",
            science._ghost("transport-belt", (10.5, 5.5), "east"),
            Occupant("live_entity", frozenset({(10, 4)}), name="underground-belt",
                     direction="south", underground_type="output"),
            True,
        ),
        (
            "foreign_underground_unknown_role",
            science._ghost("transport-belt", (10.5, 5.5), "east"),
            Occupant("entity_ghost", frozenset({(10, 4)}), name="underground-belt",
                     direction="south", underground_type=None),
            True,
        ),
        (
            "side_load_into_drafted_ug_input",
            {**science._ghost("underground-belt", (10.5, 5.5), "east"), "underground_type": "input"},
            Occupant("live_entity", frozenset({(10, 4)}), name="transport-belt", direction="south"),
            True,
        ),
        (
            "straight_into_drafted_ug_input",
            {**science._ghost("underground-belt", (10.5, 5.5), "east"), "underground_type": "input"},
            Occupant("live_entity", frozenset({(9, 5)}), name="transport-belt", direction="east"),
            True,
        ),
        (
            "side_load_into_drafted_ug_output",
            {**science._ghost("underground-belt", (10.5, 5.5), "east"), "underground_type": "output"},
            Occupant("live_entity", frozenset({(10, 4)}), name="transport-belt", direction="south"),
            True,
        ),
        (
            "straight_into_drafted_splitter",
            science._ghost("splitter", (10.5, 6.0), "east"),
            Occupant("live_entity", frozenset({(9, 5)}), name="transport-belt", direction="east"),
            True,
        ),
        (
            "foreign_underground_input_live",
            science._ghost("transport-belt", (10.5, 5.5), "east"),
            Occupant("live_entity", frozenset({(10, 4)}), name="underground-belt",
                     direction="south", underground_type="input"),
            False,
        ),
        (
            "foreign_underground_input_ghost",
            science._ghost("transport-belt", (10.5, 5.5), "east"),
            Occupant("entity_ghost", frozenset({(10, 4)}), name="underground-belt",
                     direction="south", underground_type="input"),
            False,
        ),
        (
            "opposite_head_on_belt",
            science._ghost("transport-belt", (10.5, 5.5), "east"),
            Occupant("live_entity", frozenset({(11, 5)}), name="transport-belt", direction="west"),
            False,
        ),
        (
            "behind_drafted_ug_output_hood",
            {**science._ghost("underground-belt", (10.5, 5.5), "east"), "underground_type": "output"},
            Occupant("live_entity", frozenset({(9, 5)}), name="transport-belt", direction="east"),
            False,
        ),
        (
            "opposite_drafted_ug_input",
            {**science._ghost("underground-belt", (10.5, 5.5), "east"), "underground_type": "input"},
            Occupant("live_entity", frozenset({(11, 5)}), name="transport-belt", direction="west"),
            False,
        ),
        (
            "side_of_drafted_splitter",
            science._ghost("splitter", (10.5, 6.0), "east"),
            Occupant("live_entity", frozenset({(10, 4)}), name="transport-belt", direction="south"),
            False,
        ),
        (
            "non_belt_adjacent_entity",
            science._ghost("transport-belt", (10.5, 5.5), "east"),
            Occupant("live_entity", frozenset({(10, 4)}), name="inserter", direction="south"),
            False,
        ),
    ],
)
def test_foreign_incoming_flow_variants_ghost_splitter_and_underground_rules(
    monkeypatch, tmp_path, case, drafted_action, foreign_occupant, should_release
):
    item = "iron-gear-wheel"
    plan = science._plan([{"name": "feed_iron-plate", "actions": [drafted_action]}])
    row = {"packets": [{"count": 1, "plan": plan, "ack": None}], "ports": {}, "sources": {}}
    record = {"version": 2, "episode_id": "fixture", "rows": {item: row}}
    journal = Invocations(tmp_path, "fixture")
    session = SimpleNamespace(
        script_output=tmp_path,
        episode_id="fixture",
        client=None,
        emit=lambda _: None,
        bridge=SimpleNamespace(operation_invocations=journal),
    )
    science._save(session, record)
    _area_survey(monkeypatch, [foreign_occupant])
    monkeypatch.setattr(live_base, "construction_entity_states", lambda _c, _s, _f, keys: dict.fromkeys(keys, "unplaced"))
    submitted = []
    monkeypatch.setattr(
        science,
        "_submit",
        lambda *_a, **_kw: (
            submitted.append(case) or {"ok": True, "tick": 5, "failed_placements": 0, "recipe_failures": 0}
        ),
    )

    with pytest.raises(WorkStateSignal) as exc:
        science._reconcile(session, item, row, record)

    saved_rows = json.loads(science._path(session).read_text())["rows"]
    if should_release:
        assert exc.value.code == "dedicated_science_occupied"
        assert saved_rows == {}
        assert submitted == []
    else:
        assert exc.value.code == "dedicated_science_construction"
        assert saved_rows[item]["packets"][0]["ack"] == science.plan_sha256(plan)
        assert submitted == [case]


@pytest.mark.parametrize("foreign_side_feed", [False, True])
def test_inline_extension_preserves_owned_join_and_rejects_foreign_side_feed(
    monkeypatch, tmp_path, graph, foreign_side_feed
):
    item = "iron-gear-wheel"
    origin = (10, 10)
    plan0, ports0, feeds0 = science._row_layout(item, origin, 0, 1, {"automation-science-pack"})
    intake, heading = feeds0["iron-plate"]
    sources = {"iron-plate": [intake[0], intake[1] - 1, heading]}
    plan0["phases"].append({"name": "feed_iron-plate", "actions": [science._ghost("transport-belt", intake, heading)]})
    ext_plan, _, _ = science._row_layout(item, origin, 1, 1, {"automation-science-pack"})
    pkt0 = {"count": 1, "plan": plan0, "ack": science.plan_sha256(plan0)}
    pkt1 = {"count": 1, "plan": ext_plan, "ack": None}
    row = {"origin": list(origin), "sources": sources, "ports": ports0, "packets": [pkt0, pkt1]}
    record = {"version": 2, "episode_id": "fixture", "rows": {item: row}}
    journal = Invocations(tmp_path, "fixture")
    session = SimpleNamespace(
        script_output=tmp_path,
        episode_id="fixture",
        client=None,
        emit=lambda _: None,
        bridge=SimpleNamespace(operation_invocations=journal),
    )
    science._save(session, record)

    # All packet 0 entities and the declared source are live; packet 1 is unplaced.
    occupants = [
        Occupant("live_entity", science.entity_footprint_tiles(a), name=a["entity"],
                 direction=a.get("direction"), underground_type=a.get("underground_type"))
        for a in actions(plan0)
    ]
    occupants.append(Occupant(
        "live_entity", frozenset({(math.floor(sources["iron-plate"][0]), math.floor(sources["iron-plate"][1]))}),
        name="transport-belt", direction=heading,
    ))
    ext_input = next(
        a for a in actions(ext_plan) if a["entity"] == "transport-belt" and a["direction"] == "east"
    )
    if foreign_side_feed:
        ex, ey = map(math.floor, science._position(ext_input))
        occupants.append(Occupant("live_entity", frozenset({(ex, ey - 1)}), name="transport-belt", direction="south"))

    _area_survey(monkeypatch, occupants)
    installed_keys = {(a["entity"], science._position(a)) for a in actions(plan0)}
    monkeypatch.setattr(
        live_base,
        "construction_entity_states",
        lambda _c, _s, _f, keys: {k: "installed" if k in installed_keys else "unplaced" for k in keys},
    )
    failed_owners = []
    completed_owners = []
    monkeypatch.setattr(
        science,
        "active_material_ledger",
        lambda: SimpleNamespace(fail=failed_owners.append, complete=completed_owners.append),
    )
    submitted = []
    monkeypatch.setattr(
        science,
        "_submit",
        lambda _c, _b, _s, _p, sub_owner, _emit, **_kw: (
            submitted.append(sub_owner) or {"ok": True, "tick": 30, "failed_placements": 0, "recipe_failures": 0}
        ),
    )

    with pytest.raises(WorkStateSignal) as exc:
        science._reconcile(session, item, row, record)

    saved = science._load(session)
    if foreign_side_feed:
        assert exc.value.code == "dedicated_science_occupied"
        assert saved["rows"][item]["packets"] == [pkt0]
        assert failed_owners == ["dedicated_science_iron-gear-wheel_1"]
        assert submitted == []
    else:
        assert exc.value.code == "dedicated_science_construction"
        assert len(saved["rows"][item]["packets"]) == 2
        assert saved["rows"][item]["packets"][1]["ack"] == science.plan_sha256(ext_plan)
        assert submitted == ["dedicated_science_iron-gear-wheel_1"]


@pytest.mark.parametrize("guard", ["acknowledged", "partial_unacked", "returned_without_receipt", "uncertain", "no_journal"])
def test_guarded_packets_never_invalidated_by_foreign_incoming_flow(monkeypatch, tmp_path, graph, guard):
    occupants = []
    session, journal, record, _sources, packet = _circuit_draft(monkeypatch, tmp_path, occupants)
    item = "electronic-circuit"
    row = record["rows"][item]
    plan = packet["plan"]

    iron_feed = next(p["actions"] for p in plan["phases"] if p["name"] == "feed_iron-plate")
    target = next(a for a in iron_feed if a["entity"] == "transport-belt" and a["direction"] == "east")
    tx, ty = map(math.floor, science._position(target))
    occupants.append(Occupant("live_entity", frozenset({(tx, ty - 1)}), name="transport-belt", direction="south"))

    survey_calls = []
    _area_survey(monkeypatch, occupants, calls=survey_calls)
    first_action = next(actions(plan))
    first_key = (first_action["entity"], science._position(first_action))

    if guard == "acknowledged":
        packet["ack"] = science.plan_sha256(plan)
        science._save(session, record)
        monkeypatch.setattr(live_base, "construction_entity_states", lambda _c, _s, _f, keys: dict.fromkeys(keys, "installed"))
        science._reconcile(session, item, row, record)
        assert science._load(session)["rows"][item]["packets"] == [packet]
        assert survey_calls == []
        return

    if guard == "no_journal":
        session.bridge = SimpleNamespace()
        monkeypatch.setattr(live_base, "construction_entity_states", lambda _c, _s, _f, keys: dict.fromkeys(keys, "unplaced"))
        submitted = []
        monkeypatch.setattr(
            science,
            "_submit",
            lambda *_a, **_kw: (
                submitted.append(True) or {"ok": True, "tick": 40, "failed_placements": 0, "recipe_failures": 0}
            ),
        )
        with pytest.raises(WorkStateSignal) as exc:
            science._reconcile(session, item, row, record)
        assert exc.value.code == "dedicated_science_construction"
        assert submitted == [True]
        assert science._load(session)["rows"][item]["packets"][0]["ack"] == science.plan_sha256(plan)
        return

    invocation = journal.begin("ensure_dedicated_science", {"item": item})
    if guard in {"returned_without_receipt", "partial_unacked"}:
        journal.submit(invocation, lambda *_: {}, build_layout_authorization([plan]), plan)
    elif guard == "uncertain":
        with pytest.raises(TimeoutError):
            journal.submit(invocation, lambda *_: (_ for _ in ()).throw(TimeoutError()),
                           build_layout_authorization([plan]), plan)

    monkeypatch.setattr(
        live_base,
        "construction_entity_states",
        lambda _c, _s, _f, keys: {
            k: "installed" if (guard == "partial_unacked" and k == first_key) else "unplaced"
            for k in keys
        },
    )
    monkeypatch.setattr(science, "_submit", lambda *_a, **_kw: pytest.fail("guarded packet must not submit"))

    expected_exc = ReadbackRequired if guard == "uncertain" else WorkStateSignal
    with pytest.raises(expected_exc) as exc:
        science._reconcile(session, item, row, record)
    if guard != "uncertain":
        assert exc.value.code == "dedicated_science_readback_required"
    assert science._load(session)["rows"][item]["packets"] == [packet]


def test_declared_source_splitter_allows_declared_lane_and_rejects_undeclared_lane(monkeypatch, tmp_path):
    # Splitter at (25, -25) & (26, -25) facing south: only (25, -24) is declared in row["sources"].
    splitter = Occupant("live_entity", frozenset({(25, -25), (26, -25)}), name="splitter", direction="south")
    _area_survey(monkeypatch, [splitter])
    sources = {"copper-cable": [25.5, -24.5, "south"]}

    legal_plan = science._plan([
        {"name": "feed_copper-cable", "actions": [science._ghost("transport-belt", (25.5, -23.5), "south")]},
    ])
    legal_row = {"sources": sources, "ports": {}, "packets": [{"count": 1, "plan": legal_plan, "ack": None}]}
    assert science._unexpected_incoming_flow(None, legal_row, 0, legal_plan, set()) is False

    # A drafted belt sitting in front of the splitter's undeclared east lane (26, -24) must be caught.
    bad_plan = science._plan([
        {"name": "feed_copper-cable", "actions": [
            science._ghost("transport-belt", (25.5, -23.5), "south"),
            science._ghost("transport-belt", (26.5, -23.5), "east"),
        ]},
    ])
    bad_row = {"sources": sources, "ports": {}, "packets": [{"count": 1, "plan": bad_plan, "ack": None}]}
    assert science._unexpected_incoming_flow(None, bad_row, 0, bad_plan, set()) is True


def test_incoming_flow_survey_bounds_area_for_wide_l_shaped_route(monkeypatch):
    # 50 tiles east then 50 tiles north would form a ~3000-tile box if surveyed all at once.
    feed_actions = [science._ghost("transport-belt", (x + 0.5, 0.5), "east") for x in range(50)]
    feed_actions.extend(science._ghost("transport-belt", (49.5, -y - 0.5), "north") for y in range(50))
    plan = science._plan([{"name": "feed_iron-plate", "actions": feed_actions}])
    row = {"sources": {"iron-plate": [-0.5, 0.5, "east"]}, "packets": [{"count": 1, "plan": plan, "ack": None}]}

    occupants = [
        Occupant("live_entity", frozenset({(-1, 0)}), name="transport-belt", direction="east"),
        # Place a foreign eastbound belt feeding the very end of the north leg.
        Occupant("live_entity", frozenset({(48, -50)}), name="transport-belt", direction="east"),
    ]
    calls = []
    _area_survey(monkeypatch, occupants, calls=calls)

    assert science._unexpected_incoming_flow(None, row, 0, plan, set()) is True
    assert len(calls) >= 2
    for low, high in calls:
        area = (high[0] - low[0]) * (high[1] - low[1])
        assert area <= science._INCOMING_SURVEY_MAX_AREA
