#!/usr/bin/env bash
# Run the inspect_ai evaluation suite and the release gate.
# Usage: scripts/run_gate.sh --tier configs/tier_1_single_node.yaml [--model ID]
set -euo pipefail

TIER=""
MODEL=""
LIMIT=""
DEMO=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --tier) TIER="$2"; shift 2 ;;
    --model) MODEL="$2"; shift 2 ;;
    --limit) LIMIT="$2"; shift 2 ;;
    --demo) DEMO=1; shift ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done
[ -z "$TIER" ] && { echo "--tier required" >&2; exit 2; }

mkdir -p .frontier_evals
REPORT=".frontier_evals/eval_report.json"
DECISION=".frontier_evals/promotion_decision.json"

echo "=== [1/3] Evaluation harness ==="
LIMIT_ARGS=()
[ -n "$LIMIT" ] && LIMIT_ARGS=(--limit "$LIMIT")
DEMO_ARGS=()
[ "$DEMO" -eq 1 ] && DEMO_ARGS=(--demo)
python3 -m evals.harness --config "$TIER" \
  ${MODEL:+--model "$MODEL"} \
  ${LIMIT_ARGS[@]+"${LIMIT_ARGS[@]}"} \
  ${DEMO_ARGS[@]+"${DEMO_ARGS[@]}"} \
  --json-out "$REPORT"

echo "=== [2/3] Lean statement-faithfulness audit ==="
LEAN_OUT=".frontier_evals/lean_audit.json"
python3 - <<'EOF' "$LEAN_OUT"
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

echo "=== [3/3] Release gate ==="
# Detector report is produced by the RLVR stage; pass it when available.
DET_ARGS=()
[ -f .frontier_evals/detector_report.json ] && DET_ARGS=(--detector .frontier_evals/detector_report.json)

python3 -m evals.gatekeeper \
  --report "$REPORT" \
  --tier "$TIER" \
  --lean-audit "$LEAN_OUT" \
  ${DET_ARGS[@]+"${DET_ARGS[@]}"} \
  --checkpoint "${CHECKPOINT_ID:-local-run}" \
  --decision-out "$DECISION"

DECISION_VALUE=$(python3 -c "import json; print(json.load(open('$DECISION'))['decision'])")
echo "Promotion decision: $DECISION_VALUE"
[ "$DECISION_VALUE" = "PROMOTE" ]
