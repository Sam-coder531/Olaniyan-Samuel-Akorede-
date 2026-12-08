#!/usr/bin/env bash
# Launch the test-time + continual-learning inference server.
# Usage: scripts/run_serving.sh --tier configs/tier_1_single_node.yaml [--mock]
set -euo pipefail

TIER=""
MOCK=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --tier) TIER="$2"; shift 2 ;;
    --mock) MOCK=1; shift ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done
[ -z "$TIER" ] && { echo "--tier required" >&2; exit 2; }

if [ "$MOCK" -eq 1 ]; then
  echo "=== Mock serving smoke (test-time search + memory) ==="
  FRONTIER_MOCK_ENGINE=1 python3 - <<'EOF'
import json, yaml, os
tier = yaml.safe_load(open(os.environ.get("TIER", "configs/tier_1_single_node.yaml")))
from serving.engine import MockEngine
from serving.prm.scorer import PRMScorer
from serving.tts.controller import TestTimeController
from beyond_frontier.continual.hippo_rag2 import HippoRAG2
from beyond_frontier.continual.seal import SEALEngine, SEALConfig

ctrl = TestTimeController(MockEngine(), prm=PRMScorer(),
                          cfg=tier.get("inference", {}).get("test_time", {}))
res = ctrl.run("Compute the derivative of x^2 + 3x.")
mem = HippoRAG2()
mem.add_session("boot", ["The derivative of x^2 is 2x."])
recall = mem.answer_context("derivative of x^2")
seal = SEALEngine(SEALConfig(utility_threshold=0.1, store_path="/tmp/seal_boot.npz"))
seal.adapt(["calculus context: derivatives and integrals"])
print(json.dumps({
    "tts": res.to_dict(),
    "memory_recall": recall[:200],
    "seal": seal.history and {"edits": len(seal.history)} or {"edits": 0},
}, indent=2))
EOF
  exit 0
fi

python3 - "$TIER" <<'EOF'
import sys, yaml, json
from pathlib import Path
tier = yaml.safe_load(open(sys.argv[1]))
inf = tier.get("inference", {})
model = inf.get("model", tier.get("foundation", {}).get("checkpoint", "frontier"))
spec = inf.get("speculative", {})
if inf.get("engine") == "sglang":
    from serving.engine import launch_sglang
    argv = launch_sglang(model, quantization=inf.get("quantization", "fp8"),
                         context_len=tier.get("foundation", {}).get("max_context_len", 32768),
                         tp=int(inf.get("tp", 1)), port=int(inf.get("port", 30000)),
                         speculative=spec)
else:
    from serving.engine import launch_vllm
    argv = launch_vllm(model, quantization=inf.get("quantization", "fp8"),
                       context_len=tier.get("foundation", {}).get("max_context_len", 32768),
                       tp=int(inf.get("tp", 1)), port=int(inf.get("port", 8000)),
                       speculative=spec)
print(json.dumps({"launch": " ".join(argv)}, indent=2))
EOF

echo
echo "After the server is up, run a test-time search:"
echo "  python3 -m serving.tts.controller --config $TIER --prompt 'your prompt' --mock"
