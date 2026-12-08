"""Learning-rate schedulers: linear warmup + cosine decay, plus
WarmupDecaySchedule callable compatible with common training loops.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import torch


@dataclass
class WarmupCosineConfig:
    warmup_steps: int = 500
    total_steps: int = 10000
    min_lr_ratio: float = 0.1   # floor = min_lr_ratio * peak lr
    peak_lr: float = 3e-4


class WarmupCosineSchedule:
    """lr(step): linear warmup then cosine decay to min_lr_ratio*peak."""

    def __init__(self, cfg: WarmupCosineConfig):
        if cfg.total_steps <= cfg.warmup_steps:
            raise ValueError("total_steps must exceed warmup_steps")
        self.cfg = cfg

    def lr_at(self, step: int) -> float:
        c = self.cfg
        if step < c.warmup_steps:
            return c.peak_lr * (step + 1) / c.warmup_steps
        progress = (step - c.warmup_steps) / max(
            c.total_steps - c.warmup_steps, 1
        )
        progress = min(progress, 1.0)
        cosine = 0.5 * (1.0 + math.cos(math.pi * progress))
        floor = c.min_lr_ratio * c.peak_lr
        return floor + (c.peak_lr - floor) * cosine

    def __call__(self, optimizer: torch.optim.Optimizer, step: int) -> float:
        lr = self.lr_at(step)
        for group in optimizer.param_groups:
            group["lr"] = lr
        return lr

    def state_dict(self) -> dict[str, Any]:
        return {"config": self.__dict__["cfg"].__dict__}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "WarmupCosineSchedule":
        return cls(WarmupCosineConfig(**raw.get("config", raw)))


class ConstantSchedule:
    """Fixed LR (used for short sanity runs)."""

    def __init__(self, lr: float):
        self.lr = lr

    def lr_at(self, step: int) -> float:
        return self.lr

    def __call__(self, optimizer: torch.optim.Optimizer, step: int) -> float:
        for group in optimizer.param_groups:
            group["lr"] = self.lr
        return self.lr

    def state_dict(self) -> dict[str, Any]:
        return {"lr": self.lr}


def build_scheduler(
    kind: str = "warmup_cosine",
    peak_lr: float = 3e-4,
    warmup_steps: int = 500,
    total_steps: int = 10000,
    min_lr_ratio: float = 0.1,
) -> WarmupCosineSchedule | ConstantSchedule:
    if kind == "warmup_cosine":
        return WarmupCosineSchedule(
            WarmupCosineConfig(
                warmup_steps=warmup_steps,
                total_steps=total_steps,
                min_lr_ratio=min_lr_ratio,
                peak_lr=peak_lr,
            )
        )
    if kind == "constant":
        return ConstantSchedule(peak_lr)
    raise ValueError(f"unknown scheduler {kind!r}")
