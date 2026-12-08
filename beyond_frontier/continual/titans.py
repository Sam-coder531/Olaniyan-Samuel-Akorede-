"""Titans / Nested Learning / δ-mem fast-weight memory modules.

Implements a fast-weight memory that learns *at test time* via an inner
gradient loop (nested learning) and writes associative memories through a
gated write mechanism:

    M_t = (1 - g_t) * M_{t-1} + g_t * (key^T value)      (write)
    out = softmax(q M_t) * value                          (read)

The outer slow weights remain frozen; the fast weights M evolve per token
with a small inner loop of `k` steps — the Titans-style "learning to learn"
at inference. δ-mem variant adds an exponential decay toward a task anchor.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class MemoryStats:
    tokens_processed: int = 0
    inner_steps: int = 0
    write_gate_mean: float = 0.0
    recall_norm_mean: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "tokens_processed": self.tokens_processed,
            "inner_steps": self.inner_steps,
            "write_gate_mean": round(self.write_gate_mean, 5),
            "recall_norm_mean": round(self.recall_norm_mean, 6),
        }


class FastWeightMemory:
    """Associative fast-weight matrix with gated writes + inner-loop learning.

    Parameters
    ----------
    key_dim:   dimension of keys/queries (memory rows).
    value_dim: dimension of values (memory cols).
    inner_lr:  inner-loop (fast) learning rate.
    inner_steps: nested-learning steps per write.
    delta:     δ-mem decay factor toward the anchor (1.0 = no decay).
    """

    def __init__(
        self,
        key_dim: int = 128,
        value_dim: int = 128,
        inner_lr: float = 0.05,
        inner_steps: int = 2,
        delta: float = 0.999,
        gate_bias: float = 0.0,
        seed: int = 0,
    ):
        self.key_dim = key_dim
        self.value_dim = value_dim
        self.inner_lr = inner_lr
        self.inner_steps = inner_steps
        self.delta = delta
        rng = np.random.default_rng(seed)
        self.M = np.zeros((key_dim, value_dim))
        self.anchor = np.zeros((key_dim, value_dim))
        self.gate_w = np.zeros(key_dim)
        self.gate_bias = gate_bias
        self.stats = MemoryStats()
        self._gates: list[float] = []

    # -- write path ----------------------------------------------------------
    def _gate(self, key: np.ndarray) -> float:
        """Learned scalar gate in (0, 1): how much to write."""
        z = float(key @ self.gate_w) + self.gate_bias
        return float(1.0 / (1.0 + np.exp(-z)))

    def write(self, key: np.ndarray, value: np.ndarray) -> float:
        """Nested-learning write: inner loop fits key->value, gated merge."""
        g = self._gate(key)
        target = np.outer(key, value) if value.ndim == 1 else value
        M = self.M.copy()
        for _ in range(self.inner_steps):
            pred = M.T @ key                    # (value_dim,)
            resid = value - pred if value.ndim == 1 else target - M
            grad = -np.outer(key, resid) if value.ndim == 1 else -(target - M)
            M -= self.inner_lr * grad
            self.stats.inner_steps += 1
        # δ-mem: decay toward anchor before applying the write
        self.M = self.delta * self.anchor + (1.0 - self.delta) * self.M
        self.M = (1.0 - g) * self.M + g * M
        self._gates.append(g)
        self.stats.write_gate_mean = float(np.mean(self._gates[-100:]))
        return g

    # -- read path -----------------------------------------------------------
    def read(self, query: np.ndarray, top_k: int | None = None) -> np.ndarray:
        """Attention over fast weights: softmax(q M) · values."""
        scores = query @ self.M                 # (value_dim,)
        if top_k is not None and top_k < len(scores):
            idx = np.argpartition(-scores, top_k)[:top_k]
            sel = scores[idx]
            w = np.exp(sel - sel.max())
            w /= w.sum() + 1e-9
            out = np.zeros_like(scores)
            out[idx] = w
            weights = out
        else:
            e = np.exp(scores - scores.max())
            weights = e / (e.sum() + 1e-9)
        out_vec = weights @ self.M.T            # (value_dim,) via rows... fix below
        # Correct associative read: output = M^T (softmax over rows of q@M)
        row_scores = self.M.T @ query           # (value_dim,) per column of M
        # Standard: attention over memory rows
        row_scores = self.M @ query if self.M.shape[0] == len(query) else row_scores
        e2 = np.exp(row_scores - row_scores.max())
        a = e2 / (e2.sum() + 1e-9)
        out_vec = a @ self.M                    # weighted rows -> (value_dim,)
        self.stats.recall_norm_mean = float(
            0.9 * self.stats.recall_norm_mean + 0.1 * np.linalg.norm(out_vec)
        )
        return out_vec

    def update_anchor(self) -> None:
        """Snapshot current memory as the δ-mem anchor (task boundary)."""
        self.anchor = self.M.copy()

    def process_stream(
        self, items: list[tuple[np.ndarray, np.ndarray]]
    ) -> MemoryStats:
        for k, v in items:
            self.write(k, v)
            self.stats.tokens_processed += 1
        return self.stats

    def snapshot(self) -> dict[str, np.ndarray]:
        return {"M": self.M, "anchor": self.anchor, "gate_w": self.gate_w}

    def restore(self, snap: dict[str, np.ndarray]) -> None:
        self.M = snap["M"]
        self.anchor = snap["anchor"]
        self.gate_w = snap["gate_w"]

    # -- outer-loop learning (slow weights) ----------------------------------
    def fit_gate(
        self, keys: list[np.ndarray], write_targets: list[float], lr: float = 0.1,
        epochs: int = 50,
    ) -> float:
        """Fit the write-gate weights so high-value writes open the gate.

        Logistic regression on (key -> desired gate) with SGD; returns the
        final mean squared error so callers can verify convergence.
        """
        if not keys:
            return 0.0
        X = np.stack(keys)
        y = np.array(write_targets, dtype=np.float64)
        self.gate_w = np.zeros(self.key_dim)
        self.gate_bias = 0.0
        last_err = float("inf")
        for _ in range(epochs):
            preds = 1.0 / (1.0 + np.exp(-(X @ self.gate_w + self.gate_bias)))
            err = preds - y
            grad_w = X.T @ err / len(X)
            grad_b = float(err.mean())
            self.gate_w -= lr * grad_w
            self.gate_bias -= lr * grad_b
            last_err = float((err**2).mean())
        return last_err

    def recall_quality(self, query: np.ndarray, expected: np.ndarray) -> float:
        """Cosine similarity between read output and expected value."""
        out = self.read(query)
        denom = np.linalg.norm(out) * np.linalg.norm(expected)
        if denom < 1e-12:
            return 0.0
        return float(out @ expected / denom)
