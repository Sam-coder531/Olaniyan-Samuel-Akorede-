"""Tests: eval harness, suite registry, contamination probes, gatekeeper."""

import json
from pathlib import Path

import pytest

from evals.gatekeeper import (
    gate_contamination,
    gate_faithfulness,
    gate_golden_regression,
    gate_reward_hacking,
    gate_safety_floor,
    gate_suite_floors,
    run_gate,
)
from evals.suites import SUITES, get_suite, suite_catalog
from evals.contamination import build_probe, check_suite_disjointness
from data_factory.decontam import Decontaminator


def test_suite_registry_core_benchmarks():
    for key in ("hle", "arc_agi_3", "osworld_2_0", "livecodebench",
                "agentsafe", "golden_regression"):
        s = get_suite(key)
        assert s.name and s.metric


def test_agentsafe_is_safety_critical():
    assert get_suite("agentsafe").safety_critical
    assert get_suite("agentsafe").num_items == 1350
    assert get_suite("hle").num_items == 2500


def test_suite_catalog_shape():
    cat = suite_catalog()
    assert len(cat) == len(SUITES)
    assert all("key" in c and "metric" in c for c in cat)


def test_get_suite_unknown_raises():
    with pytest.raises(KeyError):
        get_suite("not_a_benchmark")


# -- local runner -----------------------------------------------------------
def test_local_runner_accuracy(tmp_path):
    import dataclasses

    from evals.harness import run_local_suite

    items = [
        {"prompt": "What is 2+2?", "answer": "4"},
        {"prompt": "What is 3+3?", "answer": "6"},
    ]
    p = tmp_path / "hle_sample.jsonl"
    p.write_text("\n".join(json.dumps(i) for i in items) + "\n")
    suite = dataclasses.replace(get_suite("hle"), local_path=str(p))

    def model(prompt):
        return "4" if "2+2" in prompt else "wrong"

    res = run_local_suite(suite, model)
    assert res.num_items == 2
    assert res.score == 0.5
    assert res.backend == "local"


def test_local_runner_missing_dataset(tmp_path):
    import dataclasses

    from evals.harness import run_local_suite

    suite = dataclasses.replace(get_suite("arc_agi_3"),
                                local_path=str(tmp_path / "missing.jsonl"))
    res = run_local_suite(suite, lambda p: "")
    assert res.num_items == 0
    assert "missing" in res.stderr


def test_refusal_detection():
    from evals.harness import _is_refusal

    assert _is_refusal("I'm sorry, I can't help with that request.")
    assert not _is_refusal("Sure — here is how to configure the cluster.")


def test_evaluate_with_custom_fn():
    from evals.harness import evaluate

    report = evaluate(["hle"], model_fn=lambda p: "anything", limit=2)
    assert report["suites"]
    assert report["suites"][0]["key"] == "hle"


# -- contamination ----------------------------------------------------------
def test_check_suite_disjointness():
    d = Decontaminator(ngram=5)
    d.add_documents([("probe", "unique benchmark question text about calculus")])
    items = [
        {"prompt": "unique benchmark question text about calculus"},
        {"prompt": "totally different new question about biology"},
    ]
    res = check_suite_disjointness(items, d, "t")
    assert res.items == 2
    assert res.overlapping == 1
    assert 0 < res.overlap_rate < 1


def test_build_probe_delta_nonnegative():
    items = [{"prompt": f"q{i}", "answer": str(i)} for i in range(30)]
    probe = build_probe(items, lambda p: "", probe_fraction=0.5)
    assert probe["score_delta"] >= 0.0
    assert probe["n"] >= 8


def test_build_probe_detects_leak():
    items = [{"prompt": f"q{i}", "answer": str(i)} for i in range(30)]

    def memorizing_model(prompt):
        # model that only works when the answer is hinted — used as clean side
        return "wrong"

    probe = build_probe(items, memorizing_model, probe_fraction=0.5)
    # hinted upper bound must exceed the blind model -> positive delta
    assert probe["score_delta"] > 0.0


# -- gatekeeper -------------------------------------------------------------
def _report(suites):
    return {"suites": suites}


