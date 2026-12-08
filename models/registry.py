"""Model registry: MODE A (independent, primary) vs MODE B (baselines).

Enforcement contract
--------------------
* ``build_independent_model`` is the ONLY default construction path. It
  random-initializes parameters, never touches the network, and accepts no
  pretrained checkpoint id.
* Selecting a pretrained external checkpoint requires the explicit
  ``baseline`` API (Mode B) and is rejected outright in independent mode —
  ``IndependentModeError`` is raised even if a pretrained id sneaks into a
  config marked ``mode: independent``.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

MODE_INDEPENDENT = "independent"
MODE_BASELINE = "baseline"


class IndependentModeError(RuntimeError):
    """Raised when a pretrained/external checkpoint is selected while the
    configuration requests the independent (Mode A) operating mode."""


# Known external pretrained identifiers — never valid in Mode A.
PRETRAINED_PATTERNS = (
    "openai/", "anthropic/", "google/", "gemini", "deepseek-ai/",
    "Qwen/", "qwen", "meta-llama", "llama-3", "llama-2", "mistralai/",
    "google/gemma", "allenai/OLMo", "hf/", "huggingface.co/",
    "TheBloke", "NousResearch", "togethercomputer",
)


def looks_pretrained(checkpoint_id: str | None) -> bool:
    if not checkpoint_id:
        return False
    low = checkpoint_id.lower()
    if low in ("", "none", "null", "random", "scratch"):
        return False
    return any(pat.lower() in low or low.startswith(pat.lower())
               for pat in PRETRAINED_PATTERNS)


@dataclass
class ModelSpec:
    """A construction request for the registry."""

    config: dict[str, Any]
    mode: str = MODE_INDEPENDENT
    checkpoint: str | None = None     # only valid in MODE_BASELINE
    seed: int = 0


def validate_spec(spec: ModelSpec) -> ModelSpec:
    """Fail-closed validation of a construction request."""
    if spec.mode == MODE_INDEPENDENT:
        if spec.checkpoint:
            raise IndependentModeError(
                "Independent mode (MODE A) refuses pretrained checkpoint "
                f"{spec.checkpoint!r}. Remove `checkpoint` or explicitly "
                "switch to mode='baseline' (MODE B) for research baselines."
            )
        for key in ("checkpoint", "pretrained", "base_model", "model_id"):
            if key in spec.config:
                raise IndependentModeError(
                    f"Independent mode config contains `{key}`="
                    f"{spec.config[key]!r} — pretrained weights are forbidden "
                    "in MODE A."
                )
    elif spec.mode == MODE_BASELINE:
        if not spec.checkpoint and not looks_pretrained(spec.config.get("checkpoint")):
            raise ValueError(
                "MODE B (baseline) requires an explicit external checkpoint id"
            )
        logger.warning(
            "MODE B research baseline selected: %s — this model is NOT the "
            "independent foundation model and must not be used as its "
            "default initialization.", spec.checkpoint or spec.config.get("checkpoint"),
        )
    else:
        raise ValueError(f"unknown mode {spec.mode!r}")
    return spec


def build_independent_model(
    config: dict[str, Any] | None = None,
    seed: int = 0,
    tokenizer: Any = None,
) -> tuple[Any, dict[str, Any]]:
    """MODE A: construct the foundation model from random initialization.

    Returns (model, report). The report contains init seed, parameter
    count, and an explicit `pretrained: false` attestation.
    """
    spec = ModelSpec(config=dict(config or {}), mode=MODE_INDEPENDENT, seed=seed)
    validate_spec(spec)

    from models.config import ModelConfig, build_model_config
    from models.initialization import (
        count_parameters,
        count_parameters_by_group,
        initialize_model,
    )
    from models.model import FoundationModel

    cfg = build_model_config(spec.config) if spec.config else ModelConfig(
        hidden_size=128, num_layers=4, num_attention_heads=4,
        ffn_hidden_size=256, vocab_size=4096, max_seq_len=512,
    )
    model = FoundationModel(cfg, tokenizer=tokenizer)
    init_report = initialize_model(model, seed=seed, num_layers=cfg.num_layers)

    report = {
        "mode": MODE_INDEPENDENT,
        "pretrained": False,
        "seed": seed,
        "parameters": count_parameters(model),
        "parameters_by_group": count_parameters_by_group(model),
        "init": init_report,
        "config_hash": model.config_hash(),
    }
    logger.info(
        "MODE A independent model built: %.2fM params, seed=%d, pretrained=False",
        report["parameters"] / 1e6, seed,
    )
    return model, report


def build_baseline_model(
    checkpoint: str,
    config: dict[str, Any] | None = None,
) -> tuple[Any, dict[str, Any]]:
    """MODE B: optional research baseline (explicit opt-in only)."""
    spec = ModelSpec(config=dict(config or {}), mode=MODE_BASELINE,
                     checkpoint=checkpoint)
    validate_spec(spec)

    from models.adapters import load_checkpoint  # lazy: avoids import cycle

    model, load_report = load_checkpoint(checkpoint)
    report = {
        "mode": MODE_BASELINE,
        "pretrained": True,
        "checkpoint": checkpoint,
        "research_baseline_only": True,
        "load_report": {
            "ok": load_report.ok,
            "license": load_report.license,
            "mode": load_report.mode,
        },
    }
    return model, report


def build_from_config(config: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
    """Dispatch based on config['mode']; defaults to MODE A."""
    mode = config.get("mode", MODE_INDEPENDENT)
    if mode == MODE_INDEPENDENT:
        return build_independent_model(
            config=config.get("model", config),
            seed=int(config.get("seed", 0)),
            tokenizer=config.get("tokenizer"),
        )
    if mode == MODE_BASELINE:
        ckpt = config.get("checkpoint")
        if not ckpt:
            raise IndependentModeError("baseline mode requires `checkpoint`")
        return build_baseline_model(ckpt, config.get("model"))
    raise ValueError(f"unknown mode {mode!r}")


def register_model_card(path: str | Path, card: dict[str, Any]) -> Path:
    """Persist a model card attesting independence + provenance."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    required = {"name", "mode", "parameters", "initialized_from", "seed"}
    missing = required - set(card)
    if missing:
        raise ValueError(f"model card missing fields: {sorted(missing)}")
    if card["mode"] == MODE_INDEPENDENT and card["initialized_from"] not in (
        "random", "random_uniform", "our_own_checkpoint",
    ):
        raise IndependentModeError(
            "independent model card must attest initialized_from=random "
            f"(got {card['initialized_from']!r})"
        )
    p.write_text(json.dumps(card, indent=2), encoding="utf-8")
    return p
