"""Parameter initialization, counting, FLOP estimation, and seeding.

Everything here operates on a freshly constructed module — no external
weights are ever loaded. Initialization schemes follow the empirical rules
for deep transformer/SSM stacks:

  * embeddings / output heads: N(0, 0.02) (GPT-2 scale, adapted)
  * linear (non-residual-projection): N(0, 0.02)
  * residual projections (o_proj, out_proj, wo, down of FFN): scaled by
    1/sqrt(2 * num_layers) — μP-style depth scaling
  * RMSNorm weights: ones
  * Mamba A_log: log of 1..N (Mamba reference init)
  * Mamba dt bias: softplus-inverse uniform in [dt_min, dt_max]
  * routers: N(0, 0.02)
"""

from __future__ import annotations

import math
import random
from typing import Any

import numpy as np
import torch
import torch.nn as nn

# Layers whose weight matrices get the depth-scaled init
DEPTH_SCALED_SUFFIXES = (
    "wo", "out_proj", "down", "down_proj", "o_proj", "proj_down", "post",
)


def set_seed(seed: int) -> None:
    """Reproducible seeding across python / numpy / torch."""
    random.seed(seed)
    np.random.seed(seed % (2**32 - 1))
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def init_linear(module: nn.Linear, std: float = 0.02) -> None:
    nn.init.normal_(module.weight, mean=0.0, std=std)
    if module.bias is not None:
        nn.init.zeros_(module.bias)


def init_embedding(module: nn.Embedding, std: float = 0.02) -> None:
    nn.init.normal_(module.weight, mean=0.0, std=std)


def _depth_scale(module_name: str, num_layers: int) -> float:
    leaf = module_name.split(".")[-1]
    if leaf in DEPTH_SCALED_SUFFIXES or any(
        module_name.endswith(s) for s in (".wo", ".out_proj", ".down")
    ):
        return 1.0 / math.sqrt(2.0 * max(num_layers, 1))
    return 1.0


def initialize_model(
    model: nn.Module,
    seed: int = 0,
    std: float = 0.02,
    num_layers: int | None = None,
) -> dict[str, Any]:
    """Random-initialize every parameter of `model` in place.

    Returns an initialization report: seed, scheme, parameter histogram.
    """
    set_seed(seed)
    if num_layers is None:
        num_layers = int(getattr(model, "num_layers", 16) or 16)

    for name, param in model.named_parameters():
        if param.dim() >= 2 and "A_log" not in name and "dt_proj.bias" not in name:
            scale = _depth_scale(name, num_layers)
            nn.init.normal_(param, mean=0.0, std=std * scale)
        elif param.dim() == 1:
            # vectors: RMSNorm->1 handled by module type below; biases->0
            if name.endswith(".bias") or name.endswith("_bias"):
                nn.init.zeros_(param)
            else:
                nn.init.ones_(param)

    # module-specific overrides
    for module in model.modules():
        if isinstance(module, nn.Embedding):
            init_embedding(module, std)
        elif isinstance(module, nn.Linear):
            init_linear(module, std)
        elif isinstance(module, nn.RMSNorm):
            nn.init.ones_(module.weight)
        elif isinstance(module, nn.LayerNorm):
            if module.elementwise_affine:
                nn.init.ones_(module.weight)
                nn.init.zeros_(module.bias)

    # Mamba-specific init (A_log = log(1..N), dt bias)
    for name, param in model.named_parameters():
        if name.endswith("A_log"):
            d_inner = param.shape[0]
            d_state = param.shape[1] if param.dim() > 1 else 1
            A = torch.arange(1, d_state + 1, dtype=torch.float32)
            param.data.copy_(torch.log(A.repeat(d_inner, 1) if param.dim() > 1 else A))
        if name.endswith("dt_proj.bias") and param.dim() == 1:
            cfg_min, cfg_max = 0.001, 0.1
            dt = torch.exp(
                torch.rand(param.shape[0])
                * (math.log(cfg_max) - math.log(cfg_min))
                + math.log(cfg_min)
            )
            with torch.no_grad():
                param.copy_(dt + torch.log(-torch.expm1(-dt)))

    report = {
        "seed": seed,
        "scheme": "normal(0, 0.02) + depth-scaled residual projections",
        "num_layers": num_layers,
        "params_total": count_parameters(model),
    }
    return report


def count_parameters(model: nn.Module, trainable_only: bool = False) -> int:
    return sum(
        p.numel()
        for p in model.parameters()
        if (p.requires_grad or not trainable_only)
    )


def count_parameters_by_group(model: nn.Module) -> dict[str, int]:
    groups: dict[str, int] = {}
    for name, param in model.named_parameters():
        top = name.split(".")[0]
        groups[top] = groups.get(top, 0) + param.numel()
    return dict(sorted(groups.items(), key=lambda kv: -kv[1]))


def estimate_flops_per_token(
    params_active: int, hidden: int, seq_len: int, layers: int
) -> float:
    """Forward FLOPs per token ≈ 2 * N_active (GEMM-dominated) + attention.

    attention term: 2 * 2 * hidden * seq_len * layers (QK^T and AV).
    """
    gemm = 2.0 * params_active
    attn = 4.0 * hidden * seq_len * layers
    return gemm + attn


def training_flops_estimate(
    params_active: int,
    tokens: int,
    hidden: int,
    seq_len: int,
    layers: int,
) -> float:
    """6ND-style total training FLOPs (forward+backward = 3x forward)."""
    per_token = estimate_flops_per_token(params_active, hidden, seq_len, layers)
    return 3.0 * per_token * tokens


def gradient_checkpointing_enabled(model: nn.Module) -> bool:
    return bool(getattr(model, "gradient_checkpointing", False))


def enable_gradient_checkpointing(model: nn.Module, enabled: bool = True) -> None:
    setattr(model, "gradient_checkpointing", enabled)
    # Backbone layers honour the flag via torch.utils.checkpoint when set
    for module in model.modules():
        if hasattr(module, "gradient_checkpointing"):
            setattr(module, "gradient_checkpointing", enabled)
