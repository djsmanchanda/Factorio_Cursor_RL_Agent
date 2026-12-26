# Path: orchestrator/mall_bootstrap.py
# Purpose: Borrow and restore an existing paired-mall assembler for finite bootstrap production.

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace
from typing import Mapping

from orchestrator import live_base
from planners.mall_layout import (
    generate_mall_provider_limit_update,
    recipe_group_name,
    recipe_group_requests,
    request_multiplier,
)
from planners.recipe_data import LINE_RECIPES
from planners.stock_gating import chest_gate, stock_gate
from tools.rcon_client import RconClient

Point = tuple[float, float]
_LOAN_PREFIX = "mall-bootstrap:"
_LOAN_V1_PREFIX = f"{_LOAN_PREFIX}v1:"
_LOAN_V2_PREFIX = f"{_LOAN_PREFIX}v2:"
_LOAN_V3_PREFIX = f"{_LOAN_PREFIX}v3:"
_LOAN_V4_PREFIX = f"{_LOAN_PREFIX}v4:"
_ASSEMBLER_TIERS = {
    "assembling-machine-1", "assembling-machine-2", "assembling-machine-3",
}

#: Bounded requester headroom past a loan step's crafts (user standard
#: 2026-09-03): exact-craft caps idled machines on dry requesters whenever
#: bots lagged the plan. The cap itself stays.
_LOAN_REQUEST_HEADROOM_FRACTION = 0.20


@dataclass(frozen=True)
class MallBootstrapLoan:
    """A live, tagged recipe loan encoded on the cell's requester chest."""

    original_recipe: str
    target_item: str
    target_count: int
    side: str
    requester_position: Point
    current_recipe: str
    spare_target_count: int | None = None
    step_recipe: str | None = None
    step_target_count: int | None = None
    step_baseline_finished: int | None = None
    step_required_crafts: int | None = None
    step_minimum_crafts: int | None = None
    completed_step_targets: tuple[tuple[str, int], ...] = ()
    machine_name: str = "assembling-machine-1"
    releasing: bool = False
    # The tag read from the requester. `group` is recomputed from the fields, so it runs ahead of
    # the chest as soon as a step is credited in memory; releasing or clearing must name the chest's tag.
    observed_group: str | None = field(default=None, compare=False)
    # Chosen by the borrower but never configured on the map: there is no tag, recovery record or recipe change to
    # release, so restoring it must not submit a release (C13: 98 release_owner_missing refusals, all of this kind).
    proposed: bool = field(default=False, compare=False)
    machine_unit: int | None = field(default=None, compare=False)
    requester_unit: int | None = field(default=None, compare=False)
    # Only for the interval from donor selection to the first configuration, never a durable tag.
    proposed_outlet: tuple[int, ...] | None = field(default=None, compare=False)
    # A reference to a guarded submission, never a stock target or a prerequisite credit.
    donor_receipt: str | None = None

    @property
    def live_group(self) -> str:
        return self.observed_group or self.group

    @property
    def production_target(self) -> int:
        return max(self.target_count, self.spare_target_count or self.target_count)

    @property
    def group(self) -> str:
        if (
            self.step_recipe is None
            or self.step_baseline_finished is None
            or self.step_required_crafts is None
            or self.step_minimum_crafts is None
        ):
            return bootstrap_loan_group(
                self.original_recipe, self.target_item, self.target_count, self.side,
            )
        if self.step_target_count is None:
            return (
                f"{_LOAN_V3_PREFIX}{self.original_recipe}:{self.target_item}:"
                f"{self.target_count}:{self.production_target}:{self.side}:"
                f"{self.step_recipe}:{self.step_baseline_finished}:"
                f"{self.step_required_crafts}:{self.step_minimum_crafts}"
            )
        completed = ",".join(
            f"{recipe}={count}"
            for recipe, count in self.completed_step_targets
        ) or "-"
        return (
            f"{_LOAN_V4_PREFIX}{self.original_recipe}:{self.target_item}:"
            f"{self.target_count}:{self.production_target}:{self.side}:"
            f"{self.step_recipe}:{self.step_target_count}:"
            f"{self.step_baseline_finished}:{self.step_required_crafts}:"
            f"{self.step_minimum_crafts}:{completed}"
            + (f"~g{self.donor_receipt}" if self.donor_receipt else "")
        )

    def starting_step(
        self, recipe: str, target_count: int, baseline_finished: int,
        required_crafts: int, minimum_crafts: int,
    ) -> "MallBootstrapLoan":
        return replace(
            self, current_recipe=recipe, step_recipe=recipe,
            step_target_count=max(1, int(target_count)),
            spare_target_count=self.production_target,
            step_baseline_finished=max(0, int(baseline_finished)),
            step_required_crafts=max(1, int(required_crafts)),
            step_minimum_crafts=max(0, int(minimum_crafts)),
        )

    def credit_completed_step(
        self, recipe: str, target_count: int,
    ) -> "MallBootstrapLoan":
        """Persist prerequisite production even if logistics consumes its output."""
        completed = dict(self.completed_step_targets)
        completed[recipe] = max(completed.get(recipe, 0), int(target_count))
        return replace(self, completed_step_targets=tuple(sorted(completed.items())))

    @property
    def machine_position(self) -> Point:
        offset = -3.0 if self.side == "left" else 3.0
        return (self.requester_position[0] + offset, self.requester_position[1])

    @property
    def provider_position(self) -> Point:
        offset = -1.0 if self.side == "left" else 1.0
        return (self.requester_position[0], self.requester_position[1] + offset)


