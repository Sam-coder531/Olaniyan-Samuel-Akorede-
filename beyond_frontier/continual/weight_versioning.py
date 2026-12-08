"""Versioned adapter weights with an eval gate BEFORE any weight change.

Contract (continual-learning safety):
  * every applied adapter version is recorded with provenance + content hash;
  * `commit()` runs the eval gate FIRST — a failing gate REJECTS the new
    weights (EvalGateError) and the live adapter is untouched;
  * `rollback(version)` restores any previous version exactly;
  * nothing here deploys anywhere: versions are local artifacts only.
"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

import numpy as np

logger = logging.getLogger(__name__)


class EvalGateError(RuntimeError):
    """New weights failed the evaluation gate and were NOT applied."""


class UnknownVersionError(KeyError):
    pass


@dataclass
class VersionRecord:
    version: str
    parent: str | None
    created_ts: float
    adapter_hash: str
    gate_scores: dict[str, float]
    gate_threshold: float
    gate_passed: bool
    provenance: dict[str, Any] = field(default_factory=dict)


def _adapter_hash(adapter: Any) -> str:
    """Deterministic content hash of an adapter's arrays."""
    h = hashlib.sha256()
    arrays = getattr(adapter, "state_dict", None)
    payload = arrays() if callable(arrays) else vars(adapter)
    for key in sorted(payload):
        val = payload[key]
        h.update(key.encode())
        if isinstance(val, np.ndarray):
            h.update(val.tobytes())
        else:
            h.update(repr(val).encode())
    return h.hexdigest()


def default_gate(adapter: Any, eval_fn: Callable[[Any], dict[str, float]]
                 ) -> dict[str, float]:
    """Plain eval scores; callers supply their own threshold via commit()."""
    return eval_fn(adapter)


class WeightVersionStore:
    """Apply/rollback adapter weights behind an evaluation gate."""

    def __init__(
        self,
        adapter: Any,
        gate_fn: Callable[[Any], dict[str, float]],
        gate_threshold: float,
        gate_metric: str = "score",
        initial_provenance: dict[str, Any] | None = None,
    ):
        self._adapter = adapter
        self._gate_fn = gate_fn
        self._threshold = gate_threshold
        self._metric = gate_metric
        self._records: dict[str, VersionRecord] = {}
        self._order: list[str] = []
        self._current: str | None = None
        self._snapshots: dict[str, dict[str, Any]] = {}
        # v0: the incoming adapter, recorded but not gated (baseline)
        initial_version = self._bump(
            parent=None,
            gate_scores={"baseline": float("nan")},
            gate_passed=True,
            provenance=initial_provenance or {"note": "initial weights"},
        )
        self._snapshots[initial_version] = self._capture(adapter)

    # -- internals ---------------------------------------------------------
    @staticmethod
    def _capture(adapter: Any) -> dict[str, Any]:
        arrays = getattr(adapter, "state_dict", None)
        payload = arrays() if callable(arrays) else vars(adapter)
        return {
            k: (v.copy() if isinstance(v, np.ndarray) else v)
            for k, v in payload.items()
        }

    @staticmethod
    def _load(adapter: Any, snapshot: dict[str, Any]) -> None:
        for k, v in snapshot.items():
            if isinstance(v, np.ndarray):
                setattr(adapter, k, v.copy())
            else:
                setattr(adapter, k, v)

    def _bump(self, parent, gate_scores, gate_passed, provenance) -> str:
        version = f"v{len(self._order)}"
        rec = VersionRecord(
            version=version,
            parent=parent,
            created_ts=time.time(),
            adapter_hash=_adapter_hash(self._adapter),
            gate_scores={k: (float(v) if v == v else None)   # NaN → None
                         for k, v in gate_scores.items()},
            gate_threshold=self._threshold,
            gate_passed=gate_passed,
            provenance=provenance,
        )
        self._records[version] = rec
        self._order.append(version)
        self._current = version
        return version

    # -- public API --------------------------------------------------------
    @property
    def current(self) -> str | None:
        return self._current

    @property
    def adapter(self) -> Any:
        return self._adapter

    def versions(self) -> list[str]:
        return list(self._order)

    def record(self, version: str) -> VersionRecord:
        if version not in self._records:
            raise UnknownVersionError(version)
        return self._records[version]

    def commit(
        self,
        new_adapter: Any,
        provenance: dict[str, Any] | None = None,
    ) -> VersionRecord:
        """Gate new weights; apply + version them ONLY if the gate passes."""
        scores = self._gate_fn(new_adapter)
        value = float(scores.get(self._metric, float("-inf")))
        passed = value >= self._threshold
        if not passed:
            logger.warning(
                "eval gate REJECTED new weights: %s=%.4f < %.4f",
                self._metric, value, self._threshold,
            )
            raise EvalGateError(
                f"eval gate failed: {self._metric}={value:.4f} "
                f"< {self._threshold:.4f} — weights NOT applied"
            )
        # gate passed → swap live weights
        self._load(self._adapter, self._capture(new_adapter))
        version = self._bump(
            parent=self._order[-1],
            gate_scores=scores,
            gate_passed=True,
            provenance=provenance or {},
        )
        self._snapshots[version] = self._capture(self._adapter)
        logger.info("committed weights %s (%s=%.4f)", version,
                    self._metric, value)
        return self.record(version)

    def rollback(self, version: str) -> VersionRecord:
        """Restore the exact weights of `version` (fail-closed on gaps)."""
        rec = self.record(version)
        if version not in self._snapshots:
            raise UnknownVersionError(
                f"no snapshot retained for {version}"
            )
        self._load(self._adapter, self._snapshots[version])
        self._current = version
        logger.warning("weights rolled back to %s (hash=%s)",
                       version, rec.adapter_hash[:12])
        return rec

    def provenance_chain(self) -> list[dict[str, Any]]:
        return [asdict(self._records[v]) for v in self._order]

    def export(self) -> dict[str, Any]:
        return {
            "current": self._current,
            "threshold": self._threshold,
            "metric": self._metric,
            "chain": self.provenance_chain(),
        }
