# Path: tests/support/source_ast.py | Purpose: Parse each module once for the session's shared static analysis.

import ast
from pathlib import Path


def read_python_source(path: Path) -> tuple[str, ast.Module]:
    source = path.read_text(encoding="utf-8")
    return source, ast.parse(source, filename=str(path))
