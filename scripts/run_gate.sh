#!/usr/bin/env bash
# Release gate runner — FAIL-CLOSED.
#
# Usage: scripts/run_gate.sh --tier configs/tier_1_single_node.yaml [--model ID] [--demo]
#
# Stages:
#   [1/3] evaluation harness  (suites + contamination probe + track)
#   [2/3] Lean statement-faithfulness audit (UNVERIFIED != PASS)
#   [3/3] release gate        (all evidence + signed decision)
#
# Modes:
#   real   : expects PROMOTE only when EVERY gate has real evidence.
#            Missing Lean binary / detector report / manifest → BLOCK
#            (this is correct fail-closed behavior, not a script bug).
#   --demo : validates that the gate REJECTS demo/oracle evidence.
#            Exits 0 only when decision == BLOCK with demo_evidence failed.
set -uo pipefail

# Prefer the project venv (has pyyaml + deps); fall back to system python.
if [ -x ".venv/bin/python" ]; then
  PY=".venv/bin/python"
else
  PY="python3"
fi

TIER="configs/tier_1_single_node.yaml"
MODEL=""
DEMO=0
LIMIT=""
CHECKPOINT_DIR=".frontier_ckpt/tiny_cpu"
while [ $# -gt 0 ]; do
  case "$1" in
    --tier) TIER="$2"; shift 2 ;;
    --model) MODEL="$2"; shift 2 ;;
    --demo) DEMO=1; shift ;;
    --limit) LIMIT="$2"; shift 2 ;;
    --checkpoint-dir) CHECKPOINT_DIR="$2"; shift 2 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done

mkdir -p .frontier_evals
REPORT=".frontier_evals/eval_report.json"
DECISION=".frontier_evals/decision.json"
LEAN_OUT=".frontier_evals/lean_audit.json"
MANIFEST=".frontier_evals/checkpoint_manifest.json"

# --- HMAC key management (real key, persisted 0600) -----------------------
if [ -z "${FRONTIER_GATE_HMAC_KEY:-}" ] && [ -f .frontier_evals/gate_key ]; then
  export FRONTIER_GATE_HMAC_KEY
  FRONTIER_GATE_HMAC_KEY="$(cat .frontier_evals/gate_key)"
fi

LIMIT_ARGS=()
[ -n "$LIMIT" ] && LIMIT_ARGS=(--limit "$LIMIT")
DEMO_ARGS=()
[ "$DEMO" -eq 1 ] && DEMO_ARGS=(--demo)

# Track: tier1=dev, tier2=research, tier3=prod (override with $TRACK)
if [ -z "${TRACK:-}" ]; then
  case "$TIER" in
    *tier_1*) TRACK="dev" ;;
    *tier_2*) TRACK="research" ;;
    *tier_3*) TRACK="prod" ;;
    *) TRACK="dev" ;;
  esac
fi

echo "=== [1/3] Evaluation harness (track=$TRACK) ==="
$PY -m evals.harness --config "$TIER" \
  ${MODEL:+--model "$MODEL"} \
  ${LIMIT_ARGS[@]+"${LIMIT_ARGS[@]}"} \
  ${DEMO_ARGS[@]+"${DEMO_ARGS[@]}"} \
  --track "$TRACK" \
  --json-out "$REPORT" >/dev/null
HARNESS_RC=$?
if [ "$HARNESS_RC" -ne 0 ]; then
  echo "harness FAILED (exit $HARNESS_RC) — gate cannot pass without eval evidence"
fi

echo "=== [2/3] Lean statement-faithfulness audit ==="
$PY - <<'EOF' "$LEAN_OUT"
import json, sys
from beyond_frontier.formal.lean_auditor import audit_batch
pairs = [
    {"nl_claim": "Addition is commutative on natural numbers.",
     "lean": "theorem add_comm' (a b : Nat) : a + b = b + a := by omega",
     "statement": "a + b = b + a"},
    {"nl_claim": "The zero element is an identity for addition.",
     "lean": "theorem zero_add' (a : Nat) : 0 + a = a := by omega",
     "statement": "0 + a = a"},
]
rep = audit_batch(pairs, threshold=0.6)
open(sys.argv[1], "w").write(json.dumps(rep, indent=2))
print(json.dumps({k: rep[k] for k in ("total", "passed", "failed", "gate")}, indent=2))
EOF

