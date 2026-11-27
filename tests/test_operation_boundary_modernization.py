# Path: tests/test_operation_boundary_modernization.py | Purpose: Protect the Wave 2B operation boundary: typed needs_extend, census-derived post-AC batches, explicit chemical rungs.
from types import SimpleNamespace

import pytest

from orchestrator import autonomous_builder as ab
from orchestrator import mall_construction
from orchestrator.operation_invocations import Invocations
from orchestrator.operation_session import DeterministicSession
from orchestrator.session_config import OperationSessionConfig, use_session_config
from training.laya_clean_runner import ROOT
from training.laya_ops_runner import compile_options, ladder_rungs
from training.laya_variants import apply, load_variant

NO_HIDDEN_EXTEND = OperationSessionConfig(no_hidden_extend_substitution=True)
EXPOSE_RUNGS = OperationSessionConfig(expose_chemical_ladder_rungs=True)


@pytest.fixture
def builds(monkeypatch):
    """Every build_mining_stage call a gate makes (extraction, expand)."""
    calls: list[tuple[str, bool]] = []
    monkeypatch.setattr(ab, "build_mining_stage",
                        lambda _c, _b, _s, _f, recipe, _ref, _emit, *, expand, **_k: calls.append((recipe, expand)))
    return calls


def _plan(**overrides):
    return SimpleNamespace(**{"existing": None, "spec": {"machine": "stone-furnace"}, "promote_to_line": False,
                              "promoted_count": 0, "mall_storage_limit": None, "at_size": False, **overrides})


def _steel_gate():
    ab._build_assembled_stage(object(), object(), "nauvis", "player", "steel-plate", (0.0, 0.0), lambda _m: None,
                              _plan(), None, upgrade_bootstrap=True)


def _promotion_gate():
    return ab._build_assembled_stage(object(), object(), "nauvis", "player", "iron-gear-wheel", (0.0, 0.0),
                                     lambda _m: None, _plan(promote_to_line=True, promoted_count=4), None,
                                     upgrade_bootstrap=True)


def _fast_belt_gate():
    ab.ensure_produced(object(), object(), "nauvis", "player", "fast-transport-belt", (0.0, 0.0), lambda _m: None)


@pytest.fixture
def gates(monkeypatch):
    """Each gate's world reads, fixed below its capacity threshold."""
    monkeypatch.setattr(ab, "_ingredient_sources", lambda *_a, **_k: {"iron-plate": (0.0, 0.0)})
    monkeypatch.setattr(ab, "_iron_capacity_for_fast_belts", lambda *_a: (1, 0))
    monkeypatch.setattr(ab, "_promotion_upstream_shortfall", lambda *_a: ("iron-plate", 1.25, 3.0))
    monkeypatch.setattr(mall_construction, "resume_for_item", lambda *_a, **_k: None)
    monkeypatch.setattr(ab, "_ensure_chemical_ladder_predecessor", lambda *_a, **_k: None)
    monkeypatch.setattr(ab, "_electric_furnace_producer_started", lambda *_a: True)


@pytest.mark.parametrize("gate, run, measured, required", [
    ("steel_capacity", _steel_gate, 0, ab.STEEL_IRON_CAPACITY_FLOOR),
    ("promotion_upstream", _promotion_gate, 1.25, 3.0),
    ("fast_belt_capacity", _fast_belt_gate, 0, ab._FAST_BELT_IRON_CAPACITY),
])
def test_capacity_gates_refuse_typed_needs_extend_without_building(gates, builds, gate, run, measured, required):
    target = {"steel_capacity": "steel-plate", "promotion_upstream": "iron-gear-wheel",
              "fast_belt_capacity": "fast-transport-belt"}[gate]
    with use_session_config(NO_HIDDEN_EXTEND), ab.recording_substituted_operations() as recorded:
        with pytest.raises(ab.ProductionPrerequisiteDeferred) as refused:
            run()
    assert builds == [] and recorded == []  # zero placement, nothing substituted
    assert refused.value.code == "needs_extend" and refused.value.state == "supply_wait"
    details = refused.value.details
    assert {k: details[k] for k in ("gate", "extraction", "target_item", "measured", "required", "family")} == {
        "gate": gate, "extraction": "iron-plate", "target_item": target, "measured": measured,
        "required": required, "family": "extend"}

    # Default: the gate still builds in place of the request, and the swap is recorded.
    with ab.recording_substituted_operations() as recorded:
        if gate == "promotion_upstream":
            assert run() is None
        else:
            with pytest.raises(ab.ProductionPrerequisiteDeferred) as deferred:
                run()
            assert deferred.value.code == "production_prerequisite_deferred"
    assert builds == [("iron-plate", True)]
    assert recorded == [{"family": "extend", "target": "iron-plate", "gate": gate, "target_item": target}]


