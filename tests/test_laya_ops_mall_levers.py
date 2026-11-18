# Path: tests/test_laya_ops_mall_levers.py | Purpose: Default-off deterministic levers wired from Laya settings -- the C6 slot-cap latch and the oil-ladder kit caps.
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import mall_bootstrap as bootstrap
from orchestrator.construction_stock import MallReserve
from training.laya_clean_runner import Settings
from training.laya_variants import VariantError, apply, load_variant

VARIANTS = Path("docs/rl/laya_variants")


@pytest.fixture
def pre_ac_dry_mall(monkeypatch):
    """A dry pre-advanced-circuit world: nothing started, no independent mall."""
    monkeypatch.setattr(ab, "_production_started", lambda *_a: False)
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a: False)
    monkeypatch.setattr(ab, "_dense_bootstrap_mall_enabled", lambda *_a: False)


def _ac_loan(target_count: int = 5) -> bootstrap.MallBootstrapLoan:
    return bootstrap.MallBootstrapLoan(
        original_recipe="copper-cable", target_item="advanced-circuit",
        target_count=target_count, side="right",
        requester_position=(39.5, 38.5), current_recipe="advanced-circuit",
    )


# --- Lever A: a completed AC bootstrap loan lifts the slot cap ---------------


def test_delivered_ac_seed_lifts_the_slot_cap_only_with_the_lever(
    monkeypatch, pre_ac_dry_mall,
):
    # Default (lever off): the G1 deadlock stands, cap stays at 8.
    assert ab._bootstrap_mall_slot_limit(object(), "nauvis", "player") == 8

    ab._AC_LOAN_UNLOCKS_MALL_SLOTS = True
    # Armed but not delivered yet: still capped.
    assert ab._bootstrap_mall_slot_limit(object(), "nauvis", "player") == 8

    ab._bootstrap_loan_step_decision(
        _ac_loan(), {"advanced-circuit": 5}, {"advanced-circuit": 5}, None,
    )
    assert ab._AC_BOOTSTRAP_SEED_DELIVERED is True
    # Delivered: the lever lifts the cap for the rest of the run.
    assert ab._bootstrap_mall_slot_limit(object(), "nauvis", "player") is None


def test_delivered_ac_seed_latch_stays_inert_without_the_lever(
    monkeypatch, pre_ac_dry_mall,
):
    ab._bootstrap_loan_step_decision(
        _ac_loan(), {"advanced-circuit": 5}, {"advanced-circuit": 5}, None,
    )
    assert ab._AC_BOOTSTRAP_SEED_DELIVERED is True
    # Default behaviour is unchanged: only the lever may consult the latch.
    assert ab._bootstrap_mall_slot_limit(object(), "nauvis", "player") == 8


def test_active_fulfilled_ac_loan_counts_before_its_release_pass(
    monkeypatch, pre_ac_dry_mall,
):
    ab._AC_LOAN_UNLOCKS_MALL_SLOTS = True
    client = SimpleNamespace(command=lambda *_a: "")
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *_a: (_ac_loan(5),))

    monkeypatch.setattr(
        ab, "_transferable_or_available_stock",
        lambda *_a: {"advanced-circuit": 5},
    )
    assert ab._bootstrap_mall_slot_limit(client, "nauvis", "player") is None

    # Four delivered of a five-AC bill is not a completed loan.
    monkeypatch.setattr(
        ab, "_transferable_or_available_stock",
        lambda *_a: {"advanced-circuit": 4},
    )
    assert ab._bootstrap_mall_slot_limit(client, "nauvis", "player") == 8


def test_ac_seed_delivery_announces_once_the_lever_is_armed(
    monkeypatch, pre_ac_dry_mall,
):
    ab._AC_LOAN_UNLOCKS_MALL_SLOTS = True
    client = SimpleNamespace(command=lambda *_a: "")
    monkeypatch.setattr(
        ab, "_bootstrap_loan_stock",
        lambda *_a: ({"advanced-circuit": 5}, {"advanced-circuit": 5}),
    )
    monkeypatch.setattr(
        ab.live_base, "transferable_items",
        lambda *_a: {"advanced-circuit": 5},
    )
    monkeypatch.setattr(ab, "_restore_bootstrap_loan", lambda *a, **_k: None)
    messages: list[str] = []

    result = ab._submit_bootstrap_loan(
        client, SimpleNamespace(), "nauvis", "player", _ac_loan(),
        messages.append,
    )

    assert any("AC BOOTSTRAP SEED DELIVERED" in m for m in messages)
    assert result is not None  # the loan executor completed its pass


# --- Lever B: bill-sized standing caps for the oil-ladder kit -----------------


