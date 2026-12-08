"""ECHO-style predictive world-model objective.

Trains the agent to predict tool/environment transitions *before* acting:

    given state s_t and candidate action a: predict s_{t+1} (observation
    delta, tool output, GUI change) — then act, compare prediction with
    reality, and feed the surprise signal back as:

      * a training loss (world-model heads on the backbone)
      * an uncertainty estimate used by the test-time controller
      * a reward-hacking signal (actions whose outcomes the model
        "already knew too precisely" may indicate verifier probing)

The world model is a trainable transition predictor with:
  - deterministic state encoder (hash-bag + structural features)
  - Gaussian transition heads (mean, logvar) → NLL loss
  - horizon-H rollout loss for multi-step prediction
"""

from __future__ import annotations

import json
import logging
import math
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class Transition:
    state: dict[str, Any]
    action: str
    next_state: dict[str, Any]
    tool_output: str = ""
    done: bool = False
    ts: float = field(default_factory=time.time)


@dataclass
class Prediction:
    predicted_next: np.ndarray
    logvar: np.ndarray
    actual_next: np.ndarray
    nll: float
    surprise: float          # normalized prediction error
    horizon: int = 1

    @property
    def confident(self) -> bool:
        return self.surprise < 1.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "nll": round(self.nll, 5),
            "surprise": round(self.surprise, 5),
            "confident": self.confident,
            "horizon": self.horizon,
        }


class StateEncoder:
    """Deterministic encoder: dict state -> fixed vector.

    Combines a hash-bag over string values with numeric features and a
    structural key signature — stable across processes (Python hash() is
    salted, so we use blake2b instead).
    """

    def __init__(self, dim: int = 128):
        self.dim = dim

    @staticmethod
    def _stable_hash(s: str) -> int:
        import hashlib

        return int.from_bytes(hashlib.blake2b(s.encode(), digest_size=8).digest(),
                              "little")

    def encode(self, state: dict[str, Any]) -> np.ndarray:
        v = np.zeros(self.dim)
        for key, val in state.items():
            k = self._stable_hash(str(key)) % self.dim
            v[k] += 1.0
            if isinstance(val, (int, float)):
                v[(k + 1) % self.dim] += math.tanh(float(val))
                v[(k + 2) % self.dim] += 1.0
            elif isinstance(val, str):
                for tok in val.lower().split()[:32]:
                    v[self._stable_hash(tok) % self.dim] += 1.0
            elif isinstance(val, (list, tuple)):
                v[(k + 3) % self.dim] += len(val) / 10.0
        n = np.linalg.norm(v)
        return v / n if n > 0 else v


