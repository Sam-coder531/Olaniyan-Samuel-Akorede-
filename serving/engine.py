"""Inference engine abstraction over SGLang and vLLM.

Serves quantized/FP8/MXFP8 models with speculative decoding (SpecScale /
self-speculative drafting). Exposes a uniform `EngineClient` used by the
test-time controllers; supports OpenAI-compatible HTTP endpoints and an
in-process mock for tests.
"""

from __future__ import annotations

import json
import logging
import os
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Sequence

logger = logging.getLogger(__name__)


@dataclass
class Completion:
    text: str
    token_ids: list[int] = field(default_factory=list)
    logprobs: list[float] = field(default_factory=list)
    finish_reason: str = "stop"
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class EngineStats:
    requests: int = 0
    tokens_generated: int = 0
    seconds: float = 0.0
    speculative_accepted: int = 0
    speculative_proposed: int = 0

    @property
    def tokens_per_s(self) -> float:
        return self.tokens_generated / max(self.seconds, 1e-9)

    @property
    def acceptance_rate(self) -> float:
        return self.speculative_accepted / max(self.speculative_proposed, 1)

    def to_dict(self) -> dict[str, Any]:
        return {
            "requests": self.requests,
            "tokens_generated": self.tokens_generated,
            "tokens_per_s": round(self.tokens_per_s, 1),
            "spec_acceptance": round(self.acceptance_rate, 4),
        }


class EngineClient(ABC):
    """Uniform completion interface for test-time controllers."""

    def __init__(self) -> None:
        self.stats = EngineStats()

    @abstractmethod
    def complete(
        self,
        prompt: str,
        max_tokens: int = 1024,
        temperature: float = 0.7,
        n: int = 1,
        stop: Sequence[str] | None = None,
        logprobs: bool = False,
        extra: dict[str, Any] | None = None,
    ) -> list[Completion]: ...

    def health(self) -> bool:
        return True


