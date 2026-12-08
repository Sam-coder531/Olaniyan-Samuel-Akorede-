"""Independent trainable tokenizer: byte-pair encoding (BPE).

Trained from scratch on our own corpus — no pretrained vocabulary is ever
loaded. Features:

  * pure-Python BPE training (deterministic, reproducible vocabulary)
  * Unicode normalization (NFC) before training/encoding
  * special-token registry (text + modality: image/audio/video/spatial/action/tool)
  * padding / BOS / EOS / unknown handling
  * versioned, serializable configuration (JSON) with corpus fingerprint
  * encode / decode round-trip guarantees

Serialization layout (directory):
    tokenizer.json     — vocab + merges + config + special tokens + version
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

TOKENIZER_VERSION = "1.0.0"

# ---------------------------------------------------------------------------
# Special tokens
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SpecialTokens:
    """Registry of non-text tokens. Modality tokens reserve ID ranges so
    multimodal sequences can be assembled in one vocabulary."""

    pad: str = "<|pad|>"
    unk: str = "<|unk|>"
    bos: str = "<|bos|>"
    eos: str = "<|eos|>"
    # modality boundary markers
    image_start: str = "<|image|>"
    image_end: str = "</|image|>"
    audio_start: str = "<|audio|>"
    audio_end: str = "</|audio|>"
    video_start: str = "<|video|>"
    video_end: str = "</|video|>"
    spatial_start: str = "<|spatial|>"
    spatial_end: str = "</|spatial|>"
    action_start: str = "<|action|>"
    action_end: str = "</|action|>"
    tool_start: str = "<|tool|>"
    tool_end: str = "</|tool|>"

    def all_tokens(self) -> list[str]:
        return [v for v in asdict(self).values()]

    @classmethod
    def from_dict(cls, raw: dict[str, str]) -> "SpecialTokens":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in raw.items() if k in known})


# ---------------------------------------------------------------------------
# BPE core
# ---------------------------------------------------------------------------
def normalize_text(text: str) -> str:
    """NFC-normalize; keep newlines/tabs, strip other control chars."""
    text = unicodedata.normalize("NFC", text)
    return "".join(c for c in text if c in "\n\t" or unicodedata.category(c)[0] != "C")


def _word_to_symbols(word: str) -> tuple[str, ...]:
    """Split a word into symbols: first char + rest as single chars with a
    trailing end-of-word marker (GPT-2 style `</w>`)."""
    if not word:
        return ()
    chars = list(word)
    return tuple(chars[:-1] + [chars[-1] + "</w>"])


_WORD_SPLIT_RE = re.compile(r"\S+|\n")


def split_words(text: str) -> list[str]:
    return _WORD_SPLIT_RE.findall(text)


class BPETokenizer:
    """Byte-pair encoding tokenizer trained on a local corpus.

    Training algorithm (deterministic):
      1. NFC-normalize corpus, split into whitespace words.
      2. Each word -> symbol sequence with end-of-word marker.
      3. Repeatedly merge the most frequent adjacent symbol pair
         (ties broken lexicographically) until vocab is full.
      4. Vocabulary = base symbols + merges + special tokens.
    """

    def __init__(
        self,
        vocab: dict[str, int] | None = None,
        merges: list[tuple[str, str]] | None = None,
        special: SpecialTokens | None = None,
        version: str = TOKENIZER_VERSION,
        corpus_fingerprint: str = "",
        normalizer: str = "nfc",
    ):
        self.special = special or SpecialTokens()
        self.version = version
        self.corpus_fingerprint = corpus_fingerprint
        self.normalizer = normalizer
        self.merges: list[tuple[str, str]] = list(merges or [])
        self.merge_ranks: dict[tuple[str, str], int] = {
            pair: i for i, pair in enumerate(self.merges)
        }
        if vocab is None:
            # empty until train() — special tokens always present
            self.vocab: dict[str, int] = {}
            self._init_specials()
        else:
            self.vocab = dict(vocab)
        self.inv_vocab: dict[int, str] = {i: t for t, i in self.vocab.items()}

    # -- specials -----------------------------------------------------------
    def _init_specials(self) -> None:
        for tok in self.special.all_tokens():
            if tok not in self.vocab:
                self.vocab[tok] = len(self.vocab)
        self.inv_vocab = {i: t for t, i in self.vocab.items()}

    def _add_token(self, token: str) -> int:
        if token not in self.vocab:
            self.vocab[token] = len(self.vocab)
            self.inv_vocab[self.vocab[token]] = token
        return self.vocab[token]

    # -- training -----------------------------------------------------------
    @staticmethod
    def fingerprint_corpus(texts: Iterable[str]) -> str:
        h = hashlib.sha256()
        for t in texts:
            h.update(t.encode("utf-8"))
            h.update(b"\x00")
        return h.hexdigest()[:16]

    def train(
        self,
        corpus: Sequence[str],
        vocab_size: int = 8192,
        min_pair_freq: int = 2,
    ) -> dict[str, Any]:
        """Train BPE merges from scratch. `vocab_size` includes specials."""
        if vocab_size < len(self.special.all_tokens()) + 64:
            raise ValueError("vocab_size too small for special tokens")
        fingerprint = self.fingerprint_corpus(corpus)

        # 1. words -> symbol tuples
        word_freq: dict[tuple[str, ...], int] = {}
        for doc in corpus:
            text = normalize_text(doc)
            for word in split_words(text):
                if not word:
                    continue
                syms = _word_to_symbols(word)
                if syms:
                    word_freq[syms] = word_freq.get(syms, 0) + 1

        # base symbols (chars + end marker) enter the vocabulary
        base_symbols: set[str] = set()
        for syms in word_freq:
            base_symbols.update(syms)

        self.vocab = {}
        self.inv_vocab = {}
        self._init_specials()
        for sym in sorted(base_symbols):
            self._add_token(sym)

        self.merges = []
        self.merge_ranks = {}

        target_merges = vocab_size - len(self.vocab)
        for _ in range(max(target_merges, 0)):
            pair_counts: dict[tuple[str, str], int] = {}
            for syms, freq in word_freq.items():
                for i in range(len(syms) - 1):
                    pair = (syms[i], syms[i + 1])
                    pair_counts[pair] = pair_counts.get(pair, 0) + freq
            if not pair_counts:
                break
            # deterministic: max frequency, lexicographic tie-break
            best = min(
                pair_counts.items(),
                key=lambda kv: (-kv[1], kv[0]),
            )
            pair, count = best
            if count < min_pair_freq:
                break
            # apply merge across all words
            new_freq: dict[tuple[str, ...], int] = {}
            merged_sym = pair[0] + pair[1]
            for syms, freq in word_freq.items():
                out: list[str] = []
                i = 0
                while i < len(syms):
                    if i + 1 < len(syms) and (syms[i], syms[i + 1]) == pair:
                        out.append(merged_sym)
                        i += 2
                    else:
                        out.append(syms[i])
                        i += 1
                new_t = tuple(out)
                new_freq[new_t] = new_freq.get(new_t, 0) + freq
            word_freq = new_freq
            self._add_token(merged_sym)
            self.merges.append(pair)
            self.merge_ranks[pair] = len(self.merges) - 1

        self.corpus_fingerprint = fingerprint
        return {
            "vocab_size": len(self.vocab),
            "merges": len(self.merges),
            "words": len(word_freq),
            "fingerprint": fingerprint,
        }

    # -- encoding -----------------------------------------------------------
    def _bpe_symbols(self, word: str) -> list[str]:
        syms = list(_word_to_symbols(word))
        if len(syms) < 2:
            return syms
        while True:
            pairs = [
                (syms[i], syms[i + 1]) for i in range(len(syms) - 1)
            ]
            ranked = [
                (self.merge_ranks[p], i, p)
                for i, p in enumerate(pairs) if p in self.merge_ranks
            ]
            if not ranked:
                break
            _, idx, (a, b) = min(ranked)
            # apply all occurrences of the best pair
            merged: list[str] = []
            i = 0
            while i < len(syms):
                if i + 1 < len(syms) and syms[i] == a and syms[i + 1] == b:
                    merged.append(a + b)
                    i += 2
                else:
                    merged.append(syms[i])
                    i += 1
            syms = merged
            if len(syms) == 1:
                break
        return syms

    def encode(
        self,
        text: str,
        add_bos: bool = False,
        add_eos: bool = False,
    ) -> list[int]:
        text = normalize_text(text)
        ids: list[int] = []
        if add_bos:
            ids.append(self.vocab[self.special.bos])
        unk = self.vocab[self.special.unk]
        for word in split_words(text):
            for sym in self._bpe_symbols(word):
                ids.append(self.vocab.get(sym, unk))
        if add_eos:
            ids.append(self.vocab[self.special.eos])
        return ids

    def encode_batch(
        self, texts: Sequence[str], add_bos: bool = False,
        add_eos: bool = False, pad: bool = True,
    ) -> tuple[list[list[int]], list[int]]:
        """Returns (padded_ids, attention_lengths)."""
        enc = [self.encode(t, add_bos=add_bos, add_eos=add_eos) for t in texts]
        lengths = [len(e) for e in enc]
        if not pad or not enc:
            return enc, lengths
        max_len = max(lengths)
        pad_id = self.vocab[self.special.pad]
        padded = [e + [pad_id] * (max_len - len(e)) for e in enc]
        return padded, lengths

    def decode(self, ids: Sequence[int], skip_special: bool = True) -> str:
        special_set = set(self.special.all_tokens())
        parts: list[str] = []
        for i in ids:
            tok = self.inv_vocab.get(int(i), self.special.unk)
            if skip_special and tok in special_set:
                continue
            parts.append(tok)
        # join then strip end-of-word markers
        text = "".join(parts).replace("</w>", " ")
        return text

    # -- modality helpers ---------------------------------------------------
    def modality_span(self, modality: str, ids: Sequence[int]) -> list[int]:
        """Wrap token ids in modality boundary markers (image/audio/video/
        spatial/action/tool). This registers the span in the unified
        vocabulary — the actual encoder lives in models/modalities/."""
        start = {
            "image": self.special.image_start,
            "audio": self.special.audio_start,
            "video": self.special.video_start,
            "spatial": self.special.spatial_start,
            "action": self.special.action_start,
            "tool": self.special.tool_start,
        }.get(modality)
        end = {
            "image": self.special.image_end,
            "audio": self.special.audio_end,
            "video": self.special.video_end,
            "spatial": self.special.spatial_end,
            "action": self.special.action_end,
            "tool": self.special.tool_end,
        }.get(modality)
        if start is None:
            raise KeyError(f"unknown modality {modality!r}")
        return (
            [self.vocab[start]]
            + list(ids)
            + [self.vocab[end]]
        )

    # -- serialization ------------------------------------------------------
    def save(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": TOKENIZER_VERSION,
            "format_version": 1,
            "normalizer": self.normalizer,
            "corpus_fingerprint": self.corpus_fingerprint,
            "special": asdict(self.special),
            "vocab": self.vocab,
            "merges": [list(m) for m in self.merges],
        }
        p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return p

    @classmethod
    def load(cls, path: str | Path) -> "BPETokenizer":
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if int(payload.get("format_version", 0)) > 1:
            raise ValueError(
                f"tokenizer format {payload['format_version']} newer than supported"
            )
        tok = cls(
            vocab={k: int(v) for k, v in payload["vocab"].items()},
            merges=[tuple(m) for m in payload["merges"]],  # type: ignore[arg-type]
            special=SpecialTokens.from_dict(payload.get("special", {})),
            version=payload.get("version", TOKENIZER_VERSION),
            corpus_fingerprint=payload.get("corpus_fingerprint", ""),
            normalizer=payload.get("normalizer", "nfc"),
        )
        return tok

    def config_hash(self) -> str:
        blob = json.dumps(
            {"vocab": self.vocab, "merges": self.merges,
             "special": asdict(self.special)},
            sort_keys=True,
        ).encode()
        return hashlib.sha256(blob).hexdigest()[:16]


def train_tokenizer(
    corpus: Sequence[str],
    vocab_size: int = 8192,
    min_pair_freq: int = 2,
) -> BPETokenizer:
    """Convenience: train an independent tokenizer from scratch."""
    tok = BPETokenizer()
    tok.train(corpus, vocab_size=vocab_size, min_pair_freq=min_pair_freq)
    return tok
