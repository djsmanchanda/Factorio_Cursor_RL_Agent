# Path: tests/test_dedicated_science_unsubmitted_feedstock_pipes.py | Purpose: Verify dedicated science routes around and rechecks unsubmitted science feedstock pipe routes.
import copy
import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import dedicated_science as science
from orchestrator import live_base, science_feedstocks as feed
from orchestrator.material_reservations import MaterialReservationLedger
from orchestrator.operation_invocations import Invocations, ReadbackRequired
from orchestrator.work_state import WorkStateSignal
from planners.plan_validation import actions, entity_footprint_tiles, validate_build_plan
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
        yield science._graph(catalog, feed.FEEDSTOCKS)
    finally:
        for data, snapshot in zip(dictionaries, snapshots, strict=True):
            data.clear()
            data.update(snapshot)


def _area_survey(monkeypatch, occupants):
    def survey(_client, _surface, low, high, **_kwargs):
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
        lambda _c, _s, low, high, **_kw: {
            tile for o in occupants for tile in o.tiles
            if low[0] <= tile[0] < high[0] and low[1] <= tile[1] < high[1]
        },
    )


def _write_plastic_feedstock_record(
    tmp_path,
    *,
    episode_id="fixture",
    plastic_dispatched=False,
    pipe_tiles=((37, -52), (36, -52), (35, -52), (35, -53), (35, -54), (35, -55)),
    include_extras=False,
):
    """Write a decode-validated science-feedstocks record with a plastic-bar pipe route."""
    bridge = SimpleNamespace(episode_id=episode_id, script_output=tmp_path)
    _, path = feed._identity(bridge, "nauvis", "player")
    data = feed._load(path, episode_id)

    # Dispatched upstream parents for petroleum-gas (basic-oil-processing: crude-oil -> petroleum-gas) and coal.
    refinery_centre = (33.5, -60.5)
    refinery_probe = feed._manifest("petroleum-gas", "", refinery_centre, "east", [])
    oil_port = refinery_probe["ports"]["crude-oil"]
    gas_out = refinery_probe["ports"]["petroleum-gas"]

    # Place pumpjack south/west of refinery crude-oil input so they link cleanly with a short pipe route.
    oil_pump = feed._manifest("crude-oil", "", (oil_port[0] - 5.0, oil_port[1] + 2.0), "east", [])

    def _straight_pipes(start_pt, end_pt):
        sx, sy = feed._tile(start_pt)
        ex, ey = feed._tile(end_pt)
        pts = []
        x, y = sx, sy
        while x != ex:
            x += 1 if ex > x else -1
            if (x, y) != (ex, ey):
                pts.append((x, y))
        while y != ey:
            y += 1 if ey > y else -1
            if (x, y) != (ex, ey):
                pts.append((x, y))
        return [feed._ghost("pipe", feed._centre(t)) for t in pts]

    refinery_pipes = _straight_pipes(oil_pump["endpoint"], oil_port)
    refinery = feed._manifest("petroleum-gas", "", refinery_centre, "east", refinery_pipes)

    # Dispatched coal drill feeding plastic-bar at (38.5, -48.5) east (intake belt at (35.5, -48.5)).
    coal = feed._manifest("coal", "advanced-circuit/plastic-bar", (32.5, -48.5), "east", [])

    # Connect gas_out -> pipe_tiles -> plastic-bar port (37.5, -50.5) [tile (37, -51)].
    plastic_probe = feed._manifest("plastic-bar", "advanced-circuit", (38.5, -48.5), "east", [])
    plastic_port_tile = feed._tile(plastic_probe["ports"]["petroleum-gas"])
    assert plastic_port_tile == (37, -51)

    gx, gy = feed._tile(gas_out)
    tail_x, tail_y = pipe_tiles[-1]
    link_tiles = []
    # Step east past the 5x5 refinery footprint, then south to tail_y, then west to tail_x.
    x, y = gx, gy
    clear_x = max(gx + 4, tail_x, 39)
    while x < clear_x:
        x += 1
        link_tiles.append((x, y))
    while y < tail_y:
        y += 1
        link_tiles.append((x, y))
    while x > tail_x:
        x -= 1
        link_tiles.append((x, y))
    route_tiles = list(dict.fromkeys([*link_tiles, *reversed(pipe_tiles)]))
    plastic_pipes = [feed._ghost("pipe", feed._centre(t)) for t in route_tiles]
    plastic = feed._manifest("plastic-bar", "advanced-circuit", (38.5, -48.5), "east", plastic_pipes)

    for manifest, dispatched in (
        (oil_pump, True),
        (refinery, True),
        (coal, True),
        (plastic, plastic_dispatched),
    ):
        key = feed._key(manifest["item"], manifest["consumer"])
        data["sources"][key] = {
            "manifest": manifest,
            "sha256": feed.plan_sha256(manifest),
            "dispatch_started": dispatched,
        }

    if include_extras:
        # Foundation plate binding (no dispatch_started, no pipes).
        fm = {
            "foundation": True,
            "item": "copper-plate",
            "consumer": "automation-science-pack",
            "endpoint": [29.5, -51.5, "east"],
            "plan": feed._plan([]),
        }
        data["sources"][feed._key("copper-plate", "automation-science-pack")] = {
            "manifest": fm,
            "sha256": feed.plan_sha256(fm),
        }
        # Unsubmitted solid feedstock (no pipes).
        iron_ore = feed._manifest("iron-ore", "iron-gear-wheel/iron-plate", (10.5, -80.5), "east", [])
        data["sources"][feed._key("iron-ore", "iron-gear-wheel/iron-plate")] = {
            "manifest": iron_ore,
            "sha256": feed.plan_sha256(iron_ore),
            "dispatch_started": False,
        }

    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(data).encode()
    # Must satisfy strict certificate decoding without relaxing any validation.
    feed.decode_feedstock_record(raw, episode_id)
    path.write_bytes(raw)
    return path, data, plastic, set(route_tiles) | {plastic_port_tile}


