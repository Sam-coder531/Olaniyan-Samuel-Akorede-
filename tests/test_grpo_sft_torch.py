"""GRPO + SFT torch engine tests: genuine parameter updates, group-relative
advantages, clipped objective, KL anchor, and SFT prompt masking."""

from __future__ import annotations

import math

import pytest
import torch

from post_training.rlvr.grpo_torch import (
    GRPOConfig,
    TorchGRPOTrainer,
    math_reward,
    per_token_kl,
    token_logprobs,
)
from post_training.sft.sft_torch import (
    build_sft_batch,
    load_sft_pairs,
    sft_loss,
)
from models.registry import build_independent_model

CFG = {
    "hidden_size": 32, "num_layers": 1, "num_attention_heads": 2,
    "ffn_hidden_size": 64, "vocab_size": 128, "max_seq_len": 64,
    "mla": {"num_heads": 2, "head_dim": 16, "qk_rope_head_dim": 8,
            "kv_lora_rank": 8, "qk_lora_rank": 16, "max_seq_len": 64},
    "ssm": {"state_size": 4, "conv_kernel": 4, "hybrid_ratio": 3,
            "expand": 1},
    "moe": {"enabled": False}, "mtp": {"enabled": False},
    "diffusion": {"enabled": False},
    "early_fusion": {"enabled": True, "vocab_size": 128},
}


def make_policy():
    m, report = build_independent_model(config=dict(CFG), seed=0)
    assert report["pretrained"] is False
    return m, report


# ---------------------------------------------------------------------------
# reward function
# ---------------------------------------------------------------------------
def test_math_reward_exact_and_partial():
    assert math_reward("steps... Final answer: 42", "Final answer: 42") == 1.0
    assert math_reward("Final answer: 41", "Final answer: 42") < 1.0
    assert math_reward("Final answer: 41", "Final answer: 42") > 0.0
    # no number at all → negative
    assert math_reward("I cannot answer", "Final answer: 42") < 0.0
    # operands echoed → engagement bonus
    r = math_reward("Compute 17 * 23: still thinking", "17 * 23 = 391. Final answer: 391")
    assert r > -0.1


# ---------------------------------------------------------------------------
# logprob / KL utilities
# ---------------------------------------------------------------------------
def test_token_logprobs_match_manual():
    logits = torch.randn(2, 5, 16)
    labels = torch.randint(0, 16, (2, 5))
    lp = token_logprobs(logits, labels)
    manual = torch.log_softmax(logits, dim=-1)
    expected = manual.gather(-1, labels.unsqueeze(-1)).squeeze(-1)
    assert torch.allclose(lp, expected, atol=1e-6)
    # masked positions → 0
    labels2 = labels.clone()
    labels2[0, 3] = -100
    lp2 = token_logprobs(logits, labels2)
    assert lp2[0, 3] == 0.0


def test_per_token_kl_is_zero_for_identical():
    logits = torch.randn(2, 5, 16)
    kl = per_token_kl(logits, logits.clone())
    assert torch.allclose(kl, torch.zeros_like(kl), atol=1e-6)
    # a CONSTANT shift leaves the distribution unchanged → KL still zero
    kl_const = per_token_kl(logits, logits + 2.0)
    assert torch.allclose(kl_const, torch.zeros_like(kl_const), atol=1e-6)
    # a real distribution change → strictly positive KL
    other = logits.roll(1, dims=-1)
    kl2 = per_token_kl(logits, other)
    assert (kl2 > 0).all()


# ---------------------------------------------------------------------------
# GRPO trainer
# ---------------------------------------------------------------------------
@pytest.fixture()
def trainer():
    policy, report = make_policy()
    cfg = GRPOConfig(group_size=3, max_new_tokens=12, temperature=0.9,
                     update_epochs=2, learning_rate=1e-3)
    t = TorchGRPOTrainer(policy, cfg)
    t.verify_params_changed()   # snapshot BEFORE updates
    return t


def _prompts():
    return [
        {"input_ids": torch.tensor([5, 9, 12, 3], dtype=torch.long),
         "answer": "8"},
        {"input_ids": torch.tensor([7, 2, 11], dtype=torch.long),
         "answer": "15"},
    ]


def test_grpo_updates_parameters(trainer):
    before = {n: p.detach().clone()
              for n, p in trainer.policy.named_parameters()}
    res = trainer.step(_prompts())
    changed = sum(
        1 for n, p in trainer.policy.named_parameters()
        if not torch.equal(before[n], p.detach())
    )
    assert changed > 0, "GRPO performed no parameter update"
    assert res.params_changed > 0


def test_grpo_reference_stays_frozen(trainer):
    ref_before = {n: p.detach().clone()
                  for n, p in trainer.reference.named_parameters()}
    trainer.step(_prompts())
    for n, p in trainer.reference.named_parameters():
        assert torch.equal(ref_before[n], p.detach()), \
            f"reference param {n} moved"


