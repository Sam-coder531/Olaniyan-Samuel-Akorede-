"""Spatial / action encoders for agent trajectories.

Spatial: 3D coordinates (+ optional rotation quaternion, timestamp) →
        MLP + learned spatial-slot embeddings → shared space.
Action:  continuous action vectors (torso/head/arm joints, grippers,
        velocity, contact) → MLP + discrete action-type embedding →
        shared space.
"""

from __future__ import annotations

import torch
import torch.nn as nn


class SpatialEncoder(nn.Module):
    """(B, T, 3..7) per-step state → (B, T, d_model)."""

    MAX_SLOTS = 8

    def __init__(self, d_model: int = 1024, in_features: int = 7):
        super().__init__()
        if in_features > self.MAX_SLOTS:
            raise ValueError(f"at most {self.MAX_SLOTS} state features")
        self.in_features = in_features
        self.mlp = nn.Sequential(
            nn.Linear(in_features, d_model),
            nn.SiLU(),
            nn.Linear(d_model, d_model),
        )
        # learned slot embeddings: one per (feature, position) cell so the
        # model can distinguish torso vs head vs timestamp channels
        self.slot = nn.Parameter(torch.randn(1, self.MAX_SLOTS, d_model) * 0.02)
        self.norm = nn.LayerNorm(d_model)

    @property
    def output_dim(self) -> int:
        return self.slot.shape[-1]

    def forward(self, state: torch.Tensor) -> torch.Tensor:
        """state: (B, T, F) float32 (x, y, z, qw, qx, qy, qz...) → (B, T, D)."""
        if state.dim() == 2:
            state = state.unsqueeze(1)
        f = state.shape[-1]
        x = self.mlp(state)                                   # (B, T, D)
        # modality-slot identity: pooled per-feature slot embeddings (the
        # MLP already separates x/y/z/quat channels by weight)
        x = x + self.slot[0, :f].mean(dim=0)                  # (D,)
        return self.norm(x)


class ActionEncoder(nn.Module):
    """(B, T, A) continuous actions + (B, T) discrete action-type ids →
    (B, T, d_model)."""

    def __init__(
        self,
        d_model: int = 1024,
        action_dim: int = 8,
        num_action_types: int = 32,
    ):
        super().__init__()
        self.action_dim = action_dim
        self.mlp = nn.Sequential(
            nn.Linear(action_dim, d_model),
            nn.SiLU(),
            nn.Linear(d_model, d_model),
        )
        self.type_embed = nn.Embedding(num_action_types, d_model)
        self.norm = nn.LayerNorm(d_model)

    @property
    def output_dim(self) -> int:
        return self.mlp[0].out_features

    def forward(
        self,
        actions: torch.Tensor,
        action_types: torch.Tensor | None = None,
    ) -> torch.Tensor:
        """actions: (B, T, A); action_types: (B, T) long or None."""
        if actions.dim() == 2:
            actions = actions.unsqueeze(1)
        x = self.mlp(actions)
        if action_types is not None:
            if action_types.dim() == 1:
                action_types = action_types.unsqueeze(1)
            x = x + self.type_embed(action_types)
        return self.norm(x)


def synthetic_spatial_trajectory(
    batch: int = 2,
    steps: int = 16,
    seed: int = 0,
    device: str | torch.device = "cpu",
) -> dict[str, torch.Tensor]:
    """Circular robot trajectory with quaternion + action labels."""
    g = torch.Generator().manual_seed(seed)
    t = torch.linspace(0, 2 * torch.pi, steps, device=device)
    x = torch.cos(t)
    y = torch.sin(t)
    z = 0.1 * torch.sin(2 * t)
    qw = torch.cos(t / 2)
    qx = torch.zeros_like(t)
    qy = torch.zeros_like(t)
    qz = torch.sin(t / 2)
    state = torch.stack([x, y, z, qw, qx, qy, qz], dim=-1)   # (T, 7)
    state = state.unsqueeze(0).repeat(batch, 1, 1)
    state = state + 0.01 * torch.randn(
        state.shape, generator=g, device=device
    )
    actions = torch.zeros(batch, steps, 8, device=device)
    actions[..., 0] = torch.cos(t)         # vx
    actions[..., 1] = torch.sin(t)         # vy
    actions[..., 6] = (t > torch.pi).float()   # gripper toggle
    types = (actions[..., 6] > 0.5).long()
    return {"state": state, "actions": actions, "action_types": types}
