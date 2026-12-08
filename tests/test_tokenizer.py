"""Tokenizer tests: real BPE training, round-trips, serialization,
modality token registry, and corpus fingerprinting."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from models.tokenizer import (
    BPETokenizer,
    SpecialTokens,
    train_tokenizer,
)

CORPUS = [
    f"the robot moves to waypoint {(i * 7) % 50} then turns by "
    f"{(i * 13) % 50} degrees and reports sum {((i * 7) + (i * 13)) % 50}"
    for i in range(80)
] + [
    "training data requires a license record for every document",
    "evaluation data must be decontaminated before release",
]


@pytest.fixture(scope="module")
def tok() -> BPETokenizer:
    return train_tokenizer(CORPUS, vocab_size=384)


def test_training_produces_vocab_and_merges(tok: BPETokenizer):
    assert len(tok.vocab) > 50
    assert len(tok.merges) > 10
    assert tok.corpus_fingerprint
    assert tok.config_hash()


def test_encode_decode_roundtrip(tok: BPETokenizer):
    for text in CORPUS[:10]:
        ids = tok.encode(text)
        assert ids, text
        decoded = tok.decode(ids)
        assert decoded.strip() == text.strip(), (text, decoded)


def test_special_tokens_registered_first(tok: BPETokenizer):
    specials = SpecialTokens()
    for t in specials.all_tokens():
        assert t in tok.vocab
    # specials occupy the lowest ids (registered before corpus symbols)
    assert tok.vocab[specials.pad] == 0


def test_bos_eos_handling(tok: BPETokenizer):
    ids = tok.encode("hello world", add_bos=True, add_eos=True)
    assert ids[0] == tok.vocab[tok.special.bos]
    assert ids[-1] == tok.vocab[tok.special.eos]


def test_unknown_token_for_empty_vocab_symbol():
    t = BPETokenizer(vocab={"<|pad|>": 0, "<|unk|>": 1, "<|bos|>": 2,
                            "<|eos|>": 3})
    # encode without training: every symbol maps to unk
    ids = t.encode("zz")
    assert all(i == 1 for i in ids)


def test_batch_padding_and_lengths(tok: BPETokenizer):
    padded, lengths = tok.encode_batch(
        ["short one", "a considerably longer sentence here"],
        add_bos=True, pad=True,
    )
    assert len(padded) == 2
    assert all(len(p) == len(padded[0]) for p in padded)
    assert lengths[1] > lengths[0]
    pad_id = tok.vocab[tok.special.pad]
    assert padded[0][-1] == pad_id or lengths[0] == len(padded[0])


def test_save_load_roundtrip(tmp_path: Path, tok: BPETokenizer):
    p = tmp_path / "tokenizer.json"
    tok.save(p)
    tok2 = BPETokenizer.load(p)
    assert tok2.config_hash() == tok.config_hash()
    assert tok2.vocab == tok.vocab
    assert tok2.merges == tok.merges
    text = CORPUS[0]
    assert tok2.encode(text) == tok.encode(text)


def test_load_rejects_future_format(tmp_path: Path):
    payload = {
        "format_version": 99,
        "vocab": {}, "merges": [], "special": {},
    }
    p = tmp_path / "future.json"
    p.write_text(json.dumps(payload))
    with pytest.raises(ValueError):
        BPETokenizer.load(p)


def test_modality_span_wrapping(tok: BPETokenizer):
    ids = tok.encode("hello world")
    wrapped = tok.modality_span("image", ids)
    assert wrapped[0] == tok.vocab[tok.special.image_start]
    assert wrapped[-1] == tok.vocab[tok.special.image_end]
    assert wrapped[1:-1] == ids
    for mod, start, end in (
        ("audio", tok.special.audio_start, tok.special.audio_end),
        ("video", tok.special.video_start, tok.special.video_end),
        ("spatial", tok.special.spatial_start, tok.special.spatial_end),
        ("action", tok.special.action_start, tok.special.action_end),
        ("tool", tok.special.tool_start, tok.special.tool_end),
    ):
        w = tok.modality_span("x" if False else mod, ids)
        assert w[0] == tok.vocab[start]
        assert w[-1] == tok.vocab[end]
    with pytest.raises(KeyError):
        tok.modality_span("unknown_modality", ids)


def test_corpus_fingerprint_changes_with_content():
    a = BPETokenizer.fingerprint_corpus(["hello", "world"])
    b = BPETokenizer.fingerprint_corpus(["hello", "there"])
    assert a != b
    assert a == BPETokenizer.fingerprint_corpus(["hello", "world"])


def test_training_is_deterministic():
    t1 = train_tokenizer(CORPUS, vocab_size=256)
    t2 = train_tokenizer(CORPUS, vocab_size=256)
    assert t1.vocab == t2.vocab
    assert t1.merges == t2.merges


def test_tiny_vocab_size_rejected():
    with pytest.raises(ValueError):
        train_tokenizer(CORPUS, vocab_size=5)
