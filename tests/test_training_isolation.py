# Path: tests/test_training_isolation.py | Purpose: Check undefined names, runtime import isolation and the raw console gateway.

"""The compiler's symbol table catches unbound global reads without extra dependencies.

It does not prove use-before-assignment, attribute existence or bindings hidden
behind wildcard imports.
"""

import ast
import builtins
import re
import symtable
from pathlib import Path

import pytest

from orchestrator import live_base
from tests.support.source_ast import read_python_source
from training.isolation import (
    assert_runtime_import_allowed,
    assert_training_identity,
    find_import_violations,
)

ROOT = Path(__file__).resolve().parents[1]
CHECKED_PACKAGES = ("orchestrator", "planners", "training", "tools", "core", "helper_agent")

# Module attributes the interpreter supplies without any binding in the file.
_IMPLICIT_NAMES = frozenset(dir(builtins)) | {
    "__file__", "__name__", "__doc__", "__package__", "__spec__",
    "__loader__", "__builtins__", "__path__", "__class__",
    "__module__", "__qualname__", "__annotations__",
}


def _walk(table: symtable.SymbolTable):
    yield table
    for child in table.get_children():
        yield from _walk(child)


def undefined_names(source: str, filename: str = "<string>", *, tree: ast.Module | None = None) -> list[str]:
    """Return 'scope (line N): name' entries for names no scope defines."""
    if tree is None:
        tree = ast.parse(source, filename)
    if any(
        isinstance(node, ast.ImportFrom) and any(a.name == "*" for a in node.names)
        for node in ast.walk(tree)
    ):
        return []
    top = symtable.symtable(source, filename, "exec")
    tables = list(_walk(top))

    defined = set(_IMPLICIT_NAMES)
    for symbol in top.get_symbols():
        if symbol.is_assigned() or symbol.is_imported() or symbol.is_namespace():
            defined.add(symbol.get_name())
    # `global x; x = 1` inside a function defines x for the module.
    for table in tables[1:]:
        for symbol in table.get_symbols():
            if symbol.is_declared_global() and symbol.is_assigned():
                defined.add(symbol.get_name())

    found = []
    for table in tables:
        for symbol in table.get_symbols():
            if not symbol.is_referenced() or symbol.get_name() in defined:
                continue
            resolves_globally = (
                not symbol.is_assigned() and not symbol.is_imported()
                and not symbol.is_namespace()
            ) if table is top else symbol.is_global()
            if resolves_globally:
                found.append(
                    f"{table.get_name()} (line {table.get_lineno()}): "
                    f"{symbol.get_name()}"
                )
    return sorted(set(found))


@pytest.mark.contracts
def test_checker_flags_a_name_read_from_a_sibling_function() -> None:
    # The shape of the minimum_machines incident: the callee reads a name that
    # is only a parameter of its caller.
    source = (
        "def build(machine_count=1):\n"
        "    return max(1, int(minimum_machines))\n"
        "def ensure(minimum_machines):\n"
        "    return build()\n"
    )
    assert undefined_names(source) == ["build (line 1): minimum_machines"]


@pytest.mark.contracts
def test_checker_accepts_names_bound_by_any_legitimate_route() -> None:
    source = (
        "import os\n"
        "from typing import Callable\n"
        "LIMIT = 3\n"
        "def f(a, *rest, key=None, **kw):\n"
        "    total = 0\n"
        "    while True:\n"
        "        if total >= LIMIT:\n"
        "            return remaining, os.sep, rest, kw, key, a\n"
        "        remaining = total\n"
        "        total += 1\n"
        "def g():\n"
        "    global STATE\n"
        "    STATE = 1\n"
        "def h():\n"
        "    inner = 2\n"
        "    return [inner + x for x in range(3)], lambda y: y + inner, STATE\n"
        "class C:\n"
        "    size = 1\n"
        "    def m(self):\n"
        "        return __class__, self.size, len([e for e in (1, 2)])\n"
        "try:\n"
        "    pass\n"
        "except Exception as exc:\n"
        "    print(exc)\n"
    )
    assert undefined_names(source) == []


@pytest.mark.contracts
def test_checker_flags_an_undefined_module_level_name() -> None:
    assert undefined_names("value = missing_constant + 1\n") == [
        "top (line 0): missing_constant"
    ]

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


def _raw_console_literals(tree: ast.Module) -> list[int]:
    """Line numbers of string expressions that begin with a raw-Lua console prefix."""
    owners = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    skipped = set()
    candidates = {}
    for node in ast.walk(tree):
        if isinstance(node, owners) and node.body and isinstance(node.body[0], ast.Expr):
            value = node.body[0].value
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                skipped.add(id(value))
        if isinstance(node, ast.JoinedStr):
            # Judge f-string pieces through their JoinedStr.
            skipped.update(id(part) for part in node.values)
        leading = _leading_text(node)
        if leading is not None and _RAW_LUA_PREFIX.match(leading[0]):
            candidates[id(node)] = node.lineno
    return sorted({line for key, line in candidates.items() if key not in skipped})


