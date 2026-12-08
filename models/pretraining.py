"""Pretraining objectives: next-token prediction, MTP, optional discrete
diffusion denoising — pure functions over a FoundationModel so training
loops (single-node or distributed) share one loss contract.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import torch

from models.model import FoundationModel


@dataclass
class PretrainOutput:
    loss: torch.Tensor
    metrics: dict[str, float] = field(default_factory=dict)
    logits: torch.Tensor | None = None


def shift_batch(
    input_ids: torch.Tensor,
    attention_mask: torch.Tensor | None = None,
) -> tuple[torch.Tensor, torch.Tensor]:
    """Build (inputs, labels) for next-token prediction.

    inputs  = ids[:, :-1]
    labels  = ids[:, 1:] with padding positions -> -100
    """
    inputs = input_ids[:, :-1]
    labels = input_ids[:, 1:].clone()
    if attention_mask is not None:
        labels[attention_mask[:, 1:] == 0] = -100
    return inputs, labels


def next_token_loss(
    model: FoundationModel,
    input_ids: torch.Tensor,
    attention_mask: torch.Tensor | None = None,
    mtp_targets: torch.Tensor | None = None,
) -> PretrainOutput:
    """Standard autoregressive pretraining step (token-level CE)."""
    inputs, labels = shift_batch(input_ids, attention_mask)
    out = model(inputs, labels=labels, attention_mask=attention_mask,
                mtp_targets=mtp_targets)
    loss = out["loss"]
    metrics = dict(out.get("metrics", {}))
    metrics["aux_loss"] = float(out["aux_loss"].detach())
    if "mtp_loss" in out:
        metrics["mtp_loss"] = float(out["mtp_loss"].detach())
    return PretrainOutput(loss=loss, metrics=metrics, logits=out["logits"])


def discrete_diffusion_loss(
    model: FoundationModel,
    input_ids: torch.Tensor,
    mask_rate: float = 0.15,
    attention_mask: torch.Tensor | None = None,
) -> PretrainOutput:
    """Masked-token denoising objective (research head; tri-mode support).

    Randomly masks positions, then predicts the original tokens at masked
    positions — the discrete-diffusion training mode.
    """
    inputs = input_ids.clone()
    labels = input_ids.clone()
    mask = torch.rand(input_ids.shape, device=input_ids.device) < mask_rate
    mask_token_id = 0  # reserved low id used as [MASK] stand-in for BPE unk
    inputs[mask] = mask_token_id
    labels[~mask] = -100
    if attention_mask is not None:
        labels[attention_mask == 0] = -100
    out = model(inputs, labels=labels, attention_mask=attention_mask)
    metrics = dict(out.get("metrics", {}))
    metrics["objective"] = "discrete_diffusion"
    return PretrainOutput(loss=out["loss"], metrics=metrics,
                          logits=out["logits"])


def compute_validation_loss(
    model: FoundationModel,
    batches: list[dict[str, torch.Tensor]],
) -> dict[str, float]:
    """Aggregate validation loss + perplexity over token counts."""
    model.eval()
    total_loss = 0.0
    total_tokens = 0.0
    with torch.no_grad():
        for batch in batches:
            out = next_token_loss(
                model,
                batch["input_ids"],
                batch.get("attention_mask"),
            )
            tokens = out.metrics.get("tokens", 0.0)
            total_loss += out.metrics.get("loss", 0.0) * tokens
            total_tokens += tokens
    model.train()
    mean_loss = total_loss / max(total_tokens, 1.0)
    import math

    return {
        "val_loss": mean_loss,
        "val_perplexity": math.exp(min(mean_loss, 20.0)),
        "val_tokens": total_tokens,
    }


def make_synthetic_pretrain_batch(
    vocab_size: int,
    batch_size: int = 4,
    seq_len: int = 64,
    seed: int = 0,
    device: str | torch.device = "cpu",
) -> dict[str, torch.Tensor]:
    """Deterministic synthetic token batch for tiny local experiments.

    Corpus structure: repeated patterns + arithmetic sequences so a tiny
    model can genuinely reduce loss (learnable signal, not pure noise).
    """
    g = torch.Generator().manual_seed(seed)
    # Learnable structure that GENERALIZES (not memorizable noise):
    # every 8-token block is [a, a, a+1, a+1, a+2, a+2, a+3, a+3] (mod vocab).
    # Next-token rule (7/8 of positions): even position → copy input,
    # odd position → input + 1 (mod vocab); block boundaries are the only
    # unpredictable transitions. A tiny model can learn this rule.
    base = torch.randint(0, vocab_size, (batch_size, seq_len), generator=g)
    pattern_len = 8
    for b in range(batch_size):
        for s in range(0, seq_len, pattern_len):
            a = int(torch.randint(0, vocab_size, (1,), generator=g))
            for i in range(min(pattern_len, seq_len - s)):
                base[b, s + i] = (a + i // 2) % vocab_size
    ids = base.to(device)
    mask = torch.ones_like(ids)
    return {"input_ids": ids, "attention_mask": mask}
