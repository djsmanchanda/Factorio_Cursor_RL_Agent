# Path: tests/test_steel_unavailable_site_reselect.py | Purpose: Guard ops_steel_unavailable_site_reselect: a steel retry drops a carried site the planner refused as selected_site_unavailable, and keeps every other carry.
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import live_base
from planners.smelter_block import refinery_interfaces
from training.laya_clean_runner import Settings
from training.laya_ops_runner import apply_site_retry_facts

pytestmark = pytest.mark.deterministic

ROOT = Path(__file__).resolve().parents[1]
# C0-w8_frontier-s206152 #570-623: the carried alternate from the #563/#564 collision.
W8_SITE = {"feed": "trunk_port", "origin": [0, 16], "trunk_port": [27.5, -21.5]}
PROMOTE = {"promote": True, "stock_target": 15}
UNAVAILABLE = {"cause": "selected_site_unavailable", "item": "steel-plate", "prerequisite": "iron-plate"}


def _attempt(code, *, site=W8_SITE, details=None, params=PROMOTE, option_id="op.steel.promote", family="steel"):
    return {"operation": family, "option_id": option_id, "ok": False, "code": code, "tick": 667166,
            "classification": "intended_difficulty", "state": "planned", "details": details or {},
            "params": {**params, **({"steel_site": site} if site is not None else {})}}


def _retry(history, *, enabled=True, params=PROMOTE, option_id="op.steel.promote", family="steel",
           observe_site=None):
    option = {"family": family, "option_id": option_id, "params": dict(params), "features": {"funded_ready": True}}
    menu = {"options": [option], "needs": [{"options": [option_id]}]}
    apply_site_retry_facts(menu, history, 668255, {}, {}, observe_site, steel_site_reselect=enabled)
    return menu, option


@pytest.mark.parametrize("option_id,family,params", [
    ("op.steel.promote", "steel", PROMOTE),
    ("op.produce.steel-plate", "produce", {"item": "steel-plate", "stock_target": 12}),
])
def test_confirmed_unavailable_selected_site_is_dropped_only_with_the_lever(option_id, family, params):
    """W8 s206152: both steel options re-sent trunk_port origin [0, 16] after the planner refused it 25 times."""
    collision = _attempt("infrastructure_collision", site=None, params=params, option_id=option_id, family=family,
                         details={"plan": "steel_district", "steel_site": {**W8_SITE, "origin": [16, 0]},
                                  "alternate_steel_site": W8_SITE})
    refusal = _attempt("steel_district_site_unavailable", params=params, option_id=option_id, family=family,
                       details={**UNAVAILABLE, "steel_site": W8_SITE})
    history = [collision, refusal]

    menu, option = _retry(history, enabled=False, params=params, option_id=option_id, family=family)
    assert option["params"] == {**params, "steel_site": W8_SITE}  # the baseline repeats the refused site

    menu, option = _retry(history, params=params, option_id=option_id, family=family)
    assert option["params"] == params and menu["options"] == [option]  # still offered: the planner searches
    assert menu["needs"][0]["options"] == [option_id]


def test_reselect_keeps_committed_sites_funding_waits_collisions_and_unconfirmed_refusals():
    committed = {**W8_SITE, "origin": [32, 0]}
    other = {**W8_SITE, "origin": [-16, 0]}

    # Ordinary funding wait at the carried site (W8 #566 splitter shortage): keep the site.
    _, option = _retry([_attempt("material_shortage", details={"required": {"splitter": 3}})])
    assert option["params"]["steel_site"] == W8_SITE

    # A committed district names its own site; the lever never overrides it.
    _, option = _retry([_attempt("steel_district_site_committed", site=other, details={"steel_site": committed})])
    assert option["params"]["steel_site"] == committed

    # A collision with a planner-found alternate still carries the alternate and withdraws readiness.
    _, option = _retry([_attempt("infrastructure_collision", site=other,
                                 details={"plan": "steel_district", "steel_site": other,
                                          "alternate_steel_site": W8_SITE})])
    assert option["params"]["steel_site"] == W8_SITE and "funded_ready" not in option["features"]

    # A collision with no alternate and an unchanged footprint stays withheld.
    bounds = {"left_top": [0, 16], "right_bottom": [20, 40]}
    blocked = _attempt("infrastructure_collision", details={
        "plan": "steel_district", "cause": "no_alternate_site", "steel_site": W8_SITE, "site_bounds": bounds})
    blocked["site_retry_observation"] = {"topology": "rev-7"}
    menu, _ = _retry([blocked], observe_site=lambda _bounds: "rev-7")
    assert menu["options"] == [] and menu["needs"][0]["options"] == []

    # The refusal must name the carried site; anything else is not proof about it.
    _, option = _retry([_attempt("steel_district_site_unavailable", details={**UNAVAILABLE, "steel_site": other})])
    assert option["params"]["steel_site"] == W8_SITE
    _, option = _retry([_attempt("steel_district_site_unavailable",
                                 details={**UNAVAILABLE, "cause": "no_alternate_site", "steel_site": W8_SITE})])
    assert option["params"]["steel_site"] == W8_SITE


