# Path: core/schema_validation.py
# Purpose: Load JSON and report Draft 7 validation failures with contract paths.

import json
from collections.abc import Iterable
from pathlib import Path

from jsonschema import Draft7Validator
from jsonschema.exceptions import ValidationError


def load_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def require_no_schema_errors(errors: Iterable[ValidationError], label: str) -> None:
    errors = list(errors)
    if errors:
        messages = []
        for error in errors:
            path = "/".join(str(part) for part in error.path) if error.path else "<root>"
            messages.append(f"- {path}: {error.message}")
        raise ValueError(f"{label} validation FAILED:\n" + "\n".join(messages))


def validate_schema(payload: dict, schema_path: Path, label: str) -> None:
    validator = Draft7Validator(load_json(schema_path))
    require_no_schema_errors(validator.iter_errors(payload), label)
