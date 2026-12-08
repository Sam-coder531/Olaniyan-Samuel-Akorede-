"""Distributed ingestion adapters: NVIDIA NeMo Curator and HF DataTrove.

Both backends produce a common :class:`CorpusRecord` stream so the rest of the
pipeline (normalize -> quality -> PII -> dedup -> decontam -> shard) is backend
agnostic. When the optional dependencies are absent the local multiprocessing
backend runs the same stages, so the factory is executable on a laptop.
"""

from __future__ import annotations

import gzip
import json
import logging
import multiprocessing as mp
import os
import urllib.request
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Iterable, Iterator, Sequence

logger = logging.getLogger(__name__)


@dataclass
class CorpusRecord:
    """Canonical document record flowing through the factory."""

    id: str
    text: str
    source: str
    modality: str = "text"          # text | image | audio | video | 3d | trajectory
    meta: dict[str, Any] | None = None

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)


def _read_jsonl(path: Path) -> Iterator[CorpusRecord]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", errors="replace") as fh:  # type: ignore[operator]
        for i, line in enumerate(fh):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            text = obj.get("text") or obj.get("content") or ""
            if not text:
                continue
            yield CorpusRecord(
                id=str(obj.get("id", f"{path.name}:{i}")),
                text=text,
                source=str(obj.get("source", path.stem)),
                modality=str(obj.get("modality", "text")),
                meta={k: v for k, v in obj.items() if k not in ("text", "content")},
            )


def _read_wds_tar(path: Path) -> Iterator[CorpusRecord]:
    """WebDataset tar shard reader (.tar / .tar.gz)."""
    import tarfile

    mode = "r:gz" if path.suffix == ".gz" or path.name.endswith(".tar.gz") else "r:"
    with tarfile.open(path, mode) as tf:
        key: str | None = None
        buf: dict[str, bytes] = {}
        for member in tf:
            if not member.isfile():
                continue
            name = member.name
            base, _, ext = name.rpartition(".")
            if ext in ("json", "txt", "cls", "jsonl"):
                fh = tf.extractfile(member)
                if fh is None:
                    continue
                data = fh.read()
                if ext == "json":
                    try:
                        obj = json.loads(data.decode("utf-8"))
                        text = obj.get("text", "")
                        yield CorpusRecord(
                            id=str(obj.get("id", name)),
                            text=text,
                            source=path.stem,
                            modality=str(obj.get("modality", "text")),
                            meta=obj,
                        )
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        continue
                elif ext == "txt":
                    yield CorpusRecord(id=name, text=data.decode("utf-8", "replace"), source=path.stem)
            elif ext == "jsonl":
                fh = tf.extractfile(member)
                if fh is None:
                    continue
                for i, line in enumerate(fh.read().decode("utf-8", "replace").splitlines()):
                    if not line.strip():
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    yield CorpusRecord(
                        id=f"{name}:{i}",
                        text=obj.get("text", ""),
                        source=path.stem,
                        modality=str(obj.get("modality", "text")),
                        meta=obj,
                    )


class LocalBackend:
    """Multiprocessing JSONL/WebDataset reader (no external deps)."""

    def __init__(self, paths: Sequence[Path], workers: int | None = None):
        self.paths = list(paths)
        self.workers = workers or min(os.cpu_count() or 4, 8)

    def stream(self) -> Iterator[CorpusRecord]:
        with mp.Pool(self.workers) as pool:
            for records in pool.imap(_iter_path, self.paths, chunksize=1):
                yield from records


def _iter_path(path_str: str) -> list[CorpusRecord]:
    path = Path(path_str)
    if path.suffix in (".tar", ".gz") or path.name.endswith(".tar.gz"):
        return list(_read_wds_tar(path))
    if path.is_dir():
        out: list[CorpusRecord] = []
        for p in sorted(path.rglob("*")):
            if p.suffix in (".jsonl", ".json", ".gz"):
                out.extend(_read_jsonl(p))
        return out
    if path.suffix in (".jsonl", ".json", ".gz"):
        return list(_read_jsonl(path))
    return []


class NeMoCuratorBackend:
    """NVIDIA NeMo Curator (Dask + RAPIDS cuDF) distributed curation adapter.

    Uses ``nemo_curator`` when installed; raises a clear error otherwise so
    tier-2/3 cluster jobs fail fast rather than silently degrading.
    """

    def __init__(self, paths: Sequence[Path], num_workers: int = 64, seed: int = 20261208):
        try:
            import nemo_curator  # type: ignore  # noqa: F401
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "NeMo Curator is not installed. Install with "
                "`pip install nemo-curator` or use the LocalBackend."
            ) from exc
        self.paths = list(paths)
        self.num_workers = num_workers
        self.seed = seed

    def stream(self) -> Iterator[CorpusRecord]:  # pragma: no cover - cluster only
        from dask.distributed import Client, LocalCluster  # type: ignore
        from nemo_curator import DaskDocumentDataset  # type: ignore

        cluster = LocalCluster(n_workers=self.num_workers, threads_per_worker=2)
        client = Client(cluster)
        try:
            ds = DaskDocumentDataset([str(p) for p in self.paths])
            # Metadata-preserving map into our canonical record shape.
            df = ds.df
            for partition in df.to_delayed():
                pdf = partition.compute()
                for row in pdf.itertuples(index=False):
                    text = getattr(row, "text", "")
                    if text:
                        yield CorpusRecord(
                            id=str(getattr(row, "id", "")),
                            text=text,
                            source=str(getattr(row, "source", "nemo")),
                            meta={"backend": "nemo_curator"},
                        )
        finally:
            client.close()
            cluster.close()


class DataTroveBackend:
    """Hugging Face DataTrove pipeline adapter (block/parquet processing)."""

    def __init__(self, paths: Sequence[Path], workers: int = 32):
        try:
            import datatrove  # type: ignore  # noqa: F401
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "datatrove is not installed. Install with `pip install datatrove` "
                "or use the LocalBackend."
            ) from exc
        self.paths = list(paths)
        self.workers = workers

    def stream(self) -> Iterator[CorpusRecord]:  # pragma: no cover - cluster only
        from datatrove.pipeline.readers import JsonlReader  # type: ignore

        for p in self.paths:
            reader = JsonlReader(str(p))
            for _, doc in zip(range(10**12), reader):  # type: ignore[attr-defined]
                yield CorpusRecord(
                    id=doc.id,
                    text=doc.text or "",
                    source=doc.source or "datatrove",
                    meta={"backend": "datatrove"},
                )


def resolve_backend(
    name: str, paths: Sequence[str | Path], workers: int = 8
) -> LocalBackend | NeMoCuratorBackend | DataTroveBackend:
    resolved = [Path(p) for p in paths]
    if name == "local":
        return LocalBackend(resolved, workers=workers)
    if name == "nemo":
        return NeMoCuratorBackend(resolved, num_workers=workers)
    if name == "datatrove":
        return DataTroveBackend(resolved, workers=workers)
    raise ValueError(f"Unknown backend {name!r}; expected local|nemo|datatrove")


def download_sample(path: str, url: str) -> Path:
    """Small utility to fetch a public jsonl sample into the workspace."""
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        with urllib.request.urlopen(url, timeout=60) as resp, open(dest, "wb") as out:
            out.write(resp.read())
    return dest
