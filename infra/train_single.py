"""Single-node training driver (tiny CPU experiment + real training loop).

Executes the complete lifecycle with an independently-initialized model:
    init → data → forward → loss → backward → update → checkpoint →
    reload (hash-verified) → inference (loss parity with pre-save model)

This is the canonical `MODE A` entry point:

    python -m infra.train_single --steps 40 --out .frontier_ckpt/tiny_cpu

Exit code 0 only if every stage succeeds, including checkpoint-verification
and the reload-parity check (fail-closed).
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import sys
import time
from pathlib import Path
from typing import Any

import torch

from infra.checkpoint_manager import TrainingCheckpointController
from infra.optimizers import build_optimizer, clip_gradients
from infra.schedulers import build_scheduler
from models.pretraining import (
    compute_validation_loss,
    make_synthetic_pretrain_batch,
    next_token_loss,
)
from models.registry import build_independent_model

logger = logging.getLogger("train_single")


def build_tiny_config(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "hidden_size": args.hidden,
        "num_layers": args.layers,
        "num_attention_heads": args.heads,
        "ffn_hidden_size": args.hidden * 4,
        "vocab_size": args.vocab,
        "max_seq_len": args.seq_len * 2,
        "mla": {
            "num_heads": args.heads,
            "head_dim": max(args.hidden // args.heads, 4),
            "qk_rope_head_dim": max(args.hidden // (2 * args.heads), 4),
            "kv_lora_rank": args.hidden // 4,
            "qk_lora_rank": args.hidden // 2,
            "max_seq_len": args.seq_len * 2,
        },
        "ssm": {
            "state_size": 8,
            "conv_kernel": 4,
            "hybrid_ratio": 3,
            "expand": 1,
        },
        "moe": {
            "enabled": args.moe,
            "num_experts": 4,
            "top_k": 2,
            "latent_moe": True,
            "latent_dim": args.hidden,
            "shared_experts": 1,
        },
        "mtp": {"enabled": False},
        "diffusion": {"enabled": False},
        "early_fusion": {"enabled": True, "vocab_size": args.vocab},
    }


def train(args: argparse.Namespace) -> dict[str, Any]:
    torch.manual_seed(args.seed)
    t0 = time.time()

    # --- 1. independent model (MODE A: random init, no pretrained) --------
    cfg = build_tiny_config(args)
    model, report = build_independent_model(config=cfg, seed=args.seed)
    if report["pretrained"]:
        raise RuntimeError("independent build returned pretrained=True")
    model.train()
    logger.info("MODE A model: %s params, config_hash=%s",
                f"{report['parameters']:,}", report["config_hash"])

    # --- 2. optimizer + scheduler ----------------------------------------
    optimizer, opt_meta = build_optimizer(
        model, lr=args.lr, weight_decay=args.weight_decay,
        grad_clip=args.grad_clip,
    )
    total_steps = args.steps
    scheduler = build_scheduler(
        args.scheduler, peak_lr=args.lr,
        warmup_steps=max(args.warmup_steps, 1),
        total_steps=total_steps,
    )

    # --- 3. data (deterministic learnable synthetic stream) ---------------
    # Small cycling pool of batches: the model must learn the pattern well
    # enough to generalize within the run (fresh-unseen batches are used for
    # held-out evaluation below).
    def get_batch(step: int) -> dict[str, torch.Tensor]:
        return make_synthetic_pretrain_batch(
            vocab_size=args.vocab,
            batch_size=args.batch_size,
            seq_len=args.seq_len,
            seed=args.data_seed + (step % max(args.data_pool, 1)),
        )

    # --- 4. training loop -------------------------------------------------
    history: list[dict[str, float]] = []
    losses: list[float] = []
    for step in range(total_steps):
        batch = get_batch(step)
        lr = scheduler(optimizer, step)
        out = next_token_loss(model, batch["input_ids"],
                              batch.get("attention_mask"))
        loss = out.loss
        if not torch.isfinite(loss):
            raise RuntimeError(f"non-finite loss at step {step}: {loss}")
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        grad_norm = clip_gradients(model, args.grad_clip)
        optimizer.step()
        losses.append(float(loss.detach()))
        if step % max(args.log_every, 1) == 0 or step == total_steps - 1:
            rec = {
                "step": step,
                "loss": round(float(loss.detach()), 5),
                "lr": round(lr, 8),
                "grad_norm": round(grad_norm, 4),
                "tokens": out.metrics.get("tokens", 0.0),
            }
            history.append(rec)
            logger.info("step %4d  loss %.4f  lr %.2e  gn %.3f",
                        step, rec["loss"], lr, grad_norm)

    # --- 5. validation (UNSEEN batches — never in the training pool) ------
    val_batches = [
        make_synthetic_pretrain_batch(
            vocab_size=args.vocab,
            batch_size=args.batch_size,
            seq_len=args.seq_len,
            seed=900_000 + i,
        )
        for i in range(4)
    ]
    val = compute_validation_loss(model, val_batches)

    # --- 6. checkpoint (save → verify) ------------------------------------
    ckpt_dir = Path(args.out)
    controller = TrainingCheckpointController(
        ckpt_dir, save_every=max(args.steps, 1), keep_last=2
    )
    saved = controller.maybe_save(
        model, step=total_steps - 1, optimizer=optimizer,
        scheduler=scheduler, config=cfg, seed=args.seed,
        extra={"val": val, "history": history},
        force=True,
    )
    if not saved:
        raise RuntimeError("checkpoint was not saved")
    verify = controller.verify_latest()
    if not verify["ok"]:
        raise RuntimeError(f"checkpoint verification failed: {verify}")

    # --- 7. reload into a FRESH model and prove parity --------------------
    model2, _ = build_independent_model(config=cfg, seed=args.seed + 999)
    model2.train()
    trainer_state = controller.resume(model2, optimizer=None,
                                      restore_rng=False)
    model2.eval()
    model.eval()
    with torch.no_grad():
        probe = get_batch(0)          # fixed probe batch
        loss_a = float(next_token_loss(model, probe["input_ids"]).loss)
        loss_b = float(next_token_loss(model2, probe["input_ids"]).loss)
    if not math.isclose(loss_a, loss_b, rel_tol=0, abs_tol=1e-6):
        raise RuntimeError(
            f"reload parity failure: pre-save loss {loss_a:.8f} != "
            f"reloaded loss {loss_b:.8f}"
        )
    if trainer_state.get("step") != total_steps - 1:
        raise RuntimeError(
            f"trainer state step mismatch: {trainer_state.get('step')} != "
            f"{total_steps - 1}"
        )

    # --- 8. inference with the reloaded model -----------------------------
    model2.eval()
    prompt = torch.randint(0, args.vocab, (1, 8))
    sample = model2.generate(prompt, max_new_tokens=args.gen_tokens,
                             temperature=0.8, top_k=20)

    result = {
        "ok": True,
        "mode": "independent",
        "pretrained": report["pretrained"],
        "parameters": report["parameters"],
        "config_hash": report["config_hash"],
        "steps": total_steps,
        "train_loss_first": losses[0],
        "train_loss_last": losses[-1],
        "loss_decreased": losses[-1] < losses[0],
        "val": val,
        "checkpoint": {
            "dir": str(ckpt_dir),
            "weights_sha256": verify["weights_sha256"],
            "verified": verify["ok"],
            "step": trainer_state["step"],
        },
        "reload_parity": {"pre_save_loss": loss_a, "reloaded_loss": loss_b},
        "inference": {
            "prompt_shape": list(prompt.shape),
            "sample_shape": list(sample.shape),
            "sample_ids_head": sample[0, :12].tolist(),
        },
        "optimizer": opt_meta,
        "wall_seconds": round(time.time() - t0, 2),
    }
    return result


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
    )
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--steps", type=int, default=200)
    p.add_argument("--batch-size", type=int, default=4)
    p.add_argument("--seq-len", type=int, default=64)
    p.add_argument("--hidden", type=int, default=64)
    p.add_argument("--layers", type=int, default=2)
    p.add_argument("--heads", type=int, default=4)
    p.add_argument("--vocab", type=int, default=512)
    p.add_argument("--lr", type=float, default=1e-3)
    p.add_argument("--weight-decay", type=float, default=0.1)
    p.add_argument("--grad-clip", type=float, default=1.0)
    p.add_argument("--warmup-steps", type=int, default=10)
    p.add_argument("--data-pool", type=int, default=8,
                   help="number of distinct batches cycled during training")
    p.add_argument("--scheduler", default="warmup_cosine",
                   choices=["warmup_cosine", "constant"])
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--data-seed", type=int, default=1234)
    p.add_argument("--moe", action="store_true")
    p.add_argument("--gen-tokens", type=int, default=16)
    p.add_argument("--log-every", type=int, default=10)
    p.add_argument("--out", default=".frontier_ckpt/tiny_cpu")
    p.add_argument("--report", default="", help="write metrics JSON here")
    args = p.parse_args(argv)

    try:
        result = train(args)
    except Exception as exc:  # fail-closed: any error → non-zero exit
        logger.exception("training run FAILED")
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1

    blob = json.dumps(result, indent=2)
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(blob, encoding="utf-8")
    print(blob)
    return 0


if __name__ == "__main__":
    sys.exit(main())
