"""Version control for evolution experiments and continual-learning weights:
immutable commits, exact rollback, eval-gated weight changes, provenance."""

from __future__ import annotations

import numpy as np
import pytest

from beyond_frontier.continual.doc_to_lora import DocAdapter
from beyond_frontier.continual.weight_versioning import (
    EvalGateError,
    WeightVersionStore,
)
from beyond_frontier.evolution.versioning import (
    EvolutionHistory,
    RollbackError,
    UnknownVersionError,
)


# ---------------------------------------------------------------------------
# evolution history
# ---------------------------------------------------------------------------
def _cand(program: str, score: float):
    return {"program": program, "program_id": program[:8], "score": score}


def test_commit_and_query():
    h = EvolutionHistory()
    h.commit_generation(1, [_cand("a", 0.5)], "a", 0.5)
    h.commit_generation(2, [_cand("b", 0.7)], "b", 0.7)
    assert h.versions() == ["gen-0001", "gen-0002"]
    assert h.current == "gen-0002"
    assert h.get("gen-0001").best_score == 0.5
    assert len(h) == 2
    summary = h.summary()
    assert summary["current"] == "gen-0002"
    assert summary["scores"]["gen-0002"] == 0.7
    assert all(len(v) == 16 for v in summary["hashes"].values())


def test_duplicate_version_rejected():
    h = EvolutionHistory()
    h.commit_generation(1, [], None, 0.0)
    with pytest.raises(ValueError, match="already committed"):
        h.commit_generation(1, [], None, 0.0)


def test_rollback_restores_exact_snapshot():
    h = EvolutionHistory()
    h.commit_generation(1, [_cand("old", 0.4)], "old", 0.4)
    h.commit_generation(2, [_cand("new", 0.9)], "new", 0.9)
    restored = h.rollback("gen-0001")
    assert h.current == "gen-0001"
    assert restored.best_score == 0.4
    assert restored.population[0]["program"] == "old"


def test_rollback_to_current_refused():
    h = EvolutionHistory()
    h.commit_generation(1, [], None, 0.0)
    with pytest.raises(RollbackError, match="already at"):
        h.rollback("gen-0001")


def test_rollback_unknown_version():
    h = EvolutionHistory()
    with pytest.raises(UnknownVersionError):
        h.rollback("gen-9999")


def test_rng_state_roundtrip():
    h = EvolutionHistory()
    import random
    rng = random.Random(42)
    rng.random()
    h.commit_generation(1, [], None, 0.0, rng_state=rng.getstate())
    state = h.restore_rng("gen-0001")
    rng2 = random.Random()
    rng2.setstate(state)
    # the restored stream matches the original from that point
    assert rng.random() == rng2.random()


def test_persisted_history_reloads(tmp_path):
    h = EvolutionHistory(store_dir=tmp_path)
    h.commit_generation(1, [_cand("x", 1.0)], "x", 1.0)
    files = list(tmp_path.glob("gen-*.json"))
    assert len(files) == 1
    import json
    payload = json.loads(files[0].read_text())
    assert payload["version"] == "gen-0001"
    assert payload["best_score"] == 1.0


def test_full_evolution_run_commits_versions(tmp_path):
    from beyond_frontier.evolution.openevolve import (
        OpenEvolve,
        OpenEvolveConfig,
    )

    cfg = OpenEvolveConfig(population_size=4, generations=3, seed=7,
                           check_determinism=True,
                           out_dir=str(tmp_path / "evolve"))
    evo = OpenEvolve(
        evaluator=lambda src: float(len(src)),
        seed_program="def f(x):\n    return x + 1\n",
        config=cfg,
    )
    report = evo.run()
    assert report["generations"] == 3
    assert len(report["versions"]) == 3
    assert report["auto_deploy"] is False
    # rollback after the run
    evo.history.rollback("gen-0001")
    assert evo.history.current == "gen-0001"
    # history persisted to disk
    assert (tmp_path / "evolve" / "history" / "gen-0001.json").exists()


