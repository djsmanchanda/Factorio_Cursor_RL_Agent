# Path: tests/test_wave5_frontier_fixes.py | Purpose: Focused regressions for Wave 5 frontier fixes (steel-seed drill exclusion, paired-sibling loan delivery, steel trunk port allocation).
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import foundation_plate_trunks as trunks
from orchestrator import live_base
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig, use_session_config
from training.laya_clean_runner import Settings

pytestmark = pytest.mark.deterministic

ROOT = Path(__file__).resolve().parents[1]


def _paired_row(*, owned_group="mall-bootstrap:v4:1:right:iron-gear-wheel", other_groups=("mall:iron-gear-wheel:left",),
                case="item_requested_by_other_active_section", exclusive=False):
    return {
        "exclusive_request": exclusive,
        "incoming": 0,
        "source_free": 100,
        "transferable": 100,
        "aggregate": 100,
        "request_ownership": {
            "case": case,
            "owned_section": {"index": 2, "group": owned_group},
            "other_sections": [{"index": i + 1, "group": g} for i, g in enumerate(other_groups)],
        },
    }


def test_steel_seed_drill_exclusion_default_off_and_opt_in(tmp_path, monkeypatch):
    ledger_path = tmp_path / "laya-ep1.json"
    seed_path = ledger_path.with_suffix(".steel-seed.json")
    seed_path.write_text(json.dumps({
        "surface": "nauvis",
        "force": "player",
        "phases": [{
            "name": "independent_steel_seed",
            "actions": [
                {"action_type": "place_ghost", "entity": "electric-mining-drill", "position": {"x": 19.5, "y": 4.5}},
                {"action_type": "place_ghost", "entity": "stone-furnace", "position": {"x": 22.5, "y": 4.5}},
                {"action_type": "place_ghost", "entity": "electric-mining-drill", "position": {"x": 17.5, "y": -3.5}},
            ],
        }],
    }))
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", SimpleNamespace(path=ledger_path))

    with use_session_config(OperationSessionConfig(exclude_steel_seed_drills=False)):
        assert ab._steel_seed_drill_positions() == set()

    with use_session_config(OperationSessionConfig(exclude_steel_seed_drills=True)):
        assert ab._steel_seed_drill_positions() == {(19.5, 4.5), (17.5, -3.5)}


def test_build_mining_stage_merges_steel_seed_drills_only_for_iron(tmp_path, monkeypatch):
    ledger_path = tmp_path / "laya-ep2.json"
    ledger_path.with_suffix(".steel-seed.json").write_text(json.dumps({
        "phases": [{
            "name": "seed",
            "actions": [{"entity": "electric-mining-drill", "position": {"x": 19.5, "y": 4.5}}],
        }],
    }))
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", SimpleNamespace(path=ledger_path))
    monkeypatch.setattr(ab, "_bootstrap_state", lambda _recipe: None)
    monkeypatch.setattr(ab, "_dedicated_science_drill_positions", lambda *_a, **_kw: set(), raising=False)
    monkeypatch.setattr(live_base, "available_items", lambda *_a, **_kw: {"transport-belt": 200})

    class _Captured(Exception):
        def __init__(self, excluded):
            self.excluded = excluded

    def _spy_plan_local_extraction(*_a, **kw):
        raise _Captured(kw.get("excluded_drill_positions"))

    monkeypatch.setattr(ab, "plan_local_extraction", _spy_plan_local_extraction)

    # Default off -> steel seed drill is NOT excluded.
    with use_session_config(OperationSessionConfig(exclude_steel_seed_drills=False)):
        with pytest.raises(_Captured) as exc_off:
            ab.build_mining_stage(
                client=object(), bridge=object(), surface="nauvis", force="player",
                recipe="iron-plate", reference_point=(0.0, 0.0), emit=lambda _m: None,
            )
    assert exc_off.value.excluded == ()

    # Opt-in ON for iron-plate -> steel seed drill IS excluded.
    with use_session_config(OperationSessionConfig(exclude_steel_seed_drills=True)):
        with pytest.raises(_Captured) as exc_iron:
            ab.build_mining_stage(
                client=object(), bridge=object(), surface="nauvis", force="player",
                recipe="iron-plate", reference_point=(0.0, 0.0), emit=lambda _m: None,
            )
    assert exc_iron.value.excluded == ((19.5, 4.5),)

    # Opt-in ON for copper-plate -> steel seed drill is NOT excluded.
    with use_session_config(OperationSessionConfig(exclude_steel_seed_drills=True)):
        with pytest.raises(_Captured) as exc_copper:
            ab.build_mining_stage(
                client=object(), bridge=object(), surface="nauvis", force="player",
                recipe="copper-plate", reference_point=(0.0, 0.0), emit=lambda _m: None,
            )
    assert exc_copper.value.excluded == ()


