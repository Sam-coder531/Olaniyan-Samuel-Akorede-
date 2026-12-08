"""Mamba-2 linear-time sequence mixer (state-space block).

Implements the SSD-friendly diagonal SSM formulation:
    h_t = A_bar h_{t-1} + B_bar x_t
    y_t = C_t h_t
with A_bar = exp(dt * Delta) diagonal decay, plus a short causal conv. Runs in
O(T * d_state) with a chunked scan — the linear-time half of the 7:1 hybrid.
"""

from __future__ import annotations

import math

import torch
import torch.nn as nn
import torch.nn.functional as F

from models.config import SSMConfig


class CausalConv1d(nn.Module):
    def __init__(self, channels: int, kernel: int):
        super().__init__()
        self.conv = nn.Conv1d(channels, channels, kernel, padding=kernel - 1, groups=channels)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: (B, T, D) -> keep causal by trimming the future padding
        y = self.conv(x.transpose(1, 2))[..., : x.shape[1]]
        return y.transpose(1, 2)


class Mamba2(nn.Module):
    """Diagonal state-space block with SiLU-gated input projection."""

    def __init__(self, hidden_size: int, cfg: SSMConfig):
        super().__init__()
        self.cfg = cfg
        self.d_inner = hidden_size * cfg.expand
        self.d_state = cfg.state_size

        self.in_proj = nn.Linear(hidden_size, self.d_inner * 2, bias=False)
        self.conv = CausalConv1d(self.d_inner, cfg.conv_kernel)
        self.x_proj = nn.Linear(self.d_inner, self.d_state * 2 + 1, bias=False)  # B, C, dt
        self.dt_proj = nn.Linear(1, self.d_inner, bias=True)

        # Initialize dt bias so dt in [dt_min, dt_max] (softplus inverse)
        dt = torch.exp(
            torch.rand(self.d_inner) * (math.log(cfg.dt_max) - math.log(cfg.dt_min))
            + math.log(cfg.dt_min)
        )
        with torch.no_grad():
            inv_dt = dt + torch.log(-torch.expm1(-dt))
            self.dt_proj.bias.copy_(inv_dt)

        # Diagonal A: -exp(A_log), stable init
        A = torch.arange(1, self.d_state + 1, dtype=torch.float32).repeat(self.d_inner, 1)
        self.A_log = nn.Parameter(torch.log(A))
        self.D = nn.Parameter(torch.ones(self.d_inner))
        self.out_proj = nn.Linear(self.d_inner, hidden_size, bias=False)
        self.norm = nn.RMSNorm(hidden_size)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """x: (B, T, H) -> (B, T, H)."""
        residual = x
        x = self.norm(x)
        xz = self.in_proj(x)
        x_branch, z = xz.chunk(2, dim=-1)
        x_branch = F.silu(x_branch)

        x_branch = self.conv(x_branch)
        B_param, C_param, dt_raw = self.x_proj(x_branch).split(
            [self.d_state, self.d_state, 1], dim=-1
        )
        dt = F.softplus(self.dt_proj(dt_raw))  # (B, T, d_inner)
        A = -torch.exp(self.A_log.float())     # (d_inner, d_state)

        # Chunked sequential scan (O(T)); replaced by SSD kernel on cluster builds.
        # B_t: (B, T, d_inner, d_state); A_dt: (B, T, d_inner, d_state)
        B_t = B_param.unsqueeze(2) * dt.unsqueeze(-1)  # (B,T,1,N)*(B,T,D,1)
        C_t = C_param.unsqueeze(2)                      # (B,T,1,N)
        h = torch.zeros(
            x_branch.shape[0], self.d_inner, self.d_state,
            device=x.device, dtype=x_branch.dtype,
        )
        ys = []
        A_dt = torch.exp(A.unsqueeze(0).unsqueeze(0) * dt.unsqueeze(-1))  # (B,T,D,N)
        for t in range(x_branch.shape[1]):
            h = A_dt[:, t] * h + B_t[:, t] * x_branch[:, t].unsqueeze(-1)
            y_t = (h * C_t[:, t]).sum(dim=-1)   # (B, D)
            ys.append(y_t)
        y = torch.stack(ys, dim=1)              # (B, T, D)
        y = y + self.D * x_branch
        y = y * F.silu(z)
        return residual + self.out_proj(y)


class DeltaAttention(nn.Module):
    """Lightweight local attention used as the 'Delta' half of DeltaNet-style
    hybrid layers (sliding-window causal attention, O(T * w))."""

    def __init__(self, hidden_size: int, num_heads: int, window: int = 512):
        super().__init__()
        self.num_heads = num_heads
        self.window = window
        self.head_dim = hidden_size // num_heads
        self.qkv = nn.Linear(hidden_size, hidden_size * 3, bias=False)
        self.wo = nn.Linear(hidden_size, hidden_size, bias=False)
        self.norm = nn.RMSNorm(hidden_size)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        b, t, h = x.shape
        residual = x
        x = self.norm(x)
        q, k, v = self.qkv(x).chunk(3, dim=-1)
        q = q.view(b, t, self.num_heads, self.head_dim).transpose(1, 2)
        k = k.view(b, t, self.num_heads, self.head_dim).transpose(1, 2)
        v = v.view(b, t, self.num_heads, self.head_dim).transpose(1, 2)
        # Causal band mask
        mask = torch.ones(t, t, device=x.device, dtype=torch.bool).tril(0)
        mask = mask & torch.ones_like(mask).triu(-self.window)
        out = F.scaled_dot_product_attention(q, k, v, attn_mask=mask.view(1, 1, t, t))
        out = out.transpose(1, 2).reshape(b, t, h)
        return residual + self.wo(out)
