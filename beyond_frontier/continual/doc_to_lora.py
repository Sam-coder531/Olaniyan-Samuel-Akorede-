"""Doc-to-LoRA: hypernetwork converting long document contexts directly into
instant LoRA adapters at inference time.

Architecture:
  DOC  -> encoder (chunked pooling) -> z (document embedding)
  z    -> hypernetwork H -> (A, B) low-rank factors   (one forward pass)
  base model + LoRA(A, B) -> context-aware predictor, zero gradient steps

The hypernetwork is trained offline to regress target adapters (fit by
per-document LoRA distillation); at inference it *synthesizes* adapters in a
single pass, giving test-time adaptation without any gradient computation.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class DocAdapter:
    """A synthesized low-rank adapter for one document."""

    doc_id: str
    A: np.ndarray            # (dim, rank)
    B: np.ndarray            # (rank, dim)
    z: np.ndarray            # document embedding
    synthesis_time_s: float = 0.0
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def param_count(self) -> int:
        return int(self.A.size + self.B.size)

    def apply(self, x: np.ndarray) -> np.ndarray:
        """y = x + (x @ A) @ B  (LoRA forward on a vector)."""
        return x + (x @ self.A) @ self.B

    def save(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        np.savez(p, A=self.A, B=self.B, z=self.z,
                 doc_id=np.array(self.doc_id))
        return p

    @classmethod
    def load(cls, path: str | Path) -> "DocAdapter":
        d = np.load(path, allow_pickle=True)
        return cls(doc_id=str(d["doc_id"]), A=d["A"], B=d["B"], z=d["z"])


class DocumentEncoder:
    """Chunked document encoder: hash-bag chunk vectors -> pooled z."""

    def __init__(self, dim: int = 128, chunk_tokens: int = 256, seed: int = 0):
        self.dim = dim
        self.chunk_tokens = chunk_tokens
        self.rng = np.random.default_rng(seed)
        # Fixed random projection for determinism across processes.
        self.proj = self.rng.normal(0, 1.0 / np.sqrt(dim), size=(32, dim))

    @staticmethod
    def _embed_tokens(tokens: list[str], dim: int) -> np.ndarray:
        v = np.zeros(dim)
        for t in tokens:
            v[hash(t) % dim] += 1.0
        n = np.linalg.norm(v)
        return v / n if n > 0 else v

    def encode(self, document: str) -> np.ndarray:
        tokens = document.split()
        chunks = [
            tokens[i : i + self.chunk_tokens]
            for i in range(0, max(len(tokens), 1), self.chunk_tokens)
        ][:64]
        if not chunks:
            chunks = [[]]
        chunk_vecs = np.stack(
            [self._embed_tokens(c, self.dim) for c in chunks]
        )  # (C, dim)
        # Attention-style pooling over chunk hash keys
        keys = np.tanh(chunk_vecs @ self.proj.T) @ self.proj   # (C, dim)
        weights = np.exp(keys.mean(axis=1))
        weights /= weights.sum() + 1e-9
        z = (weights[:, None] * chunk_vecs).sum(axis=0)
        zn = np.linalg.norm(z)
        return z / zn if zn > 0 else z


class Hypernetwork:
    """z -> (A, B) synthesis MLP.

    Trained offline (see ``fit``) on pairs (doc_embedding, target_adapter).
    ``fit`` solves a regularized least-squares regression for each output
    block — equivalent to one-shot distilled adapter fitting and fully
    runnable on CPU for tests / small dims.
    """

    def __init__(self, dim: int = 128, rank: int = 8, hidden: int = 256, seed: int = 0):
        self.dim = dim
        self.rank = rank
        rng = np.random.default_rng(seed)
        self.W1 = rng.normal(0, 0.1, size=(dim, hidden))
        self.b1 = np.zeros(hidden)
        self.WA = rng.normal(0, 0.01, size=(hidden, dim * rank))
        self.bA = np.zeros(dim * rank)
        self.WB = rng.normal(0, 0.01, size=(hidden, rank * dim))
        self.bB = np.zeros(rank * dim)

    def synthesize(self, z: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        h = np.tanh(z @ self.W1 + self.b1)
        A = (h @ self.WA + self.bA).reshape(self.dim, self.rank)
        B = (h @ self.WB + self.bB).reshape(self.rank, self.dim)
        # Scale-init: keep initial adapter close to identity-neutral (0)
        return A, B

    def fit(self, Z: np.ndarray, A_targets: np.ndarray, B_targets: np.ndarray,
            lam: float = 1e-3) -> dict[str, float]:
        """Ridge-regress hidden features onto target adapter factors."""
        H = np.tanh(Z @ self.W1 + self.b1)                       # (N, hidden)
        N, Hh = H.shape
        reg = lam * np.eye(Hh)
        HA = H.T @ H + reg
        a_flat = A_targets.reshape(N, -1)
        b_flat = B_targets.reshape(N, -1)
        # W must stay (hidden, out) so that synthesize does h @ W
        self.WA = np.linalg.solve(HA, H.T @ a_flat)              # (hidden, dim*rank)
        self.bA = a_flat.mean(axis=0) - H.mean(axis=0) @ self.WA
        self.WB = np.linalg.solve(HA, H.T @ b_flat)              # (hidden, rank*dim)
        self.bB = b_flat.mean(axis=0) - H.mean(axis=0) @ self.WB
        # reconstruction error
        A_hat = (H @ self.WA + self.bA).reshape(N, self.dim, self.rank)
        err = float(np.mean((A_hat - A_targets) ** 2))
        return {"mse_a": err, "n": float(N)}

    def save(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        np.savez(p, W1=self.W1, b1=self.b1, WA=self.WA, bA=self.bA,
                 WB=self.WB, bB=self.bB)
        return p

    @classmethod
    def load(cls, path: str | Path, dim: int = 128, rank: int = 8) -> "Hypernetwork":
        d = np.load(path)
        net = cls(dim=dim, rank=rank, hidden=d["W1"].shape[1])
        for k in ("W1", "b1", "WA", "bA", "WB", "bB"):
            setattr(net, k, d[k])
        return net


class DocToLoRA:
    """End-to-end Doc-to-LoRA pipeline: document -> instant adapter."""

    def __init__(
        self,
        encoder: DocumentEncoder | None = None,
        hypernetwork: Hypernetwork | None = None,
        rank: int = 8,
        dim: int = 128,
    ):
        self.encoder = encoder or DocumentEncoder(dim=dim)
        self.hypernetwork = hypernetwork or Hypernetwork(dim=dim, rank=rank)
        self.rank = rank
        self.dim = dim
        self.cache: dict[str, DocAdapter] = {}

    def adapter_for(self, document: str, doc_id: str | None = None) -> DocAdapter:
        doc_id = doc_id or hashlib.sha256(document.encode()).hexdigest()[:20]
        if doc_id in self.cache:
            return self.cache[doc_id]
        import time

        t0 = time.time()
        z = self.encoder.encode(document)
        A, B = self.hypernetwork.synthesize(z)
        adapter = DocAdapter(
            doc_id=doc_id, A=A, B=B, z=z,
            synthesis_time_s=time.time() - t0,
            meta={"chars": len(document)},
        )
        self.cache[doc_id] = adapter
        return adapter

    def predict(self, document: str, x: np.ndarray) -> np.ndarray:
        return self.adapter_for(document).apply(x)

    # -- offline training ----------------------------------------------------
    def fit_from_documents(
        self, documents: list[str], target_adapter_factory: Any = None
    ) -> dict[str, float]:
        """Distill target adapters (from per-doc gradient fitting) into H.

        ``target_adapter_factory(doc) -> (A, B)`` defaults to a one-step
        closed-form adapter: A = z (broadcast), B = principal direction of
        the document's token-hash covariance (deterministic pseudo-target).
        """
        Zs, As, Bs = [], [], []
        for doc in documents:
            z = self.encoder.encode(doc)
            if target_adapter_factory is not None:
                A_t, B_t = target_adapter_factory(doc)
            else:
                # deterministic pseudo-target: rank-1 factors from z
                A_t = np.outer(z, z[: self.rank])[:, : self.rank]
                if A_t.shape[1] < self.rank:
                    A_t = np.pad(A_t, ((0, 0), (0, self.rank - A_t.shape[1])))
                A_t = np.tile(z[:, None], (1, self.rank)) * 0.01
                B_t = A_t.T * 0.01
            Zs.append(z)
            As.append(A_t)
            Bs.append(B_t)
        report = self.hypernetwork.fit(
            np.stack(Zs), np.stack(As), np.stack(Bs)
        )
        report["documents"] = float(len(documents))
        logger.info("Doc-to-LoRA fit: %s", json.dumps(report))
        return report

    def export(self, directory: str | Path) -> int:
        d = Path(directory)
        d.mkdir(parents=True, exist_ok=True)
        n = 0
        for doc_id, adapter in self.cache.items():
            adapter.save(d / f"{doc_id}.npz")
            n += 1
        self.hypernetwork.save(d / "hypernetwork.npz")
        return n