def test_shared_requester_loan_delivery_ownership_and_lua_guard(monkeypatch):
    right_loan_group = "mall-bootstrap:v4:1:right:boiler"
    left_loan_group = "mall-bootstrap:v4:1:left:steam-engine"
    row_right = _paired_row(owned_group=right_loan_group, other_groups=("mall:iron-gear-wheel:left",))
    row_left = _paired_row(owned_group=left_loan_group, other_groups=("mall:pipe:right",))
    row_same_side = _paired_row(owned_group=right_loan_group, other_groups=("mall:iron-gear-wheel:right",))
    row_foreign = _paired_row(owned_group=right_loan_group, other_groups=("science:red:left",))
    row_mixed = _paired_row(owned_group=right_loan_group, other_groups=("mall:iron-gear-wheel:left", "custom:left"))

    with use_session_config(OperationSessionConfig(shared_requester_loan_delivery=False)):
        assert ab._loan_request_ownership_ok(row_right, right_loan_group) is False
        assert ab._loan_request_ownership_ok(_paired_row(exclusive=True), right_loan_group) is True

    with use_session_config(OperationSessionConfig(shared_requester_loan_delivery=True)):
        assert ab._loan_request_ownership_ok(row_right, right_loan_group) is True
        assert ab._loan_request_ownership_ok(row_left, left_loan_group) is True
        assert ab._loan_request_ownership_ok(
            _paired_row(owned_group="mall:inserter:left", other_groups=("mall:pipe:right",)),
            "mall:inserter:left",
        ) is True
        assert ab._loan_request_ownership_ok(row_same_side, right_loan_group) is False
        assert ab._loan_request_ownership_ok(row_foreign, right_loan_group) is False
        assert ab._loan_request_ownership_ok(row_mixed, right_loan_group) is False
        assert ab._loan_request_ownership_ok(
            _paired_row(owned_group=right_loan_group, other_groups=()), right_loan_group,
        ) is False
        assert ab._loan_request_ownership_ok(
            _paired_row(owned_group=right_loan_group, case="missing_owned_section"), right_loan_group,
        ) is False

    # Verify Lua emitted by deliver_loan_input enforces exact paired sibling check only when allow_paired_sibling=True.
    sent_lua: list[str] = []
    monkeypatch.setattr(live_base, "run_silent_command", lambda _client, lua: (sent_lua.append(lua) or "4"))
    cell = live_base.LoanCellIdentity(
        (36.5, 35.5), (36.5, 33.5), (36.5, 31.5),
        "assembling-machine-1", "boiler", right_loan_group, 10, 11,
    )
    assert live_base.deliver_loan_input(
        object(), "nauvis", "player", cell, 0, "iron-plate", 4, 20, 0, allow_paired_sibling=False,
    ) == 4
    assert "if not own_items[item] or other_items[item] " in sent_lua[-1]

    assert live_base.deliver_loan_input(
        object(), "nauvis", "player", cell, 0, "iron-plate", 4, 20, 0, allow_paired_sibling=True,
    ) == 4
    assert "local sib=':left'" in sent_lua[-1] or 'local sib=":left"' in sent_lua[-1]
    assert "g:sub(1,5)=='mall:' and g:sub(-#sib)==sib" in sent_lua[-1]

    # Standing paired cell (:left suffix) allows only :right mall sibling.
    standing_cell = live_base.LoanCellIdentity(
        (36.5, 35.5), (36.5, 33.5), (36.5, 31.5),
        "assembling-machine-1", "inserter", "mall:inserter:left", 10, 11,
    )
    assert live_base.deliver_loan_input(
        object(), "nauvis", "player", standing_cell, None, "iron-plate", 1, 10, 0, allow_paired_sibling=True,
    ) == 4
    assert "local sib=':right'" in sent_lua[-1] or 'local sib=":right"' in sent_lua[-1]

    # Non-paired group falls back to strict exclusivity even if allow_paired_sibling=True.
    unpaired_cell = live_base.LoanCellIdentity(
        (36.5, 35.5), (36.5, 33.5), (36.5, 31.5),
        "assembling-machine-1", "boiler", "mall-bootstrap:v4:1:solo:boiler", 10, 11,
    )
    assert live_base.deliver_loan_input(
        object(), "nauvis", "player", unpaired_cell, 0, "iron-plate", 4, 20, 0, allow_paired_sibling=True,
    ) == 4
    assert "if not own_items[item] or other_items[item] " in sent_lua[-1]


