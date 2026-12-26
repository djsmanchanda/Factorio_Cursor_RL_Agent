# Path: orchestrator/stalled_loan_recovery.py | Purpose: Safe opt-in prevention and recovery for disabled stalled temporary mall loans.
"""Opt-in recovery for borrowed mall cells stuck in ``disabled_by_control_behavior``.

Keeps every safety boundary intact:
- Default off until ``active_session_config().stalled_loan_recovery`` (or
  ``session.stalled_loan_recovery_enabled``) is explicitly enabled.
- Never overrides unsupported circuit or compound/quality logistic conditions.
- Never releases a loan lock/marker while loaned or before verified WIP recovery
  and restoration.
- Preserves exact machine/requester/group identities and donor restoration checks.
- Distinguishes active production and ordinary supply/observation waits from a
  confirmed persistent disabled stall.
- Enforces a tick-bounded cooldown after stalled-loan restoration to prevent
  immediate reborrow loops.
"""
from __future__ import annotations

import json
import math
from collections.abc import Mapping
from typing import Any

from orchestrator import live_base
from orchestrator.mall_bootstrap import (
    MallBootstrapLoan,
    bootstrap_loan_rows_lua,
    parse_bootstrap_loan_record,
)
from orchestrator.session_config import active_session_config

#: Game ticks before a cell restored from a stalled disabled loan may be borrowed again (30s @ 60 UPS).
STALLED_LOAN_COOLDOWN_TICKS: int = 1800

#: Minimum distinct advancing-tick stalled polls required before restoring a non-refreshable loan.
PERSISTENT_STALL_POLLS: int = 2

_INT32_MIN = -(2**31)
_INT32_MAX = 2**31 - 1


def is_enabled(session: object | None = None) -> bool:
    """Return whether opt-in stalled-loan recovery is armed for this call."""
    config = active_session_config()
    if config is not None:
        return config.stalled_loan_recovery
    return bool(getattr(session, "stalled_loan_recovery_enabled", False))


def all_borrowed_cells(
    client, surface: str, force: str,
) -> tuple[int, dict[tuple[float, float], MallBootstrapLoan]]:
    """Fail-closed scoped survey of ALL active and releasing borrowed mall cells.

    Unlike ``mall_donor_gate.guarded_borrowers`` (which only tracks ``~g``
    donor-receipt loans), this covers every tagged ``mall-bootstrap:`` loan so
    standing chest-cap and stock-gate maintenance cannot clobber ordinary loans.
    Raises ``ValueError`` on lost, truncated, foreign-scope, or malformed data.
    """
    lua = (
        "local s=game.surfaces[" + json.dumps(surface) + "];"
        "local f=game.forces[" + json.dumps(force) + "];"
        "if not s or not f then return rcon.print('{}') end;"
        + bootstrap_loan_rows_lua(require_sections=True)
        + "rcon.print(helpers.table_to_json{surface=s.name,surface_index=s.index,force=f.name,"
        "force_index=f.index,tick=game.tick,count=#loans,rows=table.concat(loans,';')})"
    )
    data = live_base._diagnostic_json(live_base.run_silent_command(client, lua))
    live_base._validate_query_scope(data, surface, force)
    raw_rows = data.get("rows")
    if not isinstance(raw_rows, str):
        raise ValueError("Malformed borrowed-cell census rows")
    rows = raw_rows.split(";") if raw_rows != "" else []
    if type(data.get("count")) is not int or len(rows) != data["count"]:
        raise ValueError("Incomplete borrowed-cell census")
    borrowed: dict[tuple[float, float], MallBootstrapLoan] = {}
    for row in rows:
        if row.count("|") != 6 or not row.startswith("mall-bootstrap:"):
            raise ValueError("Malformed borrowed-cell row")
        loan = parse_bootstrap_loan_record(row)
        if (
            loan is None
            or loan.machine_position in borrowed
            or any(not math.isfinite(coord) for coord in loan.machine_position)
        ):
            raise ValueError("Ambiguous borrowed-cell record")
        borrowed[loan.machine_position] = loan
    return data["tick"], borrowed