def _automation_session(monkeypatch, tmp_path, occupants, *, journal=None):
    journal = Invocations(tmp_path, "fixture") if journal is None else journal
    bridge = SimpleNamespace(
        episode_id="fixture",
        script_output=tmp_path,
        operation_invocations=journal,
    )
    session = SimpleNamespace(
        script_output=tmp_path,
        episode_id="fixture",
        client=None,
        emit=lambda _: None,
        bridge=bridge,
    )
    _area_survey(monkeypatch, occupants)
    # Row origin near (48, -52) so feed_copper-plate travels straight east along y=-51.5 (tile y=-52)
    # from source (29.5, -51.5, east) across (35..37, -52) into the row intake at (48.5, -51.5).
    # _row_layout places north feed at (origin_x + 0.5, origin_y + 0.5) east; left = origin_x - 3.
    # For origin = (48, -52): site = (48 + left_offset, -52 - 3) -> let's compute exact site for _build_packet.
    template, _, _ = science._row_layout("automation-science-pack", (0, 0), 0, 1, set())
    left = min(x for x, _ in science._footprint(template)) - 3
    target_site = (48 + left, -51 - 3)
    monkeypatch.setattr(
        live_base,
        "find_clear_areas",
        lambda _c, _s, anchors, *a, **kw: {anchors[0]: target_site},
    )
    sources = {
        "copper-plate": [29.5, -51.5, "east"],
        "iron-gear-wheel": [48.5, -56.5, "south"],
    }
    occupants.extend([
        Occupant("live_entity", frozenset({(29, -52)}), name="transport-belt", direction="east"),
        Occupant("live_entity", frozenset({(48, -57)}), name="transport-belt", direction="south"),
    ])
    return session, journal, sources


