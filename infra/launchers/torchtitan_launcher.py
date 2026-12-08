"""PyTorch TorchTitan launcher (mid-scale / MXFP8): FSDP2 + FlashAttention +
Liger-Kernel. Used for Tier-2 continual pretraining and multimodal alignment."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from infra.launchers.base import (
    LaunchPlan,
    base_env,
    load_tier,
    torchrun_argv,
    write_hostfile,
)

TORCHTANIT_SCRIPT = "train.py"  # torchtitan entrypoint (installed in container)


def build_torchtitan_overrides(tier: dict[str, Any]) -> list[str]:
    training = tier["training"]
    model = tier["foundation"]["model"]
    par = training["parallelism"]
    data = training.get("data", {})
    opt = training.get("optimizer", {})
    overrides = [
        "--model.name", "hybrid_latent_moe",
        "--model.hidden_size", str(model.get("hidden_size", 5120)),
        "--model.num_layers", str(model.get("num_layers", 48)),
        "--model.num_attention_heads", str(model.get("num_attention_heads", 40)),
        "--model.moe.num_experts", str((model.get("moe") or {}).get("num_experts", 64)),
        "--model.moe.top_k", str((model.get("moe") or {}).get("top_k", 8)),
        "--model.moe.latent_dim", str((model.get("moe") or {}).get("latent_dim", 1024)),
        "--model.ssm.hybrid_ratio", str((model.get("ssm") or {}).get("hybrid_ratio", 7)),
        "--model.max_seq_len", str(tier["foundation"].get("max_context_len", 262144)),
        "--parallelism.tensor_parallel", str(par.get("tensor_parallel", 1)),
        "--parallelism.pipeline_parallel", str(par.get("pipeline_parallel", 1)),
        "--parallelism.expert_parallel", str(par.get("expert_parallel", 1)),
        "--parallelism.context_parallel", str(par.get("context_parallel", 1)),
        "--optimizer.name", "adamw",
        "--optimizer.lr", str(opt.get("lr", 3.0e-4)),
        "--optimizer.weight_decay", str(opt.get("weight_decay", 0.1)),
        "--optimizer.grad_clip", str(opt.get("grad_clip", 1.0)),
        "--training.batch_size", str(data.get("global_batch_size", 1024)),
        "--training.seq_len", str(tier["foundation"].get("max_context_len", 262144)),
        "--training.mixed_precision", "mxfp8" if training.get("precision") == "mxfp8" else "bf16",
        "--training.enable_flash_attention", "true",
        "--training.enable_liger_kernel", "true",
        "--training.data_path", str(data.get("blend_config", "configs/data/pretraining_blend.yaml")),
        "--training.seed", str(data.get("shuffle_seed", 20261208)),
        "--checkpoint.dir", str(data.get("ckpt_dir", "/checkpoints/torchtitan")),
        "--logging.log_interval", "10",
        "--activation_checkpointing", "selective",
        "--fsdp2", "true",
    ]
    return overrides


def build_plan(
    tier_path: str | Path,
    nodes: list[str] | None = None,
    nproc_per_node: int = 8,
    master_addr: str = "127.0.0.1",
    master_port: int = 29501,
) -> LaunchPlan:
    tier = load_tier(tier_path)
    hw = tier.get("hardware", {})
    nnodes = int(hw.get("nodes", 1))
    nproc = int(hw.get("node_gpus", nproc_per_node))

    if tier.get("training", {}).get("gradient_parity_check", True):
        import subprocess
        import sys

        rc = subprocess.call(
            [sys.executable, "-m", "infra.verify_gradient_parity",
             "--config", str(tier_path), "--ranks", str(nproc)],
        )
        if rc != 0:
            raise SystemExit("Gradient parity gate FAILED — TorchTitan launch aborted.")

    argv = torchrun_argv(
        script=TORCHTANIT_SCRIPT,
        nnodes=nnodes,
        nproc_per_node=nproc,
        master_addr=master_addr,
        master_port=master_port,
        extra=build_torchtitan_overrides(tier),
    )
    env = base_env(
        {"NCCL_DEBUG": "WARN", "PYTORCH_ENABLE_MXFP8": "1"}
    )
    if nodes:
        hostfile = write_hostfile(nodes, nproc, "/tmp/torchtitan_hostfile")
        env["HOSTFILE"] = str(hostfile)
    return LaunchPlan(argv=argv, env=env, backend="torchtitan")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tier", required=True)
    p.add_argument("--nodes", nargs="*", default=None)
    p.add_argument("--nproc-per-node", type=int, default=8)
    p.add_argument("--master-addr", default="127.0.0.1")
    p.add_argument("--master-port", type=int, default=29501)
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)
    plan = build_plan(args.tier, args.nodes, args.nproc_per_node,
                      args.master_addr, args.master_port)
    print(json.dumps({"backend": plan.backend, "command": plan.shell(),
                      "env_overrides": plan.env}, indent=2))
    return plan.run(dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
