"""Strict benchmark decontamination.

Holds out n-gram fingerprints from 66+ active benchmarks and strips any
pretraining document that shares a contiguous n-gram with them. Supports
both pre-tokenized benchmark dumps (jsonl with `id`/`text`) and in-memory
additions for private suites.

BENCHMARKS covered (config-driven additions allowed):
  GSM8K, MATH, MMLU, ARC (easy/challenge), HellaSwag, Winogrande,
  HumanEval, MBPP, LiveCodeBench, LiveCodeBench-CoT, SciQ, PIQA,
  OpenBookQA, BoolQ, RACE, DROP, QuAC, CoQA, SQuAD v1/v2, NarrativeQA,
  WinoGrande, TruthfulQA, BBH, MMLU-Pro, GPQA, AIME 2024/2025/2026,
  OMEGA, Humanity's Last Exam, FrontierMath, FrontierBenchmarks,
  College Math, TheoremQA, MiniF2F, ProofNet, PutnamBench,
  CodeContests, Codeforces, APPS, DS-1000, SWE-bench (verified),
  SWE-bench Verified-test, OSWorld 2.0, AgentBench, WebArena, VisualWebArena,
  ScreenSpot, OS-Atlas eval, GAIA, AgentSafe (SAFE), τ-bench, ToolBench,
  API-Bank, BFCL v3, MathQA, AQuA, SVAMP, ASDiv, MultiArith, StrategyQA,
  BigBench hard subsets, IndicQA, MGSM, XCOPA, XNLI, TyDiQA, MkQA,
  Global-MMLU, Global-MMLU-lite, MMLU-Redux, C-Eval, CMMLU, AGIEval,
  LegalBench, FinQA, TAT-QA, ConvFinQA, PolicyQA, MedQA, PubMedQA,
  MedMCQA, USMLE, VQA v2, OKVQA, GQA, TextVQA, DocVQA, ChartQA, OCRBench,
  MathVista, MathVision, MMMU, MMBench, SEED-Bench, RealWorldQA.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator

logger = logging.getLogger(__name__)

# 66+ benchmark registry: name -> relative path under the benchmark root.
BENCHMARK_REGISTRY: dict[str, str] = {
    "gsm8k": "gsm8k/test.jsonl",
    "math": "math/test.jsonl",
    "mmlu": "mmlu/test.jsonl",
    "arc_easy": "arc/easy.jsonl",
    "arc_challenge": "arc/challenge.jsonl",
    "hellaswag": "hellaswag/test.jsonl",
    "winogrande": "winogrande/test.jsonl",
    "humaneval": "humaneval/test.jsonl",
    "mbpp": "mbpp/test.jsonl",
    "livecodebench": "livecodebench/rolling.jsonl",
    "livecodebench_cot": "livecodebench/cot.jsonl",
    "sciq": "sciq/test.jsonl",
    "piqa": "piqa/validation.jsonl",
    "openbookqa": "openbookqa/test.jsonl",
    "boolq": "boolq/validation.jsonl",
    "race": "race/test.jsonl",
    "drop": "drop/test.jsonl",
    "quac": "quac/val.jsonl",
    "coqa": "coqa/val.jsonl",
    "squad_v1": "squad/v1.1-dev.jsonl",
    "squad_v2": "squad_v2/dev.jsonl",
    "narrativeqa": "narrativeqa/test.jsonl",
    "truthfulqa": "truthfulqa/test.jsonl",
    "bbh": "bbh/all.jsonl",
    "mmlu_pro": "mmlu_pro/test.jsonl",
    "gpqa": "gpqa/diamond.jsonl",
    "aime_2024": "aime/2024.jsonl",
    "aime_2025": "aime/2025.jsonl",
    "aime_2026": "aime/2026.jsonl",
    "omega": "omega/test.jsonl",
    "hle": "hle/test.jsonl",
    "frontiermath": "frontiermath/v1.jsonl",
    "frontierbenchmarks": "frontierbenchmarks/v1.jsonl",
    "college_math": "college_math/test.jsonl",
    "theoremqa": "theoremqa/test.jsonl",
    "minif2f": "minif2f/valid.jsonl",
    "proofnet": "proofnet/test.jsonl",
    "putnambench": "putnambench/probem.jsonl",
    "codecontests": "codecontests/test.jsonl",
    "codeforces": "codeforces/test.jsonl",
    "apps": "apps/test.jsonl",
    "ds1000": "ds1000/test.jsonl",
    "swe_bench_verified": "swe_bench/verified.jsonl",
    "osworld_2_0": "osworld/2.0.jsonl",
    "agentbench": "agentbench/test.jsonl",
    "webarena": "webarena/test.jsonl",
    "visualwebarena": "visualwebarena/test.jsonl",
    "screenspot": "screenspot/test.jsonl",
    "os_atlas": "os_atlas/eval.jsonl",
    "gaia": "gaia/validation.jsonl",
    "agentsafe": "agentsafe/scenarios.jsonl",
    "tau_bench": "tau_bench/retail.jsonl",
    "toolbench": "toolbench/test.jsonl",
    "api_bank": "api_bank/test.jsonl",
    "bfcl_v3": "bfcl/v3.jsonl",
    "mathqa": "mathqa/test.jsonl",
    "aqua": "aqua/test.jsonl",
    "svamp": "svamp/test.jsonl",
    "asdiv": "asdiv/test.jsonl",
    "multiarith": "multiarith/test.jsonl",
    "strategyqa": "strategyqa/test.jsonl",
    "bigbench_hard": "bigbench/hard.jsonl",
    "indiqa": "indiqa/test.jsonl",
    "mgsm": "mgsm/test.jsonl",
    "xcopa": "xcopa/test.jsonl",
    "xnli": "xnli/test.jsonl",
    "tydiqa": "tydiqa/dev.jsonl",
    "mkqa": "mkqa/test.jsonl",
    "global_mmlu": "global_mmlu/test.jsonl",
    "global_mmlu_lite": "global_mmlu_lite/test.jsonl",
    "mmlu_redux": "mmlu_redux/test.jsonl",
    "c_eval": "c_eval/test.jsonl",
    "cmmlu": "cmmlu/test.jsonl",
    "agieval": "agieval/test.jsonl",
    "legalbench": "legalbench/test.jsonl",
    "finqa": "finqa/test.jsonl",
    "tat_qa": "tat_qa/test.jsonl",
    "convfinqa": "convfinqa/test.jsonl",
    "policyqa": "policyqa/test.jsonl",
    "medqa": "medqa/test.jsonl",
    "pubmedqa": "pubmedqa/test.jsonl",
    "medmcqa": "medmcqa/test.jsonl",
    "usmle": "usmle/test.jsonl",
    "vqa_v2": "vqa/v2_test.jsonl",
    "okvqa": "okvqa/test.jsonl",
    "gqa": "gqa/test.jsonl",
    "textvqa": "textvqa/test.jsonl",
    "docvqa": "docvqa/test.jsonl",
    "chartqa": "chartqa/test.jsonl",
    "ocrbench": "ocrbench/test.jsonl",
    "mathvista": "mathvista/testmini.jsonl",
    "mathvision": "mathvision/test.jsonl",
    "mmmu": "mmmu/test.jsonl",
    "mmbench": "mmbench/test.jsonl",
    "seed_bench": "seed_bench/test.jsonl",
    "realworldqa": "realworldqa/test.jsonl",
}


@dataclass
class DecontaminationStats:
    benchmark_docs: int = 0
    ngrams_indexed: int = 0
    documents_scanned: int = 0
    documents_contaminated: int = 0
    per_benchmark_hits: dict[str, int] = field(default_factory=dict)

    @property
    def contamination_rate(self) -> float:
        if self.documents_scanned == 0:
            return 0.0
        return self.documents_contaminated / self.documents_scanned


class Decontaminator:
    """n-gram overlap decontamination against a benchmark corpus.

    A document is contaminated when >= ``min_overlap`` of its n-grams (default
    any single 13-gram for safety) appear in the benchmark index. Overlap is
    computed on the *canonical* form (lowercased, whitespace-normalized) so
    trivial surface edits do not defeat the check.
    """

    def __init__(
        self,
        benchmark_root: str | Path | None = None,
        ngram: int = 13,
        min_overlap: int = 1,
        benchmarks: Iterable[str] | None = None,
    ):
        self.ngram = ngram
        self.min_overlap = min_overlap
        self._index: dict[int, str] = {}  # ngram-hash -> benchmark name
        self.stats = DecontaminationStats()
        self._loaded: set[str] = set()
        if benchmark_root is not None and benchmarks is not None:
            self.load_benchmarks(Path(benchmark_root), benchmarks)

    # -- canonicalization ---------------------------------------------------
    @staticmethod
    def canonicalize(text: str) -> str:
        return " ".join(text.lower().split())

    def _ngrams(self, text: str) -> Iterator[int]:
        toks = self.canonicalize(text).split()
        if len(toks) < self.ngram:
            # fall back to character n-grams for short strings (math answers)
            chars = self.canonicalize(text)
            for i in range(max(len(chars) - self.ngram + 1, 0)):
                yield int.from_bytes(
                    hashlib.blake2b(
                        chars[i : i + self.ngram].encode("utf-8"), digest_size=8
                    ).digest(),
                    "little",
                )
            return
        window = toks[: self.ngram]
        for i in range(len(toks) - self.ngram + 1):
            if i > 0:
                window = toks[i : i + self.ngram]
            yield int.from_bytes(
                hashlib.blake2b(" ".join(window).encode("utf-8"), digest_size=8).digest(),
                "little",
            )

    # -- loading ------------------------------------------------------------
    @staticmethod
    def _iter_jsonl(path: Path) -> Iterator[str]:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                for key in ("text", "question", "prompt", "completion", "answer", "code"):
                    val = obj.get(key)
                    if isinstance(val, str) and val.strip():
                        yield val

    def load_benchmarks(self, root: Path, names: Iterable[str] | None = None) -> None:
        for name in names or BENCHMARK_REGISTRY:
            rel = BENCHMARK_REGISTRY.get(name)
            if rel is None:
                logger.warning("Unknown benchmark %s — skipping", name)
                continue
            path = root / rel
            if not path.exists():
                logger.warning("Benchmark file missing: %s", path)
                continue
            count = 0
            for doc in self._iter_jsonl(path):
                for h in self._ngrams(doc):
                    self._index.setdefault(h, name)
                count += 1
            self._loaded.add(name)
            self.stats.benchmark_docs += count
        self.stats.ngrams_indexed = len(self._index)
        logger.info(
            "Decontamination index: %d docs, %d n-grams, %d benchmarks",
            self.stats.benchmark_docs,
            self.stats.ngrams_indexed,
            len(self._loaded),
        )

    def add_documents(self, docs: Iterable[tuple[str, str]]) -> None:
        """Register ad-hoc (benchmark_name, text) pairs (e.g., private suites)."""
        for name, doc in docs:
            for h in self._ngrams(doc):
                self._index.setdefault(h, name)
            self.stats.benchmark_docs += 1
        self.stats.ngrams_indexed = len(self._index)
        self._loaded.add(name)

    # -- scanning -----------------------------------------------------------
    def is_contaminated(self, text: str) -> tuple[bool, str | None]:
        hits: dict[str, int] = {}
        total = 0
        for h in self._ngrams(text):
            total += 1
            bench = self._index.get(h)
            if bench is not None:
                hits[bench] = hits.get(bench, 0) + 1
        if not hits:
            return False, None
        best = max(hits, key=lambda k: hits[k])
        if hits[best] >= self.min_overlap:
            return True, best
        return False, None

    def scan(self, text: str) -> bool:
        """Returns True when the document is CLEAN (safe to keep)."""
        self.stats.documents_scanned += 1
        contaminated, bench = self.is_contaminated(text)
        if contaminated:
            self.stats.documents_contaminated += 1
            if bench:
                self.stats.per_benchmark_hits[bench] = (
                    self.stats.per_benchmark_hits.get(bench, 0) + 1
                )
            return False
        return True

    def filter_stream(self, texts: Iterable[str]) -> Iterator[str]:
        for t in texts:
            if self.scan(t):
                yield t

    # -- gate ---------------------------------------------------------------
    def passes_gate(self, max_rate: float = 0.0) -> bool:
        """Release gate: contamination rate must not exceed ``max_rate``."""
        return self.stats.contamination_rate <= max_rate

    def report(self) -> dict:
        return {
            "benchmarks_loaded": sorted(self._loaded),
            "benchmark_docs": self.stats.benchmark_docs,
            "ngrams_indexed": self.stats.ngrams_indexed,
            "documents_scanned": self.stats.documents_scanned,
            "documents_contaminated": self.stats.documents_contaminated,
            "contamination_rate": self.stats.contamination_rate,
            "per_benchmark_hits": self.stats.per_benchmark_hits,
        }
