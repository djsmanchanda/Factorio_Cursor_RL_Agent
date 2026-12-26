# Path: tools/invariant_inventory.py
# Purpose: Generate a reproducible, evidence-linked inventory of runtime guards, boundary assumptions and curated invariants.
"""Outside-in runtime invariant inventory.

Three item families, each with an explicit evidence status:

* ``guard`` -- every fail-closed check found structurally in runtime Python
  (``raise``, ``assert``, conditional failure returns) and Lua (``error``,
  ``assert``, conditional ``return nil|false, msg``, report-then-return). Each
  records its predicate (the enclosing branch conditions, not negations of
  earlier early exits), the facts the predicate reads and where those facts
  come from.
* ``boundary`` -- assumptions that cross the Python/Lua or Lua/engine boundary
  and can be checked statically (command registry, authorization on mutating
  commands, embedded Lua query sites).
* ``property`` -- curated invariants from ``tools/invariant_properties.json``
  whose evidence references are resolved against the tree on every run.

Status vocabulary (never a blanket proof):

* ``proved``: an exhaustive bounded check or a static whole-tree check holds
  for the stated scope;
* ``tested``: a test function exercises this specific failure (its literal or
  reason code appears in a test that imports the module or runs the Lua file);
* ``model-only``: evidence exists only against a model, fake or mirror of the
  other side of a boundary;
* ``unknown``: no such evidence was found.  Weaker hints (the enclosing
  function is referenced by tests) are recorded but do not change the status.

Usage::

    python -m tools.invariant_inventory --out DIR      # inventory.json + summary.md
    python -m tools.invariant_inventory --check        # fail on broken property evidence
"""

from __future__ import annotations

import argparse
import ast
import builtins
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator

REPO_ROOT = Path(__file__).resolve().parents[1]
PROPERTIES_PATH = Path(__file__).with_name("invariant_properties.json")
PYTHON_SCOPES = ("planners", "orchestrator", "training", "core")
LUA_SCOPES = ("factorio_mod", "factorio_training_lab")
TEST_ROOT = "tests"
SCHEMA_VERSION = 1

# A fact read from one of these roots is a live observation of the engine. A
# test that drives such a guard with a fake client proves the guard's logic,
# while the fact's fidelity to the engine stays model-only.
LIVE_ROOTS = frozenset({"live_base", "game_bridge", "rcon_client", "client"})
ENGINE_COMMANDS = frozenset({"sc", "c", "silent-command", "command", "quit", "help", "save", "server-save"})
# Lua/engine calls that create, remove, move or reconfigure world state.
LUA_MUTATORS = (
    "create_entity", "order_deconstruction", "cancel_deconstruction", "order_upgrade",
    "destroy", "set_tiles", "insert", "remove_item", "set_recipe", "mine",
    "teleport", "clear_items_inside", "set_request_slot", "revive", "create_surface",
    "delete_surface", "set_filter", "add_research", "research_queue",
)
FAILURE_CALLEES = re.compile(r"(Failure|Rejection|Refusal|Error|Blocked)$")
FAILURE_STATUSES = frozenset({"blocked", "failed", "rejected", "refused", "error", "invalid", "unavailable"})

DOMAIN_KEYWORDS = {
    "transport": ("belt", "underground", "splitter", "route", "lane", "inserter", "transport"),
    "fluid": ("pipe", "fluid", "pump", "refinery", "chemical", "oil", "water"),
    "power": ("pole", "electric", "power", "substation", "steam", "boiler", "accumulator"),
    "material": ("stock", "item", "material", "fund", "inventory", "provider", "requester",
                 "loan", "bill", "reservation", "reserve"),
    "authorization": ("authorization", "approved_actions", "authorized", "permit", "approval"),
    "isolation": ("surface", "force", "sandbox", "nauvis", "namespace", "runtime", "port", "episode"),
    "legality": ("collision", "overlap", "footprint", "occupied", "can_place", "blocked", "bounds", "tile"),
    "liveness": ("timeout", "deadline", "retry", "attempt", "stall", "wait", "elapsed", "limit", "budget"),
    "ownership": ("owner", "owned", "district", "identity", "claim", "foreign", "lineage"),
    "contract": ("schema", "version", "json", "payload", "missing", "must include", "malformed", "unknown"),
    "research": ("research", "technology", "science", "lab"),
}


# ---------------------------------------------------------------------------
# Data model


@dataclass
class Guard:
    lang: str
    file: str
    line: int
    function: str
    kind: str
    predicate: list[str]
    facts: list[dict]
    outcome: dict
    in_except: bool = False
    domains: list[str] = field(default_factory=list)
    status: str = "unknown"
    evidence: list[dict] = field(default_factory=list)
    hints: list[dict] = field(default_factory=list)
    id: str = ""

    def tokens(self) -> list[str]:
        values = [self.outcome.get("message") or "", self.outcome.get("code") or ""]
        return [value for value in values if value]


def _clip(text: str, limit: int = 200) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _domains(*texts: str) -> list[str]:
    haystack = " ".join(texts).lower()
    return sorted(
        domain for domain, words in DOMAIN_KEYWORDS.items()
        if any(word in haystack for word in words)
    )


# ---------------------------------------------------------------------------
# Python guards