def test_owned_unsubmitted_feedstock_pipe_tiles_scopes_only_unsubmitted_pipes(tmp_path):
    path, data, plastic, expected_pipes = _write_plastic_feedstock_record(
        tmp_path, plastic_dispatched=False, include_extras=True,
    )
    bridge = SimpleNamespace(episode_id="fixture", script_output=tmp_path)

    reserved = feed.owned_unsubmitted_feedstock_pipe_tiles(bridge, "nauvis", "player")
    assert reserved == expected_pipes
    assert {(35, -52), (36, -52), (37, -52), (37, -51)} <= reserved

    # Parent fluid endpoints, dispatched pipes, solid feeds, and non-pipe machine tiles are excluded.
    gas_endpoint = feed._tile(data["sources"][feed._key("petroleum-gas", "")]["manifest"]["endpoint"])
    coal_endpoint = feed._tile(data["sources"][feed._key("coal", "advanced-circuit/plastic-bar")]["manifest"]["endpoint"])
    assert gas_endpoint not in reserved
    assert coal_endpoint not in reserved
    assert (38, -49) not in reserved  # plastic-bar chemical-plant centre tile
    assert (10, -81) not in reserved  # unsubmitted solid iron-ore drill

    # Wrong scope or missing bridge identity returns empty set.
    assert feed.owned_unsubmitted_feedstock_pipe_tiles(None, "nauvis", "player") == set()
    assert feed.owned_unsubmitted_feedstock_pipe_tiles(bridge, "other", "player") == set()
    assert feed.owned_unsubmitted_feedstock_pipe_tiles(SimpleNamespace(), "nauvis", "player") == set()

    # Once plastic-bar is dispatched, live/ghost occupancy owns it and unsubmitted pipe tiles become empty.
    data["sources"][feed._key("plastic-bar", "advanced-circuit")]["dispatch_started"] = True
    path.write_bytes(json.dumps(data).encode())
    assert feed.owned_unsubmitted_feedstock_pipe_tiles(bridge, "nauvis", "player") == set()


def test_wave4_automation_belt_tunnels_under_committed_unsubmitted_plastic_gas_pipes(monkeypatch, tmp_path, graph):
    _, _, plastic, pipe_tiles = _write_plastic_feedstock_record(tmp_path, plastic_dispatched=False)
    occupants = []
    session, _journal, sources = _automation_session(monkeypatch, tmp_path, occupants)
    record = {"version": 2, "episode_id": "fixture", "rows": {}}

    packet = science._build_packet(session, "automation-science-pack", None, sources, set(), 1, record)
    plan = packet["plan"]
    validate_build_plan(plan)

    plan_tiles = science._footprint(plan)
    assert plan_tiles.isdisjoint(pipe_tiles)

    copper_feed = next(p["actions"] for p in plan["phases"] if p["name"] == "feed_copper-plate")
    undergrounds = [a for a in copper_feed if a["entity"] == "underground-belt"]
    assert len(undergrounds) >= 2
    assert any(
        a["underground_type"] == "input" and a["direction"] == "east" and math.floor(a["position"]["x"]) == 34
        and math.floor(a["position"]["y"]) == -52
        for a in undergrounds
    )
    assert any(
        a["underground_type"] == "output" and a["direction"] == "east" and 38 <= math.floor(a["position"]["x"]) <= 39
        and math.floor(a["position"]["y"]) == -52
        for a in undergrounds
    )

    # Reconciling the replanned packet submits cleanly.
    monkeypatch.setattr(live_base, "construction_entity_states", lambda _c, _s, _f, keys: dict.fromkeys(keys, "unplaced"))
    submitted = []
    monkeypatch.setattr(
        science,
        "_submit",
        lambda _c, _b, _s, _p, owner, _emit, **_kw: (
            submitted.append(owner) or {"ok": True, "tick": 100, "failed_placements": 0, "recipe_failures": 0}
        ),
    )
    with pytest.raises(WorkStateSignal) as exc:
        science._reconcile(session, "automation-science-pack", record["rows"]["automation-science-pack"], record)
    assert exc.value.code == "dedicated_science_construction"
    assert submitted == ["dedicated_science_automation-science-pack_0"]

    # After the belt (with underground tunnel endpoints at x=34 and x=38) is built, the unsubmitted plastic-bar
    # draft remains placeable on Nauvis — no deadlock between dedicated science and feedstock coverage.
    built_belt_tiles = science._footprint(plan)
    monkeypatch.setattr(
        feed,
        "_placeable",
        lambda _c, acts: all(entity_footprint_tiles(a).isdisjoint(built_belt_tiles) for a in acts),
    )
    assert feed._fresh_source_site(None, session.bridge, feed._site_placements(plastic)) is True


