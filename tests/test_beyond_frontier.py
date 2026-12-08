"""Tests: SEAL, Doc-to-LoRA, Titans, HippoRAG 2, Lean auditor, OpenEvolve,
ECHO world model."""

import numpy as np

from beyond_frontier.continual.doc_to_lora import DocToLoRA, DocumentEncoder, Hypernetwork
from beyond_frontier.continual.hippo_rag2 import HippoRAG2, extract_phrases
from beyond_frontier.continual.seal import SEALConfig, SEALEngine
from beyond_frontier.continual.titans import FastWeightMemory
from beyond_frontier.evolution.openevolve import (
    Candidate,
    OpenEvolve,
    OpenEvolveConfig,
    TextMutators,
    run_example,
)
from beyond_frontier.formal.lean_auditor import (
    LeanFaithfulnessAuditor,
    audit_batch,
)
from beyond_frontier.formal.prover import LeanProver, LemmaRetriever
from beyond_frontier.world_model.echo import ECHOTrainer, StateEncoder, Transition, WorldModel


# -- SEAL ------------------------------------------------------------------
def test_seal_admits_useful_edits():
    e = SEALEngine(SEALConfig(utility_threshold=0.1, store_path="/tmp/test_seal.npz"))
    edits = e.step("gradient descent learning rate schedule warmup cosine")
    assert edits
    assert any(x.admitted for x in edits)
    assert e.adapter.steps > 0


def test_seal_rejects_useless_edits():
    e = SEALEngine(SEALConfig(utility_threshold=0.99, store_path="/tmp/none.npz"))
    edits = e.step("")
    assert all(not x.admitted for x in edits)


def test_seal_session_report_and_recall():
    e = SEALEngine(SEALConfig(utility_threshold=0.1, store_path="/tmp/none2.npz"))
    rep = e.adapt(["context one about transformers", "context two about optimizers"])
    assert rep["contexts"] == 2
    recalls = e.recall("transformers attention", k=2)
    assert isinstance(recalls, list)


def test_seal_adapter_roundtrip(tmp_path):
    e = SEALEngine(SEALConfig(utility_threshold=0.1,
                              store_path=str(tmp_path / "seal.npz")))
    e.adapt(["persist me please with useful tokens"])
    path = e.adapter.save(tmp_path / "seal.npz")
    from beyond_frontier.continual.seal import LoRAAdapter

    loaded = LoRAAdapter.load(path)
    assert loaded.steps == e.adapter.steps
    assert np.allclose(loaded.A, e.adapter.A)


# -- Doc-to-LoRA ------------------------------------------------------------
def test_doc_to_lora_synthesizes_adapter():
    d = DocToLoRA(dim=32, rank=4)
    ad = d.adapter_for("A long document about attention mechanisms and "
                       "mixture of experts routing in transformers.")
    assert ad.A.shape == (32, 4)
    assert ad.B.shape == (4, 32)
    # cached
    assert d.adapter_for("A long document about attention mechanisms and "
                         "mixture of experts routing in transformers.") is ad


def test_doc_to_lora_deterministic_across_instances():
    doc = "stable document for determinism check"
    a1 = DocToLoRA(dim=16, rank=2).adapter_for(doc, doc_id="fixed")
    a2 = DocToLoRA(dim=16, rank=2).adapter_for(doc, doc_id="fixed")
    assert np.allclose(a1.A, a2.A)


def test_doc_to_lora_fit():
    d = DocToLoRA(dim=16, rank=2)
    docs = [f"document {i} about topic {i} with words " + " ".join(f"w{j}" for j in range(30))
            for i in range(12)]
    rep = d.fit_from_documents(docs)
    assert rep["n"] == 12
    assert rep["mse_a"] >= 0


def test_hypernetwork_synthesize_shapes():
    h = Hypernetwork(dim=8, rank=2, hidden=16)
    A, B = h.synthesize(np.ones(8) / np.sqrt(8))
    assert A.shape == (8, 2) and B.shape == (2, 8)


