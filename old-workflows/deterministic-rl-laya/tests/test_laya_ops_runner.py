# Path: tests/test_laya_ops_runner.py | Purpose: Protect Laya's loop over deterministic operations: options from the board and results, doc-rule choices, recorded outcomes.

import json

import pytest

from training.laya_guided_policy import GuidedPolicy
from training.laya_ops_runner import compile_options, plate_stages, run, shortages

BOARD = {"needs": [{"item": "iron-plate", "condition": "unbuilt", "goal_required_per_s": 0.5},
                   {"item": "copper-plate", "condition": "unbuilt", "goal_required_per_s": 0.5}]}
SHORT = {"ok": False, "operation": "foundation", "params": {"recipe": "iron-plate"}, "code": "material_shortage",
         "details": {"required": {"transport-belt": 126, "inserter": 4}, "available": {"inserter": 18}}}


def test_results_become_plate_stages_and_shortages():
    results = [{"ok": True, "operation": "starter", "params": {"recipe": "iron-plate"}}, SHORT]
    assert plate_stages(results) == {"iron-plate": "starter"}
    # No foundation while the copper starter is missing (a placed foundation would reserve its drills).
    assert "op.foundation.iron-plate" not in {o["option_id"] for o in compile_options(BOARD, results)["options"]}
    results.append({"ok": True, "operation": "starter", "params": {"recipe": "copper-plate"}})
    assert shortages(results) == {"transport-belt": 126}  # inserters are in stock
    menu = compile_options(BOARD, results + [{"ok": True, "operation": "mall_slot", "params": {"item": "iron-gear-wheel"}}])
    ids = {o["option_id"] for o in menu["options"]}
    assert {"op.foundation.iron-plate", "op.foundation.copper-plate", "op.produce.transport-belt", "wait.300"} <= ids
    # The tooling's lifecycle is a hard order: no starter twice.
    assert "op.starter.iron-plate" not in ids

    allocator = {"item": "transport-belt", "rejections": [{"reason": "claimed"}]}
    no_site = {"ok": False, "operation": "produce", "params": {"item": "transport-belt"},
               "code": "compact_mall_no_site", "details": {"allocator": allocator}}
    history = results + [{"ok": True, "operation": "mall_slot", "params": {"item": "iron-gear-wheel"}}, no_site]
    parked = compile_options(BOARD, history, compact_mall_retry_available=lambda facts: False)
    parked_ids = {o["option_id"] for o in parked["options"]}
    assert "op.produce.transport-belt" not in parked_ids
    assert "op.foundation.copper-plate" in parked_ids
    revised = compile_options(BOARD, history, compact_mall_retry_available=lambda facts: facts == allocator)
    retry, = [o for o in revised["options"] if o["option_id"] == "op.produce.transport-belt"]
    assert retry["features"]["compact_mall_retry_available"]

    # Seed 204101 passed the copper phase with a growth bill still held.
    copper = {"ok": True, "operation": "foundation", "params": {"recipe": "copper-plate"}}
    phase_c3 = {"needs": [{"item": "stone-brick", "condition": "short"}]}
    owner = "prepare_copper-plate_refinery_growth"
    projects = {owner: {"active": True, "state": "ready", "required": {"splitter": 2},
                        "reserved": {"splitter": 2}}}
    options = compile_options(phase_c3, results + [copper], construction_projects=projects)["options"]
    growth, = [o for o in options if o["option_id"] == "op.extend.copper-plate"]
    assert growth["features"]["reserved_growth_ready"]
    assert not growth["features"]["goal_need"]
    projects[owner].update(state="supply_wait", reserved={})
    options = compile_options(phase_c3, results + [copper], construction_projects=projects)["options"]
    assert all(o["option_id"] != "op.extend.copper-plate" for o in options)


class FakeWorld:
    root = None

    def __init__(self):
        self.tick = 1000

    def query(self):
        return {"tick": self.tick, "production": {}, "consumption": {}, "machines": [], "networks": {}, "ports": [],
                "resources": [], "recipes": {}}

    def advance(self, ticks):
        self.tick += ticks


class FakeSession:
    def __init__(self):
        self.calls = []

    def run(self, operation, **params):
        self.calls.append((operation, params))
        if operation == "foundation":
            return dict(SHORT, params=params)
        return {"ok": True, "operation": operation, "params": params}

    def close(self):
        pass


def test_loop_runs_operations_and_records_each_outcome(tmp_path):
    class OpsWorld(FakeWorld):
        queries = 0

        def query(self):
            raise AssertionError("deterministic ops must not request the geometry survey")

        def query_operations(self):
            self.queries += 1
            facts = super().query()
            del facts["resources"]
            return facts

    session = FakeSession()
    world = OpsWorld()
    summary = run(world, GuidedPolicy(3), journal=tmp_path / "journal.jsonl", decisions=6, measure_ticks=600,
                  seed=3, run_id="t", session=session)
    assert summary["decisions"] == 6 and session.calls and world.queries == 8
    timing = summary["decision_loop_timing"]
    assert timing["completed_decisions"] == 6 and timing["spans"]["observation"]["calls"] == 8
    ref = summary["runtime_components"]
    assert ref["state"] == "known"
    journal_rows = [json.loads(line) for line in (tmp_path / "journal.jsonl").read_text().splitlines()]
    assert journal_rows[0]["runtime_components"] == ref
    assert journal_rows[-1]["runtime_components"] == ref
    rows = [json.loads(l) for l in (tmp_path / "decision-states.jsonl").read_text().splitlines()]
    assert len(rows) == 6 and all("outcome" in r and "distribution" in r for r in rows)
    assert all(isinstance(r["needs"], list) and "goal_reserve" in r for r in rows)
    assert all({"draws", "power", "slot", "next_slot"} <= option.keys() for r in rows for option in r["options"])
    assert all("distribution" not in r["choice"] for r in rows)
    assert all(r["outcome"]["typed_outcome"]["version"] == 1 for r in rows)
    assert all(r["outcome"]["timing"]["observation_wall_seconds"] >= 0 for r in rows)


