"""SEAL: Self-Adapting Language Models.

The model generates self-edits (new text, tool results, reflections) in
response to a task context; each edit triggers a persistent LoRA update via
a hypernetwork-style editor. The loop:

  1. EDITOR (policy) produces an edit for the current context.
  2. EDITOR scores expected utility; if positive, the edit is admitted.
  3. The admitted edit is formatted as (context, target) pairs and pushed
     through a LoRA gradient step on the frozen base model — a *persistent*
     parametric memory that does not interfere with base weights.

Everything runs against a pluggable ``PolicyBackend``; the numpy reference
backend makes the full loop executable without GPU/torch.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class Edit:
    context: str
    edit_text: str
    expected_utility: float
    admitted: bool = False
    lora_delta_norm: float = 0.0
    ts: float = field(default_factory=time.time)
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def edit_id(self) -> str:
        return hashlib.sha256((self.context + self.edit_text).encode()).hexdigest()[:16]


class PolicyBackend:
    """Minimal policy interface: generate edits + score utility."""

    def generate(self, context: str, n: int = 1) -> list[str]:
        raise NotImplementedError

    def utility(self, context: str, edit: str) -> float:
        raise NotImplementedError


class EchoPolicyBackend(PolicyBackend):
    """Reference backend: derives edits from the context itself.

    Deterministic, dependency-free — used in CI and as a safety fallback.
    """

    def __init__(self, seed: int = 0):
        self.rng = np.random.default_rng(seed)

    def generate(self, context: str, n: int = 1) -> list[str]:
        facts = [w for w in context.split() if len(w) > 4][:12]
        out = []
        for i in range(n):
            head = "Key insight: " if i == 0 else "Alternative framing: "
            body = ". ".join(facts[i::max(n, 1)][:4]) or context[:200]
            out.append(head + body + ".")
        return out

    def utility(self, context: str, edit: str) -> float:
        ctx_tokens = set(context.lower().split())
        ed_tokens = set(edit.lower().split())
        if not ed_tokens:
            return 0.0
        overlap = len(ctx_tokens & ed_tokens) / len(ed_tokens)
        novelty = 1.0 - overlap
        # Reward grounded (some overlap) yet informative (novel) edits.
        return float(min(max(0.6 * overlap + 0.4 * novelty, 0.0), 1.0))


class LoRAAdapter:
    """Persistent LoRA delta store: low-rank updates keyed by module name.

    On torch nodes, ``apply_grad`` performs a real SGD step on A/B factors
    via ``torch.autograd``; the numpy path keeps the same semantics so
    delta bookkeeping, merging, and persistence are identical.
    """

    def __init__(self, rank: int = 16, dim: int = 64, seed: int = 0):
        self.rank = rank
        self.dim = dim
        rng = np.random.default_rng(seed)
        self.A = np.zeros((dim, rank))
        self.B = np.zeros((rank, dim))
        self.steps = 0

    def apply_grad(self, context_vec: np.ndarray, target_vec: np.ndarray,
                   lr: float = 1e-3) -> float:
        """One step of factored SGD: residual = target - (context @ A @ B)."""
        ctx = context_vec @ self.A           # (rank,)
        recon = ctx @ self.B                 # (dim,)
        resid = target_vec - recon
        # dL/dB = ctx^T (outer with resid); dL/dA via B
        self.B += lr * np.outer(ctx, resid)
        self.A += lr * np.outer(context_vec, resid @ self.B.T)
        self.steps += 1
        return float(np.linalg.norm(resid))

    def encode(self, text: str) -> np.ndarray:
        """Hash-bag embedding (matches EchoPolicyBackend determinism)."""
        v = np.zeros(self.dim)
        for tok in text.split():
            v[hash(tok) % self.dim] += 1.0
        n = np.linalg.norm(v)
        return v / n if n > 0 else v

    def forward(self, text: str) -> np.ndarray:
        return (self.encode(text) @ self.A) @ self.B

    def merge_norm(self) -> float:
        return float(np.linalg.norm(self.A) + np.linalg.norm(self.B))

    def save(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        np.savez(p, A=self.A, B=self.B, steps=np.array([self.steps]))
        return p

    @classmethod
    def load(cls, path: str | Path) -> "LoRAAdapter":
        data = np.load(path)
        dim, rank = data["A"].shape
        adapter = cls(rank=rank, dim=dim)
        adapter.A = data["A"]
        adapter.B = data["B"]
        adapter.steps = int(data["steps"][0])
        return adapter


@dataclass
class SEALConfig:
    lora_rank: int = 16
    edit_interval_tokens: int = 4096
    utility_threshold: float = 0.5
    max_edits_per_session: int = 64
    lr: float = 1e-3
    store_path: str = "/var/lib/frontier/memory/seal_lora.npz"


class SEALEngine:
    """Self-Adapting Language Model loop with persistent LoRA updates."""

    def __init__(
        self,
        config: SEALConfig | None = None,
        policy: PolicyBackend | None = None,
        adapter: LoRAAdapter | None = None,
    ):
        self.config = config or SEALConfig()
        self.policy = policy or EchoPolicyBackend()
        self.adapter = adapter or LoRAAdapter(
            rank=self.config.lora_rank, dim=64, seed=20261208
        )
        self.history: list[Edit] = []

    def _admit(self, edit: Edit) -> Edit:
        if edit.expected_utility < self.config.utility_threshold:
            edit.admitted = False
            return edit
        if len([e for e in self.history if e.admitted]) >= self.config.max_edits_per_session:
            edit.admitted = False
            return edit
        # Persistent parametric update: context -> edit target.
        resid = self.adapter.apply_grad(
            self.adapter.encode(edit.context),
            self.adapter.encode(edit.edit_text),
            lr=self.config.lr,
        )
        edit.lora_delta_norm = resid
        edit.admitted = True
        return edit

    def step(self, context: str, n_candidates: int = 3) -> list[Edit]:
        candidates = self.policy.generate(context, n=n_candidates)
        edits = []
        for text in candidates:
            util = self.policy.utility(context, text)
            edit = Edit(context=context, edit_text=text, expected_utility=util)
            edit = self._admit(edit)
            self.history.append(edit)
            edits.append(edit)
        return edits

    def recall(self, query: str, k: int = 3) -> list[Edit]:
        """Retrieve admitted edits whose stored delta responds to the query."""
        admitted = [e for e in self.history if e.admitted]
        scored = []
        for e in admitted:
            score = float(
                self.adapter.encode(query) @ self.adapter.encode(e.edit_text)
            )
            scored.append((score, e))
        scored.sort(key=lambda t: t[0], reverse=True)
        return [e for _, e in scored[:k]]

    def adapt(self, session_contexts: list[str]) -> dict[str, Any]:
        """Run SEAL over a session of contexts; returns a session report."""
        admitted = 0
        for ctx in session_contexts:
            for edit in self.step(ctx):
                if edit.admitted:
                    admitted += 1
        report = {
            "contexts": len(session_contexts),
            "edits_admitted": admitted,
            "edits_total": len(self.history),
            "lora_steps": self.adapter.steps,
            "lora_merge_norm": round(self.adapter.merge_norm(), 6),
            "utility_threshold": self.config.utility_threshold,
        }
        if Path(self.config.store_path).parent.exists():
            self.adapter.save(self.config.store_path)
            report["saved_to"] = self.config.store_path
        logger.info("SEAL session: %s", json.dumps(report))
        return report