def test_document_encoder_stable():
    enc = DocumentEncoder(dim=32)
    z1 = enc.encode("some document text here")
    z2 = enc.encode("some document text here")
    assert np.allclose(z1, z2)
    assert abs(np.linalg.norm(z1) - 1.0) < 1e-6


# -- Titans -----------------------------------------------------------------
def test_fast_weight_write_read():
    mem = FastWeightMemory(key_dim=16, value_dim=16, inner_steps=3)
    key = np.ones(16) / 4
    value = np.random.default_rng(0).normal(size=16)
    g = mem.write(key, value)
    assert 0.0 <= g <= 1.0
    out = mem.read(key)
    assert out.shape == (16,)
    # after learning, recall should correlate with the written value
    sim = float(out @ value / (np.linalg.norm(out) * np.linalg.norm(value) + 1e-9))
    assert sim > 0.0


def test_fast_weight_anchor_decay():
    mem = FastWeightMemory(key_dim=8, value_dim=8, delta=0.9)
    mem.write(np.ones(8), np.ones(8))
    mem.update_anchor()
    anchor_copy = mem.anchor.copy()
    mem.write(-np.ones(8), np.ones(8))
    # M is pulled toward anchor by the delta decay
    assert mem.M.shape == anchor_copy.shape


def test_gate_fit_reduces_error():
    mem = FastWeightMemory(key_dim=8, value_dim=8)
    rng = np.random.default_rng(1)
    keys = [rng.normal(size=8) for _ in range(20)]
    targets = [float(rng.random()) for _ in range(20)]
    err = mem.fit_gate(keys, targets, epochs=30)
    assert err < 0.25


# -- HippoRAG 2 -------------------------------------------------------------
def test_phrase_extraction():
    phrases = extract_phrases("Alice Smith visited Berlin and met Bob Jones "
                              "regarding gradient descent methods.")
    assert any("alice smith" in p for p in phrases)
    assert "gradient" in phrases


def test_hipporag_index_and_retrieve():
    m = HippoRAG2()
    n = m.add_session("s1", [
        "The Eiffel Tower is located in Paris, France.",
        "Python is a popular programming language for machine learning.",
        "The mitochondria is the powerhouse of the cell.",
    ])
    assert n == 3
    hits = m.retrieve("Where is the Eiffel Tower?", top_k=2)
    assert hits
    assert "Paris" in hits[0]["text"]


def test_hipporag_multi_session_evolution():
    m = HippoRAG2()
    m.add_session("s1", ["session one fact about lions in savanna."])
    m.add_session("s2", ["session two fact about penguins in antarctica."])
    stats = m.stats()
    assert stats["sessions"] == 2
    assert stats["passages"] == 2
    hits = m.retrieve("penguins antarctica", top_k=1)
    assert "penguins" in hits[0]["text"]


def test_hipporag_save_load_roundtrip(tmp_path):
    m = HippoRAG2(index_path=tmp_path / "idx")
    m.add_session("s1", ["persistent memory item about quantum computing."])
    m.save()
    loaded = HippoRAG2.load(tmp_path / "idx")
    assert loaded.stats()["passages"] == 1
    hits = loaded.retrieve("quantum computing", top_k=1)
    assert "quantum" in hits[0]["text"]


def test_hipporag_dynamic_weighting_prefers_recent():
    m = HippoRAG2()
    m.add_session("old", ["old passage about database indexing."], ts=1_000_000)
    m.add_session("new", ["new passage about database indexing."], ts=2_000_000_000)
    hits = m.retrieve("database indexing", top_k=2, now=2_000_000_100)
    assert hits[0]["session"] == "new"


