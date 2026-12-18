# Path: tests/test_steel_port_uncommitted_release.py | Purpose: Guard ops_steel_port_uncommitted_release: an uncommitted steel promotion's trunk port stops starving science, and steel reuse re-admits in full.
from __future__ import annotations

from types import SimpleNamespace

import json

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import dedicated_science, material_reservations, science_feedstocks
from orchestrator import foundation_plate_trunks as trunks
from orchestrator.material_reservations import MaterialReservationLedger
from orchestrator.session_config import OperationSessionConfig, use_session_config
from orchestrator.work_state import WorkStateSignal

pytestmark = pytest.mark.deterministic

SCOPE = ("nauvis", "player")
W8 = dict(trunk_science_draw=True, propagated_science_demand=True, steel_trunk_tail_feed=True,
          steel_trunk_surplus_rate=True)


class _Reached(Exception):
    """Raised at the spine: the request passed (or skipped) admission."""


@pytest.fixture
def w8(tmp_path, monkeypatch):
    """C0-w8_frontier-s206152 #628-726: standing 7.8, mall 130/60, booked 5.275 incl. steel 3.75; EC asks 1.0."""
    episode = "laya-C0-w8_frontier-s206152"
    bridge = SimpleNamespace(script_output=tmp_path / "script-output", episode_id=episode)
    ledger = MaterialReservationLedger(bridge.script_output, episode_id=episode, surface=SCOPE[0], force=SCOPE[1])
    ledger.path.parent.mkdir(parents=True)
    ledger.path.with_suffix(".steel-seed.json").write_text(json.dumps(
        dict(surface="nauvis", force="player", phases=[{"name": "compact_steel_seed"}])))
    science_path = dedicated_science._path(bridge)
    science_path.parent.mkdir(parents=True)
    science_path.write_text(json.dumps(dict(version=2, episode_id=episode, rows={})))
    _, feed_path = science_feedstocks._identity(bridge, *SCOPE)
    feed_path.parent.mkdir(parents=True)
    feed_path.write_text(json.dumps(dict(version=1, episode_id=episode, surface="nauvis", force="player", sources={})))
    monkeypatch.setattr(material_reservations, "_ACTIVE_LEDGER", ledger)
    row = {"belt_type": "transport-belt",
           "consumer_ports": {"iron-gear-wheel": {"port": [1, 2, "south"], "rate": 1.525},
                              "steel-plate": {"port": [4, 2, "south"], "rate": 3.75}}}
    monkeypatch.setattr(trunks, "capacity_observations", lambda *_: {"iron-plate": {"plate_per_second": 7.8}})
    monkeypatch.setattr(trunks.live_base, "logistic_request_total", lambda *_: 130)
    # _endpoint up to its spine; the row is the stored trunk record.
    monkeypatch.setattr(trunks, "_load", lambda *_: {"iron-plate": row})
    monkeypatch.setattr(trunks, "_district", lambda *_: None)
    monkeypatch.setattr(trunks, "_discover_imported", lambda *_: SimpleNamespace(recipe="iron-plate"))
    monkeypatch.setattr(trunks, "output_belts", lambda *_: ((0, 0), "transport-belt"))
    monkeypatch.setattr(trunks, "_verify_row", lambda *_: None)

    def spine(*_a):
        raise _Reached

    monkeypatch.setattr(trunks, "_spine", spine)
    return SimpleNamespace(bridge=bridge, ledger=ledger, row=row)


def _admit_ec(w, **flags):
    with use_session_config(OperationSessionConfig(**{**W8, **flags})):
        trunks._require_capacity(None, *SCOPE, None, w.row, "transport-belt", "iron-plate", "electronic-circuit",
                                 1.0, bridge=w.bridge)


def _steel_reuse(w, **flags):
    lines = []
    with use_session_config(OperationSessionConfig(**{**W8, **flags})):
        return ab._steel_iron_trunk_port(object(), w.bridge, *SCOPE, lines.append), lines


def test_w8_numbers_refuse_ec_without_the_lever(w8):
    with pytest.raises(WorkStateSignal) as refused:
        _admit_ec(w8)
    d = refused.value.details
    assert (d["reason"], d["standing_rate"]) == ("foundation_plate_capacity", 7.8)
    assert d["baseline_rate"] == pytest.approx(2.16667, abs=1e-5)
    assert d["reserved_rate"] == pytest.approx(5.275) and d["shortfall_rate"] == pytest.approx(0.641667, abs=1e-5)
    assert "uncommitted_steel_rate" not in d