# ---------------------------------------------------------------------------
# continual weight versioning
# ---------------------------------------------------------------------------
def _adapter(seed: int, scale: float = 1.0) -> DocAdapter:
    rng = np.random.default_rng(seed)
    return DocAdapter(
        doc_id=f"doc-{seed}",
        A=rng.normal(size=(8, 4)) * scale,
        B=rng.normal(size=(4, 8)) * scale,
        z=rng.normal(size=(8,)),
    )


def _gate(adapter: DocAdapter) -> dict[str, float]:
    return {"score": float(np.abs(adapter.B).sum())}


def test_initial_version_recorded():
    store = WeightVersionStore(_adapter(0), _gate, gate_threshold=5.0)
    assert store.current == "v0"
    assert store.versions() == ["v0"]
    rec = store.record("v0")
    assert rec.parent is None
    assert rec.gate_passed is True
    assert len(rec.adapter_hash) == 64
    assert rec.provenance["note"] == "initial weights"


def test_commit_passing_gate_applies_weights():
    adapter = _adapter(0)
    store = WeightVersionStore(adapter, _gate, gate_threshold=5.0)
    new = _adapter(1, scale=10.0)
    expected_b = new.B.copy()
    rec = store.commit(new, provenance={"source": "doc-1"})
    assert rec.version == "v1"
    assert rec.parent == "v0"
    assert rec.gate_scores["score"] >= 5.0
    assert rec.provenance["source"] == "doc-1"
    # live adapter now carries the new weights
    assert np.allclose(store.adapter.B, expected_b)


def test_commit_failing_gate_rejects_and_preserves_weights():
    adapter = _adapter(0)
    store = WeightVersionStore(adapter, _gate, gate_threshold=5.0)
    before = store.adapter.B.copy()
    with pytest.raises(EvalGateError, match="NOT applied"):
        store.commit(_adapter(2, scale=0.0001))
    # live weights untouched, version not bumped
    assert store.current == "v0"
    assert store.versions() == ["v0"]
    assert np.array_equal(store.adapter.B, before)


def test_rollback_restores_previous_weights():
    adapter = _adapter(0)
    store = WeightVersionStore(adapter, _gate, gate_threshold=5.0)
    v0_b = store.adapter.B.copy()
    store.commit(_adapter(1, scale=10.0), provenance={"source": "a"})
    assert not np.allclose(store.adapter.B, v0_b)
    store.rollback("v0")
    assert store.current == "v0"
    assert np.array_equal(store.adapter.B, v0_b)


def test_rollback_to_middle_version():
    adapter = _adapter(0)
    store = WeightVersionStore(adapter, _gate, gate_threshold=1.0)
    store.commit(_adapter(1, scale=5.0))    # v1
    b1 = store.adapter.B.copy()
    store.commit(_adapter(3, scale=20.0))   # v2
    store.rollback("v1")
    assert store.current == "v1"
    assert np.array_equal(store.adapter.B, b1)


def test_provenance_chain_is_complete():
    adapter = _adapter(0)
    store = WeightVersionStore(adapter, _gate, gate_threshold=1.0)
    store.commit(_adapter(1, scale=5.0), provenance={"doc": "d1"})
    store.commit(_adapter(3, scale=20.0), provenance={"doc": "d2"})
    chain = store.provenance_chain()
    assert [c["version"] for c in chain] == ["v0", "v1", "v2"]
    assert [c["parent"] for c in chain] == [None, "v0", "v1"]
    assert chain[1]["provenance"]["doc"] == "d1"
    assert all(c["gate_passed"] for c in chain)
    exported = store.export()
    assert exported["current"] == "v2"
    assert len(exported["chain"]) == 3


def test_unknown_rollback_target():
    store = WeightVersionStore(_adapter(0), _gate, gate_threshold=0.0)
    with pytest.raises(KeyError):
        store.rollback("v99")