@dataclass(frozen=True)
class MallBootstrapStep:
    """The deepest temporarily craftable shortage and its absolute stock gate."""

    recipe: str
    target_count: int
    crafts: int


@dataclass(frozen=True)
class MallBootstrapExternalShortage:
    """A missing input that the borrowed assembler cannot manufacture."""

    item: str
    count: int


def bootstrap_loan_group(
    original_recipe: str, target_item: str, target_count: int, side: str,
) -> str:
    if side not in {"left", "right"} or target_count < 1:
        raise ValueError("Bootstrap mall loan needs a valid side and positive target")
    return (
        f"{_LOAN_V1_PREFIX}{original_recipe}:{target_item}:{target_count}:{side}"
    )


def parse_bootstrap_loan_group(
    group: str,
) -> tuple[
    str, str, int, int | None, str, str | None, int | None, int | None,
    int | None, int | None, tuple[tuple[str, int], ...],
] | None:
    if group.startswith(_LOAN_V1_PREFIX):
        fields = group[len(_LOAN_V1_PREFIX):].split(":")
        if len(fields) != 4:
            return None
        original, target, raw_count, side = fields
        raw_spare = None
        step, raw_step_target = None, None
        raw_baseline, raw_required, raw_minimum = None, None, None
        raw_completed = None
    elif group.startswith(_LOAN_V2_PREFIX):
        fields = group[len(_LOAN_V2_PREFIX):].split(":")
        if len(fields) != 7:
            return None
        original, target, raw_count, side, step, raw_baseline, raw_required = fields
        raw_spare, raw_step_target, raw_minimum = None, None, None
        raw_completed = None
    elif group.startswith(_LOAN_V3_PREFIX):
        fields = group[len(_LOAN_V3_PREFIX):].split(":")
        if len(fields) != 9:
            return None
        (
            original, target, raw_count, raw_spare, side, step,
            raw_baseline, raw_required, raw_minimum,
        ) = fields
        raw_step_target, raw_completed = None, None
    elif group.startswith(_LOAN_V4_PREFIX):
        fields = group[len(_LOAN_V4_PREFIX):].split(":")
        if len(fields) != 11:
            return None
        (
            original, target, raw_count, raw_spare, side, step,
            raw_step_target, raw_baseline, raw_required, raw_minimum,
            raw_completed,
        ) = fields
        # Keep the executor's exact v4 colon fields: it stamps the craft baseline
        # atomically. A receipt suffix belongs to the loan, not its changing step.
        raw_completed, sep, receipt = raw_completed.partition("~g")
        if "~g" in ":".join(fields[:-1]) or (sep and not re.fullmatch(r"[0-9a-f]{32}\.(?:0|[1-9][0-9]{0,7})", receipt)):
            return None
    else:
        return None
    try:
        count = int(raw_count)
        spare = int(raw_spare) if raw_spare is not None else None
        baseline = int(raw_baseline) if raw_baseline is not None else None
        required = int(raw_required) if raw_required is not None else None
        minimum = int(raw_minimum) if raw_minimum is not None else None
        step_target = int(raw_step_target) if raw_step_target is not None else None
    except ValueError:
        return None
    completed: tuple[tuple[str, int], ...] = ()
    if raw_completed not in {None, "-"}:
        parsed_completed: dict[str, int] = {}
        try:
            for entry in raw_completed.split(","):
                recipe, raw_target = entry.split("=", 1)
                parsed_completed[recipe] = int(raw_target)
        except (ValueError, TypeError):
            return None
        if any(not recipe or count < 1 for recipe, count in parsed_completed.items()):
            return None
        completed = tuple(sorted(parsed_completed.items()))
    if (
        not original or not target or count < 1
        or (spare is not None and spare < count)
        or side not in {"left", "right"}
        or (step is not None and (
            not step or baseline is None or baseline < 0
            or required is None or required < 1
            or (group.startswith(_LOAN_V4_PREFIX)
                and (step_target is None or step_target < 1))
            or (group.startswith(_LOAN_V3_PREFIX)
                and (minimum is None or minimum < 0 or minimum > required))
            or (group.startswith(_LOAN_V4_PREFIX)
                and (minimum is None or minimum < 0 or minimum > required))
        ))
    ):
        return None
    return (
        original, target, count, spare, side, step, step_target, baseline,
        required, minimum, completed,
    )


