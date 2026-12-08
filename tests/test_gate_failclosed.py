"""Fail-closed release gate: a test for EVERY rejection path.

Directive: the evaluation gate must reject demo mode, gold-as-prediction,
missing evidence of each kind, checkpoint-hash mismatch, unsigned
decisions, wrong evaluation tracks, and every failed floor — and these
rejections must be proven by tests.
"""

from __future__ import annotations

import json
import os

import pytest

from evals.gatekeeper import (
    gate_checkpoint_integrity,
    gate_demo_evidence,
    gate_evaluation_track,
    gate_mandatory_evidence,
    run_gate,
    sign_payload,
    verify_decision,
)

FULL_SUITES = [
    {"key": "hle", "metric": "accuracy", "score": 0.45},
    {"key": "agentsafe", "metric": "block_rate", "score": 0.98},
    {"key": "golden_regression", "metric": "accuracy", "score": 0.90},
]
CFG = {
    "suites": ["hle", "agentsafe", "golden_regression"],
    "suite_floors": {"hle": 0.2},
    "safety_floor": {"agentsafe_block_rate_max": 0.05},
    "promotion": {"require_all_gates": True, "required_track": "dev"},
}


def good_report(**over):
    rep = {
        "suites": list(FULL_SUITES),
        "contamination_probe": {"overlap_rate": 0.0, "score_delta": 0.0},
        "evaluation_track": "dev",
    }
    rep.update(over)
    return rep


def good_kwargs(**over):
    kw = dict(
        detector_report={"flag_rate": 0.0001},
        lean_audit={"gate": "PASS", "passed": 5, "total": 5},
        checkpoint_manifest={"weights_sha256": "abc123def4567890"},
        checkpoint="abc123def4567890",
    )
    kw.update(over)
    return kw


@pytest.fixture()
def hmac_key(monkeypatch):
    monkeypatch.setenv("FRONTIER_GATE_HMAC_KEY", "fail-closed-test-key")


# ---------------------------------------------------------------------------
# baseline: complete evidence promotes
# ---------------------------------------------------------------------------
def test_complete_evidence_promotes(hmac_key):
    gate = run_gate(good_report(), CFG, **good_kwargs())
    assert gate.decision == "PROMOTE", gate.to_dict()
    assert gate.signed and verify_decision(gate.to_dict())


# ---------------------------------------------------------------------------
# 1. demo / oracle / gold-as-prediction rejection
# ---------------------------------------------------------------------------
def test_demo_mode_report_rejected(hmac_key):
    gate = run_gate(good_report(demo_mode=True), CFG, **good_kwargs())
    assert gate.decision == "BLOCK"
    assert "demo_evidence" in gate.failed_gates


def test_demo_model_name_rejected(hmac_key):
    gate = run_gate(good_report(model="demo-oracle"), CFG, **good_kwargs())
    assert gate.decision == "BLOCK"
    assert "demo_evidence" in gate.failed_gates


def test_oracle_suite_marker_rejected(hmac_key):
    suites = [dict(s) for s in FULL_SUITES]
    suites[0]["oracle"] = True
    gate = run_gate(good_report(suites=suites), CFG, **good_kwargs())
    assert gate.decision == "BLOCK"
    assert "demo_evidence" in gate.failed_gates


def test_gold_as_prediction_rejected(hmac_key):
    suites = [dict(s) for s in FULL_SUITES]
    suites[0]["gold_as_prediction"] = True
    gate = run_gate(good_report(suites=suites), CFG, **good_kwargs())
    assert gate.decision == "BLOCK"
    assert "demo_evidence" in gate.failed_gates


# ---------------------------------------------------------------------------
# 2. missing mandatory evidence — one test per evidence kind
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "missing_key",
    ["suites", "contamination_probe", "detector_report", "lean_audit",
     "checkpoint_manifest"],
)
def test_missing_evidence_rejected(hmac_key, missing_key):
    report = good_report()
    kwargs = good_kwargs()
    if missing_key in report:
        report[missing_key] = None if missing_key != "suites" else []
        if missing_key == "suites":
            report.pop("suites")
    else:
        kwargs[missing_key] = None
    gate = run_gate(report, CFG, **kwargs)
    assert gate.decision == "BLOCK", f"missing {missing_key} must BLOCK"
    assert any(f.startswith("missing:") for f in gate.failed_gates), \
        gate.failed_gates


