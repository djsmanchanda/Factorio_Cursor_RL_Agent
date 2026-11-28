# Path: training/laya_offline_policy.py
# Purpose: Shared feature encoding, Advantage-Weighted GPU MLP training, and portable NumPy inference for Laya ops.

from __future__ import annotations

import json
import math
import random
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np

from training.laya_guided_policy import LEGACY_ENCODER_VERSION, SCIENCE_ENCODER_VERSION, option_features
from training.laya_research import SCIENCE_PACKS, research_decision_features

MODEL_FORMAT_VERSION = "laya-offline-awr-mlp-v1"

FAMILIES = (
    "produce", "extend", "foundation", "starter", "mall_slot", "grow",
    "steel", "reserve_steel_seed", "retire_starter", "research_labs",
    "scale_production", "production_service", "raise_stock_gate", "wait",
)
PRODUCTS = (
    "automation-science-pack", "logistic-science-pack",
    "chemical-science-pack", "production-science-pack",
    "sulfur", "engine-unit", "electric-furnace", "rail",
    "productivity-module", "advanced-circuit", "electronic-circuit",
    "plastic-bar", "steel-plate", "iron-plate", "copper-plate",
    "stone-brick", "pipe", "inserter", "transport-belt",
)
LAST_CODES = (
    "new", "ok", "material_shortage", "production_prerequisite_deferred",
    "temporary_mall_batch", "district_expansion_unbuildable",
)
BOOL_FLAGS = (
    "goal_need", "in_bottleneck", "deepest_bottleneck",
    "unmet_prerequisite_of_goal", "goal_has_unmet_prereq", "missing_science_pack",
    "starves_goal", "dips_goal_reserve", "inputs_missing", "scarce",
    "stock_target", "unchanged_failure", "waiting", "batch_active",
    "tried", "stuck", "borrow_blocked", "cell_lent",
    "after_success_same_family", "constructing",
)

_OPTION_DIM = (
    (len(FAMILIES) + 1)
    + (len(PRODUCTS) + 1)
    + (len(LAST_CODES) + 1)
    + len(BOOL_FLAGS)
    + 6   # numeric option stats
)
_SCIENCE_FLAGS = ("unmet_prerequisite_of_goal", "goal_has_unmet_prereq", "missing_science_pack")
FEATURE_DIMS = {
    LEGACY_ENCODER_VERSION: _OPTION_DIM + 12,
    SCIENCE_ENCODER_VERSION: _OPTION_DIM + 4 + 2 * (3 * len(SCIENCE_PACKS) + 2) + len(_SCIENCE_FLAGS),
}
FEATURE_DIM = FEATURE_DIMS[SCIENCE_ENCODER_VERSION]


def _one_hot_index(value: str | None, vocab: tuple[str, ...]) -> int:
    if value in vocab:
        return vocab.index(value)
    return len(vocab)


def _legacy_research_context(research: Mapping) -> list[float]:
    research_prev = (research.get("objective") or {}).get("previous") or {}
    produced = research_prev.get("produced") or {}
    labs = int(research_prev.get("labs") or 0)
    sci_counts = [int(produced.get(pack) or 0) for pack in SCIENCE_PACKS]
    return [
        *(1.0 if count > 0 else 0.0 for count in sci_counts),
        math.log1p(sci_counts[2]) / 5.0,
        math.log1p(sci_counts[3]) / 5.0,
        math.log1p(labs) / 3.0,
        1.0 if any(c > 0 for c in sci_counts) else 0.0,
    ]


def _science_research_context(research: Mapping) -> list[float]:
    facts = research_decision_features(research)
    counts = [facts[field][pack] for field in ("produced", "consumed", "lab_inventory") for pack in SCIENCE_PACKS]
    labs = [facts["labs"], facts["working_labs"]]
    # Each value has a companion presence bit. A measured zero has its bit set.
    return [
        value for count, scale in zip(counts + labs, [5.0] * len(counts) + [3.0] * len(labs), strict=True)
        for value in ((math.log1p(count) / scale, 1.0) if count is not None else (0.0, 0.0))
    ]