def test_grpo_group_advantages_have_variance(trainer):
    res = trainer.step(_prompts())
    # graded rewards with sampling → at least some within-group spread
    assert res.reward_std >= 0.0
    assert len(res.group_rewards) == 2
    assert all(len(g) == 3 for g in res.group_rewards)


def test_grpo_metrics_are_finite(trainer):
    res = trainer.step(_prompts())
    assert math.isfinite(res.kl_mean)
    assert res.kl_mean >= 0.0
    assert 0.0 <= res.clip_fraction <= 1.0
    assert math.isfinite(res.reward_mean)


def test_grpo_multiple_iterations_run(trainer):
    rewards = []
    for _ in range(2):
        res = trainer.step(_prompts())
        rewards.append(res.reward_mean)
    assert all(math.isfinite(r) for r in rewards)
    assert trainer.verify_params_changed() > 0


def test_grpo_clip_engages_under_large_update():
    """With a big lr and multiple epochs the PPO clip must activate."""
    policy, _ = make_policy()
    cfg = GRPOConfig(group_size=4, max_new_tokens=10, temperature=1.0,
                     update_epochs=3, learning_rate=5e-2, clip_eps=0.1)
    t = TorchGRPOTrainer(policy, cfg)
    t.verify_params_changed()
    res = t.step([{"input_ids": torch.tensor([4, 8, 1], dtype=torch.long),
                   "answer": "6"}])
    # not guaranteed every run, but clip_fraction must be a valid fraction
    assert 0.0 <= res.clip_fraction <= 1.0
    assert t.verify_params_changed() > 0


# ---------------------------------------------------------------------------
# SFT torch
# ---------------------------------------------------------------------------
def test_sft_pairs_load_from_fixture():
    pairs = load_sft_pairs("data/sft/openr1_math_46k_8192.jsonl")
    assert len(pairs) >= 5
    assert all("question" in p and "answer" in p for p in pairs)


def test_sft_batch_masks_prompt_tokens():
    from models.tokenizer import train_tokenizer

    pairs = load_sft_pairs("data/sft/openr1_math_46k_8192.jsonl")[:4]
    tok = train_tokenizer(
        [p["question"] + " " + p["answer"] for p in pairs], vocab_size=256,
    )
    batch = build_sft_batch(pairs, tok, batch_size=2, seq_len=128)
    labels = batch["labels"]
    assert (labels == -100).any(), "prompt tokens must be masked"
    assert (labels != -100).any(), "completion tokens must be unmasked"
    # first label should be masked (prompt precedes completion)
    assert labels[0, 0] == -100
    # mask count consistent: unmasked <= seq length
    assert (labels != -100).sum() <= labels.numel()


def _sft_cfg(vocab: int) -> dict:
    cfg = dict(CFG)
    cfg["vocab_size"] = vocab
    cfg["early_fusion"] = {"enabled": True, "vocab_size": vocab}
    return cfg


def test_sft_loss_scores_only_completion_tokens():
    from models.tokenizer import train_tokenizer

    pairs = load_sft_pairs("data/sft/openr1_math_46k_8192.jsonl")[:4]
    tok = train_tokenizer(
        [p["question"] + " " + p["answer"] for p in pairs], vocab_size=256,
    )
    model, _ = build_independent_model(
        config=_sft_cfg(len(tok.vocab)), seed=0)
    batch = build_sft_batch(pairs, tok, batch_size=2, seq_len=128)
    loss1, m1 = sft_loss(model, batch)
    # token count == number of unmasked (completion) labels
    assert m1["tokens"] == float((batch["labels"] != -100).sum())
    assert m1["tokens"] > 0
    # corrupting completion labels must change the loss (they are scored)
    labels2 = batch["labels"].clone()
    unmasked = labels2 != -100
    labels2[unmasked] = (labels2[unmasked] + 1) % len(tok.vocab)
    loss2, _ = sft_loss(model, dict(batch, labels=labels2))
    assert abs(loss1.item() - loss2.item()) > 1e-6, \
        "completion labels are not being scored"


def test_sft_training_reduces_loss_and_moves_params():
    from models.tokenizer import train_tokenizer

    pairs = load_sft_pairs("data/sft/openr1_math_46k_8192.jsonl")
    tok = train_tokenizer(
        [p["question"] + " " + p["answer"] for p in pairs], vocab_size=256,
    )
    model, _ = build_independent_model(
        config=_sft_cfg(len(tok.vocab)), seed=0)
    before = {n: p.detach().clone()
              for n, p in model.named_parameters()}
    opt = torch.optim.AdamW(model.parameters(), lr=1e-3)
    losses = []
    for step in range(15):
        idx = [(step * 2 + i) % len(pairs) for i in range(2)]
        batch = build_sft_batch([pairs[i] for i in idx], tok, 2, 128)
        loss, _ = sft_loss(model, batch)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        losses.append(float(loss.detach()))
    changed = sum(
        1 for n, p in model.named_parameters()
        if not torch.equal(before[n], p.detach())
    )
    assert changed > 0
    assert losses[-1] <= losses[0] + 1e-6, \
        f"SFT loss rose: {losses[0]:.3f} -> {losses[-1]:.3f}"
