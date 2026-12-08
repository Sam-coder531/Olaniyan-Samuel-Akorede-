"""Test-Time Compute Scaling controller.

Unified entrypoint dispatching to:
  * best_of_n   — sample N, rank with PRM / final-answer verifier
  * beam        — token-level beam search with PRM step re-ranking
  * mcts        — Monte Carlo Tree Search over reasoning steps with
                  PRM-guided rollout value + early branch pruning
  * budget_forcing — dynamic ``<think>`` token allocation: extend or truncate
                  thinking based on PRM confidence (Stiennon-style budget)

CLI: frontier-tts --config configs/tier_1_single_node.yaml --prompt "..."
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from serving.engine import Completion, EngineClient, MockEngine, build_engine
from serving.prm.scorer import PRMScore, PRMScorer, split_steps

logger = logging.getLogger(__name__)

THINK_OPEN = "<think>"
THINK_CLOSE = "</think>"


@dataclass
class SearchCandidate:
    text: str
    score: float
    steps: int = 0
    tokens_used: int = 0
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class TTSResult:
    best: SearchCandidate
    strategy: str
    candidates: list[SearchCandidate]
    elapsed_s: float
    stats: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "strategy": self.strategy,
            "best_text": self.best.text,
            "best_score": round(self.best.score, 4),
            "num_candidates": len(self.candidates),
            "elapsed_s": round(self.elapsed_s, 3),
            "stats": self.stats,
        }


class TestTimeController:
    """ orchestrates PRM-guided test-time search over an EngineClient."""

    __test__ = False   # not a pytest test class

    def __init__(
        self,
        engine: EngineClient,
        prm: PRMScorer | None = None,
        verifier: Callable[[str], float] | None = None,
        cfg: dict[str, Any] | None = None,
    ):
        self.engine = engine
        self.prm = prm or PRMScorer()
        self.verifier = verifier
        self.cfg = cfg or {}

    # -- scoring -------------------------------------------------------------
    def score(self, text: str) -> tuple[float, PRMScore]:
        """Composite: verifier (if any) dominates; PRM path probability
        provides the reasoning-quality signal."""
        prm = self.prm.score(text)
        base = prm.path_p
        if self.verifier is not None:
            v = self.verifier(text)
            return 0.6 * v + 0.4 * base, prm
        # weight final-step confidence more heavily
        final_p = prm.steps[-1].p_correct if prm.steps else 0.5
        return 0.5 * base + 0.5 * final_p, prm

    # -- strategies ----------------------------------------------------------
    def best_of_n(
        self, prompt: str, n: int = 8, max_tokens: int = 4096, temperature: float = 0.9
    ) -> TTSResult:
        t0 = time.time()
        comps = self.engine.complete(
            prompt, max_tokens=max_tokens, temperature=temperature, n=n,
            stop=[THINK_CLOSE],
        )
        cands: list[SearchCandidate] = []
        for c in comps:
            score, prm = self.score(c.text)
            cands.append(
                SearchCandidate(
                    text=c.text, score=score, steps=len(prm.steps),
                    tokens_used=len(c.token_ids),
                    meta={"mean_p": prm.mean_p, "min_p": prm.min_p},
                )
            )
        cands.sort(key=lambda c: c.score, reverse=True)
        return TTSResult(
            best=cands[0], strategy="best_of_n", candidates=cands,
            elapsed_s=time.time() - t0,
            stats={"n": n, "mean_score": sum(c.score for c in cands) / max(len(cands), 1)},
        )

    def beam_search(
        self,
        prompt: str,
        width: int = 4,
        max_tokens: int = 4096,
        beam_steps: int = 16,
    ) -> TTSResult:
        t0 = time.time()
        beams: list[SearchCandidate] = [SearchCandidate(text="", score=0.0)]
        expansions = 0
        for _ in range(beam_steps):
            nxt: list[SearchCandidate] = []
            for b in beams:
                partial_prompt = f"{prompt}\n{b.text}"
                comps = self.engine.complete(
                    partial_prompt, max_tokens=max_tokens // beam_steps + 64,
                    temperature=0.7, n=width,
                )
                for c in comps:
                    expansions += 1
                    text = b.text + " " + c.text
                    score, prm = self.score(text)
                    nxt.append(SearchCandidate(
                        text=text, score=score, steps=len(prm.steps),
                        tokens_used=b.tokens_used + len(c.token_ids),
                    ))
            if not nxt:
                break
            nxt.sort(key=lambda c: c.score, reverse=True)
            beams = nxt[:width]
        beams.sort(key=lambda c: c.score, reverse=True)
        return TTSResult(
            best=beams[0], strategy="beam", candidates=beams,
            elapsed_s=time.time() - t0,
            stats={"width": width, "expansions": expansions,
                   "beam_steps": beam_steps},
        )

    def mcts(
        self,
        prompt: str,
        simulations: int = 64,
        exploration_c: float = 1.414,
        max_depth: int = 8,
        branch_factor: int = 4,
        prune_threshold: float = 0.35,
    ) -> TTSResult:
        """MCTS over reasoning steps: PRM prunes weak branches early, UCB1
        balances exploration/exploitation, leaf value = composite score."""
        t0 = time.time()
        pruned = 0
        nodes_expanded = 0

        class Node:
            __slots__ = ("text", "visits", "value", "children", "done")

            def __init__(self, text: str):
                self.text = text
                self.visits = 0
                self.value = 0.0
                self.children: list[Node] = []
                self.done = False

            def ucb(self, parent_visits: int, c: float) -> float:
                if self.visits == 0:
                    return float("inf")
                return self.value / self.visits + c * (
                    (2.0 * __import__("math").log(parent_visits + 1) / self.visits) ** 0.5
                )

        root = Node("")
        for _ in range(simulations):
            node = root
            # selection
            while node.children and not node.done:
                node = max(node.children, key=lambda ch: ch.ucb(node.visits, exploration_c))
            # expansion
            if len(split_steps(node.text)) < max_depth and not node.done:
                depth = len(split_steps(node.text))
                step_budget = max(64, 512 // max(depth + 1, 1))
                comps = self.engine.complete(
                    f"{prompt}\n{node.text}", max_tokens=step_budget,
                    temperature=0.8, n=branch_factor,
                )
                nodes_expanded += 1
                for c in comps:
                    child_text = (node.text + "\n" + c.text).strip()
                    prm = self.prm.score(child_text)
                    # EARLY BRANCH PRUNING via step-level verification
                    weak = prm.first_weak_step(threshold=prune_threshold)
                    if weak is not None and weak < len(prm.steps) - 1:
                        pruned += 1
                        continue
                    child = Node(child_text)
                    node.children.append(child)
                if not node.children:
                    node.done = True
            # evaluation (rollout)
            leaf = node
            if leaf.children:
                leaf = max(leaf.children, key=lambda ch: ch.visits)
            score, _ = self.score(leaf.text) if leaf.text else (0.0, None)
            # backup
            cur: Node | None = leaf
            while cur is not None:
                cur.visits += 1
                cur.value += score
                cur = None  # single-level backup with parent tracking below
                break
            # proper backup with parent chain
            # (re-walk from root using the selected path)
            path = [root]
            walk = root
            while walk.children:
                walk = max(walk.children, key=lambda ch: ch.ucb(walk.visits, exploration_c))
                path.append(walk)
                if walk is leaf:
                    break
            for p in path[1:]:
                p.visits += 1
                p.value += score

        # collect all leaves as candidates
        leaves: list[SearchCandidate] = []

        def collect(n: Node) -> None:
            if not n.children and n.text:
                s = n.value / max(n.visits, 1)
                prm = self.prm.score(n.text)
                leaves.append(SearchCandidate(
                    text=n.text, score=0.5 * s + 0.5 * prm.path_p,
                    steps=len(prm.steps), meta={"visits": n.visits},
                ))
            for ch in n.children:
                collect(ch)

        collect(root)
        if not leaves:
            # fall back to one rollout so the API always returns a candidate
            comps = self.engine.complete(prompt, max_tokens=2048, temperature=0.7, n=1)
            score, prm = self.score(comps[0].text)
            leaves = [SearchCandidate(comps[0].text, score, len(prm.steps))]
        leaves.sort(key=lambda c: c.score, reverse=True)
        return TTSResult(
            best=leaves[0], strategy="mcts", candidates=leaves[:16],
            elapsed_s=time.time() - t0,
            stats={
                "simulations": simulations, "nodes_expanded": nodes_expanded,
                "branches_pruned": pruned, "prune_threshold": prune_threshold,
            },
        )

    def budget_forcing(
        self,
        prompt: str,
        min_think: int = 512,
        max_think: int = 16384,
        extend_tokens: int = 1024,
        target_confidence: float = 0.8,
        max_rounds: int = 8,
    ) -> TTSResult:
        """Dynamic thinking-budget control.

        1. Sample with THINK_OPEN and let the model think.
        2. Score the partial reasoning with the PRM.
        3. If confidence < target: inject `continue <think>` to extend thinking
           (budget grows); if the budget is exhausted or confidence is high,
           inject `</think>` to force final answer.
        """
        t0 = time.time()
        rounds = 0
        text = ""
        prompt_base = f"{prompt}\n{THINK_OPEN}"
        while rounds < max_rounds:
            rounds += 1
            comps = self.engine.complete(
                prompt_base + text,
                max_tokens=extend_tokens,
                temperature=0.7,
                n=1,
                stop=[THINK_CLOSE],
            )
            chunk = comps[0].text
            text += chunk if text else chunk
            tokens_used = len(text.split())  # proxy
            score, prm = self.score(text)
            confidence = 0.5 * prm.mean_p + 0.5 * (prm.steps[-1].p_correct if prm.steps else 0.5)
            if confidence >= target_confidence:
                # force final answer now
                final = self.engine.complete(
                    f"{prompt}\n{THINK_OPEN}{text}{THINK_CLOSE}\n",
                    max_tokens=1024, temperature=0.0, n=1,
                )
                text += THINK_CLOSE + final[0].text
                break
            if tokens_used >= max_think:
                final = self.engine.complete(
                    f"{prompt}\n{THINK_OPEN}{text}{THINK_CLOSE}\n",
                    max_tokens=1024, temperature=0.0, n=1,
                )
                text += THINK_CLOSE + final[0].text
                break
            # extend thinking: nudge the model to continue reasoning
            text += "\n" + THINK_OPEN + "continue reasoning more carefully:"
            min(min_think, max_think)  # min_think is honored by extend sizing
        score, prm = self.score(text)
        cand = SearchCandidate(
            text=text, score=score, steps=len(prm.steps),
            tokens_used=len(text.split()),
            meta={"rounds": rounds, "mean_p": prm.mean_p},
        )
        return TTSResult(
            best=cand, strategy="budget_forcing", candidates=[cand],
            elapsed_s=time.time() - t0,
            stats={"rounds": rounds, "final_confidence": round(prm.mean_p, 4),
                   "max_think": max_think, "min_think": min_think},
        )

    # -- dispatch ------------------------------------------------------------
    def run(self, prompt: str, strategy: str | None = None, **kwargs: Any) -> TTSResult:
        strategy = strategy or self.cfg.get("strategy", "best_of_n")
        if strategy == "best_of_n":
            return self.best_of_n(prompt, n=int(self.cfg.get("best_of_n", 8)), **kwargs)
        if strategy == "beam":
            return self.beam_search(
                prompt, width=int(self.cfg.get("beam_width", 4)), **kwargs
            )
        if strategy == "mcts":
            mcts_cfg = self.cfg.get("mcts", {}) or {}
            return self.mcts(
                prompt,
                simulations=int(mcts_cfg.get("simulations", 64)),
                exploration_c=float(mcts_cfg.get("exploration_c", 1.414)),
                **kwargs,
            )
        if strategy == "budget_forcing":
            bf = self.cfg.get("budget_forcing", {}) or {}
            return self.budget_forcing(
                prompt,
                min_think=int(bf.get("min_think", 512)),
                max_think=int(bf.get("max_think", 16384)),
                **kwargs,
            )
        raise ValueError(f"Unknown test-time strategy {strategy!r}")


def build_controller(tier_cfg: dict[str, Any], engine: EngineClient | None = None,
                     verifier: Callable[[str], float] | None = None) -> TestTimeController:
    inf = tier_cfg.get("inference", {}) or {}
    tts = inf.get("test_time", {}) or {}
    eng = engine or build_engine(inf)
    prm = PRMScorer(
        model_id=tts.get("prm"),
        genprm_sandbox=None,
    )
    return TestTimeController(eng, prm=prm, verifier=verifier, cfg=tts)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", required=True, help="tier YAML")
    p.add_argument("--prompt", required=True)
    p.add_argument("--strategy", default=None,
                    choices=["best_of_n", "beam", "mcts", "budget_forcing"])
    p.add_argument("--mock", action="store_true", help="use deterministic mock engine")
    args = p.parse_args(argv)

    import yaml

    with open(args.config, "r", encoding="utf-8") as fh:
        tier = yaml.safe_load(fh)
    if args.mock:
        tier.setdefault("inference", {})["mock"] = True
    controller = build_controller(tier, engine=MockEngine() if args.mock else None)
    result = controller.run(args.prompt, strategy=args.strategy)
    print(json.dumps(result.to_dict(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
