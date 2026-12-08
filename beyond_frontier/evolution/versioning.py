"""Versioned evolution history with rollback.

Every generation is committed as an immutable version: program populations,
scores, and RNG seed state. Rollback restores a previous version exactly.
Evolution output NEVER auto-deploys — deployment requires passing the
external release gate (evals/gatekeeper), which this module does not call.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

VERSION_SCHEMA = "evolution-history-v1"


class UnknownVersionError(KeyError):
    """Rollback target does not exist in history."""


class RollbackError(RuntimeError):
    """Rollback refused (e.g. would roll back to the current version)."""


@dataclass
class GenerationSnapshot:
    version: str                 # e.g. "gen-0003"
    generation: int
    created_ts: float
    population: list[dict[str, Any]]   # candidate dicts (vars(cand))
    best_program_id: str | None
    best_score: float
    rng_state: tuple | None = None     # random.Random state
    stats: dict[str, Any] = field(default_factory=dict)

    def content_hash(self) -> str:
        payload = json.dumps(
            {"population": self.population, "best": self.best_program_id},
            sort_keys=True,
        ).encode()
        return hashlib.sha256(payload).hexdigest()


class EvolutionHistory:
    """Immutable per-generation snapshots + exact rollback."""

    def __init__(self, store_dir: str | Path | None = None):
        self._snapshots: dict[str, GenerationSnapshot] = {}
        self._order: list[str] = []
        self._current: str | None = None
        self._store_dir = Path(store_dir) if store_dir else None

    # -- commit ------------------------------------------------------------
    def commit_generation(
        self,
        generation: int,
        population: list[Any],
        best_program_id: str | None,
        best_score: float,
        rng_state: tuple | None = None,
        stats: dict[str, Any] | None = None,
    ) -> GenerationSnapshot:
        version = f"gen-{generation:04d}"
        if version in self._snapshots:
            raise ValueError(f"version {version} already committed")
        pop_dicts = [
            vars(c) if hasattr(c, "__dict__") else dict(c)
            for c in population
        ]
        snap = GenerationSnapshot(
            version=version,
            generation=generation,
            created_ts=time.time(),
            population=pop_dicts,
            best_program_id=best_program_id,
            best_score=best_score,
            rng_state=rng_state,
            stats=stats or {},
        )
        self._snapshots[version] = snap
        self._order.append(version)
        self._current = version
        logger.info("committed evolution %s (hash=%s)",
                    version, snap.content_hash()[:12])
        if self._store_dir:
            self._persist(snap)
        return snap

    def _persist(self, snap: GenerationSnapshot) -> None:
        assert self._store_dir is not None
        self._store_dir.mkdir(parents=True, exist_ok=True)
        path = self._store_dir / f"{snap.version}.json"
        payload = asdict(snap)
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # -- query -------------------------------------------------------------
    @property
    def current(self) -> str | None:
        return self._current

    def versions(self) -> list[str]:
        return list(self._order)

    def get(self, version: str) -> GenerationSnapshot:
        if version not in self._snapshots:
            raise UnknownVersionError(version)
        return self._snapshots[version]

    def __len__(self) -> int:
        return len(self._snapshots)

    # -- rollback ----------------------------------------------------------
    def rollback(self, version: str) -> GenerationSnapshot:
        """Move the current pointer back to `version` (exact snapshot).

        Returns the restored snapshot. Subsequent commits continue from the
        restored position's generation number (caller must re-commit with a
        NEW generation id — never overwrite history).
        """
        snap = self.get(version)
        if self._current == version:
            raise RollbackError(f"already at {version}")
        self._current = version
        logger.warning("evolution rolled back to %s (best_score=%.4f)",
                       version, snap.best_score)
        return snap

    def restore_rng(self, version: str) -> tuple:
        """Return the RNG state stored with `version` (None if absent)."""
        snap = self.get(version)
        if snap.rng_state is None:
            raise RollbackError(f"{version} has no RNG state")
        return snap.rng_state

    def summary(self) -> dict[str, Any]:
        return {
            "schema": VERSION_SCHEMA,
            "current": self._current,
            "versions": self.versions(),
            "scores": {
                v: self._snapshots[v].best_score for v in self._order
            },
            "hashes": {
                v: self._snapshots[v].content_hash()[:16]
                for v in self._order
            },
        }