def _temporary_assembler_recipe(item: str) -> bool:
    spec = LINE_RECIPES.get(item)
    return bool(
        spec
        and spec.get("set_recipe", True)
        and spec.get("machine") in _ASSEMBLER_TIERS
        and not spec.get("fluid_ingredients")
    )


def next_bootstrap_step(
    target_item: str,
    target_count: int,
    usable_stock: Mapping[str, int],
    actual_stock: Mapping[str, int],
) -> MallBootstrapStep | None:
    """Choose the deepest missing solid recipe a borrowed assembler can make.

    ``target_count`` is the ledger's aggregate target for the root item. For
    prerequisites, stock reserved by other projects is unavailable, so a step
    produces an extra quantity above the physical count instead of stealing it.
    """
    if target_count < 1 or target_item not in LINE_RECIPES:
        return None
    root_missing = max(0, target_count - int(actual_stock.get(target_item, 0)))
    if root_missing == 0:
        return None

    def descend(item: str, missing: int, visiting: frozenset[str]) -> MallBootstrapStep | None:
        if missing <= 0 or item in visiting or not _temporary_assembler_recipe(item):
            return None
        spec = LINE_RECIPES[item]
        product_amount = max(1, math.floor(float(spec.get("product_amount", 1))))
        crafts = math.ceil(missing / product_amount)
        next_visiting = visiting | {item}
        for ingredient, amount in zip(
            spec["ingredients"], spec["amounts"], strict=True,
        ):
            required = math.ceil(float(amount) * crafts)
            available = int(usable_stock.get(ingredient, 0))
            if available >= required:
                continue
            nested = descend(ingredient, required - available, next_visiting)
            if nested is not None:
                return nested
        return MallBootstrapStep(
            recipe=item,
            target_count=int(actual_stock.get(item, 0)) + missing,
            crafts=crafts,
        )

    return descend(target_item, root_missing, frozenset())


def preserve_bootstrap_step(planned: MallBootstrapStep | None, persisted: MallBootstrapStep | None,
                            *, completed: bool) -> MallBootstrapStep | None:
    """Keep an unfinished configured batch when a new plan points elsewhere."""
    if not completed and persisted is not None and planned is not None and planned.recipe != persisted.recipe:
        return persisted
    return planned


