"""Hybrid block stack: 7:1 interleave of linear-time Mamba-2 / DeltaAttention
layers with global Gated-MLA layers, plus MoE FFNs, MTP heads, and tri-mode
diffusion support. Assembles the full backbone.
"""

from __future__ import annotations

from typing import Any

import torch
import torch.nn as nn
import torch.nn.functional as F

from models.config import ModelConfig
from models.layers.mamba2 import Mamba2
from models.layers.mla import GatedMLA
from models.layers.latent_moe import build_mlp


class HybridLayer(nn.Module):
    """One backbone layer: mixer (SSM | MLA) + MoE FFN with pre-norms."""

    def __init__(self, layer_idx: int, cfg: ModelConfig):
        super().__init__()
        self.kind = cfg.layer_kind(layer_idx)
        h = cfg.hidden_size
        if self.kind == "attention":
            self.mixer = GatedMLA(cfg.mla, num_heads=cfg.mla.num_heads)
        else:
            self.mixer = Mamba2(h, cfg.ssm)
        self.ffn = build_mlp(h, cfg.ffn_hidden_size, cfg.moe)
        self.norm2 = nn.RMSNorm(h)

    def forward(
        self,
        x: torch.Tensor,
        positions: torch.Tensor | None = None,
        kv_cache: tuple[torch.Tensor, torch.Tensor] | None = None,
        return_cache: bool = False,
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor | None]:
        if self.kind == "attention":
            x, cache = self.mixer(x, positions=positions, kv_cache=kv_cache,
                                  return_cache=return_cache)
        else:
            x = self.mixer(x)
            cache = None
        flat = self.norm2(x).reshape(-1, x.shape[-1])
        ffn_result = self.ffn(flat)
        if isinstance(ffn_result, tuple):
            ffn_out, aux = ffn_result          # MoELayer -> (out, aux_loss)
        else:
            ffn_out, aux = ffn_result, x.new_zeros(())   # dense Expert
        x = x + ffn_out.view_as(x)
        return x, aux, cache


class DiffusionHead(nn.Module):
    """Tri-mode decoding head.

    * autoregressive: standard next-token logits
    * discrete_diffusion: per-position denoising logits trained with a
      masked-token objective (input positions are randomly remasked)
    * self_speculative: a light-weight draft layer predicting n future tokens
      (used by self-speculative decoding at serve time)
    """

    def __init__(self, cfg: ModelConfig):
        super().__init__()
        self.cfg = cfg.diffusion
        h = cfg.hidden_size
        self.embed = nn.Embedding(cfg.vocab_size, h)
        self.ar_head = nn.Linear(h, cfg.vocab_size, bias=False)
        self.draft_heads = nn.ModuleList(
            nn.Linear(h, cfg.vocab_size, bias=False) for _ in range(4)
        )
        self.mask_token = nn.Parameter(torch.zeros(h))

    def ar_logits(self, hidden: torch.Tensor) -> torch.Tensor:
        return self.ar_head(hidden)

    def draft_logits(self, hidden: torch.Tensor, k: int) -> torch.Tensor:
        """Predict tokens at offsets 1..k (self-speculative drafting)."""
        return torch.stack(
            [head(hidden) for head in self.draft_heads[:k]], dim=1
        )  # (B, k, V)

    def diffuse_forward(
        self, hidden: torch.Tensor, targets: torch.Tensor, mask_rate: float = 0.15
    ) -> torch.Tensor:
        """Masked-token denoising loss (discrete diffusion training mode)."""
        b, t, h = hidden.shape
        noise = torch.rand(b, t, device=hidden.device)
        masked = noise < mask_rate
        hidden = hidden.clone()
        hidden[masked] = self.mask_token.to(hidden.dtype)
        logits = self.ar_head(hidden)
        return F.cross_entropy(
            logits.reshape(-1, logits.shape[-1]), targets.reshape(-1), ignore_index=-100
        )


