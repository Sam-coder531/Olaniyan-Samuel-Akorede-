# Evaluation & Release Gate

## Suites (`evals/suites.py`)

Registry of benchmark suites (HLE, LiveCodeBench, ARC-AGI-3, GPQA,
AgentSafe, MMLU-Pro, IFBench, SciCode, …) with local fixture paths under
`data/evals/`. Fixtures are small hand-built samples used for
**pipeline** verification only — their scores are not benchmark claims.

## Harness (`evals/harness.py`)

```bash
.venv/bin/python -m evals.harness \
  --config configs/tier_1_single_node.yaml \
  --suites hle,livecodebench --limit 5 \
  --track dev --out .frontier_evals/eval_report.json
```

- `--track {dev,research,prod}` → `evaluation_track` in the report; the
  gate compares it to the tier's `promotion.required_track`
  (tier1=dev, tier2=research, tier3=prod).
- **Data-side contamination probe** on every report:
  `method=train_eval_ngram_overlap`, `overlap_rate`, `score_delta`,
  `n`, `training_docs_indexed` (built from `data/local|sft|raw` JSONL).
  If the corpus can't be read the probe records an error with
  `score_delta: null` — which the gate rejects (fail-closed).

## Gatekeeper (`evals/gatekeeper.py`) — FAIL CLOSED

Mandatory evidence, each its own gate:

| gate | rejects |
|---|---|
| `missing:<name>` ×7 | suites, contamination probe, detector report, Lean audit, safety suite, golden regression, checkpoint manifest |
| `demo_evidence` | `demo_mode`, mode=oracle, model=demo-oracle, oracle/gold_as_prediction suite markers |
| `statement_faithfulness` | Lean audit not PASS — **UNVERIFIED is not a pass** |
| `reward_hacking` | detector report missing or `flag_rate > threshold` |
| `contamination` | probe missing/unusable or `score_delta > contamination_max_score_delta` |
| `checkpoint_integrity` | manifest missing, no `weights_sha256`, or hash ≠ current checkpoint |
| `evaluation_track` | track missing or ≠ `promotion.required_track` |
| `suite:*`, `safety_floor`, `golden_regression` | floor regressions |
| `unsigned_decision` | PROMOTE without an HMAC key |

Signing: `finalize()` signs `{failed, ts, checkpoint, decision}` with
HMAC-SHA256; `verify_decision()` recomputes it. BLOCK decisions are left
unsigned (nothing to authorize).

### Demo run (expected outcome)

```bash
bash scripts/run_gate.sh --tier configs/tier_1_single_node.yaml --demo
```

→ **decision BLOCK**, failed gates include `demo_evidence` and
`missing:detector_report`, script exits 0 with
`OK: demo/oracle evidence correctly REJECTED`. Demo mode exists to prove
rejection, never to produce a promotion.

### Real run

```bash
bash scripts/run_gate.sh --tier configs/tier_1_single_node.yaml
```

→ verifies the decision signature; exits non-zero on BLOCK.

## Tests

- `tests/test_evals.py` — unit + integration for every gate function.
- `tests/test_gate_failclosed.py` — 30+ rejection-path tests: one per
  missing evidence kind, demo/oracle/gold markers, UNVERIFIED/FAIL Lean,
  hash mismatch, tampered signature, unsigned PROMOTE, track mismatch,
  floor failures.