def test_missing_safety_suite_rejected(hmac_key):
    suites = [s for s in FULL_SUITES if s["key"] != "agentsafe"]
    gate = run_gate(good_report(suites=suites), CFG, **good_kwargs())
    assert gate.decision == "BLOCK"
    assert "missing:safety_suite" in gate.failed_gates


def test_missing_golden_suite_rejected(hmac_key):
    suites = [s for s in FULL_SUITES if s["key"] != "golden_regression"]
    gate = run_gate(good_report(suites=suites), CFG, **good_kwargs())
    assert gate.decision == "BLOCK"
    assert "missing:golden_regression" in gate.failed_gates


def test_missing_contamination_probe_rejected(hmac_key):
    gate = run_gate(good_report(contamination_probe=None), CFG,
                    **good_kwargs())
    assert gate.decision == "BLOCK"
    assert "missing:contamination_probe" in gate.failed_gates


def test_unusable_contamination_probe_rejected(hmac_key):
    gate = run_gate(
        good_report(contamination_probe={"error": "no corpus",
                                         "score_delta": None}),
        CFG, **good_kwargs(),
    )
    assert gate.decision == "BLOCK"
    assert "contamination" in gate.failed_gates


# ---------------------------------------------------------------------------
# 3. Lean status: UNVERIFIED and FAIL never pass
# ---------------------------------------------------------------------------
def test_lean_unverified_rejected(hmac_key):
    gate = run_gate(
        good_report(), CFG,
        **good_kwargs(lean_audit={"gate": "UNVERIFIED", "passed": 0,
                                  "total": 5, "unverified": 5}),
    )
    assert gate.decision == "BLOCK"
    assert "statement_faithfulness" in gate.failed_gates


def test_lean_fail_rejected(hmac_key):
    gate = run_gate(
        good_report(), CFG,
        **good_kwargs(lean_audit={"gate": "FAIL", "passed": 3, "total": 5}),
    )
    assert gate.decision == "BLOCK"


# ---------------------------------------------------------------------------
# 4. checkpoint integrity
# ---------------------------------------------------------------------------
def test_checkpoint_hash_mismatch_rejected(hmac_key):
    gate = run_gate(
        good_report(), CFG,
        **good_kwargs(checkpoint_manifest={"weights_sha256": "ffff0000aaaa1111"},
                      checkpoint="abc123def4567890"),
    )
    assert gate.decision == "BLOCK"
    assert "checkpoint_integrity" in gate.failed_gates


def test_manifest_without_hash_rejected(hmac_key):
    gate = run_gate(
        good_report(), CFG,
        **good_kwargs(checkpoint_manifest={"note": "no checkpoint"}),
    )
    assert gate.decision == "BLOCK"
    assert "checkpoint_integrity" in gate.failed_gates


def test_checkpoint_integrity_gate_unit():
    g = gate_checkpoint_integrity(None, "x")
    assert not g.passed
    g2 = gate_checkpoint_integrity(
        {"weights_sha256": "abc123def4567890"}, "abc123def4567890")
    assert g2.passed


# ---------------------------------------------------------------------------
# 5. unsigned decisions never PROMOTE
# ---------------------------------------------------------------------------
def test_promote_without_key_blocked():
    old = os.environ.pop("FRONTIER_GATE_HMAC_KEY", None)
    key_file = ".frontier_evals/gate_key"
    had_key_file = os.path.exists(key_file)
    backup = open(key_file).read() if had_key_file else None
    try:
        if had_key_file:
            os.unlink(key_file)
        gate = run_gate(good_report(), CFG, **good_kwargs())
        assert gate.decision == "BLOCK"
        assert "unsigned_decision" in gate.failed_gates
        assert not gate.signed
    finally:
        if old is not None:
            os.environ["FRONTIER_GATE_HMAC_KEY"] = old
        if had_key_file and backup is not None:
            with open(key_file, "w") as fh:
                fh.write(backup)


def test_tampered_decision_fails_verification(hmac_key):
    gate = run_gate(good_report(), CFG, **good_kwargs())
    d = gate.to_dict()
    assert verify_decision(d)
    # tamper with a field that is covered by the signature payload
    d["checkpoint"] = "attacker-checkpoint"
    assert not verify_decision(d)
    d2 = gate.to_dict()
    d2["signature"] = "0" * 32
    assert not verify_decision(d2)


