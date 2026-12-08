"""Modality encoders — independent (own weights), composed into the shared
multimodal embedding space. Baseline encoders (CLIP/SigLIP/Whisper-class)
are MODE B only via models.adapters."""

from models.modalities.audio import AudioEncoder, synthetic_waveform
from models.modalities.fusion import (
    FusedSequence,
    ModalitySpan,
    MultimodalFuser,
    MultimodalProjector,
)
from models.modalities.spatial import (
    ActionEncoder,
    SpatialEncoder,
    synthetic_spatial_trajectory,
)
from models.modalities.synthetic_data import (
    MultimodalExample,
    build_multimodal_dataset,
    dataset_fingerprint,
    iter_text_batches,
)
from models.modalities.video import (
    VideoEncoder,
    sample_frame_indices,
    synthetic_video,
)
from models.modalities.vision import VisionEncoder, synthetic_images

__all__ = [
    "VisionEncoder", "AudioEncoder", "VideoEncoder",
    "SpatialEncoder", "ActionEncoder",
    "MultimodalFuser", "MultimodalProjector", "FusedSequence", "ModalitySpan",
    "synthetic_images", "synthetic_waveform", "synthetic_video",
    "synthetic_spatial_trajectory",
    "build_multimodal_dataset", "iter_text_batches", "dataset_fingerprint",
    "MultimodalExample", "sample_frame_indices",
]