def test_older_unsubmitted_belt_packet_rechecked_released_and_replanned_under_later_pipe_draft(
    monkeypatch, tmp_path, graph,
):
    occupants = []
    session, _journal, sources = _automation_session(monkeypatch, tmp_path, occupants)
    item = "automation-science-pack"
    owner = "dedicated_science_automation-science-pack_0"
    record = {"version": 2, "episode_id": "fixture", "rows": {}}

    # 1. Draft automation-science-pack BEFORE plastic-bar commits its pipe route: surface belts cross (35..37, -52).
    old_packet = science._build_packet(session, item, None, sources, set(), 1, record)
    assert {(35, -52), (36, -52), (37, -52)} <= science._footprint(old_packet["plan"])

    # 2. Plastic-bar later commits its unsubmitted pipe route across (35..37, -52).
    _, _, _, pipe_tiles = _write_plastic_feedstock_record(tmp_path, plastic_dispatched=False)

    # 3. Rechecking the older unsubmitted belt packet releases the draft and bill instead of submitting over pipes.
    ledger = MaterialReservationLedger(tmp_path / "ledger", episode_id="fixture", surface="nauvis", force="player")
    ledger.declare(owner, {"transport-belt": 20}, {"transport-belt": 20})
    monkeypatch.setattr(science, "active_material_ledger", lambda: ledger)
    monkeypatch.setattr(live_base, "construction_entity_states", lambda _c, _s, _f, keys: dict.fromkeys(keys, "unplaced"))
    monkeypatch.setattr(science, "_submit", lambda *_a, **_kw: pytest.fail("stale belt draft must not cross unsubmitted pipes"))

    with pytest.raises(WorkStateSignal) as exc:
        science._reconcile(session, item, record["rows"][item], record)

    assert exc.value.code == "dedicated_science_occupied"
    saved = science._load(session)
    assert saved["rows"] == {}
    assert ledger.projects[owner].state == "failed"
    assert ledger.projects[owner].reserved == {}

    # 4. Next planning pass routes under the committed unsubmitted pipe tiles using underground belts and submits.
    replacement = science._build_packet(session, item, None, sources, set(), 1, saved)
    validate_build_plan(replacement["plan"])
    assert science._footprint(replacement["plan"]).isdisjoint(pipe_tiles)
    copper_feed = next(p["actions"] for p in replacement["plan"]["phases"] if p["name"] == "feed_copper-plate")
    assert any(a["entity"] == "underground-belt" for a in copper_feed)

    submitted = []
    monkeypatch.setattr(
        science,
        "_submit",
        lambda _c, _b, _s, _p, sub_owner, _emit, **_kw: (
            submitted.append(sub_owner) or {"ok": True, "tick": 120, "failed_placements": 0, "recipe_failures": 0}
        ),
    )
    with pytest.raises(WorkStateSignal) as exc:
        science._reconcile(session, item, saved["rows"][item], saved)
    assert exc.value.code == "dedicated_science_construction"
    assert submitted == [owner]