def test_deliver_blocked_mall_input_threads_paired_sibling_lever(monkeypatch):
    group = "mall-bootstrap:v4:1:right:boiler"
    cell = live_base.LoanCellIdentity(
        (36.5, 35.5), (36.5, 33.5), (36.5, 31.5),
        "assembling-machine-1", "boiler", group, 10, 11,
    )
    monkeypatch.setattr(live_base, "transferable_items", lambda *a, **kw: {"iron-plate": 50})
    monkeypatch.setattr(ab, "_cell_stock_scopes", lambda *a, **kw: ({"iron-plate": 50}, {"iron-plate": 0}))
    monkeypatch.setitem(ab.LINE_RECIPES, "boiler", {"ingredients": ("stone-furnace", "pipe"), "amounts": (1, 4)})
    cell_iron = live_base.LoanCellIdentity(
        (36.5, 35.5), (36.5, 33.5), (36.5, 31.5),
        "assembling-machine-1", "pipe", group, 10, 11,
    )
    monkeypatch.setitem(ab.LINE_RECIPES, "pipe", {"ingredients": ("iron-plate",), "amounts": (1,)})

    deliver_calls = []
    monkeypatch.setattr(
        live_base, "deliver_loan_input",
        lambda *a, **kw: (deliver_calls.append(kw) or 1),
    )

    with use_session_config(OperationSessionConfig(shared_requester_loan_delivery=False)):
        missing_off = {"iron-plate": _paired_row(owned_group=group)}
        assert ab._deliver_blocked_mall_input(object(), "nauvis", "player", cell_iron, 0, "boiler", missing_off, lambda _m: None) == {}
        assert missing_off["iron-plate"]["sourceable"] == 0
        assert deliver_calls == []

    with use_session_config(OperationSessionConfig(shared_requester_loan_delivery=True)):
        missing_on = {"iron-plate": _paired_row(owned_group=group)}
        assert ab._deliver_blocked_mall_input(object(), "nauvis", "player", cell_iron, 0, "boiler", missing_on, lambda _m: None) == {"iron-plate": 1}
        assert len(deliver_calls) == 1
        assert deliver_calls[0]["allow_paired_sibling"] is True


