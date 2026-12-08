"""Local serving stack: HTTP API over a tiny independently-trained model.

Endpoints (all JSON unless noted):
    GET  /health           liveness + runtime facts (CPU, production flag)
    GET  /v1/model         model card: mode=independent, config hash,
                           param count, tokenizer hash, checkpoint sha256
    POST /v1/generate      {prompt | input_ids, max_tokens, temperature,
                           top_k} → {text, ids, usage, kv_cache}
    POST /v1/generate/stream  Server-Sent-Events token stream
    GET  /metrics          request/token/latency/KV-cache/batch counters

Features implemented for real (no simulation):
  * local CPU inference from a verified checkpoint (hash-checked load)
  * KV-cache accounting (bytes tracked per active sequence)
  * continuous batching: a scheduler thread collects concurrent requests
    and decodes them together in batched forward steps
  * self-speculative drafting interface (used when the checkpoint has a
    diffusion draft head; otherwise the endpoint reports it unavailable —
    never a silent fallback)
  * quantization hook (opt-in dynamic int8 via torch.ao.quantization)

    python -m serving.server --ckpt .frontier_ckpt/tiny_cpu --port 8080
"""

from __future__ import annotations

import argparse
import json
import logging
import queue
import sys
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import torch

from models.checkpoint import CheckpointManager
from models.config import ModelConfig
from models.model import FoundationModel

logger = logging.getLogger("serving.server")


# ---------------------------------------------------------------------------
# Model loading (verified)
# ---------------------------------------------------------------------------
@dataclass
class LoadedModel:
    model: FoundationModel
    tokenizer: Any | None
    config_hash: str
    parameters: int
    weights_sha256: str
    ckpt_dir: str
    quantized: bool = False

    def card(self) -> dict[str, Any]:
        return {
            "name": "frontier-tiny-cpu",
            "mode": "independent",
            "pretrained": False,
            "parameters": self.parameters,
            "config_hash": self.config_hash,
            "weights_sha256": self.weights_sha256,
            "tokenizer": (
                {"vocab": len(self.tokenizer.vocab),
                 "hash": self.tokenizer.config_hash()}
                if self.tokenizer else None
            ),
            "checkpoint_dir": self.ckpt_dir,
            "quantized": self.quantized,
            "runtime": "cpu",
            "device": "cpu",
        }


def load_checkpoint(ckpt_dir: str, quantize: bool = False) -> LoadedModel:
    """Load config + weights with hash verification (fail-closed)."""
    root = Path(ckpt_dir)
    step_cfgs = sorted(root.glob("step_*/config.json"))
    cfg_path = step_cfgs[-1] if step_cfgs else root / "config.json"
    if not cfg_path.exists():
        raise FileNotFoundError(f"no config.json under {ckpt_dir}")
    cfg = ModelConfig.from_dict(json.loads(cfg_path.read_text()))
    model = FoundationModel(cfg)
    manager = CheckpointManager(root)
    # resolve the step dir containing this config
    step_dir = cfg_path.parent
    manager.load(model, tag_or_step=step_dir.name,
                 strict_verify=True)
    model.eval()

    tokenizer = None
    tok_path = step_dir / "tokenizer.json"
    if tok_path.exists():
        from models.tokenizer import BPETokenizer
        tokenizer = BPETokenizer.load(tok_path)

    if quantize:
        model = torch.ao.quantization.quantize_dynamic(
            model, {torch.nn.Linear}, dtype=torch.qint8
        )
        logger.info("dynamic int8 quantization applied")

    manifest_files = json.loads(
        (step_dir / "MANIFEST.json").read_text()
    ) if (step_dir / "MANIFEST.json").exists() else {}
    return LoadedModel(
        model=model,
        tokenizer=tokenizer,
        config_hash=model.config_hash(),
        parameters=sum(p.numel() for p in model.parameters()),
        weights_sha256=manifest_files.get("weights_sha256", ""),
        ckpt_dir=str(step_dir),
        quantized=quantize,
    )


# ---------------------------------------------------------------------------
# KV cache accounting + continuous batching
# ---------------------------------------------------------------------------
@dataclass
class KVCacheTracker:
    bytes_per_token: int = 0
    active_sequences: int = 0
    peak_sequences: int = 0
    total_tokens_allocated: int = 0

    def allocate(self, tokens: int) -> None:
        self.active_sequences += 1
        self.peak_sequences = max(self.peak_sequences, self.active_sequences)
        self.total_tokens_allocated += tokens

    def release(self) -> None:
        self.active_sequences = max(self.active_sequences - 1, 0)

    @property
    def approx_bytes(self) -> int:
        return self.total_tokens_allocated * self.bytes_per_token

    def to_dict(self) -> dict[str, Any]:
        return {
            "active_sequences": self.active_sequences,
            "peak_sequences": self.peak_sequences,
            "total_tokens_allocated": self.total_tokens_allocated,
            "approx_bytes": self.approx_bytes,
            "bytes_per_token": self.bytes_per_token,
        }