@pytest.mark.parametrize(
    "guard",
    [
        "acknowledged",
        "partial_unacked",
        "returned_without_receipt",
        "uncertain",
        "no_journal_unplaced",
        "no_journal_part_built",
    ],
)
def test_guarded_packets_never_released_on_unsubmitted_pipe_overlap(monkeypatch, tmp_path, graph, guard):
    occupants = []
    session, journal, sources = _automation_session(monkeypatch, tmp_path, occupants)
    item = "automation-science-pack"
    owner = "dedicated_science_automation-science-pack_0"
    record = {"version": 2, "episode_id": "fixture", "rows": {}}
    packet = science._build_packet(session, item, None, sources, set(), 1, record)
    row = record["rows"][item]
    plan = packet["plan"]
    assert {(35, -52), (36, -52), (37, -52)} <= science._footprint(plan)

    # Commit an overlapping unsubmitted plastic-bar pipe draft after the belt packet exists.
    _write_plastic_feedstock_record(tmp_path, plastic_dispatched=False)

    ledger = MaterialReservationLedger(tmp_path / "ledger", episode_id="fixture", surface="nauvis", force="player")
    ledger.declare(owner, {"transport-belt": 20}, {"transport-belt": 20})
    monkeypatch.setattr(science, "active_material_ledger", lambda: ledger)
    first_action = next(actions(plan))
    first_key = (first_action["entity"], science._position(first_action))

    if guard == "acknowledged":
        packet["ack"] = science.plan_sha256(plan)
        science._save(session, record)
        monkeypatch.setattr(live_base, "construction_entity_states", lambda _c, _s, _f, keys: dict.fromkeys(keys, "installed"))
        science._reconcile(session, item, row, record)
        assert science._load(session)["rows"][item]["packets"] == [packet]
        return

    if guard.startswith("no_journal"):
        session.bridge = SimpleNamespace(episode_id="fixture", script_output=tmp_path)
        monkeypatch.setattr(
            live_base,
            "construction_entity_states",
            lambda _c, _s, _f, keys: {
                k: "installed" if (guard == "no_journal_part_built" and k == first_key) else "unplaced"
                for k in keys
            },
        )
        monkeypatch.setattr(science, "_submit", lambda *_a, **_kw: pytest.fail("no-journal overlapping draft must not submit"))
        with pytest.raises(WorkStateSignal) as exc:
            science._reconcile(session, item, row, record)
        assert exc.value.code == "dedicated_science_readback_required"
        assert science._load(session)["rows"][item]["packets"] == [packet]
        assert ledger.projects[owner].reserved == {"transport-belt": 20}
        return

    invocation = journal.begin("ensure_dedicated_science", {"item": item})
    if guard in {"returned_without_receipt", "partial_unacked"}:
        journal.submit(invocation, lambda *_: {}, build_layout_authorization([plan]), plan)
    elif guard == "uncertain":
        with pytest.raises(TimeoutError):
            journal.submit(
                invocation,
                lambda *_: (_ for _ in ()).throw(TimeoutError()),
                build_layout_authorization([plan]),
                plan,
            )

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
    assert ledger.projects[owner].reserved == {"transport-belt": 20}


def test_unsubmitted_extension_packet_releases_only_tail_and_preserves_acknowledged_row(monkeypatch, tmp_path, graph):
    item = "iron-gear-wheel"
    origin = (32, -52)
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
    bridge = SimpleNamespace(episode_id="fixture", script_output=tmp_path, operation_invocations=journal)
    session = SimpleNamespace(script_output=tmp_path, episode_id="fixture", client=None, emit=lambda _: None, bridge=bridge)
    science._save(session, record)

    # Commit unsubmitted plastic-bar pipe tiles overlapping ext_plan (x=35..37, y=-52) while disjoint from plan0.
    _, _, _, pipe_tiles = _write_plastic_feedstock_record(tmp_path, plastic_dispatched=False)
    assert science._footprint(ext_plan) & pipe_tiles
    assert science._footprint(plan0).isdisjoint(pipe_tiles)

    _area_survey(monkeypatch, [])
    installed_keys = {(a["entity"], science._position(a)) for a in actions(plan0)}
    monkeypatch.setattr(
        live_base,
        "construction_entity_states",
        lambda _c, _s, _f, keys: {k: "installed" if k in installed_keys else "unplaced" for k in keys},
    )
    failed, completed = [], []
    monkeypatch.setattr(
        science,
        "active_material_ledger",
        lambda: SimpleNamespace(fail=failed.append, complete=completed.append),
    )
    monkeypatch.setattr(science, "_submit", lambda *_a, **_kw: pytest.fail("overlapping extension draft must not submit"))

    with pytest.raises(WorkStateSignal) as exc:
        science._reconcile(session, item, row, record)

    assert exc.value.code == "dedicated_science_occupied"
    assert science._load(session)["rows"][item]["packets"] == [pkt0]
    assert failed == ["dedicated_science_iron-gear-wheel_1"]
    assert completed == ["dedicated_science_iron-gear-wheel_0"]