def extract_menu_features(
    state: Mapping, menu: Mapping, *, encoder_version: str = SCIENCE_ENCODER_VERSION,
) -> tuple[np.ndarray, list[dict]]:
    """Encode options in menu order as float32 rows of the requested feature version."""
    if encoder_version not in FEATURE_DIMS:
        raise ValueError(f"unsupported encoder version: {encoder_version!r}")
    dimension = FEATURE_DIMS[encoder_version]
    options = list(menu.get("options") or [])
    if not options:
        return np.zeros((0, dimension), dtype=np.float32), []
    feat_map = option_features(state, menu, encoder_version=encoder_version)
    research = (state.get("observation_digest") or {}).get("research") or {}
    legacy = encoder_version == LEGACY_ENCODER_VERSION
    science_ctx = _legacy_research_context(research) if legacy else _science_research_context(research)

    k = len(options)
    n_goal = sum(1 for o in options if feat_map[o["option_id"]].get("goal_need"))
    n_prereq = sum(1 for o in options if feat_map[o["option_id"]].get("unmet_prerequisite_of_goal"))
    n_unchanged = sum(1 for o in options if feat_map[o["option_id"]].get("unchanged_failure"))
    global_ctx = np.array([
        math.log1p(k) / 4.0,
        n_goal / k,
        n_prereq / k,
        n_unchanged / k,
        *science_ctx,
    ], dtype=np.float32)

    matrix = np.zeros((k, dimension), dtype=np.float32)
    rows: list[dict] = []
    fam_off = 0
    prod_off = fam_off + len(FAMILIES) + 1
    code_off = prod_off + len(PRODUCTS) + 1
    bool_off = code_off + len(LAST_CODES) + 1
    num_off = bool_off + len(BOOL_FLAGS)
    ctx_off = num_off + 6

    for idx, option in enumerate(options):
        f = feat_map[option["option_id"]]
        matrix[idx, fam_off + _one_hot_index(option.get("family"), FAMILIES)] = 1.0
        matrix[idx, prod_off + _one_hot_index(option.get("product"), PRODUCTS)] = 1.0
        matrix[idx, code_off + _one_hot_index(f.get("last_code"), LAST_CODES)] = 1.0
        for b_idx, key in enumerate(BOOL_FLAGS):
            if f.get(key):
                matrix[idx, bool_off + b_idx] = 1.0
        matrix[idx, num_off + 0] = math.log1p(max(0.0, float(f.get("shortage") or 0))) / 6.0
        matrix[idx, num_off + 1] = math.log1p(max(0.0, float(f.get("repeat_fails") or 0))) / 4.0
        matrix[idx, num_off + 2] = math.log1p(max(0.0, float(f.get("no_progress") or 0))) / 4.0
        matrix[idx, num_off + 3] = math.log1p(max(0.0, float(f.get("need_no_progress") or 0))) / 4.0
        matrix[idx, num_off + 4] = math.log1p(max(0.0, float(f.get("bill_items") or 0))) / 6.0
        matrix[idx, num_off + 5] = math.log1p(max(0.0, float(f.get("lendable_cells") or 0))) / 3.0
        matrix[idx, ctx_off:ctx_off + len(global_ctx)] = global_ctx
        if not legacy:
            matrix[idx, -len(_SCIENCE_FLAGS):] = [f[key] is not None for key in _SCIENCE_FLAGS]
        rows.append({"option_id": option["option_id"], "need_id": f["need"], "features": f})
    return matrix, rows


def trajectory_return(job: Mapping) -> float:
    """Real outcome-grounded scalar return for Advantage-Weighted Regression."""
    sr = job.get("strict_reached") or {}
    ra = job.get("research_acceptance") or {}
    prev = ra.get("previous") or {}
    produced = prev.get("produced") or {}
    consumed = prev.get("consumed") or {}
    blue_p = int(produced.get("chemical-science-pack") or 0)
    purple_p = int(produced.get("production-science-pack") or 0)
    blue_c = int(consumed.get("chemical-science-pack") or 0)
    purple_c = int(consumed.get("production-science-pack") or 0)
    units = float(ra.get("research_units") or 0.0)
    labs = int(prev.get("labs") or 0)

    ret = 0.0
    for cp in ("C2", "C3", "C4", "C5"):
        if sr.get(cp):
            ret += 0.5
    if sr.get("C6"):
        ret += 1.5
    if sr.get("C7"):
        ret += 8.0
    if sr.get("C8"):
        ret += 8.0
    if sr.get("C9") or ra.get("earned") is True:
        ret += 20.0
    if blue_p > 0:
        ret += 2.5 + 0.4 * math.log1p(blue_p)
    if purple_p > 0:
        ret += 2.5 + 0.4 * math.log1p(purple_p)
    if blue_c > 0 and purple_c > 0:
        ret += 4.0 + 0.6 * math.log1p(units)
    if labs > 0:
        ret += 0.25 * math.log1p(labs)
    fc = (job.get("faults") or {}).get("event_counts") or {}
    blocked = fc.get("blocked") or {}
    alloc_churn = int(blocked.get("compact_mall_allocation_changed") or 0)
    if alloc_churn > 0:
        ret -= min(2.0, 0.04 * alloc_churn)
    return float(ret)


