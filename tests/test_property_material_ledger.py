# Path: tests/test_property_material_ledger.py | Purpose: Check release, persistence and stock ownership across generated ledger transitions.

"""Exercise the public ledger on small, independent stock and installation models.

The lifecycle uses one committed cell and one competing project, with the
default allocator and no dependency budget. Physical hardware slots are numbered
per item. A survey reports a prefix of verified slots and a suffix still owed,
and reads can omit both installed and owed slots. A verified slot can contribute
to release once. The first-craft reserve can include the same item as hardware.
The second property exercises the pre-construction contest between a fundable
producer and a higher-priority waiter missing an input.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

import pytest

from orchestrator.logistic_chest_budget import plan_dependency_chest_budget
from orchestrator.material_reservations import (
    CompactCellClaim,
    MaterialReservationError,
    MaterialReservationLedger,
)
from tests.support import properties

TEST_PATH = "tests/test_property_material_ledger.py"
LIFECYCLE = "material_ledger_lifecycle"
LIFECYCLE_CASES = 120
CONTEST_CASES = 80
HARDWARE_ITEMS = ("inserter", "transport-belt")
ITEMS = (*HARDWARE_ITEMS, "copper-cable")


@dataclass(frozen=True)
class Survey:
    installed: tuple[int, int]
    owed: tuple[int, int]


@dataclass(frozen=True)
class StockRead:
    counts: tuple[int, int, int]
    fail_write: bool = False


def _ledger(directory):
    return MaterialReservationLedger(
        directory / "script-output" / "factorio_cursor_rl",
        episode_id="property", surface="planner-sandbox", force="planner",
    )


def _positive(counts):
    return {item: count for item, count in counts.items() if count}


def _generated_lifecycle(rng):
    hardware = (rng.randint(2, 7), rng.randint(1, 5))
    first_craft = (rng.randint(1, 3), 0, rng.randint(1, 3))
    rival_bill = tuple(rng.randint(1, 5) for _ in ITEMS)

    # Give the first report enough ambiguity to expose crediting the same
    # observed installation again, including across a reload.
    installed = (rng.randint(1, hardware[0] - 1), 0)
    first = Survey(installed, (rng.randrange(hardware[0] - installed[0]), hardware[1]))
    trace = [first, "reload", first, StockRead((0, 0, 0), fail_write=True)]
    for _ in range(rng.randint(4, 14)):
        action = rng.choices(("survey", "repeat", "stock", "reload"), weights=(4, 2, 4, 1))[0]
        if action == "survey":
            installed = tuple(rng.randint(used, total) for used, total in zip(installed, hardware))
            seen = tuple(rng.randint(0, used) for used in installed)
            owed = tuple(rng.randint(0, total - used) for used, total in zip(installed, hardware))
            trace.append(Survey(seen, owed))
        elif action == "repeat":
            trace.append(next(step for step in reversed(trace) if isinstance(step, Survey)))
        elif action == "stock":
            trace.append(StockRead(tuple(rng.randint(0, 12) for _ in ITEMS), rng.random() < 0.25))
        else:
            trace.append("reload")
    return {
        "hardware": hardware, "first_craft": first_craft, "rival_bill": rival_bill,
        "trace": (*trace, Survey(hardware, (0, 0)), "reload"),
    }


def _shrink_trace(args, fails):
    trace = args["trace"]

    def keep(indices):
        return {**args, "trace": tuple(trace[index] for index in sorted(indices))}

    indices = properties.shrink_set(
        frozenset(range(len(trace))), lambda subset: fails(keep(subset)),
    )
    return keep(indices)


def _check_lifecycle(directory, args):
    hardware = dict(zip(HARDWARE_ITEMS, args["hardware"]))
    first_craft = _positive(dict(zip(ITEMS, args["first_craft"])))
    bill = {item: hardware.get(item, 0) + first_craft.get(item, 0) for item in ITEMS}
    rival_bill = dict(zip(ITEMS, args["rival_bill"]))
    stock = {item: bill[item] + rival_bill[item] for item in ITEMS}
    credited = {item: set() for item in HARDWARE_ITEMS}
    completed = False
    ledger = _ledger(directory)
    ledger.declare("cell", bill, stock, hold_until_producing=True, first_craft=first_craft)
    ledger.declare("rival", rival_bill, stock)
    ledger.mark_constructing("cell", stock)

    def expected_counts():
        credit = _positive({item: len(slots) for item, slots in credited.items()})
        required = _positive({item: n - credit.get(item, 0) for item, n in bill.items()})
        return credit, required

    def holdings():
        _, required = expected_counts()
        cell, rival = {}, {}
        for item, available in stock.items():
            # Partition the physical units by owner in the two-project model.
            units = range(available)
            cell[item] = 0 if completed else len(units[:required.get(item, 0)])
            rival[item] = len(units[cell[item]:][:rival_bill[item]])
        return cell, rival

    def check_state():
        credit, required = expected_counts()
        cell = ledger.projects["cell"]
        rival = ledger.projects["rival"]
        cell_hold, rival_hold = holdings()
        assert cell.state == ("completed" if completed else "constructing")
        assert cell.first_craft == first_craft
        assert cell.required == required and cell.released_hardware == credit
        assert cell.full_bill == bill and cell.reserved == _positive(cell_hold)
        assert rival.reserved == _positive(rival_hold)
        assert rival.state == ("ready" if rival_hold == rival_bill else "supply_wait")
        assert ledger.stock_targets() == {
            item: rival_bill[item] + (0 if completed else required.get(item, 0)) for item in ITEMS
        }
        for claimant, foreign in (("cell", rival_hold), ("rival", cell_hold)):
            available = ledger.preview_allocatable_stock(stock, claimant=claimant)
            assert available == {item: n - foreign[item] for item, n in stock.items()}

    def read_stock(step):
        nonlocal stock
        refreshed = dict(zip(ITEMS, step.counts))
        if step.fail_write:
            before = (ledger.revision, dict(ledger.projects), ledger.path.read_bytes())
            with patch.object(Path, "replace", side_effect=OSError("property write failure")):
                with pytest.raises(OSError, match="property write failure"):
                    ledger.shortage_targets("rival", refreshed)
            assert (ledger.revision, ledger.projects, ledger.path.read_bytes()) == before, (
                "failed stock write changed the live or persisted ledger"
            )
        shortages = ledger.shortage_targets("rival", refreshed)
        stock = refreshed
        _, rival_hold = holdings()
        _, required = expected_counts()
        assert shortages == {
            item: bill_count + (0 if completed else required.get(item, 0))
            for item, bill_count in rival_bill.items() if rival_hold[item] < bill_count
        }

    check_state()
    for index, step in enumerate(args["trace"]):
        try:
            if isinstance(step, Survey):
                newly_credited = {}
                for item, count, still_owed in zip(HARDWARE_ITEMS, step.installed, step.owed):
                    reported = set(range(count))
                    owed_slots = set(range(hardware[item] - still_owed, hardware[item]))
                    supported = reported - owed_slots - credited[item]
                    credited[item].update(supported)
                    if supported:
                        newly_credited[item] = len(supported)
                released = ledger.release_placed_hardware(
                    "cell", _positive(dict(zip(HARDWARE_ITEMS, step.installed))),
                    _positive(dict(zip(HARDWARE_ITEMS, step.owed))), stock,
                )
                assert released == newly_credited, f"release {released}, expected {newly_credited}"
            elif isinstance(step, StockRead):
                read_stock(step)
            else:
                reopened = _ledger(directory)
                assert (reopened.revision, reopened.projects) == (ledger.revision, ledger.projects)
                ledger = reopened
            check_state()
        except AssertionError as error:
            raise AssertionError(f"step {index} {step!r}: {error}") from None

    ledger.complete("cell")
    completed = True
    read_stock(StockRead(tuple(stock[item] for item in ITEMS)))
    ledger = _ledger(directory)
    assert ledger.release_placed_hardware("cell", hardware, {}, stock) == {}
    check_state()
    return "matched"


def test_material_ledger_lifecycle_matches_reference(tmp_path):
    attempt = 0

    def check(args):
        # Shrink attempts and repeated outcomes must each start with an empty ledger.
        nonlocal attempt
        attempt += 1
        return _check_lifecycle(tmp_path / str(attempt), args)

    outcome = properties.run_property(
        LIFECYCLE, LIFECYCLE_CASES, _generated_lifecycle, check,
        test_path=TEST_PATH, shrink=_shrink_trace,
    )
    assert outcome.outcomes["matched"] == outcome.cases


def _generated_contest(rng):
    producer = rng.randint(1, 6)
    extra = rng.randrange(producer)
    return {
        "producer": producer, "waiter": rng.randint(extra + 1, 6),
        "extra": extra, "unfilled": rng.randint(1, 4),
    }


def _check_contest(directory, args):
    producer, waiter, extra = (args[key] for key in ("producer", "waiter", "extra"))
    stock = {"inserter": producer + extra}
    ledger = _ledger(directory)
    ledger.declare("waiter", {"inserter": waiter, "copper-cable": args["unfilled"]}, stock, priority=100)
    ledger.declare("producer", {"inserter": producer}, stock, priority=50)
    ledger = _ledger(directory)
    waiter_hold = min(waiter, extra)
    funded = ledger.projects["producer"]
    assert funded.state == "ready" and funded.reserved == {"inserter": producer}, (
        f"the fundable producer needs {producer} inserters and reserved {funded.reserved}"
    )
    assert ledger.projects["waiter"].state == "supply_wait"
    assert ledger.projects["waiter"].reserved == _positive({"inserter": waiter_hold})
    assert ledger.allocatable_stock(stock, claimant="waiter") == {"inserter": extra}
    assert ledger.allocatable_stock(stock, claimant="producer") == {"inserter": producer + extra - waiter_hold}
    return "matched"


def test_fundable_bill_survives_foreign_partial_demand(tmp_path):
    attempt = 0

    def check(args):
        nonlocal attempt
        attempt += 1
        return _check_contest(tmp_path / str(attempt), args)

    outcome = properties.run_property(
        "material_ledger_whole_bill", CONTEST_CASES, _generated_contest, check, test_path=TEST_PATH,
    )
    assert outcome.outcomes["matched"] == outcome.cases


# ---------------------------------------------------------------------------
# Uncovered mall resource allocation properties: dependency chest budget,
# multi-claimant transactions, transient constructing, isolated previews,
# and compact cell booking / supersession / dispatch fencing.
# ---------------------------------------------------------------------------

BUDGET_ITEMS = ("passive-provider-chest", "assembling-machine-1", "pumpjack")
BUDGET_CASES = 120
COMPACT_CASES = 100


def _reference_budget_allocations(projects, stock, budget, claimants):
    """Independent 4-phase allocator model for dependency-budgeted allocation."""
    pool = {item: max(0, int(count)) for item, count in stock.items()}
    ordered = sorted(projects, key=lambda p: (-p["priority"], p["sequence"]))
    active = [p for p in ordered if p["active"]]
    alloc = {}

    def take_all(p):
        taken = {}
        for item, req in p["required"].items():
            got = min(req, pool.get(item, 0))
            if got:
                taken[item] = got
                pool[item] -= got
        return taken

    for p in active:
        if p["constructing"]:
            alloc[p["id"]] = take_all(p)
    for p in active:
        privileged = p["id"] in claimants or p["target"] in budget
        if p["id"] not in alloc and privileged and all(pool.get(i, 0) >= n for i, n in p["required"].items()):
            alloc[p["id"]] = take_all(p)
    for p in active:
        if p["id"] in claimants and p["id"] not in alloc:
            held = {}
            for item in budget:
                got = min(p["required"].get(item, 0), pool.get(item, 0))
                if got:
                    held[item] = got
                    pool[item] -= got
            alloc[p["id"]] = held
    claimed = Counter()
    for p in active:
        if p["id"] in claimants:
            claimed.update(alloc.get(p["id"], {}))
    for item, count in budget.items():
        pool[item] = max(0, pool.get(item, 0) - max(0, count - claimed.get(item, 0)))
    for p in active:
        if p["id"] not in alloc and all(pool.get(i, 0) >= n for i, n in p["required"].items()):
            alloc[p["id"]] = take_all(p)
    for p in active:
        got_map = alloc.setdefault(p["id"], {})
        for item, req in p["required"].items():
            add = min(max(0, req - got_map.get(item, 0)), pool.get(item, 0))
            if add:
                got_map[item] = got_map.get(item, 0) + add
                pool[item] -= add
    return alloc


def _generated_budget_case(rng):
    return {
        "stock": tuple(rng.randint(0, 4) for _ in BUDGET_ITEMS),
        "dep_bill": (rng.randint(1, 2), rng.randint(1, 2), rng.randint(0, 2)),
        "dep_declared": rng.choice((True, False)),
        "rep_bill": (rng.randint(1, 2), rng.randint(0, 2), 0),
        "rep_present": rng.choice((True, False)),
        "disc_bill": (rng.randint(1, 2), rng.randint(1, 2), rng.randint(0, 2)),
        "sibling_bill": (0, rng.randint(1, 2), rng.randint(1, 2)),
        "disc_priority": rng.choice((40, 100)),
        "transient_bill": (0, 0, rng.randint(1, 2)),
    }


def _check_budget_case(directory, args):
    stock = dict(zip(BUDGET_ITEMS, args["stock"]))
    dep_req = _positive(dict(zip(BUDGET_ITEMS, args["dep_bill"])))
    rep_req = _positive(dict(zip(BUDGET_ITEMS, args["rep_bill"])))
    disc_req = _positive(dict(zip(BUDGET_ITEMS, args["disc_bill"])))
    sib_req = _positive(dict(zip(BUDGET_ITEMS, args["sibling_bill"])))
    trans_req = _positive(dict(zip(BUDGET_ITEMS, args["transient_bill"])))

    # 1. Dependency chest budget derivation: alias merges by max, non-chest bills ignored.
    bills = {"dep": dep_req, "dep_alias": {"passive-provider-chest": dep_req["passive-provider-chest"]},
             "non_chest": {"pumpjack": 2}}
    derived = plan_dependency_chest_budget(
        ("dep", "dep_alias", "non_chest"),
        bill_for=bills.__getitem__,
        project_id_for=lambda item: "dep_cell" if item.startswith("dep") else f"other_{item}",
    )
    assert derived.targets == {"passive-provider-chest": dep_req["passive-provider-chest"]}
    assert derived.claimants == ("dep_cell",)

    ledger = _ledger(directory)
    ledger.set_dependency_budget(derived.targets, claimants=derived.claimants)

    # 2. Transient constructing (hold_until_producing=False) becomes inactive and resets on re-declare.
    ledger.declare("transient_bridge", trans_req, {**stock, "pumpjack": trans_req["pumpjack"]})
    ledger.mark_constructing("transient_bridge", {**stock, "pumpjack": trans_req["pumpjack"]})
    assert not ledger.project_is_active("transient_bridge")
    redeclared = ledger.declare("transient_bridge", trans_req, {"pumpjack": 0})
    assert redeclared.state == "supply_wait" and redeclared.reserved == {}
    ledger.fail("transient_bridge")

    # 3. Declare competing discretionary, sibling, optional replenisher and optional dependency projects.
    model_projects = []
    seq = 1

    def add(pid, req, *, target=None, priority=50):
        nonlocal seq
        seq += 1
        ledger.declare(pid, req, stock, target_item=target, priority=priority)
        model_projects.append({
            "id": pid, "required": req, "target": target, "priority": priority,
            "sequence": seq, "active": True, "constructing": False,
        })

    add("disc", disc_req, target="assembling-machine-1", priority=args["disc_priority"])
    add("disc_child", sib_req, target="pumpjack", priority=args["disc_priority"])
    if args["rep_present"]:
        add("replenisher", rep_req, target="passive-provider-chest", priority=30)
    if args["dep_declared"]:
        add("dep_cell", dep_req, target="long-handed-inserter", priority=50)

    expected = _reference_budget_allocations(model_projects, stock, derived.targets, set(derived.claimants))
    for p in model_projects:
        actual = ledger.projects[p["id"]]
        assert actual.reserved == expected[p["id"]], (
            f"{p['id']} reserved {actual.reserved}, expected {expected[p['id']]}"
        )
        assert actual.state == ("ready" if actual.reserved == p["required"] else "supply_wait")

    # 4. Multi-claimant allocatable_stock and non-mutating previews / stock scopes.
    reopened = _ledger(directory)
    assert (reopened.dependency_budget, reopened.dependency_claimants) == (
        derived.targets, derived.claimants,
    )
    before = (reopened.revision, dict(reopened.projects), reopened.path.read_bytes())

    def expected_allocatable(allowed):
        foreign = Counter()
        for p in model_projects:
            if p["id"] not in allowed:
                foreign.update(expected[p["id"]])
        replenishing = any(
            p["id"] in allowed and p["target"] in derived.targets and expected[p["id"]] == p["required"]
            for p in model_projects
        )
        if not (set(allowed) & set(derived.claimants)) and not replenishing:
            dep_claimed = Counter()
            for p in model_projects:
                if p["id"] in derived.claimants:
                    dep_claimed.update(expected[p["id"]])
            for item, count in derived.targets.items():
                foreign[item] += max(0, count - dep_claimed.get(item, 0))
        return {item: max(0, stock[item] - foreign.get(item, 0)) for item in BUDGET_ITEMS}

    assert reopened.allocatable_stock(stock, claimants=("disc", "disc_child")) == expected_allocatable(
        {"disc", "disc_child"}
    )
    for claimant in ("disc", "dep_cell", "replenisher"):
        exp = expected_allocatable({claimant})
        preview = reopened.preview_allocatable_stock(stock, claimant=claimant)
        alloc, protected = reopened.preview_stock_scopes(stock, claimant=claimant)
        assert preview == exp and alloc == exp
        assert {item: alloc[item] + protected.get(item, 0) for item in BUDGET_ITEMS} == stock
    assert (reopened.revision, reopened.projects, reopened.path.read_bytes()) == before
    return "matched"


def test_dependency_budget_and_multi_claimant_allocation_match_reference(tmp_path):
    attempt = 0

    def check(args):
        nonlocal attempt
        attempt += 1
        return _check_budget_case(tmp_path / str(attempt), args)

    outcome = properties.run_property(
        "material_ledger_dependency_budget", BUDGET_CASES, _generated_budget_case, check,
        test_path=TEST_PATH,
    )
    assert outcome.outcomes["matched"] == outcome.cases


@dataclass(frozen=True)
class CompactOp:
    kind: str
    slot_idx: int
    target: str | None
    demand_slot: bool
    group: str
    fail_write: bool = False


def _generated_compact_trace(rng):
    targets = (None, "assembling-machine-1", "pumpjack")
    groups = ("top", "bottom", "left", "right")
    trace = [
        CompactOp("declare", 0, "assembling-machine-1", False, "top"),
        CompactOp("declare", 2, None, False, "left"),
        CompactOp("declare", 0, None, False, "top"),
        CompactOp("declare", 1, "assembling-machine-1", False, "bottom"),
        CompactOp("declare", 0, None, False, "top"),
        CompactOp("declare", 1, "assembling-machine-1", False, "bottom"),
        CompactOp("dispatch", 1, "assembling-machine-1", False, "bottom"),
        CompactOp("declare", 1, "assembling-machine-1", False, "left"),
        CompactOp("fail", 1, "assembling-machine-1", False, "bottom", fail_write=True),
    ]
    for _ in range(rng.randint(4, 9)):
        kind = rng.choice(("declare", "dispatch", "fail", "reload"))
        trace.append(CompactOp(
            kind, rng.randrange(3), rng.choice(targets), rng.choice((False, True)),
            rng.choice(groups), fail_write=(kind == "fail" and rng.random() < 0.5),
        ))
    return {"stock": (rng.randint(1, 3), rng.randint(0, 2)), "trace": tuple(trace)}


def _check_compact_trace(directory, args):
    stock = {"assembling-machine-1": args["stock"][0], "inserter": args["stock"][1]}
    ledger = _ledger(directory)
    targets = {}  # Target identity persists even when a booking has been superseded.
    active: dict[str, dict] = {}

    for index, step in enumerate(args["trace"]):
        pid = f"cell_{step.slot_idx}"
        allocation = ((float(step.slot_idx * 4), 0.0), step.group)
        try:
            if step.kind == "declare":
                claim = CompactCellClaim(allocation, demand_slot=step.demand_slot)
                old = active.get(pid)
                if old is not None and old["demand_slot"] != step.demand_slot:
                    with pytest.raises(MaterialReservationError, match="different active scope"):
                        ledger.declare(pid, {"assembling-machine-1": 1, "inserter": 2}, stock,
                                       target_item=step.target, hold_until_producing=True, compact_cell=claim)
                elif old is not None and old["dispatched"] and old["allocation"] != allocation:
                    with pytest.raises(MaterialReservationError, match="requires readback"):
                        ledger.declare(pid, {"assembling-machine-1": 1, "inserter": 2}, stock,
                                       target_item=step.target, hold_until_producing=True, compact_cell=claim)
                else:
                    ledger.declare(pid, {"assembling-machine-1": 1, "inserter": 2}, stock,
                                   target_item=step.target, hold_until_producing=True, compact_cell=claim)
                    target = step.target if step.target is not None else targets.get(pid)
                    targets[pid] = target
                    for other_id in list(active):
                        other = active[other_id]
                        if (other_id != pid and other["target"] == target
                                and other["demand_slot"] == step.demand_slot and not other["dispatched"]):
                            del active[other_id]
                    active[pid] = {
                        "target": target,
                        "demand_slot": step.demand_slot,
                        "allocation": old["allocation"] if (old and old["dispatched"]) else allocation,
                        "dispatched": bool(old and old["dispatched"]),
                    }
            elif step.kind == "dispatch":
                ledger.begin_compact_dispatch(pid)
                if pid in active:
                    active[pid]["dispatched"] = True
            elif step.kind == "fail":
                if step.fail_write and pid in ledger.projects:
                    before = (ledger.revision, dict(ledger.projects), ledger.path.read_bytes())
                    with patch.object(Path, "replace", side_effect=OSError("fail write error")):
                        with pytest.raises(OSError, match="fail write error"):
                            ledger.fail(pid)
                    assert (ledger.revision, ledger.projects, ledger.path.read_bytes()) == before, (
                        "failed fail() write mutated live or persisted ledger"
                    )
                ledger.fail(pid)
                active.pop(pid, None)
            else:
                reopened = _ledger(directory)
                assert (reopened.revision, reopened.projects) == (ledger.revision, ledger.projects)
                ledger = reopened

            # Check active set, dispatch flags, and uniqueness of non-dispatched bookings per (target, scope).
            live_active = {p.project_id: p for p in ledger.projects.values() if ledger.project_is_active(p.project_id)}
            assert set(live_active) == set(active), f"active {set(live_active)} != {set(active)}"
            unstarted_keys = []
            for cur_id, expected_cell in active.items():
                proj = live_active[cur_id]
                assert proj.compact_cell is not None
                assert proj.compact_cell.allocation == expected_cell["allocation"]
                assert proj.compact_cell.demand_slot is expected_cell["demand_slot"]
                assert proj.compact_cell.dispatch_started is expected_cell["dispatched"]
                if expected_cell["dispatched"]:
                    assert proj.state == "constructing"
                else:
                    unstarted_keys.append((proj.target_item, proj.compact_cell.demand_slot))
            assert len(unstarted_keys) == len(set(unstarted_keys)), (
                f"duplicate unstarted compact cell booking: {unstarted_keys}"
            )
        except AssertionError as error:
            raise AssertionError(f"step {index} {step!r}: {error}") from None
    return "matched"


def test_compact_cell_booking_supersession_and_dispatch_fence_match_reference(tmp_path):
    attempt = 0

    def check(args):
        nonlocal attempt
        attempt += 1
        return _check_compact_trace(tmp_path / str(attempt), args)

    outcome = properties.run_property(
        "material_ledger_compact_cells", COMPACT_CASES, _generated_compact_trace, check,
        test_path=TEST_PATH, shrink=_shrink_trace,
    )
    assert outcome.outcomes["matched"] == outcome.cases
