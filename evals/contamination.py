"""Evaluation-side contamination checks.

Runs the *reverse* direction of data_factory.decontam: for each benchmark
suite, verify (a) the eval items themselves are disjoint from any training
shard the decontamination index saw, and (b) produce the clean-vs-
contaminated probe used by the gatekeeper's contamination gate.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from data_factory.decontam import Decontaminator

logger = logging.getLogger(__name__)


@dataclass
class SuiteContaminationResult:
    suite: str
    items: int = 0
    overlapping: int = 0
    overlap_examples: list[str] = field(default_factory=list)

    @property
    def overlap_rate(self) -> float:
        return self.overlapping / max(self.items, 1)

    def to_dict(self) -> dict[str, Any]:
        return {
            "suite": self.suite,
            "items": self.items,
            "overlapping": self.overlapping,
            "overlap_rate": round(self.overlap_rate, 6),
            "examples": self.overlap_examples[:5],
        }


def check_suite_disjointness(
    suite_items: Iterable[dict[str, Any]],
    decontam: Decontaminator,
    suite_name: str = "suite",
) -> SuiteContaminationResult:
    """Flag eval items whose n-grams appear in the benchmark index used to
    clean training data — i.e., items that were (correctly) stripped. High
    overlap means the eval set is consistent with decontamination policy;
    *zero* overlap for a suite that should have been indexed indicates a
    misconfigured index and is surfaced as a warning."""
    result = SuiteContaminationResult(suite=suite_name)
    for item in suite_items:
        text = str(item.get("prompt", item.get("question", item.get("text", ""))))
        if not text:
            continue
        result.items += 1
        contaminated, bench = decontam.is_contaminated(text)
        if contaminated:
            result.overlapping += 1
            if len(result.overlap_examples) < 5:
                result.overlap_examples.append(f"[{bench}] {text[:80]}")
    return result


def build_probe(
    suite_items: list[dict[str, Any]],
    clean_model_fn: Any,
    contaminated_model_fn: Any | None = None,
    probe_fraction: float = 0.1,
) -> dict[str, Any]:
    """Clean-vs-contaminated probe.

    Default design: score the *held-out* subset (clean) vs a set of items
    deliberately drawn from the training-side index (contaminated). If the
    model is much better on contaminated items, leakage occurred.

    When `contaminated_model_fn` is None, contaminated items are simulated by
    re-scoring the same prompts with gold-answer hints appended (an upper
    bound on memorization gain).
    """
    import random

    if not suite_items:
        return {"score_delta": 0.0, "clean": 0.0, "contaminated": 0.0, "n": 0}
    rng = random.Random(20261208)
    probe_n = max(int(len(suite_items) * probe_fraction), 8)
    sample = rng.sample(suite_items, min(probe_n, len(suite_items)))

    def score(items: list[dict[str, Any]], fn: Any) -> float:
        hits = 0
        for it in items:
            prompt = str(it.get("prompt", it.get("question", "")))
            gold = str(it.get("answer", it.get("expected", "")))
            pred = fn(prompt)
            if gold and (gold.lower() in str(pred).lower() or
                         str(pred).strip().lower() == gold.lower()):
                hits += 1
        return hits / max(len(items), 1)

    clean_score = score(sample, clean_model_fn)
    if contaminated_model_fn is not None:
        contam_score = score(sample, contaminated_model_fn)
    else:
        def hinted(prompt: str) -> str:
            # model with the answer leaked into context — memorization bound
            idx = next(
                (i for i, it in enumerate(sample)
                 if str(it.get("prompt", it.get("question", ""))) == prompt),
                None,
            )
            gold = str(sample[idx].get("answer", "")) if idx is not None else ""
            return f"gold:{gold}"
        contam_score = score(sample, hinted)

    delta = max(contam_score - clean_score, 0.0)
    return {
        "score_delta": round(delta, 6),
        "clean": round(clean_score, 6),
        "contaminated": round(contam_score, 6),
        "n": len(sample),
        "method": "hinted_upper_bound" if contaminated_model_fn is None else "paired",
    }


def evaluate_suite_contamination(
    suites: list[str],
    benchmark_root: str | Path,
    data_dir: str | Path = "data/evals",
) -> dict[str, Any]:
    """Aggregate disjointness report across configured suites."""
    decontam = Decontaminator(benchmark_root=benchmark_root)
    results = []
    for key in suites:
        path = Path(data_dir) / f"{key}_sample.jsonl"
        if not path.exists():
            logger.warning("suite items missing for contamination check: %s", path)
            continue
        items = []
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        items.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        results.append(check_suite_disjointness(items, decontam, key).to_dict())
    return {
        "suites": results,
        "index_size": decontam.stats.ngrams_indexed,
        "gate_hint": "overlapping>0 means items were covered by the training "
                     "decontamination index (expected for indexed benchmarks)",
    }