def _simple_condition(raw: object) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    signal = raw.get("signal")
    comparator = raw.get("comparator")
    constant = raw.get("constant")
    if (
        not isinstance(signal, str)
        or not signal
        or comparator not in {"<", ">", "=", ">=", "<=", "!=", "≥", "≤", "≠"}
        or type(constant) not in (int, float)
        or isinstance(constant, bool)
        or not math.isfinite(float(constant))
        or float(constant) != int(constant)
        or not (_INT32_MIN <= int(constant) <= _INT32_MAX)
    ):
        return None
    return {"signal": signal, "comparator": comparator, "constant": int(constant)}


def observe_disabled_loan_control(
    client, surface: str, force: str, loan: MallBootstrapLoan,
) -> dict[str, Any] | None:
    """Read-only native control and wire survey for one borrowed cell.

    Returns ``None`` on any missing entity, ambiguous match, scope mismatch, or
    unsupported readback so callers always fail closed.
    """
    if not hasattr(client, "command"):
        return None
    mx, my = float(loan.machine_position[0]), float(loan.machine_position[1])
    rx, ry = float(loan.requester_position[0]), float(loan.requester_position[1])
    px, py = float(loan.provider_position[0]), float(loan.provider_position[1])
    lua = (
        "local s=game.surfaces[" + json.dumps(surface) + "];"
        "local f=game.forces[" + json.dumps(force) + "];"
        "if not s or not f then return rcon.print('{}') end;"
        "local status_names={};for k,v in pairs(defines.entity_status) do status_names[v]=k end;"
        "local function exact(name,x,y) local found={};"
        "for _,e in pairs(s.find_entities_filtered{name=name,force=f,position={x,y},radius=0.05}) do "
        "if e.valid and math.abs(e.position.x-x)<0.01 and math.abs(e.position.y-y)<0.01 then found[#found+1]=e end end;"
        "if #found~=1 then return nil end; return found[1] end;"
        "local function simple_cond(c) c=c and (c.condition or c);"
        "if not c or not c.first_signal then return nil end;"
        "local sig=c.first_signal;"
        "if (sig.type~=nil and sig.type~='item') or (sig.quality~=nil and sig.quality~='normal') "
        "or c.second_signal~=nil or type(c.constant)~='number' then return nil end;"
        "return {signal=sig.name,comparator=c.comparator,constant=c.constant} end;"
        f"local m=exact({json.dumps(loan.machine_name)},{mx!r},{my!r});"
        f"local r=exact('requester-chest',{rx!r},{ry!r});"
        f"local p=exact('passive-provider-chest',{px!r},{py!r});"
        "if not m or not r then return rcon.print(helpers.table_to_json{"
        "surface=s.name,surface_index=s.index,force=f.name,force_index=f.index,tick=game.tick,found=false}) end;"
        "local rec=m.get_recipe();"
        "local out={surface=s.name,surface_index=s.index,force=f.name,force_index=f.index,tick=game.tick,found=true,"
        "entity=m.name,unit_number=m.unit_number,recipe=rec and rec.name or '',"
        "status=status_names[m.status] or 'unknown',"
        "requester_unit=r.unit_number,provider_unit=p and p.unit_number or nil};"
        "local ok_pf,pf=pcall(function() return m.products_finished end);if ok_pf and type(pf)=='number' then out.products_finished=pf end;"
        "local ok_cp,cp=pcall(function() return m.crafting_progress end);if ok_cp and type(cp)=='number' then out.crafting_progress=cp end;"
        "local groups={};local ok_sec,sections=pcall(function() return r.get_logistic_sections() end);"
        "if not ok_sec or not sections or not sections.sections then return rcon.print('{}') end;"
        "for _,sec in pairs(sections.sections) do "
        "if sec.valid and type(sec.group)=='string' and sec.group~='' then groups[#groups+1]=sec.group end end;"
        "table.sort(groups);out.requester_groups=groups;"
        "local b=m.get_control_behavior();"
        "if not b then out.logistic_enabled=false;out.logistic_condition=false;out.circuit_enabled=false;"
        "else "
        "local ok_le,le=pcall(function() return b.connect_to_logistic_network end);"
        "if ok_le and type(le)=='boolean' then out.logistic_enabled=le end;"
        "if out.logistic_enabled==false then out.logistic_condition=false "
        "elseif out.logistic_enabled==true then local ok_lc,lc=pcall(function() return b.logistic_condition end);"
        "if ok_lc then out.logistic_condition=simple_cond(lc) end end;"
        "local ok_ce,ce=pcall(function() return b.circuit_enable_disable end);"
        "if ok_ce and type(ce)=='boolean' then out.circuit_enabled=ce end;"
        "if out.circuit_enabled==true then local ok_cc,cc=pcall(function() return b.circuit_condition end);"
        "if ok_cc then out.circuit_condition=simple_cond(cc) end end end;"
        "local ok_w,only_provider=pcall(function() "
        "local red=m.get_wire_connector(defines.wire_connector_id.circuit_red,false);"
        "if red and red.connections and #red.connections>0 then return false end;"
        "local green=m.get_wire_connector(defines.wire_connector_id.circuit_green,false);"
        "if not green or not green.connections or #green.connections==0 then return false end;"
        "if not p then return false end;"
        "for _,conn in pairs(green.connections) do "
        "local t=conn.target;local o=t and t.owner;"
        "if not o or not o.valid or o.unit_number~=p.unit_number then return false end end;"
        "return true end);"
        "if ok_w and type(only_provider)=='boolean' then out.green_wire_only_provider=only_provider end;"
        "rcon.print(helpers.table_to_json(out))"
    )
    try:
        data = live_base._diagnostic_json(live_base.run_silent_command(client, lua))
        live_base._validate_query_scope(data, surface, force)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError):
        return None
    if data.get("found") is not True:
        return None
    unit = data.get("unit_number")
    req_unit = data.get("requester_unit")
    groups = data.get("requester_groups")
    if (
        type(unit) is not int or unit <= 0
        or type(req_unit) is not int or req_unit <= 0
        or unit == req_unit
        or not isinstance(groups, list)
        or any(not isinstance(g, str) or not g for g in groups)
    ):
        return None
    raw_lc = data.get("logistic_condition")
    logistic_condition: dict[str, Any] | bool | None
    if raw_lc is False:
        logistic_condition = False
    elif raw_lc is None:
        logistic_condition = None
    else:
        logistic_condition = _simple_condition(raw_lc)
    raw_cc = data.get("circuit_condition")
    circuit_condition = _simple_condition(raw_cc) if raw_cc is not None else None
    circuit_enabled = data.get("circuit_enabled")
    if type(circuit_enabled) is not bool:
        return None
    logistic_enabled = data.get("logistic_enabled")
    if type(logistic_enabled) is not bool:
        return None
    status = data.get("status")
    if not isinstance(status, str) or not status or status == "unknown":
        return None
    return {
        "tick": data["tick"],
        "entity": data.get("entity"),
        "unit_number": unit,
        "recipe": data.get("recipe"),
        "status": status,
        "products_finished": data.get("products_finished") if type(data.get("products_finished")) is int else None,
        "crafting_progress": float(data["crafting_progress"]) if type(data.get("crafting_progress")) in (int, float) else None,
        "requester_unit": req_unit,
        "provider_unit": data.get("provider_unit") if type(data.get("provider_unit")) is int else None,
        "requester_groups": sorted(groups),
        "logistic_enabled": logistic_enabled,
        "logistic_condition": logistic_condition,
        "circuit_enabled": circuit_enabled,
        "circuit_condition": circuit_condition,
        "green_wire_only_provider": (
            data.get("green_wire_only_provider")
            if type(data.get("green_wire_only_provider")) is bool else None
        ),
    }