def _silu(x: np.ndarray) -> np.ndarray:
    return x / (1.0 + np.exp(-np.clip(x, -30.0, 30.0)))


def _layer_norm(x: np.ndarray, weight: np.ndarray, bias: np.ndarray, eps: float = 1e-5) -> np.ndarray:
    mean = x.mean(axis=-1, keepdims=True)
    var = x.var(axis=-1, keepdims=True)
    return (x - mean) / np.sqrt(var + eps) * weight + bias


class LearnedOptionPolicy:
    """Portable NumPy inference wrapper for GPU-trained Laya AWR option-scoring MLPs."""

    authority = "learned_offline_awr"

    def __init__(
        self,
        model_path: Path | str,
        seed: int = 0,
        epsilon: float = 0.05,
        beta: float = 1.0,
        *,
        model_bytes: bytes | None = None,
    ) -> None:
        if not 0 <= epsilon <= 1:
            raise ValueError("epsilon must be in [0, 1]")
        if isinstance(beta, bool) or not isinstance(beta, (int, float)) or beta <= 0:
            raise ValueError("beta must be > 0")
        path = Path(model_path)
        payload = json.loads(path.read_text(encoding="utf-8") if model_bytes is None else model_bytes.decode("utf-8"))
        if payload.get("format_version") != MODEL_FORMAT_VERSION:
            raise ValueError(f"unsupported offline policy format: {payload.get('format_version')!r}")
        self.encoder_version = payload.get("encoder_version", LEGACY_ENCODER_VERSION)
        if self.encoder_version not in (LEGACY_ENCODER_VERSION, SCIENCE_ENCODER_VERSION):
            raise ValueError(f"unsupported encoder version: {self.encoder_version!r}")
        dimension = FEATURE_DIMS[self.encoder_version]
        if int(payload.get("feature_dim", -1)) != dimension:
            raise ValueError(f"feature_dim mismatch: model={payload.get('feature_dim')} expected={dimension}")
        self.model_path = str(path)
        self.rng = random.Random(seed)
        self.epsilon = float(epsilon)
        self.beta = float(beta)
        self.preferences = None
        self.model_ref = {
            "model_id": str(payload.get("model_id", MODEL_FORMAT_VERSION)),
            "model_hash": str(payload.get("model_hash", "sha256:" + "0" * 64)),
        }
        w = payload["weights"]
        self._mean = np.asarray(payload["feature_mean"], dtype=np.float32)
        self._std = np.asarray(payload["feature_std"], dtype=np.float32)
        self._w1 = np.asarray(w["fc1.weight"], dtype=np.float32)
        self._b1 = np.asarray(w["fc1.bias"], dtype=np.float32)
        self._ln1_w = np.asarray(w["ln1.weight"], dtype=np.float32)
        self._ln1_b = np.asarray(w["ln1.bias"], dtype=np.float32)
        self._w2 = np.asarray(w["fc2.weight"], dtype=np.float32)
        self._b2 = np.asarray(w["fc2.bias"], dtype=np.float32)
        self._ln2_w = np.asarray(w["ln2.weight"], dtype=np.float32)
        self._ln2_b = np.asarray(w["ln2.bias"], dtype=np.float32)
        self._w3 = np.asarray(w["head.weight"], dtype=np.float32)
        self._b3 = np.asarray(w["head.bias"], dtype=np.float32)

    def score_matrix(self, x: np.ndarray) -> np.ndarray:
        xn = (x - self._mean) / self._std
        h1 = _silu(_layer_norm(xn @ self._w1.T + self._b1, self._ln1_w, self._ln1_b))
        h2 = h1 + _silu(_layer_norm(h1 @ self._w2.T + self._b2, self._ln2_w, self._ln2_b))
        logits = (h2 @ self._w3.T + self._b3).reshape(-1)
        return logits

    def distribution(self, state: Mapping, menu: Mapping) -> list[dict]:
        matrix, rows = extract_menu_features(state, menu, encoder_version=self.encoder_version)
        if not rows:
            return []
        logits = self.score_matrix(matrix) * self.beta
        shifted = logits - float(np.max(logits))
        exp_w = np.exp(np.clip(shifted, -40.0, 0.0))
        probs = (1.0 - self.epsilon) * (exp_w / float(np.sum(exp_w))) + self.epsilon / len(rows)
        out = []
        for row, logit, prob in zip(rows, logits, probs):
            out.append({
                "option_id": row["option_id"],
                "need_id": row["need_id"],
                "weight": float(math.exp(max(-20.0, min(20.0, float(logit))))),
                "probability": float(prob),
                "rules": ["learned.offline_awr"],
                "features": row["features"],
            })
        return out

    def choose(self, state: Mapping, menu: Mapping) -> dict:
        rows = self.distribution(state, menu)
        pick = self.rng.choices(rows, weights=[r["probability"] for r in rows])[0]
        return {
            "need_id": pick["need_id"],
            "option_id": pick["option_id"],
            "probability": pick["probability"],
            "rules": pick["rules"],
            "distribution": rows,
        }


