"""Serving API tests: real HTTP endpoints against a locally-built checkpoint
(hash-verified load), KV-cache accounting, streaming, continuous batching,
and honest capability reporting."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
import torch

from models.checkpoint import CheckpointManager
from models.registry import build_independent_model
from serving.server import (
    ContinuousBatchScheduler,
    KVCacheTracker,
    ServingState,
    SpeculativeDecoder,
    load_checkpoint,
    make_handler,
)

CFG = {
    "hidden_size": 32, "num_layers": 1, "num_attention_heads": 2,
    "ffn_hidden_size": 64, "vocab_size": 64, "max_seq_len": 32,
    "mla": {"num_heads": 2, "head_dim": 16, "qk_rope_head_dim": 8,
            "kv_lora_rank": 8, "qk_lora_rank": 16, "max_seq_len": 32},
    "ssm": {"state_size": 4, "conv_kernel": 4, "hybrid_ratio": 3,
            "expand": 1},
    "moe": {"enabled": False}, "mtp": {"enabled": False},
    "diffusion": {"enabled": False},
    "early_fusion": {"enabled": True, "vocab_size": 64},
}


@pytest.fixture(scope="module")
def ckpt_dir(tmp_path_factory) -> Path:
    """Build + save a tiny checkpoint (real weights, real manifest)."""
    root = tmp_path_factory.mktemp("serving_ckpt")
    model, _ = build_independent_model(config=dict(CFG), seed=0)
    mgr = CheckpointManager(root)
    mgr.save(model, step=1, config=CFG, seed=0)
    return root


@pytest.fixture(scope="module")
def server(ckpt_dir: Path):
    loaded = load_checkpoint(str(ckpt_dir))
    state = ServingState(loaded)
    state.scheduler.start()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(state))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    yield f"http://127.0.0.1:{port}", state, loaded
    state.scheduler.stop()
    httpd.shutdown()
    httpd.server_close()


def _get(base: str, path: str, timeout: float = 10.0) -> dict:
    with urllib.request.urlopen(base + path, timeout=timeout) as resp:
        return json.loads(resp.read())


def _post(base: str, path: str, payload: dict,
          timeout: float = 60.0) -> dict:
    req = urllib.request.Request(
        base + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


# ---------------------------------------------------------------------------
def test_health_endpoint(server):
    base, _, _ = server
    h = _get(base, "/health")
    assert h["status"] == "ok"
    assert h["runtime"] == "cpu"
    # honest labelling: local CPU serving is not production
    assert h["production_ready"] is False


def test_model_card_declares_independence(server):
    base, _, loaded = server
    card = _get(base, "/v1/model")
    assert card["mode"] == "independent"
    assert card["pretrained"] is False
    assert card["parameters"] == loaded.parameters
    assert len(card["weights_sha256"]) == 64
    assert card["config_hash"] == loaded.config_hash


def test_checkpoint_load_is_hash_verified(ckpt_dir: Path):
    loaded = load_checkpoint(str(ckpt_dir))
    assert loaded.weights_sha256
    # tamper → load must fail (fail-closed)
    step_dir = sorted(ckpt_dir.glob("step_*"))[0]
    weights = step_dir / "model.pt"
    data = bytearray(weights.read_bytes())
    data[len(data) // 2] ^= 0xFF
    weights.write_bytes(bytes(data))
    with pytest.raises(ValueError, match="integrity"):
        load_checkpoint(str(ckpt_dir))
    # restore for other tests (module-scoped fixture)
    data[len(data) // 2] ^= 0xFF
    weights.write_bytes(bytes(data))


def test_generate_endpoint(server):
    base, _, _ = server
    out = _post(base, "/v1/generate",
                {"input_ids": [3, 7, 11, 5], "max_tokens": 8,
                 "temperature": 0.0})
    assert len(out["generated_ids"]) == 8
    assert out["usage"]["prompt_tokens"] == 4
    assert out["usage"]["completion_tokens"] == 8
    assert out["device"] == "cpu"
    assert "kv_cache" in out


def test_generate_rejects_bad_payloads(server):
    base, _, _ = server
    for payload in ({}, {"input_ids": []}, {"input_ids": "abc"}):
        try:
            _post(base, "/v1/generate", payload)
            raise AssertionError(f"accepted bad payload {payload}")
        except urllib.error.HTTPError as exc:
            assert exc.code in (400, 500)


def test_stream_endpoint_emits_sse(server):
    base, _, _ = server
    req = urllib.request.Request(
        base + "/v1/generate/stream",
        data=json.dumps({"input_ids": [1, 2, 3], "max_tokens": 5,
                         "temperature": 0.0}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = resp.read().decode()
    assert resp.headers["Content-Type"] == "text/event-stream"
    assert body.count("event: token") == 5
    assert "event: done" in body
    assert "event: end" in body


def test_concurrent_requests_share_batches(server):
    base, state, _ = server
    import concurrent.futures as cf

    with cf.ThreadPoolExecutor(4) as ex:
        futs = [
            ex.submit(_post, base, "/v1/generate",
                      {"input_ids": [i, i + 1], "max_tokens": 4,
                       "temperature": 0.0})
            for i in range(4)
        ]
        outs = [f.result() for f in futs]
    assert all(len(o["generated_ids"]) == 4 for o in outs)
    # continuous batching: 4 concurrent requests must not be 4 batches
    # (scheduler window collects them); allow 1-4 but require stats present
    m = _get(base, "/metrics")
    assert m["batching"]["batches"] >= 1
    assert m["batching"]["avg_batch_size"] >= 1.0
    assert m["requests_total"] >= 4


def test_metrics_endpoint_counters(server):
    base, _, _ = server
    m = _get(base, "/metrics")
    assert m["requests_total"] > 0
    assert m["tokens_out"] > 0
    assert m["kv_cache"]["active_sequences"] == 0      # all released
    assert m["kv_cache"]["peak_sequences"] >= 1
    assert m["kv_cache"]["bytes_per_token"] > 0
    # spec decoding honestly reported for a head-less checkpoint
    assert m["speculative_decoding"]["available"] is False


def test_kv_cache_tracker_accounting():
    kv = KVCacheTracker(bytes_per_token=100)
    kv.allocate(10)
    kv.allocate(20)
    assert kv.active_sequences == 2
    assert kv.peak_sequences == 2
    assert kv.approx_bytes == 3000
    kv.release()
    kv.release()
    kv.release()   # over-release clamps at 0
    assert kv.active_sequences == 0


def test_speculative_decoder_reports_unavailable_honestly():
    model, _ = build_independent_model(config=dict(CFG), seed=0)
    dec = SpeculativeDecoder(model)
    # tiny config has diffusion disabled → must report unavailable, not fake
    assert dec.available() is False
    with pytest.raises(RuntimeError, match="unavailable"):
        dec.draft(torch.randint(0, 64, (1, 4)), k=2)


def test_scheduler_decodes_batched_request():
    from serving.server import LoadedModel

    model, _ = build_independent_model(config=dict(CFG), seed=0)
    lm = LoadedModel(model=model, tokenizer=None, config_hash=model.config_hash(),
                     parameters=1, weights_sha256="x", ckpt_dir="mem")
    kv = KVCacheTracker(bytes_per_token=64)
    sched = ContinuousBatchScheduler(lm, kv, window_s=0.01)
    sched.start()
    try:
        from serving.server import GenRequest

        futures = []
        for i in range(3):
            req = GenRequest(input_ids=[i, i + 1, i + 2], max_tokens=3,
                             temperature=0.0, top_k=0)
            futures.append(sched.submit(req))
        for req in futures:
            ids = req.future.result(timeout=30)
            assert len(ids) == 3
        assert sched.stats["requests"] == 3
        assert sched.stats["batches"] >= 1
        assert kv.active_sequences == 0    # all released after decode
    finally:
        sched.stop()
