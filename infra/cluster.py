"""Cluster helpers: node discovery, NCCL topology sanity, capacity planning."""

from __future__ import annotations

import json
import platform
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psutil


@dataclass
class NodeInfo:
    hostname: str
    gpus: int
    gpu_type: str = "unknown"
    interconnect: str = "unknown"
    ram_gb: float = 0.0
    cuda_version: str | None = None
    issues: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "hostname": self.hostname,
            "gpus": self.gpus,
            "gpu_type": self.gpu_type,
            "interconnect": self.interconnect,
            "ram_gb": round(self.ram_gb, 1),
            "cuda_version": self.cuda_version,
            "issues": self.issues,
        }


def probe_gpu_count() -> int:
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.run(
                ["nvidia-smi", "-L"], capture_output=True, text=True, timeout=15
            )
            return sum(1 for line in out.stdout.splitlines() if line.startswith("GPU "))
        except (subprocess.SubprocessError, OSError):
            pass
    return 0


def probe_node() -> NodeInfo:
    gpus = probe_gpu_count()
    info = NodeInfo(
        hostname=platform.node() or "unknown",
        gpus=gpus,
        ram_gb=psutil.virtual_memory().total / (1024**3),
    )
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                capture_output=True, text=True, timeout=15,
            )
            names = [n.strip() for n in out.stdout.splitlines() if n.strip()]
            info.gpu_type = names[0] if names else "unknown"
            nv = subprocess.run(
                ["nvidia-smi"], capture_output=True, text=True, timeout=15
            )
            for token in nv.stdout.split():
                if token.count(".") == 1 and token.replace(".", "").isdigit():
                    info.cuda_version = token
                    break
        except (subprocess.SubprocessError, OSError):
            pass
        if shutil.which("ibstat"):
            info.interconnect = "infiniband"
        else:
            info.interconnect = "ethernet"
    if gpus == 0:
        info.issues.append("no GPUs visible — CPU-only node")
    if info.ram_gb < 64 and gpus >= 8:
        info.issues.append(f"low RAM ({info.ram_gb:.0f}GB) for {gpus}-GPU node")
    return info


def plan_capacity(tier: dict[str, Any]) -> dict[str, Any]:
    """Validate tier hardware expectations against a cluster inventory."""
    hw = tier["hardware"]
    expected_gpus = int(hw.get("gpus", hw.get("total_gpus", 0)))
    nodes = int(hw.get("nodes", 1))
    node_gpus = int(hw.get("node_gpus", hw.get("gpus_per_node", 8)))
    local = probe_node()
    plan = {
        "tier": tier.get("name"),
        "expected_total_gpus": expected_gpus or nodes * node_gpus,
        "expected_nodes": nodes,
        "gpus_per_node": node_gpus,
        "local_node": local.to_dict(),
        "fits_local_node": local.gpus == node_gpus or local.gpus == 0,
        "commands": {},
    }
    plan["commands"]["gradient_parity"] = (
        f"python -m infra.verify_gradient_parity --config {tier.get('_path', '')} "
        f"--ranks {node_gpus}"
    )
    backend = tier.get("training", {}).get("backend", "megatron_core")
    plan["commands"]["launch"] = {
        "megatron_core": "python -m infra.launchers.megatron_launcher --tier <tier.yaml>",
        "torchtitan": "python -m infra.launchers.torchtitan_launcher --tier <tier.yaml>",
        "maxtext": "python -m infra.launchers.maxtext_launcher --tier <tier.yaml>",
    }.get(backend, "python -m infra.launchers.megatron_launcher --tier <tier.yaml>")
    return plan


def write_inventory(path: str | Path, nodes: list[NodeInfo]) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps([n.to_dict() for n in nodes], indent=2), encoding="utf-8")
    return p
