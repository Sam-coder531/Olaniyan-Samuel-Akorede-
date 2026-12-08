"""Decentralized / over-internet training launcher (Prime Intellect stack).

Orchestrates bandwidth-constrained multi-site training without InfiniBand:
  * prime-rl  — distributed RL / pretraining orchestration
  * DiLoCo    — distributed low-communication training (local optimizers +
                occasional delta all-reduce over the internet)
  * TOPLOC    — local trust checks on remote model updates
  * SHARDCAST— streaming checkpoint/shard distribution

Each site runs a `PrimeSite`; the coordinator aggregates periodic parameter
deltas with compression and validates them via TOPLOC-style norm checks
before applying — protecting against corrupted or poisoned updates.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from infra.launchers.base import LaunchPlan, base_env, load_tier


@dataclass
class SiteConfig:
    site_id: str
    address: str           # e.g. https://site-a.example.com
    gpus: int = 8
    data_path: str = ""
    role: str = "worker"   # worker | coordinator


@dataclass
class DeltaCheckpoint:
    """A compressed parameter delta shipped between sites."""

    site_id: str
    step: int
    sha256: str
    nbytes: int
    compression: str = "fp16+zstd"
    toploc_norm: float = 0.0
    accepted: bool = False
    meta: dict[str, Any] = field(default_factory=dict)


class ToplocValidator:
    """TOPLOC-style trust check: rejects remote deltas whose layer norms
    deviate beyond a tolerance from the coordinator's running estimate."""

    def __init__(self, tolerance: float = 0.25, warmup_steps: int = 3):
        self.tolerance = tolerance
        self.warmup_steps = warmup_steps
        self._history: list[dict[str, float]] = []

    def validate(self, step: int, layer_norms: dict[str, float]) -> tuple[bool, str]:
        if step <= self.warmup_steps:
            self._history.append(layer_norms)
            return True, "warmup"
        if not self._history:
            return True, "no-history"
        avg: dict[str, float] = {}
        for key in layer_norms:
            vals = [h[key] for h in self._history if key in h]
            if vals:
                avg[key] = sum(vals) / len(vals)
        worst = 0.0
        worst_key = ""
        for key, val in layer_norms.items():
            base = avg.get(key)
            if base is None or base == 0:
                continue
            dev = abs(val - base) / abs(base)
            if dev > worst:
                worst, worst_key = dev, key
        self._history.append(layer_norms)
        if worst > self.tolerance:
            return False, f"toploc deviation {worst:.3f} on {worst_key} > {self.tolerance}"
        return True, f"max deviation {worst:.3f}"


def compress_delta(raw: bytes) -> tuple[bytes, str]:
    """fp16 quantization + zstd (falls back to gzip when zstd absent)."""
    import numpy as np

    arr = np.frombuffer(raw, dtype=np.uint8).astype(np.float16)
    q = arr.tobytes()
    try:
        import zstandard  # type: ignore

        return zstandard.ZstdCompressor(level=3).compress(q), "fp16+zstd"
    except ImportError:
        import gzip

        return gzip.compress(q), "fp16+gzip"


def decompress_delta(blob: bytes, fmt: str) -> bytes:
    import numpy as np

    if "zstd" in fmt:
        import zstandard  # type: ignore

        raw = zstandard.ZstdDecompressor().decompress(blob)
    else:
        import gzip

        raw = gzip.decompress(blob)
    return np.frombuffer(raw, dtype=np.float16).astype(np.uint8).tobytes()


