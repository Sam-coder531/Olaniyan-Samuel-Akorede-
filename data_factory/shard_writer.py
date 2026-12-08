"""Shard writers: 500MB WebDataset shards and Megatron `_idx.bin` layouts.

WebDataset layout:
    shard-{rank:05d}-{part:05d}.tar containing records:
        {key}.json   (metadata) + {key}.txt (text) [+ modality sidecars]

Megatron layout (per split):
    .../{split}_text.bin   — concatenated UTF-8 documents
    .../{split}_idx.bin    — uint64 (document_id, byte_offset, byte_length, sep)
    .../{split}_meta.json  — provenance manifest for decontamination audits
"""

from __future__ import annotations

import io
import json
import struct
import tarfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator

from data_factory.ingest import CorpusRecord

_IDX_ENTRY = struct.Struct("<QQQQ")  # doc_id, offset, length, separator_id


@dataclass
class ShardStats:
    documents: int = 0
    bytes_written: int = 0
    shards: int = 0
    tokens_approx: int = 0
    started: float = field(default_factory=time.time)

    def summary(self) -> dict[str, Any]:
        elapsed = max(time.time() - self.started, 1e-6)
        return {
            "documents": self.documents,
            "shards": self.shards,
            "bytes_written": self.bytes_written,
            "tokens_approx": self.tokens_approx,
            "docs_per_sec": round(self.documents / elapsed, 2),
        }


class WebDatasetWriter:
    """Rolling 500MB tar shards; deterministic keys for resumability."""

    def __init__(self, out_dir: str | Path, rank: int = 0, max_bytes: int = 500 * 1024 * 1024):
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.rank = rank
        self.max_bytes = max_bytes
        self.stats = ShardStats()
        self._part = 0
        self._tar: tarfile.TarFile | None = None
        self._tar_bytes = 0
        self._doc_counter = 0
        self._manifest: list[dict[str, Any]] = []

    def _roll(self) -> None:
        self._close()
        path = self.out_dir / f"shard-{self.rank:05d}-{self._part:05d}.tar"
        self._tar = tarfile.open(path, "w")
        self._tar_bytes = 0
        self.stats.shards += 1
        self._part += 1

    def _close(self) -> None:
        if self._tar is not None:
            self._tar.close()
            self._tar = None

    @staticmethod
    def _add_bytes(tar: tarfile.TarFile, name: str, data: bytes) -> int:
        info = tarfile.TarInfo(name=name)
        info.size = len(data)
        info.mtime = int(time.time())
        tar.addfile(info, io.BytesIO(data))
        return len(data)

    def write(self, record: CorpusRecord) -> None:
        if self._tar is None or self._tar_bytes >= self.max_bytes:
            self._roll()
        assert self._tar is not None
        key = f"{self.rank:05d}/{self._doc_counter:09d}"
        meta = json.dumps(
            {
                "id": record.id,
                "source": record.source,
                "modality": record.modality,
                "meta": record.meta or {},
            },
            ensure_ascii=False,
        ).encode("utf-8")
        text = record.text.encode("utf-8")
        n = self._add_bytes(self._tar, f"{key}.json", meta)
        n += self._add_bytes(self._tar, f"{key}.txt", text)
        self._tar_bytes += n
        self.stats.bytes_written += n
        self.stats.documents += 1
        self.stats.tokens_approx += max(len(record.text.split()), 1)
        self._doc_counter += 1
        if len(self._manifest) < 10_000:
            self._manifest.append({"key": key, "id": record.id, "source": record.source})

    def close(self) -> dict[str, Any]:
        self._close()
        manifest = {
            "rank": self.rank,
            "parts": self._part,
            "stats": self.stats.summary(),
            "sample": self._manifest[:100],
        }
        (self.out_dir / f"manifest-{self.rank:05d}.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        return manifest


class MegatronShardWriter:
    """Writes Megatron `_text.bin` + `_idx.bin` pairs with streaming appends."""

    def __init__(self, out_dir: str | Path, split: str = "train", rank: int = 0):
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.split = split
        self.rank = rank
        self.stats = ShardStats()
        self._text_path = self.out_dir / f"{split}_text.bin"
        self._idx_path = self.out_dir / f"{split}_idx.bin"
        self._offset = 0
        self._doc_id = 0
        self._records: list[tuple[int, int, int, int]] = []
        self._sep = 0  # separator token id boundary marker

    def write(self, record: CorpusRecord) -> None:
        data = record.text.encode("utf-8")
        with open(self._text_path, "ab") as tf, open(self._idx_path, "ab") as xf:
            tf.write(data)
            entry = _IDX_ENTRY.pack(self._doc_id, self._offset, len(data), self._sep)
            xf.write(entry)
        self._records.append((self._doc_id, self._offset, len(data), self._sep))
        self._offset += len(data)
        self._doc_id += 1
        self.stats.documents += 1
        self.stats.bytes_written += len(data) + _IDX_ENTRY.size
        self.stats.tokens_approx += max(len(record.text.split()), 1)

    def write_batch(self, records: Iterable[CorpusRecord]) -> None:
        with open(self._text_path, "ab") as tf, open(self._idx_path, "ab") as xf:
            for record in records:
                data = record.text.encode("utf-8")
                tf.write(data)
                xf.write(_IDX_ENTRY.pack(self._doc_id, self._offset, len(data), self._sep))
                self._records.append((self._doc_id, self._offset, len(data), self._sep))
                self._offset += len(data)
                self._doc_id += 1
                self.stats.documents += 1
                self.stats.bytes_written += len(data) + _IDX_ENTRY.size
                self.stats.tokens_approx += max(len(record.text.split()), 1)

    @staticmethod
    def read_index(path: str | Path) -> list[tuple[int, int, int, int]]:
        """Parse an `_idx.bin` back into (doc_id, offset, length, sep) tuples."""
        raw = Path(path).read_bytes()
        n = len(raw) // _IDX_ENTRY.size
        return [_IDX_ENTRY.unpack_from(raw, i * _IDX_ENTRY.size) for i in range(n)]

    def close(self) -> dict[str, Any]:
        meta = {
            "split": self.split,
            "rank": self.rank,
            "num_documents": self._doc_id,
            "text_bytes": self._offset,
            "stats": self.stats.summary(),
        }
        (self.out_dir / f"{split_meta_name(self.split)}").write_text(
            json.dumps(meta, indent=2), encoding="utf-8"
        )
        return meta


def split_meta_name(split: str) -> str:
    return f"{split}_meta.json"


def write_stream(
    records: Iterable[CorpusRecord],
    out_dir: str | Path,
    fmt: str = "webdataset",
    rank: int = 0,
    max_bytes: int = 500 * 1024 * 1024,
    split: str = "train",
) -> dict[str, Any]:
    """Dispatch to the requested shard writer and return final stats."""
    if fmt == "webdataset":
        w = WebDatasetWriter(out_dir, rank=rank, max_bytes=max_bytes)
    elif fmt == "megatron":
        w = MegatronShardWriter(out_dir, split=split, rank=rank)  # type: ignore[assignment]
    else:
        raise ValueError(f"Unknown shard format {fmt!r}")
    for rec in records:
        w.write(rec)
    return w.close()
