"""Multi-Head Latent Attention (MLA).

Low-rank KV-cache compression: keys/values are produced through a shared
latent bottleneck (kv_lora_rank) instead of per-head full caches. At decode
time only the latent cache (512 dims bf16 = 1KB/token) plus a small decoupled
rope key is stored, giving ~4-8x cache reduction vs MHA at 262k-1M contexts.

Reference formulation (DeepSeek-V2/V3 style):
    c_KV = W_DKV x                     (down-projection to latent)
    k = W_UK c_KV,  v = W_UV c_KV      (up-projections per head)
    q = W_UQ c_Q,   q_rope = W_QR x    (query latent + decoupled rope)
    attn = softmax(q·k^T / sqrt(d) + q_rope·k_rope^T) v
"""

from __future__ import annotations

import math

import torch
import torch.nn as nn
import torch.nn.functional as F

from models.config import MLAConfig


class RotaryEmbedding(nn.Module):
    """Decoupled RoPE applied only to the rope sub-heads of MLA."""

    def __init__(self, dim: int, max_seq_len: int = 1_048_576, theta: float = 10_000.0):
        super().__init__()
        inv_freq = 1.0 / (theta ** (torch.arange(0, dim, 2).float() / dim))
        t = torch.arange(max_seq_len).float()
        freqs = torch.outer(t, inv_freq)
        self.register_buffer("cos", freqs.cos(), persistent=False)
        self.register_buffer("sin", freqs.sin(), persistent=False)

    def forward(self, x: torch.Tensor, positions: torch.Tensor | None = None) -> torch.Tensor:
        # x: (B, H, T, D)
        seq_len = x.shape[-2]
        if positions is None:
            cos = self.cos[:seq_len][None, None, :, :]
            sin = self.sin[:seq_len][None, None, :, :]
        else:
            cos = self.cos[positions][None, None, :, :]
            sin = self.sin[positions][None, None, :, :]
        x1, x2 = x.chunk(2, dim=-1)
        return torch.cat((x1 * cos - x2 * sin, x2 * cos + x1 * sin), dim=-1)


def repeat_kv(x: torch.Tensor, n_rep: int) -> torch.Tensor:
    """Expand (B, H_kv, T, D) -> (B, H, T, D)."""
    if n_rep == 1:
        return x
    b, h, t, d = x.shape
    return x[:, :, None, :, :].expand(b, h, n_rep, t, d).reshape(b, h * n_rep, t, d)


