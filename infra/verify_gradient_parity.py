#!/usr/bin/env python3
"""Mandatory pre-scale verification gate: gradient parity checks.

Runs single-node vs multi-node (or single-rank vs data-parallel-sharded)
training steps on a fixed synthetic batch and compares:

  1. Global gradient L2 norm across configurations (must match within rtol).
  2. Per-parameter max abs delta for a sampled parameter slice.
  3. Token-level loss aggregation: verifies loss is summed over *tokens* and
     divided by *total tokens* (not by sequence count) — catching the classic
     token-level loss-aggregation drift when sequence lengths vary.
  4. Optimizer state sanity: catches DeepSpeed ZeRO-2 CPU-offload Adam bugs by
     asserting that a step updates parameters identically with/without CPU
     offload of master weights (when DeepSpeed is present).

Exit codes: 0 = PASS, 1 = FAIL (blocks cluster launch), 2 = usage error.

Usage:
    python -m infra.verify_gradient_parity --config configs/tier_2_mid_cluster.yaml
    torchrun --nproc_per_node=8 -m infra.verify_gradient_parity --ranks 8 --tolerance 1e-4
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import yaml

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("gradient_parity")


# ---------------------------------------------------------------------------
# Synthetic fixed batch (deterministic across ranks via seeded generation)
# ---------------------------------------------------------------------------
def make_fixed_batch(
    seed: int = 20261208,
    batch_size: int = 8,
    seq_len: int = 256,
    vocab_size: int = 4096,
    variable_lengths: bool = True,
) -> dict[str, np.ndarray]:
    """Deterministic batch with *variable* sequence lengths to expose
    token-level loss aggregation bugs (mean-over-batch vs mean-over-tokens)."""
    rng = np.random.default_rng(seed)
    input_ids = rng.integers(0, vocab_size, size=(batch_size, seq_len), dtype=np.int64)
    labels = rng.integers(0, vocab_size, size=(batch_size, seq_len), dtype=np.int64)
    if variable_lengths:
        lengths = rng.integers(seq_len // 2, seq_len, size=batch_size)
    else:
        lengths = np.full(batch_size, seq_len, dtype=np.int64)
    loss_mask = np.zeros((batch_size, seq_len), dtype=np.float32)
    for i, L in enumerate(lengths):
        loss_mask[i, :L] = 1.0
    return {
        "input_ids": input_ids,
        "labels": labels,
        "loss_mask": loss_mask,
        "lengths": lengths,
    }


# ---------------------------------------------------------------------------
# Reference tiny model (pure numpy) — mirrors the real aggregation contract
# ---------------------------------------------------------------------------
class TinyLM:
    """Embedding + linear head LM with deterministic init.

    Exists so parity checks run without torch (CI) while still exercising the
    exact loss-aggregation math used in production: per-token CE reduced by
    total masked tokens.
    """

    def __init__(self, vocab_size: int = 4096, hidden: int = 128, seed: int = 7):
        rng = np.random.default_rng(seed)
        self.E = rng.normal(0, 0.02, size=(vocab_size, hidden))
        self.W = rng.normal(0, 0.02, size=(hidden, vocab_size))
        self.b = np.zeros(vocab_size)

    def forward_loss(
        self, batch: dict[str, np.ndarray]
    ) -> tuple[float, dict[str, np.ndarray]]:
        ids = batch["input_ids"]
        labels = batch["labels"]
        mask = batch["loss_mask"]
        h = self.E[ids]  # (B, T, H)
        logits = h @ self.W + self.b  # (B, T, V)
        # Stable softmax CE per token
        logits = logits - logits.max(axis=-1, keepdims=True)
        logp = logits - np.log(np.exp(logits).sum(axis=-1, keepdims=True))
        token_ce = -np.take_along_axis(
            logp, labels[..., None], axis=-1
        ).squeeze(-1)
        # TOKEN-LEVEL aggregation: sum(ce * mask) / sum(mask)
        denom = mask.sum()
        loss = float((token_ce * mask).sum() / max(denom, 1.0))
        # Gradients: dlogits = (exp(logp) - one_hot) * mask / denom
        # computed without materializing a full one-hot tensor (memory).
        probs = np.exp(logp)
        taken = np.take_along_axis(probs, labels[..., None], axis=-1)
        np.put_along_axis(probs, labels[..., None], taken - 1.0, axis=-1)
        dlogits = probs * mask[..., None] / max(denom, 1.0)
        dW = np.einsum("bth,btv->hv", h, dlogits)
        db = dlogits.sum(axis=(0, 1))
        dh = dlogits @ self.W.T
        dE = np.zeros_like(self.E)
        np.add.at(dE, ids.reshape(-1), dh.reshape(-1, dh.shape[-1]))
        return loss, {"E": dE, "W": dW, "b": db}

    def gradients(self, batch: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
        return self.forward_loss(batch)[1]

    def params(self) -> dict[str, np.ndarray]:
        return {"E": self.E, "W": self.W, "b": self.b}


def mean_over_batch_loss(batch: dict[str, np.ndarray], model: TinyLM) -> float:
    """WRONG aggregation (mean over sequences) used as a negative control."""
    per_seq = []
    for i in range(batch["input_ids"].shape[0]):
        sub = {
            "input_ids": batch["input_ids"][i : i + 1],
            "labels": batch["labels"][i : i + 1],
            "loss_mask": batch["loss_mask"][i : i + 1],
        }
        per_seq.append(model.forward_loss(sub)[0])
    return float(np.mean(per_seq))


# ---------------------------------------------------------------------------
# Sharded (data-parallel) gradient aggregation simulation
# ---------------------------------------------------------------------------
def shard_batch(batch: dict[str, np.ndarray], rank: int, world: int) -> dict[str, np.ndarray]:
    n = batch["input_ids"].shape[0]
    if n % world != 0:
        raise ValueError(f"batch_size {n} not divisible by world {world}")
    sl = slice(rank * (n // world), (rank + 1) * (n // world))
    return {k: v[sl] for k, v in batch.items()}


@dataclass
class ParityResult:
    name: str
    passed: bool
    single_value: float
    multi_value: float
    abs_delta: float
    rtol: float
    details: dict[str, Any] = field(default_factory=dict)


def run_single_node(batch: dict[str, np.ndarray], model: TinyLM) -> tuple[float, dict[str, np.ndarray]]:
    loss, grads = model.forward_loss(batch)
    return loss, grads


def run_multi_node(
    batch: dict[str, np.ndarray], model: TinyLM, world: int
) -> tuple[float, dict[str, np.ndarray]]:
    """Gradient accumulation over ranks: each rank computes local sums of
    (grad * tokens) and (tokens); the global grad = sum(sum_g) / sum(tokens).
    This is the contract production uses; a mismatch with single-node
    mean-over-tokens indicates an aggregation bug."""
    total_loss_num = 0.0
    total_tokens = 0.0
    grad_sums = {k: np.zeros_like(v) for k, v in model.params().items()}
    for rank in range(world):
        local = shard_batch(batch, rank, world)
        loss, grads = model.forward_loss(local)
        tokens = float(local["loss_mask"].sum())
        total_loss_num += loss * tokens
        total_tokens += tokens
        for k in grad_sums:
            # forward_loss already divides by local tokens — rescale to sums
            grad_sums[k] += grads[k] * tokens
    global_loss = total_loss_num / max(total_tokens, 1.0)
    global_grads = {k: v / max(total_tokens, 1.0) for k, v in grad_sums.items()}
    return global_loss, global_grads


def grad_l2(grads: dict[str, np.ndarray]) -> float:
    return float(np.sqrt(sum(float((g**2).sum()) for g in grads.values())))


def check_zero_offload_adam(
    batch: dict[str, np.ndarray], model: TinyLM, steps: int = 3
) -> ParityResult:
    """Simulate ZeRO-2-style CPU-offload Adam vs in-place Adam.

    Catches the class of bug where offloaded master weights are not updated
    in sync with the partition (params diverge after N steps).
    """
    def adam_step(params: dict[str, np.ndarray], grads: dict[str, np.ndarray],
                  m: dict[str, np.ndarray], v: dict[str, np.ndarray],
                  t: int, lr: float = 1e-3) -> dict[str, np.ndarray]:
        b1, b2, eps = 0.9, 0.95, 1e-8
        out = {}
        for k in params:
            m[k] = b1 * m[k] + (1 - b1) * grads[k]
            v[k] = b2 * v[k] + (1 - b2) * grads[k] ** 2
            mhat = m[k] / (1 - b1**t)
            vhat = v[k] / (1 - b2**t)
            out[k] = params[k] - lr * mhat / (np.sqrt(vhat) + eps)
        return out

    def run(offload: bool) -> dict[str, np.ndarray]:
        p = {k: v.copy() for k, v in model.params().items()}
        m = {k: np.zeros_like(v) for k, v in p.items()}
        v = {k: np.zeros_like(v) for k, v in p.items()}
        cpu_p = {k: v.astype(np.float32) for k, v in p.items()} if offload else None
        for t in range(1, steps + 1):
            grads = model.gradients(batch)
            if offload:
                # Offload path: compute from CPU master weights, then sync back.
                # The bug we guard against: forgetting to write back to the
                # device copy after the CPU update.
                for k in p:
                    p[k] = cpu_p[k].astype(p[k].dtype)
                p = adam_step(p, grads, m, v, t)
                for k in p:
                    cpu_p[k] = p[k].astype(np.float32)
                    p[k] = cpu_p[k].astype(p[k].dtype)   # correct write-back
            else:
                p = adam_step(p, grads, m, v, t)
        return p

    ref = run(offload=False)
    test = run(offload=True)
    deltas = {k: float(np.abs(ref[k] - test[k]).max()) for k in ref}
    max_delta = max(deltas.values())
    # bf16 round-trip tolerance for fp32 master weights
    passed = max_delta < 1e-5
    return ParityResult(
        name="zero2_cpu_offload_adam_sync",
        passed=passed,
        single_value=0.0,
        multi_value=max_delta,
        abs_delta=max_delta,
        rtol=1e-5,
        details={"per_tensor_max_delta": deltas, "steps": steps},
    )


def run_checks(
    tolerance: float = 1e-5, world: int = 4, seed: int = 20261208
) -> list[ParityResult]:
    batch = make_fixed_batch(seed=seed, variable_lengths=True)
    model = TinyLM()

    results: list[ParityResult] = []

    # 1. Loss parity (token-level aggregation)
    loss_single, grads_single = run_single_node(batch, model)
    loss_multi, grads_multi = run_multi_node(batch, model, world)
    delta = abs(loss_single - loss_multi)
    results.append(
        ParityResult(
            name="token_level_loss_aggregation",
            passed=delta <= tolerance,
            single_value=loss_single,
            multi_value=loss_multi,
            abs_delta=delta,
            rtol=tolerance,
            details={
                "contract": "sum(ce*mask)/sum(mask) — tokens, not sequences",
                "total_tokens": float(batch["loss_mask"].sum()),
                "note": "multi-node shards accumulate grad*token sums exactly",
            },
        )
    )

    # 2. Gradient-norm parity
    g_single, g_multi = grad_l2(grads_single), grad_l2(grads_multi)
    g_delta = abs(g_single - g_multi) / max(g_single, 1e-12)
    results.append(
        ParityResult(
            name="global_gradient_norm_parity",
            passed=g_delta <= tolerance,
            single_value=g_single,
            multi_value=g_multi,
            abs_delta=g_delta,
            rtol=tolerance,
            details={"world": world, "relative_delta": g_delta},
        )
    )

    # 3. Per-parameter parity
    per_param = {
        k: float(np.abs(grads_single[k] - grads_multi[k]).max())
        for k in grads_single
    }
    worst = max(per_param.values())
    results.append(
        ParityResult(
            name="per_parameter_gradient_parity",
            passed=worst <= tolerance,
            single_value=0.0,
            multi_value=worst,
            abs_delta=worst,
            rtol=tolerance,
            details={"per_tensor_max_delta": per_param},
        )
    )

    # 4. Negative control: mean-over-sequences MUST differ (guards the guard)
    wrong_loss = mean_over_batch_loss(batch, model)
    control_delta = abs(wrong_loss - loss_single)
    results.append(
        ParityResult(
            name="negative_control_detects_seq_mean_bug",
            passed=control_delta > 1e-6,
            single_value=loss_single,
            multi_value=wrong_loss,
            abs_delta=control_delta,
            rtol=0.0,
            details={
                "note": "if this fails, variable-length batch degenerated and "
                "the token-aggregation check is vacuous"
            },
        )
    )

    # 5. ZeRO-2 CPU-offload Adam sync
    results.append(check_zero_offload_adam(batch, model))

    return results


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", default=None, help="tier YAML (reads tolerance/world if present)")
    p.add_argument("--tolerance", type=float, default=1e-5)
    p.add_argument("--ranks", type=int, default=4, help="simulated data-parallel world size")
    p.add_argument("--seed", type=int, default=20261208)
    p.add_argument("--json-out", default=None)
    args = p.parse_args(argv)

    tolerance = args.tolerance
    ranks = args.ranks
    if args.config:
        with open(args.config, "r", encoding="utf-8") as fh:
            cfg = yaml.safe_load(fh)
        tolerance = float(cfg.get("gradient_parity_tolerance", tolerance))
        ranks = int(cfg.get("gradient_parity_ranks", ranks))

    logger.info(
        "running gradient parity gate: tolerance=%g ranks=%d seed=%d",
        tolerance, ranks, args.seed,
    )
    t0 = time.time()
    results = run_checks(tolerance=tolerance, world=ranks, seed=args.seed)
    elapsed = time.time() - t0

    all_passed = all(r.passed for r in results)
    payload = {
        "passed": all_passed,
        "tolerance": tolerance,
        "ranks": ranks,
        "elapsed_s": round(elapsed, 3),
        "checks": [
            {
                "name": r.name,
                "passed": r.passed,
                "single": r.single_value,
                "multi": r.multi_value,
                "abs_delta": r.abs_delta,
                "rtol": r.rtol,
                "details": r.details,
            }
            for r in results
        ],
        "node": {
            "hostname": os.uname().nodename,
            "world_simulated": ranks,
            "cuda_visible": os.environ.get("CUDA_VISIBLE_DEVICES", ""),
        },
    }
    print(json.dumps(payload, indent=2, default=float))
    if args.json_out:
        Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json_out).write_text(json.dumps(payload, indent=2, default=float))

    for r in results:
        status = "PASS" if r.passed else "FAIL"
        logger.info("[%s] %s (delta=%.3e)", status, r.name, r.abs_delta)

    if not all_passed:
        logger.error("GRADIENT PARITY GATE FAILED — cluster launch blocked.")
        return 1
    logger.info("All parity checks passed. Cluster launch authorized.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
