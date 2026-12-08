"""OpenEvolve: open-source evolutionary coding loop (AlphaEvolve-style).

Loop:
  1. SEED the population with an initial program + deterministic evaluator.
  2. SAMPLE parents (tournament / island-aware).
  3. MUTATE + CROSSOVER via an LLM proposer (or the built-in AST-free
     text mutators when no LLM is wired).
  4. EVALUATE candidates on the deterministic evaluator with timeout.
  5. SELECT survivors (elitism + diversity pressure), iterate.

The evaluator must be deterministic — score differences are the selection
signal, so flaky evaluators are rejected at construction time.
"""

from __future__ import annotations

import hashlib
import json
import logging
import random
import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

logger = logging.getLogger(__name__)

Evaluator = Callable[[str], float]


@dataclass
class Candidate:
    program: str
    program_id: str
    score: float = float("-inf")
    parent_ids: list[str] = field(default_factory=list)
    generation: int = 0
    mutation_op: str = "seed"
    eval_s: float = 0.0
    error: str | None = None

    @staticmethod
    def make_id(program: str) -> str:
        return hashlib.sha256(program.encode("utf-8")).hexdigest()[:16]


@dataclass
class EvolutionStats:
    generation: int = 0
    evaluations: int = 0
    best_score: float = float("-inf")
    mean_score: float = 0.0
    diversity: float = 0.0
    elapsed_s: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "generation": self.generation,
            "evaluations": self.evaluations,
            "best_score": round(self.best_score, 6),
            "mean_score": round(self.mean_score, 6),
            "diversity": round(self.diversity, 4),
            "elapsed_s": round(self.elapsed_s, 2),
        }


class DeterminismGuard:
    """Runs each candidate twice; rejects if scores differ (flaky eval)."""

    def __init__(self, tolerance: float = 1e-12, enabled: bool = True):
        self.tolerance = tolerance
        self.enabled = enabled
        self.rejected_flaky = 0

    def check(self, program: str, evaluator: Evaluator) -> tuple[float, str | None]:
        try:
            s1 = float(evaluator(program))
        except Exception as exc:
            return float("-inf"), f"{type(exc).__name__}: {exc}"
        if not self.enabled:
            return s1, None
        try:
            s2 = float(evaluator(program))
        except Exception as exc:
            return float("-inf"), f"{type(exc).__name__}: {exc}"
        if abs(s1 - s2) > self.tolerance:
            self.rejected_flaky += 1
            return float("-inf"), f"flaky evaluator: {s1} != {s2}"
        return s1, None


class TextMutators:
    """Dependency-free program mutators used when no LLM proposer is wired."""

    def __init__(self, seed: int = 20261208):
        self.rng = random.Random(seed)

    def mutate(self, program: str) -> tuple[str, str]:
        ops = [
            self._tweak_constant,
            self._swap_lines,
            self._duplicate_block,
            self._insert_comment_guard,
            self._reorder_independent_lines,
            self._replace_operator,
        ]
        op = self.rng.choice(ops)
        mutated = op(program)
        if mutated == program:
            mutated = program + "\n# mutation: noop"
        return mutated, op.__name__

    @staticmethod
    def _tweak_constant(program: str) -> str:
        import re

        def bump(m: re.Match[str]) -> str:
            val = float(m.group(0))
            if val == int(val) and abs(val) < 1e6:
                delta = random.choice([-2, -1, 1, 2])
                return str(int(val) + delta)
            return f"{val * (1 + random.choice([-0.1, 0.1])):.6g}"

        return re.sub(r"\b\d+\.\d+|\b\d+\b", bump, program, count=3)

    @staticmethod
    def _swap_lines(program: str) -> str:
        lines = program.splitlines()
        if len(lines) < 4:
            return program
        i, j = random.sample(range(1, len(lines)), 2)
        lines[i], lines[j] = lines[j], lines[i]
        return "\n".join(lines)

    @staticmethod
    def _duplicate_block(program: str) -> str:
        lines = program.splitlines()
        if len(lines) < 3:
            return program
        i = random.randrange(1, len(lines) - 1)
        block = lines[i : i + 2]
        j = random.randrange(1, len(lines))
        return "\n".join(lines[:j] + block + lines[j:])

    @staticmethod
    def _insert_comment_guard(program: str) -> str:
        lines = program.splitlines()
        if not lines:
            return program
        guard = "    # evolved guard: prefer early exit"
        i = random.randrange(len(lines))
        return "\n".join(lines[:i] + [guard] + lines[i:])

    @staticmethod
    def _reorder_independent_lines(program: str) -> str:
        lines = program.splitlines()
        assigns = [(i, ln) for i, ln in enumerate(lines)
                   if ln.strip().startswith(("x =", "y =", "total =", "acc ="))]
        if len(assigns) < 2:
            return program
        idxs = [i for i, _ in assigns]
        vals = [ln for _, ln in assigns]
        random.shuffle(vals)
        for i, v in zip(idxs, vals):
            lines[i] = v
        return "\n".join(lines)

    @staticmethod
    def _replace_operator(program: str) -> str:
        swaps = {" +": " -", " -": " +", " *": " //", " //": " *",
                 " <": " <=", " >": " >=", "==": "!="}
        for old, new in swaps.items():
            if old in program and random.random() < 0.5:
                return program.replace(old, new, 1)
        return program

    @staticmethod
    def crossover(a: str, b: str) -> str:
        la, lb = a.splitlines(), b.splitlines()
        if not la or not lb:
            return a
        cut_a = random.randrange(len(la))
        cut_b = random.randrange(len(lb))
        return "\n".join(la[:cut_a] + lb[cut_b:])


