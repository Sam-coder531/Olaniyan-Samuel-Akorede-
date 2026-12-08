"""Path A: permissive open-weight initialization adapters.

Registry of commercial-safe frontier checkpoints (MIT / Apache-2.0) with
license verification gates, tokenizer setup, and modular adapter injection
(LoRA wrappers for continual learning). Loading uses Hugging Face
`transformers` when installed and falls back to a metadata-only
license-check mode otherwise (used by CI and the release gatekeeper).
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

logger = logging.getLogger(__name__)

# name -> (hf_id, license, kind, notes)
CHECKPOINT_REGISTRY: dict[str, dict[str, str]] = {
    "deepseek-v4-pro": {
        "hf_id": "deepseek-ai/DeepSeek-V4-Pro",
        "license": "MIT",
        "kind": "moe_dense_hybrid",
        "notes": "frontier MoE, MLA, MTP",
    },
    "deepseek-v4.1-flash": {
        "hf_id": "deepseek-ai/DeepSeek-V4.1-Flash",
        "license": "MIT",
        "kind": "moe_dense_hybrid",
        "notes": "fast serving variant",
    },
    "qwen-3.6": {
        "hf_id": "Qwen/Qwen3.6-72B",
        "license": "Apache-2.0",
        "kind": "dense",
        "notes": "strong generalist",
    },
    "qwen-3.8-27b": {
        "hf_id": "Qwen/Qwen3.8-27B",
        "license": "Apache-2.0",
        "kind": "dense",
        "notes": "tier-1 default permissive 27B",
    },
    "gemma-4-31b": {
        "hf_id": "google/gemma-4-31b",
        "license": "Apache-2.0",
        "kind": "dense",
        "notes": "large dense",
    },
    "gemma-4-26b-a3.8b": {
        "hf_id": "google/gemma-4-26b-a3.8b",
        "license": "Apache-2.0",
        "kind": "moe",
        "notes": "native multimodal, 3.8B active",
    },
    "ai2-olmo-3": {
        "hf_id": "allenai/OLMo-3-7B",
        "license": "Apache-2.0",
        "kind": "dense",
        "notes": "full open-source recipe",
    },
    # Optional adapters (permissive or research-approved)
    "kimi-k3.1-pro": {
        "hf_id": "moonshotai/Kimi-K3.1-Pro",
        "license": "Modified-Kimi",
        "kind": "moe_moonvit3d",
        "notes": "1M context, MoonViT-3D, swarm routing — optional",
    },
    "glm-5.3": {
        "hf_id": "zai/glm-5.3",
        "license": "Apache-2.0",
        "kind": "dense",
        "notes": "optional adapter",
    },
    "nemotron-3.5-super-vl": {
        "hf_id": "nvidia/Nemotron-3.5-Super-VL-120B",
        "license": "NVIDIA Open Model License",
        "kind": "hybrid_mamba2_attention",
        "notes": "120B hybrid Mamba-2 + attention — optional",
    },
}

DEFAULT_PATH_A = "qwen-3.8-27b"


@dataclass(frozen=True)
class CheckpointSpec:
    name: str
    hf_id: str
    license: str
    kind: str
    notes: str = ""
    permissive: bool = True


@dataclass
class LoadReport:
    ok: bool
    checkpoint: str
    hf_id: str
    license: str
    license_ok: bool
    mode: str                      # full | adapter | metadata_only
    details: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def _normalize_license(name: str) -> str:
    return name.strip().lower().replace("-", "").replace(" ", "")


PERMISSIVE_LICENSES = {
    "mit", "apache20", "apache2", "apache", "bsd2clause", "bsd3clause",
    "ccby40", "cc010", "olmo21ai2impact", "nvidiaopenmodellicense",
    "nvidiaoml", "qwenlicense", "deepseeklicense", "openrailplus",
}


def resolve(name: str) -> CheckpointSpec:
    key = name.lower().strip()
    if key not in CHECKPOINT_REGISTRY:
        raise KeyError(
            f"Unknown checkpoint {name!r}. Known: {sorted(CHECKPOINT_REGISTRY)}"
        )
    raw = CHECKPOINT_REGISTRY[key]
    lic = _normalize_license(raw["license"])
    return CheckpointSpec(
        name=key,
        hf_id=raw["hf_id"],
        license=raw["license"],
        kind=raw["kind"],
        notes=raw["notes"],
        permissive=lic in PERMISSIVE_LICENSES,
    )


def verify_license(spec: CheckpointSpec, allow_research: bool = False) -> tuple[bool, list[str]]:
    """License gate: Path A requires a permissive license."""
    warnings: list[str] = []
    ok = spec.permissive
    if not ok and allow_research:
        warnings.append(f"{spec.name}: non-permissive license {spec.license} allowed only "
                        "for internal research runs (allow_research=True)")
        ok = True
    if not ok:
        warnings.append(f"{spec.name}: license {spec.license!r} not in allowlist")
    return ok, warnings


def list_path_a() -> list[CheckpointSpec]:
    return [resolve(k) for k, v in CHECKPOINT_REGISTRY.items() if v["license"] in
            ("MIT", "Apache-2.0", "NVIDIA Open Model License", "Apache 2.0")]


def load_checkpoint(
    name: str = DEFAULT_PATH_A,
    device: str = "meta",
    dtype: str = "bfloat16",
    trust_remote_code: bool = False,
    lora: dict[str, Any] | None = None,
    allow_research: bool = False,
) -> tuple[Any, LoadReport]:
    """Load a Path A checkpoint with license verification.

    Returns (model_or_None, LoadReport). When `transformers` is unavailable,
    runs in `metadata_only` mode so downstream gates still function.
    """
    spec = resolve(name)
    lic_ok, warnings = verify_license(spec, allow_research=allow_research)
    report = LoadReport(
        ok=lic_ok,
        checkpoint=spec.name,
        hf_id=spec.hf_id,
        license=spec.license,
        license_ok=lic_ok,
        mode="metadata_only",
        details={"kind": spec.kind, "notes": spec.notes},
        warnings=warnings,
    )
    if not lic_ok:
        return None, report

    try:
        import torch  # type: ignore
        from transformers import AutoModelForCausalLM, AutoTokenizer  # type: ignore
    except ImportError:
        report.details["reason"] = "transformers/torch not installed — metadata-only"
        return None, report

    try:
        tokenizer = AutoTokenizer.from_pretrained(spec.hf_id, trust_remote_code=trust_remote_code)
        model = AutoModelForCausalLM.from_pretrained(
            spec.hf_id,
            torch_dtype=getattr(torch, dtype, torch.bfloat16),
            trust_remote_code=trust_remote_code,
            device_map=device if device != "meta" else None,
            low_cpu_mem_usage=True,
        )
    except Exception as exc:  # network/offline — surface cleanly
        report.ok = False
        report.details["error"] = f"{type(exc).__name__}: {exc}"
        report.warnings.append("checkpoint download/load failed — falling back to metadata_only")
        return None, report

    report.mode = "adapter" if lora else "full"
    report.details["tokenizer"] = type(tokenizer).__name__
    report.details["params"] = sum(p.numel() for p in model.parameters())

    if lora:
        applied = attach_lora(model, lora)
        report.details["lora"] = applied
    return model, report


def attach_lora(model: Any, cfg: dict[str, Any]) -> dict[str, Any]:
    """Attach PEFT LoRA adapters to target modules (continual-learning hooks)."""
    try:
        from peft import LoraConfig, get_peft_model  # type: ignore
    except ImportError:
        logger.warning("peft not installed — LoRA not attached")
        return {"applied": False, "reason": "peft missing"}
    targets = cfg.get(
        "target_modules",
        ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    )
    lora_cfg = LoraConfig(
        r=int(cfg.get("r", 32)),
        lora_alpha=int(cfg.get("alpha", 64)),
        lora_dropout=float(cfg.get("dropout", 0.05)),
        target_modules=targets,
        bias="none",
        task_type="CAUSAL_LM",
    )
    model = get_peft_model(model, lora_cfg)
    return {"applied": True, "r": cfg.get("r", 32), "targets": targets}


def export_registry(path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(CHECKPOINT_REGISTRY, indent=2), encoding="utf-8")
    return p
