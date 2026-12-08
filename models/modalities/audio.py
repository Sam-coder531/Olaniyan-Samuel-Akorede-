"""Audio encoder: STFT → conv frontend → temporal transformer → projection
into the shared multimodal space.

Own weights only (baseline speech encoders live behind MODE B adapters).
"""

from __future__ import annotations

import torch
import torch.nn as nn


class STFTFrontend(nn.Module):
    """Log-magnitude STFT as a differentiable frontend."""

    def __init__(self, n_fft: int = 400, hop: int = 160, out_channels: int = 80):
        super().__init__()
        self.n_fft = n_fft
        self.hop = hop
        self.out_channels = out_channels
        self.proj = nn.Linear(n_fft // 2 + 1, out_channels)

    def forward(self, waveform: torch.Tensor) -> torch.Tensor:
        """waveform: (B, T_samples) → (B, T_frames, out_channels)."""
        window = torch.hann_window(self.n_fft, device=waveform.device)
        spec = torch.stft(
            waveform,
            n_fft=self.n_fft,
            hop_length=self.hop,
            window=window,
            return_complex=True,
        )
        mag = spec.abs().transpose(1, 2)          # (B, frames, freqs)
        log_mag = torch.log1p(mag)
        return self.proj(log_mag)                 # (B, frames, C)


class AudioEncoder(nn.Module):
    """Full audio pipeline → (B, T_frames, d_model) with learned
    query-style pooling tokens prepended."""

    def __init__(
        self,
        d_model: int = 1024,
        n_fft: int = 400,
        hop: int = 160,
        depth: int = 6,
        num_heads: int = 8,
        num_queries: int = 4,
    ):
        super().__init__()
        self.frontend = STFTFrontend(n_fft, hop, out_channels=d_model)
        self.queries = nn.Parameter(torch.randn(1, num_queries, d_model) * 0.02)
        layer = nn.TransformerEncoderLayer(
            d_model=d_model, nhead=num_heads,
            dim_feedforward=d_model * 4, batch_first=True,
            norm_first=True, dropout=0.0,
        )
        self.blocks = nn.TransformerEncoder(layer, num_layers=depth)
        self.norm = nn.LayerNorm(d_model)
        self.proj = nn.Linear(d_model, d_model)

    @property
    def output_dim(self) -> int:
        return self.queries.shape[-1]

    def forward(self, waveform: torch.Tensor) -> torch.Tensor:
        """(B, T) waveform → (B, num_queries + T_frames, d_model)."""
        if waveform.dim() == 1:
            waveform = waveform.unsqueeze(0)
        feats = self.frontend(waveform)           # (B, F, D)
        b = feats.shape[0]
        q = self.queries.expand(b, -1, -1)
        x = torch.cat([q, feats], dim=1)
        x = self.blocks(x)
        x = self.norm(x)
        return self.proj(x)


def synthetic_waveform(
    batch: int = 2,
    seconds: float = 0.5,
    sample_rate: int = 16000,
    seed: int = 0,
    device: str | torch.device = "cpu",
) -> torch.Tensor:
    """Deterministic tones + envelope (learnable pitch structure)."""
    g = torch.Generator().manual_seed(seed)
    t = torch.linspace(0, seconds, int(seconds * sample_rate), device=device)
    waves = []
    for i in range(batch):
        freq = 220.0 * (i + 1)
        tone = torch.sin(2 * torch.pi * freq * t)
        env = torch.sigmoid(10 * (t - seconds / 2))
        noise = 0.05 * torch.randn(t.shape, generator=g, device=device)
        waves.append((tone * env + noise).clamp(-1, 1))
    return torch.stack(waves, dim=0)