def test_steel_trunk_tail_feed_default_off_and_trunk_port_allocation(tmp_path, monkeypatch):
    bridge = SimpleNamespace(episode_id="ep-steel", script_output=tmp_path)

    # Default off -> never touches foundation_plate_trunks.
    with use_session_config(OperationSessionConfig(steel_trunk_tail_feed=False)):
        assert ab._steel_iron_trunk_port(object(), bridge, "nauvis", "player", lambda _m: None) is None

    # Opt-in but no iron-plate trunk row -> returns None (no premature trunk allocation).
    monkeypatch.setattr(trunks, "_load", lambda _p, _ep: {})
    with use_session_config(OperationSessionConfig(steel_trunk_tail_feed=True)):
        assert ab._steel_iron_trunk_port(object(), bridge, "nauvis", "player", lambda _m: None) is None

    # Opt-in with existing iron-plate trunk row -> allocates "steel-plate" port at 6-furnace iron draw (1.875/s).
    monkeypatch.setattr(trunks, "_load", lambda _p, _ep: {"iron-plate": {"consumer_ports": {"iron-gear-wheel": {}}}})
    monkeypatch.setitem(ab.LINE_RECIPES, "steel-plate", {
        "machine": "stone-furnace", "craft_time": 16.0, "ingredients": ("iron-plate",), "amounts": (5,), "product_amount": 1,
    })
    monkeypatch.setitem(ab.MACHINE_SPEEDS, "stone-furnace", 1.0)
    calls = []
    monkeypatch.setattr(
        trunks, "endpoint",
        lambda client, br, surf, force, item, consumer, *, rate=None, emit=print: (
            calls.append((item, consumer, rate)) or (21.5, -21.5, "south")
        ),
    )
    with use_session_config(OperationSessionConfig(steel_trunk_tail_feed=True)):
        port = ab._steel_iron_trunk_port(object(), bridge, "nauvis", "player", lambda _m: None)
    assert port == (21.5, -21.5, "south")
    assert len(calls) == 1
    assert calls[0][0] == "iron-plate"
    assert calls[0][1] == "steel-plate"
    assert calls[0][2] == pytest.approx(1.875)

    # _steel_district_feeds with blocked science splitter emits clean trunk_port feed when trunk_port is provided.
    with patch("orchestrator.stage_transport._through_belt_source", return_value=(16.5, -22.5)):
        monkeypatch.setattr(live_base, "transport_belt_direction_at", lambda _c, _s, _p: "east")
        monkeypatch.setattr(
            live_base, "entity_at",
            lambda _c, _s, pos: (
                {"type": "splitter", "force": "player"} if pos == (17.5, -22.5)
                else {"type": "logistic-container", "force": "player"} if pos == (14.5, -21.5)
                else None
            ),
        )
        anchor_off, split_off, other_off = ab._steel_district_feeds(object(), "nauvis", "player", (14.5, -21.5))
        assert split_off == []
        assert anchor_off == (14.5, -21.5)
        assert [f[0]["feed"] for f in other_off] == ["provider"]

        anchor_on, split_on, _ = ab._steel_district_feeds(
            object(), "nauvis", "player", (14.5, -21.5), trunk_port=(21.5, -21.5, "south"),
        )
        assert anchor_on == (21.5, -21.5)
        assert len(split_on) == 1
        feed_meta, phases, source, route_kwargs = split_on[0]
        assert feed_meta == {"feed": "trunk_port", "trunk_port": [21.5, -21.5]}
        assert phases == []
        assert source == (21.5, -20.5)
        assert route_kwargs == {"planned_belt_source": (21.5, -20.5), "through_flow_direction": "south"}


def test_wave5_frontier_settings_and_variant_jsons():
    defaults = Settings()
    assert defaults.ops_exclude_steel_seed_drills is False
    assert defaults.ops_shared_requester_loan_delivery is False
    assert defaults.ops_steel_trunk_tail_feed is False

    cfg = OperationSessionConfig()
    assert cfg.exclude_steel_seed_drills is False
    assert cfg.shared_requester_loan_delivery is False
    assert cfg.steel_trunk_tail_feed is False

    assert DeterministicSession.exclude_steel_seed_drills_enabled is False
    assert DeterministicSession.shared_requester_loan_delivery_enabled is False
    assert DeterministicSession.steel_trunk_tail_feed_enabled is False

    base = json.loads((ROOT / "docs/rl/laya_variants/ops-steel-seed-finite.json").read_text())
    for fname, flag in [
        ("ops-steel-exclude-steel-seed-drills.json", "ops_exclude_steel_seed_drills"),
        ("ops-steel-shared-requester-loan-delivery.json", "ops_shared_requester_loan_delivery"),
        ("ops-steel-steel-trunk-tail-feed.json", "ops_steel_trunk_tail_feed"),
    ]:
        data = json.loads((ROOT / "docs/rl/laya_variants" / fname).read_text())
        assert data["variant_id"] == fname.removesuffix(".json")
        assert data["catalog"] == base["catalog"]
        assert flag not in base["settings"]
        assert data["settings"] == {**base["settings"], flag: True}

    w5_bp = json.loads((ROOT / "docs/rl/laya_variants/ops-steel-w5-blue-purple.json").read_text())
    w5_frontier = json.loads((ROOT / "docs/rl/laya_variants/ops-steel-w5-frontier.json").read_text())
    assert w5_frontier["catalog"] == w5_bp["catalog"]
    assert w5_frontier["settings"] == {
        **w5_bp["settings"],
        "ops_exclude_steel_seed_drills": True,
        "ops_shared_requester_loan_delivery": True,
        "ops_steel_trunk_tail_feed": True,
    }