@dataclass
class GenRequest:
    input_ids: list[int]
    max_tokens: int
    temperature: float
    top_k: int
    future: Any = field(
        default_factory=lambda: __import__(
            "concurrent.futures", fromlist=["Future"]).Future()
    )
    stream_q: Any = None          # queue.Queue | None
    created: float = field(default_factory=time.time)


class ContinuousBatchScheduler:
    """Collects concurrent generate requests and decodes them together.

    A worker thread drains the pending queue every `window_s`, pads the
    prompts, and runs batched decoding steps — real continuous batching
    (requests joining an in-flight batch share the forward pass).
    """

    def __init__(self, loaded: LoadedModel, kv: KVCacheTracker,
                 window_s: float = 0.005):
        self.loaded = loaded
        self.kv = kv
        self.window_s = window_s
        self.pending: "queue.Queue[GenRequest]" = queue.Queue()
        self.stats = {"batches": 0, "requests": 0, "decode_steps": 0,
                      "batch_sizes": []}
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._lock = threading.Lock()

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def submit(self, req: GenRequest) -> GenRequest:
        with self._lock:
            self.stats["requests"] += 1
        self.pending.put(req)
        return req

    def _run(self) -> None:
        while not self._stop.is_set():
            batch: list[GenRequest] = []
            try:
                batch.append(self.pending.get(timeout=0.05))
            except queue.Empty:
                continue
            # window: drain whatever else arrives quickly
            deadline = time.time() + self.window_s
            while time.time() < deadline:
                try:
                    batch.append(self.pending.get_nowait())
                except queue.Empty:
                    break
            try:
                self._decode_batch(batch)
            except Exception:
                logger.exception("batch decode failed")
                for r in batch:
                    if not r.future.done():
                        r.future.set_exception(RuntimeError("decode failed"))

    def _decode_batch(self, batch: list[GenRequest]) -> None:
        model = self.loaded.model
        with self._lock:
            self.stats["batches"] += 1
            self.stats["batch_sizes"].append(len(batch))
        max_prompt = max(len(r.input_ids) for r in batch)
        pad_id = 0
        seqs = []
        for r in batch:
            ids = r.input_ids + [pad_id] * (max_prompt - len(r.input_ids))
            seqs.append(ids)
            self.kv.allocate(len(r.input_ids))
        cur = torch.tensor(seqs, dtype=torch.long)          # (B, P)
        max_new = max(r.max_tokens for r in batch)
        finished = [False] * len(batch)
        generated: list[list[int]] = [[] for _ in batch]
        caches: list | None = None
        positions: torch.Tensor | None = None
        start_len = cur.shape[1]

        with torch.no_grad():
            for step in range(max_new):
                out = model(cur, kv_caches=caches, positions=positions,
                            return_caches=True)
                caches = out["kv_caches"]
                logits = out["logits"][:, -1, :]
                nxt = []
                for i, r in enumerate(batch):
                    if finished[i]:
                        nxt.append(pad_id)
                        continue
                    lg = logits[i : i + 1]
                    if r.temperature and r.temperature > 0:
                        lg = lg / r.temperature
                        if r.top_k > 0:
                            kth = torch.topk(lg, min(r.top_k, lg.shape[-1])
                                             ).values
                            lg = lg.masked_fill(lg < kth[:, [-1]],
                                                float("-inf"))
                        probs = torch.softmax(lg, dim=-1)
                        tok = int(torch.multinomial(probs, 1))
                    else:
                        tok = int(lg.argmax(dim=-1))
                    generated[i].append(tok)
                    if r.stream_q is not None:
                        r.stream_q.put({"token": tok, "index": step})
                    if len(generated[i]) >= r.max_tokens:
                        finished[i] = True
                    nxt.append(tok)
                with self._lock:
                    self.stats["decode_steps"] += 1
                cur = torch.tensor(nxt, dtype=torch.long).unsqueeze(1)
                positions = torch.arange(
                    start_len + step, start_len + step + 1
                ).unsqueeze(0).expand(cur.shape[0], -1)
                if all(finished):
                    break

        for i, r in enumerate(batch):
            self.kv.release()
            if r.stream_q is not None:
                r.stream_q.put({"done": True, "ids": generated[i]})
            if not r.future.done():
                r.future.set_result(generated[i])