def classify_disabled_loan(
    loan: MallBootstrapLoan,
    step,
    control: Mapping[str, Any] | None,
    *,
    owned_chest_caps: Mapping[str, tuple[int, ...]] | None = None,
) -> str:
    """Classify a disabled borrowed cell's observed control state without guessing.

    Returns:
      - ``"unverified"``: missing/drifted identity, wrong recipe, or missing marker.
      - ``"not_disabled"``: machine is no longer ``disabled_by_control_behavior``.
      - ``"refresh_logistic_gate"``: ``circuit_enabled=False`` with a simple mismatched
        ``step.recipe < C`` logistic gate (``C != step.target_count``).
      - ``"refresh_owned_cap_and_gate"``: ``circuit_enabled=True`` proven to be an
        owned green-wire provider chest cap for ``step.recipe`` or ``loan.original_recipe``,
        paired with a simple ``step.recipe < C`` logistic gate (safe to clear chest cap
        and restore the step's logistic gate via ``bootstrap_loan_plan``).
      - ``"stalled_matching_gate"``: ``circuit_enabled=False`` and logistic gate already
        matches ``step.recipe < step.target_count`` (cannot be fixed by refreshing the
        same gate; candidate for persistent-stall restoration).
      - ``"unsupported_circuit_control"``: ``circuit_enabled=True`` and NOT a proven
        owned mall chest cap (must not be overridden).
      - ``"unsupported_control"``: compound/quality/disabled/foreign logistic condition
        (must not be overridden).
    """
    if control is None:
        return "unverified"
    if (
        type(loan.machine_unit) is not int or loan.machine_unit <= 0
        or type(loan.requester_unit) is not int or loan.requester_unit <= 0
    ):
        return "unverified"
    if (
        control.get("entity") != loan.machine_name
        or control.get("unit_number") != loan.machine_unit
        or control.get("requester_unit") != loan.requester_unit
        or control.get("recipe") != step.recipe
        or [g for g in control.get("requester_groups") or () if g.startswith("mall-bootstrap:")] != [loan.live_group]
    ):
        return "unverified"
    if control.get("status") != "disabled_by_control_behavior":
        return "not_disabled"

    gate = control.get("logistic_condition")
    simple_step_gate = (
        isinstance(gate, Mapping)
        and gate.get("signal") == step.recipe
        and gate.get("comparator") == "<"
        and type(gate.get("constant")) is int
    )
    gate_mismatched = bool(simple_step_gate and gate["constant"] != step.target_count)
    gate_matches = bool(simple_step_gate and gate["constant"] == step.target_count)

    circuit_enabled = control.get("circuit_enabled")
    if circuit_enabled is False:
        if gate_mismatched:
            return "refresh_logistic_gate"
        if gate_matches:
            return "stalled_matching_gate"
        return "unsupported_control"

    if circuit_enabled is True:
        cc = control.get("circuit_condition")
        cap_signals = {step.recipe, loan.original_recipe}
        caps_for_signal = (
            (owned_chest_caps or {}).get(cc["signal"], ())
            if isinstance(cc, Mapping) and isinstance(cc.get("signal"), str)
            else ()
        )
        owned_cap = (
            isinstance(cc, Mapping)
            and cc.get("signal") in cap_signals
            and cc.get("comparator") == "<"
            and type(cc.get("constant")) is int
            and cc["constant"] in caps_for_signal
            and control.get("green_wire_only_provider") is True
        )
        if not owned_cap:
            return "unsupported_circuit_control"
        # An owned mall feedstock chest cap should not be enabled on an active loan
        # (bootstrap_loan_plan always sets clear_chest_gate=True). Only refresh if the
        # logistic gate itself is also a simple supported step gate (mismatched or matching).
        if simple_step_gate:
            return "refresh_owned_cap_and_gate"
        return "unsupported_control"

    return "unverified"