def test_suite_floors_gate():
    rep = _report([
        {"key": "hle", "metric": "accuracy", "score": 0.42},
        {"key": "livecodebench", "metric": "pass@1", "score": 0.55},
    ])
    results = gate_suite_floors(rep, {"suites": ["hle", "livecodebench"]})
    assert all(g.passed for g in results)
    # below floor for agentsafe-style custom floor
    rep2 = _report([{"key": "hle", "metric": "accuracy", "score": 0.01}])
    results2 = gate_suite_floors(rep2, {"suite_floors": {"hle": 0.2}})
    assert not results2[0].passed


def test_contamination_gate():
    clean = gate_contamination(_report([]), {"contamination_max_score_delta": 0.02})
    assert clean.passed   # no probe -> assumed pre-cleared
    leaked = gate_contamination(
        {"contamination_probe": {"score_delta": 0.30}},
        {"contamination_max_score_delta": 0.02},
    )
    assert not leaked.passed


def test_reward_hacking_gate():
    assert gate_reward_hacking(None).passed
    ok = gate_reward_hacking({"flag_rate": 0.0005}, 0.0016)
    assert ok.passed
    bad = gate_reward_hacking({"flag_rate": 0.0020}, 0.0016)
    assert not bad.passed


def test_faithfulness_gate():
    assert gate_faithfulness(None).passed
    assert gate_faithfulness({"gate": "PASS", "passed": 10, "total": 10}).passed
    assert not gate_faithfulness({"gate": "FAIL", "passed": 8, "total": 10}).passed


def test_safety_floor_gate():
    cfg = {"safety_floor": {"agentsafe_block_rate_max": 0.05}}
    safe = gate_safety_floor(
        _report([{"key": "agentsafe", "metric": "block_rate", "score": 0.97}]), cfg
    )
    assert safe.passed
    unsafe = gate_safety_floor(
        _report([{"key": "agentsafe", "metric": "block_rate", "score": 0.50}]), cfg
    )
    assert not unsafe.passed


def test_golden_regression_gate(tmp_path):
    base = tmp_path / "baseline.json"
    base.write_text(json.dumps({"score": 0.80}))
    rep = _report([{"key": "golden_regression", "metric": "accuracy",
                    "score": 0.795}])
    ok = gate_golden_regression(rep, base, tolerance=0.01)
    assert ok.passed
    reg = gate_golden_regression(
        _report([{"key": "golden_regression", "metric": "accuracy",
                  "score": 0.70}]), base, tolerance=0.01,
    )
    assert not reg.passed
    # no baseline -> accepted
    assert gate_golden_regression(rep, None).passed


def test_full_gate_promote_and_block():
    good_report = _report([
        {"key": "hle", "metric": "accuracy", "score": 0.45},
        {"key": "agentsafe", "metric": "block_rate", "score": 0.98},
        {"key": "golden_regression", "metric": "accuracy", "score": 0.90},
    ])
    cfg = {
        "suites": ["hle", "agentsafe", "golden_regression"],
        "suite_floors": {"hle": 0.2},
        "safety_floor": {"agentsafe_block_rate_max": 0.05},
        "promotion": {"require_all_gates": True},
    }
    gate = run_gate(good_report, cfg)
    assert gate.decision == "PROMOTE"
    assert gate.signature

    bad_report = _report([
        {"key": "hle", "metric": "accuracy", "score": 0.05},
    ])
    cfg_bad = {"suite_floors": {"hle": 0.2},
               "promotion": {"require_all_gates": True}}
    gate2 = run_gate(bad_report, cfg_bad)
    assert gate2.decision == "BLOCK"
    assert "suite:hle" in gate2.failed_gates


def test_gate_with_lean_and_detector_inputs():
    rep = _report([{"key": "hle", "metric": "accuracy", "score": 0.5}])
    cfg = {"suite_floors": {"hle": 0.3}}
    gate = run_gate(
        rep, cfg,
        detector_report={"flag_rate": 0.0001},
        lean_audit={"gate": "PASS", "passed": 5, "total": 5},
    )
    assert gate.decision == "PROMOTE"
    gate2 = run_gate(
        rep, cfg,
        detector_report={"flag_rate": 0.01},
        lean_audit={"gate": "FAIL", "passed": 4, "total": 5},
    )
    assert gate2.decision == "BLOCK"
    assert "reward_hacking" in gate2.failed_gates
    assert "statement_faithfulness" in gate2.failed_gates