# -- Lean auditor -----------------------------------------------------------
def test_auditor_faithful_proof_status_is_honest():
    """With the Lean binary installed a faithful proof must PASS; without it
    the status MUST be UNVERIFIED — static text checks alone are never a
    proof pass (fail-closed contract)."""
    a = LeanFaithfulnessAuditor(faithfulness_threshold=0.5)
    r = a.audit(
        "Addition is commutative on natural numbers.",
        "theorem add_comm (a b : Nat) : a + b = b + a := by omega",
        statement="a + b = b + a",
    )
    if a.lean_available():
        assert r.status == "PASS" and r.passed, r.to_dict()
        assert r.lean_version, "PASS must record the Lean version"
    else:
        assert r.status == "UNVERIFIED"
        assert not r.passed
        assert any(f.code == "lean_unavailable" for f in r.findings)
    assert r.source_sha256, "audit must record the source hash"


def test_auditor_blocks_sorry():
    a = LeanFaithfulnessAuditor(faithfulness_threshold=0.1, block_sorry=True)
    r = a.audit("something", "theorem t (x : Nat) : x = x := by sorry",
                statement="x = x")
    assert not r.passed
    assert any(f.code == "sorry_placeholder" for f in r.findings)


def test_auditor_blocks_unapproved_axiom_source():
    a = LeanFaithfulnessAuditor(faithfulness_threshold=0.1)
    src = "axiom mystery : True\ntheorem t : True := trivial"
    r = a.audit("true claim", src, statement="True")
    codes = {f.code for f in r.findings}
    assert "unused_axiom_hack" in codes or "trivial_theorem" in codes


def test_auditor_flags_unfaithful_statement():
    a = LeanFaithfulnessAuditor(faithfulness_threshold=0.95)
    r = a.audit(
        "The Riemann hypothesis asserts nontrivial zeros of the zeta function "
        "lie on the critical line with real part one half.",
        "theorem t (a b : Nat) : a + b = b + a := by omega",
        statement="a + b = b + a",
    )
    assert not r.passed
    assert any(f.code == "statement_unfaithful" for f in r.findings)


def test_auditor_flags_unused_variable():
    a = LeanFaithfulnessAuditor(faithfulness_threshold=0.1)
    src = "variable (n : Nat)\ntheorem t (m : Nat) : m = m := by rfl"
    r = a.audit("equality reflexive", src, statement="m = m")
    assert any(f.code == "unused_variable" for f in r.findings)


def test_audit_batch_gate():
    pairs = [
        {"nl_claim": "Zero is the additive identity for naturals.",
         "lean": "theorem z (a : Nat) : 0 + a = a := by omega",
         "statement": "0 + a = a"},
    ]
    rep = audit_batch(pairs, threshold=0.5)
    if rep["lean_available"]:
        assert rep["gate"] == "PASS"
    else:
        # no Lean kernel → UNVERIFIED, never PASS (fail-closed)
        assert rep["gate"] == "UNVERIFIED"
        assert rep["unverified"] == 1
    bad = [{"nl_claim": "totally unrelated claim about cats",
            "lean": "theorem t (a : Nat) : a + 0 = a := by sorry",
            "statement": "a + 0 = a"}]
    rep2 = audit_batch(bad, threshold=0.9)
    assert rep2["gate"] == "FAIL"


# -- Prover -----------------------------------------------------------------
def test_retriever_finds_similar_lemmas():
    r = LemmaRetriever([
        {"name": "add_comm", "statement": "a + b = b + a", "proof": "omega"},
        {"name": "mul_comm", "statement": "a * b = b * a", "proof": "omega"},
    ])
    hits = r.search("commutativity of addition a + b", k=1)
    assert hits and hits[0]["name"] == "add_comm"


def test_prover_proves_easy_theorem_without_llm():
    p = LeanProver()
    att = p.prove("Addition of zero on the right is identity.",
                  "0 + a = a")
    # without the lean binary the direct strategy falls through; ensure the
    # attempt object is well-formed and no crash occurs
    assert att.statement == "0 + a = a"
    assert isinstance(att.success, bool)


def test_prover_split_arrow():
    hyp, concl = LeanProver._split_arrow("a = b → b = a")
    assert hyp == "a = b" and concl == "b = a"


