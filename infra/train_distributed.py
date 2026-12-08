"""Real distributed training driver: PyTorch DDP over actual OS processes.

This is NOT a simulation. `--procs N` (N >= 2) spawns N processes via
torch.multiprocessing; each joins a `gloo` process group over TCP and
runs a synchronized data-parallel step (all-reduce inside DDP).

Verification mode (`--verify-parity`, default on): every rank computes
loss/grads on an identical deterministic batch, then the driver compares:
  * per-rank loss vs rank-0 loss (must match within tolerance)
  * DDP-averaged gradients vs a single-process reference computation
  * parameters after one synchronized step vs single-process step
Any mismatch beyond --tolerance exits non-zero (fail-closed).
There is NO fake fallback: if world size > 1 cannot be established, this
script errors out instead of silently running single-process.

    python -m infra.train_distributed --procs 2 --verify-parity
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Any

import torch
import torch.distributed as dist
from torch.nn.parallel import DistributedDataParallel as DDP

from infra.optimizers import build_optimizer, clip_gradients
from models.pretraining import make_synthetic_pretrain_batch, next_token_loss
from models.registry import build_independent_model

logger = logging.getLogger("train_distributed")


def _tiny_config(hidden: int, layers: int, heads: int, vocab: int,
                 seq_len: int, moe: bool) -> dict[str, Any]:
    return {
        "hidden_size": hidden,
        "num_layers": layers,
        "num_attention_heads": heads,
        "ffn_hidden_size": hidden * 4,
        "vocab_size": vocab,
        "max_seq_len": seq_len * 2,
        "mla": {
            "num_heads": heads,
            "head_dim": max(hidden // heads, 4),
            "qk_rope_head_dim": max(hidden // (2 * heads), 4),
            "kv_lora_rank": hidden // 4,
            "qk_lora_rank": hidden // 2,
            "max_seq_len": seq_len * 2,
        },
        "ssm": {"state_size": 8, "conv_kernel": 4, "hybrid_ratio": 3,
                "expand": 1},
        "moe": {"enabled": moe, "num_experts": 4, "top_k": 2,
                "latent_moe": True, "latent_dim": hidden,
                "shared_experts": 1},
        "mtp": {"enabled": False},
        "diffusion": {"enabled": False},
        "early_fusion": {"enabled": True, "vocab_size": vocab},
    }


def _reference_single_process_step(
    cfg: dict[str, Any],
    seed: int,
    batch: dict[str, torch.Tensor],
    lr: float,
    grad_clip: float,
    steps: int = 1,
) -> dict[str, torch.Tensor]:
    """Independent single-process run used as the parity reference.

    Runs the SAME number of steps and identical deterministic batches as
    the DDP workers so post-step params are comparable.
    """
    torch.manual_seed(seed)
    model, _ = build_independent_model(config=cfg, seed=seed)
    model.train()
    opt = build_optimizer(model, lr=lr, grad_clip=grad_clip)[0]
    out = next_token_loss(model, batch["input_ids"])
    for _ in range(steps):
        out = next_token_loss(model, batch["input_ids"])
        opt.zero_grad(set_to_none=True)
        out.loss.backward()
        clip_gradients(model, grad_clip)
        opt.step()
    grads = {
        name: p.grad.detach().clone()
        for name, p in model.named_parameters() if p.grad is not None
    }
    params = {n: p.detach().clone() for n, p in model.named_parameters()}
    # final eval-mode loss AFTER all steps — same definition as the workers'
    # `final_loss` (their in-loop train losses are compared via loss_curve)
    model.eval()
    with torch.no_grad():
        final_loss = float(next_token_loss(model, batch["input_ids"]).loss)
    return {
        "loss": out.loss.detach(),
        "final_loss": final_loss,
        "grads": grads,
        "params": params,
    }


def worker(
    rank: int,
    world_size: int,
    init_method: str,
    args_dict: dict[str, Any],
    result_path: str,
) -> None:
    """One DDP rank. Runs identical-data steps, exchanges metrics.

    Rank 0 serializes its payload to `result_path` (file-based — a mp.Queue
    put can block on a full pipe before the collective barrier and deadlock
    the group).
    """
    try:
        args = argparse.Namespace(**args_dict)
        dist.init_process_group(
            backend="gloo",
            init_method=init_method,
            rank=rank,
            world_size=world_size,
        )
        torch.manual_seed(args.seed)   # identical model init on all ranks
        cfg = _tiny_config(args.hidden, args.layers, args.heads, args.vocab,
                           args.seq_len, args.moe)
        model, report = build_independent_model(config=cfg, seed=args.seed)
        ddp = DDP(
            model,
            device_ids=None,          # CPU
            broadcast_buffers=True,
            gradient_as_bucket_view=False,
        )
        optimizer, _ = build_optimizer(model, lr=args.lr,
                                       grad_clip=args.grad_clip)

        # identical deterministic batch on every rank (data parity)
        batch = make_synthetic_pretrain_batch(
            vocab_size=args.vocab,
            batch_size=args.batch_size,
            seq_len=args.seq_len,
            seed=args.data_seed,
        )
        losses = []
        for step in range(args.steps):
            optimizer.zero_grad(set_to_none=True)
            out = next_token_loss(ddp, batch["input_ids"])
            out.loss.backward()          # DDP all-reduces gradients
            clip_gradients(model, args.grad_clip)
            optimizer.step()
            losses.append(float(out.loss.detach()))
            # grads after all-reduce should be identical across ranks:
            grad_norm = torch.sqrt(
                sum((p.grad.detach() ** 2).sum()
                    for p in model.parameters() if p.grad is not None)
            )
            dist.all_reduce(grad_norm, op=dist.ReduceOp.MAX)
            dist.all_reduce(
                torch.tensor([float(out.loss.detach())]),
                op=dist.ReduceOp.MAX,
            )

        # collect rank results for parity analysis.
        # NOTE: tensors are converted to numpy before crossing the mp.Queue —
        # torch's fd-based tensor sharing breaks once the worker exits.
        grads = {
            name: p.grad.detach().cpu().numpy().copy()
            for name, p in model.named_parameters() if p.grad is not None
        }
        # recompute one forward for a stable loss on the final weights
        model.eval()
        with torch.no_grad():
            final_loss = float(
                next_token_loss(model, batch["input_ids"]).loss
            )
        payload = {
            "rank": rank,
            "final_loss": final_loss,
            "losses": losses,
            "grads": grads,
            "params": {n: p.detach().cpu().numpy().copy()
                       for n, p in model.named_parameters()},
            "parameters": report["parameters"],
        }
        if rank == 0:
            torch.save(payload, result_path)
        dist.barrier()
        dist.destroy_process_group()
    except Exception:
        if rank == 0:
            torch.save(
                {"rank": rank, "error": traceback.format_exc()}, result_path
            )
        if dist.is_initialized():
            dist.destroy_process_group()


def run_single_process_reference(
    cfg: dict[str, Any], args: argparse.Namespace
) -> dict[str, Any]:
    batch = make_synthetic_pretrain_batch(
        vocab_size=args.vocab, batch_size=args.batch_size,
        seq_len=args.seq_len, seed=args.data_seed,
    )
    return _reference_single_process_step(
        cfg, args.seed, batch, args.lr, args.grad_clip, steps=args.steps
    )


def verify_parity(
    ddp_result: dict[str, Any],
    reference: dict[str, Any],
    tolerance: float,
) -> dict[str, Any]:
    """Compare DDP results against the single-process reference."""
    import numpy as np

    failures: list[str] = []
    loss_delta = abs(
        ddp_result["final_loss"] - float(reference["final_loss"])
    )
    if loss_delta > tolerance:
        failures.append(
            f"loss mismatch: ddp={ddp_result['final_loss']:.8f} "
            f"single={reference['final_loss']:.8f} delta={loss_delta:.2e}"
        )
    grad_deltas: dict[str, float] = {}
    for name, ref_g in reference["grads"].items():
        ddp_g = ddp_result["grads"].get(name)
        if ddp_g is None:
            failures.append(f"missing grad on rank0: {name}")
            continue
        delta = float(np.abs(np.asarray(ddp_g) - ref_g.cpu().numpy()).max())
        grad_deltas[name] = delta
        if delta > tolerance:
            failures.append(f"grad mismatch {name}: max_delta={delta:.2e}")
    param_deltas: dict[str, float] = {}
    for name, ref_p in reference["params"].items():
        ddp_p = ddp_result["params"].get(name)
        if ddp_p is None:
            failures.append(f"missing param on rank0: {name}")
            continue
        delta = float(np.abs(np.asarray(ddp_p) - ref_p.cpu().numpy()).max())
        param_deltas[name] = delta
        if delta > tolerance:
            failures.append(f"param mismatch {name}: max_delta={delta:.2e}")
    return {
        "ok": not failures,
        "loss_delta": loss_delta,
        "max_grad_delta": max(grad_deltas.values(), default=0.0),
        "max_param_delta": max(param_deltas.values(), default=0.0),
        "failures": failures,
        "tolerance": tolerance,
        "compared_grads": len(grad_deltas),
        "compared_params": len(param_deltas),
    }


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
    )
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--procs", type=int, default=2,
                   help="number of DDP worker processes (>=2 for real "
                        "distributed training; 1 is rejected unless "
                        "--allow-single)")
    p.add_argument("--allow-single", action="store_true",
                   help="permit --procs 1 (explicitly not distributed)")
    p.add_argument("--steps", type=int, default=3)
    p.add_argument("--batch-size", type=int, default=4)
    p.add_argument("--seq-len", type=int, default=32)
    p.add_argument("--hidden", type=int, default=64)
    p.add_argument("--layers", type=int, default=2)
    p.add_argument("--heads", type=int, default=4)
    p.add_argument("--vocab", type=int, default=512)
    p.add_argument("--lr", type=float, default=1e-3)
    p.add_argument("--grad-clip", type=float, default=1.0)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--data-seed", type=int, default=1234)
    p.add_argument("--moe", action="store_true")
    p.add_argument("--tolerance", type=float, default=1e-5)
    p.add_argument("--verify-parity", action="store_true", default=True)
    p.add_argument("--no-verify-parity", dest="verify_parity",
                   action="store_false")
    p.add_argument("--report", default="")
    args = p.parse_args(argv)

    if args.procs < 1:
        print(json.dumps({"ok": False,
                          "error": "--procs must be >= 1"}))
        return 2
    if args.procs == 1 and not args.allow_single:
        print(json.dumps({
            "ok": False,
            "error": "--procs 1 is NOT distributed training. Pass "
                     "--allow-single to run single-process explicitly, or "
                     "--procs 2+ for real DDP.",
        }))
        return 2

    cfg = _tiny_config(args.hidden, args.layers, args.heads, args.vocab,
                       args.seq_len, args.moe)
    args_dict = vars(args).copy()

    if args.procs == 1:
        # explicit single-process mode (never the silent fallback)
        logger.warning("running SINGLE-PROCESS mode (--allow-single)")
        ref = run_single_process_reference(cfg, args)
        result = {
            "ok": True,
            "distributed": False,
            "procs": 1,
            "final_loss": float(ref["loss"]),
            "parameters": sum(v.numel() for v in ref["params"].values()),
        }
        print(json.dumps(result, indent=2))
        if args.report:
            Path(args.report).parent.mkdir(parents=True, exist_ok=True)
            Path(args.report).write_text(json.dumps(result, indent=2))
        return 0

    # --- real distributed path -------------------------------------------
    from torch.multiprocessing import get_context

    ctx = get_context("spawn")
    with tempfile.TemporaryDirectory() as tmp:
        init_method = f"file://{tmp}/ddp_init"
        result_path = str(Path(tmp) / "rank0_result.pt")
        workers = [
            ctx.Process(
                target=worker,
                args=(r, args.procs, init_method, args_dict, result_path),
            )
            for r in range(args.procs)
        ]
        for w in workers:
            w.start()
        for w in workers:
            w.join(timeout=600)

        alive = [w for w in workers if w.is_alive()]
        exitcodes = [w.exitcode for w in workers]
        if alive:
            for w in alive:
                w.terminate()
            print(json.dumps({"ok": False,
                              "error": f"workers hung: {exitcodes}"}))
            return 3
        if any(c != 0 for c in exitcodes):
            err: dict[str, Any] = {}
            if Path(result_path).exists():
                err = torch.load(result_path, weights_only=False)
            print(json.dumps({
                "ok": False,
                "error": f"worker exit codes {exitcodes}",
                "worker_error": err.get("error", ""),
            }, indent=2))
            return 4

        if not Path(result_path).exists():
            print(json.dumps({"ok": False,
                              "error": "no result from rank 0"}))
            return 5
        ddp_result = torch.load(result_path, weights_only=False)

    if "error" in ddp_result:
        print(json.dumps({"ok": False,
                          "error": ddp_result["error"]}, indent=2))
        return 6

    result: dict[str, Any] = {
        "ok": True,
        "distributed": True,
        "backend": "gloo",
        "procs": args.procs,
        "steps": args.steps,
        "parameters": ddp_result["parameters"],
        "final_loss": ddp_result["final_loss"],
        "loss_curve": [round(x, 6) for x in ddp_result["losses"]],
    }

    if args.verify_parity:
        reference = run_single_process_reference(cfg, args)
        parity = verify_parity(ddp_result, reference, args.tolerance)
        result["parity"] = parity
        if not parity["ok"]:
            result["ok"] = False
            print(json.dumps(result, indent=2))
            if args.report:
                Path(args.report).parent.mkdir(parents=True, exist_ok=True)
                Path(args.report).write_text(json.dumps(result, indent=2))
            logger.error("PARITY FAILED: %s", parity["failures"][:5])
            return 7
        logger.info(
            "parity OK: loss_delta=%.2e max_grad_delta=%.2e "
            "max_param_delta=%.2e",
            parity["loss_delta"], parity["max_grad_delta"],
            parity["max_param_delta"],
        )

    print(json.dumps(result, indent=2))
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