class MultiTokenPrediction(nn.Module):
    """MTP: k extra heads predict tokens t+1..t+k from the same hidden state."""

    def __init__(self, cfg: ModelConfig):
        super().__init__()
        self.heads = nn.ModuleList(
            nn.Linear(cfg.hidden_size, cfg.vocab_size, bias=False)
            for _ in range(cfg.mtp.num_heads)
        )

    def forward(self, hidden: torch.Tensor, targets: torch.Tensor) -> torch.Tensor:
        """targets: (B, T, k) token ids at offsets 1..k. Returns summed CE loss."""
        loss = hidden.new_zeros(())
        for k, head in enumerate(self.heads):
            pred = head(hidden)  # (B, T, V)
            loss = loss + F.cross_entropy(
                pred.reshape(-1, pred.shape[-1]),
                targets[:, :, k].reshape(-1),
                ignore_index=-100,
            )
        return loss / len(self.heads)


class EarlyFusionEmbedding(nn.Module):
    """Chameleon-style unified vocabulary: one embedding table serves text,
    image patches, audio codes, and action bins via disjoint id ranges."""

    def __init__(self, cfg: ModelConfig):
        super().__init__()
        ef = cfg.early_fusion
        self.table = nn.Embedding(ef.vocab_size, cfg.hidden_size)
        # Disjoint ranges within the unified vocabulary
        self.text_range = (0, min(cfg.vocab_size, ef.vocab_size // 2))
        span = (ef.vocab_size - self.text_range[1]) // max(len(ef.modalities) - 1, 1)
        self.modality_ranges: dict[str, tuple[int, int]] = {"text": self.text_range}
        for i, mod in enumerate(ef.modalities[1:], start=1):
            start = self.text_range[1] + (i - 1) * span
            self.modality_ranges[mod] = (start, start + span)

    def encode_modality_ids(self, modality: str, local_ids: torch.Tensor) -> torch.Tensor:
        start, end = self.modality_ranges[modality]
        span = end - start
        return start + (local_ids % span)

    def forward(self, token_ids: torch.Tensor) -> torch.Tensor:
        return self.table(token_ids)


class Backbone(nn.Module):
    """Full hybrid transformer/SSM backbone with optional MTP + diffusion."""

    def __init__(self, cfg: ModelConfig):
        super().__init__()
        self.cfg = cfg
        self.embed = EarlyFusionEmbedding(cfg)
        self.layers = nn.ModuleList(
            HybridLayer(i, cfg) for i in range(cfg.num_layers)
        )
        self.final_norm = nn.RMSNorm(cfg.hidden_size)
        self.lm_head = nn.Linear(cfg.hidden_size, cfg.vocab_size, bias=False)
        # Weight tying
        self.lm_head.weight = self.embed.table.weight
        self.mtp = MultiTokenPrediction(cfg) if cfg.mtp.enabled else None
        self.diffusion = DiffusionHead(cfg) if cfg.diffusion.enabled else None

    def forward(
        self,
        input_ids: torch.Tensor,
        positions: torch.Tensor | None = None,
        kv_caches: list[tuple[torch.Tensor, torch.Tensor] | None] | None = None,
        mtp_targets: torch.Tensor | None = None,
        return_caches: bool = False,
    ) -> dict[str, Any]:
        x = self.embed(input_ids)
        aux_total = x.new_zeros(())
        new_caches: list[Any] = []
        for i, layer in enumerate(self.layers):
            cache = kv_caches[i] if kv_caches is not None else None
            x, aux, new_cache = layer(
                x, positions=positions, kv_cache=cache, return_cache=return_caches
            )
            aux_total = aux_total + aux
            if return_caches:
                new_caches.append(new_cache)
        x = self.final_norm(x)
        logits = self.lm_head(x)
        out: dict[str, Any] = {"logits": logits, "aux_loss": aux_total, "hidden": x}
        if return_caches:
            out["kv_caches"] = new_caches
        if self.mtp is not None and mtp_targets is not None:
            out["mtp_loss"] = self.mtp(x, mtp_targets)
        return out

    @torch.no_grad()
    def draft(self, input_ids: torch.Tensor, k: int) -> torch.Tensor:
        """Self-speculative drafting: (B, k, V) logits for offsets 1..k."""
        assert self.diffusion is not None, "diffusion head required for drafting"
        out = self.forward(input_ids)
        return self.diffusion.draft_logits(out["hidden"], k)


def build_backbone(raw_cfg: dict[str, Any] | ModelConfig) -> Backbone:
    from models.config import build_model_config

    cfg = raw_cfg if isinstance(raw_cfg, ModelConfig) else build_model_config(raw_cfg)
    return Backbone(cfg)