def test_an_unbuilt_iron_line_names_a_foundation_not_an_extend(gates, builds, monkeypatch):
    monkeypatch.setattr(ab, "_iron_capacity_for_fast_belts", lambda *_a: (0, 0))
    with use_session_config(NO_HIDDEN_EXTEND), pytest.raises(ab.ProductionPrerequisiteDeferred) as refused:
        _steel_gate()
    assert refused.value.details["family"] == "foundation" and builds == []
    with ab.recording_substituted_operations() as recorded, pytest.raises(ab.ProductionPrerequisiteDeferred):
        _steel_gate()
    assert builds == [("iron-plate", False)] and recorded[0]["family"] == "foundation"


def _session(tmp_path, name, operation, **enabled):
    """A world-free session whose ``run`` dispatches one probe operation."""
    session = DeterministicSession.__new__(DeterministicSession)
    for lever, value in enabled.items():
        setattr(session, f"{lever}_enabled", value)
    (tmp_path / name).mkdir()
    session.invocations = Invocations(tmp_path / name, name)
    session.client = object()
    session.reference_point = (0.0, 0.0)
    session.bridge = SimpleNamespace(build_layout=lambda *_a, **_k: None)
    session._operations = lambda: {"probe": operation}
    session._maintain_mall = lambda: None
    return session


def test_session_outcomes_name_the_substitution_or_the_required_extend(tmp_path, gates, builds):
    refused = _session(tmp_path, "clean", _fast_belt_gate, no_hidden_extend_substitution=True).run("probe")
    assert refused["code"] == "needs_extend" and refused["ok"] is False and builds == []
    assert refused["required_operation"] == {"family": "extend", "params": {"recipe": "iron-plate"}}
    assert "substituted_operation" not in refused

    legacy = _session(tmp_path, "legacy", _fast_belt_gate).run("probe")
    assert legacy["code"] == "production_prerequisite_deferred" and builds == [("iron-plate", True)]
    assert legacy["substituted_operation"] == {"family": "extend", "target": "iron-plate",
                                               "gate": "fast_belt_capacity", "target_item": "fast-transport-belt"}

    receipt = _session(tmp_path, "receipt", _promotion_gate).run("probe")  # a normal return keeps the record too
    assert receipt["ok"] is True and receipt["substituted_operation"]["gate"] == "promotion_upstream"
    plain = _session(tmp_path, "plain", lambda: None).run("probe")
    assert not {"substituted_operation", "required_operation", "blocking_rung"} & set(plain)


@pytest.fixture
def census(monkeypatch):
    """A live census: pipe/EC/belt/gear/PTG each have one standing cell; chemical-plant runs only in a loan cell."""
    standing = {"pipe": ((1.5, 1.5),), "electronic-circuit": ((2.5, 2.5),), "transport-belt": ((3.5, 3.5),),
                "iron-gear-wheel": ((4.5, 4.5),), "pipe-to-ground": ((6.5, 6.5),), "chemical-plant": ((5.5, 5.5),)}
    monkeypatch.setattr(ab.live_base, "find_assembler_lines", lambda *_a: standing)
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *_a: (SimpleNamespace(machine_position=(5.5, 5.5)),))
    monkeypatch.setattr(ab, "_independent_mall_ready", lambda *_a: True)
    return standing


def test_post_ac_finite_batch_follows_the_standing_producer_census(census):
    live = SimpleNamespace(command=lambda *_a, **_k: "")

    def eligible(client, item):
        with use_session_config(OperationSessionConfig(post_ac_finite_batch=True)):
            return ab._is_post_ac_finite_batch_item(client, "nauvis", "player", item)

    assert ab._standing_producer_count(live, "nauvis", "player", "chemical-plant") == 0  # a loan cell is not standing
    assert ab._standing_producer_count(live, "nauvis", "player", "pipe-to-ground") == 1
    # Any item with a standing producer refuses a redundant finite loan, including each sole protected cell.
    for item in ("pipe-to-ground", "pipe", "electronic-circuit", "transport-belt", "iron-gear-wheel",
                 "advanced-circuit"):
        assert not eligible(live, item), item
    assert eligible(live, "chemical-plant")
    del census["pipe"]
    assert eligible(live, "pipe")  # derived, not listed: no standing pipe producer exists
    # The lever stays default-off.
    assert not ab._is_post_ac_finite_batch_item(live, "nauvis", "player", "chemical-plant")