@pytest.mark.contracts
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
    assert _raw_console_literals(ast.parse(source)) == [1, 2, 3, 7, 8]  # c spans lines 3-4


@pytest.mark.contracts
def test_scanner_allows_real_docstrings_but_not_other_bare_strings() -> None:
    source = (
        '"""/sc is a console command; modules explain it."""\n'
        "class Probe:\n"
        '    """/sc is documented here too."""\n'
        "    async def read(self):\n"
        '        """/silent-command is the long spelling."""\n'
        '        "/sc rcon.print(1)"\n'
    )
    assert _raw_console_literals(ast.parse(source)) == [6]



@pytest.fixture(scope="session")
def source_findings():
    """Cache the results of all three scans while retaining only one AST at a time."""
    console_paths = {
        path
        for package in _SCANNED_PACKAGES
        for path in (ROOT / package).rglob("*.py")
    } | {ROOT / tool for tool in _SCANNED_TOOLS}
    console_paths -= {ROOT / gateway for gateway in _GATEWAY_MODULES}
    runtime_paths = {
        path
        for package in CHECKED_PACKAGES
        for path in (ROOT / package).rglob("*.py")
        if "__pycache__" not in path.parts
    }
    seen = set()
    undefined = []
    console = []

    def inspect(path):
        relative = path.relative_to(ROOT).as_posix()
        try:
            source, tree = read_python_source(path)
        except UnicodeDecodeError as exc:
            pytest.fail(f"{relative} is not valid UTF-8: {exc}")
        seen.add(path)
        if path in runtime_paths:
            undefined.extend(f"{relative}: {entry}" for entry in undefined_names(source, relative, tree=tree))
        if path in console_paths:
            console.extend(f"{relative}:{line}" for line in _raw_console_literals(tree))
        return tree

    imports = find_import_violations(ROOT, parse_module=inspect)
    for path in sorted((runtime_paths | console_paths) - seen):
        inspect(path)
    assert console_paths <= seen and runtime_paths <= seen
    return imports, undefined, console


@pytest.mark.training
def test_current_repository_obeys_import_firewall(source_findings) -> None:
    imports, _, _ = source_findings
    assert not imports, "\n".join(imports)


@pytest.mark.contracts
def test_runtime_packages_have_no_undefined_names(source_findings) -> None:
    _, undefined, _ = source_findings
    assert not undefined, "undefined names (would raise NameError):\n" + "\n".join(undefined)


@pytest.mark.contracts
def test_production_modules_send_raw_lua_only_through_the_live_base_gateway(source_findings) -> None:
    _, _, console = source_findings
    assert not console, (
        "raw-Lua console literals outside orchestrator/live_base.py; pass the bare Lua "
        "chunk to live_base.run_silent_command(client, lua) or live_base.silent_command(lua): "
        + ", ".join(console)
    )


@pytest.mark.contracts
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


@pytest.mark.training
@pytest.mark.parametrize(
    ("surface_name", "force_name"),
    [
        ("nauvis", "player"),
        ("planner-sandbox", "planner"),
        ("training/example", "player"),
        ("nauvis", "training-example"),
        ("training/example", "training-other"),
        ("training/Example", "training-Example"),
    ],
)
def test_training_identity_rejects_live_mismatched_and_noncanonical_names(
    surface_name: str,
    force_name: str,
) -> None:
    with pytest.raises(ValueError):
        assert_training_identity(surface_name, force_name)


@pytest.mark.training
def test_training_identity_accepts_exact_paired_names() -> None:
    assert_training_identity("training/mining-delivery-002a", "training-mining-delivery-002a")


@pytest.mark.training
@pytest.mark.parametrize(
    ("layer", "module_name"),
    [
        ("active", "training"),
        ("active", "training.contracts"),
        ("active", "experimental.legacy_autonomy"),
        ("training", "experimental.legacy_autonomy.rl_advisor"),
        ("training", "orchestrator.autonomous_builder"),
        ("training", "orchestrator.stage_transport"),
    ],
)
def test_runtime_import_firewall_rejects_forbidden_dependencies(
    layer: str,
    module_name: str,
) -> None:
    with pytest.raises(ImportError):
        assert_runtime_import_allowed(layer, module_name)


@pytest.mark.training
def test_training_import_firewall_allows_pure_current_dependencies() -> None:
    assert_runtime_import_allowed("training", "core.action_catalog")
    assert_runtime_import_allowed("training", "planners.resource_layouts")
    assert_runtime_import_allowed("training", "orchestrator.game_bridge")
