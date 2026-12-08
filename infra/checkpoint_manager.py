"""Checkpoint orchestration for training loops: interval-based saves,
resume-with-verification, retention, and training-state (step/optimizer/
scheduler/RNG) recovery. Wraps models.checkpoint.CheckpointManager with
trainer-facing policy.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import torch
import torch.nn as nn

from models.checkpoint import CheckpointManager

logger = logging.getLogger(__name__)


class TrainingCheckpointController:
    """Policy layer: save every N steps, keep last K, verify on resume."""

    def __init__(
        self,
        directory: str | Path,
        save_every: int = 100,
        keep_last: int = 3,
        verify_on_resume: bool = True,
    ):
        if save_every <= 0:
            raise ValueError("save_every must be positive")
        self.save_every = save_every
        self.verify_on_resume = verify_on_resume
        self.manager = CheckpointManager(directory, keep_last=keep_last)
        self.directory = Path(directory)
        self.saves: list[dict[str, Any]] = []

    def maybe_save(
        self,
        model: nn.Module,
        step: int,
        optimizer: torch.optim.Optimizer | None = None,
        scheduler: Any | None = None,
        config: dict[str, Any] | None = None,
        tokenizer_path: str | Path | None = None,
        seed: int = 0,
        extra: dict[str, Any] | None = None,
        force: bool = False,
    ) -> bool:
        """Save when step hits the interval (or force). Returns saved?."""
        if not force and step % self.save_every != 0:
            return False
        state: dict[str, Any] = {"step": step}
        if scheduler is not None and hasattr(scheduler, "state_dict"):
            state["scheduler"] = scheduler.state_dict()
        if extra:
            state["extra"] = extra
        manifest = self.manager.save(
            model, step,
            config=config,
            optimizer=optimizer,
            tokenizer_path=tokenizer_path,
            seed=seed,
            extra_state=state,
        )
        record = {
            "step": step,
            "weights_sha256": manifest.weights_sha256[:16],
            "unix": manifest.created_unix,
        }
        self.saves.append(record)
        logger.info("checkpoint saved step=%d sha=%s", step,
                     record["weights_sha256"])
        # side-car index for quick inspection
        (self.directory / "checkpoints.json").write_text(
            json.dumps(self.saves, indent=2), encoding="utf-8"
        )
        return True

    def resume(
        self,
        model: nn.Module,
        optimizer: torch.optim.Optimizer | None = None,
        step: int | str | None = None,
        restore_rng: bool = True,
    ) -> dict[str, Any]:
        """Load latest (or given) checkpoint; verify hashes; return state."""
        trainer_state = self.manager.load(
            model,
            tag_or_step=step,
            optimizer=optimizer,
            restore_rng=restore_rng,
            strict_verify=self.verify_on_resume,
        )
        logger.info(
            "resumed from step=%s (weights verified: %s)",
            trainer_state.get("step"), self.verify_on_resume,
        )
        return trainer_state

    def verify_latest(self) -> dict[str, Any]:
        return self.manager.verify()

    def has_checkpoints(self) -> bool:
        return any(self.directory.glob("step_*/MANIFEST.json"))