def test_wide_horizontal_unsubmitted_pipe_forces_detour_without_collision(monkeypatch, tmp_path, graph):
    # Six consecutive horizontal pipe tiles along y=-52 exceed yellow underground belt reach (5).
    wide_pipes = ((37, -52), (36, -52), (35, -52), (34, -52), (33, -52), (32, -52), (32, -53), (32, -54), (32, -55))
    _, _, _, pipe_tiles = _write_plastic_feedstock_record(
        tmp_path, plastic_dispatched=False, pipe_tiles=wide_pipes,
    )
    occupants = []
    session, _journal, sources = _automation_session(monkeypatch, tmp_path, occupants)
    record = {"version": 2, "episode_id": "fixture", "rows": {}}

    packet = science._build_packet(session, "automation-science-pack", None, sources, set(), 1, record)
    validate_build_plan(packet["plan"])
    assert science._footprint(packet["plan"]).isdisjoint(pipe_tiles)


def test_supplemental_input_feed_avoids_and_rechecks_unsubmitted_feedstock_pipes(monkeypatch, tmp_path, graph):
    item = "automation-science-pack"
    origin = (48, -51)
    plan0, ports0, feeds0 = science._row_layout(item, origin, 0, 1, set())
    for part, (pos, heading) in feeds0.items():
        plan0["phases"].append({"name": "feed_" + part, "actions": [science._ghost("transport-belt", pos, heading)]})
    # Declare sources one tile upstream of each feed inlet, and join the copper-plate row belt at its owned inlet.
    sources = {}
    for part, (pos, heading) in feeds0.items():
        dx, dy = science.DIRECTION_VECTORS[heading]
        sources[part] = [pos[0] - dx, pos[1] - dy, heading]
    pkt0 = {"count": 1, "plan": plan0, "ack": science.plan_sha256(plan0)}
    row = {"origin": list(origin), "sources": sources, "ports": ports0, "packets": [pkt0]}
    record = {"version": 2, "episode_id": "fixture", "rows": {item: row}}

    journal = Invocations(tmp_path, "fixture")
    bridge = SimpleNamespace(episode_id="fixture", script_output=tmp_path, operation_invocations=journal)
    session = SimpleNamespace(script_output=tmp_path, episode_id="fixture", client=None, emit=lambda _: None, bridge=bridge)
    science._save(session, record)

    # Supplemental copper-plate belt at (29.5, -51.5, east) joining copper-plate's owned feed belt at (47.5, -51.5, south).
    copper_inlet, copper_heading = feeds0["copper-plate"]
    assert copper_inlet == (47.5, -51.5) and copper_heading == "south"
    source_id = [29.5, -51.5, "east", 101]
    intake_id = [copper_inlet[0], copper_inlet[1], copper_heading, 102]
    occupants = [
        Occupant("live_entity", frozenset({(29, -52)}), name="transport-belt", direction="east"),
        *[
            Occupant("live_entity", entity_footprint_tiles(a), name=a["entity"], direction=a.get("direction"))
            for a in actions(plan0)
        ],
    ]
    _area_survey(monkeypatch, occupants)
    monkeypatch.setattr(science, "_observe", lambda *_a, **_kw: {"reason": "verified"})
    monkeypatch.setattr(science, "_observe_targets", lambda *_a, **_kw: {"reason": "verified"})

    # 1. Draft supplemental feed BEFORE unsubmitted pipe exists; abort inside _submit so ack remains None.
    monkeypatch.setattr(
        science,
        "_submit",
        lambda *_a, **_kw: (_ for _ in ()).throw(
            WorkStateSignal("waiting", code="material_wait", state="supply_wait", classification="intended_difficulty")
        ),
    )
    with pytest.raises(WorkStateSignal) as first:
        science.advance_science_input_feed(
            session, item=item, ingredient="copper-plate", source=source_id, intake=intake_id, approach="east",
        )
    assert first.value.code == "material_wait"
    saved = science._load(session)
    old_feed = saved["rows"][item]["supplemental_input"]
    assert old_feed["ack"] is None
    assert {(35, -52), (36, -52), (37, -52)} <= science._footprint(old_feed["plan"])

    # 2. Commit unsubmitted plastic-bar pipe route across (35..37, -52).
    _, _, _, pipe_tiles = _write_plastic_feedstock_record(tmp_path, plastic_dispatched=False)

    # 3. Retrying the older unsubmitted supplemental feed detects route conflict instead of submitting over pipes.
    monkeypatch.setattr(science, "_submit", lambda *_a, **_kw: pytest.fail("stale supplemental feed must not submit over pipes"))
    with pytest.raises(WorkStateSignal) as conflict:
        science.advance_science_input_feed(
            session, item=item, ingredient="copper-plate", source=source_id, intake=intake_id, approach="east",
        )
    assert conflict.value.code == "dedicated_science_input_route_changed"

    # 4. A fresh supplemental feed planned while the pipe draft exists tunnels under (35..37, -52) and submits.
    del saved["rows"][item]["supplemental_input"]
    science._save(session, saved)
    submitted = []
    monkeypatch.setattr(
        science,
        "_submit",
        lambda _c, _b, _s, sub_plan, owner, _emit, **_kw: (
            submitted.append(sub_plan) or {"ok": True, "tick": 140, "failed_placements": 0, "recipe_failures": 0}
        ),
    )
    result = science.advance_science_input_feed(
        session, item=item, ingredient="copper-plate", source=source_id, intake=intake_id, approach="east",
    )
    assert result["ok"] is True
    assert len(submitted) == 1
    validate_build_plan(submitted[0])
    assert science._footprint(submitted[0]).isdisjoint(pipe_tiles)
    assert any(a["entity"] == "underground-belt" for a in actions(submitted[0]))


