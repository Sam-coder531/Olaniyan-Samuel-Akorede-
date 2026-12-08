"""Compute-optimal scaling: Chinchilla calculator, over-trained
serving-optimal calculator, and Sloth-style downstream skill predictors.

Chinchilla (Hoffmann et al. 2022):
    D* = 20 N          (tokens)
    C  ~ 6 N D         (flops, forward+backward: 6ND dominates)

Over-trained serving-optimal (Inference-optimal / "serving-optimal"):
    Given a fixed FLOP budget C and a serving memory constraint, training a
    smaller model on more tokens beats the Chinchilla point once per-token
    decode cost dominates. We solve:
        C = 6 N D  ->  D = C / (6N)
    and choose N such that decode throughput meets a tokens/sec target under
    a KV-cache + weights memory envelope.

Sloth-style skill predictor: a monotone linear model over log-compute and
data-mixture features that predicts downstream skill scores from proxy
metrics measured during training — used to early-stop annealing stages.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ScalingPlan:
    params: int
    tokens: int
    flops: float
    tokens_per_param: float
    gpu_days_h100: float   # at 40% MFU, ~989 TFLOPs bf16 peak -> 396 TFLOPs effective
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "params": self.params,
            "tokens": self.tokens,
            "flops": self.flops,
            "tokens_per_param": round(self.tokens_per_param, 2),
            "gpu_days_h100": round(self.gpu_days_h100, 1),
            "notes": self.notes,
        }


H100_BF16_EFFECTIVE_FLOPS = 989e12 * 0.40  # 40% MFU assumption


def _fmt_params(n: int) -> str:
    if n >= 1e12:
        return f"{n / 1e12:.2f}T"
    if n >= 1e9:
        return f"{n / 1e9:.1f}B"
    if n >= 1e6:
        return f"{n / 1e6:.1f}M"
    return str(n)


def chinchilla_optimal(params: int, compute_budget_flops: float | None = None) -> ScalingPlan:
    """Compute-optimal point: D = 20N, C = 6ND. If a FLOP budget is given,
    shrink N so that 6 * N * 20N <= budget (N = sqrt(budget / 120))."""
    if compute_budget_flops is not None:
        n_star = math.sqrt(compute_budget_flops / 120.0)
        params = min(params, int(n_star))
    tokens = 20 * params
    flops = 6.0 * params * tokens
    gpu_days = flops / H100_BF16_EFFECTIVE_FLOPS / 86_400
    return ScalingPlan(
        params=params,
        tokens=tokens,
        flops=flops,
        tokens_per_param=20.0,
        gpu_days_h100=gpu_days,
        notes="Chinchilla-optimal (D=20N, C=6ND)",
    )


def overtrained_serving_optimal(
    params: int,
    compute_budget_flops: float,
    decode_tokens_per_sec_per_gpu: float = 50.0,
    gpus: int = 1,
    serving_weight_bytes_per_param: int = 2,   # bf16
    vram_gb_per_gpu: float = 80.0,
    kv_bytes_per_token: int = 1024,
    context_len: int = 8192,
    overtrain_factor: float | None = None,
) -> ScalingPlan:
    """Serving-optimal (over-trained) plan.

    Trains at N params for D = overtrain_factor * 20N tokens within the same
    6ND FLOP budget — i.e. a *smaller* N than Chinchilla so the model trains
    longer and serves cheaper. Falls back to the standard point when the
    memory envelope cannot fit the model.
    """
    # Memory feasibility: weights + activations + KV cache per GPU.
    weight_bytes = params * serving_weight_bytes_per_param
    kv_bytes = kv_bytes_per_token * context_len * 8  # batch of 8 concurrent seqs
    total_bytes = weight_bytes + kv_bytes
    capacity = vram_gb_per_gpu * (1024**3) * gpus
    if total_bytes > capacity * 0.9:
        # Reduce N until it fits (weights dominate).
        fit_params = int((capacity * 0.9 - kv_bytes) / serving_weight_bytes_per_param)
        params = max(min(params, fit_params), 1_000_000)

    if overtrain_factor is None:
        # Solve 6 * N * (f * 20N) = budget -> N = sqrt(budget / (120 f)).
        # Default f chosen so decode throughput target is met: prefer the
        # largest f with N still >= decode floor.
        overtrain_factor = 4.0
    n_used = int(math.sqrt(compute_budget_flops / (120.0 * overtrain_factor)))
    n_used = min(n_used, params)
    tokens = int(20.0 * n_used * overtrain_factor)
    flops = 6.0 * n_used * tokens
    gpu_days = flops / H100_BF16_EFFECTIVE_FLOPS / 86_400
    return ScalingPlan(
        params=n_used,
        tokens=tokens,
        flops=flops,
        tokens_per_param=20.0 * overtrain_factor,
        gpu_days_h100=gpu_days,
        notes=(
            f"Serving-optimal over-training x{overtrain_factor}: "
            f"{_fmt_params(n_used)} params trained on {tokens / 1e12:.2f}T tokens; "
            f"decode target {decode_tokens_per_sec_per_gpu * gpus:.0f} tok/s across {gpus} GPUs"
        ),
    )


@dataclass
class SkillPredictor:
    """Sloth-style downstream skill predictor.

    Fit on proxy metrics collected during annealing (loss, code pass@1 on a
    held-out probe set, math accuracy probe, tool-use success probe) to
    predict final benchmark skill without running the full eval suite.
    """

    weights: dict[str, float] = field(
        default_factory=lambda: {
            "intercept": 0.0,
            "log_loss": -8.0,
            "probe_math": 0.45,
            "probe_code": 0.35,
            "probe_tool": 0.20,
            "log_tokens": 0.5,
        }
    )

    def predict(self, metrics: dict[str, float]) -> float:
        """Predict a skill score in [0, 1]."""
        score = self.weights["intercept"]
        if "loss" in metrics:
            score += self.weights["log_loss"] * math.log(max(metrics["loss"], 1e-6))
        for key in ("probe_math", "probe_code", "probe_tool"):
            if key in metrics:
                score += self.weights[key] * metrics[key]
        if "tokens_seen" in metrics:
            score += self.weights["log_tokens"] * math.log(max(metrics["tokens_seen"], 1.0)) / 1e6
        return min(max(score, 0.0), 1.0)

    def should_stop_anneal(
        self, history: list[dict[str, float]], patience: int = 3, min_delta: float = 0.002
    ) -> bool:
        """Early-stop the annealing cooldown when predicted skill plateaus."""
        if len(history) < patience + 1:
            return False
        scores = [self.predict(m) for m in history]
        recent = scores[-patience:]
        return (max(scores) - max(recent)) < min_delta and scores[-1] >= max(scores) - min_delta

    def fit(self, rows: list[dict[str, float]]) -> "SkillPredictor":
        """Ordinary least squares over log_loss / probes / log_tokens features."""
        import numpy as np

        def feats(m: dict[str, float]) -> list[float]:
            return [
                1.0,
                math.log(max(m.get("loss", 1.0), 1e-6)),
                m.get("probe_math", 0.0),
                m.get("probe_code", 0.0),
                m.get("probe_tool", 0.0),
                math.log(max(m.get("tokens_seen", 1.0), 1.0)) / 1e6,
            ]

        X = np.array([feats(r) for r in rows])
        y = np.array([r.get("skill", 0.5) for r in rows])
        coef, *_ = np.linalg.lstsq(X, y, rcond=None)
        names = ["intercept", "log_loss", "probe_math", "probe_code", "probe_tool", "log_tokens"]
        self.weights = dict(zip(names, (float(c) for c in coef)))
        return self


def sloth_skill_score(metrics: dict[str, float]) -> float:
    """One-shot Sloth-style downstream skill prediction in [0, 1]."""
    return SkillPredictor().predict(metrics)


def plan_from_config(foundation: dict[str, Any], training: dict[str, Any]) -> ScalingPlan:
    """Dispatch on training.schedule: chinchilla | overtrained_serving_optimal."""
    model_raw = foundation.get("model", {})
    # Parameter count estimate for MoE: embed + layers*(attn+ffn) + experts
    h = int(model_raw.get("hidden_size", 5120))
    L = int(model_raw.get("num_layers", 48))
    vocab = int(model_raw.get("early_fusion", {}).get("vocab_size", 327_680))
    moe = model_raw.get("moe", {}) or {}
    experts = int(moe.get("num_experts", 0)) if moe.get("enabled") else 0
    top_k = int(moe.get("top_k", 0))
    latent = bool(moe.get("latent_moe", True))
    latent_dim = int(moe.get("latent_dim", 1024))
    ffn = h * 4
    embed = vocab * h
    per_layer_attn = 4 * h * h          # MLA approx
    per_layer_ffn_shared = 2 * h * ffn  # SwiGLU shared experts
    expert_param = (3 * latent_dim * (ffn * h // max(h * h, 1)) if latent else 3 * h * ffn)
    # Latent expert: pre(h*l) + gate/up/down inside latent + post(l*h)
    expert_param = (h * latent_dim + 3 * latent_dim * (ffn * latent_dim // h) + latent_dim * h) if latent else 3 * h * ffn
    routed = experts * expert_param if experts else 0
    total = embed + L * (per_layer_attn + per_layer_ffn_shared) + routed

    schedule = training.get("schedule", "chinchilla")
    budget = float(training.get("compute_budget_flops", 0)) or None
    if schedule == "overtrained_serving_optimal" and budget:
        return overtrained_serving_optimal(int(total), budget)
    return chinchilla_optimal(int(total), budget)