class OpenAIEngine(EngineClient):
    """HTTP client for vLLM / SGLang OpenAI-compatible servers."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000/v1",
        model: str = "frontier",
        api_key: str | None = None,
        timeout: float = 300.0,
        speculative: dict[str, Any] | None = None,
    ):
        super().__init__()
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key or os.environ.get("FRONTIER_LLM_API_KEY", "none")
        self.timeout = timeout
        self.speculative = speculative or {}

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"}

    def complete(
        self,
        prompt: str,
        max_tokens: int = 1024,
        temperature: float = 0.7,
        n: int = 1,
        stop: Sequence[str] | None = None,
        logprobs: bool = False,
        extra: dict[str, Any] | None = None,
    ) -> list[Completion]:
        import requests

        payload: dict[str, Any] = {
            "model": self.model,
            "prompt": prompt,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "n": n,
            "logprobs": 1 if logprobs else None,
        }
        if stop:
            payload["stop"] = list(stop)
        if self.speculative.get("enabled"):
            # SpecScale / self-speculative knobs (engine-specific passthrough)
            payload.update(
                {
                    "speculative_num_steps": int(self.speculative.get("draft_tokens", 5)),
                    "speculative_eagle_topk": 1,
                    "num_speculative_tokens": int(self.speculative.get("draft_tokens", 5)),
                }
            )
        if extra:
            payload.update(extra)
        t0 = time.time()
        resp = requests.post(
            f"{self.base_url}/completions",
            json=payload,
            headers=self._headers(),
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        out: list[Completion] = []
        for choice in data["choices"]:
            lp = choice.get("logprobs") or {}
            token_lps = lp.get("token_logprobs") or []
            out.append(
                Completion(
                    text=choice["text"],
                    logprobs=[float(x) for x in token_lps if x is not None],
                    finish_reason=choice.get("finish_reason", "stop"),
                    meta={"usage": data.get("usage", {})},
                )
            )
        self.stats.requests += 1
        self.stats.tokens_generated += data.get("usage", {}).get("completion_tokens", 0) * n
        self.stats.seconds += time.time() - t0
        if self.speculative.get("enabled"):
            # Engines report acceptance in usage when available.
            usage = data.get("usage", {})
            acc = usage.get("speculative_accepted_tokens", 0)
            prop = usage.get("speculative_proposed_tokens", 0)
            if prop:
                self.stats.speculative_accepted += acc
                self.stats.speculative_proposed += prop
        return out

    def health(self) -> bool:
        try:
            import requests

            return requests.get(f"{self.base_url}/models", timeout=5).ok
        except Exception:
            return False


class MockEngine(EngineClient):
    """Deterministic engine for tests and offline dry-runs."""

    def __init__(self, responses: Sequence[str] | None = None, delay_s: float = 0.0):
        super().__init__()
        self.responses = list(
            responses
            or [
                "Let me think step by step. The answer is 42.",
                "Reasoning: 2 + 2 = 4. Final answer: 4.",
                "I will use the tool. Result: success.",
            ]
        )
        self.delay_s = delay_s
        self.i = 0

    def complete(
        self,
        prompt: str,
        max_tokens: int = 1024,
        temperature: float = 0.7,
        n: int = 1,
        stop: Sequence[str] | None = None,
        logprobs: bool = False,
        extra: dict[str, Any] | None = None,
    ) -> list[Completion]:
        if self.delay_s:
            time.sleep(self.delay_s)
        out = []
        for k in range(n):
            text = self.responses[(self.i + k) % len(self.responses)]
            if temperature == 0.0:
                text = self.responses[0]
            out.append(
                Completion(
                    text=text,
                    token_ids=list(range(min(len(text.split()), max_tokens))),
                    logprobs=[-0.1] * min(len(text.split()), max_tokens),
                    finish_reason="length" if len(text.split()) >= max_tokens else "stop",
                )
            )
        self.i += n
        self.stats.requests += 1
        self.stats.tokens_generated += sum(len(c.token_ids) for c in out)
        self.stats.seconds += 0.001
        return out


def build_engine(cfg: dict[str, Any]) -> EngineClient:
    """Instantiate from a tier YAML `inference:` block."""
    backend = cfg.get("engine", "vllm")
    if cfg.get("mock", False) or os.environ.get("FRONTIER_MOCK_ENGINE") == "1":
        return MockEngine()
    base_url = cfg.get(
        "base_url",
        "http://127.0.0.1:8000/v1" if backend == "vllm" else "http://127.0.0.1:30000/v1",
    )
    return OpenAIEngine(
        base_url=base_url,
        model=cfg.get("model", "frontier"),
        speculative=cfg.get("speculative"),
    )


def launch_sglang(
    model: str,
    quantization: str = "fp8",
    context_len: int = 32768,
    tp: int = 1,
    port: int = 30000,
    speculative: dict[str, Any] | None = None,
) -> list[str]:
    """Return the SGLang server argv (run under nohup / container entrypoint)."""
    argv = [
        "python", "-m", "sglang.launch_server",
        "--model-path", model,
        "--port", str(port),
        "--context-length", str(context_len),
        "--tp", str(tp),
        "--mem-fraction-static", "0.85",
    ]
    if quantization in ("fp8", "mxfp8"):
        argv += ["--quantization", quantization]
    if speculative and speculative.get("enabled"):
        argv += [
            "--speculative-algorithm", "EAGLE",
            "--speculative-num-steps", str(speculative.get("draft_tokens", 5)),
            "--speculative-eagle-topk", "1",
        ]
    return argv


def launch_vllm(
    model: str,
    quantization: str = "fp8",
    context_len: int = 32768,
    tp: int = 1,
    port: int = 8000,
    speculative: dict[str, Any] | None = None,
) -> list[str]:
    """Return the vLLM server argv."""
    argv = [
        "python", "-m", "vllm.entrypoints.openai.api_server",
        "--model", model,
        "--port", str(port),
        "--max-model-len", str(context_len),
        "--tensor-parallel-size", str(tp),
        "--gpu-memory-utilization", "0.9",
    ]
    if quantization in ("fp8", "mxfp8"):
        argv += ["--kv-cache-dtype", "fp8"]
        if quantization == "fp8":
            argv += ["--quantization", "fp8"]
    if speculative and speculative.get("enabled"):
        argv += [
            "--speculative-config",
            json.dumps({
                "method": speculative.get("method", "specscale"),
                "num_speculative_tokens": int(speculative.get("draft_tokens", 5)),
            }),
        ]
    return argv
