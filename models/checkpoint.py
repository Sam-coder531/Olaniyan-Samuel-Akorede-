"""Checkpoint save / restore with integrity hashes.

Layout (directory):
    config.json            — model configuration (serialized)
    tokenizer.json         — tokenizer snapshot (when provided)
    model.safetensors|pt   — model weights
    optimizer.pt           — optimizer state (optional)
    trainer_state.json     — step, loss, seed, RNG states (optional)
    MANIFEST.json          — sha256 of every artifact + model fingerprint

Every save produces a manifest; every load verifies hashes (fail-closed:
corrupt or mismatched checkpoints raise).
"""

from __future__ import annotations

import hashlib
import json
import random
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn


def sha256_file(path: str | Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def tensor_state_hash(state: dict[str, torch.Tensor]) -> str:
    h = hashlib.sha256()
    for key in sorted(state):
        h.update(key.encode())
        t = state[key].detach().cpu().contiguous()
        h.update(str(t.dtype).encode())
        h.update(str(tuple(t.shape)).encode())
        h.update(t.numpy().tobytes())
    return h.hexdigest()


@dataclass
class CheckpointManifest:
    step: int
    created_unix: float
    model_config_hash: str
    weights_sha256: str
    files: dict[str, str] = field(default_factory=dict)
    tokenizer_hash: str = ""
    seed: int = 0
    extra: dict[str, Any] = field(default_factory=dict)

    def save(self, path: str | Path) -> Path:
        p = Path(path)
        p.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        return p

    @classmethod
    def load(cls, path: str | Path) -> "CheckpointManifest":
        return cls(**json.loads(Path(path).read_text(encoding="utf-8")))


class CheckpointManager:
    """Save/restore model + optimizer + trainer state with verification."""

    def __init__(self, directory: str | Path, keep_last: int = 3):
        self.directory = Path(directory)
        self.keep_last = keep_last
        self.directory.mkdir(parents=True, exist_ok=True)

    # -- saving -------------------------------------------------------------
    def save(
        self,
        model: nn.Module,
        step: int,
        config: dict[str, Any] | None = None,
        optimizer: torch.optim.Optimizer | None = None,
        tokenizer_path: str | Path | None = None,
        seed: int = 0,
        extra_state: dict[str, Any] | None = None,
        tag: str | None = None,
    ) -> CheckpointManifest:
        name = tag or f"step_{step:08d}"
        ckpt_dir = self.directory / name
        ckpt_dir.mkdir(parents=True, exist_ok=True)

        files: dict[str, str] = {}

        # config
        if config is not None:
            cfg_path = ckpt_dir / "config.json"
            cfg_path.write_text(json.dumps(config, indent=2, default=str),
                                encoding="utf-8")
            files["config.json"] = sha256_file(cfg_path)

        # weights
        state = {k: v.detach().cpu() for k, v in model.state_dict().items()}
        weights_path = ckpt_dir / "model.pt"
        torch.save(state, weights_path)
        files["model.pt"] = sha256_file(weights_path)
        weights_hash = tensor_state_hash(state)

        # optimizer
        if optimizer is not None:
            opt_path = ckpt_dir / "optimizer.pt"
            torch.save(optimizer.state_dict(), opt_path)
            files["optimizer.pt"] = sha256_file(opt_path)

        # rng + step state (training-state recovery)
        rng_state = {
            "python": random.getstate(),
            "numpy": np.random.get_state(),
            "torch": torch.get_rng_state(),
            "cuda": torch.cuda.get_rng_state_all() if torch.cuda.is_available() else None,
        }
        trainer_state = {
            "step": step,
            "seed": seed,
            "rng": rng_state,
            "saved_unix": time.time(),
            "extra": extra_state or {},
        }
        ts_path = ckpt_dir / "trainer_state.pt"
        torch.save(trainer_state, ts_path)
        files["trainer_state.pt"] = sha256_file(ts_path)

        # tokenizer snapshot
        tok_hash = ""
        if tokenizer_path is not None and Path(tokenizer_path).exists():
            tok_dest = ckpt_dir / "tokenizer.json"
            tok_dest.write_bytes(Path(tokenizer_path).read_bytes())
            tok_hash = sha256_file(tok_dest)
            files["tokenizer.json"] = tok_hash

        config_hash = hashlib.sha256(
            json.dumps(config or {}, sort_keys=True, default=str).encode()
        ).hexdigest()[:16]

        manifest = CheckpointManifest(
            step=step,
            created_unix=time.time(),
            model_config_hash=config_hash,
            weights_sha256=weights_hash,
            files=files,
            tokenizer_hash=tok_hash,
            seed=seed,
        )
        manifest.save(ckpt_dir / "MANIFEST.json")
        self._prune()
        return manifest

    def _prune(self) -> None:
        ckpts = sorted(
            d for d in self.directory.iterdir()
            if d.is_dir() and d.name.startswith("step_")
        )
        for old in ckpts[: max(len(ckpts) - self.keep_last, 0)]:
            for f in old.iterdir():
                f.unlink()
            old.rmdir()

    # -- loading ------------------------------------------------------------
    def load(
        self,
        model: nn.Module,
        tag_or_step: str | int | None = None,
        optimizer: torch.optim.Optimizer | None = None,
        restore_rng: bool = False,
        strict_verify: bool = True,
    ) -> dict[str, Any]:
        """Restore a checkpoint. Verifies all hashes when strict_verify.

        Returns trainer_state (step, seed, extra).
        """
        ckpt_dir = self._resolve(tag_or_step)
        manifest = CheckpointManifest.load(ckpt_dir / "MANIFEST.json")

        if strict_verify:
            for fname, expected in manifest.files.items():
                fpath = ckpt_dir / fname
                if not fpath.exists():
                    raise FileNotFoundError(
                        f"checkpoint file missing: {fpath} (manifest expects it)"
                    )
                actual = sha256_file(fpath)
                if actual != expected:
                    raise ValueError(
                        f"checkpoint integrity failure for {fname}: "
                        f"sha256 {actual[:12]}... != {expected[:12]}..."
                    )

        state = torch.load(ckpt_dir / "model.pt", map_location="cpu",
                           weights_only=False)
        model.load_state_dict(state, strict=True)

        if optimizer is not None and (ckpt_dir / "optimizer.pt").exists():
            optimizer.load_state_dict(
                torch.load(ckpt_dir / "optimizer.pt", map_location="cpu",
                           weights_only=False)
            )

        trainer_state = torch.load(ckpt_dir / "trainer_state.pt",
                                   map_location="cpu", weights_only=False)
        if restore_rng:
            random.setstate(trainer_state["rng"]["python"])
            np.random.set_state(trainer_state["rng"]["numpy"])
            torch.set_rng_state(
                torch.as_tensor(trainer_state["rng"]["torch"], dtype=torch.uint8)
            )
            if trainer_state["rng"].get("cuda") and torch.cuda.is_available():
                torch.cuda.set_rng_state_all(
                    [torch.as_tensor(s, dtype=torch.uint8)
                     for s in trainer_state["rng"]["cuda"]]
                )
        return trainer_state

    def _resolve(self, tag_or_step: str | int | None) -> Path:
        if tag_or_step is None:
            ckpts = sorted(
                d for d in self.directory.iterdir()
                if d.is_dir() and d.name.startswith("step_")
            )
            if not ckpts:
                raise FileNotFoundError(f"no checkpoints in {self.directory}")
            return ckpts[-1]
        if isinstance(tag_or_step, int):
            tag_or_step = f"step_{tag_or_step:08d}"
        path = self.directory / str(tag_or_step)
        if not path.exists():
            raise FileNotFoundError(f"checkpoint {path} not found")
        return path

    def latest_step(self) -> int | None:
        try:
            state = torch.load(
                self._resolve(None) / "trainer_state.pt",
                map_location="cpu", weights_only=False,
            )
            return int(state["step"])
        except (FileNotFoundError, FileNotFoundError):
            return None
        except Exception:
            return None

    def verify(self, tag_or_step: str | int | None = None) -> dict[str, Any]:
        """Independent integrity verification of a stored checkpoint."""
        ckpt_dir = self._resolve(tag_or_step)
        manifest = CheckpointManifest.load(ckpt_dir / "MANIFEST.json")
        results = {}
        all_ok = True
        for fname, expected in manifest.files.items():
            fpath = ckpt_dir / fname
            ok = fpath.exists() and sha256_file(fpath) == expected
            results[fname] = {"ok": ok, "expected": expected[:16]}
            all_ok = all_ok and ok
        return {
            "ok": all_ok,
            "step": manifest.step,
            "weights_sha256": manifest.weights_sha256,
            "files": results,
        }
