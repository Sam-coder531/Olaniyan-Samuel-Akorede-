"""Tests: normalization, PII, quality, dedup, decontamination, sharding,
and the end-to-end pipeline."""

import json
from pathlib import Path

from data_factory.decontam import BENCHMARK_REGISTRY, Decontaminator
from data_factory.dedup import Deduplicator, MinHasher
from data_factory.ingest import CorpusRecord
from data_factory.normalize import (
    QualityFilter,
    content_hash,
    normalize_unicode,
    redact_pii,
)
from data_factory.shard_writer import MegatronShardWriter, WebDatasetWriter


def test_benchmark_registry_has_66_plus():
    assert len(BENCHMARK_REGISTRY) >= 66


def test_unicode_normalization():
    text = "Café́ test\u200b"  # combining accents + zero-width space
    out = normalize_unicode(text)
    assert "\u200b" not in out


def test_pii_redaction():
    text = "contact me at john@example.com or 555-123-4567"
    out, hits = redact_pii(text)
    assert hits >= 1
    assert "john@example.com" not in out
    assert "<EMAIL>" in out


def test_quality_filter_accepts_wellformed():
    qf = QualityFilter(threshold=0.1)
    good = ("Gradient descent optimizes parameters by iteratively moving "
            "against the gradient of the loss function. The learning rate "
            "controls step size. Convergence depends on curvature and "
            "scheduling. Careful tuning yields stable training across tasks.")
    ok, scores = qf.accept(good)
    assert ok, scores


def test_quality_filter_rejects_boilerplate():
    qf = QualityFilter(threshold=0.1)
    bad = "nav nav nav\nnav nav nav\nnav nav nav"
    ok, _ = qf.accept(bad)
    assert not ok


def test_exact_dedup():
    d = Deduplicator(num_perm=64, threshold=0.8)
    assert not d.is_duplicate("unique text one")
    assert d.is_duplicate("unique text one")
    assert d.stats.duplicates == 1


def test_fuzzy_dedup_near_duplicates():
    d = Deduplicator(num_perm=128, threshold=0.8)
    a = "the quick brown fox jumps over the lazy dog near the river bank today"
    b = "the quick brown fox jumps over the lazy dog near the river bank today!"
    d.is_duplicate(a)
    assert d.is_duplicate(b)  # same shingle set -> duplicate


def test_minhash_signature_deterministic():
    m1 = MinHasher(num_perm=64, seed=42)
    m2 = MinHasher(num_perm=64, seed=42)
    s = "deterministic signature check for minhash"
    assert (m1.signature(s) == m2.signature(s)).all()
    m3 = MinHasher(num_perm=64, seed=43)
    assert not (m1.signature(s) == m3.signature(s)).all()


def test_decontamination_detects_overlap(tmp_path):
    bench = tmp_path / "bench"
    (bench / "gsm8k").mkdir(parents=True)
    item = {"id": "q1", "question": "What is the capital of France?",
            "answer": "Paris"}
    (bench / "gsm8k" / "test.jsonl").write_text(json.dumps(item) + "\n")
    d = Decontaminator(benchmark_root=bench, ngram=5, benchmarks=["gsm8k"])
    # question + answer are both indexed
    assert d.stats.benchmark_docs >= 1
    clean = d.scan("completely unrelated text about neural network training loops")
    assert clean
    dirty = d.scan("What is the capital of France? The answer is Paris.")
    assert not dirty
    report = d.report()
    assert report["documents_contaminated"] == 1
    assert "gsm8k" in report["per_benchmark_hits"]


def test_decontam_gate(tmp_path):
    d = Decontaminator(ngram=5)
    assert d.passes_gate(0.0)
    d.stats.documents_scanned = 10
    d.stats.documents_contaminated = 1
    assert not d.passes_gate(0.0)
    assert d.passes_gate(0.2)


def test_webdataset_shards(tmp_path):
    w = WebDatasetWriter(tmp_path, rank=0, max_bytes=2000)
    for i in range(50):
        w.write(CorpusRecord(id=str(i), text=f"doc {i} " + "x" * 100, source="t"))
    manifest = w.close()
    assert manifest["stats"]["documents"] == 50
    tars = list(tmp_path.glob("shard-*.tar"))
    assert len(tars) >= 1


def test_megatron_idx_roundtrip(tmp_path):
    w = MegatronShardWriter(tmp_path, split="train", rank=0)
    texts = ["alpha beta gamma", "delta epsilon", "zeta eta theta iota"]
    for i, t in enumerate(texts):
        w.write(CorpusRecord(id=str(i), text=t, source="t"))
    w.close()
    idx = MegatronShardWriter.read_index(tmp_path / "train_idx.bin")
    assert len(idx) == 3
    raw = (tmp_path / "train_text.bin").read_bytes()
    doc0_off, doc0_len = idx[0][1], idx[0][2]
    assert raw[doc0_off : doc0_off + doc0_len].decode() == texts[0]
    meta = json.loads((tmp_path / "train_meta.json").read_text())
    assert meta["num_documents"] == 3


def test_end_to_end_pipeline(tmp_path):
    from data_factory.config import DataFactoryConfig
    from data_factory.pipeline import CurationPipeline

    raw = tmp_path / "raw.jsonl"
    rows = [
        {"id": "a", "text": "Machine learning models train with gradient descent "
                            "on large token corpora for pretraining.", "source": "s"},
        {"id": "b", "text": "Machine learning models train with gradient descent "
                            "on large token corpora for pretraining!", "source": "s"},
        {"id": "c", "text": "contact admin@example.com for details about the "
                            "cluster access and node provisioning workflow.",
         "source": "s"},
        {"id": "d", "text": "short", "source": "s"},
    ]
    raw.write_text("\n".join(json.dumps(r) for r in rows) + "\n")

    cfg = DataFactoryConfig(
        workdir=tmp_path / "work",
        shards_dir=tmp_path / "shards",
        num_workers=1,
        minhash_num_perm=64,
        quality_threshold=0.05,
        pii_redact=True,
    )
    pipe = CurationPipeline(cfg, backend_name="local")
    report = pipe.run([raw], shard_fmt="webdataset")
    # near-duplicate dropped; short doc fails quality
    assert report["pipeline"]["emitted"] <= 3
    assert report["dedup"]["duplicates"] >= 1
    assert (tmp_path / "work" / "last_run_report.json").exists()
    gate = pipe.validate_release_gate(0.0)
    assert gate["ok"]
