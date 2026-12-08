"""Optimizers for the training stack: AdamW with decoupled weight decay,
grad-norm clipping, and parameter-group construction that excludes
norms/biases from weight decay (standard practice for transformers/SSMs).
"""

from __future__ import annotations

from typing import Any

import torch
import torch.nn as nn


def build_param_groups(
    model: nn.Module,
    weight_decay: float = 0.1,
    no_decay_suffixes: tuple[str, ...] = (
        "bias", ".norm", "A_log", ".D", "dt_proj.bias", "pos_embed",
        "cls_token", "mask_token", "gate.bias",
    ),
) -> list[dict[str, Any]]:
    """Split parameters into decay / no-decay groups."""
    decay, no_decay = [], []
    for name, param in model.named_parameters():
        if not param.requires_grad:
            continue
        if param.dim() < 2 or any(s in name for s in no_decay_suffixes):
            no_decay.append(param)
        else:
            decay.append(param)
    return [
        {"params": decay, "weight_decay": weight_decay, "name": "decay"},
        {"params": no_decay, "weight_decay": 0.0, "name": "no_decay"},
    ]


def build_optimizer(
    model: nn.Module,
    lr: float = 3e-4,
    weight_decay: float = 0.1,
    betas: tuple[float, float] = (0.9, 0.95),
    eps: float = 1e-8,
    grad_clip: float = 1.0,
    optimizer_type: str = "adamw",
) -> tuple[torch.optim.Optimizer, dict[str, Any]]:
    """Construct the optimizer + a config record (for checkpointing)."""
    groups = build_param_groups(model, weight_decay=weight_decay)
    if optimizer_type == "adamw":
        opt: torch.optim.Optimizer = torch.optim.AdamW(
            groups, lr=lr, betas=betas, eps=eps
        )
    elif optimizer_type == "sgd":
        opt = torch.optim.SGD(groups, lr=lr, momentum=0.9)
    else:
        raise ValueError(f"unknown optimizer {optimizer_type!r}")
    meta = {
        "type": optimizer_type,
        "lr": lr,
        "weight_decay": weight_decay,
        "betas": list(betas),
        "eps": eps,
        "grad_clip": grad_clip,
        "param_groups": len(groups),
        "params_decay": sum(p.numel() for p in groups[0]["params"]),
        "params_no_decay": sum(p.numel() for p in groups[1]["params"]),
    }
    return opt, meta


def clip_gradients(model: nn.Module, max_norm: float) -> float:
    """Global grad-norm clipping; returns the pre-clip norm."""
    if max_norm is None or max_norm <= 0:
        return 0.0
    params = [p for p in model.parameters() if p.grad is not None]
    if not params:
        return 0.0
    total = torch.norm(
        torch.stack([torch.norm(p.grad.detach(), 2) for p in params]), 2
    )
    torch.nn.utils.clip_grad_norm_(params, max_norm)
    return float(total)