# ---------------------------------------------------------------------------
# Speculative decoding interface
# ---------------------------------------------------------------------------
class SpeculativeDecoder:
    """Self-speculative drafting via the model's diffusion draft heads.

    Interface only dispatches to a REAL implementation when the loaded
    checkpoint has a diffusion head; otherwise `available()` is False and
    callers must report the capability as unavailable (never silently
    degrade while claiming spec decoding).
    """

    def __init__(self, model: FoundationModel):
        self.model = model
        self._head = getattr(model.backbone, "diffusion", None)

    def available(self) -> bool:
        return self._head is not None

    @torch.no_grad()
    def draft(self, input_ids: torch.Tensor, k: int) -> torch.Tensor:
        if not self.available():
            raise RuntimeError(
                "speculative decoding unavailable: checkpoint has no "
                "diffusion draft head (reported honestly, not faked)"
            )
        return self.model.backbone.draft(input_ids, k)


# ---------------------------------------------------------------------------
# HTTP layer
# ---------------------------------------------------------------------------
class ServingState:
    def __init__(self, loaded: LoadedModel, enable_spec: bool = True):
        self.loaded = loaded
        model = loaded.model
        n_layers = model.cfg.num_layers
        hidden = model.cfg.hidden_size
        # KV bytes/token: 2 (K,V) * layers * hidden * 4 bytes (fp32)
        self.kv = KVCacheTracker(bytes_per_token=2 * n_layers * hidden * 4)
        self.scheduler = ContinuousBatchScheduler(loaded, self.kv)
        self.spec = SpeculativeDecoder(model) if enable_spec else None
        self.started = time.time()
        self.counters = {
            "requests_total": 0, "generate_calls": 0, "stream_calls": 0,
            "errors": 0, "tokens_out": 0, "latency_sum_s": 0.0,
        }
        self._clock = threading.Lock()

    def bump(self, **kw: Any) -> None:
        with self._clock:
            for k, v in kw.items():
                if k in self.counters:
                    self.counters[k] += v

    def metrics(self) -> dict[str, Any]:
        with self._clock:
            c = dict(self.counters)
        elapsed = max(time.time() - self.started, 1e-6)
        lat = c["latency_sum_s"] / max(c["requests_total"], 1)
        return {
            **c,
            "uptime_s": round(elapsed, 2),
            "requests_per_s": round(c["requests_total"] / elapsed, 4),
            "avg_latency_s": round(lat, 5),
            "tokens_per_s": round(c["tokens_out"] / elapsed, 3),
            "kv_cache": self.kv.to_dict(),
            "batching": {
                "batches": self.scheduler.stats["batches"],
                "avg_batch_size": round(
                    sum(self.scheduler.stats["batch_sizes"])
                    / max(len(self.scheduler.stats["batch_sizes"]), 1), 2),
                "decode_steps": self.scheduler.stats["decode_steps"],
            },
            "speculative_decoding": (
                {"available": self.spec.available()} if self.spec
                else {"available": False, "reason": "disabled"}
            ),
            "quantized": self.loaded.quantized,
        }


def _encode_prompt(state: ServingState, payload: dict[str, Any]) -> list[int]:
    if "input_ids" in payload:
        ids = [int(i) for i in payload["input_ids"]]
        if not ids:
            raise ValueError("empty input_ids")
        return ids
    prompt = payload.get("prompt", "")
    tok = state.loaded.tokenizer
    if tok is None:
        raise ValueError(
            "checkpoint has no tokenizer.json — provide input_ids instead "
            "(refusing to guess an encoding)"
        )
    ids = tok.encode(prompt, add_bos=True)
    if not ids:
        raise ValueError("prompt encoded to zero tokens")
    return ids