OFFLINE_DATASET_FORMAT = "laya-offline-dataset-v3"
OFFLINE_SPLIT_FORMAT = "laya-offline-lineage-seed-split-v1"


def offline_file_digest(path: Path) -> str:
    import hashlib

    with path.open("rb") as handle:
        return "sha256:" + hashlib.file_digest(handle, "sha256").hexdigest()


def offline_json_digest(value: Any) -> str:
    import hashlib

    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return "sha256:" + hashlib.sha256(canonical.encode()).hexdigest()


def write_offline_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")


def offline_run_slices(run_ids: np.ndarray) -> dict[int, slice]:
    if not len(run_ids):
        return {}
    starts = np.flatnonzero(np.r_[True, run_ids[1:] != run_ids[:-1], True])
    if not np.array_equal(run_ids[starts[:-1]], np.arange(len(starts) - 1)):
        raise ValueError("Dataset run ids must be contiguous, ordered and zero-based")
    return {run: slice(lo, hi) for run, (lo, hi) in enumerate(zip(starts[:-1], starts[1:]))}


def load_offline_dataset(path: Path | str) -> tuple[dict, dict]:
    path = Path(path)
    manifest_path = path.with_suffix(".manifest.json")
    if not manifest_path.is_file():
        raise ValueError(f"{path}: provenance manifest required; re-extract retained journals for science-v3")
    manifest = json.loads(manifest_path.read_bytes())
    if manifest.get("format") != OFFLINE_DATASET_FORMAT or manifest.get("encoder_version") != SCIENCE_ENCODER_VERSION:
        raise ValueError(f"{path}: unsupported dataset or encoder version; re-extract for science-v3")
    identity = {key: value for key, value in manifest.items() if key != "dataset_id"}
    if offline_json_digest(identity) != manifest.get("dataset_id") or offline_file_digest(path) != manifest.get("dataset_sha256"):
        raise ValueError(f"{path}: dataset or provenance manifest digest mismatch")
    with np.load(path, allow_pickle=False) as archive:
        data = dict(archive)
    offsets, x, chosen = data["offsets"], data["flat_x"], data["chosen"]
    if (not len(chosen) or x.ndim != 2 or x.shape[1] != FEATURE_DIMS[SCIENCE_ENCODER_VERSION]
            or offsets.shape != (len(chosen) + 1,) or offsets[0] != 0 or offsets[-1] != len(x)
            or np.any(np.diff(offsets) < 2) or np.any(chosen < 0) or np.any(chosen >= np.diff(offsets))):
        raise ValueError(f"{path}: invalid choice-point arrays")
    if any(data[key].shape != chosen.shape for key in (
        "returns", "run_ids", "guided_top1", "guided_p", "guided_exact", "decision_indices",
    )):
        raise ValueError(f"{path}: decision arrays have inconsistent lengths")
    if not np.isfinite(data["returns"]).all():
        raise ValueError(f"{path}: non-finite trajectory returns")
    if np.any(data["guided_exact"] & ~np.isfinite(data["guided_p"])):
        raise ValueError(f"{path}: missing guided probabilities marked as exact")
    runs = offline_run_slices(data["run_ids"])
    included = [row for row in manifest["runs"] if row["disposition"] == "included"]
    if [row["run_id"] for row in included] != list(runs) or any(
        row["decisions"] != runs[row["run_id"]].stop - runs[row["run_id"]].start for row in included
    ):
        raise ValueError(f"{path}: run provenance does not match decision arrays")
    return data, manifest