@pytest.mark.integration
def test_decision_loop_timing_accounts_for_writes_waits_and_early_exit(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from orchestrator import research_operations
    from training import laya_clean_runner, laya_ops_runner

    wall = cpu = 0

    def charge(seconds, cpu_seconds=0):
        nonlocal wall, cpu
        wall += seconds
        cpu += cpu_seconds

    monkeypatch.setattr(laya_ops_runner, "time", SimpleNamespace(monotonic=lambda: wall, thread_time=lambda: cpu))

    def charge_call(module, name, seconds, cpu_seconds=0):
        original = getattr(module, name)

        def measured(*args, **kwargs):
            charge(seconds, cpu_seconds)
            return original(*args, **kwargs)

        monkeypatch.setattr(module, name, measured)

    charge_call(laya_ops_runner, "_append", 7, 1)
    charge_call(laya_clean_runner, "_append", 11, 2)
    charge_call(laya_ops_runner, "compile_options", 3, 3)
    charge_call(FakeWorld, "query", 2)
    charge_call(FakeWorld, "advance", 20)
    charge_call(FakeSession, "run", 5, 2)

    def research_reports(*args, **kwargs):
        charge(4, 1)
        return {"error": "synthetic unavailable reports"}

    monkeypatch.setattr(research_operations, "collect_research_reports", research_reports)

    class FixedPolicy(GuidedPolicy):
        choices = iter(("op.reserve_steel_seed", "wait.300"))

        def choose(self, state, menu):
            charge(6, 3)
            selected = next(self.choices)
            return super().choose(state, {**menu, "options": [o for o in menu["options"] if o["option_id"] == selected]})

    session = FakeSession()
    session.bridge = object()
    journal = tmp_path / "journal.jsonl"
    result = run(FakeWorld(), FixedPolicy(3), journal=journal, decisions=3, measure_ticks=600,
                 seed=3, run_id="timing", session=session, emit=lambda _: charge(1, 1),
                 settings=laya_clean_runner.Settings(research_target="mining-productivity-4", max_game_ticks=1))
    assert result["stop"] == "window_timeout"
    timing = result["decision_loop_timing"]
    assert timing["attempts"] == 3 and timing["completed_decisions"] == 2 and timing["early_exits"] == 1
    assert timing["spans"] == {
        "research_reads": {"wall_seconds": 12, "calls": 3},
        "observation": {"wall_seconds": 10, "calls": 5},
        "menu": {"wall_seconds": 6, "calls": 2},
        "policy": {"wall_seconds": 12, "calls": 2},
        "operation": {"wall_seconds": 5, "calls": 1},
        "selected_wait": {"wall_seconds": 20, "calls": 1},
        "journal": {"wall_seconds": 43, "calls": 5},
    }
    assert timing["other_wall_seconds"] == 6
    assert timing["wall_seconds"] == 114
    assert timing["runner_thread_cpu_seconds"] == 30
    assert result["decision_timing"]["wall_seconds"] == 122
    assert result["decision_timing"]["decisions_per_wall_second"] == 2 / 122
    assert result["decision_timing"]["decisions_per_game_second"] == 2 * 60 / 300
    assert json.loads(journal.read_text().splitlines()[-1])["decision_loop_timing"] == timing
    rows = [json.loads(line) for line in journal.with_name("decision-states.jsonl").read_text().splitlines()]
    assert [r["outcome"]["timing"] for r in rows] == [
        {"policy_wall_seconds": 6, "operation_wall_seconds": 5, "observation_wall_seconds": 4,
         "model_client_seconds": None},
        {"policy_wall_seconds": 6, "operation_wall_seconds": 20, "observation_wall_seconds": 4,
         "model_client_seconds": None},
    ]

    skipped = run(FakeWorld(), FixedPolicy(3), journal=tmp_path / "skipped" / "journal.jsonl",
                  decisions=3, measure_ticks=600, seed=3, run_id="skipped", session=FakeSession(),
                  should_stop=lambda: True)
    assert skipped["stop"] == "stopped"
    assert skipped["decision_loop_timing"]["attempts"] == 0
    assert skipped["decision_loop_timing"]["wall_seconds"] == 0
    assert all(span["calls"] == 0 for span in skipped["decision_loop_timing"]["spans"].values())


def test_mall_slots_wait_for_their_plates_and_borrowing_for_slots():
    recipes = {"iron-plate": {"ingredients": [{"name": "iron-ore", "amount": 1}]},
               "copper-plate": {"ingredients": [{"name": "copper-ore", "amount": 1}]},
               "iron-gear-wheel": {"ingredients": [{"name": "iron-plate", "amount": 2}]},
               "copper-cable": {"ingredients": [{"name": "copper-plate", "amount": 1}]},
               "electronic-circuit": {"ingredients": [{"name": "iron-plate", "amount": 1}, {"name": "copper-cable", "amount": 3}]},
               "transport-belt": {"ingredients": [{"name": "iron-gear-wheel", "amount": 1}, {"name": "iron-plate", "amount": 1}]}}
    iron = [{"ok": True, "operation": "starter", "params": {"recipe": "iron-plate"}}, SHORT]  # copper not yet
    ids = {o["option_id"] for o in compile_options(BOARD, iron, recipes=recipes)["options"]}
    assert {"op.mall_slot.iron-gear-wheel", "op.mall_slot.transport-belt"} <= ids
    assert "op.mall_slot.copper-cable" not in ids and "op.mall_slot.electronic-circuit" not in ids  # no copper yet
    assert not any(i.startswith("op.produce.") for i in ids)  # nothing to borrow from yet
    gear = next(o for o in compile_options(BOARD, iron, recipes=recipes)["options"] if o["option_id"] == "op.mall_slot.iron-gear-wheel")
    assert gear["features"]["goal_need"]  # the iron foundation is blocked on materials: the mall serves the goal


def test_no_produce_for_items_whose_plate_has_no_starter_yet():
    recipes = {"iron-plate": {"ingredients": [{"name": "iron-ore", "amount": 1}]},
               "copper-plate": {"ingredients": [{"name": "copper-ore", "amount": 1}]},
               "splitter": {"ingredients": [{"name": "electronic-circuit", "amount": 5}, {"name": "iron-plate", "amount": 5}]},
               "electronic-circuit": {"ingredients": [{"name": "iron-plate", "amount": 1}, {"name": "copper-cable", "amount": 3}]},
               "copper-cable": {"ingredients": [{"name": "copper-plate", "amount": 1}]},
               "transport-belt": {"ingredients": [{"name": "iron-plate", "amount": 1}]}}
    short = dict(SHORT, details={"required": {"splitter": 3, "transport-belt": 10}, "available": {}})
    results = [{"ok": True, "operation": "starter", "params": {"recipe": "iron-plate"}}, short,
               {"ok": True, "operation": "mall_slot", "params": {"item": "transport-belt"}}]
    ids = {o["option_id"] for o in compile_options(BOARD, results, recipes=recipes)["options"]}
    assert "op.produce.transport-belt" in ids and "op.produce.splitter" not in ids  # splitter needs copper


def test_produce_asks_for_a_network_level_not_the_bare_shortage():
    # Live 2026-10-15: the stone starter needed 8 drills, the network held 6; asking for 2 gated the cell shut.
    starter = {"ok": False, "operation": "starter", "params": {"recipe": "stone-brick"}, "code": "material_shortage",
               "details": {"required": {"electric-mining-drill": 8}, "available": {"electric-mining-drill": 6}}}
    results = [{"ok": True, "operation": "mall_slot", "params": {"item": "iron-gear-wheel"}}, starter]
    options = compile_options(BOARD, results, stock={"electric-mining-drill": 6})["options"]
    drill = next(o for o in options if o["option_id"] == "op.produce.electric-mining-drill")
    assert drill["params"]["stock_target"] == 8 and drill["features"]["shortage"] == 2

    # A rail startup bill can ask for raw stone without an available stock producer.
    rail = {"ok": False, "operation": "produce", "params": {"item": "rail"},
            "code": "material_shortage",
            "details": {"required": {"stone": 1, "passive-provider-chest": 7}, "available": {}}}
    recipes = {"passive-provider-chest": {"ingredients": []}}
    menu = compile_options(BOARD, [results[0], rail], recipes=recipes)
    ids = {o["option_id"] for o in menu["options"]}
    assert menu["shortfalls"]["stone"] == 1
    assert "op.produce.stone" not in ids
    assert "op.produce.passive-provider-chest" in ids


def test_mall_side_shortages_are_kept_per_item_and_loans_count_as_progress():
    from training.laya_ops_runner import in_progress
    results = [{"ok": False, "operation": "mall_slot", "params": {"item": "electronic-circuit"}, "code": "material_shortage",
                "details": {"required": {"assembling-machine-1": 2}, "available": {}}},
               {"ok": False, "operation": "produce", "params": {"item": "inserter"}, "code": "material_shortage",
                "details": {"required": {"iron-gear-wheel": 5}, "available": {}}}]
    assert shortages(results) == {"assembling-machine-1": 2, "iron-gear-wheel": 5}
    assert in_progress("production_prerequisite_deferred") and not in_progress("material_shortage")


def test_retire_starter_is_offered_after_the_foundation_until_released():
    base = [{"ok": True, "operation": "starter", "params": {"recipe": p}} for p in ("iron-plate", "copper-plate")]
    base.append({"ok": True, "operation": "foundation", "params": {"recipe": "iron-plate"}})
    ids = {o["option_id"] for o in compile_options(BOARD, base)["options"]}
    assert {"op.extend.iron-plate", "op.retire_starter.iron-plate"} <= ids
    from training.laya_ops import receipt
    # Through the real receipt: a stringified result once crashed the next menu (live 2026-10-15).
    released = base + [receipt("retire_starter", {"recipe": "iron-plate"}, {"lifecycle": "released", "submitted": True})]
    assert "op.retire_starter.iron-plate" not in {o["option_id"] for o in compile_options(BOARD, released)["options"]}


def test_retirement_receipt_reports_a_submitted_unreleased_replacement_as_waiting():
    from orchestrator.operation_session import receipt
    from training.laya_operation_outcome import normalize
    from training.laya_ops_runner import operation_faults

    params = {"recipe": "iron-plate"}
    waiting = receipt("retire_starter", params, {"submitted": True, "lifecycle": "provisioning"})
    unsubmitted = receipt("retire_starter", params, {"submitted": False, "lifecycle": "provisioning"})
    completed = receipt("retire_starter", params, {"submitted": True, "lifecycle": "released"})

    assert waiting["ok"] is False and waiting["code"] == "retirement_pending"
    assert normalize(waiting)["state"] == "deferred"
    assert normalize(unsubmitted)["state"] == "unknown"
    assert normalize(completed)["state"] == "completed"
    counts = operation_faults([waiting, unsubmitted, completed])["event_counts"]
    assert counts == {"blocked": {"retirement_pending": 1}, "typed_fault": {"retirement_pending": 1},
                      "untyped_fault": {}}


def test_no_produce_for_items_nothing_can_make_yet():
    recipes = {"requester-chest": {"ingredients": [{"name": "electronic-circuit", "amount": 3},
                                                   {"name": "advanced-circuit", "amount": 1}]},
               "advanced-circuit": {"ingredients": [{"name": "plastic-bar", "amount": 2}, {"name": "copper-cable", "amount": 4}]},
               "plastic-bar": {"ingredients": [{"name": "petroleum-gas", "amount": 20}, {"name": "coal", "amount": 1}]},
               "electronic-circuit": {"ingredients": [{"name": "iron-plate", "amount": 1}, {"name": "copper-cable", "amount": 3}]},
               "copper-cable": {"ingredients": [{"name": "copper-plate", "amount": 1}]},
               "iron-plate": {"ingredients": [{"name": "iron-ore", "amount": 1}]},
               "copper-plate": {"ingredients": [{"name": "copper-ore", "amount": 1}]}}
    short = dict(SHORT, details={"required": {"requester-chest": 2, "electronic-circuit": 5}, "available": {}})
    results = [{"ok": True, "operation": "starter", "params": {"recipe": p}} for p in ("iron-plate", "copper-plate")]
    results += [short, {"ok": True, "operation": "mall_slot", "params": {"item": "copper-cable"}}]
    ids = {o["option_id"] for o in compile_options(BOARD, results, recipes=recipes)["options"]}
    assert "op.produce.electronic-circuit" in ids and "op.produce.requester-chest" not in ids


def test_failed_operations_are_not_retried_until_their_materials_change():
    from training.laya_ops_runner import unchanged_failures
    failed = dict(SHORT, stock_at={"transport-belt": 4, "inserter": 18})
    assert unchanged_failures([failed], {"transport-belt": 4, "inserter": 18}) == {("foundation", "iron-plate")}
    assert unchanged_failures([failed], {"transport-belt": 30, "inserter": 18}) == set()  # belts were made


def test_a_running_mall_batch_is_left_to_finish():
    results = [{"ok": True, "operation": "starter", "params": {"recipe": "iron-plate"}}, SHORT,
               {"ok": True, "operation": "mall_slot", "params": {"item": "iron-gear-wheel"}},
               {"ok": False, "operation": "produce", "params": {"item": "transport-belt"}, "code": "temporary_mall_batch"}]
    options = compile_options(BOARD, results)["options"]
    assert all(o["features"].get("batch_active") for o in options if o["family"] in ("produce", "mall_slot"))
    assert next(o for o in options if o["option_id"] == "wait.1800")["features"]["constructing"]


def test_laya_sees_its_recent_decisions():
    deferred = {"ok": False, "operation": "mall_slot", "params": {"item": "electronic-circuit"},
                "code": "rationed_mall_borrow_deferred"}
    starters = [{"ok": True, "operation": "starter", "params": {"recipe": p}, "code": "submitted"}
                for p in ("iron-plate", "copper-plate")]
    gear = {"ok": True, "operation": "mall_slot", "params": {"item": "iron-gear-wheel"}, "code": "producing"}
    wait = {"ok": True, "operation": "wait", "params": {"ticks": 300}}
    recipes = {"iron-plate": {"ingredients": [{"name": "iron-ore"}]}, "copper-plate": {"ingredients": [{"name": "copper-ore"}]},
               "iron-gear-wheel": {"ingredients": [{"name": "iron-plate"}]},
               "copper-cable": {"ingredients": [{"name": "copper-plate"}]},
               "electronic-circuit": {"ingredients": [{"name": "copper-cable"}, {"name": "iron-plate"}]}}
    results = starters + [gear, deferred, wait, deferred, wait, wait, wait]
    features = {o["option_id"]: o["features"] for o in compile_options(BOARD, results, recipes=recipes)["options"]}
    # The same deferral twice in a row (waits between do not break the streak), and six decisions without a build.
    assert features["op.mall_slot.electronic-circuit"]["repeat_fails"] == 2
    # Its last attempt only borrowed another cell; a slot never asked for has borrowed nothing.
    assert features["op.mall_slot.electronic-circuit"]["borrows"]
    assert not features["op.mall_slot.copper-cable"]["borrows"]
    assert not features["op.foundation.iron-plate"]["tried"]
    assert features["op.foundation.iron-plate"]["stuck"] and features["wait.300"]["stuck"]
    assert not features["op.foundation.iron-plate"]["after_success_same_family"]
    # Right after a successful mall slot, another mall slot follows through.
    follow = {o["option_id"]: o["features"] for o in compile_options(BOARD, starters + [gear], recipes=recipes)["options"]}
    assert follow["op.mall_slot.copper-cable"]["after_success_same_family"]


def test_brief_layers_goal_next_major_and_recent_within_budget():
    from training.laya_mission import PHASES
    from training.laya_ops_runner import brief
    starter = {"ok": True, "operation": "starter", "params": {"recipe": "iron-plate"}, "tick": 1600}
    stone = {"ok": False, "operation": "starter", "params": {"recipe": "stone-brick"}, "tick": 9000,
             "code": "material_shortage", "details": {"required": {"inserter": 7}, "available": {"inserter": 1}}}
    drill = {"ok": False, "operation": "produce", "params": {"item": "electric-mining-drill"}, "tick": 9100,
             "code": "rationed_mall_borrow_deferred"}
    board = {"needs": [{"item": "stone-brick", "measured_per_s": 0.0, "condition": "unbuilt"}]}
    text = brief([starter, stone, drill, drill, drill], board, PHASES[1], {"C0": 8000}, 1000,
                 {"mission.phase-goals-first", "mission.ops-history-no-repeat"})
    assert all(fact in text for fact in (
        "stone-brick", "material_shortage", "inserter", "rationed_mall_borrow_deferred",
        "mission.phase-goals-first", "mission.ops-history-no-repeat",
    ))
    assert "mission.serve-bottleneck" not in text
    # Prerequisite handoff receipts carry a scalar quantity rather than a bill.
    handoff = {"ok": False, "operation": "produce", "params": {"item": "electric-mining-drill"}, "tick": 9200,
               "code": "rotating_mall_prerequisite_handoff",
               "details": {"target": "electric-mining-drill", "prerequisite": "electronic-circuit", "required": 6}}
    rendered = brief([handoff], board, PHASES[1], {}, 1000)
    assert handoff["code"] in rendered and handoff["params"]["item"] in rendered
    many = [dict(drill, params={"item": f"item-{i}"}) for i in range(200)]
    assert len(brief([starter] * 300 + many, board, PHASES[1], {"C0": 8000}, 1000, limit=600)) <= 600
    # Dynamic research phase R1 is not in static PHASES; brief must render NOW without crashing on NEXT.
    r1_phase = {"phase_id": "R1", "name": "research_completion", "targets": {"automation-science-pack": 0.25}}
    r1_text = brief([starter], board, r1_phase, {"S1": 839739, "R1": 839739}, 1000)
    assert "R1" in r1_text and "automation-science-pack" in r1_text
    # The doc rules get what is left after the brief; hard rules always stay.
    from training.laya_ops_runner import fit_rules
    rules = [{"rule_id": "hard", "kind": "hard", "statement": "x" * 50}] + [
        {"rule_id": f"soft{i}", "kind": "soft", "statement": "y" * 100} for i in range(10)]
    kept = fit_rules(rules, "b" * 300, limit=700)
    assert rules[0] in kept and 1 < len(kept) < len(rules)


def test_receipts_say_whether_the_operation_finished():
    from training.laya_ops import receipt
    from training.laya_ops_runner import repeat_fails, since_build
    # ensure_produced returns None after building one missing stage: progress, not a standing producer.
    step = receipt("mall_slot", {"item": "electronic-circuit"}, None)
    assert (step["ok"], step["code"]) == (False, "prerequisite_advanced")
    assert receipt("mall_slot", {"item": "electronic-circuit"}, (45.5, 38.5))["code"] == "producing"
    assert receipt("foundation", {"recipe": "iron-plate"}, (1, 2))["code"] == "submitted"
    fence = receipt("reserve_steel_seed", {}, {"ok": True, "code": "reserved"})
    assert fence["ok"] and fence["code"] == "reserved"
    # A stage built toward the slot keeps the slot on the menu, retried after a wait.
    starters = [receipt("starter", {"recipe": p}, (0, 0)) for p in ("iron-plate", "copper-plate")]
    recipes = {"iron-plate": {"ingredients": [{"name": "iron-ore"}]}, "copper-plate": {"ingredients": [{"name": "copper-ore"}]},
               "copper-cable": {"ingredients": [{"name": "copper-plate"}]},
               "electronic-circuit": {"ingredients": [{"name": "copper-cable"}, {"name": "iron-plate"}]}}
    options = {o["option_id"]: o for o in compile_options(BOARD, starters + [step], tick=0, recipes=recipes)["options"]}
    assert options["op.mall_slot.electronic-circuit"]["features"]["waiting"]
    # Successes are not a failure streak; a reservation is not a build.
    produced = receipt("produce", {"item": "x"}, (0, 0))
    assert repeat_fails([produced, produced], ("produce", "x")) == 0
    assert since_build(starters + [fence]) == 1 and since_build(starters + [step]) == 0


def test_options_carry_known_bills_and_lent_cells():
    from training.laya_ops_runner import brief, with_economics
    starters = [{"ok": True, "operation": "starter", "params": {"recipe": p}, "code": "submitted"}
                for p in ("iron-plate", "copper-plate")]
    gear = {"ok": True, "operation": "mall_slot", "params": {"item": "iron-gear-wheel"}, "code": "producing"}
    results = starters + [gear, SHORT]
    economics = {"projects": {"paired_mall_inserter": {"state": "supply_wait", "reserved": {"inserter": 1},
                                                       "missing": {"electronic-circuit": 1, "inserter": 6}}},
                 "loans": [{"lender": "transport-belt", "making": "electric-mining-drill", "target": 2}]}
    menu = with_economics(compile_options(BOARD, results), results, economics)
    options = {o["option_id"]: o for o in menu["options"]}
    # The iron foundation reported its bill when short; the copper one has never said: unknown, not free.
    assert options["op.foundation.iron-plate"]["bill"] == {"transport-belt": 126, "inserter": 4}
    assert options["op.foundation.iron-plate"]["features"]["bill_known"]
    assert not options["op.foundation.copper-plate"]["features"]["bill_known"]
    assert options["op.produce.transport-belt"]["features"]["cell_lent"]  # its cell is making drills
    unknown = with_economics(compile_options(BOARD, results), results, {"projects": {}, "loans": None})
    assert next(o for o in unknown["options"] if o["family"] == "produce")["features"]["cell_lent"] is None
    text = brief(results, None, None, {}, 0, economics=economics)
    assert all(fact in text for fact in ("electric-mining-drill", "paired_mall_inserter", "supply_wait", "electronic-circuit"))


def _gear_world(gear_status="working", stock=0):
    recipes = {"iron-gear-wheel": {"ingredients": [{"name": "iron-plate", "amount": 2}]},
               "inserter": {"ingredients": [{"name": "iron-gear-wheel", "amount": 1}]}}
    machines = [{"name": "assembling-machine-1", "recipe": "iron-gear-wheel", "status": gear_status},
                {"name": "assembling-machine-1", "recipe": "inserter", "status": "item_ingredient_shortage"}]
    return recipes, machines, {"iron-gear-wheel": stock}


def test_a_flat_out_gear_producer_with_starved_consumers_offers_growth():
    # Live 2026-10-15: one gear AM1 at ~0.97/s behind every belt, inserter and drill; network gears 0.
    recipes, machines, stock = _gear_world()
    grow = lambda results=(), **world: [o for o in compile_options(
        BOARD, list(results), recipes=recipes, stock=world.get("stock", stock), machines=world.get("machines", machines),
        growable=("iron-gear-wheel",))["options"] if o["family"] == "grow"]
    (option,) = grow()
    assert option["params"] == {"item": "iron-gear-wheel", "machines": 1}
    assert not grow(stock={"iron-gear-wheel": 400})  # stocked: the producer is not the limit
    assert not grow(machines=_gear_world("disabled_by_control_behavior")[1])  # capped, not saturated
    asked = {"ok": False, "operation": "grow", "params": {"item": "iron-gear-wheel", "machines": 1},
             "code": "prerequisite_advanced"}
    assert not grow([asked])  # already asked to grow from 1; wait for that cell


def test_a_restarted_controller_inherits_only_lifecycle_receipts(tmp_path):
    from training.laya_ops_runner import lifecycle_receipts, plate_stages
    def record(family, params, ok, code):
        return json.dumps({"choice": {"option_id": "x"}, "options": [{"option_id": "x", "family": family, "params": params}],
                           "outcome": {"ok": ok, "code": code, "result": None}, "tick": 1})
    states = tmp_path / "decision-states.jsonl"
    states.write_text("\n".join([record("starter", {"recipe": "iron-plate"}, True, "submitted"),
                                 record("foundation", {"recipe": "iron-plate"}, True, "submitted"),
                                 record("produce", {"item": "inserter", "stock_target": 9}, True, "producing"),
                                 record("foundation", {"recipe": "copper-plate"}, False, "material_shortage")]))
    carried = lifecycle_receipts(states)
    assert [r["operation"] for r in carried] == ["starter", "foundation"]
    assert plate_stages(carried) == {"iron-plate": "foundation"}


def test_a_produce_level_is_fixed_at_failure_time_and_dropped_once_covered():
    # Live 2026-10-15: a stale "splitter short 1" read off today's stock made one splitter per loan up to 158.
    blocked = {"ok": False, "operation": "retire_starter", "params": {"recipe": "iron-plate"},
               "code": "material_shortage", "stock_at": {"splitter": 0},
               "details": {"required": {"splitter": 1}, "available": {}}}
    results = [{"ok": True, "operation": "mall_slot", "params": {"item": "iron-gear-wheel"}}, blocked]
    produce = lambda have: [o for o in compile_options(BOARD, results, stock={"splitter": have})["options"]
                            if o["option_id"] == "op.produce.splitter"]
    (option,) = produce(0)
    assert option["params"]["stock_target"] == 1
    assert not produce(157)  # made since the failure: retry the blocked operation instead


def test_starter_retirement_stays_on_the_menu_after_the_plate_goal_is_met():
    # Live 2026-10-15: in C4 the board held only plastic and the iron starter was never retired.
    built = [{"ok": True, "operation": op, "params": {"recipe": "iron-plate"}} for op in ("starter", "foundation")]
    met = {"needs": [{"item": "plastic-bar", "condition": "recipe_unavailable", "goal_required_per_s": 0.5}]}
    ids = {o["option_id"] for o in compile_options(met, built)["options"]}
    assert "op.retire_starter.iron-plate" in ids and "op.extend.iron-plate" not in ids


def test_an_unbuildable_district_is_not_waiting_and_counts_toward_a_stop():
    from training.laya_ops_runner import in_progress, repeat_fails
    # Bots are still building: a wait. An exhausted district has nothing under construction.
    assert in_progress("pending_system_construction")
    assert not in_progress("district_expansion_unbuildable")
    refused = [{"ok": False, "operation": "extend", "params": {"recipe": "copper-plate"}, "tick": tick,
                "code": "district_expansion_unbuildable"} for tick in (1000, 2000, 3000)]
    assert repeat_fails(refused, ("extend", "copper-plate")) == 3


def test_a_plate_system_still_constructing_is_waiting_until_its_retry_horizon():
    from training.laya_ops import receipt
    built = [receipt(op, {"recipe": p}, (0, 0)) for op in ("starter", "foundation") for p in ("iron-plate", "copper-plate")]
    refused = {"ok": False, "operation": "extend", "params": {"recipe": "copper-plate"}, "tick": 1000,
               "code": "pending_system_construction"}
    def menu(tick):
        return {o["option_id"]: o for o in compile_options(BOARD, built + [refused], tick=tick)["options"]}
    # Bots are building the copper system: the extend is a wait, and waiting is the constructive choice.
    assert menu(1600)["op.extend.copper-plate"]["features"]["waiting"]
    assert menu(1600)["wait.300"]["features"]["constructing"]
    # After the retry horizon the extend is worth asking again.
    assert not menu(1000 + 1800)["op.extend.copper-plate"]["features"]["waiting"]


class _ClockWorld(FakeWorld):
    """Game time passes between observations; nothing else in the world changes."""

    def query(self):
        self.tick += 300
        return super().query()


class _BatchSession(FakeSession):
    def __init__(self, step):
        super().__init__()
        self.count, self.step = 100, step

    def active_batch_crafts(self):
        self.count += self.step
        return {("copper-cable", "pipe", "pipe", 33.5, 45.5): self.count}


def test_an_advancing_batch_survives_the_stall_detector_and_an_unchanged_one_does_not(tmp_path, monkeypatch):
    # batch-20261017-day pipe-300-s76401: pipe crafts 240 -> 278 of 300, then STALLED 5 s later.
    import training.laya_ops_runner as runner
    from training.laya_ops_runner import batch_advanced
    monkeypatch.setattr(runner, "STALL_TICKS", 1500)
    assert not batch_advanced({}, {("a",): 5}) and not batch_advanced({("a",): 5}, {("a",): 5})
    assert batch_advanced({("a",): 5}, {("a",): 6})
    stop = lambda step: run(_ClockWorld(), GuidedPolicy(3), journal=tmp_path / f"j{step}.jsonl", decisions=20,
                            measure_ticks=600, seed=3, run_id=f"t{step}", session=_BatchSession(step))["stop"]
    assert stop(step=4) == "decision_budget"  # crafting toward its bill: not stalled
    assert stop(step=0) == "stalled"  # an unchanged batch keeps nothing alive


class _NetworkSession(FakeSession):
    def __init__(self, counts):
        super().__init__()
        self.counts = iter(counts)

    def built_network(self):
        return next(self.counts, None)


def test_poles_and_roboports_chained_to_a_far_site_survive_the_stall_detector(tmp_path, monkeypatch):
    # laya-c6a-20261019 facts-s77605: roboports chained toward coal at (-334.5, 12.5), outside the facts'
    # bounds, one hop per decision -- then STALLED. Demolish/rebuild (40 -> 30 -> 40) is not progress.
    import training.laya_ops_runner as runner
    monkeypatch.setattr(runner, "STALL_TICKS", 1500)
    stop = lambda name, counts: run(_ClockWorld(), GuidedPolicy(3), journal=tmp_path / f"{name}.jsonl", decisions=20,
                                    measure_ticks=600, seed=3, run_id=name, session=_NetworkSession(counts))["stop"]
    assert stop("chain", range(40, 80, 2)) == "decision_budget"
    assert stop("cycle", [40, 30, 40] * 7) == "stalled"
    assert stop("unreadable", []) == "stalled"


class _LadderSession(FakeSession):
    """Every operation reports the chemical-ladder rung the tooling waits at next."""

    def __init__(self, rungs):
        super().__init__()
        self.rungs = iter(rungs)

    def run(self, operation, **params):
        self.calls.append((operation, params))
        return {"ok": False, "operation": operation, "params": params, "code": "chemical_capability_batch",
                "details": {"target": "plastic-bar", "rung": next(self.rungs, "pipe"), "required_stock": 1}}


def test_a_completed_ladder_rung_survives_the_stall_detector_and_a_remade_one_does_not(tmp_path, monkeypatch):
    # laya-c7 netstall-s78004 stalled in the decision that delivered its pumpjack rung: each rung loan finished
    # inside one decision, so no batch counter was ever seen rising. pipe <-> chemical-plant is make-then-consume.
    import training.laya_ops_runner as runner
    monkeypatch.setattr(runner, "STALL_TICKS", 1500)
    ladder = ("pipe", "steel-plate", "chemical-plant", "oil-refinery", "offshore-pump", "pumpjack", "plastic-bar",
              "advanced-circuit", "sulfur", "sulfuric-acid")
    stop = lambda name, rungs: run(_ClockWorld(), GuidedPolicy(3), journal=tmp_path / f"{name}.jsonl",
                                   decisions=8, measure_ticks=600, seed=3, run_id=name,
                                   session=_LadderSession(rungs))["stop"]
    assert stop("climb", ladder) == "decision_budget"
    assert stop("cycle", ["pipe", "chemical-plant"] * 10) == "stalled"


def test_busy_progress_without_a_new_phase_or_acceptance_stops_on_the_phase_budget(tmp_path, monkeypatch):
    # laya-c7 netstall-s78045: 1,505 decisions over ~430k ticks at C0, every check finding some "progress".
    import training.laya_ops_runner as runner
    monkeypatch.setattr(runner, "PHASE_BUDGET_TICKS", 6000)
    summary = run(_ClockWorld(), GuidedPolicy(3), journal=tmp_path / "j.jsonl", decisions=40, measure_ticks=600,
                  seed=3, run_id="t", session=_BatchSession(4))
    assert summary["stop"] == "phase_budget" and summary["decisions"] < 40

def test_named_prerequisites_are_choices_outside_the_phase_alongside_all_shortages():
    # Day control-s76403 handed one chest off to plastic 125 times in C2 without a plastic choice.
    handoff = {"ok": False, "operation": "produce", "params": {"item": "passive-provider-chest"},
               "code": "chemical_capability_handoff", "details": {"rung": "plastic-bar"}}
    results = [{"ok": True, "operation": "mall_slot", "params": {"item": "iron-gear-wheel"}},
               dict(SHORT, details={"required": {f"part-{n}": 100 for n in range(5)}}), handoff]
    options = {o["option_id"]: o for o in compile_options(BOARD, results)["options"]}
    plastic = options["op.produce.plastic-bar"]
    assert plastic["params"] == {"item": "plastic-bar", "stock_target": 1, "finite": False}
    assert plastic["features"]["prerequisite_for"] == ["produce:passive-provider-chest"]
    assert {o["product"] for o in options.values() if o["family"] == "produce"} == {
        "plastic-bar", *(f"part-{n}" for n in range(5))}
    # The parent's new result supersedes its handoff, so old prerequisites cannot accumulate forever.
    results.append(dict(handoff, ok=True, code="producing", details=None))
    assert "op.produce.plastic-bar" not in {o["option_id"] for o in compile_options(BOARD, results)["options"]}


def test_named_quantity_is_an_absolute_target_and_deduplicates_other_demand():
    handoff = {"ok": False, "operation": "produce", "params": {"item": "inserter"},
               "code": "rotating_mall_prerequisite_handoff",
               "details": {"prerequisite": "electronic-circuit", "required": 6}}
    slot = {"ok": True, "operation": "mall_slot", "params": {"item": "iron-gear-wheel"}}
    def produce(stock):
        return [o for o in compile_options(BOARD, [slot, handoff], stock=stock)["options"]
                if o["option_id"] == "op.produce.electronic-circuit"]
    assert produce({"electronic-circuit": 2})[0]["params"]["stock_target"] == 6
    assert not produce({"electronic-circuit": 6})


def test_goal_production_requires_an_enabled_recipe_and_preserves_plate_lifecycle():
    board = {"needs": [{"item": "plastic-bar", "condition": "recipe_unavailable", "goal_required_per_s": .5}]}
    def ids(enabled):
        return {o["option_id"] for o in compile_options(board, [], enabled_recipes=enabled)["options"]}
    assert "op.produce.plastic-bar" in ids({"plastic-bar": True})
    assert "op.produce.plastic-bar" not in ids({})
    assert "op.produce.iron-plate" not in {o["option_id"] for o in compile_options(
        BOARD, [], enabled_recipes={"iron-plate": True})["options"]}


def test_runner_queries_goal_and_new_prerequisite_facts_before_the_next_choice(tmp_path):
    class DemandWorld(FakeWorld):
        def query(self):
            return {**super().query(), "queried": list(self.extra_recipes)}

    class HandoffSession(FakeSession):
        def run(self, operation, **params):
            return {"ok": False, "operation": operation, "params": params,
                    "code": "chemical_capability_handoff", "details": {"rung": "audit-part"}}

    class Policy:
        authority = "test"
        def choose(self, state, menu):
            if world.tick == 1000:
                world.tick += 1
            else:
                assert "audit-part" in world.extra_recipes
            assert "plastic-bar" in world.extra_recipes  # mission data, even before C4
            option = next(o for o in menu["options"] if o["family"] != "wait")
            return {**option, "probability": 1., "rules": [], "distribution": []}

    world = DemandWorld()
    run(world, Policy(), journal=tmp_path / "journal.jsonl", decisions=2, measure_ticks=600,
        seed=3, run_id="facts", session=HandoffSession())


def test_selected_bill_exposes_missing_work_without_failure_and_retires_its_old_shortage():
    from training.laya_ops_runner import recipe_demand
    slot = {"ok": True, "operation": "mall_slot", "params": {"item": "iron-gear-wheel"}}
    bill = {"complete": False, "remaining": {"pipe-to-ground": 7}, "missing": {"pipe-to-ground": 3},
            "stock_levels": {"pipe-to-ground": 7}, "replaces_shortage_stages": ["chemical_packet"]}
    def menu(results, tx):
        return {o["option_id"]: o for o in compile_options(BOARD, results, transactions={"oil": tx})["options"]}
    option = menu([slot], bill)["op.produce.pipe-to-ground"]
    assert option["params"]["stock_target"] == 7 and option["features"]["transactions"] == ["oil"]
    assert "pipe-to-ground" in recipe_demand([], {"transactions": {"oil": bill}})
    old = dict(SHORT, details={"stage": "chemical_packet", "required": {"pipe-to-ground": 12}, "available": {}})
    done = dict(bill, remaining={}, missing={}, stock_levels={})
    assert "op.produce.pipe-to-ground" not in menu([slot, old], done)
    # An unreadable transaction cannot erase the last known shortage; another consumer keeps its own bill.
    assert "op.produce.pipe-to-ground" in menu([slot, old], {"error": "survey failed"})
    other = dict(old, details={**old["details"], "stage": "other_packet"})
    assert "op.produce.pipe-to-ground" in menu([slot, other], done)


def test_required_construction_delivery_is_progress_but_rebuild_cycles_are_bounded(tmp_path, monkeypatch):
    import training.laya_ops_runner as runner
    monkeypatch.setattr(runner, "STALL_TICKS", 1500)
    class Deliveries(FakeSession):
        def __init__(self, cycling):
            super().__init__()
            self.count, self.cycling = 0, cycling
        def material_transactions(self):
            self.count = (1 - self.count) if self.cycling else self.count + 1
            return {"test": {"intent_sha256": "fixed", "installed": {"pipe": self.count}}}
    for cycling in (False, True):
        summary = run(_ClockWorld(), GuidedPolicy(3), journal=tmp_path / f"{cycling}.jsonl", decisions=20,
                      measure_ticks=600, seed=3, run_id="delivery", session=Deliveries(cycling))
        assert summary["stop"] == ("stalled" if cycling else "decision_budget")


def test_owned_science_feedstock_installs_reset_stall_guard_without_false_progress(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from orchestrator import live_base, science_feedstocks as feed
    from training.laya_clean_runner import Settings
    import training.laya_ops_runner as runner

    monkeypatch.setattr(runner, "STALL_TICKS", 1500)

    def _run_case(name, install_schedule):
        script_output = tmp_path / name / "script-output"
        path = script_output / "science-feedstocks" / f"ep-{name}" / "nauvis-player.json"
        path.parent.mkdir(parents=True)
        record = {"version": 1, "episode_id": f"ep-{name}", "surface": "nauvis", "force": "player", "sources": {}}
        for index in range(12):
            consumer = f"stage-{index}"
            manifest = feed._manifest("coal", consumer, (20.5 * 2 * index + 0.5, 0.5), "east", [])
            record["sources"][feed._key("coal", consumer)] = {"manifest": manifest, "sha256": feed.plan_sha256(manifest)}
        path.write_text(json.dumps(record))
        targets = [(a["entity"], feed._position(a))
                   for entry in record["sources"].values() for a in entry["manifest"]["plan"]["phases"][0]["actions"]]
        step = {"n": 0}
        class FeedstockSession(FakeSession):
            client = object()
            bridge = SimpleNamespace(episode_id=f"ep-{name}", script_output=script_output)
            def run(self, operation, **params):
                step["n"] += 1
                return {"ok": False, "operation": operation, "params": params,
                        "code": "science_source_construction", "state": "constructing"}
        class StepWorld(_ClockWorld):
            def advance(self, ticks):
                step["n"] += 1
                super().advance(ticks)
        def states(_client, _surface, _force, placements):
            count = install_schedule[min(step["n"], len(install_schedule) - 1)]
            built = set(targets[:count])
            return {p: "installed" if p in built else "pending" for p in placements}
        monkeypatch.setattr(live_base, "construction_entity_states", states)
        return run(StepWorld(), GuidedPolicy(3), journal=tmp_path / f"{name}.jsonl", decisions=12,
                   measure_ticks=600, seed=3, run_id=name, session=FeedstockSession(),
                   settings=Settings(ops_dedicated_science_lines=True))

    assert _run_case("progress", list(range(0, 24, 2)))["stop"] == "decision_budget"
    assert _run_case("ghosts_only", [0] * 15)["stop"] == "stalled"
    assert _run_case("unchanged", [5] * 15)["stop"] == "stalled"
    assert _run_case("rebuild_cycle", [5, 5, 2, 5, 2, 5, 2, 5, 2, 5, 2, 5])["stop"] == "stalled"


def test_selected_parent_option_carries_its_current_owned_bill():
    from training.laya_ops_runner import with_economics
    board = {"needs": [{"item": "plastic-bar", "condition": "unbuilt", "goal_required_per_s": .5}]}
    tx = {"target_item": "plastic-bar", "remaining": {"pipe": 2}, "missing": {}, "stock_levels": {},
          "complete": False, "replaces_shortage_stages": ["chemical_packet"]}
    old = {"ok": False, "operation": "produce", "params": {"item": "plastic-bar"}, "code": "material_shortage",
           "details": {"stage": "chemical_packet", "required": {"pipe": 10}, "available": {}}}
    def option():
        menu = compile_options(board, [old], enabled_recipes={"plastic-bar": True}, transactions={"oil": tx})
        return next(o for o in with_economics(menu, [old], {"transactions": {"oil": tx}})["options"]
                    if o["option_id"] == "op.produce.plastic-bar")
    assert option()["bill"] == {"pipe": 2} and option()["bill_owner"] == "oil"
    tx["remaining"] = {}
    assert option()["bill"] == {} and option()["features"]["bill_known"]  # Known paid material bill, service still pending.


def test_named_prerequisites_and_their_bill_items_inherit_the_consumers_goal():
    blocked = dict(SHORT, details={"required": {"passive-provider-chest": 1}, "available": {}})
    handoff = {"ok": False, "operation": "produce", "params": {"item": "passive-provider-chest"},
               "code": "chemical_capability_handoff", "details": {"rung": "plastic-bar"}}
    slot = {"ok": True, "operation": "mall_slot", "params": {"item": "iron-gear-wheel"}}
    tx = {"target_item": "plastic-bar", "missing": {"pipe": 4}, "stock_levels": {"pipe": 4}}
    options = {o["option_id"]: o for o in compile_options(BOARD, [slot, blocked, handoff],
                                                         transactions={"oil": tx})["options"]}
    assert options["op.produce.plastic-bar"]["features"]["goal_need"]
    assert options["op.produce.pipe"]["features"]["goal_need"]


def test_a_fluid_starved_or_unreleased_goal_item_keeps_its_capability_choice():
    # Cohort 7: plastic machines stood, flipped to input_starved on petroleum, and the menu went wait-only.
    def board(statuses):
        return {"needs": [{"item": "plastic-bar", "condition": "input_starved", "goal_required_per_s": .5,
                           "status_counts": statuses}]}
    fluid, solid = board({"fluid_ingredient_shortage": 2}), board({"item_ingredient_shortage": 2})
    oil = {"target_item": "plastic-bar", "complete": False, "missing": {},
           "packets_pending": ["chemical_crude_pipeline", "chemical_plastic_petroleum_pipeline"]}
    def menu(board, results=(), tx=None):
        return {o["option_id"]: o for o in compile_options(board, list(results), enabled_recipes={"plastic-bar": True},
                                                           transactions=tx)["options"]}
    plastic = menu(fluid, tx={"opening_oil": oil})["op.produce.plastic-bar"]
    assert plastic["params"]["finite"] is False and plastic["features"]["packets_pending"] == 2
    assert "packets_pending" not in menu(fluid)["op.produce.plastic-bar"]["features"]
    # Solid starvation is unchanged, unless the item's own packets are still unreleased.
    assert "op.produce.plastic-bar" not in menu(solid)
    assert "op.produce.plastic-bar" not in menu(solid, tx={"opening_oil": dict(oil, packets_pending=[])})
    assert "op.produce.plastic-bar" in menu(solid, tx={"opening_oil": oil})
    # A re-pick that changes nothing is visible as no progress.
    stalled = {"ok": False, "operation": "produce", "params": {"item": "plastic-bar"}, "code": "stuck",
               "message": "petroleum-gas route blocked"}
    again = menu(fluid, [stalled, stalled])["op.produce.plastic-bar"]["features"]
    assert again["no_progress"] == 2 and again["last_code"] == "stuck"


def test_the_brief_counts_unreleased_chemical_packets():
    from training.laya_ops_runner import brief
    economics = {"transactions": {"opening_oil": {"remaining": {}, "missing": {}, "packets_pending": ["a", "b"]}}}
    measured = brief([], None, None, {}, 0, economics=economics)
    economics["transactions"]["opening_oil"]["packets_pending"] = None
    unknown = brief([], None, None, {}, 0, economics=economics)
    assert measured != unknown


class _RegressingSession(FakeSession):
    """C2 passes on the first sample, then fails; the latch keeps reporting it as reached."""

    def __init__(self):
        super().__init__()
        self.calls = 0

    def acceptance(self):
        self.calls += 1
        self.acceptance_fresh = {"C2": "passed" if self.calls == 1 else "failed"}
        return {"C2": "passed"}


def test_summary_final_acceptance_shows_a_regression_the_latch_hides(tmp_path):
    summary = run(FakeWorld(), GuidedPolicy(3), journal=tmp_path / "j.jsonl", decisions=3, measure_ticks=600,
                  seed=3, run_id="regress", session=_RegressingSession())
    assert summary["accepted_ever"] == ["C2"] and summary["accepted_final"] == []
    rows = [json.loads(line) for line in (tmp_path / "j.jsonl").read_text().splitlines()]
    assert [r["fresh"]["C2"] for r in rows if r.get("event") == "acceptance"][:2] == ["passed", "failed"]


def test_an_observed_ready_foundation_offers_its_starter_retirement_after_a_wait_outcome():
    # Live C12 ref-s79400: the copper foundation returned roboport_coverage_construction_wait, bots finished it,
    # deterministic C2 saw it ready, but the menu still thought copper was at "starter": with copper satisfied it
    # offered nothing for copper, so the starter was never retired (30 of 111 never-C2 runs had this shape).
    board = {"needs": [{"item": "iron-plate", "condition": "unbuilt", "goal_required_per_s": 0.5},
                       {"item": "copper-plate", "condition": "satisfied", "goal_required_per_s": 0.5}]}
    results = [{"ok": True, "operation": "starter", "params": {"recipe": p}} for p in ("iron-plate", "copper-plate")]
    results.append({"ok": False, "operation": "foundation", "params": {"recipe": "copper-plate"},
                    "code": "roboport_coverage_construction_wait"})
    ids = lambda **kw: {o["option_id"] for o in compile_options(board, results, **kw)["options"]}
    assert not any(i.endswith(".copper-plate") for i in ids())
    assert "op.retire_starter.copper-plate" in ids(foundations={"copper-plate": True})
    # Unknown or not-ready observations never invent a foundation.
    assert not any(i.endswith(".copper-plate") for i in ids(foundations={"copper-plate": None}))
    assert not any(i.endswith(".copper-plate") for i in ids(foundations={"copper-plate": False}))


@pytest.mark.integration
@pytest.mark.parametrize("family,variant,code", [
    ("rocket_feed", "ops-rocket-feed", "rocket_feed_available"),
    ("platform_starter_launch", "ops-platform-starter-launch", "platform_launch_available"),
    ("platform_collector", "ops-platform-collector", "collector_launch_available"),
])
def test_rocket_progression_variants_offer_the_shared_operation(tmp_path, family, variant, code):
    from orchestrator.rocket_feed import _construction_plan
    from training.laya_variants import apply, load_variant

    class Session(FakeSession):
        def rocket_feed_observation(self):
            assert self.rocket_feed_enabled
            feeds = [{"position": {"x": .5, "y": -4.5}, "direction": "north", "source": 8}]
            return {"tick": 1000, "silos": [{
                "unit": 7, "code": "rocket_feed_available", "selection": "live-selection",
                "plan": _construction_plan(feeds), "feeds": [[.5, -4.5, "north", 8]],
                "missing": {"rocket-fuel": 1},
            }]}

        def platform_starter_launch_observation(self):
            assert self.platform_starter_launch_enabled
            return {"tick": 1000, "silos": [{"unit": 7, "code": "platform_launch_available"}]}

        def platform_collector_observation(self):
            assert self.platform_collector_enabled
            return {"tick": 1000, "targets": [
                {"platform_index": 1, "hub_unit": 8, "silo_unit": 7, "code": "collector_launch_available"},
                {"platform_index": 2, "hub_unit": 9, "silo_unit": 10, "code": "collector_shipment_in_transit"},
            ]}

    class ChooseFeed(GuidedPolicy):
        def choose(self, state, menu):
            rows = "targets" if family == "platform_collector" else "silos"
            assert state["observation_digest"][family][rows][0]["code"] == code
            feed, = [o for o in menu["options"] if o["family"] == family]
            return {"option_id": feed["option_id"], "need_id": feed["need_id"], "probability": 1, "rules": []}

    settings, _, _ = apply(load_variant(f"docs/rl/laya_variants/{variant}.json"))
    session = Session()
    summary = run(FakeWorld(), ChooseFeed(1), journal=tmp_path / "journal.jsonl", decisions=1,
                  measure_ticks=300, seed=1, run_id="rocket", session=session, settings=settings)
    params = {"silo_unit": 7}
    if family == "rocket_feed":
        params["selection"] = "live-selection"
    if family == "platform_collector":
        params.update(platform_index=1, hub_unit=8)
    assert session.calls == [(family, params)]
    assert family in summary["effective_mission"]["optional_operations"]

def test_plate_output_pressure_matches_only_blocked_options():
    rule = "test.output-pressure"
    factor = 0.35
    control = GuidedPolicy(5, epsilon=0, preferences={rule: [
        {"when": {"family": "extend"}, "weight": 1.7},
    ]})
    treatment = GuidedPolicy(5, epsilon=0, preferences={rule: [
        *control.preferences[rule],
        {"when": {"family": "extend", "plate_condition": "output_blocked"}, "weight": factor},
    ]})
    policies = (control, treatment)

    foundations = [{"ok": True, "operation": "foundation", "params": {"recipe": plate}}
                   for plate in ("iron-plate", "copper-plate")]
    state = {"guidelines": [{"rule_id": rule}], "observation_digest": {"factory_status": {"needs": []}}}
    for condition in ("output_blocked", "input_starved"):
        board = {"needs": [{"item": "iron-plate", "condition": condition},
                           {"item": "copper-plate", "condition": "short"}]}
        menu = compile_options(board, foundations)
        control_weight, treatment_weight = (
            next(row["weight"] for row in policy.distribution(state, menu)
                 if row["option_id"] == "op.extend.iron-plate")
            for policy in policies
        )
        if condition == "output_blocked":
            assert treatment_weight == pytest.approx(control_weight * factor)
        else:
            assert treatment_weight == control_weight


@pytest.mark.parametrize("status,grid,operation", [
    ("no_power", {"has_generation": False, "available_generation_w": 0,
                  "requested_load_w": 6000, "satisfaction": 0}, "power_bridge"),
    ("low_power", {"has_generation": True, "available_generation_w": 3600,
                   "requested_load_w": 7200, "satisfaction": 0.5}, "bootstrap_steam"),
])
def test_measurement_only_runner_dispatches_the_observed_power_repair(tmp_path, status, grid, operation):
    from training.laya_ops_runner import POWER_OPERATIONS

    position = {"x": 3.5, "y": -2.5}

    class World(FakeWorld):
        runtime = "disposable_saved_world"

        def query(self):
            return {**super().query(), "surface": "nauvis", "force": "player"}

        def _read_observation(self, _body):
            sample = {"tick": self.tick, "grids": {"9": grid}, "machines": {
                "10": {"item": "copper-cable", "unit": 10, "position": position,
                       "status": status, "grid": "9"},
            }}
            return {"ok": True, "value": sample}

    class ChooseRepair(GuidedPolicy):
        def choose(self, state, menu):
            row, = (option for option in menu["options"] if option["family"] in POWER_OPERATIONS)
            assert row["family"] == operation
            return {"option_id": row["option_id"], "need_id": row["need_id"], "probability": 1, "rules": []}

    session = FakeSession()
    run(World(), ChooseRepair(1), journal=tmp_path / "journal.jsonl", decisions=1, measure_ticks=300,
        seed=1, run_id="power-menu", session=session)

    assert session.calls == [(operation, position)]
    record = json.loads((tmp_path / "decision-states.jsonl").read_text())
    assert record["outcome"]["ok"]


def test_grid_deficit_requires_independent_contiguous_samples_and_resets():
    from training.laya_factory_status import grid_pressure

    def observe(tick, prior, grid='0', **changes):
        row = {'has_generation': True, 'requested_load_w': 16e6, 'satisfaction': .625, **changes}
        return grid_pressure({'tick': tick, 'grids': {grid: row}}, prior)

    prior = {}
    for tick in (100, 100, 1900, 3700):
        prior = observe(tick, prior)
    assert prior['0']['samples'] == 3 and not prior['0']['sustained']
    sustained = observe(3800, prior)
    assert sustained['0']['sustained'] and sustained['0']['span_ticks'] == 3700
    for reset in ({'satisfaction': .95}, {'satisfaction': None}, {'requested_load_w': 0}, {'has_generation': False}):
        assert not observe(3900, sustained, **reset)
    assert not grid_pressure({}, sustained)
    assert not observe(3900, sustained, '1')['1']['sustained']
    assert not observe(5601, sustained)['0']['sustained']
    assert not observe(3000, sustained)['0']['sustained']


def test_sustained_grid_variant_ignores_spikes_but_not_disconnected_drills(tmp_path):
    from training.laya_clean_runner import Settings

    class World(FakeWorld):
        runtime = 'disposable_saved_world'

        def query(self):
            return {**super().query(), 'surface': 'nauvis', 'force': 'player'}

        def _read_observation(self, body):
            return {'ok': True, 'value': {'tick': self.tick, 'grids': {'0': {
                'has_generation': True, 'requested_load_w': 20e6,
                'satisfaction': 1 if self.tick == 1300 else .5}},
                'machines': {'1': {'unit': 1, 'item': 'iron-plate', 'grid': '0',
                                   'position': {'x': 2, 'y': 3}, 'status': 'working'}},
                'remote_consumers': [{'item': 'copper-ore', 'position': {'x': 40, 'y': 50}, 'status': 'no_power'}]}}

    world = World()
    offers = []

    class Observe(GuidedPolicy):
        def choose(self, state, menu):
            bridge, = (o for o in menu['options'] if o['family'] == 'power_bridge')
            assert bridge['params'] == {'x': 40, 'y': 50}
            if any(o['family'] == 'bootstrap_steam' for o in menu['options']):
                offers.append(world.tick)
            wait = next(o for o in menu['options'] if o['option_id'] == 'wait.300')
            return {'option_id': 'wait.300', 'need_id': wait['need_id'], 'probability': 1, 'rules': []}

    run(world, Observe(1), journal=tmp_path/'journal.jsonl', decisions=15, measure_ticks=300,
        seed=1, run_id='pressure', session=FakeSession(),
        settings=Settings(ops_sustained_grid_deficit=True, ops_remote_power_consumers=True))
    assert offers == [5200]


def test_mall_capacity_retry_requires_current_matching_refusal_and_preserves_choices():
    from training.laya_ops_runner import SITE_RECHECK_TICKS, apply_site_retry_facts

    params = {'item': 'rail', 'stock_target': 1, 'finite': False}
    refusal = {'operation': 'produce', 'option_id': 'op.produce.rail', 'params': params, 'ok': False,
               'code': 'bootstrap_mall_slot_cap', 'tick': 200, 'product_delta': 0,
               'details': {'slot_cap': 8, 'committed_slots': 11, 'item': 'rail'}}
    slots = {'scope': 'bootstrap', 'capacity': 8, 'occupied': 11, 'free': 0, 'unlimited': False}

    def retry(history, current=slots, tick=500):
        options = [{'family': 'produce', 'option_id': refusal['option_id'], 'params': params, 'features': {}},
                   {'family': 'produce_finite', 'option_id': 'finite.rail', 'params': params, 'features': {}}]
        menu = {'options': options}
        apply_site_retry_facts(menu, history, tick, {}, {}, mall_slots=current)
        assert len(menu['options']) == 2 and not options[1]['features']
        return options[0]['features']

    assert retry([refusal]) == {'unchanged_failure': True, 'mall_cap_unchanged': True, 'repeat_without_output': True}
    for current in (None, {}, dict(slots, unlimited=True), dict(slots, capacity=12, free=1),
                    dict(slots, occupied=10), dict(slots, free=None), dict(slots, scope='demand')):
        assert not retry([refusal], current).get('unchanged_failure')
    assert not retry([refusal], tick=200 + SITE_RECHECK_TICKS).get('unchanged_failure')
    for newer in (dict(refusal, product_delta=1), dict(refusal, product_delta=None),
                  dict(refusal, params=dict(params, stock_target=2)),
                  dict(refusal, details=dict(refusal['details'], item='inserter')),
                  dict(refusal, code='producing', ok=True), {'operation': 'grow', 'ok': True}):
        assert not retry([refusal, newer]).get('unchanged_failure')