class WorldModel:
    """Gaussian transition model: (z_t, a) -> (mu, logvar) of z_{t+1}.

    Linear factors fit by ridge regression on observed transitions; the
    NLL loss trains the uncertainty calibration. Supports H-step rollout by
    iterative composition.
    """

    def __init__(
        self,
        dim: int = 128,
        action_dim: int = 32,
        horizon: int = 4,
        ridge: float = 1e-3,
        seed: int = 0,
    ):
        self.dim = dim
        self.action_dim = action_dim
        self.horizon = horizon
        self.ridge = ridge
        self.encoder = StateEncoder(dim=dim)
        self.rng = np.random.default_rng(seed)
        # Transition: z' = z W_a + a W_b + b   (learned least squares)
        self.Wa = np.eye(dim)
        self.Wb = np.zeros((action_dim, dim))
        self.bias = np.zeros(dim)
        self.logvar = np.zeros(dim) - 2.0   # init: low uncertainty
        self.fitted = False
        self.train_nll = float("nan")

    # -- action encoding -----------------------------------------------------
    def encode_action(self, action: str) -> np.ndarray:
        v = np.zeros(self.action_dim)
        for tok in action.lower().split()[:16]:
            v[int.from_bytes(
                __import__("hashlib").blake2b(tok.encode(), digest_size=4).digest(),
                "little",
            ) % self.action_dim] += 1.0
        n = np.linalg.norm(v)
        return v / n if n > 0 else v

    # -- fitting -------------------------------------------------------------
    def fit(self, transitions: Sequence[Transition]) -> dict[str, float]:
        """Ridge-regress next-state embeddings on (state, action) features."""
        if not transitions:
            return {"n": 0.0}
        Xs, Xa, Y = [], [], []
        for t in transitions:
            Xs.append(self.encoder.encode(t.state))
            Xa.append(self.encode_action(t.action))
            Y.append(self.encoder.encode(t.next_state))
        Z = np.stack(Xs)
        A = np.stack(Xa)
        Y = np.stack(Y)
        # Solve for Wa, Wb jointly: Y = Z Wa + A Wb + 1 b'
        F = np.concatenate([Z, A, np.ones((len(Z), 1))], axis=1)  # (N, d+a+1)
        reg = self.ridge * np.eye(F.shape[1])
        # ridge solution: W = (F'F + reg)^-1 F'Y
        W = np.linalg.solve(F.T @ F + reg, F.T @ Y)               # (d+a+1, d)
        d = self.dim
        self.Wa = W[:d]
        self.Wb = W[d : d + self.action_dim]
        self.bias = W[-1]
        # residual log-variance
        pred = F @ W
        resid = Y - pred
        self.logvar = np.log(resid.var(axis=0) + 1e-6)
        self.train_nll = float(
            0.5 * np.mean(
                (resid**2) / np.exp(self.logvar) + self.logvar + math.log(2 * math.pi)
            )
        )
        self.fitted = True
        report = {"n": float(len(transitions)),
                  "train_nll": round(self.train_nll, 5)}
        logger.info("world model fit: %s", json.dumps(report))
        return report

    # -- prediction ----------------------------------------------------------
    def step_predict(self, state: dict[str, Any], action: str) -> tuple[np.ndarray, np.ndarray]:
        z = self.encoder.encode(state)
        a = self.encode_action(action)
        mu = z @ self.Wa + a @ self.Wb + self.bias
        return mu, self.logvar

    def predict_transition(
        self, state: dict[str, Any], action: str, actual_next: dict[str, Any]
    ) -> Prediction:
        mu, logvar = self.step_predict(state, action)
        z_actual = self.encoder.encode(actual_next)
        resid = z_actual - mu
        nll = float(
            0.5 * np.mean(resid**2 / np.exp(logvar) + logvar + math.log(2 * math.pi))
        )
        # normalized surprise: mahalanobis-ish per-dim
        surprise = float(np.mean(resid**2 / (np.exp(logvar) + 1e-6)))
        return Prediction(
            predicted_next=mu, logvar=logvar, actual_next=z_actual,
            nll=nll, surprise=surprise,
        )

    def rollout(
        self, state: dict[str, Any], actions: Sequence[str], actual_states: Sequence[dict[str, Any]]
    ) -> list[Prediction]:
        """H-step prediction: feed predicted states forward, score against
        actual trajectory (ECHO multi-step objective)."""
        preds: list[Prediction] = []
        cur = state
        for i, action in enumerate(actions[: self.horizon]):
            mu, logvar = self.step_predict(cur, action)
            actual = actual_states[i] if i < len(actual_states) else {}
            z_actual = self.encoder.encode(actual)
            resid = z_actual - mu
            nll = float(0.5 * np.mean(
                resid**2 / np.exp(logvar) + logvar + math.log(2 * math.pi)))
            surprise = float(np.mean(resid**2 / (np.exp(logvar) + 1e-6)))
            preds.append(Prediction(mu, logvar, z_actual, nll, surprise,
                                    horizon=i + 1))
            # closed-loop: continue from predicted state
            cur = {"pred": mu.tobytes().hex()[:64], "_vec": mu}
        return preds

    # -- training loop -------------------------------------------------------
    def train(
        self,
        trajectories: Sequence[Sequence[Transition]],
        epochs: int = 20,
        lr: float = 1e-2,
    ) -> dict[str, Any]:
        """Online SGD variant of fit() for streaming data (NLL objective)."""
        flat = [t for tr in trajectories for t in tr]
        if not flat:
            return {"epochs": 0, "n": 0}
        history = []
        for epoch in range(epochs):
            self.rng.shuffle(flat)
            total = 0.0
            for t in flat:
                z = self.encoder.encode(t.state)
                a = self.encode_action(t.action)
                y = self.encoder.encode(t.next_state)
                mu = z @ self.Wa + a @ self.Wb + self.bias
                resid = y - mu
                var = np.exp(self.logvar)
                nll = 0.5 * np.mean(resid**2 / var + self.logvar)
                # gradients
                g_mu = (resid / var) / self.dim
                self.Wa -= lr * np.outer(z, g_mu)
                self.Wb -= lr * np.outer(a, g_mu)
                self.bias -= lr * g_mu
                self.logvar -= lr * 0.5 * (resid**2 / var - 1.0) / self.dim
                total += float(nll)
            history.append(total / len(flat))
        self.train_nll = history[-1]
        self.fitted = True
        return {"epochs": epochs, "n": len(flat),
                "nll_first": round(history[0], 5),
                "nll_last": round(history[-1], 5)}

    # -- integration hooks ---------------------------------------------------
    def surprise_signal(self, prediction: Prediction) -> float:
        """Clipped surprise in [0, 1] for reward shaping / uncertainty."""
        return float(min(prediction.surprise / 5.0, 1.0))

    def pre_action_confidence(self, state: dict[str, Any], action: str) -> float:
        """Uncertainty of the model *before* acting (used by TTS budget).

        Maps mean log-variance through a logistic so the value is always a
        calibrated probability in [0, 1]:
            conf = 1 / (1 + exp(mean_logvar))
        (logvar = 0 -> 0.5, low variance -> confident, high -> unsure).
        """
        _, logvar = self.step_predict(state, action)
        mean_lv = float(np.mean(logvar))
        return float(1.0 / (1.0 + np.exp(np.clip(mean_lv, -50, 50))))


