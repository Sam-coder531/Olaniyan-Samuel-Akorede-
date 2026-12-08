"""Stage-1 SFT trainer (HF TRL SFTTrainer path).

Complete runnable training loop: loads the tier config, builds the mixture
dataset, applies chat formatting, and trains with gradient accumulation +
packing. On nodes without transformers/trl it validates the data pipeline
only (so CI still exercises the full code path).
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Any

from post_training.sft.data import (
    load_jsonl,
    stream_mixture,
    validate_example,
    write_jsonl,
)

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("sft")


def prepare_dataset(tier: dict[str, Any], out_path: Path) -> dict[str, Any]:
    sft_cfg = tier.get("post_training", {}).get("sft", {})
    sources = sft_cfg.get("datasets", ["openr1_math_46k"])
    max_seq = int(sft_cfg.get("seq_len", 8192))
    out_path.parent.mkdir(parents=True, exist_ok=True)

    valid = 0
    invalid = 0
    by_source: dict[str, int] = {}
    tmp_path = out_path.with_suffix(".building.jsonl")
    with open(tmp_path, "w", encoding="utf-8") as fh:
        for ex in stream_mixture(sources):
            ok, reason = validate_example(ex, max_tokens=max_seq)
            if not ok:
                invalid += 1
                continue
            fh.write(
                json.dumps({"messages": ex.messages, "source": ex.source,
                            "tags": ex.tags}, ensure_ascii=False)
                + "\n"
            )
            valid += 1
            by_source[ex.source] = by_source.get(ex.source, 0) + 1
    tmp_path.rename(out_path)
    report = {
        "output": str(out_path),
        "valid": valid,
        "invalid": invalid,
        "by_source": by_source,
        "max_seq_len": max_seq,
    }
    logger.info("SFT dataset ready: %s", json.dumps(report))
    return report


def train(tier: dict[str, Any], data_path: Path) -> dict[str, Any]:
    sft_cfg = tier.get("post_training", {}).get("sft", {})
    foundation = tier.get("foundation", {})
    lora_cfg = tier.get("training", {}).get("lora", {})
    try:
        import torch
        from datasets import load_dataset
        from peft import LoraConfig
        from transformers import (
            AutoModelForCausalLM,
            AutoTokenizer,
            TrainingArguments,
        )
        from trl import SFTConfig, SFTTrainer
    except ImportError as exc:
        return {
            "ran": False,
            "reason": f"ML training stack not installed ({exc}) — data-only validation",
            "data_path": str(data_path),
        }

    model_id = foundation.get("checkpoint", "Qwen/Qwen3.6-27B")
    tokenizer = AutoTokenizer.from_pretrained(model_id, use_fast=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    model = AutoModelForCausalLM.from_pretrained(
        model_id,
        torch_dtype=getattr(torch, foundation.get("dtype", "bfloat16"), torch.bfloat16),
        attn_implementation="flash_attention_2",
    )
    lora = LoraConfig(
        r=int(lora_cfg.get("r", 32)),
        lora_alpha=int(lora_cfg.get("alpha", 64)),
        lora_dropout=float(lora_cfg.get("dropout", 0.05)),
        target_modules=lora_cfg.get(
            "target_modules", ["q_proj", "k_proj", "v_proj", "o_proj"]
        ),
        bias="none",
        task_type="CAUSAL_LM",
    )
    ds = load_dataset("json", data_files=str(data_path), split="train")

    def fmt(example: dict[str, Any]) -> dict[str, str]:
        msgs = example["messages"]
        if tokenizer.chat_template:
            text = tokenizer.apply_chat_template(
                msgs, tokenize=False, add_generation_prompt=False
            )
        else:
            text = "\n".join(f"{m['role'].upper()}: {m['content']}" for m in msgs)
        return {"text": text}

    ds = ds.map(fmt, remove_columns=ds.column_names)

    args = SFTConfig(
        output_dir=str(sft_cfg.get("output_dir", "/checkpoints/sft")),
        per_device_train_batch_size=int(sft_cfg.get("micro_batch_size", 1)),
        gradient_accumulation_steps=int(sft_cfg.get("grad_accum_steps", 16)),
        learning_rate=float(sft_cfg.get("lr", 2.0e-5)),
        warmup_ratio=float(sft_cfg.get("warmup_ratio", 0.03)),
        num_train_epochs=int(sft_cfg.get("epochs", 2)),
        max_length=int(sft_cfg.get("seq_len", 8192)),
        packing=bool(sft_cfg.get("packing", True)),
        bf16=True,
        logging_steps=5,
        save_steps=200,
        report_to="none",
        seed=20261208,
    )
    trainer = SFTTrainer(
        model=model,
        args=args,
        train_dataset=ds,
        peft_config=lora,
        processing_class=tokenizer,
    )
    result = trainer.train()
    final_dir = Path(args.output_dir) / "final"
    trainer.save_model(str(final_dir))
    tokenizer.save_pretrained(str(final_dir))
    return {"ran": True, "metrics": dict(result.metrics), "saved_to": str(final_dir)}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tier", required=True)
    p.add_argument("--data-out", default=None)
    p.add_argument("--prepare-only", action="store_true")
    args = p.parse_args(argv)

    import yaml

    with open(args.tier, "r", encoding="utf-8") as fh:
        tier = yaml.safe_load(fh)

    data_out = Path(
        args.data_out
        or tier.get("post_training", {}).get("sft", {}).get(
            "dataset", "post_training/sft/data/sft_mixture.jsonl"
        )
    )
    report = prepare_dataset(tier, data_out)
    if args.prepare_only:
        print(json.dumps(report, indent=2))
        return 0
    train_report = train(tier, data_out)
    print(json.dumps({"data": report, "train": train_report}, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
