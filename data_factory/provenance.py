"""Data provenance: per-document and per-mixture records answering
WHO / WHERE / WHEN / UNDER WHAT LICENSE / WHAT WAS DONE TO IT.

Schemas (all fields required unless marked optional):

    DocumentProvenance
        source_name        — dataset or collection name
        source_url        — canonical URL of the source
        license           — SPDX id (e.g. "Apache-2.0", "CC-BY-4.0")
        license_verified  — bool: verified against LICENSE file/registry
        attribution       — required credit string for the source
        collection_date   — ISO date the document was obtained
        retrieved_by      — pipeline/component that fetched it
        modality          — text | image | audio | video | spatial | action
        document_id       — stable id within the source
        content_sha256    — hash of raw content
        filter_history    — ordered list of filter events (name, kept, reason)
        dedup             — {status: exact|near|none, cluster_id, similarity}
        decontamination   — {status: clean|flagged|removed, benchmarks, ngrams}
        synthetic         — bool (synthetic data must be marked)
        notes             — optional free text

    MixtureManifest
        name, created_date, created_by
        components: list of {provenance source_name, weight, doc_count}
        commercial_safe   — bool: mixture passes the commercial license gate
        blocked_sources   — sources excluded by license policy
        license_histogram — {spdx: doc_count}
        fine_pdfs_share   — FinePDFs fraction (< 25% enforced for pretraining)
        docvlm_split      — {train/val/test/unlabeled fractions} when used
        fingerprint       — sha256 over the manifest content
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = 1

# ---------------------------------------------------------------------------
# License policy
# ---------------------------------------------------------------------------
# Licenses acceptable for a commercial-safe mixture (permissive / CC / ODC).
COMMERCIAL_SAFE_LICENSES: frozenset[str] = frozenset({
    "Apache-2.0", "MIT", "BSD-2-Clause", "BSD-3-Clause", "ISC", "CC0-1.0",
    "CC-BY-4.0", "CC-BY-SA-4.0", "ODbL-1.0", "Unlicense", "Python-2.0",
    # ODC-BY: attribution-only open-data license — commercial use allowed
    # with attribution (same terms family as CC-BY).
    "ODC-BY",
    "CC-BY-NC-4.0",   # NC is NOT commercial-safe; listed for visibility below
} - {"CC-BY-NC-4.0"})  # explicitly removed: non-commercial only

# Licenses that block commercial use entirely.
COMMERCIAL_BLOCKED_LICENSES: frozenset[str] = frozenset({
    "CC-BY-NC-4.0", "CC-BY-NC-SA-4.0", "CC-BY-NC-ND-4.0",
    "GPL-2.0", "GPL-3.0", "AGPL-3.0", "SSPL-1.0", "CC-BY-ND-4.0",
    "LAL-1.2", "unknown", "UNKNOWN", "",
})

# Datasets with hard caps inside the pretraining blend.
FINE_PDFS_MAX_SHARE = 0.25
# DCVLM four-way split required when the source is used for training.
DCVLM_REQUIRED_SPLIT = {"train": 0.70, "val": 0.15, "test": 0.10,
                        "unlabeled": 0.05}


class LicenseError(RuntimeError):
    """Raised when a mixture violates the license policy (fail-closed)."""


class ProvenanceError(RuntimeError):
    """Raised when required provenance fields are missing."""


@dataclass
class FilterEvent:
    name: str
    kept: int
    dropped: int
    reason: str = ""
    applied_unix: float = 0.0


@dataclass
class DedupRecord:
    status: str = "none"          # exact | near | none
    cluster_id: str = ""
    similarity: float = 0.0


@dataclass
class DecontamRecord:
    status: str = "clean"         # clean | flagged | removed
    benchmarks: list[str] = field(default_factory=list)
    ngram_size: int = 13
    matches: int = 0


@dataclass
class DocumentProvenance:
    source_name: str
    source_url: str
    license: str
    license_verified: bool
    attribution: str
    collection_date: str          # ISO yyyy-mm-dd
    retrieved_by: str
    modality: str
    document_id: str
    content_sha256: str
    filter_history: list[FilterEvent] = field(default_factory=list)
    dedup: DedupRecord = field(default_factory=DedupRecord)
    decontamination: DecontamRecord = field(default_factory=DecontamRecord)
    synthetic: bool = False
    notes: str = ""

    REQUIRED = (
        "source_name", "source_url", "license", "attribution",
        "collection_date", "retrieved_by", "modality", "document_id",
        "content_sha256",
    )

    def validate(self) -> "DocumentProvenance":
        missing = [f for f in self.REQUIRED if not getattr(self, f)]
        if missing:
            raise ProvenanceError(
                f"document provenance missing fields: {missing}"
            )
        if self.license not in COMMERCIAL_SAFE_LICENSES and self.license not in COMMERCIAL_BLOCKED_LICENSES:
            raise ProvenanceError(
                f"unknown license {self.license!r} — register it in "
                "COMMERCIAL_SAFE_LICENSES or COMMERCIAL_BLOCKED_LICENSES"
            )
        return self

    @property
    def commercial_safe(self) -> bool:
        return (
            self.license in COMMERCIAL_SAFE_LICENSES
            and self.license_verified
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "DocumentProvenance":
        fh = [FilterEvent(**e) for e in raw.get("filter_history", [])]
        dd = DedupRecord(**raw.get("dedup", {}))
        dc = DecontamRecord(**raw.get("decontamination", {}))
        known = {f for f in cls.__dataclass_fields__ if f != "filter_history"}
        base = {k: v for k, v in raw.items() if k in known and k not in (
            "dedup", "decontamination")}
        return cls(filter_history=fh, dedup=dd, decontamination=dc, **base)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class MixtureComponent:
    source_name: str
    weight: float
    doc_count: int
    license: str
    license_verified: bool


@dataclass
class MixtureManifest:
    name: str
    created_date: str
    created_by: str
    components: list[MixtureComponent]
    blocked_sources: list[str] = field(default_factory=list)
    fine_pdfs_share: float = 0.0
    docvlm_split: dict[str, float] | None = None
    notes: str = ""

    def license_histogram(self) -> dict[str, int]:
        hist: dict[str, int] = {}
        for c in self.components:
            hist[c.license] = hist.get(c.license, 0) + c.doc_count
        return hist

    @property
    def total_docs(self) -> int:
        return sum(c.doc_count for c in self.components)

    def commercial_safe(self) -> bool:
        """True only when every component license is verified commercial-safe."""
        return all(
            c.license in COMMERCIAL_SAFE_LICENSES and c.license_verified
            for c in self.components
        )

    def validate(self, enforce_commercial: bool = False) -> "MixtureManifest":
        """Fail-closed validation.

        enforce_commercial=True additionally requires every component to be
        verified commercial-safe (used by the commercial mixture builder).
        """
        if not self.components:
            raise LicenseError(f"mixture {self.name!r} has no components")
        weights = sum(c.weight for c in self.components)
        if abs(weights - 1.0) > 1e-6:
            raise LicenseError(
                f"mixture {self.name!r} weights sum to {weights}, not 1.0"
            )
        if self.fine_pdfs_share >= FINE_PDFS_MAX_SHARE:
            raise LicenseError(
                f"FinePDFs share {self.fine_pdfs_share:.3f} exceeds cap "
                f"{FINE_PDFS_MAX_SHARE} (must be < 25%)"
            )
        if enforce_commercial and not self.commercial_safe():
            bad = [
                f"{c.source_name}:{c.license}(verified={c.license_verified})"
                for c in self.components
                if c.license not in COMMERCIAL_SAFE_LICENSES
                or not c.license_verified
            ]
            raise LicenseError(
                "commercial mixture blocked by license policy: " + ", ".join(bad)
            )
        if self.docvlm_split is not None:
            got = self.docvlm_split
            for k, want in DCVLM_REQUIRED_SPLIT.items():
                if abs(got.get(k, -1) - want) > 1e-6:
                    raise LicenseError(
                        f"DCVLM split {k}={got.get(k)} != required {want}"
                    )
        return self

    def fingerprint(self) -> str:
        blob = json.dumps(asdict(self), sort_keys=True, default=str)
        return hashlib.sha256(blob.encode()).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["license_histogram"] = self.license_histogram()
        d["commercial_safe"] = self.commercial_safe()
        d["fingerprint"] = self.fingerprint()
        d["schema_version"] = SCHEMA_VERSION
        return d

    def save(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(), indent=2, default=str),
                     encoding="utf-8")
        return p

    @classmethod
    def load(cls, path: str | Path) -> "MixtureManifest":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        comps = [MixtureComponent(**c) for c in raw["components"]]
        known = {f for f in cls.__dataclass_fields__}
        base = {k: v for k, v in raw.items() if k in known and k != "components"}
        return cls(components=comps, **base)


def build_manifest(
    name: str,
    components: Iterable[dict[str, Any]],
    created_by: str,
    enforce_commercial: bool = False,
    fine_pdfs_share: float = 0.0,
    docvlm_split: dict[str, float] | None = None,
    notes: str = "",
) -> MixtureManifest:
    """Construct + validate a mixture manifest (fail-closed)."""
    comps = [MixtureComponent(**c) for c in components]
    manifest = MixtureManifest(
        name=name,
        created_date=date.today().isoformat(),
        created_by=created_by,
        components=comps,
        fine_pdfs_share=fine_pdfs_share,
        docvlm_split=docvlm_split,
        notes=notes,
    )
    # license blocking: drop non-commercial-safe sources in commercial mode
    if enforce_commercial:
        blocked = [
            c.source_name for c in comps
            if c.license not in COMMERCIAL_SAFE_LICENSES or not c.license_verified
        ]
        manifest.blocked_sources = blocked
        manifest.components = [
            c for c in comps
            if c.license in COMMERCIAL_SAFE_LICENSES and c.license_verified
        ]
        total = sum(c.weight for c in manifest.components)
        if total <= 0:
            raise LicenseError(
                "no commercial-safe components remain after license blocking"
            )
        for c in manifest.components:
            c.weight = c.weight / total      # renormalize
    manifest.validate(enforce_commercial=enforce_commercial)
    return manifest