class ECHOTrainer:
    """Orchestrates ECHO training: collect transitions -> fit world model ->
    emit surprise-weighted losses for the backbone's world-model heads."""

    def __init__(self, world_model: WorldModel | None = None,
                 loss_weight: float = 0.1, horizon: int = 4):
        self.world_model = world_model or WorldModel(horizon=horizon)
        self.loss_weight = loss_weight
        self.trajectories: list[list[Transition]] = []
        self.reports: list[dict[str, Any]] = []

    def observe(self, trajectory: Sequence[Transition]) -> None:
        if trajectory:
            self.trajectories.append(list(trajectory))

    def learn(self, epochs: int = 20) -> dict[str, Any]:
        report = self.world_model.train(self.trajectories, epochs=epochs)
        report["loss_weight"] = self.loss_weight
        report["trajectories"] = len(self.trajectories)
        self.reports.append(report)
        return report

    def score_trajectory(
        self, trajectory: Sequence[Transition]
    ) -> dict[str, Any]:
        """ECHO objective evaluation over one trajectory."""
        if not self.world_model.fitted:
            return {"scored": False, "reason": "world model not fitted"}
        states = [t.state for t in trajectory]
        actions = [t.action for t in trajectory]
        nexts = [t.next_state for t in trajectory]
        preds = self.world_model.rollout(states[0], actions, nexts)
        surprises = [p.surprise for p in preds]
        return {
            "scored": True,
            "steps": len(trajectory),
            "mean_surprise": round(float(np.mean(surprises)), 5),
            "max_surprise": round(float(np.max(surprises)), 5),
            "horizon": len(preds),
            "weighted_loss": round(
                self.loss_weight * float(np.mean([p.nll for p in preds])), 5
            ),
        }