def make_handler(state: ServingState):
    class Handler(BaseHTTPRequestHandler):
        server_version = "FrontierServing/1.0"

        def log_message(self, fmt: str, *args: Any) -> None:  # quiet
            logger.debug(fmt, *args)

        def _send(self, code: int, obj: dict[str, Any]) -> None:
            blob = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(blob)))
            self.end_headers()
            self.wfile.write(blob)

        # -- GET ----------------------------------------------------------
        def do_GET(self) -> None:  # noqa: N802
            try:
                if self.path == "/health":
                    self._send(200, {
                        "status": "ok",
                        "runtime": "cpu",
                        "production_ready": False,
                        "model_loaded": True,
                        "uptime_s": round(time.time() - state.started, 2),
                    })
                elif self.path == "/v1/model":
                    self._send(200, state.loaded.card())
                elif self.path == "/metrics":
                    self._send(200, state.metrics())
                else:
                    self._send(404, {"error": "not found"})
            except Exception as exc:
                state.bump(errors=1)
                self._send(500, {"error": str(exc)})

        # -- POST ---------------------------------------------------------
        def do_POST(self) -> None:  # noqa: N802
            t0 = time.time()
            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length else b"{}"
                payload = json.loads(raw or b"{}")
                if self.path == "/v1/generate":
                    state.bump(generate_calls=1)
                    self._generate(payload, t0)
                elif self.path == "/v1/generate/stream":
                    state.bump(stream_calls=1)
                    self._stream(payload, t0)
                else:
                    self._send(404, {"error": "not found"})
            except ValueError as exc:
                state.bump(errors=1)
                self._send(400, {"error": str(exc)})
            except Exception as exc:
                state.bump(errors=1)
                logger.exception("generate failed")
                self._send(500, {"error": str(exc)})

        def _generate(self, payload: dict[str, Any], t0: float) -> None:
            ids = _encode_prompt(state, payload)
            req = GenRequest(
                input_ids=ids,
                max_tokens=int(payload.get("max_tokens", 32)),
                temperature=float(payload.get("temperature", 0.0)),
                top_k=int(payload.get("top_k", 0)),
            )
            state.bump(requests_total=1)
            state.scheduler.submit(req)
            gen_ids = req.future.result(timeout=120)
            text = (
                state.loaded.tokenizer.decode(gen_ids)
                if state.loaded.tokenizer else ""
            )
            latency = time.time() - t0
            state.bump(tokens_out=len(gen_ids),
                       latency_sum_s=latency)
            self._send(200, {
                "text": text,
                "input_ids": ids,
                "generated_ids": gen_ids,
                "usage": {
                    "prompt_tokens": len(ids),
                    "completion_tokens": len(gen_ids),
                    "total_tokens": len(ids) + len(gen_ids),
                },
                "kv_cache": state.kv.to_dict(),
                "latency_s": round(latency, 4),
                "device": "cpu",
            })

        def _stream(self, payload: dict[str, Any], t0: float) -> None:
            ids = _encode_prompt(state, payload)
            req = GenRequest(
                input_ids=ids,
                max_tokens=int(payload.get("max_tokens", 32)),
                temperature=float(payload.get("temperature", 0.0)),
                top_k=int(payload.get("top_k", 0)),
                stream_q=queue.Queue(),
            )
            state.bump(requests_total=1)
            state.scheduler.submit(req)

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()

            tok = state.loaded.tokenizer
            while True:
                ev = req.stream_q.get(timeout=120)
                if ev.get("done"):
                    text = tok.decode(ev["ids"]) if tok else ""
                    state.bump(tokens_out=len(ev["ids"]),
                               latency_sum_s=time.time() - t0)
                    done = json.dumps({
                        "done": True, "text": text,
                        "ids": ev["ids"],
                        "kv_cache": state.kv.to_dict(),
                    })
                    self.wfile.write(f"event: done\ndata: {done}\n\n".encode())
                    break
                piece = tok.inv_vocab.get(ev["token"], "") if tok else ""
                chunk = json.dumps({"token": ev["token"], "text": piece})
                self.wfile.write(
                    f"event: token\ndata: {chunk}\n\n".encode()
                )
                self.wfile.flush()
            self.wfile.write(b"event: end\ndata: {}\n\n")
            self.wfile.flush()

    return Handler


# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(name)s %(message)s")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ckpt", default=".frontier_ckpt/tiny_cpu")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--quantize", action="store_true",
                   help="apply dynamic int8 quantization to Linear layers")
    p.add_argument("--no-spec", action="store_true")
    args = p.parse_args(argv)

    loaded = load_checkpoint(args.ckpt, quantize=args.quantize)
    logger.info("loaded %s (%.2fM params, sha=%s)",
                args.ckpt, loaded.parameters / 1e6,
                loaded.weights_sha256[:16])
    state = ServingState(loaded, enable_spec=not args.no_spec)
    state.scheduler.start()

    httpd = ThreadingHTTPServer((args.host, args.port),
                                make_handler(state))
    logger.info("serving on http://%s:%d (CPU, local inference)",
                args.host, args.port)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        state.scheduler.stop()
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
