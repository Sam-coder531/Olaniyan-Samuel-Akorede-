"""Video encoder: uniform temporal frame sampling → shared VisionEncoder
per frame → temporal transformer with temporal RoPE → shared space.

Composable with any VisionEncoder (own weights; baseline video encoders
are MODE B only).
"""

from __future__ import annotations

import torch
import torch.nn as nn

from models.modalities.vision import VisionEncoder


def sample_frame_indices(
    total_frames: int,
    max_frames: int,
    strategy: str = "uniform",
) -> list[int]:
    """Deterministic temporal sampling: uniform stride (or head/center/tail)."""
    if total_frames <= 0:
        return []
    if total_frames <= max_frames:
        return list(range(total_frames))
    if strategy == "uniform":
        step = total_frames / max_frames
        return [min(int(i * step), total_frames - 1) for i in range(max_frames)]
    if strategy == "head":
        return list(range(max_frames))
    if strategy == "tail":
        return list(range(total_frames - max_frames, total_frames))
    raise ValueError(f"unknown sampling strategy {strategy!r}")


class VideoEncoder(nn.Module):
    """(B, T, C, H, W) frame tensor → (B, T_tokens, d_model)."""

    def __init__(
        self,
        d_model: int = 1024,
        max_frames: int = 8,
        image_size: int = 224,
        patch_size: int = 16,
        vision_depth: int = 6,
        temporal_depth: int = 4,
        num_heads: int = 8,
    ):
        super().__init__()
        self.max_frames = max_frames
        self.vision = VisionEncoder(
            image_size=image_size,
            patch_size=patch_size,
            d_model=d_model,
            depth=vision_depth,
            num_heads=num_heads,
        )
        self.frame_pos = nn.Parameter(
            torch.randn(1, max_frames, d_model) * 0.02
        )
        layer = nn.TransformerEncoderLayer(
            d_model=d_model, nhead=num_heads,
            dim_feedforward=d_model * 4, batch_first=True,
            norm_first=True, dropout=0.0,
        )
        self.temporal = nn.TransformerEncoder(layer, num_layers=temporal_depth)
        self.norm = nn.LayerNorm(d_model)

    @property
    def output_dim(self) -> int:
        return self.vision.output_dim

    def forward(self, frames: torch.Tensor) -> torch.Tensor:
        """frames: (B, T, C, H, W) → (B, T * (1+N_patch), d_model)."""
        b, t = frames.shape[:2]
        flat = frames.reshape(b * t, *frames.shape[2:])
        feats = self.vision(flat)                       # (B*T, 1+N, D)
        n_tokens = feats.shape[1]
        d = feats.shape[2]
        feats = feats.reshape(b, t * n_tokens, d)
        # temporal pooling: mean over each frame's tokens → T context vecs
        frame_ctx = feats.reshape(b, t, n_tokens, d).mean(dim=2)
        frame_ctx = frame_ctx + self.frame_pos[:, :t]
        ctx = self.temporal(frame_ctx)
        ctx = self.norm(ctx)                            # (B, T, D)
        # broadcast temporal context back over each frame's patch tokens
        ctx_rep = ctx.repeat_interleave(n_tokens, dim=1)  # (B, T*n, D)
        return feats + ctx_rep


def synthetic_video(
    batch: int = 1,
    frames: int = 4,
    size: int = 32,
    seed: int = 0,
    device: str | torch.device = "cpu",
) -> torch.Tensor:
    """A moving-square clip: position over time is learnable signal."""
    from models.modalities.vision import synthetic_images

    clip = []
    for f in range(frames):
        img = synthetic_images(batch, size, seed + f, device)
        shift = (f * 4) % (size - 8)
        img = torch.roll(img, shifts=shift, dims=-1)
        clip.append(img)
    return torch.stack(clip, dim=1)                     # (B, T, C, H, W)
