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

from training.laya_guided_policy import option_features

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

FEATURE_DIM = (
    (len(FAMILIES) + 1)
    + (len(PRODUCTS) + 1)
    + (len(LAST_CODES) + 1)
    + len(BOOL_FLAGS)
    + 6   # numeric option stats
    + 12  # global context stats
)


def _one_hot_index(value: str | None, vocab: tuple[str, ...]) -> int:
    if value in vocab:
        return vocab.index(value)
    return len(vocab)


def extract_menu_features(state: Mapping, menu: Mapping) -> tuple[np.ndarray, list[dict]]:
    """Encode every legal menu option into a dense float32 matrix of shape (K, FEATURE_DIM)."""
    options = list(menu.get("options") or [])
    if not options:
        return np.zeros((0, FEATURE_DIM), dtype=np.float32), []
    feat_map = option_features(state, menu)

    research_prev = ((((state.get("observation_digest") or {}).get("research") or {}).get("objective") or {})
                     .get("previous") or {})
    produced = research_prev.get("produced") or {}
    labs = int(research_prev.get("labs") or 0)
    sci_counts = [
        int(produced.get("automation-science-pack") or 0),
        int(produced.get("logistic-science-pack") or 0),
        int(produced.get("chemical-science-pack") or 0),
        int(produced.get("production-science-pack") or 0),
    ]

    k = len(options)
    n_goal = sum(1 for o in options if feat_map[o["option_id"]].get("goal_need"))
    n_prereq = sum(1 for o in options if feat_map[o["option_id"]].get("unmet_prerequisite_of_goal"))
    n_unchanged = sum(1 for o in options if feat_map[o["option_id"]].get("unchanged_failure"))
    global_ctx = np.array([
        math.log1p(k) / 4.0,
        n_goal / k,
        n_prereq / k,
        n_unchanged / k,
        1.0 if sci_counts[0] > 0 else 0.0,
        1.0 if sci_counts[1] > 0 else 0.0,
        1.0 if sci_counts[2] > 0 else 0.0,
        1.0 if sci_counts[3] > 0 else 0.0,
        math.log1p(sci_counts[2]) / 5.0,
        math.log1p(sci_counts[3]) / 5.0,
        math.log1p(labs) / 3.0,
        1.0 if any(c > 0 for c in sci_counts) else 0.0,
    ], dtype=np.float32)

    matrix = np.zeros((k, FEATURE_DIM), dtype=np.float32)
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
        matrix[idx, ctx_off:] = global_ctx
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
    ) -> None:
        if not 0 <= epsilon <= 1:
            raise ValueError("epsilon must be in [0, 1]")
        if isinstance(beta, bool) or not isinstance(beta, (int, float)) or beta <= 0:
            raise ValueError("beta must be > 0")
        path = Path(model_path)
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("format_version") != MODEL_FORMAT_VERSION:
            raise ValueError(f"unsupported offline policy format: {payload.get('format_version')!r}")
        if int(payload.get("feature_dim", -1)) != FEATURE_DIM:
            raise ValueError(f"feature_dim mismatch: model={payload.get('feature_dim')} expected={FEATURE_DIM}")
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
        matrix, rows = extract_menu_features(state, menu)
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
    device: str | None = None,
) -> dict[str, Any]:
    """Train a listwise AWR option-scoring MLP on GPU (or CPU fallback) and export portable JSON weights."""
    import hashlib
    import time
    import torch
    import torch.nn as nn
    import torch.nn.functional as F

    started = time.time()
    torch.set_num_threads(min(2, max(1, torch.get_num_threads())))
    torch.manual_seed(seed)
    np.random.seed(seed)
    dev = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))

    data = np.load(dataset_path, allow_pickle=False)
    flat_x = data["flat_x"].astype(np.float32)       # (N_opts, D)
    offsets = data["offsets"].astype(np.int64)        # (N_dec + 1,)
    chosen = data["chosen"].astype(np.int64)          # (N_dec,)
    step_returns = data["returns"].astype(np.float32) # (N_dec,)
    run_ids = data["run_ids"].astype(np.int64)        # (N_dec,)
    guided_top1 = data["guided_hit"].astype(np.float32)  # (N_dec,)
    is_winner = data["is_winner"].astype(np.bool_)    # (N_dec,)

    n_dec = len(chosen)
    if n_dec < 20:
        raise ValueError(f"Dataset too small ({n_dec} decisions)")

    # Group split by run_id (85% train / 15% val, stratified by winner runs so val includes C7/science runs!)
    unique_runs = np.unique(run_ids)
    run_win = {int(r): bool(np.any(is_winner[run_ids == r])) for r in unique_runs}
    win_runs = [r for r in unique_runs if run_win[int(r)]]
    lose_runs = [r for r in unique_runs if not run_win[int(r)]]
    rng = np.random.default_rng(seed)
    rng.shuffle(win_runs)
    rng.shuffle(lose_runs)
    n_val_win = max(1, int(round(0.15 * len(win_runs)))) if len(win_runs) > 1 else 0
    n_val_lose = max(1, int(round(0.15 * len(lose_runs)))) if len(lose_runs) > 1 else 0
    val_run_set = set(win_runs[:n_val_win].tolist() if hasattr(win_runs, "tolist") else win_runs[:n_val_win]) | set(
        lose_runs[:n_val_lose].tolist() if hasattr(lose_runs, "tolist") else lose_runs[:n_val_lose]
    )
    val_mask = np.array([int(r) in val_run_set for r in run_ids], dtype=np.bool_)
    train_idx = np.nonzero(~val_mask)[0]
    val_idx = np.nonzero(val_mask)[0]

    # Fit feature standardization strictly on training decisions.
    train_opt_slices = [flat_x[offsets[i]:offsets[i + 1]] for i in train_idx]
    train_opts_all = np.concatenate(train_opt_slices, axis=0)
    feat_mean = train_opts_all.mean(axis=0).astype(np.float32)
    feat_std = np.maximum(train_opts_all.std(axis=0), 1e-3).astype(np.float32)
    norm_x = (flat_x - feat_mean) / feat_std

    # Advantage-Weighted Regression weights (standardized over training set).
    tr_ret = step_returns[train_idx]
    ret_mean = float(tr_ret.mean())
    ret_std = max(float(tr_ret.std()), 1e-3)
    adv_all = (step_returns - ret_mean) / ret_std
    weights_all = np.clip(np.exp(np.clip(adv_all / max(awr_temp, 0.1), -5.0, 5.0)), 0.05, 25.0).astype(np.float32)
    # Normalize mean train weight to 1.0 for stable optimizer scaling.
    weights_all = weights_all / float(weights_all[train_idx].mean())

    class ScorerMLP(nn.Module):
        def __init__(self, in_dim: int, hid: int) -> None:
            super().__init__()
            self.fc1 = nn.Linear(in_dim, hid)
            self.ln1 = nn.LayerNorm(hid)
            self.fc2 = nn.Linear(hid, hid)
            self.ln2 = nn.LayerNorm(hid)
            self.head = nn.Linear(hid, 1)

        def forward(self, x: torch.Tensor) -> torch.Tensor:
            h1 = F.silu(self.ln1(self.fc1(x)))
            h2 = h1 + F.silu(self.ln2(self.fc2(h1)))
            return self.head(h2).squeeze(-1)

    model = ScorerMLP(flat_x.shape[1], hidden_dim).to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=max(1, epochs))

    # Pre-move normalized features to GPU once (~50-200 MB fits easily in 6.5 GiB RTX 4060 VRAM!).
    norm_x_t = torch.from_numpy(norm_x).to(dev)
    chosen_t = torch.from_numpy(chosen).to(dev)
    weights_t = torch.from_numpy(weights_all).to(dev)

    def eval_split(indices: np.ndarray) -> dict[str, float]:
        model.eval()
        tot_loss, tot_w = 0.0, 0.0
        top1_all, top3_all, n_all = 0, 0, 0
        top1_win, top3_win, n_win = 0, 0, 0
        with torch.no_grad():
            for start in range(0, len(indices), 512):
                batch = indices[start:start + 512]
                # Gather concatenated options for this batch
                slices = [norm_x_t[offsets[i]:offsets[i + 1]] for i in batch]
                lengths = [int(offsets[i + 1] - offsets[i]) for i in batch]
                cat_x = torch.cat(slices, dim=0)
                all_logits = model(cat_x)
                pos = 0
                for b_i, ln in zip(batch, lengths):
                    lg = all_logits[pos:pos + ln]
                    pos += ln
                    tgt = int(chosen[b_i])
                    w_val = float(weights_all[b_i])
                    loss_val = float(F.cross_entropy(lg.unsqueeze(0), chosen_t[b_i].unsqueeze(0)).item())
                    tot_loss += w_val * loss_val
                    tot_w += w_val
                    order = torch.argsort(lg, descending=True)
                    hit1 = int(int(order[0].item()) == tgt)
                    hit3 = int(tgt in [int(x) for x in order[:min(3, ln)].tolist()])
                    top1_all += hit1
                    top3_all += hit3
                    n_all += 1
                    if is_winner[b_i]:
                        top1_win += hit1
                        top3_win += hit3
                        n_win += 1
        return {
            "awr_loss": tot_loss / max(tot_w, 1e-9),
            "top1_all": top1_all / max(n_all, 1),
            "top3_all": top3_all / max(n_all, 1),
            "top1_winners": top1_win / max(n_win, 1),
            "top3_winners": top3_win / max(n_win, 1),
            "n_decisions": n_all,
            "n_winner_decisions": n_win,
        }

    best_val_loss = float("inf")
    best_state = None
    history = []

    for epoch in range(1, epochs + 1):
        model.train()
        perm = rng.permutation(train_idx)
        ep_loss, ep_w = 0.0, 0.0
        for start in range(0, len(perm), batch_size):
            batch = perm[start:start + batch_size]
            lengths = [int(offsets[i + 1] - offsets[i]) for i in batch]
            max_k = max(lengths)
            # Vectorized padded batch on GPU -> full RTX 4060 throughput!
            bsz = len(batch)
            x_pad = torch.zeros((bsz, max_k, flat_x.shape[1]), dtype=torch.float32, device=dev)
            mask = torch.full((bsz, max_k), -1e9, dtype=torch.float32, device=dev)
            for bi, (idx_i, ln) in enumerate(zip(batch, lengths)):
                x_pad[bi, :ln] = norm_x_t[offsets[idx_i]:offsets[idx_i + 1]]
                mask[bi, :ln] = 0.0
            logits = model(x_pad.view(-1, flat_x.shape[1])).view(bsz, max_k) + mask
            targets = chosen_t[batch]
            bw = weights_t[batch]
            per_ex = F.cross_entropy(logits, targets, reduction="none")
            loss = (per_ex * bw).sum() / bw.sum().clamp_min(1e-6)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            opt.step()
            bw_sum = float(bw.sum().item())
            ep_loss += float(loss.item()) * bw_sum
            ep_w += bw_sum
        sched.step()
        if epoch == 1 or epoch % 5 == 0 or epoch == epochs:
            val_metrics = eval_split(val_idx) if len(val_idx) else eval_split(train_idx)
            rec = {"epoch": epoch, "train_awr_loss": round(ep_loss / max(ep_w, 1e-9), 4),
                   **{k: round(v, 4) if isinstance(v, float) else v for k, v in val_metrics.items()}}
            history.append(rec)
            print(json.dumps(rec), flush=True)
            if val_metrics["awr_loss"] < best_val_loss:
                best_val_loss = val_metrics["awr_loss"]
                best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

    if best_state is not None:
        model.load_state_dict(best_state)
    final_train = eval_split(train_idx)
    final_val = eval_split(val_idx) if len(val_idx) else final_train

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    weights_json = {k: v.detach().cpu().numpy().tolist() for k, v in model.state_dict().items()}
    model_payload = {
        "format_version": MODEL_FORMAT_VERSION,
        "model_id": f"laya-awr-mlp-{time.strftime('%Y%m%d-%H%M%S')}",
        "feature_dim": int(flat_x.shape[1]),
        "hidden_dim": int(hidden_dim),
        "feature_mean": feat_mean.tolist(),
        "feature_std": feat_std.tolist(),
        "weights": weights_json,
    }
    model_hash = "sha256:" + hashlib.sha256(
        json.dumps(model_payload["weights"], sort_keys=True).encode()
    ).hexdigest()
    model_payload["model_hash"] = model_hash
    model_path = out / "policy_model.json"
    model_path.write_text(json.dumps(model_payload) + "\n", encoding="utf-8")
    torch.save({"state_dict": model.state_dict(), "feature_mean": feat_mean, "feature_std": feat_std}, out / "policy_model.pt")

    guided_val_top1 = float(guided_top1[val_idx].mean()) if len(val_idx) else float(guided_top1.mean())
    guided_win_top1 = float(guided_top1[val_idx][is_winner[val_idx]].mean()) if len(val_idx) and np.any(is_winner[val_idx]) else 0.0

    report = {
        "status": "completed",
        "device": str(dev),
        "gpu_name": torch.cuda.get_device_name(0) if dev.type == "cuda" else None,
        "elapsed_seconds": round(time.time() - started, 2),
        "dataset": str(dataset_path),
        "decisions_total": int(n_dec),
        "runs_total": int(len(unique_runs)),
        "winner_runs_total": int(len(win_runs)),
        "train_runs": int(len(unique_runs) - len(val_run_set)),
        "val_runs": int(len(val_run_set)),
        "epochs": epochs,
        "awr_temp": awr_temp,
        "model_path": str(model_path),
        "model_hash": model_hash,
        "guided_prior_baseline": {
            "val_top1_all": round(guided_val_top1, 4),
            "val_top1_winners": round(guided_win_top1, 4),
        },
        "final_train": final_train,
        "final_val": final_val,
        "history": history,
    }
    (out / "training_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
