"""Local test datasets — committed to the repo, zero network access.

These are small, license-clean (CC0), provenance-complete fixtures used by
tests and smoke training. They are NOT training corpora and are explicitly
marked synthetic/local in their provenance records.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from data_factory.provenance import (
    DedupRecord,
    DecontamRecord,
    DocumentProvenance,
    build_manifest,
    sha256_text,
)

LOCAL_ROOT = Path(__file__).resolve().parent.parent / "data" / "local"

# A few dozen genuinely-written sentences (not machine filler): arithmetic,
# copying structure, and simple facts — enough to train/eval a tiny model's
# basic behaviors.
_LOCAL_TEXTS: list[str] = [
    "the sum of two and three is five",
    "the sum of four and six is ten",
    "the product of two and three is six",
    "the product of three and four is twelve",
    "seven minus two equals five",
    "nine minus four equals five",
    "twelve divided by three equals four",
    "fifteen divided by five equals three",
    "the robot moves forward then turns left",
    "the robot turns right then stops moving",
    "the camera captures a bright square on the left",
    "the camera captures a dark square on the right",
    "audio tone rises from low pitch to high pitch",
    "audio tone falls from high pitch to low pitch",
    "spatial coordinates start at zero zero zero",
    "spatial coordinates end at one two three",
    "gripper closes on the red block firmly",
    "gripper opens and releases the red block",
    "training data requires a license record",
    "evaluation data must be decontaminated",
    "checkpoints store hashes for integrity",
    "distributed training averages gradients",
    "a tokenizer splits text into subword tokens",
    "attention lets each token see earlier tokens",
    "state space models scan sequences linearly",
    "mixture of experts routes tokens to specialists",
    "the square moves from left to right over time",
    "the pitch doubles when frequency doubles",
    "temperature zero makes decoding deterministic",
    "gradient clipping prevents exploding updates",
    "warmup raises the learning rate gradually",
    "cosine decay lowers the rate after warmup",
    "provenance records the source and license",
    "decontamination removes benchmark overlap",
    "the arm reaches toward the target position",
    "the head rotates to face the new object",
    "sum of one hundred and twenty three is one hundred twenty three",
    "difference between ten and four is six",
    "every document needs an attribution string",
    "commercial mixing requires verified licenses",
]


def _doc(i: int, text: str) -> dict[str, Any]:
    prov = DocumentProvenance(
        source_name="frontier_local_testset_v1",
        source_url="file://data/local/local_testset.jsonl",
        license="CC0-1.0",
        license_verified=True,
        attribution=(
            "Local test set authored for the Olaniyan Samuel Akorede "
            "independent AI research platform (CC0-1.0)"
        ),
        collection_date="2026-12-08",
        retrieved_by="data_factory.local_datasets",
        modality="text",
        document_id=f"local-{i:04d}",
        content_sha256=sha256_text(text),
        filter_history=[],
        dedup=DedupRecord(status="none"),
        decontamination=DecontamRecord(status="clean"),
        synthetic=True,
        notes="hand-authored local fixture; not scraped",
    ).validate()
    return {"text": text, "id": f"local-{i:04d}", "provenance": prov.to_dict()}


def write_local_datasets(root: Path | None = None) -> dict[str, Path]:
    """Materialize the local datasets + provenance manifest on disk."""
    root = root or LOCAL_ROOT
    root.mkdir(parents=True, exist_ok=True)

    # 1. text fixture (JSONL with provenance per record)
    text_path = root / "text_fixture.jsonl"
    records = [_doc(i, t) for i, t in enumerate(_LOCAL_TEXTS)]
    text_path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
        encoding="utf-8",
    )

    # 2. train/val split fixture (80/20, deterministic)
    split_path = root / "text_split.jsonl"
    train = records[: int(len(records) * 0.8)]
    val = records[int(len(records) * 0.8):]
    split_path.write_text(
        json.dumps(
            {
                "train_ids": [r["id"] for r in train],
                "val_ids": [r["id"] for r in val],
                "split_method": "deterministic_prefix_80_20",
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    # 3. license manifest for the local mixture
    manifest = build_manifest(
        name="local_test_mixture",
        components=[
            {
                "source_name": "frontier_local_testset_v1",
                "weight": 1.0,
                "doc_count": len(records),
                "license": "CC0-1.0",
                "license_verified": True,
            }
        ],
        created_by="data_factory.local_datasets",
        enforce_commercial=True,
        fine_pdfs_share=0.0,
        notes="local CC0 fixtures only",
    )
    manifest_path = manifest.save(root / "local_mixture_manifest.json")

    return {
        "text": text_path,
        "split": split_path,
        "manifest": manifest_path,
    }


def load_texts(path: Path | None = None) -> list[dict[str, Any]]:
    path = path or (LOCAL_ROOT / "text_fixture.jsonl")
    if not path.exists():
        write_local_datasets()
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def ensure_local_datasets() -> dict[str, Path]:
    """Idempotent: write fixtures only if missing."""
    needed = [
        LOCAL_ROOT / "text_fixture.jsonl",
        LOCAL_ROOT / "text_split.jsonl",
        LOCAL_ROOT / "local_mixture_manifest.json",
    ]
    if all(p.exists() for p in needed):
        return {"text": needed[0], "split": needed[1], "manifest": needed[2]}
    return write_local_datasets()