echo "=== [3/3] Release gate (fail-closed) ==="
# Detector report from the RLVR stage — absence BLOCKs (never skipped).
DET_ARGS=()
if [ -f .frontier_evals/detector_report.json ]; then
  DET_ARGS=(--detector .frontier_evals/detector_report.json)
else
  echo "NOTE: no detector report (.frontier_evals/detector_report.json) — gate will BLOCK"
fi

# Signed checkpoint manifest: built from a REAL checkpoint when present.
$PY - <<'EOF' "$CHECKPOINT_DIR" "$MANIFEST"
import hashlib, json, sys
from pathlib import Path
ckpt, out = Path(sys.argv[1]), Path(sys.argv[2])
sha, cfg_hash = "", ""
step_dirs = sorted(ckpt.glob("step_*/MANIFEST.json"))
if step_dirs:
    m = json.loads(step_dirs[-1].read_text())
    sha = m.get("weights_sha256", "")
    cfg_hash = m.get("model_config_hash", "")
manifest = {
    "checkpoint_dir": str(ckpt),
    "weights_sha256": sha,
    "config_hash": cfg_hash,
    "exists": bool(sha),
}
if not sha:
    manifest["note"] = "no checkpoint found — gate will BLOCK (fail-closed)"
out.write_text(json.dumps(manifest, indent=2))
print(json.dumps(manifest, indent=2))
EOF

GATE_ARGS=(
  --report "$REPORT"
  --tier "$TIER"
  --lean-audit "$LEAN_OUT"
  --manifest "$MANIFEST"
  --checkpoint "${CHECKPOINT_ID:-local-run}"
  --decision-out "$DECISION"
)
[ ${#DET_ARGS[@]} -gt 0 ] && GATE_ARGS+=("${DET_ARGS[@]}")
[ -f .frontier_evals/golden_baseline.json ] && GATE_ARGS+=(--baseline .frontier_evals/golden_baseline.json)

$PY -m evals.gatekeeper "${GATE_ARGS[@]}"
GATE_RC=$?

DECISION_VALUE=$($PY -c "import json; print(json.load(open('$DECISION'))['decision'])")
FAILED=$($PY -c "import json; print(','.join(json.load(open('$DECISION'))['failed_gates']))")
echo "Promotion decision: $DECISION_VALUE"
echo "Failed gates: ${FAILED:-none}"

if [ "$DEMO" -eq 1 ]; then
  # Demo mode MUST be rejected by the gate.
  if [ "$DECISION_VALUE" = "BLOCK" ] && echo "$FAILED" | grep -q "demo_evidence"; then
    echo "OK: demo/oracle evidence correctly REJECTED by the fail-closed gate"
    exit 0
  fi
  echo "FAIL: demo evidence was NOT rejected (decision=$DECISION_VALUE)"
  exit 1
fi

# Real mode: PROMOTE only with a valid signed decision (gate enforces
# signature; also verify here independently).
$PY - <<'EOF' "$DECISION"
import json, sys
from evals.gatekeeper import verify_decision
d = json.load(open(sys.argv[1]))
if d["decision"] == "PROMOTE" and not verify_decision(d):
    print("FAIL: PROMOTE decision failed signature verification")
    sys.exit(1)
print("signature:", "verified" if d.get("signed") else "absent",
      "| decision:", d["decision"])
EOF
SIG_RC=$?
[ "$SIG_RC" -ne 0 ] && exit 1

if [ "$DECISION_VALUE" = "PROMOTE" ]; then
  exit 0
fi
echo "BLOCKED — see failed gates above (fail-closed; fix evidence and rerun)"
exit 1
