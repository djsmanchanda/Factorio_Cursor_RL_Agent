# Path: tests/test_dedicated_row_discharge.py | Purpose: Fresh dedicated science sites must not discharge into another saved row's belt.
import copy
import math

import pytest

from orchestrator import dedicated_science as science
from planners.plan_validation import actions, entity_footprint_tiles
from tests.test_dedicated_science_draft_incoming_flow import _circuit_draft, graph  # noqa: F401

pytestmark = pytest.mark.deterministic


def _belt(x, y, direction, entity="transport-belt", underground_type=None):
    action = science._ghost(entity, (x, y), direction)
    if underground_type:
        action["underground_type"] = underground_type
    return action


def _saved_row(belts, sources=None):
    """A saved row whose only hardware is the given row-phase belts (W13 iron-stick shape)."""
    origin = [math.floor(belts[0]["position"]["x"]), math.floor(belts[0]["position"]["y"])]
    plan = {"surface": "nauvis", "force": "player", "phases": [{"name": "row", "actions": belts}]}
    return {"origin": origin, "sources": sources or {}, "ports": {}, "tap_count": 0, "branches": {},
            "packets": [{"count": 1, "plan": plan, "ack": None}]}


def _draft(*belts):
    return {"surface": "nauvis", "force": "player", "phases": [{"name": "row", "actions": list(belts)}]}


def test_w13_pipe_input_tip_into_protected_iron_stick_belt_is_foreign():
    # W13 C0-control-s206154: pipe row eastbound input at [-3.5,-48.5] pushed into iron-stick [-2.5,-48.5].
    record = {"rows": {"iron-stick": _saved_row([_belt(-2.5, -48.5, "east"), _belt(-1.5, -48.5, "east")])}}
    plan = _draft(_belt(-4.5, -48.5, "east"), _belt(-3.5, -48.5, "east"))

    assert not set(entity_footprint_tiles(plan["phases"][0]["actions"][1])) & {(-3, -49), (-2, -49)}
    assert science._foreign_row_discharge(plan, record, "pipe") == ("iron-stick", (-3, -49))


@pytest.mark.parametrize("neighbor", [
    _belt(-3.5, -48.5, "south"),  # parallel pass-by, discharges away from the row belt
    _belt(-1.5, -49.5, "north"),  # adjacent tile, discharges away
    _belt(-0.5, -48.5, "west"),  # head-on into the eastbound row tip does not connect
    _belt(-3.5, -48.5, "east", "underground-belt", "input"),  # entrance has no surface discharge
])
def test_non_connecting_neighbors_are_not_foreign(neighbor):
    record = {"rows": {"iron-stick": _saved_row([_belt(-2.5, -48.5, "east"), _belt(-1.5, -48.5, "east")])}}

    assert science._foreign_row_discharge(_draft(neighbor), record, "pipe") is None


def test_declared_feed_and_same_row_continuation_stay_legal():
    belts = [_belt(-2.5, -48.5, "east"), _belt(-1.5, -48.5, "east")]
    plan = _draft(_belt(-3.5, -48.5, "east"))
    # The saved row declares this outlet as its iron-plate source.
    declared = {"rows": {"iron-stick": _saved_row(copy.deepcopy(belts), {"iron-plate": [-3.5, -48.5, "east"]})}}
    assert science._foreign_row_discharge(plan, declared, "pipe") is None
    # A bridge or continuation of the same row may feed its own earlier belt.
    own = {"rows": {"iron-stick": _saved_row(copy.deepcopy(belts))}}
    assert science._foreign_row_discharge(plan, own, "iron-stick") is None


def test_build_packet_skips_site_feeding_another_row_and_takes_alternate(monkeypatch, tmp_path, graph):  # noqa: F811
    for sub in ("a", "b"):
        (tmp_path / sub).mkdir()
    _session, _journal, first_record, sources, first = _circuit_draft(monkeypatch, tmp_path / "a", [])
    first_origin = first_record["rows"]["electronic-circuit"]["origin"]
    planned = list(actions(first["plan"]))
    occupied = {tile for a in planned for tile in entity_footprint_tiles(a)}
    clear = science._footprint(first["plan"]) | occupied
    # A terminal discharge of the first site's own hardware that lands outside every planned tile.
    target = next((tile, heading) for tile, heading in science._surface_discharges(planned) if tile not in clear)
    (tx, ty), heading = target
    saved = _saved_row([_belt(tx + 0.5, ty + 0.5, heading)])

    session, *_ = _circuit_draft(monkeypatch, tmp_path / "b", [])
    record = {"version": 2, "episode_id": "fixture", "rows": {"fixture-row": saved}}
    packet = science._build_packet(
        session, "electronic-circuit", None, sources, {"logistic-science-pack"}, 1, record
    )

    chosen = record["rows"]["electronic-circuit"]["origin"]
    assert chosen != first_origin
    assert science._foreign_row_discharge(packet["plan"], record, "electronic-circuit") is None
    assert set(record["rows"]) == {"fixture-row", "electronic-circuit"}