def test_post_ac_finite_batch_keeps_static_exclusions_without_a_census(census, monkeypatch):
    def eligible(client, item):
        with use_session_config(OperationSessionConfig(post_ac_finite_batch=True)):
            return ab._is_post_ac_finite_batch_item(client, "nauvis", "player", item)

    def unreadable(*_a):
        raise RuntimeError("rcon timeout")

    monkeypatch.setattr(ab.live_base, "find_assembler_lines", unreadable)
    for client in (object(), SimpleNamespace(command=lambda *_a, **_k: "")):
        assert ab._standing_producer_count(client, "nauvis", "player", "pipe") is None
        assert [eligible(client, item) for item in ("pipe", "electronic-circuit", "transport-belt")] == [False] * 3
        assert eligible(client, "chemical-plant") and eligible(client, "pipe-to-ground")
    # A patched find_line takes the per-tier census path, ghosts excluded.
    monkeypatch.setattr(ab.live_base, "find_line", lambda _c, _s, _f, recipe, tier, *, include_ghosts=True: (
        SimpleNamespace(machine_count=1, machine_positions=((5.5, 5.5),))
        if recipe == "chemical-plant" and tier == "assembling-machine-1" and not include_ghosts else None))
    assert ab._standing_producer_count(SimpleNamespace(command=None), "nauvis", "player", "chemical-plant") == 0


def test_one_attempt_reads_loans_and_assembler_lines_once(census, monkeypatch):
    reads: list[str] = []
    loans, lines = ab.active_bootstrap_loans, ab.live_base.find_assembler_lines
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *a: reads.append("loans") or loans(*a))
    monkeypatch.setattr(ab.live_base, "find_assembler_lines", lambda *a: reads.append("lines") or lines(*a))
    live = SimpleNamespace(command=lambda *_a, **_k: "")
    attempt = ab._StandingProducerCensus(live, "nauvis", "player")
    with use_session_config(OperationSessionConfig(post_ac_finite_batch=True)):
        assert [ab._is_post_ac_finite_batch_item(live, "nauvis", "player", item, census=attempt)
                for item in ("pipe", "chemical-plant", "pipe-to-ground", "pipe")] == [False, True, False, False]
    assert reads == ["loans", "lines"]


@pytest.fixture
def parent_loan(census, monkeypatch):
    """A crafting post-AC pipe-to-ground loan (cell 5.5,5.5) whose next craft lacks pipe=10."""
    del census["pipe-to-ground"]
    loan = SimpleNamespace(target_item="pipe-to-ground", step_recipe="pipe-to-ground",
                           current_recipe="pipe-to-ground", machine_position=(5.5, 5.5))
    monkeypatch.setattr(ab, "active_bootstrap_loans", lambda *_a: (loan,))
    monkeypatch.setattr(ab, "_recipe_depends_on_fast_transport_belt", lambda *_a: False)
    monkeypatch.setattr(ab, "_emit_oil_kit_cap_if_armed", lambda *_a: None)
    monkeypatch.setattr(ab, "_transferable_or_available_stock", lambda *_a: {})
    monkeypatch.setattr(ab, "_rationed_mall_completion_target", lambda *_a: 8)
    monkeypatch.setattr(ab, "_unfunded_ladder_ingredient", lambda *_a: None)
    monkeypatch.setattr(ab, "_missing_rotating_input", lambda *_a, **_k: ("pipe", 10))
    calls: list = []
    monkeypatch.setattr(ab, "_restore_bootstrap_loan", lambda *_a, **_k: calls.append("restore"))
    attempt = ab._rationed_mall_batch
    monkeypatch.setattr(ab, "_rationed_mall_batch", lambda _c, _b, _s, _f, item, target, *_a, post_ac_fallback=False,
                        **_k: calls.append((item, target, post_ac_fallback)))

    def run(client):
        with use_session_config(OperationSessionConfig(post_ac_finite_batch=True)):
            with pytest.raises(ab.ProductionPrerequisiteDeferred) as deferred:
                attempt(client, object(), "nauvis", "player", "pipe-to-ground", 8, (0.0, 0.0), lambda _m: None,
                        post_ac_fallback=True)
        return deferred.value

    return run, calls