@pytest.fixture
def post_starter_bootstrap_mall(monkeypatch):
    """Metal starters are gone but advanced circuits have not released the mall."""
    monkeypatch.setattr(ab, "_metal_starter_transition_complete", lambda *_a: True)
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a: False)


def test_oil_kit_caps_are_absent_by_default(monkeypatch, post_starter_bootstrap_mall):
    assert ab._OIL_KIT_MALL_CAPS_ENABLED is False
    for item in ("pipe", "medium-electric-pole", "oil-refinery", "pumpjack"):
        assert ab._startup_mall_item_cap(
            object(), "nauvis", "player", item,
        ) is None

    # The dry fallback stack size is 50, so a 167-pipe pipeline bill rounds to
    # four stacks (200): today's need-plus-margin reserve, unchanged.
    reserve = ab.mall_reserve_for(object(), "nauvis", "player", "pipe", 167)
    assert reserve == MallReserve(200, 200, 4)


def test_armed_oil_kit_caps_pin_bill_sized_standings(monkeypatch, post_starter_bootstrap_mall):
    ab._OIL_KIT_MALL_CAPS_ENABLED = True
    caps = ab._OIL_KIT_MALL_ITEM_CAPS

    assert ab._startup_mall_item_cap(object(), "nauvis", "player", "pipe") == caps["pipe"]
    assert ab._startup_mall_item_cap(
        object(), "nauvis", "player", "medium-electric-pole",
    ) == caps["medium-electric-pole"]

    # One loan pass covers the whole ladder: the standing reserve and the
    # batch spare ceiling both carry the full bill, not 167-plus-margin.
    reserve = ab.mall_reserve_for(object(), "nauvis", "player", "pipe", 167)
    assert reserve == MallReserve(caps["pipe"], caps["pipe"], None)
    assert ab._rationed_mall_spare_target(
        object(), "nauvis", "player", "pipe", 167,
    ) == caps["pipe"]
    assert ab._rationed_mall_spare_target(
        object(), "nauvis", "player", "medium-electric-pole", 12,
    ) == caps["medium-electric-pole"]

    # Machines keep their exact deployment bill as the ceiling.
    machine_reserve = ab.mall_reserve_for(
        object(), "nauvis", "player", "oil-refinery", 4,
    )
    assert machine_reserve == MallReserve(caps["oil-refinery"], caps["oil-refinery"], None)

    # Advanced circuits release the caps with the bootstrap mall.
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a: True)
    assert ab._startup_mall_item_cap(object(), "nauvis", "player", "pipe") is None


def test_oil_kit_refinery_cap_matches_the_planned_refinery_count():
    from orchestrator import stage_chemical
    assert ab._OIL_KIT_MALL_ITEM_CAPS["oil-refinery"] == (
        stage_chemical.OPENING_REFINERY_COUNT
    )


def test_oil_kit_cap_announce_emits_once_and_only_when_active(
    monkeypatch, post_starter_bootstrap_mall,
):
    ab._OIL_KIT_MALL_CAPS_ENABLED = True
    messages: list[str] = []
    client = object()

    ab._emit_oil_kit_cap_if_armed(client, "nauvis", "player", "pipe", messages.append)
    ab._emit_oil_kit_cap_if_armed(client, "nauvis", "player", "pipe", messages.append)
    assert len(messages) == 1
    assert "OIL KIT MALL CAP (ops_oil_kit_caps)" in messages[0]
    assert "pipe" in messages[0] and "289" in messages[0]

    # A non-kit item never announces even with the lever armed.
    ab._emit_oil_kit_cap_if_armed(
        client, "nauvis", "player", "electronic-circuit", messages.append,
    )
    assert len(messages) == 1

    # Disarmed (the default) or released by the independent mall: silent.
    ab._OIL_KIT_MALL_CAPS_ENABLED = False
    ab._emit_oil_kit_cap_if_armed(
        SimpleNamespace(), "other", "force", "pipe", messages.append,
    )
    assert len(messages) == 1
    ab._OIL_KIT_MALL_CAPS_ENABLED = True
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a: True)
    ab._emit_oil_kit_cap_if_armed(
        SimpleNamespace(), "other", "force", "pipe", messages.append,
    )
    assert len(messages) == 1


# --- Settings, variants and runner wiring -------------------------------------


def test_levers_default_off_and_variants_isolate_one_factor_each():
    assert Settings().ops_ac_loan_unlocks_slots is False
    assert Settings().ops_oil_kit_caps is False

    ac = apply(load_variant(VARIANTS / "ops-ac-loan-unlocks-slots.json"))[0]
    assert ac.ops_ac_loan_unlocks_slots is True and ac.ops_oil_kit_caps is False

    kit = apply(load_variant(VARIANTS / "ops-oil-kit-caps.json"))[0]
    assert kit.ops_oil_kit_caps is True and kit.ops_ac_loan_unlocks_slots is False


