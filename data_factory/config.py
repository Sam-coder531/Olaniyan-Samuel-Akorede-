"""Typed configuration loading for the data factory."""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


def load_yaml_config(path: str | Path) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"Expected mapping at top level of {path}")
    return data


@dataclass(frozen=True)
class DatasetSpec:
    """One corpus in a blend."""

    name: str
    weight: float
    tokens: int
    path: str
    license: str = "unknown"
    modality: str = "text"          # text | vision | audio | video | 3d | trajectory
    requires_decontamination: bool = True
    max_fraction: float | None = None   # hard cap, e.g. FinePDFs < 0.25
    language: str = "multi"
    provenance: str = ""


@dataclass(frozen=True)
class BlendConfig:
    """A pretraining or annealing mixture."""

    name: str
    stage: str                      # pretrain | anneal | alignment
    datasets: tuple[DatasetSpec, ...]

    def normalized(self) -> "BlendConfig":
        """Normalize weights; enforce per-dataset fraction caps."""
        total = sum(d.weight for d in self.datasets)
        if total <= 0:
            raise ValueError(f"Blend {self.name}: total weight must be > 0")
        raw = [d.weight / total for d in self.datasets]
        # Iteratively clip capped datasets and redistribute (water-filling).
        capped = {i: d.max_fraction for i, d in enumerate(self.datasets) if d.max_fraction}
        for _ in range(len(self.datasets)):
            free = [i for i in range(len(self.datasets)) if i not in capped]
            free_mass = sum(raw[i] for i in free)
            if not free or free_mass <= 0:
                break
            overflow = False
            for i, cap in list(capped.items()):
                if raw[i] > cap + 1e-12:
                    raw[i] = cap
                    overflow = True
            if not overflow:
                break
            uncapped_free_mass = sum(raw[i] for i in free)
            scale = (1.0 - sum(raw[i] for i in capped)) / uncapped_free_mass
            for i in free:
                raw[i] *= scale
        renorm = sum(raw)
        raw = [r / renorm for r in raw]
        datasets = tuple(
            dataclasses.replace(d, weight=raw[i]) for i, d in enumerate(self.datasets)
        )
        return BlendConfig(name=self.name, stage=self.stage, datasets=datasets)

    def token_budget(self) -> int:
        return sum(d.tokens for d in self.datasets)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "stage": self.stage,
            "datasets": [dataclasses.asdict(d) for d in self.datasets],
        }


@dataclass(frozen=True)
class DataFactoryConfig:
    """Top-level data-factory configuration."""

    workdir: Path
    shards_dir: Path
    num_workers: int = 32
    shard_size_bytes: int = 500 * 1024 * 1024   # 500MB WebDataset shards
    minhash_num_perm: int = 128
    minhash_threshold: float = 0.8
    exact_dedup: bool = True
    decontam_benchmarks: tuple[str, ...] = ()
    decontam_ngram: int = 13
    pii_redact: bool = True
    quality_threshold: float = 0.5
    ftfy_normalize: bool = True
    synthetic: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_yaml(cls, path: str | Path) -> "DataFactoryConfig":
        raw = load_yaml_config(path)
        return cls(
            workdir=Path(raw.get("workdir", "./.frontier_data")),
            shards_dir=Path(raw.get("shards_dir", "./.frontier_data/shards")),
            num_workers=int(raw.get("num_workers", 32)),
            shard_size_bytes=int(raw.get("shard_size_bytes", 500 * 1024 * 1024)),
            minhash_num_perm=int(raw.get("minhash_num_perm", 128)),
            minhash_threshold=float(raw.get("minhash_threshold", 0.8)),
            exact_dedup=bool(raw.get("exact_dedup", True)),
            decontam_benchmarks=tuple(raw.get("decontam_benchmarks", [])),
            decontam_ngram=int(raw.get("decontam_ngram", 13)),
            pii_redact=bool(raw.get("pii_redact", True)),
            quality_threshold=float(raw.get("quality_threshold", 0.5)),
            ftfy_normalize=bool(raw.get("ftfy_normalize", True)),
            synthetic=dict(raw.get("synthetic", {})),
        )


def blend_from_yaml(path: str | Path) -> BlendConfig:
    raw = load_yaml_config(path)
    datasets = tuple(
        DatasetSpec(
            name=d["name"],
            weight=float(d["weight"]),
            tokens=int(d["tokens"]),
            path=d["path"],
            license=d.get("license", "unknown"),
            modality=d.get("modality", "text"),
            requires_decontamination=bool(d.get("requires_decontamination", True)),
            max_fraction=float(d["max_fraction"]) if d.get("max_fraction") is not None else None,
            language=d.get("language", "multi"),
            provenance=d.get("provenance", ""),
        )
        for d in raw["datasets"]
    )
    return BlendConfig(name=raw["name"], stage=raw.get("stage", "pretrain"), datasets=datasets)
