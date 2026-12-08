"""Layer package: MLA, LatentMoE, Mamba-2, hybrid stack, MTP, diffusion,
early fusion."""

from models.layers.mla import GatedMLA, MLA
from models.layers.latent_moe import LatentExpert, MoELayer, TopKRouter
from models.layers.mamba2 import DeltaAttention, Mamba2
from models.layers.hybrid import (
    Backbone,
    DiffusionHead,
    EarlyFusionEmbedding,
    HybridLayer,
    MultiTokenPrediction,
    build_backbone,
)

__all__ = [
    "MLA",
    "GatedMLA",
    "MoELayer",
    "LatentExpert",
    "TopKRouter",
    "Mamba2",
    "DeltaAttention",
    "HybridLayer",
    "Backbone",
    "build_backbone",
    "MultiTokenPrediction",
    "DiffusionHead",
    "EarlyFusionEmbedding",
]