def offline_split(manifest: Mapping, seed: int) -> dict:
    """Keep each connected component of factory lineage, generation and paired seed together."""
    rows = [row for row in manifest["runs"] if row["disposition"] == "included"]
    parent = list(range(len(rows)))

    def root(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    seen: dict[tuple, int] = {}
    identities, digests = set(), set()
    for index, row in enumerate(rows):
        if not (row.get("factory_lineage") and row.get("generation") and type(row.get("paired_seed")) is int
                and row.get("source_run") and row.get("source_host") and row.get("journal_sha256")
                and row.get("bundle_verified") is True):
            raise ValueError(f"Included run {row['run_id']} lacks required split provenance")
        identity = (row["source_host"], row["source_run"])
        if identity in identities or row["journal_sha256"] in digests:
            raise ValueError("Dataset contains duplicate source trajectories; re-extract or merge retained journals")
        identities.add(identity)
        digests.add(row["journal_sha256"])
        keys = [("lineage", row["factory_lineage"]), ("generation", row["generation"]), ("seed", row["paired_seed"])]
        if row.get("parent_factory_lineage"):
            keys.append(("lineage", row["parent_factory_lineage"]))
        if row.get("factory_origin_run"):
            keys.append(("origin_run", row["factory_origin_run"]))
        if row.get("factory_save_sha256"):
            keys.append(("save", row["factory_save_sha256"].removeprefix("sha256:")))
        keys.extend(("generation", ancestor) for ancestor in row.get("ancestor_generations", []))
        keys.extend(("save", ancestor) for ancestor in row.get("ancestor_factory_saves", []))
        for key in keys:
            parent[root(index)] = root(seen.setdefault(key, index))

    components: dict[int, list[dict]] = {}
    for index, row in enumerate(rows):
        components.setdefault(root(index), []).append(row)
    if len(components) < 3:
        lineages = len({row["factory_lineage"] for row in rows})
        seeds = len({row["paired_seed"] for row in rows})
        raise ValueError(
            f"Need at least 3 independent factory-lineage/paired-seed groups for train, selection and holdout; "
            f"found {len(components)} across {lineages} lineages and {seeds} paired seeds. "
            "Add frozen cohorts with disjoint factory ancestry and seed ranges."
        )
    groups = []
    for component in components.values():
        provenance = {
            "factory_lineages": sorted({row["factory_lineage"] for row in component}),
            "parent_factory_lineages": sorted({row["parent_factory_lineage"] for row in component
                                                if row.get("parent_factory_lineage")}),
            "generations": sorted({row["generation"] for row in component}),
            "ancestor_generations": sorted({value for row in component for value in row.get("ancestor_generations", [])}),
            "ancestor_factory_saves": sorted({value for row in component for value in row.get("ancestor_factory_saves", [])}),
            "starter_substrates": sorted({value for row in component for value in row.get("starter_substrates", [])}),
            "paired_seeds": sorted({row["paired_seed"] for row in component}),
        }
        groups.append({
            "group_id": offline_json_digest(provenance), **provenance,
            "run_ids": sorted(row["run_id"] for row in component),
        })
    # Reserve whole smaller groups for evaluation, keeping the bulk of decisions available to fit.
    # The seeded tie-breaker and size use provenance only, independent of any observed result.
    groups.sort(key=lambda group: (len(group["run_ids"]), offline_json_digest([seed, group["group_id"]])))
    n_eval = max(1, round(len(groups) * 0.15))
    for i, group in enumerate(groups):
        group["split"] = ("holdout" if i % 2 == 0 else "selection") if i < 2 * n_eval else "train"
    split = {
        "format": OFFLINE_SPLIT_FORMAT, "dataset_id": manifest["dataset_id"], "split_seed": seed,
        "method": "connected factory ancestry and paired seeds; smaller groups held out; seeded tie-breaker; outcome-blind",
        "scope": "C0 starter substrates are recorded but do not join independently grown factories. "
                 "Groups sharing a C0 substrate cannot test terrain generalization.",
        "groups": groups,
    }
    split["split_id"] = offline_json_digest(split)
    return split


def train_awr_mlp(
    dataset_path: Path | str,
    output_dir: Path | str,
    *,
    epochs: int = 40,
    batch_size: int = 256,
    lr: float = 1e-3,
    hidden_dim: int = 128,
    awr_temp: float = 1.0,
    seed: int = 42,
    split_seed: int = 42,
    device: str | None = None,
    cpu_threads: int = 2,
) -> dict[str, Any]:
    """Use disjoint groups to fit, select an epoch, and replay its behavior on held-out menus."""
    import time

    import torch
    import torch.nn as nn
    import torch.nn.functional as F

    started = time.monotonic()
    if min(epochs, batch_size, hidden_dim, cpu_threads) < 1 or not all(
        math.isfinite(value) and value > 0 for value in (lr, awr_temp)
    ):
        raise ValueError("Positive training sizes, learning rate and AWR temperature are required")
    data, manifest = load_offline_dataset(dataset_path)
    split = offline_split(manifest, split_seed)
    x, offsets, chosen = data["flat_x"], data["offsets"], data["chosen"]
    slices = offline_run_slices(data["run_ids"])
    runs = {row["run_id"]: row for row in manifest["runs"] if row["disposition"] == "included"}
    split_runs = {
        name: sorted(rid for group in split["groups"] if group["split"] == name for rid in group["run_ids"])
        for name in ("train", "selection", "holdout")
    }
    indices = {
        name: np.concatenate([np.arange(slices[rid].start, slices[rid].stop) for rid in ids])
        for name, ids in split_runs.items()
    }
    train_idx = indices["train"]
    if len(train_idx) < 20:
        raise ValueError(f"Training groups contain only {len(train_idx)} decisions; at least 20 required")

    def option_rows(ids: list[int]):
        for rid in ids:
            decisions = slices[rid]
            yield x[offsets[decisions.start]:offsets[decisions.stop]]

    # Train-only moments, accumulated in float64 without duplicating the option matrix.
    count = 0
    sums = np.zeros(x.shape[1], dtype=np.float64)
    squares = np.zeros_like(sums)
    for part in option_rows(split_runs["train"]):
        count += len(part)
        sums += part.sum(axis=0, dtype=np.float64)
        squares += np.einsum("ij,ij->j", part, part, dtype=np.float64)
    mean = sums / count
    std = np.sqrt(np.maximum(squares / count - mean ** 2, 0))
    active = std >= 1e-3
    feat_mean = mean.astype(np.float32)
    feat_std = np.maximum(std, 1e-3).astype(np.float32)

    returns = data["returns"]
    ret_mean = float(returns[train_idx].mean(dtype=np.float64))
    ret_std = max(float(returns[train_idx].std(dtype=np.float64)), 1e-3)
    advantage = (returns - ret_mean) / ret_std
    weights = np.clip(np.exp(np.clip(advantage / awr_temp, -5.0, 5.0)), 0.05, 25.0)
    weights = (weights / weights[train_idx].mean()).astype(np.float32)
    science = np.asarray([runs[rid]["science_positive"] for rid in data["run_ids"]], dtype=bool)

    class ScorerMLP(nn.Module):
        def __init__(self, in_dim: int, hid: int) -> None:
            super().__init__()
            self.fc1 = nn.Linear(in_dim, hid)
            self.ln1 = nn.LayerNorm(hid)
            self.fc2 = nn.Linear(hid, hid)
            self.ln2 = nn.LayerNorm(hid)
            self.head = nn.Linear(hid, 1)

        def forward(self, rows: torch.Tensor) -> torch.Tensor:
            h1 = F.silu(self.ln1(self.fc1(rows)))
            h2 = h1 + F.silu(self.ln2(self.fc2(h1)))
            return self.head(h2).squeeze(-1)

    torch.set_num_threads(cpu_threads)
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    dev = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
    model = ScorerMLP(x.shape[1], hidden_dim).to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)
    lengths = np.diff(offsets)
    x_t = torch.from_numpy(x).to(dev)
    offset_t = torch.from_numpy(offsets[:-1]).to(dev)
    chosen_t = torch.from_numpy(chosen).to(dev)
    weight_t = torch.from_numpy(weights).to(dev)
    mean_t = torch.from_numpy(feat_mean).to(dev)
    std_t = torch.from_numpy(feat_std).to(dev)
    active_t = torch.from_numpy(active).to(dev)
    coords = torch.arange(int(lengths.max()), device=dev)
    beta = float(manifest["guided_control"]["beta"])
    epsilon = float(manifest["guided_control"]["epsilon"])

    def batch_logits(batch: np.ndarray) -> tuple[torch.Tensor, torch.Tensor]:
        batch_t = torch.from_numpy(batch).to(dev)
        width = int(lengths[batch].max())
        valid = coords[:width].unsqueeze(0) < torch.from_numpy(lengths[batch]).to(dev).unsqueeze(1)
        positions = offset_t[batch_t, None] + coords[None, :width]
        rows = x_t[positions.masked_fill(~valid, 0)]
        normalized = ((rows - mean_t) / std_t).masked_fill(~active_t, 0.0)
        return model(normalized).masked_fill(~valid, -torch.inf), batch_t

    def replay(which: np.ndarray, *, diagnostics: bool = False) -> dict:
        losses, top1, top3, probabilities = [], [], [], []
        model.eval()
        with torch.no_grad():
            for start in range(0, len(which), batch_size):
                batch = which[start:start + batch_size]
                logits, ids = batch_logits(batch)
                target = chosen_t[ids]
                losses.append(F.cross_entropy(logits, target, reduction="none").cpu().numpy())
                if diagnostics:
                    scaled = logits * beta
                    shifted = scaled - scaled.amax(dim=1, keepdim=True)
                    softened = shifted.clamp(min=-40.0).masked_fill(~logits.isfinite(), -torch.inf)
                    distribution = (1.0 - epsilon) * softened.softmax(dim=1)
                    floor = epsilon / torch.from_numpy(lengths[batch]).to(dev)
                    distribution = (distribution + floor[:, None]).masked_fill(~logits.isfinite(), -torch.inf)
                    order = torch.argsort(distribution, dim=1, descending=True, stable=True)
                    top1.append((order[:, 0] == target).cpu().numpy())
                    top3.append((order[:, :3] == target[:, None]).any(dim=1).cpu().numpy())
                    probabilities.append(distribution.gather(1, target[:, None]).squeeze(1).cpu().numpy())
        result = {"awr_loss": float(np.average(np.concatenate(losses), weights=weights[which]))}
        if not diagnostics:
            return result

        labels = data["run_ids"][which]
        positive = science[which]
        hit1, hit3, model_p = map(np.concatenate, (top1, top3, probabilities))
        guide_p, guide_hit = data["guided_p"][which], data["guided_top1"][which]
        eligible = np.isfinite(guide_p)
        exact = data["guided_exact"][which]
        result.update({
            "decisions": len(which),
            "behavior_agreement": {"all": _agreement(hit1, model_p, labels), "top3": float(hit3.mean()),
                                   "science_positive_trajectories": _agreement(hit1[positive], model_p[positive], labels[positive])},
            "matched_guided_replay": {},
        })
        for name, mask in (("complete_inputs", eligible & exact), ("projected_historical_inputs", eligible & ~exact),
                           ("projected_science_positive_trajectories", eligible & ~exact & positive)):
            result["matched_guided_replay"][name] = {
                "learned": _agreement(hit1[mask], model_p[mask], labels[mask]),
                "doc_guided_control": _agreement(guide_hit[mask], guide_p[mask], labels[mask]),
            }
        result["guided_unavailable_decisions"] = int((~eligible).sum())
        return result

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    split_path = out / "split_manifest.json"
    if split_path.exists() and json.loads(split_path.read_bytes()) != split:
        raise ValueError(f"{split_path}: experiment already has a different immutable split; use another output directory")
    write_offline_json(split_path, split)

    history = []
    best_loss = math.inf
    best_epoch = None
    best_state = None
    for epoch in range(1, epochs + 1):
        model.train()
        perm = rng.permutation(train_idx)
        weighted_loss = 0.0
        for start in range(0, len(perm), batch_size):
            logits, ids = batch_logits(perm[start:start + batch_size])
            per_decision = F.cross_entropy(logits, chosen_t[ids], reduction="none")
            batch_weights = weight_t[ids]
            total = (per_decision * batch_weights).sum()
            opt.zero_grad(set_to_none=True)
            (total / batch_weights.sum()).backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            opt.step()
            weighted_loss += float(total.detach())
        sched.step()
        selected = replay(indices["selection"])
        rec = {"epoch": epoch, "train_awr_loss": weighted_loss / float(weights[train_idx].sum()),
               "selection_awr_loss": selected["awr_loss"]}
        history.append(rec)
        print(json.dumps(rec), flush=True)
        if selected["awr_loss"] < best_loss:
            best_loss = selected["awr_loss"]
            best_epoch = epoch
            best_state = {key: weight.detach().cpu().clone() for key, weight in model.state_dict().items()}
    if best_state is None:
        raise ValueError("No epoch had a finite selection loss")
    model.load_state_dict(best_state)
    # The NumPy runtime reads these weights directly. Zero every untrained input
    # column so future availability of native telemetry cannot act through it.
    with torch.no_grad():
        model.fc1.weight[:, ~active_t] = 0.0
    metrics = {name: replay(which, diagnostics=True) for name, which in indices.items()}
    for name, ids in split_runs.items():
        metrics[name].update(_split_coverage([runs[rid] for rid in ids], option_rows(ids), active))

    train_config = {
        "seed": seed, "epochs": epochs, "batch_size": batch_size, "lr": lr, "hidden_dim": hidden_dim,
        "awr_temp": awr_temp, "cpu_threads": cpu_threads, "torch": str(torch.__version__),
        "numpy": np.__version__, "device": str(dev), "trainer_sha256": offline_file_digest(Path(__file__)),
    }
    weights_json = {key: weight.detach().cpu().numpy().tolist() for key, weight in model.state_dict().items()}
    model_payload = {
        "format_version": MODEL_FORMAT_VERSION, "encoder_version": SCIENCE_ENCODER_VERSION,
        "feature_dim": int(x.shape[1]), "hidden_dim": hidden_dim, "feature_mean": feat_mean.tolist(),
        "feature_std": feat_std.tolist(), "weights": weights_json,
        "inactive_feature_indices": np.flatnonzero(~active).tolist(),
        "dataset_id": manifest["dataset_id"], "split_id": split["split_id"],
    }
    model_hash = offline_json_digest(model_payload)
    model_payload.update(model_hash=model_hash, model_id=f"laya-awr-science-v3-{model_hash[7:19]}")
    model_path = out / "policy_model.json"
    write_offline_json(model_path, model_payload)
    report = {
        "status": "completed", "elapsed_seconds": round(time.monotonic() - started, 2),
        "dataset": str(dataset_path), "dataset_id": manifest["dataset_id"],
        "dataset_sha256": manifest["dataset_sha256"], "split_path": str(split_path), "split_id": split["split_id"],
        "encoder_version": SCIENCE_ENCODER_VERSION, "train_config": train_config, "selected_epoch": best_epoch,
        "return_normalization": {"source": "train", "mean": ret_mean, "std": ret_std},
        "model_path": str(model_path), "model_hash": model_hash, "model_file_sha256": offline_file_digest(model_path),
        "guided_control": {key: value for key, value in manifest["guided_control"].items() if key != "preferences"},
        "feature_provenance": {name: manifest[name] for name in (
            "encoder_sha256", "research_projection_sha256", "research_module_sha256",
        )},
        "outcome_label": manifest["outcome_label"],
        "source_run_dispositions": {
            disposition: sum(row["disposition"] == disposition for row in manifest["runs"])
            for disposition in sorted({row["disposition"] for row in manifest["runs"]})
        },
        "scope": "Logged-choice agreement and log loss on fixed menus. Factory outcomes require a prospective cohort.",
        "splits": metrics, "history": history,
    }
    write_offline_json(out / "training_report.json", report)
    return report


