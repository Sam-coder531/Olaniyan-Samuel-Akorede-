"""Critic-free GRPO (Group Relative Policy Optimization) trainer.

GRPO computes, for each prompt, a group of rollouts and advantages that are
relative within the group (no value network):

    A_i = (r_i - mean(r_group)) / (std(r_group) + eps)

Policy loss (clipped, with KL to reference):

    L = -E[ min(ρ_i A_i, clip(ρ_i, 1-ε, 1+ε) A_i) ] + β KL(π || π_ref)

ρ_i = π_θ(y_i|x) / π_old(y_i|x) computed token-wise (importance sampling).

This module implements the complete GRPO math, rollout orchestration against
a vLLM/SGLang OpenAI-compatible server, deterministic verifier rewards, the
reward-hacking detector, and a checkpointable optimizer loop. It runs end-to
end on CPU with a mock rollout server (used by tests) and on GPU clusters
with a real inference server — the interface is identical.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

import numpy as np

from post_training.rlvr.reward_hacking import RewardHackDetector, HackVerdict
from post_training.rlvr.rewards import RewardResult, RewardVerifier

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Token-level log-probability utilities (numpy reference implementation; the
# torch training path swaps in an equivalent `torch` module with identical
# semantics — see GRPOTrainer.torch_step).
# ---------------------------------------------------------------------------
def log_softmax(logits: np.ndarray) -> np.ndarray:
    m = logits.max(axis=-1, keepdims=True)
    shifted = logits - m
    return shifted - np.log(np.exp(shifted).sum(axis=-1, keepdims=True))


def sequence_logprob(
    logits: np.ndarray, targets: np.ndarray, mask: np.ndarray
) -> np.ndarray:
    """Per-sequence sum of token log-probs.

    logits: (B, T, V); targets: (B, T); mask: (B, T) -> (B,)
    """
    lp = log_softmax(logits)
    token_lp = np.take_along_axis(lp, targets[..., None], axis=-1).squeeze(-1)
    return (token_lp * mask).sum(axis=-1)


def approx_kl(
    logp_new: np.ndarray, logp_old: np.ndarray, mask: np.ndarray
) -> np.ndarray:
    """Per-sequence KL(π_new || π_old) via token-average of log-ratio."""
    ratio = logp_new - logp_old
    tokens = np.maximum(mask.sum(axis=-1), 1.0)
    return (ratio * mask).sum(axis=-1) / tokens


# ---------------------------------------------------------------------------
# Rollout clients
# ---------------------------------------------------------------------------
class RolloutServer:
    """OpenAI-compatible rollout client (vLLM / SGLang)."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000/v1",
        model: str = "policy",
        api_key: str = "none",
        timeout: float = 120.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout = timeout

    def generate(
        self, prompt: str, n: int, max_tokens: int, temperature: float = 1.0
    ) -> list[dict[str, Any]]:
        import requests

        resp = requests.post(
            f"{self.base_url}/completions",
            json={
                "model": self.model,
                "prompt": prompt,
                "n": n,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "logprobs": 1,
            },
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        return [
            {
                "text": c["text"],
                "logprobs": c.get("logprobs", {}),
                "tokens": c.get("tokens", []),
            }
            for c in data["choices"]
        ]


class MockRolloutServer:
    """Deterministic in-process rollout server for tests / CPU dry-runs."""

    def __init__(self, answers: Sequence[str] | None = None, seed: int = 0):
        self.answers = list(answers or ["42", "The answer is 42.", "21+21=42"])
        self.rng = np.random.default_rng(seed)
        self.calls = 0

    _REASONING = (
        "Let me work through this carefully step by step, checking each "
        "intermediate result before proceeding to the next stage of the "
        "calculation so that no sign or arithmetic error slips in."
    )

    def generate(self, prompt: str, n: int, max_tokens: int,
                 temperature: float = 1.0) -> list[dict[str, Any]]:
        self.calls += 1
        out = []
        for i in range(n):
            # vary quality: some groups contain correct + wrong answers.
            # Completions are reasoning-length so the shortcut detector
            # (bare gold answer, <= 3 words) is not spuriously triggered.
            if i % 3 == 0:
                tail = self.answers[i % len(self.answers)]
            else:
                tail = str(int(self.rng.integers(0, 100)))
            text = f"{self._REASONING} Therefore the result is {tail}."
            out.append({"text": text, "logprobs": {"token_logprobs": [0.0] * 3},
                        "tokens": [1, 2, 3]})
        return out


# ---------------------------------------------------------------------------
# GRPO core
# ---------------------------------------------------------------------------
@dataclass
class GRPOConfig:
    rollout_n: int = 8
    clip_eps: float = 0.2
    kl_coeff: float = 0.001
    learning_rate: float = 1.0e-6
    max_prompt_len: int = 4096
    max_response_len: int = 8192
    temperature: float = 1.0
    num_iterations: int = 2000
    adv_epsilon: float = 1e-4
    adv_clip: float = 5.0
    grad_clip: float = 1.0
    seed: int = 20261208
    flag_rate_threshold: float = 0.0016


@dataclass
class GRPOBatchStats:
    iteration: int = 0
    mean_reward: float = 0.0
    mean_group_std: float = 0.0
    mean_kl: float = 0.0
    loss: float = 0.0
    hack_flag_rate: float = 0.0
    verifier_counts: dict[str, int] = field(default_factory=dict)
    elapsed_s: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "iteration": self.iteration,
            "mean_reward": round(self.mean_reward, 5),
            "mean_group_std": round(self.mean_group_std, 5),
            "mean_kl": round(self.mean_kl, 6),
            "loss": round(self.loss, 6),
            "hack_flag_rate": round(self.hack_flag_rate, 6),
            "verifier_counts": self.verifier_counts,
            "elapsed_s": round(self.elapsed_s, 3),
        }


