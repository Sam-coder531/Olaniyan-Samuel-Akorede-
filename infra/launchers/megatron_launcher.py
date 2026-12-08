"""Megatron-Core launcher for large-scale MoE pretraining (Tier 2/3).

Builds the full tensor/pipeline/expert/context-parallel argument set for
`pretrain_gpt.py` (or `pretrain_mlm.py` for multimodal stages) and launches
via torchrun over a hostfile. Supports dry-run for command inspection and a
`--verify-parity` hook that refuses to launch until the gradient-parity gate
passes.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from infra.launchers.base import (
    LaunchPlan,
    base_env,
    load_tier,
    torchrun_argv,
    write_hostfile,
)

# Megatron paths inside the training container
MEGATRON_HOME = "/opt/megatron"
PRETRAIN_SCRIPT = f"{MEGATRON_HOME}/pretrain_gpt.py"


def build_megatron_args(tier: dict[str, Any]) -> list[str]:
    training = tier["training"]
    par = training["parallelism"]
    model = tier["foundation"]["model"]
    data = training.get("data", {})
    opt = training.get("optimizer", {})
    moe = model.get("moe", {}) or {}
    ssm = model.get("ssm", {}) or {}
    mla = model.get("mla", {}) or {}

    args: list[str] = [
        "--num-layers", str(model.get("num_layers", 48)),
        "--hidden-size", str(model.get("hidden_size", 5120)),
        "--num-attention-heads", str(model.get("num_attention_heads", 40)),
        "--seq-length", str(tier["foundation"].get("max_context_len", 262144)),
        "--max-position-embeddings", str(tier["foundation"].get("max_context_len", 262144)),
        "--tokenizer-model", str(data.get("tokenizer", "megatron-community/Megatron-LM-tokenizer")),
        "--micro-batch-size", str(data.get("micro_batch_size", 1)),
        "--global-batch-size", str(data.get("global_batch_size", 1024)),
        "--tensor-model-parallel-size", str(par.get("tensor_parallel", 1)),
        "--pipeline-model-parallel-size", str(par.get("pipeline_parallel", 1)),
        "--context-parallel-size", str(par.get("context_parallel", 1)),
        "--sequence-parallel",
        "--use-mamba-ssm-kernels",
        "--mamba-state-dim", str(ssm.get("state_size", 128)),
        "--mamba-conv-kernel", str(ssm.get("conv_kernel", 4)),
        "--hybrid-mla-ratio", str(ssm.get("hybrid_ratio", 7)),
        "--multi-latent-attention",
        "--mha-head-dim", str(mla.get("head_dim", 128)),
        "--mha-qk-rope-head-dim", str(mla.get("qk_rope_head_dim", 64)),
        "--mha-kv-lora-rank", str(mla.get("kv_lora_rank", 512)),
        "--mha-qk-lora-rank", str(mla.get("qk_lora_rank", 1536)),
        "--lr", str(opt.get("lr", 3.0e-4)),
        "--min-lr", str(opt.get("min_lr", 3.0e-5)),
        "--lr-decay-style", "cosine",
        "--weight-decay", str(opt.get("weight_decay", 0.1)),
        "--clip-grad", str(opt.get("grad_clip", 1.0)),
        "--adam-beta1", str(opt.get("beta1", 0.9)),
        "--adam-beta2", str(opt.get("beta2", 0.95)),
        "--bf16",
        "--use-precision-aware-optimizer",
        "--sequence-parallel",
        "--overlap-gradients",
        "--overlap-param-gather",
        "--data-path", str(data.get("blend_config", "configs/data/pretraining_blend.yaml")),
        "--split", "949,50,1",
        "--num-workers", "4",
        "--log-interval", "10",
        "--save-interval", "1000",
        "--eval-interval", "500",
        "--save", str(data.get("ckpt_dir", "/checkpoints/pretrain")),
        "--load", str(data.get("resume_from", "")) if data.get("resume_from") else "",
        "--tensorboard-dir", "/checkpoints/tensorboard",
    ]
    # MoE
    if moe.get("enabled", False):
        args += [
            "--moe-router-type", "sinkhorn" if moe.get("latent_moe") else "topk",
            "--num-experts", str(moe.get("num_experts", 64)),
            "--moe-top-k", str(moe.get("top_k", 8)),
            "--moe-shared-expert", str(moe.get("shared_experts", 2)),
            "--moe-ffn-hidden-size", str(model.get("ffn_hidden_size", 13824)),
            "--expert-model-parallel-size", str(par.get("expert_parallel", 1)),
            "--moe-aux-loss-coef", str(moe.get("aux_loss_coef", 0.01)),
        ]
        if moe.get("latent_moe"):
            args += [
                "--latent-moe",
                "--latent-moe-dim", str(moe.get("latent_dim", 1024)),
            ]
    # Multi-token prediction
    mtp = model.get("mtp", {}) or {}
    if mtp.get("enabled", False):
        args += ["--multi-token-prediction", "--mtp-num-layers", str(mtp.get("num_heads", 3))]
    # Tri-mode diffusion
    diff = model.get("diffusion", {}) or {}
    if diff.get("enabled", False):
        args += [
            "--tri-mode-diffusion",
            "--diffusion-steps", str(diff.get("diffusion_steps", 64)),
        ]
    # Virtual pipeline (Tier 3)
    if par.get("virtual_pipeline"):
        args += ["--virtual-pipeline-model-parallel-size", str(par["virtual_pipeline"])]
    # MXFP8
    if training.get("precision") == "mxfp8":
        args += ["--fp8-format", "mxfp8", "--fp8-param-gather"]
    return [a for a in args if a != ""]


def build_plan(
    tier_path: str | Path,
    nodes: list[str] | None = None,
    nproc_per_node: int = 8,
    master_addr: str = "127.0.0.1",
    master_port: int = 29500,
    verify_parity: bool = True,
) -> LaunchPlan:
    tier = load_tier(tier_path)
    hw = tier.get("hardware", {})
    nnodes = int(hw.get("nodes", 1))
    nproc = int(hw.get("node_gpus", nproc_per_node))

    # Pre-scale gate: run gradient-parity first when requested.
    if verify_parity and tier.get("training", {}).get("gradient_parity_check", True):
        import subprocess

        rc = subprocess.call(
            [sys.executable, "-m", "infra.verify_gradient_parity",
             "--config", str(tier_path), "--ranks", str(nproc)],
        )
        if rc != 0:
            raise SystemExit(
                "Gradient parity gate FAILED — Megatron launch aborted."
            )

    megatron_args = build_megatron_args(tier)
    argv = torchrun_argv(
        script=PRETRAIN_SCRIPT,
        nnodes=nnodes,
        nproc_per_node=nproc,
        master_addr=master_addr,
        master_port=master_port,
        extra=megatron_args,
    )
    env = base_env(
        {
            "MEGATRON_LM_PATH": MEGATRON_HOME,
            "NCCL_DEBUG": "WARN",
            "CUDA_DEVICE_MAX_CONNECTIONS": "1",
            "NVTE_FLASH_ATTN": "1",
        }
    )
    if nodes:
        hostfile = write_hostfile(nodes, nproc, "/tmp/megatron_hostfile")
        env["HOSTFILE"] = str(hostfile)
        env["NNODES"] = str(nnodes)
    return LaunchPlan(argv=argv, env=env, backend="megatron_core")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tier", required=True, help="tier YAML path")
    p.add_argument("--nodes", nargs="*", default=None, help="node hostnames")
    p.add_argument("--nproc-per-node", type=int, default=8)
    p.add_argument("--master-addr", default="127.0.0.1")
    p.add_argument("--master-port", type=int, default=29500)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--skip-parity", action="store_true",
                   help="BYPASS the mandatory gradient-parity gate (for debugging only)")
    args = p.parse_args(argv)

    plan = build_plan(
        args.tier,
        nodes=args.nodes,
        nproc_per_node=args.nproc_per_node,
        master_addr=args.master_addr,
        master_port=args.master_port,
        verify_parity=not args.skip_parity,
    )
    print(json.dumps({"backend": plan.backend, "command": plan.shell(),
                      "env_overrides": plan.env}, indent=2))
    return plan.run(dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
