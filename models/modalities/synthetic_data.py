"""Synthetic multimodal dataset: local, deterministic, no network.

Produces records covering every modality (text, image, audio, video,
spatial, action) with paired structure so cross-modal alignment is
learnable (e.g. the image's square position matches the trajectory's
phase; audio pitch matches the action type).

Used by tests and tiny local training runs — never claims to be a real
web-scale corpus; provenance records mark it as `synthetic`.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Iterator

import torch

from models.modalities.audio import synthetic_waveform
from models.modalities.spatial import synthetic_spatial_trajectory
from models.modalities.video import synthetic_video
from models.modalities.vision import synthetic_images


@dataclass
class MultimodalExample:
    example_id: str
    text: str
    image: torch.Tensor | None = None        # (C, H, W)
    audio: torch.Tensor | None = None        # (T_samples,)
    video: torch.Tensor | None = None        # (T, C, H, W)
    spatial: torch.Tensor | None = None      # (T, 7)
    actions: torch.Tensor | None = None      # (T, A)
    action_types: torch.Tensor | None = None # (T,)
    meta: dict[str, Any] = field(default_factory=dict)


def _example_id(index: int, kind: str) -> str:
    return hashlib.sha1(f"synthetic-mm-{kind}-{index}".encode()).hexdigest()[:16]


def make_text(index: int) -> str:
    """Patterned text: learnable copy/arithmetic structure."""
    a = (index * 7) % 50
    b = (index * 13) % 50
    return (
        f"the robot moves to waypoint {a} then turns by {b} degrees "
        f"and reports sum {a + b}"
    )


def build_multimodal_dataset(
    num_examples: int = 32,
    image_size: int = 32,
    video_frames: int = 4,
    audio_seconds: float = 0.25,
    seed: int = 0,
) -> list[MultimodalExample]:
    """Deterministic dataset covering all modalities with cross-modal
    correlation: index drives every modality's structure."""
    examples: list[MultimodalExample] = []
    for i in range(num_examples):
        img = synthetic_images(1, image_size, seed + i)[0]
        vid = synthetic_video(1, video_frames, image_size, seed + i)[0]
        wav = synthetic_waveform(
            1, audio_seconds, seed=seed + i, device="cpu"
        )[0]
        traj = synthetic_spatial_trajectory(1, steps=16, seed=seed + i)
        ex = MultimodalExample(
            example_id=_example_id(i, "full"),
            text=make_text(i),
            image=img,
            audio=wav,
            video=vid,
            spatial=traj["state"][0],
            actions=traj["actions"][0],
            action_types=traj["action_types"][0],
            meta={
                "index": i,
                "source": "synthetic",
                "license": "CC0-1.0",
                "synthetic": True,
                "correlation": "index drives image/trajectory/audio phase",
            },
        )
        examples.append(ex)
    return examples


def iter_text_batches(
    dataset: list[MultimodalExample],
    tokenizer: Any,
    batch_size: int = 4,
    seq_len: int = 64,
    device: str | torch.device = "cpu",
) -> Iterator[dict[str, torch.Tensor]]:
    """Yield token batches (input_ids, attention_mask) from the text fields."""
    for start in range(0, len(dataset), batch_size):
        chunk = dataset[start : start + batch_size]
        texts = [ex.text for ex in chunk]
        padded, lengths = tokenizer.encode_batch(
            texts, add_bos=True, add_eos=True, pad=True
        )
        max_len = min(max(lengths), seq_len)
        ids = torch.zeros(len(chunk), max_len, dtype=torch.long)
        mask = torch.zeros(len(chunk), max_len, dtype=torch.long)
        for r, enc in enumerate(padded):
            enc = enc[:max_len]
            ids[r, : len(enc)] = torch.tensor(enc, dtype=torch.long)
            mask[r, : len(enc)] = 1
        yield {"input_ids": ids.to(device), "attention_mask": mask.to(device)}


def dataset_fingerprint(dataset: list[MultimodalExample]) -> str:
    h = hashlib.sha256()
    for ex in dataset:
        h.update(ex.example_id.encode())
        h.update(ex.text.encode())
    return h.hexdigest()[:16]