def bootstrap_external_shortages(
    target_item: str,
    target_count: int,
    usable_stock: Mapping[str, int],
    actual_stock: Mapping[str, int],
) -> tuple[MallBootstrapExternalShortage, ...]:
    """Return missing recipe inputs that a rotating assembler cannot make.

    Temporarily craftable solid dependencies are traversed recursively. Their
    furnace, fluid, extraction, or otherwise non-assembler inputs are surfaced
    so the controller can establish those capabilities before borrowing a
    slot. This keeps a rotating cell from requesting ingredients that neither
    exist nor have a producer.
    """
    if target_count < 1 or target_item not in LINE_RECIPES:
        return ()
    root_missing = max(0, target_count - int(actual_stock.get(target_item, 0)))
    if root_missing == 0:
        return ()
    shortages: dict[str, int] = {}

    def descend(item: str, missing: int, visiting: frozenset[str]) -> None:
        if missing <= 0 or item in visiting:
            return
        if not _temporary_assembler_recipe(item):
            shortages[item] = max(shortages.get(item, 0), missing)
            return
        spec = LINE_RECIPES[item]
        product_amount = max(1, math.floor(float(spec.get("product_amount", 1))))
        crafts = math.ceil(missing / product_amount)
        next_visiting = visiting | {item}
        for ingredient, amount in zip(
            spec["ingredients"], spec["amounts"], strict=True,
        ):
            required = math.ceil(float(amount) * crafts)
            available = int(usable_stock.get(ingredient, 0))
            if available >= required:
                continue
            descend(ingredient, required - available, next_visiting)

    descend(target_item, root_missing, frozenset())
    return tuple(
        MallBootstrapExternalShortage(item, count)
        for item, count in shortages.items()
    )


def bootstrap_loan_rows_lua(*, include_health: bool = False, require_sections: bool = False) -> str:
    """Survey requester loan records into ``loans`` in the Lua scope ``s,f``."""
    status_names = ""
    health = ""
    missing = "'-'"
    side_fields = ""
    if include_health:
        status_names = "local status_names={};for k,v in pairs(defines.entity_status) do status_names[v]=k end;"
        health = (
            "local st=status_names[e.status] or 'unknown';local n=nil;"
            "local ok1,x1=pcall(function() return e.products_finished end);if ok1 and x1 then n=x1*1000 end;"
            "local ok2,y1=pcall(function() return e.mining_progress end);if ok2 and y1 then n=(n or 0)+y1 end;"
            "local ok3,z1=pcall(function() return e.crafting_progress end);if ok3 and z1 then n=(n or 0)+z1 end;"
        )
        missing += ", 'missing', nil"
        side_fields = ",ls=lst,lp=lp,rs=rst,rp=rp,x=c.position.x,y=c.position.y"
    return (
        status_names +
        "local function machine_at(x,y) local e=s.find_entities_filtered{position={x,y},"
        "radius=0.01,force=f,type='assembling-machine',limit=1}[1] "
        "or s.find_entities_filtered{position={x,y},radius=0.4,force=f,limit=1}[1];"
        "if not e then return " + missing + " end;"
        "local ok,r=pcall(function() return e.get_recipe() end);"
        "local name=e.type=='entity-ghost' and e.ghost_name or e.name;"
        + health + "return name..','..(ok and r and r.name or '-')..','..(e.unit_number or '-')"
        + (", st, n" if include_health else "") + " end;"
        "local loans={};local prefix='" + _LOAN_PREFIX + "';"
        "for _,c in pairs(s.find_entities_filtered{name='requester-chest',force=f}) do "
        "local ok,sections=pcall(function() return c.get_logistic_sections() end);"
        + ("if not ok or not sections then return rcon.print('{}') end;" if require_sections else "")
        + "if ok and sections then for _,section in pairs(sections.sections) do "
        "local g=section.group or '';if string.sub(g,1,#prefix)==prefix then "
        "local slot=section.get_slot(1);"
        "local ls" + (",lst,lp" if include_health else "") + "=machine_at(c.position.x-3,c.position.y);"
        "local rs" + (",rst,rp" if include_health else "") + "=machine_at(c.position.x+3,c.position.y);"
        "local raw=g..'|'..c.position.x..'|'..c.position.y..'|'..ls..'|'..rs..'|'.."
        "(slot and slot.value and 'active' or 'releasing')..'|'..(c.unit_number or '-');"
        "loans[#loans+1]=" + ("{raw=raw" + side_fields + "}" if include_health else "raw")
        + " end end end end;"
    )


def _parse_loan_side(state: str) -> tuple[str, str, int | None]:
    if "," in state:
        machine, recipe, *units = state.split(",", 2)
        # The fallback pad lookup may see a passing robot. A non-assembler
        # carries no usable machine identity.
        if machine in _ASSEMBLER_TIERS:
            unit = int(units[0]) if units and units[0].isdigit() else None
            return machine, recipe, unit
        return "assembling-machine-1", recipe, None
    return "assembling-machine-1", state, None