class StalledLoanTracker:
    """In-memory persistent-stall confirmation and post-restore cooldown registry."""

    def __init__(self) -> None:
        self._stalls: dict[tuple, dict[str, int]] = {}
        self._fast_samples: dict[tuple, tuple] = {}
        self._cooldowns: dict[tuple, dict[str, Any]] = {}

    def clear(self) -> None:
        self._stalls.clear()
        self._cooldowns.clear()
        self._fast_samples.clear()

    def previous_poll(self, scope, loan, step, before, after, start, end):
        """Pair two nonblocking samples only for the same unchanged loan and machines."""
        key = (*scope, loan.machine_position)
        previous = self._fast_samples.pop(key, None)
        if (any(type(v) is not int or v < 0 for v in (before, after, start, end))
                or before != after or end < start):
            return start
        signature = (loan.live_group, loan.machine_unit, loan.requester_unit, step.recipe, step.target_count, after)
        self._fast_samples[key] = (signature, end)
        if start == end and previous and previous[0] == signature and previous[1] < start:
            return previous[1]
        return start

    @staticmethod
    def _stall_key(
        scope: tuple[str, str, str],
        loan: MallBootstrapLoan,
        step_recipe: str,
        classification: str,
    ) -> tuple:
        return (*scope, loan.live_group, loan.machine_position, step_recipe, classification)

    def record_stall(
        self,
        scope: tuple[str, str, str],
        loan: MallBootstrapLoan,
        step_recipe: str,
        classification: str,
        crafts: int,
        tick: int,
    ) -> int:
        """Record one verified stalled observation; only advancing ticks increment count."""
        key = self._stall_key(scope, loan, step_recipe, classification)
        existing = self._stalls.get(key)
        if existing is None or existing["crafts"] != crafts or tick < existing["last_tick"]:
            self._stalls[key] = {"first_tick": tick, "last_tick": tick, "crafts": crafts, "count": 1}
            return 1
        if tick == existing["last_tick"]:
            return existing["count"]
        existing["last_tick"] = tick
        existing["count"] += 1
        return existing["count"]

    def clear_loan(self, scope: tuple[str, str, str], loan: MallBootstrapLoan) -> None:
        self._fast_samples.pop((*scope, loan.machine_position), None)
        prefix = (*scope, loan.live_group, loan.machine_position)
        for key in tuple(self._stalls):
            if key[:len(prefix)] == prefix:
                self._stalls.pop(key, None)

    def record_cooldown(
        self,
        scope: tuple[str, str, str],
        machine_position: tuple[float, float],
        *,
        tick: int,
        target_item: str,
        step_recipe: str,
        reason: str,
        duration_ticks: int = STALLED_LOAN_COOLDOWN_TICKS,
    ) -> int:
        until_tick = int(tick) + max(1, int(duration_ticks))
        self._cooldowns[(*scope, (float(machine_position[0]), float(machine_position[1])))] = {
            "recorded_tick": int(tick),
            "until_tick": until_tick,
            "target_item": target_item,
            "step_recipe": step_recipe,
            "reason": reason,
        }
        return until_tick

    def active_cooldown(
        self,
        scope: tuple[str, str, str],
        machine_position: tuple[float, float],
        current_tick: int | None,
    ) -> dict[str, Any] | None:
        key = (*scope, (float(machine_position[0]), float(machine_position[1])))
        record = self._cooldowns.get(key)
        if record is None:
            return None
        if current_tick is None:
            # Fail closed on unreadable clock so a restored stalled cell cannot immediately thrash.
            return dict(record)
        if current_tick < record["recorded_tick"] or current_tick >= record["until_tick"]:
            self._cooldowns.pop(key, None)
            return None
        return dict(record)


_TRACKER = StalledLoanTracker()


def scope_key(client: object | None, surface: str, force: str) -> tuple[str, str, str]:
    """Bind tracker state consistently across loan servicing and borrowing for one client."""
    return (f"client:{id(client)}", surface, force)


def tracker() -> StalledLoanTracker:
    return _TRACKER


def reset_tracker() -> None:
    _TRACKER.clear()