def test_recursive_post_ac_borrow_judges_the_prerequisite_before_restoring(parent_loan, census):
    run, calls = parent_loan
    live = SimpleNamespace(command=lambda *_a, **_k: "")
    # A standing pipe producer supplies the input: the parent keeps its cell, nothing is borrowed for pipe.
    kept = run(live)
    assert calls == [] and kept.code == "rotating_mall_prerequisite_wait"
    assert kept.details == {"target": "pipe-to-ground", "prerequisite": "pipe", "required": 10,
                            "standing_producers": 1}
    # No standing pipe producer: pipe is eligible itself, so the parent hands its cell over to a pipe batch.
    del census["pipe"]
    assert run(live).code == "rotating_mall_prerequisite_handoff"
    assert calls == ["restore", ("pipe", 10, True)]
    # No census (offline): pipe's static exclusion holds, so it is never routed into post-AC borrowing.
    calls.clear()
    assert run(object()).code == "rotating_mall_prerequisite_handoff"
    assert calls == ["restore", ("pipe", 10, False)]


def _forbidden(*_a, **_k):
    pytest.fail("a ladder preview or exposed rung must not build, loan or recurse")


def test_chemical_ladder_preview_reads_only_and_restores_rung_credit(monkeypatch):
    credit = {"pipe": {"stock": 100}}
    monkeypatch.setattr(ab, "_LADDER_CREDIT", credit)
    monkeypatch.setattr(ab, "_LADDER_CREDIT_ERRORS", {})

    def started(_c, _s, _f, rung):
        ab._LADDER_CREDIT[rung] = {"stock": 1, "placed": 0}
        return rung in {"pipe", "steel-plate"}

    monkeypatch.setattr(ab, "_chemical_capability_started", started)
    monkeypatch.setattr(ab, "_chemical_uses_rotating_batch", lambda *_a: True)
    for name in ("_start_bootstrap_loan", "ensure_produced", "build_mining_stage", "_restore_bootstrap_loan",
                 "_defer_steel_blocked_loan"):
        monkeypatch.setattr(ab, name, _forbidden)

    facts = ab.preview_chemical_ladder_next(object(), "nauvis", "player", "plastic-bar")
    assert {k: facts[k] for k in ("target_item", "rung", "ladder_index", "batch_target", "rotating_batch", "credit")} == {
        "target_item": "plastic-bar", "rung": "chemical-plant", "ladder_index": 2, "batch_target": 2,
        "rotating_batch": True, "credit": {"stock": 1, "placed": 0}}
    assert facts["predecessors"] == list(ab.CHEMICAL_BOOTSTRAP_LADDER[:6])
    assert credit == {"pipe": {"stock": 100}} and ab._LADDER_CREDIT is credit  # caches as found
    assert ab.preview_chemical_ladder_next(object(), "nauvis", "player", "steel-plate")["rung"] is None
    assert ab.preview_chemical_ladder_next(object(), "nauvis", "player", "iron-gear-wheel") == {
        "target_item": "iron-gear-wheel", "rung": None, "predecessors": []}