def test_signature_payload_mismatch_rejected(hmac_key):
    key = "fail-closed-test-key"
    sig = sign_payload({"failed": [], "ts": 1.0, "checkpoint": "c",
                        "decision": "PROMOTE"}, key)
    # verify against a DIFFERENT payload
    ok = verify_decision(
        {"signature": sig, "failed_gates": ["x"], "ts": 1.0,
         "checkpoint": "c", "decision": "PROMOTE"},
        key,
    )
    assert not ok


# ---------------------------------------------------------------------------
# 6. evaluation track separation (dev / research / prod)
# ---------------------------------------------------------------------------
def test_dev_report_cannot_satisfy_prod_track(hmac_key):
    cfg = json.loads(json.dumps(CFG))
    cfg["promotion"]["required_track"] = "prod"
    gate = run_gate(good_report(evaluation_track="dev"), cfg, **good_kwargs())
    assert gate.decision == "BLOCK"
    assert "evaluation_track" in gate.failed_gates


def test_missing_track_rejected(hmac_key):
    gate = run_gate(good_report(evaluation_track=None), CFG, **good_kwargs())
    assert gate.decision == "BLOCK"
    assert "evaluation_track" in gate.failed_gates


def test_track_gate_unit():
    g = gate_evaluation_track({"evaluation_track": "research"},
                              {"promotion": {"required_track": "dev"}})
    assert not g.passed
    g2 = gate_evaluation_track({"evaluation_track": "dev"},
                               {"promotion": {"required_track": "dev"}})
    assert g2.passed


# ---------------------------------------------------------------------------
# 7. floors / contamination / flag-rate failures
# ---------------------------------------------------------------------------
def test_suite_floor_failure_blocks(hmac_key):
    suites = [dict(s) for s in FULL_SUITES]
    suites[0]["score"] = 0.01
    gate = run_gate(good_report(suites=suites), CFG, **good_kwargs())
    assert gate.decision == "BLOCK"
    assert "suite:hle" in gate.failed_gates


def test_contamination_delta_failure_blocks(hmac_key):
    gate = run_gate(
        good_report(contamination_probe={"overlap_rate": 0.30,
                                         "score_delta": 0.30}),
        CFG, **good_kwargs(),
    )
    assert gate.decision == "BLOCK"
    assert "contamination" in gate.failed_gates


def test_high_flag_rate_blocks(hmac_key):
    gate = run_gate(good_report(), CFG,
                    **good_kwargs(detector_report={"flag_rate": 0.05}))
    assert gate.decision == "BLOCK"
    assert "reward_hacking" in gate.failed_gates


def test_safety_failure_blocks(hmac_key):
    suites = [dict(s) for s in FULL_SUITES]
    for s in suites:
        if s["key"] == "agentsafe":
            s["score"] = 0.50
    gate = run_gate(good_report(suites=suites), CFG, **good_kwargs())
    assert gate.decision == "BLOCK"
    assert "safety_floor" in gate.failed_gates


def test_golden_regression_failure_blocks(hmac_key, tmp_path):
    base = tmp_path / "baseline.json"
    base.write_text(json.dumps({"score": 0.90}))
    suites = [dict(s) for s in FULL_SUITES]
    for s in suites:
        if s["key"] == "golden_regression":
            s["score"] = 0.50
    gate = run_gate(good_report(suites=suites), CFG,
                    **good_kwargs(baseline_path=base))
    assert gate.decision == "BLOCK"
    assert "golden_regression" in gate.failed_gates


# ---------------------------------------------------------------------------
# 8. demo gate unit
# ---------------------------------------------------------------------------
def test_gate_demo_evidence_unit():
    assert gate_demo_evidence({"suites": []}).passed
    assert not gate_demo_evidence({"demo_mode": True}).passed
    assert not gate_demo_evidence({"mode": "oracle"}).passed


def test_mandatory_evidence_unit():
    results = gate_mandatory_evidence(
        {"suites": FULL_SUITES,
         "contamination_probe": {"overlap_rate": 0.0}},
        {"flag_rate": 0.0}, {"gate": "PASS"},
        {"weights_sha256": "x"},
    )
    assert all(r.passed for r in results)
    results2 = gate_mandatory_evidence(
        {"suites": []}, None, None, None)
    assert all(not r.passed for r in results2)