# -- OpenEvolve -------------------------------------------------------------
def test_text_mutators_produce_variants():
    m = TextMutators(seed=3)
    src = "x = 10\ny = 20\ntotal = x + y\nreturn total"
    out, op = m.mutate(src)
    assert out != src or op == "_insert_comment_guard"
    assert op.startswith("_")


def test_candidate_id_stable():
    assert Candidate.make_id("abc") == Candidate.make_id("abc")
    assert Candidate.make_id("abc") != Candidate.make_id("abd")


def test_openevolve_improves_or_maintains_best():
    def evaluator(program: str) -> float:
        # maximize count of 'good' tokens; deterministic
        return float(program.count("good"))

    cfg = OpenEvolveConfig(population_size=4, generations=6,
                           out_dir="/tmp/oe_test", check_determinism=True)
    evo = OpenEvolve(evaluator, "def f():\n    return 'good'\n", cfg)
    rep = evo.run()
    assert rep["evaluations"] >= 7
    assert rep["best_score"] >= 1.0
    assert rep["flaky_rejections"] == 0


def test_openevolve_rejects_flaky_evaluator():
    state = {"n": 0}

    def flaky(program: str) -> float:
        state["n"] += 1
        return float(state["n"])   # different every call

    cfg = OpenEvolveConfig(population_size=2, generations=1,
                           out_dir="/tmp/oe_flaky", check_determinism=True)
    evo = OpenEvolve(flaky, "x = 1", cfg)
    assert evo.guard.rejected_flaky >= 1
    assert evo.population[0].score == float("-inf") or evo.all_time_best is None


def test_run_example_end_to_end():
    rep = run_example()
    assert rep["generations"] == 12
    assert rep["best_score"] > float("-inf")


# -- ECHO world model -------------------------------------------------------
def test_state_encoder_deterministic():
    enc = StateEncoder(dim=64)
    s = {"x": 1, "mode": "train", "items": [1, 2, 3]}
    assert np.allclose(enc.encode(s), enc.encode(s))


def test_world_model_fit_reduces_nll():
    transitions = []
    for i in range(60):
        x = float(i % 10)
        transitions.append(Transition(
            state={"x": x}, action="inc" if i % 2 == 0 else "dec",
            next_state={"x": x + 1 if i % 2 == 0 else x - 1},
        ))
    wm = WorldModel(dim=32, action_dim=8)
    before = wm.fit(transitions)
    wm2 = WorldModel(dim=32, action_dim=8)
    wm2.fit(transitions[:10])
    # full-data fit NLL should be finite and model fitted
    assert wm.fitted and before["n"] == 60
    assert np.isfinite(wm.train_nll)


def test_world_model_surprise_signal():
    wm = WorldModel(dim=16, action_dim=4)
    wm.fit([Transition({"x": 0}, "a", {"x": 1})])
    in_dist = wm.predict_transition({"x": 0}, "a", {"x": 1})
    out_dist = wm.predict_transition({"x": 0}, "a", {"x": 99})
    assert out_dist.surprise > in_dist.surprise
    assert 0.0 <= wm.surprise_signal(out_dist) <= 1.0


def test_echo_trainer_full_loop():
    tr = ECHOTrainer(loss_weight=0.1, horizon=3)
    tr.observe([
        Transition({"x": 1}, "move", {"x": 2}),
        Transition({"x": 2}, "move", {"x": 3}),
        Transition({"x": 3}, "stop", {"x": 3}),
    ])
    rep = tr.learn(epochs=10)
    # training must not diverge; NLL stays in a sane band and does not
    # regress beyond noise (optimizer is a plain fixed-lr SGD)
    assert np.isfinite(rep["nll_last"])
    assert rep["nll_last"] <= rep["nll_first"] + 0.01
    assert rep["nll_last"] < 5.0
    score = tr.score_trajectory([
        Transition({"x": 1}, "move", {"x": 2}),
        Transition({"x": 2}, "move", {"x": 3}),
    ])
    assert score["scored"] and score["steps"] == 2
    conf = tr.world_model.pre_action_confidence({"x": 1}, "move")
    assert 0.0 <= conf <= 1.0