class MLA(nn.Module):
    """Multi-Head Latent Attention with KV-cache compression."""

    def __init__(self, cfg: MLAConfig, num_heads: int | None = None):
        super().__init__()
        self.cfg = cfg
        self.num_heads = num_heads or cfg.num_heads
        self.head_dim = cfg.head_dim
        self.rope_dim = cfg.qk_rope_head_dim
        self.kv_lora_rank = cfg.kv_lora_rank
        self.qk_lora_rank = cfg.qk_lora_rank
        d = cfg.hidden_size

        # Projections
        self.wq_b = nn.Linear(d, self.qk_lora_rank, bias=False)   # query down
        self.wq_a = nn.Linear(self.qk_lora_rank, self.num_heads * self.head_dim, bias=False)
        self.wq_rope = nn.Linear(d, self.num_heads * self.rope_dim, bias=False)
        self.wkv_b = nn.Linear(d, self.kv_lora_rank + self.rope_dim, bias=False)  # KV down (+rope key)
        self.wk_a = nn.Linear(self.kv_lora_rank, self.num_heads * self.head_dim, bias=False)
        self.wv_a = nn.Linear(self.kv_lora_rank, self.num_heads * self.head_dim, bias=False)
        self.wo = nn.Linear(self.num_heads * self.head_dim, d, bias=False)

        self.rope = RotaryEmbedding(self.rope_dim, max_seq_len=cfg.max_seq_len, theta=cfg.rope_theta)
        self.q_norm = nn.RMSNorm(self.head_dim)
        self.k_norm = nn.RMSNorm(self.head_dim)
        self.scale = 1.0 / math.sqrt(self.head_dim + self.rope_dim)

    def forward(
        self,
        x: torch.Tensor,
        positions: torch.Tensor | None = None,
        kv_cache: tuple[torch.Tensor, torch.Tensor] | None = None,
        causal: bool = True,
        return_cache: bool = False,
    ) -> tuple[torch.Tensor, tuple[torch.Tensor, torch.Tensor] | None]:
        """
        x: (B, T, D)
        kv_cache: (latent (B, H_kv, T_past, L), rope_k (B, H_kv, T_past, R)) or None
        Returns (output, new_cache_or_None).
        """
        bsz, seqlen, _ = x.shape

        # Query path
        q = self.wq_a(self.wq_b(x)).view(bsz, seqlen, self.num_heads, self.head_dim).transpose(1, 2)
        q_rope = self.wq_rope(x).view(bsz, seqlen, self.num_heads, self.rope_dim).transpose(1, 2)
        q = self.q_norm(q)
        q_rope = self.rope(q_rope, positions)

        # Key/Value path through shared latent
        kv_latent_full = self.wkv_b(x)
        kv_latent, k_rope = kv_latent_full[..., : self.kv_lora_rank], kv_latent_full[..., self.kv_lora_rank :]
        kv_latent = kv_latent.view(bsz, seqlen, 1, self.kv_lora_rank).transpose(1, 2)  # (B,1,T,L)
        k_rope = k_rope.view(bsz, seqlen, 1, self.rope_dim).transpose(1, 2)

        if kv_cache is not None:
            lat_cache, rope_cache = kv_cache
            kv_latent = torch.cat([lat_cache, kv_latent], dim=2)
            k_rope = torch.cat([rope_cache, k_rope], dim=2)

        total_len = kv_latent.shape[2]
        k = self.wk_a(kv_latent.transpose(1, 2).reshape(bsz, total_len, self.kv_lora_rank))
        v = self.wv_a(kv_latent.transpose(1, 2).reshape(bsz, total_len, self.kv_lora_rank))
        k = k.view(bsz, total_len, self.num_heads, self.head_dim).transpose(1, 2)
        v = v.view(bsz, total_len, self.num_heads, self.head_dim).transpose(1, 2)
        k = self.k_norm(k)
        k_rope_exp = k_rope.expand(-1, self.num_heads, -1, -1)
        # Rope keys over the FULL (cached) sequence: cached raw rope keys are
        # rotated at use time with absolute positions 0..total_len-1.
        k_positions = torch.arange(total_len, device=x.device)
        k = torch.cat([k, self.rope(k_rope_exp, k_positions)], dim=-1)

        q_full = torch.cat([q, q_rope], dim=-1)

        # Attention (memory-efficient SDPA when available)
        attn_mask = None
        if causal:
            # Full-key padding mask: queries at absolute position p attend to keys <= p
            q_pos = positions if positions is not None else torch.arange(seqlen, device=x.device)
            k_pos = torch.arange(total_len, device=x.device)
            if positions is not None:
                # absolute positions of cached keys are 0..total_len-1 only when
                # cache was built contiguously from 0; general case uses arange.
                k_pos = torch.arange(total_len, device=x.device)
            attn_mask = (k_pos[None, :] <= q_pos[:, None]).view(1, 1, seqlen, total_len)

        out = F.scaled_dot_product_attention(
            q_full, k, v, attn_mask=attn_mask, scale=self.scale
        )
        out = out.transpose(1, 2).reshape(bsz, seqlen, -1)
        out = self.wo(out)

        new_cache = None
        if return_cache:
            new_cache = (kv_latent, k_rope)
        return out, new_cache


class GatedMLA(nn.Module):
    """Gated MLA block (output = silu(gate) * attn) used at global layers."""

    def __init__(self, cfg: MLAConfig, num_heads: int | None = None):
        super().__init__()
        self.attn = MLA(cfg, num_heads=num_heads)
        self.gate = nn.Linear(cfg.hidden_size, cfg.hidden_size, bias=False)
        self.norm = nn.RMSNorm(cfg.hidden_size)

    def forward(self, x: torch.Tensor, **kwargs) -> tuple[torch.Tensor, object]:
        h, cache = self.attn(self.norm(x), **kwargs)
        return x + torch.nn.functional.silu(self.gate(self.norm(x))) * h, cache