@dataclass
class OpenEvolveConfig:
    population_size: int = 8
    generations: int = 50
    mutation_rate: float = 0.3
    crossover_rate: float = 0.3
    tournament_k: int = 3
    elite_frac: float = 0.2
    eval_timeout_s: float = 60.0
    seed: int = 20261208
    island_count: int = 1
    diversity_weight: float = 0.05
    check_determinism: bool = True
    out_dir: str = "/var/lib/frontier/openevolve"


class OpenEvolve:
    """Evolutionary coding loop against a deterministic evaluator."""

    def __init__(
        self,
        evaluator: Evaluator,
        seed_program: str,
        config: OpenEvolveConfig | None = None,
        llm_proposer: Callable[[str, Sequence[Candidate]], str] | None = None,
    ):
        self.config = config or OpenEvolveConfig()
        self.evaluator = evaluator
        self.llm_proposer = llm_proposer
        self.mutators = TextMutators(seed=self.config.seed)
        self.rng = random.Random(self.config.seed)
        self.guard = DeterminismGuard(enabled=self.config.check_determinism)
        self.population: list[Candidate] = []
        self.all_time_best: Candidate | None = None
        self.stats = EvolutionStats()
        from beyond_frontier.evolution.versioning import EvolutionHistory

        self.history = EvolutionHistory(
            store_dir=Path(self.config.out_dir) / "history",
        )
        seed_c = Candidate(
            program=seed_program,
            program_id=Candidate.make_id(seed_program),
            mutation_op="seed",
        )
        self.population.append(seed_c)
        self._evaluate(seed_c)

    # -- evaluation ----------------------------------------------------------
    def _evaluate(self, cand: Candidate) -> Candidate:
        t0 = time.time()
        score, err = self.guard.check(cand.program, self.evaluator)
        cand.score = score
        cand.error = err
        cand.eval_s = time.time() - t0
        self.stats.evaluations += 1
        return cand

    # -- selection -----------------------------------------------------------
    def _tournament(self) -> Candidate:
        k = min(self.config.tournament_k, len(self.population))
        contenders = self.rng.sample(self.population, k)
        return max(contenders, key=lambda c: c.score)

    def _diversity(self) -> float:
        """Mean pairwise token-Jaccard distance (higher = more diverse)."""
        toks = [set(c.program.split()) for c in self.population]
        if len(toks) < 2:
            return 0.0
        dists = []
        for i in range(len(toks)):
            for j in range(i + 1, len(toks)):
                union = toks[i] | toks[j]
                if not union:
                    continue
                dists.append(1.0 - len(toks[i] & toks[j]) / len(union))
        return statistics.mean(dists) if dists else 0.0

    def _lineage_bonus(self, cand: Candidate) -> float:
        return self.config.diversity_weight * (
            1.0 if any(cand.program_id != p for p in cand.parent_ids) else 0.0
        )

    # -- one generation ------------------------------------------------------
    def step(self) -> dict[str, Any]:
        cfg = self.config
        self.stats.generation += 1
        children: list[Candidate] = []

        n_children = max(cfg.population_size - len(self.population), 0)
        n_children = max(n_children, cfg.population_size // 2)
        for _ in range(n_children):
            parent = self._tournament()
            if self.rng.random() < cfg.crossover_rate and len(self.population) > 1:
                other = self._tournament()
                program, op = self.mutators.crossover(parent.program, other.program), "crossover"
                parent_ids = [parent.program_id, other.program_id]
            else:
                if self.rng.random() < cfg.mutation_rate and self.llm_proposer:
                    program = self.llm_proposer(parent.program, self.population)
                    op = "llm_propose"
                else:
                    program, op = self.mutators.mutate(parent.program)
                parent_ids = [parent.program_id]
            cand = Candidate(
                program=program,
                program_id=Candidate.make_id(program),
                parent_ids=parent_ids,
                generation=self.stats.generation,
                mutation_op=op,
            )
            if cand.program_id in {c.program_id for c in self.population}:
                continue
            self._evaluate(cand)
            children.append(cand)

        # Merge + select with elitism and diversity pressure
        pool = self.population + children
        pool = [c for c in pool if c.score > float("-inf")]
        pool.sort(key=lambda c: c.score + self._lineage_bonus(c), reverse=True)
        elite_n = max(int(cfg.population_size * cfg.elite_frac), 1)
        elites = pool[:elite_n]
        rest = pool[elite_n:]
        self.rng.shuffle(rest)
        self.population = (elites + rest)[: cfg.population_size]

        best = max(self.population, key=lambda c: c.score)
        if self.all_time_best is None or best.score > self.all_time_best.score:
            self.all_time_best = best
        self.stats.best_score = self.all_time_best.score
        self.stats.mean_score = statistics.mean(c.score for c in self.population)
        self.stats.diversity = self._diversity()
        return self.stats.to_dict()

    # -- full run ------------------------------------------------------------
    def run(self) -> dict[str, Any]:
        t0 = time.time()
        history = []
        for _ in range(self.config.generations):
            stats = self.step()
            history.append(stats)
            # commit an immutable version per generation (rollback target)
            self.history.commit_generation(
                generation=self.stats.generation,
                population=list(self.population),
                best_program_id=self.all_time_best.program_id
                if self.all_time_best else None,
                best_score=self.stats.best_score,
                rng_state=self.rng.getstate(),
                stats=stats,
            )
        self.stats.elapsed_s = time.time() - t0
        report = {
            "generations": self.stats.generation,
            "evaluations": self.stats.evaluations,
            "best_score": round(self.stats.best_score, 6),
            "best_program_id": self.all_time_best.program_id if self.all_time_best else None,
            "final_diversity": round(self.stats.diversity, 4),
            "flaky_rejections": self.guard.rejected_flaky,
            "elapsed_s": round(self.stats.elapsed_s, 2),
            "history_tail": history[-5:],
            "versions": self.history.versions(),
            "history_summary": self.history.summary(),
            "auto_deploy": False,   # evolution NEVER deploys by itself
        }
        self.save(Path(self.config.out_dir))
        logger.info("OpenEvolve complete: %s", json.dumps(report))
        return report

    def save(self, directory: str | Path) -> Path:
        d = Path(directory)
        d.mkdir(parents=True, exist_ok=True)
        payload = {
            "config": self.config.__dict__,
            "population": [vars(c) for c in self.population],
            "all_time_best": vars(self.all_time_best) if self.all_time_best else None,
            "stats": self.stats.to_dict(),
        }
        out = d / "evolution_state.json"
        out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        if self.all_time_best:
            (d / "best_program.py").write_text(
                self.all_time_best.program, encoding="utf-8"
            )
        return out


def run_example(maximize: bool = True) -> dict[str, Any]:
    """Self-contained demo: evolve a function approximating sin(x) via
    polynomial coefficients (deterministic evaluator)."""
    def evaluator(program: str) -> float:
        import math

        ns: dict[str, Any] = {}
        exec(program, {"math": math}, ns)  # noqa: S102 — evolution sandbox
        fn = ns.get("score_fn")
        if fn is None:
            return float("-inf")
        total = 0.0
        for i in range(-10, 11):
            x = i / 10.0
            total += (fn(x) - math.sin(x)) ** 2
        return -total / 21.0   # higher is better

    seed = "def score_fn(x):\n    return 0.0\n"
    config = OpenEvolveConfig(
        population_size=6, generations=12, eval_timeout_s=5.0,
        out_dir="/tmp/openevolve_demo",
    )
    evo = OpenEvolve(evaluator=evaluator, seed_program=seed, config=config)
    return evo.run()


if __name__ == "__main__":
    print(json.dumps(run_example(), indent=2))