def parse_bootstrap_loan_record(record: str) -> MallBootstrapLoan | None:
    """Decode both the legacy and the identity-bearing requester survey rows."""
    parts = record.split("|")
    group, raw_x, raw_y, left_state, right_state = parts[:5]
    releasing = len(parts) > 5 and parts[5] == "releasing"
    left = _parse_loan_side(left_state)
    right = _parse_loan_side(right_state)
    parsed = parse_bootstrap_loan_group(group)
    if parsed is None:
        if group.startswith(_LOAN_V4_PREFIX) and "~g" in group:
            # An unreadable durable marker cannot make its cell available to a new loan.
            raise ValueError("Malformed mall donor receipt")
        return None
    (
        original, target, count, spare, side, step, step_target, baseline,
        required, minimum, completed,
    ) = parsed
    machine, current, unit = left if side == "left" else right
    if releasing and current not in {"-", original, step or target}:
        return None  # A historical label alone cannot authorize clearing a working recipe.
    return MallBootstrapLoan(
        original_recipe=original,
        target_item=target,
        target_count=count,
        spare_target_count=spare,
        side=side,
        requester_position=(float(raw_x), float(raw_y)),
        current_recipe=current,
        step_recipe=step,
        step_target_count=step_target,
        step_baseline_finished=baseline,
        step_required_crafts=required,
        step_minimum_crafts=minimum,
        completed_step_targets=completed,
        machine_name=machine,
        releasing=releasing,
        observed_group=group,
        donor_receipt=(group.partition("~g")[2] or None) if group.startswith(_LOAN_V4_PREFIX) else None,
        machine_unit=unit,
        requester_unit=int(parts[6]) if len(parts) > 6 and parts[6].isdigit() else None,
    )


def active_bootstrap_loans(
    client: RconClient, surface: str, force: str,
) -> tuple[MallBootstrapLoan, ...]:
    """Read active tagged loans from requester sections, including after restart."""
    lua = (
        "local s=game.surfaces['" + surface + "'];local f=game.forces['" + force + "'];"
        + bootstrap_loan_rows_lua()
        + "rcon.print(table.concat(loans,';'))"
    )
    raw = live_base.run_silent_command(client, lua).strip()
    loans: list[MallBootstrapLoan] = []
    for record in raw.split(";"):
        if not record:
            continue
        loan = parse_bootstrap_loan_record(record)
        if loan is not None:
            loans.append(loan)
    return tuple(loans)