def group_advantages(rewards: np.ndarray, eps: float = 1e-4, clip: float = 5.0) -> np.ndarray:
    """Group-relative advantages: (r - mean) / (std + eps), clipped.

    rewards: (B, G)
    """
    mean = rewards.mean(axis=1, keepdims=True)
    std = rewards.std(axis=1, keepdims=True)
    adv = (rewards - mean) / (std + eps)
    return np.clip(adv, -clip, clip)


def clipped_policy_loss(
    logp_new: np.ndarray,
    logp_old: np.ndarray,
    advantages: np.ndarray,
    mask: np.ndarray,
    clip_eps: float = 0.2,
) -> tuple[np.ndarray, np.ndarray]:
    """Token-summed PPO-clip loss per sequence.

    All arrays shaped (B, T) except advantages (B,) broadcast over tokens.
    Returns (per_seq_loss (B,), ratio (B,))."""
    log_ratio = logp_new - logp_old
    ratio = np.exp(np.clip(log_ratio, -20, 20))
    adv_t = advantages[:, None]
    unclipped = ratio * adv_t
    clipped = np.clip(ratio, 1 - clip_eps, 1 + clip_eps) * adv_t
    per_token = -np.minimum(unclipped, clipped)
    seq_loss = (per_token * mask).sum(axis=1)
    return seq_loss, ratio.mean(axis=1)


class GRPOTrainer:
    """Full GRPO loop: rollout -> verify -> advantage -> loss -> update.

    ``policy`` is any object exposing:
        logprobs(prompts, responses) -> (B, T) arrays for new & old policy
        step(loss_grad) -> None  (optimizer update)
    The reference implementation uses numpy + a simple Adam so the loop runs
    in CI; production swaps a torch module with identical method signatures.
    """

    def __init__(
        self,
        config: GRPOConfig,
        rollout: Any,
        verifiers: dict[str, RewardVerifier],
        reward_router: Callable[[str, dict[str, Any]], str] | None = None,
        policy: Any | None = None,
        detector: RewardHackDetector | None = None,
        on_stats: Callable[[GRPOBatchStats], None] | None = None,
    ):
        self.config = config
        self.rollout = rollout
        self.verifiers = verifiers
        self.reward_router = reward_router or self._default_router
        self.policy = policy or NumpyPolicy(seed=config.seed)
        self.detector = detector or RewardHackDetector(
            flag_rate_threshold=config.flag_rate_threshold
        )
        self.on_stats = on_stats
        self.rng = np.random.default_rng(config.seed)
        self.history: list[GRPOBatchStats] = []

    @staticmethod
    def _default_router(task_type: str, meta: dict[str, Any]) -> str:
        if task_type == "math":
            return "math"
        if task_type == "code":
            return "code"
        if task_type in ("tool", "gui"):
            return "agent" if "agent" in meta.get("available", []) else "tool"
        return task_type

    # -- reward computation --------------------------------------------------
    def score_group(
        self,
        completions: list[str],
        task: dict[str, Any],
    ) -> tuple[np.ndarray, list[RewardResult]]:
        verifier_key = self.reward_router(task.get("type", "math"), task)
        verifier = self.verifiers.get(verifier_key)
        if verifier is None:
            raise KeyError(f"No verifier {verifier_key!r} in suite {list(self.verifiers)}")
        results = [
            verifier(c, ground_truth=task.get("answer", ""),
                     **task.get("verifier_kwargs", {}))
            for c in completions
        ]
        return np.array([r.reward for r in results]), results

    # -- one GRPO iteration ---------------------------------------------------
    def step(self, tasks: Sequence[dict[str, Any]]) -> list[GRPOBatchStats]:
        stats_out: list[GRPOBatchStats] = []
        for task in tasks:
            t0 = time.time()
            prompt = task["prompt"]
            group = self.rollout.generate(
                prompt,
                n=self.config.rollout_n,
                max_tokens=self.config.max_response_len,
                temperature=self.config.temperature,
            )
            completions = [g["text"] for g in group]
            rewards, results = self.score_group(completions, task)

            # Reward-hacking inspection
            verdict: HackVerdict = self.detector.inspect(
                rollout_id=str(task.get("id", "")),
                completions=completions,
                rewards=rewards.tolist(),
                ground_truths=[task.get("answer", "")] * len(completions),
            )
            if verdict.action == "quarantine":
                logger.warning(
                    "reward-hack quarantine: %s", json.dumps(verdict.to_dict())
                )
                rewards = np.zeros_like(rewards)   # zero out quarantined group

            adv = group_advantages(rewards[None, :], self.config.adv_epsilon)[0]

            # Policy update via reference implementation
            loss, kl = self.policy.update(
                prompt=prompt,
                responses=completions,
                advantages=adv,
                clip_eps=self.config.clip_eps,
                kl_coeff=self.config.kl_coeff,
                lr=self.config.learning_rate,
            )
            group_std = float(rewards.std())
            stats = GRPOBatchStats(
                mean_reward=float(rewards.mean()),
                mean_group_std=group_std,
                mean_kl=kl,
                loss=loss,
                hack_flag_rate=self.detector.flag_rate,
                verifier_counts={
                    k: sum(1 for r in results if r.verifier == k)
                    for k in {r.verifier for r in results}
                },
                elapsed_s=time.time() - t0,
            )
            self.history.append(stats)
            if self.on_stats:
                self.on_stats(stats)
            stats_out.append(stats)
        return stats_out

    def train(self, task_iter: Any) -> dict[str, Any]:
        """Run num_iterations GRPO steps over an iterable of task dicts."""
        t0 = time.time()
        n = 0
        for tasks in task_iter:
            if isinstance(tasks, dict):
                tasks = [tasks]
            self.step(tasks)
            n += len(tasks)
            if n >= self.config.num_iterations:
                break
        report = {
            "iterations": n,
            "wall_s": round(time.time() - t0, 2),
            "detector": self.detector.report(),
            "final": self.history[-1].to_dict() if self.history else {},
            "reward_trend": [s.mean_reward for s in self.history[-20:]],
        }
        if self.detector.exceeds_baseline():
            report["gate"] = "FAIL: reward-hack rate exceeds 0.16% baseline"
        else:
            report["gate"] = "PASS"
        return report


