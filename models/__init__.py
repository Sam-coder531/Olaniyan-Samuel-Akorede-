"""Frontier model architecture: LatentMoE, MLA, hybrid Mamba-2/attention,
MTP, tri-mode diffusion, and mixed-modal early fusion."""

from models.config import ModelConfig, build_model_config
from models.scaling import chinchilla_optimal, overtrained_serving_optimal, sloth_skill_score

__all__ = [
    "ModelConfig",
    "build_model_config",
    "chinchilla_optimal",
    "overtrained_serving_optimal",
    "sloth_skill_score",
]
