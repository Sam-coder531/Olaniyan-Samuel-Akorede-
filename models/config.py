"""Architecture configuration dataclasses shared by all model components."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class MLAConfig:
    """Multi-Head Latent Attention (low-rank KV-cache compression)."""

    hidden_size: int = 5120
    num_heads: int = 40
    head_dim: int = 128
    qk_rope_head_dim: int = 64
    kv_lora_rank: int = 512
    qk_lora_rank: int = 1536
    max_seq_len: int = 262_144
    rope_theta: float = 10_000.0
    # Compressed KV cache bytes/token = kv_lora_rank * 2 (k + v latent) * bytes
    @property
    def kv_cache_bytes_per_token(self) -> int:
        return self.kv_lora_rank * 2 * 2  # bf16


@dataclass(frozen=True)
class SSMConfig:
    """Mamba-2 / DeltaNet linear-time sequence mixer."""

    state_size: int = 128
    conv_kernel: int = 4
    expand: int = 2
    dt_min: float = 0.001
    dt_max: float = 0.1
    hybrid_ratio: int = 7  # SSM layers per 1 global attention layer


@dataclass(frozen=True)
class MoEConfig:
    """Sparse MoE with optional LatentMoE projection."""

    enabled: bool = True
    num_experts: int = 64
    top_k: int = 8
    latent_moe: bool = True
    latent_dim: int = 1024
    shared_experts: int = 2
    router_jitter_eps: float = 0.01
    aux_loss_coef: float = 0.01

    @property
    def active_params_ratio(self) -> float:
        return (self.top_k + self.shared_experts) / max(self.num_experts, 1)


@dataclass(frozen=True)
class MTPConfig:
    """Multi-Token Prediction heads."""

    enabled: bool = True
    num_heads: int = 3
    share_input_output_embeddings: bool = True


@dataclass(frozen=True)
class DiffusionConfig:
    """Tri-mode decoding: autoregressive / discrete diffusion / self-speculative."""

    enabled: bool = True
    modes: tuple[str, ...] = ("autoregressive", "discrete_diffusion", "self_speculative")
    diffusion_steps: int = 64
    remasking_rate: float = 0.5


@dataclass(frozen=True)
class EarlyFusionConfig:
    """Chameleon-style unified vocabulary across modalities."""

    enabled: bool = True
    modalities: tuple[str, ...] = ("text", "image_patch", "audio", "action")
    vocab_size: int = 327_680
    image_patch_size: int = 16
    audio_codebook_size: int = 4096
    action_bins: int = 256


@dataclass(frozen=True)
class ModelConfig:
    """Full hybrid backbone configuration."""

    hidden_size: int = 5120
    num_layers: int = 48
    num_attention_heads: int = 40
    ffn_hidden_size: int = 13_824
    vocab_size: int = 151_936
    max_seq_len: int = 262_144
    dtype: str = "bfloat16"
    mla: MLAConfig = field(default_factory=MLAConfig)
    ssm: SSMConfig = field(default_factory=SSMConfig)
    moe: MoEConfig = field(default_factory=MoEConfig)
    mtp: MTPConfig = field(default_factory=MTPConfig)
    diffusion: DiffusionConfig = field(default_factory=DiffusionConfig)
    early_fusion: EarlyFusionConfig = field(default_factory=EarlyFusionConfig)

    @property
    def attention_layer_every(self) -> int:
        """Global Gated-MLA appears once per (hybrid_ratio + 1) layers."""
        return self.ssm.hybrid_ratio + 1

    def layer_kind(self, layer_idx: int) -> str:
        """7:1 interleave — MLA at layer indices divisible by hybrid_ratio+1."""
        return "attention" if (layer_idx + 1) % self.attention_layer_every == 0 else "ssm"

    @property
    def kv_cache_bytes_per_token(self) -> int:
        return self.mla.kv_cache_bytes_per_token

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ModelConfig":
        mla_raw = dict(raw.pop("mla", {}) or {})
        ssm_raw = dict(raw.pop("ssm", {}) or {})
        moe_raw = dict(raw.pop("moe", {}) or {})
        mtp_raw = dict(raw.pop("mtp", {}) or {})
        diff_raw = dict(raw.pop("diffusion", {}) or {})
        ef_raw = dict(raw.pop("early_fusion", {}) or {})
        # Allow flat YAML (head fields at top level) to fill MLA.
        for key in ("hidden_size",):
            if key in raw and key not in mla_raw:
                mla_raw[key] = raw[key]
        if "num_attention_heads" in mla_raw:
            n_heads = mla_raw.pop("num_attention_heads")
            mla_raw.setdefault("num_heads", n_heads)
        elif "num_heads" not in mla_raw and "num_attention_heads" in raw:
            mla_raw["num_heads"] = raw["num_attention_heads"]
        if "max_seq_len" in raw:
            mla_raw.setdefault("max_seq_len", raw["max_seq_len"])
        if "modes" in diff_raw:
            diff_raw["modes"] = tuple(diff_raw["modes"])
        if "modalities" in ef_raw:
            ef_raw["modalities"] = tuple(ef_raw["modalities"])
        return cls(
            mla=MLAConfig(**mla_raw),
            ssm=SSMConfig(**ssm_raw),
            moe=MoEConfig(**moe_raw),
            mtp=MTPConfig(**mtp_raw),
            diffusion=DiffusionConfig(**diff_raw),
            early_fusion=EarlyFusionConfig(**ef_raw),
            **raw,
        )


def build_model_config(raw: dict[str, Any]) -> ModelConfig:
    """Build a ModelConfig from a tier YAML `foundation.model` block."""
    return ModelConfig.from_dict(dict(raw))
