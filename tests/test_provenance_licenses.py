"""Data provenance, licensing, and mixture caps: fail-closed audits,
commercial-safe blocking, FinePDFs <25% hard cap, DCVLM split, local
datasets with provenance, and decontamination probes."""

from __future__ import annotations

import json

import pytest

from data_factory.config import blend_from_yaml
from data_factory.mixtures import (
    audit_blend,
    commercial_safe_sources,
    dcvlm_mixture,
    load_dcvlm,
)
from data_factory.provenance import (
    DCVLM_REQUIRED_SPLIT,
    FINE_PDFS_MAX_SHARE,
    DocumentProvenance,
    LicenseError,
    ProvenanceError,
    build_manifest,
    sha256_text,
)

BLEND = "configs/data/pretraining_blend.yaml"


# ---------------------------------------------------------------------------
# provenance record
# ---------------------------------------------------------------------------
def _doc(i: int = 0) -> DocumentProvenance:
    return DocumentProvenance(
        source_name="web/commoncrawl",
        source_url="http://example.org/x",
        license="CC-BY-4.0",
        license_verified=True,
        attribution="author",
        collection_date="2026-01-01",
        retrieved_by="frontier-data",
        modality="text",
        document_id=f"doc-{i}",
        content_sha256=sha256_text(f"content-{i}"),
    )


def test_provenance_validate_and_roundtrip():
    p = _doc().validate()
    d = p.to_dict()
    p2 = DocumentProvenance.from_dict(d)
    assert p2.content_sha256 == p.content_sha256
    assert p2.commercial_safe is True


def test_provenance_missing_field_raises():
    d = _doc().to_dict()
    del d["license"]
    with pytest.raises(Exception):
        DocumentProvenance.from_dict(d).validate()


def test_provenance_unknown_license_fails_closed():
    p = DocumentProvenance(
        source_name="s", source_url="u", license="MyCustom-1.0",
        license_verified=False, attribution="a",
        collection_date="2026-01-01", retrieved_by="r", modality="text",
        document_id="d", content_sha256="0" * 64,
    )
    with pytest.raises(ProvenanceError, match="unknown license"):
        p.validate()


def test_provenance_commercial_safe_requires_verified():
    p = _doc()
    object.__setattr__(p, "license_verified", False) \
        if hasattr(p, "__setattr__") else None
    p.license_verified = False
    assert p.commercial_safe is False
    p.license_verified = True
    assert p.commercial_safe is True


# ---------------------------------------------------------------------------
# blend audits
# ---------------------------------------------------------------------------
def test_blend_yaml_validates():
    blend = blend_from_yaml(BLEND)
    audit = audit_blend(blend)
    assert audit.ok, audit.violations


def test_non_commercial_license_blocked():
    blend = blend_from_yaml(BLEND)
    bad_specs = [
        type(blend.datasets[0])(
            **{**blend.datasets[0].__dict__,
               "name": "dolma_3",
               "license": "OLMo 2.1 / AI2 ImpACT",
               "weight": 1.0},
        )
    ]
    bad = type(blend)(name="bad", stage=blend.stage, datasets=tuple(bad_specs))
    audit = audit_blend(bad)
    assert not audit.ok
    assert any("blocked license" in v for v in audit.violations)
    # commercial split excludes the blocked source
    allowed, blocked = commercial_safe_sources(bad)
    assert "dolma_3" in blocked
    assert "dolma_3" not in allowed


def test_unknown_license_fails_closed():
    blend = blend_from_yaml(BLEND)
    spec = type(blend.datasets[0])(
        **{**blend.datasets[0].__dict__, "name": "mystery",
           "license": "unknown", "weight": 1.0},
    )
    bad = type(blend)(name="bad", stage=blend.stage, datasets=(spec,))
    audit = audit_blend(bad, strict_commercial=True)
    assert not audit.ok
    assert any("unknown" in v for v in audit.violations)


def test_commercial_safe_sources_split():
    blend = blend_from_yaml(BLEND)
    allowed, blocked = commercial_safe_sources(blend)
    assert len(allowed) >= 5
    assert "fineweb_edu" in allowed
    assert all("dolma" not in a for a in allowed)
    assert isinstance(blocked, list)


def test_dolma_not_in_pretraining_blend():
    blend = blend_from_yaml(BLEND)
    names = [d.name for d in blend.datasets]
    assert "dolma_3" not in names
    assert "pixmo" not in names


def test_finepdfs_share_under_cap():
    blend = blend_from_yaml(BLEND)
    fp = next(d for d in blend.datasets if d.name == "finepdfs")
    assert fp.max_fraction == FINE_PDFS_MAX_SHARE == 0.25
    norm = blend.normalized()
    share = next(d.weight for d in norm.datasets if d.name == "finepdfs")
    assert share < 0.25


def test_manifest_rejects_over_cap_finepdfs():
    comps = [
        {"source_name": "web", "weight": 0.7, "doc_count": 10,
         "license": "Apache-2.0", "license_verified": True},
        {"source_name": "pdf", "weight": 0.3, "doc_count": 5,
         "license": "ODC-BY", "license_verified": True},
    ]
    with pytest.raises(LicenseError, match="FinePDFs"):
        build_manifest("m", comps, created_by="t", fine_pdfs_share=0.25)


def test_manifest_under_cap_passes_and_fingerprints():
    comps = [
        {"source_name": "web", "weight": 0.8, "doc_count": 10,
         "license": "Apache-2.0", "license_verified": True},
        {"source_name": "pdf", "weight": 0.2, "doc_count": 5,
         "license": "ODC-BY", "license_verified": True},
    ]
    m = build_manifest("m", comps, created_by="t", fine_pdfs_share=0.20)
    m.validate()
    assert m.commercial_safe() is True
    assert m.fingerprint() == m.fingerprint()


