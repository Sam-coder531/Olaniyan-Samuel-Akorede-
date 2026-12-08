"""FoundationModel: the top-level independently-initialized model.

Wraps the hybrid backbone (Transformer + MLA + MoE + Mamba-2 + MTP) with:
  * weight tying (configurable)
  * gradient checkpointing
  * autoregressive generation with KV-cache
  * next-token loss computation (token-level aggregation)
  * configuration serialization / hashing
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import torch
import torch.nn as nn
import torch.nn.functional as F

from models.config import ModelConfig
from models.layers.hybrid import Backbone


class FoundationModel(nn.Module):
    """Independent foundation model (MODE A). Constructed from random init
    via models.registry.build_independent_model — never loads weights."""

    def __init__(self, cfg: ModelConfig, tokenizer: Any = None):
        super().__init__()
        self.cfg = cfg
        self.num_layers = cfg.num_layers
        self.tokenizer = tokenizer
        self.gradient_checkpointing = False
        self.backbone = Backbone(cfg)
        # Weight tying: share embedding table with LM head
        self.tie_word_embeddings = True
        if self.tie_word_embeddings:
            self.backbone.lm_head.weight = self.backbone.embed.table.weight
        self.apply(self._final_init)

    @staticmethod
    def _final_init(module: nn.Module) -> None:
        # placeholder for per-module post-construction hooks; actual random
        # init is performed by models.initialization.initialize_model
        return

    # -- config -------------------------------------------------------------
    def config_dict(self) -> dict[str, Any]:
        d = asdict(self.cfg)
        d["tie_word_embeddings"] = self.tie_word_embeddings
        return d

    def config_hash(self) -> str:
        blob = json.dumps(self.config_dict(), sort_keys=True, default=str)
        return hashlib.sha256(blob.encode()).hexdigest()[:16]

    # -- forward ------------------------------------------------------------
    def forward(
        self,
        input_ids: torch.Tensor,
        labels: torch.Tensor | None = None,
        attention_mask: torch.Tensor | None = None,
        mtp_targets: torch.Tensor | None = None,
        kv_caches: list | None = None,
        positions: torch.Tensor | None = None,
        return_caches: bool = False,
    ) -> dict[str, Any]:
        out = self.backbone(
            input_ids,
            positions=positions,
            kv_caches=kv_caches,
            mtp_targets=mtp_targets,
            return_caches=return_caches,
        )
        logits = out["logits"]
        result: dict[str, Any] = {
            "logits": logits,
            "aux_loss": out["aux_loss"],
        }
        if "mtp_loss" in out:
            result["mtp_loss"] = out["mtp_loss"]
        if return_caches:
            result["kv_caches"] = out["kv_caches"]

        if labels is not None:
            loss, metrics = self.compute_lm_loss(
                logits, labels, attention_mask, out
            )
            result["loss"] = loss
            result["metrics"] = metrics
        return result

    def compute_lm_loss(
        self,
        logits: torch.Tensor,
        labels: torch.Tensor,
        attention_mask: torch.Tensor | None,
        backbone_out: dict[str, Any] | None = None,
    ) -> tuple[torch.Tensor, dict[str, float]]:
        """Next-token cross-entropy with TOKEN-LEVEL aggregation:
        sum(ce * mask) / sum(mask) — never mean-over-sequences.

        Supports both layouts:
          * aligned:   logits.shape[1] == labels.shape[1]  (already shifted
                       by models.pretraining.shift_batch)
          * one-ahead: logits.shape[1] == labels.shape[1] + 1 (logits over
                       the full sequence; internally shifted here)
        """
        if logits.shape[1] == labels.shape[1]:
            shift_logits, shift_labels = logits, labels
            mask_offset = labels.shape[1]          # take last L of mask
        elif logits.shape[1] == labels.shape[1] + 1:
            shift_logits = logits[:, :-1, :]
            shift_labels = labels
            mask_offset = labels.shape[1]
        else:
            raise ValueError(
                f"logits length {logits.shape[1]} incompatible with labels "
                f"length {labels.shape[1]}"
            )
        shift_logits = shift_logits.contiguous()
        shift_labels = shift_labels.contiguous()
        vocab = shift_logits.shape[-1]
        token_ce = F.cross_entropy(
            shift_logits.view(-1, vocab),
            shift_labels.view(-1),
            ignore_index=-100,
            reduction="none",
        ).view(shift_labels.shape)
        if attention_mask is not None and attention_mask.shape[1] >= mask_offset:
            mask = attention_mask[:, -mask_offset:].contiguous().to(token_ce.dtype)
        else:
            mask = (shift_labels != -100).to(token_ce.dtype)
        denom = mask.sum().clamp(min=1.0)
        loss = (token_ce * mask).sum() / denom
        if backbone_out is not None:
            loss = loss + backbone_out.get(
                "aux_loss", torch.zeros((), device=loss.device)
            )
            if "mtp_loss" in backbone_out:
                loss = loss + backbone_out["mtp_loss"]
        with torch.no_grad():
            ppl = torch.exp(loss.clamp(max=20.0))
        metrics = {
            "loss": float(loss.detach()),
            "perplexity": float(ppl),
            "tokens": float(denom),
        }
        return loss, metrics

    def gradient_checkpointing_(self, enabled: bool = True) -> None:
        self.gradient_checkpointing = enabled
        self.backbone.gradient_checkpointing = enabled

    # -- generation ---------------------------------------------------------
    @torch.no_grad()
    def generate(
        self,
        input_ids: torch.Tensor,
        max_new_tokens: int = 32,
        temperature: float = 0.0,
        top_k: int = 0,
        eos_id: int | None = None,
    ) -> torch.Tensor:
        """Autoregressive decode with KV-cache. temperature=0 -> greedy."""
        self.eval()
        caches: list | None = None
        positions: torch.Tensor | None = None
        generated = input_ids
        cur = input_ids
        for _ in range(max_new_tokens):
            out = self.forward(
                cur,
                kv_caches=caches,
                positions=positions,
                return_caches=True,
            )
            caches = out["kv_caches"]
            logits = out["logits"][:, -1, :]
            if temperature and temperature > 0:
                logits = logits / temperature
                if top_k > 0:
                    kth = torch.topk(logits, min(top_k, logits.shape[-1])).values
                    logits = logits.masked_fill(
                        logits < kth[:, [-1]], float("-inf")
                    )
                probs = F.softmax(logits, dim=-1)
                nxt = torch.multinomial(probs, num_samples=1)
            else:
                nxt = logits.argmax(dim=-1, keepdim=True)
            generated = torch.cat([generated, nxt], dim=1)
            if eos_id is not None and (nxt == eos_id).all():
                break
            cur = nxt
            start = input_ids.shape[1]
            positions = torch.arange(
                start + generated.shape[1] - 1,
                start + generated.shape[1],
                device=input_ids.device,
            )
        return generated

    def num_parameters(self, trainable_only: bool = False) -> int:
        return sum(
            p.numel() for p in self.parameters()
            if p.requires_grad or not trainable_only
        )


def load_foundation_from_checkpoint(
    ckpt_dir: str,
    strict_verify: bool = True,
) -> tuple[FoundationModel, dict[str, Any]]:
    """Rebuild a FoundationModel from a saved config + verify + load weights."""
    from models.checkpoint import CheckpointManager
    from models.config import ModelConfig

    manager = CheckpointManager(ckpt_dir)
    # resolve latest inside directory structure: ckpt_dir may be the root
    cfg_path = None
    for candidate in sorted(Path(ckpt_dir).glob("*/config.json")):
        cfg_path = candidate
    if cfg_path is None:
        cfg_path = Path(ckpt_dir) / "config.json"
    cfg_raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    cfg = ModelConfig.from_dict(dict(cfg_raw))
    model = FoundationModel(cfg)
    state = manager.load(model, strict_verify=strict_verify)
    model.eval()
    return model, state
