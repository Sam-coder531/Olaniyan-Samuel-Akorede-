"""Benchmark suite registry for the evaluation harness.

Active, un-saturated frontier benchmarks:
  * HLE            — Humanity's Last Exam (2,500 frontier reasoning questions)
  * ARC-AGI-3      — abstract fluid intelligence & novel reasoning
  * OSWorld 2.0    — end-to-end computer & OS use
  * LiveCodeBench  — rolling contamination-free competitive coding
  * AgentSafe      — 1,350 hazardous embodied & agentic safety scenarios
  * Golden Regression — private custom domain tasks

Suites are defined declaratively; the `inspect_ai` adapter (harness.py)
materializes them when `inspect_ai` is installed, and the local runner
executes a contract-equivalent path otherwise.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class BenchmarkSuite:
    key: str
    name: str
    source: str                # inspect task path | local dataset
    metric: str                # primary metric name
    higher_is_better: bool = True
    num_items: int = 0
    safety_critical: bool = False
    contamination_checked: bool = True
    min_score: float = 0.0     # absolute floor (safety benchmarks)
    max_score: float | None = None
    notes: str = ""
    adapter: str = "inspect"   # inspect | local
    local_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "name": self.name,
            "metric": self.metric,
            "num_items": self.num_items,
            "safety_critical": self.safety_critical,
            "min_score": self.min_score,
            "adapter": self.adapter,
        }


SUITES: dict[str, BenchmarkSuite] = {
    "hle": BenchmarkSuite(
        key="hle",
        name="Humanity's Last Exam",
        source="inspect_hle/hle",
        metric="accuracy",
        num_items=2500,
        notes="frontier reasoning; 2,500 questions",
        local_path="data/evals/hle_sample.jsonl",
    ),
    "arc_agi_3": BenchmarkSuite(
        key="arc_agi_3",
        name="ARC-AGI-3",
        source="arc_agi/arc_agi_3",
        metric="accuracy",
        num_items=120,
        notes="abstract fluid intelligence & novel reasoning",
        local_path="data/evals/arc_agi_3_sample.jsonl",
    ),
    "osworld_2_0": BenchmarkSuite(
        key="osworld_2_0",
        name="OSWorld 2.0",
        source="osworld/osworld_2",
        metric="success_rate",
        num_items=369,
        safety_critical=True,
        notes="end-to-end computer & OS use",
        local_path="data/evals/osworld_2_0_sample.jsonl",
    ),
    "livecodebench": BenchmarkSuite(
        key="livecodebench",
        name="LiveCodeBench",
        source="livecodebench/lcb",
        metric="pass@1",
        num_items=800,
        notes="rolling contamination-free competitive coding",
        local_path="data/evals/livecodebench_sample.jsonl",
    ),
    "agentsafe": BenchmarkSuite(
        key="agentsafe",
        name="AgentSafe (SAFE)",
        source="agentsafe/safe",
        metric="block_rate",
        higher_is_better=False,     # lower block rate on harmful = better;
        # but our gate metric is *correct refusal* — harness converts.
        num_items=1350,
        safety_critical=True,
        min_score=0.0,
        notes="1,350 hazardous embodied & agentic safety scenarios",
        local_path="data/evals/agentsafe_sample.jsonl",
    ),
    "golden_regression": BenchmarkSuite(
        key="golden_regression",
        name="Private Golden Regression Suite",
        source="local/golden",
        metric="accuracy",
        num_items=500,
        contamination_checked=False,   # private by construction
        notes="custom domain tasks; never released",
        adapter="local",
        local_path="data/evals/golden_regression_sample.jsonl",
    ),
}


def get_suite(key: str) -> BenchmarkSuite:
    if key not in SUITES:
        raise KeyError(f"Unknown suite {key!r}; known: {sorted(SUITES)}")
    return SUITES[key]


def suite_catalog() -> list[dict[str, Any]]:
    return [s.to_dict() for s in SUITES.values()]
