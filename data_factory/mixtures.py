"""Mixture loading and scheduling for pretraining, annealing, and multimodal
alignment.

Implements:
  * DCVLM-Baseline mixture (70% multimodal instruction / 15% text-only /
    10% image-caption pairs / 5% interleaved documents).
  * General web/clean-copyright blend with FinePDFs < 25% hard cap.
  * Late-stage annealing cooldown schedule (math + code emphasis ramp).
  * Speech / video / 3D-embodied world mixtures with license verification flags.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from data_factory.config import BlendConfig, DatasetSpec, blend_from_yaml

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Canonical mixture definitions (weights mirror the empirical DCVLM-Baseline
# recipe; token counts come from published dataset sizes).
# ---------------------------------------------------------------------------
DCVLM_BASELINE: tuple[tuple[str, float, str], ...] = (
    ("multimodal_instruction", 0.70, "dcvlm + finevision + obelics + pixmo"),
    ("text_only", 0.15, "nemotron-cc filtered subset"),
    ("image_caption_pairs", 0.10, "finevision captions + infimm-webmath captions"),
    ("interleaved_documents", 0.05, "obelics + finevision interleaved"),
)

# Dataset registry: name -> (approx tokens, license, modality)
DATASET_REGISTRY: dict[str, tuple[int, str, str]] = {
    # General web & clean copyright
    "nemotron_cc": (6_300_000_000_000, "NVIDIA Open Model License", "text"),
    "nemotron_cc_v2": (6_300_000_000_000, "NVIDIA Open Model License", "text"),
    "dolma_3": (6_000_000_000_000, "OLMo 2.1 / AI2 ImpACT", "text"),
    "dclm_baseline": (4_000_000_000_000, "Apache-2.0", "text"),
    "fineweb_edu": (1_300_000_000_000, "ODC-BY", "text"),
    "fineweb_2": (2_000_000_000_000, "ODC-BY", "text"),
    "finepdfs": (500_000_000_000, "ODC-BY", "text"),
    "common_pile_v0_1": (1_000_000_000_000, "CC0 / per-source permissive", "text"),
    "common_corpus": (2_000_000_000_000, "CC0 / per-source permissive", "text"),
    # Math & code
    "nemotron_cc_math_3": (120_000_000_000, "NVIDIA OML", "text"),
    "nemotron_cc_math_4": (120_000_000_000, "NVIDIA OML", "text"),
    "megamath": (370_000_000_000, "Apache-2.0", "text"),
    "finemath_3_plus": (70_000_000_000, "ODC-BY", "text"),
    "finemath_4_plus": (70_000_000_000, "ODC-BY", "text"),
    "swallowmath": (60_000_000_000, "Apache-2.0", "text"),
    "the_stack_v2": (6_400_000_000_000, "ODC-By (v2.2.0 opt-out compliant)", "text"),
    "swallowcode": (500_000_000_000, "Apache-2.0", "text"),
    "smollm_python_edu": (12_000_000_000, "Apache-2.0", "text"),
    # Vision-language
    "dcvlm": (6_000_000_000_000, "ODC-BY", "vision"),
    "finevision": (24_000_000, "ODC-BY", "vision"),        # 24M samples
    "obelics": (3_400_000_000, "ODC-BY", "vision"),
    "pixmo": (500_000_000, "AI2 ImpACT", "vision"),
    "biomedica": (200_000_000, "CC BY 4.0", "vision"),
    "infimm_webmath_40b": (40_000_000_000, "ODC-BY", "vision"),
    # Speech & audio (hours -> ~20 tok/s -> tokens)
    "emilia_large": (113_900 * 3600 * 20, "CC BY 4.0 (commercial-safe split)", "audio"),
    "emilia_yodas": (113_900 * 3600 * 20, "CC BY 4.0", "audio"),
    "emilia_nv": (113_900 * 3600 * 20, "CC BY 4.0 + paralinguistic tags", "audio"),
    # Video & egocentric
    "koala_36m": (36_000_000, "CC BY 4.0", "video"),
    "internvid": (400_000_000, "MIT", "video"),
    "lvd_2m": (2_000_000, "research-only (license flag)", "video"),
    "egovid_5m": (5_000_000, "CC BY 4.0", "video"),
    # 3D & embodied
    "open_x_embodiment": (1_000_000, "Apache-2.0", "trajectory"),
    "droid": (76_000, "Apache-2.0", "trajectory"),
    "agibot_world": (100_000, "Apache-2.0 (license flag)", "trajectory"),
    "lerobot": (500_000, "Apache-2.0", "trajectory"),
    "objaverse": (800_000, "CC-BY 4.0 (per-asset)", "3d"),
    # SFT / post-training sources (registered for mixture validation)
    "nemotron_cascade_2_sft": (15_870_000, "NVIDIA OML", "text"),
    "openr1_math_46k": (46_000, "MIT", "text"),
    "mathx_5m": (5_000_000, "Apache-2.0", "text"),
    "mathx_20m": (20_000_000, "Apache-2.0", "text"),
    "nemotron_science_v1": (3_000_000, "CC BY 4.0", "text"),
    "nemotron_sft_competitive_programming_v2": (1_500_000, "NVIDIA OML", "text"),
    "nemotron_sft_multilingual_v1": (2_000_000, "NVIDIA OML", "text"),
    "agent_trove": (1_700_000, "Apache-2.0", "trajectory"),
}

LICENSE_ALLOWLIST = {
    "apache-2.0", "mit", "cc by 4.0", "cc0 / per-source permissive",
    "odc-by", "odc-by (v2.2.0 opt-out compliant)", "nvidia open model license",
    "nvidia oml", "ai2 impact", "cc-by 4.0 (per-asset)",
    "cc by 4.0 (commercial-safe split)", "cc by 4.0 + paralinguistic tags",
}
LICENSE_BLOCKLIST_PREFIX = (
    "research-only", "non-commercial", "nc-",
    # AI2 ImpACT / OLMo: research, non-commercial terms — blocked for
    # commercial-safe mixtures (fail-closed, same as research-only).
    "ai2 impact", "olmo 2.1",
)


@dataclass
class MixtureAudit:
    """Result of validating a blend against licenses and caps."""

    ok: bool = True
    violations: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def require(self, cond: bool, msg: str) -> None:
        if not cond:
            self.ok = False
            self.violations.append(msg)


def audit_blend(
    blend: BlendConfig, strict_commercial: bool = True
) -> MixtureAudit:
    """Verify licenses are commercial-safe, caps respected, registry known.

    FAIL-CLOSED by default (`strict_commercial=True`): an unknown or
    unverified license is a VIOLATION, not a warning — a commercial-safe
    mixture may only contain licenses on the allowlist. Pass
    strict_commercial=False only for research-mode previews that never
    claim commercial safety (and then `ok` still excludes those sources
    from `commercial_safe_sources`).
    """
    audit = MixtureAudit()
    norm = blend.normalized()
    for d in norm.datasets:
        lic = d.license.lower()
        if any(lic.startswith(p) for p in LICENSE_BLOCKLIST_PREFIX):
            audit.require(False, f"{d.name}: blocked license {d.license!r}")
        elif lic == "unknown":
            audit.require(
                not strict_commercial,
                f"{d.name}: license unknown — cannot verify commercial safety "
                "(fail-closed: register the license or remove the source)",
            )
            if not strict_commercial:
                audit.warnings.append(
                    f"{d.name}: license unknown — excluded from commercial use"
                )
        elif lic not in LICENSE_ALLOWLIST:
            audit.require(
                not strict_commercial,
                f"{d.name}: unrecognized license {d.license!r} — not on the "
                "commercial allowlist (fail-closed)",
            )
            if not strict_commercial:
                audit.warnings.append(
                    f"{d.name}: unrecognized license {d.license!r}"
                )
        if d.max_fraction is not None:
            audit.require(
                d.weight <= d.max_fraction + 1e-9,
                f"{d.name}: weight {d.weight:.4f} exceeds cap {d.max_fraction}",
            )
        if d.modality == "text" and not d.requires_decontamination:
            audit.warnings.append(f"{d.name}: decontamination disabled")
    total_tokens = norm.token_budget()
    audit.require(total_tokens > 0, "blend has zero token budget")
    return audit


def commercial_safe_sources(blend: BlendConfig) -> tuple[list[str], list[str]]:
    """Split blend sources into (allowed, blocked) for commercial mixing."""
    allowed: list[str] = []
    blocked: list[str] = []
    for d in blend.normalized().datasets:
        lic = d.license.lower()
        if (
            lic in LICENSE_ALLOWLIST
            and not any(lic.startswith(p) for p in LICENSE_BLOCKLIST_PREFIX)
        ):
            allowed.append(d.name)
        else:
            blocked.append(d.name)
    return allowed, blocked


def dcvlm_mixture(blend: BlendConfig | None = None) -> dict[str, float]:
    """Return the DCVLM-Baseline 70/15/10/5 proportions (or remapped from a
    blend that carries the four `multimodal_*` category tags in meta)."""
    if blend is None:
        return {k: v for k, v, _ in DCVLM_BASELINE}
    mapping = {
        "multimodal_instruction": 0.70,
        "text_only": 0.15,
        "image_caption_pairs": 0.10,
        "interleaved_documents": 0.05,
    }
    out: dict[str, float] = {}
    for d in blend.normalized().datasets:
        tag = (d.meta if isinstance(d.meta, dict) else {}) if hasattr(d, "meta") else {}
        category = tag.get("category") if isinstance(tag, dict) else None
        if category in mapping:
            out[category] = out.get(category, 0.0) + d.weight
    return out or dict(mapping)


def load_dcvlm(path: str | Path) -> dict[str, float]:
    """Load a DCVLM-style mixture config from YAML/JSON and validate it sums to 1."""
    p = Path(path)
    if p.suffix == ".json":
        raw = json.loads(p.read_text(encoding="utf-8"))
    else:
        from data_factory.config import load_yaml_config

        raw = load_yaml_config(p)
    parts = raw.get("mixture", raw)
    total = sum(float(v) for v in parts.values())
    if abs(total - 1.0) > 1e-6:
        raise ValueError(f"DCVLM mixture must sum to 1.0, got {total}")
    return {k: float(v) for k, v in parts.items()}


# ---------------------------------------------------------------------------
# Annealing cooldown schedule: linear ramp from pretrain mix -> anneal mix over
# the final `cooldown_fraction` of training tokens.
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class AnnealSchedule:
    pretrain_blend: BlendConfig
    anneal_blend: BlendConfig
    cooldown_fraction: float = 0.10   # last 10% of tokens

    def blend_at(self, progress: float) -> BlendConfig:
        """progress in [0, 1] over total training tokens."""
        if progress < 1.0 - self.cooldown_fraction:
            return self.pretrain_blend.normalized()
        t = (progress - (1.0 - self.cooldown_fraction)) / self.cooldown_fraction
        t = min(max(t, 0.0), 1.0)
        pre = {d.name: d for d in self.pretrain_blend.normalized().datasets}
        anl = {d.name: d for d in self.anneal_blend.normalized().datasets}
        names = sorted(set(pre) | set(anl))
        merged: list[DatasetSpec] = []
        for n in names:
            a = pre.get(n)
            b = anl.get(n)
            base = b or a
            assert base is not None
            wa = a.weight if a else 0.0
            wb = b.weight if b else 0.0
            merged.append(
                DatasetSpec(
                    name=n,
                    weight=(1 - t) * wa + t * wb,
                    tokens=int(base.tokens),
                    path=base.path,
                    license=base.license,
                    modality=base.modality,
                    requires_decontamination=base.requires_decontamination,
                    max_fraction=base.max_fraction,
                    language=base.language,
                    provenance=base.provenance,
                )
            )
        return BlendConfig(
            name=f"{self.pretrain_blend.name}->anneal@{t:.3f}",
            stage="anneal",
            datasets=tuple(merged),
        ).normalized()


def build_pretrain_blend(yaml_path: str | Path) -> BlendConfig:
    blend = blend_from_yaml(yaml_path)
    audit = audit_blend(blend)
    for w in audit.warnings:
        logger.warning("blend: %s", w)
    if not audit.ok:
        raise ValueError("Blend audit failed: " + "; ".join(audit.violations))
    return blend.normalized()


def speech_audio_mixture() -> dict[str, Any]:
    """Emilia family processed via Emilia-Pipe with license flags."""
    return {
        "processor": "emilia_pipe",
        "splits": {
            "emilia_large": {"hours": 57_000, "license": "CC BY 4.0", "commercial": True},
            "emilia_yodas": {"hours": 56_900, "license": "CC BY 4.0", "commercial": True},
            "emilia_nv": {
                "hours": 113_900,
                "license": "CC BY 4.0",
                "commercial": True,
                "paralinguistic_tags": True,
            },
        },
        "total_hours": 113_900,
        "tokenizer": "speech_tokens_128k",
    }


def video_mixture() -> dict[str, Any]:
    return {
        "datasets": {
            "koala_36m": {"samples": 36_000_000, "license": "CC BY 4.0", "verified": True},
            "internvid": {"samples": 400_000_000, "license": "MIT", "verified": True},
            "lvd_2m": {"samples": 2_000_000, "license": "research-only", "verified": False},
            "egovid_5m": {"samples": 5_000_000, "license": "CC BY 4.0", "verified": True},
        },
        "egocentric_ratio": 0.15,
        "frame_stride": 8,
        "max_frames_per_clip": 32,
    }


def embodied_mixture() -> dict[str, Any]:
    """Robotics trajectories + 3D assets with world-model hooks."""
    return {
        "trajectories": {
            "open_x_embodiment": {"trajectories": 1_000_000, "embodiments": 22,
                                  "license": "Apache-2.0", "verified": True},
            "droid": {"trajectories": 76_000, "license": "Apache-2.0", "verified": True},
            "agibot_world": {"trajectories": 100_000, "license": "Apache-2.0",
                             "verified": True},
            "lerobot": {"trajectories": 500_000, "license": "Apache-2.0", "verified": True},
        },
        "assets": {"objaverse": {"objects": 800_000, "license": "CC-BY 4.0",
                                 "verified": True}},
        "world_model_hooks": [
            "nvidia_cosmos_predict2.5",
            "nvidia_cosmos_3",
            "meta_vjepa2",
            "dreamdojo",
            "openvla",
            "openpi_0_5",
            "isaac_gr00t_n1",
        ],
        "differentiable_physics": ["genesis", "newton", "mujoco"],
    }
