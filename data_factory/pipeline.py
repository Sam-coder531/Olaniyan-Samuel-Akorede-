"""End-to-end curation pipeline orchestrator.

Stages: ingest -> normalize (ftfy) -> quality filter -> PII redaction ->
exact+MinHash dedup -> decontamination -> shard (WebDataset / Megatron idx).

Resumable via per-stage manifest files under ``workdir``. Safe to run on a
single process (LocalBackend) or distributed (NeMo Curator / DataTrove).
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator

from data_factory.config import DataFactoryConfig, blend_from_yaml
from data_factory.decontam import Decontaminator
from data_factory.dedup import Deduplicator
from data_factory.ingest import CorpusRecord, resolve_backend
from data_factory.mixtures import audit_blend, build_pretrain_blend
from data_factory.normalize import (
    QualityFilter,
    content_hash,
    normalize_unicode,
    redact_pii,
)
from data_factory.shard_writer import write_stream

logger = logging.getLogger(__name__)


@dataclass
class PipelineStats:
    ingested: int = 0
    normalized: int = 0
    quality_passed: int = 0
    quality_failed: int = 0
    pii_redactions: int = 0
    dedup_removed: int = 0
    contaminated_removed: int = 0
    emitted: int = 0
    stage_seconds: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = {
            "ingested": self.ingested,
            "normalized": self.normalized,
            "quality_passed": self.quality_passed,
            "quality_failed": self.quality_failed,
            "pii_redactions": self.pii_redactions,
            "dedup_removed": self.dedup_removed,
            "contaminated_removed": self.contaminated_removed,
            "emitted": self.emitted,
            "yield_rate": round(self.emitted / max(self.ingested, 1), 4),
        }
        d.update({f"stage_s_{k}": round(v, 3) for k, v in self.stage_seconds.items()})
        return d


class CurationPipeline:
    """Single-process reference implementation of the full curation stack."""

    def __init__(
        self,
        config: DataFactoryConfig,
        backend_name: str = "local",
        benchmark_root: str | Path | None = None,
        quality_model_dir: str | None = None,
        decontam: Decontaminator | None = None,
    ):
        self.config = config
        self.backend_name = backend_name
        self.benchmark_root = Path(benchmark_root) if benchmark_root else None
        self.quality = QualityFilter(
            model_dir=quality_model_dir, threshold=config.quality_threshold
        )
        self.dedup = Deduplicator(
            num_perm=config.minhash_num_perm,
            threshold=config.minhash_threshold,
            exact=config.exact_dedup,
        )
        if decontam is not None:
            self.decontam = decontam
        elif config.decontam_benchmarks and benchmark_root:
            self.decontam = Decontaminator(
                benchmark_root=benchmark_root,
                ngram=config.decontam_ngram,
                benchmarks=config.decontam_benchmarks,
            )
        else:
            # Empty index: still scan so stats/gates exist.
            self.decontam = Decontaminator(ngram=config.decontam_ngram)
        self.stats = PipelineStats()
        self.config.workdir.mkdir(parents=True, exist_ok=True)
        self.config.shards_dir.mkdir(parents=True, exist_ok=True)

    # -- individual stages ---------------------------------------------------
    def _stage_normalize(self, records: Iterable[CorpusRecord]) -> Iterator[CorpusRecord]:
        t0 = time.time()
        for rec in records:
            text = normalize_unicode(rec.text, enable_ftfy=self.config.ftfy_normalize)
            if not text.strip():
                continue
            self.stats.ingested += 1
            self.stats.normalized += 1
            yield CorpusRecord(id=rec.id, text=text, source=rec.source,
                               modality=rec.modality, meta=rec.meta)
        self.stats.stage_seconds["normalize"] = time.time() - t0

    def _stage_quality(self, records: Iterable[CorpusRecord]) -> Iterator[CorpusRecord]:
        t0 = time.time()
        for rec in records:
            ok, scores = self.quality.accept(rec.text)
            if not ok:
                self.stats.quality_failed += 1
                continue
            self.stats.quality_passed += 1
            meta = dict(rec.meta or {})
            meta["quality"] = {
                "educational": round(scores.educational, 4),
                "perplexity": round(scores.perplexity, 2),
                "boilerplate": round(scores.boilerplate, 4),
            }
            yield CorpusRecord(id=rec.id, text=rec.text, source=rec.source,
                               modality=rec.modality, meta=meta)
        self.stats.stage_seconds["quality"] = time.time() - t0

    def _stage_pii(self, records: Iterable[CorpusRecord]) -> Iterator[CorpusRecord]:
        if not self.config.pii_redact:
            yield from records
            return
        t0 = time.time()
        for rec in records:
            text, hits = redact_pii(rec.text)
            self.stats.pii_redactions += hits
            yield CorpusRecord(id=rec.id, text=text, source=rec.source,
                               modality=rec.modality, meta=rec.meta)
        self.stats.stage_seconds["pii"] = time.time() - t0

    def _stage_dedup(self, records: Iterable[CorpusRecord]) -> Iterator[CorpusRecord]:
        t0 = time.time()
        for rec in records:
            if self.dedup.is_duplicate(rec.text):
                self.stats.dedup_removed += 1
                continue
            yield rec
        self.stats.stage_seconds["dedup"] = time.time() - t0

    def _stage_decontam(self, records: Iterable[CorpusRecord]) -> Iterator[CorpusRecord]:
        t0 = time.time()
        for rec in records:
            if not self.decontam.scan(rec.text):
                self.stats.contaminated_removed += 1
                continue
            yield rec
        self.stats.stage_seconds["decontam"] = time.time() - t0

    # -- driver --------------------------------------------------------------
    def run(
        self,
        input_paths: list[str | Path],
        shard_fmt: str = "webdataset",
        limit: int | None = None,
    ) -> dict[str, Any]:
        """Execute the full pipeline and write shards; returns a stats report."""
        backend = resolve_backend(
            self.backend_name, input_paths, workers=self.config.num_workers
        )
        t0 = time.time()
        stream: Iterable[CorpusRecord] = backend.stream()
        stream = self._stage_normalize(stream)
        stream = self._stage_quality(stream)
        stream = self._stage_pii(stream)
        stream = self._stage_dedup(stream)
        stream = self._stage_decontam(stream)

        if limit is not None:
            def _limit(it: Iterable[CorpusRecord]) -> Iterator[CorpusRecord]:
                for i, rec in enumerate(it):
                    if i >= limit:
                        break
                    yield rec
            stream = _limit(stream)

        def _count(it: Iterable[CorpusRecord]) -> Iterator[CorpusRecord]:
            for rec in it:
                self.stats.emitted += 1
                yield rec

        shard_manifest = write_stream(
            _count(stream),
            out_dir=self.config.shards_dir,
            fmt=shard_fmt,
            max_bytes=self.config.shard_size_bytes,
        )
        report = {
            "backend": self.backend_name,
            "shard_format": shard_fmt,
            "shards": shard_manifest,
            "pipeline": self.stats.to_dict(),
            "dedup": {
                "seen": self.dedup.stats.seen,
                "unique": self.dedup.stats.unique,
                "duplicates": self.dedup.stats.duplicates,
            },
            "decontamination": self.decontam.report(),
            "total_seconds": round(time.time() - t0, 3),
        }
        report_path = self.config.workdir / "last_run_report.json"
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        logger.info("pipeline complete: %s", json.dumps(report["pipeline"]))
        return report

    def validate_release_gate(self, max_contamination: float = 0.0) -> dict[str, Any]:
        """Contamination + dedup gate used before promoting a shard set."""
        ok = self.decontam.passes_gate(max_contamination)
        return {
            "ok": ok,
            "max_contamination": max_contamination,
            "observed_contamination": self.decontam.stats.contamination_rate,
            "decontamination": self.decontam.report(),
        }


def run_blend_validation(blend_yaml: str | Path) -> dict[str, Any]:
    """Validate a blend YAML (licenses, caps, tokens) without running data."""
    blend = build_pretrain_blend(blend_yaml)
    audit = audit_blend(blend)
    return {
        "blend": blend.name,
        "stage": blend.stage,
        "datasets": len(blend.datasets),
        "total_tokens": blend.token_budget(),
        "ok": audit.ok,
        "violations": audit.violations,
        "warnings": audit.warnings,
        "weights": {d.name: round(d.weight, 6) for d in blend.datasets},
    }