def _route_unless(refused_input):
    def route(_c, _s, _f, _item, source, destination, **_kw):
        if destination == refused_input:
            raise ab.StuckError("bridge cannot reach the selected site", code="belt_bridge_unroutable")
        return [{"action_type": "place_ghost", "entity": "transport-belt", "direction": "south",
                 "position": {"x": source[0], "y": source[1]}}], None, None
    return route


class _Submitted(Exception):
    pass


def test_dropped_site_lets_the_shared_planner_search_again(tmp_path, monkeypatch):
    """Replay of the W8 loop: selected-site refusal -> runner retry facts -> planner search on the next attempt."""
    trunk_port = (27.5, -21.5, "south")
    monkeypatch.setattr(ab, "_bootstrap_state", lambda _recipe: SimpleNamespace(replacement_provider=(14.5, -21.5)))
    monkeypatch.setattr(live_base, "entity_at", lambda *_a: None)
    monkeypatch.setattr(ab, "_steel_district_collision", lambda *_a, **_kw: None)
    monkeypatch.setattr(ab, "_steel_iron_trunk_port", lambda *_a: trunk_port)
    monkeypatch.setattr(ab, "assert_affordable", lambda *_a, **_kw: None)
    monkeypatch.setattr(ab, "_submit", lambda *_a, **_kw: (_ for _ in ()).throw(_Submitted()))
    ledger = SimpleNamespace(path=tmp_path / "reservations.json")
    ledger.path.with_suffix(".steel-seed.json").write_text(json.dumps({"phases": []}))
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", ledger)
    client = SimpleNamespace(command=None)  # native, off the real nauvis/player scope

    with patch("orchestrator.stage_transport._through_belt_source", return_value=None):
        with patch("orchestrator.stage_transport._plan_belt_transport", _route_unless(None)):
            first, _ = ab._plan_steel_district(client, "test", "player", (100.0, 100.0), set(), None,
                                               trunk_port=trunk_port)
        selected = first["site"]
        refused = refinery_interfaces(ab._STEEL_DISTRICT_FURNACES, origin_x=selected["origin"][0],
                                      origin_y=selected["origin"][1], variant="basic").ore_inputs[0]
        with patch("orchestrator.stage_transport._plan_belt_transport", _route_unless(refused)):
            with ab.selecting_steel_site(selected), pytest.raises(ab.ProductionPrerequisiteDeferred) as refusal:
                ab._promote_compact_steel(client, object(), "test", "player", (100.0, 100.0), lambda _m: None)
            details = refusal.value.details
            assert refusal.value.code == "steel_district_site_unavailable"
            assert details["cause"] == "selected_site_unavailable" and details["steel_site"] == selected
            assert details["site_search"]["candidate_count"] == 1
            assert details["site_search"]["rejected"] == {"belt_bridge_unroutable": 1}

            history = [_attempt(refusal.value.code, site=selected, details=details)]
            _, option = _retry(history)
            assert "steel_site" not in option["params"]
            with ab.selecting_steel_site(option["params"].get("steel_site")), pytest.raises(_Submitted):
                ab._promote_compact_steel(client, object(), "test", "player", (100.0, 100.0), lambda _m: None)
    record = json.loads(ledger.path.with_suffix(".steel-district.json").read_text())
    assert record["site"] != selected and record["site"]["feed"] == "trunk_port"


def test_settings_default_off_and_variant_is_one_factor_over_w8_frontier():
    assert Settings().ops_steel_unavailable_site_reselect is False
    variants = ROOT / "docs/rl/laya_variants"
    base = json.loads((variants / "ops-steel-w8-frontier.json").read_text())
    data = json.loads((variants / "ops-steel-w8-unavailable-site-reselect.json").read_text())
    assert data["variant_id"] == "ops-steel-w8-unavailable-site-reselect"
    assert data["catalog"] == base["catalog"] and "ops_steel_unavailable_site_reselect" not in base["settings"]
    assert data["settings"] == {**base["settings"], "ops_steel_unavailable_site_reselect": True}