def bootstrap_loan_facts(
    loan: MallBootstrapLoan, *,
    products_finished: int | None = None,
    requester_contents: Mapping[str, int] | None = None,
    available: Mapping[str, int] | None = None,
    producer_status: str | None = None,
) -> dict:
    """Truthful read-only facts about one active loan's step, bill, and progress.

    No item is special-cased: the step recipe, its ingredient bill, and the
    loan's own target drive every field, so the same shape describes a splitter
    batch, a drill batch, or a prerequisite ladder rung. ``owner`` is the lender
    whose mall cell was borrowed; ``step_recipe`` is the step currently
    configured; ``counter`` is the borrowed assembler's monotonic craft count
    and ``crafts_done`` its progress past the step baseline. ``remaining_bill``
    is what the loan's own target still needs and ``missing_inputs`` names step
    ingredients not covered by the cell requester plus spendable stock -- only
    where actually deficient, never a negative short. ``postconditions`` states
    what completes the batch. Unknown telemetry is None, never zero.
    """
    step_recipe = loan.step_recipe or loan.current_recipe or loan.target_item
    spec = LINE_RECIPES.get(step_recipe, {})
    ingredients = tuple(
        (str(item), float(amount))
        for item, amount in zip(
            spec.get("ingredients", ()), spec.get("amounts", ()), strict=True,
        )
    ) if spec else ()
    crafts_done = (
        max(0, int(products_finished) - int(loan.step_baseline_finished))
        if products_finished is not None and loan.step_baseline_finished is not None
        else None
    )
    required_crafts = loan.step_required_crafts
    remaining_crafts = (
        max(0, int(required_crafts) - int(crafts_done))
        if crafts_done is not None and required_crafts is not None
        else None
    )
    # Missing inputs are computed for the crafts still owed; an unknown
    # remaining count is one craft's worth, and a completed step owes nothing.
    # Only a real deficit is positive.
    missing_inputs: dict[str, int] | None = None
    inputs_covered: bool | None = None
    if requester_contents is not None and available is not None and ingredients:
        if remaining_crafts == 0:
            missing_inputs, inputs_covered = {}, True
        else:
            cover = max(1, remaining_crafts) if remaining_crafts is not None else 1
            missing: dict[str, int] = {}
            for item, amount in ingredients:
                needed = math.ceil(float(amount) * cover)
                held = int(requester_contents.get(item, 0)) + int(available.get(item, 0))
                if held < needed:
                    missing[item] = needed - held
            missing_inputs = missing
            inputs_covered = not missing
    remaining_bill: dict[str, int] | None = None
    bill_met: bool | None = None
    spare_missing: int | None = None
    spare_ceiling_met: bool | None = None
    if available is not None:
        have = int(available.get(loan.target_item, 0))
        remaining_bill = {loan.target_item: max(0, loan.target_count - have)}
        bill_met = have >= loan.target_count
        spare_missing = max(0, loan.production_target - have)
        spare_ceiling_met = have >= loan.production_target
    return {
        "owner": loan.original_recipe,
        # Kept for the shared loan-brief/feature readers.
        "lender": loan.original_recipe,
        "making": loan.target_item,
        "target": loan.target_count,
        "target_item": loan.target_item,
        "target_count": loan.target_count,
        "production_target": loan.production_target,
        "step_recipe": step_recipe,
        "step_target_count": loan.step_target_count,
        "step_baseline_finished": loan.step_baseline_finished,
        "step_required_crafts": required_crafts,
        "step_minimum_crafts": loan.step_minimum_crafts,
        "counter": None if products_finished is None else int(products_finished),
        "crafts_done": crafts_done,
        "remaining_crafts": remaining_crafts,
        "remaining_bill": remaining_bill,
        "spare_missing": spare_missing,
        "missing_inputs": missing_inputs,
        "inputs_covered": inputs_covered,
        "requester": (
            None if requester_contents is None else
            {item: int(requester_contents.get(item, 0)) for item, _ in ingredients}
        ),
        "producer_status": producer_status,
        "machine_name": loan.machine_name,
        "machine_position": [
            float(loan.machine_position[0]), float(loan.machine_position[1]),
        ],
        "postconditions": {
            "bill": loan.target_count,
            "production_target": loan.production_target,
            "bill_met": bill_met,
            "crafts_met": (
                None if crafts_done is None or required_crafts is None
                else crafts_done >= required_crafts
            ),
            "spare_ceiling_met": spare_ceiling_met,
        },
        "completed_step_targets": [list(pair) for pair in loan.completed_step_targets],
    }


#: Fields whose change means the batch itself did work. Counters and bills are
#: monotonic-or-step-scoped, so equal signatures are a truthful "unchanged".
#: ``producer_status`` is exposed as a fact but deliberately excluded: a machine
#: toggling disabled/working is configuration, not production progress.
_LOAN_SIGNATURE_FIELDS = (
    "step_recipe", "step_target_count", "step_required_crafts", "counter",
    "crafts_done", "remaining_bill", "missing_inputs",
)


def _freeze_signature(value: object) -> object:
    if isinstance(value, Mapping):
        return tuple(sorted((str(key), _freeze_signature(item)) for key, item in value.items()))
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_signature(item) for item in value)
    return value


def bootstrap_loan_signature(facts: Mapping) -> tuple:
    """A hashable digest of the fields that move only when a batch progresses."""
    return tuple(
        (field, _freeze_signature(facts.get(field)))
        for field in _LOAN_SIGNATURE_FIELDS
    )


def _as_configuration(action: dict) -> dict:
    return {**action, "action_type": "configure_entity"}