def test_variant_files_must_keep_the_new_levers_boolean(tmp_path):
    for field in ("ops_ac_loan_unlocks_slots", "ops_oil_kit_caps"):
        bad = tmp_path / "bad.json"
        bad.write_text(
            '{"version":"1.0.0","variant_id":"bad","settings":'
            f'{{"{field}":"false"}}}}'
        )
        with pytest.raises(VariantError, match="boolean"):
            load_variant(bad)


class _LeverWorld:
    root = None
    extra_recipes = ()

    def __init__(self, tick=1000):
        self.tick = tick

    def query(self):
        return {"tick": self.tick, "production": {}, "consumption": {},
                "machines": [], "networks": {}, "ports": [], "resources": [],
                "recipes": {}}

    def advance(self, ticks):
        self.tick += ticks


class _LeverSession:
    def run(self, operation, **params):
        return {"ok": True, "operation": operation, "params": params}

    def close(self):
        pass


def _run_with_settings(tmp_path, settings, emit, session):
    from training.laya_guided_policy import GuidedPolicy
    from training.laya_ops_runner import run

    return run(
        _LeverWorld(), GuidedPolicy(3), session=session,
        journal=tmp_path / "levers.jsonl", decisions=1, measure_ticks=600,
        seed=3, run_id="lever-wiring-run", settings=settings, emit=emit,
    )


def test_ops_runner_arms_only_the_requested_levers(tmp_path):
    session = _LeverSession()
    summary = _run_with_settings(
        tmp_path, Settings(max_game_ticks=540000, max_wall_seconds=6000),
        lambda _line: None, session,
    )
    assert summary["decisions"] == 1
    # Defaults: the runner leaves both levers off on the session.
    assert session.ac_loan_unlocks_slots_enabled is False
    assert session.oil_kit_caps_enabled is False

    armed = _LeverSession()
    messages: list[str] = []
    _run_with_settings(
        tmp_path,
        Settings(max_game_ticks=540000, max_wall_seconds=6000,
                 ops_ac_loan_unlocks_slots=True),
        messages.append, armed,
    )
    assert armed.ac_loan_unlocks_slots_enabled is True
    assert armed.oil_kit_caps_enabled is False  # lever B stays default-off
    assert any(
        "LEVER: deterministic runtime levers armed: ops_ac_loan_unlocks_slots"
        in line for line in messages
    )


def test_session_pushes_armed_levers_into_the_deterministic_runtime():
    from orchestrator.operation_session import DeterministicSession

    # No live world needed: the push is pure module-state configuration.
    session = DeterministicSession.__new__(DeterministicSession)
    session.ac_loan_unlocks_slots_enabled = True
    session.oil_kit_caps_enabled = False
    session.apply_lever_settings()
    assert ab._AC_LOAN_UNLOCKS_MALL_SLOTS is True
    assert ab._OIL_KIT_MALL_CAPS_ENABLED is False

    session.ac_loan_unlocks_slots_enabled = False
    session.oil_kit_caps_enabled = True
    session.apply_lever_settings()
    assert ab._AC_LOAN_UNLOCKS_MALL_SLOTS is False
    assert ab._OIL_KIT_MALL_CAPS_ENABLED is True


def test_economics_slots_report_the_lifted_cap_once_the_lever_delivers(monkeypatch):
    from orchestrator.operation_session import DeterministicSession

    session = DeterministicSession.__new__(DeterministicSession)
    session.client = object()
    session.reference_point = (0, 0)
    session.ac_loan_unlocks_slots_enabled = False
    session.oil_kit_caps_enabled = False
    monkeypatch.setattr(ab, "_MATERIAL_RESERVATION_LEDGER", None)
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *a: False)
    monkeypatch.setattr(ab, "_production_started", lambda *a: False)
    monkeypatch.setattr(ab, "_dense_bootstrap_mall_enabled", lambda *a: False)
    monkeypatch.setattr(ab, "mall_slot_count", lambda *a: 8)
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *a: ())
    monkeypatch.setattr(ab.live_base, "machine_health", lambda *a: ({}, {}))

    slots = session.economics()["slots"]
    assert (slots["capacity"], slots["unlimited"]) == (8, False)  # default unchanged

    session.ac_loan_unlocks_slots_enabled = True
    slots = session.economics()["slots"]
    assert (slots["capacity"], slots["unlimited"]) == (8, False)  # armed, not delivered

    ab._AC_BOOTSTRAP_SEED_DELIVERED = True
    slots = session.economics()["slots"]
    # The observation mirrors the builder's admission: cap lifted, unlimited.
    assert slots["capacity"] is None and slots["unlimited"] is True
    assert slots["scope"] == "bootstrap"  # the independent mall itself is not released
