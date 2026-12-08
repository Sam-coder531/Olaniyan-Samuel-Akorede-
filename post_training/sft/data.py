"""SFT data loaders and formatters for verified chain-of-thought datasets.

Supported sources (streamed as JSONL with schema normalization):
  * Nemotron-Cascade-2-SFT-Data       (15.87M samples)
  * OpenR1-Math-46k-8192
  * MathX-5M / MathX-20M
  * Nemotron-Science-v1               (CC BY 4.0)
  * Nemotron-SFT-Competitive-Programming-v2
  * Nemotron-SFT-Multilingual-v1
  * AgentTrove                        (1.7M agentic samples)

Each source maps into a common chat-format example with a provenance tag
used by decontamination audits.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator

logger = logging.getLogger(__name__)


@dataclass
class SFTExample:
    messages: list[dict[str, str]]
    source: str
    tags: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    def to_chat(self) -> str:
        """Render to a flat chat string (Qwen/Llama chat template compatible)."""
        parts = []
        for m in self.messages:
            role = m["role"].upper()
            parts.append(f"{role}: {m['content']}")
        parts.append("ASSISTANT:")
        return "\n".join(parts)


# Source registry: name -> (path key, field mapping, tags)
SOURCE_REGISTRY: dict[str, dict[str, Any]] = {
    "nemotron_cascade_2_sft": {
        "default_path": "data/sft/nemotron_cascade_2_sft.jsonl",
        "system_role": True,
        "tags": ["verified_cot", "cascade"],
        "instruction_key": "instruction",
        "response_key": "response",
        "context_key": "context",
    },
    "openr1_math_46k": {
        "default_path": "data/sft/openr1_math_46k_8192.jsonl",
        "system_role": True,
        "tags": ["math", "verified_cot"],
        "instruction_key": "question",
        "response_key": "answer",
        "context_key": None,
    },
    "mathx_5m": {
        "default_path": "data/sft/mathx_5m.jsonl",
        "tags": ["math"],
        "instruction_key": "problem",
        "response_key": "solution",
        "context_key": None,
    },
    "mathx_20m": {
        "default_path": "data/sft/mathx_20m.jsonl",
        "tags": ["math"],
        "instruction_key": "problem",
        "response_key": "solution",
        "context_key": None,
    },
    "nemotron_science_v1": {
        "default_path": "data/sft/nemotron_science_v1.jsonl",
        "tags": ["science", "cc_by_4_0"],
        "instruction_key": "question",
        "response_key": "answer",
        "context_key": "context",
    },
    "nemotron_sft_competitive_programming_v2": {
        "default_path": "data/sft/competitive_programming_v2.jsonl",
        "tags": ["code", "competitive"],
        "instruction_key": "question",
        "response_key": "response",
        "context_key": None,
    },
    "nemotron_sft_multilingual_v1": {
        "default_path": "data/sft/multilingual_v1.jsonl",
        "tags": ["multilingual"],
        "instruction_key": "prompt",
        "response_key": "completion",
        "context_key": None,
    },
    "agent_trove": {
        "default_path": "data/sft/agent_trove.jsonl",
        "tags": ["agentic", "multi_turn"],
        "instruction_key": "observation",
        "response_key": "action",
        "context_key": "thought",
        "trajectory_key": "messages",
    },
}


def normalize_record(name: str, raw: dict[str, Any]) -> SFTExample | None:
    """Map a raw source record into a canonical SFTExample."""
    spec = SOURCE_REGISTRY[name]
    # AgentTrove ships ready-made message lists.
    if spec.get("trajectory_key") and isinstance(raw.get("messages"), list):
        messages = [
            {"role": m.get("role", "user"), "content": str(m.get("content", ""))}
            for m in raw["messages"]
            if isinstance(m, dict)
        ]
        if len(messages) < 2:
            return None
        return SFTExample(messages=messages, source=name, tags=list(spec["tags"]),
                          meta={"id": raw.get("id")})

    instruction = raw.get(spec["instruction_key"])
    response = raw.get(spec["response_key"])
    if not isinstance(instruction, str) or not isinstance(response, str):
        return None
    if not instruction.strip() or not response.strip():
        return None

    messages: list[dict[str, str]] = []
    if spec.get("system_role"):
        messages.append({"role": "system", "content": str(raw.get("system", "You are a careful, helpful assistant."))})
    ctx_key = spec.get("context_key")
    if ctx_key and isinstance(raw.get(ctx_key), str) and raw[ctx_key].strip():
        messages.append({"role": "user", "content": f"{raw[ctx_key]}\n\n{instruction}"})
    else:
        messages.append({"role": "user", "content": instruction})
    messages.append({"role": "assistant", "content": response})
    return SFTExample(
        messages=messages,
        source=name,
        tags=list(spec["tags"]),
        meta={"id": raw.get("id"), "lang": raw.get("language")},
    )


def stream_source(
    name: str, path: str | Path | None = None, limit: int | None = None
) -> Iterator[SFTExample]:
    """Stream + normalize one SFT source; skips malformed records."""
    if name not in SOURCE_REGISTRY:
        raise KeyError(f"Unknown SFT source {name!r}; known: {sorted(SOURCE_REGISTRY)}")
    p = Path(path or SOURCE_REGISTRY[name]["default_path"])
    if not p.exists():
        logger.warning("SFT source file missing: %s (skipping)", p)
        return
    seen = 0
    with open(p, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError:
                continue
            ex = normalize_record(name, raw)
            if ex is None:
                continue
            yield ex
            seen += 1
            if limit is not None and seen >= limit:
                return


def stream_mixture(
    sources: Iterable[str],
    ratios: dict[str, float] | None = None,
    limits: dict[str, int] | None = None,
) -> Iterator[SFTExample]:
    """Round-robin mixture over sources with optional per-source ratios."""
    sources = list(sources)
    ratios = ratios or {s: 1.0 for s in sources}
    limits = limits or {}
    active = {s: stream_source(s, limit=limits.get(s)) for s in sources}
    weights = {s: ratios.get(s, 1.0) for s in sources}
    total = sum(weights.values()) or 1.0
    quotas = {s: max(int(weights[s] / total * 10_000), 1) for s in sources}
    emitted = {s: 0 for s in sources}
    open_iter = dict(active)
    while open_iter:
        for s in list(open_iter):
            if emitted[s] >= quotas[s]:
                open_iter.pop(s, None)
                continue
            try:
                ex = next(open_iter[s])
            except StopIteration:
                open_iter.pop(s, None)
                continue
            emitted[s] += 1
            yield ex


def write_jsonl(examples: Iterable[SFTExample], path: str | Path) -> int:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with open(p, "w", encoding="utf-8") as fh:
        for ex in examples:
            fh.write(
                json.dumps(
                    {"messages": ex.messages, "source": ex.source,
                     "tags": ex.tags, "meta": ex.meta},
                    ensure_ascii=False,
                )
                + "\n"
            )
            n += 1
    return n


def load_jsonl(path: str | Path) -> Iterator[SFTExample]:
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError:
                continue
            yield SFTExample(
                messages=raw.get("messages", []),
                source=raw.get("source", "unknown"),
                tags=raw.get("tags", []),
                meta=raw.get("meta", {}),
            )


def validate_example(ex: SFTExample, max_tokens: int = 8192) -> tuple[bool, str]:
    """Schema + length gate: at least one user/assistant pair; rough token
    estimate (chars/4) under max_tokens."""
    roles = [m["role"] for m in ex.messages]
    if "user" not in roles or "assistant" not in roles:
        return False, "missing user/assistant pair"
    if roles[-1] != "assistant":
        return False, "must end with assistant turn"
    approx_tokens = sum(len(m["content"]) for m in ex.messages) // 4
    if approx_tokens > max_tokens:
        return False, f"too long: ~{approx_tokens} tokens > {max_tokens}"
    return True, "ok"