def bootstrap_loan_plan(
    loan: MallBootstrapLoan, step: MallBootstrapStep, *,
    baseline_finished: int = 0, minimum_crafts: int | None = None,
    previous_group: str | None = None,
) -> dict:
    """Retarget the borrowed machine, requester ingredients, gate, and output."""
    recipe_switch = loan.current_recipe != step.recipe
    active = loan.starting_step(
        step.recipe, step.target_count, baseline_finished, step.crafts,
        step.crafts if minimum_crafts is None else minimum_crafts,
    )
    spec = LINE_RECIPES[step.recipe]
    requests = recipe_group_requests(spec["ingredients"], spec["amounts"])
    machine = {
        "action_type": "configure_entity",
        "entity": loan.machine_name,
        "position": {"x": loan.machine_position[0], "y": loan.machine_position[1]},
        "recipe": step.recipe,
        "logistic_condition": stock_gate(step.recipe, step.target_count),
        # A borrowed feedstock cell's chest cap watches the ORIGINAL item; left on, a full
        # gear chest would hold the loan's machine off.
        "clear_chest_gate": True,
    }
    requester = {
        "action_type": "configure_entity",
        "entity": "requester-chest",
        "position": {
            "x": loan.requester_position[0], "y": loan.requester_position[1],
        },
        "logistic_sections": [{
            "group": active.group,
            "requests": requests,
            # Bounded headroom past the step's crafts (user standard
            # 2026-09-03): exact-craft caps idled machines on dry requesters
            # whenever bots lagged the plan.
            "multiplier": max(1, math.ceil(
                step.crafts * (1 + _LOAN_REQUEST_HEADROOM_FRACTION),
            )),
        }],
        # Drop the old requests when the new recipe is configured. The
        # executor returns any held ingredients before switching the recipe.
        "clear_logistic_groups": [
            recipe_group_name(loan.original_recipe),
            recipe_group_name(loan.original_recipe, loan.side),
        ],
    }
    if recipe_switch or active.group != loan.live_group:
        requester["clear_logistic_groups"].append(loan.live_group)
    if previous_group and previous_group not in requester["clear_logistic_groups"]:
        requester["clear_logistic_groups"].append(previous_group)
    provider = generate_mall_provider_limit_update(
        step.recipe, loan.provider_position, step.target_count,
        # A borrowed provider can still contain several stacks from its
        # original recipe. Lowering its bar to the new recipe's one-slot target
        # can strand the bar behind those stacks and block every new output.
        # Keep it open only during the loan; restoration reapplies the normal
        # cap for the original recipe.
        fill_chest=True,
    )["phases"][0]["actions"][0]
    actions = [requester, machine, _as_configuration(provider)]
    if recipe_switch:
        # Publish the loan only after the matching recipe is configured.
        requester["stamp_loan_baseline"] = True
        actions[:2] = [machine, requester]
    return {"phases": [{
        "name": f"bootstrap_loan_{step.recipe}",
        "actions": actions,
    }]}


def release_bootstrap_loan_plan(loan: MallBootstrapLoan, *, acknowledge: bool = False,
                                restore_recipe: str | None = None, guard_identity: bool = False) -> dict:
    """Stop one tagged borrowed cell and recover WIP before its original recipe is restored."""
    identity = {}
    if guard_identity and loan.machine_unit and loan.requester_unit:
        identity = {"machine_unit": loan.machine_unit, "requester_unit": loan.requester_unit}
    return {"phases": [{"name": f"release_bootstrap_loan_{loan.target_item}", "actions": [{
        "action_type": "configure_entity", "entity": loan.machine_name,
        "position": {"x": loan.machine_position[0], "y": loan.machine_position[1]},
        "release_cell": {"group": loan.live_group, "expected_recipe": loan.current_recipe,
                         **identity,
                         "acknowledge": acknowledge, **({"restore_recipe": restore_recipe} if restore_recipe else {}),
                         "requester": {"x": loan.requester_position[0], "y": loan.requester_position[1]},
                         "provider": {"x": loan.provider_position[0], "y": loan.provider_position[1]}},
    }]}]}


