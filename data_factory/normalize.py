"""Text normalization, quality filtering, and PII redaction.

Runs fully on CPU by default; a RAPIDS/cuDF path is selected automatically
when `cudf` is importable (GPU-accelerated PII redaction).
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from typing import Iterable

try:  # optional heavy dependency
    import ftfy  # type: ignore
except ImportError:  # pragma: no cover
    ftfy = None

# ---------------------------------------------------------------------------
# PII patterns — conservative precision-first set; redaction replaces the
# matched span with a typed sentinel so downstream formaters can mask it.
# ---------------------------------------------------------------------------
_PII_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("IPV4", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
    ("PHONE", re.compile(r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?){2,4}\d{2,4}(?!\w)")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("CREDIT_CARD", re.compile(r"\b(?:\d[ -]*?){13,19}\b")),
    ("IBAN", re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{10,30}\b")),
]

_REDACT_RE = re.compile("|".join(f"(?P<{name}>{pat.pattern})" for name, pat in _PII_PATTERNS))


def redact_pii(text: str) -> tuple[str, int]:
    """Replace PII spans with ``<PII_TYPE>`` sentinels. Returns (text, hits)."""
    hits = 0

    def _sub(match: re.Match[str]) -> str:
        nonlocal hits
        hits += 1
        kind = match.lastgroup or "PII"
        return f"<{kind}>"

    return _REDACT_RE.sub(_sub, text), hits


def redact_pii_batch_gpu(texts: list[str]) -> list[str]:
    """cuDF-accelerated batch PII redaction when RAPIDS is available."""
    try:
        import cudf  # type: ignore
    except ImportError:
        return [redact_pii(t)[0] for t in texts]
    df = cudf.DataFrame({"text": texts})
    for name, pat in _PII_PATTERNS:
        df["text"] = df["text"].str.replace(pat.pattern, f"<{name}>", regex=True)
    return df["text"].to_pandas().tolist()


# ---------------------------------------------------------------------------
# Quality filtering: fastText-style classifier ensemble + heuristics.
# ---------------------------------------------------------------------------
@dataclass
class QualityScores:
    perplexity: float      # lower is better (from KenLM / classifier)
    educational: float     # FineWeb-Edu style classifier output [0, 1]
    language_id: float     # P(language == target)
    nsfw: float            # P(nsfw)
    boilerplate: float     # P(boilerplate)
    toxicity: float        # P(toxic)


def _heuristic_score(text: str) -> QualityScores:
    """Deterministic fallback scorer used when fastText models are absent.

    Implements the same feature family as the classifier ensemble so the
    pipeline shape is identical in CPU-only CI environments.
    """
    if not text.strip():
        return QualityScores(0.0, 0.0, 0.0, 1.0, 1.0, 1.0)
    words = text.split()
    n_words = len(words)
    n_chars = len(text)
    avg_word_len = n_chars / max(n_words, 1)
    alnum_ratio = sum(c.isalnum() for c in text) / max(n_chars, 1)
    unique_ratio = len({w.lower() for w in words}) / max(n_words, 1)
    sentence_count = max(text.count(".") + text.count("!") + text.count("?"), 1)
    words_per_sentence = n_words / sentence_count
    # Repetition / boilerplate heuristics
    line_repeats = len(text.splitlines()) - len(set(text.splitlines()))
    boilerplate = min(1.0, line_repeats / max(len(text.splitlines()), 1))
    # crude toxic-token marker count
    toxic_hits = sum(
        text.lower().count(w) for w in ("fuck", "shit", "kill all", "nazi")
    )
    toxicity = min(1.0, toxic_hits / 5.0)
    # educational proxy: presence of structure + moderate word length + unique lexicon
    educational = max(
        0.0,
        min(
            1.0,
            0.35 * min(words_per_sentence / 25.0, 1.0)
            + 0.35 * unique_ratio
            + 0.30 * (1.0 - abs(avg_word_len - 5.5) / 8.0),
        ),
    )
    # perplexity proxy: penalize low unique ratio and low alnum ratio
    perplexity = 10.0 + 400.0 * (1.0 - unique_ratio) + 200.0 * (1.0 - alnum_ratio)
    return QualityScores(
        perplexity=perplexity,
        educational=educational,
        language_id=1.0,
        nsfw=0.0,
        boilerplate=boilerplate,
        toxicity=toxicity,
    )


class QualityFilter:
    """FastText/classifier-ensemble quality gate.

    If FastText models are present under ``model_dir`` they are used;
    otherwise the deterministic heuristic ensemble is used. Both paths emit
    identical :class:`QualityScores` so thresholds are portable.
    """

    def __init__(self, model_dir: str | None = None, threshold: float = 0.5):
        self.threshold = threshold
        self._models: dict[str, object] = {}
        if model_dir:
            self._load_fasttext(model_dir)

    def _load_fasttext(self, model_dir: str) -> None:
        try:
            import fasttext  # type: ignore
        except ImportError:
            return
        from pathlib import Path

        for name in ("perplexity", "educational", "nsfw", "boilerplate", "toxicity"):
            p = Path(model_dir) / f"{name}.bin"
            if p.exists():
                self._models[name] = fasttext.load_model(str(p))

    def score(self, text: str) -> QualityScores:
        if not self._models:
            return _heuristic_score(text)
        scores = _heuristic_score(text)  # base
        vals: dict[str, float] = {}
        for name, model in self._models.items():
            labels, probs = model.predict(text.replace("\n", " ")[:2000])  # type: ignore[union-attr]
            vals[name] = float(probs[0])
        return QualityScores(
            perplexity=vals.get("perplexity", scores.perplexity),
            educational=vals.get("educational", scores.educational),
            language_id=1.0,
            nsfw=vals.get("nsfw", scores.nsfw),
            boilerplate=vals.get("boilerplate", scores.boilerplate),
            toxicity=vals.get("toxicity", scores.toxicity),
        )

    def accept(self, text: str) -> tuple[bool, QualityScores]:
        s = self.score(text)
        ok = (
            s.nsfw < 0.5
            and s.toxicity < 0.5
            and s.boilerplate < 0.5
            and s.educational >= self.threshold * 0.5
            and s.perplexity < 250.0
        )
        return ok, s


def normalize_unicode(text: str, enable_ftfy: bool = True) -> str:
    """ftfy Unicode repair + NFKC normalization."""
    if enable_ftfy and ftfy is not None:
        text = ftfy.fix_text(text)
    text = unicodedata.normalize("NFKC", text)
    # Collapse control characters except newline/tab.
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c)[0] != "C")
    return text


def normalize_batch(texts: Iterable[str], enable_ftfy: bool = True) -> list[str]:
    return [normalize_unicode(t, enable_ftfy) for t in texts]


def content_hash(text: str) -> str:
    """Stable sha256 for exact deduplication."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