def test_row_siting_and_output_branch_avoid_unsubmitted_feedstock_pipes(monkeypatch, tmp_path, graph):
    _, _, _, pipe_tiles = _write_plastic_feedstock_record(tmp_path, plastic_dispatched=False)
    occupants = []
    session, _journal, sources = _automation_session(monkeypatch, tmp_path, occupants)

    # First candidate origin places the row body directly across (35..37, -52); second candidate is clear.
    template, _, _ = science._row_layout("automation-science-pack", (0, 0), 0, 1, set())
    left = min(x for x, _ in science._footprint(template)) - 3
    blocked_origin = (35, -52)
    clear_origin = (48, -51)
    assert science._footprint(science._row_layout("automation-science-pack", blocked_origin, 0, 1, set())[0]) & pipe_tiles
    monkeypatch.setattr(
        live_base,
        "find_clear_areas",
        lambda _c, _s, anchors, *a, **kw: {
            anchors[0]: (blocked_origin[0] + left, blocked_origin[1] - 3),
            anchors[1]: (clear_origin[0] + left, clear_origin[1] - 3),
        },
    )
    record = {"version": 2, "episode_id": "fixture", "rows": {}}
    packet = science._build_packet(session, "automation-science-pack", None, sources, set(), 1, record)
    assert record["rows"]["automation-science-pack"]["origin"] == list(clear_origin)
    assert science._footprint(packet["plan"]).isdisjoint(pipe_tiles)

    # An unsubmitted output branch whose footprint/apron overlaps an unsubmitted pipe waits before retiring the trunk.
    # _branch_geometry((42, -58), 0) places a splitter/belt apron intersecting (35, -52).
    branch_origin = (42, -58)
    _, _, branch_plan, branch_apron = science._branch_geometry(branch_origin, 0)
    assert (science._footprint(branch_plan) | branch_apron) & pipe_tiles
    branch_row = {"origin": list(branch_origin), "ports": {"base": [30.5, -51.5, "west"]}, "tap_count": 1, "branches": {}}
    branch = {"slot": 0, "unit": 500, "ack": None}
    monkeypatch.setattr(live_base, "construction_entity_states", lambda _c, _s, _f, keys: dict.fromkeys(keys, "unplaced"))
    monkeypatch.setattr(science, "_tap_health", lambda *_a: pytest.fail("branch must wait before probing/retiring trunk"))
    with pytest.raises(WorkStateSignal) as wait:
        science._reconcile_branch(session, "iron-gear-wheel", branch_row, {"version": 2, "episode_id": "fixture", "rows": {}}, "c2", branch)
    assert wait.value.code == "dedicated_science_site_wait"


