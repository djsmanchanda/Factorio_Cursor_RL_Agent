# Path: training/laya_policy_artifact.py | Purpose: Verify and load the exact inference bytes selected by a Laya variant.
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PolicyArtifact:
    path: Path
    sha256: str
    data: bytes

    def policy(self, seed, **options):
        from training.laya_offline_policy import LearnedOptionPolicy

        policy = LearnedOptionPolicy(self.path, seed=seed, model_bytes=self.data, **options)
        policy.inference_artifact = self
        policy.model_ref["model_hash"] = f"sha256:{self.sha256}"
        return policy


def require_sha256(digest):
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("model_sha256 must be a full lowercase SHA-256 digest")
    return digest


def model_pin(options):
    if "model_path" not in options and "model_sha256" not in options:
        return None
    path = options.get("model_path")
    if not isinstance(path, str) or not path.strip():
        raise ValueError("model_path must name an inference JSON file")
    return Path(path), require_sha256(options.get("model_sha256"))


def read_artifact(path, digest):
    require_sha256(digest)
    path = Path(path)
    try:
        data = path.read_bytes()
    except OSError as error:
        raise ValueError(f"inference artifact unavailable: {path}: {error.strerror}") from error
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"inference artifact SHA-256 mismatch: {path}")
    return PolicyArtifact(path, digest, data)


def variant_policy(root, catalog, options, seed, *, selection, frozen_model=None):
    from training.laya_clean_runner import ExplorationPolicy
    from training.laya_guided_policy import GuidedPolicy, load_preferences

    if selection == "exploration":
        if frozen_model is not None:
            raise ValueError("a frozen model requires the guided policy selection")
        return ExplorationPolicy(seed)
    pin = model_pin(options)
    if pin is None:
        if frozen_model is not None:
            raise ValueError("a frozen model requires a pinned learned variant")
        return GuidedPolicy(seed, preferences=load_preferences(root / catalog), **options)
    path, digest = pin
    learned_options = {key: value for key, value in options.items() if key not in {"model_path", "model_sha256"}}
    artifact = read_artifact(frozen_model if frozen_model is not None else root / path.expanduser(), digest)
    return artifact.policy(seed, **learned_options)