def test_exposed_rung_is_a_typed_deferral_and_every_ladder_outcome_names_its_rung(tmp_path, monkeypatch):
    monkeypatch.setattr(ab, "_missing_chemical_ladder_predecessor", lambda *_a: "chemical-plant")
    monkeypatch.setattr(ab, "_chemical_uses_rotating_batch", lambda *_a: False)
    calls: list[str] = []
    monkeypatch.setattr(ab, "_start_bootstrap_loan", lambda *_a, **_k: calls.append("loan") or "borrowed")
    monkeypatch.setattr(ab, "ensure_produced", lambda *_a, **_k: calls.append("recurse"))

    def step():
        ab._ensure_chemical_ladder_predecessor(object(), object(), "nauvis", "player", "plastic-bar", (0.0, 0.0),
                                               lambda _m: None)

    exposed = _session(tmp_path, "exposed", step, expose_chemical_ladder_rungs=True).run("probe")
    assert calls == []
    assert exposed["code"] == "chemical_rung_required" and exposed["state"] == "supply_wait"
    assert exposed["details"]["required"] == 2 and exposed["details"]["ladder_index"] == 2
    # Non-rotating and not held: only a producer that has run closes the rung, never stock at 2.
    assert exposed["details"]["completion"] == "capability" and exposed["details"]["rotating_batch"] is False
    assert (exposed["blocking_rung"], exposed["blocked_item"]) == ("chemical-plant", "plastic-bar")

    hidden = _session(tmp_path, "hidden", step).run("probe")  # default: the step recurses, the outcome names the rung
    assert calls == ["recurse"] and hidden["code"] == "chemical_capability_wait"
    assert (hidden["blocking_rung"], hidden["blocked_item"]) == ("chemical-plant", "plastic-bar")
    with use_session_config(EXPOSE_RUNGS), pytest.raises(ab.ProductionPrerequisiteDeferred):
        step()
    assert calls == ["recurse"]


def test_ops_menu_offers_the_required_rung_and_the_named_extend():
    slot = {"ok": True, "operation": "mall_slot", "params": {"item": "iron-gear-wheel"}}
    rung = {"ok": False, "operation": "produce", "params": {"item": "plastic-bar"}, "code": "chemical_rung_required",
            "details": {"target": "plastic-bar", "rung": "chemical-plant", "required": 2, "ladder_index": 2}}
    options = {o["option_id"]: o for o in compile_options(BOARD, [slot, rung])["options"]}
    plant = options["op.produce.chemical-plant"]
    assert plant["params"] == {"item": "chemical-plant", "stock_target": 2}
    assert plant["features"]["prerequisite_for"] == ["produce:plastic-bar"]
    assert plant["features"]["chemical_ladder_index"] == 2
    assert ladder_rungs(rung) == 2

    lifecycle = [{"ok": True, "operation": "starter", "params": {"recipe": plate}} for plate in BOARD_PLATES]
    lifecycle.append({"ok": True, "operation": "foundation", "params": {"recipe": "iron-plate"}})
    extend = {o["option_id"]: o for o in compile_options(BOARD, lifecycle)["options"]}["op.extend.iron-plate"]
    assert "needs_extend_for" not in extend["features"]  # the baseline menu is unchanged
    needs = {"ok": False, "operation": "produce", "params": {"item": "fast-transport-belt"}, "code": "needs_extend",
             "details": {"gate": "fast_belt_capacity", "extraction": "iron-plate", "family": "extend",
                         "target_item": "fast-transport-belt", "measured": 10, "required": 24}}
    extend = {o["option_id"]: o for o in compile_options(BOARD, [*lifecycle, needs])["options"]}["op.extend.iron-plate"]
    assert extend["features"]["needs_extend_for"] == ["fast-transport-belt"]


BOARD_PLATES = ("iron-plate", "copper-plate")
BOARD = {"needs": [{"item": plate, "condition": "unbuilt", "goal_required_per_s": 0.5} for plate in BOARD_PLATES]}
# The board already counts iron satisfied; the refused consumer's iron demand is not on it.
IRON_SATISFIED = {"needs": [{"item": "iron-plate", "condition": "satisfied", "goal_required_per_s": 0.5},
                            {"item": "copper-plate", "condition": "unbuilt", "goal_required_per_s": 0.5}]}
NEEDS_IRON_EXTEND = {"ok": False, "operation": "produce", "params": {"item": "fast-transport-belt"},
                     "code": "needs_extend",
                     "details": {"gate": "fast_belt_capacity", "extraction": "iron-plate", "family": "extend",
                                 "target_item": "fast-transport-belt", "measured": 10, "required": 24}}


def _started(*plates, foundation=False):
    results = [{"ok": True, "operation": "starter", "params": {"recipe": plate}} for plate in plates]
    if foundation:
        results.append({"ok": True, "operation": "foundation", "params": {"recipe": "iron-plate"}})
    return results


def _menu(board, results):
    return {o["option_id"]: o for o in compile_options(board, results)["options"]}