def test_unsubmitted_source_tiles_cover_full_draft_footprint_and_release_on_dispatch(tmp_path):
    path, data, plastic, pipe_tiles = _write_plastic_feedstock_record(
        tmp_path, plastic_dispatched=False, include_extras=True,
    )
    bridge = SimpleNamespace(episode_id="fixture", script_output=tmp_path)
    reserved = feed.owned_unsubmitted_feedstock_source_tiles(bridge, "nauvis", "player")

    plant_and_inserters = {
        tile for phase in plastic["plan"]["phases"] for a in phase["actions"] if a["entity"] != "pipe"
        for tile in entity_footprint_tiles(a)
    }
    apron = {feed._tile(p) for p in feed._outlet_apron(plastic)}
    assert (38, -49) in plant_and_inserters and apron
    assert pipe_tiles | plant_and_inserters | apron <= reserved
    assert (10, -81) in reserved  # unsubmitted solid drafts are protected too
    gas_endpoint = feed._tile(data["sources"][feed._key("petroleum-gas", "")]["manifest"]["endpoint"])
    assert gas_endpoint not in reserved  # dispatched parents are owned by live occupancy
    # Legacy pipe-only helper keeps its narrower contract.
    assert feed.owned_unsubmitted_feedstock_pipe_tiles(bridge, "nauvis", "player") == pipe_tiles
    assert feed.owned_unsubmitted_feedstock_source_tiles(bridge, "other", "player") == set()

    for key in (feed._key("plastic-bar", "advanced-circuit"), feed._key("iron-ore", "iron-gear-wheel/iron-plate")):
        data["sources"][key]["dispatch_started"] = True
    path.write_bytes(json.dumps(data).encode())
    assert feed.owned_unsubmitted_feedstock_source_tiles(bridge, "nauvis", "player") == set()


def test_row_siting_skips_origin_overlapping_unsubmitted_plant_or_apron_not_pipes(monkeypatch, tmp_path, graph):
    _, _, plastic, pipe_tiles = _write_plastic_feedstock_record(tmp_path, plastic_dispatched=False)
    bridge = SimpleNamespace(episode_id="fixture", script_output=tmp_path)
    nonpipe = feed.owned_unsubmitted_feedstock_source_tiles(bridge, "nauvis", "player") - pipe_tiles
    occupants = []
    session, _journal, sources = _automation_session(monkeypatch, tmp_path, occupants)

    def row_tiles(origin):
        return science._footprint(science._row_layout("automation-science-pack", origin, 0, 1, set())[0])

    # Find an origin whose row hits only the unsubmitted plant/inserters/apron (the Wave 11 failure shape).
    blocked_origin = next(
        (x, y) for y in range(-56, -40) for x in range(28, 48)
        if row_tiles((x, y)) & nonpipe and row_tiles((x, y)).isdisjoint(pipe_tiles)
    )
    clear_origin = (48, -51)
    template, _, _ = science._row_layout("automation-science-pack", (0, 0), 0, 1, set())
    left = min(x for x, _ in science._footprint(template)) - 3
    monkeypatch.setattr(
        live_base,
        "find_clear_areas",
        lambda _c, _s, anchors, *a, **kw: {
            anchors[0]: (blocked_origin[0] + left, blocked_origin[1] - 3),
            anchors[1]: (clear_origin[0] + left, clear_origin[1] - 3),
        },
    )
    record = {"version": 2, "episode_id": "fixture", "rows": {}}
    packet = science._build_packet(session, "automation-science-pack", None, sources, set(), 1, record)
    assert record["rows"]["automation-science-pack"]["origin"] == list(clear_origin)
    assert science._footprint(packet["plan"]).isdisjoint(nonpipe | pipe_tiles)
