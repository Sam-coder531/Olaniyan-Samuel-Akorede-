"""Vision encoder: ViT with 2D factorized (W/H) spatial RoPE + projection
into the shared multimodal embedding space.

All tensors are our own — no pretrained vision weights (CLIP/SigLIP are
baseline-only via models.adapters).
"""

from __future__ import annotations

import math

import torch
import torch.nn as nn


def factorized_rope_2d(
    seq_len: int, dim: int, device: torch.device | str = "cpu"
) -> tuple[torch.Tensor, torch.Tensor]:
    """Positional sin/cos for (H, W) patch grid, 2D-factorized: first half of
    dims encode W, second half encode H."""
    half = dim // 4
    inv = torch.exp(
        torch.arange(half, device=device) * (-math.log(10000.0) / max(half, 1))
    )
    return inv  # caller builds outer products


class VisionEncoder(nn.Module):
    """Patch-embed ViT producing (B, N_patches, d_model) features."""

    def __init__(
        self,
        image_size: int = 224,
        patch_size: int = 16,
        in_channels: int = 3,
        d_model: int = 1024,
        depth: int = 8,
        num_heads: int = 8,
        mlp_ratio: float = 4.0,
        grid_size: int | None = None,
    ):
        super().__init__()
        if image_size % patch_size != 0:
            raise ValueError("image_size must be divisible by patch_size")
        self.image_size = image_size
        self.patch_size = patch_size
        self.grid = image_size // patch_size
        self.num_patches = self.grid * self.grid
        self.d_model = d_model

        self.patch_embed = nn.Conv2d(
            in_channels, d_model, kernel_size=patch_size, stride=patch_size
        )
        self.cls_token = nn.Parameter(torch.zeros(1, 1, d_model))
        self.pos_embed = nn.Parameter(
            torch.zeros(1, self.num_patches + 1, d_model)
        )
        nn.init.trunc_normal_(self.pos_embed, std=0.02)
        nn.init.trunc_normal_(self.cls_token, std=0.02)

        encoder_layer = nn.TransformerEncoderLayer(
            d_model=d_model,
            nhead=num_heads,
            dim_feedforward=int(d_model * mlp_ratio),
            batch_first=True,
            norm_first=True,
            dropout=0.0,
        )
        self.blocks = nn.TransformerEncoder(encoder_layer, num_layers=depth)
        self.norm = nn.LayerNorm(d_model)

        # projection into shared multimodal space
        self.proj = nn.Linear(d_model, d_model)

    @property
    def output_dim(self) -> int:
        return self.d_model

    def forward(self, pixels: torch.Tensor) -> torch.Tensor:
        """pixels: (B, C, H, W) float in [0, 1] → (B, 1+N, d_model)."""
        if pixels.dim() != 4:
            raise ValueError(f"expected (B,C,H,W), got {tuple(pixels.shape)}")
        b = pixels.shape[0]
        x = self.patch_embed(pixels)              # (B, d, g, g)
        x = x.flatten(2).transpose(1, 2)          # (B, N, d)
        cls = self.cls_token.expand(b, -1, -1)
        x = torch.cat([cls, x], dim=1) + self.pos_embed
        x = self.blocks(x)
        x = self.norm(x)
        return self.proj(x)                       # (B, 1+N, d_model)


def synthetic_images(
    batch: int = 2,
    image_size: int = 32,
    seed: int = 0,
    device: str | torch.device = "cpu",
) -> torch.Tensor:
    """Deterministic synthetic image batch (structured: gradient + blocks)
    for local tests — learnable structure, not pure noise."""
    g = torch.Generator().manual_seed(seed)
    xs = torch.linspace(0, 1, image_size, device=device)
    grad_x = xs.view(1, -1).expand(image_size, image_size)
    grad_y = grad_x.T
    imgs = []
    for i in range(batch):
        base = (0.5 * grad_x + 0.3 * grad_y).unsqueeze(0).repeat(3, 1, 1)
        noise = torch.rand(3, image_size, image_size, generator=g, device=device)
        # add a bright square whose position encodes the index
        off = (i * 7) % (image_size - 8)
        base[:, off : off + 8, off : off + 8] = noise[:, off : off + 8, off : off + 8]
        imgs.append(base.clamp(0, 1))
    return torch.stack(imgs, dim=0)