def test_uncommitted_steel_draw_no_longer_starves_ec_and_bookings_stay(w8):
    before = {k: dict(p) for k, p in w8.row["consumer_ports"].items()}
    _admit_ec(w8, steel_port_uncommitted_release=True)  # 1.525 + 2.16667 + 1.0 <= 7.8
    assert w8.row["consumer_ports"] == before


@pytest.mark.parametrize("case", ["district_recorded", "no_seed", "science_steel_row", "feedstock_steel_claim",
                                  "corrupt_science_record", "no_ledger", "other_episode_ledger",
                                  "missing_feedstock", "constructing", "corrupt_seed", "other_surface"])
def test_committed_ambiguous_or_live_steel_demand_still_counts(w8, monkeypatch, case):
    sidecar = w8.ledger.path.with_suffix
    if case == "district_recorded":
        sidecar(".steel-district.json").write_text("{}")
    elif case == "no_seed":
        sidecar(".steel-seed.json").unlink()
    elif case == "corrupt_seed":
        sidecar(".steel-seed.json").write_text("{")
    elif case == "other_surface":
        w8.ledger.surface = "another"
    elif case == "constructing":
        w8.ledger.projects["steel_district"] = SimpleNamespace(state="constructing")
    elif case == "missing_feedstock":
        science_feedstocks._identity(w8.bridge, *SCOPE)[1].unlink()
    elif case == "science_steel_row":
        monkeypatch.setattr(dedicated_science, "decode_science_record",
                            lambda *_: {"rows": {"steel-plate": {}}})
    elif case == "feedstock_steel_claim":
        monkeypatch.setattr(science_feedstocks, "decode_feedstock_record",
                            lambda _p, _e: {"sources": {'["iron-plate", "steel-plate"]': {}}})
    elif case == "corrupt_science_record":
        path = dedicated_science._path(w8.bridge)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"version": 2, "episode_id": "elsewhere", "rows": {}}')
    elif case == "no_ledger":
        monkeypatch.setattr(material_reservations, "_ACTIVE_LEDGER", None)
    else:
        monkeypatch.setattr(material_reservations, "_ACTIVE_LEDGER", MaterialReservationLedger(
            w8.bridge.script_output, episode_id="laya-other", surface=SCOPE[0], force=SCOPE[1]))
    with pytest.raises(WorkStateSignal) as refused:
        _admit_ec(w8, steel_port_uncommitted_release=True)
    assert refused.value.details["reserved_rate"] == pytest.approx(5.275)


def test_steel_reuse_at_the_same_stored_rate_re_admits_in_full_then_falls_back(w8):
    # EC was admitted against the released draw; its booking now leaves 7.8 - 2.525 - 2.16667 < 3.75.
    w8.row["consumer_ports"]["electronic-circuit"] = {"port": [7, 2, "south"], "rate": 1.0}
    port, lines = _steel_reuse(w8, steel_port_uncommitted_release=True)
    assert port is None and "STEEL TRUNK PORT DEFERRED" in lines[-1]  # provider fallback, no district on the port
    with pytest.raises(WorkStateSignal) as refused:  # without the surplus lever the refusal propagates
        _steel_reuse(w8, steel_port_uncommitted_release=True, steel_trunk_surplus_rate=False)
    d = refused.value.details
    assert d["required_rate"] == pytest.approx(3.75) and d["reserved_rate"] == pytest.approx(2.525)
    assert "uncommitted_steel_rate" not in d  # the steel port never discounts itself
    assert w8.row["consumer_ports"]["steel-plate"] == {"port": [4, 2, "south"], "rate": 3.75}


def test_steel_reuse_proceeds_when_re_admission_fits_or_the_district_is_committed(w8):
    with pytest.raises(_Reached):  # 1.525 + 2.16667 + 3.75 <= 7.8: the stored port is reused
        _steel_reuse(w8, steel_port_uncommitted_release=True)
    w8.row["consumer_ports"]["electronic-circuit"] = {"port": [7, 2, "south"], "rate": 1.0}
    for flags in ({}, {"steel_port_uncommitted_release": True}):
        if flags:
            w8.ledger.path.with_suffix(".steel-district.json").write_text("{}")  # committed: counted all along
        with pytest.raises(_Reached):  # same stored rate, no new admission (unchanged legacy path)
            _steel_reuse(w8, **flags)
