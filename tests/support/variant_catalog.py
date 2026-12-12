# Path: tests/support/variant_catalog.py | Purpose: Materialize patched catalogs in a disposable copy of their source documents.

import json
import shutil
from pathlib import Path

import pytest

from training import laya_variants


@pytest.fixture
def variant_catalog(tmp_path, monkeypatch):
    source_root = laya_variants.ROOT
    monkeypatch.setattr(laya_variants, "ROOT", tmp_path)
    monkeypatch.setattr(laya_variants, "GENERATED", tmp_path / "docs/rl/laya_variants/generated")

    def apply_variant(variant):
        catalog = Path(variant.get("catalog", laya_variants.MISSION_CATALOG))
        rules = json.loads((source_root / catalog).read_text())["rules"]
        for relative in {catalog, *(Path(rule["source"]) for rule in rules)}:
            destination = tmp_path / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_root / relative, destination)
        return laya_variants.apply(variant)

    return tmp_path, apply_variant
