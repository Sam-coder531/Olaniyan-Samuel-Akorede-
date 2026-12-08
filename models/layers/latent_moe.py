"""Sparse Mixture-of-Experts and LatentMoE.

LatentMoE projects each expert's computation into a narrow latent space
(latent_dim << hidden_size) before the expert FFN and back out afterwards,
which shrinks the all-to-all activation payload exchanged across GPUs by
hidden_size / latent_dim (e.g. 5120/1024 = 5x less inter-GPU traffic).
"""

from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F

from models.config import MoEConfig


class Expert(nn.Module):
    """Standard SwiGLU expert (optionally wrapped by LatentMoE projections)."""

    def __init__(self, hidden_size: int, ffn_hidden: int):
        super().__init__()
        self.gate = nn.Linear(hidden_size, ffn_hidden, bias=False)
        self.up = nn.Linear(hidden_size, ffn_hidden, bias=False)
        self.down = nn.Linear(ffn_hidden, hidden_size, bias=False)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.down(F.silu(self.gate(x)) * self.up(x))


class LatentExpert(nn.Module):
    """Expert whose FFN runs in a narrow latent space.

        x -> down(h->l) -> SwiGLU(l -> l*ffn_ratio) -> up(l->h)
    """

    def __init__(self, hidden_size: int, ffn_hidden: int, latent_dim: int):
        super().__init__()
        latent_dim = min(latent_dim, hidden_size)
        self.pre = nn.Linear(hidden_size, latent_dim, bias=False)
        ratio = max(ffn_hidden // max(hidden_size, 1), 1)
        inner = max(latent_dim * ratio, latent_dim * 4)
        self.gate = nn.Linear(latent_dim, inner, bias=False)
        self.up = nn.Linear(latent_dim, inner, bias=False)
        self.down = nn.Linear(inner, latent_dim, bias=False)
        self.post = nn.Linear(latent_dim, hidden_size, bias=False)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        z = F.silu(self.pre(x))
        z = self.down(F.silu(self.gate(z)) * self.up(z))
        return self.post(z)


class TopKRouter(nn.Module):
    """Softmax top-k router with load-balancing auxiliary loss (Switch-style)."""

    def __init__(self, cfg: MoEConfig, hidden_size: int):
        super().__init__()
        self.cfg = cfg
        self.gate = nn.Linear(hidden_size, cfg.num_experts, bias=False)

    def forward(
        self, x: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        """Returns (combine_weights (T, E) sparse, expert_index (T, k), aux_loss)."""
        logits = self.gate(x)  # (T, E)
        if self.training and self.cfg.router_jitter_eps > 0:
            logits = logits + torch.randn_like(logits) * self.cfg.router_jitter_eps
        probs = F.softmax(logits, dim=-1)
        topk_vals, topk_idx = probs.topk(self.cfg.top_k, dim=-1)
        topk_vals = topk_vals / topk_vals.sum(dim=-1, keepdim=True)

        # Load-balancing loss: E * sum_i f_i * P_i  (target = 1)
        f = F.one_hot(topk_idx, num_classes=self.cfg.num_experts).sum(0).float() / x.shape[0]
        P = probs.mean(dim=0)
        aux_loss = self.cfg.aux_loss_coef * (self.cfg.num_experts * (f * P).sum())

        weights = torch.zeros_like(probs)
        weights.scatter_(1, topk_idx, topk_vals)
        return weights, topk_idx, aux_loss


class MoELayer(nn.Module):
    """Token-choice sparse MoE with shared + routed experts.

    ``latent=True`` uses LatentExpert for routed experts (communication-light
    expert compute). Dispatch uses a dense loop over experts for portability;
    on cluster builds this maps to grouped GEMM / all-to-all.
    """

    def __init__(self, hidden_size: int, ffn_hidden: int, cfg: MoEConfig):
        super().__init__()
        self.cfg = cfg
        self.router = TopKRouter(cfg, hidden_size)
        # Latent space must never exceed the hidden size — frontier defaults
        # (latent 1024 vs hidden 64 in tiny test models) would otherwise
        # allocate gigabytes of pointless parameters.
        self.latent_dim = min(cfg.latent_dim, hidden_size) if cfg.latent_moe else 0
        expert_cls = (
            (lambda h, f: LatentExpert(h, f, self.latent_dim))
            if cfg.latent_moe
            else Expert
        )
        self.experts = nn.ModuleList(
            expert_cls(hidden_size, ffn_hidden) for _ in range(cfg.num_experts)
        )
        self.shared = nn.ModuleList(
            Expert(hidden_size, ffn_hidden) for _ in range(cfg.shared_experts)
        )
        self.shared_scale = 1.0 / max(cfg.shared_experts, 1)

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        """x: (T, H) -> (output (T, H), aux_loss scalar)."""
        residual_shape = x.shape
        flat = x.reshape(-1, x.shape[-1])
        weights, topk_idx, aux_loss = self.router(flat)

        out = torch.zeros_like(flat)
        for e, expert in enumerate(self.experts):
            mask = topk_idx == e  # (T, k)
            if not mask.any():
                continue
            token_rows, k_cols = mask.nonzero(as_tuple=True)
            w = weights[token_rows, e].unsqueeze(-1)
            expert_in = flat[token_rows]
            out[token_rows] += w * expert(expert_in)
        for expert in self.shared:
            out += self.shared_scale * expert(flat)
        return out.view(*residual_shape), aux_loss


def build_mlp(hidden_size: int, ffn_hidden: int, cfg: MoEConfig) -> nn.Module:
    """Dense FFN fallback when MoE is disabled."""
    if not cfg.enabled:
        return Expert(hidden_size, ffn_hidden)
    return MoELayer(hidden_size, ffn_hidden, cfg)