@dataclass
class DiLoCoCoordinator:
    """Runs local optimizer steps at each site; every `sync_interval` steps
    ships compressed deltas to the coordinator for TOPLOC validation and
    averaging (the DiLoCo outer loop)."""

    sites: list[SiteConfig]
    sync_interval: int = 500
    validator: ToplocValidator = field(default_factory=ToplocValidator)
    out_dir: Path = field(default_factory=lambda: Path("/checkpoints/diloco"))
    applied_deltas: list[DeltaCheckpoint] = field(default_factory=list)

    def aggregate(self, deltas: Sequence[DeltaCheckpoint]) -> dict[str, Any]:
        accepted = [d for d in deltas if d.accepted]
        rejected = [d for d in deltas if not d.accepted]
        return {
            "step": max((d.step for d in deltas), default=0),
            "sites_submitted": len(deltas),
            "accepted": len(accepted),
            "rejected": len(rejected),
            "rejected_ids": [d.site_id for d in rejected],
            "avg_toploc_norm": (
                round(sum(d.toploc_norm for d in accepted) / len(accepted), 5)
                if accepted else 0.0
            ),
        }

    def record(self, delta: DeltaCheckpoint) -> DeltaCheckpoint:
        ok, msg = self.validator.validate(delta.step, delta.meta.get("layer_norms", {}))
        delta.accepted = ok
        delta.meta["toploc_msg"] = msg
        self.applied_deltas.append(delta)
        return delta

    def save_manifest(self) -> Path:
        self.out_dir.mkdir(parents=True, exist_ok=True)
        path = self.out_dir / "diloco_manifest.json"
        path.write_text(
            json.dumps(
                {
                    "sites": [s.site_id for s in self.sites],
                    "sync_interval": self.sync_interval,
                    "deltas": [vars(d) for d in self.applied_deltas],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return path


def build_plan(
    tier_path: str | Path,
    sites_file: str | Path,
    dry_run: bool = False,
) -> LaunchPlan:
    tier = load_tier(tier_path)
    with open(sites_file, "r", encoding="utf-8") as fh:
        sites_raw = json.load(fh)
    sites = [SiteConfig(**s) for s in sites_raw["sites"]]
    coordinator = next((s for s in sites if s.role == "coordinator"), sites[0])

    training = tier["training"]
    sync_interval = int(training.get("diloco_sync_interval", 500))

    # Command emitted for the coordinator node:
    #   prime-rl launch --sites sites.json --backend diloco --sync-interval N
    argv = [
        "prime-rl", "launch",
        "--sites", str(sites_file),
        "--backend", "diloco",
        "--sync-interval", str(sync_interval),
        "--toploc-tolerance", "0.25",
        "--shardcast-dir", str(training.get("data", {}).get("shards_dir", "/var/lib/frontier/shards")),
        "--config", str(tier_path),
    ]
    env = base_env(
        {
            "PRIME_COORDINATOR": coordinator.address,
            "PRIME_SITE_ID": coordinator.site_id,
            "TOPLOC_ENABLED": "1",
            "SHARDCAST_ENABLED": "1",
        }
    )
    return LaunchPlan(argv=argv, env=env, backend="prime_intellect_diloco")


def run_local_simulation(tier_path: str | Path, steps: int = 6) -> dict[str, Any]:
    """Dependency-free DiLoCo/TOPLOC simulation used by CI to validate the
    decentralized stack's aggregation + trust logic end-to-end."""
    load_tier(tier_path)  # validates the tier file (fail-closed)
    sites = [
        SiteConfig("site-a", "https://a.example.com", gpus=8),
        SiteConfig("site-b", "https://b.example.com", gpus=8),
        SiteConfig("site-c", "https://c.example.com", gpus=8),
    ]
    coord = DiLoCoCoordinator(
        sites=sites, sync_interval=2,
        out_dir=Path("/tmp/diloco_sim"),
    )
    rng_norms = {"layers.0": 1.0, "layers.1": 0.8}
    import numpy as np

    rng = np.random.default_rng(20261208)
    submitted: list[DeltaCheckpoint] = []
    for step in range(1, steps + 1):
        for site in sites:
            payload = rng.integers(0, 255, size=4096, dtype=np.uint8).tobytes()
            blob, fmt = compress_delta(payload)
            digest = hashlib.sha256(blob).hexdigest()
            norms = {
                k: float(v * float(rng.normal(1.0, 0.02)))
                for k, v in rng_norms.items()
            }
            if site.site_id == "site-c" and step == 4:
                norms = {k: v * 3.0 for k, v in norms.items()}  # poisoned delta
            dc = DeltaCheckpoint(
                site_id=site.site_id,
                step=step,
                sha256=digest,
                nbytes=len(blob),
                compression=fmt,
                toploc_norm=float(np.mean(list(norms.values()))),
                meta={"layer_norms": norms},
            )
            submitted.append(coord.record(dc))
        # Round-trip check
        dc0 = submitted[-1]
        restored = decompress_delta(blob, dc0.compression)
        assert len(restored) == 4096, "delta compression round-trip failed"
    manifest = coord.save_manifest()
    aggregates = coord.aggregate(submitted)
    aggregates["manifest"] = str(manifest)
    aggregates["poisoned_rejected"] = any(
        d.site_id == "site-c" and not d.accepted and d.step == 4 for d in submitted
    )
    return aggregates


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tier", required=True)
    p.add_argument("--sites", required=True, help="JSON file describing sites")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--simulate", action="store_true",
                   help="run the local DiLoCo/TOPLOC simulation (no network)")
    args = p.parse_args(argv)
    if args.simulate:
        print(json.dumps(run_local_simulation(args.tier), indent=2))
        return 0
    plan = build_plan(args.tier, args.sites)
    print(json.dumps({"backend": plan.backend, "command": plan.shell(),
                      "env_overrides": plan.env}, indent=2))
    return plan.run(dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