def test_a_satisfied_plate_keeps_the_extend_a_needs_extend_names():
    lifecycle = _started(*BOARD_PLATES, foundation=True)
    assert "op.extend.iron-plate" not in _menu(IRON_SATISFIED, lifecycle)  # baseline pruning is unchanged
    extend = _menu(IRON_SATISFIED, [*lifecycle, NEEDS_IRON_EXTEND])["op.extend.iron-plate"]
    assert extend["features"]["needs_extend_for"] == ["fast-transport-belt"]


def test_needs_extend_retires_after_named_remedy_succeeds_but_survives_earlier_steps():
    # Prerequisite starter and foundation steps keep an extend request active until extend itself succeeds.
    history = [*_started("iron-plate"), NEEDS_IRON_EXTEND]
    assert _menu(IRON_SATISFIED, history)["op.starter.copper-plate"]["features"]["needs_extend_for"] == ["fast-transport-belt"]
    history.append({"ok": True, "operation": "starter", "params": {"recipe": "copper-plate"}})
    assert _menu(IRON_SATISFIED, history)["op.foundation.iron-plate"]["features"]["needs_extend_for"] == ["fast-transport-belt"]
    history.append({"ok": True, "operation": "foundation", "params": {"recipe": "iron-plate"}})
    assert _menu(IRON_SATISFIED, history)["op.extend.iron-plate"]["features"]["needs_extend_for"] == ["fast-transport-belt"]
    # Once the named extend succeeds, the request retires so the consumer retries instead of looping extend.
    history.append({"ok": True, "operation": "extend", "params": {"recipe": "iron-plate"}})
    assert "op.extend.iron-plate" not in _menu(IRON_SATISFIED, history)
    # A fresh refusal after the extension re-arms the remedy.
    history.append(NEEDS_IRON_EXTEND)
    assert _menu(IRON_SATISFIED, history)["op.extend.iron-plate"]["features"]["needs_extend_for"] == ["fast-transport-belt"]


def test_a_premature_extend_surfaces_the_plates_next_legal_lifecycle_step():
    menu = _menu(IRON_SATISFIED, [*_started(*BOARD_PLATES), NEEDS_IRON_EXTEND])
    assert "op.extend.iron-plate" not in menu  # a starter-only plate cannot extend yet
    assert menu["op.foundation.iron-plate"]["features"]["needs_extend_for"] == ["fast-transport-belt"]
    # The iron foundation waits for every starter: the missing copper starter is the step that serves it.
    menu = _menu(IRON_SATISFIED, [*_started("iron-plate"), NEEDS_IRON_EXTEND])
    assert "op.foundation.iron-plate" not in menu
    assert menu["op.starter.copper-plate"]["features"]["needs_extend_for"] == ["fast-transport-belt"]


def test_a_stocked_capability_rung_stays_selectable_until_its_producer_runs():
    slot = {"ok": True, "operation": "mall_slot", "params": {"item": "iron-gear-wheel"}}

    def plant(completion):
        rung = {"ok": False, "operation": "produce", "params": {"item": "plastic-bar"},
                "code": "chemical_rung_required",
                "details": {"target": "plastic-bar", "rung": "chemical-plant", "required": 2, "ladder_index": 2,
                            "completion": completion}}
        return _menu_stocked(slot, rung).get("op.produce.chemical-plant")

    capability = plant("capability")
    assert capability["params"] == {"item": "chemical-plant", "stock_target": 2, "finite": False}
    assert plant("stock") is None  # a stock-credited rung closes at its batch target


def _menu_stocked(*results):
    return {o["option_id"]: o for o in compile_options(BOARD, list(results), stock={"chemical-plant": 2})["options"]}


@pytest.mark.parametrize("name, setting", [("ops-no-hidden-extend", "ops_no_hidden_extend_substitution"),
                                           ("ops-expose-chemical-rungs", "ops_expose_chemical_ladder_rungs")])
def test_boundary_variant_lever_reaches_the_session_scope(name, setting):
    settings, _, _ = apply(load_variant(ROOT / f"docs/rl/laya_variants/{name}.json"))
    assert getattr(settings, setting) is True
    lever = setting.removeprefix("ops_")
    session = DeterministicSession.__new__(DeterministicSession)
    assert getattr(session.config, lever) is False
    setattr(session, f"{lever}_enabled", True)
    assert session.config == OperationSessionConfig(**{lever: True})
    with use_session_config(session.config):
        assert ab._session_lever(lever) is True
    assert ab._session_lever(lever) is False
