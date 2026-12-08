"""HippoRAG 2: non-parametric continual memory.

Knowledge graph + Personalized PageRank + dynamic passage weighting for
persistent, evolving long-term memory across sessions:

  1. PASSAGES -> NER/phrase extraction -> graph nodes + lexical edges
  2. QUERY    -> retrieval seeds -> Personalized PageRank over the graph
  3. RANK     -> passages scored by PPR mass of their phrases, weighted by
                 recency / frequency / prior utility (dynamic weighting)
  4. EVOLVE   -> new sessions insert nodes/edges; old nodes decay but never
                 hard-delete (zero catastrophic forgetting by construction)

Pure numpy implementation of PPR (power iteration) — runnable everywhere.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import numpy as np

logger = logging.getLogger(__name__)

STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "at", "is", "are",
    "was", "were", "it", "this", "that", "for", "with", "as", "by", "be",
    "from", "has", "have", "had", "not", "but", "they", "their", "we", "you",
}


@dataclass
class Passage:
    pid: str
    text: str
    phrases: list[str] = field(default_factory=list)
    session_id: str = ""
    ts: float = field(default_factory=time.time)
    utility: float = 1.0
    hits: int = 0
    weight: float = 1.0

    @staticmethod
    def make_id(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]


def extract_phrases(text: str, max_phrases: int = 24) -> list[str]:
    """Lightweight phrase extraction: capitalized bigrams + content unigrams."""
    phrases: list[str] = []
    for m in re.finditer(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b", text):
        phrases.append(m.group(1).lower())
    for tok in re.findall(r"[A-Za-z][A-Za-z\-']{3,}", text):
        low = tok.lower()
        if low not in STOPWORDS:
            phrases.append(low)
    # dedupe preserving order
    seen: set[str] = set()
    out: list[str] = []
    for p in phrases:
        if p not in seen:
            seen.add(p)
            out.append(p)
        if len(out) >= max_phrases:
            break
    return out


@dataclass
class GraphEdge:
    src: str
    dst: str
    kind: str          # lexical | semantic | cooccur
    weight: float = 1.0


class KnowledgeGraph:
    """Phrase/passage heterogeneous graph."""

    def __init__(self) -> None:
        self.nodes: dict[str, dict[str, Any]] = {}   # id -> {kind, ...}
        self.adjacency: dict[str, dict[str, float]] = {}
        self.passages: dict[str, Passage] = {}

    def add_node(self, nid: str, kind: str, **meta: Any) -> None:
        if nid not in self.nodes:
            self.nodes[nid] = {"kind": kind, **meta}
            self.adjacency[nid] = {}

    def add_edge(self, src: str, dst: str, weight: float = 1.0) -> None:
        self.adjacency.setdefault(src, {})[dst] = max(
            self.adjacency.get(src, {}).get(dst, 0.0), weight
        )
        self.adjacency.setdefault(dst, {})[src] = max(
            self.adjacency.get(dst, {}).get(src, 0.0), weight
        )

    def add_passage(self, passage: Passage) -> None:
        self.passages[passage.pid] = passage
        pnode = f"p:{passage.pid}"
        self.add_node(pnode, "passage", session=passage.session_id)
        for phrase in passage.phrases:
            fnode = f"f:{phrase}"
            self.add_node(fnode, "phrase")
            self.add_edge(pnode, fnode, weight=1.0)
            # phrase-phrase lexical edges via shared passages handled below
        # co-occurrence edges between phrases of the same passage
        for i, a in enumerate(passage.phrases):
            for b in passage.phrases[i + 1 :]:
                self.add_edge(f"f:{a}", f"f:{b}", weight=0.5)

    @property
    def node_list(self) -> list[str]:
        return sorted(self.nodes.keys())


class HippoRAG2:
    """End-to-end memory: index, PPR retrieval, dynamic weighting, sessions."""

    def __init__(
        self,
        damping: float = 0.15,
        ppr_tol: float = 1e-8,
        max_ppr_iter: int = 100,
        recency_half_life_s: float = 7 * 24 * 3600,
        utility_boost: float = 0.5,
        index_path: str | Path | None = None,
    ):
        self.damping = damping
        self.ppr_tol = ppr_tol
        self.max_ppr_iter = max_ppr_iter
        self.recency_half_life_s = recency_half_life_s
        self.utility_boost = utility_boost
        self.graph = KnowledgeGraph()
        self.index_path = Path(index_path) if index_path else None
        self.sessions: list[str] = []

    # -- indexing ------------------------------------------------------------
    def add_session(
        self, session_id: str, texts: Iterable[str], ts: float | None = None
    ) -> int:
        """Insert a batch of passages from a new session (evolving memory)."""
        self.sessions.append(session_id)
        n = 0
        now = ts or time.time()
        for text in texts:
            text = text.strip()
            if not text:
                continue
            pid = Passage.make_id(text)
            passage = Passage(
                pid=pid, text=text,
                phrases=extract_phrases(text),
                session_id=session_id, ts=now,
            )
            self.graph.add_passage(passage)
            n += 1
        logger.info("session %s: %d passages (graph=%d nodes)",
                    session_id, n, len(self.graph.nodes))
        return n

    # -- Personalized PageRank ----------------------------------------------
    def personalized_pagerank(
        self, seeds: dict[str, float], alpha: float | None = None
    ) -> np.ndarray:
        """Power-iteration PPR with teleport distribution = normalized seeds."""
        alpha = self.damping if alpha is None else alpha
        nodes = self.graph.node_list
        index = {n: i for i, n in enumerate(nodes)}
        N = len(nodes)
        if N == 0:
            return np.zeros(0)
        # Row-normalized transition matrix (sparse dict representation)
        out_edges = {}
        for src, nbrs in self.graph.adjacency.items():
            total = sum(nbrs.values()) or 1.0
            out_edges[src] = {d: w / total for d, w in nbrs.items()}
        teleport = np.zeros(N)
        for nid, w in seeds.items():
            if nid in index:
                teleport[index[nid]] = w
        if teleport.sum() <= 0:
            teleport[:] = 1.0 / N
        else:
            teleport /= teleport.sum()
        r = teleport.copy()
        for _ in range(self.max_ppr_iter):
            new = (1.0 - alpha) * teleport
            for src, nbrs in out_edges.items():
                mass = r[index[src]]
                if mass == 0.0:
                    continue
                for dst, p in nbrs.items():
                    new[index[dst]] += (1.0 - alpha) * mass * p
            # dangling mass redistributed to teleport
            dangling = 0.0
            for nid, i in index.items():
                if not self.graph.adjacency.get(nid):
                    dangling += r[i]
            if dangling > 0:
                new += (1.0 - alpha) * dangling * teleport
            delta = float(np.abs(new - r).sum())
            r = new
            if delta < self.ppr_tol:
                break
        return r

    # -- dynamic passage weighting ------------------------------------------
    def passage_weight(self, p: Passage, now: float | None = None) -> float:
        now = now or time.time()
        age = max(now - p.ts, 0.0)
        recency = math.exp(-math.log(2) * age / self.recency_half_life_s)
        frequency = math.log1p(p.hits)
        return float(p.weight * (1.0 + self.utility_boost * p.utility)
                     * (0.5 + 0.5 * recency) * (1.0 + 0.1 * frequency))

    # -- retrieval -----------------------------------------------------------
    def retrieve(
        self, query: str, top_k: int = 5, now: float | None = None
    ) -> list[dict[str, Any]]:
        """PPR retrieval: seed from query phrases, rank passages by weighted
        PPR mass."""
        q_phrases = extract_phrases(query, max_phrases=12)
        seeds: dict[str, float] = {}
        for phrase in q_phrases:
            nid = f"f:{phrase}"
            if nid in self.graph.nodes:
                seeds[nid] = seeds.get(nid, 0.0) + 1.0
            else:
                # lexical fallback: partial match over phrase nodes
                for node_id, meta in self.graph.nodes.items():
                    if meta.get("kind") == "phrase" and phrase in node_id:
                        seeds[node_id] = seeds.get(node_id, 0.0) + 0.5
        if not seeds:
            # last resort: seed from all passages uniformly
            seeds = {f"p:{pid}": 1.0 for pid in self.graph.passages}
        r = self.personalized_pagerank(seeds)
        nodes = self.graph.node_list
        index = {n: i for i, n in enumerate(nodes)}
        scores: list[tuple[float, Passage]] = []
        for pid, p in self.graph.passages.items():
            pnode = f"p:{pid}"
            mass = float(r[index[pnode]]) if pnode in index else 0.0
            w = self.passage_weight(p, now)
            scores.append((mass * w, p))
        scores.sort(key=lambda t: t[0], reverse=True)
        out = []
        for score, p in scores[:top_k]:
            p.hits += 1
            out.append({
                "pid": p.pid,
                "score": round(float(score), 6),
                "text": p.text,
                "session": p.session_id,
                "weight": round(self.passage_weight(p, now), 4),
            })
        return out

    def answer_context(self, query: str, top_k: int = 3) -> str:
        hits = self.retrieve(query, top_k=top_k)
        return "\n---\n".join(h["text"] for h in hits)

    # -- persistence ---------------------------------------------------------
    def save(self, path: str | Path | None = None) -> Path:
        path = Path(path or self.index_path or "/var/lib/frontier/memory/hipporag2")
        path.mkdir(parents=True, exist_ok=True)
        payload = {
            "passages": [vars(p) for p in self.graph.passages.values()],
            "sessions": self.sessions,
            "damping": self.damping,
            "ts": time.time(),
        }
        out = path / "memory.json"
        out.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        # adjacency for fast reload
        (path / "graph.json").write_text(
            json.dumps(
                {"nodes": self.graph.nodes, "adj": self.graph.adjacency},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return out

    @classmethod
    def load(cls, path: str | Path) -> "HippoRAG2":
        path = Path(path)
        payload = json.loads((path / "memory.json").read_text(encoding="utf-8"))
        mem = cls(damping=payload.get("damping", 0.15), index_path=path)
        graph_raw = json.loads((path / "graph.json").read_text(encoding="utf-8"))
        mem.graph.nodes = graph_raw["nodes"]
        mem.graph.adjacency = graph_raw["adj"]
        for praw in payload.get("passages", []):
            p = Passage(**praw)
            mem.graph.passages[p.pid] = p
        mem.sessions = payload.get("sessions", [])
        return mem

    def stats(self) -> dict[str, Any]:
        return {
            "passages": len(self.graph.passages),
            "nodes": len(self.graph.nodes),
            "sessions": len(self.sessions),
            "edges": sum(len(v) for v in self.graph.adjacency.values()) // 2,
        }