def test_manifest_blocks_unverified_licenses_in_commercial_mode():
    comps = [
        {"source_name": "web", "weight": 0.6, "doc_count": 10,
         "license": "Apache-2.0", "license_verified": True},
        {"source_name": "other", "weight": 0.4, "doc_count": 5,
         "license": "CC-BY-4.0", "license_verified": False},
    ]
    m = build_manifest("m", comps, created_by="t", enforce_commercial=True)
    assert m.blocked_sources == ["other"]
    assert [c.source_name for c in m.components] == ["web"]
    # remaining weights re-normalized to 1.0
    assert abs(sum(c.weight for c in m.components) - 1.0) < 1e-6


def test_manifest_rejects_wrong_weights():
    comps = [{"source_name": "web", "weight": 0.5, "doc_count": 1,
              "license": "Apache-2.0", "license_verified": True}]
    with pytest.raises(LicenseError, match="sum"):
        build_manifest("m", comps, created_by="t").validate()


# ---------------------------------------------------------------------------
# DCVLM
# ---------------------------------------------------------------------------
def test_dcvlm_required_split_constant():
    assert DCVLM_REQUIRED_SPLIT == {
        "train": 0.70, "val": 0.15, "test": 0.10, "unlabeled": 0.05,
    }
    assert sum(DCVLM_REQUIRED_SPLIT.values()) == pytest.approx(1.0)


def test_dcvlm_yaml_loads_and_sums_to_one():
    splits = load_dcvlm("configs/data/dcvlm_mixture.yaml")
    assert set(splits) == {
        "multimodal_instruction", "text_only",
        "image_caption_pairs", "interleaved_documents",
    }
    assert sum(splits.values()) == pytest.approx(1.0)
    assert splits["multimodal_instruction"] == 0.70
    # builder returns the same four-way proportions
    base = dcvlm_mixture()
    assert base == splits
    assert sum(base.values()) == pytest.approx(1.0)
    # required split constant (train/val/test/unlabeled) sums to 1 too
    assert sum(DCVLM_REQUIRED_SPLIT.values()) == pytest.approx(1.0)


def test_manifest_rejects_wrong_dcvlm_split():
    comps = [{"source_name": "web", "weight": 1.0, "doc_count": 10,
              "license": "Apache-2.0", "license_verified": True}]
    with pytest.raises(LicenseError, match="DCVLM"):
        build_manifest(
            "m", comps, created_by="t",
            docvlm_split={"train": 0.5, "val": 0.2, "test": 0.2,
                          "unlabeled": 0.1},
        ).validate()


def test_manifest_accepts_correct_dcvlm_split():
    comps = [{"source_name": "web", "weight": 1.0, "doc_count": 10,
              "license": "Apache-2.0", "license_verified": True}]
    m = build_manifest("m", comps, created_by="t",
                       docvlm_split=dict(DCVLM_REQUIRED_SPLIT))
    m.validate()


# ---------------------------------------------------------------------------
# local datasets with provenance
# ---------------------------------------------------------------------------
def test_local_datasets_written_with_provenance():
    from data_factory.local_datasets import ensure_local_datasets

    paths = ensure_local_datasets()
    fixture = paths["text"]
    rows = [json.loads(line) for line in fixture.read_text().splitlines()
            if line.strip()]
    assert len(rows) >= 10
    prov = rows[0]["provenance"]
    for key in ("source_name", "license", "attribution", "content_sha256",
                "modality", "document_id", "retrieved_by"):
        assert key in prov, f"missing provenance field {key}"
    assert prov["license"] in ("CC0-1.0", "CC-BY-4.0")
    # manifest sidecar exists and is valid
    man = json.loads(paths["manifest"].read_text())
    assert man["name"]
    # every row carries a content hash of correct length
    assert all(len(r["provenance"]["content_sha256"]) == 64 for r in rows)


# ---------------------------------------------------------------------------
# decontamination
# ---------------------------------------------------------------------------
def test_decontaminator_detects_overlap():
    from data_factory.decontam import Decontaminator

    det = Decontaminator(ngram=8)
    det.add_documents([
        ("train-doc", "the quick brown fox jumps over the lazy dog " * 3),
    ])
    # is_contaminated(text) -> (hit?, source)
    clean_hit, clean_src = det.is_contaminated(
        "completely different content about quantum chromodynamics")
    assert clean_hit is False and clean_src is None
    leaked_hit, leaked_src = det.is_contaminated(
        "the quick brown fox jumps over the lazy dog " * 3)
    assert leaked_hit is True and leaked_src == "train-doc"


def test_suite_disjointness_used_by_harness():
    from data_factory.decontam import Decontaminator
    from evals.contamination import check_suite_disjointness

    items = [
        {"id": "s1", "question": "What is 2+2?"},
        {"id": "s2", "question": "Capital of France?"},
    ]
    det = Decontaminator(ngram=13)
    det.add_documents([
        ("train-doc", "the quick brown fox jumps over the lazy dog " * 3),
    ])
    result = check_suite_disjointness(items, det)
    assert result.items == 2
    assert result.overlapping == 0     # eval items not in the train index


def test_harness_emits_contamination_probe():
    from evals.harness import evaluate

    report = evaluate(
        ["hle"],
        model_fn=lambda q: "",   # answers irrelevant: probe is data-side
        limit=3,
        track="dev",
    )
    probe = report["contamination_probe"]
    assert probe["method"] == "train_eval_ngram_overlap"
    assert probe["score_delta"] is not None
    assert probe["score_delta"] <= 0.02
    assert probe["n"] >= 1
    assert probe["training_docs_indexed"] > 0
    assert report["evaluation_track"] == "dev"
