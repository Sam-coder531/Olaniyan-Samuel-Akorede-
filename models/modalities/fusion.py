"""Multimodal fusion: assemble mixed-modality sequences into the unified
vocabulary space with boundary tokens, modality embeddings, attention
masks, and explicit feature boundaries.

Sequence layout (one training example):

    [bos] text_tokens... [image] image_tokens... [/image] text... [eos]
          ^-- modality spans registered in models.tokenizer.modality_span

For encoder-style modalities (vision/audio/video/spatial/action) the
continuous features are projected by their encoders into d_model, then
concatenated with text embeddings under the same mask machinery — the
model sees one interleaved sequence.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence

import torch
import torch.nn as nn

MODALITIES = ("text", "image", "audio", "video", "spatial", "action", "tool")


@dataclass
class ModalitySpan:
    modality: str
    start: int
    end: int          # exclusive


@dataclass
class FusedSequence:
    """One assembled training example."""

    input_ids: torch.Tensor            # (L,) long — text token ids (0 for
                                       # continuous-only positions)
    embeddings: torch.Tensor           # (L, d_model) — final input embeds
    attention_mask: torch.Tensor       # (L,) 1 = attend
    spans: list[ModalitySpan] = field(default_factory=list)
    labels: torch.Tensor | None = None  # (L,) with -100 on non-text


class MultimodalProjector(nn.Module):
    """Shared-space projection + learned modality embedding per segment."""

    def __init__(self, d_model: int = 1024, num_modalities: int = len(MODALITIES)):
        super().__init__()
        self.modality_embed = nn.Embedding(num_modalities, d_model)
        self.norm = nn.LayerNorm(d_model)

    def forward(
        self, feats: torch.Tensor, modality: str
    ) -> torch.Tensor:
        idx = MODALITIES.index(modality)
        return self.norm(feats + self.modality_embed.weight[idx])


class MultimodalFuser(nn.Module):
    """Assemble text embeddings + encoder features into one sequence."""

    def __init__(self, d_model: int = 1024, vocab_size: int = 4096):
        super().__init__()
        self.d_model = d_model
        self.vocab_size = vocab_size
        self.text_embed = nn.Embedding(vocab_size, d_model)
        self.projector = MultimodalProjector(d_model)

    def embed_text(self, input_ids: torch.Tensor) -> torch.Tensor:
        return self.text_embed(input_ids)

    def fuse(
        self,
        segments: Sequence[tuple[str, Any]],
        text_ids: torch.Tensor | None = None,
        labels: torch.Tensor | None = None,
    ) -> FusedSequence:
        """segments: ordered list of (modality, payload).

        payload for 'text'      : LongTensor (T,) of token ids
        payload for encoders    : FloatTensor (T, d_model) already projected
                                  by the modality encoder (or raw features
                                  (T, k) — then a Linear is required, which
                                  callers pre-apply).
        """
        embeds: list[torch.Tensor] = []
        spans: list[ModalitySpan] = []
        ids: list[int] = []
        pos = 0
        label_list: list[int] = []

        for modality, payload in segments:
            if modality not in MODALITIES:
                raise ValueError(f"unknown modality {modality!r}")
            start = pos
            if modality == "text":
                if not isinstance(payload, torch.Tensor):
                    raise TypeError("text payload must be a LongTensor")
                if payload.dim() != 1:
                    raise ValueError("text payload must be 1-D (T,)")
                e = self.embed_text(payload.long())
                ids.extend(payload.long().tolist())
                if labels is not None:
                    label_list.extend(
                        labels[pos : pos + payload.shape[0]].tolist()
                        if labels.dim() == 1 and labels.shape[0] >= pos + payload.shape[0]
                        else [-100] * payload.shape[0]
                    )
            else:
                if not isinstance(payload, torch.Tensor) or payload.dim() != 2:
                    raise ValueError(
                        f"{modality} payload must be (T, d_model) tensor"
                    )
                if payload.shape[-1] != self.d_model:
                    raise ValueError(
                        f"{modality} features dim {payload.shape[-1]} != "
                        f"d_model {self.d_model}"
                    )
                e = self.projector(payload, modality)
                ids.extend([-1] * payload.shape[0])   # -1 = continuous slot
                if labels is not None:
                    label_list.extend([-100] * payload.shape[0])
            embeds.append(e)
            pos += e.shape[0]
            spans.append(ModalitySpan(modality, start, pos))

        emb = torch.cat(embeds, dim=0)
        mask = torch.ones(emb.shape[0], dtype=torch.long, device=emb.device)
        return FusedSequence(
            input_ids=torch.tensor(ids, dtype=torch.long, device=emb.device),
            embeddings=emb,
            attention_mask=mask,
            spans=spans,
            labels=torch.tensor(label_list, dtype=torch.long, device=emb.device)
            if labels is not None else None,
        )

    @staticmethod
    def span_mask(spans: Sequence[ModalitySpan], modality: str,
                  total_len: int) -> torch.Tensor:
        """Boolean (L,) mask selecting one modality's span."""
        m = torch.zeros(total_len, dtype=torch.bool)
        for s in spans:
            if s.modality == modality:
                m[s.start : s.end] = True
        return m