def _agreement(hits: np.ndarray, probabilities: np.ndarray, runs: np.ndarray) -> dict:
    if len(hits) == 0:
        return {"decisions": 0, "runs": 0, "top1": None, "run_macro_top1": None, "chosen_nll": None}
    _, dense_ids = np.unique(runs, return_inverse=True)
    per_run = np.bincount(dense_ids, weights=hits) / np.bincount(dense_ids)
    return {
        "decisions": len(hits), "runs": len(per_run), "top1": float(hits.mean()),
        "run_macro_top1": float(per_run.mean()), "chosen_nll": float(-np.log(probabilities.clip(1e-12)).mean()),
    }


def _split_coverage(runs: list[dict], feature_rows, active: np.ndarray) -> dict:
    nonzero = np.zeros(len(active), dtype=np.int64)
    total = 0
    for part in feature_rows:
        total += len(part)
        nonzero += np.count_nonzero(part, axis=0)
    count_features = [f"{field}.{pack}" for field in ("produced", "consumed", "lab_inventory")
                      for pack in SCIENCE_PACKS] + ["labs", "working_labs"]
    context_names = [name for count in count_features for name in (count, f"{count}.present")]
    context_names.extend(f"{key}.present" for key in _SCIENCE_FLAGS)
    first_context = len(active) - len(context_names)
    return {
        "runs": len(runs), "terminal_timeouts": sum(row["status"] == "timeout" for row in runs),
        "science_positive_runs": sum(row["science_positive"] for row in runs),
        "strict_c7_runs": sum(row["strict_c7"] for row in runs),
        "strict_c9_runs": sum(row["strict_c9"] for row in runs),
        "earned_research_runs": sum(row["earned_research"] for row in runs),
        "factory_lineages": sorted({row["factory_lineage"] for row in runs}),
        "generations": sorted({row["generation"] for row in runs}),
        "paired_seeds": len({row["paired_seed"] for row in runs}),
        "checkpoint_bundles_verified": sum(row["bundle_verified"] for row in runs),
        "creator_manifests_verified": sum(bool(row.get("creator_manifest_verified")) for row in runs),
        "starter_substrates": sorted({value for row in runs for value in row.get("starter_substrates", [])}),
        "encoded_option_rows": total,
        "science_v3_feature_coverage": [
            {"feature_index": i, "name": name, "nonzero_option_rows": int(nonzero[i]), "fit_active": bool(active[i])}
            for i, name in enumerate(context_names, start=first_context)
        ],
    }