def restore_bootstrap_loan_plan(
    loan: MallBootstrapLoan, *, provider_stock_target: int | None = None,
    provider_fill_chest: bool = False, stock_gate_target: int | None = None,
    chest_gate_target: int | None = None,
    retain_loan_tag: bool = False,
    clear_chest_gate: bool = False,
) -> dict:
    """Restore the original recipe and request group after the seed is stocked.

    ``chest_gate_target`` re-caps a feedstock cell's own provider (the loan cleared it).
    ``stock_gate_target`` is the original item's recorded assembler stock gate.
    Mall providers are unbounded, so that gate is the cell's only cap: clearing
    it let a restored drill cell craft 209 drills against a need of 8 (live
    2026-10-15). ``None`` (a cell that never had a gate) clears the loan's gate.

    ``provider_stock_target`` is the item's canonical provider count: every
    live cell making the same item carries the same limit (user standard
    2026-09-04). ``None`` keeps the legacy count of 1. A shared provider
    keeps ``provider_fill_chest``: resetting a count bar behind another
    recipe's stacks strands every future output (2026-09-04: a restore
    barred a shared chest behind 9 slots of mixed stock and ended the run).
    """
    spec = LINE_RECIPES[loan.original_recipe]
    requester_section = {
        "group": recipe_group_name(loan.original_recipe, loan.side),
        "requests": recipe_group_requests(spec["ingredients"], spec["amounts"]),
        "multiplier": request_multiplier(loan.machine_name, spec["craft_time"]),
    }
    provider = generate_mall_provider_limit_update(
        loan.original_recipe, loan.provider_position,
        1 if provider_stock_target is None else provider_stock_target,
        fill_chest=provider_fill_chest,
    )["phases"][0]["actions"][0]
    return {"phases": [{
        "name": f"restore_bootstrap_loan_{loan.original_recipe}",
        "actions": [
            {
                "action_type": "configure_entity",
                "entity": "requester-chest",
                "position": {
                    "x": loan.requester_position[0], "y": loan.requester_position[1],
                },
                # Original mall groups are shared by every matching cell on
                # this side. Leave them intact while the unique loan group is
                # removed, or restoring one borrower would rewrite its peers.
                **({} if retain_loan_tag else {"clear_logistic_groups": [loan.live_group]}),
                "logistic_sections": [requester_section],
            },
            {
                "action_type": "configure_entity",
                "entity": loan.machine_name,
                "position": {
                    "x": loan.machine_position[0], "y": loan.machine_position[1],
                },
                "recipe": loan.original_recipe,
                **(
                    {"clear_logistic_condition": True} if stock_gate_target is None
                    else {"logistic_condition": stock_gate(loan.original_recipe, stock_gate_target)}
                ),
                **(
                    {"chest_gate": chest_gate(loan.original_recipe, loan.provider_position, chest_gate_target)}
                    if chest_gate_target is not None
                    else ({"clear_chest_gate": True} if clear_chest_gate else {})
                ),
            },
            _as_configuration(provider),
        ],
    }]}


def promote_bootstrap_loan_plan(
    loan: MallBootstrapLoan, *, stock_target: int,
    clear_original_groups: bool = False, chest_gate_target: int | None = None,
) -> dict:
    """Keep a completed borrowed cell as the permanent target producer.

    Promotion reuses the assembler, requester, inserters, power, and provider
    already owned by a demand slot. The provider remains open because paired
    bootstrap halves may share it; the assembler's stock condition bounds
    production without imposing an inventory bar behind older products.
    """
    spec = LINE_RECIPES[loan.target_item]
    requester_section = {
        "group": recipe_group_name(loan.target_item, loan.side),
        "requests": recipe_group_requests(spec["ingredients"], spec["amounts"]),
        "multiplier": request_multiplier(loan.machine_name, spec["craft_time"]),
    }
    provider = generate_mall_provider_limit_update(
        loan.target_item, loan.provider_position, stock_target,
        fill_chest=True,
    )["phases"][0]["actions"][0]
    clear_groups = [loan.live_group]
    if clear_original_groups:
        # A core promotion may be entered from a legacy/no-step loan whose
        # unique tag is not the only request group still on the shared chest.
        # Remove this borrower's base and side-labelled groups as well, while
        # leaving a paired companion's side group untouched.
        for group in (
            recipe_group_name(loan.original_recipe),
            recipe_group_name(loan.original_recipe, loan.side),
        ):
            if group not in clear_groups:
                clear_groups.append(group)
    return {"phases": [{
        "name": f"promote_bootstrap_loan_{loan.target_item}",
        "actions": [
            {
                "action_type": "configure_entity",
                "entity": "requester-chest",
                "position": {
                    "x": loan.requester_position[0],
                    "y": loan.requester_position[1],
                },
                "clear_logistic_groups": clear_groups,
                "logistic_sections": [requester_section],
            },
            {
                "action_type": "configure_entity",
                "entity": loan.machine_name,
                "position": {
                    "x": loan.machine_position[0],
                    "y": loan.machine_position[1],
                },
                "recipe": loan.target_item,
                "logistic_condition": stock_gate(
                    loan.target_item, max(1, stock_target),
                ),
                **({"chest_gate": chest_gate(loan.target_item, loan.provider_position, chest_gate_target)}
                   if chest_gate_target is not None else {}),
            },
            _as_configuration(provider),
        ],
    }]}
