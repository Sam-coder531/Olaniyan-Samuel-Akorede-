"""Shared launcher utilities: hostfile generation, torchrun argument building,
environment assembly, and dry-run / exec modes used by every backend."""

from __future__ import annotations

import os
import shlex
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence


@dataclass
class LaunchPlan:
    """A fully-resolved launch: command argv + environment + working dir."""

    argv: list[str]
    env: dict[str, str] = field(default_factory=dict)
    cwd: str | None = None
    backend: str = ""

    def shell(self) -> str:
        return " ".join(shlex.quote(a) for a in self.argv)

    def run(self, dry_run: bool = False) -> int:
        if dry_run:
            print(f"[dry-run:{self.backend}] {self.shell()}")
            return 0
        env = {**os.environ, **self.env}
        proc = subprocess.run(self.argv, env=env, cwd=self.cwd)
        return proc.returncode


def write_hostfile(nodes: Sequence[str], gpus_per_node: int, path: str | Path) -> Path:
    """Generate a torchrun/Megatron hostfile: `slots=N` per line."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"{node} slots={gpus_per_node}" for node in nodes]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def torchrun_argv(
    script: str,
    nnodes: int,
    nproc_per_node: int,
    master_addr: str = "127.0.0.1",
    master_port: int = 29500,
    rdzv_backend: str = "static",
    extra: Sequence[str] = (),
    module: bool = False,
) -> list[str]:
    argv = [
        "torchrun",
        "--nnodes", str(nnodes),
        "--nproc_per_node", str(nproc_per_node),
        "--master_addr", master_addr,
        "--master_port", str(master_port),
        "--rdzv_backend", rdzv_backend,
    ]
    argv += ["-m"] if module else []
    argv += [script, *extra]
    return argv


def base_env(overrides: dict[str, Any] | None = None) -> dict[str, str]:
    env = {
        "TOKENIZERS_PARALLELISM": "false",
        "OMP_NUM_THREADS": "1",
        "PYTHONUNBUFFERED": "1",
        "CUDA_DEVICE_MAX_CONNECTIONS": "1",
    }
    for k, v in (overrides or {}).items():
        env[str(k)] = str(v)
    return env


def require_bin(name: str) -> str:
    from shutil import which

    path = which(name)
    if path is None:
        raise FileNotFoundError(
            f"Required binary {name!r} not found on PATH. "
            "Install it inside the training container (see docker/)."
        )
    return path


def load_tier(path: str | Path) -> dict[str, Any]:
    import yaml

    with open(path, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)