def _dotted(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else None
    if isinstance(node, ast.Subscript):
        base = _dotted(node.value)
        key = node.slice
        if base and isinstance(key, ast.Constant) and isinstance(key.value, (str, int)):
            return f"{base}[{key.value!r}]"
        return base
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr == "get" and node.args:
            base = _dotted(func.value)
            first = node.args[0]
            if base and isinstance(first, ast.Constant) and isinstance(first.value, str):
                return f"{base}[{first.value!r}]"
    return None


def _static_text(node: ast.AST | None) -> str:
    """Static text of a str constant or the literal parts of an f-string."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "{}".join(
            part.value for part in node.values
            if isinstance(part, ast.Constant) and isinstance(part.value, str)
        )
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        return _static_text(node.left) + "{}" + _static_text(node.right)
    return ""


class _FunctionContext:
    def __init__(self, node: ast.AST, qualname: str, module_names: dict[str, str]):
        self.qualname = qualname
        self.params: set[str] = set()
        self.assignments: dict[str, str] = {}
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            args = node.args
            for arg in [*args.posonlyargs, *args.args, *args.kwonlyargs]:
                self.params.add(arg.arg)
            if args.vararg:
                self.params.add(args.vararg.arg)
            if args.kwarg:
                self.params.add(args.kwarg.arg)
            for child in ast.walk(node):
                if isinstance(child, ast.Assign) and isinstance(child.value, ast.Call):
                    callee = _dotted(child.value.func) or "<call>"
                    for target in child.targets:
                        for name in ast.walk(target):
                            if isinstance(name, ast.Name):
                                self.assignments.setdefault(name.id, callee)
        self.module_names = module_names

    def provenance(self, root: str) -> str:
        if root == "self":
            return "self"
        if root in self.params:
            return "param"
        if root in self.assignments:
            return "call:" + self.assignments[root]
        if root in self.module_names:
            return self.module_names[root]
        return "local"


_BUILTINS = frozenset(dir(builtins)) | {"math", "re", "json"}


def _facts_from_expr(expr: ast.AST, context: _FunctionContext) -> list[dict]:
    facts: dict[str, dict] = {}
    callees = {id(node.func) for node in ast.walk(expr) if isinstance(node, ast.Call)}
    for node in ast.walk(expr):
        path = None
        if isinstance(node, ast.Call):
            path = _dotted(node)  # mapping.get("key") reads mapping["key"]
            if path is None:
                callee = _dotted(node.func)
                if callee and callee.split(".", 1)[0] not in _BUILTINS:
                    path = callee + "()"
        elif id(node) in callees:
            continue  # the call itself is recorded above
        elif isinstance(node, (ast.Attribute, ast.Subscript, ast.Name)):
            path = _dotted(node)
        if not path:
            continue
        root = path.split(".", 1)[0].split("[", 1)[0].rstrip("()")
        if root in _BUILTINS and root not in context.params and root not in context.assignments:
            continue
        provenance = context.provenance(root)
        live = root in LIVE_ROOTS or any(
            provenance.startswith(prefix) for prefix in ("call:live_base", "call:game_bridge", "call:client.")
        )
        facts[path] = {"path": path, "source": provenance, "live": live}
    # Keep only maximal paths: ``a.b.c`` subsumes ``a.b`` and ``a``.
    paths = sorted(facts)
    maximal = [
        path for path in paths
        if not any(other != path and (other.startswith(path + ".") or other.startswith(path + "[")) for other in paths)
    ]
    return [facts[path] for path in maximal]


def _failure_return(value: ast.AST | None) -> dict | None:
    if value is None:
        return None
    if isinstance(value, ast.Call):
        callee = _dotted(value.func) or ""
        terminal = callee.rsplit(".", 1)[-1]
        first = value.args[0] if value.args else None
        if FAILURE_CALLEES.search(terminal):
            code = _static_text(first) if first is not None else ""
            detail = _static_text(value.args[1]) if len(value.args) > 1 else ""
            for keyword in value.keywords:
                if keyword.arg in {"reason", "detail", "message"} and not detail:
                    detail = _static_text(keyword.value)
            return {"type": terminal, "code": code if re.fullmatch(r"[a-z][a-z0-9_]{3,}", code or "") else "",
                    "message": detail or ("" if re.fullmatch(r"[a-z][a-z0-9_]{3,}", code or "") else code)}
        if isinstance(first, ast.Constant) and first.value is False:
            message = ""
            for keyword in value.keywords:
                if keyword.arg in {"reason", "detail", "message"}:
                    message = _static_text(keyword.value)
            if len(value.args) > 1:
                message = message or _static_text(value.args[1])
            return {"type": terminal or "call", "code": "", "message": message}
    if isinstance(value, ast.Tuple) and len(value.elts) >= 2:
        first = value.elts[0]
        if isinstance(first, ast.Constant) and first.value in (False, None):
            message = _static_text(value.elts[1])
            if message:
                return {"type": "tuple", "code": "", "message": message}
    if isinstance(value, ast.Dict):
        entries = {
            key.value: item for key, item in zip(value.keys, value.values)
            if isinstance(key, ast.Constant) and isinstance(key.value, str)
        }
        ok = entries.get("ok")
        status = entries.get("status")
        if (isinstance(ok, ast.Constant) and ok.value is False) or (
            isinstance(status, ast.Constant) and status.value in FAILURE_STATUSES
        ):
            message = _static_text(entries.get("reason") or entries.get("error") or entries.get("message"))
            code = status.value if isinstance(status, ast.Constant) else ""
            return {"type": "dict", "code": str(code or ""), "message": message}
    return None


class _PythonGuardVisitor(ast.NodeVisitor):
    def __init__(self, relpath: str, module_names: dict[str, str], source: str):
        self.relpath = relpath
        self.module_names = module_names
        self.source = source
        self.guards: list[Guard] = []
        self.scope: list[str] = []
        self.contexts: list[_FunctionContext] = []
        self.conditions: list[tuple[ast.AST, bool]] = []
        self.except_types: list[str] = []

    # Scopes ---------------------------------------------------------------
    def _visit_function(self, node):
        self.scope.append(node.name)
        self.contexts.append(_FunctionContext(node, ".".join(self.scope), self.module_names))
        saved, self.conditions = self.conditions, []
        saved_except, self.except_types = self.except_types, []
        for child in node.body:
            self.visit(child)
        self.conditions, self.except_types = saved, saved_except
        self.contexts.pop()
        self.scope.pop()

    visit_FunctionDef = _visit_function
    visit_AsyncFunctionDef = _visit_function

    def visit_ClassDef(self, node):
        self.scope.append(node.name)
        for child in node.body:
            self.visit(child)
        self.scope.pop()

    def visit_If(self, node):
        self.conditions.append((node.test, True))
        for child in node.body:
            self.visit(child)
        self.conditions.pop()
        self.conditions.append((node.test, False))
        for child in node.orelse:
            self.visit(child)
        self.conditions.pop()

    def visit_ExceptHandler(self, node):
        self.except_types.append(ast.unparse(node.type) if node.type is not None else "BaseException")
        for child in node.body:
            self.visit(child)
        self.except_types.pop()

    # Guards ---------------------------------------------------------------
    def _context(self) -> _FunctionContext:
        if self.contexts:
            return self.contexts[-1]
        return _FunctionContext(ast.Module(body=[], type_ignores=[]), "<module>", self.module_names)

    def _record(self, node, kind: str, outcome: dict, extra: list[tuple[ast.AST, bool]] = ()) -> None:
        conditions = [*self.conditions, *extra]
        if not conditions and not self.except_types and kind != "assert":
            return  # unconditional raise: an abstract method or unreachable default, not a guard
        context = self._context()
        predicate = [
            ("" if positive else "not ") + _clip(ast.unparse(test), 160)
            for test, positive in conditions
        ]
        if self.except_types:
            predicate.append("except " + self.except_types[-1])
        facts: list[dict] = []
        seen: set[str] = set()
        for test, _positive in conditions:
            for fact in _facts_from_expr(test, context):
                if fact["path"] not in seen:
                    seen.add(fact["path"])
                    facts.append(fact)
        self.guards.append(Guard(
            lang="python", file=self.relpath, line=node.lineno, function=context.qualname,
            kind=kind, predicate=predicate, facts=facts, outcome=outcome,
            in_except=bool(self.except_types),
        ))

    def visit_Raise(self, node):
        if node.exc is None:
            return
        exc = node.exc
        callee = _dotted(exc.func) if isinstance(exc, ast.Call) else _dotted(exc)
        message = _static_text(exc.args[0]) if isinstance(exc, ast.Call) and exc.args else ""
        self._record(node, "raise", {"type": (callee or "?").rsplit(".", 1)[-1], "code": "", "message": message})

    def visit_Assert(self, node):
        self._record(node, "assert", {"type": "AssertionError", "code": "", "message": _static_text(node.msg)},
                     extra=[(node.test, True)])

    def visit_Return(self, node):
        outcome = _failure_return(node.value)
        if outcome is not None:
            self._record(node, "return-failure", outcome)

    def visit_Lambda(self, node):
        return


def _module_names(tree: ast.Module) -> dict[str, str]:
    names: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                names[(alias.asname or alias.name).split(".")[0]] = "import:" + alias.name
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                names[alias.asname or alias.name] = f"import:{node.module}.{alias.name}"
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    names[target.id] = "constant" if target.id.isupper() else "module"
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names[node.name] = "module"
    return names


def python_guards(path: Path, relpath: str) -> list[Guard]:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=relpath)
    visitor = _PythonGuardVisitor(relpath, _module_names(tree), source)
    for node in tree.body:
        visitor.visit(node)
    return visitor.guards


# ---------------------------------------------------------------------------
# Lua guards


_LUA_KEYWORDS = frozenset({
    "and", "break", "do", "else", "elseif", "end", "false", "for", "function", "goto", "if",
    "in", "local", "nil", "not", "or", "repeat", "return", "then", "true", "until", "while",
})
_LUA_TOKEN = re.compile(
    r"""(?P<ws>\s+)
      |(?P<comment>--\[(?P<ceq>=*)\[.*?\](?P=ceq)\]|--[^\n]*)
      |(?P<long>\[(?P<leq>=*)\[.*?\](?P=leq)\])
      |(?P<str>"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')
      |(?P<num>0[xX][0-9a-fA-F]+|\d+\.?\d*(?:[eE][+-]?\d+)?)
      |(?P<name>[A-Za-z_][A-Za-z0-9_]*)
      |(?P<op>\.\.\.|\.\.|==|~=|<=|>=|::|//|[^\s])""",
    re.S | re.X,
)


@dataclass(frozen=True)
class LuaToken:
    kind: str
    text: str
    line: int


def lua_tokens(source: str) -> list[LuaToken]:
    tokens: list[LuaToken] = []
    line = 1
    position = 0
    while position < len(source):
        match = _LUA_TOKEN.match(source, position)
        if match is None:  # pragma: no cover - the op branch accepts any character
            raise ValueError(f"untokenizable Lua at line {line}")
        kind = match.lastgroup
        text = match.group(0)
        if kind in {"str", "long"}:
            tokens.append(LuaToken("str", text, line))
        elif kind == "name":
            tokens.append(LuaToken("kw" if text in _LUA_KEYWORDS else "name", text, line))
        elif kind in {"num", "op"}:
            tokens.append(LuaToken(kind, text, line))
        line += text.count("\n")
        position = match.end()
    return tokens


def _lua_string_value(token: LuaToken) -> str:
    text = token.text
    if text.startswith("["):
        opener = text.index("[", 1) + 1
        return text[opener: len(text) - opener]
    return bytes(text[1:-1], "utf-8").decode("unicode_escape", errors="replace") if "\\" in text else text[1:-1]


def _lua_text(tokens: Iterable[LuaToken]) -> str:
    out = []
    for token in tokens:
        if out and (token.kind in {"name", "kw", "num", "str"}) and out[-1][-1:].isalnum():
            out.append(" ")
        elif out and token.text in {"and", "or", "then", "==", "~=", "<=", ">=", "<", ">", ".."}:
            out.append(" ")
        out.append(token.text)
        if token.text in {"and", "or", "not", "==", "~=", "<=", ">=", "<", ">", ".."}:
            out.append(" ")
    return _clip("".join(out).replace("  ", " "), 160)


def _lua_facts(tokens: list[LuaToken]) -> list[dict]:
    facts: dict[str, dict] = {}
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.kind == "name" and not (index > 0 and tokens[index - 1].text in {".", ":"}):
            path = token.text
            cursor = index + 1
            while cursor + 1 < len(tokens) and tokens[cursor].text in {".", ":"} and tokens[cursor + 1].kind == "name":
                path += "." + tokens[cursor + 1].text
                cursor += 2
            if cursor + 2 < len(tokens) and tokens[cursor].text == "[" and tokens[cursor + 1].kind == "str" and tokens[cursor + 2].text == "]":
                path += f"[{_lua_string_value(tokens[cursor + 1])!r}]"
                cursor += 3
            is_call = cursor < len(tokens) and tokens[cursor].text == "("
            if path not in {"type", "tostring", "tonumber", "next", "pairs", "ipairs", "math.floor", "math.abs", "string.format"}:
                key = path + ("()" if is_call else "")
                facts[key] = {"path": key, "source": "engine" if path.split(".")[0] in {"game", "prototypes", "settings", "defines", "storage", "helpers"} else "local", "live": True}
            index = cursor
            continue
        index += 1
    paths = sorted(facts)
    maximal = [p for p in paths if not any(o != p and (o.startswith(p + ".") or o.startswith(p + "[")) for o in paths)]
    return [facts[p] for p in maximal]


@dataclass
class _LuaFrame:
    kind: str
    name: str = ""
    conditions: list[tuple[list[LuaToken], bool]] = field(default_factory=list)
    current: list[LuaToken] | None = None
    printed: str | None = None


def lua_scan(source: str, relpath: str) -> tuple[list[Guard], dict]:
    """Return guards plus a per-function summary (mutators, authorization use, commands)."""
    tokens = lua_tokens(source)
    guards: list[Guard] = []
    frames: list[_LuaFrame] = [_LuaFrame("chunk", "<chunk>")]
    functions: dict[str, dict] = defaultdict(
        lambda: {"calls": set(), "mutators": set(), "authorization": False, "sandbox": False, "line": 0}
    )
    commands: dict[str, str] = {}
    pending_command: str | None = None
    expect_do = 0
    index = 0

    def function_name() -> str:
        for frame in reversed(frames):
            if frame.kind == "function":
                return frame.name
        return "<chunk>"

    def active_conditions() -> list[tuple[list[LuaToken], bool]]:
        collected: list[tuple[list[LuaToken], bool]] = []
        for frame in reversed(frames):
            if frame.kind == "function":
                break
            if frame.kind == "if":
                local = [*frame.conditions]
                if frame.current is not None:
                    local.append((frame.current, True))
                collected = local + collected
        return collected

    def until_closing(start: int, opener: str, closer: str) -> int:
        depth = 0
        for cursor in range(start, len(tokens)):
            if tokens[cursor].text == opener:
                depth += 1
            elif tokens[cursor].text == closer:
                depth -= 1
                if depth == 0:
                    return cursor
        return len(tokens) - 1

    def record(at: LuaToken, kind: str, outcome: dict, extra: list[tuple[list[LuaToken], bool]] = ()) -> None:
        conditions = [*active_conditions(), *extra]
        if not conditions and kind == "return-failure":
            return
        predicate = [("" if positive else "not ") + "(" + _lua_text(cond) + ")" for cond, positive in conditions]
        facts: list[dict] = []
        seen: set[str] = set()
        for cond, _positive in conditions:
            for fact in _lua_facts(cond):
                if fact["path"] not in seen:
                    seen.add(fact["path"])
                    facts.append(fact)
        guards.append(Guard(
            lang="lua", file=relpath, line=at.line, function=function_name(), kind=kind,
            predicate=predicate, facts=facts, outcome=outcome,
        ))

    while index < len(tokens):
        token = tokens[index]
        text = token.text
        if token.kind == "kw":
            if text == "function":
                name = ""
                cursor = index + 1
                while cursor < len(tokens) and tokens[cursor].text != "(":
                    name += tokens[cursor].text
                    cursor += 1
                if not name:
                    back = index - 1
                    if back >= 0 and tokens[back].text == "=":
                        parts = []
                        back -= 1
                        while back >= 0 and (tokens[back].kind == "name" or tokens[back].text in {".", ":"}):
                            parts.insert(0, tokens[back].text)
                            back -= 1
                        name = "".join(parts)
                    elif pending_command is not None:
                        name = "command:" + pending_command
                        commands[pending_command] = name
                        pending_command = None
                    else:
                        # An inline closure (pcall, sort comparator) belongs to
                        # the function that defines it.
                        name = function_name()
                frames.append(_LuaFrame("function", name))
                functions[name]["line"] = functions[name]["line"] or token.line
                index = cursor
                continue
            if text == "if":
                end = index + 1
                while end < len(tokens) and tokens[end].text != "then":
                    end += 1
                frames.append(_LuaFrame("if", current=tokens[index + 1:end]))
                index += 1
                continue
            if text == "elseif":
                frame = frames[-1]
                if frame.current is not None:
                    frame.conditions.append((frame.current, False))
                end = index + 1
                while end < len(tokens) and tokens[end].text != "then":
                    end += 1
                frame.current = tokens[index + 1:end]
                frame.printed = None
                index += 1
                continue
            if text == "else":
                frame = frames[-1]
                if frame.current is not None:
                    frame.conditions.append((frame.current, False))
                frame.current = None
                frame.printed = None
            elif text in {"while", "for"}:
                frames.append(_LuaFrame("loop"))
                expect_do += 1
            elif text == "do":
                if expect_do:
                    expect_do -= 1
                else:
                    frames.append(_LuaFrame("do"))
            elif text == "repeat":
                frames.append(_LuaFrame("repeat"))
            elif text == "until":
                if len(frames) > 1:
                    frames.pop()
            elif text == "end":
                if len(frames) > 1:
                    frames.pop()
            elif text == "return":
                end = index + 1
                depth = 0
                while end < len(tokens):
                    if tokens[end].text in {"(", "{", "["}:
                        depth += 1
                    elif tokens[end].text in {")", "}", "]"}:
                        depth -= 1
                    elif depth == 0 and tokens[end].text in {"end", "else", "elseif", "until"} and tokens[end].kind == "kw":
                        break
                    end += 1
                body = tokens[index + 1:end]
                if body and body[0].text in {"nil", "false"} and len(body) >= 3 and body[1].text == ",":
                    message = next((_lua_string_value(t) for t in body[2:] if t.kind == "str"), "")
                    record(token, "return-failure", {"type": "return " + body[0].text, "code": "", "message": message})
                elif not body and frames[-1].kind == "if" and frames[-1].printed:
                    record(token, "return-after-report", {"type": "print+return", "code": "", "message": frames[-1].printed})
                elif body and body[0].text == "{" and re.search(r"\bok\s*=\s*false\b", _lua_text(body)):
                    message = next((_lua_string_value(t) for t in body if t.kind == "str" and len(t.text) > 8), "")
                    record(token, "return-failure", {"type": "table ok=false", "code": "", "message": message})
                index += 1
                continue
        elif token.kind == "name":
            follows_call = index + 1 < len(tokens) and tokens[index + 1].text == "("
            prev = tokens[index - 1].text if index else ""
            if follows_call and text in {"error", "assert"} and prev not in {".", ":"}:
                close = until_closing(index + 1, "(", ")")
                args = tokens[index + 2:close]
                if text == "error":
                    message = " ".join(_lua_string_value(t) for t in args if t.kind == "str")
                    record(token, "error", {"type": "error", "code": "", "message": message})
                else:
                    depth = 0
                    split = len(args)
                    for cursor, arg in enumerate(args):
                        if arg.text in {"(", "{", "["}:
                            depth += 1
                        elif arg.text in {")", "}", "]"}:
                            depth -= 1
                        elif arg.text == "," and depth == 0:
                            split = cursor
                            break
                    message = next((_lua_string_value(t) for t in args[split:] if t.kind == "str"), "")
                    record(token, "assert", {"type": "assert", "code": "", "message": message}, extra=[(args[:split], True)])
            if follows_call:
                functions[function_name()]["calls"].add(text)
                owner = tokens[index - 2].text if index >= 2 else ""
                if prev in {".", ":"} and text in LUA_MUTATORS and owner not in {"table", "string", "math"}:
                    functions[function_name()]["mutators"].add(text)
                if text in {"print", "feedback"} and frames[-1].kind == "if":
                    close = until_closing(index + 1, "(", ")")
                    literal = next((t for t in tokens[index + 2:close] if t.kind == "str"), None)
                    if literal is not None:
                        frames[-1].printed = _lua_string_value(literal)
            if prev in {".", ":"} and text == "add_command" and follows_call:
                literal = tokens[index + 2] if index + 2 < len(tokens) else None
                if literal is not None and literal.kind == "str":
                    pending_command = _lua_string_value(literal)
                    # A handler passed by name, possibly wrapped: f(handler).
                    close = until_closing(index + 1, "(", ")")
                    args = tokens[index + 2:close]
                    names = [t.text for t in args[2:] if t.kind == "name"]
                    if names and not any(t.text == "function" for t in args):
                        commands[pending_command] = names[-1]
                        pending_command = None
            if text in {"authorization", "approved_actions", "parse_authorized_payload"}:
                functions[function_name()]["authorization"] = True
            if "sandbox_surface" in text:
                functions[function_name()]["sandbox"] = True
        elif token.kind == "str" and "planner-sandbox" in token.text:
            functions[function_name()]["sandbox"] = True
        index += 1
    summary = {
        "functions": {
            name: {"calls": sorted(info["calls"]), "mutators": sorted(info["mutators"]),
                   "authorization": info["authorization"], "sandbox": info["sandbox"], "line": info["line"]}
            for name, info in sorted(functions.items())
        },
        "commands": dict(sorted(commands.items())),
    }
    return guards, summary


# ---------------------------------------------------------------------------
# Test evidence


@dataclass
class _TestFunction:
    nodeid: str
    file: str
    literals: list[str]
    names: set[str]
    raises: set[str] = field(default_factory=set)


@dataclass
class TestIndex:
    functions: list[_TestFunction]
    imports_by_file: dict[str, set[str]]
    runs_lua: dict[str, bool]
    lua_refs: dict[str, set[str]]
    sources: dict[str, str]
    word_index: dict[str, list[tuple[int, str]]]

    def matching(self, message: str) -> list[tuple[_TestFunction, str]]:
        """Test functions holding a literal that is part of, or contains, ``message``.

        A partial literal must be a phrase (at least 14 characters including a
        space); a single identifier or word matches only the whole message or
        reason code. This trades recall for fewer coincidental links.
        """
        if len(message.replace("{}", "").strip()) < 10:
            return []
        words = sorted(set(re.findall(r"[a-z_]{5,}", message.lower())), key=len, reverse=True)[:4]
        found: dict[str, tuple[_TestFunction, str]] = {}
        for word in words:
            for func_index, literal in self.word_index.get(word, ()):
                function = self.functions[func_index]
                if function.nodeid in found:
                    continue
                static = len(message.replace("{}", "").strip())
                core = literal.strip()
                phrase = (len(core) >= 20 or len(core.split()) >= 3) and len(core) * 2 >= static
                whole = core == message.strip()
                fragments = [
                    part.strip() for part in message.split("{}")
                    if len(part.strip()) >= 14 and " " in part.strip() and len(part.strip()) * 2 >= static
                ]
                if whole or (phrase and literal in message) or any(part in literal for part in fragments):
                    found[function.nodeid] = (function, literal)
        return [found[key] for key in sorted(found)]


def build_test_index(root: Path) -> TestIndex:
    functions: list[_TestFunction] = []
    imports_by_file: dict[str, set[str]] = {}
    runs_lua: dict[str, bool] = {}
    lua_refs: dict[str, set[str]] = {}
    sources: dict[str, str] = {}
    word_index: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for path in sorted((root / TEST_ROOT).rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        relpath = path.relative_to(root).as_posix()
        source = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        modules: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules.add(node.module)
                modules.update(f"{node.module}.{alias.name}" for alias in node.names)
            elif isinstance(node, ast.Call):
                callee = _dotted(node.func) or ""
                if callee.endswith("import_module") and node.args and isinstance(node.args[0], ast.Constant):
                    modules.add(str(node.args[0].value))
        imports_by_file[relpath] = modules
        sources[relpath] = source
        runs_lua[relpath] = bool(re.search(r"\blupa\b|LuaRuntime|which\(\s*[\"']lua", source))
        lua_refs[relpath] = set(re.findall(r"([A-Za-z_]+)\.lua\b", source)) | set(
            re.findall(r"require\(\s*\\?[\"']([A-Za-z_]+)\\?[\"']", source)
        )
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                literals: list[str] = []
                names: set[str] = set()
                raises: set[str] = set()
                for child in ast.walk(node):
                    if isinstance(child, ast.Call) and (_dotted(child.func) or "").endswith("raises") and child.args:
                        expected = child.args[0]
                        for item in (expected.elts if isinstance(expected, ast.Tuple) else [expected]):
                            raises.add((_dotted(item) or "").rsplit(".", 1)[-1])
                    if isinstance(child, ast.Constant) and isinstance(child.value, str) and len(child.value) >= 6:
                        literals.append(child.value.replace("\\", ""))
                    elif isinstance(child, ast.Name):
                        names.add(child.id)
                    elif isinstance(child, ast.Attribute):
                        names.add(child.attr)
                function = _TestFunction(f"{relpath}::{node.name}", relpath, literals, names, raises)
                functions.append(function)
                for literal in set(literals):
                    for word in set(re.findall(r"[a-z_]{5,}", literal.lower())):
                        word_index[word].append((len(functions) - 1, literal))
    return TestIndex(functions, imports_by_file, runs_lua, lua_refs, sources, dict(word_index))


def _module_of(relpath: str) -> str:
    return relpath[:-3].replace("/", ".") if relpath.endswith(".py") else relpath


def link_evidence(guards: list[Guard], index: TestIndex, lua_commands: dict[str, list[str]] | None = None) -> None:
    message_counts = Counter(token for guard in guards for token in set(guard.tokens()))
    raise_counts = Counter(
        (guard.file, guard.function, guard.outcome.get("type")) for guard in guards if guard.kind == "raise"
    )
    for guard in guards:
        module = _module_of(guard.file)
        terminal = guard.function.rsplit(".", 1)[-1]
        lua_stem = Path(guard.file).stem
        tested: list[dict] = []
        modelled: list[dict] = []
        for token in guard.tokens():
            if message_counts[token] > 3:  # not distinctive enough to identify one guard
                continue
            for function, literal in index.matching(token):
                if guard.lang == "python":
                    imports = index.imports_by_file.get(function.file, set())
                    if any(name == module or name.startswith(module + ".") for name in imports):
                        tested.append({"kind": "test", "ref": function.nodeid, "matched": _clip(literal, 80)})
                    else:
                        modelled.append({"kind": "test-indirect", "ref": function.nodeid, "matched": _clip(literal, 80)})
                elif index.runs_lua.get(function.file):
                    # A Lua-executing test of another Lua file is a coincidence.
                    if lua_stem in index.lua_refs.get(function.file, set()):
                        tested.append({"kind": "lua-test", "ref": function.nodeid, "matched": _clip(literal, 80)})
                elif any(
                    name in index.sources.get(function.file, "")
                    for name in [f"{lua_stem}.lua", *(lua_commands or {}).get(guard.file, [])]
                ):
                    # A Python fake or mirror of this Lua file's behaviour.
                    modelled.append({"kind": "python-model-of-lua", "ref": function.nodeid, "matched": _clip(literal, 80)})
        if not tested and guard.kind == "raise" and raise_counts[(guard.file, guard.function, guard.outcome.get("type"))] == 1:
            # The only guard in this function raising this type, driven by a
            # test that calls the function under pytest.raises(type).
            for function in index.functions:
                if (
                    guard.outcome.get("type") in function.raises
                    and terminal in function.names
                    and any(name == module or name.startswith(module + ".") for name in index.imports_by_file.get(function.file, set()))
                ):
                    tested.append({"kind": "raises-unique-type", "ref": function.nodeid, "matched": guard.outcome["type"]})
                    if len(tested) >= 3:
                        break
        if tested:
            guard.status = "tested"
            guard.evidence = tested[:5]
        elif modelled and guard.lang == "lua":
            guard.status = "model-only"
            guard.evidence = modelled[:5]
        elif modelled:
            # The literal is asserted somewhere without importing the module:
            # usually through a caller, sometimes a coincidence. Record only.
            guard.hints.extend(modelled[:3])
        referencing = sorted(
            function.nodeid for function in index.functions
            if terminal in function.names and terminal not in {"run", "main", "__init__", "<chunk>"}
            and (guard.lang != "python" or any(
                name == module or name.startswith(module + ".")
                for name in index.imports_by_file.get(function.file, set())
            ))
        )
        if referencing:
            guard.hints.append({"kind": "function-referenced", "count": len(referencing), "examples": referencing[:3]})


# ---------------------------------------------------------------------------
# Boundaries


def _python_command_invocations(path: Path, relpath: str) -> list[dict]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        callee = (_dotted(node.func) or "").rsplit(".", 1)[-1]
        if not callee.lower().endswith(("command", "command_name")) or not node.args:
            continue
        text = _static_text(node.args[0])
        match = re.match(r"^/?([a-z][a-z0-9_-]{2,})(?:\s|\{\}|$)", text)
        # A bare literal counts only when it looks like a mod command name.
        if match and (
            text.startswith("/") or "_" in match.group(1) or callee in {"_mod_command", "mod_command", "command_name"}
        ):
            found.append({"name": match.group(1), "file": relpath, "line": node.lineno, "callee": callee})
    return found


def boundary_items(root: Path, lua_summaries: dict[str, dict], python_files: list[tuple[Path, str]]) -> list[dict]:
    items: list[dict] = []
    registered: dict[str, str] = {}
    for relpath, summary in lua_summaries.items():
        for command, handler in summary["commands"].items():
            registered[command] = relpath
    invocations: list[dict] = []
    for path, relpath in python_files:
        invocations.extend(_python_command_invocations(path, relpath))
    unregistered = sorted(
        {(inv["name"], inv["file"], inv["line"]) for inv in invocations
         if inv["name"] not in registered and inv["name"] not in ENGINE_COMMANDS}
    )
    invoked = {inv["name"] for inv in invocations}
    items.append({
        "id": "boundary.command_registry",
        "kind": "boundary",
        "statement": "Every custom console command invoked by runtime Python with a literal name is registered by a repository Lua mod.",
        "status": "proved" if not unregistered else "unknown",
        "scope": "static; literal command names only (dynamic names are not analyzed)",
        "denominator": {"registered": len(registered), "invoked_literal": len(invoked),
                        "invocation_sites": len(invocations)},
        "violations": [{"name": n, "file": f, "line": l} for n, f, l in unregistered],
        "registered_never_invoked_from_python": sorted(set(registered) - invoked),
    })
    # Authorization on mutating command handlers (one level of local calls).
    rows = []
    for relpath, summary in sorted(lua_summaries.items()):
        functions = summary["functions"]
        for command, handler in summary["commands"].items():
            reachable = {handler}
            frontier = [handler]
            while frontier:
                name = frontier.pop()
                for call in functions.get(name, {}).get("calls", ()):
                    if call in functions and call not in reachable:
                        reachable.add(call)
                        frontier.append(call)
            mutators = sorted({m for name in reachable for m in functions.get(name, {}).get("mutators", ())})
            authorized = any(functions.get(name, {}).get("authorization") for name in reachable)
            if relpath.startswith("factorio_training_lab/"):
                scope = "training-lab"
            elif any(functions.get(name, {}).get("sandbox") for name in reachable):
                scope = "sandbox-helper"
            else:
                scope = "unscoped"
            rows.append({"command": command, "file": relpath, "handler": handler, "surface_scope": scope,
                         "mutators": mutators, "authorization_checked": authorized})
    mutating = [row for row in rows if row["mutators"]]
    # Disposable sandbox and training-lab setup is a separate lifecycle
    # (docs/system_invariants.md); an unscoped mutation is the open question.
    unauthorized = [row for row in mutating if not row["authorization_checked"] and row["surface_scope"] == "unscoped"]
    items.append({
        "id": "boundary.mutating_commands_authorized",
        "kind": "boundary",
        "statement": "Every Lua command whose handler (or a same-file function it reaches) mutates a surface or force outside the planner sandbox and training lab reads an authorization payload.",
        "status": "unknown" if unauthorized else "proved",
        "scope": "static; same-file call graph, mutator names in LUA_MUTATORS; cross-file requires are not followed",
        "denominator": {"commands": len(rows), "mutating": len(mutating),
                        "mutating_without_authorization_any_scope": sum(not row["authorization_checked"] for row in mutating),
                        "unscoped_without_authorization": len(unauthorized)},
        "violations": unauthorized,
        "commands": rows,
    })
    # Embedded Lua queries in Python: parsers of engine output with no Lua-side test.
    sites = []
    for path, relpath in python_files:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                text = " ".join(
                    child.value for child in ast.walk(node)
                    if isinstance(child, ast.Constant) and isinstance(child.value, str)
                )
                if re.search(r"game\.(surfaces|forces|players|get_surface)|find_entities_filtered|rcon\.print", text):
                    sites.append({"file": relpath, "function": node.name, "line": node.lineno})
    items.append({
        "id": "boundary.embedded_lua_queries",
        "kind": "boundary",
        "statement": "Python functions that embed Lua queries assume the engine's field order and types when parsing the reply.",
        "status": "unknown",
        "scope": "inventory only; lua-marked tests that execute a given site are not resolved per site",
        "denominator": {"functions": len(sites), "files": len({site["file"] for site in sites})},
        "sites": sites,
    })
    return items


# ---------------------------------------------------------------------------
# Curated properties


def _python_symbol_exists(root: Path, relpath: str, qualname: str) -> bool:
    path = root / relpath
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return False
    scopes: list[ast.AST] = [tree]
    for part in qualname.split("."):
        next_scopes = []
        for scope in scopes:
            for node in getattr(scope, "body", []):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == part:
                    next_scopes.append(node)
                elif isinstance(node, (ast.Assign, ast.AnnAssign)) and part in {
                    getattr(target, "id", None)
                    for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
                }:
                    next_scopes.append(node)
        if not next_scopes:
            return False
        scopes = next_scopes
    return True


def resolve_reference(root: Path, ref: str, artifact_roots: Iterable[Path] = ()) -> tuple[bool, str]:
    """Resolve ``path``, ``path::Qual.name`` or ``path::test_name[param]``."""
    path_text, _, symbol = ref.partition("::")
    if path_text.startswith(("data/", "/")):
        candidates = [Path(path_text)] if path_text.startswith("/") else [base / path_text for base in artifact_roots]
        return (any(candidate.exists() for candidate in candidates), "artifact")
    path = root / path_text
    if not path.exists():
        return False, "missing-file"
    if not symbol:
        return True, "file"
    symbol = symbol.split("[", 1)[0]
    if path.suffix == ".py":
        return _python_symbol_exists(root, path_text, symbol), "symbol"
    if path.suffix == ".lua":
        return bool(re.search(rf"function\s+(?:[\w.:]*[.:])?{re.escape(symbol)}\s*\(|{re.escape(symbol)}\s*=\s*function|add_command\(\s*[\"']{re.escape(symbol)}[\"']",
                              path.read_text(encoding="utf-8"))), "symbol"
    return True, "file"


def curated_properties(
    root: Path, artifact_roots: Iterable[Path], boundaries: list[dict], properties_path: Path = PROPERTIES_PATH,
) -> list[dict]:
    if not properties_path.exists():
        return []
    registry = json.loads(properties_path.read_text(encoding="utf-8"))
    by_id = {item["id"]: item for item in boundaries}
    results = []
    for prop in registry["properties"]:
        resolved = []
        broken = []
        for evidence in prop.get("evidence", []):
            ok, kind = resolve_reference(root, evidence["ref"], artifact_roots)
            entry = {**evidence, "resolved": ok}
            resolved.append(entry)
            if not ok and kind != "artifact":
                broken.append(evidence["ref"])
        for ref in prop.get("enforced_by", []) + prop.get("unguarded_paths", []):
            ok, _ = resolve_reference(root, ref.split(" ", 1)[0], artifact_roots)
            if not ok:
                broken.append(ref)
        status = prop["status"]
        if prop.get("derived_from") in by_id:
            status = by_id[prop["derived_from"]]["status"]
        if broken:
            status = "unknown"
        results.append({**prop, "kind": "property", "status": status, "evidence": resolved,
                        "broken_references": broken})
    return results


# ---------------------------------------------------------------------------
# Driver


def _source_files(root: Path, scopes: Iterable[str], suffix: str) -> list[tuple[Path, str]]:
    files = []
    for scope in scopes:
        for path in sorted((root / scope).rglob(f"*{suffix}")):
            if "__pycache__" in path.parts:
                continue
            files.append((path, path.relative_to(root).as_posix()))
    return files


def _assign_ids(guards: list[Guard]) -> None:
    seen: Counter[str] = Counter()
    for guard in sorted(guards, key=lambda g: (g.file, g.line)):
        basis = "|".join([guard.file, guard.function, guard.kind, *guard.predicate,
                          guard.outcome.get("type", ""), guard.outcome.get("code", ""), guard.outcome.get("message", "")])
        digest = hashlib.sha1(basis.encode("utf-8")).hexdigest()[:12]
        seen[digest] += 1
        guard.id = f"{'py' if guard.lang == 'python' else 'lua'}-{digest}" + (f"-{seen[digest]}" if seen[digest] > 1 else "")


def _git(root: Path, *args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def build_inventory(
    root: Path = REPO_ROOT, artifact_roots: Iterable[Path] = (), properties_path: Path = PROPERTIES_PATH,
) -> dict:
    python_files = _source_files(root, PYTHON_SCOPES, ".py")
    lua_files = _source_files(root, LUA_SCOPES, ".lua")
    guards: list[Guard] = []
    parse_errors = []
    digest = hashlib.sha256()
    for path, relpath in python_files:
        digest.update(relpath.encode() + b"\0" + path.read_bytes())
        try:
            guards.extend(python_guards(path, relpath))
        except SyntaxError as exc:
            parse_errors.append({"file": relpath, "error": str(exc)})
    lua_summaries: dict[str, dict] = {}
    for path, relpath in lua_files:
        digest.update(relpath.encode() + b"\0" + path.read_bytes())
        lua_guards, summary = lua_scan(path.read_text(encoding="utf-8"), relpath)
        guards.extend(lua_guards)
        lua_summaries[relpath] = summary
    for guard in guards:
        guard.domains = _domains(guard.file, guard.function, " ".join(guard.predicate),
                                 guard.outcome.get("message", ""), guard.outcome.get("code", ""))
    index = build_test_index(root)
    link_evidence(guards, index, {path: sorted(summary["commands"]) for path, summary in lua_summaries.items()})
    _assign_ids(guards)
    boundaries = boundary_items(root, lua_summaries, python_files)
    properties = curated_properties(root, list(artifact_roots), boundaries, properties_path)
    guards.sort(key=lambda g: (g.file, g.line, g.id))
    return {
        "schema_version": SCHEMA_VERSION,
        "source": {
            "head": _git(root, "rev-parse", "HEAD"),
            "dirty_files": len([line for line in _git(root, "status", "--porcelain").splitlines() if line]),
            "tree_digest": digest.hexdigest(),
            "python_scopes": list(PYTHON_SCOPES), "lua_scopes": list(LUA_SCOPES),
            "python_files": len(python_files), "lua_files": len(lua_files),
            "test_functions": len(index.functions),
        },
        "parse_errors": parse_errors,
        "properties": properties,
        "boundaries": boundaries,
        "guards": [
            {key: value for key, value in vars(guard).items() if value not in ([], "") or key in {"evidence", "facts"}}
            for guard in guards
        ],
    }


def summarize(inventory: dict) -> dict:
    guards = inventory["guards"]
    by_lang_status = Counter((g["lang"], g["status"]) for g in guards)
    by_scope = Counter((g["file"].split("/", 1)[0], g["status"]) for g in guards)
    by_domain = Counter((domain, g["status"]) for g in guards for domain in g.get("domains", []))
    live_tested = sum(1 for g in guards if g["status"] == "tested" and any(f.get("live") for f in g["facts"]) and g["lang"] == "python")
    hinted_unknown = sum(1 for g in guards if g["status"] == "unknown" and any(h["kind"] == "function-referenced" for h in g.get("hints", [])))
    return {
        "guards": len(guards),
        "by_lang_status": {f"{lang}:{status}": count for (lang, status), count in sorted(by_lang_status.items())},
        "by_scope_status": {f"{scope}:{status}": count for (scope, status), count in sorted(by_scope.items())},
        "by_domain_status": {f"{domain}:{status}": count for (domain, status), count in sorted(by_domain.items())},
        "python_tested_over_live_facts": live_tested,
        "unknown_but_function_referenced": hinted_unknown,
        "boundaries": {item["id"]: {"status": item["status"], **item["denominator"]} for item in inventory["boundaries"]},
        "properties": {item["id"]: item["status"] for item in inventory["properties"]},
    }


def _markdown(inventory: dict, summary: dict) -> str:
    lines = [
        "<!-- Path: summary.md | Purpose: Generated invariant inventory summary; regenerate, do not edit. -->",
        "# Runtime invariant inventory",
        "",
        f"Source HEAD `{inventory['source']['head']}`, dirty files {inventory['source']['dirty_files']}, "
        f"tree digest `{inventory['source']['tree_digest'][:16]}`. "
        f"{inventory['source']['python_files']} Python and {inventory['source']['lua_files']} Lua files; "
        f"{inventory['source']['test_functions']} test functions indexed.",
        "",
        "Statuses: proved = exhaustive bounded or static whole-tree check for the stated scope; "
        "tested = a test asserts this failure; model-only = evidence only against a fake/mirror of the other side; "
        "unknown = none found. No item is a blanket proof.",
        "",
        "## Guards by language and status",
        "",
        "| language:status | count |",
        "|---|---:|",
        *[f"| {key} | {value} |" for key, value in summary["by_lang_status"].items()],
        "",
        f"Python guards marked tested whose predicate reads a live engine fact: {summary['python_tested_over_live_facts']} "
        "(guard logic tested; fact fidelity model-only).",
        f"Unknown guards whose enclosing function is referenced by tests: {summary['unknown_but_function_referenced']}.",
        "",
        "## Guards by scope and status",
        "",
        "| scope:status | count |",
        "|---|---:|",
        *[f"| {key} | {value} |" for key, value in summary["by_scope_status"].items()],
        "",
        "## Boundaries",
        "",
        "| id | status | denominator |",
        "|---|---|---|",
        *[f"| {item['id']} | {item['status']} | {json.dumps(item['denominator'], sort_keys=True)} |" for item in inventory["boundaries"]],
        "",
        "## Curated properties",
        "",
        "| id | status | fidelity | scope |",
        "|---|---|---|---|",
        *[f"| {p['id']} | {p['status']} | {p.get('fidelity', '')} | {p.get('scope', '')} |" for p in inventory["properties"]],
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--out", type=Path, help="directory for inventory.json, summary.json and summary.md")
    parser.add_argument("--artifact-root", type=Path, action="append", default=[],
                        help="additional base for data/... evidence references")
    parser.add_argument("--check", action="store_true", help="exit 1 when a curated property has broken references")
    args = parser.parse_args(argv)
    artifact_roots = [REPO_ROOT, *args.artifact_root]
    inventory = build_inventory(REPO_ROOT, artifact_roots)
    summary = summarize(inventory)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "inventory.json").write_text(json.dumps(inventory, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        (args.out / "summary.json").write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        (args.out / "summary.md").write_text(_markdown(inventory, summary), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("guards", "by_lang_status", "boundaries", "properties")}, indent=1, sort_keys=True))
    broken = [p["id"] for p in inventory["properties"] if p["broken_references"]]
    if args.check and broken:
        print("broken property evidence: " + ", ".join(broken), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
