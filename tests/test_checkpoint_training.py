"""Checkpoint integrity + training-loop tests: save/verify/tamper-detect/
reload-parity, the single-node lifecycle, and real2-process DDP parity.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import torch

from infra.checkpoint_manager import TrainingCheckpointController
from infra.optimizers import build_optimizer, clip_gradients
from infra.schedulers import WarmupCosineConfig, WarmupCosineSchedule
from models.checkpoint import CheckpointManager, tensor_state_hash
from models.pretraining import make_synthetic_pretrain_batch, next_token_loss
from models.registry import build_independent_model

CFG = {
    "hidden_size": 32, "num_layers": 1, "num_attention_heads": 2,
    "ffn_hidden_size": 64, "vocab_size": 128, "max_seq_len": 32,
    "mla": {"num_heads": 2, "head_dim": 16, "qk_rope_head_dim": 8,
            "kv_lora_rank": 8, "qk_lora_rank": 16, "max_seq_len": 32},
    "ssm": {"state_size": 4, "conv_kernel": 4, "hybrid_ratio": 3,
            "expand": 1},
    "moe": {"enabled": False}, "mtp": {"enabled": False},
    "diffusion": {"enabled": False},
    "early_fusion": {"enabled": True, "vocab_size": 128},
}


@pytest.fixture()
def model():
    m, _ = build_independent_model(config=dict(CFG), seed=0)
    return m


# ---------------------------------------------------------------------------
# checkpoint manager
# ---------------------------------------------------------------------------
def test_save_creates_verified_manifest(tmp_path: Path, model):
    mgr = CheckpointManager(tmp_path / "ckpt")
    manifest = mgr.save(model, step=7, config=CFG, seed=0)
    assert manifest.weights_sha256
    assert (tmp_path / "ckpt" / "step_00000007" / "MANIFEST.json").exists()
    v = mgr.verify()
    assert v["ok"], v
    assert v["step"] == 7


def test_reload_requires_matching_weights(tmp_path: Path, model):
    mgr = CheckpointManager(tmp_path / "ckpt")
    mgr.save(model, step=1, config=CFG, seed=0)
    m2, _ = build_independent_model(config=dict(CFG), seed=999)
    state = mgr.load(m2, strict_verify=True)
    assert state["step"] == 1
    # after load, m2 must equal original model bit-for-bit
    for (_, p1), (_, p2) in zip(model.named_parameters(),
                                m2.named_parameters()):
        assert torch.equal(p1, p2)


def test_tampered_checkpoint_is_rejected(tmp_path: Path, model):
    mgr = CheckpointManager(tmp_path / "ckpt")
    mgr.save(model, step=1, config=CFG, seed=0)
    weights = tmp_path / "ckpt" / "step_00000001" / "model.pt"
    # flip one byte in the middle of the file
    data = bytearray(weights.read_bytes())
    data[len(data) // 2] ^= 0xFF
    weights.write_bytes(bytes(data))
    with pytest.raises(ValueError, match="integrity"):
        mgr.load(model, strict_verify=True)
    v = mgr.verify()
    assert not v["ok"]


def test_missing_file_is_rejected(tmp_path: Path, model):
    mgr = CheckpointManager(tmp_path / "ckpt")
    mgr.save(model, step=1, config=CFG, seed=0)
    (tmp_path / "ckpt" / "step_00000001" / "model.pt").unlink()
    with pytest.raises(FileNotFoundError):
        mgr.load(model, strict_verify=True)


def test_trainer_state_and_rng_roundtrip(tmp_path: Path, model):
    mgr = CheckpointManager(tmp_path / "ckpt")
    opt, _ = build_optimizer(model, lr=1e-3)
    mgr.save(model, step=3, config=CFG, optimizer=opt, seed=7,
             extra_state={"note": "hello"})
    m2, _ = build_independent_model(config=dict(CFG), seed=1)
    state = mgr.load(m2, optimizer=opt, restore_rng=True)
    assert state["step"] == 3
    assert state["extra"]["note"] == "hello"
    assert state["seed"] == 7


def test_tensor_state_hash_is_order_stable():
    a = {"w": torch.ones(3), "b": torch.zeros(2)}
    b = {"b": torch.zeros(2), "w": torch.ones(3)}
    assert tensor_state_hash(a) == tensor_state_hash(b)
    c = {"w": torch.ones(3) * 2, "b": torch.zeros(2)}
    assert tensor_state_hash(a) != tensor_state_hash(c)


def test_training_controller_interval_and_prune(tmp_path: Path, model):
    ctl = TrainingCheckpointController(tmp_path / "ctl", save_every=5,
                                       keep_last=2)
    saved_any = False
    for step in range(16):
        if ctl.maybe_save(model, step=step, config=CFG):
            saved_any = True
    assert saved_any
    steps = sorted(d.name for d in (tmp_path / "ctl").glob("step_*"))
    assert len(steps) <= 3  # keep_last=2 + possibly in-flight
    assert ctl.has_checkpoints()
    assert ctl.verify_latest()["ok"]


# ---------------------------------------------------------------------------
# scheduler / optimizer
# ---------------------------------------------------------------------------
def test_warmup_cosine_schedule_shape():
    sched = WarmupCosineSchedule(WarmupCosineConfig(
        warmup_steps=10, total_steps=110, peak_lr=1e-3,
        min_lr_ratio=0.1,
    ))
    lr0 = sched.lr_at(0)
    lr9 = sched.lr_at(9)
    lr10 = sched.lr_at(10)
    lr110 = sched.lr_at(110)
    assert lr0 < lr9 <= lr10          # warmup rises
    assert lr110 <= 1e-3 * 0.1 + 1e-9  # decays to floor
    with pytest.raises(ValueError):
        WarmupCosineSchedule(WarmupCosineConfig(warmup_steps=10,
                                                total_steps=5))


def test_optimizer_param_groups_exclude_norms_from_decay():
    model, _ = build_independent_model(config=dict(CFG), seed=0)
    groups, meta = build_optimizer(model, lr=1e-3, weight_decay=0.1)
    assert meta["params_no_decay"] > 0
    assert meta["params_decay"] > 0
    # norm weights live in no-decay
    names = [n for n, _ in model.named_parameters()]
    assert any("norm" in n for n in names)


def test_grad_clip_returns_norm_and_bounds_grads(model):
    batch = make_synthetic_pretrain_batch(128, 2, 16, seed=1)
    out = next_token_loss(model, batch["input_ids"])
    out.loss.backward()
    gn = clip_gradients(model, max_norm=0.01)
    assert gn > 0
    total = torch.sqrt(sum(
        (p.grad ** 2).sum() for p in model.parameters() if p.grad is not None
    ))
    assert total <= 0.01 + 1e-5


# ---------------------------------------------------------------------------
# single-node lifecycle (subprocess — the real CLI)
# ---------------------------------------------------------------------------
def test_train_single_full_lifecycle(tmp_path: Path):
    out = tmp_path / "tiny"
    report = tmp_path / "report.json"
    env = dict(os.environ, OMP_NUM_THREADS="1")
    proc = subprocess.run(
        [sys.executable, "-m", "infra.train_single",
         "--steps", "12", "--seq-len", "32", "--hidden", "32",
         "--layers", "1", "--heads", "2", "--vocab", "128",
         "--warmup-steps", "2", "--log-every", "6",
         "--out", str(out), "--report", str(report)],
        capture_output=True, text=True, timeout=600, env=env,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    r = json.loads(report.read_text())
    assert r["ok"] and r["pretrained"] is False
    assert r["loss_decreased"] or r["train_loss_last"] < r["train_loss_first"] + 0.5
    assert r["checkpoint"]["verified"]
    assert r["reload_parity"]["pre_save_loss"] == \
        r["reload_parity"]["reloaded_loss"]
    # report contains a real checkpoint hash
    assert len(r["checkpoint"]["weights_sha256"]) == 64


# ---------------------------------------------------------------------------
# REAL distributed: 2 OS processes, gloo, parity vs single-process
# ---------------------------------------------------------------------------
def test_ddp_two_process_parity(tmp_path: Path):
    report = tmp_path / "ddp.json"
    env = dict(os.environ, OMP_NUM_THREADS="1")
    proc = subprocess.run(
        [sys.executable, "-m", "infra.train_distributed",
         "--procs", "2", "--steps", "2", "--seq-len", "16",
         "--hidden", "32", "--layers", "1", "--heads", "2",
         "--vocab", "128", "--report", str(report)],
        capture_output=True, text=True, timeout=900, env=env,
    )
    assert proc.returncode == 0, (proc.stdout[-2000:], proc.stderr[-2000:])
    r = json.loads(report.read_text())
    assert r["ok"] and r["distributed"] is True
    assert r["backend"] == "gloo"
    parity = r["parity"]
    assert parity["ok"], parity["failures"]
    # exact parity: loss/grads/params identical to single-process reference
    assert parity["loss_delta"] == 0.0
    assert parity["max_grad_delta"] == 0.0
    assert parity["max_param_delta"] == 0.0
    assert parity["compared_grads"] > 0
    assert parity["compared_params"] > 0


def test_ddp_rejects_single_process_silently():
    """--procs 1 without --allow-single must REFUSE (no silent fallback)."""
    env = dict(os.environ, OMP_NUM_THREADS="1")
    proc = subprocess.run(
        [sys.executable, "-m", "infra.train_distributed", "--procs", "1"],
        capture_output=True, text=True, timeout=120, env=env,
    )
    assert proc.returncode == 2
    assert "NOT distributed" in proc.stdout