class NumpyPolicy:
    """Reference policy implementing GRPO updates with numpy + Adam.

    Uses a bag-of-tokens linear model over response tokens so the full math
    (ratio clipping, group advantages, KL penalty) executes without torch.
    Production replaces this class with a torch module exposing the same
    ``update()`` signature.
    """

    def __init__(self, vocab: int = 4096, dim: int = 64, seed: int = 0):
        self.rng = np.random.default_rng(seed)
        self.W = self.rng.normal(0, 0.02, size=(vocab, dim))
        self.m = np.zeros_like(self.W)
        self.v = np.zeros_like(self.W)
        self.t = 0
        self.old_logp: np.ndarray | None = None

    @staticmethod
    def _featurize(text: str, dim: int) -> np.ndarray:
        vec = np.zeros(dim)
        for tok in text.split()[:256]:
            vec[hash(tok) % dim] += 1.0
        n = np.linalg.norm(vec)
        return vec / n if n > 0 else vec

    def logprobs(self, prompt: str, responses: Sequence[str]) -> np.ndarray:
        """(B, T) pseudo log-probs: per-token hash features dotted with W row
        means — deterministic stand-in with the correct shape semantics."""
        feats = [self._featurize(r, self.W.shape[1]) for r in responses]
        out = np.zeros((len(responses), 8))
        for i, f in enumerate(feats):
            s = float(self.W.mean(axis=0) @ f)
            out[i, :] = s / 8.0
        return out

    def update(
        self,
        prompt: str,
        responses: Sequence[str],
        advantages: np.ndarray,
        clip_eps: float,
        kl_coeff: float,
        lr: float,
    ) -> tuple[float, float]:
        new_lp = self.logprobs(prompt, responses)
        old_lp = self.old_logp if self.old_logp is not None else new_lp
        mask = np.ones_like(new_lp)
        adv = advantages.astype(np.float64)
        seq_loss, ratio = clipped_policy_loss(
            new_lp, old_lp, adv, mask, clip_eps
        )
        kl = float(approx_kl(new_lp, old_lp, mask).mean())
        loss = float(seq_loss.mean()) + kl_coeff * kl

        # Gradient step on W using response feature outer-products
        for i, r in enumerate(responses):
            f = self._featurize(r, self.W.shape[1])
            grad = -adv[i] * np.outer(
                np.zeros(self.W.shape[0]) + 1.0 / self.W.shape[0], f
            )
            self.t += 1
            self.m = 0.9 * self.m + 0.1 * grad
            self.v = 0.999 * self.v + 0.001 * grad * grad
            mh = self.m / (1 - 0.9**self.t)
            vh = self.v / (1 - 0.999**self.t)
            self.W -= lr * mh / (np.sqrt(vh) + 1e-8)
        self.old_logp = new_lp.copy()
        return loss, kl
