"""JAX MaxText launcher for Google Cloud TPU v7 Ironwood / 8tx / 8i Max.

Generates a MaxText `configs/*.yml` overrides list from the tier YAML and
invokes ` MaxText/train.py` via `python -m` on the TPU pod (single-process
per host; ICI interconnect handled by XLA).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from infra.launchers.base import LaunchPlan, base_env, load_tier


def maxtext_overrides(tier: dict[str, Any]) -> list[str]:
    foundation = tier["foundation"]
    model = foundation.get("model", {})
    training = tier["training"]
    data = training.get("data", {})
    opt = training.get("optimizer", {})
    hardware = tier.get("hardware", {})
    tpu = hardware.get("tpu", {})
    moe = model.get("moe", {}) or {}
    ssm = model.get("ssm", {}) or {}

    overrides = [
        "base_emb_dim", str(model.get("hidden_size", 12288)),
        "base_num_layers", str(model.get("num_layers", 96)),
        "base_num_heads", str(model.get("num_attention_heads", 96)),
        "base_mlp_dim", str(model.get("ffn_hidden_size", model.get("hidden_size", 12288) * 4)),
        "vocab_size", str((model.get("early_fusion") or {}).get("vocab_size", 524288)),
        "max_target_length", str(foundation.get("max_context_len", 1048576)),
        "tokenizer_path", str(data.get("tokenizer", "assets/tokenizer.llama2")),
        "optimizer", "adamw",
        "learning_rate", str(opt.get("lr", 1.0e-4)),
        "min_learning_rate", str(opt.get("min_lr", 1.0e-5)),
        "weight_decay", str(opt.get("weight_decay", 0.1)),
        "grad_clip", str(opt.get("grad_clip", 1.0)),
        "adam_b1", str(opt.get("beta1", 0.9)),
        "adam_b2", str(opt.get("beta2", 0.95)),
        "warmup_steps", "1000",
        "bf16", "true",
        "mxfp8", "true" if training.get("precision") == "mxfp8" else "false",
        "enable_flash_attention", "true",
        "tokenizer_type", "tiktoken",
        "per_device_batch_size", str(max(data.get("global_batch_size", 4096) // 6144, 1)),
        "mesh_dim", f"{tpu.get('slice', '8tx').replace('tx', '')},8,8" if tpu else "8,8,8",
        "run_name", tier.get("name", "frontier_tpu"),
        "base_mamba_ssm_state_dim", str(ssm.get("state_size", 128)),
        "hybrid_mla_ratio", str(ssm.get("hybrid_ratio", 7)),
        "num_experts", str(moe.get("num_experts", 256)),
        "num_experts_per_tok", str(moe.get("top_k", 16)),
        "moe_latent_dim", str(moe.get("latent_dim", 2048)),
        "expert_parallel_degree", str(moe.get("expert_parallel", 64)),
        "tensor_parallel_degree", str(training["parallelism"].get("tensor_parallel", 8)),
        "pipeline_parallel_degree", str(training["parallelism"].get("pipeline_parallel", 8)),
        "context_parallel_degree", str(training["parallelism"].get("context_parallel", 8)),
        "dataset_path", str(data.get("dataset_path", "gs://frontier-data/megatron_shards")),
        "checkpoint_dir", str(data.get("ckpt_dir", "gs://frontier-ckpt/maxtext")),
        "async_checkpointing", "true",
        "remat_policy", "full",
        "log_every_n_steps", "10",
        "base_mtp_layers", str((model.get("mtp") or {}).get("num_heads", 4)),
    ]
    return overrides


def build_plan(tier_path: str | Path, dry_defaults: bool = False) -> LaunchPlan:
    tier = load_tier(tier_path)
    if tier.get("training", {}).get("gradient_parity_check", True):
        import subprocess
        import sys

        rc = subprocess.call(
            [sys.executable, "-m", "infra.verify_gradient_parity",
             "--config", str(tier_path), "--ranks", "8"],
        )
        if rc != 0:
            raise SystemExit("Gradient parity gate FAILED — MaxText launch aborted.")

    overrides = maxtext_overrides(tier)
    argv = [
        "python", "-m", "MaxText.train",
        str(Path(__file__).resolve().parents[2] / "configs" / "maxtext_base.yml"),
        *overrides,
    ]
    env = base_env(
        {
            "JAX_PLATFORMS": "tpu",
            "LIBTPU_INIT_ARGS": "--xla_tpu_enable_data_parallel_all_reduce=true",
            "TF_CPP_MIN_LOG_LEVEL": "1",
        }
    )
    return LaunchPlan(argv=argv, env=env, backend="maxtext_tpu_v7")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tier", required=True)
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)
    plan = build_plan(args.tier)
    print(json.dumps({"backend": plan.backend, "command": plan.shell(),
                      "env_overrides": plan.env}, indent=2))
    return plan.run(dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
