# Path: tests/test_source_boundaries.py | Purpose: Keep raw-Lua RCON console commands in orchestrator/, training/ and the Laya runner tools behind the orchestrator/live_base.py gateway.

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from orchestrator import live_base

ROOT = Path(__file__).resolve().parents[1]
_SCANNED_PACKAGES = ("orchestrator", "training")
# Active Laya runner entry points; the rest of tools/ is not yet migrated.
_SCANNED_TOOLS = ("tools/run_laya_saved_world.py", "tools/run_laya_workflow_batch.py")
# The only production module allowed to spell a raw-Lua console prefix.
_GATEWAY_MODULES = {"orchestrator/live_base.py"}
# /sc, /silent-command, /c and /command all run arbitrary Lua; any of them
# outside the gateway bypasses its validation and logging.
_RAW_LUA_PREFIX = re.compile(r"\s*/(?:sc|silent-command|c|command)(?:\s|$)")


def _leading_text(node: ast.AST) -> tuple[str, bool] | None:
    """Statically known leading text of a string expression, and whether it is the whole value.

    Folds string literals, f-string literal heads and ``+`` chains of them, so
    ``"/s" + "c " + lua`` is seen as starting with ``/sc ``.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value, True
    if isinstance(node, ast.JoinedStr):
        text = ""
        for part in node.values:
            if not (isinstance(part, ast.Constant) and isinstance(part.value, str)):
                return text, False
            text += part.value
        return text, True
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _leading_text(node.left)
        if left is None or not left[1]:
            return left
        right = _leading_text(node.right)
        return (left[0], False) if right is None else (left[0] + right[0], right[1])
    return None


def _docstrings(tree: ast.AST) -> set[int]:
    """Node ids of real module, class and function docstrings."""
    owners = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    return {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, owners) and node.body and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant) and isinstance(node.body[0].value.value, str)
    }


def _raw_console_literals(source: str, filename: str = "<source>") -> list[int]:
    """Line numbers of string expressions that begin with a raw-Lua console prefix."""
    tree = ast.parse(source, filename=filename)
    skipped = _docstrings(tree)
    # f-string pieces are judged through their JoinedStr, never on their own.
    skipped |= {id(part) for node in ast.walk(tree) if isinstance(node, ast.JoinedStr) for part in node.values}
    lines = set()
    for node in ast.walk(tree):
        if id(node) in skipped:
            continue
        leading = _leading_text(node)
        if leading is not None and _RAW_LUA_PREFIX.match(leading[0]):
            lines.add(node.lineno)
    return sorted(lines)


def test_scanner_sees_plain_formatted_and_concatenated_literals() -> None:
    source = (
        'a = client.command("/sc " + lua)\n'
        "b = f'/silent-command game.speed={x}'\n"
        'c = ("/c "\n     "rcon.print(1)")\n'
        'd = "/training_focus {}"  # a mod command, not raw Lua\n'
        'e = """Compose the single /sc round trip."""\n'
        'g = "/s" + "c print(1)"\n'
        'h = "/" + f"silent-command {lua}"\n'
        'i = f"{x}/sc mid-string"\n'
    )
    assert _raw_console_literals(source) == [1, 2, 3, 7, 8]  # c spans lines 3-4


def test_scanner_allows_real_docstrings_but_not_other_bare_strings() -> None:
    source = (
        '"""/sc is a console command; modules explain it."""\n'
        "class Probe:\n"
        '    """/sc is documented here too."""\n'
        "    async def read(self):\n"
        '        """/silent-command is the long spelling."""\n'
        '        "/sc rcon.print(1)"\n'
    )
    assert _raw_console_literals(source) == [6]


def test_production_modules_send_raw_lua_only_through_the_live_base_gateway() -> None:
    offenders: list[str] = []
    scanned = 0
    paths = [path for package in _SCANNED_PACKAGES for path in sorted((ROOT / package).rglob("*.py"))]
    paths += [ROOT / tool for tool in _SCANNED_TOOLS]
    for path in paths:
        relative = path.relative_to(ROOT).as_posix()
        if relative in _GATEWAY_MODULES:
            continue
        scanned += 1
        lines = _raw_console_literals(path.read_text(encoding="utf-8"), relative)
        offenders.extend(f"{relative}:{line}" for line in lines)
    assert scanned > 100, "scanner found too few modules; check _SCANNED_PACKAGES"
    assert offenders == [], (
        "raw-Lua console literals outside orchestrator/live_base.py; pass the bare Lua "
        "chunk to live_base.run_silent_command(client, lua) or live_base.silent_command(lua): "
        + ", ".join(offenders)
    )


def test_gateway_adds_the_prefix_once_and_rejects_prefixed_or_empty_chunks() -> None:
    sent: list[str] = []

    class Client:
        def command(self, text: str) -> str:
            sent.append(text)
            return " 42\n"

    assert live_base.run_silent_command(Client(), "rcon.print(game.tick)") == " 42\n"
    assert live_base.game_tick(Client()) == 42
    assert sent == ["/sc rcon.print(game.tick)"] * 2
    for bad in ("/sc rcon.print(1)", " /c game.speed=2", "", "   "):
        with pytest.raises(ValueError):
            live_base.silent_command(bad)
