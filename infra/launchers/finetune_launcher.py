"""Single/few-node fine-tuning launcher: Axolotl, Unsloth, or HF TRL.

Selects the backend from the tier YAML (`training.finetune_backend`) and
emits either an `axolotl` CLI invocation, an Unsloth training script, or a
`trl SFTTrainer` command. QLoRA/LoRA configs are generated from the tier's
`training.lora` + `training.sft` blocks.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from infra.launchers.base import LaunchPlan, base_env, load_tier, torchrun_argv


def render_axolotl_config(tier: dict[str, Any]) -> str:
    training = tier["training"]
    foundation = tier["foundation"]
    sft = training.get("sft", {})
    lora = training.get("lora", {})
    quant = training.get("quantization", {})
    model = foundation.get("model", {})
    lines = [
        f"base_model: {foundation.get('checkpoint', 'Qwen/Qwen3.6-27B')}",
        f"tokenizer_type: AutoTokenizer",
        f"trust_remote_code: {str(bool(foundation.get('trust_remote_code', False))).lower()}",
        f"dtype: {foundation.get('dtype', 'bfloat16')}",
        f"flash_attention: true",
        f"sequence_parallel: true",
        f"load_in_4bit: {str(bool(quant.get('load_in_4bit', False))).lower()}",
        f"bnb_4bit_quant_type: {quant.get('quant_type', 'nf4')}",
        f"adapter: lora",
        f"lora_r: {lora.get('r', 32)}",
        f"lora_alpha: {lora.get('alpha', 64)}",
        f"lora_dropout: {lora.get('dropout', 0.05)}",
        f"lora_target_linear: true",
        f"lora_target_modules: [{', '.join(lora.get('target_modules', ['q_proj', 'v_proj']))}]",
        f"sequence_len: {sft.get('max_seq_len', 8192)}",
        f"sample_packing: {str(bool(sft.get('packing', True))).lower()}",
        f"micro_batch_size: {sft.get('micro_batch_size', 1)}",
        f"gradient_accumulation_steps: {sft.get('grad_accum_steps', 16)}",
        f"learning_rate: {sft.get('learning_rate', 2.0e-5)}",
        f"warmup_ratio: {sft.get('warmup_ratio', 0.03)}",
        f"epochs: {sft.get('epochs', 2)}",
        f"optimizer: adamw_bnb_8bit" if quant.get("load_in_4bit") else "optimizer: adamw_torch",
        f"bf16: true",
        f"tf32: true",
        f"gradient_checkpointing: true",
        f"logging_steps: 5",
        f"save_strategy: steps",
        f"save_steps: 200",
        f"eval_steps: 100",
        f"output_dir: {sft.get('output_dir', '/checkpoints/sft')}",
        f"dataset_provided: false",
        f"datasets:",
        f"  - path: {sft.get('dataset', 'post_training/sft/data/tier1_sft_mixture.jsonl')}",
        f"    ds_type: json",
        f"    name: sft_mixture",
        f"max_tokens: {sft.get('max_seq_len', 8192)}",
        f"chat_template: qwen_3",
        # multimodal early fusion hooks (Gemma-4 / Qwen-VL style checkpoints)
        f"vision_tower: {model.get('vision_tower', 'null')}",
    ]
    return "\n".join(lines) + "\n"


def render_unsloth_script(tier: dict[str, Any]) -> str:
    training = tier["training"]
    foundation = tier["foundation"]
    sft = training.get("sft", {})
    lora = training.get("lora", {})
    return f'''#!/usr/bin/env python3
"""Unsloth QLoRA/LoRA SFT — generated from {tier.get('name', 'tier')}."""
from unsloth import FastLanguageModel
from trl import SFTTrainer
from transformers import TrainingArguments
import json

model, tokenizer = FastLanguageModel.from_pretrained(
    model_name="{foundation.get('checkpoint', 'Qwen/Qwen3.6-27B')}",
    max_seq_length={sft.get('max_seq_len', 8192)},
    dtype={foundation.get('dtype', 'bfloat16')},
    load_in_4bit={bool(training.get('quantization', {{}}).get('load_in_4bit', False))},
)
model = FastLanguageModel.get_peft_model(
    model,
    r={lora.get('r', 32)},
    lora_alpha={lora.get('alpha', 64)},
    lora_dropout={lora.get('dropout', 0.05)},
    target_modules={json.dumps(lora.get('target_modules', ['q_proj', 'k_proj', 'v_proj', 'o_proj']))},
    bias='none',
    use_gradient_checkpointing='unsloth',
    random_state=20261208,
)

def load_dataset():
    import datasets
    return datasets.load_dataset('json', data_files='{sft.get('dataset', 'post_training/sft/data/tier1_sft_mixture.jsonl')}', split='train')

trainer = SFTTrainer(
    model=model,
    train_dataset=load_dataset(),
    dataset_text_field='text',
    max_seq_length={sft.get('max_seq_len', 8192)},
    packing={bool(sft.get('packing', True))},
    args=TrainingArguments(
        per_device_train_batch_size={sft.get('micro_batch_size', 1)},
        gradient_accumulation_steps={sft.get('grad_accum_steps', 16)},
        learning_rate={sft.get('learning_rate', 2.0e-5)},
        warmup_ratio={sft.get('warmup_ratio', 0.03)},
        num_train_epochs={sft.get('epochs', 2)},
        bf16=True,
        logging_steps=5,
        output_dir='{sft.get('output_dir', '/checkpoints/sft')}',
        optim='adamw_8bit',
        seed=20261208,
    ),
)
stats = trainer.train()
print(stats)
model.save_pretrained('{sft.get('output_dir', '/checkpoints/sft')}/final')
tokenizer.save_pretrained('{sft.get('output_dir', '/checkpoints/sft')}/final')
'''


def build_plan(
    tier_path: str | Path,
    backend: str | None = None,
    nproc_per_node: int = 8,
    master_port: int = 29502,
) -> LaunchPlan:
    tier = load_tier(tier_path)
    training = tier["training"]
    backend = backend or training.get("finetune_backend", "axolotl")
    sft = training.get("sft", {})

    if backend == "axolotl":
        cfg_path = Path(sft.get("axolotl_config", "/tmp/axolotl_tier.yaml"))
        cfg_path.write_text(render_axolotl_config(tier), encoding="utf-8")
        argv = torchrun_argv(
            script="-m axolotl.cli",
            nnodes=1,
            nproc_per_node=nproc_per_node,
            master_port=master_port,
            extra=["fine_tune", str(cfg_path)],
            module=True,
        )
        # axolotl entrypoint: `axolotl cli <cfg>`; normalize argv
        argv = ["axolotl", "cli", "fine_tune", str(cfg_path)]
    elif backend == "unsloth":
        script_path = Path("/tmp/unsloth_sft.py")
        script_path.write_text(render_unsloth_script(tier), encoding="utf-8")
        argv = ["torchrun", "--nproc_per_node", "1", str(script_path)]
    elif backend == "trl":
        argv = torchrun_argv(
            script="-m post_training.sft.train_sft",
            nnodes=1,
            nproc_per_node=nproc_per_node,
            master_port=master_port,
            extra=["--tier", str(tier_path)],
            module=True,
        )
    else:
        raise ValueError(f"Unknown finetune backend {backend!r}")
    return LaunchPlan(argv=argv, env=base_env(), backend=f"finetune:{backend}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tier", required=True)
    p.add_argument("--backend", default=None, choices=["axolotl", "unsloth", "trl"])
    p.add_argument("--nproc-per-node", type=int, default=8)
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)
    plan = build_plan(args.tier, args.backend, args.nproc_per_node)
    print(json.dumps({"backend": plan.backend, "command": plan.shell()}, indent=2))
    return plan.run(dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
